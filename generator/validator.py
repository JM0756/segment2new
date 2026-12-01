"""Normalize the shape of a parsed level before applying its archetype schema."""
from copy import deepcopy


def _placeholder(value):
    return isinstance(value, dict) and bool(value) and all(k.startswith("$") for k in value)


def strip_metadata(value):
    if isinstance(value, dict):
        return {k: strip_metadata(v) for k, v in value.items() if not k.startswith("$") and not _placeholder(v)}
    if isinstance(value, list):
        return [strip_metadata(item) for item in value if not _placeholder(item)]
    return value


def normalize_level(payload, defaults, level):
    result = strip_metadata(payload) if isinstance(payload, dict) else {}
    for key in ("theme", "mechanics", "environment", "titleScreen"):
        value = result.get(key)
        if isinstance(value, str) and value.strip() and key in ("theme", "titleScreen"):
            value = {"title" if key == "theme" else "catchyTitle": value.strip()}
        base = deepcopy(defaults.get(key, {}))
        if isinstance(value, dict):
            base.update(value)
        result[key] = base
    result.setdefault("archetype", defaults["archetype"])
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
