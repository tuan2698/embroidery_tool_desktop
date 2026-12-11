"""Train a region classifier from low-level Brother PES needle movements."""

import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from xml.etree.ElementTree import ParseError

import cv2
import numpy as np
from pyembroidery import COLOR_CHANGE, COMMAND_MASK, NEEDLE_SET, STITCH, read_pes
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, f1_score
from sklearn.model_selection import GroupKFold, GroupShuffleSplit

from mau_theu import FEATURE_NAMES_V1, FEATURE_NAMES_V2, STITCH_TYPES, measure_region, measure_region_v2
from stitch_engine import classify, load_model, rasterize_svg


PIXELS_PER_MM = 8
PREVIEW_EXTENSIONS = {".png", ".jpg", ".jpeg"}
DEFAULT_DATA = (Path("mau_theu"), Path("mau_theu_2"), Path("mau_theu_3"))
GENEVA_DATA = Path("mau_theu_geneva")
FOREST_OPTIONS = dict(n_estimators=150, max_depth=10, min_samples_leaf=3,
                      class_weight="balanced_subsample", random_state=42, n_jobs=2)


def stitch_segments(path):
    return _stitch_segments(read_pes(str(path)))


def _stitch_segments(pattern):
    colors = defaultdict(list)
    color = 0
    previous = None
    previous_vector = None
    for x, y, value in pattern.stitches:
        command = value & COMMAND_MASK
        if command in (COLOR_CHANGE, NEEDLE_SET):
            color += 1
        if command != STITCH:
            previous = None
            previous_vector = None
            continue
        point = np.array((x, y), dtype=np.float64)
        if previous is not None:
            vector = point - previous
            length = np.linalg.norm(vector)
            if length >= 2:
                reversing = False
                if previous_vector is not None:
                    previous_length = np.linalg.norm(previous_vector)
                    reversing = (
                        min(length, previous_length) >= 9
                        and np.dot(vector, previous_vector) < -0.80 * length * previous_length
                        and np.linalg.norm(vector + previous_vector) <= max(8, 0.38 * length)
                    )
                colors[color].append((previous, point, float(length / 10), reversing))
                previous_vector = vector
        previous = point
    return colors


def shape_label(features, lengths, reversals):
    if len(lengths) < 4 or features[0] < 0.24:
        return None
    satin_fraction = float(lengths[reversals].sum() / lengths.sum())
    typical_width, wide_section = features[1:3]
    if satin_fraction >= 0.48 and typical_width >= 0.8:
        return "SATIN"
    if satin_fraction <= 0.34 and typical_width <= 1.25 and wide_section <= 1.65:
        return "RUN"
    if satin_fraction <= 0.27 and typical_width >= 2.0 and wide_section >= 3.2:
        return "TATAMI"
    return None


def normalize_silhouette(mask):
    points = cv2.findNonZero(mask.astype(np.uint8))
    if points is None:
        return None
    x, y, width, height = cv2.boundingRect(points)
    return cv2.resize(mask[y:y + height, x:x + width].astype(np.uint8), (72, 72),
                      interpolation=cv2.INTER_AREA) != 0


def sample_regions(path, *, feature_version=1):
    if feature_version not in (1, 2):
        raise ValueError("PES feature version must be 1 or 2.")
    pattern = read_pes(str(path)) if feature_version == 2 else None
    colors = _stitch_segments(pattern) if pattern is not None else stitch_segments(path)
    if not colors:
        raise ValueError("Không có đoạn mũi liên tục")
    points = np.array([point for segments in colors.values() for segment in segments for point in segment[:2]])
    origin = points.min(axis=0)
    pixel_scale = PIXELS_PER_MM / 10
    width, height = np.ceil((points.max(axis=0) - origin) * pixel_scale).astype(int) + 9
    if max(width, height) > 3200:
        raise ValueError("Mẫu vượt 400 mm")
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    overall = np.zeros((height, width), dtype=np.uint8)
    color_map = np.full(overall.shape, -1, dtype=np.int32) if pattern is not None else None
    palette = {}
    pending = []
    rows = []
    for thread_slot, segments in colors.items():
        mask = np.zeros_like(overall)
        raster_points = np.rint((np.array([segment[:2] for segment in segments]) - origin) * pixel_scale).astype(int) + 4
        for start, end in raster_points:
            cv2.line(mask, tuple(start), tuple(end), 1, 3)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        overall |= mask
        if color_map is not None:
            # Multiple PES color changes can reuse the same thread color.
            rgb = pattern.threadlist[thread_slot].color if thread_slot < len(pattern.threadlist) else None
            key = rgb if rgb is not None else (thread_slot,)
            color_index = palette.setdefault(key, len(palette))
            color_map[mask != 0] = color_index
        _, components, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        midpoints = raster_points.sum(axis=1) // 2
        membership = components[midpoints[:, 1], midpoints[:, 0]]
        lengths = np.asarray([segment[2] for segment in segments])
        reversals = np.asarray([segment[3] for segment in segments])
        for index, (x, y, region_width, region_height, area) in enumerate(stats[1:], 1):
            if area < 16:
                continue
            roi = (components[y:y + region_height, x:x + region_width] == index).astype(np.uint8)
            features, _ = measure_region(roi, 1 / PIXELS_PER_MM)
            included = membership == index
            label = shape_label(features, lengths[included], reversals[included])
            if label:
                if color_map is None:
                    rows.append((features, label))
                else:
                    pending.append((roi, (x, y, region_width, region_height), color_index, label))
    if color_map is not None:
        image_luminance = None
        if len(palette) > 1 and all(isinstance(rgb, int) for rgb in palette):
            bgr = [(rgb & 255, (rgb >> 8) & 255, (rgb >> 16) & 255) for rgb in palette]
            bgr.append((0, 0, 0))  # The -1 background indexes the final entry.
            luminance = cv2.cvtColor(np.array([bgr], np.uint8), cv2.COLOR_BGR2LAB)[0, :, 0]
            image_luminance = luminance[color_map]
        for roi, box, color_index, label in pending:
            features, _ = measure_region_v2(roi, 1 / PIXELS_PER_MM, color_map=color_map,
                                            image_lab=image_luminance, box=box, color_index=color_index)
            rows.append((features, label))
    return rows, normalize_silhouette(overall)


def preview_overlap(silhouette, preview):
    contents = rasterize_svg(preview) if preview.suffix.lower() == ".svg" else preview.read_bytes()
    image = cv2.imdecode(np.frombuffer(contents, np.uint8), cv2.IMREAD_UNCHANGED)
    if image is None or image.ndim != 3:
        return None
    if image.shape[2] == 4 and np.any(image[:, :, 3] <= 100):
        mask = image[:, :, 3] > 100
    else:
        colors = image[:, :, :3].astype(np.int16)
        border = np.concatenate((colors[0], colors[-1], colors[:, 0], colors[:, -1]))
        background = np.median(border, axis=0)
        if np.mean(np.max(np.abs(border - background), axis=1) <= 22) < 0.75:
            return None
        mask = np.max(np.abs(colors - background), axis=2) > 22
    foreground = normalize_silhouette(mask)
    if foreground is None:
        return None
    return float(np.count_nonzero(silhouette & foreground) / np.count_nonzero(silhouette | foreground))


def portable_forest(forest, *, feature_version=1):
    trees = []
    for estimator in forest.estimators_:
        tree = estimator.tree_
        nodes = []
        for left, right, feature, threshold, values in zip(
            tree.children_left, tree.children_right, tree.feature, tree.threshold, tree.value[:, 0]
        ):
            if left < 0:
                nodes.append((values / values.sum()).tolist())
            else:
                nodes.append([int(feature), float(threshold), int(left), int(right)])
        trees.append(nodes)
    model = {"version": feature_version, "classes": forest.classes_.tolist(), "trees": trees}
    if feature_version == 2:
        model.update(model_type="rf", feature_names=list(FEATURE_NAMES_V2))
    return model


def stem_key(path):
    return unicodedata.normalize("NFC", path.stem).casefold()


def artwork_stem(path):
    return stem_key(path).removesuffix("-hatch").removesuffix("-inkstitch").removesuffix(".clipart")


_CATALOG_PREFIXES = {"cute", "logo", "mau", "be", "dv", "tc", "mo", "s", "p", "k", "b", "c", "m"}


def group_designs(designs, source_dirs=None, *, use_filename_hints=True):
    parents = list(range(len(designs)))

    def root(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(first, second):
        r1, r2 = root(first), root(second)
        if r1 != r2:
            parents[r2] = r1

    seen_names = {}
    seen_families = {}
    signatures = []
    for index, (paths, rows, silhouette) in enumerate(designs):
        signatures.append(np.sort(np.asarray([vec[:len(FEATURE_NAMES_V1)] for vec, _ in rows], dtype=np.float64), axis=0)
                          if len(rows) >= 3 else None)
        name_candidates = paths if use_filename_hints else ()
        for path in name_candidates:
            # Strip digitizer suffixes (-hatch/-inkstitch), -simple variants, and trailing cm/mm sizes.
            key = re.sub(r"-simple\b", "", artwork_stem(path))
            key = re.sub(r"\s*\d+(?:[.,]\d+)?\s*(?:cm|mm)$", "", key).strip() or stem_key(path)
            previous = seen_names.setdefault(key, index)
            if previous != index:
                union(previous, index)
            # Group numbered/typo variants of the same descriptive design inside one source folder.
            family = re.sub(r"[\s_\-\.]*\d+$", "", key).strip()
            family = re.sub(r"(.)\1+$", r"\1", family)
            if (len(family) >= 5 and family not in _CATALOG_PREFIXES
                    and not re.fullmatch(r"[a-z]{1,2}\d*", family)):
                folder = source_dirs[path].name if source_dirs and path in source_dirs else path.parent.name
                fam_key = (folder, family)
                previous_fam = seen_families.setdefault(fam_key, index)
                if previous_fam != index:
                    union(previous_fam, index)
        flipped = silhouette[:, ::-1]
        for previous, (_, _, other) in enumerate(designs[:index]):
            if root(index) == root(previous):
                continue
            if (np.count_nonzero(other & silhouette) >= 0.97 * np.count_nonzero(other | silhouette)
                    or np.count_nonzero(other & flipped) >= 0.97 * np.count_nonzero(other | flipped)):
                union(previous, index)
                continue
            sig_a, sig_b = signatures[index], signatures[previous]
            if sig_a is not None and sig_b is not None and sig_a.shape == sig_b.shape:
                rel = np.median(np.abs(sig_a - sig_b) / np.maximum(0.5, np.abs(sig_b)))
                if rel < 0.04:
                    union(previous, index)

    return [root(index) for index in range(len(designs))]


def compare_models(x, y, groups, baseline_rows, baseline_model, options, weights):
    old_groups = groups[baseline_rows]
    external = np.flatnonzero(~np.isin(groups, old_groups))
    local = np.flatnonzero(baseline_rows)
    report = []
    for title, eligible, use_saved in (("Nguồn mới", external, True), ("Mẫu xưởng", local, False)):
        if len(set(groups[eligible])) < 5 or set(y[eligible]) != set(STITCH_TYPES):
            raise ValueError(f"{title}: cần ít nhất 5 nhóm và đủ ba loại mũi để đối chiếu.")
        old_predictions = np.empty_like(y)
        new_predictions = np.empty_like(y)
        for _, subset in GroupKFold(5).split(x[eligible], y[eligible], groups[eligible]):
            test = eligible[subset]
            train = ~np.isin(groups, groups[test])
            new_predictions[test] = RandomForestClassifier(**options).fit(
                x[train], y[train], sample_weight=weights[train]).predict(x[test])
            if use_saved:
                old_predictions[test] = [classify(baseline_model, row)[0] for row in x[test]]
            else:
                previous_train = train & baseline_rows
                old_predictions[test] = RandomForestClassifier(**options).fit(
                    x[previous_train], y[previous_train]).predict(x[test])
        actual = y[eligible]
        old = old_predictions[eligible]
        new = new_predictions[eligible]
        old_score = f1_score(actual, old, labels=STITCH_TYPES, average="macro", zero_division=0)
        new_score = f1_score(actual, new, labels=STITCH_TYPES, average="macro", zero_division=0)
        report.extend([
            f"{title} · kiểm tra chéo 5 lượt: {len(set(groups[eligible]))} nhóm, {len(eligible)} vùng.",
            f"Macro F1 trước và sau khi thêm dữ liệu: {old_score:.5f} → {new_score:.5f}.",
            "F1 từng mũi (trước → sau): " + ", ".join(
                f"{name} {before:.5f} → {after:.5f}"
                for name, before, after in zip(
                    STITCH_TYPES,
                    f1_score(actual, old, labels=STITCH_TYPES, average=None, zero_division=0),
                    f1_score(actual, new, labels=STITCH_TYPES, average=None, zero_division=0))),
        ])
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, action="append",
                        help="Thư mục PES. Có thể khai báo nhiều lần. Mặc định dùng các bộ dữ liệu có sẵn.")
    parser.add_argument("--model", type=Path, help="Đường dẫn model đầu ra.")
    parser.add_argument("--feature-version", type=int, choices=(1, 2), default=1,
                        help="Dùng bộ 6 hoặc 18 đặc trưng. Mặc định: 1.")
    parser.add_argument("--baseline-model", type=Path,
                        help="Model cũ để đối chiếu. Mặc định model cũ đã học từ --data đầu tiên.")
    parser.add_argument("--baseline-data", type=Path, action="append",
                        help="Thư mục đã dùng cho model cũ. Khai báo từng thư mục để kiểm tra chéo.")
    parser.add_argument("--new-data-weight", type=float,
                        help="Trọng số mỗi vùng từ nguồn mới so với nguồn gốc. Cần --baseline-data.")
    args = parser.parse_args()
    legacy_model = Path("models/loai-mui.json.gz")
    if args.model is None:
        args.model = legacy_model if args.feature_version == 1 else legacy_model.with_name("loai-mui-v2.json.gz")
    if args.feature_version == 2 and args.model.resolve() == legacy_model.resolve():
        parser.error("Cần đường dẫn riêng cho model v2; models/loai-mui.json.gz là model v1.")
    default_data = [DEFAULT_DATA[0], *(path for path in DEFAULT_DATA[1:] if path.is_dir())]
    use_default_geneva = not args.data and GENEVA_DATA.is_dir()
    data_paths = args.data or ([*default_data, GENEVA_DATA] if use_default_geneva else default_data)
    data = [path.resolve() for path in data_paths]
    for path in data:
        if not path.is_dir():
            parser.error(f"Không tìm thấy thư mục dữ liệu: {path}")
    if args.baseline_model and len(data) < 2:
        parser.error("Cần ít nhất hai thư mục --data để so sánh model cũ trên nhóm mới.")
    baseline_paths = args.baseline_data or (default_data if use_default_geneva else data[:1])
    baseline_data = {path.resolve() for path in baseline_paths}
    if args.baseline_data and not baseline_data < set(data):
        parser.error("--baseline-data phải là một phần của các thư mục --data.")
    new_data_weight = args.new_data_weight
    if new_data_weight is None:
        new_data_weight = 0.75 if use_default_geneva else 1.0
    if not 0 < new_data_weight <= 1 or (new_data_weight != 1 and not (args.baseline_data or use_default_geneva)):
        parser.error("--new-data-weight phải lớn hơn 0, tối đa 1. Đổi trọng số cần --baseline-data.")
    baseline_model = load_model(args.baseline_model) if args.baseline_model else None

    files = defaultdict(list)
    previews = defaultdict(list)
    artworks = defaultdict(list)
    source_dirs = {}
    embroidery = []
    for folder in data:
        for path in sorted(folder.rglob("*")):
            if not path.is_file() or path in source_dirs:
                continue
            source_dirs[path] = folder
            suffix = path.suffix.lower()
            if suffix == ".pes":
                digest = hashlib.sha256(path.read_bytes()).digest()
                files[digest].append(path)
            elif suffix == ".emb":
                embroidery.append(path)
            elif suffix == ".svg" and stem_key(path).endswith(".clipart"):
                artworks[path.parent, artwork_stem(path)].append(path)
            elif suffix in PREVIEW_EXTENSIONS:
                previews[path.parent, stem_key(path)].append(path)
                if path.parent != folder:
                    previews[path.parent.parent, stem_key(path)].append(path)

    designs, errors = [], []
    audits = defaultdict(list)
    paired = 0
    for paths in files.values():
        path = paths[0]
        try:
            rows, silhouette = sample_regions(path, feature_version=args.feature_version)
        except (ValueError, OSError, AttributeError, cv2.error) as error:
            errors.append(f"{path.relative_to(source_dirs[path])} · {error}")
            continue
        designs.append((paths, rows, silhouette))
        candidates = {preview for alias in paths for preview in previews[alias.parent, stem_key(alias)]}
        candidates.update(artwork for alias in paths for artwork in artworks[alias.parent, artwork_stem(alias)])
        paired += bool(candidates)
        for preview in sorted(candidates, key=lambda item: (item.suffix.lower() != ".png", item)):
            try:
                score = preview_overlap(silhouette, preview)
            except (OSError, ParseError, ValueError, cv2.error):
                continue
            if score is not None:
                audits[preview.suffix.lower()].append(score)
                break
        print(f"{source_dirs[path].name}/{path.relative_to(source_dirs[path])}: {len(rows)} vùng", flush=True)

    features, labels, groups, baseline_rows = [], [], [], []
    counts = Counter()
    old_groups = set()
    for group, (paths, rows, _) in zip(group_designs(designs, source_dirs), designs):
        from_baseline = any(source_dirs[path] in baseline_data for path in paths)
        if from_baseline:
            old_groups.add(group)
        for vector, label in rows:
            features.append(vector)
            labels.append(label)
            groups.append(group)
            baseline_rows.append(from_baseline)
            counts[label] += 1

    if min((counts[label] for label in STITCH_TYPES), default=0) < 10 or len(set(groups)) < 5:
        parser.error(f"Không đủ dữ liệu suy nhãn cho cả ba loại mũi. {dict(counts)}")
    x, y, groups = np.asarray(features), np.asarray(labels), np.asarray(groups)
    baseline_rows = np.asarray(baseline_rows, dtype=bool)
    weights = np.where(baseline_rows, 1.0, new_data_weight)
    eligible = np.flatnonzero(~np.isin(groups, list(old_groups))) if baseline_model else np.arange(len(y))
    if len(set(groups[eligible])) < 2:
        parser.error("Không đủ nhóm độc lập để chọn tập kiểm tra.")
    splitter = GroupShuffleSplit(80, test_size=0.25, random_state=42)
    for _, subset in splitter.split(x[eligible], y[eligible], groups[eligible]):
        test = eligible[subset]
        train = np.flatnonzero(~np.isin(groups, groups[test]))
        if set(y[train]) == set(y[test]) == set(STITCH_TYPES):
            break
    else:
        parser.error("Không chia được tập kiểm tra có đủ ba loại mũi.")

    options = FOREST_OPTIONS
    evaluation = RandomForestClassifier(**options).fit(x[train], y[train], sample_weight=weights[train])
    predicted = evaluation.predict(x[test])
    baseline = Counter(y[train]).most_common(1)[0][0]
    comparisons = []
    if baseline_model:
        old_predictions = [classify(baseline_model, vector)[0] for vector in x[test]]
        comparisons = [
            "Tập kiểm tra chỉ gồm các nhóm mới so với thư mục dữ liệu của model cũ.",
            f"Macro F1 model cũ trên cùng tập kiểm tra: {f1_score(y[test], old_predictions, average='macro'):.3f}.",
            classification_report(y[test], old_predictions, labels=STITCH_TYPES, zero_division=0),
        ]
    if baseline_model and (args.baseline_data or use_default_geneva):
        comparisons.extend([
            "Kiểm tra chéo theo nhóm mẫu. Đối chiếu mẫu xưởng bằng hai model huấn luyện lại trên cùng các nhóm giữ lại.",
            *compare_models(x, y, groups, baseline_rows, baseline_model, options, weights),
        ])
    discovered = Counter(source_dirs[path] for paths in files.values() for path in paths)
    read = Counter(source_dirs[paths[0]] for paths, _, _ in designs)
    used = Counter(source_dirs[paths[0]] for paths, rows, _ in designs if rows)
    pes_names = {stem_key(path) for paths, _, _ in designs for path in paths}
    emb_only = [path for path in embroidery if stem_key(path) not in pes_names]
    report = "\n".join([
        "Huấn luyện loại mũi từ dữ liệu PES",
        "Nhãn được suy từ tọa độ và nhịp mũi, chưa được xác nhận bằng thuộc tính đối tượng.",
        f"PES tìm thấy: {sum(discovered.values())}. Bản trùng byte: {sum(discovered.values()) - len(files)}.",
        f"PES duy nhất đọc được: {len(designs)}/{len(files)}. Có vùng để học: {sum(used.values())}.",
        *(f"{folder.name}: {discovered[folder]} PES tìm thấy, {read[folder]} PES duy nhất đọc được, "
          f"{used[folder]} PES có vùng để học." for folder in data),
        f"EMB: {len(embroidery)} file, {len(emb_only)} file chưa thấy PES cùng tên.",
        "Danh sách EMB chưa thấy PES cùng tên:",
        *(f"- {source_dirs[path].name}/{path.relative_to(source_dirs[path])}" for path in emb_only),
        f"Vùng được gán nhãn: {len(y)} · {dict(counts)}.",
        *([f"Trọng số mỗi vùng nguồn mới: {new_data_weight:g} lần mẫu gốc."]
          if args.baseline_data or use_default_geneva else []),
        f"Đánh giá: {len(set(groups[train]))} nhóm train / {len(set(groups[test]))} nhóm kiểm tra.",
        f"Macro F1 so với nhãn suy: {f1_score(y[test], predicted, average='macro'):.3f}.",
        f"Macro F1 khi luôn chọn {baseline}: "
        f"{f1_score(y[test], [baseline] * len(test), labels=STITCH_TYPES, average='macro', zero_division=0):.3f}.",
        f"Ảnh ghép theo tên với {paired} PES duy nhất. Ảnh được dùng để kiểm tra hình bóng.",
        *(f"Đối chiếu {suffix}: {len(scores)} cặp đo được, IoU trung vị {np.median(scores):.3f}."
          for suffix, scores in sorted(audits.items())),
        "",
        classification_report(y[test], predicted, labels=STITCH_TYPES, zero_division=0),
        *comparisons,
        f"Nhóm giữ lại: {', '.join(sorted(designs[group][0][0].stem for group in set(groups[test])))}",
        "Mẫu lỗi: " + (", ".join(errors) if errors else "không có"),
        "",
    ])
    final = RandomForestClassifier(**options).fit(x, y, sample_weight=weights)
    payload = portable_forest(final, feature_version=args.feature_version)
    payload["source"] = {"pes_files": sum(used.values()), "regions": len(y), "label_type": "inferred"}
    args.model.parent.mkdir(parents=True, exist_ok=True)
    args.model.write_bytes(gzip.compress(json.dumps(payload, separators=(",", ":")).encode(), mtime=0))
    args.model.with_name("bao-cao-train.txt").write_text(report, encoding="utf-8")
    print("\n" + report)


if __name__ == "__main__":
    main()
