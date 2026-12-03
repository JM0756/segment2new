"""Expand the repository's local schema fragments in their defining document."""
import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=None)
def _document(path):
    return json.loads(path.read_text())


def inline_schema(path):
    def expand(node, document):
        if isinstance(node, list):
            return [expand(item, document) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            filename, _, pointer = node["$ref"].partition("#")
            target = (document.parent / filename).resolve() if filename else document
            fragment = _document(target)
            for key in pointer.split("/")[1:]:
                fragment = fragment[key.replace("~1", "/").replace("~0", "~")]
            return expand(fragment, target)
        return {key: expand(value, document) for key, value in node.items() if key != "$defs"}

    path = Path(path).resolve()
    return expand(_document(path), path)


@lru_cache(maxsize=None)
def level_schema(source):
    """Expose only fixture roles that have an interaction in this game."""
    schema = inline_schema(source / "config_schema.json")
    properties = schema["properties"]
    plan = _document(source.parents[1] / "floor_plans.json")[properties["archetype"]["const"]]
    visuals = properties["environment"]["properties"]["entities"]["items"]["properties"]
    # Cue IDs and their values are authored data. Only these maps are open-ended.
    feature_map = {"type": "object", "additionalProperties": True}
    properties["theme"]["properties"]["features"] = feature_map
    visuals["features"] = feature_map
    if "features" in properties["mechanics"]["properties"]:
        for key in ("features", "curveballs"):
            properties["mechanics"]["properties"][key]["items"]["properties"]["features"] = feature_map
        theme = properties["theme"]["properties"]
        for trait in (theme["trueFeature"], theme["spuriousFeatures"]["items"]):
            for variant in trait["oneOf"]:
                if variant["type"] == "object":
                    variant["properties"]["features"] = feature_map
    def extend_descriptors(node):
        if isinstance(node, list):
            for child in node:
                extend_descriptors(child)
        if isinstance(node, dict):
            fields = node.get("properties", {})
            if "visualStyle" in fields:
                fields.update(visuals)
            for child in node.values():
                extend_descriptors(child)
    extend_descriptors(schema)
    fixtures = properties["environment"]["properties"]["fixtures"]["properties"]
    if "nodes" in plan:
        node_schema = fixtures["nodes"]["additionalProperties"]
        nodes = {key: {**node_schema, "properties": {**node_schema["properties"], "role": {"const": node["role"]}}}
                 for key, node in plan["nodes"].items()}
        fixtures.clear()
        fixtures["nodes"] = {"type": "object", "properties": nodes, "additionalProperties": False}
    else:
        fixtures.clear()
        fixtures.update({key: {"const": plan[key]} for key in ("checkpoint", "choice")})
    return schema


@lru_cache(maxsize=None)
def prompt_schema(source):
    """A shallow JSON Schema for authored patches. The full schema validates the merge."""
    fields = level_schema(source)["properties"]
    def subset(schema, keys):
        props = schema["properties"]
        return {"type":"object", "properties":{k:{"type":props[k]["type"]} if "type" in props[k] else {}
                                               for k in keys if k in props}}
    env = subset(fields["environment"], ("sceneType","palette","platform","entities","anchors","fixtures"))
    env["properties"]["sceneType"] = {"enum":fields["environment"]["properties"]["sceneType"]["enum"]}
    return {"type":"object", "properties":{
        "mechanics":subset(fields["mechanics"], fields["mechanics"]["properties"]),
        "theme":subset(fields["theme"], ("title","setting","hint","options","claims","sources","classLabels","axes",
                                        "coreALabel","coreBLabel","emitterLabel","sinkLabel","lowLabel","highLabel",
                                        "trueFeature","spuriousFeatures","featureLabels","environment","palette")),
        "environment":env, "titleScreen":subset(fields["titleScreen"], fields["titleScreen"]["properties"]),
        "world_physics":subset(fields["world_physics"], ("surface","structures","obstacles")),
        "tilemap":{"type":"array"}}}
