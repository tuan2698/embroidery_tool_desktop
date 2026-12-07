"""Draw in the empty design currently open in PE-DESIGN or Wilcom."""

import argparse
import json
import math
from pathlib import Path
import re
import sys
from xml.etree.ElementTree import ParseError

import cv2

from mau_theu import ArtworkError, positive_number
from native_shapes import create_shapes, plan_as_dict
from stitch_engine import load_model, source_preview
from windows_apps import APPS, AutomationError, bind_color, calibrate, run_drawing


ROOT = Path(__file__).resolve().parent
FABRIC_SEAM_OVERLAP_MM = {
    "Cotton": 0.45,
    "Pique": 0.55,
    "Jersey": 0.60,
    "Denim": 0.45,
    "Fleece": 0.60,
    "Terry": 0.65,
}


def seam_overlap(value):
    overlap = float(value)
    if not math.isfinite(overlap) or not 0.0 <= overlap <= 1.5:
        raise argparse.ArgumentTypeError("Nhập độ chồng mép từ 0.0 đến 1.5 mm.")
    return overlap


def dimensions(value):
    parts = re.split(r"[xX×]", value)
    if len(parts) != 2:
        raise argparse.ArgumentTypeError("Dùng chiều rộng × chiều cao theo mm, ví dụ 100x100.")
    result = tuple(positive_number(number) for number in parts)
    if max(result) > 800:
        raise argparse.ArgumentTypeError("Khung tối đa 800 mm.")
    return result


def color_hex(value):
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
        raise argparse.ArgumentTypeError("Màu cần dạng #RRGGBB. Đặt giá trị trong dấu ngoặc kép.")
    return value.upper()


def fill_angle(value):
    angle = float(value)
    if not math.isfinite(angle) or not 0 <= angle < 180:
        raise argparse.ArgumentTypeError("Nhập hướng mũi từ 0 đến dưới 180 độ.")
    return angle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, nargs="?", help="PNG hoặc SVG")
    parser.add_argument("--app", choices=APPS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cai-dat", action="store_true", help="Ghi nút của ba công cụ thêu tại máy Windows")
    mode.add_argument("--gan-mau", type=color_hex, help="Ghi chọn màu chỉ; dùng giá trị #RRGGBB trong ngoặc kép")
    mode.add_argument("--plan", action="store_true", help="In kế hoạch dạng JSON ra màn hình. Chạy được trên Mac.")
    mode.add_argument("--export-pes", type=Path, help="Xuất file máy thêu Brother PES trực tiếp từ kế hoạch. Chạy được trên Mac và Windows.")
    mode.add_argument("--source-preview", action="store_true", help="In ảnh PNG và khung artwork dạng JSON.")
    parser.add_argument("--plan-for-pes", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--json-errors", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--loai-mau", choices=("fill", "run"), default="fill")
    parser.add_argument("--width-mm", type=positive_number, help="Bề rộng phần artwork muốn thêu")
    parser.add_argument("--khung-mm", dest="field_mm", type=dimensions, default=(100.0, 100.0),
                        help="Kích thước mm của khung đo lưới, ví dụ 100x100")
    parser.add_argument("--model", type=Path, default=ROOT / "models" / "loai-mui.json.gz")
    parser.add_argument("--colors", type=int, choices=range(1, 13), help="Số màu, mặc định tự ước lượng")
    parser.add_argument("--stitch", choices=("auto", "RUN", "SATIN", "TATAMI"), default="auto",
                        help="Loại mũi toàn mẫu, mặc định AI chọn theo vùng")
    parser.add_argument("--fill-angle", type=fill_angle, help="Hướng mũi phủ cố định, tính bằng độ")
    parser.add_argument("--fabric", choices=tuple(FABRIC_SEAM_OVERLAP_MM), default=None,
                        help="Loại vải chuẩn V2 khi xuất PES (Cotton, Pique, Jersey, Denim, Fleece, Terry)")
    parser.add_argument("--seam-overlap-mm", type=seam_overlap, default=None,
                        help="Độ chồng mép tiếp giáp (0.0..1.5 mm), mặc định theo loại vải hoặc 0.45 mm")
    parser.add_argument("--background", default="auto", help="auto, keep hoặc #RRGGBB")
    parser.add_argument("--min-area-mm2", type=positive_number, default=0.24)
    parser.add_argument("--window-title", help="Biểu thức nhận diện tiêu đề cửa sổ tùy bản cài")
    parser.add_argument("--mau-hien-tai", dest="current_thread", action="store_true",
                        help="Dùng màu chỉ hiện tại của phần mềm để thử hoặc vẽ một màu")
    parser.add_argument("--wilcom-angle-only", action="store_true",
                        help="Wilcom nhảy thẳng tới đặt góc sau khi kết thúc lỗ, bỏ bước điểm vào/ra")
    args = parser.parse_args()

    if args.plan_for_pes and not args.plan:
        parser.error("--plan-for-pes cần --plan.")
    if args.seam_overlap_mm is None:
        args.seam_overlap_mm = FABRIC_SEAM_OVERLAP_MM[args.fabric] if args.fabric else 0.45

    if args.source_preview:
        if args.image is None:
            parser.error("Cần đường dẫn ảnh để xem ảnh gốc.")
    elif args.app is None:
        parser.error("the following arguments are required: --app")
    if sys.platform != "win32" and not (args.plan or args.source_preview or args.export_pes):
        parser.error("Vẽ và thiết lập công cụ cần Windows. Trên Mac, dùng --plan hoặc --export-pes.")
    if args.wilcom_angle_only and args.app != "wilcom":
        parser.error("--wilcom-angle-only dùng cho Wilcom.")
    if args.fill_angle is not None and args.app == "pe-design" and not (args.plan or args.export_pes):
        parser.error("PE-DESIGN hiện áp dụng hướng mũi trong chế độ xem trước. Hướng thật dùng thiết lập của PE-DESIGN.")
    if args.export_pes is not None and args.export_pes.suffix.lower() != ".pes":
        parser.error("--export-pes cần đường dẫn có đuôi .pes.")
    setup = args.cai_dat or args.gan_mau
    if setup and (args.image or args.width_mm):
        parser.error("Thiết lập chạy riêng. Bỏ đường dẫn ảnh và --width-mm.")
    if not (setup or args.source_preview) and (args.image is None or args.width_mm is None or args.width_mm > 400):
        parser.error("Cần ảnh và --width-mm lớn hơn 0, tối đa 400.")

    try:
        if args.source_preview:
            print(json.dumps(source_preview(args.image)))
        elif args.cai_dat:
            calibrate(args.app, args.window_title)
        elif args.gan_mau:
            bind_color(args.app, args.window_title, args.gan_mau, args.loai_mau)
        else:
            try:
                model = load_model(args.model)
            except (EOFError, OSError, ValueError, KeyError) as error:
                raise ArtworkError("model_unavailable", str(error)) from error
            shapes, plan = create_shapes(args, model)
            if args.plan:
                print(json.dumps(plan_as_dict(shapes, plan), ensure_ascii=False, indent=2))
            elif args.export_pes:
                try:
                    from pes_export import FABRIC_PRESETS, export_pes, inspect_pes
                except ModuleNotFoundError as error:
                    if error.name == "pes_export":
                        raise ArtworkError(
                            "pes_export_unavailable",
                            "Thiếu pes_export.py. Đồng bộ runner từ mã nguồn hoặc giải nén ZIP WinForms mới.",
                        ) from error
                    if error.name == "pyembroidery":
                        raise ArtworkError(
                            "pes_export_unavailable",
                            "Thiếu pyembroidery. Dùng ZIP WinForms mới hoặc cài pyembroidery==1.5.1 vào Python đang chạy.",
                        ) from error
                    raise
                profile = FABRIC_PRESETS[args.fabric or "Cotton"]
                export_pes(shapes, args.export_pes, fabric_profile=profile)
                summary = {k: v for k, v in inspect_pes(args.export_pes).items() if k != "segments"}
                print(json.dumps({"plan": plan, "pes": summary}, ensure_ascii=False, indent=2))
            else:
                run_drawing(args, shapes, plan)
    except (AutomationError, EOFError, OSError, ValueError, KeyError, cv2.error, ParseError, re.error) as error:
        if args.json_errors:
            code = error.code if isinstance(error, ArtworkError) else "analysis_failed"
            parameters = error.parameters if isinstance(error, ArtworkError) else {}
            print(json.dumps({"code": code, "parameters": parameters}, ensure_ascii=False))
        parser.exit(1, f"Lỗi: {error}\n")


if __name__ == "__main__":
    main()
