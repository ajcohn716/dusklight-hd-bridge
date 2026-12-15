import gzip
from pathlib import Path
import struct
import tempfile
import unittest
import os
import subprocess
import sys

from build import build
from index_gc import target


class TestBridge(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.content = self.root / "content"
        self.content.mkdir()
        self.index = self.root / "index.csv"
        self.out = self.root / "out"
        bti = struct.pack(">BxHH22xI", 14, 32, 32, 32) + bytes(512)
        self.key = target(bti, 0)
        self.index.write_text(f"res/Object/Test.arc,model.bmd,stone,{self.key}\n")

    def pack(self, data):
        name = b"tex/stone.gtx\0"
        raw = struct.pack(">4sI8x4I", b"TMPK", 1, 32, 32 + len(name), len(data), 0)
        path = self.content / "res/Object/Test.pack.gz"
        path.parent.mkdir(parents=True)
        path.write_bytes(gzip.compress(raw + name + data))

    def test_audit(self):
        self.pack(b"Gfx2")
        self.assertEqual(build(self.index, self.content, self.out, None, None), 1)
        self.assertFalse((self.out / "GZ2" / self.key).exists())

    def test_ambiguous(self):
        self.pack(b"Gfx2")
        with self.index.open("a") as f:
            f.write(
                f'res/Object/Test.arc,other.bmd,stone,{self.key.replace("_14.", "_0.")}\n'
            )
        self.assertEqual(build(self.index, self.content, self.out, None, None), 0)
        self.assertIn("ambiguous", (self.out / "report.csv").read_text())

    @unittest.skipUnless(os.getenv("GTX_EXTRACT"), "set GTX_EXTRACT to gtx_extract.py")
    def test_round_trip(self):
        from PIL import Image

        tool = Path(os.environ["GTX_EXTRACT"]).resolve()
        src = self.root / "sample.dds"
        Image.new("RGBA", (64, 64), (23, 49, 172, 255)).save(src, pixel_format="DXT1")
        subprocess.run(
            [sys.executable, str(tool), str(src)], check=True, stdout=subprocess.DEVNULL
        )
        self.pack(src.with_suffix(".gtx").read_bytes())
        self.assertEqual(build(self.index, self.content, self.out, tool, None), 1)
        self.assertEqual(
            Image.open(src).tobytes(), Image.open(self.out / "GZ2" / self.key).tobytes()
        )

    def test_channels(self):
        from build import expand

        self.assertEqual(expand(b"\x53", 2), bytes([51, 51, 51, 85]))
        self.assertEqual(expand(b"\x1f\x00", 8), bytes([255, 0, 0, 255]))
        self.assertEqual(expand(b"\x07\x11", 7), bytes([7, 7, 7, 17]))

    def test_mips(self):
        from mipmaps import finalize

        hdr = bytearray(128)
        hdr[:4] = b"DDS "
        hdr[84:88] = b"DXT1"
        struct.pack_into("<II", hdr, 12, 8, 8)
        struct.pack_into("<I", hdr, 28, 2)
        (self.root / self.key).write_bytes(hdr + bytes(32) + bytes([3]) * 8)
        finalize(self.root)
        mip = next(self.root.glob("*_mip1.dds")).read_bytes()
        self.assertEqual(mip[128:], bytes([3]) * 8)
        self.assertEqual(struct.unpack_from("<II", mip, 12), (4, 4))

    def test_regional_titles(self):
        from build import identity, compatible

        us = identity(
            "content/res/Object/Title.pack.gz", "titlelogo_r.bmd", "hZelda_R_a2"
        )
        for suffix in ["Pal", "Us", "Jp", "Eu", ""]:
            self.assertEqual(
                us,
                identity(
                    f"res/Object/Title{suffix}.arc", "titlelogo_tm.bmd", "Zelda2_TM"
                ),
            )
        self.assertNotEqual(
            identity("res/Layout/LogoPalFr.arc", "x", "x"),
            identity("res/Layout/LogoPalUk.arc", "x", "x"),
        )
        self.assertTrue(compatible(us[0], "TwilightPrincess", 608, 100, 2432, 416))
        self.assertFalse(compatible(us[0], "Nintendo", 608, 100, 2432, 416))
        self.assertFalse(
            compatible(("object", "other"), "TwilightPrincess", 608, 100, 2432, 416)
        )

    def test_palette_padding(self):
        header = bytearray(32)
        struct.pack_into(">BxHH", header, 0, 9, 8, 3)
        struct.pack_into(">HI", header, 10, 2, 64)
        struct.pack_into(">I", header, 28, 32)
        self.assertTrue(
            target(bytes(header) + bytes(24) + bytes([255]) * 8 + bytes(4), 0).endswith(
                "_$_9.dds"
            )
        )

    def test_particle_bank(self):
        from index_gc import particles
        from build import scope

        bank = struct.pack(">8sHHI", b"JPAC2-10", 0, 1, 16)
        bank += struct.pack(">4sI4x20s32s", b"TEX1", 64, b"halo", bytes(32))
        self.assertEqual(list(particles(bank)), [("halo", bytes(32))])
        self.assertEqual(
            scope("res/Particle/common.jpc"), scope("tex/Particle/common-r.jpc.gtx.gz")
        )

    def test_hud_priority(self):
        import build as bridge

        bridge.load_index(self.index, None)
        image = bytes(12) + struct.pack("<II", 128, 128)
        hud = bridge.priority("res/Layout/itemicon.pack.gz", "a", image, "converted")
        file_select = bridge.priority(
            "res/Object/fileSel.pack.gz", "b", image, "converted"
        )
        self.assertGreater(hud, file_select)
        self.assertTrue(
            bridge.compatible(("layout", "itemicon"), "lamp", 32, 64, 85, 165)
        )

    def test_material_binding(self):
        from materials import slots

        for kind, stride in [(b"MAT3", 332), (b"MAT4", 334)]:
            mat = bytearray(600)
            struct.pack_into(
                ">4sIH2xIII", mat, 0, kind, len(mat), 1, 136, 136 + stride, 480
            )
            struct.pack_into(">II", mat, 72, 540, 542)
            struct.pack_into(">8H", mat, 136 + 132, 0, *([65535] * 7))
            struct.pack_into(">H4s", mat, 486, 8, b"wall")
            struct.pack_into(">H", mat, 540, 3)
            self.assertEqual(
                slots(struct.pack(">4s8xI16x", b"J3D2", 1) + mat)[3], [("wall", 0)]
            )
