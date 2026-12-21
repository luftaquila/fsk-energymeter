"""The model of the main page: the board from kicad-cli (board.py), and the housing and fastener solids
of housing.py, with the page finishes. Usage: python3 model.py <model.glb>
"""
import sys

import numpy as np

import board
from glb import Writer, finish, srgb
from housing import hardware, make

# Page coordinates, y up: x = housing x - 143, y = housing z, z = -(housing y + 122.55).
AXES, OFFSET = [[1, 0, 0], [0, 0, 1], [0, -1, 0]], [-143, 0, -122.55]


def paint(code, rough, metal=0., emit=0.):
    return finish(srgb(code), metal, rough, emit)


FINISH = {
    'basalt': paint('27333f', .39), 'graphite': paint('343f4b', .42), 'porcelain': paint('e1e4e4', .36),
    'gunmetal': paint('53585f', .27, .74), 'nickel': paint('cdd3d6', .24, .86), 'gold': paint('bd904b', .28, .66),
    'ERR': paint('ff382b', .27, .1, .75), 'RUN': paint('38dc84', .24, .1, .7), 'PA': paint('181f25', .38),
    'soldermask': paint('1b5e54', .4), 'copper': paint('c17142', .32, .75), 'conn': paint('f2eee0', .32),
    'FR4 green': finish([.009, .095, .052], .04, .61), 'Masked copper': finish([.025, .205, .110], .11, .48),
    'Pads': finish([.71, .46, .118], .62, .38), 'Legend': finish([.961, .961, .961], 0, .6)}


def placement(name):
    """(group, finish) of a housing part."""
    if name in ('panel', 'cover', 'tray'):
        return name.upper(), {'panel': 'basalt', 'cover': 'porcelain', 'tray': 'graphite'}[name]
    if name in ('PMMA_D6', 'PMMA_D7'):
        return 'COVER', 'RUN' if name == 'PMMA_D6' else 'ERR'
    if name == 'M10_NL10_pair' or name.endswith('insert'):
        return name, 'gold'
    assert name.startswith('M'), name
    return name, 'nickel' if name.startswith('M10') else 'gunmetal'


def main(dest):
    out = Writer(AXES, OFFSET)
    for name, spec in FINISH.items():
        out.material(name, spec)
    groups = {}
    for (group, name), items in board.load().items():
        start = np.cumsum([0]+[len(v) for v, _, _, _ in items[:-1]])
        xyz = np.vstack([v for v, _, _, _ in items])
        faces = np.vstack([t+s for (_, t, _, _), s in zip(items, start)])
        paints = np.concatenate([m for _, _, m, _ in items]).astype(str)
        # KiCad's normals keep coarse curved model faces smooth; the layers are flat.
        normals = np.vstack([n for _, _, _, n in items]) if items[0][3] is not None else None
        groups.setdefault(group, []).append(out.node(name, [(f, xyz, normals, faces[paints == f])
                                                             for f in sorted(set(paints))]))
    for name, shape in (make() | hardware()).items():
        group, material = placement(name)
        groups.setdefault(group, []).append(out.shape(name, shape, material, root=False))
    for group, children in groups.items():
        out.node(group, children=children, root=True)
    out.write(dest)


if __name__ == '__main__':
    main(sys.argv[1])
