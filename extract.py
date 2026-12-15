"""Stage local WUD inputs for JWUDTool without putting keys on the command line."""

import argparse
from pathlib import Path
import subprocess
import tempfile


def extract(wud, disc, common, jar, output):
    for path in (wud, disc, common, jar):
        if not path.is_file():
            raise FileNotFoundError(path)
    with wud.open("rb") as f:
        if not f.read(10).startswith(b"WUP-P-AZA"):
            raise ValueError("Expected a Twilight Princess HD WUD")
    if disc.stat().st_size != 16 or common.stat().st_size != 16:
        raise ValueError("Both keys must be 16-byte binary files")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        stage = Path(tmp)
        for name, path in [
            ("game.wud", wud),
            ("game.key", disc),
            ("common.key", common),
            ("tool.jar", jar),
        ]:
            (stage / name).symlink_to(path.resolve())
        subprocess.run(
            [
                "java",
                "-jar",
                "tool.jar",
                "-in",
                str((stage / "game.wud").absolute()),
                "-out",
                str(output.resolve()),
                "-decrypt",
            ],
            cwd=stage,
            check=True,
        )
    if not any(
        p.is_file() and p.name.lower().endswith((".pack", ".pack.gz", ".gtx"))
        for p in output.rglob("*")
    ):
        raise ValueError("No HD packs found in output. Check JWUDTool diagnostics.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("wud", "disc", "common", "jar", "output"):
        parser.add_argument(name, type=Path)
    try:
        extract(**vars(parser.parse_args()))
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        parser.error(str(e))
