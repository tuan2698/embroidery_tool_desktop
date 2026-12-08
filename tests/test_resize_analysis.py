from argparse import Namespace
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from native_shapes import create_shapes, plan_as_dict
from pes_export import inspect_pes
from stitch_engine import artwork_regions, compact_color_map, decode_artwork, visible_pixels


ROOT = Path(__file__).resolve().parents[1]
TEST_MODEL = {"classes": ["RUN", "SATIN", "TATAMI"], "trees": [[[0, 100, 1, 2], [1, 0, 0], [0, 0, 1]]]}


def options(image, width_mm, app="pe-design", *, plan_for_pes=True):
    return Namespace(image=image, width_mm=width_mm, app=app, min_area_mm2=0.24, background="auto",
                     colors=None, stitch="auto", fill_angle=None, plan=True, plan_for_pes=plan_for_pes)


class ResizeAnalysisTests(unittest.TestCase):
    def test_compact_jpeg_keeps_blurred_ink_and_enclosed_highlights(self):
        image = np.full((180, 220, 3), 255, dtype=np.uint8)
        cv2.rectangle(image, (10, 10), (210, 170), (188, 218, 250), -1)
        for x in (70, 145):
            cv2.circle(image, (x, 70), 17, (12, 10, 10), -1, cv2.LINE_AA)
            cv2.circle(image, (x + 1, 70), 3, (254, 254, 254), -1, cv2.LINE_AA)
        cv2.line(image, (96, 117), (124, 114), (75, 75, 75), 2, cv2.LINE_AA)
        image[103:126, 90:134] = cv2.GaussianBlur(image[103:126, 90:134], (3, 3), 0.65)
        cv2.circle(image, (56, 119), 1, (254, 254, 254), -1)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "compressed-illustration.jpg"
            self.assertTrue(cv2.imwrite(str(path), image, [cv2.IMWRITE_JPEG_QUALITY, 63]))
            pixels = decode_artwork(path)

        pixels[:, :, 3] = np.where(visible_pixels(pixels, "auto"), 255, 0)
        labels = compact_color_map(pixels, 3, background_color=np.array([255, 255, 255]))
        skin = labels[90, 110]
        ink = labels[60, 70]
        highlight = labels[70, 71]
        self.assertEqual(-1, labels[0, 0])
        self.assertEqual(3, len({skin, ink, highlight}))
        self.assertEqual(highlight, labels[70, 146])
        self.assertEqual(skin, labels[119, 56])
        self.assertGreaterEqual(np.count_nonzero(labels[113:119, 96:125] == ink), 16)

    def test_smaller_width_does_not_hide_texture_from_cleanup(self):
        pixels = np.zeros((400, 620, 4), dtype=np.uint8)
        pixels[20:380, 20:600] = (70, 150, 220, 255)
        for y in range(52, 372, 24):
            for x in range(42, 582, 32):
                pixels[y:y + 5, x:x + 5] = (150, 60, 70, 255)
        with TemporaryDirectory() as directory:
            image = Path(directory) / "texture.png"
            self.assertTrue(cv2.imwrite(str(image), pixels))
            for width in (25, 80, 120):
                with self.subTest(width=width), patch("stitch_engine.compact_color_map", wraps=compact_color_map) as compact:
                    _, regions, _, simplified = artwork_regions(options(image, width))
                    compact.assert_called_once()
                    self.assertTrue(simplified)
                    self.assertGreater(max(region["features"][0] for region in regions), 0.40 * width ** 2)

    def test_enlargement_ignores_pinholes_while_keeping_real_holes(self):
        pixels = np.zeros((240, 240, 4), dtype=np.uint8)
        pixels[16:224, 16:224] = (200, 235, 190, 255)
        # Real cutout hole (12x12 px).
        pixels[108:120, 108:120] = (0, 0, 0, 0)
        # Scattered 1x1 and 1x2 raster pinholes that exceed 0.20 mm^2 at 120 mm (scale=0.58 mm/px).
        for i in range(10):
            pixels[32 + i * 16, 40 + (i % 3) * 18] = (0, 0, 0, 0)
            pixels[36 + i * 16, 170:172] = (0, 0, 0, 0)
        with TemporaryDirectory() as directory:
            image = Path(directory) / "pinholes.png"
            self.assertTrue(cv2.imwrite(str(image), pixels))
            for app in ("wilcom", "pe-design"):
                for plan_for_pes in (True, False):
                    with self.subTest(app=app, plan_for_pes=plan_for_pes):
                        shapes, _ = create_shapes(options(image, 120, app, plan_for_pes=plan_for_pes), TEST_MODEL)
                        if app == "pe-design" and not plan_for_pes:
                            self.assertEqual(2, len(shapes))
                            self.assertTrue(all(not s.holes for s in shapes))
                        else:
                            self.assertEqual(1, len(shapes))
                            self.assertEqual(1, len(shapes[0].holes))

    def test_small_width_keeps_long_thin_strokes_as_run_and_compact_eye_filled(self):
        pixels = np.zeros((500, 500, 4), dtype=np.uint8)
        cv2.rectangle(pixels, (20, 20), (480, 480), (220, 240, 250, 255), -1)
        # Long thin horizontal dark stroke (0.4 mm wide, 20 mm long at 60 mm).
        cv2.line(pixels, (60, 380), (380, 380), (25, 35, 55, 255), 3)
        # Compact dark eye with a tiny white highlight (at 25 mm: wide ~0.9 mm, typical ~0.3 mm).
        cv2.circle(pixels, (180, 180), 28, (25, 35, 55, 255), -1)
        cv2.circle(pixels, (188, 172), 11, (255, 255, 255, 255), -1)
        with TemporaryDirectory() as directory:
            image = Path(directory) / "eye_and_line.png"
            self.assertTrue(cv2.imwrite(str(image), pixels))
            shapes_25, _ = create_shapes(options(image, 25, "pe-design", plan_for_pes=True), TEST_MODEL)
            dark_25 = [s for s in shapes_25 if int(s.color[1:3], 16) < 80]
            self.assertTrue(any(s.stitch == "RUN" for s in dark_25))
            self.assertTrue(any(s.stitch != "RUN" for s in dark_25))

            shapes_60, _ = create_shapes(options(image, 60, "pe-design", plan_for_pes=True), TEST_MODEL)
            dark_60 = [s for s in shapes_60 if int(s.color[1:3], 16) < 80]
            self.assertTrue(any(s.stitch == "RUN" for s in dark_60))
            self.assertTrue(any(s.stitch != "RUN" for s in dark_60))

    def test_small_pes_fills_a_ribbon_with_wide_sections(self):
        pixels = np.zeros((430, 540, 4), dtype=np.uint8)
        cv2.ellipse(pixels, (270, 214), (230, 175), 0, 0, 360, (170, 210, 235, 255), -1)
        ribbon = (50, 90, 150, 255)
        cv2.line(pixels, (95, 257), (445, 257), ribbon, 13)
        for x in (167, 370):
            cv2.circle(pixels, (x, 257), 21, ribbon, -1)
        cv2.line(pixels, (330, 130), (390, 130), (19, 32, 49, 255), 3)

        with TemporaryDirectory() as directory:
            image = Path(directory) / "ribbon.png"
            self.assertTrue(cv2.imwrite(str(image), pixels))
            args = options(image, 25)
            shapes, plan = create_shapes(args, TEST_MODEL)
            self.assertTrue(all(s.stitch == "RUN" for s in shapes if s.color == "#312013"))
            ribbon_shapes = [s for s in shapes if s.color == "#965A32"]
            self.assertTrue(ribbon_shapes)
            self.assertTrue(all(s.stitch == "SATIN" for s in ribbon_shapes))

            request = plan_as_dict(shapes, plan) | {"target": "pe-design", "tatami_row_spacing_mm": 0.40}
            destination = image.with_suffix(".pes")
            subprocess.run([sys.executable, "-B", str(ROOT / "approved_drawing.py"), "--app", "pe-design",
                            "--export-pes", str(destination)], input=json.dumps(request) + "\n",
                           text=True, capture_output=True, check=True, timeout=30)
            stitches = inspect_pes(destination)
            ribbon_y = [point[1] for color, a, b in stitches["segments"] if color == "#965A32" for point in (a, b)]
            self.assertGreater(max(ribbon_y) - min(ribbon_y), 1.5)

    def test_legacy_pe_plan_splits_holes_while_plan_for_pes_preserves_holes(self):
        pixels = np.zeros((320, 320, 4), dtype=np.uint8)
        cv2.circle(pixels, (160, 160), 130, (90, 160, 120, 255), -1)
        cv2.circle(pixels, (160, 160), 40, (0, 0, 0, 0), -1)
        with TemporaryDirectory() as directory:
            image = Path(directory) / "ring.png"
            self.assertTrue(cv2.imwrite(str(image), pixels))
            legacy_out = subprocess.run(
                [sys.executable, "-B", str(ROOT / "ve_theu.py"), str(image),
                 "--app", "pe-design", "--width-mm", "80", "--stitch", "TATAMI", "--plan"],
                text=True, capture_output=True, check=True, timeout=30)
            legacy_plan = json.loads(legacy_out.stdout)
            self.assertEqual(2, len(legacy_plan["shapes"]))
            self.assertTrue(all(not s["holes"] for s in legacy_plan["shapes"]))

            pes_out = subprocess.run(
                [sys.executable, "-B", str(ROOT / "ve_theu.py"), str(image),
                 "--app", "pe-design", "--width-mm", "80", "--stitch", "TATAMI", "--plan", "--plan-for-pes"],
                text=True, capture_output=True, check=True, timeout=30)
            pes_plan = json.loads(pes_out.stdout)
            self.assertEqual(1, len(pes_plan["shapes"]))
            self.assertEqual(1, len(pes_plan["shapes"][0]["holes"]))

    def test_compact_color_map_preserves_thin_antialiased_dark_facial_strokes_without_speckles(self):
        # 280x220 pastel motif with >150 texture speckles (forcing compact_color_map),
        # a thick dark outer ring (dark tone in palette), two anti-aliased 1.5-2px interior
        # dark facial marks, and isolated 1-2px dark noise speckles that must stay suppressed.
        pixels = np.zeros((220, 280, 4), dtype=np.uint8)
        cv2.ellipse(pixels, (140, 110), (118, 90), 0, 0, 360, (240, 220, 232, 255), -1)
        # High-frequency contrasting speckles (>150 components) that force compact_color_map.
        for y in range(44, 176, 8):
            for x in range(48, 232, 10):
                pixels[y:y + 2, x:x + 2] = (170, 145, 210, 255)
        cv2.ellipse(pixels, (140, 110), (118, 90), 0, 0, 360, (28, 24, 58, 255), 5, cv2.LINE_AA)
        # Two intentional anti-aliased ~1.5-2 px facial marks (closed eyelash + small Y-mouth).
        cv2.ellipse(pixels, (104, 102), (16, 8), 0, 15, 165, (24, 22, 54, 255), 2, cv2.LINE_AA)
        cv2.line(pixels, (134, 120), (140, 127), (24, 22, 54, 255), 2, cv2.LINE_AA)
        cv2.line(pixels, (146, 120), (140, 127), (24, 22, 54, 255), 2, cv2.LINE_AA)
        cv2.line(pixels, (140, 127), (140, 136), (24, 22, 54, 255), 2, cv2.LINE_AA)
        # Isolated 1x1 and 1x2 dark noise speckles inside the face that must NOT be restored.
        for sx, sy in ((80, 72), (195, 76), (175, 148), (92, 152)):
            pixels[sy, sx:sx + 2] = (24, 22, 54, 255)

        with TemporaryDirectory() as directory:
            image = Path(directory) / "facial_strokes.png"
            self.assertTrue(cv2.imwrite(str(image), pixels))
            color_map = compact_color_map(pixels, 12)
            self.assertIsNotNone(color_map)
            # Only 2 colors (pastel fill + dark outline/facial marks), no extra palette drift.
            self.assertEqual(2, len(np.unique(color_map[color_map >= 0])))
            dark_label = int(color_map[20, 140])
            # Both facial marks survive in compact_color_map; isolated 1x2 speckles are erased.
            self.assertGreater(int(np.count_nonzero(color_map[102:114, 86:122] == dark_label)), 15)
            self.assertGreater(int(np.count_nonzero(color_map[118:138, 132:149] == dark_label)), 15)
            for sx, sy in ((80, 72), (195, 76), (175, 148), (92, 152)):
                self.assertNotEqual(dark_label, int(color_map[sy, sx]))

            # Verify compact_color_map runs end-to-end and reopened PES covers the restored facial marks.
            for width in (40, 80):
                with self.subTest(width=width), patch("stitch_engine.compact_color_map", wraps=compact_color_map) as compact:
                    shapes, summary = create_shapes(options(image, width, "pe-design", plan_for_pes=True), TEST_MODEL)
                    compact.assert_called_once()
                    self.assertEqual(2, summary["colors"])
                    review = plan_as_dict(shapes, summary) | {"target": "pe-design"}
                    dest = image.with_name(f"facial_{width}.pes")
                    result = subprocess.run(
                        [sys.executable, "-B", str(ROOT / "approved_drawing.py"), "--app", "pe-design",
                         "--export-pes", str(dest)], input=json.dumps(review) + "\n", text=True,
                        capture_output=True, check=True, timeout=30)
                    self.assertEqual("completed", json.loads(result.stdout)["stage"])
                    stitches = inspect_pes(dest)
                    self.assertEqual(0, stitches["zero_len_stitches"])
                    self.assertAlmostEqual(width, stitches["width_mm"], delta=1.0)
                    # Check dark stitches exist in the mouth region near design center-bottom.
                    scale = width / 241.0
                    mouth_y_lo, mouth_y_hi = (116 - 110) * scale, (140 - 110) * scale
                    mouth_x_lo, mouth_x_hi = (130 - 140) * scale, (150 - 140) * scale
                    dark_mouth_segs = [
                        seg for seg in stitches["segments"]
                        if int(seg[0][1:3], 16) < 90
                        and mouth_x_lo <= 0.5 * (seg[1][0] + seg[2][0]) <= mouth_x_hi
                        and mouth_y_lo <= 0.5 * (seg[1][1] + seg[2][1]) <= mouth_y_hi
                    ]
                    self.assertTrue(dark_mouth_segs, f"Missing dark mouth stitches in reopened PES at {width} mm")

    def test_dark_matte_removed_background_does_not_mint_false_exterior_outline(self):
        # Light-edged motif antialiased against a dark opaque matte background (12, 12, 16),
        # with >150 interior texture speckles forcing compact_color_map, plus a legitimate
        # dark eye and thin 2 px interior mouth.
        hi = np.full((520, 520, 3), (12, 12, 16), dtype=np.uint8)
        cv2.circle(hi, (260, 260), 200, (240, 242, 248), -1, cv2.LINE_AA)
        dark_matte = cv2.resize(hi, (260, 260), interpolation=cv2.INTER_AREA)
        edge_band = np.zeros((260, 260), dtype=np.uint8)
        cv2.circle(edge_band, (130, 130), 100, 1, 4)
        blurred = cv2.GaussianBlur(dark_matte, (5, 5), 1.3)
        dark_matte[edge_band > 0] = blurred[edge_band > 0]
        for y in range(56, 204, 8):
            for x in range(56, 204, 8):
                if (x - 130) ** 2 + (y - 130) ** 2 < 78 ** 2:
                    dark_matte[y:y + 2, x:x + 2] = (140, 180, 225)
        cv2.circle(dark_matte, (105, 115), 14, (20, 20, 24), -1, cv2.LINE_AA)
        cv2.line(dark_matte, (118, 148), (146, 148), (20, 20, 24), 2, cv2.LINE_AA)

        # Transparent PNG with a legitimate thin 2 px dark exterior border + interior marks.
        alpha_im = np.zeros((260, 260, 4), dtype=np.uint8)
        cv2.circle(alpha_im, (130, 130), 100, (240, 242, 248, 255), -1, cv2.LINE_AA)
        for y in range(56, 204, 8):
            for x in range(56, 204, 8):
                if (x - 130) ** 2 + (y - 130) ** 2 < 78 ** 2:
                    alpha_im[y:y + 2, x:x + 2] = (140, 180, 225, 255)
        cv2.circle(alpha_im, (130, 130), 99, (20, 20, 24, 255), 2, cv2.LINE_AA)
        cv2.circle(alpha_im, (105, 115), 14, (20, 20, 24, 255), -1, cv2.LINE_AA)
        cv2.line(alpha_im, (118, 148), (146, 148), (20, 20, 24, 255), 2, cv2.LINE_AA)

        # Dark-matte PNG with a legitimate distinct dark silhouette border.
        hi_sil = hi.copy()
        cv2.circle(hi_sil, (260, 260), 196, (90, 28, 18), 10, cv2.LINE_AA)
        sil_im = cv2.resize(hi_sil, (260, 260), interpolation=cv2.INTER_AREA)
        sil_blur = cv2.GaussianBlur(sil_im, (5, 5), 1.3)
        sil_im[edge_band > 0] = sil_blur[edge_band > 0]
        for y in range(56, 204, 8):
            for x in range(56, 204, 8):
                if (x - 130) ** 2 + (y - 130) ** 2 < 78 ** 2:
                    sil_im[y:y + 2, x:x + 2] = (140, 180, 225)
        cv2.circle(sil_im, (105, 115), 14, (20, 20, 24), -1, cv2.LINE_AA)
        cv2.line(sil_im, (118, 148), (146, 148), (20, 20, 24), 2, cv2.LINE_AA)

        def shape_span(shape):
            xs = [pt[0] for pt in shape.outline]
            ys = [pt[1] for pt in shape.outline]
            return max(max(xs) - min(xs), max(ys) - min(ys))

        with TemporaryDirectory() as directory:
            matte_path = Path(directory) / "dark_matte.png"
            alpha_path = Path(directory) / "alpha_border.png"
            sil_path = Path(directory) / "dark_silhouette.png"
            self.assertTrue(cv2.imwrite(str(matte_path), dark_matte))
            self.assertTrue(cv2.imwrite(str(alpha_path), alpha_im))
            self.assertTrue(cv2.imwrite(str(sil_path), sil_im))

            # 1) Dark matte with auto background removal: no false exterior dark outline,
            #    while both interior dark eye and 2 px mouth survive.
            with patch("stitch_engine.compact_color_map", wraps=compact_color_map) as compact:
                shapes, summary = create_shapes(options(matte_path, 80, "pe-design", plan_for_pes=True), TEST_MODEL)
                compact.assert_called_once()
            self.assertEqual(2, summary["colors"])
            dark = [s for s in shapes if int(s.color[1:3], 16) < 80]
            self.assertEqual(2, len(dark))
            self.assertTrue(all(shape_span(s) < 20.0 for s in dark),
                            f"Spurious exterior dark outline minted: {[shape_span(s) for s in dark]}")

            # 2) Same dark-matte PNG with explicit --background keep: background & thin mouth kept.
            keep_opts = options(matte_path, 80, "pe-design", plan_for_pes=True)
            keep_opts.background = "keep"
            with patch("stitch_engine.compact_color_map", wraps=compact_color_map) as compact:
                keep_shapes, _ = create_shapes(keep_opts, TEST_MODEL)
                compact.assert_called_once()
            keep_dark = [s for s in keep_shapes if int(s.color[1:3], 16) < 80]
            self.assertTrue(any(shape_span(s) > 70.0 for s in keep_dark))
            self.assertTrue(any(shape_span(s) < 15.0 for s in keep_dark))

            # 3) Transparent PNG: legitimate thin 2 px exterior dark border still preserved.
            with patch("stitch_engine.compact_color_map", wraps=compact_color_map) as compact:
                alpha_shapes, _ = create_shapes(options(alpha_path, 80, "pe-design", plan_for_pes=True), TEST_MODEL)
                compact.assert_called_once()
            alpha_dark = [s for s in alpha_shapes if int(s.color[1:3], 16) < 80]
            self.assertTrue(any(shape_span(s) > 70.0 for s in alpha_dark))

            # 4) Dark matte with legitimate distinct dark silhouette: silhouette + interior marks preserved.
            with patch("stitch_engine.compact_color_map", wraps=compact_color_map) as compact:
                sil_shapes, summary = create_shapes(options(sil_path, 80, "pe-design", plan_for_pes=True), TEST_MODEL)
                compact.assert_called_once()
            self.assertEqual(3, summary["colors"])
            sil_dark = [s for s in sil_shapes if int(s.color[1:3], 16) < 100]
            self.assertTrue(any(shape_span(s) > 70.0 for s in sil_dark))
            self.assertGreaterEqual(len(sil_dark), 3)

    def test_compact_thin_dark_stroke_recovery_excludes_interior_foreground_aa_halo(self):
        # Textured light fill adjacent to a very dark circle plus an unrelated medium-dark
        # palette square: interior AA transition pixels around the dark circle must NOT be
        # painted with the unrelated medium-dark label, while a genuine thin dark mouth eroded
        # by compact_color_map is still restored.
        img = np.zeros((280, 280, 4), dtype=np.uint8)
        cv2.circle(img, (140, 140), 120, (242, 245, 248, 255), -1)
        for y in range(44, 236, 8):
            for x in range(44, 236, 8):
                if (x - 140) ** 2 + (y - 140) ** 2 < 102 ** 2:
                    img[y:y + 2, x:x + 2] = (140, 180, 225, 255)

        dark_center = (102, 130)
        cv2.circle(img, dark_center, 34, (10, 12, 14, 255), -1)
        yy, xx = np.ogrid[:280, :280]
        dist_c = np.sqrt((xx - dark_center[0]) ** 2 + (yy - dark_center[1]) ** 2)
        ramp = (dist_c >= 33.5) & (dist_c <= 36.5)
        t = np.clip((dist_c[ramp] - 33.5) / 3.0, 0.0, 1.0)[:, None]
        img[ramp, :3] = np.round(
            (1.0 - t) * np.array([10.0, 12.0, 14.0]) + t * np.array([242.0, 245.0, 248.0])
        ).astype(np.uint8)

        # Unrelated medium-dark patch (Lab L < 120) on the right side (x > 0 in mm).
        cv2.rectangle(img, (175, 105), (225, 155), (100, 102, 104, 255), -1)
        # Genuine thin 1 px dark mouth below (eroded by compact_color_map, must be restored).
        cv2.line(img, (120, 205), (165, 205), (10, 12, 14, 255), 1)

        with TemporaryDirectory() as directory:
            path = Path(directory) / "interior_aa_halo.png"
            self.assertTrue(cv2.imwrite(str(path), img))
            with patch("stitch_engine.compact_color_map", wraps=compact_color_map) as compact:
                shapes, _ = create_shapes(options(path, 80, "pe-design", plan_for_pes=True), TEST_MODEL)
                compact.assert_called_once()

        def center_x(shape):
            xs = [pt[0] for pt in shape.outline]
            return 0.5 * (min(xs) + max(xs))

        # No medium-dark (#40..#85 luma) halo may be minted on the left around the dark circle (cx < 0).
        medium_dark = [s for s in shapes if 65 <= int(s.color[1:3], 16) <= 135]
        self.assertEqual(1, len(medium_dark),
                         f"Expected only the right-side medium-dark square, got {[(s.color, s.stitch, round(center_x(s), 1)) for s in medium_dark]}")
        self.assertGreater(center_x(medium_dark[0]), 10.0)

        # Both the very dark circle and the genuine thin dark mouth must survive.
        very_dark = [s for s in shapes if int(s.color[1:3], 16) < 45]
        self.assertEqual(2, len(very_dark))
        self.assertTrue(any(s.stitch == "RUN" for s in very_dark))
        self.assertTrue(any(s.stitch != "RUN" for s in very_dark))

    def test_small_solid_detail_and_fine_line_survive_reviewed_pes_at_two_widths(self):
        pixels = np.zeros((430, 540, 4), dtype=np.uint8)
        cv2.ellipse(pixels, (270, 214), (244, 174), 0, 0, 360, (170, 210, 235, 255), -1)
        cv2.circle(pixels, (270, 220), 46, (0, 0, 0, 0), -1)
        cv2.circle(pixels, (163, 147), 19, (18, 32, 48, 255), -1)
        cv2.line(pixels, (340, 126), (405, 126), (19, 32, 49, 255), 1)
        with TemporaryDirectory() as directory:
            image = Path(directory) / "motif.png"
            self.assertTrue(cv2.imwrite(str(image), pixels))
            for width in (25, 120):
                for app in ("wilcom", "pe-design"):
                    with self.subTest(width=width, app=app):
                        shapes, summary = create_shapes(options(image, width, app), TEST_MODEL)
                        self.assertEqual(width, summary["width_mm"])
                        self.assertAlmostEqual(width * 349 / 489, summary["height_mm"], delta=0.02)
                        self.assertTrue(any(shape.holes for shape in shapes))
                        dark = [shape for shape in shapes if int(shape.color[1:3], 16) < 60]
                        self.assertTrue(any(shape.stitch != "RUN" for shape in dark))
                        self.assertTrue(any(shape.stitch == "RUN" for shape in dark))
                        review = plan_as_dict(shapes, summary) | {"target": app, "tatami_row_spacing_mm": 0.45}
                        destination = image.with_suffix(".pes")
                        result = subprocess.run(
                            [sys.executable, "-B", str(ROOT / "approved_drawing.py"), "--app", app,
                             "--export-pes", str(destination)], input=json.dumps(review) + "\n", text=True,
                            capture_output=True, check=True, timeout=30)
                        receipt = json.loads(result.stdout)
                        self.assertEqual("completed", receipt["stage"])
                        self.assertEqual(0.45, receipt["tatami_row_spacing_mm"])
                        stitches = inspect_pes(destination)
                        self.assertAlmostEqual(width, stitches["width_mm"], delta=1.0)
                        self.assertEqual(0, stitches["zero_len_stitches"])
                        self.assertLessEqual(stitches["max_stitch_mm"], 7.0)
                        hole_center = (0, (220 - 214) * width / 489)
                        for _, start, end in stitches["segments"]:
                            midpoint = (np.array(start) + end) * 0.5
                            self.assertGreater(np.linalg.norm(midpoint - hole_center), width * 20 / 489)
