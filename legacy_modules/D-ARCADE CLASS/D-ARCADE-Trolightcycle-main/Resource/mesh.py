"""OBJ / STL loader for the lightcycle model. Pure Python, no extra packages."""
import math, struct
from OpenGL.GL import *


def read_obj(path):
    verts, tris = [], []
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            p = line.split()
            if not p:
                continue
            if p[0] == "v":
                verts.append(tuple(map(float, p[1:4])))
            elif p[0] == "f":
                idx = [int(s.split("/")[0]) for s in p[1:]]
                idx = [i - 1 if i > 0 else len(verts) + i for i in idx]
                for a, b in zip(idx[1:], idx[2:]):          # fan triangulation
                    tris.append((verts[idx[0]], verts[a], verts[b]))
    return tris


def read_stl(path):
    with open(path, "rb") as f:
        data = f.read()
    if len(data) >= 84 and len(data) == 84 + 50 * struct.unpack_from("<I", data, 80)[0]:  # binary
        out = []
        for off in range(84, len(data), 50):
            v = struct.unpack_from("<9f", data, off + 12)
            out.append((v[0:3], v[3:6], v[6:9]))
        return out
    pts = [tuple(map(float, l.split()[1:4])) for l in data.decode("ascii", "ignore").splitlines()
           if l.strip().startswith("vertex")]
    return list(zip(pts[0::3], pts[1::3], pts[2::3]))


def normal(a, b, c):
    u = [b[i] - a[i] for i in range(3)]
    v = [c[i] - a[i] for i in range(3)]
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    length = math.sqrt(sum(x * x for x in n))
    return tuple(x / length for x in n) if length > 1e-12 else None


class Model:
    """Fits the mesh to `length` units along +X, centred, resting on y=0.
    Expects Y up and the long axis on X. Set yaw=180 if it drives backwards."""

    def __init__(self, path, length=3.2, yaw=0, crease_deg=35):
        tris = (read_stl if path.lower().endswith(".stl") else read_obj)(path)
        if not tris:
            raise ValueError("no triangles in " + path)
        lo = [min(v[i] for t in tris for v in t) for i in range(3)]
        hi = [max(v[i] for t in tris for v in t) for i in range(3)]
        k = length / (hi[0] - lo[0])
        cx, cz = (lo[0] + hi[0]) / 2, (lo[2] + hi[2]) / 2
        c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))

        def fit(v):
            x, y, z = (v[0] - cx) * k, (v[1] - lo[1]) * k, (v[2] - cz) * k
            return (x * c + z * s, y, -x * s + z * c)

        self.tris, edge_faces = [], {}
        for t in tris:
            t = tuple(fit(v) for v in t)
            n = normal(*t)
            if n is None:
                continue
            self.tris.append((t, n))
            keys = [tuple(round(x, 4) for x in v) for v in t]      # weld vertices
            for i in range(3):
                e = tuple(sorted((keys[i], keys[(i + 1) % 3])))
                edge_faces.setdefault(e, []).append(n)
        # glowing lines = sharp creases and open borders of the CAD surface
        limit = math.cos(math.radians(crease_deg))
        self.edges = [e for e, ns in edge_faces.items()
                      if len(ns) == 1 or sum(a * b for a, b in zip(ns[0], ns[1])) < limit]

    def compile(self, color):
        lst = glGenLists(1)
        glNewList(lst, GL_COMPILE)
        glEnable(GL_POLYGON_OFFSET_FILL); glPolygonOffset(1, 1)
        glBegin(GL_TRIANGLES)
        for t, n in self.tris:                                     # baked lighting
            lit = abs(n[0] * .3 + n[1] * .85 + n[2] * .43)
            glColor4f(*(.03 + .13 * lit + ch * .06 * lit for ch in color), 1)
            for v in t:
                glVertex3f(*v)
        glEnd()
        glDisable(GL_POLYGON_OFFSET_FILL)
        glLineWidth(1.8); glColor4f(*color, 1)
        glBegin(GL_LINES)
        for a, b in self.edges:
            glVertex3f(*a); glVertex3f(*b)
        glEnd()
        glEndList()
        return lst
