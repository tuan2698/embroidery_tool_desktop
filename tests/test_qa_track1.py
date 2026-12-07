"""Independent Track 1 QA acceptance suite (direct pyembroidery readback proof).

Verifies Phase A/B Track 1 criteria from CHECKLIST_PHASE_1.md, HUONG_DAN_VAI_VA_MUI.md,
and docs/CAI_THIEN_PHAN_TICH_VA_SINH_MUI.md directly against reopened PES files:
  - QA-01: Underlay->Cover 0 TRIM (all angles & fabrics), 0 internal TRIM in single
           connected shape with hole/concavity, monotone 1-direction cover progression,
           and >= 60% total TRIM reduction on the recorded benchmark suite.
  - QA-02: All 6 V2 fabric presets Tatami/Satin cover row spacing within +-0.02 mm,
           >= 25 mm^2 Double Underlay (Edge Run + Lattice <= 2.2 mm, 0 TRIM to cover),
           >= 99.5% simulated 0.35 mm thread coverage on interior core, and adaptive
           Satin underlay by column width / Terry Double Zig-Zag.
  - QA-03: >= 0.40 mm horizontal stitch seam overlap on 2-color abutting rectangles
           (Cotton, Pique, Jersey) with bounded exterior bleed, 0.0% real hole leak
           (including Terry 0.45 mm pull comp), 0 zero-length stitches, <= 6.8 mm max.
  - Satin Upgrades: Staggered Auto-Split on 8.0 mm bar & Curved Satin Medial Axis
           (> 120 deg arc rotation) with <= 6.8 mm max stitch and 0 zero-length stitches.
"""

import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pyembroidery

from native_shapes import Shape, create_shapes
from pes_export import (
    FABRIC_PRESETS,
    UNDERLAY_GRID_MM,
    UNDERLAY_INSET_MM,
    _inset_polygon_components,
    _tatami_blocks_mm,
    export_pes,
    inspect_pes,
)
from stitch_engine import load_model


REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "winforms" / "tests" / "MauTheu.Tests" / "fixtures"
MODEL_PATH = REPO_ROOT / "models" / "loai-mui.json.gz"


def _make_touching_rects_png(path: Path) -> Path:
    img = np.zeros((300, 400, 4), dtype=np.uint8)
    img[40:260, 40:200] = (40, 120, 220, 255)   # #DC7828
    img[40:260, 200:360] = (200, 140, 40, 255)  # #288CC8
    cv2.imwrite(str(path), img)
    return path


def _make_square_with_hole_png(path: Path) -> Path:
    img = np.zeros((320, 320, 4), dtype=np.uint8)
    img[30:290, 30:290] = (60, 160, 80, 255)
    img[110:210, 110:210] = (0, 0, 0, 0)
    cv2.imwrite(str(path), img)
    return path


def _make_curved_c_satin_png(path: Path) -> Path:
    img = np.zeros((320, 320, 4), dtype=np.uint8)
    cv2.ellipse(img, (160, 160), (95, 95), 0, 35, 325, (180, 60, 140, 255), 20)
    cv2.imwrite(str(path), img)
    return path


def _run_pipeline(model, image_path: Path, width_mm: float, pes_path: Path,
                  fabric_name: str = "Cotton", fill_angle=None):
    profile = FABRIC_PRESETS[fabric_name]
    args = SimpleNamespace(
        image=image_path,
        app="wilcom",
        width_mm=width_mm,
        colors=None,
        stitch="auto",
        fill_angle=fill_angle,
        background="auto",
        min_area_mm2=0.24,
        plan=False,
        plan_for_pes=True,
        export_pes=pes_path,
        seam_overlap_mm=profile.seam_overlap_mm,
    )
    shapes, plan = create_shapes(args, model)
    export_pes(shapes, pes_path, fabric_profile=profile)
    return shapes, plan, inspect_pes(pes_path)


def _count_trims_direct(pes_path: Path) -> tuple[int, int]:
    """Read PES directly via pyembroidery.read() and return (total_trims, color_changes)."""
    pattern = pyembroidery.read(str(pes_path))
    trims = 0
    color_changes = 0
    for _, _, cmd_raw in pattern.stitches:
        cmd = cmd_raw & pyembroidery.COMMAND_MASK
        if cmd == pyembroidery.TRIM:
            trims += 1
        elif cmd in (pyembroidery.COLOR_CHANGE, pyembroidery.NEEDLE_SET):
            color_changes += 1
    return trims, color_changes


def _segments_entering_box(segments, x0: float, y0: float, x1: float, y1: float) -> list:
    hits = []
    for _, a, b in segments:
        for t in np.linspace(0.0, 1.0, 33):
            px = a[0] + (b[0] - a[0]) * t
            py = a[1] + (b[1] - a[1]) * t
            if x0 < px < x1 and y0 < py < y1:
                hits.append((a, b, (round(px, 2), round(py, 2))))
                break
    return hits


class QaTrack1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = load_model(MODEL_PATH)

    # ------------------------------------------------------------------
    # QA-01: Underlay->Cover 0 TRIM, 1-Direction Monotone, >=60% Reduction
    # ------------------------------------------------------------------

    def test_qa01_underlay_to_cover_zero_trim_across_angles_and_shapes(self):
        """0 TRIM between Underlay and Cover on O-shape, concave C-shape, square_with_hole,
        vi_du.svg, and across all stitch angles (0, 45, 90, 135) with V2 pull compensation."""
        o_outline = ((-15.0, -15.0), (15.0, -15.0), (15.0, 15.0), (-15.0, 15.0))
        o_hole = (((-5.0, -5.0), (5.0, -5.0), (5.0, 5.0), (-5.0, 5.0)),)
        c_outline = ((-15.0, -15.0), (15.0, -15.0), (15.0, -7.0), (-5.0, -7.0),
                     (-5.0, 7.0), (15.0, 7.0), (15.0, 15.0), (-15.0, 15.0))

        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            for fabric_name in ("Cotton", "Pique", "Jersey", "Terry"):
                profile = FABRIC_PRESETS[fabric_name]
                for angle in (0.0, 45.0, 90.0, 135.0):
                    o_shape = Shape(1, "TATAMI", "#2E7D32", o_outline, holes=o_hole, angle=angle)
                    pes_o = tmp / f"o_{fabric_name}_{int(angle)}.pes"
                    export_pes([o_shape], pes_o, fabric_profile=profile)
                    trims_o, _ = _count_trims_direct(pes_o)
                    info_o = inspect_pes(pes_o)
                    self.assertEqual(
                        trims_o, 0,
                        f"Expected 0 internal/underlay->cover TRIMs on O-shape ({fabric_name}, angle={angle}), got {trims_o}",
                    )
                    self.assertEqual(info_o["zero_len_stitches"], 0)
                    self.assertLessEqual(info_o["max_stitch_mm"], 6.8)

                    c_shape = Shape(1, "TATAMI", "#2E7D32", c_outline, angle=angle)
                    pes_c = tmp / f"c_{fabric_name}_{int(angle)}.pes"
                    export_pes([c_shape], pes_c, fabric_profile=profile)
                    trims_c, _ = _count_trims_direct(pes_c)
                    self.assertEqual(
                        trims_c, 0,
                        f"Expected 0 internal/underlay->cover TRIMs on concave C-shape ({fabric_name}, angle={angle}), got {trims_c}",
                    )

            # square_with_hole.png -> 0 internal trims
            sq_png = _make_square_with_hole_png(tmp / "square_with_hole.png")
            _, _, sq_info = _run_pipeline(self.model, sq_png, 40.0, tmp / "sq.pes", "Cotton")
            trims_sq, cc_sq = _count_trims_direct(tmp / "sq.pes")
            self.assertEqual(cc_sq, 0)
            self.assertEqual(trims_sq, 0, f"square_with_hole had {trims_sq} internal TRIMs")
            self.assertEqual(sq_info["zero_len_stitches"], 0)
            self.assertLessEqual(sq_info["max_stitch_mm"], 6.8)

            # vi_du.svg -> 3 colors => at most 2 color-change trims, 0 internal trims
            _, _, vidu_info = _run_pipeline(
                self.model, FIXTURES_DIR / "vi_du.svg", 80.0, tmp / "vi_du.pes", "Cotton"
            )
            trims_vidu, cc_vidu = _count_trims_direct(tmp / "vi_du.pes")
            self.assertEqual(trims_vidu, cc_vidu,
                             f"vi_du.svg had {trims_vidu} trims for {cc_vidu} color changes (expected 0 internal trims)")
            self.assertEqual(vidu_info["zero_len_stitches"], 0)
            self.assertLessEqual(vidu_info["max_stitch_mm"], 6.8)

    def test_qa01_monotone_one_direction_cover_progression(self):
        """Cover scanline rows progress monotonically in 1 direction along the fill axis."""
        c_outline = ((-15.0, -15.0), (15.0, -15.0), (15.0, -7.0), (-5.0, -7.0),
                     (-5.0, 7.0), (15.0, 7.0), (15.0, 15.0), (-15.0, 15.0))
        o_outline = ((-15.0, -15.0), (15.0, -15.0), (15.0, 15.0), (-15.0, 15.0))
        o_hole = (((-5.0, -5.0), (5.0, -5.0), (5.0, 5.0), (-5.0, 5.0)),)

        # Concave C-shape: strictly monotone top -> bottom with 0 reversals
        inset_c = _inset_polygon_components(c_outline, (), inset_mm=UNDERLAY_INSET_MM, grid_mm=UNDERLAY_GRID_MM)
        all_inset_c = [lp for o, hs, _ in inset_c[0] for lp in (o, *hs)]
        cover_c = _tatami_blocks_mm(
            c_outline, (), 0.0, row_step_mm=0.35, pull_mm=0.25,
            protect_turns=True, progression="top_to_bottom", edge_travel=True, inset_loops=all_inset_c,
        )
        self.assertEqual(len(cover_c), 1)
        row_ys_c = []
        pts = cover_c[0]
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            if abs(b[1] - a[1]) < 0.05 and abs(b[0] - a[0]) >= 1.5:
                y = round(float(a[1]), 2)
                if not row_ys_c or abs(y - row_ys_c[-1]) > 0.05:
                    row_ys_c.append(y)
        self.assertGreater(len(row_ys_c), 60)
        reversals_c = [i for i in range(len(row_ys_c) - 1) if row_ys_c[i + 1] < row_ys_c[i] - 0.05]
        self.assertEqual(reversals_c, [], f"Concave C-shape cover reversed direction at {reversals_c}")

        # O-shape with hole: single connected cover path; every branch runs monotonically top->bottom
        # (only 1 branch-reset edge-travel transition from bottom of left branch to top of right branch)
        inset_o = _inset_polygon_components(o_outline, o_hole, inset_mm=UNDERLAY_INSET_MM, grid_mm=UNDERLAY_GRID_MM)
        all_inset_o = [lp for o, hs, _ in inset_o[0] for lp in (o, *hs)]
        cover_o = _tatami_blocks_mm(
            o_outline, o_hole, 0.0, row_step_mm=0.35, pull_mm=0.25,
            protect_turns=True, progression="top_to_bottom", edge_travel=True, inset_loops=all_inset_o,
        )
        self.assertEqual(len(cover_o), 1)
        row_ys_o = []
        pts_o = cover_o[0]
        for i in range(len(pts_o) - 1):
            a, b = pts_o[i], pts_o[i + 1]
            if abs(b[1] - a[1]) < 0.05 and abs(b[0] - a[0]) >= 2.5:
                y = round(float(a[1]), 2)
                if not row_ys_o or abs(y - row_ys_o[-1]) > 0.05:
                    row_ys_o.append(y)
        # Only 1 hole-branch reset jump across y=-5..+5 allowed; all cover rows within each branch progress downward
        reversals_o = [(row_ys_o[i], row_ys_o[i + 1]) for i in range(len(row_ys_o) - 1)
                       if row_ys_o[i + 1] < row_ys_o[i] - 0.2]
        self.assertLessEqual(len(reversals_o), 1, f"O-shape cover had unexpected reversals: {reversals_o}")

    def test_qa01_benchmark_suite_trim_reduction_at_least_60_percent(self):
        """Total TRIM count across the 5-benchmark suite must drop >= 60% vs baseline (198)."""
        baseline = {
            "direct_o_shape": 5,
            "square_with_hole": 5,
            "vi_du_svg": 6,
            "mau_phang": 27,
            "nhieu_chi_tiet": 155,
        }
        after = {}
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            o_shape = Shape(
                1, "TATAMI", "#2E7D32",
                ((-15.0, -15.0), (15.0, -15.0), (15.0, 15.0), (-15.0, 15.0)),
                holes=(((-5.0, -5.0), (5.0, -5.0), (5.0, 5.0), (-5.0, 5.0)),),
                angle=0.0,
            )
            o_pes = tmp / "direct_o_shape.pes"
            export_pes([o_shape], o_pes, fabric_profile=FABRIC_PRESETS["Cotton"])
            after["direct_o_shape"] = _count_trims_direct(o_pes)[0]

            sq_png = _make_square_with_hole_png(tmp / "square_with_hole.png")
            _run_pipeline(self.model, sq_png, 40.0, tmp / "square_with_hole.pes", "Cotton")
            after["square_with_hole"] = _count_trims_direct(tmp / "square_with_hole.pes")[0]

            _run_pipeline(self.model, FIXTURES_DIR / "vi_du.svg", 80.0, tmp / "vi_du_svg.pes", "Cotton")
            after["vi_du_svg"] = _count_trims_direct(tmp / "vi_du_svg.pes")[0]

            _run_pipeline(self.model, FIXTURES_DIR / "mau-phang.png", 80.0, tmp / "mau_phang.pes", "Cotton")
            after["mau_phang"] = _count_trims_direct(tmp / "mau_phang.pes")[0]

            _run_pipeline(self.model, FIXTURES_DIR / "nhieu-chi-tiet.png", 80.0, tmp / "nhieu_chi_tiet.pes", "Cotton")
            after["nhieu_chi_tiet"] = _count_trims_direct(tmp / "nhieu_chi_tiet.pes")[0]

        # Individual non-regression & hole-reduction checks
        self.assertEqual(after["direct_o_shape"], 0)
        self.assertEqual(after["square_with_hole"], 0)
        self.assertLessEqual(after["vi_du_svg"], 2)
        self.assertLessEqual(after["mau_phang"], 10)

        base_sum = sum(baseline.values())
        after_sum = sum(after.values())
        reduction = (base_sum - after_sum) / base_sum
        self.assertGreaterEqual(
            reduction, 0.60,
            f"Benchmark TRIM reduction {reduction:.1%} < 60% (baseline={base_sum} {baseline}, after={after_sum} {after})",
        )

    # ------------------------------------------------------------------
    # QA-02: V2 Density, >=25mm^2 Double Underlay, >=99.5% Coverage, Satin Underlay
    # ------------------------------------------------------------------

    def test_qa02_all_six_v2_presets_tatami_and_satin_row_spacing(self):
        """Reopened PES row spacing matches all 6 V2 fabric presets within +-0.02 mm."""
        expected_tatami = {
            "Cotton": 0.35, "Pique": 0.36, "Jersey": 0.38,
            "Denim": 0.36, "Fleece": 0.38, "Terry": 0.38,
        }
        expected_satin = {
            "Cotton": 0.36, "Pique": 0.38, "Jersey": 0.38,
            "Denim": 0.38, "Fleece": 0.38, "Terry": 0.38,
        }
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            for name, exp_t in expected_tatami.items():
                profile = FABRIC_PRESETS[name]
                sq = Shape(1, "TATAMI", "#10744B", ((-10.0, -10.0), (10.0, -10.0), (10.0, 10.0), (-10.0, 10.0)), angle=0.0)
                pt = tmp / f"tatami_{name}.pes"
                export_pes([sq], pt, fabric_profile=profile)
                info_t = inspect_pes(pt)
                self.assertEqual(info_t["zero_len_stitches"], 0)
                self.assertLessEqual(info_t["max_stitch_mm"], 6.8)
                ys = sorted({round(0.5 * (a[1] + b[1]), 2) for _, a, b in info_t["segments"]
                             if abs(b[1] - a[1]) <= 0.15 and abs(b[0] - a[0]) >= 1.5})
                diffs = [ys[i + 1] - ys[i] for i in range(len(ys) - 1) if 0.2 <= ys[i + 1] - ys[i] <= 0.6]
                measured_t = float(np.mean(diffs))
                self.assertAlmostEqual(measured_t, exp_t, delta=0.02,
                                       msg=f"{name} Tatami spacing {measured_t:.4f} != {exp_t:.2f} +-0.02")

                sat = Shape(1, "SATIN", "#1B5A93", ((-2.0, -10.0), (2.0, -10.0), (2.0, 10.0), (-2.0, 10.0)), angle=0.0)
                ps = tmp / f"satin_{name}.pes"
                export_pes([sat], ps, fabric_profile=profile)
                info_s = inspect_pes(ps)
                self.assertEqual(info_s["zero_len_stitches"], 0)
                self.assertLessEqual(info_s["max_stitch_mm"], 6.8)
                sys_rows = sorted({round(0.5 * (a[1] + b[1]), 2) for _, a, b in info_s["segments"]
                                   if abs(b[1] - a[1]) <= 0.15 and abs(b[0] - a[0]) >= 3.0})
                sdiffs = [sys_rows[i + 1] - sys_rows[i] for i in range(len(sys_rows) - 1)
                          if 0.2 <= sys_rows[i + 1] - sys_rows[i] <= 0.6]
                measured_s = float(np.mean(sdiffs))
                self.assertAlmostEqual(measured_s, expected_satin[name], delta=0.02,
                                       msg=f"{name} Satin spacing {measured_s:.4f} != {expected_satin[name]:.2f} +-0.02")

    def test_qa02_small_tatami_25mm2_double_underlay_and_zero_trim(self):
        """6x6 mm (36 mm^2) and 5.5x5.5 mm (30.25 mm^2) Tatami squares emit both Edge Run
        and Lattice Underlay (<= 2.2 mm) with 0 TRIMs to Cover."""
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            for size_mm in (6.0, 5.5):
                half = size_mm / 2.0
                sq = Shape(1, "TATAMI", "#10744B",
                           ((-half, -half), (half, -half), (half, half), (-half, half)), angle=0.0)
                pes = tmp / f"small_{size_mm}.pes"
                export_pes([sq], pes, fabric_profile=FABRIC_PRESETS["Cotton"])
                trims, _ = _count_trims_direct(pes)
                info = inspect_pes(pes)
                self.assertEqual(trims, 0, f"{size_mm}x{size_mm} mm square had {trims} TRIMs")

                # Edge Run perimeter near inset ~0.65 mm (+-0.35 mm)
                inset_coord = half - 0.65
                edge_run_segs = [
                    (a, b) for _, a, b in info["segments"][:30]
                    if (abs(abs(a[0]) - inset_coord) <= 0.35 and abs(abs(b[0]) - inset_coord) <= 0.35)
                    or (abs(abs(a[1]) - inset_coord) <= 0.35 and abs(abs(b[1]) - inset_coord) <= 0.35)
                ]
                self.assertGreaterEqual(len(edge_run_segs), 4,
                                        f"{size_mm}x{size_mm} mm square missing Edge Run underlay near inset {inset_coord:.2f}")

                # Lattice Underlay: vertical cross-angle segments (angle=90 deg vs 0 deg cover) with spacing <= 2.2 mm
                vert_xs = sorted({round(0.5 * (a[0] + b[0]), 2) for _, a, b in info["segments"]
                                  if abs(b[0] - a[0]) <= 0.15 and abs(b[1] - a[1]) >= 1.0})
                self.assertGreaterEqual(len(vert_xs), 3,
                                        f"{size_mm}x{size_mm} mm square missing cross-angle lattice underlay: {vert_xs}")
                lattice_gaps = [vert_xs[i + 1] - vert_xs[i] for i in range(len(vert_xs) - 1)]
                self.assertLessEqual(max(lattice_gaps), 2.2 + 0.15,
                                     f"{size_mm}x{size_mm} mm lattice spacing > 2.2 mm: {lattice_gaps}")

    def test_qa02_simulated_thread_coverage_at_least_99_5_percent(self):
        """Simulated 0.35 mm thread rasterized at 20 px/mm achieves >= 99.5% coverage
        on the interior core (inset 0.5 mm from outer edges & hole) for Cotton/Pique/Jersey V2."""
        o_shape = Shape(
            1, "TATAMI", "#2E7D32",
            ((-15.0, -15.0), (15.0, -15.0), (15.0, 15.0), (-15.0, 15.0)),
            holes=(((-5.0, -5.0), (5.0, -5.0), (5.0, 5.0), (-5.0, 5.0)),),
            angle=0.0,
        )
        px_per_mm = 20.0
        w_px = h_px = int(34 * px_per_mm)
        thickness = max(1, int(round(0.35 * px_per_mm)))

        def to_px(pt):
            return (int(round((pt[0] + 17.0) * px_per_mm)), int(round((pt[1] + 17.0) * px_per_mm)))

        core = np.zeros((h_px, w_px), np.uint8)
        cv2.rectangle(core, to_px((-14.5, -14.5)), to_px((14.5, 14.5)), 255, -1)
        cv2.rectangle(core, to_px((-5.5, -5.5)), to_px((5.5, 5.5)), 0, -1)
        core_area = float(np.count_nonzero(core > 0))

        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            for name in ("Cotton", "Pique", "Jersey"):
                pes = tmp / f"cov_{name}.pes"
                export_pes([o_shape], pes, fabric_profile=FABRIC_PRESETS[name])
                info = inspect_pes(pes)
                canvas = np.zeros((h_px, w_px), np.uint8)
                for _, a, b in info["segments"]:
                    cv2.line(canvas, to_px(a), to_px(b), 255, thickness)
                coverage = float(np.count_nonzero((canvas > 0) & (core > 0))) / core_area * 100.0
                self.assertGreaterEqual(coverage, 99.5, f"{name} simulated coverage {coverage:.2f}% < 99.5%")

    def test_qa02_satin_underlay_adapts_by_column_width_and_terry_double_zigzag(self):
        """Satin underlay adapts: <2.8mm Center Run, 2.8-4.5mm Edge Run, >4.5mm Edge+ZigZag,
        and Terry Double Zig-Zag, always strictly preceding cover with 0 TRIMs."""
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            results = {}
            for key, width_mm, fabric_name in (
                ("narrow", 2.0, "Cotton"),
                ("medium", 3.6, "Cotton"),
                ("wide", 5.6, "Cotton"),
                ("terry", 5.6, "Terry"),
            ):
                hw = width_mm / 2.0
                sat = Shape(1, "SATIN", "#1B5A93", ((-hw, -10.0), (hw, -10.0), (hw, 10.0), (-hw, 10.0)), angle=0.0)
                pes = tmp / f"sat_{key}.pes"
                export_pes([sat], pes, fabric_profile=FABRIC_PRESETS[fabric_name])
                trims, _ = _count_trims_direct(pes)
                self.assertEqual(trims, 0)
                info = inspect_pes(pes)
                cover_start = next(
                    idx for idx, (_, a, b) in enumerate(info["segments"])
                    if abs(b[1] - a[1]) <= 0.15 and abs(b[0] - a[0]) >= width_mm * 0.85
                )
                u_segs = info["segments"][:cover_start]
                u_xs = [a[0] for _, a, _ in u_segs]
                diag = [s for s in u_segs if abs(s[2][0] - s[1][0]) >= 1.0 and abs(s[2][1] - s[1][1]) >= 1.0]
                results[key] = (len(u_segs), min(u_xs), max(u_xs), len(diag))

            # <2.8mm Center Run: centered near x=0, no zig-zag
            self.assertGreater(results["narrow"][0], 5)
            self.assertLessEqual(abs(results["narrow"][1]), 0.15)
            self.assertLessEqual(abs(results["narrow"][2]), 0.15)
            self.assertEqual(results["narrow"][3], 0)

            # 2.8-4.5mm Edge Run: dual rails near +-1.2 mm, no zig-zag
            self.assertGreater(results["medium"][0], results["narrow"][0])
            self.assertLess(results["medium"][1], -0.8)
            self.assertGreater(results["medium"][2], 0.8)
            self.assertEqual(results["medium"][3], 0)

            # >4.5mm Edge + Zig-Zag: dual rails + diagonal zig-zag passes
            self.assertLess(results["wide"][1], -1.8)
            self.assertGreater(results["wide"][2], 1.8)
            self.assertGreaterEqual(results["wide"][3], 4)

            # Terry Double Zig-Zag: more underlay & ~2x diagonal zig-zag passes than Cotton wide
            self.assertGreater(results["terry"][0], results["wide"][0])
            self.assertGreaterEqual(results["terry"][3], results["wide"][3] * 2)

    # ------------------------------------------------------------------
    # QA-03: Seam Overlap >= 0.40 mm, 0.0% Hole Leak, 0 Zero-Len, <= 6.8 mm
    # ------------------------------------------------------------------

    def test_qa03_abutting_rectangles_seam_overlap_and_bounded_exterior_bleed(self):
        """2-color abutting rectangles (gap=0 mm) achieve >= 0.40 mm horizontal stitch overlap,
        bounded exterior bleed (<= pull_comp + 0.35 mm), and only 1 color-change TRIM."""
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            png = _make_touching_rects_png(tmp / "touching_rects.png")
            for name in ("Cotton", "Pique", "Jersey"):
                profile = FABRIC_PRESETS[name]
                pes = tmp / f"touching_{name}.pes"
                _, _, info = _run_pipeline(self.model, png, 60.0, pes, name)
                trims, cc = _count_trims_direct(pes)
                self.assertEqual(cc, 1)
                self.assertEqual(
                    trims, 1,
                    f"touching_rects ({name}) had {trims} TRIMs for {cc} color change (spurious Underlay->Cover TRIM!)",
                )
                self.assertEqual(info["zero_len_stitches"], 0)
                self.assertLessEqual(info["max_stitch_mm"], 6.8)

                by_color = {}
                for col, a, b in info["segments"]:
                    by_color.setdefault(col, []).extend([a, b])
                self.assertEqual(len(by_color), 2)
                c0, c1 = list(by_color.keys())
                xs0 = [pt[0] for pt in by_color[c0]]
                xs1 = [pt[0] for pt in by_color[c1]]
                ys_all = [pt[1] for col in (c0, c1) for pt in by_color[col]]
                if np.mean(xs0) < np.mean(xs1):
                    overlap_mm = max(xs0) - min(xs1)
                    xmin, xmax = min(xs0), max(xs1)
                else:
                    overlap_mm = max(xs1) - min(xs0)
                    xmin, xmax = min(xs1), max(xs0)
                self.assertGreaterEqual(
                    overlap_mm, 0.40,
                    f"{name} horizontal seam overlap {overlap_mm:.3f} mm < 0.40 mm",
                )
                # Source artwork centered at 0: 60.0 mm x 41.25 mm => x in [-30, 30], y in [-20.625, 20.625]
                tol = profile.pull_compensation_mm + 0.35
                x_bleed = max(abs(xmin) - 30.0, abs(xmax) - 30.0)
                y_bleed = max(abs(min(ys_all)) - 20.625, abs(max(ys_all)) - 20.625)
                self.assertLessEqual(x_bleed, tol, f"{name} exterior x_bleed {x_bleed:.3f} > {tol:.2f}")
                self.assertLessEqual(y_bleed, tol, f"{name} exterior y_bleed {y_bleed:.3f} > {tol:.2f}")

    def test_qa03_zero_hole_leak_including_terry_pull_comp(self):
        """0.0% stitch segments cross inside real transparent holes on direct_o_shape
        and square_with_hole (including Terry 0.45 mm pull comp)."""
        o_shape = Shape(
            1, "TATAMI", "#2E7D32",
            ((-15.0, -15.0), (15.0, -15.0), (15.0, 15.0), (-15.0, 15.0)),
            holes=(((-5.0, -5.0), (5.0, -5.0), (5.0, 5.0), (-5.0, 5.0)),),
            angle=0.0,
        )
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            for name in ("Cotton", "Jersey", "Terry"):
                pes = tmp / f"hole_o_{name}.pes"
                export_pes([o_shape], pes, fabric_profile=FABRIC_PRESETS[name])
                info = inspect_pes(pes)
                hits = _segments_entering_box(info["segments"], -4.85, -4.85, 4.85, 4.85)
                self.assertEqual(hits, [], f"direct_o_shape ({name}) leaked {len(hits)} segments into hole")
                self.assertEqual(info["zero_len_stitches"], 0)
                self.assertLessEqual(info["max_stitch_mm"], 6.8)

            sq_png = _make_square_with_hole_png(tmp / "square_with_hole.png")
            for name in ("Cotton", "Terry"):
                pes = tmp / f"hole_sq_{name}.pes"
                shapes, _, info = _run_pipeline(self.model, sq_png, 40.0, pes, name)
                self.assertEqual(len(shapes[0].holes), 1)
                hole_arr = np.asarray(shapes[0].holes[0], dtype=np.float64)
                hx0, hx1 = float(hole_arr[:, 0].min()) + 0.25, float(hole_arr[:, 0].max()) - 0.25
                hy0, hy1 = float(hole_arr[:, 1].min()) + 0.25, float(hole_arr[:, 1].max()) - 0.25
                hits = _segments_entering_box(info["segments"], hx0, hy0, hx1, hy1)
                self.assertEqual(hits, [], f"square_with_hole ({name}) leaked {len(hits)} segments into hole")
                self.assertEqual(info["zero_len_stitches"], 0)
                self.assertLessEqual(info["max_stitch_mm"], 6.8)

    # ------------------------------------------------------------------
    # Satin Upgrades: Staggered Auto-Split & Curved Satin Medial Axis
    # ------------------------------------------------------------------

    def test_satin_staggered_auto_split_on_8mm_bar(self):
        """8.0 mm wide Satin bar splits cleanly (<= 6.8 mm, 0 zero-len) with staggered split x-coords."""
        bar = Shape(1, "SATIN", "#1B5A93", ((-4.0, -10.0), (4.0, -10.0), (4.0, 10.0), (-4.0, 10.0)), angle=0.0)
        with tempfile.TemporaryDirectory() as tmp_str:
            pes = Path(tmp_str) / "bar8.pes"
            export_pes([bar], pes, fabric_profile=FABRIC_PRESETS["Cotton"])
            info = inspect_pes(pes)
            self.assertEqual(info["zero_len_stitches"], 0)
            self.assertLessEqual(info["max_stitch_mm"], 6.8)
            self.assertEqual(info["trims"], 0)

            # Collect interior split x-coordinates on cover spans
            split_xs = [
                round(a[0], 2) for _, a, b in info["segments"]
                if -2.8 < a[0] < 2.8 and abs(b[1] - a[1]) <= 0.2 and abs(b[0] - a[0]) >= 1.5
            ]
            unique_splits = sorted(set(split_xs))
            self.assertGreaterEqual(
                len(unique_splits), 3,
                f"Expected staggered split points across >= 3 x-positions, got {unique_splits}",
            )

    def test_curved_satin_medial_axis_rotates_over_120_degrees(self):
        """Curved C-shape satin PNG emits a Medial-Axis needle_path whose stitch angles
        rotate across > 120 deg of arc with <= 6.8 mm max stitch and 0 zero-length stitches."""
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            png = _make_curved_c_satin_png(tmp / "curved_c_satin.png")
            pes = tmp / "curved_c.pes"
            shapes, _, info = _run_pipeline(self.model, png, 50.0, pes, "Cotton")
            self.assertEqual(len(shapes), 1)
            self.assertEqual(shapes[0].stitch, "SATIN")
            self.assertTrue(bool(shapes[0].needle_path), "Curved C-shape satin did not emit a needle_path")
            self.assertEqual(info["zero_len_stitches"], 0)
            self.assertLessEqual(info["max_stitch_mm"], 6.8)
            self.assertEqual(info["trims"], 0)

            # Measure angular arc coverage mod 180 deg across satin rungs
            angles = [
                math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180.0
                for _, a, b in info["segments"]
                if math.hypot(b[0] - a[0], b[1] - a[1]) >= 2.0
            ]
            self.assertGreater(len(angles), 50)
            sa = sorted(angles)
            gaps = [sa[i + 1] - sa[i] for i in range(len(sa) - 1)] + [180.0 - sa[-1] + sa[0]]
            arc_span_deg = 180.0 - max(gaps)
            self.assertGreater(arc_span_deg, 120.0,
                               f"Curved satin stitch angle rotation {arc_span_deg:.1f} deg <= 120 deg")


if __name__ == "__main__":
    unittest.main()
