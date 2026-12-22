import hashlib
import json
import os
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def check(condition, msg):
    if not condition:
        raise ValueError(msg)


def read(path, default=None):
    if default is not None and not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, encoding="utf8", delete=False
    ) as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)
    os.replace(f.name, path)


def config(path=None):
    c = yaml.safe_load((ROOT / "config.yaml").read_text("utf8"))

    def merge(base, delta):
        check(isinstance(delta, dict), "配置应为映射")
        for k, v in delta.items():
            check(k in base, f"未知参数 {k}")
            if isinstance(base[k], dict):
                merge(base[k], v)
            else:
                base[k] = v

    if path:
        merge(c, yaml.safe_load(path.read_text("utf8")))
    g = c["generation"]
    n = g["total_questions"]
    check(
        (g["mode"] == "auto" and n is None)
        or (g["mode"] == "fixed" and type(n) == int and n > 0),
        "auto 数量应为 null，fixed 须指定正整数",
    )
    check(
        all(type(g[k]) == int for k in ("min_options", "max_options"))
        and 3 <= g["min_options"] <= g["max_options"] <= 6,
        "选项范围 3–6",
    )
    for ratios in [
        [g["single_choice_ratio"], g["multiple_choice_ratio"]],
        list(c["difficulty"].values()),
        list(c["coverage"].values()),
    ]:
        check(
            all(type(v) in (float, int) and 0 <= v <= 1 for v in ratios)
            and (len(ratios) == 4 or abs(sum(ratios) - 1) < 1e-8),
            "比例须在 0–1 且题型和难度各自合计为 1",
        )
    q = c["quality"]
    check(
        all(
            v is (k != "allow_external_knowledge")
            for k, v in q.items()
            if k != "max_retries"
        ),
        "正式题库禁止放宽质量要求",
    )
    check(
        type(q["max_retries"]) == int and 0 <= q["max_retries"] <= 10, "重试次数 0–10"
    )
    check(
        all(type(v) == bool for v in c["output"].values())
        and any(c["output"].values()),
        "至少启用一种输出，值须为布尔值",
    )
    check(
        c["scoring"]["multiple_choice_mode"] in ("strict", "partial"),
        "计分应为 strict 或 partial",
    )
    check(
        all(type(w) == int and w > 0 for w in c["weights"].values()), "权重应为正整数"
    )
    check(isinstance(c["language"], str) and c["language"].strip(), "语言不能为空")
    return c
