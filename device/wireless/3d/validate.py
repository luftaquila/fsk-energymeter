# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["cadquery==2.8.0", "python-fcl==0.7.0.11"]
# ///
"""Checks for the wireless enclosure and mounts. Reads housing.py, mounts.py and the KiCad
board only. The board STEP is exported with kicad-cli into a temporary folder. Writes no files.
A failed check raises and ends the run with a non-zero exit code.
"""
import itertools
import math
import re
import tempfile
from pathlib import Path

import cadquery as cq
import fcl
import numpy as np

from housing import (BOARD_DX, FACE, LID_BORE_FLOOR, LID_JOINT, LID_ROWS, LID_SEAT, LID_SIDES, M2_BORE,
                     PCB_POST_D, PCB_POSTS, POST_BORE, PRINT, RIM_BOLTS, RIM_BOSS, RIM_DROP,
                     SEAT_BORE, SEAT_DEPTH,
                     SMA_X, STL, BOSS_RADIUS, FLOOR, HOOP_X, X, Y, box, build, cad, pin, sh, tube)
from mounts import CY, MOUNTS, PIVOT, REAR, hardware, plate, vehicle

BOARD = Path(__file__).resolve().parents[1] / "hardware" / "fsk-energymeter-wireless.kicad_pcb"
# KiCad places the board outline (125.25..171.75, 85.75..124.25) at x -18..28.5, y 0..38.5.
ORIGIN = "143.25x124.25mm"
M12_AXIS = 14.1012
# Parts the board and its components must not enter once assembled.
ASSEMBLED = ["TRAY", "LID", "GPS", "PCB_SCREWS", "PCB_INSERTS", "SMA_BODY", "SMA_BOOT", "LID_SCREWS",
             "LID_INSERTS"]
# Board insertion keyframes: [u, pitch a (deg, M12 end up < 0), roll b (deg, right side down > 0),
# GPS edge y, right edge height]. The left edge stays at x -18.2. The board first comes down with
# its GPS edge at y 48.0, 5.5 from the inner wall, to pass the SMA-side rim bolt.
KEYS = [[0, -18, 20, 48.0, 34], [.22, -18, 20, 48.0, 7.0], [.30, -18, 20, 52.6, 7.0],
        [.32, -18, 20, 52.6, 5.5], [.51, -18, 0, 52.6, 5.5], [.75, 0, 0, 52.6, 4.45],
        [.8, 0, 0, 52.6, 4.03], [.98, 0, 0, 38.5, 4.03], [1, 0, 0, 38.5, 4.0]]
EDGE = (-18.0 + BOARD_DX, 38.5, 4.0)  # left edge, GPS edge and underside of the seated board
WIDTH = 46.5
STAGES = (("descent", 0, .32), ("roll", .32, .51), ("pitch", .51, .75), ("settle", .75, .8))
MESH = (.008, .05)  # tessellation tolerance and angle for the path check


def check_posts(tray):
    """Require the entire annulus at all heights, plus a clear blind bore."""
    for ref, (x, y) in PCB_POSTS.items():
        bore = sh(pin(x, y, POST_BORE, 4.2, M2_BORE/2))
        post = sh(pin(x, y, 0, 4., PCB_POST_D/2).cut(bore))
        missing = post.cut(tray).Volume()
        assert missing < 1e-5, (ref, 'missing post volume', missing)
        assert cad.clash(tray, bore) < 1e-5, (ref, 'obstructed insert')
        floor = sh(pin(x, y, FACE, POST_BORE, M2_BORE/2))
        assert floor.cut(tray).Volume() < 1e-5, (ref, 'open insert floor')


def check_lid_bores(tray, inserts):
    """Require the 1.3 M2 wall from each lid insert top to the bore floor, and a closed floor."""
    r = M2_BORE/2
    for s in inserts.Solids():
        b = s.BoundingBox()
        x, y = (b.xmin+b.xmax)/2, (b.ymin+b.ymax)/2
        wall = pin(x, y, LID_BORE_FLOOR, b.zmax, r+1.3).cut(pin(x, y, LID_BORE_FLOOR-1, b.zmax+1, r))
        assert sh(wall).cut(tray).Volume() < 1e-5, ((x, y), 'thin lid insert wall')
        assert sh(pin(x, y, LID_BORE_FLOOR-1, LID_BORE_FLOOR, r)).cut(tray).Volume() < 1e-5, ((x, y), 'open lid insert floor')
        assert cad.clash(tray, sh(pin(x, y, LID_BORE_FLOOR, b.zmax, r))) < 1e-5, ((x, y), 'obstructed lid insert')


def check_seats(tray):
    """Require the full bottom and a blind rear M3 seat inside a solid corner."""
    assert abs(cad.bounds(tray)[2] - FACE) < .005
    bed = box(-27, 36, -5.5, 57.5, FACE, 0, 3.4)
    for x, y in itertools.product(X, Y):
        bore = pin(x, y, FACE-.1, FACE+SEAT_DEPTH, SEAT_BORE/2)
        bed = bed.cut(bore)
        pad = pin(x, y, FACE, FACE+SEAT_DEPTH+FLOOR, BOSS_RADIUS)
        assert sh(pad.cut(bore)).cut(tray).Volume() < .00001, (x, y)
        assert not cad.clash(tray, sh(bore))
    assert sh(bed).cut(tray).Volume() < .00001


def check_models(d):
    for k, v in d.items():
        assert v.isValid() and v.Volume() > 0, k
        if k in ('TRAY', 'LID', 'SEAL'):
            assert len(v.Solids()) == 1, k
    errors = [(k, n, v) for (k, x), (n, y) in itertools.combinations(d.items(), 2) if (v := cad.clash(x, y)) > .0001]
    assert not errors, errors
    print('models: no interference among', len(d), 'parts', flush=True)


def check_mounts(d):
    """Each mount with its vehicle-side parts: no interference with the enclosure or each other,
    the M3 and clamp bolt paths, and for the fork the pivot tool path and the pitch stops."""
    for name, variant in MOUNTS.items():
        mount = variant(plate())
        assert mount.isValid() and len(mount.Solids()) == 1, name
        for x, y in itertools.product(X, Y):
            assert not cad.clash(sh(pin(x, y, -100, REAR-.5, 3)), mount), (name, x, y)
        parts = dict(ADAPTER=mount, **vehicle(name))
        for k, v in parts.items():
            assert v.isValid() and v.Volume() > 0, (name, k)
        fitted = dict(d, **parts)
        for (a, p), (b, q) in itertools.combinations(fitted.items(), 2):
            if a in parts or b in parts:
                assert (hit := cad.clash(p, q)) < .0001, (name, a, b, hit)
        for s in parts['CLAMP_SCREWS'].Solids():
            x0, y0, z0, x1, y1, _ = cad.bounds(s)
            stem = sh(pin((x0+x1)/2, (y0+y1)/2, -100, z0, 3))
            assert not any(cad.clash(stem, parts[k]) for k in ('HOOP', 'CLAMP_LOWER', 'CLAMP_UPPER')), name
        if name == 'fork':
            # The stops end the pitch beyond 0.4 degrees either way.
            for angle in (-.6, -.3, .3, .6):
                hit = cad.clash(mount.rotate((0, CY, PIVOT), (1, CY, PIVOT), angle), parts['RECEIVER'])
                print(f'mounts: fork pitch {angle:+.1f} deg, overlap {hit:.3f} mm3', flush=True)
                assert (hit > 0) == (abs(angle) > .4), angle
            for side in (-1, 1):
                stem = sh(cq.Workplane("YZ", origin=(HOOP_X+side*8.7, CY, PIVOT)).circle(6).extrude(70*side))
                assert not cad.clash(stem, mount) and not cad.clash(stem, parts['RECEIVER']), side
        depth = cad.bounds(d['LID'])[5] - min(cad.bounds(v)[2] for v in fitted.values())
        print(f'mounts: {name}, lid to rear {depth:.2f} mm', flush=True)
    print('mounts: no interference with the vehicle-side parts, M3 and clamp bolt paths clear', flush=True)


def board_parts(d):
    """Board and components from KiCad, the M12 connector split at the wall."""
    items = cad.board_step(BOARD, "--no-dnp", "--user-origin", ORIGIN)
    text = BOARD.read_text()
    refs = {re.search(r'\(property "Reference" "([^"]+)"', fp)[1]
            for fp in text.split("\n\t(footprint ")[1:] if '(model "' in fp}
    names = [n for n, _ in items]
    pcb = [n for n in names if n not in refs]
    assert len(pcb) == 1 and set(names) - set(pcb) == refs, (pcb, refs ^ set(names))
    parts = {('PCB' if n == pcb[0] else n): s.translate((BOARD_DX, 0, 4.0)) for n, s in items}
    # The vendor STEP fuses the loose nut into the connector. Keep the body inside the
    # enclosure and replace the mating section by clearance envelopes.
    j6 = parts.pop('J6')
    body = j6.intersect(sh(box(-15, 30, -3.48, 12, 0, 25)))
    shaft = tube(BOARD_DX, M12_AXIS, -16.4, -3.48, 6).intersect(box(-5.25+BOARD_DX, 5.25+BOARD_DX, -17, -3., 5.7, 21.7))
    shaft = sh(shaft.cut(tube(BOARD_DX, M12_AXIS, -16.4, -6, 4.3)))
    nut = sh(cq.Workplane("XZ", origin=(BOARD_DX, -5.5, M12_AXIS)).polygon(6, 16.40).extrude(2)
             .cut(tube(BOARD_DX, M12_AXIS, -7.6, -5.4, 6.01)))
    envelopes = dict(J6_internal=body, J6_thread_envelope=shaft, M12_nut_envelope=nut)
    for k, v in envelopes.items():
        gap = round(v.distance(d['TRAY']), 3)
        print(k, 'to tray', gap, flush=True)
        assert v.isValid() and cad.clash(v, d['TRAY']) + cad.clash(v, d['LID']) < 1e-5, k
    return parts, envelopes


def check_board(d, parts, envelopes):
    fitted = dict(parts, J6=envelopes['J6_internal'], J6_thread_envelope=envelopes['J6_thread_envelope'])
    hits = [(p, q, round(c, 6)) for p, v in fitted.items() for q in ASSEMBLED if (c := cad.clash(v, d[q])) > 1e-5]
    assert not hits, hits
    print('board:', len(parts), 'board parts with the M12 envelopes, no interference with', ASSEMBLED, flush=True)
    for q in ('GPS', 'SMA_BODY', 'SMA_BOOT', 'WHIP'):
        near = min((round(v.distance(d[q]), 3), k) for k, v in parts.items()
                   if k in ('J1', 'J2', 'U1', 'C34', 'J4', 'U4', 'C6'))
        print(f'  {q}: board {parts["PCB"].distance(d[q]):.3f}, nearest component {near}', flush=True)


def mesh(shape):
    vertices, faces = shape.tessellate(*MESH)
    return np.array([v.toTuple() for v in vertices])[np.array(faces)]


def bvh(triangles):
    model = fcl.BVHModel()
    model.beginModel(len(triangles), 3 * len(triangles))
    model.addSubModel(triangles.reshape(-1, 3), np.arange(3 * len(triangles)).reshape(-1, 3))
    model.endModel()
    return fcl.CollisionObject(model)


def intersecting(a, b):
    """Separating-axis test on triangle pairs. Touching and coplanar pairs do not count."""
    e = a - np.roll(a, -1, axis=1)
    f = b - np.roll(b, -1, axis=1)
    na, nb = np.cross(e[:, 0], e[:, 1]), np.cross(f[:, 0], f[:, 1])
    flat = (np.einsum('ij,ij->i', na, na) < 1e-23) | (np.einsum('ij,ij->i', nb, nb) < 1e-23)
    axes = np.concatenate([na[:, None], nb[:, None],
                           np.cross(e[:, :, None, :], f[:, None, :, :]).reshape(-1, 9, 3)], axis=1)
    n2 = np.einsum('kij,kij->ki', axes, axes)
    pa, pb = np.einsum('kvj,kij->kiv', a, axes), np.einsum('kvj,kij->kiv', b, axes)
    eps = 1e-6 * np.sqrt(n2)
    apart = (pa.max(2) <= pb.min(2) + eps) | (pb.max(2) <= pa.min(2) + eps)
    return ~flat & ~np.any(apart & (n2 >= 1e-23), axis=1)


def pose(u):
    a, b, y, h = (np.interp(u, [k[0] for k in KEYS], [k[j] for k in KEYS]) for j in range(1, 5))
    a, b = math.radians(a), math.radians(b)
    rx = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    ry = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    rot = rx @ ry
    return rot, np.array([EDGE[0], y, h + WIDTH * math.sin(b) * math.cos(a)]) - rot @ EDGE


class Path_:
    def __init__(self, fixed, moving):
        self.fixed, self.moving = fixed, moving
        self.a, self.b = bvh(fixed), bvh(moving)

    def hits(self, count):
        """Poses along the path where a moving triangle enters a fixed one."""
        found = []
        for i in range(count):
            rot, t = pose(i / (count - 1))
            self.b.setTransform(fcl.Transform(rot, t))
            request = fcl.CollisionRequest(num_max_contacts=1_000_000, enable_contact=True)
            result = fcl.CollisionResult()
            if not fcl.collide(self.a, self.b, request, result):
                continue
            assert len(result.contacts) < request.num_max_contacts
            pairs = np.unique([(c.b1, c.b2) for c in result.contacts], axis=0)
            moved = self.moving[pairs[:, 1]] @ rot.T + t
            if intersecting(self.fixed[pairs[:, 0]], moved).any():
                found.append(i)
        return found

    def distances(self, count):
        out = []
        for i in range(count):
            rot, t = pose(i / (count - 1))
            self.b.setTransform(fcl.Transform(rot, t))
            out.append(fcl.distance(self.a, self.b, fcl.DistanceRequest(), fcl.DistanceResult()))
        return np.array(out)


def check_insertion(d, parts, envelopes, rear):
    """Board insertion along KEYS into the tray with all inserts fitted."""
    fixed = np.concatenate([mesh(s) for s in (d['TRAY'], d['PCB_INSERTS'], d['LID_INSERTS'], rear['M3_INSERTS'])])
    board = [parts['PCB'], envelopes['J6_internal'], envelopes['J6_thread_envelope']]
    board += [v for k, v in parts.items() if k != 'PCB']
    complete = Path_(fixed, np.concatenate([mesh(s) for s in board]))
    thread = Path_(fixed, mesh(envelopes['J6_thread_envelope']))
    outline = sh(box(-18.2+BOARD_DX, 28.7+BOARD_DX, -.2, 38.7, 4., 5.60, 2.20))
    plain = Path_(fixed, np.concatenate([mesh(d['BOARD']), mesh(outline)]))
    for label, path, count in (('complete board', complete, 1001), ('M12 thread', thread, 4001),
                               ('bare and 0.2 mm enlarged board', plain, 1001)):
        hits = path.hits(count)
        assert not hits, (label, len(hits), [round(i / (count - 1), 4) for i in hits[:5]])
        print(f'insertion: {label}, {count} poses, no interference', flush=True)
    gaps, u = complete.distances(501), np.linspace(0, 1, 501)
    print('insertion: least clearance', ', '.join(
        f'{n} {gaps[(u >= a) & (u < b)].min():.3f}' for n, a, b in STAGES), flush=True)


def check_lid_closing(d):
    """Lower the lid straight onto the tray from 13 mm in 0.1 mm steps."""
    hits = []
    for i in range(131):
        lid = d['LID'].translate(cq.Vector(0, 0, i / 10))
        for k in ('TRAY', 'GPS', 'BOARD', 'PCB_SCREWS', 'SMA_BODY', 'SMA_BOOT', 'LID_INSERTS'):
            if cad.clash(lid, d[k]) > 1e-5:
                hits.append((i / 10, k))
    assert not hits, hits[:5]
    print('lid closing: 131 positions from 13 mm to seated, no interference', flush=True)


def on_cone(triangle, base, radius, tol=1e-3):
    """All corners on an upright 45 degree cone of the given radius at its base centre."""
    x, y, z = base
    return all(abs(math.hypot(p[0] - x, p[1] - y) - (radius + p[2] - z)) < tol for p in triangle)


def check_print(d):
    """Overhangs steeper than 45 degrees only where a short bridge closes a hole, and on the
    tessellated 45 degree cones under the rim bolt bosses."""
    head = LID_JOINT + LID_SEAT
    bolts = list(itertools.product(LID_SIDES, LID_ROWS)) + [(x, y) for x, y, _ in RIM_BOLTS]
    shapes = {name: (d[key], flip) for name, (key, flip) in PRINT.items()}
    shapes.update({f'mount-{k}': (v(plate()), True) for k, v in MOUNTS.items()})

    def allowed(name, p):
        if name == 'tray':
            # Blind rear seat ceilings, and the roofs of the M12 and SMA holes.
            seats = [p.point(x, y, FACE + SEAT_DEPTH) for x, y in itertools.product(X, Y)]
            holes = [(p.point(BOARD_DX, 0, M12_AXIS), 6.1), (p.point(SMA_X, 0, 16.1), 3.25)]
            # housing.boss(): radius 0.3 at LID_JOINT - RIM_DROP - (RIM_BOSS - 0.3).
            cones = [p.point(x, y, LID_JOINT - RIM_DROP - RIM_BOSS + .3) for x, y, _ in RIM_BOLTS]
            return lambda t: (any(cad.flat_disc(t, c, SEAT_BORE/2) for c in seats)
                              or any(cad.on_cylinder_y(t, c, r) for c, r in holes)
                              or any(on_cone(t, c, .3) for c in cones))
        if name == 'lid':
            # Counterbore ceilings, top face down.
            return lambda t: any(cad.flat_disc(t, p.point(x, y, head), 2.2) for x, y in bolts)
        if name == 'mount-fork':
            # Roof of the M5 pivot hole.
            return lambda t: cad.on_cylinder_x(t, p.point(0, CY, PIVOT), 2.65)
        return lambda t: False

    with tempfile.TemporaryDirectory() as work:
        for name, (shape, flip) in shapes.items():
            p = cad.Pose(shape, flip)
            triangles = cad.write_stl(p.shape, Path(work) / f'{name}.stl', **STL)
            steep = cad.overhangs(triangles)
            ok = allowed(name, p)
            bad = [t for t in steep if not ok(t)]
            assert not bad, (name, len(bad), np.round(bad[0], 3).tolist())
            print(f'print: wireless-{name}, {cad.area(steep):.1f} mm2 over 45 deg, all at allowed spots',
                  flush=True)


def main():
    if not __debug__:
        raise RuntimeError("Validation needs Python assertions")
    digest = cad.sha256(BOARD)
    d = build()
    rear = hardware()
    check_posts(d['TRAY'])
    check_lid_bores(d['TRAY'], d['LID_INSERTS'])
    check_seats(d['TRAY'])
    check_models(dict(d, **rear))
    check_mounts(dict(d, **rear))
    parts, envelopes = board_parts(d)
    check_board(d, parts, envelopes)
    check_insertion(d, parts, envelopes, rear)
    check_lid_closing(d)
    check_print(d)
    assert digest == cad.sha256(BOARD), "Board changed during the check"
    print('PASS')


if __name__ == '__main__':
    main()
