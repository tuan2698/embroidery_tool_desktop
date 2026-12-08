"""Exercise the drawing worker with a fake Windows input surface."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from approved_drawing import DrawError, ReviewedWindows, decode, draw


PLAN = {
    "schema_version": 1,
    "target": "wilcom",
    "width_mm": 80.5,
    "height_mm": 60,
    "frame_mm": [100, 100],
    "wilcom_angle_only": False,
    "regions": [{"region": 7, "shapes": 2}],
    "shapes": [
        {"region": 7, "stitch": "TATAMI", "color": "#123456", "angle": 35,
         "outline": [[-12.25, 3], [8, 7], [8, -6]],
         "holes": [[[-3.5, 1], [0, 0], [1, 3]]]},
        {"region": 7, "stitch": "TATAMI", "color": "#123456", "angle": 35,
         "outline": [[-1, 5], [2, 8], [12, 5]], "holes": []},
    ],
}

PROFILE = {
    "signature": ["fake.exe", 700, 700, 96],
    "installation": ["fake.exe", 42, 10],
    "window_class": "fake",
    "title_pattern": "fake",
    "tools": {"TATAMI": [[30, 25]]},
    "colors": {"fill": {"#123456": [[50, 25]]}, "run": {}},
}


class Surface:
    def __init__(self, deny_confirmation=False):
        self.marks = iter([(100, 100), (500, 500)])
        self.actions = []
        self.confirmed = False
        self.deny_confirmation = deny_confirmation

    def await_key(self, key, guard=True):
        self.actions.append(("key", key))
        if key == 9:
            if self.deny_confirmation:
                raise DrawError("focus_lost")
            self.confirmed = True

    def capture(self, profile):
        assert profile["installation"] == PROFILE["installation"]
        self.actions.append(("capture",))

    def guard(self):
        pass

    def cursor(self):
        return next(self.marks)

    def mark_canvas(self, corners):
        assert corners == [100, 100, 500, 500]
        self.actions.append(("canvas",))

    def press(self, key):
        assert self.confirmed
        self.actions.append(("press", key))

    def click(self, point, canvas=False):
        assert self.confirmed
        self.actions.append(("canvas_click" if canvas else "click", tuple(point)))

    def delay(self, seconds):
        pass


class ReviewedDrawingTests(unittest.TestCase):
    def test_export_keeps_short_jump_but_trims_long_gap(self):
        from native_shapes import Shape
        from pes_export import export_pes, inspect_pes

        lines = [Shape(i, "RUN", "#123456", ((start, 0), (end, 0)))
                 for i, (start, end) in enumerate(((0, 4), (5, 9), (14, 18)), 1)]
        with TemporaryDirectory() as directory:
            output = Path(directory) / "short-jumps.pes"
            export_pes(lines, output)
            reopened = inspect_pes(output)
            self.assertGreaterEqual(reopened["jumps"], 2)
            self.assertEqual(1, reopened["trims"])

    def test_fill_progresses_on_the_selected_axis_without_breaking_at_rectangle_edges(self):
        from native_shapes import Shape
        from pes_export import StitchSettings, export_pes, inspect_pes

        fill = Shape(7, "TATAMI", "#123456", ((-24, -16), (24, -16), (24, 16), (-24, 16)))
        with TemporaryDirectory() as directory:
            output = Path(directory) / "progressive-fill.pes"
            for progression, axis in (("left_to_right", 0), ("top_to_bottom", 1)):
                with self.subTest(progression=progression):
                    export_pes([fill], output, region_settings={
                        7: StitchSettings(underlay=False, progression=progression),
                    })
                    result = inspect_pes(output)
                    self.assertEqual(0, result["trims"])
                    rows = list(dict.fromkeys(start[axis] for _, start, end in result["segments"]
                                              if start[axis] == end[axis]))
                    self.assertGreater(len(rows), 50)
                    self.assertEqual(sorted(rows), rows)
                    export_pes([fill], output, region_settings={
                        7: StitchSettings(underlay=True, progression=progression),
                    })
                    self.assertEqual(0, inspect_pes(output)["trims"])

    def test_reviewed_pes_exports_without_a_window_or_frame(self):
        from pes_export import inspect_pes

        worker = Path(__file__).resolve().parents[2] / "approved_drawing.py"
        review = deepcopy(PLAN)
        review["target"] = "pe-design"
        del review["frame_mm"]
        del review["wilcom_angle_only"]

        with TemporaryDirectory() as directory:
            destination = Path(directory) / "approved.pes"
            result = subprocess.run(
                [sys.executable, "-B", str(worker), "--app", "pe-design", "--export-pes", str(destination)],
                input=json.dumps(review) + "\n", text=True, capture_output=True, check=True, timeout=30,
            )
            self.assertEqual({"stage": "completed", "completed": 2, "partial": False}, json.loads(result.stdout))
            summary = inspect_pes(destination)
            self.assertEqual(["#123456"], summary["threads"])
            self.assertGreater(summary["stitches"], 0)
            self.assertLess(summary["width_mm"], review["width_mm"])

    def test_preset_spacing_is_present_in_reopened_pes_stitch_rows(self):
        from pes_export import inspect_pes

        worker = Path(__file__).resolve().parents[2] / "approved_drawing.py"
        review = deepcopy(PLAN)
        review["regions"][0]["shapes"] = 1
        review["shapes"] = [dict(review["shapes"][0], angle=0, holes=[],
                                 outline=[[-10, -9], [10, -9], [10, 9], [-10, 9]])]

        with TemporaryDirectory() as directory:
            output = Path(directory) / "approved.pes"
            for target in ("wilcom", "pe-design"):
                command = [sys.executable, "-B", str(worker), "--app", target, "--export-pes", str(output)]
                review["target"] = target
                for spacing, row_count in ((0.40, 45), (0.45, 39), (0.50, 35)):
                    with self.subTest(target=target, spacing=spacing):
                        review["tatami_row_spacing_mm"] = spacing
                        result = subprocess.run(command, input=json.dumps(review) + "\n", text=True,
                                                capture_output=True, check=True, timeout=30)
                        self.assertEqual(spacing, json.loads(result.stdout)["tatami_row_spacing_mm"])
                        segments = inspect_pes(output)["segments"]
                        first_cover = next(i for i, (_, start, end) in enumerate(segments)
                                           if start[1] == end[1] and abs(start[0]) == 10)
                        rows = sorted({start[1] for _, start, end in segments[first_cover:]
                                       if start[1] == end[1] and abs(start[0] - end[0]) >= 1})
                        self.assertEqual(row_count, len(rows))
                        # PES stores coordinates on a 0.1 mm grid. Measure across all rows.
                        self.assertAlmostEqual(spacing, (rows[-1] - rows[0]) / (len(rows) - 1), places=2)

            output.unlink()
            review["tatami_row_spacing_mm"] = 0
            result = subprocess.run(command, input=json.dumps(review) + "\n", text=True,
                                    capture_output=True, timeout=30)
            self.assertEqual(1, result.returncode)
            self.assertEqual("invalid_plan", json.loads(result.stdout)["code"])
            self.assertFalse(output.exists())

    def test_v2_fabric_spacings_and_pull_compensation_propagate_through_export(self):
        from pes_export import inspect_pes

        worker = Path(__file__).resolve().parents[2] / "approved_drawing.py"
        review = deepcopy(PLAN)
        review["target"] = "pe-design"
        del review["frame_mm"]
        del review["wilcom_angle_only"]
        review["regions"] = [{"region": 7, "shapes": 1}]
        review["shapes"] = [dict(review["shapes"][0], angle=0, holes=[],
                                 outline=[[-10, -9], [10, -9], [10, 9], [-10, 9]])]

        with TemporaryDirectory() as directory:
            output = Path(directory) / "v2.pes"
            command = [sys.executable, "-B", str(worker), "--app", "pe-design", "--export-pes", str(output)]
            for spacing in (0.35, 0.36, 0.38):
                with self.subTest(spacing=spacing):
                    payload = deepcopy(review)
                    payload["tatami_row_spacing_mm"] = spacing
                    result = subprocess.run(command, input=json.dumps(payload) + "\n", text=True,
                                            capture_output=True, check=True, timeout=30)
                    self.assertEqual(spacing, json.loads(result.stdout)["tatami_row_spacing_mm"])
                    segments = inspect_pes(output)["segments"]
                    first_cover = next(i for i, (_, start, end) in enumerate(segments)
                                       if start[1] == end[1] and abs(start[0]) == 10)
                    rows = sorted({start[1] for _, start, end in segments[first_cover:]
                                   if start[1] == end[1] and abs(start[0] - end[0]) >= 1})
                    self.assertGreater(len(rows), 40)
                    self.assertAlmostEqual(spacing, (rows[-1] - rows[0]) / (len(rows) - 1), places=2)

            # Fabric-level pull compensation propagates when region settings are absent or pull is None.
            for region_settings in (None, {"pull_compensation_mm": None, "underlay": False}):
                with self.subTest(region_settings=region_settings):
                    payload = deepcopy(review)
                    payload["tatami_row_spacing_mm"] = 0.38
                    payload["satin_row_spacing_mm"] = 0.38
                    payload["pull_compensation_mm"] = 0.40
                    payload["underlay_row_spacing_mm"] = 1.8
                    payload["underlay_angle_offset_deg"] = 45
                    payload["satin_underlay"] = "edge_zigzag"
                    payload["regions"][0]["settings"] = region_settings
                    subprocess.run(command, input=json.dumps(payload) + "\n", text=True,
                                   capture_output=True, check=True, timeout=30)
                    segments = inspect_pes(output)["segments"]
                    xs = [pt[0] for _, a, b in segments for pt in (a, b)]
                    self.assertAlmostEqual(-10.4, min(xs), places=1)
                    self.assertAlmostEqual(10.4, max(xs), places=1)

            # Explicit region pull_compensation_mm=0.0 overrides fabric-level default.
            payload = deepcopy(review)
            payload["tatami_row_spacing_mm"] = 0.38
            payload["pull_compensation_mm"] = 0.40
            payload["regions"][0]["settings"] = {"pull_compensation_mm": 0.0, "underlay": False}
            subprocess.run(command, input=json.dumps(payload) + "\n", text=True,
                           capture_output=True, check=True, timeout=30)
            xs = [pt[0] for _, a, b in inspect_pes(output)["segments"] for pt in (a, b)]
            self.assertAlmostEqual(-10.0, min(xs), places=1)
            self.assertAlmostEqual(10.0, max(xs), places=1)

            # Invalid V2 fabric settings must fail cleanly without writing output.
            for field, bad_value in (
                ("tatami_row_spacing_mm", 0.20),
                ("satin_row_spacing_mm", 0.70),
                ("pull_compensation_mm", 1.5),
                ("underlay_row_spacing_mm", 0.8),
                ("underlay_angle_offset_deg", 60),
                ("satin_underlay", "invalid"),
            ):
                with self.subTest(invalid_field=field):
                    if output.exists():
                        output.unlink()
                    bad = deepcopy(review)
                    bad[field] = bad_value
                    result = subprocess.run(command, input=json.dumps(bad) + "\n", text=True,
                                            capture_output=True, timeout=30)
                    self.assertEqual(1, result.returncode)
                    self.assertEqual("invalid_plan", json.loads(result.stdout)["code"])
                    self.assertFalse(output.exists())

    def test_preset_preserves_narrow_tatami_or_refuses_incomplete_export(self):
        from pes_export import inspect_pes

        worker = Path(__file__).resolve().parents[2] / "approved_drawing.py"
        review = deepcopy(PLAN)
        review["tatami_row_spacing_mm"] = 0.45
        review["regions"] = [{"region": 7, "shapes": 1}, {"region": 8, "shapes": 1}]
        narrow, wide = review["shapes"]
        narrow.update(angle=0, outline=[[0, -0.04], [1, -0.04], [0.5, 0.51]], holes=[])
        wide.update(region=8, color="#654321")

        with TemporaryDirectory() as directory:
            output = Path(directory) / "approved.pes"
            command = [sys.executable, "-B", str(worker), "--app", "wilcom", "--export-pes", str(output)]
            result = subprocess.run(command, input=json.dumps(review) + "\n", text=True,
                                    capture_output=True, check=True, timeout=30)
            self.assertEqual(2, json.loads(result.stdout)["completed"])
            self.assertEqual(["#123456", "#654321"], inspect_pes(output)["color_blocks"])

            output.unlink()
            for angle, outline in (
                (0, [[0, 0], [0.05, 0], [0.05, 0.60], [0, 0.60]]),
                (45, [[-0.004, -0.088], [0.088, 0.004], [0.004, 0.088], [-0.088, -0.004]]),
            ):
                with self.subTest(angle=angle):
                    narrow.update(angle=angle, outline=outline)
                    result = subprocess.run(command, input=json.dumps(review) + "\n", text=True,
                                            capture_output=True, timeout=30)
                    self.assertEqual(1, result.returncode)
                    event = json.loads(result.stdout)
                    self.assertEqual(event, {"stage": "failed", "completed": 0, "partial": False,
                                             "code": "pes_empty_tatami", "region": 7, "color": "#123456",
                                             "export_diagnostics": [{
                                                 "code": "pes_region_omitted", "region": 7, "color": "#123456",
                                                 "stitch": "TATAMI", "effective_stitch": None,
                                                 "reason": "no_fill_rows" if angle == 0 else "no_grid_motion",
                                                 "action": "increase_size_or_edit_region",
                                             }]})
                    self.assertFalse(output.exists())

    def test_region_edits_change_reopened_pes_for_both_targets(self):
        from pes_export import inspect_pes

        worker = Path(__file__).resolve().parents[2] / "approved_drawing.py"
        review = deepcopy(PLAN)
        review["tatami_row_spacing_mm"] = 0.45
        review["regions"] = [{"region": 7, "shapes": 1}, {"region": 8, "shapes": 1}]
        first, second = review["shapes"]
        first.update(angle=0, outline=[[-10, -9], [10, -9], [10, 9], [-10, 9]], holes=[])
        second.update(region=8, color="#654321", angle=0, holes=[],
                      outline=[[12, -9], [32, -9], [32, 9], [12, 9]])
        edit = {"spacing_mm": 0.80, "angle_degrees": 90, "pull_compensation_mm": 0.50, "underlay": False}

        with TemporaryDirectory() as directory:
            output = Path(directory) / "approved.pes"
            for target in ("wilcom", "pe-design"):
                with self.subTest(target=target):
                    review["target"] = target
                    command = [sys.executable, "-B", str(worker), "--app", target, "--export-pes", str(output)]

                    def export(settings):
                        review["regions"][0]["settings"] = settings
                        result = subprocess.run(command, input=json.dumps(review) + "\n", text=True,
                                                capture_output=True, check=True, timeout=30)
                        return json.loads(result.stdout), inspect_pes(output)

                    _, baseline = export(None)
                    receipt, edited = export(edit)
                    self.assertEqual(1, receipt["edited_region_count"])
                    self.assertEqual(["#123456", "#654321"], edited["threads"])
                    self.assertEqual([s for s in baseline["segments"] if s[0] == "#654321"],
                                     [s for s in edited["segments"] if s[0] == "#654321"])
                    first_segments = [(start, end) for color, start, end in edited["segments"] if color == "#123456"]
                    self.assertEqual(-9.5, min(point[1] for segment in first_segments for point in segment))
                    self.assertEqual(9.5, max(point[1] for segment in first_segments for point in segment))
                    rows = sorted({a[0] for a, b in first_segments if a[0] == b[0] and abs(a[1] - b[1]) > 1})
                    self.assertEqual(25, len(rows))
                    self.assertAlmostEqual(0.8, (rows[-1] - rows[0]) / (len(rows) - 1))
                    self.assertFalse(any(a[1] == b[1] and abs(a[0] - b[0]) > 1 for a, b in first_segments))

                    _, with_underlay = export(dict(edit, underlay=True))
                    self.assertTrue(any(color == "#123456" and a[1] == b[1] and abs(a[0] - b[0]) > 1
                                        for color, a, b in with_underlay["segments"]))

    def test_edited_satin_with_a_precomputed_path_uses_the_new_angle(self):
        from native_shapes import Shape
        from pes_export import StitchSettings, export_pes, inspect_pes

        shape = Shape(7, "SATIN", "#123456", ((-4, -2), (4, -2), (4, 2), (-4, 2)),
                      needle_path=((-4, 0), (4, 0)))
        with TemporaryDirectory() as directory:
            output = Path(directory) / "satin.pes"
            export_pes([shape], output)
            self.assertEqual(0, inspect_pes(output)["height_mm"])

            export_pes([shape], output, region_settings={
                7: StitchSettings(spacing_mm=0.80, angle_degrees=90, underlay=False),
            })
            reopened = inspect_pes(output)
            self.assertEqual(4, reopened["height_mm"])
            rows = {a[0] for _, a, b in reopened["segments"] if a[0] == b[0] and abs(a[1] - b[1]) > 2}
            self.assertEqual(9, len(rows))

    def test_wilcom_and_pe_draw_exact_shape_order_after_canvas_confirmation(self):
        for target in ("wilcom", "pe-design"):
            with self.subTest(target=target):
                review = deepcopy(PLAN)
                review["target"] = target
                if target == "pe-design":
                    review["shapes"][0]["holes"] = []
                api = Surface()
                events = []
                geometry = []

                def record(surface, app, shape, outline, holes, frame, angle_only):
                    self.assertTrue(surface.confirmed)
                    self.assertEqual(app, target)
                    geometry.append((shape, outline, holes))

                with patch("approved_drawing.read_profile", return_value=PROFILE),                         patch("approved_drawing.draw_object", side_effect=record):
                    draw(review, decode(review, target), api, lambda stage, **_: events.append(stage))

                self.assertEqual(["mark_top_left", "mark_bottom_right", "confirm_blank",
                                  "drawing", "object_sent", "drawing", "object_sent"], events)
                self.assertEqual([("key", 8), ("capture",), ("key", 8), ("canvas",), ("key", 9)],
                                 api.actions[:5])
                self.assertEqual([35, 35], [item[0].angle for item in geometry])
                self.assertEqual((251, 312), geometry[0][1][0])
                self.assertEqual((296, 320), geometry[1][1][0])
                self.assertEqual(1 if target == "wilcom" else 0, len(geometry[0][2]))

    def test_wrong_target_unsplit_pe_hole_or_malformed_point_is_refused(self):
        variants = [(PLAN, "pe-design")]
        malformed = deepcopy(PLAN)
        malformed["shapes"][0]["outline"][0] = [-12.25]
        variants.append((malformed, "wilcom"))
        unsplit = deepcopy(PLAN)
        unsplit["target"] = "pe-design"
        variants.append((unsplit, "pe-design"))
        for review, target in variants:
            with self.assertRaisesRegex(DrawError, "invalid_plan"):
                decode(review, target)

    def test_satin_needle_path_uses_line_color_and_native_adapter(self):
        for target, tool in (("wilcom", "NEEDLE_PATH"), ("pe-design", "RUN")):
            with self.subTest(target=target):
                review = deepcopy(PLAN)
                review["target"] = target
                review["regions"][0]["shapes"] = 1
                review["shapes"] = review["shapes"][:1]
                review["shapes"][0].update(stitch="SATIN", needle_path=[[-6, -3], [2, 9], [8, -3]])
                profile = deepcopy(PROFILE)
                profile["tools"][tool] = [[31, 25]]
                profile["colors"]["run"]["#123456"] = [[51, 25]]
                api = Surface()
                with patch("approved_drawing.read_profile", return_value=profile):
                    draw(review, decode(review, target), api, lambda *_args, **_values: None)
                self.assertEqual(
                    [("press", "esc"), ("click", (31, 25)), ("click", (51, 25)),
                     ("canvas_click", (276, 288)), ("canvas_click", (308, 336)), ("canvas_click", (332, 288)),
                     ("press", "enter"), ("press", "esc")],
                    api.actions[5:],
                )

    def test_window_guard_rejects_focus_document_dpi_and_cancellation_changes(self):
        api = ReviewedWindows.__new__(ReviewedWindows)
        api.cancelled = Event()
        api.window, api.window_pid = 10, 123
        api.window_size, api.window_origin, api.window_dpi = (700, 700), (0, 0), 96
        api.document_title = "Design 1"
        window = {"foreground": 10, "pid": 123, "title": "Design 1*", "dpi": 96, "origin": (0, 0)}
        api.u = SimpleNamespace(GetForegroundWindow=lambda: window["foreground"],
                                GetDpiForWindow=lambda _: window["dpi"])
        api.process = lambda _: window["pid"]
        api.title = lambda _: window["title"]
        api.size = lambda: (700, 700)
        api.to_screen = lambda _: window["origin"]
        api.guard()
        for key, value, code in (
            ("foreground", 11, "focus_lost"),
            ("pid", 234, "focus_lost"),
            ("title", "Design 2", "focus_lost"),
            ("dpi", 120, "window_moved"),
            ("origin", (100, 0), "window_moved"),
        ):
            with self.subTest(key=key):
                original = window[key]
                window[key] = value
                with self.assertRaisesRegex(DrawError, code):
                    api.guard()
                window[key] = original
        api.cancelled.set()
        with self.assertRaisesRegex(DrawError, "stopped"):
            api.guard()

    def test_missing_exact_color_and_focus_loss_before_f9_send_no_input(self):
        missing = deepcopy(PROFILE)
        missing["colors"]["fill"] = {"#123455": [[50, 25]]}
        for profile, issue in ((missing, "color_missing"), (PROFILE, "focus_lost")):
            with self.subTest(issue=issue):
                api = Surface(deny_confirmation=True)
                with patch("approved_drawing.read_profile", return_value=profile):
                    with self.assertRaisesRegex(DrawError, issue):
                        draw(PLAN, decode(PLAN, "wilcom"), api, lambda *_: None)
                self.assertFalse(api.confirmed)
                self.assertFalse(any(action[0] in ("press", "click") for action in api.actions))

    def test_stop_mid_object_does_not_report_it_sent_or_retry(self):
        api = Surface()
        events = []
        with patch("approved_drawing.read_profile", return_value=PROFILE), \
                patch("approved_drawing.draw_object", side_effect=[None, DrawError("stopped")]) as native:
            with self.assertRaisesRegex(DrawError, "stopped"):
                draw(PLAN, decode(PLAN, "wilcom"), api, lambda stage, **_: events.append(stage))
        self.assertEqual(2, native.call_count)
        self.assertEqual(1, events.count("object_sent"))
        self.assertEqual("drawing", events[-1])


if __name__ == "__main__":
    unittest.main()
