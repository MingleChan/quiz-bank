import unittest
import tempfile
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from extract import scan
from common import config
from docx import Document
from pptx import Presentation
from openpyxl import Workbook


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
