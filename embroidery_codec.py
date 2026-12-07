"""Versioned UTF-8 JSON command entry point for the desktop codec."""

import json
import math
from pathlib import Path
import sys
from xml.etree.ElementTree import ParseError

from embroidery_formats.document import CodecError, clean_document, clean_hoop, MAX_INPUT_BYTES
from embroidery_formats.estimate import redigitize
from embroidery_formats.machine import LossyConversion, READERS, read_machine, write_machine
from embroidery_formats.outline import read_outline, write_outline
from embroidery_formats.sheet import production_sheet
from embroidery_formats.threads import match_colors


def dispatch(request, warnings):
    if not isinstance(request, dict) or type(request.get("version")) is not int or request["version"] != 1:
        raise CodecError("Expected a version 1 codec request.")
    action = request.get("command")
    options = request.get("options", {})
    if not isinstance(options, dict):
        raise CodecError("options must be a JSON object.")
    for field in ("allowLossy", "overwrite"):
        if field in options and type(options[field]) is not bool:
            raise CodecError(f"{field} must be true or false.")

    if action in ("import", "export", "production-sheet"):
        name = request.get("path")
        if not isinstance(name, str) or not name.strip():
            raise CodecError("Provide a Unicode file path.")
        path = Path(name)
        kind = path.suffix.lower().lstrip(".")

    if action == "import":
        if kind == "svg":
            document = read_outline(path, warnings)
        elif kind in READERS:
            document = read_machine(path, kind, warnings)
        else:
            raise CodecError(f"Unsupported file format: {kind or '(no extension)'}.")
        return {"document": document}
    if action == "match":
        document = clean_document(request.get("document", {}))
        return {"matches": match_colors(document, options, warnings)}

    if action not in ("export", "redigitize", "production-sheet"):
        raise CodecError("Unknown codec command.")
    document = clean_document(request.get("document"))
    if "hoop" in options:
        document["hoop"] = clean_hoop(options["hoop"])
    if action == "export":
        writer = write_outline if kind == "svg" else write_machine
        args = (path, document, options, warnings) if kind == "svg" else (path, kind, document, options, warnings)
        return {"outputPaths": writer(*args)}
    if action == "redigitize":
        return {"document": request["document"], "estimate": redigitize(document, options, warnings)}
    if kind != "pdf":
        raise CodecError("The production sheet destination must have a .pdf extension.")
    return {"outputPaths": production_sheet(path, document, options, warnings)}


def reject_constant(value):
    raise CodecError(f"{value} is not a finite JSON number.")


def parse_decimal(value):
    parsed = float(value)
    if not math.isfinite(parsed):
        raise CodecError("Expected a finite JSON number.")
    return parsed


def main():
    warnings = []
    try:
        raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise CodecError("Codec request exceeds the input size limit.")
        request = json.loads(raw.decode("utf-8-sig"), parse_constant=reject_constant, parse_float=parse_decimal)
        response = {"ok": True, **dispatch(request, warnings)}
    except (ValueError, OSError, TypeError, AssertionError, ImportError, ParseError) as error:
        response = {"ok": False, "error": str(error) or type(error).__name__,
                    "errorCode": "lossy_conversion" if isinstance(error, LossyConversion) else "codec_error"}
    result = {"version": 1, **response, "warnings": warnings}
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8"))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
