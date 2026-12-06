#!/usr/bin/env python3
"""網頁測試（2026-11-23）：「機構檔案」分頁（web/js/24-profiles.js）在 file／http、390／1280、亮／暗下
沒有 JS 錯誤、分頁鈕在「熱錢部位」後面、11 家都能切（2026-11-26：focus 清單的機構是按鈕、其餘在「其他機構」下拉；最上面是科技股大跌卡片；每家有產業比重折線、ETF 折線、主動 vs 漲跌表）（每家都有一句話、習性描述與小折線、常客標的、最新一季前 20、公開大事）、
限制（2026-12-05 起收在預設關閉的「先看限制（會改變結論）」點開處，點開看得到、含「看不到」與 CUSIP 換號）、有選擇權的機構有 PUT／CALL 表與「PUT 不一定是看空」、
掛點 window.PROF_EXTRA_SECTIONS 的段落畫在「最新一季持股」與「公開大事」之間、事件研究的連結卡有 10 顆鈕、沒有橫向捲動、對比足夠。
量對比與橫捲時停在 Citadel（表最多），所有「點開」打開。探針沿用 tests/test_news_tab.py。

用法：python3 tests/test_profiles_tab.py [--root 專案根目錄]（先 python3 -m gfd.inst13f --profiles && python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402
from seefold_js import with_see     # noqa: E402

HOOK = ('  window.PROF_EXTRA_SECTIONS = [{ id: "probe-x", title: "探針掛件", order: 5, render: function (host, ctx) {'
        ' var p = document.createElement("p"); p.className = "probe-x"; p.textContent = "掛件 " + ctx.key + " " + ctx.label; return p; } }];\n')
# 2026-12-03 規格 T：卡片收進分頁最下面的收合區（details.pf5-fold，預設關、點開才畫）：探針先把它打開；開著時換機構會重畫
OPEN_FOLD = 'var __pf = tab && tab.querySelector("details.pf5-fold"); if (__pf && !__pf.open) { __pf.open = true; if (__pf._draw) __pf._draw(); }\n'
READY = ('var tab = document.getElementById("tab-profiles");\n    ' + OPEN_FOLD +
         '    var ready = tab && !tab.hidden && (tab.querySelector(".prof-page .card") || tab.querySelector(".empty:not(.loading)"));')
VIEWS = r"""
  function views() {
    var tab = document.getElementById("tab-profiles"); var V = window.__profViews = [];
    var chips0 = tab ? Array.prototype.slice.call(tab.querySelectorAll(".prof-inst .chip")) : [];
    var sel0 = tab ? tab.querySelector(".prof-inst select.prof-other") : null;
    window.__profFocus = { chips: chips0.map(function (c) { return c.textContent; }), pressed: chips0.filter(function (c) { return c.getAttribute("aria-pressed") === "true"; }).map(function (c) { return c.textContent; }),
      others: sel0 ? Array.prototype.slice.call(sel0.options).filter(function (o) { return o.value; }).map(function (o) { return o.textContent; }) : [],
      // 2026-12-03 規格 T：機構選擇列移到分頁最上面，科技股大跌卡收進收合區（在選擇列之後）。改前：大跌卡在選擇列之前
      crashFirst: !!(tab && tab.querySelector(".pf5-fold .prof-top-grid .prof-crash") && tab.querySelector(".prof-inst").compareDocumentPosition(tab.querySelector(".prof-top-grid")) & 4),
      crashRows: tab ? tab.querySelectorAll(".prof-crash table.prof-cr tbody tr").length : 0,
      crashLimit: !!(tab && tab.querySelector(".prof-crash") && tab.querySelector(".prof-crash").textContent.indexOf("看不到他們是否轉去債券") >= 0) };
    var picks = chips0.map(function (c) { return { lab: c.textContent, how: "chip" }; });
    if (sel0) Array.prototype.forEach.call(sel0.options, function (o) { if (o.value) picks.push({ lab: o.textContent, how: "sel", value: o.value }); });
    picks.forEach(function (pk) {
      if (pk.how === "chip") {
        var c = Array.prototype.find.call(tab.querySelectorAll(".prof-inst .chip"), function (x) { return x.textContent === pk.lab; });
        c.click();
      } else {
        var s = tab.querySelector(".prof-inst select.prof-other"); s.value = pk.value; s.dispatchEvent(new Event("change"));
      }
      var pg = tab.querySelector(".prof-page");
      var titles = Array.prototype.map.call(pg.querySelectorAll(":scope > .card > .card-h h3"), function (x) { return x.textContent; });
      var now = pk.how === "chip" ? Array.prototype.find.call(tab.querySelectorAll(".prof-inst .chip"), function (x) { return x.textContent === pk.lab; }) : null;
      var selNow = tab.querySelector(".prof-inst select.prof-other");
      V.push({ lab: pk.lab, how: pk.how, pressed: now ? now.getAttribute("aria-pressed") : (selNow && selNow.value === pk.value ? "true" : "false"), titles: titles,
        one: (pg.querySelector(".prof-one") || {}).textContent || "", habits: pg.querySelectorAll(".prof-habits li").length,
        minis: pg.querySelectorAll(".prof-mini-b").length, regs: pg.querySelectorAll("table.prof-reg tbody tr").length,
        top: pg.querySelectorAll("table.prof-top tbody tr").length, ev: pg.querySelectorAll(".prof-ev li").length,
        opt: pg.querySelectorAll("table.prof-opt").length, putWarn: pg.textContent.indexOf("PUT 不一定是看空，可能是避險") >= 0,
        lines: pg.querySelectorAll("svg.prof-lines path.prof-lc-line").length, lcharts: pg.querySelectorAll("svg.prof-lines").length,
        // 2026-12-07：「看到什麼」收在預設關閉的 details.prof-seefold；改成只數「收著、點開後看得到」的句子（改前：數 .prof-see-line 有幾個）
        see: Array.prototype.filter.call(pg.querySelectorAll(".prof-see-line"), function (p) { return seeShown(p); }).length, dec: pg.querySelectorAll("table.prof-dec tbody tr").length,
        basis: pg.textContent.indexOf("未分類＝對不到代碼的公司") >= 0, nodata: !!pg.querySelector(".prof-nodata"),
        probe: (pg.querySelector(".probe-x") || {}).textContent || "" });
    });
    // 圖例開關：點第一個圖例鈕，線的數目要變
    var lg = tab.querySelector(".prof-page .prof-lg-b[aria-pressed=true]");
    var before = tab.querySelectorAll(".prof-page svg.prof-lines path.prof-lc-line").length;
    if (lg) lg.click();
    window.__profToggle = { before: before, after: tab.querySelectorAll(".prof-page svg.prof-lines path.prof-lc-line").length, pressed: lg ? lg.getAttribute("aria-pressed") : null };
    var cit = tab.querySelector(".prof-inst select.prof-other");
    if (cit) { var o = Array.prototype.find.call(cit.options, function (x) { return /Citadel/.test(x.textContent); }); if (o) { cit.value = o.value; cit.dispatchEvent(new Event("change")); } }
    setTimeout(function () {
      limOpenAll(tab);      // 2026-12-05：lim-fold 打開前先記下「原本是關的」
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
                    "hidden: tab ? tab.hidden : null, views: window.__profViews || [], focus: window.__profFocus || {}, toggle: window.__profToggle || {}, "
                    # 2026-12-05 擁有者「橘色的東西都先隱藏」：限制框收在預設關閉的 details.lim-fold（摘要「先看限制（會改變結論）」）、外面只能有收合區 pf5-fold、點開看得到；
                    # 改前：!lim.closest('details:not(.pf5-fold)') && 看得到（常駐）
                    "limits: !!(lim && limShownIn(lim, '.pf5-fold') && limFold(lim).firstElementChild.textContent === '先看限制（會改變結論）' && lim.textContent.indexOf('看不到') >= 0 && lim.textContent.indexOf('CUSIP') >= 0), "
                    "order: btns.indexOf('profiles') === btns.indexOf('cot') + 1, svgs: tab ? tab.querySelectorAll('svg.prof-mini path').length : 0")
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".prof-page > .card").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".prof-limits")')
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));', READY)
           .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
                    "if (ready || Date.now() - t0 > 20000) setTimeout(views, 300); else setTimeout(poll, 100);\n  }" + VIEWS))
T.PROBE = with_see(with_lim(T.PROBE))
assert "tab-news" not in T.PROBE and "__profViews" in T.PROBE and "probe-x" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge
ORDER = ["一句話看懂", "投資習性（13F 美股多頭部位）", "產業比重逐年（13F 股票部位）", "比重變化：主動買賣 vs 股價漲跌", "常客標的", "最新一季持股", "探針掛件", "公開大事時間軸"]
ORDER_NODATA = ["一句話看懂", "13F 資料", "公開大事時間軸"]
N_INST = 11
NO_KNOW = {"Berkshire Hathaway"}   # 會議指定的對照，institutions.toml 還沒有它的策略檔案（要附出處），公開大事是空的
FOCUS = None        # main() 讀 settings/inst_focus.toml 後填


def judge(res):
    f = [x.replace("時事分頁", "機構檔案分頁").replace("時事", "機構檔案").replace("#news", "#profiles") for x in _judge(res)]
    v = res.get("views") or []
    if len(v) != N_INST:
        f.append(f"機構 {len(v)} 家（按鈕＋其他機構下拉，應有 {N_INST} 家）")
    fo = res.get("focus") or {}
    if FOCUS is not None:
        if fo.get("chips") != FOCUS:
            f.append(f"focus 按鈕 {fo.get('chips')}（設定檔是 {FOCUS}）")
        if fo.get("pressed") != FOCUS[:1]:
            f.append(f"預設選中 {fo.get('pressed')}（應是 focus 第一家 {FOCUS[:1]}）")
        if len(fo.get("others") or []) != N_INST - len(FOCUS):
            f.append(f"「其他機構」下拉 {len(fo.get('others') or [])} 家（應有 {N_INST - len(FOCUS)}）")
    if not fo.get("crashFirst") or fo.get("crashRows", 0) < 5 or not fo.get("crashLimit"):
        f.append(f"科技股大跌卡片沒有在收合區裡（機構選單之後）、列數不足或缺常駐限制 {fo}")
    tg = res.get("toggle") or {}
    if not (tg.get("pressed") == "false" and tg.get("after", 0) < tg.get("before", 0)):
        f.append(f"點圖例沒有關掉那條線 {tg}")
    for x in v:
        bad = []
        if x["pressed"] != "true":
            bad.append("按鈕／下拉沒有變成選中")
        if x["nodata"]:
            if x["titles"][:2] != ORDER_NODATA[:2] or x["titles"][-1] != ORDER_NODATA[-1]:
                bad.append(f"沒有資料的機構卡片順序 {x['titles']}")
        else:
            # 其他掛件（空單 order 10、N-PORT order 20）若已合併，會出現在探針掛件（order 5）和公開大事之間；只比對固定卡片的相對順序
            fixed = [t for t in x["titles"] if t in ORDER or t.startswith("波克夏整體資產配置")]
            if [t for t in fixed if t in ORDER] != ORDER or x["titles"][-1] != ORDER[-1]:
                bad.append(f"卡片順序 {x['titles']}")
            if x["lab"] not in x["one"] or x["habits"] < 6 or x["minis"] != 5 or x["regs"] < 5 or x["top"] < 10 or (x["ev"] < 1 and x["lab"] not in NO_KNOW):
                bad.append(f"內容不足（一句話「{x['one'][:20]}」、習性 {x['habits']}、小圖 {x['minis']}、常客 {x['regs']}、前 20 大 {x['top']}、大事 {x['ev']}）")
            if x["lcharts"] < 2 or x["lines"] < 3 or x["see"] < 3 or x["dec"] < 3 or not x["basis"]:
                bad.append(f"產業折線／拆解不足（折線圖 {x['lcharts']}、線 {x['lines']}、看到什麼 {x['see']}、拆解列 {x['dec']}、SIC 常駐句 {x['basis']}）")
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
        f.append("限制（看不到…、CUSIP 換號）沒有收在預設關閉的「先看限制（會改變結論）」點開處，或點開看不到")
    if not res.get("order"):
        f.append("「機構檔案」分頁鈕不在「熱錢部位」後面")
    return f


T.judge = judge

if __name__ == "__main__":
    import tomllib
    _root = pathlib.Path(sys.argv[sys.argv.index("--root") + 1]) if "--root" in sys.argv else pathlib.Path(__file__).resolve().parent.parent
    _f = _root / "settings" / "inst_focus.toml"
    FOCUS_KEYS = tomllib.loads(_f.read_text(encoding="utf-8")).get("focus", []) if _f.exists() else ["bridgewater", "berkshire"]
    _lab = {"bridgewater": "Bridgewater", "millennium": "Millennium", "citadel": "Citadel", "renaissance": "Renaissance", "twosigma": "Two Sigma", "deshaw": "D. E. Shaw",
            "aqr": "AQR", "elliott": "Elliott", "man": "Man Group", "point72": "Point72（前 SAC）", "berkshire": "Berkshire Hathaway"}
    FOCUS = [_lab[k] for k in FOCUS_KEYS if k in _lab]
    sys.exit(T.main())
