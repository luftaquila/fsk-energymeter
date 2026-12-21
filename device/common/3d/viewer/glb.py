"""Binary glTF for the 3D pages: reading kicad-cli's board export and writing the page model.

board_glb caches the export under ~/.cache/fsk-energymeter/board-glb. Writer takes housing mm and
stores page coordinates, y up, keeping the mapping in the scene extras.
"""
import hashlib
import json
import os
import re
import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np

CACHE = Path(os.environ.get('XDG_CACHE_HOME', Path.home() / '.cache')) / 'fsk-energymeter' / 'board-glb'


def matrix(node):
    """The local transform of a glTF node as a 4x4 matrix."""
    if 'matrix' in node:
        return np.array(node['matrix'], float).reshape(4, 4).T
    x, y, z, w = node.get('rotation', (0, 0, 0, 1))
    m = np.eye(4)
    m[:3, :3] = [[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                 [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                 [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]
    m[:3, :3] *= node.get('scale', (1, 1, 1))
    m[:3, 3] = node.get('translation', (0, 0, 0))
    return m


class Glb:
    """The JSON document and the binary chunk of a GLB file."""

    def __init__(self, data):
        size = struct.unpack_from('<I', data, 12)[0]
        self.doc, self.binary = json.loads(data[20:20+size]), data[28+size:]

    def array(self, index):
        a = self.doc['accessors'][index]
        view = self.doc['bufferViews'][a['bufferView']]
        dtype = np.dtype({5126: '<f4', 5125: '<u4', 5123: '<u2', 5121: 'u1'}[a['componentType']])
        width = {'SCALAR': 1, 'VEC3': 3}[a['type']]
        assert view.get('byteStride', dtype.itemsize*width) == dtype.itemsize*width
        return np.frombuffer(self.binary, dtype, a['count']*width,
                             view.get('byteOffset', 0)+a.get('byteOffset', 0)).reshape(a['count'], width)


def board_glb(board, *options):
    """kicad-cli's GLB of the board with its 3D models, cached on its inputs and kicad-cli's version."""
    text = board.read_text()
    h = hashlib.sha256()
    h.update(subprocess.run(['kicad-cli', 'version'], check=True, capture_output=True).stdout)
    h.update(json.dumps(options).encode())
    h.update(text.encode())
    for path in sorted(set(re.findall(r'\(model "\$\{KIPRJMOD\}/([^"]+)"', text))):
        model = board.parent / path
        files = [model] + [model.with_suffix(s) for s in ('.step', '.stp', '.wrl') if model.with_suffix(s) != model]
        for f in files:
            h.update(f.name.encode() + (f.read_bytes() if f.exists() else b'-'))
    cached = CACHE / (h.hexdigest()[:24] + '.glb')
    if cached.exists():
        print('board from cache', cached.name)
        return cached.read_bytes()
    with tempfile.TemporaryDirectory() as work:
        glb = Path(work) / 'board.glb'
        glb.touch()  # as cad.board_step: kicad-cli on macOS warns about a missing output file
        subprocess.run(['kicad-cli', 'pcb', 'export', 'glb', *options, '--force', '-o', str(glb), str(board)],
                       check=True, stdout=subprocess.DEVNULL)
        data = glb.read_bytes()
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = cached.with_suffix('.tmp')
    tmp.write_bytes(data)
    tmp.replace(cached)
    return data


def finish(rgb, metal, rough, emit=0):
    """A material spec from linear RGB; emit scales the same colour as emission."""
    spec = dict(pbrMetallicRoughness=dict(baseColorFactor=list(rgb)+[1.], metallicFactor=metal,
                                          roughnessFactor=rough), doubleSided=True)
    if emit:
        spec['emissiveFactor'] = [c*emit for c in rgb]
    return spec


def srgb(code):
    """Linear RGB of an sRGB hex colour such as 'e1e4e4'."""
    return [v/255/12.92 if v/255 < .04045 else ((v/255+.055)/1.055)**2.4 for v in bytes.fromhex(code)]


class Writer:
    """A GLB built from housing coordinates. axes and offset map them to page coordinates:
    page = axes @ housing + offset, with axes a signed permutation."""

    def __init__(self, axes, offset):
        self.axes, self.offset = np.array(axes, float), np.array(offset, float)
        self.doc = dict(asset=dict(version='2.0'), scene=0, scenes=[dict(nodes=[])], nodes=[], meshes=[],
                        materials=[], accessors=[], bufferViews=[], buffers=[dict(byteLength=0)])
        self.binary = bytearray()
        self.roots = self.doc['scenes'][0]['nodes']
        self.materials = {}

    def page(self, xyz):
        return np.asarray(xyz, float) @ self.axes.T + self.offset

    def append(self, block):
        offset = len(self.binary)
        self.binary.extend(block)
        self.binary.extend(bytes(-len(block) % 4))
        return offset

    def material(self, name, spec):
        """Add the material, or replace the one of that name."""
        if name not in self.materials:
            self.materials[name] = len(self.doc['materials'])
            self.doc['materials'].append(None)
        self.doc['materials'][self.materials[name]] = dict(spec, name=name)

    def view(self, data, target):
        self.doc['bufferViews'].append(dict(buffer=0, byteOffset=self.append(data.tobytes()),
                                            byteLength=data.nbytes, target=target))
        return len(self.doc['bufferViews']) - 1

    def vectors(self, arr):
        data = np.asarray(arr).astype('<f4')
        self.doc['accessors'].append(dict(bufferView=self.view(data, 34962), componentType=5126, count=len(data),
                                          type='VEC3', min=data.min(0).tolist(), max=data.max(0).tolist()))
        return len(self.doc['accessors']) - 1

    def indices(self, faces):
        data = np.asarray(faces).ravel()
        data = data.astype('<u2' if data.max() < 65535 else '<u4')
        self.doc['accessors'].append(dict(bufferView=self.view(data, 34963),
                                          componentType=5123 if data.dtype.itemsize == 2 else 5125,
                                          count=len(data), type='SCALAR'))
        return len(self.doc['accessors']) - 1

    def primitive(self, material, xyz, normals, faces):
        """One indexed primitive. Without normals the faces are flat, with repeated corners and faces merged."""
        xyz, faces = np.asarray(xyz, float), np.asarray(faces, np.int64).reshape(-1, 3)
        if normals is None:
            tri = xyz[faces]
            n = np.cross(tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0])
            length = np.linalg.norm(n, axis=1)
            ok = length > 1e-10
            corners = np.hstack([tri[ok].reshape(-1, 3), np.repeat(n[ok]/length[ok, None], 3, axis=0)])
            corners, faces = np.unique(corners.astype('<f4'), axis=0, return_inverse=True)
            faces = faces.reshape(-1, 3)
            # Start each face at its lowest corner, keeping the winding, so repeats compare equal.
            first = faces.argmin(1)[:, None]
            faces = np.unique(np.take_along_axis(faces, (first+np.arange(3)) % 3, 1), axis=0)
            xyz, normals = corners[:, :3], corners[:, 3:]
        else:
            used, faces = np.unique(faces, return_inverse=True)
            xyz, normals, faces = xyz[used], np.asarray(normals)[used], faces.reshape(-1, 3)
        return dict(material=self.materials[material],
                    attributes=dict(POSITION=self.vectors(self.page(xyz)), NORMAL=self.vectors(normals @ self.axes.T)),
                    indices=self.indices(faces))

    def node(self, name, primitives=(), children=(), root=False):
        """A node with one primitive per (material, positions, normals or None, faces). Returns its index."""
        node = dict(name=name)
        if primitives:
            node['mesh'] = len(self.doc['meshes'])
            self.doc['meshes'].append(dict(name=name, primitives=[self.primitive(*p) for p in primitives]))
        if children:
            node['children'] = list(children)
        self.doc['nodes'].append(node)
        if root:
            self.roots.append(len(self.doc['nodes']) - 1)
        return len(self.doc['nodes']) - 1

    def include(self, glb):
        """Copy the root nodes of another model byte for byte; materials named as one here take this one."""
        doc = glb.doc
        assert doc['scenes'][0].get('extras') == dict(axes=self.axes.tolist(), offset=self.offset.tolist())
        roots = doc['scenes'][0]['nodes']
        views, accessors = {}, {}

        def add(table, item):
            self.doc[table].append(item)
            return len(self.doc[table]) - 1

        def view(i):
            if i not in views:
                v = doc['bufferViews'][i]
                start = v.get('byteOffset', 0)
                views[i] = add('bufferViews', dict(v, byteOffset=self.append(glb.binary[start:start+v['byteLength']])))
            return views[i]

        def accessor(i):
            if i not in accessors:
                a = doc['accessors'][i]
                accessors[i] = add('accessors', dict(a, bufferView=view(a['bufferView'])))
            return accessors[i]

        def material(i):
            spec = doc['materials'][i]
            if spec['name'] not in self.materials:
                self.material(spec['name'], {k: v for k, v in spec.items() if k != 'name'})
            return self.materials[spec['name']]

        def primitive(p):
            p = dict(p, attributes={k: accessor(v) for k, v in p['attributes'].items()}, material=material(p['material']))
            if 'indices' in p:
                p['indices'] = accessor(p['indices'])
            return p

        def node(i):
            n = dict(doc['nodes'][i])
            if 'mesh' in n:
                mesh = doc['meshes'][n['mesh']]
                n['mesh'] = add('meshes', dict(mesh, primitives=[primitive(p) for p in mesh['primitives']]))
            if 'children' in n:
                n['children'] = [node(c) for c in n['children']]
            return add('nodes', n)

        self.roots.extend(node(r) for r in roots)

    def shape(self, name, shape, material, root=True):
        """A CadQuery shape as one flat node, tessellated as the housing STLs are checked."""
        vertices, faces = shape.tessellate(.015, .10)
        return self.node(name, [(material, [v.toTuple() for v in vertices], None, faces)], root=root)

    def write(self, dest):
        out = self.binary
        self.doc['buffers'][0]['byteLength'] = len(out)
        self.doc['scenes'][0]['extras'] = dict(axes=self.axes.tolist(), offset=self.offset.tolist())
        meta = json.dumps(self.doc, separators=(',', ':')).encode()
        meta += b' '*(-len(meta) % 4)
        Path(dest).write_bytes(struct.pack('<4sIII4s', b'glTF', 2, 28+len(meta)+len(out), len(meta), b'JSON') +
                               meta + struct.pack('<I4s', len(out), b'BIN\0') + out)
