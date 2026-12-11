"""Fast Human-in-the-Loop Assisted Labeling tool for studio & clean-S2 artworks."""

from __future__ import annotations

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import mau_theu
import stitch_engine
from artwork_import import ARTWORK_EXTENSIONS, decode_pixels


GUIDE_TEXT = """HƯỚNG DẪN DUYỆT NHÃN NHANH (1–2 PHÚT / MẪU)
================================================
1. Mở file <id>.preview.png song song với file <id>.nhan.csv.
2. Các vùng có KHUNG ĐỎ + dấu (*) là vùng AI chưa chắc chắn (nét 0.9–2.6mm,
   mảng giao 5.8–8.5mm, hoặc có lỗ bên trong) — hãy ưu tiên kiểm tra trước!
3. Trong <id>.nhan.csv, sửa cột `mui` nếu thấy sai:
   - RUN    : nét chạy mảnh (< 1.0 mm)
   - SATIN  : viền, chữ, cột hẹp (1.2 – 6.5 mm)
   - TATAMI : mảng rộng có lỗ hoặc không lỗ
   - SKIP   : vùng nhiễu không thêu
4. Cột `vai_tro` (tùy chọn): BASE_FILL (nền thêu trước), ACCENT (chi tiết nhỏ đè lên),
   hoặc BORDER (viền bọc thêu sau cùng).
5. BẮT BUỘC: Sau khi kiểm tra xong từng dòng (kể cả khi giữ nguyên dự đoán đúng),
   sửa cột `xac_nhan` từ `0` thành `1` (hoặc `OK`) để chứng nhận con người đã duyệt!
6. Sau khi duyệt xong, chạy:
   .venv/bin/python -B tools/assisted_label_tool.py verify --dir <thu_muc> --reviewed-by "<Ten>" --reference "<MaPhieu>" --register-manifest corpus_internal/manifest.json
"""

_CONFIRM_TOKENS = {"1", "OK", "YES", "TRUE"}


def _collect_artworks(inputs):
    paths = []
    for raw in inputs:
        p = Path(raw)
        if p.is_file() and p.suffix.lower() in ARTWORK_EXTENSIONS:
            paths.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in ARTWORK_EXTENSIONS:
                    paths.append(child)
    return paths


def _prepare_rgba_for_regions(path, width_mm):
    bgra = decode_pixels(path, width_mm=width_mm)
    visible = stitch_engine.visible_pixels(bgra, "auto")
    if not visible.any():
        raise ValueError(f"Artwork {path.name} is empty after background removal.")
    bgra = bgra.copy()
    bgra[:, :, 3] = np.where(visible, 255, 0)
    x, y, w, h = cv2.boundingRect(visible.astype(np.uint8))
    bgra = bgra[y:y + h, x:x + w].copy()
    if max(w, h) > 1200:
        scale = 1200 / max(w, h)
        bgra = cv2.resize(bgra, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
    return bgra


def _has_interior_hole(mask):
    contours, hierarchy = cv2.findContours(mask.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return False
    for idx, link in enumerate(hierarchy[0]):
        if link[3] >= 0 and cv2.contourArea(contours[idx]) >= 4.5:
            return True
    return False


def _suggest_role(reg, stitch, mm_per_px):
    feats = reg.get("features_v2", reg["features"])
    area = feats[0]
    if len(feats) >= 18:
        neighbor_colors = feats[14]
        enclosed = feats[16]
        if stitch == "SATIN" and (neighbor_colors >= 2 or _has_interior_hole(reg["mask"])):
            return "BORDER"
        if area < 30.0 and enclosed >= 0.45:
            return "ACCENT"
    if stitch == "RUN":
        return "ACCENT"
    if stitch == "SATIN" and _has_interior_hole(reg["mask"]):
        return "BORDER"
    return "BASE_FILL"


def _load_split_lookup(split_plan_path: Path | None):
    if split_plan_path is None or not Path(split_plan_path).is_file():
        return {}
    plan = json.loads(Path(split_plan_path).read_text(encoding="utf-8"))
    lookup = {}
    for rec in plan.get("studio_pes_splits", []):
        info = {"family": rec.get("family"), "split": rec.get("split")}
        for art in rec.get("matched_artworks", []):
            lookup[Path(art).as_posix()] = info
            lookup[Path(art).name] = info
        if rec.get("rel_path"):
            lookup[Path(rec["rel_path"]).as_posix()] = info
    return lookup


def prepare_batch(
    inputs,
    out_dir,
    *,
    model_path=None,
    width_mm=80.0,
    min_area_mm2=0.24,
    split_plan_path=None,
    family=None,
    split=None,
):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    model_path = Path(model_path) if model_path else ROOT / "models" / "loai-mui.json.gz"
    model = stitch_engine.load_model(model_path)
    artworks = _collect_artworks(inputs)
    if not artworks:
        raise ValueError("No supported artwork files found in inputs.")

    split_lookup = _load_split_lookup(split_plan_path)
    (out_dir / "HUONG_DAN_DUYET.txt").write_text(GUIDE_TEXT, encoding="utf-8")
    items = []
    seen_ids = set()

    for art in artworks:
        slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", art.stem).strip("-._") or "sample"
        sid = slug
        idx = 2
        while sid.casefold() in seen_ids:
            sid = f"{slug}-{idx}"
            idx += 1
        seen_ids.add(sid.casefold())

        # Resolve family and split from split_plan when available
        resolved_family = family
        resolved_split = split
        for key in (art.as_posix(), art.name):
            if key in split_lookup:
                resolved_family = resolved_family or split_lookup[key].get("family")
                resolved_split = resolved_split or split_lookup[key].get("split")
                break
        if not resolved_family:
            resolved_family = sid

        bgra = _prepare_rgba_for_regions(art, width_mm)
        colors = stitch_engine.estimate_colors(bgra)
        args = SimpleNamespace(image=art, width_mm=width_mm, min_area_mm2=min_area_mm2, colors=max(1, colors))
        image, regions = mau_theu.extract_regions(args, image=bgra, trim_excess=True, recover_thin=True)

        preview_path = out_dir / f"{sid}.preview.png"
        mau_theu.write_preview(preview_path, image, regions)
        preview = cv2.imread(str(preview_path))

        h, w = image.shape[:2]
        mm_per_px = width_mm / max(1, w)
        padding = 18

        use_v2 = model.get("version") == 2 or ("features_v2" in regions[0] if regions else False)
        feat_key = "features_v2" if ("features_v2" in regions[0] if regions else False) else "features"
        feat_version = 2 if feat_key == "features_v2" else 1

        csv_rows = []
        review_count = 0
        for reg_id, reg in enumerate(regions, start=1):
            vec_for_model = reg["features_v2"] if (model.get("version") == 2 and "features_v2" in reg) else reg["features"]
            pred, conf = stitch_engine.classify(model, vec_for_model)
            typical_w = reg["features"][1]
            wide_w = reg["features"][2]
            has_hole = _has_interior_hole(reg["mask"])
            needs_review = bool(
                conf < 0.78
                or (0.9 <= typical_w <= 2.6)
                or (5.8 <= wide_w <= 8.5)
                or has_hole
            )
            if needs_review:
                review_count += 1
                if preview is not None:
                    bx, by, bw, bh = reg["box"]
                    cv2.rectangle(
                        preview,
                        (bx + padding - 2, by + padding - 2),
                        (bx + bw + padding + 2, by + bh + padding + 2),
                        (0, 0, 230),
                        2,
                    )
                    cv2.putText(
                        preview,
                        f"*{reg_id}",
                        (bx + padding, max(14, by + padding - 4)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.45,
                        (0, 0, 230),
                        1,
                        cv2.LINE_AA,
                    )
            role = _suggest_role(reg, pred, mm_per_px)
            csv_rows.append([reg_id, pred, role, round(float(conf), 4), "1" if needs_review else "0", "0"])

        if preview is not None:
            cv2.imwrite(str(preview_path), preview)

        csv_path = out_dir / f"{sid}.nhan.csv"
        with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["vung", "mui", "vai_tro", "do_tin_cay", "can_xem_lai", "xac_nhan"])
            writer.writerows(csv_rows)

        vung_payload = {
            "version": feat_version,
            "width_mm": width_mm,
            "min_area_mm2": min_area_mm2,
            "source_artwork": str(art.resolve()),
            "metadata": {
                "sample_id": sid,
                "family": resolved_family,
                "split": resolved_split,
                "artwork_sha256": sha256(art.read_bytes()).hexdigest(),
            },
            "regions": [[round(float(v), 6) for v in reg[feat_key]] for reg in regions],
        }
        if feat_version == 2 and hasattr(mau_theu, "FEATURE_NAMES_V2"):
            vung_payload["feature_names"] = list(mau_theu.FEATURE_NAMES_V2)

        vung_path = out_dir / f"{sid}.vung.json"
        vung_path.write_text(json.dumps(vung_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

        items.append({
            "id": sid,
            "artwork": str(art),
            "regions": len(regions),
            "needs_review": review_count,
            "preview": preview_path.name,
            "vung": vung_path.name,
            "csv": csv_path.name,
        })

    return {"out_dir": str(out_dir), "samples": len(items), "items": items}


def _csv_is_human_confirmed(csv_path: Path, expected_rows: int) -> bool:
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        header = f.readline()
        f.seek(0)
        delimiter = next((ch for ch in (",", ";", "\t") if ch in header), ",")
        reader = csv.DictReader(f, delimiter=delimiter)
        if "xac_nhan" not in (reader.fieldnames or []):
            return False
        rows = list(reader)
        if len(rows) != expected_rows:
            return False
        return all((row.get("xac_nhan") or "").strip().upper() in _CONFIRM_TOKENS for row in rows)


def verify_batch(
    review_dir,
    *,
    reviewed_by=None,
    reference=None,
    register_manifest=None,
    split=None,
    split_plan_path=None,
    confirm_all=False,
):
    review_dir = Path(review_dir)
    vung_files = sorted(review_dir.glob("*.vung.json"))
    if not vung_files:
        raise ValueError(f"No *.vung.json files found in {review_dir}")

    split_lookup = _load_split_lookup(split_plan_path)
    verified = []
    unconfirmed_ids = []
    for vung_p in vung_files:
        sid = vung_p.name.removesuffix(".vung.json")
        csv_p = review_dir / f"{sid}.nhan.csv"
        if not csv_p.is_file():
            raise ValueError(f"Missing label CSV for {sid}: {csv_p}")
        vung = json.loads(vung_p.read_text(encoding="utf-8"))
        labels = mau_theu.read_labels(csv_p, len(vung["regions"]))
        row_confirmed = _csv_is_human_confirmed(csv_p, len(vung["regions"])) or bool(confirm_all)
        if not row_confirmed:
            unconfirmed_ids.append(sid)
        meta = vung.get("metadata") or {}
        art_src = Path(vung.get("source_artwork", ""))
        art_sha = sha256(art_src.read_bytes()).hexdigest() if art_src.is_file() else None
        fam = meta.get("family")
        sp = meta.get("split")
        if art_src.name in split_lookup:
            fam = fam or split_lookup[art_src.name].get("family")
            sp = sp or split_lookup[art_src.name].get("split")
        verified.append({
            "id": meta.get("sample_id") or sid,
            "file_stem": sid,
            "family": fam or sid,
            "split": sp,
            "confirmed": row_confirmed,
            "regions": len(vung["regions"]),
            "active_regions": sum(1 for v in labels.values() if v != "SKIP"),
            "vung_sha256": sha256(vung_p.read_bytes()).hexdigest(),
            "csv_sha256": sha256(csv_p.read_bytes()).hexdigest(),
            "artwork_sha256": art_sha,
            "source_artwork": str(art_src) if art_src.is_file() else None,
        })

    registered_ids = []
    failed_items = []
    if register_manifest is not None:
        if not isinstance(reviewed_by, str) or not reviewed_by.strip() or reviewed_by.strip() == "studio-digitizer":
            raise ValueError(
                "Registering human labels requires an explicit non-default --reviewed-by reviewer identity."
            )
        if not isinstance(reference, str) or not reference.strip():
            raise ValueError("Registering human labels requires a non-empty --reference evidence string.")

        man_path = Path(register_manifest)
        man_dir = man_path.parent.resolve()
        corpus = json.loads(man_path.read_text(encoding="utf-8")) if man_path.is_file() else {
            "schema_version": 1, "purpose": "internal", "samples": []
        }
        existing = {s["id"]: s for s in corpus["samples"]}
        existing_families = {s["family"].casefold(): s["split"] for s in corpus["samples"]}

        for item in verified:
            if not item["confirmed"]:
                failed_items.append({"id": item["id"], "reason": "CSV rows missing human confirmation (xac_nhan=1/OK)."})
                continue
            if not item["source_artwork"]:
                failed_items.append({"id": item["id"], "reason": "Source artwork file missing or unreadable."})
                continue
            art_p = Path(item["source_artwork"]).resolve()
            vung_p = (review_dir / f"{item['file_stem']}.vung.json").resolve()
            csv_p = (review_dir / f"{item['file_stem']}.nhan.csv").resolve()
            if not (art_p.is_relative_to(man_dir) and vung_p.is_relative_to(man_dir) and csv_p.is_relative_to(man_dir)):
                failed_items.append({
                    "id": item["id"],
                    "reason": f"Assets must reside inside manifest directory {man_dir}.",
                })
                continue

            prev = existing.get(item["id"])
            resolved_family = (prev.get("family") if prev else None) or item["family"]
            resolved_split = (
                (prev.get("split") if prev else None)
                or item["split"]
                or existing_families.get(resolved_family.casefold())
                or split
            )
            if resolved_split not in ("train", "dev", "acceptance"):
                failed_items.append({
                    "id": item["id"],
                    "reason": "Missing split assignment (provide --split or --split-plan).",
                })
                continue
            if (
                resolved_family.casefold() in existing_families
                and existing_families[resolved_family.casefold()] != resolved_split
            ):
                failed_items.append({
                    "id": item["id"],
                    "reason": f"Family '{resolved_family}' already exists in split '{existing_families[resolved_family.casefold()]}', cannot cross splits into '{resolved_split}'.",
                })
                continue

            perm = "internal:train" if resolved_split == "train" else "internal:evaluate"
            existing[item["id"]] = {
                "id": item["id"],
                "family": resolved_family,
                "split": resolved_split,
                "baseline": bool(prev.get("baseline", False)) if prev else False,
                "provenance": {
                    "kind": "human",
                    "reviewed_by": reviewed_by.strip(),
                    "reference": reference.strip(),
                },
                "assets": {
                    "artwork": {
                        "path": art_p.relative_to(man_dir).as_posix(),
                        "sha256": item["artwork_sha256"],
                        "source": "Internal studio human review",
                        "license": "Internal-Studio-Reviewed",
                        "rights_reviewed_by": reviewed_by.strip(),
                        "rights_reference": reference.strip(),
                        "permissions": [perm],
                    },
                    "features": {
                        "path": vung_p.relative_to(man_dir).as_posix(),
                        "sha256": item["vung_sha256"],
                        "source": "Assisted labeling features",
                        "license": "Internal-Studio-Reviewed",
                        "rights_reviewed_by": reviewed_by.strip(),
                        "rights_reference": reference.strip(),
                        "permissions": [perm],
                    },
                    "labels": {
                        "path": csv_p.relative_to(man_dir).as_posix(),
                        "sha256": item["csv_sha256"],
                        "source": "Human-reviewed labels",
                        "license": "Internal-Studio-Reviewed",
                        "rights_reviewed_by": reviewed_by.strip(),
                        "rights_reference": reference.strip(),
                        "permissions": [perm],
                    },
                },
            }
            existing_families[resolved_family.casefold()] = resolved_split
            registered_ids.append(item["id"])

        if failed_items:
            raise ValueError(
                "Registration failed for sample(s): "
                + "; ".join(f"{f['id']}: {f['reason']}" for f in failed_items)
            )
        corpus["samples"] = list(existing.values())
        man_path.write_text(json.dumps(corpus, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "verified_samples": len(verified),
        "confirmed_samples": len(verified) - len(unconfirmed_ids),
        "unconfirmed_ids": unconfirmed_ids,
        "registered_samples": len(registered_ids),
        "registered_ids": registered_ids,
        "failed_items": failed_items,
        "items": verified,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Prepare preview.png + vung.json + pre-filled nhan.csv")
    p_prep.add_argument("--inputs", nargs="+", required=True)
    p_prep.add_argument("--out-dir", type=Path, required=True)
    p_prep.add_argument("--model", type=Path, default=ROOT / "models" / "loai-mui.json.gz")
    p_prep.add_argument("--width-mm", type=float, default=80.0)
    p_prep.add_argument("--min-area-mm2", type=float, default=0.24)
    p_prep.add_argument("--split-plan", type=Path, default=None)
    p_prep.add_argument("--family", default=None)
    p_prep.add_argument("--split", choices=("train", "dev", "acceptance"), default=None)

    p_ver = sub.add_parser("verify", help="Verify reviewed CSV labels and optionally register human samples")
    p_ver.add_argument("--dir", type=Path, required=True)
    p_ver.add_argument("--reviewed-by", default=None)
    p_ver.add_argument("--reference", default=None)
    p_ver.add_argument("--register-manifest", type=Path, default=None)
    p_ver.add_argument("--split", choices=("train", "dev", "acceptance"), default=None)
    p_ver.add_argument("--split-plan", type=Path, default=None)
    p_ver.add_argument("--confirm-all-reviewed", action="store_true")

    args = parser.parse_args()
    if args.command == "prepare":
        res = prepare_batch(
            args.inputs,
            args.out_dir,
            model_path=args.model,
            width_mm=args.width_mm,
            min_area_mm2=args.min_area_mm2,
            split_plan_path=args.split_plan,
            family=args.family,
            split=args.split,
        )
    else:
        res = verify_batch(
            args.dir,
            reviewed_by=args.reviewed_by,
            reference=args.reference,
            register_manifest=args.register_manifest,
            split=args.split,
            split_plan_path=args.split_plan,
            confirm_all=args.confirm_all_reviewed,
        )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
