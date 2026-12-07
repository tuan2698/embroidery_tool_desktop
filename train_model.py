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
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

from mau_theu import FORMAT_VERSION, STITCH_TYPES, read_labels
from model_bundle import (BASELINE, DEFAULT_QUARANTINE_PATH, MODEL, REPORT, RUN, digest, has_text, is_checksum,
                          json_bytes, load_quarantine_registry, read_object, read_record, run_bundle,
                          validate_clean_room_asset)
from stitch_engine import artwork_regions, classify, load_model
from train_pes import FOREST_OPTIONS, group_designs, portable_forest, sample_regions


SPLITS = ("train", "dev", "acceptance")
ASSET_FIELDS = {"pes": {".pes"}, "artwork": {".png", ".svg"}, "features": {".json"}, "labels": {".csv"}}
SOURCE_FILES = ("train_model.py", "train_pes.py", "mau_theu.py", "stitch_engine.py", "model_bundle.py")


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
        if purpose == "commercial" and (kind == "synthetic" or (split == "acceptance" and kind != "human")):
            raise ValueError(f"Commercial acceptance needs human labels and the corpus excludes synthetic data: {name}.")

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


def prepared_rows(features, labels_path):
    document = read_object(features, "prepared features")
    regions = document.get("regions")
    if (document.get("version") != FORMAT_VERSION or not isinstance(regions, list) or not regions
            or not all(isinstance(row, list) and len(row) == 6
                       and all(type(value) in (int, float) and math.isfinite(value) for value in row)
                       for row in regions)):
        raise ValueError("Expected vung.json version 1 with six finite features per region.")
    labels = read_labels(labels_path, len(regions))
    return [(row, labels[index]) for index, row in enumerate(regions, 1) if labels[index] != "SKIP"]


def load_rows(root, samples, splits, *, registry=None):
    rows, pes_designs, pes_splits = defaultdict(list), [], []
    with TemporaryDirectory(prefix="mau-theu-manifest-") as temporary:
        for sample in sorted(samples, key=lambda item: item["id"]):
            if sample["split"] not in splits:
                continue
            assets = sample["assets"]
            kind = sample["provenance"]["kind"]
            if kind == "heuristic":
                asset = assets["pes"]
                source = asset_path(root, asset["path"])
                snapshot = Path(temporary) / "source.pes"
                snapshot.write_bytes(verified_asset(root, asset, registry=registry))
                regions, silhouette = sample_regions(snapshot)
                pes_designs.append(([source], regions, silhouette))
                pes_splits.append(sample["split"])
            else:
                verified_asset(root, assets["artwork"], registry=registry)
                labels = Path(temporary) / "nhan.csv"
                labels.write_bytes(verified_asset(root, assets["labels"], registry=registry))
                regions = prepared_rows(verified_asset(root, assets["features"], registry=registry), labels)
            if not regions:
                raise ValueError(f"No usable labelled regions for {sample['id']}.")
            rows[sample["split"]].extend((sample, vector, label) for vector, label in regions)

    automatic = {}
    for group, split in zip(group_designs(pes_designs, use_filename_hints=False), pes_splits, strict=True):
        if automatic.setdefault(group, split) != split:
            raise ValueError("Similar PES designs cross splits. Review and correct their design families.")
    return rows


def summary(rows):
    labels = Counter(label for _, _, label in rows)
    return {
        "samples": len({sample["id"] for sample, _, _ in rows}),
        "families": len({family_id(sample) for sample, _, _ in rows}),
        "regions": len(rows),
        "classes": {name: labels[name] for name in STITCH_TYPES},
        "labels": dict(Counter(sample["provenance"]["kind"] for sample, _, _ in rows)),
    }


def check_classes(rows, split):
    if {label for _, _, label in rows} != set(STITCH_TYPES):
        raise ValueError(f"{split} must contain RUN, SATIN and TATAMI labels.")


def performance(actual, predicted):
    metrics = classification_report(actual, predicted, labels=STITCH_TYPES, zero_division=0, output_dict=True)
    accuracy = accuracy_score(actual, predicted)
    return {
        "macro_f1": metrics["macro avg"]["f1-score"],
        "accuracy": accuracy,
        "label_disagreement": 1 - accuracy,
        "per_class": {name: metrics[name] for name in STITCH_TYPES},
        "confusion": confusion_matrix(actual, predicted, labels=STITCH_TYPES).tolist(),
    }


def comparison(rows, baseline, candidate):
    actual = [label for _, _, label in rows]
    old = [classify(baseline, vector)[0] for _, vector, _ in rows]
    new = [classify(candidate, vector)[0] for _, vector, _ in rows]
    by_provenance = defaultdict(list)
    for index, (sample, _, _) in enumerate(rows):
        by_provenance[sample["provenance"]["kind"]].append(index)
    return {
        "data": summary(rows), "class_order": list(STITCH_TYPES),
        "baseline": performance(actual, old), "candidate": performance(actual, new),
        "by_provenance": {
            kind: {"baseline": performance([actual[i] for i in indices], [old[i] for i in indices]),
                   "candidate": performance([actual[i] for i in indices], [new[i] for i in indices])}
            for kind, indices in by_provenance.items()
        },
    }


def fit(rows, weights, run_id, role):
    forest = RandomForestClassifier(**FOREST_OPTIONS).fit(
        [vector for _, vector, _ in rows], [label for _, _, label in rows], sample_weight=weights)
    model = portable_forest(forest)
    model["source"] = {"run_id": run_id, "role": role, **summary(rows)}
    return model


def training_identity(corpus, manifest_sha, weight, *, quarantine_path=None):
    root = Path(__file__).resolve().parent
    identity = {
        "manifest_sha256": manifest_sha,
        "purpose": corpus["purpose"],
        "forest": FOREST_OPTIONS,
        "new_data_weight": weight,
        "feature_version": FORMAT_VERSION,
        "source_sha256": {name: digest((root / name).read_bytes()) for name in SOURCE_FILES},
        "versions": {"python": platform.python_version(), "system": platform.system(),
                     "machine": platform.machine(), "numpy": np.__version__, "opencv": cv2.__version__,
                     "scikit-learn": sklearn.__version__, "pyembroidery": version("pyembroidery"),
                     **{name: version(name) for name in ("scipy", "joblib", "threadpoolctl")}},
    }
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
    rows = load_rows(args.manifest.parent.resolve(), corpus["samples"], {"train", "dev"}, registry=registry)
    baseline_rows = [row for row in rows["train"] if row[0].get("baseline")]
    for name, selection in (("baseline train", baseline_rows), ("candidate train", rows["train"]), ("dev", rows["dev"])):
        check_classes(selection, name)

    identity = training_identity(corpus, manifest_sha, weight, quarantine_path=quarantine_path)
    run_id = digest(json_bytes(identity))
    baseline = fit(baseline_rows, None, run_id, "baseline")
    weights = [1.0 if sample.get("baseline") else weight for sample, _, _ in rows["train"]]
    candidate = fit(rows["train"], weights, run_id, "candidate")
    dev = comparison(rows["dev"], baseline, candidate)
    report = (f"Run: {run_id}\nManifest SHA-256: {manifest_sha}\nPurpose: {corpus['purpose']}\n"
              "Models fit on train only. Dev metrics measure agreement with the manifest labels.\n").encode("utf-8")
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
    if identity != training_identity(corpus, manifest_sha, identity["new_data_weight"],
                                     quarantine_path=quarantine_path):
        raise ValueError("Evaluation requires the original manifest, training code and dependency versions.")
    # Recheck PES similarity across all partitions without fitting either selected model again.
    registry = (load_quarantine_registry(DEFAULT_QUARANTINE_PATH if quarantine_path is None else quarantine_path)
                if (commercial or corpus["purpose"] == "commercial") else None)
    rows = load_rows(args.manifest.parent.resolve(), corpus["samples"], set(SPLITS), registry=registry)["acceptance"]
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
    options = SimpleNamespace(image=args.artwork, width_mm=args.width_mm, min_area_mm2=args.min_area_mm2,
                              background="auto", colors=None, stitch="auto", plan=True)
    _, regions, _, _ = artwork_regions(options)
    features = {"version": FORMAT_VERSION, "width_mm": args.width_mm, "min_area_mm2": args.min_area_mm2,
                "regions": [r["features"] for r in regions]}
    feature_data = json_bytes(features)
    rows = prepared_rows(feature_data, args.labels)
    if set(label for _, label in rows) != set(STITCH_TYPES):
        raise ValueError("The sample needs labels for RUN, SATIN and TATAMI.")
    x, y = zip(*rows)
    local = RandomForestClassifier(**{**FOREST_OPTIONS, "min_samples_leaf": 1, "bootstrap": False}).fit(x, y)
    model["sample_adaptation"] = {"artwork_sha256": digest(args.artwork.read_bytes()),
                                  "width_mm": args.width_mm, "min_area_mm2": args.min_area_mm2,
                                  "classifier": portable_forest(local)}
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
