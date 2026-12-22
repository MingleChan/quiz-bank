"""Agent-facing local stages. No model or network calls."""

import argparse
import sys
from collections import Counter
from pathlib import Path

import jsonschema
import yaml
from check_coverage import report
from common import check, config, digest, read, save
from extract import scan
from validate import (
    audit,
    blind,
    global_checks,
    inspect_bank,
    inventory,
    progress,
    record,
    verify_sources,
)


def confirm_key(points, manifest, facts, base_config):
    reviewed_manifest = {k: v for k, v in manifest.items() if k != "parser_version"}
    return digest(
        [
            points,
            reviewed_manifest,
            facts,
            base_config["coverage"],
            base_config["generation"]["mode"],
            base_config["generation"]["total_questions"],
        ]
    )


def load_confirmation(work, expected_key):
    path = work / "confirm.json"
    if not path.exists():
        return None
    data = read(path)
    if not isinstance(data, dict) or data.get("key") != expected_key:
        return False
    mode = data.get("mode")
    total = data.get("total_questions")
    if not (
        (mode == "auto" and total is None)
        or (mode == "fixed" and type(total) is int and total > 0)
    ):
        return False
    return data


def run(a):
    w = a.work
    c = config(a.config)
    if a.action != "confirm":
        check(
            a.count is None and not a.auto and not a.note,
            "--count / --auto / --note 仅用于 confirm",
        )
    if a.action == "scan":
        check(a.inputs, "scan 需要输入路径")
        scan(w, a.inputs, a.include, a.exclude, a.pages, a.refresh)
    sources, m = verify_sources(w, a.action not in ("next", "record"))
    if a.action == "record":
        check(len(a.inputs) == 1, "record 需要一份分批提取 JSON")
        record(w, sources, a.inputs[0])
    if a.action in ("scan", "next", "record"):
        states, _ = progress(w, sources)
        check(a.batch > 0, "batch 应为正数")
        todo = [sources[k] for k, v in states.items() if v == "TODO"][: a.batch]
        save(w / "batch.json", todo)
        print(dict(Counter(states.values())), w / "batch.json")
        return
    points, states, facts = inventory(w, sources)
    excluded = read(w / "excluded_facts.json", {})
    if excluded:
        m["excluded_facts"] = excluded
    base_key = confirm_key(points, m, facts, c)
    if a.action == "plan":
        confirmation = load_confirmation(w, base_key)
        confirmed = isinstance(confirmation, dict)
        if confirmed:
            c["generation"]["mode"] = confirmation["mode"]
            c["generation"]["total_questions"] = confirmation["total_questions"]
        stats = report(points, sources, m, states, facts, [], [], [], c)
        stats["confirmed"] = confirmed
        stats["confirmation"] = confirmation if confirmed else None
        save(w / "plan.json", stats)
        rec = stats["recommendation"]
        print(
            f"有效考点 {rec['valid_points']}（P0:{rec['by_priority']['P0']} P1:{rec['by_priority']['P1']} "
            f"P2:{rec['by_priority']['P2']} P3:{rec['by_priority']['P3']}，待确认/冲突 {rec['conflicts']}）",
            "按文档",
            rec["by_document"],
        )
        print(
            f"建议题数 {rec['recommended']}（核心P0+P1 {rec['minimum_core']}，全覆盖 {rec['full_coverage']}，建议上限 {rec['max_suggested']}）",
            "题型",
            rec["type_breakdown"],
            "难度",
            rec["difficulty_breakdown"],
        )
        for warning in rec["warnings"]:
            print("提示：", warning)
        if confirmed:
            print(
                "已确认题量",
                confirmation["mode"],
                "目标",
                stats["target"],
                "待规划",
                len(stats["plan"]),
            )
        elif confirmation is False:
            print(
                "原题量确认已失效，待用户重新确认建议题数或输入自定义数量后运行 confirm"
            )
        else:
            print(
                "待用户确认题量：请告知用户建议题数，等待确认或输入自定义数量后运行 confirm"
            )
        return
    if a.action == "confirm":
        check(
            not (a.count is not None and a.auto),
            "--count 与 --auto 不能同时指定",
        )
        base_stats = report(points, sources, m, states, facts, [], [], [], c)
        rec = base_stats["recommendation"]
        if a.count is not None:
            check(a.count > 0, "题目数量须为正整数")
            check(rec["valid_points"] > 0, "当前没有有效考点，无法指定固定题目数量")
            mode = "fixed"
            total_questions = a.count
            decision = "custom"
        elif a.auto:
            mode = "auto"
            total_questions = None
            decision = "auto"
        else:
            mode = c["generation"]["mode"]
            total_questions = c["generation"]["total_questions"]
            decision = "recommended" if mode == "auto" else "configured"
        confirmation = {
            "key": base_key,
            "mode": mode,
            "total_questions": total_questions,
            "recommended": rec["recommended"],
            "decision": decision,
            "note": a.note.strip(),
        }
        save(w / "confirm.json", confirmation)
        c["generation"]["mode"] = mode
        c["generation"]["total_questions"] = total_questions
        stats = report(points, sources, m, states, facts, [], [], [], c)
        stats["confirmed"] = True
        stats["confirmation"] = confirmation
        save(w / "plan.json", stats)
        print(
            f"已确认题量：模式 {mode}，目标 {stats['target']}（建议 {rec['recommended']}）",
            "题型",
            stats["type_target"],
            "难度",
            stats["difficulty_target"],
            "待规划",
            len(stats["plan"]),
        )
        for warning in stats["recommendation"]["warnings"]:
            print("提示：", warning)
        return
    confirmation = load_confirmation(w, base_key)
    check(
        confirmation is not None,
        "尚未确认题目数量，请先运行 plan 告知用户建议题数，待用户确认或输入数量后运行 confirm",
    )
    check(
        confirmation is not False,
        "考点、来源或题量配置已变化，原题量确认已失效，请重新运行 plan 并请用户确认后执行 confirm",
    )
    c["generation"]["mode"] = confirmation["mode"]
    c["generation"]["total_questions"] = confirmation["total_questions"]
    qs = inspect_bank(w, points, sources, c)
    if a.action == "blind":
        save(w / "blind.json", [blind(q, points, sources) for q in qs])
        print("复核包", len(qs), w / "blind.json")
        return
    passed, results, history = (
        audit(w, qs, points, c) if qs else ([], [], read(w / "history.json", []))
    )
    stats = report(points, sources, m, states, facts, qs, passed, results, c)
    stats["confirmed"] = True
    stats["confirmation"] = confirmation
    save(w / "plan.json", stats)
    print(
        "目标", stats["target"], "状态", stats["reviews"], "待规划", len(stats["plan"])
    )
    flags = global_checks(passed)
    for field, target in [
        ("types", "type_target"),
        ("difficulty", "difficulty_target"),
    ]:
        if any(stats[field].get(k, 0) != v for k, v in stats[target].items()):
            flags.append(field + " 分布偏离计划")
    if (
        stats["positions"]
        and max(stats["positions"].values()) / sum(stats["positions"].values()) > 0.5
    ):
        flags.append("答案位置集中")
    # Parser upgrades require a rescan. The source hash already binds the
    # resulting content, so unchanged materials keep their approved batch.
    reviewed_manifest = {k: v for k, v in m.items() if k != "parser_version"}
    batch = digest([qs, results, points, reviewed_manifest, c, facts])
    save(w / "checks.json", {"batch": batch, "flags": flags, "results": results})
    if a.action == "audit":
        print("全局复核", w / "checks.json", flags)
        return
    gate = read(w / "global.json", {})
    check(
        gate.get("batch") == batch
        and gate.get("status") == "PASS"
        and isinstance(gate.get("reason"), str)
        and gate["reason"].strip(),
        "缺少匹配的全局 PASS 复核。先 audit 并完成全局检查",
    )
    for k, reason in gate.get("missing", {}).items():
        check(
            k in stats["missing"] and isinstance(reason, str) and reason.strip(),
            "未覆盖说明错误",
        )
        if not points[k]["conflict"]:
            stats["missing"][k] = reason
    if stats["plan"] or (
        c["generation"]["mode"] == "fixed" and len(passed) < stats["target"]
    ):
        check(
            gate.get("shortfall_reason", "").strip(),
            "仍有缺口，请先补题或说明不能补题的原因",
        )
    from export import publish

    publish(
        a.out,
        c,
        m,
        sources,
        states,
        facts,
        points,
        passed,
        stats,
        {
            "current": results,
            "history": history,
            "invalid": read(w / "invalid.json", []),
            "flags": flags,
            "final": gate,
        },
    )
    print("已导出", len(passed), a.out)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "action",
        choices=[
            "scan",
            "next",
            "record",
            "plan",
            "confirm",
            "blind",
            "audit",
            "export",
        ],
    )
    ap.add_argument("inputs", nargs="*", type=Path)
    ap.add_argument("--work", type=Path, default=Path(".work"))
    ap.add_argument("--config", type=Path)
    ap.add_argument("--out", type=Path, default=Path("output"))
    for k in ("include", "exclude"):
        ap.add_argument("--" + k, action="append", default=[])
    ap.add_argument("--pages")
    ap.add_argument("--batch", type=int, default=12)
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--count", type=int, help="确认的题目数量（切换到 fixed 模式）")
    ap.add_argument("--auto", action="store_true", help="确认采用建议的自动题量模式")
    ap.add_argument("--note", default="", help="用户确认题量时的补充说明")
    args = ap.parse_args()
    try:
        run(args)
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        yaml.YAMLError,
        jsonschema.ValidationError,
    ) as e:
        ap.exit(2, f"校验失败：{e}\n")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf8")
    main()
