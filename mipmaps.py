"""Split a generated DDS chain for Aurora 1.1's loose texture loader."""

import struct
from pathlib import Path


def split(blob):
    header = bytearray(blob[:128])
    height, width = struct.unpack_from("<II", header, 12)
    levels = struct.unpack_from("<I", header, 28)[0]
    bc1 = header[84:88] == b"DXT1"
    if header[:4] != b"DDS " or not 1 <= levels <= max(width, height).bit_length():
        raise ValueError("Invalid DDS header")
    if not bc1 and struct.unpack_from("<5I", header, 88) != (
        32,
        255,
        65280,
        16711680,
        4278190080,
    ):
        raise ValueError("Expected RGBA8 or BC1")
    start = 128
    for _ in range(levels):
        size = (
            ((width + 3) // 4) * ((height + 3) // 4) * 8 if bc1 else width * height * 4
        )
        struct.pack_into(
            "<4I",
            header,
            8,
            0x81007 if bc1 else 0x100F,
            height,
            width,
            size if bc1 else width * 4,
        )
        struct.pack_into("<I", header, 28, 1)
        struct.pack_into("<I", header, 108, 0x1000)
        yield bytes(header) + blob[start : start + size]
        start += size
        width, height = max(1, width // 2), max(1, height // 2)
    if start != len(blob):
        raise ValueError("Unexpected DDS payload length")


def finalize(folder):
    for path in sorted(folder.glob("tex1_*.dds")):
        if "_m_" in path.stem:
            continue
        images = list(split(path.read_bytes()))
        if len(images) == 1:
            continue
        prefix, dimensions, rest = path.stem.split("_", 2)
        base = f"{prefix}_{dimensions}_m_{rest}"
        for i, image in enumerate(images):
            suffix = f"_mip{i}" if i else ""
            (folder / f"{base}{suffix}.dds").write_bytes(image)
        path.unlink()


if __name__ == "__main__":
    import sys

    finalize(Path(sys.argv[1]))
