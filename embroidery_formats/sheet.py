"""Printable production worksheet using Pillow's PDF writer."""

from io import BytesIO
from pathlib import Path

from .document import CodecError
from .estimate import sewn_paths
from .sidecars import write_outputs

PAGE = (1240, 1754)  # A4 at 150 dpi
PREVIEW = (96, 220, 1144, 850)
ROWS = 18


def font(size, image_font):
    candidates = (
        "DejaVuSans.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        str(Path("C:/Windows/Fonts/arial.ttf")),
    )
    for candidate in candidates:
        try:
            return image_font.truetype(candidate, size)
        except OSError:
            continue
    return image_font.load_default(size=size)


def stop_rows(document):
    rows = []
    count = 0
    for block in document["blocks"]:
        thread = document["threads"][block["thread"]]
        needle = block["commands"][0].get("needle")
        stitches = 0
        for item in block["commands"]:
            if item["cmd"] == "STOP":
                rows.append((thread, needle, "Run", stitches))
                rows.append((thread, needle, "Pause", 0))
                stitches = 0
            elif item["cmd"] == "STITCH":
                stitches += 1
                count += 1
        rows.append((thread, needle, "Run", stitches))
    return rows, count


def draw_preview(page, document, image, draw, chops):
    xmin, ymin, xmax, ymax = document["boundsMm"]
    left, top, right, bottom = PREVIEW
    width, height = right - left, bottom - top
    scale = min((width - 64) / max(1, xmax - xmin), (height - 64) / max(1, ymax - ymin))
    offset_x = (right + left - (xmin + xmax) * scale) / 2
    offset_y = (top + bottom - (ymin + ymax) * scale) / 2

    def map_points(points):
        return [(x * scale + offset_x, y * scale + offset_y) for x, y in points]

    canvas = draw.Draw(page)
    canvas.rectangle(PREVIEW, fill="#F7F8FA", outline="#C9D2DF", width=2)
    for block in document["blocks"]:
        color = document["threads"][block["thread"]]["rgb"] or "#596275"
        for path in sewn_paths(block):
            points = map_points(path)
            if len(points) == 1:
                x, y = points[0]
                canvas.ellipse((x-2, y-2, x+2, y+2), fill=color)
            else:
                if min(bytes.fromhex(color[1:])) > 215:
                    canvas.line(points, fill="#8B95A4", width=5)
                canvas.line(points, fill=color, width=3)
    if not document["blocks"]:
        for layer in document["outlineLayers"]:
            color = document["threads"][layer["thread"]]["rgb"] or "#596275"
            mask = image.new("1", PAGE)
            for ring in layer["rings"]:
                part = image.new("1", PAGE)
                draw.Draw(part).polygon(map_points(ring), fill=1)
                mask = chops.logical_xor(mask, part)
            page.paste(color, (0, 0, *PAGE), mask)


def production_sheet(path, document, options, warnings):
    from PIL import Image, ImageChops, ImageDraw, ImageFont

    if document["boundsMm"] is None:
        raise CodecError("The production sheet needs a design to preview.")
    xmin, ymin, xmax, ymax = document["boundsMm"]
    rows, stitch_count = stop_rows(document)
    if not rows:
        warnings.append("The document contains outlines only. The sheet has no machine stitch count or color stops.")
    large, text, small = (font(size, ImageFont) for size in (53, 30, 23))
    pages = []
    for start in range(0, max(1, len(rows)), ROWS):
        page = Image.new("RGB", PAGE, "white")
        draw = ImageDraw.Draw(page)
        draw.text((96, 66), "Embroidery production sheet", font=large, fill="#111827")
        stats = f"{xmax - xmin:.2f} x {ymax - ymin:.2f} mm   |   {stitch_count:,} stitches"
        draw.text((96, 143), stats, font=text, fill="#374151")
        hoop = document["hoop"]
        if hoop:
            draw.text((96, 181), f'Hoop {hoop["widthMm"]:g} x {hoop["heightMm"]:g} mm',
                      font=small, fill="#374151")
        if start == 0:
            draw_preview(page, document, Image, ImageDraw, ImageChops)
        y = 903 if start == 0 else 220
        for x, title in ((98, "Stop"), (195, "Color / thread"), (780, "Thread no."), (962, "Needle"), (1070, "Stitches")):
            draw.text((x, y), title, font=small, fill="#111827")
        for index, (thread, needle, kind, count) in enumerate(rows[start:start+ROWS], start + 1):
            y += 39
            draw.line((96, y - 5, 1144, y - 5), fill="#E3E8EF")
            draw.text((98, y), f"{index:02d}", font=small, fill="#111827")
            color = thread["rgb"]
            draw.rectangle((196, y + 4, 224, y + 25), fill=color or "white", outline="#596275")
            name = "Pause" if kind == "Pause" else " ".join(filter(None, (thread["brand"], thread["name"]))) or color or "Unassigned"
            while len(name) > 1 and draw.textlength(name, font=small) > 500:
                name = name[:-2].rstrip() + "…"
            draw.text((239, y), name, font=small, fill="#111827")
            draw.text((780, y), (thread["number"] or "—")[:15], font=small, fill="#111827")
            draw.text((962, y), str(needle) if needle is not None else "—", font=small, fill="#111827")
            draw.text((1144, y), f"{count:,}", anchor="ra", font=small, fill="#111827")
        draw.text((96, 1665), f"Page {len(pages) + 1} / {max(1, (len(rows) + ROWS - 1) // ROWS)}",
                  font=small, fill="#596275")
        pages.append(page)
    data = BytesIO()
    try:
        pages[0].save(data, format="PDF", resolution=150, save_all=True, append_images=pages[1:])
    finally:
        for page in pages:
            page.close()
    return write_outputs(path, data.getvalue(), overwrite=options.get("overwrite", True))
