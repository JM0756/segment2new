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


def level_schema(source):
    """Expose only fixture roles that have an interaction in this game."""
    schema = inline_schema(source / "config_schema.json")
    properties = schema["properties"]
    plan = _document(source.parents[1] / "floor_plans.json")[properties["archetype"]["const"]]
    visuals = properties["environment"]["properties"]["entities"]["items"]["properties"]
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
