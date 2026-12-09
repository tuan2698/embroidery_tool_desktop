import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from native_shapes import Shape, _satin_route_covers_interior, overlap_pes_fills, satin_route, smooth_fill_seams
from pes_export import (
    FABRIC_PRESETS,
    StitchSettings,
    _shape_stitch_paths,
    _tatami_blocks_mm,
    _tatami_underlay_paths,
    export_pes,
    inspect_pes,
)
from stitch_engine import visible_pixels


class PesQualityTests(unittest.TestCase):
    def test_auto_removes_paper_shadow_but_keeps_enclosed_light_detail(self):
        image = np.empty((180, 180, 4), np.uint8)
        image[:] = (232, 243, 247, 255)
        cv2.ellipse(image, (90, 149), (33, 7), 0, 0, 360, (194, 221, 235, 255), -1)
        cv2.circle(image, (90, 94), 55, (28, 47, 67, 255), -1)
        cv2.circle(image, (90, 94), 51, (83, 170, 119, 255), -1)
        cv2.circle(image, (77, 89), 5, (232, 243, 247, 255), -1)

        foreground = visible_pixels(image, "auto")
        self.assertFalse(foreground[153, 106])
        self.assertTrue(foreground[89, 77])
        self.assertTrue(foreground[148, 90])
        self.assertTrue(visible_pixels(image, "keep").all())

    def test_pes_smooths_shared_edges_and_overlaps_only_existing_colors(self):
        size = (100, 110)
        yy, xx = np.indices(size)
        visible = (yy >= 8) & (yy < 92) & (xx >= 8) & (xx < 102)
        visible[28:40, 18:30] = False
        seam = 55 + np.where(yy % 2 == 0, 2, -2)
        left = visible & (xx < seam)
        right = visible & ~left
        regions = [{"box": (0, 0, size[1], size[0]), "mask": part.astype(np.uint8),
                    "features": (32, 2), "color_index": index}
                   for index, part in enumerate((left, right))]

        def canvas(region):
            result = np.zeros(size, dtype=bool)
            x, y, w, h = region["box"]
            result[y:y+h, x:x+w] = region["mask"]
            return result

        smooth_fill_seams(regions, size, 0.1)
        a, b = map(canvas, regions)
        self.assertTrue(np.array_equal(a | b, visible))
        self.assertFalse((a & b).any())
        seam_positions = a[12:88, 45:65].sum(axis=1)
        self.assertLess(np.abs(np.diff(seam_positions)).sum(), 10)

        overlap_pes_fills(regions, size, 0.1, None, "TATAMI")
        a, b = map(canvas, regions)
        self.assertTrue(np.array_equal(a | b, visible))
        self.assertGreater((a & b).sum(), 4 * 75)

    def test_overlap_does_not_create_detached_objects(self):
        size = (34, 36)
        early = np.zeros(size, np.uint8)
        early[4:30, 4:20] = 1
        early[28:31, 27:30] = 1  # Real, independent detail in the owning fill.
        late = np.zeros_like(early)
        late[6:13, 20:24] = 1
        late[18:22, 22:25] = 1  # Within dilation distance, but across empty space.
        regions = [dict(box=(0, 0, 36, 34), mask=part, features=(area, 2), color_index=i)
                   for i, (part, area) in enumerate(((early, 15), (late, 10)))]

        overlap_pes_fills(regions, size, 0.1, None, "TATAMI")

        x, y, w, h = regions[0]["box"]
        actual = np.zeros_like(early)
        actual[y:y+h, x:x+w] = regions[0]["mask"]
        self.assertTrue(actual[early != 0].all())
        self.assertTrue(actual[8, 21])
        self.assertFalse(actual[18:22, 22:25].any())
        self.assertEqual(3, cv2.connectedComponents(actual)[0])

    def test_tapered_satin_uses_interior_row_when_tip_rows_are_empty(self):
        tapered = Shape(1, "SATIN", "#497C46", ((-.14, 0), (0, -.2), (.14, 0), (0, .2)))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tapered.pes"
            diagnostics = []
            export_pes([tapered], path, diagnostics=diagnostics, allow_partial=False)
            info = inspect_pes(path)
        self.assertEqual([], diagnostics)
        self.assertEqual((-0.1, 0, 0.1, 0), info["bounds_mm"])
        self.assertEqual(0, info["zero_len_stitches"])

    def test_satin_route_checks_interior_coverage_and_keeps_curved_columns(self):
        broad = np.zeros((170, 180), np.uint8)
        cv2.ellipse(broad, (59, 60), (52, 45), 0, 0, 360, 1, -1)
        cv2.line(broad, (80, 65), (159, 136), 1, 14)
        route = satin_route(broad, .1, min_width_mm=0)
        self.assertTrue(route)
        self.assertFalse(_satin_route_covers_interior(broad, route, .1))

        smaller_fill = np.zeros((74, 80), np.uint8)
        cv2.ellipse(smaller_fill, (39, 36), (35, 31), 0, 0, 360, 1, -1)
        self.assertFalse(_satin_route_covers_interior(smaller_fill, [(12, 29), (66, 29)], .1))

        curved = np.zeros_like(broad)
        cv2.ellipse(curved, (80, 70), (54, 42), 0, 28, 300, 1, 18)
        route = satin_route(curved, .1, min_width_mm=0)
        self.assertTrue(route)
        self.assertTrue(_satin_route_covers_interior(curved, route, .1))

    def test_wide_fill_starts_with_sparse_cross_angle_underlay_clear_of_cutout(self):
        outline = ((0, 0), (28, 0), (28, 26), (0, 26))
        cutout = ((11, 8), (17, 8), (17, 18), (11, 18))
        broad = Shape(1, "TATAMI", "#B8CF61", outline, (cutout,), angle=0)
        underlay = _tatami_underlay_paths(broad)
        self.assertTrue(underlay)
        paths = _shape_stitch_paths(broad, 0.40)
        first_cover = _tatami_blocks_mm(outline, (cutout,), 0, 0.40, protect_turns=True)[0][0]
        before_cover = []
        for path in paths:
            first_row = np.flatnonzero(np.all(np.asarray(path) == first_cover, axis=1))
            if len(first_row):
                before_cover.append(path[:first_row[0] + 1])
                break
            before_cover.append(path)
        expected_points = np.concatenate(underlay)
        stitch_points = np.concatenate(before_cover)

        def follows(points):
            actual = iter(stitch_points)
            return all(any(np.array_equal(point, candidate) for candidate in actual) for point in points)

        self.assertTrue(follows(expected_points) or follows(expected_points[::-1]))
        self.assertGreater(sum(map(len, paths)) - len(stitch_points), len(expected_points))
        for path in before_cover:
            for a, b in zip(path[:-1], path[1:]):
                x, y = np.linspace(a, b, 21).T
                self.assertFalse(((x > 11) & (x < 17) & (y > 8) & (y < 18)).any())
        delta = np.concatenate([np.diff(path, axis=0) for path in underlay])
        self.assertGreater((np.abs(delta[:, 1]) > 1).sum(), (np.abs(delta[:, 0]) > 1).sum())
        for path in underlay:
            for a, b in zip(path[:-1], path[1:]):
                point = np.linspace(a, b, 21)
                x, y = point.T
                self.assertTrue(((x >= 0.65) & (x <= 27.35) & (y >= 0.65) & (y <= 25.35)).all())
                self.assertFalse(((x > 10.35) & (x < 17.65) & (y > 7.35) & (y < 18.65)).any())

        strip = Shape(2, "TATAMI", "#86A443", ((0, 0), (30, 0), (30, 3), (0, 3)))
        self.assertEqual([], _tatami_underlay_paths(strip))
        self.assertTrue(_shape_stitch_paths(strip, 0.40))

    def test_v2_fabric_presets_and_small_underlay_threshold(self):
        self.assertEqual({"Cotton", "Pique", "Jersey", "Denim", "Fleece", "Terry"}, set(FABRIC_PRESETS))
        small_square = Shape(10, "TATAMI", "#2DA44E", ((0, 0), (5.5, 0), (5.5, 5.5), (0, 5.5)), (), angle=0)
        underlay = _tatami_underlay_paths(small_square)
        self.assertTrue(underlay)

        rect = Shape(11, "TATAMI", "#0969DA", ((0, 0), (20, 0), (20, 20), (0, 20)), (), angle=0)
        with tempfile.TemporaryDirectory() as tmp:
            pes_path = Path(tmp) / "preset.pes"
            for name, profile in FABRIC_PRESETS.items():
                with self.subTest(fabric=name):
                    export_pes([rect], pes_path, fabric_profile=name,
                               region_settings={11: StitchSettings(underlay=False)})
                    info = inspect_pes(pes_path)
                    ys = sorted({a[1] for _, a, b in info["segments"]
                                 if a[1] == b[1] and abs(a[0] - b[0]) > 1.0})
                    measured = (ys[-1] - ys[0]) / (len(ys) - 1)
                    self.assertAlmostEqual(profile.tatami_spacing_mm, measured, delta=0.02)
                    self.assertEqual(0, info["trims"])
                    self.assertEqual(0, info["zero_len_stitches"])
                    self.assertLessEqual(info["max_stitch_mm"], 6.8)

    def test_qa01_edge_travel_zero_trims_around_hole_and_concave_notch(self):
        sq_hole = Shape(
            20, "TATAMI", "#1F6FEB",
            ((0, 0), (30, 0), (30, 30), (0, 30)),
            (((10, 10), (20, 10), (20, 20), (10, 20)),),
            angle=0,
        )
        c_shape = Shape(
            21, "TATAMI", "#E5534B",
            ((0, 0), (26, 0), (26, 8), (8, 8), (8, 18), (26, 18), (26, 26), (0, 26)),
            (),
            angle=0,
        )
        with tempfile.TemporaryDirectory() as tmp:
            for label, shape, forbidden in (
                ("hole", sq_hole, (10.05, 19.95, 10.05, 19.95)),
                ("c_notch", c_shape, (8.5, 26.0, 8.1, 17.9)),
            ):
                with self.subTest(shape=label):
                    pes_path = Path(tmp) / f"{label}.pes"
                    export_pes([shape], pes_path, fabric_profile="Cotton")
                    info = inspect_pes(pes_path)
                    self.assertEqual(0, info["trims"])
                    self.assertEqual(0, info["zero_len_stitches"])
                    self.assertLessEqual(info["max_stitch_mm"], 6.8)
                    x0, x1, y0, y1 = forbidden
                    for _, a, b in info["segments"]:
                        x, y = np.linspace(a, b, 21).T
                        self.assertFalse(((x > x0) & (x < x1) & (y > y0) & (y < y1)).any())

    def test_qa03_pull_compensation_protects_real_holes(self):
        sq_hole = Shape(
            30, "TATAMI", "#1F6FEB",
            ((0, 0), (30, 0), (30, 30), (0, 30)),
            (((10, 10), (20, 10), (20, 20), (10, 20)),),
            angle=0,
        )
        with tempfile.TemporaryDirectory() as tmp:
            pes_path = Path(tmp) / "terry_hole.pes"
            export_pes([sq_hole], pes_path, fabric_profile="Terry")
            info = inspect_pes(pes_path)
            self.assertEqual(0, info["trims"])
            self.assertLessEqual(info["bounds_mm"][0], -0.4)
            self.assertGreaterEqual(info["bounds_mm"][2], 30.4)
            for _, a, b in info["segments"]:
                x, y = np.linspace(a, b, 21).T
                self.assertFalse(((x > 10.05) & (x < 19.95) & (y > 10.05) & (y < 19.95)).any())

    def test_satin_underlay_by_width_and_staggered_auto_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            for width_mm, mode, min_rails, expect_diag in (
                (2.2, "auto", 1, False),
                (3.6, "auto", 2, False),
                (5.5, "auto", 2, True),
                (3.6, "double_zigzag", 2, True),
            ):
                with self.subTest(width_mm=width_mm, mode=mode):
                    col = Shape(40, "SATIN", "#112233", ((0, 0), (width_mm, 0), (width_mm, 16), (0, 16)), (), angle=0)
                    pes_path = Path(tmp) / f"satin_{width_mm}_{mode}.pes"
                    export_pes([col], pes_path, satin_underlay=mode)
                    info = inspect_pes(pes_path)
                    self.assertEqual(0, info["trims"])
                    self.assertEqual(0, info["zero_len_stitches"])
                    self.assertLessEqual(info["max_stitch_mm"], 6.8)
                    first_cover = next(
                        i for i, (_, a, b) in enumerate(info["segments"])
                        if a[1] == b[1] and abs(a[0] - b[0]) >= width_mm - 0.2
                    )
                    u_segs = info["segments"][:first_cover]
                    rail_xs = {round(a[0], 1) for _, a, b in u_segs
                               if abs(a[0] - b[0]) < 0.2 and abs(a[1] - b[1]) >= 0.8}
                    self.assertGreaterEqual(len(rail_xs), min_rails)
                    has_diag = any(abs(a[0] - b[0]) >= 0.5 and abs(a[1] - b[1]) >= 0.8 for _, a, b in u_segs)
                    self.assertEqual(expect_diag, has_diag)

            wide_satin = Shape(41, "SATIN", "#8250DF", ((0, 0), (8.0, 0), (8.0, 20.0), (0, 20.0)), (), angle=0)
            pes_path = Path(tmp) / "satin_split_8mm.pes"
            export_pes([wide_satin], pes_path, fabric_profile="Cotton")
            info = inspect_pes(pes_path)
            self.assertEqual(0, info["trims"])
            self.assertEqual(0, info["zero_len_stitches"])
            self.assertLessEqual(info["max_stitch_mm"], 6.8)
            split_xs = sorted({
                round(a[0], 1) for _, a, b in info["segments"]
                if abs(a[1] - b[1]) <= 0.1 and 2.0 <= a[1] <= 18.0 and 1.0 < a[0] < 7.0
            })
            self.assertGreaterEqual(len(split_xs), 3)


if __name__ == "__main__":
    unittest.main()
