"""Offline CPU 1-Click Image Simplifier (Flat Logo & Portrait -> Embroidery-ready artwork)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import time

import cv2
import numpy as np

from artwork_import import decode_pixels
from image_quality_gate import OPAQUE_ALPHA, assess_image


SIMPLIFY_MODES = ("auto", "flat_simplify", "portrait_line", "portrait_poster")


def _load_bgra(input_path_or_bgra, *, width_mm=80.0, max_side=1000):
    if isinstance(input_path_or_bgra, (str, Path)):
        bgra = decode_pixels(Path(input_path_or_bgra), width_mm=width_mm, raster_max_side=max_side)
    else:
        arr = np.asarray(input_path_or_bgra)
        if arr.ndim == 2:
            bgra = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGRA)
        elif arr.ndim == 3 and arr.shape[2] == 3:
            alpha = np.full(arr.shape[:2] + (1,), 255, dtype=np.uint8)
            bgra = np.concatenate((arr, alpha), axis=2)
        elif arr.ndim == 3 and arr.shape[2] == 4:
            bgra = arr.copy()
        else:
            raise ValueError("Expected BGRA, BGR, or grayscale array.")
        if max(bgra.shape[:2]) > max_side:
            scale = max_side / max(bgra.shape[:2])
            size = (max(1, round(bgra.shape[1] * scale)), max(1, round(bgra.shape[0] * scale)))
            bgra = cv2.resize(bgra, size, interpolation=cv2.INTER_AREA)
    return bgra.astype(np.uint8, copy=False)


def _u2net_foreground(bgr, u2net_onnx):
    """Run optional U2-Netp ONNX (Apache-2.0) via onnxruntime or cv2.dnn."""
    h, w = bgr.shape[:2]
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    inp = cv2.resize(rgb, (320, 320), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    blob = np.transpose((inp - mean) / std, (2, 0, 1))[None, ...]

    pred = None
    try:
        import onnxruntime as ort  # type: ignore

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        sess = ort.InferenceSession(str(u2net_onnx), sess_options=opts, providers=["CPUExecutionProvider"])
        inp_name = sess.get_inputs()[0].name
        pred = sess.run(None, {inp_name: blob})[0]
    except Exception:
        net = cv2.dnn.readNetFromONNX(str(u2net_onnx))
        net.setInput(blob)
        pred = net.forward()

    sal = np.squeeze(pred).astype(np.float32)
    sal = (sal - sal.min()) / max(float(sal.max() - sal.min()), 1e-6)
    sal = cv2.resize(sal, (w, h), interpolation=cv2.INTER_LINEAR)
    return sal >= 0.50


def _remove_background(bgra, *, remove_bg=True, u2net_onnx=None):
    alpha_fg = bgra[:, :, 3] >= OPAQUE_ALPHA
    if not remove_bg:
        return alpha_fg
    transparent_ratio = 1.0 - float(np.mean(alpha_fg))
    if transparent_ratio >= 0.05:
        return alpha_fg

    bgr = bgra[:, :, :3]
    if u2net_onnx is not None and Path(u2net_onnx).is_file():
        try:
            fg = _u2net_foreground(bgr, u2net_onnx)
            if 0.02 <= float(np.mean(fg)) <= 0.96:
                return fg
        except Exception:
            pass

    # Smart border CIELAB flood-fill preserving interior holes.
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    edge = np.vstack((lab[0], lab[-1], lab[:, 0], lab[:, -1]))
    base = np.median(edge, axis=0)
    dist = np.linalg.norm(lab - base, axis=2)
    edge_dist = np.linalg.norm(edge - base, axis=1)
    tol = float(max(12.0, min(28.0, np.percentile(edge_dist, 75) + 8.0)))
    if float(np.mean(edge_dist <= tol)) >= 0.55:
        _, comp = cv2.connectedComponents((dist <= tol).astype(np.uint8), connectivity=4)
        edge_ids = np.unique(np.concatenate((comp[0], comp[-1], comp[:, 0], comp[:, -1])))
        bg = np.isin(comp, edge_ids[edge_ids != 0])
        fg = ~bg
        if 0.01 <= float(np.mean(fg)) <= 0.98:
            # Clean 1-px soft fringe if bright background
            if float(base[0]) >= 200.0:
                fringe = fg & (dist <= tol + 6.0)
                dil_bg = cv2.dilate(bg.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
                fg = fg & ~(fringe & dil_bg)
            if fg.any():
                return fg
    return alpha_fg


def _count_quantized_regions(bgr, fg_mask, width_mm, *, color_budget=10, micro_mm2=0.5):
    if not fg_mask.any():
        return 0, 0
    _, _, art_w, _ = cv2.boundingRect(fg_mask.astype(np.uint8))
    mm_per_px = width_mm / max(1, art_w)
    min_px = micro_mm2 / max(mm_per_px ** 2, 1e-6)

    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    fg_lab = lab[fg_mask]
    rng = np.random.default_rng(42)
    idx = rng.choice(len(fg_lab), min(len(fg_lab), 5000), replace=False)
    sample = fg_lab[idx].astype(np.float32)
    distinct = np.unique(sample, axis=0)
    if len(distinct) <= color_budget:
        centers = distinct
    else:
        cv2.setRNGSeed(42)
        _, _, centers = cv2.kmeans(
            sample, color_budget, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 16, 0.4),
            1, cv2.KMEANS_PP_CENTERS,
        )
    dists = np.sum((fg_lab.astype(np.float32)[:, None, :] - centers[None, :, :]) ** 2, axis=2)
    assigned = np.argmin(dists, axis=1)
    cmap = np.full(fg_mask.shape, -1, dtype=np.int16)
    cmap[fg_mask] = assigned.astype(np.int16)

    used_colors = 0
    micro_count = 0
    for c_idx in range(len(centers)):
        cmask = (cmap == c_idx).astype(np.uint8)
        if not cmask.any():
            continue
        used_colors += 1
        _, _, stats, _ = cv2.connectedComponentsWithStats(cmask, connectivity=8)
        areas = stats[1:, cv2.CC_STAT_AREA]
        micro_count += int(np.count_nonzero(areas < min_px))
    return used_colors, micro_count


def _contrast_aware_quantize(bgr, fg_mask, target_colors):
    """Quantize foreground in CIELAB while preserving small high-contrast accents (eyes/highlights)."""
    target_colors = max(2, min(12, int(target_colors)))
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    fg_lab = lab[fg_mask].astype(np.float32)
    if not len(fg_lab):
        return np.full(fg_mask.shape, -1, dtype=np.int16), np.zeros((0, 3), dtype=np.uint8)

    distinct = np.unique(fg_lab, axis=0)
    if len(distinct) <= target_colors:
        centers = distinct
    else:
        rng = np.random.default_rng(42)
        idx = rng.choice(len(fg_lab), min(len(fg_lab), 12000), replace=False)
        sample = fg_lab[idx]
        cv2.setRNGSeed(42)
        k_init = min(len(distinct), max(2, target_colors - 1)) if target_colors >= 4 else target_colors
        _, labels_s, centers_s = cv2.kmeans(
            sample, k_init, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 25, 0.25),
            2, cv2.KMEANS_PP_CENTERS,
        )
        # Check for high-contrast small accents swallowed by k_init centers
        if k_init < target_colors:
            errs = np.linalg.norm(fg_lab - centers_s[np.argmin(
                np.sum((fg_lab[:, None, :] - centers_s[None, :, :]) ** 2, axis=2), axis=1
            )], axis=1)
            high_err = fg_lab[errs >= 34.0]
            if len(high_err) >= 4:
                accent_center = np.median(high_err, axis=0, keepdims=True).astype(np.float32)
                centers = np.vstack((centers_s, accent_center))
            else:
                cv2.setRNGSeed(42)
                _, _, centers = cv2.kmeans(
                    sample, target_colors, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 25, 0.25),
                    2, cv2.KMEANS_PP_CENTERS,
                )
        else:
            centers = centers_s

    dists = np.sum((fg_lab[:, None, :] - centers[None, :, :]) ** 2, axis=2)
    assigned = np.argmin(dists, axis=1)
    cmap = np.full(fg_mask.shape, -1, dtype=np.int16)
    cmap[fg_mask] = assigned.astype(np.int16)

    # Represent each cluster by median actual BGR pixel and merge near-duplicate palette colors (deltaE < 8)
    palette_bgr = np.zeros((len(centers), 3), dtype=np.uint8)
    for idx_c in range(len(centers)):
        pts = bgr[cmap == idx_c]
        if len(pts):
            palette_bgr[idx_c] = np.median(pts, axis=0).astype(np.uint8)
    pal_lab = cv2.cvtColor(palette_bgr[None, :, :], cv2.COLOR_BGR2LAB)[0].astype(np.float32)
    remap = np.arange(len(centers), dtype=np.int16)
    for i in range(len(centers)):
        if remap[i] != i:
            continue
        for j in range(i + 1, len(centers)):
            if remap[j] == j and float(np.linalg.norm(pal_lab[i] - pal_lab[j])) < 8.0:
                remap[j] = i
    if not np.array_equal(remap, np.arange(len(centers), dtype=np.int16)):
        fg_idx = cmap >= 0
        cmap[fg_idx] = remap[cmap[fg_idx]]
        unique_ids = np.unique(cmap[fg_idx])
        compact_map = {int(old): new for new, old in enumerate(unique_ids)}
        new_cmap = np.full_like(cmap, -1)
        new_pal = np.zeros((len(unique_ids), 3), dtype=np.uint8)
        for old_id, new_id in compact_map.items():
            mask = cmap == old_id
            new_cmap[mask] = new_id
            new_pal[new_id] = np.median(bgr[mask], axis=0).astype(np.uint8)
        cmap, palette_bgr = new_cmap, new_pal
    return cmap, palette_bgr


def _cleanup_micro_specks(cmap, palette_bgr, fg_mask, width_mm, *, min_speck_mm2=0.5, preserve_accent_mm2=0.12):
    """Replace tiny speck regions with adjacent dominant foreground color while keeping holes & high-contrast eyes."""
    if not fg_mask.any():
        return cmap
    _, _, art_w, _ = cv2.boundingRect(fg_mask.astype(np.uint8))
    mm_per_px = width_mm / max(1, art_w)
    min_px = max(2, round(min_speck_mm2 / max(mm_per_px ** 2, 1e-6)))
    accent_px = max(2, round(preserve_accent_mm2 / max(mm_per_px ** 2, 1e-6)))

    palette_lab = cv2.cvtColor(palette_bgr[None, :, :], cv2.COLOR_BGR2LAB)[0].astype(np.float32)
    out = cmap.copy()
    kernel = np.ones((3, 3), np.uint8)

    for c_idx in range(len(palette_bgr)):
        cmask = (out == c_idx).astype(np.uint8)
        if not cmask.any():
            continue
        n_cc, comp, stats, _ = cv2.connectedComponentsWithStats(cmask, connectivity=8)
        for lbl in range(1, n_cc):
            area = int(stats[lbl, cv2.CC_STAT_AREA])
            if area >= min_px:
                continue
            x, y, bw, bh, _ = stats[lbl]
            r0, r1 = max(0, y - 1), min(out.shape[0], y + bh + 1)
            c0, c1 = max(0, x - 1), min(out.shape[1], x + bw + 1)
            patch = out[r0:r1, c0:c1]
            sub_mask = (comp[r0:r1, c0:c1] == lbl).astype(np.uint8)
            ring = (cv2.dilate(sub_mask, kernel) > 0) & (sub_mask == 0)
            nbr_vals = patch[ring]
            nbr_fg = nbr_vals[nbr_vals >= 0]
            if not len(nbr_fg):
                # Isolated outside speck (< min_px): drop cleanly
                out[r0:r1, c0:c1][sub_mask > 0] = -1
                continue
            vals, cnts = np.unique(nbr_fg, return_counts=True)
            dom = int(vals[np.argmax(cnts)])
            # Preserve compact small high-contrast features (eyes/highlights), NOT 1-px edge slivers
            box_density = area / max(1, bw * bh)
            if (
                area >= accent_px
                and min(bw, bh) >= 3
                and box_density >= 0.40
                and float(np.linalg.norm(palette_lab[c_idx] - palette_lab[dom])) >= 42.0
            ):
                continue
            out[r0:r1, c0:c1][sub_mask > 0] = dom
    return out


def _render_cmap(cmap, palette_bgr):
    h, w = cmap.shape
    out = np.zeros((h, w, 4), dtype=np.uint8)
    fg = cmap >= 0
    if fg.any():
        out[fg, :3] = palette_bgr[cmap[fg]]
        out[fg, 3] = 255
    return out


def _flat_simplify(bgra, *, target_colors=None, width_mm=80.0, min_speck_mm2=0.5, remove_bg=True, u2net_onnx=None):
    fg = _remove_background(bgra, remove_bg=remove_bg, u2net_onnx=u2net_onnx)
    bgr = bgra[:, :, :3].copy()
    h, w = bgr.shape[:2]
    if fg.any():
        bg_mask = ~fg
        if bg_mask.any():
            med = np.median(bgr[fg], axis=0).astype(np.uint8)
            bgr[bg_mask] = med
    min_side = min(h, w)
    sp = max(2, min(7, round(min_side / 48)))
    d_bil = 5 if min_side < 240 else 7
    sr = 12 if min_side < 200 else 18
    denoised = cv2.bilateralFilter(bgr, d=d_bil, sigmaColor=36, sigmaSpace=max(8, min(25, round(min_side / 12))))
    smoothed = cv2.pyrMeanShiftFiltering(denoised, sp=sp, sr=sr)
    if target_colors is None:
        from stitch_engine import estimate_colors

        probe = np.concatenate((smoothed, np.where(fg[:, :, None], np.uint8(255), np.uint8(0))), axis=2)
        target_colors = max(5, min(10, int(estimate_colors(probe))))
    cmap, palette = _contrast_aware_quantize(smoothed, fg, target_colors)
    cmap = _cleanup_micro_specks(cmap, palette, fg, width_mm, min_speck_mm2=min_speck_mm2)
    return _render_cmap(cmap, palette), fg


def _portrait_line(bgra, *, width_mm=80.0, remove_bg=True, u2net_onnx=None):
    fg = _remove_background(bgra, remove_bg=remove_bg, u2net_onnx=u2net_onnx)
    gray = cv2.cvtColor(bgra[:, :, :3], cv2.COLOR_BGR2GRAY)
    smooth = cv2.bilateralFilter(gray, d=7, sigmaColor=50, sigmaSpace=30)

    # Extended Difference of Gaussians (XDoG)
    g1 = cv2.GaussianBlur(smooth.astype(np.float32), (0, 0), sigmaX=1.0)
    g2 = cv2.GaussianBlur(smooth.astype(np.float32), (0, 0), sigmaX=2.2)
    diff = g1 - 0.96 * g2
    lines = (diff < -1.8) & fg

    # Target ~1.4 mm stroke thickness in pixels
    if fg.any():
        _, _, art_w, _ = cv2.boundingRect(fg.astype(np.uint8))
        px_per_mm = max(1.0, art_w / max(1.0, width_mm))
        k_sz = max(2, min(7, round(px_per_mm * 0.9)))
        lines = cv2.dilate(lines.astype(np.uint8), np.ones((k_sz, k_sz), np.uint8)) > 0
        lines &= fg

        min_px = max(6, round(0.6 * (px_per_mm ** 2)))
        n_cc, comp, stats, _ = cv2.connectedComponentsWithStats(lines.astype(np.uint8), connectivity=8)
        clean = np.zeros_like(lines, dtype=bool)
        for lbl in range(1, n_cc):
            if stats[lbl, cv2.CC_STAT_AREA] >= min_px:
                clean |= (comp == lbl)
        lines = clean

    out = np.zeros(bgra.shape[:2] + (4,), dtype=np.uint8)
    out[lines, :3] = (32, 32, 36)
    out[lines, 3] = 255
    return out, fg


def _portrait_poster(bgra, *, target_colors=5, width_mm=80.0, remove_bg=True, u2net_onnx=None):
    target_colors = max(4, min(7, int(target_colors)))
    fg = _remove_background(bgra, remove_bg=remove_bg, u2net_onnx=u2net_onnx)
    bgr = bgra[:, :, :3].copy()
    if fg.any() and (~fg).any():
        bgr[~fg] = np.median(bgr[fg], axis=0).astype(np.uint8)
    cartoon = cv2.bilateralFilter(bgr, d=9, sigmaColor=65, sigmaSpace=45)
    cartoon = cv2.pyrMeanShiftFiltering(cartoon, sp=11, sr=26)
    cmap, palette = _contrast_aware_quantize(cartoon, fg, target_colors)
    cmap = _cleanup_micro_specks(cmap, palette, fg, width_mm, min_speck_mm2=1.6, preserve_accent_mm2=0.15)
    return _render_cmap(cmap, palette), fg


def simplify_image(
    input_path_or_bgra,
    out_path=None,
    *,
    mode="flat_simplify",
    target_colors=None,
    width_mm=80.0,
    min_speck_mm2=0.5,
    remove_bg=True,
    u2net_onnx=None,
    use_vtracer=False,
    quality_model=None,
    quality_model_path=None,
):
    """Simplify noisy/gradient/photo artwork into embroidery-ready flat or line-art PNG/SVG."""
    if mode not in SIMPLIFY_MODES:
        raise ValueError(f"Unsupported simplify mode {mode}. Choose from {SIMPLIFY_MODES}.")
    t0 = time.perf_counter()
    bgra = _load_bgra(input_path_or_bgra, width_mm=width_mm)

    fg_before = bgra[:, :, 3] >= OPAQUE_ALPHA
    if not fg_before.any():
        fg_before = np.ones(bgra.shape[:2], dtype=bool)
    before_colors, before_micro = _count_quantized_regions(bgra[:, :, :3], fg_before, width_mm)

    gate = None
    resolved_mode = mode
    if mode == "auto":
        gate = assess_image(
            input_path_or_bgra,
            width_mm=width_mm,
            model=quality_model,
            model_path=quality_model_path,
        )
        resolved_mode = gate["recommended_mode"]
        if resolved_mode == "direct":
            written_path = None
            if out_path is not None:
                out_path = Path(out_path)
                out_path.parent.mkdir(parents=True, exist_ok=True)
                if (
                    isinstance(input_path_or_bgra, (str, Path))
                    and Path(input_path_or_bgra).is_file()
                    and Path(input_path_or_bgra).suffix.lower() == out_path.suffix.lower()
                ):
                    shutil.copy2(input_path_or_bgra, out_path)
                else:
                    if out_path.suffix.lower() != ".png":
                        out_path = out_path.with_suffix(".png")
                    if not cv2.imwrite(str(out_path), bgra):
                        raise OSError(f"Failed writing passthrough image to {out_path}")
                written_path = str(out_path)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            return {
                "mode": "direct",
                "applied": False,
                "passthrough": True,
                "quality_gate": gate,
                "out_path": written_path,
                "before_colors": int(before_colors),
                "after_colors": int(before_colors),
                "before_micro_regions": int(before_micro),
                "after_micro_regions": int(before_micro),
                "micro_region_reduction_pct": 0.0,
                "elapsed_ms": round(float(elapsed_ms), 2),
                "image": bgra if out_path is None else None,
            }

    if resolved_mode == "flat_simplify":
        simplified, fg_after = _flat_simplify(
            bgra,
            target_colors=target_colors,
            width_mm=width_mm,
            min_speck_mm2=min_speck_mm2,
            remove_bg=remove_bg,
            u2net_onnx=u2net_onnx,
        )
    elif resolved_mode == "portrait_line":
        simplified, fg_after = _portrait_line(
            bgra, width_mm=width_mm, remove_bg=remove_bg, u2net_onnx=u2net_onnx
        )
    else:
        simplified, fg_after = _portrait_poster(
            bgra,
            target_colors=5 if target_colors is None else target_colors,
            width_mm=width_mm,
            remove_bg=remove_bg,
            u2net_onnx=u2net_onnx,
        )

    after_fg = simplified[:, :, 3] >= OPAQUE_ALPHA
    if after_fg.any():
        unique_colors = np.unique(simplified[after_fg, :3], axis=0)
        after_colors = int(len(unique_colors))
        _, after_micro = _count_quantized_regions(
            simplified[:, :, :3], after_fg, width_mm, color_budget=max(1, after_colors)
        )
    else:
        after_colors = 0
        after_micro = 0

    written_path = None
    if out_path is not None:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if use_vtracer and out_path.suffix.lower() == ".svg":
            try:
                import vtracer  # type: ignore

                tmp_png = out_path.with_suffix(".tmp.png")
                cv2.imwrite(str(tmp_png), simplified)
                vtracer.convert_image_to_svg_py(str(tmp_png), str(out_path), colormode="color", hierarchical="stacked")
                tmp_png.unlink(missing_ok=True)
            except Exception:
                png_out = out_path.with_suffix(".png")
                cv2.imwrite(str(png_out), simplified)
                out_path = png_out
        else:
            if out_path.suffix.lower() != ".png":
                out_path = out_path.with_suffix(".png")
            if not cv2.imwrite(str(out_path), simplified):
                raise OSError(f"Failed writing simplified image to {out_path}")
        written_path = str(out_path)

    reduction = (
        round(100.0 * (before_micro - after_micro) / before_micro, 2)
        if before_micro > 0
        else (0.0 if after_micro == 0 else -100.0)
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "mode": resolved_mode,
        "applied": True,
        "passthrough": False,
        "quality_gate": gate,
        "out_path": written_path,
        "before_colors": int(before_colors),
        "after_colors": int(after_colors),
        "before_micro_regions": int(before_micro),
        "after_micro_regions": int(after_micro),
        "micro_region_reduction_pct": float(reduction),
        "elapsed_ms": round(float(elapsed_ms), 2),
        "image": simplified if out_path is None else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", choices=SIMPLIFY_MODES, default="flat_simplify")
    parser.add_argument("--colors", type=int, default=None)
    parser.add_argument("--width-mm", type=float, default=80.0)
    parser.add_argument("--min-speck-mm2", type=float, default=0.5)
    parser.add_argument("--keep-bg", action="store_true")
    parser.add_argument("--u2net-onnx", type=Path, default=None)
    parser.add_argument("--quality-model", type=Path, default=None)
    parser.add_argument("--vtracer", action="store_true")
    args = parser.parse_args()

    result = simplify_image(
        args.input,
        args.output,
        mode=args.mode,
        target_colors=args.colors,
        width_mm=args.width_mm,
        min_speck_mm2=args.min_speck_mm2,
        remove_bg=not args.keep_bg,
        u2net_onnx=args.u2net_onnx,
        use_vtracer=args.vtracer,
        quality_model_path=args.quality_model,
    )
    result.pop("image", None)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
