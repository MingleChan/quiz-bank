import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import config
from docx import Document
from extract import scan
from openpyxl import Workbook
from pptx import Presentation


def pdf():
    stream = b"BT /F1 14 Tf 40 150 Td (TEST 100 MHz) Tj ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 200] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream.decode()}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    data = "%PDF-1.4\n"
    xref = "xref\n0 6\n0000000000 65535 f \n"
    for i, x in enumerate(objs, 1):
        xref += f"{len(data):010} 00000 n \n"
        data += f"{i} 0 obj\n{x}\nendobj\n"
    return (
        data
        + xref
        + f"trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n{len(data)}\n%%EOF"
    ).encode()


class Formats(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.w = self.d / "state"

    def test_formats(self):
        d = self.d
        (d / "a.pdf").write_bytes(pdf())
        (d / "b.txt").write_text("x" * 3800 + "100 MHz", encoding="utf8")
        (d / "c.html").write_text(
            "<h1>时钟</h1><script>evil()</script><table><tr><td>100 MHz</td></tr></table>",
            encoding="utf8",
        )
        (d / "d.md").write_text("# 总线\n## 时钟\n100 MHz", encoding="utf8")
        doc = Document()
        doc.add_heading("时钟", 1)
        doc.add_table(1, 1).cell(0, 0).text = "100 MHz"
        doc.save(d / "e.docx")
        book = Workbook()
        book.active["C4"] = "100 MHz"
        book.save(d / "f.xlsx")
        pres = Presentation()
        slide = pres.slides.add_slide(pres.slide_layouts[0])
        slide.shapes.title.text = "100 MHz"
        pres.save(d / "g.pptx")
        s = scan(self.w, [d])
        self.assertEqual(len([v for v in s.values() if "100 MHz" in v["text"]]), 7)
        self.assertNotIn("evil", str(s))
        for t in [
            "物理页1",
            "幻灯片1",
            "C4",
            "总线 / 时钟",
            "表1 行1列1",
            "字符3601",
            "表行1列1",
        ]:
            self.assertIn(t, str(s))
        self.assertEqual(s, scan(self.w, [d]))
        self.assertRaises(ValueError, scan, self.w, [d / "a.pdf"], pages="1-2")
        self.assertRaises(ValueError, scan, self.w, [d], include=["未知"])
        self.assertEqual(len(scan(self.w, [d / "d.md"], include=["时钟"])), 2)

    def test_config(self):
        config()
        for bad in [
            "generation: {mode: fixed}",
            "difficulty: {easy: 0.1}",
            "quality: {require_source: false}",
            "output: {pdf: true}",
        ]:
            p = self.d / "c.yaml"
            p.write_text(bad, encoding="utf8")
            self.assertRaises(ValueError, config, p)

    def test_math_is_not_evidence(self):
        from validate import evidence

        html = self.d / "doc.html"
        html.write_text(
            "<h1>电气条件</h1><p>周期为 <span><math><mfrac><mn>1</mn><mn>2</mn></mfrac></math></span> 秒</p>"
            "<table><tr><td>周期为 <div><m:math>1/2</m:math></div> 秒</td></tr></table>"
            "<p>温度为 1<img src='digit.png'>2 度</p><p>独立条款</p>",
            encoding="utf8",
        )
        md = self.d / "formula.md"
        md.write_text(
            "# 参数\n$$\nA = 1/2\n$$\n普通内容\n\\begin{align}\nB = 1/3\n\\end{align}\n",
            encoding="utf8",
        )
        s = scan(self.w, [html, md])
        ok = {b["text"] for b in s.values() if not b["issue"]}
        self.assertEqual(ok, {"电气条件", "独立条款", "# 参数", "普通内容"})
        for sid, b in s.items():
            if b["issue"]:
                self.assertRaises(
                    ValueError, evidence, [{"source": sid, "quote": b["text"]}], s
                )
        self.assertNotIn("周期为 12 秒", str(s))

    def test_pre_upgrade_sources_require_rescan(self):
        from common import read, save
        from validate import verify_sources

        doc = self.d / "a.md"
        doc.write_text("原文", encoding="utf8")
        scan(self.w, [doc])
        path = self.w / "manifest.json"
        old = read(path)
        del old["parser_version"]
        save(path, old)
        self.assertRaisesRegex(ValueError, "重新 scan", verify_sources, self.w)
        scan(self.w, [doc])
        verify_sources(self.w)

    def test_spreadsheet_display(self):
        from validate import evidence, verify_sources

        book = Workbook()
        for i, (val, fmt) in enumerate(
            [
                (0.1, "0%"),
                (12, "0000"),
                (0.01235, "0.00%"),
                (12, '0 "mA"'),
                ("=SUM(1,2)", "General"),
                (12.345, "0.00"),
            ],
            1,
        ):
            book.active.cell(i, 1, val).number_format = fmt
        file = self.d / "format.xlsx"
        book.save(file)
        s = scan(self.w, [file])
        verify_sources(self.w)
        blocks = list(s.values())
        self.assertEqual(
            [b["text"] for b in blocks if not b["issue"]],
            ["10%", "0012", "1.24%", "12.35"],
        )
        self.assertEqual(blocks[0]["raw_value"], "0.1")
        self.assertRaises(
            ValueError, evidence, [{"source": blocks[0]["id"], "quote": "0.1"}], s
        )
        self.assertEqual(blocks[1]["number_format"], "0000")
        self.assertEqual(blocks[1]["raw_value"], "12")
        self.assertRaises(
            ValueError, evidence, [{"source": blocks[1]["id"], "quote": "12"}], s
        )
        evidence([{"source": blocks[1]["id"], "quote": "0012"}], s)
        self.assertTrue(blocks[3]["issue"] and blocks[4]["issue"])

    def test_slide_states(self):
        from check_coverage import report
        from pptx.enum.shapes import MSO_SHAPE
        from validate import progress

        pres = Presentation()
        pres.slides.add_slide(pres.slide_layouts[0]).shapes.title.text = "说明"
        pres.slides.add_slide(pres.slide_layouts[6])
        pres.slides.add_slide(pres.slide_layouts[6]).shapes.add_shape(
            MSO_SHAPE.RECTANGLE, 0, 0, 100, 100
        )
        path = self.d / "slides.pptx"
        pres.save(path)
        s = scan(self.w, [path])
        states, facts = progress(self.w, s)
        stats = report({}, s, {"documents": []}, states, facts, [], [], [], config())
        self.assertEqual(
            [p["state"] for p in stats["page_status"]], ["已解析", "空白", "未识别"]
        )
        self.assertEqual([stats[k] for k in ("parsed", "blank", "failed")], [1, 1, 1])
        self.assertEqual(
            next(iter(scan(self.w, [path], pages="2").values()))["kind"], "blank"
        )
