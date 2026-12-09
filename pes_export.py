"""Export planned embroidery shapes directly to Brother PES files and inspect readback."""

import heapq
import math
from dataclasses import dataclass, replace
from io import BytesIO
from pathlib import Path
import warnings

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
DEFAULT_ROW_STEP_MM = 0.35
DEFAULT_SATIN_STEP_MM = 0.36
DEFAULT_TATAMI_LENGTH_MM = 3.8
DEFAULT_RUN_STEP_MM = 1.9
MAX_STITCH_MM = 6.8
TRIM_THRESHOLD_MM = 1.8
UNDERLAY_GRID_MM = 0.12
UNDERLAY_MIN_AREA_MM2 = 25.0
UNDERLAY_MIN_WIDTH_MM = 3.5
UNDERLAY_INSET_MM = 0.65
UNDERLAY_ROW_MM = 2.0
EDGE_RUN_STEP_MM = 2.3
UNDERLAY_TO_COVER_TRAVEL_MM = 35.0
SATIN_SPLIT_MIN_MM = 6.5
SATIN_SPLIT_MAX_MM = 10.0
SATIN_SPLIT_FRACTIONS = (0.35, 0.65, 0.50)
PHASE_UNKNOWN = "unknown"
PHASE_UNDERLAY = "underlay"
PHASE_COVER = "cover"
_PHASE_WIRE_CODES = {
    PHASE_UNDERLAY: "U",
    PHASE_COVER: "C",
    PHASE_UNKNOWN: "?",
}


def encode_phase_trace(phase_trace):
    """Encode emitted (block_index, x_units, y_units, phase) entries for opt-in preview alignment."""
    return {
        "version": 1,
        "units_per_mm": int(UNITS_PER_MM),
        "entries": [
            [int(blk), int(x_u), int(y_u), _PHASE_WIRE_CODES.get(ph, "?")]
            for blk, x_u, y_u, ph in phase_trace
        ],
    }


@dataclass(frozen=True)
class StitchSettings:
    spacing_mm: float | None = None
    pull_compensation_mm: float | None = None
    underlay: bool | None = None
    angle_degrees: float | None = None
    progression: str = "auto"


@dataclass(frozen=True)
class FabricProfile:
    id: str = "Cotton"
    tatami_spacing_mm: float = 0.35
    satin_spacing_mm: float = 0.36
    pull_compensation_mm: float = 0.25
    seam_overlap_mm: float = 0.45
    underlay_row_spacing_mm: float = 2.0
    underlay_angle_offset_deg: float = 90.0
    satin_underlay: str = "auto"


FABRIC_PRESETS = {
    "Cotton": FabricProfile(
        id="Cotton",
        tatami_spacing_mm=0.35,
        satin_spacing_mm=0.36,
        pull_compensation_mm=0.25,
        seam_overlap_mm=0.45,
        underlay_row_spacing_mm=2.0,
        underlay_angle_offset_deg=90.0,
        satin_underlay="auto",
    ),
    "Pique": FabricProfile(
        id="Pique",
        tatami_spacing_mm=0.36,
        satin_spacing_mm=0.38,
        pull_compensation_mm=0.35,
        seam_overlap_mm=0.55,
        underlay_row_spacing_mm=1.8,
        underlay_angle_offset_deg=90.0,
        satin_underlay="edge_zigzag",
    ),
    "Jersey": FabricProfile(
        id="Jersey",
        tatami_spacing_mm=0.38,
        satin_spacing_mm=0.38,
        pull_compensation_mm=0.40,
        seam_overlap_mm=0.60,
        underlay_row_spacing_mm=1.8,
        underlay_angle_offset_deg=45.0,
        satin_underlay="edge_zigzag",
    ),
    "Denim": FabricProfile(
        id="Denim",
        tatami_spacing_mm=0.36,
        satin_spacing_mm=0.38,
        pull_compensation_mm=0.20,
        seam_overlap_mm=0.45,
        underlay_row_spacing_mm=2.2,
        underlay_angle_offset_deg=90.0,
        satin_underlay="auto",
    ),
    "Fleece": FabricProfile(
        id="Fleece",
        tatami_spacing_mm=0.38,
        satin_spacing_mm=0.38,
        pull_compensation_mm=0.40,
        seam_overlap_mm=0.60,
        underlay_row_spacing_mm=1.6,
        underlay_angle_offset_deg=90.0,
        satin_underlay="double_zigzag",
    ),
    "Terry": FabricProfile(
        id="Terry",
        tatami_spacing_mm=0.38,
        satin_spacing_mm=0.38,
        pull_compensation_mm=0.45,
        seam_overlap_mm=0.65,
        underlay_row_spacing_mm=1.5,
        underlay_angle_offset_deg=90.0,
        satin_underlay="double_zigzag",
    ),
}


def _resolve_fabric_profile(fabric_profile):
    if fabric_profile is None:
        return None
    if isinstance(fabric_profile, FabricProfile):
        return fabric_profile
    if isinstance(fabric_profile, str):
        if fabric_profile in FABRIC_PRESETS:
            return FABRIC_PRESETS[fabric_profile]
        lowered = fabric_profile.strip().lower()
        for key, preset in FABRIC_PRESETS.items():
            if key.lower() == lowered:
                return preset
    raise ValueError(f"Unknown fabric profile: {fabric_profile!r}")


def _hex_to_rgb_int(color_hex):
    return int(color_hex.lstrip("#"), 16)


def _rotate_points(points, angle_deg):
    rad = math.radians(angle_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    if abs(cos_a) < 1e-12:
        cos_a = 0.0
    if abs(sin_a) < 1e-12:
        sin_a = 0.0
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
            if include_edge and (min(x1, x2) - 1e-6 <= x <= max(x1, x2) + 1e-6
                                 and min(y1, y2) - 1e-6 <= y <= max(y1, y2) + 1e-6
                                 and abs((x2 - x1) * (y - y1) - (y2 - y1) * (x - x1))
                                 <= 1e-6 * max(1.0, abs(x2 - x1) + abs(y2 - y1))):
                return True
            if (y1 > y) != (y2 > y):
                ix = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                if x < ix:
                    inside = not inside
            x1, y1 = x2, y2
    return inside


class _PreparedLoops:
    """Pre-packed NumPy edge representation of [outer, hole1, ...] for fast vectorized
    exact even-odd containment, scanline intervals, and segment checks."""

    def __init__(self, loops):
        self.loops = loops
        x1s, y1s, x2s, y2s, hole_flags = [], [], [], [], []
        for loop_idx, loop in enumerate(loops):
            arr = np.asarray(loop, dtype=np.float64)
            n = len(arr)
            if n < 3:
                continue
            x1s.append(arr[:, 0])
            y1s.append(arr[:, 1])
            x2s.append(np.roll(arr[:, 0], -1))
            y2s.append(np.roll(arr[:, 1], -1))
            hole_flags.append(np.full(n, loop_idx > 0, dtype=bool))
        if x1s:
            self.x1 = np.concatenate(x1s)
            self.y1 = np.concatenate(y1s)
            self.x2 = np.concatenate(x2s)
            self.y2 = np.concatenate(y2s)
            self.is_hole = np.concatenate(hole_flags)
            self.ymin = np.minimum(self.y1, self.y2)
            self.ymax = np.maximum(self.y1, self.y2)
            self.xmin = np.minimum(self.x1, self.x2)
            self.xmax = np.maximum(self.x1, self.x2)
            self.dx = self.x2 - self.x1
            self.dy = self.y2 - self.y1
            self.edge_tol = 1e-6 * np.maximum(1.0, np.abs(self.dx) + np.abs(self.dy))
            self.bbox = (
                float(self.xmin.min()),
                float(self.xmax.max()),
                float(self.ymin.min()),
                float(self.ymax.max()),
            )
        else:
            empty = np.empty(0, dtype=np.float64)
            self.x1 = self.y1 = self.x2 = self.y2 = empty
            self.is_hole = np.empty(0, dtype=bool)
            self.ymin = self.ymax = self.xmin = self.xmax = empty
            self.dx = self.dy = self.edge_tol = empty
            self.bbox = (0.0, -1.0, 0.0, -1.0)

    def scanline_intervals(self, y, pull_mm=0.0):
        """Vectorized exact even-odd horizontal scanline intervals with hole-safe pull compensation."""
        if len(self.x1) == 0:
            return []
        active = (self.ymin <= y) & (self.ymax > y)
        if not np.any(active):
            return []
        ix = self.x1[active] + (y - self.y1[active]) * self.dx[active] / self.dy[active]
        holes = self.is_hole[active]
        order = np.argsort(ix, kind="mergesort")
        ix = ix[order]
        holes = holes[order]
        n = len(ix)
        intervals = []
        for i in range(0, n - 1, 2):
            a = float(ix[i])
            b = float(ix[i + 1])
            if b - a >= 0.12:
                if pull_mm:
                    if not holes[i]:
                        a -= min(pull_mm, (a - float(ix[i - 1])) / 4) if i else pull_mm
                    if not holes[i + 1]:
                        b += min(pull_mm, (float(ix[i + 2]) - b) / 4) if i + 2 < n else pull_mm
                intervals.append((a, b))
        return intervals

    def points_inside(self, xs, ys, *, include_edge=True):
        """Vectorized exact even-odd containment for arrays xs, ys."""
        m = len(xs)
        if m == 0:
            return np.empty(0, dtype=bool)
        if len(self.x1) == 0:
            return np.zeros(m, dtype=bool)
        seg_ymin = float(ys.min()) - 1e-6
        seg_ymax = float(ys.max()) + 1e-6
        active = (self.ymax >= seg_ymin) & (self.ymin <= seg_ymax)
        if not np.any(active):
            return np.zeros(m, dtype=bool)
        x1 = self.x1[active][None, :]
        y1 = self.y1[active][None, :]
        y2 = self.y2[active][None, :]
        dx = self.dx[active][None, :]
        dy = self.dy[active][None, :]

        px = xs[:, None]
        py = ys[:, None]

        cond = (y1 > py) != (y2 > py)
        safe_dy = np.where(cond, dy, 1.0)
        ix = x1 + (py - y1) * dx / safe_dy
        crossings = cond & (px < ix)
        inside = (np.count_nonzero(crossings, axis=1) & 1).astype(bool)

        if include_edge and not np.all(inside):
            miss = ~inside
            mpx = xs[miss][:, None]
            mpy = ys[miss][:, None]
            xmin = self.xmin[active][None, :]
            xmax = self.xmax[active][None, :]
            ymin = self.ymin[active][None, :]
            ymax = self.ymax[active][None, :]
            etol = self.edge_tol[active][None, :]
            on_box = (
                (mpx >= xmin - 1e-6) & (mpx <= xmax + 1e-6)
                & (mpy >= ymin - 1e-6) & (mpy <= ymax + 1e-6)
            )
            if np.any(on_box):
                cross = np.abs(dx * (mpy - y1) - dy * (mpx - x1))
                on_edge = np.any(on_box & (cross <= etol), axis=1)
                inside[miss] = on_edge
        return inside

    def segment_inside(self, p0, p1, step_mm=0.45, pull_mm=0.0):
        x0, y0 = float(p0[0]), float(p0[1])
        x1, y1 = float(p1[0]), float(p1[1])
        bx0, bx1, by0, by1 = self.bbox
        pad = pull_mm + 1e-5
        if (max(x0, x1) < bx0 - pad or min(x0, x1) > bx1 + pad
                or max(y0, y1) < by0 - pad or min(y0, y1) > by1 + pad):
            return False
        dist = math.hypot(x1 - x0, y1 - y0)
        samples = max(3, math.ceil(dist / step_mm))
        if samples > 8:
            mx = 0.5 * (x0 + x1)
            my = 0.5 * (y0 + y1)
            if not self.points_inside(np.array([mx]), np.array([my]), include_edge=True)[0]:
                if not pull_mm or not any(l <= mx <= r for l, r in self.scanline_intervals(my, pull_mm)):
                    return False
        t = np.arange(1, samples, dtype=np.float64) / samples
        xs = x0 + (x1 - x0) * t
        ys = y0 + (y1 - y0) * t
        inside = self.points_inside(xs, ys, include_edge=True)
        if np.all(inside):
            return True
        if not pull_mm:
            return False
        for idx in np.flatnonzero(~inside):
            px, py = float(xs[idx]), float(ys[idx])
            if not any(left <= px <= right for left, right in self.scanline_intervals(py, pull_mm)):
                return False
        return True


def _segment_inside_loops(p0, p1, loops, step_mm=0.45, pull_mm=0, *, prepared=None):
    if prepared is not None:
        return prepared.segment_inside(p0, p1, step_mm=step_mm, pull_mm=pull_mm)
    return _PreparedLoops(loops).segment_inside(p0, p1, step_mm=step_mm, pull_mm=pull_mm)


def _scanline_intervals(loops, y, pull_mm=0):
    """Exact even-odd horizontal scanline intervals across outer contour and holes.

    Directional pull compensation expands outer/seam boundaries along the stitch
    axis while keeping real transparent holes (loop_idx > 0) strictly protected.
    """
    xs = []
    for loop_idx, loop in enumerate(loops):
        n = len(loop)
        if n < 3:
            continue
        is_hole = loop_idx > 0
        for i in range(n):
            x1, y1 = loop[i]
            x2, y2 = loop[(i + 1) % n]
            if (y1 <= y < y2) or (y2 <= y < y1):
                t = (y - y1) / (y2 - y1)
                xs.append((x1 + t * (x2 - x1), is_hole))
    xs.sort(key=lambda item: item[0])
    intervals = []
    for i in range(0, len(xs) - 1, 2):
        (a, a_hole), (b, b_hole) = xs[i], xs[i + 1]
        if b - a >= 0.12:
            if pull_mm:
                if not a_hole:
                    a -= min(pull_mm, (a - xs[i - 1][0]) / 4) if i else pull_mm
                if not b_hole:
                    b += min(pull_mm, (xs[i + 2][0] - b) / 4) if i + 2 < len(xs) else pull_mm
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
    pts = [(a[0] + (b[0] - a[0]) * i / steps, a[1] + (b[1] - a[1]) * i / steps)
           for i in range(1, steps)]
    pts.append(b)
    return pts


def _inset_polygon_components(outline, holes, inset_mm=0.68, grid_mm=UNDERLAY_GRID_MM):
    """Compute distance-transform inset components strictly inside the polygon by >= inset_mm."""
    outline_arr = np.asarray(outline, dtype=np.float32)
    if len(outline_arr) < 3:
        return [], None, grid_mm
    hole_arrs = [np.asarray(hole, dtype=np.float32) for hole in holes if len(hole) >= 3]
    span = float(np.ptp(outline_arr, axis=0).max())
    grid = max(grid_mm, span / 1000.0) if span > 120.0 else grid_mm
    origin = outline_arr.min(axis=0) - 3 * grid

    def pixels(loop):
        return np.rint((loop - origin) / grid).astype(np.int32)

    outer_px = pixels(outline_arr)
    width, height = outer_px.max(axis=0) + 4
    if width <= 2 or height <= 2:
        return [], None, grid
    mask = np.zeros((height, width), np.uint8)
    cv2.fillPoly(mask, [outer_px], 1)
    outer_dist = cv2.distanceTransform(mask, cv2.DIST_L2, cv2.DIST_MASK_PRECISE) * grid
    if hole_arrs:
        hole_inv = np.ones((height, width), np.uint8)
        for hole in hole_arrs:
            hole_px = pixels(hole)
            cv2.fillPoly(mask, [hole_px], 0)
            cv2.fillPoly(hole_inv, [hole_px], 0)
        hole_dist = cv2.distanceTransform(hole_inv, cv2.DIST_C, 3) * grid
        distance = np.minimum(outer_dist, hole_dist)
    else:
        distance = outer_dist
    inset_mask = (distance >= inset_mm + grid).astype(np.uint8)
    contours, hierarchy = cv2.findContours(inset_mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return [], distance, grid
    loops = [
        cv2.approxPolyDP(contour, 0.5, True).reshape(-1, 2).astype(np.float64) * grid + origin
        for contour in contours
    ]
    children = {}
    for idx, link in enumerate(hierarchy[0]):
        parent = int(link[3])
        if parent >= 0:
            children.setdefault(parent, []).append(loops[idx])
    components = []
    for idx, link in enumerate(hierarchy[0]):
        if link[3] == -1 and len(loops[idx]) >= 3:
            area = cv2.contourArea(contours[idx]) * grid ** 2
            if area >= 0.25:
                hole_loops = [h for h in children.get(idx, []) if len(h) >= 3]
                components.append((loops[idx], hole_loops, area))
    return components, distance, grid


def _inset_polygon_loops(outline, holes, inset_mm=0.68, grid_mm=UNDERLAY_GRID_MM):
    """Return (outer_inset_loops, hole_inset_loops) strictly inside outline and clear of holes."""
    components, _, _ = _inset_polygon_components(outline, holes, inset_mm=inset_mm, grid_mm=grid_mm)
    outer_loops = []
    hole_loops = []
    for outer_loop, inner_loops, _ in components:
        outer_loops.append(outer_loop)
        hole_loops.extend(inner_loops)
    return outer_loops, hole_loops


def _densify_and_cap_loop(loop, max_edge_mm=6.0, max_nodes=48):
    """Ensure long edges have attachment points while capping total vertex count for fast routing."""
    arr = np.asarray(loop, dtype=np.float64)
    if len(arr) < 3:
        return []
    pts = []
    n = len(arr)
    for i in range(n):
        a = (float(arr[i, 0]), float(arr[i, 1]))
        b = (float(arr[(i + 1) % n, 0]), float(arr[(i + 1) % n, 1]))
        pts.append(a)
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        if d > max_edge_mm:
            steps = math.ceil(d / max_edge_mm)
            for s in range(1, steps):
                pts.append((a[0] + (b[0] - a[0]) * s / steps, a[1] + (b[1] - a[1]) * s / steps))
    if len(pts) > max_nodes:
        step = len(pts) / max_nodes
        pts = [pts[int(i * step)] for i in range(max_nodes)]
    return pts


class _EdgeTravelGraph:
    """Cached sparse inset-boundary visibility graph for fast repeated Dijkstra queries."""

    def __init__(self, prepared_loops, inset_loops=None):
        self.prepared = prepared_loops
        self.nodes = []
        self.nodes_arr = np.empty((0, 2), dtype=np.float64)
        self.loop_spans = []
        self.adj = []

        graph_loops = list(inset_loops) if inset_loops else []
        if not graph_loops and prepared_loops.loops:
            for try_inset in (0.55, 0.25, 0.12):
                outers, inners = _inset_polygon_loops(
                    prepared_loops.loops[0], prepared_loops.loops[1:], inset_mm=try_inset
                )
                if outers:
                    graph_loops = outers + inners
                    break
        if not graph_loops:
            return

        per_loop_cap = max(8, min(32, 140 // max(1, len(graph_loops))))
        sampled_loops = []
        centroids = []
        for lp in graph_loops:
            pts = _densify_and_cap_loop(lp, max_edge_mm=6.0, max_nodes=per_loop_cap)
            if len(pts) >= 3:
                sampled_loops.append(pts)
                arr = np.asarray(pts, dtype=np.float64)
                centroids.append((float(arr[:, 0].mean()), float(arr[:, 1].mean())))
        if not sampled_loops:
            return

        for lp in sampled_loops:
            s = len(self.nodes)
            self.nodes.extend(lp)
            self.loop_spans.append((s, len(self.nodes)))
        n = len(self.nodes)
        self.nodes_arr = np.asarray(self.nodes, dtype=np.float64)
        self.adj = [[] for _ in range(n)]

        def add_static(u, v):
            u_pt, v_pt = self.nodes[u], self.nodes[v]
            if prepared_loops.segment_inside(u_pt, v_pt, step_mm=0.25, pull_mm=0.0):
                w = math.hypot(v_pt[0] - u_pt[0], v_pt[1] - u_pt[1])
                self.adj[u].append((v, w))
                self.adj[v].append((u, w))
                return True
            return False

        # 1. Consecutive perimeter edges along each inset loop.
        for s, e in self.loop_spans:
            m = e - s
            for k in range(m):
                add_static(s + k, s + (k + 1) % m)

        # 2. Sparse O(H) cross-loop bridges: connect each loop to its 4 nearest loops + outer loop 0.
        n_loops = len(self.loop_spans)
        if n_loops > 1:
            connected_pairs = set()
            for i in range(n_loops):
                cx, cy = centroids[i]
                others = sorted(
                    (j for j in range(n_loops) if j != i),
                    key=lambda j: (centroids[j][0] - cx) ** 2 + (centroids[j][1] - cy) ** 2,
                )
                neighbors = others[:4]
                if i != 0 and 0 not in neighbors:
                    neighbors.append(0)
                for j in neighbors:
                    pair = (min(i, j), max(i, j))
                    if pair in connected_pairs:
                        continue
                    connected_pairs.add(pair)
                    s1, e1 = self.loop_spans[pair[0]]
                    s2, e2 = self.loop_spans[pair[1]]
                    a1 = self.nodes_arr[s1:e1]
                    a2 = self.nodes_arr[s2:e2]
                    diff = a1[:, None, :] - a2[None, :, :]
                    d2 = np.sum(diff * diff, axis=2)
                    best_j = np.argmin(d2, axis=1)
                    best_d2 = d2[np.arange(len(a1)), best_j]
                    order = np.argsort(best_d2)
                    added = 0
                    for local_u in order[:8]:
                        u = s1 + int(local_u)
                        v = s2 + int(best_j[local_u])
                        if add_static(u, v):
                            added += 1
                            if added >= 3:
                                break

    def route(self, p0, p1, step_mm=2.2, pull_mm=0.0, prefer_y_dir=0):
        p0 = (float(p0[0]), float(p0[1]))
        p1 = (float(p1[0]), float(p1[1]))
        d01 = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if d01 < 1e-6:
            return []
        if self.prepared.segment_inside(p0, p1, step_mm=0.25, pull_mm=pull_mm):
            return _subdivide_segment(p0, p1, step_mm)
        n_static = len(self.nodes)
        if n_static == 0:
            return None

        start_node = n_static
        end_node = n_static + 1
        n_total = n_static + 2
        start_edges = []
        end_edges = []

        for ep, out_list in ((p0, start_edges), (p1, end_edges)):
            d2 = (self.nodes_arr[:, 0] - ep[0]) ** 2 + (self.nodes_arr[:, 1] - ep[1]) ** 2
            order = np.argsort(d2)
            # First test the nearest 12 vertices globally; stop once 4 visible connections are found.
            for idx_np in order[:12]:
                idx = int(idx_np)
                if self.prepared.segment_inside(ep, self.nodes[idx], step_mm=0.25, pull_mm=pull_mm):
                    out_list.append((idx, math.sqrt(float(d2[idx]))))
                    if len(out_list) >= 4:
                        break
            if not out_list:
                # Fallback: scan remaining vertices in distance order until 2 visible neighbors found.
                for idx_np in order[12:]:
                    idx = int(idx_np)
                    if self.prepared.segment_inside(ep, self.nodes[idx], step_mm=0.25, pull_mm=pull_mm):
                        out_list.append((idx, math.sqrt(float(d2[idx]))))
                        if len(out_list) >= 2:
                            break
            if not out_list:
                return None

        end_lookup = {idx: w for idx, w in end_edges}
        ref_y = (min(p0[1], p1[1]) if prefer_y_dir > 0 else max(p0[1], p1[1])) if prefer_y_dir != 0 else 0.0

        def weighted(u_y, v_y, w):
            if prefer_y_dir != 0:
                mid_y = 0.5 * (u_y + v_y)
                if (prefer_y_dir > 0 and mid_y < ref_y - 0.5) or (prefer_y_dir < 0 and mid_y > ref_y + 0.5):
                    return w * 1.25
            return w

        dist = [float("inf")] * n_total
        prev = [-1] * n_total
        dist[start_node] = 0.0
        heap = [(0.0, start_node)]
        while heap:
            d, u = heapq.heappop(heap)
            if d > dist[u]:
                continue
            if u == end_node:
                break
            if u == start_node:
                for v, w in start_edges:
                    nd = d + weighted(p0[1], self.nodes[v][1], w)
                    if nd < dist[v]:
                        dist[v] = nd
                        prev[v] = u
                        heapq.heappush(heap, (nd, v))
            else:
                u_y = self.nodes[u][1]
                for v, w in self.adj[u]:
                    nd = d + weighted(u_y, self.nodes[v][1], w)
                    if nd < dist[v]:
                        dist[v] = nd
                        prev[v] = u
                        heapq.heappush(heap, (nd, v))
                if u in end_lookup:
                    nd = d + weighted(u_y, p1[1], end_lookup[u])
                    if nd < dist[end_node]:
                        dist[end_node] = nd
                        prev[end_node] = u
                        heapq.heappush(heap, (nd, end_node))

        if prev[end_node] == -1:
            return None

        path_indices = []
        cur = end_node
        while cur != -1:
            path_indices.append(cur)
            cur = prev[cur]
        path_indices.reverse()
        waypoints = [
            p0 if idx == start_node else (p1 if idx == end_node else self.nodes[idx])
            for idx in path_indices
        ]

        # Greedy line-of-sight shortcutting (strictly inside loops).
        if len(waypoints) > 2:
            smoothed = [waypoints[0]]
            idx = 0
            last_i = len(waypoints) - 1
            while idx < last_i:
                furthest = idx + 1
                for cand in range(last_i, idx + 1, -1):
                    seg_pull = pull_mm if (idx == 0 or cand == last_i) else 0.0
                    if self.prepared.segment_inside(waypoints[idx], waypoints[cand], step_mm=0.25, pull_mm=seg_pull):
                        furthest = cand
                        break
                smoothed.append(waypoints[furthest])
                idx = furthest
            waypoints = smoothed

        out = []
        curr = waypoints[0]
        for nxt in waypoints[1:]:
            if math.hypot(nxt[0] - curr[0], nxt[1] - curr[1]) < 1e-6:
                continue
            seg_pull = pull_mm if (curr == waypoints[0] or nxt == waypoints[-1]) else 0.0
            if not self.prepared.segment_inside(curr, nxt, step_mm=0.25, pull_mm=seg_pull):
                return None
            out.extend(_subdivide_segment(curr, nxt, step_mm))
            curr = nxt
        return out


def _edge_travel_path(p0, p1, loops, inset_loops=None, step_mm=2.2, pull_mm=0.0, prefer_y_dir=0,
                      *, prepared=None, travel_graph=None):
    """Find a hidden interior travel path from p0 to p1 strictly inside loops via Dijkstra
    over the inset boundary graph. Returns list of points (excluding p0, ending at p1) or None."""
    p0 = (float(p0[0]), float(p0[1]))
    p1 = (float(p1[0]), float(p1[1]))
    if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < 1e-6:
        return []
    prep = prepared if prepared is not None else (travel_graph.prepared if travel_graph is not None else _PreparedLoops(loops))
    if prep.segment_inside(p0, p1, step_mm=0.25, pull_mm=pull_mm):
        return _subdivide_segment(p0, p1, step_mm)
    graph = travel_graph if travel_graph is not None else _EdgeTravelGraph(prep, inset_loops)
    return graph.route(p0, p1, step_mm=step_mm, pull_mm=pull_mm, prefer_y_dir=prefer_y_dir)


def _closed_loop_run(loop, step_mm=EDGE_RUN_STEP_MM, start_near=None):
    """Build a closed Edge Run path around a polygon loop, optionally starting near start_near."""
    arr = np.asarray(loop, dtype=np.float64)
    if len(arr) < 3:
        return []
    if start_near is not None:
        sx, sy = float(start_near[0]), float(start_near[1])
        dists = (arr[:, 0] - sx) ** 2 + (arr[:, 1] - sy) ** 2
        start_idx = int(np.argmin(dists))
        if start_idx > 0:
            arr = np.vstack((arr[start_idx:], arr[:start_idx]))
    out = [(float(arr[0, 0]), float(arr[0, 1]))]
    for idx in range(1, len(arr)):
        nxt = (float(arr[idx, 0]), float(arr[idx, 1]))
        if math.hypot(nxt[0] - out[-1][0], nxt[1] - out[-1][1]) >= 1e-6:
            out.extend(_subdivide_segment(out[-1], nxt, step_mm))
    close_pt = out[0]
    if math.hypot(close_pt[0] - out[-1][0], close_pt[1] - out[-1][1]) >= 1e-6:
        out.extend(_subdivide_segment(out[-1], close_pt, step_mm))
    return out


def _chain_blocks_inside_polygon(raw_paths_rot, loops, max_travel_mm=4.0, allow_reverse=True,
                                 pull_mm=0, ordered=False, edge_travel=False, inset_loops=None,
                                 prefer_y_dir=0, *, prepared=None, path_phases=None, merged_phases_out=None):
    """Connect adjacent fill blocks strictly inside the polygon.

    When edge_travel=False (default), connects only over short straight bridges (<= max_travel_mm).
    When edge_travel=True, uses hidden inset Edge-Travel Dijkstra to route around holes/concavities
    with 0 internal TRIMs while never crossing holes or exiting the polygon.
    """
    track_phases = path_phases is not None and merged_phases_out is not None
    if len(raw_paths_rot) <= 1:
        if track_phases:
            merged_phases_out.extend(list(ph) for ph in path_phases)
        return raw_paths_rot
    if track_phases:
        paired = [(list(p), list(ph)) for p, ph in zip(raw_paths_rot, path_phases) if len(p) >= 2]
        if not paired:
            return []
        remaining = [p for p, _ in paired]
        remaining_phases = [ph for _, ph in paired]
    else:
        remaining = [list(p) for p in raw_paths_rot if len(p) >= 2]
        if not remaining:
            return []
        remaining_phases = None
    prep = prepared if prepared is not None else _PreparedLoops(loops)
    travel_graph = None
    merged = [remaining.pop(0)]
    merged_phases = [remaining_phases.pop(0)] if track_phases else None
    while remaining:
        end_pt = merged[-1][-1]
        if ordered:
            if edge_travel:
                y0 = remaining[0][0][1]
                cand_indices = [i for i, c in enumerate(remaining) if abs(c[0][1] - y0) <= 1.0]
                if not cand_indices:
                    cand_indices = [0]
            else:
                cand_indices = [0]
        else:
            cand_indices = list(range(len(remaining)))

        best_idx = None
        best_rev = False
        best_dist = float("inf")
        best_inside = False
        for idx in cand_indices:
            cand = remaining[idx]
            orientations = ((False, cand[0]), (True, cand[-1])) if allow_reverse else ((False, cand[0]),)
            for rev, start_pt in orientations:
                d = math.hypot(start_pt[0] - end_pt[0], start_pt[1] - end_pt[1])
                inside = d <= max_travel_mm and prep.segment_inside(end_pt, start_pt, pull_mm=pull_mm)
                if (inside and not best_inside) or (inside == best_inside and d < best_dist):
                    best_idx, best_rev, best_dist, best_inside = idx, rev, d, inside

        nxt = remaining.pop(best_idx)
        nxt_ph = remaining_phases.pop(best_idx) if track_phases else None
        if best_rev:
            nxt.reverse()
            if track_phases:
                nxt_ph.reverse()
        if best_inside:
            bridge = _subdivide_segment(end_pt, nxt[0], 2.5)
            merged[-1].extend(bridge)
            merged[-1].extend(nxt[1:])
            if track_phases:
                bridge_tag = merged_phases[-1][-1] if merged_phases[-1][-1] == nxt_ph[0] else PHASE_UNKNOWN
                merged_phases[-1].extend([bridge_tag] * len(bridge))
                merged_phases[-1].extend(nxt_ph[1:])
        elif edge_travel:
            if prep.segment_inside(end_pt, nxt[0], step_mm=0.25, pull_mm=pull_mm):
                travel = _subdivide_segment(end_pt, nxt[0], 2.2)
            else:
                if travel_graph is None:
                    travel_graph = _EdgeTravelGraph(prep, inset_loops)
                travel = travel_graph.route(
                    end_pt,
                    nxt[0],
                    step_mm=2.2,
                    pull_mm=pull_mm,
                    prefer_y_dir=prefer_y_dir,
                )
            if travel is not None:
                merged[-1].extend(travel)
                merged[-1].extend(nxt[1:])
                if track_phases:
                    bridge_tag = merged_phases[-1][-1] if merged_phases[-1][-1] == nxt_ph[0] else PHASE_UNKNOWN
                    merged_phases[-1].extend([bridge_tag] * len(travel))
                    merged_phases[-1].extend(nxt_ph[1:])
            else:
                merged.append(nxt)
                if track_phases:
                    merged_phases.append(nxt_ph)
        else:
            merged.append(nxt)
            if track_phases:
                merged_phases.append(nxt_ph)
    if track_phases:
        merged_phases_out.extend(merged_phases)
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
                      progression="auto", edge_travel=False, inset_loops=None):
    loops = [_rotate_points(outline, -angle_deg)]
    for hole in holes:
        if len(hole) >= 3:
            loops.append(_rotate_points(hole, -angle_deg))
    all_y = loops[0][:, 1]
    y_min, y_max = float(all_y.min()), float(all_y.max())
    if y_max - y_min < 0.10:
        return []
    prep = _PreparedLoops(loops)
    ys = _aligned_scanlines(y_min, y_max, row_step_mm)
    ordered = progression != "auto"
    normal = -math.sin(math.radians(angle_deg)) if progression == "left_to_right" else math.cos(math.radians(angle_deg))
    if ordered and normal < -1e-7:
        ys = ys[::-1]
    rows = []
    for row_idx, y in enumerate(ys):
        intervals = prep.scanline_intervals(float(y), pull_mm)
        if intervals:
            rows.append((row_idx, float(y), intervals))
    if not rows:
        # A narrow shape may intersect the preset grid only near a tip.
        y = (y_min + y_max) / 2.0
        intervals = prep.scanline_intervals(y, pull_mm)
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
                    not prep.segment_inside(pts_rot[-1], first_pt, step_mm=0.25, pull_mm=pull_mm)):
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
    rot_inset = (
        [_rotate_points(lp, -angle_deg) for lp in inset_loops if len(lp) >= 3]
        if (edge_travel and inset_loops)
        else None
    )
    prefer_y_dir = (1 if len(ys) < 2 or ys[-1] >= ys[0] else -1) if ordered else 0
    if edge_travel:
        chained = _chain_blocks_inside_polygon(
            raw_paths,
            loops,
            pull_mm=pull_mm,
            allow_reverse=not ordered,
            ordered=ordered,
            edge_travel=True,
            inset_loops=rot_inset,
            prefer_y_dir=prefer_y_dir,
            prepared=prep,
        )
    else:
        chained = _chain_blocks_inside_polygon(
            raw_paths,
            loops,
            pull_mm=pull_mm,
            allow_reverse=not ordered,
            ordered=ordered,
            prepared=prep,
        )
    return [_rotate_points(p, angle_deg) for p in chained]


def _tatami_underlay_paths(shape, force=False, *, underlay_row_mm=UNDERLAY_ROW_MM,
                           angle_offset_deg=90.0, include_edge_run=True, prev_exit_xy=None,
                           _precomputed_inset=None):
    outline = np.asarray(shape.outline, np.float32)
    if len(outline) < 3:
        return []
    holes = [np.asarray(hole, np.float32) for hole in shape.holes if len(hole) >= 3]
    area = cv2.contourArea(outline) - sum(cv2.contourArea(hole) for hole in holes)
    if not force and (area < UNDERLAY_MIN_AREA_MM2 or np.ptp(outline, axis=0).min() < UNDERLAY_MIN_WIDTH_MM):
        return []

    if _precomputed_inset is not None:
        components, distance, grid = _precomputed_inset
    else:
        components, distance, grid = _inset_polygon_components(
            outline, holes, inset_mm=UNDERLAY_INSET_MM, grid_mm=UNDERLAY_GRID_MM
        )
    if distance is None or not components:
        return []
    if not force and np.count_nonzero(distance >= 1.5) * grid ** 2 < 2.0:
        return []

    paths = []
    min_comp_area = 0.25 if force else 1.5
    for outer_loop, hole_loops, comp_area in components:
        if comp_area < min_comp_area:
            continue
        comp_loops = [outer_loop, *hole_loops]
        comp_prep = _PreparedLoops(comp_loops)
        comp_graph = None
        comp_path = None

        def _comp_bridge(p0, p1):
            nonlocal comp_graph
            if comp_prep.segment_inside(p0, p1, step_mm=0.25, pull_mm=0.0):
                return _subdivide_segment(p0, p1, EDGE_RUN_STEP_MM)
            if comp_graph is None:
                comp_graph = _EdgeTravelGraph(comp_prep, comp_loops)
            return comp_graph.route(p0, p1, step_mm=EDGE_RUN_STEP_MM, pull_mm=0.0)

        if include_edge_run:
            edge_run = _closed_loop_run(outer_loop, step_mm=EDGE_RUN_STEP_MM, start_near=prev_exit_xy)
            if len(edge_run) >= 2:
                comp_path = list(edge_run)
                remaining_holes = list(hole_loops)
                while remaining_holes:
                    cur_pt = comp_path[-1]
                    best_h = min(
                        range(len(remaining_holes)),
                        key=lambda hi: float(np.min(
                            (remaining_holes[hi][:, 0] - cur_pt[0]) ** 2
                            + (remaining_holes[hi][:, 1] - cur_pt[1]) ** 2
                        )),
                    )
                    h_loop = remaining_holes.pop(best_h)
                    h_run = _closed_loop_run(h_loop, step_mm=EDGE_RUN_STEP_MM, start_near=cur_pt)
                    if len(h_run) < 2:
                        continue
                    bridge = _comp_bridge(cur_pt, h_run[0])
                    if bridge is not None:
                        comp_path.extend(bridge)
                        comp_path.extend(h_run[1:])
                    else:
                        paths.append(np.asarray(comp_path, dtype=np.float64))
                        comp_path = list(h_run)

        lattice_paths = _tatami_blocks_mm(
            outer_loop,
            hole_loops,
            shape.angle + angle_offset_deg,
            row_step_mm=underlay_row_mm,
            stitch_len_mm=3.2,
            underlay=True,
            edge_travel=True,
            inset_loops=comp_loops,
        )
        for lpath in lattice_paths:
            lpts = [(float(pt[0]), float(pt[1])) for pt in lpath]
            if len(lpts) < 2:
                continue
            if comp_path is None:
                comp_path = lpts
            else:
                bridge = _comp_bridge(comp_path[-1], lpts[0])
                if bridge is not None:
                    comp_path.extend(bridge)
                    comp_path.extend(lpts[1:])
                else:
                    paths.append(np.asarray(comp_path, dtype=np.float64))
                    comp_path = lpts

        if comp_path is not None and len(comp_path) >= 2:
            paths.append(np.asarray(comp_path, dtype=np.float64))
    return paths


def _emit_satin_span(a, b, row_idx, *, alternate_dir=False):
    """Emit a satin span from a to b using staggered auto-split when length > SATIN_SPLIT_MIN_MM."""
    dx = b[0] - a[0]
    dy = b[1] - a[1]
    dist = math.hypot(dx, dy)
    if dist < 1e-6:
        return []
    if dist <= SATIN_SPLIT_MIN_MM:
        return [b]
    if dist <= SATIN_SPLIT_MAX_MM:
        frac = SATIN_SPLIT_FRACTIONS[row_idx % len(SATIN_SPLIT_FRACTIONS)]
        if alternate_dir and row_idx % 2 == 1:
            frac = 1.0 - frac
        max_frac = min(0.85, MAX_STITCH_MM / dist)
        min_frac = max(0.15, 1.0 - max_frac)
        frac = min(max(frac, min_frac), max_frac)
        mid = (a[0] + dx * frac, a[1] + dy * frac)
        return [mid, b]
    n = max(2, math.ceil(dist / 5.5))
    phase_offsets = (-0.15, 0.15, 0.0)
    offset = phase_offsets[row_idx % len(phase_offsets)]
    if alternate_dir and row_idx % 2 == 1:
        offset = -offset
    pts = []
    for i in range(1, n):
        t = (i + offset) / n
        t = min(max(t, (i - 0.45) / n), (i + 0.45) / n)
        pts.append((a[0] + dx * t, a[1] + dy * t))
    pts.append(b)
    safe_pts = []
    prev = a
    for pt in pts:
        if math.hypot(pt[0] - prev[0], pt[1] - prev[1]) > MAX_STITCH_MM:
            safe_pts.extend(_subdivide_segment(prev, pt, SATIN_SPLIT_MIN_MM))
        else:
            safe_pts.append(pt)
        prev = pt
    return safe_pts


def _sample_satin_rail(rail_pts, min_step=1.6, max_step=2.2):
    """Subsample a satin underlay rail polyline to running-stitch steps."""
    if not rail_pts:
        return []
    out = [rail_pts[0]]
    prev = rail_pts[0]
    for nxt in rail_pts[1:]:
        if math.hypot(nxt[0] - prev[0], nxt[1] - prev[1]) >= min_step:
            out.extend(_subdivide_segment(prev, nxt, max_step))
            prev = nxt
    if prev != rail_pts[-1]:
        out.extend(_subdivide_segment(prev, rail_pts[-1], max_step))
    return out


def _build_satin_zigzag(rail_a, rail_b, step_y_mm=2.4, start_on_b=False):
    """Generate sparse zig-zag underlay points along paired inset rails."""
    n = len(rail_a)
    if n < 2:
        return []
    indices = [0]
    last_y = rail_a[0][1]
    for i in range(1, n - 1):
        if abs(rail_a[i][1] - last_y) >= step_y_mm:
            indices.append(i)
            last_y = rail_a[i][1]
    if indices[-1] != n - 1:
        indices.append(n - 1)
    pts = []
    for k, idx in enumerate(indices):
        use_b = (k % 2 == 0) if start_on_b else (k % 2 == 1)
        target = rail_b[idx] if use_b else rail_a[idx]
        if not pts:
            pts.append(target)
        else:
            pts.extend(_subdivide_segment(pts[-1], target, SATIN_SPLIT_MIN_MM))
    return pts


def _build_satin_underlay_waypoints(block, mode):
    """Build underlay waypoints for a monotone satin block (always starting at block[-1]
    and ending at block[0] so underlay strictly precedes cover with 0 TRIM)."""
    rail_left = [(x0 + min(0.55, 0.22 * (x1 - x0)), y) for _, y, x0, x1 in block]
    rail_right = [(x1 - min(0.55, 0.22 * (x1 - x0)), y) for _, y, x0, x1 in block]
    center = [(0.5 * (x0 + x1), y) for _, y, x0, x1 in block]

    if mode == "center" or len(block) < 4:
        return _sample_satin_rail(center[::-1])

    pts = _sample_satin_rail(rail_left[::-1])
    pts.extend(_subdivide_segment(pts[-1], rail_right[0], 1.4))
    right_down = _sample_satin_rail(rail_right)
    pts.extend(right_down[1:])

    if mode == "edge":
        pts.extend(_subdivide_segment(pts[-1], center[-1], 1.4))
        center_up = _sample_satin_rail(center[::-1])
        pts.extend(center_up[1:])
        return pts

    if mode == "edge_zigzag":
        zz_up = _build_satin_zigzag(rail_left[::-1], rail_right[::-1], step_y_mm=2.4, start_on_b=True)
        if len(zz_up) >= 2:
            pts.extend(_subdivide_segment(pts[-1], zz_up[0], 1.4))
            pts.extend(zz_up[1:])
        return pts

    # double_zigzag: Edge Run + Center Run + forward & reverse zig-zag passes
    pts.extend(_subdivide_segment(pts[-1], center[-1], 1.4))
    center_up = _sample_satin_rail(center[::-1])
    pts.extend(center_up[1:])
    zz_down = _build_satin_zigzag(rail_left, rail_right, step_y_mm=2.4, start_on_b=False)
    if len(zz_down) >= 2:
        pts.extend(_subdivide_segment(pts[-1], zz_down[0], 1.4))
        pts.extend(zz_down[1:])
    zz_up = _build_satin_zigzag(rail_left[::-1], rail_right[::-1], step_y_mm=2.4, start_on_b=True)
    if len(zz_up) >= 2:
        pts.extend(_subdivide_segment(pts[-1], zz_up[0], 1.4))
        pts.extend(zz_up[1:])
    return pts


def _satin_region_blocks_mm(outline, holes, angle_deg, row_step_mm=DEFAULT_SATIN_STEP_MM, *,
                            underlay=None, pull_mm=0, protect_turns=False, progression="auto",
                            satin_underlay="auto", prev_exit_xy=None, next_outline=None,
                            phase_out=None):
    loops = [_rotate_points(outline, -angle_deg)]
    for hole in holes:
        if len(hole) >= 3:
            loops.append(_rotate_points(hole, -angle_deg))
    all_y = loops[0][:, 1]
    y_min, y_max = float(all_y.min()), float(all_y.max())
    if y_max - y_min < 0.10:
        return []
    prep = _PreparedLoops(loops)
    span_y = y_max - y_min
    if underlay is None and progression == "auto" and span_y < 2.4:
        margin = min(0.08, span_y * 0.15)
        usable = max(0.0, span_y - 2.0 * margin)
        n_rows = max(2, round(usable / row_step_mm) + 1)
        ys = np.linspace(y_min + margin, y_max - margin, n_rows, dtype=np.float64)
    else:
        ys = _aligned_scanlines(y_min, y_max, row_step_mm)
    normal = -math.sin(math.radians(angle_deg)) if progression == "left_to_right" else math.cos(math.radians(angle_deg))
    if progression != "auto" and normal < -1e-7:
        ys = ys[::-1]
    rows = []
    for row_idx, y in enumerate(ys):
        intervals = prep.scanline_intervals(float(y))
        if intervals:
            rows.append((row_idx, float(y), intervals))
    if not rows:
        # A tapered detail can miss every preset row even when its center is sewable.
        y = (y_min + y_max) / 2.0
        intervals = prep.scanline_intervals(y)
        if intervals:
            rows.append((0, y, intervals))
    cover_edges = {}
    if pull_mm:
        # Keep the underlay based on the original (uncompensated) geometry.
        cover_edges = {(row, a, b): (left, right)
                       for row, y, intervals in rows
                       for (a, b), (left, right) in zip(intervals, prep.scanline_intervals(y, pull_mm))}
    blocks = _group_monotone_blocks(rows)
    rot_prev = tuple(_rotate_points([prev_exit_xy], -angle_deg)[0]) if prev_exit_xy is not None else None
    rot_next_arr = (
        _rotate_points(next_outline, -angle_deg)
        if (next_outline is not None and len(next_outline) >= 1)
        else None
    )
    track_phases = phase_out is not None
    raw_paths = []
    raw_phases = [] if track_phases else None
    for block in blocks:
        pts_rot = []
        phases_rot = [] if track_phases else None
        block_span = abs(block[-1][1] - block[0][1]) if len(block) >= 2 else 0.0
        block_area = sum((x1 - x0) * row_step_mm for _, _, x0, x1 in block)
        is_micro_satin = (underlay is None) and (block_span < 2.4 or block_area < 4.5)

        if underlay is not False and not is_micro_satin and len(block) >= (2 if underlay else 4):
            med_w = float(np.median([x1 - x0 for _, _, x0, x1 in block]))
            if satin_underlay == "center" or (satin_underlay == "auto" and med_w < 2.8):
                mode = "center"
            elif satin_underlay == "edge" or (satin_underlay == "auto" and med_w <= 4.5):
                mode = "edge"
            elif satin_underlay == "edge_zigzag" or (satin_underlay == "auto" and med_w > 4.5):
                mode = "edge_zigzag"
            elif satin_underlay == "double_zigzag":
                mode = "double_zigzag"
            else:
                mode = "center"
            u_waypoints = _build_satin_underlay_waypoints(block, mode)
            if u_waypoints:
                pts_rot.append(u_waypoints[0])
                if track_phases:
                    phases_rot.append(PHASE_UNDERLAY)
                for nxt in u_waypoints[1:]:
                    if math.hypot(nxt[0] - pts_rot[-1][0], nxt[1] - pts_rot[-1][1]) < 1e-6:
                        continue
                    if protect_turns and not prep.segment_inside(pts_rot[-1], nxt, step_mm=0.25):
                        if len(pts_rot) >= 2:
                            raw_paths.append(pts_rot)
                            if track_phases:
                                raw_phases.append(phases_rot)
                        pts_rot = [nxt]
                        if track_phases:
                            phases_rot = [PHASE_UNDERLAY]
                    else:
                        pts_rot.append(nxt)
                        if track_phases:
                            phases_rot.append(PHASE_UNDERLAY)

        rev_sweep = False
        flip_lr = False
        if (
            is_micro_satin
            and not pts_rot
            and progression == "auto"
            and (rot_prev is not None or rot_next_arr is not None)
        ):
            def _row_bounds(entry_row):
                r, y, ax0, ax1 = entry_row
                if pull_mm:
                    ax0, ax1 = cover_edges[(r, ax0, ax1)]
                return y, ax0, ax1

            y_a, ax0, ax1 = _row_bounds(block[0])
            y_b, bx0, bx1 = _row_bounds(block[-1])
            best_score = None
            for cand_rev in (False, True):
                ey, ex0, ex1 = (y_b, bx0, bx1) if cand_rev else (y_a, ax0, ax1)
                xy, xx0, xx1 = (y_a, ax0, ax1) if cand_rev else (y_b, bx0, bx1)
                for cand_flip in (False, True):
                    ep = (ex1, ey) if cand_flip else (ex0, ey)
                    xp = (xx0, xy) if cand_flip else (xx1, xy)
                    d_in = math.hypot(ep[0] - rot_prev[0], ep[1] - rot_prev[1]) if rot_prev is not None else 0.0
                    d_out = (
                        float(np.sqrt(np.min((rot_next_arr[:, 0] - xp[0]) ** 2 + (rot_next_arr[:, 1] - xp[1]) ** 2)))
                        if rot_next_arr is not None
                        else 0.0
                    )
                    trim_pen = (
                        (1 if (rot_prev is not None and d_in > TRIM_THRESHOLD_MM) else 0)
                        + (1 if (rot_next_arr is not None and d_out > TRIM_THRESHOLD_MM) else 0)
                    )
                    score = (trim_pen, d_in + d_out)
                    if best_score is None or score < best_score:
                        best_score = score
                        rev_sweep, flip_lr = cand_rev, cand_flip

        iter_block = block[::-1] if rev_sweep else block
        for row_idx_in_block, (row, y, x0, x1) in enumerate(iter_block):
            if pull_mm:
                x0, x1 = cover_edges[(row, x0, x1)]
            first_pt = (x1, y) if flip_lr else (x0, y)
            second_pt = (x0, y) if flip_lr else (x1, y)
            if (pts_rot and protect_turns
                    and not prep.segment_inside(pts_rot[-1], first_pt, step_mm=0.25, pull_mm=pull_mm)):
                if len(pts_rot) >= 2:
                    raw_paths.append(pts_rot)
                    if track_phases:
                        raw_phases.append(phases_rot)
                pts_rot = []
                if track_phases:
                    phases_rot = []
            if pts_rot:
                span_in = _emit_satin_span(pts_rot[-1], first_pt, row_idx_in_block * 2, alternate_dir=True)
                pts_rot.extend(span_in)
                if track_phases:
                    # Transition span from underlay exit to first cover rail is ambiguous travel;
                    # subsequent cover-to-cover return spans belong to cover.
                    span_in_tag = PHASE_UNKNOWN if phases_rot[-1] == PHASE_UNDERLAY else PHASE_COVER
                    phases_rot.extend([span_in_tag] * len(span_in))
            else:
                pts_rot.append(first_pt)
                if track_phases:
                    phases_rot.append(PHASE_COVER)
            span_out = _emit_satin_span(first_pt, second_pt, row_idx_in_block * 2 + 1, alternate_dir=True)
            pts_rot.extend(span_out)
            if track_phases:
                phases_rot.extend([PHASE_COVER] * len(span_out))
        if len(pts_rot) >= 2:
            raw_paths.append(pts_rot)
            if track_phases:
                raw_phases.append(phases_rot)
    # Preserve underlay-before-cover orientation on structured satin blocks.
    chained = _chain_blocks_inside_polygon(
        raw_paths,
        loops,
        allow_reverse=False,
        pull_mm=pull_mm,
        ordered=progression != "auto",
        prepared=prep,
        path_phases=raw_phases,
        merged_phases_out=phase_out,
    )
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
    for seg_idx, nxt in enumerate(arr[1:]):
        nxt_pt = (float(nxt[0]), float(nxt[1]))
        if math.hypot(nxt_pt[0] - out[-1][0], nxt_pt[1] - out[-1][1]) > SATIN_SPLIT_MIN_MM:
            out.extend(_emit_satin_span(out[-1], nxt_pt, seg_idx, alternate_dir=True))
        else:
            out.extend(_subdivide_segment(out[-1], nxt_pt, MAX_STITCH_MM))
    return [np.asarray(out, dtype=np.float64)]


def _shape_stitch_paths(
    shape,
    tatami_row_spacing_mm,
    settings=None,
    *,
    satin_row_spacing_mm=DEFAULT_SATIN_STEP_MM,
    default_pull_compensation_mm=0.0,
    underlay_row_spacing_mm=UNDERLAY_ROW_MM,
    underlay_angle_offset_deg=90.0,
    satin_underlay="auto",
    prev_exit_xy=None,
    next_outline=None,
    phase_out=None,
):
    if shape.needle_path and settings is None:
        result = _needle_path_mm(shape.needle_path)
        if phase_out is not None:
            # Precomputed needle_path combines centerline/satin without per-point phase tags;
            # leave provenance Unknown rather than guessing.
            phase_out.extend([[PHASE_UNKNOWN] * len(p) for p in result])
        return result
    edited = settings is not None
    settings = settings or StitchSettings()
    if shape.stitch == "RUN":
        result = _run_path_mm(shape.outline, settings.spacing_mm or DEFAULT_RUN_STEP_MM)
        if phase_out is not None:
            phase_out.extend([[PHASE_COVER] * len(p) for p in result])
        return result
    angle = settings.angle_degrees
    if angle is None and settings.progression != "auto":
        angle = 90 if settings.progression == "left_to_right" else 0
    if angle is not None:
        shape = replace(shape, angle=angle)
    pull = (
        settings.pull_compensation_mm
        if settings.pull_compensation_mm is not None
        else default_pull_compensation_mm
    )
    if shape.stitch == "SATIN":
        default_spacing = satin_row_spacing_mm
        return _satin_region_blocks_mm(
            shape.outline,
            shape.holes,
            shape.angle,
            settings.spacing_mm or default_spacing,
            underlay=settings.underlay,
            pull_mm=pull,
            protect_turns=edited or bool(shape.holes),
            progression=settings.progression,
            satin_underlay=satin_underlay,
            prev_exit_xy=prev_exit_xy,
            next_outline=next_outline,
            phase_out=phase_out,
        )

    effective_progression = settings.progression
    if effective_progression == "auto":
        rad = math.radians(shape.angle)
        effective_progression = "top_to_bottom" if abs(math.cos(rad)) >= abs(math.sin(rad)) else "left_to_right"

    precomputed_inset = _inset_polygon_components(
        shape.outline, shape.holes, inset_mm=UNDERLAY_INSET_MM, grid_mm=UNDERLAY_GRID_MM
    )
    all_inset_loops = []
    for outer_loop, hole_loops, _ in precomputed_inset[0]:
        all_inset_loops.append(outer_loop)
        all_inset_loops.extend(hole_loops)
    cover = _tatami_blocks_mm(
        shape.outline,
        shape.holes,
        shape.angle,
        row_step_mm=settings.spacing_mm or tatami_row_spacing_mm,
        pull_mm=pull,
        protect_turns=True,
        progression=effective_progression,
        edge_travel=True,
        inset_loops=all_inset_loops or None,
    )
    if not cover or settings.underlay is False:
        if phase_out is not None:
            phase_out.extend([[PHASE_COVER] * len(p) for p in cover])
        return cover
    underlay = _tatami_underlay_paths(
        shape,
        force=settings.underlay is True,
        underlay_row_mm=underlay_row_spacing_mm,
        angle_offset_deg=underlay_angle_offset_deg,
        include_edge_run=True,
        prev_exit_xy=prev_exit_xy,
        _precomputed_inset=precomputed_inset,
    )
    if not underlay and settings.underlay is True:
        underlay = _tatami_blocks_mm(
            shape.outline,
            shape.holes,
            shape.angle + underlay_angle_offset_deg,
            row_step_mm=underlay_row_spacing_mm,
            stitch_len_mm=3.2,
            underlay=True,
            edge_travel=True,
            inset_loops=all_inset_loops or None,
        )
    if not underlay:
        if phase_out is not None:
            phase_out.extend([[PHASE_COVER] * len(p) for p in cover])
        return cover

    loops = [shape.outline, *shape.holes]
    rot_loops = [_rotate_points(lp, -shape.angle) for lp in loops]
    rot_inset = (
        [_rotate_points(lp, -shape.angle) for lp in all_inset_loops if len(lp) >= 3]
        if all_inset_loops
        else None
    )
    rot_prep = _PreparedLoops(rot_loops)
    if len(underlay) > 1:
        rot_underlay = [_rotate_points(p, -shape.angle) for p in underlay]
        rot_underlay = _chain_blocks_inside_polygon(
            rot_underlay,
            rot_loops,
            max_travel_mm=6,
            allow_reverse=False,
            ordered=True,
            edge_travel=True,
            inset_loops=rot_inset,
            prepared=rot_prep,
        )
        underlay = [_rotate_points(p, shape.angle) for p in rot_underlay]
    end, start = underlay[-1][-1], cover[0][0]
    rot_end = tuple(_rotate_points([end], -shape.angle)[0])
    rot_start = tuple(_rotate_points([start], -shape.angle)[0])
    rot_join = _edge_travel_path(
        rot_end,
        rot_start,
        rot_loops,
        inset_loops=rot_inset,
        step_mm=2.2,
        pull_mm=pull,
        prepared=rot_prep,
    )
    if rot_join is not None:
        if rot_join:
            join = _rotate_points(rot_join, shape.angle)
            join[-1] = np.asarray(start, dtype=np.float64)
            joined = np.vstack((
                np.asarray(underlay[-1], dtype=np.float64),
                join,
                np.asarray(cover[0][1:], dtype=np.float64),
            ))
            joined_phases = (
                [PHASE_UNDERLAY] * len(underlay[-1])
                + [PHASE_UNKNOWN] * len(join)
                + [PHASE_COVER] * len(cover[0][1:])
            )
        else:
            joined = np.vstack((
                np.asarray(underlay[-1], dtype=np.float64),
                np.asarray(cover[0][1:], dtype=np.float64),
            ))
            joined_phases = (
                [PHASE_UNDERLAY] * len(underlay[-1])
                + [PHASE_COVER] * len(cover[0][1:])
            )
        if phase_out is not None:
            phase_out.extend([[PHASE_UNDERLAY] * len(p) for p in underlay[:-1]])
            phase_out.append(joined_phases)
            phase_out.extend([[PHASE_COVER] * len(p) for p in cover[1:]])
        return underlay[:-1] + [joined] + cover[1:]
    if phase_out is not None:
        phase_out.extend([[PHASE_UNDERLAY] * len(p) for p in underlay])
        phase_out.extend([[PHASE_COVER] * len(p) for p in cover])
    return underlay + cover


def _emit_stitch(pattern, last_emitted, x, y, *, phase_trace=None, block_index=0, phase=PHASE_UNKNOWN):
    """Emit a STITCH only when coordinates move, preventing zero-length duplicate STITCH commands."""
    pt = (int(x), int(y))
    if last_emitted is not None and pt == last_emitted:
        return last_emitted
    pattern.add_stitch_absolute(STITCH, pt[0], pt[1])
    if phase_trace is not None:
        phase_trace.append((block_index, pt[0], pt[1], phase))
    return pt


def _add_lock_stitches(pattern, last_emitted, start_xy, next_xy, *, phase_trace=None, block_index=0, phase=PHASE_UNKNOWN):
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
    last_emitted = _emit_stitch(pattern, last_emitted, lx, ly,
                                phase_trace=phase_trace, block_index=block_index, phase=phase)
    last_emitted = _emit_stitch(pattern, last_emitted, sx, sy,
                                phase_trace=phase_trace, block_index=block_index, phase=phase)
    return last_emitted


def _quantized_paths(paths, *, path_phases=None, phases_out=None):
    track_phases = path_phases is not None and phases_out is not None
    result = []
    for path_idx, path in enumerate(paths):
        points = []
        q_phases = [] if track_phases else None
        raw_phases = path_phases[path_idx] if track_phases else None
        for pt_idx, (x, y) in enumerate(np.rint(np.asarray(path, dtype=np.float64) * UNITS_PER_MM).astype(int)):
            point = (int(x), int(y))
            if not points or points[-1] != point:
                points.append(point)
                if track_phases:
                    q_phases.append(raw_phases[pt_idx])
        if len(points) >= 2:
            result.append(points)
            if track_phases:
                phases_out.append(q_phases)
    return result


def _thin_satin_centerline(shape):
    """Recover one thread-width feature whose long axis stays in the original fill."""
    if shape.stitch != "SATIN" or shape.holes or len(shape.outline) < 3:
        return []
    outline = np.asarray(shape.outline, dtype=np.float32)
    box = cv2.boxPoints(cv2.minAreaRect(outline))
    axes = np.roll(box, -1, axis=0) - box
    lengths = np.linalg.norm(axes, axis=1)
    short, long = float(lengths.min()), float(lengths.max())
    if not 0 < short <= 0.35 or long < max(0.60, 4 * short):
        return []

    dx, dy = axes[lengths.argmax()]
    angle = math.degrees(math.atan2(float(dy), float(dx)))
    rotated = _rotate_points(shape.outline, -angle)
    y = (float(rotated[:, 1].min()) + float(rotated[:, 1].max())) / 2
    intervals = _PreparedLoops([rotated]).scanline_intervals(y)
    if not intervals:
        return []
    left, right = max(intervals, key=lambda pair: pair[1] - pair[0])
    if right - left < 0.8 * long:
        return []
    centerline = _rotate_points(((left, y), (right, y)), angle)
    return _quantized_paths(_run_path_mm(centerline))


def _chain_run_paths(paths):
    """Order same-color RUN paths by nearest endpoint and join when their grid endpoints coincide."""
    if len(paths) <= 1:
        return paths
    remaining = list(paths[1:])
    chained = [list(paths[0])]
    while remaining:
        end_pt = chained[-1][-1]
        best_i, best_rev, best_d = 0, False, float("inf")
        for idx, cand in enumerate(remaining):
            d0 = math.dist(cand[0], end_pt)
            d1 = math.dist(cand[-1], end_pt)
            if d0 < best_d:
                best_i, best_rev, best_d = idx, False, d0
            if d1 < best_d:
                best_i, best_rev, best_d = idx, True, d1
        nxt = remaining.pop(best_i)
        if best_rev:
            nxt = nxt[::-1]
        if nxt[0] == end_pt:
            chained[-1].extend(nxt[1:])
        else:
            chained.append(list(nxt))
    return chained


@dataclass(frozen=True)
class PesExportDiagnostic:
    code: str
    region: int
    color: str
    stitch: str
    effective_stitch: str | None
    reason: str
    action: str


class PesExportRejected(ValueError):
    def __init__(self, message, *, region=None, color=None, diagnostics=()):
        super().__init__(message)
        self.region = region
        self.color = color
        self.diagnostics = tuple(diagnostics)


class EmptyTatamiRegion(PesExportRejected):
    code = "pes_empty_tatami"

    def __init__(self, region, color=None, *, diagnostics=()):
        label = f"{region} ({color})" if color else str(region)
        super().__init__(
            f"Vùng Tatami {label} không có mũi hợp lệ trong lưới PES. Hãy tăng khổ hoặc chỉnh vùng.",
            region=region, color=color, diagnostics=diagnostics,
        )


class EmptyEditedRegion(PesExportRejected):
    code = "pes_empty_edited_region"

    def __init__(self, region, color=None, *, diagnostics=()):
        label = f"{region} ({color})" if color else str(region)
        super().__init__(
            f"Vùng {label} không có mũi hợp lệ với thông số đã chỉnh. Hãy tăng khổ hoặc chỉnh vùng.",
            region=region, color=color, diagnostics=diagnostics,
        )


class NoValidPesStitches(PesExportRejected):
    code = "pes_no_valid_stitches"

    def __init__(self, diagnostics):
        diagnostics = tuple(diagnostics)
        labels = ", ".join(dict.fromkeys(f"{item.region} ({item.color})" for item in diagnostics))
        detail = f" Kiểm tra vùng {labels}." if labels else ""
        first = diagnostics[0] if diagnostics else None
        super().__init__(
            f"Mẫu không có mũi thêu hợp lệ trong lưới PES 0,1 mm.{detail} Hãy tăng khổ hoặc chỉnh vùng.",
            region=first.region if first else None, color=first.color if first else None, diagnostics=diagnostics,
        )


class PartialPesExportBlocked(PesExportRejected):
    code = "pes_partial_export_blocked"

    def __init__(self, first_omitted, diagnostics):
        super().__init__(
            "Một số đối tượng không có mũi hợp lệ trong lưới PES. Hãy tăng khổ, chỉnh vùng hoặc duyệt xuất một phần.",
            region=first_omitted.region, color=first_omitted.color, diagnostics=diagnostics,
        )


def _check_exportable_paths(groups, diagnostics, region_settings, *, allow_partial, legacy_tatami_error):
    omitted = [item for item in diagnostics if item.code == "pes_region_omitted"]
    edited = next((item for item in omitted if item.region in region_settings), None)
    if edited:
        raise EmptyEditedRegion(edited.region, edited.color, diagnostics=diagnostics)
    if omitted and not allow_partial:
        tatami = next((item for item in omitted if item.stitch == "TATAMI"), None)
        if legacy_tatami_error and tatami:
            raise EmptyTatamiRegion(tatami.region, tatami.color, diagnostics=diagnostics)
    if not any(paths for _, paths in groups):
        raise NoValidPesStitches(diagnostics)
    if omitted and not allow_partial:
        raise PartialPesExportBlocked(omitted[0], diagnostics)


def build_pes_pattern(
    shapes,
    *,
    tatami_row_spacing_mm=None,
    satin_row_spacing_mm=None,
    default_pull_compensation_mm=None,
    underlay_row_spacing_mm=None,
    underlay_angle_offset_deg=None,
    satin_underlay=None,
    fabric_profile=None,
    require_tatami_stitches=False,
    region_settings=None,
    diagnostics=None,
    allow_partial=False,
    phase_trace=None,
):
    """Build a Brother PES v6 EmbPattern directly from planned Shapes."""
    if type(allow_partial) is not bool:
        raise ValueError("allow_partial must be a boolean.")
    profile = _resolve_fabric_profile(fabric_profile)
    eff_tatami = (
        tatami_row_spacing_mm
        if tatami_row_spacing_mm is not None
        else (profile.tatami_spacing_mm if profile is not None else DEFAULT_ROW_STEP_MM)
    )
    eff_satin = (
        satin_row_spacing_mm
        if satin_row_spacing_mm is not None
        else (profile.satin_spacing_mm if profile is not None else DEFAULT_SATIN_STEP_MM)
    )
    eff_pull = (
        default_pull_compensation_mm
        if default_pull_compensation_mm is not None
        else (profile.pull_compensation_mm if profile is not None else 0.0)
    )
    eff_underlay_row = (
        underlay_row_spacing_mm
        if underlay_row_spacing_mm is not None
        else (profile.underlay_row_spacing_mm if profile is not None else UNDERLAY_ROW_MM)
    )
    eff_underlay_offset = (
        underlay_angle_offset_deg
        if underlay_angle_offset_deg is not None
        else (profile.underlay_angle_offset_deg if profile is not None else 90.0)
    )
    eff_satin_underlay = (
        satin_underlay
        if satin_underlay is not None
        else (profile.satin_underlay if profile is not None else "auto")
    )

    pattern = EmbPattern()
    current_color = None
    last_xy = None
    last_emitted = None
    region_settings = region_settings or {}
    diagnostics = [] if diagnostics is None else diagnostics
    first_diagnostic = len(diagnostics)
    track_phases = phase_trace is not None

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

    def grid_paths(shape, *, next_outline=None, phases_out=None):
        settings = region_settings.get(shape.region)
        raw_phases = [] if phases_out is not None else None
        paths = _shape_stitch_paths(
            shape,
            eff_tatami,
            settings,
            satin_row_spacing_mm=eff_satin,
            default_pull_compensation_mm=eff_pull,
            underlay_row_spacing_mm=eff_underlay_row,
            underlay_angle_offset_deg=eff_underlay_offset,
            satin_underlay=eff_satin_underlay,
            prev_exit_xy=prev_exit_xy,
            next_outline=next_outline,
            phase_out=raw_phases,
        )
        valid = _quantized_paths(paths, path_phases=raw_phases, phases_out=phases_out)
        if valid:
            return valid
        if phases_out is not None:
            phases_out.clear()
        reason = "no_grid_motion" if paths or shape.stitch == "RUN" else "no_fill_rows"
        fallback = _thin_satin_centerline(shape) if settings is None else []
        if fallback:
            diagnostics.append(PesExportDiagnostic(
                "pes_stitch_fallback", shape.region, shape.color, shape.stitch,
                "RUN", reason, "review_fallback",
            ))
            if phases_out is not None:
                phases_out.extend([[PHASE_COVER] * len(p) for p in fallback])
            return fallback
        diagnostics.append(PesExportDiagnostic(
            "pes_region_omitted", shape.region, shape.color, shape.stitch,
            None, reason, "increase_size_or_edit_region",
        ))
        return []

    # Pre-collect contiguous RUN groups of the same color so endpoints chain smoothly.
    grouped_entries = []
    grouped_phases = [] if track_phases else None
    prev_color = None
    prev_exit_xy = None
    i = 0
    while i < len(shapes):
        shape = shapes[i]
        if shape.color != prev_color:
            prev_exit_xy = None
            prev_color = shape.color
        if not shape.needle_path and shape.stitch == "RUN":
            run_paths = []
            color = shape.color
            while i < len(shapes) and not shapes[i].needle_path and shapes[i].stitch == "RUN" and shapes[i].color == color:
                run_paths.extend(grid_paths(shapes[i]))
                i += 1
            chained_runs = _chain_run_paths(run_paths)
            if chained_runs and len(chained_runs[-1]) >= 1:
                prev_exit_xy = tuple(axis / UNITS_PER_MM for axis in chained_runs[-1][-1])
            grouped_entries.append((color, chained_runs))
            if track_phases:
                grouped_phases.append([[PHASE_COVER] * len(p) for p in chained_runs])
        else:
            next_outline = (
                shapes[i + 1].outline
                if (i + 1 < len(shapes) and shapes[i + 1].color == shape.color)
                else None
            )
            shape_phases = [] if track_phases else None
            paths = grid_paths(shape, next_outline=next_outline, phases_out=shape_phases)
            if paths:
                prev_exit_xy = tuple(axis / UNITS_PER_MM for axis in paths[-1][-1])
            grouped_entries.append((shape.color, paths))
            if track_phases:
                grouped_phases.append(shape_phases)
            i += 1

    _check_exportable_paths(grouped_entries, diagnostics[first_diagnostic:], region_settings,
                            allow_partial=allow_partial, legacy_tatami_error=require_tatami_stitches)
    max_units = MAX_STITCH_MM * UNITS_PER_MM
    block_index = 0
    for entry_idx, (color, stitch_paths) in enumerate(grouped_entries):
        if not stitch_paths:
            continue
        if current_color is None:
            pattern.add_thread(EmbThread(_hex_to_rgb_int(color)))
            current_color = color
        elif color != current_color:
            if last_xy is not None:
                pattern.add_command(TRIM)
            pattern.add_command(COLOR_CHANGE)
            block_index += 1
            pattern.add_thread(EmbThread(_hex_to_rgb_int(color)))
            current_color = color
            last_xy = None
            last_emitted = None

        entry_phases = grouped_phases[entry_idx] if track_phases else None
        for path_idx, pts in enumerate(stitch_paths):
            pts_phases = entry_phases[path_idx] if entry_phases is not None else None
            start_phase = pts_phases[1] if (pts_phases is not None and len(pts_phases) > 1) else PHASE_UNKNOWN
            start_xy = pts[0]
            if start_xy != last_xy:
                if last_xy is not None and math.dist(start_xy, last_xy) > TRIM_THRESHOLD_MM * UNITS_PER_MM:
                    pattern.add_command(TRIM)
                pattern.add_stitch_absolute(JUMP, start_xy[0], start_xy[1])
                last_emitted = None

            last_emitted = _emit_stitch(
                pattern, last_emitted, start_xy[0], start_xy[1],
                phase_trace=phase_trace, block_index=block_index, phase=start_phase,
            )
            last_emitted = _add_lock_stitches(
                pattern, last_emitted, start_xy, pts[1],
                phase_trace=phase_trace, block_index=block_index, phase=start_phase,
            )
            prev = start_xy
            for pt_idx, (xi, yi) in enumerate(pts[1:], 1):
                if (xi, yi) == prev:
                    continue
                seg_phase = pts_phases[pt_idx] if pts_phases is not None else PHASE_UNKNOWN
                dist_u = math.hypot(xi - prev[0], yi - prev[1])
                if dist_u > max_units:
                    steps = math.ceil(dist_u / max_units)
                    for step_idx in range(1, steps + 1):
                        sx = round(prev[0] + (xi - prev[0]) * step_idx / steps)
                        sy = round(prev[1] + (yi - prev[1]) * step_idx / steps)
                        last_emitted = _emit_stitch(
                            pattern, last_emitted, sx, sy,
                            phase_trace=phase_trace, block_index=block_index, phase=seg_phase,
                        )
                else:
                    last_emitted = _emit_stitch(
                        pattern, last_emitted, xi, yi,
                        phase_trace=phase_trace, block_index=block_index, phase=seg_phase,
                    )
                prev = (xi, yi)
            end_phase = pts_phases[-1] if (pts_phases is not None and pts_phases) else PHASE_UNKNOWN
            last_emitted = _add_lock_stitches(
                pattern, last_emitted, prev, pts[-2],
                phase_trace=phase_trace, block_index=block_index, phase=end_phase,
            )
            last_xy = prev

    pattern.add_command(END)
    return pattern


def export_pes(
    shapes,
    output_path,
    *,
    require_stitches=False,
    tatami_row_spacing_mm=None,
    satin_row_spacing_mm=None,
    default_pull_compensation_mm=None,
    underlay_row_spacing_mm=None,
    underlay_angle_offset_deg=None,
    satin_underlay=None,
    fabric_profile=None,
    region_settings=None,
    diagnostics=None,
    allow_partial=False,
    phase_trace=None,
):
    """Write planned shapes to a Brother PES v6 file (preserving exact 24-bit RGB threads)."""
    output_path = Path(output_path)
    notices = [] if diagnostics is None else diagnostics
    pattern = build_pes_pattern(
        shapes,
        tatami_row_spacing_mm=tatami_row_spacing_mm,
        satin_row_spacing_mm=satin_row_spacing_mm,
        default_pull_compensation_mm=default_pull_compensation_mm,
        underlay_row_spacing_mm=underlay_row_spacing_mm,
        underlay_angle_offset_deg=underlay_angle_offset_deg,
        satin_underlay=satin_underlay,
        fabric_profile=fabric_profile,
        require_tatami_stitches=require_stitches,
        region_settings=region_settings,
        diagnostics=notices,
        allow_partial=allow_partial,
        phase_trace=phase_trace,
    )
    if diagnostics is None:
        for notice in notices:
            detail = (
                f"đổi sang {notice.effective_stitch}; hãy kiểm tra bản xem lại."
                if notice.effective_stitch else "không có mũi hợp lệ; hãy tăng khổ hoặc chỉnh vùng."
            )
            warnings.warn(f"Vùng {notice.region} ({notice.color}, {notice.stitch}) {detail}", stacklevel=2)
    encoded = BytesIO()
    write_pes(pattern, encoded, {"version": 6})
    output_path.parent.mkdir(parents=True, exist_ok=True)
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
