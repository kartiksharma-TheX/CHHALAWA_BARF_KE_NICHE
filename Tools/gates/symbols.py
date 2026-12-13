"""Project symbol table + BCL/Unity namespace knowledge for the symbol gate."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from gatelib import SCRIPTS, iter_files, read_text
from gatelib import csharp

DECL_RE = re.compile(
    r"\b(?:public|internal|private|protected|sealed|abstract|static|partial|readonly|unsafe|new|\s)*"
    r"(class|struct|interface|enum|record)\s+([A-Za-z_]\w*)")


@dataclass
class TypeInfo:
    name: str
    namespace: str
    assembly: str
    kind: str
    file: str
    line: int
    base_types: list[str] = field(default_factory=list)
    members: set[str] = field(default_factory=set)

    @property
    def qualified(self) -> str:
        return f"{self.namespace}.{self.name}" if self.namespace else self.name


def asmdef_for_file(path: Path) -> tuple[str, Path]:
    for parent in path.parents:
        candidates = list(parent.glob("*.asmdef"))
        if candidates:
            try:
                name = json.loads(candidates[0].read_text(encoding="utf-8")).get("name", parent.name)
            except json.JSONDecodeError:
                name = parent.name
            return name, candidates[0]
    return "<orphan>", SCRIPTS


def build_index() -> tuple[dict[str, TypeInfo], dict[str, set[str]], dict[str, set[str]]]:
    """Returns (types by qualified name, namespaces -> type names, assembly -> referenced assemblies)."""
    types: dict[str, TypeInfo] = {}
    by_namespace: dict[str, set[str]] = {}
    assemblies: dict[str, set[str]] = {}

    for path in iter_files(SCRIPTS, [".cs"]):
        text = read_text(path)
        assembly, asmdef = asmdef_for_file(path)
        if asmdef.exists() and asmdef.name.endswith(".asmdef"):
            try:
                assemblies[assembly] = set(json.loads(asmdef.read_text(encoding="utf-8")).get("references", []))
            except json.JSONDecodeError:
                assemblies.setdefault(assembly, set())

        namespaces = [ns for ns, _ in csharp.namespaces(text)] or [""]
        namespace = namespaces[0]
        stripped = re.sub(r"//.*", "", text)

        for match in DECL_RE.finditer(stripped):
            line = stripped.count("\n", 0, match.start()) + 1
            info = TypeInfo(match.group(2), namespace, assembly, match.group(1), str(path), line)
            info.base_types = _base_types(stripped, match)
            info.members = _member_names(stripped)
            types.setdefault(info.qualified, info)
            by_namespace.setdefault(namespace, set()).add(info.name)

    return types, by_namespace, assemblies


def _base_types(text: str, match: re.Match) -> list[str]:
    tail = text[match.end():match.end() + 400]
    header_end = tail.find("{")
    if header_end < 0:
        return []
    header = tail[:header_end]
    if ":" not in header:
        return []
    bases = header.split(":", 1)[1]
    bases = bases.split("where")[0]
    return [part.strip().split("<")[0].strip() for part in bases.split(",") if part.strip()]


MEMBER_RE = re.compile(
    r"\b(?:public|internal|private|protected|static|readonly|virtual|override|sealed|abstract|async|"
    r"new|extern|unsafe|partial|\s)+"
    r"(?:[\w<>\[\],.?]+\s+)?([A-Za-z_]\w*)\s*(?:\(|=>|\{|;|,\s*[A-Za-z_])")


def _member_names(text: str) -> set[str]:
    return {match.group(1) for match in MEMBER_RE.finditer(text)}


# Namespaces always available to C# code with no `using`.
# Mirrors the BCL surface referenced by the project. `using System;` brings these in implicitly.
GLOBAL_NAMESPACES = {
    "System", "System.IO", "System.Linq", "System.Text", "System.Collections",
    "System.Collections.Generic", "System.Globalization", "System.Threading",
    "System.Threading.Tasks", "System.Diagnostics", "System.Runtime.CompilerServices",
    "System.Reflection", "System.Guid", "System.Math", "System.Text.RegularExpressions",
}

# Types visible through `using System;` / the BCL root namespaces.
BCL_ROOT_TYPES = {
    "IDisposable", "IAsyncDisposable", "IEnumerable", "ICollection", "IList", "IReadOnlyList",
    "IReadOnlyCollection", "IReadOnlyDictionary", "IDictionary", "IComparer", "IEqualityComparer",
    "IEquatable", "IComparable", "EventArgs", "EventHandler", "Action", "Func", "Predicate",
    "Comparison", "Exception", "ArgumentNullException", "ArgumentException", "InvalidOperationException",
    "NotSupportedException", "NotImplementedException", "ObjectDisposedException", "FormatException",
    "IOError", "IOException", "FileNotFoundException", "DateTime", "DateTimeOffset", "TimeSpan",
    "Math", "Convert", "Array", "String", "Object", "Enum", "Type", "Guid", "Uri", "Random",
    "Console", "Environment", "GC", "Nullable", "Tuple", "ValueTuple", "Lazy", "WeakReference",
    "Encoding", "StringBuilder", "CultureInfo", "NumberStyles", "CancellationToken",
    "CancellationTokenSource", "Task", "Thread", "Interlocked", "Marshal", "Path", "File",
    "Directory", "FileStream", "Stream", "MemoryStream", "StreamReader", "StreamWriter",
    "Stopwatch", "Debug", "Trace", "SerializableAttribute", "Attribute", "ObsoleteAttribute",
    "IsExternalInit", "MemberwiseClone", "HashCode", "Span", "Memory", "ReadOnlySpan",
    "StringComparison", "StringSplitOptions", "MidpointRounding", "DayOfWeek", "TimeZoneInfo",
    "BitConverter", "Buffer", "SByte", "Byte", "Int16", "UInt16", "Int32", "UInt32", "Int64",
    "UInt64", "Single", "Double", "Boolean", "Char", "Decimal", "Void", "Activator", "AppDomain",
    "AppContext", "CSharp", "ArraySegment", "Stack", "Queue", "Dictionary", "HashSet", "List",
}

NESTED_PROJECT_TYPE_NAMES = {"ZoneId"}

UNITY_NAMESPACES = {
    "UnityEngine", "UnityEngine.UI", "UnityEngine.AI", "UnityEngine.Audio",
    "UnityEngine.Events", "UnityEngine.Rendering", "UnityEngine.Rendering.Universal",
    "UnityEngine.SceneManagement", "UnityEngine.Serialization", "UnityEngine.Profiling",
    "UnityEngine.Playables", "UnityEngine.Animations", "UnityEngine.Networking",
    "UnityEngine.Video", "UnityEngine.Tilemaps", "UnityEngine.ParticleSystemJobs",
    "UnityEditor", "UnityEditor.SceneManagement", "UnityEditor.AddressableAssets",
    "UnityEditor.Build", "UnityEditor.Build.Reporting",
    "UnityEditor.Animations", "UnityEngine.InputSystem", "UnityEngine.InputSystem.UI",
    "UnityEngine.InputSystem.Controls", "UnityEngine.Animations.Rigging",
    "UnityEngine.TestTools", "NUnit.Framework", "UnityEditor.TestTools",
    "Unity.Mathematics", "Unity.Collections", "Unity.Jobs", "Unity.Burst",
    "UnityEngine.AddressableAssets", "UnityEngine.ResourceManagement.AsyncOperations",
    "UnityEngine.ResourceManagement.ResourceLocations", "UnityEngine.Experimental.Rendering",
    "UnityEngine.Rendering.Universal.Internal",
}

# Types from these namespaces are resolvable without an explicit using, or via short names that
# C# resolves through the implicit UnityEngine reference in Unity projects.
IMPLICIT_UNITY_TYPES = set()


def known_type_names(types: dict[str, TypeInfo]) -> set[str]:
    names = {info.name for info in types.values()}
    api_path = Path(__file__).resolve().parent / "unity_api.json"
    api = json.loads(api_path.read_text(encoding="utf-8"))["types"]
    for qualified in api:
        names.add(qualified.split(".")[-1])
    names |= BCL_ROOT_TYPES
    return names
