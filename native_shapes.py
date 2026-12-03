"""Build editable outlines for the native digitizing tools in both applications."""

from dataclasses import asdict, dataclass
import math

import cv2
import numpy as np

from mau_theu import ArtworkError
from stitch_engine import artwork_regions, classify, running_paths


MIN_HOLE_AREA_MM2 = 0.20


@dataclass(frozen=True)
class Shape:
    region: int
    stitch: str
    color: str
    outline: tuple
    holes: tuple = ()
    angle: float = 0.0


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


def trace_loop(contour, scale, hole=False):
    contour = contour.reshape(-1, 2)
    if len(contour) < 3 or cv2.contourArea(contour) * scale ** 2 < (MIN_HOLE_AREA_MM2 if hole else 0.04):
        return None
    perimeter = cv2.arcLength(contour, True)
    tolerance = min(max(0.6, 0.13 / scale), max(0.6, 0.013 * perimeter))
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


def create_shapes(args, model):
    image, regions, colors, simplified = artwork_regions(args)
    height, width = image.shape[:2]
    scale = args.width_mm / width
    if height * scale > 400:
        raise ArtworkError("height_limit", "Chiều cao vượt 400 mm. Giảm --width-mm.", limit=400)
    center = np.asarray(((width - 1) / 2, (height - 1) / 2))
    shapes = []
    summary = []
    ordered = sorted(enumerate(regions, 1), key=lambda item: -item[1]["features"][0])
    outline_shapes = []
    override = getattr(args, "stitch", "auto")
    fill_angle = getattr(args, "fill_angle", None)

    for region_id, region in ordered:
        predicted, confidence = classify(model, region["features"])
        stitch = predicted if override == "auto" else override
        x, y, _, _ = region["box"]
        mask = region["mask"]
        b, g, r = region["bgr"]
        color = f"#{r:02X}{g:02X}{b:02X}"

        def to_mm(points):
            positions = (np.asarray(points) + (x, y) - center) * scale
            return tuple(tuple(float(round(v, 3)) for v in xy) for xy in positions)

        pieces = []
        if stitch == "RUN":
            paths = running_paths(mask, scale)
            for path in paths:
                length = float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum() * scale)
                if length >= 0.5:
                    pieces.append(Shape(region_id, stitch, color, to_mm(path)))
            if not pieces:
                stitch = "SATIN"

        if stitch != "RUN":
            families = contours_of(mask)
            if stitch == "SATIN" and (region["features"][2] > 6.5 or any(holes for _, holes in families)):
                stitch = "TATAMI"
            angle = angle_of(mask, stitch == "SATIN") if fill_angle is None else fill_angle
            # A value just below 180 can round to 180 in the C# preview's float.
            angle = round(angle, 3) % 180
            if args.app == "pe-design" and any(holes for _, holes in families):
                min_hole_area = MIN_HOLE_AREA_MM2 / scale ** 2 if args.plan else 0
                families = list(pe_polygons(mask, min_hole_area))

            for contour, holes in families:
                loop = trace_loop(contour, scale)
                if loop is None:
                    continue
                inner = [trace_loop(hole, scale, hole=True) for hole in holes]
                if args.app == "wilcom" and any(
                    points is None and cv2.contourArea(hole) * scale ** 2 >= MIN_HOLE_AREA_MM2
                    for hole, points in zip(holes, inner)
                ):
                    raise ValueError(f"Vùng {region_id} có lỗ không thể chuyển thành biên dạng.")
                pieces.append(Shape(region_id, stitch, color, to_mm(loop),
                                    tuple(to_mm(points) for points in inner if points is not None), angle))

        if stitch == "RUN":
            outline_shapes.extend(pieces)
        else:
            shapes.extend(pieces)
        summary.append({"region": region_id, "prediction": predicted, "score": round(confidence, 3),
                        "applied": stitch if pieces else None, "color": color, "shapes": len(pieces)})

    shapes.extend(outline_shapes)
    if not shapes:
        raise ArtworkError("no_regions", "Không tìm thấy hình có thể vẽ.")
    # These limits bound the number of mouse actions in native drawing.
    if not args.plan:
        points = sum(len(shape.outline) + sum(map(len, shape.holes)) for shape in shapes)
        if len(shapes) > 350 or points > 10000:
            raise ValueError("Artwork có quá nhiều điểm để vẽ. Hãy bớt màu hoặc tăng --min-area-mm2.")
    plan = {"image": args.image.name, "width_mm": args.width_mm, "height_mm": round(height * scale, 2),
            "colors": len({shape.color for shape in shapes}) if args.plan else colors,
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
        closed = shape.stitch != "RUN"
        outline = map_points(shape.outline, shape.region, 3 if closed else 2, closed)
        holes = tuple(map_points(hole, shape.region, 3, True) for hole in shape.holes)
        positioned.append((shape, outline, holes))
    return positioned
