"""Check that every native library in an APK works on 16 KB page-size devices.

Google Play requires this for apps targeting Android 15+. A library passes when every
ELF LOAD segment has p_align >= 16384. Chaquopy keeps Python packages' native code in
zip files under assets/ and extracts them at run time, so nested zips are searched too.
Uncompressed .so files stored directly in the APK must also start on a 16 KB boundary.

Usage: python -I tests/check_16kb.py app.apk|package.whl [--abi arm64-v8a] [--strict]
Exits 1 if a library for the checked ABI in the APK's lib/ folder fails (what Play checks
on upload). Libraries inside Chaquopy's asset zips are reported too; --strict fails on those.
"""
import argparse
import io
import struct
import sys
import zipfile

PAGE = 16384


def elf_min_align(data: bytes):
    """Smallest p_align of the PT_LOAD segments, or None if not an ELF file."""
    if data[:4] != b"\x7fELF":
        return None
    is64 = data[4] == 2
    endian = "<" if data[5] == 1 else ">"
    if is64:
        phoff, = struct.unpack_from(endian + "Q", data, 0x20)
        phentsize, phnum = struct.unpack_from(endian + "HH", data, 0x36)
    else:
        phoff, = struct.unpack_from(endian + "I", data, 0x1C)
        phentsize, phnum = struct.unpack_from(endian + "HH", data, 0x2A)
    aligns = []
    for i in range(phnum):
        off = phoff + i * phentsize
        p_type, = struct.unpack_from(endian + "I", data, off)
        if p_type != 1:  # PT_LOAD
            continue
        align, = struct.unpack_from(endian + "Q", data, off + 48) if is64 else struct.unpack_from(endian + "I", data, off + 28)
        aligns.append(align)
    return min(aligns) if aligns else None


def abi_of(path: str) -> str:
    for abi in ("arm64-v8a", "x86_64", "armeabi-v7a", "x86"):
        if abi in path or abi.replace("-", "_") in path:
            return abi
    return "?"


def walk(zf: zipfile.ZipFile, prefix: str, raw: bytes | None, results: list, abi_hint: str = "?"):
    for info in zf.infolist():
        name = info.filename
        path = prefix + name
        if name.endswith("/"):
            continue
        is_so = name.endswith(".so") or ".so." in name.rsplit("/", 1)[-1]
        looks_zip = name.endswith((".zip", ".imy", ".apk", ".aar", ".jar"))
        if not (is_so or looks_zip):
            continue
        data = zf.read(info)
        hint = abi_of(path) if abi_of(path) != "?" else abi_hint
        if is_so and data[:4] == b"\x7fELF":
            align = elf_min_align(data)
            zip_ok = None
            if raw is not None and info.compress_type == zipfile.ZIP_STORED:
                # Data offset = local header offset + 30 + name length + extra length
                n, e = struct.unpack_from("<HH", raw, info.header_offset + 26)
                zip_ok = (info.header_offset + 30 + n + e) % PAGE == 0
            results.append((hint, path, align, zip_ok))
        elif data[:4] == b"PK\x03\x04":
            try:
                walk(zipfile.ZipFile(io.BytesIO(data)), path + "!/", None, results, hint)
            except zipfile.BadZipFile:
                pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("apk")
    ap.add_argument("--abi", default="arm64-v8a", help="ABI whose failures fail the check")
    ap.add_argument("--strict", action="store_true", help="also fail on libraries inside asset zips")
    args = ap.parse_args()
    raw = open(args.apk, "rb").read()
    results = []
    # An APK's uncompressed libraries must also be 16 KB aligned in the zip; a wheel's needn't.
    is_apk = args.apk.endswith(".apk")
    walk(zipfile.ZipFile(io.BytesIO(raw)), "", raw if is_apk else None, results, abi_of(args.apk))

    failed, warned = [], []
    for abi, path, align, zip_ok in sorted(results):
        ok = align is not None and align >= PAGE and zip_ok is not False
        note = "" if zip_ok is None else ("  zip-aligned" if zip_ok else "  NOT 16KB zip-aligned")
        print(f"{'OK  ' if ok else 'FAIL'} {abi:12} align={align if align is not None else '-':>6}  {path}{note}")
        if not ok and abi == args.abi:
            (failed if args.strict or "!/" not in path else warned).append(path)
    print(f"\n{len(results)} libraries checked. {args.abi}: {len(failed)} fail in lib/, "
          f"{len(warned)} inside Chaquopy's asset zips won't load on 16 KB devices.")
    if "GITHUB_STEP_SUMMARY" in __import__("os").environ:
        with open(__import__("os").environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(f"### 16 KB page size ({args.abi})\n\n{len(failed)} of "
                    f"{sum(1 for r in results if r[0] == args.abi)} libraries fail.\n\n")
            for p in failed:
                f.write(f"- `{p}`\n")
            if warned:
                f.write(f"\n{len(warned)} Python package libraries won't load on 16 KB devices "
                        "(Play doesn't scan these):\n\n")
                for p in warned:
                    f.write(f"- `{p}`\n")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
