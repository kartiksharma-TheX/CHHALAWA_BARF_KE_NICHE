"""Authored surface pattern generators for the Kath-Kuni / Himalayan winter material set.

Each generator returns (height, albedo_mix, occlusion) float arrays in [0,1], sized (H, W).
Frequencies are chosen against the shipped texel density (≈2048 px per 2 m) so a 2K map reads as
real material at gameplay distance instead of tiling mush.
"""
from __future__ import annotations

import numpy as np

import noise as nz


def _grid(w: int, h: int) -> tuple[np.ndarray, np.ndarray]:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    return yy / h, xx / w  # both in 0..1


def deodar_timber(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Straight deodar grain: long fibres along U, soft growth rings, saw marks, checks."""
    v, u = _grid(w, h)

    # Domain-warped fibres: low-frequency warp bends the fibre field without looping it.
    warp = nz.fbm(w, h, 4, 3, rng) - 0.5
    fibres = nz.fbm(w, h, 5, 48, rng)
    ring_phase = (u * 46.0 + warp * 1.6) * np.pi * 2.0
    rings = (np.sin(ring_phase) * 0.5 + 0.5) ** 3.0

    # Knots: two authored elliptical knots give the grain somewhere to flow.
    knots = np.zeros((h, w), dtype=np.float32)
    for cx, cy, radius in ((0.28, 0.62, 0.045), (0.74, 0.31, 0.032)):
        distance = np.sqrt(((u - cx) * 1.0) ** 2 + ((v - cy) * 1.6) ** 2)
        knots += np.clip(1.0 - distance / radius, 0.0, 1.0) ** 2

    # Saw marks: faint regular arcs from the pit saw.
    saw = (np.sin(u * 210.0) * 0.5 + 0.5) * 0.06

    height = np.clip(fibres * 0.45 + rings * 0.25 + knots * 0.6 + saw, 0.0, 1.0)
    mix = np.clip(rings * 0.55 + fibres * 0.45 - knots * 0.4, 0.0, 1.0)
    occlusion = np.clip(0.62 + rings * 0.38 - knots * 0.25, 0.0, 1.0)
    return height, mix, occlusion


def slate_stone_courses(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Dressed stone courses with recessed mortar, per-block value variation and lichen."""
    v, u = _grid(w, h)
    rows, cols = 7, 4

    row_f = v * rows
    row = np.floor(row_f).astype(np.int32)
    row_local = row_f - row

    stagger = (row % 2) * (1.0 / cols) * 0.5
    col_f = (u + stagger) * cols
    col = np.floor(col_f).astype(np.int32)
    col_local = col_f - col

    # Mortar band width in UV; thinner vertically than horizontally.
    mortar_v = np.clip(row_local / 0.018, 0, 1) ** 0.5 * np.clip((1.0 - row_local) / 0.018, 0, 1) ** 0.5
    mortar_u = np.clip(col_local / 0.010, 0, 1) ** 0.5 * np.clip((1.0 - col_local) / 0.010, 0, 1) ** 0.5
    mortar = np.clip(np.minimum(mortar_v, mortar_u), 0, 1)

    grain = nz.fbm(w, h, 6, 22, rng)
    chisel = nz.ridged(w, h, 3, 40, rng)
    block_seed = ((row * 37 + col * 11) % 13) / 13.0

    height = np.clip(mortar * (0.72 + grain * 0.2) + chisel * 0.08 * mortar, 0, 1)
    mix = np.clip(grain * 0.6 + block_seed * 0.4, 0, 1)

    lichen = np.clip((nz.fbm(w, h, 4, 9, rng) - 0.58) * 4.0, 0, 1) * mortar
    occlusion = np.clip(0.35 + mortar * 0.65, 0, 1)
    occlusion *= (1.0 - lichen * 0.15)
    return height, mix, occlusion


def slate_roof_tiles(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Overlapping slate tiles: courses of lapped rectangles with irregular wear."""
    v, u = _grid(w, h)
    rows, cols = 6, 8

    row_f = v * rows
    row = np.floor(row_f).astype(np.int32)
    row_local = row_f - row

    tile_overhang = np.clip((1.0 - row_local) / 0.16, 0, 1)  # dark under the lap
    stagger = (row % 2) * (1.0 / cols) * 0.5
    col_f = (u + stagger) * cols
    col_local = col_f - np.floor(col_f)

    gap = np.clip(col_local / 0.02, 0, 1) * np.clip((1.0 - col_local) / 0.02, 0, 1)
    tile_seed = ((row * 19 + np.floor(col_f).astype(np.int32) * 7) % 11) / 11.0

    surface = nz.fbm(w, h, 6, 26, rng)
    moss = np.clip((nz.fbm(w, h, 4, 7, rng) - 0.62) * 5.0, 0, 1) * (1.0 - row_local)

    height = np.clip(gap * (0.45 + row_local * 0.5) + tile_overhang * 0.35 + surface * 0.2, 0, 1)
    mix = np.clip(tile_seed * 0.5 + surface * 0.5 - moss * 0.3, 0, 1)
    albedo_mix = mix

    occlusion = np.clip(0.3 + gap * 0.35 + row_local * 0.45, 0, 1)
    occlusion *= (1.0 - tile_overhang * 0.45)
    return height, albedo_mix, occlusion, moss  # moss returned for a green tint pass


def brushed_metal(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Lathe-turned / brushed metal: fine anisotropy along U, faint dents, patina blotches."""
    v, u = _grid(w, h)
    brush = nz.fbm(w, h, 6, 120, rng)
    dents = nz.fbm(w, h, 4, 6, rng)
    patina = np.clip((nz.fbm(w, h, 5, 11, rng) - 0.52) * 3.2, 0, 1)

    micro = (np.sin(v * 900.0) * 0.5 + 0.5) * 0.05

    height = np.clip(brush * 0.25 + dents * 0.5 + micro, 0, 1)
    mix = np.clip(patina * 0.8 + dents * 0.2, 0, 1)
    occlusion = np.clip(0.85 + brush * 0.15 - patina * 0.12, 0, 1)
    return height, mix, occlusion


def packed_snow(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Wind-packed snow: broad drifts, sastrugi ridges, fine crystalline micro-relief."""
    v, u = _grid(w, h)

    drifts = nz.fbm(w, h, 5, 3, rng, persistence=0.62)
    sastrugi_warp = nz.fbm(w, h, 3, 5, rng) - 0.5
    sastrugi = np.abs(np.sin((u * 5.0 + sastrugi_warp * 1.4) * np.pi)) ** 3.0
    crystal = nz.fbm(w, h, 4, 90, rng)

    height = np.clip(drifts * 0.5 + sastrugi * 0.32 + crystal * 0.18, 0, 1)
    mix = np.clip(0.55 + height * 0.45, 0, 1)
    occlusion = np.ones((h, w), dtype=np.float32)
    return height, mix, occlusion


def frozen_soil(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Frozen Himalayan soil: cracked earth, embedded grit, sparse snow dusting in hollows."""
    v, u = _grid(w, h)
    base = nz.fbm(w, h, 6, 14, rng)
    grit = nz.fbm(w, h, 3, 110, rng)

    # Crack network: ridged noise thresholded, gives thin dark veins.
    cracks = nz.ridged(w, h, 4, 8, rng)
    crack_mask = np.clip((0.52 - cracks) * 5.0, 0, 1)

    height = np.clip(base * 0.6 + grit * 0.25 - crack_mask * 0.25, 0, 1)
    mix = np.clip(base * 0.75 + grit * 0.25, 0, 1)
    occlusion = np.clip(0.55 + base * 0.45 - crack_mask * 0.4, 0, 1)
    return height, mix, occlusion


def kilim_rug(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Hand-woven Himachali wool rug: plain weave, geometric motif bands, warp fringe at edges."""
    v, u = _grid(w, h)

    # Plain weave: warp (U) over weft (V), 24 threads/in at 2K → ~96 cycles.
    warp_thread = (np.sin(u * np.pi * 192.0) * 0.5 + 0.5)
    weft_thread = (np.sin(v * np.pi * 192.0) * 0.5 + 0.5)
    weave_height = (warp_thread * weft_thread)

    # Motif bands: 5 horizontal bands with a diamond lattice inside alternating bands.
    band_f = v * 5.0
    band = np.floor(band_f).astype(np.int32)
    band_local = band_f - band

    diamond_u = np.abs(((u * 8.0) % 1.0) - 0.5) * 2.0
    diamond_v = np.abs(band_local - 0.5) * 2.0
    lattice = np.clip(1.0 - (diamond_u + diamond_v) * 0.9, 0, 1)
    inner = np.clip(1.0 - (np.abs(diamond_u - 0.45) + np.abs(diamond_v - 0.45)) * 2.4, 0, 1)
    motif = np.where(band % 2 == 1, np.maximum(lattice * 0.85, inner), lattice * 0.25).astype(np.float32)

    # Border stripes at the rug edge.
    border = np.clip(1.0 - np.minimum(v, 1.0 - v) / 0.055, 0, 1)

    height = np.clip(weave_height * 0.55 + motif * 0.3 + border * 0.15, 0, 1)
    mix = np.clip(0.25 + motif * 0.55 + border * 0.2, 0, 1)
    occlusion = np.clip(0.55 + weave_height * 0.45, 0, 1)
    return height, mix, occlusion, motif, border


def corrugated_tin(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Corrugated tin sheet: 0.15 m pitch ribs along U, rust blooms, nail lines along V."""
    v, u = _grid(w, h)

    ribs = np.sin(u * 2.0 * np.pi * 9.0) * 0.5 + 0.5
    rib_shade = ribs ** 2.4

    rust = np.clip((nz.fbm(w, h, 5, 10, rng) - 0.45) * 2.6, 0, 1)
    drip = np.clip((nz.fbm(w, h, 4, 3, rng) * 0.7 + (1.0 - v) * 0.5 - 0.55) * 3.0, 0, 1)

    nail_rows = np.zeros((h, w), dtype=np.float32)
    for nx in (0.12, 0.5, 0.88):
        d = np.abs(u - nx)
        nail_rows += np.clip(1.0 - d / 0.012, 0, 1)
    nail_band = np.clip(1.0 - np.abs(v - 0.06) / 0.02, 0, 1) + np.clip(1.0 - np.abs(v - 0.94) / 0.02, 0, 1)

    height = np.clip(rib_shade * 0.8 + rust * 0.2 - drip * 0.1, 0, 1)
    mix = np.clip(rust * 0.8 + drip * 0.5, 0, 1)
    occlusion = np.clip(0.45 + rib_shade * 0.55 - rust * 0.15, 0, 1)
    return height, mix, occlusion, nail_rows * nail_band


def weathered_planks(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vertical shutter boards with gaps, nail heads and silvered weathering."""
    v, u = _grid(w, h)
    boards = 6.0
    board_f = u * boards
    board = np.floor(board_f).astype(np.int32)
    board_local = board_f - board

    gap = np.clip(board_local / 0.012, 0, 1) * np.clip((1.0 - board_local) / 0.012, 0, 1)

    grain = nz.fbm(w, h, 5, 60, rng)
    knots = nz.fbm(w, h, 3, 8, rng)
    board_seed = ((board * 17) % 7) / 7.0

    height = np.clip(gap * (0.5 + grain * 0.4) + grain * 0.15, 0, 1)
    mix = np.clip(board_seed * 0.4 + grain * 0.45 + knots * 0.15, 0, 1)
    occlusion = np.clip(0.25 + gap * 0.75, 0, 1)
    return height, mix, occlusion


def deodar_bark(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Deodar bark: long vertical fibrous plates, deep fissures, orange-brown undertone."""
    v, u = _grid(w, h)

    # Vertical-elongated ridged noise: stretch the sample domain in V before evaluating.
    warp = nz.fbm(w, h, 3, 4, rng) - 0.5
    stretched = nz.ridged(w, h, 5, 14, rng)
    # Fissures run mostly vertically: combine with a U-frequency ridged field.
    vertical = np.abs(np.sin((u * 9.0 + warp * 0.6) * np.pi * 2.0)) ** 2.0
    fissure = np.clip((0.35 - stretched) * 4.0, 0, 1)

    height = np.clip(stretched * 0.55 + vertical * 0.35 + fissure * -0.15 + 0.15, 0, 1)
    mix = np.clip(vertical * 0.6 + stretched * 0.4, 0, 1)
    occlusion = np.clip(0.3 + stretched * 0.7, 0, 1)
    return height, mix, occlusion


def needle_fabric(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Ripstop winter shell: fine twill grid, rip-stop squares, soft fold shading."""
    v, u = _grid(w, h)

    twill = np.sin((u + v) * np.pi * 320.0) * 0.5 + 0.5
    ripstop = (np.abs(np.sin(u * np.pi * 24.0)) > 0.985) | (np.abs(np.sin(v * np.pi * 24.0)) > 0.985)
    folds = nz.fbm(w, h, 4, 5, rng)

    height = np.clip(twill * 0.25 + ripstop.astype(np.float32) * 0.35 + folds * 0.4, 0, 1)
    mix = np.clip(twill * 0.35 + folds * 0.65, 0, 1)
    occlusion = np.clip(0.7 + folds * 0.3, 0, 1)
    return height, mix, occlusion


def knit_wool(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Hand-knit wool: visible V-stitches in staggered rows, fuzzy halo, uneven hand tension."""
    v, u = _grid(w, h)

    rows, cols = 18, 12
    row_f = v * rows
    col_f = u * cols + (np.floor(row_f) % 2) * 0.5
    row_local = row_f - np.floor(row_f)
    col_local = col_f - np.floor(col_f)

    # Each stitch is a soft V: bright at the shoulders, dark at the centre.
    v_shape = np.abs(col_local - 0.5) * 2.0
    stitch = np.clip(1.0 - np.abs(v_shape - (1.0 - row_local)) * 1.6, 0, 1)

    tension = nz.fbm(w, h, 4, 7, rng)
    fuzz = nz.fbm(w, h, 3, 160, rng)

    height = np.clip(stitch * (0.6 + tension * 0.2) + fuzz * 0.2, 0, 1)
    mix = np.clip(stitch * 0.65 + tension * 0.35, 0, 1)
    occlusion = np.clip(0.45 + stitch * 0.55, 0, 1)
    return height, mix, occlusion


def woven_rug(w: int, h: int, rng: np.random.Generator):
    return kilim_rug(w, h, rng)


def plain_noise(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    height = nz.fbm(w, h, 5, 8, rng)
    return height, height, np.clip(0.6 + height * 0.4, 0, 1)


def deodar_needles(w: int, h: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Deodar needle cluster: dense fine linear needles radiating from twigs, blue-green."""
    v, u = _grid(w, h)

    # Needle direction field: two rotated high-frequency gratings crossed.
    grating_a = np.abs(np.sin((u * 0.92 + v * 0.38) * np.pi * 190.0))
    grating_b = np.abs(np.sin((u * -0.34 + v * 0.94) * np.pi * 190.0))
    needles = np.maximum(grating_a, grating_b) ** 3.0

    twigs = nz.ridged(w, h, 4, 12, rng)
    twig_mask = np.clip((twigs - 0.55) * 3.0, 0, 1)

    cluster = nz.fbm(w, h, 4, 16, rng)
    height = np.clip(needles * 0.5 + twig_mask * 0.35 + cluster * 0.15, 0, 1)
    mix = np.clip(needles * 0.45 + cluster * 0.55, 0, 1)
    occlusion = np.clip(0.35 + needles * 0.65, 0, 1)
    return height, mix, occlusion
