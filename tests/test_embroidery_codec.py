"""Offline codec acceptance tests with synthetic, independently stated geometry."""

import copy
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import pyembroidery as emb

from embroidery_codec import dispatch
from embroidery_formats.document import CodecError
from embroidery_formats.machine import LossyConversion
from embroidery_formats.outline import point_inside
from embroidery_formats.sheet import stop_rows

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).with_name("codec_fixtures")


def commands(*records):
    return [{"cmd": name, "x": x, "y": y} for name, x, y in records]


def synthetic_document():
    return {"sourceFormat": "synthetic", "threads": [{"rgb": "#11AA44"}, {"rgb": "#AA3388"}], "blocks": [
        {"thread": 0, "commands": commands(("JUMP", -1.24, 2.26), ("STITCH", .16, 3.19), ("STITCH", 2.24, 1.71))},
        {"thread": 1, "commands": commands(("JUMP", 7.14, -1.22), ("STITCH", 8.26, -2.34), ("STITCH", 8.74, -2.57))},
    ]}


def request(action, path=None, document=None, **options):
    data = {"version": 1, "command": action, "options": options}
    if path is not None:
        data["path"] = str(path)
    if document is not None:
        data["document"] = document
    return data


def invoke(action, path=None, document=None, **options):
    warnings = []
    result = dispatch(request(action, path, document, **options), warnings)
    return result, warnings


def raw_positions(pattern, code):
    return [(round(x, 5), round(y, 5)) for x, y, flag in pattern.stitches if flag & emb.COMMAND_MASK == code]


class CodecTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_round_trip_mandatory_formats(self):
        seed = self.root / "Mẫu nguồn.pes"
        invoke("export", seed, synthetic_document())
        original = invoke("import", seed)[0]["document"]
        self.assertEqual([thread["rgb"] for thread in original["threads"]], ["#11AA44", "#AA3388"])
        edited = copy.deepcopy(original)
        edited["blocks"].reverse()
        edited["threads"][1].update(rgb="#ED171F", name="Chỉ đỏ", brand="Xưởng", number="800")
        edited["threads"][0].update(rgb="#0A55A3", name="Chỉ xanh")
        last = edited["blocks"][0]["commands"]
        last.pop()  # END will be emitted at the new last stage.
        last.extend(commands(("JUMP", 11.14, 3.26), ("STITCH", 12.34, 4.16)))

        formats = (
            ("pes6", "PES", {}, ("#ED171F", "#0A55A3"), None),
            ("pes1", "pes", {"pesVersion": 1}, ("#ED171F", "#0A55A3"), None),
            ("dst-edr", "dst", {}, ("#ED171F", "#0A55A3"), "edr"),
            ("dst-inf", "DST", {"sidecar": "inf"}, ("#ED171F", "#0A55A3"), "inf"),
            ("jef", "jef", {"hoop": {"widthMm": 140, "heightMm": 200}}, ("#F0331F", "#386CAE"), None),
            ("exp", "exp", {"sidecar": "inf"}, ("#ED171F", "#0A55A3"), "inf"),
            ("vp3", "vp3", {}, ("#ED171F", "#ED171F", "#0A55A3"), None),
            ("u01", "u01", {"sidecar": "edr"}, ("#ED171F", "#0A55A3"), "edr"),
            ("pec", "pec", {}, ("#ED171F", "#0A55A3"), None),
            ("xxx", "xxx", {}, ("#ED171F", "#0A55A3"), None),
        )
        for label, suffix, options, colors, sidecar in formats:
            with self.subTest(format=label):
                output = self.root / f"Đã chỉnh {label}.{suffix}"
                result, warnings = invoke("export", output, edited, allowLossy=True, **options)
                self.assertEqual(Path(result["outputPaths"][0]), output)
                is_jef = label == "jef"
                if label == "vp3":
                    self.assertTrue(any("same-color stop" in item for item in warnings))
                if sidecar:
                    self.assertEqual(Path(result["outputPaths"][1]), output.with_suffix("." + sidecar))
                    side = emb.read(str(output.with_suffix("." + sidecar)))
                    self.assertEqual([thread.hex_color().upper() for thread in side.threadlist], list(colors))
                else:
                    self.assertEqual(len(result["outputPaths"]), 1)

                raw = emb.read(str(output))
                self.assertEqual(raw_positions(raw, emb.STITCH),
                                 [(83, -23), (87, -26), (123, 42), (2, 32), (22, 17)])
                jumps = [(71, -12), (111, 33), (-12, 23)]
                if label in ("dst-edr", "dst-inf", "jef", "exp", "u01", "xxx"):
                    jumps.insert(2, (56, 32))
                self.assertEqual(raw_positions(raw, emb.JUMP), jumps)
                self.assertEqual(tuple(raw.bounds()), (-12, -26, 123, 42))
                if label in ("pes6", "pes1"):
                    self.assertTrue(output.read_bytes().startswith(b"#PES0060" if label == "pes6" else b"#PES0001"))
                decoded = invoke("import", output)[0]["document"]
                self.assertEqual([thread["rgb"] for thread in decoded["threads"]], list(colors))
                self.assertEqual(decoded["boundsMm"], [-1.2, -2.6, 12.3, 4.2])
                self.assertEqual(decoded["hoop"], {"widthMm": 140, "heightMm": 200} if is_jef else None)
                self.assertEqual(len(decoded["blocks"]), len(colors))
                if label in ("pes6", "vp3", "dst-inf", "exp"):
                    self.assertEqual(decoded["threads"][0]["name"], "Chỉ đỏ")
                if label in ("pes6", "vp3"):
                    self.assertEqual(decoded["threads"][0]["number"], "800")
                if is_jef:
                    self.assertEqual(decoded["threads"][0]["provenance"], "native_palette")
                    self.assertEqual(struct.unpack_from("<I", output.read_bytes(), 32)[0], 2)

    def test_reordered_block_without_leading_jump_keeps_original_anchor(self):
        d = synthetic_document()
        d["blocks"] = [
            {"thread": 1, "entry": [5, 0], "commands":
                commands(("COLOR_CHANGE", 5, 0), ("STITCH", 6, 2), ("STITCH", 7, 3))},
            {"thread": 0, "entry": [0, 0], "commands": commands(("STITCH", 2, 1))},
        ]
        path = self.root / "anchors.exp"
        invoke("export", path, d)
        raw = emb.read_exp(str(path))
        self.assertEqual(raw_positions(raw, emb.STITCH), [(60, 20), (70, 30), (20, 10)])
        self.assertEqual(raw_positions(raw, emb.JUMP), [(50, 0), (0, 0)])

    def test_vp3_requires_consent_and_preserves_axis_relocation(self):
        path = self.root / "axis.vp3"
        d = synthetic_document()
        d["blocks"][0]["commands"].extend(commands(("JUMP", 0, 5), ("STITCH", 1, 6)))
        with self.assertRaises(LossyConversion):
            invoke("export", path, d)
        self.assertFalse(path.exists())
        invoke("export", path, d, allowLossy=True)
        decoded = invoke("import", path)[0]["document"]
        self.assertEqual(decoded["blocks"][1]["commands"][1:3],
                         commands(("JUMP", 0, 5), ("STITCH", 1, 6)))

    def test_sidecars_missing_malformed_conflicting_and_case(self):
        path = self.root / "Mẫu.DST"
        invoke("export", path, synthetic_document())
        edr = path.with_suffix(".edr")
        upper = path.with_suffix(".EDR")
        edr.rename(upper)
        self.assertEqual(invoke("import", path)[0]["document"]["threads"][0]["rgb"], "#11AA44")
        upper.unlink()
        other = self.root / "other.edr"
        other.write_bytes(bytes.fromhex("00000000FFFFFF00"))
        decoded, warnings = invoke("import", path)
        self.assertEqual([item["rgb"] for item in decoded["document"]["threads"]], [None, None])
        self.assertTrue(any("No usable" in warning for warning in warnings))

        inf_document = synthetic_document()
        inf_document["threads"][0].update(rgb="#111111", name="Chỉ mẫu", brand="Dùng thử")
        invoke("export", path, inf_document, sidecar="inf")
        upper.write_bytes(bytes.fromhex("00000000FFFFFF00"))
        self.assertEqual(invoke("import", path)[0]["document"]["threads"][0]["rgb"], "#000000")
        upper.write_bytes(b"bad")
        result, warnings = invoke("import", path)
        self.assertEqual(result["document"]["threads"][0]["name"], "Chỉ mẫu")
        self.assertEqual(result["document"]["threads"][0]["rgb"], "#111111")
        self.assertTrue(any("Ignored" in warning for warning in warnings))
        with self.assertRaises(CodecError):
            invoke("export", path, inf_document, sidecar="inf")
        path.with_suffix(".inf").write_bytes(b"\0" * 20)
        self.assertEqual(invoke("import", path)[0]["document"]["threads"][0]["rgb"], None)

    def test_machine_and_companion_are_restored_when_primary_replace_fails(self):
        target = self.root / "existing.dst"
        invoke("export", target, synthetic_document())
        color = target.with_suffix(".edr")
        before = (target.read_bytes(), color.read_bytes())
        edited = synthetic_document()
        edited["threads"][0]["rgb"] = "#000000"
        real_replace = os.replace

        def fail_primary(source, destination):
            if destination == target:
                raise OSError("injected write failure")
            real_replace(source, destination)

        with patch("embroidery_formats.sidecars.os.replace", side_effect=fail_primary):
            with self.assertRaisesRegex(OSError, "injected"):
                invoke("export", target, edited)
        self.assertEqual((target.read_bytes(), color.read_bytes()), before)
        self.assertEqual(set(self.root.iterdir()), {target, color})

    def test_jef_preserves_multiple_pauses_and_explicit_trim(self):
        d = synthetic_document()
        d["blocks"][0]["commands"].extend(commands(("TRIM", 2.24, 1.71), ("STOP", 2.24, 1.71),
                                                   ("STITCH", 3.4, 2.2), ("STOP", 3.4, 2.2)))
        path = self.root / "pause.jef"
        invoke("export", path, d, allowLossy=True)
        imported = invoke("import", path)[0]["document"]
        self.assertEqual([item["cmd"] for item in imported["blocks"][0]["commands"]],
                         ["JUMP", "STITCH", "STITCH", "TRIM", "STOP", "STITCH", "STOP"])
        self.assertEqual(len(imported["blocks"]), 2)

    def test_u01_preserves_explicit_fifteenth_needle(self):
        d = synthetic_document()
        d["blocks"][0]["commands"].insert(0, dict(commands(("NEEDLE_SET", 0, 0))[0], needle=15))
        path = self.root / "needle.u01"
        invoke("export", path, d, sidecar="edr")
        raw = emb.read_u01(str(path))
        self.assertEqual(emb.decode_embroidery_command(raw.stitches[0][2])[2], 15)
        self.assertEqual(invoke("import", path)[0]["document"]["blocks"][0]["commands"][0]["needle"], 15)

    def test_excessive_length_and_hoop_checks(self):
        d = synthetic_document()
        d["blocks"][0]["commands"].append(commands(("STITCH", 31, 28))[0])
        path = self.root / "limit.dst"
        with self.assertRaises(LossyConversion):
            invoke("export", path, d)
        with self.assertRaisesRegex(CodecError, "exceeds the selected hoop"):
            invoke("export", path, d, allowLossy=True, hoop={"widthMm": 10, "heightMm": 10})
        invoke("export", path, d, allowLossy=True)
        raw = emb.read_dst(str(path))
        self.assertIn((310, 280), raw_positions(raw, emb.STITCH))

    def test_hus_import_edit_convert_and_export_unavailable(self):
        source = FIXTURES / "synthetic.hus"
        raw = emb.read(str(source))
        geometry = [(30, 10), (35, 15), (70, -25)]
        self.assertEqual(raw_positions(raw, emb.STITCH), geometry)
        self.assertEqual(raw_positions(raw, emb.JUMP), [(10, 20), (60, -15)])
        d = invoke("import", source)[0]["document"]
        self.assertEqual(len(d["blocks"]), 2)
        self.assertEqual(d["boundsMm"], [1, -2.5, 7, 2])
        self.assertIsNone(d["hoop"])
        d["threads"][1]["rgb"] = "#ABCDEF"
        dest = self.root / "converted.pes"
        invoke("export", dest, d)
        self.assertEqual(raw_positions(emb.read_pes(str(dest)), emb.STITCH), geometry)
        self.assertEqual(invoke("import", dest)[0]["document"]["threads"][1]["rgb"], "#ABCDEF")
        with self.assertRaisesRegex(CodecError, "HUS export is unavailable"):
            invoke("export", self.root / "unsupported.hus", d)

    def test_svg_outline_hole_layer_order_geometry_and_negative_origin(self):
        source = FIXTURES / "ordered_hole.svg"
        original = invoke("import", source)[0]["document"]
        for actual, expected in zip(original["boundsMm"], [1, 1, 18, 11]):
            self.assertAlmostEqual(actual, expected, places=4)
        self.assertEqual(original["blocks"], [])
        self.assertEqual(len(original["outlineLayers"]), 2)
        self.assertEqual(original["outlineLayers"][0]["thread"], 0)
        red = original["outlineLayers"][0]["rings"]
        self.assertEqual(len(red), 2)
        self.assertEqual(sum(point_inside((9, 6), ring) for ring in red) % 2, 0)
        self.assertEqual(sum(point_inside((5, 2), ring) for ring in red) % 2, 1)
        for layer in original["outlineLayers"]:
            layer["rings"] = [[(x - 4, y - 3) for x, y in ring] for ring in layer["rings"]]
        path = self.root / "Lỗ và lớp.svg"
        invoke("export", path, original)
        self.assertEqual(path.read_text().count('fill-rule="evenodd"'), 2)
        decoded = invoke("import", path)[0]["document"]
        self.assertEqual(decoded["blocks"], [])
        for actual, expected in zip(decoded["boundsMm"], [-3, -2, 14, 8]):
            self.assertAlmostEqual(actual, expected, places=4)
        self.assertEqual([thread["rgb"] for thread in decoded["threads"]], ["#ED171F", "#0A55A3"])
        self.assertEqual(sum(point_inside((5, 3), ring) for ring in decoded["outlineLayers"][0]["rings"]) % 2, 0)

    def test_catalog_match_and_required_provenance(self):
        cases = (("Brother", "#ED171F", "800"), ("Janome", "#FFFF17", "204"))
        for brand, rgb, number in cases:
            with self.subTest(brand=brand):
                match = invoke("match", brand=brand, rgb=rgb)[0]["matches"][0]
                self.assertEqual((match["number"], match["deltaE"]), (number, 0))
                self.assertIn("https://", match["source"])
        for brand in ("Madeira", "Isacord"):
            with self.subTest(brand=brand):
                with self.assertRaisesRegex(CodecError, "user-owned"):
                    invoke("match", brand=brand, rgb="#FF00FF")
                path = self.root / f"{brand}.json"
                chart = {"brand": brand, "source": "Synthetic fixture, not a commercial chart",
                         "threads": [{"number": "TEST-A", "rgb": "#FF0000"},
                                     {"number": "TEST-B", "rgb": "#00FF00"}]}
                path.write_text(json.dumps(chart), encoding="utf-8")
                match = invoke("match", brand=brand, rgb="#FF2323", catalogPath=str(path))[0]["matches"][0]
                self.assertEqual(match["number"], "TEST-A")
                self.assertGreater(match["deltaE"], 0)

    def test_redigitize_keeps_instructions_and_breaks_paths_at_jump(self):
        d = synthetic_document()
        d["blocks"][0]["commands"].extend(commands(("JUMP", 15, 14), ("STITCH", 17, 15)))
        estimate, warnings = invoke("redigitize", document=d, blockIndex=0)
        self.assertEqual(estimate["document"], d)
        self.assertEqual(estimate["estimate"]["originalCommands"], d["blocks"][0]["commands"])
        regions = estimate["estimate"]["regions"]
        self.assertEqual(len(regions), 2)
        self.assertEqual(regions[1]["geometry"]["paths"], [[(15, 14), (17, 15)]])
        self.assertTrue(all(region["settings"]["underlay"] is None for region in regions))
        self.assertTrue(any("estimates" in warning for warning in warnings))

    def test_production_sheet_and_ordered_machine_stops(self):
        d = synthetic_document()
        d["threads"][1].update(name="Chỉ xanh", number="42")
        d["blocks"][0]["commands"].append(commands(("STOP", 2.24, 1.71))[0])
        rows, count = stop_rows(d)
        self.assertEqual(count, 4)
        self.assertEqual(rows[1][2], "Pause")
        self.assertEqual(rows[-1][0]["number"], "42")
        output = self.root / "Phiếu thêu.pdf"
        invoke("production-sheet", output, d)
        self.assertTrue(output.read_bytes().startswith(b"%PDF-"))
        self.assertIn(b"/MediaBox [ 0 0 595.2 841.92 ]", output.read_bytes())

    def test_utf8_cli_and_explicit_loss_error_without_mutation(self):
        output = self.root / "Xuất máy.jef"
        output.write_bytes(b"existing")
        cli = (sys.executable, "-X", "utf8", str(ROOT / "embroidery_codec.py"))
        job = request("export", output, synthetic_document())
        result = subprocess.run(cli, input=json.dumps(job, ensure_ascii=False).encode("utf-8"), capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["errorCode"], "lossy_conversion")
        self.assertEqual(output.read_bytes(), b"existing")
        job["options"]["allowLossy"] = True
        result = subprocess.run(cli, input=json.dumps(job, ensure_ascii=False).encode("utf-8"), capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Xuất máy.jef", result.stdout.decode("utf-8"))
        self.assertNotEqual(output.read_bytes(), b"existing")


if __name__ == "__main__":
    unittest.main()
