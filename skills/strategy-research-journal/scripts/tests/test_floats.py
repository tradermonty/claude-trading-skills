"""Float-handling rules: no builtin sum() on floats, stable math.fsum results."""

import ast
import math
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]


def test_no_builtin_sum_in_scripts():
    offenders = []
    for path in sorted(SCRIPTS.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "sum"
            ):
                offenders.append(f"{path.name}:{node.lineno}")
    assert offenders == []


def test_fsum_results_stable():
    vector = [1e16, 1.0, -1e16, 1.0] * 10
    assert math.fsum(vector) == 20.0
    assert math.fsum([0.1] * 10) == 1.0
