"""Generate and validate an activity. Run with --help for CLI options."""
import argparse
import colorsys
import hashlib
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import copy
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

if __package__:
    from .labels import clean_label, listed_names, sections
    from .schemas import level_schema
    from .validator import coerce_schema_values, finalize_level, normalize_aliases, repair_gameplay, normalize_level, prune_structures, strip_metadata
    from .tilemap import clear_walking_lanes, curated_tilemap, valid_tilemap
    from .world_physics import default_world, edits_since, geometry_error, merge, patch_world
    from .settings import load_env
    from .image_client import ImageClient, ImageGenerationError, scenery_items
    from .llm_client import (
        APIError, GatewayTimeout, LLMClient, UnusableCompletion, completion_text, parse_config,
    )
    from .prompts import UI_KEYS, KNOBS, CLASSIFIER, PROMPT_VERSION, SPRITE_STYLE, build_messages
else:
    from labels import clean_label, listed_names, sections
    from schemas import level_schema
    from validator import coerce_schema_values, finalize_level, normalize_aliases, repair_gameplay, normalize_level, prune_structures, strip_metadata
    from tilemap import clear_walking_lanes, curated_tilemap, valid_tilemap
    from world_physics import default_world, edits_since, geometry_error, merge, patch_world
    from settings import load_env
    from image_client import ImageClient, ImageGenerationError, scenery_items
    from llm_client import (
        APIError, GatewayTimeout, LLMClient, UnusableCompletion, completion_text, parse_config,
    )
    from prompts import UI_KEYS, KNOBS, CLASSIFIER, PROMPT_VERSION, SPRITE_STYLE, build_messages

ROOT = Path(__file__).resolve().parents[1]
GAMES = ROOT / "arcade"
LOG = ROOT / "generator/logs/generation_logs.jsonl"
ARCHETYPES = ("Feature-Classifier", *KNOBS)
FLOOR_PLANS = json.loads((GAMES / "floor_plans.json").read_text())


def validate(source, archetype, config, level, *, normalized=False):
    schema = level_schema(source)
    if not normalized:
        exemplar = tier_default(source, level)
        normalize_required_ui(config, exemplar, archetype)
        config = normalize_level(config, exemplar, level, schema)
        world_presentation(config, "", None)
        prune_structures(config, schema)
    with TemporaryDirectory() as folder:
        candidate = Path(folder) / "candidate.json"
        candidate.write_text(json.dumps(config))
        result = subprocess.run([sys.executable, str(source / "validate.py"), str(candidate)],
                                text=True, capture_output=True)
    if result.returncode:
        return (result.stdout + result.stderr).rstrip("\n")
    if not isinstance(config, dict) or "mechanics" not in config:
        return "Expected standalone config with mechanics and theme."
    if "tilemap" in config and not valid_tilemap(config["tilemap"],level):
        return "Tilemap requires reachable S, ?, L and R and tier-specific terrain."
    if "world_physics" in config:
        error = geometry_error(config["world_physics"])
        if error:
            return "$.world_physics: " + error
    m, t = config["mechanics"], config["theme"]
    if archetype in KNOBS:
        field, counts = KNOBS[archetype]
        if len(m[field]) != counts[level-1]:
            return f"Level {level} requires {counts[level-1]} entries in mechanics.{field}."
    if archetype == "Feature-Classifier":
        features, pool, bias, tests = CLASSIFIER[level]
        training = m["training_pool"]
        if (len(m["features"]) != features or len(m["curveballs"]) != tests
                or not pool[0] <= training["size"] <= pool[1]
                or not bias[0] <= training["bias_strength"] <= bias[1]):
            return f"Level {level} requires feature count, pool, bias and curveballs: {CLASSIFIER[level]}"
        roles = {f["role"]: f for f in m["features"]}
        fields = {f["name"]: f["values"] for f in m["features"]}
        if len(fields) != features or set(roles) != set(["true","spurious","noise"][:features]):
            return "Provide distinct features with the required true, spurious and optional noise roles."
        for name, values in fields.items():
            if any(key not in t["featureLabels"] for key in [name, *values]):
                return f"Missing featureLabels for {name} or its values."
        rule = m["class_rule"]
        if (rule["feature"] != roles["true"]["name"] or
                set(roles["true"]["values"]) != {rule["class_a_value"], rule["class_b_value"]}):
            return "Map both true feature values to distinct classes."
        for case in m["curveballs"]:
            item = case["item"]
            if set(item) != set(fields) or any(item[k] not in vs for k, vs in fields.items()):
                return "Each curveball must contain a declared value for every feature."
            shortcut = roles["spurious"]
            actual_a = item[rule["feature"]] == rule["class_a_value"]
            shortcut_a = item[shortcut["name"]] == shortcut["values"][0]
            if case["expected_model_failure"] != (actual_a != shortcut_a):
                return "Curveball failure annotation disagrees with the shortcut prediction."
        if len(t["options"]) != 2:
            return "Supply two class labels."
    elif archetype == "Search-Desk":
        if len(set(m["order"])) != len(m["order"]) or any(i not in range(len(t["options"])) for i in m["order"]):
            return "Ranking must contain unique, selectable option indices."
    elif archetype == "Claim-Inspector":
        if len(t["claims"]) != len(m["answers"]) or any(i not in range(len(t["options"])) for i in m["answers"]):
            return "Each claim requires a selectable answer."
    elif archetype == "Neighborhood-Vote":
        if (len(m["positions"]) != len(m["classes"]) or not 1 <= m["k"] <= len(m["classes"])
                or any(c not in t["classLabels"] for c in m["classes"])):
            return "Align positions, classes and class labels and choose a feasible k."
    elif archetype == "Reward-Workshop":
        if len(m["routes"]) != len(t["options"]) or m["goal"] not in range(len(m["routes"])):
            return "Align route labels and goal index."
        for weights in m["weights"]:
            scores = [sum(x*w for x,w in zip(route, weights)) for route in m["routes"]]
            if scores[m["goal"]] == max(scores) and scores.count(max(scores)) == 1:
                break
        else:
            return "No offered weights make the goal uniquely optimal."
    elif archetype == "Alert-Dial":
        if len(t["options"]) != 2 or m["minHits"] < 1:
            return "Provide two class labels and a positive hit target."
        for cutoff in m["cutoffs"]:
            flagged = [label for score, label in m["records"] if score >= cutoff]
            if len(flagged) >= m["minHits"] and all(flagged):
                break
        else:
            return "No offered cutoff meets the hit target without false positives."
    return None


def character_prompt(config, index, description):
    theme = config["theme"]
    labels = theme.get("options") or [label for _, label in sorted(theme.get("classLabels", {}).items())]
    name = labels[index] if index < len(labels) else f"Character {index+1}"
    other = labels[1-index] if len(labels) >= 2 else ""
    # Drop a contaminated description as a whole: removing a noun can still leave
    # the opposing class's clothing and anatomy in the art direction.
    def roots(label):
        return {word.rstrip("s") for word in re.findall(r"[a-z]+", label.lower())}
    opposing = roots(other) - roots(name)
    rule = config["mechanics"].get("class_rule", {})
    cue = theme.get("featureLabels", {}).get(rule.get(("class_a_value", "class_b_value")[index]), "")
    palette = theme.get("palette", {}).get(f"team{index}") or ("warm amber", "cool violet")[index]
    nonhuman = re.search(r"\b(?:jellyfish|drones?|plants?|creatures?|sensors?|documents?|machines?|robots?|probes?|signals?|corals?)\b", name, re.I)
    human = not nonhuman and re.search(r"\b(?:humans?|people|crew|pilots?|astronauts?|divers?|scientists?|guards?|knights?|couriers?|zombies?|workers?)\b", name, re.I)
    if not human and description:
        # Older saved prompts may contain an appended avatar template. Keep the subject text.
        description = re.split(r"(?i)\b(?:16-bit pixel art chibi|standardized blocky|chibi|humanoid avatar|square pixel head)\b", description)[0].strip(" .,")
    silhouette = "chibi humanoid proportions" if human else "the subject's natural shape and proportions"
    if palette == theme.get("palette", {}).get(f"team{1-index}"):
        palette = ("warm amber", "cool violet")[index]
    parts = [name]
    for detail in (cue, description):
        if detail and not (roots(detail) & opposing):
            parts.append(detail)
    parts.append(f"{silhouette}, {palette} palette")
    return ". ".join(parts) + ". " + SPRITE_STYLE


def attach_sprites(config, previous, source, archetype, level, directory, stem, animated_sprites=None, providers=None, provider_errors=None):
    theme = config["theme"]
    config.get("world_physics", {}).pop("hazards", None)
    prompts = theme.pop("sprites", {})
    previous_theme = previous["theme"] if previous else {}
    previous_sprites = previous_theme.get("sprites", {})
    sprites = {}
    created = []
    client = ImageClient()
    warnings = []
    if animated_sprites is None:
        animated_sprites = os.getenv("ENABLE_ANIMATED_SPRITES", "").strip().lower() == "true"
    try:
        for slot in ("class0", "class1"):
            asset, prompt = slot + "_asset", slot + "_prompt"
            existing = previous_theme.get(slot+"Sprite") or previous_sprites.get(asset)
            if existing:
                sprites[asset] = existing
                if prompt in previous_sprites:
                    sprites[prompt] = previous_sprites[prompt]
                continue
            if client.provider == "pixellab" and not client.pixel_key:
                continue
            prompts[prompt] = character_prompt(config, int(slot[-1]), prompts.get(prompt, ""))
            print(f"Generating Level {level} sprite {slot}", flush=True)
            sprites[prompt] = prompts[prompt]
            art_stem = f"{stem}_L{level}" if previous else stem
            try:
                sprites[asset] = client.generate(prompts[prompt], directory, art_stem, slot)
            except ImageGenerationError as exc:
                if client.provider == "pixellab" and not client.pixel_key:
                    continue
                warnings.append(f"{slot} image failed. Using a procedural character. {exc}")
                continue
            created.append(directory / sprites[asset])
            if animated_sprites and client.pixel_key and (client.provider != "retrodiffusion" or client.providers.get(slot) == "pixellab"):
                try:
                    sprites[asset] = client.animate(directory, sprites[asset], prompts[prompt])
                    client.providers[slot+"Animation"] = "pixellab"
                    created.append(directory / sprites[asset])
                except ImageGenerationError as exc:
                    if exc.status != 402:
                        warnings.append(f"{slot} animation unavailable. Using static sprite. {exc}")
        if any(slot+"_asset" in sprites for slot in ("class0", "class1")):
            theme["sprites"] = sprites
            for slot in ("class0", "class1"):
                if slot+"_asset" in sprites:
                    theme[slot+"Sprite"] = sprites[slot+"_asset"]
        env = theme["environment"]
        if client.pixel_key and client.provider in ("auto","pixellab"):
            baseline = tier_default(source,level)
            stock = baseline["theme"]["environment"]["props"]
            env["props"] = [dict(name=p) if isinstance(p,str) and p not in stock else p for p in env["props"]]
            stock_styles = [o.get("kind",o.get("style")) for o in scenery_items(baseline)]
            for node in scenery_items(config):
                descriptor = node.get("kind",node.get("style"))
                if isinstance(descriptor,dict):
                    node.update(descriptor)
                elif descriptor and descriptor not in stock_styles:
                    node.setdefault("name",descriptor)
                if node.get("visualPrompt") and not node.get("name"):
                    node["name"] = descriptor or node.get("id","station")
                if node.get("name") and client.pixel_key:
                    try:
                        node.pop("sprite", None)
                        palette = {"primaryColor": env["primary_color"], "accentColor": env["accent_color"]}
                        node["sprite"] = client.scenery(directory, theme["title"], {**palette, **node})
                    except (ImageGenerationError,OSError) as exc:
                        if getattr(exc, "status", None) != 402:
                            warnings.append(f"{node['name']} scenery unavailable: {exc}")
        error = validate(source, archetype, config, level, normalized=True)
        if error:
            raise ImageGenerationError(error)
    except ImageGenerationError:
        theme.pop("sprites", None)
        theme.pop("backgroundSprite", None)
        for i in (0,1):
            theme.pop(f"class{i}Sprite", None)
        for path in created:
            path.unlink(missing_ok=True)
        raise
    finally:
        if provider_errors is not None:
            provider_errors.extend(client.provider_errors)
        if providers is not None:
            providers.update(client.providers)
    return " ".join(warnings) or None


UI_CONTAINERS = ("ui", "labels", "strings", "controls", "narrator", "copy", "theme")


def ui_fields(node):
    """Collect strings from known copy containers, preferring the nearest direct field."""
    result = {}
    if isinstance(node, dict):
        for name in UI_CONTAINERS:
            result.update(ui_fields(node.get(name)))
        for key in (*UI_KEYS, "archetype"):
            value = node.get(key)
            if isinstance(value, str) and value.strip():
                result[key] = value
    return result


def lift_ui(config, shared=None):
    if not isinstance(config, dict):
        return
    theme = config.get("theme")
    fields = {**(shared or {}), **ui_fields(config), **ui_fields(theme)}
    kind = fields.pop("archetype", None)
    if kind and not config.get("archetype"):
        config["archetype"] = kind
    if fields and theme is None:
        theme = config["theme"] = {}
    if isinstance(theme, dict):
        theme.update(fields)
        theme.pop("archetype", None)
    for node in (config, theme):
        if isinstance(node, dict):
            for name in UI_CONTAINERS:
                if name != "theme":
                    node.pop(name, None)
    for key in UI_KEYS:
        config.pop(key, None)


def normalize_required_ui(config, exemplar, game):
    if not isinstance(config, dict):
        return
    lift_ui(config)
    kind = config.get("archetype")
    if kind is None or isinstance(kind, str) and kind.strip() in ("", game):
        config["archetype"] = exemplar["archetype"]
    theme = config.get("theme")
    if isinstance(theme, dict):
        defaults = dict(exemplar["theme"])
        if title := theme.get("title"):
            defaults.update(practice=f"Practice a round of {title}.", success=f"{title} round complete.")
        for key in UI_KEYS:
            if not isinstance(theme.get(key), str) or not theme[key].strip():
                theme[key] = defaults[key]


def generic_cue(label, names):
    return not isinstance(label, str) or not label.strip() or label.strip().casefold() in {
        "quiet surface cue", "bright surface cue", "surface cue", "identity mark",
        "rapid beacon", "slow beacon", *(f"{name} mark".casefold() for name in names)}


def normalize_classifier_labels(config):
    theme = config["theme"]
    if theme.get("featureLabels") is None:
        theme["featureLabels"] = {}
    labels = theme["featureLabels"]
    for feature in config["mechanics"]["features"]:
        name = feature["name"]
        label = feature.pop("label", None)
        display = feature.pop("display_label", None) or label
        overrides = feature.pop("value_labels", {})
        for key in [name, *feature["values"]]:
            supplied = display if key == name else overrides.get(key) if isinstance(overrides, dict) else None
            if isinstance(supplied, str) and supplied.strip():
                if not generic_cue(supplied.strip(), theme.get("options", [])) or not labels.get(key):
                    labels[key] = supplied.strip()
            elif not isinstance(labels.get(key), str) or not labels[key].strip():
                words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", key)
                labels[key] = re.sub(r"[_-]+", " ", words).strip().capitalize()


def concise_cue(text):
    # Keep a concrete noun phrase, leaving explanatory prose in the tutorial.
    phrase = re.sub(r"\s*\([^()]*\)", "", text)
    phrase = re.split(r"[,;:.!?()—–]|\s+-\s+|\s+(?:which|that|because|while|whereas|when|with)\b",
                      phrase, maxsplit=1, flags=re.I)[0]
    return clean_label(phrase, "Trait")


def compact_classifier_cues(theme):
    labels = theme.get("featureLabels")
    if isinstance(labels, dict):
        for key, value in labels.items():
            if isinstance(value, str):
                labels[key] = concise_cue(value)
    def compact(spec):
        if isinstance(spec, str):
            return concise_cue(spec)
        if isinstance(spec, dict):
            if isinstance(spec.get("name"), str):
                spec["name"] = concise_cue(spec["name"])
            if isinstance(spec.get("values"), list):
                spec["values"] = [concise_cue(v) if isinstance(v,str) else v for v in spec["values"]]
        return spec
    if "trueFeature" in theme:
        theme["trueFeature"] = compact(theme["trueFeature"])
    if isinstance(theme.get("spuriousFeatures"), list):
        theme["spuriousFeatures"] = [compact(spec) for spec in theme["spuriousFeatures"]]


def inherit_classifier_labels(config, previous):
    theme, prior = config["theme"], previous["theme"]
    theme.setdefault("featureLabels", {})
    theme["options"] = list(prior["options"])
    old_features = {f["role"]:f for f in previous["mechanics"]["features"]}
    for feature in config["mechanics"]["features"]:
        old = old_features.get(feature["role"])
        if old is None:
            continue
        current_values, old_values = feature["values"], old["values"]
        if feature["role"] == "true":
            keys = ("class_a_value","class_b_value")
            current_values = [config["mechanics"]["class_rule"][key] for key in keys]
            old_values = [previous["mechanics"]["class_rule"][key] for key in keys]
        for new_key, old_key in zip([feature["name"],*current_values], [old["name"],*old_values]):
            if feature["role"] != "true" and new_key in old["values"]:
                old_key = new_key
            inherited = prior["featureLabels"][old_key]
            current = theme["featureLabels"].get(new_key)
            fallback = {"Shape", "Rounded outline", "Angular outline", "Accessory", "Striped accessory",
                        "Spotted accessory", "Decoration", "Plain trim", "Patterned trim"}
            if (generic_cue(current, theme["options"]) or current in fallback or
                    not generic_cue(inherited, theme["options"]) and inherited not in fallback):
                theme["featureLabels"][new_key] = inherited


def requested_traits(text, names):
    """Read explicit class descriptions and labelled cue lists without guessing class order."""
    def items(value):
        parts = re.split(r"\s*(?:,|/|\bversus\b|\bvs\.?\s|\band\b|\bor\b)\s*", value, flags=re.I)
        return [p.strip(" '\"*()") for p in parts if p.strip(" '\"*()")]

    traits = []
    for name in names:
        subject = re.escape(name)
        match = re.search(subject + r"\s*(?:[:(]|\b(?:have|wear|with|show|feature)\b)\s*([^.;\n)]+)", text, re.I)
        if not match:
            match = re.search(r"(?:look for|recognize)\s+([^.;\n]+?)\s+to identify\s+" + subject, text, re.I)
        clause = match[1] if match else ""
        for other in names:
            if other != name:
                clause = re.split(r"(?:,?\s+(?:while|whereas|and)\s+|,\s*)" + re.escape(other) + r"\b", clause, flags=re.I)[0]
        traits.append(" and ".join(items(clause)))
    def values(pattern):
        match = re.search(pattern + r"\s*(?::|=|include\b|are\b|like\b|such as\b)\s*([^.;\n]+)", text, re.I)
        if not match:
            return "", []
        clause = match[1].strip()
        named = re.fullmatch(r"([^():]+?)\s*(?:\(([^()]+)\)|:\s*(.+))", clause)
        if named:
            return named[1].strip(), items(named[2] or named[3])
        return "", items(clause)
    true_name, causal = values(r"(?:true features?|true cues?|causal (?:traits?|features?))")
    spurious_name, distractors = values(r"(?:distractors?|spurious (?:features?|cues?)|props)")
    fields = sections(text)
    def structured(key, current_name, current_values):
        body = fields.get(key, "").strip()
        if not body:
            return current_name, current_values
        # Named inline cues such as "Outline (Round vs Angular)" use the existing parser.
        if current_name and current_values:
            return current_name, current_values
        lines = [line.strip(" -*•") for line in body.splitlines() if line.strip()]
        pairs = [line.split(":", 1) for line in lines]
        mapped = {clean_label(parts[0]): parts[1] for parts in pairs if len(parts) == 2}
        if len(mapped) >= 2 and all(clean_label(n) in mapped for n in names):
            return current_name, [clean_label(mapped[clean_label(n)]) for n in names]
        if len(pairs[0]) == 2:
            return clean_label(pairs[0][0]), listed_names(pairs[0][1])
        return current_name, listed_names(body)
    true_name, causal = structured("true", true_name, causal)
    if fields.get("true") and len(causal) >= 2:
        traits = ["", ""]
    spurious_name, distractors = structured("spurious", spurious_name, distractors)
    return {"names": {"true": true_name, "spurious": spurious_name},
            "true": [trait or cue for trait, cue in zip(traits, (causal + ["", ""])[:2])],
            "spurious": distractors[:2], "noise": distractors[2:4]}


def apply_classifier_identity(config, template, previous, request=""):
    theme = config["theme"]
    keys = ("class0", "class1", "trueFeature", "spuriousFeatures")
    if previous:
        for key in keys:
            current = theme.get(key)
            cues = current.get("features") if key in keys[:2] and isinstance(current, dict) else None
            if key in previous["theme"]:
                theme[key] = copy.deepcopy(previous["theme"][key])
            elif key in ("class0", "class1"):
                theme.pop(key, None)
            if isinstance(cues, dict):
                descriptor = theme.setdefault(key, {"name": previous["theme"]["options"][int(key[-1])]})
                descriptor["features"] = {**descriptor.get("features", {}), **cues}
    names = theme["options"]
    for index, key in enumerate(keys[:2]):
        if key in theme:
            names[index] = theme[key]["name"]
    if not previous and theme["title"] != template["theme"]["title"]:
        for i,name in enumerate(names):
            if name == template["theme"]["options"][i]:
                names[i] = f"{theme['title']} · Type {'AB'[i]}"
    roles = {f["role"]: f for f in config["mechanics"]["features"]}
    labels = theme["featureLabels"]
    stock = template["theme"]
    custom = names != stock["options"] or any(key in theme for key in keys)
    # Prefer the user's labelled clauses. Model-written tutorial and hint prose
    # also carry concrete traits when a compact bundle omits structured values.
    requested = requested_traits(request, names)
    described = requested_traits("\n".join(theme.get(k, "") for k in ("tutorial", "hint")), names) if custom else {}
    fallback = {"true": ("Shape", ["Rounded outline", "Angular outline"]),
                "spurious": ("Accessory", ["Striped accessory", "Spotted accessory"]),
                "noise": ("Decoration", ["Plain trim", "Patterned trim"])}
    for role, feature in roles.items():
        spec = {"true": theme.get("trueFeature"), "spurious": (theme.get("spuriousFeatures") or [None])[0]}.get(role)
        if isinstance(spec, str):
            spec = {"name": spec}
        values = feature["values"]
        if role == "true":
            rule = config["mechanics"]["class_rule"]
            values = [rule["class_a_value"], rule["class_b_value"]]
        if spec:
            if not generic_cue(spec["name"], names) or generic_cue(labels.get(feature["name"]), names):
                labels[feature["name"]] = spec["name"]
        if custom or any(requested[role]):
            if generic_cue(labels.get(feature["name"]), names) or (not spec and labels.get(feature["name"]) in stock["featureLabels"].values()):
                labels[feature["name"]] = fallback[role][0]
            if requested["names"].get(role):
                labels[feature["name"]] = requested["names"][role]
            for i, value in enumerate(values):
                explicit = (requested[role] + ["", ""])[i]
                inferred = (described.get(role, []) + ["", ""])[i]
                if explicit:
                    labels[value] = explicit
                elif spec and "values" in spec and not generic_cue(spec["values"][i], names):
                    labels[value] = spec["values"][i]
                elif generic_cue(labels.get(value), names) or labels.get(value) in stock["featureLabels"].values():
                    labels[value] = inferred or fallback[role][1][i]
            if spec:
                spec["name"] = labels[feature["name"]]
                if role == "true" and isinstance(theme.get("trueFeature"), str):
                    theme["trueFeature"] = spec["name"]
                if role == "spurious" and isinstance(theme["spuriousFeatures"][0], str):
                    theme["spuriousFeatures"][0] = spec["name"]
            if spec and "values" in spec:
                spec["values"] = [labels[value] for value in values]
    if custom or labels != stock["featureLabels"]:
        replacements = dict(zip(stock["options"],names))
        for feature in template["mechanics"]["features"]:
            other = roles.get(feature["role"])
            if other:
                for old,new in zip([feature["name"],*feature["values"]],[other["name"],*other["values"]]):
                    if new in labels:
                        replacements[stock["featureLabels"][old]] = labels[new]
        # Rebuild inherited station prose as a whole. It uses shorthand such
        # as "crew" and "hull seal" in addition to the full display names.
        if custom:
            rule = config["mechanics"]["class_rule"]
            causal = labels[rule["feature"]]
            shortcut = labels[roles["spurious"]["name"]]
            examples = [labels[rule[k]] for k in ("class_a_value", "class_b_value")]
            narration = {
                "setting": f"In {theme['title']}, sort {names[0]} and {names[1]} by {causal}.",
                "tutorial": f"Check {causal} before choosing {names[0]} or {names[1]}.",
                "hint": f"{examples[0]} identifies {names[0]}. {examples[1]} identifies {names[1]}. {shortcut} can mislead.",
            }
            for key, value in narration.items():
                if theme.get(key) == stock.get(key):
                    theme[key] = value
        changed = {old.casefold(): new for old, new in replacements.items() if old != new}
        if changed:
            pattern = re.compile("|".join(map(re.escape, sorted(changed, key=len, reverse=True))), re.I)
            for key in ("setting", "tutorial", "hint", "practice", "success", "failure"):
                if isinstance(theme.get(key), str):
                    theme[key] = pattern.sub(lambda match: changed[match[0].casefold()], theme[key])


def annotate_classifier_cases(mechanics):
    # This is derived from the same class rule the playable round uses.
    rule = mechanics["class_rule"]
    roles = {feature["role"]: feature for feature in mechanics["features"]}
    shortcut = roles["spurious"]
    for case in mechanics["curveballs"]:
        item = case["item"]
        actual_a = item[rule["feature"]] == rule["class_a_value"]
        shortcut_a = item[shortcut["name"]] == shortcut["values"][0]
        case["expected_model_failure"] = actual_a != shortcut_a


def tier_default(source, level):
    return json.loads((source / ("default.json" if level == 1 else f"level{level}.json")).read_text())


def unchanged_game(original, response):
    # Paths in the draft are local to its directory and the provider may omit them.
    asset_keys = {"sprites","backgroundImage","backgroundSprite","class0Sprite","class1Sprite"}
    def authored_theme(config):
        return {k:v for k,v in config["theme"].items() if k not in asset_keys}
    return (isinstance(response.get("theme"),dict) and
            response.get("archetype")==original["archetype"] and
            response.get("mechanics")==original["mechanics"] and
            authored_theme(response)==authored_theme(original) and
            all(response.get(k)==original.get(k) for k in ("environment","titleScreen")))


# Scene, floor and palette form one visual specification, including for offline tiers.
SCENES = {
    "alpine_night": ("alpine|mountain|snow|arctic|summit|glacier", "Alpine Summit", "grate", "#101936 #68649a #575982 #233952 #cdebf2"),
    "conservatory": ("conservatory|glasshouse|fern|botanic|forest|garden|orchard|woodland", "Glasshouse", "pavers", "#68a3a3 #fce3a5 #639877 #254f49 #ffe9a5"),
    "noir_street": ("noir|detective|precinct|speakeasy|1920|victorian|historical", "Midnight Precinct", "cobble", "#201f39 #936b76 #514256 #292c40 #ffcc80"),
    "abyssal_reef": ("reef|ocean|abyss|underwater|marine|jellyfish|aquatic|subsea", "Abyssal Reef", "tiles", "#277281 #0a203f #275666 #153749 #84e7d1"),
    "space_observatory": ("space|orbital|airlock|observatory", "Orbital Observatory", "grate", "#111733 #40365d #52476e #24283e #9be4e0"),
    "industrial_lab": ("industrial|laboratory|facility", "Industrial Lab", "tiles", "#293540 #677e82 #465861 #293941 #b3ecd9"),
}


def discard_missing_art(config, directory):
    def available(asset):
        return isinstance(asset, str) and re.fullmatch(r"assets/[\w-]+\.png", asset) and (directory / asset).is_file()

    for item in scenery_items(config):
        for spec in (item, item.get("kind"), item.get("style")):
            if isinstance(spec, dict) and "sprite" in spec and not available(spec["sprite"]):
                spec.pop("sprite")
    theme = config["theme"]
    sprites = theme.get("sprites", {})
    for i in (0, 1):
        for fields, key in ((theme, f"class{i}Sprite"), (sprites, f"class{i}_asset")):
            if key in fields and not available(fields[key]):
                fields.pop(key)
    if not any(key.endswith("_asset") for key in sprites):
        theme.pop("sprites", None)


def scene_from(text):
    setting = re.search(r"(?i)\b(?:set (?:it )?in|takes place in|setting\s*[:=])\s*([^.!?;\n]+)", text)
    clues = sections(text).get("environment") or (setting[1] if setting else text)
    matches = [(match.start(), key) for key, spec in SCENES.items()
               if (match := re.search(spec[0], clues, re.I))]
    return min(matches)[1] if matches else None


def scene_palette(scene):
    return dict(zip(("skyTop", "skyBottom", "horizonPrimary", "horizonSecondary", "accentGlow"),
                    SCENES[scene][3].split()))


QUOTED = r"""["“‘']((?:[^"“”‘’'\n]|(?<=\w)['’](?=\w)){1,90})["”’']"""
NAME = r"[A-Z][\w’-]*(?:[ \t]+[A-Z][\w’-]*){0,4}"


def prompt_title(text):
    fields = sections(text)
    if fields.get("title"):
        return clean_label(fields["title"].splitlines()[0].split(".")[0])
    marker = r"(?i:\b(?:game\s+title|title[d]?|(?:game|sorter|classifier|it)\s+(?:called|named)|rename(?:\s+(?:it|the game))?\s+to)\s*(?:is\s+|to\s+|[:=]\s*)?)"
    explicit = re.search(marker + QUOTED, text) or re.search(marker + "(" + NAME + ")", text)
    if explicit:
        return explicit[1].strip()
    field = re.search(r"(?im)^\s*(?:game\s+)?title\s*[:=]\s*([^.;,\n]+)", text)
    if field:
        return field[1].strip()
    # A quoted subject in a class or terminal list is a label, not a game title.
    if fields:
        return None
    for match in re.finditer(QUOTED, text):
        if not re.search(r"\b(?:classes|class|classify|sort|verdicts|documents|sources|routes|alerts|groups|labels|outcomes|options|cores?|terminal[s]?|sink|versus|vs|and)\b[^.!?\n]*$", text[:match.start()], re.I):
            return match[1].strip()
    return None


def short_label(text):
    label = " ".join(text.split())
    if len(label) <= 22:
        return label
    words = label.split()
    kept = [words[0]]
    for word in words[1:]:
        if len(" ".join([*kept, word])) > 22:
            break
        kept.append(word)
    return " ".join(kept)


def prompt_classes(text):
    fields = sections(text)
    if fields.get("classes"):
        quoted = re.findall(QUOTED, fields["classes"])
        if len(quoted) == 2:
            return [clean_label(name) for name in quoted]
        names = listed_names(fields["classes"])
        if len(names) >= 2:
            return names[:2]
    # Named slots can occur far apart, alongside a quoted setting or game title.
    one_based = re.search(r"(?i)\b(?:class|core|terminal)\s*2\b", text)
    slots = ("(?:a|1)", "(?:b|2)") if one_based else ("(?:a|0)", "(?:b|1)")
    labelled = [re.search(r"(?i:\b(?:class|core|terminal|bay)\s*" + slot +
                          r"\b\s*(?:(?:named|called|is)\s*|[:=–—-]\s*)?)" + QUOTED, text) for slot in slots]
    if all(labelled):
        return [clean_label(match[1]) for match in labelled]
    routed = re.findall(r"(?i:\b(?:to|into)\s+(?:the\s+)?)" + QUOTED, text)
    if len(routed) == 2:
        return [clean_label(name) for name in routed]
    label = "(" + NAME + ")"
    separator = r"\s*(?i:versus|vs\.?|and|from|or|/|,)\s*"
    prefix = r"(?i:\b(?:classes|classify|distinguish|classifying|sorting|sort)\s*(?:are|between)?\s*[:=]?\s*)"
    destinations = r"(?i:\b(?:into|between|named|called|terminals?|cores?|classes)\s+(?:the\s+)?)"
    pair = (re.search(prefix + QUOTED + separator + QUOTED, text)
            or re.search(destinations + QUOTED + separator + QUOTED, text)
            or re.search(prefix + label + separator + label, text)
            or (not fields and re.search(QUOTED + separator + QUOTED, text))
            or re.search(label + r"\s+(?i:versus|vs\.?)\s+" + label, text))
    if pair:
        names = [clean_label(value) for value in pair.groups()]
        if all(names):
            return names
    slots = ("1", "2") if re.search(r"(?i)\bclass\s*2\s*[:=]", text) else ("(?:0|a)", "(?:1|b)")
    names = [named_field(text, r"class\s*" + slot) for slot in slots]
    return names if all(names) else None


def named_field(text, field):
    marker = r"(?i:\b(?:" + field + r")\s*[:=]\s*)"
    match = re.search(marker + QUOTED, text) or re.search(marker + "(" + NAME + ")", text)
    return short_label(match[1]) if match else None


def subject_label(request):
    place = re.search(r"(?i)\b(?:set (?:it )?in|takes place in|(?:setting|theme)\s*[:=]|about)\s+(?:an? |the )?([^.,;!\n]+)", request)
    if place:
        return clean_label(place[1], "Field")
    if fields := sections(request):
        for key in ("environment", "title"):
            if fields.get(key):
                return clean_label(fields[key].splitlines()[0], "Field")
        return "Field"
    subject = place[1] if place else prompt_title(request) or request.partition("\n")[0]
    subject = re.sub(r"(?i)^(?:please )?(?:create|build|design|make) (?:me )?(?:an? )?(?:game (?:about|for) )?", "", subject)
    subject = re.split(r"(?i)\s+with\s+|[.;!]", subject, maxsplit=1)[0]
    words = re.findall(r"[\w’-]+", subject)
    return " ".join(words[:4]).title() or "Field"


def local_title(location, hint, archetype):
    if hint and len(hint.split()) <= 4:
        return " ".join(hint.split())
    suffix = {"sorter": "Relay", "classifier": "Survey", "audit": "Evidence Desk", "threshold": "Alert Desk",
              "retrieval": "Search Desk", "reward": "Workshop", "neighbors": "Vote"}
    return f"{location} {suffix[archetype]}"


def apply_local_prompt(config, request, revision, title_hint, level=1):
    theme = config["theme"]
    patterns = r"(grate|pavers|cobble|planks|tiles|circuit)"
    surface = r"(?:deck|floor|platform|pattern)"
    requested_pattern = (re.search(rf"\b{surface}(?:\s+pattern)?\s*(?:[:=]|of|is|with)?\s*{patterns}\b", request, re.I)
                         or re.search(rf"\b{patterns}\s+{surface}\b", request, re.I))
    requested_scene = scene_from(request)
    title = prompt_title(request)
    if revision and not (title or requested_scene):
        title = theme["title"]
    scene = requested_scene or config.get("environment", {}).get("sceneType") or "industrial_lab"
    if scene not in SCENES:
        scene = "industrial_lab"
    location = subject_label(request)
    if not title:
        title = local_title(location, "" if revision else title_hint, config["archetype"])
    theme["title"] = title
    themed = not revision or bool(requested_scene or re.search(r"(?i)\b(?:set (?:it )?in|setting\s*[:=]|takes place in)\b", request))
    if themed:
        colors = scene_palette(scene)
        room = theme["environment"]
        room.pop("preset", None)
        room.update(setting_name=location, floor_style=SCENES[scene][2], primary_color=colors["horizonSecondary"],
                    secondary_color=colors["horizonPrimary"], accent_color=colors["accentGlow"])
        room["props"] = [dict(name=f"{location} {role}", role=role, shape=shape)
                         for role, shape in (("storage", "crate"), ("marker", "relay"))]
        theme["accent"] = colors["accentGlow"]
        config["environment"] = {"sceneType": scene}
        config.pop("titleScreen", None)
        if "world_physics" in config:
            config["world_physics"]["structures"]["entry"]["label"] = location
    if themed and not requested_scene:
        # Give open-ended settings a stable palette even without a matching scenic preset.
        seed = int.from_bytes(hashlib.sha256(location.encode()).digest()[:2], "big") / 65536
        def tint(lightness, offset=0):
            rgb = colorsys.hls_to_rgb((seed + offset) % 1, lightness, .42)
            return "#" + "".join(f"{round(c * 255):02x}" for c in rgb)
        colors = dict(skyTop=tint(.14), skyBottom=tint(.52), horizonPrimary=tint(.39),
                      horizonSecondary=tint(.23), accentGlow=tint(.76, .35))
        config["environment"]["palette"] = colors
        room.update(primary_color=colors["horizonSecondary"], secondary_color=colors["horizonPrimary"],
                    accent_color=colors["accentGlow"])
    if requested_pattern:
        config.setdefault("environment", {}).setdefault("platform", {})["pattern"] = requested_pattern[1].lower()
    style = re.search(r"(?i)\b(?:layoutStyle|layout style|layout)\s*[:=]\s*([\w-]+)", request)
    if style and style[1].lower() in {p["layoutStyle"] for p in FLOOR_PLANS.values()}:
        config.setdefault("environment", {})["layoutStyle"] = style[1].lower()
    if themed or not revision or title != revision["theme"]["title"]:
        config.setdefault("titleScreen", {})["catchyTitle"] = title
    if config["archetype"] == "sorter":
        cores = re.findall(r"\b(" + NAME + r"\s+[Cc]ore)\b", request)
        sinks = re.findall(r"\b(" + NAME + r"\s+[Ss]ink)\b", request)
        terminals = re.search(r"(?i:\b(?:cores|terminals)\s*[:=]?\s*)" + QUOTED + r"\s*(?:,|and|/)\s*" + QUOTED, request)
        if terminals:
            cores = list(terminals.groups())
        if themed:
            theme.update(setting=f"Route the carrier stream through {location}.", emitterLabel=f"{location} Emitter",
                         coreALabel=f"{location} A", coreBLabel=f"{location} B", sinkLabel=f"{location} Sink")
        names = prompt_classes(request) or cores
        for key, name in zip(("coreALabel", "coreBLabel"), dict.fromkeys(names)):
            theme[key] = name
        if sinks:
            theme["sinkLabel"] = sinks[0]
        fields = {"coreALabel": r"(?:core|terminal)\s*a|left terminal",
                  "coreBLabel": r"(?:core|terminal)\s*b|right terminal",
                  "sinkLabel": "sink", "emitterLabel": "emitter"}
        for key, field in fields.items():
            if name := named_field(request, field):
                theme[key] = name
        for key in ("coreALabel", "coreBLabel", "sinkLabel", "emitterLabel"):
            if key in theme:
                theme[key] = short_label(theme[key])
    elif config["archetype"] == "classifier":
        names = prompt_classes(request)
        if names or themed:
            theme["options"] = names or [f"{location} A", f"{location} B"]
            for i, name in enumerate(theme["options"]):
                theme["class"+str(i)] = {"name": name}
            theme["setting"] = f"In {location}, distinguish {theme['options'][0]} from {theme['options'][1]}."
    else:
        apply_domain_labels(config, request, location if themed else None)
        if themed:
            task = re.sub(r"^At [^,.]+,\s*", "", theme["setting"], flags=re.I)
            theme["setting"] = f"{location} · {task}"

    if not revision:
        derive_task(config, request, level)


def derive_task(config, request, level):
    """Instantiate a solvable tier using the requested setting and the evaluator's inputs."""
    m, t, kind = config["mechanics"], config["theme"], config["archetype"]
    subject = t["environment"]["setting_name"]
    seed = int.from_bytes(hashlib.sha256(request.encode()).digest()[:4], "big")
    if kind == "neighbors":
        target = re.search(r"(?i)\btarget\s*[:=]\s*(-?\d+)", request)
        offset = (int(target[1]) if target else seed % 41) - m["target"]
        m["target"] += offset
        m["positions"] = [x + offset for x in m["positions"]]
        k = re.search(r"(?i)\bk\s*[:=]\s*(\d+)", request)
        if k and 0 < int(k[1]) <= len(m["positions"]):
            m["k"] = int(k[1])
        elif level == 3:
            m["k"] = min(5, len(m["positions"]))
        task = f"Find the {m['k']} nearest observations to {m['target']} at {subject}."
    elif kind == "audit":
        total = 12 + seed % 79
        t["sources"] = [f"The {subject} register lists {total} observations for the first session."]
        if level >= 2:
            t["sources"].append(f"The {subject} register also lists {total//2} observations for a separate session.")
        if level == 3:
            total += 3
            t["sources"].append(f"The signed correction adds three observations to the first session. It supersedes the initial count.")
        t["claims"] = [
            (f"The first {subject} session recorded {total} observations.",
             f"The first {subject} session recorded {total + i + 1} observations.",
             f"The next {subject} session will record {total + i} observations.")[answer]
            for i, answer in enumerate(m["answers"])]
        task = f"Choose the verdict that the {subject} record supports for each claim."
    elif kind == "retrieval":
        names = [label.partition(" — ")[0] for label in t["options"]]
        count = len(names)
        m["order"] = [(i + seed % count) % count for i in m["order"]]
        t["options"] = [name + " — " + (f"{subject} step {m['order'].index(i)+1}."
                        if i in m["order"] else f"Background on {subject}.") for i, name in enumerate(names)]
        task = f"Find the {subject} steps and rank their sources in sequence."
        if level == 3:
            m["order"].reverse()
            task = f"Reconstruct {subject} from the final step back to the first. Exclude background sources."
    elif kind == "reward":
        t["axes"] = f"{subject} output / time / cost"
        if level == 3:
            # A different route now wins. Select a feasible goal from actual score vectors.
            for weights in m["weights"]:
                scores = [sum(a*b for a,b in zip(route, weights)) for route in m["routes"]]
                if scores.count(max(scores)) == 1 and scores.index(max(scores)) != m["goal"]:
                    m["goal"] = scores.index(max(scores))
                    break
        task = f"Adjust the weights so {t['options'][m['goal']]} earns the highest score."
    elif kind == "threshold":
        for key in ("missCost", "falseAlarmCost"):
            match = re.search(rf"(?i)\b{key}\s*[:=]\s*(\d+)", request)
            if match and 1 <= int(match[1]) <= 10:
                m[key] = int(match[1])
        task = f"Choose a cutoff for {subject} that catches at least {m['minHits']} positive records."
    elif kind == "sorter":
        task = f"Route {t.get('lowLabel', 'Low')} to {t['coreALabel']} and {t.get('highLabel', 'High')} to {t['coreBLabel']}."
    else:
        return  # Classifier traits, values and cases are bound by apply_classifier_identity.
    field = {"sorter": "samples", "threshold": "records", "reward": "weights", "audit": "answers"}.get(kind)
    if field:
        # Rotate complete examples, preserving answer indices, thresholds and attainable scores.
        shift = seed % len(m[field])
        m[field] = m[field][shift:] + m[field][:shift]
        if kind == "audit":
            t["claims"] = t["claims"][shift:] + t["claims"][:shift]
    t.update(setting=task, tutorial=task, hint=task)


def apply_domain_labels(config, request, location=None):
    """Rename display values in template order, retaining answer indices and class IDs."""
    kind, theme = config["archetype"], config["theme"]
    markers = {"threshold": "alerts?|classes|outcomes", "audit": "verdicts|decisions",
               "retrieval": "documents|sources|results", "reward": "routes|strategies", "neighbors": "classes|groups"}
    prefix = rf"(?i:\b(?:{markers[kind]}|labels|options)\s*(?:are|called|named|include|[:=])\s*)"
    clause = re.search(prefix + r"([^.;\n]+)", request)
    labels = listed_names(sections(request).get("classes", ""))
    if clause and not labels:
        quoted = re.findall(QUOTED, clause[1])
        labels = quoted if quoted else re.split(r"\s*(?:,|/|\b(?:and|or|versus|vs)\b)\s*", clause[1], flags=re.I)
    if len(labels) < 2:
        labels = prompt_classes(request) or []
    labels = [short_label(label) for label in labels if label.strip()]
    if location and not labels:
        count = len(theme.get("classLabels") or theme["options"])
        labels = [f"{location} {i+1}" for i in range(count)]
    if kind == "neighbors":
        theme["classLabels"].update(dict(zip(theme["classLabels"], labels)))
    else:
        for i, label in enumerate(labels[:len(theme["options"])]):
            # Search results contain the evidence used to rank them after the dash.
            _, sep, evidence = theme["options"][i].partition(" — ")
            theme["options"][i] = label + sep + evidence if kind == "retrieval" else label


def world_presentation(config, request, previous):
    """Complete partial visual specifications; preserve authored values across tier patches."""
    theme = config.get("theme")
    if not isinstance(theme, dict):
        return
    room = theme.get("environment", {})
    if not isinstance(room, dict):
        return
    authored = config.get("environment")
    authored = authored if isinstance(authored, dict) else {}
    prior = (previous or {}).get("environment", {})
    description = f"{theme.get('title','')} {room.get('setting_name','')} {theme.get('setting','')}"
    scene = authored.get("sceneType") or prior.get("sceneType") or scene_from(request) or scene_from(description) or "industrial_lab"
    # Invalid model fields go through schema validation and the normal repair loop.
    selected = scene if isinstance(scene, str) and scene in SCENES else "industrial_lab"
    profiles = {
        "abyssal_reef": ("bubbles spores steel_grating neon_bevel panoramic cyber_mono abyssal_neon", "Marine Survey"),
        "noir_street": ("rain sun_rays noir_concrete brass_trim balanced noir_serif noir_brass", "Investigations Bureau"),
        "alpine_night": ("snow clouds stone_slate stone_curb panoramic field_stencil alpine_console", "Summit Survey"),
        "conservatory": ("dust spores wood_deck wood_trim balanced storybook_bold botanical_parchment", "Field Research"),
        "space_observatory": ("dust stars steel_grating bolted_frame balanced pixel_arcade industrial_steel", "Survey Division"),
        "industrial_lab": ("none neon_glints lab_tile neon_bevel compact cyber_mono industrial_steel", "Research Division"),
    }
    profile, badge = profiles[selected]
    if selected == "industrial_lab" and re.search("forge|volcan|foundry|lava", request, re.I):
        profile, badge = "embers wind_streaks cobblestone iron_railing compact field_stencil industrial_steel", "Materials Division"
    weather, particles, material, trim, layout, font, art = profile.split()
    palette = theme.get("palette") or {}
    if not isinstance(palette,dict) or not isinstance(theme.get("featureLabels",{}),dict) or not isinstance(config.get("mechanics",{}),dict):
        return
    accent = room.get("accent_color", "#8acbc8")
    environment = dict(weather=dict(type=weather, intensity=.45, angle=12, tint=accent),
                       particles=dict(type=particles, density=.35, tint=accent),
                       platform=dict(material=room["floor_style"] if isinstance(room.get("floor_style"),dict) else material, borderStyle=trim, sceneryLayout=layout,
                                     deckFill=room.get("primary_color", "#27383d"), gridLine=room.get("secondary_color", "#405357"),
                                     borderAccent=accent, bayLeftAccent=palette.get("team0", "#77d6cc"),
                                     bayRightAccent=palette.get("team1", "#f2ab79")))
    plan = FLOOR_PLANS.get(config.get("archetype"), {})
    environment.update(sceneType=selected, palette=scene_palette(selected), layoutStyle=plan.get("layoutStyle", "field"))
    architecture = {"sorter": "relay_array", "classifier": "specimen_bay"}.get(config.get("archetype"))
    if architecture:
        environment["architecture"] = architecture
    environment["fixtures"] = {k: plan[k] for k in ("checkpoint", "choice", "nodes") if k in plan}
    environment["platform"]["pattern"] = SCENES[selected][2]
    platform = authored.get("platform", {})
    if isinstance(platform, dict):
        material = platform.get("material", room.get("floor_style"))
        if isinstance(material, dict):
            material = material.get("pattern") or material.get("name")
        aliases = {"steel_grating":"grate", "stone_slate":"pavers", "cobblestone":"cobble", "wood_deck":"planks",
                   "lab_tile":"tiles", "noir_concrete":"cobble"}
        if isinstance(material, str):
            pattern = aliases.get(material, material)
            if pattern in ("grate", "pavers", "cobble", "planks", "tiles", "circuit", "organic", "bricks"):
                environment["platform"]["pattern"] = pattern
                if "material" in platform:
                    platform.setdefault("pattern", pattern)
    words = re.findall(r"[\w’-]+", str(theme.get("title") or badge))[:4]
    if not words:
        words = badge.split()
    if len(words) == 1:
        words.append("Survey")
    rule = config.get("mechanics",{}).get("class_rule")
    core = rule.get("feature") if isinstance(rule,dict) else None
    title = dict(catchyTitle=" ".join(words).upper(), divisionBadge=badge.upper(),
                 tagline=f"Track the {theme.get('featureLabels',{}).get(core,'reliable signal')} and train your classifier to see through the disguise.",
                 fontStyle=font, artStyle=art)
    if config.get("archetype") != "classifier":
        title["tagline"] = theme.get("hint") or theme.get("setting") or badge
    if config.get("archetype") == "sorter":
        title["tagline"] = "Route the carriers and ground the interference."
        location = room.get("setting_name") or theme.get("title") or "Signal"
        conduit_defaults = {
            "emitterLabel": f"{location} Emitter", "coreALabel": f"{location} Alpha",
            "coreBLabel": f"{location} Beta", "sinkLabel": "Static Ground",
            "lowLabel": "Low / Sine", "highLabel": "High / Twin",
            "lowColor": palette.get("team0", "#56e1cc"), "highColor": palette.get("team1", "#ffa86c"),
        }
        prior_theme = (previous or {}).get("theme", {})
        for field, value in conduit_defaults.items():
            theme.setdefault(field, prior_theme.get(field, value))
    for key, defaults in (("environment", environment), ("titleScreen", title)):
        inherited = (previous or {}).get(key, {})
        supplied = config.get(key, {})
        if key == "environment" and isinstance(supplied,dict):
            for layer in ("weather","particles"):
                if isinstance(supplied.get(layer),str):
                    supplied[layer] = {"type":supplied[layer]}
                elif isinstance(supplied.get(layer),dict) and "name" in supplied[layer]:
                    supplied[layer].setdefault("type", supplied[layer].pop("name"))
        config[key] = merge(merge(defaults, inherited), supplied) if isinstance(supplied, dict) else supplied
        if key == "environment" and isinstance(supplied, dict) and "fixtures" in supplied:
            config[key]["fixtures"] = supplied["fixtures"]


def inherit_artwork(config, accepted, *, partial=False):
    """The campaign shares its art direction. Anchors, routing and trait values can vary."""
    theme, prior = config["theme"], accepted.get("theme", {})
    prior = prior if isinstance(prior,dict) else {}
    for key in ("environment","palette","accent","class0","class1","lowColor","highColor"):
        if key in prior:
            theme[key] = merge(theme.get(key), prior[key]) if partial else copy.deepcopy(prior[key])
        elif not partial:
            theme.pop(key, None)
    env = config["environment"]
    spatial = {"anchors", "fixtures", "layoutStyle"}
    # Capture normalized per-tier gameplay traits before copying visual slots.
    entities = env.get("entities")
    traits = [item.get("features") if isinstance(item, dict) else None for item in entities] if isinstance(entities,list) else []
    source = accepted.get("environment")
    if isinstance(source, dict):
        art = {k:v for k,v in source.items() if k not in spatial}
        if not partial:
            for key in env.keys() - art.keys() - spatial:
                env.pop(key)
        config["environment"] = env = merge(env, art) if partial else {**env, **copy.deepcopy(art)}
        if isinstance(env.get("entities"),list):
            for entity, features in zip(env["entities"], traits):
                if isinstance(entity,dict) and features is not None:
                    entity["features"] = features
    if isinstance(accepted.get("titleScreen"), dict):
        config["titleScreen"] = (merge(config.get("titleScreen"), accepted["titleScreen"]) if partial
                                 else copy.deepcopy(accepted["titleScreen"]))


def environment_name(name):
    # Older tier fallbacks appended procedural layout slugs to custom settings.
    return re.sub(r"(?:\s*[·,–—:]\s*|\s+-\s+)(?:space[- ]station|reactor[- ]core)"
                  r"(?: architecture)?\s*$|\s+(?:space[- ]station|reactor[- ]core) architecture\s*$",
                  "", name, flags=re.I)


def tier_base(source, level, previous):
    config = tier_default(source, level)
    if not previous:
        return config
    prior = previous["theme"]
    theme = config["theme"]
    room = copy.deepcopy(prior["environment"])
    for key in ("subtitle", "setting", "tutorial", *UI_KEYS, "hint", "axes", "sources", "classLabels", "features",
                "coreALabel", "coreBLabel", "emitterLabel", "sinkLabel", "lowLabel", "highLabel", "lowColor", "highColor"):
        if key in prior:
            theme[key] = copy.deepcopy(prior[key])
    theme.update(title=prior["title"], environment=room)
    if "options" in prior:
        size = len(theme["options"])
        theme["options"] = (prior["options"] + theme["options"][len(prior["options"]):])[:size]
    if config["archetype"] == "audit":
        theme["options"] = list(prior["options"])
    if config["archetype"] == "neighbors":
        old_classes = list(dict.fromkeys(config["mechanics"]["classes"]))
        mapping = dict(zip(old_classes, list(prior["classLabels"])))
        config["mechanics"]["classes"] = [mapping.get(c, next(iter(prior["classLabels"]))) for c in config["mechanics"]["classes"]]
    return config


def unwrap_config(data):
    while isinstance(data, dict):
        wrapper = next((key for key in ("config", "game", "level") if isinstance(data.get(key), dict)), None)
        if wrapper is None:
            break
        content = data.pop(wrapper)
        data = merge(content, data)
        lift_ui(data, ui_fields(content))
    return data


def unpack_levels(response, level, schema=None):
    try:
        data = strip_metadata(parse_config(response))
    except ValueError:
        # A token cap may cut off a later tier after the anchor object has closed.
        response = completion_text(response)
        match = re.search(r'\{\s*"level' + str(level) + r'"\s*:\s*', response)
        if not match:
            raise
        levels = {}
        decoder = json.JSONDecoder()
        start = match.end()
        key = f"level{level}"
        while True:
            try:
                value, end = decoder.raw_decode(response, start)
            except ValueError:
                if not levels:
                    raise
                break
            levels[key] = strip_metadata(value)
            following = re.match(r'\s*,\s*"(level[123])"\s*:\s*', response[end:])
            if not following:
                break
            key, start = following.group(1), end + following.end()
        data = levels
    if not isinstance(data, dict):
        return {}
    data = unwrap_config(data)
    levels = data.pop("levels", None)
    if isinstance(levels, list) and all(str(n) in ("1", "2", "3") for n in levels):
        data["levels"] = [int(n) for n in levels]
    elif isinstance(levels, list):
        levels = [unwrap_config(entry) for entry in levels if isinstance(entry, dict)]
        first_tier = level if len(levels) == 1 else 1
        levels = {f"level{entry.get('tier',entry.get('level',number))}": entry
                  for number,entry in enumerate(levels, first_tier)}
    if isinstance(levels, dict):
        for number in (1, 2, 3):
            key = f"level{number}"
            entry = levels.get(key, levels.get(str(number)))
            if entry is not None:
                data.setdefault(key, entry)
    if any(f"level{n}" in data for n in (1, 2, 3)):
        data.setdefault(f"level{level}", {})
        # A tier may refer to IDs declared once on the campaign envelope.
        identities = {}
        identity_keys = {"classes", "categories", "cores", "terminals", "nodes"}
        for owner in (data, data.get("theme"), data.get("mechanics")):
            if isinstance(owner, dict):
                identities.update({k:owner[k] for k in owner.keys() & identity_keys})
        if schema is not None:
            normalize_aliases(data, schema)
        for number in (1, 2, 3):
            entry = data.get(f"level{number}")
            if not isinstance(entry, dict):
                continue
            entry = data[f"level{number}"] = unwrap_config(entry)
            if schema is not None:
                if not any(isinstance(owner, dict) and owner.keys() & identity_keys
                           for owner in (entry, entry.get("theme"), entry.get("mechanics"))):
                    entry.update(copy.deepcopy(identities))
                normalize_aliases(entry, schema)
            for key in ("theme", "mechanics", "environment", "titleScreen"):
                if isinstance(data.get(key), dict):
                    entry[key] = merge(data[key], entry[key]) if isinstance(entry.get(key), dict) else copy.deepcopy(data[key])
    elif schema is not None:
        normalize_aliases(data, schema)
    return data


def generate(client, archetype, topic, theme, level, *, previous=None, root=ROOT, log=LOG, generate_sprites=False,
             revision=None, instruction=None, progress=None, raise_on_failure=False, output_dir=None, animated_sprites=None, bundle=None, inherited_providers=None, revision_levels=None):
    generate_sprites = generate_sprites or animated_sprites is True
    started = monotonic()
    source = GAMES / archetype / "source"
    exemplar = tier_default(source, level)
    schema = level_schema(source)
    run_id = uuid4().hex
    timestamp = datetime.now(timezone.utc).isoformat()
    common = dict(archetype=archetype, topic=topic, theme=theme, level=level, model=client.model,
                  prompt_version=PROMPT_VERSION, timestamp=timestamp)
    action = "Regenerating" if previous else "Generating"
    print(f"{action} Level {level} for {archetype}", flush=True)
    previous_config = json.loads(previous.read_text()) if previous else None
    prior_presentation = previous_config
    if previous and previous.with_suffix(".meta.json").is_file():
        previous_meta = json.loads(previous.with_suffix(".meta.json").read_text())
        if inherited_providers is None:
            inherited_providers = previous_meta.get("asset_providers")
        if "base_environment" in previous_meta:
            prior_presentation = dict(previous_config, environment=previous_meta["base_environment"])
    providers = dict(inherited_providers or {})
    provider_errors = []
    sprite_error = None
    prior_tier = int(previous.stem[-1]) if previous and re.search(r"_L[123]$",previous.stem) else 1
    label_source = previous_config
    if previous and archetype == "Feature-Classifier":
        prefix = previous.stem.rsplit("_L",1)[0]
        for sibling in previous.parent.glob(prefix+"_L[123].json"):
            if sibling.stem.endswith(f"_L{level}"):
                continue
            accepted = json.loads(sibling.read_text())
            if len(accepted["mechanics"]["features"]) > len(label_source["mechanics"]["features"]):
                # Later tiers also name the noise feature, which Level 1 omits.
                label_source = accepted
    request = instruction or (theme + "\n" + topic).strip()
    template = copy.deepcopy(revision) if revision else tier_base(source, level, previous_config)
    if not previous_config and not revision:
        apply_local_prompt(template, request, None, theme, level)
        template["theme"]["subtitle"] = topic.strip()
    elif previous_config and (bundle or {}).get("_derived_task") and not revision:
        # Carry prompt-derived examples forward at the new tier's own difficulty.
        next_tier = tier_default(source, level)
        apply_local_prompt(next_tier, bundle["_derived_task"], None, theme, level)
        template["mechanics"] = next_tier["mechanics"]
        for key in ("setting", "hint", "tutorial", "options", "classLabels", "claims", "sources", "axes"):
            if key in next_tier["theme"]:
                template["theme"][key] = next_tier["theme"][key]
    elif previous_config and bundle is not None and not revision and not bundle.get("_physics_revision"):
        derive_task(template, request, level)
    fallback_reason = None
    failures = []
    api_errors = []
    output = None
    recoverable = False
    fallback_for_schema = False
    repair = None
    validation_failure = None
    prior_patch = {}
    for attempt in range(1, 5):
        local = fallback_for_schema or attempt == 4
        if local and not (recoverable or fallback_for_schema):
            break
        if not local and (bundle is None or not previous):
            if progress:
                progress("Generating campaign" if bundle is not None else f"Level {level} · generating config · attempt {attempt}/3")
            print(f"Level {level}: waiting for {client.model}", flush=True)
        recoverable = False
        entry = None
        try:
            physics_patch = None
            if local:
                fallback_reason = (f"Level {level} response failed validation ({validation_failure}). "
                                   "Using the local tier template." if validation_failure else
                                   "No usable gateway completion. Using the local tier template.")
                if progress:
                    progress(fallback_reason)
                original = (revision_levels or {}).get(level) if (bundle or {}).get("_physics_revision") else None
                config = copy.deepcopy(original or template)
                if fallback_for_schema and bundle is not None and not previous:
                    bundle.pop("_shared_physics", None)
                if fallback_for_schema and previous and bundle is None and not revision:
                    derive_task(config, request, level)
                if revision:
                    apply_local_prompt(config, request, revision, theme, level)
                if not previous_config and not revision:
                    config.pop("world_physics", None)
                    config.pop("tilemap", None)
                    if bundle is not None:
                        bundle["_derived_task"] = request
                if bundle is not None and instruction:
                    bundle["_cue_request"] = instruction
            elif bundle is None or not previous or repair:
                campaign_request = bundle is not None and repair is None
                messages = build_messages(source, archetype, topic, instruction or theme, level,
                                          revision or label_source, generate_sprites, prior_tier,
                                          bundle=campaign_request, revision=revision is not None, repair=repair)
                response = client.complete(messages, single_request=bundle is not None)
                if bundle is not None:
                    levels = unpack_levels(response, level, schema)
                    key = f"level{level}"
                    if repair:
                        correction = levels.get(key,levels)
                        bundle[key] = merge(bundle.get(key,{}),correction)
                    else:
                        bundle.update(levels if key in levels else {key:levels})
            if not local and bundle is None:
                config = unpack_levels(response, level, schema)
                if f"level{level}" in config:
                    envelope = config
                    config = envelope[f"level{level}"]
                    lift_ui(config, ui_fields(envelope))
                if isinstance(config, dict):
                    config = merge(prior_patch, config)
                    prior_patch = copy.deepcopy(config)
            elif not local:
                key = f"level{level}"
                entry = bundle.get(key)
                shared_ui = ui_fields(bundle)
                lift_ui(entry, shared_ui)
                normalize_aliases(entry, schema)
                if isinstance(entry, dict):
                    if archetype in ("Feature-Classifier", "Signal-Sorter"):
                        coerce_schema_values(entry, schema)
                    for key in entry.keys() - schema["properties"].keys():
                        del entry[key]
                if (isinstance(entry, dict) and entry.get("archetype") in (archetype, exemplar["archetype"])
                        and set(entry) <= {"archetype", "theme", "world_physics", "tilemap","environment","titleScreen"}):
                    entry.pop("archetype")
                if revision and isinstance(entry, dict) and isinstance(entry.get("world_physics"), dict):
                    # Providers sometimes echo the complete original along with a physical edit.
                    if unchanged_game(revision,entry):
                        geometry = edits_since(revision.get("world_physics",{}),entry["world_physics"])
                        entry = {k:entry[k] for k in ("tilemap",) if k in entry and entry[k]!=revision.get(k)}
                        entry["world_physics"] = geometry
                original = revision
                if previous and bundle.get("_physics_revision"):
                    original = (revision_levels or {}).get(level)
                base = copy.deepcopy(original or template)
                if previous and not isinstance(entry, dict):
                    config = base
                elif (isinstance(entry, dict) and entry and set(entry) <= {"theme","world_physics","tilemap","environment","titleScreen"}
                      and isinstance(entry.get("theme", {}), dict)):
                    physics_patch = entry.get("world_physics")
                    if not previous and (physics_patch is not None or "tilemap" in entry):
                        bundle["_shared_physics"] = physics_patch or {}
                        bundle["_physics_revision"] = bool(revision and not any(entry.get(k) for k in ('theme','environment','titleScreen')))
                    base["tilemap"] = entry.get("tilemap")
                    base.pop("world_physics", None)
                    if not previous and not revision:
                        if entry.get("theme", {}).get("options"):
                            for field in ("class0", "class1"):
                                base["theme"].pop(field, None)
                        if entry.get("theme", {}).get("title"):
                            base.pop("titleScreen", None)
                    for field, value in entry.get("theme", {}).items():
                        if isinstance(value, dict) and isinstance(base["theme"].get(field), dict):
                            base["theme"][field].update(value)
                        else:
                            base["theme"][field] = value
                    for field in ("environment","titleScreen"):
                        if field in entry:
                            base[field] = merge(base.get(field, {}), entry[field])
                    config = base
                else:
                    config = entry
        except APIError as exc:
            category, error = "api_error", str(exc)
            api_errors.append({"attempt": attempt, "message": error})
            recoverable = True
        except ValueError as exc:
            category, error = "json_parse_error", str(exc)
            recoverable = True
        else:
            baseline = copy.deepcopy(template)
            normalize_required_ui(config, exemplar, archetype)
            authored_theme = config.get("theme") if isinstance(config, dict) else None
            if isinstance(authored_theme, dict) and (authored_theme.get("options") or authored_theme.get("classLabels")):
                for key in baseline["theme"].keys() - exemplar["theme"].keys():
                    baseline["theme"].pop(key)
                if not previous_config and not revision:
                    baseline["mechanics"] = exemplar["mechanics"]
            if isinstance(authored_theme, dict) and authored_theme.get("title"):
                baseline.pop("environment", None)
                baseline.pop("titleScreen", None)
            config = normalize_level(config, baseline, level, schema)
            repair_gameplay(config, level, exemplar)
            normalize_required_ui(config, exemplar, archetype)
            if not previous and not local and level != 1 and isinstance((bundle or {}).get("level1"),dict):
                # Studio may open a campaign revision at L2 or L3. L1 still owns the supplied art.
                cover = copy.deepcopy(bundle["level1"])
                prune_structures(cover, schema)
                prune_structures(config, schema)
                inherit_artwork(config, cover, partial=True)
            retained_level = None
            if (bundle or {}).get("_physics_revision"):
                retained_level = revision or (revision_levels or {}).get(level)
            if isinstance(config, dict) and isinstance(config.get("theme"),dict) and isinstance(config.get("archetype"),str):
                defaults = default_world(config, level, instruction or theme)
                shared = {} if fallback_for_schema else (bundle or {}).get("_shared_physics", {})
                if revision:
                    defaults = merge(defaults,revision.get("world_physics", {}))
                elif previous_config and (bundle or {}).get("_physics_revision") and level in (revision_levels or {}):
                    defaults = merge(defaults,revision_levels[level].get("world_physics", {}))
                elif previous_config and not shared:
                    accepted = previous_config.get("world_physics", {})
                    if accepted != default_world(previous_config,prior_tier):
                        defaults = merge(defaults,accepted)
                patch = config.get("world_physics", {}) if physics_patch is None else physics_patch
                if previous_config and bundle is not None and (not isinstance(entry,dict) or local):
                    patch = {}
                    config.pop("tilemap",None)
                config["world_physics"] = patch_world(defaults,merge(shared,patch))
                world = config["world_physics"]
                if isinstance(world,dict) and isinstance(world.get("obstacles"),list):
                    world["obstacles"] = world["obstacles"][:2]
                if previous_config and bundle is not None and local and attempt == 3 and not patch:
                    # A shared obstacle may fit the anchor but intersect a sibling's own checkpoint.
                    config["world_physics"] = copy.deepcopy(previous_config["world_physics"])
            if previous_config and not retained_level and isinstance(config, dict) and isinstance(config.get("theme"), dict):
                identity = previous_config["theme"]
                config["theme"]["title"] = identity["title"]
                if archetype == "Signal-Sorter":
                    for key in ("emitterLabel", "coreALabel", "coreBLabel", "sinkLabel"):
                        if key in identity:
                            config["theme"][key] = identity[key]
                if "subtitle" in identity:
                    config["theme"]["subtitle"] = identity["subtitle"]
                else:
                    config["theme"].pop("subtitle", None)
            if archetype == "Feature-Classifier":
                try:
                    normalize_classifier_labels(config)
                except (KeyError, AttributeError, TypeError):
                    pass  # Structural errors go through the normal schema repair.
            if archetype == "Feature-Classifier" and not retained_level:
                try:
                    if label_source:
                        inherit_classifier_labels(config, label_source)
                    if bundle is not None and instruction:
                        bundle["_cue_request"] = instruction
                    cue_request = instruction or (bundle or {}).get("_cue_request") or f"{topic}\n{theme}"
                    apply_classifier_identity(config, exemplar, previous_config, cue_request)
                    annotate_classifier_cases(config["mechanics"])
                except (KeyError, TypeError, AttributeError, IndexError):
                    pass  # The validator reports incomplete structures in the repair prompt.
            if isinstance(config, dict):
                if archetype == "Feature-Classifier" and isinstance(config.get("theme"), dict):
                    compact_classifier_cues(config["theme"])
                world_presentation(config, instruction or f"{topic} {theme}", prior_presentation)
                if previous_config and isinstance(config.get("environment"),dict) and isinstance(config.get("theme"),dict):
                    prune_structures(config, schema)
                    inherit_artwork(config, previous_config)
            rows = config.pop("tilemap",None) if isinstance(config,dict) else None
            prune_structures(config, schema)
            error = validate(source, archetype, config, level, normalized=True)
            if error is None:
                if not valid_tilemap(rows, level):
                    rows = curated_tilemap(config["world_physics"],level)
                    if not valid_tilemap(rows, level):
                        rows = tier_default(source,level)["tilemap"]
                config["tilemap"] = clear_walking_lanes(rows,config["world_physics"])
            if error is None and "environment" not in config["theme"]:
                error = "$.theme.environment: Supply the complete theme.environment for the requested setting."
            if error is None and "layout" not in config["theme"]["environment"]:
                error = "$.theme.environment.layout: Select theme.environment.layout from the architectural layouts in the schema."
            if error is None:
                # Siblings can be generated in any order. Each starts with the authored
                # colors and anchors, before this tier's station positions are applied.
                evolve = not retained_level and not revision
                base_environment = copy.deepcopy(config["environment"]) if evolve else None
                finalize_level(config, level, FLOOR_PLANS[config["archetype"]], evolve=evolve)
                # Only use paths produced by the image stage.
                for field in ("backgroundImage","backgroundSprite","class0Sprite","class1Sprite"):
                    config["theme"].pop(field,None)
                print(f"Level {level} validation passed", flush=True)
                slug = re.sub(r"[^a-z0-9]+", "-", f"{topic}-{theme}".lower()).strip("-")[:70] or "activity"
                # Keep each pair together without overwriting earlier research runs.
                stem = previous.stem.rsplit("_L", 1)[0] if previous else f"{slug}-{run_id}"
                output = (output_dir or root / "generated" / archetype) / f"{stem}_L{level}.json"
                output.parent.mkdir(parents=True, exist_ok=True)
                meta = dict(common, schema_version="v1", attempts=min(attempt, 3), run_id=run_id)
                if base_environment is not None:
                    meta["base_environment"] = base_environment
                if fallback_reason:
                    meta["fallback_reason"] = fallback_reason
                    print(fallback_reason, flush=True)
                if generate_sprites and not previous:
                    if progress:
                        progress(f"Level {level} · generating character sprites")
                    try:
                        sprite_error = attach_sprites(config, previous_config, source, archetype, level, output.parent, stem, animated_sprites, providers, provider_errors)
                    except ImageGenerationError as exc:
                        sprite_error = str(exc)
                    if sprite_error:
                        meta["sprite_error"] = sprite_error
                        print(f"Warning: {sprite_error}", file=sys.stderr)
                elif revision or previous_config:
                    retained = (previous_config or revision)["theme"]
                    config["theme"].pop("sprites", None)
                    if retained.get("sprites"):
                        config["theme"]["sprites"] = copy.deepcopy(retained["sprites"])
                    for field in ("backgroundSprite", "backgroundImage"):
                        if retained.get(field):
                            config["theme"][field] = retained[field]
                    for i in (0,1):
                        asset = retained.get(f"class{i}Sprite") or retained.get("sprites", {}).get(f"class{i}_asset")
                        if asset:
                            config["theme"][f"class{i}Sprite"] = asset
                else:
                    config["theme"].pop("sprites", None)
                discard_missing_art(config, output.parent)
                for slot, field in (("class0","class0Sprite"), ("class1","class1Sprite"), ("backgroundSprite","backgroundSprite")):
                    if not config["theme"].get(field):
                        providers[slot] = "procedural"
                meta["asset_providers"] = providers
                meta["provider_errors"] = provider_errors
                if previous:
                    meta[f"source_level{prior_tier}_file"] = str(previous.relative_to(root))
                for path, data in [(output.with_suffix(".meta.json"), meta), (output, config)]:
                    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
                    print(f"Saved {path}", flush=True)
                break
            print(f"Level {level} validation failed", flush=True)
            category = "schema_validation_error"
            validation_failure = error.splitlines()[0]
            if len(validation_failure) > 320:
                validation_failure = validation_failure[:160] + "…" + validation_failure[-159:]
            if archetype in ("Feature-Classifier","Signal-Sorter"):
                fallback_for_schema = attempt >= (2 if bundle is not None or level > 1 else 3)
            else:
                fallback_for_schema = bundle is not None or level in (2, 3)
        failures.append(category)
        print(f"Attempt {attempt}: {category}: {error}", file=sys.stderr)
        if local:
            break
        if bundle is not None and recoverable:
            # One gateway request per campaign, including timeouts and unusable JSON.
            fallback_for_schema = True
        if recoverable and bundle is None and attempt < 3:
            sleep(1.5 * attempt)
        repair = f"{category}: {error}"
    attempt = min(attempt, 3)
    record = dict(common, run_id=run_id, is_regeneration=previous is not None, attempts=attempt,
                  passed=output is not None, first_pass_success=output is not None and attempt == 1,
                  failure_categories=failures, latency_ms=round((monotonic()-started)*1000))
    if output:
        if fallback_reason:
            record["fallback_reason"] = fallback_reason
        record["asset_providers"] = providers
        record["provider_errors"] = provider_errors
    if sprite_error is not None:
        record["sprite_error"] = sprite_error
    if api_errors:
        record["api_errors"] = api_errors
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf8") as stream:
        stream.write(json.dumps(record) + "\n")
    if not output and raise_on_failure:
        raise APIError(f"Level {level} failed after {attempt} attempts: {error}")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archetype", choices=ARCHETYPES, default="Feature-Classifier")
    parser.add_argument("--topic", required=True)
    parser.add_argument("--theme", required=True)
    parser.add_argument("--level", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--regenerate-level", type=int, choices=[2, 3])
    parser.add_argument("--generate-sprites", action="store_true", help="Generate two themed characters and their arena background")
    args = parser.parse_args()
    load_env(ROOT / ".env")
    if args.regenerate_level and args.level != 1:
        parser.error("--regenerate-level requires --level 1")
    client = LLMClient()
    inputs = client, args.archetype, args.topic, args.theme
    bundle = {} if args.regenerate_level else None
    path = generate(*inputs, args.level, generate_sprites=args.generate_sprites, bundle=bundle)
    if path and args.regenerate_level:
        first = path
        for tier in range(2, args.regenerate_level + 1):
            path = generate(*inputs, tier, previous=first, generate_sprites=args.generate_sprites, bundle=bundle)
            if not path:
                break
    return 0 if path else 1


if __name__ == "__main__":
    sys.exit(main())
