# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["cadquery==2.8.0"]
# ///
"""Print STLs of the controller housing: tray and lid. Units mm in the board's own axes: X from the USB
side, on the right of the case, to the left, Y from the rear to the front, Z up from the underside.
hardware() holds the fasteners and the bought parts.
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

BOARD = HERE.parent / "hardware/fsk-energymeter-controller.kicad_pcb"
OUT = HERE.parents[2] / "output" / "controller" / "3d"
# The tray prints on its floor, the lid top face down (True: turned over).
PRINT = {"tray": False, "lid": True}
STL = dict(tolerance=0.015, angular=0.1)

# Cavity X 0..99 and Y 0..56. Z planes are 0.2 mm layers from the bed of their part: the tray rises from Z 0
# to RIM and the lid hangs from TOP.
SIZE, SIZE_Y, WALL, FLOOR, LID = 99.0, 56.0, 3.0, 3.0, 4.8
RIM = 49.2
TOP = RIM + LID
LOW, HIGH, FRONT = -WALL, SIZE + WALL, SIZE_Y + WALL
RADIUS, EDGE = 4.0, 1.0

# Board STEP about its lower left corner, component side up on three tall posts near the lid. The USB
# port, 1.15 past the board's tab, ends 0.08 outside the wall as on the meter. Across, the middle
# of the board is the middle of the button.
ORIGIN = "100x84mm"
CORNER = (100.0, 84.0)
PCB = 1.6
BOARD_X, BOARD_Y, BOARD_Z = LOW + 1.07, 26.2, 34.0


def placements():
    """Footprint origins in the housing frame, from each footprint's own (at)."""
    result = {}
    for item in BOARD.read_text().split("\n\t(footprint ")[1:]:
        at = re.search(r"\n\t\t\(at ([\d.-]+) ([\d.-]+)", item)
        ref = re.search(r'\(property "Reference" "([^"]+)"', item)
        x, y = map(float, at.groups())
        result[ref[1]] = (round(x - CORNER[0] + BOARD_X, 4), round(CORNER[1] - y + BOARD_Y, 4))
    return result


def board_location():
    """Takes the KiCad board STEP to the housing frame."""
    return cq.Location(cq.Vector(BOARD_X, BOARD_Y, BOARD_Z))


POS = placements()
# M2.5 x 8 straight into the plastic, as on the meter.
PCB_SCREWS = [POS[k] for k in ("H1", "H2", "H3")]
PCB_POST_D, PCB_PILOT_D, PCB_SCREW_LENGTH = 6.0, 2.05, 8.0
PCB_PILOT_END = BOARD_Z - 7.4
# The two posts by the USB port run into the wall at full width. A web up to 2.0 below the board ties the third.
PCB_WEB = 2.0

# E-stop button, LAY37, LAY7 or LA155, after the LAY37 drawing, as depths below the panel face: the body 37 x 30, and behind it the
# contacts, 42 wide over their terminals. The wires leave at both ends, left and right.
BLOCK_X, BLOCK_Y, BLOCK_TOP, CONTACT_X, CONTACT_TOP, BUTTON_DEPTH = 37.0, 30.0, 11.2, 42.0, 28.5, 48.5
COLUMN_D, THREAD_H = 24.0, 6.0
BUTTON = (71.6, 38.2)
# The 22 mm hole and key recess of IEC 60947-5-1: 22.3 +0.4, and 24.1 across the key, 3.2 wide.
BUTTON_HOLE, KEY_REACH, KEY_W = 22.5, 12.95, 3.3
# LA155A grips little more than 1.7 of panel between its bezel, without the gasket, and the 7.3 nut on its
# bracket, so a pocket inside leaves 1.6 of the lid and takes the nut, 34.3 across its ears.
BUTTON_FACE, BUTTON_POCKET, BUTTON_NUT = TOP - 1.6, 35.4, (34.3, 7.4)
# Room for the switch and its wires, about the button axis: x0, x1, y0, y1 and depths below the panel face.
SWITCH_ROOM = [
    ('LAY37 body', -18.5, 18.5, -15, 15, 11.2, 28.5),
    ('LAY37 contacts', -21, 21, -15, 15, 28.5, 48.5),
    ('LA155 bracket', -21.2, 21.2, -14.5, 14.5, 9.0, 17.0),
    ('wire left', 20, 25, -10, -7, 33, 46),
    ('wire right', -23, -20, -10, -7, 33, 46),
]
# 18650 box holder with wire leads (DAIER BH18650-1001), opening upwards behind the board on a solid, flat
# bed: double-sided tape holds it, or a countersunk M2.5 x 6 through the one hole in its middle, straight in
# the plastic with 2.8 left below the hole.
HOLDER_L, HOLDER_W, HOLDER_H, HOLDER_X, HOLDER_Y, HOLDER_Z = 75.0, 21.5, 20.5, SIZE - 43.0, 0.3, 8.0
HOLDER_FLOOR, HOLDER_HOLE, HOLDER_SCREW_LENGTH, HOLDER_PILOT_END = 1.5, 4.2, 6.0, 2.8
HOLDER_HEAD, HOLDER_HEAD_H = 4.7, 1.1  # It rests on the edge of the plain hole, with its top just above the holder's floor.
HOLDER_HEAD_UP = (HOLDER_HEAD - HOLDER_HOLE) / 2
HOLDER_SCREW = (HOLDER_X, HOLDER_Y + HOLDER_W / 2)

# M3 x 8 through the flat lid, cutting its own thread in the four corner posts.
INSET = 4.9
LID_SCREWS = [(x, y) for x in (LOW + INSET, HIGH - INSET) for y in (LOW + INSET, FRONT - INSET)]
LID_SCREW_LENGTH, LID_PILOT_D, LID_POST_D, LID_CLEARANCE = 8.0, 2.5, 6.2, 3.4
HEAD_D, HEAD_H, BORE_D, BORE_DEPTH = 5.5, 3.0, 6.3, 3.2
SEAT = TOP - BORE_DEPTH
LID_PILOT_END = SEAT - LID_SCREW_LENGTH - 0.8

# LED light guides of 3 mm rod in a sleeve of the lid. The wall between the bores goes on down between the
# LEDs, as on the meter.
ROD_D, ROD_BORE, ROD_END = 3.0, 3.2, BOARD_Z + 3.0
GUIDES = {k: POS[k] for k in ("D3", "D4")}
SLEEVE_D, SLEEVE_END, DIVIDER, DIVIDER_END = 6.0, BOARD_Z + 3.4, 0.8, BOARD_Z + 2.0

# The meter's USB window: 0.3 round the shell of the port, in a wall of 0.8 with a pocket for the tab.
USB_Y, USB_Z = POS["J1"][1], BOARD_Z + 3.18
USB_WINDOW, USB_RADIUS, USB_WALL = (9.54, 3.76), 1.8, 0.8
USB_POCKET_W, USB_POCKET_Z = 12.8, (BOARD_Z - 0.4, BOARD_Z + 5.2)

# In the rear right corner, as far from the side as from the rear. A pocket inside leaves 3.4 of the lid.
SMA, SMA_HOLE, SMA_FACE, SMA_POCKET = (10.5, 10.5), 6.7, TOP - 3.4, 13.4

# MTS-102 straight on the right wall below the antenna, in the room the holder leaves at its right end.
TOGGLE_Y, TOGGLE_Z, TOGGLE_HOLE = SMA[1], 21.0, 6.5


def box(x0, x1, y0, y1, z0, z1, r=0.0):
    part = cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))
    return part.edges("|Z").fillet(r) if r else part


def pin(x, y, z0, z1, d):
    return cq.Workplane("XY", origin=(x, y, z0)).circle(d / 2).extrude(z1 - z0)


def rod(y, z, x0, x1, d):
    """Cylinder along X."""
    return cq.Workplane("YZ", origin=(x0, y, z)).circle(d / 2).extrude(x1 - x0)


def prism(points, y0, y1):
    """(X, Z) outline along Y."""
    return cq.Workplane("XZ", origin=(0, y1, 0)).polyline(points).close().extrude(y1 - y0)


def hexagon(af, x, y, z0, z1):
    return cq.Workplane("XY", origin=(x, y, z0)).polygon(6, af / math.cos(math.pi / 6)).extrude(z1 - z0)


def pack(items):
    return cq.Compound.makeCompound([p.val() if isinstance(p, cq.Workplane) else p for p in items])


def outer(z0, z1):
    return box(LOW, HIGH, LOW, FRONT, z0, z1, RADIUS)


def tray():
    part = outer(0, RIM).faces("<Z").edges().chamfer(EDGE)
    part = part.cut(box(0, SIZE, 0, SIZE_Y, FLOOR, RIM + 1, RADIUS - WALL))
    x0, (z0, z1) = LOW + USB_WALL, USB_POCKET_Z
    part = part.cut(prism([(x0, z0), (0.5, z0), (0.5, z1 + 0.5 - x0), (x0, z1)],
                          USB_Y - USB_POCKET_W / 2, USB_Y + USB_POCKET_W / 2))
    window = cq.Workplane("YZ", origin=(LOW - 1, USB_Y, USB_Z)).rect(*USB_WINDOW).extrude(WALL + 1)
    part = part.cut(window.edges("|X").fillet(USB_RADIUS))
    for x, y in PCB_SCREWS:
        part = part.union(pin(x, y, FLOOR - 0.5, BOARD_Z, PCB_POST_D)).cut(pin(x, y, PCB_PILOT_END, BOARD_Z + 1, PCB_PILOT_D))
    for x, y in PCB_SCREWS:
        if x < 10:
            web = box(-0.5, x, y - PCB_POST_D / 2, y + PCB_POST_D / 2, FLOOR - 0.5, BOARD_Z)
        else:
            web = box(x - 1, x + 1, y, SIZE_Y + 0.5, FLOOR - 0.5, BOARD_Z - PCB_WEB)
        part = part.union(web.cut(pin(x, y, PCB_PILOT_END, BOARD_Z + 1, PCB_PILOT_D)))
    part = part.union(box(HOLDER_X - HOLDER_L / 2, HOLDER_X + HOLDER_L / 2, -0.5, HOLDER_Y + HOLDER_W, FLOOR - 0.5, HOLDER_Z))
    part = part.cut(pin(*HOLDER_SCREW, HOLDER_PILOT_END, HOLDER_Z + 1, PCB_PILOT_D))
    for x, y in LID_SCREWS:
        part = part.union(pin(x, y, FLOOR - 0.5, RIM, LID_POST_D)).cut(pin(x, y, LID_PILOT_END, RIM + 1, LID_PILOT_D))
    part = part.cut(rod(TOGGLE_Y, TOGGLE_Z, LOW - 1, 1, TOGGLE_HOLE))
    return part.val()


def lid():
    part = outer(RIM, TOP).faces(">Z").edges().chamfer(EDGE)
    z1 = RIM + 0.5
    (x0, y), (x1, _) = GUIDES["D3"], GUIDES["D4"]
    part = part.union(box(x0, x1, y - SLEEVE_D / 2, y + SLEEVE_D / 2, SLEEVE_END, z1))
    middle = (x0 + x1) / 2
    part = part.union(box(middle - DIVIDER / 2, middle + DIVIDER / 2, y - SLEEVE_D / 2, y + SLEEVE_D / 2, DIVIDER_END, z1))
    for x, y in GUIDES.values():
        part = part.union(pin(x, y, SLEEVE_END, z1, SLEEVE_D))
    for x, y in GUIDES.values():
        part = part.cut(pin(x, y, SLEEVE_END - 1, TOP + 1, ROD_BORE))
    for x, y in LID_SCREWS:
        part = part.cut(pin(x, y, RIM - 1, TOP + 1, LID_CLEARANCE)).cut(pin(x, y, SEAT, TOP + 1, BORE_D))
    part = part.cut(pin(*SMA, RIM - 1, SMA_FACE, SMA_POCKET))
    x, y = BUTTON
    part = part.cut(pin(x, y, RIM - 1, BUTTON_FACE, BUTTON_POCKET))
    part = part.cut(box(x, x + KEY_REACH, y - KEY_W / 2, y + KEY_W / 2, RIM - 1, TOP + 1))
    return part.cut(pin(*BUTTON, RIM - 1, TOP + 1, BUTTON_HOLE)).cut(pin(*SMA, RIM - 1, TOP + 1, SMA_HOLE)).val()


def screw(x, y, seat, grip, length, d, tip, head, h, key):
    """Cap screw driven down, the head on its seat, and drawn at the tip diameter past the grip."""
    part = pin(x, y, seat, seat + h, head).edges(">Z").chamfer(0.3)
    part = part.union(pin(x, y, seat - grip, seat, d)).union(pin(x, y, seat - length, seat, tip))
    socket = cq.Workplane("XY", origin=(x, y, seat + h / 2)).polygon(6, key / math.cos(math.pi / 6))
    return part.cut(socket.extrude(h / 2 + 0.1))


def button():
    """Rover button. The collar and head above the panel follow the LAY37 drawing (D40, 26.5 high)."""
    (x, y), a, b, c = BUTTON, BLOCK_X / 2, BLOCK_Y / 2, CONTACT_X / 2
    body = box(x - a, x + a, y - b, y + b, TOP - CONTACT_TOP, TOP - BLOCK_TOP, 1.0)
    body = body.union(box(x - c, x + c, y - b, y + b, TOP - BUTTON_DEPTH, TOP - CONTACT_TOP, 1.0))
    body = body.union(pin(x, y, TOP - BLOCK_TOP - 1, BUTTON_FACE, COLUMN_D)).union(pin(x, y, BUTTON_FACE - 1, RIM + THREAD_H, 22.0))
    collar = pin(x, y, TOP, TOP + 2.6, 29.0).cut(pin(x, y, TOP - 1, TOP + 4, 22.0))
    head = (cq.Workplane("XZ", origin=(x, y, TOP + 2.6))
            .polyline([(0, 0.0), (11.5, 0.0), (11.5, 8.0), (16.5, 9.5), (20.0, 12.0), (20.0, 18.4)])
            .threePointArc((14.2, 22.65), (0, 23.9)).close().revolve(360, (0, 0, 0), (0, 1, 0)))
    head = head.cut(pin(x, y, TOP, RIM + THREAD_H, 22.0))
    return {"BUTTON_BODY": body.val(), "BUTTON_COLLAR": collar.val(), "BUTTON_HEAD": head.val()}


def toggle():
    """MTS-102 with the lever up."""
    x, y, z = 0.0, TOGGLE_Y, TOGGLE_Z
    body = box(x, x + 9.5, y - 3.95, y + 3.95, z - 6.6, z + 6.6).union(rod(y, z, x - 8.9, x, 6.0))
    for i in (-1, 0, 1):
        body = body.union(box(x + 9, x + 13.5, y - 0.4, y + 0.4, z + 4.7 * i - 1.0, z + 4.7 * i + 1.0))
    lever = rod(y, z, x - 19.9, x - 6, 3.0).rotate((x - 6, y, z), (x - 6, y + 1, z), 12)
    nut = (cq.Workplane("YZ", origin=(LOW - 1.5, y, z)).polygon(6, 8.0 / math.cos(math.pi / 6)).extrude(1.5)
           .cut(rod(y, z, LOW - 2, LOW + 1, 6.0)))
    return {"TOGGLE": body.union(lever).val(), "TOGGLE_NUT": nut.val()}


def holder():
    """The holder with its screw, and a D18.65 x 65.3 cell."""
    x, y0, z0, w, d = HOLDER_X, HOLDER_Y, HOLDER_Z, HOLDER_W, HOLDER_H
    half, (sx, sy), floor = HOLDER_L / 2, HOLDER_SCREW, z0 + HOLDER_FLOOR
    case = box(x - half, x + half, y0, y0 + w, z0, z0 + d)
    case = case.cut(box(x - half + 1.85, x + half - 1.85, y0 + 1.0, y0 + w - 1.0, floor, z0 + d + 1))
    top = floor + HOLDER_HEAD_UP
    case = case.cut(pin(sx, sy, z0 - 1, floor + 1, HOLDER_HOLE))
    head = cq.Workplane(obj=cq.Solid.makeCone(1.25, HOLDER_HEAD / 2, HOLDER_HEAD_H, cq.Vector(sx, sy, top - HOLDER_HEAD_H)))
    screw_ = head.union(pin(sx, sy, z0, top - HOLDER_HEAD_H, 2.5)).union(pin(sx, sy, top - HOLDER_SCREW_LENGTH, z0, PCB_PILOT_D))
    screw_ = screw_.cut(cq.Workplane("XY", origin=(sx, sy, top - 0.7)).polygon(6, 1.5 / math.cos(math.pi / 6)).extrude(1))
    cell = rod(sy, top + 18.65 / 2, x - 33.8, x + 31.5, 18.65).edges().fillet(0.8)
    return {"HOLDER": case.val(), "HOLDER_SCREW": screw_.val(), "CELL": cell.val()}


def antenna():
    """SMA bulkhead with its nut, and the wireless module's whip."""
    x, y = SMA
    body = (hexagon(11, x, y, SMA_FACE - 3.4, SMA_FACE).union(pin(x, y, SMA_FACE - 0.5, SMA_FACE + 13, 6.35))
            .union(pin(x, y, SMA_FACE - 13.4, SMA_FACE - 3.4, 3.4)))
    washer = pin(x, y, TOP, TOP + 1.1, 10.2).cut(pin(x, y, TOP - 1, TOP + 2, 6.6))
    nut = hexagon(8, x, y, TOP + 1.1, TOP + 2.85).cut(pin(x, y, TOP, TOP + 4, 6.5))
    start = TOP + 3.4
    whip = pin(x, y, start, start + 30.8, 12.7).cut(pin(x, y, start - 1, SMA_FACE + 13.05, 6.5))
    whip = whip.union(cq.Workplane(obj=cq.Solid.makeCone(6.5, 5.5, 172.2, cq.Vector(x, y, start + 30.8))))
    return {"SMA_BODY": body.val(), "SMA_WASHER": washer.val(), "SMA_NUT": nut.val(), "WHIP": whip.val()}


def wiring():
    """Example runs as (name, diameter, centre line). The cell and toggle wires leave the board from below and stay
    in the tray. The last three run to the lid, with the slack to turn it over to the front laid over the cell."""
    (bx, y), (px, _), (ex, _), (ux, uy) = (POS[k] for k in ("J2", "J3", "J5", "J4"))
    pitch, under, over = 1.27, BOARD_Z - 0.1, BOARD_Z + PCB + 0.1
    (e0, e1), cell_y, cell_z = (HOLDER_X - HOLDER_L / 2 - 1.05, HOLDER_X + HOLDER_L / 2 + 1.05), HOLDER_Y + HOLDER_W / 2, HOLDER_Z + 10
    tx, terminal = 14.3, TOGGLE_Z - 4.7
    right, left, ey, ez = BUTTON[0] - CONTACT_X / 2 - 1.0, BUTTON[0] + CONTACT_X / 2 + 1.0, BUTTON[1] - 8.5, TOP - 40
    low = HOLDER_Z + HOLDER_H + 1.0  # the wires over the cell, and the coax over them
    high, tail = low + 2.4, SMA_FACE - 13.4

    def drop(x, to, z):
        """From the board straight down to the height of the terminal, then rearwards to it."""
        return [(x, y, under), (x, y, z), (to[0], y - 8, z), (*to, z)]

    def hop(x, lane):
        """From the top of the board over its rear edge, down to a lane over the cell."""
        return [(x, y, over), (x, y, over + 3.4), (x, 22, over + 3.4), (x, 18, low), (x, lane, low)]

    wires = [
        drop(bx - pitch, (e0, cell_y), cell_z),
        [(bx + pitch, y, under), (bx + pitch, y, low), (bx + pitch, 1.5, low), (89.5, 1.5, low), (e1, 6.5, low), (e1, cell_y, low), (e1, cell_y, cell_z)],
        drop(px - pitch, (tx, TOGGLE_Y), terminal),
        drop(px + pitch, (tx, TOGGLE_Y), TOGGLE_Z),
        hop(ex + pitch, 12.0) + [(72, 12.0, low), (72, 20.5, low), (right, 20.5, low), (right, ey, low), (right, ey, ez)],
        hop(ex - pitch, 10.0) + [(86, 10.0, low), (left + 1, 22, low), (left + 1, ey, low - 3), (left, ey, ez)],
    ]
    coax = [(ux, uy - 1.6, BOARD_Z + PCB + 2.0), (ux, 18, high + 2.0), (66, 18, high), (66, 4, high), (24, 4, high), (*SMA, high - 0.9), (*SMA, tail)]

    def line(points, r):
        """Straight runs with an arc of radius r at every corner."""
        points = [cq.Vector(*q) for q in points]
        edges, start = [], points[0]
        for before, corner, after in zip(points, points[1:], points[2:]):
            u, v = (before - corner).normalized(), (after - corner).normalized()
            half = u.getAngle(v) / 2
            reach = r / math.tan(half)
            first, last = corner + u * reach, corner + v * reach
            middle = corner + (u + v).normalized() * (r / math.sin(half) - r)
            edges += [cq.Edge.makeLine(start, first), cq.Edge.makeThreePointArc(first, middle, last)]
            start = last
        return cq.Wire.assembleEdges(edges + [cq.Edge.makeLine(start, points[-1])])

    return [("WIRES", 1.3, line(w, 3.0)) for w in wires] + [("COAX", 1.13, line(coax, 5.8))]


def hardware():
    parts = {
        "PCB_SCREWS": pack([screw(x, y, BOARD_Z + PCB, PCB, PCB_SCREW_LENGTH, 2.5, PCB_PILOT_D, 4.5, 2.5, 2.0)
                            for x, y in PCB_SCREWS]),
        "LID_SCREWS": pack([screw(x, y, SEAT, SEAT - RIM, LID_SCREW_LENGTH, 3.0, LID_PILOT_D, HEAD_D, HEAD_H, 2.5) for x, y in LID_SCREWS]),
    }
    top = BOARD_Z + PCB
    parts["COAX_PLUG"] = pin(*POS["J4"], top + 1.35, top + 2.6, 3.0).val()
    for ref, (x, y) in GUIDES.items():
        parts["ROD_" + ref] = pin(x, y, ROD_END, TOP, ROD_D).val()
    return parts | button() | toggle() | holder() | antenna()


def make():
    return {"tray": tray(), "lid": lid()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name, part in make().items():
        path = args.out / f"controller-{name}.stl"
        cad.write_stl(cad.Pose(part, PRINT[name]).shape, path, **STL)
        print(path, flush=True)


if __name__ == "__main__":
    main()
