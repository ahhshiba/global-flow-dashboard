#!/usr/bin/env python3
"""網頁測試（2026-11-28，S4 組）：總覽、VIX、債市、台股、時事、事件研究（含央行政策）新加的圖表（web/js/19v-viz.js 與各分頁檔）。
在 file／http 兩種模式、390／1280 寬、亮／暗色下，對每張新圖（用 data-viz 屬性定位）檢查：
  1. 圖存在、SVG 標記數量有下限、不在 <details> 裡；≥ 2 個系列的有圖例（≥ 2 項）；
  2. 有「怎麼讀這張圖」、「看到什麼」、「看數字」（<details>，原表在裡面；點開前後列數一樣，且等於 JSON 裡的筆數）；
  3. 滑過圖會出現提示框（#tip 有數字）；
  4. SVG 文字與一般文字的對比 ≥ 4.5；整頁沒有橫向捲動；沒有 JS 錯誤；
  5. 原本常駐的限制：不是橘色的（可信度說明、樣本內說明…）仍然可見、不在 <details> 裡；橘色框（匯率警語、時事「先看這裡」、事件研究的警語）
     2026-12-05 起收在預設關閉的限制點開處、點開看得到；台股的匯率警語仍在圖後面（位置沒變）；
  6. 事件研究：點「前 10 大危機段」的橫條會換事件（可點選沒壞）。
只用標準庫＋一個無頭 Chromium；沿用 tests/test_news_tab.py 的找瀏覽器與探針注入方式。

用法：python3 tests/test_viz_misc.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import concurrent.futures as cf
import functools
import html as H
import http.server
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402

ROOT = T.ROOT
MIN_TEXT = 4.5

# 每個分頁一份規格：hash、等什麼出現、要檢查哪些圖、哪些限制要常駐
PAGES = {
    "overview": dict(hash="overview", ready='[data-viz="ov-buckets"]', tab="tab-overview", figs=[
        dict(id="ov-buckets", marks=6, legend=True, rows="A.composite.forward.length"),
    ], persist=[[".card .note", "樣本內回顧，不是回測"]]),
    "vol": dict(hash="vol", ready='[data-viz="vol-buckets"]', tab="tab-vol", figs=[
        dict(id="vol-buckets", marks=5, legend=True, rows="A.vix.rows.length"),
    ], persist=[[".card .note", "樣本內統計；月份重疊"]]),
    "bond": dict(hash="bond", ready='[data-viz="bond-episodes"]', tab="tab-bond", figs=[
        dict(id="bond-episodes", marks=6, legend=True, rows="A.curve.episodes.length"),
    ], persist=[[".card .note", "它是警訊，不是時機訊號"]]),
    "twmarket": dict(hash="twmarket", ready='[data-viz="tw-rel"]', tab="tab-twmarket", figs=[
        dict(id="tw-rel", marks=6, legend=True, rows="(GFD.twmarket.relations.length + GFD.twmarket.buckets.length)", hits=2),
    ], persist=[[".tw-warn", "相關不等於因果"], [".tw-warn", "匯率資料注意"], [".note", "融資「增幅大」"]],
        order=[[".tw-warn:last-of-type", "after", '[data-viz="tw-rel"]']]),
    "news": dict(hash="news", ready='[data-viz="ne-stats"]', tab="tab-news", figs=[
        dict(id="ne-judg", marks=6, legend=True, multi=True,
             rowsList="GFD.news_events.events.filter(e => e.has_prec && e.judgments.length).map(e => e.judgments.length)"),
        dict(id="ne-prec", marks=5, legend=True, multi=True, rowsList="GFD.news_events.events.filter(e => e.prec.length).map(e => e.prec.length)"),
        dict(id="ne-stats", marks=4, legend=True, rows="2", hits=2),
    ], persist=[[".ne-notes", "先看這裡"]]),
    "casestudy": dict(hash="casestudy", ready='[data-viz="cs-post"]', tab="tab-scenario", extra_ready='[data-viz^="pfw-"]', figs=[
        dict(id="cs-top10", marks=10, legend=False, rows="GFD.casestudy.top10.segments.length", click=True),
        dict(id="cs-pre", marks=10, legend=False, rows="GFD.casestudy.tables[GFD.casestudy.default].pre.signals.filter(s => s.last).length", baseline=True),
        dict(id="cs-during", marks=15, legend=True, rows="GFD.casestudy.tables[GFD.casestudy.default].during.assets.length"),
        dict(id="cs-post", marks=10, legend=True, rows="GFD.casestudy.tables[GFD.casestudy.default].post.assets.length"),
        dict(id="cs-tic", marks=6, legend=True, rows="(GFD.casestudy.tables[GFD.casestudy.default].post.tic.holders.length + 1)"),
        dict(id="pfw-", prefix=True, marks=8, legend=True, rowsList="GFD.policyflow.banks.map(b => b.assets.length)"),
    ], persist=[[".ces-warn", "只看出事的案例"], [".pfw-warn", "不是政策造成了什麼"], [".ces-base", "平常任一個月起算"], [".ces-top-note", "排名依"]]),
}

PROBE = r"""<script>
(function () {
  var CFG = __CFG__;
  var errs = window.__errs = [];
  window.addEventListener("error", function (e) { errs.push("error: " + (e.message || e.type) + " @" + (e.filename || "") + ":" + (e.lineno || "")); }, true);
  window.addEventListener("unhandledrejection", function (e) { errs.push("rejection: " + ((e.reason && e.reason.message) || e.reason)); });
  var ce = console.error;
  console.error = function () { errs.push("console.error: " + Array.prototype.map.call(arguments, String).join(" ")); return ce.apply(console, arguments); };
  document.documentElement.setAttribute("data-theme", "__THEME__");
  try { localStorage.clear(); } catch (e) {}
  try { history.replaceState(null, "", "#" + CFG.hash); } catch (e) { location.hash = "#" + CFG.hash; }
  document.addEventListener("DOMContentLoaded", function () { document.documentElement.classList.remove("gfd-locked"); });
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
  function ev(expr) { try { return new Function("A", "GFD", "return (" + expr + ");")(window.A || A, window.GFD || GFD); } catch (e) { return "ERR " + e.message; } }
  function rowsOf(det) {   // 「看數字」裡每張表的列數
    return Array.prototype.map.call(det.querySelectorAll("table"), function (t) { return t.querySelectorAll("tbody tr").length; });
  }
  function marksOf(fig) {
    return fig.querySelectorAll("svg path, svg circle, svg rect:not(.vz-hit):not(.vz-cur):not(.vz-sel)").length;
  }
  function baseInfo() {   // 事件研究「事前訊號」圖：目前這個事件的基準線（位置、標籤）、提示框、怎麼讀、表上方那句，和 JSON 的 any_month.drop_all 對照用
    var id = window.cesSel || GFD.casestudy.default, fig = document.querySelector('[data-viz="cs-pre"]'), r = { id: id, has: !!fig };
    var T = GFD.casestudy.tables[id]; r.want = T && T.pre ? T.pre.any_month.drop_all : null;
    var tt = document.querySelector("#tab-scenario .ces-body > .card h3");   // 量不對時要知道畫面當下是什麼狀態（除錯用，不參與判斷）
    r.titleOk = !!(tt && T && tt.textContent === "背景：" + T.name);   // 畫面上的事件標題要屬於這個事件（公開版快速連點時，晚到的下載不能把別的事件蓋上去）
    r.dbg = { title: tt ? tt.textContent : null, figs: document.querySelectorAll('[data-viz="cs-pre"]').length, svg: !!(fig && fig.querySelector("svg")), loading: !!document.querySelector("#tab-scenario .loading"), tbl: !!T };
    var hostEl = fig && fig.querySelector(".vz-chart"); if (hostEl) r.dbg.host = { conn: hostEl.isConnected, w: hostEl.clientWidth, _w: hostEl._w == null ? null : hostEl._w, hasRender: typeof hostEl._render === "function", vis: document.visibilityState };
    if (!fig) return r;
    var rl = fig.querySelector("text.vz-reflab"); r.label = rl ? rl.textContent : null;
    var ln = fig.querySelector("svg line.vz-ref"), gl = Array.prototype.map.call(fig.querySelectorAll("svg line.vz-grid"), function (l) { return Number(l.getAttribute("x1")); });
    if (ln && gl.length) { var x0 = Math.min.apply(null, gl), x1 = Math.max.apply(null, gl); r.x = (Number(ln.getAttribute("x1")) - x0) / (x1 - x0) * 100; }
    var hit = fig.querySelector(".vz-hit"), tip = document.getElementById("tip");
    if (hit && tip) { var b = hit.getBoundingClientRect(); hit.dispatchEvent(new PointerEvent("pointermove", { clientX: b.left + b.width * 0.3, clientY: b.top + 10, bubbles: true })); r.tip = tip.hidden ? null : tip.textContent; hit.dispatchEvent(new PointerEvent("pointerleave", { bubbles: true })); }
    var bb = document.querySelector("#tab-scenario .ces-base b"); r.baseB = bb ? bb.textContent : null;
    var rd = fig.querySelector(".vz-read"); r.read = rd ? rd.textContent : null;
    return r;
  }
  function csReady(id) {   // 畫面屬於 id：研究表已載入、標題是這個事件、圖畫好了（沒有亮燈訊號的事件就沒有圖）
    var T = GFD.casestudy.tables[id]; if (!T) return false;
    var tt = document.querySelector("#tab-scenario .ces-body > .card h3");
    if (!tt || tt.textContent !== "背景：" + T.name) return false;
    var lit = T.pre && T.pre.signals ? T.pre.signals.filter(function (s) { return s.last; }).length : 0, fig = document.querySelector('[data-viz="cs-pre"]');
    return lit ? !!(fig && fig.querySelector("svg line.vz-ref")) : !fig;
  }
  /* 等到畫面屬於 id。圖是在 requestAnimationFrame 才畫（10-core.js mount）；無頭 Chromium 的虛擬時間下，rAF 偶爾整段不觸發（實測：host._w 還是空的、等了 6 秒圖都沒畫；機器忙的時候一次跑 48 格會遇到 0～4 次，有沒有 10-core 的修正都一樣；同樣的切換在真實時間下亮暗兩色共 2400 次都沒有發生），
     所以停滯超過 1.2 秒就直接呼叫這個圖自己的 _render()（rAF 回呼本來要做的同一件事）。標題對不上、資料沒到才是真的失敗（逾時 8 秒、記 timedOut）。 */
  function csWait(id, cb) {
    var t1 = Date.now(), nudged = false;
    (function w() {
      var el = Date.now() - t1;
      if (csReady(id)) return setTimeout(function () { cb({ waitMs: el, nudged: nudged, timedOut: false }); }, 50);
      if (el > 8000) return cb({ waitMs: el, nudged: nudged, timedOut: true });
      var fig = document.querySelector('[data-viz="cs-pre"]'), host = fig && fig.querySelector(".vz-chart");
      if (el > 1200 && host && !host.querySelector("svg") && typeof host._render === "function") { host._render(); nudged = true; }
      setTimeout(w, 100);
    })();
  }
  function infoAfter(id, w) { var bi = baseInfo(); bi.dbg.waitMs = w.waitMs; bi.dbg.timedOut = w.timedOut; bi.dbg.nudged = w.nudged; return bi; }
  function sweep(cb) {   // 逐一點事件清單裡前幾個不同的事件（公開版其他事件的研究表是點到才下載），等畫面屬於它之後各量一次
    var btns = Array.prototype.slice.call(document.querySelectorAll("#tab-scenario .ces-pick")), seen = {}, out = [], i = 0;
    (function next() {
      if (i >= btns.length || out.length >= 6) return cb(out);
      var b = btns[i++]; b.click(); var id = window.cesSel;
      if (seen[id]) return next();
      seen[id] = 1;
      csWait(id, function (w) { out.push(infoAfter(id, w)); next(); });
    })();
  }
  function burst(cb) {   // 快切：不等畫面，連續點清單最後面 4 個不同的事件（多半還沒下載過）；等穩定後，畫面要屬於最後點的那個
    var btns = Array.prototype.slice.call(document.querySelectorAll("#tab-scenario .ces-list .ces-pick")).reverse(), seen = {}, ids = [];
    for (var k = 0; k < btns.length && ids.length < 4; k++) {
      var t = btns[k].textContent; if (seen[t]) continue; seen[t] = 1; btns[k].click(); ids.push(window.cesSel);
    }
    var last = window.cesSel;
    csWait(last, function (w) { var bi = infoAfter(last, w); bi.burst = ids; cb(bi); });
  }
  function measure() {
    var tab = document.getElementById(CFG.tab);
    var out = { figs: [], persist: [], order: [], low: [], wide: [], hover: [] };
    CFG.figs.forEach(function (spec) {
      var sel = spec.prefix ? '[data-viz^="' + spec.id + '"]' : '[data-viz="' + spec.id + '"]';
      var figs = Array.prototype.slice.call(document.querySelectorAll(sel));
      var rec = { id: spec.id, n: figs.length, probs: [], rows: [] };
      // 圖不存在：只有「照資料本來就該是 0 張」才不算錯（例：當天時事 0 則，ne-judg／ne-prec 沒有東西可畫；2026-12-05 首次遇到）
      if (!figs.length) { var w0 = spec.rowsList ? ev(spec.rowsList) : null; if (!(Array.isArray(w0) && w0.length === 0)) rec.probs.push("圖不存在"); out.figs.push(rec); return; }
      var want = spec.rowsList ? ev(spec.rowsList) : null;
      if (spec.rowsList && !(Array.isArray(want))) rec.probs.push("預期列數算不出來：" + want);
      if (want && want.length !== figs.length) rec.probs.push("圖的張數 " + figs.length + " ≠ 預期 " + want.length);
      figs.forEach(function (fig, k) {
        var det = fig.querySelector("details.vz-nums");
        if (fig.closest("details")) rec.probs.push("圖放在 <details> 裡");
        if (marksOf(fig) < spec.marks) rec.probs.push("標記只有 " + marksOf(fig) + "（< " + spec.marks + "）");
        var rd = fig.querySelector(".vz-read"); if (!rd || rd.textContent.trim().length < 10) rec.probs.push("沒有「怎麼讀這張圖」");
        var sn = fig.querySelector(".vz-seen"); if (!sn || sn.hidden || sn.textContent.trim().length < 8) rec.probs.push("沒有「看到什麼」");
        if (spec.legend) { var lg = fig.querySelectorAll(".vz-legend .vz-lg"); if (lg.length < 2) rec.probs.push("沒有圖例（≥ 2 項）"); }
        if (!det) { rec.probs.push("沒有「看數字」"); return; }
        var sm = det.querySelector("summary"); if (!sm || sm.textContent.indexOf("看數字") !== 0) rec.probs.push("摘要不是「看數字」：" + (sm && sm.textContent));
        var before = rowsOf(det);
        det.open = true;
        var after = rowsOf(det);
        if (JSON.stringify(before) !== JSON.stringify(after)) rec.probs.push("點開前後表的列數不同 " + before + " → " + after);
        if (!before.length || !before.every(function (n) { return n > 0; })) rec.probs.push("原表不見了或是空的：" + before);
        var sum = before.reduce(function (a, b) { return a + b; }, 0);
        var exp = spec.rowsList ? (want && want[k]) : spec.rows ? ev(spec.rows) : null;
        if (spec.id === "pfw-") exp = ev("GFD.policyflow.banks.find(b => 'pfw-' + b.id === '" + fig.getAttribute("data-viz") + "').assets.length");
        if (exp != null && typeof exp !== "number") rec.probs.push("預期列數算不出來：" + exp);
        else if (exp != null && sum !== exp && !(spec.id === "ne-stats")) rec.probs.push("原表列數 " + sum + " ≠ JSON 的筆數 " + exp);
        if (spec.id === "ne-stats" && sum !== exp) rec.probs.push("成績表列數 " + sum + " ≠ " + exp);
        rec.rows.push(sum);
        det.open = false;
        // 提示框：滑過每個覆蓋層
        Array.prototype.forEach.call(fig.querySelectorAll(".vz-hit"), function (hit) {
          var r = hit.getBoundingClientRect();
          var tip = document.getElementById("tip");
          hit.dispatchEvent(new PointerEvent("pointermove", { clientX: r.left + r.width * 0.3, clientY: r.top + Math.min(20, r.height / 3), bubbles: true }));
          var ok = tip && !tip.hidden && /\d/.test(tip.textContent);
          out.hover.push([spec.id, !!ok]);
          if (!ok) rec.probs.push("滑過沒有出現含數字的提示框");
          hit.dispatchEvent(new PointerEvent("pointerleave", { bubbles: true }));
        });
        if (spec.hits && fig.querySelectorAll(".vz-hit").length !== spec.hits) rec.probs.push("覆蓋層 " + fig.querySelectorAll(".vz-hit").length + " ≠ " + spec.hits);
        if (spec.baseline) {   // 2026-11-30：基準線只有一條實線（取「目前這個事件」的 any_month.drop_all），沒有每列刻度或淡色虛線；原本常駐的那一句不能動
          if (fig.querySelectorAll("svg line.vz-ref").length !== 1 || fig.querySelector("svg line.vz-tick, svg line.vz-tick-halo, svg line.vz-ref-faint")) rec.probs.push("基準線應該只有一條實線（不可有每列小刻度或淡色虛線）");
          var snT = (fig.querySelector(".vz-seen") || {}).textContent || "";
          if (snT.indexOf("高於平常不等於有預測力") < 0 || !/只亮過 \d+～\d+ 次/.test(snT)) rec.probs.push("原本常駐的「只亮過 N～M 次，高於平常不等於有預測力」被動到了");
        }
        // 對比：圖上的文字（SVG）與說明文字
        Array.prototype.forEach.call(fig.querySelectorAll("svg text, .vz-read, .vz-seen, .vz-legend, .vz-read b, .vz-seen b"), function (el) {
          if (!el.getClientRects().length) return;
          var cs = getComputedStyle(el), isSvg = el instanceof SVGElement;
          var fg = lum(isSvg ? cs.fill : cs.color); if (!fg) return;
          var bg;
          if (isSvg && el.classList.contains("vz-seg")) {   // 段內文字：對它前面那個色塊
            var prev = el.previousElementSibling; var pc = prev ? getComputedStyle(prev).fill : null; var pl = pc && lum(pc);
            bg = pl ? pl.L : bgOf(el);
          } else bg = bgOf(el);
          var rt = ratio(fg.L, bg);
          rec.minC = Math.min(rec.minC || 99, rt);
          if (rt < __MIN__ && out.low.length < 8) out.low.push(spec.id + " " + el.tagName + "." + (el.getAttribute("class") || "") + " " + rt.toFixed(2) + " 「" + el.textContent.trim().slice(0, 16) + "」");
        });
        // 超出視窗的元素（圖本身）
        var b = fig.getBoundingClientRect();
        if (b.right > window.innerWidth + 1) out.wide.push(spec.id + " right=" + Math.round(b.right));
      });
      if (rec.minC != null && rec.minC < __MIN__) rec.probs.push("對比 " + rec.minC.toFixed(2));
      out.figs.push(rec);
    });
    (CFG.persist || []).forEach(function (p) {
      var els = Array.prototype.filter.call(document.querySelectorAll(p[0]), function (e) { return e.textContent.indexOf(p[1]) >= 0; });
      // 2026-12-05 擁有者「橘色的東西都先隱藏」：橘色框（.cs-warn／.ces-warn／.ne-notes／.lng-limits）改收在預設關閉的 details.lim-fold，
      // 摘要＝框開頭的粗體字、外面沒有別的收合、點開看得到（limShown）；不是橘色的（.note、.ces-base…）照舊常駐、不在 <details> 裡
      var good = els.filter(function (e) { return e.matches(".cs-warn, .ces-warn, .ne-notes, .lng-limits") ? limShown(e) : (!e.closest("details") && e.getClientRects().length > 0); });
      out.persist.push([p[0] + " 含「" + p[1] + "」", els.length, good.length]);
    });
    (CFG.order || []).forEach(function (o) {   // 例：匯率警語要在圖的後面
      var a = document.querySelector(o[0]), b = document.querySelector(o[2]);
      var cardEl = b && b.closest(".card");
      var warns = cardEl ? cardEl.querySelectorAll(".tw-warn") : [];
      var last = warns.length ? warns[warns.length - 1] : null;
      var okk = !!(last && b && (b.compareDocumentPosition(last) & Node.DOCUMENT_POSITION_FOLLOWING));
      out.order.push([o.join(" "), okk, !!(last && /匯率資料注意/.test(last.textContent))]);
    });
    out.w = window.innerWidth; out.sw = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth); out.cw = document.documentElement.clientWidth;
    out.bodyL = lum(getComputedStyle(document.body).backgroundColor).L;
    out.tabHidden = tab ? tab.hidden : null;
    if (CFG.figs.some(function (f) { return f.baseline; })) out.base0 = baseInfo();
    return out;
  }
  function finish(extra) {
    var out = measure();
    out.errs = errs; out.click = extra || null;
    var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  function clickTest() {   // 事件研究：點前 10 大的第二條，研究表要換成別的事件
    var hit = document.querySelector('[data-viz="cs-top10"] .vz-hit');
    if (!hit) return finish(null);
    var first = function () { var x = document.querySelector("#tab-scenario .ces-body > .card h3"); return x ? x.textContent : null; };
    var before = first();
    var r = hit.getBoundingClientRect(), n = document.querySelectorAll('[data-viz="cs-top10"] .vz-row').length || 10;
    hit.dispatchEvent(new MouseEvent("click", { clientX: r.left + r.width * 0.4, clientY: r.top + r.height * (1.5 / n), bubbles: true }));
    var t1 = Date.now();
    (function wait() {
      var now = first();
      if ((now && now !== before) || Date.now() - t1 > 10000) {
        var ok = now && now !== before;
        setTimeout(function () { var fa = document.querySelectorAll("#tab-scenario [data-viz]").length; sweep(function (sw) { burst(function (bu) { finish({ before: before, after: now, ok: !!ok, figsAfter: fa, sweep: sw, burst: bu }); }); }); }, 500);
      } else setTimeout(wait, 100);
    })();
  }
  var t0 = Date.now();
  function poll() {
    var tab = document.getElementById(CFG.tab);
    var ready = tab && !tab.hidden && document.querySelector(CFG.ready) && (!CFG.extra_ready || document.querySelector(CFG.extra_ready)) && !document.querySelector("#" + CFG.tab + " .loading");
    if (ready || Date.now() - t0 > 25000) setTimeout(CFG.click ? clickPre : finish, 600); else setTimeout(poll, 100);
  }
  function clickPre() { // 先量（量完圖會被點選換掉），量好的結果存著，再做點選測試
    var saved = measure();
    window.__measure = saved;
    var orig = finish;
    finish = function (extra) {
      var out = saved; out.errs = errs; out.click = extra || null;
      var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(out);
      document.body.appendChild(pre);
    };
    clickTest();
  }
  window.addEventListener("load", function () { setTimeout(poll, 50); });
})();
</script>
"""


def build_probe(spec, theme):
    cfg = dict(hash=spec["hash"], ready=spec["ready"], tab=spec["tab"], figs=spec["figs"], persist=spec.get("persist", []),
               order=spec.get("order", []), extra_ready=spec.get("extra_ready"), click=any(f.get("click") for f in spec["figs"]))
    return (with_lim(PROBE).replace("__CFG__", json.dumps(cfg, ensure_ascii=False)).replace("__THEME__", theme).replace("__MIN__", str(MIN_TEXT)))


def judge(spec, res, width):
    fails = []
    if res["errs"]:
        fails.append(f"JS 錯誤：{res['errs'][:3]}")
    if res.get("tabHidden") is not False:
        fails.append("分頁沒有顯示")
    for f in res["figs"]:
        if f["probs"]:
            fails.append(f"[{f['id']}] " + "；".join(dict.fromkeys(f["probs"])))
    for sel, n_all, n_ok in res["persist"]:
        if n_all == 0:
            fails.append(f"常駐的限制不見了：{sel}")
        elif n_ok == 0:
            fails.append(f"限制看不見：橘色框要收在預設關閉的限制點開處（點開看得到），其餘要常駐、不在 <details> 裡：{sel}")
    for name, after, has in res["order"]:
        if not after or not has:
            fails.append(f"匯率警語的位置／內容變了（要在圖後面、含「匯率資料注意」）：{name}")
    if res["sw"] > res["cw"] + 1:
        fails.append(f"整頁有橫向捲動（scrollWidth {res['sw']} > {res['cw']}）")
    if res["wide"]:
        fails.append(f"圖超出視窗右邊：{res['wide']}")
    if res["low"]:
        fails.append(f"對比不足（< {MIN_TEXT}）：{res['low']}")
    if res.get("click") is not None and not res["click"].get("ok"):
        fails.append(f"點前 10 大的橫條沒有換事件：{res['click']}")
    if any(f.get("baseline") for f in spec["figs"]):
        # 事前訊號圖的基準線：線的位置、線上的標籤、提示框、「怎麼讀」、表上方那句都等於「目前這個事件」JSON 的 any_month.drop_all（一位小數）；至少測兩個事件
        ck = res.get("click") or {}
        infos = [res.get("base0") or {}] + list(ck.get("sweep") or []) + ([ck["burst"]] if ck.get("burst") else [])
        if not ck.get("burst") or len(set(ck["burst"].get("burst") or [])) < 3:
            fails.append(f"快切測試沒有跑（至少連點 3 個不同事件）：{(ck.get('burst') or {}).get('burst')}")
        for i in infos:
            d = i.get("dbg") or {}
            if d.get("timedOut"):
                fails.append(f"事件 {i.get('id')}：等了 {d.get('waitMs')}ms，畫面還不屬於這個事件或圖沒畫好（畫面現況 {d}）")
            elif i and i.get("titleOk") is False:
                fails.append(f"事件 {i.get('id')}：畫面上的事件標題是 {d.get('title')!r}，不屬於這個事件")
        withchart = [i for i in infos if i.get("has") and i.get("want") is not None]
        if len({i["id"] for i in withchart}) < 2:
            fails.append(f"基準線只測到 {len({i['id'] for i in withchart})} 個有圖的事件（至少 2 個）：{[i.get('id') for i in infos]}")
        for i in withchart:
            v = f"{i['want']:.1f}"
            tag = f"事件 {i['id']}（JSON any_month.drop_all＝{i['want']}）"
            if i.get("label") != f"平常 {v}%":
                fails.append(f"{tag}：基準線上的標籤是 {i.get('label')!r}，應為「平常 {v}%」")
            if i.get("x") is None or abs(i["x"] - i["want"]) > 0.3:
                fails.append(f"{tag}：基準線的位置在 {i.get('x')}（應為 {i['want']}）")
            if f"平常任一個月 {v}%" not in (i.get("tip") or ""):
                fails.append(f"{tag}：提示框裡的平常比例不是 {v}%：{(i.get('tip') or '')[-60:]!r}")
            if i.get("baseB") != f"{v}%":
                fails.append(f"{tag}：圖上方「平常任一個月起算…的比例是」那句寫 {i.get('baseB')!r}，應為 {v}%")
            if f"{v}%" not in (i.get("read") or ""):
                fails.append(f"{tag}：「怎麼讀」裡的平常比例不是 {v}%")
    return fails


def one(chrome, url, width, profile):
    return T.run_chrome(chrome, url, width, profile)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--only", default="", help="只測某幾個分頁（逗號分隔：overview,vol,bond,twmarket,news,casestudy）")
    ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium")
        return 2
    local, pub = root / "dashboard.html", root / "docs" / "index.html"
    if not local.exists() or not pub.exists():
        print("SKIP：沒有建好的 dashboard.html 或 docs/index.html")
        return 2
    only = [x for x in a.only.split(",") if x] or list(PAGES)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_viz_"))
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
        for key in only:
            spec = PAGES[key]
            for mode in ("file", "http"):
                for theme in T.THEMES:
                    probe = build_probe(spec, theme)
                    if mode == "file":
                        page = tmp / f"{key}_local_{theme}.html"
                        page.write_text(T.inject(src_local, theme, probe), encoding="utf-8")
                        url = page.as_uri()
                    else:
                        page = site / f"probe_{key}_{theme}.html"
                        page.write_text(T.inject(src_pub, theme, probe), encoding="utf-8")
                        url = f"http://127.0.0.1:{port}/{page.name}"
                    for w in T.WIDTHS:
                        jobs.append((key, mode, theme, w, url))
        with cf.ThreadPoolExecutor(max_workers=a.jobs) as ex:
            futs = {ex.submit(one, chrome, url, w, tmp / f"prof_{key}_{mode}_{theme}_{w}"): (key, mode, theme, w) for key, mode, theme, w, url in jobs}
            for fu in cf.as_completed(futs):
                key, mode, theme, w = futs[fu]
                res, err = fu.result()
                name = f"{key} {mode} {w}px {theme}"
                if res is None:
                    results.append((name, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                    print(f"  FAIL {name}：沒有結果")
                    continue
                f = judge(PAGES[key], res, w)
                if theme == "dark" and res["bodyL"] > 0.2:
                    f.append("暗色主題沒有生效")
                if theme == "light" and res["bodyL"] < 0.5:
                    f.append("亮色主題沒有生效")
                results.append((name, f))
                ck = res.get("click") or {}   # 補畫（csWait 停滯後直接呼叫圖的 _render）不算失敗，但要看得到次數：次數變多代表頁面的 rAF 真的出問題
                nd = sum(1 for i in list(ck.get("sweep") or []) + ([ck["burst"]] if ck.get("burst") else []) if (i.get("dbg") or {}).get("nudged"))
                if nd:
                    nudges.append((name, nd))
                figs = "、".join(f"{x['id']}×{x['n']}" for x in res["figs"])
                minc = min([x.get("minC", 99) for x in res["figs"]] or [99])
                print(("  PASS " if not f else "  FAIL ") + f"{name}：{figs}｜最低對比 {minc:.2f}｜頁寬 {res['sw']}／{res['cw']}｜提示框 {sum(1 for _, ok in res['hover'] if ok)}／{len(res['hover'])}"
                      + (f"｜補畫 {nd} 次" if nd else "") + ("" if not f else "  ← " + "；".join(f)))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    if nudges:
        print(f"注意：{len(nudges)} 格、共 {sum(n for _, n in nudges)} 次是等不到 requestAnimationFrame、由測試直接呼叫 _render() 補畫的（無頭虛擬時間偶發；常常出現就要查頁面）：{sorted(nudges)}")
    bad = [n for n, f in results if f]
    if bad:
        print(f"VIZ MISC WEB TEST FAILED（{len(bad)}／{len(results)}）：{sorted(bad)}")
        return 1
    print(f"VIZ MISC WEB TEST PASSED（{len(results)} 項：{len(only)} 個分頁 × file／http × 390／1280 × 亮／暗）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
