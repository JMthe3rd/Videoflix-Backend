"""Check function length and naming against the course conventions."""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXCLUDED = {".venv", "venv", "migrations", ".git", "__pycache__"}
FRAMEWORK_NAMES = {"setUp", "tearDown", "setUpClass", "tearDownClass"}


def python_files():
    """Find application, test and script files without generated code."""
    return (
        path
        for path in ROOT.rglob("*.py")
        if not EXCLUDED.intersection(path.relative_to(ROOT).parts)
    )


def function_errors(node):
    """Require short functions and allow inherited framework method names."""
    errors = []
    if node.end_lineno - node.lineno + 1 > 14:
        errors.append("function exceeds 14 physical lines")
    if node.name not in FRAMEWORK_NAMES and not re.fullmatch(
        r"_?[a-z][a-z0-9_]*|__[a-z_]+__",
        node.name,
    ):
        errors.append("function name is not snake_case")
    if not ast.get_docstring(node):
        errors.append("function has no docstring")
    return errors


def module_errors(path):
    """Attach source positions to every convention violation in a module."""
    failures = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for error in function_errors(node):
                failures.append(
                    f"{path.relative_to(ROOT)}:{node.lineno}: "
                    f"{node.name}: {error}"
                )
    return failures


def main():
    """Fail the check if any authored function violates the checklist."""
    failures = [
        error for path in python_files() for error in module_errors(path)
    ]
    if failures:
        raise SystemExit("\n".join(failures))
    print("Function names, docstrings and the 14-line limit: passed.")


if __name__ == "__main__":
    main()
