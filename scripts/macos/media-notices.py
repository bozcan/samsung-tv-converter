#!/usr/bin/env python3
"""Copy the exact conda-forge recipes and licenses for bundled libraries."""
import argparse
import json
import shutil
from pathlib import Path


def collect(prefix, cache, frameworks, libraries, output):
    owners = {}
    for metadata in (prefix / "conda-meta").glob("*.json"):
        record = json.loads(metadata.read_text())
        for path in record["files"]:
            owners[path] = record

    packages = {}
    for name in libraries.read_text().splitlines():
        if not (frameworks / name).is_file():
            raise RuntimeError(f"Missing bundled library: {name}")
        record = owners[f"lib/{name}"]
        package = f'{record["name"]}-{record["version"]}-{record["build"]}'
        packages.setdefault(package, {"record": record, "libraries": []})["libraries"].append(name)

    output.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for package, entry in sorted(packages.items()):
        record = entry["record"]
        metadata = cache / package / "info"
        destination = output / package
        for directory in ("licenses", "recipe"):
            shutil.copytree(metadata / directory, destination / directory)
        about = json.loads((metadata / "about.json").read_text())
        manifest[package] = {
            "libraries": entry["libraries"],
            "license": record["license"],
            "package": record["url"],
            "sha256": record["sha256"],
            "source_recipe": about.get("extra", {}),
        }
    (output / "media-build-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("prefix", "cache", "frameworks", "libraries", "output"):
        parser.add_argument(argument, type=Path)
    collect(**vars(parser.parse_args()))
