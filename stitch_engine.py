"""Prepare artwork and classify regions for native digitizing."""

import base64
import gzip
import hashlib
import json
import math
import re
from types import SimpleNamespace
from xml.etree import ElementTree

import cv2
import numpy as np


from mau_theu import ArtworkError, OPAQUE_ALPHA, STITCH_TYPES, TooManyRegionsError, extract_regions, segment_colors


MAX_COLOR_CLUSTERS = 12
NORMAL_DESIGN_WIDTH_MM = 80.0


def rasterize_svg(path):
    from resvg_py import svg_to_bytes

    markup = path.read_text(encoding="utf-8-sig")
    root = ElementTree.fromstring(markup)
    unit_to_px = {"mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96, "pt": 96 / 72, "pc": 16}
    physical_size = False
    for name in ("width", "height"):
        length = re.fullmatch(r"\s*(\+?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(mm|cm|in|pt|pc)\s*",
                              root.get(name, ""))
        if length:
            root.set(name, str(float(length[1]) * unit_to_px[length[2]]))
            physical_size = True
    if physical_size:
        markup = ElementTree.tostring(root, encoding="unicode")
    dimensions = root.get("viewBox", "").replace(",", " ").split()
    if len(dimensions) == 4:
        portrait = float(dimensions[3]) > float(dimensions[2])
    else:
        width = re.match(r"\d+(?:\.\d+)?", root.get("width", "1"))
        height = re.match(r"\d+(?:\.\d+)?", root.get("height", "1"))
        portrait = bool(width and height and float(height[0]) > float(width[0]))
    size = {"height": 1100} if portrait else {"width": 1100}
    return svg_to_bytes(svg_string=markup, **size)


def decode_artwork(path):
    suffix = path.suffix.lower()
    if suffix not in (".png", ".svg"):
        raise ArtworkError("image_format", "Chỉ nhận ảnh PNG hoặc SVG.")
    try:
        data = rasterize_svg(path) if suffix == ".svg" else path.read_bytes()
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED) if data else None
    except FileNotFoundError as error:
        raise ArtworkError("image_missing", str(error), file=path.name) from error
    except (OSError, ValueError, RuntimeError, ElementTree.ParseError, cv2.error) as error:
        raise ArtworkError("image_unreadable", str(error), file=path.name) from error
    if image is None:
        raise ArtworkError("image_unreadable", f"Không mở được {path}.", file=path.name)
    if image.dtype == np.uint16:
        image = (image >> 8).astype(np.uint8)
    if image.ndim == 2:
        image = cv2.cvtColor(image, cv2.COLOR_GRAY2BGRA)
    elif image.shape[2] == 3:
        image = cv2.cvtColor(image, cv2.COLOR_BGR2BGRA)
    if max(image.shape[:2]) > 1200:
        scale = 1200 / max(image.shape[:2])
        height, width = image.shape[:2]
        image = cv2.resize(image, (max(1, round(width * scale)), max(1, round(height * scale))),
                           interpolation=cv2.INTER_AREA)

    return image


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
    image = decode_artwork(path)
    height, width = image.shape[:2]
    visible = visible_pixels(image, "auto")
    x, y, artwork_width, artwork_height = cv2.boundingRect(visible.astype(np.uint8)) if visible.any() else (0, 0, width, height)
    _, png = cv2.imencode(".png", image)
    return {"png": base64.b64encode(png).decode("ascii"),
            "frame": [x / width, y / height, artwork_width / width, artwork_height / height]}


def _read_artwork(path, background):
    image = decode_artwork(path)
    visible, removed_background = _detect_visible(image, background)
    if not visible.any():
        raise ArtworkError("image_empty", "Ảnh rỗng sau khi bỏ nền. Nếu cả ảnh là vùng cần thêu, dùng --background keep.")
    image[:, :, 3] = np.where(visible, 255, 0)
    x, y, width, height = cv2.boundingRect(visible.astype(np.uint8))
    if min(width, height) < 4:
        raise ArtworkError("image_too_small", "Hình quá mảnh hoặc quá nhỏ để chia vùng.")
    return image[y:y + height, x:x + width].copy(), removed_background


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


def load_model(path):
    data = json.loads(gzip.decompress(path.read_bytes()))
    if data["version"] != 1 or set(data["classes"]) != set(STITCH_TYPES) or not data["trees"]:
        raise ValueError("Model không tương thích với bộ chạy.")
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
    if hashlib.sha256(args.image.read_bytes()).hexdigest() != adaptation["artwork_sha256"]:
        return model
    return adaptation["classifier"]


def classify(model, features):
    totals = np.zeros(len(model["classes"]))
    features = np.array(features, dtype=np.float32)
    for tree in model["trees"]:
        index = 0
        while len(tree[index]) == 4:
            feature, threshold, left, right = tree[index]
            index = left if float(features[feature]) <= threshold else right
        totals += tree[index]
    best = int(totals.argmax())
    return model["classes"][best], float(totals[best] / len(model["trees"]))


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
    candidates = (visible & ~is_dark & (best_dark_dist < 85.0)
                  & (best_dark_dist < dist_assigned - 20.0)
                  & (raw_lab[:, :, 0] < assigned_lab[:, :, 0] - 40.0))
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
        if float(np.median(best_dark_dist[rows, cols][mask])) <= 45.0:
            labels[rows, cols][mask] = best_dark_id[rows, cols][mask]


def artwork_regions(args):
    image, background_color = _read_artwork(args.image, args.background)
    options = SimpleNamespace(width_mm=args.width_mm, min_area_mm2=args.min_area_mm2)
    raster = args.image.suffix.lower() == ".png"
    recover_thin = (args.width_mm < NORMAL_DESIGN_WIDTH_MM and args.min_area_mm2 <= 0.24
                    and getattr(args, "stitch", "auto") == "auto" and getattr(args, "fill_angle", None) is None)
    color_count = args.colors or MAX_COLOR_CLUSTERS
    color_map, flattened = preview_color_map(
        image, args.width_mm, color_count, raster=raster, background_color=background_color)
    try:
        _, regions = extract_regions(options, image, color_map=color_map, recover_thin=recover_thin,
                                     complexity_area_px=3 if raster else None)
    except TooManyRegionsError:
        if raster:
            compact = compact_color_map(image, color_count, background_color=background_color)
            if compact is not None:
                try:
                    _, regions = extract_regions(options, image, color_map=compact, recover_thin=recover_thin)
                    for region in regions:
                        region["compact"] = True
                    return image, regions, len({r["color_index"] for r in regions}), True
                except TooManyRegionsError:
                    pass
        # Keep the established preview fallback for artwork beyond the region limit.
        if raster:
            image = smooth_visible_colors(image, args.width_mm)
        options.colors = args.colors or estimate_colors(image)
        _, regions = extract_regions(options, image, recover_thin=recover_thin,
                                     trim_excess=bool(args.plan or getattr(args, "export_pes", None)))
        return image, regions, options.colors, True
    colors = len({region["color_index"] for region in regions})
    return image, regions, colors, flattened
