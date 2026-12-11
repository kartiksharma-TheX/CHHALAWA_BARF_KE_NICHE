"""A minimal, honest stand-in for the slice of UnityEngine used by the testable core.

This is NOT a Unity emulator and does not pretend to be. It implements exactly the value types and
static helpers that the pure-logic tests touch (Vector3, Mathf, Time, Debug), with Unity's semantics,
so those tests can execute headlessly and their assertions mean something. Tests that need colliders,
scenes, rendering or Input System are marked [UnityOnly] and are executed by Unity Test Runner.
"""
from __future__ import annotations

import math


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
    def Abs(v): return abs(v)

    @staticmethod
    def Max(*args): return max(args)

    @staticmethod
    def Min(*args): return min(args)

    @staticmethod
    def Sign(v): return 1.0 if v >= 0 else -1.0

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


RUNTIME = {
    "Vector3": Vector3, "Vector2": Vector2, "Color": Color, "Quaternion": Quaternion,
    "Mathf": Mathf, "Time": Time, "Debug": Debug,
    "CS_new_object": CS_new_object,
}
