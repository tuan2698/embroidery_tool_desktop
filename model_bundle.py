"""Verify training bundles and release decisions without training dependencies."""

import gzip
from hashlib import sha256
import json
from math import isclose
import re


MODEL = "loai-mui.json.gz"
BASELINE = "baseline.json.gz"
REPORT = "bao-cao-train.txt"
RUN = "run.json"
LEGACY = "legacy-pair.json"
PACKAGE = "model-package.json"
STITCH_TYPES = ("RUN", "SATIN", "TATAMI")


def digest(data):
    return sha256(data).hexdigest()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
            + "\n").encode("utf-8")


def read_object(data, label):
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate field {key} in {label}.")
            result[key] = value
        return result

    document = json.loads(data, object_pairs_hook=unique_keys)
    if not isinstance(document, dict):
        raise ValueError(f"Expected an object in {label}.")
    return document


def is_checksum(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def has_text(value):
    return isinstance(value, str) and bool(value.strip())


def read_record(path):
    data = path.read_bytes()
    document = read_object(data, path.name)
    if type(document.get("schema_version")) is not int or document["schema_version"] != 1:
        raise ValueError(f"Unsupported record schema in {path.name}.")
    return document, data


def read_artifacts(directory, expected, names, *, normalize_legacy_report=False):
    if not isinstance(expected, dict) or set(expected) != set(names):
        raise ValueError("Record must identify every required artifact by SHA-256.")
    artifacts = {}
    for name in names:
        payload = (directory / name).read_bytes()
        if normalize_legacy_report and name == REPORT:
            payload = payload.replace(b"\r\n", b"\n")
        if digest(payload) != expected[name]:
            raise ValueError(f"Artifact SHA-256 mismatch for {name}.")
        artifacts[name] = payload
    return artifacts


def legacy_bundle(directory):
    record, data = read_record(directory / LEGACY)
    if record.get("kind") != "legacy-experimental" or not has_text(record.get("source_commit")):
        raise ValueError("Expected the pinned experimental model pair.")
    files = read_artifacts(directory, record.get("artifacts"), (MODEL, REPORT), normalize_legacy_report=True)
    source = read_object(gzip.decompress(files[MODEL]), MODEL)["source"]
    report = files[REPORT].decode("utf-8")
    counts = (re.search(r"(?m)^PES duy nhất đọc được:.*Có vùng để học: (\d+)\.", report),
              re.search(r"(?m)^Vùng được gán nhãn: (\d+)", report))
    if any(match is None for match in counts) or tuple(int(match[1]) for match in counts) != (
        source.get("pes_files"), source.get("regions")
    ):
        raise ValueError("Counts differ between the legacy model and report.")
    return {**files, LEGACY: data}


def run_bundle(directory):
    record, data = read_record(directory / RUN)
    training = record.get("training")
    if (not isinstance(training, dict) or training.get("purpose") not in ("internal", "commercial")
            or not is_checksum(training.get("manifest_sha256"))):
        raise ValueError("Invalid training identity.")
    run_id = digest(json_bytes(training))
    if record.get("run_id") != run_id:
        raise ValueError("Training identity SHA-256 mismatch.")
    files = read_artifacts(directory, record.get("artifacts"), (MODEL, BASELINE, REPORT))
    for name, role in ((MODEL, "candidate"), (BASELINE, "baseline")):
        payload = read_object(gzip.decompress(files[name]), name)
        source = payload.get("source")
        classes = payload.get("classes")
        if (payload.get("version") != 1 or not isinstance(classes, list) or len(classes) != 3
                or not all(name in classes for name in STITCH_TYPES)
                or not payload.get("trees") or not isinstance(source, dict)
                or source.get("run_id") != run_id or source.get("role") != role):
            raise ValueError(f"Model identity mismatch for {name}.")
    if not files[REPORT].startswith(f"Run: {run_id}\n".encode("ascii")):
        raise ValueError("Report identity does not match this run.")
    return record, {**files, RUN: data}


def scores_match(record, expected):
    return isinstance(record, dict) and all(
        type(record.get(key)) in (int, float) and isclose(record[key], value, rel_tol=0, abs_tol=1e-12)
        for key, value in expected.items())


def check_model_scores(metrics, classes, role):
    size = len(STITCH_TYPES)
    matrix = metrics.get("confusion") if isinstance(metrics, dict) else None
    if (not isinstance(matrix, list) or len(matrix) != size
            or any(not isinstance(row, list) or len(row) != size
                   or any(type(count) is not int or count < 0 for count in row) for row in matrix)
            or any(sum(row) != classes[name] for name, row in zip(STITCH_TYPES, matrix))):
        raise ValueError(f"Invalid {role} confusion matrix for the accepted regions.")
    per_class = metrics.get("per_class")
    if not isinstance(per_class, dict) or set(per_class) != set(classes):
        raise ValueError(f"Missing {role} model scores for the accepted regions.")

    f1_scores = []
    for index, name in enumerate(STITCH_TYPES):
        support = classes[name]
        hits = matrix[index][index]
        predictions = sum(row[index] for row in matrix)
        score = {"support": support, "precision": hits / predictions if predictions else 0,
                 "recall": hits / support, "f1-score": 2 * hits / (support + predictions)}
        if not scores_match(per_class[name], score):
            raise ValueError(f"Invalid {role} model scores for {name}.")
        f1_scores.append(score["f1-score"])

    accuracy = sum(matrix[index][index] for index in range(size)) / sum(classes.values())
    if not scores_match(metrics, {"accuracy": accuracy, "macro_f1": sum(f1_scores) / size,
                                 "label_disagreement": 1 - accuracy}):
        raise ValueError(f"Invalid aggregate {role} model scores.")


def commercial_approval(record, files, acceptance_path, approval_path):
    if record["training"]["purpose"] != "commercial":
        raise ValueError("Commercial packaging requires a run with commercial data permissions.")
    acceptance, acceptance_bytes = read_record(acceptance_path)
    run_sha = digest(files[RUN])
    if (acceptance.get("split") != "acceptance" or acceptance.get("run_sha256") != run_sha
            or acceptance.get("manifest_sha256") != record["training"]["manifest_sha256"]):
        raise ValueError("Acceptance evaluation does not belong to this training run.")
    comparison = acceptance.get("comparison")
    data = comparison.get("data") if isinstance(comparison, dict) else None
    labels = data.get("labels") if isinstance(data, dict) else None
    if (not isinstance(labels, dict) or set(labels) != {"human"}
            or type(labels["human"]) is not int or labels["human"] <= 0):
        raise ValueError("Commercial acceptance must use digitizer-confirmed labels.")
    classes = data.get("classes")
    if (not isinstance(classes, dict) or set(classes) != set(STITCH_TYPES)
            or any(type(count) is not int or count <= 0 for count in classes.values())
            or sum(classes.values()) != labels["human"] or data.get("regions") != labels["human"]
            or comparison.get("class_order") != list(STITCH_TYPES)):
        raise ValueError("Commercial acceptance requires support counts for all stitch types.")
    for role in ("baseline", "candidate"):
        check_model_scores(comparison.get(role), classes, role)
    approval, approval_bytes = read_record(approval_path)
    if (approval.get("decision") != "approved" or not has_text(approval.get("approved_by"))
            or approval.get("run_sha256") != run_sha
            or approval.get("acceptance_sha256") != digest(acceptance_bytes)):
        raise ValueError("Approval must identify this run and acceptance evaluation by SHA-256.")
    evidence = approval.get("evidence")
    if (not isinstance(evidence, dict)
            or not all(has_text(evidence.get(key)) for key in ("rights", "quality", "windows", "swatches"))):
        raise ValueError("Approval requires evidence for rights, quality, Windows and physical swatches.")
    return {"acceptance_sha256": digest(acceptance_bytes), "approval_sha256": digest(approval_bytes)}


def package_model_files(directory, *, experimental_default=False, acceptance=None, approval=None):
    if (acceptance is None) != (approval is None) or (experimental_default and approval is not None):
        raise ValueError("A commercial package requires a trained run, acceptance evaluation and release approval.")
    evidence = {}
    if experimental_default:
        files = legacy_bundle(directory)
    else:
        record, files = run_bundle(directory)
        if approval is not None:
            evidence = commercial_approval(record, files, acceptance, approval)
        del files[BASELINE]
    # The package carries hashes for the approval evidence kept by the maintainer.
    package = {"schema_version": 1, "kind": "commercial-approved" if evidence else "experimental",
               "artifacts": {name: digest(data) for name, data in files.items()}, **evidence}
    return {**files, PACKAGE: json_bytes(package)}
