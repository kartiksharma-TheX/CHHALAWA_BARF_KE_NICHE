"""Deterministic procedural noise used by the material generator.

Pure numpy, no external deps. Every generator is seeded, so re-running the pipeline produces
byte-identical textures and Unity's asset database stays stable.
"""
from __future__ import annotations

import numpy as np


def seeded_rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def value_noise(width: int, height: int, frequency: int, rng: np.random.Generator) -> np.ndarray:
    """Bilinear-interpolated value noise in [0, 1]."""
    fy = max(2, int(frequency))
    fx = max(2, int(frequency * width / height))
    lattice = rng.random((fy + 1, fx + 1)).astype(np.float32)

    ys = np.linspace(0, fy, height, endpoint=False, dtype=np.float32)
    xs = np.linspace(0, fx, width, endpoint=False, dtype=np.float32)
    y0 = np.floor(ys).astype(np.int32)
    x0 = np.floor(xs).astype(np.int32)
    ty = (ys - y0)[:, None]
    tx = (xs - x0)[None, :]

    # Smoothstep interpolation removes the grid-aligned artefacts of linear value noise.
    sy = ty * ty * (3.0 - 2.0 * ty)
    sx = tx * tx * (3.0 - 2.0 * tx)

    a = lattice[np.ix_(y0, x0)]
    b = lattice[np.ix_(y0, x0 + 1)]
    c = lattice[np.ix_(y0 + 1, x0)]
    d = lattice[np.ix_(y0 + 1, x0 + 1)]
    top = a * (1 - sx) + b * sx
    bottom = c * (1 - sx) + d * sx
    return top * (1 - sy) + bottom * sy


def fbm(width: int, height: int, octaves: int, base_frequency: int, rng: np.random.Generator,
        persistence: float = 0.5, lacunarity: float = 2.0) -> np.ndarray:
    """Fractal Brownian motion, normalised to [0, 1]."""
    total = np.zeros((height, width), dtype=np.float32)
    amplitude = 1.0
    frequency = base_frequency
    norm = 0.0
    for _ in range(octaves):
        total += value_noise(width, height, int(max(2, frequency)), rng) * amplitude
        norm += amplitude
        amplitude *= persistence
        frequency *= lacunarity
    return np.clip(total / max(norm, 1e-6), 0.0, 1.0)


def ridged(width: int, height: int, octaves: int, base_frequency: int, rng: np.random.Generator) -> np.ndarray:
    """Ridged multifractal — good for stone crevices and bark grooves."""
    total = np.zeros((height, width), dtype=np.float32)
    amplitude = 1.0
    frequency = base_frequency
    norm = 0.0
    for _ in range(octaves):
        layer = value_noise(width, height, int(max(2, frequency)), rng)
        total += (1.0 - np.abs(layer * 2.0 - 1.0)) * amplitude
        norm += amplitude
        amplitude *= 0.55
        frequency *= 2.1
    return np.clip(total / max(norm, 1e-6), 0.0, 1.0)


def von_koch_snow_accumulation(height: np.ndarray, bias: float = 0.55) -> np.ndarray:
    """Snow settles on upward faces: a cheap normal-Y proxy from the vertical gradient."""
    gy, gx = np.gradient(height)
    slope = np.sqrt(gx * gx + gy * gy)
    up = np.clip(1.0 - slope * 6.0, 0.0, 1.0)
    return np.clip(up * (1.0 - bias) + bias * 0.35, 0.0, 1.0)


def normal_from_height(height: np.ndarray, strength: float = 2.0) -> np.ndarray:
    """Tangent-space normal map (OpenGL/+Y) from a height field."""
    gy, gx = np.gradient(height.astype(np.float32))
    nx = -gx * strength
    ny = -gy * strength
    nz = np.ones_like(height)
    length = np.sqrt(nx * nx + ny * ny + nz * nz)
    nx /= length
    ny /= length
    nz /= length
    normal = np.stack([(nx * 0.5 + 0.5), (ny * 0.5 + 0.5), (nz * 0.5 + 0.5)], axis=-1)
    return np.clip(normal, 0.0, 1.0)


def wood_grain(width: int, height: int, rng: np.random.Generator, rings: int = 26) -> np.ndarray:
    """Deodar grain: long straight fibres plus growth rings, no tiling seam in X."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    warp = fbm(width, height, 4, 3, rng) * 5.0
    ring = np.sin((xx / width * rings * np.pi * 2.0) + warp * 2.0) * 0.5 + 0.5
    fibre = fbm(width, height, 5, 48, rng)
    grain = np.clip(ring * 0.62 + fibre * 0.5, 0.0, 1.0)
    return grain


def stone_blocks(width: int, height: int, rng: np.random.Generator,
                 rows: int = 9, cols: int = 6) -> tuple[np.ndarray, np.ndarray]:
    """Returns (height field, per-block id) for dressed Kath-Kuni slate/stone courses."""
    height_field = fbm(width, height, 5, 10, rng) * 0.35
    block_id = np.zeros((height, width), dtype=np.float32)

    row_h = height // rows
    for row in range(rows):
        block_w = width // cols
        offset = int((row % 2) * block_w * 0.5)
        ys = int(row * row_h)
        ye = int(min(height, (row + 1) * row_h))
        for col in range(cols + 1):
            xs = int((col * block_w + offset) % width)
            xe = int(((col + 1) * block_w + offset) % width)
            if xe <= xs:
                xe = width
            mortar = max(1, int(min(width, height) * 0.0035))
            inner_y0, inner_y1 = min(ye, ys + mortar), max(ys, ye - mortar)
            inner_x0, inner_x1 = min(xe, xs + mortar), max(xs, xe - mortar)
            if inner_y1 <= inner_y0 or inner_x1 <= inner_x0:
                continue
            block_height = height_field[inner_y0:inner_y1, inner_x0:inner_x1]
            height_field[inner_y0:inner_y1, inner_x0:inner_x1] = 0.55 + block_height * 0.45
            block_id[inner_y0:inner_y1, inner_x0:inner_x1] = (row * 31 + col) % 17 / 17.0

    # Recessed mortar joints.
    height_field = np.clip(height_field - 0.25, 0.0, 1.0)
    return height_field, block_id


def lerp_color(a: tuple[float, float, float], b: tuple[float, float, float], t: np.ndarray) -> np.ndarray:
    t = t[..., None]
    av = np.array(a, dtype=np.float32)
    bv = np.array(b, dtype=np.float32)
    return av * (1.0 - t) + bv * t


def slope_shade(height: np.ndarray, light: tuple[float, float] = (-0.6, -0.8), strength: float = 6.0) -> np.ndarray:
    """Directional shading from a height field.

    Multiplying albedo by this makes procedural surfaces read as three-dimensional in the albedo
    preview and in-engine at distance, before the normal map contributes.
    """
    gy, gx = np.gradient(height.astype(np.float32))
    lambert = gx * light[0] + gy * light[1]
    shade = 1.0 + lambert * strength
    return np.clip(shade, 0.45, 1.55)
