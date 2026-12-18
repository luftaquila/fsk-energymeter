"""Helpers shared by the housing generators and validators of the main and wireless products."""

import hashlib
import math
import re
import subprocess
import tempfile
from pathlib import Path

import cadquery as cq
import numpy as np
from OCP.BRepTools import BRepTools

# Downward facets more than 45 degrees from vertical need support or a bridge. The margin
# covers the facet error of a 45 degree cone at 0.1 rad angular tolerance, 0.04 degrees.
STEEP = math.sin(math.radians(45.1))


def fresh(shape):
    """Drop cached triangulations. A finer mesh left by an earlier check would otherwise
    move the bounding box and change the exported STL."""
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
    """Export a single solid and check the file: closed, consistently wound, one body and
    the volume of the solid. Returns the triangles."""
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


def board_step(board, *options):
    """Export the KiCad board with its 3D models to a temporary STEP and import it.
    Returns (name, shape) for each top-level item, as KiCad named them."""
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "board.step"
        path.touch()
        subprocess.run(["kicad-cli", "pcb", "export", "step", "--subst-models", "--force",
                        *options, "-o", str(path), str(board)], check=True)
        text = path.read_text().replace("\n", "")
        items = list(cq.importers.importStep(str(path)).val())
    names = re.findall(r"NEXT_ASSEMBLY_USAGE_OCCURRENCE\('[0-9]+','([^']+)','',\s*#5\s*,\s*#[0-9]+\s*,", text)
    assert len(names) == len(items), (len(names), len(items))
    return list(zip(names, items))
