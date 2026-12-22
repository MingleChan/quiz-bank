import hashlib
import re
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import combinations
from pathlib import Path

import jsonschema
from common import ROOT, check, digest, read, save
from extract import PARSER_VERSION


@lru_cache
def validator(name):
    schema = read(ROOT / "schemas" / (name + ".schema.json"))
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema)


def schema(name, item):
    validator(name).validate(item)
    check(
        not re.search(r"�|ï¿½|â€|[\x00-\x08\x0b\x0c\x0e-\x1f]", str_values(item)),
        f"{name} 乱码或控制符",
    )


def str_values(v):
    if isinstance(v, dict):
        return str_values(list(v.values()))
    if isinstance(v, list):
        return "\n".join(map(str_values, v))
    return str(v)


def norm(s):
    # Case, spacing and superscripts can all be significant in code and units.
    return unicodedata.normalize("NFC", s).strip()


def option_labels(q):
    labels = {}
    for index, option in enumerate(q["options"]):
        oid = option["id"]
        label = chr(65 + index)
        if re.fullmatch("[A-Fa-f]", oid):
            check(
                oid.upper() == label,
                f"{q['id']} 选项 ID {oid} 与显示字母 {label} 不一致，请修订 ID 和引用，禁止换序",
            )
        labels[oid] = label
    return labels


def check_explanation_labels(q, labels):
    correct = {labels[oid] for oid in q["answer"]}
    for text in [q["explanation"], *(o["explanation"] for o in q["options"])]:
        # Only unambiguous, explicit verdicts. General prose needs semantic review.
        for match in re.finditer(
            r"(?:^|[，。；、\n])\s*(?:选项)?([A-F])\s*(?:项)?(?:为|是)?(正确|错误|不正确)(?=$|[，。；、\s！,.])",
            text,
        ):
            letter, verdict = match.groups()
            check(
                letter in labels.values()
                and (letter in correct) == (verdict == "正确"),
                f"{q['id']} 解析对选项 {letter} 的判断与答案不符",
            )
        for match in re.finditer(
            r"(?:正确答案|答案)\s*[为是:：]\s*([A-F](?:[、,， ]*[A-F])*)(?=$|[。；\n])",
            text,
        ):
            check(
                set(re.findall("[A-F]", match[1])) == correct,
                f"{q['id']} 解析答案字母不符",
            )


def unique(items):
    check(isinstance(items, list), "需要 JSON 数组")
    out = {}
    for item in items:
        key = item["id"]
        check(key not in out, "重复 ID " + str(key))
        out[key] = item
    return out


def verify_sources(work, recheck=True):
    sources = read(work / "sources.json")
    manifest = read(work / "manifest.json")
    check(
        manifest.get("parser_version") == PARSER_VERSION, "解析规则已更新，请重新 scan"
    )
    files = {d["file"]: d for d in manifest["documents"]}
    if recheck:
        paths = read(work / "paths.json")
        for name, d in files.items():
            with Path(paths[name]).open("rb") as stream:
                check(
                    hashlib.file_digest(stream, "sha256").hexdigest() == d["sha256"],
                    name + " 已改变，请重新 scan",
                )
    for sid, b in sources.items():
        validator("source").validate(b)
        check(sid == b["id"] and b["file"] in files, "非法 Source ID")
        limit = files[b["file"]]["pages"]
        check(
            (limit is None and b["page"] is None)
            or (limit and b["page"] and b["page"] <= limit),
            "页码越界或虚构页码",
        )
    check(digest(sources) == manifest["source_hash"], "原文索引已改变，请重新 scan")
    return sources, manifest


def evidence(items, sources):
    for e in items:
        sid = e["source"]
        check(sid in sources, "不存在的 Source ID " + sid)
        b = sources[sid]
        check(
            not b["issue"] and e["quote"] in b["text"],
            "无法核实引用 " + sid + " " + b["location"],
        )
        if b.get("value_type") == "n":
            check(e["quote"] == b["text"], "格式化数值须引用整个显示值 " + sid)


def record(work, sources, path):
    batch = read(path)
    check(isinstance(batch, dict) and batch, "须提交非空的 Source ID 映射")
    old = read(work / "facts.json", {})
    for sid, entries in batch.items():
        check(
            sid in sources and not sources[sid]["issue"], "不能处理缺失或异常块 " + sid
        )
        check(
            isinstance(entries, list)
            and all(isinstance(x, str) and x.strip() for x in entries),
            "知识点须为字符串数组",
        )
        check(
            sid not in old or old[sid] == entries,
            "不能覆盖不同的已处理结果，请显式修订 facts.json",
        )
        check(len(set(entries)) == len(entries), "同块重复事实 " + sid)
    save(work / "facts.json", {**old, **batch})


def fact_index(facts):
    index = {}
    for sid, entries in facts.items():
        for entry in entries:
            fid = "F" + digest([sid, entry])[:20]
            check(fid not in index, "同块重复事实 " + sid)
            index[fid] = {"source": sid, "text": entry}
    return index


def point_facts(point, facts):
    if "fact_ids" in point:
        return point["fact_ids"]
    # Compatibility with single-fact blocks in older workspaces.
    refs = list(dict.fromkeys(e["source"] for e in point["evidence"]))
    for sid in refs:
        check(
            len(facts.get(sid, [])) == 1,
            f"{point['id']} 的来源 {sid} 缺少事实或含多条事实，请填写 fact_ids",
        )
    return list(fact_index({sid: facts[sid] for sid in refs}))


def progress(work, sources):
    facts = read(work / "facts.json", {})
    statuses = {}
    for sid, b in sources.items():
        facts_here = facts.get(sid)
        if b["kind"] == "blank":
            state = "BLANK"
        elif b["issue"]:
            state = "FAILED"
        elif facts_here is None:
            state = "TODO"
        else:
            check(
                isinstance(facts_here, list)
                and all(isinstance(x, str) and x.strip() for x in facts_here),
                "知识点须为字符串数组 " + sid,
            )
            state = "DONE" if facts_here else "NO_POINT"
        statuses[sid] = state
    save(work / "progress.json", statuses)
    active = {k: facts[k] for k, v in statuses.items() if v == "DONE"}
    save(work / "fact_index.json", fact_index(active))
    return statuses, active


def inventory(work, sources):
    states, facts = progress(work, sources)
    check("TODO" not in states.values(), "尚有未处理内容块，请运行 next")
    points = unique(read(work / "knowledge.json"))
    index = fact_index(facts)
    excluded = read(work / "excluded_facts.json", {})
    check(
        isinstance(excluded, dict)
        and all(
            fid in index and isinstance(reason, str) and reason.strip()
            for fid, reason in excluded.items()
        ),
        "排除的事实不存在或未说明原因",
    )
    linked = set()
    names = defaultdict(list)
    for k, p in points.items():
        schema("knowledge", p)
        evidence(p["evidence"], sources)
        check(set(p["related"]) <= points.keys() - {k}, "关联考点不存在或自引用 " + k)
        ids = point_facts(p, facts)
        check(all(fid in index for fid in ids), "事实 ID 不存在 " + k)
        check(
            {index[fid]["source"] for fid in ids}
            == {e["source"] for e in p["evidence"]},
            "事实与考点证据来源不一致 " + k,
        )
        linked.update(ids)
        names[norm(p["name"])].append(p)
    check(not linked & excluded.keys(), "事实不可同时归并和排除")
    missing = index.keys() - linked - excluded.keys()
    check(not missing, "存在未归并事实 " + str(sorted(missing)))
    for group in names.values():
        if len(group) > 1:
            check(
                all(p["conflict"].strip() for p in group),
                "同名考点须合并或标明冲突 " + group[0]["name"],
            )
    return points, states, facts


def validate(q, points, sources, c):
    schema("question", q)
    g = c["generation"]
    opts = q["options"]
    ids = unique(opts)
    check(g["min_options"] <= len(opts) <= g["max_options"], "选项数量不符")
    check(set(q["answer"]) <= ids.keys(), "答案越界")
    check_explanation_labels(q, option_labels(q))
    n = len(q["answer"])
    check(n == 1 if q["type"] == "single" else 2 <= n < len(opts), "正确选项数量错误")
    check(len({norm(o["text"]) for o in opts}) == len(opts), "重复选项")
    banned = {
        e["source"] for p in points.values() if p["conflict"] for e in p["evidence"]
    }
    used = set()
    for o in opts:
        check(
            not re.search(
                r"以上(都|皆|全)|全(部|都)正确|[A-F](和|与|、)[A-F].*正确|(?:all|none) of the above",
                o["text"],
                re.IGNORECASE,
            ),
            "组合或歧义选项",
        )
        evidence(o["evidence"], sources)
        used.update(e["source"] for e in o["evidence"])
    check(not used & banned, "使用冲突证据")
    for k in q["points"]:
        check(k in points and not points[k]["conflict"], "考点不存在或有争议 " + k)
        check(
            any(e["source"] in used for e in points[k]["evidence"]),
            "未引用关联考点 " + k,
        )


def inspect_bank(work, points, sources, c):
    qs = read(work / "questions.json", [])
    try:
        unique(qs)
        stems = set()
        for q in qs:
            validate(q, points, sources, c)
            stem = norm(q["stem"])
            check(stem not in stems, "重复题干 " + q["id"])
            stems.add(stem)
    except (ValueError, KeyError, jsonschema.ValidationError) as exc:
        log = read(work / "invalid.json", [])
        row = {"batch": digest(qs), "error": str(exc), "status": "REVISE"}
        if row not in log:
            save(work / "invalid.json", log + [row])
        raise
    return qs


def token(q, points):
    return digest([q, [points[k] for k in q["points"]]])


def blind(q, points, sources):
    labels = option_labels(q)
    ids = dict.fromkeys(e["source"] for o in q["options"] for e in o["evidence"])
    return {
        "id": q["id"],
        "token": token(q, points),
        "type": q["type"],
        "stem": q["stem"],
        "options": [
            {"id": o["id"], "label": labels[o["id"]], "text": o["text"]}
            for o in q["options"]
        ],
        "context": [sources[k] for k in sorted(ids)],
    }


def global_checks(qs):
    issues = []
    for a, b in combinations(qs, 2):
        pair = a["id"] + " / " + b["id"]
        if SequenceMatcher(None, norm(a["stem"]), norm(b["stem"])).ratio() >= 0.78:
            issues.append(pair + " 题干近似")
        for x, y in ((a, b), (b, a)):
            for o in x["options"]:
                if (
                    o["id"] in x["answer"]
                    and len(o["text"]) >= 6
                    and norm(o["text"]) in norm(y["stem"])
                ):
                    issues.append(pair + " 可能泄题")
    count = Counter(k for q in qs for k in q["points"])
    issues.extend(k + " 重复考查超过三次" for k, n in count.items() if n > 3)
    return issues


def audit(work, qs, points, c):
    reviews = unique(read(work / "reviews.json", []))
    history = read(work / "history.json", [])
    latest = {row["id"]: row for row in history}
    results = []
    passed = []
    # Never carry a verdict over to changed options, evidence or point definitions.
    for q in qs:
        key = q["id"]
        h = token(q, points)
        r = reviews.get(key)
        attempts = list(
            dict.fromkeys(
                x["token"] for x in history if x["id"] == key and x.get("method")
            )
        )
        if r:
            schema("review", r)
        if not r or r["token"] != h:
            result = {
                "id": key,
                "token": h,
                "status": "PENDING",
                "reason": "无当前版本复核",
            }
        else:
            result = r.copy()
            if r["status"] == "PASS" and set(q["answer"]) != set(r["answer"]):
                result.update(status="REVISE", reason="复核答案不一致。" + r["reason"])
            attempt = attempts.index(h) if h in attempts else len(attempts)
            if attempt > c["quality"]["max_retries"]:
                result.update(status="REJECT", reason="已超过重试上限")
        result["expected"] = q["answer"]
        results.append(result)
        if result != latest.get(key):
            history.append(result)
        if result["status"] == "PASS":
            passed.append(q)
    save(work / "history.json", history)
    return passed, results, history
