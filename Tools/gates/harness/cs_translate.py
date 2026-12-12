"""A small, deliberately limited C# -> Python translator for the executable test harness.

Scope: the subset of C# used by pure-logic code and tests — classes, structs, enums, properties,
methods, operators, `switch` expressions, `??`, null-conditional access, `$"..."` interpolation,
`using static`, `out`/`ref` parameters, tuples and generics by erasure.

Anything outside that subset raises TranslateError, and the harness then reports the test as
[UnityOnly] rather than silently passing. Being explicit about the limit is the point: a green
headless run must not imply coverage it does not have.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable


class TranslateError(Exception):
    pass


CS_PRIMITIVES = {
    "int": "int", "long": "int", "short": "int", "byte": "int", "sbyte": "int",
    "uint": "int", "ulong": "int", "ushort": "int",
    "float": "float", "double": "float", "decimal": "float",
    "bool": "bool", "string": "str", "char": "str", "object": "object", "void": "None",
}

KEYWORDS_NOT_TYPES = {"class", "struct", "interface", "enum", "record", "return", "new", "public",
                      "private", "protected", "internal", "static", "readonly", "const", "override",
                      "virtual", "abstract", "sealed", "partial", "async", "await", "using", "namespace",
                      "if", "else", "for", "foreach", "while", "switch", "case", "default", "break",
                      "continue", "try", "catch", "finally", "throw", "get", "set", "where", "this",
                      "base", "null", "true", "false", "in", "out", "ref", "params", "operator", "implicit",
                      "explicit", "event", "delegate", "value", "typeof", "is", "as", "lock", "fixed"}


def mask_string_contents(text: str) -> str:
    """Replaces string-literal contents with spaces, preserving every index.

    Index-preserving is the whole point: callers scan the masked copy for structure and then slice the
    *original* with the same offsets. Masking to a shorter placeholder ("") silently shifts every
    later offset and produces corrupt output that is still syntactically valid.
    """
    out = list(text)
    i = 0
    length = len(text)
    while i < length:
        if text[i] == '"':
            i += 1
            while i < length:
                if text[i] == "\\":
                    out[i] = " "
                    if i + 1 < length:
                        out[i + 1] = " "
                    i += 2
                    continue
                if text[i] == '"':
                    break
                out[i] = " "
                i += 1
            i += 1
            continue
        i += 1
    return "".join(out)


def strip_attributes(text: str) -> str:
    """Removes [Attribute] lines/segments that are not meaningful to the translator."""
    out = []
    depth = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "[":
            # Only treat as attribute if it starts a line (after whitespace) or follows another attribute.
            preceding = text[:i].rstrip()
            if not preceding or preceding.endswith(("{", "}", ";", "]", "\n")) or preceding.endswith("]"):
                # scan balanced
                depth = 1
                j = i + 1
                while j < len(text) and depth:
                    if text[j] == "[":
                        depth += 1
                    elif text[j] == "]":
                        depth -= 1
                    j += 1
                # `[QualityPreset.Low] = new QualityProfile(...)` is a collection-initialiser index
                # key, not an attribute: an attribute is never followed by `=`.
                k = j
                while k < len(text) and text[k] in " \t\r\n":
                    k += 1
                if k < len(text) and text[k] == "=":
                    out.append(text[i:j])
                    i = j
                    continue
                i = j
                continue
        out.append(ch)
        i += 1
    return "".join(out)


# Length-preserving sentinels: char literals containing braces or quotes would otherwise confuse the
# brace scanners. They are restored verbatim in the emitted Python.
_CHAR_MASK = {"'{'": "'\x01'", "'}'": "'\x02'"}


def mask_char_literals(text: str) -> str:
    if "'" not in text:
        return text
    return re.sub(r"'(?:[^'\\\n]|\\.)'",
                  lambda m: _CHAR_MASK.get(m.group(0), m.group(0)), text)


def unmask_char_literals(text: str) -> str:
    for original, sentinel in _CHAR_MASK.items():
        text = text.replace(sentinel, original)
    return text


def apply_outside_strings(text: str, pattern: str, repl, flags: int = 0) -> str:
    """Runs a regex over `text` but never inside a C# string literal.

    Keyword rewrites (`in`/`out` modifiers, `new` collection forms) would otherwise corrupt test
    fixtures and localisation strings that merely contain those words.
    """
    out: list[str] = []
    i = 0
    chunk_start = 0
    while i < len(text):
        char = text[i]
        if char == '"':
            if i > chunk_start:
                out.append(re.sub(pattern, repl, text[chunk_start:i], flags=flags))
            j = i + 1
            while j < len(text):
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == char:
                    j += 1
                    break
                j += 1
            out.append(text[i:j])
            i = chunk_start = j
            continue
        i += 1
    if chunk_start < len(text):
        out.append(re.sub(pattern, repl, text[chunk_start:], flags=flags))
    return "".join(out)


def strip_preprocessor(text: str) -> str:
    """Removes `#if ...` blocks that the headless build has no symbol for.

    `#if UNITY_EDITOR` regions guard editor-only logging; the harness is not an editor build, so the
    block goes away entirely — exactly as the C# compiler would drop it.
    """
    lines = text.split("\n")
    out: list[str] = []
    stack: list[bool] = []          # True = emitting, False = inside a skipped branch
    emitted_taken: list[bool] = []
    for line in lines:
        stripped = line.strip()
        directive = re.match(r"^#(if|elif|else|endif|define|undef)\b(.*)$", stripped)
        if directive:
            kind, rest = directive.group(1), directive.group(2).strip()
            emitting = not stack or stack[-1]
            if kind == "if":
                condition = self_eval(rest)
                stack.append(emitting and condition)
                emitted_taken.append(condition)
            elif kind == "elif":
                if stack:
                    previous = emitted_taken[-1]
                    condition = self_eval(rest)
                    stack[-1] = (emitting or True) and (not previous) and condition
                    emitted_taken[-1] = previous or condition
            elif kind == "else":
                if stack:
                    stack[-1] = not emitted_taken[-1] and (len(stack) == 1 or stack[-2])
                    emitted_taken[-1] = True
            elif kind == "endif":
                if stack:
                    stack.pop()
                    if emitted_taken:
                        emitted_taken.pop()
            continue
        if not stack or all(stack):
            out.append(line)
    return "\n".join(out)


def self_eval(condition: str) -> bool:
    """`#if` conditions in this codebase are UNDEFINED symbols (`UNITY_EDITOR`, `CBL_DEV_LOG`)."""
    return False


def strip_comments(text: str) -> str:
    result = []
    i = 0
    in_str = False
    in_char = False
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
        if in_char:
            result.append(ch)
            if ch == "\\":
                result.append(nxt)
                i += 2
                continue
            if ch == "'":
                in_char = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            result.append(ch)
            i += 1
            continue
        if ch == "'" and _is_char_literal_start(text, i):
            width = 4 if text[i + 1] == "\\" else 3
            result.append(text[i:i + width])
            i += width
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


def _is_char_literal_start(text: str, i: int) -> bool:
    """True when text[i] is an apostrophe that opens a C# char literal (e.g. 'a', '\\n', '{')."""
    if i + 2 >= len(text):
        return False
    # An apostrophe inside a word is a contraction or a quote inside a string, never a char literal.
    if i > 0 and (text[i - 1].isalnum() or text[i - 1] in "\\\"_"):
        return False
    if text[i + 1] == "\\":
        return i + 3 < len(text) and text[i + 3] == "'"
    return text[i + 2] == "'"


def find_matching(text: str, start: int, open_ch: str = "{", close_ch: str = "}") -> int:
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
        elif ch == "'" and _is_char_literal_start(text, i):
            i += 4 if text[i + 1] == "\\" else 3
            continue
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise TranslateError("Unbalanced braces")


def split_top_level(text: str, separator: str = ";") -> list[str]:
    parts = []
    depth = 0
    current = []
    in_str = False
    i = 0
    while i < len(text):
        ch = text[i]
        if in_str:
            current.append(ch)
            if ch == "\\":
                current.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            current.append(ch)
        elif ch in "([{":
            depth += 1
            current.append(ch)
        elif ch in ")]}":
            depth -= 1
            current.append(ch)
        elif depth == 0 and text.startswith(separator, i):
            parts.append("".join(current))
            current = []
            i += len(separator)
            continue
        else:
            current.append(ch)
        i += 1
    if "".join(current).strip():
        parts.append("".join(current))
    return parts


@dataclass
class TranslatedType:
    kind: str                     # class | struct | enum | interface
    name: str
    namespace: str
    methods: dict[str, str] = field(default_factory=dict)      # name -> python def source
    properties: dict[str, str] = field(default_factory=dict)   # name -> expression
    fields: dict[str, str] = field(default_factory=dict)       # name -> default expression


class Translator:
    """Translates one compilation unit. Module-level output goes into `sections`."""

    def __init__(self, runtime_names: set[str], extra_globals: dict | None = None,
                 extensions: dict[str, str] | None = None):
        self.runtime_names = runtime_names
        self.extensions = extensions or {}
        self.extra_globals = extra_globals or {}
        self.out_lines: list[str] = []
        self.types: dict[str, TranslatedType] = {}
        self.current_fields: set[str] = set()
        self._current_out = None
        self._out_callers = set()
        self.unsupported: list[str] = []

    # ── top level ──────────────────────────────────────────────────────────────────────────

    def translate_file(self, text: str, namespace_hint: str, class_filter: str | None = None) -> None:
        text = mask_char_literals(text)
        text = strip_comments(strip_preprocessor(text))
        text = strip_attributes(text)
        # `static void Publish<T>(T e) where T : IGameEvent { ... }` — a generic constraint sits between
        # the signature and the body, so neither the method matcher nor the body scanner recognised it.
        # The constraint has no meaning for the translation: every type is duck-typed.
        # The constraint list is a short, brace-free run before the body: bounding the character class
        # (no `(` or `{`) keeps the substitution from swallowing the method body that follows.
        # The lookahead must include `(`: `Publish<T>(T e) where T : IGameEvent { }` has the constraint
        # *after* the parameter list, and without it the strip silently did nothing.
        text = re.sub(r"\bwhere\s+[A-Za-z_]\w*\s*:\s*[A-Za-z_<>,\[\]\.\? ]+?(?=\s*\{|\s*;|\s*=>|\(\s*\))",
                      "", text)
        # A declaration starts a line (indented) and is not inside a body: anchoring on that keeps the
        # rewrite away from `a < b` comparisons, which the same shape would otherwise hit.
        # Only the `<...>` after the name goes: the modifiers and the return type must survive, because
        # `is_static` is read from them (`public static void Publish<T>` losing `public static` made the
        # method an instance one, and `EventBus.Publish(x)` an AttributeError).
        text = re.sub(r"(?m)^([ \t]*(?:(?:public|private|protected|internal|static|readonly|"
                      r"virtual|override|sealed|abstract|async|partial|unsafe|new)\s+)+"
                      r"[\w<>\[\]\.\?]+\s+[A-Za-z_]\w*)\s*<[A-Za-z_][\w, ]*?>?\s*>\s*(?=\()",
                      r"\1", text)
        text = self._fix_using_static(text)

        # Drop using/namespace directives, keep the bodies.
        text = re.sub(r"^\s*using\s+[^;]+;\s*$", "", text, flags=re.MULTILINE)
        ns_match = re.search(r"^\s*namespace\s+([\w.]+)", text, flags=re.MULTILINE)
        namespace = ns_match.group(1) if ns_match else namespace_hint
        text = re.sub(r"^\s*namespace\s+[\w.]+\s*", "", text, flags=re.MULTILINE)

        # Walk declarations at brace depth 0 of the (already de-namespaced) body.
        body = text
        index = 0
        pattern = re.compile(r"\b(class|struct|interface|enum)\s+([A-Za-z_]\w*)")
        while True:
            match = pattern.search(body, index)
            if not match:
                break
            kind, name = match.group(1), match.group(2)
            if class_filter and name != class_filter:
                # Skip this type entirely.
                open_idx = body.find("{", match.end())
                if open_idx < 0:
                    break
                close_idx = find_matching(body, open_idx)
                index = close_idx + 1
                continue

            # Find the type's opening brace, skipping array initialisers in a base list like
            # `: IEquatable<int[]> { ... }`.
            open_idx = body.find("{", match.end())
            if open_idx < 0:
                break


            if kind == "enum":
                close_idx = find_matching(body, open_idx)
                self._translate_enum(name, namespace, body[open_idx + 1:close_idx])
                index = close_idx + 1
                continue

            # Header between name and body may carry base types.
            header = body[match.end():open_idx]
            close_idx = find_matching(body, open_idx)
            # A nested type is translated inline; it must not leave *its* "in class body" state behind
            # for the parent type's remaining members.
            saved_class_body = getattr(self, "_in_class_body", False)
            saved_parent = (getattr(self, "current_fields", None),
                            getattr(self, "_class_name", None),
                            getattr(self, "_class_props", None),
                            getattr(self, "_static_fields", None))
            try:
                self._translate_type(kind, name, namespace, body[open_idx + 1:close_idx], header)
            finally:
                self._in_class_body = saved_class_body
                # The nested type's members were registered into the *parent's* field/property maps
                # (`Channel`'s consts became GameLog fields), so restoring all of them is part of
                # leaving the nested scope — otherwise a later `GameLog.Channel.Player` resolves
                # against a class attribute that was never emitted.
                if saved_parent[0] is not None:
                    self.current_fields = saved_parent[0]
                if saved_parent[1] is not None:
                    self._class_name = saved_parent[1]
                if saved_parent[2] is not None:
                    self._class_props = saved_parent[2]
                if saved_parent[3] is not None:
                    self._static_fields = saved_parent[3]
            # Recurse into the body before moving past it: a nested type is declared *inside* this
            # span, and jumping to `close_idx + 1` skipped it entirely (GameLog.Channel was never
            # emitted, so every `GameLog.Channel.Player` call site raised AttributeError).
            self._translate_nested(body, open_idx + 1, close_idx, namespace, name)
            index = close_idx + 1

    def _translate_nested(self, body: str, start: int, end: int, namespace: str,
                          parent: str) -> None:
        """Translates declarations nested inside a type body, innermost-last-safe."""
        pattern = re.compile(r"\b(class|struct|interface|enum)\s+([A-Za-z_]\w*)")
        index = start
        while True:
            match = pattern.search(body, index, end)
            if not match:
                return
            kind, name = match.group(1), match.group(2)
            open_idx = body.find("{", match.end())
            if open_idx < 0 or open_idx >= end:
                return
            close_idx = find_matching(body, open_idx)
            if close_idx < 0 or close_idx > end:
                return
            if kind == "enum":
                self._translate_enum(name, namespace, body[open_idx + 1:close_idx])
            else:
                header = body[match.end():open_idx]
                saved_class_body = getattr(self, "_in_class_body", False)
                saved_parent = (getattr(self, "current_fields", None),
                                getattr(self, "_class_name", None),
                                getattr(self, "_class_props", None),
                                getattr(self, "_static_fields", None))
                # Capture the parent name *before* translating: `_translate_type` immediately
                # rebinds `_class_name` to the nested type, so reading it afterwards gave `Channel`.
                parent_name = parent
                produced = len(self.out_lines)
                try:
                    self._translate_type(kind, name, namespace, body[open_idx + 1:close_idx], header)
                finally:
                    self._in_class_body = saved_class_body
                    if saved_parent[0] is not None:
                        self.current_fields = saved_parent[0]
                    if saved_parent[1] is not None:
                        self._class_name = saved_parent[1]
                    if saved_parent[2] is not None:
                        self._class_props = saved_parent[2]
                    if saved_parent[3] is not None:
                        self._static_fields = saved_parent[3]
                if len(self.out_lines) > produced:
                    self.out_lines.append(f"{parent_name}.{name} = {name}")
            index = close_idx + 1

    def _fix_using_static(self, text: str) -> str:
        # `using static X.Mathf;` means Mathf members are in scope: emulate by importing names.
        statics = re.findall(r"using\s+static\s+[\w.]+\.(\w+)\s*;", text)
        for name in statics:
            self.out_lines.append(f"from __main__ import *  # using static {name}")
        return text

    # ── declarations ───────────────────────────────────────────────────────────────────────

    def _translate_enum(self, name: str, namespace: str, body: str) -> None:
        members = []
        current = 0
        for raw in split_top_level(body, ","):
            entry = raw.strip()
            if not entry:
                continue
            if "=" in entry:
                member, value = entry.split("=", 1)
                value = value.strip()
                current = self._eval_const(value)
            else:
                member = entry
            members.append((member.strip(), current))
            current += 1

        lines = [f"class {name}:", "    _CS_ENUM = True"]
        for member, value in members:
            lines.append(f"    {member} = {value}")
        name_map = ", ".join(f"{v}: '{m}'" for m, v in members)
        lines.append(f"    _NAMES = {{ {name_map} }}")
        # `Enum.GetValues(typeof(T)).Length` needs the member count, as in .NET.
        member_map = ", ".join(f"'{m}': {v}" for m, v in members)
        lines.append(f"    __members__ = {{ {member_map} }}")
        self.out_lines.append(unmask_char_literals("\n".join(lines)))
        self.types[name] = TranslatedType("enum", name, namespace)

    def _eval_const(self, value: str) -> int:
        try:
            return int(eval(value, {"__builtins__": {}}, {}))
        except Exception:
            return 0

    # C# base types that have a direct Python meaning. Anything else (a project interface, a generic
    # base) is dropped: the translated class has no equivalent inheritance and keeping the name would
    # only produce a NameError.
    _PYTHON_BASES = {
        "Exception": "Exception",
        "SystemException": "Exception",
        "ArgumentException": "Exception",
        "InvalidOperationException": "Exception",
        "NotSupportedException": "Exception",
    }

    def _python_bases(self, header: str) -> str:
        """`": Exception, IDisposable"` -> `"(Exception)"` for the emitted class statement.

        Constructors that chain to `base(...)` rely on this: a translated
        `class JsonParseException:` with `super().__init__(message)` calls `object.__init__`, which
        takes no message.
        """
        match = re.search(r"^\s*:\s*([^{]+)", header or "")
        if not match:
            return ""
        bases = []
        for entry in match.group(1).split(","):
            base = entry.strip().split("<")[0].strip()
            py = self._PYTHON_BASES.get(base)
            if py and py not in bases:
                bases.append(py)
        return f"({', '.join(bases)})" if bases else ""

    def _translate_type(self, kind: str, name: str, namespace: str, body: str, header: str) -> None:
        info = TranslatedType(kind, name, namespace)
        self.current_fields = set()
        self._class_name = name
        self._pending_fields: list[str] = []
        lines = [f"class {name}{self._python_bases(header)}:"]

        # A field initialiser may call another member of the same type (`s_enabled = CreateDefaults()`),
        # which does not exist yet while the class body is executing. Defer those after the class.
        self._deferred_fields: list[tuple[str, str]] = []

        chunks = self._top_level_chunks(body)
        self._prescan_fields(chunks)
        self._prescan_properties(chunks, name)
        self._method_names = {m.group(1)
                              for m in re.finditer(r"\b([A-Za-z_]\w*)\s*\([^;{}]*\)\s*(?:\{|=>)", body)}
        # `static void MovePage(int d)` -> MovePage; the capture must be the *name*, after the return type.
        # `static void MovePage(int d)` -> MovePage; the capture must be the *name*, after the return type.
        # The name may be generic (`static void Publish<T>(T e)`): without the optional `<...>` the
        # match stops at `Publish`, the method is not recorded as static, and the emitted Python takes
        # `self` — so a call through the type (`EventBus.Publish(x)`) raises AttributeError instead of
        # dispatching. Allow the parameter list.
        self._static_method_names = {m.group(2) for m in re.finditer(
            rf"\bstatic\s+(?:readonly\s+)?([A-Za-z_][\w<>,\[\]\.\?]*)\s+([A-Za-z_]\w*)\s*(?:<[^<>]*>)?\s*\(",
            body)}
        self._instance_method_names = {m.group(2)
                                       for m in re.finditer(
                                           rf"(?:(?:public|private|protected|internal|static|virtual|override|"
                                           rf"async|sealed)\s+)*([A-Za-z_][\w<>,\[\]\.\?]*)\s+"
                                           rf"([A-Za-z_]\w*)\s*\([^;{{}}]*\)\s*(?:\{{|=>)", body)
                                       if not re.search(
                                           rf"\bstatic\b[^;{{}}]*\b{re.escape(m.group(2))}\s*\(", body)}
        self._static_fields = self._scan_static_fields(body)
        self._indexer_types = {}
        # Collect only type-scope const fields. Local const declarations live inside a method chunk
        # and must not be emitted/qualified as class members.
        self._constants = set()
        self._constant_types = {}
        for candidate in chunks:
            declaration = " ".join(candidate.split())
            const_field = re.match(
                rf"^(?:(?:{'|'.join(self.MODIFIERS)})\s+)*const\s+([A-Za-z_][\w<>,\[\]\.\?]*)\s+"
                r"([A-Za-z_]\w*)\s*=.*;\s*$", declaration)
            if const_field:
                const_type, const_name = const_field.group(1), const_field.group(2)
                self._constants.add(const_name)
                self._constant_types[const_name] = const_type
                self.current_fields.discard(const_name)
                self._static_fields.add(const_name)
        self._in_static_body = False
        chunks = self._prepare_overloads(chunks, name, lines)

        for chunk in chunks:
            chunk = chunk.strip()
            if not chunk:
                continue
            try:
                self._emit_member(chunk, name, info, lines)
            except TranslateError as error:
                self.unsupported.append(f"{name}: {error}")


        if self._indexer_types:
            lines.append("    def __getitem__(self, key):")
            if "int" in self._indexer_types and "string" in self._indexer_types:
                lines.append(f"        if isinstance(key, int): return self.{self._indexer_types['int']}(key)")
                lines.append(f"        return self.{self._indexer_types['string']}(key)")
            elif "int" in self._indexer_types:
                lines.append(f"        return self.{self._indexer_types['int']}(key)")
            else:
                lines.append(f"        return self.{next(iter(self._indexer_types.values()))}(key)")

        ctor_fields = re.findall(r"this\.([A-Za-z_]\w*)\s*=", body)
        for field_name in ctor_fields:
            if not any(line.strip().startswith(f"{field_name} =") for line in lines):
                self._pending_fields.append(f"    {field_name} = None")
        if kind == "struct":
            lines.insert(1, "    _CS_STRUCT = True")
        if self.current_fields:
            field_list = ", ".join(f"'{f}'" for f in sorted(self.current_fields))
            lines.insert(1, f"    _CS_FIELDS = [{field_list}]")
        if self._pending_fields:
            lines[1:1] = self._pending_fields
        lines = self._split_mutable_defaults(lines)
        if len(lines) == 1:
            lines.append("    pass")

        self.out_lines.append(unmask_char_literals("\n".join(lines)))
        for field_name, value in self._deferred_fields:
            # The initialiser was translated inside the class body, so a call to a sibling static
            # method came out as `GameLog.CreateDefaults()`; after the class statement that prefix is
            # the class object, so it has to go.
            # The initialiser may or may not already carry the class prefix, depending on whether it
            # was translated in a static body; normalise to exactly one so the call resolves after the
            # class statement, where the type is a real object.
            bare = re.sub(rf"(?<![\w.]){re.escape(name)}\.", "", value)
            self.out_lines.append(f"{name}.{field_name} = {name}.{bare}")
        self._deferred_fields = []
        self.types[name] = info

    MODIFIERS = ("public", "private", "protected", "internal", "static", "readonly", "const",
                 "virtual", "override", "sealed", "abstract", "async", "partial", "unsafe", "new")

    # Reserved: field registration happens per type via _prescan_fields.

    _OVERLOAD_RE = re.compile(
        r"^(?:(?:public|private|protected|internal|static|readonly|virtual|override|sealed|abstract|"
        r"async|partial|unsafe|new)\s+)*"
        r"([A-Za-z_][\w<>,\[\]\.\?]*)\s+([A-Za-z_]\w*)\s*\(([^()]*)\)\s*(?:\{|=>)",
        re.DOTALL)

    @staticmethod
    def _overload_check(type_name: str, var: str) -> str:
        base = type_name.strip().rstrip("?").split("<")[0].strip()
        if base == "bool":
            return f"isinstance({var}, bool)"
        if base in ("int", "long", "short", "byte", "uint", "ulong"):
            return f"isinstance({var}, int) and not isinstance({var}, bool)"
        if base in ("float", "double", "decimal"):
            return f"isinstance({var}, (int, float)) and not isinstance({var}, bool)"
        if base in ("string", "char"):
            return f"isinstance({var}, str)"
        if base == "object":
            return "True"
        return f"isinstance({var}, {base})"

    @staticmethod
    def _scan_static_fields(body: str) -> set[str]:
        """Names of fields declared `static` in this type body.

        A regex cannot do this reliably: the declared type may be generic with a space in its argument
        list (`static readonly Dictionary<Preset, Profile> s_profiles = ...`), `static` also introduces
        properties and methods, and an initialiser may itself be a brace block. So scan each
        declaration: after the word `static`, walk the declared type (balanced angles), take the
        identifier after it, and require that the next non-space character is one of `=`, `;` or `,`.
        A property has `{` there and a method has `(` — both are excluded by construction.

        A `const` is implicitly static in C#, so it belongs here too (`AnalogDeadZone` is written bare
        from any static body, exactly as the compiler allows).
        """
        names: set[str] = set()
        # Only declarations at the direct type-body depth count. The same words occur in method
        # bodies (`const ulong offset = ...`); misclassifying those locals as fields rewrites them to
        # `SaveEnvelope.offset` and makes checksum execution fail at runtime.
        depths = [0] * (len(body) + 1)
        depth = 0
        quote = None
        escaped = False
        for index, char in enumerate(body):
            depths[index] = depth
            if quote:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    quote = None
                continue
            if char in ('"', "'"):
                quote = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth = max(0, depth - 1)
        depths[len(body)] = depth
        for match in re.finditer(r"\b(?:static|const)\s+(?:readonly\s+)?", body):
            if depths[match.start()] != 0:
                continue
            cursor = match.end()
            depth = 0
            # Skip the declared type: identifiers, dots and a balanced `<...>` argument list.
            while cursor < len(body):
                char = body[cursor]
                if char == "<":
                    depth += 1
                elif char == ">":
                    depth -= 1
                elif depth == 0 and not (char.isalnum() or char in "_. \t\r\n[]?,"):
                    break
                cursor += 1
            declaration = body[match.end():cursor]
            # The name is the *last* identifier before the terminator: `<...> s_profiles` ends there.
            name_match = re.search(r"([A-Za-z_]\w*)\s*$", declaration)
            terminator = re.match(r"\s*([=;,])", body[cursor:])
            if name_match and terminator:
                names.add(name_match.group(1))
        return names

    def _prepare_overloads(self, chunks: list[str], type_name: str, lines: list[str]) -> list[str]:
        """C# may declare one method name several times; Python keeps only the last.

        Same-name, same-arity methods are renamed and a dispatcher is emitted that picks the
        overload whose declared parameter types match the runtime arguments — the same resolution the
        C# compiler performs statically, done with a type check each.
        """
        groups: dict[tuple[str, int], list[tuple[int, list[str], bool, bool]]] = {}
        for index, chunk in enumerate(chunks):
            text = " ".join(mask_char_literals(chunk).split())
            match = self._OVERLOAD_RE.match(text)
            if not match or match.group(2) == type_name:
                continue
            params = split_top_level(match.group(3), ",")
            types = []
            for raw in params:
                bits = re.sub(r"\b(this|params|ref|out|in)\b", "", raw).split("=")[0].split()
                if len(bits) < 2:
                    types.append(None)
                else:
                    types.append(bits[-2])
            static = "static" in match.group(0).split(match.group(1))[0].split()
            groups.setdefault((match.group(2), len(params)), []).append((index, types, static, True))

        dispatchers: list[str] = []
        for (method_name, arity), entries in groups.items():
            if len(entries) < 2:
                continue
            variant_names = []
            for position, (index, types, static, _) in enumerate(entries):
                chunk = chunks[index]
                text = mask_char_literals(chunk)
                match = re.search(rf"\b{re.escape(method_name)}\s*\(", text)
                if not match:
                    continue
                variant = f"{method_name}__ov{position}"
                chunks[index] = chunk[:match.start()] + variant + chunk[match.end() - 1:]
                variant_names.append((variant, types))
            if not variant_names:
                continue

            # C# allows a static overload beside an instance one (`Set(key, value)` / `Set(key, int)`),
            # so each variant is dispatched through its own kind.
            static_by_variant = {name: entry[2] for name, entry in zip(
                [v for v, _ in variant_names], entries)}
            all_static = all(static_by_variant.values())
            param_names = [f"a{i}" for i in range(arity)]
            signature = ", ".join(param_names) if all_static else ", ".join(["self"] + param_names)
            call_args = ", ".join(param_names)
            body = []
            for variant, types in variant_names:
                checks = [self._overload_check(t, p) for t, p in zip(types, param_names) if t is not None]
                condition = " and ".join(checks) if checks else "True"
                owner = type_name if static_by_variant.get(variant) else "self"
                body.append(f"        if {condition}:")
                body.append(f"            return {owner}.{variant}({call_args})")
            fallback = variant_names[0][0]
            owner = type_name if static_by_variant.get(fallback) else "self"
            body.append(f"        return {owner}.{fallback}({call_args})")
            prefix = "    @staticmethod\n" if all_static else ""
            dispatchers.append(
                f"{prefix}    def {method_name}({signature}):\n" + "\n".join(body))

        for dispatcher in dispatchers:
            lines.append(dispatcher)
        return chunks

    def _prescan_fields(self, chunks: list[str]) -> None:
        """Registers declared field names before any member is emitted (order-independent)."""
        # The declared type is needed too: `_flags.Add(x)` on a `HashSet<string>` is a set insert,
        # while `_orderedFlags.Add(x)` on a `List<string>` is an append. Without the type the
        # translator cannot tell them apart and emits `.append` for both.
        self._field_types = {}
        for chunk in chunks:
            text = " ".join(chunk.split())
            # Only brace-less members are fields: a method body (`... { var ids = new HashSet(); }`)
            # would otherwise register its *locals* as fields of the type, and `_field_types` is
            # consulted for every receiver.
            if "{" in text:
                continue
            match = re.match(
                rf"^(?:(?:{'|'.join(self.MODIFIERS)})\s+)*([A-Za-z_][\w<>,\[\]\.\?]*)\s+"
                r"([A-Za-z_]\w*)\s*(?:=|;|$)", text)
            if match:
                self._field_types[match.group(2)] = match.group(1)
            else:
                # `const ulong offset = ...;` — a local constant. Without it the declaration falls
                # through to the statement layer, which emits bare C# (`const ulong offset = 1`).
                local = re.match(rf"^(?:{'|'.join(self.MODIFIERS)})\s+([A-Za-z_][\w<>,\[\]\.\?]*)\s+"
                                 r"([A-Za-z_]\w*)\s*(?:=|;|$)", text)
                if local:
                    self._field_types[local.group(2)] = local.group(1)
        pattern = re.compile(
            rf"^(?:(?:{'|'.join(self.MODIFIERS)})\s+)*([A-Za-z_][\w<>,\[\]\.\?]*)\s+([A-Za-z_]\w*)\s*(?:=[^;]*)?;\s*$",
            re.DOTALL)
        event_pattern = re.compile(
            rf"^(?:(?:{'|'.join(self.MODIFIERS)})\s+)*event\s+[A-Za-z_][\w<>,.\[\]\? ]*?\s+"
            r"([A-Za-z_]\w*)\s*;\s*$")
        for chunk in chunks:
            text = " ".join(chunk.split())
            match = pattern.match(text)
            if match and match.group(1) not in ("return", "new"):
                self.current_fields.add(match.group(2))
                continue
            # An event is a nullable delegate field, and C# lets it be raised by a member declared
            # *above* it; `Apply` appears before `event Action SettingsChanged`, so the name has to be
            # known up front or the raise stays an unqualified name and raises NameError.
            event = event_pattern.match(text)
            if event:
                self.current_fields.add(event.group(1))

    def _param_names(self, params: str) -> set[str]:
        names = set()
        for raw in split_top_level(params, ","):
            bits = re.sub(r"\b(this|params|ref|out|in)\b", "", raw).split("=")[0].split()
            if bits:
                names.add(bits[-1].replace("@", ""))
        return names

    def _shadow_names(self, params: str) -> set[str]:
        names = set()
        for raw in split_top_level(params, ","):
            bits = re.sub(r"\b(this|params|ref|out|in)\b", "", raw).split("=")[0].split()
            if not bits:
                continue
            name = bits[-1].replace("@", "")
            if name in getattr(self, "_class_props", {}):
                names.add(name)
        return names

    def _prescan_properties(self, chunks: list[str], type_name: str) -> None:
        """Maps every `Type Name { get; }` / `{ get; set; }` member to whether it has a setter.

        The accessor body may contain braces of its own (`get { if (...) return x; }`), so the
        accessor list is taken as a balanced span rather than "anything but a brace": a property with
        a nested body used to be skipped entirely, which left it out of `_class_props` and made every
        bare read of it fail with NameError.
        """
        self._class_props: dict[str, bool] = {}
        pattern = re.compile(
            rf"^(?:(?:{'|'.join(self.MODIFIERS)})\s+)*([A-Za-z_][\w<>,\[\]\.\?\s]*?)\s+"
            r"([A-Za-z_]\w*)\s*\{", re.DOTALL)
        for chunk in chunks:
            text = " ".join(mask_char_literals(chunk).split())
            match = pattern.match(text)
            if not match or match.group(1) in ("return", "new", "else", "try", "do"):
                continue
            open_brace = match.end() - 1
            if find_matching(text, open_brace, "{", "}") != len(text) - 1:
                continue
            accessors = text[open_brace + 1:-1]
            # A method also has `Type Name {`, but its body has statements, not `get`/`set`.
            if not re.search(r"\b(get|set)\b", accessors):
                continue
            # A nested *type* (`public static class Channel { const ... }`) has the same shape, and
            # treating it as a property emitted `def Channel(self): return self._Channel` — which
            # silently turned every `GameLog.Channel.Player` call site into an AttributeError.
            # A nested type begins with its own modifiers (`public static class Channel`), so the
            # keyword has to be searched for, not anchored at the start of the accessor text.
            if re.search(r"\b(?:class|struct|interface|enum|record|delegate)\s+[A-Za-z_]\w*", accessors):
                continue
            self._class_props[match.group(2)] = "set" in accessors

    def _top_level_chunks(self, body: str) -> list[str]:
        """Splits a type body into members (field/property/method) at brace depth 0."""
        chunks: list[str] = []
        current: list[str] = []
        depth = 0
        in_str = False
        i = 0
        while i < len(body):
            ch = body[i]
            if in_str:
                current.append(ch)
                if ch == "\\" and i + 1 < len(body):
                    current.append(body[i + 1])
                    i += 2
                    continue
                if ch == '"':
                    in_str = False
                i += 1
                continue
            if ch == "'" and _is_char_literal_start(body, i):
                # A char literal such as '"' or '(' would otherwise open a string or shift the depth.
                width = 4 if body[i + 1] == "\\" else 3
                current.append(body[i:i + width])
                i += width
                continue
            if ch == '"':
                in_str = True
                current.append(ch)
                i += 1
                continue
            if ch == "{":
                depth += 1
                current.append(ch)
                i += 1
                continue
            if ch == "}":
                depth -= 1
                current.append(ch)
                i += 1
                if depth == 0:
                    # A method body just closed: emit unless the next token is `else`/`catch`/`finally`.
                    rest = body[i:].lstrip()
                    if rest.startswith(("else", "catch", "finally", "while")):
                        continue
                    # A brace that belonged to an expression (a switch expression, an object or
                    # collection initialiser) is followed by the `;` that ends the member.
                    k = i
                    while k < len(body) and body[k] in " \t\r\n":
                        k += 1
                    if k < len(body) and body[k] == ";":
                        current.append(";")
                        i = k + 1
                    chunks.append("".join(current))
                    current = []
                continue
            if ch == ";" and depth == 0:
                current.append(ch)
                chunks.append("".join(current))
                current = []
                i += 1
                continue
            current.append(ch)
            i += 1
        if "".join(current).strip():
            chunks.append("".join(current))
        return chunks

    MUTABLE_DEFAULT = re.compile(r"^(set\(\s*\)|dict\(.*\)|\[\]|\{\}|CS_list\(.*\)|CS_dict\(.*\)|CS_array\(.*\))$")

    def _split_mutable_defaults(self, lines: list[str]) -> list[str]:
        """Moves collection field initialisers into `__init__`.

        C# field initialisers run per instance; a Python class attribute is created once and shared.
        `readonly HashSet<string> _flags = new HashSet<string>();` therefore made every instance of a
        type share one set - a fresh ProgressionState in a second test already looked like it knew the
        ledger, because the first test's discovery was still in the class attribute.
        """
        moves: list[str] = []
        kept: list[str] = []
        static_names = getattr(self, "_static_fields", set()) or set()
        for line in lines:
            match = re.match(r"^(\s{4})([A-Za-z_]\w*) = (.+)$", line)
            # A `static readonly Dictionary<...> s_handlers = new ...` belongs to the *type*, not to each
            # instance: moving it into `__init__` left the class attribute `None`, so every static call
            # hit `'NoneType' object has no attribute 'get'`.
            if match and match.group(2) in static_names:
                kept.append(line)
                continue
            if match and self.MUTABLE_DEFAULT.match(match.group(3).strip()):
                moves.append(f"{match.group(1)}self.{match.group(2)} = {match.group(3).strip()}")
                kept.append(f"{match.group(1)}{match.group(2)} = None")
                continue
            kept.append(line)
        if not moves:
            return lines
        for index, line in enumerate(kept):
            # `lines` holds one *block* per element, and a constructor is emitted as a single
            # multi-line string - so the copies have to go inside that string, not after it.
            if "def __init__(" not in line:
                continue
            head, sep, tail = line.partition("\n")
            if not sep:
                kept.insert(index + 1, "\n".join("    " + move for move in moves))
                return kept
            body = "\n".join("    " + move for move in moves)
            kept[index] = head + "\n" + body + "\n" + tail
            return kept
        # No constructor: synthesise one so each instance gets its own collections.
        insert_at = 1
        while insert_at < len(kept) and kept[insert_at].startswith("    _CS_"):
            insert_at += 1
        # Inside the synthesised constructor the copies need one extra level of indentation.
        body = ["    " + move for move in moves]
        kept[insert_at:insert_at] = ["    def __init__(self):"] + body + [""]
        return kept

    @staticmethod
    def _split_arrow_member(text: str):
        """`Type Name => expr;` -> (name, expr), where `Type` may itself contain `>>` or commas."""
        if not text.endswith(";") or "=>" not in text:
            return None
        depth = 0
        i = 0
        while i < len(text) - 1:
            ch = text[i]
            if ch in "<([{":
                depth += 1
            elif ch in ">)]}":
                depth -= 1
            elif ch == "=" and text[i + 1] == ">" and depth == 0:
                head = text[:i].strip()
                bits = head.split()
                if len(bits) < 2:
                    return None
                return bits[-1], text[i + 2:].rstrip().rstrip(";")
            i += 1
        return None

    def _emit_member(self, chunk: str, type_name: str, info: TranslatedType, lines: list[str]) -> None:
        self._class_name = type_name
        self._in_class_body = True
        text = " ".join(mask_char_literals(chunk).split())
        if not text or text == ";":
            return
        # Skip nested types and directives; they are handled by the parent walker.
        # The declaration may carry `static`, `sealed`, `abstract`, `partial`, `unsafe` before the
        # keyword — `public static class Channel` was slipping past this guard and being emitted as
        # a property stub (`_Channel = None` + `def Channel(self)`).
        if re.search(r"\b(?:class|struct|interface|enum|record|delegate)\s+[A-Za-z_]\w*", text):
            return

        modifiers = ("public", "private", "protected", "internal", "static", "readonly", "const",
                     "virtual", "override", "sealed", "abstract", "async", "partial", "unsafe", "new")

        # `public event Action Changed;` / `event Action<P, int> FocusMoved;` — a nullable delegate field,
        # raised as `Changed?.Invoke()` / `Changed(this, args)`.
        event_match = re.match(
            rf"^(?:(?:{'|'.join(modifiers)})\s+)*event\s+[A-Za-z_][\w<>,.\[\]\? ]*?\s+([A-Za-z_]\w*)\s*;$",
            text)
        if event_match:
            event_name = event_match.group(1)
            lines.append(f"    {event_name} = None")
            self.current_fields.add(event_name)
            return

        # An interface (or abstract) declaration: `bool TryRead(out string payload);` — a signature
        # with no body. A field initialiser also ends in `;` but has `=` before its call.
        declaration = re.match(r"^[^=]*\([^()]*\)\s*;$", text)
        if declaration and "=>" not in text:
            return

        # Method or constructor: has a parameter list before the body.
        method_match = re.match(
            rf"^((?:(?:{'|'.join(modifiers)})\s+)*)([A-Za-z_][\w<>,\[\]\.\?]*)\s+([A-Za-z_]\w*)\s*\(([^)]*)\)\s*(\{{|=>)",
            text)
        # A field initialiser runs *in* the class body (`fpsCap = DefaultFpsCap` needs the class
        # scope, not `self.`), so the flag is only cleared for members that have a body of their own.
        # A stale `True` left behind by a property accessor or nested enum made the *field* and
        # *property* qualification skip later members, which is why `SettingsChanged?.Invoke()` stayed
        # a bare name; those paths restore the flag themselves.
        # `text` is the whitespace-collapsed chunk and may still carry a leading space; an unanchored
        # test would classify a field as "not a field" and clear the flag for its initialiser.
        stripped = text.lstrip()
        if not re.match(rf"^(?:(?:{'|'.join(modifiers)})\s+)*[A-Za-z_][\w<>,\[\]\.\?\s]*?\s+"
                        r"[A-Za-z_]\w*\s*(?:=)(?!>)", stripped):
            self._in_class_body = False
        if method_match and method_match.group(3) == type_name:
            method_match = None  # constructors have no return type; handled below
        modifiers_text = method_match.group(1) if method_match else ""
        is_static = "static" in modifiers_text.split()
        if method_match:
            return_type, method_name, params, opener = (method_match.group(2), method_match.group(3),
                                                        method_match.group(4), method_match.group(5))
            self_arg = "" if is_static else "self"
            # An `out` parameter is the method's second return value: bind it for the body emitter.
            out_params = [m.group(1) for m in re.finditer(
                r"\bout\s+(?:var|[A-Za-z_][\w<>\[\].]*)\s+([A-Za-z_]\w*)", params)]
            self._current_out = out_params or None
            self._out_callers = set() if out_params else self._out_callers
            self._forwarded_out_names = None
            # A parameter shadows a same-named property: inside `SetValue(..., float value)` an
            # assignment to `value` is the local, and `Id = id;` in a constructor is the parameter.
            self._shadowed_props = self._shadow_names(params)
            self._current_params = self._shadow_names(params) | self._param_names(params)
            # `typeof(T)` inside a generic helper is the runtime type of the first argument; the
            # expression layer needs to know which name that is.
            first_params = [piece.strip() for piece in split_top_level(params, ",") if piece.strip()]
            self._current_first_param = None
            for piece in first_params:
                bits = piece.split()
                if len(bits) >= 2:
                    self._current_first_param = bits[-1].replace("@", "")
                    break
            if method_name == type_name:
                inner_ctor = self._brace_body(text[method_match.end() - 1:]) if opener == "{" else None

            # A static method cannot touch `self`: keep its field reads bare (module/class scope).
            saved_fields = self.current_fields
            self.current_fields = set() if is_static else saved_fields
            self._in_static_body = is_static
            if opener == "=>":
                expr = text[method_match.end():].rstrip(";").strip()
                if is_static:
                    lines.append("    @staticmethod")
                lines.append(f"    def {method_name}({self._sig(self_arg, params)}):")
                if return_type == "void":
                    # `void X() => expr;` is a statement body, and an assignment expression is not
                    # valid Python, so it has to go through the statement layer.
                    statement = self._simple_statement(expr, 8)
                    lines.extend(statement if statement else [" " * 8 + "pass"])
                else:
                    lines.append(f"        return {self._expr(expr)}")
                self.current_fields = saved_fields
                self._current_out = None
                self._in_static_body = False
                return
            body_text = text[method_match.end() - 1:]
            inner = self._brace_body(body_text)
            if is_static:
                lines.append("    @staticmethod")
            # The tuple shape is produced by the `return` handler in _simple_statement, which knows the
            # out parameters; wrapping again here would nest it.
            block = self._translate_block(
                f"def {method_name}({self._sig(self_arg, params)}):", inner, indent=4)
            lines.append(block)
            self.current_fields = saved_fields
            self._in_static_body = False
            self._current_out = None
            self._out_callers = None
            self._forwarded_out_names = None
            return

        # Constructor with a base-type chain: `public Foo(string m) : base(m) { }`.
        chained_ctor = re.match(
            rf"^(?:(?:{'|'.join(modifiers)})\s+)*{re.escape(type_name)}\s*\(([^)]*)\)\s*:\s*base\s*\(([^)]*)\)\s*\{{",
            text)
        if chained_ctor:
            body = self._brace_body(text[text.find("{", chained_ctor.end() - 1):])
            # group(1) is the parameter list, group(2) the base-constructor arguments.
            args = self._sig("self", chained_ctor.group(1))
            lines.append(f"    def __init__({args}):")
            call = self._expr(chained_ctor.group(2))
            lines.append(f"        super().__init__({call})")
            inner = self._statements(body, 8, set())
            lines.extend(inner if inner else [])
            return

        # Constructor: name == type name, no return type.
        # An expression-bodied constructor (`public Foo(bool x) => P = x;`) has `=>` where the brace
        # is; with only the brace form handled, the member fell through to the property branch and the
        # emitted `def isPaused)(self):` broke the whole module.
        ctor_match = re.match(rf"^(?:(?:{'|'.join(modifiers)})\s+)*{re.escape(type_name)}\s*\(([^)]*)\)\s*(?:\{{|=>)", text)
        if ctor_match:
            body_text = text[ctor_match.end() - 1:]
            inner = self._brace_body(body_text)
            lines.append(self._translate_block(
                f"def __init__({self._sig('self', ctor_match.group(1))}):", inner, indent=4))
            return

        # Property with body { get; set; }. The type may be generic with commas (`Func<A, float>`).
        prop_match = re.match(
            rf"^(?:(?:{'|'.join(modifiers)})\s+)*([A-Za-z_][\w<>,\[\]\.\?\s]*?)\s+([A-Za-z_]\w*)\s*\{{([^{{}}]*)\}}\s*$",
            text)
        if prop_match:
            type_hint, prop_name, accessors = prop_match.group(1), prop_match.group(2), prop_match.group(3)
            backing = f"_{prop_name}"
            default = self._default_for(type_hint)
            lines.append(f"    {backing} = {default}")
            lines.append("    @property")
            lines.append(f"    def {prop_name}(self):")
            lines.append(f"        return self.{backing}")
            if "set" in accessors:
                lines.append(f"    @{prop_name}.setter")
                lines.append(f"    def {prop_name}(self, value):")
                lines.append(f"        self.{backing} = value")
            info.properties[prop_name] = f"self.{backing}"
            return

        # Expression-bodied void method: `public void Name(args) => expr;`
        void_arrow = re.match(
            rf"^(?:(?:{'|'.join(modifiers)})\s+)*void\s+([A-Za-z_]\w*)\s*\(([^)]*)\)\s*=>\s*(.+);$",
            text, re.DOTALL)
        if void_arrow:
            name, params, expr = void_arrow.group(1), void_arrow.group(2), void_arrow.group(3)
            signature = f"def {name}({self._sig('self', params)}):"
            body = self._simple_statement(expr.strip(), 8)
            lines.append("    " + signature)
            lines.extend(body if body else [" " * 8 + "pass"])
            return

        # Indexer: `public JsonValue this[int index] => expr;` (and the accessor-bodied form).
        indexer = re.match(
            rf"^(?:(?:{'|'.join(modifiers)})\s+)*([A-Za-z_][\w<>,\[\]\.\?]*)\s+this\[([^\]]*)\]\s*"
            r"(?:=>\s*(.+);|\{(.*)\})\s*$", text, re.DOTALL)
        if indexer:
            type_hint, params, arrow_expr, accessors = indexer.groups()
            # `this[string key] => TryGet(key, out var value) ? value : Null()` — `value` here is the
            # out-parameter, so the setter's conventional name must not be treated as in scope.
            accessor_names = set()
            index_type_match = re.match(r"\s*([A-Za-z_]\w*)\s+", params)
            index_type = index_type_match.group(1) if index_type_match else "object"
            index_key = "int" if index_type in ("int", "long", "short", "byte") else "string" if index_type == "string" else index_type
            inner_name = f"__getitem_{index_key}"
            self._indexer_types[index_key] = inner_name
            lines.append(f"    def {inner_name}(self, {self._sig('', params)}):")
            if arrow_expr is not None:
                saved = getattr(self, "_in_class_body", False)
                self._in_class_body = False
                try:
                    lines.append(f"        return {self._expr(arrow_expr)}")
                finally:
                    self._in_class_body = saved
            else:
                getter = re.search(r"get\s*\{", accessors)
                open_idx = getter.end() - 1
                close_idx = find_matching(accessors, open_idx)
                self._locals = set()
                inner = self._statements(accessors[open_idx + 1:close_idx], 8, set())
                lines.extend(inner if inner else [" " * 8 + "pass"])
            return

        # Accessor-bodied property: `Type Name { get { ... } set { ... } }`.
        accessor_prop = re.match(
            rf"^(?:(?:{'|'.join(modifiers)})\s+)*([A-Za-z_][\w<>,\[\]\.\?\s]*?)\s+([A-Za-z_]\w*)\s*\{{(.*)\}}\s*$",
            text, re.DOTALL)
        if accessor_prop and ("get" in accessor_prop.group(3) or "set" in accessor_prop.group(3)):
            type_hint, prop_name, accessors = (accessor_prop.group(1), accessor_prop.group(2),
                                               accessor_prop.group(3))
            getter = re.search(r"get\s*\{", accessors)
            setter = re.search(r"set\s*\{", accessors)
            if getter:
                open_idx = getter.end() - 1
                close_idx = find_matching(accessors, open_idx)
                lines.append("    @property")
                lines.append(f"    def {prop_name}(self):")
                inner = self._statements(accessors[open_idx + 1:close_idx], 8, set())
                lines.extend(inner if inner else [" " * 8 + "pass"])
            if setter:
                open_idx = setter.end() - 1
                close_idx = find_matching(accessors, open_idx)
                if getter:
                    lines.append(f"    @{prop_name}.setter")
                    lines.append(f"    def {prop_name}(self, value):")
                else:
                    lines.append(f"    def Set{prop_name}(self, value):")
                self._locals = {"value"}
                inner = self._statements(accessors[open_idx + 1:close_idx], 8, {"value"})
                lines.extend(inner if inner else [" " * 8 + "pass"])
            info.properties[prop_name] = f"self.{prop_name}"
            return

        # Expression-bodied property: `Type Name => expr;`
        expr_prop = re.match(
            rf"^(?:(?:{'|'.join(modifiers)})\s+)*([A-Za-z_][\w<>,\[\]\.\?]*)\s+([A-Za-z_]\w*)\s*=>\s*(.+);$",
            text)
        if expr_prop:
            prop_name, expr = expr_prop.group(2), expr_prop.group(3)
            lines.append("    @property")
            lines.append(f"    def {prop_name}(self):")
            saved_class_body = getattr(self, "_in_class_body", False)
            self._in_class_body = False
            try:
                lines.append(f"        return {self._expr(expr)}")
            finally:
                self._in_class_body = saved_class_body
            return

        # Arrow member whose type contains commas or `>>` (IReadOnlyList<KeyValuePair<K, V>>).
        arrow = self._split_arrow_member(text)
        if arrow and "(" not in arrow[0]:
            prop_name, expr = arrow
            lines.append("    @property")
            lines.append(f"    def {prop_name}(self):")
            saved_class_body = getattr(self, "_in_class_body", False)
            self._in_class_body = False
            try:
                lines.append(f"        return {self._expr(expr)}")
            finally:
                self._in_class_body = saved_class_body
            return

        # Field(s): `Type a = 1, b = 2;` or `Type a;`
        field_match = re.match(
            rf"^(?:(?:{'|'.join(modifiers)})\s+)*([A-Za-z_][\w<>,\[\]\.\?]*(?:\s+[A-Za-z_][\w<>,\[\]\.\?]*)*)\s+"
            r"([A-Za-z_]\w*)\s*(?:=(?!>)\s*(.+?))?;\s*$",
            text, re.DOTALL)
        if field_match:
            type_hint, field_name, initialiser = field_match.group(1), field_match.group(2), field_match.group(3)
            if type_hint in ("return", "new"):
                return
            # A field initialiser runs in *class* scope, where a sibling field is reachable by its bare
            # name but `self` does not exist yet. Translating it in body scope qualified the reference
            # (`version = CurrentVersion` -> `self.version = self.CurrentVersion`) and the class body
            # then raised NameError on its own constant.
            saved_class_body = getattr(self, "_in_class_body", False)
            self._in_class_body = True
            try:
                if initialiser and initialiser.strip() in getattr(self, "_constants", ()):
                    # `public int version = CurrentVersion;` is a class-scope read of a constant; done
                    # through the body path it became `self.version = self.CurrentVersion` (a NameError
                    # at class-execution time) because instance methods qualify the constant.
                    value = initialiser.strip()
                else:
                    value = self._expr(initialiser) if initialiser else self._default_for(type_hint)
            finally:
                self._in_class_body = saved_class_body
            # A field initialiser may call a static method of its own type (`s_enabled =
            # CreateDefaults()`, or the qualified `GameLog.CreateDefaults()`), which does not exist yet
            # while the class body is still executing. Defer those until after the class statement.
            referenced = re.findall(r"\b([A-Za-z_]\w*)\s*\(", value)
            if any(call in getattr(self, "_method_names", set()) for call in referenced):
                lines.append(f"    {field_name} = {self._default_for(type_hint)}")
                self._deferred_fields.append((field_name, value))
                return
            lines.append(f"    {field_name} = {value}")
            self.current_fields.add(field_name)
            return

        raise TranslateError(f"unrecognised member: {text[:60]}")

    @staticmethod
    def _brace_body(text: str) -> str:
        start = text.find("{")
        if start < 0:
            raise TranslateError("missing body")
        # Braces inside a string literal are data, not structure: a test that parses `"{ not json"`
        # would otherwise make this scan run off the end of the member and report "unbalanced body",
        # silently dropping the whole method.
        depth = 0
        in_str = False
        i = start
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
            elif ch == "\'":
                i += 4 if text[i + 1:i + 2] == "\\" else 3
                continue
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start + 1:i]
            i += 1
        raise TranslateError("unbalanced body")

    def _default_for(self, type_name: str) -> str:
        base = type_name.rstrip("?").strip()
        # `ClueDefinition[] clues = new ClueDefinition[0]` is a list field, not an instance.
        if base.endswith("[]"):
            return "[]"
        py = CS_PRIMITIVES.get(base)
        if py == "int":
            return "0"
        if py == "float":
            return "0.0"
        if py == "bool":
            return "False"
        if py == "str":
            return '""'
        if base in self.runtime_names:
            return f"{base}()"
        return "None"

    # ── methods ───────────────────────────────────────────────────────────────────────────

    def _translate_method(self, return_type, method_name, params, body, body_start, opener) -> str:
        out_names = [m.group(1) for m in re.finditer(
            r"\bout\s+(?:var|[A-Za-z_][\w<>\[\].]*)\s+([A-Za-z_]\w*)", params)]
        self._current_out = out_names[0] if out_names else None
        self._out_callers = set() if out_names else None
        py_params = self._translate_params(params)
        if opener == "=>":
            end = body.find(";", body_start)
            expr = body[body_start:end].strip()
            return (f"    def {method_name}(self{py_params}):\n"
                    f"        return {self._expr(expr)}")

        open_idx = body.find("{", body_start)
        if open_idx < 0:
            raise TranslateError("missing method body")
        close_idx = find_matching(body, open_idx)
        statements = body[open_idx + 1:close_idx]
        return self._translate_block(f"def {method_name}(self{py_params}):", statements, indent=2)

    def _translate_constructor(self, name, body, params_start) -> str:
        end = body.find(")", params_start)
        params = body[params_start:end]
        py_params = self._translate_params(params)
        open_idx = body.find("{", end)
        if open_idx < 0:
            raise TranslateError("missing constructor body")
        close_idx = find_matching(body, open_idx)
        statements = body[open_idx + 1:close_idx]

        # The parameters are locals inside the constructor: `Read = read;` assigns the parameter to a
        # same-named *field*, and a name map would otherwise rewrite it into a property read.
        parameter_names = set()
        for raw in split_top_level(params, ","):
            part = re.sub(r"\b(this|params|ref|out|in)\b", "", raw).strip()
            if not part:
                continue
            name_part = part.split("=")[0].strip()
            bits = name_part.split()
            if bits:
                parameter_names.add(bits[-1].replace("@", ""))
        # The parameters are locals inside the constructor, so `Id = id` must not be rewritten into a
        # read of the `Id` property. Property assignment in constructors is out of the modelled subset.
        saved_fields = self.current_fields
        saved_shadow = getattr(self, "_shadowed_props", set())
        self._shadowed_props = parameter_names & set(getattr(self, "_class_props", {}))
        self.current_fields = self.current_fields - parameter_names
        try:
            return self._translate_block(f"def __init__(self{py_params}):", statements, indent=2)
        finally:
            self.current_fields = saved_fields
            self._shadowed_props = saved_shadow

    def _field_defaults(self, pairs, existing_lines) -> list[str]:
        if not pairs:
            return []
        out = []
        for name, value in pairs:
            out.append(f"    {name} = {self._expr(value)}")
        # Keep field declarations above methods: insert right after the class line.
        if existing_lines:
            return out
        return out

    @staticmethod
    def _split_statements(statements: str) -> list[str]:
        """Splits a method body into statements at depth 0 (brace-aware, string-aware)."""
        out, current = [], []
        depth = 0
        in_str = False
        i = 0
        while i < len(statements):
            ch = statements[i]
            if in_str:
                current.append(ch)
                if ch == "\\" and i + 1 < len(statements):
                    current.append(statements[i + 1])
                    i += 2
                    continue
                if ch == '"':
                    in_str = False
                i += 1
                continue
            if ch == '"':
                in_str = True
                current.append(ch)
                i += 1
                continue
            if ch == "{":
                depth += 1
                current.append(ch)
                i += 1
                continue
            if ch == "}":
                depth -= 1
                current.append(ch)
                i += 1
                if depth == 0:
                    out.append("".join(current).strip())
                    current = []
                continue
            if ch == ";" and depth == 0:
                current.append(ch)
                out.append("".join(current).strip())
                current = []
                i += 1
                continue
            current.append(ch)
            i += 1
        if "".join(current).strip():
            out.append("".join(current).strip())
        return [piece for piece in out if piece]

    def _is_pure_intrinsic(self, name: str) -> bool:
        """Mathf/Vector3-style calls exist in every method, static or not."""
        return name in ("Vector2", "Vector3", "Vector4", "Quaternion", "Color", "Mathf", "Time",
                        "Debug", "Random", "Guid", "String")

    def _is_runtime_type(self, name: str) -> bool:
        """True for Unity/BCL types that must keep their plain constructor call."""
        if name in self.runtime_names:
            return True
        if name in ("Vector2", "Vector3", "Vector4", "Quaternion", "Color", "Mathf", "Time",
                    "Debug", "Random", "List", "Dictionary", "HashSet", "StringBuilder",
                    "Guid", "DateTime", "TimeSpan", "Array", "String", "Exception", "Math"):
            return True
        if len(name) > 1 and name[0].isupper() and name[1].isupper():
            return True   # CS_new_object, CS_*
        if name.startswith("__"):
            return True
        return False

    def _sig(self, self_arg: str, params: str) -> str:
        translated = self._translate_params(params).lstrip(", ")
        parts = [part for part in (self_arg, translated) if part]
        return ", ".join(parts)

    @staticmethod
    def extension_receiver(params: str) -> str | None:
        match = re.match(r"\s*this\s+[\w\.<>\[\]]+\s+([A-Za-z_]\w*)", params)
        return match.group(1) if match else None

    def _translate_params(self, params: str) -> str:
        if not params.strip():
            return ""
        result = []
        variadic: list[str] = []
        for raw in split_top_level(params, ","):
            part = raw.strip()
            if not part or part in ("params", "this", "ref", "out", "in"):
                continue
            is_variadic = re.match(r"^params\s+", part) is not None
            part = re.sub(r"\b(this|params|ref|out|in)\b\s*", "", part)
            if is_variadic:
                # `string[] requires` -> the *name* is the last token, not the type.
                variadic.append(part.split()[-1] if part.split() else "object")
            tokens = part.split("=")
            left = tokens[0].strip()
            default = tokens[1].strip() if len(tokens) > 1 else None
            bits = left.split()
            if len(bits) < 2:
                continue
            pname = bits[-1].replace("@", "")
            py_default = "=None"
            if default is not None:
                py_default = "=" + self._expr(default)
            result.append((", " if result else "") + f"{pname}{py_default}")
        # `params string[] requires` is an array at the call site: a C# caller may pass a bare
        # `"clue.a", "clue.b"` list, so the Python signature needs `*`.
        for index, item in enumerate(result):
            if re.match(r"^([A-Za-z_]\w*)=None$", item.removeprefix(", ")):
                name = item.removeprefix(", ").split("=")[0]
                if any(name in part for part in variadic):
                    result[index] = (", " if index else "") + f"*{name}"
        return "".join(result)

    # ── statements ────────────────────────────────────────────────────────────────────────

    def _translate_block(self, signature: str, statements: str, indent: int) -> str:
        self._in_class_body = False
        if signature.startswith("def __init__"):
            self._locals = set()
        pad = " " * indent
        lines = [pad + signature]
        body_lines = self._statements(statements, indent + 4)
        if not body_lines:
            lines.append(" " * (indent + 4) + "pass")
        else:
            lines.extend(body_lines)
        return "\n".join(lines)

    def _statements(self, text: str, indent: int, locals_seen: set[str] | None = None) -> list[str]:
        # Statements always run inside a member body: nothing here is class scope, so bare field and
        # property names must be qualified (`Rows` -> `self.Rows`).
        self._in_class_body = False
        pad = " " * indent
        if locals_seen is None:
            locals_seen = set()
            # Local declarations carry their .NET collection type: `HashSet<T>` is a Python set (and its
            # `Add` returns whether the item was new), `List<T>` is a list.
            self._local_types = {}
        self._locals = locals_seen
        out: list[str] = []
        i = 0
        text = text.strip("\n")
        while i < len(text):
            # skip whitespace
            while i < len(text) and text[i] in " \t\n\r":
                i += 1
            if i >= len(text):
                break
            # comment lines already stripped

            # Block constructs
            block = self._try_block(text, i, indent)
            if block is not None:
                consumed, produced = block
                out.extend(produced)
                i = consumed
                continue

            # Simple statement up to top-level ';'
            end = i
            depth = 0
            in_str = False
            while end < len(text):
                ch = text[end]
                if in_str:
                    if ch == "\\":
                        end += 2
                        continue
                    if ch == '"':
                        in_str = False
                elif ch == "'" and _is_char_literal_start(text, end):
                    # `'('`, `'['`, `'{'` are values: skipping them keeps the depth balanced.
                    end += 4 if text[end + 1] == "\\" else 3
                    continue
                elif ch == '"':
                    in_str = True
                elif ch in "({[":
                    depth += 1
                elif ch in ")}]":
                    depth -= 1
                elif ch == ";" and depth == 0:
                    break
                end += 1
            raw = text[i:end].strip()
            i = end + 1
            if not raw:
                continue
            out.extend(self._simple_statement(raw, indent))
        return out

    def _try_block(self, text: str, i: int, indent: int):
        if text.startswith("try", i) and (i + 3 >= len(text) or not (text[i + 3].isalnum() or text[i + 3] == "_")):
            return self._translate_try(text, i, indent)
        for keyword in ("if", "for", "while", "foreach", "switch", "lock"):
            if text.startswith(keyword + " ", i) or text.startswith(keyword + "(", i):
                return self._translate_control(text, i, keyword, indent)
        return None

    def _translate_switch(self, text: str, i: int, close: int, indent: int):
        """`switch (x) { case A: ...; break; default: ... }` -> an if/elif chain.

        Cases in this codebase never fall through, so each `break` ends its branch. A `case` with a
        `return` is emitted as-is; the trailing `return` at the end of the switch is kept.
        """
        pad = " " * indent
        subject = self._expr(text[text.find("(", i) + 1:close])
        brace = text.find("{", close)
        if brace < 0:
            raise TranslateError("switch without body")
        end = find_matching(text, brace)
        body = text[brace + 1:end]

        produced: list[str] = []
        branches: list[tuple[str | None, str]] = []
        pos = 0
        while pos < len(body):
            match = re.compile(r"\b(case|default)\b").search(body, pos)
            if not match:
                break
            label_start = match.end()
            colon = body.find(":", label_start)
            if colon < 0:
                break
            label = None if match.group(1) == "default" else body[label_start:colon].strip()
            # Find where this branch ends: the next `case`/`default`, or the end of the body.
            nxt = re.compile(r"\b(case|default)\b").search(body, colon + 1)
            segment = body[colon + 1:nxt.start() if nxt else len(body)]
            segment = re.sub(r"\bbreak\s*;", "", segment).strip()
            # A `case` body may be a bare block: `case X: { ... }`.
            if segment.startswith("{") and find_matching(segment, 0) == len(segment) - 1:
                segment = segment[1:-1]
            branches.append((label, segment))
            pos = nxt.start() if nxt else len(body)

        first = True
        for label, segment in branches:
            if label is None:
                produced.append(pad + "else:")
            else:
                keyword_word = "if" if first else "elif"
                produced.append(pad + f"{keyword_word} {subject} == {self._expr(label)}:")
            first = False
            inner = self._statements(segment, indent + 4, self._locals)
            produced.extend(inner if inner else [pad + "    pass"])
        return end + 1, produced

    def _translate_try(self, text: str, i: int, indent: int):
        """`try { } catch (Exception e) { } finally { }` -> Python's identical shape.

        C# catches by type; Python catches by class. The modelled subset only ever catches
        `Exception`, so the handler drops its binding when the body does not use it.
        """
        pad = " " * indent
        brace = text.find("{", i)
        if brace < 0:
            raise TranslateError("try without body")
        close = find_matching(text, brace)
        produced = [pad + "try:"]
        inner = self._statements(text[brace + 1:close], indent + 4, self._locals)
        produced.extend(inner if inner else [pad + "    pass"])
        pos = close + 1
        while True:
            rest = text[pos:].lstrip()
            offset = pos + (len(text[pos:]) - len(rest))
            if rest.startswith("catch"):
                paren = text.find("(", offset)
                head = text.find("{", offset)
                if 0 <= paren < head:
                    close_paren = find_matching(text, paren, "(", ")")
                    signature = text[paren + 1:close_paren].strip()
                else:
                    signature = ""
                brace2 = text.find("{", offset)
                close2 = find_matching(text, brace2)
                body = text[brace2 + 1:close2]
                binding = ""
                parts = signature.split()
                if len(parts) >= 2:
                    binding = " as " + self._expr(parts[1])
                produced.append(pad + f"except Exception{binding}:")
                inner2 = self._statements(body, indent + 4, self._locals)
                produced.extend(inner2 if inner2 else [pad + "    pass"])
                pos = close2 + 1
                continue
            if rest.startswith("finally"):
                brace3 = text.find("{", offset)
                close3 = find_matching(text, brace3)
                produced.append(pad + "finally:")
                inner3 = self._statements(text[brace3 + 1:close3], indent + 4, self._locals)
                produced.extend(inner3 if inner3 else [pad + "    pass"])
                pos = close3 + 1
            break
        return pos, produced

    def _translate_control(self, text: str, i: int, keyword: str, indent: int = 8):
        pad = " " * indent
        # Collect header up to closing paren.
        paren = text.find("(", i)
        if paren < 0:
            raise TranslateError(f"{keyword} without condition")
        close = find_matching(text, paren, "(", ")")
        header = text[paren + 1:close]

        if keyword == "if":
            body, i2 = self._take_body(text, close + 1)
            cond = self._expr(header)
            produced = []
            produced.append(" " * indent + f"if {cond}:")
            inner = self._statements(body, indent + 4, self._locals)
            produced.extend(inner if inner else [" " * (indent + 4) + "pass"])
            # else branch
            j = i2
            while j < len(text) and text[j] in " \t\n\r":
                j += 1
            if text.startswith("else", j):
                k = j + 4
                while k < len(text) and text[k] in " \t\n\r":
                    k += 1
                if text.startswith("if", k):
                    # else-if → recurse and attach
                    consumed, nested = self._translate_control(text, k, "if", indent)
                    nested[0] = " " * indent + "el" + nested[0].lstrip()
                    produced.extend(nested)
                    return consumed, produced
                body2, i3 = self._take_body(text, k)
                produced.append(" " * indent + "else:")
                inner2 = self._statements(body2, indent + 4, self._locals)
                produced.extend(inner2 if inner2 else [" " * (indent + 4) + "pass"])
                return i3, produced
            return i2, produced

        if keyword == "for":
            parts = split_top_level(header, ";")
            if len(parts) != 3:
                raise TranslateError("for loop shape")
            init, cond, step = (p.strip() for p in parts)
            body, i2 = self._take_body_for(text, close + 1)
            m_init = re.match(r"(?:var|int|float|bool|string)\s+(\w+)\s*=\s*(.+)", init)
            if not m_init:
                m_init = re.match(r"(\w+)\s*=\s*(.+)", init)
            if not m_init:
                raise TranslateError("for init")
            var, start = m_init.group(1), self._expr(m_init.group(2))
            produced = [" " * indent + f"{var} = {start}"]
            step_match = re.match(r"(\w+)(\+\+|--|\s*\+=\s*(.+))", step)
            if step_match:
                name = step_match.group(1)
                if step_match.group(2) == "++":
                    step_expr = f"{name} += 1"
                elif step_match.group(2) == "--":
                    step_expr = f"{name} -= 1"
                else:
                    step_expr = f"{name} += {self._expr(step_match.group(3))}"
            else:
                raise TranslateError("for step")
            step_line = " " * (indent + 4) + step_expr
            produced.append(" " * indent + f"while {self._expr(cond)}:")
            inner = self._statements(body, indent + 4, self._locals)
            if any(line.strip() == "continue" for line in inner):
                # A `continue` in the C# body still runs the `for` step; emitting the step after the body
                # would skip it and spin forever.
                inner = self._hoist_step_before_continues(inner, step_expr, indent + 4)
                produced.extend(inner if inner else [" " * (indent + 4) + "pass"])
                # Every `continue` now carries the step, but a body that falls off the end still has
                # to advance the counter — without this the loop spins forever.
                produced.append(step_line)
            else:
                produced.extend(inner if inner else [" " * (indent + 4) + "pass"])
                produced.append(step_line)
            return i2, produced

        if keyword == "while":
            body, i2 = self._take_body(text, close + 1)
            produced = [" " * indent + f"while {self._expr(header)}:"]
            inner = self._statements(body, indent + 4, self._locals)
            produced.extend(inner if inner else [" " * (indent + 4) + "pass"])
            return i2, produced

        if keyword == "foreach":
            m = re.match(r"(?:var|[\w<>,\[\]\.]+)\s+(\w+)\s+in\s+(.+)", header.strip())
            if not m:
                raise TranslateError("foreach shape")
            var, collection = m.group(1), self._expr(m.group(2))
            body, i2 = self._take_body(text, close + 1)
            produced = [" " * indent + f"for {var} in ({collection}):"]
            inner = self._statements(body, indent + 4, self._locals)
            produced.extend(inner if inner else [" " * (indent + 4) + "pass"])
            return i2, produced

        if keyword == "switch":
            return self._translate_switch(text, i, close, indent)

        raise TranslateError(f"{keyword} not supported")

    @staticmethod
    def _hoist_step_before_continues(lines: list[str], step_expr: str, indent: int) -> list[str]:
        """`continue` must still run the loop step, so the step goes in front of every `continue`.

        The step is inserted at the *continue's own* indentation: a nested `if (...) continue;` may sit
        several levels inside the loop body, and a step emitted at loop depth would break the block.
        """
        out = []
        for line in lines:
            if line.strip() == "continue":
                own_indent = len(line) - len(line.lstrip())
                out.append(" " * own_indent + step_expr)
            out.append(line)
        return out

    def _take_body_for(self, text: str, pos: int):
        """Body of a `for`, whose unbraced form may itself be a nested unbraced statement.

        C# `for (...) if (c) x();` is legal and appears in real code. Taking "up to the next `;`"
        would give `if (c) x()` to the statement layer as a plain expression, so an `if`/`for`/
        `while`/`foreach` head is followed through to *its* body instead.
        """
        while pos < len(text) and text[pos] in " \t\n\r":
            pos += 1
        if pos < len(text) and text[pos] == "{":
            close = find_matching(text, pos)
            return text[pos + 1:close], close + 1

        for keyword in ("if", "for", "while", "foreach"):
            if text.startswith(keyword + " ", pos) or text.startswith(keyword + "(", pos):
                paren = text.find("(", pos)
                if paren < 0:
                    break
                close = find_matching(text, paren, "(", ")")
                inner_body, end = self._take_body_for(text, close + 1)
                return text[pos:end], end
        end = text.find(";", pos)
        if end < 0:
            raise TranslateError("body without terminator")
        return text[pos:end], end + 1

    def _take_body(self, text: str, pos: int):
        while pos < len(text) and text[pos] in " \t\n\r":
            pos += 1
        if pos < len(text) and text[pos] == "{":
            close = find_matching(text, pos)
            return text[pos + 1:close], close + 1
        # single statement body
        # A braceless body ends at the first `;` *outside* a string: the message
        # `"bytes; expected < 512 KB."` contains one, and a naive find() truncated the statement in
        # the middle of the literal.
        end = self._statement_end(text, pos)
        if end < 0:
            raise TranslateError("body without terminator")
        return text[pos:end], end + 1

    @staticmethod
    def _statement_end(text: str, pos: int) -> int:
        """Index of the `;` that ends the statement at `pos`, ignoring strings and nesting."""
        depth = 0
        in_str = False
        i = pos
        while i < len(text):
            ch = text[i]
            if in_str:
                if ch == "\\":
                    i += 2
                    continue
                if ch == '"':
                    in_str = False
            elif ch == "'" and _is_char_literal_start(text, i):
                i += 4 if i + 1 < len(text) and text[i + 1] == "\\" else 3
                continue
            elif ch == '"':
                in_str = True
            elif ch in "({[":
                depth += 1
            elif ch in ")}]":
                depth -= 1
            elif ch == ";" and depth == 0:
                return i
            i += 1
        return -1

    def _simple_statement(self, raw: str, indent: int) -> list[str]:
        pad = " " * indent
        raw = raw.strip()
        if not raw:
            return []

        # throw
        if raw.startswith("throw "):
            return [pad + f"raise RuntimeError({self._expr(raw[6:].strip())})"]
        # break / continue
        if raw == "break":
            return [pad + "break"]
        if raw == "continue":
            return [pad + "continue"]
        # return
        if raw.startswith("return"):
            value = raw[6:].strip()
            out_names = list(getattr(self, "_current_out", None) or [])
            if not value:
                if not out_names:
                    return [pad + "return"]
                return [pad + "return (None" + "".join(f", {n}" for n in out_names) + ")"]
            if out_names:
                return [pad + f"return ({self._expr(value)}" + "".join(f", {n}" for n in out_names) + ")"]
            return [pad + f"return {self._expr(value)}"]

        # `out var x` declares a local at the call site; hoist it so the argument can be dropped.
        for out_name in re.findall(r"\bout\s+var\s+([A-Za-z_]\w*)", raw):
            getattr(self, "_locals", set()).add(out_name)

        # Any field already touched as self.X in this body stays instance-qualified.
        for touched in re.findall(r"\bself\.([A-Za-z_]\w*)", raw):
            getattr(self, "_locals", set()).discard(touched)
            if touched in self.current_fields:
                raw = re.sub(rf"(?<![\w.]){touched}\b", f"self.{touched}", raw)

        # Static field reads inside a static body were qualified with the class name; keep it consistent
        # when the same statement also assigns.
        if getattr(self, "_in_static_body", False) and getattr(self, "_class_name", None):
            own = self._class_name
            for field in getattr(self, "_static_fields", ()):
                raw = re.sub(rf"\b{own}\.{re.escape(field)}\b", f"{own}.{field}", raw)

        # An event subscription is a statement, not an expression: `Changed += Handler`. Caught here,
        # before the generic `+=` split below turns it into `x = x + handler`.
        subscription = self._event_subscription(raw)
        if subscription is not None:
            return [pad + subscription]

        static_assign = re.match(r"^([A-Za-z_]\w*)\s*(\+|-|\*|/|\^|&|\|)?=\s*(?!=)(.+)$", raw)
        if (static_assign and getattr(self, "_in_static_body", False)
                and static_assign.group(1) in getattr(self, "_static_fields", ())):
            own = self._class_name
            name = static_assign.group(1)
            op = static_assign.group(2) or ""
            value = self._expr(static_assign.group(3))
            return [pad + f"{own}.{name} {op}= {value}"]

        assign = re.match(r"^([A-Za-z_]\w*)\s*(\+|-|\*|/|\^|&|\|)?=\s*(?!=)(.+)$", raw)
        current_locals = getattr(self, "_locals", set())
        if (assign and assign.group(1) in getattr(self, "_class_props", {})
                and assign.group(1) not in self.current_fields
                and assign.group(1) not in current_locals and not assign.group(2)
                and assign.group(1) not in getattr(self, "_shadowed_props", ())):
            prop = assign.group(1)
            target = f"self.{prop}" if self._class_props[prop] else f"self._{prop}"
            return [pad + f"{target} = {self._expr(assign.group(3))}"]
        if (assign and assign.group(1) in self.current_fields
                and not (getattr(self, "_in_static_body", False)
                         and assign.group(1) in getattr(self, "_static_fields", ()))
                and assign.group(1) not in current_locals
                and "." not in raw.split("=")[0]):
            op = assign.group(2) or ""
            return [pad + f"self.{assign.group(1)} {op}= {self._expr(assign.group(3))}"]

        # Unqualified call to a sibling static method: prefix with the enclosing class name so the
        # runner can resolve it (and strip the prefix when the name is a module-level function).
        call = re.match(r"^([A-Z][A-Za-z0-9_]*)\s*\(", raw)
        # Only inside a *static* body is a bare call a class-qualified call. In an instance method the
        # member qualification below turns it into `self.M(...)`; prefixing the type here would make it
        # unqualified again and call the method without its receiver.
        if (call and getattr(self, "_in_static_body", False) and getattr(self, "_class_name", None)
                and not call.group(1).startswith("__")
                and not self._is_pure_intrinsic(call.group(1))
                and not self._is_runtime_type(call.group(1))):
            raw = f"{self._class_name}." + raw
        elif call and call.group(1).startswith("__"):
            pass

        # local declaration with assignment
        # `const ulong offset = ...` / `readonly int x = ...`: modifiers are not part of the type.
        raw = re.sub(r"^(?:const|readonly|static)\s+", "", raw).strip()
        declared = re.match(
            r"(?:var|int|long|float|double|bool|string|char|byte|short|uint|ulong|[A-Z][\w<>,\[\]\.\?]*)\s+"
            r"([A-Za-z_]\w*)\s*(=\s*(.+))?$", raw, re.DOTALL)
        if declared and "=>" not in raw:
            name = declared.group(1)
            getattr(self, "_locals", set()).add(name)
            declared_type = declared.group(0).split(name)[0].strip()
            if declared_type == "var":
                # `var ids = new HashSet<string>()`: the initialiser carries the real type.
                initializer = (declared.group(3) or "").strip()
                guess = re.search(r"\bnew\s+([A-Z][\w]*)", initializer)
                declared_type = (guess.group(1) if guess else
                                 getattr(self, "_local_types", {}).get(
                                     initializer, getattr(self, "_constant_types", {}).get(initializer, "var")))
            getattr(self, "_local_types", {}).setdefault(name, declared_type)
            if declared.group(3) is not None:
                return [pad + f"{name} = {self._expr(declared.group(3).strip())}"]
            # multi declarator `int a = 1, b = 2` handled by caller split; bare declaration is a no-op
            return [pad + f"{name} = None"]

        # C# unsigned arithmetic wraps at the declared width. Python integers do not, so preserve
        # the observable 32/64-bit behavior for local uint/ulong accumulators (the save checksum uses
        # unchecked FNV-1a multiplication).
        if assign and assign.group(1) in current_locals:
            unsigned_type = getattr(self, "_local_types", {}).get(assign.group(1))
            bits = 64 if unsigned_type == "ulong" else 32 if unsigned_type == "uint" else 0
            if bits:
                name, op, rhs = assign.group(1), assign.group(2) or "", self._expr(assign.group(3))
                if op:
                    left = f"{name} {op} ({rhs})"
                else:
                    left = f"({rhs})"
                return [pad + f"{name} = ({left}) & {(1 << bits) - 1}"]

        # compound assignment / increment
        if raw.endswith("++"):
            target = raw[:-2].strip()
            return [pad + f"{self._expr(target)} += 1"]
        if raw.endswith("--"):
            target = raw[:-2].strip()
            return [pad + f"{self._expr(target)} -= 1"]

        # out / ref argument handling is done inside _expr for method calls.
        return [pad + self._expr(raw)]

    # ── expressions ───────────────────────────────────────────────────────────────────────

    _SIMPLE_REPLACEMENTS = [
        (r"\bnull\b", "None"),
        (r"\btrue\b", "True"),
        (r"\bfalse\b", "False"),
        (r"\bthis\b", "self"),
        (r"!\s*(?!=)", "not "),
        # Culture handling has no analogue in the harness, and the invariant culture is Python's
        # default for number formatting, so the member access drops to `None` (an ignored argument).
        (r"\bSystem\.Globalization\.CultureInfo\.InvariantCulture\b", "None"),
        (r"\bCultureInfo\.InvariantCulture\b", "None"),
        (r"\bSystem\.Globalization\.NumberStyles\.[A-Za-z_]+\b", "None"),
        (r"\bNumberStyles\.[A-Za-z_]+\b", "None"),
    ]

    _EVENT_SUBSCRIBE = re.compile(r"^([A-Za-z_][\w\.]*)\s*\+=\s*(.+)$", re.DOTALL)
    _EVENT_UNSUBSCRIBE = re.compile(r"^([A-Za-z_][\w\.]*)\s*-=\s*(.+)$", re.DOTALL)

    def _event_subscription(self, expr: str) -> str | None:
        """`x.Changed += handler` -> `CS_event_add(x, 'Changed', handler)`.

        C# spells delegate subscription and numeric `+=` identically, so the target is resolved
        before choosing: an event on a known object adds a handler, a counter adds a number.
        """
        for pattern, helper in ((self._EVENT_SUBSCRIBE, "CS_event_add"),
                                (self._EVENT_UNSUBSCRIBE, "CS_event_remove")):
            match = pattern.match(expr)
            if not match:
                continue
            target, handler = match.group(1), match.group(2).strip()
            owner, _, name = target.rpartition(".")
            if not owner:
                continue  # a bare local counter, not a member subscription
            if name in self.current_fields or name in getattr(self, "_event_names", set()) \
                    or handler.startswith(("_", "(", "delegate")) or "=>" in handler:
                return f"{helper}({owner}, {name!r}, {self._expr(handler)})"
        return None

    def _expr(self, expr: str) -> str:
        expr = expr.strip()
        if not expr:
            return "None"

        subscription = self._event_subscription(expr)
        if subscription is not None:
            return subscription

        # `throw` is an expression in C# (guard clauses: `x ?? throw new ArgumentException(...)`).
        # Rewrite it before anything else so `??` is no longer followed by a ternary `?`.
        expr = self._throw_expressions(expr)


        switch_here = re.search(r"\bswitch\s*\{", expr)
        if switch_here and not expr.startswith("return "):
            expr = self._switch_expression(expr.strip().rstrip(";"))

        if expr.startswith("return "):
            inner = self._expr(expr[7:].strip().rstrip(";"))
            return f"return {inner}"


        # string interpolation: $"text {expr}"
        expr = self._string_interpolation(expr)

        # object initialisers / anonymous objects are out of scope
        if "new {" in expr or re.search(r"\bnew\s+\[\]", expr):
            raise TranslateError("object or array initialiser")

        # object initialiser: `new Type { a = 1, b = 2 }` → `CS_new_object(Type, dict(a=1, b=2))`
        expr = self._object_initialisers(expr)

        # `new bool[n]` is a fixed-size array: a list of defaults keeps indexing semantics.
        expr = re.sub(r"\bnew\s+(?:bool|int|long|float|double|string|char|byte)\s*\[([^\[\]]*)\]",
                      r"CS_array(\1)", expr)
        # `new ClueDefinition[0]` — an array of a project type is still an array, not a subscript.
        expr = re.sub(r"\bnew\s+([A-Za-z_][\w\.]*)\s*\[([^\[\]]*)\]", r"CS_array(\2)", expr)
        # `Enum.GetValues(typeof(T)).Length` is the count of enum members.
        expr = re.sub(r"\bEnum\.GetValues\(typeof\(([A-Za-z_]\w*)\)\)\.Length", r"len(\1.__members__) if hasattr(\1, '__members__') else 0", expr)

        # Array creation: `new[] { a, b }` / `new string[] { ... }` -> a Python list literal.
        expr = re.sub(r"\bnew\s*(?:[A-Za-z_][\w\[\]\.]*\s*)?\[\s*\]\s*\{([^{}]*)\}", r"[\1]", expr)
        expr = re.sub(r"\bnew\s+[A-Za-z_][\w\[\]\.]*\[\s*\]", "[]", expr)

        # `new HashSet<T>()` is a set, not a list: membership semantics differ.
        expr = re.sub(r"\bnew\s+HashSet\s*<[^<>]*>\s*\([^()]*\)", "set()", expr)
        expr = re.sub(r"\bnew\s+Queue\s*<[^<>]*>\s*\([^()]*\)", "[]", expr)

        expr = self._fold_collections(expr)
        # The generic argument list may itself be generic (`List<KeyValuePair<string, V>>`).
        search_from = 0
        while True:
            match = re.search(r"\bnew\s+(List|Dictionary|HashSet|Queue|Stack)\s*<", expr[search_from:])
            if not match:
                break
            start = search_from + match.start()
            open_angle = search_from + match.end() - 1
            depth = 0
            k = open_angle
            while k < len(expr):
                if expr[k] == "<":
                    depth += 1
                elif expr[k] == ">":
                    depth -= 1
                    if depth == 0:
                        break
                k += 1
            tail = re.match(r"\s*\([^()]*\)", expr[k + 1:])
            if not tail:
                search_from = start + 1
                continue
            collection = match.group(1)
            replacement = "{}" if collection == "Dictionary" else "set()" if collection == "HashSet" else "[]"
            end = k + 1 + tail.end()
            expr = expr[:start] + replacement + expr[end:]
            search_from = start + len(replacement)

        # Collection initialiser with index keys: `new Dictionary<K, V> { [k] = v, ... }` -> `{k: v, ...}`.
        search_from = 0
        while True:
            match = re.search(r"\bnew\s+Dictionary\s*<[^{}]*?>\s*\{", expr[search_from:])
            if not match:
                break
            start = search_from + match.start()
            open_brace = search_from + match.end() - 1
            close_brace = find_matching(expr, open_brace, "{", "}")
            entries = split_top_level(expr[open_brace + 1:close_brace], ",")
            pairs = []
            for entry in entries:
                entry = entry.strip()
                if not entry:
                    continue
                eq = entry.find("=")
                key = entry[1:entry.rfind("]")] if entry.startswith("[") else entry[:eq]
                pairs.append(f"{key.strip()}: {entry[eq + 1:].strip()}")
            replacement = "{" + ", ".join(pairs) + "}"
            expr = expr[:start] + replacement + expr[close_brace + 1:]
            search_from = start + len(replacement)

        # `new Type(...)` → `Type(...)`
        expr = re.sub(r"\bnew\s+([A-Z][\w\.]*)", r"\1", expr)

        # generic type arguments: List<Foo> → list, Dictionary<K,V> → dict
        expr = self._generics(expr)

        # switch expressions
        expr = self._switch_expression(expr)

        # null-conditional / coalescing
        expr = self._coalesce_assign(expr)
        # `A?.B` is a member access, not an operand: collapse it before the `??` operand scanner runs,
        # or `A?.B ?? C` loses the dot and with it the member name. (The call-name safety net for a
        # leaked `cs_translate` artefact lives in `_SIMPLE_REPLACEMENTS`.)
        expr = expr.replace("?.", ".")
        # `??`: rewrite the whole expression as a parenthesised conditional. C# `??` binds loosest
        # (tighter than `?:` only), so `a ?? b` inside a larger expression is handled by splitting on
        # the operator at depth zero and recursing on both sides.
        expr = self._coalesce(expr)

        # casts like (float)x, (int)x, and reference casts like (GameSettingsData)x. A parenthesised
        # *type name* followed by an operand is a cast; anything else in parentheses is a subexpression.
        expr = re.sub(r"\((?:float|double|int|long|bool|char|byte|short|uint|ulong|decimal|string|object)\)\s*", "", expr)
        expr = re.sub(r"\bunchecked\(([^()]*)\)", r"\1", expr)
        # Only a *prefix* position is a cast: `(Foo)x`, never `obj.Method(Language)` — the call
        # argument list there is a `(...)` that happens to look like a type name.
        # A delegate cast around a non-identifier: `((Action<T>)list[i]).Invoke(x)` -> `list[i].Invoke(x)`.
        # The generic form needs its own pass because the type contains a `<>` and is parenthesised.
        # A delegate cast around a member access: `((Action<T>)list[i]).Invoke(g)` ->
        # `list[i].Invoke(g)`. Both parentheses belong to the cast, so both go; the old
        # form kept the inner `(` and left the statement unbalanced.
        expr = re.sub(r"\(\(\s*[A-Z][\w.]*\s*<[^<>()]*>\s*\)\s*([A-Za-z_][\w.\[\]]*)\s*\)",
                      r"\1", expr)
        expr = re.sub(r"(?<![\w.)\]])\(([A-Z][\w.]*)\)\s*(?=[A-Za-z_(\"'])", "", expr)

        # `typeof(T)` is the *runtime type of the argument*, not a Python name: left alone it emitted a
        # bare `T`, which reads as a variable and made `s_handlers.get(T)` a NameError. The harness
        # models EventBus as a dictionary keyed by type, so `typeof(T)` maps to `type(argument)`.
        # A one-letter all-caps name (`T`, `K`, `V`) is a *generic parameter*, so `typeof(T)` is the
        # runtime type of the argument the method received. A real type name (`typeof(SettingsMenuModel)`)
        # is itself the value, and lowercasing it produced `type(settingsmenumodel)` — a NameError that
        # silently broke settings reflection.
        # The argument comes from the method being translated, not from a scan of the statement: the
        # first parameter of `def Subscribe(handler)` is `handler`, and using anything else produced
        # `type(gameEvent)` inside a method that never mentions `gameEvent`.
        argument = getattr(self, "_current_first_param", None) or "gameEvent"
        expr = re.sub(r"\btypeof\s*\(\s*([A-Z])\s*\)", f"type({argument})", expr)
        expr = re.sub(r"\btypeof\s*\(\s*([A-Za-z_][\w.]*)\s*\)", r"\1", expr)

        # A bare generic type parameter (`T.Name`) has no runtime type in Python; the harness model
        # only uses it for a log message, so keep the type name as a string.
        expr = re.sub(r"(?<![\w.])T\.(Name|FullName)\b", r"CS_type_name_of(gameEvent)", expr)

        # enum-ish `Type.Member` where Type is a CS enum wrapper
        expr = self._enum_member(expr)

        # arithmetic on Vector3 handled by operator overloading in Python.
        # C# pattern match with a binding: `value is UnityEngine.Object unityObject`.
        # The variable is bound for the rest of the expression, so it becomes an isinstance test plus
        # a walrus; a plain `is null`/`is not null` is handled further down and must not match here.
        # The binding name must be a real identifier: `gait is Gait.Crouch or gait is Gait.Prone` has
        # `or` in that position, and keywords are never declared variables.
        expr = re.sub(
            r"\b([A-Za-z_][\w\.\[\]]*)\s+is\s+(?!null\b|not\b)([A-Z][\w\.]*)\s+"
            r"(?!(?:and|or|is|in|not|if|else|return|new|as)\b)([a-z_]\w*)\b",
            lambda m: f"(isinstance({m.group(1)}, {m.group(2)}) and (({m.group(3)} := {m.group(1)}) is not None))",
            expr)

        # `x is A or B` and `x is A` for enum members.
        expr = re.sub(r"(\b[A-Za-z_][\w\.]*)\s+is\s+(?!not\b)([\w\.]+(?:\s+or\s+[\w\.]+)+)",
                      lambda m: f"{m.group(1)} in ({', '.join(p.strip() for p in m.group(2).split(' or '))})",
                      expr)
        expr = re.sub(r"(\b[A-Za-z_][\w\.]*)\s+is\s+(?!not\b)([A-Z][\w\.]*\.[A-Za-z]\w*)",
                      r"\1 == \2", expr)

        # `dict.TryGetValue(k, out v)` — a Python dict lookup: bind `v` and test for `None`. This must
        # run before the generic out-call rewrite, which would look for a sibling method.
        expr = self._dictionary_try_get(expr)
        expr = self._numeric_try_parse(expr)

        # `X.M(a, out var v)` on a sibling method — the callee returns `(value, out)`; bind and unwrap.
        expr = self._out_arguments(expr)

        # `out var x` / `out Foo x`: Python has no out parameters. The argument is dropped and the
        # statement layer pre-declares `x` as a local, so the call reads the same as the C# one.
        expr = re.sub(r",\s*out\s+(?:var|[A-Za-z_][\w<>\[\].]*)\s+([A-Za-z_]\w*)", "", expr)
        expr = re.sub(r"\(\s*out\s+(?:var|[A-Za-z_][\w<>\[\].]*)\s+([A-Za-z_]\w*)\s*\)", "()", expr)
        # ref/out arguments: the harness models structs as mutable objects, so the modifiers drop away.
        # `in` also appears in prose inside string literals, hence the string-aware application.
        expr = apply_outside_strings(expr, r"\b(?:ref|out|in)\s+(?=[A-Za-z_])", "")
        # Applied outside string literals: a JSON parser compares against the literal text `"true"`,
        # and a blanket rewrite turns that into `"True"`, so the parser stops recognising its own
        # input. Same for prose containing `null`, `this` or a stray `!`.
        for pattern, replacement in self._SIMPLE_REPLACEMENTS:
            expr = apply_outside_strings(expr, pattern, replacement)

        # `MemberwiseClone()` is a shallow copy of the receiver: the object's own fields on a new instance.
        expr = re.sub(r"\bMemberwiseClone\(\)", "CS_memberwise_clone(self)", expr)
        # `exception.Message` is `str(exception)` for the BCL exceptions the harness raises.
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.Message\b", r"CS_message(\1)", expr)

        # Static string helpers have no Python equivalent on `str`.
        expr = re.sub(r"\bstring\.IsNullOrEmpty\(([^()]*)\)", r"CS_is_null_or_empty(\1)", expr)
        expr = re.sub(r"\bstring\.IsNullOrWhiteSpace\(([^()]*)\)", r"CS_is_null_or_whitespace(\1)", expr)
        expr = re.sub(r"\bstr\.IsNullOrEmpty\(([^()]*)\)", r"CS_is_null_or_empty(\1)", expr)
        expr = re.sub(r"\bstr\.IsNullOrWhiteSpace\(([^()]*)\)", r"CS_is_null_or_whitespace(\1)", expr)
        expr = self._rewrite_member_call(expr, "IsNullOrEmpty",
                                         lambda receiver, args: f"CS_is_null_or_empty({args})")
        expr = self._rewrite_member_call(expr, "IsNullOrWhiteSpace",
                                         lambda receiver, args: f"CS_is_null_or_whitespace({args})")

        # `float.IsNaN` / `double.Epsilon` are static helpers/constants, not Python float attributes.
        for numeric in ("float", "double"):
            expr = re.sub(rf"\b{numeric}\.IsNaN\(([^()]*)\)", r"CS_is_nan(\1)", expr)
            expr = re.sub(rf"\b{numeric}\.IsInfinity\(([^()]*)\)", r"CS_is_inf(\1)", expr)
        expr = re.sub(r"\bdouble\.Epsilon\b", "CS_DOUBLE_EPSILON", expr)

        # Reflection over a type's fields is emulated by the runtime: `typeof(T).GetFields(flags)` yields
        # wrappers with `Name`/`GetValue`/`SetValue`, and `ReferenceEquals` is Python identity.
        flags = (r"System\.Reflection\.BindingFlags\.(?:Public|NonPublic|Instance|Static|DeclaredOnly)")
        # No cast rule here: `GetFields( A | B )` is shaped exactly like `(A | B)x`, and eating the
        # argument list deleted the call. The flag mask is only ever an argument, so replace it as one.
        expr = re.sub(rf"{flags}(?:\s*\|\s*{flags})*", "0", expr)
        # `MidpointRounding.AwayFromZero` selects a rounding rule, not a value to pass through, so the
        # whole argument goes — but `Math.Round(x, MidpointRounding.Y)` keeps its closing paren.
        expr = re.sub(r",\s*MidpointRounding\.[A-Za-z_]+\s*\)", ")", expr)
        expr = re.sub(r",\s*MidpointRounding\.[A-Za-z_]+", "", expr)
        expr = re.sub(r"\bReferenceEquals\(([^,()]+),\s*([^()]*)\)", r"(\1 is \2)", expr)
        expr = re.sub(r"\btypeof\(([A-Za-z_][\w\.]*)\)", r"\1", expr)
        # The field-list query is a plain classmethod on the type.
        expr = re.sub(r"\b([A-Z][\w\.]*)\.GetFields\s*\([^()]*\)", r"CS_fields(\1)", expr)

        # `System.Math` -> the Mathf shim, which carries the same static surface the logic uses.
        expr = re.sub(r"\b(?:System\.)?Math\.(Round|Abs|Sign|Clamp|Max|Min|Floor|Ceil|Sqrt|Pow|Approximately)\b",
                      r"Mathf.\1", expr)

        # Named arguments are keyword arguments in Python, so they must keep their names: stripping
        # `isEnabled:` from `SettingRow(..., isEnabled: () => true)` slid that lambda into `min`.
        expr = self._named_arguments(expr)

        expr = self._lambdas(expr)
        expr = self._ternary(expr)
        expr = expr.replace("&&", " and ").replace("||", " or ")

        # numeric suffixes: 1f, 1.5f, 2d, 3m, and the integer ones 10L, 3600UL, 5u, 3ul.
        # A long literal is checked before the float one: `14695981039346656037UL` (the FNV offset
        # basis in the save-file hash) kept its `UL` and became an invalid decimal literal.
        # The lookbehind must be a *digit boundary*, not `(?<=\d)`: a bare `[uU]` rule applied after
        # a digit inside a string is still inside that string, and it ate the `u` from words like
        # "blue" in the subtitle tables. Hex is matched first, as one unit.
        # `\b` will not do for the decimal form: `_` is a word character in Python, so the boundary
        # between `1_000_000_000_000` and its `L` suffix is not a boundary at all.
        expr = re.sub(r"\b(0[xX][0-9a-fA-F]+)(?:[uU][lL]?|[lL][uU]?)\b", r"\1", expr)
        expr = re.sub(r"(\d[\d_]*(?:\.\d+)?)(?:[uU][lL]|[lL][uU]|[uU]|[lL])(?![\w.])", r"\1", expr)
        expr = re.sub(r"(\d(?:\.\d+)?)[fFdDmM]\b", r"\1", expr)

        # A `const` is class state in *any* body: an instance method has no `self.CurrentVersion`.
        class_name = getattr(self, "_class_name", None)
        if class_name:
            skip_names = (getattr(self, "_locals", set()) | getattr(self, "_current_params", set())
                          | getattr(self, "_class_props", {}).keys())
            for const_name in getattr(self, "_constants", ()) or ():
                if const_name in skip_names:
                    continue
                expr = re.sub(rf"(?<![\w.'\"]){re.escape(const_name)}\b(?!\s*[+\-*/]?=(?!=))",
                              f"{class_name}.{const_name}", expr)

        if getattr(self, "_in_static_body", False) and getattr(self, "_class_name", None):
            own = self._class_name
            for field in getattr(self, "_static_fields", ()):
                expr = re.sub(rf"(?<![\w.'\"]){re.escape(field)}\b(?!\s*[+\-*/]?=(?!=))",
                              f"{own}.{field}", expr)
            # In a static body there is no `self`, so a sibling static call must go through the type.
            # A method call `TryParse(json)` is also a `def TryParse(...)` *definition* in the emitted
            # source, which the `(?=\s*\()` guard below cannot tell apart — hence the paren test.
            skip_static = {n for n in (getattr(self, "_locals", set())
                                       | getattr(self, "_current_params", set()))}
            for method in getattr(self, "_static_method_names", ()):
                if method in skip_static:
                    continue
                expr = re.sub(rf"(?<![\w.'\"]){re.escape(method)}\s*\(",
                              lambda m, cls=own: f"{cls}.{m.group(0)}", expr)
        elif not getattr(self, "_in_static_body", False) and not getattr(self, "_in_class_body", False):
            skip = (getattr(self, "_locals", set()) | getattr(self, "_current_params", set())
                    | getattr(self, "_class_props", {}).keys())
            for field in self.current_fields:
                if field in skip:
                    continue
                expr = re.sub(rf"(?<![\w.'\"]){re.escape(field)}\b(?![\s]*=(?!=))", f"self.{field}", expr)
            # A `_field` written without `this.` inside an instance method is still that field.
            expr = re.sub(
                rf"(?<![\w.'\"])_({getattr(self, '_class_name', '') or ''})\b",
                lambda m: f"self._{m.group(1)}", expr)
            # A bare call to one of this type's *static* methods must reach the class body.
            for method in getattr(self, "_static_method_names", ()):
                if method in skip:
                    continue
                expr = re.sub(rf"(?<![\w.'\"])({re.escape(method)})\s*\(", rf"{self._class_name}.\1(", expr)
            # A sibling instance method call has to be `self.M(...)`: inside a Python method body the
            # class scope is not in look-up, so a bare `Set(k, v)` would land on a module-level name.
            for method in getattr(self, "_instance_method_names", ()):
                if method in skip:
                    continue
                expr = re.sub(rf"(?<![\w.'\"])({re.escape(method)})\s*\(", rf"self.\1(", expr)
            # Instance property reads are `self.X`: `Read?.Invoke(settings)` has to become
            # `self.Read(settings)`, and a bare `Read` would resolve to nothing at all.
            local_names = getattr(self, "_locals", set()) | getattr(self, "_shadowed_props", set())
            params = getattr(self, "_current_params", set())
            for prop in getattr(self, "_class_props", {}):
                if prop in local_names or prop in params:
                    continue
                expr = re.sub(rf"(?<![\w.'\"]){re.escape(prop)}\b(?![\s]*=(?!=))", f"self.{prop}", expr)

        # Postfix increment/decrement: Python has no such expression. Read the old value *and* advance
        # the counter — that is C#'s postfix semantics (`_text[_index++]`).
        expr = re.sub(r"\b(self\.[A-Za-z_]\w*)\s*\+\+(?![\w])",
                      lambda m: f"CS_post(self, {m.group(1)[5:]!r})", expr)
        expr = re.sub(r"\b(self\.[A-Za-z_]\w*)\s*--(?![\w])",
                      lambda m: f"CS_post(self, {m.group(1)[5:]!r}, -1)", expr)
        # A bare `x++` reads the old value; the owning *statement* appends the increment. That breaks
        # for a value with no statement behind it (a lambda body: `() => count++`), where the counter
        # would silently never advance, so the increment moves into the expression via a helper.
        expr = re.sub(r"\b(?!self\.)([A-Za-z_][\w\.\[\]]*)\s*\+\+(?![\w])",
                      lambda m: f"CS_post_local({m.group(1)!r}, {m.group(1)})", expr)
        expr = re.sub(r"\b(?!self\.)([A-Za-z_][\w\.\[\]]*)\s*--(?![\w])",
                      lambda m: f"CS_post_local({m.group(1)!r}, {m.group(1)}, -1)", expr)

        # Ordinal string API used by save-envelope parsing. The second StartsWith/EndsWith argument
        # is a comparison mode, not Python's positional index; the harness exercises Ordinal only.
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.StartsWith\(([^,()]+),\s*StringComparison\.Ordinal\)",
                      r"\1.startswith(\2)", expr)
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.EndsWith\(([^,()]+),\s*StringComparison\.Ordinal\)",
                      r"\1.endswith(\2)", expr)
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.StartsWith\(([^()]*)\)", r"\1.startswith(\2)", expr)
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.EndsWith\(([^()]*)\)", r"\1.endswith(\2)", expr)
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.Split\(([^()]*)\)", r"\1.split(\2)", expr)
        expr = re.sub(r"(\b[A-Za-z_]\w*\[[^\]]+\])\.Split\(([^()]*)\)", r"\1.split(\2)", expr)
        # C# string replacement with literal/simple arguments maps directly to Python's replace.
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.Replace\(([^,()]*)\s*,\s*([^()]*)\)",
                      r"\1.replace(\2, \3)", expr)
        # `string.Substring(a)` / `.Substring(a, len)` are Python slices.
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.Substring\(([^(),]+),\s*([^(),]+)\)",
                      r"\1[\2:\2 + \3]", expr)
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.Substring\(([^(),]+)\)", r"\1[\2:]", expr)
        expr = re.sub(r"(\b[A-Za-z_]\w*\[[^\]]+\])\.Substring\(([^(),]+),\s*([^(),]+)\)",
                      r"\1[\2:\2 + \3]", expr)
        expr = re.sub(r"(\b[A-Za-z_]\w*\[[^\]]+\])\.Substring\(([^(),]+)\)", r"\1[\2:]", expr)
        expr = self._substring_calls(expr)
        # A substring expression can itself be the receiver (`text.Substring(...).Split(...)`),
        # so resolve these after the Substring-to-slice rewrite as well.
        expr = re.sub(r"(\b[A-Za-z_]\w*\[[^\]]+\])\.Split\(([^()]*)\)", r"\1.split(\2)", expr)
        # `StringAssert.Contains(needle, actual)` — NUnit takes the needle first.
        expr = re.sub(r"\bStringAssert\.Contains\(([^,()]+),\s*([^()]*)\)", r"(\1 in \2)", expr)
        expr = re.sub(r"\bStringAssert\.DoesNotContain\(([^,()]+),\s*([^()]*)\)", r"(\1 not in \2)", expr)
        # C# switch on enum for `Type.Member` comparisons done above; `.Length` → `CS_count(...)`
        expr = re.sub(r"([A-Za-z_][\w\.]*)\.Length\b", r"CS_count(\1)", expr)
        expr = re.sub(r"(\b[A-Za-z_]\w*\[[^\]]+\])\.Length\b", r"CS_count(\1)", expr)
        # Zero-argument member calls map onto the runtime helpers (`x.ToString()` -> `str(x)`).
        # `x.ToString(...)` — with or without a format/provider argument — is `str(x)`.
        expr = self._to_string_calls(expr)
        # Delegate invocation: `callback.Invoke(args)` -> `callback(args)`. The `?.` collapse above
        # erased the null check, so it is restored here: an unsubscribed event must stay a no-op.
        search_from = 0
        while True:
            match = re.search(r"\b((?:self\.)?[A-Za-z_][\w\.]*)\.Invoke\(", expr[search_from:])
            if not match:
                break
            start = search_from + match.start()
            open_paren = search_from + match.end() - 1
            close_paren = find_matching(expr, open_paren, "(", ")")
            callee = match.group(1)
            arguments = expr[open_paren + 1:close_paren]
            replacement = f"({callee}({arguments}) if {callee} is not None else None)"
            expr = expr[:start] + replacement + expr[close_paren + 1:]
            search_from = start + len(replacement)

        # String APIs can be chained off a call (`ReadAllText(path).Replace(...)`); use the
        # balanced-receiver walker rather than a flat regex that only matches simple identifiers.
        expr = self._rewrite_member_call(expr, "Replace",
                                         lambda receiver, args: f"{receiver}.replace({args})")

        # `.IndexOf(x)` is a list search; `.Keys` / `.Values` on a dict are its views.
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.IndexOf\(([^()]*)\)", r"(CS_index_of(\1, \2))", expr)
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.Keys\b(?!\s*\()", r"list(\1.keys())", expr)
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.Values\b(?!\s*\()", r"list(\1.values())", expr)

        # .NET collection surface on Python's list/dict.
        expr = self._collection_calls(expr)

        # .NET collection surface on Python's list/dict.
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.Add\(([^()]*)\)",
                      lambda m: (f"{m.group(1)}.append({m.group(2)})") if m.group(1).endswith("_pages")
                      else f"{m.group(1)}.append({m.group(2)})", expr)
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.Contains\(([^()]*)\)", r"(\2 in \1)", expr)
        # `Dictionary.ContainsKey` / `HashSet.Contains` are membership tests, which is `in` in Python.
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.ContainsKey\(([^()]*)\)", r"(\2 in \1)", expr)
        expr = self._rewrite_member_call(
            expr, "Contains", lambda receiver, args: f"({args} in {receiver})")
        expr = re.sub(r"\b([A-Za-z_][\w\.]*)\.Remove\(([^()]*)\)", r"CS_remove(\1, \2)", expr)
        expr = re.sub(r"\bstring\.Empty\b", '""', expr)
        # `string.Format(fmt, args)`; a culture argument arrives here already reduced to `None`.
        expr = re.sub(r"\bstring\.Format\(\s*None\s*,\s*", "CS_format(None, ", expr)
        expr = re.sub(r"\bstring\.Format\(", "CS_format(", expr)
        # `string.CompareOrdinal(a, ai, b, bi, n)` compares a substring without allocating one. The
        # argument regex allows one level of nested parens, because arguments are translated first
        # (`CS_count(literal)`) by the time this pass runs.
        expr = re.sub(r"\bstring\.CompareOrdinal\(([^,]*?(?:\([^()]*\))?[^,]*),\s*([^,]*?(?:\([^()]*\))?[^,]*),\s*"
                      r"([^,]*?(?:\([^()]*\))?[^,]*),\s*([^,]*?(?:\([^()]*\))?[^,]*),\s*"
                      r"([^,()]*?(?:\([^()]*\))?[^,()]*)\)",
                      lambda m: f"CS_compare_ordinal({m.group(1)}, {m.group(2)}, {m.group(3)}, "
                                f"{m.group(4)}, {m.group(5)})", expr)
        expr = re.sub(r"\bnameof\(([^)]*)\)", lambda m: f'"{m.group(1).split(".")[-1]}"', expr)

        # Extension-method calls: `value.Method(args)` -> `Method(value, args)`.
        for method in self.extensions:
            expr = re.sub(rf"([A-Za-z_][\w\.]*\([^()]*\)|[A-Za-z_][\w\.]*)\.{method}\(", rf"{method}(\1, ", expr)
            expr = re.sub(rf"([A-Za-z_][\w\.]*)\.{method}\(\)", rf"{method}(\1)", expr)
        expr = re.sub(r",\s*\)", ")", expr)
        return expr

    @staticmethod
    def _throw_expressions(expr: str) -> str:
        """`throw new X(...)` in an expression position becomes a call to the raising helper.

        C# allows `throw` as an expression (guards like `x ?? throw new ArgumentNullException(...)`).
        Python has no equivalent, so it becomes a call to a function whose only effect is to raise: the
        control flow and the argument evaluation order are identical.
        """
        # One level of nested parentheses is enough for real guard clauses (`nameof(x)`, `new T(a)`).
        return re.sub(r"\bthrow\s+(?:new\s+)?([A-Z][\w.]*)\s*\(((?:[^()]|\([^()]*\))*)\)",
                      lambda m: f"CS_throw({m.group(1)}({m.group(2)}))", expr)

    _COLLECTION_METHODS = {"Add": "append", "AddRange": "extend", "Clear": "clear"}

    def _collection_calls(self, expr: str) -> str:
        """`list.Add(x)` -> `list.append(x)`, `list.Count` -> `len(list)`.

        Done with a paren scan rather than a regex: arguments routinely contain nested calls and
        lambdas, and a regex that stops at the first `)` mangles them.
        """
        out = expr
        declared_types = dict(getattr(self, "_field_types", {}))
        declared_types.update(getattr(self, "_local_types", {}))
        set_locals = {n for n, t in declared_types.items() if "HashSet" in t or "ISet" in t}
        if set_locals:
            search_from = 0
            while True:
                match = re.search(rf"\b({'|'.join(map(re.escape, sorted(set_locals)))})[\w\.]*\.Add\(", out[search_from:])
                if not match:
                    break
                start = search_from + match.start()
                open_paren = search_from + match.end() - 1
                close_paren = find_matching(out, open_paren, "(", ")")
                # The receiver is already field-qualified by this point (`self._flags`), and
                # `CS_hash_add` is a function, not a method: the prefix has to go.
                raw_receiver = match.group(0)[:-len(".Add(")]
                # `CS_hash_add` is a function, not a method, so it takes the receiver as an argument.
                # A *field* receiver is `self._flags`; a local one (`var ids = new HashSet<string>()`)
                # stays bare - prefixing it with `self.` turned a local set into a missing attribute.
                bare = raw_receiver.removeprefix("self.")
                is_field = bare.split(".")[0] in getattr(self, "_field_types", {})
                receiver = f"self.{bare}" if is_field else bare
                replacement = f"CS_hash_add({receiver}, {out[open_paren + 1:close_paren]})"
                out = out[:start] + replacement + out[close_paren + 1:]
                search_from = start + len(replacement)
        for method, python_name in self._COLLECTION_METHODS.items():
            search_from = 0
            while True:
                match = re.search(rf"\b([A-Za-z_][\w\.]*)\.{method}\(", out[search_from:])
                if not match:
                    break
                start = search_from + match.start()
                open_paren = search_from + match.end() - 1
                close_paren = find_matching(out, open_paren, "(", ")")
                receiver = match.group(1)
                arguments = out[open_paren + 1:close_paren]
                # `Dictionary.Add(key, value)` is not `list.append`: it is an insert, and a
                # two-argument `.append` is a plain AttributeError at run time.
                if method == "Add" and len(split_top_level(arguments, ",")) == 2:
                    key, value = split_top_level(arguments, ",")
                    replacement = f"CS_dict_add({receiver}, {key.strip()}, {value.strip()})"
                else:
                    replacement = f"{receiver}.{python_name}({arguments})"
                out = out[:start] + replacement + out[close_paren + 1:]
                search_from = start + len(replacement)

        # `Foo(args).Count` — the receiver is a call, so the plain identifier rule misses it.
        # A module-level helper is never reached through `self.`: the qualification pass that runs
        # afterwards cannot know `CS_*` is a function, so strip the prefix here.
        out = re.sub(r"\bself\.(CS_[a-z_]+\()", r"\1", out)
        out = re.sub(r"\b([A-Za-z_][\w\.]*\([^()]*\))\.Count\b(?!\s*\()", r"CS_count(\1)", out)
        # `.Count` / `.Length` are properties in C# and CS_count()/len() in Python.
        out = re.sub(r"\b([A-Za-z_][\w\.]*)\.(?:Count|Length)\b(?!\s*\()", r"CS_count(\1)", out)
        return out

    def _to_string_calls(self, expr: str) -> str:
        """`X.ToString()` / `X.ToString(fmt)` -> `CS_to_string(X)`, for any receiver shape."""
        return self._rewrite_member_call(
            expr, "ToString", lambda receiver, _args: f"CS_to_string({receiver})")

    def _rewrite_member_call(self, expr: str, method: str,
                             build) -> str:
        """Rewrites `RECEIVER.method(args)` for any receiver shape via `build(receiver, args)`.

        A receiver is not always a dotted name: `(Mathf.Round(n)).ToString(P)` and
        `controller.DescribeFocusedRow().Contains(":")` both end in a call, so the receiver has to be
        found by walking back over a balanced `(...)` span. A flat regex over `[\w.]*` silently skips
        those and leaves the .NET method name to raise at runtime.
        """
        search_from = 0
        pattern = re.compile(rf"\.{re.escape(method)}\s*\(")
        while True:
            match = pattern.search(expr, search_from)
            if not match:
                return expr
            dot = search_from + match.start()
            open_paren = search_from + match.end() - 1
            close_paren = find_matching(expr, open_paren, "(", ")")
            if close_paren < 0:
                return expr
            args = expr[open_paren + 1:close_paren]
            # Walk back over the receiver: identifier chars, or a parenthesised subexpression.
            end = dot
            start = end
            while start > 0:
                ch = expr[start - 1]
                if ch.isalnum() or ch in "_.":
                    start -= 1
                    continue
                if ch == ")":
                    open_receiver = self._matching_open(expr, start - 1)
                    if open_receiver < 0:
                        break
                    start = open_receiver
                    continue
                break
            if start >= end:
                search_from = dot + 1
                continue
            receiver = expr[start:end].lstrip(".")
            replacement = build(receiver, args)
            expr = expr[:start] + replacement + expr[close_paren + 1:]
            search_from = start + len(replacement)

    @staticmethod
    def _matching_open(text: str, close_index: int) -> int:
        """Index of the `(` matching the `)` at `close_index`, or -1."""
        depth = 0
        for index in range(close_index, -1, -1):
            if text[index] == ")":
                depth += 1
            elif text[index] == "(":
                depth -= 1
                if depth == 0:
                    return index
        return -1

    def _substring_calls(self, expr: str) -> str:
        """Lower Substring calls whose receiver/arguments contain balanced brackets or calls."""
        search_from = 0
        while True:
            match = re.search(r"\.Substring\s*\(", expr[search_from:])
            if not match:
                return expr
            dot = search_from + match.start()
            open_paren = search_from + match.end() - 1
            close_paren = find_matching(expr, open_paren, "(", ")")
            if close_paren < 0:
                return expr
            end = dot
            start = end
            if start > 0 and expr[start - 1] == "]":
                depth = 0
                k = start - 1
                while k >= 0:
                    if expr[k] == "]": depth += 1
                    elif expr[k] == "[":
                        depth -= 1
                        if depth == 0:
                            start = k
                            break
                    k -= 1
            while start > 0 and (expr[start - 1].isalnum() or expr[start - 1] in "_."):
                start -= 1
            if start == end:
                search_from = close_paren + 1
                continue
            args = split_top_level(expr[open_paren + 1:close_paren], ",")
            if len(args) == 1:
                replacement = f"{expr[start:end]}[{args[0].strip()}:]"
            elif len(args) == 2:
                begin, length = args[0].strip(), args[1].strip()
                replacement = f"{expr[start:end]}[{begin}:{begin} + {length}]"
            else:
                search_from = close_paren + 1
                continue
            expr = expr[:start] + replacement + expr[close_paren + 1:]
            search_from = start + len(replacement)

    def _numeric_try_parse(self, expr: str) -> str:
        """Lower BCL numeric TryParse calls with C# out parameters to a headless tuple helper."""
        search_from = 0
        while True:
            match = re.search(r"\b(int|long|ulong|float|double)\s*\.\s*TryParse\s*\(", expr[search_from:])
            if not match:
                return expr
            start = search_from + match.start()
            open_paren = search_from + match.end() - 1
            close_paren = find_matching(expr, open_paren, "(", ")")
            if close_paren < 0:
                return expr
            args = split_top_level(expr[open_paren + 1:close_paren], ",")
            if len(args) < 2:
                search_from = close_paren + 1
                continue
            out_match = re.search(r"\b(?:out\s+)?(?:var|[A-Za-z_][\w<>\[\].]*\s+)?([A-Za-z_]\w*)\s*$",
                                  args[-1].strip())
            if not out_match:
                search_from = close_paren + 1
                continue
            out_name = out_match.group(1)
            kind = match.group(1)
            radix = "16" if any("HexNumber" in arg for arg in args[1:-1]) else "10"
            temp = f"__try_parse_{getattr(self, '_try_parse_index', 0)}"
            self._try_parse_index = getattr(self, "_try_parse_index", 0) + 1
            value = args[0].strip()
            replacement = (f"(({temp} := CS_try_parse({value}, {kind!r}, {radix})), "
                           f"({out_name} := {temp}[1]), {temp}[0])[2]")
            expr = expr[:start] + replacement + expr[close_paren + 1:]
            search_from = start + len(replacement)

    def _dictionary_try_get(self, expr: str) -> str:
        """`dict.TryGetValue(key, out v)` -> `((v := dict.get(key)), v is not None)[1]`.

        A `Dictionary<,>` becomes a plain Python dict, which has no `TryGetValue`; its lookup returns the
        value or `None`, so the boolean result is a `None` test and `v` is bound in the same expression.
        """
        search_from = 0
        while True:
            match = re.search(r"\b([A-Za-z_][\w\.]*)\s*\.\s*TryGetValue\(", expr[search_from:])
            if not match:
                return expr
            start = search_from + match.start()
            open_paren = search_from + match.end() - 1
            close_paren = find_matching(expr, open_paren, "(", ")")
            if close_paren < 0:
                return expr
            arguments = split_top_level(expr[open_paren + 1:close_paren], ",")
            if len(arguments) != 2 or "out" not in arguments[1]:
                search_from = close_paren
                continue
            key = arguments[0].strip()
            name = re.search(r"([A-Za-z_]\w*)\s*$", arguments[1].strip()).group(1)
            receiver = match.group(1)
            replacement = f"(({name} := {receiver}.get({key})), {name} is not None)[1]"
            expr = expr[:start] + replacement + expr[close_paren + 1:]
            search_from = start + len(replacement)

    @staticmethod
    def _mask_literals(text: str) -> str:
        """Same-length copy of `text` with the contents of every string/char literal blanked."""
        out = list(text)
        quote = None
        i = 0
        while i < len(out):
            ch = out[i]
            if quote:
                if ch == "\\":
                    out[i] = "_"
                    if i + 1 < len(out):
                        out[i + 1] = "_"
                    i += 2
                    continue
                if ch == quote:
                    quote = None
                    out[i] = "_"
                else:
                    out[i] = "_"
            elif ch in "\"'":
                quote = ch
                out[i] = "_"
            i += 1
        return "".join(out)

    @staticmethod
    def _span_in_string(text: str, index: int) -> bool:
        """True when `index` sits inside a literal that also contains an unbalanced brace.

        `Foo("{ not json", out var error)` puts the `out` token between two literals, so the start
        index alone looks safe; but the argument list the walker reconstructs would span the `{`.
        """
        # Find the literal that *contains* `index` by scanning from the start of the text: a plain
        # rfind would land on the closing quote of the previous literal and pick the wrong span.
        quote_start = -1
        escaped = False
        i = 0
        while i < index:
            ch = text[i]
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                quote_start = -1 if quote_start >= 0 else i
            i += 1
        if quote_start < 0:
            return False
        segment = text[quote_start:index]
        return segment.count("{") != segment.count("}") or segment.count("(") != segment.count(")")

    @staticmethod
    def _index_in_string(text: str, index: int) -> bool:
        """True when `text[index]` sits inside a quoted literal."""
        quote = None
        i = 0
        while i < index:
            ch = text[i]
            if quote:
                if ch == "\\":
                    i += 2
                    continue
                if ch == quote:
                    quote = None
            elif ch in "\"'":
                quote = ch
            i += 1
        return quote is not None

    def _out_arguments(self, expr: str) -> str:
        """`X.M(a, out var v)` -> one call that returns `(value, out)` and binds `v`.

        C# out parameters have no Python equivalent. The translated callee returns the out value as a
        tuple element, so the call site becomes a walrus sequence: call once, bind `v`, yield the
        method's own return value as the expression's value.
        """
        # The trailing `_` alone is C#'s discard keyword: `Service(out _)`.
        pattern = re.compile(r"\bout\s+(?:(?:var|[A-Za-z_][\w<>\[\].]*)\s+)?([A-Za-z_]\w*)|\bout\s+(_)(?![\w])")
        search_from = 0
        while True:
            match = pattern.search(expr, search_from)
            if not match:
                return expr
            # Prose can contain the keyword: `"normalized value is out of range."` is a message, not
            # an out argument, and rewriting it corrupts the call it sits in. The receiver of the
            # enclosing call has to be checked too: `Parse("{ not json", out var error)` has the
            # `out` outside the literal, but its argument list is inside the JSON being parsed, and a
            # brace there makes the walking below pick the wrong span. Such a call stays a plain
            # 2-tuple, which is what the translated `out`-returning method already returns.
            if self._index_in_string(expr, match.start()) or self._span_in_string(expr, match.start()):
                search_from = match.end()
                continue
            name = match.group(1)
            # Walk back to the '(' that opens the argument list containing this `out`. Braces and
            # parens inside a literal are data: `Parse("{ not json", out var error)` must walk past
            # the `{` in the JSON, or the span it picks starts at the wrong place and the whole call
            # is left untranslated (the callee then returns a raw 2-tuple). Masking the literals
            # keeps the indices aligned while making their contents inert.
            scan = self._mask_literals(expr)
            depth = 0
            k = match.start()
            open_paren = -1
            while k >= 0:
                ch = scan[k]
                if ch in ")]}":
                    depth += 1
                elif ch in "([{":
                    if depth == 0:
                        if ch == "(":
                            open_paren = k
                            break
                        # An `out` inside an indexer/brace is not a call argument list.
                        open_paren = -1
                        break
                    depth -= 1
                k -= 1
            if open_paren < 0:
                search_from = match.end()
                continue
            close_paren = find_matching(expr, open_paren, "(", ")")
            callee = re.search(r"([A-Za-z_][\w\.]*)\s*$", expr[:open_paren])
            if not callee:
                search_from = match.end()
                continue
            arguments = expr[open_paren + 1:close_paren]
            kept, bound = [], []
            out_names = getattr(self, "_out_names", None)
            if out_names is None:
                out_names = self._out_names = []
            dummy = f"__out_{len(out_names)}"
            out_names.append(dummy)
            for part in split_top_level(arguments, ","):
                out_in_part = pattern.search(part)
                if out_in_part:
                    # `out _` is a discard: it still occupies a slot in the returned tuple, but it
                    # must not be bound to `_`, which readers (and the undefined-name check) treat
                    # as a real symbol.
                    name = out_in_part.group(1) or out_in_part.group(2)
                    bound.append(f"__discard_{len(out_names)}" if name == "_" else name)
                    continue
                kept.append(part.strip())
            full = callee.group(1)
            short = full.split(".")[-1]
            if getattr(self, "_out_callers", None) is None:
                self._out_callers = set()
            self._out_callers.add(short)
            self._forwarded_out_names = bound
            replacement = self._out_call(full, kept, dummy, bound)
            expr = expr[:callee.start()] + replacement + expr[close_paren + 1:]
            search_from = callee.start() + len(replacement)

    @staticmethod
    def _out_call(callee: str, kept: list[str], dummy: str, bound: list[str]) -> str:
        """`((_t := Call(args)), (o1 := _t[1]), (o2 := _t[2]), _t[0])[N + 1]` — value last."""
        args = ", ".join(kept)
        parts = [f"({dummy} := {callee}({args}))"]
        for index, name in enumerate(bound, start=1):
            parts.append(f"({name} := {dummy}[{index}])")
        parts.append(f"{dummy}[0]")
        return "(" + ", ".join(parts) + f")[{len(bound) + 1}]"

    def _named_arguments(self, expr: str) -> str:
        """`Foo(a, min: 0f)` -> `Foo(a, min=0)`, leaving `{ key: value }` pairs alone."""
        out: list[str] = []
        cursor = 0
        brace = 0
        i = 0
        while i < len(expr):
            ch = expr[i]
            if ch == "{":
                brace += 1
            elif ch == "}":
                brace -= 1
            if brace == 0 and ch == ":" and i + 1 < len(expr) and expr[i + 1] != "=":
                back = i - 1
                while back >= 0 and expr[back] in " \t\n\r":
                    back -= 1
                end_of_name = back + 1
                while back >= 0 and (expr[back].isalnum() or expr[back] == "_"):
                    back -= 1
                name = expr[back + 1:end_of_name]
                before = expr[cursor:back + 1].rstrip()
                if name[:1].isalpha() and (before.endswith("(") or before.endswith(",")):
                    out.append(expr[cursor:back + 1])
                    out.append(name + "=")
                    i += 1
                    while i < len(expr) and expr[i] in " \t":
                        i += 1
                    cursor = i
                    continue
            i += 1
        out.append(expr[cursor:])
        return "".join(out)

    def _lambdas(self, expr: str) -> str:
        """`x => body` / `(a, b) => body` become Python lambdas.

        Lambdas are unavoidable in the settings model: every row is a read/write pair, and the whole
        menu is a data table of them. A block-bodied lambda is out of scope (it raises), which keeps
        the translator honest about what it models instead of guessing.
        """
        out = expr
        for _ in range(32):
            match = None
            depth = 0
            masked = mask_string_contents(out)
            for i, ch in enumerate(masked):
                if ch in "([{":
                    depth += 1
                elif ch in ")]}":
                    depth -= 1
                elif masked[i:i + 2] == "=>" and depth >= 0:
                    match = i
                    break
            if match is None:
                return out

            # Parameters: the identifier list immediately before `=>`.
            before = out[:match].rstrip()
            if before.endswith(")"):
                close = len(before) - 1
                depth = 0
                start = None
                for j in range(close, -1, -1):
                    if before[j] == ")":
                        depth += 1
                    elif before[j] == "(":
                        depth -= 1
                        if depth == 0:
                            start = j
                            break
                if start is None:
                    return out
                params = [part.strip() for part in before[start + 1:close].split(",") if part.strip()]
                params = [re.sub(r"^[\w<>\[\].?]+\s+", "", part).strip() for part in params]
                head_start = start
            else:
                single = re.search(r"([A-Za-z_]\w*)$", before)
                if not single:
                    return out
                params = [single.group(1)]
                head_start = single.start()

            # Body: up to the next top-level `,` or closing bracket. Offsets must be computed on the
            # masked copy and then applied to the real string, otherwise the two indirections
            # (masked vs. real, operator length vs. body start) silently shift the cut.
            masked_body_start = match + 2
            depth = 0
            body_length = len(masked) - masked_body_start
            for k in range(masked_body_start, len(masked)):
                ch = masked[k]
                if ch in "([{":
                    depth += 1
                elif ch in ")]}":
                    if depth == 0:
                        body_length = k - masked_body_start
                        break
                    depth -= 1
                elif ch == "," and depth == 0:
                    body_length = k - masked_body_start
                    break

            body = out[masked_body_start:masked_body_start + body_length].strip()
            if not body:
                return out
            if body.startswith("{"):
                raise TranslateError("block-bodied lambda")
            if "=>" in body:
                # A nested lambda: translate the inner one first.
                body = self._lambdas(body)

            signature = ", ".join(params)
            # An assignment body (`(d, v) => d.x = v`) is a *setter*: Python lambdas cannot assign,
            # so it becomes a helper call with the target, attribute and value as arguments.
            assignment = re.match(r"^([A-Za-z_][\w\.]*)\.([A-Za-z_]\w*)\s*=\s*(?!=)(.+)$", body.strip())
            if assignment:
                owner, attribute, value = assignment.groups()
                translated_body = (f"CS_set({owner}, '{attribute}', "
                                   f"{self._expr(value.strip())})")
            else:
                translated_body = self._expr(body)
            out = (out[:head_start] + f"(lambda {signature}: {translated_body})"
                   + out[masked_body_start + body_length:])
        return out

    def _coalesce_assign(self, expr: str) -> str:
        """`x ??= y` -> `x = x if x is not None else y` (assign only when unset)."""
        match = re.match(r"^\s*([A-Za-z_][\w\.\[\]]*)\s*\?\?=\s*(.+)$", expr, re.DOTALL)
        if not match:
            return expr
        target, value = match.group(1), match.group(2).strip()
        translated = self._coalesce(f"({target} ?? {value})")
        return f"{target} = {translated}"

    def _coalesce(self, expr: str) -> str:
        """`a ?? b` -> `(a if a is not None else b)`, at depth zero only."""
        # `x ?? throw ...` parses the `?` as a ternary, so rewrite the throw first. The guard clause
        # then needs no special case anywhere else: it is a coalesce whose right side always raises.


        masked = mask_string_contents(expr)
        depth = 0
        depth_at = []
        for ch in masked:
            depth_at.append(depth)
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1

        for i in range(len(masked) - 1):
            if masked[i:i + 2] != "??" or masked[i:i + 3] == "??=":
                continue
            level = depth_at[i]

            # Left operand start: the nearest separator *outside* any bracket, which may be a level
            # below (a call argument) as well as at this level.
            start = 0
            for j in range(i - 1, -1, -1):
                c = masked[j]
                if c in "([{":
                    if depth_at[j] < level:
                        start = j + 1
                        break
                    continue
                if c in ")]}":
                    continue
                if c in ",;":
                    if depth_at[j] == level:
                        start = j + 1
                        break
                    continue
                if c == "=" and masked[j:j + 2] not in ("==", "=>") \
                        and masked[j - 1:j] not in ("=", "!", "<", ">", "?"):
                    if depth_at[j] <= level:
                        start = j + 1
                        break

            # Right operand end: the first separator or closing bracket that is not nested inside a
            # deeper group.
            end = len(masked)
            for k in range(i + 2, len(masked)):
                c = masked[k]
                if c in ")]}":
                    if depth_at[k] <= level:
                        end = k
                        break
                    continue
                if c in ",;" and depth_at[k] == level:
                    end = k
                    break

            left = self._coalesce(expr[start:i].strip())
            right = self._coalesce(expr[i + 2:end].strip())
            if not left or not right:
                return expr
            return f"{expr[:start]}({left} if {left} is not None else {right}){expr[end:]}"
        return expr

    def _ternary(self, expr: str) -> str:
        """`cond ? a : b` -> `(a if cond else b)`, innermost group first.

        C# ternaries are right-associative: `a ? b : c ? d : e` means `a ? b : (c ? d : e)`. Rewriting
        the *rightmost* `?` first gives exactly that, provided the walk back to the condition stops at
        a `:` (which is what separates a nested ternary's condition from the outer then-branch).
        """
        out = expr
        for _ in range(64):
            masked = mask_string_contents(out)
            positions = [m.start() for m in re.finditer(r"\?(?![.?\[])", masked)]
            if not positions:
                return out
            q = positions[-1]
            cond_start, colon, else_end = self._ternary_bounds(masked, q)
            if cond_start is None or colon < 0:
                return out
            condition = out[cond_start:q].strip()
            then_part = out[q + 1:colon].strip()
            else_part = out[colon + 1:else_end].strip()
            if not condition or not then_part:
                return out
            out = out[:cond_start] + f"({then_part} if {condition} else {else_part})" + out[else_end:]
        return out

    def _ternary_bounds(self, masked: str, q: int):
        """Finds (condition_start, colon_index, else_end) for the ternary whose `?` is at q."""
        # 1. Walk back to the start of the condition.
        depth = 0
        i = q - 1
        cond_start = 0
        while i >= 0:
            ch = masked[i]
            if ch in ")]}":
                depth += 1
            elif ch in "([{":
                if depth == 0:
                    cond_start = i + 1
                    break
                depth -= 1
            elif depth == 0:
                # A colon closes the containing ternary's then-branch, so a ternary here is nested in
                # it: its condition starts right after that colon.
                if ch == ":":
                    cond_start = i + 1
                    break
                if ch in ",;=":
                    # `=>` or `==`/`!=`/`<=`/`>=` must not count as assignment.
                    nxt = masked[i + 1] if i + 1 < len(masked) else ""
                    prev = masked[i - 1] if i > 0 else ""
                    if ch == "=" and (nxt == ">" or nxt == "=" or prev in "=!<>"):
                        pass
                    else:
                        cond_start = i + 1
                        break
                elif ch in "*/%&|" and masked[i:i + 2] not in ("&&", "||") and masked[i - 1:i + 1] not in ("&&", "||"):
                    if i + 1 < len(masked) and masked[i + 1] in "*/%&|":
                        i -= 1
                        continue
                    cond_start = i + 1
                    break
                elif masked[i:i + 2] in ("&&", "||"):
                    # Logical operators are part of the ternary condition; stopping at `&&` left
                    # the left operand outside the conditional (`a && b ? x : y` became `a and (x if b else y)`).
                    i -= 1
                    continue
            i -= 1
        # 2. Walk forward to the matching colon.
        depth = 0
        colon = -1
        j = q + 1
        while j < len(masked):
            ch = masked[j]
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                if depth == 0:
                    return cond_start, -1, j
                depth -= 1
            elif depth == 0 and ch == ":":
                colon = j
                break
            j += 1
        if colon < 0:
            return cond_start, -1, len(masked)
        # 3. Walk forward from the colon to the end of the else branch.
        depth = 0
        k = colon + 1
        while k < len(masked):
            ch = masked[k]
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                if depth == 0:
                    break
                depth -= 1
            elif depth == 0 and ch in ",;":
                break
            k += 1
        return cond_start, colon, k

    def _fold_collections(self, expr: str) -> str:
        """`new List<T>(capacity)` / `new Dictionary<K,V>(capacity)` -> `[]` / `{}`.

        The generic argument list may itself be generic, so the closing `>` is found by a depth scan
        rather than by a regex. The capacity is not a value: it must not survive as a constructor
        argument, or `list(8)` would build an eight-element list of nothing.
        """
        search_from = 0
        while True:
            match = re.search(r"\bnew\s+(List|Dictionary|HashSet|Queue|Stack)\s*<", expr[search_from:])
            if not match:
                return expr
            start = search_from + match.start()
            open_angle = search_from + match.end() - 1
            depth = 0
            k = open_angle
            while k < len(expr):
                if expr[k] == "<":
                    depth += 1
                elif expr[k] == ">":
                    depth -= 1
                    if depth == 0:
                        break
                k += 1
            if re.match(r"\s*\{", expr[k + 1:]):
                # `new Dictionary<K, V> { ... }` is a collection initialiser, not a capacity call:
                # leave it for _object_initialisers / the index-key rewrite.
                search_from = start + 1
                continue
            tail = re.match(r"\s*\([^()]*\)", expr[k + 1:])
            collection = match.group(1)
            replacement = "{}" if collection == "Dictionary" else "set()" if collection == "HashSet" else "[]"
            end = k + 1 + (tail.end() if tail else 0)
            expr = expr[:start] + replacement + expr[end:]
            search_from = start + len(replacement)

    def _object_initialisers(self, expr: str) -> str:
        # The type is matched after the collection `new List<T>(...)` forms were already folded, so a
        # generic argument list can no longer leak into the initialiser pattern.
        pattern = re.compile(r"\bnew\s+([A-Z][\w\.]*)\s*(?:\(([^()]*)\))?\s*\{")
        while True:
            match = pattern.search(expr)
            if not match:
                return expr
            brace = expr.index("{", match.start())
            depth = 0
            i = brace
            while i < len(expr):
                if expr[i] == "{":
                    depth += 1
                elif expr[i] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
            inner = expr[brace + 1:i]
            # A nested `new List<KeyValuePair<string, V>>(n)` carries commas inside `<...>`; a plain
            # top-level split would cut it in half, so fold those first.
            inner = self._fold_collections(inner)
            type_name = match.group(1)
            ctor_args = (match.group(2) or "").strip()
            assignments = []
            for part in split_top_level(inner, ","):
                part = part.strip()
                if not part:
                    continue
                if "=" not in part:
                    # collection initialiser element
                    assignments.append(("__item", self._expr(part)))
                    continue
                key, value = part.split("=", 1)
                value = value.strip()
                if value.startswith("{"):
                    nested_inner = value[1:value.rindex("}")]
                    nested = ", ".join(f"'{k.strip()}': {self._expr(v.strip())}"
                                       for k, v in (item.split("=", 1) for item in
                                                    split_top_level(nested_inner, ",") if "=" in item))
                    assignments.append((key.strip(), "{" + nested + "}"))
                else:
                    assignments.append((key.strip(), self._expr(value)))
            if assignments and assignments[0][0] == "__item":
                replacement = "list([" + ", ".join(v for _, v in assignments) + "])"
            else:
                kwargs = ", ".join(f"'{k}': {v}" for k, v in assignments)
                args = f"{ctor_args}, " if ctor_args else ""
                replacement = f"CS_new_object({type_name}, {args}{{{kwargs}}})"
            expr = expr[:match.start()] + replacement + expr[i + 1:]

    def _string_interpolation(self, expr: str) -> str:
        """Translates `$"..."` into a Python concatenation.

        An f-string is the obvious target, but it cannot express a nested interpolation: a `$` string
        inside a `{...}` hole needs its quotes escaped, and before Python 3.12 an f-string expression
        part may not contain a backslash — so `$"{(c ? "" : $" -> {x}")}"` is unrepresentable. A
        concatenation has no quoting rules of its own, so nesting works at any depth.
        """
        out: list[str] = []
        i = 0
        while i < len(expr):
            if expr.startswith('$"', i) or expr.startswith('$@"', i):
                i = expr.index('"', i) + 1
                chunks: list[str] = []
                literal: list[str] = []

                def flush():
                    if literal:
                        chunks.append('"' + "".join(literal) + '"')
                        literal.clear()

                while i < len(expr) and expr[i] != '"':
                    if expr[i] == "{":
                        depth = 1
                        j = i + 1
                        while j < len(expr) and depth:
                            if expr[j] == "{":
                                depth += 1
                            elif expr[j] == "}":
                                depth -= 1
                            j += 1
                        flush()
                        chunks.append(f"CS_to_string({self._expr(expr[i + 1:j - 1])})")
                        i = j
                        continue
                    if expr[i] == "\\":
                        literal.append(expr[i:i + 2])
                        i += 2
                        continue
                    literal.append(expr[i])
                    i += 1
                flush()
                i += 1
                if not chunks:
                    out.append('""')
                elif len(chunks) == 1:
                    out.append(chunks[0])
                else:
                    out.append("(" + " + ".join(chunks) + ")")
                continue
            out.append(expr[i])
            i += 1
        return "".join(out)

    def _generics(self, expr: str) -> str:
        # A fully-qualified name (`new System.Collections.Generic.Dictionary<K,V>`) must lose its
        # namespace too, or the emitted Python names a type that does not exist.
        expr = re.sub(r"\b(?:System\.Collections\.Generic\.)?Dictionary\s*<[^<>]*>", "dict", expr)
        expr = re.sub(r"\b(?:System\.Collections\.Generic\.)?(?:List|IList)\s*<[^<>]*>", "list", expr)
        expr = re.sub(r"\b(?:System\.Collections\.Generic\.)?(?:HashSet|ISet)\s*<[^<>]*>", "set", expr)
        expr = re.sub(r"\bIReadOnly(?:List|Collection|Dictionary)\s*<[^<>]*>", "list", expr)
        expr = re.sub(r"\b(?:List|HashSet|Queue|Stack)\s*<[^<>]*>", "list", expr)
        # `KeyValuePair<K, V>` is a two-field record: a NamedTuple keeps `.Key` / `.Value`.
        expr = re.sub(r"\bnew\s+KeyValuePair\s*<[^<>]*>\s*\(", "CS_pair(", expr)
        expr = re.sub(r"\bKeyValuePair\s*<[^<>]*>", "CS_pair_type", expr)
        return expr

    def _switch_expression(self, expr: str) -> str:
        marker = re.search(r"\bswitch\s*\{", expr)
        if not marker:
            return expr
        # Subject is everything before `switch` at the same nesting level.
        brace = expr.index("{", marker.start())
        depth = 0
        i = brace
        while i < len(expr):
            if expr[i] == "{":
                depth += 1
            elif expr[i] == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        subject = expr[:marker.start()].strip()
        subject_expr = self._expr(subject) if subject else "None"
        arms_text = expr[brace + 1:i]
        arms = split_top_level(arms_text, ",")

        parsed = []
        for arm in arms:
            arm = arm.strip()
            if not arm or "=>" not in arm:
                continue
            pattern, value = arm.split("=>", 1)
            parsed.append((pattern.strip(), self._expr(value.strip())))

        # Build a nested conditional expression, defaulting to the `_` arm or None.
        result = "None"
        for pattern, value in reversed(parsed):
            if pattern == "_":
                result = value
                continue
            pattern = pattern.replace("_", "_")
            if " or " in pattern:
                options = ", ".join(p.strip() for p in pattern.split(" or "))
                result = f"({value} if {subject_expr} in ({options}) else {result})"
                continue
            if pattern.endswith("when"):
                continue
            result = f"({value} if {subject_expr} == {pattern} else {result})"
        prefix = expr[:marker.start()].rstrip()
        if prefix.endswith(("=>", "(", ",", "=", "return")):
            return prefix + ("" if prefix.endswith("(") else " ") + result + expr[i + 1:]
        if not prefix:
            return result + expr[i + 1:]
        # A bare identifier before `switch` means this is a switch *statement* head
        # (`x switch { ... }` only appears as an expression), so drop the stray subject.
        return result + expr[i + 1:]

    def _enum_member(self, expr: str) -> str:
        return expr


def check_supported(source: str) -> list[str]:
    """Reports unsupported constructs so the harness can mark a test [UnityOnly]."""
    issues = []
    for token, reason in (
        ("switch (", "switch statement"),
        ("yield return", "coroutine"),
        ("async ", "async method"),
        ("await ", "await"),
        ("delegate", "delegate"),
        ("unsafe", "unsafe block"),
        ("fixed (", "fixed pointer"),
        ("stackalloc", "stackalloc"),
        ("lock (", "lock"),
        ("IEnumerator", "coroutine type"),
        ("operator implicit", "user-defined conversion"),
    ):
        if token in source:
            issues.append(reason)
    return issues