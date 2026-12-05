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
from stitch_engine import artwork_regions, compact_color_map


ROOT = Path(__file__).resolve().parents[1]
TEST_MODEL = {"classes": ["RUN", "SATIN", "TATAMI"], "trees": [[[0, 100, 1, 2], [1, 0, 0], [0, 0, 1]]]}


def options(image, width_mm, app="pe-design", *, plan_for_pes=True):
    return Namespace(image=image, width_mm=width_mm, app=app, min_area_mm2=0.24, background="auto",
                     colors=None, stitch="auto", fill_angle=None, plan=True, plan_for_pes=plan_for_pes)


class ResizeAnalysisTests(unittest.TestCase):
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
