"""Build editable outlines for the native digitizing tools in both applications."""

from dataclasses import asdict, dataclass, replace
import heapq
import math

import cv2
import numpy as np

from mau_theu import ArtworkError
from stitch_engine import (NORMAL_DESIGN_WIDTH_MM, artwork_regions, classify, model_for_artwork,
                           running_paths, skeleton_graph, vector_artwork_plan)


MIN_HOLE_AREA_MM2 = 0.20
# OpenCV RETR_CCOMP gives contourArea 2.0 for a 1-px pinhole and 4.0 for a 2-px pinhole,
# while a real 2x2-px hole is 7.0. Ignore 1-2 px raster speckles even when enlarged.
MIN_HOLE_CONTOUR_PX = 4.5


@dataclass(frozen=True)
class Shape:
    region: int
    stitch: str
    color: str
    outline: tuple
    holes: tuple = ()
    angle: float = 0.0
    needle_path: tuple = ()


def contours_of(mask):
    contours, links = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if links is None:
        return []
    families = [(contour, []) for contour in contours]
    for index, link in enumerate(links[0]):
        if link[3] >= 0:
            families[link[3]][1].append(contours[index])
    return [family for family, link in zip(families, links[0]) if link[3] == -1]


def pe_polygons(mask, min_hole_area):
    """Cut across holes so each PE outline is closed and has no hidden fill area."""
    stack = [(mask, 0)]
    while stack:
        part, dy = stack.pop()
        families = contours_of(part)
        holes = [hole for _, holes in families for hole in holes if cv2.contourArea(hole) >= min_hole_area]
        if not holes:
            for contour, _ in families:
                yield contour.reshape(-1, 2) + (0, dy), []
            continue
        hole = max(holes, key=cv2.contourArea)
        _, y, _, height = cv2.boundingRect(hole)
        middle = y + height // 2
        # Both sides include the cut row so they share a seam.
        stack.append((part[middle:, :], dy + middle))
        stack.append((part[:middle + 1, :], dy))


def trace_loop(contour, scale, hole=False, *, pes=False):
    contour = contour.reshape(-1, 2)
    area_px = cv2.contourArea(contour) if len(contour) >= 3 else 0.0
    if len(contour) < 3 or area_px * scale ** 2 < (MIN_HOLE_AREA_MM2 if hole else 0.04):
        return None
    if hole and area_px <= MIN_HOLE_CONTOUR_PX:
        return None
    perimeter = cv2.arcLength(contour, True)
    # Cap pixel-space simplification so shrinking to small mm widths does not turn smooth curves blocky.
    if pes:
        tolerance = min(max(0.45, 0.08 / scale), 0.95, max(0.45, 0.008 * perimeter))
    else:
        tolerance = min(max(0.6, 0.13 / scale), 1.25, max(0.6, 0.013 * perimeter))
    simplified = cv2.approxPolyDP(contour, tolerance, True).reshape(-1, 2)
    if len(simplified) < 3:
        simplified = contour
    return simplified


def angle_of(mask, satin):
    y, x = np.nonzero(mask)
    points = np.column_stack((x, y)).astype(np.float32)
    _, axes = cv2.PCACompute(points, mean=None, maxComponents=1)
    angle = math.degrees(math.atan2(float(axes[0, 1]), float(axes[0, 0])))
    return (angle + (90 if satin else 0)) % 180


def longest_satin_span(mask, angle, scale):
    """Measure contiguous runs along the intended stitch direction in millimeters."""
    h, w = mask.shape
    matrix = cv2.getRotationMatrix2D((0, 0), angle, 1)
    corners = np.array([[0, 0], [w, 0], [0, h], [w, h]]) @ matrix[:, :2].T
    matrix[:, 2] = 1 - np.floor(corners.min(axis=0))
    size = np.ceil(np.ptp(corners, axis=0)).astype(int) + 3
    horizontal = cv2.warpAffine(mask, matrix, tuple(size), flags=cv2.INTER_NEAREST)
    edges = np.nonzero(np.diff(np.pad(horizontal, ((0, 0), (1, 1))), axis=1))[1]
    return max(edges[1::2] - edges[::2], default=0) * scale


def terminal_satin(mask, scale):
    """Split a solid end of a small branched stroke at its narrow neck."""
    if not 8 <= max(mask.shape) * scale <= 20:
        return None
    for rotation in range(4):
        view = np.rot90(mask, rotation)
        spans = view.sum(axis=1)
        for row in range(2, len(view) // 2):
            width = spans[:row].max()
            if not (1.3 <= row * scale <= 5 and 3 <= width * scale <= 8
                    and 0 < spans[row] <= 0.4 * width):
                continue
            cap = view[:row + 1]
            columns = np.flatnonzero(cap.any(axis=0))
            if len(columns) < 2 or not np.all(np.diff(columns) == 1):
                continue
            # A solid satin column needs a single interval on each cross-section.
            bounds = [np.flatnonzero(cap[:, col]) for col in columns]
            if any(len(v) != v[-1] - v[0] + 1 for v in bounds):
                continue
            neck = np.flatnonzero(view[row])
            if len(neck) != neck[-1] - neck[0] + 1:
                continue
            xx = np.linspace(columns[0], columns[-1],
                             max(3, round((columns[-1] - columns[0]) * scale / 0.18) + 1))
            top = np.interp(xx, columns, [v[0] for v in bounds])
            bottom = np.interp(xx, columns, [v[-1] for v in bounds])
            if (bottom - top).max() * scale > 6.5:
                continue
            # Cover both halves towards the neck. Travel to the far bank under the
            # second half before sewing it, so no return thread lies over the satin.
            split = int(np.argmin(np.abs(xx - neck.mean())))
            left = np.arange(split + 1)
            right = np.arange(len(xx) - 1, split, -1)
            def stitches(indices):
                heights = np.where(np.arange(len(indices)) % 2, bottom[indices], top[indices])
                return np.column_stack((xx[indices], heights))
            travel = np.linspace(xx[split], xx[-1], max(2, math.ceil(width * scale / 1.5)))
            mid = np.interp(travel, columns, [(v[0] + v[-1]) / 2 for v in bounds])
            points = np.vstack((stitches(left), np.column_stack((travel, mid)), stitches(right),
                                (neck.mean(), row)))
            x, y = points.T
            h, w = mask.shape
            xy = np.column_stack(((x, y), (w-1-y, x), (w-1-x, h-1-y), (y, h-1-x))[rotation])
            # Keep fractional edge endpoints on the filled side of a raster stair.
            ix, iy = np.rint(xy).astype(int).T
            for i in np.flatnonzero(mask[iy, ix] == 0):
                left, top_y = max(0, ix[i]-1), max(0, iy[i]-1)
                rows, cols = np.nonzero(mask[top_y:iy[i]+2, left:ix[i]+2])
                choices = np.column_stack((cols + left, rows + top_y))
                if len(choices):
                    xy[i] = choices[np.argmin(np.linalg.norm(choices - xy[i], axis=1))]
            rest = view.copy()
            rest[:row] = 0
            return xy, np.rot90(rest, -rotation)
    return None


def _gauss_1d(values, sigma, closed=False):
    arr = values.astype(np.float32)
    if len(arr) < 3 or sigma <= 0.1:
        return arr.copy()
    n = len(arr) - 1 if closed else len(arr)
    if n < 3:
        return arr.copy()
    kernel = max(3, int(round(sigma * 6)) | 1)
    kernel = min(kernel, n if n % 2 == 1 else n - 1)
    if kernel < 3:
        return arr.copy()
    pad = kernel // 2 if closed else 0

    def blur_col(col):
        if closed:
            wrapped = np.pad(col[:-1], pad, mode="wrap")
            blurred = cv2.GaussianBlur(wrapped[:, None], (1, kernel), sigma,
                                       borderType=cv2.BORDER_REPLICATE).ravel()[pad:-pad]
            return np.append(blurred, blurred[0])
        return cv2.GaussianBlur(col[:, None], (1, kernel), sigma,
                                borderType=cv2.BORDER_REPLICATE).ravel()

    if arr.ndim == 1:
        return blur_col(arr)
    result = np.empty_like(arr, dtype=np.float32)
    for col in range(arr.shape[1]):
        result[:, col] = blur_col(arr[:, col])
    return result


def _taubin_smooth(points, sigma, closed=False, pin_ends=False):
    """Smooth a curve without shrinking curved rails inward."""
    arr = points.astype(np.float32)
    if len(arr) < 5 or sigma <= 0.1:
        return arr.copy()
    smoothed = _gauss_1d(arr, sigma, closed=closed)
    # Biharmonic pass restores arc radius lost to Gaussian curvature shrinkage.
    result = smoothed + 0.85 * (smoothed - _gauss_1d(smoothed, sigma, closed=closed))
    if pin_ends and not closed:
        taper = min(len(arr) // 2, max(2, int(round(sigma * 2.2))))
        weight = np.ones(len(arr), dtype=np.float32)
        ramp = np.linspace(0.0, 1.0, taper, dtype=np.float32)
        ramp = ramp * ramp * (3 - 2 * ramp)
        weight[:taper] = ramp
        weight[-taper:] = ramp[::-1]
        if arr.ndim == 2:
            weight = weight[:, None]
        return arr * (1 - weight) + result * weight
    return result


def _shorten_crowded_stitches(points, scale, min_bank_gap_mm=0.22):
    """Retract crowded inside-curve penetrations inward so consecutive stitches do not bunch."""
    out = points.astype(np.float32).copy()
    if len(out) < 4:
        return out
    min_gap_px = min_bank_gap_mm / scale
    shortened = np.zeros(len(out), dtype=bool)
    last_full = [out[0].copy(), out[1].copy()]
    streak = [0, 0]
    for i in range(2, len(out)):
        bank = i % 2
        prev_same = out[i - 2]
        dist_prev = float(np.linalg.norm(out[i] - prev_same))
        dist_full = float(np.linalg.norm(out[i] - last_full[bank]))
        opp_ref = 0.5 * (out[i - 1] + out[i + 1]) if i < len(out) - 1 else out[i - 1]
        span_vec = opp_ref - out[i]
        span = float(np.linalg.norm(span_vec))
        if (dist_prev < min_gap_px or dist_full < min_gap_px) and span * scale > 0.45:
            if shortened[i - 2] and dist_full >= min_gap_px and dist_prev >= min_gap_px:
                last_full[bank] = out[i].copy()
                streak[bank] = 0
                continue
            base_frac = 0.30 if streak[bank] % 2 == 0 else 0.46
            frac = min(0.50, max(base_frac, (min_gap_px * 1.15) / max(span, 1e-4)))
            if shortened[i - 2]:
                frac = 0.48 if streak[bank] % 2 == 1 else 0.26
            candidate = out[i] + frac * span_vec
            if float(np.linalg.norm(candidate - prev_same)) > dist_prev:
                out[i] = candidate
                shortened[i] = True
                streak[bank] += 1
                continue
        last_full[bank] = out[i].copy()
        streak[bank] = 0
    return out


def satin_rails(path, scale, field, radius, *, occupied=None, offset=(0, 0), bounds=None,
                min_width_mm=1.25, step_mm=0.18):
    closed = bool(np.allclose(path[0], path[-1]))
    raw_arc = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))]
    total_px = float(raw_arc[-1])
    if total_px < 1e-4:
        return path.astype(np.float32).copy()

    n_samples = max(4, math.ceil(total_px * scale / 0.14))
    t = np.linspace(0.0, total_px, n_samples + 1)
    raw_centers = np.column_stack([np.interp(t, raw_arc, dim) for dim in path.T]).astype(np.float32)
    ds_mm = (total_px * scale) / n_samples

    # Smooth skeleton staircase while keeping chain endpoints pinned at junctions.
    centers = _taubin_smooth(raw_centers, 0.45 / max(ds_mm, 1e-3), closed=closed, pin_ends=True)
    if closed:
        tangents = np.roll(centers, -1, axis=0) - np.roll(centers, 1, axis=0)
        tangents[-1] = tangents[0]
    else:
        tangents = np.gradient(centers, axis=0)
    tangents = _gauss_1d(tangents, 0.35 / max(ds_mm, 1e-3), closed=closed)
    normals = tangents[:, ::-1].copy()
    normals[:, 0] *= -1
    normals /= np.maximum(1e-6, np.linalg.norm(normals, axis=1, keepdims=True))

    # Subpixel distance-transform cap avoids integer-pixel jumps near forks.
    center_maps = (centers + 1).astype(np.float32)[None, :, :]
    local_r = cv2.remap(radius.astype(np.float32), center_maps, None, cv2.INTER_LINEAR).ravel()
    local_r = _gauss_1d(local_r, 0.60 / max(ds_mm, 1e-3), closed=closed)
    width_limit = local_r + 0.25 / scale

    offsets = np.linspace(0, 3.6 / scale, max(3, min(144, math.ceil(14.4 / scale))))
    probe_extra = np.linspace(0.0, 3.0 / scale, 32)
    bx, by = offset
    occupied_f = occupied.astype(np.float32) if occupied is not None else None

    bank_widths = []
    bank_gaps = []
    for sign in (-1, 1):
        samples = centers[:, None, :] + sign * normals[:, None, :] * offsets[None, :, None]
        # field has a one-pixel background frame.
        maps = (samples + 1).astype(np.float32)
        values = np.vstack([cv2.remap(field, chunk, None, cv2.INTER_LINEAR)
                            for chunk in np.array_split(maps, 1 + len(maps) // 30000)])
        outside = values < 0.5
        end = np.where(outside.any(axis=1), outside.argmax(axis=1), len(offsets) - 1)
        prev = np.maximum(0, end - 1)
        idx = np.arange(len(t))
        a, b = values[idx, prev], values[idx, end]
        frac = np.clip((a - 0.5) / np.maximum(a - b, 1e-6), 0, 1)
        widths = offsets[prev] + frac * (offsets[end] - offsets[prev])
        widths = np.minimum(widths, width_limit)
        widths = _gauss_1d(widths, 0.60 / max(ds_mm, 1e-3), closed=closed)
        bank_widths.append(widths)

        if occupied_f is not None and min_width_mm > 0:
            edge = centers + sign * normals * widths[:, None]
            start = edge + sign * normals * (0.15 / scale)
            probe = start[:, None, :] + sign * normals[:, None, :] * probe_extra[None, :, None]
            probe[:, :, 0] += bx
            probe[:, :, 1] += by
            occ = np.vstack([cv2.remap(occupied_f, chunk.astype(np.float32), None, cv2.INTER_NEAREST,
                                       borderMode=cv2.BORDER_CONSTANT, borderValue=0)
                             for chunk in np.array_split(probe, 1 + len(probe) // 30000)])
            hit = occ > 0.5
            hit_idx = np.where(hit.any(axis=1), hit.argmax(axis=1), len(probe_extra) - 1)
            gap_mm = np.where(hit.any(axis=1), probe_extra[hit_idx] * scale + 0.15, 99.0)
        else:
            gap_mm = np.full(len(t), 99.0, dtype=np.float32)
        bank_gaps.append(gap_mm)

    # Selectively lift mid-stroke pinches while protecting legitimately tapered sharp tips and tight cavities.
    cur_total_mm = (bank_widths[0] + bank_widths[1]) * scale
    if min_width_mm > 0:
        tip_gate = np.clip((cur_total_mm - 0.55) / 0.30, 0.0, 1.0)
        tip_gate = tip_gate * tip_gate * (3 - 2 * tip_gate)
        pinch_add_mm = np.minimum(0.36, np.maximum(0.0, min_width_mm - cur_total_mm)) * tip_gate
    else:
        pinch_add_mm = np.zeros_like(cur_total_mm)
    caps = [np.minimum(0.20, 0.16 * np.maximum(0.0, g - 0.95)) for g in bank_gaps]
    add0 = np.minimum(0.5 * pinch_add_mm, caps[0])
    add1 = np.minimum(0.5 * pinch_add_mm, caps[1])
    rem0 = np.maximum(0.0, 0.5 * pinch_add_mm - add0)
    rem1 = np.maximum(0.0, 0.5 * pinch_add_mm - add1)
    # Only shift leftover widening onto a bank that faces open space (>= 3 mm clearance).
    add0 = np.minimum(add0 + np.where(bank_gaps[0] >= 3.0, np.minimum(rem1, 0.25 * pinch_add_mm), 0.0), caps[0])
    add1 = np.minimum(add1 + np.where(bank_gaps[1] >= 3.0, np.minimum(rem0, 0.25 * pinch_add_mm), 0.0), caps[1])
    adds = (add0, add1)

    rails = []
    for k, sign in enumerate((-1, 1)):
        # Re-clamp after smoothing so expansion never bleeds into a protected tight gap.
        safe_px = np.minimum(_gauss_1d(adds[k] / scale, 0.60 / max(ds_mm, 1e-3), closed=closed), caps[k] / scale)
        rail = centers + sign * normals * (bank_widths[k] + safe_px)[:, None]
        rail = _taubin_smooth(rail, 0.38 / max(ds_mm, 1e-3), closed=closed)
        if bounds is not None:
            height_img, width_img = bounds
            rail[:, 0] = np.clip(rail[:, 0], -bx, width_img - 1 - bx)
            rail[:, 1] = np.clip(rail[:, 1], -by, height_img - 1 - by)
        rails.append(rail)

    # Space penetrations along the longer (outer) rail so curved edges stay smooth and dense.
    r0, r1 = rails
    step_arc = np.maximum(
        np.linalg.norm(np.diff(centers, axis=0), axis=1),
        np.maximum(np.linalg.norm(np.diff(r0, axis=0), axis=1), np.linalg.norm(np.diff(r1, axis=0), axis=1)),
    )
    u = np.r_[0.0, np.cumsum(step_arc)]
    if u[-1] < 1e-4:
        return np.vstack((r0[:1], r1[:1]))
    count = max(2, math.ceil(u[-1] * scale / step_mm))
    u_new = np.linspace(0.0, u[-1], count + 1)
    r0_s = np.column_stack([np.interp(u_new, u, r0[:, dim]) for dim in range(2)])
    r1_s = np.column_stack([np.interp(u_new, u, r1[:, dim]) for dim in range(2)])
    stitches = np.where((np.arange(len(u_new)) % 2)[:, None], r1_s, r0_s)
    return _shorten_crowded_stitches(stitches, scale)


def _satin_route_covers_interior(mask, route, scale):
    """Reject a rail route that leaves a substantial pocket inside its outline."""
    depth_mm = cv2.distanceTransform(np.pad(mask, 1), cv2.DIST_L2, 5)[1:-1, 1:-1] * scale
    # A six-millimeter-wide core can contain a fill lobe beyond the rails.
    # Preserve tapered ends on narrower columns and check away from the edge.
    if float(depth_mm.max()) < 3.0:
        return True
    strokes = np.ones(mask.shape, np.uint8)
    points = np.rint(np.asarray(route) * 16).astype(np.int32)
    cv2.polylines(strokes, [points], False, 0, 1, shift=4)
    distance = cv2.distanceTransform(strokes, cv2.DIST_L2, 5)
    return not np.any(distance[depth_mm >= 1.0] * scale >= 1.0)


def satin_route(mask, scale, *, occupied=None, offset=(0, 0), bounds=None, min_width_mm=1.25, step_mm=0.18):
    """Walk each branch down its center, then cover the return journey with satin."""
    terminal = terminal_satin(mask, scale)
    cap, stroke = terminal if terminal is not None else ((), mask)
    graph = skeleton_graph(stroke)
    if len(graph) < 2:
        return ()
    start = min(graph, key=lambda p: (len(graph[p]), p))
    if len(cap):
        start = min(graph, key=lambda p: np.linalg.norm(cap[-1] - p))
    padded = np.pad(stroke, 1)
    radius = cv2.distanceTransform(padded, cv2.DIST_L2, 5)
    field = cv2.GaussianBlur(padded.astype(np.float32), (3, 3), 0.7)
    # Preserve original junction degrees while consuming each undirected edge once.
    junctions = {p for p, links in graph.items() if len(links) != 2}
    route = [*cap, start]
    stack = [(start, None)]
    while stack:
        point, incoming = stack[-1]
        if graph[point]:
            chain = [point]
            while graph[point]:
                other = min(graph[point])
                graph[point].remove(other)
                graph[other].remove(point)
                chain.append(other)
                point = other
                if point in junctions or point == chain[0]:
                    break
            path = np.asarray(chain, np.float32)
            underlay = cv2.approxPolyDP(path, 0.12 / scale, False).reshape(-1, 2)
            for a, b in zip(underlay, underlay[1:]):
                steps = max(1, math.ceil(np.linalg.norm(b - a) * scale / 2.0))
                route.extend(a + (b - a) * i / steps for i in range(1, steps + 1))
            stack.append((point, path))
            continue
        stack.pop()
        if incoming is None:
            continue
        path = incoming[::-1]
        route.extend(satin_rails(path, scale, field, radius,
                                 occupied=occupied, offset=offset, bounds=bounds,
                                 min_width_mm=min_width_mm, step_mm=step_mm))
        route.append(path[-1])
    return route if not any(graph.values()) else ()


def join_covered_fills(regions, size, scale, border, model, border_owner=None, border_region_owner=None,
                       base_owner=None):
    """Join broad fills through short corridors that the final satin will cover."""
    maximum_gap = 4.0 / scale
    for base in sorted(regions.copy(), key=lambda r: -r["features"][0]):
        if ("route" in base or base.get("absorbed") or
                classify(model, base["features"])[0] != "TATAMI"):
            continue
        canvas = np.zeros(size, np.uint8)
        x, y, w, h = base["box"]
        canvas[y:y+h, x:x+w] = base["mask"]
        candidates = [r for r in regions if r is not base and not r.get("absorbed")
                      and "route" not in r and r["color_index"] == base["color_index"]
                      and classify(model, r["features"])[0] != "RUN"]
        while candidates:
            distance, nearest = cv2.distanceTransformWithLabels(
                1 - canvas, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
            origins = np.zeros((int(nearest.max())+1, 2), np.int32)
            origins[nearest[canvas != 0]] = np.argwhere(canvas != 0)
            joined = False
            for other in candidates.copy():
                x, y, w, h = other["box"]
                part = other["mask"].astype(bool)
                gaps = distance[y:y+h, x:x+w]
                if gaps[part].min() > maximum_gap:
                    continue
                py, px = np.unravel_index(np.argmin(np.where(part, gaps, np.inf)), gaps.shape)
                end = (int(x + px), int(y + py))
                sy, sx = origins[nearest[end[1], end[0]]]
                bridge = np.zeros(size, np.uint8)
                cv2.line(bridge, (int(sx), int(sy)), end, 1, 2)
                allowed = border | canvas
                allowed[y:y+h, x:x+w] |= other["mask"]
                if np.any((bridge != 0) & (allowed == 0)):
                    continue
                canvas |= bridge
                canvas[y:y+h, x:x+w] |= other["mask"]
                other["absorbed"] = True
                if base_owner is not None and "_uid" in other and "_uid" in base:
                    base_owner[base_owner == other["_uid"]] = base["_uid"]
                under = set(base.get("under_borders", ())) | set(other.get("under_borders", ()))
                if border_owner is not None:
                    owners = np.unique(border_owner[bridge != 0])
                    under |= {int(o) for o in owners if int(o) >= 0 and int(o) != base["color_index"]}
                if under:
                    base["under_borders"] = under
                under_uids = set(base.get("under_border_uids", ())) | set(other.get("under_border_uids", ()))
                if border_region_owner is not None:
                    reg_owners = np.unique(border_region_owner[bridge != 0])
                    base_uid = base.get("_uid")
                    under_uids |= {int(o) for o in reg_owners if int(o) >= 0 and int(o) != base_uid}
                if under_uids:
                    base["under_border_uids"] = under_uids
                candidates = [r for r in candidates if r is not other]
                joined = True
                break
            if not joined:
                break
        x, y, w, h = cv2.boundingRect(canvas)
        base.update(mask=canvas[y:y+h, x:x+w], box=(x, y, w, h))
    regions[:] = [r for r in regions if not r.get("absorbed")]


def _attached_fill_growth(mask, growth):
    """Keep only seam extensions connected to the fill that owns them."""
    count, components = cv2.connectedComponents((mask | growth).astype(np.uint8), connectivity=8)
    touches_fill = np.zeros(count, dtype=bool)
    touches_fill[components[mask != 0]] = True
    return growth & touches_fill[components]


def prepare_borders(regions, size, scale, model, *, small=False, pes=False, seam_overlap_mm=0.45,
                    base_owner=None):
    for idx, region in enumerate(regions):
        region.setdefault("_uid", idx)
    candidates = []
    occupied = np.zeros(size, np.uint8)
    minimum_typical = 0.22 if small and pes else 0.35
    for region in regions:
        _, typical, wide, length, _, density = region["features"]
        if length < 8 or wide > 3.5 or typical < minimum_typical or density > 0.48:
            continue
        if pes and classify(model, region["features"])[0] == "TATAMI":
            continue
        # Shrinking a fill with cut-outs can put it inside the absolute border-width limits.
        # Keep it as a fill if the core is wide relative to the entire region.
        if small and wide > 0.10 * length:
            continue
        families = contours_of(region["mask"])
        has_hole = any(cv2.contourArea(h) * scale ** 2 > 0.4 for _, holes in families for h in holes)
        if not has_hole and not (region.get("compact") and length > 12 * wide and density < 0.25):
            continue
        candidates.append(region)
        x, y, w, h = region["box"]
        occupied[y:y+h, x:x+w] |= region["mask"]
    border = np.zeros(size, np.uint8)
    border_owner = np.full(size, -1, np.int32)
    border_region_owner = np.full(size, -1, np.int32)
    for region in candidates:
        x, y, w, h = region["box"]
        length = region["features"][3]
        # Primary outlines lift narrow pinches toward 1.25 mm; smaller detail borders stay closer to 1.15 mm.
        min_width = 1.25 if length >= 25 else 1.15
        if small and pes and region["features"][1] < 0.35:
            min_width = 0.0
        route = satin_route(region["mask"], scale, occupied=occupied, offset=(x, y),
                            bounds=size, min_width_mm=min_width)
        if route:
            region["route"] = route
            m = region["mask"] != 0
            border[y:y+h, x:x+w][m] = 1
            border_owner[y:y+h, x:x+w][m] = region["color_index"]
            border_region_owner[y:y+h, x:x+w][m] = region["_uid"]
    if not border.any():
        return
    # Grow fills only beneath a planned satin border, preserving the exterior and holes.
    tuck_mm = max(0.45, float(seam_overlap_mm or 0.0))
    radius = min(40, max(1, math.ceil(tuck_mm / scale - 1e-6)))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1,) * 2)
    for region in regions:
        if "route" in region:
            continue
        x, y, w, h = region["box"]
        left, top = max(0, x-radius), max(0, y-radius)
        right, bottom = min(size[1], x+w+radius), min(size[0], y+h+radius)
        mask = np.zeros((bottom-top, right-left), np.uint8)
        mask[y-top:y-top+h, x-left:x-left+w] = region["mask"]
        grown = (cv2.dilate(mask, kernel) & (1 - mask)) & border[top:bottom, left:right]
        if pes and grown.any():
            grown = _attached_fill_growth(mask, grown)
        if grown.any():
            owners = np.unique(border_owner[top:bottom, left:right][grown != 0])
            under = {int(o) for o in owners if int(o) >= 0 and int(o) != region["color_index"]}
            if under:
                region["under_borders"] = region.get("under_borders", set()) | under
            reg_owners = np.unique(border_region_owner[top:bottom, left:right][grown != 0])
            under_uids = {int(o) for o in reg_owners if int(o) >= 0 and int(o) != region["_uid"]}
            if under_uids:
                region["under_border_uids"] = region.get("under_border_uids", set()) | under_uids
        mask |= grown
        dx, dy, nw, nh = cv2.boundingRect(mask)
        if nw > 0 and nh > 0:
            region.update(mask=mask[dy:dy+nh, dx:dx+nw], box=(left+dx, top+dy, nw, nh))
    if pes or any(r.get("compact") for r in regions):
        join_covered_fills(regions, size, scale, border, model, border_owner=border_owner,
                           border_region_owner=border_region_owner, base_owner=base_owner)


def smooth_fill_seams(regions, size, scale):
    """Reassign pixels along shared fill edges on one grid, keeping the silhouette and fine lines."""
    sigma = min(12.0, 0.27 / scale)
    if sigma < 1:
        return
    substantial = {id(r) for r in regions if not r.get("fine_line")
                   and r["features"][0] >= 8 and r["features"][1] >= 0.65}
    colors = {r["color_index"] for r in regions if id(r) in substantial}
    labels = np.full(size, -1, np.int32)
    for index, region in enumerate(regions):
        area = region["features"][0]
        if (id(region) in substantial or (area <= 0.40 and region["color_index"] in colors
                                          and not region.get("fine_line"))):
            x, y, w, h = region["box"]
            labels[y:y+h, x:x+w][region["mask"] != 0] = index

    winners = labels.copy()
    strength = np.full(size, 0.12, np.float32)
    pad = math.ceil(3 * sigma)
    for index in np.unique(labels[labels >= 0]):
        x, y, w, h = regions[index]["box"]
        left, top = max(0, x-pad), max(0, y-pad)
        right, bottom = min(size[1], x+w+pad), min(size[0], y+h+pad)
        window = np.s_[top:bottom, left:right]
        targets = labels[window]
        score = cv2.GaussianBlur((targets == index).astype(np.float32), (0, 0), sigma)
        replace_pixels = (targets >= 0) & (score > strength[window])
        winners[window][replace_pixels] = index
        strength[window][replace_pixels] = score[replace_pixels]

    kept = []
    for index, region in enumerate(regions):
        x, y, w, h = region["box"]
        if np.any(labels[y:y+h, x:x+w] == index):
            left, top = max(0, x-pad), max(0, y-pad)
            right, bottom = min(size[1], x+w+pad), min(size[0], y+h+pad)
            mask = (winners[top:bottom, left:right] == index).astype(np.uint8)
            dx, dy, w, h = cv2.boundingRect(mask)
            if w == 0:
                continue
            region.update(mask=mask[dy:dy+h, dx:dx+w], box=(left+dx, top+dy, w, h))
        kept.append(region)
    regions[:] = kept


def _region_owner_map(regions, size):
    """Map each foreground raster pixel to its owning region _uid before dilation."""
    owner = np.full(size, -1, np.int32)
    for idx, region in enumerate(regions):
        uid = region.setdefault("_uid", idx)
        x, y, w, h = region["box"]
        owner[y:y+h, x:x+w][region["mask"] != 0] = uid
    return owner


def _is_run_finishing_border(region):
    """Distinguish true RUN finishing strokes/outlines from compact dots or tiny seam slivers."""
    if region.get("fine_line"):
        return True
    if len(region["features"]) < 6:
        return True
    area, _, wide, length, _, density = region["features"]
    # Compact solid dots (e.g., round eye highlights) are fills, not finishing outlines.
    if density >= 0.52 and length < 2.2 * max(wide, 1e-6):
        return False
    # Tiny seam slivers (< 1.2 mm^2 and < 2.0 mm long) along adjacent fills are not finishing outlines.
    if area < 1.2 and length < 2.0:
        return False
    return True


def _is_thin_border_geometry(region, scale, stitch="SATIN"):
    """Detect thin outline/ring borders that shrank below prepare_borders thresholds."""
    if stitch == "TATAMI" or len(region["features"]) < 6:
        return False
    _, typical, wide, length, _, density = region["features"]
    if wide > 3.0 or density > 0.44 or typical > 1.2:
        return False
    if wide > 0.14 * max(length, 1e-6):
        return False
    if length >= 5.0 * max(wide, 1e-6):
        return True
    families = contours_of(region["mask"])
    return any(cv2.contourArea(hole) * scale ** 2 > 0.08 for _, holes in families for hole in holes)


def _collect_region_layer_edges(regions, region_stitches, size, scale, *, base_owner=None, is_letter_route=None,
                                is_short_run_dot=None):
    """Build per-region fill-before-border precedence edges from real geometric contact or overlap."""
    for idx, region in enumerate(regions):
        region.setdefault("_uid", idx)
    uid_to_idx = {r["_uid"]: idx for idx, r in enumerate(regions)}
    before_edges = {r["_uid"]: set() for r in regions}

    is_border = []
    is_thin_only = []
    is_fill = []
    for idx, (region, stitch) in enumerate(zip(regions, region_stitches)):
        has_route = "route" in region
        has_letter = bool(is_letter_route[idx]) if is_letter_route is not None else False
        short_dot = bool(is_short_run_dot[idx]) if is_short_run_dot is not None else False
        is_run = (stitch == "RUN" or bool(region.get("fine_line"))) and _is_run_finishing_border(region)
        thin_geom = (not has_route and not has_letter and not is_run and not short_dot
                     and _is_thin_border_geometry(region, scale, stitch))
        border_flag = has_route or has_letter or is_run or thin_geom
        is_border.append(border_flag)
        is_thin_only.append(thin_geom)
        is_fill.append(not border_flag and not short_dot and stitch != "RUN" and not region.get("fine_line"))

    # 1. Explicit tuck edges recorded during prepare_borders and join_covered_fills.
    for f_idx, region in enumerate(regions):
        if not is_fill[f_idx]:
            continue
        f_uid = region["_uid"]
        for b_uid in region.get("under_border_uids", ()):
            if b_uid in uid_to_idx and b_uid != f_uid:
                before_edges[f_uid].add(b_uid)

    # 2. Direct geometric contact or mask overlap between fill regions and finishing borders.
    owner = base_owner if base_owner is not None else _region_owner_map(regions, size)
    kernel3 = np.ones((3, 3), np.uint8)
    fill_indices = [idx for idx, fill_flag in enumerate(is_fill) if fill_flag]
    height, width = size

    for b_idx, border_flag in enumerate(is_border):
        if not border_flag:
            continue
        b_reg = regions[b_idx]
        b_uid = b_reg["_uid"]
        bx, by, bw, bh = b_reg["box"]
        left, top = max(0, bx - 1), max(0, by - 1)
        right, bottom = min(width, bx + bw + 1), min(height, by + bh + 1)
        win_owner = owner[top:bottom, left:right]
        b_orig = (win_owner == b_uid).astype(np.uint8)
        if not b_orig.any():
            b_orig = np.zeros((bottom - top, right - left), np.uint8)
            b_orig[by - top:by - top + bh, bx - left:bx - left + bw] = (b_reg["mask"] != 0).astype(np.uint8)
        b_px_count = int(np.count_nonzero(b_orig))
        min_contact = 1 if b_px_count < 25 else 2
        touch_zone = (cv2.dilate(b_orig, kernel3) != 0) & (b_orig == 0)
        touching_uids = win_owner[touch_zone]
        touching_uids = touching_uids[(touching_uids >= 0) & (touching_uids != b_uid)]
        if len(touching_uids):
            uniq, counts = np.unique(touching_uids, return_counts=True)
            for f_uid_raw, count in zip(uniq, counts):
                f_uid = int(f_uid_raw)
                f_idx = uid_to_idx.get(f_uid)
                if f_idx is None or not is_fill[f_idx] or int(count) < min_contact:
                    continue
                if is_thin_only[b_idx]:
                    if not (regions[f_idx]["features"][0] > b_reg["features"][0]
                            or region_stitches[f_idx] == "TATAMI"):
                        continue
                before_edges[f_uid].add(b_uid)

        # Also check current mask overlap (e.g. after dilation/tucking).
        for f_idx in fill_indices:
            f_reg = regions[f_idx]
            f_uid = f_reg["_uid"]
            if b_uid in before_edges[f_uid]:
                continue
            fx, fy, fw, fh = f_reg["box"]
            ix0, iy0 = max(bx, fx), max(by, fy)
            ix1, iy1 = min(bx + bw, fx + fw), min(by + bh, fy + fh)
            if ix0 >= ix1 or iy0 >= iy1:
                continue
            b_sub = b_reg["mask"][iy0 - by:iy1 - by, ix0 - bx:ix1 - bx]
            f_sub = f_reg["mask"][iy0 - fy:iy1 - fy, ix0 - fx:ix1 - fx]
            if np.any((b_sub != 0) & (f_sub != 0)):
                if is_thin_only[b_idx]:
                    if not (f_reg["features"][0] > b_reg["features"][0]
                            or region_stitches[f_idx] == "TATAMI"):
                        continue
                before_edges[f_uid].add(b_uid)

    return before_edges, is_border


def _order_objects(uids, item_color, item_tier, color_priority_fn, before_edges):
    """Order objects in contiguous color batches while honoring per-object precedence edges.

    Preserves single-block-per-color grouping whenever acyclic; permits same-color A->B->A
    only when required by mutual cross-color object precedence constraints.
    """
    uid_set = set(uids)
    outgoing = {u: set() for u in uids}
    indegree = {u: 0 for u in uids}
    ext_indegree = {u: 0 for u in uids}
    for src, dsts in before_edges.items():
        if src not in uid_set:
            continue
        src_color = item_color[src]
        for dst in dsts:
            if dst in uid_set and dst != src and dst not in outgoing[src]:
                outgoing[src].add(dst)
                indegree[dst] += 1
                if item_color[dst] != src_color:
                    ext_indegree[dst] += 1

    remaining = set(uids)
    remaining_by_color = {}
    for u in uids:
        remaining_by_color.setdefault(item_color[u], set()).add(u)
    ready = {u for u in uids if indegree[u] == 0}
    color_keys = {c: color_priority_fn(c) for c in remaining_by_color}

    def place(u):
        remaining.remove(u)
        ready.discard(u)
        c_u = item_color[u]
        remaining_by_color[c_u].remove(u)
        if not remaining_by_color[c_u]:
            del remaining_by_color[c_u]
        for nxt in outgoing[u]:
            if nxt not in remaining:
                continue
            indegree[nxt] = max(0, indegree[nxt] - 1)
            if item_color[nxt] != c_u:
                ext_indegree[nxt] = max(0, ext_indegree[nxt] - 1)
            if indegree[nxt] == 0:
                ready.add(nxt)

    batches = []
    while remaining:
        if not ready:
            fallback = min(remaining, key=lambda u: (item_tier[u], color_keys[item_color[u]], u))
            indegree[fallback] = 0
            ext_indegree[fallback] = 0
            ready.add(fallback)
        ready_colors = {item_color[u] for u in ready}
        unblocked = [c for c in ready_colors
                     if all(ext_indegree[v] == 0 for v in remaining_by_color[c])]
        if unblocked:
            chosen_color = min(unblocked, key=lambda c: color_keys[c])
            splitting = False
        else:
            def split_key(c):
                c_ready = [u for u in ready if item_color[u] == c]
                min_tier = min(item_tier[u] for u in c_ready)
                unblocks_other = any(
                    any(item_color[nxt] != c and nxt in remaining for nxt in outgoing[u])
                    for u in c_ready
                )
                return (0 if unblocks_other else 1, min_tier, color_keys[c])
            chosen_color = min(ready_colors, key=split_key)
            splitting = True

        batch = []
        while True:
            c_ready = [u for u in ready if item_color[u] == chosen_color]
            if not c_ready:
                break
            if splitting and any(ext_indegree[v] > 0 for v in remaining_by_color.get(chosen_color, ())):
                # While splitting color A (A->B->A), drain ready fills and objects that unblock other
                # colors now, deferring unrelated higher-tier borders to the closing pass of color A.
                eligible = [
                    u for u in c_ready
                    if item_tier[u] == 0 or any(nxt in remaining for nxt in outgoing[u])
                ]
                if not eligible and batch:
                    break
                step = eligible if eligible else c_ready
            else:
                step = c_ready
            step.sort(key=lambda u: (item_tier[u], u))
            progressed = False
            for u in step:
                if u in remaining:
                    batch.append(u)
                    place(u)
                    progressed = True
            if not progressed:
                break
        if batch:
            batches.append((chosen_color, batch))
    return batches


def _estimate_region_ranks(regions, region_stitches, size, scale, *, base_owner=None):
    """Estimate per-region sewing rank matching create_shapes per-object precedence ordering."""
    for idx, region in enumerate(regions):
        region.setdefault("_uid", idx)
    before_edges, is_border = _collect_region_layer_edges(
        regions, region_stitches, size, scale, base_owner=base_owner
    )
    color_key = {}
    color_fill_area = {}
    fill_counts = {}
    run_counts = {}
    border_colors = set()
    item_color = {}
    item_tier = {}

    for idx, (region, stitch) in enumerate(zip(regions, region_stitches)):
        uid = region["_uid"]
        ci = region["color_index"]
        item_color[uid] = ci
        if ci not in color_key:
            if "bgr" in region:
                b, g, r = region["bgr"]
                color_key[ci] = f"#{r:02X}{g:02X}{b:02X}"
            else:
                color_key[ci] = f"{ci:06d}"
        if "route" in region:
            border_colors.add(ci)
            item_tier[uid] = 3
        else:
            color_fill_area[ci] = color_fill_area.get(ci, 0.0) + float(region["features"][0])
            if stitch == "RUN" or region.get("fine_line"):
                run_counts[ci] = run_counts.get(ci, 0) + 1
                item_tier[uid] = 1
            elif is_border[idx]:
                fill_counts[ci] = fill_counts.get(ci, 0) + 1
                item_tier[uid] = 2
            else:
                fill_counts[ci] = fill_counts.get(ci, 0) + 1
                item_tier[uid] = 0

    run_colors = {
        ci for ci, rc in run_counts.items()
        if rc >= fill_counts.get(ci, 0) and color_fill_area.get(ci, 0.0) < 120.0
    } - border_colors

    def _tier(ci):
        if ci in border_colors:
            return 3
        if ci in run_colors:
            return 1
        return 0

    is_compact = any(r.get("compact") for r in regions)
    if is_compact:
        priority_fn = lambda ci: (_tier(ci), color_key[ci])
    else:
        priority_fn = lambda ci: (_tier(ci), -color_fill_area.get(ci, 0.0), color_key[ci])

    uids = [r["_uid"] for r in regions]
    batches = _order_objects(uids, item_color, item_tier, priority_fn, before_edges)
    ranks = {}
    for batch_rank, (_, batch) in enumerate(batches):
        for uid in batch:
            ranks[uid] = batch_rank
    return ranks


def _estimate_color_ranks(regions, region_stitches):
    """Estimate color sewing order matching create_shapes (fills -> runs -> borders, larger fills first)."""
    color_indices = []
    seen = set()
    color_key = {}
    color_fill_area = {}
    fill_counts = {}
    run_counts = {}
    border_colors = set()
    before_edges = {}

    for region, stitch in zip(regions, region_stitches):
        ci = region["color_index"]
        if ci not in seen:
            seen.add(ci)
            color_indices.append(ci)
            if "bgr" in region:
                b, g, r = region["bgr"]
                color_key[ci] = f"#{r:02X}{g:02X}{b:02X}"
            else:
                color_key[ci] = f"{ci:06d}"
            before_edges[ci] = set()
        if "route" in region:
            border_colors.add(ci)
        else:
            color_fill_area[ci] = color_fill_area.get(ci, 0.0) + float(region["features"][0])
            if stitch == "RUN":
                run_counts[ci] = run_counts.get(ci, 0) + 1
            else:
                fill_counts[ci] = fill_counts.get(ci, 0) + 1
        for border_idx in region.get("under_borders", ()):
            if border_idx != ci:
                before_edges[ci].add(border_idx)

    run_colors = {
        ci for ci, rc in run_counts.items()
        if rc >= fill_counts.get(ci, 0) and color_fill_area.get(ci, 0.0) < 120.0
    } - border_colors

    def _tier(ci):
        if ci in border_colors:
            return 3
        if ci in run_colors:
            return 1
        return 0

    is_compact = any(r.get("compact") for r in regions)
    if is_compact:
        ordered = _order_colors(color_indices, lambda ci: (_tier(ci), color_key[ci]), before_edges)
    else:
        ordered = _order_colors(
            color_indices,
            lambda ci: (_tier(ci), -color_fill_area.get(ci, 0.0), color_key[ci]),
            before_edges,
        )
    return {ci: rank for rank, ci in enumerate(ordered)}


def _effective_stitch(region, model, override, *, pes=False, small_auto=False, fill_angle=None):
    """Predict effective stitch type consistently across overlap_pes_fills and create_shapes."""
    if "route" in region:
        return "SATIN"
    if region.get("fine_line"):
        return "RUN"
    if override != "auto":
        return override
    stitch = classify(model, region["features"])[0]
    if len(region["features"]) < 6:
        return stitch
    _, typical, wide, length, _, density = region["features"]
    if pes and override == "auto" and stitch == "RUN" and typical >= 3 and wide >= 6.5:
        stitch = "TATAMI"
    elif (small_auto and stitch == "RUN" and typical >= 0.28 and wide >= 0.60
          and density >= 0.24 and length <= 10.0 * wide):
        stitch = "SATIN"
    elif (pes and small_auto and stitch == "RUN" and "route" not in region
          and typical >= 0.50 and wide >= 1.15):
        stitch = "SATIN"
    elif (fill_angle is None and "route" not in region
          and stitch == "RUN" and typical >= 0.70 and wide >= 1.15):
        stitch = "SATIN"
    return stitch


def overlap_pes_fills(regions, size, scale, model, override, seam_overlap_mm=0.45, *, base_owner=None,
                      small_auto=False, fill_angle=None):
    """Extend earlier-sewn fill edges under adjacent later-sewn colors without entering unstitched space."""
    if seam_overlap_mm is None or seam_overlap_mm <= 0:
        return
    # Add 1 px to compensate for the 1-px center-to-center distance between adjacent raster boundaries.
    base_radius = min(40, max(1, math.ceil(float(seam_overlap_mm) / scale - 1e-6)) + 1)
    # When two broad fills meet along a seam parallel to their stitch angle, scanline phasing + 0.1 mm
    # PES quantization can inset stitch centers by up to ~0.60 mm across the pair; add a compensating
    # margin strictly under broad later-sewn fills (never exterior or holes).
    broad_extra_mm = 0.60 if float(seam_overlap_mm) >= 0.35 else 0.0
    broad_radius = min(40, max(base_radius, math.ceil((float(seam_overlap_mm) + broad_extra_mm) / scale - 1e-6) + 1))
    if base_radius < 1 or not regions:
        return

    for idx, region in enumerate(regions):
        region.setdefault("_uid", idx)

    region_stitches = [
        _effective_stitch(region, model, override, pes=True, small_auto=small_auto, fill_angle=fill_angle)
        for region in regions
    ]

    region_rank = _estimate_region_ranks(regions, region_stitches, size, scale, base_owner=base_owner)

    palette = np.full(size, -1, np.int32)
    uid_map = np.full(size, -1, np.int32)
    rank_map = np.full(size, -1, np.int32)
    small_details = np.zeros(size, bool)
    small_solid_area = np.zeros(size, np.float32)
    broad_fills = np.zeros(size, bool)

    for region, stitch in zip(regions, region_stitches):
        x, y, w, h = region["box"]
        local = region["mask"] != 0
        ci = region["color_index"]
        uid = region["_uid"]
        palette[y:y+h, x:x+w][local] = ci
        uid_map[y:y+h, x:x+w][local] = uid
        rank_map[y:y+h, x:x+w][local] = region_rank[uid]
        area = float(region["features"][0])
        typical = float(region["features"][1]) if len(region["features"]) > 1 else 0.0
        if area <= 8.0 and typical >= 0.38:
            small_details[y:y+h, x:x+w] |= local
        if (area < 30.0 and stitch != "RUN" and "route" not in region and not region.get("fine_line")):
            small_solid_area[y:y+h, x:x+w][local] = area
        if (area >= 20.0 and stitch != "RUN" and "route" not in region and not region.get("fine_line")):
            broad_fills[y:y+h, x:x+w] |= local

    base_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * base_radius + 1,) * 2)
    broad_kernel = (cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * broad_radius + 1,) * 2)
                    if broad_radius > base_radius else base_kernel)

    for region, stitch in zip(regions, region_stitches):
        if "route" in region or region.get("fine_line") or stitch == "RUN":
            continue
        ci = region["color_index"]
        uid = region["_uid"]
        my_rank = region_rank[uid]
        my_area = float(region["features"][0])
        use_broad = broad_radius > base_radius and my_area >= 20.0
        radius = broad_radius if use_broad else base_radius
        x, y, w, h = region["box"]
        left, top = max(0, x-radius), max(0, y-radius)
        right, bottom = min(size[1], x+w+radius), min(size[0], y+h+radius)
        mask = np.zeros((bottom-top, right-left), np.uint8)
        mask[y-top:y-top+h, x-left:x-left+w] = region["mask"]
        neighbours = palette[top:bottom, left:right]
        n_ranks = rank_map[top:bottom, left:right]
        later_neighbor = (neighbours >= 0) & (neighbours != ci) & (n_ranks > my_rank)
        # Smart Keep-Under: a much larger earlier-sewn base fill extends under later-sewn small
        # solid details (< 30 mm^2) without ever entering transparent background or holes (palette < 0).
        small_win = small_details[top:bottom, left:right]
        if my_area >= 30.0:
            solid_win = small_solid_area[top:bottom, left:right]
            smart_allow = (solid_win > 0.0) & (my_area >= 2.5 * solid_win)
            protected = small_win & ~smart_allow
        else:
            protected = small_win
        dilated_base = cv2.dilate(mask, base_kernel) != 0
        if use_broad:
            dilated_broad = (cv2.dilate(mask, broad_kernel) != 0) & broad_fills[top:bottom, left:right]
            dilated = dilated_base | dilated_broad
        else:
            dilated = dilated_base
        grow = dilated & (mask == 0) & later_neighbor & ~protected
        if not grow.any():
            continue
        grow = _attached_fill_growth(mask, grow)
        merged = mask | grow.astype(np.uint8)
        dx, dy, nw, nh = cv2.boundingRect(merged)
        if nw > 0 and nh > 0:
            region.update(mask=merged[dy:dy+nh, dx:dx+nw], box=(left+dx, top+dy, nw, nh))


def _order_colors(colors, priority_key, before_edges):
    """Order thread colors by priority while honoring explicit before-edges (e.g. dilated fills before borders)."""
    keys = {c: priority_key(c) for c in colors}
    indegree = {c: 0 for c in colors}
    outgoing = {c: set() for c in colors}
    for src, dsts in before_edges.items():
        if src not in outgoing:
            continue
        for dst in dsts:
            if dst in outgoing and dst != src and dst not in outgoing[src]:
                outgoing[src].add(dst)
                indegree[dst] += 1

    ready = [(keys[c], c) for c in colors if indegree[c] == 0]
    heapq.heapify(ready)
    ordered = []
    placed = set()
    while len(ordered) < len(colors):
        if not ready:
            next_c = min((c for c in colors if c not in placed), key=lambda c: keys[c])
            heapq.heappush(ready, (keys[next_c], next_c))
        _, c = heapq.heappop(ready)
        if c in placed:
            continue
        placed.add(c)
        ordered.append(c)
        for nxt in outgoing[c]:
            if nxt in placed:
                continue
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                heapq.heappush(ready, (keys[nxt], nxt))
    return ordered


def create_shapes(args, model):
    model = model_for_artwork(model, args)
    vector_plan = vector_artwork_plan(args, model)
    if vector_plan is not None:
        shapes, plan = vector_plan
        return [Shape(**shape) for shape in shapes], plan
    image, regions, colors, simplified = artwork_regions(args)
    height, width = image.shape[:2]
    scale = args.width_mm / width
    if height * scale > 400:
        raise ArtworkError("height_limit", "Chiều cao vượt 400 mm. Giảm --width-mm.", limit=400)
    center = np.asarray(((width - 1) / 2, (height - 1) / 2))
    shapes = []
    summary = []
    outline_shapes = []
    prepared_border_colors = set()
    incomplete_satin_routes = set()
    override = getattr(args, "stitch", "auto")
    fill_angle = getattr(args, "fill_angle", None)
    small_auto = args.width_mm < NORMAL_DESIGN_WIDTH_MM and override == "auto" and fill_angle is None
    pes = bool(getattr(args, "plan_for_pes", False) or getattr(args, "export_pes", None))
    seam_overlap_mm = getattr(args, "seam_overlap_mm", None)
    if seam_overlap_mm is None:
        seam_overlap_mm = 0.45

    if pes and args.image.suffix.lower() == ".png":
        # JPEG data can legitimately arrive with a .png suffix. Keep its
        # analysis identical to the same file with its canonical suffix.
        with args.image.open("rb") as source:
            if source.read(8) == b"\x89PNG\r\n\x1a\n":
                smooth_fill_seams(regions, (height, width), scale)
    base_owner = _region_owner_map(regions, (height, width))
    if override == "auto" and fill_angle is None:
        prepare_borders(regions, (height, width), scale, model, small=small_auto, pes=pes,
                        seam_overlap_mm=seam_overlap_mm, base_owner=base_owner)
    if pes:
        overlap_pes_fills(regions, (height, width), scale, model, override,
                          seam_overlap_mm=seam_overlap_mm, base_owner=base_owner,
                          small_auto=small_auto, fill_angle=fill_angle)

    ordered = sorted(enumerate(regions, 1), key=lambda item: -item[1]["features"][0])
    region_pieces = {}
    final_stitches = []
    final_letter_routes = []
    final_short_run_dots = []
    for region_id, region in ordered:
        predicted, confidence = classify(model, region["features"])
        stitch = predicted if override == "auto" else override
        _, typical, wide, length, _, density = region["features"]
        if region.get("fine_line"):
            stitch = "RUN"
        elif pes and override == "auto" and stitch == "RUN" and typical >= 3 and wide >= 6.5:
            # A single line cannot cover a solid region with a broad interior.
            stitch = "TATAMI"
        elif (small_auto and stitch == "RUN" and typical >= 0.28 and wide >= 0.60
              and density >= 0.24 and length <= 10.0 * wide):
            # A running line cannot cover a compact solid eye, horn, or accent with a sewable core.
            stitch = "SATIN"
        elif (pes and small_auto and stitch == "RUN" and "route" not in region
              and typical >= 0.50 and wide >= 1.15):
            # Sew the width of a broad ribbon even if a curved or split region has no satin route.
            stitch = "SATIN"
        x, y, _, _ = region["box"]
        mask = region["mask"]
        b, g, r = region["bgr"]
        color = f"#{r:02X}{g:02X}{b:02X}"

        def to_mm(points):
            positions = (np.asarray(points) + (x, y) - center) * scale
            return tuple(tuple(float(round(v, 3)) for v in xy) for xy in positions)

        pieces = []
        used_letter_route = False
        short_run_dot = False
        if "route" in region:
            families = contours_of(mask)
            contour, holes = max(families, key=lambda family: cv2.contourArea(family[0])) if families else (None, [])
            loop = trace_loop(contour, scale, pes=pes) if contour is not None else None
            if loop is not None:
                stitch = "SATIN"
                prepared_border_colors.add(color)
                inner = [trace_loop(hole, scale, hole=True, pes=pes) for hole in holes]
                pieces.append(Shape(region_id, stitch, color, to_mm(loop),
                                    tuple(to_mm(h) for h in inner if h is not None),
                                    angle=round(angle_of(mask, True), 3) % 180,
                                    needle_path=to_mm(region["route"])))
            else:
                stitch = "RUN"
        if not pieces and stitch == "RUN":
            _, typical, wide, length, _, density = region["features"]
            # Strokes >= 1.15 mm wide (e.g. bold lettering) cannot be covered by a single 0.30 mm run line.
            if "route" not in region and override == "auto" and fill_angle is None and typical >= 0.70 and wide >= 1.15:
                families = contours_of(mask)
                contour, holes = max(families, key=lambda family: cv2.contourArea(family[0])) if families else (None, [])
                loop = trace_loop(contour, scale, pes=pes) if contour is not None else None
                stroke_like = length >= 2.2 * wide or density < 0.55 or bool(holes)
                if loop is not None:
                    if stroke_like:
                        letter_route = satin_route(mask, scale, bounds=(height, width), offset=(x, y), min_width_mm=0.0)
                        if letter_route:
                            stitch = "SATIN"
                            used_letter_route = True
                            inner = [trace_loop(hole, scale, hole=True, pes=pes) for hole in holes]
                            pieces.append(Shape(region_id, stitch, color, to_mm(loop),
                                                tuple(to_mm(h) for h in inner if h is not None),
                                                angle=round(angle_of(mask, True), 3) % 180,
                                                needle_path=to_mm(letter_route)))
                        else:
                            stitch = "SATIN"
                    else:
                        # Compact solid blobs (e.g. round cheeks/eyes) need wall-to-wall polygon SATIN, not a centerline strip.
                        stitch = "SATIN"
            if stitch == "RUN":
                paths = running_paths(mask, scale)
                for path in paths:
                    length = float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum() * scale)
                    if length >= 0.5:
                        pieces.append(Shape(region_id, stitch, color, to_mm(path)))
                if not pieces:
                    stitch = "SATIN"
                    short_run_dot = True

        if stitch != "RUN" and not pieces:
            families = contours_of(mask)
            if (pes and override == "auto" and fill_angle is None and "route" not in region
                    and stitch == "SATIN" and len(families) == 1 and not families[0][1]
                    and 1.2 <= wide <= 6.5 and length >= 8.0):
                contour_c = families[0][0]
                area_px = cv2.contourArea(contour_c)
                hull_area_px = cv2.contourArea(cv2.convexHull(contour_c))
                solidity = (area_px / hull_area_px) if hull_area_px > 1e-6 else 1.0
                pca_angle = angle_of(mask, True)
                if solidity < 0.84 or (length >= 2.5 * wide and longest_satin_span(mask, pca_angle, scale) > max(wide * 1.45, 5.5)):
                    loop = trace_loop(contour_c, scale, pes=pes)
                    if loop is not None:
                        curved_route = satin_route(mask, scale, bounds=(height, width), offset=(x, y), min_width_mm=0.0)
                        if curved_route:
                            pieces.append(Shape(region_id, "SATIN", color, to_mm(loop), (),
                                                angle=round(pca_angle, 3) % 180,
                                                needle_path=to_mm(curved_route)))
            if not pieces:
                max_satin_wide = 10.0 if override == "SATIN" else 6.5
                if stitch == "SATIN" and (region["features"][2] > max_satin_wide or any(holes for _, holes in families)):
                    stitch = "TATAMI"
                angle = angle_of(mask, stitch == "SATIN") if fill_angle is None else fill_angle
                if (region.get("compact") and override == "auto" and stitch == "SATIN"
                        and longest_satin_span(mask, angle, scale) > 7.0):
                    stitch = "TATAMI"
                    angle = angle_of(mask, False) if fill_angle is None else fill_angle
                # A value just below 180 can round to 180 in the C# preview's float.
                angle = round(angle, 3) % 180
                non_gui = bool(args.plan or getattr(args, "export_pes", None))
                preserve_holes = getattr(args, "plan_for_pes", False) or getattr(args, "export_pes", None)
                if args.app == "pe-design" and not preserve_holes and any(holes for _, holes in families):
                    min_hole_area = (max(MIN_HOLE_CONTOUR_PX, MIN_HOLE_AREA_MM2 / scale ** 2)
                                     if non_gui or region.get("compact") else MIN_HOLE_CONTOUR_PX)
                    families = list(pe_polygons(mask, min_hole_area))

                for contour, holes in families:
                    loop = trace_loop(contour, scale, pes=pes)
                    if loop is None:
                        continue
                    inner = [trace_loop(hole, scale, hole=True, pes=pes) for hole in holes]
                    if args.app == "wilcom" and any(
                        points is None and cv2.contourArea(hole) > MIN_HOLE_CONTOUR_PX
                        and cv2.contourArea(hole) * scale ** 2 >= MIN_HOLE_AREA_MM2
                        for hole, points in zip(holes, inner)
                    ):
                        raise ValueError(f"Vùng {region_id} có lỗ không thể chuyển thành biên dạng.")
                    pieces.append(Shape(region_id, stitch, color, to_mm(loop),
                                        tuple(to_mm(points) for points in inner if points is not None), angle))

        if pes and pieces and pieces[0].needle_path:
            route = np.asarray(pieces[0].needle_path) / scale + center - (x, y)
            if not _satin_route_covers_interior(mask, route, scale):
                incomplete_satin_routes.add(region_id)
        region_pieces[region["_uid"]] = list(pieces)
        final_stitches.append(stitch)
        final_letter_routes.append(used_letter_route)
        final_short_run_dots.append(short_run_dot)
        if stitch == "RUN" or "route" in region or any(p.needle_path for p in pieces):
            outline_shapes.extend(pieces)
        else:
            shapes.extend(pieces)
        row = {"region": region_id, "prediction": predicted, "score": round(confidence, 3),
               "applied": stitch if pieces else None, "color": color, "shapes": len(pieces)}
        if stitch == "RUN" and pieces and getattr(args, "plan_for_pes", False):
            angle = round(angle_of(mask, False), 3) % 180
            outlines = []
            for contour, holes in contours_of(mask):
                loop = trace_loop(contour, scale, pes=pes)
                if loop is not None:
                    inner = [trace_loop(hole, scale, hole=True, pes=pes) for hole in holes]
                    outlines.append({"outline": to_mm(loop), "angle": angle,
                                     "holes": [to_mm(points) for points in inner if points is not None]})
            if outlines:
                row["fill_geometry"] = outlines
        summary.append(row)

    # Always group shapes into contiguous thread color blocks (big fills first, outline colors last)
    # and chain disconnected shapes within each block by nearest neighbor to cut trims/jumps.
    color_fill_area = {}
    for _, reg in ordered:
        b, g, r = reg["bgr"]
        c_hex = f"#{r:02X}{g:02X}{b:02X}"
        if "route" not in reg:
            color_fill_area[c_hex] = color_fill_area.get(c_hex, 0.0) + float(reg["features"][0])
    fill_counts = {}
    run_counts = {}
    for s in shapes:
        fill_counts[s.color] = fill_counts.get(s.color, 0) + 1
    for s in outline_shapes:
        if s.stitch == "RUN":
            run_counts[s.color] = run_counts.get(s.color, 0) + 1
    promoted_satin_colors = {s.color for s in outline_shapes if s.needle_path} - prepared_border_colors
    run_colors = {c for c, rc in run_counts.items()
                  if rc >= fill_counts.get(c, 0) and color_fill_area.get(c, 0.0) < 120.0} - prepared_border_colors - promoted_satin_colors

    def _color_tier(c):
        # Strictly sew dilated-under border colors last, after promoted satin and run-heavy accents.
        if c in prepared_border_colors:
            return 3
        if c in promoted_satin_colors:
            return 2
        if c in run_colors:
            return 1
        return 0

    all_shapes = shapes + outline_shapes
    by_color = {}
    for s in all_shapes:
        by_color.setdefault(s.color, []).append(s)

    def _shape_entry_exit(s):
        if s.needle_path:
            return ((float(s.needle_path[0][0]), float(s.needle_path[0][1])),
                    (float(s.needle_path[-1][0]), float(s.needle_path[-1][1])))
        if s.stitch == "RUN":
            return ((float(s.outline[0][0]), float(s.outline[0][1])),
                    (float(s.outline[-1][0]), float(s.outline[-1][1])))
        pts = np.asarray(s.outline, dtype=np.float64)
        rad = math.radians(s.angle)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        # Rotate outline by -s.angle so stitch rows are along rotated X and progression is along rotated Y.
        rx = pts[:, 0] * cos_a + pts[:, 1] * sin_a
        ry = -pts[:, 0] * sin_a + pts[:, 1] * cos_a
        if abs(cos_a) >= abs(sin_a):
            proj = ry if cos_a >= 0 else -ry
        else:
            proj = -ry if sin_a >= 0 else ry
        # Deterministic entry (min progression, tie-break min rx) and exit (max progression, tie-break max rx).
        i_min = min(range(len(pts)), key=lambda i: (round(float(proj[i]), 3), float(rx[i])))
        i_max = max(range(len(pts)), key=lambda i: (round(float(proj[i]), 3), float(rx[i])))
        return ((float(pts[i_min, 0]), float(pts[i_min, 1])),
                (float(pts[i_max, 0]), float(pts[i_max, 1])))

    def _order_by_entry_exit(group, start_from=None):
        if not group:
            return [], start_from
        items = [(s, *_shape_entry_exit(s)) for s in group]
        ordered_group = []
        cur_exit = start_from
        if cur_exit is None:
            start_i = min(range(len(items)),
                          key=lambda idx: (round(items[idx][1][1], 3), round(items[idx][1][0], 3)))
            first_s, _, first_out = items.pop(start_i)
            ordered_group.append(first_s)
            cur_exit = first_out
        while items:
            best_i = 0
            best_dist = float("inf")
            best_rev = False
            for idx, (s, entry_pt, exit_pt) in enumerate(items):
                d_fwd = math.hypot(entry_pt[0] - cur_exit[0], entry_pt[1] - cur_exit[1])
                if d_fwd < best_dist:
                    best_dist = d_fwd
                    best_i = idx
                    best_rev = False
                if s.stitch == "RUN" and not s.needle_path:
                    d_rev = math.hypot(exit_pt[0] - cur_exit[0], exit_pt[1] - cur_exit[1])
                    if d_rev < best_dist:
                        best_dist = d_rev
                        best_i = idx
                        best_rev = True
            s, entry_pt, exit_pt = items.pop(best_i)
            if best_rev:
                s = replace(s, outline=s.outline[::-1])
                cur_exit = entry_pt
            else:
                cur_exit = exit_pt
            ordered_group.append(s)
        return ordered_group, cur_exit

    ordered_regions = [reg for _, reg in ordered]
    before_edges, is_border_flags = _collect_region_layer_edges(
        ordered_regions,
        final_stitches,
        (height, width),
        scale,
        base_owner=base_owner,
        is_letter_route=final_letter_routes,
        is_short_run_dot=final_short_run_dots,
    )
    active_uids = []
    item_color = {}
    item_tier = {}
    for idx, reg in enumerate(ordered_regions):
        uid = reg["_uid"]
        pcs = region_pieces.get(uid, ())
        if not pcs:
            continue
        active_uids.append(uid)
        b, g, r = reg["bgr"]
        c_hex = f"#{r:02X}{g:02X}{b:02X}"
        item_color[uid] = c_hex
        if "route" in reg:
            item_tier[uid] = 3
        elif final_letter_routes[idx]:
            item_tier[uid] = 2
        elif final_stitches[idx] == "RUN" or reg.get("fine_line"):
            item_tier[uid] = 1
        elif is_border_flags[idx]:
            item_tier[uid] = 2
        else:
            item_tier[uid] = 0

    is_compact = any(r.get("compact") for r in regions)
    if is_compact:
        color_priority_fn = lambda c: (_color_tier(c), c)
    else:
        color_priority_fn = lambda c: (_color_tier(c), -color_fill_area.get(c, 0.0), c)

    batches = _order_objects(active_uids, item_color, item_tier, color_priority_fn, before_edges)
    shapes = []
    for _, batch_uids in batches:
        batch_fills = []
        batch_runs = []
        batch_thin_borders = []
        batch_borders = []
        for uid in batch_uids:
            tier = item_tier[uid]
            for s in region_pieces[uid]:
                if s.needle_path:
                    batch_borders.append(s)
                elif s.stitch == "RUN":
                    batch_runs.append(s)
                elif tier > 0:
                    batch_thin_borders.append(s)
                else:
                    batch_fills.append(s)
        fills, last_exit = _order_by_entry_exit(batch_fills)
        runs, last_exit = _order_by_entry_exit(batch_runs, start_from=last_exit)
        thin_borders, last_exit = _order_by_entry_exit(batch_thin_borders, start_from=last_exit)
        borders, _ = _order_by_entry_exit(batch_borders, start_from=last_exit)
        shapes.extend(fills)
        shapes.extend(runs)
        shapes.extend(thin_borders)
        shapes.extend(borders)

    if is_compact:
        merged = {}
        by_id = {row["region"]: row for row in summary}
        merged_ids = set()
        for i, shape in enumerate(shapes):
            key = (shape.color, shape.stitch, bool(shape.needle_path))
            if key not in merged:
                merged[key] = {name: value for name, value in by_id[shape.region].items() if name != "fill_geometry"}
                merged[key]["shapes"] = 0
            row = merged[key]
            row["shapes"] += 1
            if shape.region not in merged_ids and "fill_geometry" in by_id[shape.region]:
                row.setdefault("fill_geometry", []).extend(by_id[shape.region]["fill_geometry"])
            merged_ids.add(shape.region)
            needle_path = () if shape.region in incomplete_satin_routes else shape.needle_path
            shapes[i] = replace(shape, region=row["region"], needle_path=needle_path)
        summary = list(merged.values())
    elif incomplete_satin_routes:
        # Keep the planned outline, color block and finishing order. PES will
        # cover this polygon with scanlines instead of the incomplete rails.
        shapes = [replace(s, needle_path=()) if s.region in incomplete_satin_routes else s for s in shapes]
    if not shapes:
        raise ArtworkError("no_regions", "Không tìm thấy hình có thể vẽ.")
    non_gui = bool(args.plan or getattr(args, "export_pes", None))
    # These limits bound the number of mouse actions in native drawing.
    if not non_gui:
        points = sum(len(shape.needle_path or shape.outline) + sum(map(len, shape.holes)) for shape in shapes)
        if len(shapes) > 350 or points > 10000:
            raise ValueError("Artwork có quá nhiều điểm để vẽ. Hãy bớt màu hoặc tăng --min-area-mm2.")
    plan = {"image": args.image.name, "width_mm": args.width_mm, "height_mm": round(height * scale, 2),
            "colors": len({shape.color for shape in shapes}) if non_gui else colors,
            "regions": summary, "simplified": simplified}
    return shapes, plan


def plan_as_dict(shapes, plan):
    return {"schema_version": 1, **plan, "shapes": [asdict(shape) for shape in shapes]}


def draw_positions(shapes, plan, bounds, field_width, field_height):
    left, top, right, bottom = bounds
    if right - left < 80 or bottom - top < 80:
        raise ValueError("Khung màn hình quá nhỏ hoặc hai điểm sai thứ tự.")
    x_scale = (right - left) / field_width
    y_scale = (bottom - top) / field_height
    if abs(x_scale / y_scale - 1) > 0.055:
        raise ValueError("Tỷ lệ hai cạnh đã đo lệch nhau. Kiểm tra số mm và hai điểm góc.")
    if plan["width_mm"] * x_scale > right - left - 16 or plan["height_mm"] * y_scale > bottom - top - 16:
        raise ValueError("Mẫu không vừa khung đã đo. Chọn khung lớn hơn hoặc giảm --width-mm.")
    cx, cy = (left + right) / 2, (top + bottom) / 2

    def map_points(points, region, minimum, closed):
        result = []
        for x, y in points:
            point = (round(cx + x * x_scale), round(cy + y * y_scale))
            if not left + 4 <= point[0] <= right - 4 or not top + 4 <= point[1] <= bottom - 4:
                raise ValueError(f"Điểm vùng {region} vượt khung vẽ.")
            if not result or result[-1] != point:
                result.append(point)
        if closed and result and result[0] == result[-1]:
            result.pop()
        if len(set(result)) < minimum or (closed and cv2.contourArea(np.asarray(result, dtype=np.int32)) < 2):
            raise ValueError(f"Vùng {region} quá nhỏ trên màn hình. Zoom lớn hơn hoặc tăng --min-area-mm2.")
        return tuple(result)

    positioned = []
    for shape in shapes:
        if shape.needle_path:
            path = map_points(shape.needle_path, shape.region, 2, False)
            positioned.append((shape, path, ()))
            continue
        closed = shape.stitch != "RUN"
        outline = map_points(shape.outline, shape.region, 3 if closed else 2, closed)
        holes = tuple(map_points(hole, shape.region, 3, True) for hole in shape.holes)
        positioned.append((shape, outline, holes))
    return positioned
