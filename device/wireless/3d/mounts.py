# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["cadquery==2.8.0"]
# ///
"""Print STLs of the interchangeable R7-F mounts: arch and fork. Dimensions in mm.
Each mount is a plate under the tray rear with its own clamp, and prints plate face down.
The M3 seats and clamp holes are 4.4 mm bores for M3 x 5 x 5 inserts, the main housing's insert.
vehicle() gives the vehicle-side reference parts of each mount, which are not printed.
validate.py checks the mounts with the enclosure and assembly.py places them in the STEP files.
"""
import argparse
import math
from itertools import product
from pathlib import Path

import cadquery as cq
from housing import HOOP_X, X, Y, FACE, M3_INSERT, SEAT_BORE, OUT, STL, box, cad, pack, pin, screw, sh, tube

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


def hardware():
    """M3 x 5 x 5 inserts in the rear seats and the M3 bolts through a mount plate. Not printed."""
    inserts, screws, washers, sleeves = [], [], [], []
    for x, y in product(X, Y):
        inserts.append(ring(x, y, FACE, FACE+M3_INSERT, SEAT_BORE, 3.02))
        sleeves.append(ring(x, y, REAR+.05, FACE, 5, 3.3))
        washers.append(ring(x, y, REAR-.5, REAR, 7, 3.2))
        screws.append(screw(x, y, REAR-.5, 12, 3, 5.5, 3, 2.5, True))
    return dict(M3_INSERTS=pack(inserts), M3_SCREWS=pack(screws), M3_WASHERS=pack(washers),
                M3_SLEEVES=pack(sleeves))


def plate():
    """Rear plate with the four M3 clearance holes."""
    part = box(-27, 36, -5.5, 57.5, REAR, FACE, 3.4)
    for x,y in product(X,Y):
        part = part.cut(pin(x, y, REAR-.1, FACE+.1, 2.55))
    return part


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


MOUNTS = {'arch': arch, 'fork': camera}


def clamps(axis):
    """Caps, 0.8 mm installed liners and M3 x 12 clamp hardware on an illustrative Ø25.4 x 1.8 mm
    roll hoop tube at height axis."""
    ax, z = HOOP_X, axis
    pipe = tube(ax, z, -12, 85, 12.7).cut(tube(ax, z, -13, 86, 10.9))
    bolts, washers, bushes, inner, outer, caps = [], [], [], [], [], []
    for y in (10., 41.):
        bore = tube(ax, z, y-7, y+7, 13.5)
        cap = tube(ax, z, y-6, y+6, 16.95).intersect(box(ax-20, ax+20, y-7, y+7, z-18.5, z-.8))
        cap = cap.union(box(ax-22.5, ax+22.5, y-6, y+6, z-5, z-.8, 2.55)).cut(bore)
        liner = tube(ax, z, y-5.5, y+5.5, 13.5).cut(tube(ax, z, y-6, y+6, 12.7))
        inner.append(liner.intersect(box(ax-15, ax+15, y-6, y+6, z+.8, z+14.5)))
        outer.append(liner.intersect(box(ax-15, ax+15, y-6, y+6, z-17.5, z-.8)))
        for x in (ax-18.25, ax+18.25):
            cap = cap.cut(pin(x, y, z-19.5, z-.5, 1.725)).cut(pin(x, y, z-19.5, z-5, 3.8))
            bushes.append(ring(x, y, z+.8, z+.8+M3_INSERT, SEAT_BORE, 3.02))
            washers.append(ring(x, y, z-5.5, z-5, 7, 3.22))
            bolts.append(screw(x, y, z-5.5, 12, 3, 5.5, 3, 2.5, True))
        caps.append(cap.val())
    return dict(CLAMP_LOWER=caps[0], CLAMP_UPPER=caps[1], HOOP=pipe.val(),
                EPDM=pack(inner), CAP_EPDM=pack(outer), CLAMP_SCREWS=pack(bolts),
                WASHERS=pack(washers), CLAMP_INSERTS=pack(bushes))


def vehicle(name):
    """Vehicle-side reference parts of mount name: the clamps, and for the fork also the receiver
    with its M5 pivot bolt, nut and washers. Not printed."""
    if name == 'arch':
        return clamps(SEAT_A)
    assert name == 'fork'

    def pivot(part):
        return sh(part.rotate((0, 0, 0), (0, 1, 0), 90).translate((HOOP_X, CY, PIVOT)))

    axis = STOP_FACE - 21.5
    mate = fingers(box(HOOP_X-13, HOOP_X+13, 1, 51, STOP_FACE-6, STOP_FACE, 3), 3, STOP_FACE)
    mate = saddle(mate, axis)
    bolt = pivot(screw(0, 0, 8.7, 25, 5, 8.5, 5, 4))
    left, right = [pivot(ring(0, 0, z, z+1, 10, 5.3)) for z in (-8.7, 7.7)]
    nut = (cq.Workplane("XY", origin=(0, 0, -13.7)).polygon(6, 8/math.cos(math.pi/6))
           .extrude(5).cut(pin(0, 0, -14, -8, 2.51)))
    return dict(RECEIVER=mate.val(), M5_PIVOT=bolt,
                M5_NUT=pivot(nut), M5_LEFT=left, M5_RIGHT=right, **clamps(axis))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for name, variant in MOUNTS.items():
        path = args.out / f"wireless-mount-{name}.stl"
        cad.write_stl(cad.Pose(variant(plate()), True).shape, path, **STL)
        print(path, flush=True)


if __name__ == '__main__':
    main()
