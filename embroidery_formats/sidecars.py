"""EDR/INF color tables and staged machine-file writes."""

import os
import shutil
import struct
import tempfile
from unicodedata import normalize
from pathlib import Path

from .document import CodecError, UNKNOWN_THREAD, read_bytes

SIDECARS = ("edr", "inf")


def find_sidecars(path):
    entries = list(path.parent.iterdir())
    stem = normalize("NFC", path.stem)
    candidates = {extension: [] for extension in SIDECARS}
    aliases = {extension: [] for extension in SIDECARS}
    claimed = {normalize("NFC", item.stem) for item in entries
               if item.suffix.lower() in (".dst", ".exp", ".u01") and item.is_file()}
    for candidate in entries:
        extension = candidate.suffix.lower().lstrip(".")
        if extension not in candidates:
            continue
        other = normalize("NFC", candidate.stem)
        if other == stem:
            candidates[extension].append(candidate)
        elif other.casefold() == stem.casefold() and other not in claimed:
            aliases[extension].append(candidate)
    return {extension: candidates[extension] or aliases[extension] for extension in SIDECARS}


def read_sidecar(path, count, warnings):
    candidates = find_sidecars(path)
    for extension in SIDECARS:
        files = candidates[extension]
        if len(files) > 1:
            warnings.append(f"Ambiguous .{extension.upper()} sidecars for {path.name}; none of those files was used.")
            continue
        if files:
            candidate = files[0]
            try:
                if candidate.is_symlink():
                    raise CodecError("the sidecar is a symbolic link")
                data = read_bytes(candidate, 8 * 1024 * 1024)
                return decode_sidecar(data, extension, count)
            except (ValueError, OSError, struct.error) as error:
                warnings.append(f"Ignored {candidate.name}: {error}.")
    return None


def decode_sidecar(data, extension, count):
    if extension == "edr":
        if len(data) != 4 * count:
            raise CodecError(f"expected {count} complete EDR color records")
        return [dict(UNKNOWN_THREAD, rgb="#" + data[i:i+3].hex().upper()) for i in range(0, len(data), 4)]

    if len(data) < 16:
        raise CodecError("incomplete INF header")
    version, offset, size, total = struct.unpack_from(">4I", data)
    if version != 1 or offset != 8 or size != len(data) - 12 or total != count:
        raise CodecError(f"expected a complete INF table with {count} colors")
    result = []
    cursor = 16
    for _ in range(total):
        length = struct.unpack_from(">H", data, cursor)[0]
        if length < 11 or cursor + length > len(data):
            raise CodecError("invalid INF color record length")
        record = data[cursor:cursor + length]
        details, chart, trailing = record[9:].split(b"\0", 2)
        if trailing:
            raise CodecError("unexpected INF color data")
        result.append({"rgb": "#" + record[4:7].hex().upper(), "number": "",
                       "name": details.decode("utf-8"), "brand": chart.decode("utf-8")})
        cursor += length
    if cursor != len(data):
        raise CodecError("unexpected INF trailer")
    return result


def sidecar_bytes(extension, threads):
    colors = [bytes.fromhex(thread["rgb"][1:]) for thread in threads]
    if extension == "edr":
        return b"".join(color + b"\0" for color in colors)
    records = []
    for index, (thread, color) in enumerate(zip(threads, colors)):
        label = thread["name"].encode("utf-8") + b"\0" + thread["brand"].encode("utf-8") + b"\0"
        records.append(struct.pack(">HH3sH", 9 + len(label), index, color, index + 1) + label)
    body = b"".join(records)
    return struct.pack(">4I", 1, 8, len(body) + 4, len(records)) + body


def selected_sidecar(path, extension):
    candidates = find_sidecars(path)
    if extension == "none":
        if any(candidates.values()):
            raise CodecError("Existing color sidecars would be applied to this export. Choose a new destination or update its sidecar.")
        return None
    if extension == "inf" and candidates["edr"]:
        raise CodecError("An existing EDR would take priority over INF. Choose a new destination or update the EDR.")
    present = candidates[extension]
    if len(present) > 1:
        raise CodecError(f"Ambiguous destination .{extension.upper()} sidecars.")
    return present[0] if present else path.with_suffix("." + extension)


def stage(path, data):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix="." + path.name + ".", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise
    return temporary


def write_outputs(path, data, *, companion=None, overwrite=True):
    """Stage all bytes first. Restore the old companion if replacing the primary fails."""
    targets = [path] if companion is None else [companion[0], path]
    for target in targets:
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise CodecError(f"Destination is not a regular file: {target.name}.")
        if not overwrite and target.exists():
            raise CodecError(f"Destination already exists: {target.name}.")
    staged = {}
    backup = None
    try:
        staged[path] = stage(path, data)
        if companion is not None:
            color_path, color_data = companion
            staged[color_path] = stage(color_path, color_data)
            if color_path.exists():
                with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".embroidery-colors.", delete=False) as stream:
                    backup = Path(stream.name)
                shutil.copy2(color_path, backup)
            os.replace(staged[color_path], color_path)
        try:
            os.replace(staged[path], path)
        except OSError:
            if companion is not None:
                if backup is None:
                    color_path.unlink(missing_ok=True)
                else:
                    try:
                        os.replace(backup, color_path)
                    except OSError as recovery_error:
                        recoverable = backup
                        backup = None
                        raise OSError(f"Could not restore the previous sidecar. Its backup is {recoverable}.") from recovery_error
            raise
    finally:
        for temporary in staged.values():
            temporary.unlink(missing_ok=True)
        if backup is not None:
            backup.unlink(missing_ok=True)
    return [str(target) for target in reversed(targets)]
