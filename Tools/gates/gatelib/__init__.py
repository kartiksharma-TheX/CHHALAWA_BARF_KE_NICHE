#!/usr/bin/env python3
"""Chhalawa gate tooling — shared utilities.

Everything here is dependency-light and deterministic so `Tools/gates/run_all.py`
can be executed on CI, on the art machine and in this sandbox with identical results.
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator

REPO_ROOT = Path(__file__).resolve().parents[3]
ASSETS = REPO_ROOT / "Assets" / "_Project"
SCRIPTS = ASSETS / "Scripts"
PACKAGES = REPO_ROOT / "Packages"
PROJECT_SETTINGS = REPO_ROOT / "ProjectSettings"
GATES_DIR = REPO_ROOT / "Gates"

# Assemblies that are allowed to reference UnityEditor / use editor namespaces directly.
EDITOR_ALLOWED_ASSEMBLIES = {"Chhalawa.EditorTools"}

# Runtime assemblies in dependency order (used for cycle checks and compile order in the headless runner).
RUNTIME_ASSEMBLY_ORDER = [
    "Chhalawa.Core",
    "Chhalawa.Save",
    "Chhalawa.Platform",
    "Chhalawa.Audio",
    "Chhalawa.Interaction",
    "Chhalawa.Player",
    "Chhalawa.World",
    "Chhalawa.AI",
    "Chhalawa.Narrative",
    "Chhalawa.UI",
]

ALL_ASSEMBLIES = RUNTIME_ASSEMBLY_ORDER + ["Chhalawa.EditorTools"]

# Unity package assemblies the project is allowed to reference, with the manifest package that provides them.
KNOWN_UNITY_ASSEMBLIES = {
    "Unity.InputSystem": "com.unity.inputsystem",
    "Unity.Animation.Rigging": "com.unity.animation.rigging",
    "Unity.AI.Navigation": "com.unity.ai.navigation",
    "guid:8c4dd21966739024fbd72155091d199e": "com.unity.ai.navigation",
    "Unity.Addressables": "com.unity.addressables",
    "Unity.ResourceManager": "com.unity.addressables",
    "Unity.TextMeshPro": "com.unity.ugui",
    "Unity.RenderPipelines.Universal.Runtime": "com.unity.render-pipelines.universal",
    "Unity.RenderPipelines.Universal.Editor": "com.unity.render-pipelines.universal",
    "Unity.RenderPipelines.Core.Runtime": "com.unity.render-pipelines.universal",
    "nunit.framework": "com.unity.test-framework",
    "UnityEngine.TestRunner": "com.unity.test-framework",
    "UnityEditor.TestRunner": "com.unity.test-framework",
}

REQUIRED_ENGINE_VERSION = "6000.3.30f1"
REQUIRED_URP_VERSION = "17.3.0"


@dataclass
class Finding:
    """A single gate result line."""

    gate: str
    check: str
    status: str  # PASS | FAIL | WARN | SKIP
    message: str
    file: str | None = None
    line: int | None = None

    def as_dict(self) -> dict:
        payload = {
            "gate": self.gate,
            "check": self.check,
            "status": self.status,
            "message": self.message,
        }
        if self.file:
            payload["file"] = self.file
        if self.line:
            payload["line"] = self.line
        return payload

    def __str__(self) -> str:
        location = ""
        if self.file:
            location = f" [{self.file}"
            if self.line:
                location += f":{self.line}"
            location += "]"
        return f"{self.status:4} {self.gate}/{self.check}{location}: {self.message}"


@dataclass
class Report:
    gate: str
    findings: list[Finding] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    def add(self, check: str, status: str, message: str, file: str | None = None, line: int | None = None):
        self.findings.append(Finding(self.gate, check, status, message, file, line))
        return self.findings[-1]

    def passed(self, check: str, message: str, **kwargs):
        return self.add(check, "PASS", message, **kwargs)

    def failed(self, check: str, message: str, **kwargs):
        return self.add(check, "FAIL", message, **kwargs)

    def warn(self, check: str, message: str, **kwargs):
        return self.add(check, "WARN", message, **kwargs)

    def skip(self, check: str, message: str, **kwargs):
        return self.add(check, "SKIP", message, **kwargs)

    @property
    def failures(self) -> list[Finding]:
        return [f for f in self.findings if f.status == "FAIL"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.status == "WARN"]

    @property
    def ok(self) -> bool:
        return not self.failures

    def summary(self) -> str:
        counts = {"PASS": 0, "FAIL": 0, "WARN": 0, "SKIP": 0}
        for finding in self.findings:
            counts[finding.status] = counts.get(finding.status, 0) + 1
        verdict = "GREEN" if self.ok else "RED"
        return (
            f"{self.gate}: {verdict} — {counts['PASS']} pass, {counts['FAIL']} fail, "
            f"{counts['WARN']} warn, {counts['SKIP']} skip"
        )

    def to_json(self) -> dict:
        return {
            "gate": self.gate,
            "ok": self.ok,
            "metrics": self.metrics,
            "findings": [f.as_dict() for f in self.findings],
        }


def rel(path: Path | str) -> str:
    """Repository-relative POSIX path for stable report output."""
    text = str(path)
    try:
        return Path(text).resolve().relative_to(REPO_ROOT).as_posix()
    except (ValueError, OSError):
        return text.replace(os.sep, "/")


def iter_files(root: Path, suffixes: Iterable[str]) -> Iterator[Path]:
    suffix_set = {s.lower() for s in suffixes}
    if not root.exists():
        return
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix.lower() in suffix_set:
            yield path


def load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


# ── Unity GUID helpers ──────────────────────────────────────────────────────────────────────────

GUID_RE = re.compile(r"^guid:\s*([0-9a-fA-F]{32})\s*$", re.MULTILINE)


def read_meta_guid(meta_path: Path) -> str | None:
    try:
        match = GUID_RE.search(read_text(meta_path))
    except OSError:
        return None
    return match.group(1).lower() if match else None


def asset_guid_index() -> dict[str, str]:
    """guid -> repository-relative asset path, built from every .meta file under Assets/."""
    index: dict[str, str] = {}
    for meta in (REPO_ROOT / "Assets").rglob("*.meta"):
        guid = read_meta_guid(meta)
        if not guid:
            continue
        asset_path = meta.with_suffix("")
        index.setdefault(guid, rel(asset_path))
    return index


def new_guid(seed: str) -> str:
    """Deterministic 32-hex GUID derived from a stable seed (path + logical name).

    Deterministic GUIDs keep Unity's asset database stable across regenerations, so
    re-running the asset pipeline never produces spurious .meta churn.
    """
    import hashlib

    return hashlib.md5(seed.encode("utf-8")).hexdigest()
