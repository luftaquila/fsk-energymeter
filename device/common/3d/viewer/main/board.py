"""The board of the main page from one kicad-cli GLB export: the copper, legend and substrate
layers and every footprint model, in the housing frame, with the page finish of each triangle.
"""
import numpy as np
from glb import Glb, board_glb, matrix
from housing import BOARD, BOARD_DX, BOARD_DY, USB_EDGE

EXPORT = ['--subst-models', '--include-tracks', '--include-pads', '--include-zones', '--include-silkscreen',
          '--cut-vias-in-body']
# kicad-cli writes these layer nodes after the footprints, in this order.
LAYERS = ['tracks', 'pads', 'zones', 'silk_front', 'silk_back', 'body']
LAYER_FINISH = {'tracks': 'Masked copper', 'pads': 'Pads', 'zones': 'Masked copper', 'silk_front': 'Legend',
                'silk_back': 'Legend', 'body': 'FR4 green'}
# glTF metres with Y up to the housing frame: X = board Y + 35, Y = board X - 271, as validate.placed_pcba.
TO_HOUSING = np.array([[0, 0, 1000., BOARD_DX], [1000, 0, 0, -BOARD_DY], [0, 1000, 0, 0], [0, 0, 0, 1]])
# Model solids under 3.4 mm are gunmetal and taller ones PA, unless listed here by index.
WHOLE = {'J1': 'conn', 'J2': 'conn', 'D6': 'RUN', 'D7': 'ERR'}
SOLIDS = {'J4': (37, {**dict.fromkeys((0, 2, 31, 32, 33, 34), 'nickel'), **dict.fromkeys(range(3, 19), 'gold'),
                      **dict.fromkeys((1, *range(19, 31), 35), 'PA')}),
          'BT1': (8, {0: 'nickel', 7: 'nickel'}),
          'J3': (29, {4: 'nickel'})}
SHUNT, TERMINAL_TOP = 15., 40.


def solids(glb, index, m, out):
    """Every mesh under a node, as a list of (positions, triangles, normals) primitives, in model order."""
    node = glb.doc['nodes'][index]
    m = m @ matrix(node)
    if 'mesh' in node:
        prims = []
        for p in glb.doc['meshes'][node['mesh']]['primitives']:
            if p.get('mode', 4) == 1:  # edge lines in the J1 and J2 models
                continue
            assert p.get('mode', 4) == 4
            xyz = glb.array(p['attributes']['POSITION']).astype(float) @ m[:3, :3].T + m[:3, 3]
            tri = glb.array(p['indices']) if 'indices' in p else np.arange(len(xyz))
            n = glb.array(p['attributes']['NORMAL']).astype(float) @ np.linalg.inv(m[:3, :3])
            n /= np.maximum(np.linalg.norm(n, axis=1)[:, None], 1e-12)
            prims.append((xyz, tri.reshape(-1, 3).astype(np.int64), n))
        if prims:
            out.append(prims)
    for c in node.get('children', []):
        solids(glb, c, m, out)
    return out


def default(solid):
    return 'gunmetal' if max(xyz[:, 2].max() for xyz, _, _ in solid) < 3.4 else 'PA'


def painted(ref, solids):
    """(positions, triangles, finish per triangle, normals) of one footprint model."""
    out = []
    if ref in SOLIDS:
        count, finishes = SOLIDS[ref]
        assert len(solids) == count, (ref, len(solids))
    for i, solid in enumerate(solids):
        for xyz, tri, n in solid:
            if ref in WHOLE:
                name = WHOLE[ref]
            elif ref in SOLIDS:
                name = SOLIDS[ref][1].get(i) or default(solid)
            elif ref == 'U4':  # module board, then the shield can over 3.4 mm, everything under it gold
                name = 'soldermask' if i == 0 else 'nickel' if default(solid) == 'PA' else 'gold'
            else:
                name = default(solid)
            out.append((xyz, tri, np.full(len(tri), name, dtype=object), n))
    return out


def j6(solids):
    """The shunt and the two terminal models of J6, as SHUNT and TERMINALS parts."""
    top = max(xyz[:, 2].max() for solid in solids for xyz, _, _ in solid)
    if top < SHUNT:  # copper bars and sense pins; the alloy strip between the bars is solid 1
        assert len(solids) == 5, len(solids)
        return 'SHUNT', [(xyz, tri, np.full(len(tri), 'gunmetal' if i == 1 else 'copper', dtype=object), n)
                         for i, solid in enumerate(solids) for xyz, tri, n in solid]
    assert top > TERMINAL_TOP, top
    out = []
    for solid in solids:  # PA, with the stud and the base in nickel
        for xyz, tri, n in solid:
            c = xyz[tri].mean(1)
            bright = ((42.99 < c[:, 2]) & (c[:, 2] < 58.795) & (np.abs(c[:, 0]-124.75) < 6)) | (c[:, 2] < 10.49)
            out.append((xyz, tri, np.where(bright, 'nickel', 'PA').astype(object), n))
    return 'TERMINALS', out


def layer(glb, index, name):
    """One copper, legend or substrate layer."""
    def collect(i):
        node = glb.doc['nodes'][i]
        assert not {'matrix', 'rotation', 'scale', 'translation'} & set(node)
        out = []
        if 'mesh' in node:
            for p in glb.doc['meshes'][node['mesh']]['primitives']:
                assert p.get('mode', 4) == 4
                v = glb.array(p['attributes']['POSITION']).astype(float)
                v = np.c_[v, np.ones(len(v))] @ TO_HOUSING.T
                out.append((v[:, :3], glb.array(p['indices']).reshape(-1, 3).astype(np.int64)))
        for c in node.get('children', []):
            out += collect(c)
        return out
    vs, ts, c = [], [], 0
    for v, t in collect(index):
        vs.append(v)
        ts.append(t+c)
        c += len(v)
    v, t = np.vstack(vs), np.vstack(ts)
    lo, hi = v[:, 2].min(), v[:, 2].max()
    if name.startswith('silk'):
        assert hi-lo < 1e-3 and (lo > 1.55 if name.endswith('front') else hi < -.05), (name, lo, hi)
    q = v[t]
    nrm = np.cross(q[:, 1]-q[:, 0], q[:, 2]-q[:, 0])
    length = np.linalg.norm(nrm, axis=1)
    ok = length > 1e-9
    t, q, nrm = t[ok], q[ok], nrm[ok]/length[ok][:, None]
    if name in ('tracks', 'pads', 'zones'):
        z = q[:, :, 2]
        flat = np.abs(nrm[:, 2]) > .9
        outer = (z.min(1) > 1.53) | (z.max(1) < -.02)
        barrel = ~flat & (np.ptp(z, axis=1) > .5)
        t = t[(flat & outer) | barrel]
        q = v[t]
        nz = np.cross(q[:, 1]-q[:, 0], q[:, 2]-q[:, 0])[:, 2]
        zc = q[:, :, 2].mean(1)
        fl = np.ptp(q[:, :, 2], axis=1) < .01
        flip = fl & (np.sign(nz) != np.where(zc > .75, 1, -1))
        t[flip] = t[flip][:, ::-1]
    elif name.startswith('silk'):
        want = 1 if name.endswith('front') else -1
        flip = np.sign(nrm[:, 2]) != want
        t[flip] = t[flip][:, ::-1]
    keys, inv = np.unique(np.round(v, 4), axis=0, return_inverse=True)
    t = inv.reshape(-1)[t]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    used, inv = np.unique(t, return_inverse=True)
    return keys[used], inv.reshape(-1, 3)


def build(data):
    glb = Glb(data)
    doc = glb.doc
    top = doc['nodes'][doc['scenes'][0]['nodes'][0]]
    assert not {'matrix', 'rotation', 'scale', 'translation'} & set(top)
    children = top['children']
    names = [doc['nodes'][c]['name'] for c in children]
    footprints, layers = children[:-len(LAYERS)], children[-len(LAYERS):]
    assert all(n.startswith('=>') for n in names[-len(LAYERS):])
    assert not any(n.startswith('=>') for n in names[:-len(LAYERS)])
    parts = {}  # (group, object) -> [(positions, triangles, finishes, normals or None)]
    for c, ref in zip(footprints, names):
        found = solids(glb, c, TO_HOUSING, [])
        if ref == 'J6':
            group, items = j6(found)
            name = 'J6_shunt' if group == 'SHUNT' else 'J6_terminal_%d' % (
                1 + sum(g == 'TERMINALS' for g, _ in parts))
            parts[(group, name)] = items
        else:
            parts.setdefault(('PCBA', ref), []).extend(painted(ref, found))
    assert {n for g, n in parts if g != 'PCBA'} == {'J6_shunt', 'J6_terminal_1', 'J6_terminal_2'}
    for c, name in zip(layers, LAYERS):
        v, t = layer(glb, c, name)
        print(name, 'triangles', len(t), np.round(v.min(0), 3), np.round(v.max(0), 3))
        parts[('PCBA', 'PCB_'+name)] = [(v, t, np.full(len(t), LAYER_FINISH[name], dtype=object), None)]
    body = parts[('PCBA', 'PCB_body')][0][0]
    edge = np.r_[body.min(0)[[0, 2]], body.max(0)[0]]
    assert np.abs(edge-[119.25, 0, USB_EDGE]).max() < .001, edge  # as validate.placed_pcba tags the board
    return parts


def load():
    """{(group, object): [(positions, triangles, finish per triangle, normals or None)]} in housing mm."""
    return build(board_glb(BOARD, *EXPORT))
