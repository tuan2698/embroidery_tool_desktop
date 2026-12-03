"""Prepare artwork and classify regions for native digitizing."""

import base64
import gzip
import json
import math
import re
from types import SimpleNamespace
from xml.etree import ElementTree

import cv2
import numpy as np


from mau_theu import ArtworkError, OPAQUE_ALPHA, STITCH_TYPES, TooManyRegionsError, extract_regions, segment_colors


MAX_COLOR_CLUSTERS = 12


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


def visible_pixels(image, background):
    visible = image[:, :, 3] >= 128
    opaque = image[:, :, 3] >= OPAQUE_ALPHA
    if opaque.sum() >= 0.80 * visible.sum():
        visible = opaque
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
            matching = (np.max(np.abs(rgb.astype(np.int16) - base), axis=2) <= 18).astype(np.uint8)
            _, components = cv2.connectedComponents(matching, connectivity=4)
            edge_ids = np.unique(np.concatenate((components[0], components[-1],
                                                components[:, 0], components[:, -1])))
            visible &= ~np.isin(components, edge_ids[edge_ids != 0])

    return visible


def source_preview(path):
    image = decode_artwork(path)
    height, width = image.shape[:2]
    visible = visible_pixels(image, "auto")
    x, y, artwork_width, artwork_height = cv2.boundingRect(visible.astype(np.uint8)) if visible.any() else (0, 0, width, height)
    _, png = cv2.imencode(".png", image)
    return {"png": base64.b64encode(png).decode("ascii"),
            "frame": [x / width, y / height, artwork_width / width, artwork_height / height]}


def read_image(path, background):
    image = decode_artwork(path)
    visible = visible_pixels(image, background)
    if not visible.any():
        raise ArtworkError("image_empty", "Ảnh rỗng sau khi bỏ nền. Nếu cả ảnh là vùng cần thêu, dùng --background keep.")
    image[:, :, 3] = np.where(visible, 255, 0)
    x, y, width, height = cv2.boundingRect(visible.astype(np.uint8))
    if min(width, height) < 4:
        raise ArtworkError("image_too_small", "Hình quá mảnh hoặc quá nhỏ để chia vùng.")
    return image[y:y + height, x:x + width].copy()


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


def flatten_texture(labels, groups, lab, width_mm):
    """Merge interleaved shades within each connected patch of the motif."""
    color_count = len(lab)
    counts = np.bincount(labels[labels >= 0], minlength=color_count)
    radius = max(1, min(12, round(0.65 * labels.shape[1] / width_mm)))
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


def preview_color_map(image, width_mm, colors, *, raster):
    labels = segment_colors(image, MAX_COLOR_CLUSTERS)
    counts = np.bincount(labels[labels >= 0])
    palette = np.zeros((1, len(counts), 3), dtype=np.float32)
    for color in np.flatnonzero(counts):
        palette[0, color] = np.median(image[labels == color, :3], axis=0) / 255
    lab = cv2.cvtColor(palette, cv2.COLOR_BGR2LAB)[0]
    groups = group_colors(counts, lambda a, b: color_difference(lab[a], lab[b]) <= 5)
    for dominant, *similar in groups:
        if similar:
            labels[np.isin(labels, similar)] = dominant
    # Clear artwork and luma texture have different tolerances. Texture needs local evidence.
    flattened = raster and len(groups) > 1 and flatten_texture(labels, groups, lab, width_mm)
    if colors < len(groups):
        remaining = np.flatnonzero(np.bincount(labels[labels >= 0]))
        if len(remaining) > colors:
            # Apply an explicit budget after cleanup so fine texture uses fewer palette slots.
            recolored = image.copy()
            for color in remaining:
                mask = labels == color
                recolored[mask, :3] = np.median(image[mask, :3], axis=0).astype(np.uint8)
            return segment_colors(recolored, colors), True
    return labels, flattened


def load_model(path):
    data = json.loads(gzip.decompress(path.read_bytes()))
    if data["version"] != 1 or set(data["classes"]) != set(STITCH_TYPES) or not data["trees"]:
        raise ValueError("Model không tương thích với bộ chạy.")
    return data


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


def running_paths(mask, mm_per_pixel):
    skeleton = {(int(x), int(y)) for y, x in zip(*np.nonzero(thin(mask)))}
    if len(skeleton) < 2:
        return []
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
    paths = []
    for start in sorted(graph, key=lambda point: (len(graph[point]) == 2, point)):
        while graph[start]:
            path = [start]
            next_point = start
            while graph[next_point]:
                following = min(graph[next_point])
                graph[next_point].remove(following)
                graph[following].remove(next_point)
                path.append(following)
                next_point = following
                if len(graph[next_point]) != 1:
                    break
            curve = np.asarray(path, dtype=np.float32)
            approximated = cv2.approxPolyDP(curve, max(0.15, 0.13 / mm_per_pixel),
                                            path[0] == path[-1]).reshape(-1, 2)
            if len(approximated) > 1:
                if path[0] == path[-1]:
                    approximated = np.vstack((approximated, approximated[0]))
                paths.append(approximated)
    return paths


def smooth_visible_colors(image, width_mm):
    # Average foreground colors without letting transparent pixels bleed into the artwork.
    sigma = min(6.0, 0.40 * image.shape[1] / width_mm)
    visible = (image[:, :, 3] >= OPAQUE_ALPHA).astype(np.float32)
    weights = cv2.GaussianBlur(visible, (0, 0), sigma)
    colors = cv2.GaussianBlur(image[:, :, :3] * visible[:, :, None], (0, 0), sigma)
    colors /= np.maximum(weights[:, :, None], 1e-6)
    smoothed = image.copy()
    smoothed[:, :, :3] = np.clip(np.rint(colors), 0, 255).astype(np.uint8)
    return smoothed


def artwork_regions(args):
    image = read_image(args.image, args.background)
    options = SimpleNamespace(width_mm=args.width_mm, min_area_mm2=args.min_area_mm2)
    if not args.plan:
        options.colors = args.colors or estimate_colors(image)
        _, regions = extract_regions(options, image)
        return image, regions, options.colors, False

    raster = args.image.suffix.lower() == ".png"
    color_count = args.colors or MAX_COLOR_CLUSTERS
    color_map, flattened = preview_color_map(image, args.width_mm, color_count, raster=raster)
    try:
        _, regions = extract_regions(options, image, color_map=color_map)
    except TooManyRegionsError:
        # Keep the established preview fallback for artwork beyond the region limit.
        if raster:
            image = smooth_visible_colors(image, args.width_mm)
        options.colors = args.colors or estimate_colors(image)
        _, regions = extract_regions(options, image, trim_excess=True)
        return image, regions, options.colors, True
    colors = len({region["color_index"] for region in regions})
    return image, regions, colors, flattened
