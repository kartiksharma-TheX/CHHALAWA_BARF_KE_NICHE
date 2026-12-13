#!/usr/bin/env python3
"""Extracts the real UnityEngine/UnityEditor API surface from a UnityCsReference checkout.

The curated `unity_api.json` only lists what I expected the code to use. Generating the surface from
Unity's own C# reference makes the G1 `unity-api` check authoritative: a member that does not exist in
Unity is a compile error, so it must be caught here.

Usage:
    python3 Tools/gates/build_unity_api.py /path/to/UnityCsReference

Writes `Tools/gates/unity_api_generated.json` with:
    {"types": {"UnityEngine.Light": ["shadows", "range", ...], ...},
     "enums": {...},
     "source": "UnityCsReference master, 542 Runtime files"}
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

TYPE_RE = re.compile(r"\b(?:public|internal)(?:\s+(?:sealed|abstract|static|partial|unsafe|readonly))*\s+"
                     r"(class|struct|interface|enum)\s+([A-Za-z_]\w*)")
NAMESPACE_RE = re.compile(r"^\s*namespace\s+([\w.]+)", re.MULTILINE)
# Members: fields, properties, methods, events, consts — public or protected only.
MEMBER_RE = re.compile(
    r"\bpublic(?:\s+(?:static|readonly|const|virtual|override|abstract|sealed|extern|unsafe|new|partial|async|event))"
    r"*\s+(?!class\b|struct\b|interface\b|enum\b|delegate\b)"
    r"(?:[A-Za-z_][\w<>,\[\]\.\?\s:]*?\s+)?([A-Za-z_]\w*)\s*(?:[({=;]|=>)")

PROPERTY_RE = re.compile(
    r"\bpublic(?:\s+(?:static|virtual|override|abstract|sealed|new|required))*\s+"
    r"[A-Za-z_][\w<>,\[\]\.\?]*\s+([A-Za-z_]\w*)\s*(?:\{|=>)")
FIELD_RE = re.compile(
    r"\bpublic(?:\s+(?:static|readonly|const|new))*\s+[A-Za-z_][\w<>,\[\]\.\?]*\s+([A-Za-z_]\w*)\s*(?:=|;)")
METHOD_RE = re.compile(
    r"\bpublic(?:\s+(?:static|virtual|override|abstract|sealed|extern|unsafe|new|async))*\s+"
    r"[A-Za-z_][\w<>,\[\]\.\?]*\s+([A-Za-z_]\w*)\s*\(")
EVENT_RE = re.compile(r"\bpublic(?:\s+static)?\s+event\s+[\w<>,\[\]\.]+\s+([A-Za-z_]\w*)")


def strip_comments(text: str) -> str:
    result = []
    i = 0
    in_str = False
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if in_str:
            result.append(ch)
            if ch == "\\":
                result.append(nxt)
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            result.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            while i < len(text) and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < len(text) and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        result.append(ch)
        i += 1
    return "".join(result)


def find_matching(text: str, start: int) -> int:
    depth = 0
    i = start
    in_str = False
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return len(text)


def extract_from_file(path: Path, types: dict[str, set[str]], enums: dict[str, list[str]],
                      namespaces: dict[str, str]) -> int:
    text = strip_comments(path.read_text(encoding="utf-8", errors="ignore"))
    namespace_match = NAMESPACE_RE.search(text)
    namespace = namespace_match.group(1) if namespace_match else ""
    found = 0

    for match in TYPE_RE.finditer(text):
        kind, name = match.group(1), match.group(2)
        open_idx = text.find("{", match.end())
        if open_idx < 0:
            continue
        close_idx = find_matching(text, open_idx)
        body = text[open_idx + 1:close_idx]
        qualified = f"{namespace}.{name}" if namespace else name

        if kind == "enum":
            members = re.findall(r"^\s*([A-Za-z_]\w*)\s*(?:=\s*[^,\n]+)?,?\s*$", body, re.MULTILINE)
            enums[qualified] = sorted(set(members))
            found += 1
            continue

        members: set[str] = set()
        for regex in (PROPERTY_RE, FIELD_RE, METHOD_RE, EVENT_RE):
            members.update(regex.findall(body))
        members.update(re.findall(r"\bpublic\s+delegate\s+[\w<>,\[\]\.]+\s+([A-Za-z_]\w*)", body))
        members.update(re.findall(r"\bpublic\s+[\w<>,\[\]\.]+\s+this\s*\[", body) and ["this[]"] or [])

        # Names inherited from Object/MonoBehaviour are not restated; Unity resolves them anyway.
        types[qualified].update(members)
        namespaces[name] = namespace
        found += 1
    return found


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    root = Path(sys.argv[1])
    if not root.exists():
        print(f"UnityCsReference checkout not found: {root}")
        return 2

    types: dict[str, set[str]] = defaultdict(set)
    enums: dict[str, list[str]] = {}
    namespaces: dict[str, str] = {}
    files = 0

    for directory in ("Runtime", "Modules", "Editor", "External"):
        base = root / directory
        if not base.exists():
            continue
        for path in base.rglob("*.cs"):
            files += 1
            extract_from_file(path, types, enums, namespaces)

    payload = {
        "source": f"UnityCsReference ({files} C# files)",
        "generatedBy": "Tools/gates/build_unity_api.py",
        "namespaces": sorted({ns for ns in namespaces.values() if ns}),
        "types": {name: sorted(members) for name, members in sorted(types.items())},
        "enums": dict(sorted(enums.items())),
        "shortNames": namespaces,
    }

    target = Path(__file__).resolve().parent / "unity_api_generated.json"
    target.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")

    print(f"Extracted {len(types)} types, {len(enums)} enums from {files} files.")
    print(f"Wrote {target} ({target.stat().st_size / 1_048_576:.1f} MiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
