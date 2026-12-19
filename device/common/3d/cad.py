"""Shared helpers of the housing scripts: STL and STEP export, mesh checks, KiCad board export."""

import hashlib
import math
import re
import subprocess
import tempfile
from pathlib import Path

import cadquery as cq
import numpy as np
from cadquery.occ_impl.assembly import toCAF
from OCP.BRepTools import BRepTools
from OCP.IFSelect import IFSelect_ReturnStatus
from OCP.Interface import Interface_Static
from OCP.STEPCAFControl import STEPCAFControl_Reader, STEPCAFControl_Writer
from OCP.STEPControl import STEPControl_StepModelType
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label, TDF_LabelSequence
from OCP.TDocStd import TDocStd_Document
from OCP.XCAFApp import XCAFApp_Application
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_Editor
from OCP.XSControl import XSControl_WorkSession

# 45 degree overhang limit; the extra 0.1 degree covers the facets of a 45 degree cone.
STEEP = math.sin(math.radians(45.1))


def fresh(shape):
    """Drop cached triangulations, which would change the bounding box and the STL."""
    BRepTools.Clean_s(shape.wrapped)
    return shape


def bounds(shape):
    b = shape.BoundingBox()
    return (b.xmin, b.ymin, b.zmin, b.xmax, b.ymax, b.zmax)


def clash(a, b):
    """Common volume of two shapes. Boxes that are apart or only touch give 0."""
    c, d = bounds(a), bounds(b)
    if any(min(c[i + 3], d[i + 3]) - max(c[i], d[i]) < 1e-6 for i in range(3)):
        return 0.0
    return sum(abs(s.Volume()) for s in a.intersect(b).Solids())


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Pose:
    """Print pose: turned over about X when flip is set, lowest corner at the origin."""

    def __init__(self, shape, flip=False):
        self.flip = flip
        turned = fresh(shape.rotate((0, 0, 0), (1, 0, 0), 180) if flip else shape)
        self.offset = bounds(turned)[:3]
        self.shape = turned.translate(tuple(-v for v in self.offset))

    def point(self, x, y, z):
        """Model coordinates to print coordinates."""
        if self.flip:
            y, z = -y, -z
        return x - self.offset[0], y - self.offset[1], z - self.offset[2]


def read_stl(path):
    """Triangles of a binary STL, shape (n, 3, 3)."""
    record = np.dtype([("normal", "<f4", (3,)), ("points", "<f4", (3, 3)), ("attr", "<u2")])
    return np.fromfile(path, record, offset=84)["points"].astype(float)


def bodies(index):
    """Number of connected shells in a triangle index array."""
    parent = list(range(int(index.max()) + 1))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b, c in index.tolist():
        ra, rb, rc = find(a), find(b), find(c)
        parent[rb] = ra
        parent[find(rc)] = ra
    return len({find(i) for i in np.unique(index).tolist()})


def write_stl(shape, path, tolerance, angular):
    """Export one solid and check the STL: closed, one body, same volume. Returns the triangles."""
    assert shape.isValid() and len(shape.Solids()) == 1, path
    fresh(shape).exportStl(str(path), tolerance=tolerance, angularTolerance=angular, relative=False)
    triangles = read_stl(path)
    index = np.unique(triangles.reshape(-1, 3).round(5), axis=0, return_inverse=True)[1].reshape(-1, 3)
    directed = np.vstack((index[:, [0, 1]], index[:, [1, 2]], index[:, [2, 0]]))
    assert np.all(np.unique(directed, axis=0, return_counts=True)[1] == 1), f"{path}: open or inconsistent"
    edges = np.sort(directed, axis=1)
    assert np.all(np.unique(edges, axis=0, return_counts=True)[1] == 2), f"{path}: open mesh"
    assert bodies(index) == 1, f"{path}: more than one body"
    volume = np.einsum("ij,ij->i", triangles[:, 0], np.cross(triangles[:, 1], triangles[:, 2])).sum() / 6
    assert abs(volume / shape.Volume() - 1) < 1e-3, (path, volume, shape.Volume())
    return triangles


def normals(triangles):
    n = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    length = np.linalg.norm(n, axis=1, keepdims=True)
    return np.divide(n, length, out=np.zeros_like(n), where=length > 0)


def overhangs(triangles):
    """Facets above the bed that face down more than 45 degrees from vertical."""
    elevated = triangles[:, :, 2].mean(axis=1) > 1e-4
    return triangles[elevated & (normals(triangles)[:, 2] < -STEEP)]


def steepest(triangles):
    """Largest downward inclination from vertical above the bed, in degrees."""
    elevated = triangles[:, :, 2].mean(axis=1) > 1e-4
    return math.degrees(math.asin(max(0.0, -normals(triangles)[elevated, 2].min())))


def area(triangles):
    return 0.5 * np.linalg.norm(np.cross(triangles[:, 1] - triangles[:, 0],
                                         triangles[:, 2] - triangles[:, 0]), axis=1).sum()


def flat_disc(triangle, centre, radius, tol=1e-4):
    """All corners on the plane z = centre[2], within radius of the centre in plan."""
    x, y, z = centre
    return all(abs(p[2] - z) < tol and math.hypot(p[0] - x, p[1] - y) <= radius + tol for p in triangle)


def on_cylinder_y(triangle, centre, radius, tol=1e-3):
    """All corners on a cylinder whose axis runs along Y through (centre[0], centre[2])."""
    x, _, z = centre
    return all(abs(math.hypot(p[0] - x, p[2] - z) - radius) < tol for p in triangle)


def on_cylinder_x(triangle, centre, radius, tol=1e-3):
    """All corners on a cylinder whose axis runs along X through (centre[1], centre[2])."""
    _, y, z = centre
    return all(abs(math.hypot(p[1] - y, p[2] - z) - radius) < tol for p in triangle)


def export_board(board, path, *options):
    """kicad-cli STEP of the board with its 3D models."""
    path.touch()
    subprocess.run(["kicad-cli", "pcb", "export", "step", "--subst-models", "--force",
                    *options, "-o", str(path), str(board)], check=True)


def board_step(board, *options):
    """(KiCad name, shape) of each top-level item of the board STEP."""
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "board.step"
        export_board(board, path, *options)
        text = path.read_text().replace("\n", "")
        items = list(cq.importers.importStep(str(path)).val())
    names = re.findall(r"NEXT_ASSEMBLY_USAGE_OCCURRENCE\('[0-9]+','([^']+)','',\s*#5\s*,\s*#[0-9]+\s*,", text)
    assert len(names) == len(items), (len(names), len(items))
    return list(zip(names, items))


def label_name(label):
    attr = TDataStd_Name()
    return attr.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(), attr) else ""


def components(tool, label):
    found = TDF_LabelSequence()
    tool.GetComponents_s(label, found, False)
    return [found.Value(i) for i in range(1, found.Length() + 1)]


class KicadStep:
    """kicad-cli's board STEP as a CAF document, keeping KiCad's names and colours. place takes the
    KiCad STEP frame to the model frame."""

    def __init__(self, board, place, *options):
        self.doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
        XCAFApp_Application.GetApplication_s().InitDocument(self.doc)
        reader = STEPCAFControl_Reader()
        reader.SetColorMode(True)
        reader.SetNameMode(True)
        reader.SetLayerMode(True)
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "board.step"
            export_board(board, path, *options)
            assert reader.ReadFile(str(path)) == IFSelect_ReturnStatus.IFSelect_RetDone, board
            assert reader.Transfer(self.doc), board
        self.tool = XCAFDoc_DocumentTool.ShapeTool_s(self.doc.Main())
        roots = TDF_LabelSequence()
        self.tool.GetFreeShapes(roots)
        assert roots.Length() == 1, board
        root = roots.Value(1)
        # A footprint with several models has one component per model, all under its reference.
        self.parts = {}
        for c in components(self.tool, root):
            self.parts.setdefault(label_name(c), []).append(c)
        TDataStd_Name.Set_s(root, TCollection_ExtendedString(Path(board).stem))
        self.placed = self.tool.AddComponent(self.tool.NewShape(), root, place.wrapped)
        TDataStd_Name.Set_s(self.placed, TCollection_ExtendedString("PCBA"))

    def leaf(self, ref):
        """The label with the solids of component ref, and its location in the KiCad STEP frame."""
        comp, = self.parts[ref]
        loc = self.tool.GetLocation_s(comp)
        label = TDF_Label()
        self.tool.GetReferredShape_s(comp, label)
        while self.tool.IsAssembly_s(label):
            sub, = components(self.tool, label)
            loc = loc.Multiplied(self.tool.GetLocation_s(sub))
            label = TDF_Label()
            self.tool.GetReferredShape_s(sub, label)
        return label, loc

    def shape(self, ref):
        """Component ref in the KiCad STEP frame."""
        label, loc = self.leaf(ref)
        return cq.Shape.cast(self.tool.GetShape_s(label).Moved(loc))

    def replace(self, ref, shape):
        """New shape of component ref, in the KiCad STEP frame. Only for models without face colours."""
        label, loc = self.leaf(ref)
        faces = TDF_LabelSequence()
        self.tool.GetSubShapes_s(label, faces)
        assert faces.Length() == 0, ref
        self.tool.SetShape(label, shape.wrapped.Moved(loc.Inverted()))
        self.tool.UpdateAssemblies()

    def solids(self):
        """The placed board in the model frame."""
        return cq.Shape.cast(self.tool.GetShape_s(self.placed)).Solids()


def write_step(parts, path, board=None):
    """Export {name: (shape, sRGB hex)} and a KicadStep board as one checked, reproducible STEP
    assembly. A compound becomes one numbered part per solid; the board is the part PCBA."""
    path = Path(path)
    assy = cq.Assembly(name=path.stem)
    solids = []
    for name, (shape, colour) in parts.items():
        items = shape.Solids()
        assert items, name
        rgb = [int(colour[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        for i, solid in enumerate(items, 1):
            assert solid.isValid(), (name, i)
            assy.add(solid, name=name if len(items) == 1 else f"{name}_{i}", color=cq.Color(*rgb))
        solids += items
    top, doc = toCAF(assy, True)
    if board:
        assert XCAFDoc_Editor.Extract_s(board.placed, top)
        solids += board.solids()
    # cadquery's exportAssembly settings without surface curves, which double the size.
    session = XSControl_WorkSession()
    writer = STEPCAFControl_Writer(session, False)
    writer.SetColorMode(True)
    writer.SetLayerMode(True)
    writer.SetNameMode(True)
    Interface_Static.SetIVal_s("write.surfacecurve.mode", 0)
    Interface_Static.SetIVal_s("write.precision.mode", 0)
    Interface_Static.SetIVal_s("write.stepcaf.subshapes.name", 1)
    Interface_Static.SetCVal_s("xstep.cascade.unit", "MM")
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    writer.Transfer(doc, STEPControl_StepModelType.STEPControl_AsIs)
    assert writer.Write(str(path)) == IFSelect_ReturnStatus.IFSelect_RetDone, path
    text, n = re.subn(r"FILE_NAME\('[^']*',\s*'[^']*'", f"FILE_NAME('{path.name}','1970-01-01T00:00:00'",
                      path.read_text(), count=1)
    assert n == 1, path
    path.write_text(sorted_styles(text))
    written = cq.importers.importStep(str(path)).solids().vals()
    assert len(written) == len(solids), (path, len(written), len(solids))
    assert all(s.isValid() for s in written), path
    volume = sum(s.Volume() for s in solids)
    assert abs(sum(s.Volume() for s in written) / volume - 1) < 1e-6, path


def sorted_styles(text):
    """Renumber OCCT's colour entities, whose order varies between runs, by what they colour."""
    head, data, tail = re.fullmatch(r"(.*?\nDATA;\n)(.*)(ENDSEC;\nEND-ISO-10303-21;\n)", text, re.S).groups()
    body = {int(i): b for i, b in re.findall(r"^#(\d+) = (.*?);\n", data, re.S | re.M)}
    assert "".join(f"#{i} = {b};\n" for i, b in body.items()) == data
    refs = {i: [int(r) for r in re.findall(r"#(\d+)", b)] for i, b in body.items()}
    style = "MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION"
    roots = [i for i, b in body.items() if b.startswith(style)]
    first = min(roots)
    assert all(r < first for i in body if i < first for r in refs[i])

    def reach(i, seen):
        if i >= first and i not in seen:
            seen[i] = None
            for r in refs[i]:
                reach(r, seen)
        return seen

    key = {i: sorted(r for j in reach(i, {}) for r in refs[j] if r < first) for i in roots}
    assert len({tuple(k) for k in key.values()}) == len(roots)
    order = {}
    for i in sorted(roots, key=key.get):
        reach(i, order)
    assert sorted(order) == [i for i in body if i >= first]
    new = {old: first + k for k, old in enumerate(order)}
    renumber = lambda b: re.sub(r"#(\d+)", lambda m: f"#{new.get(int(m[1]), int(m[1]))}", b)
    data = "".join(f"#{i} = {b};\n" for i, b in body.items() if i < first)
    data += "".join(f"#{new[i]} = {renumber(body[i])};\n" for i in order)
    return head + data + tail
