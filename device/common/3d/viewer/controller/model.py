"""The model of the controller page: the board (pcba.py), and the housing, fasteners and bought parts of
housing.py. Usage: python3 model.py <model.glb>
"""
import sys

import numpy as np

from glb import Writer, finish, srgb
from housing import BOARD, BOARD_X, BOARD_Y, BOARD_Z, ORIGIN, hardware, make, wiring
from pcba import add_board, merge

# Page: x from the left to the right of the case, y up, z towards the front, about the middle of the case.
AXES, OFFSET = [[-1, 0, 0], [0, 0, 1], [0, 1, 0]], [49.5, -27, -28]
MATERIALS = {
    'Graphite': finish(srgb('405767'), 0, .46),
    'Alpine': finish(srgb('dde7e9'), 0, .45),
    'Brass': finish(srgb('dea644'), .78, .31),
    'Steel': finish(srgb('9fa6b0'), .72, .33),
    'Nickel': finish(srgb('bfc4c7'), .79, .33),
    'Red': finish(srgb('d3222a'), 0, .34),
    'Black': finish(srgb('1d2126'), 0, .5),
    'Cell': finish(srgb('3f8f6b'), 0, .4),
    'Wire': finish(srgb('c9a13b'), 0, .55),
    'Green light': finish(srgb('38dc84'), .1, .24, .7),
    'Red light': finish(srgb('ff382b'), .1, .27, .75),
}
PAINT = {
    'TRAY': 'Graphite', 'LID': 'Alpine', 'PCB_SCREWS': 'Steel', 'LID_SCREWS': 'Steel',
    'ROD_D3': 'Green light', 'ROD_D4': 'Red light', 'BUTTON_BODY': 'Black', 'BUTTON_COLLAR': 'Nickel',
    'BUTTON_HEAD': 'Red', 'TOGGLE': 'Nickel', 'TOGGLE_NUT': 'Nickel', 'HOLDER': 'Black', 'HOLDER_SCREW': 'Steel', 'CELL': 'Cell',
    'SMA_BODY': 'Brass', 'SMA_WASHER': 'Nickel', 'SMA_NUT': 'Nickel', 'WHIP': 'Black', 'WIRES': 'Wire',
    'COAX': 'Black', 'COAX_PLUG': 'Brass'}


def tube(d, path, step=0.6, sides=16):
    """(positions, normals, triangles) of a round cable along a centre line, with closed ends."""
    n = max(2, round(path.Length() / step)) + 1
    at = np.linspace(0, 1, n)
    centre = np.array([path.positionAt(t).toTuple() for t in at])
    along = np.array([path.tangentAt(t).toTuple() for t in at])
    along /= np.linalg.norm(along, axis=1)[:, None]
    # Carry the first section's direction along without twist.
    side = np.cross(along[0], np.eye(3)[np.argmin(np.abs(along[0]))])
    rings = []
    for t in along:
        side = side - t * (side @ t)
        side /= np.linalg.norm(side)
        a = np.arange(sides) * 2 * np.pi / sides
        rings.append(np.outer(np.cos(a), side) + np.outer(np.sin(a), np.cross(t, side)))
    normals = np.concatenate(rings)
    xyz = np.repeat(centre, sides, axis=0) + normals * d / 2
    i, j = np.meshgrid(np.arange(n - 1) * sides, np.arange(sides), indexing='ij')
    a, b = (i + j).ravel(), (i + (j + 1) % sides).ravel()
    faces = np.concatenate([np.c_[a, b, b + sides], np.c_[a, b + sides, a + sides]])
    for ring, t, flip in ((0, -along[0], True), (n - 1, along[-1], False)):
        start = len(xyz)
        xyz = np.vstack([xyz, xyz[ring * sides:(ring + 1) * sides]])
        normals = np.vstack([normals, np.tile(t, (sides, 1))])
        k = np.arange(1, sides - 1)
        fan = np.c_[np.zeros_like(k), k, k + 1] + start
        faces = np.vstack([faces, fan[:, ::-1] if flip else fan])
    return xyz, normals, faces


def main(dest):
    out = Writer(AXES, OFFSET)
    for name, spec in MATERIALS.items():
        out.material(name, spec)
    add_board(out, BOARD, ORIGIN, (BOARD_X, BOARD_Y, BOARD_Z))
    parts = {k.upper(): v for k, v in make().items()} | hardware()
    runs = {}
    for name, d, path in wiring():
        runs.setdefault(name, []).append(tube(d, path))
    assert set(parts) | set(runs) == set(PAINT), (set(parts) | set(runs)) ^ set(PAINT)
    for name, shape in parts.items():
        out.shape(name, shape, PAINT[name])
    for name, tubes in runs.items():
        out.node(name, merge([(PAINT[name], *t) for t in tubes]), root=True)
    out.write(dest)


if __name__ == '__main__':
    main(sys.argv[1])
