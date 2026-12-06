"""Export planned embroidery shapes directly to Brother PES files and inspect readback."""

import math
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


def _hex_to_rgb_int(color_hex):
    return int(color_hex.lstrip("#"), 16)


def _rotate_points(points, angle_deg):
    rad = math.radians(angle_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    arr = np.asarray(points, dtype=np.float64)
    x = arr[:, 0] * cos_a - arr[:, 1] * sin_a
    y = arr[:, 0] * sin_a + arr[:, 1] * cos_a
    return np.column_stack((x, y))


def _point_in_loops(x, y, loops):
    """Exact even-odd membership test across outer polygon and holes."""
    inside = False
    for loop in loops:
        n = len(loop)
        if n < 3:
            continue
        x1, y1 = loop[-1]
        for i in range(n):
            x2, y2 = loop[i]
            if (y1 > y) != (y2 > y):
                ix = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                if x < ix:
                    inside = not inside
            x1, y1 = x2, y2
    return inside


def _segment_inside_loops(p0, p1, loops, step_mm=0.45):
    dist = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    samples = max(3, min(40, math.ceil(dist / step_mm)))
    for i in range(1, samples):
        t = i / samples
        x = p0[0] + (p1[0] - p0[0]) * t
        y = p0[1] + (p1[1] - p0[1]) * t
        if not _point_in_loops(x, y, loops):
            return False
    return True


def _scanline_intervals(loops, y):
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


def _chain_blocks_inside_polygon(raw_paths_rot, loops, max_travel_mm=4.0, allow_reverse=True):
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
        for idx, cand in enumerate(remaining):
            orientations = ((False, cand[0]), (True, cand[-1])) if allow_reverse else ((False, cand[0]),)
            for rev, start_pt in orientations:
                d = math.hypot(start_pt[0] - end_pt[0], start_pt[1] - end_pt[1])
                inside = d <= max_travel_mm and _segment_inside_loops(end_pt, start_pt, loops)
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
                      stitch_len_mm=DEFAULT_TATAMI_LENGTH_MM, *, underlay=False):
    loops = [_rotate_points(outline, -angle_deg)]
    for hole in holes:
        if len(hole) >= 3:
            loops.append(_rotate_points(hole, -angle_deg))
    all_y = loops[0][:, 1]
    y_min, y_max = float(all_y.min()), float(all_y.max())
    if y_max - y_min < 0.10:
        return []
    ys = _aligned_scanlines(y_min, y_max, row_step_mm)
    rows = []
    for row_idx, y in enumerate(ys):
        intervals = _scanline_intervals(loops, float(y))
        if intervals:
            rows.append((row_idx, float(y), intervals))
    if not rows:
        # A narrow shape may intersect the preset grid only near a tip.
        y = (y_min + y_max) / 2.0
        intervals = _scanline_intervals(loops, y)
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
            if (pts_rot and underlay and
                    not _segment_inside_loops(pts_rot[-1], first_pt, loops, step_mm=0.25)):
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
    chained = _chain_blocks_inside_polygon(raw_paths, loops)
    return [_rotate_points(p, angle_deg) for p in chained]


def _tatami_underlay_paths(shape):
    outline = np.asarray(shape.outline, np.float32)
    holes = [np.asarray(hole, np.float32) for hole in shape.holes if len(hole) >= 3]
    area = cv2.contourArea(outline) - sum(cv2.contourArea(hole) for hole in holes)
    if area < 65 or np.ptp(outline, axis=0).min() < 5:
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
    if np.count_nonzero(distance >= 2.5) * grid ** 2 < 20:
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


def _satin_region_blocks_mm(outline, holes, angle_deg, row_step_mm=DEFAULT_ROW_STEP_MM):
    loops = [_rotate_points(outline, -angle_deg)]
    for hole in holes:
        if len(hole) >= 3:
            loops.append(_rotate_points(hole, -angle_deg))
    all_y = loops[0][:, 1]
    y_min, y_max = float(all_y.min()), float(all_y.max())
    if y_max - y_min < 0.10:
        return []
    ys = _aligned_scanlines(y_min, y_max, row_step_mm)
    rows = []
    for row_idx, y in enumerate(ys):
        intervals = _scanline_intervals(loops, float(y))
        if intervals:
            rows.append((row_idx, float(y), intervals))
    blocks = _group_monotone_blocks(rows)
    raw_paths = []
    for block in blocks:
        pts_rot = []
        if len(block) >= 4:
            underlay = [(0.5 * (x0 + x1), y) for _, y, x0, x1 in block[::-1]]
            prev = underlay[0]
            pts_rot.append(prev)
            for nxt in underlay[1:]:
                if math.hypot(nxt[0] - prev[0], nxt[1] - prev[1]) >= 1.6:
                    pts_rot.extend(_subdivide_segment(prev, nxt, 2.2))
                    prev = nxt
            if prev != underlay[-1]:
                pts_rot.extend(_subdivide_segment(prev, underlay[-1], 2.2))
        for _, y, x0, x1 in block:
            left = (x0, y)
            right = (x1, y)
            if pts_rot:
                pts_rot.extend(_subdivide_segment(pts_rot[-1], left, MAX_STITCH_MM))
            else:
                pts_rot.append(left)
            pts_rot.extend(_subdivide_segment(left, right, MAX_STITCH_MM))
        if len(pts_rot) >= 2:
            raw_paths.append(pts_rot)
    # Preserve underlay-before-cover orientation on structured satin blocks.
    chained = _chain_blocks_inside_polygon(raw_paths, loops, allow_reverse=False)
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


def _shape_stitch_paths(shape, tatami_row_spacing_mm):
    if shape.needle_path:
        return _needle_path_mm(shape.needle_path)
    if shape.stitch == "RUN":
        return _run_path_mm(shape.outline)
    if shape.stitch == "SATIN":
        return _satin_region_blocks_mm(shape.outline, shape.holes, shape.angle)
    cover = _tatami_blocks_mm(shape.outline, shape.holes, shape.angle, row_step_mm=tatami_row_spacing_mm)
    return _tatami_underlay_paths(shape) + cover if cover else []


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


def build_pes_pattern(shapes, *, tatami_row_spacing_mm=DEFAULT_ROW_STEP_MM, require_tatami_stitches=False):
    """Build a Brother PES v6 EmbPattern directly from planned Shapes."""
    pattern = EmbPattern()
    current_color = None
    last_xy = None
    last_emitted = None

    # Pre-collect contiguous RUN groups of the same color so endpoints chain smoothly.
    grouped_entries = []
    i = 0
    while i < len(shapes):
        shape = shapes[i]
        if not shape.needle_path and shape.stitch == "RUN":
            run_paths = []
            color = shape.color
            while i < len(shapes) and not shapes[i].needle_path and shapes[i].stitch == "RUN" and shapes[i].color == color:
                run_paths.extend(_shape_stitch_paths(shapes[i], tatami_row_spacing_mm))
                i += 1
            grouped_entries.append((color, _chain_run_paths(run_paths), None))
        else:
            tatami_region = shape.region if shape.stitch == "TATAMI" else None
            grouped_entries.append((shape.color, _shape_stitch_paths(shape, tatami_row_spacing_mm), tatami_region))
            i += 1

    max_units = MAX_STITCH_MM * UNITS_PER_MM
    for color, paths, tatami_region in grouped_entries:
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
            if require_tatami_stitches and tatami_region is not None:
                raise EmptyTatamiRegion(tatami_region)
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


def export_pes(shapes, output_path, *, require_stitches=False, tatami_row_spacing_mm=DEFAULT_ROW_STEP_MM):
    """Write planned shapes to a Brother PES v6 file (preserving exact 24-bit RGB threads)."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pattern = build_pes_pattern(shapes, tatami_row_spacing_mm=tatami_row_spacing_mm,
                                require_tatami_stitches=require_stitches)
    if require_stitches and not any(command & COMMAND_MASK == STITCH for _, _, command in pattern.stitches):
        raise ValueError("Mẫu không có mũi thêu để xuất.")
    write_pes(pattern, str(output_path), {"version": 6})
    return output_path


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
