import json
import sys
from pathlib import Path
from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from generator.schemas import level_schema

SCHEMA = level_schema(HERE)


def validate(config):
    errors = [f"{err.json_path}: {err.message}" for err in Draft202012Validator(SCHEMA).iter_errors(config)]
    if not errors and set(config["mechanics"]["samples"]) != {0, 1}:
        errors.append("$.mechanics.samples: Include both low and high carrier bands.")
    return errors

if __name__ == "__main__":
    errors = [err for file in sys.argv[1:] or [HERE/"default.json"]
              for err in validate(json.loads(Path(file).read_text()))]
    print("\n".join(errors) or "OK")
    sys.exit(bool(errors))
