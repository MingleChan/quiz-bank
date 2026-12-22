import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import ROOT, read, save
from export import md
from legacy import validate as legacy_validate


def sample(work, out):
    ex = ROOT / "examples"
    work.mkdir(exist_ok=True)
    for path in (ex / "author").glob("*.json"):
        shutil.copy(path, work)
    for stage in ("scan", "plan", "blind", "audit", "export"):
        args = [sys.executable, str(ROOT / "scripts/cli.py"), stage]
        if stage == "scan":
            args.extend([str(ex / "星桥接口规范.md"), str(ex / "补充条款.txt")])
        subprocess.run([*args, "--work", str(work), "--out", str(out)], check=True)


class Exports(unittest.TestCase):
    def test_legacy(self):
        q = {
            "id": 1,
            "type": "single",
            "opts": ["yes", "no"],
            "q": "test",
            "ans": 0,
            "ref": "§1.1",
        }
        self.assertEqual(legacy_validate({"questions": [q]})[1][0]["ref"], "§1.1")

    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "output"
            w = Path(tmp) / "job"
            sample(w, d)
            self.assertEqual(len(list(d.rglob("*.*"))), 13)
            data = d / "data"
            qs = read(data / "questions.json")
            sources = read(data / "sources.json")
            self.assertEqual(len(qs), 30)
            stats = read(data / "manifest.json")["stats"]
            self.assertEqual(stats["reviews"]["PASS"], 30)
            self.assertEqual(stats["points"]["covered"], 30)
            self.assertEqual(len(stats["conflicts"]), 2)
            html = next(d.glob("05*")).read_text("utf8")
            embedded = json.loads(
                re.search(
                    '<script type="application/json" id="bank">(.*?)</script>',
                    html,
                    re.DOTALL,
                )[1]
            )
            self.assertEqual(embedded["questions"], qs)
            paper = next(d.glob("03*")).read_text("utf8")
            answers = next(d.glob("04*")).read_text("utf8")
            book = load_workbook(next(d.glob("02*")))
            self.assertGreaterEqual(len(book.sheetnames), 7)
            self.assertTrue(book.worksheets[0]._charts)
            for ws in book:
                self.assertTrue(ws.auto_filter.ref)
                self.assertTrue(ws.freeze_panes)
                self.assertFalse(
                    any(cell.data_type == "f" for row in ws for cell in row)
                )
            full = list(book["完整题库"].values)[1:]
            traces = list(book["答案溯源表"].values)[1:]
            self.assertEqual(len(full), 30)
            expected = []
            for row, q in zip(full, qs):
                self.assertEqual(
                    (row[0], row[7], row[14], row[15], row[28]),
                    (q["id"], q["stem"], q["key"], q["explanation"], "PASS"),
                )
                self.assertIn(md(q["stem"]), paper)
                self.assertNotIn(md(q["explanation"]), paper)
                self.assertIn("## " + q["id"] + " · " + q["key"], answers)
                self.assertIn(md(q["explanation"]), answers)
                for i, o in enumerate(q["options"]):
                    self.assertEqual(
                        (row[8 + i], row[16 + i]), (o["text"], o["explanation"])
                    )
                    self.assertIn(md(o["text"]), paper)
                    self.assertIn(md(o["explanation"]), answers)
                    for e in o["evidence"]:
                        s = sources[e["source"]]
                        self.assertIn(e["quote"], s["text"])
                        self.assertIn(md(e["quote"]), answers)
                        self.assertIn(e["source"], answers)
                        self.assertEqual(
                            s["location"], embedded["sources"][s["id"]]["location"]
                        )
                        expected.append(
                            (
                                q["id"],
                                chr(65 + i),
                                o["id"],
                                o["id"] in q["answer"],
                                o["explanation"],
                                s["file"],
                                s["version"],
                                s["chapter"],
                                s["location"],
                                s["id"],
                                e["quote"],
                            )
                        )
            self.assertEqual([r[:11] for r in traces], expected)
            book.close()
            print("已回读", len(traces), "条选项证据")
            g = read(w / "global.json")
            g["batch"] = "old"
            save(w / "global.json", g)
            r = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts/cli.py"),
                    "export",
                    "--work",
                    str(w),
                    "--out",
                    str(w / "other"),
                ],
                check=False,
                capture_output=True,
            )
            self.assertNotEqual(r.returncode, 0)
            self.assertFalse((w / "other").exists())

    def test_long_and_untrusted(self):
        from check_coverage import report
        from common import config
        from export import publish
        from extract import scan
        from validate import audit, inventory

        with tempfile.TemporaryDirectory() as tmp:
            w = Path(tmp)
            s = scan(
                w, [ROOT / "examples/星桥接口规范.md", ROOT / "examples/补充条款.txt"]
            )
            for file in (ROOT / "examples/author").glob("*.json"):
                shutil.copy(file, w)
            points, states, facts = inventory(w, s)
            c = config()
            qs = read(w / "questions.json")
            passed, results, history = audit(w, qs, points, c)
            m = read(w / "manifest.json")
            stats = report(points, s, m, states, facts, qs, passed, results, c)
            # Direct renderer robustness probe, isolated from audited artifacts.
            q = passed[0]
            q["stem"] = '=HYPERLINK("bad")'
            q["options"][0]["text"] = "</script><script>bad()</script>"
            q["explanation"] = "长" * 40000
            passed[1]["stem"] = "条件。" * 160 + "哪项符合要求？"
            publish(
                w / "out",
                c,
                m,
                s,
                states,
                facts,
                points,
                passed,
                stats,
                {
                    "current": results,
                    "history": history,
                    "invalid": [],
                    "flags": [],
                    "final": read(w / "global.json"),
                },
            )
            book = load_workbook(next((w / "out").glob("02*")))
            self.assertEqual(book["完整题库"]["H2"].data_type, "s")
            template = book["考试系统导入模板"]
            self.assertEqual(template["C3"].value, passed[1]["stem"])
            self.assertIn("超出 Excel 限制", template["K2"].value)
            verdicts = [r for r in book["质量审查报告"].values if r[0] == q["id"]]
            self.assertEqual([r[7] for r in verdicts], ["历史", "当前"])
            self.assertEqual(verdicts[-1][1], "PASS")
            self.assertEqual(
                "".join(
                    r[4]
                    for r in list(book["长文本"].values)[1:]
                    if r[:3] == ("完整题库", 2, "答案解析")
                ),
                q["explanation"],
            )
            book.close()
            self.assertNotIn(
                q["options"][0]["text"], next((w / "out").glob("05*")).read_text("utf8")
            )
