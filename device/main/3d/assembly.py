# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["cadquery==2.8.0"]
# ///
"""Assembly STEP of the main housing: board, tray, panel, cover and fasteners. Needs kicad-cli."""

import argparse
from pathlib import Path

from housing import BOARD, OUT, board_location, cad, hardware, make

# sRGB colours of the 3D page.
COLOURS = {"tray": "343f4b", "panel": "27333f", "cover": "e1e4e4", "M10_nut": "cdd3d6",
           "M10_NL10_pair": "bd904b"}
INSERT, BOLT = "bd904b", "53585f"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    parts = {n: (s, COLOURS.get(n, INSERT if n.endswith("insert") else BOLT))
             for n, s in (make() | hardware()).items() if not n.startswith("PMMA_")}
    path = args.out / "main-assembly.stp"
    cad.write_step(parts, path, cad.KicadStep(BOARD, board_location()))
    print(path, flush=True)


if __name__ == "__main__":
    main()
