"""What a person means when pointing at a model: the corner or edge close by, or else the
face. No GTK here."""

from __future__ import annotations

import math
from typing import List, Optional, Tuple

from .scene import Hit, Look
from .shapes import Curve, Cut, Edge, Line, Point, Round, Shape, Shapes, Vector, add, dot

CORNER, EDGE = 10, 8  # pixels


def _nearest(look: Look, edge: Edge, x: float, y: float) -> Tuple[float, Vector]:
    """How many pixels away the edge is, and its point there."""
    best = (math.inf, edge.points[0])
    seen = [look.project(p) for p in edge.points]
    for i, ((x1, y1), (x2, y2)) in enumerate(zip(seen, seen[1:])):
        dx, dy = x2 - x1, y2 - y1
        share = max(0., min(1., ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy or 1.)))
        away = math.hypot(x1 + share * dx - x, y1 + share * dy - y)
        if away < best[0]:
            best = away, add(edge.points[i], add(edge.points[i + 1], edge.points[i], -1), share)
    return best


def _remaining(line: Line, cut: Cut) -> Optional[Line]:
    """What the cut leaves of an edge."""
    a, b = (dot(p, cut.normal) - cut.depth for p in line.points)
    if a <= 0 and b <= 0:
        return line
    if a > 0 and b > 0:
        return None
    middle = add(line.start, add(line.end, line.start, -1), a / (a - b))
    return Line(line.start, middle) if b > 0 else Line(middle, line.end)


def place(shapes: Optional[Shapes], model, look: Look, hit: Hit) -> Vector:
    """The point of a model that is meant: its corner, the nearest point of its edge, or the place on
    the face. Without `shapes`, which take a while to find, always the last."""
    shape = under(shapes, None, look, hit) if shapes else None
    if isinstance(shape, Point):
        return shape.at
    if isinstance(shape, (Line, Curve, Round)):
        return _nearest(look, shape, hit.x, hit.y)[1]
    return look.onto(hit.x, hit.y, model.facets[hit.triangle], model.vertices[model.corners[hit.triangle * 3]])


def under(shapes: Shapes, cut: Optional[Cut], look: Look, hit: Hit, faces_only: bool = False) -> Shape:
    model = shapes.model
    if hit.region is None:
        corner = model.vertices[model.corners[hit.triangle * 3]]
        at = look.onto(hit.x, hit.y, model.facets[hit.triangle], corner)
        shape, edges = shapes.surface(hit.triangle, at)
        if cut:
            edges = [e for e in (_remaining(e, cut) if isinstance(e, Line) else e for e in edges) if e]
    else:
        region = cut.regions[hit.region]
        at = look.onto(hit.x, hit.y, cut.normal, region.outlines[0][0])
        shape, edges = cut.surface(region, at), list(region.edges)
    if faces_only:
        return shape
    pixel = look.pixel(at)

    def here(point: Vector, reach: float) -> bool:
        """Not somewhere behind, and not cut away. A face seen from the side is much deeper than it looks."""
        return math.dist(point, at) < 6 * reach * pixel and not (cut and dot(point, cut.normal) > cut.depth + shapes.size * 1e-5)

    corners: List[Tuple[float, Vector]] = []
    for edge in edges:
        if not (isinstance(edge, Round) and edge.whole):
            for end in (edge.points[0], edge.points[-1]):
                if here(end, CORNER):
                    corners.append((math.dist(look.project(end), (hit.x, hit.y)), end))
    if corners and min(corners)[0] < CORNER:
        return Point(min(corners)[1])
    close = [(away, i, point) for i, (away, point) in enumerate(_nearest(look, edge, hit.x, hit.y) for edge in edges)
             if away < EDGE and here(point, EDGE)]
    return edges[min(close)[1]] if close else shape
