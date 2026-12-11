"""Unit and integration tests for Plan 2: Quality Gate, Simplifier, Synthetic SVG, Assisted Labeling, Manifest & Benchmark."""

from __future__ import annotations

import csv
from io import BytesIO
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import image_quality_gate as qg
import image_simplifier as simp
import mau_theu
from native_shapes import create_shapes
from pes_export import FABRIC_PRESETS, export_pes, inspect_pes
from stitch_engine import load_model
from tools import assisted_label_tool, benchmark_windows_suite, build_internal_manifest, generate_synthetic_svg
from train_model import load_manifest


MODEL_PATH = ROOT / "models" / "loai-mui.json.gz"


def _make_flat_logo_bgra(rng, size=320, *, with_hole=False):
    img = np.zeros((size, size, 4), dtype=np.uint8)
    c_body = tuple(int(v) for v in rng.integers(85, 225, size=3))
    c_border = tuple(int(v) for v in rng.integers(25, 135, size=3))
    cx, cy = size // 2, size // 2
    r_main = int(size * 0.36)
    cv2.circle(img, (cx, cy), r_main, (*c_body, 255), -1)
    cv2.circle(img, (cx, cy), r_main, (*c_border, 255), max(8, size // 26))

    eye_dx = int(size * 0.12)
    eye_y = int(cy - size * 0.08)
    eye_r = max(6, size // 28)
    cv2.circle(img, (cx - eye_dx, eye_y), eye_r, (18, 18, 22, 255), -1)
    cv2.circle(img, (cx + eye_dx, eye_y), eye_r, (18, 18, 22, 255), -1)

    if with_hole:
        hole_r = max(14, size // 14)
        cv2.circle(img, (cx, cy + int(size * 0.10)), hole_r, (0, 0, 0, 0), -1)
    else:
        cv2.rectangle(
            img,
            (cx - int(size * 0.14), cy + int(size * 0.08)),
            (cx + int(size * 0.14), cy + int(size * 0.16)),
            (30, 40, 200, 255),
            -1,
        )
    meta = {
        "left_eye": (cx - eye_dx, eye_y, eye_r),
        "right_eye": (cx + eye_dx, eye_y, eye_r),
        "hole": (cx, cy + int(size * 0.10), max(14, size // 14)) if with_hole else None,
    }
    return img, meta


def _jpeg_degrade(bgra, quality, rng):
    h, w = bgra.shape[:2]
    alpha = bgra[:, :, 3:4].astype(np.float32) / 255.0
    rgb = bgra[:, :, :3].astype(np.float32)
    backdrop = np.full((h, w, 3), 248.0, dtype=np.float32)
    comp = np.clip(rgb * alpha + backdrop * (1.0 - alpha), 0, 255).astype(np.uint8)
    if quality <= 50:
        comp = cv2.GaussianBlur(comp, (3, 3), 0.7)
        noise = rng.normal(0.0, 4.0, size=comp.shape).astype(np.float32)
        comp = np.clip(comp.astype(np.float32) + noise, 0, 255).astype(np.uint8)
    buf = BytesIO()
    Image.fromarray(cv2.cvtColor(comp, cv2.COLOR_BGR2RGB)).save(buf, format="JPEG", quality=quality)
    buf.seek(0)
    with Image.open(buf) as dec:
        bgr = cv2.cvtColor(np.asarray(dec.convert("RGB")), cv2.COLOR_RGB2BGR)
    return np.concatenate((bgr, np.full((h, w, 1), 255, dtype=np.uint8)), axis=2)


def _export_and_verify_pes(image_path: Path, width_mm: float, pes_path: Path, model):
    profile = FABRIC_PRESETS["Cotton"]
    args = SimpleNamespace(
        image=image_path,
        app="pe-design",
        width_mm=width_mm,
        colors=None,
        stitch="auto",
        fill_angle=None,
        background="auto",
        min_area_mm2=0.24,
        plan=False,
        plan_for_pes=True,
        export_pes=pes_path,
        seam_overlap_mm=profile.seam_overlap_mm,
    )
    shapes, _ = create_shapes(args, model)
    export_pes(shapes, pes_path, fabric_profile=profile)
    info = inspect_pes(pes_path)
    return info


class QualityGateTests(unittest.TestCase):
    def test_family_split_end_to_end_evaluation_recall_latency_and_parity(self):
        rng = np.random.default_rng(123)
        with TemporaryDirectory(prefix="mau-theu-qg-") as td:
            td_path = Path(td)
            src_dir = td_path / "sources"
            src_dir.mkdir()
            flat_sources = []
            for fam_idx in range(20):
                fam_name = f"logo-{fam_idx:02d}"
                img, _ = _make_flat_logo_bgra(rng, size=280, with_hole=(fam_idx % 2 == 0))
                p = src_dir / f"{fam_name}.png"
                cv2.imwrite(str(p), img)
                flat_sources.append((fam_name, p))

            eval_dir = td_path / "eval"
            train_samples, eval_manifest = qg.build_family_split_dataset(
                flat_sources, eval_dir=eval_dir, width_mm=80.0, seed=42, eval_ratio=0.25
            )
            model_file = td_path / "qg.json.gz"
            _, clf = qg.train_quality_gate(train_samples, out_model_path=model_file)
            self.assertTrue(model_file.is_file())
            self.assertLessEqual(model_file.stat().st_size, 80 * 1024)

            eval_summary = qg.evaluate_quality_gate(model_file, eval_manifest)
            self.assertGreaterEqual(eval_summary["difficult_recall_any"], 0.95)
            self.assertGreaterEqual(eval_summary["difficult_recall_exact"], 0.90)
            self.assertLessEqual(eval_summary["median_e2e_ms"], 80.0)
            self.assertLessEqual(eval_summary["p95_e2e_ms"], 150.0)
            self.assertEqual(len(eval_summary["confusion_matrix"]), 3)

            # Pure NumPy vs sklearn parity on disk eval images
            loaded = qg.load_quality_gate(model_file)
            man = json.loads(eval_manifest.read_text(encoding="utf-8"))
            vecs = [qg.extract_quality_features(eval_dir / item["path"], width_mm=80.0)[0] for item in man["samples"]]
            sk_probs = clf.predict_proba(np.asarray(vecs, dtype=np.float32))
            for vec, sk_p in zip(vecs, sk_probs):
                _, _, probs_map = qg.classify_quality_gate(loaded, vec)
                np_p = np.asarray([probs_map[c] for c in loaded["classes"]])
                self.assertLess(float(np.max(np.abs(np_p - sk_p))), 1e-4)


class ImageSimplifierTests(unittest.TestCase):
    def test_auto_mode_passes_through_ready_flat_unmodified(self):
        rng = np.random.default_rng(55)
        with TemporaryDirectory(prefix="mau-theu-auto-") as td:
            td_path = Path(td)
            sources = []
            for i in range(10):
                im, _ = _make_flat_logo_bgra(rng, size=260)
                p = td_path / f"src-{i}.png"
                cv2.imwrite(str(p), im)
                sources.append((f"fam-{i}", p))
            train_s, _ = qg.build_family_split_dataset(sources, width_mm=80.0, seed=7)
            qg_path = td_path / "qg.json.gz"
            qg.train_quality_gate(train_s, out_model_path=qg_path)

            clean_logo, _ = _make_flat_logo_bgra(rng, size=260)
            in_png = td_path / "clean.png"
            out_png = td_path / "auto_out.png"
            cv2.imwrite(str(in_png), clean_logo)

            res = simp.simplify_image(in_png, out_png, mode="auto", width_mm=80.0, quality_model_path=qg_path)
            self.assertEqual(res["mode"], "direct")
            self.assertFalse(res["applied"])
            self.assertTrue(res["passthrough"])
            self.assertEqual(in_png.read_bytes(), out_png.read_bytes())

    def test_flat_simplify_across_qualities_sizes_preserves_eye_roi_and_hole_and_exports_pes(self):
        rng = np.random.default_rng(42)
        model = load_model(MODEL_PATH)
        flat, meta = _make_flat_logo_bgra(rng, size=320, with_hole=True)

        with TemporaryDirectory(prefix="mau-theu-simp-") as td:
            td_path = Path(td)
            # 1. Verify real transparent interior hole + eye ROIs survive flat_simplify on noisy transparent PNG
            noisy_png_arr = flat.copy()
            fg_mask = noisy_png_arr[:, :, 3] >= 245
            noise = rng.normal(0.0, 12.0, size=noisy_png_arr[:, :, :3].shape).astype(np.float32)
            noisy_png_arr[fg_mask, :3] = np.clip(
                noisy_png_arr[fg_mask, :3].astype(np.float32) + noise[fg_mask], 0, 255
            ).astype(np.uint8)
            noisy_png = td_path / "noisy_with_hole.png"
            simp_hole_png = td_path / "simp_with_hole.png"
            cv2.imwrite(str(noisy_png), noisy_png_arr)
            res_hole = simp.simplify_image(noisy_png, simp_hole_png, mode="flat_simplify", target_colors=5, width_mm=80.0)
            self.assertGreaterEqual(res_hole["micro_region_reduction_pct"], 50.0)
            out_hole = cv2.imread(str(simp_hole_png), cv2.IMREAD_UNCHANGED)
            hx, hy, hr = meta["hole"]
            yy, xx = np.ogrid[:out_hole.shape[0], :out_hole.shape[1]]
            hole_core = ((xx - hx) ** 2 + (yy - hy) ** 2) <= max(3, hr // 2) ** 2
            self.assertGreaterEqual(float(np.mean(out_hole[hole_core, 3] < 128)), 0.90)

            # 2. Verify JPEG-degraded opaque inputs across q=(30,50,70) and width=(80,22) mm
            flat_solid, meta_solid = _make_flat_logo_bgra(rng, size=320, with_hole=False)
            for q in (30, 50, 70):
                for width_mm in (80.0, 22.0):
                    deg = _jpeg_degrade(flat_solid, q, rng)
                    deg_png = td_path / f"deg_q{q}_{int(width_mm)}.png"
                    simp_png = td_path / f"simp_q{q}_{int(width_mm)}.png"
                    cv2.imwrite(str(deg_png), deg)

                    res = simp.simplify_image(
                        deg_png, simp_png, mode="flat_simplify", target_colors=5, width_mm=width_mm
                    )
                    self.assertTrue(simp_png.is_file())
                    self.assertTrue(res["applied"])
                    self.assertLessEqual(res["after_colors"], 6)
                    if q <= 50 and width_mm == 80.0 and res["before_micro_regions"] > 0:
                        self.assertGreaterEqual(res["micro_region_reduction_pct"], 50.0)

                    out_img = cv2.imread(str(simp_png), cv2.IMREAD_UNCHANGED)
                    for key in ("left_eye", "right_eye"):
                        ex, ey, er = meta_solid[key]
                        yy, xx = np.ogrid[:out_img.shape[0], :out_img.shape[1]]
                        roi = ((xx - ex) ** 2 + (yy - ey) ** 2) <= max(2, er - 1) ** 2
                        dark_in_roi = np.count_nonzero(
                            roi & (out_img[:, :, 3] >= 245) & (out_img[:, :, :3].max(axis=2) < 90)
                        )
                        self.assertGreater(dark_in_roi, 4, f"Missing eye pixels in {key} at q={q}, w={width_mm}")

                    if width_mm == 80.0:
                        info = _export_and_verify_pes(simp_png, width_mm, td_path / f"out_q{q}.pes", model)
                        self.assertGreater(info["stitches"], 50)
                        self.assertLessEqual(info["max_stitch_mm"], 6.8)
                        self.assertEqual(info["zero_len_stitches"], 0)

    def test_portrait_line_and_poster_both_export_valid_pes_and_onnx_branch(self):
        rng = np.random.default_rng(77)
        photo = qg.generate_synthetic_photo_like(rng, size=260)
        model = load_model(MODEL_PATH)
        with TemporaryDirectory(prefix="mau-theu-portrait-") as td:
            td_path = Path(td)
            line_png = td_path / "line.png"
            poster_png = td_path / "poster.png"
            r_line = simp.simplify_image(photo, line_png, mode="portrait_line", width_mm=80.0)
            r_post = simp.simplify_image(photo, poster_png, mode="portrait_poster", target_colors=5, width_mm=80.0)
            self.assertLessEqual(r_line["after_colors"], 2)
            self.assertLessEqual(r_post["after_colors"], 6)

            for label, png_p in (("line", line_png), ("poster", poster_png)):
                info = _export_and_verify_pes(png_p, 80.0, td_path / f"{label}.pes", model)
                self.assertGreater(info["stitches"], 40, label)
                self.assertLessEqual(info["max_stitch_mm"], 6.8, label)
                self.assertEqual(info["zero_len_stitches"], 0, label)

            fake_onnx = td_path / "u2netp.onnx"
            fake_onnx.write_bytes(b"fake")
            fg_mask = np.zeros((260, 260), dtype=bool)
            fg_mask[40:220, 40:220] = True
            with patch("image_simplifier._u2net_foreground", return_value=fg_mask) as mock_u2:
                out_fg = simp._remove_background(photo, remove_bg=True, u2net_onnx=fake_onnx)
                mock_u2.assert_called_once()
                self.assertTrue(np.array_equal(out_fg, fg_mask))
            with patch("image_simplifier._u2net_foreground", side_effect=RuntimeError("bad onnx")):
                fallback_fg = simp._remove_background(photo, remove_bg=True, u2net_onnx=fake_onnx)
                self.assertEqual(fallback_fg.shape, (260, 260))


class ToolsIntegrationTests(unittest.TestCase):
    def test_manifest_overlap_guard_and_human_preservation(self):
        with TemporaryDirectory(prefix="mau-theu-man-guard-") as td:
            td_path = Path(td)
            fake_root = td_path / "empty_root"
            fake_root.mkdir()
            out_dir = td_path / "corpus"
            syn_dir = out_dir / "synthetic"
            generate_synthetic_svg.generate_synthetic_corpus(syn_dir, count=6, seed=42)
            marker = syn_dir / "KEEP_ME.txt"
            marker.write_text("must not be deleted", encoding="utf-8")

            with self.assertRaises(ValueError):
                build_internal_manifest.build_internal_corpus(fake_root, out_dir, materialize_dir=out_dir)
            self.assertTrue(marker.is_file())
            marker.unlink()

            build_internal_manifest.build_internal_corpus(fake_root, out_dir)
            man_path = out_dir / "manifest.json"
            man = json.loads(man_path.read_text(encoding="utf-8"))
            human_sample = json.loads(json.dumps(man["samples"][0]))
            human_sample["id"] = "human-kept-001"
            human_sample["family"] = "human-kept-fam"
            human_sample["provenance"] = {"kind": "human", "reviewed_by": "Tho A", "reference": "Phieu #1"}
            man["samples"].append(human_sample)
            man_path.write_text(json.dumps(man, indent=2), encoding="utf-8")

            res = build_internal_manifest.build_internal_corpus(fake_root, out_dir, overwrite_manifest=False)
            self.assertEqual(res["preserved_human_samples"], 1)
            reloaded = json.loads(man_path.read_text(encoding="utf-8"))
            self.assertIn("human-kept-001", {s["id"] for s in reloaded["samples"]})

    def test_assisted_label_requires_explicit_human_confirmation_and_preserves_family(self):
        rng = np.random.default_rng(9)
        with TemporaryDirectory(prefix="mau-theu-assist-") as td:
            td_path = Path(td)
            corpus_dir = td_path / "corpus"
            corpus_dir.mkdir()
            png_art = corpus_dir / "logo-test.png"
            im, _ = _make_flat_logo_bgra(rng, 240)
            cv2.imwrite(str(png_art), im)

            review_dir = corpus_dir / "review"
            prep = assisted_label_tool.prepare_batch(
                [png_art], review_dir, family="studio-fam-0099", split="dev"
            )
            self.assertEqual(prep["samples"], 1)
            man_path = corpus_dir / "manifest.json"

            with self.assertRaisesRegex(ValueError, "confirmation"):
                assisted_label_tool.verify_batch(
                    review_dir,
                    reviewed_by="Nguyen Van A",
                    reference="Phieu #99",
                    register_manifest=man_path,
                )

            csv_p = review_dir / "logo-test.nhan.csv"
            with csv_p.open(encoding="utf-8-sig") as rf:
                rows = list(csv.DictReader(rf))
            with csv_p.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                w.writeheader()
                for row in rows:
                    row["xac_nhan"] = "1"
                    w.writerow(row)

            with self.assertRaisesRegex(ValueError, "non-default"):
                assisted_label_tool.verify_batch(
                    review_dir,
                    reviewed_by="studio-digitizer",
                    reference="Phieu #99",
                    register_manifest=man_path,
                )

            ver = assisted_label_tool.verify_batch(
                review_dir,
                reviewed_by="Nguyen Van A",
                reference="Phieu #99",
                register_manifest=man_path,
            )
            self.assertEqual(ver["registered_samples"], 1)
            man = json.loads(man_path.read_text(encoding="utf-8"))
            self.assertEqual(man["samples"][0]["family"], "studio-fam-0099")
            self.assertEqual(man["samples"][0]["split"], "dev")
            self.assertEqual(man["samples"][0]["provenance"]["kind"], "human")

            outside_art = td_path / "outside.png"
            cv2.imwrite(str(outside_art), im)
            outside_rev = corpus_dir / "review_out"
            assisted_label_tool.prepare_batch([outside_art], outside_rev, split="dev")
            with self.assertRaisesRegex(ValueError, "inside manifest directory"):
                assisted_label_tool.verify_batch(
                    outside_rev,
                    reviewed_by="Nguyen Van A",
                    reference="Phieu #100",
                    register_manifest=man_path,
                    confirm_all=True,
                )

    def test_benchmark_edge_padding_round_robin_exit_code_and_ab(self):
        solid = np.ones((160, 160), dtype=bool)
        interior = benchmark_windows_suite.compute_interior_mask(solid, edge_inset_mm=0.40, px_per_mm=16.0)
        area_mm2 = float(np.count_nonzero(interior)) / (16.0 ** 2)
        self.assertAlmostEqual(area_mm2, 85.5625, delta=1.5)
        self.assertLess(area_mm2, 90.0)

        rng = np.random.default_rng(11)
        with TemporaryDirectory(prefix="mau-theu-bench-unit-") as td:
            td_path = Path(td)
            d1, d2 = td_path / "d1", td_path / "d2"
            d1.mkdir()
            d2.mkdir()
            for i in range(3):
                im1, _ = _make_flat_logo_bgra(rng, 220)
                cv2.imwrite(str(d1 / f"a{i}.png"), im1)
                cv2.imwrite(str(d2 / f"b{i}.png"), _jpeg_degrade(im1, 40, rng))

            picked = benchmark_windows_suite._collect_inputs([d1, d2], limit=4)
            self.assertEqual([p.parent.name for p in picked], ["d1", "d2", "d1", "d2"])

            rep = benchmark_windows_suite.run_benchmark(
                [d1 / "a0.png", d2 / "b0.png"],
                model_a_path=MODEL_PATH,
                simplify_b=True,
                width_mm=80.0,
                out_md=td_path / "ab.md",
                out_json=td_path / "ab.json",
            )
            self.assertEqual(rep["summary_a"]["total"], 2)
            self.assertIsNotNone(rep["summary_common_ok"])
            self.assertIn("qg_status", rep["results_a"][0])
            self.assertIn("applied_preprocess", rep["results_b"][0])

            bad = td_path / "bad.png"
            cv2.imwrite(str(bad), np.zeros((16, 16, 4), dtype=np.uint8))
            proc = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(ROOT / "tools" / "benchmark_windows_suite.py"),
                    "--inputs",
                    str(bad),
                    "--model-a",
                    str(MODEL_PATH),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
