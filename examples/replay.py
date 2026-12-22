"""Replay the included author and isolated reviewer artifacts only."""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    cli = Path(__file__).resolve().parents[1] / "scripts/cli.py"
    ex = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("output"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)

        def run(stage, *paths):
            subprocess.run(
                [
                    sys.executable,
                    str(cli),
                    stage,
                    *map(str, paths),
                    "--work",
                    str(work),
                    "--out",
                    str(args.out),
                ],
                check=True,
            )

        run("scan", ex / "星桥接口规范.md", ex / "补充条款.txt")
        run("record", ex / "author/facts.json")
        for name in ("knowledge", "questions", "reviews", "global"):
            shutil.copy(ex / "author" / (name + ".json"), work)
        for stage in ("plan", "confirm", "blind", "audit", "export"):
            run(stage)


if __name__ == "__main__":
    main()
