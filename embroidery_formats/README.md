# Embroidery codec

The desktop entry point is `python -X utf8 embroidery_codec.py`. Package the entry point and the `embroidery_formats` directory, including `thread_charts.json`. The codec uses the pinned MIT-licensed pyembroidery 1.5.1. It uses Pillow (HPND and MIT-CMU) for PDF. Solid SVG outline import uses the shared vector parser when installed, or svgelements (MIT) without Shapely or GEOS. Runtime codec operations are offline.

## JSON v1

Send one UTF-8 JSON object to stdin. The response is one UTF-8 JSON object on stdout. Success returns exit code 0 with `version`, `ok`, and `warnings` and the command result. Failure returns exit code 1 with `error`, `errorCode`, and `warnings`. A `lossy_conversion` error supplies the changes that need consent and leaves the destination untouched. Use `options.allowLossy: true` to opt in.

| Command | Request fields | Result |
| --- | --- | --- |
| `import` | `path` | `document` |
| `export` | `path`, `document`, optional `options` | `outputPaths` |
| `production-sheet` | PDF `path`, `document` | `outputPaths` |
| `redigitize` | `document`, `options.blockIndex` | Original `document` and `estimate` with original commands, estimated regions, paths/rings, stitch type and settings |
| `match` | `options.brand` and either `options.rgb` or `document`; optional `options.catalogPath` | `matches` with thread index, color, spool number, Delta E, and provenance |

Blocks and thread stages are ordered. A block contains a zero-based `thread` index, optional `entry: [x, y]`, and `commands`. Positions and bounds use absolute millimeters with x increasing right and y increasing down. `STITCH` penetrates with a sewn advance. `JUMP` advances without sewing. `TRIM`, `STOP`, `COLOR_CHANGE`, `NEEDLE_SET`, and `END` are non-motion operations. A block may begin with a transition, and `NEEDLE_SET` carries a one-based `needle`. `entry` anchors a block that starts with a stitch after reordering. Keep this field when editing blocks. Export places transitions and the final `END` using the edited order. `hoop` is null or an object with `widthMm` and `heightMm`. `boundsMm` covers encoded motion endpoints, including jumps. SVG outlines are ordered `outlineLayers` with `thread` and compound even-odd `rings` in millimeters. SVG export requires outline geometry.

`options.pesVersion` accepts 1 or 6 and defaults to 6. DST and EXP default to EDR, and U01 can also use a selected companion. `options.sidecar` accepts `edr`, `inf`, or `none`. Import searches the same directory and prefers EDR over INF. A unique case-insensitive stem match is accepted when a machine file with that exact alternate stem does not claim it. Malformed, ambiguous, or incorrectly sized tables are reported and skipped as a unit. Existing EDR takes priority over INF, so changing to INF at an existing destination requires a new stem or removal of the older companion. Individual output files are staged and replaced atomically. If replacement of the primary file fails after publication of a companion, the previous companion is restored. `options.overwrite: false` refuses to replace existing destinations.

PES v6 preserves RGB, and PES v1/PEC and JEF use their digital palettes. A JEF header carries a native hoop code. Other formats can validate a user-specified hoop, with no inferred hoop on import. VP3 relocates at color-stage starts, so preserving an in-block jump requires an additional same-color stage and explicit consent. Consecutive VP3 jumps may collapse to their final target. DST and EXP share the wire command for pause and color transition. HUS uses the upstream reader for import, edit, and conversion to a writable format. The [MIT OxideAV HUS encoder](https://github.com/OxideAV/oxideav-embroidery/blob/master/src/hus.rs) is a separate Rust candidate and has not been integrated or independently validated for this application.

## Thread chart provenance

The native RGB palettes are used directly from MIT pyembroidery. The shipped chart asset contains factual spool identifiers checked against the manufacturer references in the asset, with approximate RGB values from the corresponding digital palette. The verified commercial subsets cover Brother Embroidery and Janome Polyester. Format palette indices are exposed separately as `paletteIndex`. Unknown spool numbers are empty strings.

Madeira and Isacord matching requires a user-owned catalog, since a commercially redistributable catalog was not verified. The codec reads a UTF-8 JSON object with `brand`, `source`, and `threads`. Every thread needs an RGB hex string and a unique string `number`. A `name` is optional. A user catalog can also replace a built-in subset. The nearest match is computed using CIE76 Delta E over D65 CIELAB. Values displayed on a screen remain estimates of physical thread color.
