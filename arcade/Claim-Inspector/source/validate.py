import json
import sys
from pathlib import Path
from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from generator.schemas import level_schema

SCHEMA = level_schema(HERE)


def validate(config):
    errors = [error.message for error in Draft202012Validator(SCHEMA).iter_errors(config)]
    if errors:
        return errors
    mechanics, theme = config["mechanics"], config["theme"]
    if len(theme["claims"]) != len(mechanics["answers"]):
        errors.append("Provide one verdict per claim.")
    if any(index not in range(len(theme["options"])) for index in mechanics["answers"]):
        errors.append("Every verdict must name an available option.")
    return errors

if __name__ == "__main__":
    errors = []
    for filename in sys.argv[1:] or [HERE / "default.json"]:
        errors.extend(validate(json.loads(Path(filename).read_text())))
    print("\n".join(errors) or "OK")
    sys.exit(bool(errors))
