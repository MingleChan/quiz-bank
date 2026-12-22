"""Run on actual generated sample using offline route interception, without network."""

import itertools
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from browser_regression import check_legacy, check_study
from playwright.sync_api import sync_playwright

folder = Path(sys.argv[1] if len(sys.argv) > 1 else "output").resolve()
qs = json.loads((folder / "data/questions.json").read_text("utf8"))
errors = []
with sync_playwright() as api, tempfile.TemporaryDirectory() as tmp:
    browser = api.chromium.launch(
        executable_path=shutil.which("chromium") or shutil.which("google-chrome")
    )
    context = browser.new_context(offline=True, viewport={"width": 1320, "height": 920})
    p = context.new_page()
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

    def check_options(q):
        letters = list("ABCDEF"[: len(q["options"])])
        assert p.locator(".opt b").all_text_contents() == letters
        assert p.locator(".opt span:first-of-type").all_text_contents() == [
            o["text"] for o in q["options"]
        ]

    for i, q in enumerate(qs):
        p.locator("#nav button").nth(i).click()
        check_options(q)
        for letter in q["key"]:
            p.locator(".opt").nth("ABCDEF".index(letter)).click()
        assert not p.locator(".feedback,blockquote").count()
    p.click("#submit")
    assert "100.0" in p.inner_text("#title")
    for i, q in enumerate(qs):
        p.locator("#nav button").nth(i).click()
        check_options(q)
        assert "正确答案　" + q["key"] + "　" in p.text_content(".feedback")
        assert q["explanation"] in p.text_content(".feedback")
        for j, o in enumerate(q["options"]):
            exp = p.locator(".explanation").nth(j)
            letter = "ABCDEF"[j]
            assert exp.locator("b").inner_text() == letter + " · " + (
                "正确" if letter in q["key"] else "错误"
            )
            assert o["explanation"] in exp.text_content()
            for e in o["evidence"]:
                assert (
                    e["quote"] in exp.text_content()
                    and e["source"] in exp.text_content()
                )
    p.click("#start")
    stems = []
    for i in range(len(qs)):
        p.locator("#nav button").nth(i).click()
        stem = p.text_content("h2")
        stems.append(stem)
        check_options(next(q for q in qs if q["stem"] == stem))
    assert sorted(stems) == sorted(q["stem"] for q in qs)
    check_study(p, folder, origin, qs, check_options, errors)
    print("30 道题固定原序，随机组卷、120 项解析与证据一致")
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
    check_options(qs[2])
    p.locator(".opt").filter(has_text="只修改旁带").click()
    p.click("#submit")
    assert "得分 0%" in p.inner_text(".feedback")
    p.select_option("#pool", "wrong")
    p.select_option("#score", "partial")
    p.click("#start")
    check_options(qs[2])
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
    p.evaluate("sessionStorage.clear()")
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
                "meta": {"key": "original-order"},
                "questions": [
                    {
                        "id": 1,
                        "type": "single",
                        "opts": ["yes", "no"],
                        "q": "test",
                        "ans": 0,
                        "ref": "§1.1",
                        "exp": "A yes 正确，B no 错误",
                    },
                    {
                        "id": 2,
                        "type": "multi",
                        "opts": ["one", "two", "three"],
                        "q": "select",
                        "ans": [0, 2],
                        "exp": "A 和 C 正确",
                    },
                ],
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
    assert p.locator("#pq-1 .opt").all_text_contents() == ["Ayes", "Bno"]
    assert p.locator("#pq-2 .opt").all_text_contents() == ["Aone", "Btwo", "Cthree"]
    assert p.is_disabled("#exportPaper")
    p.evaluate(
        "document.querySelector('#exportPaper').dispatchEvent(new Event('click'))"
    )
    assert "请先提交" in p.text_content("#toast")
    # Replay a prior shuffled session, including a selected first position.
    p.evaluate("""() => {
      const key=Object.keys(localStorage).find(k=>k.startsWith('quizbank_v2:original-order:'));
      const s=JSON.parse(localStorage.getItem(key));
      s.paper.orders={1:[1,0],2:[2,0,1]};
      s.paper.answers={1:0,2:[0,1]};
      localStorage.setItem(key,JSON.stringify(s));
    }""")
    p.reload()
    assert p.locator("#pq-1 .opt.sel").all_text_contents() == ["Bno"]
    assert p.locator("#pq-2 .opt.sel").all_text_contents() == ["Aone", "Cthree"]
    p.click("#submitPaper")
    assert p.locator("#pq-2 .scorebig").inner_text() == "100%"
    p.evaluate("""() => {
      const key=Object.keys(localStorage).find(k=>k.startsWith('quizbank_v2:original-order:'));
      const s=JSON.parse(localStorage.getItem(key));
      s.paper.orders[1]=[1,0]; s.paper.answers[1]=0;
      s.paper.results[1]={score:0,correct:1,chosen:0};
      s.lastAnswers[1]={answer:0,order:[1,0],score:0};
      localStorage.setItem(key,JSON.stringify(s));
    }""")
    p.reload()
    assert "正确答案：A. yes" in p.text_content("#pq-1 .fb")
    assert "A yes 正确，B no 错误" in p.text_content("#pq-1 .fb")
    p.click("#openWrong")
    assert "我的作答：B. no" in p.text_content("#modalBody")
    p.click("#closeModal")
    p.click("#tabDrill")
    assert p.locator("#drillView .opt").all_text_contents() in (
        ["Ayes", "Bno"],
        ["Aone", "Btwo", "Cthree"],
    )
    assert p.locator("details.ref").count() == 1
    assert "出处§1.1" in p.locator("details.ref").text_content()
    check_legacy(p, src, old)
    assert not errors, errors
    print("章节与优先级联合筛选通过，兼容版原序、同版本乱序记录还原和唯一出处通过")
    browser.close()
