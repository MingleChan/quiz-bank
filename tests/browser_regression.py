"""Regression scenarios for the generated offline pages."""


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
