"""SVG vector geometry backed by Skia PathOps (BSD-3-Clause) and svgelements (MIT).

Clean vector SVGs are parsed directly in millimeters without rasterization.
"""

from dataclasses import dataclass, replace
from io import BytesIO
import math

import numpy as np
import pathops
from svgelements import Arc, Close, CubicBezier, Group, Move, Path, QuadraticBezier, SVG, Shape, Use

from artwork_import import ArtworkError, read_svg_document
from svg_geometry import (
    PolylineSet,
    VectorRegion,
    box_path,
    clip_polylines_to_box,
    clip_polylines_to_region,
    flatten_bezier,
    path_op,
    polygons,
    simplify_path,
    stroke_path,
)


CSS_MM_PER_PIXEL = 25.4 / 96
CURVE_ERROR_MM = 0.025
MAX_VECTOR_POINTS = 40_000
MAX_COMPOUND_POINTS = 8000
MAX_PAINT_OPS = 1000

_LINE_CAPS = {
    "butt": pathops.LineCap.BUTT_CAP,
    "round": pathops.LineCap.ROUND_CAP,
    "square": pathops.LineCap.SQUARE_CAP,
}
_LINE_JOINS = {
    "miter": pathops.LineJoin.MITER_JOIN,
    "round": pathops.LineJoin.ROUND_JOIN,
    "bevel": pathops.LineJoin.BEVEL_JOIN,
}


@dataclass(frozen=True)
class SvgLayer:
    bgr: tuple
    geometry: VectorRegion
    centerline: PolylineSet | None = None


@dataclass(frozen=True)
class SvgArtwork:
    viewport_mm: tuple
    layers: tuple


def _xy(point):
    x, y = float(point.x), float(point.y)
    if not (math.isfinite(x) and math.isfinite(y) and abs(x) <= 1e9 and abs(y) <= 1e9):
        raise ValueError("Tọa độ SVG ngoài giới hạn.")
    return (x, y)


def _circle_step(radius, tolerance):
    # Bound the sagitta under the affine transform by its largest singular value.
    return min(math.pi / 4, 4 * math.asin(math.sqrt(min(1, tolerance / (2 * radius))))) if radius else math.pi / 4


def _consume_budget(budget, count=1):
    budget[0] -= count
    if budget[0] < 0:
        raise ValueError("SVG vượt giới hạn 40.000 điểm đường bao.")


def _extract_subpaths(path, tolerance, budget):
    """Extract exact Skia-ready segments and flattened centerlines from an svgelements Path."""
    subpaths = []
    segments = []
    flat = []
    closed = False

    def append_flat(point):
        _consume_budget(budget, 1)
        if not flat or point != flat[-1]:
            flat.append(point)

    def flush():
        nonlocal segments, flat, closed
        if flat:
            subpaths.append((segments, tuple(flat), closed))
        segments, flat, closed = [], [], False

    for segment in path:
        if isinstance(segment, Move):
            flush()
            start = _xy(segment.end)
            segments.append(("move", start))
            append_flat(start)
        elif isinstance(segment, Close):
            end = _xy(segment.end)
            if not flat:
                segments.append(("move", end))
            elif end != flat[-1]:
                segments.append(("line", end))
            append_flat(end)
            closed = True
            flush()
        else:
            if not flat:
                start = _xy(segment.start)
                segments.append(("move", start))
                append_flat(start)
            if isinstance(segment, CubicBezier):
                pts = [_xy(p) for p in (segment.start, segment.control1, segment.control2, segment.end)]
                segments.append(("cubic", pts[1], pts[2], pts[3]))
                flatten_bezier(pts, tolerance, append_flat)
            elif isinstance(segment, QuadraticBezier):
                pts = [_xy(p) for p in (segment.start, segment.control, segment.end)]
                segments.append(("quad", pts[1], pts[2]))
                flatten_bezier(pts, tolerance, append_flat)
            elif isinstance(segment, Arc):
                end = _xy(segment.end)
                rx, ry = abs(float(segment.rx)), abs(float(segment.ry))
                if rx == 0.0 or ry == 0.0:
                    segments.append(("line", end))
                    append_flat(end)
                else:
                    # Convert SVG elliptical arc to exact cubic curves (<= 45 deg each -> <1e-6*r error).
                    cubic_count = max(1, math.ceil(abs(float(segment.sweep)) / (math.pi / 4)))
                    for cubic in segment.as_cubic_curves(cubic_count):
                        segments.append(("cubic", _xy(cubic.control1), _xy(cubic.control2), _xy(cubic.end)))
                    radius = max(rx, ry)
                    count = max(1, math.ceil(abs(float(segment.sweep)) / _circle_step(radius, tolerance)))
                    if count > budget[0]:
                        raise ValueError("Cung SVG vượt giới hạn chia mẫu.")
                    for index in range(1, count):
                        append_flat(_xy(segment.point(index / count)))
                    append_flat(end)
            else:
                end = _xy(segment.end)
                segments.append(("line", end))
                append_flat(end)
    flush()
    return subpaths


def _build_skia_path(subpaths, *, for_fill, fill_rule="nonzero"):
    sk = pathops.Path()
    sk.fillType = pathops.FillType.EVEN_ODD if fill_rule == "evenodd" else pathops.FillType.WINDING
    has_geometry = False
    for segments, flat, closed in subpaths:
        if for_fill:
            if len(flat) < 3:
                continue
        else:
            if not segments:
                continue
        has_geometry = True
        for op_kind, *pts in segments:
            if op_kind == "move":
                sk.moveTo(pts[0][0], pts[0][1])
            elif op_kind == "line":
                sk.lineTo(pts[0][0], pts[0][1])
            elif op_kind == "quad":
                sk.quadTo(pts[0][0], pts[0][1], pts[1][0], pts[1][1])
            elif op_kind == "cubic":
                sk.cubicTo(pts[0][0], pts[0][1], pts[1][0], pts[1][1], pts[2][0], pts[2][1])
        if for_fill:
            sk.close()
        elif closed:
            sk.close()
        elif len(segments) == 1 and segments[0][0] == "move":
            # Zero-length subpath (single point) renders round/square caps in SVG.
            x, y = segments[0][1]
            sk.lineTo(x, y)
    return sk if has_geometry else None


def _fill(subpaths, fill_rule, conic_tol):
    point_count = sum(len(flat) for _, flat, _ in subpaths if len(flat) >= 3)
    if point_count > MAX_COMPOUND_POINTS:
        raise ValueError("Một fill SVG vượt giới hạn 8.000 điểm.")
    raw = _build_skia_path(subpaths, for_fill=True, fill_rule=fill_rule)
    if raw is None:
        return None
    simplified = simplify_path(raw, conic_tol=conic_tol)
    return simplified if simplified.verbs else None


def _stroke(subpaths, width, cap, join, miter, conic_tol):
    raw = _build_skia_path(subpaths, for_fill=False)
    if raw is None:
        return None, PolylineSet(())
    stroked = stroke_path(raw, width, cap, join, miter, conic_tol=conic_tol)
    axes = tuple(flat for _, flat, _ in subpaths if len(flat) >= 2)
    return (stroked if stroked.verbs else None), PolylineSet(axes)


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
    clip = box_path(0.0, 0.0, *viewport)
    clip_bounds = (0.0, 0.0, *viewport)
    conic_tol_mm = max(error_mm / 4.0, 1e-4)
    layers = []
    budget = [MAX_VECTOR_POINTS]
    for element in _elements(svg):
        fill = _paint_enabled(element, "fill")
        stroke = _paint_enabled(element, "stroke") and float(element.stroke_width) > 0
        if not (fill or stroke):
            continue
        path = Path(element)
        matrix = path.transform
        # SVG matrix(a, b, c, d, e, f): x' = a*x + c*y + e, y' = b*x + d*y + f
        skia_affine = tuple(
            float(n) * mm_per_pixel for n in (matrix.a, matrix.b, matrix.c, matrix.d, matrix.e, matrix.f)
        )
        # PolylineSet.transformed expects (a, c, b, d, e, f)
        poly_affine = (
            skia_affine[0], skia_affine[2], skia_affine[1], skia_affine[3], skia_affine[4], skia_affine[5]
        )
        if not all(map(math.isfinite, skia_affine)):
            raise ValueError("Transform SVG không hữu hạn.")
        linear = np.array([[skia_affine[0], skia_affine[2]], [skia_affine[1], skia_affine[3]]], dtype=np.float64)
        norm = float(np.linalg.norm(linear, ord=2))
        det = skia_affine[0] * skia_affine[3] - skia_affine[2] * skia_affine[1]
        if norm == 0 or abs(det) <= norm ** 2 * 1e-12:
            continue
        tolerance = error_mm / norm
        local_conic_tol = max(tolerance / 4.0, 1e-4)
        subpaths = _extract_subpaths(path, tolerance, budget)
        paint_order = element.values.get("paint-order", "").split()
        order = ("stroke", "fill") if paint_order and paint_order[0] == "stroke" else ("fill", "stroke")
        for kind in order:
            centerline = None
            if kind == "fill" and fill:
                sk_geom = _fill(subpaths, element.values.get("fill-rule", "nonzero"), local_conic_tol)
            elif kind == "stroke" and stroke:
                cap = _LINE_CAPS.get(element.values.get("stroke-linecap"), pathops.LineCap.BUTT_CAP)
                join = _LINE_JOINS.get(element.values.get("stroke-linejoin"), pathops.LineJoin.MITER_JOIN)
                miter = max(1.0, float(element.values.get("stroke-miterlimit", 4)))
                sk_geom, axis = _stroke(subpaths, float(element.stroke_width), cap, join, miter, local_conic_tol)
                if not axis.is_empty:
                    centerline = clip_polylines_to_box(axis.transformed(poly_affine), clip_bounds)
            else:
                continue
            if sk_geom is None or not sk_geom.verbs:
                continue
            transformed = sk_geom.transform(*skia_affine)
            clipped = path_op(
                simplify_path(transformed, conic_tol=conic_tol_mm),
                clip,
                pathops.PathOp.INTERSECTION,
                conic_tol=conic_tol_mm,
            )
            region = VectorRegion(clipped, error_mm=error_mm)
            if not region.is_empty and region.area > 0:
                color = getattr(element, kind)
                layers.append(SvgLayer((color.blue, color.green, color.red), region, centerline))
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
        if right <= left:
            raise ArtworkError("image_empty", "SVG không có bề rộng nhìn thấy.")
        mm_per_pixel = width_mm / (right - left) * width_mm / svg.width
    return _read_layers(svg, mm_per_pixel, error_mm)


def visible_svg_layers(svg):
    """Subtract opaque paint from earlier layers; preserve holes and centerlines."""
    cover = None
    layers = []
    for layer in reversed(svg.layers):
        geometry = layer.geometry if cover is None else layer.geometry.difference(cover)
        if not geometry.is_empty and geometry.area > 0:
            axis = clip_polylines_to_region(layer.centerline, geometry) if layer.centerline is not None else None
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
            rings = [
                np.rint(np.asarray(ring.coords) * resolution - (x, y)).astype(np.int32)
                for ring in (polygon.exterior, *polygon.interiors)
            ]
            cv2.fillPoly(mask, rings, 255)
            image[y:end_y, x:end_x][mask != 0] = (*layer.bgr, 255)
    return image, resolution
