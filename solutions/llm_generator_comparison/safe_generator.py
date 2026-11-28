"""Execute a small expression-only generator in a restricted child process."""

from __future__ import annotations

import ast
import itertools
import json
import sys


ALLOWED = (
    ast.Module, ast.FunctionDef, ast.arguments, ast.For, ast.If, ast.Assign,
    ast.Expr, ast.Yield, ast.Return, ast.Name, ast.Load, ast.Store,
    ast.List, ast.Tuple, ast.Constant, ast.BinOp, ast.UnaryOp, ast.BoolOp,
    ast.Compare, ast.Call, ast.Add, ast.Sub, ast.Mult, ast.USub, ast.UAdd,
    ast.And, ast.Or, ast.Not, ast.Eq, ast.NotEq, ast.Lt, ast.LtE,
    ast.Gt, ast.GtE, ast.Mod,
)
CALLS = {"range", "abs", "min", "max"}


def bounded_range(*args: int) -> range:
    if not 1 <= len(args) <= 3 or any(type(x) is not int or abs(x) > 100 for x in args):
        raise ValueError("range arguments outside limit")
    value = range(*args)
    if len(value) > 100:
        raise ValueError("range length outside limit")
    return value


def execute(source: str) -> list:
    if len(source) > 4000:
        raise ValueError("generator too long")
    tree = ast.parse(source)
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise ValueError("expected one function")
    function = tree.body[0]
    if function.name != "generate" or function.decorator_list or function.args.args or function.args.kwonlyargs:
        raise ValueError("expected def generate()")
    nodes = list(ast.walk(tree))
    if len(nodes) > 150:
        raise ValueError("too many syntax nodes")
    for node in nodes:
        if not isinstance(node, ALLOWED):
            raise ValueError(f"disallowed syntax: {type(node).__name__}")
        if isinstance(node, ast.Name) and node.id.startswith("_"):
            raise ValueError("private name")
        if isinstance(node, ast.Call) and (not isinstance(node.func, ast.Name)
                                           or node.func.id not in CALLS or node.keywords):
            raise ValueError("disallowed call")
        if isinstance(node, ast.Constant) and (type(node.value) not in (int, str, bool, type(None))
                                               or (type(node.value) is int and abs(node.value) > 1000)
                                               or (type(node.value) is str and len(node.value) > 100)):
            raise ValueError("disallowed literal")
        if isinstance(node, ast.Assign) and (len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name)):
            raise ValueError("assignment target must be a name")
        if isinstance(node, ast.For) and not isinstance(node.target, ast.Name):
            raise ValueError("loop target must be a name")
    scope = {"__builtins__": {"range": bounded_range, "abs": abs, "min": min, "max": max}}
    exec(compile(tree, "<generator>", "exec"), scope)
    return list(itertools.islice(scope["generate"](), 12))


if __name__ == "__main__":
    print(json.dumps(execute(sys.stdin.read())))
