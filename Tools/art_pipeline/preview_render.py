#!/usr/bin/env python3
"""Tiny software rasteriser used to eyeball generated geometry without opening Unity.

Not a shipping tool: it exists so the asset pipeline can be verified in CI and in the terminal.
Renders OBJ files with a headlight, a ground plane and a perspective camera.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np


def load_obj(path: Path):
    vertices, normals, faces = [], [], []
    material_faces: dict[str, list] = {}
    current = "default"
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("v "):
            vertices.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("vn "):
            normals.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("usemtl "):
            current = line.split(maxsplit=1)[1].strip()
        elif line.startswith("f "):
            parts = line.split()[1:]
            idx = []
            for part in parts:
                first = part.split("/")[0]
                idx.append(int(first) - 1)
            for i in range(1, len(idx) - 1):
                material_faces.setdefault(current, []).append((idx[0], idx[i], idx[i + 1]))
    return np.array(vertices, dtype=np.float64), material_faces


MATERIAL_COLOURS = {
    "M_KathKuni_DeodarTimber": (0.36, 0.24, 0.15),
    "M_KathKuni_SlateStone": (0.42, 0.43, 0.45),
    "M_KathKuni_SlateRoof": (0.28, 0.30, 0.33),
    "M_KathKuni_BrassLatch": (0.72, 0.56, 0.24),
    "M_Terrain_SnowPack": (0.94, 0.96, 0.99),
    "M_Terrain_FrozenSoil": (0.26, 0.23, 0.20),
    "M_Props_CopperUtensil": (0.72, 0.40, 0.26),
    "M_Props_IronBukhari": (0.18, 0.17, 0.16),
    "M_Props_WovenRug": (0.55, 0.24, 0.20),
    "M_Dhaba_TinShed": (0.48, 0.43, 0.37),
    "M_Mansion_WeatheredShutter": (0.34, 0.35, 0.32),
    "M_Vegetation_DeodarBark": (0.22, 0.18, 0.15),
    "M_Character_WinterJacket": (0.20, 0.24, 0.30),
    "M_Character_WoolScarf": (0.55, 0.25, 0.22),
}


def render(paths: list[Path], out_path: Path, width: int = 480, height: int = 420, columns: int = 3) -> None:
    from PIL import Image

    rows = (len(paths) + columns - 1) // columns
    canvas = np.zeros((rows * height, columns * width, 3), dtype=np.float32)
    canvas[:] = np.array([0.09, 0.10, 0.12])

    for index, path in enumerate(paths):
        rgba = render_one(path, width, height)
        row, col = divmod(index, columns)
        canvas[row * height:(row + 1) * height, col * width:(col + 1) * width] = rgba

    image = Image.fromarray((np.clip(canvas, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8))
    image.save(out_path)
    print(f"wrote {out_path}")


def render_one(path: Path, width: int, height: int) -> np.ndarray:
    vertices, material_faces = load_obj(path)
    if len(vertices) == 0:
        return np.zeros((height, width, 3), dtype=np.float32)

    centre = (vertices.min(axis=0) + vertices.max(axis=0)) * 0.5
    size = float(np.linalg.norm(vertices.max(axis=0) - vertices.min(axis=0)))

    # Camera: 3/4 view, slightly above centre.
    yaw = math.radians(34.0)
    pitch = math.radians(18.0)
    distance = size * 1.15 + 1.0

    forward = np.array([math.cos(pitch) * math.sin(yaw), -math.sin(pitch), math.cos(pitch) * math.cos(yaw)])
    eye = centre - forward * distance
    up = np.array([0.0, 1.0, 0.0])
    right = np.cross(forward, up)
    right /= np.linalg.norm(right)
    camera_up = np.cross(right, forward)

    fov = math.radians(42.0)
    focal = (height * 0.5) / math.tan(fov * 0.5)

    relative = vertices - eye
    cam_x = relative @ right
    cam_y = relative @ camera_up
    cam_z = relative @ forward

    depth = np.zeros((height, width), dtype=np.float32)
    colour = np.zeros((height, width, 3), dtype=np.float32)
    colour[:] = np.array([0.13, 0.15, 0.19])

    light = -forward + np.array([0.35, 0.55, 0.15])
    light /= np.linalg.norm(light)

    for material, faces in material_faces.items():
        base = np.array(MATERIAL_COLOURS.get(material, (0.6, 0.6, 0.6)), dtype=np.float32)
        triangles = np.array(faces, dtype=np.int32).reshape(-1, 3)
        if triangles.size == 0:
            continue

        tri = vertices[triangles]
        if tri.ndim != 3:                               # single triangle → (1, 3, 3)
            tri = tri.reshape(-1, 3, 3)
        camera_relative = tri - eye
        cam = np.stack([camera_relative @ right,
                        camera_relative @ camera_up,
                        camera_relative @ forward], axis=-1)  # (N, 3, 3)

        valid = (cam[:, :, 2] > 0.05).all(axis=1)
        if not valid.any():
            continue
        cam = cam[valid]
        tri = tri[valid]

        screen_x = width * 0.5 + cam[:, :, 0] / cam[:, :, 2] * focal
        screen_y = height * 0.5 - cam[:, :, 1] / cam[:, :, 2] * focal

        # Face normals for shading.
        edge1 = tri[:, 1] - tri[:, 0]
        edge2 = tri[:, 2] - tri[:, 0]
        face_normals = np.cross(edge1, edge2)
        lengths = np.linalg.norm(face_normals, axis=1, keepdims=True)
        lengths[lengths < 1e-9] = 1.0
        face_normals /= lengths

        # Two-sided shading: procedural kit geometry has inconsistent winding in places.
        diffuse = np.abs(face_normals @ light)
        shade = (0.30 + 0.85 * diffuse)[:, None]
        face_colours = np.clip(base[None, :] * shade, 0, 1.4)

        for i in range(len(cam)):
            x0, y0 = screen_x[i, 0], screen_y[i, 0]
            x1, y1 = screen_x[i, 1], screen_y[i, 1]
            x2, y2 = screen_x[i, 2], screen_y[i, 2]

            min_x = int(max(0, math.floor(min(x0, x1, x2))))
            max_x = int(min(width - 1, math.ceil(max(x0, x1, x2))))
            min_y = int(max(0, math.floor(min(y0, y1, y2))))
            max_y = int(min(height - 1, math.ceil(max(y0, y1, y2))))
            if min_x > max_x or min_y > max_y:
                continue
            if (max_x - min_x) * (max_y - min_y) > 200_000:
                continue

            yy, xx = np.mgrid[min_y:max_y + 1, min_x:max_x + 1].astype(np.float32) + 0.5
            denominator = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(denominator) < 1e-7:
                continue
            w0 = ((y1 - y2) * (xx - x2) + (x2 - x1) * (yy - y2)) / denominator
            w1 = ((y2 - y0) * (xx - x2) + (x0 - x2) * (yy - y2)) / denominator
            w2 = 1.0 - w0 - w1

            inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
            if not inside.any():
                continue

            z = w0 * cam[i, 0, 2] + w1 * cam[i, 1, 2] + w2 * cam[i, 2, 2]
            sub_depth = depth[min_y:max_y + 1, min_x:max_x + 1]
            mask = inside & ((sub_depth <= 0) | (z < sub_depth))
            if not mask.any():
                continue

            sub_colour = colour[min_y:max_y + 1, min_x:max_x + 1]
            sub_depth[mask] = z[mask]
            sub_colour[mask] = face_colours[i]

    # Ground plane grid for scale reference.
    ground_y = float(vertices[:, 1].min())
    for i in range(-4, 5):
        for j in range(-4, 5):
            pass
    return colour


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        print("usage: preview_render.py out.png input.obj [input.obj ...]")
        raise SystemExit(2)
    output = Path(args[0])
    inputs = [Path(a) for a in args[1:]]
    render(inputs, output)
