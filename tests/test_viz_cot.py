#!/usr/bin/env python3
"""網頁測試（2026-11-28，規格 S／S1 組）：「熱錢部位」分頁新增的八張圖（web/js/23v-viz.js），在 file／http、390／1280、亮／暗下：
  cot-heat（標的熱度）、cot-crisis（危機與修正 16 段起點 → 終點）、cot-test（91 組檢定的 p 值＋BH 門檻線）、cot-env（平時走向的 6 環境 × 4 市場）、
  hf-overview（對沖基金業整體五大市場多空）、hf-fed（聯準會資產負債表最新一季）、hf-strat（九種策略）、hf-size（規模分群）。
每張圖：存在（data-viz）、SVG 標記數量符合 JSON、≥ 2 個系列有圖例、有「怎麼讀這張圖」與「看到什麼」、「看數字」一開始是收起的、點開後原表還在而且列數不變、
滑過（pointermove）會出現提示框而且數值和 JSON 一致（每張圖抽 3 個資料點，另外比對圖上的數值標籤）、方向鍵可逐列查看、SVG 文字對比 ≥ 4.5；
原本常駐的限制：不是橘色的（登記後的改動、只能逐段看、債權人數會低估…）仍不在 <details> 裡；橘色框（先看限制、檢定結論、不是價格漲跌、基差交易、已停止更新）
  2026-12-05 起收在預設關閉的限制點開處（摘要＝框開頭的粗體字），點開後看得到；
沒有 JS 錯誤、整頁（點開全部「看數字」之後也是）沒有橫向捲動。探針與瀏覽器沿用 tests/test_news_tab.py、tests/test_hfagg_section.py。

用法：python3 tests/test_viz_cot.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import functools
import http.server
import json
import pathlib
import re
import shutil
import sys
import tempfile
import threading
from decimal import ROUND_HALF_UP, Decimal

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402

BASE = T._BASE_PROBE
READY_OLD = ('var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));')
POLL_OLD = "if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }"
assert BASE.count('document.getElementById("tab-news")') == 2 and BASE.count('"#news"') == 2 and READY_OLD in BASE and POLL_OLD in BASE, "test_news_tab.py 的探針改過了？"

IDS = ["cot-heat", "cot-crisis", "cot-test", "cot-env", "hf-overview", "hf-fed", "hf-strat", "hf-size"]
# 規格 HS1：預設畫面上的圖（每張卡一張主圖）與收在「進階」裡的圖
WHERE = {"cot-heat": "default", "cot-crisis": "default", "hf-overview": "default", "cot-test": "adv", "cot-env": "adv", "hf-fed": "adv", "hf-strat": "adv", "hf-size": "adv"}
FOLD = {"cot-heat", "cot-crisis", "hf-overview"}      # 「怎麼讀」「看到什麼」收在「這張圖怎麼讀」的圖
ORDER = ["equity", "bond", "fx", "commodity"]
# 每張圖要被抽查的資料列（第幾個非標題列／第幾個點）
PICK = {"cot-heat": [0, 13, 26], "cot-crisis": [0, 6, 15], "cot-test": [0, 45, 90], "cot-env": [0, 2, 5], "hf-overview": [0, 1, 3], "hf-fed": [0, 3, 7], "hf-strat": [0, 4, 8], "hf-size": [0, 1, 2]}

STAGE = r"""
  function stage() {
    var tab = document.getElementById("tab-cot");
    var V = window.__viz = { ids: {}, limits: {}, txt: [] };
    var IDS = __IDS__, PICK = __PICK__;
    // 2026-12-07（規格 HS1「以收合為主」）：每張卡預設只留一張主圖，其餘收進預設關閉的「進階」（details.plain-adv）；
    // 摺疊版的圖（標的熱度、危機段、五大市場）把「怎麼讀」「看到什麼」收進預設關閉的「這張圖怎麼讀」（details.cvz-howbox）。
    // 先記下每張圖在哪裡（預設畫面／進階裡）與這些點開處預設都關著，再全部打開，之後照舊查內容。改前：vis()＝不在任何 <details> 裡（常駐）
    V.where = {}; IDS.forEach(function (id) { var el = tab.querySelector('[data-viz="' + id + '"]'); V.where[id] = !el ? null : !el.closest("details") ? "default" : el.closest("details").classList.contains("plain-adv") && !el.closest("details").parentElement.closest("details") ? "adv" : "other"; });
    V.advClosed = Array.prototype.every.call(tab.querySelectorAll("details.plain-adv, details.cvz-howbox"), function (d) { return !d.open; });
    V.nAdv = tab.querySelectorAll("details.plain-adv").length;
    Array.prototype.forEach.call(tab.querySelectorAll("details.plain-adv, details.cvz-howbox, details.cvz-heat-all"), function (d) { d.open = true; });
    var vis = function (e) { return !!(e && !e.closest("details:not([open])") && e.getClientRects().length); };
    var tipEl = document.getElementById("tip");
    function fire(el, type, x, y) { el.dispatchEvent(new PointerEvent(type, { bubbles: true, clientX: x, clientY: y })); }
    function center(e) { var b = e.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; }
    function tipOf(target, c, leave) {
      fire(target, "pointermove", c[0], c[1]);
      var t = tipEl && !tipEl.hidden ? tipEl.textContent : "";
      fire(leave, "pointerleave", c[0], c[1]);
      return t;
    }
    IDS.forEach(function (id) {
      var el = tab.querySelector('[data-viz="' + id + '"]'), r = V.ids[id] = { exists: !!el };
      if (!el) return;
      var svg = el.querySelector("svg.cvz-svg");
      // 標的熱度：預設那張只畫極端的標的；全部 27 個在「看全部」點開處（.cvz-heat-all）——標記數與滑過的抽查用那一張
      var scope = (id === "cot-heat" && el.querySelector(".cvz-heat-all")) || el;
      var svgAll = scope.querySelector("svg.cvz-svg");
      r.visible = vis(el); r.svg = !!svg;
      r.how = vis(el.querySelector(".cvz-how")) ? el.querySelector(".cvz-how").textContent.length : 0;
      r.seen = vis(el.querySelector(".cvz-seen")) ? el.querySelector(".cvz-seen").textContent.length : 0;
      r.howFold = !!(el.querySelector(".cvz-how") && el.querySelector(".cvz-how").closest("details.cvz-howbox"));
      r.dotsMain = svg ? svg.querySelectorAll("circle.cvz-dot").length : 0;
      r.legend = el.querySelectorAll(".cvz-legend > span").length;
      r.dots = scope.querySelectorAll("circle.cvz-dot").length; r.bars = el.querySelectorAll("path.cvz-bar").length; r.marks = el.querySelectorAll(".cvz-mark").length;
      r.vals = Array.prototype.map.call(el.querySelectorAll("text.cvz-val"), function (t) { return t.textContent; });
      // 2026-11-30 小修：列標籤、軸刻度文字、檢定圖的點距／捲動／圖例
      r.labs = Array.prototype.map.call(el.querySelectorAll("text.cvz-lab"), function (t) { return t.textContent; });
      r.axis = Array.prototype.map.call(el.querySelectorAll("text.cvz-ax"), function (t) { return t.textContent; });
      var xs = Array.prototype.map.call(el.querySelectorAll("circle.cvz-dot"), function (c) { return Number(c.getAttribute("cx")); }).sort(function (a, b) { return a - b; });
      r.dotGap = xs.length > 1 ? Math.min.apply(null, xs.slice(1).map(function (x, i) { return x - xs[i]; })) : null;
      var scx = el.querySelector(".cvz-plot.cvz-scrollx"), swp = el.querySelector(".cvz-swipe");
      r.scrollx = !!scx; r.scrollOverflow = !!scx && scx.scrollWidth > scx.clientWidth + 1; r.swipeShown = !!swp && !swp.hidden && swp.getClientRects().length > 0;
      r.bhLine = !!el.querySelector("line.cvz-bh");
      r.legendTxt = Array.prototype.map.call(el.querySelectorAll(".cvz-legend > span"), function (s) { return s.textContent; });
      r.smalls = el.querySelectorAll("text.cvz-small").length;
      r.sw0 = document.documentElement.scrollWidth;
      var det = el.querySelector("details[data-viz-table]");
      r.det = !!det; r.detClosed = !!det && !det.open; r.chartInDet = !!(svg && svg.closest("details:not(.plain-adv)"));
      r.tips = [];
      if (svg) {
        var hit = scope.querySelector(".cvz-hit"), rows = scope.querySelectorAll(".cvz-hitrow");
        PICK[id].forEach(function (k) {
          var tg, c;
          if (hit) { var d = scope.querySelectorAll("circle.cvz-dot")[k]; tg = hit; c = center(d); }
          else { tg = rows[k]; c = tg ? center(tg) : [0, 0]; }
          r.tips.push(tg ? tipOf(tg, c, hit || svgAll) : "");
        });
        // 方向鍵：聚焦感應層、按下（或右）鍵，要出現提示框
        var g = scope.querySelector(".cvz-hitg") || hit;
        if (g) { g.focus(); g.dispatchEvent(new KeyboardEvent("keydown", { key: hit ? "ArrowRight" : "ArrowDown", bubbles: true })); r.kbd = tipEl && !tipEl.hidden ? tipEl.textContent.length : 0; g.blur(); }
        // SVG 文字對比（含亮暗）
        var minC = 99, low = [];
        Array.prototype.forEach.call(svg.querySelectorAll("text"), function (t) {
          if (!t.textContent.trim() || !t.getClientRects().length) return;
          var cs = getComputedStyle(t), fg = lum(cs.fill); if (!fg) return;
          var q = ratio(fg.L, bgOf(t)); minC = Math.min(minC, q);
          if (q < 4.5 && low.length < 4) low.push(t.textContent.slice(0, 12) + " " + q.toFixed(2));
        });
        r.minC = minC; r.low = low; r.sw1 = document.documentElement.scrollWidth;
      }
    });
    // 原本常駐的限制：要看得到、不在 <details> 裡
    var L = V.limits, any = function (sel, kw) { return Array.prototype.some.call(tab.querySelectorAll(sel), function (e) { return vis(e) && e.textContent.indexOf(kw) >= 0; }); };
    // 2026-12-05 擁有者「橘色的東西都先隱藏」：橘色框（.cot-limits、.cot-warn、.ces-warn、.hf-limits、.hf-warn）改收在預設關閉的 details.lim-fold，
    // 摘要＝框開頭的粗體字、外面沒有別的收合、點開看得到（anyf）；改前 any()＝常駐。不是橘色的（p.note、li、.cvz-note）照舊 any()
    // 規格 HS1：橘色框有的在「進階」（details.plain-adv）裡面——限制點開處外面允許那一層（limShownIn）；不是橘色的照舊 any()（進階已打開，只要不在關著的點開處裡）
    var anyf = function (sel, kw) { return Array.prototype.some.call(tab.querySelectorAll(sel), function (e) { return limShownIn(e, ".plain-adv") && e.textContent.indexOf(kw) >= 0; }); };
    L.cotLimits = anyf(".cot-limits", "檢定結論") && anyf(".cot-limits", "基差");
    L.postReg = any("p.note", "登記後的改動");
    L.verdictWarn = anyf(".cot-warn", "歷史上看不出來");
    L.tableNote = anyf(".ces-warn", "不是價格漲跌");
    L.basisTrade = anyf(".cot-warn", "基差交易");
    L.cmpOnly = any(".cot-cr-sum li", "只能逐段看");
    L.cmpSmall = any(".cot-cr-sum li", "只有 3 段");
    L.crisisNote = any("[data-viz=cot-crisis] .cvz-note", "不是同一群人");
    L.hfLimits = anyf(".hf-limits", "合計不是任何一家");
    L.fedStop = anyf(".hf-sec .hf-warn", "已停止更新");
    L.sizeNote = any("[data-viz=hf-size] .note", "會低估");
    L.stratNote = any(".hf-sec .note", "OFR 原文");
    L.ovNote = any("[data-viz=hf-overview] .cvz-note", "不在這張圖裡");
    L.ovOther = any("[data-viz=hf-overview] .cvz-note", "「其他」裡含商品，但官方統計拆不開，所以不能當成商品曝險來看");
    L.envSeen = any("[data-viz=cot-env] li", "樣本少");
    // 以前 c3.body.append(null) 會在危機卡裡寫出一行文字「null」：卡片裡任何元素自己的文字節點只有「null」都算失敗
    // （分頁最上面稽核橫條的明細裡也有一個「null」，是 76-audit.js 的，不在這一組範圍，所以只掃 .card）
    L.noNullText = !Array.prototype.some.call(tab.querySelectorAll(".card *"), function (e) { return Array.prototype.some.call(e.childNodes, function (n) { return n.nodeType === 3 && n.textContent.trim() === "null"; }); });
    // 原表：點開之前先記下收起狀態，點開全部「看數字」後數列數、再量橫捲
    var tbl = {};
    var rowsOf = function (sel) { return Array.prototype.map.call(tab.querySelectorAll(sel), function (t) { return t.querySelectorAll("tbody tr:not(.cot-grp)").length; }); };
    tbl.heat = rowsOf("[data-viz=cot-heat] table.cot-heat");
    tbl.crisis = Array.prototype.map.call(tab.querySelectorAll("[data-viz=cot-crisis] table.cot-crisis-t"), function (t) { return t.querySelectorAll("tbody tr.cot-cr-main").length; });
    tbl.test = rowsOf("[data-viz=cot-test] table.cot-test");
    tbl.env = rowsOf("[data-viz=cot-env] table.cot-groups");
    tbl.ov = rowsOf("[data-viz=hf-overview] table.hf-ov-t");
    tbl.fed = rowsOf("[data-viz=hf-fed] table.hf-fed-t");
    tbl.strat = rowsOf("[data-viz=hf-strat] table.hf-strat-t");
    tbl.size = rowsOf("[data-viz=hf-size] table.hf-size-t");
    V.tblClosed = tbl;
    limOpenAll(tab);
    V.tblOpen = { heat: rowsOf("[data-viz=cot-heat] table.cot-heat"), test: rowsOf("[data-viz=cot-test] table.cot-test"), env: rowsOf("[data-viz=cot-env] table.cot-groups"),
      fed: rowsOf("[data-viz=hf-fed] table.hf-fed-t"), strat: rowsOf("[data-viz=hf-strat] table.hf-strat-t"), size: rowsOf("[data-viz=hf-size] table.hf-size-t") };
    V.openDetVisible = Array.prototype.every.call(tab.querySelectorAll("details[data-viz-table]"), function (d) { return d.getClientRects().length > 0; });
    setTimeout(finish, 500);
  }"""


def probe(theme_unused=None):
    p = BASE.replace('"#news"', '"#cot"').replace('document.getElementById("tab-news")', 'document.getElementById("tab-cot")')
    p = p.replace(READY_OLD, 'var ready = tab && !tab.hidden && document.getElementById("hfagg") && document.getElementById("hfagg").querySelector(".hf-rows, .hf-na") && tab.querySelectorAll("[data-viz]").length >= 8;')
    p = p.replace("hidden: tab ? tab.hidden : null", "hidden: tab ? tab.hidden : null, viz: window.__viz || {}")
    st = STAGE.replace("__IDS__", json.dumps(IDS)).replace("__PICK__", json.dumps(PICK))
    return with_lim(p).replace(POLL_OLD, "if (ready || Date.now() - t0 > 25000) setTimeout(stage, 300); else setTimeout(poll, 100);\n  }" + st)


# ── 把 JS 的格式化函式照抄成 Python（四捨五入：先用精確值，.5 進位，同 toFixed）──
def tofixed(v, d):
    return str(Decimal(abs(v)).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP))


def fsigned(v, d=1, suf=""):
    t = tofixed(v, d)
    return ("±" if float(t) == 0 else "+" if v > 0 else "−") + t + suf


def fnum(v, d):
    t = tofixed(v, d)
    a, _, b = t.partition(".")
    a = f"{int(a):,}"
    return ("-" if v < 0 and float(t) != 0 else "") + a + ("." + b if b else "")


def hround(v, d):          # 27-hfagg.js hfRound：對最短十進位字串進位（.5 進位）
    t = str(Decimal(str(abs(v))).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP))
    return ("-" if v < 0 and float(t) != 0 else "") + t


def hn(v, d=1):
    r = hround(v, d)
    a, _, b = r.partition(".")
    neg = a.startswith("-")
    a = f"{int(a.lstrip('-')):,}"
    return ("-" if neg else "") + a + ("." + b if b else "")


def hp(v, d=1):
    return hround(v, d) + "%"


def expect(root):
    """依 JSON 算出每張圖要有的標記數、列數與抽查點應顯示的字串（空白、分隔符不計，只比數值字串）。"""
    d = root / "docs" / "data"
    S = json.loads((d / "cot.json").read_text(encoding="utf-8"))
    H = json.loads((d / "hfagg.json").read_text(encoding="utf-8"))
    inst = {x["id"]: x for x in S["insts"]}
    E = {}
    # 1. 標的熱度
    rows = []
    for m in sorted(S["markets"], key=lambda m: ORDER.index(m["id"]) if m["id"] in ORDER else 9):      # 規格 HS1：股票→債券→外匯→商品
        xs = sorted([r for r in S["now"] if r["m"] == m["id"]], key=lambda r: -(r["pct"] if isinstance(r.get("pct"), (int, float)) else -1))
        rows += xs
    fin = lambda v: isinstance(v, (int, float))  # noqa: E731
    E["cot-heat"] = dict(dots=sum(1 for r in S["now"] if fin(r.get("pct"))), legend=3, tbl=("heat", [len(S["now"])]),
                         dotsMain=sum(1 for r in S["now"] if fin(r.get("pct")) and (r["pct"] >= 90 or r["pct"] <= 10)),
                         tips=[[inst[r["id"]]["name"], r["date"], fnum(r["pct"], 0), fsigned(r["npct"], 1, "%"), fsigned(r["net"], 0)] + ([fsigned(r["chg13"], 1)] if fin(r.get("chg13")) else []) + ([fsigned(r["am"], 1, "%")] if fin(r.get("am")) else []) for r in (rows[k] for k in PICK["cot-heat"])],
                         vals=[fnum(r["pct"], 0) for r in rows if fin(r.get("pct")) and (r["pct"] >= 90 or r["pct"] <= 10)])
    # 2. 危機與修正
    cr = [c for c in S["crisis"] if c["group"] == "crisis"] + [c for c in S["crisis"] if c["group"] == "correction"]
    def ab(v):
        return f"{fsigned(v['pos0'], 1)} → {fsigned(v['pos1'], 1)}・{v['label']}"
    E["cot-crisis"] = dict(dots=len(cr) * 4 * 2, legend=6, tbl=("crisis", [3, 13]),
                           tips=[[cr[k]["name"]] + [ab(cr[k]["markets"][m["id"]]) for m in S["markets"]] for k in PICK["cot-crisis"]])
    # 3. 檢定
    cells = sorted([c for c in S["test"]["cells"] + S["test"]["pooled"] if c.get("p") is not None], key=lambda c: c["p"])
    ids = ["_pool"] + [x["id"] for x in S["insts"] if any(c["inst"] == x["id"] for c in S["test"]["cells"])]
    def tt(c):
        u = " bp" if c["unit"] == "bp" else "σ" if c["unit"] == "σ" else "%"
        return [("全部標的合併" if c["inst"] == "_pool" else inst[c["inst"]]["name"]), fsigned(c["mean"], 2, u), fnum(c["hit"], 0) + "%", f"{fsigned(c['null_lo'], 2)}～{fsigned(c['null_hi'], 2)}", fnum(c["p"], 2), fnum(c["q"], 2)]
    mq = re.search(r"q\s*=\s*([0-9.]+)", (S["test"].get("prereg") or {}).get("multiple") or "")
    E["cot-test"] = dict(q=bool(mq), dots=len(cells), legend=4, tbl=("test", [2 * len(ids)]), tips=[tt(cells[k]) + [f"{k + 1}／{len(cells)}"] for k in PICK["cot-test"]])
    # 4. 平時走向環境
    g = S["normal"]["groups"]
    E["cot-env"] = dict(bars=len(g) * 4, legend=4, tbl=("env", [len(g)]), smalls=sum(1 for x in g if x.get("small")),
                        tips=[[g[k]["name"]] + [fsigned(g[k]["markets"][m["id"]]["median"], 1, "%") for m in S["markets"]] + [fnum(g[k]["markets"][m["id"]]["long_share"], 0) + "%" for m in S["markets"]] for k in PICK["cot-env"]],
                        vals=[fsigned(x["markets"][m["id"]]["median"], 1, "%") for x in g for m in S["markets"]])
    # 5. 五大市場多空
    ms = [m for m in H["markets"] if m.get("latest") and m.get("short") and m.get("net") and m["id"] not in ("ird", "cash")]
    E["hf-overview"] = dict(other=any(m["id"] == "other" for m in ms), bars=len(ms) * 2, legend=2, tbl=("ov", [len(ms)]),
                            tips=[[ms[k]["name"], hp(ms[k]["latest"]["long"]), hp(ms[k]["latest"]["short"]), hp(ms[k]["latest"]["net"])] for k in PICK["hf-overview"]],
                            vals=[f"賭漲 {hp(m['latest']['long'])}" for m in ms] + [f"賭跌 {hp(m['latest']['short'])}" for m in ms])
    # 6. 聯準會
    L = H["fed"]["latest"]
    rs = sorted(L["rows"], key=lambda r: -r["pct"])
    E["hf-fed"] = dict(bars=len(rs), tbl=("fed", [len(L["rows"]) + 3]), tips=[[rs[k]["name"], hp(rs[k]["pct"]), hn(rs[k]["bn"], 1)] for k in PICK["hf-fed"]], vals=[hp(r["pct"]) for r in rs])
    # 7. 策略
    st = H["strategies"]
    E["hf-strat"] = dict(bars=len(st) * 3, tbl=("strat", [len(st)]),
                         tips=[[st[k]["name"], hn(st[k]["latest"]["count"], 0), hn(float(f"{st[k]['latest']['nav'] / 1e9:.12g}"), 0), hp(st[k]["latest"]["nav_share"]), hn(st[k]["latest"]["lev_gav"], 2), hn(st[k]["latest"]["lev_nav"], 2), hp(st[k]["latest"]["cash_gav"])] for k in PICK["hf-strat"]],
                         vals=[hp(x["latest"]["nav_share"]) for x in st] + [hn(x["latest"]["lev_gav"], 2) for x in st] + [hp(x["latest"]["cash_gav"]) for x in st])
    # 8. 規模
    i = len(H["dates"]) - 1
    sz = H["sizes"]
    E["hf-size"] = dict(bars=len(sz) * 4, tbl=("size", [len(sz)]),
                        tips=[[sz[k]["name"], hn(sz[k]["lev"][i], 2), hp(sz[k]["cash"][i]), hn(sz[k]["creditors"][i], 0), hp(sz[k]["top3"][i])] for k in PICK["hf-size"]],
                        vals=[hn(z["lev"][i], 2) for z in sz] + [hp(z["cash"][i]) for z in sz] + [hn(z["creditors"][i], 0) for z in sz] + [hp(z["top3"][i]) for z in sz])
    return E


def judge(res, E):
    f = []
    if res["errs"]:
        f.append(f"JS 錯誤：{res['errs'][:3]}")
    if res["hidden"] is not False:
        f.append("熱錢部位分頁沒有顯示")
    if res["sw"] > res["cw"] + 1:
        f.append(f"整頁有橫向捲動（scrollWidth {res['sw']} > {res['cw']}）")
    if res["wide"]:
        f.append(f"有元素超出視窗右邊：{res['wide']}")
    if res["low"]:
        f.append(f"對比不足：{res['low']}")
    V = res.get("viz") or {}
    for id_ in IDS:
        r, e = (V.get("ids") or {}).get(id_), E[id_]
        if not r or not r.get("exists"):
            f.append(f"{id_}：沒有這張圖（data-viz）")
            continue
        if not (r["visible"] and r["svg"]):
            f.append(f"{id_}：圖沒有顯示（visible {r['visible']}、svg {r['svg']}）")
            continue
        if r["how"] < 20 or r["seen"] < 10:
            f.append(f"{id_}：「怎麼讀」{r['how']} 字、「看到什麼」{r['seen']} 字（點開後都要看得到）")
        # 規格 HS1：主圖在預設畫面、其他在「進階」；摺疊版的圖把「怎麼讀」「看到什麼」收在「這張圖怎麼讀」。改前：兩者常駐
        if (V.get("where") or {}).get(id_) != WHERE[id_] or r.get("howFold") != (id_ in FOLD):
            f.append(f"{id_}：位置 {(V.get('where') or {}).get(id_)}（應 {WHERE[id_]}）、「怎麼讀」收在「這張圖怎麼讀」{r.get('howFold')}（應 {id_ in FOLD}）")
        if "dotsMain" in e and r.get("dotsMain") != e["dotsMain"]:
            f.append(f"{id_}：預設那張只畫 3 年來最極端的標的：{r.get('dotsMain')} 個點（JSON 有 {e['dotsMain']} 個）")
        for k in ("dots", "bars"):
            if k in e and r[k] != e[k]:
                f.append(f"{id_}：{k} 標記 {r[k]} 個，JSON 應有 {e[k]} 個")
        if r["marks"] < 8:
            f.append(f"{id_}：SVG 標記只有 {r['marks']} 個")
        if "legend" in e and r["legend"] < e["legend"]:
            f.append(f"{id_}：圖例 {r['legend']} 項（≥ 2 個系列要有圖例，應 ≥ {e['legend']}）")
        if not (r["det"] and r["detClosed"] and not r["chartInDet"]):
            f.append(f"{id_}：「看數字」要有、一開始收起，而圖本身不能在 <details> 裡（det {r['det']}、收起 {r['detClosed']}、圖在 details {r['chartInDet']}）")
        if len(r["tips"]) != 3 or any(len(t) < 5 for t in r["tips"]):
            f.append(f"{id_}：滑過沒有出現提示框：{[t[:30] for t in r['tips']]}")
        else:
            for k, (tip, want) in enumerate(zip(r["tips"], e["tips"])):
                miss = [w for w in want if w not in tip]
                if miss:
                    f.append(f"{id_}：第 {PICK[id_][k]} 筆提示框和 JSON 對不上，缺 {miss}；提示框＝{tip[:140]!r}")
        for w in e.get("vals", []):
            if w not in r["vals"]:
                f.append(f"{id_}：圖上的數值標籤沒有 {w!r}（現有 {r['vals'][:6]}…）")
        if id_ == "hf-overview" and e.get("other") and ("其他（含商品）" not in r["labs"] or "其他" in r["labs"]):
            f.append(f"{id_}：「其他」那一列的標籤要寫成「其他（含商品）」，不能縮成「其他」（現有 {r['labs']}）")
        if id_ in ("cot-env", "cot-crisis"):
            bad_ax = [t for t in r["axis"] if re.match(r"^-\d", t)]
            if bad_ax or not any(t.startswith("−") for t in r["axis"]):
                f.append(f"{id_}：軸刻度負號要和數值標籤一樣用「−」，不能是 ASCII「-」（現有 {r['axis']}）")
        if id_ == "cot-test":
            narrow = res["cw"] <= 720
            if r["dotGap"] is None or r["dotGap"] < 8:
                f.append(f"{id_}：相鄰兩點的水平間距 {r['dotGap']}px（要 ≥ 8px，每個點都要分得開）")
            if narrow and not (r["scrollx"] and r["scrollOverflow"] and r["swipeShown"]):
                f.append(f"{id_}：窄螢幕要在圖自己的框裡橫向捲動並顯示「左右滑動看全部」（scrollx {r['scrollx']}、可捲 {r['scrollOverflow']}、提示 {r['swipeShown']}）")
            if not narrow and (r["scrollx"] or r["swipeShown"]):
                f.append(f"{id_}：寬螢幕不該出現捲動框或「左右滑動」提示")
            if not r["bhLine"] and e["q"]:
                f.append(f"{id_}：門檻線（BH）沒畫出來")
            if any("BH 門檻" in t for t in r["legendTxt"]) != bool(e["q"]):
                f.append(f"{id_}：q 解析得到（{e['q']}）時圖例才要有「BH 門檻」一項（現有 {r['legendTxt']}）")
        if r.get("kbd", 0) < 5:
            f.append(f"{id_}：方向鍵沒有叫出提示框")
        if r.get("low"):
            f.append(f"{id_}：SVG 文字對比 < 4.5：{r['low']}")
        if "smalls" in e and (r["smalls"] < e["smalls"] or r["smalls"] % e["smalls"]):     # 窄螢幕小圖由上往下疊，每格各畫一次列標籤
            f.append(f"{id_}：「樣本少」的列標籤 {r['smalls']} 個，JSON 有 {e['smalls']} 組（窄螢幕每格重畫，應是整數倍）")
        if r["marks"] and not r["det"]:
            f.append(f"{id_}：沒有「看數字」")
    # 原表還在、列數不變
    tc, to = V.get("tblClosed") or {}, V.get("tblOpen") or {}
    for id_ in IDS:
        key, rows = E[id_]["tbl"]
        if tc.get(key) != rows:
            f.append(f"{id_}：原表列數 {tc.get(key)}（應 {rows}）")
        if key in to and to[key] != rows:
            f.append(f"{id_}：點開「看數字」後原表列數 {to[key]}（應 {rows}）")
    if not V.get("advClosed") or (V.get("nAdv") or 0) < 6:
        f.append(f"「進階」與「這張圖怎麼讀」預設都要關著（{V.get('advClosed')}）、進階至少 6 個（{V.get('nAdv')}）")
    if not V.get("openDetVisible"):
        f.append("點開「看數字」後有的 details 沒有顯示")
    L = V.get("limits") or {}
    names = {"cotLimits": "先看限制＋檢定結論", "postReg": "登記後的改動（POST_REG_CHANGES）", "verdictWarn": "檢定卡的結論警語", "tableNote": "危機表「不是價格漲跌」", "basisTrade": "平時走向的基差交易提醒",
             "cmpOnly": "危機三段並排「只能逐段看」", "cmpSmall": "危機組「只有 3 段」", "crisisNote": "危機圖的口徑提醒", "hfLimits": "對沖基金業整體的先看限制", "fedStop": "聯準會「已停止更新」",
             "sizeNote": "規模分群「債權人數會低估」", "stratNote": "策略分群 OFR 原文說明", "ovNote": "五大市場圖「不在這張圖裡」", "ovOther": "五大市場圖「其他」裡含商品、不能當成商品曝險", "envSeen": "環境分組「樣本少」", "noNullText": "頁面上沒有多餘的「null」文字"}
    for k, n in names.items():
        if not L.get(k):
            f.append(f"限制不見：橘色框要收在預設關閉的限制點開處、點開看得到，其餘要常駐：{n}")
    return f


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    ap.add_argument("-v", "--verbose", action="store_true", help="印出每張圖的抽查比對")
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium")
        return 2
    local, pub = root / "dashboard.html", root / "docs" / "index.html"
    if not (local.exists() and pub.exists() and (root / "docs/data/cot.json").exists() and (root / "docs/data/hfagg.json").exists()):
        print("SKIP：沒有建好的 dashboard.html／docs/（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    E = expect(root)
    pr = probe()
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_viz_"))
    results, srv = [], None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src_local, src_pub = local.read_text(encoding="utf-8"), pub.read_text(encoding="utf-8")
        for mode in ("file", "http"):
            for theme in T.THEMES:
                if mode == "file":
                    page = tmp / f"local_{theme}.html"
                    page.write_text(T.inject(src_local, theme, pr), encoding="utf-8")
                    url = page.as_uri()
                else:
                    page = site / f"probe_{theme}.html"
                    page.write_text(T.inject(src_pub, theme, pr), encoding="utf-8")
                    url = f"http://127.0.0.1:{port}/{page.name}"
                for w in T.WIDTHS:
                    res, err = T.run_chrome(chrome, url, w, tmp / f"prof_{mode}_{theme}_{w}")
                    name = f"{mode} {w}px {theme}"
                    if res is None:
                        results.append((name, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                        print(f"  FAIL {name}：沒有探針結果")
                        continue
                    fl = judge(res, E)
                    V = (res.get("viz") or {}).get("ids") or {}
                    print(("  PASS " if not fl else "  FAIL ") + f"{name}：圖 {sum(1 for i in IDS if (V.get(i) or {}).get('svg'))}/{len(IDS)}、"
                          f"頁寬 {res['sw']}／{res['cw']}、一般文字最低對比 {res['minMain']:.2f}、SVG 文字最低 {min((V[i].get('minC', 99) for i in V if V[i].get('svg')), default=99):.2f}"
                          + ("" if not fl else "  ← " + "；".join(fl[:6])))
                    if a.verbose and mode == "file" and w == 1280 and theme == "light":
                        for i in IDS:
                            for k, (tip, want) in enumerate(zip(V[i]["tips"], E[i]["tips"])):
                                print(f"    [對照] {i} 第 {PICK[i][k]} 筆：JSON 值 {want} → 提示框「{tip[:110]}」")
                    results.append((name, fl))
                    if theme == "dark" and res["bodyL"] > 0.2:
                        results.append((name + " 暗色", ["暗色主題沒有生效"]))
                    if theme == "light" and res["bodyL"] < 0.5:
                        results.append((name + " 亮色", ["亮色主題沒有生效"]))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, f in results if f]
    if bad:
        print(f"VIZ COT WEB TEST FAILED（{len(bad)}／{len(results)}）：{bad}")
        return 1
    print(f"VIZ COT WEB TEST PASSED（{len(results)} 項：file／http × 390／1280 × 亮／暗；8 張圖）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
