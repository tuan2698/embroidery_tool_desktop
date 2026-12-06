"""Export planned embroidery shapes directly to Brother PES files and inspect readback."""

import math
from dataclasses import dataclass, replace
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
from pyembroidery import (
    COLOR_CHANGE,
    COMMAND_MASK,
    END,
    EmbPattern,
    EmbThread,
    JUMP,
    NEEDLE_SET,
    STITCH,
    STOP,
    TRIM,
    read_pes,
    write_pes,
)


UNITS_PER_MM = 10.0
DEFAULT_ROW_STEP_MM = 0.38
DEFAULT_TATAMI_LENGTH_MM = 3.8
DEFAULT_RUN_STEP_MM = 1.9
MAX_STITCH_MM = 6.8
TRIM_THRESHOLD_MM = 1.8
UNDERLAY_GRID_MM = 0.12
UNDERLAY_INSET_MM = 0.8
UNDERLAY_ROW_MM = 2.8
UNDERLAY_TO_COVER_TRAVEL_MM = 35.0


@dataclass(frozen=True)
class StitchSettings:
    spacing_mm: float | None = None
    pull_compensation_mm: float = 0.0
    underlay: bool | None = None
    angle_degrees: float | None = None
    progression: str = "auto"


def _hex_to_rgb_int(color_hex):
    return int(color_hex.lstrip("#"), 16)


def _rotate_points(points, angle_deg):
    rad = math.radians(angle_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    arr = np.asarray(points, dtype=np.float64)
    x = arr[:, 0] * cos_a - arr[:, 1] * sin_a
    y = arr[:, 0] * sin_a + arr[:, 1] * cos_a
    return np.column_stack((x, y))


def _point_in_loops(x, y, loops, *, include_edge=False):
    """Exact even-odd membership test across outer polygon and holes."""
    inside = False
    for loop in loops:
        n = len(loop)
        if n < 3:
            continue
        x1, y1 = loop[-1]
        for i in range(n):
            x2, y2 = loop[i]
            if include_edge and (min(x1, x2) - 1e-7 <= x <= max(x1, x2) + 1e-7
                                 and min(y1, y2) - 1e-7 <= y <= max(y1, y2) + 1e-7
                                 and abs((x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)) <= 1e-7):
                return True
            if (y1 > y) != (y2 > y):
                ix = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                if x < ix:
                    inside = not inside
            x1, y1 = x2, y2
    return inside


def _segment_inside_loops(p0, p1, loops, step_mm=0.45, pull_mm=0):
    dist = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    samples = max(3, math.ceil(dist / step_mm))
    for i in range(1, samples):
        t = i / samples
        x = p0[0] + (p1[0] - p0[0]) * t
        y = p0[1] + (p1[1] - p0[1]) * t
        if pull_mm:
            inside = any(left <= x <= right for left, right in _scanline_intervals(loops, y, pull_mm))
        else:
            inside = _point_in_loops(x, y, loops, include_edge=True)
        if not inside:
            return False
    return True


def _scanline_intervals(loops, y, pull_mm=0):
    """Exact even-odd horizontal scanline intervals across outer contour and holes."""
    xs = []
    for loop in loops:
        n = len(loop)
        if n < 3:
            continue
        for i in range(n):
            x1, y1 = loop[i]
            x2, y2 = loop[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                t = (y - y1) / (y2 - y1)
                xs.append(x1 + t * (x2 - x1))
    xs.sort()
    intervals = []
    for i in range(0, len(xs) - 1, 2):
        a, b = xs[i], xs[i + 1]
        if b - a >= 0.12:
            if pull_mm:
                # Leave at least half of each gap open, including holes and concave notches.
                a -= min(pull_mm, (a - xs[i - 1]) / 4) if i else pull_mm
                b += min(pull_mm, (xs[i + 2] - b) / 4) if i + 2 < len(xs) else pull_mm
            intervals.append((a, b))
    return intervals


def _group_monotone_blocks(rows_with_intervals, max_edge_shift_mm=5.2):
    """Group overlapping scanline intervals into contiguous monotone fill blocks
    without dragging stitches across holes or sharp concave notches."""
    blocks = []
    active = []  # (block_idx, last_x0, last_x1)
    for row_idx, y, intervals in rows_with_intervals:
        next_active = []
        used_active = set()
        used_curr = set()
        candidates = []
        for ai, (blk_id, ax0, ax1) in enumerate(active):
            for ci, (cx0, cx1) in enumerate(intervals):
                overlap = min(ax1, cx1) - max(ax0, cx0)
                if overlap > 0.08 and abs(cx0 - ax0) <= max_edge_shift_mm and abs(cx1 - ax1) <= max_edge_shift_mm:
                    candidates.append((overlap, ai, ci))
        candidates.sort(reverse=True)
        for _, ai, ci in candidates:
            if ai in used_active or ci in used_curr:
                continue
            used_active.add(ai)
            used_curr.add(ci)
            blk_id = active[ai][0]
            cx0, cx1 = intervals[ci]
            blocks[blk_id].append((row_idx, y, cx0, cx1))
            next_active.append((blk_id, cx0, cx1))
        for ci, (cx0, cx1) in enumerate(intervals):
            if ci in used_curr:
                continue
            blk_id = len(blocks)
            blocks.append([(row_idx, y, cx0, cx1)])
            next_active.append((blk_id, cx0, cx1))
        active = next_active
    return blocks


def _subdivide_segment(a, b, max_step_mm):
    dist = math.hypot(b[0] - a[0], b[1] - a[1])
    if dist <= max_step_mm or dist < 1e-6:
        return [b]
    steps = max(1, math.ceil(dist / max_step_mm))
    return [(a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps)
            for i in range(1, steps + 1)]


def _chain_blocks_inside_polygon(raw_paths_rot, loops, max_travel_mm=4.0, allow_reverse=True,
                                 pull_mm=0, ordered=False):
    """Connect adjacent fill blocks only over short interior bridges (<=4 mm)
    strictly inside the polygon so no visible long diagonal travel lines cross finished fills."""
    if len(raw_paths_rot) <= 1:
        return raw_paths_rot
    remaining = [list(p) for p in raw_paths_rot if len(p) >= 2]
    if not remaining:
        return []
    merged = [remaining.pop(0)]
    while remaining:
        end_pt = merged[-1][-1]
        best_idx = None
        best_rev = False
        best_dist = float("inf")
        best_inside = False
        for idx, cand in enumerate(remaining[:1] if ordered else remaining):
            orientations = ((False, cand[0]), (True, cand[-1])) if allow_reverse else ((False, cand[0]),)
            for rev, start_pt in orientations:
                d = math.hypot(start_pt[0] - end_pt[0], start_pt[1] - end_pt[1])
                inside = d <= max_travel_mm and _segment_inside_loops(end_pt, start_pt, loops, pull_mm=pull_mm)
                if (inside and not best_inside) or (inside == best_inside and d < best_dist):
                    best_idx, best_rev, best_dist, best_inside = idx, rev, d, inside
        nxt = remaining.pop(best_idx)
        if best_rev:
            nxt.reverse()
        if best_inside:
            merged[-1].extend(_subdivide_segment(end_pt, nxt[0], 2.5))
            merged[-1].extend(nxt[1:])
        else:
            merged.append(nxt)
    return merged


def _aligned_scanlines(y_min, y_max, row_step_mm):
    """Align scanlines to a global grid right up to 0.05 mm inside the polygon envelope."""
    k_start = math.ceil((y_min + 0.05) / row_step_mm)
    k_end = math.floor((y_max - 0.05) / row_step_mm)
    if k_end >= k_start:
        return np.arange(k_start, k_end + 1, dtype=np.float64) * row_step_mm
    return np.array([(y_min + y_max) / 2.0], dtype=np.float64)


def _tatami_blocks_mm(outline, holes, angle_deg, row_step_mm=DEFAULT_ROW_STEP_MM,
                      stitch_len_mm=DEFAULT_TATAMI_LENGTH_MM, *, underlay=False, pull_mm=0, protect_turns=False,
                      progression="auto"):
    loops = [_rotate_points(outline, -angle_deg)]
    for hole in holes:
        if len(hole) >= 3:
            loops.append(_rotate_points(hole, -angle_deg))
    all_y = loops[0][:, 1]
    y_min, y_max = float(all_y.min()), float(all_y.max())
    if y_max - y_min < 0.10:
        return []
    ys = _aligned_scanlines(y_min, y_max, row_step_mm)
    ordered = progression != "auto"
    normal = -math.sin(math.radians(angle_deg)) if progression == "left_to_right" else math.cos(math.radians(angle_deg))
    if ordered and normal < -1e-7:
        ys = ys[::-1]
    rows = []
    for row_idx, y in enumerate(ys):
        intervals = _scanline_intervals(loops, float(y), pull_mm)
        if intervals:
            rows.append((row_idx, float(y), intervals))
    if not rows:
        # A narrow shape may intersect the preset grid only near a tip.
        y = (y_min + y_max) / 2.0
        intervals = _scanline_intervals(loops, y, pull_mm)
        if intervals:
            rows.append((0, y, intervals))
    blocks = _group_monotone_blocks(rows)
    raw_paths = []
    for block in blocks:
        pts_rot = []
        for idx_in_block, (row_idx, y, x0, x1) in enumerate(block):
            if underlay:
                # Keep turning points clear of the inset contour when linking rows.
                margin = min(0.16, (x1 - x0) * 0.25)
                x0, x1 = x0 + margin, x1 - margin
            phase = (row_idx % 4) * (stitch_len_mm / 4.0)
            stops = [x0]
            first_grid = math.ceil((x0 - phase) / stitch_len_mm) * stitch_len_mm + phase
            x = first_grid
            while x < x1 - 0.35:
                if x > x0 + 0.35:
                    stops.append(x)
                x += stitch_len_mm
            stops.append(x1)
            if idx_in_block % 2 == 1:
                stops.reverse()
            first_pt = (stops[0], y)
            if (pts_rot and (underlay or protect_turns) and
                    not _segment_inside_loops(pts_rot[-1], first_pt, loops, step_mm=0.25, pull_mm=pull_mm)):
                if len(pts_rot) >= 2:
                    raw_paths.append(pts_rot)
                pts_rot = []
            if pts_rot:
                pts_rot.extend(_subdivide_segment(pts_rot[-1], first_pt, stitch_len_mm))
            else:
                pts_rot.append(first_pt)
            for sx in stops[1:]:
                pts_rot.append((sx, y))
        if len(pts_rot) >= 2:
            raw_paths.append(pts_rot)
    chained = _chain_blocks_inside_polygon(raw_paths, loops, pull_mm=pull_mm,
                                            allow_reverse=not ordered, ordered=ordered)
    return [_rotate_points(p, angle_deg) for p in chained]


def _tatami_underlay_paths(shape, force=False):
    outline = np.asarray(shape.outline, np.float32)
    holes = [np.asarray(hole, np.float32) for hole in shape.holes if len(hole) >= 3]
    area = cv2.contourArea(outline) - sum(cv2.contourArea(hole) for hole in holes)
    if not force and (area < 65 or np.ptp(outline, axis=0).min() < 5):
        return []

    # The distance field insets the perimeter and all cut-outs by the same amount.
    grid = UNDERLAY_GRID_MM
    origin = outline.min(axis=0) - 2 * grid

    def pixels(loop):
        return np.rint((loop - origin) / grid).astype(np.int32)

    outer = pixels(outline)
    width, height = outer.max(axis=0) + 3
    mask = np.zeros((height, width), np.uint8)
    cv2.fillPoly(mask, [outer], 1)
    for hole in holes:
        cv2.fillPoly(mask, [pixels(hole)], 0)
    distance = cv2.distanceTransform(mask, cv2.DIST_L2, cv2.DIST_MASK_PRECISE) * grid
    if not force and np.count_nonzero(distance >= 2.5) * grid ** 2 < 20:
        return []
    inset = (distance >= UNDERLAY_INSET_MM + grid).astype(np.uint8)
    contours, hierarchy = cv2.findContours(inset, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return []
    loops = [cv2.approxPolyDP(contour, 1, True).reshape(-1, 2) * grid + origin
             for contour in contours]
    inner = {}
    for index, link in enumerate(hierarchy[0]):
        if link[3] >= 0:
            inner.setdefault(int(link[3]), []).append(loops[index])
    paths = []
    for index, link in enumerate(hierarchy[0]):
        if link[3] == -1 and cv2.contourArea(contours[index]) * grid ** 2 >= 5:
            paths.extend(_tatami_blocks_mm(loops[index], inner.get(index, ()), shape.angle + 90,
                                           row_step_mm=UNDERLAY_ROW_MM, stitch_len_mm=3.2,
                                           underlay=True))
    return paths


def _satin_region_blocks_mm(outline, holes, angle_deg, row_step_mm=DEFAULT_ROW_STEP_MM, *,
                            underlay=None, pull_mm=0, protect_turns=False, progression="auto"):
    loops = [_rotate_points(outline, -angle_deg)]
    for hole in holes:
        if len(hole) >= 3:
            loops.append(_rotate_points(hole, -angle_deg))
    all_y = loops[0][:, 1]
    y_min, y_max = float(all_y.min()), float(all_y.max())
    if y_max - y_min < 0.10:
        return []
    ys = _aligned_scanlines(y_min, y_max, row_step_mm)
    normal = -math.sin(math.radians(angle_deg)) if progression == "left_to_right" else math.cos(math.radians(angle_deg))
    if progression != "auto" and normal < -1e-7:
        ys = ys[::-1]
    rows = []
    for row_idx, y in enumerate(ys):
        intervals = _scanline_intervals(loops, float(y))
        if intervals:
            rows.append((row_idx, float(y), intervals))
    if not rows and protect_turns:
        y = (y_min + y_max) / 2.0
        rows.append((0, y, _scanline_intervals(loops, y)))
    cover_edges = {}
    if pull_mm:
        # Keep the center-run underlay based on the original (uncompensated) geometry.
        cover_edges = {(row, a, b): (left, right)
                       for row, y, intervals in rows
                       for (a, b), (left, right) in zip(intervals, _scanline_intervals(loops, y, pull_mm))}
    blocks = _group_monotone_blocks(rows)
    raw_paths = []
    for block in blocks:
        pts_rot = []
        if underlay is not False and len(block) >= (2 if underlay else 4):
            centerline = [(0.5 * (x0 + x1), y) for _, y, x0, x1 in block[::-1]]
            prev = centerline[0]
            pts_rot.append(prev)
            for nxt in centerline[1:]:
                if math.hypot(nxt[0] - prev[0], nxt[1] - prev[1]) >= 1.6:
                    if protect_turns and not _segment_inside_loops(prev, nxt, loops, step_mm=0.25):
                        if len(pts_rot) >= 2:
                            raw_paths.append(pts_rot)
                        pts_rot = [nxt]
                    else:
                        pts_rot.extend(_subdivide_segment(prev, nxt, 2.2))
                    prev = nxt
            if prev != centerline[-1] and (not protect_turns
                    or _segment_inside_loops(prev, centerline[-1], loops, step_mm=0.25)):
                pts_rot.extend(_subdivide_segment(prev, centerline[-1], 2.2))
        for row, y, x0, x1 in block:
            if pull_mm:
                x0, x1 = cover_edges[(row, x0, x1)]
            left = (x0, y)
            right = (x1, y)
            if (pts_rot and protect_turns
                    and not _segment_inside_loops(pts_rot[-1], left, loops, step_mm=0.25, pull_mm=pull_mm)):
                if len(pts_rot) >= 2:
                    raw_paths.append(pts_rot)
                pts_rot = []
            if pts_rot:
                pts_rot.extend(_subdivide_segment(pts_rot[-1], left, MAX_STITCH_MM))
            else:
                pts_rot.append(left)
            pts_rot.extend(_subdivide_segment(left, right, MAX_STITCH_MM))
        if len(pts_rot) >= 2:
            raw_paths.append(pts_rot)
    # Preserve underlay-before-cover orientation on structured satin blocks.
    chained = _chain_blocks_inside_polygon(raw_paths, loops, allow_reverse=False, pull_mm=pull_mm,
                                            ordered=progression != "auto")
    return [_rotate_points(p, angle_deg) for p in chained]


def _run_path_mm(outline, step_mm=DEFAULT_RUN_STEP_MM):
    arr = np.asarray(outline, dtype=np.float64)
    if len(arr) < 2:
        return []
    out = [tuple(arr[0])]
    for nxt in arr[1:]:
        out.extend(_subdivide_segment(out[-1], tuple(nxt), step_mm))
    return [np.asarray(out, dtype=np.float64)]


def _needle_path_mm(needle_path):
    arr = np.asarray(needle_path, dtype=np.float64)
    if len(arr) < 2:
        return []
    out = [tuple(arr[0])]
    for nxt in arr[1:]:
        out.extend(_subdivide_segment(out[-1], tuple(nxt), MAX_STITCH_MM))
    return [np.asarray(out, dtype=np.float64)]


def _shape_stitch_paths(shape, tatami_row_spacing_mm, settings=None):
    if shape.needle_path and settings is None:
        return _needle_path_mm(shape.needle_path)
    edited = settings is not None
    settings = settings or StitchSettings()
    if shape.stitch == "RUN":
        return _run_path_mm(shape.outline, settings.spacing_mm or DEFAULT_RUN_STEP_MM)
    angle = settings.angle_degrees
    if angle is None and settings.progression != "auto":
        angle = 90 if settings.progression == "left_to_right" else 0
    if angle is not None:
        shape = replace(shape, angle=angle)
    pull = settings.pull_compensation_mm
    if shape.stitch == "SATIN":
        default_spacing = 0.40 if shape.needle_path else DEFAULT_ROW_STEP_MM
        return _satin_region_blocks_mm(shape.outline, shape.holes, shape.angle,
                                       settings.spacing_mm or default_spacing,
                                       underlay=settings.underlay, pull_mm=pull, protect_turns=edited,
                                       progression=settings.progression)
    cover = _tatami_blocks_mm(shape.outline, shape.holes, shape.angle,
                             row_step_mm=settings.spacing_mm or tatami_row_spacing_mm,
                             pull_mm=pull, protect_turns=True, progression=settings.progression)
    if not cover or settings.underlay is False:
        return cover
    underlay = _tatami_underlay_paths(shape, force=settings.underlay is True)
    if not underlay and settings.underlay is True:
        underlay = _tatami_blocks_mm(shape.outline, shape.holes, shape.angle + 90,
                                     row_step_mm=UNDERLAY_ROW_MM, stitch_len_mm=3.2, underlay=True)
    if not underlay:
        return cover
    if math.dist(underlay[0][0], cover[0][0]) < math.dist(underlay[-1][-1], cover[0][0]):
        underlay = [path[::-1] for path in reversed(underlay)]
    loops = [shape.outline, *shape.holes]
    underlay = _chain_blocks_inside_polygon(underlay, loops, max_travel_mm=6, allow_reverse=False, ordered=True)
    end, start = underlay[-1][-1], cover[0][0]
    # A running connection between layers is hidden by the cover, provided it never leaves the fill.
    if (math.dist(end, start) <= UNDERLAY_TO_COVER_TRAVEL_MM
            and _segment_inside_loops(end, start, loops, step_mm=UNDERLAY_GRID_MM)):
        join = _subdivide_segment(end, start, 2.5)
        return underlay[:-1] + [[*underlay[-1], *join, *cover[0][1:]]] + cover[1:]
    return underlay + cover


def _emit_stitch(pattern, last_emitted, x, y):
    """Emit a STITCH only when coordinates move, preventing zero-length duplicate STITCH commands."""
    pt = (int(x), int(y))
    if last_emitted is not None and pt == last_emitted:
        return last_emitted
    pattern.add_stitch_absolute(STITCH, pt[0], pt[1])
    return pt


def _add_lock_stitches(pattern, last_emitted, start_xy, next_xy):
    """Add non-degenerate (>=0.30 mm) tie-in/tie-off lock stitches without zero-length duplicates."""
    sx, sy = start_xy
    nx, ny = next_xy
    dx, dy = nx - sx, ny - sy
    dist = math.hypot(dx, dy)
    if dist < 5.0:  # < 0.50 mm end segment: skip lock to avoid micro-stitch clutter
        return last_emitted
    step = max(3.0, min(4.0, 0.35 * dist))  # 0.30–0.40 mm in 0.1 mm PES units
    lx = round(sx + dx / dist * step)
    ly = round(sy + dy / dist * step)
    if (lx, ly) == (sx, sy) or math.hypot(lx - sx, ly - sy) < 2.8:
        return last_emitted
    last_emitted = _emit_stitch(pattern, last_emitted, lx, ly)
    last_emitted = _emit_stitch(pattern, last_emitted, sx, sy)
    return last_emitted


def _chain_run_paths(paths):
    """Order disconnected same-color RUN paths by nearest endpoint (allowing reversal)
    and weld touching endpoints (<=0.5 mm) into continuous paths."""
    if len(paths) <= 1:
        return paths
    remaining = [np.asarray(p, dtype=np.float64) for p in paths if len(p) >= 2]
    if not remaining:
        return []
    chained = [remaining.pop(0)]
    while remaining:
        end_pt = chained[-1][-1]
        best_i, best_rev, best_d = 0, False, float("inf")
        for idx, cand in enumerate(remaining):
            d0 = math.hypot(cand[0, 0] - end_pt[0], cand[0, 1] - end_pt[1])
            d1 = math.hypot(cand[-1, 0] - end_pt[0], cand[-1, 1] - end_pt[1])
            if d0 < best_d:
                best_i, best_rev, best_d = idx, False, d0
            if d1 < best_d:
                best_i, best_rev, best_d = idx, True, d1
        nxt = remaining.pop(best_i)
        if best_rev:
            nxt = nxt[::-1]
        if best_d <= 0.50:
            chained[-1] = np.vstack((chained[-1], nxt[1:] if best_d < 0.05 else nxt))
        else:
            chained.append(nxt)
    return chained


class EmptyTatamiRegion(ValueError):
    def __init__(self, region):
        super().__init__(f"Vùng Tatami {region} không có mũi hợp lệ trong lưới PES.")
        self.region = region


class EmptyEditedRegion(ValueError):
    def __init__(self, region):
        super().__init__(f"Vùng {region} không có mũi hợp lệ với thông số đã chỉnh.")
        self.region = region


def build_pes_pattern(shapes, *, tatami_row_spacing_mm=DEFAULT_ROW_STEP_MM, require_tatami_stitches=False,
                      region_settings=None):
    """Build a Brother PES v6 EmbPattern directly from planned Shapes."""
    pattern = EmbPattern()
    current_color = None
    last_xy = None
    last_emitted = None
    region_settings = region_settings or {}

    selected = {region: settings.progression for region, settings in region_settings.items()
                if settings.progression != "auto"}
    if selected:
        parts = {region: [] for region in selected}
        for shape in shapes:
            if shape.region in parts:
                parts[shape.region].append(shape)
        ordered_parts = {}
        for region, group in parts.items():
            axis = 0 if selected[region] == "left_to_right" else 1
            ordered_parts[region] = iter(sorted(group, key=lambda shape: min(point[axis] for point in shape.outline)))
        shapes = [next(ordered_parts[shape.region]) if shape.region in ordered_parts else shape for shape in shapes]

    # Pre-collect contiguous RUN groups of the same color so endpoints chain smoothly.
    grouped_entries = []
    i = 0
    while i < len(shapes):
        shape = shapes[i]
        if not shape.needle_path and shape.stitch == "RUN":
            run_paths = []
            color = shape.color
            while i < len(shapes) and not shapes[i].needle_path and shapes[i].stitch == "RUN" and shapes[i].color == color:
                run_paths.extend(_shape_stitch_paths(shapes[i], tatami_row_spacing_mm, region_settings.get(shapes[i].region)))
                i += 1
            grouped_entries.append((color, _chain_run_paths(run_paths), None))
        else:
            paths = _shape_stitch_paths(shape, tatami_row_spacing_mm, region_settings.get(shape.region))
            grouped_entries.append((shape.color, paths, shape))
            i += 1

    max_units = MAX_STITCH_MM * UNITS_PER_MM
    for color, paths, shape in grouped_entries:
        stitch_paths = []
        for path in paths:
            raw_pts = np.rint(np.asarray(path, dtype=np.float64) * UNITS_PER_MM).astype(int)
            # Collapse consecutive duplicate integer PES coordinates before emission.
            pts = []
            for x, y in raw_pts:
                pt = (int(x), int(y))
                if not pts or pt != pts[-1]:
                    pts.append(pt)
            if len(pts) >= 2:
                stitch_paths.append(pts)

        if not stitch_paths:
            if shape is not None and shape.region in region_settings:
                raise EmptyEditedRegion(shape.region)
            if require_tatami_stitches and shape is not None and shape.stitch == "TATAMI":
                raise EmptyTatamiRegion(shape.region)
            continue
        if current_color is None:
            pattern.add_thread(EmbThread(_hex_to_rgb_int(color)))
            current_color = color
        elif color != current_color:
            if last_xy is not None:
                pattern.add_command(TRIM)
            pattern.add_command(COLOR_CHANGE)
            pattern.add_thread(EmbThread(_hex_to_rgb_int(color)))
            current_color = color
            last_xy = None
            last_emitted = None

        for pts in stitch_paths:
            start_xy = pts[0]
            if last_xy is not None:
                jump_mm = math.hypot(start_xy[0] - last_xy[0], start_xy[1] - last_xy[1]) / UNITS_PER_MM
                if jump_mm > TRIM_THRESHOLD_MM:
                    pattern.add_command(TRIM)
                    pattern.add_stitch_absolute(JUMP, start_xy[0], start_xy[1])
                    last_emitted = None
                elif jump_mm > 0.25:
                    pattern.add_stitch_absolute(JUMP, start_xy[0], start_xy[1])
                    last_emitted = None
            else:
                pattern.add_stitch_absolute(JUMP, start_xy[0], start_xy[1])
                last_emitted = None

            last_emitted = _emit_stitch(pattern, last_emitted, start_xy[0], start_xy[1])
            last_emitted = _add_lock_stitches(pattern, last_emitted, start_xy, pts[1])
            prev = start_xy
            for xi, yi in pts[1:]:
                if (xi, yi) == prev:
                    continue
                dist_u = math.hypot(xi - prev[0], yi - prev[1])
                if dist_u > max_units:
                    steps = math.ceil(dist_u / max_units)
                    for step_idx in range(1, steps + 1):
                        sx = round(prev[0] + (xi - prev[0]) * step_idx / steps)
                        sy = round(prev[1] + (yi - prev[1]) * step_idx / steps)
                        last_emitted = _emit_stitch(pattern, last_emitted, sx, sy)
                else:
                    last_emitted = _emit_stitch(pattern, last_emitted, xi, yi)
                prev = (xi, yi)
            last_emitted = _add_lock_stitches(pattern, last_emitted, prev, pts[-2])
            last_xy = prev

    pattern.add_command(END)
    return pattern


def export_pes(shapes, output_path, *, require_stitches=False, tatami_row_spacing_mm=DEFAULT_ROW_STEP_MM,
               region_settings=None):
    """Write planned shapes to a Brother PES v6 file (preserving exact 24-bit RGB threads)."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pattern = build_pes_pattern(shapes, tatami_row_spacing_mm=tatami_row_spacing_mm,
                                require_tatami_stitches=require_stitches, region_settings=region_settings)
    if require_stitches and not any(command & COMMAND_MASK == STITCH for _, _, command in pattern.stitches):
        raise ValueError("Mẫu không có mũi thêu để xuất.")
    encoded = BytesIO()
    write_pes(pattern, encoded, {"version": 6})
    with encoded.getbuffer() as data:
        _preserve_short_pec_jumps(data)
        output_path.write_bytes(data)
    return output_path


def _preserve_short_pec_jumps(data):
    # pyembroidery 1.5.1 marks every move after the first as trim+jump.
    # Change only short moves in the PEC payload. Both original and new commands
    # use the same four bytes, so the PES sections and graphic offsets stay valid.
    pec = int.from_bytes(data[8:12], "little")
    block = pec + 512
    cursor = block + 16
    end = block + int.from_bytes(data[block + 2:block + 5], "little")
    if bytes(data[:8]) != b"#PES0060" or bytes(data[block + 5:block + 8]) != b"\x31\xff\xf0" or end > len(data):
        raise ValueError("Không đọc được khối lệnh PEC trong file PES vừa tạo.")
    while cursor < end:
        if data[cursor] == 0xFF:
            break
        if data[cursor] == 0xFE and data[cursor + 1] == 0xB0:
            cursor += 3
            continue
        x = cursor
        y = x + (2 if data[x] & 0x80 else 1)
        cursor = y + (2 if data[y] & 0x80 else 1)
        if data[x] & 0xA0 == 0xA0 and data[y] & 0xA0 == 0xA0:
            dx = ((data[x] & 0xF) << 8) | data[x + 1]
            dy = ((data[y] & 0xF) << 8) | data[y + 1]
            dx = dx - 4096 if dx >= 2048 else dx
            dy = dy - 4096 if dy >= 2048 else dy
            if math.hypot(dx, dy) <= TRIM_THRESHOLD_MM * UNITS_PER_MM:
                data[x] = (data[x] & ~0x20) | 0x10
                data[y] = (data[y] & ~0x20) | 0x10


def inspect_pes(pes_path):
    """Reopen a Brother PES file via pyembroidery and extract verified stitch-command metrics."""
    pattern = read_pes(str(pes_path))
    threads = [f"#{t.get_red():02X}{t.get_green():02X}{t.get_blue():02X}" for t in pattern.threadlist]
    color_idx = 0
    color_blocks = []
    segments = []  # (color_hex, (x0_mm, y0_mm), (x1_mm, y1_mm))
    prev_stitch = None
    last_needle = None
    stitch_count = 0
    jump_count = 0
    trim_count = 0
    color_changes = 0
    max_stitch_mm = 0.0
    max_jump_mm = 0.0
    zero_len_stitches = 0
    all_points = []

    for x, y, cmd_raw in pattern.stitches:
        cmd = cmd_raw & COMMAND_MASK
        pt = (x / UNITS_PER_MM, y / UNITS_PER_MM)
        if cmd in (COLOR_CHANGE, NEEDLE_SET, STOP):
            if cmd in (COLOR_CHANGE, NEEDLE_SET):
                color_changes += 1
                color_idx += 1
            prev_stitch = None
            continue
        if cmd == TRIM:
            trim_count += 1
            prev_stitch = None
            continue
        if cmd == JUMP:
            jump_count += 1
            if last_needle is not None:
                max_jump_mm = max(max_jump_mm, math.hypot(pt[0] - last_needle[0], pt[1] - last_needle[1]))
            last_needle = pt
            prev_stitch = None
            continue
        if cmd == STITCH:
            stitch_count += 1
            all_points.append(pt)
            color_hex = threads[color_idx] if color_idx < len(threads) else "#000000"
            if not color_blocks or color_blocks[-1] != color_hex:
                color_blocks.append(color_hex)
            if prev_stitch is not None:
                length = math.hypot(pt[0] - prev_stitch[0], pt[1] - prev_stitch[1])
                if length == 0.0:
                    zero_len_stitches += 1
                max_stitch_mm = max(max_stitch_mm, length)
                segments.append((color_hex, prev_stitch, pt))
            prev_stitch = pt
            last_needle = pt

    if all_points:
        arr = np.asarray(all_points, dtype=np.float64)
        min_x, min_y = float(arr[:, 0].min()), float(arr[:, 1].min())
        max_x, max_y = float(arr[:, 0].max()), float(arr[:, 1].max())
        width_mm = round(max_x - min_x, 2)
        height_mm = round(max_y - min_y, 2)
    else:
        min_x = min_y = max_x = max_y = width_mm = height_mm = 0.0

    return {
        "file": str(pes_path),
        "bytes": Path(pes_path).stat().st_size,
        "threads": threads,
        "color_blocks": color_blocks,
        "color_changes": color_changes,
        "stitches": stitch_count,
        "jumps": jump_count,
        "trims": trim_count,
        "zero_len_stitches": zero_len_stitches,
        "max_stitch_mm": round(max_stitch_mm, 3),
        "max_jump_mm": round(max_jump_mm, 3),
        "bounds_mm": (round(min_x, 2), round(min_y, 2), round(max_x, 2), round(max_y, 2)),
        "width_mm": width_mm,
        "height_mm": height_mm,
        "segments": segments,
    }
