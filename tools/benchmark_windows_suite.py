"""Windows-ready A/B PES Export & Phase-D Simulation Gap Benchmark Harness."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import tracemalloc
from types import SimpleNamespace

import cv2
import numpy as np
import pyembroidery

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from artwork_import import ARTWORK_EXTENSIONS, decode_pixels
from image_quality_gate import assess_image, load_quality_gate
from image_simplifier import simplify_image
from native_shapes import create_shapes
from pes_export import FABRIC_PRESETS, PHASE_COVER, PHASE_UNDERLAY, export_pes, inspect_pes
from stitch_engine import load_model, visible_pixels


PX_PER_MM = 16.0
THREAD_DIAM_MM = 0.40
EDGE_INSET_MM = 0.40
MIN_GAP_AREA_MM2 = 0.10
MIN_GAP_CORE_WIDTH_MM = 0.28


def _collect_inputs(inputs, limit=None):
    buckets = []
    for raw in inputs:
        p = Path(raw)
        bucket = []
        if p.is_file() and p.suffix.lower() in ARTWORK_EXTENSIONS:
            bucket.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in ARTWORK_EXTENSIONS:
                    bucket.append(child)
        if bucket:
            buckets.append(bucket)
    # Round-robin across input folders/paths so --limit samples evenly across PNG/JPG/SVG dirs
    files = []
    idx = 0
    while True:
        added = False
        for bucket in buckets:
            if idx < len(bucket):
                files.append(bucket[idx])
                added = True
                if limit is not None and limit > 0 and len(files) >= limit:
                    return files
        if not added:
            break
        idx += 1
    return files


def _load_suite_cases(suite_path: Path, default_width_mm: float, default_fabric: str):
    data = json.loads(Path(suite_path).read_text(encoding="utf-8"))
    cases = []
    base = Path(suite_path).parent
    for entry in data.get("cases", []):
        raw_p = Path(entry["path"])
        p = raw_p if raw_p.is_absolute() else (ROOT / raw_p if (ROOT / raw_p).exists() else base / raw_p)
        ref_raw = entry.get("reference_path")
        ref_p = None
        if ref_raw:
            rr = Path(ref_raw)
            ref_p = rr if rr.is_absolute() else (ROOT / rr if (ROOT / rr).exists() else base / rr)
        cases.append({
            "id": entry.get("id", p.stem),
            "path": p,
            "reference_path": ref_p,
            "category": entry.get("category", "general"),
            "width_mm": float(entry.get("width_mm", default_width_mm)),
            "fabric": entry.get("fabric", default_fabric),
            "expected_qg": entry.get("expected_qg"),
        })
    return cases


def _count_underlay_to_cover_trims(pes_path: Path, phase_trace: list) -> int:
    """Count TRIM commands occurring strictly on an immediate UNDERLAY -> COVER transition within the same block."""
    if not phase_trace:
        return 0
    pattern = pyembroidery.read(str(pes_path))
    stitch_idx = 0
    current_block = None
    prev_phase = None
    pending_trims = 0
    u2c_trims = 0

    for _, _, cmd_raw in pattern.stitches:
        cmd = cmd_raw & pyembroidery.COMMAND_MASK
        if cmd == pyembroidery.TRIM:
            if current_block is not None and prev_phase == PHASE_UNDERLAY:
                pending_trims += 1
        elif cmd in (pyembroidery.COLOR_CHANGE, pyembroidery.NEEDLE_SET, pyembroidery.STOP):
            pending_trims = 0
            prev_phase = None
        elif cmd == pyembroidery.STITCH:
            if stitch_idx < len(phase_trace):
                blk, _, _, phase = phase_trace[stitch_idx]
                if blk != current_block:
                    current_block = blk
                    prev_phase = None
                    pending_trims = 0
                if prev_phase == PHASE_UNDERLAY and phase == PHASE_COVER:
                    u2c_trims += pending_trims
                prev_phase = phase
                pending_trims = 0
            stitch_idx += 1
    return u2c_trims


def compute_interior_mask(src_mask: np.ndarray, edge_inset_mm: float = EDGE_INSET_MM, px_per_mm: float = PX_PER_MM):
    """Erode foreground mask by edge_inset_mm with explicit 0-padding so outer image borders count as edges."""
    padded = np.pad(src_mask.astype(np.uint8), 1, mode="constant", constant_values=0)
    dist_src = cv2.distanceTransform(padded, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)[1:-1, 1:-1]
    return dist_src >= (edge_inset_mm * px_per_mm)


def _measure_simulation_gaps(source_path: Path, width_mm: float, pes_info: dict):
    """Measure Phase-D simulation gaps (0.40 mm thread at 16 px/mm, >=0.40 mm inset, >=0.10 mm^2, >=0.28 mm core)."""
    bgra = decode_pixels(source_path, width_mm=width_mm)
    vis = visible_pixels(bgra, "auto")
    if not vis.any():
        return 0, 0.0, 0.0, 0.0
    x, y, bw, bh = cv2.boundingRect(vis.astype(np.uint8))
    vis_crop = vis[y:y + bh, x:x + bw]
    src_h_mm = width_mm * (bh / max(1, bw))

    w_px = max(8, round(width_mm * PX_PER_MM))
    h_px = max(8, round(src_h_mm * PX_PER_MM))
    src_mask = cv2.resize(vis_crop.astype(np.uint8), (w_px, h_px), interpolation=cv2.INTER_NEAREST) > 0

    interior = compute_interior_mask(src_mask, EDGE_INSET_MM, PX_PER_MM)

    # Render PES stitch segments onto canvas aligned by bounding box centers
    min_x, min_y, max_x, max_y = pes_info["bounds_mm"]
    pes_w_mm = max_x - min_x
    pes_h_mm = max_y - min_y
    pad_px = round(2.0 * PX_PER_MM)
    cw = max(w_px, round(pes_w_mm * PX_PER_MM)) + 2 * pad_px
    ch = max(h_px, round(pes_h_mm * PX_PER_MM)) + 2 * pad_px

    src_canvas = np.zeros((ch, cw), dtype=np.uint8)
    int_canvas = np.zeros((ch, cw), dtype=np.uint8)
    sx0 = (cw - w_px) // 2
    sy0 = (ch - h_px) // 2
    src_canvas[sy0:sy0 + h_px, sx0:sx0 + w_px] = src_mask.astype(np.uint8)
    int_canvas[sy0:sy0 + h_px, sx0:sx0 + w_px] = interior.astype(np.uint8)

    pes_canvas = np.zeros((ch, cw), dtype=np.uint8)
    off_x = (cw - pes_w_mm * PX_PER_MM) / 2.0 - min_x * PX_PER_MM
    off_y = (ch - pes_h_mm * PX_PER_MM) / 2.0 - min_y * PX_PER_MM
    thickness = max(1, round(THREAD_DIAM_MM * PX_PER_MM))
    for _, (x0, y0), (x1, y1) in pes_info["segments"]:
        p0 = (round(x0 * PX_PER_MM + off_x), round(y0 * PX_PER_MM + off_y))
        p1 = (round(x1 * PX_PER_MM + off_x), round(y1 * PX_PER_MM + off_y))
        cv2.line(pes_canvas, p0, p1, 1, thickness)

    src_bool = src_canvas > 0
    pes_bool = pes_canvas > 0
    union = int(np.count_nonzero(src_bool | pes_bool))
    iou = float(np.count_nonzero(src_bool & pes_bool) / union) if union > 0 else 0.0

    uncovered = ((int_canvas > 0) & (~pes_bool)).astype(np.uint8)
    n_cc, comp, stats, _ = cv2.connectedComponentsWithStats(uncovered, connectivity=8)
    gap_areas = []
    for lbl in range(1, n_cc):
        area_mm2 = float(stats[lbl, cv2.CC_STAT_AREA]) / (PX_PER_MM ** 2)
        if area_mm2 < MIN_GAP_AREA_MM2:
            continue
        gx, gy, gw, gh, _ = stats[lbl]
        sub = (comp[gy:gy + gh, gx:gx + gw] == lbl).astype(np.uint8)
        d_sub = cv2.distanceTransform(np.pad(sub, 1), cv2.DIST_L2, 3)[1:-1, 1:-1]
        core_w_mm = 2.0 * float(d_sub.max()) / PX_PER_MM
        if core_w_mm >= MIN_GAP_CORE_WIDTH_MM:
            gap_areas.append(area_mm2)

    gap_count = len(gap_areas)
    max_gap = max(gap_areas, default=0.0)
    total_gap = sum(gap_areas)
    return gap_count, round(max_gap, 3), round(total_gap, 3), round(iou, 4)


def run_single_sample(
    artwork_path: Path,
    model,
    *,
    case_id: str | None = None,
    reference_path: Path | None = None,
    category: str = "general",
    width_mm: float = 80.0,
    fabric: str = "Cotton",
    simplify: bool = False,
    simplify_mode: str = "none",
    quality_model=None,
):
    if simplify and simplify_mode == "none":
        simplify_mode = "auto"
    profile = FABRIC_PRESETS[fabric]
    tracemalloc.start()
    t0 = time.perf_counter()
    qg_status = None
    qg_rec = None
    applied_preprocess = "none"
    try:
        gate = assess_image(artwork_path, width_mm=width_mm, model=quality_model)
        qg_status = gate["status"]
        qg_rec = gate["recommended_mode"]

        with TemporaryDirectory(prefix="mau-theu-bench-") as td:
            td_path = Path(td)
            run_input = artwork_path
            if simplify_mode != "none" and artwork_path.suffix.lower() != ".svg":
                simp_path = td_path / f"{artwork_path.stem}.simplified.png"
                s_res = simplify_image(
                    artwork_path,
                    simp_path,
                    mode=simplify_mode,
                    width_mm=width_mm,
                    quality_model=quality_model,
                )
                applied_preprocess = s_res["mode"]
                if s_res.get("applied", True) and simp_path.is_file():
                    run_input = simp_path

            pes_out = td_path / f"{artwork_path.stem}.pes"
            args = SimpleNamespace(
                image=run_input,
                app="pe-design",
                width_mm=width_mm,
                field_mm=(100.0, 100.0),
                colors=None,
                stitch="auto",
                fill_angle=None,
                background="auto",
                min_area_mm2=0.24,
                plan=False,
                plan_for_pes=True,
                export_pes=pes_out,
                seam_overlap_mm=profile.seam_overlap_mm,
                fabric=fabric,
            )
            shapes, plan = create_shapes(args, model)
            trace = []
            export_pes(shapes, pes_out, fabric_profile=profile, phase_trace=trace)
            pes_info = inspect_pes(pes_out)
            u2c_trims = _count_underlay_to_cover_trims(pes_out, trace)
            sil_ref = reference_path if reference_path is not None else artwork_path
            gap_count, max_gap_mm2, total_gap_mm2, iou = _measure_simulation_gaps(sil_ref, width_mm, pes_info)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            _, peak_bytes = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            raw_colors = plan.get("colors")
            color_count = (
                int(raw_colors)
                if isinstance(raw_colors, int)
                else (len(raw_colors) if raw_colors is not None else len(pes_info["threads"]))
            )
            raw_regions = plan.get("regions")
            region_count = (
                int(raw_regions)
                if isinstance(raw_regions, int)
                else (len(raw_regions) if raw_regions is not None else len(shapes))
            )

            return {
                "id": case_id or artwork_path.stem,
                "category": category,
                "file": artwork_path.name,
                "path": str(artwork_path),
                "target_width_mm": width_mm,
                "fabric": fabric,
                "qg_status": qg_status,
                "qg_recommended_mode": qg_rec,
                "applied_preprocess": applied_preprocess,
                "export_ok": True,
                "error": None,
                "stitches": int(pes_info["stitches"]),
                "trims": int(pes_info["trims"]),
                "underlay_to_cover_trims": int(u2c_trims),
                "jumps": int(pes_info["jumps"]),
                "zero_len_stitches": int(pes_info["zero_len_stitches"]),
                "max_stitch_mm": float(pes_info["max_stitch_mm"]),
                "width_mm": float(pes_info["width_mm"]),
                "height_mm": float(pes_info["height_mm"]),
                "color_count": color_count,
                "region_count": region_count,
                "gap_count": int(gap_count),
                "max_gap_mm2": float(max_gap_mm2),
                "total_gap_mm2": float(total_gap_mm2),
                "silhouette_iou": float(iou),
                "latency_ms": round(elapsed_ms, 2),
                "peak_ram_mb": round(peak_bytes / (1024 * 1024), 2),
            }
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        return {
            "id": case_id or artwork_path.stem,
            "category": category,
            "file": artwork_path.name,
            "path": str(artwork_path),
            "target_width_mm": width_mm,
            "fabric": fabric,
            "qg_status": qg_status,
            "qg_recommended_mode": qg_rec,
            "applied_preprocess": applied_preprocess,
            "export_ok": False,
            "error": str(exc),
            "stitches": 0,
            "trims": 0,
            "underlay_to_cover_trims": 0,
            "jumps": 0,
            "zero_len_stitches": 0,
            "max_stitch_mm": 0.0,
            "width_mm": 0.0,
            "height_mm": 0.0,
            "color_count": 0,
            "region_count": 0,
            "gap_count": 0,
            "max_gap_mm2": 0.0,
            "total_gap_mm2": 0.0,
            "silhouette_iou": 0.0,
            "latency_ms": round(elapsed_ms, 2),
            "peak_ram_mb": round(peak_bytes / (1024 * 1024), 2),
        }


def _aggregate(rows):
    total = len(rows)
    ok_rows = [r for r in rows if r["export_ok"]]
    n_ok = len(ok_rows)
    with_gaps = sum(1 for r in ok_rows if r["gap_count"] > 0)
    return {
        "total": total,
        "export_ok": n_ok,
        "blocked": total - n_ok,
        "samples_with_gaps": with_gaps,
        "total_gaps": sum(r["gap_count"] for r in ok_rows),
        "worst_gap_mm2": max((r["max_gap_mm2"] for r in ok_rows), default=0.0),
        "avg_trims": round(sum(r["trims"] for r in ok_rows) / max(1, n_ok), 2),
        "total_u2c_trims": sum(r["underlay_to_cover_trims"] for r in ok_rows),
        "max_stitch_mm": max((r["max_stitch_mm"] for r in ok_rows), default=0.0),
        "zero_len_stitches": sum(r["zero_len_stitches"] for r in ok_rows),
        "median_iou": round(float(np.median([r["silhouette_iou"] for r in ok_rows])), 4) if ok_rows else 0.0,
        "avg_latency_ms": round(sum(r["latency_ms"] for r in rows) / max(1, total), 2),
        "max_peak_ram_mb": max((r["peak_ram_mb"] for r in rows), default=0.0),
    }


def _ab_deltas(rows_a, rows_b):
    common_a = [ra for ra, rb in zip(rows_a, rows_b) if ra["export_ok"] and rb["export_ok"]]
    common_b = [rb for ra, rb in zip(rows_a, rows_b) if ra["export_ok"] and rb["export_ok"]]
    improved = []
    regressed = []
    unchanged = []
    for ra, rb in zip(rows_a, rows_b):
        key = ra["id"]
        if not ra["export_ok"] and rb["export_ok"]:
            improved.append(f"{key} (unblocked)")
        elif ra["export_ok"] and not rb["export_ok"]:
            regressed.append(f"{key} (blocked)")
        elif ra["export_ok"] and rb["export_ok"]:
            if rb["gap_count"] < ra["gap_count"] or (rb["gap_count"] == ra["gap_count"] and rb["trims"] < ra["trims"]):
                improved.append(key)
            elif rb["gap_count"] > ra["gap_count"] or rb["silhouette_iou"] < ra["silhouette_iou"] - 0.015:
                regressed.append(key)
            else:
                unchanged.append(key)
    return {
        "common_ok_count": len(common_a),
        "common_a": _aggregate(common_a) if common_a else None,
        "common_b": _aggregate(common_b) if common_b else None,
        "improved": improved,
        "regressed": regressed,
        "unchanged": unchanged,
        "blocked_a": [r["id"] for r in rows_a if not r["export_ok"]],
        "blocked_b": [r["id"] for r in rows_b if not r["export_ok"]],
    }


def run_benchmark(
    inputs=None,
    *,
    suite_path: Path | None = None,
    model_a_path: Path,
    model_b_path: Path | None = None,
    simplify_b: bool = False,
    simplify_mode_b: str = "none",
    quality_model_path: Path | None = None,
    width_mm: float = 80.0,
    fabric: str = "Cotton",
    limit: int | None = None,
    out_md: Path | None = None,
    out_json: Path | None = None,
):
    if simplify_b and simplify_mode_b == "none":
        simplify_mode_b = "auto"

    if suite_path is not None:
        cases = _load_suite_cases(suite_path, width_mm, fabric)
        if limit is not None and limit > 0:
            cases = cases[:limit]
    else:
        artworks = _collect_inputs(inputs or (), limit=limit)
        cases = [
            {"id": p.stem, "path": p, "category": p.parent.name, "width_mm": width_mm, "fabric": fabric}
            for p in artworks
        ]
    if not cases:
        raise ValueError("No supported artwork files found for benchmark.")

    qg_model = None
    if quality_model_path is None:
        default_qg = ROOT / "corpus_internal" / "quality-gate-internal.json.gz"
        if default_qg.is_file():
            quality_model_path = default_qg
    if quality_model_path is not None and Path(quality_model_path).is_file():
        qg_model = load_quality_gate(quality_model_path)

    model_a = load_model(Path(model_a_path))
    rows_a = [
        run_single_sample(
            c["path"],
            model_a,
            case_id=c["id"],
            reference_path=c.get("reference_path"),
            category=c["category"],
            width_mm=c["width_mm"],
            fabric=c["fabric"],
            simplify_mode="none",
            quality_model=qg_model,
        )
        for c in cases
    ]
    agg_a = _aggregate(rows_a)

    ab_mode = model_b_path is not None or simplify_mode_b != "none"
    rows_b = []
    agg_b = None
    ab_deltas = None
    if ab_mode:
        model_b = load_model(Path(model_b_path)) if model_b_path is not None else model_a
        rows_b = [
            run_single_sample(
                c["path"],
                model_b,
                case_id=c["id"],
                reference_path=c.get("reference_path"),
                category=c["category"],
                width_mm=c["width_mm"],
                fabric=c["fabric"],
                simplify_mode=simplify_mode_b,
                quality_model=qg_model,
            )
            for c in cases
        ]
        agg_b = _aggregate(rows_b)
        ab_deltas = _ab_deltas(rows_a, rows_b)

    report = {
        "schema_version": 2,
        "suite": str(suite_path) if suite_path else None,
        "width_mm": width_mm,
        "fabric": fabric,
        "model_a": str(model_a_path),
        "model_b": str(model_b_path) if model_b_path else (str(model_a_path) if ab_mode else None),
        "simplify_mode_b": simplify_mode_b,
        "quality_model": str(quality_model_path) if quality_model_path else None,
        "summary_a": agg_a,
        "summary_b": agg_b,
        "summary_common_ok": ab_deltas,
        "results_a": rows_a,
        "results_b": rows_b,
    }

    md_lines = [
        "# Báo cáo Benchmark Phân tích Ảnh & Xuất PES (`benchmark_windows_suite.py`)",
        "",
        f"- **Số mẫu kiểm thử:** `{len(cases)}` · **Suite:** `{suite_path or 'inputs'}` · **Quality Gate:** `{quality_model_path or 'rule-fallback'}`",
        f"- **Model A:** `{model_a_path}`",
    ]
    if ab_mode:
        md_lines.append(f"- **Model B:** `{report['model_b']}` (`simplify_mode_b={simplify_mode_b}`)")
        md_lines.extend([
            "",
            "## Tổng hợp So sánh A vs B (Tất cả mẫu & Mẫu cùng xuất được)",
            "",
            "| Chỉ số | Bản A (All) | Bản B (All) | Bản A (Common OK) | Bản B (Common OK) |",
            "|---|---:|---:|---:|---:|",
        ])
        ca = ab_deltas["common_a"] or agg_a
        cb = ab_deltas["common_b"] or agg_b
        md_lines.extend([
            f"| Xuất PES thành công | {agg_a['export_ok']}/{agg_a['total']} | {agg_b['export_ok']}/{agg_b['total']} | {ab_deltas['common_ok_count']} | {ab_deltas['common_ok_count']} |",
            f"| Số mẫu bị chặn | {agg_a['blocked']} | {agg_b['blocked']} | 0 | 0 |",
            f"| Số mẫu còn khe mô phỏng | {agg_a['samples_with_gaps']} | {agg_b['samples_with_gaps']} | {ca['samples_with_gaps']} | {cb['samples_with_gaps']} |",
            f"| Tổng số khe mô phỏng | {agg_a['total_gaps']} | {agg_b['total_gaps']} | {ca['total_gaps']} | {cb['total_gaps']} |",
            f"| Khe lớn nhất (mm²) | {agg_a['worst_gap_mm2']} | {agg_b['worst_gap_mm2']} | {ca['worst_gap_mm2']} | {cb['worst_gap_mm2']} |",
            f"| TRIM Underlay→Cover | {agg_a['total_u2c_trims']} | {agg_b['total_u2c_trims']} | {ca['total_u2c_trims']} | {cb['total_u2c_trims']} |",
            f"| Cắt chỉ TB / mẫu | {agg_a['avg_trims']} | {agg_b['avg_trims']} | {ca['avg_trims']} | {cb['avg_trims']} |",
            f"| Mũi dài nhất (mm) | {agg_a['max_stitch_mm']} | {agg_b['max_stitch_mm']} | {ca['max_stitch_mm']} | {cb['max_stitch_mm']} |",
            f"| IoU hình bóng trung vị | {agg_a['median_iou']} | {agg_b['median_iou']} | {ca['median_iou']} | {cb['median_iou']} |",
            f"| Thời gian xử lý TB (ms) | {agg_a['avg_latency_ms']} | {agg_b['avg_latency_ms']} | {ca['avg_latency_ms']} | {cb['avg_latency_ms']} |",
            "",
            f"- **Cải thiện ({len(ab_deltas['improved'])}):** {', '.join(ab_deltas['improved']) or 'Không có'}",
            f"- **Thoái lui ({len(ab_deltas['regressed'])}):** {', '.join(ab_deltas['regressed']) or 'Không có'}",
            f"- **Không đổi ({len(ab_deltas['unchanged'])}):** {', '.join(ab_deltas['unchanged']) or 'Không có'}",
            "",
            "## Chi tiết từng mẫu (A vs B)",
            "",
            "| Mẫu | Khổ | QG Status | B Preprocess | A OK | B OK | A Khe (max) | B Khe (max) | A TRIM | B TRIM | A IoU | B IoU |",
            "|---|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|",
        ])
        for ra, rb in zip(rows_a, rows_b):
            md_lines.append(
                f"| `{ra['file']}` | {ra['target_width_mm']} | {ra['qg_status']} | {rb['applied_preprocess']} | "
                f"{'OK' if ra['export_ok'] else 'BLOCK'} | {'OK' if rb['export_ok'] else 'BLOCK'} | "
                f"{ra['gap_count']} ({ra['max_gap_mm2']}) | {rb['gap_count']} ({rb['max_gap_mm2']}) | "
                f"{ra['trims']} | {rb['trims']} | "
                f"{ra['silhouette_iou']:.3f} | {rb['silhouette_iou']:.3f} |"
            )
    else:
        md_lines.extend([
            "",
            "## Tổng hợp Baseline",
            "",
            "| Chỉ số | Giá trị |",
            "|---|---:|",
            f"| Xuất PES thành công | {agg_a['export_ok']}/{agg_a['total']} |",
            f"| Số mẫu bị chặn | {agg_a['blocked']} |",
            f"| Số mẫu còn khe mô phỏng | {agg_a['samples_with_gaps']} |",
            f"| Tổng số khe mô phỏng | {agg_a['total_gaps']} |",
            f"| Khe lớn nhất (mm²) | {agg_a['worst_gap_mm2']} |",
            f"| TRIM Underlay→Cover | {agg_a['total_u2c_trims']} |",
            f"| Cắt chỉ TB / mẫu | {agg_a['avg_trims']} |",
            f"| Mũi dài nhất (mm) | {agg_a['max_stitch_mm']} |",
            f"| IoU hình bóng trung vị | {agg_a['median_iou']} |",
            f"| Thời gian xử lý TB (ms) | {agg_a['avg_latency_ms']} |",
            f"| Peak traced RAM (MB) | {agg_a['max_peak_ram_mb']} |",
            "",
            "## Chi tiết từng mẫu",
            "",
            "| Mẫu | Khổ | Vải | QG Status | Trạng thái | Vùng | Màu | Số mũi | TRIM (U2C) | Khe (max mm²) | IoU | Thời gian (ms) |",
            "|---|---:|---|---|---|---|---:|---:|---:|---:|---:|---:|",
        ])
        for ra in rows_a:
            status = "OK" if ra["export_ok"] else f"BLOCK: {ra['error']}"
            md_lines.append(
                f"| `{ra['file']}` | {ra['target_width_mm']} | {ra['fabric']} | {ra['qg_status']} | {status} | "
                f"{ra['region_count']} | {ra['color_count']} | {ra['stitches']} | "
                f"{ra['trims']} ({ra['underlay_to_cover_trims']}) | {ra['gap_count']} ({ra['max_gap_mm2']}) | "
                f"{ra['silhouette_iou']:.3f} | {ra['latency_ms']:.1f} |"
            )

    md_text = "\n".join(md_lines) + "\n"
    if out_json is not None:
        out_json = Path(out_json)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if out_md is not None:
        out_md = Path(out_md)
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(md_text, encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-a", type=Path, default=ROOT / "models" / "loai-mui.json.gz")
    parser.add_argument("--model-b", type=Path, default=None)
    parser.add_argument("--simplify-b", action="store_true", help="Enable Quality-Gate auto preprocessing for branch B")
    parser.add_argument("--simplify-mode-b", choices=("none", "auto", "flat_simplify"), default="none")
    parser.add_argument("--quality-model", type=Path, default=None)
    parser.add_argument("--suite", type=Path, default=None, help="Fixed JSON suite with per-sample width_mm and fabric")
    parser.add_argument("--inputs", nargs="+", default=None)
    parser.add_argument("--width-mm", type=float, default=80.0)
    parser.add_argument("--fabric", choices=tuple(FABRIC_PRESETS), default="Cotton")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--allow-zero-ok", action="store_true")
    parser.add_argument("--out-md", type=Path, default=None)
    parser.add_argument("--out-json", type=Path, default=None)
    args = parser.parse_args()

    if not args.suite and not args.inputs:
        parser.error("Provide --suite or --inputs.")

    report = run_benchmark(
        args.inputs,
        suite_path=args.suite,
        model_a_path=args.model_a,
        model_b_path=args.model_b,
        simplify_b=args.simplify_b,
        simplify_mode_b=args.simplify_mode_b,
        quality_model_path=args.quality_model,
        width_mm=args.width_mm,
        fabric=args.fabric,
        limit=args.limit,
        out_md=args.out_md,
        out_json=args.out_json,
    )
    print(json.dumps({
        "summary_a": report["summary_a"],
        "summary_b": report["summary_b"],
        "summary_common_ok": report["summary_common_ok"],
    }, ensure_ascii=False, indent=2))
    if not args.allow_zero_ok:
        if report["summary_a"]["export_ok"] == 0:
            raise SystemExit(2)
        if report["summary_b"] is not None and report["summary_b"]["export_ok"] == 0:
            raise SystemExit(2)


if __name__ == "__main__":
    main()
