"""Prepare artwork and classify regions for native digitizing."""

import gzip
import json
import re
from types import SimpleNamespace
from xml.etree import ElementTree

import cv2
import numpy as np


from mau_theu import OPAQUE_ALPHA, STITCH_TYPES, TooManyRegionsError, extract_regions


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


def read_image(path, background):
    suffix = path.suffix.lower()
    if suffix not in (".png", ".svg"):
        raise ValueError("Chỉ nhận ảnh PNG hoặc SVG.")
    data = rasterize_svg(path) if suffix == ".svg" else path.read_bytes()
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    if image is None:
        raise ValueError(f"Không mở được {path}.")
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

    if not visible.any():
        raise ValueError("Ảnh rỗng sau khi bỏ nền. Nếu cả ảnh là vùng cần thêu, dùng --background keep.")
    image[:, :, 3] = np.where(visible, 255, 0)
    x, y, width, height = cv2.boundingRect(visible.astype(np.uint8))
    if min(width, height) < 4:
        raise ValueError("Hình quá mảnh hoặc quá nhỏ để chia vùng.")
    return image[y:y + height, x:x + width].copy()


def estimate_colors(image):
    lab = cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2LAB)
    points = lab[image[:, :, 3] >= OPAQUE_ALPHA]
    rng = np.random.default_rng(42)
    points = points[rng.choice(len(points), min(len(points), 4000), replace=False)].astype(np.float32)
    maximum = min(len(np.unique(points, axis=0)), 12)
    cv2.setRNGSeed(42)
    for count in range(1, maximum):
        _, labels, centers = cv2.kmeans(points, count, None,
                                       (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_MAX_ITER, 26, 0.3),
                                       2, cv2.KMEANS_PP_CENTERS)
        errors = np.linalg.norm(points - centers[labels.ravel()], axis=1)
        if np.percentile(errors, 99) <= 15:
            return count
    return maximum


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
    options = SimpleNamespace(width_mm=args.width_mm, min_area_mm2=args.min_area_mm2,
                              colors=args.colors or estimate_colors(image))
    try:
        _, regions = extract_regions(options, image)
    except TooManyRegionsError:
        if not args.plan:
            raise
        if args.image.suffix.lower() == ".png":
            image = smooth_visible_colors(image, args.width_mm)
            options.colors = args.colors or estimate_colors(image)
        _, regions = extract_regions(options, image, trim_excess=True)
        return image, regions, options.colors, True
    return image, regions, options.colors, False
