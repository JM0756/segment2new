import json
if __package__:
    from .schemas import level_schema
else:
    from schemas import level_schema

UI_KEYS = ("practice", "begin", "skip", "guide", "check", "again", "success", "failure", "hintLabel")

PROMPT_VERSION = "fgp-v5"
SPRITE_STYLE = ("16-bit pixel art, crisp pixel edges, centered isolated sprite on a pure solid "
                "#FFFFFF background, no floor, no shadow, no frame, no text.")
TIERS = {
    1: "Literacy / Remember–Understand. Ask for one recognizable pattern. Give a worked cue and a direct hint.",
    2: "Fluency / Apply–Analyze. Require applying the rule across multiple cases and distinguishing at least one plausible distractor. Give a guiding hint without revealing the answer.",
    3: "Competency / Evaluate–Create. Ask learners to construct or evaluate a solution against competing evidence. Include edge cases and a reflective hint. Only ask for actions the game supports.",
}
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


def build_messages(source, archetype, topic, theme, level, previous, generate_sprites=False, prior_tier=1):
    if archetype in KNOBS:
        field, targets = KNOBS[archetype]
        knobs = f"Use exactly {targets[level-1]} entries in mechanics.{field}."
    else:
        features, pool, bias, tests = CLASSIFIER[level]
        knobs = f"Use {features} features, pool size within {pool}, bias within {bias}, and {tests} curveballs."
    inputs = {"topic": topic, "theme": theme, "level": f"level_{level}",
              "constraints": [TIERS[level], knobs, "Give this game a themed title and short subtitle shared by all tiers."]}
    inputs["constraints"].append("Use one to three title-cased words per title, class, terminal and trait label. Section headings are never names. Provide environment.entities in slot order with category, silhouette, primaryColor, secondaryColor, accentColor, hasGlow and accessoryType. L1 teaches the base rule in clear light. L2 combines cues with an environmental current. L3 must change which decision wins through a distribution shift, timing, conflicting evidence, or revised objective. Explain the changed rule in the hint.")
    inputs["constraints"].append("Design top-level world_physics for each level: normalized center coordinates, "
        "theme-matched surface speed, drag, trails, interactive structures and one or two small perimeter props clear of all walking lanes. "
        "Keep obstacles away from entry-to-checkpoint lane and zones. Preserve mechanics for physical edits. "
        "For classifiers give theme.class0 and class1 names, trueFeature and one spuriousFeatures entry, "
        "each feature with a display name and two themed value labels. Use them in all player-facing text.")
    inputs["constraints"].append("Provide tilemap as 12 strings of 20 tiles each. Use . for floor, # for props, ~ for terrain. "
        "Place one S entry, ? inspection pad and L/R gates at their world_physics coordinates. Connect all four by walking paths. "
        "Keep level 1 open, add obstacles at level 2 and terrain zones at level 3.")
    inputs["visual_keys"] = {"environment": {"sceneType": "industrial_lab", "palette": {},
                                               "weather": {}, "particles": {}, "platform": {}},
                             "titleScreen": {"catchyTitle": "", "divisionBadge": "", "tagline": "", "fontStyle": "", "artStyle": ""}}
    if archetype == "Feature-Classifier":
        inputs["cue_example"] = {"name":"aura", "role":"spurious", "values":["crimson_mist","blue_glow"],
                                 "label":"Aura", "value_labels":{"crimson_mist":"Crimson mist","blue_glow":"Blue glow"}}
        inputs["constraints"].append("Use concise 1–3 word visual labels without parenthetical explanations or trailing clauses. Copy concrete visual traits and distractors from the request into the two class-ordered trueFeature.values and spuriousFeatures[0].values. Put additional distractors in noise value_labels. Keep the exact requested feature names and value labels in tutorial and subsequent tiers. Bind labels to the actual mechanics value IDs, including in theme-only patches. Give every cue a label and value_labels as in cue_example. These are normalized into theme.featureLabels.")
    if generate_sprites:
        inputs["constraints"].append(
            "In theme.sprites, supply class0_prompt and class1_prompt for the first two "
            "theme.options (or classLabels in sorted key order). Draw the named subject itself. Preserve its natural anatomy or mechanical shape. Use chibi styling only for actual humanoids. Rendering style: "
            f"{SPRITE_STYLE} Use the same front/three-quarter "
            "stance with distinct silhouettes, anatomy and team palettes. Describe only that class and its true visual traits. Omit the game title, opponent and distractors. Omit asset paths."
        )
    else:
        inputs["constraints"].append("Omit theme.sprites.")
    if archetype == "Alert-Dial":
        inputs["constraints"].append("Set falseAlarmCost and missCost. At Level 2 shift the incident base rate and use asymmetric error costs.")
    if archetype == "Claim-Inspector":
        inputs["constraints"].append("Provide retrieved evidence in theme.sources. Include supported, contradicted and unsupported claims. At Level 2 include subtle extrapolations.")
    inputs["constraints"].append("Set theme.palette floor, stripe, team0 and team1 to contrasting six-digit hex colors suited to the setting.")
    inputs["constraints"].append(
        "Design a complete theme.environment for this specific world: setting_name, floor_style, "
        "primary_color, secondary_color, accent_color and at least two distinct perimeter props. "
        "Each tier visits a distinct location within the world. Change layout, perimeter props and palette while preserving class identities, feature identifiers and cue terminology. Select the architectural layout matching the scenario (space-station, speakeasy, party, wasteland, laboratory, clinical, newsroom, archive, reactor-core, observation-deck, forest-edge, misty-hollow, ancient-ruins). Use original setting-specific materials and props. Set environment.layoutStyle, surfacePattern, and fixture shape/visualStyle to suit the mechanic. Use nouns and concise entity labels from the request. Give obstacles, hazards and station landmarks name, visualPrompt, role, primaryColor and accentColor. Put hazards in world_physics.hazards with dx/dy. Set platform.pattern (cobble/pavers/grate/planks/tiles/circuit/organic) and groutColor. Choreograph weather and particles with shape (droplet/flake/mote/streak/ring/spark), vx/vy in pixels per second, size, count, color, glow and pulseHz. Omit preset for a custom setting. "
        "Never supply class0Sprite, class1Sprite, backgroundSprite or image asset paths; the image stage writes them."
    )
    if level == 3:
        inputs["constraints"].append({
            "Feature-Classifier":"Invert the shortcut correlation in mastery field cases while the true signal stays reliable.",
            "Alert-Dial":"Use closely spaced scores around the operating cutoff and asymmetric error costs.",
            "Claim-Inspector":"Require comparing multiple source records and distinguishing inference from explicit evidence.",
            "Signal-Sorter":"Mix both carrier bands at higher speed. Explain how INV restores the original frequency after the shift."
        }.get(archetype, "Require several decisions to solve the mastery round."))
    for name in ("config_schema", "default", "levels"):
        path = source / (name + ".json")
        if name=="default" and level>1:
            path = source/f"level{level}.json"
        inputs[name] = level_schema(source) if name == "config_schema" else json.loads(path.read_text())
    exemplar = inputs["default"]
    inputs["required_ui_example"] = {"archetype": exemplar["archetype"],
                                     "theme": {key: exemplar["theme"][key] for key in UI_KEYS}}
    inputs["constraints"].append("For a complete level, put archetype at its root and all nine UI strings "
                                 "directly inside theme, as in required_ui_example. Adapt the text to the setting.")
    inputs["evaluation_rules"] = {
        "Feature-Classifier": (
            "Use one true and one spurious binary feature, plus one noise feature at higher levels. A six-sample wave always contains four aligned and two inverted cases. "
            "Supply featureLabels for every feature name and value. Each curveball item must map "
            "every feature name, including noise, to one of its declared values. The first spurious "
            "value predicts class A and the second predicts class B. Set expected_model_failure "
            "to true exactly when that prediction disagrees with class_rule."
        ),
        "Signal-Sorter": "Design a live conduit board. Samples 0/1 seed low/high carrier bands. Author theme.emitterLabel, coreALabel, coreBLabel, sinkLabel, lowLabel, highLabel, lowColor and highColor. Supply top-level environment and titleScreen. Teach live routing, filtering and interference. Set pace to 0.7, 1.4 or 2.1 by level.",
        "Alert-Dial": "A winning cutoff flags at least minHits records, all positive.",
        "Claim-Inspector": "Each claim has one answer index in theme.options. Match claims and answers in sequence.",
        "Neighborhood-Vote": "Select k closest positions to target. Classes align with positions and have visible classLabels.",
        "Reward-Workshop": "A selectable weight vector must give the goal route a uniquely highest dot product.",
        "Search-Desk": "Select distinct document indices in the exact order. Include additional plausible documents.",
    }[archetype]
    if previous is not None:
        inputs[f"accepted_level_{prior_tier}"] = previous
    return [
        {"role": "system", "content": """Return exactly one JSON config object. Follow config_schema strictly.
Use default as a structural exemplar and levels for compatible mechanics. Only change data. Keep game_logic.js rules intact.
Keep internal identifiers stable and use the required mechanics counts. Keep choices and answer indices aligned,
supply a display label for every entity, feature and value, and ensure a winning solution exists.
Rewrite every visible label, tutorial instruction, hint and feedback message for the requested theme.
Leave zero default-theme text behind. In a regeneration retain the world, entity identities and terminology
from the supplied accepted activity. Scale difficulty to the requested tier. Never add metadata or unsupported UI fields."""},
        {"role": "user", "content": json.dumps(inputs, ensure_ascii=False, separators=(",", ":"))},
    ]
