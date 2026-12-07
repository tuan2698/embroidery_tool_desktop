"""Verify Windows x64 runtime packaging, PE import guards, and FFmpeg-free OpenCV usage."""

import importlib.util
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
WINFORMS = ROOT / "winforms"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WINFORMS))

from model_bundle import digest, json_bytes
from runtime_audit import (
    audit_runtime_zip,
    find_cv2_videoio_references,
    parse_pe_dependencies,
)


def load_package_module():
    spec = importlib.util.spec_from_file_location("winforms_package_test", WINFORMS / "package.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_pe64_with_imports(imports=(), delay_imports=()):
    """Build a minimal valid PE32+ (AMD64) image containing static and delay import tables."""
    pe_off = 0x80
    opt_size = 0xF0
    sec_off = pe_off + 24 + opt_size
    raw_off = 0x200
    rva_base = 0x1000

    # Build .rdata payload: static descriptors, delay descriptors, then NUL-terminated DLL names.
    imp_count = len(imports)
    dimp_count = len(delay_imports)
    imp_dir_size = (imp_count + 1) * 20 if imp_count else 0
    dimp_dir_size = (dimp_count + 1) * 32 if dimp_count else 0

    rdata = bytearray()
    imp_rva = rva_base if imp_count else 0
    rdata.extend(b"\x00" * imp_dir_size)
    dimp_rva = rva_base + len(rdata) if dimp_count else 0
    rdata.extend(b"\x00" * dimp_dir_size)

    def append_str(text):
        rva = rva_base + len(rdata)
        rdata.extend(text.encode("ascii") + b"\x00")
        return rva

    for idx, dll in enumerate(imports):
        name_rva = append_str(dll)
        struct.pack_into("<IIIII", rdata, idx * 20, 0, 0, 0, name_rva, 0)

    dimp_base = imp_dir_size
    for idx, dll in enumerate(delay_imports):
        name_rva = append_str(dll)
        struct.pack_into("<IIIIIIII", rdata, dimp_base + idx * 32, 1, name_rva, 0, 0, 0, 0, 0, 0)

    raw_size = max(0x200, ((len(rdata) + 0x1FF) // 0x200) * 0x200)
    rdata.extend(b"\x00" * (raw_size - len(rdata)))

    image = bytearray(raw_off + raw_size)
    image[0:2] = b"MZ"
    struct.pack_into("<I", image, 0x3C, pe_off)
    image[pe_off:pe_off + 4] = b"PE\0\0"
    struct.pack_into("<HH", image, pe_off + 4, 0x8664, 1)  # AMD64, 1 section
    struct.pack_into("<H", image, pe_off + 20, opt_size)

    opt_off = pe_off + 24
    struct.pack_into("<H", image, opt_off, 0x20B)  # PE32+
    struct.pack_into("<I", image, opt_off + 108, 16)  # NumberOfRvaAndSizes
    dd_off = opt_off + 112
    struct.pack_into("<II", image, dd_off + 8 * 1, imp_rva, imp_dir_size)
    struct.pack_into("<II", image, dd_off + 8 * 13, dimp_rva, dimp_dir_size)

    image[sec_off:sec_off + 6] = b".rdata"
    struct.pack_into("<IIII", image, sec_off + 8, len(rdata), rva_base, raw_size, raw_off)
    image[raw_off:raw_off + raw_size] = rdata
    return bytes(image)


def make_mit_wheel(path):
    with ZipFile(path, "w") as zf:
        zf.writestr("pyembroidery/__init__.py", "__version__ = '1.5.1'\n")
        zf.writestr(
            "pyembroidery-1.5.1.dist-info/METADATA",
            "Metadata-Version: 2.1\nName: pyembroidery\nVersion: 1.5.1\n"
            "Classifier: License :: OSI Approved :: MIT License\n\n",
        )


class RuntimePackagingAuditTests(unittest.TestCase):
    def setUp(self):
        sandbox = TemporaryDirectory(prefix="mau-theu-runtime-audit-")
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)

    def test_runner_sources_have_zero_opencv_videoio_references(self):
        pkg = load_package_module()
        sources = [ROOT / name for name in pkg.RUNNER_FILES] + [
            p for p in pkg.codec_runtime_files() if p.suffix == ".py"
        ]
        self.assertEqual([], find_cv2_videoio_references(sources))

    def test_cv2_image_apis_used_by_project_run_with_ffmpeg_disabled(self):
        script = r"""
import os, tempfile
from pathlib import Path
import cv2
import numpy as np

assert os.environ.get("OPENCV_VIDEOIO_PRIORITY_FFMPEG") == "0"

rgba = np.zeros((64, 64, 4), dtype=np.uint8)
rgba[8:56, 8:56] = (200, 40, 20, 255)
rgba[24:40, 24:40] = (0, 0, 0, 0)
bgra = cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA)
assert bgra.shape == (64, 64, 4)

ok, png = cv2.imencode(".png", bgra)
assert ok
decoded = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
assert decoded.shape == (64, 64, 4)

resized = cv2.resize(decoded, (48, 48), interpolation=cv2.INTER_AREA)
bgr = resized[:, :, :3].copy()
filtered = cv2.bilateralFilter(bgr, 5, 18, 3)
lab = cv2.cvtColor(filtered, cv2.COLOR_BGR2LAB)
assert lab.shape == (48, 48, 3)

cv2.setRNGSeed(42)
pts = lab.reshape(-1, 3).astype(np.float32)
criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 0.2)
_, _, centers = cv2.kmeans(pts, 2, None, criteria, 2, cv2.KMEANS_PP_CENTERS)
assert centers.shape == (2, 3)

alpha = (resized[:, :, 3] > 0).astype(np.uint8)
x, y, w, h = cv2.boundingRect(alpha)
assert w > 0 and h > 0
dist = cv2.distanceTransform(np.pad(alpha, 1), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
dist2, labels = cv2.distanceTransformWithLabels(1 - alpha, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
assert dist.shape == (50, 50) and dist2.shape == alpha.shape and labels.shape == alpha.shape

n1, cc1 = cv2.connectedComponents(alpha, connectivity=4)
n2, cc2, stats, centroids = cv2.connectedComponentsWithStats(alpha, connectivity=8)
assert n1 >= 2 and n2 >= 2 and stats[1, cv2.CC_STAT_AREA] > 0

contours, hierarchy = cv2.findContours(alpha, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
assert len(contours) >= 2 and hierarchy is not None
outer = max(contours, key=cv2.contourArea)
assert cv2.contourArea(outer) > 0
assert cv2.arcLength(outer, True) > 0
poly = cv2.approxPolyDP(outer, 0.5, True)
hull = cv2.convexHull(outer)
assert len(poly) >= 3 and len(hull) >= 3

mean, eig = cv2.PCACompute(outer.reshape(-1, 2).astype(np.float32), mean=None, maxComponents=1)
assert eig.shape == (1, 2)

rot = cv2.getRotationMatrix2D((24, 24), 15.0, 1.0)
warped = cv2.warpAffine(alpha, rot, (48, 48), flags=cv2.INTER_NEAREST)
blurred = cv2.GaussianBlur(warped.astype(np.float32), (3, 3), 0.7)
map_xy = np.stack(np.meshgrid(np.arange(16, dtype=np.float32), np.arange(16, dtype=np.float32)), axis=-1)
remapped = cv2.remap(blurred, map_xy, None, cv2.INTER_LINEAR)
assert remapped.shape == (16, 16)

kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
dilated = cv2.dilate(alpha, kernel)
opened = cv2.morphologyEx(alpha, cv2.MORPH_OPEN, kernel)
assert cv2.countNonZero(dilated) >= cv2.countNonZero(opened)

canvas = np.zeros((64, 64, 3), dtype=np.uint8)
square = np.array([[10, 10], [50, 10], [50, 50], [10, 50]], dtype=np.int32)
cv2.fillPoly(canvas, [square], (100, 150, 200))
cv2.polylines(canvas, [square], True, (255, 255, 255), 1)
cv2.line(canvas, (10, 10), (50, 50), (0, 255, 0), 1)
cv2.drawContours(canvas, contours, -1, (40, 40, 40), 1)
bordered = cv2.copyMakeBorder(canvas, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=(255, 255, 255))
(tw, th), _ = cv2.getTextSize("A1", cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
assert tw > 0 and th > 0
cv2.putText(bordered, "A1", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)

with tempfile.TemporaryDirectory() as tmp:
    out_png = Path(tmp) / "smoke.png"
    assert cv2.imwrite(str(out_png), bordered)
    assert out_png.is_file() and out_png.stat().st_size > 0
"""
        env = {**os.environ, "OPENCV_VIDEOIO_PRIORITY_FFMPEG": "0"}
        proc = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True)
        self.assertEqual(0, proc.returncode, proc.stderr)

    def test_runtime_manifest_and_requirements_lock_consistency(self):
        pkg = load_package_module()
        manifest = json.loads((WINFORMS / "runtime-windows-x64.json").read_text(encoding="utf-8"))
        req_text = (WINFORMS / "requirements-windows-x64.txt").read_text(encoding="utf-8")

        self.assertIn(
            "runtime/Lib/site-packages/cv2/opencv_videoio_ffmpeg510_64.dll",
            manifest.get("baseExcludePaths", []),
        )
        self.assertTrue(manifest.get("baseCommercialPending"))
        for excluded in manifest.get("baseExcludePaths", []):
            low = excluded.lower()
            self.assertNotIn("license", low)
            self.assertNotIn("notice", low)
            self.assertNotIn("dist-info", low)

        req_hashes = {}
        for line in req_text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            match = re.match(r"^([A-Za-z0-9_.-]+)==([A-Za-z0-9_.-]+)\s+--hash=sha256:([0-9a-f]{64})$", line)
            self.assertIsNotNone(match, f"Malformed lock line: {line}")
            name, version, sha = match.groups()
            req_hashes[name.lower().replace("-", "_")] = (version, sha)

        self.assertEqual(
            (pkg.PYEMBROIDERY_VERSION, pkg.PYEMBROIDERY_WHEEL_SHA256),
            req_hashes["pyembroidery"],
        )

        wheel_keys = {"pyembroidery"}
        for wheel in manifest["wheels"]:
            pkg_name = wheel["file"].split("-", 1)[0].lower().replace("-", "_")
            wheel_keys.add(pkg_name)
            self.assertNotIn(pkg_name, {"shapely", "pymupdf", "fitz", "pyside6", "pyqt5"})
            self.assertIn(pkg_name, req_hashes, f"Wheel missing in requirements lock: {wheel['file']}")
            self.assertEqual(req_hashes[pkg_name][1], wheel["sha256"], wheel["file"])

        self.assertEqual(set(req_hashes), wheel_keys)
        self.assertIn("skia_pathops", wheel_keys)
        self.assertIn("artwork_svg.py", pkg.RUNNER_FILES)
        self.assertIn("svg_geometry.py", pkg.RUNNER_FILES)

    def test_pe_parser_and_runtime_zip_audit_enforce_forbidden_and_closure(self):
        cv2_pe = make_pe64_with_imports(imports=("python3.dll", "KERNEL32.dll", "ole32.dll"))
        py3_pe = make_pe64_with_imports(imports=("KERNEL32.dll",))
        skia_dll_pe = make_pe64_with_imports(imports=("KERNEL32.dll", "GDI32.dll", "USER32.dll", "USP10.dll", "ole32.dll"))
        pathops_pe = make_pe64_with_imports(imports=("skia.dll", "python3.dll", "KERNEL32.dll"))
        parsed = parse_pe_dependencies(cv2_pe)
        self.assertTrue(parsed["is_x64"])
        self.assertEqual(("python3.dll", "KERNEL32.dll", "ole32.dll"), parsed["imports"])
        self.assertEqual((), parsed["delay_imports"])

        clean_zip = self.root / "clean.zip"
        with ZipFile(clean_zip, "w") as zf:
            zf.writestr("runner/runtime/python3.dll", py3_pe)
            zf.writestr("runner/runtime/Lib/site-packages/cv2/cv2.pyd", cv2_pe)
            zf.writestr("runner/runtime/Lib/site-packages/pathops/skia.dll", skia_dll_pe)
            zf.writestr("runner/runtime/Lib/site-packages/pathops/_pathops.pyd", pathops_pe)
        report = audit_runtime_zip(clean_zip, require_pe=True)
        self.assertEqual(4, report["binary_count"])
        self.assertEqual(4, report["pe_checked_count"])

        # Rejects shipped FFmpeg or GEOS binary directly
        for bad_path in (
            "runner/runtime/Lib/site-packages/cv2/opencv_videoio_ffmpeg510_64.dll",
            "runner/runtime/Lib/site-packages/shapely.libs/geos_c.dll",
            "runner/runtime/Lib/site-packages/PIL/fribidi-0.dll",
        ):
            with self.subTest(bad_path=bad_path):
                bad_zip = self.root / f"bad-{Path(bad_path).name}.zip"
                with ZipFile(bad_zip, "w") as zf:
                    zf.writestr("runner/runtime/python3.dll", py3_pe)
                    zf.writestr(bad_path, py3_pe)
                with self.assertRaisesRegex(ValueError, "Forbidden native binary"):
                    audit_runtime_zip(bad_zip, require_pe=True)

        # Rejects PE static import or delay import of forbidden DLL
        for label, bad_pe in (
            ("static", make_pe64_with_imports(imports=("python3.dll", "opencv_videoio_ffmpeg510_64.dll"))),
            ("delay", make_pe64_with_imports(imports=("python3.dll",), delay_imports=("geos_c.dll",))),
        ):
            with self.subTest(import_kind=label):
                bad_imp_zip = self.root / f"bad-imp-{label}.zip"
                with ZipFile(bad_imp_zip, "w") as zf:
                    zf.writestr("runner/runtime/python3.dll", py3_pe)
                    zf.writestr("runner/runtime/Lib/site-packages/cv2/cv2.pyd", bad_pe)
                with self.assertRaisesRegex(ValueError, "imports forbidden DLL"):
                    audit_runtime_zip(bad_imp_zip, require_pe=True)

        # Rejects unresolved non-system DLL dependency
        dangling_pe = make_pe64_with_imports(imports=("python3.dll", "missing_thirdparty.dll"))
        dangling_zip = self.root / "dangling.zip"
        with ZipFile(dangling_zip, "w") as zf:
            zf.writestr("runner/runtime/python3.dll", py3_pe)
            zf.writestr("runner/runtime/Lib/site-packages/cv2/cv2.pyd", dangling_pe)
        with self.assertRaisesRegex(ValueError, "unresolved non-system DLL import"):
            audit_runtime_zip(dangling_zip, require_pe=True)

    def test_package_excludes_ffmpeg_preserves_notices_and_blocks_notice_exclusion(self):
        pkg = load_package_module()

        publish_dir = self.root / "publish"
        publish_dir.mkdir()
        (publish_dir / "MauTheu.exe").write_bytes(make_pe64_with_imports(imports=("KERNEL32.dll",)))
        (publish_dir / "coreclr.dll").write_bytes(make_pe64_with_imports(imports=("KERNEL32.dll",)))

        dotnet_dir = self.root / "dotnet"
        dotnet_dir.mkdir()
        (dotnet_dir / "LICENSE.txt").write_text("MIT", encoding="utf-8")
        (dotnet_dir / "ThirdPartyNotices.txt").write_text("MIT", encoding="utf-8")

        py_exe = make_pe64_with_imports(imports=("python313.dll", "KERNEL32.dll"))
        py_dll = make_pe64_with_imports(imports=("KERNEL32.dll",))
        py3_dll = make_pe64_with_imports(imports=())
        cv2_pyd = make_pe64_with_imports(imports=("python3.dll", "ole32.dll", "KERNEL32.dll", "OLEAUT32.dll"))
        ffmpeg_dll = make_pe64_with_imports(imports=("KERNEL32.dll",))
        notice_bytes = b"Upstream OpenCV third-party notice preserved verbatim."

        runtime_zip = self.root / "base-runtime.zip"
        with ZipFile(runtime_zip, "w") as zf:
            zf.writestr("runtime/python.exe", py_exe)
            zf.writestr("runtime/python313.dll", py_dll)
            zf.writestr("runtime/python3.dll", py3_dll)
            zf.writestr("runtime/Lib/site-packages/cv2/cv2.pyd", cv2_pyd)
            zf.writestr("runtime/Lib/site-packages/cv2/opencv_videoio_ffmpeg510_64.dll", ffmpeg_dll)
            zf.writestr("runtime/Lib/site-packages/cv2/LICENSE-3RD-PARTY.txt", notice_bytes)

        mit_wheel = self.root / "pyembroidery-1.5.1-py2.py3-none-any.whl"
        make_mit_wheel(mit_wheel)
        wheel_sha = digest(mit_wheel.read_bytes())

        manifest_path = self.root / "runtime-manifest.json"
        base_sha = digest(runtime_zip.read_bytes())

        # 1. Manifest attempting to strip a notice file is rejected
        manifest_path.write_bytes(json_bytes({
            "baseRuntimeSha256": base_sha,
            "baseExcludePaths": ["runtime/Lib/site-packages/cv2/LICENSE-3RD-PARTY.txt"],
            "wheels": [],
        }))
        with mock.patch.object(pkg, "RUNTIME_MANIFEST", manifest_path):
            with self.assertRaisesRegex(ValueError, "cannot exclude license or notice"):
                pkg.load_runtime_manifest(runtime_zip, self.root, commercial=False)

        # 2. Manifest failing to exclude FFmpeg is caught by post-assembly PE audit
        manifest_path.write_bytes(json_bytes({
            "baseRuntimeSha256": base_sha,
            "baseExcludePaths": [],
            "wheels": [],
        }))
        blocked_out = self.root / "out" / "blocked-ffmpeg.zip"
        with (mock.patch.object(pkg, "PYEMBROIDERY_WHEEL_SHA256", wheel_sha),
              mock.patch.object(pkg, "RUNTIME_MANIFEST", manifest_path)):
            with self.assertRaisesRegex(ValueError, "Forbidden native binary 'ffmpeg'"):
                pkg.main([
                    "--publish-dir", str(publish_dir),
                    "--runtime-zip", str(runtime_zip),
                    "--pyembroidery-wheel", str(mit_wheel),
                    "--phase-c-wheel-dir", str(self.root),
                    "--dotnet-root", str(dotnet_dir),
                    "--output", str(blocked_out),
                ])
        self.assertFalse(blocked_out.exists())

        # 3. Manifest excluding FFmpeg produces clean ZIP with preserved notice
        manifest_path.write_bytes(json_bytes({
            "baseRuntimeSha256": base_sha,
            "baseExcludePaths": ["runtime/Lib/site-packages/cv2/opencv_videoio_ffmpeg510_64.dll"],
            "baseCommercialPending": ["Base runtime pending item"],
            "wheels": [],
        }))
        clean_out = self.root / "out" / "clean-no-ffmpeg.zip"
        with (mock.patch.object(pkg, "PYEMBROIDERY_WHEEL_SHA256", wheel_sha),
              mock.patch.object(pkg, "RUNTIME_MANIFEST", manifest_path)):
            with self.assertRaisesRegex(ValueError, "commercial dependency approval is pending"):
                pkg.load_runtime_manifest(runtime_zip, self.root, commercial=True)
            pkg.main([
                "--publish-dir", str(publish_dir),
                "--runtime-zip", str(runtime_zip),
                "--pyembroidery-wheel", str(mit_wheel),
                "--phase-c-wheel-dir", str(self.root),
                "--dotnet-root", str(dotnet_dir),
                "--output", str(clean_out),
            ])
        self.assertTrue(clean_out.is_file())
        with ZipFile(clean_out) as zf:
            names = set(zf.namelist())
            self.assertNotIn("runner/runtime/Lib/site-packages/cv2/opencv_videoio_ffmpeg510_64.dll", names)
            self.assertIn("runner/runtime/Lib/site-packages/cv2/cv2.pyd", names)
            self.assertEqual(notice_bytes, zf.read("runner/runtime/Lib/site-packages/cv2/LICENSE-3RD-PARTY.txt"))
        audit = audit_runtime_zip(clean_out, require_pe=True)
        self.assertEqual(4, audit["pe_checked_count"])


if __name__ == "__main__":
    unittest.main()
