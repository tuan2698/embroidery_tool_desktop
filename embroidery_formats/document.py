"""JSON v1 geometry and validation shared by the codec commands."""

import math
import re
from pathlib import Path

COMMANDS = frozenset(("STITCH", "JUMP", "TRIM", "STOP", "COLOR_CHANGE", "NEEDLE_SET", "END"))
TRANSITIONS = frozenset(("COLOR_CHANGE", "NEEDLE_SET"))
MOTION = frozenset(("STITCH", "JUMP"))
UNKNOWN_THREAD = {"rgb": None, "brand": "", "number": "", "name": "", "provenance": "unknown"}
MAX_INPUT_BYTES = 64 * 1024 * 1024


class CodecError(ValueError):
    pass


def read_bytes(path, maximum=MAX_INPUT_BYTES):
    path = Path(path)
    if not path.is_file():
        raise CodecError(f"Input is not a regular file: {path}")
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise CodecError(f"Input exceeds {maximum} bytes: {path.name}")
    return data


def number(value, label):
    if type(value) not in (int, float) or abs(value) > 1_000_000 or not math.isfinite(value):
        raise CodecError(f"{label} must be a finite number within ±1,000,000.")
    return float(value)


def integer(value, label, low, high):
    if type(value) is not int or not low <= value <= high:
        raise CodecError(f"{label} must be an integer between {low} and {high}.")
    return value


def rgb(value):
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
        raise CodecError("Thread RGB must be #RRGGBB.")
    return value.upper()


def clean_thread(value):
    if not isinstance(value, dict):
        raise CodecError("Expected a thread object.")
    thread = UNKNOWN_THREAD.copy()
    for field in ("brand", "number", "name"):
        text = value.get(field, "")
        if not isinstance(text, str) or len(text) > 1000 or any(ord(char) < 32 for char in text):
            raise CodecError(f"Invalid thread {field}.")
        thread[field] = text
    if value.get("rgb") is not None:
        thread["rgb"] = rgb(value["rgb"])
        origin = value.get("provenance", "assigned")
        if origin not in ("native_rgb", "native_palette", "companion", "assigned"):
            origin = "assigned"
        thread["provenance"] = origin
    if value.get("paletteIndex") is not None:
        thread["paletteIndex"] = integer(value["paletteIndex"], "Palette index", 0, 4096)
    return thread


def clean_hoop(value):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise CodecError("Expected an explicit hoop object or null.")
    hoop = {field: number(value.get(field), field) for field in ("widthMm", "heightMm")}
    if min(hoop.values()) <= 0:
        raise CodecError("Hoop dimensions must be positive.")
    return hoop


def command(name, point, needle=None):
    value = {"cmd": name, "x": point[0], "y": point[1]}
    if needle is not None:
        value["needle"] = needle
    return value


def xy(value):
    return value["x"], value["y"]


def bounds(points):
    iterator = iter(points)
    initial = next(iterator, None)
    if initial is None:
        return None
    xmin, ymin = initial
    xmax, ymax = initial
    for x, y in iterator:
        xmin, ymin = min(xmin, x), min(ymin, y)
        xmax, ymax = max(xmax, x), max(ymax, y)
    return [xmin, ymin, xmax, ymax]


def machine_points(blocks):
    for block in blocks:
        for item in block["commands"]:
            if item["cmd"] in MOTION:
                yield xy(item)


def outline_points(layers):
    for layer in layers:
        for ring in layer["rings"]:
            yield from ring


def make_document(source, threads, blocks, *, hoop=None, layers=None):
    layers = layers or []
    points = machine_points(blocks) if blocks else outline_points(layers)
    return {"sourceFormat": source, "threads": threads, "blocks": blocks,
            "boundsMm": bounds(points), "hoop": hoop, "outlineLayers": layers}


def clean_document(value):
    if not isinstance(value, dict):
        raise CodecError("Expected a document object.")
    source = value.get("sourceFormat", "")
    if not isinstance(source, str):
        raise CodecError("sourceFormat must be a string.")
    threads = [clean_thread(item) for item in list_field(value, "threads")]
    blocks = []
    for block in list_field(value, "blocks"):
        thread = integer(block.get("thread"), "Block thread index", 0, len(threads) - 1)
        commands = []
        for index, item in enumerate(list_field(block, "commands")):
            name = item.get("cmd")
            if not isinstance(name, str) or name not in COMMANDS:
                raise CodecError(f"Unknown machine command: {name!r}.")
            if name in TRANSITIONS and index:
                raise CodecError("Put COLOR_CHANGE and NEEDLE_SET at the start of a block.")
            point = tuple(number(item.get(axis), axis) for axis in ("x", "y"))
            needle = integer(item.get("needle"), "Needle", 1, 254) if name == "NEEDLE_SET" else None
            commands.append(command(name, point, needle))
        if not commands or any(item["cmd"] == "END" for item in commands[:-1]):
            raise CodecError("Each block needs commands and END may appear only at its end.")
        saved = {"thread": thread, "commands": commands}
        entry = block.get("entry")
        if entry is not None:
            if not isinstance(entry, (tuple, list)) or len(entry) != 2:
                raise CodecError("Block entry requires two coordinates.")
            saved["entry"] = [number(axis, "Block entry") for axis in entry]
        blocks.append(saved)

    layers = []
    for layer in list_field(value, "outlineLayers"):
        thread = integer(layer.get("thread"), "Outline thread index", 0, len(threads) - 1)
        rings = []
        for ring in list_field(layer, "rings", None):
            if not isinstance(ring, list):
                raise CodecError("Each outline ring must be an array of points.")
            points = []
            for point in ring:
                if not isinstance(point, (list, tuple)) or len(point) != 2:
                    raise CodecError("Each outline point requires two coordinates.")
                points.append(tuple(number(axis, "Outline coordinate") for axis in point))
            if len(set(points)) < 3:
                raise CodecError("Each outline ring needs at least three distinct points.")
            rings.append(points)
        if not rings:
            raise CodecError("An outline layer needs at least one ring.")
        layers.append({"thread": thread, "rings": rings})
    return make_document(source, threads, blocks, hoop=clean_hoop(value.get("hoop")), layers=layers)


def list_field(value, name, element_type=dict):
    items = value.get(name, [])
    if not isinstance(items, list) or (element_type and any(not isinstance(item, element_type) for item in items)):
        raise CodecError(f"Invalid {name} array.")
    return items


def warn(warnings, detail):
    if detail not in warnings:
        warnings.append(detail)
