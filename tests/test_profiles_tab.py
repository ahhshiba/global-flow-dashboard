#!/usr/bin/env python3
"""網頁測試（2026-11-23）：「機構檔案」分頁（web/js/24-profiles.js）在 file／http、390／1280、亮／暗下
沒有 JS 錯誤、分頁鈕在「熱錢部位」後面、10 家都能切（每家都有一句話、習性描述與小折線、常客標的、最新一季前 20、公開大事）、
常駐限制看得到（不在點開裡、含「看不到」與 CUSIP 換號）、有選擇權的機構有 PUT／CALL 表與「PUT 不一定是看空」、
掛點 window.PROF_EXTRA_SECTIONS 的段落畫在「最新一季持股」與「公開大事」之間、事件研究的連結卡有 10 顆鈕、沒有橫向捲動、對比足夠。
量對比與橫捲時停在 Citadel（表最多），所有「點開」打開。探針沿用 tests/test_news_tab.py。

用法：python3 tests/test_profiles_tab.py [--root 專案根目錄]（先 python3 -m gfd.inst13f --profiles && python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

HOOK = ('  window.PROF_EXTRA_SECTIONS = [{ id: "probe-x", title: "探針掛件", order: 5, render: function (host, ctx) {'
        ' var p = document.createElement("p"); p.className = "probe-x"; p.textContent = "掛件 " + ctx.key + " " + ctx.label; return p; } }];\n')
READY = ('var tab = document.getElementById("tab-profiles");\n'
         '    var ready = tab && !tab.hidden && (tab.querySelector(".prof-page .card") || tab.querySelector(".empty:not(.loading)"));')
VIEWS = r"""
  function views() {
    var tab = document.getElementById("tab-profiles"); var V = window.__profViews = [];
    var chips = tab ? Array.prototype.slice.call(tab.querySelectorAll(".prof-inst .chip")) : [];
    var labels = chips.map(function (c) { return c.textContent; });
    labels.forEach(function (lab) {
      var c = Array.prototype.find.call(tab.querySelectorAll(".prof-inst .chip"), function (x) { return x.textContent === lab; });
      c.click();
      var pg = tab.querySelector(".prof-page");
      var titles = Array.prototype.map.call(pg.querySelectorAll(":scope > .card > .card-h h3"), function (x) { return x.textContent; });
      var now = Array.prototype.find.call(tab.querySelectorAll(".prof-inst .chip"), function (x) { return x.textContent === lab; });   // 選擇鈕每次都重畫
      V.push({ lab: lab, pressed: now ? now.getAttribute("aria-pressed") : null, titles: titles,
        one: (pg.querySelector(".prof-one") || {}).textContent || "", habits: pg.querySelectorAll(".prof-habits li").length,
        minis: pg.querySelectorAll(".prof-mini-b").length, regs: pg.querySelectorAll("table.prof-reg tbody tr").length,
        top: pg.querySelectorAll("table.prof-top tbody tr").length, ev: pg.querySelectorAll(".prof-ev li").length,
        opt: pg.querySelectorAll("table.prof-opt").length, putWarn: pg.textContent.indexOf("PUT 不一定是看空，可能是避險") >= 0,
        probe: (pg.querySelector(".probe-x") || {}).textContent || "" });
    });
    var cit = Array.prototype.find.call(tab.querySelectorAll(".prof-inst .chip"), function (x) { return /Citadel/.test(x.textContent); });
    if (cit) cit.click();
    setTimeout(function () {
      Array.prototype.forEach.call(tab.querySelectorAll("details"), function (d) { d.open = true; });
      setTimeout(finish, 400);
    }, 400);
  }"""
T.PROBE = (T.PROBE.replace('"#news"', '"#profiles"')
           .replace('  document.documentElement.setAttribute("data-theme"', HOOK + '  document.documentElement.setAttribute("data-theme"')
           .replace('var tab = document.getElementById("tab-news");\n    var out',
                    'var tab = document.getElementById("tab-profiles");\n'
                    '    var btns = Array.prototype.map.call(document.querySelectorAll(".tabs [role=tab]"), function (b) { return b.dataset.tab; });\n'
                    '    var lim = tab ? tab.querySelector(".prof-limits") : null;\n'
                    '    var out')
           .replace("hidden: tab ? tab.hidden : null",
                    "hidden: tab ? tab.hidden : null, views: window.__profViews || [], "
                    "limits: !!(lim && !lim.closest('details') && lim.textContent.indexOf('看不到') >= 0 && lim.textContent.indexOf('CUSIP') >= 0 && lim.getClientRects().length), "
                    "order: btns.indexOf('profiles') === btns.indexOf('cot') + 1, svgs: tab ? tab.querySelectorAll('svg.prof-mini path').length : 0")
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".prof-page > .card").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".prof-limits")')
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));', READY)
           .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
                    "if (ready || Date.now() - t0 > 20000) setTimeout(views, 300); else setTimeout(poll, 100);\n  }" + VIEWS))
assert "tab-news" not in T.PROBE and "__profViews" in T.PROBE and "probe-x" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge
ORDER = ["一句話看懂", "投資習性（13F 美股多頭部位）", "常客標的", "最新一季持股", "探針掛件", "公開大事時間軸"]


def judge(res):
    f = [x.replace("時事分頁", "機構檔案分頁").replace("時事", "機構檔案").replace("#news", "#profiles") for x in _judge(res)]
    v = res.get("views") or []
    if len(v) != 10:
        f.append(f"機構選擇鈕 {len(v)} 顆（應有 10 家）")
    for x in v:
        bad = []
        if x["pressed"] != "true":
            bad.append("按鈕沒有變成選中")
        # 其他掛件（規模 order 1、大跌 order 2、空單 order 10、N-PORT order 20）若已合併，會出現在「最新一季持股」和公開大事之間；只比對固定卡片的相對順序
        if [t for t in x["titles"] if t in ORDER] != ORDER or x["titles"][-1] != ORDER[-1] or x["titles"].index("探針掛件") <= x["titles"].index(ORDER[ORDER.index("探針掛件") - 1]):
            bad.append(f"卡片順序 {x['titles']}")
        if x["lab"] not in x["one"] or x["habits"] < 6 or x["minis"] != 5 or x["regs"] < 5 or x["top"] < 10 or x["ev"] < 1:
            bad.append(f"內容不足（一句話「{x['one'][:20]}」、習性 {x['habits']}、小圖 {x['minis']}、常客 {x['regs']}、前 20 大 {x['top']}、大事 {x['ev']}）")
        if x["opt"] and not x["putWarn"]:
            bad.append("有選擇權表卻沒有「PUT 不一定是看空」")
        if x["lab"] not in x["probe"]:
            bad.append(f"掛件沒有拿到 ctx（{x['probe']}）")
        if bad:
            f.append(f"{x['lab']}：{'；'.join(bad)}")
    if v and not any(x["opt"] == 2 for x in v):
        f.append("沒有任何一家畫出 PUT／CALL 兩張表")
    if res.get("svgs", 0) < 5:
        f.append(f"Citadel 的小折線只有 {res.get('svgs')} 條")
    if not res.get("limits"):
        f.append("常駐限制（看不到…、CUSIP 換號）沒有直接看得到")
    if not res.get("order"):
        f.append("「機構檔案」分頁鈕不在「熱錢部位」後面")
    return f


T.judge = judge

if __name__ == "__main__":
    sys.exit(T.main())
