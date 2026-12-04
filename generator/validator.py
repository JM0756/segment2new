"""Normalize the shape of a parsed level before applying its archetype schema."""
from copy import deepcopy
from math import isfinite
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


def _label(value):
    if isinstance(value, dict):
        value = next((value[k] for k in ("label", "displayName", "name", "id", "slug") if value.get(k)), "")
    return str(value).strip() if isinstance(value, (str, int)) else ""


def _entries(value):
    if isinstance(value, dict):
        return [
            dict(v, id=v.get("id", k)) if isinstance(v, dict) else {"id": k, "label": v}
            for k, v in value.items()
        ]
    return value if isinstance(value, list) else []


def _side(value, definitions):
    key = _label(value).casefold()
    for index, entry in enumerate(definitions[:2]):
        names = [_label(entry), *(_object(entry).get(k) for k in ("id", "slug", "name", "label"))]
        if key and (key == _identifier(_object(entry)) or
                    any(key == str(name).casefold() for name in names if name is not None)):
            return index
    key = re.sub(r"[\s_-]", "", key)
    if key in ("a", "0", "low", "alpha", "classa", "corea", "left"):
        return 0
    if key in ("b", "1", "high", "beta", "classb", "coreb", "right"):
        return 1
    return None


def _field_value(record, keys):
    return next((record[key] for key in keys if key in record), None)


def _identifier(record):
    value = record.get("id") or record.get("slug")
    return str(value) if value else re.sub(r"[^\w]+", "-", _label(record).casefold()).strip("-")


def _feature_specs(raw):
    if isinstance(raw, list):
        return raw
    if not isinstance(raw, dict) or not raw:
        return None
    specs = []
    for name, entry in raw.items():
        if isinstance(entry, dict) and "values" in entry:
            specs.append({"name": name, **entry})
        elif isinstance(entry, list) and entry and all(isinstance(s, str) for s in entry):
            specs.append({"name": name, "values": entry})
        else:
            return None  # Free-form trait maps are handled by _collect_features.
    return specs


def _game_aliases(payload, theme, mechanics, kind):
    def take(*keys):
        for node in (mechanics, theme, payload):
            for key in keys:
                if key in node:
                    return node.pop(key)
        return None

    if kind == "classifier":
        classes = _entries(take("classes", "categories"))
        if classes:
            theme.setdefault("options", [_label(entry) for entry in classes[:2]])
        for key in ("features", "signals", "cues"):
            for node in (mechanics, payload, theme):
                raw = node.get(key)
                if key == "features" and node is theme and isinstance(raw, dict):
                    continue
                specs = _feature_specs(raw)
                if specs is None:
                    continue
                del node[key]
                for spec in specs:
                    if isinstance(spec, dict) and (identifier := spec.get("id") or spec.get("slug")):
                        if spec.get("name") and spec["name"] != identifier:
                            spec.setdefault("label", spec["name"])
                        spec["name"] = str(identifier)
                    elif isinstance(spec, dict) and _label(spec):
                        spec.setdefault("name", _label(spec))
                mechanics.setdefault("features", specs)
                break
            if isinstance(mechanics.get("features"), list):
                break
        items = take("fieldTest", "specimens", "items", "cases")
        if isinstance(items, dict):
            container = _field_value(items, ("cases", "items", "specimens"))
            if container is not None:
                items = container
        if isinstance(items, (list, dict)):
            mechanics.setdefault("curveballs", _entries(items))
        cases = _entries(mechanics.get("curveballs"))
        if isinstance(mechanics.get("curveballs"), dict):
            mechanics["curveballs"] = cases
        for case in cases:
            if isinstance(case, dict):
                if not isinstance(case.get("item"), dict):
                    for key in ("features", "cues", "signals", "traits", "attributes"):
                        if isinstance(case.get(key), dict):
                            case["item"] = case.pop(key)
                            break
                target = _field_value(case, ("target", "class", "classId", "groundTruth", "ground_truth", "label"))
                if target is not None:
                    side = _side(target, classes or _entries(theme.get("options")))
                    if side is not None:
                        case["target"] = side
    elif kind == "sorter":
        terminals = _entries(take("cores", "terminals", "nodes"))
        cores = [None, None]
        unnamed = []
        for terminal in terminals:
            descriptor = _object(terminal)
            key = re.sub(r"[\s_-]", "", _identifier(descriptor).lower())
            role = str(descriptor.get("role", "")).lower()
            if key in ("sink", "ground", "groundsink") or role == "sink":
                theme.setdefault("sinkLabel", _label(terminal))
            elif key in ("emit", "emitter") or role == "emitter":
                theme.setdefault("emitterLabel", _label(terminal))
            elif key in ("corea", "coreb", "alpha", "beta", "low", "high"):
                cores[int(key in ("coreb", "beta", "high"))] = terminal
            elif role in ("filter", "switch", "inverter", "relay") or key in ("flt", "inv"):
                continue
            else:
                unnamed.append(terminal)
        for index in range(2):
            if cores[index] is None and unnamed:
                cores[index] = unnamed.pop(0)
        for key, entry in zip(("coreALabel", "coreBLabel"), cores):
            if _label(entry):
                theme.setdefault(key, _label(entry))
        packets = take("packets", "waves", "items")
        if isinstance(packets, dict):
            packets = packets.get("packets", packets.get("items", list(packets.values())))
        if isinstance(packets, list):
            samples = []
            targets = cores if any(cores) else [theme.get("coreALabel"), theme.get("coreBLabel")]
            for wave in packets:
                batch = wave.get("packets", wave.get("items", [wave])) if isinstance(wave, dict) else wave
                for packet in batch if isinstance(batch, list) else [batch]:
                    band = packet
                    if isinstance(packet, dict):
                        band = _field_value(packet, ("target", "core", "terminal", "node", "band", "type", "label"))
                    side = _side(band, targets)
                    samples.append(len(samples) % 2 if side is None else side)
            mechanics.setdefault("samples", samples)


def repair_gameplay(config, level, defaults):
    """Complete the evaluator's fixed-size inputs using the supplied identities and cue values."""
    if __package__:
        from .prompts import CLASSIFIER, KNOBS
    else:
        from prompts import CLASSIFIER, KNOBS
    m, theme, kind = config["mechanics"], config["theme"], defaults["archetype"]
    if kind == "sorter":
        count = KNOBS["Signal-Sorter"][1][level - 1]
        supplied = _entries(m.get("samples"))
        samples = [_side(v, [theme.get("coreALabel"), theme.get("coreBLabel")]) for v in supplied[:count]]
        samples = [i % 2 if v is None else v for i, v in enumerate(samples)]
        while len(samples) < count:
            samples.append(len(samples) % 2)
        if len(set(samples)) == 1:
            samples[-1] = 1 - samples[0]
        m["samples"] = samples
        try:
            m["pace"] = min(3, max(0.5, float(m["pace"])))
        except (TypeError, ValueError):
            m["pace"] = defaults["mechanics"]["pace"]
        return
    if kind != "classifier":
        return
    count, sizes, biases, cases = CLASSIFIER[level]
    options = [_label(c) for c in _entries(theme.get("options"))[:2]]
    theme["options"] = [
        (options[i] if i < len(options) and options[i] else f"Class {'AB'[i]}") for i in range(2)
    ]
    roles = ("true", "spurious", "noise")[:count]
    rule = _object(m.get("class_rule"))
    raw_cases = _entries(m.get("curveballs"))
    assigned, pending, order = {}, [], {}
    for raw in _entries(m.get("features")):
        spec = dict(raw) if isinstance(raw, dict) else {"name": _label(raw)}
        name = str(spec.get("name") or spec.get("id") or _label(spec)).strip()
        if not name or name in order:
            continue
        order[name] = len(order)
        spec["name"] = name
        role = str(spec.get("role", spec.get("type", ""))).lower()
        if not role and name == rule.get("feature"):
            role = "true"
        role = {"causal": "true", "reliable": "true", "shortcut": "spurious", "distractor": "spurious"}.get(
            role, role
        )
        if role in roles and role not in assigned:
            assigned[role] = spec
        else:
            pending.append(spec)
    for role in roles:
        if role not in assigned:
            name = role + " cue"
            while name in order:
                name += " cue"
            assigned[role] = pending.pop(0) if pending else {"name": name}
        spec = assigned[role]
        spec["role"] = role
        vals = _entries(spec.get("values", spec.get("options")))
        observed = [_object(_object(case).get("item")).get(spec["name"]) for case in raw_cases]
        values = list(dict.fromkeys(v for v in map(_label, [*vals, *observed]) if v))[:2]
        # If the provider declares only a cue name, labeled cases supply its class order.
        side_values = {}
        if role == "true" and not vals:
            for case, value in zip(raw_cases, observed):
                side = _side(_object(case).get("target"), theme["options"])
                if side is not None and _label(value):
                    side_values.setdefault(side, _label(value))
        for i in range(len(values), 2):
            value = f"{spec['name']} {'AB'[i]}"
            values.append(value if value not in values else value + " 2")
        spec["values"] = values
        if side_values.get(1) == values[0] or side_values.get(0) == values[1]:
            spec["values"] = values[::-1]
    # Keep authored order (including the order of valid legacy templates).
    m["features"] = sorted(assigned.values(), key=lambda f: order.get(f["name"], len(order)))
    core, shortcut = assigned["true"], assigned["spurious"]
    values = core["values"]
    if rule.get("class_a_value") == values[1] or rule.get("class_b_value") == values[0]:
        values = values[::-1]
    m["class_rule"] = dict(feature=core["name"], class_a_value=values[0], class_b_value=values[1])
    pool = _object(m.get("training_pool")).copy()
    for key, bounds in (("size", sizes), ("bias_strength", biases)):
        try:
            number = float(pool.get(key))
            if not isfinite(number):
                raise ValueError
        except (TypeError, ValueError):
            number = defaults["mechanics"]["training_pool"].get(key, bounds[0])
        number = min(bounds[1], max(bounds[0], number))
        pool[key] = int(number) if key == "size" else number
    m["training_pool"] = pool
    repaired, ids = [], set()
    for i in range(cases):
        case = _object(raw_cases[i]).copy() if i < len(raw_cases) else {}
        raw = _object(case.get("item"))
        side = _side(case.get("target"), theme["options"])
        if side is None:
            val = _label(raw.get(core["name"]))
            side = values.index(val) if val in values else i % 2
        item = {}
        for f in m["features"]:
            name = f["name"]
            val = _label(raw.get(name))
            if f is core:
                val = values[side]
            elif val not in f["values"]:
                val = f["values"][(1 - side) if f is shortcut else i % 2]
            item[name] = val
        id_ = _identifier(case) or f"case-{i+1}"
        while id_ in ids:
            id_ += "-2"
        ids.add(id_)
        case.update(
            id=id_, item=item, expected_model_failure=(shortcut["values"].index(item[shortcut["name"]]) != side)
        )
        repaired.append(case)
    m["curveballs"] = repaired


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

    kind = fields["archetype"].get("const")
    if kind in ("classifier","sorter"):
        if payload.get("archetype") == {"classifier": "Feature-Classifier", "sorter": "Signal-Sorter"}[kind]:
            payload["archetype"] = kind
        _game_aliases(payload,theme,mechanics,kind)
        if theme:
            payload["theme"] = theme
        if mechanics:
            payload["mechanics"] = mechanics
    if kind == "classifier":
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


def coerce_schema_values(value, schema):
    """Coerce numeric strings only in numeric fields and fill declared IDs."""
    if isinstance(value, dict):
        schema = next((s for s in schema.get("oneOf", []) if s.get("type") == "object"), schema)
        fields = schema.get("properties", {})
        for key in ("id", "slug"):
            if key in fields and not value.get(key) and (identifier := _identifier(value)):
                value[key] = identifier
        for key, item in value.items():
            child = fields.get(key, schema.get("additionalProperties"))
            if isinstance(child, dict):
                value[key] = coerce_schema_values(item, child)
    elif isinstance(value, list) and isinstance(schema.get("items"), dict):
        value = [coerce_schema_values(item, schema["items"]) for item in value]
    elif isinstance(value, str) and schema.get("type") in ("integer", "number"):
        text = value.strip()
        if re.fullmatch(r"[+-]?[0-9]+", text):
            try:
                return int(text)
            except ValueError:
                return value
        try:
            number = float(text)
        except ValueError:
            return value
        if isfinite(number):
            if schema["type"] == "number":
                return number
            if number.is_integer():
                return int(number)
    return value


def normalize_level(payload, defaults, level, schema=None):
    result = strip_metadata(payload) if isinstance(payload, dict) else {}
    if schema is not None:
        normalize_aliases(result, schema)
        if defaults["archetype"] in ("classifier", "sorter"):
            coerce_schema_values(result, schema)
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
