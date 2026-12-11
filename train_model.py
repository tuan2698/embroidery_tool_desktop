"""Train and evaluate a portable model using an explicitly authorized, split corpus."""

import argparse
from collections import Counter, defaultdict
import gzip
from importlib.metadata import version
import math
from pathlib import Path, PurePosixPath
import platform
import re
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unicodedata

import cv2
import numpy as np
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score

from mau_theu import FEATURE_NAMES_V1, FEATURE_NAMES_V2, STITCH_TYPES, read_labels
from model_bundle import (BASELINE, DEFAULT_QUARANTINE_PATH, MODEL, REPORT, RUN, digest, has_text, is_checksum,
                          json_bytes, load_quarantine_registry, read_object, read_record, run_bundle,
                          validate_clean_room_asset)
from stitch_engine import artwork_regions, classify, load_model
from train_pes import FOREST_OPTIONS, group_designs, portable_forest, sample_regions


SPLITS = ("train", "dev", "acceptance")
ASSET_FIELDS = {"pes": {".pes"}, "artwork": {".png", ".svg", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"},
                "features": {".json"}, "labels": {".csv"}}
SOURCE_FILES = ("train_model.py", "train_pes.py", "mau_theu.py", "stitch_engine.py", "model_bundle.py")
FEATURE_NAMES = {1: FEATURE_NAMES_V1, 2: FEATURE_NAMES_V2}
HGB_OPTIONS = dict(max_iter=50, max_depth=6, max_leaf_nodes=15, min_samples_leaf=3, learning_rate=0.08,
                   early_stopping=False, categorical_features=None, random_state=42)
LGBM_OPTIONS = dict(n_estimators=50, max_depth=6, num_leaves=15, min_child_samples=3, learning_rate=0.08,
                    deterministic=True, force_col_wise=True, random_state=42, n_jobs=2, verbosity=-1)
ALGORITHM_OPTIONS = {"rf": FOREST_OPTIONS, "hgb": HGB_OPTIONS, "lgbm": LGBM_OPTIONS}
SATIN_THIN_WEIGHT = 1.5
PORTABLE_PROBES = 500
PORTABLE_TOLERANCE = 1e-5
DEFAULT_THRESHOLDS = {
    "satin_thin_boost": {"min_w": 1.1, "max_w": 2.6, "min_prob": 0.38},
    "satin_wide_guard": {"max_w": 9.0, "min_prob": 0.30},
}


def family_id(sample):
    return unicodedata.normalize("NFC", sample["family"].strip()).casefold()


def asset_path(root, name):
    relative = PurePosixPath(name)
    if (relative.is_absolute() or not relative.parts or ".." in relative.parts or "\\" in name
            or ":" in name or relative.as_posix() != name):
        raise ValueError("Asset paths must be relative to the manifest with forward slashes.")
    path = root.joinpath(*relative.parts)
    if not path.resolve().is_relative_to(root):
        raise ValueError("Asset path resolves outside the manifest directory.")
    return path


def load_manifest(path, *, commercial=False, quarantine_path=None):
    corpus, raw = read_record(path)
    purpose = corpus.get("purpose")
    samples = corpus.get("samples")
    if commercial and purpose != "commercial":
        raise ValueError("Commercial mode requires a manifest with purpose='commercial'.")
    if purpose not in ("internal", "commercial") or not isinstance(samples, list) or not samples:
        raise ValueError("Manifest requires a purpose and a non-empty sample list.")
    if purpose == "commercial" and not has_text(corpus.get("acceptance_criteria")):
        raise ValueError("Record the commercial acceptance criteria before training.")
    clean_room = bool(commercial or purpose == "commercial")
    registry = (load_quarantine_registry(DEFAULT_QUARANTINE_PATH if quarantine_path is None else quarantine_path)
                if clean_room else None)
    ids, families, asset_splits, primary_assets = set(), {}, {}, set()
    for sample in samples:
        if not isinstance(sample, dict) or not all(has_text(sample.get(key)) for key in ("id", "family")):
            raise ValueError("Each sample needs an ID and a design family.")
        name, split = sample["id"], sample.get("split")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name) or name.casefold() in ids or split not in SPLITS:
            raise ValueError(f"Invalid or duplicate sample ID or split: {name}.")
        ids.add(name.casefold())
        if families.setdefault(family_id(sample), split) != split:
            raise ValueError(f"Design family crosses splits at {name}.")
        baseline = sample.get("baseline", False)
        if type(baseline) is not bool or (baseline and split != "train"):
            raise ValueError(f"Only training samples can belong to the baseline: {name}.")

        provenance, assets = sample.get("provenance"), sample.get("assets")
        kind = provenance.get("kind") if isinstance(provenance, dict) else None
        if kind not in ("heuristic", "human", "synthetic") or not isinstance(assets, dict):
            raise ValueError(f"Missing label provenance or assets for {name}.")
        if kind == "human" and not all(has_text(provenance.get(key)) for key in ("reviewed_by", "reference")):
            raise ValueError(f"Identify the digitizer and label evidence for {name}.")
        if purpose == "commercial" and kind == "synthetic" and split != "train":
            raise ValueError(f"Commercial dev and acceptance exclude synthetic data: {name}.")
        if purpose == "commercial" and split == "acceptance" and kind != "human":
            raise ValueError(f"Commercial acceptance needs human labels: {name}.")

        primary = "pes" if kind == "heuristic" else "features"
        expected = {"pes"} if kind == "heuristic" else {"artwork", "features", "labels"}
        if set(assets) != expected:
            raise ValueError(f"Expected assets {', '.join(sorted(expected))} for {name}.")
        permissions = {f"{purpose}:{'train' if split == 'train' else 'evaluate'}"}
        if purpose == "commercial" and split == "train":
            permissions.add("commercial:release-model")
        for role, asset in assets.items():
            if (not isinstance(asset, dict) or not all(has_text(asset.get(key)) for key in
                    ("path", "source", "license", "rights_reviewed_by", "rights_reference"))
                    or not is_checksum(asset.get("sha256"))):
                raise ValueError(f"Incomplete asset identity or rights evidence for {name}/{role}.")
            relative = asset["path"]
            if asset_path(path.parent.resolve(), relative).suffix.lower() not in ASSET_FIELDS[role]:
                raise ValueError(f"Unexpected asset format for {name}/{role}.")
            permitted = asset.get("permissions")
            if (not isinstance(permitted, list) or not all(has_text(right) for right in permitted)
                    or not permissions.issubset(permitted)):
                raise ValueError(f"Missing permission for {name}/{role} and {purpose} {split} use.")
            checksum = asset["sha256"]
            if clean_room:
                validate_clean_room_asset(checksum, asset["license"], registry=registry, context=f"{name}/{role}")
            if role != "labels" and asset_splits.setdefault(checksum, split) != split:
                raise ValueError(f"Identical design asset crosses splits at {name}/{role}.")
            if role == primary:
                if checksum in primary_assets:
                    raise ValueError(f"Duplicate primary asset for {name}.")
                primary_assets.add(checksum)
    if set(families.values()) != set(SPLITS) or not any(sample.get("baseline") for sample in samples):
        raise ValueError("Declare train, dev, acceptance and at least one baseline training sample.")
    return corpus, digest(raw)


def verified_asset(root, asset, *, registry=None):
    data = asset_path(root, asset["path"]).read_bytes()
    actual = digest(data)
    if actual != asset["sha256"]:
        raise ValueError(f"Asset SHA-256 mismatch for {asset['path']}.")
    if registry is not None and (actual in registry["pes_sha256s"] or actual in registry["model_sha256s"]):
        raise ValueError(f"Quarantined legacy SHA-256 rejected for {asset['path']}: {actual}.")
    return data


def prepared_rows(features, labels_path, *, feature_version=None):
    document = read_object(features, "prepared features")
    version = document.get("version")
    names = FEATURE_NAMES.get(version) if type(version) is int else None
    regions = document.get("regions")
    if (names is None or not isinstance(regions, list) or not regions
            or not all(isinstance(row, list) and len(row) == len(names)
                       and all(type(value) in (int, float) and math.isfinite(value) for value in row)
                       for row in regions)):
        raise ValueError("Expected vung.json v1 with six or v2 with 18 finite features per region.")
    if version == 2 and document.get("feature_names") != list(FEATURE_NAMES_V2):
        raise ValueError("vung.json v2 feature_names must match the expected 18-feature order.")
    labels = read_labels(labels_path, len(regions))
    return [(_model_vector(row, feature_version), labels[index])
            for index, row in enumerate(regions, 1) if labels[index] != "SKIP"]


def load_rows(root, samples, splits, *, registry=None, feature_version=None):
    """Keep prepared vectors at their native width for reporting slice coverage."""
    rows, pes_designs, pes_splits = defaultdict(list), [], []
    selected = sorted((sample for sample in samples if sample["split"] in splits), key=lambda item: item["id"])
    with TemporaryDirectory(prefix="mau-theu-manifest-") as temporary:
        prepared = {}
        for sample in selected:
            if sample["provenance"]["kind"] == "heuristic":
                continue
            assets = sample["assets"]
            verified_asset(root, assets["artwork"], registry=registry)
            labels = Path(temporary) / "nhan.csv"
            labels.write_bytes(verified_asset(root, assets["labels"], registry=registry))
            regions = prepared_rows(verified_asset(root, assets["features"], registry=registry), labels)
            prepared[sample["id"]] = regions
        has_v2 = any(len(vector) == len(FEATURE_NAMES_V2) for regions in prepared.values() for vector, _ in regions)
        pes_version = 2 if feature_version == 2 or has_v2 else 1

        for sample in selected:
            if sample["id"] in prepared:
                regions = prepared[sample["id"]]
            else:
                asset = sample["assets"]["pes"]
                source = asset_path(root, asset["path"])
                snapshot = Path(temporary) / "source.pes"
                snapshot.write_bytes(verified_asset(root, asset, registry=registry))
                regions, silhouette = sample_regions(snapshot, feature_version=pes_version)
                pes_designs.append(([source], regions, silhouette))
                pes_splits.append(sample["split"])
            if not regions:
                raise ValueError(f"No usable labelled regions for {sample['id']}.")
            rows[sample["split"]].extend((sample, vector, label) for vector, label in regions)

    automatic = {}
    for group, split in zip(group_designs(pes_designs, use_filename_hints=False), pes_splits, strict=True):
        if automatic.setdefault(group, split) != split:
            raise ValueError("Similar PES designs cross splits. Review and correct their design families.")
    return rows


def _model_vector(vector, feature_version):
    if feature_version == 1:
        return vector[:len(FEATURE_NAMES_V1)]
    if feature_version == 2 and len(vector) == len(FEATURE_NAMES_V1):
        # Legacy files carry no topology or context. Approximate percentile widths from
        # their nearby measurements and keep the original vectors for slice reporting.
        return [*vector, 0.0, 0.0, vector[5], 0.0, vector[1], vector[2], 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    return vector


def summary(rows):
    labels = Counter(label for _, _, label in rows)
    return {
        "samples": len({sample["id"] for sample, _, _ in rows}),
        "families": len({family_id(sample) for sample, _, _ in rows}),
        "regions": len(rows),
        "classes": {name: labels[name] for name in STITCH_TYPES},
        "labels": dict(Counter(sample["provenance"]["kind"] for sample, _, _ in rows)),
        "feature_rows": {str(version): sum(len(vector) == len(names) for _, vector, _ in rows)
                         for version, names in FEATURE_NAMES.items()},
    }


def check_classes(rows, split):
    if {label for _, _, label in rows} != set(STITCH_TYPES):
        raise ValueError(f"{split} must contain RUN, SATIN and TATAMI labels.")


def _slice_metrics(actual, predicted, features):
    measured = np.array([len(row) == len(FEATURE_NAMES_V2) for row in features], dtype=bool)
    thin = np.array([1.2 <= row[1] <= 2.5 for row in features], dtype=bool)
    wide = np.array([len(row) == len(FEATURE_NAMES_V2) and row[11] > 7.5 for row in features], dtype=bool)
    holed = np.array([len(row) == len(FEATURE_NAMES_V2) and row[6] >= 1 for row in features], dtype=bool)
    actual, predicted = np.asarray(actual), np.asarray(predicted)
    thin_satin = thin & (actual == "SATIN")
    wide_tatami = wide & (actual == "TATAMI")
    satin_count = int(np.count_nonzero(thin_satin))
    tatami_count = int(np.count_nonzero(wide_tatami))
    tatami_to_satin = int(np.count_nonzero(wide_tatami & (predicted == "SATIN")))
    unknown = int(np.count_nonzero(~measured))
    holed_actual, holed_predicted = actual[holed], predicted[holed]
    holed_support = Counter(holed_actual)
    observed_holed = holed_support.keys() | set(holed_predicted)
    holed_classes = [name for name in STITCH_TYPES if name in observed_holed]
    return {
        "thin_satin_band": {"regions": int(np.count_nonzero(thin)), "satin_support": satin_count,
                            "satin_recall": (int(np.count_nonzero(thin_satin & (predicted == "SATIN"))) / satin_count
                                             if satin_count else None),
                            "satin_to_run": int(np.count_nonzero(thin_satin & (predicted == "RUN")))},
        "wide_band": {"regions": int(np.count_nonzero(wide)), "unmeasured_regions": unknown,
                      "tatami_support": tatami_count, "tatami_to_satin": tatami_to_satin,
                      "tatami_to_satin_rate": tatami_to_satin / tatami_count if tatami_count else None},
        "holed_regions": {"regions": int(np.count_nonzero(holed)), "unmeasured_regions": unknown,
                          "classes": holed_classes, "support": {name: holed_support[name] for name in holed_classes},
                          "macro_f1": (float(f1_score(holed_actual, holed_predicted, labels=holed_classes,
                                                      average="macro", zero_division=0)) if holed_classes else None)},
    }


def performance(actual, predicted, features=None):
    metrics = classification_report(actual, predicted, labels=STITCH_TYPES, zero_division=0, output_dict=True)
    accuracy = accuracy_score(actual, predicted)
    result = {
        "macro_f1": metrics["macro avg"]["f1-score"],
        "accuracy": accuracy,
        "label_disagreement": 1 - accuracy,
        "per_class": {name: metrics[name] for name in STITCH_TYPES},
        "confusion": confusion_matrix(actual, predicted, labels=STITCH_TYPES).tolist(),
    }
    if features is not None:
        result["slice_metrics"] = _slice_metrics(actual, predicted, features)
    return result


def comparison(rows, baseline, candidate):
    actual = [label for _, _, label in rows]
    vectors = [vector for _, vector, _ in rows]
    old = _predictions(baseline, vectors)
    new = _predictions(candidate, vectors)
    by_provenance = defaultdict(list)
    for index, (sample, _, _) in enumerate(rows):
        by_provenance[sample["provenance"]["kind"]].append(index)
    return {
        "data": summary(rows), "class_order": list(STITCH_TYPES),
        "baseline": performance(actual, old, vectors), "candidate": performance(actual, new, vectors),
        "by_provenance": {
            kind: {"baseline": performance([actual[i] for i in indices], [old[i] for i in indices]),
                   "candidate": performance([actual[i] for i in indices], [new[i] for i in indices])}
            for kind, indices in by_provenance.items()
        },
    }


def _predictions(model, vectors):
    features = [_model_vector(row, model["version"]) for row in vectors]
    if model["version"] == 1:
        return [classify(model, vector)[0] for vector in features]
    from stitch_engine import classify_batch

    return [label for label, _ in classify_batch(model, features)]


def _hgb_nodes(predictor):
    nodes = []
    largest = np.finfo(np.float64).max
    for node in predictor.nodes:
        if node["is_leaf"]:
            nodes.append([float(node["value"])])
        else:
            if node["is_categorical"]:
                raise ValueError("Portable GBDT requires numeric hist-gradient-boosting splits.")
            threshold = float(np.clip(node["num_threshold"], -largest, largest))
            nodes.append([int(node["feature_idx"]), threshold, int(node["left"]), int(node["right"]),
                          bool(node["missing_go_to_left"])])
    return nodes


def _lightgbm_nodes(root, sigmoid):
    nodes = []

    def add(node):
        index = len(nodes)
        if "leaf_value" in node:
            if "leaf_coeff" in node:
                raise ValueError("Portable GBDT does not support LightGBM linear trees.")
            nodes.append([float(node["leaf_value"]) * sigmoid])
            return index
        missing = node["missing_type"]
        if node["decision_type"] != "<=" or missing not in ("None", "NaN"):
            raise ValueError("Portable GBDT requires LightGBM numeric splits with standard missing values.")
        threshold = float(node["threshold"])
        nodes.append([])
        left = add(node["left_child"])
        right = add(node["right_child"])
        # With missing_type=None, LightGBM compares a NaN as if its feature value were zero.
        missing_left = bool(node["default_left"]) if missing == "NaN" else 0.0 <= threshold
        nodes[index] = [int(node["split_feature"]), threshold, left, right, missing_left]
        return index

    add(root)
    return nodes


def portable_gbdt(estimator, feature_names, classes):
    """Export fitted numeric HGB/LightGBM trees with leaf values already scaled by shrinkage."""
    classes = list(classes)
    feature_names = list(feature_names)
    model_classes = list(getattr(estimator, "classes_", ()))
    if len(classes) < 2 or len(model_classes) != len(classes) or set(model_classes) != set(classes):
        raise ValueError("Portable GBDT class names must match the fitted estimator classes.")
    if feature_names != list(FEATURE_NAMES_V2) or estimator.n_features_in_ != len(feature_names):
        raise ValueError("Portable GBDT requires the exact 18-feature v2 schema.")
    class_indices = [classes.index(label) for label in model_classes]
    binary = len(classes) == 2
    tree_classes = class_indices[1:] if binary else class_indices
    initial = [0.0] * len(classes)
    trees = []
    if isinstance(estimator, HistGradientBoostingClassifier):
        for class_index, value in zip(tree_classes, estimator._baseline_prediction.ravel(), strict=True):
            initial[class_index] = float(value)
        for iteration in estimator._predictors:
            for class_index, predictor in zip(tree_classes, iteration, strict=True):
                trees.append({"class_index": class_index, "nodes": _hgb_nodes(predictor)})
    elif hasattr(estimator, "booster_"):
        booster = estimator.booster_
        dump = booster.dump_model()
        objective = dump["objective"].split()[0]
        if objective != ("binary" if binary else "multiclass") or dump.get("average_output"):
            raise ValueError("Portable GBDT supports LightGBM sigmoid or softmax classification only.")
        per_iteration = dump["num_tree_per_iteration"]
        if per_iteration != len(tree_classes):
            raise ValueError("Unexpected LightGBM number of trees per iteration.")
        sigmoid = float(booster.params.get("sigmoid", 1.0)) if binary else 1.0
        # LightGBM folds the initial class bias into the first tree of each class.
        for tree in dump["tree_info"]:
            class_index = tree_classes[tree["tree_index"] % per_iteration]
            trees.append({"class_index": class_index, "nodes": _lightgbm_nodes(tree["tree_structure"], sigmoid)})
    else:
        raise ValueError("Portable GBDT requires a fitted HistGradientBoostingClassifier or LGBMClassifier.")
    return {"version": 2, "model_type": "gbdt", "classes": classes, "feature_names": feature_names,
            "init_scores": initial, "learning_rate": float(estimator.learning_rate),
            "thresholds": {key: values.copy() for key, values in DEFAULT_THRESHOLDS.items() if "SATIN" in classes},
            "trees": trees}


def _verify_portable(estimator, model, features):
    from stitch_engine import classify_proba

    generator = np.random.default_rng(42)
    random_vectors = generator.uniform(features.min(axis=0), features.max(axis=0),
                                       (PORTABLE_PROBES, features.shape[1]))
    observed = features[generator.choice(len(features), min(len(features), PORTABLE_PROBES), replace=False)]
    probes = np.concatenate((random_vectors, observed))
    order = [estimator.classes_.tolist().index(name) for name in model["classes"]]
    native = estimator.predict_proba(probes)[:, order]
    difference = float(np.max(np.abs(native - classify_proba(model, probes))))
    if not math.isfinite(difference) or difference >= PORTABLE_TOLERANCE:
        raise ValueError(f"Portable GBDT probability mismatch ({difference:.3g}; expected < {PORTABLE_TOLERANCE}).")
    return {"random_vectors": PORTABLE_PROBES, "observed_vectors": len(observed), "max_abs_diff": difference}


def _new_estimator(algo):
    if algo == "rf":
        return RandomForestClassifier(**FOREST_OPTIONS)
    if algo == "hgb":
        return HistGradientBoostingClassifier(**HGB_OPTIONS)
    if algo == "lgbm":
        try:
            from lightgbm import LGBMClassifier
        except (ImportError, OSError) as error:
            raise ValueError("Install the optional training dependency lightgbm to use --algo lgbm.") from error
        return LGBMClassifier(**LGBM_OPTIONS)
    raise ValueError(f"Unknown training algorithm: {algo}.")


def fit(rows, weights, run_id, role, *, feature_version=1, algo="rf"):
    vectors = np.asarray([_model_vector(vector, feature_version) for _, vector, _ in rows], dtype=np.float64)
    estimator = _new_estimator(algo).fit(vectors, [label for _, _, label in rows], sample_weight=weights)
    model = (portable_forest(estimator, feature_version=feature_version) if algo == "rf"
             else portable_gbdt(estimator, FEATURE_NAMES[feature_version], STITCH_TYPES))
    model["source"] = {"run_id": run_id, "role": role, **summary(rows)}
    if algo != "rf":
        model["source"]["probability_check"] = _verify_portable(estimator, model, vectors)
    return model


def training_identity(corpus, manifest_sha, weight, *, quarantine_path=None, feature_version=1,
                      algo="rf", satin_thin_weight=1.0):
    root = Path(__file__).resolve().parent
    identity = {
        "manifest_sha256": manifest_sha,
        "purpose": corpus["purpose"],
        "algo": algo,
        "forest" if algo == "rf" else "boosting": ALGORITHM_OPTIONS[algo],
        "new_data_weight": weight,
        "feature_version": feature_version,
        "satin_thin_weight": satin_thin_weight,
        "source_sha256": {name: digest((root / name).read_bytes()) for name in SOURCE_FILES},
        "versions": {"python": platform.python_version(), "system": platform.system(),
                     "machine": platform.machine(), "numpy": np.__version__, "opencv": cv2.__version__,
                     "scikit-learn": sklearn.__version__, "pyembroidery": version("pyembroidery"),
                     **{name: version(name) for name in ("scipy", "joblib", "threadpoolctl")}},
    }
    if algo == "lgbm":
        identity["versions"]["lightgbm"] = version("lightgbm")
    if corpus["purpose"] == "commercial":
        registry = load_quarantine_registry(DEFAULT_QUARANTINE_PATH if quarantine_path is None else quarantine_path)
        identity["clean_room"] = {
            "quarantine_sha256": registry["registry_sha256"],
            "asset_sha256s": sorted({
                asset["sha256"]
                for sample in corpus["samples"]
                for asset in sample["assets"].values()
            }),
            "asset_licenses": sorted({
                asset["license"].strip()
                for sample in corpus["samples"]
                for asset in sample["assets"].values()
            }),
        }
    return identity


def train(args):
    commercial = bool(getattr(args, "commercial", False))
    quarantine_path = getattr(args, "quarantine", None)
    corpus, manifest_sha = load_manifest(args.manifest, commercial=commercial, quarantine_path=quarantine_path)
    weight = args.new_data_weight
    if not 0 < weight <= 1:
        raise ValueError("--new-data-weight must be greater than 0 and at most 1.")
    registry = (load_quarantine_registry(DEFAULT_QUARANTINE_PATH if quarantine_path is None else quarantine_path)
                if (commercial or corpus["purpose"] == "commercial") else None)
    requested_features = getattr(args, "feature_version", None)
    if requested_features is None:
        requested_features = corpus.get("feature_version")
    if requested_features is not None and (type(requested_features) is not int or requested_features not in FEATURE_NAMES):
        raise ValueError("Feature version must be 1 or 2.")
    rows = load_rows(args.manifest.parent.resolve(), corpus["samples"], {"train", "dev"}, registry=registry,
                     feature_version=requested_features)
    feature_version = requested_features or (2 if any(len(vector) == len(FEATURE_NAMES_V2)
                                                       for split in rows.values() for _, vector, _ in split) else 1)
    algo = getattr(args, "algo", None) or ("hgb" if feature_version == 2 else "rf")
    if algo not in ALGORITHM_OPTIONS or (feature_version == 1 and algo != "rf"):
        raise ValueError("Feature v1 uses --algo rf; choose --feature-version 2 for hgb or lgbm.")
    satin_thin_weight = getattr(args, "satin_thin_weight", None)
    if satin_thin_weight is None:
        satin_thin_weight = SATIN_THIN_WEIGHT if feature_version == 2 else 1.0
    if not math.isfinite(satin_thin_weight) or satin_thin_weight <= 0:
        raise ValueError("--satin-thin-weight must be positive and finite.")
    if algo == "lgbm":
        _new_estimator(algo)  # Check for the optional dependency before recording its version.
    baseline_rows = [row for row in rows["train"] if row[0].get("baseline")]
    for name, selection in (("baseline train", baseline_rows), ("candidate train", rows["train"]), ("dev", rows["dev"])):
        check_classes(selection, name)

    identity = training_identity(corpus, manifest_sha, weight, quarantine_path=quarantine_path,
                                 feature_version=feature_version, algo=algo, satin_thin_weight=satin_thin_weight)
    run_id = digest(json_bytes(identity))
    baseline = fit(baseline_rows, None, run_id, "baseline", feature_version=feature_version, algo=algo)
    weights = [(1.0 if sample.get("baseline") else weight)
               * (satin_thin_weight if label == "SATIN" and 1.2 <= vector[1] <= 2.5 else 1.0)
               for sample, vector, label in rows["train"]]
    candidate = fit(rows["train"], weights, run_id, "candidate", feature_version=feature_version, algo=algo)
    dev = comparison(rows["dev"], baseline, candidate)
    report = (f"Run: {run_id}\nManifest SHA-256: {manifest_sha}\nPurpose: {corpus['purpose']}\n"
              f"Features: v{feature_version}; algorithm: {algo}\n"
              "Models fit on train only. Dev metrics measure agreement with the manifest labels.\n"
              "Slice Metrics (dev)\n").encode("utf-8")
    for role in ("baseline", "candidate"):
        for name, metrics in dev[role]["slice_metrics"].items():
            report += f"{role} {name} ".encode("utf-8") + json_bytes(metrics)
    report += json_bytes({"baseline_train": summary(baseline_rows), "candidate_train": summary(rows["train"]),
                          "dev": dev})
    files = {MODEL: gzip.compress(json_bytes(candidate), mtime=0), BASELINE: gzip.compress(json_bytes(baseline), mtime=0),
             REPORT: report}
    metadata = {"schema_version": 1, "run_id": run_id, "training": identity,
                "artifacts": {name: digest(data) for name, data in files.items()}}
    args.out.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        (args.out / name).write_bytes(data)
    (args.out / RUN).write_bytes(json_bytes(metadata))
    print(f"{args.out}: {run_id}")


def evaluate(args):
    commercial = bool(getattr(args, "commercial", False))
    quarantine_path = getattr(args, "quarantine", None)
    record, files = run_bundle(args.run)
    corpus, manifest_sha = load_manifest(args.manifest, commercial=commercial, quarantine_path=quarantine_path)
    identity = record["training"]
    feature_version = identity.get("feature_version", 1)
    if identity != training_identity(corpus, manifest_sha, identity["new_data_weight"],
                                     quarantine_path=quarantine_path, feature_version=feature_version,
                                     algo=identity.get("algo", "rf"),
                                     satin_thin_weight=identity.get("satin_thin_weight", 1.0)):
        raise ValueError("Evaluation requires the original manifest, training code and dependency versions.")
    # Recheck PES similarity across all partitions without fitting either selected model again.
    registry = (load_quarantine_registry(DEFAULT_QUARANTINE_PATH if quarantine_path is None else quarantine_path)
                if (commercial or corpus["purpose"] == "commercial") else None)
    rows = load_rows(args.manifest.parent.resolve(), corpus["samples"], set(SPLITS), registry=registry,
                     feature_version=feature_version)["acceptance"]
    check_classes(rows, "acceptance")
    baseline, candidate = (read_object(gzip.decompress(files[name]), name) for name in (BASELINE, MODEL))
    results = comparison(rows, baseline, candidate)
    evaluation = {"schema_version": 1, "split": "acceptance", "run_sha256": digest(files[RUN]),
                  "manifest_sha256": manifest_sha, "comparison": results}
    with args.out.open("xb") as stream:
        stream.write(json_bytes(evaluation))
    print(args.out)


def adapt_sample(args):
    """Fit a local forest for one labelled design while retaining the base forest."""
    if not 0 < args.width_mm <= 400 or not math.isfinite(args.min_area_mm2) or args.min_area_mm2 <= 0:
        raise ValueError("Use a width between 0 and 400 mm and a positive minimum area.")
    model = load_model(args.baseline)
    feature_version = model["version"]
    options = SimpleNamespace(image=args.artwork, width_mm=args.width_mm, min_area_mm2=args.min_area_mm2,
                              background="auto", colors=None, stitch="auto", plan=True)
    _, regions, _, _ = artwork_regions(options)
    feature_key = "features_v2" if feature_version == 2 else "features"
    features = {"version": feature_version, "width_mm": args.width_mm, "min_area_mm2": args.min_area_mm2,
                "regions": [r[feature_key] for r in regions]}
    if feature_version == 2:
        features["feature_names"] = list(FEATURE_NAMES_V2)
    feature_data = json_bytes(features)
    rows = prepared_rows(feature_data, args.labels)
    if set(label for _, label in rows) != set(STITCH_TYPES):
        raise ValueError("The sample needs labels for RUN, SATIN and TATAMI.")
    x, y = zip(*rows)
    local = RandomForestClassifier(**{**FOREST_OPTIONS, "min_samples_leaf": 1, "bootstrap": False}).fit(x, y)
    model["sample_adaptation"] = {"artwork_sha256": digest(args.artwork.read_bytes()),
                                  "width_mm": args.width_mm, "min_area_mm2": args.min_area_mm2,
                                  "classifier": portable_forest(local, feature_version=feature_version)}
    report = {"baseline_sha256": digest(args.baseline.read_bytes()), "baseline_source": model.get("source"),
              "artwork_sha256": model["sample_adaptation"]["artwork_sha256"],
              "regions": len(rows), "labels": dict(Counter(y)),
              "baseline_agreement": sum(classify(model, row)[0] == label for row, label in rows),
              "adapted_agreement": sum(pred == label for pred, label in zip(local.predict(x), y)),
              "evaluation": "training sample only; no holdout or generalization claim"}
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / MODEL).write_bytes(gzip.compress(json_bytes(model), mtime=0))
    (args.out / "vung.json").write_bytes(feature_data)
    (args.out / "nhan.csv").write_bytes(args.labels.read_bytes())
    (args.out / "sample-report.json").write_bytes(json_bytes(report))
    print(args.out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    train_parser = commands.add_parser("train", help="Fit baseline and candidate, then evaluate them on dev")
    train_parser.add_argument("--manifest", type=Path, required=True)
    train_parser.add_argument("--out", type=Path, required=True)
    train_parser.add_argument("--new-data-weight", type=float, default=1.0)
    train_parser.add_argument("--feature-version", type=int, choices=(1, 2),
                              help="Use the selected schema. Defaults to v2 when present in train/dev, otherwise v1.")
    train_parser.add_argument("--algo", choices=tuple(ALGORITHM_OPTIONS),
                              help="Defaults to hist-gradient boosting on v2 and the legacy random forest on v1.")
    train_parser.add_argument("--satin-thin-weight", type=float,
                              help="Candidate weight multiplier for 1.2–2.5 mm SATIN "
                                   f"(defaults: v1 1.0, v2 {SATIN_THIN_WEIGHT}).")
    train_parser.add_argument("--commercial", action="store_true",
                              help="Enforce commercial Clean-Room Guard against quarantined hashes and forbidden licenses")
    train_parser.add_argument("--quarantine", type=Path, default=None,
                              help="Optional path to legacy quarantine SHA-256 registry JSON")
    train_parser.set_defaults(handler=train)
    eval_parser = commands.add_parser("evaluate", help="Evaluate a selected saved run on fixed acceptance")
    eval_parser.add_argument("--manifest", type=Path, required=True)
    eval_parser.add_argument("--run", type=Path, required=True)
    eval_parser.add_argument("--out", type=Path, required=True)
    eval_parser.add_argument("--commercial", action="store_true",
                             help="Enforce commercial Clean-Room Guard against quarantined hashes and forbidden licenses")
    eval_parser.add_argument("--quarantine", type=Path, default=None,
                             help="Optional path to legacy quarantine SHA-256 registry JSON")
    eval_parser.set_defaults(handler=evaluate)
    sample_parser = commands.add_parser("adapt-sample", help="Fit a forest only for one labelled artwork and size")
    sample_parser.add_argument("--artwork", type=Path, required=True)
    sample_parser.add_argument("--labels", type=Path, required=True)
    sample_parser.add_argument("--baseline", type=Path, required=True)
    sample_parser.add_argument("--width-mm", type=float, required=True)
    sample_parser.add_argument("--min-area-mm2", type=float, default=0.24)
    sample_parser.add_argument("--out", type=Path, required=True)
    sample_parser.set_defaults(handler=adapt_sample)
    args = parser.parse_args()
    try:
        args.handler(args)
    except (OSError, ValueError, OverflowError, KeyError, cv2.error) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
