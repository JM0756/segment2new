import json
if __package__:
    from .schemas import prompt_schema
else:
    from schemas import prompt_schema

UI_KEYS = ("practice", "begin", "skip", "guide", "check", "again", "success", "failure", "hintLabel")

PROMPT_VERSION = "fgp-v6"
SPRITE_STYLE = ("16-bit pixel art, crisp pixel edges, centered isolated sprite on a pure solid "
                "#FFFFFF background, no floor, no shadow, no frame, no text.")
# Counts correspond to independently adjustable inputs in each game's evaluator.
KNOBS = {
    "Signal-Sorter": ("samples", (5, 7, 9)),
    "Alert-Dial": ("records", (5, 7, 9)),
    "Claim-Inspector": ("answers", (3, 4, 5)),
    "Neighborhood-Vote": ("positions", (5, 7, 9)),
    "Reward-Workshop": ("routes", (3, 4, 5)),
    "Search-Desk": ("order", (2, 3, 4)),
}
CLASSIFIER = {1: (2, (6, 6), (2/3, 1), 1), 2: (3, (8, 10), (.75, .9), 3),
         3: (3, (11, 12), (.5, .75), 4)}


def build_messages(source, archetype, topic, theme, level, previous, generate_sprites=False, prior_tier=1,
                   *, bundle=False, revision=False, repair=None):
    """Describe only fields the model should author. Validation uses the full local schema."""
    rules = ["Use concise setting-specific labels and the exact requested class and cue names."]
    if archetype == "Feature-Classifier":
        rules.append("Label the trueFeature and spuriousFeatures with two class-ordered values each. "
                     "Keep the causal cue stable and invert the shortcut in level3.")
    else:
        field, counts = KNOBS[archetype]
        rules.append(f"Stage counts for mechanics.{field}: {counts}.")
    if generate_sprites:
        rules.append("Supply theme.sprites.class0_prompt and class1_prompt. Preserve its natural anatomy. "
                     "Use chibi styling only for actual humanoids. " + SPRITE_STYLE)
    mode = ("Return one JSON object keyed level1, level2, level3, with level%d first. "
            "Each value patches its tier template. Put campaign art in level1. Change only layout and rules in level2 and level3." % level
            if bundle else "Return one JSON level patch. Missing fields inherit the tier template.")
    if revision:
        mode += " Apply just the requested changes to the current game."
    inputs = dict(archetype=archetype, level=level, topic=topic[:100], constraints=rules,
                  config_schema=prompt_schema(source))
    if previous:
        inputs["current_level"] = level if revision else prior_tier
        old = previous["theme"]
        inputs["current_game"] = {k:str(old[k])[:70] for k in
            ("title","options","classLabels","coreALabel","coreBLabel","hint") if k in old}
    if repair:
        inputs["validation_error"] = str(repair)[:200]
    # Bound the actual UTF-8 content, including escaped text and arbitrary user input.
    # One byte per token is a conservative upper bound for byte-level gateway tokenizers.
    def messages(length):
        prefix, suffix = (length+1)//2, length//2
        inputs["request"] = theme if length >= len(theme) else theme[:prefix] + "…" + (theme[-suffix:] if suffix else "")
        content = json.dumps(inputs, ensure_ascii=False, separators=(",", ":"))
        return [{"role":"system","content":mode}, {"role":"user","content":content}]

    def byte_size(length):
        return len(json.dumps(messages(length), ensure_ascii=False, separators=(",", ":")).encode())

    if byte_size(min(3400, len(theme))) <= 3400 and len(theme) <= 3400:
        return messages(len(theme))
    # Give long briefs priority over optional repair and identity context.
    for optional in ("validation_error", "current_game", "topic"):
        if byte_size(0) <= 2850:
            break
        inputs.pop(optional, None)
    low, high = 0, min(len(theme), 3400)
    while low < high:
        mid = (low + high + 1)//2
        if byte_size(mid) <= 3400:
            low = mid
        else:
            high = mid - 1
    return messages(low)
