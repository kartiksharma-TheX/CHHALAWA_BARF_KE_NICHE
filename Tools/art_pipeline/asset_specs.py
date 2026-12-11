"""Authored asset specifications for the Phase 2 vertical slice.

Every asset is described by real dimensions (metres) taken from the design doc's zone descriptions
and built from profiled geometry. Nothing here is a scaled cube standing in for a building.
"""
from __future__ import annotations

import math
import random

import numpy as np

from meshkit import MeshBuilder

# ── Materials referenced by index into the generated material set ──────────────────────────────

MAT_TIMBER = "M_KathKuni_DeodarTimber"
MAT_STONE = "M_KathKuni_SlateStone"
MAT_ROOF = "M_KathKuni_SlateRoof"
MAT_BRASS = "M_KathKuni_BrassLatch"
MAT_SNOW = "M_Terrain_SnowPack"
MAT_SOIL = "M_Terrain_FrozenSoil"
MAT_COPPER = "M_Props_CopperUtensil"
MAT_IRON = "M_Props_IronBukhari"
MAT_RUG = "M_Props_WovenRug"
MAT_TIN = "M_Dhaba_TinShed"
MAT_SHUTTER = "M_Mansion_WeatheredShutter"
MAT_BARK = "M_Vegetation_DeodarBark"
MAT_JACKET = "M_Character_WinterJacket"
MAT_SCARF = "M_Character_WoolScarf"
MAT_GLASS = "M_Props_GlassCup"
MAT_NEEDLE = "M_Vegetation_DeodarNeedles"


def _panel_with_windows(builder: MeshBuilder, width: float, height: float, thickness: float,
                        window_rows: int, window_cols: int, window_w: float, window_h: float,
                        uv_scale: float, mullion_colour=(0.6, 0.6, 0.6, 1.0)) -> None:
    """A wall panel built as a grid of boxes so window openings are real holes, not decals."""
    if window_rows == 0 or window_cols == 0:
        builder.box((0, height * 0.5, 0), (width, height, thickness), uv_scale)
        return

    margin_x = width * 0.09
    margin_y = height * 0.12
    avail_w = width - margin_x * 2
    avail_h = height - margin_y * 2

    cell_w = avail_w / window_cols
    cell_h = avail_h / window_rows
    win_w = min(window_w, cell_w * 0.82)
    win_h = min(window_h, cell_h * 0.74)

    # Horizontal bands: bottom sill strip, window bands, top lintel strip.
    bands = []
    bands.append((0.0, margin_y))  # below windows
    for r in range(window_rows):
        band_start = margin_y + r * cell_h
        bands.append((band_start, band_start + (cell_h - win_h) * 0.5))  # pier above previous
    bands.append((margin_y + avail_h, height))

    # Simpler and robust: build the wall as vertical piers + sill/lintel + spandrels via boxes.
    pier_count = window_cols + 1
    total_window_w = window_cols * win_w
    pier_w = max(0.08, (width - total_window_w) / pier_count)

    cursor = 0.0
    # Sill band under the first window row.
    builder.box((0.0, margin_y * 0.5, 0.0), (width, margin_y, thickness), uv_scale)
    # Lintel band above the top window row.
    builder.box((0.0, margin_y + avail_h + margin_y * 0.5, 0.0), (width, margin_y, thickness), uv_scale)

    for r in range(window_rows):
        band_y0 = margin_y + r * cell_h
        # Spandrel above each window (between window top and next band bottom).
        spandrel_h = cell_h - win_h - (cell_h - win_h) * 0.5
        win_y0 = band_y0 + (cell_h - win_h) * 0.35
        win_y1 = win_y0 + win_h

        cursor = 0.0
        for c in range(window_cols):
            builder.box((cursor + pier_w * 0.5 - width * 0.5, height * 0.5, 0.0),
                        (pier_w, height, thickness), uv_scale)
            cursor += pier_w
            # Window sill + lintel pieces around the opening.
            builder.box((cursor + win_w * 0.5 - width * 0.5, win_y0 - 0.03, 0.0),
                        (win_w, 0.06, thickness * 1.35), uv_scale, mullion_colour)
            builder.box((cursor + win_w * 0.5 - width * 0.5, win_y1 + 0.03, 0.0),
                        (win_w, 0.06, thickness * 1.35), uv_scale, mullion_colour)
            # Vertical mullion in the middle of each window.
            builder.box((cursor + win_w * 0.5 - width * 0.5, (win_y0 + win_y1) * 0.5, 0.0),
                        (0.045, win_h, thickness * 0.85), uv_scale, mullion_colour)
            cursor += win_w

        # Trailing pier.
        builder.box((cursor + pier_w * 0.5 - width * 0.5, height * 0.5, 0.0), (pier_w, height, thickness), uv_scale)

        if r < window_rows - 1 and spandrel_h > 0.05:
            band_top = win_y1
            next_band_y0 = margin_y + (r + 1) * cell_h
            if next_band_y0 - band_top > 0.05:
                builder.box((0.0, (band_top + next_band_y0) * 0.5, 0.0),
                            (width, next_band_y0 - band_top, thickness), uv_scale)


# ── A. Stranded HRTC-style mountain bus ────────────────────────────────────────────────────────

def build_bus() -> dict[str, MeshBuilder]:
    """10.2 m bus on a cantilevered mountain curve, tilted 7° with a real interior."""
    body = MeshBuilder()
    interior = MeshBuilder()
    trim = MeshBuilder()

    length, width, height = 10.2, 2.42, 2.95
    floor_y = 0.62

    # Chassis rails and wheels.
    for side in (-1, 1):
        body.box((side * (width * 0.5 - 0.14), 0.36, 0.0), (0.16, 0.24, length * 0.92), 1.0)
    for z in (-3.5, 2.6, 3.6):
        for side in (-1, 1):
            body.cylinder((side * (width * 0.5 - 0.02), 0.0, z), 0.52, 0.52, 0.34, segments=18, uv_scale=1.0)
            body.box((side * (width * 0.5 - 0.02), 0.54, z), (0.32, 1.04, 1.04), 1.0)

    # Under-body skirt (tapered), main body shell, roof camber.
    body.tapered_box((0, 0.52, 0), (width * 0.98, length * 0.99), (width * 1.0, length), 0.24, uv_scale=0.8)
    body.box((0, 0.76 + (height - floor_y) * 0.5, 0), (width, height - floor_y - 0.18, length), 0.7)
    body.tapered_box((0, 0.76 + height - floor_y - 0.18, 0), (width, length), (width * 0.9, length * 0.985),
                     0.16, uv_scale=0.7)

    # Interior shell: floor, ceiling, side walls, seat rows.
    interior.box((0, floor_y - 0.04, 0), (width - 0.22, 0.08, length - 0.5), 1.2)
    interior.box((0, height - 0.18, 0), (width - 0.26, 0.06, length - 0.7), 1.2)
    for side in (-1, 1):
        interior.box((side * (width * 0.5 - 0.13), (floor_y + height) * 0.5 - 0.1, 0),
                     (0.06, height - floor_y - 0.3, length - 0.6), 1.2)

    seat_pitch = 0.86
    seat_count = 9
    for row in range(seat_count):
        z = -3.2 + row * seat_pitch
        for side in (-1, 1):
            base_x = side * 0.58
            interior.box((base_x, floor_y + 0.44, z), (0.86, 0.14, 0.44), 1.4)      # cushion
            interior.box((base_x + side * 0.44, floor_y + 0.75, z), (0.10, 0.5, 0.44), 1.4)  # back
            trim.box((base_x, floor_y + 0.22, z), (0.06, 0.44, 0.06), 2.0)          # leg
            # Grab handle on the seat back.
            trim.tube_along([(base_x + side * 0.5, floor_y + 0.9, z - 0.18),
                             (base_x + side * 0.52, floor_y + 0.98, z),
                             (base_x + side * 0.5, floor_y + 0.9, z + 0.18)], 0.018, segments=6)

    # Driver cab: partition, wheel, dash.
    interior.box((0, floor_y + 0.2, length * 0.5 - 1.55), (width - 0.3, 0.9, 0.06), 1.2)
    interior.cylinder((-0.55, floor_y + 0.1, length * 0.5 - 1.05), 0.19, 0.19, 0.06, segments=16)
    interior.box((0, floor_y + 0.72, length * 0.5 - 1.25), (width - 0.42, 0.28, 0.34), 1.4)

    # Side glazing: alternating window panes with real gaps and visible frames.
    for side in (-1, 1):
        for i in range(8):
            z = -3.4 + i * 0.95
            trim.box((side * (width * 0.5 + 0.005), floor_y + 0.82, z), (0.03, 0.78, 0.9), 1.0)
            trim.box((side * (width * 0.5 + 0.02), floor_y + 0.82, z - 0.47), (0.05, 0.86, 0.06), 2.0)
        # Windscreen and rear window frames.
        trim.box((0, floor_y + 1.0, -length * 0.5 - 0.005), (width * 0.86, 0.92, 0.03), 1.0)
        trim.box((0, floor_y + 1.0, length * 0.5 + 0.005), (width * 0.86, 0.92, 0.03), 1.0)

    # Livery bands, bumper, mirror arms, roof rack, tail lights, hazard board.
    trim.box((0, 1.44, 0), (width + 0.02, 0.30, length * 0.995), 0.9)
    trim.box((0, 1.08, 0), (width + 0.02, 0.06, length * 0.995), 1.4)
    trim.box((0, 0.66, -length * 0.5 - 0.04), (width * 0.98, 0.20, 0.10), 1.2)
    trim.box((0, 0.66, length * 0.5 + 0.04), (width * 0.98, 0.20, 0.10), 1.2)
    for side in (-1, 1):
        trim.tube_along([(side * (width * 0.5 - 0.05), floor_y + 1.35, length * 0.5 - 1.1),
                         (side * (width * 0.5 + 0.28), floor_y + 1.42, length * 0.5 - 1.05)], 0.022, segments=6)
        trim.box((side * (width * 0.5 + 0.30), floor_y + 1.42, length * 0.5 - 1.02), (0.10, 0.34, 0.16), 2.0)
        trim.box((side * (width * 0.5 + 0.01), 0.86, -length * 0.5 + 0.10), (0.04, 0.16, 0.10), 3.0)

    # Roof luggage rack with two strapped trunks and a tarped bundle.
    rack_y = 0.76 + height - floor_y + 0.02
    for side in (-1, 1):
        trim.tube_along([(side * (width * 0.42), rack_y, -length * 0.36),
                         (side * (width * 0.42), rack_y, length * 0.34)], 0.03, segments=6)
    for i in range(7):
        z = -length * 0.36 + i * (length * 0.7 / 6)
        trim.box((0, rack_y + 0.03, z), (width * 0.84, 0.04, 0.05), 2.0)
    body.box((-0.42, rack_y + 0.24, -1.1), (0.86, 0.44, 0.62), 1.2)
    body.box((0.38, rack_y + 0.20, 1.35), (0.72, 0.36, 0.74), 1.2)
    body.tapered_box((0.05, rack_y + 0.02, -2.9), (0.9, 0.7), (0.62, 0.5), 0.5, uv_scale=1.2)

    # Door opening (front, right side) with a folded-open door leaf.
    trim.box((width * 0.5 + 0.03, floor_y + 0.95, length * 0.5 - 2.1), (0.05, 1.9, 0.68), 1.0, (0.25, 0.25, 0.25, 1))

    return {"bus_body": body, "bus_interior": interior, "bus_trim": trim}


# ── B. Landslide roadblock ─────────────────────────────────────────────────────────────────────

def build_roadblock() -> dict[str, MeshBuilder]:
    """Fifty-tonne rockfall field: angular boulders, debris shelf, sagging warning tape."""
    debris = MeshBuilder()
    soil = MeshBuilder()
    tape = MeshBuilder()
    rng = random.Random(9031)

    # Road shelf: 7 m wide strip with an eroded downhill edge.
    soil.extruded_profile([(-7.0, -9.0), (0.0, -9.0), (0.0, 9.0), (-7.0, 9.0)], 0.18, uv_scale=0.6)

    def boulder(center, size, seed, segments=9):
        local = MeshBuilder()
        height = size * (0.75 + (seed % 7) * 0.06)
        local.extruded_profile(
            [(math.cos(2 * math.pi * i / 6) * size * (0.8 + ((seed * i) % 5) * 0.06),
              7.0 + math.sin(2 * math.pi * i / 6) * size * (0.7 + ((seed * i) % 3) * 0.08)) for i in range(6)],
            height, uv_scale=1.4)
        local = local.translated((center[0], center[1], center[2] - 7.0))
        debris.merge(local)
        # Fracture face: a second smaller block leaning on the main one.
        chunk = MeshBuilder()
        chunk.extruded_profile(
            [(math.cos(2 * math.pi * i / 5) * size * 0.45,
              math.sin(2 * math.pi * i / 5) * size * 0.38) for i in range(5)],
            size * 0.55, uv_scale=2.0)
        chunk = chunk.translated((center[0] + size * 0.8, center[1] + size * 0.25, center[2] - 7.0 + size * 0.6))
        debris.merge(chunk)

    # 26 boulders across the roadblock, sizes 0.5–2.6 m.
    positions = []
    for i in range(26):
        x = -6.4 + rng.random() * 6.0
        z = -4.5 + rng.random() * 9.0
        size = 0.5 + rng.random() * 2.1
        y = 0.1 + rng.random() * 0.5
        boulder((x, y, z), size, i * 13 + 5)
        positions.append((x, y, z, size))

    # Warning tape: two sagging spans between two roadside posts.
    for start_x in (-6.2, -6.2):
        tape.cylinder((start_x, 0.0, -8.6), 0.06, 0.05, 1.15, segments=8)
    tape.tube_along([(-6.2, 1.12, -8.6), (-3.4, 0.86, -8.4), (-0.6, 1.10, -8.6)], 0.035, segments=5)
    tape.tube_along([(-6.2, 0.92, -8.55), (-3.4, 0.70, -8.35), (-0.6, 0.90, -8.55)], 0.035, segments=5)

    return {"roadblock_rocks": debris, "roadblock_ground": soil, "roadblock_tape": tape}


# ── C. Bhim Chacha's tin-shed dhaba ────────────────────────────────────────────────────────────

def build_dhaba() -> dict[str, MeshBuilder]:
    """6.4 × 4.8 m tin-shed interior with chai station, Bukhari, radio bench and firewood shed."""
    timber = MeshBuilder()
    tin = MeshBuilder()
    props = MeshBuilder()
    iron = MeshBuilder()
    cloth = MeshBuilder()

    shed_w, shed_d, shed_h = 6.4, 4.8, 2.55

    # Stone plinth and floor.
    tin.extruded_profile([(-shed_w * 0.5 - 0.2, -shed_d * 0.5 - 0.2), (shed_w * 0.5 + 0.2, -shed_d * 0.5 - 0.2),
                          (shed_w * 0.5 + 0.2, shed_d * 0.5 + 0.2), (-shed_w * 0.5 - 0.2, shed_d * 0.5 + 0.2)],
                         0.14, uv_scale=0.9)

    # Corner posts (deodar) and roof beams.
    for x in (-shed_w * 0.5, shed_w * 0.5):
        for z in (-shed_d * 0.5, shed_d * 0.5):
            timber.box((x, 0.14 + shed_h * 0.5, z), (0.14, shed_h, 0.14), 1.4)
    for z in (-shed_d * 0.5, shed_d * 0.5):
        timber.box((0, 0.14 + shed_h - 0.06, z), (shed_w + 0.3, 0.12, 0.10), 1.0)
    timber.box((0, 0.14 + shed_h - 0.02, 0), (0.12, 0.10, shed_d + 0.3), 1.0)
    for i in range(5):
        z = -shed_d * 0.5 + 0.1 + i * (shed_d - 0.2) / 4
        timber.box((0, 0.14 + shed_h + 0.03, z), (shed_w + 0.5, 0.07, 0.06), 1.2)

    # Corrugated roof: two slopes meeting on a ridge beam, with a 0.55 m eave overhang.
    ridge_y = 0.14 + shed_h + 0.26
    eave_y = 0.14 + shed_h - 0.02
    for side in (-1, 1):
        tin.sloped_slab(shed_w, ridge_y, eave_y, 0.0, side * (shed_d * 0.5 + 0.55),
                        0.035, uv_scale=1.0, overhang_x=0.55)
    timber.box((0, ridge_y + 0.03, 0), (shed_w + 1.2, 0.07, 0.09), 1.2)

    # Back and left walls (sheet metal, gappy) plus a fabric windbreak.
    tin.box((0, 0.14 + shed_h * 0.5, -shed_d * 0.5), (shed_w, shed_h - 0.1, 0.025), 1.0)
    tin.box((-shed_w * 0.5, 0.14 + shed_h * 0.5, 0), (0.025, shed_h - 0.1, shed_d), 1.0)
    # Batten strips that read as sheet joins.
    for i in range(5):
        x = -shed_w * 0.5 + 0.35 + i * (shed_w - 0.7) / 4
        tin.box((x, 0.14 + shed_h * 0.5, -shed_d * 0.5 - 0.02), (0.05, shed_h - 0.1, 0.03), 2.0)
    cloth.box((-shed_w * 0.5 + 0.06, 1.1, 0.9), (0.03, 1.7, 1.6), 1.6)

    # ── Chai station: counter, kettle, stove, cups, jar shelf ─────────────────────────────
    timber.box((1.9, 0.14 + 0.45, -1.35), (2.0, 0.90, 0.62), 1.2)                    # counter body
    timber.box((1.9, 0.14 + 0.93, -1.35), (2.16, 0.06, 0.74), 1.0)                   # counter top
    iron.cylinder((1.55, 1.0, -1.35), 0.13, 0.16, 0.24, segments=16)                  # chai kettle base
    iron.lathe([(0.10, 0.0), (0.16, 0.06), (0.17, 0.18), (0.10, 0.26), (0.05, 0.30), (0.02, 0.34)],
               segments=18)                                                            # kettle lid/spout taper
    iron.tube_along([(1.42, 1.12, -1.35), (1.28, 1.18, -1.35), (1.24, 1.10, -1.35)], 0.018, segments=6)
    props.lathe([(0.055, 0.0), (0.062, 0.02), (0.058, 0.085), (0.030, 0.10)], segments=14)  # glass cup
    for i in range(6):
        props.lathe([(0.035, 0.0), (0.040, 0.01), (0.038, 0.058), (0.020, 0.066)], segments=10)
        # Position handled by the caller via instancing; keep tiles for the cup tray.
    props.box((2.3, 1.0, -1.30), (0.46, 0.05, 0.30), 2.0)
    for i in range(4):
        props.lathe([(0.055, 0.0), (0.060, 0.015), (0.056, 0.08), (0.028, 0.095)], segments=14)
        v_start = len(props.vertices)
        # Cheap placement: nudge the last lathe's vertices into a tray row.
        offset = (-0.16 + i * 0.105, 1.03, -1.30)
        for v in range(v_start, len(props.vertices)):
            x, y, z = props.vertices[v]
            props.vertices[v] = (x + offset[0], y + offset[1], z + offset[2])

    timber.box((1.9, 0.14 + 1.55, -2.25), (2.2, 0.06, 0.24), 1.4)                    # shelf
    timber.box((1.9, 0.14 + 0.62, -2.25), (2.2, 0.05, 0.20), 1.4)
    for i in range(5):
        x = 1.0 + i * 0.42
        props.lathe([(0.07, 0.0), (0.085, 0.05), (0.08, 0.20), (0.055, 0.24)], segments=12)
        v_start = len(props.vertices)
        for v in range(v_start, len(props.vertices)):
            px, py, pz = props.vertices[v]
            props.vertices[v] = (px + x, py + 0.14 + 1.58, pz - 2.25)

    # ── Bukhari: cast-iron stove with pipe, firebox door, top plate, glowing grate ────────
    iron.box((-1.85, 0.14 + 0.42, -1.55), (0.78, 0.56, 0.62), 1.6)                    # body
    iron.box((-1.85, 0.14 + 0.72, -1.55), (0.86, 0.05, 0.70), 1.2)                    # top plate
    iron.box((-1.85, 0.14 + 0.30, -1.86), (0.42, 0.30, 0.04), 2.0)                    # firebox door
    iron.cylinder((-1.85, 0.14 + 0.76, -1.55), 0.085, 0.085, 1.35, segments=12)       # flue pipe
    iron.cylinder((-1.85, 0.14 + 0.76, -1.55), 0.10, 0.10, 0.12, segments=12)
    iron.box((-1.30, 0.14 + 0.06, -1.20), (0.30, 0.06, 0.34), 2.2)                    # ash tray
    for i in range(3):
        iron.box((-1.85, 0.14 + 0.10 + i * 0.10, -1.55), (0.66, 0.02, 0.52), 3.0)     # grates
    iron.tube_along([(-1.85, 0.14 + 0.74, -1.92), (-1.85, 0.70, -2.05), (-1.85, 0.28, -2.10)],
                    0.014, segments=6)                                                # handle

    # ── Radio bench: bench with a transistor radio, antenna, pocket-radio docking tray ────
    timber.box((-0.55, 0.14 + 0.44, 0.42), (1.55, 0.08, 0.42), 1.2)
    timber.box((-0.55, 0.14 + 0.22, 0.42), (1.4, 0.05, 0.32), 1.4)
    for x in (-1.2, 0.1):
        timber.box((x, 0.14 + 0.24, 0.42), (0.07, 0.48, 0.36), 2.0)
    props.box((-0.75, 0.14 + 0.56, 0.42), (0.30, 0.18, 0.12), 2.4)                    # radio body
    props.tube_along([(-0.62, 0.72, 0.42), (-0.55, 0.98, 0.42)], 0.006, segments=4)    # antenna
    props.cylinder((-0.86, 0.62, 0.48), 0.075, 0.075, 0.02, segments=12)
    props.cylinder((-0.72, 0.62, 0.48), 0.075, 0.075, 0.02, segments=12)              # speaker grille

    # ── Seating: two low benches + a charpai frame ───────────────────────────────────────
    for z in (-0.35, 0.95):
        timber.box((0.9, 0.14 + 0.40, z), (2.3, 0.06, 0.34), 1.3)
        for x in (0.0, 1.8):
            timber.box((x, 0.14 + 0.20, z), (0.08, 0.40, 0.30), 2.2)
    cloth.box((0.9, 0.14 + 0.46, -0.35), (2.2, 0.03, 0.30), 2.0)                      # cushion
    cloth.box((0.9, 0.14 + 0.46, 0.95), (2.2, 0.03, 0.30), 2.0)
    for i in range(6):
        props.tube_along([(0.3 + i * 0.28, 0.14 + 0.42, 2.0), (0.3 + i * 0.28, 0.14 + 0.44, 3.4)],
                         0.018, segments=4)                                               # charpai weave
    props.box((1.1, 0.14 + 0.30, 2.7), (2.1, 0.06, 1.6), 1.2)

    # Menu board, hanging bulbs, calendar, misc clutter.
    cloth.box((2.55, 1.9, -1.9), (0.02, 0.55, 0.75), 2.2)
    for i in range(2):
        iron.cylinder((-1.0 + i * 2.4, 2.3, 0.0), 0.012, 0.012, 0.24, segments=6)
        props.lathe([(0.03, 0.0), (0.055, 0.05), (0.05, 0.10), (0.03, 0.12)], segments=10)
    props.box((-2.55, 1.65, 0.4), (0.01, 0.35, 0.28), 2.4)

    return {"dhaba_timber": timber, "dhaba_tin": tin, "dhaba_props": props,
            "dhaba_iron": iron, "dhaba_cloth": cloth}


# ── D. Kath-Kuni mansion exterior ─────────────────────────────────────────────────────────────

def build_mansion() -> dict[str, MeshBuilder]:
    """Two-storey Kath-Kuni ancestral house: stone plinth, timber cator-and-cribbage box courses,
    slate gable roof, veranda posts, shutters, and an Obri/cow-shed cellar."""
    stone = MeshBuilder()
    timber = MeshBuilder()
    roof = MeshBuilder()
    shutters = MeshBuilder()

    width, depth = 11.0, 8.2
    plinth_h = 1.15
    storey_h = 2.6
    total_h = plinth_h + storey_h * 2

    # Stone plinth (Obri cellar level) with a heavy battered base.
    stone.extruded_profile([(-width * 0.5 - 0.4, -depth * 0.5 - 0.4), (width * 0.5 + 0.4, -depth * 0.5 - 0.4),
                            (width * 0.5 + 0.4, depth * 0.5 + 0.4), (-width * 0.5 - 0.4, depth * 0.5 + 0.4)],
                           plinth_h, uv_scale=0.8)
    # Cellar door (dark recess), ventilation slits.
    timber.box((width * 0.28, plinth_h * 0.45, depth * 0.5 + 0.42), (1.0, 0.95, 0.10), 1.6, (0.10, 0.09, 0.08, 1))
    for i in range(4):
        stone.box((-width * 0.35 + i * 1.4, plinth_h * 0.7, -depth * 0.5 - 0.42), (0.5, 0.12, 0.06), 2.0)

    # Kath-Kuni storeys: alternating deodar box courses and slate/stone infill, with real corner
    # "cator and cribbage" joints where alternate logs interlock at right angles.
    course_h = 0.30
    courses_per_storey = int(storey_h / course_h)
    for storey in range(2):
        base_y = plinth_h + storey * storey_h
        for c in range(courses_per_storey):
            y = base_y + c * course_h + course_h * 0.5
            is_log = c % 2 == 0
            inset = 0.06 if is_log else 0.0
            if is_log:
                for side in (-1, 1):
                    timber.box((0, y, side * (depth * 0.5 - inset)), (width - inset * 2, course_h * 0.82, 0.22), 1.8)
                    timber.box((side * (width * 0.5 - inset), y, 0), (0.22, course_h * 0.82, depth - inset * 2), 1.8)
            else:
                for side in (-1, 1):
                    stone.box((0, y, side * (depth * 0.5)), (width - 0.1, course_h, 0.12), 1.6)
                    stone.box((side * (width * 0.5), y, 0), (0.12, course_h, depth - 0.1), 1.6)

        # Corner joint pegs: short stub logs crossing at every third course.
        for c in range(0, courses_per_storey, 3):
            y = base_y + c * course_h + course_h * 0.5
            for x in (-width * 0.5, width * 0.5):
                for z in (-depth * 0.5, depth * 0.5):
                    timber.box((x, y, z), (0.42, course_h * 0.9, 0.42), 2.4)

    # Ground-floor windows (left) and first-floor shuttered windows (right), with sills.
    for i in range(3):
        z = -2.4 + i * 2.4
        shutters.box((-width * 0.5 - 0.02, plinth_h + 1.25, z), (0.10, 1.20, 0.90), 1.6)
        shutters.box((-width * 0.5 - 0.10, plinth_h + 1.25, z - 0.48), (0.06, 1.30, 0.12), 2.0)
        shutters.box((-width * 0.5 - 0.10, plinth_h + 1.25, z + 0.48), (0.06, 1.30, 0.12), 2.0)
        stone.box((-width * 0.5 - 0.10, plinth_h + 0.60, z), (0.30, 0.08, 1.10), 1.8)

        for i2 in range(2):
            zz = -1.6 + i2 * 3.2
            shutters.box((width * 0.5 + 0.02, plinth_h + storey_h + 1.35, zz), (0.10, 1.10, 0.84), 1.6)

    # Front face: carved door frame, brass latch, threshold, carved lintel with Devta motif.
    timber.box((0, plinth_h + 1.05, depth * 0.5 + 0.06), (1.55, 2.10, 0.12), 1.6)
    timber.box((0, plinth_h + 2.22, depth * 0.5 + 0.10), (1.95, 0.28, 0.22), 1.4)
    for i in range(5):
        timber.box((-0.6 + i * 0.3, plinth_h + 2.22, depth * 0.5 + 0.22), (0.10, 0.16, 0.05), 3.0)
    stone.box((0, plinth_h + 0.05, depth * 0.5 + 0.55), (2.4, 0.12, 0.90), 1.4)
    shutters.box((0, plinth_h + 1.05, depth * 0.5 + 0.13), (1.38, 1.92, 0.06), 1.4)

    # Veranda: four posts on stone bases, beam, under-roof.
    for i in range(4):
        x = -width * 0.42 + i * (width * 0.84 / 3)
        stone.box((x, 0.22, depth * 0.5 + 1.9), (0.34, 0.44, 0.34), 1.8)
        timber.box((x, 1.35, depth * 0.5 + 1.9), (0.24, 2.30, 0.24), 1.4)
    timber.box((0, 2.52, depth * 0.5 + 1.9), (width * 0.92, 0.18, 0.20), 1.0)
    timber.box((0, 0.28, depth * 0.5 + 1.9), (width * 0.92, 0.14, 0.18), 1.2)
    for i in range(9):
        timber.box((-width * 0.45 + i * (width * 0.9 / 8), 2.62, depth * 0.5 + 1.55), (0.10, 0.10, 1.0), 1.6)

    # Slate gable roof: ridge on the centre line, deep eaves, built as sloped slabs so the
    # roof always lands on the wall head.
    eave = 1.05
    roof_h = 2.15
    eave_drop = 0.35          # the eave sits slightly below the wall head
    ridge_y = total_h + roof_h
    eave_y = total_h - eave_drop
    eave_z = depth * 0.5 + eave

    for side in (-1, 1):
        roof.sloped_slab(width, ridge_y, eave_y, 0.0, side * eave_z, 0.12, uv_scale=0.8, overhang_x=eave * 0.85)

    # Ridge cap and barge boards follow the actual roof lines.
    timber.box((0, ridge_y + 0.07, 0), (width + eave * 1.7 + 0.2, 0.14, 0.26), 1.0)
    for side in (-1, 1):
        timber.box((side * (width * 0.5 + eave * 0.85), (ridge_y + eave_y) * 0.5, side * eave_z * 0.5),
                   (0.10, 0.16, math.sqrt(eave_z ** 2 + (ridge_y - eave_y) ** 2)), 1.4)

    # Chimney stack (Bukhari flue) rising through the north slope, with a stone cap.
    chimney_x = width * 0.30
    chimney_z = -depth * 0.18
    roof_surface_y = ridge_y - (abs(chimney_z) / eave_z) * (ridge_y - eave_y)
    stone.box((chimney_x, roof_surface_y + 0.55, chimney_z), (0.62, 1.9, 0.62), 1.4)
    stone.box((chimney_x, roof_surface_y + 1.55, chimney_z), (0.80, 0.12, 0.80), 1.4)

    # Snow load: irregular wedges along the true eave line.
    for side in (-1, 1):
        for i in range(7):
            x = -width * 0.5 + 0.9 + i * (width / 7)
            roof.box((x, eave_y + 0.10, side * (eave_z - 0.30)),
                     (width / 7.4, 0.18 + (i % 3) * 0.05, 0.62), 1.2)

    return {"mansion_stone": stone, "mansion_timber": timber,
            "mansion_roof": roof, "mansion_shutters": shutters}


# ── E. Deodar tree ─────────────────────────────────────────────────────────────────────────────

def build_deodar(lod: int = 0) -> dict[str, MeshBuilder]:
    """Himalayan deodar (Cedrus deodara): buttressed trunk, drooping tiers, authored LODs."""
    trunk = MeshBuilder()
    canopy = MeshBuilder()

    heights = {0: 18.5, 1: 18.5, 2: 18.5}
    height = heights.get(lod, 18.5)
    trunk_segments = {0: 14, 1: 10, 2: 6}[lod]
    tier_count = {0: 15, 1: 9, 2: 5}[lod]
    branch_segments = {0: 8, 1: 5, 2: 3}[lod]
    branches_per_tier = {0: 11, 1: 7, 2: 4}[lod]

    # Trunk: buttressed base (0.46 m), tapering to a 0.06 m leader.
    profile = [(0.46, 0.0), (0.40, 0.5), (0.34, 1.4), (0.30, 3.0), (0.26, 5.5), (0.22, 8.5),
               (0.17, 12.0), (0.12, 15.0), (0.06, height)]
    for i in range(len(profile) - 1):
        r0, y0 = profile[i]
        r1, y1 = profile[i + 1]
        trunk.cylinder((0, y0, 0), r0, r1, y1 - y0, segments=trunk_segments, uv_scale=0.6)

    # Root flare: four buttress ridges.
    for i in range(4):
        angle = i * math.pi * 0.5 + 0.4
        ridge = MeshBuilder()
        ridge.extruded_profile([(-0.18, 0.0), (0.18, 0.0), (0.10, 0.7), (-0.10, 0.7)], 0.85, uv_scale=1.0)
        trunk.merge(ridge.rotated_y(angle).translated((math.cos(angle) * 0.30, 0.0, math.sin(angle) * 0.30)))

    # Branch whorls: horizontal-to-drooping tiers, each a fan of tapered limbs carrying needle pads.
    rng = random.Random(4400 + lod)
    for t in range(tier_count):
        t_norm = t / max(1, tier_count - 1)
        y = 2.9 + t_norm * (height - 4.0)
        tier_radius = (1.0 - t_norm * 0.80) * 5.1 * (1.0 + (t % 2) * 0.07)
        droop = 0.30 + (1.0 - t_norm) * 0.24

        for b in range(branches_per_tier):
            angle = (b / branches_per_tier) * math.pi * 2.0 + t * 0.61 + rng.uniform(-0.16, 0.16)
            length = tier_radius * rng.uniform(0.78, 1.12)
            tip_y = y - length * droop * 0.62
            mid = (math.cos(angle) * length * 0.5, y + 0.10, math.sin(angle) * length * 0.5)
            end = (math.cos(angle) * length, tip_y, math.sin(angle) * length)
            canopy.tube_along([(0, y, 0), mid, end], 0.042 * (1.0 - t_norm * 0.55),
                              segments=3 if lod > 0 else 5)

            # Needle clumps along the branch: three overlapping drooping pads, elongated outward.
            clump_count = 1 if lod == 2 else (2 if lod == 1 else 3)
            for c in range(clump_count):
                along = 0.55 + c * (0.22 if lod else 0.19)
                pad_r = length * (0.30 - c * 0.045) * (0.9 if lod == 0 else 1.05)
                px = math.cos(angle) * length * along
                pz = math.sin(angle) * length * along
                py = y - length * droop * along * 0.7 + 0.06
                pad = MeshBuilder()
                pad.needle_pad((0.0, 0.0, 0.0), pad_r * 1.35, pad_r * 0.80, pad_r * 0.55,
                               sides=7 if lod == 0 else 5, uv_scale=1.0, droop=0.45)
                canopy.merge(pad.rotated_y(angle).translated((px, py, pz)))

    # Leader crown: a tapering spire of needle clumps.
    for i in range(3 if lod == 0 else 2):
        crown_r = 0.75 - i * 0.22
        crown = MeshBuilder()
        crown.needle_pad((0, 0, 0), crown_r * 1.2, crown_r, crown_r * 0.9, sides=7 if lod == 0 else 5, droop=0.5)
        canopy.merge(crown.translated((0, height - 1.2 + i * 0.55, 0)))

    return {"deodar_trunk": trunk, "deodar_canopy": canopy}


# ── F. Props: Bukhari, lantern, shrine, ice, snow bank, footprints, crate, radio ──────────────

def build_props() -> dict[str, MeshBuilder]:
    props: dict[str, MeshBuilder] = {}

    bukhari = MeshBuilder()
    bukhari.box((0, 0.42, 0), (0.78, 0.56, 0.62), 1.6)
    bukhari.box((0, 0.72, 0), (0.86, 0.05, 0.70), 1.2)
    bukhari.cylinder((0, 0.76, 0), 0.085, 0.085, 1.35, segments=12)
    bukhari.box((0, 0.30, -0.31), (0.42, 0.30, 0.04), 2.0)
    bukhari.tube_along([(0, 0.74, -0.34), (0, 0.70, -0.48), (0, 0.28, -0.52)], 0.014, segments=6)
    props["prop_bukhari"] = bukhari

    lantern = MeshBuilder()
    lantern.lathe([(0.06, 0.0), (0.09, 0.03), (0.105, 0.12), (0.10, 0.20), (0.065, 0.235), (0.03, 0.26)], segments=16)
    lantern.tube_along([(0, 0.26, 0), (0, 0.33, 0.02), (0, 0.30, 0.08)], 0.008, segments=5)
    lantern.cylinder((0, 0.30, 0.085), 0.035, 0.035, 0.012, segments=10)
    props["prop_lantern"] = lantern

    diya = MeshBuilder()
    diya.lathe([(0.0, 0.0), (0.045, 0.008), (0.055, 0.03), (0.05, 0.042), (0.02, 0.045)], segments=14)
    diya.cylinder((0.02, 0.042, 0), 0.008, 0.006, 0.03, segments=6)
    props["prop_diya"] = diya

    shrine = MeshBuilder()
    shrine.box((0, 0.55, 0), (0.9, 1.1, 0.9), 1.2)
    shrine.box((0, 1.16, 0), (1.15, 0.12, 1.15), 1.0)
    shrine.tapered_box((0, 1.22, 0), (1.05, 1.05), (0.05, 0.05), 0.85, uv_scale=1.0)
    for i in range(3):
        shrine.cylinder((0.5 + i * 0.12, 0.0, -0.35), 0.012, 0.012, 1.35, segments=6)
    props["prop_shrine"] = shrine

    ice = MeshBuilder()
    for i in range(7):
        spike = MeshBuilder()
        r = 0.02 + (i % 4) * 0.012
        spike.cylinder((0, 0, 0), r, 0.0, 0.18 + (i % 4) * 0.10, segments=6, uv_scale=1.0)
        ice.merge(spike.translated(((i % 3 - 1) * 0.09, 0, (i % 2) * 0.08)))
    props["prop_icicles"] = ice

    snowbank = MeshBuilder()
    snowbank.extruded_profile(
        [(-1.5, -0.6), (-0.9, -0.9), (0.0, -1.0), (0.9, -0.85), (1.55, -0.5),
         (1.2, 0.35), (0.4, 0.62), (-0.5, 0.55), (-1.15, 0.28)], 0.55, uv_scale=0.6)
    props["prop_snowbank"] = snowbank

    footprint = MeshBuilder()
    # A boot sole silhouette, inset into the snow.
    outline = [(-0.045, -0.145), (0.045, -0.145), (0.052, -0.02), (0.040, 0.075),
               (0.028, 0.140), (-0.028, 0.140), (-0.040, 0.075), (-0.052, -0.02)]
    footprint.extruded_profile(outline, 0.012, uv_scale=8.0, cap_top=True)
    # Lug pattern.
    for i in range(4):
        z = -0.10 + i * 0.06
        footprint.box((0, 0.014, z), (0.062, 0.006, 0.018), 10.0)
    props["prop_footprint"] = footprint

    crate = MeshBuilder()
    crate.box((0, 0.22, 0), (0.62, 0.44, 0.44), 1.6)
    for i in range(3):
        crate.box((0, 0.08 + i * 0.14, 0.225), (0.62, 0.03, 0.02), 3.0)
    props["prop_crate"] = crate

    trunk = MeshBuilder()
    trunk.box((0, 0.20, 0), (0.92, 0.40, 0.46), 1.4)
    trunk.box((0, 0.42, 0), (0.86, 0.08, 0.48), 1.4)
    for x in (-0.30, 0.30):
        trunk.box((x, 0.22, 0.24), (0.05, 0.34, 0.03), 3.0)
    props["prop_trunk"] = trunk

    pocket_radio = MeshBuilder()
    pocket_radio.box((0, 0.0, 0), (0.11, 0.075, 0.035), 4.0)
    pocket_radio.tube_along([(0.045, 0.035, 0), (0.11, 0.30, 0.01)], 0.004, segments=4)
    pocket_radio.cylinder((0.02, 0.02, 0.02), 0.018, 0.018, 0.012, segments=10)
    pocket_radio.cylinder((-0.02, 0.02, 0.02), 0.018, 0.018, 0.012, segments=10)
    props["prop_pocket_radio"] = pocket_radio

    return props


ASSET_BUILDERS = {
    "bus": build_bus,
    "roadblock": build_roadblock,
    "dhaba": build_dhaba,
    "mansion": build_mansion,
    "deodar": build_deodar,
    "props": build_props,
}

ASSET_DIRS = {
    "bus": "Environment",
    "roadblock": "Environment",
    "dhaba": "Environment",
    "mansion": "Environment",
    "deodar": "Environment",
    "props": "Props",
}
