"""Contract and framing tests for python_worker.py persistent transport."""

from io import BytesIO
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "winforms"))

import python_worker as pw
from runtime_audit import find_cv2_videoio_references


class PythonWorkerFramingTests(unittest.TestCase):
    def test_frame_roundtrip_unicode(self):
        buf = BytesIO()
        envelope = {
            "protocol_version": 1,
            "id": "req-1",
            "op": "ping",
            "payload": {"path": "thư mục mẫu/ảnh thêu.png", "width_mm": 80.5},
        }
        pw.write_frame(buf, envelope, pw.DEFAULT_MAX_FRAME_BYTES)
        buf.seek(0)
        decoded = pw.read_frame(buf, pw.DEFAULT_MAX_FRAME_BYTES)
        self.assertEqual(envelope, decoded)

    def test_rejects_bad_magic_zero_length_oversized_and_truncated(self):
        with self.assertRaises(pw.ProtocolError):
            pw.read_frame(BytesIO(b"NOPE" + struct.pack(">I", 2) + b"{}"), 1024)
        with self.assertRaises(pw.ProtocolError):
            pw.read_frame(BytesIO(pw.PROTOCOL_MAGIC + struct.pack(">I", 0)), 1024)
        with self.assertRaises(pw.ProtocolError):
            pw.read_frame(BytesIO(pw.PROTOCOL_MAGIC + struct.pack(">I", 2048) + b"x" * 2048), 1024)
        with self.assertRaises(pw.ProtocolError):
            pw.read_frame(BytesIO(pw.PROTOCOL_MAGIC + struct.pack(">I", 10) + b"{}"), 1024)
        with self.assertRaises(pw.ProtocolError):
            pw.read_frame(BytesIO(b"MT"), 1024)
        self.assertIsNone(pw.read_frame(BytesIO(b""), 1024))

    def test_rejects_non_finite_json_and_invalid_utf8(self):
        bad_nan = b'{"protocol_version":1,"id":"1","op":"ping","payload":{"x":NaN}}'
        with self.assertRaises(pw.ProtocolError):
            pw.read_frame(BytesIO(pw.PROTOCOL_MAGIC + struct.pack(">I", len(bad_nan)) + bad_nan), 1024)

        bad_utf8 = b"\xff\xfe\xfd"
        with self.assertRaises(pw.ProtocolError):
            pw.read_frame(BytesIO(pw.PROTOCOL_MAGIC + struct.pack(">I", len(bad_utf8)) + bad_utf8), 1024)

    def test_zero_opencv_videoio_references(self):
        self.assertEqual([], find_cv2_videoio_references([ROOT / "python_worker.py"]))


class PythonWorkerSubprocessContractTests(unittest.TestCase):
    def _spawn(self, *extra_args):
        return subprocess.Popen(
            [sys.executable, "-B", "-X", "utf8", str(ROOT / "python_worker.py"), *extra_args],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def _call(self, proc, req_id, op, payload=None):
        pw.write_frame(
            proc.stdin,
            {"protocol_version": 1, "id": req_id, "op": op, "payload": payload or {}},
            pw.DEFAULT_MAX_FRAME_BYTES,
        )
        return pw.read_frame(proc.stdout, pw.DEFAULT_MAX_FRAME_BYTES)

    def test_plan_export_pes_and_codec_parity_on_single_warm_process(self):
        fixture = ROOT / "vi_du.png"
        with TemporaryDirectory(prefix="mau-theu-pyworker-") as td:
            tmp = Path(td)
            unicode_dir = tmp / "thư mục mẫu thêu"
            unicode_dir.mkdir()
            unicode_png = unicode_dir / "mẫu thử 1.png"
            unicode_png.write_bytes(fixture.read_bytes())

            # One-shot baseline plan via ve_theu.py
            oneshot_plan = subprocess.run(
                [sys.executable, "-B", "-X", "utf8", str(ROOT / "ve_theu.py"), str(unicode_png),
                 "--app", "pe-design", "--width-mm", "80", "--stitch", "auto", "--plan", "--plan-for-pes"],
                cwd=str(ROOT), capture_output=True, text=True, check=True,
            )
            baseline_plan = json.loads(oneshot_plan.stdout)

            with self._spawn() as proc:
                try:
                    p1 = self._call(proc, "1", "ping")
                    self.assertTrue(p1["ok"])
                    pid = p1["result"]["pid"]

                    src = self._call(proc, "2", "source_preview", {"image": str(unicode_png)})
                    self.assertTrue(src["ok"])
                    self.assertTrue(src["result"]["png"])
                    self.assertEqual(4, len(src["result"]["frame"]))

                    plan_resp = self._call(proc, "3", "plan", {
                        "image": str(unicode_png),
                        "app": "pe-design",
                        "width_mm": 80,
                        "stitch": "auto",
                        "plan_for_pes": True,
                    })
                    self.assertTrue(plan_resp["ok"])
                    self.assertEqual(baseline_plan, plan_resp["result"])

                    # Error isolation: bad request must not kill the warm process.
                    bad = self._call(proc, "4", "plan", {
                        "image": str(tmp / "khong-ton-tai.png"),
                        "app": "pe-design",
                        "width_mm": 80,
                    })
                    self.assertFalse(bad["ok"])
                    self.assertEqual("image_missing", bad["error"]["code"])

                    # Export PES over the same warm worker.
                    pes_out = unicode_dir / "mẫu xuất.pes"
                    review = {
                        "schema_version": 1,
                        "target": "pe-design",
                        "width_mm": baseline_plan["width_mm"],
                        "height_mm": baseline_plan["height_mm"],
                        "tatami_row_spacing_mm": 0.35,
                        "satin_row_spacing_mm": 0.36,
                        "pull_compensation_mm": 0.25,
                        "underlay_row_spacing_mm": 2.0,
                        "underlay_angle_offset_deg": 90,
                        "satin_underlay": "auto",
                        "export_diagnostics": True,
                        "allow_partial_export": False,
                        "regions": [
                            {"region": r["region"], "shapes": r["shapes"]}
                            for r in baseline_plan["regions"]
                        ],
                        "shapes": baseline_plan["shapes"],
                    }
                    exp_resp = self._call(proc, "5", "export_pes", {
                        "target": "pe-design",
                        "output_path": str(pes_out),
                        "review": review,
                    })
                    self.assertTrue(exp_resp["ok"], exp_resp)
                    self.assertEqual("completed", exp_resp["result"]["stage"])
                    self.assertTrue(pes_out.is_file())

                    # Codec import of the exported PES over the same warm worker.
                    imp_resp = self._call(proc, "6", "codec", {
                        "version": 1,
                        "command": "import",
                        "path": str(pes_out),
                    })
                    self.assertTrue(imp_resp["ok"], imp_resp)
                    doc = imp_resp["result"]["document"]
                    self.assertEqual("pes", doc["sourceFormat"])
                    self.assertGreater(len(doc["blocks"]), 0)

                    # Codec lossy export guard must surface lossy_conversion without killing worker.
                    dst_out = unicode_dir / "mẫu xuất.dst"
                    lossy_resp = self._call(proc, "7", "codec", {
                        "version": 1,
                        "command": "export",
                        "path": str(dst_out),
                        "document": doc,
                        "options": {"allowLossy": False, "sidecar": "none", "overwrite": False},
                    })
                    self.assertFalse(lossy_resp["ok"])
                    self.assertEqual("lossy_conversion", lossy_resp["error"]["code"])
                    self.assertFalse(dst_out.exists())

                    # Explicit allowLossy + EDR sidecar succeeds on same warm PID.
                    dst_ok = self._call(proc, "8", "codec", {
                        "version": 1,
                        "command": "export",
                        "path": str(dst_out),
                        "document": doc,
                        "options": {"allowLossy": True, "sidecar": "edr", "overwrite": False},
                    })
                    self.assertTrue(dst_ok["ok"], dst_ok)
                    self.assertTrue(dst_out.is_file())
                    self.assertTrue(dst_out.with_suffix(".edr").is_file())

                    # Verify single warm PID throughout all requests.
                    p2 = self._call(proc, "9", "ping")
                    self.assertEqual(pid, p2["result"]["pid"])

                    bye = self._call(proc, "10", "shutdown")
                    self.assertTrue(bye["ok"])
                    self.assertEqual(0, proc.wait(timeout=5))
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()

    def test_optional_pes_module_missing_keeps_preview_alive(self):
        launch = (
            "import runpy, sys\n"
            "sys.modules['pes_export'] = None\n"
            "script = sys.argv.pop(1)\n"
            "runpy.run_path(script, run_name='__main__')\n"
        )
        with subprocess.Popen(
            [sys.executable, "-B", "-X", "utf8", "-c", launch, str(ROOT / "python_worker.py")],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as proc:
            try:
                plan_resp = self._call(proc, "1", "plan", {
                    "image": str(ROOT / "vi_du.png"),
                    "app": "pe-design",
                    "width_mm": 80,
                    "plan_for_pes": True,
                })
                self.assertTrue(plan_resp["ok"], plan_resp)

                exp_resp = self._call(proc, "2", "export_pes", {
                    "target": "pe-design",
                    "output_path": str(ROOT / "unused.pes"),
                    "review": {
                        "schema_version": 1,
                        "target": "pe-design",
                        "width_mm": plan_resp["result"]["width_mm"],
                        "height_mm": plan_resp["result"]["height_mm"],
                        "regions": [{"region": r["region"], "shapes": r["shapes"]} for r in plan_resp["result"]["regions"]],
                        "shapes": plan_resp["result"]["shapes"],
                    },
                })
                self.assertFalse(exp_resp["ok"])
                self.assertEqual("pes_export_unavailable", exp_resp["error"]["code"])

                # Worker stays alive after optional module error.
                ping = self._call(proc, "3", "ping")
                self.assertTrue(ping["ok"])
                self._call(proc, "4", "shutdown")
                self.assertEqual(0, proc.wait(timeout=5))
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()

    def test_stdout_noise_is_redirected_to_stderr_without_corrupting_frames(self):
        harness = (
            "import sys\n"
            "import python_worker as pw\n"
            "proto_in, proto_out = pw._configure_protocol_streams()\n"
            "print('STRAY_STDOUT_NOISE', flush=True)\n"
            "state = pw.WorkerState()\n"
            "raise SystemExit(pw.serve_loop(proto_in, proto_out, state))\n"
        )
        with subprocess.Popen(
            [sys.executable, "-B", "-X", "utf8", "-c", harness],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as proc:
            try:
                reply = self._call(proc, "1", "ping")
                self.assertTrue(reply["ok"])
                self._call(proc, "2", "shutdown")
                self.assertEqual(0, proc.wait(timeout=5))
                stderr_text = proc.stderr.read().decode("utf-8", errors="replace")
                self.assertIn("STRAY_STDOUT_NOISE", stderr_text)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()


if __name__ == "__main__":
    unittest.main()
