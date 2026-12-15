"""Map J3D texture indices to named material and sampler slot pairs."""

import struct
from collections import defaultdict


def slots(data):
    result = defaultdict(list)
    if not data.startswith(b"J3D"):
        return result
    p = 32
    for _ in range(struct.unpack_from(">I", data, 12)[0]):
        kind, size = struct.unpack_from(">4sI", data, p)
        if kind in (b"MAT3", b"MAT4"):
            break
        p += size
    else:
        return result
    mat = memoryview(data)[p : p + size]

    def short(pos):
        return struct.unpack_from(">H", mat, pos)[0]

    def offset(pos):
        return struct.unpack_from(">I", mat, pos)[0]

    entries, remap, names = offset(12), offset(16), offset(20)
    table = offset(72)
    stride = 332 if kind == b"MAT3" else 334
    if not names or not table or not remap:
        return result
    for i in range(short(8)):
        start = names + short(names + 6 + 4 * i)
        name = (
            bytes(mat[start : start + 256])
            .split(b"\0")[0]
            .decode("shift_jis", "replace")
            .casefold()
        )
        record = entries + stride * short(remap + 2 * i)
        if record + stride > remap:
            return defaultdict(list)
        for sampler in range(8):
            binding = short(record + 132 + sampler * 2)
            if binding != 65535 and table + 2 * binding < offset(76):
                result[short(table + 2 * binding)].append((name, sampler))
    return result
