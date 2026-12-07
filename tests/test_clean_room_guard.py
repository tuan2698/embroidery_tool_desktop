"""Verify Phase B Clean-Room Copyright Guard across quarantine, training and packaging."""

from copy import deepcopy
import importlib.util
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest import mock
from zipfile import ZipFile

from model_bundle import (BASELINE, DEFAULT_QUARANTINE_PATH, MODEL, PACKAGE, REPORT, RUN,
                          commercial_approval, digest, json_bytes, load_quarantine_registry,
                          package_model_files, validate_clean_room_asset,
                          validate_commercial_license)
from train_model import evaluate, load_manifest, load_rows, performance, train, verified_asset


ROOT = Path(__file__).resolve().parents[1]
CLASSES = ("RUN", "SATIN", "TATAMI")
LEGACY_DIRS = ("mau_theu", "mau_theu_2", "mau_theu_3", "mau_theu_geneva")
EXPECTED_DIR_COUNTS = {
    "mau_theu": 94,
    "mau_theu_2": 25,
    "mau_theu_3": 326,
    "mau_theu_geneva": 84,
}


def load_package_module():
    spec = importlib.util.spec_from_file_location("winforms_package", ROOT / "winforms" / "package.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def clean_asset(root, rel_path, permissions, license_text):
    return {
        "path": rel_path,
        "sha256": digest((root / rel_path).read_bytes()),
        "source": "Clean-room unit test fixture",
        "license": license_text,
        "rights_reviewed_by": "IP Reviewer",
        "rights_reference": "Clean-Room Test Record #001",
        "permissions": list(permissions),
    }


def make_clean_commercial_corpus(root):
    licenses = ("In-House-Original", "MIT", "Apache-2.0", "CC0-1.0")
    samples = []
    for i, split in enumerate(("train", "train", "dev", "acceptance")):
        prefix = f"clean-{i}"
        paths = {"artwork": f"{prefix}.svg", "features": f"{prefix}.json", "labels": f"{prefix}.csv"}
        (root / paths["artwork"]).write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24">'
            f'<rect x="1" y="1" width="{10 + i}" height="{6 + i}"/></svg>',
            encoding="utf-8",
        )
        rows = [
            [10 * (j + 1) + k / 10 + i / 100, j + 0.5, j * 2 + 1, 8 + i / 10, 0.5, 0.6]
            for j in range(3)
            for k in range(5)
        ]
        (root / paths["features"]).write_bytes(json_bytes({"version": 1, "regions": rows}))
        (root / paths["labels"]).write_bytes(
            b"vung,mui\n" + "".join(f"{j + 1},{CLASSES[j // 5]}\n" for j in range(15)).encode("ascii")
        )
        perms = ["commercial:train", "commercial:release-model"] if split == "train" else ["commercial:evaluate"]
        lic = licenses[i]
        samples.append({
            "id": prefix,
            "family": f"family-{i}",
            "split": split,
            "baseline": i == 0,
            "provenance": {
                "kind": "human",
                "reviewed_by": "Senior Digitizer",
                "reference": f"Human label sheet #{i}",
            },
            "assets": {
                role: clean_asset(root, rel_path, perms, lic)
                for role, rel_path in paths.items()
            },
        })
    return {
        "schema_version": 1,
        "purpose": "commercial",
        "acceptance_criteria": "Clean-room unit test criteria: Macro F1 >= 0.90 on human acceptance.",
        "samples": samples,
    }


def build_approval_file(path, run_dir, acceptance_path):
    run_sha = digest((run_dir / RUN).read_bytes())
    acceptance_sha = digest(acceptance_path.read_bytes())
    decision = {
        "schema_version": 1,
        "decision": "approved",
        "approved_by": "Release Lead",
        "run_sha256": run_sha,
        "acceptance_sha256": acceptance_sha,
        "evidence": {
            "rights": "Clean-room audit passed",
            "quality": "Macro F1 verified",
            "windows": "WinForms x64 verified",
            "swatches": "10 swatches stitched",
        },
    }
    path.write_bytes(json_bytes(decision))
    return decision


def make_fake_pe64():
    header = bytearray(0x80)
    header[0:2] = b"MZ"
    struct.pack_into("<I", header, 60, 0x40)
    header[0x40:0x46] = b"PE\0\0\x64\x86"
    return bytes(header)


def make_wheel_zip(path, metadata_text):
    with ZipFile(path, "w") as zf:
        zf.writestr("pyembroidery/__init__.py", "__version__ = '1.5.1'\n")
        zf.writestr("pyembroidery-1.5.1.dist-info/METADATA", metadata_text)


class CleanRoomGuardTests(unittest.TestCase):
    def setUp(self):
        sandbox = TemporaryDirectory(prefix="mau-theu-clean-room-test-")
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)

    def test_quarantine_registry_records_529_legacy_pes_files_and_407_unique_hashes(self):
        self.assertTrue(DEFAULT_QUARANTINE_PATH.is_file())
        raw = json.loads(DEFAULT_QUARANTINE_PATH.read_text(encoding="utf-8"))
        self.assertEqual(1, raw["schema_version"])
        self.assertEqual("legacy-quarantine", raw["kind"])
        self.assertEqual("internal-experimental-do-not-ship", raw["policy"])
        self.assertEqual(list(LEGACY_DIRS), raw["source_directories"])
        self.assertEqual(529, raw["total_files_scanned"])
        self.assertEqual(407, raw["unique_sha256_count"])
        self.assertEqual(407, len(raw["sha256_hashes"]))
        self.assertEqual(407, len(raw["records"]))
        self.assertEqual(sorted(raw["sha256_hashes"]), raw["sha256_hashes"])
        self.assertEqual(set(raw["sha256_hashes"]), set(raw["records"]))
        ledger_dirs = {directory for record in raw["records"].values() for directory in record["directories"]}
        self.assertEqual(set(LEGACY_DIRS), ledger_dirs)
        registry = load_quarantine_registry()
        self.assertEqual(set(raw["sha256_hashes"]), set(registry["pes_sha256s"]))
        self.assertIn(digest((ROOT / "models/loai-mui.json.gz").read_bytes()), registry["model_sha256s"])

    def test_private_corpus_reconciles_with_quarantine_registry_when_present(self):
        files = {name: [path for path in (ROOT / name).rglob("*") if path.is_file() and path.suffix.lower() == ".pes"]
                 for name in LEGACY_DIRS}
        if not any(files.values()):
            self.skipTest("The private quarantined PES corpus is absent from this clean checkout.")
        scanned_hashes = set()
        for dirname, pes_files in files.items():
            self.assertEqual(EXPECTED_DIR_COUNTS[dirname], len(pes_files), dirname)
            for pes_file in pes_files:
                scanned_hashes.add(digest(pes_file.read_bytes()))
        registry = load_quarantine_registry()
        self.assertEqual(scanned_hashes, set(registry["pes_sha256s"]))
        legacy_model = ROOT / "models/loai-mui-xuong.json.gz"
        if legacy_model.is_file():
            self.assertIn(digest(legacy_model.read_bytes()), registry["model_sha256s"])

    def test_commercial_license_validator_blocks_forbidden_tokens_without_false_positives(self):
        forbidden = (
            "",
            "   ",
            "CC BY-SA 4.0",
            "CC-BY-SA",
            "BY-SA",
            "SA",
            "CC BY-NC 4.0",
            "CC-BY-NC-ND",
            "BY-NC",
            "NC",
            "Non-Commercial",
            "NonCommercial",
            "ShareAlike",
            "Share-Alike",
            "GPL",
            "GPLv2",
            "GPLv3",
            "GPL-3.0",
            "LGPL",
            "LGPL-2.1",
            "AGPL",
            "AGPLv3",
            "AGPL-3.0",
            "GNU General Public License v3",
        )
        for lic in forbidden:
            with self.subTest(forbidden=lic):
                with self.assertRaises(ValueError):
                    validate_commercial_license(lic, context="test")

        allowed = (
            "MIT",
            "Apache-2.0",
            "BSD-3-Clause",
            "CC0-1.0",
            "CC-BY-4.0",
            "In-House-Original",
            "Project-authored test input",
            "Public Domain",
            "License :: OSI Approved :: MIT License",
            "Unlicense",
        )
        for lic in allowed:
            with self.subTest(allowed=lic):
                validate_commercial_license(lic, context="test")

    def test_train_and_manifest_reject_quarantined_hashes_from_every_legacy_dir(self):
        registry = load_quarantine_registry()
        raw_quarantine = json.loads(DEFAULT_QUARANTINE_PATH.read_text(encoding="utf-8"))

        sample_hash_by_dir = {}
        for h, meta in raw_quarantine["records"].items():
            for d in meta["directories"]:
                sample_hash_by_dir.setdefault(d, h)
        self.assertEqual(set(LEGACY_DIRS), set(sample_hash_by_dir))

        base_corpus = make_clean_commercial_corpus(self.root)
        manifest_path = self.root / "manifest.json"
        for dirname, quarantined_hash in sample_hash_by_dir.items():
            with self.subTest(legacy_dir=dirname):
                altered = deepcopy(base_corpus)
                altered["samples"][0]["assets"]["artwork"]["sha256"] = quarantined_hash
                manifest_path.write_bytes(json_bytes(altered))
                with self.assertRaisesRegex(ValueError, "Quarantined legacy SHA-256"):
                    load_manifest(manifest_path, commercial=True)
                with self.assertRaisesRegex(ValueError, "Quarantined legacy SHA-256"):
                    train(SimpleNamespace(
                        manifest=manifest_path,
                        out=self.root / f"run-{dirname}",
                        new_data_weight=1.0,
                        commercial=True,
                        quarantine=None,
                    ))

        # Defense-in-depth: verified_asset rejects quarantined bytes directly on disk.
        copied = self.root / "smuggled.pes"
        payload = b"synthetic quarantine bytes for verified_asset"
        copied.write_bytes(payload)
        smuggled_sha = digest(payload)
        test_registry = {**registry, "pes_sha256s": registry["pes_sha256s"] | {smuggled_sha}}
        with self.assertRaisesRegex(ValueError, "Quarantined legacy SHA-256"):
            verified_asset(self.root.resolve(), {"path": "smuggled.pes", "sha256": smuggled_sha}, registry=test_registry)

    def test_train_and_evaluate_reject_forbidden_licenses_and_internal_purpose_in_commercial_mode(self):
        base_corpus = make_clean_commercial_corpus(self.root)
        manifest_path = self.root / "manifest.json"

        # --commercial must reject purpose == "internal"
        internal_corpus = deepcopy(base_corpus)
        internal_corpus["purpose"] = "internal"
        for sample in internal_corpus["samples"]:
            perm = "internal:train" if sample["split"] == "train" else "internal:evaluate"
            for asset in sample["assets"].values():
                asset["permissions"] = [perm]
        manifest_path.write_bytes(json_bytes(internal_corpus))
        with self.assertRaisesRegex(ValueError, "purpose='commercial'"):
            load_manifest(manifest_path, commercial=True)

        # Forbidden licenses rejected by load_manifest, train --commercial, and evaluate --commercial
        for bad_license in ("CC BY-SA 4.0", "CC-BY-NC", "GPLv3", "AGPL-3.0", "ShareAlike", "Non-Commercial"):
            with self.subTest(bad_license=bad_license):
                altered = deepcopy(base_corpus)
                altered["samples"][1]["assets"]["artwork"]["license"] = bad_license
                manifest_path.write_bytes(json_bytes(altered))
                with self.assertRaisesRegex(ValueError, "Forbidden commercial license"):
                    load_manifest(manifest_path, commercial=True)
                with self.assertRaisesRegex(ValueError, "Forbidden commercial license"):
                    train(SimpleNamespace(
                        manifest=manifest_path,
                        out=self.root / "bad-run",
                        new_data_weight=1.0,
                        commercial=True,
                        quarantine=None,
                    ))

    def test_clean_commercial_train_evaluate_and_package_roundtrip(self):
        corpus = make_clean_commercial_corpus(self.root)
        manifest_path = self.root / "commercial-manifest.json"
        manifest_path.write_bytes(json_bytes(corpus))

        run_dir = self.root / "clean-run"
        train(SimpleNamespace(
            manifest=manifest_path,
            out=run_dir,
            new_data_weight=0.75,
            commercial=True,
            quarantine=None,
        ))
        run_record = json.loads((run_dir / RUN).read_bytes())
        clean_room = run_record["training"].get("clean_room")
        self.assertIsInstance(clean_room, dict)
        self.assertEqual(load_quarantine_registry()["registry_sha256"], clean_room["quarantine_sha256"])
        self.assertEqual(
            ["Apache-2.0", "CC0-1.0", "In-House-Original", "MIT"],
            clean_room["asset_licenses"],
        )
        self.assertEqual(9, len(clean_room["asset_sha256s"]))

        acceptance_path = self.root / "acceptance.json"
        evaluate(SimpleNamespace(
            manifest=manifest_path,
            run=run_dir,
            out=acceptance_path,
            commercial=True,
            quarantine=None,
        ))
        approval_path = self.root / "approval.json"
        build_approval_file(approval_path, run_dir, acceptance_path)

        # evaluate --commercial also rejects a manifest tainted with a forbidden license
        tainted_eval_corpus = deepcopy(corpus)
        tainted_eval_corpus["samples"][3]["assets"]["artwork"]["license"] = "CC BY-SA 4.0"
        tainted_eval_manifest = self.root / "tainted-eval-manifest.json"
        tainted_eval_manifest.write_bytes(json_bytes(tainted_eval_corpus))
        with self.assertRaisesRegex(ValueError, "Forbidden commercial license"):
            evaluate(SimpleNamespace(
                manifest=tainted_eval_manifest,
                run=run_dir,
                out=self.root / "tainted-acceptance.json",
                commercial=True,
                quarantine=None,
            ))

        packaged = package_model_files(
            run_dir,
            acceptance=acceptance_path,
            approval=approval_path,
            commercial=True,
        )
        self.assertEqual({MODEL, REPORT, RUN, PACKAGE}, set(packaged))
        self.assertEqual("commercial-approved", json.loads(packaged[PACKAGE])["kind"])

        # CLI smoke check for train_model.py train --commercial rejecting bad manifest
        bad_corpus = deepcopy(corpus)
        bad_corpus["samples"][0]["assets"]["artwork"]["license"] = "CC BY-SA 4.0"
        bad_manifest = self.root / "bad-cli-manifest.json"
        bad_manifest.write_bytes(json_bytes(bad_corpus))
        proc = subprocess.run(
            [sys.executable, str(ROOT / "train_model.py"), "train", "--commercial",
             "--manifest", str(bad_manifest), "--out", str(self.root / "cli-bad-out")],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(0, proc.returncode)
        self.assertIn("Forbidden commercial license", proc.stderr)

    def test_model_bundle_rejects_legacy_models_and_tainted_commercial_runs(self):
        # 1. Legacy models directory rejected in commercial mode (both with and without experimental_default)
        with self.assertRaisesRegex(ValueError, "forbids the experimental legacy"):
            package_model_files(ROOT / "models", experimental_default=True, commercial=True)
        with self.assertRaisesRegex(ValueError, "Quarantined legacy model"):
            package_model_files(
                ROOT / "models",
                acceptance=self.root / "missing-acc.json",
                approval=self.root / "missing-app.json",
                commercial=True,
            )

        # 2. Tainted clean_room metadata (quarantined SHA-256 or forbidden license) rejected by commercial_approval
        registry = load_quarantine_registry()
        sample_quarantined_pes = next(iter(registry["pes_sha256s"]))
        manifest_sha = digest(b"tainted-manifest")
        metrics = performance(CLASSES, ("RUN", "SATIN", "TATAMI"))

        for case, clean_room in (
            ("quarantined sha", {
                "quarantine_sha256": registry["registry_sha256"],
                "asset_sha256s": [sample_quarantined_pes],
                "asset_licenses": ["MIT"],
            }),
            ("forbidden SA license", {
                "quarantine_sha256": registry["registry_sha256"],
                "asset_sha256s": [digest(b"clean-bytes")],
                "asset_licenses": ["CC BY-SA 4.0"],
            }),
            ("forbidden GPL license", {
                "quarantine_sha256": registry["registry_sha256"],
                "asset_sha256s": [digest(b"clean-bytes")],
                "asset_licenses": ["GPLv3"],
            }),
            ("forbidden AGPL license", {
                "quarantine_sha256": registry["registry_sha256"],
                "asset_sha256s": [digest(b"clean-bytes")],
                "asset_licenses": ["AGPL-3.0"],
            }),
            ("forbidden NC license", {
                "quarantine_sha256": registry["registry_sha256"],
                "asset_sha256s": [digest(b"clean-bytes")],
                "asset_licenses": ["CC-BY-NC"],
            }),
        ):
            with self.subTest(case=case):
                record = {
                    "training": {
                        "purpose": "commercial",
                        "manifest_sha256": manifest_sha,
                        "clean_room": clean_room,
                    }
                }
                files = {RUN: json_bytes(record)}
                run_sha = digest(files[RUN])
                acceptance = {
                    "schema_version": 1,
                    "split": "acceptance",
                    "run_sha256": run_sha,
                    "manifest_sha256": manifest_sha,
                    "comparison": {
                        "class_order": list(CLASSES),
                        "data": {"labels": {"human": 3}, "regions": 3, "classes": dict.fromkeys(CLASSES, 1)},
                        "baseline": metrics,
                        "candidate": metrics,
                    },
                }
                acc_path = self.root / f"acc-{case.replace(' ', '_')}.json"
                app_path = self.root / f"app-{case.replace(' ', '_')}.json"
                acc_path.write_bytes(json_bytes(acceptance))
                approval = {
                    "schema_version": 1,
                    "decision": "approved",
                    "approved_by": "QA",
                    "run_sha256": run_sha,
                    "acceptance_sha256": digest(acc_path.read_bytes()),
                    "evidence": dict.fromkeys(("rights", "quality", "windows", "swatches"), "ok"),
                }
                app_path.write_bytes(json_bytes(approval))
                with self.assertRaisesRegex(ValueError, "Quarantined legacy|Forbidden commercial license"):
                    commercial_approval(record, files, acc_path, app_path, enforce_clean_room=True)

        # 3. Quarantined MODEL bytes inside files dict rejected even if clean_room metadata looks clean
        clean_record = {
            "training": {
                "purpose": "commercial",
                "manifest_sha256": manifest_sha,
                "clean_room": {
                    "quarantine_sha256": registry["registry_sha256"],
                    "asset_sha256s": [digest(b"clean-bytes")],
                    "asset_licenses": ["MIT"],
                },
            }
        }
        files_with_legacy_model = {
            RUN: json_bytes(clean_record),
            MODEL: (ROOT / "models" / "loai-mui.json.gz").read_bytes(),
        }
        with self.assertRaisesRegex(ValueError, "Quarantined legacy artifact"):
            commercial_approval(
                clean_record,
                files_with_legacy_model,
                self.root / "unused-acc.json",
                self.root / "unused-app.json",
                enforce_clean_room=True,
            )

    def test_winforms_package_commercial_guards_models_wheels_manifest_and_zip_contents(self):
        pkg = load_package_module()
        registry = load_quarantine_registry()

        # Wheel license inspection
        mit_wheel = self.root / "mit.whl"
        make_wheel_zip(
            mit_wheel,
            "Metadata-Version: 2.1\nName: pyembroidery\nVersion: 1.5.1\n"
            "Classifier: License :: OSI Approved :: MIT License\n\n",
        )
        with ZipFile(mit_wheel) as zf:
            pkg.verify_wheel_commercial_license(zf)

        for bad_header in (
            "License: GPL-3.0\n",
            "License-Expression: AGPL-3.0-only\n",
            "License: CC BY-SA 4.0\n",
            "License: CC-BY-NC\n",
            "Classifier: License :: OSI Approved :: GNU General Public License v3 (GPLv3)\n",
        ):
            with self.subTest(bad_wheel=bad_header.strip()):
                bad_wheel = self.root / "bad.whl"
                make_wheel_zip(
                    bad_wheel,
                    f"Metadata-Version: 2.1\nName: badpkg\nVersion: 1.0\n{bad_header}\n",
                )
                with ZipFile(bad_wheel) as zf:
                    with self.assertRaisesRegex(ValueError, "Forbidden commercial license"):
                        pkg.verify_wheel_commercial_license(zf)

        # Full end-to-end commercial packaging test with clean run + --manifest
        corpus = make_clean_commercial_corpus(self.root)
        manifest_path = self.root / "pkg-manifest.json"
        manifest_path.write_bytes(json_bytes(corpus))
        run_dir = self.root / "pkg-run"
        train(SimpleNamespace(manifest=manifest_path, out=run_dir, new_data_weight=1.0, commercial=True, quarantine=None))
        acceptance_path = self.root / "pkg-acceptance.json"
        evaluate(SimpleNamespace(manifest=manifest_path, run=run_dir, out=acceptance_path, commercial=True, quarantine=None))
        approval_path = self.root / "pkg-approval.json"
        build_approval_file(approval_path, run_dir, acceptance_path)

        publish_dir = self.root / "publish"
        publish_dir.mkdir()
        (publish_dir / "MauTheu.exe").write_bytes(make_fake_pe64())
        (publish_dir / "coreclr.dll").write_bytes(b"coreclr")

        dotnet_dir = self.root / "dotnet"
        dotnet_dir.mkdir()
        (dotnet_dir / "LICENSE.txt").write_text("MIT", encoding="utf-8")
        (dotnet_dir / "ThirdPartyNotices.txt").write_text("MIT", encoding="utf-8")

        runtime_zip = self.root / "runtime.zip"
        with ZipFile(runtime_zip, "w") as zf:
            zf.writestr("runtime/python.exe", b"python")
            zf.writestr("runtime/Lib/site-packages/cv2/cv2.pyd", b"cv2")

        wheel_sha = digest(mit_wheel.read_bytes())
        out_zip = self.root / "out" / "commercial.zip"
        runtime_manifest = self.root / "runtime-manifest.json"
        runtime_lock = {"baseRuntimeSha256": digest(runtime_zip.read_bytes()), "wheels": []}
        runtime_manifest.write_bytes(json_bytes(runtime_lock))

        with (mock.patch.object(pkg, "PYEMBROIDERY_WHEEL_SHA256", wheel_sha),
              mock.patch.object(pkg, "RUNTIME_MANIFEST", runtime_manifest)):
            # 1. Clean commercial package succeeds
            pkg.main([
                "--publish-dir", str(publish_dir),
                "--runtime-zip", str(runtime_zip),
                "--pyembroidery-wheel", str(mit_wheel),
                "--phase-c-wheel-dir", str(self.root),
                "--dotnet-root", str(dotnet_dir),
                "--output", str(out_zip),
                "--commercial",
                "--model-run", str(run_dir),
                "--acceptance", str(acceptance_path),
                "--release-approval", str(approval_path),
                "--manifest", str(manifest_path),
            ])
            self.assertTrue(out_zip.is_file())
            quarantined_all = registry["pes_sha256s"] | registry["model_sha256s"]
            with ZipFile(out_zip) as zf:
                for entry in zf.namelist():
                    if not entry.endswith("/"):
                        self.assertNotIn(digest(zf.read(entry)), quarantined_all, entry)
                pkg_meta = json.loads(zf.read(f"runner/models/{PACKAGE}"))
                self.assertEqual("commercial-approved", pkg_meta["kind"])

            # 2. Rejects legacy quarantined model directory via --commercial --model-run models
            stderr_capture = io.StringIO()
            with mock.patch.object(sys, "stderr", stderr_capture):
                with self.assertRaises(SystemExit) as cm:
                    pkg.main([
                        "--publish-dir", str(publish_dir),
                        "--runtime-zip", str(runtime_zip),
                        "--pyembroidery-wheel", str(mit_wheel),
                        "--phase-c-wheel-dir", str(self.root),
                        "--dotnet-root", str(dotnet_dir),
                        "--output", str(self.root / "out" / "blocked-legacy.zip"),
                        "--commercial",
                        "--model-run", str(ROOT / "models"),
                        "--acceptance", str(acceptance_path),
                        "--release-approval", str(approval_path),
                    ])
            self.assertEqual(2, cm.exception.code)
            self.assertIn("Quarantined legacy model", stderr_capture.getvalue())

            # 3. Rejects quarantined PES file smuggled into publish_dir before entering commercial ZIP
            smuggled = publish_dir / "smuggled.pes"
            payload = b"synthetic quarantine bytes for the packaging guard"
            smuggled.write_bytes(payload)
            test_registry = {**registry, "pes_sha256s": registry["pes_sha256s"] | {digest(payload)}}
            blocked_zip = self.root / "out" / "blocked-pes.zip"
            with (mock.patch.object(pkg, "load_quarantine_registry", return_value=test_registry),
                  self.assertRaisesRegex(ValueError, "Quarantined legacy artifact")):
                pkg.main([
                    "--publish-dir", str(publish_dir),
                    "--runtime-zip", str(runtime_zip),
                    "--pyembroidery-wheel", str(mit_wheel),
                    "--phase-c-wheel-dir", str(self.root),
                    "--dotnet-root", str(dotnet_dir),
                    "--output", str(blocked_zip),
                    "--commercial",
                    "--model-run", str(run_dir),
                    "--acceptance", str(acceptance_path),
                    "--release-approval", str(approval_path),
                    "--manifest", str(manifest_path),
                ])
            self.assertFalse(blocked_zip.exists())
            smuggled.unlink()

            runtime_lock["wheels"] = [{"commercialPending": "native component license is pending"}]
            runtime_manifest.write_bytes(json_bytes(runtime_lock))
            with self.assertRaisesRegex(ValueError, "commercial dependency approval is pending"):
                pkg.runtime_manifest(runtime_zip, self.root, commercial=True)

    def test_corpus_commercial_template_manifest_and_readme_contract(self):
        manifest_path = ROOT / "corpus_commercial" / "manifest.json"
        readme_path = ROOT / "corpus_commercial" / "README.md"
        self.assertTrue(manifest_path.is_file())
        self.assertTrue(readme_path.is_file())

        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(1, doc["schema_version"])
        self.assertEqual("commercial", doc["purpose"])
        self.assertEqual("template-awaiting-phase-e-clean-samples", doc["status"])
        self.assertTrue(doc["acceptance_criteria"].strip())
        self.assertEqual([], doc["samples"])

        resolved_quarantine = (manifest_path.parent / doc["quarantine_registry"]).resolve()
        self.assertEqual(DEFAULT_QUARANTINE_PATH.resolve(), resolved_quarantine)

        for allowed in doc["allowed_licenses"]:
            validate_commercial_license(allowed, context="corpus_commercial.allowed_licenses")
        for token in ("SA", "NC", "GPL", "AGPL", "ShareAlike", "Non-Commercial"):
            self.assertIn(token, doc["forbidden_license_tokens"])

        readme_text = readme_path.read_text(encoding="utf-8")
        for marker in ("S1", "S2", "S3", "--commercial", "legacy_407_sha256.json"):
            self.assertIn(marker, readme_text)


if __name__ == "__main__":
    unittest.main()
