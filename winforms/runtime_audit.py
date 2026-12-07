"""Audit packaged Windows x64 Python runtimes for forbidden binaries and PE linkage."""

import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
from zipfile import ZipFile


PE_MACHINE_AMD64 = 0x8664
PE_BINARY_SUFFIXES = (".dll", ".pyd", ".exe")

FORBIDDEN_NATIVE_PATTERNS = (
    ("ffmpeg", re.compile(r"(?:^|[^a-z0-9])(ffmpeg|avcodec|avformat|avutil|swscale|swresample|avdevice|avfilter)", re.IGNORECASE)),
    ("geos", re.compile(r"(?:^|[^a-z0-9])geos(?:_c)?(?:[^a-z0-9]|$)", re.IGNORECASE)),
    ("fribidi", re.compile(r"fribidi", re.IGNORECASE)),
    ("imagequant", re.compile(r"imagequant", re.IGNORECASE)),
    ("mupdf", re.compile(r"(?:^|[^a-z0-9])(mupdf|fitz)(?:[^a-z0-9]|$)", re.IGNORECASE)),
    ("ghostscript", re.compile(r"(?:^|[^a-z0-9])(gsdll|ghostscript)", re.IGNORECASE)),
    ("qt", re.compile(r"(?:^|[^a-z0-9])(qt5|qt6|pyside|pyqt)", re.IGNORECASE)),
)

FORBIDDEN_CV2_VIDEOIO_ATTRS = frozenset({
    "VideoCapture",
    "VideoWriter",
    "VideoWriter_fourcc",
    "CAP_FFMPEG",
    "CAP_GSTREAMER",
    "CAP_DSHOW",
    "CAP_MSMF",
    "CAP_ANY",
    "videoio_registry",
})

WINDOWS_SYSTEM_DLLS = frozenset({
    "advapi32.dll",
    "avicap32.dll",
    "bcrypt.dll",
    "bcryptprimitives.dll",
    "comctl32.dll",
    "crypt32.dll",
    "gdi32.dll",
    "iphlpapi.dll",
    "kernel32.dll",
    "msvcrt.dll",
    "ncrypt.dll",
    "ntdll.dll",
    "ole32.dll",
    "oleaut32.dll",
    "propsys.dll",
    "psapi.dll",
    "rpcrt4.dll",
    "secur32.dll",
    "setupapi.dll",
    "shell32.dll",
    "shlwapi.dll",
    "ucrtbase.dll",
    "user32.dll",
    "usp10.dll",
    "version.dll",
    "winmm.dll",
    "ws2_32.dll",
})


def is_windows_system_dll(name):
    lowered = name.lower()
    return (
        lowered in WINDOWS_SYSTEM_DLLS
        or lowered.startswith("api-ms-win-")
        or lowered.startswith("ext-ms-win-")
    )


def match_forbidden_native(name):
    basename = Path(name).name
    for label, pattern in FORBIDDEN_NATIVE_PATTERNS:
        if pattern.search(basename):
            return label
    return None


def parse_pe_dependencies(data):
    """Return machine type, static imports, and delay-load imports from a PE binary."""
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise ValueError("Not a valid MZ/PE binary.")
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_off + 24 > len(data) or data[pe_off:pe_off + 4] != b"PE\0\0":
        raise ValueError("Missing PE header signature.")
    machine, num_sections = struct.unpack_from("<HH", data, pe_off + 4)
    opt_size = struct.unpack_from("<H", data, pe_off + 20)[0]
    opt_off = pe_off + 24
    if opt_off + opt_size > len(data) or opt_size < 112:
        raise ValueError("Truncated PE optional header.")
    magic = struct.unpack_from("<H", data, opt_off)[0]
    if magic == 0x20B:
        dd_off = opt_off + 112
        num_rva = struct.unpack_from("<I", data, opt_off + 108)[0]
    elif magic == 0x10B:
        dd_off = opt_off + 96
        num_rva = struct.unpack_from("<I", data, opt_off + 92)[0]
    else:
        raise ValueError(f"Unsupported PE optional header magic: {hex(magic)}.")

    sec_off = opt_off + opt_size
    sections = []
    for index in range(num_sections):
        entry = sec_off + index * 40
        if entry + 40 > len(data):
            raise ValueError("Truncated PE section table.")
        vsize, vaddr, rsize, roff = struct.unpack_from("<IIII", data, entry + 8)
        sections.append((vaddr, max(vsize, rsize), roff))

    def rva_to_off(rva):
        if rva == 0:
            return None
        for vaddr, span, roff in sections:
            if vaddr <= rva < vaddr + span:
                offset = roff + (rva - vaddr)
                if offset < len(data):
                    return offset
        return None

    def read_cstr(offset):
        if offset is None:
            return None
        end = data.find(b"\x00", offset)
        if end == -1:
            return None
        return data[offset:end].decode("ascii", errors="replace")

    imports = []
    if num_rva > 1 and dd_off + 16 <= len(data):
        imp_rva, _ = struct.unpack_from("<II", data, dd_off + 8)
        offset = rva_to_off(imp_rva)
        if offset is not None:
            while offset + 20 <= len(data):
                ilt, ts, fc, name_rva, iat = struct.unpack_from("<IIIII", data, offset)
                if not any((ilt, ts, fc, name_rva, iat)):
                    break
                name = read_cstr(rva_to_off(name_rva))
                if name:
                    imports.append(name)
                offset += 20

    delay_imports = []
    if num_rva > 13 and dd_off + 112 <= len(data):
        dimp_rva, _ = struct.unpack_from("<II", data, dd_off + 104)
        offset = rva_to_off(dimp_rva)
        if offset is not None:
            while offset + 32 <= len(data):
                attrs, name_rva, hmod, iat, int_, biat, uiat, ts = struct.unpack_from("<IIIIIIII", data, offset)
                if not any((attrs, name_rva, hmod, iat, int_)):
                    break
                name = read_cstr(rva_to_off(name_rva))
                if name:
                    delay_imports.append(name)
                offset += 32

    return {
        "machine": machine,
        "is_x64": machine == PE_MACHINE_AMD64,
        "imports": tuple(imports),
        "delay_imports": tuple(delay_imports),
    }


def audit_runtime_zip(zip_path, *, runtime_prefix="runner/runtime/", require_pe=False):
    """Audit all native binaries under runtime_prefix in a ZIP archive.

    Raises ValueError if any forbidden native binary or forbidden PE import is found,
    or if a real PE binary has unresolved non-OS DLL dependencies.
    """
    with ZipFile(zip_path) as archive:
        runtime_entries = [
            name for name in sorted(archive.namelist())
            if name.startswith(runtime_prefix) and not name.endswith("/")
        ]
        binary_entries = [
            name for name in runtime_entries
            if name.lower().endswith(PE_BINARY_SUFFIXES)
        ]
        packaged_dlls = {
            Path(name).name.lower()
            for name in binary_entries
            if name.lower().endswith(".dll")
        }

        report_binaries = []
        for entry in binary_entries:
            forbidden = match_forbidden_native(entry)
            if forbidden is not None:
                raise ValueError(
                    f"Forbidden native binary '{forbidden}' found in packaged runtime: {entry}."
                )
            data = archive.read(entry)
            is_pe = len(data) >= 0x40 and data[:2] == b"MZ"
            if require_pe and not is_pe:
                raise ValueError(f"Expected a Windows x64 PE binary at {entry}.")
            if not is_pe:
                report_binaries.append({
                    "path": entry,
                    "size": len(data),
                    "sha256": sha256(data).hexdigest(),
                    "pe_checked": False,
                    "imports": [],
                    "delay_imports": [],
                })
                continue

            pe = parse_pe_dependencies(data)
            if not pe["is_x64"]:
                raise ValueError(f"Non-x64 Windows PE binary in runtime ({hex(pe['machine'])}): {entry}.")
            for dep in (*pe["imports"], *pe["delay_imports"]):
                dep_forbidden = match_forbidden_native(dep)
                if dep_forbidden is not None:
                    raise ValueError(
                        f"Binary {entry} imports forbidden DLL '{dep}' ({dep_forbidden})."
                    )
                if not is_windows_system_dll(dep) and dep.lower() not in packaged_dlls:
                    raise ValueError(
                        f"Binary {entry} has unresolved non-system DLL import: {dep}."
                    )
            report_binaries.append({
                "path": entry,
                "size": len(data),
                "sha256": sha256(data).hexdigest(),
                "pe_checked": True,
                "imports": list(pe["imports"]),
                "delay_imports": list(pe["delay_imports"]),
            })

    return {
        "zip": str(zip_path),
        "runtime_prefix": runtime_prefix,
        "runtime_file_count": len(runtime_entries),
        "binary_count": len(report_binaries),
        "pe_checked_count": sum(1 for item in report_binaries if item["pe_checked"]),
        "binaries": report_binaries,
    }


def find_cv2_videoio_references(source_paths):
    """Return a list of (path, line, symbol) tuples for any cv2 videoio usage."""
    findings = []
    for path in source_paths:
        tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_CV2_VIDEOIO_ATTRS:
                findings.append((str(path), node.lineno, node.attr))
            elif isinstance(node, ast.ImportFrom) and node.module and "videoio" in node.module.lower():
                findings.append((str(path), node.lineno, node.module))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                if "opencv_videoio_ffmpeg" in node.value.lower() or node.value == "OPENCV_FFMPEG_DLL_DIR":
                    findings.append((str(path), node.lineno, node.value))
    return findings


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, required=True, help="ZIP archive to audit.")
    parser.add_argument("--runtime-prefix", default="runner/runtime/",
                        help="Path prefix inside the ZIP for the embedded Python runtime.")
    parser.add_argument("--require-pe", action="store_true",
                        help="Fail if any .dll/.pyd/.exe entry is not a valid Windows x64 PE binary.")
    args = parser.parse_args(argv)
    summary = audit_runtime_zip(args.zip, runtime_prefix=args.runtime_prefix, require_pe=args.require_pe)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
