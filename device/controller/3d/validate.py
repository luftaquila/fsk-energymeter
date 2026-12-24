# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["cadquery==2.8.0"]
# ///
"""Checks the controller housing against the KiCad board. Writes no files; a failed check exits non-zero."""
import itertools
import math
import re
import tempfile
from pathlib import Path

import cadquery as cq
import numpy as np

import housing as h
from housing import cad

# Assembly order: toggle, holder, board, then the lid with the button, the SMA and the rods. Each path runs
# from the seated position outwards as (dx, dy, dz) moves.
# The board swings up off its posts about the USB side, leaves the window, and rises.
BOARD_TILT, BOARD_OUT, BOARD_UP = 4.0, 3.6, 3.6
TOGGLE_PATH = [(20.2, 0, 0), (0, 0, 40)]
LIFT = 60.0
# A 2 mm hex driver with a 75 mm blade: room round its shaft, and the handle well above the rim.
DRIVER_D, BLADE = 7.0, 75.0
CLEAR = 1e-4


def solid(*args):
    return h.box(*args).val()


def boxed(shape):
    """Bounding box as a solid. OCCT's distance reads 0 for some of KiCad's part models."""
    x0, y0, z0, x1, y1, z1 = cad.bounds(shape)
    return solid(x0, x1, y0, y1, z0, z1)


def check_layers():
    """Functional heights are whole 0.2 mm layers from the bed of their part."""
    tray = [h.FLOOR, h.BOARD_Z, h.PCB_PILOT_END, h.HOLDER_Z, h.HOLDER_PILOT_END, h.LID_PILOT_END, h.RIM, *h.USB_POCKET_Z]
    lid = [h.TOP - z for z in (h.RIM, h.SEAT, h.SMA_FACE, h.BUTTON_FACE, h.SLEEVE_END, h.DIVIDER_END)]
    for z in tray + lid:
        assert abs(z / 0.2 - round(z / 0.2)) < 1e-6, z
    print('layers: functional heights on 0.2 mm layers', flush=True)


def check_models(d):
    for k, v in d.items():
        assert v.isValid() and v.Volume() > 0, k
    for k in ('TRAY', 'LID'):
        assert len(d[k].Solids()) == 1, k
    errors = [(a, b, v) for (a, p), (b, q) in itertools.combinations(d.items(), 2) if (v := cad.clash(p, q)) > CLEAR]
    assert not errors, errors
    b = cad.bounds(d['TRAY'].fuse(d['LID']))
    head = cad.bounds(d['BUTTON_HEAD'])
    assert all(b[i] < head[i] and head[i + 3] < b[i + 3] for i in range(2)), 'button head past the case'
    print('button centre from the left, right, front, rear edge', [round(e, 1) for e in (b[3] - h.BUTTON[0], h.BUTTON[0] - b[0], b[4] - h.BUTTON[1], h.BUTTON[1] - b[1])])
    print('models: no interference among', len(d), 'parts, case', [round(b[i + 3] - b[i], 2) for i in range(3)], flush=True)


def check_bores(tray):
    """Require 1.6 of plastic around every lid screw pilot, blind bores and full board posts."""
    r = h.LID_PILOT_D / 2
    for x, y in h.LID_SCREWS:
        wall = h.pin(x, y, h.LID_PILOT_END - 1, h.RIM, 2 * r + 3.2).cut(h.pin(x, y, h.LID_PILOT_END, h.RIM, 2 * r))
        assert wall.val().cut(tray).Volume() < 1e-5, ((x, y), 'thin screw post')
        assert not cad.clash(tray, h.pin(x, y, h.LID_PILOT_END, h.RIM, 2 * r).val()), ((x, y), 'blocked pilot')
    assert h.SEAT - h.LID_SCREW_LENGTH > h.LID_PILOT_END
    for x, y in h.PCB_SCREWS:
        post = h.pin(x, y, 0, h.BOARD_Z, h.PCB_POST_D).cut(h.pin(x, y, h.PCB_PILOT_END, h.BOARD_Z, h.PCB_PILOT_D))
        assert post.val().cut(tray).Volume() < 1e-5, ((x, y), 'missing board post')
    assert h.BOARD_Z + h.PCB - h.PCB_SCREW_LENGTH > h.PCB_PILOT_END
    x, y = h.HOLDER_SCREW
    post = h.pin(x, y, 0, h.HOLDER_Z, h.PCB_POST_D).cut(h.pin(x, y, h.HOLDER_PILOT_END, h.HOLDER_Z, h.PCB_PILOT_D))
    assert post.val().cut(tray).Volume() < 1e-5, 'missing holder boss'
    assert h.HOLDER_Z + 1.0 - h.HOLDER_SCREW_LENGTH > h.HOLDER_PILOT_END, 'holder screw through the floor'
    print('bores: lid screw posts, board posts, holder boss and blind ends', flush=True)


def board_parts():
    text = h.BOARD.read_text()
    refs = {re.search(r'\(property "Reference" "([^"]+)"', fp)[1]
            for fp in text.split("\n\t(footprint ")[1:] if '(model "' in fp}
    items = cad.board_step(h.BOARD, "--no-dnp", "--user-origin", h.ORIGIN)
    names = [n for n, _ in items]
    pcb = [n for n in names if n not in refs]
    assert len(pcb) == 1 and set(names) - set(pcb) == refs, (pcb, refs ^ set(names))
    return {('PCB' if n == pcb[0] else n): s.moved(h.board_location()) for n, s in items}


def check_board(d, parts):
    hits = [(p, q, c) for p, v in parts.items() for q, s in d.items() if (c := cad.clash(v, s)) > CLEAR]
    assert not hits, hits
    x0, y0, _, x1, y1, _ = cad.bounds(parts['PCB'])
    assert x1 - x0 < 50.1 and y1 - y0 < 50.1, 'board over 50 x 50'
    # The port ends just outside the wall and fills its window but for the gap all round.
    face, a, _, _, b, _ = cad.bounds(parts['J1'])
    assert 0 < h.LOW - face < 0.1, face
    assert h.LOW + h.USB_WALL + 0.2 < x0, x0
    port = cad.bounds(parts['J1'].intersect(solid(h.LOW - 1, h.LOW + h.USB_WALL, a - 1, b + 1, 0, h.RIM)))
    y, z, (u, v) = h.USB_Y, h.USB_Z, h.USB_WINDOW
    gaps = [port[1] - y + u / 2, y + u / 2 - port[4], port[2] - z + v / 2, z + v / 2 - port[5]]
    assert all(0.25 < g < 0.35 for g in gaps), gaps
    print('usb: face', round(h.LOW - face, 2), 'outside the wall, gaps', np.round(gaps, 2).tolist(), flush=True)
    for ref, (x, y) in h.GUIDES.items():
        led = cad.bounds(parts[ref])
        gap = h.ROD_END - led[5]
        assert 0 < gap < 1 and abs(x - (led[0] + led[3]) / 2) < 0.05 and abs(y - (led[1] + led[4]) / 2) < 0.2, (ref, gap)
        assert h.DIVIDER_END < led[5] - 0.6, (ref, 'light passes under the divider')
        reach = math.dist((x, y), h.BUTTON) - h.ROD_D / 2
        assert reach > cad.bounds(d['BUTTON_HEAD'])[3] - h.BUTTON[0] + 2, (ref, 'under the button head')
    print('board:', len(parts), 'board parts, no interference with', len(d), 'housing parts', flush=True)
    floor = h.TOP - h.BUTTON_DEPTH - h.FLOOR
    assert floor > 1.9, floor
    near = min((d['BUTTON_BODY'].distance(boxed(v)), k) for k, v in (parts | {'HOLDER': d['HOLDER']}).items())
    near = min(near, (d['BUTTON_BODY'].distance(d['TRAY']), 'TRAY'))
    assert near[0] > 1, near
    print('  button block', round(floor, 2), 'above the floor,', round(near[0], 2), 'from', near[1], flush=True)


def check_switches(d, parts):
    """Room for the switch and its wires, and its way down past the board as the lid closes."""
    (x, y), fixed = h.BUTTON, {k: d[k] for k in ('TRAY', 'HOLDER', 'CELL', 'TOGGLE', 'SMA_BODY')} | parts
    d_nut, h_nut = h.BUTTON_NUT
    nut = h.pin(x, y, h.BUTTON_FACE - h_nut, h.TOP + 60, d_nut).val()
    errors = [('nut', k, round(c, 2)) for k, v in fixed.items() if (c := cad.clash(nut, v)) > CLEAR]
    assert not cad.clash(h.pin(x, y, h.BUTTON_FACE - h_nut, h.BUTTON_FACE, d_nut).val(), d['LID']), 'no room for the nut'
    for name, x0, x1, y0, y1, top, bottom in h.SWITCH_ROOM:
        still = solid(x + x0, x + x1, y + y0, y + y1, h.TOP - bottom, h.TOP - top)
        way = solid(x + x0, x + x1, y + y0, y + y1, h.TOP - bottom, h.TOP + 60)
        errors += [(name, k, round(c, 2)) for k, v, room in [('LID', d['LID'], still)] + [(k, v, way) for k, v in fixed.items()]
                   if (c := cad.clash(room, v)) > CLEAR]
    assert not errors, errors
    print('switches: room and way in for nut,', ', '.join(r[0] for r in h.SWITCH_ROOM), flush=True)


def check_button(d, parts):
    """A loose button meets the holder or the case before it reaches the board."""
    def turned(angle):
        return d['BUTTON_BODY'].rotate(cq.Vector(*h.BUTTON, 0), cq.Vector(*h.BUTTON, 1), angle)

    for sign in (-1, 1):
        play = next(a for a in np.arange(0.25, 10, 0.25) if any(cad.clash(turned(sign * float(a)), d[k]) > CLEAR for k in ('TRAY', 'HOLDER')))
        near = min(turned(sign * float(play)).distance(boxed(v)) for v in parts.values())
        assert play < 5 and near > 0.5, (play, near)
        print('button: turned', 'left' if sign > 0 else 'right', 'it stops at', float(play), 'degrees,', round(near, 2), 'from the board', flush=True)


def check_wiring(d, parts):
    """Each run keeps its radius away from every part, leaving out the last 1.5 mm at both ends, and clear of the others."""
    fixed, errors = [(k, v, cad.bounds(v)) for k, v in (d | parts).items()], []
    for i, (name, diameter, path) in enumerate(h.wiring()):
        length, near = path.Length(), []
        for s in np.arange(1.5, length - 1.5, 1.0):
            q = path.positionAt(s / length).toTuple()  # as a fraction of the length
            for k, v, b in fixed:
                if all(b[a] - diameter < q[a] < b[a + 3] + diameter for a in range(3)):
                    near.append((round(v.distance(cq.Vertex.makeVertex(*q)), 3), k, np.round(q, 1).tolist()))
        if near and min(near)[0] < diameter / 2:
            errors.append((name, i, min(near)))
    assert not errors, errors
    lines = [(d_, np.array([p.positionAt(t).toTuple() for t in np.linspace(0, 1, round(4 * p.Length()))])) for _, d_, p in h.wiring()]
    gaps = [np.linalg.norm(p[:, None] - q[None], axis=2).min() - (a + b) / 2 for (a, p), (b, q) in itertools.combinations(lines, 2)]
    assert min(gaps) > 0.5, ('runs too close', round(min(gaps), 2))
    # Straight from the board over the front rim to the lid lying upside down before the case, at the rim's height.
    for name, _, path in h.wiring()[-3:]:
        a, (x, y, z) = path.startPoint().toTuple(), path.endPoint().toTuple()
        b = (x, 2 * h.FRONT - y, 2 * h.RIM - z)
        need = min(math.dist(a, q) + math.dist(q, b) for q in ((x, h.FRONT, h.RIM) for x in range(int(h.SIZE))))
        assert path.Length() > need + 5, (name, 'too short to open the lid', round(path.Length()), round(need))
        print('  ', name, round(path.Length()), 'long,', round(need), 'needed to turn the lid over', flush=True)
    print('wiring:', len(h.wiring()), 'example runs clear of every part and of each other, lengths',
          [round(p.Length()) for *_, p in h.wiring()], flush=True)


def swing(parts, fixed):
    """The board and its parts in small steps out of the USB window. Parts other than the port are boxes."""
    items = [v if k in ('J1', 'PCB') else boxed(v) for k, v in parts.items()]
    x0, y0, z0, x1, y1, z1 = cad.bounds(parts['PCB'])
    items[list(parts).index('PCB')] = solid(h.BOARD_X + 2.5, x1, y0, y1, z0, z1)
    items.append(solid(x0, h.BOARD_X + 3, h.USB_Y - 6, h.USB_Y + 6, z0, z1))
    board, axis = cq.Compound.makeCompound(items), (h.BOARD_X, 0, h.BOARD_Z)
    poses = [(t, 0, 0) for t in np.linspace(0, BOARD_TILT, 5)]
    poses += [(BOARD_TILT, x, 0) for x in np.linspace(0, BOARD_OUT, 13)[1:]]
    poses += [(BOARD_TILT, BOARD_OUT, z) for z in np.linspace(0, BOARD_UP, 5)[1:]]
    poses += [(t, BOARD_OUT, BOARD_UP) for t in np.linspace(BOARD_TILT, 0, 5)[1:]]
    for tilt, x, z in poses:
        moved = board.rotate(cq.Vector(*axis), cq.Vector(axis[0], 1, axis[2]), -float(tilt)).translate((float(x), 0, float(z)))
        for k, part in fixed.items():
            assert (v := cad.clash(moved, part)) < CLEAR, ('board swing', k, tilt, x, z, v)
    print('path: board out of the USB window, clear', flush=True)


def sweep(name, items, path, fixed, start=(0, 0, 0)):
    """Move boxes along the path; the volume each passes through must stay clear of the fixed parts."""
    offset = np.array(start, float)
    for i, move in enumerate(path):
        move = np.array(move, float)
        for b in items:
            low, high = np.array(b[:3]) + offset, np.array(b[3:]) + offset
            low, high = np.minimum(low, low + move), np.maximum(high, high + move)
            tool = solid(low[0], high[0], low[1], high[1], low[2], high[2])
            for k, v in fixed.items():
                assert cad.clash(tool, v) < CLEAR, (name, 'step', i + 1, k, np.round(b, 2).tolist())
        offset += move
    print(f'path: {name}, clear', flush=True)


def check_assembly(d, parts):
    fitted = {'TRAY': d['TRAY']}
    up = [(0, 0, LIFT)]
    y, z = h.TOGGLE_Y, h.TOGGLE_Z
    # The bushing and lever run inside the panel hole.
    sweep('toggle', [(0, y - 3.95, z - 6.6, 13.5, y + 3.95, z + 6.6)], TOGGLE_PATH, fitted)
    fitted |= {k: d[k] for k in ('TOGGLE', 'TOGGLE_NUT')}
    sweep('holder', [cad.bounds(d['HOLDER'])], up, fitted)
    tool = h.pin(*h.HOLDER_SCREW, h.HOLDER_Z + h.HOLDER_FLOOR, h.TOP + 60, DRIVER_D).val()
    assert not any(cad.clash(tool, v) > CLEAR for v in fitted.values()), 'holder screw driver'
    sweep('cell', [cad.bounds(d['CELL'])], up, fitted | {'PCB': parts['PCB']})
    fitted |= {k: d[k] for k in ('HOLDER', 'HOLDER_SCREW')}
    swing(parts, fitted)
    sweep('board', [cad.bounds(v) for v in parts.values()], up, fitted, (BOARD_OUT, 0, BOARD_UP))
    seat = h.BOARD_Z + h.PCB
    for x, y in h.PCB_SCREWS:
        tool = h.pin(x, y, seat + 2.5, h.TOP + 60, DRIVER_D).val()
        for k, v in (fitted | {k: v for k, v in parts.items() if k != 'PCB'}).items():
            assert not cad.clash(tool, v), ('board screw driver', k, x, y)
    depth = h.RIM - seat - 1.25  # to the bottom of the socket
    assert depth < BLADE - 20, depth
    print('path: driver', DRIVER_D, 'mm straight to every board screw,', round(depth, 1), 'below the rim', flush=True)
    fitted |= {'PCB_SCREWS': d['PCB_SCREWS']} | parts
    fitted |= {k: d[k] for k in ('CELL', 'COAX_PLUG')}
    # The button enters the lid from below on the bench, and the lid goes on straight down.
    lid = {k: d[k] for k in ('LID', 'BUTTON_BODY', 'SMA_BODY', 'ROD_D3', 'ROD_D4')}
    for up_by in [*np.arange(0, 8, 0.2), *np.arange(8, LIFT, 2.0)]:
        for (k, v), (n, f) in itertools.product(lid.items(), fitted.items()):
            assert cad.clash(v.translate((0, 0, float(up_by))), f) < CLEAR, ('lid', round(float(up_by), 1), k, n)
    whip = d['WHIP']
    for x, y in h.LID_SCREWS:
        tool = h.pin(x, y, h.SEAT + h.HEAD_H, h.TOP + 100, 6.0).val()
        assert not any(cad.clash(tool, v) for v in (whip, d['SMA_NUT'], d['BUTTON_HEAD'])), ('lid screw driver', x, y)
    print('path: lid and its screw drivers, clear', flush=True)


def check_print(d):
    """Overhangs over 45 degrees only at the counterbores and the short roofs of the wall openings."""
    def allowed(name, p):
        if name == 'lid':
            return lambda t: any(cad.flat_disc(t, p.point(x, y, h.SEAT), h.BORE_D / 2) for x, y in h.LID_SCREWS)
        toggle = p.point(0, h.TOGGLE_Y, h.TOGGLE_Z)
        (u, v), y = h.USB_WINDOW, h.USB_Y
        x0, y0, roof = p.point(h.LOW, y - u / 2, h.USB_Z + v / 2)
        drop = h.USB_RADIUS * (1 - math.cos(math.pi / 4)) + 0.01
        return lambda t: (cad.on_cylinder_x(t, toggle, h.TOGGLE_HOLE / 2)
                          or all(x0 - .01 < q[0] < x0 + h.USB_WALL + .01 and y0 - .01 < q[1] < y0 + u + .01
                                 and roof - drop < q[2] < roof + .01 for q in t))

    with tempfile.TemporaryDirectory() as work:
        for name, flip in h.PRINT.items():
            p = cad.Pose(d[name.upper()], flip)
            triangles = cad.write_stl(p.shape, Path(work) / f'{name}.stl', **h.STL)
            steep, ok = cad.overhangs(triangles), allowed(name, p)
            # Facets of the corner chamfers and post cones pass 45 degrees by a little.
            steep = steep[cad.normals(steep)[:, 2] < -math.sin(math.radians(48))]
            bad = [t for t in steep if not ok(t)]
            assert not bad, (name, len(bad), np.round(bad[0], 3).tolist())
            print(f'print: controller-{name}, {cad.area(steep):.1f} mm2 over 48 deg, all at allowed spots', flush=True)


def main():
    if not __debug__:
        raise RuntimeError("Validation needs Python assertions")
    digest = cad.sha256(h.BOARD)
    d = {k.upper(): v for k, v in h.make().items()} | h.hardware()
    check_layers()
    check_models(d)
    check_bores(d['TRAY'])
    parts = board_parts()
    check_board(d, parts)
    check_switches(d, parts)
    check_button(d, parts)
    check_wiring(d, parts)
    check_assembly(d, parts)
    check_print(d)
    assert digest == cad.sha256(h.BOARD), "Board changed during the check"
    print('PASS')


if __name__ == '__main__':
    main()
