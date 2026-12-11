"""Comments out the parts of a Python file that contain syntax errors.

Unlike the filter in minprog/python, this one also handles code that is
organised in classes: it disables the smallest block (method, function or
class) around each error, so the rest of the file can still be imported
and tested.
"""

import re
import textwrap
from dataclasses import dataclass

BLOCK_START = re.compile(r"^(\s*)(async\s+def|def|class)\s+(\w+)")

# Sets how many blocks may be commented out before the filter gives up.
MAX_REMOVALS = 10


@dataclass
class Block:
    """Holds the line range (0-based, inclusive) and name of a def or class."""
    start: int
    end: int
    indent: int
    name: str
    kind: str
    unit: bool = False


@dataclass
class Removal:
    """Describes one block that was commented out and the error that caused it."""
    first_line: int
    last_line: int
    name: str
    error_line: int
    error: str

    def __str__(self) -> str:
        """Formats the removal as a short line for the check output."""
        where = f"`{self.name}`" if self.name else "losse code"
        return (
            f"{where} (regel {self.first_line}-{self.last_line}) uitgeschakeld: "
            f"{self.error} op regel {self.error_line}"
        )


def _indent_of(line: str) -> int:
    """Returns the width of the leading whitespace, counting a tab as 4."""
    expanded = line.expandtabs(4)
    return len(expanded) - len(expanded.lstrip())


def _is_code(line: str) -> bool:
    """Tells whether a line holds code, so not blank and not only a comment."""
    stripped = line.strip()
    return stripped != "" and not stripped.startswith("#")


def find_blocks(lines: list[str]) -> list[Block]:
    """Finds every def and class in the file and the lines that belong to it.

    Blocks are found by indentation only, so this also works on code that
    does not parse. Top-level functions and methods of top-level classes are
    marked as units: those can be compiled on their own.
    """
    blocks: list[Block] = []
    for i, line in enumerate(lines):
        match = BLOCK_START.match(line.expandtabs(4))
        if not match:
            continue
        indent = len(match.group(1))

        # include decorators directly above the definition
        start = i
        while start > 0 and lines[start - 1].strip().startswith("@") \
                and _indent_of(lines[start - 1]) == indent:
            start -= 1

        # the block runs until the next code line at the same or lower indent
        end = i
        j = i + 1
        while j < len(lines):
            if _is_code(lines[j]):
                if _indent_of(lines[j]) <= indent:
                    break
                end = j
            j += 1

        kind = "class" if match.group(2) == "class" else "def"
        blocks.append(Block(start, end, indent, match.group(3), kind))

    # give each block a dotted name such as RentalShop.rent
    for block in blocks:
        parents = [
            b for b in blocks
            if b.start < block.start and block.end <= b.end and b.indent < block.indent
        ]
        parents.sort(key=lambda b: b.indent)
        block.name = ".".join([p.name for p in parents] + [block.name])
        block.unit = block.kind == "def" and (
            not parents or (len(parents) == 1 and parents[0].kind == "class")
        )

    return blocks


def syntax_error_of(source: str) -> SyntaxError | None:
    """Returns the first syntax error in the source, or None if it compiles."""
    try:
        compile(source, "<student>", "exec")
    except SyntaxError as error:
        return error
    return None


def remove_syntax_errors(path: str) -> tuple[list[Removal], SyntaxError | None]:
    """Comments out blocks with syntax errors in the file at path, in place.

    Returns the list of removals and the error that is still left (None if
    the file compiles now). A file without errors is not changed.
    """
    with open(path, encoding="utf-8", errors="replace") as f:
        source = f.read()
    if syntax_error_of(source) is None:
        return [], None

    remover = _Remover(source.splitlines(keepends=True))
    try:
        remover.disable_broken_units()
        error = remover.disable_until_compiles()
        return remover.removals, error
    finally:
        with open(path, "w", encoding="utf-8") as f:
            f.write("".join(remover.lines))


class _Remover:
    """Keeps the state of the file while blocks are being commented out."""

    def __init__(self, lines: list[str]) -> None:
        """Stores the original lines and finds the blocks in them."""
        self.original = list(lines)
        self.lines = list(lines)
        self.blocks = find_blocks(self.original)
        self.disabled: set[int] = set()
        self.removals: list[Removal] = []

    def disable(self, first: int, last: int, name: str, error: SyntaxError, line: int) -> None:
        """Comments out lines first..last (0-based) and records the reason."""
        for k in range(first, last + 1):
            text = self.original[k]
            if k in self.disabled or not text.strip():
                continue
            stripped = text.lstrip()
            self.lines[k] = text[:len(text) - len(stripped)] + "# " + stripped
            self.disabled.add(k)
        self.removals.append(Removal(first + 1, last + 1, name, line, error.msg))

    def disable_broken_units(self) -> None:
        """Disables every function or method that does not compile on its own.

        This finds the right block even when Python reports the error lines
        later, as happens with a bracket that is never closed.
        """
        for block in self.blocks:
            if not block.unit:
                continue
            source = textwrap.dedent("".join(self.original[block.start:block.end + 1]))
            error = syntax_error_of(source)
            if error is not None:
                line = block.start + (error.lineno or 1)
                self.disable(block.start, block.end, block.name, error, line)

    def disable_until_compiles(self) -> SyntaxError | None:
        """Disables the block around each remaining error; returns what is left."""
        while (error := syntax_error_of("".join(self.lines))) is not None:
            if len(self.removals) >= MAX_REMOVALS or error.lineno is None:
                return error

            index = min(max(error.lineno - 1, 0), len(self.lines) - 1)

            # take the innermost block around the error that is not yet disabled
            candidates = [
                b for b in self.blocks
                if b.start <= index <= b.end
                and not set(range(b.start, b.end + 1)) <= self.disabled
            ]
            if candidates:
                block = max(candidates, key=lambda b: (b.indent, b.start))
                self.disable(block.start, block.end, block.name, error, error.lineno)
            elif index not in self.disabled and _is_code(self.original[index]):
                self.disable(index, index, "", error, error.lineno)
            else:
                return error

        return None
