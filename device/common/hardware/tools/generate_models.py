# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["cadquery==2.8.0"]
# ///
"""Build the project's simplified STEP models for KiCad.

Dimensions are in millimetres. +Y is opposite to footprint screen Y, and
Z=0 is the top copper seating plane. The models approximate the installed
envelope and contact locations. Moving parts and internal details are
simplified. Manufacturer STEP files are independent of this script.
"""

import argparse
from pathlib import Path

import cadquery as cq

BLACK = cq.Color(0.055, 0.055, 0.06)
GREY = cq.Color(0.24, 0.25, 0.27)
CERAMIC = cq.Color(0.34, 0.32, 0.29)
METAL = cq.Color(0.72, 0.74, 0.77)
GOLD = cq.Color(0.78, 0.61, 0.24)


def box(x, y, z, w, d, h):
    return cq.Workplane("XY").box(w, d, h).translate((x, y, z + h / 2))


def cylinder(x, y, z, r, h):
    return cq.Workplane("XY").circle(r).extrude(h).translate((x, y, z))


def add(assembly, shape, name, color):
    assembly.add(shape, name=name, color=color)


def battery():
    """MYOUNG MY-CP-0234 with a separately installed CR927."""
    # https://datasheet.lcsc.com/datasheet/pdf/dc8f4529cd5ed387073bf8b0be75d16e.pdf?productCode=C964850
    a = cq.Assembly(name="MYOUNG_MY92701_with_CR927")
    # In the local model frame, the cell slides in from +Y.
    crown = cylinder(0, -0.05, 2.75, 4.60, 0.25)
    crown = crown.union(box(0, 0, 2.75, 10.0, 2.20, 0.25))
    for x in (-1.16, 1.16):
        crown = crown.cut(box(x, -0.1, 2.70, 0.28, 4.8, 0.45))
    crown = crown.cut(box(0, 2.28, 2.70, 2.60, 0.28, 0.45))
    add(a, crown, "positive_clip_and_spring", METAL)
    for side in (-1, 1):
        x = side * 4.875
        add(a, box(x, 0, 0, 0.25, 2.20, 2.75), f"retaining_side_{side}", METAL)
        add(a, box(x, 0, -3.50, 0.25, 1.20, 3.50), f"positive_lead_{side}", METAL)
    add(a, box(0, -4.60, 1.0, 2.20, 0.25, 2.0), "rear_stop", METAL)
    add(a, cylinder(0, 0, 0, 4.0, 0.12), "negative_contact_face", GREY)
    add(a, cylinder(0, 0, 0.12, 4.75, 2.58), "CR927_cell", cq.Color(0.50, 0.52, 0.55))
    return a


def rtc():
    """Micro Crystal RV-8263-C8 application manual, section 8.1."""
    # https://www.microcrystal.com/fileadmin/Media/Products/RTC/App.Manual/RV-8263-C8_App-Manual.pdf
    a = cq.Assembly(name="RV_8263_C8")
    add(a, box(0, 0, 0.05, 2.0, 1.2, 0.52), "ceramic", CERAMIC)
    add(a, box(0, 0, 0.57, 2.0, 1.2, 0.13), "metal_lid", METAL)
    for n, (x, y) in enumerate([(x, y) for y in [-0.36, 0.36] for x in [-0.81, -0.27, 0.27, 0.81]], 1):
        add(a, box(x, y, 0, 0.27, 0.42, 0.08), f"terminal_{n}", GOLD)
    add(a, cylinder(-0.73, -0.38, 0.70, 0.09, 0.002), "pin_1_mark", BLACK)
    return a


def inductor():
    """Cjiang FXL0630-100-M, 10 µH."""
    # https://jlcpcb.com/partdetail/178606-FXL0630_100M/C167223
    a = cq.Assembly(name="FXL0630")
    body = box(0, 0, 0.15, 7.0, 6.6, 2.85).edges("|Z").fillet(0.5)
    body = body.edges(">Z").chamfer(0.18)
    add(a, body, "molded_body", GREY)
    for n, x in enumerate([-2.85, 2.85], 1):
        add(a, box(x, 0, 0, 1.3, 3.2, 0.2), f"terminal_{n}", METAL)
    add(a, cq.Workplane("XY").text("100", 1.4, 0.008).translate((0, 0, 3.0)), "value_code", BLACK)
    return a


def microsd():
    """SHOU HAN SH-TF-01A socket, drawing rev. A."""
    # https://jlcpcb.com/partdetail/SHOUHAN-SH_TF01A/C22383473
    a = cq.Assembly(name="SHOU_HAN_SH_TF_01A")
    add(a, box(0, 0, 0.05, 14.35, 14.5, 0.45), "insulator_floor", BLACK)
    add(a, box(0, 6.7, 0.45, 14.35, 1.1, 1.35), "contact_carrier", BLACK)
    roof = box(0, 0, 1.82, 14.75, 14.5, 0.18)
    # Openings over the nine contact springs; simplified push-push mechanism.
    for x in [2.25 - 1.1 * i for i in range(9)]:
        roof = roof.cut(box(x, 3.9, 1.7, 0.58, 4.4, 0.5))
    roof = roof.cut(box(5.7, -3.2, 1.7, 0.7, 4.0, 0.5))
    add(a, roof, "stainless_cover", METAL)
    for side, x in [("left", -7.275), ("right", 7.275)]:
        add(a, box(x, 0, 0.15, 0.2, 14.5, 1.67), f"{side}_wall", METAL)
    for n, (x, y, w, d) in enumerate(
        [(-7.75, 6.75, 1.0, 1.0), (-7.75, -2.85, 1.0, 1.6), (6.85, 6.75, 1.4, 1.0), (7.75, -2.85, 1.0, 1.6)],
        1,
    ):
        add(a, box(x, y, 0, w, d, 0.18), f"shield_land_{n}", METAL)
    for n, x in enumerate([2.25 - 1.1 * i for i in range(9)], 1):
        add(a, box(x, 7.55, 0, 0.35, 1.6, 0.2), f"tail_{n}", GOLD)
        add(a, box(x, 3.7, 0.5, 0.35, 5.9, 0.15), f"contact_{n}", GOLD)
    for n, x in enumerate([-4.95, 3.05], 1):
        add(a, cylinder(x, -3.25, -0.8, 0.4, 0.85), f"locator_{n}", BLACK)
    return a


def usb_c():
    """DEALON USB-TYPE-C-018 receptacle, drawing rev. A."""
    # https://jlcpcb.com/partdetail/DEALON-USB_TYPE_C018/C2927038
    a = cq.Assembly(name="DEALON_USB_TYPE_C_018")
    # 8.94 x 7.35 x 3.16 shell. The opening faces local -Y.
    outer = box(0, -2.605, 0, 8.94, 7.35, 3.16).edges("|Y").fillet(1.50)
    inner = box(0, -2.605, 0.30, 8.34, 7.55, 2.56).edges("|Y").fillet(1.20)
    add(a, outer.cut(inner), "stainless_shell", METAL)
    add(a, box(0, 0.5, 0.3, 7.0, 1.0, 2.56), "rear_insulator", BLACK)
    add(a, box(0, -2.6, 1.35, 6.69, 5.9, 0.46).edges("|Z").fillet(0.18), "tongue", BLACK)
    for side, z in [("top", 1.81), ("bottom", 1.325)]:
        for n, x in enumerate([-3.0, -2.5, -1.25, -0.25, 0.25, 1.25, 2.5, 3.0], 1):
            add(a, box(x, -3.2, z, 0.22, 3.5, 0.025), f"{side}_contact_{n}", GOLD)
    for n, x in enumerate([-3.2, -2.4, -1.75, -1.25, -0.75, -0.25, 0.25, 0.75, 1.25, 1.75, 2.4, 3.2], 1):
        add(a, box(x, 1.27, 0, 0.25 if abs(x) < 2 else 0.5, 0.9, 0.2), f"solder_tail_{n}", GOLD)
    for n, (x, y) in enumerate([(x, y) for x in [-4.325, 4.325] for y in [0.5, -3.7]], 1):
        add(a, box(x, y, -1.0, 0.3, 1.1, 2.0), f"shield_stake_{n}", METAL)
    for n, x in enumerate([-2.89, 2.89], 1):
        add(a, cylinder(x, 0, -0.65, 0.25, 0.95), f"locator_{n}", BLACK)
    return a


def dsk36():
    """Hongjiacheng DSK36, SOD-123FL, maximum envelope. Pin 1 is the cathode."""
    # DSK32-DSK320 Rev 2.0 p3, dimensions in the millimetre column.
    # https://datasheet.lcsc.com/datasheet/pdf/cfdd0fc30ba195ef28db07347e61c981.pdf
    a = cq.Assembly(name="DSK36")
    add(a, box(0, 0, 0.20, 2.85, 1.90, 0.99).edges("|Z").fillet(0.09), "moulding", BLACK)
    add(a, box(-0.97, 0, 1.19, 0.34, 1.88, 0.01), "cathode_band", METAL)
    for x, name in [(-1.575, "cathode"), (1.575, "anode")]:
        add(a, box(x, 0, 0, 0.75, 1.10, 0.20), name, METAL)
    return a


MODELS = {
    "DSK36": dsk36,
    "MY-927-01_with_CR927": battery,
    "RV-8263-C8": rtc,
    "FXL0630": inductor,
    "MicroSD_SHOU_HAN_SH-TF-01A": microsd,
    "USB_C_DEALON_USB-TYPE-C-018": usb_c,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="directory for the generated STEP files")
    parser.add_argument("--model", choices=MODELS, help="build only this model (default: all)")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for name in [args.model] if args.model else MODELS:
        assembly = MODELS[name]()
        solids = assembly.toCompound().Solids()
        if not solids or not all(solid.isValid() for solid in solids):
            parser.error(f"{name} produced invalid geometry")
        target = args.output / f"{name}.step"
        assembly.export(str(target))
        print(f"{target} ({len(solids)} solids)")


if __name__ == "__main__":
    main()
