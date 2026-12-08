"""Consume the reviewed WinForms plan for native drawing or PES transfer."""

import argparse
from dataclasses import asdict
from collections import Counter
import ctypes
from ctypes import wintypes as w
import json
import math
import os
import re
import sys
import threading
import time
from types import SimpleNamespace

from native_shapes import Shape, draw_positions
from windows_apps import APPS, AutomationError, Windows, draw_object, drawing_style, read_profile

MAX_OBJECTS = 350
MAX_POINTS = 10_000
MAX_PES_OBJECTS = 1_000
MAX_PES_POINTS = 50_000
MAX_REQUEST_BYTES = 2 * 1024 * 1024
STITCHES = {"RUN", "SATIN", "TATAMI"}


class DrawError(AutomationError):
    def __init__(self, code, detail="", **parameters):
        super().__init__(detail or code, code)
        self.parameters = parameters


def number(value, minimum, maximum):
    if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise DrawError("invalid_plan")
    return value


def points(source, minimum, width, height, limit=MAX_POINTS):
    if (not isinstance(source, list) or not minimum <= len(source) <= limit
            or any(not isinstance(point, list) or len(point) != 2 for point in source)):
        raise DrawError("invalid_plan")
    return tuple((number(point[0], -width / 2 - 0.01, width / 2 + 0.01),
                  number(point[1], -height / 2 - 0.01, height / 2 + 0.01))
                 for point in source)


def decode(request, target, *, for_export=False):
    if request["schema_version"] != 1 or request["target"] != target:
        raise DrawError("invalid_plan")
    width = number(request["width_mm"], 0.01, 400)
    height = number(request["height_mm"], 0.01, 400)
    options = None
    if not for_export:
        frame = request["frame_mm"]
        if not isinstance(frame, list) or len(frame) != 2:
            raise DrawError("frame_invalid")
        frame = tuple(number(value, 1, 800) for value in frame)
        if frame[0] <= width or frame[1] <= height:
            raise DrawError("frame_invalid")
        angle_only = request["wilcom_angle_only"]
        if type(angle_only) is not bool or (angle_only and target != "wilcom"):
            raise DrawError("invalid_plan")
        options = SimpleNamespace(app=target, frame=frame, wilcom_angle_only=angle_only)
    wire_shapes = request["shapes"]
    if not isinstance(wire_shapes, list) or not wire_shapes:
        raise DrawError("invalid_plan")
    max_objects, max_points = (MAX_PES_OBJECTS, MAX_PES_POINTS) if for_export else (MAX_OBJECTS, MAX_POINTS)
    if len(wire_shapes) > max_objects:
        raise DrawError("plan_limit")

    shapes = []
    total = 0
    for item in wire_shapes:
        region, stitch, color, angle = (item[key] for key in ("region", "stitch", "color", "angle"))
        if type(region) is not int or region < 1 or stitch not in STITCHES or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            raise DrawError("invalid_plan")
        number(angle, 0, 180)
        if angle == 180:
            raise DrawError("invalid_plan")
        outline = points(item["outline"], 2 if stitch == "RUN" else 3, width, height, max_points)
        holes = tuple(points(hole, 3, width, height, max_points) for hole in item["holes"])
        path = item.get("needle_path", [])
        if not isinstance(path, list) or (path and stitch != "SATIN"):
            raise DrawError("invalid_plan")
        needle_path = points(path, 2, width, height, max_points) if path else ()
        if holes and (stitch == "RUN" or (not for_export and target == "pe-design" and not needle_path)):
            raise DrawError("invalid_plan")
        total += len(outline) + sum(map(len, holes)) + len(needle_path)
        if total > max_points:
            raise DrawError("plan_limit")
        shapes.append(Shape(region, stitch, color.upper(), outline, holes, angle, needle_path=needle_path))

    counts = Counter(shape.region for shape in shapes)
    declarations = request["regions"]
    if not isinstance(declarations, list):
        raise DrawError("invalid_plan")
    declared = {}
    for entry in declarations:
        region, count = entry["region"], entry["shapes"]
        if type(region) is not int or region < 1 or type(count) is not int or count < 0 or region in declared:
            raise DrawError("invalid_plan")
        if not for_export and entry.get("settings") is not None:
            raise DrawError("invalid_plan")
        declared[region] = count
    if {region: count for region, count in declared.items() if count} != counts:
        raise DrawError("invalid_plan")
    return shapes, options


def pes_region_settings(shapes, regions):
    from pes_export import StitchSettings

    stitches = {shape.region: shape.stitch for shape in shapes}
    overrides = {}
    for entry in regions:
        settings = entry.get("settings")
        if settings is None:
            continue
        region = entry["region"]
        stitch = stitches.get(region)
        if not isinstance(settings, dict) or stitch is None:
            raise DrawError("invalid_plan")
        spacing = settings.get("spacing_mm")
        pull = settings.get("pull_compensation_mm")
        if pull is not None:
            number(pull, 0, 1)
        underlay = settings.get("underlay")
        angle = settings.get("angle_degrees")
        progression = settings.get("progression", "auto")
        if spacing is not None:
            minimum, maximum = (0.40, 6) if stitch == "RUN" else (0.20, 2)
            number(spacing, minimum, maximum)
        if (underlay is not None and type(underlay) is not bool
                or angle is not None and number(angle, 0, 180) == 180
                or progression not in ("auto", "left_to_right", "top_to_bottom")
                or progression != "auto" and angle is not None
                or stitch == "RUN" and (pull not in (None, 0) or underlay is not None
                                        or angle is not None or progression != "auto")):
            raise DrawError("invalid_plan")
        overrides[region] = StitchSettings(spacing, pull, underlay, angle, progression)
    return overrides


def style_bindings(profile, target, shapes):
    try:
        _, width, height, _ = profile["signature"]

        def valid(points):
            return (isinstance(points, list) and 1 <= len(points) <= 24
                    and all(isinstance(point, list) and len(point) == 2
                            and all(type(value) is int for value in point)
                            and 0 <= point[0] < width and 0 <= point[1] < height for point in points))

        tools = profile["tools"]
        colors = profile["colors"]
        steps = []
        for shape in shapes:
            tool_name, kind = drawing_style(target, shape)
            tool = tools.get(tool_name)
            if not valid(tool):
                raise DrawError("calibration_missing")
            thread = colors[kind].get(shape.color)
            if not valid(thread):
                raise DrawError("color_missing", color=shape.color, kind=kind)
            steps.append((tool, thread))
        return steps
    except (KeyError, TypeError, AttributeError) as error:
        raise DrawError("calibration_missing") from error


class ReviewedWindows(Windows):
    def __init__(self, cancelled):
        super().__init__()
        self.cancelled = cancelled

    def next_hotkey(self):
        self.check_cancelled()
        return super().next_hotkey()

    def check_cancelled(self):
        if self.cancelled.is_set():
            raise DrawError("stopped")

    def await_key(self, key, guard=True):
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            if guard:
                self.guard()
            if self.next_hotkey() == key:
                return
            time.sleep(0.03)
        raise DrawError("confirmation_timeout")

    def capture(self, profile):
        self.window = self.u.GetForegroundWindow()
        if (not self.window or not self.u.IsWindowVisible(self.window)
                or self.class_name(self.window) != profile["window_class"]
                or not re.search(profile["title_pattern"], self.title(self.window), re.IGNORECASE)
                or self.executable(self.window) != profile["signature"][0]):
            raise DrawError("target_window")
        self.window_pid = self.process(self.window)
        self.exe = self.executable(self.window)
        self.window_size = self.size()
        self.window_origin = self.to_screen((0, 0))
        self.window_dpi = self.u.GetDpiForWindow(self.window)
        self.document_title = self.design_title()
        if self.signature() != profile["signature"] or self.installation() != profile.get("installation"):
            raise DrawError("calibration_mismatch")

    def design_title(self):
        return self.title(self.window).replace("*", "").strip()

    def guard(self):
        self.check_cancelled()
        if (self.u.GetForegroundWindow() != self.window or self.process(self.window) != self.window_pid
                or self.design_title() != self.document_title):
            raise DrawError("focus_lost")
        if (self.size() != self.window_size or self.to_screen((0, 0)) != self.window_origin
                or self.u.GetDpiForWindow(self.window) != self.window_dpi):
            raise DrawError("window_moved")

    def click(self, point, canvas=False):
        self.guard()
        if not canvas and self.is_canvas(point):
            raise DrawError("calibration_mismatch")
        if not canvas:
            x, y = point
            width, height = self.window_size
            if not 0 <= x < width or not 0 <= y < height:
                raise DrawError("calibration_mismatch")
        super().click(point, canvas=canvas)


def draw(review, prepared, api, emit):
    shapes, options = prepared
    target = options.app
    try:
        profile = read_profile(target, required=False)
        signature = profile["signature"] if profile else None
        if (not isinstance(signature, list) or len(signature) != 4 or not profile.get("installation")
                or not profile.get("window_class") or profile["window_class"] == "#32770"):
            raise DrawError("calibration_missing")
        re.compile(profile["title_pattern"])
        bindings = style_bindings(profile, target, shapes)
    except (OSError, KeyError, ValueError, TypeError, re.error) as error:
        raise DrawError("calibration_missing") from error

    # The user selects the target by marking the first corner in its foreground window.
    emit("mark_top_left")
    api.await_key(8, guard=False)
    api.capture(profile)
    api.guard()
    corners = list(api.cursor())
    emit("mark_bottom_right")
    api.await_key(8)
    corners.extend(api.cursor())
    try:
        positioned = draw_positions(shapes, review, corners, *options.frame)
        api.mark_canvas(corners)
    except (ValueError, AutomationError) as error:
        raise DrawError("frame_invalid", str(error)) from error

    emit("confirm_blank")
    api.await_key(9)
    api.guard()
    for ((shape, outline, holes), (tool, thread)) in zip(positioned, bindings):
        api.guard()
        emit("drawing", region=shape.region, partial=True)
        api.press("esc")
        for point in (*tool, *thread):
            api.click(point)
        draw_object(api, target, shape, outline, holes, corners, options.wilcom_angle_only)
        emit("object_sent")
        api.delay(0.22)
    api.press("esc")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", required=True, choices=APPS)
    parser.add_argument("--export-pes")
    args = parser.parse_args()
    target = args.app
    completed = 0
    partial = False

    def emit(stage, **values):
        nonlocal completed, partial
        if stage == "object_sent":
            completed += 1
            partial = False
        partial = values.pop("partial", partial)
        print(json.dumps({"stage": stage, "completed": completed, "partial": partial, **values}), flush=True)

    try:
        if sys.platform != "win32" and not args.export_pes:
            raise DrawError("windows_required")
        line = sys.stdin.buffer.readline(MAX_REQUEST_BYTES + 1)
        if not line.endswith(b"\n") or len(line) > MAX_REQUEST_BYTES:
            raise DrawError("invalid_plan")
        try:
            review = json.loads(line)
            prepared = decode(review, target, for_export=args.export_pes is not None)
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            raise DrawError("invalid_plan") from error

        if args.export_pes is not None:
            try:
                from pes_export import (
                    DEFAULT_ROW_STEP_MM,
                    DEFAULT_SATIN_STEP_MM,
                    UNDERLAY_ROW_MM,
                    EmptyEditedRegion,
                    EmptyTatamiRegion,
                    NoValidPesStitches,
                    export_pes,
                )
            except ModuleNotFoundError as error:
                raise DrawError("pes_export_unavailable") from error
            shapes = prepared[0]
            spacing = review.get("tatami_row_spacing_mm")
            if spacing is not None:
                number(spacing, 0.25, 0.60)
            satin_spacing = review.get("satin_row_spacing_mm")
            if satin_spacing is not None:
                number(satin_spacing, 0.25, 0.60)
            pull_comp = review.get("pull_compensation_mm")
            if pull_comp is not None:
                number(pull_comp, 0.0, 1.0)
            underlay_spacing = review.get("underlay_row_spacing_mm")
            if underlay_spacing is not None:
                number(underlay_spacing, 1.2, 3.0)
            underlay_angle_offset = review.get("underlay_angle_offset_deg")
            if underlay_angle_offset is not None:
                if type(underlay_angle_offset) not in (int, float) or underlay_angle_offset not in (45, 90):
                    raise DrawError("invalid_plan")
            satin_underlay = review.get("satin_underlay")
            if satin_underlay is not None:
                if (not isinstance(satin_underlay, str)
                        or satin_underlay not in ("auto", "center", "edge", "edge_zigzag", "double_zigzag")):
                    raise DrawError("invalid_plan")
            detailed_diagnostics = review.get("export_diagnostics", False)
            allow_partial = review.get("allow_partial_export", False)
            if (type(detailed_diagnostics) is not bool or type(allow_partial) is not bool
                    or allow_partial and not detailed_diagnostics):
                raise DrawError("invalid_plan")
            settings = pes_region_settings(shapes, review["regions"])
            diagnostics = []

            def diagnostic_fields():
                return {"export_diagnostics": [asdict(diagnostic) for diagnostic in diagnostics]} if diagnostics else {}

            try:
                export_pes(
                    shapes,
                    args.export_pes,
                    require_stitches=True,
                    tatami_row_spacing_mm=DEFAULT_ROW_STEP_MM if spacing is None else spacing,
                    satin_row_spacing_mm=DEFAULT_SATIN_STEP_MM if satin_spacing is None else satin_spacing,
                    default_pull_compensation_mm=0.0 if pull_comp is None else pull_comp,
                    underlay_row_spacing_mm=UNDERLAY_ROW_MM if underlay_spacing is None else underlay_spacing,
                    underlay_angle_offset_deg=90.0 if underlay_angle_offset is None else float(underlay_angle_offset),
                    satin_underlay="auto" if satin_underlay is None else satin_underlay,
                    region_settings=settings,
                    diagnostics=diagnostics,
                    allow_partial=allow_partial,
                )
            except (EmptyTatamiRegion, EmptyEditedRegion, NoValidPesStitches) as error:
                code = {
                    EmptyTatamiRegion: "pes_empty_tatami",
                    EmptyEditedRegion: "pes_empty_edited_region",
                    NoValidPesStitches: "pes_no_valid_stitches",
                }[type(error)]
                fields = {"region": error.region} if hasattr(error, "region") else {}
                if diagnostics and detailed_diagnostics:
                    fields.update(diagnostic_fields(), color=diagnostics[-1].color)
                raise DrawError(code, str(error), **fields) from error
            completed = len(shapes)
            receipt = {"tatami_row_spacing_mm": spacing} if spacing is not None else {}
            if settings:
                receipt["edited_region_count"] = len(settings)
            receipt.update(diagnostic_fields())
            emit("completed", **receipt)
            return 0

        cancelled = threading.Event()

        def listen():
            try:
                os.read(sys.stdin.fileno(), 1)
            finally:
                cancelled.set()

        threading.Thread(target=listen, daemon=True).start()
        with ReviewedWindows(cancelled) as api:
            draw(review, prepared, api, emit)
        emit("completed")
        return 0
    except AutomationError as error:
        if error.code == "stopped":
            emit("stopped")
            return 0
        emit("failed", code=error.code, **getattr(error, "parameters", {}))
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, ValueError, TypeError, KeyError) as error:
        emit("failed", code="automation_failed")
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
