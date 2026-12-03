"""Normalize the shape of a parsed level before applying its archetype schema."""
from copy import deepcopy
import re


def _placeholder(value):
    return isinstance(value, dict) and bool(value) and all(k.startswith("$") for k in value)


def strip_metadata(value):
    if isinstance(value, dict):
        return {k: strip_metadata(v) for k, v in value.items() if not k.startswith("$") and not _placeholder(v)}
    if isinstance(value, list):
        return [strip_metadata(item) for item in value if not _placeholder(item)]
    return value


def _object(value):
    return value if isinstance(value, dict) else {}


def _collect_features(node, fields, cues):
    """Move cue aliases while leaving declared structural fields to their validator."""
    result = {}
    for alias in ("traits", "signals", "attributes", "cues", "features"):
        if isinstance(node.get(alias), dict):
            result.update(node.pop(alias))
    for key in list(node):
        if key not in fields and (key in cues or re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+", key)):
            result.setdefault(key, node.pop(key))
    return result


def _classifier_features(payload, mechanics):
    # A keyed scoring definition has the same meaning as a named array entry.
    owner = mechanics if "features" in mechanics else payload
    definitions = owner.get("features")
    if isinstance(definitions, dict) and definitions and all(
            isinstance(v, dict) and "values" in v and "role" in v for v in definitions.values()):
        definitions = [dict(spec, name=name) for name, spec in definitions.items()]
    if not isinstance(definitions, list):
        return
    mechanics["features"] = definitions
    payload["mechanics"] = mechanics
    if owner is payload:
        del payload["features"]
    names = {f["name"] for f in definitions if isinstance(f, dict) and isinstance(f.get("name"), str)}
    cases = mechanics.get("curveballs")
    if not names or not isinstance(cases, list):
        return
    fields = {"id", "expected_model_failure", "item"}
    for case in cases:
        if not isinstance(case, dict):
            continue
        cues = _collect_features(case, fields, names)
        item = case.setdefault("item", {})
        if isinstance(item, dict):
            for key in names.intersection(cues):
                item.setdefault(key, cues.pop(key))
            for key in item.keys() - names:
                cues[key] = item.pop(key)
        if cues:
            case["features"] = cues


def normalize_aliases(payload, schema):
    """Canonicalize provider fields before a partial response is merged with a tier."""
    if not isinstance(payload, dict):
        return
    fields = schema["properties"]
    theme = _object(payload.get("theme"))
    mechanics = _object(payload.get("mechanics"))
    env = _object(payload.get("environment"))
    room = _object(theme.get("environment"))
    # The most local authoring location wins. Never override a canonical field.
    for node in (env, room, theme, mechanics, payload):
        if "material" in node:
            platform = env.setdefault("platform", {})
            _object(platform).setdefault("material", node.pop("material"))
        if "entities" in node and node is not env:
            env.setdefault("entities", node.pop("entities"))
    for layer in ("weather", "particles", "particleConfig"):
        effects = _object(env.get(layer))
        if type(effects.get("pulse")) in (int, float):
            effects.setdefault("pulseHz", effects.pop("pulse"))
    if env:
        payload["environment"] = env
    for slot in ("class0", "class1"):
        if slot in theme and slot in fields["theme"]["properties"]:
            prune_structures(theme[slot], fields["theme"]["properties"][slot])

    if "features" in fields["mechanics"]["properties"]:
        _classifier_features(payload, mechanics)

    features = {}
    for node, allowed in ((payload, fields), (env, fields["environment"]["properties"]),
                          (mechanics, fields["mechanics"]["properties"]), (theme, fields["theme"]["properties"])):
        features.update(_collect_features(node, allowed, {"pulse"}))
    if features:
        if isinstance(payload.get("theme"), str):
            theme["title"] = payload["theme"]
        theme["features"] = features
        payload["theme"] = theme


def prune_structures(value, schema):
    """Drop extras only where the inlined schema closes an object."""
    if isinstance(value, list):
        for child in value:
            prune_structures(child, schema.get("items", {}))
    if not isinstance(value, dict):
        return
    # Visual descriptors can be either strings or objects.
    schema = next((s for s in schema.get("oneOf", []) if s.get("type") == "object"), schema)
    fields = schema.get("properties", {})
    extra = schema.get("additionalProperties", True)
    if fields.get("features", {}).get("type") == "object":
        features = _collect_features(value, fields, {"pulse", "material"})
        if features:
            value["features"] = features
    for key in list(value):
        child_schema = fields.get(key, extra)
        if child_schema is False:
            del value[key]
        elif isinstance(child_schema, dict):
            prune_structures(value[key], child_schema)


def normalize_level(payload, defaults, level, schema=None):
    result = strip_metadata(payload) if isinstance(payload, dict) else {}
    if schema is not None:
        normalize_aliases(result, schema)
    for key in ("theme", "mechanics", "environment", "titleScreen"):
        value = result.get(key)
        if isinstance(value, str) and value.strip() and key in ("theme", "titleScreen"):
            value = {"title" if key == "theme" else "catchyTitle": value.strip()}
        base = deepcopy(defaults.get(key, {}))
        if isinstance(value, dict):
            base.update(value)
        result[key] = base
    result.setdefault("archetype", defaults["archetype"])
    if schema and "features" in schema["properties"]["mechanics"]["properties"]:
        # Partial tier patches can inherit the feature definitions for their cases.
        _classifier_features(result, result["mechanics"])
    # Neighbor IDs are data, so a missing half must use the IDs from the supplied half.
    if result["archetype"] == "neighbors":
        classes = result["mechanics"].get("classes")
        labels = result["theme"].get("classLabels")
        if isinstance(classes, list) and all(isinstance(key, str) for key in classes) and isinstance(labels, dict):
            ids = list(dict.fromkeys(classes))
            authored_theme = (payload or {}).get("theme") if isinstance(payload, dict) else None
            authored_mechanics = (payload or {}).get("mechanics") if isinstance(payload, dict) else None
            if not isinstance(authored_theme, dict) or "classLabels" not in authored_theme:
                names = list(labels.values())
                result["theme"]["classLabels"] = {key: labels.get(key, names[i] if i < len(names) else key)
                                                  for i, key in enumerate(ids)}
            elif labels and (not isinstance(authored_mechanics, dict) or "classes" not in authored_mechanics):
                names = list(labels)
                mapping = {key: names[i % len(names)] for i, key in enumerate(ids)}
                result["mechanics"]["classes"] = [mapping[key] for key in classes]
    tiers = result.get("levels")
    result["levels"] = (list(dict.fromkeys(tiers)) if isinstance(tiers, list) and tiers
                        and all(type(n) is int and 1 <= n <= 3 for n in tiers) else [level])
    return result


def finalize_level(config, level, plan, *, evolve):
    """Apply presentation rules after structural validation, retaining the validated gameplay IDs."""
    if __package__:
        from .labels import normalize_display
        from .progression import entity_visuals, stage_environment
    else:
        from labels import normalize_display
        from progression import entity_visuals, stage_environment
    normalize_display(config)
    if evolve:
        stage_environment(config, plan, level)
    entity_visuals(config)
