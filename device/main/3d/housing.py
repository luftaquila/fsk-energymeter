# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["cadquery==2.8.0"]
# ///
"""Print STLs of the main housing: tray, panel and cover. FSK v2 F outer screw, unpowered FDM
fit prototype. validate.py checks the parts against the board. Internal coordinates in mm, in
the housing frame: the PCB before its 90 degree clockwise turn in KiCad. Board input is
turned back on load. Helpers take positive drawing Y, mapped to -Y in model space.
The F1 plane is derived from the uncompressed gasket in the placed STEP.
"""

import argparse
import math
import re
import sys
from pathlib import Path

import cadquery as cq

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "common" / "3d"))
import cad  # noqa: E402

BOARD = HERE.parent / "hardware/fsk-energymeter-main.kicad_pcb"
OUT = HERE.parents[2] / "output" / "main" / "3d"
# The tray prints on its base. The cover and the panel print top face down, so their lap lips
# stand up.
PRINT = {"tray": False, "panel": True, "cover": True}
STL = dict(tolerance=0.018, angular=0.1)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name, part in make().items():
        path = args.out / f"main-{name}.stl"
        cad.write_stl(cad.Pose(part, PRINT[name]).shape, path, **STL)
        print(path, flush=True)


if __name__ == "__main__":
    main()
