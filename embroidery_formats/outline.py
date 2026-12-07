"""SVG outline interchange in paint order, with even-odd compound paths."""

from io import BytesIO
from itertools import pairwise
import math
import xml.etree.ElementTree as ET

from .document import CodecError, bounds, make_document, number, outline_points, read_bytes, warn
from .sidecars import write_outputs

SVG = "http://www.w3.org/2000/svg"
MM_PER_PX = 25.4 / 96
MAX_OUTLINE_POINTS = 500_000
UNSUPPORTED_TAGS = {"filter", "mask", "pattern", "linearGradient", "radialGradient", "image", "text", "foreignObject", "style"}


def inspect_svg(data):
    raw = data.lower().replace(b"\x00", b"")
    if b"<!doctype" in raw or b"<!entity" in raw:
        raise CodecError("SVG declarations that can load external data are unsupported.")
    root = ET.fromstring(data)
    if root.tag not in ("svg", f"{{{SVG}}}svg"):
        raise CodecError("Expected an SVG root element.")
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag in UNSUPPORTED_TAGS or element.get("clip-path"):
            raise CodecError(f"SVG outline cannot retain <{tag}> with this styling. Supply solid vector paths.")
        for key, value in element.attrib.items():
            if key.rsplit("}", 1)[-1] == "href" and not value.startswith("#"):
                raise CodecError("External SVG references are unsupported.")
    return root


def shared_layers(path):
    """If packaged with its geometry backend, use the artwork paint-order parser."""
    try:
        from artwork_svg import polygons, read_svg_layers
    except ImportError:
        return None
    artwork = read_svg_layers(path)
    result = []
    for layer in artwork.layers:
        b, g, r = layer.bgr
        rings = []
        for polygon in polygons(layer.geometry):
            rings.append(list(polygon.exterior.coords)[:-1])
            rings.extend(list(ring.coords)[:-1] for ring in polygon.interiors)
        if rings:
            result.append((f"#{r:02X}{g:02X}{b:02X}", rings))
    return result


def path_rings(shape, svg_module):
    """Flatten curves directly in millimeters with short chords, without rasterization."""
    path = svg_module.Path(shape)
    rings = []
    current = []
    total = 0
    for segment in path:
        if isinstance(segment, svg_module.Move):
            if len(set(current)) >= 3:
                rings.append(current)
            current = []
        elif isinstance(segment, svg_module.Close):
            if len(set(current)) >= 3:
                rings.append(current)
            current = []
            continue
        if isinstance(segment, (svg_module.Move, svg_module.Line)):
            count = 1
        else:
            count = max(1, math.ceil(segment.length() * MM_PER_PX / .2))
        total += count
        if total > MAX_OUTLINE_POINTS:
            raise CodecError("SVG path exceeds the outline point limit.")
        for step in range(1, count + 1):
            point = segment.point(step / count)
            if point is not None:
                coordinates = (round(point.x * MM_PER_PX, 6), round(point.y * MM_PER_PX, 6))
                if not current or coordinates != current[-1]:
                    current.append(coordinates)
    if len(set(current)) >= 3:
        rings.append(current)
    return [ring[:-1] if ring[0] == ring[-1] else ring for ring in rings]


def point_inside(point, ring):
    x, y = point
    intersects = False
    for (ax, ay), (bx, by) in pairwise([*ring, ring[0]]):
        if (ay > y) != (by > y) and x < ax + (bx - ax) * (y - ay) / (by - ay):
            intersects = not intersects
    return intersects


def nonzero_as_evenodd(rings):
    # For nested contours, same-winding boundaries that never leave the fill are redundant.
    winding = [math.copysign(1, sum(ax * by - bx * ay for (ax, ay), (bx, by) in
                                  pairwise([*ring, ring[0]]))) for ring in rings]
    result = []
    for index, ring in enumerate(rings):
        outside = sum(direction for other, direction in zip(rings, winding)
                      if other is not ring and point_inside(ring[0], other))
        if bool(outside) != bool(outside + winding[index]):
            result.append(ring)
    return result


def portable_layers(data, warnings):
    import svgelements as svg

    parsed = svg.SVG.parse(BytesIO(data), ppi=96, on_error="raise")
    result = []
    for shape in parsed.elements():
        if not isinstance(shape, svg.Shape):
            continue
        fill = shape.fill
        stroke = shape.stroke
        if stroke is not None and stroke.value is not None:
            warn(warnings, "SVG stroke widths require the shared artwork parser. The portable reader retains filled outlines.")
        if fill is None or fill.value is None or fill.alpha == 0:
            continue
        if fill.alpha != 255:
            raise CodecError("SVG outline requires opaque solid fills.")
        rings = path_rings(shape, svg)
        if shape.values.get("fill-rule", "nonzero") != "evenodd":
            rings = nonzero_as_evenodd(rings)
        if rings:
            result.append((f"#{fill.value >> 8:06X}", rings))
    return result


def read_outline(path, warnings):
    data = read_bytes(path)
    root = inspect_svg(data)
    origin = root.get("data-embroidery-origin", "0 0").split()
    if len(origin) != 2:
        raise CodecError("Invalid SVG embroidery origin coordinates.")
    offset_x, offset_y = (number(float(value), "SVG origin") for value in origin)
    layers = shared_layers(path)
    if layers is None:
        try:
            layers = portable_layers(data, warnings)
        except ImportError as error:
            raise CodecError("SVG import needs the MIT-licensed svgelements parser.") from error
    if not layers:
        raise CodecError("SVG contains no supported filled outlines.")
    threads = []
    thread_indices = {}
    outlines = []
    for color, rings in layers:
        if color not in thread_indices:
            thread_indices[color] = len(threads)
            threads.append({"rgb": color, "brand": "", "number": "", "name": "", "provenance": "native_rgb"})
        positioned = [[(round(float(x) + offset_x, 6), round(float(y) + offset_y, 6)) for x, y in ring] for ring in rings]
        outlines.append({"thread": thread_indices[color], "rings": positioned})
    return make_document("svg", threads, [], layers=outlines)


def format_coordinate(value):
    formatted = f"{value:.6f}".rstrip("0").rstrip(".")
    return "0" if formatted in ("", "-0") else formatted


def write_outline(path, document, options, warnings):
    layers = document["outlineLayers"]
    if not layers:
        raise CodecError("SVG export requires editable outlines. Machine stitches do not define exact outlines.")
    xmin, ymin, xmax, ymax = bounds(outline_points(layers))
    width, height = xmax - xmin, ymax - ymin
    if not width or not height:
        raise CodecError("SVG outlines need a positive width and height.")
    view = " ".join(format_coordinate(axis) for axis in (xmin, ymin, width, height))
    root = ET.Element("svg", xmlns=SVG, width=format_coordinate(width) + "mm",
                      height=format_coordinate(height) + "mm", viewBox=view)
    # Standard SVG viewBox rebases its contents to the viewport. A separate
    # metadata offset retains the document's absolute coordinates on re-import.
    root.set("data-embroidery-origin", f"{format_coordinate(xmin)} {format_coordinate(ymin)}")
    for layer in layers:
        thread = document["threads"][layer["thread"]]
        if thread["rgb"] is None:
            raise CodecError("Every SVG outline layer needs an assigned RGB.")
        components = []
        for ring in layer["rings"]:
            coords = " ".join(" ".join(map(format_coordinate, point)) for point in ring)
            components.append(f"M {coords} Z")
        ET.SubElement(root, "path", {"d": " ".join(components), "fill": thread["rgb"], "fill-rule": "evenodd"})
    data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return write_outputs(path, data, overwrite=options.get("overwrite", True))
