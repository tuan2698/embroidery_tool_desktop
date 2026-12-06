import unittest

import cv2
import numpy as np

from native_shapes import Shape, overlap_pes_fills, smooth_fill_seams
from pes_export import _shape_stitch_paths, _tatami_underlay_paths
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

    def test_wide_fill_starts_with_sparse_cross_angle_underlay_clear_of_cutout(self):
        outline = ((0, 0), (28, 0), (28, 26), (0, 26))
        cutout = ((11, 8), (17, 8), (17, 18), (11, 18))
        broad = Shape(1, "TATAMI", "#B8CF61", outline, (cutout,), angle=0)
        underlay = _tatami_underlay_paths(broad)
        self.assertTrue(underlay)
        paths = _shape_stitch_paths(broad, 0.40)
        for expected, first in zip(underlay, paths):
            np.testing.assert_array_equal(expected, first)
        self.assertGreater(sum(map(len, paths[len(underlay):])), sum(map(len, underlay)))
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


if __name__ == "__main__":
    unittest.main()
