"""Regression scenarios for the generated offline pages."""

import csv
import json
import subprocess
import sys
from pathlib import Path


def check_study(p, folder, origin, qs, check_options, errors):
    p.select_option("#chapter", label=qs[18]["chapters"][0])
    p.fill("#amount", "1")
    for val, q in [(0, qs[19]), (0.99, qs[18])]:
        p.evaluate("value=>{Math.random=()=>value}", val)
        p.click("#start")
        assert p.text_content("h2") == q["stem"]
        check_options(q)
    p.evaluate("sessionStorage.clear()")
    p.reload()
    before = p.evaluate("JSON.parse(snapshot()).rows")
    p.once("dialog", lambda d: d.dismiss())
    p.click("#submit")
    assert p.is_visible("#submit") and not p.locator(".feedback").count()
    dialogs = []

    def accept(d):
        dialogs.append(d.message)
        d.accept()

    p.once("dialog", accept)
    p.click("#submit")
    assert "30 题未作答" in dialogs[0] and "已答 0 / 30" in p.inner_text("#count")
    assert "未作答" in p.inner_text(".feedback") and "总分 0.0" in p.inner_text(
        "#title"
    )
    assert "错题 0" in p.inner_text("#summary")
    assert p.locator("#nav .skipped").count() == 30
    rows = p.evaluate("JSON.parse(snapshot()).rows")
    assert all(
        r["skipped"] == 1 and r["scores"] == b["scores"] for r, b in zip(rows, before)
    )
    p.select_option("#chapter", label=qs[18]["chapters"][0])
    p.select_option("#score", "partial")
    p.evaluate("Math.random=()=>0.99")
    p.click("#start")
    p.click("#next")
    p.locator(".opt").nth(1).click()
    started = p.evaluate("startTime")
    p.reload()
    assert p.evaluate("startTime") == started
    assert p.inner_text("#count") == "已答 1 / 2"
    assert p.input_value("#score") == "partial" and "部分得分" in p.inner_text("#title")
    assert p.text_content("h2") == qs[19]["stem"]
    assert p.locator(".opt.chosen b").inner_text() == "B"
    check_options(qs[19])
    p.once("dialog", accept)
    p.click("#submit")
    assert "1 题未作答" in dialogs[1]
    assert "已答 1 / 2" in p.inner_text("#count") and "总分 25.0" in p.inner_text(
        "#title"
    )
    assert "错题 1" in p.inner_text("#summary")
    p.reload()
    assert not p.locator("#submit").count()
    assert p.evaluate("record.get('Q20').scores") == [1, 0.5]
    p.select_option("#mode", "drill")
    p.evaluate("Math.random=()=>0.99")
    p.click("#start")
    p.locator(".opt").nth(1).click()
    p.click("#submit")
    p.click("#next")
    p.locator(".opt").nth(3).click()
    p.reload()
    assert (
        "逐题练习" in p.inner_text("#title")
        and p.locator(".opt.chosen b").inner_text() == "D"
    )
    p.click("#prev")
    assert "得分 100%" in p.inner_text(".feedback")
    assert p.evaluate("record.get('Q19').scores") == [1, 1]
    for mutation in ["v.key='different'", "v.items[0].picks=['unknown']"]:
        p.evaluate(
            "()=>{const v=JSON.parse(sessionStorage.getItem(sessionKey));"
            + mutation
            + ";sessionStorage.setItem(sessionKey,JSON.stringify(v))}"
        )
        p.reload()
        assert p.inner_text("#count") == "已答 0 / 30"
    second = p.context.new_page()
    second.on("pageerror", lambda e: errors.append(str(e)))
    second.set_default_timeout(4000)
    second.route(
        origin,
        lambda route: route.fulfill(
            path=next(folder.glob("05*")), content_type="text/html; charset=utf-8"
        ),
    )
    second.goto(origin)
    p.click("#star")
    second.click("#theme")
    second.click("#notes summary")
    second.fill("textarea", "跨标签页测试")
    p.reload()
    assert "收藏 1" in p.inner_text("#summary")
    assert (
        p.locator("html.dark").count() and p.input_value("textarea") == "跨标签页测试"
    )
    for tab in (p, second):
        tab.select_option("#pool", "star")
        tab.click("#start")
        tab.locator(".opt").first.click()
    p.click("#submit")
    second.click("#submit")
    p.reload()
    assert len(p.evaluate("record.get('Q01').scores")) == 3
    assert p.input_value("textarea") == "跨标签页测试"
    second.close()
    p.evaluate("localStorage.clear();sessionStorage.clear()")
    p.reload()
    print("两题抽一、未答确认与统计、考试与练习续答、跨标签页记录和异常恢复通过")


def check_legacy(p, src, html):
    note = '逗号,"引号"\n下一行'
    p.fill("#dBody textarea.note", note)
    qid = p.locator("#dBody textarea.note").get_attribute("data-note")
    p.locator("#dBody .opt").first.click()
    assert p.input_value("#dBody textarea.note") == note
    p.click("#tabPaper")
    assert p.is_enabled("#exportPaper")
    p.select_option("#exportFmt", "csv")
    with p.expect_download() as download:
        p.click("#exportPaper")
    path = html.with_suffix(".csv")
    download.value.save_as(path)
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    assert [len(r) for r in rows] == [10, 10, 10]
    assert rows[0][-1] == "出处" and rows[1][-1] == "§1.1"
    assert rows[int(qid)][-2] == note

    def load_bank(bank):
        src.write_text(json.dumps(bank), encoding="utf8")
        subprocess.run(
            [
                sys.executable,
                str(Path(__file__).resolve().parents[1] / "scripts/legacy.py"),
                str(src),
                str(html),
            ],
            check=True,
        )
        p.reload()

    original = json.loads(src.read_text("utf8"))
    p.evaluate("""()=>{
        const key=Object.keys(localStorage).find(k=>k.startsWith('quizbank_v2:original-order:'));
        const stale=JSON.parse(localStorage.getItem(key));
        delete stale.bankHash; stale.v=3;
        localStorage.setItem('quizbank_v1:original-order',JSON.stringify(stale))
    }""")
    original["questions"][0].update(q="新试卷", ans=1, exp="B 正确")
    load_bank(original)
    assert p.is_enabled("#submitPaper") and p.is_disabled("#exportPaper")
    assert p.inner_text("#stAnswered") == "0" and p.inner_text("#stScore") == "—"
    assert p.evaluate("!!localStorage.getItem('quizbank_v1:original-order')")
    assert (
        p.evaluate(
            "Object.keys(localStorage).filter(k=>k.startsWith('quizbank_v2:original-order:')).length"
        )
        == 2
    )

    single = {
        "id": 1,
        "q": "保持条件",
        "type": "short",
        "points": [{"text": "稳定", "accept": ["稳定"]}],
    }
    load_bank({"questions": [single]})
    p.fill("#pq-1 textarea.short", "保持不变")
    p.click("#submitPaper")
    assert p.inner_text("#stWrong") == "1" and p.inner_text("#pScore") == "0"
    for value in (100, 0, 100):
        p.click("#pq-1 input[data-self]")
        assert (
            p.inner_text("#pScore") == str(value)
            and p.inner_text("#stScore") == f"{value}%"
        )
        assert p.inner_text("#stWrong") == str(int(value == 0))
        assert p.inner_text("#stAnswered") == "1"
    p.reload()
    assert p.inner_text("#stScore") == "100%" and p.inner_text("#wrongBadge") == "0"
    assert "未覆盖" not in p.inner_text("#pq-1 .fb")
    p.click("#tabDrill")
    p.fill("#dBody textarea.short", "维持原状")
    p.click("#dSubmit")
    assert p.inner_text("#stScore") == "50%" and p.inner_text("#stWrong") == "1"
    p.click("#dFb input[data-self]")
    assert p.inner_text("#stAnswered") == "2" and p.inner_text("#stScore") == "100%"
    assert p.inner_text("#stWrong") == "0"
    p.click("#tabPaper")
    p.click("#pq-1 input[data-self]")
    assert p.inner_text("#stScore") == "50%" and p.inner_text("#stWrong") == "1"

    def state():
        return p.evaluate("""()=>{
           const k=Object.keys(localStorage).find(k=>k.startsWith("quizbank_v2:")&&!k.startsWith("quizbank_v2:original-order:"));
           return JSON.parse(localStorage.getItem(k))
        }""")

    s = state()
    assert s["lastAnswers"]["1"]["answer"]["text"] == "维持原状"
    assert s["stats"]["scoreSum"] == 0 and s["rec"]["1"]["streak"] == 1
    p.click("#pq-1 input[data-self]")
    s = state()
    assert s["rec"]["1"]["mastered"] and s["rec"]["1"]["attempts"] == 2
    assert s["stats"]["scoreSum"] == 100
    single["q"] = "另一套同名题库"
    load_bank({"questions": [single]})
    assert p.is_enabled("#submitPaper") and p.inner_text("#stAnswered") == "0"
    print("兼容版交卷前限制、CSV 回读、题库隔离、笔记和多次自评统计通过")
