"""Standalone regressions for PR #1 P2 geometry/planning fixes.

Covers:
1. stitch_engine.py:572 — raster artwork with BOTH a smooth gradient and an interleaved
   luma-textured patch must run flatten_texture even when gradient_merged is True.
2. native_shapes.py:603 — run-heavy colors (which may include fills dilated under a
   prepare_borders satin outline) must sew strictly before prepared satin border colors,
   and explicit fill-under-border dilation dependencies must be respected.
"""

from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

import cv2
import numpy as np

from native_shapes import _order_colors, create_shapes
from stitch_engine import (
    _collapse_smooth_gradients,
    _segment_preview_colors,
    color_difference,
    flatten_texture,
    group_colors,
    load_model,
    preview_color_map,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
MODEL_PATH = REPO_ROOT / "models" / "loai-mui.json.gz"


def _make_gradient_and_texture_image():
    """Create a synthetic BGRA raster with a 3-band smooth yellow gradient and a 2-shade gray checkerboard."""
    image = np.zeros((160, 260, 4), dtype=np.uint8)

    # Left motif: 3 adjacent smooth yellow-orange bands (step dE ~ 6-8, total span <= 18).
    # BGR values: (45, 220, 245) -> (32, 196, 242) -> (20, 172, 238)
    bands = [
        (45, 220, 245, 255),
        (32, 196, 242, 255),
        (20, 172, 238, 255),
    ]
    for idx, bgra in enumerate(bands):
        x0 = 16 + idx * 32
        image[24:136, x0:x0 + 32] = bgra

    # Right motif: interleaved 2-shade neutral gray texture (dL ~ 12, dChroma ~ 0, dE ~ 12).
    # Isolated 2x2 speckles on a light-gray field create > 8 8-connected components
    # that vanish under morphological opening, matching raster luma texture.
    light_gray = (186, 186, 186, 255)
    dark_gray = (152, 152, 152, 255)
    image[24:136, 148:244] = light_gray
    for y in range(26, 134, 4):
        for x in range(150, 242, 4):
            image[y:y + 2, x:x + 2] = dark_gray

    return image


def _make_dilated_run_fill_and_border_image():
    """Create a synthetic BGRA motif where a run-heavy red color has a fill dilated under a #111111 border."""
    # 300x300 at 60 mm -> 0.20 mm/px.
    image = np.zeros((300, 300, 4), dtype=np.uint8)
    cream = (216, 238, 245, 255)   # #F5EED8 (BGR)
    red = (48, 48, 224, 255)       # #E03030 (BGR) - lexically AFTER #111111
    black = (17, 17, 17, 255)      # #111111 (BGR) - lexically BEFORE #E03030

    # Large cream interior body.
    cv2.rectangle(image, (44, 44), (256, 256), cream, thickness=-1)

    # Interior black fill patch slightly larger than the red fill patch (like a mascot eye/nose
    # sharing the black outline color). Under the old shared last_colors tier, this larger
    # non-route fill area caused #111111 (border) to sort BEFORE #E03030 even in non-compact mode!
    cv2.rectangle(image, (66, 62), (126, 134), black, thickness=-1)

    # Small red fill patch touching the right interior edge of the black border
    # so prepare_borders dilates this red fill beneath the #111111 border.
    cv2.rectangle(image, (216, 118), (256, 182), red, thickness=-1)

    # Three thin ~0.40 mm (2 px) red accent lines inside the cream region -> classified as RUN,
    # making #E03030 run-heavy (run_counts >= fill_counts, fill_area < 120 mm^2).
    cv2.line(image, (70, 155), (185, 155), red, thickness=2)
    cv2.line(image, (70, 185), (185, 185), red, thickness=2)
    cv2.line(image, (70, 215), (185, 215), red, thickness=2)

    # Closed ~1.6 mm (8 px) black border ring enclosing the cream + red patch -> prepare_borders route.
    cv2.rectangle(image, (40, 40), (260, 260), black, thickness=8)

    return image


def _make_two_border_dependency_image():
    """Create a motif with two border colors where #444444's fill is dilated under #111111's border."""
    image = np.zeros((300, 340, 4), dtype=np.uint8)
    cream = (216, 238, 245, 255)   # #F5EED8
    border_a = (17, 17, 17, 255)   # #111111 (lexically earlier)
    border_b = (68, 68, 68, 255)   # #444444 (lexically later, has a fill patch touching #111111 border)

    # Left framed box with #111111 border; inside it sits a #444444 fill patch touching the #111111 border.
    cv2.rectangle(image, (28, 44), (156, 256), cream, thickness=-1)
    cv2.rectangle(image, (116, 110), (156, 190), border_b, thickness=-1)
    cv2.rectangle(image, (24, 40), (160, 260), border_a, thickness=8)

    # Right framed box with #444444 border enclosing only cream (no #111111 fills touch #444444's border).
    cv2.rectangle(image, (192, 44), (312, 256), cream, thickness=-1)
    cv2.rectangle(image, (188, 40), (316, 260), border_b, thickness=8)

    return image


def _contiguous_color_blocks(shapes):
    blocks = []
    for shape in shapes:
        if not blocks or blocks[-1] != shape.color:
            blocks.append(shape.color)
    return blocks


class Pr1P2FixRegressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = load_model(MODEL_PATH)

    def test_gradient_and_luma_texture_both_flatten_on_raster(self):
        """Regression for stitch_engine.py:572 short-circuit bug."""
        image = _make_gradient_and_texture_image()

        # Reproduce the pre-fix pipeline stage-by-stage to prove the bug existed on this exact input.
        labels_pre = _segment_preview_colors(image)
        counts = np.bincount(labels_pre[labels_pre >= 0])
        palette = np.zeros((1, len(counts), 3), dtype=np.float32)
        for color in np.flatnonzero(counts):
            palette[0, color] = np.median(image[labels_pre == color, :3], axis=0) / 255
        lab = cv2.cvtColor(palette, cv2.COLOR_BGR2LAB)[0]
        groups = group_colors(counts, lambda a, b: color_difference(lab[a], lab[b]) <= 5)
        for dominant, *similar in groups:
            if similar:
                labels_pre[np.isin(labels_pre, similar)] = dominant
        counts_after = np.bincount(labels_pre[labels_pre >= 0], minlength=len(counts))
        palette_after = np.zeros((1, len(counts_after), 3), dtype=np.float32)
        for color in np.flatnonzero(counts_after):
            palette_after[0, color] = np.median(image[labels_pre == color, :3], axis=0) / 255
        lab_after = cv2.cvtColor(palette_after, cv2.COLOR_BGR2LAB)[0]

        gradient_merged = _collapse_smooth_gradients(labels_pre, lab_after, counts_after)
        self.assertTrue(gradient_merged, "Synthetic smooth gradient must trigger _collapse_smooth_gradients")
        # Under the old short-circuit (`gradient_merged or (... flatten_texture(...))`),
        # flatten_texture never ran, leaving 1 merged yellow + 2 unflattened gray shades = 3 colors.
        old_color_count = len(np.unique(labels_pre[labels_pre >= 0]))
        self.assertEqual(old_color_count, 3, "Pre-fix short-circuit left 2 unflattened gray texture shades")

        # Verify the post-fix preview_color_map collapses BOTH gradient AND texture into 2 colors.
        labels_fixed, flattened = preview_color_map(image, 80.0, 12, raster=True)
        self.assertTrue(flattened)
        fixed_colors = np.unique(labels_fixed[labels_fixed >= 0])
        self.assertEqual(
            len(fixed_colors),
            2,
            f"Expected 2 colors (1 yellow + 1 gray) after both passes, got {len(fixed_colors)}",
        )

    def test_run_heavy_dilated_fill_sews_strictly_before_satin_border(self):
        """Regression for native_shapes.py:603 shared last_colors tier."""
        image = _make_dilated_run_fill_and_border_image()
        with tempfile.TemporaryDirectory() as tmpdir:
            png_path = Path(tmpdir) / "dilated_run_fill_border.png"
            cv2.imwrite(str(png_path), image)

            for app in ("pe-design", "wilcom"):
                args = SimpleNamespace(
                    image=png_path,
                    background="auto",
                    app=app,
                    width_mm=60.0,
                    colors=6,
                    min_area_mm2=0.25,
                    stitch="auto",
                    fill_angle=None,
                    plan=True,
                    export_pes=None,
                )
                shapes, _ = create_shapes(args, self.model)

                blocks = _contiguous_color_blocks(shapes)
                self.assertEqual(len(blocks), len(set(blocks)), f"{app}: colors must stay contiguous: {blocks}")

                red_shapes = [s for s in shapes if s.color == "#E03030"]
                black_shapes = [s for s in shapes if s.color == "#111111"]
                cream_shapes = [s for s in shapes if s.color == "#F5EED8"]

                self.assertTrue(cream_shapes, f"{app}: missing cream base fill")
                self.assertTrue(
                    any(s.stitch == "RUN" for s in red_shapes) and any(s.stitch != "RUN" for s in red_shapes),
                    f"{app}: expected red to contain both RUN and fill shapes, got {[s.stitch for s in red_shapes]}",
                )
                self.assertTrue(
                    any(s.needle_path for s in black_shapes),
                    f"{app}: expected #111111 border to have a prepared satin needle_path",
                )

                # Confirm pre-fix ordering bug on this exact geometry:
                # both #111111 (border) and #E03030 (run-heavy) shared last_colors=True,
                # and #111111 had both larger non-route fill area AND earlier hex than #E03030,
                # so the pre-fix sort ordered #111111 BEFORE #E03030 in both non-compact and compact modes.
                def _non_route_area(color_shapes):
                    total = 0.0
                    for s in color_shapes:
                        if not s.needle_path and s.stitch != "RUN":
                            pts = np.asarray(s.outline, dtype=np.float32)
                            total += float(cv2.contourArea(pts))
                    return total

                black_fill_area = _non_route_area(black_shapes)
                red_fill_area = _non_route_area(red_shapes)
                self.assertGreater(black_fill_area, red_fill_area)
                pre_fix_order = sorted(
                    ["#F5EED8", "#E03030", "#111111"],
                    key=lambda c: (c in {"#111111", "#E03030"}, -{"#F5EED8": 1000.0, "#111111": black_fill_area, "#E03030": red_fill_area}[c], c),
                )
                self.assertEqual(
                    pre_fix_order,
                    ["#F5EED8", "#111111", "#E03030"],
                    f"{app}: expected pre-fix shared tier to wrongly place #111111 before #E03030",
                )

                # Post-fix guarantee: cream (Tier 0) -> red fill+run (Tier 1) -> black border (Tier 3).
                last_cream = max(i for i, s in enumerate(shapes) if s.color == "#F5EED8")
                first_red = min(i for i, s in enumerate(shapes) if s.color == "#E03030")
                last_red = max(i for i, s in enumerate(shapes) if s.color == "#E03030")
                first_black = min(i for i, s in enumerate(shapes) if s.color == "#111111")

                self.assertLess(last_cream, first_red, f"{app}: cream fill should sew before run-heavy red")
                self.assertLess(last_red, first_black, f"{app}: dilated red fill+run must sew strictly before #111111 border")

    def test_explicit_two_border_dilation_dependency_honored(self):
        """When one border color has a fill dilated under another border color, honor that edge."""
        image = _make_two_border_dependency_image()
        with tempfile.TemporaryDirectory() as tmpdir:
            png_path = Path(tmpdir) / "two_borders.png"
            cv2.imwrite(str(png_path), image)

            args = SimpleNamespace(
                image=png_path,
                background="auto",
                app="pe-design",
                width_mm=68.0,
                colors=6,
                min_area_mm2=0.25,
                stitch="auto",
                fill_angle=None,
                plan=True,
                export_pes=None,
            )
            shapes, _ = create_shapes(args, self.model)
            blocks = _contiguous_color_blocks(shapes)
            self.assertEqual(len(blocks), len(set(blocks)), f"colors must stay contiguous: {blocks}")

            self.assertTrue(any(s.needle_path for s in shapes if s.color == "#111111"))
            self.assertTrue(any(s.needle_path for s in shapes if s.color == "#444444"))

            # Even though #111111 < #444444 lexically and both are Tier 3 border colors,
            # #444444 has a fill patch dilated under #111111's border -> #444444 MUST sew before #111111.
            self.assertLess(blocks.index("#F5EED8"), blocks.index("#444444"))
            self.assertLess(blocks.index("#444444"), blocks.index("#111111"))

    def test_order_colors_tiers_and_cycle_determinism(self):
        """Unit test _order_colors for priority tiers, DAG edges, and deterministic cycle breaking."""
        # Priority order alone wants A < B < C < D, but explicit edge C -> A forces C before A.
        tiers = {"A": (3, "A"), "B": (0, "B"), "C": (1, "C"), "D": (2, "D")}
        order = _order_colors(["A", "B", "C", "D"], lambda c: tiers[c], {"C": {"A"}})
        self.assertEqual(order, ["B", "C", "D", "A"])

        # Same-tier explicit edge overrides lexical tie-break.
        same_tier = {"#111111": (3, "#111111"), "#444444": (3, "#444444")}
        order_dep = _order_colors(
            ["#111111", "#444444"],
            lambda c: same_tier[c],
            {"#444444": {"#111111"}},
        )
        self.assertEqual(order_dep, ["#444444", "#111111"])

        # Mutual cycle breaks deterministically by priority key without hanging.
        order_cycle = _order_colors(
            ["#444444", "#111111"],
            lambda c: same_tier[c],
            {"#444444": {"#111111"}, "#111111": {"#444444"}},
        )
        self.assertEqual(order_cycle, ["#111111", "#444444"])


if __name__ == "__main__":
    unittest.main()
