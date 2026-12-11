"""Deterministic Controlled Synthetic SVG corpus generator (>= 2,000 labelled regions)."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import mau_theu
from artwork_import import decode_pixels


# Distinct high-separation sRGB palette (hex -> BGR) so K-Means CIELAB never merges separate shapes.
PALETTE_HEX = (
    "#C82829",  # crimson
    "#1F77B4",  # steel blue
    "#2CA02C",  # green
    "#D97706",  # amber
    "#7E3AF2",  # purple
    "#0D9488",  # teal
    "#DB2777",  # magenta
    "#1E293B",  # dark slate
    "#EAB308",  # gold
    "#0284C7",  # sky
)


def _hex_to_bgr(hex_color):
    h = hex_color.lstrip("#")
    return (int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16))


def _circle_path(cx, cy, r, sweep=1):
    # Two-arc closed circle path compatible with SVG & skia-pathops
    return (
        f"M {cx - r:.3f},{cy:.3f} "
        f"A {r:.3f},{r:.3f} 0 1,{sweep} {cx + r:.3f},{cy:.3f} "
        f"A {r:.3f},{r:.3f} 0 1,{sweep} {cx - r:.3f},{cy:.3f} Z"
    )


def _rect_path(x, y, w, h, ccw=False):
    if not ccw:
        return f"M {x:.3f},{y:.3f} L {x + w:.3f},{y:.3f} L {x + w:.3f},{y + h:.3f} L {x:.3f},{y + h:.3f} Z"
    return f"M {x:.3f},{y:.3f} L {x:.3f},{y + h:.3f} L {x + w:.3f},{y + h:.3f} L {x + w:.3f},{y:.3f} Z"


def _arc_ribbon_path(cx, cy, r_in, r_out, start_deg, end_deg):
    a0, a1 = math.radians(start_deg), math.radians(end_deg)
    large = 1 if abs(end_deg - start_deg) > 180 else 0
    ox0, oy0 = cx + r_out * math.cos(a0), cy + r_out * math.sin(a0)
    ox1, oy1 = cx + r_out * math.cos(a1), cy + r_out * math.sin(a1)
    ix1, iy1 = cx + r_in * math.cos(a1), cy + r_in * math.sin(a1)
    ix0, iy0 = cx + r_in * math.cos(a0), cy + r_in * math.sin(a0)
    return (
        f"M {ox0:.3f},{oy0:.3f} "
        f"A {r_out:.3f},{r_out:.3f} 0 {large},1 {ox1:.3f},{oy1:.3f} "
        f"L {ix1:.3f},{iy1:.3f} "
        f"A {r_in:.3f},{r_in:.3f} 0 {large},0 {ix0:.3f},{iy0:.3f} Z"
    )


def _build_grid_design(design_idx, rng):
    """Build one 80x80 mm synthetic SVG with ~18-22 well-separated regions across RUN/SATIN/TATAMI."""
    elements = []
    specs = []  # list of dicts: {color_hex, cx_mm, cy_mm, label, role}

    # Layout 4x5 cell grid inside [2..78] x [2..78] mm (each cell ~18x14 mm)
    # Plus occasional border-frame or adjacent pair cells.
    palette_order = list(PALETTE_HEX)
    rng.shuffle(palette_order)
    c_iter = 0

    def next_color(avoid=None):
        nonlocal c_iter
        for _ in range(len(palette_order)):
            c = palette_order[c_iter % len(palette_order)]
            c_iter += 1
            if c != avoid:
                return c
        return palette_order[0]

    # Top anchor bar + bottom anchor bar guarantee exact 80mm span from x=0 to x=80
    # Wait: make an explicit 76mm span [2..78] -> width_mm=80 maps 76mm SVG to 80mm (scale=80/76=1.0526)
    # Better: place tiny calibration bars at x=0..80 or scale geometry in SVG units matching 80mm exactly!
    # We place left edge at x=0.0 and right edge at x=80.0 inside the first and last columns cleanly.
    cols, rows = 4, 5
    cell_w, cell_h = 18.0, 14.0
    x_offsets = [0.0, 20.5, 41.0, 62.0]  # 62 + 18 = 80.0 exact span!
    y_offsets = [0.0, 16.0, 32.0, 48.0, 64.0]

    pattern_kind = design_idx % 4

    for r in range(rows):
        for c in range(cols):
            x0, y0 = x_offsets[c], y_offsets[r]
            slot = r * cols + c

            # Force exact 0..80 boundaries on corner cells
            if slot == 0:
                # Wide TATAMI block with 2 interior holes (anchored at x=0)
                col = next_color()
                w_b, h_b = 17.0, 13.0
                d = (
                    _rect_path(x0, y0, w_b, h_b)
                    + " "
                    + _circle_path(x0 + 5.2, y0 + 6.5, 1.8, sweep=0)
                    + " "
                    + _circle_path(x0 + 11.8, y0 + 6.5, 1.8, sweep=0)
                )
                elements.append(f'<path d="{d}" fill="{col}" fill-rule="evenodd"/>')
                specs.append({"color": col, "cx": x0 + w_b / 2, "cy": y0 + h_b / 2, "label": "TATAMI", "role": "BASE_FILL"})
                continue

            if slot == 3:
                # Wide TATAMI block anchored at x=80 (x0=62, w=18) with adjacent zero-gap accent bar
                col_a = next_color()
                col_b = next_color(avoid=col_a)
                elements.append(f'<rect x="{x0:.3f}" y="{y0:.3f}" width="13.500" height="13.000" fill="{col_a}"/>')
                specs.append({"color": col_a, "cx": x0 + 6.75, "cy": y0 + 6.5, "label": "TATAMI", "role": "BASE_FILL"})
                elements.append(f'<rect x="{x0 + 13.5:.3f}" y="{y0:.3f}" width="4.500" height="13.000" fill="{col_b}"/>')
                specs.append({"color": col_b, "cx": x0 + 15.75, "cy": y0 + 6.5, "label": "SATIN", "role": "BORDER"})
                continue

            choice = (slot + pattern_kind) % 7
            if choice in (0, 1):
                # RUN: thin stroke 0.42 - 0.80 mm (straight or curved)
                col = next_color()
                sw = float(rng.uniform(0.45, 0.80))
                if choice == 0:
                    y_mid = y0 + float(rng.uniform(4.0, 10.0))
                    x_a, x_b = x0 + 1.5, x0 + 16.5
                    elements.append(
                        f'<rect x="{x_a:.3f}" y="{y_mid - sw / 2:.3f}" width="{x_b - x_a:.3f}" height="{sw:.3f}" fill="{col}"/>'
                    )
                    specs.append({"color": col, "cx": (x_a + x_b) / 2, "cy": y_mid, "label": "RUN", "role": "ACCENT"})
                else:
                    r_arc = float(rng.uniform(4.8, 6.2))
                    d = _arc_ribbon_path(x0 + 9.0, y0 + 9.0, r_arc - sw, r_arc, 200, 340)
                    elements.append(f'<path d="{d}" fill="{col}"/>')
                    specs.append({"color": col, "cx": x0 + 9.0, "cy": y0 + 9.0 - r_arc + sw / 2, "label": "RUN", "role": "ACCENT"})

            elif choice == 2:
                # Thin SATIN bar (1.25 - 2.45 mm) -> cures QA-02 RUN vs SATIN confusion
                col = next_color()
                bw = float(rng.uniform(1.30, 2.45))
                if rng.random() < 0.5:
                    elements.append(
                        f'<rect x="{x0 + 1.5:.3f}" y="{y0 + 7.0 - bw / 2:.3f}" width="15.000" height="{bw:.3f}" rx="{bw / 3:.3f}" fill="{col}"/>'
                    )
                    specs.append({"color": col, "cx": x0 + 9.0, "cy": y0 + 7.0, "label": "SATIN", "role": "BORDER"})
                else:
                    elements.append(
                        f'<rect x="{x0 + 9.0 - bw / 2:.3f}" y="{y0 + 1.0:.3f}" width="{bw:.3f}" height="12.000" rx="{bw / 3:.3f}" fill="{col}"/>'
                    )
                    specs.append({"color": col, "cx": x0 + 9.0, "cy": y0 + 7.0, "label": "SATIN", "role": "BORDER"})

            elif choice == 3:
                # Hollow SATIN ring or rounded-rect frame with hole (wall 1.6 - 3.4 mm)
                col = next_color()
                wall = float(rng.uniform(1.6, 3.2))
                if rng.random() < 0.5:
                    r_out = float(rng.uniform(5.2, 6.4))
                    r_in = max(1.6, r_out - wall)
                    d = _circle_path(x0 + 9.0, y0 + 7.0, r_out, sweep=1) + " " + _circle_path(x0 + 9.0, y0 + 7.0, r_in, sweep=0)
                else:
                    w_out, h_out = 13.5, 11.0
                    d = _rect_path(x0 + 2.2, y0 + 1.5, w_out, h_out, ccw=False) + " " + _rect_path(
                        x0 + 2.2 + wall, y0 + 1.5 + wall, w_out - 2 * wall, h_out - 2 * wall, ccw=True
                    )
                elements.append(f'<path d="{d}" fill="{col}" fill-rule="evenodd"/>')
                specs.append({"color": col, "cx": x0 + 9.0, "cy": y0 + 7.0, "label": "SATIN", "role": "BORDER"})

            elif choice == 4:
                # Curved C/U-like SATIN arc (wall 1.8 - 4.2 mm)
                col = next_color()
                wall = float(rng.uniform(1.8, 4.0))
                r_out = 6.2
                r_in = r_out - wall
                start_deg = float(rng.choice([25, 195]))
                end_deg = start_deg + float(rng.uniform(150, 230))
                d = _arc_ribbon_path(x0 + 9.0, y0 + 7.0, r_in, r_out, start_deg, end_deg)
                elements.append(f'<path d="{d}" fill="{col}"/>')
                mid_a = math.radians((start_deg + end_deg) / 2)
                r_mid = (r_in + r_out) / 2
                specs.append({
                    "color": col,
                    "cx": x0 + 9.0 + r_mid * math.cos(mid_a),
                    "cy": y0 + 7.0 + r_mid * math.sin(mid_a),
                    "label": "SATIN",
                    "role": "BORDER",
                })

            elif choice == 5:
                # Wide TATAMI block (9-16 x 8-12 mm) with 0..2 holes
                col = next_color()
                w_b = float(rng.uniform(9.5, 15.5))
                h_b = float(rng.uniform(8.5, 12.0))
                bx = x0 + (18.0 - w_b) / 2
                by = y0 + (14.0 - h_b) / 2
                n_holes = int(rng.integers(0, 3))
                d = _rect_path(bx, by, w_b, h_b)
                if n_holes == 1:
                    d += " " + _circle_path(bx + w_b / 2, by + h_b / 2, 1.8, sweep=0)
                elif n_holes == 2:
                    d += " " + _circle_path(bx + w_b * 0.32, by + h_b / 2, 1.4, sweep=0)
                    d += " " + _circle_path(bx + w_b * 0.68, by + h_b / 2, 1.4, sweep=0)
                elements.append(f'<path d="{d}" fill="{col}" fill-rule="evenodd"/>')
                specs.append({"color": col, "cx": bx + w_b / 2, "cy": by + h_b / 2, "label": "TATAMI", "role": "BASE_FILL"})

            else:
                # Enclosing SATIN border around inner TATAMI fill (zero-gap nested pair!)
                col_fill = next_color()
                col_border = next_color(avoid=col_fill)
                wall = float(rng.uniform(1.8, 3.0))
                r_in = 3.8
                r_out = r_in + wall
                cx, cy = x0 + 9.0, y0 + 7.0
                elements.append(f'<circle cx="{cx:.3f}" cy="{cy:.3f}" r="{r_in:.3f}" fill="{col_fill}"/>')
                d_ring = _circle_path(cx, cy, r_out, sweep=1) + " " + _circle_path(cx, cy, r_in, sweep=0)
                elements.append(f'<path d="{d_ring}" fill="{col_border}" fill-rule="evenodd"/>')
                specs.append({"color": col_fill, "cx": cx, "cy": cy, "label": "TATAMI", "role": "BASE_FILL"})
                specs.append({"color": col_border, "cx": cx, "cy": cy, "label": "SATIN", "role": "BORDER"})

    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="800" viewBox="0 0 80 80">\n  '
        + "\n  ".join(elements)
        + "\n</svg>\n"
    )
    return svg, specs


def _match_regions_to_specs(regions, specs, image_shape, width_mm):
    """Match extracted pixel regions 1-to-1 to ground-truth geometric specs by color + centroid."""
    h, w = image_shape[:2]
    mm_per_px = width_mm / w

    # Prepare candidate pools grouped by BGR color distance
    unmatched = list(range(len(specs)))
    matched = []
    for reg in regions:
        reg_bgr = np.asarray(reg["bgr"], dtype=np.float32)
        rx, ry, rw, rh = reg["box"]
        # Centroid of foreground pixels inside box
        ys, xs = np.nonzero(reg["mask"])
        rcx = (rx + float(xs.mean())) * mm_per_px
        rcy = (ry + float(ys.mean())) * mm_per_px

        best_idx = None
        best_score = float("inf")
        for idx in unmatched:
            sp = specs[idx]
            sp_bgr = np.asarray(_hex_to_bgr(sp["color"]), dtype=np.float32)
            c_dist = float(np.linalg.norm(reg_bgr - sp_bgr))
            if c_dist > 45.0:
                continue
            p_dist = math.hypot(rcx - sp["cx"], rcy - sp["cy"])
            score = p_dist + 0.05 * c_dist
            if score < best_score:
                best_score = score
                best_idx = idx
        if best_idx is None:
            return None
        unmatched.remove(best_idx)
        matched.append(specs[best_idx])
    if unmatched:
        return None
    return matched


def _extract_features_for_svg(svg_path, color_count, width_mm=80.0):
    image = decode_pixels(svg_path, width_mm=width_mm)
    args = SimpleNamespace(image=svg_path, width_mm=width_mm, min_area_mm2=0.18, colors=color_count)
    image, regions = mau_theu.extract_regions(args, image=image, recover_thin=True)
    return image, regions


def _region_feature_vector(region):
    if hasattr(mau_theu, "FEATURE_NAMES_V2") and "features_v2" in region:
        return region["features_v2"], 2
    return region["features"], 1


def generate_synthetic_corpus(out_dir, *, count=105, seed=42, width_mm=80.0):
    """Generate deterministic synthetic SVGs, vung.json, and 3-column nhan.csv."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)

    total_regions = 0
    class_counts = Counter()
    role_counts = Counter()
    samples_meta = []

    for i in range(count):
        sample_id = f"syn-{i + 1:03d}"
        svg_text, specs = _build_grid_design(i, rng)
        svg_path = out_dir / f"{sample_id}.svg"
        svg_path.write_text(svg_text, encoding="utf-8")

        distinct_colors = len({sp["color"] for sp in specs})
        image, regions = _extract_features_for_svg(svg_path, distinct_colors, width_mm=width_mm)
        matched = _match_regions_to_specs(regions, specs, image.shape, width_mm)
        if matched is None:
            raise RuntimeError(
                f"Region alignment mismatch in {sample_id}: extracted {len(regions)} vs expected {len(specs)}."
            )

        feature_rows = []
        feat_version = 1
        for reg in regions:
            vec, ver = _region_feature_vector(reg)
            feature_rows.append([round(float(v), 6) for v in vec])
            feat_version = ver

        vung_payload = {
            "version": feat_version,
            "width_mm": width_mm,
            "min_area_mm2": 0.18,
            "regions": feature_rows,
        }
        if feat_version == 2 and hasattr(mau_theu, "FEATURE_NAMES_V2"):
            vung_payload["feature_names"] = list(mau_theu.FEATURE_NAMES_V2)

        vung_path = out_dir / f"{sample_id}.vung.json"
        vung_path.write_text(json.dumps(vung_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

        csv_path = out_dir / f"{sample_id}.nhan.csv"
        with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["vung", "mui", "vai_tro"])
            for r_idx, sp in enumerate(matched, start=1):
                writer.writerow([r_idx, sp["label"], sp["role"]])
                class_counts[sp["label"]] += 1
                role_counts[sp["role"]] += 1
                total_regions += 1

        # Verify compatibility with mau_theu.read_labels directly
        labels = mau_theu.read_labels(csv_path, len(regions))
        assert len(labels) == len(regions)

        samples_meta.append({
            "id": sample_id,
            "family": f"syn-family-{i + 1:03d}",
            "regions": len(regions),
            "svg": svg_path.name,
            "vung": vung_path.name,
            "csv": csv_path.name,
        })

    summary = {
        "schema_version": 1,
        "seed": seed,
        "samples": count,
        "total_regions": total_regions,
        "feature_version": feat_version,
        "class_counts": dict(class_counts),
        "role_counts": dict(role_counts),
        "items": samples_meta,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def reextract_v2(out_dir, *, width_mm=80.0):
    """Re-extract vung.json in-place when mau_theu exports v2 features (after Agent 1 merges)."""
    out_dir = Path(out_dir)
    summary_path = out_dir / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    for item in summary["items"]:
        svg_path = out_dir / item["svg"]
        vung_path = out_dir / item["vung"]
        csv_path = out_dir / item["csv"]
        old = json.loads(vung_path.read_text(encoding="utf-8"))
        # Preserve color count estimate from SVG elements
        svg_text = svg_path.read_text(encoding="utf-8")
        colors = len(set(PALETTE_HEX) & set(c for c in PALETTE_HEX if c in svg_text))
        _, regions = _extract_features_for_svg(svg_path, max(1, colors), width_mm=width_mm)
        if len(regions) != len(old["regions"]):
            raise RuntimeError(f"Region count changed during v2 re-extraction for {item['id']}.")
        rows = []
        feat_version = 1
        for reg in regions:
            vec, ver = _region_feature_vector(reg)
            rows.append([round(float(v), 6) for v in vec])
            feat_version = ver
        payload = {"version": feat_version, "width_mm": width_mm, "min_area_mm2": 0.18, "regions": rows}
        if feat_version == 2 and hasattr(mau_theu, "FEATURE_NAMES_V2"):
            payload["feature_names"] = list(mau_theu.FEATURE_NAMES_V2)
        vung_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        mau_theu.read_labels(csv_path, len(rows))
    summary["feature_version"] = feat_version
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "corpus_internal" / "synthetic")
    parser.add_argument("--count", type=int, default=105)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--width-mm", type=float, default=80.0)
    parser.add_argument("--reextract-v2", action="store_true")
    args = parser.parse_args()

    if args.reextract_v2:
        summary = reextract_v2(args.out, width_mm=args.width_mm)
    else:
        summary = generate_synthetic_corpus(args.out, count=args.count, seed=args.seed, width_mm=args.width_mm)
    print(json.dumps({k: v for k, v in summary.items() if k != "items"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
