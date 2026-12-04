#!/usr/bin/env python3
"""網頁測試：「時間軸」分頁（web/js/21-longview.js；資料 data/longview/site.json，延後載入鍵 longview）。
在 file／http 兩種模式、390／1280 寬、亮／暗色下檢查（期望值都由這支測試自己從 site.json 算）：
  1. 三段都畫出來（① 四大市場、② 重大事件、③ 台股）；兩張時間軸各四列、同一張圖的四列對齊同一條時間軸；
     全期的年份刻度是 5 的倍數而且彼此不重疊；事件標記（前 15 名）彼此不重疊；
  2. ① 每列的線數＝後端預設顯示的條數；點圖例會增減（打開一條預設關閉的、關掉一條預設顯示的，再還原）；
  3. ② 預設順序＝JSON 的名次；切換排序後順序＝對應的清單、橫向長條跟著排序鍵換；預設 20 列、展開後全部；
     點一列後明細裡的跌幅與金額文字＝JSON 格式化後的值；①③ 兩張圖都出現被選事件的線與被選標記；
     「在時間軸上看」把兩張圖的期間切到事件前 1 年～後 2 年；
  4. ③ 外資那一列：月資料是長條、空白區塊有原因文字（圖上＋圖下常駐）、年度估計 13 根、正負號不確定的有標；
  5. 常駐限制不在任何 <details> 裡；滑過圖有數字（桌機＝提示框、手機＝圖下方固定那一塊）；鍵盤左右鍵會動；
  6. 沒有 JS 錯誤、畫面與 SVG 屬性沒有字面 null／undefined／NaN、整頁沒有橫向捲動、文字對比 ≥ 4.5。
等待一律等「畫面屬於目標狀態」；停滯超過 1.2 秒就直接呼叫圖的 _render()（無頭虛擬時間下 requestAnimationFrame 偶爾不觸發），並印出補畫次數。
只用標準庫＋一個無頭 Chromium；找瀏覽器與注入方式沿用 tests/test_news_tab.py，探針是這支自己的。

用法：python3 tests/test_longview_tab.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面／沒有 site.json（沒有測）。
"""
import argparse
import concurrent.futures as cf
import functools
import http.server
import json
import pathlib
import shutil
import sys
import tempfile
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

ROOT = T.ROOT
MIN_TEXT = 4.5
TOPN, FIRST = 15, 20          # 和 21-longview.js 的 LNG_TOPN／LNG_FIRST 相同
SORTS = ("loss", "gdp", "loss60", "date")

PROBE = r"""<script>
(function () {
  var CFG = __CFG__;
  var errs = window.__errs = [];
  window.addEventListener("error", function (e) { errs.push("error: " + (e.message || e.type) + " @" + (e.filename || "").slice(-30) + ":" + (e.lineno || "")); }, true);
  window.addEventListener("unhandledrejection", function (e) { errs.push("rejection: " + ((e.reason && e.reason.message) || e.reason)); });
  var ce = console.error;
  console.error = function () { errs.push("console.error: " + Array.prototype.map.call(arguments, String).join(" ")); return ce.apply(console, arguments); };
  document.documentElement.setAttribute("data-theme", "__THEME__");
  try { localStorage.clear(); } catch (e) {}
  try { history.replaceState(null, "", "#long"); } catch (e) { location.hash = "#long"; }
  document.addEventListener("DOMContentLoaded", function () { document.documentElement.classList.remove("gfd-locked"); });
  var out = { nudges: 0, timeouts: [] };
  function $(s, r) { return (r || document).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }
  function tab() { return document.getElementById("tab-long"); }
  function plot(id) { return $('#tab-long .lng-plot[data-chart="' + id + '"]'); }
  function lum(c) {
    var m = String(c).match(/rgba?\(([^)]+)\)/); if (!m) return null;
    var p = m[1].split(/[ ,\/]+/).filter(Boolean).map(function (x) { return parseFloat(x); });
    var f = function (v) { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return { L: 0.2126 * f(p[0]) + 0.7152 * f(p[1]) + 0.0722 * f(p[2]), a: p.length > 3 ? p[3] : 1 };
  }
  function bgOf(el) {
    for (var e = el; e; e = e.parentElement) { var l = lum(getComputedStyle(e).backgroundColor); if (l && l.a > 0.5) return l.L; }
    return lum(getComputedStyle(document.body).backgroundColor).L;
  }
  function ratio(a, b) { var x = Math.max(a, b), y = Math.min(a, b); return (x + 0.05) / (y + 0.05); }
  /* 等到 cond() 成立；停滯超過 1.2 秒就把兩張圖的 _render() 直接叫一次（rAF 回呼本來要做的同一件事），記次數；8 秒還不成立記逾時 */
  function waitFor(name, cond, cb) {
    var t1 = Date.now(), nudged = false;
    (function w() {
      var ok = false; try { ok = !!cond(); } catch (e) { ok = false; }
      if (ok) return setTimeout(cb, 30);
      var el = Date.now() - t1;
      if (el > 8000) { out.timeouts.push(name); return cb(); }
      if (el > 1200 && !nudged) {
        nudged = true;
        ["markets", "tw"].forEach(function (id) { var p = plot(id); if (p && typeof p._render === "function") { p._render(); out.nudges++; } });
      }
      setTimeout(w, 60);
    })();
  }
  function rowsOf(id) { return $$(".lng-row", plot(id)); }
  function lineCounts(id) { var o = {}; rowsOf(id).forEach(function (r) { o[r.getAttribute("data-row")] = r.querySelectorAll("path.lng-line").length; }); return o; }
  function order() { return $$("#tab-long table.lng-ev > tbody > tr.lng-ev-r").map(function (r) { return r.getAttribute("data-id"); }); }
  function bars() {
    var rows = $$("#tab-long table.lng-ev > tbody > tr.lng-ev-r");
    var ks = {}, per = rows.map(function (r) { var b = r.querySelectorAll(".lng-bar"); if (b.length === 1) ks[b[0].getAttribute("data-k")] = 1; return b.length; });
    var first = rows[0] && rows[0].querySelector(".lng-bar i");
    return { per: per.every(function (n) { return n === 1; }), keys: Object.keys(ks), first: first ? first.style.width : null };
  }
  function overlap(boxes, pad) {     // 一維區間（同一排）有沒有重疊
    boxes = boxes.slice().sort(function (a, b) { return a.l - b.l; });
    for (var i = 1; i < boxes.length; i++) if (boxes[i].l < boxes[i - 1].r + pad) return true;
    return false;
  }
  function geometry(id) {
    var p = plot(id), g = { rows: rowsOf(id).length };
    var hits = $$("rect.hit", p).map(function (h) { return h.getAttribute("x") + "|" + h.getAttribute("width") + "|" + Math.round(h.getBoundingClientRect().left * 10) / 10; });
    g.aligned = hits.length === 4 && hits.every(function (x) { return x === hits[0]; });
    var yrs = $$("text.lng-yr", p);
    g.years = yrs.map(function (t) { return Number(t.textContent); });
    g.yearsOverlap = overlap(yrs.map(function (t) { var b = t.getBoundingClientRect(); return { l: b.left, r: b.right }; }), 3);
    g.yearRows = $$(".lng-row", p).filter(function (r) { return r.querySelector("text.lng-yr"); }).length;
    var mk = $$(".lng-lane .lng-mk circle", p).map(function (c) { return { x: Number(c.getAttribute("cx")), y: Number(c.getAttribute("cy")), r: Number(c.getAttribute("r")) }; });
    g.marks = mk.length; g.markClash = 0;
    for (var i = 0; i < mk.length; i++) for (var j = i + 1; j < mk.length; j++) {
      if (Math.hypot(mk[i].x - mk[j].x, mk[i].y - mk[j].y) < mk[i].r + mk[j].r - 0.5) g.markClash++;
    }
    g.markRanks = $$(".lng-lane .lng-mk", p).reduce(function (n, m) { return n + ((m.getAttribute("aria-label") || "").match(/第 \d+ 名/g) || []).length; }, 0);
    g.markLines = $$(".lng-row", p).map(function (r) { return r.querySelectorAll("line.lng-mk-line").length; });
    g.i0 = Number(p.dataset.i0); g.i1 = Number(p.dataset.i1);
    return g;
  }
  function selState() {
    var o = {};
    ["markets", "tw"].forEach(function (id) {
      var p = plot(id), ln = $(".lng-sel-line", p), wrap = $(".lng-rows", p);
      var inside = false;
      if (ln && wrap) { var a = ln.getBoundingClientRect(), b = wrap.getBoundingClientRect(); inside = a.left >= b.left && a.left <= b.right && a.height > 100; }
      o[id] = { line: ln ? ln.getAttribute("data-id") : null, inside: inside, markOn: $$(".lng-lane .lng-mk-on", p).map(function (m) { return m.getAttribute("data-id"); }),
        bands: $$("rect.lng-sel-band", p).length, i0: Number(p.dataset.i0), i1: Number(p.dataset.i1),
        note: (function () { var n = p.parentElement.querySelector(".lng-selnote"); return n && !n.hidden ? n.textContent : null; })(),
        chip: (function () { var c = $('.lng-range .chip[aria-pressed="true"]', p.closest(".card")); return c ? c.getAttribute("data-r") : null; })() };
    });
    return o;
  }
  function hover(id) {
    var p = plot(id), hit = $("rect.hit", p), tip = document.getElementById("tip"), info = p.parentElement.querySelector(".lng-info");
    var b = hit.getBoundingClientRect();
    hit.dispatchEvent(new PointerEvent("pointermove", { clientX: b.left + b.width * 0.62, clientY: b.top + 12, bubbles: true }));
    var r = { tip: tip && !tip.hidden ? tip.textContent : null, info: info ? info.textContent : null, cross: !!($(".lng-cross", p) && !$(".lng-cross", p).hidden),
      dots: $$("circle.lng-dot", p).filter(function (c) { return c.getAttribute("visibility") === "visible"; }).length };
    hit.dispatchEvent(new PointerEvent("pointerleave", { bubbles: true }));
    return r;
  }
  function keys(id) {      // 鍵盤：End 到最後一個月，再按一次左鍵
    var p = plot(id), wrap = $(".lng-rows", p), info = p.parentElement.querySelector(".lng-info-h");
    wrap.focus();
    wrap.dispatchEvent(new KeyboardEvent("keydown", { key: "End", bubbles: true }));
    var a = (p.parentElement.querySelector(".lng-info-h") || {}).textContent || "";
    wrap.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }));
    var b = (p.parentElement.querySelector(".lng-info-h") || {}).textContent || "";
    return [a.slice(0, 7), b.slice(0, 7)];
  }
  function tw() {
    var p = plot("tw"), o = { rows: rowsOf("tw").map(function (r) { return r.getAttribute("data-row"); }) };
    var f = $('.lng-row[data-row="foreign"]', p);
    o.bars = f ? f.querySelectorAll("path.lng-bars").length : 0;
    o.lines = lineCounts("tw");
    o.gaps = f ? $$("rect.lng-gap", f).map(function (g) { var t = g.querySelector("title"); return t ? t.textContent : ""; }) : [];
    o.gapText = f ? $$("text.lng-gap-t", f).map(function (t) { return t.textContent; }) : [];
    o.est = f ? f.querySelectorAll("rect.lng-est").length : 0;
    o.estQ = f ? f.querySelectorAll("rect.lng-est-q").length : 0;
    o.qMarks = f ? f.querySelectorAll("text.lng-q").length : 0;
    o.legend = f ? ($(".lng-lg", f) || {}).textContent || "" : "";
    o.why = $$("#lng-tw .lng-gap-why").map(function (li) { return { t: li.textContent, ok: !li.closest("details") && li.getClientRects().length > 0 }; });
    o.ann = $$("#lng-tw .lng-ann-r").length; o.annQ = $$("#lng-tw .lng-ann-q").length;
    o.annWhy = $$("#lng-tw .lng-ann-w").filter(function (e) { return !e.closest("details") && e.getClientRects().length > 0; }).length;
    o.annHead = ($("#lng-tw .lng-ann-h") || {}).textContent || "";
    o.link = !!$("#lng-tw .lng-link button");
    return o;
  }
  function audit() {       // 字面 null／undefined／NaN、橫向捲動、超出右緣、對比
    var t = tab(), a = { low: [], wide: [], minC: 99 };
    var bad = (t.textContent.match(/\b(null|undefined|NaN)\b/g) || []);
    $$("svg *", t).forEach(function (el) {
      for (var i = 0; i < el.attributes.length; i++) { var v = el.attributes[i].value; if (/NaN|undefined|null/.test(v) && bad.length < 6) bad.push(el.tagName + "@" + el.attributes[i].name + "=" + v.slice(0, 30)); }
    });
    a.badText = bad.slice(0, 6);
    a.sw = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth); a.cw = document.documentElement.clientWidth;
    $$("*", t).forEach(function (el) {
      var b = el.getBoundingClientRect();
      if (!b.width || b.right <= window.innerWidth + 1) return;
      for (var e = el.parentElement; e && e !== document.body; e = e.parentElement) { var ov = getComputedStyle(e).overflowX; if (ov === "auto" || ov === "scroll" || ov === "hidden") return; }
      if (a.wide.length < 6) a.wide.push(el.tagName + "." + (el.getAttribute("class") || "") + " right=" + Math.round(b.right));
    });
    var seen = 0;
    $$("svg text, h2, h3, h4, h5, p, li, td, th, span, b, button, q, a, summary, .lng-row-t, .lng-info-t, .lng-info-h, .st-l, .st-v, .st-s", t).forEach(function (el) {
      if (!el.getClientRects().length) return;
      var own = Array.prototype.some.call(el.childNodes, function (n) { return n.nodeType === 3 && n.textContent.trim(); });
      if (!own) return;
      if (el.closest('.lg[aria-pressed="false"], :disabled')) return;       // 關掉的圖例、不能按的鈕：刻意變淡
      var cs = getComputedStyle(el), isSvg = el instanceof SVGElement;
      var fg = lum(isSvg ? cs.fill : cs.color); if (!fg) return;
      var bg;
      if (isSvg && el.classList.contains("lng-on-fill")) { var prev = el.previousElementSibling, pl = prev && lum(getComputedStyle(prev).fill); bg = pl ? pl.L : bgOf(el); }
      else if (isSvg && el.classList.contains("lng-gap-t")) { var gl = lum(cs.stroke); bg = gl ? gl.L : bgOf(el); }   // 空白區塊裡的字：底是區塊的顏色（字的描邊同色）
      else bg = bgOf(el);
      var rt = ratio(fg.L, bg); seen++;
      if (rt < a.minC) a.minC = rt;
      if (rt < __MIN__ && a.low.length < 8) a.low.push(el.tagName + "." + (el.getAttribute("class") || "") + " " + rt.toFixed(2) + " 「" + el.textContent.trim().slice(0, 14) + "」");
    });
    a.texts = seen;
    a.bodyL = lum(getComputedStyle(document.body).backgroundColor).L;
    return a;
  }
  function click(sel, root) { var el = $(sel, root); if (el) el.click(); return !!el; }
  var steps = [
    function (next) {   // 0. 基本：三段、列數、線數、幾何、限制、預設順序
      var t = tab();
      out.tabHidden = t ? t.hidden : null;
      out.sections = ["lng-markets", "lng-events", "lng-tw"].map(function (id) { return !!document.getElementById(id); });
      out.jump = $$("#tab-long .lng-jump .chip").length;
      out.lines0 = lineCounts("markets");
      out.legend0 = rowsOf("markets").map(function (r) { return r.querySelectorAll(".lng-lg .lg").length; });
      out.geo = { markets: geometry("markets"), tw: geometry("tw") };
      out.limits = $$("#lng-events .lng-limits li").map(function (li) { return { t: li.textContent, ok: !li.closest("details") && li.getClientRects().length > 0 }; });
      out.basis = (function () { var b = $("#lng-markets .lng-basis"); return b ? { t: b.textContent, ok: !b.closest("details") && b.getClientRects().length > 0 } : null; })();
      out.order0 = order(); out.bars0 = bars();
      out.tw = tw();
      out.hover = { markets: hover("markets"), tw: hover("tw") };
      out.keys = keys("markets");
      next();
    },
    function (next) {   // 1. 圖例：打開一條預設關閉的
      out.lgOn = click('.lg[data-k="' + CFG.offKey + '"]', plot("markets"));
      waitFor("legend-on", function () { return lineCounts("markets")[CFG.offRow] === CFG.lines[CFG.offRow] + 1; }, function () { out.lines1 = lineCounts("markets"); next(); });
    },
    function (next) {   // 2. 再關掉一條預設顯示的
      out.lgOff = click('.lg[data-k="' + CFG.onKey + '"]', plot("markets"));
      waitFor("legend-off", function () { return lineCounts("markets")[CFG.offRow] === CFG.lines[CFG.offRow]; }, function () {
        out.lines2 = lineCounts("markets");
        out.pressed2 = [$('.lg[data-k="' + CFG.offKey + '"]', plot("markets")).getAttribute("aria-pressed"), $('.lg[data-k="' + CFG.onKey + '"]', plot("markets")).getAttribute("aria-pressed")];
        click('.lg[data-k="' + CFG.offKey + '"]', plot("markets")); click('.lg[data-k="' + CFG.onKey + '"]', plot("markets"));
        waitFor("legend-reset", function () { return JSON.stringify(lineCounts("markets")) === JSON.stringify(out.lines0); }, function () { out.lines3 = lineCounts("markets"); next(); });
      });
    },
    function (next) {   // 3. 排序切換
      out.sorts = {};
      var ks = CFG.sorts.slice(1).concat([CFG.sorts[0]]), i = 0;
      (function one() {
        if (i >= ks.length) return next();
        var k = ks[i++];
        click('#lng-events .lng-sort .chip[data-s="' + k + '"]');
        waitFor("sort-" + k, function () { var t = $("#tab-long table.lng-ev"); return t && t.getAttribute("data-sort") === k; }, function () { out.sorts[k] = { order: order(), bars: bars() }; one(); });
      })();
    },
    function (next) {   // 4. 顯示全部／收回
      click("#lng-events .lng-all");
      waitFor("all", function () { return order().length > CFG.first; }, function () {
        out.orderAll = order(); out.allLabel = $("#lng-events .lng-all").textContent;
        click("#lng-events .lng-all");
        waitFor("first", function () { return order().length === CFG.first; }, function () { out.orderBack = order().length; next(); });
      });
    },
    function (next) {   // 5. 選一個事件：明細的數字、①③ 的被選標記
      out.picked = click('#tab-long tr.lng-ev-r[data-id="' + CFG.sel.id + '"] .rowbtn');
      waitFor("select", function () { var s = selState(); return $('#tab-long .lng-detail[data-id="' + CFG.sel.id + '"]') && s.markets.line === CFG.sel.id && s.tw.line === CFG.sel.id; }, function () {
        var d = $("#tab-long .lng-detail"), f = {};
        if (d) $$("[data-f]", d).forEach(function (e) { f[e.getAttribute("data-f")] = e.textContent; });
        out.detail = { id: d ? d.getAttribute("data-id") : null, f: f, inDetails: !!(d && d.closest("details")), text: d ? d.textContent.length : 0,
          go: !!$(".lng-go", d), open: !!$(".lng-open", d), rowOn: $$("#tab-long tr.lng-ev-r.lng-on").map(function (r) { return r.getAttribute("data-id"); }) };
        out.sel1 = selState();
        next();
      });
    },
    function (next) {   // 6. 在時間軸上看：兩張圖都切到事件前後
      click("#tab-long .lng-detail .lng-go");
      waitFor("go-axis", function () { var s = selState(); return s.markets.chip === "event" && s.tw.chip === "event" && s.markets.i0 === CFG.sel.i0 && s.tw.i0 === CFG.sel.i0; }, function () {
        out.sel2 = selState();
        out.geoEvent = { markets: geometry("markets"), tw: geometry("tw") };
        click('#lng-markets .lng-range .chip[data-r="all"]');
        waitFor("range-all", function () { var s = selState(); return s.markets.chip === "all" && s.tw.chip === "all" && s.markets.i0 === 0; }, function () { out.sel3 = selState(); out.audit = audit(); next(); });
      });
    }
  ];
  function finish() {
    out.errs = errs;
    var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  function run(i) {
    if (i >= steps.length) return finish();
    try { steps[i](function () { run(i + 1); }); } catch (e) { errs.push("probe step " + i + ": " + e.message); finish(); }
  }
  function ready() {
    var t = tab();
    return t && !t.hidden && !$("#tab-long .loading") && $("#tab-long tr.lng-ev-r") && rowsOf("markets").length === 4 && rowsOf("tw").length === 4
      && $$("svg.lng-svg", plot("markets")).length === 4 && $$("svg.lng-svg", plot("tw")).length === 4;
  }
  window.addEventListener("load", function () {
    setTimeout(function () { waitFor("ready", ready, function () { if (!ready()) { out.notReady = (tab() || {}).textContent ? tab().textContent.slice(0, 80) : "（空的）"; return finish(); } run(0); }); }, 50);
  });
})();
</script>
"""


def fix(v, d=2):
    """和頁面的 lngFix 同一種寫法：固定小數位＋千分位，負號用 −。"""
    s = f"{abs(v):,.{d}f}"
    return ("−" if v < 0 and float(s.replace(",", "")) != 0 else "") + s


def expect(site):
    """由 site.json 算出期望值（交給探針的設定＋判斷用的數字）。"""
    ev = site["events"]
    by = {e["id"]: e for e in ev["list"]}
    months = site["months"]
    y0, m0 = int(site["start"][:4]), int(site["start"][5:7])
    mi = lambda ym: (int(ym[:4]) - y0) * 12 + int(ym[5:7]) - m0   # noqa: E731
    lines = {m["id"]: sum(1 for s in m["series"] if s.get("on", True)) for m in site["markets"]}
    off_row, off_key, on_key = None, None, None
    for m in site["markets"]:
        offs = [s for s in m["series"] if s.get("on") is False]
        ons = [s for s in m["series"] if s.get("on", True)]
        if offs and ons:
            off_row, off_key, on_key = m["id"], f"{m['id']}.{offs[0]['id']}", f"{m['id']}.{ons[0]['id']}"
            break
    # 被選事件：名次最前面、落在月份軸裡、有谷底日、有事件研究表的主要事件
    sel = next(by[i] for i in ev["orders"]["loss"] if by[i]["ok"] and site["start"] <= by[i]["date"][:7] <= site["end"] and by[i]["trough"]["date"])
    m = mi(sel["date"][:7])
    t, w = sel["trough"], sel["w60"]
    want = {"t-dd": f"{fix(t['dd_pct'])}%", "w-dd": f"{fix(w['dd_pct'])}%", "t-loss": f"{fix(t['loss_bn'] / 1000)} 兆美元", "w-loss": f"{fix(w['loss_bn'] / 1000)} 兆美元",
            "t-gdp": f"{fix(t['gdp_pct'])}%", "w-gdp": f"{fix(w['gdp_pct'])}%", "cap": f"{fix(sel['cap_pre_bn'] / 1000)} 兆美元"}
    if sel["tw"].get("ok"):
        yi = sel["tw"]["trough"]["loss_yi"]
        want["tw-t-dd"] = f"{fix(sel['tw']['trough']['dd_pct'])}%"
        want["tw-t-loss"] = f"{fix(yi / 10000)} 兆元" if abs(yi) >= 10000 else f"{fix(yi, 0)} 億元"
    foreign = next(r for r in site["tw"]["rows"] if r["id"] == "foreign")
    ann = foreign.get("annual") or []
    top = [e for e in ev["list"] if e["main"] and e["ok"] and e["rank"] and e["rank"] <= TOPN and site["start"] <= e["date"][:7] <= site["end"]]
    cfg = dict(lines=lines, offRow=off_row, offKey=off_key, onKey=on_key, sorts=list(SORTS), first=FIRST,
               sel=dict(id=sel["id"], i0=max(0, m - 12), i1=min(len(months) - 1, m + 24)))
    exp = dict(lines=lines, orders={k: ev["orders"][k] for k in SORTS}, n_main=ev["n_main"], limits=ev["limits"], sel=sel, want=want,
               gaps=foreign.get("gaps") or [], ann=len(ann), ann_q=sum(1 for a in ann if a["sign_uncertain"]), n_top=len(top),
               last=[months[-1], months[-2]], tw_rows=[r["id"] for r in site["tw"]["rows"]],
               tw_lines={r["id"]: (0 if r["kind"] == "bar" else len(r["series"])) for r in site["tw"]["rows"]},
               legend=[len(m["series"]) for m in site["markets"]], basis=site["basis_note"], has_table=sel["has_table"])
    return cfg, exp


def judge(res, exp, cfg, width):
    f = []
    if res.get("errs"):
        f.append(f"JS 錯誤：{res['errs'][:3]}")
    if res.get("notReady") is not None:
        return f + [f"分頁沒有畫出來：{res['notReady']!r}"]
    if res.get("timeouts"):
        f.append(f"等不到目標狀態：{res['timeouts']}")
    if res.get("tabHidden") is not False:
        f.append("分頁沒有顯示")
    if res.get("sections") != [True, True, True] or res.get("jump") != 3:
        f.append(f"三段或三顆跳段鈕沒有都畫出來：{res.get('sections')}、跳段鈕 {res.get('jump')}")
    # ① 四列與線數、圖例
    if res["lines0"] != exp["lines"]:
        f.append(f"① 每列的線數 {res['lines0']} ≠ 後端預設顯示 {exp['lines']}")
    if res["legend0"] != exp["legend"]:
        f.append(f"① 每列的圖例數 {res['legend0']} ≠ 序列數 {exp['legend']}")
    off_row = [k for k, v in res.get("lines1", {}).items() if v != exp["lines"].get(k)]
    if not res.get("lgOn") or len(off_row) != 1 or res["lines1"][off_row[0]] != exp["lines"][off_row[0]] + 1:
        f.append(f"點預設關閉的圖例後線數沒有多一條：{res.get('lines1')}")
    if not res.get("lgOff") or res.get("lines2") != exp["lines"] or res.get("pressed2") != ["true", "false"]:
        f.append(f"再關掉一條後線數／按鈕狀態不對：{res.get('lines2')}、{res.get('pressed2')}")
    if res.get("lines3") != exp["lines"]:
        f.append(f"圖例還原後線數不對：{res.get('lines3')}")
    # 幾何
    for cid, g in res["geo"].items():
        if g["rows"] != 4 or not g["aligned"]:
            f.append(f"[{cid}] 要四列而且對齊同一條時間軸：{g['rows']} 列、對齊 {g['aligned']}")
        if g["yearRows"] != 1 or len(g["years"]) < 4 or any(y % 5 for y in g["years"]) or g["yearsOverlap"]:
            f.append(f"[{cid}] 全期的年份刻度要只在最下面一列、5 年一格、不重疊：{g['years']}（{g['yearRows']} 列有年份、重疊 {g['yearsOverlap']}）")
        if g["markRanks"] != exp["n_top"] or g["markClash"] or g["marks"] < 5:
            f.append(f"[{cid}] 事件標記要涵蓋前 {exp['n_top']} 名而且彼此不重疊：{g['marks']} 個圖示、{g['markRanks']} 個名次、重疊 {g['markClash']} 對")
        if any(n != g["marks"] for n in g["markLines"]):
            f.append(f"[{cid}] 每個標記在每一列都要有一條線：{g['markLines']}（標記 {g['marks']}）")
    # 常駐文字
    lim = res["limits"]
    if [x["t"] for x in lim] != exp["limits"] or not all(x["ok"] for x in lim):
        f.append(f"常駐限制要逐句等於 JSON、而且不在 <details> 裡：畫面 {len(lim)} 句（JSON {len(exp['limits'])} 句）")
    if not res["basis"] or exp["basis"] not in res["basis"]["t"] or not res["basis"]["ok"]:
        f.append("① 卡片下方的口徑說明（basis_note）不見了或被收起來")
    # ② 表格
    o = exp["orders"]
    if res["order0"] != o["loss"][:FIRST]:
        f.append(f"② 預設順序不是 JSON 的名次（前 {FIRST} 個）：{res['order0'][:5]}…")
    if not res["bars0"]["per"] or res["bars0"]["keys"] != ["loss"] or res["bars0"]["first"] != "100%":
        f.append(f"② 每列要有一條影響市值的橫條（第一名＝100%）：{res['bars0']}")
    bar_key = {"loss": "loss", "gdp": "gdp", "loss60": "loss60", "date": "loss"}
    for k in SORTS:
        s = res["sorts"].get(k)
        if not s or s["order"] != o[k][:FIRST]:
            f.append(f"② 排序「{k}」的順序不等於 JSON：{(s or {}).get('order', [])[:5]}…")
        elif not s["bars"]["per"] or s["bars"]["keys"] != [bar_key[k]]:
            f.append(f"② 排序「{k}」時橫條應該畫 {bar_key[k]}：{s['bars']}")
        elif k != "date" and s["bars"]["first"] != "100%":
            f.append(f"② 排序「{k}」時第一列的橫條應該是 100%：{s['bars']['first']}")
    if res.get("orderAll") != o["loss"] or len(o["loss"]) != exp["n_main"] or res.get("orderBack") != FIRST:
        f.append(f"②「顯示全部」後應列出全部 {exp['n_main']} 個（照名次），再按一次回到 {FIRST} 個：{len(res.get('orderAll') or [])}、{res.get('orderBack')}")
    # 選事件
    sel, d = exp["sel"], res.get("detail") or {}
    if not res.get("picked") or d.get("id") != sel["id"] or d.get("inDetails") or d.get("rowOn") != [sel["id"]]:
        f.append(f"點一列後沒有展開這個事件的明細：{d.get('id')}、選取列 {d.get('rowOn')}")
    else:
        for k, v in exp["want"].items():
            if (d["f"] or {}).get(k) != v:
                f.append(f"明細的 {k} 是 {(d['f'] or {}).get(k)!r}，JSON 格式化後應為 {v!r}")
        if not d.get("go") or d.get("open") != exp["has_table"]:
            f.append(f"明細的按鈕不對（在時間軸上看 {d.get('go')}、打開研究表 {d.get('open')}，has_table={exp['has_table']}）")
    for tag, st in (("選取後", res.get("sel1")), ("在時間軸上看之後", res.get("sel2")), ("切回全期之後", res.get("sel3"))):
        for cid in ("markets", "tw"):
            s = (st or {}).get(cid) or {}
            if s.get("line") != sel["id"] or not s.get("inside") or s.get("markOn") != [sel["id"]] or not s.get("bands") or sel["name"] not in (s.get("note") or ""):
                f.append(f"{tag} [{cid}] 沒有被選事件的線／標記／底色／說明：{ {k: s.get(k) for k in ('line', 'inside', 'markOn', 'bands')} }")
    for cid in ("markets", "tw"):
        s = (res.get("sel2") or {}).get(cid) or {}
        if s.get("chip") != "event" or [s.get("i0"), s.get("i1")] != [cfg["sel"]["i0"], cfg["sel"]["i1"]]:
            f.append(f"「在時間軸上看」後 [{cid}] 的期間應是事件前 1 年～後 2 年：{s.get('chip')} {s.get('i0')}～{s.get('i1')}")
        g = (res.get("geoEvent") or {}).get(cid) or {}
        if not g.get("aligned") or g.get("markClash") or g.get("yearsOverlap"):
            f.append(f"事件期間 [{cid}] 的四列沒有對齊或標記／年份重疊：{g}")
        if ((res.get("sel3") or {}).get(cid) or {}).get("chip") != "all":
            f.append(f"切回全期失敗 [{cid}]")
    # ③ 台股
    tw = res["tw"]
    if tw["rows"] != exp["tw_rows"] or tw["bars"] != 1 or tw["lines"] != exp["tw_lines"]:
        f.append(f"③ 要四列（外資是長條）：{tw['rows']}、長條 {tw['bars']}、線 {tw['lines']}")
    if len(tw["gaps"]) != len(exp["gaps"]) or [g["why"] for g in exp["gaps"]] != tw["gaps"] or not tw["gapText"] or not all(tw["gapText"]):
        f.append(f"③ 外資的空白區塊要有 {len(exp['gaps'])} 塊、每塊帶原因、圖上至少寫一句：{len(tw['gaps'])} 塊、圖上文字 {tw['gapText']}")
    if width >= 1000 and not any("尚未開放" in t for t in tw["gapText"]):
        f.append(f"③ 1990 年那一塊要寫「尚未開放」：{tw['gapText']}")
    if len(tw["why"]) != len(exp["gaps"]) or not all(x["ok"] and g["why"] in x["t"] for x, g in zip(tw["why"], exp["gaps"])):
        f.append("③ 圖下方常駐的空白原因不完整或被收起來")
    if tw["est"] != exp["ann"] or tw["estQ"] != exp["ann_q"] or tw["ann"] != exp["ann"] or tw["annQ"] != exp["ann_q"] or tw["annWhy"] != exp["ann_q"]:
        f.append(f"③ 年度估計：時間軸 {tw['est']} 根（不確定 {tw['estQ']}）、小圖 {tw['ann']} 列（不確定 {tw['annQ']}、原因 {tw['annWhy']}），JSON 是 {exp['ann']} 年、不確定 {exp['ann_q']} 年")
    if exp["ann"] and ("不是官方金額" not in tw["legend"] or "年度估計" not in tw["legend"] or "不是官方金額" not in tw["annHead"]):
        f.append("③ 圖例與小圖標題要寫明「年度估計…不是官方金額」")
    if not tw["link"]:
        f.append("③ 沒有連到「台股」分頁的按鈕")
    # 互動
    for cid, hv in res["hover"].items():
        shown = hv["info"] if width < 560 else hv["tip"]
        if not shown or not any(ch.isdigit() for ch in shown) or not hv["cross"] or not hv["dots"]:
            f.append(f"[{cid}] 滑過圖沒有出現數字（{'圖下方固定那一塊' if width < 560 else '提示框'}）或十字線：{ {k: (v if not isinstance(v, str) else v[:30]) for k, v in hv.items()} }")
    if res["keys"] != exp["last"]:
        f.append(f"鍵盤 End、← 應該依序停在 {exp['last']}：{res['keys']}")
    # 整頁
    a = res.get("audit") or {}
    if a.get("badText"):
        f.append(f"畫面或 SVG 屬性有字面 null／undefined／NaN：{a['badText']}")
    if a.get("sw", 0) > a.get("cw", 0) + 1:
        f.append(f"整頁有橫向捲動（scrollWidth {a.get('sw')} > {a.get('cw')}）")
    if a.get("wide"):
        f.append(f"有元素超出視窗右邊：{a['wide']}")
    if a.get("low"):
        f.append(f"對比不足（< {MIN_TEXT}）：{a['low']}")
    if a.get("texts", 0) < 200:
        f.append(f"量到的文字太少（{a.get('texts')}），對比檢查可能沒有跑")
    return f



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium")
        return 2
    local, pub, sitef = root / "dashboard.html", root / "docs" / "index.html", root / "data" / "longview" / "site.json"
    if not local.exists() or not pub.exists():
        print("SKIP：沒有建好的 dashboard.html 或 docs/index.html")
        return 2
    if not sitef.exists():
        print("SKIP：沒有 data/longview/site.json（先 python3 -m gfd.longview --build）")
        return 2
    cfg, exp = expect(json.loads(sitef.read_text(encoding="utf-8")))
    probe = PROBE.replace("__CFG__", json.dumps(cfg, ensure_ascii=False)).replace("__MIN__", str(MIN_TEXT))
    print(f"期望（由 site.json 算）：① 線數 {exp['lines']}；② 主要事件 {exp['n_main']} 個、被選事件 {exp['sel']['id']}（{exp['want']['t-dd']}、{exp['want']['t-loss']}）；"
          f"③ 空白 {len(exp['gaps'])} 塊、年度估計 {exp['ann']} 年（正負號不確定 {exp['ann_q']}）")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_long_"))
    srv = None
    results, nudges = [], []
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(T._Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src_local, src_pub = local.read_text(encoding="utf-8"), pub.read_text(encoding="utf-8")
        jobs = []
        for mode in ("file", "http"):
            for theme in T.THEMES:
                if mode == "file":
                    page = tmp / f"long_local_{theme}.html"
                    page.write_text(T.inject(src_local, theme, probe), encoding="utf-8")
                    url = page.as_uri()
                else:
                    page = site / f"probe_long_{theme}.html"
                    page.write_text(T.inject(src_pub, theme, probe), encoding="utf-8")
                    url = f"http://127.0.0.1:{port}/{page.name}"
                for w in T.WIDTHS:
                    jobs.append((mode, theme, w, url))
        with cf.ThreadPoolExecutor(max_workers=a.jobs) as ex:
            futs = {ex.submit(T.run_chrome, chrome, url, w, tmp / f"prof_{mode}_{theme}_{w}"): (mode, theme, w) for mode, theme, w, url in jobs}
            for fu in cf.as_completed(futs):
                mode, theme, w = futs[fu]
                res, err = fu.result()
                name = f"long {mode} {w}px {theme}"
                if res is None:
                    results.append((name, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                    print(f"  FAIL {name}：沒有結果")
                    continue
                try:
                    f = judge(res, exp, cfg, w)
                except (KeyError, TypeError, StopIteration) as e:
                    f = [f"探針結果不完整（{type(e).__name__}: {e}）；JS 錯誤：{res.get('errs')}；逾時：{res.get('timeouts')}"]
                au = res.get("audit") or {}
                if theme == "dark" and au.get("bodyL", 0) > 0.2:
                    f.append("暗色主題沒有生效")
                if theme == "light" and au.get("bodyL", 1) < 0.5:
                    f.append("亮色主題沒有生效")
                results.append((name, f))
                if res.get("nudges"):
                    nudges.append((name, res["nudges"]))
                geo = (res.get("geo") or {}).get("markets") or {}
                print(("  PASS " if not f else "  FAIL ") + f"{name}：標記 {geo.get('marks')} 個（{geo.get('markRanks')} 名）｜年份 {len(geo.get('years') or [])} 格｜"
                      f"最低對比 {au.get('minC', 0):.2f}（{au.get('texts')} 處）｜頁寬 {au.get('sw')}／{au.get('cw')}"
                      + (f"｜補畫 {res['nudges']} 次" if res.get("nudges") else "") + ("" if not f else "  ← " + "；".join(f)))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    if nudges:
        print(f"注意：{len(nudges)} 格、共 {sum(n for _, n in nudges)} 次是等不到畫面、由測試直接呼叫 _render() 補畫的（無頭虛擬時間偶發；常常出現就要查頁面）：{sorted(nudges)}")
    else:
        print("補畫 0 次")
    bad = [n for n, f in results if f]
    if bad:
        print(f"LONGVIEW TAB WEB TEST FAILED（{len(bad)}／{len(results)}）：{sorted(bad)}")
        return 1
    print(f"LONGVIEW TAB WEB TEST PASSED（{len(results)} 項：file／http × 390／1280 × 亮／暗）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
