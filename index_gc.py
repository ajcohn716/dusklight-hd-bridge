"""Read a GameCube disc and compute Dusklight 1.1 texture names."""

import ctypes
import ctypes.util
import struct
import json
from materials import slots
from pathlib import PurePosixPath

xxh = ctypes.CDLL(ctypes.util.find_library("xxhash") or "libxxhash.so.0").XXH64
xxh.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_uint64]
xxh.restype = ctypes.c_uint64


def digest(data):
    return f"{xxh(data, len(data), 0):016x}"


def u32(data, offset):
    return struct.unpack_from(">I", data, offset)[0]


def string(data, offset):
    return data[offset : data.index(b"\0", offset)].decode("shift_jis", "replace")


def archives(f):
    if f.read(3) != b"GZ2":
        raise ValueError("Expected an uncompressed Twilight Princess GameCube ISO")
    f.seek(0x424)
    pos, size = struct.unpack(">II", f.read(8))
    f.seek(pos)
    table = f.read(size)
    count = u32(table, 8)
    dirs = [(count, PurePosixPath())]
    for i in range(1, count):
        while i >= dirs[-1][0]:
            dirs.pop()
        name, start, size = struct.unpack_from(">III", table, i * 12)
        path = dirs[-1][1] / string(table, count * 12 + (name & 0xFFFFFF))
        if name >> 24:
            dirs.append((size, path))
        elif path.suffix.lower() in (".arc", ".jpc"):
            f.seek(start)
            yield str(path), f.read(size)


def unpack(data):
    if data[:4] != b"Yaz0":
        return data
    size = u32(data, 4)
    if size > 512 * 1024**2:
        raise ValueError("Archive too large")
    out = bytearray()
    p = 16
    while len(out) < size:
        flags = data[p]
        p += 1
        for bit in (128, 64, 32, 16, 8, 4, 2, 1):
            if flags & bit:
                out.append(data[p])
                p += 1
            else:
                a, b = data[p], data[p + 1]
                p += 2
                dist = ((a & 15) << 8) + b + 1
                length = (a >> 4) + 2
                if length == 2:
                    length = data[p] + 18
                    p += 1
                if dist > len(out):
                    raise ValueError("Invalid Yaz0 distance")
                run = out[-dist:][:length]
                out.extend((run * ((length + dist - 1) // dist))[:length])
            if len(out) >= size:
                break
    return bytes(out)


def particles(data):
    if not data.startswith(b"JPAC2-10"):
        raise ValueError("Unsupported particle bank")
    pos = u32(data, 12)
    for _ in range(struct.unpack_from(">H", data, 10)[0]):
        size = u32(data, pos + 4)
        if data[pos : pos + 4] != b"TEX1" or size < 64 or pos + size > len(data):
            raise ValueError("Invalid particle texture")
        yield string(data, pos + 12), data[pos + 32 : pos + size]
        pos += size


def resources(data):
    if data[:4] != b"RARC":
        raise ValueError(f"Unsupported archive {data[:4]!r}")
    base = 32 + u32(data, 12)
    entries = 32 + u32(data, 44)
    names = 32 + u32(data, 52)
    for i in range(u32(data, 40)):
        flags, name, offset, size = struct.unpack_from(
            ">HHII", data, entries + 20 * i + 4
        )
        if flags & 0x200:
            continue
        path = string(data, names + name)
        if path.lower().endswith((".bti", ".bmd", ".bdl", ".bmt")):
            yield path, unpack(data[base + offset : base + offset + size])


def textures(name, data):
    if name.lower().endswith(".bti"):
        yield name[:-4], 0
    elif data.startswith(b"J3D"):
        p = 32
        for _ in range(u32(data, 12)):
            if data[p : p + 4] == b"TEX1":
                headers = p + u32(data, p + 12)
                names = p + u32(data, p + 16)
                for i in range(struct.unpack_from(">H", data, p + 8)[0]):
                    off = struct.unpack_from(">H", data, names + 6 + i * 4)[0]
                    yield string(data, names + off), headers + 32 * i
                return
            p += u32(data, p + 4)


def target(data, p):
    fmt, w, h = struct.unpack_from(">BxHH", data, p)
    if not w or not h or fmt not in (0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 14):
        return
    bw = 8 if fmt in (0, 1, 2, 8, 9, 14) else 4
    bh = 8 if fmt in (0, 8, 14) else 4
    size = ((w + bw - 1) // bw) * ((h + bh - 1) // bh) * (64 if fmt == 6 else 32)
    offset = u32(data, p + 28)
    pixels = data[p + offset : p + offset + size]
    if not offset or len(pixels) != size:
        return
    key = f"tex1_{w}x{h}_{digest(pixels)}"
    if fmt in (8, 9, 10):
        indices = pixels
        if fmt == 8:
            indices = [n for b in pixels for n in (b >> 4, b & 15)]
        elif fmt == 10:
            indices = [v & 16383 for v, in struct.iter_unpack(">H", pixels)]
        start = p + u32(data, p + 12)
        if start == p:
            return
        # GX tile padding can reference entries outside the loaded palette.
        # Keep the full pixel hash, wildcard just the palette as Aurora allows.
        if max(indices) >= struct.unpack_from(">H", data, p + 10)[0]:
            return f"{key}_$_{fmt}.dds"
        key += "_" + digest(
            data[start + 2 * min(indices) : start + 2 * (max(indices) + 1)]
        )
    return f"{key}_{fmt}.dds"


def index(iso):
    with open(iso, "rb") as f:
        for path, raw in archives(f):
            if path.lower().endswith(".jpc"):
                for name, bti in particles(raw):
                    key = target(bti, 0)
                    if key:
                        yield path, "particle", name, key, "[]"
                continue
            for model, data in resources(unpack(raw)):
                links = slots(data)
                for i, (name, p) in enumerate(textures(model, data)):
                    key = target(data, p)
                    if key:
                        yield path, model, name, key, json.dumps(links[i])


if __name__ == "__main__":
    import csv, sys

    csv.writer(sys.stdout).writerows(index(sys.argv[1]))
