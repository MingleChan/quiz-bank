import shutil
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_coverage import report
from common import ROOT, config, read, save
from extract import scan
from jsonschema import ValidationError
from validate import (
    audit,
    blind,
    inspect_bank,
    inventory,
    progress,
    token,
    validate,
    verify_sources,
)


class Quality(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.w = Path(tmp.name)
        self.s = scan(
            self.w, [ROOT / "examples/星桥接口规范.md", ROOT / "examples/补充条款.txt"]
        )
        for name in ("facts", "knowledge", "questions"):
            shutil.copy(ROOT / f"examples/author/{name}.json", self.w)
        self.c = config()
        self.p, self.states, self.facts = inventory(self.w, self.s)
        self.q = inspect_bank(self.w, self.p, self.s, self.c)

    def reject(self, q):
        with self.assertRaises((ValueError, ValidationError)):
            validate(q, self.p, self.s, self.c)

    def test_counts(self):
        for idx, ans in [(0, ["A", "B"]), (2, ["A"]), (2, list("ABCD")), (0, ["Z"])]:
            q = deepcopy(self.q[idx])
            q["answer"] = ans
            self.reject(q)

    def test_reference(self):
        for field in ("source", "quote"):
            q = deepcopy(self.q[0])
            q["options"][0]["evidence"][0][field] = "not-here"
            self.reject(q)
        next(iter(self.s.values()))["page"] = 20
        save(self.w / "sources.json", self.s)
        self.assertRaises(ValueError, verify_sources, self.w)

    def test_conflict(self):
        q = self.q[0]
        q["options"][0]["evidence"] = self.p["K31"]["evidence"]
        self.reject(q)
        q["points"] = ["K31"]
        self.reject(q)

    def test_duplicates(self):
        for f in ("stem", "id"):
            qs = deepcopy(self.q)
            qs[1][f] = qs[0][f]
            save(self.w / "questions.json", qs)
            self.assertRaises(ValueError, inspect_bank, self.w, self.p, self.s, self.c)
        self.assertEqual(len(read(self.w / "invalid.json")), 2)

    def test_uncertain_and_stale(self):
        q = self.q[0]
        q["options"][0]["text"] = "另一个协议也采用该定义"
        packet = blind(q, self.p, self.s)
        self.assertNotIn("answer", packet)
        self.assertNotIn("explanation", str(packet))
        review = {
            "id": q["id"],
            "token": packet["token"],
            "answer": [],
            "status": "PENDING",
            "method": "self",
            "reason": "无法从原文判断其他协议",
        }

        def status():
            save(self.w / "reviews.json", [review])
            return audit(self.w, [q], self.p, self.c)[1][0]["status"]

        self.assertEqual(status(), "PENDING")
        review.update(answer=["C"], status="PASS")
        self.assertEqual(status(), "REVISE")
        q["stem"] += "更新"
        self.assertEqual(status(), "PENDING")

    def test_resume(self):
        d = self.w / "test.txt"
        d.write_text("one\ntwo", encoding="utf8")
        old = scan(self.w, [d])
        save(self.w / "facts.json", {next(iter(old)): ["one"]})
        self.assertEqual(
            list(progress(self.w, scan(self.w, [d]))[0].values()), ["DONE", "TODO"]
        )
        d.write_text("one\nthree", encoding="utf8")
        new = scan(self.w, [d])
        self.assertEqual(len(old.keys() & new.keys()), 1)
        self.assertEqual(list(progress(self.w, new)[0].values()), ["DONE", "TODO"])

    def test_plan(self):
        m = read(self.w / "manifest.json")

        def plan():
            return report(
                self.p, self.s, m, self.states, self.facts, [], [], [], self.c
            )

        self.assertEqual(len(plan()["plan"]), 30)
        self.c["generation"].update(mode="fixed", total_questions=3)
        self.assertTrue(
            all(self.p[x["point"]]["priority"] == "P0" for x in plan()["plan"])
        )
        self.assertEqual(len(plan()["plan"]), 3)

    def test_retry_limit_persists(self):
        self.c["quality"]["max_retries"] = 0
        q = self.q[0]

        def review(status):
            save(
                self.w / "reviews.json",
                [
                    {
                        "id": q["id"],
                        "token": token(q, self.p),
                        "answer": q["answer"],
                        "method": "self",
                        "status": status,
                        "reason": "test",
                    }
                ],
            )
            return audit(self.w, [q], self.p, self.c)[1][0]["status"]

        self.assertEqual(review("REVISE"), "REVISE")
        q["stem"] += "修改"
        self.assertEqual(review("PASS"), "REJECT")
        self.assertEqual(review("PASS"), "REJECT")

    def test_incremental_record(self):
        from validate import record

        d = self.w / "doc.txt"
        d.write_text("one\ntwo", encoding="utf8")
        s = scan(self.w, [d])
        path = self.w / "submission.json"
        save(path, {next(iter(s)): ["one"]})
        record(self.w, s, path)
        record(self.w, s, path)
        self.assertRaises(ValueError, inventory, self.w, s)
        save(path, {next(iter(s)): []})
        self.assertRaises(ValueError, record, self.w, s, path)
        d.write_text("changed", encoding="utf8")
        self.assertRaises(ValueError, verify_sources, self.w)

    def test_followup(self):
        reviews = read(ROOT / "examples/author/reviews.json")
        reviews[1]["status"] = "REJECT"
        reviews[1]["reason"] = "证据有疑问"
        save(self.w / "reviews.json", reviews)
        passed, results, _ = audit(self.w, self.q, self.p, self.c)
        stats = report(
            self.p,
            self.s,
            read(self.w / "manifest.json"),
            self.states,
            self.facts,
            self.q,
            passed,
            results,
            self.c,
        )
        self.assertEqual(stats["points"]["covered"], 29)
        self.assertEqual(stats["plan"][0]["point"], "K02")
        self.assertEqual(stats["missing"]["K02"], "证据有疑问")

    def test_label_mismatch(self):
        q = deepcopy(self.q[0])
        q["options"][:2] = q["options"][1::-1]
        self.reject(q)
        for i, o in enumerate(q["options"]):
            o["id"] = f"choice{i}"
        q["answer"] = ["choice0"]
        q["explanation"] = "B 正确。"
        self.reject(q)
        q["explanation"] = "A 正确。"
        validate(q, self.p, self.s, self.c)
        self.assertEqual(blind(q, self.p, self.s)["options"][0]["label"], "A")

    def test_case_sensitive_units(self):
        q = deepcopy(self.q[0])
        for o, t in zip(q["options"], ["1 mW", "1 MW", "a b", "ab"]):
            o["text"] = t
        validate(q, self.p, self.s, self.c)
        q["options"][1]["text"] = " 1 mW "
        self.reject(q)

    def test_fact_accounting(self):
        sid = self.p["K04"]["evidence"][0]["source"]
        facts = read(self.w / "facts.json")
        facts[sid] = ["数据位宽", "旁带位宽"]
        save(self.w / "facts.json", facts)
        self.assertRaisesRegex(ValueError, "fact_ids", inventory, self.w, self.s)
        fids = [
            k for k, v in read(self.w / "fact_index.json").items() if v["source"] == sid
        ]
        self.assertEqual(len(fids), 2)
        self.p["K04"]["fact_ids"] = fids[:1]
        save(self.w / "knowledge.json", list(self.p.values()))
        self.assertRaisesRegex(ValueError, "未归并事实", inventory, self.w, self.s)
        save(self.w / "excluded_facts.json", {fids[1]: "非本轮范围"})
        inventory(self.w, self.s)
        self.p["K04"]["fact_ids"] = fids
        save(self.w / "knowledge.json", list(self.p.values()))
        self.assertRaisesRegex(ValueError, "同时归并", inventory, self.w, self.s)
        save(self.w / "excluded_facts.json", {})
        inventory(self.w, self.s)

    def test_repeated_verdict(self):
        reviews = read(ROOT / "examples/author/reviews.json")
        for status in ["REVISE", "PASS", "REVISE", "REVISE"]:
            reviews[0]["status"] = status
            save(self.w / "reviews.json", reviews)
            passed, results, history = audit(self.w, self.q[:2], self.p, self.c)
            self.assertEqual(results[0]["status"], status)
        self.assertEqual(
            [r["status"] for r in history if r["id"] == "Q01"],
            ["REVISE", "PASS", "REVISE"],
        )
        self.assertEqual([q["id"] for q in passed], ["Q02"])
        self.assertEqual(len(history), 4)

    def test_recommendation_and_confirm(self):
        import subprocess

        cli = [sys.executable, str(ROOT / "scripts/cli.py")]

        def run_cli(*args, check=True):
            return subprocess.run(
                [*cli, *args, "--work", str(self.w)],
                check=check,
                capture_output=True,
                text=True,
            )

        plan_res = run_cli("plan")
        self.assertIn("待用户确认题量", plan_res.stdout)
        plan_data = read(self.w / "plan.json")
        self.assertFalse(plan_data["confirmed"])
        self.assertIsNone(plan_data["confirmation"])
        rec = plan_data["recommendation"]
        self.assertEqual(rec["valid_points"], 30)
        self.assertEqual(rec["conflicts"], 2)
        self.assertEqual(rec["by_priority"], {"P0": 15, "P1": 12, "P2": 3, "P3": 0})
        self.assertEqual(
            rec["by_document"], {"星桥接口规范.md": 30, "补充条款.txt": 0}
        )
        self.assertEqual(
            rec["conflicts_by_document"], {"星桥接口规范.md": 2, "补充条款.txt": 1}
        )
        self.assertEqual(rec["minimum_core"], 27)
        self.assertEqual(rec["recommended"], 30)
        self.assertEqual(rec["full_coverage"], 30)
        self.assertEqual(rec["max_suggested"], 90)
        self.assertEqual(rec["type_breakdown"], {"single": 18, "multi": 12})
        self.assertEqual(rec["difficulty_breakdown"], {"easy": 9, "medium": 15, "hard": 6})

        blocked = run_cli("blind", check=False)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("尚未确认题目数量", blocked.stderr)

        for bad in (
            ("confirm", "--count", "0"),
            ("confirm", "--count", "10", "--auto"),
            ("plan", "--count", "10"),
        ):
            self.assertNotEqual(run_cli(*bad, check=False).returncode, 0)

        custom = run_cli("confirm", "--count", "10", "--note", "仅考核心")
        self.assertIn("已确认题量", custom.stdout)
        conf = read(self.w / "confirm.json")
        self.assertEqual(
            (conf["mode"], conf["total_questions"], conf["decision"], conf["note"]),
            ("fixed", 10, "custom", "仅考核心"),
        )
        plan_custom = read(self.w / "plan.json")
        self.assertTrue(plan_custom["confirmed"])
        self.assertEqual(plan_custom["target"], 10)
        self.assertEqual(len(plan_custom["plan"]), 10)
        self.assertTrue(
            any("核心考点总数" in w for w in plan_custom["recommendation"]["warnings"])
        )
        run_cli("blind")

        run_cli("confirm", "--count", "95")
        plan_over = read(self.w / "plan.json")
        self.assertEqual(plan_over["target"], 95)
        self.assertTrue(
            any("3 倍" in w for w in plan_over["recommendation"]["warnings"])
        )

        run_cli("confirm", "--auto")
        conf_auto = read(self.w / "confirm.json")
        self.assertEqual((conf_auto["mode"], conf_auto["total_questions"]), ("auto", None))
        self.assertEqual(read(self.w / "plan.json")["target"], 30)

        ks = read(self.w / "knowledge.json")
        ks[0]["description"] += "（修订）"
        save(self.w / "knowledge.json", ks)
        stale = run_cli("blind", check=False)
        self.assertNotEqual(stale.returncode, 0)
        self.assertIn("已失效", stale.stderr)
        replan = run_cli("plan")
        self.assertIn("已失效", replan.stdout)
        self.assertFalse(read(self.w / "plan.json")["confirmed"])
        run_cli("confirm")
        run_cli("blind")
