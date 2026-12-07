"""SVG polygon geometry for local development with Shapely/GEOS.

The caller controls whether this adapter is available. Importing artwork_import
or the normal raster/PDF/DXF pipeline does not load GEOS.
"""

from dataclasses import dataclass, replace
from io import BytesIO
import math

import numpy as np
from shapely import affinity, get_parts
from shapely.geometry import LineString, Point, box
from shapely.ops import polygonize, unary_union
from svgelements import Arc, Close, CubicBezier, Group, Move, Path, QuadraticBezier, SVG, Shape, Use

from artwork_import import ArtworkError, read_svg_document


CSS_MM_PER_PIXEL = 25.4 / 96
CURVE_ERROR_MM = 0.025
MAX_VECTOR_POINTS = 40_000
MAX_COMPOUND_POINTS = 8000
MAX_PAINT_OPS = 1000


@dataclass(frozen=True)
class SvgLayer:
    bgr: tuple
    geometry: object
    centerline: object = None


@dataclass(frozen=True)
class SvgArtwork:
    viewport_mm: tuple
    layers: tuple


def polygons(geometry):
    if geometry.geom_type == "Polygon":
        if not geometry.is_empty and geometry.area > 0:
            yield geometry
    elif geometry.geom_type in ("MultiPolygon", "GeometryCollection"):
        for part in get_parts(geometry):
            yield from polygons(part)


def _xy(point):
    return (float(point.x), float(point.y))


def _chord_error(point, first, last):
    dx, dy = last[0] - first[0], last[1] - first[1]
    px, py = point[0] - first[0], point[1] - first[1]
    square = dx * dx + dy * dy
    progress = min(1, max(0, (px * dx + py * dy) / square)) if square else 0
    return math.hypot(px - progress * dx, py - progress * dy)


def _flatten_bezier(points, tolerance, append, depth=0):
    if depth >= 2 and all(_chord_error(p, points[0], points[-1]) <= tolerance for p in points[1:-1]):
        append(points[-1])
        return
    if depth == 20:
        raise ValueError("Đường Bézier SVG vượt giới hạn chia mẫu.")
    left, right = [points[0]], [points[-1]]
    while len(points) > 1:
        points = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(points, points[1:])]
        left.append(points[0])
        right.append(points[-1])
    _flatten_bezier(left, tolerance, append, depth + 1)
    _flatten_bezier(right[::-1], tolerance, append, depth + 1)


def _circle_step(radius, tolerance):
    # Bound the sagitta under the affine transform by its largest singular value.
    return min(math.pi / 4, 4 * math.asin(math.sqrt(min(1, tolerance / (2 * radius))))) if radius else math.pi / 4


def _subpaths(path, tolerance, budget):
    result = []
    points = []
    closed = False

    def append(point):
        if not all(math.isfinite(axis) and abs(axis) <= 1e9 for axis in point):
            raise ValueError("Tọa độ SVG ngoài giới hạn.")
        budget[0] -= 1
        if budget[0] < 0:
            raise ValueError("SVG vượt giới hạn 40.000 điểm đường bao.")
        if not points or point != points[-1]:
            points.append(point)

    for segment in path:
        if isinstance(segment, Move):
            if points:
                result.append((points, closed))
            points, closed = [], False
            append(_xy(segment.end))
        elif isinstance(segment, Close):
            append(_xy(segment.end))
            closed = True
            result.append((points, closed))
            points, closed = [], False
        else:
            if not points:
                append(_xy(segment.start))
            if isinstance(segment, CubicBezier):
                _flatten_bezier([_xy(p) for p in (segment.start, segment.control1, segment.control2, segment.end)],
                                tolerance, append)
            elif isinstance(segment, QuadraticBezier):
                _flatten_bezier([_xy(p) for p in (segment.start, segment.control, segment.end)], tolerance, append)
            elif isinstance(segment, Arc):
                radius = max(float(segment.rx), float(segment.ry))
                count = max(1, math.ceil(abs(segment.sweep) / _circle_step(radius, tolerance)))
                if count > budget[0]:
                    raise ValueError("Cung SVG vượt giới hạn chia mẫu.")
                for index in range(1, count):
                    append(_xy(segment.point(index / count)))
                append(_xy(segment.end))
            else:
                append(_xy(segment.end))
    if points:
        result.append((points, closed))
    return result


def _winding_number(points, x, y):
    first, last = points[:-1], points[1:]
    cross = (last[:, 0] - first[:, 0]) * (y - first[:, 1]) - (x - first[:, 0]) * (last[:, 1] - first[:, 1])
    return (np.count_nonzero((first[:, 1] <= y) & (last[:, 1] > y) & (cross > 0))
            - np.count_nonzero((first[:, 1] > y) & (last[:, 1] <= y) & (cross < 0)))


def _fill(subpaths, fill_rule):
    rings = [np.asarray(points if points[0] == points[-1] else [*points, points[0]])
             for points, _ in subpaths if len(points) >= 3]
    count = sum(map(len, rings))
    if count > MAX_COMPOUND_POINTS:
        raise ValueError("Một fill SVG vượt giới hạn 8.000 điểm.")
    if not rings:
        return None
    if len(rings) == 1:
        from shapely.geometry import Polygon

        simple = Polygon(rings[0])
        if simple.is_valid:
            return simple
    # Node all intersections so overlapping and self-intersecting subpaths form
    # faces. Apply the SVG winding rule to each face independently.
    painted = []
    for index, face in enumerate(polygonize(unary_union([LineString(ring) for ring in rings])), 1):
        if index * count > 5_000_000:
            raise ValueError("SVG có quá nhiều mặt giao nhau.")
        point = face.representative_point()
        winding = sum(_winding_number(ring, point.x, point.y) for ring in rings)
        if (winding % 2 if fill_rule == "evenodd" else winding != 0):
            painted.append(face)
    return unary_union(painted)


def _stroke(subpaths, radius, cap, join, miter, tolerance):
    quad_segs = max(2, math.ceil(math.pi / (2 * _circle_step(radius, tolerance))))
    if quad_segs > MAX_COMPOUND_POINTS:
        raise ValueError("Stroke SVG vượt giới hạn chia mẫu.")
    areas, axes = [], []
    for points, closed in subpaths:
        if len(points) == 1 and cap == "round":
            areas.append(Point(points[0]).buffer(radius, quad_segs=quad_segs))
        elif len(points) == 1 and cap == "square":
            x, y = points[0]
            areas.append(box(x - radius, y - radius, x + radius, y + radius))
        elif len(points) >= 2:
            line = LineString(points)
            axes.append(line)
            areas.append(line.buffer(radius, quad_segs=quad_segs, cap_style=cap, join_style=join,
                                     mitre_limit=miter))
    return unary_union(areas), unary_union(axes)


def _paint_enabled(element, kind):
    color = getattr(element, kind)
    opacity = element.values.get(f"{kind}-opacity", "1")
    return color is not None and bool(color.alpha) and float(opacity.rstrip("%")) != 0


def _elements(group):
    for element in group:
        if float(element.values.get("opacity", "1").rstrip("%")) == 0:
            continue
        if isinstance(element, (Group, Use)):
            yield from _elements(element)
        elif isinstance(element, Shape) and element.values.get("visibility") not in ("hidden", "collapse"):
            yield element


def _read_layers(svg, mm_per_pixel, error_mm):
    viewport = (float(svg.width) * mm_per_pixel, float(svg.height) * mm_per_pixel)
    clip = box(0, 0, *viewport)
    layers = []
    budget = [MAX_VECTOR_POINTS]
    for element in _elements(svg):
        fill = _paint_enabled(element, "fill")
        stroke = _paint_enabled(element, "stroke") and float(element.stroke_width) > 0
        if not (fill or stroke):
            continue
        path = Path(element)
        matrix = path.transform
        affine = tuple(float(n) * mm_per_pixel for n in (matrix.a, matrix.c, matrix.b, matrix.d, matrix.e, matrix.f))
        if not all(map(math.isfinite, affine)):
            raise ValueError("Transform SVG không hữu hạn.")
        norm = float(np.linalg.norm(np.reshape(affine[:4], (2, 2)), ord=2))
        if norm == 0 or abs(affine[0] * affine[3] - affine[1] * affine[2]) <= norm ** 2 * 1e-12:
            continue
        tolerance = error_mm / norm
        subpaths = _subpaths(path, tolerance, budget)
        paint_order = element.values.get("paint-order", "").split()
        order = ("stroke", "fill") if paint_order and paint_order[0] == "stroke" else ("fill", "stroke")
        for kind in order:
            centerline = None
            if kind == "fill" and fill:
                geometry = _fill(subpaths, element.values.get("fill-rule", "nonzero"))
            elif kind == "stroke" and stroke:
                cap = {"butt": "flat", "round": "round", "square": "square"}.get(
                    element.values.get("stroke-linecap"), "flat")
                join = {"miter": "mitre", "round": "round", "bevel": "bevel"}.get(
                    element.values.get("stroke-linejoin"), "mitre")
                miter = max(1.0, float(element.values.get("stroke-miterlimit", 4)))
                geometry, axis = _stroke(subpaths, float(element.stroke_width) / 2, cap, join, miter, tolerance)
                if not axis.is_empty:
                    centerline = affinity.affine_transform(axis, affine).intersection(clip)
            else:
                continue
            if geometry is None or geometry.is_empty:
                continue
            geometry = affinity.affine_transform(geometry, affine).intersection(clip)
            if not geometry.is_empty and geometry.area > 0:
                color = getattr(element, kind)
                layers.append(SvgLayer((color.blue, color.green, color.red), geometry, centerline))
                if len(layers) > MAX_PAINT_OPS:
                    raise ValueError("SVG vượt giới hạn 1.000 lớp tô.")
    return SvgArtwork(viewport, tuple(layers))


def read_svg_layers(path, *, width_mm=None, document=None, error_mm=CURVE_ERROR_MM):
    """Read opaque SVG paint layers in order in mm, before visible-layer knockout."""
    data, _, reasons = read_svg_document(path) if document is None else document
    if reasons:
        raise ValueError(f"SVG cần render vì có: {', '.join(reasons)}.")
    svg = SVG.parse(BytesIO(data), reify=False, ppi=96, on_error="raise")
    if not all(math.isfinite(side) and 0 < side <= 1e7 for side in (svg.width, svg.height)):
        raise ValueError("Khổ SVG không hợp lệ.")
    if width_mm is None:
        mm_per_pixel = CSS_MM_PER_PIXEL
    else:
        if not math.isfinite(width_mm) or not 0 < width_mm <= 400:
            raise ValueError("Chiều rộng artwork phải lớn hơn 0 và tối đa 400 mm.")
        probe = _read_layers(svg, width_mm / svg.width, error_mm)
        if not probe.layers:
            raise ArtworkError("image_empty", "SVG không có vùng tô hoặc stroke nhìn thấy.")
        left = min(layer.geometry.bounds[0] for layer in probe.layers)
        right = max(layer.geometry.bounds[2] for layer in probe.layers)
        mm_per_pixel = width_mm / (right - left) * width_mm / svg.width
    return _read_layers(svg, mm_per_pixel, error_mm)


def visible_svg_layers(svg):
    """Subtract opaque paint from earlier layers; preserve holes and centerlines."""
    cover = None
    layers = []
    for layer in reversed(svg.layers):
        geometry = layer.geometry if cover is None else layer.geometry.difference(cover)
        if not geometry.is_empty and geometry.area > 0:
            axis = layer.centerline.intersection(geometry) if layer.centerline is not None else None
            layers.append(replace(layer, geometry=geometry, centerline=axis))
        cover = layer.geometry if cover is None else cover.union(layer.geometry)
    return tuple(reversed(layers))


def svg_preview_pixels(svg):
    """Paint a PNG source preview from geometry without tracing pixels back."""
    import cv2

    resolution = 1100 / max(svg.viewport_mm)
    width, height = (max(1, math.ceil(side * resolution)) for side in svg.viewport_mm)
    image = np.zeros((height, width, 4), np.uint8)
    for layer in svg.layers:
        for polygon in polygons(layer.geometry):
            x1, y1, x2, y2 = polygon.bounds
            x, y = int(x1 * resolution), int(y1 * resolution)
            end_x, end_y = min(width, math.ceil(x2 * resolution) + 1), min(height, math.ceil(y2 * resolution) + 1)
            if x >= end_x or y >= end_y:
                continue
            mask = np.zeros((end_y - y, end_x - x), np.uint8)
            rings = [np.rint(np.asarray(ring.coords) * resolution - (x, y)).astype(np.int32)
                     for ring in (polygon.exterior, *polygon.interiors)]
            cv2.fillPoly(mask, rings, 255)
            image[y:end_y, x:end_x][mask != 0] = (*layer.bgr, 255)
    return image, resolution
