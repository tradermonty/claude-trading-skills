"""thesis_store is one ordinary module: no exec()/eval(), no source fragments.

The Issue #502 fragments were exec'd into thesis_store's namespace; they are now
inlined, so every function is defined in thesis_store.py and shares its globals
(monkeypatches on thesis_store still reach every caller).
"""

import ast
import inspect
import types
from pathlib import Path

import thesis_store as store

SOURCE = Path(store.__file__).resolve()


def test_no_exec_or_eval_calls():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    calls = [
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in {"exec", "eval", "compile", "__import__"}
    ]
    assert calls == []


def test_no_fragment_directory():
    assert not (SOURCE.parent / "thesis_store_parts").exists()


def test_every_function_lives_in_thesis_store():
    namespace = vars(store)
    functions = [
        inspect.unwrap(obj)
        for obj in namespace.values()
        if isinstance(obj, types.FunctionType) and obj.__module__ == store.__name__
    ]
    assert len(functions) > 50
    for fn in functions:
        assert Path(fn.__code__.co_filename).resolve() == SOURCE, fn.__name__
        assert fn.__globals__ is namespace, fn.__name__
