"""Phase C artwork fixtures generated from an original flat, asymmetric logo."""

import base64
import io
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageDraw
import pyembroidery

from artwork_import import ArtworkError, read_svg_document
from native_shapes import create_shapes, plan_as_dict
from pes_export import FABRIC_PRESETS, export_pes, inspect_pes
from stitch_engine import artwork_regions, decode_artwork, load_model, source_preview
from svg_geometry import hausdorff_distance_rings


ROOT = Path(__file__).resolve().parents[1]
BLUE, RED, INK = "#175CA1", "#D12E28", "#211F26"
LOGO_SVG = f"""<svg xmlns="http://www.w3.org/2000/svg" width="48mm" height="32mm" viewBox="0 0 48 32">
<g transform="translate(4,2)">
  <path d="M0 8H22V27H0Z M6.8 17a4.2 4.2 0 1 0 8.4 0a4.2 4.2 0 1 0 -8.4 0Z"
        fill="{RED}" fill-rule="evenodd"/>
  <rect x="22" y="8" width="18" height="19" fill="{BLUE}"/>
  <path d="M0.4 2.5H35" fill="none" stroke="{INK}" stroke-width=".55" stroke-linecap="round"/>
</g></svg>"""


def _logo_png():
    pixel_per_mm = 16
    canvas = Image.new("RGBA", (48 * pixel_per_mm, 32 * pixel_per_mm))
    draw = ImageDraw.Draw(canvas)

    def box(x1, y1, x2, y2):
        return tuple(round(value * pixel_per_mm) for value in (x1, y1, x2, y2))

    draw.rectangle(box(4, 10, 26, 29), fill=RED)
    draw.ellipse(box(10.8, 14.8, 19.2, 23.2), fill=(0, 0, 0, 0))
    draw.rectangle(box(26, 10, 44, 29), fill=BLUE)
    draw.rounded_rectangle(box(4.125, 4.225, 39.275, 4.775), radius=4, fill=INK)
    return canvas


def _pdf_bytes(stream, width=48, height=32):
    """Build a minimal, real vector PDF with a cross-reference table."""
    pt = 72 / 25.4
    content = f"q {pt} 0 0 {-pt} 0 {height * pt} cm\n{stream}\nQ".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width * pt} {height * pt}] /Contents 4 0 R >>".encode(),
        f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream",
    ]
    output = bytearray(b"%PDF-1.7\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(output)


def _pdf_color(value, channel="rg"):
    return " ".join(f"{int(value[i:i + 2], 16) / 255:.7f}" for i in (1, 3, 5)) + f" {channel}"


def _logo_pdf():
    return _pdf_bytes(f"""{_pdf_color(RED)}
4 10 22 19 re
19.2 19 m 19.2 21.3196 17.3196 23.2 15 23.2 c
12.6804 23.2 10.8 21.3196 10.8 19 c
10.8 16.6804 12.6804 14.8 15 14.8 c
17.3196 14.8 19.2 16.6804 19.2 19 c h f*
{_pdf_color(BLUE)}
26 10 18 19 re f
{_pdf_color(INK, "RG")}
1 J .55 w 4.4 4.5 m 39 4.5 l S""")


def _options(path, **changes):
    options = dict(image=path, width_mm=40.0, background="auto", colors=None,
                   min_area_mm2=0.12, stitch="auto", fill_angle=None,
                   plan=True, plan_for_pes=True, app="pe-design", seam_overlap_mm=0.45)
    return SimpleNamespace(**(options | changes))


def _assert_pes_grid(segments):
    endpoints = np.asarray([(first, last) for _, first, last in segments], dtype=np.float64)
    np.testing.assert_allclose(endpoints * 10, np.rint(endpoints * 10), atol=1e-8, rtol=0)


def _segment_point_distance(a, b, point):
    ax, ay = a
    bx, by = b
    px, py = point
    dx, dy = bx - ax, by - ay
    sq = dx * dx + dy * dy
    t = 0.0 if sq == 0.0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / sq))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _pes_untrimmed_jumps(pes_path):
    """Return any JUMP travel segments that occur without a preceding TRIM/COLOR_CHANGE."""
    pattern = pyembroidery.read(str(pes_path))
    jumps = []
    prev_stitch = None
    for x, y, raw in pattern.stitches:
        cmd = raw & pyembroidery.COMMAND_MASK
        pt = (x / 10.0, y / 10.0)
        if cmd in (pyembroidery.COLOR_CHANGE, pyembroidery.NEEDLE_SET, pyembroidery.STOP, pyembroidery.TRIM):
            prev_stitch = None
        elif cmd == pyembroidery.JUMP:
            if prev_stitch is not None:
                jumps.append((prev_stitch, pt))
            prev_stitch = pt
        elif cmd == pyembroidery.STITCH:
            prev_stitch = pt
    return jumps


def _analytic_circle_hole_stats(segments, pes_path, center, radius):
    """Measure exact analytic minimum distance to a circular hole (stitches and untrimmed JUMPs)."""
    _assert_pes_grid(segments)
    min_stitch_dist = min(_segment_point_distance(a, b, center) for _, a, b in segments)
    jumps = _pes_untrimmed_jumps(pes_path)
    min_jump_dist = min((_segment_point_distance(a, b, center) for a, b in jumps), default=math.inf)
    return min_stitch_dist, min_jump_dist, len(jumps)


def _analytic_circle_hausdorff(ring, center, radius):
    """Exact Hausdorff distance between a closed polygonal ring and an analytic circle."""
    pts = np.asarray(ring, dtype=np.float64)
    closed = np.vstack([pts, pts[0]]) if not np.allclose(pts[0], pts[-1]) else pts
    a, b = closed[:-1], closed[1:]
    # Max outward excursion occurs at vertices; max inward excursion occurs at segment closest point to center.
    vertex_err = float(np.max(np.abs(np.hypot(a[:, 0] - center[0], a[:, 1] - center[1]) - radius)))
    seg_min_dists = np.asarray([_segment_point_distance(tuple(p), tuple(q), center) for p, q in zip(a, b)])
    chord_err = float(np.max(np.abs(seg_min_dists - radius)))
    # Check dense analytic circle points back to ring segments for complete coverage.
    angles = np.linspace(0.0, 2.0 * math.pi, 720, endpoint=False)
    circle_ring = [(center[0] + radius * math.cos(t), center[1] + radius * math.sin(t)) for t in angles]
    return max(vertex_err, chord_err, hausdorff_distance_rings(ring, circle_ring))


def _strict_box_hole_leak(segments, box_bounds):
    """Exact analytic length of stitch segments strictly inside an axis-aligned rectangle."""
    _assert_pes_grid(segments)
    x1, y1, x2, y2 = box_bounds
    eps = 1e-9
    total = 0.0
    for _, (ax, ay), (bx, by) in segments:
        dx, dy = bx - ax, by - ay
        t0, t1 = 0.0, 1.0
        for p, q in ((-dx, ax - x1), (dx, x2 - ax), (-dy, ay - y1), (dy, y2 - ay)):
            if abs(p) <= 1e-15:
                if q <= eps:
                    t1 = -1.0
                    break
            else:
                r = q / p
                if p < 0:
                    if r > t1:
                        t1 = -1.0
                        break
                    if r > t0:
                        t0 = r
                else:
                    if r < t0:
                        t1 = -1.0
                        break
                    if r < t1:
                        t1 = r
        if t1 > t0 + 1e-12:
            mx = ax + 0.5 * (t0 + t1) * dx
            my = ay + 0.5 * (t0 + t1) * dy
            if x1 + eps < mx < x2 - eps and y1 + eps < my < y2 - eps:
                total += (t1 - t0) * math.hypot(dx, dy)
    return total


class ArtworkImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.directory = Path(temporary.name)
        cls.model = load_model(ROOT / "models" / "loai-mui.json.gz")
        transparent = _logo_png()
        opaque = Image.new("RGB", transparent.size, "white")
        opaque.paste(transparent, mask=transparent.getchannel("A"))
        transparent.save(cls.fixture("png"))
        transparent.save(cls.fixture("webp"), quality=75)
        opaque.save(cls.fixture("jpg"), quality=75)
        opaque.save(cls.fixture("bmp"))
        cls.fixture("svg").write_text(LOGO_SVG, encoding="utf-8")
        cls.fixture("pdf").write_bytes(_logo_pdf())

    @classmethod
    def fixture(cls, suffix):
        return cls.directory / f"Biểu trưng lệch góc.{suffix}"

    def test_logo_raster_pdf_and_svg_six_formats_consistency(self):
        reference, plan_png = create_shapes(_options(self.fixture("png")), self.model)
        self.assertEqual(len({shape.color for shape in reference}), 3)
        for suffix in ("png", "jpg", "webp", "bmp", "pdf", "svg"):
            with self.subTest(suffix=suffix):
                if suffix == "svg":
                    with patch("artwork_import.rasterize_svg", side_effect=AssertionError("clean SVG traced")):
                        shapes, plan = create_shapes(_options(self.fixture(suffix)), self.model)
                else:
                    shapes, plan = create_shapes(_options(self.fixture(suffix)), self.model)
                self.assertLessEqual(abs(plan["colors"] - plan_png["colors"]), 1)
                self.assertLessEqual(abs(plan["height_mm"] - 24.775), 0.25)
                self.assertEqual(plan["width_mm"], 40.0)
                shape_colors = {shape.color for shape in shapes}
                self.assertGreaterEqual(len(shape_colors), 2)
                for expected in (RED, BLUE):
                    expected_rgb = bytes.fromhex(expected[1:])
                    self.assertLessEqual(min(max(abs(a - b) for a, b in zip(expected_rgb, bytes.fromhex(color[1:])))
                                             for color in shape_colors), 8)
        _, regions, _, _ = artwork_regions(_options(self.fixture("jpg")))
        self.assertLessEqual(len(regions), 50)

    def test_exif_transpose_asymmetric_corner_and_jpeg_alias_unicode(self):
        image = Image.new("RGB", (64, 40), "#EEF6FA")
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 19, 10), fill="#D42117")
        draw.rectangle((54, 24, 63, 39), fill="#0861BD")
        exif = Image.Exif()
        exif[274] = 6
        path = self.fixture("JPEG")
        image.save(path, quality=92, exif=exif)
        decoded = decode_artwork(path)
        self.assertEqual(decoded.shape, (64, 40, 4))
        self.assertGreater(int(decoded[5, -5, 2]), 190)
        self.assertGreater(int(decoded[-5, 5, 0]), 150)
        preview = source_preview(path)
        image = Image.open(io.BytesIO(base64.b64decode(preview["png"])))
        self.assertEqual(image.size, (40, 64))
        self.assertEqual(set(preview), {"png", "frame"})

    def test_lossless_webp_preserves_alpha_and_skips_lossy_filter(self):
        path = self.directory / "Trong suốt.webp"
        image = Image.new("RGBA", (8, 8), (28, 137, 223, 93))
        image.save(path, lossless=True)
        with patch("artwork_import.cv2.bilateralFilter", side_effect=AssertionError("lossless")):
            np.testing.assert_array_equal(decode_artwork(path)[3, 4], [223, 137, 28, 93])
        with patch("artwork_import.cv2.bilateralFilter", wraps=cv2.bilateralFilter) as filter_color:
            lossy = decode_artwork(self.fixture("webp"))
        filter_color.assert_called_once()
        np.testing.assert_array_equal(lossy[:, :, 3], np.asarray(_logo_png())[:, :, 3])

    def test_tiff_cmyk_and_icc_conversion_and_srgb_alpha(self):
        path = self.fixture("TIFF")
        Image.new("CMYK", (20, 20), (0, 255, 255, 0)).save(path)
        np.testing.assert_array_equal(decode_artwork(path)[0, 0], [0, 0, 255, 255])

        srgb, lab = ImageCms.createProfile("sRGB"), ImageCms.createProfile("LAB")
        image = Image.new("RGB", (20, 20), (132, 67, 183))
        converted = ImageCms.profileToProfile(image, srgb, lab, outputMode="LAB")
        path = self.fixture("tif")
        converted.save(path, icc_profile=ImageCms.ImageCmsProfile(lab).tobytes())
        np.testing.assert_allclose(decode_artwork(path)[0, 0], [183, 67, 132, 255], atol=3)

        path = self.directory / "Alpha có ICC.png"
        image.putalpha(119)
        image.save(path, icc_profile=ImageCms.ImageCmsProfile(srgb).tobytes())
        np.testing.assert_array_equal(decode_artwork(path)[0, 0], [183, 67, 132, 119])

    def test_gif_frame_zero_and_dxf_units_and_hatch_hole(self):
        import ezdxf

        path = self.fixture("gif")
        frame = Image.new("P", (60, 40))
        frame.putpalette([0, 0, 0, 25, 55, 225] + [0] * (768 - 6))
        ImageDraw.Draw(frame).rectangle((3, 9, 30, 26), fill=1)
        frame.save(path, save_all=True, append_images=[Image.new("RGB", frame.size, "red")],
                   duration=80, transparency=0, disposal=2)
        decoded = decode_artwork(path)
        np.testing.assert_array_equal(decoded[13, 10], [225, 55, 25, 255])
        self.assertEqual(decoded[-1, -1, 3], 0)

        path = self.fixture("dxf")
        doc = ezdxf.new(units=ezdxf.units.IN)
        hatch = doc.modelspace().add_hatch(color=1)
        hatch.paths.add_polyline_path([(0, 0), (2, 0), (2, 1), (0, 1)], is_closed=True)
        hatch.paths.add_polyline_path([(0.6, 0.3), (1.4, 0.3), (1.4, 0.7), (0.6, 0.7)], is_closed=True)
        doc.saveas(path)
        decoded = decode_artwork(path)
        self.assertGreaterEqual(decoded.shape[1], 800)
        self.assertEqual(decoded[decoded.shape[0] // 2, decoded.shape[1] // 2, 3], 0)
        _, plan = create_shapes(_options(path), self.model)
        self.assertAlmostEqual(plan["height_mm"], 20.0, delta=0.2)
        self.assertNotIn("ezdxf.addons.drawing", sys.modules)
        self.assertNotIn("fitz", sys.modules)

    def test_pdfium_ai_adaptive_density_and_structured_errors(self):
        ai = self.fixture("ai")
        ai.write_bytes(_logo_pdf())
        pdf = decode_artwork(self.fixture("pdf"), width_mm=40)
        np.testing.assert_array_equal(decode_artwork(ai, width_mm=40), pdf)
        _, _, width, _ = cv2.boundingRect((pdf[:, :, 3] >= 128).astype(np.uint8))
        self.assertGreaterEqual(width / 40, 12)
        self.assertLessEqual(width / 40, 16.05)
        for name, content, code in (("illustrator.ai", b"%!PS-Adobe-3.0", "image_format"),
                                    ("broken.pdf", b"%PDF-1.7\ncorrupt", "image_unreadable"),
                                    ("not-png.png", b"bad image", "image_unreadable"),
                                    ("incompatible.svg", b"<svg><path", "image_unreadable")):
            path = self.directory / name
            path.write_bytes(content)
            with self.subTest(name=name), self.assertRaises(ArtworkError) as caught:
                source_preview(path)
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(caught.exception.parameters["file"], path.name)
        with self.assertRaises(ArtworkError) as caught:
            decode_artwork(self.directory / "Thiếu.png")
        self.assertEqual(caught.exception.code, "image_missing")
        with self.assertRaises(ArtworkError) as caught:
            decode_artwork(self.directory / "Không hỗ trợ.ps")
        self.assertEqual(caught.exception.code, "image_format")
        with patch("artwork_import.MAX_RENDER_PIXELS", 100_000):
            with self.assertRaisesRegex(ArtworkError, "12 px/mm"):
                decode_artwork(ai, width_mm=80)

    def test_complex_svg_falls_back_to_rasterizer_while_clean_svg_traps_rasterizer(self):
        path = self.directory / "Gradient.svg"
        path.write_text("""<svg xmlns="http://www.w3.org/2000/svg" width="30" height="20">
        <defs><linearGradient id="p"><stop stop-color="red"/>
        <stop offset="1" stop-color="blue"/></linearGradient></defs>
        <rect width="30" height="20" fill="url(#p)"/></svg>""", encoding="utf-8")
        self.assertIn("linearGradient", read_svg_document(path)[2])
        with patch.dict(os.environ, {"MAUTHEU_DEV_SVG_GEOS": ""}):
            self.assertTrue(source_preview(path)["png"])
            shapes, _ = create_shapes(_options(path, background="keep"), self.model)
            self.assertGreaterEqual(len(shapes), 1)
            with (patch("artwork_import.rasterize_svg", side_effect=AssertionError("clean SVG traced")),
                  patch("resvg_py.svg_to_bytes", side_effect=AssertionError("clean SVG rasterized"))):
                clean_shapes, clean_plan = create_shapes(_options(self.fixture("svg")), self.model)
                self.assertTrue(source_preview(self.fixture("svg"))["png"])
            self.assertEqual(clean_plan["colors"], 3)
            self.assertEqual(len(clean_shapes), 3)
        self.assertNotIn("shapely", sys.modules)

    def test_clean_svg_normal_entry_point_without_rasterizer_and_pes_qa(self):
        with (patch.dict(os.environ, {"MAUTHEU_DEV_SVG_GEOS": ""}),
              patch("artwork_import.rasterize_svg", side_effect=AssertionError("clean SVG traced")),
              patch("resvg_py.svg_to_bytes", side_effect=AssertionError("clean SVG rasterized"))):
            shapes, plan = create_shapes(_options(self.fixture("svg"), fill_angle=0), self.model)
            self.assertTrue(source_preview(self.fixture("svg"))["png"])
        self.assertNotIn("shapely", sys.modules)
        plan = json.loads(json.dumps(plan_as_dict(shapes, plan), ensure_ascii=False))
        self.assertEqual(plan["schema_version"], 1)
        self.assertEqual(plan["image"], self.fixture("svg").name)
        self.assertEqual(plan["colors"], 3)
        self.assertAlmostEqual(plan["height_mm"], 24.775, delta=0.01)
        self.assertEqual({shape.color for shape in shapes}, {RED, BLUE, INK})
        self.assertEqual(next(shape for shape in shapes if shape.color == INK).stitch, "RUN")
        red, blue = (next(shape for shape in shapes if shape.color == color) for color in (RED, BLUE))
        self.assertEqual(len(red.holes), 1)
        hole_center = (-9.0, 19.0 - (29.0 + 4.225) / 2.0)
        hole_radius = 4.2
        self.assertLessEqual(_analytic_circle_hausdorff(red.holes[0], hole_center, hole_radius), 0.08)
        self.assertGreaterEqual(max(x for x, _ in red.outline) - min(x for x, _ in blue.outline), 0.40)
        for fabric, preset in FABRIC_PRESETS.items():
            with self.subTest(fabric=fabric):
                output = self.directory / f"Logo-{fabric}.pes"
                export_pes(shapes, output, fabric_profile=preset)
                info = inspect_pes(output)
                self.assertEqual(info["trims"], info["color_changes"])
                self.assertEqual(info["zero_len_stitches"], 0)
                self.assertLessEqual(info["max_stitch_mm"], 6.8)
                min_stitch_d, min_jump_d, untrimmed_jumps = _analytic_circle_hole_stats(
                    info["segments"], output, hole_center, hole_radius
                )
                self.assertEqual(untrimmed_jumps, 0)
                self.assertGreater(min_stitch_d, hole_radius)
                self.assertGreater(min_jump_d, hole_radius)
                blue_segments = [(a, b) for color, a, b in info["segments"] if color == BLUE]
                red_segments = [(a, b) for color, a, b in info["segments"] if color == RED]
                self.assertGreaterEqual(max(x for pair in red_segments for x, _ in pair)
                                        - min(x for pair in blue_segments for x, _ in pair), 0.40)
                rows = []
                for index, (a, b) in enumerate(blue_segments):
                    if a[1] == b[1] and abs(a[0] - b[0]) >= 1.5 and (not rows or rows[-1][1] != a[1]):
                        rows.append((index, a[1]))
                deltas = np.diff(np.asarray(rows)[:, 1])
                starts = 1 + np.flatnonzero((deltas < 0.2) | (deltas > 0.6))
                cover = max(np.split(np.asarray(rows), starts), key=len)
                self.assertGreater(len(cover), 43)
                self.assertAlmostEqual(np.diff(cover[:, 1]).mean(), preset.tatami_spacing_mm, delta=0.02)
                underlay = np.asarray(blue_segments[:int(cover[0, 0])])
                angle = np.deg2rad(preset.underlay_angle_offset_deg)
                direction = np.array([np.cos(angle), np.sin(angle)])
                normal = np.array([-direction[1], direction[0]])
                steps = underlay[:, 1] - underlay[:, 0]
                aligned = (abs(steps @ normal) <= 0.15) & (abs(steps @ direction) >= 1.0)
                lattice = np.sort(underlay[aligned].mean(axis=1) @ normal)
                gaps = np.diff(lattice)
                gaps = gaps[gaps > 0.15]
                self.assertGreaterEqual(len(gaps), 2)
                self.assertLessEqual(max(gaps), preset.underlay_row_spacing_mm + 0.15)

    def test_svg_fixture_full_original_hole_at_rotated_angles(self):
        path = ROOT / "winforms" / "tests" / "MauTheu.Tests" / "fixtures" / "vi_du.svg"
        # The original hole is [110,115]–[270,185] in a design with a 340 px
        # painted width and center [190,117]. Use that source rectangle, not
        # any inset core or the enlarged PES planning ring.
        x1, y1, x2, y2 = (np.array([110, 115, 270, 185]) - [190, 117, 190, 117]) * 80 / 340
        original_box = (float(x1), float(y1), float(x2), float(y2))
        original_ring = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
        output = self.directory / "Mẫu-lỗ-grid.pes"
        for angle in (0.0, 45.0, 90.0, 135.0):
            with patch("artwork_import.rasterize_svg", side_effect=AssertionError("clean SVG traced")):
                shapes, _ = create_shapes(_options(path, width_mm=80, fill_angle=angle), self.model)
            ring = next(shape.holes[0] for shape in shapes if shape.holes)
            self.assertLessEqual(hausdorff_distance_rings(ring, original_ring), 0.08)
            for fabric, profile in FABRIC_PRESETS.items():
                with self.subTest(angle=angle, fabric=fabric):
                    export_pes(shapes, output, fabric_profile=profile)
                    info = inspect_pes(output)
                    self.assertEqual(_strict_box_hole_leak(info["segments"], original_box), 0.0)
                    self.assertEqual(info["trims"], info["color_changes"])

    def test_svg_stroke_transform_z_order_caps_joins_miter_and_winding(self):
        from artwork_svg import read_svg_layers, visible_svg_layers

        template = """<svg xmlns="http://www.w3.org/2000/svg" width="40mm" height="30mm" viewBox="0 0 40 30">
          <g transform="translate(1 1)"><path fill="#ff0000" fill-rule="{rule}" d="M1 1h16v16H1Z M5 5h8v8H5Z"/></g>
          <path transform="translate(18 10) scale(2 3)" d="M1 1h7" fill="none" stroke="green"
            stroke-width="1" stroke-linecap="round"/>
          <rect x="25" y="11" width="3" height="4" fill="blue"/>
        </svg>"""
        path = self.directory / "Winding.svg"
        for rule, has_hole in (("evenodd", True), ("nonzero", False)):
            path.write_text(template.format(rule=rule), encoding="utf-8")
            svg = read_svg_layers(path)
            np.testing.assert_allclose(svg.viewport_mm, (40.0, 30.0), atol=1e-4)
            first, stroke, top = svg.layers
            self.assertEqual(not first.geometry.covers_point(10, 10), has_hole)
            np.testing.assert_allclose(stroke.geometry.bounds, (19, 11.5, 35, 14.5), atol=0.02)
            self.assertAlmostEqual(stroke.centerline.length, 14, places=4)
            visible = visible_svg_layers(svg)
            self.assertEqual(visible[1].geometry.intersection(top.geometry).area, 0)
            self.assertAlmostEqual(visible[1].centerline.length, 11, places=4)
            self.assertEqual(len(visible[1].centerline.lines), 2)

        # Verify stroke caps (butt/round/square), joins (miter/round/bevel), miterlimit clipping,
        # and negative-determinant reflection transform winding.
        caps_path = self.directory / "CapsJoinsMiter.svg"
        caps_path.write_text("""<svg xmlns="http://www.w3.org/2000/svg" width="60mm" height="40mm" viewBox="0 0 60 40">
          <path d="M5 5H15" fill="none" stroke="#111111" stroke-width="2" stroke-linecap="butt"/>
          <path d="M5 10H15" fill="none" stroke="#222222" stroke-width="2" stroke-linecap="round"/>
          <path d="M5 15H15" fill="none" stroke="#333333" stroke-width="2" stroke-linecap="square"/>
          <path d="M25 10L35 10L27 12" fill="none" stroke="#444444" stroke-width="2" stroke-linejoin="miter" stroke-miterlimit="10"/>
          <path d="M25 20L35 20L27 22" fill="none" stroke="#555555" stroke-width="2" stroke-linejoin="miter" stroke-miterlimit="2"/>
          <path d="M25 30L35 30L27 32" fill="none" stroke="#666666" stroke-width="2" stroke-linejoin="bevel"/>
          <path d="M25 35L35 35L27 37" fill="none" stroke="#777777" stroke-width="2" stroke-linejoin="round"/>
          <path transform="translate(58 0) scale(-1 1)" d="M0 2H8V10H0Z M2 4H6V8H2Z" fill="#888888" fill-rule="evenodd"/>
        </svg>""", encoding="utf-8")
        caps_svg = read_svg_layers(caps_path)
        butt, rnd, sq, miter_wide, miter_clip, bevel, j_round, reflected = caps_svg.layers
        np.testing.assert_allclose(butt.geometry.bounds, (5.0, 4.0, 15.0, 6.0), atol=0.02)
        np.testing.assert_allclose(rnd.geometry.bounds, (4.0, 9.0, 16.0, 11.0), atol=0.02)
        np.testing.assert_allclose(sq.geometry.bounds, (4.0, 14.0, 16.0, 16.0), atol=0.02)
        self.assertGreater(sq.geometry.area, rnd.geometry.area)
        self.assertGreater(rnd.geometry.area, butt.geometry.area)
        self.assertGreater(miter_wide.geometry.bounds[2], miter_clip.geometry.bounds[2] + 5.0)
        np.testing.assert_allclose(miter_clip.geometry.bounds[2], bevel.geometry.bounds[2], atol=0.05)
        self.assertGreater(j_round.geometry.bounds[2], bevel.geometry.bounds[2] + 0.5)
        self.assertTrue(reflected.geometry.covers_point(51.0, 3.0))
        self.assertFalse(reflected.geometry.covers_point(54.0, 6.0))

    def test_svg_compound_island_self_intersection_zero_length_caps_and_pe_split(self):
        from artwork_svg import read_svg_layers

        edge_path = self.directory / "CompoundAndZeroLen.svg"
        edge_path.write_text("""<svg xmlns="http://www.w3.org/2000/svg" width="50mm" height="30mm" viewBox="0 0 50 30">
          <path fill="#aa1122" fill-rule="evenodd"
            d="M2 2H22V22H2Z M5 5H19V19H5Z M9 9H15V15H9Z"/>
          <path fill="#118844" fill-rule="evenodd"
            d="M26 2H36V12H26Z M31 2H41V12H31Z"/>
          <path fill="#1144aa" fill-rule="nonzero"
            d="M26 16H36V26H26Z M31 16H41V26H31Z"/>
          <path d="M45 5Z" fill="none" stroke="#222222" stroke-width="2" stroke-linecap="round"/>
          <path d="M45 12Z" fill="none" stroke="#333333" stroke-width="2" stroke-linecap="square"/>
          <path d="M45 19Z" fill="none" stroke="#444444" stroke-width="2" stroke-linecap="butt"/>
        </svg>""", encoding="utf-8")
        svg = read_svg_layers(edge_path)
        # Butt cap on zero-length path produces no area, leaving 5 painted layers.
        self.assertEqual(len(svg.layers), 5)
        island, eo_overlap, nz_overlap, dot_round, dot_square = svg.layers
        # Outer ring covered, moat hole empty, inner island covered.
        self.assertTrue(island.geometry.covers_point(3.5, 12.0))
        self.assertFalse(island.geometry.covers_point(7.0, 12.0))
        self.assertTrue(island.geometry.covers_point(12.0, 12.0))
        self.assertEqual(len(island.geometry.polygons), 2)
        # Overlapping same-direction squares: evenodd punches overlap out, nonzero keeps it.
        self.assertFalse(eo_overlap.geometry.covers_point(33.5, 7.0))
        self.assertTrue(nz_overlap.geometry.covers_point(33.5, 21.0))
        self.assertAlmostEqual(dot_round.geometry.area, math.pi, delta=0.05)
        self.assertAlmostEqual(dot_square.geometry.area, 4.0, delta=0.05)

        # PE-DESIGN GUI planning (plan_for_pes=False) splits holes into hole-free pieces.
        vi_du = ROOT / "winforms" / "tests" / "MauTheu.Tests" / "fixtures" / "vi_du.svg"
        with patch("artwork_import.rasterize_svg", side_effect=AssertionError("clean SVG traced")):
            shapes, _ = create_shapes(_options(vi_du, width_mm=80, plan_for_pes=False, app="pe-design"), self.model)
        green = [shape for shape in shapes if shape.color == "#10744B"]
        self.assertGreaterEqual(len(green), 2)
        self.assertTrue(all(len(shape.holes) == 0 for shape in green))

    def test_svg_basic_styles_and_local_use_keep_curve_precision_after_background_crop(self):
        path = self.directory / "Biểu trưng trên nền lớn.svg"
        path.write_text("""<svg xmlns="http://www.w3.org/2000/svg" width="200mm" height="200mm"
            viewBox="0 0 200 200">
          <style>.logo {fill:#d12e28; fill-rule:evenodd}</style>
          <defs><path id="logo" d="M0 0H2V2H0Z M.5 1a.5 .5 0 1 0 1 0a.5 .5 0 1 0 -1 0Z"/></defs>
          <rect width="200" height="200" fill="white"/>
          <use href="#logo" class="logo" x="101" y="102"/>
        </svg>""", encoding="utf-8")
        self.assertEqual(read_svg_document(path)[2], ())
        with patch("artwork_import.rasterize_svg", side_effect=AssertionError("clean SVG traced")):
            shapes, plan = create_shapes(_options(path), self.model)
        self.assertEqual((plan["width_mm"], plan["height_mm"], plan["colors"]), (40, 40, 1))
        self.assertEqual(shapes[0].color, RED)
        self.assertLessEqual(_analytic_circle_hausdorff(shapes[0].holes[0], (0.0, 0.0), 10.0), 0.08)

    def test_unicode_cli_plan_shape_and_error_contract(self):
        env = {k: v for k, v in os.environ.items() if k != "MAUTHEU_DEV_SVG_GEOS"}
        result = subprocess.run(
            [sys.executable, "-X", "utf8", str(ROOT / "ve_theu.py"), str(self.fixture("svg")),
             "--app", "pe-design", "--plan", "--plan-for-pes", "--width-mm", "40", "--json-errors"],
            env=env, capture_output=True, text=True, check=True,
        )
        plan = json.loads(result.stdout)
        self.assertEqual((plan["schema_version"], plan["image"], plan["colors"]),
                         (1, self.fixture("svg").name, 3))
        result = subprocess.run(
            [sys.executable, "-X", "utf8", str(ROOT / "ve_theu.py"), str(self.directory / "Vắng.ai"),
             "--source-preview", "--json-errors"], capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout), {"code": "image_missing", "parameters": {"file": "Vắng.ai"}})


if __name__ == "__main__":
    unittest.main()
