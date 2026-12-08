"""Persistent length-prefixed UTF-8 JSON worker for MauTheu desktop runtime.

Preserves existing digitization, PES export, and multi-format codec algorithms by
dispatching directly to the existing Python runner modules while keeping CPython,
heavy native imports, and the stitch classifier model warm across requests.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import math
import os
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
from xml.etree.ElementTree import ParseError


ROOT = Path(__file__).resolve().parent
PROTOCOL_MAGIC = b"MTW1"
PROTOCOL_VERSION = 1
HEADER_STRUCT = struct.Struct(">4sI")
DEFAULT_MAX_FRAME_BYTES = 64 * 1024 * 1024
DEFAULT_MODEL_PATH = ROOT / "models" / "loai-mui.json.gz"

FABRIC_SEAM_OVERLAP_MM = {
    "Cotton": 0.45,
    "Pique": 0.55,
    "Jersey": 0.60,
    "Denim": 0.45,
    "Fleece": 0.60,
    "Terry": 0.65,
}
VALID_APPS = ("pe-design", "wilcom")
VALID_STITCHES = ("auto", "RUN", "SATIN", "TATAMI")


class ProtocolError(ValueError):
    """Raised when a wire frame violates protocol framing or envelope bounds."""


class WorkerRequestError(ValueError):
    """Structured per-request error that keeps the persistent worker alive."""

    def __init__(self, code: str, message: str, *, parameters=None, warnings=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.parameters = dict(parameters) if parameters else {}
        self.warnings = list(warnings) if warnings else []


def _reject_constant(value):
    raise ProtocolError(f"{value} is not a finite JSON number.")


def _parse_finite_float(value):
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ProtocolError("Expected a finite JSON number.")
    return parsed


def _read_exact(stream, count: int) -> bytes:
    chunks = bytearray()
    while len(chunks) < count:
        chunk = stream.read(count - len(chunks))
        if not chunk:
            break
        chunks.extend(chunk)
    return bytes(chunks)


def read_frame(stream, max_frame_bytes: int):
    """Read one MTW1-framed UTF-8 JSON object from stream. Returns None on clean EOF."""
    header = _read_exact(stream, HEADER_STRUCT.size)
    if not header:
        return None
    if len(header) < HEADER_STRUCT.size:
        raise ProtocolError("Truncated frame header.")
    magic, length = HEADER_STRUCT.unpack(header)
    if magic != PROTOCOL_MAGIC:
        raise ProtocolError("Invalid protocol magic.")
    if length == 0 or length > max_frame_bytes:
        raise ProtocolError(f"Frame size {length} is outside bounds 1..{max_frame_bytes}.")
    payload = _read_exact(stream, length)
    if len(payload) < length:
        raise ProtocolError("Truncated frame payload.")
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ProtocolError(f"Frame payload is not valid UTF-8: {error}") from error
    try:
        envelope = json.loads(text, parse_constant=_reject_constant, parse_float=_parse_finite_float)
    except WorkerRequestError:
        raise
    except ValueError as error:
        raise ProtocolError(f"Invalid JSON payload: {error}") from error
    if not isinstance(envelope, dict):
        raise ProtocolError("Request envelope must be a JSON object.")
    return envelope


def write_frame(stream, envelope: dict, max_frame_bytes: int) -> None:
    """Serialize envelope as strict UTF-8 JSON with MTW1 + uint32_be length header."""
    payload = json.dumps(envelope, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if len(payload) == 0 or len(payload) > max_frame_bytes:
        raise ProtocolError(f"Response frame size {len(payload)} exceeds limit {max_frame_bytes}.")
    frame = HEADER_STRUCT.pack(PROTOCOL_MAGIC, len(payload)) + payload
    view = memoryview(frame)
    written = 0
    while written < len(frame):
        count = stream.write(view[written:])
        if count is None or count <= 0:
            raise BrokenPipeError("Failed to write response frame.")
        written += count
    stream.flush()


class WorkerState:
    """Holds warm in-process model cache and lazy module references."""

    def __init__(self, *, default_model: Path = DEFAULT_MODEL_PATH):
        self.default_model = default_model
        self._model_key = None
        self._model = None
        self._cv2_error = None

    def get_model(self, model_path: Path):
        from stitch_engine import load_model

        resolved = model_path.resolve()
        try:
            stat = resolved.stat()
        except OSError as error:
            self._model_key = None
            self._model = None
            raise WorkerRequestError("model_unavailable", str(error)) from error

        key = (str(resolved), stat.st_mtime_ns, stat.st_size)
        if self._model_key == key and self._model is not None:
            return self._model

        try:
            model = load_model(resolved)
        except (EOFError, OSError, ValueError, KeyError) as error:
            self._model_key = None
            self._model = None
            raise WorkerRequestError("model_unavailable", str(error)) from error

        self._model_key = key
        self._model = model
        return model

    def handle_ping(self, payload: dict) -> dict:
        return {
            "pid": os.getpid(),
            "protocol_version": PROTOCOL_VERSION,
            "capabilities": ["ping", "shutdown", "source_preview", "plan", "export_pes", "codec"],
        }

    def handle_source_preview(self, payload: dict) -> dict:
        import cv2
        from mau_theu import ArtworkError
        from stitch_engine import source_preview

        image_raw = payload.get("image")
        if not isinstance(image_raw, str) or not image_raw.strip():
            raise WorkerRequestError("image_missing", "Artwork path is required.")
        image_path = Path(image_raw)
        try:
            return source_preview(image_path)
        except ArtworkError as error:
            raise WorkerRequestError(error.code, str(error), parameters=error.parameters) from error
        except (EOFError, OSError, ValueError, KeyError, cv2.error, ParseError) as error:
            raise WorkerRequestError("analysis_failed", str(error)) from error

    def handle_plan(self, payload: dict) -> dict:
        import cv2
        from mau_theu import ArtworkError
        from native_shapes import create_shapes, plan_as_dict

        image_raw = payload.get("image")
        if not isinstance(image_raw, str) or not image_raw.strip():
            raise WorkerRequestError("image_missing", "Artwork path is required.")
        app = payload.get("app")
        if app not in VALID_APPS:
            raise WorkerRequestError("invalid_request", f"Unsupported target software: {app!r}.")

        width_mm = payload.get("width_mm")
        if type(width_mm) not in (int, float) or not math.isfinite(width_mm) or not 0 < width_mm <= 400:
            raise WorkerRequestError("invalid_request", "width_mm must be finite in (0, 400].")

        stitch = payload.get("stitch", "auto")
        if stitch not in VALID_STITCHES:
            raise WorkerRequestError("invalid_request", f"Unsupported stitch override: {stitch!r}.")

        fill_angle = payload.get("fill_angle")
        if fill_angle is not None:
            if type(fill_angle) not in (int, float) or not math.isfinite(fill_angle) or not 0 <= fill_angle < 180:
                raise WorkerRequestError("invalid_request", "fill_angle must be finite in [0, 180).")
            fill_angle = float(fill_angle)

        fabric = payload.get("fabric")
        if fabric is not None and fabric not in FABRIC_SEAM_OVERLAP_MM:
            raise WorkerRequestError("invalid_request", f"Unsupported fabric preset: {fabric!r}.")

        seam_overlap_mm = payload.get("seam_overlap_mm")
        if seam_overlap_mm is None:
            seam_overlap_mm = FABRIC_SEAM_OVERLAP_MM[fabric] if fabric else 0.45
        else:
            if type(seam_overlap_mm) not in (int, float) or not math.isfinite(seam_overlap_mm) or not 0.0 <= seam_overlap_mm <= 1.5:
                raise WorkerRequestError("invalid_request", "seam_overlap_mm must be finite in [0.0, 1.5].")
            seam_overlap_mm = float(seam_overlap_mm)

        plan_for_pes = payload.get("plan_for_pes", True)
        if type(plan_for_pes) is not bool:
            raise WorkerRequestError("invalid_request", "plan_for_pes must be a boolean.")

        colors = payload.get("colors")
        if colors is not None and (type(colors) is not int or not 1 <= colors <= 12):
            raise WorkerRequestError("invalid_request", "colors must be an integer in 1..12.")

        background = payload.get("background", "auto")
        if not isinstance(background, str):
            raise WorkerRequestError("invalid_request", "background must be a string.")

        min_area_mm2 = payload.get("min_area_mm2", 0.24)
        if type(min_area_mm2) not in (int, float) or not math.isfinite(min_area_mm2) or min_area_mm2 <= 0:
            raise WorkerRequestError("invalid_request", "min_area_mm2 must be positive.")

        model_raw = payload.get("model")
        if model_raw is None:
            model_path = self.default_model
        elif isinstance(model_raw, str) and model_raw.strip():
            model_path = Path(model_raw)
        else:
            raise WorkerRequestError("invalid_request", "model must be a non-empty string path.")

        args = SimpleNamespace(
            image=Path(image_raw),
            app=app,
            width_mm=float(width_mm),
            stitch=stitch,
            fill_angle=fill_angle,
            fabric=fabric,
            seam_overlap_mm=seam_overlap_mm,
            plan=True,
            plan_for_pes=plan_for_pes,
            export_pes=None,
            colors=colors,
            background=background,
            min_area_mm2=float(min_area_mm2),
            model=model_path,
        )

        model = self.get_model(model_path)
        try:
            shapes, plan = create_shapes(args, model)
            return plan_as_dict(shapes, plan)
        except ArtworkError as error:
            raise WorkerRequestError(error.code, str(error), parameters=error.parameters) from error
        except (EOFError, OSError, ValueError, KeyError, cv2.error, ParseError) as error:
            raise WorkerRequestError("analysis_failed", str(error)) from error

    def handle_export_pes(self, payload: dict) -> dict:
        import approved_drawing

        target = payload.get("target")
        output_path = payload.get("output_path")
        review = payload.get("review")
        if target not in VALID_APPS or not isinstance(output_path, str) or not output_path.strip() or not isinstance(review, dict):
            raise WorkerRequestError("invalid_plan", "export_pes requires target, output_path, and review object.")

        encoded_size = len(json.dumps(review, ensure_ascii=False, allow_nan=False).encode("utf-8"))
        if encoded_size > approved_drawing.MAX_REQUEST_BYTES:
            raise WorkerRequestError("invalid_plan", "PES export request exceeds size limit.")

        try:
            prepared = approved_drawing.decode(review, target, for_export=True)
        except approved_drawing.DrawError as error:
            raise WorkerRequestError(error.code, str(error), parameters=error.parameters) from error
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            raise WorkerRequestError("invalid_plan", str(error)) from error

        try:
            from pes_export import (
                DEFAULT_ROW_STEP_MM,
                DEFAULT_SATIN_STEP_MM,
                UNDERLAY_ROW_MM,
                PesExportRejected,
                encode_phase_trace,
                export_pes,
            )
        except ModuleNotFoundError as error:
            raise WorkerRequestError("pes_export_unavailable", str(error)) from error

        shapes = prepared[0]
        try:
            spacing = review.get("tatami_row_spacing_mm")
            if spacing is not None:
                approved_drawing.number(spacing, 0.25, 0.60)
            satin_spacing = review.get("satin_row_spacing_mm")
            if satin_spacing is not None:
                approved_drawing.number(satin_spacing, 0.25, 0.60)
            pull_comp = review.get("pull_compensation_mm")
            if pull_comp is not None:
                approved_drawing.number(pull_comp, 0.0, 1.0)
            underlay_spacing = review.get("underlay_row_spacing_mm")
            if underlay_spacing is not None:
                approved_drawing.number(underlay_spacing, 1.2, 3.0)
            underlay_angle_offset = review.get("underlay_angle_offset_deg")
            if underlay_angle_offset is not None:
                if type(underlay_angle_offset) not in (int, float) or underlay_angle_offset not in (45, 90):
                    raise approved_drawing.DrawError("invalid_plan")
            satin_underlay = review.get("satin_underlay")
            if satin_underlay is not None:
                if (not isinstance(satin_underlay, str)
                        or satin_underlay not in ("auto", "center", "edge", "edge_zigzag", "double_zigzag")):
                    raise approved_drawing.DrawError("invalid_plan")
            allow_partial = review.get("allow_partial_export", False)
            include_phase_trace = review.get("include_phase_trace", False)
            if (type(review.get("export_diagnostics", False)) is not bool
                    or type(allow_partial) is not bool
                    or type(include_phase_trace) is not bool):
                raise approved_drawing.DrawError("invalid_plan")
            settings = approved_drawing.pes_region_settings(shapes, review["regions"])
        except approved_drawing.DrawError as error:
            raise WorkerRequestError(error.code, str(error), parameters=error.parameters) from error

        diagnostics = []
        phase_trace = [] if include_phase_trace else None

        def diagnostic_fields(items):
            return {"export_diagnostics": [asdict(item) for item in items]} if items else {}

        try:
            export_pes(
                shapes,
                output_path,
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
                phase_trace=phase_trace,
            )
        except PesExportRejected as error:
            fields = diagnostic_fields(error.diagnostics)
            if error.region is not None:
                fields["region"] = error.region
            if error.color is not None:
                fields["color"] = error.color
            raise WorkerRequestError(error.code, str(error), parameters=fields) from error
        except (OSError, ValueError, TypeError, KeyError) as error:
            raise WorkerRequestError("automation_failed", str(error)) from error

        receipt = {
            "stage": "completed",
            "completed": len(shapes),
            "partial": False,
        }
        if spacing is not None:
            receipt["tatami_row_spacing_mm"] = spacing
        if settings:
            receipt["edited_region_count"] = len(settings)
        receipt.update(diagnostic_fields(diagnostics))
        if include_phase_trace:
            receipt["stitch_phase_trace"] = encode_phase_trace(phase_trace)
        return receipt

    def handle_codec(self, payload: dict) -> dict:
        import embroidery_codec
        from embroidery_formats.machine import LossyConversion

        warnings = []
        try:
            response = embroidery_codec.dispatch(payload, warnings)
        except (ValueError, OSError, TypeError, AssertionError, ImportError, ParseError) as error:
            error_code = "lossy_conversion" if isinstance(error, LossyConversion) else "codec_error"
            raise WorkerRequestError(
                error_code,
                str(error) or type(error).__name__,
                warnings=warnings,
            ) from error
        return {"version": 1, "ok": True, **response, "warnings": warnings}

    def dispatch(self, envelope: dict) -> tuple[dict, bool]:
        req_id = envelope.get("id")
        if not isinstance(req_id, str) or not req_id.strip():
            raise ProtocolError("Request envelope requires a non-empty string id.")
        if type(envelope.get("protocol_version")) is not int or envelope["protocol_version"] != PROTOCOL_VERSION:
            return (
                {
                    "protocol_version": PROTOCOL_VERSION,
                    "id": req_id,
                    "ok": False,
                    "error": {
                        "code": "unsupported_protocol",
                        "message": f"Expected protocol_version {PROTOCOL_VERSION}.",
                        "parameters": {},
                        "warnings": [],
                    },
                },
                False,
            )

        op = envelope.get("op")
        payload = envelope.get("payload", {})
        if not isinstance(op, str) or not isinstance(payload, dict):
            return (
                {
                    "protocol_version": PROTOCOL_VERSION,
                    "id": req_id,
                    "ok": False,
                    "error": {
                        "code": "invalid_request",
                        "message": "Envelope requires string op and object payload.",
                        "parameters": {},
                        "warnings": [],
                    },
                },
                False,
            )

        if op == "shutdown":
            return (
                {
                    "protocol_version": PROTOCOL_VERSION,
                    "id": req_id,
                    "ok": True,
                    "result": {"pid": os.getpid(), "shutting_down": True},
                },
                True,
            )

        handlers = {
            "ping": self.handle_ping,
            "source_preview": self.handle_source_preview,
            "plan": self.handle_plan,
            "export_pes": self.handle_export_pes,
            "codec": self.handle_codec,
        }
        handler = handlers.get(op)
        if handler is None:
            return (
                {
                    "protocol_version": PROTOCOL_VERSION,
                    "id": req_id,
                    "ok": False,
                    "error": {
                        "code": "unknown_op",
                        "message": f"Unknown worker operation: {op!r}.",
                        "parameters": {},
                        "warnings": [],
                    },
                },
                False,
            )

        try:
            result = handler(payload)
            return (
                {
                    "protocol_version": PROTOCOL_VERSION,
                    "id": req_id,
                    "ok": True,
                    "result": result,
                },
                False,
            )
        except WorkerRequestError as error:
            return (
                {
                    "protocol_version": PROTOCOL_VERSION,
                    "id": req_id,
                    "ok": False,
                    "error": {
                        "code": error.code,
                        "message": error.message,
                        "parameters": error.parameters,
                        "warnings": error.warnings,
                    },
                },
                False,
            )
        except Exception as error:
            print(f"python_worker unhandled error for op={op} id={req_id}: {error}", file=sys.stderr, flush=True)
            return (
                {
                    "protocol_version": PROTOCOL_VERSION,
                    "id": req_id,
                    "ok": False,
                    "error": {
                        "code": "internal_error",
                        "message": str(error) or type(error).__name__,
                        "parameters": {},
                        "warnings": [],
                    },
                },
                False,
            )


def _configure_protocol_streams():
    """Detach protocol stdout from fd 1 so library/print output goes exclusively to stderr."""
    proto_out_fd = os.dup(1)
    os.dup2(2, 1)
    if sys.platform == "win32":
        import msvcrt

        msvcrt.setmode(0, os.O_BINARY)
        msvcrt.setmode(proto_out_fd, os.O_BINARY)
    sys.stdout = sys.stderr
    proto_in = sys.stdin.buffer
    proto_out = os.fdopen(proto_out_fd, "wb", buffering=0)
    return proto_in, proto_out


def serve_loop(proto_in, proto_out, state: WorkerState, *, max_frame_bytes: int = DEFAULT_MAX_FRAME_BYTES) -> int:
    while True:
        try:
            envelope = read_frame(proto_in, max_frame_bytes)
        except ProtocolError as error:
            print(f"python_worker protocol error: {error}", file=sys.stderr, flush=True)
            return 2
        if envelope is None:
            return 0
        try:
            response, should_exit = state.dispatch(envelope)
            write_frame(proto_out, response, max_frame_bytes)
        except ProtocolError as error:
            print(f"python_worker protocol error: {error}", file=sys.stderr, flush=True)
            return 2
        except BrokenPipeError:
            return 0
        if should_exit:
            return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-frame-bytes", type=int, default=DEFAULT_MAX_FRAME_BYTES)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL_PATH)
    args = parser.parse_args(argv)
    if args.max_frame_bytes <= 0 or args.max_frame_bytes > DEFAULT_MAX_FRAME_BYTES:
        print("max-frame-bytes out of range.", file=sys.stderr)
        return 2

    proto_in, proto_out = _configure_protocol_streams()
    try:
        state = WorkerState(default_model=args.model)
        return serve_loop(proto_in, proto_out, state, max_frame_bytes=args.max_frame_bytes)
    finally:
        try:
            proto_out.flush()
        except OSError:
            pass
        try:
            proto_out.close()
        except OSError:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
