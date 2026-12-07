# Phase C Windows x64 runtime review

**Local validation only. Commercial approval pending.** The offline Windows package uses CPython 3.13 x64. The package verifier checks the base archive and each wheel against [runtime-windows-x64.json](../winforms/runtime-windows-x64.json) and preserves distribution notices. The [download lock](../winforms/requirements-windows-x64.txt) pins wheel hashes and selects no extras. The runtime excludes the optional Shapely adapter and customer-supplied thread catalogs.

| Distribution | Windows build and license evidence | Commercial gate |
|---|---|---|
| pyembroidery 1.5.1 | Pure Python, MIT. The existing wheel hash and its distribution notices stay in the package. | Existing dependency |
| svgelements 1.9.6 | Pure Python, MIT from wheel metadata and `LICENSE`. Used by the codec SVG reader. | MIT |
| pyparsing 3.3.3 | Pure Python, MIT. Diagram extras are excluded. | MIT |
| fonttools 4.69.1 | MIT. Seven CPython 3.13 x64 Cython extensions. Distribution notices and installed shared data stay with them. No extras. | MIT |
| typing_extensions 4.16.0 | Pure Python, PSF-2.0. Required by ezdxf core. | Pending written allowlist decision |
| NumPy 2.5.5 | The base runtime uses 2.5.5. Packaging installs the exact CPython 3.13 wheel. Metadata declares BSD-3-Clause, 0BSD, MIT, Zlib and CC0-1.0. The payload also carries OpenBLAS and a Microsoft C++ runtime DLL. The wheel preserves its OpenBLAS, LAPACK, RNG, libdivide, Highway and SVML notices. | Pending native redistribution review |
| ezdxf 1.4.5 | MIT. Core requires NumPy, fonttools, pyparsing and typing_extensions. The Windows wheel contains native accelerators, including `mapbox_earcut` with upstream ISC terms. The lock excludes `draw`, `draw5`, `dev` and `dev5` dependencies such as PyMuPDF or Qt. Packaging also excludes `ezdxf/addons/drawing/`. | Pending ISC decision and confirmation that the earcut notice accompanies the distributed component |
| Pillow 13.0.0 | MIT-CMU. The wheel has AVIF, WebP, FreeType, color management and core image extensions. Its notice lists Brotli, FreeType, HarfBuzz, Little CMS, libavif and dav1d, libjpeg-turbo, libpng, libwebp, OpenJPEG, libtiff, XZ and zlib-ng. Preserve the full notice. Its XZ section also lists GNU-licensed build and command-line files. The payload contains the image extensions and no XZ utilities. | Pending mapping of FreeType FTL, IJG attribution and XZ component terms to the linked binaries |
| pypdfium2 5.15.2 | BSD-3-Clause/Apache-2.0 wrappers. The Windows wheel contains `pdfium.dll` (159.0.8149.0, `sourcebuild-toolchained`, empty flags) with SHA-256 `42d87f68957d745ce9377dfb1d8d63691e19082a7ec29ff421d22779d3142b29`. BUILD_LICENSES covers Abseil, AGG, Dragonbox, fast_float, FreeType, HarfBuzz, Highway, ICU, LCMS, libjpeg-turbo, OpenJPEG, libpng, libtiff, simdutf, zlib, LLVM and platform-specific components. Android, musl and V8/XFA notices appear in the wheel's shared notice inventory. Linkage into this Windows build needs separate evidence. | Pending mapping and approval of applicable native terms, including FTL, ICU, IJG and LLVM exceptions |
| Shapely / GEOS | Shapely BSD-3-Clause and bundled GEOS LGPL-2.1. The optional local SVG path requires `MAUTHEU_DEV_SVG_GEOS=1`. The package excludes its adapter and wheels. | Pending separate decision. Commercial SVG vector-first parity remains open. |
| Thread chart data | `embroidery_formats/thread_charts.json` and its provenance README travel together. Upstream palette indexes and retail spool codes are separate. Madeira and Isacord matching uses a user-supplied catalog. | Verify the integrated chart records and provenance before release |

The pinned base ZIP contains CPython, OpenCV 5.1.0.95, NumPy 2.5.5 and resvg-py 0.5.0. This review covers the new wheels and records the outstanding license decisions. Full historical runtime certification, clean Windows installation, and real machine testing remain open.

Dependency evidence comes from the exact wheel metadata, notices and payload identified by the lock. For PDFium, see [pypdfium2 packaging](https://github.com/pypdfium2-team/pypdfium2/blob/main/setup.py). For Windows image codec options, see the [Pillow build documentation](https://github.com/python-pillow/Pillow/blob/main/docs/installation/building-from-source.rst). The PSF terms are in the [typing_extensions license](https://github.com/python/typing_extensions/blob/main/LICENSE).

## Local format evidence

| Input or output | Automated coverage |
|---|---|
| `.mtheu` | C# tests reopen a project after changing thread colors and order, removing a safe jump and editing, clearing and reapplying region settings. The exact coordinates, artwork bytes, hoop and source metadata survive. Legacy preview JSON and direct C# plan JSON reopen. Unsafe entries, duplicates, oversized manifests and unsafe replacement are rejected. |
| PES v6/v1, PEC, DST (EDR and INF), JEF, EXP, VP3, U01, XXX | The Python codec suite writes and reads back ten machine cases using edited synthetic blocks. Coverage includes palette behavior, DST/EXP companions, native JEF hoop metadata, U01 needle 15, and VP3 relocation with opt-in. The C# bridge exercises DST/EDR Unicode paths under Vietnamese locale and VP3 gap relocation. |
| HUS | The codec reads an independently specified synthetic fixture, edits it and converts it to a writable target. HUS output is disabled. |
| SVG | The codec exercises compound even-odd outline readback, layer order and bounds through svgelements. Artwork-to-stitch uses the optional vector reader for clean SVG with GEOS, and the default build returns an explicit availability error for that path. |
| Raster artwork, PDF/AI, DXF | Tests cover PNG, JPEG, WebP, BMP, TIFF, GIF frame zero, EXIF and CMYK, PDF/AI raster normalization, DXF units and a hatch hole, and Unicode CLI requests. |
| Production PDF and charts | The codec tests exercise PDF output, ordered color stages, Brother/Janome matches and user catalog provenance. |
