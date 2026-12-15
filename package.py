"""Package a local HD Bridge build as a private asset-only Dusklight mod."""
import argparse
import csv
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_STORED

GROUPS = ("items", "world", "objects", "effects", "interface")


def category(archive):
    name = archive.lower().split("/")
    if name[-1] in {"itemicon.arc", "clctres.arc", "clctresr.arc", "insectres.arc"}:
        return "items"
    return {"stage": "world", "object": "objects", "particle": "effects"}.get(
        name[-2], "interface"
    )


def package(build, output, groups):
    if not groups or not set(groups).issubset(GROUPS):
        raise ValueError("Choose one or more groups from " + ", ".join(GROUPS))
    if output.suffix != ".dusk":
        raise ValueError("Use a new .dusk output file")
    with (build / "coverage.csv").open(encoding="utf8") as f:
        keys = {
            row["target"] for row in csv.DictReader(f)
            if row["source"] and category(row["archive"]) in groups
        }
    if not keys:
        raise ValueError("No converted textures in the selected groups")
    files = []
    found = set()
    for path in sorted((build / "GZ2").glob("tex1_*.dds")):
        if path.is_symlink() or not path.is_file():
            continue
        stem = re.sub(r"_mip[0-9]+$", "", path.stem)
        key = stem.replace("_m_", "_") + ".dds"
        if key in keys:
            files.append(path)
            if stem == path.stem:
                found.add(key)
    if found != keys:
        raise ValueError("Missing base DDS files. Rebuild before packaging.")
    manifest = {
        "id": "io.github.ajcohn716.hd_bridge_local",
        "name": "HD Bridge · Local Textures",
        "version": "0.2.0",
        "description": f"{len(keys)} replacements from local dumps. Keep private.",
    }
    with ZipFile(output, "x", compression=ZIP_STORED) as z:
        z.writestr("mod.json", json.dumps(manifest))
        for path in files:
            z.write(path, "textures/" + path.name)
    return len(keys)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--groups", default=",".join(GROUPS))
    args = parser.parse_args()
    print(package(args.build, args.output, args.groups.split(",")), "private replacements")
