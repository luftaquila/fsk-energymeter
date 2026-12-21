"""The board of the wireless page from one kicad-cli GLB export: the footprints and the copper,
legend and substrate layers under PCBA, and the M12 nut of J6 as its own part.
"""
import numpy as np
from glb import Glb, board_glb, finish, matrix
from housing import BOARD, BOARD_DX, BOARD_Z, FRONT, J6_NUT, J6_NUT_BORE, M12_AXIS, ORIGIN

# kicad-cli writes these layer nodes after the footprints, in this order.
LAYERS = ('Tracks', 'Pads', 'Vias', 'Front legend', 'Back legend', 'Substrate')


# Page finishes. The legends and the other component models keep their KiCad colours.
FINISH = {'Tracks and teardrops': finish([.025, .205, .11], .11, .48),
          'Pads': finish([.71, .46, .118], .62, .38),
          'FR4 green': finish([.009, .095, .052], .04, .61),
          'M12 nickel': finish([.52, .55, .57], .79, .33),
          'J6 insulator': finish([.019, .024, .027], .04, .57),
          'M12 contacts': finish([.84, .52, .134], .72, .31),
          'O-ring': finish([.027, .031, .032], .01, .78)}
LAYER_FINISH = {'Tracks': 'Tracks and teardrops', 'Pads': 'Pads', 'Vias': 'Tracks and teardrops',
                'Substrate': 'FR4 green'}
# glTF metres with Y up to housing mm, the board seated as in housing.board_location.
TO_HOUSING = np.array([[1000., 0, 0, BOARD_DX], [0, 0, -1000, 0], [0, 1000, 0, BOARD_Z], [0, 0, 0, 1]])
# J6's model has no colours: its faces take a finish by position (y along the M12 axis, r, z).
NUT_FACES, NUT_THICKNESS = 38, J6_NUT[1] - J6_NUT[0]


def j6_finish(y, r, z):
    if y.min() >= J6_NUT[0] - .001 and y.max() <= J6_NUT[1] + .001 and r.min() > J6_NUT_BORE:
        return 'nut'
    if y.max() < -6 and r.max() < 3.8:
        return 'M12 contacts'
    if y.min() < -7 and r.max() < 4.91:
        return 'J6 insulator'
    if y.min() >= -3.701 and y.max() <= -2.199 and r.max() > 6:
        return 'O-ring'
    if y.min() < -.49 or z.max() < 9.4:
        return 'M12 nickel'
    return 'J6 insulator'


EXPORT = ['--no-dnp', '--subst-models', '--include-tracks', '--include-pads', '--include-silkscreen',
          '--cut-vias-in-body', '--user-origin', ORIGIN]


def faces(board, index, m):
    """(KiCad material or None, positions, normals, triangles) of every primitive under a node."""
    node = board.doc['nodes'][index]
    m = m @ matrix(node)
    out = []
    for p in board.doc['meshes'][node['mesh']]['primitives'] if 'mesh' in node else []:
        assert p.get('mode', 4) == 4
        xyz = board.array(p['attributes']['POSITION']) @ m[:3, :3].T + m[:3, 3]
        n = board.array(p['attributes']['NORMAL']) @ np.linalg.inv(m[:3, :3])
        n /= np.maximum(np.linalg.norm(n, axis=1)[:, None], 1e-12)
        f = board.array(p['indices']).astype(np.int64) if 'indices' in p else np.arange(len(xyz))
        out.append((p.get('material'), xyz, n, f.reshape(-1, 3)))
    for c in node.get('children', []):
        out += faces(board, c, m)
    return out


def merge(parts):
    """One (material, positions, normals, triangles) group per material."""
    groups = {}
    for m, xyz, n, f in parts:
        groups.setdefault(m, []).append((xyz, n, f))
    out = []
    for m, items in groups.items():
        start = np.cumsum([0]+[len(xyz) for xyz, _, _ in items[:-1]])
        out.append((m, np.vstack([xyz for xyz, _, _ in items]), np.vstack([n for _, n, _ in items]),
                    np.vstack([f+s for (_, _, f), s in zip(items, start)])))
    return out


def j6(parts):
    """J6 by finish, and its nut moved out to the front wall as fitted."""
    body, nut = [], []
    for m, xyz, n, f in parts:
        assert m is None, 'the J6 model has colours now: use them or revise j6_finish'
        name = j6_finish(xyz[:, 1], np.hypot(xyz[:, 0]-BOARD_DX, xyz[:, 2]-M12_AXIS), xyz[:, 2])
        (nut if name == 'nut' else body).append(('M12 nickel' if name == 'nut' else name, xyz, n, f))
    y = np.concatenate([xyz[:, 1] for _, xyz, _, _ in nut])
    assert len(nut) == NUT_FACES and abs(np.ptp(y)-NUT_THICKNESS) < .01, (len(nut), np.ptp(y))
    shift = np.array([0, FRONT-y.max(), 0])
    return body, [(m, xyz+shift, n, f) for m, xyz, n, f in nut]


def add_board(view):
    """Add PCBA and M12_NUT to the page model, a glb.Writer."""
    board = Glb(board_glb(BOARD, *EXPORT))
    doc = board.doc
    for i, spec in enumerate(doc['materials']):
        view.material('pcb_mat_%d' % i, {k: v for k, v in spec.items() if k != 'name'})
    for name, spec in FINISH.items():
        view.material(name, spec)
    top = doc['nodes'][doc['scenes'][0]['nodes'][0]]
    items = [(doc['nodes'][c]['name'], faces(board, c, TO_HOUSING @ matrix(top))) for c in top['children']]
    footprints, layers = items[:-len(LAYERS)], items[-len(LAYERS):]
    assert all(n.startswith('=>') for n, _ in layers) and not any(n.startswith('=>') for n, _ in footprints)
    kicad = [{m for m, *_ in parts} for _, parts in layers]
    assert kicad[0] == kicad[2] != kicad[1], 'expected tracks, pads and vias first'
    seat = BOARD_Z
    z = [np.concatenate([xyz[:, 2] for _, xyz, _, _ in parts])-seat for _, parts in layers]
    assert z[3].min() > 1.5 and z[4].max() < 0 and 1.4 < np.ptp(z[5]) < 1.8, 'layer order'
    children = []
    for ref, parts in footprints:
        if ref == 'J6':
            body, nut = j6(parts)
            children.append(view.node(ref, merge(body)))
            continue
        assert all(m is not None for m, *_ in parts), ref
        children.append(view.node(ref, merge([('pcb_mat_%d' % m, *g) for m, *g in parts])))
    for name, (_, parts) in zip(LAYERS, layers):
        children.append(view.node(name, merge([(LAYER_FINISH.get(name, 'pcb_mat_%d' % m), *g)
                                               for m, *g in parts])))
    view.node('PCBA', children=children, root=True)
    view.node('M12_NUT', merge(nut), root=True)

