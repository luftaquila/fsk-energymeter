# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["cadquery==2.8.0"]
# ///
"""Assembly STEP of the controller housing: board, tray, lid, fasteners and light guides. Needs
kicad-cli.
"""
import argparse
from pathlib import Path

from housing import BOARD, ORIGIN, OUT, board_location, cad, hardware, make

# sRGB colours of the 3D page.
GRAPHITE, ALPINE, STEEL, GREEN, RED = "405767", "dde7e9", "9fa6b0", "38dc84", "ff382b"
HARDWARE = {"PCB_SCREWS": STEEL, "LID_SCREWS": STEEL, "HOLDER_SCREW": STEEL, "ROD_D3": GREEN, "ROD_D4": RED}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    pcb = cad.KicadStep(BOARD, board_location(), "--no-dnp", "--user-origin", ORIGIN)
    shapes, fitted = make(), hardware()
    parts = {"TRAY": (shapes["tray"], GRAPHITE), "LID": (shapes["lid"], ALPINE)}
    parts |= {k: (fitted[k], colour) for k, colour in HARDWARE.items()}
    path = args.out / "controller-assembly.stp"
    cad.write_step(parts, path, pcb)
    print(path, flush=True)


if __name__ == "__main__":
    main()
