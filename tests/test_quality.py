import unittest, sys, tempfile, shutil
from pathlib import Path
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import ROOT, config, save, read
from extract import scan
from validate import (
    progress,
    inventory,
    verify_sources,
    inspect_bank,
    audit,
    blind,
    validate,
    token,
)
from check_coverage import report
from jsonschema import ValidationError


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
        review = dict(
            id=q["id"],
            token=packet["token"],
            answer=[],
            status="PENDING",
            method="self",
            reason="无法从原文判断其他协议",
        )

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
