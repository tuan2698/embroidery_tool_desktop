"""Machine stream adapters for the pinned pyembroidery readers and writers."""

from io import BytesIO
import math
import struct

import pyembroidery as emb
from pyembroidery import (
    DstReader, DstWriter, ExpReader, ExpWriter, HusReader, JefReader, JefWriter,
    PecReader, PecWriter, PesReader, PesWriter, U01Reader, U01Writer, Vp3Reader,
    Vp3Writer, XxxReader, XxxWriter,
)

from .document import (
    CodecError, MOTION, TRANSITIONS, UNKNOWN_THREAD, command, integer,
    make_document, read_bytes, warn, xy,
)
from .sidecars import SIDECARS, read_sidecar, selected_sidecar, sidecar_bytes, write_outputs
from .threads import commercial_number, native_palette, nearest

READERS = {
    "dst": DstReader, "exp": ExpReader, "hus": HusReader, "jef": JefReader,
    "pec": PecReader, "pes": PesReader, "u01": U01Reader, "vp3": Vp3Reader, "xxx": XxxReader,
}
WRITERS = {
    "dst": DstWriter, "exp": ExpWriter, "jef": JefWriter, "pec": PecWriter,
    "pes": PesWriter, "u01": U01Writer, "vp3": Vp3Writer, "xxx": XxxWriter,
}
NATIVE = {getattr(emb, name): name for name in
          ("STITCH", "JUMP", "TRIM", "STOP", "COLOR_CHANGE", "NEEDLE_SET", "END")}
INDUSTRIAL = frozenset(("dst", "exp", "u01"))
JEF_HOOPS = ((110, 110), (50, 50), (140, 200), (126, 110), (200, 200))
FALLBACK_RGB = ("#1D4ED8", "#DE442F", "#0E8069", "#832194", "#9F540E", "#262626")
MAX_RECORDS = 2_000_000


class LossyConversion(CodecError):
    pass


class Utf8Text(str):
    """Supply byte lengths to upstream length-prefixed string writers."""

    def __len__(self):
        return len(self.encode("utf-8"))


def imported_thread(thread, provenance):
    if thread is None:
        return UNKNOWN_THREAD.copy()
    value = {"rgb": f"#{thread.color & 0xFFFFFF:06X}", "brand": thread.brand or "",
             "number": thread.catalog_number or "", "name": thread.description or "",
             "provenance": provenance}
    if provenance == "native_palette" and value["brand"] == "Jef":
        value["brand"] = "Janome"
    if provenance == "native_palette" and value["brand"] in ("Brother", "Janome"):
        entry = next((item for item in native_palette(value["brand"])
                      if item["number"] == value["number"] and item["name"] == value["name"]), None)
        value["number"] = ""
        if entry is not None:
            value["number"] = commercial_number(entry)
            value["paletteIndex"] = entry["index"]
    if provenance == "native_palette" and value["brand"] not in ("Brother", "Janome"):
        try:
            value["paletteIndex"] = int(value["number"])
        except ValueError:
            pass
        value["number"] = ""
    return value


def export_thread(thread):
    value = emb.EmbThread()
    value.color = int(thread["rgb"][1:], 16)
    value.description = Utf8Text(thread["name"])
    value.catalog_number = Utf8Text(thread["number"])
    value.brand = Utf8Text(thread["brand"])
    return value


class Vp3Pattern(emb.EmbPattern):
    def move_abs(self, x, y):
        x, y = round(x, 4), round(y, 4)
        if (x, y) != (self._previousX, self._previousY):
            super().move_abs(x, y)


def vp3_layout(stream):
    stream.seek(6)
    Vp3Reader.skip_vp3_string(stream)
    file_start = stream.tell()
    stream.seek(7, 1)
    Vp3Reader.skip_vp3_string(stream)
    design_start = stream.tell() + 25
    stream.seek(32, 1)
    cx, cy = struct.unpack(">ii", stream.read(8))
    stream.seek(27, 1)
    Vp3Reader.skip_vp3_string(stream)
    stream.seek(24, 1)
    Vp3Reader.skip_vp3_string(stream)
    count = struct.unpack(">H", stream.read(2))[0]
    return file_start, design_start, cx / 100, -cy / 100, count


def read_vp3(stream, total):
    _, _, cx, cy, count = vp3_layout(stream)
    pattern = Vp3Pattern()
    for index in range(count):
        start = stream.tell()
        tag, size, x, y = struct.unpack(">3sIii", stream.read(15))
        block_end = start + 7 + size
        if tag != b"\0\5\0" or block_end > total or block_end < start + 15:
            raise CodecError("Invalid VP3 color block.")
        # Upstream skips the block-start relocation on either coordinate axis.
        pattern.move_abs(round(cx + x / 100, 4), round(cy - y / 100, 4))
        stream.seek(start)
        Vp3Reader.vp3_read_colorblock(stream, pattern, cx, cy)
        if index + 1 < count:
            pattern.color_change()
        stream.seek(block_end)
    pattern.end()
    return pattern


def validate_binary(data, kind):
    lengths = {"dst": 515, "exp": 2, "hus": 43, "jef": 126, "pec": 530,
               "pes": 534, "u01": 259, "vp3": 40, "xxx": 260}
    if len(data) < lengths[kind]:
        raise CodecError(f"Incomplete {kind.upper()} file.")
    if kind == "dst" and (not data.startswith(b"LA:") or (len(data) - 512) % 3 not in (0, 1)):
        raise CodecError("Invalid DST header or stitch record size.")
    if kind == "exp" and len(data) % 2:
        raise CodecError("Incomplete EXP stitch record.")
    if kind == "pes":
        if data.startswith(b"#PEC0001"):
            return
        pec_offset = struct.unpack_from("<I", data, 8)[0]
        if not data.startswith(b"#PES") or not 12 <= pec_offset <= len(data) - 520:
            raise CodecError("Invalid PES header or PEC offset.")
    if kind == "pec" and not data.startswith(b"#PEC0001"):
        raise CodecError("Invalid PEC header.")
    if kind == "vp3" and not data.startswith(b"%vsm%\0"):
        raise CodecError("Invalid VP3 header.")
    if kind == "jef":
        offset, = struct.unpack_from("<I", data)
        count, = struct.unpack_from("<I", data, 24)
        if not 1 <= count <= 4096 or not 116 + count * 8 <= offset <= len(data) - 2:
            raise CodecError("Invalid JEF color table or stitch offset.")
    if kind == "hus":
        magic, records, colors = struct.unpack_from("<III", data)
        start, x, y = struct.unpack_from("<III", data, 20)
        if (magic not in (0x00C8AF5B, 0x00C8FC5D) or not 1 <= records <= MAX_RECORDS
                or not 1 <= colors <= 256 or not 42 + 2 * colors <= start < x < y < len(data)):
            raise CodecError("Invalid HUS header or compressed-stream offsets.")


def recognized_trims(stitches, format_name):
    """Decode known writer trim conventions without treating long travel as a cut."""
    index = 0
    previous = (0, 0)
    offsets = ((2, 2), (-2, -2), (0, 0)) if format_name == "dst" else ((0, 0),) * 3
    while index < len(stitches):
        group = stitches[index:index + 3]
        if len(group) == 3 and all(
            flag == emb.JUMP and (x - previous[0], y - previous[1]) == delta
            for (x, y, flag), delta in zip(group, offsets)
        ):
            yield (*previous, emb.TRIM)
            index += 3
            continue
        x, y, flag = stitches[index]
        yield x, y, flag
        previous = (x, y)
        index += 1


def read_machine(path, kind, warnings):
    data = read_bytes(path)
    validate_binary(data, kind)
    stream = BytesIO(data)
    try:
        if kind == "vp3":
            pattern = read_vp3(stream, len(data))
        else:
            pattern = emb.EmbPattern()
            READERS[kind].read(stream, pattern, {"trim_at": None, "trim_distance": None, "clipping": False})
    except (IndexError, TypeError, ValueError, EOFError, OverflowError, struct.error) as error:
        raise CodecError(f"Invalid {kind.upper()} data: {error}") from error
    if len(pattern.stitches) > MAX_RECORDS:
        raise CodecError("Machine file exceeds the record limit.")
    blocks = []
    current = []
    position = (0, 0)
    block_entry = position
    stitches = recognized_trims(pattern.stitches, kind) if kind in ("dst", "jef") else pattern.stitches
    for x, y, code in stitches:
        flag, _, needle, _ = emb.decode_embroidery_command(code)
        name = NATIVE.get(flag)
        point = (round(x / 10, 6), round(y / 10, 6))
        if name is None:
            warn(warnings, f"Unsupported machine instruction 0x{flag:02X} was omitted.")
            if point != position:
                current.append(command("JUMP", point))
                position = point
            continue
        if name == "JUMP" and kind in ("pec", "pes") and current and current[-1]["cmd"] == "TRIM" and point == position:
            continue
        if name in TRANSITIONS and current:
            blocks.append({"thread": len(blocks), "entry": block_entry, "commands": current})
            current = []
            block_entry = position
        # Some readers attach movement to a control byte. Keep it non-sewing.
        if name not in MOTION and point != position:
            item = command("JUMP", point)
            if name in TRANSITIONS:
                current.extend((command(name, position, needle), item))
                position = point
                continue
            current.append(item)
        current.append(command(name, point, needle if name == "NEEDLE_SET" else None))
        position = point
    if current:
        blocks.append({"thread": len(blocks), "entry": block_entry, "commands": current})
    if not any(item["cmd"] == "STITCH" for block in blocks for item in block["commands"]):
        raise CodecError("Machine file contains no readable needle stitches.")

    palette = kind in ("jef", "pec", "hus") or (kind == "pes" and data[:8] in (b"#PES0001", b"#PEC0001"))
    threads = [imported_thread(thread, "native_palette" if palette else "native_rgb")
               for thread in pattern.threadlist]
    if kind in INDUSTRIAL:
        companion = read_sidecar(path, len(blocks), warnings)
        if companion is not None:
            threads = [dict(thread, provenance="companion") for thread in companion]
        elif len(threads) != len(blocks):
            threads = []
            warn(warnings, "No usable same-stem color table. Assign thread colors before writing a color table.")
    if len(threads) != len(blocks):
        warn(warnings, "Some thread stages have no matching color record.")
    threads = (threads + [UNKNOWN_THREAD.copy() for _ in blocks])[:len(blocks)]

    hoop = None
    if kind == "jef":
        code, = struct.unpack_from("<I", data, 32)
        if code < len(JEF_HOOPS):
            width, height = JEF_HOOPS[code]
            hoop = {"widthMm": width, "heightMm": height}
        else:
            warn(warnings, f"Unrecognized native JEF hoop code {code}.")
    document = make_document(kind, threads, blocks, hoop=hoop)
    if kind == "pes":
        document["pesVersion"] = pattern.get_metadata("version")
    return document


def segment(pattern, name, position, target, limit, losses):
    dx, dy = target[0] - position[0], target[1] - position[1]
    if name == "STITCH":
        count = max(1, math.ceil(math.hypot(dx, dy) / limit))
        if count > 1:
            warn(losses, f"Stitches above {limit / 10:g} mm are split for the target format.")
    else:
        count = max(1, math.ceil(max(abs(dx), abs(dy)) / limit))
    while True:
        if len(pattern.stitches) + count >= MAX_RECORDS:
            raise CodecError("Export exceeds the machine record limit.")
        points = [(round(position[0] + dx * part / count), round(position[1] + dy * part / count))
                  for part in range(1, count + 1)]
        if name != "STITCH" or all(math.dist(a, b) <= limit for a, b in zip([position, *points], points)):
            break
        count += 1
        warn(losses, f"Stitches above {limit / 10:g} mm are split for the target format.")
    for point in points:
        pattern.add_stitch_absolute(getattr(emb, name), *point)
    return target


def target_label(path):
    # The fixed-width PEC/DST machine labels use ASCII, independently of the filesystem name.
    return "".join(char if char.isascii() and char.isalnum() else "_" for char in path.stem)[:8] or "Design"


def build_pattern(document, kind, losses):
    pattern = emb.EmbPattern()
    position = (0, 0)
    stages = []
    writer = WRITERS[kind]
    for index, block in enumerate(document["blocks"]):
        thread = document["threads"][block["thread"]]
        commands = block["commands"]
        transition = commands[0]
        needle = transition.get("needle") if transition["cmd"] == "NEEDLE_SET" else None
        if kind == "u01":
            if needle is None and index > 0:
                needle = index + 1
            if needle is not None:
                if not 1 <= needle <= 15:
                    raise CodecError("U01 supports needle numbers 1 through 15.")
                pattern.needle_change(needle)
        elif index:
            pattern.color_change()
        if needle is not None and kind != "u01":
            warn(losses, "Needle selection is represented as a color stage in the target format.")
        stages.append(thread)
        # A reordered block can begin with a stitch. The absolute start must be a relocation.
        first_motion = next((item for item in commands if item["cmd"] in MOTION), None)
        if first_motion is not None and first_motion["cmd"] == "STITCH":
            default = xy(first_motion) if index or transition["cmd"] in TRANSITIONS else (0, 0)
            entry = tuple(round(axis * 10) for axis in block.get("entry", default))
            if entry != position:
                position = segment(pattern, "JUMP", position, entry, writer.MAX_JUMP_DISTANCE, losses)
        for item in commands:
            name = item["cmd"]
            if name in MOTION:
                point = tuple(round(axis * 10) for axis in xy(item))
                if max(map(abs, point)) > 32767:
                    raise CodecError("Coordinates exceed the supported machine export range (±3276.7 mm).")
                limit = writer.MAX_STITCH_DISTANCE if name == "STITCH" else writer.MAX_JUMP_DISTANCE
                # XXX long stitch records are decoded as jumps by the upstream reader.
                if kind == "xxx" and name == "STITCH":
                    limit = 123
                position = segment(pattern, name, position, point, limit, losses)
            elif name == "STOP":
                if kind in ("dst", "exp", "xxx"):
                    warn(losses, f"{kind.upper()} encodes STOP as a color transition.")
                    pattern.color_change()
                    stages.append(thread)
                else:
                    pattern.stop()
            elif name == "TRIM":
                pattern.trim()
    pattern.end()
    return pattern, stages


def set_threads(pattern, stages, kind, version, losses):
    palette = None
    if kind == "jef":
        palette = native_palette("Janome")
    if kind == "pec" or (kind == "pes" and version == 1):
        palette = native_palette("Brother")
    indices = []
    for index, thread in enumerate(stages):
        if thread["rgb"] is None:
            if kind not in INDUSTRIAL:
                warn(losses, "Missing RGB is replaced with a display color for machine export.")
            thread = dict(thread, rgb=FALLBACK_RGB[index % len(FALLBACK_RGB)])
        if palette is not None:
            chosen = nearest(thread["rgb"], palette)
            if thread["rgb"] != chosen["rgb"]:
                warn(losses, "Thread RGB is mapped to the target machine palette.")
            indices.append(chosen["index"])
            thread = dict(thread, rgb=chosen["rgb"])
        if palette is not None:
            thread = dict(thread, brand="", number="", name="")
        if kind == "pes" and any(len(thread[field].encode("utf-8")) > 255 for field in ("name", "number", "brand")):
            raise CodecError("PES thread fields have a 255-byte UTF-8 limit.")
        pattern.add_thread(export_thread(thread))
    return indices


def precise_pec_stream(data, pattern, kind):
    """Keep the native container/graphics and encode the exact PEC travel and stitch deltas."""
    pec_start = struct.unpack_from("<I", data, 8)[0] if kind == "pes" else 8
    block = pec_start + 512
    previous_size = int.from_bytes(data[block+2:block+5], "little")
    stream = BytesIO()
    last_x = last_y = 0
    color_flag = 2
    for x, y, code in pattern.stitches:
        dx, dy = x - last_x, y - last_y
        if code == emb.STITCH:
            PecWriter.write_stitch(stream, dx, dy)
        elif code == emb.JUMP:
            PecWriter.write_jump(stream, dx, dy)
        elif code == emb.TRIM:
            PecWriter.write_trimjump(stream, 0, 0)
        elif code == emb.COLOR_CHANGE:
            stream.write(bytes((0xFE, 0xB0, color_flag)))
            color_flag = 3 - color_flag
        elif code == emb.END:
            stream.write(b"\xff\x00")
            break
        last_x, last_y = x, y
    payload = stream.getvalue()
    size = 16 + len(payload)
    if size >= 1 << 24:
        raise CodecError("PEC stitch region exceeds its 24-bit length field.")
    return (data[:block+2] + size.to_bytes(3, "little") + data[block+5:block+16]
            + payload + data[block+previous_size:])


def preserve_u01_needle_fifteen(data, pattern):
    patched = bytearray(data)
    for index, (_, _, code) in enumerate(pattern.stitches):
        if code & emb.COMMAND_MASK == emb.NEEDLE_SET and emb.decode_embroidery_command(code)[2] == 15:
            offset = 256 + 3 * index
            patched[offset] = (patched[offset] & 0xE0) | 0x17
    return patched


def jef_palette(data, pattern, indices):
    """Use the chosen CIELAB indices and put every explicit STOP in palette slot 0."""
    table = [indices[0]]
    colors = iter(indices[1:])
    for _, _, code in pattern.stitches:
        if code == emb.STOP:
            table.append(0)
        elif code == emb.COLOR_CHANGE:
            table.append(next(colors))
    return data[:116] + struct.pack(f"<{len(table)}I", *table) + data[116 + len(table) * 4:]


def vp3_runs(pattern, losses):
    position = (0, 0)
    start = position
    stitches = []
    stages = []
    stage = 0
    previous_jump = False
    for x, y, code in pattern.stitches:
        if code in (emb.COLOR_CHANGE, emb.STOP, emb.END):
            stages.append((start, stitches, pattern.threadlist[stage]))
            stitches = []
            start = position
            if code == emb.COLOR_CHANGE:
                stage += 1
            elif code == emb.STOP:
                warn(losses, "VP3 represents explicit STOP with an additional same-color stage.")
        elif code == emb.JUMP:
            if previous_jump and start != (x, y):
                warn(losses, "VP3 collapses consecutive jump waypoints into a single unsewn relocation.")
            if stitches:
                stages.append((start, stitches, pattern.threadlist[stage]))
                stitches = []
                warn(losses, "VP3 adds a same-color stop to keep an in-block jump unsewn.")
            start = (x, y)
        elif code in (emb.STITCH, emb.TRIM):
            stitches.append([x, y, code])
        position = (x, y)
        previous_jump = code == emb.JUMP
    return stages


def write_vp3(pattern, losses):
    runs = vp3_runs(pattern, losses)
    if len(runs) > 255:
        raise CodecError("VP3 supports at most 255 exported color stages.")
    # Let the native writer construct the file/design headers. Then write the run
    # blocks via its native block writer with explicit absolute relocation anchors.
    framed = emb.EmbPattern()
    for index, (start, stitches, thread) in enumerate(runs):
        framed.add_thread(thread)
        if index:
            framed.add_stitch_absolute(emb.COLOR_CHANGE, *start)
        framed.add_stitch_absolute(emb.JUMP, *start)
        for x, y, code in stitches:
            framed.add_stitch_absolute(code, x, y)
    framed.end()
    stream = BytesIO()
    Vp3Writer.write(framed, stream)
    file_start, design_start, cx, cy, _ = vp3_layout(stream)
    stream.truncate()
    for start, stitches, thread in runs:
        anchor = [*start, emb.COLOR_CHANGE]
        Vp3Writer.write_vp3_colorblock(stream, False, cx, cy, [anchor, *stitches], thread)
    for block_start in (file_start, design_start):
        Vp3Writer.vp3_patch_byte_offset(stream, block_start + 3)
    return stream.getvalue()


def write_machine(path, kind, document, options, warnings):
    if kind == "hus":
        raise CodecError("HUS is available for import and conversion to other formats. HUS export is unavailable.")
    if kind not in WRITERS:
        raise CodecError(f"Unsupported machine export format: {kind}.")
    if not any(item["cmd"] == "STITCH" for block in document["blocks"] for item in block["commands"]):
        raise CodecError("Machine export requires a stitch stream.")
    version = integer(options.get("pesVersion", 6), "PES version", 1, 6) if kind == "pes" else None
    if kind == "pes" and version not in (1, 6):
        raise CodecError("PES export supports version 1 or 6.")
    losses = []
    pattern, stages = build_pattern(document, kind, losses)
    limit = {"pec": 254, "pes": 254, "xxx": 21, "dst": 999, "jef": 4096, "exp": 65535, "u01": 65535, "vp3": 255}[kind]
    if len(stages) + (pattern.count_stitch_commands(emb.STOP) if kind in ("pec", "pes", "jef") else 0) > limit:
        raise CodecError(f"Target format supports at most {limit} color and stop records.")
    if kind in ("pec", "pes") and pattern.count_stitch_commands(emb.TRIM):
        warn(warnings, "PEC stores standalone trims with a zero-distance jump marker.")
    if kind in ("pec", "pes") and (version == 1 or kind == "pec"):
        warn(warnings, "Target Brother colors use the fixed PEC digital palette.")
    if kind == "jef":
        warn(warnings, "JEF uses the fixed Janome digital palette.")

    hoop = document["hoop"]
    if hoop is not None:
        min_x, min_y, max_x, max_y = document["boundsMm"]
        if max_x - min_x > hoop["widthMm"] or max_y - min_y > hoop["heightMm"]:
            raise CodecError("Stitch movement exceeds the selected hoop dimensions.")
        if kind != "jef":
            warn(warnings, f"The selected hoop was validated and is not stored as native {kind.upper()} hoop metadata.")
    elif kind == "jef":
        min_x, min_y, max_x, max_y = pattern.bounds()
        fitting = sorted((size for size in JEF_HOOPS
                          if (max_x - min_x) <= size[0] * 10 and (max_y - min_y) <= size[1] * 10),
                         key=lambda size: size[0] * size[1])
        if not fitting:
            raise CodecError("Stitch movement exceeds the supported native JEF hoops.")
        hoop = {"widthMm": fitting[0][0], "heightMm": fitting[0][1]}
        warn(warnings, "The JEF writer selects a native machine hoop code from the design bounds.")

    companion = None
    extension = options.get("sidecar", "edr" if kind in ("dst", "exp") else "none")
    if not isinstance(extension, str) or extension not in (*SIDECARS, "none"):
        raise CodecError("sidecar must be edr, inf, or none.")
    if kind not in INDUSTRIAL and options.get("sidecar") not in (None, "none"):
        raise CodecError("Color companions are supported for DST, EXP, and U01.")
    if kind in INDUSTRIAL:
        if extension != "none" and any(thread["rgb"] is None for thread in stages):
            warn(losses, "Color companion omitted because some stages have no assigned RGB.")
            extension = "none"
        if extension == "none" and any(thread["rgb"] is not None for thread in stages):
            warn(losses, "Assigned RGB is omitted from this industrial machine file without a sidecar.")
        side_path = selected_sidecar(path, extension)
        if side_path is not None:
            companion = (side_path, sidecar_bytes(extension, stages))
            if any(thread["number"] or (extension == "edr" and (thread["brand"] or thread["name"])) for thread in stages):
                warn(warnings, f"The .{extension.upper()} companion stores RGB with limited thread metadata.")

    if kind in ("jef", "pec", "xxx") or (kind == "pes" and version == 1):
        if any(thread["number"] or thread["brand"] or thread["name"] for thread in stages):
            warn(warnings, f"{kind.upper()} does not retain custom thread names, brands, or spool numbers.")
    indices = set_threads(pattern, stages, kind, version, losses)
    if kind in ("pec", "pes") and any(a == b for a, b in zip(pattern.threadlist, pattern.threadlist[1:])):
        warn(losses, "PES/PEC readers interpret adjacent identical threads as a STOP in the same color.")
    pattern.metadata("name", target_label(path))
    if kind == "vp3":
        data = write_vp3(pattern, losses)
    else:
        stream = BytesIO()
        settings = {"version": version, "trims": True}
        WRITERS[kind].write(pattern, stream, settings)
        data = stream.getvalue()
    if kind in ("pec", "pes"):
        data = precise_pec_stream(data, pattern, kind)
    if kind == "u01":
        data = preserve_u01_needle_fifteen(data, pattern)
    if kind == "jef":
        data = jef_palette(data, pattern, indices)
        if hoop is not None:
            size = tuple(hoop[key] for key in ("widthMm", "heightMm"))
            if size not in JEF_HOOPS:
                raise CodecError("Selected hoop does not have a supported native JEF hoop code.")
            data = data[:32] + struct.pack("<I", JEF_HOOPS.index(size)) + data[36:]
    warnings.extend(loss for loss in losses if loss not in warnings)
    if losses and options.get("allowLossy") is not True:
        raise LossyConversion("This export changes machine instructions or colors. Review the warnings and retry with allowLossy enabled.")
    return write_outputs(path, data, companion=companion, overwrite=options.get("overwrite", True))
