#!/usr/bin/env python3
"""網頁測試：「時間軸」分頁（web/js/21-longview.js；資料 data/longview/site.json，延後載入鍵 longview）。
2026-12-05 規格 X：分頁改成「一眼看得懂」的版本（八張小倍數圖＋灰色直帶、排行長條＋小卡、說明收到最下面），這支測試跟著重寫。
在 file／http 兩種模式、390／1280 寬、亮／暗色下檢查（期望值一律由這支測試自己從 site.json 算）：
  1. 版面：分頁標題與一句話說明、三張卡的標題；① 四張小圖（股、債、匯、商品）、③ 四張小圖（加權指數、外資、新台幣、融資），
     股市預設 S&P 500＋台灣加權、債市預設美國 10 年＋2 年殖利率、其他只有主線（2026-12-10 會議），八張圖的繪圖區左右邊界一樣（月份上下對齊）、每張都有年份；
  2. 資料到圖：每張圖的折線每一點、外資每根長條（正負分色）、年度估計方塊（12 個月寬、高＝全年÷12），都用「格線＋刻度字」擬合出的刻度對回 site.json；
     灰色直帶＝名次（占全球 GDP）前 10 名的段，一個不多一個不少，x 起訖對得上高點／谷底日；名次標在每組最上面那張圖、數字＝名次、圓圈在直帶正上方；
  3. 標題列：每張圖左上角「市場名＋主線名＋最新月份＋數字＋口徑」逐字等於由 JSON 算的；方向（往上＝新台幣貶值）寫在圖上；
  4. 看得見：主線顏色與線寬、直帶與被選直帶、外資長條正負兩色、排行長條；亮暗兩個主題各量一次再互相比；
  5. ② 排行：一列一段、預設全部 25 列、順序＝名次（占全球 GDP）；每列的名次、年份、段名、數字、跌幅、長條長度、「進行中」逐列對 JSON；
     切換「蒸發市值」「跌幅（%）」：順序、長條長度、數字跟著換，再切回；排法下方兩行灰字（三種排法的缺點、排名用全球股市）；
     表頭的行數：不依名次排時第一格「GDP 名次」最多折兩行，其餘每一格一行；表頭的字不互相疊、不超出表頭；
     三種排法的右邊兩格表頭與每一列的欄位位置相同（放寬的只有表頭第一欄，沒有擠到別的欄）；整頁不橫捲；
  5b. 債市（2026-12-10 會議 T3／T4）：圖上方常駐灰字、標題列「殖利率（%）— 線往上＝債券價格跌」、「看價格方向」把縱軸上下顛倒並記住；
     小卡「更多」的同期變動有美國 2 年、殖利率寫「升／降 x 個百分點（債券價格跌／漲）」（名稱已有「殖利率」不再重複）；①③ 提示列「只看這一段」一鍵縮放；
  5c. ②½ 一段展開（T5）：在 ② 與 ③ 之間；預設第 1 名、和 ② 雙向同步；11 張小圖的一句、沒有資料的說明、折線點數／長條根數、高點低點標示、時間標籤；
     ② 有日線同期變動的標的，那一句的數字必須和 ② 的同期變動（台灣加權＝小卡「台股同期」）是同一個數字（check_zm_daily，期望值照 ② 的寫法組）；
     其他標的用月資料、標明是月底或月平均；兩種算法的灰字常駐；最上面一句（漲最多、跌最多、殖利率）用同一批數字；
     1990 年以前的段只寫一句、不擺空框；小圖的字不互相蓋住、不超出圖（zmGeo）；另兩格把 25 段逐段展開全部檢查（CFG.zmAll）；
  6. 互動：點一列展開小卡（6 個數字、最多 3 個事件、「更多」預設關），八張圖的那條直帶變成被選的顏色；「在時間軸上看」把八張圖切到高點前 1 年～谷底後 2 年；
     滑鼠移到一張圖：八張圖同一個月出現直線、左上角的數字一起換成那個月的值，移開回到最新；鍵盤左右鍵也會動；
     點 ③ 圖上的直帶、點名次圓圈＝選那一段；加線（打開一條、記在瀏覽器、再關掉）；小卡「更多」裡的段內事件與事件虛線；其他事件表與「在時間軸上看」；
     進行中、1990 年以前、沒有段內事件的段點開後的說明；取消選取後圖上的標示消失；
  7. 最下面「資料來源、規則與限制」預設關閉，裡面的限制與規則逐句等於 JSON；所有點開處打開之後整頁仍不橫向捲動；
  8. 沒有 JS 錯誤、沒有字面 null／undefined／NaN、390 寬整頁不橫向捲動、文字對比 ≥ 4.5；
  9. 另外幾輪：記住設定（排法 lng:rank、期間、加線、看價格方向）、排程（凍結 new Date()；恰好一列「本週」、「已討論」＝設定的段）、固定樣本（tests/fixtures/longview_site.json.gz）、
     欄位值互不相同的資料、資料載入失敗（找不到／內容壞掉：寫「資料載入失敗」、有「再試一次」、按了之後畫回來）。
等待一律等「畫面屬於目標狀態」；停滯超過 1.2 秒就直接呼叫圖的 _render()（無頭虛擬時間下 requestAnimationFrame 偶爾不觸發），並印出補畫次數。
只用標準庫＋一個無頭 Chromium；找瀏覽器與注入方式沿用 tests/test_news_tab.py。

用法：python3 tests/test_longview_tab.py [--root 專案根目錄] [--jobs N] [--save-fixture]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面／沒有 site.json（沒有測）。
"""
import argparse
import calendar
import concurrent.futures as cf
import copy
import datetime as dt
import functools
import gzip
import http.server
import json
import math
import pathlib
import re
import shutil
import sys
import tempfile
import threading
from decimal import ROUND_HALF_UP, Decimal

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

ROOT = T.ROOT
MIN_TEXT = 4.5
BANDN, EVN = 10, 3            # 和 21-longview.js 的 LNG_BANDN／LNG_EVN 相同
SORTS = ("gdp", "loss", "dd")     # 和 21-longview.js 的 LNG_SORTS 同順序（2026-12-10 會議：預設占全球 GDP，另加跌幅）
SORT_LAB = {"gdp": "占全球 GDP", "loss": "蒸發市值", "dd": "跌幅（%）"}
MULTI = ("equity", "bond")        # 這兩張圖照資料的 on 預設畫兩條線（LNG_MULTI）
BOND_NOTE = "債市這裡畫的是殖利率，不是價格：殖利率漲＝債券價格跌。股市跌時殖利率常常下降＝大家搶買債券，債券價格漲。"
BOND_AXIS, BOND_AXIS_INV = "殖利率（%）— 線往上＝債券價格跌", "殖利率（%），上下顛倒 — 線往上＝殖利率降＝債券價格漲"
SORT_WEAK = "三種排法各有缺點：蒸發市值會被市值本身變大（含借來的錢）灌水、偏向近年；占全球 GDP 修正了經濟規模，但市值裡仍有槓桿；跌幅只看指數跌了幾 %、不管規模。"
RANK_SCOPE = "排名用全球股市（MSCI World／ACWI 算的全球市值）；上面 ① 與下面的圖只畫美股與台股。"
ZM_IDS = ("spx", "twii", "us2y", "us10y", "dxy", "usdtwd", "brent", "gold", "copper", "foreign", "margin")
ZM_PRE, ZM_POST = 6, 12
BMIN = 2.5                    # 直帶最窄的寬度（px）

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
  try { var SEED = __SEED__; for (var sk in SEED) localStorage.setItem(sk, SEED[sk]); } catch (e) {}
  __FREEZE__
  try { history.replaceState(null, "", "#long"); } catch (e) { location.hash = "#long"; }
  document.addEventListener("DOMContentLoaded", function () { document.documentElement.classList.remove("gfd-locked"); });
  var out = { nudges: 0, timeouts: [] }, T0 = Date.now();
  function $(s, r) { return (r || document).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }
  function txt(el) { return el ? el.textContent : null; }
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
  function waitFor(name, cond, cb0) {
    var t1 = Date.now(), nudged = false;
    var cb = function () { try { cb0(); } catch (e) { errs.push("probe（" + name + " 之後）: " + e.message); finish(); } };   // 探針自己出錯也要交出結果
    (function w() {
      var ok = false; try { ok = !!cond(); } catch (e) { ok = false; }
      if (ok) return setTimeout(cb, 30);
      if (Date.now() - T0 > 25500) { out.timeouts.push(name + "（總時間用完）"); out.cut = out.cut || name; return finish(); }   // 虛擬時間預算 30 秒：用完前把量到的交出來
      var el = Date.now() - t1;
      if (el > 6000) { out.timeouts.push(name); return cb(); }
      if (el > 1200 && !nudged) {
        nudged = true;
        ["markets", "tw"].forEach(function (id) { var p = plot(id); if (p && typeof p._render === "function") { p._render(); out.nudges++; } });
      }
      setTimeout(w, 60);
    })();
  }
  function panels(id) { return $$(".lng-panel", plot(id)); }
  function rkRows() { return $$("#tab-long .lng-rank > .lng-rk-r"); }
  function order() { return rkRows().map(function (r) { return r.getAttribute("data-id"); }); }
  // 一個元素裡的字實際佔的範圍與行數（用字的外框量，不是格子的外框：字比格子寬時會溢出去）
  function inkOf(el) {
    var r = document.createRange(); r.selectNodeContents(el);
    var tops = [], l = Infinity, rt = -Infinity, bx = el.getBoundingClientRect();
    Array.prototype.forEach.call(r.getClientRects(), function (b) {
      if (!(b.width > 0)) return;
      if (!tops.some(function (t) { return Math.abs(t - b.top) < 3; })) tops.push(b.top);
      l = Math.min(l, b.left); rt = Math.max(rt, b.right);
    });
    return { t: el.textContent, lines: tops.length, l: l, r: rt, boxL: bx.left, boxR: bx.right, h: bx.height };
  }
  function rank() {
    var l = $("#tab-long .lng-rank"), hdEl = l ? $(".lng-rk-hd", l) : null, b0 = l ? $(".lng-rk-r > .lng-rk-b", l) : null;
    return { sort: l ? l.getAttribute("data-sort") : null, hd: l ? $$(".lng-rk-hd > span", l).map(txt) : null, cap: l ? $$(".lng-rk-cap", l).map(txt) : null,
      // 表頭每一格的字佔幾行、左右到哪裡；表頭自己的左右；第一列每一欄的左右（看欄位有沒有被擠到）；整頁寬
      hdG: hdEl ? $$(":scope > span", hdEl).map(inkOf) : null,
      hdBox: hdEl ? (function () { var b = hdEl.getBoundingClientRect(); return { l: b.left, r: b.right, h: b.height }; })() : null,
      cols: b0 ? [".lng-rk-n", ".lng-rk-t", ".lng-rk-bar", ".lng-rk-v", ".lng-rk-dd"].map(function (c) { var e = $(c, b0), b = e ? e.getBoundingClientRect() : null; return b ? [c, b.left, b.right] : [c, null, null]; }) : null,
      page: { sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth), cw: document.documentElement.clientWidth },
      rows: rkRows().map(function (r) {
        var b = $(".lng-rk-b", r), i = $(".lng-rk-bar i", r), v = $(".lng-rk-v", r);
        return { id: r.getAttribute("data-id"), n: txt($(".lng-rk-n", b)), y: txt($(".lng-rk-y", b)), nm: txt($(".lng-rk-nm", b)), v: txt(v), vk: v ? v.getAttribute("data-f") : null,
          dd: txt($(".lng-rk-dd", b)), bar: i ? parseFloat(i.style.width) : null, barPx: i ? i.getBoundingClientRect().width : null, open: !!$(".lng-open-pill", b),
          wk: txt($(".lng-wk", b)) || "", now: $$(".lng-now", b).length, done: $$(".lng-done", b).length, on: r.classList.contains("lng-on"),
          exp: b.getAttribute("aria-expanded"), tag: b.tagName, label: b.getAttribute("aria-label") };
      }) };
  }
  function calib(g) {
    var labs = $$("text.lng-tk", g).map(function (t) { return { y: Number(t.getAttribute("y")) - 3.6, s: t.textContent }; });
    return $$("line.lng-grid, line.lng-zero", g).map(function (l) {
      var y = Number(l.getAttribute("y1")), m = labs.filter(function (x) { return Math.abs(x.y - y) < 0.05; })[0];
      return [y, m ? m.s : null, l.getAttribute("class")];
    });
  }
  function parseLine(d) { var o = [], re = /[ML]([-\d.]+),([-\d.]+)/g, m; while ((m = re.exec(d))) o.push([Number(m[1]), Number(m[2])]); return o; }
  function parseBars(d) { var o = [], re = /M([-\d.]+),([-\d.]+)V([-\d.]+)h([-\d.]+)V/g, m; while ((m = re.exec(d))) o.push([Number(m[1]), Number(m[2]), Number(m[3]), Number(m[4])]); return o; }
  function head(pn) {
    var t = $(".lng-p-t", pn);
    return { mk: txt($(".lng-p-mk", t)), nm: txt($(".lng-p-nm", t)), m: txt($(".lng-p-m", t)), n: txt($(".lng-p-n", t)), note: txt($(".lng-p-note", t)), hint: txt($(".lng-p-hint", t)), vk: ($(".lng-p-v", t) || { getAttribute: function () { return null; } }).getAttribute("data-k"),
      add: (function () { var b = $(".lng-add", pn); return b ? { t: b.textContent, exp: b.getAttribute("aria-expanded") } : null; })(),
      xs: $$(".lng-p-xi", pn).map(function (x) { return { k: x.getAttribute("data-k"), t: x.textContent }; }) };
  }
  function chart(id) {
    var p = plot(id);
    return { i0: Number(p.dataset.i0), i1: Number(p.dataset.i1), panels: panels(id).map(function (pn) {
      var svg = $("svg.lng-svg", pn), g = svg.firstElementChild, hit = $("rect.hit", svg), hb = hit.getBoundingClientRect();
      return { id: pn.getAttribute("data-panel"), head: head(pn), pre: txt($(":scope > .lng-pre", pn)),
        binv: $$(".lng-binv .chip", pn).map(function (c) { return [c.getAttribute("data-v"), c.getAttribute("aria-pressed"), c.textContent]; }), hx: Number(hit.getAttribute("x")), hw: Number(hit.getAttribute("width")), hl: Math.round(hb.left * 10) / 10, hpw: Math.round(hb.width * 10) / 10,
        vbw: Number((svg.getAttribute("viewBox") || "0 0 0 0").split(" ")[2]),
        cal: calib(g), lines: $$("path.lng-line", g).map(function (pa) { return { k: pa.getAttribute("data-k"), main: pa.classList.contains("lng-main"), pts: parseLine(pa.getAttribute("d") || "") }; }),
        bars: $$("path.lng-bars", g).map(function (pa) { return { k: pa.getAttribute("data-k"), sign: pa.classList.contains("lng-pos") ? "+" : pa.classList.contains("lng-neg") ? "-" : "?", segs: parseBars(pa.getAttribute("d") || "") }; }),
        est: $$("rect.lng-est", g).map(function (e) { return { y: Number(e.getAttribute("data-y")), q: e.classList.contains("lng-est-q"), sign: e.classList.contains("lng-pos") ? "+" : "-", r: ["x", "y", "width", "height"].map(function (a) { return Number(e.getAttribute(a)); }) }; }),
        qs: $$("text.lng-q", g).length,
        bands: $$("rect.lng-band", g).map(function (b) { return { id: b.getAttribute("data-id"), x: Number(b.getAttribute("x")), w: Number(b.getAttribute("width")), on: b.classList.contains("lng-band-on") }; }),
        labs: $$(".lng-lab", svg).map(function (l) { var c = $("circle", l); return { id: l.getAttribute("data-id"), cx: Number(c.getAttribute("cx")), t: txt($("text", l)), on: l.classList.contains("lng-lab-on"), pressed: l.getAttribute("aria-pressed") }; }),
        dir: $$("text.lng-dir", g).map(txt), gapT: $$("text.lng-gap-t", g).map(txt), yrs: $$("text.lng-yr", g).map(txt),
        ev: $$("line.lng-ev-line", g).map(function (l) { return { id: l.getAttribute("data-id"), x: Number(l.getAttribute("x1")) }; }),
        x: (function () { var l = $("line.lng-x", g); return l && l.getAttribute("visibility") === "visible" ? Number(l.getAttribute("x1")) : null; })() };
    }) };
  }
  function heads(id) { return panels(id).map(function (pn) { return head(pn); }); }
  function xpos(id) { return panels(id).map(function (pn) { var l = $("line.lng-x", pn); return l && l.getAttribute("visibility") === "visible" ? Number(l.getAttribute("x1")) : null; }); }
  function clientXOf(pn, x) { var svg = $("svg.lng-svg", pn), r = svg.getBoundingClientRect(), W = Number(svg.getAttribute("viewBox").split(" ")[2]); return r.left + x * r.width / W; }
  function hitOf(pn) { return $("rect.hit", pn); }
  function ptr(el, type, cx) { var r = el.getBoundingClientRect(); el.dispatchEvent(new PointerEvent(type, { bubbles: true, clientX: cx, clientY: r.top + r.height / 2, pointerType: "mouse" })); }
  function clickAt(el, cx) { var r = el.getBoundingClientRect(); el.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: cx, clientY: r.top + r.height / 2, detail: 1 })); }
  function monthX(pn, i) { var h = hitOf(pn), p = pn.closest(".lng-plot"), i0 = Number(p.dataset.i0), i1 = Number(p.dataset.i1); return Number(h.getAttribute("x")) + (i - i0 + 0.5) / (i1 - i0 + 1) * Number(h.getAttribute("width")); }
  function selNote(id) { var n = $(".lng-selnote", plot(id).parentElement); return n && !n.hidden ? n.textContent : null; }
  function chips() { return $$("#lng-markets .lng-range .chip").map(function (c) { return [c.getAttribute("data-r"), c.getAttribute("aria-pressed"), c.textContent]; }); }
  function stateOf() {
    var o = {};
    ["markets", "tw"].forEach(function (id) {
      var p = plot(id);
      o[id] = { i0: Number(p.dataset.i0), i1: Number(p.dataset.i1), on: $$("rect.lng-band-on", p).map(function (b) { return b.getAttribute("data-id"); }),
        onBands: $$("rect.lng-band-on", p).map(function (b) { return [Number(b.getAttribute("x")), Number(b.getAttribute("width"))]; }),
        labOn: $$(".lng-lab-on", p).map(function (b) { return b.getAttribute("data-id"); }), ev: $$("line.lng-ev-line", p).map(function (l) { return l.getAttribute("data-id"); }),
        evX: $$("line.lng-ev-line", p).map(function (l) { return Number(l.getAttribute("x1")); }),
        hx: Number($("rect.hit", p).getAttribute("x")), hw: Number($("rect.hit", p).getAttribute("width")), note: selNote(id), panels: panels(id).length };
    });
    o.chips = chips();
    return o;
  }
  function epc() {
    var d = $("#tab-long .lng-epc");
    if (!d) return null;
    var f = {}; $$("[data-p]", d).forEach(function (e) { if (!(e.getAttribute("data-p") in f)) f[e.getAttribute("data-p")] = e.textContent; });
    var more = $(":scope > details.lng-epc-x", d);
    return { id: d.getAttribute("data-id"), h4: txt($(".lng-d-h h4", d)), tags: $$(".lng-d-h .tag, .lng-d-h .pill", d).map(txt), openNote: txt($(":scope > .lng-open-note", d)),
      tiles: $$(":scope > .stat-tiles .stat-tile", d).map(function (t) { return { l: txt($(".st-l", t)), v: txt($(".st-v", t)), s: txt($(".st-s", t)) }; }),
      f: f, evh: txt($(":scope > .lng-epc-evh", d)), evs: $$(":scope > .lng-epc-ev > li", d).map(function (li) { return { id: li.getAttribute("data-id"), t: li.textContent }; }),
      evMore: txt($(":scope > .lng-epc-more", d)), noev: txt($(":scope > .lng-noev", d)), go: !!$(":scope > .lng-d-act .lng-go", d), na: txt($(":scope > .lng-d-act .lng-d-na", d)),
      more: more ? { sum: txt($("summary", more)), open: more.open } : null, mv: $$(".lng-move", d).map(function (m) { return [m.getAttribute("data-m"), txt($("b", m))]; }), row: (function () { var r = d.closest(".lng-rk-r"); return r ? r.getAttribute("data-id") : null; })(),
      afterRow: !!d.previousElementSibling && d.previousElementSibling.classList.contains("lng-rk-b") };
  }
  function evd() { return $("#tab-long .lng-evd"); }
  // ②½ 一段展開
  // 一張小圖的字有沒有互相蓋住／超出圖：橫軸時間標籤兩兩之間、高點低點的字和縱軸數字之間、字要在 svg 裡面
  function zmGeo(svg) {
    var sb = svg.getBoundingClientRect(), bx = function (e) { var b = e.getBoundingClientRect(); return { l: b.left, r: b.right, t: b.top, b: b.bottom, s: txt(e) }; };
    var hit = function (p, q, pad) { return p.l < q.r + pad && q.l < p.r + pad && p.t < q.b && q.t < p.b; };
    var xs = $$("text.xtime", svg).map(bx), mk = $$("text.lng-zm-mt", svg).map(bx), tk = $$("text.lng-zm-tk", svg).map(bx), g = { xOver: [], mkOver: [], out: [] };
    for (var i = 1; i < xs.length; i++) if (hit(xs[i - 1], xs[i], 3)) g.xOver.push(xs[i - 1].s + "|" + xs[i].s);
    mk.forEach(function (m) { tk.forEach(function (k) { if (hit(m, k, 0)) g.mkOver.push(m.s + "|" + k.s); }); mk.forEach(function (m2) { if (m2 !== m && m.s < m2.s && hit(m, m2, 0)) g.mkOver.push(m.s + "|" + m2.s); }); });
    xs.concat(mk, tk).forEach(function (e) { if (e.l < sb.left - 0.5 || e.r > sb.right + 0.5 || e.t < sb.top - 0.5) g.out.push(e.s); });
    return g;
  }
  function zm() {
    var c = document.getElementById("lng-zoom");
    if (!c) return null;
    var ld = $(".lng-zm-lead", c);
    return { h: txt($(".card-h h3", c)), sel: ($(".lng-zm-sel", c) || {}).value, opts: $$(".lng-zm-sel option", c).map(function (o) { return o.value; }),
      sum: txt($(".lng-zm-sum", c)), leadId: ld ? ld.getAttribute("data-id") : null, why: txt($(".lng-zm-why", c)), how: txt($(".lng-zm-how", c)), go: !!$(".lng-zm-go", c),
      none: txt($(".lng-zm-none", c)), perWrap: (function () { var e = $(".lng-zm-per", c); if (!e) return null; var r = e.getClientRects(); return r.length; })(),
      afterEvents: !!c.previousElementSibling && c.previousElementSibling.id === "lng-events", beforeTw: !!c.nextElementSibling && c.nextElementSibling.id === "lng-tw",
      cells: $$(".lng-zm-c", c).map(function (x) {
        var svg = $("svg.lng-zm-svg", x), pa = svg ? $("path.lng-zm-line", svg) : null;
        return { t: x.getAttribute("data-t"), h: txt($(".lng-zm-h", x)), s: txt($(".lng-zm-s", x)), ss: $$(".lng-zm-s", x).map(txt), v: txt($(".lng-zm-v", x)),
          vh: ($(".lng-zm-v", x) || { getAttribute: function () { return null; } }).getAttribute("data-how"), empty: !!$(".lng-zm-empty", x), svg: !!svg, geo: svg ? zmGeo(svg) : null,
          dn: txt($(".lng-zm-dnote", x)), yrs: svg ? $$("text.xtime", svg).map(txt) : [], marks: svg ? $$("text.lng-zm-mt", svg).map(txt) : [], nMark: svg ? $$("line.lng-zm-mark", svg).length : 0,
          pts: pa ? parseLine(pa.getAttribute("d") || "").length : null, bars: svg ? $$("path.lng-zm-bars", svg).map(function (b) { return parseBars(b.getAttribute("d") || "").length; }) : [] };
      }) };
  }
  function layout() {
    var t = tab(), a = { wide: [], tblScroll: [], cover: [] };
    a.sw = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth); a.cw = document.documentElement.clientWidth;
    $$("*", t).forEach(function (el) {
      var b = el.getBoundingClientRect();
      if (!b.width || b.right <= window.innerWidth + 1) return;
      for (var e = el.parentElement; e && e !== document.body; e = e.parentElement) { var ov = getComputedStyle(e).overflowX; if (ov === "auto" || ov === "scroll" || ov === "hidden") return; }
      if (a.wide.length < 6) a.wide.push(el.tagName + "." + (el.getAttribute("class") || "") + " right=" + Math.round(b.right));
    });
    $$("#tab-long .tbl-wrap", t).filter(vis).forEach(function (w) {
      var c = (w.firstElementChild && w.firstElementChild.getAttribute("class")) || "";
      if (/lng-nums-t|lng-src|lng-ann-tbl/.test(c)) return;
      if (w.scrollWidth > w.clientWidth + 1 && a.tblScroll.length < 6) a.tblScroll.push(c + " " + w.scrollWidth + ">" + w.clientWidth);
    });
    // 排行每一列的格子不可以互相蓋住；數字與跌幅要在列裡
    rkRows().filter(vis).forEach(function (r) {
      var b = $(".lng-rk-b", r), bb = b.getBoundingClientRect();
      var cs = [".lng-rk-n", ".lng-rk-t", ".lng-rk-bar", ".lng-rk-v", ".lng-rk-dd"].map(function (s) { return $(s, b).getBoundingClientRect(); });
      for (var i = 0; i < cs.length; i++) {
        if ((cs[i].right > bb.right + 1 || cs[i].left < bb.left - 1) && a.cover.length < 4) a.cover.push(r.getAttribute("data-id") + " 第 " + (i + 1) + " 格超出列");
        for (var j = i + 1; j < cs.length; j++) {
          var ox = Math.min(cs[i].right, cs[j].right) - Math.max(cs[i].left, cs[j].left), oy = Math.min(cs[i].bottom, cs[j].bottom) - Math.max(cs[i].top, cs[j].top);
          if (ox > 1.5 && oy > 1.5 && a.cover.length < 4) a.cover.push(r.getAttribute("data-id") + " 第 " + (i + 1) + "、" + (j + 1) + " 格");
        }
      }
    });
    $$("#tab-long tr.lng-evt-r", t).filter(vis).forEach(function (tr) {
      var bs = $$(":scope > td", tr).filter(vis).map(function (td) { return td.getBoundingClientRect(); });
      for (var i = 0; i < bs.length; i++) for (var j = i + 1; j < bs.length; j++) {
        var ox = Math.min(bs[i].right, bs[j].right) - Math.max(bs[i].left, bs[j].left), oy = Math.min(bs[i].bottom, bs[j].bottom) - Math.max(bs[i].top, bs[j].top);
        if (ox > 1.5 && oy > 1.5 && a.cover.length < 4) a.cover.push(tr.getAttribute("data-id") + " 事件表第 " + (i + 1) + "、" + (j + 1) + " 格");
      }
    });
    return a;
  }
  function audit() {
    var t = tab(), a = layout(); a.low = []; a.minC = 99;
    var bad = (t.textContent.match(/\b(null|undefined|NaN)\b/g) || []);
    $$("svg *", t).forEach(function (el) {
      for (var i = 0; i < el.attributes.length; i++) { var v = el.attributes[i].value; if (/NaN|undefined|null/.test(v) && bad.length < 6) bad.push(el.tagName + "@" + el.attributes[i].name + "=" + v.slice(0, 30)); }
    });
    $$("[style]", t).forEach(function (el) { var v = el.getAttribute("style"); if (/NaN|undefined|null/.test(v) && bad.length < 6) bad.push(el.tagName + "@style=" + v.slice(0, 40)); });
    a.badText = bad.slice(0, 6);
    var seen = 0;
    $$("svg text, h2, h3, h4, h5, p, li, td, th, span, b, button, q, a, summary, .st-l, .st-v, .st-s", t).forEach(function (el) {
      if (!vis(el)) return;
      var own = Array.prototype.some.call(el.childNodes, function (n) { return n.nodeType === 3 && n.textContent.trim(); });
      if (!own) return;
      if (el.closest('[aria-pressed="false"].chip.lng-add-c, :disabled')) return;
      var cs = getComputedStyle(el), isSvg = el instanceof SVGElement;
      var fg = lum(isSvg ? cs.fill : cs.color); if (!fg) return;
      var bg;
      if (isSvg && el.classList.contains("lng-on-fill")) { var prev = el.previousElementSibling, pl = prev && lum(getComputedStyle(prev).fill); bg = pl ? pl.L : bgOf(el); }
      else bg = bgOf(el);
      var rt = ratio(fg.L, bg); seen++;
      if (rt < a.minC) a.minC = rt;
      if (rt < __MIN__ && a.low.length < 8) a.low.push(el.tagName + "." + (el.getAttribute("class") || "") + " " + rt.toFixed(2) + " 「" + el.textContent.trim().slice(0, 14) + "」");
    });
    a.texts = seen;
    a.bodyL = lum(getComputedStyle(document.body).backgroundColor).L;
    return a;
  }
  function rgb(c) { var e = document.createElement("i"); e.style.color = c; document.body.appendChild(e); var v = getComputedStyle(e).color; e.remove(); return v; }
  function rootVar(n) { return rgb(getComputedStyle(document.documentElement).getPropertyValue(n)); }
  function alpha(c) { var m = String(c).match(/rgba?\(([^)]+)\)/); if (!m) return c === "transparent" ? 0 : 1; var p = m[1].split(/[ ,\/]+/).filter(Boolean); return p.length > 3 ? parseFloat(p[3]) : 1; }
  function visuals() {
    var o = { lines: {}, bars: {}, bands: [], bandOn: [], est: [], rkBar: [], vars: {} };
    $$("#tab-long path.lng-line").forEach(function (p) { var cs = getComputedStyle(p); o.lines[p.getAttribute("data-k")] = { stroke: cs.stroke, w: parseFloat(cs.strokeWidth), op: parseFloat(cs.opacity), main: p.classList.contains("lng-main") }; });
    $$("#tab-long path.lng-bars").forEach(function (p) { var cs = getComputedStyle(p); o.bars[p.classList.contains("lng-pos") ? "pos" : "neg"] = { fill: cs.fill, op: parseFloat(cs.opacity) }; });
    $$("#tab-long rect.lng-band").slice(0, 40).forEach(function (b) { var cs = getComputedStyle(b); (b.classList.contains("lng-band-on") ? o.bandOn : o.bands).push({ fill: cs.fill, op: parseFloat(cs.opacity), w: Number(b.getAttribute("width")) }); });
    $$("#tab-long rect.lng-est").slice(0, 3).forEach(function (b) { var cs = getComputedStyle(b); o.est.push({ stroke: cs.stroke, fill: cs.fill, q: b.classList.contains("lng-est-q") }); });
    $$("#tab-long .lng-rk-bar i").slice(0, 5).forEach(function (i) { var cs = getComputedStyle(i); o.rkBar.push({ bg: cs.backgroundColor, a: alpha(cs.backgroundColor), h: i.getBoundingClientRect().height }); });
    ["--s1", "--s2", "--s3", "--s6", "--s7", "--s9", "--s10", "--s11", "--up", "--down", "--accent", "--ink", "--surface"].forEach(function (v) { o.vars[v] = rootVar(v); });
    return o;
  }
  function press(el, key) { el.dispatchEvent(new KeyboardEvent("keydown", { key: key, bubbles: true, cancelable: true })); }
  function plain(html) { var d = document.createElement("div"); d.innerHTML = html; return d.textContent; }
  function clickSel(sel) { var el = $(sel); if (el) el.click(); return !!el; }
  function rowBtn(id) { return $('#tab-long .lng-rk-r[data-id="' + id + '"] > .lng-rk-b'); }
  function selectEp(id, name, cb) { var b = rowBtn(id); if (b) b.click(); waitFor(name, function () { var d = epc(); return d && d.id === id; }, cb); }
  function foot() { return $$("#tab-long details.lng-foot")[0] || null; }
  var steps = [
    function (next) {   // 0. 基本
      out.ver = !!$("#tab-long .lng-rank");
      out.head = { h2: txt($("#tab-long .tab-head h2")), p: txt($("#tab-long .tab-head p")) };
      out.cards = ["lng-markets", "lng-events", "lng-tw"].map(function (id) { var c = document.getElementById(id); return c ? { h: txt($(".card-h h3", c)), sub: txt($(".card-sub", c)) } : null; });
      out.chart0 = { markets: chart("markets"), tw: chart("tw") };
      out.rank0 = rank();
      out.chips0 = chips();
      out.sortChips = $$("#lng-events .lng-sort .chip").map(function (c) { return [c.getAttribute("data-s"), c.getAttribute("aria-pressed"), c.textContent]; });
      out.gray2 = $$("#lng-events .lng-gray").map(txt);
      out.zm0 = zm();
      var ob = $("#tab-long details.lng-others");
      out.others0 = ob ? { sum: txt($("summary", ob)), open: ob.open, inCard: !!ob.closest("#lng-events") } : null;
      var f = foot();
      out.foot0 = f ? { sum: txt($("summary", f)), open: f.open, last: !f.closest(".span-12").nextElementSibling, insideCard: !!f.closest(".card") } : null;
      out.detailsOutside = $$("#tab-long details").filter(function (d) { return d.open; }).length;
      out.vis0 = visuals();
      out.audit0 = audit();
      out.lim = $$("#tab-long .lng-limits, #tab-long details.lim-fold").length;
      // 資料不見時的訊息（拿一個沒掛在頁面上的容器畫畫看）
      out.empty = (function () {
        var keep = GFD.longview, box = document.createElement("div");
        try { GFD.longview = null; TABS.long(box); return box.textContent; } catch (e) { return "ERR " + e.message; } finally { GFD.longview = keep; }
      })();
      // 最下面的點開處：打開看內容（再關起來）
      if (f) {
        f.open = true;
        out.foot = { lim: $$(".lng-f-lim > li", f).map(txt), rules: $$(".lng-f-rules > li", f).map(txt), basis: txt($(".lng-basis", f)), twNotes: $$(".lng-tw-notes > li", f).map(txt),
          recon: txt($(".lng-recon", f)), reconN: $$(".lng-recon-n", f).map(txt), srcRows: $$("table.lng-src tbody tr", f).length, ann: $$("table.lng-ann-tbl tbody tr", f).length,
          annDetail: txt($(".lng-ann-detail", f)), xcheck: $$(".lng-xcheck", f).map(txt), heads: $$(".lng-f-h", f).map(txt), nums: $$("details.lng-nums", f).length, visible: vis($(".lng-f-lim", f)) };
        f.open = false;
      }
      next();
    },
    function (next) {   // 1. 滑鼠移到 ① 第一張圖：八張圖同一個月出現直線、數字一起換；移開回到最新
      var pn = panels("markets")[0], i = CFG.hoverI, h = hitOf(pn);
      ptr(h, "pointermove", clientXOf(pn, monthX(pn, i)));
      waitFor("hover", function () { return heads("tw")[0].m === CFG.months[i]; }, function () {
        out.hover = { markets: heads("markets"), tw: heads("tw"), xm: xpos("markets"), xt: xpos("tw") };
        var pn2 = panels("markets")[0];      // 等待中可能補畫過（舊的元素已經不在頁面上）：重新找
        ptr(hitOf(pn2), "pointerleave", clientXOf(pn2, monthX(pn2, i)));
        waitFor("hover-off", function () { return /^最新/.test(heads("tw")[0].m); }, function () {
          out.hoverOff = { markets: heads("markets"), tw: heads("tw"), xm: xpos("markets"), xt: xpos("tw") };
          // ③ 外資那張圖：年度估計那幾年與年度估計之後沒有資料的月份
          var fp = panels("tw")[1], o = out.hoverTw = {};
          (CFG.twIdx || []).forEach(function (k) { plot("tw")._show(k); o[k] = heads("tw")[1].n; });
          plot("tw")._show(null);
          // 鍵盤：圖的外框按 End 到最後一個月、再按一次左鍵
          var st = $(".lng-stack", plot("tw"));
          st.focus(); press(st, "End"); press(st, "ArrowLeft");
          out.keys = { markets: heads("markets").map(function (x) { return x.m; }), tw: heads("tw").map(function (x) { return x.m; }) };
          st.blur();
          out.keysOff = heads("markets")[0].m;
          next();
        });
      });
    },
    function (next) {   // 2. 加線：打開清單、打開一條、記在瀏覽器；再關掉
      var pn = $('.lng-panel[data-panel="' + CFG.addPanel + '"]', plot("markets"));
      $(".lng-add", pn).click();
      waitFor("add-open", function () { return !!$('.lng-panel[data-panel="' + CFG.addPanel + '"] .lng-add-l', plot("markets")); }, function () {
        var p2 = $('.lng-panel[data-panel="' + CFG.addPanel + '"]', plot("markets"));
        out.addList = $$(".lng-add-c", p2).map(function (c) { return [c.getAttribute("data-k"), c.getAttribute("aria-pressed"), c.textContent]; });
        out.addFocus = document.activeElement && document.activeElement.classList.contains("lng-add");
        $('.lng-add-c[data-k="' + CFG.addKey + '"]', p2).click();
        waitFor("add-on", function () { return !!$('.lng-panel[data-panel="' + CFG.addPanel + '"] path.lng-line[data-k="' + CFG.addKey + '"]', plot("markets")); }, function () {
          var p3 = $('.lng-panel[data-panel="' + CFG.addPanel + '"]', plot("markets"));
          out.addOn = { lines: $$("path.lng-line", p3).map(function (x) { return x.getAttribute("data-k"); }), head: head(p3), focus: document.activeElement && document.activeElement.getAttribute("data-k"),
            stored: (function () { try { return JSON.parse(localStorage.getItem("gfd:lng:add")); } catch (e) { return "?"; } })(), chart: chart("markets") };
          $('.lng-add-c[data-k="' + CFG.addKey + '"]', p3).click();
          waitFor("add-off", function () { return !$('.lng-panel[data-panel="' + CFG.addPanel + '"] path.lng-line[data-k="' + CFG.addKey + '"]', plot("markets")); }, function () {
            $('.lng-panel[data-panel="' + CFG.addPanel + '"] .lng-add', plot("markets")).click();
            waitFor("add-close", function () { return !$('.lng-panel[data-panel="' + CFG.addPanel + '"] .lng-add-l', plot("markets")); }, function () {
              out.addOff = $$("path.lng-line", $('.lng-panel[data-panel="' + CFG.addPanel + '"]', plot("markets"))).map(function (x) { return x.getAttribute("data-k"); });
              next();
            });
          });
        });
      });
    },
    function (next) {   // 3. 排法切換：蒸發市值、跌幅，再切回占全球 GDP（預設）
      $('#lng-events .lng-sort .chip[data-s="loss"]').click();
      waitFor("sort-loss", function () { var r = rank(); return r.sort === "loss"; }, function () {
        out.rankLoss = rank();
        out.sortLoss = { pressed: $$("#lng-events .lng-sort .chip").map(function (c) { return c.getAttribute("aria-pressed"); }), focus: document.activeElement && document.activeElement.getAttribute("data-s"),
          stored: (function () { try { return JSON.parse(localStorage.getItem("gfd:lng:rank")); } catch (e) { return "?"; } })() };
        $('#lng-events .lng-sort .chip[data-s="dd"]').click();
        waitFor("sort-dd", function () { return rank().sort === "dd"; }, function () {
          out.rankDd = rank();
          $('#lng-events .lng-sort .chip[data-s="gdp"]').click();
          waitFor("sort-gdp", function () { return rank().sort === "gdp"; }, function () { out.rankBack = order(); next(); });
        });
      });
    },
    function (next) {   // 3b. 債市：看價格方向（縱軸上下顛倒、記在瀏覽器），再切回看殖利率
      var b = $('#lng-markets .lng-binv .chip[data-v="p"]');
      if (!b) { out.binv = { missing: true }; return next(); }
      b.click();
      waitFor("binv-on", function () { var c = $('#lng-markets .lng-binv .chip[data-v="p"]'); return c && c.getAttribute("aria-pressed") === "true"; }, function () {
        out.binv = { chart: chart("markets"), focus: document.activeElement && document.activeElement.getAttribute("data-v"),
          stored: (function () { try { return JSON.parse(localStorage.getItem("gfd:lng:binv")); } catch (e) { return "?"; } })() };
        $('#lng-markets .lng-binv .chip[data-v="y"]').click();
        waitFor("binv-off", function () { var c = $('#lng-markets .lng-binv .chip[data-v="y"]'); return c && c.getAttribute("aria-pressed") === "true"; }, function () {
          out.binvOff = { stored: (function () { try { return JSON.parse(localStorage.getItem("gfd:lng:binv")); } catch (e) { return "?"; } })() };
          next();
        });
      });
    },
    function (next) {   // 4. 點一列：小卡＋八張圖那條直帶變色
      selectEp(CFG.sel.id, "select", function () {
        waitFor("select-chart", function () { var s = stateOf(); return s.markets.on.length === 4 && s.tw.on.length === 4; }, function () {
          out.card = epc(); out.sel1 = stateOf(); out.rankSel = rank(); out.vis1 = visuals(); out.zmSel = zm();
          out.audit1 = audit();
          next();
        });
      });
    },
    function (next) {   // 5. 在時間軸上看：八張圖切到高點前 1 年～谷底後 2 年；再按「全部」
      clickSel("#tab-long .lng-epc .lng-go");
      waitFor("go-axis", function () { var s = stateOf(); return s.markets.i0 === CFG.sel.i0 && s.tw.i0 === CFG.sel.i0; }, function () {
        out.sel2 = stateOf(); out.chartSel = { markets: chart("markets"), tw: chart("tw") };
        clickSel('#lng-markets .lng-range .chip[data-r="all"]');
        waitFor("range-all", function () { var s = stateOf(); return s.markets.i0 === 0 && s.tw.i0 === 0; }, function () {
          out.sel3 = stateOf();
          clickSel('#lng-markets .lng-range .chip[data-r="10"]');
          waitFor("range-10", function () { return stateOf().markets.i0 === CFG.n - 120; }, function () {
            out.sel10 = stateOf();
            clickSel('#lng-markets .lng-range .chip[data-r="all"]');
            waitFor("range-all-b", function () { return stateOf().markets.i0 === 0; }, function () {
              // ③ 提示列上的「只看這一段」：①③ 一起縮放到這一段；再按「回到原本的期間」
              out.zoomBtn = $$("#tab-long .lng-selnote .lng-zoom").map(function (b) { return [b.closest(".lng-card").id, b.getAttribute("data-r"), b.textContent]; });
              clickSel('#lng-tw .lng-selnote .lng-zoom[data-r="event"]');
              waitFor("zoom-btn", function () { var s = stateOf(); return s.markets.i0 === CFG.sel.i0 && s.tw.i0 === CFG.sel.i0; }, function () {
                out.zoomSel = stateOf();
                out.zoomBack = $$("#tab-long .lng-selnote .lng-zoom").map(function (b) { return [b.closest(".lng-card").id, b.getAttribute("data-r"), b.textContent]; });
                clickSel('#lng-markets .lng-selnote .lng-zoom[data-r="all"]');
                waitFor("zoom-back", function () { return stateOf().markets.i0 === 0; }, next);
              });
            });
          });
        });
      });
    },
    function (next) {   // 6. 小卡「更多」裡的段內事件：點開後圖上出現事件虛線
      if (!CFG.ev) { out.evOpen = null; return next(); }
      var m = $("#tab-long .lng-epc > details.lng-epc-x"); m.open = true;
      clickSel('#tab-long .lng-epc tr.lng-evt-r[data-id="' + CFG.ev + '"] .rowbtn');
      waitFor("ev-open", function () { var d = evd(), s = stateOf(); return d && d.getAttribute("data-id") === CFG.ev && s.markets.ev[0] === CFG.ev && s.tw.ev[0] === CFG.ev; }, function () {
        var d = evd(), f = {}; $$("[data-f]", d).forEach(function (e) { if (!(e.getAttribute("data-f") in f)) f[e.getAttribute("data-f")] = e.textContent; });
        out.evOpen = { st: stateOf(), f: f, moreOpen: $("#tab-long .lng-epc > details.lng-epc-x").open, lead: txt($(".lng-evd-lead", d)) };
        clickSel("#tab-long .lng-evd .lng-close");
        waitFor("ev-close", function () { return !evd(); }, next);
      });
    },
    function (next) {   // 7. 點 ③ 圖上另一條直帶＝選那一段；再點名次圓圈選另一段、再點一次收起
      var pn = panels("tw")[0], b = $('rect.lng-band[data-id="' + CFG.band.id + '"]', pn);
      if (!b) { out.bandPick = { missing: true }; return next(); }
      var x = Number(b.getAttribute("x")) + Number(b.getAttribute("width")) / 2;
      // 無頭瀏覽器的虛擬時間裡平滑捲動不一定會走完：這一步假裝使用者設定了 prefers-reduced-motion（頁面這時要直接跳過去，不滑動），走完再還原
      var mm0 = window.matchMedia;
      window.matchMedia = function (q) { return /prefers-reduced-motion:\s*reduce/.test(q) ? { matches: true, media: q, addEventListener: function () {}, removeEventListener: function () {}, addListener: function () {}, removeListener: function () {} } : mm0.call(window, q); };
      var next0 = next; next = function () { window.matchMedia = mm0; next0(); };
      window.scrollTo(0, 0);
      var tabsB = function () { var tb = $(".tabs"); return tb ? tb.getBoundingClientRect().bottom : 0; };
      // 那一列（含展開的小卡）有一段在分頁列底下、視窗底往上 80px 之間（捲完之後上面的內容偶爾還會長高幾十 px，所以不要求列的開頭剛好在分頁列下）
      var rowIn = function (id) { var r = $('#tab-long .lng-rk-r[data-id="' + id + '"]'); if (!r) return false; var b = r.getBoundingClientRect(); return b.bottom > tabsB() + 40 && b.top < window.innerHeight - 80; };
      var before = rowIn(CFG.band.id);
      clickAt(hitOf(pn), clientXOf(pn, x));
      // 點 ③ 的直帶：② 的小卡（那一列的開頭）不在畫面內就要捲過去
      waitFor("band-pick", function () { var d = epc(); return d && d.id === CFG.band.id && rowIn(CFG.band.id); }, function () {
        out.bandPick = { card: epc().id, st: stateOf(), before: before, inView: rowIn(CFG.band.id),
          pos: (function () { var r = $('#tab-long .lng-rk-r[data-id="' + CFG.band.id + '"]'); return [Math.round(window.scrollY), r ? Math.round(r.getBoundingClientRect().top) : null, Math.round(tabsB()), window.innerHeight]; })(),
          see: $$("#tab-long .lng-selnote .lng-see").map(function (b) { return [b.closest(".lng-card").id, b.textContent]; }) };
        // 「看這一段的數字 ↓」（① 的提示列）：捲到那一列、焦點移到那一列的按鈕
        window.scrollTo(0, 0);
        clickSel("#lng-markets .lng-selnote .lng-see");
        var fb = document.activeElement, row = fb && fb.closest(".lng-rk-r");
        out.seeBtn = { focusRow: row ? row.getAttribute("data-id") : null, focusBtn: !!(fb && fb.classList.contains("lng-rk-b")) };
        waitFor("see-scroll", function () { return rowIn(CFG.band.id); }, function () {
        out.seeBtn.inView = rowIn(CFG.band.id);
        var lab = $('.lng-lab[data-id="' + CFG.lab.id + '"]', plot("markets"));
        if (!lab) { out.labPick = { missing: true }; return next(); }
        lab.dispatchEvent(new MouseEvent("click", { bubbles: true }));
        waitFor("lab-pick", function () { var d = epc(); return d && d.id === CFG.lab.id; }, function () {
          out.labPick = { card: epc().id, st: stateOf() };
          var lab2 = $('.lng-lab[data-id="' + CFG.lab.id + '"]', plot("markets"));
          lab2.focus(); press(lab2, "Enter");
          waitFor("lab-unpick", function () { return !epc(); }, function () {
            out.labUnpick = { st: stateOf(), focus: document.activeElement && document.activeElement.getAttribute("data-id"), zm: (zm() || {}).sel };
            next();
          });
        });
        });
      });
    },
    function (next) {   // 8. 其他事件表：點開一個事件 → 圖上虛線 → 在時間軸上看 → 收起
      if (!CFG.oth) { out.oth = null; return next(); }
      var ob = $("#tab-long details.lng-others"); ob.open = true;
      clickSel('#tab-long .lng-others tr.lng-evt-r[data-id="' + CFG.oth.id + '"] .rowbtn');
      waitFor("oth-open", function () { var d = evd(), s = stateOf(); return d && d.getAttribute("data-id") === CFG.oth.id && s.markets.ev[0] === CFG.oth.id; }, function () {
        var d = evd();
        out.oth = { lead: txt($(".lng-evd-lead", d)), st: stateOf(), rows: $$("#tab-long table.lng-ot > tbody > tr.lng-evt-r").map(function (r) { var f = {}; $$(":scope > td[data-f]", r).forEach(function (e) { f[e.getAttribute("data-f")] = e.textContent; }); return { id: r.getAttribute("data-id"), f: f }; }),
          heads: $$("#tab-long table.lng-ot > thead th").map(txt) };
        clickSel("#tab-long .lng-evd .lng-go-ev");
        waitFor("oth-axis", function () { var s = stateOf(); return s.markets.i0 === CFG.oth.i0 && s.tw.i0 === CFG.oth.i0; }, function () {
          out.othAxis = stateOf();
          clickSel("#lng-markets .lng-selnote .lng-clear");
          waitFor("oth-clear", function () { return !evd() && stateOf().markets.i0 === 0; }, function () { out.othClear = stateOf(); ob.open = false; next(); });
        });
      });
    },
    function (next) {   // 9. 其他幾種段：進行中、1990 年以前、沒有段內事件
      var ks = Object.keys(CFG.kinds).filter(function (k) { return CFG.kinds[k]; }), i = 0;
      out.kinds = {};
      (function one() {
        if (i >= ks.length) return next();
        var k = ks[i++];
        selectEp(CFG.kinds[k], "kind-" + k, function () { out.kinds[k] = { card: epc(), st: stateOf(), zm: zm() }; one(); });
      })();
    },
    function (next) {   // 9b. ②½ 的選單換一段：② 的小卡跟著換（雙向同步）
      var sl = $("#lng-zoom .lng-zm-sel");
      if (!sl) { out.zmPick = { missing: true }; return next(); }
      sl.value = CFG.zmPick; sl.dispatchEvent(new Event("change", { bubbles: true }));
      waitFor("zm-pick", function () { var d = epc(), z = zm(); return d && d.id === CFG.zmPick && z && z.leadId === CFG.zmPick; }, function () {
        out.zmPick = { card: epc().id, zm: zm(), st: stateOf(), rowOn: $$("#tab-long .lng-rk-r.lng-on").map(function (r) { return r.getAttribute("data-id"); }) };
        next();
      });
    },
    function (next) {   // 10. 取消選取：圖上的標示全部消失
      clickSel("#lng-markets .lng-selnote .lng-clear");
      waitFor("unselect", function () { var s = stateOf(); return !epc() && !s.markets.on.length && !s.tw.on.length; }, function () { out.unsel = stateOf(); out.zmUnsel = zm(); next(); });
    },
    function (next) {   // 11. 所有點開處都打開之後：整頁不橫向捲動
      selectEp(CFG.sel.id, "select-2", function () {
        var ds = $$("#tab-long details");
        ds.forEach(function (d) { d.open = true; d.dispatchEvent(new Event("toggle")); });
        waitFor("openall", function () { return $$("#tab-long table.lng-nums-t").length === 2; }, function () {
          out.nums = $$("#tab-long table.lng-nums-t").map(function (t) { return { head: $$("thead th", t).map(txt), first: $$("tbody tr:first-child td", t).map(txt) }; });
          out.openAll = { n: ds.length, layout: layout() };
          next();
        });
      });
    }
  ];
  if (CFG.persist) steps = [function (next) {
    out.persist = { sort: rank().sort, order: order(), range: ["markets", "tw"].map(function (id) { var p = plot(id); return [Number(p.dataset.i0), Number(p.dataset.i1)]; }),
      chips: chips(), lines: $$("#tab-long path.lng-line").map(function (p) { return p.getAttribute("data-k"); }),
      binv: $$('#lng-markets .lng-binv .chip[aria-pressed="true"]').map(function (c) { return c.getAttribute("data-v"); }),
      dirBond: $$('.lng-panel[data-panel="bond"] text.lng-dir', plot("markets")).map(txt) };
    next();
  }];
  if (CFG.zmAll) steps = [function (next) {   // ②½ 每一段都展開一次（選單逐段換）：每一段的數字與小圖排版
    var sl = $("#lng-zoom .lng-zm-sel"), ids = sl ? $$("option", sl).map(function (o) { return o.value; }) : [], k = 0;
    out.zmAll = {};
    (function one() {
      if (k >= ids.length) return next();
      var id = ids[k++];
      sl.value = id; sl.dispatchEvent(new Event("change", { bubbles: true }));
      waitFor("zm-" + id, function () { var z = zm(); return z && z.leadId === id; }, function () { out.zmAll[id] = zm(); one(); });
    })();
  }];
  if (CFG.sched) steps = [steps[0]];
  var finished = false;
  function finish() {
    if (finished) return;
    finished = true;
    out.errs = errs;
    var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  function run(i) {
    if (i >= steps.length) return finish();
    if (Date.now() - T0 > 24000) { out.cut = i; return finish(); }
    try { steps[i](function () { run(i + 1); }); } catch (e) { errs.push("probe step " + i + ": " + e.message); finish(); }
  }
  function ready() {
    var t = tab();
    return t && !t.hidden && !$("#tab-long .loading") && $("#tab-long .lng-rk-r") && panels("markets").length === 4 && panels("tw").length === 4;
  }
  function failFlow() {
    var fl = out.fail = {};
    waitFor("fail-shown", function () { return /資料載入失敗/.test((tab() || {}).textContent || "") && $("#tab-long .empty .tool"); }, function () {
      var b = $("#tab-long .empty .tool");
      fl.text = (tab() || {}).textContent || ""; fl.btn = b ? b.textContent : null; fl.rowsBefore = $$("#tab-long .lng-rk-r").length;
      fl.sw = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth); fl.cw = document.documentElement.clientWidth;
      if (!b) return finish();
      b.click();
      waitFor("fail-retry", ready, function () { fl.after = !!ready(); finish(); });
    });
  }
  window.addEventListener("load", function () {
    if (CFG.fail) return setTimeout(failFlow, 50);
    setTimeout(function () { waitFor("ready", ready, function () { if (!ready()) { out.notReady = (tab() || {}).textContent ? tab().textContent.slice(0, 80) : "（空的）"; return finish(); } run(0); }); }, 50);
  });
})();
</script>
"""


# ── 和頁面同一套寫法的格式（lngFix／lngSg／LNG_F／LNG_EP） ──
def _rnd(v, d):
    """和 JS 的 toFixed 同一種進位：用數字精確的二進位值，剛好一半時往遠離 0 的方向進。"""
    return Decimal(abs(v)).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP)


def fix(v, d=2):
    q = _rnd(v, d)
    return ("−" if v < 0 and q != 0 else "") + f"{q:,.{d}f}"


def sg(v, d=0):
    return ("±" if _rnd(v, d) == 0 else "+" if v > 0 else "−") + fix(abs(v), d)


def pct(v):
    return f"{fix(v)}%"


def usd_sys(bn):
    return f"{fix(bn / 1000)} 兆美元"


def twd(yi):
    if yi is None:
        return "—"
    return f"{fix(yi / 10000)} 兆元" if abs(yi) >= 10000 else f"{fix(yi, 0)} 億元"


def fin(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def js_round(x):
    return math.floor(x + 0.5)


def dur(days):
    if days < 60:
        return f"約 {max(1, js_round(days / 7))} 週"
    mo = js_round(days / 30.44)
    if mo < 24:
        return f"約 {mo} 個月"
    return f"約 {mo // 12} 年 {mo % 12} 個月" if mo % 12 else f"約 {mo // 12} 年"


def low(w):
    if not w:
        return "沒有資料"
    return "沒有跌破" if w["dd_pct"] == 0 else f"−{pct(w['dd_pct'])}" + ("（還沒滿 60 日）" if w.get("partial") else "")


def gap_txt(e):
    g = e.get("gap_pct")
    return "—" if g is None else pct(0) if g == 0 else f"−{pct(g)}"


def gap_lead(e, lead_d):
    g = e["gap_pct"]
    tail = "事件前一個收盤就是當時的最高點。" if g == 0 else f"事件前一個收盤比先前的最高點低 {pct(g)}。"
    return f"這個事件的事件日不在任何一段的「高點前 {lead_d} 天～谷底」之內，所以不排名。{tail}下面的數字一律從事件日起算。"


def ev_want(e):
    t, w = e["trough"], e["w60"]
    want = {"t-dd": pct(t["dd_pct"]), "w-dd": pct(w["dd_pct"]), "t-loss": usd_sys(t["loss_bn"]), "w-loss": usd_sys(w["loss_bn"]),
            "t-gdp": pct(t["gdp_pct"]), "w-gdp": pct(w["gdp_pct"]), "cap": usd_sys(e["cap_pre_bn"])}
    if e["tw"].get("ok"):
        want["tw-t-dd"] = pct(e["tw"]["trough"]["dd_pct"])
        want["tw-t-loss"] = twd(e["tw"]["trough"]["loss_yi"])
        want["tw-w-dd"] = pct(e["tw"]["w60"]["dd_pct"])
    return want


# ── 排行與小卡（和 LNG_EP 同一套寫法） ──
def ep_years(p):
    a, b = p["peak_date"][:4], p["trough_date"][:4]
    return a if a == b else f"{a}–{b}"


def ep_short(p):
    """排行上的段名：開頭的「2007～2009 」「2012 年 」「2026-08～2026-11 」與結尾的「（進行中）」拿掉（年份與「進行中」另外標）。"""
    t = re.sub(r"^\d{4}(?:-\d{2})?(?:～\d{4}(?:-\d{2})?)?(?:\s*年)?\s+", "", p["name"] or "")
    t = re.sub(r"\s*（進行中）$", "", t)
    return t or p["name"]


def ep_loss(p):
    return f"{fix(p['loss_bn'] / 1000, 1)} 兆美元" if fin(p["loss_bn"]) else "—"


def ep_gdp(p):
    return f"{fix(p['gdp_pct'], 1)}%" if fin(p["gdp_pct"]) else "—"


def ep_dd(p):
    return f"−{fix(p['dd_pct'], 1)}%" if fin(p["dd_pct"]) else "—"


def card_want(p):
    """小卡 6 格：(標籤, 數字, 小字)。"""
    tw = p.get("tw") or {}
    sub_days = dur(p["cal_days"]) + (f"・{p['recover_date']} 收回高點" if p["recovered"] else "・還沒收回")
    return [
        ("高點 → 谷底", f"{p['peak_date']} → {p['trough_date']}", f"用的指數：{p['index_name']}"),
        ("跌幅", f"−{pct(p['dd_pct'])}", "全球股市，高點 → 谷底"),
        ("蒸發市值", usd_sys(p["loss_bn"]), f"高點那天的全球股市市值 {usd_sys(p['cap_peak_bn'])} × 跌幅"),
        ("占全球 GDP", pct(p["gdp_pct"]), f"{p['gdp_year']} 年全球 GDP" if fin(p.get("gdp_year")) else ""),
        ("跌了多久", f"{fix(p['days'], 0)} 個交易日", sub_days),
        ("台股同期（加權指數）", f"{sg(tw['chg_pct'], 2)}%" if tw.get("ok") and fin(tw.get("chg_pct")) else "—",
         f"{tw['peak_date']} → {tw['trough_date']}" if tw.get("ok") else (tw.get("why") or "沒有資料")),
    ]


def yield_txt(pp):
    """殖利率變動（百分點）的寫法（lngYieldTxt）：方向寫殖利率升／降，括號寫債券價格（2026-12-10 會議 T4）。"""
    if _rnd(pp, 2) == 0:
        return "殖利率幾乎沒變（±0.00 個百分點）"
    return f"殖利率{'升' if pp > 0 else '降'} {fix(abs(pp), 2)} 個百分點（債券價格{'跌' if pp > 0 else '漲'}）"


def move_want(m, v):
    """② 小卡「更多」裡同期變動一格的字（lngMoves）：殖利率（bp）→ 百分點＋債券價格方向、不畫箭頭；其他照舊。"""
    if not fin(v):
        return "—"
    if m["unit"] == "bp":
        return yield_txt(v / 100)[len("殖利率"):]   # 名稱已經是「…殖利率」，不再重複（2026-12-12）
    return ("▲ " if v > 0 else "▼ " if v < 0 else "") + f"{sg(v, 2)}%"


# ── ②½ 一段展開（和 lngZmTarget／lngZmLead 同一套規則；期望值由這支測試自己從 site.json 算） ──
# (群組, 序列, 種類, 方向用語, ② 同期變動的鍵／"tw"＝② 的「台股同期」, 標題)
ZM_SRC = {"spx": ("equity", "spx", "pct", None, "spx", None), "twii": ("equity", "twii", "pct", None, "tw", None),
          "us2y": ("bond", "us2y", "yield", None, "us2y", None), "us10y": ("bond", "us10y", "yield", None, "tnx", None),
          "dxy": ("fx", "dxy", "pct", ("美元走強", "美元走弱"), "dxy", None), "usdtwd": ("fx", "usdtwd", "pct", ("新台幣貶", "新台幣升"), None, None),
          "brent": ("commodity", "brent", "pct", None, "oil", "原油"), "gold": ("commodity", "gold", "pct", None, "gold", None),
          "copper": ("commodity", "copper", "pct", None, None, None), "foreign": ("tw", "foreign", "flow", None, None, None), "margin": ("tw", "margin", "pct", None, None, None)}
ZM_DNAME = {"brent": "原油（WTI）"}   # ② 的原油是 WTI、圖是布蘭特：用日線數字時名稱要寫 WTI
ZM_DAILY = "高點日→谷底日（日線）"
ZM_MEND = "高點前一個月底→谷底那個月底（月資料）"
ZM_MAVG = "高點前一個月→谷底那個月（月平均）"
ZM_FLOW = "高點那個月～谷底那個月合計（月資料）"
ZM_HOW = ("怎麼算：② 有日線同期變動的標的（S&P 500、台灣加權、美國 2 年與 10 年殖利率、美元指數、原油 WTI、黃金）用 ② 的同一個數字＝高點日→谷底日的收盤；"
          "其他標的（美元兌新台幣、銅、外資、融資）只有月資料：月底資料用高點前一個月底→谷底那個月底，月平均資料用高點前一個月→谷底那個月。小圖一律畫月資料。")


ZM_DNOTE = "圖是布蘭特原油的月平均，數字是 WTI 原油的日線；兩種原油走勢相近，但漲跌幅不完全一樣。"


def zm_daily(p, tid):
    """② 的日線同期變動（沒有就 None）：殖利率回百分點。"""
    key = ZM_SRC[tid][4]
    if key == "tw":
        tw = p.get("tw") or {}
        v = tw.get("chg_pct") if tw.get("ok") else None
    elif key:
        v = (p.get("moves") or {}).get(key)
    else:
        v = None
    if not fin(v):
        return None
    return v / 100 if ZM_SRC[tid][2] == "yield" else v


def zm_want(site, p):
    """一段的 11 張小圖：[{id, name, head, has, first, txt, chg, how, kind, dir, sname, i0, i1, note, why}]，順序＝ZM_IDS。"""
    months = site["months"]
    n = len(months)
    y0, m0 = int(site["start"][:4]), int(site["start"][5:7])
    mi = lambda ym: (int(ym[:4]) - y0) * 12 + int(ym[5:7]) - m0   # noqa: E731
    pk, tr = mi(p["peak_date"][:7]), mi(p["trough_date"][:7])
    i0, i1 = max(0, pk - ZM_PRE), min(n - 1, tr + ZM_POST)
    a, b = pk - 1, tr
    has = lambda s_: any(fin(s_["values"][i]) for i in range(i0, i1 + 1))   # noqa: E731

    def monthly(kind, s_):
        v = s_["values"]
        va = v[a] if 0 <= a < n else None
        vb = v[b] if 0 <= b < n else None
        if not fin(va) or not fin(vb) or (kind != "yield" and not va > 0):
            return None
        return vb - va if kind == "yield" else (vb / va - 1) * 100
    out = []
    for tid in ZM_IDS:
        grp, sid, kind, dirs, _, head = ZM_SRC[tid]
        row = None
        if grp == "tw":
            row = next(r for r in site["tw"]["rows"] if r["id"] == sid)
            if sid == "margin":
                cand = [x for x in (next((s_ for s_ in row["series"] if s_["id"] == k), None) for k in ("margin_twse", "margin_cbc")) if x]
                s_ = next((x for x in cand if monthly(kind, x) is not None), None) or next((x for x in cand if has(x)), None) or cand[0]
            else:
                s_ = row["series"][0]
        else:
            s_ = next(x for x in next(m for m in site["markets"] if m["id"] == grp)["series"] if x["id"] == sid)
        name = f"{s_['name']}殖利率" if kind == "yield" else f"融資餘額（{re.sub(r'（[^）]*）$', '', s_['name'])}）" if tid == "margin" else "外資買賣超" if tid == "foreign" else s_["name"]
        first = s_["first"][:4] if s_["first"].endswith("-01") else s_["first"]
        v = s_["values"]
        o = dict(id=tid, name=name, head=head or name, has=has(s_), first=first, kind=kind, txt=None, chg=None, how=None, dir=None, sname=None, i0=i0, i1=i1, note=None, why=None,
                 series=s_["id"])
        if kind == "flow":
            ok = pk >= 0 and tr < n and all(fin(v[i]) for i in range(pk, tr + 1))
            if ok:
                o["chg"] = sum(v[i] for i in range(pk, tr + 1))
                o["how"] = "m"
                o["txt"] = f"{ZM_FLOW}：外資{'買超' if o['chg'] >= 0 else '賣超'} {twd(abs(o['chg']))}"
            ann = row.get("annual") or []
            ya, yb = int(months[i0][:4]), int(months[i1][:4])
            if not ok and any(ya <= x["y"] <= yb for x in ann):
                o["note"] = (f"這段期間{'沒有完整的' if o['has'] else '沒有'}月資料（月資料從 {s_['first']} 起）；{ann[0]['y']}～{ann[-1]['y']} 年只有年度推估，"
                             "在下面 ③ 外資那張圖（淡色寬條，滑過看數字）。")
            if not ok and not o["note"]:
                o["why"] = (f"外資合計算不出來：谷底那個月（{p['trough_date'][:7]}）還沒有月資料" if tr >= n
                            else "外資合計算不出來：這段期間有月份沒有資料")
            out.append(o)
            continue
        dv = zm_daily(p, tid)
        if dv is not None:
            o.update(how="d", chg=dv, lab=ZM_DAILY, sname=ZM_DNAME.get(tid, name))
        else:
            c = monthly(kind, s_)
            if c is not None:
                o.update(how="m", chg=c, lab=ZM_MAVG if s_["basis"] == "月均" else ZM_MEND, sname=name)
        if o["how"]:
            d = 2 if o["how"] == "d" else 1
            if kind == "yield":
                o["txt"] = f"{o['lab']}：{o['sname']}{yield_txt(o['chg'])[len('殖利率'):]}"
            else:
                o["dir"] = dirs[0 if o["chg"] > 0 else 1] if dirs and _rnd(abs(o["chg"]), d) != 0 else None
                o["txt"] = f"{o['lab']}：{o['sname']} {sg(o['chg'], d)}%" + (f"（{o['dir']}）" if o["dir"] else "")
        else:
            o["why"] = f"這一段的變化算不出來：高點前一個月早於月資料的第一個月（{site['start']}）" if a < 0 else f"這一段的變化算不出來（資料從 {first} 起）"
        out.append(o)
    return out


def zm_lead(site, p, items):
    """最上面那句：數字就是各圖那一句的數字（日線兩位小數、月資料一位）。"""
    dd = lambda o: 2 if o["how"] == "d" else 1   # noqa: E731
    pc = [o for o in items if o["kind"] == "pct" and o["chg"] is not None]
    yl = [o for o in items if o["kind"] == "yield" and o["chg"] is not None]
    if not pc and not yl:
        return "這一段算不出任何一個標的的變化。"
    one = lambda o: f"{o['sname']} {sg(o['chg'], dd(o))}%" + (f"（{o['dir']}）" if o["dir"] else "")   # noqa: E731
    up = sorted([o for o in pc if o["chg"] > 0 and _rnd(o["chg"], dd(o)) != 0], key=lambda o: -o["chg"])[:3]
    dn = sorted([o for o in pc if o["chg"] < 0 and _rnd(o["chg"], dd(o)) != 0], key=lambda o: o["chg"])[:3]
    parts = [f"漲最多的是 {'、'.join(map(one, up))}" if up else "沒有一個上漲", f"跌最多的是 {'、'.join(map(one, dn))}" if dn else "沒有一個下跌"]
    out = f"高點→谷底：{'；'.join(parts)}。"
    if yl:
        out += "殖利率：" + "；".join(f"{re.sub('殖利率$', '', o['sname'])}{yield_txt(o['chg'])}" for o in yl) + "。"
    return out

# ── 八張小圖畫什麼（和 lngMarketPanels／lngTwPanels 同一套規則） ──
def build_panels(site):
    start = site["start"]
    months = site["months"]
    y0, m0 = int(start[:4]), int(start[5:7])
    mi = lambda ym: (int(ym[:4]) - y0) * 12 + int(ym[5:7]) - m0   # noqa: E731
    out = {"markets": [], "tw": []}
    for m in site["markets"]:
        main = m["series"][0]
        bond = m["id"] == "bond"
        up = re.search(r"往上＝([^，。]+)", m["title"] or "")
        ser = []
        for s in m["series"]:
            idx = m["mode"] == "index"

            def fmt(v, idx=idx, s=s):
                if not fin(v):
                    return "—"
                return fix(v, 1) if idx else f"{fix(v, 2)}{'%' if s['unit'] == '%' else ' ' + s['unit']}"
            # dflt：沒有動過「加線」時開不開（股市、債市照資料的 on；其他只有主線）
            ser.append(dict(key=f"{m['id']}.{s['id']}", main=s is main, values=s["index"] if idx else s["values"], fmt=fmt, dflt=s is main or (m["id"] in MULTI and bool(s.get("on"))),
                            last=mi(s["last"]) if s.get("last") else len(months) - 1, name=f"{s['name']}殖利率" if bond else s["name"]))
        out["markets"].append(dict(id=m["id"], label=m["name"], nm=f"{main['name']}殖利率" if bond else main["name"], note=BOND_AXIS if bond else re.sub(r"^[^：]*：", "", m["title"] or ""),
                                   scale=m["scale"], kind="line", zero=False, hint=None, pre=BOND_NOTE if bond else None,
                                   up=up.group(1) if up else None, down=None, series=ser, annual=[], gaps=[], lead=None))
    for row in site["tw"]["rows"]:
        main = next((s for s in row["series"] if s["id"] == "margin_twse"), row["series"][0]) if row["id"] == "margin" else row["series"][0]
        bar = row["kind"] == "bar"
        note = "・".join(x for x in [main.get("basis"), row["unit"], "對數軸" if row["scale"] == "log" else None, "紅＝買超、綠＝賣超" if bar else None] if x)
        ann = row.get("annual") or []
        annual = []
        # 外資 1991～2003 年度估計在全期圖上幾乎是平的：標題列另有一句短提示（年份取資料，不另算數字）
        hint = f"{ann[0]['y']}～{ann[-1]['y']} 只有年度推估、金額小，滑過（手機：點）看數字" if ann else None
        if ann:
            for a in ann:
                annual.append(dict(y=a["y"], a=mi(f"{a['y']}-01"), b=mi(f"{a['y']}-12"), v=a["net"] / 12, e=a["err"] / 12, q=bool(a["sign_uncertain"]),
                                   text=f"{a['y']} 年推估：平均每月 {sg(a['net'] / 12, 0)}（全年 {sg(a['net'], 0)}，誤差上限 ±{fix(a['err'], 0)}{'；正負號不確定' if a['sign_uncertain'] else ''}）"))
            note += f"・{ann[0]['y']}～{ann[-1]['y']} 淡色寬條＝年度推估換成每月平均" + ("（「？」＝正負號不確定）" if any(a["sign_uncertain"] for a in ann) else "")

        def fmt(v, bar=bar, row=row):
            if not fin(v):
                return "—"
            return sg(v, 0) if bar else fix(v, 2) if row["id"] == "fx" else fix(v, 0)
        ser = [dict(key=f"tw.{s['id']}", main=s is main, dflt=s is main, values=s["values"], fmt=fmt, last=mi(s["last"]) if s.get("last") else len(months) - 1, name=s["name"]) for s in row["series"]]
        gaps = []
        last_ann = max((a["y"] for a in ann), default=None)
        for g in row.get("gaps") or []:
            a, b = mi(g["from"]), mi(g["to"])
            has_ann = any(x["b"] >= a and x["a"] <= b for x in annual)
            closed = "還沒有開放" in g["why"]
            nxt = months[b + 1] if b + 1 < len(months) else None
            tip = (f"沒有資料：{'月資料從 ' + nxt + ' 起，' if nxt else ''}年度估計到 {last_ann} 年") if has_ann else "尚未開放" if closed else "沒有資料"
            gaps.append(dict(a=a, b=b, tip=tip, shade=not has_ann))
        lead = None
        f0 = mi(main["first"]) if main.get("first") else 0
        if f0 > 0 and not gaps:
            more = any(s is not main and s.get("first") and s["first"] < main["first"] for s in row["series"])
            short = re.sub(r"（[^）]*）$", "", main["name"])
            lead = dict(a=0, b=f0 - 1, tip=f"{short}從 {main['first']} 起", labels=[f"{short}從 {main['first']} 起" + ("；更早的在「加線」" if more else ""), f"{main['first']} 起"])
        out["tw"].append(dict(id=f"tw-{row['id']}", label=row["name"], nm=None if row["name"] in main["name"] else main["name"], note=note, hint=hint, scale=row["scale"], kind=row["kind"],
                              zero=bar, up="新台幣貶值" if row["id"] == "fx" else None, down="新台幣升值" if row["id"] == "fx" else None,
                              series=ser, annual=annual, gaps=gaps, lead=lead))
    return out


def panel_val(p, s, k):
    v = s["values"][k]
    if fin(v):
        return s["fmt"](v)
    a = next((x for x in p["annual"] if x["a"] <= k <= x["b"]), None)
    if a:
        return a["text"]
    g = next((x for x in p["gaps"] + ([p["lead"]] if p["lead"] else []) if x["a"] <= k <= x["b"]), None)
    return f"—（{g['tip']}）" if g else "—"


class NoData(Exception):
    """資料裡找不到這支測試要驗的那種東西（不是頁面壞了）。"""


def expect(site, strict=False):
    skips = []

    def need(v, what):
        if v is None:
            raise NoData(f"資料裡沒有{what}，這支測試要驗的東西沒有東西可驗")
        return v

    def opt(v, what):
        if v is None:
            if strict:
                raise NoData(f"固定樣本裡沒有{what}（樣本被改壞了？用 --save-fixture 重存之前先確認）")
            skips.append(f"略過：資料裡沒有{what}，這一項沒測")
        return v
    ev = site["events"]
    by = {e["id"]: e for e in ev["list"]}
    eps = {p["id"]: p for p in ev["episodes"]}
    months = site["months"]
    n = len(months)
    y0, m0 = int(site["start"][:4]), int(site["start"][5:7])
    mi = lambda ym: (int(ym[:4]) - y0) * 12 + int(ym[5:7]) - m0   # noqa: E731

    def t_of(iso):
        y, m, d = int(iso[:4]), int(iso[5:7]), int(iso[8:10])
        return (y - y0) * 12 + (m - m0) + (d - 1) / calendar.monthrange(y, m)[1]

    on_axis = lambda iso: 0 <= t_of(iso) < n   # noqa: E731
    rank_by = ev.get("rank_by") or "gdp"
    if rank_by != "gdp":
        raise NoData(f"名次的排法是 {rank_by}（2026-12-10 會議起應是占全球 GDP）")
    order = [eps[i] for i in ev["orders"][rank_by]]
    sel = need(next((p for p in order if on_axis(p["peak_date"]) and p["events"] and p["tw"].get("ok") and p["rank"] <= BANDN and not p["open"]), None),
               "名次在前 10 名、高點在月份軸上、有段內事件的段")
    ev_in = opt(next((x["id"] for x in sel["events"] if not x["lead_in"] and by[x["id"]]["ok"] and on_axis(by[x["id"]]["date"])), None), f"可以點開的段內事件（{sel['id']}）")
    others = [by[i] for i in reversed(ev["others"])]
    oth = opt(next((e for e in others if e["ok"] and on_axis(e["date"]) and e["w60"]["dd_pct"] > 0 and e["trough"]["date"]), None), "「其他事件」裡可以點開的事件")
    bands = [p for p in ev["episodes"] if p["rank"] <= BANDN and t_of(p["trough_date"]) >= 0 and t_of(p["peak_date"]) < n]
    band_pick = need(next((p for p in sorted(bands, key=lambda p: -(t_of(p["trough_date"]) - t_of(p["peak_date"]))) if p["id"] != sel["id"]), None), "可以點的另一條直帶")
    lab_pick = need(next((p for p in bands if p["id"] not in (sel["id"], band_pick["id"])), None), "可以點的名次圓圈")
    kinds = dict(
        open=opt(next((p["id"] for p in order if p["open"]), None), "進行中的段"),
        pre=opt(next((p["id"] for p in order if not on_axis(p["peak_date"])), None), "1990 年以前的段"),
        noev=opt(next((p["id"] for p in order if not p["events"] and not p["open"]), None), "沒有段內事件的段"))
    panels = build_panels(site)
    # 加線測試：第一條預設沒開的線（股市的台灣加權預設就開著，所以會是那斯達克 100）
    add_panel = next(p for p in panels["markets"] if any(not s["dflt"] for s in p["series"]))
    add_key = next(s["key"] for s in add_panel["series"] if not s["dflt"])
    # ②½：預設那一段（名次第 1）、選了的那一段、1990 年以前的那一段；改選單要換到的那一段（不是被選的、高點在月份軸上）
    zm_def = order[0]
    zm_pick = need(next((p for p in order if p["id"] not in (sel["id"], zm_def["id"]) and on_axis(p["peak_date"]) and not p["open"]), None), "②½ 可以改選的另一段")
    zm = {p["id"]: (zm_want(site, p), zm_lead(site, p, zm_want(site, p))) for p in [zm_def, sel, zm_pick] + [eps[i] for i in kinds.values() if i]}
    foreign = next(r for r in site["tw"]["rows"] if r["id"] == "foreign")
    ann = foreign.get("annual") or []
    fp = next(p for p in panels["tw"] if p["id"] == "tw-foreign")
    tw_idx = []
    if fp["annual"]:
        tw_idx.append(fp["annual"][0]["a"] + 5)
    for g in fp["gaps"]:
        free = [i for i in range(g["a"], g["b"] + 1) if not any(a["a"] <= i <= a["b"] for a in fp["annual"])]
        if free:
            tw_idx.append(free[-1])
    hover_i = int(n * 0.62)
    cfg = dict(n=n, months=months, hoverI=hover_i, twIdx=tw_idx, addPanel=add_panel["id"], addKey=add_key, persist=False, sched=False,
               sel=dict(id=sel["id"], i0=max(0, mi(sel["peak_date"][:7]) - 12), i1=min(n - 1, mi(sel["trough_date"][:7]) + 24)),
               ev=ev_in, oth=(dict(id=oth["id"], i0=max(0, mi(oth["date"][:7]) - 12), i1=min(n - 1, mi(oth["date"][:7]) + 24)) if oth else None),
               band=dict(id=band_pick["id"]), lab=dict(id=lab_pick["id"]), kinds=kinds, zmPick=zm_pick["id"], zmDef=zm_def["id"])
    exp = dict(ev=ev, by=by, eps=eps, t_of=t_of, on_axis=on_axis, sel=sel, others=others, oth=oth, bands=bands, n=n, months=months,
               panels=panels, ann=len(ann), ann_q=sum(1 for a in ann if a["sign_uncertain"]), site=site, foreign=foreign, skips=skips, zm=zm, rank_by=rank_by)
    return cfg, exp


# ── 判斷 ──
def parse_tick(s):
    t = (s or "").replace("−", "-").replace(",", "").strip()
    mult = 1
    if t.endswith("k"):
        mult, t = 1000, t[:-1]
    try:
        return float(t) * mult
    except ValueError:
        return None


def fit_axis(cal, scale):
    pts = []
    for ent in cal:
        v = parse_tick(ent[1])
        if v is None or (scale == "log" and v <= 0):
            continue
        pts.append((math.log(v) if scale == "log" else v, ent[0]))
    if len(pts) < 2:
        return None
    mx, my = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    sxx = sum((p[0] - mx) ** 2 for p in pts)
    if sxx == 0:
        return None
    b = sum((p[0] - mx) * (p[1] - my) for p in pts) / sxx
    a = my - b * mx
    return a, b, max(abs(a + b * x - y) for x, y in pts)


def band_want(exp, i0, i1, hx, hw, sel_id=None):
    """這段期間裡應該畫出的直帶：{段代碼: (x, 寬, 被選)}。"""
    span = i1 - i0 + 1
    X = lambda t: hx + (t - i0) / span * hw   # noqa: E731
    cl = lambda t: X(max(i0, min(i1 + 1, t)))   # noqa: E731
    t_of = exp["t_of"]
    out = {}
    eps = [p for p in exp["ev"]["episodes"] if p["rank"] <= BANDN or p["id"] == sel_id]
    for p in eps:
        t, t2 = t_of(p["peak_date"]), t_of(p["trough_date"])
        if t2 < i0 or t >= i1 + 1:
            continue
        x0 = cl(t)
        x1 = max(cl(t2), x0 + BMIN)
        out[p["id"]] = (x0, x1 - x0, p["id"] == sel_id)
    return out


def check_chart(f, tag, ch, exp, group, sel_id=None, add=None, inv=()):
    """inv：縱軸上下顛倒的圖（債市「看價格方向」），刻度字往下變大。"""
    """一組四張圖：標題列、主線（逐點）、長條、年度估計、直帶、名次、對齊、年份。"""
    want = exp["panels"][group]
    if not ch or len(ch["panels"]) != len(want):
        f.append(f"{tag}：小圖 {len((ch or {}).get('panels') or [])} 張，應有 {len(want)} 張")
        return
    i0, i1 = ch["i0"], ch["i1"]
    span = i1 - i0 + 1
    months = exp["months"]
    hits = {(p["hx"], p["hw"], p["hl"], p["hpw"]) for p in ch["panels"]}
    if len(hits) != 1:
        f.append(f"{tag}：四張圖的繪圖區左右邊界不一樣（月份上下沒有對齊）：{sorted(hits)[:3]}")
    for k, (cp, wp) in enumerate(zip(ch["panels"], want)):
        pid = f"{tag}「{wp['label']}」"
        if cp["id"] != wp["id"]:
            f.append(f"{pid}：順序不對（{cp['id']}）")
            continue
        main = next(s for s in wp["series"] if s["main"])
        hd = cp["head"]
        on_keys = [s["key"] for s in wp["series"] if s["dflt"]] + ([add] if add and any(s["key"] == add and not s["dflt"] for s in wp["series"]) else [])
        # 標題列：只有在沒有十字線（最新值）時才逐字比
        if i0 == 0 and i1 == exp["n"] - 1:
            want_h = dict(mk=wp["label"], nm=wp["nm"], m=f"最新 {months[main['last']]}", n=panel_val(wp, main, main["last"]), note=BOND_AXIS_INV if wp["id"] in inv else wp["note"], hint=wp["hint"], vk=main["key"])
            got_h = {x: hd.get(x) for x in want_h}
            if got_h != want_h:
                f.append(f"{pid}：標題列不對：{got_h} ≠ {want_h}")
            extras = [s for s in wp["series"] if not s["main"]]
            if bool(extras) != bool(hd.get("add")):
                f.append(f"{pid}：「加線」鈕應{'有' if extras else '沒有'}：{hd.get('add')}")
        # 債市：圖上方常駐一行灰字（畫的是殖利率、和價格反向）＋「看殖利率／看價格方向」切換（2026-12-10 會議 T4）
        if cp.get("pre") != wp.get("pre"):
            f.append(f"{pid}：圖上方的常駐灰字 {cp.get('pre')!r} ≠ {wp.get('pre')!r}")
        want_bi = [["y", "false" if wp["id"] in inv else "true", "看殖利率"], ["p", "true" if wp["id"] in inv else "false", "看價格方向"]] if wp["id"] == "bond" else []
        if cp.get("binv") != want_bi:
            f.append(f"{pid}：看殖利率／看價格方向切換 {cp.get('binv')} ≠ {want_bi}")
        # 主線（加線）逐點
        fit = fit_axis(cp["cal"], wp["scale"])
        if not fit:
            f.append(f"{pid}：格線與刻度字配不起來（{cp['cal'][:3]}）")
            continue
        a, b, res_ = fit
        if res_ > 0.15 or (b <= 0 if wp["id"] in inv else b >= 0):
            f.append(f"{pid}：格線位置和刻度字的數值對不上（最大誤差 {res_:.2f}px、斜率 {b:.3f}{'；這張圖應上下顛倒' if wp['id'] in inv else ''}）")
            continue
        fn = math.log if wp["scale"] == "log" else (lambda v: v)
        Y = lambda v: a + b * fn(v)   # noqa: E731
        hx, hw = cp["hx"], cp["hw"]
        X = lambda t: hx + (t - i0) / span * hw   # noqa: E731
        slot = hw / span
        if len(cp["cal"]) > 5:
            f.append(f"{pid}：Y 軸刻度太多（{len(cp['cal'])} 個；一張小圖最多 4～5 個）")
        if wp["kind"] == "bar":
            segs = {"+": [], "-": []}
            for bp in cp["bars"]:
                if bp["k"] != main["key"]:
                    f.append(f"{pid}：多畫了不該有的長條 {bp['k']}")
                segs[bp["sign"]] = segs.get(bp["sign"], []) + bp["segs"]
            idx_p = [i for i in range(i0, i1 + 1) if fin(main["values"][i]) and main["values"][i] >= 0]
            idx_n = [i for i in range(i0, i1 + 1) if fin(main["values"][i]) and main["values"][i] < 0]
            bw = max(0.8, slot - (2 if slot > 5 else 0.7 if slot > 2.4 else 0))
            for sign, idxs in (("+", idx_p), ("-", idx_n)):
                got = segs.get(sign) or []
                if len(got) != len(idxs):
                    f.append(f"{pid}：{'買超' if sign == '+' else '賣超'}長條 {len(got)} 根，資料有 {len(idxs)} 個月（正負要分兩種顏色）")
                    continue
                bad = [(i, g) for g, i in zip(got, idxs) if abs(g[0] - (X(i) + (slot - bw) / 2)) > 0.08 or abs(g[1] - Y(0)) > 0.12 or abs(g[2] - Y(main["values"][i])) > 0.12 or abs(g[3] - bw) > 0.011]
                if bad:
                    f.append(f"{pid}：長條的位置／高度和資料不符（{len(bad)} 根，例：{bad[:2]}）")
            zeros = [c for c in cp["cal"] if c[2] and "lng-zero" in c[2]]
            if len(zeros) != 1 or parse_tick(zeros[0][1]) != 0:
                f.append(f"{pid}：有正有負的長條要有一條標「0」的零線：{zeros}")
        else:
            lines = {x["k"]: x for x in cp["lines"]}
            if sorted(lines) != sorted(on_keys):
                f.append(f"{pid}：畫的線 {sorted(lines)} ≠ 應有 {sorted(on_keys)}（股市預設 S&P 500＋台灣加權、債市預設美國 10 年＋2 年，其他只有主線）")
            if main["key"] in lines and not lines[main["key"]]["main"]:
                f.append(f"{pid}：主線沒有標成主線（lng-main）")
            for key in on_keys:
                s = next(x for x in wp["series"] if x["key"] == key)
                pts = (lines.get(key) or {}).get("pts") or []
                idxs = [i for i in range(i0, i1 + 1) if fin(s["values"][i])]
                if len(pts) != len(idxs):
                    f.append(f"{pid} {key}：折線 {len(pts)} 個點，資料有 {len(idxs)} 個月")
                    continue
                bad = [(i, p_) for p_, i in zip(pts, idxs) if abs(p_[0] - X(i + 0.5)) > 0.08 or abs(p_[1] - Y(s["values"][i])) > 0.12]
                if bad:
                    f.append(f"{pid} {key}：折線和資料不符（{len(bad)} 個點，第一個不符在第 {bad[0][0]} 個月；起點／終點 y 要對得上值）")
        # 年度估計
        want_est = []
        for an in wp["annual"]:
            if an["b"] < i0 or an["a"] > i1:
                continue
            cl = lambda t: X(max(i0, min(i1 + 1, t)))   # noqa: E731
            x0, x1 = cl(an["a"]) + 0.5, cl(an["b"] + 1) - 0.5
            ya, yb = Y(0), Y(an["v"])
            want_est.append((an["y"], an["q"], "+" if an["v"] >= 0 else "-", [x0, min(ya, yb), max(1, x1 - x0), max(1, abs(yb - ya))]))
        got_est = cp["est"]
        if len(got_est) != len(want_est):
            f.append(f"{pid}：年度估計 {len(got_est)} 塊，應有 {len(want_est)} 塊")
        else:
            bad = [(w[0], g["r"], [round(v, 2) for v in w[3]]) for g, w in zip(got_est, want_est)
                   if g["y"] != w[0] or g["q"] != w[1] or g["sign"] != w[2] or any(abs(p_ - q_) > 0.03 for p_, q_ in zip(g["r"], w[3]))]
            if bad:
                f.append(f"{pid}：年度估計的年份、位置、寬（12 個月）、高（全年÷12）或樣式和資料不符（{len(bad)} 塊，例：{bad[:2]}）")
            nq = sum(1 for w in want_est if w[1])
            if cp["qs"] != sum(1 for w in want_est if w[1] and w[3][2] >= 6):
                f.append(f"{pid}：正負號不確定的年份要標「？」（{cp['qs']} 個，應 {nq} 個）")
        # 方向寫在圖上
        up_ = "殖利率降＝債券價格漲" if wp["id"] in inv else wp["up"]
        want_dir = ([f"↑ {up_}"] if up_ else []) + ([f"↓ {wp['down']}"] if wp["down"] else [])
        if cp["dir"] != want_dir:
            f.append(f"{pid}：圖上的方向說明 {cp['dir']} ≠ {want_dir}")
        if wp["lead"] and i0 == 0 and not any(t in wp["lead"]["labels"] for t in cp["gapT"]):
            f.append(f"{pid}：主線開始之前的空白要寫從哪個月開始（{wp['lead']['labels']}）：{cp['gapT']}")
        # 直帶
        bw_ = band_want(exp, i0, i1, hx, hw, sel_id)
        got_b = {b_["id"]: b_ for b_ in cp["bands"]}
        if sorted(got_b) != sorted(bw_):
            f.append(f"{pid}：直帶 {sorted(got_b)} ≠ 應有 {sorted(bw_)}（蒸發市值前 {BANDN} 名＋被選的段）")
        else:
            bad = [(i, (round(got_b[i]["x"], 2), round(got_b[i]["w"], 2), got_b[i]["on"]), (round(w[0], 2), round(w[1], 2), w[2])) for i, w in bw_.items()
                   if abs(got_b[i]["x"] - w[0]) > 0.05 or abs(got_b[i]["w"] - w[1]) > 0.05 or got_b[i]["on"] != w[2]]
            if bad:
                f.append(f"{pid}：直帶的 x 起訖（高點日 → 谷底日）或被選的樣式不對：{bad[:3]}")
        # 名次：只有每組最上面那張
        if k == 0:
            want_l = {i: (round(w[0] + w[1] / 2, 2), str(exp["eps"][i]["rank"]), w[2]) for i, w in bw_.items()}
            got_l = {x["id"]: (round(x["cx"], 2), x["t"], x["on"]) for x in cp["labs"]}
            if set(got_l) != set(want_l) or any(abs(got_l[i][0] - want_l[i][0]) > 0.05 or got_l[i][1:] != want_l[i][1:] for i in want_l):
                f.append(f"{pid}：名次圓圈要在每條直帶正上方、數字＝名次：{sorted(got_l.items())[:3]} ≠ {sorted(want_l.items())[:3]}")
        elif cp["labs"]:
            f.append(f"{pid}：只有最上面那張圖標名次（這張有 {len(cp['labs'])} 個）")
        # 2026-12-10 擁有者「都要加時間在橫軸」：每張小圖都有自己的年份（以前只標在每組最下面那張）；
        # 標籤疊字、裁切與事件編號的碰撞由 tests/test_xaxis_time.py 檢查
        if len(cp["yrs"]) < 2:
            f.append(f"{pid}：每張小圖都要標年份（這張 {len(cp['yrs'])} 個）")
        if i0 == 0 and i1 == exp["n"] - 1:
            ys = [int(y) for y in cp["yrs"]]
            if not ys or any(y % 5 for y in ys):
                f.append(f"{pid}：全期的年份刻度要是 5 的倍數：{ys}")


def check_rank(f, tag, rk, exp, key=None, sel_id=None):
    """② 排行：key＝排法（gdp／loss／dd；預設＝名次的排法 rank_by＝gdp）。"""
    E, eps = exp["ev"], exp["eps"]
    rank_by = exp["rank_by"]
    key = key or rank_by
    order = E["orders"][key]
    rows = rk.get("rows") or []
    if [r["id"] for r in rows] != order:
        f.append(f"{tag}：排行順序 ≠ JSON 的 orders.{key}（前 3：{[r['id'] for r in rows][:3]} vs {order[:3]}）")
        return
    if rk.get("sort") != key:
        f.append(f"{tag}：排行標的排序是 {rk.get('sort')}，應 {key}")
    # 名次＝占全球 GDP（2026-12-10 會議）。依蒸發市值或跌幅排時最左欄仍是名次（不連號）：表頭「GDP 名次」、列表上方一句說明；
    # 數字欄＝這種排法的數字；最右欄平常是跌幅，依跌幅排時改放占全球 GDP（表頭「占 GDP」），不重複
    name = {"gdp": "占全球 GDP", "loss": "蒸發市值", "dd": "跌幅"}
    want_hd = ["名次" if key == rank_by else "GDP 名次", "這一段", name[key], "占 GDP" if key == "dd" else "跌幅"]
    want_cap = [] if key == rank_by else [f"依{name[key]}由大到小排。最左欄仍是占全球 GDP 的名次（和圖上直帶的編號、每週討論順序相同），所以不連號。"]
    if rk.get("hd") != want_hd or rk.get("cap") != want_cap:
        f.append(f"{tag}：排行表頭／說明 {rk.get('hd')} {rk.get('cap')} ≠ {want_hd} {want_cap}")
    check_rank_head(f, tag, rk, key, rank_by)
    for r in rows:
        if re.match(r"^\d{4}", r.get("nm") or "") or (r.get("nm") or "").endswith("（進行中）"):
            f.append(f"{tag}：段名不該再帶開頭的年份或結尾的「（進行中）」：{r['nm']}")
            break
    val = {"loss": lambda p: p["loss_bn"], "gdp": lambda p: p["gdp_pct"], "dd": lambda p: p["dd_pct"]}[key]
    txt = {"loss": ep_loss, "gdp": ep_gdp, "dd": ep_dd}[key]
    tail = ep_gdp if key == "dd" else ep_dd
    if [str(eps[i]["rank"]) for i in E["orders"][rank_by]] != [str(k) for k in range(1, len(order) + 1)]:
        f.append(f"{tag}：名次要等於 orders.{rank_by} 的順序（1、2、3…）")
    mx = max(val(eps[i]) or 0 for i in order)
    bad, bars = [], []
    for r in rows:
        p = eps[r["id"]]
        want = dict(n=str(p["rank"]), y=ep_years(p), nm=ep_short(p), v=txt(p), vk=key, dd=tail(p), open=p["open"], tag="BUTTON",
                    exp="true" if r["id"] == sel_id else "false")
        got = {k: r[k] for k in want}
        if got != want:
            bad.append((r["id"], {k: (got[k], want[k]) for k in want if got[k] != want[k]}))
        bars.append((r["id"], r["bar"], 100 * (val(p) or 0) / mx, r["barPx"]))
    if bad:
        f.append(f"{tag}：排行列的字不對（{len(bad)} 列，例：{bad[:2]}）")
    off = [(i, b, round(w, 2)) for i, b, w, _ in bars if b is None or abs(b - w) > 0.06]
    if off:
        f.append(f"{tag}：長條長度要和{name[key]}成比例（{len(off)} 列，例：{off[:3]}）")
    px = [(b, p_) for _, b, _, p_ in bars if b and p_]
    if px and any(abs(p_ / px[0][1] - b / px[0][0]) > 0.02 for b, p_ in px if b > 5):
        f.append(f"{tag}：畫出來的長條像素寬度和數字不成比例")


HD_SEG_OFF = 12      # 表頭「這一段」和下面段名欄左緣最多差幾 px（表頭的字 11.5px：一個字寬）
HD_LINES_GDP = 2     # 不依名次排（蒸發市值、跌幅）時表頭第一格「GDP 名次」最多折幾行（2026-12-07 第二輪起第一欄放寬到 3.2em）


def check_rank_head(f, tag, rk, key, rank_by="gdp"):
    """排行表頭的版面：第一格的行數（依名次的排法排＝1 行「名次」；其他排法＝「GDP 名次」最多 HD_LINES_GDP 行），其餘每格 1 行；
    每一格的字都在表頭的左右邊界內、相鄰兩格的字不相疊；整頁不橫捲。"""
    G, box, page = rk.get("hdG") or [], rk.get("hdBox") or {}, rk.get("page") or {}
    if len(G) != 4 or not box:
        f.append(f"{tag}：量不到排行表頭的四格（{len(G)} 格）")
        return
    first_max = 1 if key == rank_by else HD_LINES_GDP
    if not (1 <= G[0]["lines"] <= first_max):
        f.append(f"{tag}：表頭第一格「{G[0]['t']}」折成 {G[0]['lines']} 行（最多 {first_max} 行）")
    more = [(g["t"], g["lines"]) for g in G[1:] if g["lines"] != 1]
    if more:
        f.append(f"{tag}：表頭其餘各格應該各一行：{more}")
    out = [(g["t"], round(g["l"], 1), round(g["r"], 1)) for g in G if g["l"] < box["l"] - 0.5 or g["r"] > box["r"] + 0.5]
    if out:
        f.append(f"{tag}：表頭的字超出表頭的左右邊界（{round(box['l'], 1)}～{round(box['r'], 1)}）：{out}")
    lap = [(a["t"], round(a["r"], 1), b["t"], round(b["l"], 1)) for a, b in zip(G, G[1:]) if a["r"] > b["l"] - 2]
    if lap:
        f.append(f"{tag}：表頭相鄰兩格的字疊在一起或貼在一起（前一格的右緣、後一格的左緣，至少要隔 2px）：{lap}")
    if page.get("sw", 0) > page.get("cw", 0) + 1:
        f.append(f"{tag}：整頁橫捲了（頁寬 {page.get('sw')}／{page.get('cw')}）")


def check_rank_cols(f, a, b, na="占全球 GDP", nb="蒸發市值"):
    """兩種排法（a＝依名次排、b＝另一種）之間：表頭右邊兩格的字右緣、每一列四欄的左右位置都要相同——放寬的只有表頭第一欄，別的欄沒有被擠到。"""
    ga, gb, ca, cb = a.get("hdG") or [], b.get("hdG") or [], a.get("cols"), b.get("cols")
    if len(ga) != 4 or len(gb) != 4 or not ca or not cb:
        f.append(f"② 排行：{na}／{nb}兩種排法的表頭或第一列量不到，無法比欄位位置")
        return
    moved = [(x["t"], y["t"], round(x["r"], 1), round(y["r"], 1)) for x, y in list(zip(ga, gb))[2:] if abs(x["r"] - y["r"]) > 0.6]
    if moved:
        f.append(f"② 排行：切到{nb}後，表頭右邊兩格的位置變了（{na}排的右緣 → {nb}排的右緣）：{moved}")
    off = [(x[0], [round(v, 1) for v in x[1:]], [round(v, 1) for v in y[1:]]) for x, y in zip(ca, cb)
           if None in x[1:] or None in y[1:] or abs(x[1] - y[1]) > 0.6 or abs(x[2] - y[2]) > 0.6]
    if off:
        f.append(f"② 排行：切到{nb}後，每一列的欄位位置變了（欄, {na}排的左右, {nb}排的左右）：{off}")
    # 「這一段」那一格（彈性欄）讓出寬度給第一格之後，仍要對著下面的段名欄：左緣和段名欄的左緣差不超過一個表頭字寬（HD_SEG_OFF）
    for name, g, c in ((na, ga, ca), (nb, gb, cb)):
        seg, col = g[1], next((x for x in c if x[0] == ".lng-rk-t"), None)
        if not col or col[1] is None or abs(seg["l"] - col[1]) > HD_SEG_OFF:
            f.append(f"② 排行（依{name}排）：表頭「這一段」沒有對著下面的段名欄（字的左緣 {round(seg['l'], 1)}、段名欄左緣 {col and col[1] and round(col[1], 1)}，最多差 {HD_SEG_OFF}px）")


def check_card(f, tag, d, p, exp):
    if not d or d.get("id") != p["id"]:
        f.append(f"{tag}：點了 {p['id']} 之後沒有展開它的小卡：{(d or {}).get('id')}")
        return
    if d["row"] != p["id"] or not d["afterRow"]:
        f.append(f"{tag}：小卡要緊接在被點的那一列下面")
    # 2026-12-07：標題旁邊已經有「進行中」標籤，段名結尾的「（進行中）」不再寫一次（進行中的段：標題裡 0 個「進行中」、標籤 1 個，見下面）
    if d["h4"] != f"第 {p['rank']} 名　" + re.sub(r"\s*（進行中）$", "", p["name"]) or "進行中" in d["h4"]:
        f.append(f"{tag}：小卡標題 {d['h4']!r}（段名結尾的「（進行中）」不該再寫，旁邊有標籤）")
    got = [(t["l"], t["v"], t["s"]) for t in d["tiles"]]
    want = card_want(p)
    if got != want:
        diff = [(g, w) for g, w in zip(got, want) if g != w] or [(len(got), len(want))]
        f.append(f"{tag}：小卡的 6 個數字不對：{diff[:2]}")
    by = exp["by"]
    evs = [x for x in p["events"] if x["id"] in by]
    want_ev = [x["id"] for x in evs][:EVN]
    if [x["id"] for x in d["evs"]] != want_ev:
        f.append(f"{tag}：小卡上的事件應是段內前 {EVN} 個：{[x['id'] for x in d['evs']]} ≠ {want_ev}")
    for x, w in zip(d["evs"], evs):
        e = by[w["id"]]
        if not (x["t"].startswith(e["date"] + e["name"])):
            f.append(f"{tag}：事件 {e['id']} 要寫日期＋名稱：{x['t']!r}")
            break
    if len(evs) > EVN and d["evMore"] != f"另外 {len(evs) - EVN} 個在下面「更多」的事件表裡。":
        f.append(f"{tag}：段內事件超過 {EVN} 個時要說其他的在「更多」：{d['evMore']!r}")
    if not evs and not d["noev"]:
        f.append(f"{tag}：沒有段內事件的段要寫出來")
    if not d["more"] or d["more"]["open"] or not d["more"]["sum"].startswith("更多"):
        f.append(f"{tag}：其他明細要收在預設關閉的「更多」：{d['more']}")
    on_axis = exp["on_axis"](p["peak_date"])
    if d["go"] != on_axis:
        f.append(f"{tag}：「在時間軸上看」鈕應{'有' if on_axis else '沒有'}")
    if not on_axis and "標不出來" not in (d["na"] or ""):
        f.append(f"{tag}：高點早於時間軸的段要說標不出來：{d['na']!r}")
    if p["open"] and (not d["openNote"] or "之後都還會變" not in d["openNote"] or d["tags"].count("進行中") != 1):
        f.append(f"{tag}：進行中的段要常駐寫「之後都還會變」並標「進行中」：{d['openNote']!r} {d['tags']}")


def xcheck_want(x):
    over = f"（{'、'.join(o['m'] for o in x['over'][:6])}{'…' if len(x['over']) > 6 else ''}）" if x["n_over"] else ""
    return (f"{x['name']}：{x['a']} 和 {x['b']} 每月核對 {fix(x['n'], 0)} 個月（{x['first']}～{x['last']}），最大差 {fix(x['max_abs'], 3)} 個百分點；"
            f"差超過 {x['thr']} 個百分點的 {fix(x['n_over'], 0)} 個月{over}。")


ZM_TITLE = "這一段下跌期間，股、債、匯、商品和台股各自怎麼動？"


def check_zm(f, tag, z, exp, pid, items=None, lead=None, geo=True):
    """②½：位置（② 與 ③ 之間）、選單（名次順序）、結論一句、11 張小圖（各自一句、沒有資料的寫從哪一年起、有資料的畫線＋高點低點＋時間）。"""
    if not z:
        f.append(f"{tag}：找不到「{ZM_TITLE}」那張卡")
        return
    p = exp["eps"][pid]
    if items is None:
        items, lead = exp["zm"][pid]
    if z.get("h") != ZM_TITLE or not z.get("afterEvents") or not z.get("beforeTw"):
        f.append(f"{tag}：標題 {z.get('h')!r}、要放在 ② 下面、③ 上面（{z.get('afterEvents')}／{z.get('beforeTw')}）")
    if z.get("sel") != pid or z.get("leadId") != pid:
        f.append(f"{tag}：選單與內容應是 {pid}：選單 {z.get('sel')}、內容 {z.get('leadId')}")
    if z.get("opts") != exp["ev"]["orders"][exp["rank_by"]]:
        f.append(f"{tag}：選單要列出 {exp['ev']['n_ep']} 段、照名次排")
    if z.get("sum") != lead:
        f.append(f"{tag}：最上面的結論 {z.get('sum')!r} ≠ {lead!r}")
    if z.get("why") != "這裡只列各自漲跌多少，不代表彼此有因果關係。殖利率往上＝債券價格跌；美元兌新台幣數字變大＝新台幣貶值。":
        f.append(f"{tag}：要常駐一句「不代表因果」與方向說明：{z.get('why')!r}")
    if z.get("how") != ZM_HOW:
        f.append(f"{tag}：要常駐一句灰字說明兩種算法：{z.get('how')!r}")
    if z.get("perWrap") not in (None, 1):
        f.append(f"{tag}：「高點 … → 谷底 …」日期被折到兩行（{z.get('perWrap')} 段）")
    if bool(z.get("go")) != exp["on_axis"](p["peak_date"]):
        f.append(f"{tag}：「在 ① ③ 的時間軸上看這一段」鈕應{'有' if exp['on_axis'](p['peak_date']) else '沒有'}")
    cells = z.get("cells") or []
    if not any(o["has"] for o in items):
        want = f"這一段（{p['peak_date'][:7]}～{p['trough_date'][:7]}）在月資料開始（{exp['site']['start']}）之前，小圖畫不出來；上面那句是 ② 的日線數字。"
        if cells or z.get("none") != want:
            f.append(f"{tag}：整段在月資料之前要只寫一句、不擺空框：{z.get('none')!r}、框 {len(cells)} 個")
        return
    if z.get("none"):
        f.append(f"{tag}：有資料的段不該出現「畫不出來」那句：{z.get('none')!r}")
    if [c["t"] for c in cells] != list(ZM_IDS):
        f.append(f"{tag}：小圖要依序是 {list(ZM_IDS)}：{[c['t'] for c in cells]}")
        return
    bad = []
    for c, o in zip(cells, items):
        if not (c["h"] or "").startswith(o["head"]):
            bad.append((o["id"], "名稱", c["h"], o["head"]))
        if o["txt"] and (c["v"] != o["txt"] or c["vh"] != o["how"]):
            bad.append((o["id"], "一句", c["v"], o["txt"], c["vh"]))
        if not o["has"]:
            want = o["note"] or f"這段期間沒有月資料可畫（月資料從 {o['first']} 起）"
            if not c["empty"] or c["svg"] or (c.get("ss") or [""])[-1] != want:
                bad.append((o["id"], "沒有資料", c.get("ss"), c["svg"]))
            continue
        if not c["svg"] or c["empty"]:
            bad.append((o["id"], "有資料要畫圖", c["svg"]))
            continue
        if not o["txt"] and not (c["s"] or "").startswith(o["note"] or o["why"]):
            bad.append((o["id"], "算不出來", c["s"], o["note"] or o["why"]))
        if len(c["yrs"]) < 2:
            bad.append((o["id"], "橫軸時間", c["yrs"]))
        # 2026-12-31：橫軸標籤要等距（以月計）；拿掉擠在一起的標籤會變成「半年接一年」
        try:
            ms = [int(y[:4]) * 12 + (int(y[5:7]) - 1 if len(y) >= 7 else 0) for y in c["yrs"]]
            if len({b_ - a_ for a_, b_ in zip(ms, ms[1:])}) > 1:
                bad.append((o["id"], "橫軸間隔不一致", c["yrs"]))
        except ValueError:
            bad.append((o["id"], "橫軸標籤不是年月", c["yrs"]))
        # 原油：圖是布蘭特月平均、數字是 WTI 日線時要有一行說明；其他卡片不該有
        want_dn = ZM_DNOTE if o["id"] == "brent" and o["how"] == "d" else None
        if (c.get("dn") or None) != want_dn:
            bad.append((o["id"], "布蘭特／WTI 說明", c.get("dn"), want_dn))
        in_win = lambda d_: o["i0"] <= exp["t_of"](d_) <= o["i1"] + 1   # noqa: E731
        wm = [x for x, d_ in (("高點", p["peak_date"]), ("低點", p["trough_date"])) if in_win(d_)]
        if c["marks"] != wm or c["nMark"] != len(wm):
            bad.append((o["id"], "高點低點標示", c["marks"], c["nMark"], wm))
        g = c.get("geo") or {}
        if geo and (g.get("xOver") or g.get("mkOver") or g.get("out")):
            bad.append((o["id"], "字互相蓋住或超出圖", g))
        vals = zm_values(exp["site"], o["id"], p)
        n_fin = sum(1 for i in range(o["i0"], o["i1"] + 1) if fin(vals[i]))
        if o["kind"] == "flow":
            if sum(c["bars"]) != n_fin:
                bad.append((o["id"], "長條根數", c["bars"], n_fin))
        elif c["pts"] != n_fin:
            bad.append((o["id"], "折線點數", c["pts"], n_fin))
    if bad:
        f.append(f"{tag}：小圖不對（{len(bad)} 張，例：{bad[:3]}）")


def check_zm_daily(f, tag, z, p):
    """② 有日線同期變動的標的：②½ 那一句的數字必須和 ② 的「同期變動」那一格（以及小卡的「台股同期」）是同一個數字、同樣寫法。
    期望值直接從 ② 的欄位（events.moves、tw.chg_pct）照 ② 的寫法組出來，不經過 zm_want。"""
    if not z:
        return
    cells = {c["t"]: c for c in z.get("cells") or []}
    mv, tw = p.get("moves") or {}, p.get("tw") or {}
    bad = []
    for tid, key in (("spx", "spx"), ("us2y", "us2y"), ("us10y", "tnx"), ("dxy", "dxy"), ("brent", "oil"), ("gold", "gold"), ("twii", None)):
        v = (tw.get("chg_pct") if tw.get("ok") else None) if key is None else mv.get(key)
        if not fin(v):
            continue
        if key in ("us2y", "tnx"):
            want = move_want(dict(unit="bp"), v)
        elif key is None:
            want = f"{sg(v, 2)}%"   # 小卡「台股同期」那格
        else:
            want = re.sub(r"^[▲▼] ", "", move_want(dict(unit="%"), v))
        got = (cells.get(tid) or {}).get("v") if cells else None
        in_sum = want in (z.get("sum") or "") if tid not in ("us2y", "us10y") else (want in (z.get("sum") or ""))
        if cells and (not got or not got.startswith(ZM_DAILY) or want not in got):
            bad.append((tid, "那一句", got, want))
        if tid in ("us2y", "us10y") and want not in (z.get("sum") or ""):
            bad.append((tid, "結論", want))
        if not in_sum and tid not in ("us2y", "us10y"):
            # 結論只列漲跌最多的前三個；被列出來的那一個要和 ② 同一個數字
            nm = {"spx": "S&P 500", "twii": "台灣加權", "dxy": "美元指數", "brent": "原油（WTI）", "gold": "黃金"}[tid]
            m_ = re.search(re.escape(nm) + r" ([+−±][0-9.,]+%)", z.get("sum") or "")
            if m_ and m_.group(1) != want:
                bad.append((tid, "結論", m_.group(1), want))
    if bad:
        f.append(f"{tag}：和 ② 的日線同期變動不是同一個數字（{len(bad)} 處，例：{bad[:3]}）")


def zm_values(site, tid, p):
    """②½ 那張小圖畫的序列（融資：證交所上市那條算不出這一段的變化時改用央行那條）。"""
    grp, sid = ZM_SRC[tid][:2]
    if grp != "tw":
        return next(x for x in next(m for m in site["markets"] if m["id"] == grp)["series"] if x["id"] == sid)["values"]
    row = next(r for r in site["tw"]["rows"] if r["id"] == sid)
    if sid != "margin":
        return row["series"][0]["values"]
    it = next(o for o in zm_want(site, p) if o["id"] == "margin")
    return next(s_ for s_ in row["series"] if s_["id"] == it["series"])["values"]


def check_hover(f, res, exp, cfg):
    hv, off = res.get("hover") or {}, res.get("hoverOff") or {}
    i, months = cfg["hoverI"], exp["months"]
    for g in ("markets", "tw"):
        want = [dict(m=months[i], n=panel_val(p, next(s for s in p["series"] if s["main"]), i)) for p in exp["panels"][g]]
        got = [dict(m=h_["m"], n=h_["n"]) for h_ in hv.get(g) or []]
        if got != want:
            f.append(f"滑過圖：{g} 的四張圖左上角要一起換成 {months[i]} 的數字：{got} ≠ {want}")
        xs = hv.get("xm" if g == "markets" else "xt") or []
        if len(xs) != 4 or any(x is None for x in xs) or len(set(xs)) != 1:
            f.append(f"滑過圖：{g} 四張圖都要在同一個 x 出現直線：{xs}")
        wl = [f"最新 {months[next(s for s in p['series'] if s['main'])['last']]}" for p in exp["panels"][g]]
        if [h_["m"] for h_ in off.get(g) or []] != wl or any(x is not None for x in off.get("xm" if g == "markets" else "xt") or [1]):
            f.append(f"滑鼠移開：{g} 要回到最新值、直線消失：{[h_['m'] for h_ in off.get(g) or []]}")
    if (hv.get("xm") or [None])[0] != (hv.get("xt") or [None])[0]:
        f.append(f"滑過圖：① 與 ③ 的直線 x 要一樣（同一條月份軸）：{hv.get('xm')} vs {hv.get('xt')}")
    fp = next(p for p in exp["panels"]["tw"] if p["id"] == "tw-foreign")
    main = next(s for s in fp["series"] if s["main"])
    for k in cfg["twIdx"]:
        w = panel_val(fp, main, k)
        g_ = (res.get("hoverTw") or {}).get(str(k))
        if g_ != w:
            f.append(f"外資那張圖第 {k} 個月（{months[k]}）的數字：{g_!r} ≠ {w!r}")
    n = exp["n"]
    ks = res.get("keys") or {}
    if ks.get("markets") != [months[n - 2]] * 4 or ks.get("tw") != [months[n - 2]] * 4:
        f.append(f"鍵盤：按 End 再按左鍵，八張圖都要在 {months[n - 2]}：{ks}")
    if not (res.get("keysOff") or "").startswith("最新"):
        f.append(f"鍵盤：圖失去焦點後要回到最新值：{res.get('keysOff')!r}")


def check_vis(f, tag, v, exp):
    if not v:
        f.append(f"{tag}：量不到樣式")
        return
    var = v["vars"]
    toks = {"equity": "--s2", "bond": "--s3", "fx": "--s1", "commodity": "--s7"}
    for p in exp["panels"]["markets"]:
        k = next(s["key"] for s in p["series"] if s["main"])
        ln = v["lines"].get(k)
        if not ln or norm_c(ln["stroke"]) != norm_c(var[toks[p["id"]]]) or ln["w"] < 1.6 or ln["op"] < 0.9:
            f.append(f"{tag}：{p['label']} 主線要用市場代表色 {toks[p['id']]}、線寬 ≥ 1.6、不透明：{ln}")
    for k, tok in (("tw.twii", "--s10"), ("tw.usdtwd", "--s9"), ("tw.margin_twse", "--s6")):
        ln = v["lines"].get(k)
        if not ln or norm_c(ln["stroke"]) != norm_c(var[tok]) or ln["w"] < 1.6:
            f.append(f"{tag}：③ {k} 線要用 {tok}、線寬 ≥ 1.6：{ln}")
    bars = v["bars"]
    if norm_c((bars.get("pos") or {}).get("fill")) != norm_c(var["--up"]) or norm_c((bars.get("neg") or {}).get("fill")) != norm_c(var["--down"]):
        f.append(f"{tag}：外資長條：買超要用 --up、賣超要用 --down：{bars}")
    if len(v["bands"]) < 8 or any(b["op"] < 0.06 or b["w"] < BMIN - 0.01 for b in v["bands"]) or any(norm_c(b["fill"]) != norm_c(var["--ink"]) for b in v["bands"]):
        f.append(f"{tag}：灰色直帶要看得見（--ink、不透明度 ≥ 0.06、至少 {BMIN}px 寬）：{v['bands'][:2]}")
    if not v["rkBar"] or any(b["a"] < 0.9 or b["h"] < 6 or norm_c(b["bg"]) != norm_c(var["--accent"]) for b in v["rkBar"]):
        f.append(f"{tag}：排行長條要看得見（強調色、高 ≥ 6px）：{v['rkBar'][:2]}")


def check_selvis(f, tag, v):
    var = v["vars"]
    if not v["bandOn"] or any(norm_c(b["fill"]) != norm_c(var["--accent"]) or b["op"] < 0.25 for b in v["bandOn"]):
        f.append(f"{tag}：被選的直帶要換成強調色、比灰色直帶深：{v['bandOn'][:2]}")


def norm_c(c):
    return re.sub(r"\s+", "", c or "")


def check_themes(f, light, dark):
    if not light or not dark:
        f.append("跨主題比對：缺亮色或暗色其中一邊的樣式")
        return
    ks = [k for k in light["lines"] if k in dark["lines"]]
    same = [k for k in ks if norm_c(light["lines"][k]["stroke"]) == norm_c(dark["lines"][k]["stroke"])]
    if len(ks) < 7 or len(same) > len(ks) // 3:
        f.append(f"跨主題比對：亮、暗兩個主題的折線顏色幾乎一樣（{len(same)}／{len(ks)} 條相同：{same[:4]}）")
    if norm_c(light["bands"][0]["fill"]) == norm_c(dark["bands"][0]["fill"]):
        f.append("跨主題比對：灰色直帶在亮、暗主題下顏色一樣（暗色要換成淺色）")
    if norm_c(light["vars"]["--accent"]) == norm_c(dark["vars"]["--accent"]) or norm_c(light["vars"]["--surface"]) == norm_c(dark["vars"]["--surface"]):
        f.append("跨主題比對：強調色或底色在亮、暗主題下一樣")


def check_sel_state(f, tag, st, exp, sel_id, i0=0, i1=None):
    i1 = exp["n"] - 1 if i1 is None else i1
    for g in ("markets", "tw"):
        s = st[g]
        if (s["i0"], s["i1"]) != (i0, i1):
            f.append(f"{tag}：{g} 的期間 {s['i0']}～{s['i1']} ≠ {i0}～{i1}")
        if sel_id:
            p = exp["eps"][sel_id]
            in_view = exp["t_of"](p["trough_date"]) >= i0 and exp["t_of"](p["peak_date"]) < i1 + 1
            if in_view:
                bw_ = band_want(exp, i0, i1, s["hx"], s["hw"], sel_id)[sel_id]
                if s["on"] != [sel_id] * 4 or any(abs(x - bw_[0]) > 0.05 or abs(w - bw_[1]) > 0.05 for x, w in s["onBands"]):
                    f.append(f"{tag}：{g} 四張圖都要把 {sel_id} 的直帶換成被選的樣式、x 起訖＝高點／谷底：{s['on']} {s['onBands'][:1]} vs {bw_}")
                if s["labOn"] != [sel_id]:
                    f.append(f"{tag}：{g} 最上面那張圖的名次 {sel_id} 要變色：{s['labOn']}")
            note = s["note"] or ""
            if f"已選：第 {p['rank']} 名　{p['name']}" not in note or "取消選取" not in note:
                f.append(f"{tag}：{g} 圖上方要寫「已選：第 {p['rank']} 名 …」與「取消選取」：{note!r}")
        else:
            if s["on"] or s["labOn"] or s["note"]:
                f.append(f"{tag}：{g} 沒有選東西時不該有被選的直帶／名次／說明：{s['on']} {s['labOn']} {s['note']!r}")


def judge(res, exp, cfg, width):
    f = []
    if res.get("errs"):
        f.append(f"JS 錯誤：{res['errs'][:3]}")
    if res.get("timeouts"):
        f.append(f"等不到目標狀態：{res['timeouts']}")
    if res.get("notReady") is not None:
        f.append(f"分頁沒有畫出來：{res['notReady']!r}")
        return f
    if res.get("cut") is not None:
        f.append(f"探針在第 {res['cut']} 步用完時間")
    E, site, n = exp["ev"], exp["site"], exp["n"]
    # 1. 版面與字
    want_p = f"{site['start'][:4]} 年到現在，全球四大市場與台股放在同一條時間軸上；灰色直帶＝全球股市跌最兇的 {BANDN} 段，編號＝占全球 GDP 排名，也是每週討論的順序。"
    if res.get("head") != {"h2": "時間軸：四大市場、重大事件、台股", "p": want_p}:
        f.append(f"分頁標題與說明：{res.get('head')}")
    titles = [(c or {}).get("h") for c in res.get("cards") or []]
    want_t = ["① 四大市場：股市、債市、匯市、商品", f"② 近 50 年全球股市最大的 {E['n_ep']} 次下跌（依占全球 GDP 排名＝每週討論順序）",
              f"③ 台股 {site['start'][:4]} 年至今：加權指數、外資、新台幣、融資"]
    if titles != want_t:
        f.append(f"三張卡的標題：{titles} ≠ {want_t}")
    sub2 = ((res.get("cards") or [None, {}])[1] or {}).get("sub") or ""
    if E["names_note"] not in sub2:
        f.append(f"② 的說明要常駐寫「{E['names_note']}」：{sub2!r}")
    if res.get("lim"):
        f.append(f"新版面不該再有橘色限制框（{res['lim']} 個）：限制收在最下面的點開處")
    if res.get("detailsOutside"):
        f.append(f"一進分頁就有 {res['detailsOutside']} 個點開處是打開的（應全部預設關閉）")
    if res.get("empty") != "時間軸：四大市場、重大事件、台股時間軸還沒有資料。":
        f.append(f"資料不見時的訊息：{res.get('empty')!r}")
    # 2. 圖
    for g in ("markets", "tw"):
        check_chart(f, f"{'①' if g == 'markets' else '③'}（預設）", (res.get("chart0") or {}).get(g), exp, g)
    c0 = res.get("chart0") or {}
    hm = {(p["hx"], p["hw"], p["hl"], p["hpw"]) for g in ("markets", "tw") for p in (c0.get(g) or {}).get("panels") or []}
    if len(hm) != 1:
        f.append(f"① 與 ③ 八張圖的繪圖區左右邊界要一樣（月份上下對齊）：{sorted(hm)[:3]}")
    if res.get("chips0") != [["all", "true", "全部"], ["20", "false", "近 20 年"], ["10", "false", "近 10 年"]]:
        f.append(f"期間鈕（沒選段時沒有「所選這一段」）：{res.get('chips0')}")
    # 3. 排行
    check_rank(f, "② 排行（預設）", res.get("rank0") or {}, exp)
    if len((res.get("rank0") or {}).get("rows") or []) != E["n_ep"]:
        f.append(f"② 預設要列出全部 {E['n_ep']} 段")
    if res.get("sortChips") != [[k, "true" if k == exp["rank_by"] else "false", SORT_LAB[k]] for k in SORTS]:
        f.append(f"排法切換鈕（預設占全球 GDP，另有蒸發市值、跌幅）：{res.get('sortChips')}")
    if res.get("gray2") != [SORT_WEAK, RANK_SCOPE]:
        f.append(f"② 排法下方要常駐兩行灰字（三種排法各自的缺點、排名用全球股市而圖只畫美股與台股）：{res.get('gray2')}")
    if "占全球 GDP＝蒸發市值 ÷ 前一年的全球 GDP" not in sub2:
        f.append(f"② 的說明要寫占全球 GDP 怎麼算：{sub2!r}")
    oth0 = res.get("others0") or {}
    if oth0.get("sum") != f"另外 {len(E['others'])} 個事件不在這 {E['n_ep']} 段裡（點開看）" or oth0.get("open") or not oth0.get("inCard"):
        f.append(f"其他事件的點開處：{oth0}")
    # 4. 最下面
    ft, f0 = res.get("foot") or {}, res.get("foot0") or {}
    if f0.get("sum") != "資料來源、規則與限制" or f0.get("open") or not f0.get("last") or f0.get("insideCard"):
        f.append(f"最下面要有預設關閉的「資料來源、規則與限制」：{f0}")
    if ft.get("lim") != E["limits"] or ft.get("rules") != E["rules"] or not ft.get("visible"):
        f.append("「資料來源、規則與限制」裡的限制與規則要逐句等於 JSON")
    if ft.get("basis") != site["basis_note"] or ft.get("twNotes", [])[-len(site["tw"]["notes"]):] != site["tw"]["notes"]:
        f.append("① 的口徑說明與 ③ 的 notes 要放在最下面的點開處")
    if ft.get("srcRows") != len(site.get("sources") or []) or ft.get("ann") != exp["ann"] or ft.get("nums") != 2:
        f.append(f"來源表 {ft.get('srcRows')} 列、年度估計表 {ft.get('ann')} 列、看數字 {ft.get('nums')} 個：應 {len(site.get('sources') or [])}／{exp['ann']}／2")
    q = site.get("quality") or {}
    for x in q.get("recon") or []:
        if x.get("note") and f"{x['name']}：{x['note']}" not in (ft.get("reconN") or []):
            f.append(f"對帳說明少了「{x['name']}」那一行")
    # 5. 互動
    check_hover(f, res, exp, cfg)
    al = res.get("addList") or []
    ap = next(p for p in exp["panels"]["markets"] if p["id"] == cfg["addPanel"])
    if [a_[:2] for a_ in al] != [[s["key"], "true" if s["dflt"] else "false"] for s in ap["series"] if not s["main"]]:
        f.append(f"加線清單要列出同一張圖的其他線（股市的台灣加權預設開、那斯達克 100 預設關）：{al}")
    dfl = [s["key"] for s in ap["series"] if s["dflt"]]
    ao = res.get("addOn") or {}
    if sorted(ao.get("lines") or []) != sorted(dfl + [cfg["addKey"]]) or (ao.get("stored") or {}).get(cfg["addKey"]) is not True or ao.get("focus") != cfg["addKey"]:
        f.append(f"加線：打開一條後要多畫那一條、記在瀏覽器、焦點留在那顆：{ao.get('lines')} {ao.get('stored')} {ao.get('focus')}")
    if ao.get("chart"):
        check_chart(f, "①（加一條線）", ao["chart"], exp, "markets", add=cfg["addKey"])
    xs = (ao.get("head") or {}).get("xs") or []
    if [x["k"] for x in xs] != [s["key"] for s in ap["series"] if not s["main"] and (s["dflt"] or s["key"] == cfg["addKey"])]:
        f.append(f"加線後標題列下面要列出開著的線與它的數字：{xs}")
    if sorted(res.get("addOff") or []) != sorted(dfl):
        f.append(f"加線再關掉後回到預設的線：{res.get('addOff')}")
    check_rank(f, "② 排行（蒸發市值）", res.get("rankLoss") or {}, exp, key="loss")
    check_rank(f, "② 排行（跌幅）", res.get("rankDd") or {}, exp, key="dd")
    check_rank_cols(f, res.get("rank0") or {}, res.get("rankLoss") or {}, "占全球 GDP", "蒸發市值")
    check_rank_cols(f, res.get("rank0") or {}, res.get("rankDd") or {}, "占全球 GDP", "跌幅")
    sl_ = res.get("sortLoss") or {}
    if sl_.get("pressed") != ["false", "true", "false"] or sl_.get("stored") != "loss" or sl_.get("focus") != "loss":
        f.append(f"排法切換：鈕的狀態、記住的值（lng:rank）、焦點：{sl_}")
    if res.get("rankBack") != E["orders"][exp["rank_by"]]:
        f.append("切回占全球 GDP 後順序要回到名次")
    # 債市「看價格方向」：縱軸上下顛倒（刻度字仍是殖利率、往下變大）、標題列與圖上的方向字跟著換、記在瀏覽器；切回後記成 false
    bi = res.get("binv") or {}
    if bi.get("missing") or not bi.get("chart"):
        f.append("債市沒有「看價格方向」切換鈕")
    else:
        check_chart(f, "①（債市看價格方向）", bi["chart"], exp, "markets", inv=("bond",))
        if bi.get("stored") is not True or bi.get("focus") != "p":
            f.append(f"看價格方向：要記在瀏覽器（lng:binv＝true）、焦點留在那顆：{bi.get('stored')} {bi.get('focus')}")
    if (res.get("binvOff") or {}).get("stored") is not False:
        f.append(f"切回看殖利率後要記成 false：{res.get('binvOff')}")
    sel = exp["sel"]
    check_card(f, f"小卡 {sel['id']}", res.get("card"), sel, exp)
    # 同期變動：殖利率寫「殖利率升／降 x 個百分點（債券價格跌／漲）」（2026-12-10 會議 T4）；有美國 2 年
    want_mv = [[m["id"], move_want(m, sel["moves"].get(m["id"]))] for m in E["moves"]]
    if ((res.get("card") or {}).get("mv")) != want_mv:
        f.append(f"小卡「更多」的同期變動：{(res.get('card') or {}).get('mv')} ≠ {want_mv}")
    if not any(m["id"] == "us2y" for m in E["moves"]):
        f.append("同期變動要有美國 2 年殖利率")
    # 提示列「只看這一段」：①③ 都有；按 ③ 那顆 → 八張圖一起縮放；之後兩顆都變「回到原本的期間」
    if res.get("zoomBtn") != [["lng-markets", "event", "只看這一段（高點前 1 年～谷底後 2 年）"], ["lng-tw", "event", "只看這一段（高點前 1 年～谷底後 2 年）"]]:
        f.append(f"選了一段後，①③ 的提示列要有「只看這一段」：{res.get('zoomBtn')}")
    if res.get("zoomSel"):
        check_sel_state(f, "按「只看這一段」", res["zoomSel"], exp, sel["id"], cfg["sel"]["i0"], cfg["sel"]["i1"])
    else:
        f.append("按 ③ 的「只看這一段」之後 ①③ 沒有縮放到那一段")
    if res.get("zoomBack") != [["lng-markets", "all", "回到原本的期間"], ["lng-tw", "all", "回到原本的期間"]]:
        f.append(f"縮放後提示列要變「回到原本的期間」：{res.get('zoomBack')}")
    # ②½ 一段展開
    check_zm(f, "②½（預設＝第 1 名）", res.get("zm0"), exp, cfg["zmDef"])
    check_zm_daily(f, "②½（預設＝第 1 名）", res.get("zm0"), exp["eps"][cfg["zmDef"]])
    check_zm(f, f"②½（② 選了 {sel['id']}）", res.get("zmSel"), exp, sel["id"])
    zp = res.get("zmPick") or {}
    if zp.get("card") != cfg["zmPick"] or zp.get("rowOn") != [cfg["zmPick"]]:
        f.append(f"②½ 的選單換成 {cfg['zmPick']}：② 要跟著展開那一段的小卡：{zp.get('card')} {zp.get('rowOn')}")
    check_zm(f, f"②½（選單換成 {cfg['zmPick']}）", zp.get("zm"), exp, cfg["zmPick"])
    if (res.get("zmUnsel") or {}).get("sel") != cfg["zmPick"]:
        f.append(f"取消選取後 ②½ 留在最後那一段：{(res.get('zmUnsel') or {}).get('sel')}")
    if (ft.get("xcheck") or []) != [xcheck_want(x) for x in (site.get("quality") or {}).get("xcheck") or []] or not ft.get("xcheck"):
        f.append(f"來源與資料品質要寫美國 10 年兩個來源的交叉核對：{ft.get('xcheck')}")
    check_rank(f, "② 排行（選了一段）", res.get("rankSel") or {}, exp, sel_id=sel["id"])
    if res.get("sel1"):
        check_sel_state(f, "選一段", res["sel1"], exp, sel["id"])
        if not any(c[0] == "event" and c[2] == "所選這一段" for c in res["sel1"]["chips"]):
            f.append(f"選了一段之後要出現「所選這一段」期間鈕：{res['sel1']['chips']}")
    if res.get("sel2"):
        check_sel_state(f, "在時間軸上看", res["sel2"], exp, sel["id"], cfg["sel"]["i0"], cfg["sel"]["i1"])
        if ["event", "true", "所選這一段"] not in res["sel2"]["chips"]:
            f.append(f"在時間軸上看之後「所選這一段」要按下：{res['sel2']['chips']}")
        for g in ("markets", "tw"):
            check_chart(f, f"{'①' if g == 'markets' else '③'}（所選這一段）", (res.get("chartSel") or {}).get(g), exp, g, sel_id=sel["id"])
    if res.get("sel3"):
        check_sel_state(f, "按回「全部」", res["sel3"], exp, sel["id"])
    if res.get("sel10"):
        check_sel_state(f, "近 10 年", res["sel10"], exp, sel["id"], n - 120, n - 1)
    eo = res.get("evOpen")
    if cfg["ev"]:
        e = exp["by"][cfg["ev"]]
        if not eo:
            f.append("小卡「更多」裡的段內事件點不開")
        else:
            if eo["f"] and {k: eo["f"].get(k) for k in ev_want(e)} != ev_want(e):
                f.append(f"段內事件明細的數字：{ {k: eo['f'].get(k) for k in ev_want(e)} } ≠ {ev_want(e)}")
            for g in ("markets", "tw"):
                s = eo["st"][g]
                wx = s["hx"] + (exp["t_of"](e["date"]) - s["i0"]) / (s["i1"] - s["i0"] + 1) * s["hw"]
                if s["ev"] != [cfg["ev"]] * 4 or any(abs(x - wx) > 0.05 for x in s["evX"]):
                    f.append(f"段內事件：{g} 四張圖都要在事件日畫虛線：{s['ev']} {s['evX'][:1]} vs {wx:.2f}")
            if not eo["moreOpen"]:
                f.append("點開段內事件時「更多」要開著")
    bp = res.get("bandPick") or {}
    if bp.get("card") != cfg["band"]["id"]:
        f.append(f"點 ③ 圖上的直帶要選那一段：{ {k: v for k, v in bp.items() if k != 'st'} }")
    elif bp.get("st"):
        check_sel_state(f, "點直帶", bp["st"], exp, cfg["band"]["id"])
    if bp.get("card") and not bp.get("inView"):
        f.append(f"點 ③ 的直帶後，② 的小卡不在畫面內時要捲過去（點之前在畫面內 {bp.get('before')}；捲動位置、那一列離視窗頂、分頁列底、視窗高 {bp.get('pos')}）")
    if bp.get("card") and bp.get("see") != [["lng-markets", "看這一段的數字 ↓"], ["lng-tw", "看這一段的數字 ↑"]]:
        f.append(f"選了一段後，①③ 的提示列要有「看這一段的數字 ↓／↑」：{bp.get('see')}")
    sb = res.get("seeBtn") or {}
    if bp.get("card") and (sb.get("focusRow") != cfg["band"]["id"] or not sb.get("focusBtn") or not sb.get("inView")):
        f.append(f"按「看這一段的數字」要捲到那一列、焦點移到那一列的按鈕：{sb}")
    lp = res.get("labPick") or {}
    if lp.get("card") != cfg["lab"]["id"]:
        f.append(f"點名次圓圈要選那一段：{lp}")
    lu = res.get("labUnpick") or {}
    if not lu.get("st") or lu["st"]["markets"]["on"] or lu.get("focus") != cfg["lab"]["id"]:
        f.append(f"再按一次同一個名次（Enter）要收起、焦點留在那個名次：{lu.get('focus')} {(lu.get('st') or {}).get('markets', {}).get('on')}")
    # ②½ 跟著 ② 選的段；在 ② 收起之後仍留在最後選的那一段（不跳回第 1 名）
    if lu.get("zm") != cfg["lab"]["id"]:
        f.append(f"② 選了 {cfg['lab']['id']} 再收起後，②½ 要留在那一段：{lu.get('zm')}")
    if cfg["oth"]:
        o = res.get("oth") or {}
        e = exp["oth"]
        if o.get("lead") != gap_lead(e, E["params"]["ep_lead_days"]):
            f.append(f"其他事件明細的開頭一句：{o.get('lead')!r}")
        want_rows = [(x["id"], {"gap": gap_txt(x), "g60": low(x["w60"]) if x["ok"] else low(None), "tw60": low(x["tw"]["w60"]) if x["tw"].get("ok") else low(None)}) for x in exp["others"]]
        got_rows = [(r["id"], r["f"]) for r in o.get("rows") or []]
        if got_rows != want_rows:
            f.append(f"其他事件表的列（新到舊、當時離高點、兩個 60 日）≠ JSON：{got_rows[:2]} vs {want_rows[:2]}")
        oa = res.get("othAxis")
        if not oa or (oa["markets"]["i0"], oa["markets"]["i1"]) != (cfg["oth"]["i0"], cfg["oth"]["i1"]) or ["event", "true", "所選事件前後"] not in oa["chips"]:
            f.append(f"其他事件「在時間軸上看」要切到事件前 1 年～後 2 年：{(oa or {}).get('markets')} {(oa or {}).get('chips')}")
    for k, pid in cfg["kinds"].items():
        if not pid:
            continue
        kd = (res.get("kinds") or {}).get(k) or {}
        check_card(f, f"小卡（{k}）{pid}", kd.get("card"), exp["eps"][pid], exp)
        check_zm(f, f"②½（選 {k}）", kd.get("zm"), exp, pid)
        if kd.get("st") and exp["on_axis"](exp["eps"][pid]["peak_date"]):
            check_sel_state(f, f"選 {k}", kd["st"], exp, pid)
    if res.get("unsel"):
        check_sel_state(f, "取消選取", res["unsel"], exp, None)
    nums = res.get("nums") or []
    if len(nums) != 2 or nums[0]["first"][0] != exp["months"][-1]:
        f.append(f"看數字的兩張表：{[(x['head'][:2], x['first'][:2]) for x in nums]}")
    # 6. 視覺、對比、版面
    check_vis(f, "樣式", res.get("vis0"), exp)
    if res.get("vis1"):
        check_selvis(f, "選了一段的樣式", res["vis1"])
    else:
        f.append("沒有量到選了一段之後的樣式")
    au = res.get("audit0") or {}
    for nm, a in (("預設", au), ("選了一段", res.get("audit1") or {})):
        if a.get("badText"):
            f.append(f"{nm}：畫面上有字面 null／undefined／NaN：{a['badText']}")
        if a.get("low"):
            f.append(f"{nm}：文字對比不足 {MIN_TEXT}：{a['low'][:3]}")
        if a.get("sw", 0) > a.get("cw", 0) + 1 or a.get("wide"):
            f.append(f"{nm}：整頁橫向捲動或有元素超出視窗：{a.get('sw')}／{a.get('cw')} {a.get('wide')}")
        if a.get("tblScroll") or a.get("cover"):
            f.append(f"{nm}：表格要橫捲或排行的格子互相蓋住：{a.get('tblScroll')} {a.get('cover')}")
    oa = (res.get("openAll") or {}).get("layout") or {}
    if oa.get("sw", 0) > oa.get("cw", 0) + 1 or oa.get("wide") or oa.get("cover"):
        f.append(f"所有點開處打開後：整頁橫向捲動或格子互相蓋住：{oa.get('sw')}／{oa.get('cw')} {oa.get('wide')} {oa.get('cover')}")
    return f


def check_sched_rows(f, res, sc):
    rows = (res.get("rank0") or {}).get("rows") or []
    now = [r["id"] for r in rows if r["now"]]
    if now != [sc["now_id"]]:
        f.append(f"{sc['today']}（第 {sc['week']} 週）：「本週」應該只標在 {sc['now_id']} 那一列：{now}")
    nxt = [r for r in rows if r["id"] == sc["next_id"]]
    if nxt and nxt[0]["now"]:
        f.append(f"下一週（{sc['next_id']}）不該標「本週」")
    done = [r["id"] for r in rows if r["done"]]
    if done != [sc["done_id"]]:
        f.append(f"「已討論」應該只有 {sc['done_id']}：{done}")
    for r in rows:
        if r["id"] != sc["done_id"] and not re.fullmatch(r"第 \d+ 週・\d\d-\d\d 起(本週)?", r["wk"]):
            f.append(f"{r['id']} 的週次要寫「第 N 週・MM-DD 起」：{r['wk']!r}")
            break
    sp = [r for r in rows if r["id"] == sc["now_id"]]
    if sp and not sp[0]["wk"].startswith(f"第 {sc['week']} 週・{sc['week_start'][5:]} 起"):
        f.append(f"本週那一列應是第 {sc['week']} 週・{sc['week_start'][5:]} 起：{sp[0]['wk']!r}")


def judge_sched(res, exp, sc):
    f = []
    if res.get("errs"):
        f.append(f"JS 錯誤：{res['errs'][:3]}")
    if res.get("timeouts") or res.get("notReady") is not None:
        f.append(f"分頁沒有畫出來：{res.get('notReady')!r}、{res.get('timeouts')}")
        return f
    check_rank(f, "排程的排行", res.get("rank0") or {}, exp)
    check_sched_rows(f, res, sc)
    a = res.get("audit0") or {}
    if a.get("sw", 0) > a.get("cw", 0) + 1 or a.get("cover") or a.get("low"):
        f.append(f"排程：版面或對比有問題：{a.get('sw')}／{a.get('cw')} {a.get('cover')} {a.get('low')}")
    return f


def check_persist(f, res, exp, cfg):
    p = res.get("persist")
    if not p:
        f.append("沒有量到重新打開後的狀態")
        return
    n, E = exp["n"], exp["ev"]
    if p["sort"] != "loss" or p["order"] != E["orders"]["loss"]:
        f.append(f"記住的排法（蒸發市值）沒有生效：{p['sort']} {p['order'][:3]}")
    if p.get("binv") != ["p"] or p.get("dirBond") != ["↑ 殖利率降＝債券價格漲"]:
        f.append(f"記住的「看價格方向」沒有生效：{p.get('binv')} {p.get('dirBond')}")
    if p["range"] != [[max(0, n - 240), n - 1]] * 2:
        f.append(f"記住的期間（近 20 年）沒有生效：{p['range']}")
    if p["chips"] != [["all", "false", "全部"], ["20", "true", "近 20 年"], ["10", "false", "近 10 年"]]:
        f.append(f"記住的期間鈕狀態不對：{p['chips']}")
    if cfg["addKey"] not in p["lines"]:
        f.append(f"記住的加線（{cfg['addKey']}）沒有生效：{p['lines']}")


def check_fail(f, res, kind):
    fl = res.get("fail") or {}
    if res.get("timeouts"):
        f.append(f"等不到目標狀態：{res['timeouts']}")
    if "資料載入失敗" not in (fl.get("text") or "") or fl.get("btn") != "再試一次":
        f.append(f"{kind}：應該顯示「資料載入失敗」與「再試一次」鈕：文字 {(fl.get('text') or '')[:60]!r}、鈕 {fl.get('btn')!r}")
    if fl.get("rowsBefore"):
        f.append(f"{kind}：載入失敗時不該畫出排行")
    if re.search(r"\b(undefined|NaN|null)\b", fl.get("text") or ""):
        f.append(f"{kind}：失敗訊息裡有字面 undefined／NaN／null")
    if not fl.get("after"):
        f.append(f"{kind}：按「再試一次」之後整個分頁沒有畫回來：{fl}")
    if fl.get("sw", 0) > fl.get("cw", 0) + 1:
        f.append(f"{kind}：失敗訊息讓整頁橫向捲動")
    if res.get("errs"):
        f.append(f"JS 錯誤：{res['errs'][:3]}")


FIXTURE = pathlib.Path(__file__).resolve().parent / "fixtures" / "longview_site.json.gz"
SCHED_START = dt.date(2026, 12, 7)


def freeze_js(d):
    """把 new Date()（沒有參數）固定在某一天中午，其餘照舊。"""
    return ("(function () { var R = Date, F = new R(%d, %d, %d, 12).getTime();"
            " function D() { if (!(this instanceof D)) return new R(F).toString(); var a = arguments; if (!a.length) return new R(F);"
            " return new (Function.prototype.bind.apply(R, [null].concat(Array.prototype.slice.call(a))))(); }"
            " D.prototype = R.prototype; D.now = R.now; D.UTC = R.UTC; D.parse = R.parse; window.Date = D; })();") % (d.year, d.month - 1, d.day)


def make_sched_site(site):
    """排程那一輪的資料：名次最前面、不在進行中的那一段＝已討論，其餘從第 1 週照名次排（由這支測試自己排）。"""
    s_ = copy.deepcopy(site)
    ev = s_["events"]
    eps = {p["id"]: p for p in ev["episodes"]}
    order = ev["orders"][ev.get("rank_by") or "gdp"]
    done_id = next(i for i in order if not eps[i]["open"])
    wk, weeks = 0, {}
    for i in order:
        p = eps[i]
        if i == done_id:
            p["week"], p["week_start"], p["done"] = None, None, True
            continue
        wk += 1
        weeks[i] = wk
        p["week"], p["week_start"], p["done"] = wk, (SCHED_START + dt.timedelta(days=7 * (wk - 1))).isoformat(), False
    ev["schedule"] = dict(start=SCHED_START.isoformat(), done=[done_id], weeks=wk)
    return s_, weeks, done_id


def sched_case(weeks, done_id, week, offset):
    today = SCHED_START + dt.timedelta(days=7 * (week - 1) + offset)
    by_wk = {w: i for i, w in weeks.items()}
    return dict(today=today.isoformat(), date=today, week=week, now_id=by_wk[week], next_id=by_wk.get(week + 1), done_id=done_id,
                week_start=(SCHED_START + dt.timedelta(days=7 * (week - 1))).isoformat())


def make_decoupled_site(site):
    """事件的「60 日內」一組數字全改成和「到谷底」不同，欄位互換、取錯欄才看得出來；另外讓一條主線早一個月結束。"""
    s_ = copy.deepcopy(site)
    for e in s_["events"]["list"]:
        for src in (e, e.get("tw") or {}):
            w = src.get("w60")
            if not isinstance(w, dict) or w.get("dd_pct") is None:
                continue
            w["dd_pct"] = round(w["dd_pct"] * 0.5 + 0.03, 2)
            for k in ("loss_bn", "loss_yi", "gdp_pct"):
                if w.get(k) is not None:
                    w[k] = round(w[k] * 0.5 + 0.1, 2)
            if w.get("low_date"):
                w["low_date"], w["day"] = e["date"], 1
    # 主線最後一個月不同：把商品的主線（布蘭特）最後一個月拿掉，標題列「最新 YYYY-MM」要用它自己最後有值的月份
    for m in s_["markets"]:
        if m["id"] == "commodity":
            s0 = m["series"][0]
            s0["values"][-1] = None
            if s0.get("index"):
                s0["index"][-1] = None
            s0["last"] = s_["months"][-2]
            s0["n"] -= 1
    return s_


class _Flaky(T._Quiet):
    """失敗輪用的伺服器：指定的資料網址先回 404 或壞掉的 JSON，用完之後才回正常的資料。"""

    def do_GET(self):
        path = self.path.split("?")[0]
        srv = self.server
        if path in srv.plan:
            with srv.plan_lock:
                seq = srv.plan[path]
                mode = seq.pop(0) if seq else "ok"
            if mode == "404":
                self.send_error(404, "Not Found")
                return
            body = b'{"v": 1, "start": "1990-01", "months": ["1990-01", "1990-0' if mode == "bad" else srv.plan_body
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--save-fixture", action="store_true")
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    local, pub, sitef = root / "dashboard.html", root / "docs" / "index.html", root / "data" / "longview" / "site.json"
    if a.save_fixture:
        if not sitef.exists():
            print("沒測：沒有 data/longview/site.json，無法存固定樣本")
            return 2
        FIXTURE.parent.mkdir(exist_ok=True)
        with open(FIXTURE, "wb") as fh, gzip.GzipFile(filename="", fileobj=fh, mode="wb", mtime=0) as g:
            g.write(sitef.read_bytes())
        print(f"已存固定樣本：{FIXTURE}")
        return 0
    chrome = T.find_chrome()
    if not chrome:
        print("沒測：找不到無頭 Chromium；「時間軸」分頁的網頁測試完全沒有跑。")
        return 2
    if not local.exists() or not pub.exists():
        print("沒測：沒有建好的 dashboard.html 或 docs/index.html（先 python3 gfd.py build && python3 gfd.py build --public）。")
        return 2
    if not sitef.exists():
        print("沒測：沒有 data/longview/site.json。")
        return 2
    if not FIXTURE.exists():
        print(f"FAIL：缺少固定樣本 {FIXTURE}")
        return 1
    # 2026-12-10 會議 T2／T3：面板拿掉的線（全球股市、日經、恆生、日本 10 年）不可以在網頁程式裡留下顏色／虛線設定（孤兒）
    js = (root / "web" / "js" / "21-longview.js").read_text(encoding="utf-8")
    orphan = sorted(set(re.findall(r"\b(acwi|n225|hsi|jp10y)\s*:", js)))
    if orphan:
        print(f"FAIL：21-longview.js 還留著已拿掉的線的設定：{orphan}")
        return 1
    site_json = json.loads(sitef.read_text(encoding="utf-8"))
    try:
        cfg, exp = expect(site_json)
        fx_site = json.loads(gzip.decompress(FIXTURE.read_bytes()).decode("utf-8"))
        fx_cfg, fx_exp = expect(fx_site, strict=True)
    except NoData as e:
        print(f"FAIL：{e}")
        return 1
    dc_site = make_decoupled_site(site_json)
    dc_cfg, dc_exp = expect(dc_site)
    sc_site, weeks, done_id = make_sched_site(site_json)
    sc_cfg, sc_exp = expect(sc_site)
    sched_cases = {1280: sched_case(weeks, done_id, 3, 6), 390: sched_case(weeks, done_id, 1, 0)}
    skips = list(dict.fromkeys(exp["skips"]))
    for t in skips:
        print(t)
    sel = exp["sel"]
    print(f"期望（由 site.json 算）：② {exp['ev']['n_ep']} 段、直帶 {len(exp['bands'])} 條、被選的段 {sel['id']}、點開的段內事件 {cfg['ev']}、"
          f"其他事件 {len(exp['others'])} 個（點開 {(cfg['oth'] or {}).get('id')}）、點直帶 {cfg['band']['id']}、點名次 {cfg['lab']['id']}、另外點開的段 {cfg['kinds']}；"
          f"③ 年度估計 {exp['ann']} 年（正負號不確定 {exp['ann_q']}）")

    def mkprobe(c, seed=None, freeze=""):
        return (PROBE.replace("__CFG__", json.dumps(c, ensure_ascii=False)).replace("__MIN__", str(MIN_TEXT)).replace("__SEED__", json.dumps(seed or {}, ensure_ascii=False))
                .replace("__FREEZE__", freeze))

    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_long_"))
    srv = None
    results, nudges, vis_by = [], [], {}
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        live_bytes = (site / "data" / "longview.json").read_bytes()
        (site / "data" / "lv_sched.json").write_text(json.dumps(sc_site, ensure_ascii=False), encoding="utf-8")
        (site / "data" / "lv_fixture.json").write_text(json.dumps(fx_site, ensure_ascii=False), encoding="utf-8")
        (site / "data" / "lv_decoupled.json").write_text(json.dumps(dc_site, ensure_ascii=False), encoding="utf-8")
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Flaky, directory=str(site)))
        srv.plan, srv.plan_lock, srv.plan_body = {"/data/lv_f404.json": ["404"], "/data/lv_fbad.json": ["bad"]}, threading.Lock(), live_bytes
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src_local, src_pub = local.read_text(encoding="utf-8"), pub.read_text(encoding="utf-8")
        lazy = re.compile(r'(?<="longview":")data/longview\.json(\?v=[0-9a-f]+)?(?=")')
        if len(lazy.findall(src_pub)) != 1:
            print("FAIL：docs/index.html 裡找不到唯一一處 data/longview.json 的載入網址")
            return 1

        def cell(name, mode, theme, w, tag, probe, kind, jd):
            if mode == "file":
                page = tmp / f"long_local_{theme}_{kind}.html"
                page.write_text(T.inject(src_local, theme, probe), encoding="utf-8")
                url = page.as_uri()
            else:
                html = lazy.sub(f"data/lv_{tag}.json", src_pub) if tag else src_pub
                page = site / f"probe_long_{kind}_{theme}_{w}.html"
                page.write_text(T.inject(html, theme, probe), encoding="utf-8")
                url = f"http://127.0.0.1:{port}/{page.name}"
            return dict(name=name, mode=mode, theme=theme, w=w, url=url, kind=kind, judge=jd)

        probe_main = mkprobe(cfg)
        jobs = []
        for mode in ("file", "http"):
            for theme in T.THEMES:
                for w in T.WIDTHS:
                    jobs.append(cell(f"long {mode} {w}px {theme}", mode, theme, w, None, probe_main, "main", lambda r, w_: judge(r, exp, cfg, w_)))
        # 舊鍵 lng:sort 存著「gdp」也不該蓋掉新鍵：記住的排法只看 lng:rank（2026-12-10 換鍵）
        seed = {"gfd:lng:sort": json.dumps("gdp"), "gfd:lng:rank": json.dumps("loss"), "gfd:lng:range": json.dumps("20"), "gfd:lng:add": json.dumps({cfg["addKey"]: True}),
                "gfd:lng:binv": json.dumps(True)}
        probe_persist = mkprobe(dict(cfg, persist=True), seed=seed)
        for mode in ("file", "http"):
            for w in T.WIDTHS:
                def jp(r, w_):
                    f_ = []
                    if r.get("errs"):
                        f_.append(f"JS 錯誤：{r['errs'][:3]}")
                    if r.get("timeouts") or r.get("notReady") is not None:
                        f_.append(f"分頁沒有畫出來：{r.get('notReady')!r}、{r.get('timeouts')}")
                    check_persist(f_, r, exp, cfg)
                    return f_
                jobs.append(cell(f"long {mode} {w}px light 記住設定（重新打開）", mode, "light", w, None, probe_persist, "persist", jp))
        for w, sc in sched_cases.items():
            jobs.append(cell(f"long http {w}px light 排程（今天＝{sc['today']}、第 {sc['week']} 週）", "http", "light", w, "sched",
                             mkprobe(dict(sc_cfg, sched=True), freeze=freeze_js(sc["date"])), "sched", lambda r, w_, sc=sc: judge_sched(r, sc_exp, sc)))
        # ②½ 每一段都展開一次：每一段的數字都要和 ② 的日線同期變動相同、小圖的字不互相蓋住（2026-12-12 驗收退件後加）
        def jz(r, w_):
            f_ = []
            if r.get("errs"):
                f_.append(f"JS 錯誤：{r['errs'][:3]}")
            if r.get("timeouts") or r.get("notReady") is not None or r.get("cut") is not None:
                f_.append(f"沒有跑完：{r.get('notReady')!r}、{r.get('timeouts')}、cut={r.get('cut')}")
            za = r.get("zmAll") or {}
            ids = exp["ev"]["orders"][exp["rank_by"]]
            if sorted(za) != sorted(ids):
                f_.append(f"②½ 每一段展開：只跑到 {len(za)}／{len(ids)} 段")
            for pid in ids:
                if pid in za:
                    it = zm_want(exp["site"], exp["eps"][pid])
                    check_zm(f_, f"②½（{pid}）", za[pid], exp, pid, it, zm_lead(exp["site"], exp["eps"][pid], it))
                    check_zm_daily(f_, f"②½（{pid}）", za[pid], exp["eps"][pid])
            return f_
        for w, theme in ((1280, "dark"), (390, "light")):
            jobs.append(cell(f"long http {w}px {theme} ②½ 每一段展開", "http", theme, w, None, mkprobe(dict(cfg, zmAll=True)), "zmall", jz))
        for w in T.WIDTHS:
            jobs.append(cell(f"long http {w}px light 固定樣本", "http", "light", w, "fixture", mkprobe(fx_cfg), "fixture", lambda r, w_: judge(r, fx_exp, fx_cfg, w_)))
        jobs.append(cell("long http 1280px light 欄位值互不相同的資料", "http", "light", 1280, "decoupled", mkprobe(dc_cfg), "decoupled", lambda r, w_: judge(r, dc_exp, dc_cfg, w_)))
        for tag, kind, w in (("f404", "找不到資料檔", 1280), ("fbad", "資料檔內容壞掉", 390)):
            def jf(r, w_, kind=kind):
                f_ = []
                check_fail(f_, r, kind)
                return f_
            jobs.append(cell(f"long http {w}px light 載入失敗（{kind}）", "http", "light", w, tag, mkprobe(dict(fail=True)), "fail", jf))
        with cf.ThreadPoolExecutor(max_workers=a.jobs) as ex:
            futs = {ex.submit(T.run_chrome, chrome, j["url"], j["w"], tmp / f"prof_{i}"): j for i, j in enumerate(jobs)}
            for fu in cf.as_completed(futs):
                j = futs[fu]
                name, w, theme = j["name"], j["w"], j["theme"]
                res, err = fu.result()
                if res is None:
                    results.append((name, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                    print(f"  FAIL {name}：沒有結果")
                    continue
                try:
                    f = j["judge"](res, w)
                except (KeyError, TypeError, StopIteration, AttributeError, IndexError, ValueError) as e:
                    f = [f"探針結果不完整（{type(e).__name__}: {e}）；JS 錯誤：{res.get('errs')}；逾時：{res.get('timeouts')}"]
                au = res.get("audit0") or {}
                if j["kind"] in ("main", "sched", "fixture", "decoupled"):
                    if theme == "dark" and au.get("bodyL", 0) > 0.2:
                        f.append("暗色主題沒有生效")
                    if theme == "light" and au.get("bodyL", 1) < 0.5:
                        f.append("亮色主題沒有生效")
                if j["kind"] == "main":
                    vis_by[(j["mode"], w, theme)] = res.get("vis0")
                results.append((name, f))
                if res.get("nudges"):
                    nudges.append((name, res["nudges"]))
                tail = ("" if not f else "  ← " + "；".join(f[:8]) + (f"…（共 {len(f)} 項）" if len(f) > 8 else ""))
                if j["kind"] in ("main", "sched", "fixture", "decoupled"):
                    print(("  PASS " if not f else "  FAIL ") + f"{name}：排行 {len((res.get('rank0') or {}).get('rows') or [])} 列｜"
                          f"最低對比 {au.get('minC', 0):.2f}（{au.get('texts')} 處）｜頁寬 {au.get('sw')}／{au.get('cw')}" + (f"｜補畫 {res['nudges']} 次" if res.get("nudges") else "") + tail)
                else:
                    print(("  PASS " if not f else "  FAIL ") + name + (f"｜補畫 {res['nudges']} 次" if res.get("nudges") else "") + tail)
        for mode in ("file", "http"):
            for w in T.WIDTHS:
                f = []
                check_themes(f, vis_by.get((mode, w, "light")), vis_by.get((mode, w, "dark")))
                results.append((f"long {mode} {w}px 亮暗主題比對", f))
                print(("  PASS " if not f else "  FAIL ") + f"long {mode} {w}px 亮暗主題比對" + ("" if not f else "  ← " + "；".join(f)))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    if nudges:
        print(f"注意：{len(nudges)} 格、共 {sum(n for _, n in nudges)} 次是等不到畫面、由測試直接呼叫 _render() 補畫的：{sorted(nudges)}")
    else:
        print("補畫 0 次")
    if skips:
        print(f"略過 {len(skips)} 項（資料裡沒有那種東西，見上面「略過：…」）")
    bad = [n for n, f in results if f]
    if bad:
        print(f"LONGVIEW TAB WEB TEST FAILED（{len(bad)}／{len(results)}）：{sorted(bad)}")
        return 1
    print(f"LONGVIEW TAB WEB TEST PASSED（{len(results)} 項：file／http × 390／1280 × 亮／暗、記住設定、排程、固定樣本、欄位值互不相同的資料、載入失敗、亮暗比對）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
