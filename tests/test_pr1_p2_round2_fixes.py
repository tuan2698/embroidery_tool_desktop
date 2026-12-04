"""Standalone regressions for PR #1 round-2 P2 fixes (base b61ef70).

Covers:
1. pes_export.py:265 — _satin_region_blocks_mm must preserve underlay-before-cover
   orientation when chaining multi-block concave satin regions (allow_reverse=False),
   while _tatami_blocks_mm preserves bidirectional travel chaining (allow_reverse=True).
2. native_shapes.py:575-595 — both trace_loop conversions (prepared border "route" and
   promoted "letter_route") must guard against None on zero-area 1px open strokes
   (~100-135 px raster at 80 mm) and keep a legitimate RUN path across --plan and
   --export-pes under --json-errors.
"""

import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

import cv2
import numpy as np
import pyembroidery

from native_shapes import contours_of, create_shapes, satin_route, trace_loop
from pes_export import (
    _chain_blocks_inside_polygon,
    _satin_region_blocks_mm,
    _tatami_blocks_mm,
    export_pes,
    inspect_pes,
)
from stitch_engine import artwork_regions, load_model


REPO_ROOT = Path(__file__).resolve().parent.parent
VE_THEU = REPO_ROOT / "ve_theu.py"
DEFAULT_MODEL = REPO_ROOT / "models" / "loai-mui.json.gz"


def _make_concave_inverted_u_image():
    """240x240 RGBA inverted-U satin motif (2.4 mm arms at 24 mm width -> 3 monotone blocks)."""
    image = np.zeros((240, 240, 4), dtype=np.uint8)
    color = (200, 80, 40, 255)  # #2850C8
    image[30:54, 50:190] = color   # Top bridge
    image[30:200, 50:74] = color   # Left vertical arm
    image[30:200, 166:190] = color # Right vertical arm
    return image


def _make_1px_open_stroke_image(size=120, diagonal=False):
    """120-130 px RGBA raster with a normal body patch and a zero-area 1px open stroke."""
    image = np.zeros((size, size, 4), dtype=np.uint8)
    # Normal body patch near top keeps cropped width ~ size - 4 so 80 mm -> ~0.64-0.69 mm/px.
    image[4:28, 2:size - 2] = (200, 180, 60, 255)
    red = (30, 30, 210, 255)  # #D21E1E
    if diagonal:
        cv2.line(image, (14, 38), (size - 14, size - 14), red, 1, cv2.LINE_8)
    else:
        image[size - 24, 18:size - 18] = red
    return image


def _write_controlled_run_model(path):
    """Write a minimal deterministic 1-tree model that classifies small/thin regions as RUN.

    Injected ONLY via the standard `--model` CLI flag in the letter_route regression so a real
    120x120 1px open stroke deterministically enters the RUN -> letter_route promotion path
    regardless of future default-model retraining thresholds.
    """
    # Feature 0 is area_mm2: body (~300+ mm^2) -> TATAMI; 1px open stroke (~40 mm^2) -> RUN.
    payload = {
        "version": 1,
        "classes": ["RUN", "SATIN", "TATAMI"],
        "trees": [
            [
                [0, 100.0, 1, 2],
                [1.0, 0.0, 0.0],  # RUN
                [0.0, 0.0, 1.0],  # TATAMI
            ]
        ],
    }
    path.write_bytes(gzip.compress(json.dumps(payload).encode("utf-8")))


def _split_pes_stitch_runs(pes_path):
    pattern = pyembroidery.read(str(pes_path))
    runs = []
    current = []
    for x, y, cmd in pattern.stitches:
        if cmd == pyembroidery.STITCH:
            current.append((x / 10.0, y / 10.0))
        else:
            if len(current) >= 2:
                runs.append(np.asarray(current, dtype=np.float64))
            current = []
    if len(current) >= 2:
        runs.append(np.asarray(current, dtype=np.float64))
    return pattern, runs


def _classify_horizontal_satin_steps(points):
    """Return indices of vertical center-run underlay steps and horizontal satin cover steps."""
    dxs = np.abs(np.diff(points[:, 0]))
    dys = np.abs(np.diff(points[:, 1]))
    underlay = [i for i in range(len(dxs)) if dxs[i] < 0.4 and dys[i] >= 1.2]
    satin = [i for i in range(len(dxs)) if dxs[i] >= 1.5 and dys[i] <= 0.5]
    return underlay, satin


class Pr1P2Round2FixRegressions(unittest.TestCase):
    def test_concave_satin_preserves_underlay_before_cover_in_pes_export(self):
        """Regression for pes_export.py:265 — structured satin blocks must never reverse underlay onto cover."""
        image = _make_concave_inverted_u_image()

        # First verify on this exact concave outline that the old allow_reverse=True chaining
        # reversed arm block(s) so underlay steps appeared AFTER satin cover steps.
        outline = [
            (-11.9, -14.1), (11.9, -14.1), (11.9, 14.1), (8.0, 14.1),
            (8.0, -10.5), (-8.0, -10.5), (-8.0, 14.1), (-11.9, 14.1),
        ]
        # Build the exact structured satin paths with allow_reverse=False (post-fix)
        # and verify what allow_reverse=True (pre-fix) would do to those same raw blocks.
        fixed_blocks = _satin_region_blocks_mm(outline, (), 0.0)
        self.assertEqual(len(fixed_blocks), 3, "Inverted-U should split into 3 monotone satin blocks")

        loops = [np.asarray(outline, dtype=np.float64)]
        pre_fix_chained = _chain_blocks_inside_polygon([b.tolist() for b in fixed_blocks], loops)
        pre_fix_reversed = []
        for blk in pre_fix_chained:
            u_idx, s_idx = _classify_horizontal_satin_steps(np.asarray(blk, dtype=np.float64))
            if u_idx and s_idx and min(u_idx) > max(s_idx):
                pre_fix_reversed.append((min(u_idx), max(s_idx)))
        self.assertTrue(
            pre_fix_reversed,
            "Pre-fix allow_reverse=True must reverse at least one arm block (underlay after satin)",
        )

        # Verify through the real CLI entry point (`ve_theu.py --export-pes --json-errors`)
        # and `pyembroidery.read()` readback for both PE-Design and Wilcom.
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            png_path = tmp / "concave_inverted_u.png"
            cv2.imwrite(str(png_path), image)

            for app in ("pe-design", "wilcom"):
                pes_path = tmp / f"concave_{app}.pes"
                proc = subprocess.run(
                    [
                        sys.executable, str(VE_THEU), str(png_path),
                        "--app", app,
                        "--width-mm", "24",
                        "--stitch", "SATIN",
                        "--fill-angle", "0",
                        "--export-pes", str(pes_path),
                        "--json-errors",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, f"{app} export failed: {proc.stderr}\n{proc.stdout}")
                self.assertTrue(pes_path.exists(), f"{app} did not write PES file")

                _, runs = _split_pes_stitch_runs(pes_path)
                self.assertGreaterEqual(len(runs), 3, f"{app}: expected >=3 stitched blocks in PES readback")

                checked_arms = 0
                for idx, run in enumerate(runs):
                    u_idx, s_idx = _classify_horizontal_satin_steps(run)
                    if u_idx and s_idx:
                        checked_arms += 1
                        self.assertLess(
                            max(u_idx),
                            min(s_idx),
                            f"{app} run[{idx}]: underlay steps {u_idx[:3]}..{u_idx[-1]} must precede "
                            f"satin cover steps {s_idx[0]}..{s_idx[-1]}",
                        )
                self.assertGreaterEqual(checked_arms, 3, f"{app}: expected underlay+satin verified on all 3 blocks")

    def test_tatami_preserves_bidirectional_block_chaining(self):
        """Default allow_reverse=True must still reverse symmetric blocks when tail is closer inside polygon."""
        loop = [np.asarray([(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)], dtype=np.float64)]
        blk_a = [(1.0, 1.0), (2.0, 1.0), (2.0, 5.0)]
        # Tail of blk_b is at (2.5, 5.0) — 0.5 mm from blk_a end — while head is at (8.0, 5.0) (6.0 mm away).
        blk_b = [(8.0, 5.0), (5.0, 5.0), (2.5, 5.0)]

        chained_default = _chain_blocks_inside_polygon([blk_a, blk_b], loop, max_travel_mm=4.0)
        self.assertEqual(len(chained_default), 1, "Symmetric Tatami blocks should reverse-chain across 0.5 mm bridge")
        self.assertEqual(chained_default[0][-1], (8.0, 5.0))

        chained_fixed = _chain_blocks_inside_polygon([blk_a, blk_b], loop, max_travel_mm=4.0, allow_reverse=False)
        self.assertEqual(len(chained_fixed), 2, "allow_reverse=False must keep blk_b orientation intact")
        self.assertEqual(chained_fixed[1][0], (8.0, 5.0))

        # Verify _tatami_blocks_mm itself still calls _chain_blocks_inside_polygon with allow_reverse=True.
        with mock.patch("pes_export._chain_blocks_inside_polygon", wraps=_chain_blocks_inside_polygon) as spy:
            _tatami_blocks_mm([(0.0, 0.0), (12.0, 0.0), (12.0, 12.0), (0.0, 12.0)], (), 0.0)
            self.assertEqual(spy.call_count, 1)
            self.assertNotEqual(spy.call_args.kwargs.get("allow_reverse", True), False)

    def test_zero_area_1px_stroke_letter_route_promotion_cli_plan_and_export(self):
        """Regression for native_shapes.py:588 — 1px open stroke under RUN->letter_route promotion."""
        image = _make_1px_open_stroke_image(size=120, diagonal=False)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            png_path = tmp / "stroke_1px_120.png"
            model_path = tmp / "controlled_run_model.json.gz"
            cv2.imwrite(str(png_path), image)
            _write_controlled_run_model(model_path)

            # Prove pre-fix failure conditions on this exact 120px @ 80mm input:
            # typical == wide >= 1.15 mm, satin_route is truthy, contourArea == 0.0 -> trace_loop is None!
            probe_args = SimpleNamespace(
                image=png_path, background="auto", width_mm=80.0, colors=4, min_area_mm2=0.24, plan=True
            )
            probe_img, probe_regions, _, _ = artwork_regions(probe_args)
            scale = 80.0 / probe_img.shape[1]
            red_regions = [r for r in probe_regions if r["bgr"] == (30, 30, 210)]
            self.assertEqual(len(red_regions), 1)
            red = red_regions[0]
            _, typical, wide, _, _, _ = red["features"]
            self.assertGreaterEqual(typical, 0.70)
            self.assertGreaterEqual(wide, 1.15)
            contour, _ = max(contours_of(red["mask"]), key=lambda fam: cv2.contourArea(fam[0]))
            self.assertEqual(cv2.contourArea(contour), 0.0)
            self.assertIsNone(trace_loop(contour, scale))
            self.assertTrue(
                satin_route(red["mask"], scale, bounds=probe_img.shape[:2], offset=red["box"][:2], min_width_mm=0.0),
                "Pre-fix bug requires satin_route to return a route while trace_loop returns None",
            )

            # Run real CLI entry points (--plan --json-errors and --export-pes --json-errors)
            # with the controlled --model flag (no monkey-patching).
            for app in ("pe-design", "wilcom"):
                plan_proc = subprocess.run(
                    [
                        sys.executable, str(VE_THEU), str(png_path),
                        "--app", app,
                        "--width-mm", "80",
                        "--model", str(model_path),
                        "--plan",
                        "--json-errors",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(plan_proc.returncode, 0, f"{app} --plan failed: {plan_proc.stderr}\n{plan_proc.stdout}")
                plan_data = json.loads(plan_proc.stdout)
                red_summary = [r for r in plan_data["regions"] if r["color"] == "#D21E1E"]
                self.assertEqual(len(red_summary), 1)
                self.assertEqual(red_summary[0]["prediction"], "RUN")
                self.assertEqual(red_summary[0]["applied"], "RUN")
                self.assertGreaterEqual(red_summary[0]["shapes"], 1)
                red_shapes = [s for s in plan_data["shapes"] if s["color"] == "#D21E1E"]
                self.assertTrue(
                    red_shapes and all(s["stitch"] == "RUN" and len(s["outline"]) >= 2 for s in red_shapes),
                    f"{app}: expected legitimate RUN fallback shape for zero-area 1px stroke",
                )

                pes_path = tmp / f"stroke_1px_{app}.pes"
                pes_proc = subprocess.run(
                    [
                        sys.executable, str(VE_THEU), str(png_path),
                        "--app", app,
                        "--width-mm", "80",
                        "--model", str(model_path),
                        "--export-pes", str(pes_path),
                        "--json-errors",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(pes_proc.returncode, 0, f"{app} --export-pes failed: {pes_proc.stderr}\n{pes_proc.stdout}")
                export_data = json.loads(pes_proc.stdout)
                self.assertEqual(export_data["pes"]["color_blocks"], ["#3CB4C8", "#D21E1E"])
                self.assertGreater(export_data["pes"]["stitches"], 0)
                self.assertEqual(export_data["pes"]["zero_len_stitches"], 0)
                pattern, _ = _split_pes_stitch_runs(pes_path)
                self.assertEqual(len(pattern.threadlist), 2)

    def test_prepared_border_route_with_zero_area_contour_falls_back_cleanly_to_run(self):
        """Regression for native_shapes.py:575 — prepare_borders route on zero-area 1px stroke."""
        image = _make_1px_open_stroke_image(size=130, diagonal=True)
        model = load_model(DEFAULT_MODEL)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            png_path = tmp / "diag_1px_130.png"
            cv2.imwrite(str(png_path), image)
            args = SimpleNamespace(
                image=png_path,
                background="auto",
                app="pe-design",
                width_mm=80.0,
                colors=4,
                min_area_mm2=0.24,
                stitch="auto",
                fill_angle=None,
                plan=True,
                export_pes=None,
            )

            # Controlled seam: wrap artwork_regions to mark the 1px diagonal stroke compact=True
            # so prepare_borders takes the `region.get("compact") and length > 12*wide and density < 0.25`
            # branch and populates region["route"] on a zero-area contour (trace_loop -> None).
            def _compact_artwork_regions(call_args):
                img, regs, cols, simp = artwork_regions(call_args)
                for reg in regs:
                    if reg["bgr"] == (30, 30, 210):
                        reg["compact"] = True
                return img, regs, cols, simp

            with mock.patch("native_shapes.artwork_regions", side_effect=_compact_artwork_regions):
                shapes, metadata = create_shapes(args, model)

            red_shapes = [s for s in shapes if s.color == "#D21E1E"]
            self.assertTrue(red_shapes, "Zero-area 1px prepared-route stroke must not vanish or crash")
            self.assertTrue(
                all(s.stitch == "RUN" and not s.needle_path and len(s.outline) >= 2 for s in red_shapes),
                f"Expected clean RUN fallback when trace_loop is None, got {red_shapes}",
            )
            # Confirm the resulting shapes also export cleanly to PES.
            pes_path = tmp / "diag_1px_compact_fallback.pes"
            export_pes(shapes, pes_path)
            pes_info = inspect_pes(pes_path)
            self.assertEqual(len(pes_info["color_blocks"]), 2)
            self.assertGreater(pes_info["stitches"], 0)
            self.assertEqual(pes_info["zero_len_stitches"], 0)

    def test_normal_cli_1px_stroke_plan_and_export_smoke_default_model(self):
        """Normal CLI --plan and --export-pes smoke on 120px @ 80mm 1px stroke without any injection."""
        image = _make_1px_open_stroke_image(size=120, diagonal=False)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            png_path = tmp / "smoke_1px_120.png"
            pes_path = tmp / "smoke_1px_120.pes"
            cv2.imwrite(str(png_path), image)

            plan_proc = subprocess.run(
                [
                    sys.executable, str(VE_THEU), str(png_path),
                    "--app", "pe-design",
                    "--width-mm", "80",
                    "--plan",
                    "--json-errors",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(plan_proc.returncode, 0, f"Default-model --plan failed: {plan_proc.stderr}")
            plan_data = json.loads(plan_proc.stdout)
            self.assertGreaterEqual(len(plan_data["shapes"]), 1)

            pes_proc = subprocess.run(
                [
                    sys.executable, str(VE_THEU), str(png_path),
                    "--app", "pe-design",
                    "--width-mm", "80",
                    "--export-pes", str(pes_path),
                    "--json-errors",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(pes_proc.returncode, 0, f"Default-model --export-pes failed: {pes_proc.stderr}")
            self.assertTrue(pes_path.exists())
            pattern, _ = _split_pes_stitch_runs(pes_path)
            self.assertGreater(len(pattern.stitches), 0)


if __name__ == "__main__":
    unittest.main()
