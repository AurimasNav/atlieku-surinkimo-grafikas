"""Check the signed AAB before upload and export its native symbols by ABI."""

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

PREFIX = "BUNDLE-METADATA/com.android.tools.build.debugsymbols/"
ABIS = {"arm64-v8a", "armeabi-v7a", "x86", "x86_64"}
# Only third-party binaries distributed without symbol tables. Check any symbols
# that become available even for these libraries. See docs/releasing.md.
PRESTRIPPED = {
    "libandroidx.graphics.path.so",
    "libdatastore_shared_counter.so",
    "libhermestooling.so",
    "libhermesvm.so",
    "libzstd-kmp.so",
    # Fresco
    "libgifimage.so",
    "libimagepipeline.so",
    "libnative-filters.so",
    "libnative-imagetranscoder.so",
    "libstatic-webp.so",
}


def build_id(path, symbols=False):
    headers = subprocess.check_output(
        [os.environ.get("READELF", "readelf"), "-W", "-S", "-n", str(path)],
        text=True,
        env={**os.environ, "LC_ALL": "C"},
    )
    if symbols and not re.search(r"\.symtab\s+SYMTAB\b", headers):
        raise SystemExit(f"{path.name}: missing ELF symbol table")
    match = re.search(r"Build ID: ([0-9a-f]+)", headers)
    if not match:
        raise SystemExit(f"{path.name}: missing ELF build ID")
    return match[1]


def verify(bundle, output):
    with ZipFile(bundle) as aab, tempfile.TemporaryDirectory() as tmp:
        entries = set(aab.namelist())
        libs = sorted(p for p in entries if re.fullmatch(r"[^/]+/lib/[^/]+/[^/]+\.so", p))
        verified, missing = set(), []
        for lib in libs:
            _, _, abi, name = lib.split("/")
            key = f"{abi}/{name}"
            symbol = next(
                (key + ext for ext in (".sym", ".dbg") if PREFIX + key + ext in entries), None
            )
            if not symbol:
                if name not in PRESTRIPPED:
                    missing.append(key)
                continue
            binary = Path(tmp) / name
            table = Path(tmp) / (name + ".symbols")
            binary.write_bytes(aab.read(lib))
            table.write_bytes(aab.read(PREFIX + symbol))
            if build_id(binary) != build_id(table, symbols=True):
                raise SystemExit(f"{key}: symbol build ID differs from the shipped library")
            verified.add(symbol)
        if missing:
            raise SystemExit(
                "Missing native symbols (see docs/releasing.md): " + ", ".join(missing)
            )
        for abi in sorted(ABIS):
            if not any(s.startswith(f"{abi}/libappmodules.so.") for s in verified):
                raise SystemExit(f"{abi}: missing app native library or symbols")
        with ZipFile(output, "w", ZIP_DEFLATED) as archive:
            for symbol in sorted(verified):
                archive.writestr(symbol, aab.read(PREFIX + symbol))
        summary = f"Verified native symbols for {len(verified)}/{len(libs)} libraries."
        print(summary)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as report:
                print(summary, file=report)


if __name__ == "__main__":
    verify(*sys.argv[1:])
