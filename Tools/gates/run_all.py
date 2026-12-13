#!/usr/bin/env python3
"""Runs every gate and writes a single machine-readable report.

Usage:
    python3 Tools/gates/run_all.py            # run all gates
    python3 Tools/gates/run_all.py --json     # print the consolidated report only

Exit code is 0 only when every gate is green. The report is written to
`Gates/report.json` and a human summary to `Gates/report.md`, both committed so the
gate results are reviewable without re-running anything.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
GATES_DIR = REPO / "Tools" / "gates"
OUT_DIR = REPO / "Gates"

GATES = [
    ("G1-architecture", [sys.executable, "check_architecture.py"]),
    ("G1-static", [sys.executable, "check_static.py"]),
    ("G1-symbols", [sys.executable, "check_symbols.py"]),
    ("G1-assets", [sys.executable, "check_assets.py"]),
    ("G1-members", [sys.executable, "check_members.py"]),
    ("G2-translator", [sys.executable, "harness/selftest.py"]),
    ("G2-harness", [sys.executable, "harness/runner.py"]),
]

# Floor for the headless suite. RAISE ONLY: every newly-executable test raises this number, so
# a silently deferring or dropping test turns the gate red. Never lower it to make a run green.
MIN_HEADLESS_PASSES = 50

SUMMARY_RE = re.compile(
    r"^(G[12][\w-]*):\s+"
    r"(?:(?P<plain>GREEN|RED|YELLOW)\s+—\s+(?P<p1>\d+) pass,\s+(?P<f1>\d+) fail,\s+(?P<w1>\d+) warn,\s+(?P<s1>\d+) skip"
    r"|(?P<p2>\d+) passed,\s+(?P<f2>\d+) failed,\s+(?P<e2>\d+) errors,\s+(?P<s2>\d+) deferred[^(]*\((?P<t2>\d+) total\))")


def run_gate(name: str, command: list[str]) -> dict:
    result = subprocess.run(command, cwd=GATES_DIR, capture_output=True, text=True, timeout=300)
    output = result.stdout + result.stderr
    lines = [line for line in output.splitlines() if line.strip()]

    summary = None
    for line in lines:
        match = SUMMARY_RE.match(line.strip())
        if not match:
            continue
        groups = match.groupdict()
        if groups.get("plain"):
            summary = {
                "status": groups["plain"],
                "pass": int(groups["p1"]),
                "fail": int(groups["f1"]),
                "warn": int(groups["w1"]),
                "skip": int(groups["s1"]),
            }
        else:
            failures = int(groups["f2"]) + int(groups["e2"])
            checks = int(groups["p2"]) + failures + int(groups["s2"])
            summary = {
                "status": "RED" if failures else "GREEN",
                "pass": int(groups["p2"]),
                "fail": failures,
                "warn": 0,
                "skip": int(groups["s2"]),
                "total": checks,
            }
    failed_checks = [line for line in lines if line.startswith("FAIL")]
    warnings = [line for line in lines if line.startswith("WARN")]

    return {
        "name": name,
        "command": " ".join(command),
        "exitCode": result.returncode,
        "summary": summary,
        "failedChecks": [line[len("FAIL "):] for line in failed_checks],
        "warnings": [line[len("WARN "):] for line in warnings],
        "log": lines,
    }


def write_markdown(report: dict) -> str:
    lines = ["# Chhalawa gate report", ""]
    lines.append(f"Generated: {report['generatedAt']}")
    lines.append(f"Overall: **{report['overall']}**")
    lines.append("")
    lines.append("| Gate | Status | Pass | Fail | Warn | Skip |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for gate in report["gates"]:
        summary = gate["summary"] or {}
        lines.append(
            f"| {gate['name']} | {summary.get('status', 'ERROR')} | {summary.get('pass', 0)} | "
            f"{summary.get('fail', 0)} | {summary.get('warn', 0)} | {summary.get('skip', 0)} |")

    for gate in report["gates"]:
        if gate["failedChecks"]:
            lines.append("")
            lines.append(f"## {gate['name']} failures")
            for check in gate["failedChecks"]:
                lines.append(f"- {check}")

    lines.append("")
    lines.append("## What these gates do and do not prove")
    for note in report["scope"]:
        lines.append(f"- {note}")
    return "\n".join(lines) + "\n"


SCOPE = [
    "**G1-architecture** proves the 11 assemblies form an acyclic dependency graph that matches the GDD layering, "
    "and that every assembly reference resolves to a declared asmdef or package.",
    "**G1-static** proves every C# file parses, preprocessor conditionals balance, no type is declared twice, "
    "no UnityEngine member outside the curated surface is used, no runtime assembly leaks UnityEditor, and no "
    "NotImplemented placeholders ship.",
    "**G1-symbols** proves every `using` resolves, every project type used is reachable through an assembly "
    "reference, and every declared base type/interface exists.",
    "**G1-assets** proves every asset on disk has its `.meta` with the path-derived GUID, every reference in "
    "the generated YAML resolves, and the chapter's trilingual text table and dialogue graph are complete.",
    "**G1-members** proves every member the runtime surface exposes is declared, so an API drift fails here "
    "rather than in the Unity Editor.",
    "**G2-translator** locks the C# -> Python translator's historically fragile shapes (loop steps, dual "
    "indexers, reflection rewrites, `out` parsing) with exact-output regression cases.",
    "**G2-harness** executes every EditMode NUnit test headlessly against the real production sources. "
    f"Tests that need Unity are reported as deferred, never as passing; at least {MIN_HEADLESS_PASSES} tests "
    "must pass (a raise-only floor).",
    "**Not proven here:** actual Unity compilation, rendering, physics, NavMesh, addressables, shader compilation "
    "and on-device performance. Those require the Unity Editor and are listed as remaining work.",
]


def apply_headless_floor(gates: list[dict]) -> None:
    """Enforce MIN_HEADLESS_PASSES on G2-harness (raise-only — see the constant)."""
    for gate in gates:
        if gate["name"] != "G2-harness":
            continue
        summary = gate.get("summary") or {}
        if summary.get("pass", 0) < MIN_HEADLESS_PASSES:
            gate["summary"] = {**summary, "status": "RED"}
            gate["failedChecks"] = list(gate.get("failedChecks") or []) + [
                f"headless passes {summary.get('pass', 0)} < MIN_HEADLESS_PASSES "
                f"{MIN_HEADLESS_PASSES} (raise-only floor)"
            ]
            gate["exitCode"] = max(gate.get("exitCode", 0), 1)


def main() -> int:
    OUT_DIR.mkdir(exist_ok=True)
    gates = [run_gate(name, command) for name, command in GATES]
    apply_headless_floor(gates)

    green = all(gate["exitCode"] == 0 and (gate["summary"] or {}).get("status") == "GREEN"
                for gate in gates)
    report = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "overall": "GREEN" if green else "RED",
        "gates": gates,
        "scope": SCOPE,
    }

    (OUT_DIR / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (OUT_DIR / "report.md").write_text(write_markdown(report), encoding="utf-8")

    for gate in gates:
        summary = gate["summary"] or {}
        print(f"{summary.get('status', 'ERROR'):6} {gate['name']:18} "
              f"{summary.get('pass', 0)} pass / {summary.get('fail', 0)} fail / "
              f"{summary.get('warn', 0)} warn / {summary.get('skip', 0)} skip")
        for failure in gate["failedChecks"][:10]:
            print(f"       FAIL {failure}")

    print()
    print(f"Overall: {report['overall']}  (report written to Gates/report.json + Gates/report.md)")
    return 0 if green else 1


if __name__ == "__main__":
    sys.exit(main())
