"""Local Windows-receipt regressions verified through machine-file readback."""

from collections import Counter
from dataclasses import asdict
from io import BytesIO
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pyembroidery as emb

from embroidery_codec import dispatch
from native_shapes import Shape, create_shapes
from pes_export import EmptyTatamiRegion, FABRIC_PRESETS, PartialPesExportBlocked, export_pes, inspect_pes
from stitch_engine import load_model


ROOT = Path(__file__).resolve().parents[1]
SVG = ROOT / "winforms/tests/MauTheu.Tests/fixtures/vi_du.svg"
COTTON = FABRIC_PRESETS["Cotton"]
SATIN_WIDTHS = (3, 5, 8, 10, 12)
BLUE, ROSE, GREEN = "#1B5A93", "#9D196B", "#10744B"
FACE, INK, DOTS = "#CB9866", "#191B2B", "#862CA0"
HOLE = (-5, -7, 5, 1)


def plan(width, stitch, model):
    options = SimpleNamespace(image=SVG, app="pe-design", width_mm=width, colors=None,
                              stitch=stitch, fill_angle=None, background="auto", min_area_mm2=.24,
                              plan=True, plan_for_pes=True, seam_overlap_mm=COTTON.seam_overlap_mm)
    return create_shapes(options, model)[0]


def synthetic_head():
    # 80 mm ear-to-ear. The clean-room geometry includes a face opening, paired
    # horns/ears/eyes and accent islands with intentional 0.2 and 0.4 mm gaps.
    face = Shape(1, "TATAMI", FACE, ((-22, -18), (22, -18), (22, 16), (-22, 16)),
                 (((-5, -7), (5, -7), (5, 1), (-5, 1)),))
    strokes = (
        ((-19, -23), (-27, -40), (-17, -33), (-14, -23)),
        ((19, -23), (27, -40), (17, -33), (14, -23)),
        ((-23, -20), (-40, -25), (-33, -17), (-24, -15)),
        ((23, -20), (40, -25), (33, -17), (24, -15)),
        ((-17, -4), (-13, -8), (-9, -4)),
        ((17, -4), (13, -8), (9, -4)),
    )
    accents = (((0, -27), (3, -27)), ((3.2, -27), (6.5, -27)), ((6.9, -27), (10.1, -27)))
    return [face, *(Shape(i, "RUN", INK, line) for i, line in enumerate(strokes, 2)),
            *(Shape(i, "RUN", DOTS, line) for i, line in enumerate(accents, 8))]


def distance_to_line(p, a, b):
    rise, run = b[1] - a[1], b[0] - a[0]
    t = min(1, max(0, ((p[0] - a[0]) * run + (p[1] - a[1]) * rise) / (rise ** 2 + run ** 2)))
    return math.dist(p, (a[0] + t * run, a[1] + t * rise))


def in_hole(point):
    x, y = point
    return HOLE[0] < x < HOLE[2] and HOLE[1] < y < HOLE[3]


def in_cover(point, strokes):
    x, y = point
    if -22.30 <= x <= 22.30 and -18.05 <= y <= 16.05 and not in_hole(point):
        return True
    return any(distance_to_line(point, a, b) <= .075 for a, b in strokes)


def trace(pattern, shapes):
    """Separate physical stitch segments from travel and report cut/stop boundaries."""
    strokes = [(a, b) for shape in shapes if shape.stitch == "RUN" for a, b in zip(shape.outline, shape.outline[1:])]
    stats = Counter(stitches=0, jumps=0, trims=0, stops=0, exposed_stitches=0,
                    hole_penetrations=0, long_jumps=0, unguarded_long_jumps=0,
                    consecutive_zero_stitches=0)
    lengths = dict(stitch_max=0.0, jump_max=0.0, jump_total=0.0)
    previous = (0.0, 0.0)
    previous_command = None
    sewn = False
    guarded = False
    exposed = []
    for index, (x, y, flags) in enumerate(pattern.stitches):
        command = flags & emb.COMMAND_MASK
        point = (x / 10, y / 10)
        distance = math.dist(previous, point)
        if command == emb.TRIM:
            stats["trims"] += 1
            guarded = True
        elif command in (emb.COLOR_CHANGE, emb.NEEDLE_SET, emb.STOP):
            stats["stops"] += 1
            guarded = True
        elif command == emb.JUMP:
            stats["jumps"] += 1
            lengths["jump_max"] = max(lengths["jump_max"], distance)
            lengths["jump_total"] += distance
            if distance > 1.8 + 1e-6:
                stats["long_jumps"] += 1
                if sewn and not guarded:
                    stats["unguarded_long_jumps"] += 1
            previous = point
        elif command == emb.STITCH:
            stats["stitches"] += 1
            if previous_command == emb.STITCH and distance < 1e-8:
                stats["consecutive_zero_stitches"] += 1
            lengths["stitch_max"] = max(lengths["stitch_max"], distance)
            count = max(1, math.ceil(distance / .04))
            samples = [(previous[0] + (point[0] - previous[0]) * step / count,
                        previous[1] + (point[1] - previous[1]) * step / count)
                       for step in range(count + 1)]
            if any(in_hole(sample) for sample in samples):
                stats["hole_penetrations"] += 1
            if distance > 0 and any(not in_cover(sample, strokes) for sample in samples):
                exposed.append((index, previous, point))
                stats["exposed_stitches"] += 1
            previous = point
            sewn = True
            guarded = False
        previous_command = command
    return {**stats, **{name: round(value, 3) for name, value in lengths.items()}, "exposed": exposed}


def invoke(action, path, document=None, options=None):
    result = dispatch({"version": 1, "command": action, "path": str(path),
                       "document": document, "options": options or {}}, [])
    return result


def vp3_native_anchors(path):
    """Decode only the VP3 design center and absolute color-block relocations."""
    stream = BytesIO(path.read_bytes())

    def skip_text():
        stream.seek(struct.unpack(">H", stream.read(2))[0], 1)

    stream.seek(6)  # signature
    skip_text()
    stream.seek(7, 1)
    skip_text()
    stream.seek(32, 1)
    center_x, center_y = struct.unpack(">ii", stream.read(8))
    stream.seek(27, 1)
    skip_text()
    stream.seek(24, 1)
    skip_text()
    count, = struct.unpack(">H", stream.read(2))
    anchors = []
    for _ in range(count):
        tag, size, x, y = struct.unpack(">3sIii", stream.read(15))
        if tag != b"\0\5\0":
            raise ValueError("Invalid VP3 color-block tag.")
        anchors.append(((center_x + x) / 1000, -(center_y + y) / 1000))
        stream.seek(size - 8, 1)
    return anchors


def export_worker(path, shapes, **options):
    counts = Counter(shape.region for shape in shapes)
    request = {"schema_version": 1, "target": "pe-design", "width_mm": 100, "height_mm": 100,
               "regions": [{"region": region, "shapes": count} for region, count in counts.items()],
               "shapes": [asdict(shape) for shape in shapes], **options}
    return subprocess.run((sys.executable, "-B", str(ROOT / "approved_drawing.py"), "--app", "pe-design",
                           "--export-pes", str(path)), input=json.dumps(request) + "\n", text=True,
                          capture_output=True, timeout=30)


class WindowsPesAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = load_model(ROOT / "models/loai-mui.json.gz")

    def test_forced_satin_blue_becomes_a_reported_centerline_at_five_small_sizes(self):
        with TemporaryDirectory() as directory:
            for width in SATIN_WIDTHS:
                with self.subTest(width_mm=width):
                    shapes = plan(width, "SATIN", self.model)
                    self.assertEqual([(s.color, s.stitch) for s in shapes],
                                     [(BLUE, "SATIN"), (ROSE, "SATIN"), (GREEN, "TATAMI")])
                    output = Path(directory) / f"small-{width}.pes"
                    diagnostics = []
                    export_pes(shapes, output, require_stitches=True, fabric_profile=COTTON, diagnostics=diagnostics)
                    self.assertEqual([(item.code, item.region, item.color, item.stitch, item.effective_stitch)
                                      for item in diagnostics],
                                     [("pes_stitch_fallback", shapes[0].region, BLUE, "SATIN", "RUN")])
                    actual = inspect_pes(output)
                    self.assertEqual(actual["color_blocks"], [BLUE, ROSE, GREEN])
                    blue = [point for color, a, b in actual["segments"] if color == BLUE for point in (a, b)]
                    self.assertTrue(blue)
                    self.assertAlmostEqual(max(x for x, _ in blue) - min(x for x, _ in blue), width, places=1)
                    self.assertLessEqual(max(y for _, y in blue) - min(y for _, y in blue), 0.1)
                    self.assertEqual(actual["zero_len_stitches"], 0)
                    self.assertLessEqual(actual["max_stitch_mm"], 6.8)

            shapes = plan(15, "SATIN", self.model)
            diagnostics = []
            export_pes(shapes, output, require_stitches=True, fabric_profile=COTTON, diagnostics=diagnostics)
            self.assertEqual(diagnostics, [])
            self.assertEqual(inspect_pes(output)["color_blocks"], [BLUE, ROSE, GREEN])

    def test_one_mm_tatami_fails_with_region_and_color_in_detailed_receipt(self):
        shapes = plan(1, "TATAMI", self.model)
        self.assertEqual([(item.color, item.stitch) for item in shapes], [(ROSE, "TATAMI")])
        with TemporaryDirectory() as directory:
            output = Path(directory) / "target.pes"
            output.write_bytes(b"existing")
            diagnostics = []
            with self.assertRaises(EmptyTatamiRegion):
                export_pes(shapes, output, require_stitches=True, fabric_profile=COTTON, diagnostics=diagnostics)
            self.assertEqual(output.read_bytes(), b"existing")
            response = export_worker(output, shapes, export_diagnostics=True)
            self.assertEqual(response.returncode, 1)
            event = json.loads(response.stdout)
            self.assertEqual((event["stage"], event["code"], event["region"], event["color"]),
                             ("failed", "pes_empty_tatami", shapes[0].region, ROSE))
            self.assertEqual(event["export_diagnostics"][0]["action"], "increase_size_or_edit_region")
            self.assertEqual(output.read_bytes(), b"existing")

    def test_omitted_objects_report_failure_or_partial_success_without_fake_stitches(self):
        tiny = ((.01, .01), (.04, .01), (.04, .04), (.01, .04))
        compact = Shape(1, "SATIN", BLUE, tiny)
        tatami = Shape(2, "TATAMI", ROSE, tiny)
        collapsed = Shape(4, "RUN", ROSE, ((.01, .01), (.04, .04)))
        valid = Shape(3, "RUN", GREEN, ((-2, -1), (3, -1)))
        with TemporaryDirectory() as directory:
            output = Path(directory) / "target.pes"
            none = export_worker(output, [compact], export_diagnostics=True)
            self.assertEqual(none.returncode, 1)
            self.assertEqual(json.loads(none.stdout)["code"], "pes_no_valid_stitches")
            self.assertFalse(output.exists())
            partial = export_worker(output, [compact, tatami, collapsed, valid],
                                    export_diagnostics=True, allow_partial_export=True)
            self.assertEqual(partial.returncode, 0, partial.stderr)
            event = json.loads(partial.stdout)
            self.assertEqual((event["stage"], event["completed"], event["partial"]), ("completed", 4, False))
            self.assertEqual([(item["code"], item["region"], item["color"], item["effective_stitch"], item["reason"])
                              for item in event["export_diagnostics"]],
                             [("pes_region_omitted", 1, BLUE, None, "no_fill_rows"),
                              ("pes_region_omitted", 2, ROSE, None, "no_fill_rows"),
                              ("pes_region_omitted", 4, ROSE, None, "no_grid_motion")])
            self.assertEqual(inspect_pes(output)["color_blocks"], [GREEN])

    def test_unedited_satin_and_run_omissions_require_explicit_operation_consent(self):
        planned = [
            Shape(1, "SATIN", BLUE, ((.01, .01), (.04, .01), (.04, .04), (.01, .04))),
            Shape(2, "RUN", ROSE, ((.01, .01), (.04, .04))),
            Shape(3, "RUN", BLUE, ((-3, -2), (3, -2))),
            Shape(4, "SATIN", GREEN, ((-2, 1), (2, 1), (2, 1.04), (-2, 1.04)), angle=90),
        ]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "new" / "target.pes"
            with patch("pes_export.write_pes", side_effect=AssertionError("Rejected export reached encoder")):
                with self.assertRaises(PartialPesExportBlocked) as rejected:
                    export_pes(planned, output)
            self.assertEqual([item.region for item in rejected.exception.diagnostics], [1, 2, 4])
            self.assertFalse(output.parent.exists())

            blocked = export_worker(output, planned)
            self.assertEqual(blocked.returncode, 1)
            self.assertFalse(output.parent.exists())
            before_consent = json.loads(blocked.stdout)
            self.assertEqual((before_consent["stage"], before_consent["code"], before_consent["region"],
                              before_consent["color"], before_consent["completed"], before_consent["partial"]),
                             ("failed", "pes_partial_export_blocked", 1, BLUE, 0, False))
            self.assertEqual([(d["region"], d["code"], d["reason"], d["effective_stitch"])
                              for d in before_consent["export_diagnostics"]],
                             [(1, "pes_region_omitted", "no_fill_rows", None),
                              (2, "pes_region_omitted", "no_grid_motion", None),
                              (4, "pes_stitch_fallback", "no_fill_rows", "RUN")])

            output.parent.mkdir()
            output.write_bytes(b"existing PES")
            companion = output.with_suffix(".edr")
            companion.write_bytes(b"existing companion")
            original = [(item.read_bytes(), item.stat().st_ino, item.stat().st_mtime_ns)
                        for item in (output, companion)]
            detailed = export_worker(output, planned, export_diagnostics=True, allow_partial_export=False)
            self.assertEqual(detailed.returncode, 1)
            self.assertEqual(json.loads(detailed.stdout), before_consent)
            self.assertEqual(set(output.parent.iterdir()), {output, companion})
            self.assertEqual([(item.read_bytes(), item.stat().st_ino, item.stat().st_mtime_ns)
                              for item in (output, companion)], original)

            accepted = export_worker(output, planned, allow_partial_export=True)
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            event = json.loads(accepted.stdout)
            self.assertEqual((event["stage"], event["completed"], event["partial"]), ("completed", 4, False))
            self.assertEqual(event["export_diagnostics"], before_consent["export_diagnostics"])
            self.assertEqual(inspect_pes(output)["color_blocks"], [BLUE, GREEN])
            self.assertEqual(companion.read_bytes(), b"existing companion")
            retry_without_consent = export_worker(output, planned)
            self.assertEqual(retry_without_consent.returncode, 1)

    def test_consent_cannot_write_an_empty_plan(self):
        planned = [Shape(1, "RUN", ROSE, ((.01, .01), (.04, .04)))]
        with TemporaryDirectory() as directory:
            output = Path(directory) / "new" / "target.pes"
            for flags in ({}, {"export_diagnostics": True}, {"allow_partial_export": True}):
                with self.subTest(flags=flags):
                    result = export_worker(output, planned, **flags)
                    self.assertEqual(result.returncode, 1)
                    event = json.loads(result.stdout)
                    self.assertEqual((event["code"], event["region"], event["color"]),
                                     ("pes_no_valid_stitches", 1, ROSE))
                    self.assertEqual(event["export_diagnostics"][0]["reason"], "no_grid_motion")
                    self.assertFalse(output.parent.exists())

    def test_consent_cannot_omit_an_explicitly_edited_region(self):
        planned = [Shape(1, "RUN", ROSE, ((.01, .01), (.04, .04))),
                   Shape(2, "RUN", GREEN, ((-2, -1), (3, -1)))]
        regions = [{"region": 1, "shapes": 1, "settings": {"spacing_mm": .5}},
                   {"region": 2, "shapes": 1}]
        with TemporaryDirectory() as directory:
            output = Path(directory) / "target.pes"
            output.write_bytes(b"existing PES")
            for consent in (False, True):
                with self.subTest(consent=consent):
                    result = export_worker(output, planned, regions=regions, allow_partial_export=consent)
                    self.assertEqual(result.returncode, 1)
                    event = json.loads(result.stdout)
                    self.assertEqual((event["code"], event["region"], event["color"]),
                                     ("pes_empty_edited_region", 1, ROSE))
                    self.assertEqual(event["export_diagnostics"][0]["reason"], "no_grid_motion")
                    self.assertEqual(output.read_bytes(), b"existing PES")

    def test_inactive_review_region_is_not_an_export_omission(self):
        planned = [Shape(3, "RUN", GREEN, ((-2, -1), (3, -1)))]
        regions = [{"region": 3, "shapes": 1}, {"region": 9, "shapes": 0, "settings": {"spacing_mm": .5}}]
        with TemporaryDirectory() as directory:
            output = Path(directory) / "target.pes"
            result = export_worker(output, planned, regions=regions)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), {"stage": "completed", "completed": 1, "partial": False})
            self.assertEqual(inspect_pes(output)["color_blocks"], [GREEN])

    def test_synthetic_head_separates_exposed_stitches_from_travel_in_machine_readback(self):
        shapes = synthetic_head()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            pes = root / "head.pes"
            export_pes(shapes, pes, fabric_profile=COTTON, require_stitches=True)
            imported = invoke("import", pes)["document"]
            for kind in ("pes", "dst", "exp", "vp3"):
                with self.subTest(kind=kind):
                    if kind == "pes":
                        target = pes
                    else:
                        target = root / f"head-{kind}.{kind}"
                        invoke("export", target, imported, {"allowLossy": True})
                    raw = emb.read(str(target))
                    if kind == "vp3":
                        # pyembroidery's stock VP3 reader skips relocations on either axis.
                        self.assertEqual(vp3_native_anchors(target)[-3:], [(0, -27), (3.2, -27), (6.9, -27)])
                        reopened = invoke("import", target)["document"]
                        raw = SimpleNamespace(stitches=[
                            (item["x"] * 10, item["y"] * 10, getattr(emb, item["cmd"]))
                            for block in reopened["blocks"] for item in block["commands"]
                        ])
                    actual = trace(raw, shapes)
                    self.assertEqual(actual["exposed"], [])
                    self.assertEqual(actual["hole_penetrations"], 0)
                    self.assertEqual(actual["consecutive_zero_stitches"], 0)
                    self.assertLessEqual(actual["stitch_max"], 6.8)
                    self.assertGreater(actual["jumps"], 2)
                    self.assertGreater(actual["jump_total"], 60)
                    self.assertEqual(actual["unguarded_long_jumps"], 0)
                    self.assertGreater(actual["trims"], 0)

    def test_layer_barrier_keeps_noncontiguous_same_color_blocks(self):
        shapes = [Shape(index, "RUN", color, ((1, y), (4, y))) for index, (color, y) in
                  enumerate(((BLUE, 1), (ROSE, 3), (BLUE, 5)), 1)]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "layer-barrier.pes"
            export_pes(shapes, path)
            result = inspect_pes(path)
            self.assertEqual(result["color_blocks"], [BLUE, ROSE, BLUE])
            self.assertEqual(result["color_changes"], 2)


if __name__ == "__main__":
    unittest.main()
