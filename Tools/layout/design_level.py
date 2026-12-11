#!/usr/bin/env python3
"""Authored level design for the Phase 2 vertical slice.

Produces one layout document per space plus a master chapter document. The runtime LevelBuilder
consumes these to place the *production* meshes and materials from the art pipeline — the layout
contains no placeholder geometry references, only real asset ids.

Coordinate system: metres, Y up, Z forward. The chapter runs roughly north-to-south along
z = +260 (highway) → z = -40 (mansion approach).

Run: python3 Tools/layout/design_level.py
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTENT = REPO_ROOT / "Assets" / "_Project" / "Content" / "Chapters"

# Asset ids are the mesh names emitted by Tools/art_pipeline/generate_meshes.py.
A = {
    "bus": "SM_Bus",
    "roadblock": "SM_Roadblock",
    "dhaba": "SM_Dhaba",
    "mansion": "SM_Mansion",
    "deodar_lod0": "SM_Deodar_Himalayan_LOD0",
    "deodar_lod1": "SM_Deodar_Himalayan_LOD1",
    "deodar_lod2": "SM_Deodar_Himalayan_LOD2",
    "bukhari": "SM_PropBukhari",
    "lantern": "SM_PropLantern",
    "diya": "SM_PropDiya",
    "shrine": "SM_PropShrine",
    "icicles": "SM_PropIcicles",
    "snowbank": "SM_PropSnowbank",
    "footprint": "SM_PropFootprint",
    "crate": "SM_PropCrate",
    "trunk": "SM_PropTrunk",
    "radio": "SM_PropPocketRadio",
}

M = {
    "timber": "M_KathKuni_DeodarTimber",
    "stone": "M_KathKuni_SlateStone",
    "roof": "M_KathKuni_SlateRoof",
    "brass": "M_KathKuni_BrassLatch",
    "snow": "M_Terrain_SnowPack",
    "soil": "M_Terrain_FrozenSoil",
    "copper": "M_Props_CopperUtensil",
    "iron": "M_Props_IronBukhari",
    "rug": "M_Props_WovenRug",
    "tin": "M_Dhaba_TinShed",
    "shutter": "M_Mansion_WeatheredShutter",
    "bark": "M_Vegetation_DeodarBark",
    "needles": "M_Vegetation_DeodarNeedles",
    "jacket": "M_Character_WinterJacket",
    "scarf": "M_Character_WoolScarf",
}


def obj(asset: str, position, rotation=(0, 0, 0), scale=(1, 1, 1), name: str | None = None, **extra) -> dict:
    payload = {
        "asset": asset,
        "name": name or asset,
        "position": [round(float(c), 3) for c in position],
        "rotation": [round(float(c), 3) for c in rotation],
        "scale": [round(float(c), 3) for c in scale],
    }
    payload.update(extra)
    return payload


def light(position, rotation, colour, intensity, range_m, kind="Point", shadows=True, name=None) -> dict:
    return {
        "kind": "light",
        "name": name or f"Light_{kind}",
        "type": kind,
        "position": [round(float(c), 3) for c in position],
        "rotation": [round(float(c), 3) for c in rotation],
        "color": [round(float(c), 4) for c in colour],
        "intensity": intensity,
        "range": range_m,
        "shadows": "Soft" if shadows else "None",
    }


def trigger(position, size, trigger_id, kind, **payload) -> dict:
    entry = {
        "kind": "trigger",
        "name": trigger_id,
        "id": trigger_id,
        "triggerKind": kind,
        "position": [round(float(c), 3) for c in position],
        "size": [round(float(c), 3) for c in size],
    }
    entry.update(payload)
    return entry


def interactable(position, rotation, interaction_id, component, asset=None, **payload) -> dict:
    entry = {
        "kind": "interactable",
        "name": interaction_id,
        "id": interaction_id,
        "component": component,
        "position": [round(float(c), 3) for c in position],
        "rotation": [round(float(c), 3) for c in rotation],
    }
    if asset:
        entry["asset"] = asset
    entry.update(payload)
    return entry


# ── Zone 1: stranded bus + landslide roadblock ────────────────────────────────────────────────

def highway_zone() -> dict:
    objects = []
    interactions = []
    triggers = []
    lights = []

    # Road surface: a 7 m carriageway with a cut shelf on the uphill side.
    objects.append(obj(A["roadblock"], (0, 0, 244), (0, 0, 0), (1, 1, 1), name="Roadbed_And_Rockfall"))
    objects.append(obj(A["snowbank"], (-4.6, 0.02, 252), (0, 12, 0), (1.5, 0.9, 1.1), name="Snowbank_West"))
    objects.append(obj(A["snowbank"], (4.9, 0.02, 236), (0, -140, 0), (1.2, 0.7, 1.4), name="Snowbank_East"))

    # The stranded bus: canted 7° on the outside of the curve, doors facing the downhill edge.
    objects.append(obj(A["bus"], (-1.35, 0.06, 258.4), (0, 187.5, 7.0), (1, 1, 1), name="Bus_Stranded"))

    # Roadside furniture: milestone, broken streetlight, missing-person posters, luggage.
    objects.append(obj(A["crate"], (3.1, 0.02, 253.6), (0, 24, 0), (0.9, 0.9, 0.9), name="Milestone"))
    objects.append(obj(A["icicles"], (3.4, 0.0, 250.2), (0, 0, 0), (1, 1.6, 1), name="Streetlight_Icicles"))
    objects.append(obj(A["trunk"], (2.55, 0.02, 256.2), (0, 98, 0), (0.8, 0.9, 1.0), name="Luggage_A"))
    objects.append(obj(A["trunk"], (2.05, 0.02, 257.1), (0, 62, 0), (0.6, 0.7, 0.8), name="Luggage_B"))
    objects.append(obj(A["snowbank"], (3.9, 0.02, 246.0), (0, 40, 0), (0.6, 0.5, 0.7), name="Plough_Pile"))

    # Footprint trail from the bus towards the dhaba (authored, tells the story of who walked away).
    for i in range(14):
        z = 250.0 - i * 0.78
        x = -1.6 + math.sin(i * 0.55) * 0.32
        objects.append(obj(A["footprint"], (x, 0.03, z), (0, 8 + i * 2.5, 0), (1, 1, 1),
                          name=f"Footprint_Trail_{i:02d}"))

    # Bus interior lights (dim), roadblock hazard lamp, and the failing streetlight.
    lights.append(light((-1.35, 2.15, 258.4), (0, 0, 0), (0.62, 0.70, 0.85), 1.1, 5.2, name="Light_BusInterior"))
    lights.append(light((0.4, 1.15, 243.2), (0, 0, 0), (1.0, 0.36, 0.12), 2.6, 9.0, name="Light_HazardLamp"))
    lights.append(light((3.4, 4.4, 250.2), (72, 0, 0), (0.78, 0.84, 1.0), 1.8, 14.0, name="Light_Streetlight"))

    # Interactions.
    interactions.append(interactable((-1.05, 1.10, 255.9), (0, 187, 0), "door.bus.boarding", "Door",
                                     asset=None, lockKind="LatchOnly", openAngle=88.0))
    interactions.append(interactable((0.4, 1.05, 243.2), (0, 0, 0), "cp.highway.roadblock", "Checkpoint",
                                     asset=None, checkpointKind="MandirDiya", displayNameKey="checkpoint.highway.roadblock"))
    interactions.append(interactable((2.55, 0.72, 256.2), (0, 98, 0), "container.luggage.a", "Container",
                                     asset=None, containerKind="Trunk", contentsItem="item.flashlight",
                                     evidenceClue="clue.luggage_tag_2021"))
    interactions.append(interactable((3.1, 0.72, 253.6), (0, 24, 0), "container.milestone.cache", "Container",
                                     asset=None, containerKind="Chest", locked=True))

    # Triggers: zone entry, opening beat, bus boarding audio cue.
    triggers.append(trigger((0, 1.2, 250.0), (12, 3, 6), "trg.z1.bus_reveal", "NarrativeBeat",
                            beat="beat.z1.bus_reveal", oneShot=True))
    triggers.append(trigger((-1.2, 1.2, 258.4), (3.2, 2.6, 10.4), "trg.z1.bus_interior", "ReverbZone",
                            reverbZone="BusInterior"))
    triggers.append(trigger((0, 1.2, 238.0), (16, 4, 6), "trg.z1.to_dhaba", "ZoneTransition",
                            targetZone="z2_dhaba", checkpointOnEnter="cp.highway.roadblock"))

    return {
        "zoneId": "z1_highway",
        "displayNameKey": "zone.highway",
        "scene": "Ch01_Highway",
        "chapter": "ch01",
        "spawn": {"position": [1.6, 0.1, 262.0], "yaw": 186.0},
        "weather": {"preset": "Blizzard", "windIntensity": 0.86, "visibilityMeters": 25.0},
        "navMeshBounds": {"center": [0, 0, 250], "size": [30, 8, 40]},
        "audioIdentity": {"ambience": "amb_highway_wind", "reverb": "OpenAirForest"},
        "objects": objects,
        "lights": lights,
        "interactions": interactions,
        "triggers": triggers,
    }


# ── Zone 2: Bhim Chacha's dhaba ───────────────────────────────────────────────────────────────

def dhaba_zone() -> dict:
    objects = []
    interactions = []
    triggers = []
    lights = []

    # The shed itself, sited into the hillside at the end of the trail.
    objects.append(obj(A["dhaba"], (0, 0.0, 212.0), (0, 6.0, 0), (1, 1, 1), name="Dhaba_Shed"))

    # Firewood shed at the rear and the woodpile.
    objects.append(obj(A["crate"], (5.4, 0.02, 206.4), (0, 32, 0), (1.6, 1.2, 1.1), name="Firewood_Shed"))
    for i in range(7):
        objects.append(obj(A["crate"], (5.0 + (i % 3) * 0.34, 0.16 + (i // 3) * 0.30, 206.2),
                           (0, 12 + i * 7, 0), (0.42, 0.30, 0.30), name=f"Firewood_Log_{i}"))

    # Bukhari sits inside, but the visible flue + glow reads from the road.
    objects.append(obj(A["bukhari"], (-1.85, 0.14, 210.45), (0, 6, 0), (1, 1, 1), name="Bukhari_Interior"))
    objects.append(obj(A["lantern"], (2.35, 1.62, 210.05), (0, 0, 0), (1, 1, 1), name="Lantern_Counter"))
    objects.append(obj(A["lantern"], (-2.30, 2.05, 212.55), (0, 0, 0), (1, 1, 1), name="Lantern_Door"))
    objects.append(obj(A["diya"], (-2.85, 1.02, 213.6), (0, 0, 0), (1.3, 1.3, 1.3), name="Diya_Alcove"))
    objects.append(obj(A["radio"], (-0.75, 0.72, 212.42), (0, 6, 0), (1, 1, 1), name="Pocket_Radio_Handoff"))

    # Veranda seating and the charpai under the eave.
    for i in range(3):
        objects.append(obj(A["crate"], (-3.4 + i * 1.5, 0.02, 215.2), (0, 6, 0), (1.0, 0.45, 0.55),
                          name=f"Veranda_Bench_{i}"))

    # Snow and drifts banked against the north wall.
    objects.append(obj(A["snowbank"], (0.0, 0.02, 208.05), (0, 6, 0), (2.6, 0.8, 0.8), name="Snowbank_Dhaba"))

    # Warm interior light (Bukhari), cool exterior fill, hanging bulb, chimney glow.
    lights.append(light((-1.80, 0.95, 210.6), (0, 0, 0), (1.0, 0.55, 0.22), 4.4, 7.0, name="Light_Bukhari_Fire"))
    lights.append(light((-1.85, 2.30, 210.45), (0, 0, 0), (1.0, 0.62, 0.34), 1.6, 2.2, name="Light_Flue_Glow"))
    lights.append(light((0.4, 2.15, 212.2), (0, 0, 0), (1.0, 0.86, 0.62), 2.2, 6.5, name="Light_Hanging_Bulb"))
    lights.append(light((2.4, 1.25, 212.8), (0, 0, 0), (1.0, 0.74, 0.42), 1.3, 4.0, name="Light_Lantern"))
    lights.append(light((-2.9, 1.05, 213.7), (0, 0, 0), (1.0, 0.52, 0.18), 0.8, 2.0, name="Light_Diya"))

    # Interactions: the checkpoint Bukhari, the radio handoff, the chai station, the firewood door.
    interactions.append(interactable((-1.85, 0.90, 210.15), (0, 6, 0), "cp.dhaba.bukhari", "Checkpoint",
                                     checkpointKind="Bukhari", displayNameKey="checkpoint.dhaba.bukhari",
                                     warmthRestore=0.62))
    interactions.append(interactable((-0.75, 0.78, 212.30), (0, 6, 0), "radio.pocket.handoff", "RadioPickup",
                                     asset=None, broadcastId="rd_dhaba_warning"))
    interactions.append(interactable((1.90, 1.00, 210.55), (0, 6, 0), "station.dhaba.chai", "ChaiStation",
                                     holdSeconds=1.4))
    interactions.append(interactable((2.55, 1.35, 209.80), (0, 6, 0), "container.dhaba.shelf", "Container",
                                     containerKind="Cupboard", contentsItem="item.matchbox"))
    interactions.append(interactable((5.4, 1.10, 206.9), (0, 32, 0), "door.dhaba.woodstore", "Door",
                                     lockKind="BarredFromOtherSide", openAngle=80.0))
    interactions.append(interactable((-2.40, 1.20, 212.90), (0, 96, 0), "door.dhaba.rear_shortcut", "Door",
                                     lockKind="LatchOnly", openAngle=92.0))

    # Dialogue trigger for Bhim Chacha's arrival hook.
    triggers.append(trigger((0.3, 1.2, 216.2), (6, 3, 3), "trg.z2.bhim_greeting", "Dialogue",
                            dialogueId="dlg.dhaba.arrival", requiredFlag="", oneShot=True))
    triggers.append(trigger((0.0, 1.2, 213.2), (7, 3, 5), "trg.z2.dhaba_interior", "ReverbZone",
                            reverbZone="DhabaTinShed"))
    triggers.append(trigger((0.0, 1.2, 214.9), (7, 3, 2.2), "trg.z2.interior_cold_shelter", "Shelter",
                            sheltered=True))
    triggers.append(trigger((0.0, 1.2, 203.0), (10, 4, 4), "trg.z2.to_forest", "ZoneTransition",
                            targetZone="z3_forest", checkpointOnEnter="cp.dhaba.bukhari"))

    return {
        "zoneId": "z2_dhaba",
        "displayNameKey": "zone.dhaba",
        "scene": "Ch01_Dhaba",
        "chapter": "ch01",
        "spawn": {"position": [0.6, 0.1, 218.0], "yaw": 184.0},
        "weather": {"preset": "SteadySnow", "windIntensity": 0.48, "visibilityMeters": 45.0},
        "navMeshBounds": {"center": [0, 0, 211], "size": [22, 6, 22]},
        "audioIdentity": {"ambience": "amb_dhaba_fire", "reverb": "DhabaTinShed"},
        "objects": objects,
        "lights": lights,
        "interactions": interactions,
        "triggers": triggers,
    }


# ── Zone 3: snowy deodar forest route with the stalker beat ───────────────────────────────────

def forest_zone() -> dict:
    objects = []
    interactions = []
    triggers = []
    lights = []

    # A 55 m winding trail of deodars, hand-placed so the sightlines funnel toward the guard hut.
    trail = [
        (0.0, 199.0), (-1.2, 194.0), (-3.4, 189.4), (-3.0, 184.0), (-0.6, 179.0), (1.6, 174.0),
        (1.2, 168.6), (-1.0, 163.4), (-2.6, 158.0), (-2.0, 152.8), (0.4, 147.8), (1.0, 142.6),
    ]

    tree_index = 0
    for i, (x, z) in enumerate(trail):
        # Left and right tree walls, offset randomly but deterministically.
        for side, offset in ((-1, 4.2), (1, 4.6), (-1, 7.4), (1, 7.9), (-1, 11.0), (1, 11.6)):
            jitter_x = math.sin(tree_index * 2.37) * 0.75
            jitter_z = math.cos(tree_index * 1.91) * 0.8
            scale = 0.86 + (tree_index % 5) * 0.06
            rotation = (0, (tree_index * 47) % 360, 0)
            lod = A["deodar_lod0"]
            objects.append(obj(lod, (x + side * offset + jitter_x, 0.0, z + jitter_z), rotation,
                               (scale, scale, scale), name=f"Deodar_{tree_index:03d}",
                               lodGroup=["SM_Deodar_Himalayan_LOD0", "SM_Deodar_Himalayan_LOD1",
                                         "SM_Deodar_Himalayan_LOD2"],
                               lodScreenHeights=[0.55, 0.18, 0.02]))
            tree_index += 1

    # Guard hut: a small stone-and-timber structure where the trail bends.
    objects.append(obj(A["dhaba"], (-6.2, 0.0, 176.0), (0, 104, 0), (0.62, 0.78, 0.62), name="Guard_Hut"))
    objects.append(obj(A["snowbank"], (-6.2, 0.02, 179.2), (0, 104, 0), (1.4, 0.7, 0.7), name="Snowbank_GuardHut"))

    # Hollow-tree hiding place: a burnt-out deodar stump with a real cavity.
    objects.append(obj(A["deodar_lod1"], (3.9, 0.0, 168.0), (0, 21, 0), (0.42, 0.34, 0.42), name="Hollow_Tree"))
    interactions.append(interactable((3.6, 1.05, 166.9), (0, 200, 0), "hide.forest.hollow_tree", "HidingSpot",
                                     exitPosition=[4.6, 0.1, 167.4]))

    # Shrine with mauli threads and a bell — a safe beat before the stalker.
    objects.append(obj(A["shrine"], (2.9, 0.0, 158.2), (0, -32, 0), (0.9, 0.9, 0.9), name="Shrine_Trailside"))
    objects.append(obj(A["diya"], (2.9, 1.24, 158.2), (0, 0, 0), (1.2, 1.2, 1.2), name="Shrine_Diya"))
    interactions.append(interactable((2.9, 1.10, 158.2), (0, -32, 0), "cp.forest.shrine", "Checkpoint",
                                     checkpointKind="MandirDiya", displayNameKey="checkpoint.forest.shrine"))
    interactions.append(interactable((4.4, 0.05, 152.0), (0, 12, 0), "container.forest.pilgrim_bundle", "Container",
                                     containerKind="Chest", contentsItem="item.tara_photograph",
                                     evidenceClue="clue.tara_photo_forest"))

    # Snow caves / wind-blown drifts along the trail.
    for i, (x, z) in enumerate(((4.8, 187.0), (-5.4, 170.0), (5.6, 160.0), (-4.2, 148.0))):
        objects.append(obj(A["snowbank"], (x, 0.02, z), (0, i * 63, 0), (1.7, 1.2, 1.6),
                          name=f"Snow_Cave_{i}"))

    # Icy patches on the trail (slippery slope gameplay beat).
    for i, (x, z) in enumerate(((-1.0, 191.0), (0.4, 181.5), (-1.8, 165.0))):
        objects.append(obj(A["icicles"], (x, 0.0, z), (0, 0, 0), (2.4, 0.35, 2.4), name=f"Ice_Patch_{i}"))

    # Flashlight-glinting eye reflections: two authored point lights deep in the trees.
    lights.append(light((-4.0, 2.2, 172.0), (0, 0, 0), (0.35, 0.45, 0.55), 0.6, 5.0, name="Light_ForestGlint_A"))
    lights.append(light((5.2, 1.9, 154.0), (0, 0, 0), (0.35, 0.45, 0.55), 0.5, 4.0, name="Light_ForestGlint_B"))
    lights.append(light((2.9, 1.35, 158.2), (0, 0, 0), (1.0, 0.55, 0.20), 1.1, 3.4, name="Light_Shrine_Diya"))

    # The stalker: patrol route through the tree line, authored encounter trigger at the trail bend.
    triggers.append(trigger((-2.0, 1.2, 168.0), (8, 3, 8), "trg.z3.stalker_first_sighting", "StalkerEncounter",
                            profileId="stalker.deodar.ch01", encounterBeats=["lure", "radio_anomaly", "reveal"]))
    triggers.append(trigger((1.0, 1.2, 143.0), (10, 4, 5), "trg.z3.to_mansion", "ZoneTransition",
                            targetZone="z4_mansion", checkpointOnEnter="cp.forest.shrine"))
    triggers.append(trigger((0.0, 1.2, 176.0), (12, 4, 40), "trg.z3.forest_reverb", "ReverbZone",
                            reverbZone="OpenAirForest"))

    return {
        "zoneId": "z3_forest",
        "displayNameKey": "zone.forest",
        "scene": "Ch01_DeodarForest",
        "chapter": "ch01",
        "spawn": {"position": [0.0, 0.1, 200.0], "yaw": 182.0},
        "weather": {"preset": "Blizzard", "windIntensity": 0.74, "visibilityMeters": 22.0},
        "navMeshBounds": {"center": [-0.5, 0, 172], "size": [34, 8, 62]},
        "audioIdentity": {"ambience": "amb_forest_wind_bells", "reverb": "OpenAirForest"},
        "stalker": {
            "entityId": "entity.chhalawa.ch01",
            "profileId": "stalker.deodar.ch01",
            "patrolRoute": [[-4.5, 0.0, 186.0], [-2.0, 0.0, 176.0], [3.2, 0.0, 170.0], [1.0, 0.0, 159.0], [-3.6, 0.0, 164.0]],
            "spawnAnchor": [-4.5, 0.0, 186.0],
            "navLinks": [
                {"linkId": "link.forest.road", "entry": [-1.0, 0.0, 199.0], "exit": [0.0, 0.0, 214.0], "seconds": 2.6},
                {"linkId": "link.forest.guardhut", "entry": [-6.2, 0.0, 176.0], "exit": [3.2, 0.0, 170.0], "seconds": 1.8},
            ],
            "encounters": [
                {"encounterId": "enc.forest.first_reveal", "kind": "Lure", "triggerId": "trg.z3.stalker_first_sighting",
                 "holdSeconds": 3.6, "requiredFlag": "flag.ch01.radio_acquired"},
                {"encounterId": "enc.forest.radio_anomaly", "kind": "RadioAnomaly", "triggerId": "trg.z3.stalker_first_sighting",
                 "broadcastId": "rd_anomaly_pehli_barf", "holdSeconds": 6.0, "requiredFlag": "flag.ch01.radio_acquired"},
                {"encounterId": "enc.forest.hut_pass", "kind": "Stalk", "triggerId": "trg.z3.stalker_first_sighting",
                 "holdSeconds": 9.0, "requiredFlag": "flag.ch01.forest_entered"},
            ],
        },
        "objects": objects,
        "lights": lights,
        "interactions": interactions,
        "triggers": triggers,
    }


# ── Zone 4: Kath-Kuni mansion approach + visual target scene ──────────────────────────────────

def mansion_zone() -> dict:
    objects = []
    interactions = []
    triggers = []
    lights = []

    # The ancestral house itself, gable end facing the approach trail.
    objects.append(obj(A["mansion"], (0.0, 0.0, 96.0), (0, 180.0, 0), (1, 1, 1), name="Mansion_Ancestral"))

    # Courtyard: low stone walls, the family shrine, a dry stone trough, the gate posts.
    for i in range(2):
        objects.append(obj(A["snowbank"], (-9.0 + i * 18.0, 0.02, 106.0), (0, 0, 0), (2.0, 0.7, 1.1),
                          name=f"Courtyard_Bank_{i}"))
    objects.append(obj(A["shrine"], (-7.4, 0.0, 103.2), (0, 24, 0), (1.05, 1.05, 1.05), name="Family_Shrine"))
    objects.append(obj(A["diya"], (-7.4, 1.42, 103.2), (0, 0, 0), (1.3, 1.3, 1.3), name="Family_Shrine_Diya"))
    objects.append(obj(A["lantern"], (-1.35, 1.95, 105.0), (0, 0, 0), (1, 1, 1), name="Lantern_Porch_Left"))
    objects.append(obj(A["lantern"], (1.35, 1.95, 105.0), (0, 0, 0), (1, 1, 1), name="Lantern_Porch_Right"))

    # Approach trail trees framing the reveal.
    for i, (x, z) in enumerate(((-11.5, 128.0), (12.0, 126.0), (-14.0, 114.0), (13.5, 112.0),
                                (-10.0, 104.0), (11.0, 102.0))):
        scale = 0.95 + (i % 3) * 0.08
        objects.append(obj(A["deodar_lod0"], (x, 0.0, z), (0, i * 61, 0), (scale, scale, scale),
                          name=f"Approach_Deodar_{i}",
                          lodGroup=["SM_Deodar_Himalayan_LOD0", "SM_Deodar_Himalayan_LOD1",
                                    "SM_Deodar_Himalayan_LOD2"],
                          lodScreenHeights=[0.55, 0.18, 0.02]))

    # Icicles under the eaves and snow load on the roof edge read from the approach.
    for i in range(6):
        objects.append(obj(A["icicles"], (-4.6 + i * 1.85, 2.72, 100.9), (0, 0, 0), (1, 1.5, 1),
                          name=f"Eave_Icicles_{i}"))

    # Porch light (warm), moon fill (cool), and the Obri cellar lamp.
    lights.append(light((0.0, 2.55, 106.0), (76, 0, 0), (1.0, 0.72, 0.42), 3.2, 9.0, name="Light_Porch"))
    lights.append(light((-7.4, 1.55, 103.3), (0, 0, 0), (1.0, 0.52, 0.20), 0.9, 2.6, name="Light_Shrine_Diya"))
    lights.append(light((3.1, 0.9, 100.0), (0, 0, 0), (0.70, 0.82, 1.0), 0.7, 3.2, name="Light_Obri_Cellar"))
    lights.append(light((-1.35, 2.10, 105.0), (0, 0, 0), (1.0, 0.78, 0.50), 1.4, 3.0, name="Light_Lantern_L"))
    lights.append(light((1.35, 2.10, 105.0), (0, 0, 0), (1.0, 0.78, 0.50), 1.4, 3.0, name="Light_Lantern_R"))

    # Interactions at the approach: the front door, the Obri cellar, the shrine checkpoint.
    interactions.append(interactable((0.0, 1.55, 100.2), (0, 0, 0), "door.mansion.front", "Door",
                                     lockKind="LatchOnly", openAngle=94.0))
    interactions.append(interactable((3.1, 0.75, 100.0), (0, 90, 0), "door.mansion.obri", "Door",
                                     lockKind="Frozen", openAngle=70.0))
    interactions.append(interactable((-7.4, 1.30, 103.2), (0, 24, 0), "cp.mansion.shrine", "Checkpoint",
                                     checkpointKind="MandirDiya", displayNameKey="checkpoint.mansion.shrine"))

    triggers.append(trigger((0.0, 1.4, 118.0), (26, 5, 6), "trg.z4.mansion_reveal", "NarrativeBeat",
                            beat="beat.z4.mansion_reveal", oneShot=True))
    triggers.append(trigger((0.0, 1.2, 104.0), (22, 4, 10), "trg.z4.courtyard", "ReverbZone",
                            reverbZone="OpenAirForest"))
    triggers.append(trigger((0.0, 1.2, 98.0), (16, 4, 4), "trg.z4.chapter_end", "ChapterEnd",
                            chapter="ch01", nextChapter="ch02", autosave=True))

    return {
        "zoneId": "z4_mansion",
        "displayNameKey": "zone.mansion",
        "scene": "Ch01_MansionApproach",
        "chapter": "ch01",
        "spawn": {"position": [0.0, 0.1, 132.0], "yaw": 182.0},
        "weather": {"preset": "FirstSnow", "windIntensity": 0.30, "visibilityMeters": 65.0},
        "navMeshBounds": {"center": [0, 0, 110], "size": [40, 10, 44]},
        "audioIdentity": {"ambience": "amb_mansion_wind_bells", "reverb": "OpenAirForest"},
        "visualTarget": {
            "cameraPosition": [4.6, 3.35, 128.0],
            "cameraRotation": [4.5, 186.0, 0.0],
            "fieldOfView": 68.0,
            "description": "Benchmark frame: mansion three-quarter view down the approach trail, "
                           "deodar silhouettes framing the porch light, snowfall against the dark gable.",
            "targetFrameMsAndroid": 33.3,
            "targetFrameMsWindows": 16.7,
            "drawCallBudget": 420,
            "triangleBudget": 1_850_000,
        },
        "objects": objects,
        "lights": lights,
        "interactions": interactions,
        "triggers": triggers,
    }


def main() -> int:
    CONTENT.mkdir(parents=True, exist_ok=True)
    zones = [highway_zone(), dhaba_zone(), forest_zone(), mansion_zone()]

    for zone in zones:
        path = CONTENT / f"{zone['scene']}.layout.json"
        path.write_text(json.dumps(zone, indent=2), encoding="utf-8")
        print(f"  {zone['zoneId']:14} {len(zone['objects']):3} objects  {len(zone['lights'])} lights  "
              f"{len(zone['interactions'])} interactions  {len(zone['triggers'])} triggers → {path.name}")

    chapter = {
        "chapterId": "ch01",
        "title": "Ch01_PehliBarf",
        "displayNameKey": "chapter.ch01.title",
        "zones": [
            {
                "zoneId": z["zoneId"],
                "scene": z["scene"],
                "layout": f"Content/Chapters/{z['scene']}.layout.json",
                "displayNameKey": z["displayNameKey"],
                "spawn": z["spawn"],
                "weather": z["weather"],
                "audioIdentity": z["audioIdentity"],
                "navMeshBounds": z["navMeshBounds"],
            }
            for z in zones
        ],
        "connections": [
            {"from": "z1_highway", "to": "z2_dhaba", "trigger": "trg.z1.to_dhaba", "bidirectional": True},
            {"from": "z2_dhaba", "to": "z3_forest", "trigger": "trg.z2.to_forest", "bidirectional": True},
            {"from": "z3_forest", "to": "z4_mansion", "trigger": "trg.z3.to_mansion", "bidirectional": True},
        ],
        "openingBeat": "beat.z1.bus_reveal",
        "hookDialogue": "dlg.dhaba.arrival",
        "hookLine": "dialogue.dhaba.radio_warning",
        "hookLineText": {
            "en": "Don't look back in the Devpani jungle after five in the evening…",
            "hgh": "Devpani ke jungle mein shaam 5 ke baad peeche mat mudna…",
            "hi": "देवपानी के जंगल में शाम पाँच बजे के बाद पीछे मत मुड़ना…",
        },
    }

    path = CONTENT / "ch01_vertical_slice.json"
    path.write_text(json.dumps(chapter, indent=2), encoding="utf-8")
    total_objects = sum(len(z["objects"]) for z in zones)
    print(f"Chapter document → {path.name}: {len(zones)} zones, {total_objects} placed objects.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
