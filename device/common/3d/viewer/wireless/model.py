"""The model of the wireless page: the board (board.py), housing.py's enclosure and fasteners, both
mounts from mounts.py, and the antennas of antennas.glb, which no script makes. Usage: python3 model.py <model.glb>
"""
import sys
from pathlib import Path

from board import add_board
from glb import Glb, Writer, finish, srgb
from housing import build
from mounts import MOUNTS, hardware, plate, vehicle

# Page coordinates are the housing's, shifted; the page shows y up, as the module is mounted.
AXES, OFFSET = [[1, 0, 0], [0, 1, 0], [0, 0, 1]], [-3.5, -37.5, 0]
# Page keys of the two mounts.
OPTIONS = {'A': 'arch', 'B': 'fork'}
# Materials of the parts made here; antennas.glb brings its own, and takes Brass, Steel and Insulation from here.
MATERIALS = {
    'Graphite': finish(srgb('405767'), 0, .46),
    'Alpine': finish(srgb('dde7e9'), 0, .45),
    'Silicone': finish(srgb('eb5424'), 0, .51),
    'Brass': finish(srgb('dea644'), .78, .31),
    'Steel': finish(srgb('9fa6b0'), .72, .33),
    'Adapter': finish([.005, .29, .235], .08, .62),
    'Vehicle': finish([.88, .32, .068], .08, .62),
    'Hoop': finish(srgb('687a89'), .53, .32),
    'Insulation': finish(srgb('f3a235'), 0, .39),
}
MOUNT_MATERIALS = {'ADAPTER': 'Adapter', 'RECEIVER': 'Vehicle', 'CLAMP_LOWER': 'Vehicle', 'CLAMP_UPPER': 'Vehicle',
                   'CLAMP_INSERTS': 'Brass', 'CLAMP_SCREWS': 'Steel', 'WASHERS': 'Steel', 'HOOP': 'Hoop',
                   'EPDM': 'Insulation', 'CAP_EPDM': 'Insulation', 'M5_PIVOT': 'Steel', 'M5_NUT': 'Steel',
                   'M5_LEFT': 'Steel', 'M5_RIGHT': 'Steel'}


def main(dest):
    out = Writer(AXES, OFFSET)
    for name, spec in MATERIALS.items():
        out.material(name, spec)
    out.include(Glb(Path(__file__).with_name('antennas.glb').read_bytes()))
    add_board(out)
    base = build()
    base.update(hardware())
    for name, material in [('TRAY', 'Graphite'), ('LID', 'Alpine'), ('LID_SCREWS', 'Steel'), ('LID_INSERTS', 'Brass'),
                           ('PCB_INSERTS', 'Brass'), ('PCB_SCREWS', 'Steel'), ('SEAL', 'Silicone')]:
        out.shape(name, base[name], material)
    for key in ('M3_INSERTS', 'M3_SLEEVES', 'M3_WASHERS', 'M3_SCREWS'):
        out.shape(key, base[key], 'Brass' if key == 'M3_INSERTS' else 'Steel')
    # Each mount part takes its mount's key, A or B, in front of its name.
    for code, name in OPTIONS.items():
        for key, shape in dict(ADAPTER=MOUNTS[name](plate()), **vehicle(name)).items():
            out.shape(code+'_'+key, shape, MOUNT_MATERIALS[key])
    out.write(dest)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
