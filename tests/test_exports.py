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
    for stage in ("scan", "plan", "confirm", "blind", "audit", "export"):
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
            self.assertTrue(stats["confirmed"])
            self.assertEqual(stats["recommendation"]["recommended"], 30)
            self.assertEqual(stats["confirmation"]["decision"], "recommended")
            self.assertTrue(all(q["documents"] == ["星桥接口规范.md"] for q in qs))
            html = next(d.glob("05*")).read_text("utf8")
            embedded = json.loads(
                re.search(
                    '<script type="application/json" id="bank">(.*?)</script>',
                    html,
                    re.DOTALL,
                )[1]
            )
            self.assertEqual(embedded["questions"], qs)
            self.assertEqual(embedded["documents"], ["星桥接口规范.md", "补充条款.txt"])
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

    def test_multi_document_export(self):
        from check_coverage import report
        from common import config
        from export import publish
        from extract import scan
        from validate import audit, inspect_bank, inventory, token

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            docs = root / "docs"
            docs.mkdir()
            (docs / "alpha.md").write_text("# A\n规则A：超时为 5 秒。\n", encoding="utf8")
            (docs / "beta.md").write_text("# B\n规则B：端口为 8080。\n", encoding="utf8")
            (docs / "gamma.md").write_text("# C\n规则C：重试最多 3 次。\n", encoding="utf8")
            (docs / "empty.txt").write_text("无考查条款说明。\n", encoding="utf8")
            w = root / "work"
            s = scan(w, [docs])
            by_file = {}
            for sid, b in s.items():
                if "规则" in b["text"]:
                    by_file[b["file"]] = b
            facts = {
                sid: ([b["text"]] if "规则" in b["text"] else [])
                for sid, b in s.items()
            }
            save(w / "facts.json", facts)
            ks = [
                {
                    "id": "K1",
                    "name": "超时设置",
                    "category": "参数",
                    "description": "超时为 5 秒",
                    "priority": "P0",
                    "reason": "关键超时阈值",
                    "type": "single",
                    "difficulty": "easy",
                    "pitfall": "误记秒数",
                    "related": [],
                    "evidence": [
                        {"source": by_file["alpha.md"]["id"], "quote": "规则A：超时为 5 秒。"}
                    ],
                    "conflict": "",
                },
                {
                    "id": "K2",
                    "name": "服务端口",
                    "category": "参数",
                    "description": "端口为 8080",
                    "priority": "P0",
                    "reason": "连接端口",
                    "type": "single",
                    "difficulty": "medium",
                    "pitfall": "误用 80",
                    "related": [],
                    "evidence": [
                        {"source": by_file["beta.md"]["id"], "quote": "规则B：端口为 8080。"}
                    ],
                    "conflict": "",
                },
                {
                    "id": "K3",
                    "name": "重试次数",
                    "category": "约束",
                    "description": "重试最多 3 次",
                    "priority": "P1",
                    "reason": "避免重试风暴",
                    "type": "single",
                    "difficulty": "hard",
                    "pitfall": "误记次数",
                    "related": ["K1"],
                    "evidence": [
                        {"source": by_file["gamma.md"]["id"], "quote": "规则C：重试最多 3 次。"}
                    ],
                    "conflict": "",
                },
            ]
            save(w / "knowledge.json", ks)
            points, states, active_facts = inventory(w, s)

            def make_q(qid, point_ids, diff, stem, ok_text, ev_main, ev_alt=None):
                ev_alt = ev_alt or ev_main
                return {
                    "id": qid,
                    "type": "single",
                    "points": point_ids,
                    "difficulty": diff,
                    "stem": stem,
                    "options": [
                        {"id": "A", "text": ok_text, "explanation": "符合原文", "evidence": [ev_main]},
                        {"id": "B", "text": ok_text + "（错1）", "explanation": "与原文不符", "evidence": [ev_alt]},
                        {"id": "C", "text": ok_text + "（错2）", "explanation": "与原文不符", "evidence": [ev_main]},
                        {"id": "D", "text": ok_text + "（错3）", "explanation": "与原文不符", "evidence": [ev_main]},
                    ],
                    "answer": ["A"],
                    "explanation": "按原文判定 A 正确。",
                }

            ev_a = {"source": by_file["alpha.md"]["id"], "quote": "规则A：超时为 5 秒。"}
            ev_b = {"source": by_file["beta.md"]["id"], "quote": "规则B：端口为 8080。"}
            ev_c = {"source": by_file["gamma.md"]["id"], "quote": "规则C：重试最多 3 次。"}
            qs = [
                make_q("Q1", ["K1"], "easy", "超时时间为多少？", "5 秒", ev_a),
                make_q("Q2", ["K2"], "medium", "服务端口为多少？", "8080", ev_b),
                make_q("Q3", ["K3"], "hard", "超时后最多重试几次？", "3 次", ev_c, ev_a),
            ]
            save(w / "questions.json", qs)
            c = config()
            qs = inspect_bank(w, points, s, c)
            reviews = [
                {
                    "id": q["id"],
                    "token": token(q, points),
                    "method": "isolated",
                    "answer": q["answer"],
                    "status": "PASS",
                    "reason": "一致",
                }
                for q in qs
            ]
            save(w / "reviews.json", reviews)
            passed, results, history = audit(w, qs, points, c)
            m = read(w / "manifest.json")
            stats = report(points, s, m, states, active_facts, qs, passed, results, c)
            self.assertEqual(
                stats["recommendation"]["by_document"],
                {"alpha.md": 1, "beta.md": 1, "empty.txt": 0, "gamma.md": 1},
            )
            publish(
                root / "out",
                c,
                m,
                s,
                states,
                active_facts,
                points,
                passed,
                stats,
                {
                    "current": results,
                    "history": history,
                    "invalid": [],
                    "flags": [],
                    "final": {"batch": "test", "status": "PASS", "reason": "ok"},
                },
            )
            exported_qs = read(root / "out/data/questions.json")
            self.assertEqual(
                [q["documents"] for q in exported_qs],
                [["alpha.md"], ["beta.md"], ["alpha.md", "gamma.md"]],
            )
            html = (root / "out/05_离线刷题系统.html").read_text("utf8")
            embedded = json.loads(
                re.search(
                    '<script type="application/json" id="bank">(.*?)</script>',
                    html,
                    re.DOTALL,
                )[1]
            )
            self.assertEqual(
                embedded["documents"],
                ["alpha.md", "beta.md", "empty.txt", "gamma.md"],
            )
