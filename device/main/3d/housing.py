# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["cadquery==2.8.0", "trimesh==5.2.5"]
# ///
"""FSK v2 F outer screw, unpowered FDM fit prototype. Internal coordinates in mm, in the
housing frame: the PCB before its 90 degree clockwise turn in KiCad. Board input is
turned back on load. Helpers take positive drawing Y, mapped to -Y in model space.
The F1 plane is derived from the uncompressed gasket in the placed STEP.
"""

import argparse
import hashlib
import json
import math
import re
import subprocess
import tempfile
import zipfile
from pathlib import Path

import cadquery as cq
import ezdxf
import trimesh

HERE = Path(__file__).resolve().parent
BOARD = HERE.parent / "hardware/fsk-energymeter-main.kicad_pcb"
DEFAULT = HERE.parents[2] / "output/main/housing-v2-outer"
SEAT = 21.99220992
DECK = SEAT - 10.4
LIP = SEAT - 3.2
BOTTOM, FLOOR = -13.0, -9.8
FRONT, REAR = 75.55, 169.55
# Both side walls have the same thickness, so the cavity is centred on F1 too.
SIDE_WALL = 3.05
FRONT_INNER, BACK_INNER = round(FRONT + SIDE_WALL, 4), round(REAR - SIDE_WALL, 4)
F1 = [(124.75, 92.5526), (124.75, 152.5474)]  # inverter, battery
FLANGE = [(x + i, y + j) for x, y in F1 for i in (-12, 12) for j in (-12, 12)]


# The KiCad board is turned 90 degrees clockwise about (153, 118) from the housing
# frame, so housing (X, Y) = (board Y + 35, 271 - board X).
BOARD_DX, BOARD_DY = 35.0, 271.0


def placements():
    # Read the footprint's own (at ...), before nested property coordinates.
    # Return housing frame positions, rounded to KiCad's 1 nm grid.
    result = {}
    for item in BOARD.read_text().split("\n\t(footprint ")[1:]:
        at = re.search(r"\n\t\t\(at ([\d.-]+) ([\d.-]+)", item)
        ref = re.search(r'\(property "Reference" "([^"]+)"', item)
        if ref and at:
            x, y = map(float, at.groups())
            result[ref[1]] = (round(y + BOARD_DX, 6), round(BOARD_DY - x, 6))
    return result


POS = placements()
PCB = [POS[k] for k in ("H1", "H2", "H3")]
# All panel and lid corner screws use one datum, measured from the straight
# edges of the case. The four chassis mounting ears have separate centres.
CORNER_INSET = 4.75
# The PCB and USB side stay in place. Extend only the terminal side.
LEFT, RIGHT = 96.0, 188.0
MOUNT_CX = (LEFT + RIGHT) / 2
LEFT_COLUMN, RIGHT_COLUMN = LEFT + CORNER_INSET, RIGHT - CORNER_INSET
FRONT_ROW, REAR_ROW = FRONT + CORNER_INSET, REAR - CORNER_INSET
OUTER = (RIGHT_COLUMN, FRONT_ROW)
SERVICE = [(RIGHT_COLUMN, REAR_ROW)]
# A continuous section of the tray wall carries the panel and lid.
PAD_X0, PAD_X1, PAD_FRONT = 143.65, 152.75, 159.40
REAR_JOINT = ((PAD_X0 + PAD_X1) / 2, REAR_ROW)
FIXED = [(LEFT_COLUMN, y) for y in (FRONT_ROW, (FRONT + REAR) / 2, REAR_ROW)] + [REAR_JOINT]
# Straight posts merge with the R4 perimeter without projecting through it.
M3_POST_D, M3_CLEARANCE = 8.0, 3.6
# M3 socket head cap screws. Length is measured from the flat bearing face.
HEAD_D, HEAD_H = 5.50, 3.00
BORE_DIA, BORE_DEPTH = 6.30, 3.30
HEAD_SEAT = SEAT - BORE_DEPTH
HEAD_TOP = HEAD_SEAT + HEAD_H
# Lower the ledges locally so the bore still has 1.90 mm of solid backing.
LEDGE = SEAT - 5.20
# M3 inserts need a 1.6 wall measured from the 4.4 bore (CNC Kitchen M3 x 4 x 5, length x knurl).
LEFT_D, NOSE_D = 8.00, 7.20
# The tray half of the LV corner holds the insert and matches the other M3 posts.
# The PCB corner rests on it. The cover half stays at NOSE_D beside C9.
CORNER_D = 8.00
NOSE_POCKET = NOSE_D + 0.20
OUTER_INSERT = -0.60
OUTER_FLOOR = -8.00
TAB = (137.1, (FRONT + REAR) / 2)
LAND_INNER_X = 145.0  # Common inner face of the straight bearing strips and tab.
# M3 x 3 x 5 at the panel tab only. The blind hole opens upward.
TAB_INSERT = 3.0
TAB_BOTTOM = LEDGE - (TAB_INSERT + 1.0)
CELL_RADIUS = 4.75
CELL_EDGE = POS["BT1"][0] + CELL_RADIUS
# Match each RADLOK flange's grey margin to its own end of the case.
# The side faces are centred on F1, so all four margins match and both
# straight runs share one line.
FLANGE_HALF = 16.5
# Common lateral gap at the panel, shared post and USB step. Bearing faces touch.
JOINT_GAP = 0.25
PANEL_END = 143.0
END_MARGINS = (F1[0][1] - FLANGE_HALF - FRONT, REAR - F1[1][1] - FLANGE_HALF)
PANEL_EDGES = tuple(
    round(x + FLANGE_HALF + margin, 4)
    for (x, _), margin in zip(F1, END_MARGINS, strict=True)
)
LID_EDGES = tuple(round(x + JOINT_GAP, 4) for x in PANEL_EDGES)
assert POS["H3"] == (164.7, 100.5)
PCB_SEAT, PCB_SCREW_LENGTH = 1.6012, 8
# H1 leaves 0.33 mm to the J4 shell pad.
PCB_POST_D = (6.60, 6.60, 8.00)
PCB_PILOT_D = 2.05
H3_PILOT_DEPTH = 9.4
# Outside the 4.8 x 4.8 PCB chamfer. This joint clamps only the printed parts.
OUTER_SEAT = 0.8
# The PCB edge lies between two complete circular faces.
PRESS_Z = 1.80
J1_GAP = 0.20
J1_TOP_GAP, J1_REAR_GAP = 0.30, 0.25
# Slotted like v1: each slot runs 1.5 mm either side of a centred 107 x 78
# pattern and takes vehicle holes 104 to 110 apart along the ears. The inner
# end keeps 6 mm from the side wall (0.5 mm beside the 11 mm tool envelope).
# The ear grows by the full 3 mm of travel, so the 12 mm flat land still ends
# 0.5 mm inside the tip at the outer end.
MOUNT_SEAT = BOTTOM + 6.0
MOUNT_HOLE, MOUNT_TRAVEL = 5.6, 1.5
MOUNT_PROJECTION = 12.5 + 2 * MOUNT_TRAVEL
EARS = [(x, y) for x in (MOUNT_CX - 52 - MOUNT_TRAVEL, MOUNT_CX + 52 + MOUNT_TRAVEL)
        for y in (83.55, 161.55)]


def slot_ends(x, y):
    """Bolt centres at the inner and outer end of an ear slot."""
    out = 1 if x > MOUNT_CX else -1
    return [(x - out * MOUNT_TRAVEL, y), (x + out * MOUNT_TRAVEL, y)]


MOUNT_ENDS = [end for x, y in EARS for end in slot_ends(x, y)]
LEDS = [POS["D6"], POS["D7"]]
# Keep the two horizontal LEDs aligned. The bores spread 0.5 mm on each
# side to allow two 0.4 mm extrusion paths between them. Offset both
# centres 0.2 mm toward the edge for clearance to the socket and H1.
GUIDES = [(x + 0.2, y + dy) for (x, y), dy in zip(LEDS, (0.5, -0.5))]
USB_Y, USB_Z = 146.04, 3.1812
# All bores open upward in print coordinates. Nominal sizes before printer compensation.
J2_RIGHT, J1_LEFT, J1_RIGHT = 149.95, 153.90, 164.90
J2_COVER_EDGE = PANEL_END + JOINT_GAP
# The long leg shares its J2 face with the front web, above and below the PCB.
DIVIDER_RIGHT = 152.15
DIVIDER_Z = 2.60
WEB_END = 85.10
# Centre on the locking ramp, not the asymmetric outside moulding.
LATCH_X = {"J1": POS["J1"][0] + 2.10, "J2": POS["J2"][0]}
J1_LATCH_WIDTH = 5.0  # Timekeeper's central slot plus 1 mm.
J1_LATCH_TOP = PCB_SEAT + 15.0
J2_OPEN_TOP = LEDGE  # One continuous underside from the terminal panel to the web.
MOLEX_SHOULDER = PCB_SEAT + 10.0
MOLEX_OPEN_TOP = MOLEX_SHOULDER + 0.50
# Knurled inserts, length x knurl: M3 x 5 x 5 (tab M3 x 3 x 5) and M4 x 5 x 6.
# Bore = knurl - 0.6, as in the CNC Kitchen table (M3 5.0 -> 4.4, M4 6.3 -> 5.7).
M3_KNURL, M3_INSERT, M3_POCKET = 5.0, 5.0, 4.4
M4_INSERT, M4_POCKET = 5.0, 5.4
# M3 x 12 under the panel ends this far inside its insert (4.9 of 5 engaged).
SHORT_END = 0.10
# Keep the window axis independent of the contact faces.
USB_WINDOW = (9.54, 3.76)
USB_RADIUS = 1.80
USB_OUTER_X, USB_WALL = 188.0, 0.80
USB_EDGE = 186.90  # Flat 12 mm PCB extension under J4.
USB_FACE = 188.08
USB_POCKET_W = 12.8
# The tray and cover use shared Z datums at the front and rear.
SIDE_TOP = USB_Z - 0.10
GUIDE_SKIRT_Z = SIDE_TOP  # Divider and side skirt end in the same plane.
# Under-head length, top of insert and bottom of the corresponding hole.
SHELL_FASTENERS = {
    "M3_panel": (FIXED[:3], 12, DECK, DECK - 7.2),
    "M3_rear": ([REAR_JOINT], 12, DECK, DECK - 7.2),
    # Both front corners take M3 x 25 into holes ending at OUTER_FLOOR.
    "M3_right": (SERVICE, 25, SIDE_TOP, OUTER_FLOOR),
    "M3_lid": ([TAB], 5, LEDGE, TAB_BOTTOM),
    "M3_outer": ([OUTER], 25, OUTER_INSERT, OUTER_FLOOR),
}
LID_SCREWS = SERVICE + [REAR_JOINT, TAB, OUTER]
SIDE_END = 160.25
# Minimum swept volumes with the cover removed, in KiCad drawing coordinates.
SIDE_EXITS = {
    "BT1": (CELL_EDGE + 0.01, 205, 101.43, 110.93, 1.72, 4.31),
    "J3": (181, 210, 116.95, 128.35, 2.10, 3.40),
}
# Single transition behind the card. Run level to the front corner through BT1.
SIDE_STEP_Y = SIDE_EXITS["J3"][3] + 0.80
ROD_D, BORE_D, ROD_LENGTH = 3.0, 3.2, 18.4
ROD_END = SEAT - ROD_LENGTH
GUIDE_BOTTOM = 4.8  # Clears the screw head and the card socket under the shroud.
GUIDE_FRONT, GUIDE_REAR = min(y for _, y in GUIDES) - 2.4, max(y for _, y in GUIDES) + 2.4
SHUNT_BASE = 6.99500992
# Keep 0.02 mm between the cable body gauge and the metal shell.
PLUG = (USB_FACE + 0.02, USB_FACE + 31.02, USB_Y - 7.5, USB_Y + 7.5, USB_Z - 4, USB_Z + 4)
# Rabbeted seams. Along the straight runs the cover and the panel each drop a
# lip down the inside of the tray wall into a step cut there. The outer rim of
# the tray and the lip are 1.40 mm or wider. The bearing planes stay where they
# were. 0.20 mm clears the rim, the step floor, the inner face and both lip ends.
LAP_W, LAP_H, LAP_GAP, LAP_CHAMFER = 1.40, 1.50, 0.20, 0.30
# Outer face, inward sign, thickness and run axis of each wall. The left and
# USB-side thicknesses are those of the cavity cut in tray().
LAP_WALLS = {
    "front": (FRONT, 1, SIDE_WALL, "x"),
    "rear": (REAR, -1, SIDE_WALL, "x"),
    "left": (LEFT, 1, 3.2, "y"),
    "right": (RIGHT, -1, RIGHT - 185.0, "y"),
}
# Runs stop 4 mm before bolt axes, 2 mm before height steps, the J1 opening and
# the shared post, and 1 mm before the USB pocket. None at J2 or the J1-J2 web.
LAP_SPANS = [  # name, wall, start and end along the wall, bearing plane, upper part
    ("left_1", "left", FIXED[0][1] + 4, FIXED[1][1] - 4, DECK, "panel"),
    ("left_2", "left", FIXED[1][1] + 4, FIXED[2][1] - 4, DECK, "panel"),
    ("front_panel", "front", LEFT_COLUMN + 4, PANEL_END - 2, DECK, "panel"),
    ("rear_panel", "rear", LEFT_COLUMN + 4, PAD_X0 - 2, DECK, "panel"),
    ("rear_lid", "rear", PAD_X1 + 2, SERVICE[0][0] - 4, SIDE_TOP, "cover"),
    ("right_high_1", "right", SIDE_STEP_Y + 2, USB_Y - USB_POCKET_W / 2 - 1, SIDE_TOP, "cover"),
    ("right_high_2", "right", USB_Y + USB_POCKET_W / 2 + 1, SERVICE[0][1] - 4, SIDE_TOP, "cover"),
    ("front_lid", "front", J1_RIGHT + 2, OUTER[0] - 4, OUTER_SEAT, "cover"),
    ("right_low", "right", OUTER[1] + 4, SIDE_STEP_Y - 2, OUTER_SEAT, "cover"),
]


def block(x0, x1, y0, y1, z0, z1, r=0):
    a = cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False)
    if r:
        a = a.edges("|Z").fillet(r)
    return a.val().translate((x0, -y1, z0))


def pin(x, y, z0, z1, d):
    return cq.Solid.makeCylinder(d / 2, z1 - z0, (x, -y, z0))


def pattern(points, z0, z1, d):
    return [pin(x, y, z0, z1, d) for x, y in points]


def hexagon(x, y, z0, z1, af):
    return (
        cq.Workplane("XY")
        .polygon(6, af * 2 / math.sqrt(3))
        .extrude(z1 - z0)
        .val()
        .translate((x, -y, z0))
    )


def join(*parts):
    return parts[0].fuse(*parts[1:]).clean()


def subtract(part, *cuts):
    return part.cut(*cuts).clean()


def border(z0, z1, r=4):
    # No connector recess. J1 and J2 stand 0.15 mm proud of the enclosure.
    return block(LEFT, RIGHT, FRONT, REAR, z0, z1, r)


def j1_stops():
    # Flat lands on both sides of the locating peg. Leave the PCB unloaded.
    return [block(x, x + 2.6, 78.25, 85.5, FLOOR, -J1_GAP)
            for x in (154.45, 162.15)]


def corner_support(upper):
    """Stop at opposite faces of the PCB rather than slotting a tall post."""
    a, b = (PRESS_Z, LIP) if upper else (FLOOR, 0)
    return pin(*OUTER, a, b, NOSE_D if upper else CORNER_D)


def counterbore(x, y):
    return pin(x, y, HEAD_SEAT, SEAT + 1, BORE_DIA)


def divider(front, bottom, top):
    """Single L from the J1/J2 divider to the terminal panel, ending before U3."""
    return (block(J2_RIGHT, DIVIDER_RIGHT, front, 125, bottom, top),
            block(143.50, J2_RIGHT, 123.4, 125, bottom, top))


def usb_window():
    return (cq.Workplane("YZ", origin=(183, -USB_Y, USB_Z))
            .rect(*USB_WINDOW).extrude(7).edges("|X").fillet(USB_RADIUS).val())


def usb_span(x0, x1, width, low, high):
    return block(x0, x1, USB_Y - width / 2, USB_Y + width / 2, low, high)


def rear_pad():
    return block(PAD_X0, PAD_X1, PAD_FRONT, REAR, FLOOR, DECK)


def mounting_foot(x, y):
    """Local X points out from the side wall, local Y in from the end face."""
    # Continue the end face around the R4 case corner. The R3 return is
    # tangent to the long wall. Overlap only the solid rim of the tray.
    tip, beyond = MOUNT_PROJECTION, MOUNT_PROJECTION + 1.5
    plan = (
        cq.Workplane("XY")
        .moveTo(-4, 0)
        .lineTo(tip - 2.5, 0).radiusArc((tip, 2.5), -2.5)
        .lineTo(tip, 13.5).radiusArc((tip - 2.5, 16), -2.5)
        .lineTo(3, 16).radiusArc((0, 19), 3)
        .lineTo(-1, 19).lineTo(-1, 2).lineTo(-4, 2)
        .close().extrude(14).val().translate((0, 0, BOTTOM))
    )
    # Two side webs drop 5 mm over 11 mm from the straight side wall.
    seat = MOUNT_SEAT
    slope = 5 / 11
    roof = (
        cq.Workplane("XZ")
        .polyline([(-5, BOTTOM), (beyond, BOTTOM), (beyond, seat), (11, seat), (-5, seat + 16*slope)])
        .close().extrude(-21).val()
    )
    # The 12.2 mm opening between the 1.9 mm webs accommodates the
    # 0.05 mm offset of the vehicle hole pattern from the body centre.
    recess = (
        cq.Workplane("XY")
        .moveTo(0, 4.9).radiusArc((3, 1.9), -3)
        .lineTo(beyond, 1.9).lineTo(beyond, 14.1)
        .lineTo(2, 14.1).radiusArc((0, 16.1), 2)
        .close().extrude(10).val().translate((0, 0, seat))
    )
    foot = plan.intersect(roof).cut(recess).clean()
    front = y < (FRONT + REAR) / 2
    if x < LEFT:
        foot = foot.mirror("YZ")
    if front:
        foot = foot.mirror("XZ")
    return foot.translate((LEFT if x < LEFT else RIGHT, -FRONT if front else -REAR, 0))


def mount_slot(x, y, z0, z1):
    """Through slot along the ear, MOUNT_TRAVEL either side of the centre."""
    t, half = MOUNT_TRAVEL, MOUNT_HOLE / 2
    return join(pin(x - t, y, z0, z1, MOUNT_HOLE), pin(x + t, y, z0, z1, MOUNT_HOLE),
                block(x - t, x + t, y - half, y + half, z0, z1))


def lap_box(wall, a0, a1, u0, u1, z0, z1):
    """Box from depth u0 to u1 behind the outer face of a wall, over [a0, a1] along it."""
    outer, sign, _, run = LAP_WALLS[wall]
    c0, c1 = sorted((outer + sign * u0, outer + sign * u1))
    return block(a0, a1, c0, c1, z0, z1) if run == "x" else block(c0, c1, a0, a1, z0, z1)


def lap_lip(wall, a0, a1, plane):
    """Lip below an upper part, flush with the inner face. Its tip is chamfered on the rim side."""
    outer, sign, thick, run = LAP_WALLS[wall]
    u0, c = thick - LAP_W, LAP_CHAMFER
    profile = [(u0, plane), (thick, plane), (thick, plane - LAP_H),
               (u0 + c, plane - LAP_H), (u0, plane - LAP_H + c)]
    if run == "x":
        points = [(-(outer + sign * u), z) for u, z in profile]
        lip = cq.Workplane("YZ", origin=(a0, 0, 0)).polyline(points).close().extrude(a1 - a0).val()
    else:
        # The XZ workplane extrudes towards model -Y, which is drawing +Y.
        points = [(outer + sign * u, z) for u, z in profile]
        lip = cq.Workplane("XZ", origin=(0, -a0, 0)).polyline(points).close().extrude(a1 - a0).val()
    assert abs(lip.Volume() - (a1 - a0) * (LAP_W * LAP_H - c * c / 2)) < 1e-6
    assert lip.cut(lap_box(wall, a0, a1, u0, thick, plane - LAP_H, plane)).Volume() < 1e-9
    return lip


def lap_steps():
    return [lap_box(wall, a0, a1, LAP_WALLS[wall][2] - LAP_W - LAP_GAP, LAP_WALLS[wall][2] + LAP_GAP,
                    plane - LAP_H - LAP_GAP, plane + 0.01)
            for _, wall, a0, a1, plane, _ in LAP_SPANS]


def lap_lips(part):
    return [lap_lip(wall, a0 + LAP_GAP, a1 - LAP_GAP, plane)
            for _, wall, a0, a1, plane, upper in LAP_SPANS if upper == part]


def tray():
    # One continuous low edge from the front joint to the back of the card.
    body = subtract(
        border(BOTTOM, LIP),
        block(LEFT + 3.2, 185.0, FRONT_INNER, BACK_INNER, FLOOR, 28, 1.0),
        block(LEFT - 1, 143, 65, 179, DECK, 28),
        block(142.9, 153.25, 158.95, 175, DECK, 28),
        block(184, 190, SIDE_STEP_Y, SIDE_END, SIDE_TOP, 28),
        block(PAD_X1, 190, SIDE_END, 173, SIDE_TOP, 28),
        block(143, 190, 70, 79.15, OUTER_SEAT, 25),
        block(184, 190, 79.15, SIDE_STEP_Y, OUTER_SEAT, 28),
    )
    body = join(
        body,
        # Leave a full annulus in front of the shunt.
        *pattern(FIXED[:3], FLOOR, DECK, LEFT_D),
        # Carry the full thickness of the rear wall into the support.
        rear_pad(),
        *pattern(SERVICE, FLOOR, SIDE_TOP, M3_POST_D),
        *(pin(*xy, FLOOR, 0, d) for xy, d in zip(PCB, PCB_POST_D, strict=True)),
    )
    body = join(body, *(mounting_foot(x, y) for x, y in EARS))
    # Clear the straight PCB extension and solder tails without thinning the rest of the wall.
    pocket = usb_span(184, USB_OUTER_X - USB_WALL, USB_POCKET_W, -1.45, 6)
    body = subtract(body, usb_window(), pocket)
    # Shallow underside fence. The gap at the PCB is deliberate.
    body = join(
        body,
        *divider(78.3, FLOOR, -1.2),
        corner_support(upper=False),
        *j1_stops(),
    )
    return subtract(
        body,
        *pattern(PCB[:2], -7.8, 1, PCB_PILOT_D),
        pin(*POS["H3"], -H3_PILOT_DEPTH, 1, PCB_PILOT_D),
        # Clear the walls around the circular top without cutting into the post.
        pin(*OUTER, 0, OUTER_SEAT + 1, NOSE_POCKET),
        pin(*OUTER, OUTER_FLOOR, OUTER_SEAT + 1, M3_POCKET),
        *pattern(FIXED, DECK - 7.2, DECK + 1, M3_POCKET),
        *pattern(SERVICE, OUTER_FLOOR, SIDE_TOP + 1, M3_POCKET),
        *(mount_slot(x, y, BOTTOM - 1, MOUNT_SEAT + 1) for x, y in EARS),
        *lap_steps(),
    )


def tongue(z0, z1, gap=0):
    # Round only the exposed end over the panel. The other end runs flush
    # with the two straight lands, including beside the short divider leg.
    left = 131.5 - gap
    half = 5.60 + gap
    return (cq.Workplane("XY", origin=(left, -TAB[1] - half, z0))
            .box(LAND_INNER_X + gap - left, 2 * half, z1 - z0, centered=False)
            .edges("|Z and <X").fillet(3 + gap).val())


def panel():
    # Key pair is parallel to X, not Y. Rev K panel E/F/G = 20.6/4.2/25.7.
    a = subtract(
        border(DECK, SEAT),
        block(PANEL_END, 190, 60, PAD_FRONT, 10, 25),
        block(PAD_X1, 190, 158, 180, 10, 25),
        block(PANEL_EDGES[0], 155, 70, TAB[1], LEDGE, 25),
        block(PANEL_EDGES[1], 155, TAB[1], 175, LEDGE, 25),
        tongue(LEDGE, 25, JOINT_GAP),
    )
    cuts = []
    for x, y in F1:
        cuts += [
            pin(x, y, DECK - 1, SEAT + 1, 20.6),
            block(x - 12.85, x + 12.85, y - 2.1, y + 2.1, DECK - 1, SEAT + 1),
        ]
    # Keep a continuous floor beneath all the inserts above the shunt.
    a = subtract(
        a,
        *cuts,
        *pattern(FLANGE, SEAT - 6, SEAT + 1, M4_POCKET),
        *pattern(FIXED, DECK - 1, SEAT + 1, M3_CLEARANCE),
        *(counterbore(*xy) for xy in FIXED[:3]),
        pin(*TAB, TAB_BOTTOM, LEDGE + 1, M3_POCKET),
    )
    return join(a, *lap_lips("panel"))


def j1_brace():
    """Two shoulder stops and a rear stop, integral with the inverted print."""
    # J1 plastic shoulder and rear face in the placed PCB STEP, in drawing axes.
    top = MOLEX_SHOULDER + J1_TOP_GAP
    centre, half = LATCH_X["J1"], J1_LATCH_WIDTH / 2
    rear = 88.20 + J1_REAR_GAP
    # Leave the centre open for the latch and stop above the bent terminals.
    return (
        block(155.10, centre - half, 85.00, 91.35, top, LIP),
        block(centre + half, 164.10, 85.00, 91.35, top, LIP),
        block(155.10, 164.10, rear, 91.35, 10.40, LIP),
    )


def cover():
    roof = subtract(
        border(LIP, SEAT),
        block(90, LID_EDGES[0], 65, TAB[1], 16, 24),
        block(90, LID_EDGES[1], TAB[1], 180, 16, 24),
    )
    # The rear M3 clamps both upper parts to one post behind the board.
    # Flat print face with square edges around the entire perimeter and tab.
    roof = join(roof, tongue(LEDGE, SEAT))
    # Continue the tab's bearing plane along both flanges. Build the
    # straight lands down from the roof, leaving the J2 opening clear.
    roof = join(
        roof,
        block(LID_EDGES[0], LAND_INNER_X, FRONT, TAB[1], LEDGE, LIP),
        block(LID_EDGES[1], LAND_INNER_X, TAB[1], PAD_FRONT, LEDGE, LIP),
        block(LID_EDGES[1], PAD_X1 + JOINT_GAP, PAD_FRONT, REAR, LEDGE, LIP),
    )
    # Back both corner seats with a full circular shoulder. Its annulus
    # supports the bridge perimeter where the normal 3.2 mm roof ends.
    roof = join(roof, *pattern(SERVICE + [OUTER], LEDGE, LIP, 9.40))
    front = subtract(
        border(OUTER_SEAT, LIP).intersect(block(J2_COVER_EDGE, 190, 70, 79.65, 0, 22)),
        # J2 opens all the way to the panel. Only J1 has shoulder lands.
        block(PANEL_END, J2_RIGHT, 74, 81, 0, J2_OPEN_TOP),
        block(J1_LEFT, J1_RIGHT, 74, 81, 0, MOLEX_OPEN_TOP),
        block(LATCH_X["J1"] - J1_LATCH_WIDTH / 2, LATCH_X["J1"] + J1_LATCH_WIDTH / 2,
              74, 81, 0, J1_LATCH_TOP),
        block(144, 185, FRONT_INNER, 90, 0, 22, 1),
    )
    # Full-width centre web and integral J1 jamb. The roof stays solid above H3.
    web = block(J2_RIGHT, J1_LEFT, 78.4, WEB_END, DIVIDER_Z, LIP)
    # The jamb stops 0.6 mm short of C3 over its full height.
    jamb = block(J1_RIGHT, 168.3, 78.4, 84.25, 2.6, LIP)
    # The bores end above H1 and J3. Continue the divider and USB skirt lower.
    mid = sum(y for _, y in LEDS) / 2
    guide = join(
        block(179.85, 185.25, GUIDE_FRONT, GUIDE_REAR, GUIDE_BOTTOM, LIP),
        block(179.85, 185.25, mid - 0.4, mid + 0.4, GUIDE_SKIRT_Z, GUIDE_BOTTOM),
        block(184.30, 185.25, GUIDE_FRONT, GUIDE_REAR, GUIDE_SKIRT_Z, GUIDE_BOTTOM),
    )
    # The white skirt follows the same straight joint all the way to the front.
    side = join(
        block(185, USB_OUTER_X, 79.65, SIDE_END - 0.50, SIDE_TOP, LIP),
        block(185, USB_OUTER_X, 79.65, SIDE_STEP_Y - JOINT_GAP, OUTER_SEAT, SIDE_TOP),
    )
    # Wrap the USB skirt across the full rear width of the white lid.
    back = border(SIDE_TOP, LIP).intersect(
        block(LID_EDGES[1], 190, SIDE_END - 0.50, 175, 0, 22)
    )
    back = subtract(back, block(138, 185.0, 150, BACK_INNER, 0, 22))
    back = subtract(back, block(140, PAD_X1 + JOINT_GAP, 160, 171, 0, 22))
    side = subtract(
        join(side, back, pin(*SERVICE[0], SIDE_TOP, LIP, M3_POST_D)),
        usb_window(),
        pin(*SERVICE[0], 0, LIP + 1, M3_CLEARANCE),
    )
    # The flat inside face of the skirt itself stops the edge-mounted CR927.
    ribs = divider(80.8, DIVIDER_Z, LIP)
    return subtract(
        join(roof, front, side, *ribs, corner_support(upper=True),
             web, jamb, guide, *j1_brace(), *lap_lips("cover")),
        *pattern(LID_SCREWS, LEDGE - 1, 24, M3_CLEARANCE),
        pin(*OUTER, 0, PRESS_Z, NOSE_POCKET),
        pin(*OUTER, OUTER_SEAT - 0.4, 24, M3_CLEARANCE),
        *(counterbore(*xy) for xy in LID_SCREWS),
        *pattern(GUIDES, 1, 24, BORE_D),
    )


def insert_group(centres, top, pocket, thread, length=M3_INSERT):
    # Installed envelope inside the bore. Knurl interference and displaced polymer
    # are not simulated. 0.05 mm radial clearance at simplified thread.
    return cq.Compound.makeCompound(
        [
            subtract(pin(x, y, top - length, top, pocket),
                     pin(x, y, top - length - 0.1, top + 0.1, thread + 0.1))
            for x, y in centres
        ]
    )


def screw(x, y, seat, length, d, head, h, socket, pilot, grip):
    # Simplified cap and root envelope only, no helical threads.
    cap = cq.Workplane(obj=pin(x, y, seat, seat + h, head)).edges(">Z").chamfer(0.3).val()
    return subtract(
        join(cap, pin(x, y, seat - grip, seat, d), pin(x, y, seat - length, seat - grip, pilot)),
        hexagon(x, y, seat + h * 0.50, seat + h + 0.1, socket),
    )


def hardware():
    items = {}
    for group, points, seat, l, d, hd, h, key, pilot, grip in [
        ("M4_F1", FLANGE, SEAT + 6, 10, 4, 7, 4, 3, 4, 6),
        ("M25_pcb", PCB, PCB_SEAT, PCB_SCREW_LENGTH, 2.5, 4.5, 2.5, 2, 2.0, PCB_SEAT),
    ]:
        items[group] = cq.Compound.makeCompound(
            [screw(x, y, seat, l, d, hd, h, key, pilot, grip) for x, y in points]
        )
    for name, (points, length, _, _) in SHELL_FASTENERS.items():
        items[name] = cq.Compound.makeCompound([
            screw(x, y, HEAD_SEAT, length, 3, HEAD_D, HEAD_H, 2.5, 3, 1.9)
            for x, y in points
        ])
    # Trial only. Each smooth washer annulus represents ONE complete NL10 pair.
    # No free plain washer in series. Simplified bore for the thread envelope.
    for name, z, h, diam, bore in [
        ("NL10_pair", SHUNT_BASE - 2.5, 2.5, 16.6, 10.7),
        ("nut", SHUNT_BASE - 10.5, 8.0, 17, 10.5),
    ]:
        fn = pin if name == "NL10_pair" else hexagon
        items["M10_" + name] = cq.Compound.makeCompound(
            [subtract(fn(x, y, z, z + h, diam), pin(x, y, z - 0.1, z + h + 0.1, bore)) for x, y in F1]
        )
    for ref, (x, y) in zip(("D6", "D7"), GUIDES):
        items["PMMA_" + ref] = pin(x, y, ROD_END, SEAT, ROD_D)
    items["M3_base_insert"] = insert_group(FIXED[:3], DECK, M3_POCKET, 3)
    items["M3_joint_insert"] = insert_group([REAR_JOINT], DECK, M3_POCKET, 3)
    items["M3_service_insert"] = insert_group(SERVICE, SIDE_TOP, M3_POCKET, 3)
    items["M3_outer_insert"] = insert_group([OUTER], OUTER_INSERT, M3_POCKET, 3)
    items["M3_tab_insert"] = insert_group([TAB], LEDGE, M3_POCKET, 3, TAB_INSERT)
    items["M4_insert"] = insert_group(FLANGE, SEAT, M4_POCKET, 4, M4_INSERT)
    return items


def make():
    return {
        "tray": tray(),
        "panel": panel(),
        "cover": cover(),
    }


def bounds(s):
    b = s.BoundingBox()
    return (b.xmin, b.ymin, b.zmin, b.xmax, b.ymax, b.zmax)


def placed_pcba(step):
    """Find reference solids by geometry, independent of KiCad STEP ordering."""
    # Same turn as placements(), in model space where Y points up.
    board = cq.importers.importStep(str(step)).val()
    board = board.rotate(cq.Vector(0, 0, 0), cq.Vector(0, 0, 1), 90)
    objects = board.translate(cq.Vector(BOARD_DX, -BOARD_DY, 0)).Solids()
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
    """Bounds only discard disjoint pairs. Use OCC common volume for the rest.
    Board-internal pairs are outside the enclosure check. Touch is permitted.
    """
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

    # All walls at the harness face are behind the two connector faces.
    # The INV flange fits entirely inside the new front plane.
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
    # Rectangular gauges start just outside the connector, cell or SD socket.
    # These are candidate harness envelopes, not models of mating connectors.
    probe("J1_front", block(154.0, 165.2, 41, 75.39, 1.2, 15.45))
    probe("J2_front", block(143.4, 149.95, 41, 75.39, 1.2, 15.45))
    plug = block(*PLUG)
    probe("J4_overmold", plug)
    # Vertical light paths and dimensional checks, not a brightness simulation.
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
            assert abs(HEAD_SEAT - z0 - length) < 1e-4 and 0.2 < SEAT - z1 < 0.4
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
            flat = subtract(pin(x, y, HEAD_SEAT - 1.89, HEAD_SEAT, HEAD_D),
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
    # Measure the three lateral gaps on the assembled solids.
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
        # Gauge the full latch channel through the wall and up to the rear stop.
        # The two plug boxes in front of the case do not test this region.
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
    # Test both sides of the J2 plane over the entire straight portion.
    # The short leg returns towards the panel at Y=123.4.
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
    # The low side wall is continuous to the corner, except for the PCB relief
    # and the lap step.
    for part, y1, z0, z1, bore_d in (
        ("tray", SIDE_STEP_Y, OUTER_SEAT - 0.4, OUTER_SEAT, M3_POCKET),
        ("cover", SIDE_STEP_Y - JOINT_GAP, OUTER_SEAT, SIDE_TOP, M3_CLEARANCE),
    ):
        land = block(185, USB_OUTER_X, 79.65, y1, z0, z1)
        bore = join(pin(*OUTER, z0 - 1, z1 + 1, bore_d),
                    pin(*OUTER, 0, PRESS_Z, NOSE_POCKET))
        assert abs(land.cut(bore).cut(*lap_steps()).cut(parts[part]).Volume()) < 1e-6
    # Confirm planar contact on the actual solids, including the rear bolt boss.
    # Ignore the offset LED skirt and preserve the intentional PCB gap.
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
    # Read end margins from the exported RADLOK and compare them with the
    # grey strip remaining before the step. The lid clearance is separate.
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
        # Larger pair and a max. cylindrical envelope of a flange nut as secondary check.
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
    # The closest part of the tray need not be a terminal-side insert post.
    shunt_parts = [s for k, s in pcba.items() if k.startswith("shunt:")]
    # Verify the entire closed bottom and measure from the actual screw tip.
    # No tab overhang on either side of the divider. Keep its full root.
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
    assert tip_gap >= 3.70 - 1e-5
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
        assert abs(inner - 6.0) < 1e-6  # The former 104 x 78 holes sit at the inner ends.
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
    # 3.70 with the earlier 4.6 knurl. The 5.0 knurl takes 0.20 of it.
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
    # Measure an unbroken radial wall in the insert zone, including any recesses.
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


def save_parts(output, parts, hardware, pcba, *, plate=False):
    model = cq.Assembly(name="FSK_v2_FDM_F_outer")
    colors = {
        "tray": "343F4B",
        "PMMA_D6": "25CC80", "PMMA_D7": "FA463A", "M10_NL10_pair": "DBC187",
        "panel": "27333F",
        "cover": "E1E4E4",
        "LED": "EFBA65",
        "shunt": "C68054",
        "board": "19544E",
        "gasket": "37404A",
        "F1": "191E22",
        "cell": "C3C5CA",
        "component": "464B52",
        "J1": "ECE9D9",
        "J2": "ECE9D9",
        "USB": "BCC7D1",
    }

    def color(name):
        return cq.Color(*(v / 255 for v in bytes.fromhex(colors.get(name, "697580"))), 1.0, True)

    data = {}
    for name, s in parts.items():
        assert s.isValid() and len(s.Solids()) == 1, name
        file = output / (name + ".step")
        s.exportStep(str(file))
        back = cq.importers.importStep(str(file)).val()
        assert back.isValid() and len(back.Solids()) == 1 and abs(back.Volume() - s.Volume()) < 0.001
        # The tray prints on its base. The cover and the panel print top face
        # down, so their lap lips stand up.
        flat = s
        if name in ("cover", "panel"):
            flat = s.rotate((0, 0, 0), (1, 0, 0), 180)
        flat = flat.translate(tuple(-v for v in bounds(flat)[:3]))
        path = output / (name + ".stl")
        flat.exportStl(str(path), tolerance=0.018, angularTolerance=0.1, relative=False)
        mesh = trimesh.load_mesh(path)
        assert mesh.is_volume and mesh.body_count == 1 and abs(mesh.volume / s.Volume() - 1) < 0.001, (
            name
        )
        # Inclination away from vertical for downward facing facets, excluding
        # the bed. Axis-aligned walls and upward faces need no support.
        elevated = mesh.triangles_center[:, 2] > 0.0001
        slope = math.degrees(math.asin(max(0.0, -mesh.face_normals[elevated, 2].min())))
        # Counterbores face the bed on the lid. The four flat seats are
        # short bridges, measured separately from ordinary overhangs.
        down = elevated & (mesh.face_normals[:, 2] <= -math.sqrt(0.5))
        levels = {}
        if slope >= 45:
            assert name in ("cover", "panel"), (name, slope)
        if name == "cover":
            for triangle in mesh.triangles[down]:
                assert any(all(abs(z - BORE_DEPTH) < 1e-4 and
                               math.hypot(x + 131.5 - cx, y + FRONT - cy) <= BORE_DIA / 2 + 1e-4
                               for x, y, z in triangle) for cx, cy in LID_SCREWS), triangle
        elif name == "panel":
            # Upside down, the panel faces the bed only at flat steps: the lid
            # ledges and tab seat, the M4 and tab insert floors and the counterbores.
            heights = (BORE_DEPTH, SEAT - LEDGE, 6.0, SEAT - TAB_BOTTOM)
            for triangle in mesh.triangles[down]:
                assert any(all(abs(z - h) < 1e-4 for _, _, z in triangle) for h in heights), triangle
            centres = mesh.triangles_center[:, 2]
            levels = {f"{h:.2f}": round(mesh.area_faces[down & (abs(centres - h) < 1e-4)].sum(), 2)
                      for h in heights}

        data[name] = {
            "max_overhang_from_vertical_deg": round(slope, 3),
            "bed_contact_mm2": round(mesh.area_faces[~elevated].sum(), 2),
            "bounds_mm": [round(v, 5) for v in bounds(s)],
            "volume_mm3": round(s.Volume(), 3),
            "step_valid": True,
            "stl_closed": True,
            "triangles": len(mesh.faces),
        }
        if levels:
            data[name]["bed_facing_mm2_by_height"] = levels
        model.add(s, name=name, color=color(name))
    model.export(str(output / "housing.step"))
    shells = cq.importers.importStep(str(output / "housing.step")).val()
    assert len(shells.Solids()) == 3 and shells.isValid()
    fittings = cq.Assembly(name="Fasteners_simplified")
    for name, s in hardware.items():
        fittings.add(s, name=name, color=color(name))
    model.add(fittings)
    board = cq.Assembly(name="KiCad")
    for tag in sorted({k.split(":")[0] for k in pcba}):
        group = cq.Compound.makeCompound([s for k, s in pcba.items() if k.startswith(tag + ":")])
        board.add(group, name=tag, color=color(tag))
    model.add(board)
    assembly = output / "assembly.step"
    model.export(str(assembly))
    back = cq.importers.importStep(str(assembly)).val()
    assert len(back.Solids()) == len(pcba) + len(parts) + sum(len(s.Solids()) for s in hardware.values())
    data["assembly"] = {"solids": len(back.Solids()), "bounds_mm": [round(v, 5) for v in bounds(back)]}
    plan = ezdxf.new("R2010", units=ezdxf.units.MM)
    plan.layers.add("HOLES", color=3)
    plan.layers.add("WALL_EXTENTS", color=8)
    view = plan.modelspace()
    plan.layers.add("SLOTS", color=1)
    # Drill at the slot centres. The slot outlines show the +/-1.5 mm reach.
    t, r = MOUNT_TRAVEL, MOUNT_HOLE / 2
    for x, y in EARS:
        u, v = x - MOUNT_CX, 122.55 - y
        view.add_circle((u, v), r, dxfattribs={"layer":"HOLES"})
        view.add_lwpolyline([(u - t, v - r, 0), (u + t, v - r, 1), (u + t, v + r, 0), (u - t, v + r, 1)],
                            format="xyb", close=True, dxfattribs={"layer":"SLOTS"})
    y0, y1 = 122.55 - REAR, 122.55 - FRONT
    half_width = (RIGHT - LEFT) / 2
    view.add_lwpolyline([(-half_width, y0), (half_width, y0), (half_width, y1), (-half_width, y1)],
                        close=True, dxfattribs={"layer":"WALL_EXTENTS"})
    plan.saveas(output / "mounting.dxf")
    if plate:
        print_plate(output)
    save_coupon(output, parts["cover"])
    return data


def save_coupon(output, lid):
    """Small replica of the two full-depth bores, roof and USB-side light skirt."""
    coupon = lid.intersect(block(177.5, 187.5, 125.5, 137.2, 1.5, 24)).clean()
    assert coupon.isValid() and len(coupon.Solids()) == 1
    flat = coupon.rotate((0, 0, 0), (1, 0, 0), 180)
    flat = flat.translate(tuple(-v for v in bounds(flat)[:3]))
    path = output / "PMMA-test.stl"
    flat.exportStl(str(path), tolerance=0.018, angularTolerance=0.1, relative=False)
    mesh = trimesh.load_mesh(path)
    assert mesh.is_volume and mesh.body_count == 1


def print_plate(output):
    """Portable geometry-only 3MF. No machine instructions or printer profile."""
    objects, build = [], []
    for i, (name, turn, x, y) in enumerate(
        [("tray", True, 6, 6), ("cover", True, 6, 123.5), ("panel", False, 106, 6)], 1
    ):
        mesh = trimesh.load_mesh(output / (name + ".stl"))
        if turn:
            mesh.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, [0, 0, 1]))
        mesh.apply_translation([x, y, 0] - mesh.bounds[0])
        vertices = "".join(f'<vertex x="{a:.6f}" y="{b:.6f}" z="{c:.6f}"/>' for a, b, c in mesh.vertices)
        faces = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in mesh.faces)
        objects.append(
            f'<object type="model" id="{i}" name="{name}"><mesh><vertices>{vertices}</vertices><triangles>{faces}</triangles></mesh></object>'
        )
        build.append(f'<item objectid="{i}"/>')
    with zipfile.ZipFile(output / "print.3mf", "w", zipfile.ZIP_DEFLATED) as f:
        f.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>',
        )
        f.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="r1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>',
        )
        f.writestr(
            "3D/3dmodel.model",
            '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>'
            + "".join(objects)
            + "</resources><build>"
            + "".join(build)
            + "</build></model>",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT)
    parser.add_argument("--plate", action="store_true", help="Also export print plates")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if not __debug__:
        raise RuntimeError("CAD validation requires Python assertions")
    if placements() != POS:
        raise RuntimeError("Footprints changed during startup")
    digest = hashlib.sha256(BOARD.read_bytes()).hexdigest()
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
    with tempfile.TemporaryDirectory() as work:
        file = Path(work) / "pcba.step"
        file.touch()
        subprocess.run(
            [
                "kicad-cli",
                "pcb",
                "export",
                "step",
                "--subst-models",
                "--force",
                "-o",
                str(file),
                str(BOARD),
            ],
            check=True,
        )
        pcba = placed_pcba(file)
    pieces, bolts = make(), hardware()
    report = check_fit(pieces, bolts, pcba)
    report["board_sha256"] = digest
    report["kicad"] = subprocess.check_output(["kicad-cli", "version"], text=True).strip()
    report["centres_drawing_mm"] = {
        "F1": F1, "PCB": PCB, "D6_D7": LEDS, "PMMA": GUIDES, "mount": EARS, "outer_screw": OUTER,
    }
    assert digest == hashlib.sha256(BOARD.read_bytes()).hexdigest(), "Board changed during check"
    if report["collisions"]:
        raise RuntimeError(report["collisions"])
    print("Clearances", report["gap_mm"], flush=True)

    report["models"] = save_parts(args.out, pieces, bolts, pcba, plate=args.plate)
    assert digest == hashlib.sha256(BOARD.read_bytes()).hexdigest(), "Board changed during export"
    lohi = report["models"]["assembly"]["bounds_mm"]
    report["envelope_mm"]["assembly_xyz"] = [round(lohi[i+3]-lohi[i], 4) for i in range(3)]
    (args.out / "check.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Verified", args.out)


if __name__ == "__main__":
    main()
