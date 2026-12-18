"""R7-F. Run in an empty directory with CadQuery 2.8. Dimensions in mm.
Only the enclosure and interchangeable adapters are fabrication outputs.
The M3 seats and clamp holes are 4.4 mm bores for M3 x 5 x 5 inserts, the meter's insert.
"""
from itertools import combinations, product
from pathlib import Path
import cadquery as cq
import numpy as np
from housing import (HOOP_X, GROOVE, X, Y, FACE, SEAT_DEPTH, FLOOR, BOSS_RADIUS, M3_INSERT, SEAT_BORE,
                     build, check_posts, check_lid_bores, box, pin, tube, sh, pack, screw, clash, bb)

CY = 26.
REAR = FACE - 6.
# Both fork bases sit the same distance from the M5 axis.
FORK_HEIGHT = 9.
PIVOT = REAR - FORK_HEIGHT
STOP_FACE = PIVOT - FORK_HEIGHT
STOP_GAP = .15
SEAT_A = -23.5


def ring(x, y, a, b, outer, inner):
    return pin(x, y, a, b, outer / 2).cut(pin(x, y, a-.1, b+.1, inner / 2))


def check_tray(tray):
    """Require the full bottom and a blind seat inside a solid corner."""
    check_posts(tray)
    assert abs(bb(tray)[4] - FACE) < .005
    bed = box(-27, 36, -5.5, 57.5, FACE, 0, 3.4)
    for x,y in product(X,Y):
        bore = pin(x,y,FACE-.1,FACE+SEAT_DEPTH,SEAT_BORE/2)
        bed = bed.cut(bore)
        pad = pin(x,y,FACE,FACE+SEAT_DEPTH+FLOOR,BOSS_RADIUS)
        assert sh(pad.cut(bore)).cut(tray).Volume() < .00001, (x,y)
        assert not clash(tray,bore)
    assert sh(bed).cut(tray).Volume() < .00001


def interface(gap=GROOVE):
    base = build(gap)
    plate = box(-27, 36, -5.5, 57.5, REAR, FACE, 3.4)
    inserts, screws, washers, sleeves = [], [], [], []
    for x,y in product(X,Y):
        inserts.append(ring(x, y, FACE, FACE+M3_INSERT, SEAT_BORE, 3.02))
        plate = plate.cut(pin(x, y, REAR-.1, FACE+.1, 2.55))
        sleeves.append(ring(x, y, REAR+.05, FACE, 5, 3.3))
        washers.append(ring(x, y, REAR-.5, REAR, 7, 3.2))
        screws.append(screw(x, y, REAR-.5, 12, 3, 5.5, 3, 2.5, True))
    base.update(M3_INSERTS=pack(inserts), M3_SCREWS=pack(screws),
                M3_WASHERS=pack(washers), M3_SLEEVES=pack(sleeves))
    check_tray(base['TRAY'])
    check_lid_bores(base['TRAY'], base['LID_INSERTS'])
    return base, plate


def saddle(part, axis):
    """Pair of arches facing the tube. Their roots overlap the plate by 0.9 mm."""
    for y in (10., 41.):
        arch = box(HOOP_X-22.5, HOOP_X+22.5, y-6, y+6, axis+.8, axis+16.4, 2.55)
        arch = arch.cut(tube(HOOP_X, axis, y-7, y+7, 13.5))
        for x in (HOOP_X-18.25, HOOP_X+18.25):
            arch = arch.cut(pin(x, y, axis+.5, axis+8, SEAT_BORE/2))
        part = part.union(arch)
    return part


def arch(plate):
    plate = plate.cut(box(-12, 21, 17.5, 34.5, REAR-1, FACE+1, 4))
    return saddle(plate, SEAT_A).val()


def fingers(part, count, root):
    for i in range(count):
        x = HOOP_X + (i - (count-1)/2) * 6.2
        blade = box(x-1.5, x+1.5, CY-7.5, CY+7.5, min(root, PIVOT), max(root, PIVOT))
        tip = cq.Workplane("YZ", origin=(x-1.5, CY, PIVOT)).circle(7.5).extrude(3)
        hole = cq.Workplane("YZ", origin=(x-2, CY, PIVOT)).circle(2.65).extrude(4)
        part = part.union(blade.union(tip).cut(hole))
    # Round the roots along the outer sides of the fork, clear of the mating tips.
    edges = [e for e in part.val().Edges() if abs(e.Center().z-root)<1e-5
             and abs(e.Length()-15)<1e-5 and abs(e.Center().y-CY)<1e-5]
    assert len(edges) == 2*count
    return part.newObject(edges).fillet(1.1)


def camera(plate):
    # The contact stops allow the joint to carry pitch moment even if friction drops.
    for y in (6., 46.):
        stop = box(HOOP_X-8, HOOP_X+8, y-4, y+4, STOP_FACE+STOP_GAP, REAR+.1, 2)
        plate = plate.union(stop)
    plate = plate.cut(box(11, 21, 8, 44, REAR-1, FACE+1, 3))
    return fingers(plate, 2, REAR).val()


OPTIONS = {'A': arch, 'B': camera}


def closed_mesh(path):
    """Every edge of the binary STL must belong to exactly two triangles."""
    dtype = np.dtype([('n', '<f4', (3,)), ('tri', '<f4', (3,3)), ('a', 'u2')])
    points = np.fromfile(path, dtype, offset=84)['tri'].reshape(-1,3).astype(float).round(5)
    index = np.unique(points, axis=0, return_inverse=True)[1].reshape(-1,3)
    edges = np.sort(np.vstack((index[:,[0,1]], index[:,[1,2]], index[:,[2,0]])), axis=1)
    assert np.all(np.unique(edges, axis=0, return_counts=True)[1] == 2), path


def export_part(folder, name, shape):
    assert len(shape.Solids()) == 1 and shape.isValid(), name
    cq.exporters.export(shape, str(folder / (name+'.step')))
    path = folder / (name+'.stl')
    shape.exportStl(str(path), tolerance=.015, angularTolerance=.10, relative=False)
    closed_mesh(path)
    loaded = cq.importers.importStep(str(folder / (name+'.step'))).val()
    assert loaded.isValid() and len(loaded.Solids()) == 1
    assert abs(shape.Volume(1e-7) - loaded.Volume(1e-7)) < .001
    print(str(folder/name), bb(shape), 'volume cm3', round(shape.Volume()/1000,3), flush=True)


def main():
    base, plate = interface()
    common = Path('common')
    common.mkdir(exist_ok=True)
    for name in ('TRAY','LID'):
        export_part(common, name, base[name])
    for (a,p),(b,q) in combinations(base.items(),2):
        assert clash(p,q)<.0001, (a,b)
    for code, variant in OPTIONS.items():
        folder = Path(code)
        folder.mkdir(exist_ok=True)
        adapter = variant(plate)
        for name, shape in base.items():
            assert clash(adapter, shape) < .0001, (code, name)
        for x,y in product(X,Y):
            assert not clash(pin(x,y,-100,REAR-.5,3), adapter), (code,x,y)
        export_part(folder, 'ADAPTER', adapter)
    print('PASS paired enclosure, seats, posts, tool access, STEP import, closed STL meshes')


if __name__ == '__main__':
    main()
