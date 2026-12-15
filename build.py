"""Generate a loose DDS pack locally from user-owned sources."""

import argparse
import json
import unicodedata
from materials import slots
import csv
import gzip
import re
import struct
import sys
from collections import defaultdict
from pathlib import Path

from mipmaps import finalize
from index_gc import string, u32, unpack


def members(path):
    raw = path.read_bytes()
    if raw.startswith(b"\x1f\x8b"):
        raw = gzip.decompress(raw)
    raw = unpack(raw)
    if raw.startswith(b"Gfx2"):
        yield path.name, raw
        return
    if raw[:4] != b"TMPK":
        raise ValueError(f"Unknown pack format {raw[:4]!r}")
    for i in range(u32(raw, 4)):
        n, p, size = struct.unpack_from(">III", raw, 16 + i * 16)
        name = string(raw, n)
        if name.lower().endswith(".gtx"):
            if p + size > len(raw):
                raise ValueError("Truncated GTX")
            yield name, raw[p : p + size]


def scope(path):
    parts = Path(path.lower().removesuffix(".gz")).with_suffix("").parts
    if path.lower().endswith(".jpc.gtx.gz"):
        return "particle", Path(path).name.lower().removesuffix(
            ".jpc.gtx.gz"
        ).removesuffix("-r")
    if "res" in parts:
        parts = parts[parts.index("res") + 1 :]
    # Keep language-specific layout and font archives separate.
    if len(parts) == 2 and parts[0] == "object":
        family = re.fullmatch(
            r"(title|logo)(?:pal|us|usa|jp|jpn|eu|eur|ntsc)?", parts[1]
        )
        if family:
            return ("object", family[1])
    return parts


from index_gc import resources, textures, particles
from contextlib import redirect_stdout
import io
import multiprocessing
import numpy as np


def expand(data, fmt):
    if fmt == 26:
        return data
    v = np.frombuffer(data, dtype=np.uint8)
    if fmt == 1:
        return v.repeat(4).tobytes()
    if fmt == 2:
        intensity, alpha = (v & 15) * 17, (v >> 4) * 17
    elif fmt == 7:
        intensity, alpha = v[::2], v[1::2]
    elif fmt == 8:
        x = v.view("<u2")
        r, g, b = x & 31, (x >> 5) & 63, x >> 11
        return (
            np.stack(
                (r * 255 // 31, g * 255 // 63, b * 255 // 31, np.full_like(r, 255)), 1
            )
            .astype("u1")
            .tobytes()
        )
    else:
        raise ValueError(f"Unknown format {fmt}")
    return np.stack((intensity, intensity, intensity, alpha), 1).tobytes()


def convert(gfd, i):
    fmt = gfd.format[i]
    w, h = gfd.width[i], gfd.height[i]
    with redirect_stdout(io.StringIO()):
        hdr, levels = gtx.get_deswizzled_data(i, gfd)
    if not levels:
        raise ValueError("No pixels")
    if fmt != 49:
        levels = [expand(data, fmt) for data in levels]
        hdr = gtx.dds.generateHeader(
            len(levels), w, h, 28, [0, 1, 2, 3], w * h * 4, False
        )
    for level in levels:
        expected = ((w + 3) // 4) * ((h + 3) // 4) * 8 if fmt == 49 else w * h * 4
        if len(level) != expected:
            raise ValueError("Bad mip size")
        w, h = max(1, w // 2), max(1, h // 2)
    return bytes(hdr) + b"".join(levels)


def identity(path, model, name):
    archive = scope(path)
    model, name = model.lower(), unicodedata.normalize("NFKC", name).casefold()
    if archive == ("object", "title") and model.startswith("titlelogo"):
        model = "titlelogo.bmd"
        if re.fullmatch(r"h?zelda2?_(?:tm|r)(?:_a2)?", name):
            name = "zelda-wordmark"
        elif re.fullmatch(r"szelda_(?:tm|r)_shadow", name):
            name = "zelda-shadow"
    if archive[0] == "particle" and name in ("zlf_rainbow_01", "zl2_ring_halo02_01"):
        name = name[:-3]
    return archive, model, name


def compatible(archive, name, w, h, x, y):
    if x < w or y < h:
        return False
    if name.lower() == "twilightprincess" and archive != ("object", "title"):
        return w * y == h * x
    # GameCube UVs are normalized. The remake often changed the aspect
    # ratio of an exact texture, especially on equipment and stage models.
    if archive in (("layout", "itemicon"), ("layout", "dmapres")) or archive[0] in (
        "stage",
        "particle",
        "fieldmap",
    ):
        return True
    if archive[0] == "object" and archive != ("object", "title"):
        return True
    if w * y == h * x or (archive[0] == "layout" and abs(w * y - h * x) <= 0.1 * w * y):
        return True
    # The HD subtitle includes 16 extra rows in a normalized UV rectangle.
    return (
        archive == ("object", "title")
        and name.lower() == "twilightprincess"
        and (w, h, x, y) == (608, 100, 2432, 416)
    )


def load_index(index, overrides):
    global lookup, manual, bindings, ordered
    bindings = defaultdict(set)
    ordered = defaultdict(list)
    lookup = defaultdict(set)
    known = set()
    with index.open(encoding="utf8") as f:
        for arc, model, name, key, *extra in csv.reader(f):
            if not re.fullmatch(
                r"tex1_[1-9][0-9]*x[1-9][0-9]*_[0-9a-f]{16}(?:_(?:[0-9a-f]{16}|\$))?_[0-9]+[.]dds",
                key,
            ):
                raise ValueError("Invalid target")
            archive, model, name = identity(arc, model, name)
            ordered[archive, model, name].append(key)
            if extra:
                for material, unit in json.loads(extra[0]):
                    bindings[archive, model, material, unit].add(key)
            for m in (model, ""):
                lookup[archive, m, name].add(key)
            known.add(key)
    manual = {}
    if overrides:
        with overrides.open(encoding="utf8") as f:
            for pack, member, key in csv.reader(f):
                if key not in known:
                    raise ValueError(f"Unknown override target {key}")
                manual[pack, member] = key


# Artwork reused in another room or renamed together with its material.
# Restrict each fallback to the listed archive and layer.
ALIASES = {
    ("object/obj_prop0", "s_lv7_propera"): ("object/obj_prop0", "j_lv7_propera"),
    ("object/obj_prop1", "s_lv7_propera"): ("object/obj_prop1", "j_lv7_propera"),
    ("stage/d_mn04/r04_00", "z_lv2_funkawall"): ("stage/d_mn04/r04_00", "r_funkawall"),
    ("stage/d_mn04/r04_00", "q_rockwall01"): ("stage/d_mn04/r04_00", "q_rockwall02"),
    ("stage/d_mn10/stg_00", "e_lv4mizo"): ("object/p_pcndl", "e_lv4mizo"),
    ("stage/f_sp110/r00_00", "h_enkei"): ("stage/f_sp109/r00_00", "h_enkei"),
    ("stage/f_sp127/r00_00", "f_turi_enkei_tree_color_a"): (
        "stage/f_sp127/r00_00",
        "a_turi_enkei_tree_color",
    ),
    ("object/@bg0080", "f_turi_gake_spr"): ("stage/f_sp127/r00_00", "f_turi_gake"),
    ("object/@bg0080", "f_ne_wood_00"): ("stage/f_sp127/r00_00", "f_ne_wood_00"),
    ("object/@bg0080", "f_turikabe01"): ("stage/f_sp127/r00_00", "f_turikabe01"),
    ("stage/r_sp01/r01_00", "c_tuchikabe"): ("stage/r_sp01/r01_00", "h_tuti_wall"),
}


def scan(path):
    pack = path.relative_to(root).as_posix()
    arc = Path(str(path).removesuffix(".gz")).with_suffix(".arc")
    rows = []
    try:
        models = {}
        links = {}
        if pack.lower().endswith(".jpc.gtx.gz"):
            bank = path.parents[2] / "res" / "Particle" / path.name[:-7]
            models["particle"] = [(n, 0) for n, b in particles(bank.read_bytes())]
        elif arc.is_file():
            for name, data in resources(unpack(arc.read_bytes())):
                models[name.lower()] = list(textures(name, data))
                links[name.lower()] = slots(data)
        for member, data in members(path):
            model = (
                "particle"
                if pack.lower().endswith(".jpc.gtx.gz")
                else Path(member).stem.lower()
            )
            entries = models.get(model)
            if not entries and model.endswith((".bmd", ".bdl", ".bfn")):
                rows.append((pack, member, "", "", "missing model or empty", None))
                continue
            if not entries:
                entries = [(model.removesuffix(".bti"), 0)]
            gfd = None
            if gtx:
                if len(data) <= 64:
                    continue
                gfd = gtx.readGFD(data)
                if gfd.numImages != len(entries):
                    rows.append((pack, member, "", "", "image count mismatch", None))
                    continue
            occurrence = defaultdict(int)
            for i, (name, _) in enumerate(entries):
                label = member + "#" + str(i) if len(entries) > 1 else member
                archive, resource, layer = identity(pack, model, name)
                choices = lookup.get((archive, resource, layer)) or lookup.get(
                    (archive, "", layer), set()
                )
                linked = set()
                for material, unit in links.get(model, {}).get(i, []):
                    matches = bindings.get((archive, resource, material, unit), set())
                    if len(matches) == 1:
                        linked.update(matches)
                same = ordered.get((archive, resource, layer), [])
                slot = occurrence[layer]
                occurrence[layer] += 1
                key = manual.get((pack, label))
                if not key and len(choices) == 1:
                    key = next(iter(choices))
                if not key and len(choices & linked) == 1:
                    key = next(iter(choices & linked))
                if (
                    not key
                    and len(choices) > 1
                    and len(same)
                    == sum(n.casefold() == name.casefold() for n, _ in entries)
                ):
                    key = same[slot]
                targets = {key: "converted"} if key else {}
                # Use named material and sampler only when a direct match
                # is absent for the target, even across multiple HD members.
                if len(linked) == 1 and (pack, label) not in manual:
                    targets.setdefault(next(iter(linked)), "material")
                if (pack, label) not in manual:
                    alias = ALIASES.get(("/".join(archive), layer))
                    if alias:
                        dest, old = alias
                        keys = lookup.get((tuple(dest.split("/")), "", old), set())
                        if len(keys) == 1:
                            targets.setdefault(next(iter(keys)), "alias")
                    if archive == ("layout", "itemicon"):
                        for menu in ("clctres", "clctresr", "insectres", "skillres"):
                            for k in lookup.get((("layout", menu), "", layer), ()):
                                if key and k.split("_")[1] == key.split("_")[1]:
                                    targets.setdefault(k, "icon")
                if not targets:
                    rows.append(
                        (
                            pack,
                            label,
                            name,
                            "",
                            "ambiguous" if choices else "unmatched",
                            None,
                        )
                    )
                payload = None
                for target, method in targets.items():
                    if not gfd:
                        rows.append((pack, label, name, target, "candidate", None))
                        continue
                    w, h = map(int, target.split("_")[1].split("x"))
                    x, y = gfd.width[i], gfd.height[i]
                    status = method
                    if not compatible(archive, name, w, h, x, y):
                        status = "incompatible shape"
                    elif (x, y) == (w, h) and not same_size:
                        status = "original size"
                    elif payload is None:
                        try:
                            payload = convert(gfd, i)
                        except (ValueError, IndexError, SystemExit) as e:
                            status = f"conversion error {e}"
                    rows.append(
                        (
                            pack,
                            label,
                            name,
                            target,
                            status,
                            payload if status == method else None,
                        )
                    )
    except (
        ValueError,
        struct.error,
        IndexError,
        gzip.BadGzipFile,
        EOFError,
        SystemExit,
    ) as e:
        rows.append((pack, "", "", "", f"archive error {e}", None))
    return rows


def priority(pack, label, payload, method):
    # An identical GameCube texture can be shared by gameplay and menus.
    # Keep a stable winner independent of worker completion order.
    h, w = struct.unpack_from("<II", payload, 12)
    archive = scope(pack)
    return (
        (pack, label) in manual,
        method in ("converted", "icon"),
        w * h,
        archive == ("layout", "itemicon"),
        method == "material",
        archive != ("object", "filesel"),
        pack,
        label,
    )


def build(index, content, out, converter, overrides, jobs=1, include_same_size=True):
    global root, gtx, same_size
    root, gtx, same_size = content, None, include_same_size
    if converter:
        if converter.name != "gtx_extract.py" or not converter.is_file():
            raise ValueError("Specify the path to GTX-Extractor gtx_extract.py")
        sys.path.insert(0, str(converter.resolve().parent))
        import gtx_extract as gtx
    load_index(index, overrides)
    files = sorted(
        p
        for p in content.rglob("*")
        if p.is_file()
        and p.name.lower().endswith((".pack", ".pack.gz", ".gtx", ".gtx.gz"))
    )
    if not files:
        raise ValueError("No packs or GTX files found")
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    dest = out / "GZ2"
    dest.mkdir()
    seen, candidates = {}, set()
    records = []
    with (out / "report.csv").open("w", newline="", encoding="utf8") as f:
        log = csv.writer(f)
        log.writerow(["pack", "member", "texture", "target", "status"])
        pool = multiprocessing.get_context("fork").Pool(jobs) if jobs > 1 else None
        try:
            batches = pool.imap_unordered(scan, files) if pool else map(scan, files)
            for batch in batches:
                for pack, label, name, key, status, payload in batch:
                    if key:
                        candidates.add(key)
                    if payload:
                        score = priority(pack, label, payload, status)
                        if key not in seen or score > seen[key]:
                            seen[key] = score
                            (dest / key).write_bytes(payload)
                    records.append((pack, label, name, key, status))
            for pack, label, name, key, status in sorted(records):
                if status in ("converted", "material", "icon", "alias") and seen[key][
                    -2:
                ] != (pack, label):
                    status = "alternate"
                log.writerow([pack, label, name, key, status])
        finally:
            if pool:
                pool.terminate()
                pool.join()
    if converter:
        finalize(dest)
    count = len(seen)
    with index.open(encoding="utf8") as src, (out / "coverage.csv").open(
        "w", newline="", encoding="utf8"
    ) as f:
        writer = csv.writer(f)
        writer.writerow(["archive", "model", "texture", "target", "source", "member"])
        for row in csv.reader(src):
            winner = seen.get(row[3])
            writer.writerow(row[:4] + (list(winner[-2:]) if winner else ["", ""]))
    print(f"{len(candidates)} candidates, {count} replacements. See {out}/report.csv")
    return count if converter else len(candidates)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("content", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--converter",
        type=Path,
        help="GTX-Extractor gtx_extract.py. Omit for name audit only.",
    )
    parser.add_argument("--overrides", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument(
        "--include-same-size", action="store_true", default=True, help=argparse.SUPPRESS
    )
    parser.add_argument(
        "--upgrades-only", action="store_false", dest="include_same_size"
    )
    args = parser.parse_args()
    if not build(**vars(args)):
        sys.exit("No usable matches")
