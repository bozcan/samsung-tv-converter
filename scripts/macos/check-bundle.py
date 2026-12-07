#!/usr/bin/env python3
"""Reject bundled Mach-O code that cannot run on the advertised Mac target."""
import argparse
import re
import subprocess
from pathlib import Path

MACHO_MAGIC = {bytes.fromhex(value) for value in (
    "cffaedfe", "cefaedfe", "feedfacf", "feedface", "cafebabe", "bebafeca", "cafebabf",
)}


def check(app, architecture):
    checked = 0
    for path in app.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        with path.open("rb") as stream:
            if stream.read(4) not in MACHO_MAGIC:
                continue
        subprocess.run(["lipo", "-verify_arch", architecture, str(path)], check=True)
        details = subprocess.check_output(["otool", "-arch", architecture, "-l", str(path)], text=True)
        # Only deployment commands establish the runtime requirement.
        commands = re.split(r"Load command \d+", details)
        minimums = []
        for command in commands:
            if "LC_BUILD_VERSION" in command:
                minimums += re.findall(r"minos\s+([\d.]+)", command)
            elif "LC_VERSION_MIN_MACOSX" in command:
                minimums += re.findall(r"version\s+([\d.]+)", command)
        if not minimums:
            raise RuntimeError(f"Missing deployment version: {path}")
        for version in minimums:
            numbers = tuple(int(part) for part in version.split("."))
            if numbers + (0,) * (3 - len(numbers)) > (14, 0, 0):
                raise RuntimeError(f"{path} requires macOS {version}, above 14.0")
        checked += 1
    if not checked:
        raise RuntimeError("No Mach-O code found")
    print(f"Verified {checked} Mach-O files for {architecture}, macOS 14.0")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("architecture", choices=("arm64", "x86_64"))
    args = parser.parse_args()
    check(args.app, args.architecture)
