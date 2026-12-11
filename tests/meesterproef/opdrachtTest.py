"""Checks a Programmeren 2 meesterproef without knowing the assignment.

The check expects `opdracht.py`, `test_opdracht.py` and `verantwoording.txt`.
It first comments out code with syntax errors, then runs the student's own
pytest tests and reports facts that help with grading: which tests fail,
which methods no test uses, mypy errors, missing docstrings and whether the
verantwoording was written. Nothing in here depends on the case itself.

Run with: checkpy -m meesterproef opdracht
"""

import sys
import pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

import ast
import os
import subprocess
import xml.etree.ElementTree as ET

from checkpy import *
from _remove_syntax_errors import remove_syntax_errors

CODE = "opdracht.py"
TESTS = "test_opdracht.py"
VERANTWOORDING = "verantwoording.txt"
TEMPLATE_TEXT = "Schrijf hier je verantwoording"

PYTEST_TIMEOUT = 60
MYPY_TIMEOUT = 90
MAX_LINES = 15

exclude("*")
include("*.py", "*.txt")
require(CODE)


def _run(args: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    """Runs a Python module as a subprocess with the interpreter of checkpy."""
    return subprocess.run(
        [sys.executable, "-m"] + args,
        capture_output=True,
        text=True,
        timeout=timeout,
        stdin=subprocess.DEVNULL,
    )


def _parse(path: str) -> ast.Module | None:
    """Parses a file, or returns None if it is missing or does not compile."""
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return ast.parse(f.read())
    except SyntaxError:
        return None


def _shorten(text: str, length: int = 160) -> str:
    """Returns the first line of text, cut off at length characters."""
    line = text.strip().splitlines()[0] if text.strip() else ""
    return line if len(line) <= length else line[:length - 3] + "..."


def _limit(lines: list[str]) -> str:
    """Joins at most MAX_LINES lines and says how many were left out."""
    shown = lines[:MAX_LINES]
    if len(lines) > MAX_LINES:
        shown.append(f"... en nog {len(lines) - MAX_LINES}")
    return "\n".join("  " + line for line in shown)


def _filter_syntax(test, path: str) -> None:
    """Disables code with syntax errors in path and reports what was disabled."""
    if not os.path.exists(path):
        raise AssertionError(f"{path} is niet ingeleverd")

    removals, left = remove_syntax_errors(path)
    report = [str(r) for r in removals]

    if left is not None:
        report.append(f"syntax error op regel {left.lineno} kon niet worden verwijderd: {left.msg}")
        raise AssertionError(_limit(report))

    if removals:
        test.description = f"{path}: {len(removals)} deel/delen uitgeschakeld wegens syntax errors"
        raise AssertionError(_limit(report))


@test()
def syntax_code(test):
    """opdracht.py bevat geen syntax errors"""
    _filter_syntax(test, CODE)


@test()
def syntax_tests(test):
    """test_opdracht.py bevat geen syntax errors"""
    _filter_syntax(test, TESTS)


@test()
def pytest_passes(test):
    """pytest draait en alle tests slagen"""
    if not os.path.exists(TESTS):
        raise AssertionError(f"{TESTS} is niet ingeleverd")

    report_file = "_pytest_report.xml"
    try:
        result = _run([
            "pytest", TESTS, "-q", "-p", "no:cacheprovider",
            f"--junitxml={report_file}", "-o", "junit_family=xunit1",
        ], PYTEST_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise AssertionError(f"pytest is na {PYTEST_TIMEOUT} seconden afgebroken (oneindige lus?)")

    if not os.path.exists(report_file):
        output = (result.stdout + result.stderr).strip().splitlines()
        raise AssertionError("pytest gaf geen resultaat:\n" + _limit(output[-MAX_LINES:]))

    passed: list[str] = []
    failed: list[str] = []
    for case in ET.parse(report_file).getroot().iter("testcase"):
        name = case.get("name", "?")
        problem = case.find("failure")
        if problem is None:
            problem = case.find("error")
        if problem is not None:
            message = problem.get("message") or problem.text or ""
            failed.append(f"{name}: {_shorten(message)}")
        elif case.find("skipped") is None:
            passed.append(name)

    total = len(passed) + len(failed)
    if total == 0:
        raise AssertionError("er zijn geen tests gevonden (functies moeten met test_ beginnen)")

    test.description = f"pytest: {len(passed)} van {total} tests geslaagd"
    if failed:
        raise AssertionError("gefaald:\n" + _limit(failed))


def _testable_names(tree: ast.Module) -> dict[str, str]:
    """Maps each public function, class and method to the name a test would use.

    A class counts as its own __init__, because tests call `Bike(...)` and not
    `__init__`. Private names (starting with _) are left out.
    """
    names: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_"):
                names[node.name] = node.name
        elif isinstance(node, ast.ClassDef):
            names[node.name] = node.name
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                        and not item.name.startswith("_"):
                    names[f"{node.name}.{item.name}"] = item.name
    return names


def _test_functions(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Returns the functions pytest would collect: test_* also inside Test* classes."""
    found: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            found.append(node)
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            found.extend(
                item for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                and item.name.startswith("test")
            )
    return found


def _used_names(node: ast.AST) -> set[str]:
    """Collects every plain name and attribute name used inside node."""
    used: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name):
            used.add(sub.id)
        elif isinstance(sub, ast.Attribute):
            used.add(sub.attr)
    return used


@test()
def methods_tested(test):
    """elke class en publieke methode wordt in minstens één test gebruikt"""
    code = _parse(CODE)
    tests = _parse(TESTS)
    if code is None:
        raise AssertionError(f"{CODE} kon niet worden ingelezen")
    if tests is None:
        raise AssertionError(f"{TESTS} ontbreekt of kon niet worden ingelezen")

    names = _testable_names(code)
    if not names:
        raise AssertionError(f"geen classes of functies gevonden in {CODE}")

    test_funcs = _test_functions(tests)
    used_per_test = [_used_names(f) for f in test_funcs]

    lines = []
    untested = []
    for qualified, short in names.items():
        count = sum(1 for used in used_per_test if short in used)
        lines.append(f"{qualified}: {count} test{'s' if count != 1 else ''}")
        if count == 0:
            untested.append(qualified)

    test.description = (
        f"{len(names) - len(untested)} van {len(names)} classes/methodes"
        f" gebruikt in {len(test_funcs)} testfuncties"
    )
    if untested:
        raise AssertionError("niet getest: " + ", ".join(untested) + "\n" + _limit(lines))


def _is_empty(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Tells whether a function only has a docstring, pass, ... or raise NotImplementedError."""
    body = list(node.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
            and isinstance(body[0].value.value, str):
        body = body[1:]
    for stmt in body:
        if isinstance(stmt, ast.Pass):
            continue
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) \
                and stmt.value.value is Ellipsis:
            continue
        if isinstance(stmt, ast.Raise) and stmt.exc is not None \
                and "NotImplementedError" in ast.unparse(stmt.exc):
            continue
        return False
    return True


@test()
def methods_implemented(test):
    """alle functies en methodes in opdracht.py zijn uitgewerkt"""
    code = _parse(CODE)
    if code is None:
        raise AssertionError(f"{CODE} kon niet worden ingelezen")

    empty = []
    total = 0
    for node in code.body:
        functions = [node] if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else []
        prefix = ""
        if isinstance(node, ast.ClassDef):
            prefix = node.name + "."
            functions = [
                item for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
        for func in functions:
            total += 1
            if _is_empty(func):
                empty.append(f"{prefix}{func.name} (regel {func.lineno})")

    if empty:
        test.description = f"{len(empty)} van {total} functies/methodes zijn leeg (alleen pass)"
        raise AssertionError(_limit(empty))


@test()
def mypy_passes(test):
    """mypy --strict geeft geen fouten in opdracht.py"""
    try:
        result = _run([
            "mypy", "--strict", "--ignore-missing-imports",
            "--no-error-summary", "--cache-dir=.mypy_cache", CODE,
        ], MYPY_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise AssertionError(f"mypy is na {MYPY_TIMEOUT} seconden afgebroken")

    if "No module named mypy" in result.stderr:
        raise AssertionError("mypy is niet geïnstalleerd op de checkserver")

    errors = []
    for line in result.stdout.splitlines():
        parts = line.split(":", 3)
        if len(parts) == 4 and parts[2].strip() == "error":
            errors.append(f"regel {parts[1]}: {parts[3].strip()}")

    if errors:
        test.description = f"mypy --strict: {len(errors)} fout(en) in opdracht.py"
        raise AssertionError(_limit(errors))


@test()
def docstrings_present(test):
    """alle classes en methodes in opdracht.py hebben een docstring"""
    code = _parse(CODE)
    if code is None:
        raise AssertionError(f"{CODE} kon niet worden ingelezen")

    missing = []
    total = 0

    def visit(body: list[ast.stmt], prefix: str) -> None:
        nonlocal total
        for node in body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + node.name
                is_dunder = node.name.startswith("__") and node.name.endswith("__")
                if not is_dunder or node.name == "__init__":
                    total += 1
                    if ast.get_docstring(node) is None:
                        missing.append(f"{name} (regel {node.lineno})")
                if isinstance(node, ast.ClassDef):
                    visit(node.body, name + ".")

    visit(code.body, "")

    if missing:
        test.description = f"{len(missing)} van {total} classes/methodes zonder docstring"
        raise AssertionError(_limit(missing))


@test()
def verantwoording_written(test):
    """verantwoording.txt is ingevuld"""
    if not os.path.exists(VERANTWOORDING):
        raise AssertionError(f"{VERANTWOORDING} is niet ingeleverd")

    with open(VERANTWOORDING, encoding="utf-8", errors="replace") as f:
        text = f.read().replace(TEMPLATE_TEXT, "")

    words = len(text.split())
    if words == 0:
        raise AssertionError(f"{VERANTWOORDING} is leeg")

    test.description = f"verantwoording.txt is ingevuld ({words} woorden)"
