#!/usr/bin/env python3
"""render.py MODEL.stl|.3mf|.obj|PLAN.dxf -o PICTURE.png [--views] [--size 1200]

A clean picture of a model (orthographic, shaded, with its edges drawn) or of a DXF plan.
--views adds front, side and top beside the isometric view."""
import argparse
import sys

import numpy as np


def raster(V, F, N, edges, right, up, size, color, extent=0):
    """One view: a depth buffer over the triangles, then the edges tested against it."""
    toward = np.cross(right, up)
    P = np.c_[V @ right, V @ up, V @ toward]
    lo, hi = P.min(0), P.max(0)
    scale = size * .86 / max(extent or (hi - lo)[:2].max(), 1e-9)
    P[:, :2] = (P[:, :2] - (lo + hi)[:2] / 2) * scale + size / 2
    P[:, 1] = size - P[:, 1]
    depth, image = np.full((size, size), -np.inf), np.full((size, size, 3), 255, np.float32)
    light = right * -.35 + up * .75 + toward * .9
    shade = .52 + .48 * np.clip(N @ (light / np.linalg.norm(light)), 0, 1)
    for f, s, facing in zip(F, shade, N @ toward):
        if facing <= 1e-6:
            continue
        a, b, c = P[f]
        x0, x1 = max(int(min(a[0], b[0], c[0])), 0), min(int(max(a[0], b[0], c[0])) + 2, size)
        y0, y1 = max(int(min(a[1], b[1], c[1])), 0), min(int(max(a[1], b[1], c[1])) + 2, size)
        det = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if x0 >= x1 or y0 >= y1 or abs(det) < 1e-9:
            continue
        x, y = np.arange(x0, x1) + .5, (np.arange(y0, y1) + .5)[:, None]
        u = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / det
        v = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / det
        z = u * a[2] + v * b[2] + (1 - u - v) * c[2]
        view = depth[y0:y1, x0:x1]
        hit = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6) & (z > view)
        view[hit] = z[hit]
        image[y0:y1, x0:x1][hit] = color * s
    slack = (hi[2] - lo[2]) * .004 + 1.5 / scale
    for i, j in edges:
        a, b = P[i], P[j]
        n = max(2, int(np.hypot(*(b - a)[:2]) * 1.5))
        t = np.linspace(0, 1, n)[:, None]
        q = a + (b - a) * t
        for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
            xi, yi = np.clip((q[:, 0] + dx - .5).astype(int), 0, size - 1), np.clip((q[:, 1] + dy - .5).astype(int), 0, size - 1)
            near = np.max([depth[np.clip(yi + oy, 0, size - 1), np.clip(xi + ox, 0, size - 1)] for ox in (-1, 0, 1) for oy in (-1, 0, 1)], 0)
            ok = q[:, 2] >= near - slack
            image[yi[ok], xi[ok]] = (38, 52, 56)
    return image


def render_model(path, out, size, views):
    import trimesh
    from PIL import Image
    mesh = trimesh.load(path, force="mesh")
    if mesh.is_empty or not len(mesh.faces):
        sys.exit(f"render.py: no surface in {path}")
    mesh.merge_vertices()
    sharp = mesh.face_adjacency_edges[mesh.face_adjacency_angles > np.radians(28)]
    V, F, N = np.asarray(mesh.vertices, float), np.asarray(mesh.faces), np.asarray(mesh.face_normals)
    color = np.array([126., 196, 190])
    unit = lambda *v: np.array(v, float) / np.linalg.norm(v)
    iso = (unit(1, 1, 0), unit(-1, 1, 1.9))
    iso = (iso[0], unit(*(iso[1] - iso[0] * (iso[1] @ iso[0]))))

    # the views of a sheet share one scale
    shown = [(unit(1, 0, 0), unit(0, 0, 1)), (unit(0, 1, 0), unit(0, 0, 1)), (unit(1, 0, 0), unit(0, 1, 0)), iso]
    extent = max(np.ptp(V @ axis) for pair in shown for axis in pair) if views else 0

    def one(right, up, s):
        picture = raster(V, F, N, sharp, right, up, s * 2, color, extent)
        return Image.fromarray(np.clip(picture, 0, 255).astype(np.uint8)).resize((s, s), Image.LANCZOS)
    if views:
        half = size // 2
        sheet = Image.new("RGB", (size, size), "white")
        for place, (r, u) in zip(((0, 0), (half, 0), (0, half), (half, half)), shown):
            sheet.paste(one(r, u, half), place)
        sheet.save(out)
    else:
        one(*iso, size).save(out)
    print(f"{out}: {' x '.join(f'{d:.1f}' for d in np.ptp(V, 0))} mm")


def render_plan(path, out, size):
    import ezdxf
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, Configuration
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    document = ezdxf.readfile(path)
    figure = plt.figure(figsize=(size / 100, size / 100))
    axes = figure.add_axes([.04, .04, .92, .92])
    Frontend(RenderContext(document), MatplotlibBackend(axes), config=Configuration(background_policy=BackgroundPolicy.WHITE, lineweight_scaling=2)).draw_layout(document.modelspace(), finalize=True)
    figure.savefig(out, dpi=100, facecolor="white")
    print(out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("model")
    p.add_argument("-o", required=True)
    p.add_argument("--views", action="store_true")
    p.add_argument("--size", type=int, default=1200)
    a = p.parse_args()
    if a.model.lower().endswith(".dxf"):
        render_plan(a.model, a.o, a.size)
    else:
        render_model(a.model, a.o, a.size, a.views)
