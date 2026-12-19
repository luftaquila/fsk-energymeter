# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["cadquery==2.8.0"]
# ///
"""Assembly STEP of the wireless enclosure per mount: board with the J6 nut on the front wall, tray,
lid, seal, mount plate and fasteners. Needs kicad-cli.
"""
import argparse
from pathlib import Path

import cadquery as cq
from housing import (BOARD, BOARD_DX, BOARD_Z, FRONT, J6_NUT, J6_NUT_BORE, M12_AXIS, ORIGIN, OUT,
                     board_location, build, cad)
from mounts import MOUNTS, hardware, plate, vehicle

# sRGB colours of the 3D page.
NICKEL, GRAPHITE, ALPINE, STEEL, BRASS = "bfc4c7", "405767", "dde7e9", "9fa6b0", "dea644"
SILICONE, ADAPTER = "eb5424", "109385"
HOUSING = {"TRAY": GRAPHITE, "LID": ALPINE, "LID_SCREWS": STEEL, "LID_INSERTS": BRASS,
           "PCB_INSERTS": BRASS, "PCB_SCREWS": STEEL, "SEAL": SILICONE, "M3_INSERTS": BRASS,
           "M3_SLEEVES": STEEL, "M3_WASHERS": STEEL, "M3_SCREWS": STEEL}


def fitted_board():
    """The seated board, and the J6 nut as its own solid moved out to the front wall."""
    pcb = cad.KicadStep(BOARD, board_location(), "--no-dnp", "--user-origin", ORIGIN)
    j6 = pcb.shape("J6")
    start, axis = cq.Vector(0, J6_NUT[0] - .001, M12_AXIS - BOARD_Z), cq.Vector(0, 1, 0)
    length = J6_NUT[1] - J6_NUT[0] + .002
    ring = cq.Solid.makeCylinder(20, length, start, axis)
    ring = ring.cut(cq.Solid.makeCylinder(J6_NUT_BORE, length, start, axis))
    nut = j6.intersect(ring)
    pcb.replace("J6", j6.cut(ring))
    y = [v.Y for v in nut.Vertices()]
    assert len(nut.Solids()) == 1, len(nut.Solids())
    assert abs(max(y) - min(y) - (J6_NUT[1] - J6_NUT[0])) < .01, max(y) - min(y)
    return pcb, nut.translate(cq.Vector(BOARD_DX, FRONT - max(y), BOARD_Z))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    pcb, nut = fitted_board()
    d = build() | hardware()
    housing = {"M12_NUT": (nut, NICKEL)} | {k: (d[k], c) for k, c in HOUSING.items()}
    for name, variant in MOUNTS.items():
        mount = {"ADAPTER": (variant(plate()), ADAPTER)}
        if name == "arch":
            mount["CLAMP_INSERTS"] = (vehicle(name)["CLAMP_INSERTS"], BRASS)
        path = args.out / f"wireless-assembly-{name}.stp"
        cad.write_step(housing | mount, path, pcb)
        print(path, flush=True)


if __name__ == "__main__":
    main()
