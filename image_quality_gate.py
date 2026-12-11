"""Offline CPU Embroidery-Readiness Quality Gate for raster & vector artwork."""

from __future__ import annotations

import argparse
import gzip
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
import time

import cv2
import numpy as np
from PIL import Image

from artwork_import import ARTWORK_EXTENSIONS, decode_pixels


QUALITY_CLASSES = ("READY_FLAT", "NEEDS_CLEANUP", "PORTRAIT_OR_PHOTO")
QUALITY_FEATURE_NAMES = (
    "raw_color_entropy",
    "kmeans_residual_lab",
    "micro_region_ratio",
    "laplacian_sharpness",
    "edge_continuity",
    "sub_mm_stroke_ratio",
    "skin_tone_gradient_score",
    "is_photographic",
    "resolution_px_per_mm",
    "face_detected",
)
OPAQUE_ALPHA = 245
ANALYSIS_MAX_SIDE = 192
_HAAR_CACHE = None


def _get_haar_classifier():
    global _HAAR_CACHE
    if _HAAR_CACHE is not None:
        return _HAAR_CACHE
    cascade_dir = getattr(getattr(cv2, "data", None), "haarcascades", "")
    if cascade_dir:
        cascade_path = Path(cascade_dir) / "haarcascade_frontalface_default.xml"
        if cascade_path.is_file():
            clf = cv2.CascadeClassifier(str(cascade_path))
            if not clf.empty():
                _HAAR_CACHE = clf
                return _HAAR_CACHE
    _HAAR_CACHE = False
    return _HAAR_CACHE


def _ensure_bgra(image_or_path, *, width_mm=80.0):
    if isinstance(image_or_path, (str, Path)):
        path = Path(image_or_path)
        if path.suffix.lower() not in ARTWORK_EXTENSIONS:
            raise ValueError(f"Unsupported artwork format: {path.suffix}")
        bgra = decode_pixels(path, width_mm=width_mm, raster_max_side=800)
        return bgra
    arr = np.asarray(image_or_path)
    if arr.ndim == 2:
        arr = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGRA)
    elif arr.ndim == 3 and arr.shape[2] == 3:
        alpha = np.full(arr.shape[:2] + (1,), 255, dtype=np.uint8)
        arr = np.concatenate((arr, alpha), axis=2)
    elif arr.ndim != 3 or arr.shape[2] != 4:
        raise ValueError("Expected BGRA, BGR, or grayscale image array.")
    return arr.astype(np.uint8, copy=False)


def _foreground_mask(bgra):
    visible = bgra[:, :, 3] >= 128
    opaque = bgra[:, :, 3] >= OPAQUE_ALPHA
    if opaque.sum() >= 0.80 * max(1, visible.sum()):
        visible = opaque
    if visible.all():
        bgr = bgra[:, :, :3].astype(np.int16)
        edge = np.vstack((bgr[0], bgr[-1], bgr[:, 0], bgr[:, -1]))
        base = np.median(edge, axis=0)
        if np.mean(np.max(np.abs(edge - base), axis=1) <= 18) >= 0.72:
            matching = np.max(np.abs(bgr - base), axis=2) <= 18
            _, comp = cv2.connectedComponents(matching.astype(np.uint8), connectivity=4)
            edge_ids = np.unique(np.concatenate((comp[0], comp[-1], comp[:, 0], comp[:, -1])))
            bg_mask = np.isin(comp, edge_ids[edge_ids != 0])
            candidate = ~bg_mask
            if candidate.any():
                visible = candidate
    return visible


def _detect_face(bgr, yunet_onnx=None):
    h, w = bgr.shape[:2]
    if min(h, w) < 32:
        return 0.0
    if yunet_onnx is not None and Path(yunet_onnx).is_file() and hasattr(cv2, "FaceDetectorYN"):
        try:
            detector = cv2.FaceDetectorYN.create(str(yunet_onnx), "", (w, h), 0.65, 0.3, 50)
            _, faces = detector.detect(bgr)
            if faces is not None and len(faces) > 0:
                return 1.0
        except cv2.error:
            pass
    clf = _get_haar_classifier()
    if clf:
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        faces = clf.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(24, 24))
        if len(faces) > 0:
            return 1.0
    return 0.0


def extract_quality_features(image_or_path, *, width_mm=80.0, yunet_onnx=None):
    """Extract 10 deterministic CPU-light quality gate features and elapsed ms."""
    if not math.isfinite(width_mm) or width_mm <= 0:
        raise ValueError("width_mm must be positive and finite.")
    t0 = time.perf_counter()
    raw = _ensure_bgra(image_or_path, width_mm=width_mm)
    h0, w0 = raw.shape[:2]
    fg0 = _foreground_mask(raw)
    if fg0.any():
        x, y, bw, bh = cv2.boundingRect(fg0.astype(np.uint8))
        raw = raw[y:y + bh, x:x + bw]
        fg0 = fg0[y:y + bh, x:x + bw]
        orig_art_w = bw
    else:
        orig_art_w = w0

    resolution_px_per_mm = float(orig_art_w / width_mm)

    if max(raw.shape[:2]) > ANALYSIS_MAX_SIDE:
        scale = ANALYSIS_MAX_SIDE / max(raw.shape[:2])
        size = (max(1, round(raw.shape[1] * scale)), max(1, round(raw.shape[0] * scale)))
        work = cv2.resize(raw, size, interpolation=cv2.INTER_AREA)
        fg = cv2.resize(fg0.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST) > 0
    else:
        work = raw
        fg = fg0

    h, w = work.shape[:2]
    if not fg.any():
        fg = np.ones((h, w), dtype=bool)
    mm_per_px = width_mm / max(1, w)

    # 1. Raw color entropy & 2. k=12 K-Means residual directly on source foreground (avoids resize anti-aliasing!)
    raw_lab = cv2.cvtColor(raw[:, :, :3], cv2.COLOR_BGR2LAB)
    raw_fg_lab = raw_lab[fg0] if fg0.any() else raw_lab.reshape(-1, 3)
    q_lab = (raw_fg_lab >> 3).astype(np.int32)
    packed = (q_lab[:, 0] << 10) | (q_lab[:, 1] << 5) | q_lab[:, 2]
    counts = np.bincount(packed, minlength=32768)
    counts = counts[counts > 0]
    probs = counts.astype(np.float64) / max(1, counts.sum())
    raw_color_entropy = float(-np.sum(probs * np.log2(probs + 1e-12)))

    rng = np.random.default_rng(42)
    n_raw_fg = len(raw_fg_lab)
    sample_n = min(n_raw_fg, 1000)
    idx = rng.choice(n_raw_fg, sample_n, replace=False) if n_raw_fg > sample_n else np.arange(n_raw_fg)
    sample = raw_fg_lab[idx].astype(np.float32)
    distinct = np.unique(sample, axis=0)
    if len(distinct) <= 12:
        kmeans_residual_lab = 0.0
        centers = distinct
    else:
        cv2.setRNGSeed(42)
        k = min(12, len(distinct))
        _, labels_k, centers = cv2.kmeans(
            sample, k, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 0.8), 1, cv2.KMEANS_PP_CENTERS
        )
        diffs = sample - centers[labels_k.ravel()]
        kmeans_residual_lab = float(np.mean(np.linalg.norm(diffs, axis=1)))

    # 3. Micro-region ratio (< 0.5 mm^2) using quantized centers on downscaled work foreground
    bgr = work[:, :, :3]
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    fg_lab = lab[fg]
    fg_f32 = fg_lab.astype(np.float32)
    best_d = np.full(len(fg_f32), np.inf, dtype=np.float32)
    assigned = np.zeros(len(fg_f32), dtype=np.int16)
    for c_idx, center in enumerate(centers):
        d = np.square(fg_f32 - center).sum(axis=1)
        closer = d < best_d
        best_d[closer] = d[closer]
        assigned[closer] = c_idx
    cmap = np.full((h, w), -1, dtype=np.int16)
    cmap[fg] = assigned
    total_cc = 0
    micro_cc = 0
    min_area_px = 0.5 / max(mm_per_px ** 2, 1e-6)
    for c_idx in range(len(centers)):
        cmask = (cmap == c_idx).astype(np.uint8)
        if not cmask.any():
            continue
        _, _, stats, _ = cv2.connectedComponentsWithStats(cmask, connectivity=8)
        areas = stats[1:, cv2.CC_STAT_AREA]
        # Ignore 1-px anti-aliasing edge pixels so crisp vectors are not miscounted as noise specks
        areas = areas[areas >= 2]
        total_cc += len(areas)
        micro_cc += int(np.count_nonzero(areas < min_area_px))
    micro_region_ratio = float(micro_cc / max(1, total_cc))

    # 4. Laplacian sharpness on grayscale foreground
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    lap = cv2.Laplacian(gray, cv2.CV_32F, ksize=3)
    lap_vals = lap[fg]
    laplacian_sharpness = float(math.log1p(float(np.var(lap_vals))) / 10.0) if len(lap_vals) else 0.0

    # 5. Edge continuity (long Canny contours >= 20 px vs all edge pixels)
    edges = cv2.Canny(gray, 50, 150)
    edges[~fg] = 0
    edge_total = int(np.count_nonzero(edges))
    if edge_total == 0:
        edge_continuity = 0.0
    else:
        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        long_len = sum(
            cv2.arcLength(c, False) for c in contours if len(c) >= 4 and cv2.arcLength(c, False) >= 20.0
        )
        edge_continuity = float(min(1.0, long_len / edge_total))

    # 6. Sub-mm stroke ratio (< 0.7 mm width)
    dist_map = cv2.distanceTransform(fg.astype(np.uint8), cv2.DIST_L2, 3)
    fg_widths_mm = 2.0 * dist_map[fg] * mm_per_px
    sub_mm_stroke_ratio = float(np.mean(fg_widths_mm < 0.7)) if len(fg_widths_mm) else 0.0

    # 7 & 8. Photographic smooth gradient score + skin-tone gradient score (interior away from outlines)
    gray_clean = cv2.medianBlur(gray, 3)
    gx = cv2.Sobel(gray_clean, cv2.CV_32F, 1, 0, ksize=3) / 4.0
    gy = cv2.Sobel(gray_clean, cv2.CV_32F, 0, 1, ksize=3) / 4.0
    grad_mag = np.hypot(gx, gy)
    edge_band = cv2.dilate(edges, np.ones((3, 3), np.uint8)) > 0
    interior_fg = fg & (~edge_band)
    if int(np.count_nonzero(interior_fg)) < 16:
        interior_fg = fg
    blur3 = cv2.boxFilter(gray_clean.astype(np.float32), -1, (5, 5))
    blur3_sq = cv2.boxFilter((gray_clean.astype(np.float32)) ** 2, -1, (5, 5))
    local_std = np.sqrt(np.maximum(0.0, blur3_sq - blur3 ** 2))
    # Continuous tone shading inside flat-edge-free regions
    photo_pixels = (grad_mag >= 1.8) & (grad_mag <= 30.0) & (local_std >= 1.5) & (local_std <= 36.0)
    is_photographic = float(np.mean(photo_pixels[interior_fg])) if interior_fg.any() else 0.0

    ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb)
    cr = ycrcb[:, :, 1]
    cb = ycrcb[:, :, 2]
    skin_mask = (cr >= 132) & (cr <= 178) & (cb >= 76) & (cb <= 128) & interior_fg
    skin_grad = skin_mask & (grad_mag >= 1.5) & (grad_mag <= 28.0)
    skin_tone_gradient_score = float(np.count_nonzero(skin_grad) / max(1, np.count_nonzero(fg)))

    # 10. Face detection
    face_detected = _detect_face(bgr, yunet_onnx=yunet_onnx)

    values = [
        raw_color_entropy,
        kmeans_residual_lab,
        micro_region_ratio,
        laplacian_sharpness,
        edge_continuity,
        sub_mm_stroke_ratio,
        skin_tone_gradient_score,
        is_photographic,
        resolution_px_per_mm,
        face_detected,
    ]
    values = [float(v) if math.isfinite(v) else 0.0 for v in values]
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return values, dict(zip(QUALITY_FEATURE_NAMES, values)), elapsed_ms


def degrade_for_cleanup(image_bgra, rng):
    """Simulate real Zalo/Facebook image degradation (JPEG noise, blur, downscale, gradient backdrop)."""
    img = _ensure_bgra(image_bgra).copy()
    h, w = img.shape[:2]
    alpha = img[:, :, 3:4].astype(np.float32) / 255.0
    rgb = img[:, :, :3].astype(np.float32)

    # Composite onto white or soft gradient backdrop to simulate JPG export without alpha
    c1 = rng.integers(210, 256, size=(1, 1, 3), dtype=np.int32).astype(np.float32)
    c2 = rng.integers(170, 240, size=(1, 1, 3), dtype=np.int32).astype(np.float32)
    gy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    backdrop = c1 * (1.0 - gy) + c2 * gy
    comp = np.clip(rgb * alpha + backdrop * (1.0 - alpha), 0, 255).astype(np.uint8)

    mode = int(rng.integers(0, 3))
    # Downscale + upscale blur
    if mode in (0, 2):
        factor = float(rng.uniform(0.32, 0.55))
        small_w, small_h = max(24, round(w * factor)), max(24, round(h * factor))
        comp = cv2.resize(comp, (small_w, small_h), interpolation=cv2.INTER_AREA)
        comp = cv2.resize(comp, (w, h), interpolation=cv2.INTER_LINEAR)

    # Gaussian blur
    if mode in (1, 2):
        sigma = float(rng.uniform(1.0, 2.2))
        comp = cv2.GaussianBlur(comp, (0, 0), sigmaX=sigma)

    # Add uneven JPEG/camera grain & subtle lighting gradient across foreground
    noise = rng.normal(0.0, float(rng.uniform(4.5, 9.5)), size=comp.shape).astype(np.float32)
    comp = np.clip(comp.astype(np.float32) + noise, 0, 255).astype(np.uint8)

    # JPEG compression ringing
    quality = int(rng.integers(22, 52))
    pil_img = Image.fromarray(cv2.cvtColor(comp, cv2.COLOR_BGR2RGB))
    buf = BytesIO()
    pil_img.save(buf, format="JPEG", quality=quality)
    buf.seek(0)
    with Image.open(buf) as dec:
        comp = cv2.cvtColor(np.asarray(dec.convert("RGB")), cv2.COLOR_RGB2BGR)

    out_alpha = np.full((h, w, 1), 255, dtype=np.uint8)
    return np.concatenate((comp, out_alpha), axis=2)


def generate_synthetic_photo_like(rng, size=320):
    """Create continuous-tone portrait/pet-like synthetic photo patch for offline testing."""
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    nx = (xx - size * 0.5) / (size * 0.5)
    ny = (yy - size * 0.5) / (size * 0.5)

    # Bokeh natural background
    bg = np.zeros((size, size, 3), dtype=np.float32)
    c_top = rng.uniform(40, 140, size=3)
    c_bot = rng.uniform(70, 200, size=3)
    t_y = np.clip((yy / size), 0, 1)[:, :, None]
    bg += c_top * (1 - t_y) + c_bot * t_y
    for _ in range(5):
        bx = float(rng.uniform(0.1, 0.9) * size)
        by = float(rng.uniform(0.1, 0.9) * size)
        br = float(rng.uniform(25, 75))
        dist = np.exp(-(((xx - bx) ** 2 + (yy - by) ** 2) / (2 * br ** 2)))[:, :, None]
        bg += dist * rng.uniform(15, 50, size=3)

    # Smooth skin/fur-toned head + shoulder silhouette with directional 3D lighting
    cx = float(rng.uniform(-0.1, 0.1))
    cy = float(rng.uniform(-0.12, 0.06))
    rx = float(rng.uniform(0.32, 0.44))
    ry = float(rng.uniform(0.42, 0.54))
    r_head = ((nx - cx) / rx) ** 2 + ((ny - cy) / ry) ** 2
    head_mask = np.clip(1.0 - np.clip((r_head - 0.95) * 8.0, 0.0, 1.0), 0.0, 1.0)

    # Base skin or pet coat color in BGR
    if rng.random() < 0.65:
        base_tone = np.array([rng.uniform(120, 175), rng.uniform(150, 205), rng.uniform(195, 240)], dtype=np.float32)
    else:
        base_tone = np.array([rng.uniform(70, 145), rng.uniform(110, 175), rng.uniform(140, 210)], dtype=np.float32)

    light_x = float(rng.uniform(-0.5, 0.5))
    light_y = float(rng.uniform(-0.6, -0.1))
    shading = 1.08 - 0.35 * ((nx - light_x) ** 2 + (ny - light_y) ** 2)
    shading = np.clip(shading, 0.55, 1.15)[:, :, None]
    subject = base_tone * shading

    # Soft facial/fur features (eyes, cheek blush, hair cap)
    for ex in (-0.14, 0.14):
        ed = np.exp(-(((nx - (cx + ex)) ** 2 + (ny - (cy - 0.05)) ** 2) / 0.004))[:, :, None]
        subject = subject * (1 - 0.75 * ed) + np.array([30, 28, 28], dtype=np.float32) * (0.75 * ed)
    cheek_d = (
        np.exp(-(((nx - (cx - 0.17)) ** 2 + (ny - (cy + 0.09)) ** 2) / 0.015))
        + np.exp(-(((nx - (cx + 0.17)) ** 2 + (ny - (cy + 0.09)) ** 2) / 0.015))
    )[:, :, None]
    subject = subject * (1 - 0.25 * cheek_d) + np.array([120, 130, 225], dtype=np.float32) * (0.25 * cheek_d)

    # Shoulder arc
    r_sh = ((nx - cx) / 0.68) ** 2 + ((ny - (cy + 0.78)) / 0.45) ** 2
    sh_mask = np.clip(1.0 - np.clip((r_sh - 0.92) * 8.0, 0.0, 1.0), 0.0, 1.0)
    cloth_color = rng.uniform(35, 185, size=3).astype(np.float32) * shading

    canvas = bg.copy()
    canvas = canvas * (1 - sh_mask[:, :, None]) + cloth_color * sh_mask[:, :, None]
    canvas = canvas * (1 - head_mask[:, :, None]) + subject * head_mask[:, :, None]
    canvas += rng.normal(0.0, 2.2, size=canvas.shape).astype(np.float32)
    bgr_u8 = np.clip(canvas, 0, 255).astype(np.uint8)
    bgr_u8 = cv2.GaussianBlur(bgr_u8, (3, 3), 0.6)
    alpha = np.full((size, size, 1), 255, dtype=np.uint8)
    return np.concatenate((bgr_u8, alpha), axis=2)


def _export_rf(clf, feature_names):
    trees = []
    for est in clf.estimators_:
        t = est.tree_
        nodes = []
        for left, right, feat, thresh, val in zip(
            t.children_left, t.children_right, t.feature, t.threshold, t.value[:, 0]
        ):
            if left < 0:
                total = float(val.sum())
                probs = (val / total).tolist() if total > 0 else [1.0 / len(val)] * len(val)
                nodes.append([round(float(x), 5) for x in probs])
            else:
                nodes.append([int(feat), round(float(thresh), 5), int(left), int(right)])
        trees.append(nodes)
    return {
        "schema_version": 1,
        "version": 1,
        "model_type": "rf",
        "feature_names": list(feature_names),
        "classes": clf.classes_.tolist(),
        "trees": trees,
    }


def train_quality_gate(samples, out_model_path=None):
    """Train compact portable RF Quality Gate from [(feature_vector, label), ...]."""
    from sklearn.ensemble import RandomForestClassifier

    if not samples:
        raise ValueError("Cannot train quality gate with empty samples.")
    x = np.asarray([vec for vec, _ in samples], dtype=np.float32)
    y = np.asarray([label for _, label in samples])
    present = set(y.tolist())
    if present != set(QUALITY_CLASSES):
        raise ValueError(f"Training samples must include all 3 classes: {QUALITY_CLASSES}")

    weights = {"READY_FLAT": 1.0, "NEEDS_CLEANUP": 1.8, "PORTRAIT_OR_PHOTO": 1.5}
    clf = RandomForestClassifier(
        n_estimators=60,
        max_depth=10,
        min_samples_leaf=2,
        random_state=42,
        class_weight=weights,
    )
    clf.fit(x, y)
    model = _export_rf(clf, QUALITY_FEATURE_NAMES)
    model["source"] = {
        "samples": int(len(samples)),
        "class_counts": {name: int(np.count_nonzero(y == name)) for name in QUALITY_CLASSES},
    }
    if out_model_path is not None:
        out_path = Path(out_model_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = (json.dumps(model, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        out_path.write_bytes(gzip.compress(payload, mtime=0))
    return model, clf


def load_quality_gate(path):
    """Load portable Quality Gate .json.gz model."""
    data = json.loads(gzip.decompress(Path(path).read_bytes()))
    if data.get("version") != 1 or set(data.get("classes", ())) != set(QUALITY_CLASSES) or not data.get("trees"):
        raise ValueError("Incompatible Quality Gate model file.")
    return data


def classify_quality_gate(model, features):
    """Pure NumPy tree traversal matching scikit-learn predict_proba."""
    feats = np.asarray(features, dtype=np.float32)
    trees = model["trees"]
    totals = np.zeros(len(model["classes"]), dtype=np.float64)
    for tree in trees:
        idx = 0
        while len(tree[idx]) == 4:
            feat, thresh, left, right = tree[idx]
            idx = left if float(feats[feat]) <= thresh else right
        totals += tree[idx]
    probs = totals / len(trees)
    best = int(np.argmax(probs))
    return model["classes"][best], float(probs[best]), {cls: float(p) for cls, p in zip(model["classes"], probs)}


def _build_reasons(fdict, status):
    reasons = []
    if fdict["face_detected"] >= 0.5:
        reasons.append("Phát hiện khuôn mặt trong ảnh")
    if fdict["is_photographic"] >= 0.22 or fdict["skin_tone_gradient_score"] >= 0.15:
        reasons.append(f"Nhiều vùng chuyển sắc mượt dạng ảnh chụp ({fdict['is_photographic']:.0%})")
    if fdict["kmeans_residual_lab"] >= 2.8:
        reasons.append(f"Sai số ép 12 màu cao (ΔE={fdict['kmeans_residual_lab']:.1f}, có gradient/nhiễu)")
    if fdict["raw_color_entropy"] >= 3.8:
        reasons.append(f"Entropy màu cao ({fdict['raw_color_entropy']:.2f}) — nhiều sắc độ loang")
    if fdict["micro_region_ratio"] >= 0.35:
        reasons.append(f"Tỷ lệ mảnh vụn <0.5mm² cao ({fdict['micro_region_ratio']:.0%})")
    if fdict["laplacian_sharpness"] < 0.45:
        reasons.append("Ảnh bị mờ / thiếu độ sắc nét biên")
    if fdict["sub_mm_stroke_ratio"] >= 0.45:
        reasons.append(f"Nhiều nét rất mảnh <0.7mm ({fdict['sub_mm_stroke_ratio']:.0%})")
    if fdict["resolution_px_per_mm"] < 4.0:
        reasons.append(f"Độ phân giải thấp ({fdict['resolution_px_per_mm']:.1f} px/mm)")
    if not reasons:
        if status == "READY_FLAT":
            reasons.append("Ảnh rõ nét, mảng màu phẳng sẵn sàng phân tích thêu")
        elif status == "PORTRAIT_OR_PHOTO":
            reasons.append("Ảnh chụp / chân dung liên tục")
        else:
            reasons.append("Ảnh có nhiễu hoặc phân mảnh cần tối giản trước khi xuất file thêu")
    return reasons


def rule_fallback_assess(fdict):
    """Deterministic fallback when no trained Quality Gate model file is supplied."""
    if (
        fdict["face_detected"] >= 0.5
        or (fdict["is_photographic"] >= 0.22 and fdict["kmeans_residual_lab"] >= 4.5)
        or (fdict["skin_tone_gradient_score"] >= 0.16 and fdict["kmeans_residual_lab"] >= 4.5)
    ):
        status = "PORTRAIT_OR_PHOTO"
        conf = 0.88
    elif (
        fdict["kmeans_residual_lab"] >= 2.8
        or fdict["micro_region_ratio"] >= 0.45
        or fdict["raw_color_entropy"] >= 3.8
        or (fdict["laplacian_sharpness"] < 0.38 and fdict["edge_continuity"] < 0.55)
    ):
        status = "NEEDS_CLEANUP"
        conf = 0.85
    else:
        status = "READY_FLAT"
        conf = 0.86
    return status, conf


def assess_image(image_or_path, *, width_mm=80.0, model=None, model_path=None, yunet_onnx=None):
    """Assess image embroidery readiness in <= 150 ms on CPU."""
    t0 = time.perf_counter()
    vec, fdict, feat_ms = extract_quality_features(image_or_path, width_mm=width_mm, yunet_onnx=yunet_onnx)
    loaded = model
    if loaded is None and model_path is not None and Path(model_path).is_file():
        loaded = load_quality_gate(model_path)

    probs = None
    if loaded is not None:
        status, confidence, probs = classify_quality_gate(loaded, vec)
    else:
        status, confidence = rule_fallback_assess(fdict)

    if status == "READY_FLAT":
        rec = "direct"
    elif status == "NEEDS_CLEANUP":
        rec = "flat_simplify"
    else:
        rec = "portrait_line" if fdict["face_detected"] >= 0.5 else "portrait_poster"

    elapsed_ms = max(feat_ms, (time.perf_counter() - t0) * 1000.0)
    return {
        "status": status,
        "confidence": round(float(confidence), 4),
        "probabilities": probs,
        "recommended_mode": rec,
        "reasons": _build_reasons(fdict, status),
        "features": {k: round(float(v), 5) for k, v in fdict.items()},
        "elapsed_ms": round(float(elapsed_ms), 2),
    }


def _collect_images(folder):
    exts = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg"}
    return sorted(p for p in Path(folder).rglob("*") if p.is_file() and p.suffix.lower() in exts)


def build_training_samples_from_folders(flat_dirs, *, photo_dirs=(), width_mm=80.0, seed=42, max_flat=160):
    """Build balanced 3-class Quality Gate dataset from clean flat artwork + simulated degradations + photos."""
    rng = np.random.default_rng(seed)
    flat_paths = []
    for d in flat_dirs:
        flat_paths.extend(_collect_images(d))
    if not flat_paths:
        raise ValueError("No flat images found for Quality Gate training.")
    if len(flat_paths) > max_flat:
        step = len(flat_paths) / max_flat
        flat_paths = [flat_paths[int(i * step)] for i in range(max_flat)]

    samples = []
    for idx, p in enumerate(flat_paths):
        bgra = decode_pixels(p, width_mm=width_mm, raster_max_side=ANALYSIS_MAX_SIDE)
        vec_flat, _, _ = extract_quality_features(bgra, width_mm=width_mm)
        samples.append((vec_flat, "READY_FLAT"))

        degraded = degrade_for_cleanup(bgra, rng)
        vec_deg, _, _ = extract_quality_features(degraded, width_mm=width_mm)
        samples.append((vec_deg, "NEEDS_CLEANUP"))

    photo_paths = []
    for d in photo_dirs:
        photo_paths.extend(_collect_images(d))
    for p in photo_paths[: len(flat_paths)]:
        bgra = decode_pixels(p, width_mm=width_mm, raster_max_side=ANALYSIS_MAX_SIDE)
        vec_p, _, _ = extract_quality_features(bgra, width_mm=width_mm)
        samples.append((vec_p, "PORTRAIT_OR_PHOTO"))

    needed_photos = max(0, len(flat_paths) - len(photo_paths))
    for _ in range(needed_photos):
        synth = generate_synthetic_photo_like(rng, size=320)
        vec_s, _, _ = extract_quality_features(synth, width_mm=width_mm)
        samples.append((vec_s, "PORTRAIT_OR_PHOTO"))

    return samples


def build_family_split_dataset(
    flat_sources,
    *,
    photo_sources=(),
    eval_dir=None,
    width_mm=80.0,
    seed=42,
    eval_ratio=0.22,
):
    """Split source families BEFORE synthesizing degraded variants; optionally save held-out eval files on disk."""
    from sklearn.metrics import classification_report, confusion_matrix  # noqa: F401 (sanity)

    rng = np.random.default_rng(seed)
    by_family = {}
    for item in flat_sources:
        if isinstance(item, (str, Path)):
            p = Path(item)
            fam = p.stem.removesuffix(".clipart")
            by_family.setdefault(fam, []).append(p)
        else:
            fam, p = item
            by_family.setdefault(fam, []).append(Path(p))
    families = sorted(by_family.keys(), key=lambda f: sha256(f.encode("utf-8")).hexdigest())
    if len(families) < 5:
        raise ValueError("Need at least 5 source families to split Quality Gate train/eval.")
    n_eval = max(2, round(len(families) * eval_ratio))
    eval_fams = set(families[:n_eval])
    train_fams = set(families[n_eval:])

    eval_out = Path(eval_dir) if eval_dir is not None else None
    if eval_out is not None:
        eval_out.mkdir(parents=True, exist_ok=True)

    train_samples = []
    eval_records = []

    def _save_eval_img(name, bgra, fam, label):
        if eval_out is None:
            return
        out_p = eval_out / name
        cv2.imwrite(str(out_p), bgra)
        eval_records.append({
            "id": out_p.stem,
            "family": fam,
            "path": out_p.name,
            "label": label,
            "width_mm": width_mm,
        })

    eval_photo_idx = 0
    for fam in families:
        paths = by_family[fam]
        is_eval = fam in eval_fams
        for idx, p in enumerate(paths):
            bgra = decode_pixels(p, width_mm=width_mm, raster_max_side=640)
            deg = degrade_for_cleanup(bgra, rng)
            if is_eval:
                _save_eval_img(f"eval-flat-{fam}-{idx}.png", bgra, fam, "READY_FLAT")
                _save_eval_img(f"eval-deg-{fam}-{idx}.png", deg, fam, "NEEDS_CLEANUP")
                if eval_photo_idx < len(photo_sources):
                    ph_p = Path(photo_sources[eval_photo_idx])
                    ph_bgra = decode_pixels(ph_p, width_mm=width_mm, raster_max_side=640)
                    eval_photo_idx += 1
                else:
                    ph_bgra = generate_synthetic_photo_like(rng, size=int(rng.integers(240, 560)))
                _save_eval_img(f"eval-photo-{fam}-{idx}.png", ph_bgra, f"photo-{fam}", "PORTRAIT_OR_PHOTO")
            else:
                vf, _, _ = extract_quality_features(bgra, width_mm=width_mm)
                vd, _, _ = extract_quality_features(deg, width_mm=width_mm)
                train_samples.append((vf, "READY_FLAT"))
                train_samples.append((vd, "NEEDS_CLEANUP"))
                # Include crisp downscaled flat thumbnail AND its degraded twin so resolution_px_per_mm never biases any class
                if idx == 0 and rng.random() < 0.45:
                    thumb_sz = int(rng.integers(100, 180))
                    thumb = cv2.resize(bgra, (thumb_sz, thumb_sz), interpolation=cv2.INTER_NEAREST)
                    vt, _, _ = extract_quality_features(thumb, width_mm=width_mm)
                    train_samples.append((vt, "READY_FLAT"))
                    deg_thumb = degrade_for_cleanup(thumb, rng)
                    vdt, _, _ = extract_quality_features(deg_thumb, width_mm=width_mm)
                    train_samples.append((vdt, "NEEDS_CLEANUP"))
                if eval_photo_idx < len(photo_sources):
                    ph_p = Path(photo_sources[eval_photo_idx])
                    ph_bgra = decode_pixels(ph_p, width_mm=width_mm, raster_max_side=640)
                    eval_photo_idx += 1
                else:
                    ph_bgra = generate_synthetic_photo_like(rng, size=int(rng.integers(240, 560)))
                vp, _, _ = extract_quality_features(ph_bgra, width_mm=width_mm)
                train_samples.append((vp, "PORTRAIT_OR_PHOTO"))

    eval_manifest_path = None
    if eval_out is not None:
        eval_manifest_path = eval_out / "eval_manifest.json"
        eval_manifest_path.write_text(json.dumps({
            "schema_version": 1,
            "width_mm": width_mm,
            "train_families": len(train_fams),
            "eval_families": len(eval_fams),
            "samples": eval_records,
        }, ensure_ascii=False, indent=2), encoding="utf-8")

    return train_samples, eval_manifest_path


def evaluate_quality_gate(model_path, eval_manifest_path, *, width_mm=None, out_json=None, out_md=None):
    """Evaluate a saved Quality Gate model end-to-end on a disk eval manifest (file read -> assess)."""
    from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

    model_path = Path(model_path)
    loaded = load_quality_gate(model_path)
    man_path = Path(eval_manifest_path)
    man = json.loads(man_path.read_text(encoding="utf-8"))
    base_dir = man_path.parent

    actuals = []
    preds = []
    latencies = []
    per_sample = []
    warmup_ms = 0.0
    if man["samples"]:
        first_p = base_dir / man["samples"][0]["path"]
        first_w = float(width_mm if width_mm is not None else man["samples"][0].get("width_mm", man.get("width_mm", 80.0)))
        warmup_ms = float(assess_image(first_p, width_mm=first_w, model=loaded)["elapsed_ms"])
    for rec in man["samples"]:
        img_p = base_dir / rec["path"]
        w_mm = float(width_mm if width_mm is not None else rec.get("width_mm", man.get("width_mm", 80.0)))
        res = assess_image(img_p, width_mm=w_mm, model=loaded)
        actual = rec["label"]
        pred = res["status"]
        actuals.append(actual)
        preds.append(pred)
        latencies.append(res["elapsed_ms"])
        per_sample.append({
            "id": rec["id"],
            "family": rec["family"],
            "actual": actual,
            "predicted": pred,
            "confidence": res["confidence"],
            "recommended_mode": res["recommended_mode"],
            "elapsed_ms": res["elapsed_ms"],
            "correct": actual == pred,
        })

    report_dict = classification_report(actuals, preds, labels=list(QUALITY_CLASSES), zero_division=0, output_dict=True)
    cm = confusion_matrix(actuals, preds, labels=list(QUALITY_CLASSES)).tolist()
    acc = float(accuracy_score(actuals, preds))
    diff_actual = [i for i, a in enumerate(actuals) if a in ("NEEDS_CLEANUP", "PORTRAIT_OR_PHOTO")]
    diff_correct_strict = sum(1 for i in diff_actual if preds[i] == actuals[i])
    diff_correct_any = sum(1 for i in diff_actual if preds[i] in ("NEEDS_CLEANUP", "PORTRAIT_OR_PHOTO"))

    summary = {
        "schema_version": 1,
        "model_path": str(model_path),
        "model_sha256": sha256(model_path.read_bytes()).hexdigest(),
        "model_bytes": model_path.stat().st_size,
        "eval_manifest": str(man_path),
        "samples": len(actuals),
        "accuracy": round(acc, 4),
        "difficult_recall_any": round(diff_correct_any / max(1, len(diff_actual)), 4),
        "difficult_recall_exact": round(diff_correct_strict / max(1, len(diff_actual)), 4),
        "warmup_ms": round(warmup_ms, 2),
        "median_e2e_ms": round(float(np.median(latencies)), 2) if latencies else 0.0,
        "p95_e2e_ms": round(float(np.percentile(latencies, 95)), 2) if latencies else 0.0,
        "class_order": list(QUALITY_CLASSES),
        "confusion_matrix": cm,
        "per_class": {
            cls: {
                "precision": round(float(report_dict[cls]["precision"]), 4),
                "recall": round(float(report_dict[cls]["recall"]), 4),
                "f1": round(float(report_dict[cls]["f1-score"]), 4),
                "support": int(report_dict[cls]["support"]),
            }
            for cls in QUALITY_CLASSES
        },
        "per_sample": per_sample,
    }
    if out_json is not None:
        Path(out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(out_json).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    if out_md is not None:
        md_lines = [
            "# Đánh giá Tái lập Model Quality Gate",
            "",
            f"- **Model:** `{model_path}` (`{summary['model_bytes']}` bytes, SHA-256 `{summary['model_sha256'][:16]}...`)",
            f"- **Tập đánh giá:** `{man_path}` (`{summary['samples']}` mẫu đọc từ đĩa)",
            f"- **Accuracy:** `{summary['accuracy']:.2%}` · **Difficult Recall (combined):** `{summary['difficult_recall_any']:.2%}` · **Difficult Recall (exact class):** `{summary['difficult_recall_exact']:.2%}`",
            f"- **Độ trễ đầu-cuối CPU:** trung vị `{summary['median_e2e_ms']} ms`, p95 `{summary['p95_e2e_ms']} ms`",
            "",
            "## Chỉ số theo từng lớp",
            "",
            "| Lớp | Precision | Recall | F1 | Support |",
            "|---|---:|---:|---:|---:|",
        ]
        for cls in QUALITY_CLASSES:
            m = summary["per_class"][cls]
            md_lines.append(f"| `{cls}` | {m['precision']:.4f} | {m['recall']:.4f} | {m['f1']:.4f} | {m['support']} |")
        md_lines.extend([
            "",
            "## Ma trận nhầm lẫn (hàng = thực tế, cột = dự đoán)",
            "",
            "| Thực tế \\ Dự đoán | `READY_FLAT` | `NEEDS_CLEANUP` | `PORTRAIT_OR_PHOTO` |",
            "|---|---:|---:|---:|",
        ])
        for cls, row in zip(QUALITY_CLASSES, cm):
            md_lines.append(f"| `{cls}` | {row[0]} | {row[1]} | {row[2]} |")
        Path(out_md).parent.mkdir(parents=True, exist_ok=True)
        Path(out_md).write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_assess = sub.add_parser("assess", help="Assess image embroidery readiness")
    p_assess.add_argument("image", type=Path)
    p_assess.add_argument("--width-mm", type=float, default=80.0)
    p_assess.add_argument("--model", type=Path, default=None)
    p_assess.add_argument("--yunet-onnx", type=Path, default=None)

    p_train = sub.add_parser("train", help="Train Quality Gate portable JSON.gz model")
    p_train.add_argument("--flat-dir", type=Path, action="append", required=True)
    p_train.add_argument("--photo-dir", type=Path, action="append", default=[])
    p_train.add_argument("--out", type=Path, required=True)
    p_train.add_argument("--width-mm", type=float, default=80.0)
    p_train.add_argument("--max-flat", type=int, default=160)
    p_train.add_argument("--seed", type=int, default=42)

    p_eval = sub.add_parser("evaluate", help="Evaluate Quality Gate model end-to-end on eval_manifest.json")
    p_eval.add_argument("--model", type=Path, required=True)
    p_eval.add_argument("--manifest", type=Path, required=True)
    p_eval.add_argument("--width-mm", type=float, default=None)
    p_eval.add_argument("--out-json", type=Path, default=None)
    p_eval.add_argument("--out-md", type=Path, default=None)

    args = parser.parse_args()
    if args.command == "assess":
        result = assess_image(args.image, width_mm=args.width_mm, model_path=args.model, yunet_onnx=args.yunet_onnx)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "evaluate":
        summary = evaluate_quality_gate(
            args.model, args.manifest, width_mm=args.width_mm, out_json=args.out_json, out_md=args.out_md
        )
        print(json.dumps({k: v for k, v in summary.items() if k != "per_sample"}, ensure_ascii=False, indent=2))
    else:
        samples = build_training_samples_from_folders(
            args.flat_dir, photo_dirs=args.photo_dir, width_mm=args.width_mm, seed=args.seed, max_flat=args.max_flat
        )
        model, _ = train_quality_gate(samples, out_model_path=args.out)
        digest = sha256(args.out.read_bytes()).hexdigest()
        print(json.dumps({
            "out": str(args.out),
            "bytes": args.out.stat().st_size,
            "sha256": digest,
            "source": model["source"],
        }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
