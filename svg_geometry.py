"""Vector 2D geometry backed by Skia PathOps (BSD-3-Clause) and exact float64 helpers."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable, Iterator, Sequence

import numpy as np
import pathops


AREA_EPS = 1e-9
COORD_EPS = 1e-7
BOUNDARY_EPS = 1e-5
DEFAULT_CONIC_TOL = 1e-3
MAX_FLATTEN_DEPTH = 20

Point2D = tuple[float, float]


def _signed_ring_area(coords: Sequence[Point2D]) -> float:
    if len(coords) < 4:
        return 0.0
    arr = np.asarray(coords, dtype=np.float64)
    x = arr[:, 0]
    y = arr[:, 1]
    return 0.5 * float(np.dot(x[:-1], y[1:]) - np.dot(x[1:], y[:-1]))


def _polyline_length(coords: Sequence[Point2D]) -> float:
    if len(coords) < 2:
        return 0.0
    arr = np.asarray(coords, dtype=np.float64)
    diffs = np.diff(arr, axis=0)
    return float(np.hypot(diffs[:, 0], diffs[:, 1]).sum())


def _ring_bounds(coords: Sequence[Point2D]) -> tuple[float, float, float, float]:
    arr = np.asarray(coords, dtype=np.float64)
    return (
        float(arr[:, 0].min()),
        float(arr[:, 1].min()),
        float(arr[:, 0].max()),
        float(arr[:, 1].max()),
    )


def _close_ring_points(points: Sequence[Point2D], eps: float = 1e-11) -> tuple[Point2D, ...]:
    cleaned: list[Point2D] = []
    for x, y in points:
        pt = (float(x), float(y))
        if not cleaned or (abs(pt[0] - cleaned[-1][0]) > eps or abs(pt[1] - cleaned[-1][1]) > eps):
            cleaned.append(pt)
    while len(cleaned) > 1 and (
        abs(cleaned[0][0] - cleaned[-1][0]) <= eps and abs(cleaned[0][1] - cleaned[-1][1]) <= eps
    ):
        cleaned.pop()
    if len(cleaned) < 3:
        return ()
    cleaned.append(cleaned[0])
    return tuple(cleaned)


class LinearRing:
    """Closed 2D polygonal ring whose last coordinate equals the first."""

    __slots__ = ("coords", "length", "bounds", "signed_area")

    def __init__(self, coords: Sequence[Point2D]):
        closed = _close_ring_points(coords)
        if len(closed) < 4:
            raise ValueError("A linear ring requires at least 3 distinct vertices.")
        self.coords: tuple[Point2D, ...] = closed
        self.length: float = _polyline_length(closed)
        self.bounds: tuple[float, float, float, float] = _ring_bounds(closed)
        self.signed_area: float = _signed_ring_area(closed)

    @property
    def area(self) -> float:
        return abs(self.signed_area)

    def reversed(self) -> "LinearRing":
        return LinearRing(self.coords[::-1])


class VectorPolygon:
    """Single 2D polygon with one exterior ring and zero or more hole rings."""

    __slots__ = ("exterior", "interiors", "area", "length", "bounds")
    geom_type = "Polygon"

    def __init__(self, exterior: LinearRing | Sequence[Point2D], interiors: Sequence[LinearRing | Sequence[Point2D]] = ()):
        ext = exterior if isinstance(exterior, LinearRing) else LinearRing(exterior)
        if ext.signed_area < 0:
            ext = ext.reversed()
        holes = []
        for ring in interiors:
            h = ring if isinstance(ring, LinearRing) else LinearRing(ring)
            if h.signed_area > 0:
                h = h.reversed()
            if h.area > AREA_EPS:
                holes.append(h)
        self.exterior: LinearRing = ext
        self.interiors: tuple[LinearRing, ...] = tuple(holes)
        self.area: float = max(0.0, ext.area - sum(h.area for h in self.interiors))
        self.length: float = ext.length + sum(h.length for h in self.interiors)
        self.bounds: tuple[float, float, float, float] = ext.bounds

    @property
    def is_empty(self) -> bool:
        return self.area <= AREA_EPS

    def to_path(self) -> pathops.Path:
        path = pathops.Path()
        path.fillType = pathops.FillType.WINDING
        _add_ring_to_path(path, self.exterior.coords)
        for hole in self.interiors:
            _add_ring_to_path(path, hole.coords)
        return path

    def covers_point(self, x: float, y: float, eps: float = BOUNDARY_EPS) -> bool:
        minx, miny, maxx, maxy = self.bounds
        if x < minx - eps or x > maxx + eps or y < miny - eps or y > maxy + eps:
            return False
        if point_in_ring(x, y, self.exterior.coords, eps=eps) < 0:
            return False
        for hole in self.interiors:
            if point_in_ring(x, y, hole.coords, eps=eps) > 0:
                return False
        return True

    def contains_point_strict(self, x: float, y: float, eps: float = BOUNDARY_EPS) -> bool:
        minx, miny, maxx, maxy = self.bounds
        if x <= minx - eps or x >= maxx + eps or y <= miny - eps or y >= maxy + eps:
            return False
        if point_in_ring(x, y, self.exterior.coords, eps=eps) <= 0:
            return False
        for hole in self.interiors:
            if point_in_ring(x, y, hole.coords, eps=eps) >= 0:
                return False
        return True

    def representative_point(self) -> Point2D:
        return polygon_representative_point(self)


@dataclass(frozen=True)
class PolylineSet:
    """Collection of open 2D polylines (e.g., stroke centerlines)."""

    lines: tuple[tuple[Point2D, ...], ...]

    @property
    def is_empty(self) -> bool:
        return not self.lines

    @property
    def length(self) -> float:
        return sum(_polyline_length(line) for line in self.lines)

    @property
    def bounds(self) -> tuple[float, float, float, float] | tuple[()]:
        if not self.lines:
            return ()
        pts = np.asarray([pt for line in self.lines for pt in line], dtype=np.float64)
        return (
            float(pts[:, 0].min()),
            float(pts[:, 1].min()),
            float(pts[:, 0].max()),
            float(pts[:, 1].max()),
        )

    def transformed(self, affine: tuple[float, float, float, float, float, float]) -> "PolylineSet":
        a, b, d, e, xoff, yoff = affine
        out = []
        for line in self.lines:
            pts = tuple((a * x + b * y + xoff, d * x + e * y + yoff) for x, y in line)
            if len(pts) >= 2:
                out.append(pts)
        return PolylineSet(tuple(out))


class VectorRegion:
    """Skia PathOps-backed 2D region carrying both exact Path and flattened VectorPolygons."""

    __slots__ = ("path", "error_mm", "_polygons", "_bounds", "_area")

    def __init__(
        self,
        path: pathops.Path,
        *,
        error_mm: float = 0.025,
        polygons_cache: tuple[VectorPolygon, ...] | None = None,
    ):
        self.path: pathops.Path = path
        self.error_mm: float = float(error_mm)
        self._polygons: tuple[VectorPolygon, ...] | None = polygons_cache
        self._bounds: tuple[float, float, float, float] | tuple[()] | None = None
        self._area: float | None = None

    @property
    def polygons(self) -> tuple[VectorPolygon, ...]:
        if self._polygons is None:
            self._polygons = path_to_polygons(self.path, error_mm=self.error_mm)
        return self._polygons

    @property
    def geom_type(self) -> str:
        return "Polygon" if len(self.polygons) == 1 else "MultiPolygon"

    @property
    def is_empty(self) -> bool:
        return not self.polygons

    @property
    def area(self) -> float:
        if self._area is None:
            self._area = sum(poly.area for poly in self.polygons)
        return self._area

    @property
    def bounds(self) -> tuple[float, float, float, float] | tuple[()]:
        if self._bounds is None:
            polys = self.polygons
            if not polys:
                self._bounds = ()
            else:
                self._bounds = (
                    min(p.bounds[0] for p in polys),
                    min(p.bounds[1] for p in polys),
                    max(p.bounds[2] for p in polys),
                    max(p.bounds[3] for p in polys),
                )
        return self._bounds

    def covers_point(self, x: float, y: float, eps: float = BOUNDARY_EPS) -> bool:
        return any(poly.covers_point(x, y, eps=eps) for poly in self.polygons)

    def difference(self, other: "VectorRegion") -> "VectorRegion":
        err = min(self.error_mm, other.error_mm)
        result = path_op(self.path, other.path, pathops.PathOp.DIFFERENCE, conic_tol=max(err / 4, 1e-4))
        return VectorRegion(result, error_mm=err)

    def union(self, other: "VectorRegion") -> "VectorRegion":
        err = min(self.error_mm, other.error_mm)
        result = path_op(self.path, other.path, pathops.PathOp.UNION, conic_tol=max(err / 4, 1e-4))
        return VectorRegion(result, error_mm=err)

    def intersection(self, other: "VectorRegion") -> "VectorRegion":
        err = min(self.error_mm, other.error_mm)
        result = path_op(self.path, other.path, pathops.PathOp.INTERSECTION, conic_tol=max(err / 4, 1e-4))
        return VectorRegion(result, error_mm=err)


def polygons(geometry) -> Iterator[VectorPolygon]:
    """Yield non-empty VectorPolygon parts from a VectorPolygon or VectorRegion."""
    if geometry is None:
        return
    if isinstance(geometry, VectorPolygon):
        if not geometry.is_empty:
            yield geometry
    elif isinstance(geometry, VectorRegion):
        for part in geometry.polygons:
            if not part.is_empty:
                yield part
    elif isinstance(geometry, (list, tuple)):
        for item in geometry:
            yield from polygons(item)


# ---------------------------------------------------------------------------
# Skia PathOps construction, boolean ops, stroke, buffer, and flattening
# ---------------------------------------------------------------------------

def _add_ring_to_path(path: pathops.Path, coords: Sequence[Point2D]) -> None:
    if len(coords) < 3:
        return
    last = coords[-1] == coords[0]
    vertices = coords[:-1] if last else coords
    if len(vertices) < 3:
        return
    x0, y0 = vertices[0]
    path.moveTo(float(x0), float(y0))
    for x, y in vertices[1:]:
        path.lineTo(float(x), float(y))
    path.close()


def box_path(x1: float, y1: float, x2: float, y2: float) -> pathops.Path:
    p = pathops.Path()
    p.fillType = pathops.FillType.WINDING
    p.moveTo(float(x1), float(y1))
    p.lineTo(float(x2), float(y1))
    p.lineTo(float(x2), float(y2))
    p.lineTo(float(x1), float(y2))
    p.close()
    return p


def ring_to_path(coords: Sequence[Point2D]) -> pathops.Path:
    p = pathops.Path()
    p.fillType = pathops.FillType.WINDING
    _add_ring_to_path(p, coords)
    return p


def polygons_to_path(polys: Iterable[VectorPolygon]) -> pathops.Path:
    p = pathops.Path()
    p.fillType = pathops.FillType.WINDING
    for poly in polys:
        _add_ring_to_path(p, poly.exterior.coords)
        for hole in poly.interiors:
            _add_ring_to_path(p, hole.coords)
    return p


def _ensure_no_conics(path: pathops.Path, conic_tol: float = DEFAULT_CONIC_TOL) -> pathops.Path:
    tol = max(float(conic_tol), 1e-4)
    path.convertConicsToQuads(tol)
    return path


def simplify_path(path: pathops.Path, *, conic_tol: float = DEFAULT_CONIC_TOL) -> pathops.Path:
    if not path.verbs:
        return pathops.Path()
    cleaned = pathops.Path(path)
    _ensure_no_conics(cleaned, conic_tol)
    try:
        result = pathops.simplify(cleaned, fix_winding=True)
    except pathops.UnsupportedVerbError:
        result = pathops.simplify(cleaned, fix_winding=False)
        _ensure_no_conics(result, conic_tol)
        result = pathops.simplify(result, fix_winding=True)
    _ensure_no_conics(result, conic_tol)
    return result


def path_op(
    one: pathops.Path,
    two: pathops.Path,
    operator: pathops.PathOp,
    *,
    conic_tol: float = DEFAULT_CONIC_TOL,
) -> pathops.Path:
    empty_one = not one.verbs
    empty_two = not two.verbs
    if operator == pathops.PathOp.INTERSECTION:
        if empty_one or empty_two:
            return pathops.Path()
    elif operator == pathops.PathOp.DIFFERENCE:
        if empty_one:
            return pathops.Path()
        if empty_two:
            return simplify_path(one, conic_tol=conic_tol)
    elif operator == pathops.PathOp.UNION:
        if empty_one and empty_two:
            return pathops.Path()
        if empty_one:
            return simplify_path(two, conic_tol=conic_tol)
        if empty_two:
            return simplify_path(one, conic_tol=conic_tol)
    try:
        result = pathops.op(one, two, operator, fix_winding=True)
    except pathops.UnsupportedVerbError:
        a = _ensure_no_conics(pathops.Path(one), conic_tol)
        b = _ensure_no_conics(pathops.Path(two), conic_tol)
        result = pathops.op(a, b, operator, fix_winding=False)
        _ensure_no_conics(result, conic_tol)
        result = pathops.simplify(result, fix_winding=True)
    _ensure_no_conics(result, conic_tol)
    return result


def union_paths(paths: Sequence[pathops.Path], *, conic_tol: float = DEFAULT_CONIC_TOL) -> pathops.Path:
    non_empty = [p for p in paths if p.verbs]
    if not non_empty:
        return pathops.Path()
    if len(non_empty) == 1:
        return simplify_path(non_empty[0], conic_tol=conic_tol)
    builder = pathops.OpBuilder()
    for p in non_empty:
        builder.add(p, pathops.PathOp.UNION)
    result = builder.resolve()
    _ensure_no_conics(result, conic_tol)
    return simplify_path(result, conic_tol=conic_tol)


def stroke_path(
    path: pathops.Path,
    width: float,
    cap: pathops.LineCap,
    join: pathops.LineJoin,
    miter_limit: float,
    *,
    conic_tol: float = DEFAULT_CONIC_TOL,
) -> pathops.Path:
    if not path.verbs or width <= 0:
        return pathops.Path()
    stroked = pathops.Path(path)
    stroked.stroke(float(width), cap, join, float(max(1.0, miter_limit)))
    _ensure_no_conics(stroked, conic_tol)
    if not stroked.verbs:
        return pathops.Path()
    return simplify_path(stroked, conic_tol=conic_tol)


def buffer_path(path: pathops.Path, radius: float, *, conic_tol: float = DEFAULT_CONIC_TOL) -> pathops.Path:
    """Outward Minkowski offset of a closed area: P union stroke(boundary(P), 2r, ROUND, ROUND)."""
    if not path.verbs:
        return pathops.Path()
    if radius <= 0:
        return simplify_path(path, conic_tol=conic_tol)
    ring_band = stroke_path(
        path,
        2.0 * float(radius),
        pathops.LineCap.ROUND_CAP,
        pathops.LineJoin.ROUND_JOIN,
        4.0,
        conic_tol=conic_tol,
    )
    return path_op(path, ring_band, pathops.PathOp.UNION, conic_tol=conic_tol)


def buffer_polygon(poly: VectorPolygon, radius: float, *, error_mm: float = 0.01) -> VectorRegion:
    src = poly.to_path()
    expanded = buffer_path(src, radius, conic_tol=max(error_mm / 4, 1e-4))
    return VectorRegion(expanded, error_mm=error_mm)


def buffer_ring(ring: LinearRing | Sequence[Point2D], radius: float, *, error_mm: float = 0.003) -> LinearRing:
    coords = ring.coords if isinstance(ring, LinearRing) else _close_ring_points(ring)
    if radius <= 0:
        return ring if isinstance(ring, LinearRing) else LinearRing(coords)
    # Orient positively so PathOp.UNION expands outward cleanly.
    r_obj = ring if isinstance(ring, LinearRing) else LinearRing(coords)
    if r_obj.signed_area < 0:
        r_obj = r_obj.reversed()
    expanded = buffer_path(ring_to_path(r_obj.coords), radius, conic_tol=max(error_mm / 4, 1e-4))
    polys = path_to_polygons(expanded, error_mm=error_mm)
    if not polys:
        return r_obj
    largest = max(polys, key=lambda p: p.exterior.area)
    return largest.exterior


def split_polygon_horizontal(
    poly: VectorPolygon,
    y: float,
    *,
    error_mm: float = 0.025,
) -> tuple[VectorPolygon, ...]:
    """Split a polygon along horizontal line y using exact half-plane intersections."""
    left, top, right, bottom = poly.bounds
    if not (top < y < bottom):
        return (poly,)
    pad = max(1.0, (right - left) * 0.05, (bottom - top) * 0.05)
    src = poly.to_path()
    conic_tol = max(error_mm / 4, 1e-4)
    upper = path_op(src, box_path(left - pad, top - pad, right + pad, y), pathops.PathOp.INTERSECTION, conic_tol=conic_tol)
    lower = path_op(src, box_path(left - pad, y, right + pad, bottom + pad), pathops.PathOp.INTERSECTION, conic_tol=conic_tol)
    parts = [
        *path_to_polygons(upper, error_mm=error_mm),
        *path_to_polygons(lower, error_mm=error_mm),
    ]
    return tuple(p for p in parts if not p.is_empty)


# ---------------------------------------------------------------------------
# Adaptive Bézier flattening and contour -> VectorPolygon hierarchy
# ---------------------------------------------------------------------------

def _chord_error(point: Point2D, first: Point2D, last: Point2D) -> float:
    dx, dy = last[0] - first[0], last[1] - first[1]
    px, py = point[0] - first[0], point[1] - first[1]
    square = dx * dx + dy * dy
    progress = min(1.0, max(0.0, (px * dx + py * dy) / square)) if square else 0.0
    return math.hypot(px - progress * dx, py - progress * dy)


def flatten_bezier(points: Sequence[Point2D], tolerance: float, append, depth: int = 0) -> None:
    if depth >= 2 and all(_chord_error(p, points[0], points[-1]) <= tolerance for p in points[1:-1]):
        append(points[-1])
        return
    if depth >= MAX_FLATTEN_DEPTH:
        append(points[-1])
        return
    left = [points[0]]
    right = [points[-1]]
    cur = list(points)
    while len(cur) > 1:
        cur = [((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5) for a, b in zip(cur, cur[1:])]
        left.append(cur[0])
        right.append(cur[-1])
    flatten_bezier(left, tolerance, append, depth + 1)
    flatten_bezier(right[::-1], tolerance, append, depth + 1)


def _flatten_contour_segments(contour: pathops.Path, error_mm: float, budget: list[int] | None) -> tuple[Point2D, ...]:
    points: list[Point2D] = []

    def append(pt: Point2D) -> None:
        x, y = float(pt[0]), float(pt[1])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError("Tọa độ SVG không hữu hạn.")
        if budget is not None:
            budget[0] -= 1
            if budget[0] < 0:
                raise ValueError("SVG vượt giới hạn điểm đường bao.")
        if not points or (x != points[-1][0] or y != points[-1][1]):
            points.append((x, y))

    start: Point2D | None = None
    current: Point2D | None = None
    for verb, pts in contour.segments:
        if verb == "moveTo":
            pt = (float(pts[0][0]), float(pts[0][1]))
            start = pt
            current = pt
            append(pt)
        elif verb == "lineTo":
            pt = (float(pts[0][0]), float(pts[0][1]))
            current = pt
            append(pt)
        elif verb == "qCurveTo":
            # fontTools / pathops SegmentPen convention:
            # 1) All-off-curve closed quadratic contour has no leading moveTo and ends with None:
            #    implied on-curve points lie halfway between every adjacent pair (wrapping around).
            # 2) Standard qCurveTo has >= 1 off-curve points ending with an on-curve point.
            if pts and pts[-1] is None:
                off = [(float(p[0]), float(p[1])) for p in pts[:-1]]
                if not off:
                    continue
                implied_start = (
                    (off[-1][0] + off[0][0]) * 0.5,
                    (off[-1][1] + off[0][1]) * 0.5,
                )
                start = implied_start
                current = implied_start
                append(implied_start)
                n_off = len(off)
                for idx in range(n_off):
                    ctrl = off[idx]
                    nxt = off[(idx + 1) % n_off]
                    end = ((ctrl[0] + nxt[0]) * 0.5, (ctrl[1] + nxt[1]) * 0.5)
                    flatten_bezier((current, ctrl, end), error_mm, append)
                    current = end
            else:
                assert current is not None
                for idx in range(len(pts) - 1):
                    ctrl = (float(pts[idx][0]), float(pts[idx][1]))
                    if idx < len(pts) - 2:
                        nxt = (float(pts[idx + 1][0]), float(pts[idx + 1][1]))
                        end = ((ctrl[0] + nxt[0]) * 0.5, (ctrl[1] + nxt[1]) * 0.5)
                    else:
                        end = (float(pts[idx + 1][0]), float(pts[idx + 1][1]))
                    flatten_bezier((current, ctrl, end), error_mm, append)
                    current = end
        elif verb == "curveTo":
            assert current is not None
            c1 = (float(pts[0][0]), float(pts[0][1]))
            c2 = (float(pts[1][0]), float(pts[1][1]))
            end = (float(pts[2][0]), float(pts[2][1]))
            flatten_bezier((current, c1, c2, end), error_mm, append)
            current = end
        elif verb == "closePath":
            if start is not None:
                current = start
    return _close_ring_points(points)


def path_to_polygons(
    path: pathops.Path,
    *,
    error_mm: float = 0.025,
    budget: list[int] | None = None,
) -> tuple[VectorPolygon, ...]:
    """Convert a simplified Skia Path into non-overlapping VectorPolygons with holes."""
    if not path.verbs:
        return ()
    working = pathops.Path(path)
    _ensure_no_conics(working, max(error_mm / 4, 1e-4))
    rings: list[LinearRing] = []
    for contour in working.contours:
        coords = _flatten_contour_segments(contour, max(error_mm, 1e-5), budget)
        if len(coords) < 4:
            continue
        ring = LinearRing(coords)
        if ring.area > AREA_EPS:
            rings.append(ring)
    if not rings:
        return ()
    if len(rings) == 1:
        return (VectorPolygon(rings[0]),)
    return _rings_to_polygons(rings)


def _rings_to_polygons(rings: Sequence[LinearRing]) -> tuple[VectorPolygon, ...]:
    """Assign each contour as an exterior or hole by geometric nesting depth."""
    ordered = sorted(rings, key=lambda r: r.area, reverse=True)
    samples = [ring_interior_point(r.coords) for r in ordered]
    parents: list[int | None] = [None] * len(ordered)
    depths: list[int] = [0] * len(ordered)

    for i, ring in enumerate(ordered):
        sx, sy = samples[i]
        # Walk backwards from i-1 to 0 so the first enclosing ring has the smallest area.
        for j in range(i - 1, -1, -1):
            cand = ordered[j]
            minx, miny, maxx, maxy = cand.bounds
            if sx < minx - COORD_EPS or sx > maxx + COORD_EPS or sy < miny - COORD_EPS or sy > maxy + COORD_EPS:
                continue
            if point_in_ring(sx, sy, cand.coords, eps=1e-9) > 0:
                parents[i] = j
                depths[i] = depths[j] + 1
                break

    holes_by_parent: dict[int, list[LinearRing]] = {}
    exteriors: list[int] = []
    for i, depth in enumerate(depths):
        if depth % 2 == 0:
            exteriors.append(i)
            holes_by_parent.setdefault(i, [])
        else:
            parent = parents[i]
            if parent is not None:
                holes_by_parent.setdefault(parent, []).append(ordered[i])

    result = []
    for ext_idx in exteriors:
        poly = VectorPolygon(ordered[ext_idx], tuple(holes_by_parent.get(ext_idx, ())))
        if not poly.is_empty:
            result.append(poly)
    return tuple(result)


# ---------------------------------------------------------------------------
# Exact float64 analytic 2D predicates, clipping, distance, and MBB
# ---------------------------------------------------------------------------

def _point_to_segment_dist_sq(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = bx - ax, by - ay
    seg_sq = dx * dx + dy * dy
    if seg_sq == 0.0:
        return (px - ax) ** 2 + (py - ay) ** 2
    t = ((px - ax) * dx + (py - ay) * dy) / seg_sq
    if t <= 0.0:
        return (px - ax) ** 2 + (py - ay) ** 2
    if t >= 1.0:
        return (px - bx) ** 2 + (py - by) ** 2
    cx, cy = ax + t * dx, ay + t * dy
    return (px - cx) ** 2 + (py - cy) ** 2


def point_in_ring(x: float, y: float, coords: Sequence[Point2D], *, eps: float = 1e-9) -> int:
    """Return +1 if strictly inside, 0 if on boundary (within eps), -1 if outside."""
    eps_sq = eps * eps
    inside = False
    n = len(coords) - 1
    for i in range(n):
        ax, ay = coords[i]
        bx, by = coords[i + 1]
        if _point_to_segment_dist_sq(x, y, ax, ay, bx, by) <= eps_sq:
            return 0
        if (ay > y) != (by > y):
            x_cross = ax + (bx - ax) * (y - ay) / (by - ay)
            if x < x_cross:
                inside = not inside
    return 1 if inside else -1


def _scanline_x_crossings(y: float, coords: Sequence[Point2D]) -> list[float]:
    xs = []
    for i in range(len(coords) - 1):
        ax, ay = coords[i]
        bx, by = coords[i + 1]
        if (ay <= y < by) or (by <= y < ay):
            xs.append(ax + (bx - ax) * (y - ay) / (by - ay))
    xs.sort()
    return xs


def ring_interior_point(coords: Sequence[Point2D]) -> Point2D:
    """Return a point strictly inside a simple closed ring."""
    ys = sorted({pt[1] for pt in coords})
    if len(ys) < 2:
        return coords[0]
    # Try midpoints of horizontal slabs sorted by slab height (largest first).
    slabs = sorted(((ys[i + 1] - ys[i], 0.5 * (ys[i] + ys[i + 1])) for i in range(len(ys) - 1)), reverse=True)
    for _, y in slabs:
        xs = _scanline_x_crossings(y, coords)
        if len(xs) >= 2:
            best_gap = -1.0
            best_x = None
            for k in range(0, len(xs) - 1, 2):
                gap = xs[k + 1] - xs[k]
                if gap > best_gap:
                    best_gap = gap
                    best_x = 0.5 * (xs[k] + xs[k + 1])
            if best_x is not None and best_gap > 0:
                return (best_x, y)
    # Fallback: centroid of vertices
    arr = np.asarray(coords[:-1], dtype=np.float64)
    return (float(arr[:, 0].mean()), float(arr[:, 1].mean()))


def polygon_representative_point(poly: VectorPolygon) -> Point2D:
    """Return a point strictly inside poly.exterior and strictly outside all poly.interiors."""
    ys_set = {pt[1] for pt in poly.exterior.coords}
    for hole in poly.interiors:
        ys_set.update(pt[1] for pt in hole.coords)
    ys = sorted(ys_set)
    slabs = sorted(((ys[i + 1] - ys[i], 0.5 * (ys[i] + ys[i + 1])) for i in range(len(ys) - 1)), reverse=True)
    best_point: Point2D | None = None
    best_span = -1.0
    for _, y in slabs:
        xs = _scanline_x_crossings(y, poly.exterior.coords)
        for hole in poly.interiors:
            xs.extend(_scanline_x_crossings(y, hole.coords))
        xs.sort()
        for k in range(0, len(xs) - 1, 2):
            span = xs[k + 1] - xs[k]
            if span > best_span:
                mx = 0.5 * (xs[k] + xs[k + 1])
                if poly.contains_point_strict(mx, y, eps=1e-11):
                    best_span = span
                    best_point = (mx, y)
        if best_point is not None and best_span > 1e-4:
            return best_point
    if best_point is not None:
        return best_point
    return ring_interior_point(poly.exterior.coords)


def _segment_edge_cut_params(
    ax: float,
    ay: float,
    bx: float,
    by: float,
    cx: float,
    cy: float,
    dx: float,
    dy: float,
    eps: float = 1e-9,
) -> list[float]:
    """Return t in [0, 1] along AB where AB crosses or overlaps CD."""
    rx, ry = bx - ax, by - ay
    sx, sy = dx - cx, dy - cy
    rxs = rx * sy - ry * sx
    qpx, qpy = cx - ax, cy - ay
    qpxr = qpx * ry - qpy * rx
    r_sq = rx * rx + ry * ry
    if r_sq == 0.0:
        return []
    scale = math.sqrt(r_sq)
    if abs(rxs) <= eps * scale * max(1.0, math.hypot(sx, sy)):
        # Parallel or collinear
        if abs(qpxr) <= eps * scale:
            t0 = (qpx * rx + qpy * ry) / r_sq
            t1 = ((dx - ax) * rx + (dy - ay) * ry) / r_sq
            lo, hi = (t0, t1) if t0 <= t1 else (t1, t0)
            cuts = []
            if 0.0 <= lo <= 1.0:
                cuts.append(lo)
            if 0.0 <= hi <= 1.0:
                cuts.append(hi)
            return cuts
        return []
    t = (qpx * sy - qpy * sx) / rxs
    u = qpxr / rxs
    if -eps <= t <= 1.0 + eps and -eps <= u <= 1.0 + eps:
        return [min(1.0, max(0.0, t))]
    return []


def clip_segment_to_polygon(
    a: Point2D,
    b: Point2D,
    poly: VectorPolygon,
    *,
    include_boundary: bool = True,
    eps: float = BOUNDARY_EPS,
) -> list[tuple[Point2D, Point2D]]:
    """Clip 2D segment AB to VectorPolygon (exterior minus holes)."""
    ax, ay = a
    bx, by = b
    if abs(bx - ax) <= 1e-12 and abs(by - ay) <= 1e-12:
        return []
    minx, miny, maxx, maxy = poly.bounds
    if (
        max(ax, bx) < minx - eps
        or min(ax, bx) > maxx + eps
        or max(ay, by) < miny - eps
        or min(ay, by) > maxy + eps
    ):
        return []

    ts = [0.0, 1.0]
    rings = (poly.exterior.coords, *(h.coords for h in poly.interiors))
    for ring in rings:
        for i in range(len(ring) - 1):
            cx, cy = ring[i]
            dx, dy = ring[i + 1]
            if (
                max(ax, bx) < min(cx, dx) - eps
                or min(ax, bx) > max(cx, dx) + eps
                or max(ay, by) < min(cy, dy) - eps
                or min(ay, by) > max(cy, dy) + eps
            ):
                continue
            ts.extend(_segment_edge_cut_params(ax, ay, bx, by, cx, cy, dx, dy))
    ts.sort()
    dedup = [ts[0]]
    for t in ts[1:]:
        if t - dedup[-1] > 1e-10:
            dedup.append(t)

    kept_intervals: list[list[float]] = []
    for t0, t1 in zip(dedup, dedup[1:]):
        tm = 0.5 * (t0 + t1)
        mx = ax + tm * (bx - ax)
        my = ay + tm * (by - ay)
        ok = poly.covers_point(mx, my, eps=eps) if include_boundary else poly.contains_point_strict(mx, my, eps=eps)
        if ok:
            if kept_intervals and abs(t0 - kept_intervals[-1][1]) <= 1e-9:
                kept_intervals[-1][1] = t1
            else:
                kept_intervals.append([t0, t1])

    return [
        ((ax + t0 * (bx - ax), ay + t0 * (by - ay)), (ax + t1 * (bx - ax), ay + t1 * (by - ay)))
        for t0, t1 in kept_intervals
    ]


def _merge_segments_to_polylines(segments: Sequence[tuple[Point2D, Point2D]], eps: float = 1e-7) -> tuple[tuple[Point2D, ...], ...]:
    lines: list[list[Point2D]] = []
    for p0, p1 in segments:
        if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) <= 1e-11:
            continue
        if lines and math.hypot(lines[-1][-1][0] - p0[0], lines[-1][-1][1] - p0[1]) <= eps:
            lines[-1].append(p1)
        else:
            lines.append([p0, p1])
    return tuple(tuple(line) for line in lines if len(line) >= 2)


def clip_polylines_to_region(
    polylines: PolylineSet,
    region_or_poly: VectorRegion | VectorPolygon,
    *,
    include_boundary: bool = True,
    eps: float = BOUNDARY_EPS,
) -> PolylineSet:
    """Clip open polylines to a VectorRegion or VectorPolygon, preserving continuity."""
    if polylines.is_empty:
        return PolylineSet(())
    polys = tuple(polygons(region_or_poly))
    if not polys:
        return PolylineSet(())
    all_lines: list[tuple[Point2D, ...]] = []
    for line in polylines.lines:
        kept_segs: list[tuple[Point2D, Point2D]] = []
        for a, b in zip(line, line[1:]):
            # Collect parametric intervals covered by ANY polygon in the region, then merge.
            ax, ay = a
            bx, by = b
            dx, dy = bx - ax, by - ay
            seg_len_sq = dx * dx + dy * dy
            if seg_len_sq <= 1e-24:
                continue
            intervals: list[tuple[float, float]] = []
            for poly in polys:
                for p0, p1 in clip_segment_to_polygon(a, b, poly, include_boundary=include_boundary, eps=eps):
                    t0 = ((p0[0] - ax) * dx + (p0[1] - ay) * dy) / seg_len_sq
                    t1 = ((p1[0] - ax) * dx + (p1[1] - ay) * dy) / seg_len_sq
                    lo, hi = (t0, t1) if t0 <= t1 else (t1, t0)
                    intervals.append((max(0.0, lo), min(1.0, hi)))
            if not intervals:
                continue
            intervals.sort()
            merged: list[list[float]] = []
            for lo, hi in intervals:
                if merged and lo <= merged[-1][1] + 1e-9:
                    merged[-1][1] = max(merged[-1][1], hi)
                else:
                    merged.append([lo, hi])
            for lo, hi in merged:
                if hi - lo > 1e-11:
                    kept_segs.append(((ax + lo * dx, ay + lo * dy), (ax + hi * dx, ay + hi * dy)))
        all_lines.extend(_merge_segments_to_polylines(kept_segs))
    return PolylineSet(tuple(all_lines))


def clip_polylines_to_box(polylines: PolylineSet, bounds: tuple[float, float, float, float]) -> PolylineSet:
    """Clip open polylines to an axis-aligned rectangle (xmin, ymin, xmax, ymax)."""
    if polylines.is_empty:
        return PolylineSet(())
    xmin, ymin, xmax, ymax = bounds
    box_poly = VectorPolygon(((xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax)))
    return clip_polylines_to_region(polylines, box_poly, include_boundary=True, eps=1e-9)


def viewport_boundary_coverage(region: VectorRegion, width: float, height: float, *, eps: float = 1e-4) -> float:
    """Total length of the viewport rectangle perimeter covered by region."""
    edges = (
        ((0.0, 0.0), (width, 0.0)),
        ((width, 0.0), (width, height)),
        ((width, height), (0.0, height)),
        ((0.0, height), (0.0, 0.0)),
    )
    clipped = clip_polylines_to_region(PolylineSet(edges), region, include_boundary=True, eps=eps)
    return clipped.length


def polygon_intersects_box_boundary(poly: VectorPolygon, width: float, height: float, *, eps: float = 1e-4) -> bool:
    minx, miny, maxx, maxy = poly.bounds
    return minx <= eps or miny <= eps or maxx >= width - eps or maxy >= height - eps


def _segments_overlap_along_first(
    ax: float,
    ay: float,
    bx: float,
    by: float,
    cx: float,
    cy: float,
    dx: float,
    dy: float,
    eps: float,
) -> tuple[float, float] | None:
    """If segment CD runs within eps of segment AB, return the covered [s0, s1] along AB."""
    vx, vy = bx - ax, by - ay
    length = math.hypot(vx, vy)
    if length <= 1e-12:
        return None
    ux, uy = vx / length, vy / length
    # Signed perpendicular distances of C and D to line AB
    d_c = (cx - ax) * (-uy) + (cy - ay) * ux
    d_d = (dx - ax) * (-uy) + (dy - ay) * ux
    if (d_c > eps and d_d > eps) or (d_c < -eps and d_d < -eps):
        return None
    # Restrict u in [0, 1] along CD where |d(u)| <= eps
    dd = d_d - d_c
    u0, u1 = 0.0, 1.0
    if abs(dd) > 1e-12:
        ta = (-eps - d_c) / dd
        tb = (eps - d_c) / dd
        lo, hi = (ta, tb) if ta <= tb else (tb, ta)
        u0 = max(0.0, lo)
        u1 = min(1.0, hi)
        if u1 < u0:
            return None
    px0, py0 = cx + u0 * (dx - cx), cy + u0 * (dy - cy)
    px1, py1 = cx + u1 * (dx - cx), cy + u1 * (dy - cy)
    s0 = (px0 - ax) * ux + (py0 - ay) * uy
    s1 = (px1 - ax) * ux + (py1 - ay) * uy
    lo_s, hi_s = (s0, s1) if s0 <= s1 else (s1, s0)
    lo_s = max(0.0, lo_s)
    hi_s = min(length, hi_s)
    if hi_s - lo_s <= 1e-9:
        return None
    return (lo_s, hi_s)


def shared_boundary_length(poly_a: VectorPolygon, poly_b: VectorPolygon, *, eps: float = 1e-3) -> float:
    """Length of boundary shared (within eps) between two polygons."""
    ax1, ay1, ax2, ay2 = poly_a.bounds
    bx1, by1, bx2, by2 = poly_b.bounds
    if ax2 < bx1 - eps or bx2 < ax1 - eps or ay2 < by1 - eps or by2 < ay1 - eps:
        return 0.0
    edges_a = [
        (ring[i], ring[i + 1])
        for ring in (poly_a.exterior.coords, *(h.coords for h in poly_a.interiors))
        for i in range(len(ring) - 1)
    ]
    edges_b = [
        (ring[i], ring[i + 1], min(ring[i][0], ring[i + 1][0]), min(ring[i][1], ring[i + 1][1]),
         max(ring[i][0], ring[i + 1][0]), max(ring[i][1], ring[i + 1][1]))
        for ring in (poly_b.exterior.coords, *(h.coords for h in poly_b.interiors))
        for i in range(len(ring) - 1)
    ]
    total = 0.0
    for (p1, p2) in edges_a:
        px1, py1 = p1
        px2, py2 = p2
        ex1, ex2 = (px1, px2) if px1 <= px2 else (px2, px1)
        ey1, ey2 = (py1, py2) if py1 <= py2 else (py2, py1)
        if ex2 < bx1 - eps or ex1 > bx2 + eps or ey2 < by1 - eps or ey1 > by2 + eps:
            continue
        intervals = []
        for q1, q2, qx1, qy1, qx2, qy2 in edges_b:
            if ex2 < qx1 - eps or ex1 > qx2 + eps or ey2 < qy1 - eps or ey1 > qy2 + eps:
                continue
            ov = _segments_overlap_along_first(px1, py1, px2, py2, q1[0], q1[1], q2[0], q2[1], eps)
            if ov is not None:
                intervals.append(ov)
        if not intervals:
            continue
        intervals.sort()
        cur_lo, cur_hi = intervals[0]
        for lo, hi in intervals[1:]:
            if lo <= cur_hi + 1e-9:
                cur_hi = max(cur_hi, hi)
            else:
                total += cur_hi - cur_lo
                cur_lo, cur_hi = lo, hi
        total += cur_hi - cur_lo
    return total


def _segments_intersect(a: Point2D, b: Point2D, c: Point2D, d: Point2D) -> bool:
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    o1 = orient(a, b, c)
    o2 = orient(a, b, d)
    o3 = orient(c, d, a)
    o4 = orient(c, d, b)
    if (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0):
        return True
    return False


def ring_to_ring_distance(ring_a: LinearRing | Sequence[Point2D], ring_b: LinearRing | Sequence[Point2D]) -> float:
    """Exact minimum Euclidean distance between two closed polygonal rings."""
    ca = np.asarray(ring_a.coords if isinstance(ring_a, LinearRing) else ring_a, dtype=np.float64)
    cb = np.asarray(ring_b.coords if isinstance(ring_b, LinearRing) else ring_b, dtype=np.float64)
    a1, a2 = ca[:-1], ca[1:]
    b1, b2 = cb[:-1], cb[1:]
    if len(a1) == 0 or len(b1) == 0:
        return math.inf

    # Fast check for intersecting edges
    for i in range(len(a1)):
        p1 = (float(a1[i, 0]), float(a1[i, 1]))
        p2 = (float(a2[i, 0]), float(a2[i, 1]))
        ex1, ex2 = (p1[0], p2[0]) if p1[0] <= p2[0] else (p2[0], p1[0])
        ey1, ey2 = (p1[1], p2[1]) if p1[1] <= p2[1] else (p2[1], p1[1])
        mask = (
            (np.maximum(b1[:, 0], b2[:, 0]) >= ex1)
            & (np.minimum(b1[:, 0], b2[:, 0]) <= ex2)
            & (np.maximum(b1[:, 1], b2[:, 1]) >= ey1)
            & (np.minimum(b1[:, 1], b2[:, 1]) <= ey2)
        )
        for j in np.flatnonzero(mask):
            if _segments_intersect(p1, p2, (float(b1[j, 0]), float(b1[j, 1])), (float(b2[j, 0]), float(b2[j, 1]))):
                return 0.0

    # Vectorized point-to-segment minimum distance in both directions
    def points_to_segments_min_sq(pts: np.ndarray, s1: np.ndarray, s2: np.ndarray) -> float:
        seg = s2 - s1  # (M, 2)
        seg_sq = np.sum(seg * seg, axis=1)  # (M,)
        # Broadcast (N, 1, 2) - (1, M, 2)
        diff = pts[:, None, :] - s1[None, :, :]
        dot = np.sum(diff * seg[None, :, :], axis=2)
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.where(seg_sq[None, :] > 0, dot / seg_sq[None, :], 0.0)
        t = np.clip(t, 0.0, 1.0)
        proj = s1[None, :, :] + t[:, :, None] * seg[None, :, :]
        d_sq = np.sum((pts[:, None, :] - proj) ** 2, axis=2)
        return float(d_sq.min())

    d_sq = min(points_to_segments_min_sq(a1, b1, b2), points_to_segments_min_sq(b1, a1, a2))
    return math.sqrt(max(0.0, d_sq))


def _convex_hull(points: np.ndarray) -> np.ndarray:
    pts = sorted({(float(x), float(y)) for x, y in points})
    if len(pts) <= 2:
        return np.asarray(pts, dtype=np.float64)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return np.asarray(lower[:-1] + upper[:-1], dtype=np.float64)


def minimum_rotated_rectangle(coords: Sequence[Point2D]) -> tuple[float, float, np.ndarray, float]:
    """Return (major, minor, unit_major_axis, rect_area) of the exact min-area bounding box."""
    hull = _convex_hull(np.asarray(coords, dtype=np.float64))
    n = len(hull)
    if n < 2:
        return 0.0, 0.0, np.array([1.0, 0.0], dtype=np.float64), 0.0
    if n == 2:
        vec = hull[1] - hull[0]
        major = float(np.hypot(vec[0], vec[1]))
        axis = vec / major if major else np.array([1.0, 0.0], dtype=np.float64)
        return major, 0.0, axis, 0.0

    best_area = math.inf
    best = (0.0, 0.0, np.array([1.0, 0.0], dtype=np.float64), 0.0)
    edges = np.roll(hull, -1, axis=0) - hull
    norms = np.hypot(edges[:, 0], edges[:, 1])
    for i in range(n):
        length = float(norms[i])
        if length <= 1e-12:
            continue
        ux, uy = edges[i, 0] / length, edges[i, 1] / length
        px, py = -uy, ux
        proj_u = hull[:, 0] * ux + hull[:, 1] * uy
        proj_p = hull[:, 0] * px + hull[:, 1] * py
        span_u = float(proj_u.max() - proj_u.min())
        span_p = float(proj_p.max() - proj_p.min())
        area = span_u * span_p
        if area < best_area:
            best_area = area
            if span_u >= span_p:
                best = (span_u, span_p, np.array([ux, uy], dtype=np.float64), area)
            else:
                best = (span_p, span_u, np.array([px, py], dtype=np.float64), area)
    return best


def hausdorff_distance_rings(ring_a: Sequence[Point2D], ring_b: Sequence[Point2D]) -> float:
    """Symmetric discrete-vertex-to-segment Hausdorff distance between two closed rings."""
    ca = np.asarray(ring_a, dtype=np.float64)
    cb = np.asarray(ring_b, dtype=np.float64)
    if len(ca) >= 2 and not np.allclose(ca[0], ca[-1]):
        ca = np.vstack([ca, ca[0]])
    if len(cb) >= 2 and not np.allclose(cb[0], cb[-1]):
        cb = np.vstack([cb, cb[0]])
    a1, a2 = ca[:-1], ca[1:]
    b1, b2 = cb[:-1], cb[1:]

    def directed(pts: np.ndarray, s1: np.ndarray, s2: np.ndarray) -> float:
        seg = s2 - s1
        seg_sq = np.sum(seg * seg, axis=1)
        diff = pts[:, None, :] - s1[None, :, :]
        dot = np.sum(diff * seg[None, :, :], axis=2)
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.where(seg_sq[None, :] > 0, dot / seg_sq[None, :], 0.0)
        t = np.clip(t, 0.0, 1.0)
        proj = s1[None, :, :] + t[:, :, None] * seg[None, :, :]
        d_sq = np.sum((pts[:, None, :] - proj) ** 2, axis=2)
        return math.sqrt(max(0.0, float(d_sq.min(axis=1).max())))

    # Also evaluate midpoints of segments to catch long chord excursions
    pts_a = np.vstack([a1, 0.5 * (a1 + a2)])
    pts_b = np.vstack([b1, 0.5 * (b1 + b2)])
    return max(directed(pts_a, b1, b2), directed(pts_b, a1, a2))
