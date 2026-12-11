"""C# parsing helpers built on tree-sitter (with a graceful regex fallback)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

try:  # pragma: no cover - availability depends on the machine running the gate
    import tree_sitter_c_sharp
    from tree_sitter import Language, Parser, Node

    _LANGUAGE = Language(tree_sitter_c_sharp.language())
    _PARSER = Parser(_LANGUAGE)
    HAVE_TREE_SITTER = True
except Exception:  # noqa: BLE001 - fall back to regex heuristics
    _PARSER = None
    HAVE_TREE_SITTER = False


@dataclass
class SyntaxProblem:
    path: Path
    line: int
    column: int
    message: str


_USING_RE = re.compile(r"^\s*using\s+(?:static\s+)?([A-Za-z_][\w.]*)\s*;", re.MULTILINE)
_NAMESPACE_RE = re.compile(r"^\s*namespace\s+([A-Za-z_][\w.]*)", re.MULTILINE)


def parse_file(path: Path):
    """Returns a tree-sitter tree, or None when the parser is unavailable."""
    if not HAVE_TREE_SITTER:
        return None
    return _PARSER.parse(path.read_bytes())


def syntax_problems(path: Path, source: str | None = None) -> list[SyntaxProblem]:
    """Reports ERROR / MISSING nodes. Balanced-brace fallback when tree-sitter is absent."""
    if _PARSER is not None:
        data = source.encode("utf-8") if source is not None else path.read_bytes()
        if source is not None:
            tree = _PARSER.parse(data)
        else:
            tree = _PARSER.parse(data)
        problems: list[SyntaxProblem] = []
        stack = [tree.root_node]
        while stack:
            node = stack.pop()
            if node.type == "ERROR":
                problems.append(
                    SyntaxProblem(
                        path,
                        node.start_point[0] + 1,
                        node.start_point[1] + 1,
                        f"Syntax error near '{_snippet(data, node)}'",
                    )
                )
                continue
            if node.is_missing:
                problems.append(
                    SyntaxProblem(
                        path,
                        node.start_point[0] + 1,
                        node.start_point[1] + 1,
                        f"Missing {node.type}",
                    )
                )
                continue
            stack.extend(reversed(node.children))
        return problems

    return _brace_fallback(path, source if source is not None else path.read_text(encoding="utf-8", errors="replace"))


def _snippet(data: bytes, node) -> str:
    raw = data[node.start_byte : min(node.end_byte, node.start_byte + 60)]
    text = raw.decode("utf-8", errors="replace").replace("\n", " ").strip()
    return text or "<empty>"


def _brace_fallback(path: Path, text: str) -> list[SyntaxProblem]:
    problems: list[SyntaxProblem] = []
    depth = 0
    line = 1
    in_string = False
    in_char = False
    in_line_comment = False
    in_block_comment = False
    index = 0
    while index < len(text):
        char = text[index]
        nxt = text[index + 1] if index + 1 < len(text) else ""
        if char == "\n":
            line += 1
            in_line_comment = False
        elif in_line_comment:
            pass
        elif in_block_comment:
            if char == "*" and nxt == "/":
                in_block_comment = False
                index += 1
        elif in_string:
            if char == "\\":
                index += 1
            elif char == '"':
                in_string = False
        elif in_char:
            if char == "\\":
                index += 1
            elif char == "'":
                in_char = False
        elif char == "/" and nxt == "/":
            in_line_comment = True
            index += 1
        elif char == "/" and nxt == "*":
            in_block_comment = True
            index += 1
        elif char == '"':
            in_string = True
        elif char == "'":
            in_char = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth < 0:
                problems.append(SyntaxProblem(path, line, 1, "Unbalanced closing brace"))
                depth = 0
        index += 1
    if depth != 0:
        problems.append(SyntaxProblem(path, line, 1, f"Unclosed brace (depth {depth})"))
    return problems


def usings(source: str) -> Iterator[tuple[str, int]]:
    for match in _USING_RE.finditer(source):
        line = source.count("\n", 0, match.start()) + 1
        yield match.group(1), line


def namespaces(source: str) -> Iterator[tuple[str, int]]:
    for match in _NAMESPACE_RE.finditer(source):
        yield match.group(1), source.count("\n", 0, match.start()) + 1


def preprocessor_guard_lines(source: str, symbol: str) -> list[tuple[int, int]]:
    """Returns [(start_line, end_line)] ranges where `symbol` is active, including nesting.

    Handles the small subset the project uses: `#if X`, `#if !X`, `#if X && Y`, `#else`, `#elif`,
    `#endif`. Nested conditionals are tracked with a stack; a block is "active" only when the
    whole stack is satisfied, so an `#if UNITY_EDITOR` inside an inactive region is not counted.
    """
    lines = source.splitlines()
    stack: list[tuple[bool, bool]] = []  # (currently active, any branch taken)
    regions: list[tuple[int, int]] = []
    region_start: int | None = None

    def active(stack_state: list[tuple[bool, bool]]) -> bool:
        return all(entry[0] for entry in stack_state)

    def evaluate(expression: str) -> bool:
        expr = expression.strip()
        negate = expr.startswith("!")
        token = expr.lstrip("!").strip().split()[0] if expr.lstrip("!").strip() else ""
        token = token.strip("()")
        value = token == symbol
        return not value if negate else value

    for number, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if stripped.startswith("#if ") or stripped.startswith("#if("):
            expression = stripped[3:].strip()
            condition = evaluate(expression)
            stack.append((condition and active(stack[:-1]) if stack else condition, condition))
            if active(stack) and region_start is None:
                region_start = number
        elif stripped.startswith("#elif "):
            if stack:
                _, taken = stack.pop()
                expression = stripped[5:].strip()
                condition = evaluate(expression) and not taken
                stack.append((condition and active(stack), taken or condition))
                if active(stack) and region_start is None:
                    region_start = number
        elif stripped.startswith("#else"):
            if stack:
                _, taken = stack.pop()
                stack.append((not taken and active(stack), True))
                if active(stack) and region_start is None:
                    region_start = number
        elif stripped.startswith("#endif"):
            was_active = active(stack)
            if stack:
                stack.pop()
            if was_active and region_start is not None and region_start <= number:
                regions.append((region_start, number))
                region_start = None
            if active(stack) and region_start is None:
                region_start = number
        else:
            if stripped and not stripped.startswith("//") and active(stack) and region_start is None:
                region_start = number

    if region_start is not None:
        regions.append((region_start, len(lines)))
    return regions


def line_in_ranges(line: int, ranges: list[tuple[int, int]]) -> bool:
    return any(start <= line <= end for start, end in ranges)
