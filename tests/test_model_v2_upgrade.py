import gzip
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
from pyembroidery import COLOR_CHANGE, END, STITCH, EmbPattern, EmbThread, write_pes
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from mau_theu import FEATURE_NAMES_V1, FEATURE_NAMES_V2, STITCH_TYPES, extract_regions, measure_region, measure_region_v2
from model_bundle import MODEL, REPORT, RUN, digest, json_bytes, run_bundle
from native_shapes import create_shapes
from pes_export import export_pes
from stitch_engine import classify, classify_batch, classify_proba, load_model
from test_clean_room_guard import make_clean_commercial_corpus
from test_model_pipeline import make_corpus
from train_model import evaluate, load_manifest, main as training_cli, performance, portable_gbdt, prepared_rows
from train_pes import sample_regions


ROOT = Path(__file__).resolve().parents[1]


def gbdt(trees, scores=(0.0, 0.0, 0.0), **extra):
    return {"version": 2, "model_type": "gbdt", "feature_names": list(FEATURE_NAMES_V2),
            "classes": list(STITCH_TYPES), "init_scores": list(scores), "learning_rate": 0.08,
            "trees": trees, **extra}


def write_model(path, model):
    path.write_bytes(gzip.compress(json_bytes(model), mtime=0))
    return load_model(path)


class RegionFeatureTests(unittest.TestCase):
    def test_v2_preserves_legacy_widths_on_irregular_masks(self):
        rng = np.random.default_rng(321)
        for height, width in ((1, 1), (2, 4), (17, 23), (39, 25)):
            for radius in (2, 5, 11):
                mask = np.zeros((height, width), dtype=np.uint8)
                for x, y in rng.integers([0, 0], [width, height], size=(6, 2)).tolist():
                    cv2.circle(mask, (x, y), radius, 1, -1)
                scale = 0.137
                vector, distance = measure_region_v2(mask, scale)
                depths = distance[mask > 0]
                expected = (float(2 * np.median(depths) * scale),
                            float(2 * np.percentile(depths, 90) * scale))
                self.assertEqual(expected, tuple(vector[1:3]))

    def test_solid_frame_and_thin_line_preserve_v1_and_measure_geometry(self):
        solid = np.ones((100, 100), dtype=np.uint8)
        frame = solid.copy()
        frame[15:85, 15:85] = 0
        line = np.ones((6, 100), dtype=np.uint8)
        measurements = []
        for mask in (solid, frame, line):
            legacy, legacy_distance = measure_region(mask, 0.1)
            vector, distance = measure_region_v2(mask, 0.1)
            self.assertEqual(6, len(FEATURE_NAMES_V1))
            self.assertEqual(tuple(FEATURE_NAMES_V1), tuple(FEATURE_NAMES_V2[:6]))
            self.assertEqual(18, len(vector))
            self.assertTrue(all(type(value) is float and math.isfinite(value) for value in vector))
            self.assertEqual(legacy, vector[:6])
            np.testing.assert_array_equal(legacy_distance, distance)
            depths = distance[mask != 0]
            np.testing.assert_allclose(vector[10:13], [0.2 * np.percentile(depths, 10),
                                                       0.2 * np.percentile(depths, 95),
                                                       np.std(depths) / np.mean(depths)], rtol=2e-6)
            measurements.append(vector)
        rectangle, hollow, narrow = measurements
        self.assertAlmostEqual(100.0, rectangle[0])
        self.assertEqual([0.0, 0.0, 1.0], rectangle[6:9])
        self.assertAlmostEqual(math.pi / 4, rectangle[9], delta=0.025)
        self.assertEqual(1.0, hollow[6])
        self.assertAlmostEqual(0.49, hollow[7], delta=0.035)
        self.assertAlmostEqual(0.51, hollow[8], delta=0.02)
        self.assertAlmostEqual(0.6, narrow[11], places=5)
        self.assertGreater(narrow[13], hollow[13])
        self.assertGreater(hollow[13], rectangle[13])

    def test_tiny_hole_is_filtered_and_enclosed_dot_has_lab_contrast(self):
        pinhole = np.ones((30, 30), dtype=np.uint8)
        pinhole[15:17, 15:17] = 0
        self.assertEqual(0.0, measure_region_v2(pinhole, 0.1)[0][6])

        dot = np.zeros((19, 19), dtype=np.uint8)
        cv2.circle(dot, (9, 9), 8, 1, -1)
        box = (6, 6, 19, 19)
        color_map = np.full((31, 31), 7, dtype=np.int16)
        color_map[6:25, 6:25][dot != 0] = 3
        image_lab = np.zeros((*color_map.shape, 3), dtype=np.uint8)
        image_lab[..., 0] = np.where(color_map == 3, 204, 51)
        data = dict(color_map=color_map, image_lab=image_lab, box=box, color_index=3)
        vector, _ = measure_region_v2(dot, 0.05, **data)
        np.testing.assert_allclose(vector[14:], [1.0, 0.0, 1.0, 0.6], atol=1e-7)
        color_map[color_map == 7] = -1
        vector, _ = measure_region_v2(dot, 0.05, **data)
        np.testing.assert_allclose(vector[14:], [0.0, 1.0, 0.0, 0.0], atol=1e-7)

    def test_extract_regions_keeps_legacy_vector_beside_v2(self):
        color_map = np.full((40, 40), -1, dtype=np.int16)
        color_map[4:36, 4:36] = 0
        color_map[12:28, 12:28] = 1
        image = np.zeros((40, 40, 4), dtype=np.uint8)
        image[color_map == 0] = (40, 65, 220, 255)
        image[color_map == 1] = (220, 195, 30, 255)
        args = SimpleNamespace(width_mm=12.8, min_area_mm2=0.24)
        _, regions = extract_regions(args, image, color_map=color_map)
        outer = next(region for region in regions if region["color_index"] == 0)
        self.assertEqual(outer["features"], outer["features_v2"][:6])
        self.assertGreaterEqual(outer["features_v2"][6], 1)
        self.assertEqual(1, outer["features_v2"][14])
        self.assertGreater(outer["features_v2"][15], 0)
        self.assertGreater(outer["features_v2"][16], 0)
        self.assertGreater(outer["features_v2"][17], 0)

    def test_identical_rectangles_keep_their_own_color_context(self):
        color_map = np.full((24, 60), -1, dtype=np.int16)
        color_map[4:20, 4:20] = 0
        color_map[4:20, 30:46] = 0
        color_map[4:20, 46:56] = 1
        image = np.zeros((24, 60, 4), dtype=np.uint8)
        image[color_map == 0] = (20, 20, 20, 255)
        image[color_map == 1] = (210, 210, 210, 255)
        args = SimpleNamespace(width_mm=52.0, min_area_mm2=0.24)
        _, regions = extract_regions(args, image, color_map=color_map)
        separate, adjacent = [region["features_v2"] for region in regions if region["color_index"] == 0]
        self.assertEqual(separate[:14], adjacent[:14])
        self.assertEqual([0.0, 1.0, 0.0, 0.0], separate[14:])
        self.assertEqual(1.0, adjacent[14])
        self.assertGreater(adjacent[16], 0.0)
        self.assertGreater(adjacent[17], 0.0)


class PortableModelTests(unittest.TestCase):
    def test_hgb_probability_matches_on_500_unseen_vectors_with_missing_values(self):
        rng = np.random.default_rng(20261211)
        train_x = rng.normal(size=(900, 18))
        class_ids = np.argmax(np.column_stack((train_x[:, 0] + train_x[:, 5], -train_x[:, 1],
                                               train_x[:, 2] - train_x[:, 8])), axis=1)
        train_y = np.asarray(STITCH_TYPES)[class_ids]
        test_x = rng.normal(size=(500, 18))
        train_x[::7, 0] = np.nan
        test_x[::7, 0] = np.nan
        with threadpool_limits(limits=1):
            estimator = HistGradientBoostingClassifier(max_iter=50, max_leaf_nodes=15, random_state=42)
            estimator.fit(train_x, train_y, sample_weight=rng.uniform(0.75, 1.5, len(train_y)))
            expected = estimator.predict_proba(test_x)
        document = portable_gbdt(estimator, FEATURE_NAMES_V2, estimator.classes_)
        self.assertEqual(150, len(document["trees"]))
        with tempfile.TemporaryDirectory() as temp:
            model = write_model(Path(temp) / "candidate.json.gz", document)
        self.assertLess(float(np.max(np.abs(expected - classify_proba(model, test_x)))), 1e-5)
        np.testing.assert_allclose(classify_proba(model, test_x[0]), expected[0], atol=1e-5)
        self.assertEqual([classify(model, row) for row in test_x[:12]], classify_batch(model, test_x[:12]))

    def test_v1_asset_has_the_same_prediction_with_six_or_eighteen_values(self):
        model = load_model(ROOT / "models" / "loai-mui.json.gz")
        cases = (([6.0, 0.65, 0.9, 20.0, 0.05, 0.8], "RUN", 0.9606747355313012),
                 ([25.0, 1.8, 2.6, 20.0, 0.15, 0.65], "SATIN", 0.9933333333333333),
                 ([300.0, 9.0, 17.0, 25.0, 0.78, 0.9], "TATAMI", 0.99695380660457))
        for features, label, score in cases:
            actual = classify(model, features)
            self.assertEqual(actual, classify(model, features + [1.0] * 12))
            self.assertEqual(label, actual[0])
            self.assertAlmostEqual(score, actual[1], places=14)

    def test_v2_rf_averages_leaf_probabilities_and_validates_feature_order(self):
        document = {"version": 2, "model_type": "rf", "classes": list(STITCH_TYPES),
                    "feature_names": list(FEATURE_NAMES_V2),
                    "trees": [[[6, 0.5, 1, 2], [1, 0, 0], [0, 0, 1]], [[0.1, 0.1, 0.8]]]}
        vector = np.zeros(18)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "rf.json.gz"
            model = write_model(path, document)
            np.testing.assert_allclose(classify_proba(model, vector), [0.55, 0.05, 0.4])
            vector[6] = 1
            self.assertEqual(("TATAMI", 0.9), classify(model, vector))
            document["feature_names"] = document["feature_names"][::-1]
            with self.assertRaises(ValueError):
                write_model(path, document)

    def test_gbdt_uses_guardrails_without_changing_raw_probability(self):
        trees = [{"class_index": 0, "nodes": [[0.0]]}]
        policy = {"satin_thin_boost": {"min_w": 1.1, "max_w": 2.6, "min_prob": 0.38}}
        vector = np.zeros(18)
        vector[1] = 1.2
        raw = [0.42, 0.41, 0.17]
        thin = gbdt(trees, np.log(raw), thresholds=policy)
        self.assertEqual("SATIN", classify(thin, vector)[0])
        np.testing.assert_allclose(classify_proba(thin, vector), raw)
        vector[1] = 0.6
        self.assertEqual("RUN", classify(thin, vector)[0])
        wide = gbdt(trees, np.log([0.19, 0.41, 0.40]))
        vector[11] = 9.0
        self.assertEqual("SATIN", classify(wide, vector)[0])
        vector[11] = 9.1
        self.assertEqual("TATAMI", classify(wide, vector)[0])

    def test_gbdt_loader_rejects_cycles(self):
        document = gbdt([{"class_index": 2, "nodes": [[6, 0.5, 0, 1, False], [0.0]]}])
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                write_model(Path(temp) / "cycle.json.gz", document)

    def test_normal_png_and_vector_pes_flow_uses_the_hole_feature(self):
        document = gbdt([{"class_index": 2, "nodes": [[6, 0.5, 1, 2, False], [-6.0], [6.0]]}],
                        scores=(1.0, 0.0, 0.0))
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            model = write_model(folder / "hole.json.gz", document)
            image = np.zeros((100, 100, 4), dtype=np.uint8)
            image[5:95, 5:95] = (20, 100, 230, 255)
            image[35:65, 35:65] = 0
            png, svg = folder / "ring.png", folder / "ring.svg"
            self.assertTrue(cv2.imwrite(str(png), image))
            svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">'
                           '<path fill="#e66414" fill-rule="evenodd" '
                           'd="M5 5H95V95H5Z M35 35H65V65H35Z"/></svg>', encoding="utf-8")
            for path in (png, svg):
                with self.subTest(suffix=path.suffix):
                    pes = path.with_suffix(f"{path.suffix}.pes")
                    args = SimpleNamespace(image=path, app="wilcom", colors=None, width_mm=36.0,
                                           background="auto", min_area_mm2=0.24, stitch="auto",
                                           plan=True, plan_for_pes=True, export_pes=pes)
                    shapes, plan = create_shapes(args, model)
                    self.assertEqual(["TATAMI"], [region["prediction"] for region in plan["regions"]])
                    self.assertTrue(any(shape.holes for shape in shapes))
                    export_pes(shapes, pes)
                    self.assertTrue(pes.read_bytes().startswith(b"#PES"))


class TrainingPipelineTests(unittest.TestCase):
    def test_cli_v1_uses_legacy_thin_weight_and_accepts_an_explicit_override(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = root / "manifest.json"
            manifest.write_bytes(json_bytes(make_corpus(root)))
            for name, options, expected in (("default", [], 1.0), ("custom", ["--satin-thin-weight", "1.25"], 1.25)):
                with self.subTest(name=name):
                    run = root / name
                    args = ["train_model.py", "train", "--manifest", str(manifest),
                            "--out", str(run), "--feature-version", "1", *options]
                    with patch.object(sys, "argv", args):
                        training_cli()
                    record, _ = run_bundle(run)
                    self.assertEqual(expected, record["training"]["satin_thin_weight"])

    def test_holed_macro_f1_uses_classes_present_in_the_slice(self):
        holed = np.zeros(18)
        holed[6] = 1
        solid = np.zeros(18)
        actual = ["SATIN", "TATAMI", "RUN", "SATIN"]
        features = [holed, holed, solid, holed]
        perfect = performance(actual, actual, features)["slice_metrics"]["holed_regions"]
        self.assertEqual(1.0, perfect["macro_f1"])
        self.assertEqual(["SATIN", "TATAMI"], perfect["classes"])
        self.assertEqual({"SATIN": 2, "TATAMI": 1}, perfect["support"])

        result = performance(actual, ["SATIN", "TATAMI", "RUN", "RUN"], features)
        holed_error = result["slice_metrics"]["holed_regions"]
        self.assertAlmostEqual(5 / 9, holed_error["macro_f1"])
        self.assertEqual(list(STITCH_TYPES), holed_error["classes"])
        self.assertEqual({"RUN": 0, "SATIN": 2, "TATAMI": 1}, holed_error["support"])

        empty = performance(actual, actual, [solid] * len(actual))["slice_metrics"]["holed_regions"]
        self.assertIsNone(empty["macro_f1"])
        self.assertEqual([], empty["classes"])
        self.assertEqual({}, empty["support"])

    def test_commercial_synthetic_assets_are_accepted_only_in_train(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = root / "commercial.json"
            corpus = make_clean_commercial_corpus(root)
            corpus["samples"][1]["provenance"] = {"kind": "synthetic"}
            manifest.write_bytes(json_bytes(corpus))
            loaded, _ = load_manifest(manifest, commercial=True)
            self.assertEqual("synthetic", loaded["samples"][1]["provenance"]["kind"])
            for index, split in ((2, "dev"), (3, "acceptance")):
                with self.subTest(split=split):
                    provenance = corpus["samples"][index]["provenance"]
                    corpus["samples"][index]["provenance"] = {"kind": "synthetic"}
                    manifest.write_bytes(json_bytes(corpus))
                    with self.assertRaises(ValueError):
                        load_manifest(manifest, commercial=True)
                    corpus["samples"][index]["provenance"] = provenance

    def test_pes_can_extract_multicolor_context_with_identical_legacy_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "two-color.pes"
            pattern = EmbPattern()
            for y, color in ((0, 0x242424), (5, 0xDEDEDE)):
                thread = EmbThread()
                thread.color = color
                pattern.add_thread(thread)
                if y:
                    pattern.add_stitch_absolute(COLOR_CHANGE, 0, y)
                for x in range(0, 141, 10):
                    pattern.add_stitch_absolute(STITCH, x, y)
            pattern.add_command(END)
            write_pes(pattern, str(path), {"version": 6})
            v1, legacy_mask = sample_regions(path)
            v2, mask = sample_regions(path, feature_version=2)
            self.assertEqual(2, len(v2))
            self.assertEqual(v1, [(vector[:6], label) for vector, label in v2])
            np.testing.assert_array_equal(legacy_mask, mask)
            for vector, _ in v2:
                self.assertEqual(1.0, vector[14])
                self.assertGreater(vector[15], 0)
                self.assertGreater(vector[16], 0)
                self.assertGreater(vector[17], 0)

    def test_train_and_acceptance_keep_hashes_and_measure_v2_slices(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            corpus = make_corpus(root)
            for sample in corpus["samples"]:
                assets = sample["assets"]
                if "features" not in assets:
                    continue
                features, labels = root / assets["features"]["path"], root / assets["labels"]["path"]
                old = json.loads(features.read_bytes())["regions"]
                rows = []
                for index, row in enumerate(old):
                    row[1] = [0.6, 1.8, 4.0][index // 5]
                    rows.append(row + [float(index % 2), 0.2, 0.8, 0.4, 0.4,
                                       [0.8, 3.0, 9.0][index // 5], 0.4, 0.3, 1.0, 0.5, 0.5, 0.6])
                features.write_bytes(json_bytes({"version": 2, "feature_names": list(FEATURE_NAMES_V2),
                                                 "width_mm": 80.0, "min_area_mm2": 0.24, "regions": rows}))
                labels.write_text(labels.read_text().replace("vung,mui", "vung,mui,vai_tro")
                                  .replace("SATIN\n", "SATIN,BORDER\n").replace("TATAMI\n", "TATAMI,BASE_FILL\n")
                                  .replace("RUN\n", "RUN,\n"), encoding="utf-8")
                assets["features"]["sha256"] = digest(features.read_bytes())
                assets["labels"]["sha256"] = digest(labels.read_bytes())
                self.assertEqual(old, [vector for vector, _ in prepared_rows(features.read_bytes(), labels,
                                                                             feature_version=1)])
            manifest = root / "manifest.json"
            manifest.write_bytes(json_bytes(corpus))
            run = root / "run"
            args = ["train_model.py", "train", "--manifest", str(manifest), "--out", str(run)]
            with threadpool_limits(limits=1), patch.object(sys, "argv", args):
                training_cli()
            record, artifacts = run_bundle(run)
            self.assertEqual(1.5, record["training"]["satin_thin_weight"])
            self.assertEqual("gbdt", load_model(run / MODEL)["model_type"])
            self.assertEqual(digest(artifacts[MODEL]), record["artifacts"][MODEL])
            acceptance = root / "acceptance.json"
            evaluate(SimpleNamespace(manifest=manifest, run=run, out=acceptance))
            evaluated = json.loads(acceptance.read_bytes())
            self.assertEqual(digest(artifacts[RUN]), evaluated["run_sha256"])
            dev = json.loads(artifacts[REPORT].splitlines()[-1])["dev"]
            for data in (dev, evaluated["comparison"]):
                slices = data["candidate"]["slice_metrics"]
                self.assertEqual({"thin_satin_band", "wide_band", "holed_regions"}, set(slices))
            (run / MODEL).write_bytes(artifacts[MODEL] + b"tampered")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                run_bundle(run)


if __name__ == "__main__":
    unittest.main()
