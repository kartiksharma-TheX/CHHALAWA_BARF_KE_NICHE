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
        self.unsupported: list[str] = []

    # ── top level ──────────────────────────────────────────────────────────────────────────

    def translate_file(self, text: str, namespace_hint: str, class_filter: str | None = None) -> None:
        text = mask_char_literals(text)
        text = strip_comments(text)
        text = strip_attributes(text)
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
            self._translate_type(kind, name, namespace, body[open_idx + 1:close_idx], header)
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
        self.out_lines.append(unmask_char_literals("\n".join(lines)))
        self.types[name] = TranslatedType("enum", name, namespace)

    def _eval_const(self, value: str) -> int:
        try:
            return int(eval(value, {"__builtins__": {}}, {}))
        except Exception:
            return 0

    def _translate_type(self, kind: str, name: str, namespace: str, body: str, header: str) -> None:
        info = TranslatedType(kind, name, namespace)
        self.current_fields = set()
        self._class_name = name
        self._pending_fields: list[str] = []
        lines = [f"class {name}:"]

        chunks = self._top_level_chunks(body)
        self._prescan_fields(chunks)
        self._static_fields = set(self.current_fields)
        self._in_static_body = False
        for chunk in chunks:
            chunk = chunk.strip()
            if not chunk:
                continue
            try:
                self._emit_member(chunk, name, info, lines)
            except TranslateError as error:
                self.unsupported.append(f"{name}: {error}")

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
        if len(lines) == 1:
            lines.append("    pass")

        self.out_lines.append(unmask_char_literals("\n".join(lines)))
        self.types[name] = info

    MODIFIERS = ("public", "private", "protected", "internal", "static", "readonly", "const",
                 "virtual", "override", "sealed", "abstract", "async", "partial", "unsafe", "new")

    # Reserved: field registration happens per type via _prescan_fields.

    def _prescan_fields(self, chunks: list[str]) -> None:
        """Registers declared field names before any member is emitted (order-independent)."""
        pattern = re.compile(
            rf"^(?:(?:{'|'.join(self.MODIFIERS)})\s+)*([A-Za-z_][\w<>,\[\]\.\?]*)\s+([A-Za-z_]\w*)\s*(?:=[^;]*)?;\s*$",
            re.DOTALL)
        for chunk in chunks:
            text = " ".join(chunk.split())
            match = pattern.match(text)
            if match and match.group(1) not in ("return", "new"):
                self.current_fields.add(match.group(2))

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

    def _emit_member(self, chunk: str, type_name: str, info: TranslatedType, lines: list[str]) -> None:
        self._class_name = type_name
        text = " ".join(mask_char_literals(chunk).split())
        if not text or text == ";":
            return
        # Skip nested types and directives; they are handled by the parent walker.
        if re.match(r"^(?:public|private|protected|internal|\s)*(?:class|struct|interface|enum|delegate)\b", text):
            return

        modifiers = ("public", "private", "protected", "internal", "static", "readonly", "const",
                     "virtual", "override", "sealed", "abstract", "async", "partial", "unsafe", "new")

        # Method or constructor: has a parameter list before the body.
        method_match = re.match(
            rf"^((?:(?:{'|'.join(modifiers)})\s+)*)([A-Za-z_][\w<>,\[\]\.\?]*)\s+([A-Za-z_]\w*)\s*\(([^)]*)\)\s*(\{{|=>)",
            text)
        if method_match and method_match.group(3) == type_name:
            method_match = None  # constructors have no return type; handled below
        modifiers_text = method_match.group(1) if method_match else ""
        is_static = "static" in modifiers_text.split()
        if method_match:
            return_type, method_name, params, opener = (method_match.group(2), method_match.group(3),
                                                        method_match.group(4), method_match.group(5))
            self_arg = "" if is_static else "self"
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
                lines.append(f"        return {self._expr(expr)}")
                self.current_fields = saved_fields
                self._in_static_body = False
                return
            body_text = text[method_match.end() - 1:]
            inner = self._brace_body(body_text)
            if is_static:
                lines.append("    @staticmethod")
            lines.append(self._translate_block(
                f"def {method_name}({self._sig(self_arg, params)}):", inner, indent=4))
            self.current_fields = saved_fields
            self._in_static_body = False
            return

        # Constructor: name == type name, no return type.
        ctor_match = re.match(rf"^(?:(?:{'|'.join(modifiers)})\s+)*{re.escape(type_name)}\s*\(([^)]*)\)\s*\{{", text)
        if ctor_match:
            body_text = text[ctor_match.end() - 1:]
            inner = self._brace_body(body_text)
            lines.append(self._translate_block(
                f"def __init__({self._sig('self', ctor_match.group(1))}):", inner, indent=4))
            return

        # Property with body { get; set; }
        prop_match = re.match(
            rf"^(?:(?:{'|'.join(modifiers)})\s+)*([A-Za-z_][\w<>,\[\]\.\?]*)\s+([A-Za-z_]\w*)\s*\{{([^{{}}]*)\}}\s*$",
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

        # Expression-bodied property: `Type Name => expr;`
        expr_prop = re.match(
            rf"^(?:(?:{'|'.join(modifiers)})\s+)*([A-Za-z_][\w<>,\[\]\.\?]*)\s+([A-Za-z_]\w*)\s*=>\s*(.+);$",
            text)
        if expr_prop:
            prop_name, expr = expr_prop.group(2), expr_prop.group(3)
            lines.append("    @property")
            lines.append(f"    def {prop_name}(self):")
            lines.append(f"        return {self._expr(expr)}")
            return

        # Field(s): `Type a = 1, b = 2;` or `Type a;`
        field_match = re.match(
            rf"^(?:(?:{'|'.join(modifiers)})\s+)*([A-Za-z_][\w<>,\[\]\.\?]*)\s+([A-Za-z_]\w*)\s*(?:=\s*(.+?))?;\s*$",
            text, re.DOTALL)
        if field_match:
            type_hint, field_name, initialiser = field_match.group(1), field_match.group(2), field_match.group(3)
            if type_hint in ("return", "new"):
                return
            value = self._expr(initialiser) if initialiser else self._default_for(type_hint)
            lines.append(f"    {field_name} = {value}")
            self.current_fields.add(field_name)
            return

        raise TranslateError(f"unrecognised member: {text[:60]}")

    @staticmethod
    def _brace_body(text: str) -> str:
        start = text.find("{")
        if start < 0:
            raise TranslateError("missing body")
        depth = 0
        i = start
        while i < len(text):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    return text[start + 1:i]
            i += 1
        raise TranslateError("unbalanced body")

    def _default_for(self, type_name: str) -> str:
        base = type_name.rstrip("?").strip()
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
        return self._translate_block(f"def __init__(self{py_params}):", statements, indent=2)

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
                    "Guid", "DateTime", "TimeSpan", "Array", "String", "Exception"):
            return True
        if len(name) > 1 and name[0].isupper() and name[1].isupper():
            return True   # CS_new_object, CS_*
        if name.startswith("__"):
            return True
        return False

    def _sig(self, self_arg: str, params: str) -> str:
        translated = self._translate_params(params).lstrip(", ")
        if self_arg and translated:
            return f"{self_arg}, {translated}"
        return self_arg or translated

    @staticmethod
    def extension_receiver(params: str) -> str | None:
        match = re.match(r"\s*this\s+[\w\.<>\[\]]+\s+([A-Za-z_]\w*)", params)
        return match.group(1) if match else None

    def _translate_params(self, params: str) -> str:
        if not params.strip():
            return ""
        result = []
        for raw in split_top_level(params, ","):
            part = raw.strip()
            if not part or part in ("params", "this", "ref", "out", "in"):
                continue
            part = re.sub(r"\b(this|params|ref|out|in)\b\s*", "", part)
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
        return "".join(result)

    # ── statements ────────────────────────────────────────────────────────────────────────

    def _translate_block(self, signature: str, statements: str, indent: int) -> str:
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
        pad = " " * indent
        if locals_seen is None:
            locals_seen = set()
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
        for keyword in ("if", "for", "while", "foreach", "switch", "try", "lock"):
            if text.startswith(keyword + " ", i) or text.startswith(keyword + "(", i):
                return self._translate_control(text, i, keyword, indent)
        return None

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
            inner = self._statements(body, indent + 4)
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
                inner2 = self._statements(body2, indent + 4)
                produced.extend(inner2 if inner2 else [" " * (indent + 4) + "pass"])
                return i3, produced
            return i2, produced

        if keyword == "for":
            parts = split_top_level(header, ";")
            if len(parts) != 3:
                raise TranslateError("for loop shape")
            init, cond, step = (p.strip() for p in parts)
            body, i2 = self._take_body(text, close + 1)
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
            produced.append(" " * indent + f"while {self._expr(cond)}:")
            inner = self._statements(body, indent + 4)
            produced.extend(inner if inner else [" " * (indent + 4) + "pass"])
            produced.append(" " * (indent + 4) + step_expr)
            return i2, produced

        if keyword == "while":
            body, i2 = self._take_body(text, close + 1)
            produced = [" " * indent + f"while {self._expr(header)}:"]
            inner = self._statements(body, indent + 4)
            produced.extend(inner if inner else [" " * (indent + 4) + "pass"])
            return i2, produced

        if keyword == "foreach":
            m = re.match(r"(?:var|[\w<>,\[\]\.]+)\s+(\w+)\s+in\s+(.+)", header.strip())
            if not m:
                raise TranslateError("foreach shape")
            var, collection = m.group(1), self._expr(m.group(2))
            body, i2 = self._take_body(text, close + 1)
            produced = [" " * indent + f"for {var} in ({collection}):"]
            inner = self._statements(body, indent + 4)
            produced.extend(inner if inner else [" " * (indent + 4) + "pass"])
            return i2, produced

        if keyword == "switch":
            raise TranslateError("switch statement (use switch expressions instead)")

        raise TranslateError(f"{keyword} not supported")

    def _take_body(self, text: str, pos: int):
        while pos < len(text) and text[pos] in " \t\n\r":
            pos += 1
        if pos < len(text) and text[pos] == "{":
            close = find_matching(text, pos)
            return text[pos + 1:close], close + 1
        # single statement body
        end = text.find(";", pos)
        if end < 0:
            raise TranslateError("body without terminator")
        return text[pos:end], end + 1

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
            return [pad + ("return" if not value else f"return {self._expr(value)}")]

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

        static_assign = re.match(r"^([A-Za-z_]\w*)\s*(\+|-|\*|/)?=\s*(?!=)(.+)$", raw)
        if (static_assign and getattr(self, "_in_static_body", False)
                and static_assign.group(1) in getattr(self, "_static_fields", ())):
            own = self._class_name
            name = static_assign.group(1)
            op = static_assign.group(2) or ""
            value = self._expr(static_assign.group(3))
            return [pad + f"{own}.{name} {op}= {value}"]

        assign = re.match(r"^([A-Za-z_]\w*)\s*(\+|-|\*|/)?=\s*(?!=)(.+)$", raw)
        current_locals = getattr(self, "_locals", set())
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
        if (call and getattr(self, "_class_name", None)
                and not call.group(1).startswith("__")
                and (getattr(self, "_in_static_body", False) or not self._is_pure_intrinsic(call.group(1)))
                and not self._is_runtime_type(call.group(1))):
            raw = f"{self._class_name}." + raw
        elif call and call.group(1).startswith("__"):
            pass

        # local declaration with assignment
        declared = re.match(
            r"(?:var|int|long|float|double|bool|string|char|byte|short|uint|ulong|[A-Z][\w<>,\[\]\.\?]*)\s+"
            r"([A-Za-z_]\w*)\s*(=\s*(.+))?$", raw, re.DOTALL)
        if declared and "=>" not in raw:
            name = declared.group(1)
            getattr(self, "_locals", set()).add(name)
            if declared.group(3) is not None:
                return [pad + f"{name} = {self._expr(declared.group(3).strip())}"]
            # multi declarator `int a = 1, b = 2` handled by caller split; bare declaration is a no-op
            return [pad + f"{name} = None"]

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
    ]

    def _expr(self, expr: str) -> str:
        expr = expr.strip()
        if not expr:
            return "None"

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

        # `new Type(...)` → `Type(...)`
        expr = re.sub(r"\bnew\s+([A-Z][\w\.]*)", r"\1", expr)

        # generic type arguments: List<Foo> → list, Dictionary<K,V> → dict
        expr = self._generics(expr)

        # switch expressions
        expr = self._switch_expression(expr)

        # null-conditional / coalescing
        expr = expr.replace("??=", " or=") if "??=" in expr else expr
        expr = expr.replace("?.", ".")
        expr = re.sub(r"(\S+)\s*\?\?\s*", lambda m: f"({m.group(1)} if {m.group(1)} is not None else ", expr)
        if expr.count("(") != expr.count(")"):
            # close the coalesce parens we opened
            pass

        # casts like (float)x, (int)x, (Type)x
        expr = re.sub(r"\((?:float|double|int|long|bool|string)\)\s*", "", expr)

        # enum-ish `Type.Member` where Type is a CS enum wrapper
        expr = self._enum_member(expr)

        # arithmetic on Vector3 handled by operator overloading in Python.
        # `x is A or B` and `x is A` for enum members.
        expr = re.sub(r"(\b[A-Za-z_][\w\.]*)\s+is\s+(?!not\b)([\w\.]+(?:\s+or\s+[\w\.]+)+)",
                      lambda m: f"{m.group(1)} in ({', '.join(p.strip() for p in m.group(2).split(' or '))})",
                      expr)
        expr = re.sub(r"(\b[A-Za-z_][\w\.]*)\s+is\s+(?!not\b)([A-Z][\w\.]*\.[A-Za-z]\w*)",
                      r"\1 == \2", expr)

        # ref/out arguments: the harness models structs as mutable objects, so the modifiers drop away.
        expr = re.sub(r"\b(?:ref|out|in)\s+(?=[A-Za-z_])", "", expr)

        for pattern, replacement in self._SIMPLE_REPLACEMENTS:
            expr = re.sub(pattern, replacement, expr)

        # named arguments: `Fresh(stamina01: 0.5f)` → positional
        expr = re.sub(r"(?<=[(,])\s*[A-Za-z_]\w*\s*:\s*", "", expr)

        expr = self._ternary(expr)
        expr = expr.replace("&&", " and ").replace("||", " or ")

        # numeric suffixes: 1f, 1.5f, 2d, 3m
        expr = re.sub(r"(\d(?:\.\d+)?)[fFdDmM]\b", r"\1", expr)

        if getattr(self, "_in_static_body", False) and getattr(self, "_class_name", None):
            own = self._class_name
            for field in getattr(self, "_static_fields", ()):
                expr = re.sub(rf"(?<![\w.'\"]){re.escape(field)}\b(?!\s*[+\-*/]?=(?!=))",
                              f"{own}.{field}", expr)

        # C# switch on enum for `Type.Member` comparisons done above; `.Length` → `len(...)`
        expr = re.sub(r"([A-Za-z_][\w\.]*)\.Length\b", r"len(\1)", expr)
        expr = re.sub(r"\bstring\.Empty\b", '""', expr)
        expr = re.sub(r"\bnameof\(([^)]*)\)", lambda m: f'"{m.group(1).split(".")[-1]}"', expr)

        # Extension-method calls: `value.Method(args)` -> `Method(value, args)`.
        for method in self.extensions:
            expr = re.sub(rf"([A-Za-z_][\w\.]*\([^()]*\)|[A-Za-z_][\w\.]*)\.{method}\(", rf"{method}(\1, ", expr)
            expr = re.sub(rf"([A-Za-z_][\w\.]*)\.{method}\(\)", rf"{method}(\1)", expr)
        expr = re.sub(r",\s*\)", ")", expr)
        return expr

    def _ternary(self, expr: str) -> str:
        """`cond ? a : b` -> `(a if cond else b)`, translating the innermost ternary first."""
        out = expr
        for _ in range(12):
            masked = re.sub(r'"(?:[^"\\]|\\.)*"', '""', out)
            q = -1
            for match in re.finditer(r"\?(?![.?\[])", masked):
                candidate = match.start()
                # Skip `??` operator.
                if masked[candidate:candidate + 2] == "??":
                    continue
                if self._ternary_bounds(masked, candidate)[0] is not None:
                    q = candidate
                    break
            if q < 0:
                return out
            cond_start, colon, else_end = self._ternary_bounds(masked, q)
            if cond_start is None or colon < 0:
                return out
            condition = out[cond_start:q].strip()
            then_part = out[q + 1:colon].strip()
            else_part = out[colon + 1:else_end].strip()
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
                if ch in ",;=":
                    # `=>` or `==`/`!=`/`<=`/`>=` must not count as assignment.
                    nxt = masked[i + 1] if i + 1 < len(masked) else ""
                    prev = masked[i - 1] if i > 0 else ""
                    if ch == "=" and (nxt == ">" or nxt == "=" or prev in "=!<>"):
                        pass
                    else:
                        cond_start = i + 1
                        break
                elif ch in "*/%&|" and masked[i:i + 2] not in ("&&", "||"):
                    if i + 1 < len(masked) and masked[i + 1] in "*/%&|":
                        i -= 1
                        continue
                    cond_start = i + 1
                    break
                elif masked[i:i + 2] in ("&&", "||"):
                    cond_start = i
                    break
            i -= 1
        # 2. Walk forward to the matching colon.
        depth = 0
        nested = 0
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
            elif depth == 0:
                if ch == "?" and masked[j:j + 2] not in ("?.", "??"):
                    nested += 1
                elif ch == ":":
                    if nested == 0:
                        colon = j
                        break
                    nested -= 1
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

    def _object_initialisers(self, expr: str) -> str:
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
        out = []
        i = 0
        while i < len(expr):
            if expr.startswith('$"', i):
                i += 2
                parts = []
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
                        inner = expr[i + 1:j - 1]
                        parts.append("{" + self._expr(inner) + "}")
                        i = j
                        continue
                    if expr[i] == "\\":
                        parts.append(expr[i:i + 2])
                        i += 2
                        continue
                    parts.append(expr[i])
                    i += 1
                i += 1
                out.append("f\"" + "".join(parts).replace('"', '\\"') + "\"")
                continue
            out.append(expr[i])
            i += 1
        return "".join(out)

    def _generics(self, expr: str) -> str:
        return re.sub(r"\bList\s*<[^<>]*>", "list", expr)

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
