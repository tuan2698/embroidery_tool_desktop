"""Tests for opt-in source-derived underlay/cover phase provenance across pes_export, approved_drawing, and python_worker."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from embroidery_formats.machine import read_machine
from native_shapes import Shape, create_shapes, plan_as_dict
from pes_export import PHASE_COVER, PHASE_UNDERLAY, PHASE_UNKNOWN, StitchSettings, export_pes
import python_worker as pw
from stitch_engine import load_model


def _review_payload(shapes, width_mm=100.0, height_mm=100.0, *, regions_meta=None, include_phase_trace=None):
    counts = Counter(s.region for s in shapes)
    if regions_meta is None:
        regions_meta = [{"region": r, "shapes": c} for r, c in sorted(counts.items())]
    payload = {
        "schema_version": 1,
        "target": "pe-design",
        "width_mm": width_mm,
        "height_mm": height_mm,
        "tatami_row_spacing_mm": 0.35,
        "satin_row_spacing_mm": 0.36,
        "pull_compensation_mm": 0.25,
        "underlay_row_spacing_mm": 2.0,
        "underlay_angle_offset_deg": 90,
        "satin_underlay": "auto",
        "export_diagnostics": True,
        "allow_partial_export": False,
        "regions": regions_meta,
        "shapes": [
            {
                "region": s.region,
                "stitch": s.stitch,
                "color": s.color,
                "angle": s.angle,
                "outline": [list(p) for p in s.outline],
                "holes": [[list(p) for p in h] for h in s.holes],
                "needle_path": [list(p) for p in s.needle_path],
            }
            for s in shapes
        ],
    }
    if include_phase_trace is not None:
        payload["include_phase_trace"] = include_phase_trace
    return payload


class StitchPhaseProvenanceTests(unittest.TestCase):
    def test_synthetic_tatami_satin_run_underlay_before_cover_and_bit_parity(self):
        # Region 1: large holed Tatami (guaranteed underlay -> cover)
        # Region 2: wide Satin (guaranteed underlay -> cover)
        # Region 3: RUN line (cover only, zero underlay)
        # Region 4: precomputed needle_path (ambiguous -> strictly Unknown)
        shapes = [
            Shape(
                1, "TATAMI", "#112233",
                ((-30.0, -15.0), (-5.0, -15.0), (-5.0, 10.0), (-30.0, 10.0)),
                (((-22.0, -7.0), (-13.0, -7.0), (-13.0, 2.0), (-22.0, 2.0)),),
                0.0,
            ),
            Shape(
                2, "SATIN", "#AA2211",
                ((10.0, -12.0), (16.0, -12.0), (16.0, 12.0), (10.0, 12.0)),
                (),
                0.0,
            ),
            Shape(
                3, "RUN", "#118833",
                ((-25.0, 20.0), (25.0, 20.0)),
                (),
                0.0,
            ),
            Shape(
                4, "SATIN", "#445566",
                ((20.0, -5.0), (25.0, -5.0), (25.0, 5.0), (20.0, 5.0)),
                (),
                0.0,
                needle_path=((20.5, -4.0), (24.5, -4.0), (20.5, -2.0), (24.5, -2.0), (20.5, 0.0)),
            ),
        ]

        with TemporaryDirectory(prefix="mau-theu-phase-synth-") as td:
            pes_off = Path(td) / "off.pes"
            pes_on = Path(td) / "on.pes"

            export_pes(shapes, pes_off, require_stitches=True)
            trace = []
            export_pes(shapes, pes_on, require_stitches=True, phase_trace=trace)

            # Bit-for-bit identical PES output when trace is enabled vs disabled.
            self.assertEqual(pes_off.read_bytes(), pes_on.read_bytes())

            # Exact 1:1 (block, x_u, y_u) alignment against PES v6 readback.
            doc = read_machine(pes_on, "pes", [])
            readback_stitches = [
                (b_idx, int(round(item["x"] * 10)), int(round(item["y"] * 10)))
                for b_idx, block in enumerate(doc["blocks"])
                for item in block["commands"]
                if item["cmd"] == "STITCH"
            ]
            self.assertEqual(readback_stitches, [(b, x, y) for b, x, y, _ in trace])

            by_block = {}
            for blk, _, _, phase in trace:
                by_block.setdefault(blk, []).append(phase)

            # Block 0 (Tatami): underlay strictly precedes cover.
            b0 = by_block[0]
            self.assertIn(PHASE_UNDERLAY, b0)
            self.assertIn(PHASE_COVER, b0)
            last_u0 = max(i for i, p in enumerate(b0) if p == PHASE_UNDERLAY)
            first_c0 = min(i for i, p in enumerate(b0) if p == PHASE_COVER)
            self.assertLess(last_u0, first_c0)

            # Block 1 (Satin): underlay strictly precedes cover.
            b1 = by_block[1]
            self.assertIn(PHASE_UNDERLAY, b1)
            self.assertIn(PHASE_COVER, b1)
            last_u1 = max(i for i, p in enumerate(b1) if p == PHASE_UNDERLAY)
            first_c1 = min(i for i, p in enumerate(b1) if p == PHASE_COVER)
            self.assertLess(last_u1, first_c1)

            # Block 2 (RUN): cover only, no underlay.
            b2 = by_block[2]
            self.assertGreater(len(b2), 0)
            self.assertTrue(all(p == PHASE_COVER for p in b2))

            # Block 3 (precomputed needle_path): honestly Unknown, never guessed.
            b3 = by_block[3]
            self.assertGreater(len(b3), 0)
            self.assertTrue(all(p == PHASE_UNKNOWN for p in b3))

    def test_underlay_disabled_emits_zero_underlay_tags(self):
        shapes = [
            Shape(1, "TATAMI", "#112233", ((-15.0, -10.0), (15.0, -10.0), (15.0, 10.0), (-15.0, 10.0)), (), 0.0),
            Shape(2, "SATIN", "#AA2211", ((-10.0, 14.0), (10.0, 14.0), (10.0, 20.0), (-10.0, 20.0)), (), 0.0),
        ]
        settings = {
            1: StitchSettings(underlay=False),
            2: StitchSettings(underlay=False),
        }
        with TemporaryDirectory(prefix="mau-theu-phase-noul-") as td:
            pes_path = Path(td) / "no_underlay.pes"
            trace = []
            export_pes(shapes, pes_path, require_stitches=True, region_settings=settings, phase_trace=trace)
            self.assertGreater(len(trace), 50)
            self.assertEqual(0, sum(1 for _, _, _, ph in trace if ph == PHASE_UNDERLAY))
            self.assertTrue(all(ph == PHASE_COVER for _, _, _, ph in trace))

    def test_approved_drawing_and_python_worker_parity_and_legacy_contract_unchanged(self):
        model = load_model(ROOT / "models" / "loai-mui.json.gz")
        args = SimpleNamespace(
            image=ROOT / "vi_du.png",
            app="pe-design",
            width_mm=80.0,
            stitch="auto",
            fill_angle=None,
            colors=None,
            background="auto",
            min_area_mm2=0.24,
            seam_overlap_mm=0.45,
            plan=True,
            plan_for_pes=True,
        )
        shapes, plan = create_shapes(args, model)
        plan_dict = plan_as_dict(shapes, plan)
        review_off = _review_payload(
            shapes,
            width_mm=plan_dict["width_mm"],
            height_mm=plan_dict["height_mm"],
            regions_meta=[{"region": r["region"], "shapes": r["shapes"]} for r in plan_dict["regions"]],
        )
        review_on = _review_payload(
            shapes,
            width_mm=plan_dict["width_mm"],
            height_mm=plan_dict["height_mm"],
            regions_meta=[{"region": r["region"], "shapes": r["shapes"]} for r in plan_dict["regions"]],
            include_phase_trace=True,
        )

        with TemporaryDirectory(prefix="mau-theu-phase-ipc-") as td:
            tmp = Path(td)
            oneshot_off_pes = tmp / "oneshot_off.pes"
            oneshot_on_pes = tmp / "oneshot_on.pes"
            worker_off_pes = tmp / "worker_off.pes"
            worker_on_pes = tmp / "worker_on.pes"

            # 1. One-shot approved_drawing.py without trace -> legacy JSON unchanged.
            r_off = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(ROOT / "approved_drawing.py"),
                 "--app", "pe-design", "--export-pes", str(oneshot_off_pes)],
                cwd=str(ROOT),
                input=json.dumps(review_off) + "\n",
                text=True, capture_output=True, check=True,
            )
            oneshot_off_receipt = json.loads(r_off.stdout.strip())
            self.assertEqual("completed", oneshot_off_receipt["stage"])
            self.assertNotIn("stitch_phase_trace", oneshot_off_receipt)

            # 2. One-shot approved_drawing.py with opt-in trace.
            r_on = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(ROOT / "approved_drawing.py"),
                 "--app", "pe-design", "--export-pes", str(oneshot_on_pes)],
                cwd=str(ROOT),
                input=json.dumps(review_on) + "\n",
                text=True, capture_output=True, check=True,
            )
            oneshot_on_receipt = json.loads(r_on.stdout.strip())
            self.assertEqual("completed", oneshot_on_receipt["stage"])
            self.assertIn("stitch_phase_trace", oneshot_on_receipt)

            # 3. Persistent python_worker.py off vs on + non-bool rejection.
            with subprocess.Popen(
                [sys.executable, "-B", "-X", "utf8", str(ROOT / "python_worker.py")],
                cwd=str(ROOT), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            ) as proc:
                try:
                    def call(req_id, op, payload):
                        pw.write_frame(
                            proc.stdin,
                            {"protocol_version": 1, "id": req_id, "op": op, "payload": payload},
                            pw.DEFAULT_MAX_FRAME_BYTES,
                        )
                        return pw.read_frame(proc.stdout, pw.DEFAULT_MAX_FRAME_BYTES)

                    w_off = call("1", "export_pes", {
                        "target": "pe-design", "output_path": str(worker_off_pes), "review": review_off,
                    })
                    self.assertTrue(w_off["ok"], w_off)
                    self.assertNotIn("stitch_phase_trace", w_off["result"])

                    w_on = call("2", "export_pes", {
                        "target": "pe-design", "output_path": str(worker_on_pes), "review": review_on,
                    })
                    self.assertTrue(w_on["ok"], w_on)
                    self.assertIn("stitch_phase_trace", w_on["result"])

                    bad_flag = dict(review_off, include_phase_trace="yes")
                    w_bad = call("3", "export_pes", {
                        "target": "pe-design", "output_path": str(tmp / "bad.pes"), "review": bad_flag,
                    })
                    self.assertFalse(w_bad["ok"])
                    self.assertEqual("invalid_plan", w_bad["error"]["code"])
                    self.assertFalse((tmp / "bad.pes").exists())

                    call("4", "shutdown", {})
                    self.assertEqual(0, proc.wait(timeout=5))
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()

            # Bit-for-bit identical PES files across all 4 exports.
            expected_bytes = oneshot_off_pes.read_bytes()
            self.assertEqual(expected_bytes, oneshot_on_pes.read_bytes())
            self.assertEqual(expected_bytes, worker_off_pes.read_bytes())
            self.assertEqual(expected_bytes, worker_on_pes.read_bytes())

            # Exact trace parity between one-shot and persistent worker.
            self.assertEqual(
                oneshot_on_receipt["stitch_phase_trace"],
                w_on["result"]["stitch_phase_trace"],
            )
            trace_obj = w_on["result"]["stitch_phase_trace"]
            self.assertEqual(1, trace_obj["version"])
            self.assertEqual(10, trace_obj["units_per_mm"])
            tags = Counter(entry[3] for entry in trace_obj["entries"])
            self.assertGreater(tags["U"], 0)
            self.assertGreater(tags["C"], 0)


if __name__ == "__main__":
    unittest.main()
