# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["cadquery==2.8.0"]
# ///
"""Print STL of the jig that holds the PCB to the panel, RADLOKs and shunt while J6 is soldered.
It has the tray's seats at the tray's heights, an open floor under J6 and the M10 nuts, and legs
taller than the RADLOKs to stand on upside down. Units mm, in the housing frame.
"""

import argparse
from pathlib import Path

from housing import (BOTTOM, DECK, FIXED, FRONT, LAP_SPANS, LEFT, LEFT_D, OUT, PAD_FRONT, PAD_X0,
                     PAD_X1, PCB, PCB_PILOT_D, PCB_POST_D, REAR, SIDE_WALL, STL, block, cad, join,
                     lap_steps, pattern, pin, subtract)

# On the bed like the tray, so both slice the seats at the same layers.
PLATE = BOTTOM + 5.0
# 2 mm above the RADLOK tips.
LEG, LEG_TOP, CORNER = 10.0, BOTTOM + 76.0, 2.0
# The panel's M3 x 12 cut their own thread here, so the jig takes no inserts.
M3_PILOT_D = 2.5
# Tighter than the 0.20 mm laps of the tray, so a soldered set drops into the tray unforced.
FIT = 0.15
FENCE, FENCE_TOP = 4.0, DECK + 5.0
X0, X1 = LEFT - FIT - LEG, 188.0
Y0, Y1 = FRONT - 8.0, REAR + FIT + FENCE
# Open floor: soldering iron at J6 and a socket on both nuts, then the middle of the board.
WINDOWS = [(106.0, 142.0, 79.5, 165.5), (152.0, 174.0, 108.0, 150.0)]
LEGS = [
    (X0, 79.0), (X0, 155.0),  # Also the left fences.
    (X1 - LEG, Y0), (X1 - LEG, REAR - LEG),
]
FENCES = [
    (108.0, 118.0, FRONT - FIT - FENCE, FRONT - FIT),
    (108.0, 118.0, REAR + FIT, REAR + FIT + FENCE),
    (PAD_X1 + FIT, PAD_X1 + FIT + FENCE, 164.0, REAR),  # Behind the U4 overhang.
]


def jig():
    body = subtract(block(X0, X1, Y0, Y1, BOTTOM, PLATE, CORNER),
                    *(block(*w, BOTTOM - 1, PLATE + 1, 3) for w in WINDOWS))
    body = join(
        body,
        *(pin(*xy, PLATE, 0, d) for xy, d in zip(PCB, PCB_POST_D, strict=True)),
        *pattern(FIXED[:3], PLATE, DECK, LEFT_D),
        block(PAD_X0, PAD_X1, PAD_FRONT, REAR, PLATE, DECK),
        block(131.0, 141.0, FRONT, FRONT + SIDE_WALL, PLATE, DECK),
        *(block(x, x + LEG, y, y + LEG, PLATE, LEG_TOP, CORNER) for x, y in LEGS),
        *(block(*f, PLATE, FENCE_TOP) for f in FENCES),
    )
    return subtract(
        body,
        *pattern(PCB, -7.8, 1, PCB_PILOT_D),
        *pattern(FIXED[:3], DECK - 7.2, DECK + 1, M3_PILOT_D),
        *(step for step, span in zip(lap_steps(), LAP_SPANS, strict=True) if span[-1] == "panel"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / "main-jig.stl"
    cad.write_stl(cad.Pose(jig(), False).shape, path, **STL)
    print(path, flush=True)


if __name__ == "__main__":
    main()
