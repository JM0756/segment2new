"""Compose lighting and playable station geometry from the archetype's own floor plan."""
import hashlib
import re


def mix(color, tint, amount):
    return "#" + "".join(f"{round(int(color[i:i+2],16)*(1-amount)+int(tint[i:i+2],16)*amount):02x}"
                         for i in (1, 3, 5))


def stage_environment(config, plan, level):
    env = config["environment"]
    anchors = env.setdefault("anchors", {})
    for i, (role, (x, y)) in enumerate(plan["anchors"].items()):
        if config["archetype"] == "classifier" and role != "entry":
            anchors[role] = [x,y]
            continue
        if role in anchors:
            continue
        # Stagger the approaches in stage two and reverse their depth in stage three.
        if level == 2:
            x += .055 if i % 2 else -.045
            y = .1 + .79*y + (.09 if i == 2 else 0)
        elif level == 3:
            x = .08 + .84*x
            y = .93 - .81*y
        anchors[role] = [round(x, 3), round(y, 3)]


def entity_visuals(config):
    """Bind visual slots to the same class identity and cue order as gameplay."""
    theme, env = config["theme"], config["environment"]
    palette = env["palette"]
    names = theme.get("options") or list(theme.get("classLabels", {}).values()) or [theme["title"]]
    authored = env.get("entities", [])
    groups = (("organic", "branched", r"leaf|stem|petal|plant|flora|fern|coral|orchid"),
              ("construct", "legged", r"gear|metal|brass|clockwork|robot|drone|mechanical"),
              ("creature", "domed", r"wing|tentacle|jelly|creature|fish|moth|beak"),
              ("console", "spire", r"console|terminal|station|signal|relay"),
              ("artifact", "crystalline", r"crystal|relic|stone|gem|artifact"))
    visuals = []
    for slot, name in enumerate(names):
        spec = theme.get(f"class{slot}", {})
        feature = theme.get("trueFeature")
        cues = feature.get("values", []) if isinstance(feature, dict) else []
        clues = name + " " + (cues[slot] if slot < len(cues) else "")
        seed = hashlib.sha256((theme["title"] + clues).encode()).digest()
        local_forms = {"noir_street": ("biped","vessel"), "conservatory": ("branched","domed"),
                       "abyssal_reef": ("domed","branched")}.get(env["sceneType"])
        fallback = groups[seed[0] % len(groups)]
        if local_forms:
            form = local_forms[slot % 2]
            fallback = ({"branched":"organic","domed":"creature","vessel":"artifact","biped":"creature"}[form],form,"")
        category, form, _ = next((group for group in groups if re.search(group[2], clues, re.I)),
                                 fallback)
        if re.search(r"detective|agent|worker|diver|botanist|sailor|ranger|pilot", name, re.I):
            category, form = "creature", "biped"
        visual = dict(category=category, silhouette=form, primaryColor=theme.get("palette", {}).get(
            "team"+str(slot%2), mix(palette["horizonPrimary"], palette["accentGlow"], .38+slot%2*.27)),
            secondaryColor=palette["horizonSecondary"], accentColor=palette["accentGlow"],
            hasGlow=bool(re.search(r"glow|light|lumin", clues, re.I)),
            accessoryType=("band", "crest", "antenna", "none")[seed[1]%4])
        override = authored[slot] if slot < len(authored) else {}
        visual.update({k:spec[k] for k in visual if k in spec}, **override)
        if ("category" in spec or "category" in override) and "silhouette" not in spec and "silhouette" not in override:
            visual["silhouette"] = next(form for cat, form, _ in groups if cat==visual["category"])
        visuals.append(visual)
    env["entities"] = visuals
