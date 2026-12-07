"""Package the self-contained WinForms publish with the shared offline model."""

import argparse
from email.parser import Parser
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import sys
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from model_bundle import (DEFAULT_QUARANTINE_PATH, RUN, digest, load_quarantine_registry,
                          package_model_files, validate_commercial_license)


RUNNER_FILES = (
    "ve_theu.py", "approved_drawing.py", "mau_theu.py", "native_shapes.py", "stitch_engine.py",
    "windows_apps.py", "pes_export.py",
)
DOCS = (
    "vi_du.png", "KE_HOACH_WINFORMS.md", "HUONG_DAN_VAI_VA_MUI.md",
    "HUONG_DAN_WINDOWS.md", "HUONG_DAN_RUN_BUILD_DEBUG.md", "CHECKLIST_PHASE_1.md",
    "THIET_KE_GIAO_DIEN_WINFORMS.md", "REVIEWER.md", "docs/THIET_KE_VIEN_VA_VUNG_THEU.md",
)
TEST_ARTWORK = ("vi_du.svg", "nhieu-chi-tiet.png", "mau-phang.png", "mau-co-texture.png",
                "mau-gan-mau.png", "mau-nhieu-mau.png")
PYEMBROIDERY_VERSION = "1.5.1"
PYEMBROIDERY_WHEEL_SHA256 = "bdc63706986d42fd80efb3541e0995e452eb071f36bccd9ecb4d07bf33307c79"
SITE_PACKAGES = "runtime/Lib/site-packages/"
PYEMBROIDERY_PATHS = ("pyembroidery/", f"pyembroidery-{PYEMBROIDERY_VERSION}.dist-info/")


def windows_x64(path):
    with path.open("rb") as stream:
        if stream.read(2) != b"MZ":
            return False
        stream.seek(60)
        stream.seek(struct.unpack("<I", stream.read(4))[0])
        return stream.read(6) == b"PE\0\0\x64\x86"


def verify_clean_room_bytes(arcname, data, quarantine_registry):
    if quarantine_registry is None:
        return
    file_sha = digest(data)
    if file_sha in quarantine_registry["pes_sha256s"] or file_sha in quarantine_registry["model_sha256s"]:
        raise ValueError(
            f"Quarantined legacy artifact rejected from commercial ZIP ({arcname}): {file_sha}."
        )


def verify_wheel_commercial_license(wheel_zip):
    metadata_entries = [
        name for name in wheel_zip.namelist()
        if name.endswith(".dist-info/METADATA") and not name.endswith("/")
    ]
    if not metadata_entries:
        raise ValueError("Wheel missing .dist-info/METADATA license declaration for commercial packaging.")
    for entry in metadata_entries:
        text = wheel_zip.read(entry).decode("utf-8", errors="replace")
        headers = Parser().parsestr(text)
        declarations = []
        for field in ("License", "License-Expression"):
            for value in headers.get_all(field) or []:
                if value and value.strip() and value.strip().upper() != "UNKNOWN":
                    declarations.append(value.strip())
        for classifier in headers.get_all("Classifier") or []:
            if classifier and classifier.strip().startswith("License ::"):
                declarations.append(classifier.strip())
        if not declarations:
            raise ValueError(f"Wheel {entry} has no license metadata for commercial packaging.")
        for declaration in declarations:
            validate_commercial_license(declaration, context=f"wheel:{entry}")


def verify_commercial_manifest(manifest_path, model_files, quarantine_path=None):
    from train_model import load_manifest

    _, manifest_sha = load_manifest(manifest_path, commercial=True, quarantine_path=quarantine_path)
    run_record = json.loads(model_files[RUN].decode("utf-8"))
    expected_sha = run_record["training"]["manifest_sha256"]
    if manifest_sha != expected_sha:
        raise ValueError(
            f"Commercial manifest SHA-256 mismatch: expected {expected_sha}, got {manifest_sha}."
        )


def write_zip_bytes(package, arcname, data, quarantine_registry=None):
    verify_clean_room_bytes(arcname, data, quarantine_registry)
    package.writestr(arcname, data)


def write_zip_file(package, source, arcname, quarantine_registry=None):
    if quarantine_registry is not None:
        verify_clean_room_bytes(str(arcname), Path(source).read_bytes(), quarantine_registry)
    package.write(source, arcname)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish-dir", type=Path, required=True)
    parser.add_argument("--runtime-zip", type=Path,
                        default=ROOT / "dist" / "Mau-Theu-Windows-x64-Ve-Truc-Tiep.zip")
    parser.add_argument("--pyembroidery-wheel", type=Path, required=True,
                        help=f"Wheel PyPI pyembroidery {PYEMBROIDERY_VERSION} để đóng gói offline.")
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "Mau-Theu-WinForms-x64.zip")
    parser.add_argument("--dotnet-root", type=Path, help="Thư mục SDK .NET với LICENSE.txt và ThirdPartyNotices.txt")
    parser.add_argument("--model-run", type=Path, help="Thư mục lần train có run.json để đóng gói model ứng viên.")
    parser.add_argument("--commercial", action="store_true", help="Kiểm tra hồ sơ chấp thuận model thương mại.")
    parser.add_argument("--acceptance", type=Path, help="Kết quả nghiệm thu đã khóa cho --commercial.")
    parser.add_argument("--release-approval", type=Path, help="Hồ sơ duyệt model cho --commercial.")
    parser.add_argument("--manifest", type=Path, help="Manifest corpus thương mại để kiểm tra chéo cho --commercial.")
    parser.add_argument("--quarantine", type=Path, default=None,
                        help="Đường dẫn sổ cách ly SHA-256 (mặc định corpus_quarantine/legacy_407_sha256.json).")
    args = parser.parse_args(argv)

    if args.commercial and not all((args.model_run, args.acceptance, args.release_approval)):
        parser.error("--commercial cần --model-run, --acceptance và --release-approval.")
    if not args.commercial and (args.acceptance or args.release_approval or args.manifest):
        parser.error("--acceptance, --release-approval và --manifest dùng cùng --commercial.")
    quarantine_registry = None
    try:
        if args.commercial:
            quarantine_registry = load_quarantine_registry(
                DEFAULT_QUARANTINE_PATH if args.quarantine is None else args.quarantine
            )
        model_files = package_model_files(args.model_run or ROOT / "models",
                                          experimental_default=args.model_run is None,
                                          acceptance=args.acceptance, approval=args.release_approval,
                                          commercial=args.commercial, quarantine_path=args.quarantine)
        if args.commercial and args.manifest is not None:
            verify_commercial_manifest(args.manifest, model_files, quarantine_path=args.quarantine)
    except (OSError, ValueError, KeyError, EOFError) as error:
        parser.error(f"Kiểm tra model thất bại: {error}")

    executable = args.publish_dir / "MauTheu.exe"
    if not executable.is_file() or not windows_x64(executable) or not (args.publish_dir / "coreclr.dll").is_file():
        parser.error("Hãy publish MauTheu cho win-x64 với --self-contained true trước.")
    dotnet_exe = shutil.which("dotnet")
    sdk = args.dotnet_root or (Path(dotnet_exe).resolve().parent if dotnet_exe else None)
    notices = ("LICENSE.txt", "ThirdPartyNotices.txt")
    if sdk is None or not all((sdk / name).is_file() for name in notices):
        parser.error("Cần --dotnet-root trỏ vào thư mục có thông báo bản quyền .NET.")
    if not args.runtime_zip.is_file():
        parser.error("Chưa có ZIP bộ chạy gốc. Chọn file qua --runtime-zip.")
    if not args.pyembroidery_wheel.is_file():
        parser.error("Chưa có wheel pyembroidery. Chọn file qua --pyembroidery-wheel.")
    if sha256(args.pyembroidery_wheel.read_bytes()).hexdigest() != PYEMBROIDERY_WHEEL_SHA256:
        parser.error(f"Wheel pyembroidery {PYEMBROIDERY_VERSION} sai SHA-256.")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(".zip.tmp")
    try:
        with (ZipFile(args.runtime_zip) as runner,
              ZipFile(args.pyembroidery_wheel) as wheel,
              ZipFile(temporary, "w", ZIP_DEFLATED, compresslevel=5) as package):
            if args.commercial:
                verify_wheel_commercial_license(wheel)
            runtime = [name for name in runner.namelist() if name.startswith("runtime/") and not name.endswith("/")]
            if "runtime/python.exe" not in runtime or "runtime/Lib/site-packages/cv2/cv2.pyd" not in runtime:
                raise ValueError("ZIP bộ chạy gốc thiếu Python hoặc OpenCV cho Windows.")
            for name in runtime:
                relative = name.removeprefix(SITE_PACKAGES)
                if relative.startswith(("pyembroidery/", "pyembroidery-")):
                    raise ValueError("Hãy dùng ZIP bộ chạy gốc chưa kèm pyembroidery.")
            for source in sorted(args.publish_dir.rglob("*")):
                if source.is_file() and source.suffix.lower() != ".pdb":
                    write_zip_file(package, source, source.relative_to(args.publish_dir), quarantine_registry)
            for name in runtime:
                write_zip_bytes(package, f"runner/{name}", runner.read(name), quarantine_registry)
            for name in wheel.namelist():
                if name.startswith(PYEMBROIDERY_PATHS) and not name.endswith("/"):
                    write_zip_bytes(package, f"runner/{SITE_PACKAGES}{name}", wheel.read(name), quarantine_registry)
            for name in RUNNER_FILES:
                write_zip_file(package, ROOT / name, f"runner/{name}", quarantine_registry)
            for name, data in model_files.items():
                write_zip_bytes(package, f"runner/models/{name}", data, quarantine_registry)
            for name in DOCS:
                if not args.commercial or name != "vi_du.png":
                    write_zip_file(package, ROOT / name, name, quarantine_registry)
            if not args.commercial:
                for name in TEST_ARTWORK:
                    package.write(ROOT / "winforms/tests/MauTheu.Tests/fixtures" / name, name)
            for name in notices:
                write_zip_file(package, sdk / name, f"licenses/dotnet/{name}", quarantine_registry)
        temporary.replace(args.output)
    finally:
        temporary.unlink(missing_ok=True)
    print(args.output.resolve())


if __name__ == "__main__":
    main()
