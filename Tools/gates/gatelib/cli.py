"""Shared CLI harness for gate scripts."""
from __future__ import annotations

import argparse
import json
import sys
import traceback
from typing import Callable

from . import GATES_DIR, Report, rel


def run_gate(gate_id: str, produce: Callable[[], Report], argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"Run {gate_id}.")
    parser.add_argument("--json", dest="json_out", default=None, help="Write machine-readable report to this path.")
    parser.add_argument("--quiet", action="store_true", help="Only print the summary and failures.")
    args = parser.parse_args(argv)

    try:
        report = produce()
    except Exception:  # noqa: BLE001 - a crashed gate is a red gate
        traceback.print_exc()
        report = Report(gate_id)
        report.failed("gate-crash", "Gate raised an unhandled exception; see traceback above.")

    for finding in report.findings:
        if args.quiet and finding.status in {"PASS", "SKIP"}:
            continue
        print(finding)

    for key, value in sorted(report.metrics.items()):
        print(f"  metric {key} = {value}")

    print(report.summary())

    if args.json_out:
        target = GATES_DIR / args.json_out if not str(args.json_out).startswith(("/", "Gates/")) else args.json_out
        from pathlib import Path

        path = Path(target)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report.to_json(), indent=2), encoding="utf-8")
        print(f"report written: {rel(path)}")

    return 0 if report.ok else 1
