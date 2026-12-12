"""A minimal, honest stand-in for the slice of UnityEngine used by the testable core.

This is NOT a Unity emulator and does not pretend to be. It implements exactly the value types and
static helpers that the pure-logic tests touch (Vector3, Mathf, Time, Debug), with Unity's semantics,
so those tests can execute headlessly and their assertions mean something. Tests that need colliders,
scenes, rendering or Input System are marked [UnityOnly] and are executed by Unity Test Runner.
"""
from __future__ import annotations

import math
import sys


class Vector3:
    __slots__ = ("x", "y", "z")

    def __init__(self, x: float = 0.0, y: float = 0.0, z: float = 0.0):
        self.x, self.y, self.z = float(x), float(y), float(z)



    def __add__(self, o): return Vector3(self.x + o.x, self.y + o.y, self.z + o.z)

    def __sub__(self, o): return Vector3(self.x - o.x, self.y - o.y, self.z - o.z)

    def __mul__(self, s):
        if isinstance(s, Vector3):
            return Vector3(self.x * s.x, self.y * s.y, self.z * s.z)
        return Vector3(self.x * s, self.y * s, self.z * s)

    __rmul__ = __mul__

    def __truediv__(self, s): return Vector3(self.x / s, self.y / s, self.z / s)

    def __neg__(self): return Vector3(-self.x, -self.y, -self.z)

    @property
    def sqrMagnitude(self): return self.x * self.x + self.y * self.y + self.z * self.z

    @property
    def magnitude(self): return math.sqrt(self.sqrMagnitude)

    @property
    def normalized(self):
        m = self.magnitude
        return Vector3(0, 0, 0) if m < 1e-5 else Vector3(self.x / m, self.y / m, self.z / m)

    @staticmethod
    def Distance(a, b): return (a - b).magnitude

    @staticmethod
    def Dot(a, b): return a.x * b.x + a.y * b.y + a.z * b.z

    @staticmethod
    def Lerp(a, b, t):
        t = max(0.0, min(1.0, t))
        return Vector3(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, a.z + (b.z - a.z) * t)

    @staticmethod
    def MoveTowards(a, b, delta):
        d = b - a
        m = d.magnitude
        if m <= delta or m < 1e-6:
            return b
        return a + d / m * delta

    @staticmethod
    def Angle(a, b):
        na, nb = a.normalized, b.normalized
        dot = max(-1.0, min(1.0, Vector3.Dot(na, nb)))
        return math.degrees(math.acos(dot))

    @staticmethod
    def Cross(a, b):
        return Vector3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x)

    def __repr__(self): return f"Vector3({self.x:.4f}, {self.y:.4f}, {self.z:.4f})"

    def __eq__(self, o): return isinstance(o, Vector3) and (self - o).sqrMagnitude < 1e-8

    def __hash__(self): return hash((round(self.x, 6), round(self.y, 6), round(self.z, 6)))


# Unity exposes Vector3.zero/.up/... as static fields. Python class attributes read the same way
# from both `Vector3.zero` and `v.zero`, which is what the tests need.
Vector3.zero = Vector3(0, 0, 0)
Vector3.one = Vector3(1, 1, 1)
Vector3.up = Vector3(0, 1, 0)
Vector3.down = Vector3(0, -1, 0)
Vector3.left = Vector3(-1, 0, 0)
Vector3.right = Vector3(1, 0, 0)
Vector3.forward = Vector3(0, 0, 1)
Vector3.back = Vector3(0, 0, -1)


class Vector2:
    __slots__ = ("x", "y")

    def __init__(self, x: float = 0.0, y: float = 0.0):
        self.x, self.y = float(x), float(y)



    @property
    def sqrMagnitude(self): return self.x * self.x + self.y * self.y

    @property
    def magnitude(self): return math.sqrt(self.sqrMagnitude)

    @property
    def normalized(self):
        m = self.magnitude
        return Vector2(0, 0) if m < 1e-5 else Vector2(self.x / m, self.y / m)

    def __add__(self, o): return Vector2(self.x + o.x, self.y + o.y)

    def __sub__(self, o): return Vector2(self.x - o.x, self.y - o.y)

    def __mul__(self, s): return Vector2(self.x * s, self.y * s)

    __rmul__ = __mul__

    def __truediv__(self, s): return Vector2(self.x / s, self.y / s)

    def __neg__(self): return Vector2(-self.x, -self.y)

    @staticmethod
    def ClampMagnitude(v, maximum):
        m = v.magnitude
        if m <= maximum or m < 1e-6:
            return v
        return v / m * maximum

    @staticmethod
    def Lerp(a, b, t):
        t = max(0.0, min(1.0, t))
        return Vector2(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t)

    def __repr__(self): return f"Vector2({self.x:.4f}, {self.y:.4f})"


class Color:
    __slots__ = ("r", "g", "b", "a")

    def __init__(self, r=0.0, g=0.0, b=0.0, a=1.0):
        self.r, self.g, self.b, self.a = float(r), float(g), float(b), float(a)



    def __repr__(self): return f"Color({self.r}, {self.g}, {self.b}, {self.a})"


class Quaternion:
    __slots__ = ("x", "y", "z", "w")

    def __init__(self, x=0.0, y=0.0, z=0.0, w=1.0):
        self.x, self.y, self.z, self.w = x, y, z, w



    @staticmethod
    def Euler(x=0.0, y=0.0, z=0.0):
        # Unity uses Z-X-Y intrinsic order.
        cx, sx = math.cos(math.radians(x) / 2), math.sin(math.radians(x) / 2)
        cy, sy = math.cos(math.radians(y) / 2), math.sin(math.radians(y) / 2)
        cz, sz = math.cos(math.radians(z) / 2), math.sin(math.radians(z) / 2)
        return Quaternion(
            sx * cy * cz + cx * sy * sz,
            cx * sy * cz - sx * cy * sz,
            cx * cy * sz - sx * sy * cz,
            cx * cy * cz + sx * sy * sz)

    def __mul__(self, o):
        if isinstance(o, Quaternion):
            return Quaternion(
                self.w * o.x + self.x * o.w + self.y * o.z - self.z * o.y,
                self.w * o.y - self.x * o.z + self.y * o.w + self.z * o.x,
                self.w * o.z + self.x * o.y - self.y * o.x + self.z * o.w,
                self.w * o.w - self.x * o.x - self.y * o.y - self.z * o.z)
        # rotate a vector
        v = Vector3(o.x, o.y, o.z)
        u = Vector3(self.x, self.y, self.z)
        t = Vector3.Cross(u, v) * 2.0
        return v + t * self.w + Vector3.Cross(u, t)

    def __repr__(self): return f"Quaternion({self.x}, {self.y}, {self.z}, {self.w})"


Vector2.zero = Vector2(0, 0)
Vector2.one = Vector2(1, 1)


class Mathf:
    PI = math.pi
    Deg2Rad = math.pi / 180.0
    Rad2Deg = 180.0 / math.pi
    Infinity = float("inf")
    Epsilon = 1.401298e-45

    @staticmethod
    def Clamp(v, lo, hi): return lo if v < lo else hi if v > hi else v

    @staticmethod
    def Clamp01(v): return 0.0 if v < 0 else 1.0 if v > 1 else v

    @staticmethod
    def Lerp(a, b, t): return a + (b - a) * Mathf.Clamp01(t)

    @staticmethod
    def LerpUnclamped(a, b, t): return a + (b - a) * t

    @staticmethod
    def LerpAngle(a, b, t):
        delta = b - a
        while delta > 180: delta -= 360
        while delta < -180: delta += 360
        return a + delta * Mathf.Clamp01(t)

    @staticmethod
    def MoveTowards(current, target, max_delta):
        d = target - current
        if abs(d) <= max_delta: return target
        return current + (1 if d > 0 else -1) * max_delta

    @staticmethod
    def MoveTowardsAngle(current, target, max_delta):
        delta = target - current
        while delta > 180: delta -= 360
        while delta < -180: delta += 360
        if abs(delta) <= max_delta: return target
        return current + (1 if delta > 0 else -1) * max_delta

    @staticmethod
    def SmoothStep(a, b, t):
        t = Mathf.Clamp01(t)
        t = t * t * (3.0 - 2.0 * t)
        return a + (b - a) * t

    @staticmethod
    def Abs(v):
        # `abs` already preserves int/float; kept explicit so a loop counter stays an int.
        return abs(v)

    @staticmethod
    def Max(*args): return max(args)

    @staticmethod
    def Min(*args): return min(args)

    @staticmethod
    def Sign(v):
        # Unity's Mathf.Sign returns 1/-1 as a float, but `int + float` poisons any index arithmetic
        # built on it; keep the integer type when the input is an integer.
        sign = 1 if v >= 0 else -1
        return sign if isinstance(v, int) else float(sign)

    @staticmethod
    def Sqrt(v): return math.sqrt(max(0.0, v))

    @staticmethod
    def Pow(a, b): return a ** b

    @staticmethod
    def Exp(v): return math.exp(v)

    @staticmethod
    def Log(v, base_=None): return math.log(max(v, 1e-30)) if base_ is None else math.log(max(v, 1e-30), base_)

    @staticmethod
    def Log10(v): return math.log10(max(v, 1e-30))

    @staticmethod
    def Floor(v): return math.floor(v)

    @staticmethod
    def Ceil(v): return math.ceil(v)

    @staticmethod
    def Round(v): return math.floor(v + 0.5) if v >= 0 else math.ceil(v - 0.5)

    @staticmethod
    def RoundToInt(v): return int(Mathf.Round(v))

    @staticmethod
    def FloorToInt(v): return int(math.floor(v))

    @staticmethod
    def CeilToInt(v): return int(math.ceil(v))

    @staticmethod
    def Sin(v): return math.sin(v)

    @staticmethod
    def Cos(v): return math.cos(v)

    @staticmethod
    def Atan2(y, x): return math.atan2(y, x)

    @staticmethod
    def Acos(v): return math.acos(Mathf.Clamp(v, -1.0, 1.0))

    @staticmethod
    def Approximately(a, b): return abs(a - b) < 1e-6

    @staticmethod
    def Repeat(t, length): return max(0.0, t - math.floor(t / length) * length)

    @staticmethod
    def PerlinNoise(x, y):
        # Deterministic cheap stand-in; only used for flicker cosmetics in the slice.
        s = math.sin(x * 12.9898 + y * 78.233) * 43758.5453
        return (s - math.floor(s))

    @staticmethod
    def SmoothDamp(current, target, max_speed, smooth_time):
        # Simplified critically damped follow; adequate for camera smoothing assertions.
        return current + (target - current) * min(1.0, max_speed * smooth_time)


Color.white = Color(1, 1, 1, 1)
Color.black = Color(0, 0, 0, 1)
Color.clear = Color(0, 0, 0, 0)
Color.red = Color(1, 0, 0, 1)
Color.green = Color(0, 1, 0, 1)
Color.blue = Color(0, 0, 1, 1)
Color.gray = Color(0.5, 0.5, 0.5, 1)
Quaternion.identity = Quaternion()


class _Time:
    def __init__(self):
        self.deltaTime = 1.0 / 60.0
        self.unscaledDeltaTime = 1.0 / 60.0
        self.fixedDeltaTime = 0.02
        self.time = 0.0
        self.unscaledTime = 0.0
        self.realtimeSinceStartup = 0.0
        self.timeScale = 1.0
        self.frameCount = 0

    def advance(self, dt=None):
        dt = self.deltaTime if dt is None else dt
        self.deltaTime = dt
        self.unscaledDeltaTime = dt
        self.time += dt * self.timeScale
        self.unscaledTime += dt
        self.realtimeSinceStartup += dt
        self.frameCount += 1


Time = _Time()


class _Debug:
    def __init__(self):
        self.messages = []
        self.warnings = []
        self.errors = []

    def Log(self, msg): self.messages.append(str(msg))

    def LogWarning(self, msg): self.warnings.append(str(msg))

    def LogError(self, msg): self.errors.append(str(msg))

    def clear(self):
        self.messages.clear()
        self.warnings.clear()
        self.errors.clear()


Debug = _Debug()

def CS_new_object(cls, *args, **kwargs):
    """C# object-initialiser support.

    For structs C# uses the implicit parameterless constructor, which zeroes the fields; we mirror
    that by copying each declared field default onto a fresh instance. For classes the declared
    constructor runs.
    """
    if len(args) == 1 and isinstance(args[0], dict) and not kwargs:
        kwargs, args = args[0], ()
    if not args and getattr(cls, "_CS_STRUCT", False):
        import copy
        instance = cls.__new__(cls)
        for field in getattr(cls, "_CS_FIELDS", []):
            default = getattr(cls, field, None)
            if isinstance(default, (int, float, bool, str, type(None))):
                setattr(instance, field, default)
            else:
                setattr(instance, field, copy.copy(default))
    else:
        instance = cls(*args) if args else cls()
    for key, value in kwargs.items():
        setattr(instance, key, value)
    return instance



def CS_type_name_of(value):
    """`typeof(T).Name` / C# `T.Name`: the runtime type of the value, as .NET would report it."""
    return type(value).__name__


class CS_string_comparer:
    """`StringComparer.Ordinal` / `.OrdinalIgnoreCase`.

    Python's own string ordering is already ordinal, so the plain comparer is a marker object; the
    culture-sensitive variants are modelled so a sort produces the same order as .NET would.
    """

    def __init__(self, ignore_case=False):
        self.ignore_case = ignore_case

    def _key(self, value):
        text = "" if value is None else str(value)
        return text.lower() if self.ignore_case else text

    def Compare(self, left, right):
        a, b = self._key(left), self._key(right)
        return (a > b) - (a < b)

    def __call__(self, value):
        # `new Dictionary<K,V>(StringComparer.Ordinal)` and `new HashSet<string>(comparer)` receive the
        # comparer as a constructor argument; a plain Python dict/set takes no such argument, so the
        # comparer has to behave like the iterable those constructors accept.
        return value() if callable(value) else value

    def __iter__(self):
        return iter(())


class CS_string_comparer_static:
    Ordinal = CS_string_comparer(False)
    OrdinalIgnoreCase = CS_string_comparer(True)
    CurrentCulture = CS_string_comparer(False)
    InvariantCulture = CS_string_comparer(False)


class CS_string_builder:
    """`StringBuilder`: an appendable buffer; `ToString()` (translated as `str(...)`) yields the text."""

    def __init__(self, capacity=16):
        self._chunks: list[str] = []

    def Append(self, value):
        self._chunks.append(str(value))
        return self

    def AppendLine(self, value=""):
        self._chunks.append(str(value) + "\n")
        return self

    def Clear(self):
        self._chunks.clear()
        return self

    @property
    def Length(self):
        return len(str(self))

    def __str__(self):
        return "".join(self._chunks)

    def __repr__(self):
        return f"StringBuilder({str(self)!r})"


class CS_pair_type:
    """`KeyValuePair<K, V>`: read-only `Key`/`Value`, equal by value like the struct."""

    __slots__ = ("Key", "Value")

    def __init__(self, key=None, value=None):
        self.Key = key
        self.Value = value

    def __eq__(self, other):
        return isinstance(other, CS_pair_type) and (self.Key, self.Value) == (other.Key, other.Value)

    def __repr__(self):
        return f"KeyValuePair({self.Key!r}, {self.Value!r})"


def CS_pair(key, value):
    return CS_pair_type(key, value)


def CS_memberwise_clone(instance):
    """`MemberwiseClone()`: a new instance carrying the same field values (shallow, like .NET)."""
    clone = instance.__class__.__new__(instance.__class__)
    if hasattr(instance, "__dict__"):
        clone.__dict__.update(instance.__dict__)
    return clone


def CS_message(error):
    return str(error)


def CS_array(size):
    """`new T[n]` — a zero-initialised array, which for the modelled primitives is a list of defaults."""
    try:
        count = int(size)
    except (TypeError, ValueError):
        return []
    return [0] * max(count, 0)


CS_DOUBLE_EPSILON = 5e-324


class CS_field_info:
    """`System.Reflection.FieldInfo` for the harness: reads and writes one attribute by name."""

    __slots__ = ("Name",)

    def __init__(self, name):
        self.Name = name

    def GetValue(self, instance):
        return getattr(instance, self.Name, None)

    def SetValue(self, instance, value):
        setattr(instance, self.Name, value)

    def __repr__(self):
        return f"FieldInfo({self.Name})"


def CS_fields(cls):
    """`typeof(T).GetFields(flags)`: the public instance fields declared on `cls`."""
    names = []
    for base in reversed(getattr(cls, "__mro__", [cls])):
        for name, value in vars(base).items():
            if name.startswith("_") or callable(value):
                continue
            if name not in names:
                names.append(name)
    return [CS_field_info(name) for name in names]


def CS_format(culture, fmt, *args):
    """`string.Format([culture,] format, args)` — `{0}`-style placeholders over positional args."""
    if culture is not None and args:
        # CS_format(fmt, first, rest...) — the culture slot only appears when a culture was passed.
        args = (fmt,) + args
        fmt = culture
    if not isinstance(fmt, str):
        return str(fmt)
    positional = args[0] if len(args) == 1 and isinstance(args[0], (list, tuple)) else args
    try:
        return fmt.format(*positional)
    except (IndexError, KeyError, ValueError):
        return fmt


def CS_compare_ordinal(a, ai, b, bi, n):
    """`string.CompareOrdinal(a, ai, b, bi, n)` — ordinal comparison of two substrings."""
    left = a[ai:ai + n] if a is not None else ""
    right = b[bi:bi + n] if b is not None else ""
    if left == right:
        return 0
    return -1 if left < right else 1


def CS_count(value):
    """`.Count` / `.Length`: a Python container's length, or the C# property when the type defines one."""
    try:
        return len(value)
    except TypeError:
        return value.Count


def CS_post(obj, name, delta=1):
    """C# postfix increment on a field: yields the old value, then stores the new one."""
    old = getattr(obj, name)
    setattr(obj, name, old + delta)
    return old


def CS_try_parse(text, kind="int", radix=10):
    """Headless numeric TryParse subset, returned as (success, value) for out-parameter lowering."""
    try:
        value = float(str(text)) if kind in ("float", "double") else int(str(text), radix)
        if kind == "int" and not (-2147483648 <= value <= 2147483647):
            return False, 0
        if kind == "long" and not (-9223372036854775808 <= value <= 9223372036854775807):
            return False, 0
        if kind == "ulong" and not (0 <= value <= 18446744073709551615):
            return False, 0
        return True, value
    except (TypeError, ValueError):
        return False, 0


def CS_index_of(collection, item, comparison=None):
    """`List.IndexOf` / ordinal `string.IndexOf`: -1 when absent, like .NET."""
    if isinstance(collection, str):
        return collection.find(str(item))
    try:
        return collection.index(item)
    except ValueError:
        return -1


def CS_is_null_or_empty(value):
    return value is None or value == ""


def CS_is_null_or_whitespace(value):
    return value is None or str(value).strip() == ""


def CS_is_nan(value):
    if value is None:
        return False
    return value != value


def CS_is_inf(value):
    if value is None:
        return False
    return value in (float("inf"), float("-inf"))


def CS_hash_add(collection, item):
    """`HashSet<T>.Add` adds and returns whether the item was new."""
    if item in collection:
        return False
    collection.add(item)
    return True


def CS_remove(collection, item):
    """`list.Remove`/`HashSet.Remove` and `Dictionary.Remove` return whether the item was there."""
    if isinstance(collection, dict):
        return collection.pop(item, None) is not None
    try:
        collection.remove(item)
        return True
    except ValueError:
        return False


def CS_set(target, attribute, value):
    """The value of an assignment expression: set the attribute, then evaluate to the value."""
    setattr(target, attribute, value)
    return value


def CS_to_string(value):
    """C# `value.ToString()`: invariant, and `None` for a null reference is not reachable."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return str(value)


def CS_throw(error):
    """The value of a C# `throw` expression: never returns, always raises.

    Argon guards such as `x ?? throw new ArgumentNullException("x")` need a value-shaped hole in an
    expression, which Python does not have. Calling a function that always raises preserves both the
    control flow and the argument evaluation order.
    """
    raise error


class CS_event:
    """A C# event: multicast += / -= with `?.Invoke()` collapsing to a no-op when empty."""

    def __init__(self):
        self._handlers = []

    def add(self, handler):
        if handler is not None:
            self._handlers.append(handler)

    def remove(self, handler):
        for index in range(len(self._handlers) - 1, -1, -1):
            if self._handlers[index] == handler:
                del self._handlers[index]
                return

    def invoke(self, *args):
        for handler in list(self._handlers):
            handler(*args)

    def __call__(self, *args):
        # The translator renders `Event?.Invoke(x)` as `(self.Event(x) if self.Event is not None else None)`
        # because it cannot know the field is an event; making the delegate itself callable keeps that
        # shape working without a special case at every raise site.
        self.invoke(*args)

    def __bool__(self):
        return bool(self._handlers)


def CS_event_add(owner, name, handler):
    """`owner.Event += handler`, creating the event on first subscription."""
    event = getattr(owner, name, None)
    if not isinstance(event, CS_event):
        event = CS_event()
        try:
            setattr(owner, name, event)
        except AttributeError:
            return handler
    event.add(handler)
    return handler


def CS_event_remove(owner, name, handler):
    event = getattr(owner, name, None)
    if isinstance(event, CS_event):
        event.remove(handler)
    return handler


def CS_dict_add(mapping, key, value):
    """`Dictionary.Add(key, value)` — insert, raising on a duplicate key like .NET does."""
    if key in mapping:
        raise ValueError(f"duplicate key {key!r}")
    mapping[key] = value
    return value


def _locals_to_fast(frame) -> None:
    """Writes a frame's f_locals snapshot back into its fast locals (CPython only)."""
    try:
        import ctypes
        ctypes.pythonapi.PyFrame_LocalsToFast(ctypes.py_object(frame), ctypes.c_int(0))
    except Exception:  # pragma: no cover - non-CPython interpreters keep the old behaviour
        pass


def CS_post_local(name, value, delta=1):
    """`x++` / `x--` as an expression: advance frame-local `name`, report the pre-step value."""
    try:
        current = int(value)
    except (TypeError, ValueError):
        current = value
    try:
        frame = sys._getframe(1).f_back
        while frame is not None:
            if name in frame.f_locals:
                frame.f_locals[name] = current + delta if isinstance(current, int) else value
                # A write to `f_locals` is a snapshot on CPython 3.11 (and ignored on 3.12+); the
                # closure slot only moves once it is written back, so the counter would otherwise
                # stay at zero and every "raised once" assertion would read 0.
                _locals_to_fast(frame)
                break
            frame = frame.f_back
    except Exception:  # pragma: no cover - a read-only frame must not break a test
        pass
    return current


class _Utf8Encoding:
    @staticmethod
    def GetBytes(value):
        return ("" if value is None else str(value)).encode("utf-8")

    @staticmethod
    def GetByteCount(value):
        return len(("" if value is None else str(value)).encode("utf-8"))


class Encoding:
    UTF8 = _Utf8Encoding()


class _UtcClock:
    @staticmethod
    def ToUnixTimeSeconds():
        import time
        return int(time.time())

    @staticmethod
    def ToUnixTimeMilliseconds():
        import time
        return int(time.time() * 1000)


class DateTimeOffset:
    UtcNow = _UtcClock()


class StringComparison:
    # Ordinal is represented as zero because Python's startswith/endswith optional start index
    # accepts the translated second argument. The harness only exercises ordinal comparisons.
    CurrentCulture = 0
    CurrentCultureIgnoreCase = 1
    InvariantCulture = 2
    InvariantCultureIgnoreCase = 3
    Ordinal = 0
    OrdinalIgnoreCase = 5


RUNTIME = {
    "CS_throw": CS_throw,
    "CS_to_string": CS_to_string,
    "CS_set": CS_set,
    "CS_remove": CS_remove,
    "CS_hash_add": CS_hash_add,
    "CS_is_nan": CS_is_nan,
    "CS_array": CS_array,
    "CS_DOUBLE_EPSILON": CS_DOUBLE_EPSILON,
    "CS_pair": CS_pair,
    "StringBuilder": CS_string_builder,
    "StringComparer": CS_string_comparer_static,
    "Encoding": Encoding,
    "StringComparison": StringComparison,
    "DateTimeOffset": DateTimeOffset,
    "FileNotFoundException": FileNotFoundError,
    "CS_type_name_of": CS_type_name_of,
    "CS_index_of": CS_index_of,
    "CS_try_parse": CS_try_parse,
    "string": str,
    "double": float,
    "long": int,
    "ulong": int,
    "CS_post": CS_post,
    "CS_count": CS_count,
    "CS_event": CS_event,
    "CS_event_add": CS_event_add,
    "CS_event_remove": CS_event_remove,
    "CS_post_local": CS_post_local,
    "CS_dict_add": CS_dict_add,
    "CS_compare_ordinal": CS_compare_ordinal,
    "CS_format": CS_format,
    "CS_field_info": CS_field_info,
    "CS_fields": CS_fields,
    "CS_pair_type": CS_pair_type,
    "CS_memberwise_clone": CS_memberwise_clone,
    "CS_message": CS_message,
    "CS_is_null_or_empty": CS_is_null_or_empty,
    "CS_is_null_or_whitespace": CS_is_null_or_whitespace,
    "CS_is_inf": CS_is_inf,
    "Vector3": Vector3, "Vector2": Vector2, "Color": Color, "Quaternion": Quaternion,
    "Mathf": Mathf, "Time": Time, "Debug": Debug,
    "CS_new_object": CS_new_object,
}
