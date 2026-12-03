"""Parse labelled prompt sections and normalize display copy without changing evaluator IDs."""
import re

HEADINGS = {
    "classes": ("classes", "entities", "groups", "outcomes", "verdicts", "routes", "documents", "options", "terminals"),
    "true": ("true causal signals", "causal signals", "causal traits", "causal features", "true features", "true feature", "true cues"),
    "spurious": ("spurious shortcuts", "spurious features", "spurious feature", "spurious cues", "distractors"),
    "environment": ("environment", "setting", "theme"),
    "title": ("title", "game title"),
    "mechanics": ("mechanics", "rules", "gameplay", "visual style", "instructions"),
}
HEADERS = {name: kind for kind, names in HEADINGS.items() for name in names}
HEADER = "|".join(sorted(HEADERS, key=len, reverse=True))
SECTION = re.compile(rf"""(?im)^\s*(?:\d+[.)]\s*)?[\#>*\s"'“”‘’/-]*({HEADER})\b[\s*"'“”‘’]*?(?:\s*[:=]\s*|[ \t]*$)""")
PARENS = re.compile(r"\([^()]*\)")
LIST_TOKENS = re.compile(
    r"""(?P<quoted>"[^"]*"|“[^”]*”|‘[^’]*’|(?<!\w)'[^']*'(?!\w))|/|,|\b(?:and|versus|vs\.?|or)\b""",
    re.I)


def clean_label(value, fallback=""):
    if not isinstance(value, str):
        return value
    while PARENS.search(value):
        value = PARENS.sub(" ", value)
    value = re.sub(rf"""^\W*(?:{HEADER})\b\W*[:=]\s*""", "", value, flags=re.I)
    words = re.findall(r"[^\W_]+", value)
    if not words or " ".join(words).lower() in HEADERS:
        return fallback
    return " ".join(word.capitalize() for word in words[:3])


def sections(text):
    text = re.sub(rf"(?i)(?<=[.;!])\s+(?=(?:{HEADER})\s*[:=])", "\n", text)
    found = list(SECTION.finditer(text))
    result = {}
    for i, match in enumerate(found):
        body = text[match.end():found[i+1].start() if i+1 < len(found) else len(text)]
        result[HEADERS[match[1].lower()]] = body.strip()
    return result


def listed_names(body):
    """Read bullet lists or inline pairs; discard descriptions after the class name."""
    names = []
    for line in body.splitlines():
        line = re.sub(r'^\s*(?:[-*•]|\d+[.)])\s*', '', line).strip()
        line = re.split(r"[.;](?:\s|$)", line, maxsplit=1)[0]
        line = re.sub(r"(?i)^class\s+[ab012]\s*[:=]\s*", "", line)
        line = PARENS.sub("", line)
        start = 0
        entries = []
        for token in LIST_TOKENS.finditer(line):
            if not token.lastgroup:
                entries.append(line[start:token.start()])
                start = token.end()
        entries.append(line[start:])
        for entry in entries:
            quoted = LIST_TOKENS.search(entry)
            if quoted and quoted.lastgroup == "quoted" and not re.search(r"\w", entry[:quoted.start()]):
                entry = quoted.group()[1:-1]
            label = clean_label(re.split(r"\s+[-–—]\s+|:", entry, maxsplit=1)[0])
            if label and label not in names:
                names.append(label)
    return names


def distinct_labels(values):
    labels = []
    for i, raw in enumerate(values):
        label = clean_label(raw, f"Type {i+1}")
        if label in labels:
            words = re.findall(r"[^\W_]+", PARENS.sub("", raw))
            stem = " ".join(label.split()[:2])
            label = clean_label(stem + " " + (words[-1] if words else str(i+1)))
            if label in labels:
                label = f"{stem} {i+1}"
        labels.append(label)
    return labels


def normalize_display(config):
    theme = config["theme"]
    if all(isinstance(theme.get(k), str) for k in ("coreALabel", "coreBLabel")):
        theme["coreALabel"], theme["coreBLabel"] = distinct_labels([theme["coreALabel"], theme["coreBLabel"]])
    for key in ("title", "emitterLabel", "sinkLabel", "lowLabel", "highLabel"):
        if key in theme:
            theme[key] = clean_label(theme[key], "Field Study" if key == "title" else key.removesuffix("Label").title())
    if "catchyTitle" in config.get("titleScreen", {}):
        config["titleScreen"]["catchyTitle"] = clean_label(config["titleScreen"]["catchyTitle"], theme["title"])
    options = theme.get("options")
    if isinstance(options, list) and all(isinstance(v, str) for v in options):
        parts = [v.partition(" — ") if config["archetype"] == "retrieval" else (v, "", "") for v in options]
        names = distinct_labels([part[0] for part in parts])
        theme["options"] = [name + sep + evidence for name, (_, sep, evidence) in zip(names, parts)]
        for i, name in enumerate(names):
            spec = theme.get(f"class{i}")
            if isinstance(spec, dict):
                spec["name"] = name
    for key in ("classLabels", "featureLabels"):
        labels = theme.get(key)
        if isinstance(labels, dict):
            for identifier, value in labels.items():
                labels[identifier] = clean_label(value, clean_label(identifier, "Trait"))
    def trait(spec):
        if isinstance(spec, dict):
            if "name" in spec:
                spec["name"] = clean_label(spec["name"], "Trait")
            if isinstance(spec.get("values"), list):
                spec["values"] = [clean_label(value, f"Value {i+1}") for i, value in enumerate(spec["values"])]
            return spec
        return clean_label(spec, "Trait")
    if "trueFeature" in theme:
        theme["trueFeature"] = trait(theme["trueFeature"])
    if isinstance(theme.get("spuriousFeatures"), list):
        theme["spuriousFeatures"] = [trait(spec) for spec in theme["spuriousFeatures"]]
    for node in config.get("environment", {}).get("fixtures", {}).get("nodes", {}).values():
        if isinstance(node, dict) and "label" in node:
            node["label"] = clean_label(node["label"], "Station")
