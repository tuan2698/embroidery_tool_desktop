"""Exercise the drawing worker with a fake Windows input surface."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from approved_drawing import DrawError, decode, draw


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

    def click(self, point):
        assert self.confirmed
        self.actions.append(("click", tuple(point)))

    def delay(self, seconds):
        pass


class ReviewedDrawingTests(unittest.TestCase):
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
