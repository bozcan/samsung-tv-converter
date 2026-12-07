#!/usr/bin/env python3
"""Stage FFmpeg and its Mach-O dependency closure in a macOS bundle layout."""
import argparse
import json
import shutil
import subprocess
from pathlib import Path


def run(*args):
    return subprocess.check_output(args, text=True)


def libraries(binary):
    for line in run("otool", "-L", str(binary)).splitlines()[1:]:
        yield line.strip().split(" (compatibility version", 1)[0]


def stage(ffmpeg_build, prefix, contents):
    helpers = contents / "Helpers"
    frameworks = contents / "Frameworks"
    resources = contents / "Resources"
    for directory in (helpers, frameworks, resources):
        directory.mkdir(parents=True, exist_ok=True)

    pending = []
    for name in ("ffmpeg", "ffprobe"):
        binary = helpers / name
        shutil.copy2(ffmpeg_build / name, binary)
        pending.append(binary)

    bundled = set()

    def add_library(name):
        if name in bundled:
            return
        source = prefix / "lib" / name
        if not source.is_file():
            raise RuntimeError(f"Missing dependency {name}")
        binary = frameworks / name
        if binary.exists():
            raise RuntimeError(f"Dependency conflicts with app file {binary}")
        shutil.copy2(source, binary)
        bundled.add(name)
        pending.append(binary)

    add_library("libMoltenVK.1.dylib")
    add_library("libvulkan.1.dylib")
    while pending:
        binary = pending.pop()
        dependencies = list(libraries(binary))
        if binary.suffix == ".dylib":
            dependencies = dependencies[1:]  # The first entry is this dylib's install name.
            run("install_name_tool", "-id", f"@rpath/{binary.name}", str(binary))
        for dependency in dependencies:
            if dependency.startswith(("/usr/lib/", "/System/Library/")):
                continue
            if not dependency.startswith(("@rpath/", "@loader_path/", f"{prefix}/lib/")):
                raise RuntimeError(f"Unexpected dependency of {binary}: {dependency}")
            name = Path(dependency).name
            add_library(name)
            local = f"@loader_path/{name}" if binary.parent == frameworks else f"@loader_path/../Frameworks/{name}"
            if dependency != local:
                run("install_name_tool", "-change", dependency, local, str(binary))
        run("codesign", "--force", "--sign", "-", str(binary))

    manifest = json.loads((prefix / "share/vulkan/icd.d/MoltenVK_icd.json").read_text())
    manifest["ICD"]["library_path"] = "../Frameworks/libMoltenVK.1.dylib"
    (resources / "TVConverter-MoltenVK.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return bundled


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ffmpeg_build", type=Path)
    parser.add_argument("prefix", type=Path)
    parser.add_argument("contents", type=Path)
    args = parser.parse_args()
    print("\n".join(sorted(stage(args.ffmpeg_build.resolve(), args.prefix.resolve(), args.contents.resolve()))))
