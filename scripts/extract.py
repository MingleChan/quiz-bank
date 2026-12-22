"""Local extraction. A failed fragment never becomes admissible evidence."""

import hashlib
import io
import re
import shutil
import subprocess
from decimal import ROUND_HALF_UP, Decimal, localcontext

from common import check, digest, read, save

PARSER_VERSION = 2
FORMATS = {
    ".txt",
    ".md",
    ".markdown",
    ".html",
    ".htm",
    ".docx",
    ".pptx",
    ".xlsx",
    ".pdf",
    ".png",
    ".jpeg",
    ".jpg",
    ".tiff",
}


def ocr(image):
    if not shutil.which("tesseract"):
        return ""
    langs = subprocess.check_output(["tesseract", "--list-langs"], text=True).split()
    names = "+".join(x for x in ("chi_sim", "chi_tra", "eng") if x in langs)
    data = io.BytesIO()
    image.save(data, "PNG")
    return subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", names],
        check=True,
        input=data.getvalue(),
        capture_output=True,
        timeout=60,
    ).stdout.decode()


def spreadsheet_text(cell):
    """Return a reproducible display value, or quarantine unknown formats."""
    value, fmt = cell.value, cell.number_format
    if cell.data_type in ("f", "e"):
        return str(value), "公式或错误值待核"
    if isinstance(value, bool):
        return str(value).upper(), ""
    if isinstance(value, str):
        return value, ""
    if isinstance(value, (int, float)):
        if fmt == "General":
            return str(value), ""
        pattern = re.fullmatch(r"(0+|#,##0)(?:\.(0+))?(%?)", fmt)
        if pattern:
            integer, fraction, percent = pattern.groups()
            digits = len(fraction or "")
            with localcontext() as ctx:
                ctx.prec = 340 + digits
                number = Decimal(str(value)) * (100 if percent else 1)
                number = number.quantize(
                    Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP
                )
            text = f"{abs(number):.{digits}f}"
            if integer == "#,##0":
                text = f"{abs(number):,.{digits}f}"
            else:
                text = text.zfill(len(integer) + (digits + 1 if digits else 0))
            return ("-" if number < 0 else "") + text + percent, ""
    return str(value), "无法可靠还原 Excel 显示格式，待核"


def parse(path):
    ext = path.suffix.lower()
    blocks = []
    headings = {}
    pages = None

    def head(level, title):
        for i in list(headings):
            if i >= level:
                del headings[i]
        headings[level] = title.strip()

    def add(loc, text="", page=None, issue="", kind="paragraph", **metadata):
        if not text.strip() and not issue:
            return
        if "\ufffd" in text:
            issue = "疑似乱码"
        for i in range(0, max(len(text), 1), 1800):
            pos = loc + (
                f" · 字符{i + 1}–{min(i + 1800, len(text))}" if len(text) > 1800 else ""
            )
            blocks.append(
                {
                    "location": pos,
                    "chapter": " / ".join(headings.values()) or "正文",
                    "text": text[i : i + 1800],
                    "page": page,
                    "issue": issue,
                    "kind": kind,
                    **metadata,
                }
            )

    def picture(loc, data, page=None):
        from PIL import Image

        try:
            text = ocr(Image.open(io.BytesIO(data)))
        except (
            OSError,
            ValueError,
            subprocess.SubprocessError,
            Image.DecompressionBombError,
        ):
            text = ""
        add(loc, text, page, "图片/OCR 待核对", "image")

    if ext in (".png", ".jpg", ".jpeg", ".tiff"):
        picture("原图", path.read_bytes())
    elif ext in (".md", ".markdown", ".txt"):
        code = False
        math_end = None
        for n, t in enumerate(path.read_text("utf-8-sig").splitlines(), 1):
            loc = f"L{n}"
            if not code:
                # Quarantine every line, including the contents between delimiters.
                formula = bool(math_end)
                for mark in re.finditer(
                    r"(?<!\\)(\$\$|\\\[|\\\]|\\(?:begin|end)\{[^{}]+\})", t
                ):
                    delimiter = mark[0]
                    if math_end:
                        if delimiter == math_end:
                            math_end = None
                    elif delimiter in ("$$", r"\["):
                        math_end = "$$" if delimiter == "$$" else r"\]"
                    elif delimiter.startswith(r"\begin"):
                        math_end = delimiter.replace("begin", "end", 1)
                    formula = True
                if formula or re.search(r"(?<!\\)\$[^$\n]+\$|\\\(.*?\\\)", t):
                    add(loc, t, issue="公式待核", kind="formula")
                    continue
            if t.startswith(("~~~", "```")):
                code = not code
            if not code and (m := re.match(r"^(#{1,6})\s+(.+)", t)):
                head(len(m[1]), m[2])
                add(loc, t, kind="heading")
            else:
                if not code and "![" in t:
                    add(loc + " 插图", issue="外部图像未加载")
                if (
                    not code
                    and t.count("|") >= 2
                    and (t.strip().startswith("|") or " | " in t)
                ):
                    for col, val in enumerate(t.strip().strip("|").split("|"), 1):
                        add(f"{loc} 表列{col}", val, kind="cell")
                else:
                    add(loc, t, kind="code" if code else "paragraph")
    elif ext in (".html", ".htm"):
        from lxml import html

        doc = html.document_fromstring(path.read_text("utf-8-sig"))
        for e in doc.xpath("//script|//style|//noscript|//iframe|//head"):
            e.drop_tree()
        # Never let text_content() turn a MathML fraction into joined digits.
        unsafe = set()
        for formula in list(doc.iter()):
            if not isinstance(formula.tag, str) or formula.tag.split(":")[-1] not in (
                "math",
                "svg",
                "canvas",
                "img",
            ):
                continue
            unsafe.update(formula.iterancestors())
            formula.tag = "math"
            tail = formula.tail
            formula.clear()
            formula.text = "〔图形或公式待核〕"
            formula.tail = tail
        for i, e in enumerate(doc.iter(), 1):
            loc = f"块{i}"
            if not isinstance(e.tag, str):
                continue
            if re.fullmatch("h[1-6]", e.tag):
                head(int(e.tag[1]), e.text_content())
            if e.tag in ("img", "svg", "canvas", "math"):
                add(loc, issue="图像或公式未解析")
            if e.tag in ("td", "th"):
                loc += f" 表行{len(e.getparent().xpath('preceding-sibling::tr')) + 1}列{e.getparent().index(e) + 1}"
                if e.get("rowspan", "1") != "1" or e.get("colspan", "1") != "1":
                    add(loc, e.text_content(), issue="合并单元格待核")
                    continue
            grouped = (
                "td",
                "th",
                "p",
                "pre",
                "h1",
                "h2",
                "h3",
                "h4",
                "h5",
                "h6",
                "figcaption",
                "code",
                "math",
                "svg",
            )
            if not any(parent.tag in grouped for parent in e.iterancestors()):
                if e.tag not in ("math", "svg"):
                    text = e.text_content() if e.tag in grouped else e.text or ""
                    if text.strip():
                        add(
                            loc, text, issue="含未解析图形或公式" if e in unsafe else ""
                        )
                if e.tail and e.tail.strip():
                    add(
                        loc + " 后文",
                        e.tail,
                        issue="图形或公式上下文待核" if e.getparent() in unsafe else "",
                    )
    elif ext == ".docx":
        from docx import Document
        from docx.text.paragraph import Paragraph

        doc = Document(path)
        pn = tn = 0
        for obj in doc.iter_inner_content():
            if isinstance(obj, Paragraph):
                pn += 1
                if m := re.match(r"(Heading|标题)\s*(\d+)", obj.style.name or ""):
                    head(int(m[2]), obj.text)
                has_formula = obj._p.xpath('.//*[local-name()="oMath"]')
                add(f"段{pn}", obj.text, issue="公式待核" if has_formula else "")
                for j, b in enumerate(obj._p.xpath(".//a:blip"), 1):
                    from docx.oxml.ns import qn

                    rid = b.get(qn("r:embed"))
                    if rid:
                        picture(f"段{pn} 图{j}", doc.part.related_parts[rid].blob)
                    else:
                        add(f"段{pn} 图{j}", issue="外链未加载")
            else:
                tn += 1
                for r, row in enumerate(obj.rows, 1):
                    for c, cell in enumerate(row.cells, 1):
                        has_formula = cell._tc.xpath('.//*[local-name()="oMath"]')
                        add(
                            f"表{tn} 行{r}列{c}",
                            cell.text,
                            kind="cell",
                            issue="公式待核" if has_formula else "",
                        )
    elif ext == ".pptx":
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE_TYPE

        slides = Presentation(path).slides
        pages = len(slides)

        def shapes(items, prefix):
            for j, s in enumerate(items, 1):
                loc = f"{prefix} 对象{j}"
                if s.has_table:
                    for r, row in enumerate(s.table.rows, 1):
                        for c, cell in enumerate(row.cells, 1):
                            add(f"{loc} 表行{r}列{c}", cell.text, n, kind="cell")
                elif s.has_text_frame:
                    add(loc, s.text, n)
                elif s.shape_type == MSO_SHAPE_TYPE.GROUP:
                    shapes(s.shapes, loc)
                elif s.shape_type == MSO_SHAPE_TYPE.PICTURE:
                    picture(loc, s.image.blob, n)
                else:
                    add(loc, "", n, "图形待核")

        for n, slide in enumerate(slides, 1):
            head(
                1,
                slide.shapes.title.text if slide.shapes.title is not None else "无标题",
            )
            before = len(blocks)
            shapes(slide.shapes, f"幻灯片{n}")
            if len(blocks) == before:
                if all(s.is_placeholder for s in slide.shapes):
                    add(f"幻灯片{n}", page=n, issue="空白页", kind="blank")
                else:
                    add(f"幻灯片{n}", page=n, issue="无可识别文字，需核对图形")
    elif ext == ".xlsx":
        import openpyxl

        book = openpyxl.load_workbook(path, keep_links=False)
        for sheet in book:
            head(1, sheet.title)
            for row in sheet.rows:
                for cell in row:
                    if cell.value is not None:
                        text, issue = spreadsheet_text(cell)
                        add(
                            f"{sheet.title}!{cell.coordinate}",
                            text,
                            issue=issue,
                            kind="cell",
                            raw_value=str(cell.value),
                            value_type=cell.data_type,
                            number_format=cell.number_format,
                        )
            for j, img in enumerate(sheet._images, 1):
                picture(f"{sheet.title} 图{j}", img._data())
            if sheet._charts:
                add(sheet.title, issue="图表待核")
        book.close()
    elif ext == ".pdf":
        import pdfplumber

        with pdfplumber.open(path) as pdf:
            pages = len(pdf.pages)
            for n, p in enumerate(pdf.pages, 1):
                loc = f"物理页{n}"
                try:
                    t = p.extract_text() or ""
                    if not t.strip():
                        add(
                            loc,
                            ocr(p.to_image(resolution=200).original),
                            n,
                            "扫描或空页，OCR 待核",
                        )
                    else:
                        for i, line in enumerate(t.splitlines(), 1):
                            if re.match(r"^(第.{1,10}章|\d+(?:\.\d+)+\s)", line):
                                head(1, line)
                            add(f"{loc} 行{i}", line, n)
                        if p.images:
                            add(
                                loc + " 插图",
                                ocr(p.to_image(resolution=150).original),
                                n,
                                "图像区域待核",
                            )
                        for k, table in enumerate(p.extract_tables(), 1):
                            for r, row in enumerate(table, 1):
                                for c, v in enumerate(row, 1):
                                    add(
                                        f"{loc} 表{k} 行{r}列{c}",
                                        v or "",
                                        n,
                                        "复杂表格待核" if v is None else "",
                                        "cell",
                                    )
                except Exception as exc:  # noqa: BLE001 - isolate third-party parser failures per page/file
                    add(loc, "", n, type(exc).__name__ + " 需人工核对")
                p.close()
    if not blocks:
        add("全文", issue="无可提取内容")
    return {"pages": pages, "blocks": blocks}


def scan(work, inputs, include=(), exclude=(), pages=None, refresh=False):
    paths = set()
    for f in inputs:
        check(f.exists(), f"找不到 {f}")
        if f.is_dir():
            paths.update(
                x.resolve()
                for x in f.rglob("*")
                if x.is_file()
                and x.suffix.lower() in FORMATS
                and not x.is_symlink()
                and work.resolve() not in x.resolve().parents
            )
        else:
            check(f.suffix.lower() in FORMATS, f"不支持 {f}")
            paths.add(f.resolve())
    check(
        paths and len({x.name for x in paths}) == len(paths),
        "没有文档或存在同名文件，请重命名",
    )
    docs = []
    sources = {}
    if pages:
        check(re.fullmatch(r"\d+(-\d+)?", pages), "页码格式 2-5")
        lo, hi = int(pages.split("-")[0]), int(pages.split("-")[-1])
        check(0 < lo <= hi, "页码无效")
    for path in sorted(paths):
        with path.open("rb") as f:
            sha = hashlib.file_digest(f, "sha256").hexdigest()
        cache = work / "cache" / f"v{PARSER_VERSION}-{sha}{path.suffix.lower()}.json"
        if cache.exists() and not refresh:
            data = read(cache)
        else:
            try:
                data = parse(path)
            except Exception as exc:  # noqa: BLE001 - isolate third-party parser failures per page/file
                data = {
                    "pages": None,
                    "blocks": [
                        {
                            "location": "全文",
                            "chapter": "正文",
                            "page": None,
                            "text": "",
                            "kind": "file",
                            "issue": type(exc).__name__ + " 解析失败",
                        }
                    ],
                }
            if not any(b["issue"] for b in data["blocks"]):
                save(cache, data)
        if pages:
            check(
                data["pages"] and hi <= data["pages"], f"{path.name} 无物理页或页码越界"
            )
        match = re.search(
            r"(?i)(?:版本\s*[:：]?\s*|\bv)(\d+(?:\.\d+)+)",
            path.stem + " " + " ".join(b["text"] for b in data["blocks"][:3]),
        )
        doc = {
            "file": path.name,
            "sha256": sha,
            "pages": data["pages"],
            "version": match[1] if match else "",
        }
        docs.append(doc)
        for b in data["blocks"]:
            if pages and not lo <= b["page"] <= hi:
                continue
            if include and not any(x in b["chapter"] for x in include):
                continue
            if any(x in b["chapter"] for x in exclude):
                continue
            s = dict(**b, file=path.name, version=doc["version"])
            sid = "S" + digest(s)[:20]
            check(sid not in sources, "定位冲突 " + sid)
            sources[sid] = dict(id=sid, **s)
    check(
        sources
        and all(any(x in b["chapter"] for b in sources.values()) for x in include),
        "未找到指定章节或范围为空",
    )
    save(work / "paths.json", {x.name: str(x) for x in paths})
    save(work / "sources.json", sources)
    save(
        work / "manifest.json",
        {
            "documents": docs,
            "parser_version": PARSER_VERSION,
            "include": include,
            "exclude": exclude,
            "pages": pages,
            "source_hash": digest(sources),
        },
    )
    return sources
