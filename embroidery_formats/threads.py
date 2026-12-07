"""Native digital palettes and CIE76 thread matching for sourced spool catalogs."""

from functools import cache, lru_cache
import json
import math
from pathlib import Path

from pyembroidery import EmbThreadJef, EmbThreadPec

from .document import CodecError, clean_thread, list_field, read_bytes, rgb

CHARTS = Path(__file__).with_name("thread_charts.json")


@cache
def charts():
    return json.loads(CHARTS.read_text(encoding="utf-8"))


@cache
def native_palette(brand):
    threads = (EmbThreadPec if brand == "Brother" else EmbThreadJef).get_thread_set()
    return tuple({"index": index, "rgb": f"#{thread.color & 0xFFFFFF:06X}",
                  "name": thread.description, "brand": brand, "number": thread.catalog_number}
                 for index, thread in enumerate(threads) if thread is not None)


@lru_cache(maxsize=4096)
def lab(color):
    def linear(channel):
        value = channel / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    r, g, b = map(linear, bytes.fromhex(color[1:]))
    xyz = ((.4124564 * r + .3575761 * g + .1804375 * b) / .95047,
           .2126729 * r + .7151522 * g + .0721750 * b,
           (.0193339 * r + .1191920 * g + .9503041 * b) / 1.08883)
    delta = 6 / 29
    x, y, z = (value ** (1 / 3) if value > delta ** 3 else value / (3 * delta ** 2) + 4 / 29
               for value in xyz)
    return 116 * y - 16, 500 * (x - y), 200 * (y - z)


def nearest(color, palette):
    target = lab(color)
    return min(palette, key=lambda row: math.dist(target, lab(row["rgb"])))


def commercial_number(entry):
    brand = entry["brand"]
    spools = charts()[brand]["spools"]
    if brand == "Brother":
        return spools.get(entry["name"], "")
    return entry["number"] if entry["number"] in spools else ""


def catalog(brand, path):
    if path:
        value = json.loads(read_bytes(Path(path), 4 * 1024 * 1024).decode("utf-8-sig"))
        declared = value.get("brand") if isinstance(value, dict) else None
        if not isinstance(declared, str) or declared.casefold() != brand.casefold():
            raise CodecError(f"The catalog must declare brand {brand}.")
        source = value.get("source")
        if not isinstance(source, str) or not source.strip():
            raise CodecError("The catalog needs a source identifying the user-owned chart.")
        entries = [clean_thread(dict(item, brand=brand)) for item in list_field(value, "threads")]
        if not entries or any(not (item["number"] and item["rgb"]) for item in entries):
            raise CodecError("Each catalog thread needs an RGB value and a spool number.")
        if len({item["number"] for item in entries}) != len(entries):
            raise CodecError("Catalog spool numbers must be unique.")
        return entries, source, "user_catalog"
    spec = charts()[brand]
    if spec["source"] is None:
        raise CodecError(f"Provide a user-owned {brand} catalog through options.catalogPath.")
    verified = [dict(entry, number=commercial_number(entry)) for entry in native_palette(brand)]
    return [entry for entry in verified if entry["number"]], spec["source"], "verified_subset"


def match_colors(document, options, warnings):
    brand = options.get("brand")
    if not isinstance(brand, str):
        raise CodecError("Select a thread brand.")
    brand = next((key for key in charts() if key.casefold() == brand.casefold()), None)
    if brand is None:
        raise CodecError("Supported brands are Brother, Janome, Madeira, and Isacord.")
    palette, source, provenance = catalog(brand, options.get("catalogPath"))
    if provenance == "verified_subset":
        warnings.append(f"{brand} matching uses verified spool numbers with approximate digital swatches.")
    colors = [rgb(options["rgb"])] if "rgb" in options else [item["rgb"] for item in document["threads"]]
    results = []
    for index, color in enumerate(colors):
        if color is None:
            warnings.append(f"Thread {index + 1} has no RGB to match.")
            continue
        entry = nearest(color, palette)
        results.append({"thread": index, "rgb": entry["rgb"], "brand": brand, "number": entry["number"],
                        "name": entry["name"], "deltaE": round(math.dist(lab(color), lab(entry["rgb"])), 4),
                        "source": source, "provenance": provenance})
    return results
