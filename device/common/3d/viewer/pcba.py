"""The board of a page from one kicad-cli GLB export: the footprints and the copper, legend and
substrate layers under PCBA.
"""
import math

import numpy as np

from glb import Glb, board_glb, finish, matrix

# kicad-cli writes these layer nodes after the footprints, in this order. The zone fills join the tracks.
LAYERS = ('Tracks', 'Pads', 'Vias', 'Front legend', 'Back legend', 'Substrate')
# Page finishes. The legends and the component models keep their KiCad colours.
FINISH = {'Tracks and teardrops': finish([.025, .205, .11], .11, .48),
          'Pads': finish([.71, .46, .118], .62, .38),
          'FR4 green': finish([.009, .095, .052], .04, .61)}
LAYER_FINISH = {'Tracks': 'Tracks and teardrops', 'Pads': 'Pads', 'Vias': 'Tracks and teardrops',
                'Substrate': 'FR4 green'}
EXPORT = ['--no-dnp', '--subst-models', '--include-tracks', '--include-pads', '--include-zones',
          '--include-silkscreen', '--cut-vias-in-body']


def faces(board, index, m):
    """(material name or None, positions, normals, triangles) of every primitive under a node."""
    node = board.doc['nodes'][index]
    m = m @ matrix(node)
    out = []
    for p in board.doc['meshes'][node['mesh']]['primitives'] if 'mesh' in node else []:
        if p.get('mode', 4) == 1:  # edge lines of the models without colours
            continue
        assert p.get('mode', 4) == 4
        xyz = board.array(p['attributes']['POSITION']) @ m[:3, :3].T + m[:3, 3]
        n = board.array(p['attributes']['NORMAL']) @ np.linalg.inv(m[:3, :3])
        n /= np.maximum(np.linalg.norm(n, axis=1)[:, None], 1e-12)
        f = board.array(p['indices']).astype(np.int64) if 'indices' in p else np.arange(len(xyz))
        out.append(('pcb_mat_%d' % p['material'] if 'material' in p else None, xyz, n, f.reshape(-1, 3)))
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


def add_board(view, path, origin, place, turn=0, finishes=(), special=()):
    """Add PCBA to the page model, a glb.Writer. origin is KiCad's --user-origin, place the housing position
    it takes and turn the board's angle about Z. special maps a reference to a function that gets the parts of
    each of its models and returns those to keep on the board, with finishes for the ones without colours."""
    board = Glb(board_glb(path, *EXPORT, '--user-origin', origin))
    doc = board.doc
    for i, spec in enumerate(doc['materials']):
        view.material('pcb_mat_%d' % i, {k: v for k, v in spec.items() if k != 'name'})
    for name, spec in (FINISH | dict(finishes)).items():
        view.material(name, spec)
    # glTF metres with Y up to housing mm.
    x, y, seat = place
    c, s = (1000. * round(f(math.radians(turn))) for f in (math.cos, math.sin))
    m = np.array([[c, 0, s, x], [s, 0, -c, y], [0, 1000, 0, seat], [0, 0, 0, 1]])
    top = doc['nodes'][doc['scenes'][0]['nodes'][0]]
    items = [(doc['nodes'][c]['name'], faces(board, c, m @ matrix(top))) for c in top['children']]
    footprints, layers = items[:-len(LAYERS)], items[-len(LAYERS):]
    assert all(n.startswith('=>') for n, _ in layers) and not any(n.startswith('=>') for n, _ in footprints)
    kicad = [{m for m, *_ in parts} for _, parts in layers]
    assert kicad[0] == kicad[2] != kicad[1], 'expected tracks, pads and vias first'
    z = [np.concatenate([xyz[:, 2] for _, xyz, _, _ in parts])-seat for _, parts in layers]
    assert z[3].min() > 1.5 and z[4].max() < 0 and 1.4 < np.ptp(z[5]) < 1.8, 'layer order'
    children = []
    for ref, parts in footprints:
        kept = special[ref](parts) if ref in special else parts
        assert all(m is not None for m, *_ in kept), ref
        if kept:
            children.append(view.node(ref, merge(kept)))
    for name, (_, parts) in zip(LAYERS, layers):
        children.append(view.node(name, merge([(LAYER_FINISH.get(name, m), *g) for m, *g in parts])))
    view.node('PCBA', children=children, root=True)
