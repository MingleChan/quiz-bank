"""Build distributable archives from an export of the bundled example."""

import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from common import ROOT, check, read
from extract import PARSER_VERSION


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("output", type=Path, help="examples/replay.py 生成的目录")
    ap.add_argument("--dest", type=Path, default=ROOT / "dist")
    a = ap.parse_args()
    author = ROOT / "examples/author"
    sample = read(a.output / "data/reviews.json")
    check(sample["final"] == read(author / "global.json"), "仅打包随附示例")
    check(
        read(a.output / "data/manifest.json").get("parser_version") == PARSER_VERSION,
        "示例来自旧解析器，请重新运行 examples/replay.py",
    )
    docs = [
        "README.md",
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
        "CHANGELOG.md",
        "TEST_REPORT.md",
    ]
    files = [ROOT / x for x in docs + ["SKILL.md", "requirements.txt", "config.yaml"]]
    for pattern in (
        "scripts/*.py",
        "references/*.md",
        "schemas/*.json",
        "assets/*.html",
        "tests/*.py",
        "examples/*.py",
        "examples/author/*.json",
    ):
        files.extend(sorted(ROOT.glob(pattern)))
    inputs = [ROOT / "examples/星桥接口规范.md", ROOT / "examples/补充条款.txt"]
    files.extend(inputs)
    a.dest.mkdir(parents=True, exist_ok=True)
    sums = []

    def pack(name, items):
        target = a.dest / (name + "-v1.0.2.zip")
        with ZipFile(target, "w", compression=ZIP_DEFLATED) as z:
            for path, rel in items:
                check(not path.is_symlink(), str(path))
                z.write(path, name + "/" + rel.as_posix())
        with ZipFile(target) as z:
            check(z.testzip() is None, "归档校验失败")
        sums.append(
            hashlib.sha256(target.read_bytes()).hexdigest() + "  " + target.name
        )

    pack("exam-question-generator", [(p, p.relative_to(ROOT)) for p in files])
    example = [(p, Path("input") / p.name) for p in inputs]
    example.extend((ROOT / k, Path(k)) for k in docs)
    for name in (
        "01_考点清单.md",
        "02_考试题库.xlsx",
        "03_模拟试卷.md",
        "04_标准答案及原文出处.md",
        "05_离线刷题系统.html",
        "06_考点覆盖率报告.md",
        "07_题目质量审查报告.md",
        "08_文档解析完整性报告.md",
        "data/sources.json",
        "data/knowledge.json",
        "data/questions.json",
        "data/reviews.json",
        "data/manifest.json",
    ):
        example.append((a.output / name, Path("output") / name))
    pack("exam-question-generator-examples", example)
    (a.dest / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="ascii")
    print(*sums, sep="\n")


if __name__ == "__main__":
    main()
