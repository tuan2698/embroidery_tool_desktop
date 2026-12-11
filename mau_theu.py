"""Gợi ý loại mũi cho các vùng màu trong artwork raster nền trong suốt."""

import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from artwork_import import RASTER_FORMATS, ArtworkError, decode_pixels


STITCH_TYPES = ("RUN", "SATIN", "TATAMI")
FORMAT_VERSION = 1
FEATURE_NAMES_V1 = (
    "area_mm2", "typical_width_mm", "wide_section_mm", "max_dim_mm",
    "aspect_ratio", "box_density",
)
FEATURE_NAMES_V2 = FEATURE_NAMES_V1 + (
    "hole_count", "hole_area_ratio", "solidity", "compactness",
    "width_p10_mm", "width_p95_mm", "width_cv", "skeleton_to_area",
    "neighbor_color_count", "border_contact_ratio", "enclosed_ratio", "luminance_contrast",
)
REGION_ROLES = ("BASE_FILL", "ACCENT", "BORDER")
OPAQUE_ALPHA = 245
MAX_REGIONS = 150


class TooManyRegionsError(ValueError):
    pass


def read_artwork(path):
    if path.suffix.lower() not in RASTER_FORMATS:
        raise ValueError("Hãy dùng artwork raster có nền trong suốt.")
    image = decode_pixels(path, raster_max_side=None)
    foreground = image[:, :, 3] >= OPAQUE_ALPHA
    if not foreground.any() or foreground.all():
        raise ValueError("Artwork cần có cả các mảng màu tô đặc và nền trong suốt.")
    x, y, width, height = cv2.boundingRect(foreground.astype(np.uint8))
    image = image[y:y + height, x:x + width]
    if max(width, height) > 1200:
        scale = 1200 / max(width, height)
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
    if min(image.shape[:2]) < 8:
        raise ValueError("Ảnh quá nhỏ để đo hình dạng. Hãy xuất artwork ở độ phân giải cao hơn.")
    return image


def segment_colors(image, color_count):
    foreground = image[:, :, 3] >= OPAQUE_ALPHA
    lab = cv2.cvtColor(image[:, :, :3], cv2.COLOR_BGR2LAB)
    pixels = lab[foreground].astype(np.float32)
    if not len(pixels):
        raise ValueError("Không còn vùng nhìn thấy sau khi thu nhỏ ảnh.")

    rng = np.random.default_rng(42)
    sample_indices = rng.choice(len(pixels), min(len(pixels), 30000), replace=False)
    sample = pixels[sample_indices]
    distinct = np.unique(sample, axis=0)
    palette = distinct
    if len(distinct) > color_count:
        cv2.setRNGSeed(42)
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.2)
        _, _, palette = cv2.kmeans(sample, color_count, None, criteria, 3, cv2.KMEANS_PP_CENTERS)

    best_distance = np.full(len(pixels), np.inf, dtype=np.float32)
    assignments = np.zeros(len(pixels), dtype=np.int16)
    for color_index, center in enumerate(palette):
        distance = np.square(pixels - center).sum(axis=1)
        closer = distance < best_distance
        best_distance[closer] = distance[closer]
        assignments[closer] = color_index

    color_map = np.full(foreground.shape, -1, dtype=np.int16)
    color_map[foreground] = assignments
    return color_map


def measure_region(mask, mm_per_pixel):
    height, width = mask.shape
    area = int(np.count_nonzero(mask))
    distance = cv2.distanceTransform(np.pad(mask, 1), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)[1:-1, 1:-1]
    depths = distance[mask > 0]
    return [
        float(area * mm_per_pixel ** 2),
        float(2 * np.median(depths) * mm_per_pixel),
        float(2 * np.percentile(depths, 90) * mm_per_pixel),
        float(max(width, height) * mm_per_pixel),
        float(min(width, height) / max(width, height)),
        float(area / (width * height)),
    ], distance


def _region_topology(mask, area, mm_per_pixel):
    if area == mask.size:
        perimeter = 2 * sum(mask.shape)
        return 0.0, 0.0, 1.0, 4 * math.pi * area / perimeter ** 2

    contours, hierarchy = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    outer = hierarchy[0, :, 3] < 0
    holes = []
    if not outer.all():
        # Child contours run through foreground pixel centers. Count the enclosed
        # background pixels, within the bounds that contain every hole.
        child_points = np.concatenate([contour for contour, exterior in zip(contours, outer) if not exterior])
        x, y, width, height = cv2.boundingRect(child_points)
        background = cv2.copyMakeBorder(1 - mask[y:y + height, x:x + width],
                                        1, 1, 1, 1, cv2.BORDER_CONSTANT, value=1)
        _, components, stats, _ = cv2.connectedComponentsWithStats(background, connectivity=4)
        holes = np.delete(stats[1:, cv2.CC_STAT_AREA], components[0, 0] - 1)
    min_hole_area = max(4, 0.15 / mm_per_pixel ** 2)
    counted_holes = [int(size) for size in holes if size >= min_hole_area]
    hole_ratio = sum(counted_holes) / (area + sum(holes))

    points = [contour for contour, exterior in zip(contours, outer) if exterior]
    hull = cv2.convexHull(points[0] if len(points) == 1 else np.concatenate(points))
    hull_mask = np.zeros_like(mask)
    cv2.fillConvexPoly(hull_mask, hull, 1)
    solidity = min(1.0, area / cv2.countNonZero(hull_mask))

    # Exposed edges measure the perimeter of the pixel footprint, including holes.
    perimeter = (cv2.norm(mask[1:], mask[:-1], cv2.NORM_L1)
                 + cv2.norm(mask[:, 1:], mask[:, :-1], cv2.NORM_L1)
                 + sum(np.count_nonzero(edge) for edge in (mask[0], mask[-1], mask[:, 0], mask[:, -1])))
    compactness = min(1.0, 4 * math.pi * area / perimeter ** 2)
    return float(len(counted_holes)), float(hole_ratio), float(solidity), float(compactness)


def _skeleton_length_px(padded):
    """Measure the graph formed by ridges of the Euclidean distance transform."""
    distance = padded[1:-1, 1:-1]
    skeleton = np.zeros(distance.shape, dtype=bool)
    rising = np.empty_like(skeleton)
    falling = np.empty_like(skeleton)
    for first, second in (
        (padded[:-2, 1:-1], padded[2:, 1:-1]),
        (padded[1:-1, :-2], padded[1:-1, 2:]),
        (padded[:-2, :-2], padded[2:, 2:]),
        (padded[:-2, 2:], padded[2:, :-2]),
    ):
        # Keep a single side of equal-width ridges at even pixel widths.
        np.greater(distance, first, out=rising)
        np.greater_equal(distance, second, out=falling)
        rising &= falling
        skeleton |= rising
    north_west, north_east = skeleton[:-1, :-1], skeleton[:-1, 1:]
    south_west, south_east = skeleton[1:, :-1], skeleton[1:, 1:]
    axial_edges = (np.count_nonzero(skeleton[:-1] & skeleton[1:])
                   + np.count_nonzero(skeleton[:, :-1] & skeleton[:, 1:]))
    # Count diagonals only where a pair has no orthogonal connection.
    diagonal_edges = (np.count_nonzero(north_west & south_east & ~(north_east | south_west))
                      + np.count_nonzero(north_east & south_west & ~(north_west | south_east)))
    return max(1.0, axial_edges + math.sqrt(2) * diagonal_edges)


def _width_percentiles(depths):
    last = len(depths) - 1
    rank10, rank50, rank90, rank95 = 0.10 * last, 0.50 * last, 0.90 * last, 0.95 * last
    lo10, lo50, lo90, lo95 = int(rank10), int(rank50), int(rank90), int(rank95)
    hi10, hi50, hi90, hi95 = math.ceil(rank10), math.ceil(rank50), math.ceil(rank90), math.ceil(rank95)
    depths.partition((lo10, hi10, lo50, hi50, lo90, hi90, lo95, hi95))

    # Match the legacy float32 median and directional interpolation of np.percentile.
    p50 = (depths[lo50] + depths[hi50]) * np.float32(0.5)
    weight90 = rank90 - lo90
    delta90 = depths[hi90] - depths[lo90]
    p90 = (depths[lo90] + np.float32(weight90) * delta90 if weight90 < 0.5
           else depths[hi90] - np.float32(1 - weight90) * delta90)
    p10 = float(depths[lo10]) + (rank10 - lo10) * (float(depths[hi10]) - float(depths[lo10]))
    p95 = float(depths[lo95]) + (rank95 - lo95) * (float(depths[hi95]) - float(depths[lo95]))
    return p10, p50, p90, p95


def _region_color_context(mask, color_map, image_lab, box, color_index, *, component=False):
    if color_map is None:
        return 0.0, 0.0, 0.0, 0.0
    height, width = mask.shape
    x, y, box_width, box_height = (0, 0, width, height) if box is None else box
    image_height, image_width = color_map.shape
    if ((box_width, box_height) != (width, height)
            or not (0 <= x <= image_width - width and 0 <= y <= image_height - height)):
        raise ValueError("box phải định vị mặt nạ vùng bên trong color_map.")

    left, top = max(0, x - 1), max(0, y - 1)
    right, bottom = min(image_width, x + width + 1), min(image_height, y + height + 1)
    rows, cols = slice(top, bottom), slice(left, right)
    colors = color_map[rows, cols]
    if color_index is None:
        assigned = color_map[y:y + height, x:x + width][mask > 0]
        assigned = assigned[assigned >= 0]
        if assigned.size:
            values, counts = np.unique(assigned, return_counts=True)
            color_index = values[counts.argmax()]
    different = (colors >= 0) & (colors != color_index)
    if component and not different.any():
        # For a complete 8-connected component, a border with no other color
        # in the halo can touch only background.
        return 0.0, 1.0, 0.0, 0.0
    adjacent_mask = cv2.copyMakeBorder(
        mask, y - top, bottom - y - height, x - left, right - x - width, cv2.BORDER_CONSTANT,
    )
    border = adjacent_mask - cv2.erode(adjacent_mask, None, borderType=cv2.BORDER_CONSTANT, borderValue=0)
    border_count = cv2.countNonZero(border)
    background = cv2.dilate((colors < 0).astype(np.uint8), None,
                            borderType=cv2.BORDER_CONSTANT, borderValue=1)
    border_contact = cv2.countNonZero(border & background) / border_count
    neighbors = different & (adjacent_mask == 0) & (cv2.dilate(adjacent_mask, None) > 0)
    if not neighbors.any():
        return 0.0, border_contact, 0.0, 0.0
    enclosed = cv2.countNonZero(border & cv2.dilate(neighbors.astype(np.uint8), None)) / border_count
    contrast = 0.0
    if image_lab is not None:
        lightness = image_lab if image_lab.ndim == 2 else image_lab[:, :, 0]
        if lightness.shape != color_map.shape:
            raise ValueError("image_lab và color_map phải cùng kích thước.")
        lightness = lightness[rows, cols]
        region_l = np.median(lightness[adjacent_mask > 0])
        neighbor_l = np.median(lightness[neighbors])
        contrast = min(1.0, abs(float(region_l) - float(neighbor_l)) / 255.0)
    return float(np.unique(colors[neighbors]).size), border_contact, enclosed, contrast


def _measure_geometry(mask, area, mm_per_pixel):
    height, width = mask.shape
    padded_mask = cv2.copyMakeBorder(mask, 1, 1, 1, 1, cv2.BORDER_CONSTANT | cv2.BORDER_ISOLATED)
    padded_distance = cv2.distanceTransform(padded_mask, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    distance = padded_distance[1:-1, 1:-1]
    depths = distance.flatten() if area == mask.size else distance[mask > 0]
    depth_mean, stddev = cv2.meanStdDev(depths)
    p10, p50, p90, p95 = _width_percentiles(depths)
    features = [
        float(area * mm_per_pixel ** 2),
        float(2 * p50 * mm_per_pixel),
        float(2 * p90 * mm_per_pixel),
        float(max(width, height) * mm_per_pixel),
        float(min(width, height) / max(width, height)),
        float(area / mask.size),
    ]
    features.extend(_region_topology(mask, area, mm_per_pixel))
    features.extend((
        float(2 * p10 * mm_per_pixel),
        float(2 * p95 * mm_per_pixel),
        float(stddev[0, 0] / max(depth_mean[0, 0], 1e-6)),
        float(_skeleton_length_px(padded_distance) * mm_per_pixel / max(features[0], 1e-6)),
    ))
    return features, distance


def measure_region_v2(mask, mm_per_pixel, *, color_map=None, image_lab=None, box=None, color_index=None):
    """Return the v1 feature prefix followed by geometry and color context, plus distance."""
    if not math.isfinite(mm_per_pixel) or mm_per_pixel <= 0:
        raise ValueError("mm_per_pixel phải là số dương hữu hạn.")
    if mask.ndim != 2:
        raise ValueError("Mặt nạ vùng phải có hai chiều.")
    if mask.dtype != np.uint8 or mask.max(initial=0) > 1:
        mask = (mask != 0).astype(np.uint8)
    area = cv2.countNonZero(mask) if mask.size else 0
    if not area:
        return [0.0] * len(FEATURE_NAMES_V2), np.zeros(mask.shape, np.float32)

    features, distance = _measure_geometry(mask, area, mm_per_pixel)
    features.extend(_region_color_context(mask, color_map, image_lab, box, color_index))
    return features, distance


def _sewable_thin_components(image, color_map, components, stats, bgr, min_area_px, scale):
    """Recover long contrasting lines below the area threshold as running stitches."""
    spans = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]) * scale
    areas_px = stats[:, cv2.CC_STAT_AREA]
    areas_mm = areas_px * scale ** 2
    candidates = np.flatnonzero((areas_px >= 3) & (areas_px < min_area_px) & (areas_mm >= 0.06)
                                & (spans >= 1.0) & (areas_mm <= 0.30 * spans))
    recovered = set()
    for index in candidates:
        if index == 0:
            continue
        x, y, width, height, _ = stats[index]
        rows = slice(max(y - 1, 0), y + height + 1)
        cols = slice(max(x - 1, 0), x + width + 1)
        mask = (components[rows, cols] == index).astype(np.uint8)
        adjacent = (cv2.dilate(mask, None) != 0) & (mask == 0) & (color_map[rows, cols] >= 0)
        if not adjacent.any() or np.linalg.norm(np.median(image[rows, cols, :3][adjacent], axis=0) - bgr) >= 55:
            recovered.add(index)
    return recovered


def extract_regions(args, image=None, *, trim_excess=False, color_map=None, complexity_area_px=None,
                    recover_thin=False):
    if image is None:
        image = read_artwork(args.image)
    if color_map is None:
        color_map = segment_colors(image, args.colors)
    _, _, artwork_width, _ = cv2.boundingRect((color_map >= 0).astype(np.uint8))
    mm_per_pixel = args.width_mm / artwork_width
    min_area_px = max(3, math.ceil(args.min_area_mm2 / mm_per_pixel ** 2))
    # Keep cleanup selection independent of sewing width so shrinking or enlarging cannot jump across the 150-region cliff.
    complexity_threshold_px = min_area_px if complexity_area_px is None else min(min_area_px, max(3, int(complexity_area_px)))
    groups = []
    candidates = []
    complexity = 0

    color_count = int(color_map.max()) + 1
    for color_index in range(color_count):
        color_mask = (color_map == color_index).astype(np.uint8)
        if not color_mask.any():
            continue
        color = tuple(int(channel) for channel in np.median(image[color_mask > 0, :3], axis=0))
        _, components, stats, centroids = cv2.connectedComponentsWithStats(color_mask, connectivity=8)
        areas = stats[:, cv2.CC_STAT_AREA]
        complexity += int(np.count_nonzero(areas[1:] >= complexity_threshold_px))
        if complexity > MAX_REGIONS and not trim_excess:
            raise TooManyRegionsError("Ảnh tạo hơn 150 vùng. Hãy dùng logo phẳng hơn hoặc tăng --min-area-mm2.")
        indexes = np.flatnonzero(areas[1:] >= min_area_px) + 1
        recovered = (_sewable_thin_components(image, color_map, components, stats, color, min_area_px, mm_per_pixel)
                     if recover_thin else set())
        if recovered:
            indexes = sorted(set(indexes) | recovered)
        if len(indexes):
            candidates.extend((int(areas[index]), len(groups), index) for index in indexes)
            groups.append((color_index, color, components, stats, centroids, recovered))

    if not candidates:
        raise ArtworkError("no_regions", "Không tìm thấy vùng đủ lớn. Kiểm tra ảnh, chiều rộng thật và --min-area-mm2.")
    if len(candidates) > MAX_REGIONS:
        if not trim_excess:
            raise TooManyRegionsError("Ảnh tạo hơn 150 vùng. Hãy dùng logo phẳng hơn hoặc tăng --min-area-mm2.")
        candidates = sorted(candidates, key=lambda candidate: -candidate[0])[:MAX_REGIONS]

    regions = []
    image_lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB) if color_count > 1 else None
    rectangles = {}
    for area, group, index in candidates:
        color_index, color, components, stats, centroids, recovered = groups[group]
        x, y, width, height, _ = stats[index]
        box = (int(x), int(y), int(width), int(height))
        mask = (components[y:y + height, x:x + width] == index).astype(np.uint8)
        if area == mask.size:
            # Full components with the same box size have identical geometry.
            if mask.shape not in rectangles:
                rectangles[mask.shape] = _measure_geometry(mask, area, mm_per_pixel)
            geometry, distance = rectangles[mask.shape]
        else:
            geometry, distance = _measure_geometry(mask, area, mm_per_pixel)
        context = ((0.0, 1.0, 0.0, 0.0) if color_count == 1 else
                   _region_color_context(mask, color_map, image_lab, box, color_index, component=True))
        features_v2 = [*geometry, *context]
        candidates_y, candidates_x = np.where(distance >= 0.8 * distance.max())
        center_x, center_y = centroids[index]
        closest = np.argmin((candidates_x + x - center_x) ** 2 + (candidates_y + y - center_y) ** 2)
        regions.append({
            "box": box,
            "anchor": (int(x + candidates_x[closest]), int(y + candidates_y[closest])),
            "features": features_v2[:len(FEATURE_NAMES_V1)],
            "features_v2": features_v2,
            "mask": mask,
            "color_index": color_index,
            "bgr": color,
        })
        if index in recovered:
            regions[-1]["fine_line"] = True
    regions.sort(key=lambda region: (region["box"][1], region["box"][0]))
    return image, regions


def write_preview(path, image, regions):
    alpha = image[:, :, 3:4].astype(np.float32) / 255
    preview = (image[:, :, :3] * alpha + 224 * (1 - alpha)).astype(np.uint8)
    for region in regions:
        x, y, width, height = region["box"]
        mask = (region["mask"] * 255).astype(np.uint8)
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(preview, contours, -1, (40, 40, 40), 1, offset=(x, y))

    padding = 18
    preview = cv2.copyMakeBorder(preview, padding, padding, padding, padding, cv2.BORDER_CONSTANT,
                                 value=(224, 224, 224))
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = max(0.45, min(0.85, max(preview.shape[:2]) / 900))
    for region_id, region in enumerate(regions, start=1):
        x, y = region["anchor"]
        label = str(region_id)
        (width, height), _ = cv2.getTextSize(label, font, scale, 1)
        position = (x + padding - width // 2, y + padding + height // 2)
        cv2.putText(preview, label, position, font, scale, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(preview, label, position, font, scale, (255, 255, 255), 1, cv2.LINE_AA)
    if not cv2.imwrite(str(path), preview):
        raise OSError(f"Không ghi được {path}.")


def write_csv(path, header, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def prepare(args):
    image, regions = extract_regions(args)
    args.out.mkdir(parents=True, exist_ok=False)
    write_preview(args.out / "vung.png", image, regions)
    version = getattr(args, "feature_version", FORMAT_VERSION)
    columns = ("vung", "mui", "vai_tro") if version == 2 else ("vung", "mui")
    blank_fields = ("",) * (len(columns) - 1)
    write_csv(args.out / "nhan.csv", columns, ((i,) + blank_fields for i in range(1, len(regions) + 1)))
    feature_key = "features_v2" if version == 2 else "features"
    data = {
        "version": version,
        "group": args.group or args.out.name,
        "width_mm": args.width_mm,
        "regions": [region[feature_key] for region in regions],
    }
    if version == 2:
        data.update(feature_names=FEATURE_NAMES_V2, min_area_mm2=args.min_area_mm2)
    (args.out / "vung.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(regions)} vùng trong {args.out}. Mở vung.png và ghi nhãn vào nhan.csv.")


def read_labels(path, region_count):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        header = stream.readline()
        stream.seek(0)
        delimiter = next((character for character in (",", ";", "\t") if character in header), ",")
        reader = csv.DictReader(stream, delimiter=delimiter)
        if not {"vung", "mui"}.issubset(reader.fieldnames or []):
            raise ValueError(f"{path} cần hai cột vung và mui.")
        labels = {}
        for row in reader:
            raw_id = (row["vung"] or "").strip()
            if not raw_id.isdecimal():
                raise ValueError(f"{path} dòng {reader.line_num}: vung phải là số nguyên.")
            region_id = int(raw_id)
            if not 1 <= region_id <= region_count or region_id in labels:
                raise ValueError(f"{path}: vùng {region_id} bị trùng hoặc ngoài danh sách.")
            label = (row["mui"] or "").strip().upper()
            if label not in (*STITCH_TYPES, "SKIP"):
                raise ValueError(f"{path}: ghi RUN, SATIN, TATAMI hoặc SKIP cho vùng {region_id}.")
            role = (row.get("vai_tro") or "").strip().upper()
            if role and role not in REGION_ROLES:
                raise ValueError(f"{path}: ghi BASE_FILL, ACCENT hoặc BORDER cho vai_tro của vùng {region_id}.")
            labels[region_id] = label
    if len(labels) != region_count:
        missing = sorted(set(range(1, region_count + 1)) - labels.keys())
        raise ValueError(f"{path}: thiếu dòng cho các vùng {missing}.")
    return labels


def load_dataset(folder):
    paths = sorted(folder.glob("*/vung.json"))
    if not paths:
        raise ValueError(f"Không thấy thư mục mẫu có vung.json trong {folder}.")
    features, targets, groups = [], [], []
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("version") != FORMAT_VERSION:
            raise ValueError(f"Phiên bản dữ liệu không tương thích: {path}.")
        labels = read_labels(path.with_name("nhan.csv"), len(data["regions"]))
        for region_id, feature_row in enumerate(data["regions"], start=1):
            if labels[region_id] != "SKIP":
                features.append(feature_row)
                targets.append(labels[region_id])
                groups.append(data["group"])
    return np.asarray(features), np.asarray(targets), np.asarray(groups)


def group_split(features, targets, groups):
    from sklearn.model_selection import GroupShuffleSplit

    if len(set(groups)) < 5:
        raise ValueError("Cần ít nhất 5 nhóm logo có nhãn để chia tập huấn luyện và kiểm tra.")
    if set(targets) != set(STITCH_TYPES):
        raise ValueError("Dữ liệu cần có đủ cả RUN, SATIN và TATAMI.")
    splitter = GroupShuffleSplit(n_splits=80, test_size=0.25, random_state=42)
    for train_indices, test_indices in splitter.split(features, targets, groups):
        if set(targets[train_indices]) == set(targets[test_indices]) == set(STITCH_TYPES):
            return train_indices, test_indices
    raise ValueError("Chưa chia được hai tập đều đủ ba loại mũi. Thêm logo có loại mũi còn hiếm.")


def train(args):
    import joblib
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import classification_report, confusion_matrix, f1_score

    features, targets, groups = load_dataset(args.data)
    train_indices, test_indices = group_split(features, targets, groups)
    model = RandomForestClassifier(n_estimators=200, min_samples_leaf=2, class_weight="balanced",
                                   random_state=42, n_jobs=2)
    model.fit(features[train_indices], targets[train_indices])
    expected = targets[test_indices]
    predictions = model.predict(features[test_indices])
    common_type = Counter(targets[train_indices]).most_common(1)[0][0]
    baseline = f1_score(expected, [common_type] * len(expected), average="macro", labels=STITCH_TYPES,
                        zero_division=0)
    train_groups = sorted(set(groups[train_indices]))
    test_groups = sorted(set(groups[test_indices]))
    report = "\n".join([
        f"Huấn luyện: {len(train_groups)} nhóm, {len(train_indices)} vùng.",
        f"Kiểm tra: {len(test_groups)} nhóm, {len(test_indices)} vùng.",
        f"Nhóm dùng để kiểm tra: {', '.join(test_groups)}",
        f"Macro F1 nếu luôn đoán {common_type}: {baseline:.3f}",
        "",
        classification_report(expected, predictions, labels=STITCH_TYPES, zero_division=0),
        "Ma trận nhầm lẫn, thứ tự RUN / SATIN / TATAMI (hàng: thật, cột: dự đoán):",
        str(confusion_matrix(expected, predictions, labels=STITCH_TYPES)),
        "",
    ])
    args.model.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"version": FORMAT_VERSION, "model": model}, args.model)
    report_path = args.model.with_suffix(".txt")
    report_path.write_text(report, encoding="utf-8")
    print(report)
    print(f"Model: {args.model}\nBáo cáo: {report_path}")


def predict(args):
    import joblib

    saved = joblib.load(args.model)
    if saved.get("version") != FORMAT_VERSION:
        raise ValueError("Model không tương thích. Hãy huấn luyện lại bằng bản script này.")
    image, regions = extract_regions(args)
    probabilities = saved["model"].predict_proba([region["features"] for region in regions])
    best_indices = probabilities.argmax(axis=1)
    classes = saved["model"].classes_
    rows = [(i + 1, classes[column], f"{probabilities[i, column]:.3f}")
            for i, column in enumerate(best_indices)]
    args.out.mkdir(parents=True, exist_ok=False)
    write_preview(args.out / "vung.png", image, regions)
    write_csv(args.out / "goi_y.csv", ("vung", "mui_goi_y", "diem_model"), rows)
    print(f"{len(rows)} gợi ý trong {args.out / 'goi_y.csv'}. Đối chiếu số vùng trong vung.png.")


def positive_number(raw):
    value = float(raw)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("Nhập một số dương hữu hạn và dùng dấu chấm thập phân.")
    return value


def model_path(raw):
    path = Path(raw)
    if path.suffix != ".joblib":
        raise argparse.ArgumentTypeError("Đường dẫn model cần đuôi .joblib.")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    artwork_options = argparse.ArgumentParser(add_help=False)
    artwork_options.add_argument("--image", type=Path, required=True, help="Artwork raster nền trong suốt")
    artwork_options.add_argument("--width-mm", type=positive_number, required=True, help="Chiều rộng thêu thật")
    artwork_options.add_argument("--colors", type=int, choices=range(1, 13), required=True, help="Số màu trong logo")
    artwork_options.add_argument("--min-area-mm2", type=positive_number, default=0.12, help="Diện tích vùng tối thiểu")
    artwork_options.add_argument("--out", type=Path, required=True, help="Thư mục kết quả mới")

    prepare_command = commands.add_parser("prepare", parents=[artwork_options], help="Đánh số vùng để ghi nhãn")
    prepare_command.add_argument("--group", help="Tên chung cho các kích cỡ hoặc biến thể của cùng logo")
    prepare_command.add_argument("--feature-version", type=int, choices=(1, 2), default=FORMAT_VERSION,
                                 help="Phiên bản đặc trưng vùng trong vung.json")
    prepare_command.set_defaults(handler=prepare)

    train_command = commands.add_parser("train", help="Huấn luyện và đánh giá trên nhóm logo giữ riêng")
    train_command.add_argument("--data", type=Path, required=True, help="Thư mục chứa các mẫu đã ghi nhãn")
    train_command.add_argument("--model", type=model_path, required=True, help="Đường dẫn model sẽ ghi")
    train_command.set_defaults(handler=train)

    predict_command = commands.add_parser("predict", parents=[artwork_options], help="Gợi ý mũi cho logo mới")
    predict_command.add_argument("--model", type=model_path, required=True, help="Model từ lệnh train")
    predict_command.set_defaults(handler=predict)

    args = parser.parse_args()
    try:
        args.handler(args)
    except (OSError, ValueError, cv2.error) as error:
        parser.exit(1, f"Lỗi: {error}\n")


if __name__ == "__main__":
    main()
