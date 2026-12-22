"""Publish a single approved bank through all renderers."""

import html
import json
import os
import re
import tempfile

from check_coverage import chapters
from common import ROOT, check, digest, save
from export_excel import workbook
from validate import fact_index, option_labels, point_facts

TYPES = {"single": "单选", "multi": "多选"}
LEVEL = {"easy": "简单", "medium": "中等", "hard": "困难"}


def md(s):
    return re.sub(
        r"([\\`*_{}\[\]()#+!|~>$.-])", r"\\\1", html.escape(str(s), quote=False)
    ).replace("\n", "  \n")


def locate(b):
    return " · ".join(
        filter(
            None,
            [
                b["file"],
                ("v" + b["version"] if b["version"] else ""),
                b["chapter"],
                b["location"],
                b["id"],
            ],
        )
    )


def citations(ev, sources):
    return "\n\n".join(
        "> " + md(locate(sources[e["source"]])) + "  \n> " + md(e["quote"]) for e in ev
    )


def pretty(o):
    return json.dumps(o, ensure_ascii=False, indent=2)


def write(folder, name, lines):
    (folder / name).write_text("\n\n".join(lines) + "\n", encoding="utf8")


def question_files(q, points, sources):
    files = {
        sources[e["source"]]["file"] for o in q["options"] for e in o["evidence"]
    }
    for k in q["points"]:
        files.update(sources[e["source"]]["file"] for e in points[k]["evidence"])
    return sorted(files)


def enrich(q, points, sources):
    ps = [points[k] for k in q["points"]]
    labels = option_labels(q)
    return dict(
        **q,
        status="PASS",
        names=[p["name"] for p in ps],
        priority=min(p["priority"] for p in ps),
        documents=question_files(q, points, sources),
        chapters=sorted({ch for p in ps for ch in chapters(p, sources)}),
        key="".join(sorted(labels[k] for k in q["answer"])),
        level=LEVEL[q["difficulty"]],
        kind=TYPES[q["type"]],
    )


def markdown(folder, points, qs, sources):
    items = ["# 考点清单"]
    for p in points:
        items.extend(
            [
                f"## {md(p['id'])} · {md(p['name'])} · {p['priority']}",
                md(p["description"]),
                md(
                    p["category"]
                    + " · "
                    + TYPES[p["type"]]
                    + " · "
                    + LEVEL[p["difficulty"]]
                ),
                "分级依据　" + md(p["reason"]),
                "易错点　" + md(p["pitfall"]),
                "关联　" + md("、".join(p["related"]) or "无"),
                "题号或缺口　" + md("、".join(p["questions"]) or p["missing"]),
                citations(p["evidence"], sources),
            ]
        )
    paper = ["# 模拟试卷", f"共 {len(qs)} 题。单选选一项，多选选出所有符合条件的项。"]
    answers = ["# 标准答案及原文出处"]
    for q in qs:
        paper.extend([f"## {md(q['id'])} · {q['kind']} · {q['level']}", md(q["stem"])])
        answers.extend(
            [
                f"## {md(q['id'])} · {q['key']}",
                md(q["priority"] + " · " + "、".join(q["points"] + q["names"])),
                md(q["explanation"]),
            ]
        )
        for i, o in enumerate(q["options"]):
            label = chr(65 + i)
            paper.append(f"{label}. {md(o['text'])}")
            answers.extend(
                [
                    f"### {label} · {'正确' if o['id'] in q['answer'] else '错误'} · ID {md(o['id'])}",
                    md(o["text"]) + " — " + md(o["explanation"]),
                    citations(o["evidence"], sources),
                ]
            )
    for name, data in [
        ("01_考点清单.md", items),
        ("03_模拟试卷.md", paper),
        ("04_标准答案及原文出处.md", answers),
    ]:
        write(folder, name, data)


def reports(folder, m, sources, stats, reviews, output):
    if output["coverage_report"]:
        p = stats["points"]
        lines = [
            "# 已识别考点覆盖率",
            "仅统计有 PASS 题目的有效考点。未解析内容及待确认项不计入分母。",
            f"已覆盖 {p['covered']} / {p['total']}，覆盖率 {p['percent']}%，加权 {stats['weighted_percent']}%。",
            "|范围|已覆盖|总数|覆盖率 %|目标 %|缺口|",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for key, d in [*stats["priority"].items(), *stats["chapters"].items()]:
            lines.append(
                f"|{md(key)}|{d['covered']}|{d['total']}|{d['percent'] if d['total'] else '—'}|{round(d['target'] * 100, 2) if 'target' in d else '—'}|{d.get('shortfall', '—')}|"
            )
        lines.extend(["", "## 未覆盖与争议项", ""])
        lines.extend("- " + md(k + " · " + r) for k, r in stats["missing"].items())
        lines.append(md(reviews["final"].get("shortfall_reason", "")))
        write(
            folder,
            "06_考点覆盖率报告.md",
            ["\n".join(lines).replace("None%", "不适用")],
        )
    if output["quality_report"]:
        lines = [
            "# 题目质量审查报告",
            "结构和引用匹配不能证明语义正确。isolated 表示隔离复核，self 表示同上下文自检，human 表示人工。",
            "## 全局结论",
            md(reviews["final"]["reason"]),
        ]
        for key in (
            "total",
            "reviews",
            "source_percent",
            "review_pass_percent",
            "types",
            "type_target",
            "difficulty",
            "difficulty_target",
            "positions",
        ):
            lines.append(md(key + " · " + json.dumps(stats[key], ensure_ascii=False)))
        for label, rows in [
            ("全局预警", reviews["flags"]),
            ("逐题复核", reviews["current"]),
            ("版本记录", reviews["history"]),
            ("结构错误", reviews["invalid"]),
        ]:
            lines.append("## " + label)
            for r in rows:
                lines.append(
                    md(r if isinstance(r, str) else json.dumps(r, ensure_ascii=False))
                )
        write(folder, "07_题目质量审查报告.md", lines)
    if output["markdown"]:
        lines = [
            "# 文档解析完整性报告",
            f"统计单位为本次范围内的非空内容块，非物理页覆盖率。空白页 {stats['blank']}，异常块不用于出题。",
            md(
                f"文件 {stats['documents']}，段落 {stats['paragraphs']}，块 {stats['blocks']}，成功 {stats['parsed']}，异常 {stats['failed']}，解析率 {stats['parse_percent']}%，提取条目 {stats['knowledge']}。".replace("None%", "不适用")
            ),
            md(pretty(m["documents"])),
            md(pretty({k: m[k] for k in ["pages", "include", "exclude"]})),
            "## 范围与状态",
        ]
        for page in stats["page_status"]:
            lines.append(md(f"{page['file']} · 第 {page['page']} 页 · {page['state']}"))
        for fid, reason in m.get("excluded_facts", {}).items():
            lines.append(md(f"排除事实 {fid} · {reason}"))
        for b in sources.values():
            lines.append("- " + md(locate(b) + " · " + b["state"] + " " + b["issue"]))
        write(folder, "08_文档解析完整性报告.md", lines)


def publish(out, c, m, sources, states, facts, points, passed, stats, reviews):
    flags = c["output"]
    index = fact_index(facts)
    by_source = {}
    for fid, item in index.items():
        by_source.setdefault(item["source"], []).append(fid)
    sources = {
        k: dict(
            **s, state=states[k], facts=facts.get(k, []), fact_ids=by_source.get(k, [])
        )
        for k, s in sources.items()
    }
    qs = [enrich(q, points, sources) for q in passed]
    ks = []
    for k, p in points.items():
        ids = [q["id"] for q in qs if k in q["points"]]
        ks.append(
            dict(
                **{**p, "fact_ids": point_facts(p, facts)},
                chapters=chapters(p, sources),
                questions=ids,
                covered=bool(ids),
                missing=stats["missing"].get(k, ""),
            )
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    check(
        not out.exists() or (out.is_dir() and not any(out.iterdir())),
        "输出目录非空，请换用新的 --out 避免混用旧题库",
    )
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        from pathlib import Path

        folder = Path(tmp) / "build"
        folder.mkdir()
        if flags["json"]:
            for name, obj in {
                "sources": sources,
                "knowledge": ks,
                "questions": qs,
                "reviews": reviews,
                "manifest": dict(**m, config=c, stats=stats),
            }.items():
                save(folder / "data" / (name + ".json"), obj)
        if flags["markdown"]:
            markdown(folder, ks, qs, sources)
        reports(folder, m, sources, stats, reviews, flags)
        if flags["excel"]:
            workbook(folder / "02_考试题库.xlsx", ks, qs, sources, stats, reviews, m)
        if flags["html"]:
            selected = {
                e["source"] for q in qs for o in q["options"] for e in o["evidence"]
            }
            refs = {
                k: {
                    f: sources[k][f]
                    for f in ("id", "file", "version", "chapter", "page", "location")
                }
                for k in sorted(selected)
            }
            doc_names = list(
                dict.fromkeys(
                    [d["file"] for d in m["documents"]]
                    + [f for q in qs for f in q["documents"]]
                )
            )
            bank = {
                "questions": qs,
                "sources": refs,
                "documents": doc_names,
                "key": digest(qs),
                "mode": c["scoring"]["multiple_choice_mode"],
            }
            template = (ROOT / "assets/template.html").read_text("utf8")
            (folder / "05_离线刷题系统.html").write_text(
                template.replace("__BANK__", pretty(bank).replace("<", "\\u003c")),
                encoding="utf8",
            )
        if out.exists():
            out.rmdir()
        os.replace(folder, out)
