"""Validate serialized trainer outputs against the shipped contract."""

import json
from pathlib import Path

import jsonschema
import pytest


@pytest.fixture(scope="session")
def check_output_schema():
    path = Path(__file__).resolve().parents[2] / "assets" / "trainer-output.schema.json"
    schema = json.loads(path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())

    def check(value, variant):
        validator.evolve(schema=schema["$defs"][variant]).validate(value)
        validator.validate(value)

    return check
