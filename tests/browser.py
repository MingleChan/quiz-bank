"""Run on actual generated sample using offline route interception, without network."""

import itertools
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

folder = Path(sys.argv[1] if len(sys.argv) > 1 else "output").resolve()
qs = json.loads((folder / "data/questions.json").read_text("utf8"))
errors = []
with sync_playwright() as api, tempfile.TemporaryDirectory() as tmp:
    browser = api.chromium.launch(
        executable_path=shutil.which("chromium") or shutil.which("google-chrome")
    )
    p = browser.new_page(offline=True, viewport={"width": 1320, "height": 920})
    p.set_default_timeout(4000)
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on(
        "request",
        lambda r: (
            errors.append(r.url)
            if r.url.startswith("http") and r.url != origin
            else None
        ),
    )
    origin = "https://exam.invalid/"
    p.route(
        origin,
        lambda route: route.fulfill(
            path=next(folder.glob("05*")), content_type="text/html; charset=utf-8"
        ),
    )
    p.goto(origin)
    print("Chromium", browser.version)
    assert p.locator("#nav button").count() == 30
    assert not p.locator(".feedback,blockquote,.explanation").count()
    assert not p.evaluate("document.documentElement.scrollWidth>innerWidth")
    # Pick by displayed text, never by original letter or by page-internal key.
    orders = []
    for i, q in enumerate(qs):
        p.locator("#nav button").nth(i).click()
        texts = p.locator(".opt span").all_text_contents()
        assert texts != [o["text"] for o in q["options"]]
        order = [next(o for o in q["options"] if o["text"] == t) for t in texts]
        orders.append(order)
        for j, o in enumerate(order):
            if o["id"] in q["answer"]:
                p.locator(".opt").nth(j).click()
        assert not p.locator(".feedback,blockquote").count()
    p.click("#submit")
    assert "100.0" in p.inner_text("#title")
    for i, (q, order) in enumerate(zip(qs, orders)):
        p.locator("#nav button").nth(i).click()
        expected = "".join(
            "ABCDEF"[j] for j, o in enumerate(order) if o["id"] in q["answer"]
        )
        assert "正确答案　" + expected in p.text_content(".feedback")
        for j, o in enumerate(order):
            exp = p.locator(".explanation").nth(j)
            assert o["explanation"] in exp.text_content()
            for e in o["evidence"]:
                assert (
                    e["quote"] in exp.text_content()
                    and e["source"] in exp.text_content()
                )
    print("30 道乱序题、120 项解析与证据一致")
    for q in [qs[2], qs[4]]:
        for n in range(5):
            for picks in itertools.combinations("ABCD", n):
                actual = p.evaluate(
                    "([a,b])=>[grade(a,b,'strict'),grade(a,b,'partial')]",
                    [q["answer"], picks],
                )
                assert actual[0] == int(set(picks) == set(q["answer"]))
                assert actual[1] == max(
                    0,
                    (
                        len(set(picks) & set(q["answer"]))
                        - len(set(picks) - set(q["answer"]))
                    )
                    / len(q["answer"]),
                )
    p.select_option("#mode", "drill")
    p.select_option("#point", label="背压保护")
    p.click("#start")
    assert p.locator("#nav button").count() == 1
    p.click("#star")
    p.locator(".opt").filter(has_text="只修改旁带").click()
    p.click("#submit")
    assert "得分 0%" in p.inner_text(".feedback")
    p.select_option("#pool", "wrong")
    p.select_option("#score", "partial")
    p.click("#start")
    p.locator(".opt").filter(has_text="只修改旁带").click()
    p.click("#submit")
    assert "得分 33%" in p.inner_text(".feedback")
    p.locator(".explanation summary").first.click()
    assert p.locator("blockquote").first.is_visible()
    p.click("#theme")
    assert p.locator("html.dark").count()
    with p.expect_download() as item:
        p.click("#save")
    dest = Path(tmp) / "scores.json"
    item.value.save_as(dest)
    p.evaluate("localStorage.clear()")
    p.reload()
    p.set_input_files("#file", dest)
    p.wait_for_function(
        "document.querySelector('#message').textContent.includes('已导入')"
    )
    assert "收藏 1" in p.inner_text("#summary")
    p.select_option("#pool", "star")
    p.click("#start")
    assert "Q03" in p.inner_text("#question")
    p.set_viewport_size({"width": 375, "height": 812})
    p.reload()
    assert not p.evaluate("document.documentElement.scrollWidth>innerWidth")
    p.click("#settings summary")
    p.select_option("#level", label="困难")
    p.fill("#amount", "3")
    p.click("#start")
    assert p.locator("#nav button").count() == 3
    assert "困难" in p.inner_text("#question")
    assert not errors, errors
    print(
        "严格与部分分、错题、收藏、主题、记录迁移、移动端筛选通过，无脚本错误和外部请求"
    )
    p.click("#settings summary")
    p.select_option("#level", label="全部")
    p.select_option("#chapter", label=qs[0]["chapters"][0])
    p.select_option("#priority", label="P0")
    p.fill("#amount", "")
    p.click("#start")
    assert p.locator("#nav button").count() == sum(
        q["priority"] == "P0" and qs[0]["chapters"][0] in q["chapters"] for q in qs
    )
    old = Path(tmp) / "legacy.html"
    src = Path(tmp) / "legacy.json"
    src.write_text(
        json.dumps(
            {
                "questions": [
                    {
                        "id": 1,
                        "type": "single",
                        "opts": ["yes", "no"],
                        "q": "test",
                        "ans": 0,
                        "ref": "§1.1",
                    }
                ]
            }
        ),
        encoding="utf8",
    )
    subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve().parents[1] / "scripts/legacy.py"),
            str(src),
            str(old),
        ],
        check=True,
    )
    p.set_viewport_size({"width": 1320, "height": 920})
    p.route(
        origin,
        lambda route: route.fulfill(path=old, content_type="text/html; charset=utf-8"),
    )
    p.reload()
    p.click("#submitPaper")
    assert p.locator("details.ref").count() == 1
    assert "出处§1.1" in p.locator("details.ref").text_content()
    assert not errors, errors
    print("章节与优先级联合筛选通过，兼容入口交卷后显示唯一出处")
    browser.close()
