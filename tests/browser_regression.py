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
    # Multi-document filter regression on bundled 2-doc sample
    assert p.locator("#documents input[type=checkbox]").count() == 2
    assert p.inner_text("#docStatus") == "全部"
    assert p.is_visible("#docAll") and p.is_hidden("#docClear")
    p.locator('#documents input[type=checkbox][value="补充条款.txt"]').check()
    assert p.inner_text("#docStatus") == "已选 1 / 2"
    p.click("#start")
    assert "当前匹配 0 题" in p.inner_text("#message")
    p.click("#docAll")
    assert p.inner_text("#docStatus") == "已选 2 / 2"
    assert p.is_hidden("#docAll") and p.is_visible("#docClear")
    p.click("#start")
    assert p.locator("#nav button").count() == 30
    p.click("#docClear")
    assert p.inner_text("#docStatus") == "全部"

    # Multi-document filter regression with 4 documents including a cross-document question
    template_html = (Path(__file__).resolve().parents[1] / "assets/template.html").read_text("utf8")
    q_alpha = {**qs[0], "id": "MD1", "documents": ["alpha.md"], "level": "简单", "chapters": ["alpha.md · ch1"]}
    q_beta = {**qs[1], "id": "MD2", "documents": ["beta.md"], "level": "困难", "chapters": ["beta.md · ch1"]}
    q_cross = {**qs[2], "id": "MD3", "documents": ["alpha.md", "gamma.md"], "level": "困难", "chapters": ["gamma.md · ch1"]}
    multi_bank = {
        "questions": [q_alpha, q_beta, q_cross],
        "sources": json.loads((folder / "data/sources.json").read_text("utf8")),
        "documents": ["alpha.md", "beta.md", "gamma.md", "delta_超长文件名_用于移动端无溢出校验.txt"],
        "key": "multi-doc-regression",
        "mode": "strict",
    }
    multi_html = template_html.replace(
        "__BANK__", json.dumps(multi_bank, ensure_ascii=False).replace("<", "\\u003c")
    )
    multi_page = p.context.new_page()
    multi_page.on("pageerror", lambda e: errors.append(str(e)))
    multi_page.set_default_timeout(4000)
    multi_origin = "https://multi-exam.invalid/"
    multi_page.route(
        multi_origin,
        lambda route: route.fulfill(body=multi_html, content_type="text/html; charset=utf-8"),
    )
    multi_page.goto(multi_origin)
    assert multi_page.locator("#documents .doc-num").all_text_contents() == ["2题", "1题", "1题", "0题"]
    assert multi_page.locator("#nav button").count() == 3

    # Select single document alpha.md -> MD1 + MD3 (cross-doc)
    multi_page.locator('#documents input[value="alpha.md"]').check()
    multi_page.click("#start")
    assert multi_page.locator("#nav button").count() == 2
    stems = set()
    for i in range(2):
        multi_page.locator("#nav button").nth(i).click()
        stems.add(multi_page.text_content("h2"))
    assert stems == {q_alpha["stem"], q_cross["stem"]}

    # Select multiple documents beta.md + gamma.md -> MD2 + MD3
    multi_page.click("#docClear")
    multi_page.locator('#documents input[value="beta.md"]').check()
    multi_page.locator('#documents input[value="gamma.md"]').check()
    assert multi_page.inner_text("#docStatus") == "已选 2 / 4"
    multi_page.click("#start")
    assert multi_page.locator("#nav button").count() == 2
    stems = set()
    for i in range(2):
        multi_page.locator("#nav button").nth(i).click()
        stems.add(multi_page.text_content("h2"))
    assert stems == {q_beta["stem"], q_cross["stem"]}

    # Refresh restores selected documents and session
    multi_page.locator(".opt").first.click()
    multi_page.reload()
    assert multi_page.inner_text("#docStatus") == "已选 2 / 4"
    assert multi_page.evaluate("selectedDocs()") == ["beta.md", "gamma.md"]
    assert multi_page.inner_text("#count") == "已答 1 / 2"

    # Combine multi-document filter with level filter
    multi_page.once("dialog", lambda d: d.accept())
    multi_page.click("#docClear")
    multi_page.locator('#documents input[value="alpha.md"]').check()
    multi_page.locator('#documents input[value="beta.md"]').check()
    multi_page.select_option("#level", label="简单")
    multi_page.click("#start")
    assert multi_page.locator("#nav button").count() == 1
    assert multi_page.text_content("h2") == q_alpha["stem"]

    # Tampered document list in sessionStorage falls back cleanly
    multi_page.evaluate(
        "()=>{const v=JSON.parse(sessionStorage.getItem(sessionKey));v.settings.documents=['unknown.md'];sessionStorage.setItem(sessionKey,JSON.stringify(v))}"
    )
    multi_page.reload()
    assert multi_page.inner_text("#docStatus") == "全部"
    assert multi_page.locator("#nav button").count() == 3

    # Mobile viewport check with long filename has no horizontal overflow
    multi_page.set_viewport_size({"width": 375, "height": 812})
    multi_page.evaluate("sessionStorage.clear()")
    multi_page.reload()
    multi_page.click("#settings summary")
    assert not multi_page.evaluate("document.documentElement.scrollWidth>innerWidth")
    multi_page.close()
    print("两题抽一、未答确认与统计、考试与练习续答、跨标签页记录、多文档筛选和异常恢复通过")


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
