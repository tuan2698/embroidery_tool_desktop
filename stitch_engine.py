"""Prepare artwork and classify regions for native digitizing."""

import base64
import gzip
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
from types import SimpleNamespace
from xml.etree.ElementTree import ParseError

import cv2
import numpy as np


from artwork_import import (MAX_FILE_BYTES, ArtworkError, decode_pixels, decode_source,
                            rasterize_svg, read_svg_document)
from mau_theu import (FEATURE_NAMES_V2, MAX_REGIONS, OPAQUE_ALPHA, STITCH_TYPES,
                      TooManyRegionsError, extract_regions, measure_region_v2, segment_colors)


MAX_COLOR_CLUSTERS = 12
NORMAL_DESIGN_WIDTH_MM = 80.0
PES_SVG_CURVE_ERROR_MM = 0.003
# PES rounds each axis to 0.1 mm, so a point can move by half the cell diagonal.
PES_SVG_HOLE_CLEARANCE_MM = math.hypot(0.05, 0.05)


def decode_artwork(path, *, width_mm=None, svg_document=None):
    return decode_pixels(path, width_mm=width_mm, svg_document=svg_document)


def _svg_document(path):
    try:
        return read_svg_document(path)
    except FileNotFoundError as error:
        raise ArtworkError("image_missing", str(error), file=path.name) from error
    except (OSError, ValueError, ParseError) as error:
        raise ArtworkError("image_unreadable", str(error), file=path.name) from error


def _load_svg_layers(path, document, width_mm=None, **precision):
    try:
        from artwork_svg import read_svg_layers

        return read_svg_layers(path, width_mm=width_mm, document=document, **precision)
    except ArtworkError:
        raise
    except Exception as error:
        raise ArtworkError("image_unreadable", str(error), file=path.name) from error


def _detect_visible(image, background):
    visible = image[:, :, 3] >= 128
    opaque = image[:, :, 3] >= OPAQUE_ALPHA
    if opaque.sum() >= 0.80 * visible.sum():
        visible = opaque
    removed_background = None
    if background != "keep" and (background != "auto" or visible.all()):
        rgb = image[:, :, :3]
        if background == "auto":
            edge = np.vstack((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1])).astype(np.int16)
            base = np.median(edge, axis=0)
            if np.mean(np.max(np.abs(edge - base), axis=1) <= 18) < 0.75:
                base = None
        else:
            if re.fullmatch(r"#[\da-fA-F]{6}", background) is None:
                raise ValueError("--background nhận auto, keep hoặc màu #RRGGBB.")
            base = np.array([int(background[i:i + 2], 16) for i in (5, 3, 1)])
        if base is not None:
            delta = rgb.astype(np.int16) - base
            matching = np.max(np.abs(delta), axis=2) <= 18
            visible &= ~_edge_connected(matching)
            if background == "auto" and base.min() >= 215 and np.ptp(base) <= 24:
                # A pale matte can have a feathered shadow outside the artwork.
                pale_matte = (delta.min(axis=2) >= -48) & (delta.max(axis=2) <= 18)
                shadow = visible & _edge_connected(pale_matte | matching)
                if shadow.sum() <= 0.12 * visible.sum():
                    visible &= ~shadow
            removed_background = base.astype(np.float32)

    return visible, removed_background


def _edge_connected(mask):
    _, components = cv2.connectedComponents(mask.astype(np.uint8), connectivity=4)
    edge_ids = np.unique(np.concatenate((components[0], components[-1],
                                        components[:, 0], components[:, -1])))
    return np.isin(components, edge_ids[edge_ids != 0])


def visible_pixels(image, background):
    return _detect_visible(image, background)[0]


def source_preview(path):
    path = Path(path)
    document = _svg_document(path) if path.suffix.lower() == ".svg" else None
    if document is not None and not document[2]:
        svg = _load_svg_layers(path, document)
        from artwork_svg import svg_preview_pixels

        image, resolution = svg_preview_pixels(svg)
        height, width = image.shape[:2]
        try:
            _, (left, top, right, bottom) = _vector_candidates(svg, "auto")
            frame = [left * resolution / width, top * resolution / height,
                     (right - left) * resolution / width, (bottom - top) * resolution / height]
        except ArtworkError as error:
            if error.code != "image_empty":
                raise
            frame = [0, 0, 1, 1]
    else:
        # Preview PNG only; these pixels do not enter a clean SVG's analysis.
        image = decode_artwork(path, svg_document=document)
        height, width = image.shape[:2]
        visible = visible_pixels(image, "auto")
        x, y, artwork_width, artwork_height = (cv2.boundingRect(visible.astype(np.uint8))
                                               if visible.any() else (0, 0, width, height))
        frame = [x / width, y / height, artwork_width / width, artwork_height / height]
    _, png = cv2.imencode(".png", image)
    return {"png": base64.b64encode(png).decode("ascii"), "frame": frame}


def _read_artwork(path, background, *, width_mm=None, svg_document=None):
    image, lossy = decode_source(path, width_mm=width_mm, svg_document=svg_document)
    visible, removed_background = _detect_visible(image, background)
    if not visible.any():
        raise ArtworkError("image_empty", "Ảnh rỗng sau khi bỏ nền. Nếu cả ảnh là vùng cần thêu, dùng --background keep.")
    image[:, :, 3] = np.where(visible, 255, 0)
    x, y, width, height = cv2.boundingRect(visible.astype(np.uint8))
    if min(width, height) < 4:
        raise ArtworkError("image_too_small", "Hình quá mảnh hoặc quá nhỏ để chia vùng.")
    return image[y:y + height, x:x + width].copy(), removed_background, lossy


def read_image(path, background):
    return _read_artwork(path, background)[0]


def estimate_colors(image):
    lab = cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2LAB)
    points = lab[image[:, :, 3] >= OPAQUE_ALPHA]
    rng = np.random.default_rng(42)
    points = points[rng.choice(len(points), min(len(points), 4000), replace=False)].astype(np.float32)
    maximum = min(len(np.unique(points, axis=0)), MAX_COLOR_CLUSTERS)
    cv2.setRNGSeed(42)
    for count in range(1, maximum):
        _, labels, centers = cv2.kmeans(points, count, None,
                                       (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_MAX_ITER, 26, 0.3),
                                       2, cv2.KMEANS_PP_CENTERS)
        errors = np.linalg.norm(points - centers[labels.ravel()], axis=1)
        if np.percentile(errors, 99) <= 15:
            return count
    return maximum


def color_difference(first, second):
    """CIEDE2000 for two colors in floating-point CIELAB."""
    light1, a1, b1 = map(float, first)
    light2, a2, b2 = map(float, second)
    mean_chroma = (math.hypot(a1, b1) + math.hypot(a2, b2)) / 2
    compensation = 1.5 - 0.5 * math.sqrt(mean_chroma**7 / (mean_chroma**7 + 25**7))
    a1 *= compensation
    a2 *= compensation
    chroma1, chroma2 = math.hypot(a1, b1), math.hypot(a2, b2)
    hue1 = math.degrees(math.atan2(b1, a1)) % 360
    hue2 = math.degrees(math.atan2(b2, a2)) % 360
    mean_light = (light1 + light2) / 2
    mean_chroma = (chroma1 + chroma2) / 2
    hue_delta = 0.0
    mean_hue = hue1 + hue2
    if chroma1 * chroma2:
        hue_delta = hue2 - hue1
        if abs(hue_delta) > 180:
            hue_delta -= math.copysign(360, hue_delta)
            mean_hue += 360 if mean_hue < 360 else -360
        mean_hue /= 2

    hue_radians = math.radians(mean_hue)
    hue_weight = (1 - 0.17 * math.cos(hue_radians - math.radians(30)) + 0.24 * math.cos(2 * hue_radians)
                  + 0.32 * math.cos(3 * hue_radians + math.radians(6))
                  - 0.20 * math.cos(4 * hue_radians - math.radians(63)))
    light_offset = (mean_light - 50)**2
    light = (light2 - light1) / (1 + 0.015 * light_offset / math.sqrt(20 + light_offset))
    chroma = (chroma2 - chroma1) / (1 + 0.045 * mean_chroma)
    hue = (2 * math.sqrt(chroma1 * chroma2) * math.sin(math.radians(hue_delta / 2))
           / (1 + 0.015 * mean_chroma * hue_weight))
    rotation_angle = math.radians(60 * math.exp(-((mean_hue - 275) / 25)**2))
    rotation = (-2 * math.sqrt(mean_chroma**7 / (mean_chroma**7 + 25**7))
                * math.sin(rotation_angle))
    return math.sqrt(light**2 + chroma**2 + hue**2 + rotation * chroma * hue)


def group_colors(counts, compatible):
    groups = []
    for color in np.argsort(-counts, kind="stable"):
        if not counts[color]:
            break
        # Compare to every member so consecutive merges cannot drift to a distant color.
        for group in groups:
            if all(compatible(color, member) for member in group):
                group.append(color)
                break
        else:
            groups.append([color])
    return groups


def flatten_texture(labels, groups, lab, width_mm=NORMAL_DESIGN_WIDTH_MM):
    """Merge interleaved shades within each connected patch of the motif."""
    color_count = len(lab)
    counts = np.bincount(labels[labels >= 0], minlength=color_count)
    # Detect source raster texture at the nominal design width so shrinking cannot erase real features.
    radius = max(1, min(12, round(0.65 * labels.shape[1] / NORMAL_DESIGN_WIDTH_MM)))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))
    fragmented = set()
    contacts = np.zeros((color_count, color_count), dtype=np.int32)
    for color in np.flatnonzero(counts):
        mask = (labels == color).astype(np.uint8)
        # Use opening as a texture signal. The output keeps the original foreground mask.
        if cv2.connectedComponents(mask)[0] > 8:
            opened = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
            if cv2.countNonZero(opened) < 0.5 * counts[color]:
                fragmented.add(color)
        border = labels[(cv2.dilate(mask, None) != 0) & (mask == 0)]
        contacts[color] = np.bincount(border[border >= 0], minlength=color_count)

    source_colors = {group[0]: group for group in groups}

    def compatible(first, second):
        if (first not in fragmented and second not in fragmented
                or contacts[first, second] + contacts[second, first] < max(8, 2 * radius)):
            return False
        return all(abs(lab[a, 0] - lab[b, 0]) <= 28 and np.linalg.norm(lab[a, 1:] - lab[b, 1:]) <= 7
                   and color_difference(lab[a], lab[b]) <= 23
                   for a in source_colors[first] for b in source_colors[second])

    changed = False
    for group in group_colors(counts, compatible):
        if len(group) == 1:
            continue
        family = np.isin(labels, group).astype(np.uint8)
        component_count, components = cv2.connectedComponents(family)
        areas = [np.bincount(components[labels == color], minlength=component_count) for color in group]
        dominant = np.asarray(group)[np.argmax(areas, axis=0)]
        foreground = family != 0
        replacements = dominant[components[foreground]]
        if np.any(replacements != labels[foreground]):
            labels[foreground] = replacements
            changed = True
    return changed


def _to_linear_rgb(srgb):
    scaled = np.clip(srgb / 255.0, 0.0, 1.0)
    return np.where(scaled <= 0.04045, scaled / 12.92, ((scaled + 0.055) / 1.055) ** 2.4)


def _to_srgb(linear):
    scaled = np.clip(linear, 0.0, 1.0)
    return np.where(scaled <= 0.0031308, scaled * 12.92, 1.055 * (scaled ** (1.0 / 2.4)) - 0.055) * 255.0


def _segment_distance_srgb(points, first, second):
    """Minimum sRGB distance from points to the sRGB or linear-RGB blend curve between first and second."""
    delta = second - first
    denom = float(np.dot(delta, delta))
    if denom < 1e-6:
        return np.linalg.norm(points - first, axis=1)
    ratio = np.clip(((points - first) @ delta) / denom, 0.0, 1.0)
    srgb_distance = np.linalg.norm(points - (first + ratio[:, None] * delta), axis=1)

    first_lin = _to_linear_rgb(first)
    second_lin = _to_linear_rgb(second)
    delta_lin = second_lin - first_lin
    denom_lin = float(np.dot(delta_lin, delta_lin))
    if denom_lin < 1e-9:
        return srgb_distance
    points_lin = _to_linear_rgb(points)
    ratio_lin = np.clip(((points_lin - first_lin) @ delta_lin) / denom_lin, 0.0, 1.0)
    projected = _to_srgb(first_lin + ratio_lin[:, None] * delta_lin)
    return np.minimum(srgb_distance, np.linalg.norm(points - projected, axis=1))


def _cluster_lab(pixels_lab, max_clusters):
    if not len(pixels_lab):
        return np.empty((0, 3), dtype=np.float32)
    rng = np.random.default_rng(42)
    sample = pixels_lab[rng.choice(len(pixels_lab), min(len(pixels_lab), 30000), replace=False)]
    distinct = np.unique(sample, axis=0)
    if len(distinct) <= max_clusters:
        return distinct.astype(np.float32)
    cv2.setRNGSeed(42)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.2)
    _, _, palette = cv2.kmeans(sample, max_clusters, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    return palette.astype(np.float32)


def _assign_lab(pixels_lab, palette_lab):
    best_distance = np.full(len(pixels_lab), np.inf, dtype=np.float32)
    assignments = np.zeros(len(pixels_lab), dtype=np.int16)
    for index, center in enumerate(palette_lab):
        distance = np.square(pixels_lab - center).sum(axis=1)
        closer = distance < best_distance
        best_distance[closer] = distance[closer]
        assignments[closer] = index
    return assignments


def _explain_against_color(coords, points_bgr, color_id, clean_bgrs, near, near_bg, background_bgr):
    explained = np.zeros(len(points_bgr), dtype=bool)
    nearby = near[color_id][coords]
    if not nearby.any():
        return explained
    color_bgr = clean_bgrs[color_id]
    explained[nearby] |= np.linalg.norm(points_bgr[nearby] - color_bgr, axis=1) <= 18.0
    for other in range(len(clean_bgrs)):
        if other == color_id:
            continue
        both = (~explained) & nearby & near[other][coords]
        if both.any():
            explained[both] |= _segment_distance_srgb(points_bgr[both], color_bgr, clean_bgrs[other]) <= 20.0
    if near_bg is not None:
        both_bg = (~explained) & nearby & near_bg[coords]
        if both_bg.any():
            explained[both_bg] |= _segment_distance_srgb(points_bgr[both_bg], color_bgr, background_bgr) <= 20.0
    return explained


def _segment_preview_colors(image, background_color=None):
    """Quantize preview colors from interior pixels first so 1-2px antialiased edges do not mint halo colors."""
    foreground = image[:, :, 3] >= OPAQUE_ALPHA
    if not foreground.any():
        raise ValueError("Không còn vùng nhìn thấy sau khi thu nhỏ ảnh.")

    bgr = image[:, :, :3].astype(np.float32)
    lab_u8 = cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2LAB).astype(np.float32)
    bg_bgr = None if background_color is None else np.asarray(background_color, dtype=np.float32)

    kernel3 = np.ones((3, 3), np.uint8)
    kernel7 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    eroded_fg = cv2.erode(foreground.astype(np.uint8), kernel3) > 0
    gradient = np.linalg.norm(cv2.dilate(lab_u8, kernel3) - cv2.erode(lab_u8, kernel3), axis=2)
    interior = eroded_fg & (gradient <= 10.0)
    if int(interior.sum()) < 16:
        return segment_colors(image, MAX_COLOR_CLUSTERS)

    interior_lab = lab_u8[interior]
    palette_lab = _cluster_lab(interior_lab, MAX_COLOR_CLUSTERS)
    interior_assign = _assign_lab(interior_lab, palette_lab)

    clean_labels = np.full(foreground.shape, -1, dtype=np.int16)
    clean_labels[interior] = interior_assign
    interior_counts = np.bincount(interior_assign, minlength=len(palette_lab))

    active = np.flatnonzero(interior_counts)
    remap = np.full(len(palette_lab), -1, dtype=np.int16)
    clean_bgrs = []
    clean_labs = []
    for new_id, old_id in enumerate(active):
        remap[old_id] = new_id
        mask = clean_labels == old_id
        clean_bgrs.append(np.median(bgr[mask], axis=0))
        clean_labs.append(np.median(lab_u8[mask], axis=0))
    clean_labels[interior] = remap[clean_labels[interior]]

    edge = foreground & ~interior
    near = [cv2.dilate((clean_labels == color).astype(np.uint8), kernel7) > 0 for color in range(len(clean_bgrs))]
    near_bg = (
        cv2.dilate((~foreground).astype(np.uint8), kernel7, borderType=cv2.BORDER_CONSTANT, borderValue=1) > 0
        if bg_bgr is not None else None
    )

    edge_coords = np.nonzero(edge)
    edge_bgr = bgr[edge_coords]
    is_explained = np.zeros(len(edge_bgr), dtype=bool)
    for color, color_bgr in enumerate(clean_bgrs):
        nearby = near[color][edge_coords]
        if nearby.any():
            is_explained[nearby] |= np.linalg.norm(edge_bgr[nearby] - color_bgr, axis=1) <= 18.0
    for first in range(len(clean_bgrs)):
        nearby_first = near[first][edge_coords]
        if not nearby_first.any():
            continue
        for second in range(first + 1, len(clean_bgrs)):
            both = (~is_explained) & nearby_first & near[second][edge_coords]
            if both.any():
                is_explained[both] |= _segment_distance_srgb(edge_bgr[both], clean_bgrs[first], clean_bgrs[second]) <= 20.0
        if near_bg is not None:
            both_bg = (~is_explained) & nearby_first & near_bg[edge_coords]
            if both_bg.any():
                is_explained[both_bg] |= _segment_distance_srgb(edge_bgr[both_bg], clean_bgrs[first], bg_bgr) <= 20.0

    unexplained = np.zeros(foreground.shape, dtype=bool)
    unexplained[edge_coords[0][~is_explained], edge_coords[1][~is_explained]] = True

    # Attach 1-2px extensions of existing interior colors before looking for new thin-detail colors.
    if unexplained.any():
        unex_coords = np.nonzero(unexplained)
        unex_bgr = bgr[unex_coords]
        best_dist = np.full(len(unex_bgr), np.inf, dtype=np.float32)
        best_color = np.full(len(unex_bgr), -1, dtype=np.int16)
        for color, color_bgr in enumerate(clean_bgrs):
            dist = np.linalg.norm(unex_bgr - color_bgr, axis=1)
            closer = dist < best_dist
            best_dist[closer] = dist[closer]
            best_color[closer] = color
        matched = best_dist <= 18.0
        if matched.any():
            updated = set()
            for color in np.unique(best_color[matched]):
                selected = matched & (best_color == color)
                clean_labels[unex_coords[0][selected], unex_coords[1][selected]] = color
                unexplained[unex_coords[0][selected], unex_coords[1][selected]] = False
                near[color] = cv2.dilate((clean_labels == color).astype(np.uint8), kernel7) > 0
                updated.add(int(color))
            if unexplained.any():
                rem_coords = np.nonzero(unexplained)
                rem_bgr = bgr[rem_coords]
                rem_explained = np.zeros(len(rem_bgr), dtype=bool)
                for color in updated:
                    rem_explained |= _explain_against_color(rem_coords, rem_bgr, color, clean_bgrs, near, near_bg, bg_bgr)
                unexplained[rem_coords[0][rem_explained], rem_coords[1][rem_explained]] = False

    # Preserve genuine 1-2px fine details (such as dark outlines or whiskers) not explained by neighbor blends,
    # even when gradients or light noise filled all provisional interior slots before merging.
    detail_colors = 0
    while unexplained.any() and detail_colors < MAX_COLOR_CLUSTERS:
        unex_coords = np.nonzero(unexplained)
        unex_lab = lab_u8[unex_coords]
        remaining_slots = MAX_COLOR_CLUSTERS - detail_colors
        candidate_lab = _cluster_lab(unex_lab, min(remaining_slots, 4))
        candidate_assign = _assign_lab(unex_lab, candidate_lab)
        candidate_counts = np.bincount(candidate_assign, minlength=len(candidate_lab))
        best = int(np.argmax(candidate_counts))
        if candidate_counts[best] < 3:
            break
        selected = candidate_assign == best
        new_bgr = np.median(bgr[unex_coords[0][selected], unex_coords[1][selected]], axis=0)
        new_lab = np.median(unex_lab[selected], axis=0)
        core = np.linalg.norm(bgr[unex_coords] - new_bgr, axis=1) <= 20.0
        if not core.any():
            core = selected
        core_mask = np.zeros(foreground.shape, dtype=np.uint8)
        core_mask[unex_coords[0][core], unex_coords[1][core]] = 1
        _, _, stats, _ = cv2.connectedComponentsWithStats(core_mask, connectivity=8)
        if len(stats) <= 1 or int(stats[1:, cv2.CC_STAT_AREA].max()) < 3:
            unexplained[core_mask > 0] = False
            continue

        new_id = len(clean_bgrs)
        clean_bgrs.append(new_bgr)
        clean_labs.append(new_lab)
        detail_colors += 1
        clean_labels[core_mask > 0] = new_id
        unexplained[core_mask > 0] = False
        near.append(cv2.dilate(core_mask, kernel7) > 0)

        if unexplained.any():
            rem_coords = np.nonzero(unexplained)
            rem_bgr = bgr[rem_coords]
            rem_explained = _explain_against_color(rem_coords, rem_bgr, new_id, clean_bgrs, near, near_bg, bg_bgr)
            unexplained[rem_coords[0][rem_explained], rem_coords[1][rem_explained]] = False

    # Assign antialiased edge pixels to their closest local neighboring clean color to prevent third-color halos.
    labels = clean_labels.copy()
    remaining_edge = foreground & (labels < 0)
    if remaining_edge.any():
        palette_array = np.asarray(clean_labs, dtype=np.float32)
        rem_coords = np.nonzero(remaining_edge)
        rem_lab = lab_u8[rem_coords]
        best_dist = np.full(len(rem_lab), np.inf, dtype=np.float32)
        best_label = np.full(len(rem_lab), -1, dtype=np.int16)
        for color in range(len(clean_labs)):
            nearby = near[color][rem_coords]
            if not nearby.any():
                continue
            dist = np.square(rem_lab[nearby] - palette_array[color]).sum(axis=1)
            indices = np.flatnonzero(nearby)
            better = dist < best_dist[indices]
            best_dist[indices[better]] = dist[better]
            best_label[indices[better]] = color
        missing = best_label < 0
        if missing.any():
            best_label[missing] = _assign_lab(rem_lab[missing], palette_array)
        labels[rem_coords] = best_label
    return labels


def _reduce_palette(labels, image, max_colors):
    """Merge perceptually closest remaining colors until at most max_colors remain, preserving high-contrast details."""
    counts = np.bincount(labels[labels >= 0]).astype(np.int64)
    active = list(np.flatnonzero(counts))
    if len(active) <= max_colors:
        return False
    palette = np.zeros((1, len(counts), 3), dtype=np.float32)
    for color in active:
        palette[0, color] = np.median(image[labels == color, :3], axis=0) / 255
    lab = cv2.cvtColor(palette, cv2.COLOR_BGR2LAB)[0]
    while len(active) > max_colors:
        _, first, second = min(
            ((color_difference(lab[a], lab[b]), a, b)
             for index, a in enumerate(active)
             for b in active[index + 1:]),
            key=lambda entry: entry[0],
        )
        winner, loser = (first, second) if counts[first] >= counts[second] else (second, first)
        labels[labels == loser] = winner
        counts[winner] += counts[loser]
        counts[loser] = 0
        active.remove(loser)
        merged_bgr = (np.median(image[labels == winner, :3], axis=0) / 255).astype(np.float32).reshape(1, 1, 3)
        lab[winner] = cv2.cvtColor(merged_bgr, cv2.COLOR_BGR2LAB)[0, 0]
    return True


def _collapse_smooth_gradients(labels, lab, counts):
    """Collapse single-hue smooth gradient ramps (>=3 physically touching bands after
    near-duplicate grouping, adjacent step dE<=10.5 and bounded total span dE<=18)
    without merging 2-color flat subtle borders or wide multi-hue gradients."""
    active = [int(c) for c in np.flatnonzero(counts)]
    if len(active) < 3:
        return False
    adj = {c: set() for c in active}
    masks = {c: (labels == c).astype(np.uint8) for c in active}
    for i, a in enumerate(active):
        dil = cv2.dilate(masks[a], None) != 0
        touching = labels[dil & (masks[a] == 0)]
        touch_counts = np.bincount(touching[touching >= 0], minlength=len(counts))
        for b in active[i + 1:]:
            if touch_counts[b] >= 8 and color_difference(lab[a], lab[b]) <= 10.5:
                adj[a].add(b)
                adj[b].add(a)

    visited = set()
    changed = False
    for start in active:
        if start in visited or not adj[start]:
            continue
        comp = []
        stack = [start]
        visited.add(start)
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for nxt in adj[cur]:
                if nxt not in visited:
                    visited.add(nxt)
                    stack.append(nxt)
        if len(comp) < 3:
            continue
        span = max(color_difference(lab[a], lab[b])
                   for i, a in enumerate(comp) for b in comp[i + 1:])
        if span <= 18.0:
            dominant = max(comp, key=lambda c: int(counts[c]))
            others = [c for c in comp if c != dominant]
            labels[np.isin(labels, others)] = dominant
            changed = True
    return changed


def preview_color_map(image, width_mm, colors, *, raster, background_color=None):
    labels = _segment_preview_colors(image, background_color=background_color)
    counts = np.bincount(labels[labels >= 0])
    palette = np.zeros((1, len(counts), 3), dtype=np.float32)
    for color in np.flatnonzero(counts):
        palette[0, color] = np.median(image[labels == color, :3], axis=0) / 255
    lab = cv2.cvtColor(palette, cv2.COLOR_BGR2LAB)[0]
    groups = group_colors(counts, lambda a, b: color_difference(lab[a], lab[b]) <= 5)
    for dominant, *similar in groups:
        if similar:
            labels[np.isin(labels, similar)] = dominant
    counts_after = np.bincount(labels[labels >= 0], minlength=len(counts))
    palette_after = np.zeros((1, len(counts_after), 3), dtype=np.float32)
    for color in np.flatnonzero(counts_after):
        palette_after[0, color] = np.median(image[labels == color, :3], axis=0) / 255
    lab_after = cv2.cvtColor(palette_after, cv2.COLOR_BGR2LAB)[0]
    gradient_merged = _collapse_smooth_gradients(labels, lab_after, counts_after)
    # Always evaluate texture flattening on raster artwork even when a gradient also merged.
    texture_flattened = bool(raster and len(groups) > 1 and flatten_texture(labels, groups, lab, width_mm))
    flattened = gradient_merged or texture_flattened
    if _reduce_palette(labels, image, colors):
        return labels, True
    return labels, flattened


class _GradientForest:
    """Pack flat GBDT trees so NumPy can follow one level of every tree at once."""

    def __init__(self, model):
        classes = model["classes"]
        self.initial = np.asarray(model["init_scores"], dtype=np.float64)
        if self.initial.shape != (len(classes),) or not np.isfinite(self.initial).all():
            raise ValueError("Điểm khởi tạo của model GBDT không hợp lệ.")
        roots, columns, thresholds, lefts, rights, missing, values, tree_classes = (
            [] for _ in range(8)
        )
        depth = 0
        for tree in model["trees"]:
            nodes = tree["nodes"]
            class_index = tree["class_index"]
            if type(class_index) is not int or not 0 <= class_index < len(classes) or not nodes:
                raise ValueError("Cây GBDT không hợp lệ.")
            offset = len(columns)
            roots.append(offset)
            tree_classes.append(class_index)
            for index, node in enumerate(nodes):
                if len(node) == 1 and math.isfinite(node[0]):
                    columns.append(0)
                    thresholds.append(0.0)
                    lefts.append(offset + index)
                    rights.append(offset + index)
                    missing.append(False)
                    values.append(node[0])
                    continue
                if len(node) != 5:
                    raise ValueError("Nút GBDT không hợp lệ.")
                feature, threshold, left, right, missing_left = node
                if (type(feature) is not int or not 0 <= feature < len(FEATURE_NAMES_V2)
                        or not math.isfinite(threshold) or type(missing_left) is not bool
                        or type(left) is not int or type(right) is not int
                        or not (0 <= left < len(nodes) and 0 <= right < len(nodes))):
                    raise ValueError("Nút phân nhánh GBDT không hợp lệ.")
                columns.append(feature)
                thresholds.append(threshold)
                lefts.append(offset + left)
                rights.append(offset + right)
                missing.append(missing_left)
                values.append(0.0)
            # Reject cycles and unlinked nodes before any inference or traversal.
            pending = [(0, 0)]
            visited = set()
            while pending:
                node, level = pending.pop()
                if node in visited:
                    raise ValueError("Các nhánh của cây GBDT không hợp lệ.")
                visited.add(node)
                if len(nodes[node]) == 1:
                    depth = max(depth, level)
                else:
                    pending.extend(((nodes[node][2], level + 1), (nodes[node][3], level + 1)))
            if len(visited) != len(nodes):
                raise ValueError("Cây GBDT có nút không nối với gốc.")
        self.depth = depth
        self.roots = np.asarray(roots, dtype=np.intp)
        self.columns = np.asarray(columns, dtype=np.intp)
        self.thresholds = np.asarray(thresholds, dtype=np.float64)
        self.lefts = np.asarray(lefts, dtype=np.intp)
        self.rights = np.asarray(rights, dtype=np.intp)
        self.missing_left = np.asarray(missing, dtype=np.bool_)
        self.values = np.asarray(values, dtype=np.float64)
        self.tree_classes = np.eye(len(classes))[tree_classes]

    def probabilities(self, features):
        indices = self.roots
        if features.ndim == 1:
            # A single region can evaluate every split once, then follow index lookups.
            observed = features[self.columns]
            go_left = observed <= self.thresholds
            if np.isnan(features).any():
                np.copyto(go_left, self.missing_left, where=np.isnan(observed))
            next_node = np.where(go_left, self.lefts, self.rights)
            for _ in range(self.depth):
                indices = next_node[indices]
        else:
            # A large batch saves memory by evaluating only the nodes each row reaches.
            rows = np.arange(len(features))[:, None]
            has_missing = np.isnan(features).any()
            for _ in range(self.depth):
                observed = features[rows, self.columns[indices]]
                go_left = observed <= self.thresholds[indices]
                if has_missing:
                    np.copyto(go_left, self.missing_left[indices], where=np.isnan(observed))
                indices = np.where(go_left, self.lefts[indices], self.rights[indices])
        # Exported leaf values already include the trainer's learning-rate scaling.
        leaves = self.values[indices]
        if features.ndim == 2 and self.depth == 0:
            leaves = np.broadcast_to(leaves, (len(features), len(self.roots)))
        logits = self.initial + np.einsum("...t,tc->...c", leaves, self.tree_classes)
        weights = np.exp(logits - logits.max(axis=-1, keepdims=True))
        return weights / weights.sum(axis=-1, keepdims=True)


class _LoadedGBDT(dict):
    def __init__(self, model):
        super().__init__(model)
        self.forest = _GradientForest(model)


def load_model(path):
    data = json.loads(gzip.decompress(path.read_bytes()))
    if not isinstance(data, dict):
        raise ValueError("Model không tương thích với bộ chạy.")
    classes = data.get("classes")
    trees = data.get("trees")
    if (data.get("version") not in (1, 2) or not isinstance(classes, list)
            or not all(isinstance(name, str) for name in classes)
            or set(classes) != set(STITCH_TYPES) or not isinstance(trees, list) or not trees):
        raise ValueError("Model không tương thích với bộ chạy.")
    if data["version"] == 1:
        return data
    if (len(classes) != len(STITCH_TYPES)
            or data.get("feature_names") != list(FEATURE_NAMES_V2)
            or data.get("model_type") not in ("rf", "gbdt")):
        raise ValueError("Model v2 không tương thích với bộ chạy.")
    if data["model_type"] == "gbdt":
        try:
            return _LoadedGBDT(data)
        except (KeyError, TypeError, OverflowError) as error:
            raise ValueError("Model GBDT không tương thích với bộ chạy.") from error
    return data


def model_for_artwork(model, args):
    adaptation = model.get("sample_adaptation")
    if not adaptation:
        return model
    if getattr(args, "stitch", "auto") != "auto" or getattr(args, "fill_angle", None) is not None:
        return model
    options = (args.width_mm, args.min_area_mm2, args.background, args.colors)
    if options != (adaptation["width_mm"], adaptation["min_area_mm2"], "auto", None):
        return model
    try:
        if args.image.stat().st_size > MAX_FILE_BYTES:
            return model
        with args.image.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
    except OSError:
        # The artwork loader returns the existing structured missing/unreadable error.
        return model
    if digest != adaptation["artwork_sha256"]:
        return model
    return adaptation["classifier"]


def _forest_totals(model, features):
    totals = np.zeros(len(model["classes"]))
    for tree in model["trees"]:
        index = 0
        while len(tree[index]) == 4:
            feature, threshold, left, right = tree[index]
            index = left if float(features[feature]) <= threshold else right
        totals += tree[index]
    return totals


class _RegionFeatures(list):
    """A six-value legacy feature list with the corresponding v2 measurements."""

    def __init__(self, features, features_v2):
        super().__init__(features)
        self.features_v2 = features_v2


def _classification_features(model, features):
    if model.get("version", 1) == 1:
        return np.asarray(features, dtype=np.float32)[..., :6]
    vector = np.asarray(getattr(features, "features_v2", features), dtype=np.float64)
    if vector.ndim not in (1, 2) or vector.shape[-1] != len(FEATURE_NAMES_V2):
        raise ValueError("Model v2 cần đủ 18 đặc trưng mỗi vùng.")
    return vector


def _probabilities(model, features):
    if model.get("model_type") == "gbdt" and model.get("version") == 2:
        forest = model.forest if isinstance(model, _LoadedGBDT) else _GradientForest(model)
        return forest.probabilities(features)
    if features.ndim == 1:
        return _forest_totals(model, features.astype(np.float32, copy=False)) / len(model["trees"])
    totals = np.empty((len(features), len(model["classes"])), dtype=np.float64)
    for index, row in enumerate(features):
        totals[index] = _forest_totals(model, row.astype(np.float32, copy=False))
    return totals / len(model["trees"])


def classify_proba(model, features):
    """Return class probabilities for a single feature vector or a matrix of regions."""
    return _probabilities(model, _classification_features(model, features))


def _best_prediction(model, features, probabilities):
    classes = model["classes"]
    best = int(probabilities.argmax())
    stitch = classes[best]
    if model.get("version") == 2 and model.get("model_type") == "gbdt":
        policies = model.get("thresholds", {})
        thin = policies.get("satin_thin_boost")
        if (stitch == "RUN" and thin and thin["min_w"] <= features[1] <= thin["max_w"]
                and "SATIN" in classes):
            satin = classes.index("SATIN")
            if probabilities[satin] >= thin["min_prob"]:
                best = satin
                stitch = "SATIN"
        wide = policies.get("satin_wide_guard", {})
        if stitch == "SATIN" and features[11] > wide.get("max_w", 9.0) and "TATAMI" in classes:
            tatami = classes.index("TATAMI")
            if probabilities[tatami] >= wide.get("min_prob", 0.30):
                best = tatami
                stitch = "TATAMI"
    return stitch, float(probabilities[best])


def classify_batch(model, features):
    """Apply the same decision policy as classify, reusing each tree across rows."""
    if len(features) == 0:
        return []
    rows = np.atleast_2d(_classification_features(model, features))
    return [_best_prediction(model, row, probabilities)
            for row, probabilities in zip(rows, _probabilities(model, rows))]


def classify(model, features):
    vector = _classification_features(model, features)
    if model.get("version", 1) == 1:
        totals = _forest_totals(model, vector)
        best = int(totals.argmax())
        return model["classes"][best], float(totals[best] / len(model["trees"]))
    return _best_prediction(model, vector, _probabilities(model, vector))


def thin(mask):
    image = np.pad(mask, 1)
    center = image[1:-1, 1:-1]
    neighbors = (image[:-2, 1:-1], image[:-2, 2:], image[1:-1, 2:], image[2:, 2:],
                 image[2:, 1:-1], image[2:, :-2], image[1:-1, :-2], image[:-2, :-2])
    north, _, east, _, south, _, west, _ = neighbors
    while True:
        changes = 0
        for first, second in (((north, east, south), (east, south, west)),
                              ((north, east, west), (north, south, west))):
            count = sum(neighbors)
            transitions = sum((a == 0) & (b == 1) for a, b in zip(neighbors, neighbors[1:] + neighbors[:1]))
            remove = ((center == 1) & (count >= 2) & (count <= 6) & (transitions == 1)
                      & ((first[0] * first[1] * first[2]) == 0)
                      & ((second[0] * second[1] * second[2]) == 0))
            changes += int(np.count_nonzero(remove))
            center[remove] = 0
        if not changes:
            return center


def skeleton_graph(mask):
    skeleton = {(int(x), int(y)) for y, x in zip(*np.nonzero(thin(mask)))}
    graph = {}
    for x, y in skeleton:
        adjacent = set()
        for dx, dy in ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1)):
            if (x + dx, y + dy) not in skeleton:
                continue
            if dx and dy and ((x + dx, y) in skeleton or (x, y + dy) in skeleton):
                continue
            adjacent.add((x + dx, y + dy))
        graph[x, y] = adjacent
    return graph


def running_paths(mask, mm_per_pixel):
    """Walk each connected skeleton component as one continuous DFS/backtracking run path
    so branched line-art drawings avoid hundreds of unnecessary trims and jumps."""
    graph = skeleton_graph(mask)
    if not graph:
        return []
    junctions = {p for p, links in graph.items() if len(links) != 2}
    eps = max(0.25, 0.22 / mm_per_pixel)
    paths = []
    for start in sorted(graph, key=lambda point: (len(graph[point]) == 2, point)):
        if not graph[start]:
            continue
        route = [start]
        stack = [(start, None)]
        while stack:
            point, incoming = stack[-1]
            if graph[point]:
                chain = [point]
                cur = point
                while graph[cur]:
                    nxt = min(graph[cur])
                    graph[cur].remove(nxt)
                    graph[nxt].remove(cur)
                    chain.append(nxt)
                    cur = nxt
                    if cur in junctions or cur == chain[0]:
                        break
                seg = np.asarray(chain, dtype=np.float32)
                approx = cv2.approxPolyDP(seg, eps, False).reshape(-1, 2)
                for pt in approx[1:]:
                    route.append((float(pt[0]), float(pt[1])))
                # Closed loops return to the junction naturally; open branches backtrack cleanly.
                backtrack = None if chain[0] == chain[-1] else approx[::-1]
                stack.append((cur, backtrack))
                continue
            stack.pop()
            if incoming is not None and stack:
                # Only backtrack if an ancestor still has unvisited edges.
                if any(graph[node] for node, _ in stack):
                    for pt in incoming[1:]:
                        route.append((float(pt[0]), float(pt[1])))
        if len(route) > 1:
            paths.append(np.asarray(route, dtype=np.float32))
    return paths


def smooth_visible_colors(image, width_mm):
    # Average foreground colors without letting transparent pixels bleed into the artwork.
    sigma = min(6.0, 0.40 * image.shape[1] / max(width_mm, NORMAL_DESIGN_WIDTH_MM))
    visible = (image[:, :, 3] >= OPAQUE_ALPHA).astype(np.float32)
    weights = cv2.GaussianBlur(visible, (0, 0), sigma)
    colors = cv2.GaussianBlur(image[:, :, :3] * visible[:, :, None], (0, 0), sigma)
    colors /= np.maximum(weights[:, :, None], 1e-6)
    smoothed = image.copy()
    smoothed[:, :, :3] = np.clip(np.rint(colors), 0, 255).astype(np.uint8)
    return smoothed


def compact_color_map(image, max_colors, background_color=None):
    """Recover flat thread colors from locally uniform interiors of noisy illustrations."""
    bgr = cv2.medianBlur(image[:, :, :3], 3)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    visible = image[:, :, 3] >= OPAQUE_ALPHA
    gradient = np.linalg.norm(cv2.dilate(lab, None) - cv2.erode(lab, None), axis=2)
    core = (gradient < 14) & (cv2.erode(visible.astype(np.uint8), None) > 0)
    bins = bgr.astype(np.int32) // 12
    keys = bins[:, :, 0] * 484 + bins[:, :, 1] * 22 + bins[:, :, 2]
    counts = np.bincount(keys[core])
    palette = []
    minimum_support = max(4, visible.sum() * 0.0004)
    for key in np.argsort(-counts, kind="stable"):
        if counts[key] < minimum_support:
            break
        tone = np.median(lab[core & (keys == key)], axis=0)
        if all(np.linalg.norm(tone - other) > 23 for other in palette):
            palette.append(tone)
    if not palette:
        return None

    best = np.full(visible.shape, np.inf, dtype=np.float32)
    labels = np.zeros(visible.shape, dtype=np.int16)
    for index, tone in enumerate(palette):
        distance = np.linalg.norm(lab - tone, axis=2)
        seeds = core & (distance < 20)
        spatial = cv2.distanceTransform((~seeds).astype(np.uint8), cv2.DIST_L2, 5)
        cost = spatial + 0.22 * distance
        labels[cost < best] = index
        np.minimum(best, cost, out=best)
    # Merge shades of the same thread before removing fringe components.
    palette_lab = np.asarray(palette) * (100 / 255, 1, 1) - (0, 128, 128)
    counts = np.bincount(labels[visible], minlength=len(palette))
    for main, *similar in group_colors(counts, lambda a, b: color_difference(
            palette_lab[a], palette_lab[b]) < 12):
        labels[np.isin(labels, similar)] = main
    labels[~visible] = -1
    trusted = np.zeros(visible.shape, dtype=bool)
    for color in np.unique(labels[visible]):
        component_count, components, stats, _ = cv2.connectedComponentsWithStats(
            (labels == color).astype(np.uint8))
        support = np.bincount(components[core], minlength=component_count)
        keep = (support >= 3) & (stats[:, cv2.CC_STAT_AREA] >= 4)
        keep[0] = False
        trusted |= keep[components]
    if trusted.any():
        _, closest = cv2.distanceTransformWithLabels(
            (~trusted).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
        lookup = np.zeros(closest.max() + 1, dtype=labels.dtype)
        lookup[closest[trusted]] = labels[trusted]
        labels[visible & ~trusted] = lookup[closest[visible & ~trusted]]
    labels[~visible] = -1
    _reduce_palette(labels, image, max_colors)
    _preserve_thin_dark_strokes(labels, image, visible, background_color=background_color)
    _preserve_enclosed_highlights(labels, image, visible, max_colors)
    return labels


def _preserve_thin_dark_strokes(labels, image, visible, background_color=None):
    """Restore connected 1.5-2 px high-contrast dark strokes eroded by compact core filtering."""
    active = [int(color) for color in np.unique(labels[visible])]
    if len(active) < 2:
        return
    raw_lab = cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2LAB).astype(np.float32)
    tones = {color: np.median(raw_lab[labels == color], axis=0) for color in active}
    dark_ids = [color for color, tone in tones.items() if tone[0] < 120.0]
    if not dark_ids:
        return

    assigned_lab = np.zeros_like(raw_lab)
    for color, tone in tones.items():
        assigned_lab[labels == color] = tone
    dist_assigned = np.linalg.norm(raw_lab - assigned_lab, axis=2)

    best_dark_dist = np.full(visible.shape, np.inf, dtype=np.float32)
    best_dark_id = np.full(visible.shape, -1, dtype=labels.dtype)
    for color in dark_ids:
        dist = np.linalg.norm(raw_lab - tones[color], axis=2)
        better = dist < best_dark_dist
        best_dark_dist[better] = dist[better]
        best_dark_id[better] = color

    is_dark = np.isin(labels, dark_ids)
    luminance = raw_lab[:, :, 0]
    kernel5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    local_contrast = cv2.morphologyEx(luminance, cv2.MORPH_BLACKHAT, kernel5)
    # Thin ink in a lossy raster can have no pixels close to the solid ink color.
    # Use the local luminance valley to recover the stroke's center despite the blur.
    thin_ink = ((local_contrast >= 60) & (luminance < 150)
                & (best_dark_dist < dist_assigned + 10.0)
                & (cv2.erode(visible.astype(np.uint8), kernel5) != 0))
    matching_ink = (best_dark_dist < 85.0) & (best_dark_dist < dist_assigned - 20.0)
    candidates = (visible & ~is_dark & (matching_ink | thin_ink)
                  & (luminance < assigned_lab[:, :, 0] - 40.0))
    if not candidates.any():
        return

    raw_bgr = image[:, :, :3].astype(np.float32)
    bgr_tones = {color: np.median(raw_bgr[labels == color], axis=0) for color in active}
    dark_set = set(dark_ids)
    kernel7 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))

    if background_color is not None:
        bg_bgr = np.asarray(background_color, dtype=np.float32)
        near_bg = cv2.dilate((~visible).astype(np.uint8), kernel7,
                             borderType=cv2.BORDER_CONSTANT, borderValue=1) > 0
        exterior = candidates & near_bg
        if exterior.any():
            for color in active:
                if color in dark_set:
                    continue
                selected = exterior & (labels == color)
                if not selected.any():
                    continue
                coords = np.nonzero(selected)
                blended = _segment_distance_srgb(raw_bgr[coords], bgr_tones[color], bg_bgr) <= 20.0
                if blended.any():
                    candidates[coords[0][blended], coords[1][blended]] = False
        if not candidates.any():
            return

    # Reject interior antialiased blends between two foreground colors when they match an
    # unrelated dark palette label (`best_dark_id != other`), avoiding spurious dark halos.
    if len(active) >= 3:
        near_other = {
            other: cv2.dilate(
                (labels == other).astype(np.uint8), kernel7,
                borderType=cv2.BORDER_CONSTANT, borderValue=0) > 0
            for other in active
        }
        for color in active:
            if color in dark_set:
                continue
            cand_color = candidates & (labels == color)
            if not cand_color.any():
                continue
            assigned_bgr = bgr_tones[color]
            for other, near_mask in near_other.items():
                if other == color:
                    continue
                selected = cand_color & near_mask & (best_dark_id != other)
                if not selected.any():
                    continue
                coords = np.nonzero(selected)
                blended = _segment_distance_srgb(raw_bgr[coords], assigned_bgr, bgr_tones[other]) <= 20.0
                if blended.any():
                    candidates[coords[0][blended], coords[1][blended]] = False
                    cand_color[coords[0][blended], coords[1][blended]] = False
                    if not cand_color.any():
                        break
        if not candidates.any():
            return

    count, components, stats, _ = cv2.connectedComponentsWithStats(candidates.astype(np.uint8), connectivity=8)
    for index in range(1, count):
        area = int(stats[index, cv2.CC_STAT_AREA])
        span = max(int(stats[index, cv2.CC_STAT_WIDTH]), int(stats[index, cv2.CC_STAT_HEIGHT]))
        if area < 10 or span < 6:
            continue
        x, y, width, height, _ = stats[index]
        rows = slice(y, y + height)
        cols = slice(x, x + width)
        mask = components[rows, cols] == index
        if (float(np.median(best_dark_dist[rows, cols][mask])) <= 45.0
                or np.count_nonzero(thin_ink[rows, cols] & mask) >= area * 0.6):
            labels[rows, cols][mask] = best_dark_id[rows, cols][mask]


def _preserve_enclosed_highlights(labels, image, visible, max_colors):
    """Restore neutral highlights supported by a dark ring in the original raster."""
    lab = cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2LAB)
    chroma = np.linalg.norm(lab[:, :, 1:].astype(np.float32) - 128, axis=2)
    dark = visible & (lab[:, :, 0] <= 95)
    if not dark.any():
        return
    kernel3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    kernel7 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    bright = visible & (lab[:, :, 0] >= 215) & (chroma <= 12)
    _, components, stats, _ = cv2.connectedComponentsWithStats(bright.astype(np.uint8), connectivity=8)
    active = np.unique(labels[visible])
    existing = next((int(color) for color in active
                     if np.mean(bright[labels == color]) >= 0.75), None)
    if existing is None and len(active) >= max_colors:
        return
    highlight = int(labels.max()) + 1 if existing is None else existing
    maximum_area = 0.01 * np.count_nonzero(visible)
    for index, (x, y, width, height, area) in enumerate(stats[1:], 1):
        if not 5 <= area <= maximum_area or min(width, height) < 2 or area < 0.4 * width * height:
            continue
        rows = slice(max(y - 3, 0), y + height + 3)
        cols = slice(max(x - 3, 0), x + width + 3)
        detail = (components[rows, cols] == index).astype(np.uint8)
        ring = (cv2.dilate(detail, kernel7) != 0) & (cv2.dilate(detail, kernel3) == 0)
        if ring.any() and np.mean(dark[rows, cols][ring]) >= 0.75:
            labels[rows, cols][detail != 0] = highlight


def _merge_lossy_fringes(image, labels):
    """Fold narrow chroma fringes into matching nearby cores, keeping separate strokes."""
    core_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    near_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    cores, fringes = [], []
    gray = cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2GRAY)
    for label in np.unique(labels[labels >= 0]):
        mask = (labels == label).astype(np.uint8)
        core = cv2.erode(mask, core_kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0) != 0
        if np.count_nonzero(core) >= 9:
            zone = cv2.dilate(mask, near_kernel) != 0
            cores.append((label, np.median(gray[core]), np.median(image[core, :3], axis=0), zone))
        else:
            fringes.append((label, np.nonzero(mask)))

    changed = False
    for original, coords in fringes:
        luminance = np.median(gray[coords])
        color = np.median(image[coords][:, :3], axis=0)
        nearest = np.full(len(coords[0]), original, dtype=labels.dtype)
        best = np.full(len(nearest), np.inf)
        for label, ref_luminance, reference, zone in cores:
            distance = np.linalg.norm(color - reference)
            if abs(luminance - ref_luminance) <= 9 and distance <= 64:
                closer = zone[coords] & (distance < best)
                nearest[closer], best[closer] = label, distance
        if np.mean(nearest != original) >= 0.90:
            labels[coords] = nearest
            changed = True
    return changed


def _recover_compact_details(image, color_map, regions, width_mm, min_area_mm2):
    """Protect enclosed high-contrast compact details (e.g. eyes/dots) just below 0.24 mm^2 at small widths.

    Does not globally lower min_area_mm2 and skips isolated exterior specks or low-contrast speckles.
    """
    if len(regions) >= MAX_REGIONS or min_area_mm2 <= 0.12:
        return
    fg = (color_map >= 0).astype(np.uint8)
    _, _, artwork_width, _ = cv2.boundingRect(fg)
    if artwork_width <= 0:
        return
    scale = width_mm / artwork_width
    min_area_px = max(3, math.ceil(min_area_mm2 / scale ** 2))
    existing = {(r["color_index"], r["box"]) for r in regions}
    added = []
    image_lab = None
    kernel3 = np.ones((3, 3), np.uint8)

    for color_index in range(int(color_map.max()) + 1):
        color_mask = (color_map == color_index).astype(np.uint8)
        if not color_mask.any():
            continue
        bgr = tuple(int(channel) for channel in np.median(image[color_mask > 0, :3], axis=0))
        _, components, stats, centroids = cv2.connectedComponentsWithStats(color_mask, connectivity=8)
        areas_px = stats[:, cv2.CC_STAT_AREA]
        areas_mm = areas_px * scale ** 2
        widths_mm = stats[:, cv2.CC_STAT_WIDTH] * scale
        heights_mm = stats[:, cv2.CC_STAT_HEIGHT] * scale
        densities = areas_px / np.maximum(stats[:, cv2.CC_STAT_WIDTH] * stats[:, cv2.CC_STAT_HEIGHT], 1)
        candidates = np.flatnonzero(
            (areas_px >= 4) & (areas_px < min_area_px)
            & (areas_mm >= 0.12) & (areas_mm < min_area_mm2)
            & (np.minimum(widths_mm, heights_mm) >= 0.35)
            & (np.maximum(widths_mm, heights_mm) >= 0.40)
            & (densities >= 0.45)
        )
        for index in candidates:
            if index == 0:
                continue
            x, y, w, h, _ = stats[index]
            box = (int(x), int(y), int(w), int(h))
            if (color_index, box) in existing:
                continue
            rows = slice(max(y - 1, 0), y + h + 1)
            cols = slice(max(x - 1, 0), x + w + 1)
            local = (components[rows, cols] == index).astype(np.uint8)
            ring = (cv2.dilate(local, kernel3) != 0) & (local == 0)
            ring_total = int(np.count_nonzero(ring))
            if ring_total == 0:
                continue
            adjacent_fg = ring & (color_map[rows, cols] >= 0)
            fg_count = int(np.count_nonzero(adjacent_fg))
            # Require majority contact with surrounding foreground so isolated background specks stay filtered.
            if fg_count < 0.60 * ring_total:
                continue
            neighbor_bgr = np.median(image[rows, cols, :3][adjacent_fg], axis=0)
            if float(np.linalg.norm(neighbor_bgr - np.asarray(bgr, dtype=np.float32))) < 75.0:
                continue
            mask = (components[y:y + h, x:x + w] == index).astype(np.uint8)
            if image_lab is None:
                image_lab = cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2LAB)
            features_v2, distance = measure_region_v2(
                mask, scale, color_map=color_map, image_lab=image_lab, box=box,
                color_index=color_index,
            )
            candidates_y, candidates_x = np.where(distance >= 0.8 * distance.max())
            center_x, center_y = centroids[index]
            closest = int(np.argmin((candidates_x + x - center_x) ** 2 + (candidates_y + y - center_y) ** 2))
            added.append({
                "box": box,
                "anchor": (int(x + candidates_x[closest]), int(y + candidates_y[closest])),
                "features": features_v2[:6],
                "features_v2": features_v2,
                "mask": mask,
                "color_index": color_index,
                "bgr": bgr,
            })
            existing.add((color_index, box))
            if len(regions) + len(added) >= MAX_REGIONS:
                break
        if len(regions) + len(added) >= MAX_REGIONS:
            break

    if added:
        regions.extend(added)
        regions.sort(key=lambda region: (region["box"][1], region["box"][0]))


def _attach_region_features(regions):
    # PES planning and its geometric rules still unpack the six legacy values.
    for region in regions:
        region["features"] = _RegionFeatures(region["features"], region["features_v2"])
    return regions


def artwork_regions(args):
    suffix = args.image.suffix.lower()
    document = _svg_document(args.image) if suffix == ".svg" else None
    if document is not None:
        if not document[2]:
            if not _vector_svg_enabled():
                raise ArtworkError("image_unreadable", "Bộ đọc vector SVG chưa được bật trong bản này.",
                                   file=args.image.name)
            raise ArtworkError("image_unreadable", "SVG vector cần luồng lập kế hoạch vector.",
                               file=args.image.name)
        logging.getLogger(__name__).info("SVG raster fallback: %s", ", ".join(document[2]))
    image, background_color, lossy = _read_artwork(args.image, args.background, width_mm=args.width_mm,
                                                   svg_document=document)
    options = SimpleNamespace(width_mm=args.width_mm, min_area_mm2=args.min_area_mm2)
    raster = suffix not in {".svg", ".pdf", ".ai", ".dxf"}
    recover_thin = (args.width_mm < NORMAL_DESIGN_WIDTH_MM and args.min_area_mm2 <= 0.24
                    and getattr(args, "stitch", "auto") == "auto" and getattr(args, "fill_angle", None) is None)
    color_count = args.colors or MAX_COLOR_CLUSTERS
    color_map, flattened = preview_color_map(
        image, args.width_mm, color_count, raster=raster, background_color=background_color)
    if lossy:
        flattened = _merge_lossy_fringes(image, color_map) or flattened
    try:
        _, regions = extract_regions(options, image, color_map=color_map, recover_thin=recover_thin,
                                     complexity_area_px=3 if raster else None)
        if recover_thin:
            _recover_compact_details(image, color_map, regions, args.width_mm, args.min_area_mm2)
    except TooManyRegionsError:
        if raster:
            compact = compact_color_map(image, color_count, background_color=background_color)
            if compact is not None:
                try:
                    _, regions = extract_regions(options, image, color_map=compact, recover_thin=recover_thin)
                    if recover_thin:
                        _recover_compact_details(image, compact, regions, args.width_mm, args.min_area_mm2)
                    for region in regions:
                        region["compact"] = True
                    return image, _attach_region_features(regions), len({r["color_index"] for r in regions}), True
                except TooManyRegionsError:
                    pass
        # Keep the established preview fallback for artwork beyond the region limit.
        if raster:
            image = smooth_visible_colors(image, args.width_mm)
        options.colors = args.colors or estimate_colors(image)
        _, regions = extract_regions(options, image, recover_thin=recover_thin,
                                     trim_excess=bool(args.plan or getattr(args, "export_pes", None)))
        return image, _attach_region_features(regions), options.colors, True
    colors = len({region["color_index"] for region in regions})
    return image, _attach_region_features(regions), colors, flattened


def _vector_background(svg, layers, background):
    from svg_geometry import viewport_boundary_coverage

    if background == "keep":
        return None
    width, height = svg.viewport_mm
    viewport_area = width * height
    viewport_perimeter = 2.0 * (width + height)
    if background != "auto":
        if re.fullmatch(r"#[\da-fA-F]{6}", background) is None:
            raise ValueError("--background nhận auto, keep hoặc màu #RRGGBB.")
        return tuple(int(background[i:i + 2], 16) for i in (5, 3, 1))
    if sum(layer.geometry.area for layer in layers) < viewport_area * (1 - 1e-9):
        return None
    coverage = {}
    for layer in layers:
        coverage[layer.bgr] = coverage.get(layer.bgr, 0.0) + viewport_boundary_coverage(layer.geometry, width, height)
    color = max(coverage, key=coverage.get)
    return color if coverage[color] >= 0.75 * viewport_perimeter else None


def _vector_color_map(candidates, limit):
    areas = {}
    for layer, polygon in candidates:
        areas[layer.bgr] = areas.get(layer.bgr, 0) + polygon.area
    if not limit or len(areas) <= limit:
        return {color: color for color in areas}
    first = sorted(areas, key=lambda color: (-areas[color], color))
    lab = cv2.cvtColor(np.asarray([first], np.float32) / 255, cv2.COLOR_BGR2LAB)[0]
    return {color: first[min(range(limit), key=lambda i: color_difference(lab[index], lab[i]))]
            for index, color in enumerate(first)}


def _vector_features(polygon):
    from svg_geometry import minimum_rotated_rectangle

    major, minor, axis, rect_area = minimum_rotated_rectangle(polygon.exterior.coords[:-1])
    angle = math.degrees(math.atan2(axis[1], axis[0])) % 180
    typical = min(minor, 2 * polygon.area / polygon.length) if polygon.length else minor
    ratio = minor / major if major else 1.0
    solidity = polygon.area / rect_area if rect_area else 1.0
    return [polygon.area, typical, minor, major, ratio, solidity], axis, angle


def _vector_classifier_features(candidates, bounds, scale, palette):
    """Measure visible SVG polygons on a shared grid used only for classification."""
    left, top, right, bottom = bounds
    origin = np.array([left, top])
    span = np.array([right - left, bottom - top])
    mm_per_pixel = max(0.08, span.max() * scale / 1200)
    px_per_unit = scale / mm_per_pixel
    width, height = (np.ceil(span * px_per_unit).astype(int) + 1).tolist()
    paint = list(dict.fromkeys(palette[layer.bgr] for layer, _ in candidates))
    color_indexes = {color: index for index, color in enumerate(paint)}
    colors = np.full((height, width), -1, dtype=np.int16)

    def rasterize(polygon):
        def grid(points):
            return np.rint((np.asarray(points) - origin) * px_per_unit).astype(np.int32)

        exterior = grid(polygon.exterior.coords)
        x, y, w, h = cv2.boundingRect(exterior)
        offset = np.array([x, y], dtype=np.int32)
        mask = np.zeros((h, w), dtype=np.uint8)
        cv2.fillPoly(mask, [exterior - offset], 1)
        for hole in polygon.interiors:
            cv2.fillPoly(mask, [grid(hole.coords) - offset], 0)
        if not mask.any():
            px, py = grid(polygon.representative_point()) - offset
            mask[py, px] = 1
        return mask, (x, y, w, h)

    for layer, polygon in candidates:
        mask, (x, y, w, h) = rasterize(polygon)
        colors[y:y + h, x:x + w][mask != 0] = color_indexes[palette[layer.bgr]]

    # The final palette entry supplies an arbitrary luminance to unpainted cells.
    bgr = np.asarray([[*paint, (0, 0, 0)]], dtype=np.uint8)
    lightness = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)[0, :, 0][colors]
    result = []
    for layer, polygon in candidates:
        mask, box = rasterize(polygon)
        features, _ = measure_region_v2(
            mask, mm_per_pixel, color_map=colors, image_lab=lightness, box=box,
            color_index=color_indexes[palette[layer.bgr]],
        )
        result.append(features)
    return result


def _vector_run_paths(layer, polygon, axis):
    from svg_geometry import PolylineSet, clip_polylines_to_region

    if layer.centerline is not None:
        track = clip_polylines_to_region(layer.centerline, polygon)
    else:
        point = np.asarray(polygon.representative_point(), dtype=np.float64)
        span = polygon.length * axis
        line = PolylineSet((((float(point[0] - span[0]), float(point[1] - span[1])),
                             (float(point[0] + span[0]), float(point[1] + span[1]))),))
        track = clip_polylines_to_region(line, polygon)
    result = []
    for coords in track.lines:
        arr = np.asarray(coords, dtype=np.float64)
        if len(arr) >= 2 and float(np.hypot(np.diff(arr[:, 0]), np.diff(arr[:, 1])).sum()) >= 0.5:
            result.append(tuple(coords))
    return result


def _vector_pe_pieces(polygon, error_mm):
    from svg_geometry import ring_interior_point, split_polygon_horizontal

    pending = [polygon]
    pieces = []
    while pending:
        part = pending.pop()
        if not part.interiors:
            pieces.append(part)
            continue
        if len(pieces) + len(pending) >= 350:
            raise ValueError("SVG có quá nhiều lỗ để vẽ trong PE-DESIGN.")
        _, hole_y = ring_interior_point(part.interiors[0].coords)
        cut = split_polygon_horizontal(part, hole_y, error_mm=error_mm)
        if len(cut) < 2:
            raise ValueError("Không thể chia biên dạng SVG có lỗ cho PE-DESIGN.")
        pending.extend(cut)
    return pieces


def _vector_hole_rings(polygon, clearance, error_mm):
    if not clearance or not polygon.interiors:
        return polygon.interiors
    from svg_geometry import buffer_ring, ring_to_ring_distance

    holes = polygon.interiors
    rings = []
    for index, hole in enumerate(holes):
        # Leave a stitched strip between each pair of holes and between a hole
        # and the outside, including for a very thin ring in the source artwork.
        room = min(ring_to_ring_distance(hole, polygon.exterior) / 2,
                   min((ring_to_ring_distance(hole, other) / 3 for i, other in enumerate(holes) if i != index),
                       default=math.inf))
        guarded = buffer_ring(hole, min(clearance, room), error_mm=error_mm)
        rings.append(guarded)
    return rings


def vector_artwork_plan(args, model):
    """Return (Shape keyword dictionaries, schema-v1 plan fields) for a clean SVG."""
    path = Path(args.image)
    if path.suffix.lower() != ".svg":
        return None
    document = _svg_document(path)
    if document[2]:
        return None

    pes = bool(getattr(args, "plan_for_pes", False) or getattr(args, "export_pes", None))
    try:
        precision = {"error_mm": PES_SVG_CURVE_ERROR_MM} if pes else {}
        svg = _load_svg_layers(path, document, args.width_mm, **precision)
        candidates, bounds = _vector_candidates(svg, args.background)
        scale = args.width_mm / (bounds[2] - bounds[0])
        if scale > 1.25:
            from artwork_svg import CURVE_ERROR_MM

            # Removing a solid backdrop may enlarge a small logo in the final
            # plan. Subdivide using the resulting, tighter error budget.
            error_mm = precision.get("error_mm", CURVE_ERROR_MM)
            svg = _load_svg_layers(path, document, args.width_mm, error_mm=error_mm / scale)
            candidates, bounds = _vector_candidates(svg, args.background)
        return _vector_artwork_plan(args, model, candidates, bounds, pes)
    except ArtworkError:
        raise
    except Exception as error:
        raise ArtworkError("image_unreadable", str(error), file=path.name) from error


def _vector_candidates(svg, background):
    from dataclasses import replace
    from artwork_svg import polygons, visible_svg_layers
    from svg_geometry import polygon_intersects_box_boundary

    layers = visible_svg_layers(svg)
    removed = _vector_background(svg, layers, background) if layers else None
    if removed is not None:
        bottom = svg.layers[0]
        viewport_area = math.prod(svg.viewport_mm)
        if bottom.bgr == removed and bottom.geometry.area >= viewport_area * (1 - 1e-9):
            # A single bottom paint covering the viewport is a backdrop, even
            # where later objects have enclosed a piece of it inside a hole.
            layers = visible_svg_layers(replace(svg, layers=svg.layers[1:]))
    width, height = svg.viewport_mm
    candidates = [(layer, polygon) for layer in layers for polygon in polygons(layer.geometry)
                  if removed != layer.bgr or not polygon_intersects_box_boundary(polygon, width, height)]
    if not candidates:
        raise ArtworkError("image_empty", "SVG không có artwork sau khi bỏ nền.")
    bounds = np.asarray([polygon.bounds for _, polygon in candidates])
    left, top = bounds[:, :2].min(axis=0)
    right, bottom = bounds[:, 2:].max(axis=0)
    return candidates, (left, top, right, bottom)


def _vector_artwork_plan(args, model, candidates, bounds, pes):
    import pathops
    from artwork_svg import CURVE_ERROR_MM, polygons
    from svg_geometry import VectorRegion, buffer_path, path_op, shared_boundary_length, union_paths

    left, top, right, bottom = bounds
    scale = args.width_mm / (right - left)
    height_mm = (bottom - top) * scale
    if height_mm > 400:
        raise ArtworkError("height_limit", "Chiều cao vượt 400 mm. Giảm --width-mm.", limit=400)
    center = np.array([(left + right) / 2, (top + bottom) / 2])
    override = getattr(args, "stitch", "auto")
    fill_angle = getattr(args, "fill_angle", None)
    hole_clearance = PES_SVG_HOLE_CLEARANCE_MM / scale if pes else 0
    curve_error = (PES_SVG_CURVE_ERROR_MM if pes else CURVE_ERROR_MM) / scale
    conic_tol = max(curve_error / 4.0, 1e-4)
    overlap = getattr(args, "seam_overlap_mm", None)
    overlap = (0.45 if overlap is None else overlap) / scale if pes else 0
    palette = _vector_color_map(candidates, args.colors)

    def coordinates(points):
        return tuple(tuple(map(float, row)) for row in np.round((np.asarray(points) - center) * scale, 3))

    def outline(part):
        return {"outline": coordinates(part.exterior.coords[:-1]),
                "holes": tuple(coordinates(ring.coords[:-1])
                               for ring in _vector_hole_rings(part, hole_clearance, curve_error))}

    eligible = []
    for layer, polygon in candidates:
        if polygon.area * scale ** 2 < min(args.min_area_mm2, 0.04):
            continue
        features, axis, angle = _vector_features(polygon)
        features[0] *= scale ** 2
        features[1:4] = [value * scale for value in features[1:4]]
        area, typical, width, length = features[:4]
        thin = width <= 0.8 and length >= 1
        stroke = layer.centerline is not None and typical <= 0.55
        if area < args.min_area_mm2 and not ((thin or stroke) and area >= 0.04):
            continue
        eligible.append((layer, polygon, features, axis, angle, thin, stroke))
    if len(eligible) > MAX_REGIONS:
        raise TooManyRegionsError("SVG tạo hơn 150 vùng. Hãy bớt đối tượng hoặc tăng --min-area-mm2.")
    if model.get("version") == 2 and eligible:
        selection_candidates = [(layer, polygon) for layer, polygon, *_ in eligible]
        vectors = _vector_classifier_features(selection_candidates, bounds, scale, palette)
        predictions = classify_batch(model, vectors)
    else:
        predictions = [classify(model, features) for _, _, features, *_ in eligible]

    selections = []
    for (layer, polygon, features, axis, angle, thin, stroke), (predicted, confidence) in zip(
        eligible, predictions,
    ):
        typical, width = features[1:3]
        stitch = predicted if override == "auto" else override
        if override == "auto":
            if thin or stroke:
                stitch = "RUN"
            elif polygon.interiors or (typical >= 3 and width >= 6.5):
                stitch = "TATAMI"
            elif stitch == "RUN" and width >= 1.15:
                stitch = "SATIN"
        if stitch == "SATIN" and (polygon.interiors or width > (10 if override == "SATIN" else 6.5)):
            stitch = "TATAMI"
        if stitch == "SATIN":
            angle = (angle + 90) % 180
        if fill_angle is not None:
            angle = fill_angle
        selections.append((layer, polygon, axis, angle, predicted, confidence, stitch))

    summary, shapes = [], []
    for index, (layer, polygon, axis, angle, predicted, confidence, stitch) in enumerate(selections):
        region_id = index + 1
        color_bgr = palette[layer.bgr]
        color = "#{:02X}{:02X}{:02X}".format(*reversed(color_bgr))
        angle = round(angle, 3) % 180
        pieces = []
        if stitch == "RUN":
            pieces = [{"outline": coordinates(path), "holes": ()}
                      for path in _vector_run_paths(layer, polygon, axis)]
            if not pieces:
                stitch = "TATAMI" if polygon.interiors else "SATIN"
        if stitch != "RUN":
            if overlap > 0:
                # Extend under only touching later fills. The intersection confines
                # the extension to existing visible paint, including at true holes.
                seam_eps = max(1e-3 / scale, 1e-4)
                seams = [later for other, later, *_, kind in selections[index + 1:]
                         if kind != "RUN" and palette[other.bgr] != color_bgr
                         and shared_boundary_length(polygon, later, eps=seam_eps) > 0.1 / scale]
                if seams:
                    poly_path = polygon.to_path()
                    seams_path = union_paths([later.to_path() for later in seams], conic_tol=conic_tol)
                    extended = path_op(
                        poly_path,
                        path_op(buffer_path(poly_path, overlap, conic_tol=conic_tol),
                                seams_path, pathops.PathOp.INTERSECTION, conic_tol=conic_tol),
                        pathops.PathOp.UNION,
                        conic_tol=conic_tol,
                    )
                    polygon = VectorRegion(extended, error_mm=curve_error)
            split_for_pe = getattr(args, "app", None) == "pe-design" and not pes
            parts = (piece for part in polygons(polygon)
                     for piece in (_vector_pe_pieces(part, curve_error) if split_for_pe else (part,)))
            pieces = [outline(part) for part in parts]
        for piece in pieces:
            shapes.append({"region": region_id, "stitch": stitch, "color": color, **piece, "angle": angle})
        row = {"region": region_id, "prediction": predicted, "score": round(confidence, 3),
               "applied": stitch, "color": color, "shapes": len(pieces)}
        if stitch == "RUN" and pes:
            row["fill_geometry"] = [{**outline(polygon), "angle": angle}]
        summary.append(row)
    if not shapes:
        raise ArtworkError("no_regions", "Không tìm thấy vùng SVG đủ lớn.")
    if not (getattr(args, "plan", False) or getattr(args, "export_pes", None)):
        points = sum(len(shape["outline"]) + sum(map(len, shape["holes"])) for shape in shapes)
        if len(shapes) > 350 or points > 10000:
            raise ValueError("Artwork có quá nhiều điểm để vẽ. Hãy bớt màu hoặc tăng --min-area-mm2.")
    return shapes, {"image": args.image.name, "width_mm": args.width_mm, "height_mm": round(height_mm, 2),
                    "colors": len({shape["color"] for shape in shapes}), "regions": summary,
                    "simplified": len(set(palette.values())) < len(palette)}
