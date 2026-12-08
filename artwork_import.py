"""Normalize local artwork for the digitizer and the source preview."""

from contextlib import closing
from io import BytesIO
import math
from pathlib import Path
import re
from stat import S_ISREG
from threading import Lock
from xml.etree import ElementTree

import cv2
import numpy as np


RASTER_FORMATS = {
    ".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP", ".bmp": "BMP",
    ".tiff": "TIFF", ".tif": "TIFF", ".gif": "GIF",
}
ARTWORK_EXTENSIONS = frozenset((*RASTER_FORMATS, ".svg", ".pdf", ".ai", ".dxf"))
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_SOURCE_PIXELS = 32_000_000
MAX_RENDER_PIXELS = 16_000_000
MAX_RENDER_SIDE = 6400
PREVIEW_SIDE = 1200
MAX_SVG_BYTES = 4 * 1024 * 1024
MAX_SVG_ELEMENTS = 6000
MAX_DXF_ENTITIES = 5000
MAX_DXF_POINTS = 120_000
PDFIUM_LOCK = Lock()


class ArtworkError(ValueError):
    def __init__(self, code, message, **parameters):
        super().__init__(message)
        self.code = code
        self.parameters = parameters


def _read_bytes(path, limit=None):
    if limit is None:
        limit = MAX_FILE_BYTES
    if not S_ISREG(path.stat().st_mode):
        raise ValueError("Artwork phải là tệp thông thường.")
    with path.open("rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Tệp artwork vượt giới hạn {limit // (1024 * 1024)} MiB.")
    return data


def _srgb_rgba(image):
    from PIL import ImageCms

    profile = image.info.get("icc_profile")
    if image.mode.startswith("I;16"):
        from PIL import Image

        image = Image.fromarray((np.asarray(image, dtype=np.uint16) >> 8).astype(np.uint8))
    if not profile:
        return image.convert("RGBA")
    source = ImageCms.getOpenProfile(BytesIO(profile))
    space = source.profile.xcolor_space.strip().upper()
    mode = {"RGB": "RGB", "CMYK": "CMYK", "GRAY": "L", "LAB": "LAB"}.get(space)
    if mode is None:
        raise ValueError(f"Không hỗ trợ không gian màu ICC {space}.")
    converted = ImageCms.profileToProfile(image.convert(mode), source, ImageCms.createProfile("sRGB"),
                                          outputMode="RGB")
    if "A" in image.getbands() or "transparency" in image.info:
        converted.putalpha(image.convert("RGBA").getchannel("A"))
    else:
        converted.putalpha(255)
    return converted


def _raster_format_for_data(suffix, data):
    """Return the Pillow format for a raster suffix, allowing valid JPEG bytes saved as .png."""
    kind = RASTER_FORMATS[suffix]
    if kind == "PNG" and data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    return kind


def read_raster(data, expected_format, *, max_side=PREVIEW_SIDE):
    """Decode frame zero and return an 8-bit, straight-alpha BGRA array."""
    from PIL import Image, ImageCms, ImageOps

    with Image.open(BytesIO(data), formats=[expected_format]) as source:
        if source.format != expected_format:
            raise ValueError(f"Định dạng ảnh thực tế ({source.format}) không khớp {expected_format}.")
        if source.width * source.height > MAX_SOURCE_PIXELS:
            raise ValueError("Ảnh raster vượt giới hạn 32 triệu pixel.")
        source.seek(0)
        image = ImageOps.exif_transpose(source)
        try:
            image = _srgb_rgba(image)
        except ImageCms.PyCMSError as error:
            raise ValueError("Không chuyển được ICC profile sang sRGB.") from error
        if max_side and max(image.size) > max_side:
            ratio = max_side / max(image.size)
            size = tuple(max(1, round(side * ratio)) for side in image.size)
            image = image.resize(size, Image.Resampling.BOX)
        result = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGBA2BGRA)
    return result


def _webp_is_lossy(data):
    offset = 12
    while offset + 8 <= len(data):
        chunk = data[offset:offset + 4]
        size = int.from_bytes(data[offset + 4:offset + 8], "little")
        if chunk in (b"VP8 ", b"VP8L"):
            return chunk == b"VP8 "
        if chunk == b"ANMF":
            # Frame zero contains its own RIFF-style image chunks.
            offset += 24
            continue
        offset += 8 + size + size % 2
    return False


def _render_scale(width, height, desired, minimum=0.0):
    if not all(math.isfinite(value) and value > 0 for value in (width, height, desired)):
        raise ValueError("Khổ artwork không hợp lệ.")
    # Leave room for rounding up each side in the renderer.
    cap = min((MAX_RENDER_SIDE - 1) / max(width, height),
              math.sqrt((MAX_RENDER_PIXELS - 2 * MAX_RENDER_SIDE) / width / height))
    if cap < minimum:
        raise ValueError("Artwork vượt giới hạn 16 triệu pixel ở 12 px/mm. Hãy giảm khổ thêu.")
    return min(desired, cap)


def _pdf_bitmap(page, scale, pdfium, crop=(0, 0, 0, 0)):
    with closing(page.render(scale=scale, crop=crop, fill_color=(0, 0, 0, 0), draw_annots=False,
                             may_draw_forms=False, force_bitmap_format=pdfium.raw.FPDFBitmap_BGRA)) as bitmap:
        return bitmap.to_numpy().copy()


def _read_pdf(data, width_mm):
    import pypdfium2 as pdfium

    # PDFium serializes native access even for separate documents in the same process.
    with PDFIUM_LOCK, closing(pdfium.PdfDocument(data)) as document:
        if not 1 <= len(document) <= 256:
            raise ValueError("Chỉ nhận PDF/AI có 1–256 trang. Artwork lấy từ trang đầu.")
        with closing(document[0]) as page:
            width, height = page.get_size()
            if not all(math.isfinite(side) and 0 < side <= 14400 for side in (width, height)):
                raise ValueError("Khổ trang PDF/AI ngoài giới hạn 14.400 pt.")
            preview_scale = PREVIEW_SIDE / max(width, height)
            if width_mm is None:
                return _pdf_bitmap(page, min(16 * 25.4 / 72, preview_scale), pdfium)
            probe = _pdf_bitmap(page, min(preview_scale, 3.0), pdfium)
            alpha = probe[:, :, 3]
            x, y, drawn_w, drawn_h = cv2.boundingRect(alpha)
            if not drawn_w or not drawn_h:
                raise ArtworkError("image_empty", "Trang đầu PDF/AI không có artwork.")
            probe_h, probe_w = alpha.shape
            visible_width = width * drawn_w / probe_w
            target_scale = width_mm / visible_width
            # Crop only known empty page margins. PDFium allocates the cropped
            # bitmap, then paints into it with an offset from the page origin.
            left = max(x - 2, 0) * width / probe_w
            top = max(y - 2, 0) * height / probe_h
            right = max(probe_w - x - drawn_w - 2, 0) * width / probe_w
            bottom = max(probe_h - y - drawn_h - 2, 0) * height / probe_h
            scale = _render_scale(width - left - right, height - bottom - top,
                                  target_scale * 16, target_scale * 12)
            if max(width, height) * scale > 1_000_000:
                raise ValueError("Artwork quá nhỏ so với trang PDF/AI.")
            return _pdf_bitmap(page, scale, pdfium, (left, bottom, right, top))


def _read_dxf(path, width_mm):
    import ezdxf
    from ezdxf import colors, units
    from ezdxf.path import from_hatch, make_path

    # The core reader accepts paths and handles ASCII/binary DXF and code pages.
    info = path.stat()
    if not S_ISREG(info.st_mode):
        raise ValueError("Artwork phải là tệp thông thường.")
    if info.st_size > MAX_FILE_BYTES:
        raise ValueError("Tệp DXF vượt giới hạn 32 MiB.")
    drawing = ezdxf.readfile(path)
    unit_to_mm = units.conversion_factor(drawing.units, units.MM) if drawing.units else 1.0
    paths = []
    entity_count = 0
    point_count = 0

    def collect(entities, blocks=(), insert_layer="0", insert_color=7):
        nonlocal entity_count, point_count
        for entity in entities:
            entity_count += 1
            if entity_count > MAX_DXF_ENTITIES:
                raise ValueError("DXF vượt giới hạn 5.000 đối tượng.")
            layer_name = entity.dxf.layer if entity.dxf.layer != "0" else insert_layer
            layer = drawing.layers.get(layer_name)
            if layer.is_off() or layer.is_frozen() or entity.dxf.get("invisible", 0):
                continue
            aci = entity.dxf.color
            aci = layer.color if aci == 256 else insert_color if aci == 0 else aci
            rgb = entity.rgb or layer.rgb or (colors.aci2rgb(aci) if 0 < aci < 256 and aci != 7 else (0, 0, 0))
            name = entity.dxftype()
            if name == "INSERT":
                block = entity.dxf.name.casefold()
                if block in blocks or len(blocks) >= 12 or entity.mcount > MAX_DXF_ENTITIES - entity_count:
                    raise ValueError("DXF có block lặp, quá sâu hoặc quá nhiều bản sao.")
                if entity.mcount > 1:
                    collect(entity.multi_insert(), blocks, layer_name, aci)
                else:
                    collect(entity.virtual_entities(), (*blocks, block), layer_name, aci)
                continue
            if name == "HATCH" and entity.dxf.solid_fill and entity.dxf.hatch_style == 0:
                edges = from_hatch(entity)
                filled = True
            elif name in {"LINE", "LWPOLYLINE", "POLYLINE", "CIRCLE", "ARC", "ELLIPSE", "SPLINE"}:
                edges = (make_path(entity),)
                filled = False
            else:
                raise ValueError(f"Đối tượng DXF chưa hỗ trợ: {name}. Hãy chuyển về đường 2D hoặc HATCH đặc.")
            loops = []
            for edge in edges:
                vertices = edge.control_vertices()
                if any(not all(math.isfinite(axis) and abs(axis * unit_to_mm) <= 1e6 for axis in v)
                       for v in vertices):
                    raise ValueError("Tọa độ DXF ngoài giới hạn.")
                if vertices and any(abs(v.z - vertices[0].z) > 1e-7 for v in vertices):
                    raise ValueError("Chỉ nhận DXF 2D nhìn từ mặt phẳng XY.")
                points = []
                for vertex in edge.flattening(0.025 / unit_to_mm):
                    point_count += 1
                    if point_count > MAX_DXF_POINTS:
                        raise ValueError("DXF vượt giới hạn 120.000 điểm.")
                    points.append((vertex.x * unit_to_mm, -vertex.y * unit_to_mm))
                if len(points) >= (3 if filled else 2):
                    loops.append((np.array(points), edge.is_closed))
            if loops:
                paths.append((loops, filled, (*reversed(rgb), 255)))

    collect(drawing.modelspace())
    if not paths:
        raise ArtworkError("image_empty", "DXF không có artwork 2D nhìn thấy.")
    points = np.concatenate([points for loops, _, _ in paths for points, _ in loops])
    origin = points.min(axis=0)
    width, height = points.max(axis=0) - origin
    if width == 0:
        raise ArtworkError("image_too_small", "DXF không có bề rộng.")
    design_scale = width_mm / width if width_mm is not None else 1.0
    stroke_mm = 0.45
    pad = stroke_mm * 2
    canvas_w, canvas_h = width * design_scale + pad, height * design_scale + pad
    desired = 16 if width_mm is not None else min(16, PREVIEW_SIDE / max(canvas_w, canvas_h))
    resolution = _render_scale(canvas_w, canvas_h, desired, 12 if width_mm is not None else 0)
    image = np.zeros((math.ceil(canvas_h * resolution), math.ceil(canvas_w * resolution), 4), np.uint8)
    stroke_px = max(1, round(stroke_mm * resolution))
    for loops, filled, color in paths:
        pixel_loops = [np.rint(((points - origin) * design_scale + pad / 2) * resolution).astype(np.int32)
                       for points, _ in loops]
        if filled:
            cv2.fillPoly(image, pixel_loops, color)
        else:
            for points, (_, closed) in zip(pixel_loops, loops):
                cv2.polylines(image, [points], closed, color, stroke_px)
    return image


def _svg_declarations(style):
    return dict(tuple(part.strip() for part in declaration.split(":", 1))
                for declaration in style.split(";") if ":" in declaration)


def _svg_stylesheet(content):
    """Return declarations and whether the stylesheet needs full CSS rendering."""
    content = re.sub(r"/\*.*?\*/", "", content, flags=re.S)
    if "@import" in content.lower():
        raise ValueError("SVG tham chiếu stylesheet bên ngoài.")
    rules = list(re.finditer(r"([^{}]+)\{([^{}]*)\}", content))
    source = re.sub(r"([^{}]+)\{([^{}]*)\}", "", content)
    complex_css = bool(source.strip() or "!important" in content.lower())
    declarations = []
    for rule in rules:
        selectors = rule[1].strip().split(",")
        if not all(re.fullmatch(r"[.#]?[\w-]+", selector.strip()) for selector in selectors):
            complex_css = True
        declarations.extend(_svg_declarations(rule[2]).items())
    return declarations, complex_css


def read_svg_document(path):
    """Read a bounded, self-contained SVG and describe why rendering is required."""
    path = Path(path)
    data = _read_bytes(path, MAX_SVG_BYTES)
    if re.search(br"<!\s*(?:DOCTYPE|ENTITY)\b", data.replace(b"\x00", b""), re.I):
        raise ValueError("SVG có khai báo DTD/entity.")
    root = ElementTree.fromstring(data)
    if root.tag not in ("svg", "{http://www.w3.org/2000/svg}svg"):
        raise ValueError("Tệp không có phần tử gốc SVG.")
    reasons = set()
    complex_tags = {
        "clipPath", "filter", "image", "linearGradient", "marker", "mask", "pattern",
        "radialGradient", "symbol", "text", "textPath",
    }
    complex_properties = {
        "clip-path", "filter", "marker", "marker-start", "marker-mid", "marker-end", "mask",
        "mix-blend-mode", "stroke-dasharray", "vector-effect",
    }
    elements = list(root.iter())
    if len(elements) > MAX_SVG_ELEMENTS:
        raise ValueError("SVG vượt giới hạn 6.000 phần tử.")
    definitions = {element.get("id"): element for element in elements if element.get("id")}
    simple_shapes = {"path", "rect", "circle", "ellipse", "line", "polygon", "polyline"}
    referenced_chars = 0
    for element in elements:
        tag = element.tag.rsplit("}", 1)[-1]
        if tag in ("script", "foreignObject"):
            raise ValueError(f"SVG chứa phần tử {tag} không hỗ trợ.")
        if tag in complex_tags or (tag == "svg" and element is not root):
            reasons.add(tag)
        attributes = {name.rsplit("}", 1)[-1]: value.strip() for name, value in element.attrib.items()}
        attributes.update(_svg_declarations(attributes.get("style", "")))
        props = list(attributes.items())
        if tag == "style":
            declarations, complex_css = _svg_stylesheet(element.text or "")
            props.extend(declarations)
            if complex_css:
                reasons.add("stylesheet")
        if tag == "use":
            href = attributes.get("href", "")
            target = definitions.get(href[1:]) if href.startswith("#") else None
            if target is None or target.tag.rsplit("}", 1)[-1] not in simple_shapes:
                reasons.add("use")
            else:
                referenced_chars += sum(map(len, target.attrib.values()))
                if referenced_chars > MAX_SVG_BYTES:
                    raise ValueError("SVG vượt giới hạn mở rộng tham chiếu.")
        for name, value in props:
            if name == "href" and value and not value.startswith(("#", "data:image/png;", "data:image/jpeg;")):
                raise ValueError("SVG tham chiếu tài nguyên bên ngoài.")
            if name in complex_properties and value.lower() not in ("", "none", "normal"):
                reasons.add(name)
            if name in ("opacity", "fill-opacity", "stroke-opacity") and value not in ("1", "0", "100%", "0%"):
                try:
                    opacity = float(value.removesuffix("%")) / (100 if value.endswith("%") else 1)
                except ValueError:
                    opacity = 0.5
                if opacity not in (0, 1):
                    reasons.add(name)
            if name in ("fill", "stroke", "color"):
                hex_alpha = re.fullmatch(r"#[a-fA-F0-9]{3}([a-fA-F0-9])|#[a-fA-F0-9]{6}([a-fA-F0-9]{2})", value)
                if ((hex_alpha and int(hex_alpha[1] or hex_alpha[2], 16) not in (0, 15 if hex_alpha[1] else 255))
                        or re.match(r"(?:rgba|hsla)\(", value, re.I) or ("/" in value and "(" in value)):
                    reasons.add(f"{name}-alpha")
            for reference in re.findall(r"url\(\s*([^)]*?)\s*\)", value, re.I):
                if not reference.strip("'\"").startswith("#"):
                    raise ValueError("SVG tham chiếu tài nguyên bên ngoài.")
    return data, root, tuple(sorted(reasons))


def rasterize_svg(path, *, document=None):
    from resvg_py import svg_to_bytes

    _, root, _ = read_svg_document(Path(path)) if document is None else document
    # Keep the raster renderer at CSS 96 dpi even for physical width/height.
    unit_to_px = {"mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96, "pt": 96 / 72, "pc": 16}
    for name in ("width", "height"):
        match = re.fullmatch(r"\s*(\+?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*(mm|cm|in|pt|pc)\s*",
                             root.get(name, ""))
        if match:
            root.set(name, str(float(match[1]) * unit_to_px[match[2]]))
    # Scale on the longer side to bound the rendered canvas.
    dimensions = root.get("viewBox", "").replace(",", " ").split()
    if len(dimensions) == 4:
        width, height = map(float, dimensions[2:])
    else:
        width, height = 300, 150
    lengths = [re.fullmatch(r"(\+?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)(?:px)?", root.get(name, ""), re.I)
               for name in ("width", "height")]
    if all(lengths):
        width, height = (float(match[1]) for match in lengths)
    if not all(math.isfinite(side) and side > 0 for side in (width, height)):
        raise ValueError("Khổ SVG không hợp lệ.")
    size = {"height": 1100} if height > width else {"width": 1100}
    return svg_to_bytes(svg_string=ElementTree.tostring(root, encoding="unicode"), **size)


def decode_source(path, *, width_mm=None, raster_max_side=PREVIEW_SIDE, svg_document=None):
    """Return straight-alpha BGRA pixels and whether the source used lossy compression."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in ARTWORK_EXTENSIONS:
        raise ArtworkError("image_format", "Định dạng artwork không hỗ trợ.", file=path.name)
    if width_mm is not None and (not math.isfinite(width_mm) or not 0 < width_mm <= 400):
        raise ValueError("Chiều rộng artwork phải lớn hơn 0 và tối đa 400 mm.")
    try:
        if suffix in RASTER_FORMATS:
            data = _read_bytes(path)
            kind = _raster_format_for_data(suffix, data)
            image = read_raster(data, kind, max_side=raster_max_side)
            # VP8X is an extended container and can wrap either VP8 or VP8L.
            lossy = kind == "JPEG" or (kind == "WEBP" and _webp_is_lossy(data))
            if lossy:
                image[:, :, :3] = cv2.bilateralFilter(image[:, :, :3], 5, 18, 3)
            return image, lossy
        if suffix in (".pdf", ".ai"):
            data = _read_bytes(path)
            if not re.search(br"%PDF-[0-9]\.[0-9]", data[:1024]):
                message = "AI cần được lưu với tùy chọn PDF Compatible." if suffix == ".ai" else "Tệp không có header PDF."
                raise ArtworkError("image_format", message, file=path.name)
            return _read_pdf(data, width_mm), False
        if suffix == ".dxf":
            return _read_dxf(path, width_mm), False
        png = rasterize_svg(path, document=svg_document)
        image = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
        if image is None:
            raise ValueError("Không mở được PNG xem trước của SVG.")
        return image, False
    except ArtworkError:
        raise
    except FileNotFoundError as error:
        raise ArtworkError("image_missing", str(error), file=path.name) from error
    except ImportError as error:
        raise ArtworkError("image_unreadable", f"Thiếu thư viện đọc {suffix}: {error}", file=path.name) from error
    except Exception as error:
        # Native/Python decoder failures differ by library. Keep the existing JSON
        # error code and include the diagnostic rather than leaking a traceback.
        raise ArtworkError("image_unreadable", f"Không mở được {path.name}: {error}", file=path.name) from error


def decode_pixels(path, **options):
    """Read a source image for analysis/preview. Clean SVG planning is vector-only."""
    return decode_source(path, **options)[0]
