# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["cadquery==2.8.0"]
# ///
"""Print STLs of the interchangeable R7-F mounts: arch and fork. Dimensions in mm.
Each mount is a plate under the tray rear with its own clamp, and prints plate face down.
The M3 seats and clamp holes are 4.4 mm bores for M3 x 5 x 5 inserts, the main housing's insert.
validate.py checks the mounts with the enclosure.
"""
import argparse
from itertools import product
from pathlib import Path

import cadquery as cq
from housing import HOOP_X, X, Y, FACE, M3_INSERT, SEAT_BORE, OUT, STL, box, cad, pack, pin, screw, tube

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
