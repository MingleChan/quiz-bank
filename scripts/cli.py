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


def run(a):
    w = a.work
    c = config(a.config)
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
    qs = [] if a.action == "plan" else inspect_bank(w, points, sources, c)
    if a.action == "blind":
        save(w / "blind.json", [blind(q, points, sources) for q in qs])
        print("复核包", len(qs), w / "blind.json")
        return
    passed, results, history = (
        audit(w, qs, points, c) if qs else ([], [], read(w / "history.json", []))
    )
    stats = report(points, sources, m, states, facts, qs, passed, results, c)
    save(w / "plan.json", stats)
    print(
        "目标", stats["target"], "状态", stats["reviews"], "待规划", len(stats["plan"])
    )
    if a.action == "plan":
        return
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
        "action", choices=["scan", "next", "record", "plan", "blind", "audit", "export"]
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
