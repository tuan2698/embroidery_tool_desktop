"""Synthetic regressions for per-object layer ordering, JPEG-as-PNG import, and compact small details."""

import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageDraw

from artwork_import import ArtworkError, decode_source
from native_shapes import Shape, _order_objects, create_shapes, plan_as_dict
from pes_export import FABRIC_PRESETS, export_pes, inspect_pes
from stitch_engine import artwork_regions, decode_artwork, load_model, source_preview


ROOT = Path(__file__).resolve().parents[1]


def _options(path, width_mm, **overrides):
    defaults = dict(
        image=Path(path),
        width_mm=float(width_mm),
        background="auto",
        colors=None,
        min_area_mm2=0.24,
        stitch="auto",
        fill_angle=None,
        plan=True,
        plan_for_pes=True,
        app="pe-design",
        seam_overlap_mm=0.45,
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def _export_cotton(shapes, pes_path):
    cotton = FABRIC_PRESETS["Cotton"]
    export_pes(
        shapes,
        pes_path,
        require_stitches=True,
        fabric_profile=cotton,
    )
    info = inspect_pes(pes_path)
    assert info["zero_len_stitches"] == 0
    assert info["max_stitch_mm"] <= 6.8
    return info


def _color_distance(hex_a, hex_b):
    a = tuple(int(hex_a[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(hex_b[i:i + 2], 16) for i in (1, 3, 5))
    return max(abs(x - y) for x, y in zip(a, b))


def _find_matching_color(colors, target_hex, tol=16):
    matches = [c for c in colors if _color_distance(c, target_hex) <= tol]
    return matches[0] if matches else None


def _draw_envelope_with_outline(path):
    """Synthetic flat artwork: pink envelope fill bordered by brown outline + brown solid feet."""
    img = Image.new("RGBA", (600, 600), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pink = (253, 194, 201, 255)   # #FDC2C9
    brown = (95, 52, 31, 255)     # #5F341F
    cream = (248, 240, 224, 255)  # #F8F0E0

    # Cream head above envelope
    draw.ellipse((140, 40, 460, 270), fill=cream, outline=brown, width=10)
    # Pink envelope body with thin brown finishing outline & fold V-line
    draw.rectangle((100, 260, 500, 510), fill=pink, outline=brown, width=10)
    draw.line((105, 265, 300, 395, 495, 265), fill=brown, width=9)
    # Two solid brown feet below/beside envelope
    draw.ellipse((150, 515, 235, 575), fill=brown)
    draw.ellipse((365, 515, 450, 575), fill=brown)
    img.save(path)


def _draw_mutual_aba_artwork(path):
    """Synthetic artwork requiring same-color A->B->A: fill A bordered by B, and fill B bordered by A."""
    img = Image.new("RGBA", (640, 360), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    color_a = (40, 75, 145, 255)   # #284B91
    color_b = (225, 145, 65, 255)  # #E19141

    # Left panel: Fill A with thin finishing border B
    draw.rectangle((40, 40, 290, 310), fill=color_a, outline=color_b, width=10)
    # Right panel (separated by transparent gap): Fill B with thin finishing border A
    draw.rectangle((350, 40, 600, 310), fill=color_b, outline=color_a, width=10)
    img.save(path)


def _draw_compound_hole_with_border(path):
    """Synthetic compound fill with real transparent circular hole + outer & inner border."""
    img = Image.new("RGBA", (500, 500), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    teal = (36, 158, 142, 255)     # #249E8E
    dark = (32, 34, 42, 255)       # #20222A

    draw.rectangle((50, 50, 450, 450), fill=teal, outline=dark, width=12)
    # Cut true transparent hole in center with dark inner border ring
    draw.ellipse((165, 165, 335, 335), fill=dark)
    draw.ellipse((180, 180, 320, 320), fill=(0, 0, 0, 0))
    img.save(path)


def _draw_independent_nearby_borders(path):
    """Fill B bordered by A on lower panel, plus an independent nearby A border above it (no contact)."""
    img = Image.new("RGBA", (500, 540), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    fill_b = (238, 178, 192, 255)  # #EEB2C0
    border_a = (74, 48, 36, 255)   # #4A3024

    # Upper independent thin border frame of color A (no fill inside, separated from lower panel)
    draw.rectangle((100, 40, 400, 170), outline=border_a, width=10)
    # Lower panel: Fill B with touching finishing border of color A
    draw.rectangle((70, 230, 430, 490), fill=fill_b, outline=border_a, width=10)
    img.save(path)


class LayerOrderAndImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = load_model(ROOT / "models" / "loai-mui.json.gz")

    def setUp(self):
        sandbox = TemporaryDirectory(prefix="mau-theu-phase-c-order-")
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)

    def test_fill_sews_before_intersecting_border_across_small_and_control_widths(self):
        artwork = self.root / "envelope_outline.png"
        _draw_envelope_with_outline(artwork)

        for width_mm in (15, 18, 20, 25, 40, 80):
            with self.subTest(width_mm=width_mm):
                shapes, plan = create_shapes(_options(artwork, width_mm), self.model)
                pes_path = self.root / f"envelope_{width_mm}mm.pes"
                info = _export_cotton(shapes, pes_path)

                pink_hex = _find_matching_color(info["color_blocks"], "#FDC2C9")
                brown_hex = _find_matching_color(info["color_blocks"], "#5F341F")
                self.assertIsNotNone(pink_hex, f"Missing pink fill at {width_mm}mm: {info['color_blocks']}")
                self.assertIsNotNone(brown_hex, f"Missing brown outline at {width_mm}mm: {info['color_blocks']}")

                # Last pink fill block must finish before the last brown finishing-border block.
                last_pink_idx = max(i for i, c in enumerate(info["color_blocks"]) if c == pink_hex)
                last_brown_idx = max(i for i, c in enumerate(info["color_blocks"]) if c == brown_hex)
                self.assertLess(
                    last_pink_idx,
                    last_brown_idx,
                    f"At {width_mm}mm pink fill ({last_pink_idx}) was sewn after brown border ({last_brown_idx}): {info['color_blocks']}",
                )
                # Verify schema v1 plan dict compatibility.
                wire = plan_as_dict(shapes, plan)
                self.assertEqual(1, wire["schema_version"])
                self.assertEqual(len(shapes), len(wire["shapes"]))

    def test_mutual_fill_border_cycle_emits_same_color_a_b_a_in_plan_and_pes(self):
        artwork = self.root / "mutual_aba.png"
        _draw_mutual_aba_artwork(artwork)

        for width_mm in (20, 40):
            with self.subTest(width_mm=width_mm):
                shapes, _ = create_shapes(_options(artwork, width_mm), self.model)
                pes_path = self.root / f"mutual_aba_{width_mm}mm.pes"
                info = _export_cotton(shapes, pes_path)

                color_a = _find_matching_color(info["color_blocks"], "#284B91")
                color_b = _find_matching_color(info["color_blocks"], "#E19141")
                self.assertIsNotNone(color_a)
                self.assertIsNotNone(color_b)
                # Mutual fill->border requires A->B->A (or B->A->B), >= 3 color blocks in readback PES.
                self.assertGreaterEqual(
                    len(info["color_blocks"]),
                    3,
                    f"Expected A->B->A split at {width_mm}mm, got {info['color_blocks']}",
                )
                # Every fill must appear before the border of the opposite color in planned shapes.
                fill_positions = {}
                border_positions = {}
                for idx, s in enumerate(shapes):
                    is_outline = bool(s.needle_path) or s.stitch == "RUN"
                    if is_outline:
                        border_positions.setdefault(s.color, []).append(idx)
                    else:
                        fill_positions.setdefault(s.color, []).append(idx)
                self.assertTrue(fill_positions.get(color_a) and fill_positions.get(color_b))
                self.assertTrue(border_positions.get(color_a) and border_positions.get(color_b))
                self.assertLess(max(fill_positions[color_a]), min(border_positions[color_b]))
                self.assertLess(max(fill_positions[color_b]), min(border_positions[color_a]))

    def test_compound_shape_with_hole_keeps_zero_hole_penetration_and_border_last(self):
        artwork = self.root / "compound_hole.png"
        _draw_compound_hole_with_border(artwork)

        shapes, _ = create_shapes(_options(artwork, 40), self.model)
        pes_path = self.root / "compound_hole.pes"
        info = _export_cotton(shapes, pes_path)

        teal = _find_matching_color(info["color_blocks"], "#249E8E")
        dark = _find_matching_color(info["color_blocks"], "#20222A")
        self.assertIsNotNone(teal)
        self.assertIsNotNone(dark)
        self.assertLess(info["color_blocks"].index(teal), max(i for i, c in enumerate(info["color_blocks"]) if c == dark))

        # Check center of the transparent circular hole (radius ~7.0 mm at 40 mm width, safe inner radius 4.0 mm) has 0 stitches.
        hole_hits = 0
        for _, (x0, y0), (x1, y1) in info["segments"]:
            mx, my = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
            if math.hypot(mx, my) < 4.0:
                hole_hits += 1
        self.assertEqual(0, hole_hits, "Stitches penetrated the transparent compound hole.")

    def test_independent_nearby_same_color_border_stays_acyclic_and_unsplit(self):
        artwork = self.root / "independent_nearby.png"
        _draw_independent_nearby_borders(artwork)

        shapes, _ = create_shapes(_options(artwork, 25), self.model)
        pes_path = self.root / "independent_nearby.pes"
        info = _export_cotton(shapes, pes_path)

        fill_b = _find_matching_color(info["color_blocks"], "#EEB2C0")
        border_a = _find_matching_color(info["color_blocks"], "#4A3024")
        self.assertIsNotNone(fill_b)
        self.assertIsNotNone(border_a)
        # No mutual dependency -> should stay 2 contiguous blocks: fill_b first, then both border_a paths together.
        self.assertEqual([fill_b, border_a], info["color_blocks"])

        # Directly verify unit-level scheduler: independent border of A is not constrained by B when acyclic.
        batches = _order_objects(
            uids=[0, 1, 2],
            item_color={0: "#EEB2C0", 1: "#4A3024", 2: "#4A3024"},
            item_tier={0: 0, 1: 3, 2: 3},
            color_priority_fn=lambda c: (0 if c == "#EEB2C0" else 3, c),
            before_edges={0: {2}, 1: set(), 2: set()},
        )
        self.assertEqual([("#EEB2C0", [0]), ("#4A3024", [1, 2])], batches)

    def test_explicitly_reordered_user_plan_is_preserved_through_pes_export(self):
        # User intentionally places color #112233, then #AA3344, then #112233 again.
        s1 = Shape(1, "TATAMI", "#112233", ((-10.0, -5.0), (-2.0, -5.0), (-2.0, 5.0), (-10.0, 5.0)), (), 0.0)
        s2 = Shape(2, "TATAMI", "#AA3344", ((2.0, -5.0), (10.0, -5.0), (10.0, 5.0), (2.0, 5.0)), (), 0.0)
        s3 = Shape(3, "RUN", "#112233", ((2.0, -5.0), (10.0, -5.0), (10.0, 5.0), (2.0, 5.0), (2.0, -5.0)), (), 0.0)
        pes_path = self.root / "user_order.pes"
        info = _export_cotton([s1, s2, s3], pes_path)
        self.assertEqual(["#112233", "#AA3344", "#112233"], info["color_blocks"])

    def test_compact_round_cheek_promoted_from_run_uses_solid_satin_not_centerline_strip(self):
        # Construct a flat face with a compact circular pink cheek (~3.2 mm diameter at 60 mm width)
        # and mock classify to return RUN so we explicitly test line 836 promotion.
        artwork = self.root / "round_cheek.png"
        img = Image.new("RGBA", (600, 600), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse((40, 40, 560, 560), fill=(248, 240, 224, 255))
        draw.ellipse((180, 310, 214, 344), fill=(244, 152, 168, 255))
        img.save(artwork)

        def force_run_on_cheek(model, features):
            area = features[0]
            return ("RUN", 0.9) if area < 20.0 else ("TATAMI", 0.95)

        with patch("native_shapes.classify", side_effect=force_run_on_cheek):
            shapes, _ = create_shapes(_options(artwork, 60), self.model)
        cheek_shapes = [s for s in shapes if _color_distance(s.color, "#F498A8") <= 12]
        self.assertTrue(cheek_shapes, "Expected pink cheek shape in plan.")
        self.assertTrue(all(s.stitch == "SATIN" for s in cheek_shapes))
        self.assertTrue(all(not s.needle_path for s in cheek_shapes),
                        "Compact round cheek must use full-coverage polygon SATIN, not skeleton needle_path.")

    def test_jpeg_named_as_png_decodes_with_exif_icc_denoise_and_rejects_bad_inputs(self):
        # 1. Genuine PNG skips lossy bilateral filter and keeps straight alpha.
        genuine_png = self.root / "Ảnh thật.png"
        png_img = Image.new("RGBA", (48, 36), (25, 110, 210, 180))
        png_img.save(genuine_png)
        with patch("artwork_import.cv2.bilateralFilter", side_effect=AssertionError("PNG must not run lossy filter")):
            pixels, lossy = decode_source(genuine_png)
        self.assertFalse(lossy)
        self.assertEqual(pixels.shape, (36, 48, 4))
        self.assertEqual(int(pixels[10, 10, 3]), 180)

        # 2. Valid JPEG bytes saved with .png suffix (Vietnamese Unicode path + EXIF orientation 6 + ICC profile).
        jpeg_as_png = self.root / "Ảnh dê phong thư 2.png"
        src = Image.new("RGB", (80, 48), "#F4F6FA")
        draw = ImageDraw.Draw(src)
        draw.rectangle((0, 0, 24, 16), fill="#D42117")
        draw.rectangle((56, 32, 79, 47), fill="#0861BD")
        exif = Image.Exif()
        exif[274] = 6  # Rotate 90 CW -> (48, 80) -> shape (80, 48, 4)
        srgb = ImageCms.createProfile("sRGB")
        src.save(jpeg_as_png, format="JPEG", quality=85, exif=exif, icc_profile=ImageCms.ImageCmsProfile(srgb).tobytes())

        with patch("artwork_import.cv2.bilateralFilter", wraps=cv2.bilateralFilter) as denoise:
            decoded, lossy = decode_source(jpeg_as_png)
        self.assertTrue(lossy)
        denoise.assert_called_once()
        self.assertEqual(decoded.shape, (80, 48, 4))
        # Red top-left before 90CW rotation lands at top-right after EXIF transpose.
        self.assertGreater(int(decoded[6, -6, 2]), 180)
        self.assertGreater(int(decoded[-6, 6, 0]), 140)
        preview = source_preview(jpeg_as_png)
        self.assertEqual(set(preview), {"png", "frame"})
        canonical_jpeg = jpeg_as_png.with_suffix(".jpg")
        canonical_jpeg.write_bytes(jpeg_as_png.read_bytes())
        with patch("native_shapes.smooth_fill_seams", side_effect=AssertionError("JPEG used PNG seam smoothing")):
            aliased_shapes, _ = create_shapes(_options(jpeg_as_png, 40), self.model)
            canonical_shapes, _ = create_shapes(_options(canonical_jpeg, 40), self.model)
        self.assertEqual(canonical_shapes, aliased_shapes)

        # 3. Malformed JPEG-as-PNG, bad PNG, unrelated WEBP-as-PNG, oversize, and unsupported suffix all fail cleanly.
        truncated_jpg_png = self.root / "truncated.png"
        truncated_jpg_png.write_bytes(b"\xff\xd8\xff\xe0corrupt-jpeg-payload")
        with self.assertRaises(ArtworkError) as caught:
            decode_artwork(truncated_jpg_png)
        self.assertEqual("image_unreadable", caught.exception.code)

        webp_as_png = self.root / "webp_disguised.png"
        Image.new("RGB", (24, 24), "#22AA44").save(webp_as_png, format="WEBP")
        with self.assertRaises(ArtworkError) as caught:
            decode_artwork(webp_as_png)
        self.assertEqual("image_unreadable", caught.exception.code)

        with patch("artwork_import.MAX_FILE_BYTES", 64):
            with self.assertRaises(ArtworkError) as caught:
                decode_artwork(jpeg_as_png)
            self.assertEqual("image_unreadable", caught.exception.code)

        unsupported = self.root / "vector.eps"
        unsupported.write_bytes(b"%!PS-Adobe-3.0 EPSF-3.0")
        with self.assertRaises(ArtworkError) as caught:
            decode_artwork(unsupported)
        self.assertEqual("image_format", caught.exception.code)

    def test_targeted_compact_high_contrast_detail_protection_keeps_eye_but_filters_noise_and_stray_speck(self):
        # 360x360 canvas at 18 mm -> scale = 0.05 mm/px (20 px/mm).
        # 10x10 circular eye -> area ~78 px = 0.195 mm^2 (0.12 <= area < 0.24 mm^2), width = 0.50 mm, high contrast.
        # 10x10 low-contrast smudge on cream face -> contrast < 75 -> must remain filtered.
        # 10x10 dark stray speck outside in transparent background -> not surrounded by fg -> must remain filtered.
        artwork = self.root / "small_eye_and_noise.png"
        img = Image.new("RGBA", (360, 360), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse((20, 20, 340, 340), fill=(246, 238, 224, 255))    # Light cream face
        draw.ellipse((115, 140, 124, 149), fill=(25, 22, 20, 255))     # High-contrast dark eye (~0.19 mm^2)
        draw.ellipse((225, 140, 234, 149), fill=(228, 220, 206, 255))  # Low-contrast smudge (~0.19 mm^2)
        draw.rectangle((4, 348, 11, 355), fill=(25, 22, 20, 255))      # Isolated dark stray mark (~0.17 mm^2) outside face
        img.save(artwork)

        _, regions, _, _ = artwork_regions(_options(artwork, 18))
        dark_regions = [
            r for r in regions
            if max(abs(r["bgr"][2] - 25), abs(r["bgr"][1] - 22), abs(r["bgr"][0] - 20)) <= 20
        ]
        # Exactly the enclosed dark eye should survive; the isolated exterior stray mark must NOT be recovered.
        self.assertEqual(1, len(dark_regions), f"Expected only the enclosed eye, got boxes={[r['box'] for r in dark_regions]}")
        ex, ey, ew, eh = dark_regions[0]["box"]
        self.assertTrue(90 <= ex <= 150 and 115 <= ey <= 175, f"Unexpected dark region box: {dark_regions[0]['box']}")

    def test_curved_satin_fill_is_not_finishing_border_and_convex_oval_cheek_fills_solid(self):
        # Part A: Curved C-arc satin fill (curved_route needle_path) touching a solid fill + outer dark border.
        # Curved satin is a FILL, not a finishing border, so it must sew before the dark outline and not split blocks.
        curved_art = self.root / "curved_fill_and_border.png"
        img = Image.new("RGBA", (600, 600), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        cream = (248, 240, 224, 255)   # #F8F0E0
        amber = (218, 148, 86, 255)    # #DA9456 (curved C-arc fill)
        dark = (88, 48, 28, 255)       # #58301C (outer finishing outline)

        draw.ellipse((110, 110, 490, 490), fill=cream, outline=dark, width=12)
        # Draw a thick concave C-arc (~20 px wide, ~140 px arc -> ~2.7 mm wide, ~18 mm long at 80 mm)
        draw.arc((165, 165, 435, 435), start=200, end=340, fill=amber, width=22)
        img.save(curved_art)

        shapes, _ = create_shapes(_options(curved_art, 80), self.model)
        pes_path = self.root / "curved_fill_and_border.pes"
        info = _export_cotton(shapes, pes_path)

        amber_shapes = [s for s in shapes if _color_distance(s.color, "#DA9456") <= 12]
        self.assertTrue(amber_shapes, "Expected curved amber satin fill.")
        self.assertTrue(any(s.needle_path for s in amber_shapes),
                        "Concave curved ribbon must still use medial-axis curved_route.")
        # No unnecessary block splits: each present color appears once, and dark outline sews last.
        self.assertEqual(len(info["color_blocks"]), len(set(info["color_blocks"])),
                         f"Curved satin fill should not split color blocks: {info['color_blocks']}")
        dark_hex = _find_matching_color(info["color_blocks"], "#58301C")
        amber_hex = _find_matching_color(info["color_blocks"], "#DA9456")
        self.assertIsNotNone(dark_hex)
        self.assertIsNotNone(amber_hex)
        self.assertLess(info["color_blocks"].index(amber_hex), info["color_blocks"].index(dark_hex))

        # Part B: Convex oval cheek (~8.4 x 4.5 mm at 80 mm width) must NOT collapse to a 1-line curved_route.
        oval_art = self.root / "convex_oval_cheek.png"
        img2 = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
        draw2 = ImageDraw.Draw(img2)
        draw2.ellipse((20, 20, 380, 380), fill=(250, 240, 224, 255))
        # At 80 mm / 360 px = 0.222 mm/px, 38x20 px oval -> ~8.4 mm x 4.4 mm convex cheek.
        draw2.ellipse((110, 190, 148, 210), fill=(244, 173, 159, 255))
        draw2.ellipse((252, 190, 290, 210), fill=(244, 173, 159, 255))
        img2.save(oval_art)

        shapes2, _ = create_shapes(_options(oval_art, 80), self.model)
        pes_path2 = self.root / "convex_oval_cheek.pes"
        info2 = _export_cotton(shapes2, pes_path2)

        cheek_shapes = [s for s in shapes2 if _color_distance(s.color, "#F4AD9F") <= 12]
        self.assertEqual(2, len(cheek_shapes), f"Expected 2 convex oval cheeks, got {len(cheek_shapes)}")
        self.assertTrue(all(not s.needle_path for s in cheek_shapes),
                        "Convex oval cheeks must use wall-to-wall polygon fill, not 1-line curved_route.")
        # Confirm PES readback actually fills the oval height (>= 3.0 mm span in Y, not a collapsed 0.2 mm line).
        cheek_hex = cheek_shapes[0].color
        cheek_ys = [
            y for col, (_, y0), (_, y1) in info2["segments"]
            if col == cheek_hex for y in (y0, y1)
        ]
        self.assertGreaterEqual(max(cheek_ys) - min(cheek_ys), 3.0,
                                "Oval cheek PES stitches collapsed instead of filling wall-to-wall.")

    def test_compact_highlights_and_perforated_face_preserve_batch_ranks_and_clean_tatami(self):
        # Synthetic face with eye holes + compact cream eye-highlight dots inside dark eyes,
        # abutting a smaller pink lower panel, all framed by a thin dark brown finishing outline.
        artwork = self.root / "perforated_face_and_highlights.png"
        img = Image.new("RGBA", (540, 540), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        cream = (246, 236, 224, 255)   # #F6ECE0 (largest fill, has eye holes + compact highlight dots)
        pink = (248, 192, 200, 255)    # #F8C0C8 (smaller adjacent fill)
        brown = (92, 52, 30, 255)      # #5C341E (dark eyes + thin finishing outline)

        # Cream head (large) + pink lower envelope panel (smaller), both with thin dark outline
        draw.ellipse((60, 40, 480, 320), fill=cream, outline=brown, width=10)
        draw.rectangle((100, 305, 440, 495), fill=pink, outline=brown, width=10)
        # Two dark eyes inside the cream face, each containing a compact high-density cream highlight dot
        draw.ellipse((150, 145, 210, 205), fill=brown)
        draw.ellipse((166, 156, 180, 170), fill=cream)
        draw.ellipse((330, 145, 390, 205), fill=brown)
        draw.ellipse((346, 156, 360, 170), fill=cream)
        img.save(artwork)

        for width_mm in (18, 80):
            with self.subTest(width_mm=width_mm):
                shapes, _ = create_shapes(_options(artwork, width_mm), self.model)
                pes_path = self.root / f"perforated_face_{width_mm}mm.pes"
                info = _export_cotton(shapes, pes_path)

                cream_hex = _find_matching_color(info["color_blocks"], "#F6ECE0")
                pink_hex = _find_matching_color(info["color_blocks"], "#F8C0C8")
                brown_hex = _find_matching_color(info["color_blocks"], "#5C341E")
                self.assertIsNotNone(cream_hex)
                self.assertIsNotNone(pink_hex)
                self.assertIsNotNone(brown_hex)

                # Compact eye highlights must NOT split cream into multiple blocks or invert fill ranks.
                self.assertEqual(1, info["color_blocks"].count(cream_hex),
                                 f"At {width_mm}mm cream face split unexpectedly: {info['color_blocks']}")
                self.assertEqual(1, info["color_blocks"].count(pink_hex),
                                 f"At {width_mm}mm pink fill split unexpectedly: {info['color_blocks']}")
                # Both perforated cream face and pink fill must sew BEFORE the dark finishing outline.
                last_brown = max(i for i, c in enumerate(info["color_blocks"]) if c == brown_hex)
                self.assertLess(info["color_blocks"].index(cream_hex), last_brown,
                                f"At {width_mm}mm perforated cream face sewed after brown outline: {info['color_blocks']}")
                self.assertLess(info["color_blocks"].index(pink_hex), last_brown,
                                f"At {width_mm}mm pink fill sewed after brown outline: {info['color_blocks']}")
                # At 80 mm, larger cream fill keeps earlier batch rank than smaller pink fill (no rank pinch).
                if width_mm == 80:
                    self.assertLess(info["color_blocks"].index(cream_hex), info["color_blocks"].index(pink_hex),
                                    f"At 80mm cream face rank swapped behind smaller pink fill: {info['color_blocks']}")


if __name__ == "__main__":
    unittest.main()
