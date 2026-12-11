"""Verify training bundles and release decisions without training dependencies."""

import gzip
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import re


MODEL = "loai-mui.json.gz"
BASELINE = "baseline.json.gz"
REPORT = "bao-cao-train.txt"
RUN = "run.json"
LEGACY = "legacy-pair.json"
PACKAGE = "model-package.json"
STITCH_TYPES = ("RUN", "SATIN", "TATAMI")
DEFAULT_QUARANTINE_PATH = Path(__file__).resolve().parent / "corpus_quarantine" / "legacy_407_sha256.json"
FORBIDDEN_LICENSE_TOKENS = ("SA", "NC", "GPL", "LGPL", "AGPL", "ShareAlike", "Non-Commercial")
_FORBIDDEN_LICENSE_PATTERNS = (
    ("AGPL", re.compile(r"(?<![A-Za-z0-9])agpl(?:v?\d+(?:\.\d+)*)?(?![A-Za-z0-9])", re.IGNORECASE)),
    ("LGPL", re.compile(r"(?<![A-Za-z0-9])lgpl(?:v?\d+(?:\.\d+)*)?(?![A-Za-z0-9])", re.IGNORECASE)),
    ("GPL", re.compile(r"(?<![A-Za-z0-9])gpl(?:v?\d+(?:\.\d+)*)?(?![A-Za-z0-9])", re.IGNORECASE)),
    ("GNU General Public License", re.compile(r"(?<![A-Za-z0-9])general[\s_-]+public[\s_-]+license(?![A-Za-z0-9])", re.IGNORECASE)),
    ("ShareAlike", re.compile(r"(?<![A-Za-z0-9])share[\s_-]*alike(?![A-Za-z0-9])", re.IGNORECASE)),
    ("Non-Commercial", re.compile(r"(?<![A-Za-z0-9])non[\s_-]*commercial(?![A-Za-z0-9])", re.IGNORECASE)),
    ("SA", re.compile(r"(?<![A-Za-z0-9])sa(?![A-Za-z0-9])", re.IGNORECASE)),
    ("NC", re.compile(r"(?<![A-Za-z0-9])nc(?![A-Za-z0-9])", re.IGNORECASE)),
)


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
        if (payload.get("version") not in (1, 2) or not isinstance(classes, list) or len(classes) != 3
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


def load_quarantine_registry(path=DEFAULT_QUARANTINE_PATH):
    registry_path = Path(path)
    record, data = read_record(registry_path)
    if record.get("kind") != "legacy-quarantine":
        raise ValueError(f"Unsupported quarantine registry kind in {registry_path.name}.")
    hashes = record.get("sha256_hashes")
    expected_count = record.get("unique_sha256_count")
    if (not isinstance(hashes, list) or not hashes or not all(is_checksum(item) for item in hashes)
            or len(set(hashes)) != len(hashes)
            or type(expected_count) is not int or len(hashes) != expected_count):
        raise ValueError(f"Invalid SHA-256 list in quarantine registry {registry_path.name}.")
    raw_models = record.get("quarantined_models", [])
    if not isinstance(raw_models, list):
        raise ValueError(f"Invalid quarantined_models in {registry_path.name}.")
    model_hashes = set()
    for entry in raw_models:
        if (not isinstance(entry, dict) or not has_text(entry.get("path"))
                or not is_checksum(entry.get("sha256"))):
            raise ValueError(f"Invalid quarantined model record in {registry_path.name}.")
        model_hashes.add(entry["sha256"])
    return {
        "path": str(registry_path),
        "registry_sha256": digest(data),
        "pes_sha256s": frozenset(hashes),
        "model_sha256s": frozenset(model_hashes),
        "unique_sha256_count": len(hashes),
    }


def validate_commercial_license(license_text, context=""):
    label = f" for {context}" if context else ""
    if not has_text(license_text):
        raise ValueError(f"Missing or empty commercial license{label}.")
    for token, pattern in _FORBIDDEN_LICENSE_PATTERNS:
        if pattern.search(license_text):
            raise ValueError(
                f"Forbidden commercial license token '{token}'{label}: {license_text!r}."
            )


def validate_clean_room_asset(checksum, license_text, *, registry=None, context=""):
    label = f" for {context}" if context else ""
    if not is_checksum(checksum):
        raise ValueError(f"Invalid SHA-256 checksum{label}.")
    active = load_quarantine_registry() if registry is None else registry
    if checksum in active["pes_sha256s"] or checksum in active["model_sha256s"]:
        raise ValueError(f"Quarantined legacy SHA-256 rejected{label}: {checksum}.")
    validate_commercial_license(license_text, context=context)


def validate_clean_room_metadata(clean_room, *, registry=None):
    if not isinstance(clean_room, dict):
        raise ValueError("Commercial run requires clean_room audit metadata in training identity.")
    if not is_checksum(clean_room.get("quarantine_sha256")):
        raise ValueError("Commercial clean_room metadata requires a valid quarantine_sha256.")
    asset_sha256s = clean_room.get("asset_sha256s")
    if not isinstance(asset_sha256s, list) or not asset_sha256s or not all(is_checksum(h) for h in asset_sha256s):
        raise ValueError("Commercial clean_room metadata requires a non-empty list of valid asset_sha256s.")
    asset_licenses = clean_room.get("asset_licenses")
    if not isinstance(asset_licenses, list) or not asset_licenses:
        raise ValueError("Commercial clean_room metadata requires a non-empty list of asset_licenses.")
    active = load_quarantine_registry() if registry is None else registry
    quarantined = active["pes_sha256s"] | active["model_sha256s"]
    for checksum in asset_sha256s:
        if checksum in quarantined:
            raise ValueError(f"Quarantined legacy SHA-256 found in run clean_room metadata: {checksum}.")
    for license_text in asset_licenses:
        validate_commercial_license(license_text, context="run.training.clean_room")


def commercial_approval(record, files, acceptance_path, approval_path, *,
                        quarantine_path=None, enforce_clean_room=False):
    if record["training"]["purpose"] != "commercial":
        raise ValueError("Commercial packaging requires a run with commercial data permissions.")
    registry = load_quarantine_registry(DEFAULT_QUARANTINE_PATH if quarantine_path is None else quarantine_path)
    quarantined = registry["pes_sha256s"] | registry["model_sha256s"]
    for artifact_name in (MODEL, BASELINE):
        if artifact_name in files:
            artifact_sha = digest(files[artifact_name])
            if artifact_sha in quarantined:
                raise ValueError(
                    f"Quarantined legacy artifact '{artifact_name}' rejected for commercial release: {artifact_sha}."
                )
    if "clean_room" in record["training"] or MODEL in files or enforce_clean_room:
        validate_clean_room_metadata(record["training"].get("clean_room"), registry=registry)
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


def package_model_files(directory, *, experimental_default=False, acceptance=None, approval=None,
                        commercial=False, quarantine_path=None):
    if commercial and experimental_default:
        raise ValueError("Commercial packaging forbids the experimental legacy default model.")
    if commercial and (acceptance is None or approval is None):
        raise ValueError("A commercial package requires a trained run, acceptance evaluation and release approval.")
    if (acceptance is None) != (approval is None) or (experimental_default and approval is not None):
        raise ValueError("A commercial package requires a trained run, acceptance evaluation and release approval.")
    evidence = {}
    if experimental_default:
        files = legacy_bundle(directory)
    else:
        if commercial or approval is not None:
            registry = load_quarantine_registry(
                DEFAULT_QUARANTINE_PATH if quarantine_path is None else quarantine_path
            )
            quarantined = registry["pes_sha256s"] | registry["model_sha256s"]
            candidate_path = Path(directory) / MODEL
            if candidate_path.is_file():
                candidate_sha = digest(candidate_path.read_bytes())
                if candidate_sha in quarantined:
                    raise ValueError(
                        f"Quarantined legacy model cannot be packaged for commercial release: {candidate_sha}."
                    )
        record, files = run_bundle(directory)
        if commercial or approval is not None:
            evidence = commercial_approval(
                record, files, acceptance, approval,
                quarantine_path=quarantine_path, enforce_clean_room=True,
            )
        del files[BASELINE]
    # The package carries hashes for the approval evidence kept by the maintainer.
    package = {"schema_version": 1, "kind": "commercial-approved" if evidence else "experimental",
               "artifacts": {name: digest(data) for name, data in files.items()}, **evidence}
    return {**files, PACKAGE: json_bytes(package)}
