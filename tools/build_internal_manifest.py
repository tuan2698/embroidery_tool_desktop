"""Build internal studio + Geneva inventory, split plan, and training manifest."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import train_pes


STUDIO_DIRS = ("mau_theu", "mau_theu_2", "mau_theu_3", "mau_theu_geneva")
ARTWORK_EXTS = (".png", ".jpg", ".jpeg", ".svg")


def _sha256(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def _safe_id(text: str, prefix: str, seen: set[str]) -> str:
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", text.strip()).strip("-._") or "sample"
    candidate = f"{prefix}-{slug}"
    idx = 2
    while candidate.casefold() in seen:
        candidate = f"{prefix}-{slug}-{idx}"
        idx += 1
    seen.add(candidate.casefold())
    return candidate


def _load_geneva_sources(root: Path):
    sources_path = root / "mau_theu_geneva" / "sources.json"
    if not sources_path.is_file():
        return {}
    data = json.loads(sources_path.read_text(encoding="utf-8"))
    by_svg = {}
    by_pes = {}
    for item in data.get("samples", []):
        files = item.get("files", {})
        art = files.get("artwork", {})
        pes = files.get("pes", {})
        origin = item.get("artwork_origin", "unknown")
        base_lic = item.get("artwork_base_license", "unknown")
        if art.get("filename"):
            by_svg[art["filename"]] = {"origin": origin, "license": base_lic}
        if pes.get("filename"):
            by_pes[pes["filename"]] = {"origin": origin, "license": base_lic}
    return {"svg": by_svg, "pes": by_pes}


def _scan_assets(root: Path):
    pes_files = []
    emb_files = []
    art_by_dir_stem = defaultdict(list)

    for folder_name in STUDIO_DIRS:
        folder = root / folder_name
        if not folder.is_dir():
            continue
        for p in sorted(folder.rglob("*")):
            if not p.is_file():
                continue
            ext = p.suffix.lower()
            if ext == ".pes":
                pes_files.append((folder_name, p))
            elif ext == ".emb":
                emb_files.append((folder_name, p))
            elif ext in ARTWORK_EXTS:
                stem = train_pes.artwork_stem(p)
                art_by_dir_stem[(folder_name, stem)].append(p)

    # Deduplicate PES by SHA-256
    unique_pes = {}
    duplicate_pes = 0
    per_folder = {name: {"found": 0, "unique": 0, "readable": 0} for name in STUDIO_DIRS}
    for folder_name, p in pes_files:
        per_folder[folder_name]["found"] += 1
        digest = _sha256(p)
        if digest in unique_pes:
            duplicate_pes += 1
            unique_pes[digest]["duplicates"].append(p.relative_to(root).as_posix())
            continue
        per_folder[folder_name]["unique"] += 1
        stem = train_pes.artwork_stem(p)
        matched_arts = [a.relative_to(root).as_posix() for a in art_by_dir_stem.get((folder_name, stem), [])]
        unique_pes[digest] = {
            "sha256": digest,
            "folder": folder_name,
            "path": p,
            "rel_path": p.relative_to(root).as_posix(),
            "stem": stem,
            "matched_artworks": matched_arts,
            "duplicates": [],
        }

    # Unmatched EMBs (same folder + artwork_stem has no PES)
    pes_stems = {(folder_name, info["stem"]) for info in unique_pes.values() for folder_name in [info["folder"]]}
    unmatched_emb = []
    for folder_name, p in emb_files:
        if (folder_name, train_pes.artwork_stem(p)) not in pes_stems:
            unmatched_emb.append(p.relative_to(root).as_posix())

    return unique_pes, duplicate_pes, per_folder, emb_files, unmatched_emb


def _assign_family_splits(items, train_ratio=0.70, dev_ratio=0.15):
    """Assign leak-free family splits ensuring train/dev/acceptance all receive samples."""
    by_family = defaultdict(list)
    for item in items:
        by_family[item["family"]].append(item)

    # Sort families deterministically by stable SHA-256 hash of family ID
    families = sorted(by_family.keys(), key=lambda f: sha256(f.encode("utf-8")).hexdigest())
    n = len(families)
    if n < 3:
        raise ValueError("Need at least 3 distinct design families to split train/dev/acceptance.")
    n_dev = max(1, round(n * dev_ratio))
    n_acc = max(1, round(n * (1.0 - train_ratio - dev_ratio)))
    n_train = max(1, n - n_dev - n_acc)

    fam_split = {}
    for idx, fam in enumerate(families):
        if idx < n_train:
            fam_split[fam] = "train"
        elif idx < n_train + n_dev:
            fam_split[fam] = "dev"
        else:
            fam_split[fam] = "acceptance"
    for item in items:
        item["split"] = fam_split[item["family"]]
    return fam_split


def _build_synthetic_entries(syn_dir: Path, base_dir: Path, seen_ids: set[str], *, train_only: bool = False):
    summary_path = syn_dir / "summary.json"
    if not summary_path.is_file():
        return []
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    entries = []
    for item in summary.get("items", []):
        svg_p = syn_dir / item["svg"]
        vung_p = syn_dir / item["vung"]
        csv_p = syn_dir / item["csv"]
        sid = _safe_id(item["id"], "s3", seen_ids)
        assets = {}
        for role, p in (("artwork", svg_p), ("features", vung_p), ("labels", csv_p)):
            assets[role] = {
                "path": p.relative_to(base_dir).as_posix(),
                "sha256": _sha256(p),
                "source": "S3 Controlled Synthetic SVG Generator",
                "license": "In-House-Original",
                "rights_reviewed_by": "generate_synthetic_svg.py",
                "rights_reference": "Mathematical ground-truth synthetic corpus",
                "permissions": [],  # populated after split assignment
            }
        entries.append({
            "id": sid,
            "family": item["family"],
            "source_tier": "clean-s3-synthetic",
            "provenance": {"kind": "synthetic"},
            "assets": assets,
        })

    if train_only:
        for entry in entries:
            entry["split"] = "train"
    else:
        _assign_family_splits(entries, train_ratio=0.70, dev_ratio=0.15)

    baseline_count = 0
    for entry in entries:
        perm = "internal:train" if entry["split"] == "train" else "internal:evaluate"
        for asset in entry["assets"].values():
            asset["permissions"] = [perm]
        is_base = (not train_only) and (entry["split"] == "train") and (baseline_count < 3)
        entry["baseline"] = is_base
        if is_base:
            baseline_count += 1
    return entries


def _validate_materialization_paths(out_dir: Path, materialize_dir: Path):
    out_res = out_dir.resolve()
    syn_res = (out_dir / "synthetic").resolve()
    mat_res = Path(materialize_dir).resolve()
    mat_syn_res = (mat_res / "synthetic").resolve()
    if (
        mat_res == out_res
        or mat_syn_res == syn_res
        or mat_res.is_relative_to(out_res)
        or out_res.is_relative_to(mat_res)
        or mat_res.is_relative_to(syn_res)
        or syn_res.is_relative_to(mat_res)
    ):
        raise ValueError(
            f"materialize_dir ({mat_res}) must not equal or overlap out_dir ({out_res}) or synthetic ({syn_res})."
        )


def _merge_preserving_human(manifest_path: Path, new_samples: list[dict], *, overwrite: bool):
    if overwrite or not manifest_path.is_file():
        return list(new_samples), 0
    existing = json.loads(manifest_path.read_text(encoding="utf-8"))
    human_samples = [
        s for s in existing.get("samples", [])
        if isinstance(s, dict) and s.get("provenance", {}).get("kind") == "human"
    ]
    if not human_samples:
        return list(new_samples), 0
    human_ids = {s["id"].casefold() for s in human_samples if "id" in s}
    human_families = {s["family"].casefold(): s["split"] for s in human_samples if "family" in s and "split" in s}
    merged = list(human_samples)
    for item in new_samples:
        if item["id"].casefold() in human_ids:
            continue
        fam_key = item["family"].casefold()
        if fam_key in human_families and human_families[fam_key] != item["split"]:
            continue
        merged.append(item)
    return merged, len(human_samples)


def build_internal_corpus(
    root: Path,
    out_dir: Path,
    *,
    materialize_dir: Path | None = None,
    overwrite_manifest: bool = False,
):
    if materialize_dir is not None:
        _validate_materialization_paths(out_dir, materialize_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    geneva = _load_geneva_sources(root)
    unique_pes, duplicate_pes, per_folder, emb_files, unmatched_emb = _scan_assets(root)

    # Group unique PES via train_pes.sample_regions + train_pes.group_designs (read-only)
    designs = []
    ordered_infos = list(unique_pes.values())
    source_dirs = {}
    readable_infos = []
    unreadable = []
    labels_by_sha = {}
    for info in ordered_infos:
        try:
            regions, silhouette = train_pes.sample_regions(info["path"])
        except Exception as exc:
            unreadable.append((info["rel_path"], str(exc)))
            continue
        if not regions or silhouette is None:
            unreadable.append((info["rel_path"], "no regions"))
            continue
        per_folder[info["folder"]]["readable"] += 1
        readable_infos.append(info)
        designs.append(([info["path"]], regions, silhouette))
        source_dirs[info["path"]] = root / info["folder"]
        labels_by_sha[info["sha256"]] = {lbl for _, lbl in regions}

    groups = train_pes.group_designs(designs, source_dirs=source_dirs, use_filename_hints=True) if designs else []

    studio_records = []
    for info, grp in zip(readable_infos, groups):
        folder = info["folder"]
        if folder == "mau_theu_geneva":
            meta = geneva.get("pes", {}).get(info["path"].name, {})
            source_tier = "geneva-pes-sa"
            license_str = "CC-BY-SA-4.0"
            rights_ref = f"Geneva Emoji Embroidery Project ({meta.get('origin', 'unknown')} base {meta.get('license', 'unknown')})"
        elif folder == "mau_theu_2":
            source_tier = "internal-studio-pes-brand-quarantined"
            license_str = "Internal-Studio-Unverified-Brand"
            rights_ref = "mau_theu_2 (internal workshop reference only)"
        else:
            source_tier = "internal-studio-pes-image"
            license_str = "Internal-Studio-Unverified"
            rights_ref = f"{folder} internal PES archive"

        studio_records.append({
            "sha256": info["sha256"],
            "folder": folder,
            "rel_path": info["rel_path"],
            "family": f"studio-fam-{grp:04d}",
            "source_tier": source_tier,
            "license": license_str,
            "rights_reference": rights_ref,
            "matched_artworks": info["matched_artworks"],
            "duplicates_count": len(info["duplicates"]),
        })

    if studio_records:
        _assign_family_splits(studio_records, train_ratio=0.70, dev_ratio=0.15)

    # Categorize Geneva clipart SVGs (S2 clean vs CC-BY)
    clean_s2_svgs = []
    cc_by_svgs = []
    geneva_dir = root / "mau_theu_geneva"
    if geneva_dir.is_dir():
        for svg_p in sorted(geneva_dir.rglob("*.clipart.svg")):
            meta = geneva.get("svg", {}).get(svg_p.name, {})
            lic = meta.get("license", "unknown")
            rec = {
                "path": svg_p.relative_to(root).as_posix(),
                "sha256": _sha256(svg_p),
                "origin": meta.get("origin", "unknown"),
                "license": lic,
            }
            if lic in ("Apache-2.0", "MIT", "CC0-1.0", "BSD-3-Clause"):
                clean_s2_svgs.append(rec)
            else:
                cc_by_svgs.append(rec)

    # Write studio_split_plan.json (lightweight metadata, zero binary duplication)
    split_plan = {
        "schema_version": 1,
        "purpose": "internal",
        "total_pes_found": len(unique_pes) + duplicate_pes,
        "duplicate_pes": duplicate_pes,
        "unique_pes": len(unique_pes),
        "readable_pes": len(readable_infos),
        "unreadable_pes": unreadable,
        "per_folder": per_folder,
        "emb_total": len(emb_files),
        "unmatched_emb": unmatched_emb,
        "clean_s2_svgs": clean_s2_svgs,
        "cc_by_svgs": cc_by_svgs,
        "studio_pes_splits": studio_records,
    }
    (out_dir / "studio_split_plan.json").write_text(
        json.dumps(split_plan, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Build self-contained corpus_internal/manifest.json (referencing synthetic/ inside corpus_internal/)
    seen_ids = set()
    syn_dir = out_dir / "synthetic"
    syn_entries = _build_synthetic_entries(syn_dir, out_dir, seen_ids, train_only=False)
    manifest_samples = []
    for entry in syn_entries:
        item = {k: v for k, v in entry.items() if k != "source_tier"}
        manifest_samples.append(item)

    manifest_path = out_dir / "manifest.json"
    merged_samples, preserved_human = _merge_preserving_human(
        manifest_path, manifest_samples, overwrite=overwrite_manifest
    )
    manifest = {
        "schema_version": 1,
        "purpose": "internal",
        "description": "Self-contained internal corpus (preserves human-reviewed entries; combine with studio PES via --materialize-studio-dir).",
        "samples": merged_samples,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # Write inventory.md
    split_counts = Counter(r["split"] for r in studio_records)
    split_families = {
        sp: len({r["family"] for r in studio_records if r["split"] == sp})
        for sp in ("train", "dev", "acceptance")
    }
    tier_counts = Counter(r["source_tier"] for r in studio_records)
    syn_split_counts = Counter(e["split"] for e in syn_entries)

    lines = [
        "# Kiểm kê Dữ liệu Nội bộ Xưởng (`corpus_internal/`)",
        "",
        "Tài liệu này được tạo tự động bởi `tools/build_internal_manifest.py` (không sao chép file nhị phân bản quyền vào Git).",
        "",
        "## 1. Tổng hợp Kho PES / EMB / Artwork Sẵn có",
        "",
        f"- **Tổng file `.PES` tìm thấy:** `{len(unique_pes) + duplicate_pes}` (trùng byte SHA-256: `{duplicate_pes}` → **duy nhất: `{len(unique_pes)}`**; đọc được vùng: **`{len(readable_infos)}`**).",
        f"- **Số họ thiết kế độc lập (`group_designs`):** `{len({r['family'] for r in studio_records})}`.",
        f"- **Phân bổ split chống rò rỉ họ thiết kế (PES xưởng):** `train={split_counts['train']} PES ({split_families['train']} họ)`, `dev={split_counts['dev']} PES ({split_families['dev']} họ)`, `acceptance={split_counts['acceptance']} PES ({split_families['acceptance']} họ)`.",
        f"- **Tổng file `.EMB` tìm thấy:** `{len(emb_files)}` (chưa có PES cùng tên: `{len(unmatched_emb)}`).",
        f"- **SVG nguồn mở sạch trong `mau_theu_geneva` (`clean-s2-svg` — Noto Apache-2.0 / Fluent MIT):** **`{len(clean_s2_svgs)}`** file (dùng được cho cả bản thương mại về sau khi tự số hóa lại!).",
        f"- **SVG Twemoji `CC-BY-4.0` trong `mau_theu_geneva`:** `{len(cc_by_svgs)}` file.",
        "",
        "### Chi tiết theo từng thư mục",
        "",
        "| Thư mục | PES tìm thấy | PES duy nhất | PES đọc được | Nhóm bản quyền (`source_tier`) |",
        "|---|---:|---:|---:|---|",
    ]
    tier_by_folder = {
        "mau_theu": "`internal-studio-pes-image`",
        "mau_theu_2": "`internal-studio-pes-brand-quarantined` (chỉ nội bộ)",
        "mau_theu_3": "`internal-studio-pes-image`",
        "mau_theu_geneva": "`geneva-pes-sa` (PES CC-BY-SA) + `clean-s2-svg` (SVG Noto/Fluent)",
    }
    for name in STUDIO_DIRS:
        st = per_folder[name]
        lines.append(f"| `{name}` | {st['found']} | {st['unique']} | {st['readable']} | {tier_by_folder[name]} |")

    lines.extend([
        "",
        "### Thống kê theo thẻ nguồn (`source_tier`)",
        "",
    ])
    for tier, cnt in sorted(tier_counts.items()):
        lines.append(f"- `{tier}`: **{cnt}** PES")

    lines.extend([
        "",
        "## 2. Corpus Synthetic Toán học (`corpus_internal/synthetic/`)",
        "",
        f"- **Số mẫu SVG synthetic trong `corpus_internal/manifest.json`:** `{len(syn_entries)}` (`train={syn_split_counts['train']}`, `dev={syn_split_counts['dev']}`, `acceptance={syn_split_counts['acceptance']}`).",
        "- Các mẫu này có nhãn Ground-Truth 100% ở `nhan.csv` (`RUN`, `SATIN`, `TATAMI` + cột `vai_tro`).",
        "",
        "## 3. Danh sách File `.EMB` chưa có `.PES` đối ứng",
        "",
    ])
    if unmatched_emb:
        for item in unmatched_emb:
            lines.append(f"- `{item}`")
    else:
        lines.append("- Không có.")

    (out_dir / "inventory.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Write README.md
    readme_lines = [
        "# Kho Dữ liệu Huấn luyện Nội bộ Xưởng (`corpus_internal/`)",
        "",
        "Thư mục này phục vụ train **Model Nội bộ v2** (kế thừa từ `models/loai-mui.json.gz`, không phá vỡ luồng xuất PES hiện tại).",
        "",
        "## Các tệp chính",
        f"- [`inventory.md`](./inventory.md): Báo cáo kiểm kê toàn bộ 4 thư mục `mau_theu*`, danh sách {len(clean_s2_svgs)} SVG nguồn mở sạch S2 và {len(unmatched_emb)} file `.EMB` chưa có PES.",
        "- [`studio_split_plan.json`](./studio_split_plan.json): Kế hoạch chia `train / dev / acceptance` chống rò rỉ họ thiết kế kèm SHA-256 (không sao chép file nhị phân trùng vào Git).",
        "- [`manifest.json`](./manifest.json): Manifest `purpose: \"internal\"` hợp lệ (giữ nguyên các mẫu `human` đã duyệt khi cập nhật).",
        "",
        "## Lệnh train kết hợp đầy đủ 407 PES xưởng + Synthetic (không nhân bản vào Git)",
        "",
        "```bash",
        "# 1. Tạo bản dựng kết hợp tạm trong /tmp/studio_corpus (synthetic vào train, baseline đủ 3 lớp RUN/SATIN/TATAMI)",
        ".venv/bin/python -B tools/build_internal_manifest.py --out corpus_internal --materialize-studio-dir /tmp/studio_corpus",
        "",
        "# 2. Train model nội bộ v2 với train_model.py",
        ".venv/bin/python -B train_model.py train --manifest /tmp/studio_corpus/manifest.json --out /tmp/model_v2_run --new-data-weight 0.35 --feature-version 2 --algo hgb",
        "```",
    ]
    (out_dir / "README.md").write_text("\n".join(readme_lines) + "\n", encoding="utf-8")

    # Materialize combined studio PES + synthetic directory when requested
    materialized_manifest = None
    baseline_classes = set()
    if materialize_dir is not None:
        mat = Path(materialize_dir)
        mat.mkdir(parents=True, exist_ok=True)
        seen_mat = set()
        combined_samples = []

        # Copy synthetic directory strictly into split='train' (never into dev/acceptance)
        if syn_dir.is_dir():
            mat_syn = mat / "synthetic"
            if mat_syn.exists():
                shutil.rmtree(mat_syn)
            shutil.copytree(syn_dir, mat_syn)
            for entry in _build_synthetic_entries(mat_syn, mat, seen_mat, train_only=True):
                entry.pop("source_tier", None)
                entry["baseline"] = False
                combined_samples.append(entry)

        # Link/copy unique readable studio PES; ALL train PES belong to baseline so RUN/SATIN/TATAMI are covered.
        for rec in studio_records:
            src = root / rec["rel_path"]
            dst = mat / "studio_pes" / rec["rel_path"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                try:
                    os.link(src, dst)
                except OSError:
                    shutil.copy2(src, dst)
            sid = _safe_id(Path(rec["rel_path"]).stem, "pes", seen_mat)
            perm = "internal:train" if rec["split"] == "train" else "internal:evaluate"
            is_base = rec["split"] == "train"
            if is_base:
                baseline_classes.update(labels_by_sha.get(rec["sha256"], ()))
            combined_samples.append({
                "id": sid,
                "family": rec["family"],
                "split": rec["split"],
                "baseline": is_base,
                "provenance": {"kind": "heuristic"},
                "assets": {
                    "pes": {
                        "path": dst.relative_to(mat).as_posix(),
                        "sha256": rec["sha256"],
                        "source": rec["source_tier"],
                        "license": rec["license"],
                        "rights_reviewed_by": "internal-studio-manifest-builder",
                        "rights_reference": rec["rights_reference"],
                        "permissions": [perm],
                    }
                },
            })

        if studio_records and baseline_classes != {"RUN", "SATIN", "TATAMI"}:
            raise ValueError(
                f"Materialized baseline train missing required stitch classes: {sorted({'RUN', 'SATIN', 'TATAMI'} - baseline_classes)}"
            )

        mat_manifest = {
            "schema_version": 1,
            "purpose": "internal",
            "samples": combined_samples,
        }
        materialized_manifest = mat / "manifest.json"
        materialized_manifest.write_text(json.dumps(mat_manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "unique_pes": len(unique_pes),
        "readable_pes": len(readable_infos),
        "clean_s2_svgs": len(clean_s2_svgs),
        "synthetic_samples": len(syn_entries),
        "preserved_human_samples": preserved_human,
        "unmatched_emb": len(unmatched_emb),
        "materialized_manifest": str(materialized_manifest) if materialized_manifest else None,
        "materialized_baseline_classes": sorted(baseline_classes) if materialize_dir is not None else [],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out", type=Path, default=ROOT / "corpus_internal")
    parser.add_argument("--materialize-studio-dir", type=Path, default=None)
    parser.add_argument("--overwrite-manifest", action="store_true")
    args = parser.parse_args()

    result = build_internal_corpus(
        args.root,
        args.out,
        materialize_dir=args.materialize_studio_dir,
        overwrite_manifest=args.overwrite_manifest,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
