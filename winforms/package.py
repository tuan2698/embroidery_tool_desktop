"""Package the self-contained WinForms publish with the shared offline model."""

import argparse
from hashlib import sha256
from pathlib import Path
import shutil
import struct
import sys
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from model_bundle import package_model_files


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


def main():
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
    args = parser.parse_args()

    if args.commercial and not all((args.model_run, args.acceptance, args.release_approval)):
        parser.error("--commercial cần --model-run, --acceptance và --release-approval.")
    if not args.commercial and (args.acceptance or args.release_approval):
        parser.error("--acceptance và --release-approval dùng cùng --commercial.")
    try:
        model_files = package_model_files(args.model_run or ROOT / "models",
                                          experimental_default=args.model_run is None,
                                          acceptance=args.acceptance, approval=args.release_approval)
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
            runtime = [name for name in runner.namelist() if name.startswith("runtime/") and not name.endswith("/")]
            if "runtime/python.exe" not in runtime or "runtime/Lib/site-packages/cv2/cv2.pyd" not in runtime:
                raise ValueError("ZIP bộ chạy gốc thiếu Python hoặc OpenCV cho Windows.")
            for name in runtime:
                relative = name.removeprefix(SITE_PACKAGES)
                if relative.startswith(("pyembroidery/", "pyembroidery-")):
                    raise ValueError("Hãy dùng ZIP bộ chạy gốc chưa kèm pyembroidery.")
            for source in sorted(args.publish_dir.rglob("*")):
                if source.is_file() and source.suffix.lower() != ".pdb":
                    package.write(source, source.relative_to(args.publish_dir))
            for name in runtime:
                package.writestr(f"runner/{name}", runner.read(name))
            for name in wheel.namelist():
                if name.startswith(PYEMBROIDERY_PATHS) and not name.endswith("/"):
                    package.writestr(f"runner/{SITE_PACKAGES}{name}", wheel.read(name))
            for name in RUNNER_FILES:
                package.write(ROOT / name, f"runner/{name}")
            for name, data in model_files.items():
                package.writestr(f"runner/models/{name}", data)
            for name in DOCS:
                if not args.commercial or name != "vi_du.png":
                    package.write(ROOT / name, name)
            if not args.commercial:
                for name in TEST_ARTWORK:
                    package.write(ROOT / "winforms/tests/MauTheu.Tests/fixtures" / name, name)
            for name in notices:
                package.write(sdk / name, f"licenses/dotnet/{name}")
        temporary.replace(args.output)
    finally:
        temporary.unlink(missing_ok=True)
    print(args.output.resolve())


if __name__ == "__main__":
    main()
