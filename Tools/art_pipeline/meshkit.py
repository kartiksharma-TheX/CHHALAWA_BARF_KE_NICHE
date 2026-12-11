"""Procedural mesh construction helpers.

Every mesh in the vertical slice is built from authored profiles (extrusions, lathes, swept boxes)
rather than raw primitives, so silhouettes read as real objects: tapered bus bodies with window
cut-outs, round logs with chamfered Kath-Kuni joints, deodar trunks with tiered branch whorls.

Conventions:
  * Y up, metres, right-handed (Unity).
  * Counter-clockwise winding when viewed from outside → outward-facing normals under Unity's
    clockwise-front-face convention.
  * UVs in metres × texel scale so tiling is consistent across assets of different size.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


def _normalize(v: np.ndarray) -> np.ndarray:
    length = np.linalg.norm(v)
    return v / length if length > 1e-9 else v


@dataclass
class MeshBuilder:
    """Accumulates vertices/indices/uvs for one submesh group."""

    vertices: list = field(default_factory=list)
    normals: list = field(default_factory=list)
    uvs: list = field(default_factory=list)
    colors: list = field(default_factory=list)
    triangles: list = field(default_factory=list)
    tangents: list = field(default_factory=list)

    def add_vertex(self, position, normal, uv, color=(1.0, 1.0, 1.0, 1.0)) -> int:
        index = len(self.vertices)
        self.vertices.append(tuple(float(c) for c in position))
        self.normals.append(tuple(float(c) for c in normal))
        self.uvs.append(tuple(float(c) for c in uv))
        self.colors.append(tuple(float(c) for c in color))
        return index

    def add_triangle(self, a: int, b: int, c: int) -> None:
        self.triangles.append((a, b, c))

    def add_quad(self, a: int, b: int, c: int, d: int) -> None:
        # Quad split along the shorter diagonal to reduce sliver triangles.
        va, vb, vc, vd = (np.array(self.vertices[i]) for i in (a, b, c, d))
        if np.linalg.norm(va - vc) <= np.linalg.norm(vb - vd):
            self.triangles.extend(((a, b, c), (a, c, d)))
        else:
            self.triangles.extend(((a, b, d), (b, c, d)))

    def _tangent_for(self, index: int) -> tuple[float, float, float, float]:
        n = np.array(self.normals[index])
        up = np.array([0.0, 1.0, 0.0])
        if abs(float(np.dot(n, up))) > 0.95:
            up = np.array([1.0, 0.0, 0.0])
        t = _normalize(np.cross(up, n))
        return (float(t[0]), float(t[1]), float(t[2]), 1.0)

    def finalize(self) -> dict:
        self.tangents = [self._tangent_for(i) for i in range(len(self.vertices))]
        return {
            "vertices": self.vertices,
            "normals": self.normals,
            "uvs": self.uvs,
            "colors": self.colors,
            "tangents": self.tangents,
            "triangles": self.triangles,
        }

    # ── Primitive builders ──────────────────────────────────────────────────────────────────

    def box(self, center, size, uv_scale: float = 1.0, color=(1, 1, 1, 1), skip_faces: str = "") -> None:
        cx, cy, cz = center
        sx, sy, sz = (s * 0.5 for s in size)
        corners = {
            "nbl": (cx - sx, cy - sy, cz - sz), "nbr": (cx + sx, cy - sy, cz - sz),
            "ntl": (cx - sx, cy + sy, cz - sz), "ntr": (cx + sx, cy + sy, cz - sz),
            "fbl": (cx - sx, cy - sy, cz + sz), "fbr": (cx + sx, cy - sy, cz + sz),
            "ftl": (cx - sx, cy + sy, cz + sz), "ftr": (cx + sx, cy + sy, cz + sz),
        }
        faces = [
            ("+z", "fbl", "fbr", "ftr", "ftl", (0, 0, 1)),
            ("-z", "nbr", "nbl", "ntl", "ntr", (0, 0, -1)),
            ("+x", "fbr", "nbr", "ntr", "ftr", (1, 0, 0)),
            ("-x", "nbl", "fbl", "ftl", "ntl", (-1, 0, 0)),
            ("+y", "ftl", "ftr", "ntr", "ntl", (0, 1, 0)),
            ("-y", "nbl", "nbr", "fbr", "fbl", (0, -1, 0)),
        ]
        for name, a, b, c, d, normal in faces:
            if name in skip_faces:
                continue
            w = (size[0] if normal[0] else size[2] if normal[2] else size[0]) * uv_scale
            h = (size[1] if normal[1] else size[2]) * uv_scale
            uv = ((0, 0), (w, 0), (w, h), (0, h))
            indices = [self.add_vertex(corners[k], normal, uv[j], color) for j, k in enumerate((a, b, c, d))]
            self.add_quad(*indices)

    def tapered_box(self, bottom_center, bottom_size, top_size, height, uv_scale: float = 1.0,
                    color=(1, 1, 1, 1), top_offset=(0.0, 0.0)) -> None:
        """Frustum: different bottom/top footprints. Used for bus bodies, chimneys, lamp housings."""
        cx, cy, cz = bottom_center
        bx, bz = bottom_size[0] * 0.5, bottom_size[1] * 0.5
        tx, tz = top_size[0] * 0.5, top_size[1] * 0.5
        ox, oz = top_offset

        bottom = [(cx - bx, cy, cz - bz), (cx + bx, cy, cz - bz), (cx + bx, cy, cz + bz), (cx - bx, cy, cz + bz)]
        top = [(cx - tx + ox, cy + height, cz - tz + oz), (cx + tx + ox, cy + height, cz - tz + oz),
               (cx + tx + ox, cy + height, cz + tz + oz), (cx - tx + ox, cy + height, cz + tz + oz)]

        for i in range(4):
            j = (i + 1) % 4
            face_normal = _normalize(np.cross(np.subtract(bottom[j], bottom[i]), np.subtract(top[i], bottom[i])))
            width = float(np.linalg.norm(np.subtract(bottom[j], bottom[i]))) * uv_scale
            height_uv = height * uv_scale
            uv = ((0, 0), (width, 0), (width, height_uv), (0, height_uv))
            ids = [
                self.add_vertex(bottom[i], face_normal, uv[0], color),
                self.add_vertex(bottom[j], face_normal, uv[1], color),
                self.add_vertex(top[j], face_normal, uv[2], color),
                self.add_vertex(top[i], face_normal, uv[3], color),
            ]
            self.add_quad(*ids)

        top_normal = (0.0, 1.0, 0.0)
        size_uv = (top_size[0] * uv_scale, top_size[1] * uv_scale)
        ids = [
            self.add_vertex(top[0], top_normal, (0, 0), color),
            self.add_vertex(top[3], top_normal, (0, size_uv[1]), color),
            self.add_vertex(top[2], top_normal, (size_uv[0], size_uv[1]), color),
            self.add_vertex(top[1], top_normal, (size_uv[0], 0), color),
        ]
        self.add_quad(*ids)

    def cylinder(self, base_center, radius_bottom: float, radius_top: float, height: float,
                 segments: int = 16, uv_scale: float = 1.0, color=(1, 1, 1, 1), cap: bool = True,
                 taper_bend=(0.0, 0.0)) -> None:
        """Round log / pipe / pot. Segments are authored per asset to keep tri budgets honest."""
        cx, cy, cz = base_center
        bx, bz = taper_bend
        circumference = 2.0 * math.pi * max(radius_bottom, radius_top) * uv_scale
        height_uv = height * uv_scale

        for s in range(segments):
            a0 = 2.0 * math.pi * s / segments
            a1 = 2.0 * math.pi * (s + 1) / segments
            p0 = (cx + math.cos(a0) * radius_bottom, cy, cz + math.sin(a0) * radius_bottom)
            p1 = (cx + math.cos(a1) * radius_bottom, cy, cz + math.sin(a1) * radius_bottom)
            t0 = (cx + bx + math.cos(a0) * radius_top, cy + height, cz + bz + math.sin(a0) * radius_top)
            t1 = (cx + bx + math.cos(a1) * radius_top, cy + height, cz + bz + math.sin(a1) * radius_top)

            n0 = _normalize(np.array([math.cos(a0), 0.0, math.sin(a0)]))
            n1 = _normalize(np.array([math.cos(a1), 0.0, math.sin(a1)]))
            u0 = circumference * s / segments
            u1 = circumference * (s + 1) / segments

            i0 = self.add_vertex(p0, n0, (u0, 0), color)
            i1 = self.add_vertex(p1, n1, (u1, 0), color)
            i2 = self.add_vertex(t1, n1, (u1, height_uv), color)
            i3 = self.add_vertex(t0, n0, (u0, height_uv), color)
            self.add_quad(i0, i1, i2, i3)

        if not cap:
            return

        for radius, y, normal in ((radius_bottom, cy, (0, -1, 0)), (radius_top, cy + height, (0, 1, 0))):
            center_index = self.add_vertex((cx + (bx if normal[1] > 0 else 0), y, cz + (bz if normal[1] > 0 else 0)),
                                           normal, (0.5, 0.5), color)
            ring = []
            for s in range(segments):
                a = 2.0 * math.pi * s / segments
                ring.append(self.add_vertex(
                    (cx + (bx if normal[1] > 0 else 0) + math.cos(a) * radius, y,
                     cz + (bz if normal[1] > 0 else 0) + math.sin(a) * radius),
                    normal,
                    (0.5 + math.cos(a) * 0.5, 0.5 + math.sin(a) * 0.5),
                    color))
            for s in range(segments):
                nxt = (s + 1) % segments
                if normal[1] > 0:
                    self.add_triangle(center_index, ring[s], ring[nxt])
                else:
                    self.add_triangle(center_index, ring[nxt], ring[s])

    def lathe(self, profile: list[tuple[float, float]], segments: int = 20,
              uv_scale: float = 1.0, color=(1, 1, 1, 1)) -> None:
        """Revolve a (radius, height) profile — copper pots, cups, brass lamps, stove pipes."""
        for s in range(segments):
            a0 = 2.0 * math.pi * s / segments
            a1 = 2.0 * math.pi * (s + 1) / segments
            for p in range(len(profile) - 1):
                r0, h0 = profile[p]
                r1, h1 = profile[p + 1]
                # Profile normal from the segment direction.
                dr, dh = r1 - r0, h1 - h0
                n0 = _normalize(np.array([dh, -dr, 0.0]))
                p00 = (math.cos(a0) * r0, h0, math.sin(a0) * r0)
                p10 = (math.cos(a1) * r0, h0, math.sin(a1) * r0)
                p11 = (math.cos(a1) * r1, h1, math.sin(a1) * r1)
                p01 = (math.cos(a0) * r1, h1, math.sin(a0) * r1)
                u0 = s / segments * uv_scale * 2.0 * math.pi * max(0.05, r0)
                u1 = (s + 1) / segments * uv_scale * 2.0 * math.pi * max(0.05, r1)
                v0 = h0 * uv_scale
                v1 = h1 * uv_scale
                n0w = _normalize(np.array([n0[0] * math.cos(a0), n0[1], n0[0] * math.sin(a0)]))
                n1w = _normalize(np.array([n0[0] * math.cos(a1), n0[1], n0[0] * math.sin(a1)]))
                i0 = self.add_vertex(p00, n0w, (u0, v0), color)
                i1 = self.add_vertex(p10, n1w, (u1, v0), color)
                i2 = self.add_vertex(p11, n1w, (u1, v1), color)
                i3 = self.add_vertex(p01, n0w, (u0, v1), color)
                self.add_quad(i0, i1, i2, i3)

    def extruded_profile(self, profile_xz: list[tuple[float, float]], height: float,
                         uv_scale: float = 1.0, color=(1, 1, 1, 1), cap_top: bool = True) -> None:
        """Extrude a convex 2D outline upward — foundations, stone plinths, snow banks, ridges."""
        count = len(profile_xz)
        for s in range(count):
            x0, z0 = profile_xz[s]
            x1, z1 = profile_xz[(s + 1) % count]
            edge = _normalize(np.array([z1 - z0, 0.0, -(x1 - x0)]))
            width = float(np.linalg.norm(np.array([x1 - x0, 0, z1 - z0]))) * uv_scale
            uv = ((0, 0), (width, 0), (width, height * uv_scale), (0, height * uv_scale))
            ids = [
                self.add_vertex((x0, 0, z0), edge, uv[0], color),
                self.add_vertex((x1, 0, z1), edge, uv[1], color),
                self.add_vertex((x1, height, z1), edge, uv[2], color),
                self.add_vertex((x0, height, z0), edge, uv[3], color),
            ]
            self.add_quad(*ids)

        if not cap_top:
            return

        # Fan triangulation of the (convex) cap.
        center_x = sum(p[0] for p in profile_xz) / count
        center_z = sum(p[1] for p in profile_xz) / count
        center = self.add_vertex((center_x, height, center_z), (0, 1, 0), (center_x * uv_scale, center_z * uv_scale), color)
        ring = [self.add_vertex((x, height, z), (0, 1, 0), (x * uv_scale, z * uv_scale), color) for x, z in profile_xz]
        for s in range(count):
            self.add_triangle(center, ring[s], ring[(s + 1) % count])

    def merge(self, other: "MeshBuilder") -> None:
        offset = len(self.vertices)
        self.vertices.extend(other.vertices)
        self.normals.extend(other.normals)
        self.uvs.extend(other.uvs)
        self.colors.extend(other.colors)
        self.triangles.extend((a + offset, b + offset, c + offset) for a, b, c in other.triangles)

    def translated(self, offset) -> "MeshBuilder":
        result = MeshBuilder()
        result.merge(self)
        result.vertices = [tuple(np.add(v, offset)) for v in result.vertices]
        return result

    def rotated_y(self, radians: float) -> "MeshBuilder":
        cos_a, sin_a = math.cos(radians), math.sin(radians)
        result = MeshBuilder()
        result.merge(self)
        result.vertices = [(v[0] * cos_a + v[2] * sin_a, v[1], -v[0] * sin_a + v[2] * cos_a) for v in result.vertices]
        result.normals = [(n[0] * cos_a + n[2] * sin_a, n[1], -n[0] * sin_a + n[2] * cos_a) for n in result.normals]
        return result

    def tube_along(self, points: list[tuple[float, float, float]], radius: float, segments: int = 8,
                   color=(1, 1, 1, 1)) -> None:
        """Sweep a circle along a polyline — cables, mauli threads, wires, pipes, ropes."""
        rings = []
        for i, point in enumerate(points):
            if i == 0:
                tangent = _normalize(np.subtract(points[1], points[0]))
            elif i == len(points) - 1:
                tangent = _normalize(np.subtract(points[-1], points[-2]))
            else:
                tangent = _normalize(np.add(_normalize(np.subtract(point, points[i - 1])),
                                            _normalize(np.subtract(points[i + 1], point))))
            up = np.array([0.0, 1.0, 0.0])
            if abs(float(np.dot(tangent, up))) > 0.95:
                up = np.array([1.0, 0.0, 0.0])
            side = _normalize(np.cross(tangent, up))
            up2 = _normalize(np.cross(side, tangent))

            ring = []
            for s in range(segments):
                a = 2.0 * math.pi * s / segments
                direction = side * math.cos(a) + up2 * math.sin(a)
                position = np.array(point) + direction * radius
                ring.append(self.add_vertex(position, direction, (s / segments, i * 0.25), color))
            rings.append(ring)

        for i in range(len(rings) - 1):
            for s in range(segments):
                nxt = (s + 1) % segments
                self.add_quad(rings[i][s], rings[i][nxt], rings[i + 1][nxt], rings[i + 1][s])

    def sloped_slab(self, width: float, ridge_y: float, eave_y: float, ridge_z: float, eave_z: float,
                    thickness: float, uv_scale: float = 1.0, color=(1, 1, 1, 1), overhang_x: float = 0.0) -> None:
        """A solid roof/wall slab spanning from a ridge line to an eave line.

        Built directly from the four sloping corners rather than by rotating a box, so the slab
        always meets the ridge exactly and never floats above the walls.
        """
        half_w = width * 0.5 + overhang_x
        ridge = [(-half_w, ridge_y, ridge_z), (half_w, ridge_y, ridge_z)]
        eave = [(-half_w, eave_y, eave_z), (half_w, eave_y, eave_z)]
        down = (0.0, -thickness, 0.0)

        def p(base, offset):
            return (base[0] + offset[0], base[1] + offset[1], base[2] + offset[2])

        a = ridge[0]
        b = ridge[1]
        c = eave[1]
        d = eave[0]
        a2, b2, c2, d2 = p(a, down), p(b, down), p(c, down), p(d, down)

        slope = np.subtract(c, a)
        span = float(np.linalg.norm(slope))
        normal = _normalize(np.cross(np.subtract(b, a), slope))
        if normal[1] < 0:
            normal = -normal

        # Top surface.
        uv_w = width * uv_scale
        uv_h = span * uv_scale
        i0 = self.add_vertex(a, normal, (0, 0), color)
        i1 = self.add_vertex(b, normal, (uv_w, 0), color)
        i2 = self.add_vertex(c, normal, (uv_w, uv_h), color)
        i3 = self.add_vertex(d, normal, (0, uv_h), color)
        self.add_quad(i0, i1, i2, i3)

        # Underside (facing down) — visible from inside the structure.
        down_normal = (0.0, -1.0, 0.0)
        j0 = self.add_vertex(a2, down_normal, (0, 0), color)
        j1 = self.add_vertex(d2, down_normal, (0, uv_w), color)
        j2 = self.add_vertex(c2, down_normal, (uv_h, uv_w), color)
        j3 = self.add_vertex(b2, down_normal, (uv_h, 0), color)
        self.add_quad(j0, j1, j2, j3)

        # Eave edge (thickness face).
        eave_normal = _normalize((0.0, slope[2] * -1.0, abs(slope[1]) if slope[1] else 1.0))
        k0 = self.add_vertex(d, eave_normal, (0, 0), color)
        k1 = self.add_vertex(c, eave_normal, (uv_w, 0), color)
        k2 = self.add_vertex(c2, eave_normal, (uv_w, thickness * uv_scale), color)
        k3 = self.add_vertex(d2, eave_normal, (0, thickness * uv_scale), color)
        self.add_quad(k0, k1, k2, k3)

        # Gable ends.
        for sign, face_x in ((-1, -half_w), (1, half_w)):
            gnormal = (float(sign), 0.0, 0.0)
            verts = [(face_x, ridge_y, ridge_z), (face_x, eave_y, eave_z),
                     (face_x, eave_y - thickness, eave_z), (face_x, ridge_y - thickness, ridge_z)]
            ids = [self.add_vertex(v, gnormal, (0, 0), color) for v in verts]
            self.add_quad(*ids)

    def needle_pad(self, center, radius_x: float, radius_z: float, height: float, sides: int = 7,
                   uv_scale: float = 1.0, color=(1, 1, 1, 1), droop: float = 0.35) -> None:
        """A drooping conifer needle clump: flattened dome with a rim that hangs below the apex.

        Reads as deodar foliage at distance far better than a box or a cylinder.
        """
        cx, cy, cz = center
        apex = (cx, cy + height, cz)
        rim = []
        for s in range(sides):
            angle = 2.0 * math.pi * s / sides
            # Rim points sag toward the tip side (positive X) by `droop`.
            sag = height * droop * (0.5 + 0.5 * math.cos(angle))
            rim.append((cx + math.cos(angle) * radius_x, cy - sag, cz + math.sin(angle) * radius_z))

        for s in range(sides):
            a = rim[s]
            b = rim[(s + 1) % sides]
            normal = _normalize(np.cross(np.subtract(b, apex), np.subtract(a, apex)))
            if normal[1] < 0:
                normal = -normal
            ids = [
                self.add_vertex(apex, normal, (0.5, 1.0), color),
                self.add_vertex(a, normal, (0.0, 0.0) if s == 0 else (s / sides, 0.0), color),
                self.add_vertex(b, normal, ((s + 1) / sides, 0.0), color),
            ]
            self.add_triangle(*ids)

        # Underside fan so the pad is watertight from below.
        center_index = self.add_vertex((cx, cy, cz), (0.0, -1.0, 0.0), (0.5, 0.5), color)
        ring = [self.add_vertex(p, (0.0, -1.0, 0.0), (0.5, 0.5), color) for p in rim]
        for s in range(sides):
            self.add_triangle(center_index, ring[(s + 1) % sides], ring[s])
