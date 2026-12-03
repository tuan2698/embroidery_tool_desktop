"""Package the self-contained WinForms publish with the shared offline model."""

import argparse
from pathlib import Path
import shutil
import struct
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parent.parent
RUNNER_FILES = (
    "ve_theu.py", "mau_theu.py", "native_shapes.py", "stitch_engine.py", "windows_apps.py",
    "models/loai-mui.json.gz", "models/bao-cao-train.txt",
)
DOCS = (
    "vi_du.png", "KE_HOACH_WINFORMS.md", "HUONG_DAN_VAI_VA_MUI.md",
    "HUONG_DAN_WINDOWS.md", "HUONG_DAN_RUN_BUILD_DEBUG.md", "CHECKLIST_PHASE_1.md",
    "THIET_KE_GIAO_DIEN_WINFORMS.md", "REVIEWER.md",
)
TEST_ARTWORK = ("vi_du.svg", "nhieu-chi-tiet.png", "mau-phang.png", "mau-co-texture.png",
                "mau-gan-mau.png", "mau-nhieu-mau.png")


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
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "Mau-Theu-WinForms-x64.zip")
    parser.add_argument("--dotnet-root", type=Path, help="Thư mục SDK .NET với LICENSE.txt và ThirdPartyNotices.txt")
    args = parser.parse_args()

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

    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(".zip.tmp")
    try:
        with ZipFile(args.runtime_zip) as runner, ZipFile(temporary, "w", ZIP_DEFLATED, compresslevel=5) as package:
            runtime = [name for name in runner.namelist() if name.startswith("runtime/") and not name.endswith("/")]
            if "runtime/python.exe" not in runtime or "runtime/Lib/site-packages/cv2/cv2.pyd" not in runtime:
                raise ValueError("ZIP bộ chạy gốc thiếu Python hoặc OpenCV cho Windows.")
            for source in sorted(args.publish_dir.rglob("*")):
                if source.is_file() and source.suffix.lower() != ".pdb":
                    package.write(source, source.relative_to(args.publish_dir))
            for name in runtime:
                package.writestr(f"runner/{name}", runner.read(name))
            for name in RUNNER_FILES:
                package.write(ROOT / name, f"runner/{name}")
            for name in DOCS:
                package.write(ROOT / name, name)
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
