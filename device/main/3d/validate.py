# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["cadquery==2.8.0"]
# ///
"""Checks the main housing against the KiCad board. Writes no files; a failed check exits non-zero."""

import itertools
import tempfile
from pathlib import Path

import cadquery as cq
import numpy as np

import jig
from housing import *  # noqa: F403
from housing import BOARD, PRINT, STL, board_location, cad, hardware, make, placements

bounds = cad.bounds


def placed_pcba(board):
    """Find reference solids by geometry, independent of KiCad STEP ordering."""
    objects = board.moved(board_location()).Solids()
    groups = {}
    for i, s in enumerate(objects):
        x, a, z, u, b, v = bounds(s)
        tag = "component"
        if abs(x - 119.25) < 0.001 and abs(u - USB_EDGE) < 0.001 and abs(z) < 0.001:
            tag = "board"
        elif abs(x - 108.25) < 0.001 and abs(u - 141.25) < 0.001:
            tag = "F1" if v > 60 else "gasket"
            assert abs((z if tag == "gasket" else v - 39) - SEAT) < 0.001
            assert min(abs(-(a + b) / 2 - y) for _, y in F1) < 0.001
        elif abs(x - 106.7541) < 0.001 or (abs(x - 122.25) < 0.001 and abs(z + 1) < 0.001):
            tag = "shunt"
        elif abs(x - (CELL_EDGE - 2 * CELL_RADIUS)) < 0.001 and abs(u - CELL_EDGE) < 0.001:
            tag = "cell"
        elif abs(u - USB_FACE) < 0.001:
            tag = "USB"
        elif abs(b + 75.4) < 0.001:
            tag = "J1" if x > 150 else "J2"
        elif any(abs((x + u) / 2 - c) < 0.001 and abs((a + b) / 2 + d) < 0.001 for c, d in LEDS):
            tag = "LED"
        groups[f"{tag}:{i}"] = s
    for tag, count in {
        "board": 1,
        "shunt": 5,
        "gasket": 2,
        "F1": 2,
        "cell": 1,
        "USB": 1,
        "J1": 1,
        "J2": 1,
        "LED": 2,
    }.items():
        assert sum(k.startswith(tag + ":") for k in groups) == count, tag
    assert len(groups) >= 498, "Missing components in PCB export"
    return groups


def check_fit(parts, hardware, pcba):
    """Fit and clearance checks. Board-internal pairs are skipped; touching is allowed."""
    shapes = {**pcba, **parts}
    for n, g in hardware.items():
        shapes.update({f"{n}:{i}": s for i, s in enumerate(g.Solids())})
    boxes = {n: bounds(s) for n, s in shapes.items()}
    report = {
        "pcba_solids": len(pcba),
        "added_solids": len(shapes) - len(pcba),
        "pairs": 0,
        "boolean_tests": 0,
        "collisions": [],
        "probes_mm": {},
        "gap_mm": {},
    }

    def check(a, s, b, t):
        report["pairs"] += 1
        c, d = boxes[a], boxes[b]
        if any(min(c[i + 3], d[i + 3]) - max(c[i], d[i]) < 1e-6 for i in range(3)):
            return
        report["boolean_tests"] += 1
        vol = sum(abs(k.Volume()) for k in s.intersect(t).Solids())
        if vol > 1e-6:
            report["collisions"].append([a, b, round(vol, 7)])

    for i, (name, s) in enumerate(shapes.items()):
        if name not in pcba:
            for other, t in list(shapes.items())[:i]:
                check(name, s, other, t)
    report["assembly_pairs"] = report["pairs"]
    report["assembly_boolean_tests"] = report["boolean_tests"]
    print("Parts checked", report, flush=True)

    def probe(name, fixture, omit=()):
        boxes[name] = bounds(fixture)
        report["probes_mm"][name] = [round(v, 4) for v in boxes[name]]
        for n, t in shapes.items():
            if n.split(":")[0] not in omit:
                check(name, fixture, n, t)

    # The connector faces stand proud of every wall at the harness face.
    y_face = {k: -boxes[k][4] for k in pcba if k.split(":")[0] in ("J1", "J2")}
    assert all(abs(y - 75.4) < 1e-4 for y in y_face.values())
    assert abs(-boxes["tray"][4] - FRONT) < 1e-4 and abs(-boxes["cover"][4] - FRONT) < 1e-4
    assert abs(-boxes["panel"][4] - FRONT) < 1e-4
    probe("front_approach", block(143.01, 188, 30, FRONT-0.001, -14, 23), ("J1","J2"))
    report["envelope_mm"] = {
        "connector_faces_y": y_face, "wall_y": [FRONT, REAR],
        "wall_depth": round(REAR-FRONT,4), "ports_proud": round(FRONT-75.4,4),
        "incl_F1_pad_depth": round(REAR + boxes["panel"][4],4),
        "F1_pad_y": round(-boxes["panel"][4],4),
    }
    # Harness envelopes in front of the connectors.
    probe("J1_front", block(154.0, 165.2, 41, 75.39, 1.2, 15.45))
    probe("J2_front", block(143.4, 149.95, 41, 75.39, 1.2, 15.45))
    plug = block(*PLUG)
    probe("J4_overmold", plug)
    # Light path and rod insertion of each LED.
    for ref, (x, y) in zip(("D6", "D7"), GUIDES):
        probe(ref + "_axis", pin(x, y, 2.7013, 25, ROD_D), ("PMMA_" + ref,))
        probe(ref + "_insertion", pin(x, y, ROD_END, SEAT + ROD_LENGTH, ROD_D), ("PMMA_" + ref,))
    # All three board screws stay installed when the cover is lifted.
    opened = ("cover", "M3_lid", "M3_rear", "M3_right", "M3_outer", "PMMA_D6", "PMMA_D7")
    # Verify each M3 through the actual head, socket, counterbore and insert.
    seats = {}
    inserts = [s for key, group in hardware.items() if key.startswith("M3_")
               and key.endswith("_insert") for s in group.Solids()]
    assert len(inserts) == 7
    for group, (points, length, top, bottom) in SHELL_FASTENERS.items():
        owner = parts["panel" if group == "M3_panel" else "cover"]
        actual = []
        for bolt in hardware[group].Solids():
            x0, y0, z0, x1, y1, z1 = bounds(bolt)
            x, y = (x0 + x1) / 2, -(y0 + y1) / 2
            assert abs(x1 - x0 - HEAD_D) < 1e-4 and abs(z1 - HEAD_TOP) < 1e-4
            assert abs(HEAD_SEAT - z0 - length) < 1e-4 and 0.2 < SEAT - z1 < 0.4 + 1e-6
            insert, = [s for s in inserts if math.hypot(s.Center().x-x, s.Center().y+y)<1e-4]
            assert abs(bounds(insert)[5] - top) < 1e-4
            insert_length = top - bounds(insert)[2]
            assert abs(insert_length - (TAB_INSERT if group == "M3_lid" else M3_INSERT)) < 1e-5
            assert top - z0 >= insert_length - SHORT_END - 1e-6 and z0 - bottom > 0.4
            actual.append([round(x, 4), round(y, 4)])
        assert sorted(actual) == sorted([round(x, 4), round(y, 4)] for x, y in points)
        for i, (x, y) in enumerate(points):
            name = "outer_tool" if group == "M3_outer" else f"{group}_{i+1}_tool"
            probe(name, pin(x, y, SEAT + 0.001, 65, 7.0), (group,))
            flat = subtract(pin(x, y, HEAD_SEAT - 1.79, HEAD_SEAT, HEAD_D),
                            pin(x, y, HEAD_SEAT - 2, HEAD_SEAT + 1, M3_CLEARANCE))
            assert flat.cut(owner).Volume() < 1e-6, name
            assert counterbore(x, y).intersect(owner).Volume() < 1e-6, name
            # A continuous 1.2 mm collar just beneath the top bevel.
            z = SEAT - 0.31
            ring = subtract(pin(x, y, z - 0.2, z, BORE_DIA + 2.4),
                            pin(x, y, z - 0.3, z + 0.1, BORE_DIA))
            assert ring.cut(owner).Volume() < 1e-6, name
        seats[group] = dict(centres=actual, length=length,
                            penetration=round(top - HEAD_SEAT + length, 4),
                            bottom_gap=round(HEAD_SEAT - length - bottom, 4))
    report["M3_seats_mm"] = {
        "bolts": seats, "insert_count": len(inserts), "edge_inset": CORNER_INSET,
        "head_diameter": HEAD_D, "head_height": HEAD_H, "counterbore_diameter": BORE_DIA,
        "counterbore_depth": BORE_DEPTH, "head_recess": round(SEAT - HEAD_TOP, 4),
        "clearance_diameter": M3_CLEARANCE,
    }
    # Keep every edge at the top of the lid square, including the corner radii.
    for face in parts["cover"].Faces():
        if bounds(face)[5] < SEAT - 1e-5:
            continue
        assert face.geomType() in ("PLANE", "CYLINDER")
        assert min(abs(face.normalAt().z), 1 - abs(face.normalAt().z)) < 1e-6
    pad_slice = block(149, 156, 167, 168, DECK + 0.5, LEDGE - 0.5)
    tab_slice = block(130, 133, TAB[1] - 1, TAB[1] + 1, LEDGE + 0.5, SEAT)
    # The USB step slice ends where the next lap starts.
    step_slice = block(186, 187, 126, SIDE_STEP_Y + 2, OUTER_SEAT + 0.25, SIDE_TOP - 0.25)
    seams = report["joint_gaps_mm"] = {
        "centre_tab": round(parts["panel"].intersect(tab_slice).distance(
            parts["cover"].intersect(tab_slice)), 4),
        "shared_post": round(parts["panel"].intersect(pad_slice).distance(
            parts["cover"].intersect(pad_slice)), 4),
        "usb_step": round(parts["tray"].intersect(step_slice).distance(
            parts["cover"].intersect(step_slice)), 4),
    }
    assert all(gap == JOINT_GAP for gap in seams.values()), seams
    report["rear_wall_mm"] = {
        "width": round(USB_OUTER_X - PAD_X1 - JOINT_GAP, 4),
        "height": round(SEAT - SIDE_TOP, 4),
        "thickness": round(REAR - BACK_INNER, 4),
    }
    # The straight runs of both side walls must match in the actual parts.
    walls = report["side_wall_thickness_mm"] = {}
    for part, x, z in (("tray", 120, -5), ("tray", 172, -5), ("cover", 172, 12)):
        line = block(x - 0.05, x + 0.05, 60, 185, z - 0.05, z + 0.05)
        runs = sorted((-bounds(v)[4], -bounds(v)[1]) for v in parts[part].intersect(line).Solids())
        pair = [round(runs[0][1] - FRONT, 4), round(REAR - runs[-1][0], 4)]
        assert runs[0][0] - FRONT < 1e-4 and pair == [SIDE_WALL, SIDE_WALL], (part, x, pair)
        walls[f"{part}_x{x}"] = pair
    # Measure the two margins at the front face in increasing drawing X.
    jambs = {"J2": (PANEL_END, J2_RIGHT), "J1": (J1_LEFT, J1_RIGHT)}
    front_gaps, latch_gaps = {}, {}
    for ref, (xmin, xmax) in jambs.items():
        open_top = J2_OPEN_TOP if ref == "J2" else J1_LATCH_TOP
        body = next(s for n, s in pcba.items() if n.startswith(ref + ":"))
        face = bounds(body.intersect(block(140, 170, FRONT, FRONT_INNER, 1.6, open_top)))
        # The latch channel through the wall up to the rear stop.
        x = LATCH_X[ref]
        if ref == "J1":
            x0, x1 = x - J1_LATCH_WIDTH / 2, x + J1_LATCH_WIDTH / 2
            shoulder_open = MOLEX_OPEN_TOP
            bands = [(x0 - 0.60, x0, shoulder_open), (x0, x1, open_top),
                     (x1, x1 + 0.60, shoulder_open)]
        else:
            x0, x1 = xmin, xmax
            shoulder_open = open_top
            # Exclude the assembly seam from the roof width.
            bands = [(J2_COVER_EDGE, x1, open_top)]
        ramp = body.intersect(block(xmin, xmax, FRONT, 79.65, MOLEX_OPEN_TOP, open_top))
        left, _, _, right, _, top = bounds(ramp)
        assert abs((left + right) / 2 - x) < 1e-5
        assert min(left - x0, x1 - right) >= 0.40 - 1e-5
        assert open_top - top >= 3.60 - 1e-5
        stop_y = 88.20 if ref == "J1" else 79.65
        path = block(x0, x1, FRONT - 0.2, stop_y, MOLEX_OPEN_TOP, open_top)
        assert path.intersect(parts["cover"]).Volume() < 1e-6
        if ref == "J2":
            # No steps at the ends, even below the locking ramp.
            full = block(xmin, xmax, FRONT, stop_y, OUTER_SEAT, open_top)
            for part in ("cover", "panel"):
                assert full.intersect(parts[part]).Volume() < 1e-6
        for a, b, z in bands:
            gauge = block(a, b, FRONT, FRONT_INNER, MOLEX_SHOULDER, z)
            assert gauge.intersect(parts["cover"]).Volume() < 1e-6
            assert block(a, b, FRONT, FRONT_INNER, z, z + 0.2).cut(parts["cover"]).Volume() < 1e-6
        # At J2 both flat shoulders are exposed up to the ramp itself.
        u, v = (x0, x1) if ref == "J1" else (left, right)
        shoulders = body.intersect(block(xmin, u, FRONT, FRONT_INNER, PCB_SEAT, open_top).fuse(
            block(v, xmax, FRONT, FRONT_INNER, PCB_SEAT, open_top)))
        assert abs(bounds(shoulders)[5] - MOLEX_SHOULDER) < 1e-5
        latch_gaps[ref] = {
            "centre_x": round((x0 + x1) / 2, 4), "ramp_centre_x": x,
            "full_width": ref == "J2", "width": round(x1 - x0, 4), "height_above_pcb": round(open_top - PCB_SEAT, 4),
            "ramp_side_gaps": [round(x0_gap, 4) for x0_gap in (left - x0, x1 - right)],
            "ramp_top_gap": round(open_top - top, 4),
            "shoulder_height_above_pcb": round(shoulder_open - PCB_SEAT, 4),
            "nominal_shoulder_gap": round(shoulder_open - MOLEX_SHOULDER, 4),
            "shoulder_top_gap": round(shoulder_open - bounds(shoulders)[5], 4),
        }
        front_gaps[ref] = [round(face[0] - xmin, 4), round(xmax - face[3], 4)]
    assert front_gaps == {"J2": [0.65, 0.50], "J1": [0.50, 0.50]}
    report["molex_face_mm"] = dict(front_gaps, web=round(J1_LEFT - J2_RIGHT, 4))
    report["molex_face_mm"]["latches"] = latch_gaps
    # Both sides of the J2 plane along the straight leg, up to its return at Y=123.4.
    for part, y0, z0, z1 in (("cover", FRONT_INNER, DIVIDER_Z, LIP), ("tray", FRONT_INNER, FLOOR, -1.2)):
        leg = block(J2_RIGHT, DIVIDER_RIGHT, y0, 123.4, z0, z1)
        assert leg.cut(parts[part]).Volume() < 1e-6
        outside = block(J2_RIGHT - 0.10, J2_RIGHT, y0, 123.4, z0, z1)
        assert outside.intersect(parts[part]).Volume() < 1e-6
    report["divider_mm"] = {
        "j2_face_x": J2_RIGHT, "long_width": round(DIVIDER_RIGHT - J2_RIGHT, 4),
        "j1_step": round(J1_LEFT - DIVIDER_RIGHT, 4), "cover_z": DIVIDER_Z,
        "web_to_front_step": round(DIVIDER_Z - OUTER_SEAT, 4),
        "web_to_nominal_pcb": round(DIVIDER_Z - PCB_SEAT, 4),
        "j2_to_ledge_step": round(J2_OPEN_TOP - LEDGE, 4),
    }
    side = report["side_wall_mm"] = {
        "step_y": round(SIDE_STEP_Y, 4), "rear_y": SIDE_END,
        "low_top_z": OUTER_SEAT, "low_cover_z": OUTER_SEAT,
        "high_top_z": round(SIDE_TOP, 4), "high_cover_z": round(SIDE_TOP, 4),
        "step_gap_y": JOINT_GAP, "withdrawal_clearance": {},
    }
    for ref, coords in SIDE_EXITS.items():
        gauge = block(*coords)
        probe(ref + "_exit", gauge, opened)
        clearance = gauge.distance(parts["tray"])
        assert clearance >= 0.50 - 1e-6
        side["withdrawal_clearance"][ref] = round(clearance, 4)
    # The low side wall is solid to the corner apart from the corner bore and the lap step.
    for part, y1, z0, z1, bore_d in (
        ("tray", SIDE_STEP_Y, OUTER_SEAT - 0.4, OUTER_SEAT, M3_POCKET),
        ("cover", SIDE_STEP_Y - JOINT_GAP, OUTER_SEAT, SIDE_TOP, M3_CLEARANCE),
    ):
        land = block(185, USB_OUTER_X, 79.65, y1, z0, z1)
        bore = join(pin(*OUTER, z0 - 1, z1 + 1, bore_d),
                    pin(*OUTER, 0, PRESS_Z, NOSE_POCKET))
        assert abs(land.cut(bore).cut(*lap_steps()).cut(parts[part]).Volume()) < 1e-6
    # Planar tray-cover contact, rear bolt boss included.
    def lands(part, z, sign):
        return [f for f in parts[part].Faces() if f.geomType() == "PLANE"
                and abs(f.Center().z - z) < 1e-6 and sign * f.normalAt().z > 0.99999]

    def contact_area(z):
        return sum(a.intersect(b).Area() for a in lands("tray", z, 1)
                   for b in lands("cover", z, -1))

    side["minimum_seam"] = round(parts["tray"].distance(parts["cover"]), 5)
    assert side["minimum_seam"] == 0
    side["contact_area_mm2"] = {
        "front_and_low_side": round(contact_area(OUTER_SEAT), 4),
        "usb_rear_and_post": round(contact_area(SIDE_TOP), 4),
    }
    assert len(lands("cover", OUTER_SEAT, -1)) == 2  # J1/J2 web and front/side wall
    assert min(side["contact_area_mm2"].values()) > 120
    # Inside the laps both parts meet on the outer rim.
    for x, y, z in [(176, FRONT + 0.7, OUTER_SEAT), (RIGHT - 0.7, 87, OUTER_SEAT),
                    (RIGHT - 0.7, 110, OUTER_SEAT), (RIGHT - 0.7, 155, SIDE_TOP),
                    (173, REAR - 0.7, SIDE_TOP), (185.95, 164.85, SIDE_TOP)]:
        for part, sign in [("cover", 1), ("tray", -1)]:
            end = z + sign * 0.4
            gauge = pin(x, y, min(z, end), max(z, end), 1.0)
            assert gauge.cut(parts[part]).Volume() < 1e-7, (part, x, y)
    lap = report["lap_joint_mm"] = {
        "lip_width": LAP_W, "lip_height": LAP_H, "gap": LAP_GAP, "tip_chamfer": LAP_CHAMFER,
        "deck_contact_area_mm2": round(sum(a.intersect(b).Area() for a in lands("tray", DECK, 1)
                                           for b in lands("panel", DECK, -1)), 4),
        "spans": {},
    }
    for name, wall, a0, a1, plane, upper in LAP_SPANS:
        thick = LAP_WALLS[wall][2]
        mid = (a0 + a1) / 2
        # Widths from thin slices at mid-span, above the tip chamfer.
        rim = parts["tray"].intersect(lap_box(wall, mid - 0.05, mid + 0.05, -0.1, thick + LAP_GAP,
                                              plane - 0.15, plane - 0.05)).Volume() / 0.01
        lip = parts[upper].intersect(lap_box(wall, mid - 0.05, mid + 0.05, -0.1, thick + LAP_GAP,
                                             plane - 0.25, plane - 0.15)).Volume() / 0.01
        assert abs(rim - (thick - LAP_W - LAP_GAP)) < 1e-4 and rim >= LAP_W - 1e-6, (name, rim)
        assert abs(lip - LAP_W) < 1e-4, (name, lip)
        # Lip to rim, step floor and inner face.
        slab = lap_box(wall, mid - 1, mid + 1, -0.1, thick + LAP_GAP + 0.1, plane - 2.5, plane - 0.001)
        gap = parts[upper].intersect(slab).distance(parts["tray"].intersect(slab))
        assert abs(gap - LAP_GAP) < 1e-5, (name, gap)
        lap["spans"][name] = {
            "upper": upper, "plane_z": round(plane, 4), "step_from": round(a0, 4), "step_to": round(a1, 4),
            "lip_length": round(a1 - a0 - 2 * LAP_GAP, 4), "wall": thick, "rim": round(rim, 4),
        }
    lap["lip_length_total"] = round(sum(s["lip_length"] for s in lap["spans"].values()), 4)
    # Without bolts each upper part stops on the laps 0.20 mm out in every direction.
    lap["free_play"] = {}
    for upper, other in (("cover", "panel"), ("panel", "cover")):
        fixed = parts["tray"].fuse(parts[other])
        for label, dx, dy in (("+X", 1, 0), ("-X", -1, 0), ("+Y", 0, 1), ("-Y", 0, -1)):
            common = [parts[upper].translate((dx * d, -dy * d, 0)).intersect(fixed).Volume()
                      for d in (LAP_GAP - 0.01, LAP_GAP + 0.01)]
            assert common[0] < 1e-6 < common[1], (upper, label, common)
            lap["free_play"][upper + label] = LAP_GAP
    probe("J5_top", block(144.51, 149.99, 141.52, 149.66, 1.61, 50), opened)
    for i, (x, y) in enumerate(PCB):
        probe(f"H{i + 1}_tool", pin(x, y, 1.61, 50, 5.75), opened + ("M25_pcb",))
    for i, (x, y) in enumerate(MOUNT_ENDS):
        probe(f"foot_{i + 1}_tool", pin(x, y, MOUNT_SEAT + 0.01, 55, 11))
    for dz in (0.2, 0.5, 2, 5, 10, 15, 20, 25):
        lid = cq.Compound.makeCompound([parts["cover"], hardware["PMMA_D6"], hardware["PMMA_D7"]])
        probe(f"cover_lift_{dz}", lid.translate((0, 0, dz)), opened)
    for tag, part in [
        ("cell", "cover"),
        ("F1", "tray"),
        ("shunt", "tray"),
        ("shunt", "panel"),
        ("J2", "tray"),
        ("J1", "cover"),
        ("USB", "cover"),
        ("LED", "cover"),
    ]:
        report["gap_mm"][tag + "__" + part] = round(
            min(parts[part].distance(s) for k, s in pcba.items() if k.startswith(tag + ":")), 5
        )
    for key in ["J1", "J2", "USB", "LED", "shunt", "F1", "board"]:
        group = [s for n,s in pcba.items() if n.startswith(key + ":")]
        if key in ("J1", "J2", "USB", "LED", "board"):
            report["gap_mm"][key+"__cover"] = round(min(s.distance(parts["cover"]) for s in group),5)
        if key in ("LED", "USB"):
            for ref in ("D6", "D7"):
                rod = hardware["PMMA_" + ref]
                report["gap_mm"][key+"__"+ref] = round(min(s.distance(rod) for s in group),5)
    studs = sorted([s for k,s in pcba.items() if k.startswith("F1:")],key=lambda s:-s.Center().y)
    pads = sorted([s for k,s in pcba.items() if k.startswith("shunt:") and s.Volume()>4000],key=lambda s:-s.Center().y)
    # RADLOK end margins against the panel strip before the step.
    joint = report["flange_joint_mm"] = {}
    joint["contact_area_mm2"] = round(sum(
        a.intersect(b).Area() for a in lands("panel", LEDGE, 1)
        for b in lands("cover", LEDGE, -1)
    ), 4)
    for index, (label, stud) in enumerate(zip(("INV", "BAT"), studs, strict=True)):
        _, ymin, _, xmax, ymax, _ = bounds(stud)
        outer = -ymax - FRONT if not index else REAR + ymin
        cy = F1[index][1]
        strip = block(140, 149, cy - 0.5, cy + 0.5, LEDGE + 0.1, SEAT - 0.5)
        edge = bounds(parts["panel"].intersect(strip))[3]
        lip = bounds(parts["cover"].intersect(strip))[0]
        assert abs(edge - xmax - outer) < 1e-5
        assert abs(lip - edge - JOINT_GAP) < 1e-5
        # The seam must keep the same width through the top face.
        rim = block(140, 149, cy - 0.5, cy + 0.5, SEAT - 0.05, SEAT)
        for key, axis, coord in (("panel", 3, edge), ("cover", 0, lip)):
            assert abs(bounds(parts[key].intersect(rim))[axis] - coord) < 1e-5
        # Check a continuous flat bearing strip, including the tongue area.
        start, end = (FRONT, TAB[1]) if not index else (TAB[1], REAR)
        for part, lo, hi in (("panel", LEDGE - 0.2, LEDGE), ("cover", LEDGE, LEDGE + 0.2)):
            pad = block(lip, PANEL_END, start, end, lo, hi)
            assert pad.cut(parts[part]).Volume() < 1e-6, (label, part)
        joint[label] = {
            "end_margin": round(outer, 4), "panel_margin": round(edge - xmax, 4),
            "joint_gap": round(lip - edge, 4), "ledge_width": round(PANEL_END - edge, 4),
            "bearing_width": round(PANEL_END - lip, 4),
        }
    report["M10_mm"] = []
    for (x,y), stud, pad in zip(F1, studs, pads, strict=True):
        tip = bounds(stud)[2]
        base = bounds(pad)[2]
        assert abs(base - SHUNT_BASE) < 0.0001 and abs(-stud.Center().y-y)<1.0
        report["M10_mm"].append({
            "xy":[x,y], "length_below_shunt":round(base-tip,4),
            "nut_excess_NL10":round(base-tip-10.5,4), "tip_to_floor":round(tip-FLOOR,4),
            "stud_shunt_common_mm3":round(sum(abs(v.Volume()) for v in pad.intersect(stud).Solids()),6),
            "end_to_shunt_edge_NL10sp":round(min(abs(-bounds(pad)[j]-y) for j in [1,4])-10.5,4),
        })
        # Larger washer pair and flange nut envelopes.
        for size, d, z, h in (("NL10sp",21,base-2.5,2.5), ("flange",21.8,base-12.5,10)):
            ring = subtract(pin(x,y,z,z+h,d),pin(x,y,z-1,z+h+1,10.5))
            probe(f"{size}_{y}",ring,("M10_NL10_pair","M10_nut"))
    screws = hardware["M25_pcb"].Solids()
    assert len(screws) == len(PCB) == 3
    for i, (x, y) in enumerate(PCB, 1):
        bolt, = (s for s in screws if math.hypot(s.Center().x - x, s.Center().y + y) < 0.001)
        clearance = bolt.distance(parts["cover"])
        assert clearance >= 0.5
        report["gap_mm"][f"H{i}_head_to_cover"] = round(clearance, 5)
        if i == 3:
            depth = -bounds(bolt)[2]
            assert 0 < depth < H3_PILOT_DEPTH
            report["H3_mm"] = {
                "screw_length": PCB_SCREW_LENGTH,
                "nominal_engagement": round(depth, 4),
                "pilot_bottom_clearance": round(H3_PILOT_DEPTH - depth, 4),
            }
    roof_patch = pin(*POS["H3"], LIP, SEAT, 5.5)
    assert abs(roof_patch.intersect(parts["cover"]).Volume() - roof_patch.Volume()) < 1e-5
    report["gap_mm"]["shroud_to_USB_window_y"] = round(USB_Y - USB_WINDOW[0] / 2 - GUIDE_REAR, 4)
    assert report["gap_mm"]["shroud_to_USB_window_y"] >= 4.76
    septum = round(math.dist(*GUIDES) - BORE_D, 5)
    assert septum >= 0.8
    for led, guide in zip(LEDS, GUIDES):
        assert math.dist(led, guide) < ROD_D / 2 - 0.9
    h1 = next(s for s in screws if math.hypot(s.Center().x - POS["H1"][0], s.Center().y + POS["H1"][1]) < 0.001)
    report["gap_mm"]["H1_head_to_D6_rod"] = round(h1.distance(hardware["PMMA_D6"]), 5)
    # Check the divider, its outer return and the straight side at their lower ends.
    mid_y = sum(y for _, y in GUIDES) / 2
    for x, y in ((181.0, mid_y), (184.60, mid_y + 2), (186.50, mid_y)):
        lower_edge = parts["cover"].intersect(block(x-.1, x+.1, y-.1, y+.1, 0, GUIDE_BOTTOM))
        assert abs(bounds(lower_edge)[2] - SIDE_TOP) < 1e-5
    report["light_guides_mm"] = {
        "divider_z": GUIDE_SKIRT_Z, "side_wall_z": SIDE_TOP, "bore_bottom_z": GUIDE_BOTTOM,
        "rod_diameter": ROD_D, "length": ROD_LENGTH, "bore": BORE_D,
        "led_pitch": round(math.dist(*LEDS), 5),
        "pitch": round(math.dist(*GUIDES), 5), "septum": round(septum, 5),
    }
    substrate = next(b for n, b in boxes.items() if n.startswith("board:"))
    pcb_solid = next(s for n, s in pcba.items() if n.startswith("board:"))
    j1 = next(s for n, s in pcba.items() if n.startswith("J1:"))
    gaps = report["gap_mm"]
    shell = next(s for n, s in pcba.items() if n.startswith("USB:"))
    tray_wall = parts["tray"]
    # Measure the complete band at PCB mid-height below the opening.
    band = tray_wall.intersect(usb_span(184, 189, USB_POCKET_W, 0.7, 0.9))
    assert abs(band.Volume() - USB_POCKET_W * 0.2 * USB_WALL) < 1e-6
    assert abs(bounds(band)[0] - (USB_OUTER_X - USB_WALL)) < 1e-6
    j4 = report["J4_mm"] = {
        "opening": USB_WINDOW, "radius": USB_RADIUS, "board_extension_xy": [2.70, 12.0],
        "wall_width": USB_POCKET_W, "wall_thickness": round(bounds(band)[3] - bounds(band)[0], 4),
        "shell_proud": round(bounds(shell)[3] - USB_OUTER_X, 4),
        "shell_to_tray": round(shell.distance(tray_wall), 4),
        "shell_to_cover": gaps["USB__cover"],
        "board_end_gap": round(bounds(band)[0] - substrate[3], 4),
        "plug_to_wall": round(min(plug.distance(s) for s in (tray_wall, parts["cover"])), 4),
    }
    assert min(j4[k] for k in ("shell_to_tray", "shell_to_cover", "board_end_gap")) >= 0.30
    assert j4["plug_to_wall"] >= 0.1 and j4["wall_thickness"] == USB_WALL
    gaps["outer_insert__board"] = round(hardware["M3_outer_insert"].distance(pcb_solid), 5)
    gaps["outer_screw__board"] = round(hardware["M3_outer"].distance(pcb_solid), 5)
    lower, upper = (corner_support(upper=u) for u in (False, True))
    # Check the actual round end faces. At PCB height only the screw passes.
    area = lower.translate((0, 0, 0.01)).intersect(pcb_solid).Volume() / 0.01
    assert area > 4.0 and lower.distance(pcb_solid) < 1e-6, area
    assert upper.distance(pcb_solid) > 0.15
    for post, key, diameter in [(lower, "tray", M3_POCKET), (upper, "cover", M3_CLEARANCE)]:
        section = post.cut(pin(*OUTER, FLOOR - 1, LIP + 1, diameter))
        if key == "cover":
            section = section.cut(counterbore(*OUTER))
        assert section.cut(parts[key]).Volume() < 1e-5, key
    for xy, dia, top in [(p, LEFT_D, DECK) for p in FIXED[:3]]:
        wall = subtract(pin(*xy, FLOOR, top, dia), pin(*xy, FLOOR - 1, top + 1, M3_POCKET))
        assert wall.cut(parts["tray"]).Volume() < 1e-5, xy
    # The deeper USB-side hole keeps its full post wall and a closed bottom.
    for xy in SERVICE:
        wall = subtract(pin(*xy, FLOOR, SIDE_TOP, M3_POST_D),
                        pin(*xy, FLOOR - 1, SIDE_TOP + 1, M3_POCKET))
        assert wall.cut(parts["tray"]).Volume() < 1e-5, xy
        assert pin(*xy, BOTTOM, OUTER_FLOOR, M3_POCKET).cut(parts["tray"]).Volume() < 1e-6, xy
    # Check the full wall and a thin ring outside each post down to the floor.
    posts = report["pcb_posts_mm"] = {}
    for i, (xy, d) in enumerate(zip(PCB, PCB_POST_D, strict=True), 1):
        cyl = pin(*xy, FLOOR, 0, d)
        wall = cyl.cut(pin(*xy, FLOOR - 1, 1, PCB_PILOT_D))
        ring = pin(*xy, FLOOR, 0, d + 0.1).cut(cyl)
        assert wall.cut(parts["tray"]).Volume() < 1e-6, xy
        assert ring.intersect(parts["tray"]).Volume() < 1e-6, xy
        posts[f"H{i}"] = {"diameter": d, "pilot": PCB_PILOT_D,
                          "wall": round((d - PCB_PILOT_D) / 2, 4), "height": -FLOOR}
    for stop in j1_stops():
        assert len(stop.Faces()) == 6 and stop.cut(parts["tray"]).Volume() < 1e-6
    # The tray wall is solid under the plate, no notch through the plate.
    pad = rear_pad().cut(pin(*REAR_JOINT, DECK - 7.2, DECK + 1, M3_POCKET))
    plate = block(PAD_X0, PAD_X1, PAD_FRONT, REAR, DECK, LEDGE).cut(
        pin(*REAR_JOINT, DECK - 1, LEDGE + 1, M3_CLEARANCE))
    for support, part in ((pad, "tray"), (plate, "panel")):
        assert support.cut(parts[part]).Volume() < 1e-6, part
    report["rear_support_mm"] = {
        "xy": REAR_JOINT, "width": round(PAD_X1 - PAD_X0, 4),
        "depth": round(REAR - PAD_FRONT, 4), "height": round(DECK - FLOOR, 4),
        "plate": round(LEDGE - DECK, 4), "unsupported_post": 0,
        "seat_area_mm2": round((PAD_X1 - PAD_X0) * (REAR - PAD_FRONT)
                               - math.pi * (M3_POCKET / 2) ** 2, 4),
    }
    check_inserts(parts, report)
    near_corner = [s for n, s in pcba.items() if not n.startswith("board:")
                   and boxes[n][3] > 175 and boxes[n][4] > -88 and boxes[n][0] < 187]
    nearest = min(min(s.distance(t) for t in (lower, upper)) for s in near_corner)
    assert nearest > 0.70, nearest
    report["corner_clamp_mm"] = {
        "post_diameter": NOSE_D, "tray_post_diameter": CORNER_D, "overlap_area_mm2": round(area, 4), "rigid_gap": PRESS_Z,
        "nominal_board_stack": PCB_SEAT, "nominal_lift": round(PRESS_Z - PCB_SEAT, 4),
        "nearest_component": round(nearest, 5),
    }
    gaps["J1_stops__board"] = [round(s.distance(pcb_solid), 5) for s in j1_stops()]
    gaps["J1_stops__J1"] = [round(s.distance(j1), 5) for s in j1_stops()]
    left, right, rear = j1_brace()
    gaps["J1_shoulders__J1"] = [round(s.distance(j1), 5) for s in (left, right)]
    gaps["J1_rear__J1"] = round(rear.distance(j1), 5)
    shunt_parts = [s for k, s in pcba.items() if k.startswith("shunt:")]
    # Tab: full root at the divider, closed hole bottom, screw tip clear of the shunt.
    strip = block(LAND_INNER_X, J2_RIGHT, TAB[1] - 5.6, TAB[1] + 5.6, LEDGE, LIP)
    root = block(LAND_INNER_X, J2_RIGHT, 123.4, 125, LEDGE, LIP)
    assert strip.cut(root).intersect(parts["cover"]).Volume() < 1e-6
    assert root.cut(parts["cover"]).Volume() < 1e-6
    assert TAB[1] == FIXED[1][1]
    floor = pin(*TAB, DECK, TAB_BOTTOM, M3_POCKET)
    assert floor.cut(parts["panel"]).Volume() < 1e-6
    assert TAB_BOTTOM - DECK >= 1.20 - 1e-6
    bolt = hardware["M3_lid"]
    tip_gap = min(bolt.distance(s) for s in shunt_parts)
    assert tip_gap >= 3.60 - 1e-5
    report["tab_mm"] = {
        "centre": TAB, "insert_length": TAB_INSERT, "hole_depth": round(LEDGE - TAB_BOTTOM, 4),
        "bottom_thickness": round(TAB_BOTTOM - DECK, 4),
        "end_to_floor": round(bounds(bolt)[2] - TAB_BOTTOM, 4),
        "end_to_shunt": round(tip_gap, 4),
        "panel_to_shunt": round(min(floor.distance(s) for s in shunt_parts), 4),
    }
    cell = next(s for k, s in pcba.items() if k.startswith("cell:"))
    cx, cy = POS["BT1"]
    wall = block(185, RIGHT, cy - CELL_RADIUS, cy + CELL_RADIUS, 1.72, 4.31)
    assert wall.cut(parts["cover"]).Volume() < 1e-6
    pcb_edge = bounds(pcb_solid.intersect(block(180, RIGHT, cy - 1, cy + 1, 0, 1.5)))[3]
    assert abs(pcb_edge - CELL_EDGE - 0.20) < 1e-5
    travel = cell.distance(wall)
    assert abs(travel - 1.00) < 1e-5 and gaps["cell__cover"] == 1.00
    assert cell.translate((travel, 0, 0)).intersect(parts["cover"]).Volume() < 1e-6
    assert cell.translate((travel + 0.01, 0, 0)).intersect(parts["cover"]).Volume() > 1e-6
    report["cell_mm"] = {"xy": [cx, cy], "edge": CELL_EDGE, "edge_margin": round(pcb_edge - CELL_EDGE, 4),
                         "stop_x": bounds(wall)[0],
                         "travel": round(travel, 4), "tray_exit": side["withdrawal_clearance"]["BT1"]}
    gaps["left_posts__shunt"] = [
        round(min(pin(*xy, FLOOR, DECK, LEFT_D).distance(s) for s in shunt_parts), 5)
        for xy in FIXED[:3]
    ]
    gaps["rear_pad__shunt"] = round(min(rear_pad().distance(s) for s in shunt_parts), 5)
    assert min(gaps["left_posts__shunt"]) >= 2.0
    assert gaps["shunt__tray"] >= 0.90, "Review remaining shunt clearances"
    # Include the inclined webs in the driver clearance, not just the case walls.
    above_seat = parts["tray"].intersect(block(81, 203, 70, 175, MOUNT_SEAT + 0.01, 25))
    # Check the driver and the flat land at both ends of every slot.
    gaps["mount_tool__wall"] = []
    tip_margin = []
    for cx, cy in EARS:
        slot = mount_slot(cx, cy, BOTTOM - 1, MOUNT_SEAT + 1)
        for x, y in slot_ends(cx, cy):
            driver = pin(x, y, MOUNT_SEAT + 0.01, 55, 11)
            clearance = min(driver.distance(part) for part in (above_seat, parts["cover"], parts["panel"]))
            gaps["mount_tool__wall"].append(round(clearance, 5))
            assert clearance >= 0.50 - 1e-6
            land = pin(x, y, BOTTOM, MOUNT_SEAT, 12).cut(slot)
            assert land.cut(parts["tray"]).Volume() < 1e-6
        wall = RIGHT if cx > MOUNT_CX else LEFT
        inner, outer = (abs(x - wall) for x, _ in slot_ends(cx, cy))
        assert abs(inner - 6.0) < 1e-6  # 104 x 78 holes at the inner ends.
        tip_margin.append(round(MOUNT_PROJECTION - outer - 6, 4))
    assert tip_margin == [0.5] * 4
    assert abs(boxes["tray"][0] - (LEFT - MOUNT_PROJECTION)) < 1e-4
    assert abs(boxes["tray"][3] - (RIGHT + MOUNT_PROJECTION)) < 1e-4
    report["mount_mm"] = {
        "base": MOUNT_SEAT - BOTTOM, "slot": [MOUNT_HOLE, MOUNT_HOLE + 2 * MOUNT_TRAVEL],
        "travel": MOUNT_TRAVEL, "flat_land_diameter": 12, "land_to_tip_at_outer_end": tip_margin[0],
        "projection": MOUNT_PROJECTION, "width": 16, "web": 1.9, "web_opening": 12.2,
        "web_rise_at_wall": 5, "web_run": 11, "return_radius": 3, "tip_radius": 2.5,
    }
    gaps["left_knurl__shunt"] = round(min(
        pin(*xy, DECK - M3_INSERT, DECK, M3_KNURL).distance(s)
        for xy in FIXED[:3] for s in shunt_parts), 5)
    assert gaps["left_knurl__shunt"] >= 3.50
    gaps["outer_knurl__board"] = round(pin(*OUTER, OUTER_INSERT - M3_INSERT,
        OUTER_INSERT, M3_KNURL).distance(pcb_solid), 5)
    assert gaps["J1_shoulders__J1"] == [J1_TOP_GAP, J1_TOP_GAP]
    assert gaps["J1_rear__J1"] == J1_REAR_GAP
    assert gaps["J1__cover"] == min(J1_TOP_GAP, J1_REAR_GAP)
    assert min(gaps["outer_insert__board"], gaps["outer_screw__board"]) >= 0.50, "Check the LV corner chamfer"
    assert gaps["J1_stops__board"] == [J1_GAP, J1_GAP]
    assert min(gaps["J1_stops__J1"]) >= 0.70
    envelope = report["envelope_mm"]
    envelope["pcb_xy"] = [round(substrate[i+3] - substrate[i], 4) for i in range(2)]
    assert envelope["pcb_xy"] == [67.65, 77.5] and abs(substrate[4] + 79.5) < 1e-4
    envelope["body_xyz"] = [round(boxes["cover"][3] - boxes["panel"][0], 4),
                            round(REAR - FRONT, 4), round(SEAT - BOTTOM, 4)]
    assert envelope["body_xyz"][:2] == [92.0, 94.0]
    envelope["body_x"] = [LEFT, RIGHT]
    envelope["left_post_diameter"] = LEFT_D
    envelope["mount_pitch"] = [EARS[2][0] - EARS[0][0], round(EARS[1][1] - EARS[0][1], 4)]
    assert envelope["mount_pitch"] == [107, 78]
    (li, lo), (ri, ro) = slot_ends(*EARS[0]), slot_ends(*EARS[2])
    envelope["mount_pitch_range"] = [round(ri[0] - li[0], 4), round(ro[0] - lo[0], 4)]
    assert envelope["mount_pitch_range"] == [104, 110]
    envelope["INV_front_inset"] = round(min(-b[4] for n, b in boxes.items()
                                            if n.startswith("F1:")) - FRONT, 4)
    assert envelope["INV_front_inset"] > 0
    return report


def check_inserts(parts, report):
    # https://cnckitchen.com/s/CNCKitchen_Heat-Set-Insert-Dimensions-and-Design-Guidelines.pdf
    records = report["insert_walls_mm"] = []
    def inspect(name, owner, xy, top, bore, minimum, depth):
        solid = parts[owner]
        core = pin(*xy, top - depth, top + 0.01, bore)
        length = {"M3_lid": TAB_INSERT, "M4_F1": M4_INSERT}.get(name, M3_INSERT)
        assert depth >= length + 1 - 1e-6 and core.intersect(solid).Volume() < 1e-6, (name, xy)
        def has_wall(width):
            annulus = pin(*xy, top - length, top, bore + 2 * width).cut(core)
            return annulus.cut(solid).Volume() < 1e-7
        assert has_wall(minimum), (name, xy)
        lo, hi = round(minimum * 100), 500
        while lo + 1 < hi:
            mid = (lo + hi) // 2
            if has_wall(mid / 100):
                lo = mid
            else:
                hi = mid
        records.append(dict(group=name, xy=xy, part=owner, bore=bore, insert_length=length,
                            min_required=minimum, wall=lo / 100, depth=round(depth, 4)))
    for name, (coords, _, top, end) in SHELL_FASTENERS.items():
        for xy in coords:
            inspect(name, "panel" if name == "M3_lid" else "tray", xy, top,
                    M3_POCKET, 1.6, top - end)
    for xy in FLANGE:
        inspect("M4_F1", "panel", xy, SEAT, M4_POCKET, 2.1, 6)
    assert len(records) == 15


def check_print(parts):
    """Overhangs steeper than 45 degrees only at the flat bridges listed per part."""
    with tempfile.TemporaryDirectory() as work:
        for name, part in parts.items():
            pose = cad.Pose(part, PRINT[name])
            triangles = cad.write_stl(pose.shape, Path(work) / f"{name}.stl", **STL)
            steep = cad.overhangs(triangles)
            levels = {}
            if name == "tray":
                assert not len(steep), (name, np.round(steep[0], 3).tolist())
            elif name == "cover":
                # Counterbores face the bed on the lid. The flat seats are short bridges.
                seats = [pose.point(cx, -cy, 0)[:2] + (BORE_DEPTH,) for cx, cy in LID_SCREWS]
                for t in steep:
                    assert any(cad.flat_disc(t, c, BORE_DIA / 2) for c in seats), t.tolist()
            elif name == "panel":
                # Flat steps: counterbores, lid ledges, M4 and tab insert floors.
                heights = (BORE_DEPTH, SEAT - LEDGE, 6.0, SEAT - TAB_BOTTOM)
                z = steep[:, :, 2]
                for t in steep:
                    assert any(all(abs(p[2] - h) < 1e-4 for p in t) for h in heights), t.tolist()
                levels = {f"{h:.2f}": round(float(cad.area(steep[np.all(abs(z - h) < 1e-4, axis=1)])), 2)
                          for h in heights}
            print(f"print: main-{name} steepest {cad.steepest(triangles):.3f} deg, "
                  f"{cad.area(steep):.1f} mm2 over 45 deg" + (f", by height {levels}" if levels else ""),
                  flush=True)


def tiles(shape, xs, ys, zs):
    """Pieces of a printed part on a grid, so that boxes alone tell most pairs apart."""
    cells = itertools.product(*(itertools.pairwise(v) for v in (xs, ys, zs)))
    return [t for (x0, x1), (y0, y1), (z0, z1) in cells
            for t in shape.intersect(block(x0, x1, y0, y1, z0, z1)).Solids()]


def check_lift(name, moving, fixed, step=0.25):
    """Lift parts straight up from their seats until nothing fixed is left above them."""
    fixed = [(t, bounds(t)) for t in fixed]
    for part, s in moving.items():
        c = bounds(s)
        for t, d in fixed:
            if any(min(c[i + 3], d[i + 3]) - max(c[i], d[i]) < 1e-6 for i in (0, 1)):
                continue
            for i in range(max(0, math.ceil((d[5] - c[2] - 1e-6) / step))):
                hit = cad.clash(s.translate((0, 0, i * step)), t)
                assert hit < 1e-6, (name, part, i * step, round(hit, 5))


def check_jig(parts, hardware, pcba):
    """The J6 soldering jig: seats, straight lifts, iron access and print. The lifts also cover taking
    the soldered panel, RADLOKs, shunt and PCB out of the tray."""
    body = jig.jig()
    inside = lambda *tags: {n: s for n, s in pcba.items() if n.split(":")[0] in tags}
    # The outline without its holes stands for the PCB.
    pcb, = inside("board").values()
    face = min(pcb.Faces(), key=lambda f: f.Center().z)
    plate = cq.Solid.extrudeLinear(face.outerWire(), [], cq.Vector(0, 0, bounds(pcb)[5]))
    assert abs(bounds(plate)[2]) < 1e-6 and abs(bounds(plate)[5] - bounds(pcb)[5]) < 1e-6
    board = {n: s for n, s in pcba.items() if n not in inside("board", "shunt", "F1", "gasket")}
    board["plate"] = plate
    # Plain envelopes for the threaded RADLOKs: stud, body in the panel, flange and pin.
    shunt = inside("shunt")
    top = max(bounds(s)[5] for s in shunt.values())
    metal = {"panel": parts["panel"], **shunt}
    for (x, y), f1 in zip(F1, sorted(inside("F1").values(), key=lambda s: -s.Center().y), strict=True):
        for v in f1.Vertices():
            limit = 5.1 if v.Z < top - 1e-3 else 13.0 if v.Z < SEAT - 1e-3 else 24.0
            assert math.hypot(v.X - x, v.Y + y) <= limit, (x, y, v.Center().toTuple())
        low, high = bounds(f1)[2], bounds(f1)[5]
        assert jig.LEG_TOP - high >= 2.0, "The jig must stand on its legs, not on the RADLOKs"
        metal[f"F1_{y}"] = join(pin(x, y, low, top, 10.2), pin(x, y, top, SEAT, 26),
                                block(x - 16.5, x + 16.5, y - 16.5, y + 16.5, SEAT, high))
    for name in ("M10_NL10_pair", "M10_nut"):
        metal.update({f"{name}:{i}": s for i, s in enumerate(hardware[name].Solids())})
    # Seats at the tray's heights, for the PCB and the panel.
    for points, z, sizes, bore in ((PCB, 0, PCB_POST_D, PCB_PILOT_D),
                                   (FIXED[:3], DECK, [LEFT_D] * 3, jig.M3_PILOT_D)):
        for (x, y), d in zip(points, sizes, strict=True):
            # The tray's insert bore is wider than the jig's, so plug it first.
            seat = subtract(pin(x, y, z - 0.4, z, d), pin(x, y, z - 1, z + 1, bore))
            for part in (body, parts["tray"].fuse(pin(x, y, z - 5, z, 4.5))):
                assert seat.cut(part).Volume() < 1e-6, (x, y, z)
            assert cad.clash(pin(x, y, z, z + 0.4, d), body) < 1e-6, (x, y, z)
    for x, y in FIXED[:3]:
        # Room past the tip of the panel's M3 x 12.
        assert cad.clash(pin(x, y, HEAD_SEAT - 13, DECK, jig.M3_PILOT_D), body) < 1e-6, (x, y)
    above = block(60, 200, 50, 190, DECK + 0.1, SEAT)
    play = parts["panel"].intersect(above).distance(body.intersect(above))
    assert abs(play - jig.FIT) < 1e-4 and jig.FIT < LAP_GAP, play
    grid = (60, 105, 143, 153, 175, 210), (50, 82, 120, 158, 190)
    held = tiles(body, *grid, (BOTTOM - 1, jig.PLATE, -0.01, SEAT, jig.LEG_TOP + 1))
    check_lift("jig", {**metal, **board}, held)
    check_lift("tray", {**metal, **board}, tiles(parts["tray"], *grid, (BOTTOM - 1, FLOOR, -0.01, DECK, LIP + 1)))
    # The sense pins stand in J6.
    pins = [n for n, s in shunt.items() if bounds(s)[2] < 0]
    assert len(pins) == 2
    check_lift("PCB", {n: s for n, s in metal.items() if n not in pins}, board.values())
    # A soldering iron reaches both joints up to 50 degrees from vertical.
    for n in pins:
        x0, y0, _, x1, y1, _ = bounds(shunt[n].intersect(block(100, 150, 100, 145, 0.4, 0.6)))
        tall = -0.2 - BOTTOM
        iron = cq.Solid.makeCone(0.01, tall * math.tan(math.radians(50)), tall,
                                 cq.Vector((x0 + x1) / 2, (y0 + y1) / 2, -0.2), cq.Vector(0, 0, -1))
        for other in (*held, *(s for k, s in metal.items() if k.startswith(("M10", "F1")))):
            assert cad.clash(iron, other) < 1e-6, (n, "iron")
    with tempfile.TemporaryDirectory() as work:
        steep = cad.overhangs(cad.write_stl(cad.Pose(body).shape, Path(work) / "jig.stl", **STL))
    assert not len(steep), np.round(steep[0], 3).tolist()
    print(f"jig: panel play {play:.2f} mm, legs {jig.LEG_TOP - high:.2f} mm past the RADLOKs", flush=True)


def main():
    if not __debug__:
        raise RuntimeError("Validation needs Python assertions")
    if placements() != POS:
        raise RuntimeError("Footprints changed during startup")
    digest = cad.sha256(BOARD)
    # The remaining interfaces are fixed datums of the current revision.
    for ref, expected in {
        "BT1": (179.25, 106.18),
        "H1": (180.30, 137.51),
        "H2": (146.70, 153.80),
        "J1": (157.5, 89.3),
        "J2": (146.75, 89.3),
        "J3": (173.7, 121.7),
        "J4": (181.8, USB_Y),
        "J5": (145.98, 145.59),
        "J6": (124.75, 122.55),
    }.items():
        assert POS[ref] == expected, f"Review the changed interface at {ref}"
    assert LEDS == [(182.25, 133.60), (182.25, 130.60)], "Review PMMA alignment"
    board = cq.Compound.makeCompound([s for _, s in cad.board_step(BOARD)])
    pcba = placed_pcba(board)
    pieces, bolts = make(), hardware()
    report = check_fit(pieces, bolts, pcba)
    if report["collisions"]:
        raise RuntimeError(report["collisions"])
    print("Clearances", report["gap_mm"], flush=True)
    print("Insert walls", [(r["group"], r["wall"]) for r in report["insert_walls_mm"]], flush=True)
    check_print(pieces)
    check_jig(pieces, bolts, pcba)
    assert digest == cad.sha256(BOARD), "Board changed during the check"
    print("PASS")


if __name__ == "__main__":
    main()
