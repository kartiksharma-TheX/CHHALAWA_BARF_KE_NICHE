#!/usr/bin/env python3
"""G1 — cross-assembly member resolution for project types.

The editor tooling lives in its own assembly and is never exercised by the headless harness, so a
call to a member that does not exist (e.g. `ZoneAssetRegistry.GetAt` before it was written) would only
surface as a compile error inside Unity. This gate resolves static call sites `Type.Member` against the
declared public surface of the project's own types.

It is deliberately narrow: only `Type.Member` where `Type` is a known project type, and only members
declared at the top level of that type (nested-class members are attributed to the nested class).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from gatelib import REPO_ROOT as REPO, Report, rel

SCRIPTS = REPO / "Assets/_Project/Scripts"

TYPE_DECL_RE = re.compile(
    r"\b(?:public|internal|private|protected)\s+(?:(?:sealed|abstract|static|partial|readonly|unsafe)\s+)*"
    r"(class|struct|interface|enum)\s+(\w+)")
IDENT_RE = re.compile(r"[A-Za-z_]\w*")
GENERIC_TAIL_RE = re.compile(r"\s*<[^<>]*>\s*$")
KEYWORDS = {"public", "private", "protected", "internal", "static", "readonly", "const", "override",
            "virtual", "sealed", "abstract", "partial", "new", "async", "extern", "unsafe", "required",
            "event", "delegate", "operator", "implicit", "explicit", "this", "return", "if", "else",
            "for", "foreach", "while", "switch", "case", "using", "var", "get", "set"}

# `Enum.Member` style accesses; the trailing guard avoids method-group false hits.
CALL_SITE_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\b")

BASE_DECL_RE = re.compile(r"\b(?:class|struct)\s+(\w+)\s*(?:<[^>]*>)?\s*:\s*([^{]+)")
# Declarations that bind a name to a project type: `Foo bar;`, `Foo bar = ...`, `var bar = new Foo(`.
LOCAL_RE = re.compile(r"\b(?:var|[A-Z][\w<>,.\[\]]*)\s+(\w+)\s*=\s*new\s+([A-Z]\w*(?:\.[A-Z]\w*)*)")
# `var x = SomeCall<Foo>(...)` / `var x = expression;` — the type then comes from the method return
# type, which needs the method index.
VAR_CALL_RE = re.compile(r"\bvar\s+(\w+)\s*=\s*(?:[\w.]+\.)?([A-Z]\w*)")
# `var x = Something.LoadAssetAtPath<Foo>(...)` — the generic argument is the declared type.
GENERIC_CALL_RE = re.compile(r"\bvar\s+(\w+)\s*=\s*[\w.]+\s*<\s*([A-Z][\w.]*)\s*>\s*\(")
TYPED_DECL_RE = re.compile(r"\b([A-Z][\w.]*)(?:<[^;(){}]*>)?\s+(\w+)\s*[=;,)]")
CAST_RE = re.compile(r"\b(?:var|[A-Z][\w<>,.\[\]]*)\s+(\w+)\s*=\s*\(\s*([A-Z]\w*)\s*\)")
AS_RE = re.compile(r"\b(?:var|[A-Z][\w<>,.\[\]]*)\s+(\w+)\s*=\s*[\w.\[\]()]+\.?\w*\s+as\s+([A-Z]\w*)")
ARRAY_MEMBERS = {"Length", "Count", "GetLength", "Clone"}
INSTANCE_SITE_RE = re.compile(r"\b([a-z_]\w*)\.([A-Za-z_]\w*)\b")

BUILTIN_INHERITED = {
    # Everything derives from object; these are never restated in a partial-era codebase.
    "ToString", "Equals", "GetHashCode", "GetType", "MemberwiseClone", "ReferenceEquals",
}


def strip_comments_and_strings(text: str) -> str:
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        if ch == '@' and nxt == '"':
            i += 2
            while i < n:
                if text[i] == '"':
                    if i + 1 < n and text[i + 1] == '"':
                        i += 2
                        continue
                    break
                i += 1
            i += 1
            out.append('""')
            continue
        if ch == '"':
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == '"':
                    break
                i += 1
            i += 1
            out.append('""')
            continue
        if ch == "'":
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text[i] == "'":
                    break
                i += 1
            i += 1
            out.append("''")
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def matching_brace(text: str, open_index: int) -> int:
    depth = 0
    for i in range(open_index, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    return len(text)


def top_level_body(text: str, open_index: int, close_index: int) -> str:
    """The type body with nested type bodies replaced by a marker, so members stay attributed."""
    body = text[open_index + 1:close_index]
    kept = []
    i = 0
    while i < len(body):
        match = TYPE_DECL_RE.search(body, i)
        if not match:
            kept.append(body[i:])
            break
        brace = body.find("{", match.end())
        if brace < 0:
            kept.append(body[i:])
            break
        kept.append(body[i:match.start()])
        end = matching_brace(body, brace)
        kept.append(" nested ")
        i = end + 1
    return "".join(kept)


def depth_zero_text(body: str) -> str:
    """The type body with every member body (method/accessor/initialiser blocks) removed."""
    kept = []
    depth = 0
    for ch in body:
        if ch == "{":
            depth += 1
            # Keep a delimiter so `public string A { get; } public string B { get; }` does not glue
            # into one declaration once the accessor bodies are gone.
            if depth == 1:
                kept.append(";")
            continue
        if ch == "}":
            depth -= 1
            continue
        if depth == 0:
            kept.append(ch)
    return "".join(kept)


def declared_names(body: str, is_interface: bool = False) -> set[str]:
    """Public members of a type: the identifier a declaration introduces, not its type."""
    names: set[str] = set()
    text = depth_zero_text(body)
    # Interface members carry no access modifier; treat the whole declaration list as public.
    for match in re.finditer(r"\b(?:public|protected)\b", text):
        segment = re.split(r"[({=;]|=>", text[match.end():], maxsplit=1)
        if not segment:
            continue
        head = GENERIC_TAIL_RE.sub("", segment[0])
        identifiers = [token for token in IDENT_RE.findall(head) if token not in KEYWORDS]
        if identifiers:
            names.add(identifiers[-1])

    if is_interface:
        for segment in re.split(r"[;{}]", text):
            head = GENERIC_TAIL_RE.sub("", segment)
            identifiers = [token for token in IDENT_RE.findall(head) if token not in KEYWORDS]
            if identifiers and identifiers[-1] not in KEYWORDS:
                names.add(identifiers[-1])
    # Enum member lines survive depth-0 extraction as `A = 1,` / `B,`.
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and re.fullmatch(r"[A-Za-z_]\w*\s*(?:=\s*[^,;]+)?,?", stripped):
            names.add(IDENT_RE.match(stripped).group(0))
    return names


def collect_bases() -> dict[str, list[str]]:
    bases: dict[str, list[str]] = {}
    for path in sorted(SCRIPTS.rglob("*.cs")):
        text = strip_comments_and_strings(path.read_text(encoding="utf-8", errors="ignore"))
        for match in BASE_DECL_RE.finditer(text):
            name = match.group(2)
            interfaces = [part.strip().split("<")[0].strip()
                          for part in match.group(2).split(",") if part.strip()]
            bases.setdefault(name, []).extend(interfaces)
    return bases


def close_over_bases(types: dict[str, set[str]], bases: dict[str, list[str]],
                     unity: dict[str, set[str]]) -> dict[str, set[str]]:
    """A subclass may call anything its base class exposes, including Unity components."""
    resolved = {name: set(members) for name, members in types.items()}
    for _ in range(6):
        changed = False
        for name, parents in bases.items():
            if name not in resolved:
                continue
            for parent in parents:
                short = parent.rsplit(".", 1)[-1]
                for source in (types.get(short), unity.get(short)):
                    if source:
                        new = source - resolved[name]
                        if new:
                            resolved[name] |= new
                            changed = True
        if not changed:
            break
    return resolved


def collect_types() -> dict[str, set[str]]:
    types: dict[str, set[str]] = {}
    for path in sorted(SCRIPTS.rglob("*.cs")):
        text = strip_comments_and_strings(path.read_text(encoding="utf-8", errors="ignore"))
        for match in TYPE_DECL_RE.finditer(text):
            kind, name = match.group(1), match.group(2)
            brace = text.find("{", match.end())
            if brace < 0:
                continue
            end = matching_brace(text, brace)
            body = top_level_body(text, brace, end)
            members = set(declared_names(body, kind == "interface"))
            members |= BUILTIN_INHERITED
            # `const`/enum member lines without an access modifier inside enums.
            members |= set(re.findall(r"^\s*([A-Z][A-Za-z0-9_]*)\s*(?:=\s*[^,]+)?,?\s*$", body, re.MULTILINE))
            if name in types:
                types[name] |= members
            else:
                types[name] = members
    return types


def load_unity_members() -> dict[str, set[str]]:
    """Unity base-class members, so component subclasses resolving `transform` stay clean."""
    path = Path(__file__).resolve().parent / "unity_api_generated.json"
    if not path.exists():
        return {}
    import json
    generated = json.loads(path.read_text(encoding="utf-8"))
    by_short: dict[str, set[str]] = {}
    for qualified, members in generated.get("types", {}).items():
        by_short.setdefault(qualified.rsplit(".", 1)[-1], set()).update(members)
    return by_short


def method_returns() -> dict[tuple[str, str], str]:
    """(type, method) -> declared return type, for methods that return a project type."""
    index: dict[tuple[str, str], str] = {}
    for path in sorted(SCRIPTS.rglob("*.cs")):
        text = strip_comments_and_strings(path.read_text(encoding="utf-8", errors="ignore"))
        for match in TYPE_DECL_RE.finditer(text):
            type_name = match.group(2)
            brace = text.find("{", match.end())
            if brace < 0:
                continue
            body = text[brace:matching_brace(text, brace)]
            for m in re.finditer(
                    r"\b(?:public|private|protected|internal|static)\s+(?:[\w<>,\[\]\.\?]+\s+)*?"
                    r"([A-Z][\w.]*)\s+(\w+)\s*\(", body):
                index.setdefault((type_name, m.group(2)), m.group(1))
    return index


def infer_variables(text: str, known_types: set[str]) -> list[tuple[int, str, str]]:
    """(position, name, project type) for every declaration, so the *nearest* one wins.

    The same local name is reused across methods with different types (`var state = new A()` then
    `var state = new B()`), so a file-wide name->type map would be wrong for one of them.
    """
    declarations: dict[int, tuple[str, str]] = {}
    for regex in (LOCAL_RE, GENERIC_CALL_RE, TYPED_DECL_RE, CAST_RE, AS_RE, VAR_CALL_RE):
        for match in regex.finditer(text):
            declared, type_name = match.group(1), match.group(2).rsplit(".", 1)[-1]
            if type_name in known_types:
                declarations[match.start(2) if regex is not LOCAL_RE else match.start(1)] = (declared, type_name)
    return sorted((position, name, type_name) for position, (name, type_name) in declarations.items())


def main() -> Report:
    report = Report("G1-members")
    types = close_over_bases(collect_types(), collect_bases(), load_unity_members())
    if len(types) < 100:
        report.failed("types", f"Only {len(types)} project types were discovered; the parser is not seeing the tree.")
        return report

    unresolved: list[tuple[str, int, str]] = []
    checked = 0
    for path in sorted(SCRIPTS.rglob("*.cs")):
        text = strip_comments_and_strings(path.read_text(encoding="utf-8", errors="ignore"))
        for match in CALL_SITE_RE.finditer(text):
            type_name, member = match.group(1), match.group(2)
            if type_name not in types:
                continue
            # Skip when this is a local variable / field of that name, e.g. `entry.Asset`.
            prefix = text[:match.start()].rstrip()
            if prefix.endswith(".") or prefix.endswith("->") or prefix.endswith("?."):
                continue
            # `GameLog.Channel.Player` reaches this regex as `GameLog.Channel`: the member is a nested
            # type, so the chain continues. `EventBus.Publish` is an instance member reached through a
            # field that happens to be named like the type; only the trailing `.` case is decidable.
            following = text[match.end():match.end() + 1]
            if member in types or following == ".":
                continue
            checked += 1
            if member in types[type_name] or member in ARRAY_MEMBERS:
                continue
            line = text.count("\n", 0, match.start()) + 1
            unresolved.append((rel(path), line, f"{type_name}.{member}"))

    instance_checked = 0
    for path in sorted(SCRIPTS.rglob("*.cs")):
        text = strip_comments_and_strings(path.read_text(encoding="utf-8", errors="ignore"))
        variables = infer_variables(text, set(types))
        if not variables:
            continue
        for match in INSTANCE_SITE_RE.finditer(text):
            variable, member = match.group(1), match.group(2)
            type_name = None
            for position, declared, candidate in variables:
                if declared != variable:
                    continue
                if position < match.start():
                    type_name = candidate
                else:
                    break
            if type_name is None:
                continue
            prefix = text[: match.start()].rstrip()
            if prefix.endswith(".") or prefix.endswith("->"):
                continue
            instance_checked += 1
            if member in types[type_name] or member in ARRAY_MEMBERS:
                continue
            line = text.count("\n", 0, match.start()) + 1
            unresolved.append((rel(path), line, f"{type_name} {variable}.{member}"))

    for file, line, symbol in unresolved:
        report.failed("members", f"Unknown member of a project type: '{symbol}'.", file=file, line=line)

    if not unresolved:
        report.passed("members",
                      f"All {checked} static and {instance_checked} instance member accesses resolve "
                      f"across {len(types)} types.")
    report.metrics["projectTypes"] = len(types)
    return report


if __name__ == "__main__":
    from gatelib.cli import run_gate

    sys.exit(run_gate("G1-members", main))
