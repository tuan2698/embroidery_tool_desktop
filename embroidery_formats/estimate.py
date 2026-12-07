"""Estimate editable geometry without changing original machine instructions."""

from itertools import pairwise
import math
from statistics import median

from .document import CodecError, integer, xy


def sewn_paths(block):
    position = block.get("entry")
    points = []
    for item in block["commands"]:
        name = item["cmd"]
        if name == "STITCH":
            if not points and position is not None:
                points.append(tuple(position))
            point = xy(item)
            if not points or point != points[-1]:
                points.append(point)
            position = point
        else:
            if points:
                yield points
                points = []
            if name == "JUMP":
                position = xy(item)
    if points:
        yield points


def convex_hull(points):
    unique = sorted(set(points))

    def half(ordered):
        hull = []
        for x, y in ordered:
            while len(hull) >= 2:
                a, b = hull[-2:]
                if (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]) > 0:
                    break
                hull.pop()
            hull.append((x, y))
        return hull[:-1]

    return half(unique) + half(reversed(unique))


def estimate_path(points):
    steps = [(b[0] - a[0], b[1] - a[1]) for a, b in pairwise(points)]
    distances = [math.hypot(dx, dy) for dx, dy in steps]
    angle = .5 * math.atan2(sum(2 * dx * dy for dx, dy in steps),
                            sum(dx * dx - dy * dy for dx, dy in steps))
    cosine, sine = math.cos(angle), math.sin(angle)
    along = [x * cosine + y * sine for x, y in points]
    across = [-x * sine + y * cosine for x, y in points]
    length = max(along) - min(along)
    width = max(across) - min(across)
    cross_steps = [abs(b - a) for a, b in pairwise(across)]
    hull = convex_hull(points)
    reversals = sum(a * b < 0 for a, b in pairwise(b - a for a, b in pairwise(along)))
    kind = "RUN"
    if len(hull) >= 3 and width >= .3 and reversals >= 3:
        kind = "SATIN" if length < 8 and median(distances) > length / 2 else "TATAMI"
    spacing = [step for step in cross_steps if .05 <= step <= 3]
    return {"stitchKind": kind,
            "geometry": {"paths": [points], "rings": [hull] if kind != "RUN" else []},
            "settings": {"angleDegrees": round(math.degrees(angle) % 180, 2),
                         "stitchLengthMm": round(median(distances), 3) if distances else None,
                         "rowSpacingMm": round(median(spacing), 3) if spacing and kind != "RUN" else None,
                         "underlay": None, "pullCompensationMm": None}}


def redigitize(document, options, warnings):
    index = integer(options.get("blockIndex"), "Selected block index", 0, len(document["blocks"]) - 1)
    block = document["blocks"][index]
    paths = list(sewn_paths(block))
    if not paths:
        raise CodecError("The selected block contains no needle stitches.")
    warnings.append("Re-digitized geometry and settings are estimates. The original machine instructions are retained.")
    regions = [estimate_path(points) for points in paths]
    if any(region["stitchKind"] != "RUN" for region in regions):
        warnings.append("Estimated fill outlines may bridge concavities and holes. Review geometry before digitizing.")
    return {"blockIndex": index, "thread": block["thread"], "originalCommands": block["commands"], "regions": regions}
