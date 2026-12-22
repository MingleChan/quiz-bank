from collections import Counter, defaultdict
from math import ceil

from common import check


def quota(n, ratios):
    raw = {k: n * v for k, v in ratios.items()}
    out = {k: int(v) for k, v in raw.items()}
    for k in sorted(out, key=lambda k: out[k] - raw[k])[: n - sum(out.values())]:
        out[k] += 1
    return out


def point_files(p, sources):
    return sorted({sources[e["source"]]["file"] for e in p["evidence"]})


def chapters(p, sources):
    return sorted(
        {
            sources[e["source"]]["file"] + " · " + sources[e["source"]]["chapter"]
            for e in p["evidence"]
        }
    )


def ratio(a, b):
    return round(a * 100 / b, 2) if b else None


def report(points, sources, manifest, states, facts, qs, passed, results, c):
    valid = [p for p in points.values() if not p["conflict"]]
    g = c["generation"]
    groups = defaultdict(list)
    covered = defaultdict(list)
    chapter_counts = Counter()
    for q in passed:
        for k in q["points"]:
            covered[k].append(q["id"])
        chapter_counts.update(
            {ch for k in q["points"] for ch in chapters(points[k], sources)}
        )
    for p in valid:
        for ch in chapters(p, sources):
            groups[ch].append(p)

    def stats(ps):
        n = sum(bool(covered[p["id"]]) for p in ps)
        return {
            "total": len(ps),
            "covered": n,
            "missing": len(ps) - n,
            "percent": ratio(n, len(ps)),
        }

    priority = {}
    candidates = []
    for k, target in c["coverage"].items():
        ps = [p for p in valid if p["priority"] == k]
        data = stats(ps)
        priority[k] = dict(
            **data,
            target=target,
            shortfall=max(0, ceil(len(ps) * target) - data["covered"]),
        )
        candidates.extend(
            [p for p in ps if not covered[p["id"]]][: priority[k]["shortfall"]]
        )
    recommended = sum(ceil(v["target"] * v["total"]) for v in priority.values())
    target = g["total_questions"] or recommended
    check(
        len(passed) <= target or g["mode"] == "auto",
        "通过题数超出指定数量，请调整候选题库",
    )
    left = max(0, target - len(passed))
    if g["mode"] == "auto":
        left = len(candidates)  # 一题覆盖多个考点时不再机械补足题数
    if g["mode"] == "fixed":
        candidates.extend(
            p
            for p in sorted(valid, key=lambda p: p["priority"])
            if not covered[p["id"]] and p not in candidates
        )
        candidates.sort(key=lambda p: p["priority"])
    types = Counter(q["type"] for q in passed)
    difficulties = Counter(q["difficulty"] for q in passed)
    tq = quota(
        target,
        {"single": g["single_choice_ratio"], "multi": g["multiple_choice_ratio"]},
    )
    dq = quota(target, c["difficulty"])
    by_document = {d["file"]: 0 for d in manifest["documents"]}
    conflicts_by_document = {d["file"]: 0 for d in manifest["documents"]}
    for p in points.values():
        bucket = conflicts_by_document if p["conflict"] else by_document
        for f in point_files(p, sources):
            bucket[f] = bucket.get(f, 0) + 1
    minimum_core = priority["P0"]["total"] + priority["P1"]["total"]
    full_coverage = len(valid)
    max_suggested = full_coverage * 3
    recommended_types = quota(
        recommended,
        {"single": g["single_choice_ratio"], "multi": g["multiple_choice_ratio"]},
    )
    recommended_difficulty = quota(recommended, c["difficulty"])
    rec_warnings = []
    if not valid:
        rec_warnings.append("当前没有有效考点，请检查解析异常或待确认冲突项")
    elif g["mode"] == "fixed":
        if target < minimum_core:
            rec_warnings.append(
                f"目标题数 {target} 少于核心考点总数（P0+P1 共 {minimum_core} 个），若非多考点综合题，部分核心考点将无法覆盖"
            )
        elif target < recommended:
            rec_warnings.append(
                f"目标题数 {target} 低于按配置覆盖率计算的建议题数（{recommended} 题）"
            )
        if target > max_suggested:
            rec_warnings.append(
                f"目标题数 {target} 超过有效考点数的 3 倍（{max_suggested} 题），将触发单考点重复考查预警或因证据不足产生缺口"
            )
        elif target > full_coverage:
            rec_warnings.append(
                f"目标题数 {target} 超过有效考点总数（{full_coverage} 个），超出的 {target - full_coverage} 题需从不同角度补充考查"
            )
    recommendation = {
        "valid_points": full_coverage,
        "conflicts": sum(bool(p["conflict"]) for p in points.values()),
        "by_priority": {k: priority[k]["total"] for k in priority},
        "by_document": by_document,
        "conflicts_by_document": conflicts_by_document,
        "minimum_core": minimum_core,
        "recommended": recommended,
        "full_coverage": full_coverage,
        "max_suggested": max_suggested,
        "type_breakdown": recommended_types,
        "difficulty_breakdown": recommended_difficulty,
        "configured_mode": g["mode"],
        "configured_total": g["total_questions"],
        "warnings": rec_warnings,
    }

    def choose(want, actual, preferred):
        if want[preferred] > actual[preferred]:
            pick = preferred
        else:
            pick = max((k for k in want if want[k]), key=lambda k: want[k] - actual[k])
        actual[pick] += 1
        return pick

    used_t, used_d = types.copy(), difficulties.copy()
    plan = []
    ordered = sorted(valid, key=lambda p: (p["priority"], len(covered[p["id"]])))
    reviewed = Counter(r["status"] for r in results)
    for i in range(left):
        if not ordered:
            break
        p = (
            candidates[i]
            if i < len(candidates)
            else ordered[(i - len(candidates)) % len(ordered)]
        )
        plan.append(
            {
                "point": p["id"],
                "type": choose(tq, used_t, p["type"]),
                "difficulty": choose(dq, used_d, p["difficulty"]),
                "extra": i >= len(candidates),
            }
        )
    weights = c["weights"]

    def weight(ps):
        return sum(weights[p["priority"]] for p in ps)

    missing = {}
    for p in points.values():
        k = p["id"]
        if not covered[k]:
            reasons = [r["reason"] for q, r in zip(qs, results) if k in q["points"]]
            missing[k] = (
                p["conflict"]
                or "；".join(reasons)
                or (
                    "题量限制"
                    if not left and g["mode"] == "fixed"
                    else "待补题或未纳入本轮目标"
                )
            )
    positions = Counter(
        chr(65 + i)
        for q in passed
        for i, o in enumerate(q["options"])
        if o["id"] in q["answer"]
    )
    failed = Counter(states.values())["FAILED"]
    blank = Counter(states.values())["BLANK"]
    parsed = len(states) - failed - blank
    page_states = defaultdict(set)
    for sid, block in sources.items():
        if block["page"] is not None:
            page_states[block["file"], block["page"]].add(states[sid])
    pages = []
    for (file, page), status in page_states.items():
        state = "空白" if status == {"BLANK"} else "已解析"
        if "FAILED" in status:
            state = "未识别" if len(status) == 1 else "部分待核"
        pages.append({"file": file, "page": page, "state": state})
    return {
        "documents": len(manifest["documents"]),
        "paragraphs": sum(b["kind"] == "paragraph" for b in sources.values()),
        "blocks": len(states),
        "parsed": parsed,
        "blank": blank,
        "page_status": pages,
        "failed": failed,
        "parse_percent": ratio(parsed, len(states) - blank),
        "knowledge": sum(map(len, facts.values())),
        "points": stats(valid),
        "weighted_percent": ratio(
            weight([p for p in valid if covered[p["id"]]]), weight(valid)
        ),
        "priority": priority,
        "chapters": {ch: stats(ps) for ch, ps in groups.items()},
        "chapter_questions": chapter_counts,
        "missing": missing,
        "conflicts": {p["id"]: p["conflict"] for p in points.values() if p["conflict"]},
        "total": len(qs),
        "reviews": {k: reviewed[k] for k in ("PASS", "REVISE", "REJECT", "PENDING")},
        "review_pass_percent": ratio(len(passed), len(qs)),
        "source_percent": ratio(
            sum(all(o["evidence"] for o in q["options"]) for q in passed), len(passed)
        ),
        "types": types,
        "difficulty": difficulties,
        "positions": positions,
        "target": target,
        "type_target": tq,
        "difficulty_target": dq,
        "recommendation": recommendation,
        "plan": plan,
    }
