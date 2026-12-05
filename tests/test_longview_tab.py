#!/usr/bin/env python3
"""網頁測試：「時間軸」分頁（web/js/21-longview.js；資料 data/longview/site.json，延後載入鍵 longview）。
在 file／http 兩種模式、390／1280 寬、亮／暗色下檢查（期望值都由這支測試自己從 site.json 算）：
  1. 三張卡都畫出來（① 四大市場、② 重大事件、③ 台股）；兩張時間軸各四列、同一張圖的四列對齊同一條時間軸；
     全期的年份刻度是 5 的倍數而且彼此不重疊；
  2. 圖上的標記＝蒸發市值前 15 名的段（高點在月份軸上的那些）：一個不多、一個不少，圓圈在高點那個月、數字是名次，彼此不重疊，
     每個標記在每一列都有一條線；沒有選任何東西時圖上沒有被選的線、底色、事件虛線；
  3. ① 每列的線數＝後端預設顯示的條數；點圖例會增減（打開一條預設關閉的、關掉一條預設顯示的，再還原）；
  4. ② 主表一列一段、預設就列出全部：預設順序＝名次；四種排序的順序＝JSON 的清單、長條跟著排序鍵換（依日期排時畫在蒸發市值欄）；
     每一列的期間、段名、段內事件小字、跌幅、蒸發市值、占 GDP、多久跌到谷底／收回、「前一段回升途中」「進行中」「還沒命名」的標示、週次都等於 JSON 算出來的；
  5. 點一段：明細的高點／谷底／收回日與收盤、高點全球市值、蒸發市值、台股同期、四大市場同期＝JSON 格式化後的值；段內事件表逐列（日期、事件、類別、
     事件前已跌或「高點之前」、事件後到谷底再跌）；外部估計筆數；①③ 兩張圖都出現被選的標記、直線與「高點 → 谷底」的底色（位置對得上）；
     點開一個段內事件：事件明細（60 日內、到谷底…）的數字、「打開研究表」鈕、兩張圖上的事件虛線（位置對得上）；
     「在時間軸上看」把兩張圖切到高點前 1 年～谷底後 2 年；
  6. 第二張表（不在任何一段裡的事件）：預設收起來、摘要與說明逐字等於規格的白話（事件日不在任何一段的「高點前 30 天～谷底」之內；不可以再說「全球股市跌不到 10%」，
     30 與 10 取自 params）、依日期新到舊、六欄（多一欄「當時離高點」，每列對 JSON 的 gap_pct，寫成 −x.xx%、剛好在高點寫 0.00%）而且沒有美元金額欄、兩個 % 欄等於 JSON；
     點開一個事件會展開明細（開頭一句逐字比，離高點 0 與離高點最遠的各看一個）、圖上出現虛線、「在時間軸上看」切到事件前 1 年～後 2 年；
  7. 進行中的段、1990 年以前的段、沒有段內事件的段點開後各自的說明；收起後圖上的標示全部消失；
  8. 常駐文字（限制逐句、「段名是人工命名…」與規則摘要）不在任何 <details> 裡；滑過圖有數字（桌機＝提示框、手機＝圖下方固定那一塊）；鍵盤左右鍵會動；
  9. ③ 外資那一列：月資料是長條、空白區塊有原因文字、年度估計與正負號不確定的標示；
 10. 沒有 JS 錯誤、畫面與 SVG 屬性沒有字面 null／undefined／NaN、整頁沒有橫向捲動、表格容器本身也不用橫捲（390 寬時主表與事件表是小卡）、文字對比 ≥ 4.5；
 11. 第一輪驗收後的前端修正（2026-12-05，規格 W2）：每週那一句沒有開始日時不提設定檔；進行中的警告寫「名次與名稱」；段內事件表下面有「兩個百分比基準不同」一行；
     ① 副標解釋圓圈上的「+」；基準月和多數線不同的線（美元兌歐元）的圖例與提示框寫出自己的基準月（讀 base_month）；資料不見時的訊息不帶指令；
     「來源與資料品質」的對帳用序列中文名並接上後端的 note、不出現欄位路徑／內部代碼／檔名；③ 年度估計用後端的白話句、推導細節收進點開處；
     ③ 滑過 2004-01～03 這種沒有任何資料的月份寫「沒有資料（月資料從 … 起，年度估計到 … 年）」（月份邊界由資料決定）；
     四顆期間鈕在 390 寬時都完整在卡片與視窗內（換行、不被切掉）；選取線與事件虛線不蓋住各列標題與圖例（標題有不透明底色、疊在線上面）；
     鍵盤：Enter／空白鍵按排序鈕、期間鈕後焦點留在同一顆，用鍵盤選圓圈後焦點留在那個圓圈，按「取消選取」後焦點移到原本被選的那一列。
等待一律等「畫面屬於目標狀態」；停滯超過 1.2 秒就直接呼叫圖的 _render()（無頭虛擬時間下 requestAnimationFrame 偶爾不觸發），並印出補畫次數。
只用標準庫＋一個無頭 Chromium；找瀏覽器與注入方式沿用 tests/test_news_tab.py，探針是這支自己的。

用法：python3 tests/test_longview_tab.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面／沒有 site.json（沒有測）。
"""
import argparse
import calendar
import concurrent.futures as cf
import functools
import http.server
import json
import pathlib
import re
import shutil
import sys
import tempfile
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

ROOT = T.ROOT
MIN_TEXT = 4.5
TOPN, EVN = 15, 3             # 和 21-longview.js 的 LNG_TOPN／LNG_EVN 相同
SORTS = ("loss", "gdp", "dd", "date")
BAR_KEY = {"loss": "loss", "gdp": "gdp", "dd": "dd", "date": "loss"}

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
  function txt(el) { return el ? el.textContent : null; }
  /* 畫面上看不看得到（收起來的 <details> 裡的東西仍然有版面方塊，要用 checkVisibility 才分得出來） */
  function vis(el) { return !!el && el.getClientRects().length > 0 && (typeof el.checkVisibility !== "function" || el.checkVisibility({ contentVisibilityAuto: true, visibilityProperty: true })); }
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
  function epRows() { return $$("#tab-long table.lng-ep > tbody > tr.lng-ep-r"); }
  function order() { return epRows().map(function (r) { return r.getAttribute("data-id"); }); }
  function bars() {
    var rows = epRows();
    var ks = {}, per = rows.map(function (r) { var b = r.querySelectorAll(".lng-bar"); if (b.length === 1) ks[b[0].getAttribute("data-k")] = 1; return b.length; });
    var first = rows[0] && rows[0].querySelector(".lng-bar i");
    return { per: per.length > 0 && per.every(function (n) { return n === 1; }), keys: Object.keys(ks), first: first ? first.style.width : null,
      widths: rows.map(function (r) { var i = r.querySelector(".lng-bar i"); return i ? parseFloat(i.style.width) : null; }) };
  }
  function rowData() {       // 主表每一列畫面上的字
    return epRows().map(function (r) {
      var f = {}; $$("[data-f]", r).forEach(function (e) { f[e.getAttribute("data-f")] = e.textContent; });
      return { id: r.getAttribute("data-id"), rank: txt($(".lng-c-rk b", r)), name: txt($(".lng-c-ev .rowbtn", r)), evn: txt($(".lng-evn", r)), f: f,
        nest: !!$(".lng-nest", r), open: !!$(".lng-open-pill", r), auto: !!$(".lng-auto", r),
        wk: $$(".lng-c-rk .lng-wk, .lng-c-rk .pill", r).map(function (e) { return e.textContent; }).join("|"), ext: txt($(".lng-c-ext", r)) };
    });
  }
  function evtRows(tbl) {    // 事件表（段內事件／其他事件）每一列
    return $$(":scope > tbody > tr.lng-evt-r", tbl).map(function (r) {
      var f = {}; $$(":scope > td[data-f]", r).forEach(function (e) { f[e.getAttribute("data-f")] = e.textContent; });
      return { id: r.getAttribute("data-id"), date: ($(".lng-e-dt", r).firstChild || {}).textContent, name: txt($(".lng-e-nm .rowbtn", r)), cat: txt($(".lng-e-cat", r)), f: f };
    });
  }
  function overlap(boxes, pad) {     // 一維區間（同一排）有沒有重疊
    boxes = boxes.slice().sort(function (a, b) { return a.l - b.l; });
    for (var i = 1; i < boxes.length; i++) if (boxes[i].l < boxes[i - 1].r + pad) return true;
    return false;
  }
  /* 圖上的 x（SVG 座標）→ 月份軸上的位置（可以有小數）；用那張圖第一列的滑鼠感應區（＝繪圖區）反推 */
  function tOf(p, x) {
    var hit = $("rect.hit", p), hx = Number(hit.getAttribute("x")), hw = Number(hit.getAttribute("width"));
    var i0 = Number(p.dataset.i0), i1 = Number(p.dataset.i1);
    return i0 + (x - hx) / hw * (i1 - i0 + 1);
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
    g.mk = $$(".lng-lane .lng-mk", p).map(function (m) {
      return { id: m.getAttribute("data-id"), ids: (m.getAttribute("data-ids") || "").split(" ").filter(Boolean), t: tOf(p, Number(m.querySelector("circle").getAttribute("cx"))),
        text: m.querySelector("text").textContent, on: m.classList.contains("lng-mk-on"), label: m.getAttribute("aria-label") || "" };
    });
    g.markLines = $$(".lng-row", p).map(function (r) { return r.querySelectorAll("line.lng-mk-line").length; });
    g.i0 = Number(p.dataset.i0); g.i1 = Number(p.dataset.i1);
    return g;
  }
  function selState() {
    var o = {};
    ["markets", "tw"].forEach(function (id) {
      var p = plot(id), ln = $(".lng-sel-line", p), el = $(".lng-ev-line", p), wrap = $(".lng-rows", p);
      var inside = false, scale = 1, wl = 0;
      if (wrap) { var b = wrap.getBoundingClientRect(), vb = ($("svg.lng-svg", p).getAttribute("viewBox") || "0 0 1 1").split(" "); scale = Number(vb[2]) / (b.width || 1); wl = b.left; }
      if (ln && wrap) { var a = ln.getBoundingClientRect(); inside = a.left >= b.left && a.left <= b.right && a.height > 100; }
      var bands = $$("rect.lng-sel-band", p);
      o[id] = { line: ln ? ln.getAttribute("data-id") : null, inside: inside, lineT: ln ? tOf(p, (ln.getBoundingClientRect().left + 1 - wl) * scale) : null,
        markOn: $$(".lng-lane .lng-mk-on", p).map(function (m) { return m.getAttribute("data-id"); }),
        bands: bands.length,
        bandT: bands.length ? [tOf(p, Number(bands[0].getAttribute("x"))), tOf(p, Number(bands[0].getAttribute("x")) + Number(bands[0].getAttribute("width")))] : null,
        bandW: bands.length ? Number(bands[0].getAttribute("width")) : null,
        ppm: (function () { var hit = $("rect.hit", p); return Number(hit.getAttribute("width")) / (Number(p.dataset.i1) - Number(p.dataset.i0) + 1); })(),
        bandSame: bands.every(function (r) { return r.getAttribute("x") === bands[0].getAttribute("x") && r.getAttribute("width") === bands[0].getAttribute("width"); }),
        evLine: el ? el.getAttribute("data-id") : null, evT: el ? tOf(p, (el.getBoundingClientRect().left + 1 - wl) * scale) : null,
        evTall: el ? el.getBoundingClientRect().height > 100 : false,
        i0: Number(p.dataset.i0), i1: Number(p.dataset.i1),
        note: (function () { var n = p.parentElement.querySelector(".lng-selnote"); return n && !n.hidden ? n.textContent : null; })(),
        chip: (function () { var c = $('.lng-range .chip[aria-pressed="true"]', p.closest(".card")); return c ? c.getAttribute("data-r") : null; })(),
        chipEv: (function () { var c = $('.lng-range .chip[data-r="event"]', p.closest(".card")); return c ? { text: c.textContent, off: c.disabled } : null; })() };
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
    var p = plot(id), wrap = $(".lng-rows", p);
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
    var ad = $("#lng-tw .lng-ann-detail");
    o.annDetail = ad ? { t: ad.textContent, inDetails: !!ad.closest("details"), first: ad.previousElementSibling === null } : null;
    o.annMethod = $$("#lng-tw .lng-ann-box details.more .lng-notes li").length;
    o.annNoteCount = CFG.annNote ? (($("#lng-tw") || {}).textContent || "").split(CFG.annNote).length - 1 : -1;
    o.annSummaries = $$("#lng-tw .lng-ann-box > details.more > summary").map(txt);
    o.link = !!$("#lng-tw .lng-link button");
    return o;
  }
  function always(sel) {   // 常駐文字：畫面上看得到、不在任何 <details> 裡
    return $$(sel).map(function (el) { return { t: el.textContent, ok: !el.closest("details") && vis(el) }; });
  }
  function layout() {      // 橫向捲動：整頁、超出右緣的元素、表格容器自己要不要橫捲；主表是不是小卡
    var t = tab(), a = { wide: [], scroll: [] };
    a.sw = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth); a.cw = document.documentElement.clientWidth;
    $$("*", t).forEach(function (el) {
      var b = el.getBoundingClientRect();
      if (!b.width || b.right <= window.innerWidth + 1) return;
      for (var e = el.parentElement; e && e !== document.body; e = e.parentElement) { var ov = getComputedStyle(e).overflowX; if (ov === "auto" || ov === "scroll" || ov === "hidden") return; }
      if (a.wide.length < 6) a.wide.push(el.tagName + "." + (el.getAttribute("class") || "") + " right=" + Math.round(b.right));
    });
    $$("#lng-events .lng-ep-host, #lng-events .tbl-wrap", t).forEach(function (el) {
      if (!vis(el)) return;
      if (el.scrollWidth > el.clientWidth + 1 && a.scroll.length < 6) a.scroll.push((el.firstElementChild.getAttribute("class") || el.className) + " " + el.scrollWidth + ">" + el.clientWidth);
    });
    // 小卡裡的格子不可以互相蓋住（全站的「第一欄固定在左邊」規則沒蓋掉時，第一格會蓋住旁邊的字）
    a.cover = [];
    $$("#tab-long tr.lng-ep-r, #tab-long tr.lng-evt-r, #tab-long table.lng-pts > tbody > tr", t).filter(vis).forEach(function (tr) {
      var bs = $$(":scope > td", tr).filter(vis).map(function (td) { return td.getBoundingClientRect(); });
      for (var i = 0; i < bs.length; i++) for (var j = i + 1; j < bs.length; j++) {
        var ox = Math.min(bs[i].right, bs[j].right) - Math.max(bs[i].left, bs[j].left), oy = Math.min(bs[i].bottom, bs[j].bottom) - Math.max(bs[i].top, bs[j].top);
        if (ox > 1.5 && oy > 1.5 && a.cover.length < 4) a.cover.push((tr.getAttribute("data-id") || tr.textContent.slice(0, 6)) + " 第 " + (i + 1) + "、" + (j + 1) + " 格");
      }
    });
    // 標籤（進行中、已討論、本週…）不可以跑出自己那一格
    a.spill = [];
    $$("#tab-long tr.lng-ep-r > td .pill, #tab-long tr.lng-ep-r > td .tag, #tab-long tr.lng-ep-r > td .lng-wk", t).filter(vis).forEach(function (el) {
      var b = el.getBoundingClientRect(), c = el.closest("td").getBoundingClientRect();
      if ((b.left < c.left - 1 || b.right > c.right + 1) && a.spill.length < 4) a.spill.push(el.textContent + "（" + el.closest("tr").getAttribute("data-id") + "）");
    });
    // 其他事件表的小卡：「當時離高點」與另外兩個數字要排在同一排、一樣寬、都在小卡裡（少了 3 欄的排法，第 3 格會被擠成另一種寬度）
    a.otCells = [];
    $$("#tab-long table.lng-ot tr.lng-evt-r").filter(vis).filter(function (tr) { return getComputedStyle(tr).display === "grid"; }).forEach(function (tr) {
      var tb = tr.getBoundingClientRect(), cs = $$(":scope > td.lng-e-v", tr).map(function (td) { return td.getBoundingClientRect(); });
      if (cs.length !== 3 || cs.some(function (b) { return Math.abs(b.top - cs[0].top) > 1.5 || Math.abs(b.width - cs[0].width) > 2 || b.right > tb.right + 1 || b.left < tb.left - 1; })) {
        if (a.otCells.length < 3) a.otCells.push(tr.getAttribute("data-id") + "：" + cs.length + " 格、top " + cs.map(function (b) { return Math.round(b.top); }).join("/") + "、right " + cs.map(function (b) { return Math.round(b.right); }).join("/") + "（小卡右緣 " + Math.round(tb.right) + "）");
      }
      a.otN = (a.otN || 0) + 1;
    });
    var r = epRows()[0], th = $("#tab-long table.lng-ep > thead");
    a.rowDisplay = r ? getComputedStyle(r).display : null; a.headDisplay = th ? getComputedStyle(th).display : null;
    var er = $$("#tab-long table.lng-evt > tbody > tr.lng-evt-r").filter(vis)[0];
    a.evtDisplay = er ? getComputedStyle(er).display : null;
    return a;
  }
  function audit() {       // 字面 null／undefined／NaN、對比，加上 layout()
    var t = tab(), a = layout(); a.low = []; a.minC = 99;
    var bad = (t.textContent.match(/\b(null|undefined|NaN)\b/g) || []);
    $$("svg *", t).forEach(function (el) {
      for (var i = 0; i < el.attributes.length; i++) { var v = el.attributes[i].value; if (/NaN|undefined|null/.test(v) && bad.length < 6) bad.push(el.tagName + "@" + el.attributes[i].name + "=" + v.slice(0, 30)); }
    });
    $$("[style]", t).forEach(function (el) { var v = el.getAttribute("style"); if (/NaN|undefined|null/.test(v) && bad.length < 6) bad.push(el.tagName + "@style=" + v.slice(0, 40)); });
    a.badText = bad.slice(0, 6);
    var seen = 0;
    $$("svg text, h2, h3, h4, h5, p, li, td, th, span, b, button, q, a, summary, .lng-row-t, .lng-info-t, .lng-info-h, .st-l, .st-v, .st-s", t).forEach(function (el) {
      if (!vis(el)) return;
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
  function chipGeo() {    // 期間鈕：四顆都要完整在視窗、卡片與工具列裡（390 寬時不能被切掉）
    var o = {};
    [["markets", "#lng-markets"], ["tw", "#lng-tw"]].forEach(function (c) {
      var card = $(c[1]), cr = card.getBoundingClientRect(), tools = $(".tools", card), tr = tools.getBoundingClientRect();
      o[c[0]] = { vw: window.innerWidth, card: [cr.left, cr.right], tools: [tr.left, tr.right], clip: tools.scrollWidth > tools.clientWidth + 1,
        chips: $$(".lng-range .chip", card).map(function (b) { var r = b.getBoundingClientRect(); return { r: b.getAttribute("data-r"), l: r.left, rt: r.right, text: b.textContent }; }) };
    });
    return o;
  }
  function lineOver() {    // 選取線、事件虛線不可以蓋在列標題與圖例上：標題要有不透明底色、而且疊在線的上面
    var o = { n: 0, bad: [], opaque: true }, y0 = window.scrollY;
    ["markets", "tw"].forEach(function (id) {
      var p = plot(id);
      $$(".lng-sel-line, .lng-ev-line", p).forEach(function (ln) {
        var pe = ln.style.pointerEvents; ln.style.pointerEvents = "auto";      // 讓線也能被 elementsFromPoint 找到，才分得出誰在上面
        $$(".lng-row-h", p).forEach(function (hd) {
          hd.scrollIntoView({ block: "center", behavior: "instant" });          // elementsFromPoint 只認視窗裡的點
          var b = ln.getBoundingClientRect(), x = b.left + b.width / 2, r = hd.getBoundingClientRect(), y = r.top + r.height / 2;
          if (!r.height || x < r.left || x > r.right || y < b.top || y > b.bottom) return;
          o.n++;
          var stack = document.elementsFromPoint(x, y), il = stack.indexOf(ln), ih = stack.indexOf(hd);
          if (ih < 0 || (il >= 0 && il < ih)) o.bad.push(id + "：" + ln.className + " 在「" + (hd.textContent || "").slice(0, 12) + "」上面");
          var bg = lum(getComputedStyle(hd).backgroundColor);
          if (!bg || bg.a < 0.99) o.opaque = false;
        });
        ln.style.pointerEvents = pe;
      });
    });
    window.scrollTo({ top: y0, behavior: "instant" });
    return o;
  }
  function actDesc() {     // 目前的鍵盤焦點
    var a = document.activeElement; if (!a || a === document.body) return null;
    var tr = a.closest("tr[data-id]");
    return { tag: a.tagName.toLowerCase(), cls: a.getAttribute("class") || "", id: a.getAttribute("data-id"), r: a.getAttribute("data-r"), s: a.getAttribute("data-s"),
      ids: a.getAttribute("data-ids"), pressed: a.getAttribute("aria-pressed"), conn: a.isConnected, row: tr ? tr.getAttribute("data-id") : null,
      where: a.closest("#lng-markets") ? "markets" : a.closest("#lng-tw") ? "tw" : a.closest("#lng-events") ? "events" : "other", others: !!a.closest(".lng-others"), text: (a.textContent || "").trim().slice(0, 20) };
  }
  /* 鍵盤的 Enter／空白鍵：按鈕＝先聚焦再 click（瀏覽器對按鈕的預設動作）；圓圈是 role=button 的 <g>，自己聽 keydown */
  function press(el, key) {
    el.focus();
    if (el.tagName === "BUTTON") el.click(); else el.dispatchEvent(new KeyboardEvent("keydown", { key: key, bubbles: true, cancelable: true }));
  }
  function plain(html) { var d = document.createElement("div"); d.innerHTML = html; return d.textContent; }
  function click(sel, root) { var el = $(sel, root); if (el) el.click(); return !!el; }
  function epd() { return $("#tab-long .lng-epd"); }
  function evd() { return $("#tab-long .lng-evd"); }
  function fields(root, attr) { var f = {}; if (root) $$("[" + attr + "]", root).forEach(function (e) { if (!(e.getAttribute(attr) in f)) f[e.getAttribute(attr)] = e.textContent; }); return f; }
  function epDetail() {    // 一段的明細（不含裡面點開的事件明細）
    var d = epd(); if (!d) return null;
    return { id: d.getAttribute("data-id"), p: fields(d, "data-p"), inDetails: !!d.closest("details"), head: txt($(".lng-d-h", d)),
      go: !!$(":scope > .lng-d-act .lng-go", d), na: txt($(":scope > .lng-d-act .lng-d-na", d)), openWarn: !!$(":scope > .lng-open-warn", d), warnText: txt($(":scope > .lng-open-warn", d)),
      pct: txt($(":scope > .lng-pctnote", d)), nestNote: txt($(":scope > .lng-nest-note", d)),
      moves: (function () { var o = {}; $$(":scope > .lng-two .lng-move", d).forEach(function (m) { o[m.getAttribute("data-m")] = txt($("b", m)); }); return o; })(),
      events: (function () { var t = $("table.lng-in", d); return t ? evtRows(t) : null; })(), noev: txt($(":scope > .lng-noev", d)),
      ext: $$(":scope > ul.lng-ext > li", d).length, extEv: $$(":scope > ul.lng-ext > li", d).filter(function (li) { return /原本是「/.test(li.textContent); }).length,
      calc: $$(":scope > ul.lng-calc > li", d).length, rowOn: $$("#tab-long tr.lng-ep-r.lng-on").map(function (r) { return r.getAttribute("data-id"); }) };
  }
  function evDetail() {    // 點開的事件明細
    var d = evd(); if (!d) return null;
    return { id: d.getAttribute("data-id"), f: fields(d, "data-f"), open: !!$(".lng-open", d), goEv: !!$(".lng-go-ev", d), lead: txt($(".lng-evd-lead", d)),
      rules: $$("details.more .lng-notes li", d).length, inEp: !!d.closest(".lng-epd"), inOthers: !!d.closest(".lng-others"), count: $$("#tab-long .lng-evd").length,
      rowOn: $$("#tab-long tr.lng-evt-r.lng-on").map(function (r) { return r.getAttribute("data-id"); }) };
  }
  function selectEp(id, name, cb) {      // 點主表的一列，等到那一段的明細出現
    click('#tab-long tr.lng-ep-r[data-id="' + id + '"] .rowbtn');
    waitFor(name, function () { var d = epd(); return d && d.getAttribute("data-id") === id; }, cb);
  }
  var steps = [
    function (next) {   // 0. 基本：三張卡、列數、線數、幾何、常駐文字、主表、第二張表
      var t = tab();
      out.tabHidden = t ? t.hidden : null;
      out.sections = ["lng-markets", "lng-events", "lng-tw"].map(function (id) { return !!document.getElementById(id); });
      out.jump = $$("#tab-long .lng-jump .chip").length;
      out.lines0 = lineCounts("markets");
      out.legend0 = rowsOf("markets").map(function (r) { return r.querySelectorAll(".lng-lg .lg").length; });
      out.geo = { markets: geometry("markets"), tw: geometry("tw") };
      out.sel0 = selState();
      out.limits = always("#lng-events .lng-limits li");
      out.rule = always("#lng-events .lng-rule");
      out.sched = always("#lng-events .lng-sched");
      out.basis = (function () { var b = $("#lng-markets .lng-basis"); return b ? { t: b.textContent, ok: !b.closest("details") && b.getClientRects().length > 0 } : null; })();
      out.order0 = order(); out.bars0 = bars(); out.rows0 = rowData();
      out.moreBtn = !!$("#lng-events .lng-all");
      out.sortChips = $$("#lng-events .lng-sort .chip").map(function (c) { return c.getAttribute("data-s"); });
      out.title = txt($("#lng-events .card-h h3"));
      var ob = $("#lng-events details.lng-others");
      out.c1sub = txt($("#lng-markets .card-sub"));
      out.empty = (function () {    // 資料不見時的訊息（拿一個沒掛在頁面上的容器畫畫看，不影響畫面）
        var saved = GFD.longview, d = document.createElement("div");
        GFD.longview = {};
        try { TABS.long(d); } finally { GFD.longview = saved; }
        return d.textContent;
      })();
      out.chipGeo0 = chipGeo();
      out.fx = (function () {
        var o = { legend: {} };
        $$('.lng-row[data-row="fx"] .lng-lg .lg', plot("markets")).forEach(function (b) { o.legend[b.getAttribute("data-k")] = b.textContent; });
        return o;
      })();
      out.src = (function () {
        var d = $$("#tab-long details.more").filter(function (x) { return x.querySelector("table.lng-src"); })[0];
        if (!d) return null;
        return { text: d.textContent, recon: txt($(".lng-recon", d)), noted: $$(".lng-recon-n", d).map(function (li) { return { s: li.getAttribute("data-s"), t: li.textContent }; }),
          warns: $$("ul.lng-notes > li", d).length, closed: !d.open };
      })();
      out.twTips = (function () {
        var p = plot("tw"), o = { none: [], ann: null, first: null, closed: null };
        o.none = CFG.tip.none.map(function (i) { return plain(p._at(i)); });
        if (CFG.tip.ann != null) o.ann = plain(p._at(CFG.tip.ann));
        if (CFG.tip.first != null) o.first = plain(p._at(CFG.tip.first));
        if (CFG.tip.closed != null) o.closed = plain(p._at(CFG.tip.closed));
        return o;
      })();
      out.others = ob ? { open: ob.open, why: txt($(".lng-oth-why", ob)), cols: txt($(".lng-oth-cols", ob)), summary: txt($(":scope > summary", ob)), after: !!(ob.compareDocumentPosition($("#tab-long .lng-ep-host")) & Node.DOCUMENT_POSITION_PRECEDING),
        heads: $$("table.lng-ot > thead th", ob).map(function (th) { return th.textContent; }), rows: evtRows($("table.lng-ot", ob)),
        visible: $$("table.lng-ot tr.lng-evt-r", ob).filter(vis).length } : null;
      out.rulesBox = (function () { var d = $$("#lng-events > div > details.more").filter(function (x) { return !x.classList.contains("lng-others"); })[0]; return d ? { open: d.open, n: d.querySelectorAll("li").length } : null; })();
      out.tw = tw();
      out.hover = { markets: hover("markets"), tw: hover("tw") };
      out.keys = keys("markets");
      out.layout0 = layout();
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
    function (next) {   // 3. 排序切換（最後切回預設）
      out.sorts = {};
      var ks = CFG.sorts.slice(1).concat([CFG.sorts[0]]), i = 0;
      (function one() {
        if (i >= ks.length) return next();
        var k = ks[i++];
        click('#lng-events .lng-sort .chip[data-s="' + k + '"]');
        waitFor("sort-" + k, function () { var t = $("#tab-long table.lng-ep"); return t && t.getAttribute("data-sort") === k; }, function () { out.sorts[k] = { order: order(), bars: bars() }; one(); });
      })();
    },
    function (next) {   // 4. 選一段：明細、段內事件、①③ 的被選標記與底色
      selectEp(CFG.sel.id, "select", function () {
        waitFor("select-chart", function () { var s = selState(); return s.markets.line === CFG.sel.id && s.tw.line === CFG.sel.id; }, function () {
          out.detail = epDetail(); out.sel1 = selState(); out.ev0 = evDetail();
          out.geoSel = { markets: geometry("markets"), tw: geometry("tw") };
          next();
        });
      });
    },
    function (next) {   // 5. 點開一個段內事件：事件明細、圖上的虛線；這時候做整頁檢查（段的明細與事件明細都開著）
      if (!CFG.ev) return next();
      out.evPicked = click('#tab-long .lng-epd tr.lng-evt-r[data-id="' + CFG.ev + '"] .rowbtn');
      waitFor("event-open", function () { var d = evd(), s = selState(); return d && d.getAttribute("data-id") === CFG.ev && s.markets.evLine === CFG.ev && s.tw.evLine === CFG.ev; }, function () {
        out.evDetail = evDetail(); out.sel1e = selState(); out.detailE = epDetail();
        out.audit = audit();
        out.lineOver = lineOver();
        next();
      });
    },
    function (next) {   // 6. 在時間軸上看：兩張圖都切到這一段前後，再切回全期
      click("#tab-long .lng-epd > .lng-d-act .lng-go");
      waitFor("go-axis", function () { var s = selState(); return s.markets.chip === "event" && s.tw.chip === "event" && s.markets.i0 === CFG.sel.i0 && s.tw.i0 === CFG.sel.i0; }, function () {
        out.sel2 = selState(); out.chipGeo6 = chipGeo();
        out.geoEvent = { markets: geometry("markets"), tw: geometry("tw") };
        click('#lng-markets .lng-range .chip[data-r="all"]');
        waitFor("range-all", function () { var s = selState(); return s.markets.chip === "all" && s.tw.chip === "all" && s.markets.i0 === 0; }, function () { out.sel3 = selState(); next(); });
      });
    },
    function (next) {   // 7. 收起段內事件 → 點開「其他事件」表裡的一個事件（表自己打開）→ 在時間軸上看
      if (CFG.ev) click('#tab-long .lng-epd .lng-evd .lng-close');
      waitFor("event-close", function () { return !evd() && !selState().markets.evLine; }, function () {
        out.sel4 = selState();
        if (!CFG.oth) return next();
        out.othPicked = click('#tab-long .lng-others tr.lng-evt-r[data-id="' + CFG.oth.id + '"] .rowbtn');
        waitFor("other-open", function () { var d = evd(), s = selState(); return d && d.getAttribute("data-id") === CFG.oth.id && s.markets.evLine === CFG.oth.id && s.tw.evLine === CFG.oth.id; }, function () {
          out.othDetail = evDetail(); out.othOpen = $("#lng-events details.lng-others").open; out.sel5 = selState(); out.detail5 = !!epd();
          out.auditOth = audit();
          click("#tab-long .lng-others .lng-evd .lng-go-ev");
          waitFor("other-axis", function () { var s = selState(); return s.markets.chip === "event" && s.markets.i0 === CFG.oth.i0 && s.tw.i0 === CFG.oth.i0; }, function () {
            out.sel6 = selState();
            click('#lng-markets .lng-range .chip[data-r="all"]');
            waitFor("range-all-2", function () { var s = selState(); return s.markets.chip === "all" && s.markets.i0 === 0; }, function () {
              click('#tab-long .lng-others .lng-evd .lng-close');
              waitFor("other-close", function () { return !evd(); }, next);
            });
          });
        });
      });
    },
    function (next) {   // 8. 其他幾種段：各點開一次看明細的說明（進行中、1990 年以前、沒有段內事件、回升途中）
      out.kinds = {};
      var ks = Object.keys(CFG.kinds).filter(function (k) { return CFG.kinds[k]; }), i = 0;
      (function one() {
        if (i >= ks.length) return next();
        var k = ks[i++];
        selectEp(CFG.kinds[k], "kind-" + k, function () {
          waitFor("kind-chart-" + k, function () { var s = selState(); return s.markets.note && s.markets.note.indexOf("所選的段") >= 0 && (s.markets.markOn[0] === CFG.kinds[k] || !s.markets.markOn.length); }, function () {
            out.kinds[k] = { d: epDetail(), s: selState() }; one();
          });
        });
      })();
    },
    function (next) {   // 9. 收起：圖上的標示全部消失
      click("#tab-long .lng-epd .lng-unsel");
      waitFor("unselect", function () { var s = selState(); return !epd() && !s.markets.line && !s.markets.bands && !s.tw.bands; }, function () {
        out.sel9 = selState(); out.rowOn9 = $$("#tab-long tr.lng-on").length; out.geo9 = { markets: geometry("markets"), tw: geometry("tw") };
        next();
      });
    },
    function (next) {   // 10. 基準月不同的線（匯市的美元兌歐元）：圖例與提示框寫出它自己的基準月
      out.fxTip = {};
      var bs = CFG.bases, i = 0;
      (function one() {
        if (i >= bs.length) return next();
        var b = bs[i++], p = plot("markets");
        click('.lg[data-k="' + b.key + '"]', p);
        waitFor("base-on-" + b.key, function () { return lineCounts("markets")[b.row] === CFG.lines[b.row] + 1; }, function () {
          out.fxTip[b.key] = plain(p._at(CFG.n - 1));
          click('.lg[data-k="' + b.key + '"]', p);
          waitFor("base-off-" + b.key, function () { return lineCounts("markets")[b.row] === CFG.lines[b.row]; }, one);
        });
      })();
    },
    function (next) {   // 11. 「其他事件」的開頭一句：離高點 0 的與離高點最遠的各點開一次
      out.leads = {};
      var ids = CFG.leads, i = 0;
      (function one() {
        if (i >= ids.length) return next();
        var id = ids[i++];
        click('#tab-long .lng-others tr.lng-evt-r[data-id="' + id + '"] .rowbtn');
        waitFor("lead-" + id, function () { var d = evd(); return d && d.getAttribute("data-id") === id; }, function () {
          out.leads[id] = evDetail().lead;
          click('#tab-long .lng-others .lng-evd .lng-close');
          waitFor("lead-close-" + id, function () { return !evd(); }, one);
        });
      })();
    },
    function (next) {   // 12. 鍵盤：Enter／空白鍵按排序鈕、期間鈕、圓圈、取消選取之後，焦點要留在（或回到）對的那一顆
      var k = out.kb = {};
      press($('#lng-events .lng-sort .chip[data-s="' + CFG.sorts[2] + '"]'), "Enter"); k.sort = actDesc();
      press($('#lng-events .lng-sort .chip[data-s="' + CFG.sorts[0] + '"]'), " "); k.sortBack = actDesc();
      [["markets", "#lng-markets"], ["tw", "#lng-tw"]].forEach(function (c) {
        press($(c[1] + ' .lng-range .chip[data-r="20"]'), "Enter"); k["range_" + c[0]] = actDesc();
        press($(c[1] + ' .lng-range .chip[data-r="all"]'), " "); k["rangeBack_" + c[0]] = actDesc();
      });
      var m = $("#lng-markets .lng-lane .lng-mk"), pid = m.getAttribute("data-id"); k.pid = pid;
      press(m, "Enter"); k.circle = actDesc(); k.circleOn = $$("#tab-long tr.lng-ep-r.lng-on").map(function (r) { return r.getAttribute("data-id"); });
      press($("#lng-markets .lng-selnote .tool"), "Enter"); k.cancel = actDesc(); k.cancelOn = $$("#tab-long tr.lng-on").length;
      var m2 = $("#lng-tw .lng-lane .lng-mk"); k.pid2 = m2.getAttribute("data-id");
      press(m2, " "); k.circle2 = actDesc();
      press($("#lng-tw .lng-selnote .tool"), "Enter"); k.cancel2 = actDesc();
      // 滑鼠點「取消選取」：焦點一樣移到原本那一列，但頁面不可以因此捲動
      var de = document.documentElement, sb = de.style.scrollBehavior;
      de.style.scrollBehavior = "auto";
      press($("#lng-markets .lng-lane .lng-mk"), "Enter");
      window.scrollTo(0, 0); k.mouseY0 = window.scrollY;
      $("#lng-markets .lng-selnote .tool").dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1 }));
      k.mouseY1 = window.scrollY; k.mouse = actDesc(); k.mouseOn = $$("#tab-long tr.lng-on").length;
      de.style.scrollBehavior = sb;
      if (CFG.oth) {
        click('#tab-long .lng-others tr.lng-evt-r[data-id="' + CFG.oth.id + '"] .rowbtn');
        waitFor("kb-other", function () { return !!evd(); }, function () {
          press($("#lng-markets .lng-selnote .tool"), "Enter"); k.cancelOth = actDesc(); k.cancelOthOpen = !!evd();
          next();
        });
      } else next();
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
    return t && !t.hidden && !$("#tab-long .loading") && $("#tab-long tr.lng-ep-r") && rowsOf("markets").length === 4 && rowsOf("tw").length === 4
      && $$("svg.lng-svg", plot("markets")).length === 4 && $$("svg.lng-svg", plot("tw")).length === 4;
  }
  window.addEventListener("load", function () {
    setTimeout(function () { waitFor("ready", ready, function () { if (!ready()) { out.notReady = (tab() || {}).textContent ? tab().textContent.slice(0, 80) : "（空的）"; return finish(); } run(0); }); }, 50);
  });
})();
</script>
"""


# ── 和頁面同一套寫法的格式（lngFix／lngSg／LNG_F／LNG_EP） ──
def fix(v, d=2):
    """固定小數位＋千分位，負號用 −。"""
    s = f"{abs(v):,.{d}f}"
    return ("−" if v < 0 and float(s.replace(",", "")) != 0 else "") + s


def sg(v, d=0):
    return ("±" if float(f"{abs(v):.{d}f}") == 0 else "+" if v > 0 else "−") + fix(abs(v), d)


def pct(v):
    return f"{fix(v)}%"


def tn(bn):
    return fix(bn / 1000)


def usd_sys(bn):
    return f"{tn(bn)} 兆美元"


def twd(yi):
    if yi is None:
        return "—"
    return f"{fix(yi / 10000)} 兆元" if abs(yi) >= 10000 else f"{fix(yi, 0)} 億元"


def move(v, unit):
    return f"{sg(v, 1)} 個基點" if unit == "bp" else f"{sg(v, 2)}%"


def low(w):
    if not w:
        return "沒有資料"
    return "沒有跌破" if w["dd_pct"] == 0 else f"−{pct(w['dd_pct'])}" + ("（還沒滿 60 日）" if w.get("partial") else "")


def gap_txt(e):
    """其他事件表「當時離高點」：後端給正數（＝比高點低多少），畫面寫成 −x.xx%；剛好在高點是 0.00%。"""
    g = e.get("gap_pct")
    return "—" if g is None else pct(0) if g == 0 else f"−{pct(g)}"


def gap_lead(e, lead_d):
    """其他事件點開後的開頭一句。"""
    g = e["gap_pct"]
    tail = "事件前一個收盤就是當時的最高點。" if g == 0 else f"事件前一個收盤比先前的最高點低 {pct(g)}。"
    return f"這個事件的事件日不在任何一段的「高點前 {lead_d} 天～谷底」之內，所以不排名。{tail}下面的數字一律從事件日起算。"


def ev_want(e):
    """事件明細裡 data-f 的期望文字（事件自己從事件日起算的兩個窗）。"""
    t, w = e["trough"], e["w60"]
    want = {"t-dd": pct(t["dd_pct"]), "w-dd": pct(w["dd_pct"]), "t-loss": usd_sys(t["loss_bn"]), "w-loss": usd_sys(w["loss_bn"]),
            "t-gdp": pct(t["gdp_pct"]), "w-gdp": pct(w["gdp_pct"]), "cap": usd_sys(e["cap_pre_bn"])}
    if e["tw"].get("ok"):
        want["tw-t-dd"] = pct(e["tw"]["trough"]["dd_pct"])
        want["tw-t-loss"] = twd(e["tw"]["trough"]["loss_yi"])
        want["tw-w-dd"] = pct(e["tw"]["w60"]["dd_pct"])
    return want


def expect(site):
    """由 site.json 算出期望值（交給探針的設定＋判斷用的數字）。"""
    ev = site["events"]
    by = {e["id"]: e for e in ev["list"]}
    eps = {p["id"]: p for p in ev["episodes"]}
    months = site["months"]
    n = len(months)
    y0, m0 = int(site["start"][:4]), int(site["start"][5:7])
    mi = lambda ym: (int(ym[:4]) - y0) * 12 + int(ym[5:7]) - m0   # noqa: E731

    def t_of(iso):            # 日期 → 月份軸上的位置（和頁面的 lngT 相同）
        y, m, d = int(iso[:4]), int(iso[5:7]), int(iso[8:10])
        return (y - y0) * 12 + (m - m0) + (d - 1) / calendar.monthrange(y, m)[1]

    on_axis = lambda iso: 0 <= t_of(iso) < n   # noqa: E731
    lines = {m["id"]: sum(1 for s in m["series"] if s.get("on", True)) for m in site["markets"]}
    off_row, off_key, on_key = None, None, None
    for m in site["markets"]:
        offs = [s for s in m["series"] if s.get("on") is False]
        ons = [s for s in m["series"] if s.get("on", True)]
        if offs and ons:
            off_row, off_key, on_key = m["id"], f"{m['id']}.{offs[0]['id']}", f"{m['id']}.{ons[0]['id']}"
            break
    order = [eps[i] for i in ev["orders"]["loss"]]
    # 被選的段：名次最前面、高點在月份軸上、有段內事件、有台股金額的那一段；點開的段內事件：第一個不在高點之前的
    sel = next(p for p in order if on_axis(p["peak_date"]) and p["events"] and p["tw"].get("ok") and p["tw"].get("chg_yi") is not None)
    ev_in = next((x["id"] for x in sel["events"] if not x["lead_in"] and by[x["id"]]["ok"]), None)
    others = [by[i] for i in reversed(ev["others"])]
    oth = next((e for e in others if e["ok"] and on_axis(e["date"]) and e["w60"]["dd_pct"] > 0 and e["trough"]["date"]), None)
    kinds = dict(
        open=next((p["id"] for p in order if p["open"]), None),
        pre=next((p["id"] for p in order if not on_axis(p["peak_date"])), None),
        noev=next((p["id"] for p in order if not p["events"] and not p["open"]), None),
        nest=next((p["id"] for p in order if p["depth"] >= 1 and p["events"]), None),
        twna=next((p["id"] for p in order if p["tw"].get("ok") and p["tw"].get("chg_yi") is None), None))
    foreign = next(r for r in site["tw"]["rows"] if r["id"] == "foreign")
    ann = foreign.get("annual") or []
    top = [p for p in ev["episodes"] if p["rank"] <= TOPN and on_axis(p["peak_date"])]
    # ③ 滑過外資空白區塊的提示：年度估計蓋不到的月份（例：年度估計之後、月資料開始之前）、蓋得到的月份、月資料開始的第一個月
    ann_years = {a["y"] for a in ann}
    tip = dict(none=[], ann=None, first=None, closed=None, want=None, closed_why=None)
    for g in foreign.get("gaps") or []:
        a, b = mi(g["from"]), mi(g["to"])
        idx = list(range(a, b + 1))
        if ann_years and any(int(months[i][:4]) in ann_years for i in idx):
            tip["none"] = [i for i in idx if int(months[i][:4]) not in ann_years]
            tip["ann"] = max((i for i in idx if int(months[i][:4]) in ann_years), default=None)
            tip["first"] = b + 1 if b + 1 < n else None
            nxt = f"月資料從 {months[b + 1]} 起，" if b + 1 < n else ""
            tip["want"] = f"沒有資料（{nxt}年度估計到 {max(ann_years)} 年）"
        elif "還沒有開放" in g["why"]:
            tip["closed"], tip["closed_why"] = a, "尚未開放"
    # 指數化的列：基準月和多數線不同的線（例：歐元 1999 年才有），圖例與提示框要寫出它自己的基準月
    bases = []
    for m in site["markets"]:
        if m["mode"] != "index":
            continue
        cnt = {}
        for s_ in m["series"]:
            if s_.get("base_month"):
                cnt[s_["base_month"]] = cnt.get(s_["base_month"], 0) + 1
        common = min(cnt, key=lambda k: (-cnt[k], k)) if cnt else None
        for s_ in m["series"]:
            if s_.get("base_month") and s_["base_month"] != common:
                bases.append(dict(key=f"{m['id']}.{s_['id']}", row=m["id"], name=s_["name"], base=s_["base_month"], common=common))
    # 「其他事件」開頭一句：離高點 0 的與離高點最遠的各一個
    oth_ids = list(ev["others"])
    zero = next((i for i in oth_ids if by[i]["gap_pct"] == 0), None)
    far = max(oth_ids, key=lambda i: by[i]["gap_pct"] if by[i]["gap_pct"] is not None else -1) if oth_ids else None
    leads = [i for i in dict.fromkeys([zero, far]) if i]
    cfg = dict(lines=lines, offRow=off_row, offKey=off_key, onKey=on_key, sorts=list(SORTS), n=n,
               tip=dict(none=tip["none"], ann=tip["ann"], first=tip["first"], closed=tip["closed"]), bases=bases, leads=leads, annNote=foreign.get("annual_note") if ann else None,
               sel=dict(id=sel["id"], i0=max(0, mi(sel["peak_date"][:7]) - 12), i1=min(n - 1, mi(sel["trough_date"][:7]) + 24)),
               ev=ev_in, oth=(dict(id=oth["id"], i0=max(0, mi(oth["date"][:7]) - 12), i1=min(n - 1, mi(oth["date"][:7]) + 24)) if oth else None), kinds=kinds)
    exp = dict(lines=lines, ev=ev, by=by, eps=eps, t_of=t_of, on_axis=on_axis, sel=sel, others=others, oth=oth, top=top,
               gaps=foreign.get("gaps") or [], ann=len(ann), ann_q=sum(1 for a in ann if a["sign_uncertain"]),
               last=[months[-1], months[-2]], tw_rows=[r["id"] for r in site["tw"]["rows"]], n=n,
               tw_lines={r["id"]: (0 if r["kind"] == "bar" else len(r["series"])) for r in site["tw"]["rows"]},
               legend=[len(m["series"]) for m in site["markets"]], basis=site["basis_note"], start=site["start"],
               tip=tip, bases=bases, foreign=foreign, months=months, quality=site.get("quality") or {}, sources=site.get("sources") or [], mk=site["markets"], tw_notes=site["tw"].get("notes") or [])
    return cfg, exp


def row_want(p, exp):
    """主表一列的期望文字。"""
    by, sched = exp["by"], exp["ev"].get("schedule") or {}
    names = [by[x["id"]]["name"] for x in p["events"]]
    evn = ("段內事件：" + "、".join(names[:EVN]) + (f" 等 {len(names)} 個" if len(names) > EVN else "")) if names else "事件庫裡沒有事件落在這一段"
    has_wk = bool(sched.get("start")) or any(q["done"] or q["week"] != q["rank"] for q in exp["ev"]["episodes"])
    wk = "已討論" if p["done"] else (f"第 {p['week']} 週" + (f"{p['week_start'][5:]} 起" if p["week_start"] else "") if has_wk and p["week"] else "")
    return dict(id=p["id"], rank=str(p["rank"]), name=p["name"], evn=evn, nest=p["depth"] >= 1, open=p["open"], auto=not p["named"], wk=wk,
                f={"period": f"{p['peak_date'][:7]} → {p['trough_date'][:7]}", "dd": pct(p["dd_pct"]), "loss": tn(p["loss_bn"]), "gdp": pct(p["gdp_pct"]),
                   "days": f"{fix(p['days'], 0)} 個交易日", "rec": f"{fix(p['recover_days'], 0)} 個交易日收回" if p["recovered"] else "還沒收回（進行中）"})


def detail_want(p):
    """一段的明細裡 data-p 的期望文字。"""
    tw = p["tw"]
    w = {"cap": usd_sys(p["cap_peak_bn"]), "loss": usd_sys(p["loss_bn"]), "days": f"{fix(p['days'], 0)} 個交易日",
         "rec": f"{fix(p['recover_days'], 0)} 個交易日" if p["recovered"] else "還沒收回",
         "tw-chg": f"{sg(tw['chg_pct'], 2)}%" if tw.get("ok") else "—",
         "peak": p["peak_date"], "trough": p["trough_date"], "recover": p["recover_date"] if p["recovered"] else "還沒收回（進行中）",
         "peak-c": fix(p["peak_raw"]), "trough-c": fix(p["trough_raw"])}
    if tw.get("ok"):
        yi = tw.get("chg_yi")
        w.update({"tw-pct": f"{sg(tw['chg_pct'], 2)}%", "tw-cap": twd(tw.get("cap_peak_yi")), "tw-yi": "—" if yi is None else ("+" if yi > 0 else "") + twd(yi)})
    return w


def check_detail(f, tag, d, p, exp):
    """一段的明細：數字、四大市場、段內事件、外部估計。"""
    by, moves = exp["by"], exp["ev"]["moves"]
    if not d or d.get("id") != p["id"] or d.get("inDetails") or d.get("rowOn") != [p["id"]]:
        f.append(f"{tag}：點一列後沒有展開這一段的明細（{(d or {}).get('id')}、選取列 {(d or {}).get('rowOn')}）")
        return
    want = detail_want(p)
    if d["p"] != want:
        diff = {k: (d["p"].get(k), v) for k, v in want.items() if d["p"].get(k) != v}
        extra = sorted(set(d["p"]) - set(want))
        f.append(f"{tag}：明細的數字和 JSON 不同（畫面, 應為）：{diff}；多出來的欄位 {extra}")
    for nm in (p["name"], p["peak_date"], p["trough_date"], p["index_name"], f"第 {p['rank']} 名"):
        if nm not in (d.get("head") or ""):
            f.append(f"{tag}：明細標題少了「{nm}」：{d.get('head')!r}")
    mv_want = {m["id"]: (("▲ " if p["moves"][m["id"]] > 0 else "▼ " if p["moves"][m["id"]] < 0 else "") + move(p["moves"][m["id"]], m["unit"])
                         if p["moves"].get(m["id"]) is not None else "—") for m in moves}
    if d.get("moves") != mv_want:
        f.append(f"{tag}：四大市場同期和 JSON 不同：{d.get('moves')} ≠ {mv_want}")
    ev_want_rows = [dict(id=x["id"], date=by[x["id"]]["date"], name=by[x["id"]]["name"], cat=by[x["id"]]["cat_name"],
                         f={"before": "高點之前" if x["lead_in"] else pct(x["before_pct"]), "after": pct(x["after_pct"])}) for x in p["events"]]
    if p["events"]:
        if d.get("events") != ev_want_rows or d.get("noev"):
            got = d.get("events") or []
            bad = [(a, b) for a, b in zip(got, ev_want_rows) if a != b][:2]
            f.append(f"{tag}：段內事件表和 JSON 不同（畫面 {len(got)} 列、JSON {len(ev_want_rows)} 列）：{bad}")
    elif d.get("events") is not None or not d.get("noev"):
        f.append(f"{tag}：沒有段內事件的段應該寫一句說明、不畫空表：{d.get('noev')!r}")
    if d.get("ext") != p["ext_n"] or d.get("extEv") != p["ext_n"]:
        f.append(f"{tag}：外部估計應列 {p['ext_n']} 筆、每筆寫明原本是哪個事件的估計：{d.get('ext')} 筆、有寫的 {d.get('extEv')} 筆")
    if d.get("calc") != len(p["calc"]):
        f.append(f"{tag}：計算說明應有 {len(p['calc'])} 條：{d.get('calc')}")
    if bool(d.get("openWarn")) != p["open"]:
        f.append(f"{tag}：「進行中」的警告 {d.get('openWarn')}，JSON open={p['open']}")
    if p["open"] and d.get("openWarn") and ("名次與名稱之後都還會變" not in d["warnText"] or "代碼" in d["warnText"]):
        f.append(f"{tag}：進行中的警告要寫「名次與名稱之後都還會變」、不提畫面上看不到的代碼：{d['warnText']!r}")
    want_pct = "兩個百分比的基準不同（一個從高點算、一個從事件前收盤算），不能相加。"
    if (d.get("pct") or None) != (want_pct if p["events"] else None):
        f.append(f"{tag}：段內事件表下面要有一行「{want_pct}」（沒有事件的段不寫）：{d.get('pct')!r}")
    if (p["depth"] >= 1) != bool(d.get("nestNote")) or (p["depth"] >= 1 and p["calc"].get("nest", "") not in (d.get("nestNote") or "")):
        f.append(f"{tag}：回升途中的說明不對：{d.get('nestNote')!r}")
    if d.get("go") != exp["on_axis"](p["peak_date"]) or (not d.get("go") and exp["start"] not in (d.get("na") or "")):
        f.append(f"{tag}：「在時間軸上看」鈕 {d.get('go')}（高點在月份軸上＝{exp['on_axis'](p['peak_date'])}）、說明 {d.get('na')!r}")


def check_marks(f, tag, g, exp, sel=None, i0=0, i1=None):
    """圖上的標記：前 15 名（加上被選的那一段）裡高點落在畫面期間的，一個不多一個不少；圓圈在高點那個月；數字＝名次。"""
    eps, t_of = exp["eps"], exp["t_of"]
    i1 = exp["n"] - 1 if i1 is None else i1
    want = {p["id"] for p in exp["top"]} | ({sel} if sel else set())
    want = {i for i in want if i0 <= t_of(eps[i]["peak_date"]) < i1 + 1}
    got = [i for m in g["mk"] for i in m["ids"]]
    if sorted(got) != sorted(want):
        f.append(f"{tag}：標記的段和 JSON 的前 {TOPN} 名不同：多 {sorted(set(got) - want)}、少 {sorted(want - set(got))}、重複 {len(got) - len(set(got))}")
        return
    for m in g["mk"]:
        head = eps[m["id"]]
        best = sel if sel in m["ids"] else min(m["ids"], key=lambda i: eps[i]["rank"])
        if m["id"] != best or m["text"] != f"{head['rank']}{'+' if len(m['ids']) > 1 else ''}":
            f.append(f"{tag}：標記 {m['ids']} 圓圈裡的字應是名次最前面那一段的名次：{m['text']!r}（代表 {m['id']}）")
        first = eps[m["ids"][0]]         # 併在一起的標記畫在第一個（最早）的位置
        if abs(m["t"] - t_of(first["peak_date"])) > 0.02 or int(m["t"] + 1e-6) != int(t_of(first["peak_date"])):
            f.append(f"{tag}：標記 {m['id']} 不在高點那個月（{first['peak_date']}）：位置 {m['t']:.2f}，應為 {t_of(first['peak_date']):.2f}")
        for i in m["ids"]:
            if f"第 {eps[i]['rank']} 名 {eps[i]['name']}（高點 {eps[i]['peak_date']}）" not in m["label"]:
                f.append(f"{tag}：標記 {i} 的說明文字少了名次、段名或高點日：{m['label'][:60]!r}")
        if m["on"] != (m["id"] == sel):
            f.append(f"{tag}：標記 {m['id']} 的選取狀態不對（{m['on']}）")
    if g["markClash"]:
        f.append(f"{tag}：標記彼此重疊 {g['markClash']} 對")
    n_lines = sum(1 for m in g["mk"] if not m["on"])
    if any(k != n_lines for k in g["markLines"]):
        f.append(f"{tag}：每個沒被選的標記在每一列都要有一條線：{g['markLines']}（應各 {n_lines} 條）")


def check_sel(f, tag, st, p, exp, ev=None, i0=0, i1=None, focus=None):
    """兩張圖上被選那一段的標示（標記、直線、底色、說明），以及點開的事件的虛線。p＝None 表示沒有選任何一段。"""
    t_of = exp["t_of"]
    i1 = exp["n"] - 1 if i1 is None else i1
    for cid in ("markets", "tw"):
        s = (st or {}).get(cid) or {}
        if [s.get("i0"), s.get("i1")] != [i0, i1]:
            f.append(f"{tag} [{cid}] 的期間應是 {i0}～{i1}：{s.get('i0')}～{s.get('i1')}")
        if p is None:
            if s.get("line") or s.get("bands") or s.get("markOn"):
                f.append(f"{tag} [{cid}] 沒有選任何一段，圖上卻有被選的線／底色／標記：{ {k: s.get(k) for k in ('line', 'bands', 'markOn')} }")
        else:
            tp, tt = t_of(p["peak_date"]), t_of(p["trough_date"])
            peak_in = i0 <= tp < i1 + 1
            if peak_in:
                if s.get("line") != p["id"] or not s.get("inside") or s.get("markOn") != [p["id"]] or abs((s.get("lineT") or -9) - tp) > 0.25:
                    f.append(f"{tag} [{cid}] 被選的段要有變色的標記與一條在高點日的直線：{ {k: s.get(k) for k in ('line', 'inside', 'markOn', 'lineT')} }（高點位置 {tp:.2f}）")
                bt = s.get("bandT")
                # 底色＝高點 → 谷底（超出畫面的部分切掉）；很短的段最少畫 1.5px
                w_px = max(1.5, (min(tt, i1 + 1) - max(tp, i0)) * (s.get("ppm") or 0))
                if s.get("bands") != 4 or not s.get("bandSame") or not bt or abs(bt[0] - max(tp, i0)) > 0.03 or abs((s.get("bandW") or 0) - w_px) > 0.06:
                    f.append(f"{tag} [{cid}] 四列都要有「高點 → 谷底」的底色（{max(tp, i0):.2f}～{min(tt, i1 + 1):.2f}，寬 {w_px:.1f}px）：{s.get('bands')} 塊、位置 {bt}、寬 {s.get('bandW')}")
            elif s.get("line") or s.get("markOn"):
                f.append(f"{tag} [{cid}] 高點不在畫面期間裡，不應該有被選的線：{s.get('line')}")
            if p["name"] not in (s.get("note") or "") or "所選的段" not in (s.get("note") or ""):
                f.append(f"{tag} [{cid}] 圖上方沒有寫出所選的段：{(s.get('note') or '')[:50]!r}")
        if ev is None:
            if s.get("evLine"):
                f.append(f"{tag} [{cid}] 沒有點開事件，圖上卻有事件虛線：{s.get('evLine')}")
        else:
            te = t_of(ev["date"])
            if i0 <= te < i1 + 1:
                if s.get("evLine") != ev["id"] or not s.get("evTall") or abs((s.get("evT") or -9) - te) > 0.25:
                    f.append(f"{tag} [{cid}] 點開的事件要有一條在事件日的虛線（位置 {te:.2f}）：{s.get('evLine')}、位置 {s.get('evT')}")
            if ev["name"] not in (s.get("note") or "") or "點開的事件" not in (s.get("note") or ""):
                f.append(f"{tag} [{cid}] 圖上方沒有寫出點開的事件：{(s.get('note') or '')[:80]!r}")
        chip = s.get("chipEv") or {}
        want_label = {"ep": "所選這一段：高點前 1 年～谷底後 2 年", "ev": "所選事件前 1 年～後 2 年", None: "所選這一段前後"}[focus]
        if chip.get("text") != want_label or chip.get("off") != (focus is None):
            f.append(f"{tag} [{cid}] 最後一顆期間鈕應是「{want_label}」（{'不能按' if focus is None else '可以按'}）：{chip}")


def check_layout(f, tag, a, width):
    if a.get("sw", 0) > a.get("cw", 0) + 1:
        f.append(f"{tag}：整頁有橫向捲動（scrollWidth {a.get('sw')} > {a.get('cw')}）")
    if a.get("wide"):
        f.append(f"{tag}：有元素超出視窗右邊：{a['wide']}")
    if a.get("scroll"):
        f.append(f"{tag}：②的表格自己要橫向捲動才看得完：{a['scroll']}")
    if a.get("cover"):
        f.append(f"{tag}：同一列的格子互相蓋住：{a['cover']}")
    if a.get("otCells"):
        f.append(f"{tag}：其他事件表的三個數字格沒有排在同一排、一樣寬、或跑出小卡：{a['otCells']}")
    if a.get("spill"):
        f.append(f"{tag}：主表的標籤或週次跑出自己那一格：{a['spill']}")
    card = width <= 720
    if (a.get("rowDisplay") == "grid") != card or (a.get("headDisplay") == "none") != card:
        f.append(f"{tag}：主表在 {width} 寬應該{'是小卡（沒有表頭）' if card else '是一般表格'}：列 {a.get('rowDisplay')}、表頭 {a.get('headDisplay')}")
    if a.get("evtDisplay") and (a["evtDisplay"] == "grid") != card:
        f.append(f"{tag}：事件表在 {width} 寬應該{'是小卡' if card else '是一般表格'}：{a['evtDisplay']}")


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
        f.append(f"三張卡或三顆跳段鈕沒有都畫出來：{res.get('sections')}、跳段鈕 {res.get('jump')}")
    ev, by, eps, sel = exp["ev"], exp["by"], exp["eps"], exp["sel"]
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
    # 幾何與標記
    for cid, g in res["geo"].items():
        if g["rows"] != 4 or not g["aligned"]:
            f.append(f"[{cid}] 要四列而且對齊同一條時間軸：{g['rows']} 列、對齊 {g['aligned']}")
        if g["yearRows"] != 1 or len(g["years"]) < 4 or any(y % 5 for y in g["years"]) or g["yearsOverlap"]:
            f.append(f"[{cid}] 全期的年份刻度要只在最下面一列、5 年一格、不重疊：{g['years']}（{g['yearRows']} 列有年份、重疊 {g['yearsOverlap']}）")
        check_marks(f, f"[{cid}] 全期", g, exp)
        if g["marks"] < 5:
            f.append(f"[{cid}] 標記太少（{g['marks']} 個圓圈）")
    check_sel(f, "一開始", res.get("sel0"), None, exp)
    # 常駐文字
    lim = res["limits"]
    if [x["t"] for x in lim] != ev["limits"] or not all(x["ok"] for x in lim):
        f.append(f"常駐限制要逐句等於 JSON、而且不在 <details> 裡：畫面 {len(lim)} 句（JSON {len(ev['limits'])} 句）")
    rule = res.get("rule") or []
    pmin = fix(ev["params"]["ep_min"] * 100, 0)
    if len(rule) != 1 or not rule[0]["ok"] or ev["names_note"] not in rule[0]["t"] or f"一段＝全球股市收盤從高點跌 {pmin}% 以上，算到最低點為止" not in rule[0]["t"]:
        f.append(f"主表上方要常駐「{ev['names_note']}」與規則摘要一句（不在 <details> 裡）：{rule}")
    sched = ev.get("schedule") or {}
    sc = res.get("sched") or []
    done_txt = f"已討論 {len(sched.get('done') or [])} 段。" if sched.get("done") else ""
    want_sc = (f"每週討論一段：第 1 週從 {sched['start']} 開始，還要 {sched.get('weeks')} 週。" if sched.get("start")
               else f"每週討論一段，照名次往下排，共 {sched.get('weeks') if sched.get('weeks') is not None else ev['n_ep']} 週。") + done_txt
    if len(sc) != 1 or not sc[0]["ok"] or sc[0]["t"] != want_sc or "還沒設定" in sc[0]["t"]:
        f.append(f"每週討論那一句不對（沒有開始日時只寫「每週討論一段，照名次往下排，共 N 週。」，不提設定檔；開始日 {sched.get('start')}）：{sc}，應為 {want_sc!r}")
    em = res.get("empty") or ""
    if "還沒有資料" not in em or re.search(r"python3|--build|--backfill|gfd|analyze|\.py|\.json", em):
        f.append(f"資料不見時的訊息要白話、不帶指令或檔名：{em!r}")
    want_sub = "靠得太近的圓圈會併成一個並加上「+」，點它會選到名次較前面的那一段"
    if want_sub not in (res.get("c1sub") or ""):
        f.append(f"① 副標要解釋圓圈上的「+」（{want_sub}）：{res.get('c1sub')!r}")
    if not res["basis"] or exp["basis"] not in res["basis"]["t"] or not res["basis"]["ok"]:
        f.append("① 卡片下方的口徑說明（basis_note）不見了或被收起來")
    rb = res.get("rulesBox") or {}
    if rb.get("open") is not False or rb.get("n") != len(ev["rules"]):
        f.append(f"完整規則要放在點開處（預設收起、{len(ev['rules'])} 條）：{rb}")
    # ② 主表
    o = ev["orders"]
    if len(o["loss"]) != ev["n_ep"] or res["order0"] != o["loss"] or res.get("moreBtn"):
        f.append(f"② 主表預設要列出全部 {ev['n_ep']} 段、順序＝名次、沒有「顯示全部」鈕：{len(res['order0'])} 列，前 5 個 {res['order0'][:5]}")
    if f"{ev['n_ep']} 段" not in (res.get("title") or ""):
        f.append(f"② 卡片標題沒有寫段數：{res.get('title')!r}")
    if res.get("sortChips") != list(SORTS):
        f.append(f"② 排序鈕應是 {list(SORTS)}：{res.get('sortChips')}")
    val = {"loss": "loss_bn", "gdp": "gdp_pct", "dd": "dd_pct"}

    def check_bars(tag, k, b):
        bk = BAR_KEY[k]
        if not b["per"] or b["keys"] != [bk]:
            f.append(f"② {tag}：每列要有一條長條、畫在 {bk} 欄：{b['keys']}")
            return
        mx = max(eps[i][val[bk]] for i in o[k])
        want = [round(100 * eps[i][val[bk]] / mx, 1) for i in o[k]]
        if any(w is None or abs(w - x) > 0.051 for w, x in zip(b["widths"], want)):
            f.append(f"② {tag}：長條長度應該是 {bk} 相對最大值的比例：前 3 個 {b['widths'][:3]}，應為 {want[:3]}")

    check_bars("預設", "loss", res["bars0"])
    for k in SORTS:
        s = res["sorts"].get(k)
        if not s or s["order"] != o[k]:
            f.append(f"② 排序「{k}」的順序不等於 JSON：{(s or {}).get('order', [])[:5]}…")
        else:
            check_bars(f"排序「{k}」", k, s["bars"])
    want_rows = [row_want(eps[i], exp) for i in o["loss"]]
    got_rows = [{k: r[k] for k in ("id", "rank", "name", "evn", "nest", "open", "auto", "f")} | {"wk": r["wk"].replace("|本週", "").replace("本週", "")} for r in res["rows0"]]
    for g, w in zip(got_rows, want_rows):
        if g != w:
            f.append(f"② 主表 {w['id']} 那一列和 JSON 不同：{ {k: (g.get(k), w[k]) for k in w if g.get(k) != w[k]} }")
            if len(f) > 12:
                break
    for r in res["rows0"]:
        x = eps[r["id"]]["ext_max"]
        if (x is None) != (r["ext"].strip() == "—") or (x and (x.get("scope_label") or "範圍見明細") not in r["ext"]):
            f.append(f"② 主表 {r['id']} 的外部估計欄不對（要連同範圍一起寫）：{r['ext']!r}")
            break
    # 第二張表
    ot, others = res.get("others"), exp["others"]
    if not ot:
        f.append("② 沒有「其他事件」那張表")
    else:
        if ot["open"] or ot["visible"] or not ot["after"]:
            f.append(f"② 第二張表要放在主表下面、預設收起來：open={ot['open']}、看得到 {ot['visible']} 列、在主表之後 {ot['after']}")
        lead_d, win = ev["params"]["ep_lead_days"], ev["params"]["win"]
        want_sum = f"其他 {len(others)} 個事件：事件日不在任何一段的「高點前 {lead_d} 天～谷底」之內，不排名"
        if ot["summary"] != want_sum or "跌不到" in ot["summary"]:
            f.append(f"② 第二張表的摘要不對（不能再說「全球股市跌不到 {pmin}%」；16 個事件日其實離高點 10% 以上）：{ot['summary']!r}，應為 {want_sum!r}")
        want_why = (f"這些事件的事件日不在上面任何一段的「高點前 {lead_d} 天～谷底」之內，所以只列出來、不排名、不排進每週討論。"
                    f"有些發生時全球股市離高點不到 {pmin}%；有些發生在某一段的谷底之後、股市正在回升的途中，當時離先前的高點可能還很遠（見「當時離高點」一欄）。")
        if ot.get("why") != want_why:
            f.append(f"② 第二張表上方的說明不對：{ot.get('why')!r}，應為 {want_why!r}")
        if f"後兩欄是事件日起 {win} 個交易日內的最低收盤" not in (ot.get("cols") or ""):
            f.append(f"② 第二張表要說明後兩欄是 {win} 個交易日內的最低收盤：{ot.get('cols')!r}")
        if len(ot["heads"]) != 6 or any("美元" in t or "市值" in t for t in ot["heads"]) or not ot["heads"][3].startswith("當時離高點"):
            f.append(f"② 第二張表應是六欄（第 4 欄「當時離高點」）而且沒有金額欄：{ot['heads']}")
        want_ot = [dict(id=e["id"], date=e["date"], name=e["name"], cat=e["cat_name"],
                        f={"gap": gap_txt(e), "g60": low(e["w60"]) if e["ok"] else low(None), "tw60": low(e["tw"]["w60"]) if e["tw"].get("ok") else low(None)}) for e in others]
        if ot["rows"] != want_ot:
            bad = [(a, b) for a, b in zip(ot["rows"], want_ot) if a != b][:2]
            f.append(f"② 第二張表和 JSON 不同（畫面 {len(ot['rows'])} 列、JSON {len(want_ot)} 列、依日期新到舊）：{bad}")
    # 選一段
    check_detail(f, f"選 {sel['id']}", res.get("detail"), sel, exp)
    check_sel(f, "選取後", res.get("sel1"), sel, exp, focus="ep")
    for cid, g in (res.get("geoSel") or {}).items():
        check_marks(f, f"[{cid}] 選取後", g, exp, sel=sel["id"])
    if res.get("ev0"):
        f.append("剛選一段時不應該有點開的事件明細")
    # 段內事件
    if cfg["ev"]:
        e, d = by[cfg["ev"]], res.get("evDetail") or {}
        if not res.get("evPicked") or d.get("id") != e["id"] or not d.get("inEp") or d.get("count") != 1 or d.get("rowOn") != [e["id"]]:
            f.append(f"點段內事件後沒有在那一列下面展開事件明細：{ {k: d.get(k) for k in ('id', 'inEp', 'count', 'rowOn')} }")
        else:
            want = ev_want(e)
            diff = {k: (d["f"].get(k), v) for k, v in want.items() if d["f"].get(k) != v}
            if diff:
                f.append(f"事件 {e['id']} 的明細和 JSON 不同（畫面, 應為）：{diff}")
            if d.get("open") != e["has_table"] or d.get("goEv") or d.get("rules") != len(ev["rules_event"]) or sel["name"] not in (d.get("lead") or ""):
                f.append(f"事件 {e['id']} 的明細：打開研究表 {d.get('open')}（has_table={e['has_table']}）、多餘的時間軸鈕 {d.get('goEv')}、算法 {d.get('rules')} 條、開頭說明 {(d.get('lead') or '')[:30]!r}")
        check_sel(f, "點開段內事件後", res.get("sel1e"), sel, exp, ev=e, focus="ep")
        check_detail(f, "點開段內事件後", res.get("detailE"), sel, exp)
    # 在時間軸上看
    check_sel(f, "「在時間軸上看」之後", res.get("sel2"), sel, exp, ev=by[cfg["ev"]] if cfg["ev"] else None, i0=cfg["sel"]["i0"], i1=cfg["sel"]["i1"], focus="ep")
    for cid in ("markets", "tw"):
        s = (res.get("sel2") or {}).get(cid) or {}
        if s.get("chip") != "event":
            f.append(f"「在時間軸上看」後 [{cid}] 的期間鈕應該停在最後一顆：{s.get('chip')}")
        g = (res.get("geoEvent") or {}).get(cid) or {}
        if not g.get("aligned") or g.get("yearsOverlap"):
            f.append(f"這一段前後 [{cid}] 的四列沒有對齊或年份重疊")
        if g:
            check_marks(f, f"[{cid}] 這一段前後", g, exp, sel=sel["id"], i0=cfg["sel"]["i0"], i1=cfg["sel"]["i1"])
        if ((res.get("sel3") or {}).get(cid) or {}).get("chip") != "all":
            f.append(f"切回全期失敗 [{cid}]")
    check_sel(f, "切回全期之後", res.get("sel3"), sel, exp, ev=by[cfg["ev"]] if cfg["ev"] else None, focus="ep")
    check_sel(f, "收起段內事件之後", res.get("sel4"), sel, exp, focus="ep")
    # 其他事件
    if cfg["oth"]:
        e, d = exp["oth"], res.get("othDetail") or {}
        if not res.get("othPicked") or d.get("id") != e["id"] or not d.get("inOthers") or not res.get("othOpen") or d.get("count") != 1 or not res.get("detail5"):
            f.append(f"點「其他事件」的一列後，表應該打開並展開事件明細（上面那一段的明細照舊開著）：{ {k: d.get(k) for k in ('id', 'inOthers', 'count')} }、表打開 {res.get('othOpen')}、段的明細 {res.get('detail5')}")
        else:
            want = ev_want(e)
            diff = {k: (d["f"].get(k), v) for k, v in want.items() if d["f"].get(k) != v}
            if diff:
                f.append(f"其他事件 {e['id']} 的明細和 JSON 不同（畫面, 應為）：{diff}")
            if d.get("open") != e["has_table"] or not d.get("goEv") or d.get("lead") != gap_lead(e, ev["params"]["ep_lead_days"]):
                f.append(f"其他事件 {e['id']} 的明細：打開研究表 {d.get('open')}（has_table={e['has_table']}）、時間軸鈕 {d.get('goEv')}、開頭說明 {d.get('lead')!r}（應為 {gap_lead(e, ev['params']['ep_lead_days'])!r}）")
        check_sel(f, "點開其他事件後", res.get("sel5"), sel, exp, ev=e, focus="ev")
        check_sel(f, "其他事件「在時間軸上看」之後", res.get("sel6"), sel, exp, ev=e, i0=cfg["oth"]["i0"], i1=cfg["oth"]["i1"], focus="ev")
        ao = res.get("auditOth") or {}
        check_layout(f, "其他事件點開時", ao, width)
        if ao.get("badText") or ao.get("low"):
            f.append(f"其他事件點開時：字面 null／undefined／NaN {ao.get('badText')}、對比不足 {ao.get('low')}")
    # 其他幾種段
    for k, pid in cfg["kinds"].items():
        if not pid:
            continue
        got = (res.get("kinds") or {}).get(k) or {}
        check_detail(f, f"選 {pid}（{k}）", got.get("d"), eps[pid], exp)
        check_sel(f, f"選 {pid}（{k}）", got.get("s"), eps[pid], exp, focus="ep" if exp["on_axis"](eps[pid]["peak_date"]) else None)
    # 收起
    check_sel(f, "收起之後", res.get("sel9"), None, exp)
    if res.get("rowOn9"):
        f.append(f"收起之後還有 {res.get('rowOn9')} 列是選取狀態")
    for cid, g in (res.get("geo9") or {}).items():
        check_marks(f, f"[{cid}] 收起之後", g, exp)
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
    # ③ 年度估計的說明：常駐一句白話（後端的 annual_note，只出現一次）；推導細節收進點開處、放在算法清單前面
    fr = exp["foreign"]
    if exp["ann"]:
        if fr.get("annual_note") not in tw["annHead"] or tw.get("annNoteCount") != 1:
            f.append(f"③ 年度估計小圖要常駐後端那一句白話說明（annual_note），而且整張卡只出現一次（{tw.get('annNoteCount')} 次）：{tw['annHead'][:60]!r}")
        ad = tw.get("annDetail")
        if fr.get("annual_detail") and (not ad or ad["t"] != fr["annual_detail"] or not ad["inDetails"] or not ad["first"]):
            f.append(f"③ 推導細節（annual_detail）要放在「年度估計怎麼算的」點開處、排在算法清單最前面：{ad}")
        if tw.get("annMethod") != len(fr.get("annual_method") or []) or "年度估計怎麼算的" not in tw.get("annSummaries", []):
            f.append(f"③ 年度估計的算法清單 {tw.get('annMethod')} 條（應 {len(fr.get('annual_method') or [])}）、點開處 {tw.get('annSummaries')}")
        for bad in ("由交易比重換算", "接軌常數", "掛進"):
            if bad in tw["annHead"] or bad in tw["legend"]:
                f.append(f"③ 年度估計的常駐說明不應該出現行話「{bad}」")
    # ③ 滑過空白區塊的提示：沒有任何資料的月份不能寫「只有年度估計」
    tt, tp = res.get("twTips") or {}, exp["tip"]
    if tp["want"]:
        for i, t in zip(tp["none"], tt.get("none") or []):
            if tp["want"] not in t or "只有年度估計" in t:
                f.append(f"③ 外資 {exp['months'][i]} 的提示要寫「{tp['want']}」，不能寫「只有年度估計」：{t[-70:]!r}")
        if not tp["none"] or len(tt.get("none") or []) != len(tp["none"]):
            f.append(f"③ 找不到年度估計蓋不到的月份可以驗提示：{tp['none']}")
        if tp["ann"] is not None and (not tt.get("ann") or "年度估計，不是官方金額" not in tt["ann"] or "沒有資料（" in tt["ann"]):
            f.append(f"③ 外資 {exp['months'][tp['ann']]}（年度估計蓋得到）的提示要列年度估計、不寫沒有資料：{(tt.get('ann') or '')[-70:]!r}")
        if tp["first"] is not None and (not tt.get("first") or "沒有資料（" in tt["first"]):
            f.append(f"③ 外資 {exp['months'][tp['first']]}（月資料開始的第一個月）的提示不應該寫沒有資料：{(tt.get('first') or '')[-70:]!r}")
    if tp["closed"] is not None and "尚未開放" not in (tt.get("closed") or ""):
        f.append(f"③ 外資 {exp['months'][tp['closed']]}（制度上還沒開放）的提示要寫「尚未開放」：{(tt.get('closed') or '')[-70:]!r}")
    # 基準月和多數線不同的線：圖例與提示框寫出它自己的基準月
    for b in exp["bases"]:
        suffix = f"（{b['base']}＝100）"
        lg = (res.get("fx") or {}).get("legend", {}).get(b["key"])
        if lg is None or b["name"] + suffix != lg.strip():
            f.append(f"① {b['name']} 的圖例要寫出自己的基準月「{suffix}」（列標題寫的是 {b['common']}＝100）：{lg!r}")
        if suffix not in (res.get("fxTip") or {}).get(b["key"], ""):
            f.append(f"① {b['name']} 的提示框要寫出自己的基準月「{suffix}」：{(res.get('fxTip') or {}).get(b['key'], '')[-60:]!r}")
    if not exp["bases"]:
        f.append("① 資料裡沒有基準月不同的線，這項沒有測到（匯市的美元兌歐元應該是 1994-01）")
    for k, t in ((res.get("fx") or {}).get("legend") or {}).items():
        if not any(b["key"] == k for b in exp["bases"]) and "＝100" in t:
            f.append(f"① 基準月和多數線相同的線不用另外標：{k}：{t!r}")
    # 來源與資料品質：對帳用序列中文名、接著寫白話原因；不出現內部代碼、欄位路徑、檔名
    src, q = res.get("src"), exp["quality"]
    if not src:
        f.append("沒有「來源與資料品質」那個點開處")
    else:
        recon = q.get("recon") or []
        over = [x for x in recon if x["n_over"] > 0]
        names = "、".join("%s %d 個月" % (x["name"], x["n_over"]) for x in over)
        want_head = (f"和系統既有的月資料對帳（{q.get('recon_from', '')} 起、同一個月）：{len(recon)} 條序列裡，差超過 {q.get('recon_thr')}% 的有 {len(over)} 條"
                     + (f"（{names}）。" if over else "。"))
        if src.get("recon") != want_head:
            f.append(f"對帳那一行要用序列中文名：{src.get('recon')!r}，應為 {want_head!r}")
        want_noted = [dict(s=x["id"], t=f"{x['name']}：{x['note']}") for x in recon if x.get("note")]
        if src.get("noted") != want_noted or not want_noted:
            f.append(f"有原因說明的序列要各寫一行「名稱：後端的 note」：{src.get('noted')} ≠ {want_noted}")
        junk = re.findall(r"\.json|\[\]|\b(?:tw|events|quality|markets)\.[a-z_]+|\b(?:eq|fx)_[a-z0-9]+|\bb_us\w*|\bc_[a-z]+\b|\btwii \d", src.get("text") or "")
        if junk:
            f.append(f"「來源與資料品質」不應該出現欄位路徑、內部代碼或檔名：{junk[:6]}")
        if not src.get("closed"):
            f.append("「來源與資料品質」要預設收起來")
    # 互動
    for cid, hv in res["hover"].items():
        shown = hv["info"] if width < 560 else hv["tip"]
        if not shown or not any(ch.isdigit() for ch in shown) or not hv["cross"] or not hv["dots"]:
            f.append(f"[{cid}] 滑過圖沒有出現數字（{'圖下方固定那一塊' if width < 560 else '提示框'}）或十字線：{ {k: (v if not isinstance(v, str) else v[:30]) for k, v in hv.items()} }")
    if res["keys"] != exp["last"]:
        f.append(f"鍵盤 End、← 應該依序停在 {exp['last']}：{res['keys']}")
    # 整頁
    check_layout(f, "一開始", res.get("layout0") or {}, width)
    a = res.get("audit") or {}
    check_layout(f, "段的明細與事件明細都點開時", a, width)
    if a.get("badText"):
        f.append(f"畫面或 SVG 屬性有字面 null／undefined／NaN：{a['badText']}")
    if a.get("low"):
        f.append(f"對比不足（< {MIN_TEXT}）：{a['low']}")
    if a.get("texts", 0) < 300:
        f.append(f"量到的文字太少（{a.get('texts')}），對比檢查可能沒有跑")
    # 期間鈕：四顆都完整在視窗、卡片與工具列裡（390 寬時第 4 顆不能被切掉；沒選東西時與選了段之後字最長時各量一次）
    for tag, geo in (("一開始", res.get("chipGeo0")), ("選了一段、最後一顆字最長時", res.get("chipGeo6"))):
        for cid, g in (geo or {}).items():
            chips = g["chips"]
            if [c["r"] for c in chips] != ["all", "20", "10", "event"]:
                f.append(f"{tag} [{cid}] 期間鈕應有四顆（全期、近 20 年、近 10 年、所選…）：{[c['r'] for c in chips]}")
            for c in chips:
                lo = max(g["card"][0], g["tools"][0], 0) - 0.5
                hi = min(g["card"][1], g["tools"][1], g["vw"]) + 0.5
                if c["l"] < lo or c["rt"] > hi:
                    f.append(f"{tag} [{cid}] 期間鈕「{c['text']}」被切掉了（{c['l']:.0f}～{c['rt']:.0f}，可見範圍 {lo:.0f}～{hi:.0f}）")
            if g["clip"]:
                f.append(f"{tag} [{cid}] 期間鈕那一列還要橫向捲動才看得完")
    if not res.get("chipGeo6"):
        f.append("沒有量到「在時間軸上看」之後的期間鈕")
    # 選取線與事件虛線：不可以蓋住各列標題與圖例的字
    lo_ = res.get("lineOver") or {}
    if not lo_.get("n"):
        f.append("沒有量到選取線／事件虛線和列標題的上下關係（應該要有）")
    if lo_.get("bad") or not lo_.get("opaque", True):
        f.append(f"選取線或事件虛線蓋住了列標題與圖例（標題要有不透明底色、疊在線上面）：{(lo_.get('bad') or [])[:3]}、不透明 {lo_.get('opaque')}")
    # 「其他事件」開頭一句：離高點 0 與最遠的各看一個
    for i in cfg.get("leads") or []:
        want = gap_lead(by[i], ev["params"]["ep_lead_days"])
        if (res.get("leads") or {}).get(i) != want:
            f.append(f"其他事件 {i} 的開頭一句不對：{(res.get('leads') or {}).get(i)!r}，應為 {want!r}")
    if not cfg.get("leads"):
        f.append("沒有可以驗「其他事件」開頭一句的事件")
    # 鍵盤焦點：Enter／空白鍵之後焦點留在同一顆（或回到原本被選的那一列）
    kb = res.get("kb") or {}

    def same(what, d, **kw):
        if not d or not d["conn"] or any(d.get(k) != v for k, v in kw.items()):
            f.append(f"鍵盤焦點：{what}之後，焦點應該在 {kw}：{d}")
    same("按排序鈕「" + SORTS[2] + "」", kb.get("sort"), tag="button", s=SORTS[2], pressed="true", where="events")
    same("再按回排序鈕「" + SORTS[0] + "」（空白鍵）", kb.get("sortBack"), tag="button", s=SORTS[0], pressed="true", where="events")
    for cid in ("markets", "tw"):
        same(f"按 [{cid}] 的期間鈕「近 20 年」", kb.get("range_" + cid), tag="button", r="20", pressed="true", where=cid)
        same(f"再按回 [{cid}] 的「全期」（空白鍵）", kb.get("rangeBack_" + cid), tag="button", r="all", pressed="true", where=cid)
    pid = kb.get("pid")
    c1 = kb.get("circle") or {}
    same("用鍵盤選圓圈（①）", c1, tag="g", pressed="true", where="markets")
    if pid and pid not in (c1.get("ids") or "").split() or kb.get("circleOn") != [pid]:
        f.append(f"鍵盤選圓圈：選到的段應是 {pid}、焦點在含它的圓圈：{c1.get('ids')}、主表選取列 {kb.get('circleOn')}")
    same("按「取消選取」（①）", kb.get("cancel"), tag="button", row=pid, where="events", others=False)
    if "rowbtn" not in ((kb.get("cancel") or {}).get("cls") or "") or kb.get("cancelOn"):
        f.append(f"按「取消選取」後焦點應在原本被選那一列的按鈕、而且沒有任何選取列：{kb.get('cancel')}、選取列 {kb.get('cancelOn')}")
    same("用滑鼠點「取消選取」", kb.get("mouse"), tag="button", where="events", others=False)
    if kb.get("mouseOn") or abs((kb.get("mouseY1") or 0) - (kb.get("mouseY0") or 0)) > 1:
        f.append(f"用滑鼠點「取消選取」不可以讓頁面捲動（{kb.get('mouseY0')} → {kb.get('mouseY1')}）、也要真的取消（選取列 {kb.get('mouseOn')}）")
    pid2 = kb.get("pid2")
    c2_ = kb.get("circle2") or {}
    same("用鍵盤（空白鍵）選圓圈（③）", c2_, tag="g", pressed="true", where="tw")
    if pid2 and pid2 not in (c2_.get("ids") or "").split():
        f.append(f"鍵盤選圓圈（③）：焦點應在含 {pid2} 的圓圈：{c2_.get('ids')}")
    same("按「取消選取」（③）", kb.get("cancel2"), tag="button", row=pid2, where="events", others=False)
    if cfg["oth"]:
        same("選「其他事件」之後按「取消選取」", kb.get("cancelOth"), tag="button", row=cfg["oth"]["id"], where="events", others=True)
        if kb.get("cancelOthOpen"):
            f.append("按「取消選取」後，其他事件的明細應該收起來")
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
    sel = exp["sel"]
    print(f"期望（由 site.json 算）：① 線數 {exp['lines']}；② {exp['ev']['n_ep']} 段、圖上標記 {len(exp['top'])} 個、被選的段 {sel['id']}（跌 {pct(sel['dd_pct'])}、蒸發 {usd_sys(sel['loss_bn'])}、段內事件 {len(sel['events'])} 個）、"
          f"點開的段內事件 {cfg['ev']}、其他事件 {len(exp['others'])} 個（點開 {(cfg['oth'] or {}).get('id')}）、另外點開的段 {cfg['kinds']}；"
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
                except (KeyError, TypeError, StopIteration, AttributeError, IndexError) as e:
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
                print(("  PASS " if not f else "  FAIL ") + f"{name}：主表 {len(res.get('order0') or [])} 列｜標記 {geo.get('marks')} 個圓圈（{sum(len(m['ids']) for m in geo.get('mk') or [])} 段）｜"
                      f"最低對比 {au.get('minC', 0):.2f}（{au.get('texts')} 處）｜頁寬 {au.get('sw')}／{au.get('cw')}"
                      + (f"｜補畫 {res['nudges']} 次" if res.get("nudges") else "") + ("" if not f else "  ← " + "；".join(f[:8]) + (f"…（共 {len(f)} 項）" if len(f) > 8 else "")))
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
