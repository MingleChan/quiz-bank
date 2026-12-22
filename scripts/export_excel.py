import json
import math
import re

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink


def fill(color):
    return PatternFill("solid", fgColor=color)


def workbook(path, points, qs, sources, stats, reviews, manifest):
    book = Workbook()
    book.remove(book.active)
    letters = "ABCDEF"
    options = ["选项" + a for a in letters]
    extra = []

    def sheet(name, heads, rows, freeze="B2"):
        ws = book.create_sheet(name)
        ws.freeze_panes = freeze
        ws.sheet_view.showGridLines = False
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.sheet_properties.tabColor = "147B79"
        widths = []
        for j, h in enumerate(heads, 1):
            width = (
                58
                if any(
                    key in h
                    for key in [
                        "解析",
                        "题干",
                        "引用",
                        "说明",
                        "原文",
                        "描述",
                        "问题",
                        "理由",
                        "依据",
                        "详情",
                    ]
                )
                else 35
                if h.startswith("选项")
                or h
                in [
                    "章节",
                    "来源章节",
                    "原因",
                    "位置",
                    "关联题目",
                    "Source ID",
                    "文件",
                    "版本指纹",
                    "考点名称",
                ]
                else 20
            )
            widths.append(width)
            ws.column_dimensions[get_column_letter(j)].width = width
        for n, row in enumerate([heads, *rows], 1):
            height = 30
            for j, value in enumerate(row, 1):
                if isinstance(value, (dict, list)):
                    value = json.dumps(value, ensure_ascii=False)
                if isinstance(value, str):
                    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "�", value)
                    is_import = name == "考试系统导入模板"
                    capacity_exceeded = len(value.encode("utf-16-le")) > 2 * 32767
                    preview = not is_import and (
                        len(value) > min(450, (widths[j - 1] - 3) * 10)
                        or value.count("\n") > 10
                    )
                    if name != "长文本" and (capacity_exceeded or preview):
                        start = len(extra) + 2
                        chunks = [value[i : i + 400] for i in range(0, len(value), 400)]
                        extra.extend(
                            [
                                [name, n, heads[j - 1], i, t]
                                for i, t in enumerate(chunks, 1)
                            ]
                        )
                        value = (
                            (
                                "【超出 Excel 限制，请勿直接导入】"
                                if is_import
                                else value[:90] + "…"
                            )
                            + f"〔完整内容见长文本第 {start}–{start + len(chunks) - 1} 行〕"
                        )
                    lines = sum(
                        max(1, math.ceil(len(x) * 2 / (widths[j - 1] - 3)))
                        for x in value.split("\n")
                    )
                    height = max(height, min(408, lines * 17 + 10))
                cell = ws.cell(n, j, value)
                if isinstance(value, str):
                    cell.data_type = "s"
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                cell.font = Font(
                    name="Microsoft YaHei",
                    size=10,
                    bold=n == 1,
                    color="FFFFFF" if n == 1 else "18344B",
                )
                cell.fill = fill(
                    "103950" if n == 1 else "EDF5F7" if n % 2 == 0 else "FFFFFF"
                )
            ws.row_dimensions[n].height = height
        ws.auto_filter.ref = ws.dimensions
        if rows:
            for h, palette in [
                (
                    "重要程度",
                    {"P0": "FECACA", "P1": "FED7AA", "P2": "FEF3C7", "P3": "E2E8F0"},
                ),
                ("难度", {"简单": "CFFAFE", "中等": "D1FAE5", "困难": "FDE2CF"}),
            ]:
                if h not in heads:
                    continue
                col = get_column_letter(heads.index(h) + 1)
                for label, color in palette.items():
                    ws.conditional_formatting.add(
                        f"{col}2:{col}{len(rows) + 1}",
                        CellIsRule(
                            operator="equal",
                            formula=['"' + label + '"'],
                            fill=fill(color),
                        ),
                    )
        return ws

    rows = [
        [t, stats["types"].get(k, 0)]
        for t, k in [("单选", "single"), ("多选", "multi")]
    ]
    rows += [
        ["正式题数", len(qs)],
        ["文件", [d["file"] for d in manifest["documents"]]],
        ["有效考点", stats["points"]["total"]],
        ["考点覆盖率 %", stats["points"]["percent"]],
        ["加权覆盖率 %", stats["weighted_percent"]],
        ["难度分布", stats["difficulty"]],
        ["审核统计", stats["reviews"]],
        ["解析率 %", stats["parse_percent"]],
    ]
    rows += [[ch, n] for ch, n in stats["chapter_questions"].items()]
    overview = sheet("题库总览", ["指标 / 章节", "详情"], rows)
    overview.column_dimensions["A"].width = 54
    chart = BarChart()
    chart.title = "正式题型分布"
    chart.add_data(Reference(overview, min_col=2, min_row=2, max_row=3))
    chart.set_categories(Reference(overview, min_col=1, min_row=2, max_row=3))
    chart.legend = None
    chart.series[0].graphicalProperties.solidFill = "147B79"
    overview.add_chart(chart, "D2")
    full = []
    trace = []
    imports = []
    for q in qs:
        opts = q["options"]

        def column(field, opts=opts):
            return [o[field] for o in opts] + [""] * (6 - len(opts))

        refs = []
        for i, o in enumerate(opts):
            for e in o["evidence"]:
                s = sources[e["source"]]
                ref = [
                    s["file"],
                    s["version"],
                    s["chapter"],
                    s["location"],
                    s["id"],
                    e["quote"],
                ]
                if ref not in refs:
                    refs.append(ref)
                trace.append(
                    [
                        q["id"],
                        letters[i],
                        o["id"],
                        o["id"] in q["answer"],
                        o["explanation"],
                        *ref,
                    ]
                )
        cols = ["\n".join(dict.fromkeys(v)) for v in zip(*refs)]
        full.append(
            [
                q["id"],
                q["kind"],
                q["level"],
                q["priority"],
                "\n".join(q["chapters"]),
                ",".join(q["points"]),
                "、".join(q["names"]),
                q["stem"],
                *column("text"),
                q["key"],
                q["explanation"],
                *column("explanation"),
                *cols,
                q["status"],
            ]
        )
        imports.append(
            [q["id"], q["kind"], q["stem"], *column("text"), q["key"], q["explanation"]]
        )
    refheads = ["来源文件", "版本", "来源章节", "来源位置", "Source ID", "原文引用"]
    sheet(
        "完整题库",
        [
            "题目编号",
            "题型",
            "难度",
            "重要程度",
            "章节",
            "考点编号",
            "考点名称",
            "题干",
            *options,
            "正确答案",
            "答案解析",
            *[a + "解析" for a in options],
            *refheads,
            "审核状态",
        ],
        full,
        "C2",
    )
    knowledge = []
    for p in points:
        citations = []
        for e in p["evidence"]:
            s = sources[e["source"]]
            citations.append(
                " · ".join([s["file"], s["location"], s["id"], e["quote"]])
            )
        knowledge.append(
            [
                p["id"],
                p["name"],
                p["priority"],
                p["chapters"],
                p["category"],
                p["description"],
                p["reason"],
                p["pitfall"],
                p["related"],
                p["type"],
                p["difficulty"],
                "\n".join(citations),
                p["questions"],
                "已覆盖" if p["covered"] else "待确认" if p["conflict"] else "未覆盖",
                p["missing"],
            ]
        )
    sheet(
        "考点清单",
        [
            "考点编号",
            "考点名称",
            "重要程度",
            "章节",
            "分类",
            "描述",
            "分级理由",
            "易错点",
            "关联考点",
            "建议题型",
            "建议难度",
            "原文出处",
            "关联题目",
            "覆盖状态",
            "原因",
        ],
        knowledge,
    )
    sheet(
        "答案溯源表",
        ["题目编号", "选项", "稳定 ID", "正确", "解析", *refheads],
        trace,
        "C2",
    )
    audit = [
        [
            r["id"],
            r["status"],
            r.get("method", ""),
            r.get("answer", []),
            r.get("expected", []),
            r["reason"],
            r["token"],
            scope,
        ]
        for scope, records in (
            ("历史", reviews["history"]),
            ("当前", reviews["current"]),
        )
        for r in records
    ]
    audit.extend(
        [
            ["结构", "REVISE", "", "", "", r["error"], r["batch"]]
            for r in reviews["invalid"]
        ]
    )
    audit.extend([["预警", "核查", "", "", "", s, ""] for s in reviews["flags"]])
    audit.append(
        [
            "全局",
            "PASS",
            "",
            "",
            "",
            reviews["final"]["reason"],
            reviews["final"]["batch"],
        ]
    )
    sheet(
        "质量审查报告",
        [
            "题目编号",
            "审核状态",
            "方式",
            "复核答案 ID",
            "标准答案 ID",
            "问题及修改说明",
            "版本指纹",
            "记录类型",
        ],
        audit,
    )
    sheet(
        "未覆盖考点",
        ["考点编号", "考点名称", "原因", "建议"],
        [
            [
                p["id"],
                p["name"],
                p["missing"],
                "核实原文" if p["conflict"] else "补题并复核",
            ]
            for p in points
            if not p["covered"]
        ],
    )
    sheet(
        "考试系统导入模板",
        ["题目编号", "题型", "题干", *options, "正确答案", "答案解析"],
        imports,
    )
    if extra:
        sheet("长文本", ["工作表", "行号", "字段", "片段", "原文"], extra)
    for n, ws in enumerate(book.worksheets[1:], 2):
        for target, addr, dest in [
            (overview, f"N{n}", ws.title),
            (ws, get_column_letter(ws.max_column + 1) + "1", "题库总览"),
        ]:
            cell = target[addr]
            cell.value = dest
            cell.hyperlink = Hyperlink(ref=addr, location=f"'{dest}'!A1", display=dest)
            cell.style = "Hyperlink"
            target.column_dimensions[cell.column_letter].width = 26
    book.save(path)
