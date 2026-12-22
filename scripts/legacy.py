#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 questions.json 注入单文件刷题模板，生成可离线使用的 HTML。

用法:
    python legacy.py questions.json 输出.html [--template 模板路径]

questions.json 结构:
{
  "meta": {"title": "课程名", "key": "course-key", "fileBase": "课程名", "source": "题库来源"},
  "questions": [
    {"id": 1, "type": "single", "q": "题干", "opts": ["A", "B", "C", "D"], "ans": 0, "exp": "解析", "topic": "章节"},
    {"id": 2, "type": "multi", "q": "题干", "opts": ["A", "B", "C"], "ans": [0, 2]},
    {"id": 3, "type": "blank", "q": "… {{1}} … {{2}} …", "blanks": [{"accept": ["答案1", "别名"]}, {"accept": ["答案2"]}]},
    {"id": 4, "type": "short", "q": "题干", "points": [{"text": "采分点", "accept": ["关键词"], "weight": 2}], "ref": "参考答案"}
  ]
}

- type 省略时按 single 处理；ans 是 0 基下标，多选是下标数组。
- blank 的题干用 {{1}}、{{2}} 标记空位，blanks 按顺序对应。
- short 的 points 是采分点，accept 是命中关键词，weight 是分值权重（1–3）。
- exp（解析）与 topic（知识点）可选；没有就不显示。
- 计算题（type=calc）已移除，不再接受。
"""
import argparse
import hashlib
import json
import os
import re
import sys

# Windows 控制台常是 GBK，报错信息里可能有题库中的任意字符；统一按 UTF-8 输出
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

BAD_SEQ = ("\ufffd", "ï¿½", "â€", "Ã", "Â")
AMBIG = ("以上都", "以下都", "全部正确", "全都对", "以上皆", "都不对")
TYPES = ("single", "multi", "blank", "short")


def fail(msg):
    print("ERROR: " + msg)
    sys.exit(1)


def lint_text(text, where, warnings):
    for bad in BAD_SEQ:
        if bad in text:
            fail(where + " 含乱码字符 “%s”；请把题库另存为 UTF-8 后重试" % bad)
    for a in AMBIG:
        if a in text:
            warnings.append(where + " 含“%s”类表述，容易有歧义，建议改成明确选项" % a)
            break


def load(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        fail("找不到题库文件：%s" % path)
    except json.JSONDecodeError as e:
        fail("questions.json 不是合法 JSON：%s（第 %d 行第 %d 列）" % (e.msg, e.lineno, e.colno))


def validate(data):
    if not isinstance(data, dict):
        fail("顶层必须是对象：{meta, questions}")
    meta = data.get("meta") or {}
    if not isinstance(meta, dict):
        fail("meta 必须是对象")
    meta.setdefault("title", "刷题练习")
    meta.setdefault("fileBase", meta["title"])
    meta.setdefault("source", "题库文件")
    if not meta.get("key"):
        meta["key"] = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "-", str(meta["title"])).strip("-").lower() or "default"
    meta["key"] = str(meta["key"])
    for k in ("title", "fileBase", "source"):
        meta[k] = str(meta[k]).strip() or meta["title"]

    qs = data.get("questions")
    if not isinstance(qs, list) or not qs:
        fail("questions 必须是非空数组")

    seen_ids, seen_texts = set(), {}
    out, warnings = [], []
    for i, q in enumerate(qs):
        where = "第 %d 题" % (i + 1)
        if not isinstance(q, dict):
            fail(where + " 不是对象")
        qid = q.get("id", i + 1)
        if not isinstance(qid, int) or isinstance(qid, bool) or qid < 1:
            fail(where + " 的 id 必须是正整数")
        if qid in seen_ids:
            fail("id 重复：%d" % qid)
        seen_ids.add(qid)

        text = str(q.get("q") or "").strip()
        if not text:
            fail(where + " 题干为空")
        lint_text(text, where, warnings)
        norm = re.sub(r"\s+", "", text)
        if norm in seen_texts:
            fail("题干重复：#%d 与 #%d 内容相同" % (seen_texts[norm], qid))
        seen_texts[norm] = qid

        typ = q.get("type") or "single"
        if typ == "calc":
            fail(where + " 是计算题：当前版本已移除计算题，请改成简答或填空")
        if typ not in TYPES:
            fail(where + " 的 type 必须是 single / multi / blank / short")

        item = {"id": qid, "type": typ, "q": text}
        exp = str(q.get("exp") or "").strip()
        if exp:
            lint_text(exp, where + " 的解析", warnings)
            item["exp"] = exp
        topic = str(q.get("topic") or "").strip()
        if topic:
            item["topic"] = topic

        if q.get("ref") and typ != "short":
            item["ref"] = str(q["ref"])
        if typ in ("single", "multi"):
            opts = q.get("opts")
            if not isinstance(opts, list) or not (2 <= len(opts) <= 8):
                fail(where + " opts 必须是 2–8 个选项的数组")
            clean = []
            for j, o in enumerate(opts):
                o = str(o or "").strip()
                if not o:
                    fail(where + " 第 %d 个选项为空" % (j + 1))
                if o in clean:
                    fail(where + " 选项重复：%r" % o)
                lint_text(o, where + " 第 %d 个选项" % (j + 1), warnings)
                clean.append(o)
            item["opts"] = clean
            ans = q.get("ans")
            if typ == "single":
                if not isinstance(ans, int) or isinstance(ans, bool) or not (0 <= ans < len(clean)):
                    fail(where + " ans 必须是 0–%d 的整数下标" % (len(clean) - 1))
                item["ans"] = ans
            else:
                if not isinstance(ans, list) or len(ans) < 2:
                    fail(where + " 多选 ans 必须是至少 2 个下标的数组")
                if len(set(ans)) != len(ans):
                    fail(where + " 多选 ans 有重复下标")
                for a in ans:
                    if not isinstance(a, int) or isinstance(a, bool) or not (0 <= a < len(clean)):
                        fail(where + " 多选 ans 含非法下标 %r" % (a,))
                if len(ans) >= len(clean):
                    fail(where + " 多选不能把所有选项都设为正确项")
                item["ans"] = sorted(ans)
        elif typ == "blank":
            blanks = q.get("blanks")
            if not isinstance(blanks, list) or not (1 <= len(blanks) <= 6):
                fail(where + " blanks 必须是 1–6 个空的数组")
            marks = re.findall(r"\{\{(\d+)\}\}", text)
            if len(marks) != len(blanks):
                fail(where + " 题干有 %d 个 {{n}} 空位，blanks 给了 %d 个" % (len(marks), len(blanks)))
            clean_blanks = []
            for j, b in enumerate(blanks):
                if not isinstance(b, dict):
                    fail(where + " 第 %d 个空必须是对象 {accept:[...]}" % (j + 1))
                acc = b.get("accept")
                if not isinstance(acc, list) or not acc:
                    fail(where + " 第 %d 个空的 accept 必须是非空数组" % (j + 1))
                acc = [str(x).strip() for x in acc if str(x).strip()]
                if not acc:
                    fail(where + " 第 %d 个空没有可用答案" % (j + 1))
                clean_blanks.append({"accept": acc})
            item["blanks"] = clean_blanks
        else:  # short
            points = q.get("points")
            if not isinstance(points, list) or not (1 <= len(points) <= 8):
                fail(where + " points 必须是 1–8 个采分点的数组")
            clean_points = []
            for j, p in enumerate(points):
                if not isinstance(p, dict):
                    fail(where + " 第 %d 个采分点必须是对象" % (j + 1))
                t = str(p.get("text") or "").strip()
                if not t:
                    fail(where + " 第 %d 个采分点 text 为空" % (j + 1))
                acc = p.get("accept")
                if not isinstance(acc, list) or not acc:
                    fail(where + " 第 %d 个采分点 accept 必须是非空数组" % (j + 1))
                acc = [str(x).strip() for x in acc if str(x).strip()]
                w = p.get("weight", 1)
                if not isinstance(w, int) or isinstance(w, bool) or not (1 <= w <= 3):
                    fail(where + " 第 %d 个采分点 weight 必须是 1–3 的整数" % (j + 1))
                clean_points.append({"text": t, "accept": acc, "weight": w})
            item["points"] = clean_points
            ref = str(q.get("ref") or "").strip()
            if ref:
                lint_text(ref, where + " 的参考答案", warnings)
                item["ref"] = ref

        out.append(item)

    return meta, out, warnings


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bank", help="questions.json")
    ap.add_argument("output", help="输出 html 路径")
    ap.add_argument("--template", default=os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                      "..", "assets", "legacy.html"))
    args = ap.parse_args()

    tpl_path = os.path.abspath(args.template)
    try:
        with open(tpl_path, encoding="utf-8") as f:
            tpl = f.read()
    except FileNotFoundError:
        fail("找不到模板 %s（应与 scripts/ 同级的 assets/legacy.html）" % tpl_path)
    for ph in ("__BANK__", "__META__"):
        if ph not in tpl:
            fail("模板缺少占位符 " + ph)

    meta, questions, warnings = validate(load(args.bank))
    canonical = json.dumps(questions, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    meta["bankHash"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def dumps(obj):
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")

    html = re.sub("__BANK__|__META__", lambda m: dumps(questions if m[0]=="__BANK__" else meta), tpl)
    out_path = os.path.abspath(args.output)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)

    by_type = {}
    for q in questions:
        by_type[q["type"]] = by_type.get(q["type"], 0) + 1
    print("题目 %d 道：%s" % (len(questions), "，".join("%s %d" % (k, v) for k, v in sorted(by_type.items()))))
    for w in warnings:
        print("WARN: " + w)
    print("写出 %s（%.1f KB）" % (out_path, os.path.getsize(out_path) / 1024.0))


if __name__ == "__main__":
    main()
