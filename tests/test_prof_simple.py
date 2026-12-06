#!/usr/bin/env python3
"""網頁測試（2026-12-03 規格 T；2026-12-04 規格 T2 補強）：機構檔案分頁精簡版（web/js/24-profiles.js、26-five.js、76-audit.js）。
file／http × 390／1280 × 亮／暗，每一組把 11 家機構都切過（focus 五家用按鈕、其餘用「其他機構」下拉）。期望值一律由這支程式自己從
docs/data/profiles.json、holdings_<機構>.json、nport.json 算，不從頁面讀：
  - 機構選擇列在主卡之前，1280 寬時在分頁內容最上面 600px 內；數字稽核只有一行、「不符 N」看得到、不在 <details> 裡。
  - 收合區（details.pf5-fold）存在、預設關、關著時裡面沒有卡片；分頁內（收合區關著）.card ≤ 2。
  - 主卡順序：公開來源 → 總覽 → 限制框（2026-12-05 起是包著它的 details.lim-fold）→ 讀圖說明 → 各類別段；來源列的條數、標籤、分母＝JSON；判斷規則、讀圖說明都在（不在 <details> 裡）。
  - 每個（類別 × 來源）格子屬於 一般／微量（歷年每一期絕對值都 < 1%）／常數（每一期都相同）／看不到（每一期都是 0），由這支程式從 JSON 獨立算出，和頁面逐格比對：
    一般格有 SVG 折線、有「看到什麼」（文字＝JSON 的 see；唯一例外是「其他」的 13F 格）；微量與常數格是一行 .pf5-mini、沒有 svg；看不到的不畫。
    最新值文字和 JSON 原值經 fivePct 後完全相等（不是子字串）。總覽的數字同樣比對。13F 格序列最後一點就是最新一期時，圖上最後一點的標籤＝最新值。
  - 「看不到」清單雙向比對（期望集合 == 頁面集合，整類看不到與部分來源看不到分開比）。
  - 選擇權：持股明細檔逐期 PUT／CALL 全為 0 → 沒有這一段；最新一期為 0 → 只有一行、沒有圖；其餘有圖也有「看到什麼」（文字由這支程式重算）。
  - 讀圖說明常駐（不在任何 <details> 裡）；.pf5-late（橘色）2026-12-05 第二輪起收在預設關閉的 lim-fold、點開看得到；限制框（橘色）2026-12-05 起收在預設關閉的「讀這些數字要知道」點開處，點開後逐句照查；有資產負債表的機構主卡有「帳面成本」那句；N-PORT ≤ 2 檔的機構主卡寫出基金名稱；
    N-PORT 資料檔 limits 的「子顧問…」那句提到這家才出現（延後載入，載到才補）；13F 有股市以外類別的機構有「Form PF 不公開」。
  - N-PORT 折線的淨與多方 stroke 不同；序列最後一季晚於最新值的機構（Man）每個 N-PORT 格有 .pf5-late，而且最後一點不連線。
  - 主卡沒有「$0K」「。；」「〈完整日期〉 年底）」「每一期都是 0%」。
  - 每一家在收合區打開的狀態下、以及波克夏主卡每一段按「看標的」後，畫面上沒有字面的 null／undefined／NaN；整頁不橫捲。
  - 快速切換機構：前一家的非同步回呼（選擇權段、N-PORT 限制補句）不會寫進已經換掉的卡片。
  - 收合區點開後原有的卡都在（固定卡片標題＋每個掛件 data-extra），數量＝收合區標題寫的 N；開著時換機構，內容跟著換。
  - 「看明細」（稽核一行）：收合區打開、完整稽核列在畫面內、裡面的明細也打開；主卡「看標的 → 跳過去」（13F 持股明細）：目標在畫面內。
  - 沒有 JS 錯誤、390px 整頁不橫捲、對比（沿用 tests/test_news_tab.py 的判準）。
  - 2026-12-07（擁有者：「最新占比 0% 的細小類別拿掉」「以收合為主」）：
    只寫一行的格子（微量／常數）最新一期「顯示出來」是 0（0%／0.0%／0.00%；N-PORT 要多、空、淨都是）→ 不列出：不在類別段、不在總覽，
    一類只剩這種格子時整段不畫；它們改列在「看不到」那一行的點開處（data-miss="zero"，或併在「只畫看得到的來源」那條後面寫「，不列出」），
    句子裡的最新值、日期由這支程式從 JSON 算。選擇權最新一期 PUT、CALL 都是 $0 → 整段不列出（原本的一行改收進同一個點開處）。
    有折線的一般格最新是 0 照畫（期望值照舊由 cell_kind 算，頁面少畫就會被抓到）。頁面上不能再有顯示為 0 的一行式格子。
    每一句「看到什麼」收在預設關閉的 details.prof-seefold（摘要「看到什麼」），點開後文字照舊逐字等於 JSON（tests/seefold_js.py）。
用法：python3 tests/test_prof_simple.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面。
"""
import json
import math
import pathlib
import re
import sys
from decimal import Decimal, ROUND_HALF_UP

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402
from seefold_js import with_see     # noqa: E402

CATS =["equity", "bond", "fx", "commodity", "cash", "other"]
ZH = {"equity": "股市", "bond": "債市", "fx": "匯市", "commodity": "商品", "cash": "現金", "other": "其他"}
BSK = {"equity": ["equity", "eqm"], "bond": ["fixed"], "cash": ["cash", "tbills"], "other": ["rest"]}
MINI = 0.01          # 規格 T2 A1：歷年每一期的絕對值都小於 1% → 微量
OVK = {"13f": "13F（看穿 ETF）", "bs": "資產負債表", "nport": "N-PORT"}
ETF_NOTE = "Form PF 不公開"
AUD_DISC = 0   # main() 從 docs/data/audit.json 讀
FIXED = ["科技股大跌時，機構的 13F 怎麼跑", "跨機構總表：每家公開看得到多少", "一句話看懂", "總資產配置（公開看得到的部分）", "13F 持股明細（可以點進去看標的）",
         "投資習性（13F 美股多頭部位）", "產業比重逐年（13F 股票部位）", "比重變化：主動買賣 vs 股價漲跌", "常客標的", "最新一季持股", "公開大事時間軸"]

READY = ('var tab = document.getElementById("tab-profiles");\n'
         '    var ready = tab && !tab.hidden && tab.querySelector(".pf5-main .card") && tab.querySelector(".aud-bar") && !tab.querySelector(".loading");')
VIEWS = r"""
  var LAB = __LAB__, NP = __NP__;
  function wait(cond, then, t1) { t1 = t1 || Date.now(); if (cond() || Date.now() - t1 > 12000) setTimeout(then, 80); else setTimeout(function () { wait(cond, then, t1); }, 100); }
  function junk(root) { var out = [], tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), nd;
    while ((nd = tw.nextNode())) { if (/(^|[^A-Za-z])(null|undefined|NaN)([^A-Za-z]|$)/.test(nd.nodeValue) && nd.parentElement && nd.parentElement.getClientRects().length) out.push(nd.nodeValue.trim().slice(0, 40)); } return out; }
  function inView(el) { if (!el) return false; var r = el.getBoundingClientRect(); return r.bottom > 0 && r.top < window.innerHeight; }
  function each(root, sel, fn) { return root ? Array.prototype.map.call(root.querySelectorAll(sel), fn) : []; }
  // 文字（去掉點開才有的來源說明 .mix-prov-t）
  function txt(el) { if (!el) return null; var c = el.cloneNode(true); each(c, ".mix-prov-t", function (x) { x.remove(); }); return c.textContent; }
  function shown(el) { return !!(el && !el.closest("details") && el.getClientRects().length); }
  // 換機構：focus 的按鈕，或「其他機構」下拉
  function pick(tab, key) {
    var c = Array.prototype.find.call(tab.querySelectorAll(".prof-inst .chip"), function (x) { return x.textContent === LAB[key]; });
    if (c) { c.click(); return true; }
    var s = tab.querySelector(".prof-inst select.prof-other");
    var o = s && Array.prototype.find.call(s.options, function (x) { return x.value === key; });
    if (o) { s.value = key; s.dispatchEvent(new Event("change")); return true; }
    return false;
  }
  function npReady() { try { return typeof dataReady === "function" ? dataReady("nport") : true; } catch (e) { return true; } }
  function optReady(tab) { var o = tab.querySelector(".pf5-main .pf5-opt"); return !o || !o.hidden; }
  function mainInfo(tab, key) {
    var card = tab.querySelector(".pf5-main .pf5-card"), fold = tab.querySelector("details.pf5-fold"), chips = tab.querySelector(".prof-inst");
    var X = { key: key, card: !!card };
    if (!card) return X;
    var tr = tab.getBoundingClientRect();
    X.inst = card.dataset.inst;
    X.chipsTop = chips ? Math.round(chips.getBoundingClientRect().top - tr.top) : -1;
    X.chipsFirst = !!(chips && (chips.compareDocumentPosition(card) & 4));
    // 2026-12-05 第二輪：有不符時一行版是橘色（.aud-warn），收進預設關閉的 details.lim-fold（摘要寫出筆數）；那時改查「收在 lim-fold、點開看得到」，位置以那個收合計
    var aud = tab.querySelector(":scope > .aud-bar, :scope > details.lim-fold > .aud-bar"), audBox = aud ? (limFold(aud) || aud) : null;
    X.aud = aud ? { lines: aud.querySelectorAll("p").length, inDet: aud.classList.contains("aud-warn") ? !limShown(aud) : !!aud.closest("details"), fail: /不符 \d/.test(aud.textContent), afterChips: !!(chips && audBox.previousElementSibling === chips), text: aud.textContent } : null;
    X.fold = fold ? { open: fold.open, cards: fold.querySelectorAll(".card").length, sum: fold.querySelector("summary").textContent } : null;
    X.cardsClosed = tab.querySelectorAll(".card").length;
    X.title = card.querySelector(".card-h h3").textContent;
    X.sub = (tab.querySelector(".tab-head") || tab).textContent.indexOf("「看得到」＝公開申報裡至少有一期不是 0") >= 0;
    // 主卡內的順序：公開來源 → 總覽 → 限制框 → 讀圖說明 → 第一個類別段
    var kids = Array.prototype.slice.call(card.querySelector(".pf5-srcline").parentElement.children);
    // 2026-12-05：橘色限制框包進 details.lim-fold 之後，主卡這一層看到的是那個收合（改前直接是 .five-premise）
    var at = function (sel) { var e = card.querySelector(sel); return e ? kids.indexOf(limFold(e) || e) : -1; };
    X.order = [at(".pf5-srcline"), at(".pf5-ovs"), at(".five-premise"), at(".pf5-how"), at(".pf5-row[data-mk]")];
    X.srcs = each(card, ".pf5-srcs > li", function (l) { return { kind: l.dataset.kind, text: l.textContent, funds: !!l.querySelector("details.pf5-funds") }; });
    X.ovH = (card.querySelector(".pf5-h") || {}).textContent || "";
    X.ov = !!card.querySelector(".pf5-ovs .pf5-ov");
    X.ovLg = card.querySelectorAll(".pf5-ov .viz-lg").length;
    X.ovv = {}; X.ovOne = {};
    each(card, ".pf5-ov", function (o) { var m = {}; each(o, "[data-mk]", function (r) { m[r.dataset.mk] = r.querySelector(".pf5-v").textContent; });
      each(o, ".pf5-np .viz-row", function (r) { m[r.querySelector(".viz-nm").textContent] = r.querySelector(".pf5-v").textContent; }); X.ovv[o.dataset.ov] = m;
      X.ovOne[o.dataset.ov] = { one: !!o.querySelector(".pf5-one"), bar: !!o.querySelector(".pf5-bar"), tbl: !!o.querySelector("table"), text: o.textContent }; });
    X.secs = each(card, ".pf5-row[data-mk]", function (s) { return { mk: s.dataset.mk, tag: !!s.querySelector(".five-rh .pf5-tag"), btn: !!s.querySelector(".five-btn"),
      minisSvg: s.querySelectorAll(".pf5-minis svg").length,
      cells: each(s, ".five-src", function (c) { var ps = c.querySelectorAll("svg.five-svg path.five-line"), late = c.querySelector(".pf5-late"), see = c.querySelector(".five-see");
        return { kind: c.dataset.kind, val: txt(c.querySelector(".five-val .pf5-lv")), date: (c.querySelector(".five-val .five-date") || {}).textContent || "", den: c.querySelectorAll(".five-den").length,
          svg: c.querySelectorAll("svg.five-svg").length, lines: ps.length, subs: each(c, ".five-sub:not(.pf5-late)", function (p) { return p.textContent; }), see: see ? seeText(see) : null,     // 2026-12-07：「看到什麼」收在預設關閉的 prof-seefold；seeText＝確認收著、摘要對、點開看得到之後才讀（不合就回空字串）
          stroke: Array.prototype.map.call(ps, function (p) { return getComputedStyle(p).stroke; }),
          dash: Array.prototype.map.call(ps, function (p) { return getComputedStyle(p).strokeDasharray; }),
          lastM: Array.prototype.every.call(ps, function (p) { return /M[^LM]*$/.test(p.getAttribute("d") || ""); }),
          labs: each(c, "svg.five-svg circle title", function (t) { return t.textContent; }).slice(-1)[0] || "",
          // 2026-12-05 第二輪：.pf5-late 是橘色，收進預設關閉的 details.lim-fold（摘要＝前 14 字加「…」）、點開看得到；改前 shown(late)＝常駐
          late: late ? { text: late.textContent, shown: limShown(late) } : null }; }),
      minis: each(s, ".pf5-minis > .pf5-mini", function (p) { return { kind: p.dataset.kind, why: p.dataset.why, val: txt(p.querySelector(".pf5-lv")), text: txt(p), svg: p.querySelectorAll("svg").length }; }) }; });
    var miss = card.querySelector(".pf5-miss");
    X.miss = miss ? { sum: miss.querySelector("summary").textContent, full: each(miss, 'li[data-miss="full"]', function (l) { return l.dataset.mk; }),
      part: each(miss, 'li[data-miss="part"]', function (l) { return l.dataset.mk; }), text: miss.textContent, open: miss.open, n: card.querySelectorAll(".pf5-miss").length,
      zero: each(miss, 'li[data-miss="zero"]', function (l) { return l.dataset.mk; }), li: {} } : null;
    if (miss) each(miss, "li[data-miss]", function (l) { X.miss.li[l.dataset.mk] = txt(l); });
    X.optline = card.querySelectorAll(".pf5-optline").length;
    // 2026-12-07：主卡裡每一句「看到什麼：…」（不靠 class 找）都要收在預設關閉的 prof-seefold、點開看得到
    var sees = seeAll(card);
    X.seeN = sees.length; X.seeBad = sees.filter(function (p) { return !seeShown(p); }).map(function (p) { return p.textContent.slice(0, 24); });
    X.seeLoose = each(card, ".prof-see-line, .five-see", function (p) { return seeFold(p) ? 0 : 1; }).reduce(function (a, b) { return a + b; }, 0);
    var opt = card.querySelector(".pf5-opt");
    X.opt = opt ? { state: opt.dataset.opt, hidden: opt.hidden, svg: opt.querySelectorAll("svg.five-svg path.five-line").length, see: opt.querySelector(".five-see") ? seeText(opt.querySelector(".five-see")) : null,
      line: txt(opt.querySelector(".pf5-optline")), val: txt(opt.querySelector(".five-val .pf5-lv")), head: (opt.querySelector(".five-rh") || {}).textContent || null } : null;
    var pre = card.querySelector(".five-premise");
    // 2026-12-05 擁有者「橘色的東西都先隱藏」：限制框收在預設關閉的 details.lim-fold（摘要「讀這些數字要知道」）、外面沒有別的收合、點開看得到；改前 shown(pre)（常駐）
    X.premise = pre ? { shown: limShown(pre) && limFold(pre).firstElementChild.textContent === "讀這些數字要知道", head: (pre.querySelector(":scope > b") || {}).textContent || "", items: each(pre, "li", function (l) { return l.textContent; }) } : null;
    var how = card.querySelector(".pf5-how"), rule = card.querySelector(".pf5-rule");
    X.how = how ? { text: how.textContent, shown: shown(how) } : null;
    X.rule = rule ? { text: rule.textContent, shown: shown(rule) } : null;
    var all = card.textContent;
    X.bad = { usd0K: all.indexOf("$0K") >= 0, dsemi: all.indexOf("。；") >= 0, yend: /\d{4}-\d{2}-\d{2} 年底）/.test(all), zero: all.indexOf("每一期都是 0%") >= 0 };
    X.junk = junk(tab);
    X.sw = [Math.max(document.documentElement.scrollWidth, document.body.scrollWidth), document.documentElement.clientWidth];
    return X;
  }
  function views() {
    var tab = document.getElementById("tab-profiles"); var R = window.__ps = { insts: [] };
    var keys = __INSTS__, i = 0;
    function next() {
      if (i >= keys.length) return swapTest();
      var k = keys[i++];
      R.picked = (R.picked || 0) + (pick(tab, k) ? 1 : 0);
      // 選擇權段要等持股明細檔載入（file 模式同頁 JSON、http 模式 fetch）；N-PORT 的限制補句要等 nport 資料檔
      wait(function () { return optReady(tab) && (!NP[k] || npReady()); }, function () {
        var X = mainInfo(tab, k); R.insts.push(X);
        var card = tab.querySelector(".pf5-main .pf5-card");
        if (!card) return next();
        // 每一家：主卡每一段按「看標的」（資產負債表明細原本會印出字面 nullnull；展開的明細原本還有「$0K」）
        var bs = card.querySelectorAll(".five-btn");
        Array.prototype.forEach.call(bs, function (b) { b.click(); });
        wait(function () { return Array.prototype.every.call(card.querySelectorAll(".five-det"), function (d) { return d.hidden || (!d.querySelector(".loading") && (d.querySelector("table") || d.querySelector(".empty"))); }); }, function () {
          X.dets = { btns: bs.length, tables: card.querySelectorAll(".five-det table").length, junk: junk(card), usd0K: card.textContent.indexOf("$0K") >= 0,
            open: Array.prototype.filter.call(card.querySelectorAll(".five-det"), function (d) { return !d.hidden; }).length };
          next();
        });
      });
    }
    // 第二輪：收合區一直開著，每一家切過去（開著時換機構會重畫），等畫完再找字面 null／undefined／NaN、量橫向捲動。
    // 不在第一輪裡每家「開 → 關」：關著的 <details> 內容被換掉、同一個畫面更新裡又畫新的，無頭虛擬時間下兩步之間不一定有畫面更新，
    // Chrome 偶爾會丟出「ResizeObserver loop completed with undelivered notifications」（實測約五分之一；真實時間下 22 次開合 0 次），那是探針的走法造成的，不是頁面的錯
    function openAll() {
      var fold = tab.querySelector("details.pf5-fold"), j = 0;
      if (!fold) return foldTest();
      fold.open = true; if (fold._draw) fold._draw();
      function one() {
        if (j >= keys.length) return foldTest();
        var k = keys[j++], X = R.insts.filter(function (q) { return q.key === k; })[0] || {};
        pick(tab, k);
        wait(function () { var c = tab.querySelector(".pf5-main .pf5-card"); return c && c.dataset.inst === k && optReady(tab) && fold.querySelector(".prof-page .card") && !fold.querySelector(".loading"); }, function () {
          X.junkOpen = junk(tab); X.openCards = fold.querySelectorAll(".card").length; X.openStill = fold.open;
          X.swOpen = [Math.max(document.documentElement.scrollWidth, document.body.scrollWidth), document.documentElement.clientWidth];
          one();
        });
      }
      one();
    }
    // 快速切換：前一家的非同步回呼（選擇權段、N-PORT 限制補句）在這段同步程式結束後才跑，那時它的卡片已經被換掉，不能再寫進去
    function swapTest() {
      if (!LAB.man || !LAB.citadel) { R.swap = { skip: true }; return foldTest(); }
      pick(tab, "man");
      var oldCard = tab.querySelector(".pf5-main .pf5-card"), oldOpt = oldCard.querySelector(".pf5-opt"), oldLi = oldCard.querySelector(".pf5-np-lim");
      pick(tab, "citadel");
      wait(function () { return optReady(tab) && npReady(); }, function () {
        var card = tab.querySelector(".pf5-main .pf5-card");
        R.swap = { oldConnected: oldCard.isConnected, oldOpt: oldOpt ? { kids: oldOpt.childElementCount, hidden: oldOpt.hidden } : null, oldSub: oldLi ? oldLi.querySelectorAll(".pf5-subadv").length : -1,
          inst: card.dataset.inst, title: card.querySelector(".card-h h3").textContent, np: card.querySelectorAll(".pf5-np-lim").length, opts: card.querySelectorAll(".pf5-opt").length };
        openAll();
      });
    }
    function foldTest() {
      var fold = tab.querySelector("details.pf5-fold");
      if (!fold) return finish();
      fold.open = true;
      wait(function () { return fold.querySelector(".prof-page .card"); }, function () {
        var F = R.fold = { n: (fold.querySelector("summary").textContent.match(/共 (\d+) 張卡/) || [])[1] | 0 };
        F.cards = fold.querySelectorAll(".card").length;
        F.titles = Array.prototype.map.call(fold.querySelectorAll(".card > .card-h h3"), function (x) { return x.textContent; });
        F.extras = Array.prototype.map.call(fold.querySelectorAll(".prof-extra"), function (x) { return x.dataset.extra; });
        F.want = (window.PROF_EXTRA_SECTIONS || []).map(function (s) { return s.id; });
        F.toc = fold.querySelectorAll(".toc .chip").length;
        F.audFull = !!fold.querySelector(".aud-bar.aud-full table.aud-cats");
        F.one0 = (fold.querySelector(".prof-one") || {}).textContent || "";
        pick(tab, "deshaw");                     // 開著時換機構：重畫
        F.one1 = (fold.querySelector(".prof-one") || {}).textContent || "";
        F.openAfter = fold.open;
        // 連結 1：稽核一行的「看明細」——先關起來並換一家（關著時換機構會清空），再點
        fold.open = false;
        pick(tab, "aqr");
        F.clearedClosed = fold.querySelectorAll(".card").length === 0;
        var go = tab.querySelector(".aud-go"); if (go) go.click();
        setTimeout(function () {
          F.audLink = { open: fold.open, inView: inView(fold.querySelector(".aud-full")), inner: !!(fold.querySelector(".aud-full > details.more") || {}).open };
          // 連結 2：主卡股市「看標的」→「跳過去」（13F 持股明細卡）
          fold.open = false; pick(tab, "berkshire");
          var b = tab.querySelector('.pf5-main .pf5-row[data-mk="equity"] .five-btn'); if (b) b.click();
          wait(function () { return tab.querySelector('.pf5-main .pf5-row[data-mk="equity"] .five-det .note .linkish'); }, function () {
            var j = tab.querySelector('.pf5-main .pf5-row[data-mk="equity"] .five-det .note .linkish');
            F.jumpBtn = !!j; if (j) j.click();
            setTimeout(function () {
              F.holdLink = { open: fold.open, inView: inView(fold.querySelector(".mix-hold")) };
              pick(tab, "aqr");
              setTimeout(function () { R.junkOpen = junk(tab); finish(); }, 400);
            }, 1200);
          });
        }, 1200);
      });
    }
    next();
  }"""


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def js_fixed(x, d):
    """JS Number.prototype.toFixed（x ≥ 0）：取 x 這個倍精度數的精確十進位值、四捨五入到 d 位、同距取大。"""
    return str(Decimal(x).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP))


def five_pct(v):
    """fivePct（web/js/26-five.js）的 Python 版。2026-12-04：改前用 Decimal(a) * 100（十進位相乘），和 JS 的 (100 * a).toFixed()（先做浮點乘法）在邊界上不同
    （例：0.00095 → JS「0.10%」、舊寫法「0.09%」）；最新值現在要完全相等，所以照 JS 的算法先做浮點乘法。"""
    if not is_num(v):
        return "—"
    if v == 0:
        return "0%"
    a, s = abs(v), ("−" if v < 0 else "")
    return f"{s}{js_fixed(100 * a, 0 if a >= 0.1 else 1 if a >= 0.001 else 2)}%"


def five_usd(v):
    """fiveUsd（26-five.js）＝i13Usd（71-inst13f.js）的 Python 版，0 寫成「$0」。"""
    if not is_num(v):
        return "—"
    if v == 0:
        return "$0"
    a, s = abs(v), ("−" if v < 0 else "")
    if a >= 1e12:
        return f"{s}${js_fixed(a / 1e12, 2)} 兆"
    if a >= 1e9:
        return f"{s}${js_fixed(a / 1e9, 0 if a >= 1e11 else 1)}B"
    if a >= 1e6:
        return f"{s}${js_fixed(a / 1e6, 0)}M"
    return f"{s}${math.floor(a / 1e3 + 0.5)}K"


ZERO_RE = re.compile(r"^[−-]?\$?0(\.0+)?[%KMB]?$")


def zero_disp(*texts):
    """畫面上顯示出來是 0（0%／0.0%／0.00%／$0…）；傳幾個就要每一個都是。和頁面的 profZero（24-profiles.js）各寫各的。"""
    return bool(texts) and all(ZERO_RE.match(str(t).strip()) for t in texts)


def val_zero(val):
    """頁面上一行式格子的最新值文字（「0%」或「多 0%／空 0%／淨 0%」）是不是每一個數字都顯示為 0。"""
    return zero_disp(*[re.sub(r"^(多|空|淨)\s*", "", p.strip()) for p in (val or "").split("／")])


PZ = {"crypto-trust": "加密資產信託", "crypto-fund": "加密資產基金", "vix": "波動率", "multi-asset": "多資產", "unresolved": "基金未細分"}


def sub_parts(t):
    """「其中 A x%、B y%」→ [(那一段文字, 結尾的百分比文字或 None)]。"""
    out = []
    for p in re.sub(r"^其中\s*", "", t).split("、"):
        m = re.search(r"([−-]?\d+(?:\.\d+)?%)(（[^（）]*）)?$", p.strip())
        out.append((p, m.group(1) if m else None))
    return out


def sub_trim(t):
    """2026-12-07：一般格的補充行「其中 A x%、B y%」裡，最新一期顯示為 0 的子類不列出；一個都不剩就整行不放（None）。不是「其中」開頭的照原樣。"""
    if not t or not t.startswith("其中"):
        return t or None
    ps = sub_parts(t)
    keep = [p for p, v in ps if not (v and zero_disp(v))]
    if len(keep) == len(ps):
        return t
    return ("其中" + (" " if re.match(r"[A-Za-z0-9]", keep[0]) else "") + "、".join(keep)) if keep else None


def cell_kind(ser):
    """一個來源在一個類別的逐期序列（每期一列數字；N-PORT 是 多、空、淨）→ hidden／mini／const／normal。和頁面各寫各的。"""
    rows = [[v for v in r if is_num(v)] for r in ser]
    if not any(v != 0 for r in rows for v in r):
        return "hidden"
    if all(abs(v) < MINI for r in rows for v in r):
        return "mini"
    full = [r for r in rows if r]
    if all(r == full[0] for r in full):
        return "const"
    return "normal"


def expect(P, root, keys=None):
    """每家機構的期望：來源列、每個（類別 × 來源）格子的種類與最新值、看不到的類別、選擇權、限制框、讀圖說明、N-PORT 最後一季的註記。"""
    out = {}
    npj = root / "docs" / "data" / "nport.json"
    np_limits = (json.loads(npj.read_text(encoding="utf-8")).get("limits") or []) if npj.exists() else []
    for x in P["institutions"]:
        if (keys and x["key"] not in keys) or not x.get("five"):
            continue
        V = x["five"]
        mk = {m["id"]: m for m in V["markets"]}
        eq = [s for s in mk["equity"]["sources"] if not s.get("none")]
        base = {s["kind"]: s for s in mk["equity"]["sources"]}
        cats, late = {}, None
        for c in CATS:
            cells, miss, gone = {}, [], {}
            if c == "other":
                srcs = []
                if V.get("f13") and V.get("other13"):
                    kept = [(k, five_pct(v)) for k, v in V["other13"]["parts"].items() if not zero_disp(five_pct(v))]
                    srcs.append(dict(kind="13f", label=base.get("13f", {}).get("label", OVK["13f"]), value=V["other13"]["value"], date=V["other13"]["date"], see=None,
                                     sub_want=("其中 " + "、".join(f"{PZ.get(k, k)} {t}" for k, t in kept)
                                               + ("（基金未細分＝判斷不出是哪一類的基金）" if any(k == "unresolved" for k, _ in kept) else "")) if kept else None))
                if V.get("bs") and V.get("rest"):
                    srcs.append(dict(kind="bs", label=base.get("bs", {}).get("label", "資產負債表"), value=V["rest"]["value"], date=V["rest"]["date"], see=V["rest"].get("see"),
                                     sub_want=V["rest"].get("label") or None))
            else:
                srcs = mk[c]["sources"]
            for s in srcs:
                k = s["kind"]
                if s.get("none"):
                    miss.append(k)
                    continue
                if k == "13f":
                    ser = [[p["w"][c]] for p in V["f13"]["series"]]
                elif k == "nport":
                    ser = [q["m"].get(c) or [] for q in V["nport"]["series"]]
                else:
                    ser = [[sum(b["pct"][j] for j in BSK[c])] for b in V["bs"]["series"]]
                how = cell_kind(ser)
                if how == "hidden":
                    miss.append(k)
                    continue
                e = dict(how=how, label=s["label"], date=s["date"], see=s.get("see"), sub=s["sub_want"] if "sub_want" in s else sub_trim(s.get("sub")))
                if k == "nport":
                    e["latest"] = f"多 {five_pct(s['long'])}／空 {five_pct(s['short'])}／淨 {five_pct(s['net'])}"
                    e["ov"] = five_pct(s["net"])
                    last = V["nport"]["series"][-1]
                    if last["q"] > s["date"]:
                        cur = next(q for q in V["nport"]["series"] if q["q"] == s["date"])
                        e["late"] = late = f"圖上最後一季 {last['q']} 只有 {last['n_funds']} 檔基金申報（最新值用的 {s['date']} 是 {cur['n_funds']} 檔），兩者不能直接比。"
                    e["lastlab"] = f"{last['q']}（{last['n_funds']} 檔）"
                else:
                    e["latest"] = e["ov"] = five_pct(s["value"])
                    if k == "13f":
                        # 規格 T2 B5：序列最後一點就是最新一期時，圖點的值＝這一格的原值（s.value），不是序列裡四捨五入到 6 位的值
                        last = V["f13"]["series"][-1]
                        if last["report"] == s["date"]:
                            e["lastpt"] = f"{last['label']}：{s['label']} {five_pct(s['value'])}"
                            e["b5"] = five_pct(last["w"][c]) != five_pct(s["value"])       # 這一格分得出 B5 有沒有做（兩個值顯示不同）
                if how == "const":
                    e["const"] = five_pct(ser[0][0])
                # 2026-12-07：只寫一行的格子（微量／常數）最新一期顯示出來是 0 → 頁面不列出，改寫進「不列出」清單（句子由這裡從 JSON 組）
                zs = [five_pct(s[f]) for f in ("long", "short", "net")] if k == "nport" else [five_pct(s["value"])]
                if how != "normal" and zero_disp(*zs):
                    gone[k] = f"{s['label']} 最新一期 {e['latest']}（{s['date']}；{'歷年每一期都不到 1%' if how == 'mini' else '每一期都相同'}）"
                    continue
                cells[k] = e
            if c == "other" and V.get("nport"):
                miss.append("nport-other")
            cats[c] = dict(cells=cells, miss=miss, gone=gone)
        H = json.loads((root / "docs" / "data" / f"holdings_{x['key']}.json").read_text(encoding="utf-8"))
        ys = [y for y in H.get("years") or [] if y.get("opts") and y["opts"].get("PUT") and y["opts"].get("CALL")]
        nzy = [y for y in ys if any(is_num(y["opts"][k]["value"]) and y["opts"][k]["value"] != 0 for k in ("PUT", "CALL"))]
        if not nzy:
            opt = dict(kind="none")
        else:
            L = ys[-1]
            if all(L["opts"][k]["value"] == 0 for k in ("PUT", "CALL")):
                yrs = "（" + "、".join(str(y["year"]) for y in nzy) + "）" if len(nzy) <= 4 else ""
                # 2026-12-07：原本這種只剩一行（kind="line"）；現在整段不列出，同一句話收進「不列出」清單
                opt = dict(kind="gone", gone=f"選擇權（13F，名目；最新一期是 0，不列出）：最新一期（{L['report']}）PUT $0／CALL $0；歷年只有 {len(nzy)} 期不是 0{yrs}")
            else:
                def see(k):
                    hi = ys[0]
                    for y in ys:
                        if y["opts"][k]["value"] > hi["opts"][k]["value"]:
                            hi = y
                    return (f"{k} {ys[0]['report']} {five_usd(ys[0]['opts'][k]['value'])} → {L['report']} {five_usd(L['opts'][k]['value'])}，"
                            f"最高 {hi['report']} {five_usd(hi['opts'][k]['value'])}")
                opt = dict(kind="chart", val=f"PUT {five_usd(L['opts']['PUT']['value'])}／CALL {five_usd(L['opts']['CALL']['value'])}",
                           see=f"看到什麼：13F 選擇權名目：{see('PUT')}；{see('CALL')}。")
        f13 = lambda ok: any(ok(c) and "13f" in cats[c]["cells"] for c in CATS)     # noqa: E731
        drawn = lambda k: any(cats[c]["cells"].get(k, {}).get("how") == "normal" for c in CATS)   # noqa: E731
        funds = (V.get("nport") or {}).get("funds") or []
        word = (re.findall(r"[A-Za-z]+", x["label"]) or [None])[0]
        sub = next((t for t in np_limits if t.startswith("子顧問") and word and re.search(rf"(^|[^A-Za-z]){re.escape(word)}([^A-Za-z]|$)", t)), None) if V.get("nport") else None
        out[x["key"]] = dict(
            label=x["label"], srcs=[(s["kind"], f"{s['label']}——{s['denom']}") for s in eq], funds=funds, cats=cats,
            vis=[c for c in CATS if cats[c]["cells"]], hidden=[c for c in CATS if not cats[c]["cells"] and not cats[c]["gone"]],
            zero=[c for c in CATS if not cats[c]["cells"] and cats[c]["gone"]],
            part=[c for c in CATS if cats[c]["cells"] and (cats[c]["miss"] or cats[c]["gone"])], opt=opt, late=late,
            premise=dict(den=len(eq) > 1, f13=bool(V.get("f13")), cashfx=f13(lambda c: c in ("cash", "fx")), etf=f13(lambda c: c != "equity"), nport=bool(V.get("nport")),
                         names=funds if 0 < len(funds) <= 2 else [], sub=sub, bs=(V["bs"]["note"].split("；")[1] if V.get("bs") and any(s["kind"] == "bs" for s in eq) else None)),
            how=[t for t in [V["f13"]["note"] if V.get("f13") and drawn("13f") else None, V["nport"]["note"] if V.get("nport") and drawn("nport") else None,
                             V["bs"]["note"].split("；")[0] if V.get("bs") and drawn("bs") else None] if t])
    return out


def check_inst(k, x, e, w):
    """一家機構：頁面抓到的 x 對期望 e；回傳（問題清單、比對了幾個數值）。"""
    bad, n = [], 0
    if x.get("inst") != k or x.get("title") != f"{e['label']}：看得到的資產類別":
        bad.append(f"主卡不是這一家（data-inst {x.get('inst')}、標題 {x.get('title')}）")
    if not x["chipsFirst"] or (w >= 1280 and not (0 <= x["chipsTop"] <= 600)):
        bad.append(f"機構選擇列位置（在主卡前 {x['chipsFirst']}、離分頁頂 {x['chipsTop']}px）")
    a = x.get("aud") or {}
    if not a or a.get("lines") != 1 or a.get("inDet") or not a.get("fail") or not a.get("afterChips"):
        bad.append(f"稽核一行 {dict(a, text='')}")
    # 一行版也要有「已揭露的差異」那半句（少了會讓人以為通過的都是無條件通過）
    if AUD_DISC and f"通過裡有 {AUD_DISC} 筆是已揭露的差異" not in (a.get("text") or ""):
        bad.append(f"稽核一行少了「通過裡有 {AUD_DISC} 筆是已揭露的差異」")
    fo = x.get("fold") or {}
    if not fo or fo.get("open") or fo.get("cards"):
        bad.append(f"收合區應存在、預設關、關著沒有卡片 {fo}")
    if not re.match(r"^更多資料：持股明細、空單、N-PORT 基金明細、投資習性、大事紀、跨機構比較（共 \d+ 張卡）$", fo.get("sum") or ""):
        bad.append(f"收合區標題「{fo.get('sum')}」")
    if x["cardsClosed"] > 2:
        bad.append(f"收合區關著時分頁內 .card {x['cardsClosed']} 張（應 ≤ 2）")
    if not x.get("sub"):
        bad.append("分頁副標沒有寫「看得到」的定義")
    # 順序與常駐的幾行
    od = x.get("order") or []
    want_how = bool(e["how"])
    seq = [v for i, v in enumerate(od) if i != 3 or want_how]
    if any(v < 0 for v in seq) or seq != sorted(seq) or (not want_how and od[3] >= 0):
        bad.append(f"主卡順序應是 公開來源 → 總覽 → 限制框 → 讀圖說明 → 類別段（各自的位置 {od}；讀圖說明應{'有' if want_how else '沒有'}）")
    if x.get("ovH") != "總覽：每個來源最新一期" or not x["ov"] or x.get("ovLg"):
        bad.append(f"總覽（標題「{x.get('ovH')}」、有區塊 {x['ov']}、多餘的圖例 {x.get('ovLg')} 排）")
    got = [(s["kind"], s["text"]) for s in x.get("srcs") or []]
    for (gk, gt), (ek, et) in zip(got, e["srcs"]):
        if gk != ek or not gt.startswith(et):
            bad.append(f"來源列「{gt[:50]}」應以 JSON 的「{et}」開頭")
    if len(got) != len(e["srcs"]):
        bad.append(f"來源列 {len(got)} 條（JSON 有 {len(e['srcs'])} 個來源）")
    npl = next((s for s in x.get("srcs") or [] if s["kind"] == "nport"), None)
    if e["funds"] and (not npl or any(f not in npl["text"] for f in e["funds"]) or npl["funds"] != (len(e["funds"]) > 2)):
        bad.append(f"N-PORT 來源列沒有寫出基金名稱，或名單的收法不對（{len(e['funds'])} 檔；{npl}）")
    r = x.get("rule") or {}
    # 2026-12-07：顯示規則多一條「只寫一行的項目（含選擇權）最新一期顯示出來是 0 → 不列出」；舊的「選擇權最新一期是 0 → 不畫圖」不能還留著（已經不是那樣畫）
    if (not r.get("shown") or "至少有一期的原始值不是 0" not in r.get("text", "") or "歷年每一期都不到 1%" not in r.get("text", "")
            or "這種只寫一行的項目（含選擇權）最新一期顯示出來是 0 → 不列出" not in r.get("text", "") or "合計與其他比例不變" not in r.get("text", "") or "選擇權最新一期是 0 → 不畫圖" in r.get("text", "")):
        bad.append(f"判斷規則那行不見、藏在 <details> 裡或缺顯示規則（{r}）")
    h = x.get("how")
    if want_how:
        if not h or not h["shown"] or not h["text"].startswith("怎麼讀圖：") or any(t not in h["text"] for t in e["how"]):
            bad.append(f"讀圖說明不見、藏在 <details> 裡或缺 JSON 的說明句（{h}；應含 {e['how']}）")
    # 限制框
    p, pe = x.get("premise"), e["premise"]
    if not p or not p["shown"] or p["head"] != "讀這些數字要知道：" or not (1 <= len(p["items"]) <= 4):
        bad.append(f"限制框不見、沒有收在預設關閉的「讀這些數字要知道」點開處（或點開看不到）、標題不對或條數不在 1～4（{p}）")
    else:
        t = "\n".join(p["items"])
        for name, has, want in [("不同來源分母不同", "分母不同、不能相加（各自的分母見上面「公開來源」）" in t, pe["den"]), ("13F 只有美國上市的多頭", "13F 只有美國上市的多頭" in t, pe["f13"]),
                                ("13F 的「現金」只是", "13F 的「現金」只是" in t, pe["f13"] and pe["cashfx"]), (ETF_NOTE, ETF_NOTE in t and "「看穿 ETF」＝" in t, pe["f13"] and pe["etf"]),
                                ("N-PORT 只是", "N-PORT 只是" in t, pe["nport"]), ("子顧問", "子顧問" in t, bool(pe["sub"])), ("資產負債表是", "資產負債表是" in t, bool(pe["bs"]))]:
            if has != bool(want):
                bad.append(f"限制框「{name}」{'應該有' if want else '不該有'}")
        if pe["sub"] and pe["sub"] not in t:
            bad.append("限制框的「子顧問…」不是 N-PORT 資料檔的原句")
        if pe["bs"] and ("資產負債表是" + pe["bs"]) not in t:
            bad.append(f"限制框沒有資產負債表的帳面價值那句（{pe['bs']}）")
        for f in pe["names"]:
            if f"（這裡是 {'、'.join(pe['names'])}）" not in t:
                bad.append(f"限制框的 N-PORT 那條沒有寫出基金名稱 {f}")
    # 類別段：一般／微量／常數逐格比對
    secs = {s["mk"]: s for s in x["secs"]}
    if [s["mk"] for s in x["secs"]] != e["vis"]:
        bad.append(f"成段的類別 {[s['mk'] for s in x['secs']]}（JSON 規則算出 {e['vis']}）")
    for c in e["vis"]:
        s = secs.get(c)
        if not s:
            continue
        ec = e["cats"][c]["cells"]
        norm = {k: v for k, v in ec.items() if v["how"] == "normal"}
        line = {k: v for k, v in ec.items() if v["how"] != "normal"}
        gcell = {q["kind"]: q for q in s["cells"]}
        gmini = {q["kind"]: q for q in s["minis"]}
        if sorted(gcell) != sorted(norm) or len(s["cells"]) != len(norm):
            bad.append(f"{c} 有圖的來源格 {sorted(gcell)}（應 {sorted(norm)}）")
        if sorted(gmini) != sorted(line) or len(s["minis"]) != len(line) or s["minisSvg"]:
            bad.append(f"{c} 只寫一行的來源 {sorted(gmini)}（應 {sorted(line)}；裡面的 svg {s['minisSvg']} 張）")
        if s["tag"] != all(v["how"] == "mini" for v in ec.values()):
            bad.append(f"{c} 的「微量」標記 {s['tag']}（應 {not s['tag']}）")
        if not s["btn"] and ("13f" in ec or (c != "other" and ec)):
            bad.append(f"{c} 沒有「看標的」按鈕")
        for sk, v in norm.items():
            g = gcell.get(sk)
            if not g:
                continue
            n += 1
            if g["val"] != v["latest"] or g["date"] != f"（{v['date']}）":
                bad.append(f"{c}/{sk} 最新值「{g['val']}{g['date']}」≠ JSON 經 fivePct 的「{v['latest']}（{v['date']}）」")
            if g["svg"] != 1 or g["lines"] != (3 if sk == "nport" else 1) or g["den"] != 1:
                bad.append(f"{c}/{sk} 圖 {g['svg']} 張、線 {g['lines']} 條、分母 {g['den']} 行")
            want_see = None if (c == "other" and sk == "13f") else ("看到什麼：" + v["see"] if v["see"] else None)
            if g["see"] != want_see or (want_see is None and not (c == "other" and sk == "13f")):
                bad.append(f"{c}/{sk} 的「看到什麼」「{(g['see'] or '')[:30]}」≠ JSON 的 see「{(want_see or '')[:30]}」")
            # 2026-12-07：補充行「其中 A x%、B y%」裡顯示為 0 的子類不列出（其餘照 JSON 原字）；全是 0 就沒有這一行
            subs = g.get("subs") or []
            zs = [t for t in subs if t.startswith("其中") and any(pv and zero_disp(pv) for _, pv in sub_parts(t))]
            if zs or (v["sub"] and v["sub"] not in subs) or (not v["sub"] and any(t.startswith("其中") for t in subs)):
                bad.append(f"{c}/{sk} 的補充行 {subs}（應{'是「' + v['sub'] + '」' if v['sub'] else '沒有「其中…」這一行'}；顯示為 0 的子類不列出）")
            if v.get("lastpt") and g["labs"] != v["lastpt"]:
                bad.append(f"{c}/{sk} 圖上最後一點「{g['labs']}」≠ 這一格的最新值「{v['lastpt']}」")
            if sk == "nport":
                st = g["stroke"]
                if len(st) == 3 and (st[2] == st[0] or st[0] != st[1]):
                    bad.append(f"{c}/nport 折線顏色：多 {st[0]}、空 {st[1]}、淨 {st[2]}（淨要和多方不同色、多空同色）")
                # 多空同色，只靠線型分：多方實線、空方虛線、淨點線，三種都要不同（2026-12-05 複驗：拿掉虛線後多空變成同一條線、測試全過）
                ds = g.get("dash") or []
                if len(ds) == 3 and (ds[0] != "none" or ds[1] == "none" or ds[2] == "none" or ds[1] == ds[2]):
                    bad.append(f"{c}/nport 折線線型：多 {ds[0]}、空 {ds[1]}、淨 {ds[2]}（多方要實線、空方虛線、淨點線，三種不同）")
                if g["labs"].split("：")[0] != v["lastlab"]:
                    bad.append(f"{c}/nport 圖點標籤「{g['labs'][:20]}」應以「{v['lastlab']}」開頭")
                if bool(g["late"]) != bool(v.get("late")) or (g["late"] and (g["late"]["text"] != v["late"] or not g["late"]["shown"] or not g["lastM"])):
                    bad.append(f"{c}/nport 最後一季的註記 {g['late']}、最後一點不連線 {g['lastM']}（應「{v.get('late')}」）")
        for sk, v in line.items():
            g = gmini.get(sk)
            if not g:
                continue
            n += 1
            tail = "歷年每一期都不到 1%，不畫圖" if v["how"] == "mini" else f"每一期都是 {v['const']}，不畫圖"
            want = f"{v['label']}：{v['latest']}（{v['date']}）・{tail}"
            if g["why"] != v["how"] or g["val"] != v["latest"] or g["text"] != want or g["svg"]:
                bad.append(f"{c}/{sk} 一行「{g['text']}」（{g['why']}）≠「{want}」（{v['how']}）")
        # 2026-12-07：頁面上不能再有「最新一期顯示為 0」的一行式格子（不靠期望值，直接看頁面上那一行的數字）
        for g in s["minis"]:
            if val_zero(g["val"]):
                bad.append(f"{c}/{g['kind']} 一行式格子最新一期顯示為 0（「{g['text']}」），應不列出")
        for sk, v in ec.items():
            ov = (x.get("ovv") or {}).get(OVK[sk]) or {}
            n += 1
            if ov.get(ZH[c] if sk == "nport" else c) != v["ov"]:
                bad.append(f"總覽 {OVK[sk]} {c}：「{ov.get(ZH[c] if sk == 'nport' else c)}」≠ JSON 經 fivePct「{v['ov']}」")
    # 2026-12-07：不列出的格子（最新一期顯示為 0 的一行式格子）也不在總覽裡；整類只剩這種格子的不成段（上面 e['vis'] 已比對）
    for c in CATS:
        for sk in e["cats"][c]["gone"]:
            ov = (x.get("ovv") or {}).get(OVK[sk]) or {}
            if (ZH[c] if sk == "nport" else c) in ov:
                bad.append(f"總覽 {OVK[sk]} 還列著 {c}（最新一期顯示為 0 的一行式格子，應不列出）")
    for sk in ("13f", "bs"):
        rows = [c for c in CATS if sk in e["cats"][c]["cells"]]
        o = (x.get("ovOne") or {}).get(OVK[sk])
        if rows and (not o or o["one"] != (len(rows) == 1) or o["bar"] != (len(rows) > 1) or o["tbl"] != (len(rows) > 1)):
            bad.append(f"總覽 {OVK[sk]} 有 {len(rows)} 列：只有一列要寫成一行、不畫橫條和表（{dict(o or {}, text='')}）")
    if n < 3:
        bad.append(f"比對的數值只有 {n} 個（應 ≥ 3）")
    # 看不到：雙向比對
    m = x.get("miss")
    eo = e["opt"]
    zl = [ZH[c] for c in e["zero"]] + (["選擇權"] if eo["kind"] == "gone" else [])     # 2026-12-07：最新一期是 0、不列出的類別（與選擇權）
    if not e["hidden"] and not e["part"] and not zl:
        if m:
            bad.append(f"每個來源每一類都看得到，卻有「看不到」清單（{m['sum']}）")
    elif not m:
        bad.append("沒有「看不到／不列出」清單")
    else:
        heads = ([f"這家看不到：{'、'.join(ZH[c] for c in e['hidden'])}"] if e["hidden"] else []) + ([f"最新一期是 0、不列出：{'、'.join(zl)}"] if zl else [])
        want_sum = f"{'；'.join(heads)}（點開看原因）" if heads else "每一類都至少有一個來源看得到（有些來源缺某些類別，點開看）"
        want_zero = e["zero"] + (["opt"] if eo["kind"] == "gone" else [])
        if m["sum"] != want_sum or m["full"] != e["hidden"] or m["part"] != e["part"] or m["zero"] != want_zero or m["open"] or m["n"] != 1:
            bad.append(f"「看不到」清單「{m['sum']}」整類 {m['full']}、不列出 {m['zero']}、部分 {m['part']}、預設開著 {m['open']}、{m['n']} 份"
                       f"（應「{want_sum}」整類 {e['hidden']}、不列出 {want_zero}、部分 {e['part']}、預設關、1 份）")
        # 不列出的每一格在點開處都要有一句：來源、最新值、日期（由 JSON 算）、為什麼只有一行
        for c in CATS:
            gt = list(e["cats"][c]["gone"].values())
            li = (m.get("li") or {}).get(c) or ""
            if c in e["zero"] and not li.startswith(f"{ZH[c]}（最新一期是 0，不列出）：{'；'.join(gt)}"):
                bad.append(f"不列出清單 {c}：「{li[:70]}」應以「{ZH[c]}（最新一期是 0，不列出）：{'；'.join(gt)}」開頭")
            if c in e["part"] and (not li.startswith(f"{ZH[c]}（只畫看得到的來源）：") or any(f"{t}，不列出" not in li for t in gt)):
                bad.append(f"只畫看得到的來源 {c}：「{li[:70]}」應寫出不列出的來源 {gt}")
        if eo["kind"] == "gone" and (m.get("li") or {}).get("opt") != eo["gone"]:
            bad.append(f"不列出清單的選擇權「{(m.get('li') or {}).get('opt')}」≠「{eo['gone']}」")
        if ("N-PORT：「其他」類不在這份摘要裡" in m["text"]) != e["premise"]["nport"]:
            bad.append("有 N-PORT 的機構，「其他」類要有一句「N-PORT：『其他』類不在這份摘要裡」")
    # 選擇權
    o = x.get("opt")
    if x.get("optline"):
        bad.append(f"主卡還有只寫一行的選擇權（.pf5-optline {x['optline']} 個；2026-12-07 起最新一期是 0 整段不列出）")
    if eo["kind"] in ("none", "gone"):
        if o:
            bad.append(f"選擇權{'每一期都是 0' if eo['kind'] == 'none' else '最新一期 PUT、CALL 都是 $0'}，不該有這一段（{o}）")
    elif not o or o["hidden"] or o["state"] != eo["kind"]:
        bad.append(f"選擇權段應是 {eo['kind']}（頁面 {o}）")
    elif o["svg"] != 2 or o["val"] != eo["val"] or o["see"] != eo["see"]:
        bad.append(f"選擇權：圖線 {o['svg']} 條、最新值「{o['val']}」（應「{eo['val']}」）、看到什麼「{o['see']}」（應「{eo['see']}」）")
    # 2026-12-07：主卡每一句「看到什麼」都收著（預設關、摘要「看到什麼」、點開看得到、開頭重複的字藏起來）；句數＝有 see 的一般格＋選擇權有圖的那一句
    want_see_n = sum(1 for c in e["vis"] for sk, v in e["cats"][c]["cells"].items() if v["how"] == "normal" and v["see"] and not (c == "other" and sk == "13f")) + (1 if eo["kind"] == "chart" else 0)
    if x.get("seeN") != want_see_n or x.get("seeBad") or x.get("seeLoose"):
        bad.append(f"「看到什麼」{x.get('seeN')} 句（應 {want_see_n}）；沒有收在預設關閉的點開處或點開看不到：{x.get('seeBad')}；.prof-see-line 沒包進收合 {x.get('seeLoose')} 句")
    b = x.get("bad") or {}
    if any(b.values()):
        bad.append(f"主卡文字有不該出現的字樣（$0K {b.get('usd0K')}、「。；」{b.get('dsemi')}、完整日期後面接「年底）」{b.get('yend')}、「每一期都是 0%」{b.get('zero')}）")
    if x["junk"] or x.get("junkOpen") is None or x.get("junkOpen"):
        bad.append(f"字面 null／undefined／NaN：收合區關著 {x['junk'][:3]}、打開 {(x.get('junkOpen') or ['沒有檢查到'])[:3]}")
    if not x.get("openCards") or not x.get("openStill"):
        bad.append(f"收合區打開後沒有卡片（{x.get('openCards')} 張、開著 {x.get('openStill')}）")
    for nm in ("sw", "swOpen"):
        v = x.get(nm) or [0, 0]
        if v[0] > v[1] + 1:
            bad.append(f"整頁橫向捲動（{nm} {v}）")
    d = x.get("dets") or {}
    if not d.get("btns") or d.get("open", 0) < d.get("btns", 0) or d.get("junk") or d.get("usd0K"):
        bad.append(f"主卡每段按「看標的」：{d.get('btns')} 顆、打開 {d.get('open')} 段、字面 null {d.get('junk')}、有「$0K」{d.get('usd0K')}（金額 0 一律寫 $0）")
    if k == "berkshire" and d.get("tables", 0) < d.get("btns", 0):
        bad.append(f"波克夏主卡按「看標的」：{d.get('btns')} 顆、表 {d.get('tables')} 張")
    return bad, n


def make_judge(E, keys):
    base = T.judge

    def judge(res):
        f = [x.replace("時事分頁", "機構檔案分頁").replace("時事", "機構檔案").replace("#news", "#profiles") for x in base(dict(res, notes=True, text=max(res.get("text", 0), 200)))
             if "內容沒有畫出來" not in x]
        R = res.get("ps") or {}
        got = {x["key"]: x for x in R.get("insts") or []}
        nchk = 0
        if R.get("picked") != len(keys):
            f.append(f"只切到 {R.get('picked')} 家（應 {len(keys)} 家）")
        for k in keys:
            x, e = got.get(k), E[k]
            if not x or not x.get("card"):
                f.append(f"{k}：沒有主卡")
                continue
            bad, n = check_inst(k, x, e, res["w"])
            nchk += n
            if bad:
                f.append(f"{k}：{'；'.join(bad)}")
        S = R.get("swap") or {}
        if not S.get("skip"):
            oo = S.get("oldOpt") or {}
            if S.get("oldConnected") is not False or oo.get("kids") != 0 or oo.get("hidden") is not True or S.get("oldSub") != 0:
                f.append(f"快速切換：前一家的非同步內容寫進了已經換掉的卡片（{S}）")
            if S.get("inst") != "citadel" or S.get("np") != (1 if E["citadel"]["premise"]["nport"] else 0) or S.get("opts") != (0 if E["citadel"]["opt"]["kind"] in ("none", "gone") else 1):
                f.append(f"快速切換後的主卡不對（{S}）")
        F = R.get("fold") or {}
        miss = [t for t in FIXED if t not in (F.get("titles") or [])]
        if miss:
            f.append(f"收合區點開後缺卡：{miss}")
        if sorted(F.get("extras") or []) != sorted(F.get("want") or []) or not F.get("want"):
            f.append(f"收合區掛件 {F.get('extras')}（應 {F.get('want')}）")
        if not F.get("n") or F.get("cards") != F.get("n"):
            f.append(f"收合區標題寫 {F.get('n')} 張、實際 {F.get('cards')} 張")
        if F.get("toc", 0) < 4 or not F.get("audFull"):
            f.append(f"收合區裡的本頁目錄 {F.get('toc')} 顆、完整稽核 {F.get('audFull')}")
        if not F.get("openAfter") or "D. E. Shaw" not in (F.get("one1") or "") or F.get("one0") == F.get("one1"):
            f.append(f"開著時換機構沒有重畫（{(F.get('one0') or '')[:20]} → {(F.get('one1') or '')[:20]}）")
        if not F.get("clearedClosed"):
            f.append("關著時換機構，收合區裡還留著卡片")
        for nm in ("audLink", "holdLink"):
            L = F.get(nm) or {}
            if not (L.get("open") and L.get("inView")):
                f.append(f"{nm}：點了以後收合區開著 {L.get('open')}、目標在畫面內 {L.get('inView')}")
        if not (F.get("audLink") or {}).get("inner"):
            f.append("「看明細」沒有把完整稽核列裡的明細打開")
        if not F.get("jumpBtn"):
            f.append("主卡股市「看標的」裡沒有「跳過去」")
        if R.get("junkOpen"):
            f.append(f"收合區打開後有字面 null／undefined／NaN：{R['junkOpen'][:3]}")
        print(f"    {len(got)} 家、比對數值 {nchk} 個；收合區 {F.get('cards')} 張卡、目錄 {F.get('toc')} 顆；連結 {F.get('audLink')} {F.get('holdLink')}；快速切換 {S}")
        return f
    return judge


def main():
    root = pathlib.Path(sys.argv[sys.argv.index("--root") + 1]).resolve() if "--root" in sys.argv else T.ROOT
    pj = root / "docs" / "data" / "profiles.json"
    if not pj.exists():
        print(f"SKIP：{pj} 不存在（先 python3 gfd.py build --public）")
        return 2
    P = json.loads(pj.read_text(encoding="utf-8"))
    global AUD_DISC
    aj = root / "docs" / "data" / "audit.json"
    AUD_DISC = (((json.loads(aj.read_text(encoding="utf-8")).get("by_tab") or {}).get("profiles") or {}).get("disclosed") or 0) if aj.exists() else 0
    print(f"  稽核：機構檔案分頁已揭露的差異 {AUD_DISC} 筆")
    E = expect(P, root)
    focus = [k for k in P.get("focus") or [] if k in E]
    keys = focus + [k for k in E if k not in focus]
    for k in keys:
        e = E[k]
        cl = lambda how: [f"{ZH[c]}/{kk}" for c in CATS for kk, v in e["cats"][c]["cells"].items() if v["how"] == how]   # noqa: E731
        print(f"  期望 {k}：一般 {len(cl('normal'))} 格、微量 {cl('mini')}、常數 {cl('const')}、看不到 {[ZH[c] for c in e['hidden']]}、最新一期是 0 不列出 {[f'{ZH[c]}/{kk}' for c in CATS for kk in e['cats'][c]['gone']]}、選擇權 {e['opt']['kind']}"
              + (f"、N-PORT 最後一季不同期" if e["late"] else ""))
    if not any(e["late"] for e in E.values()):
        print("  注意：目前沒有任何機構的 N-PORT 序列最後一季晚於最新值，.pf5-late 這條路徑這次沒有測到")
    if not any(v.get("b5") and v["how"] == "normal" for e in E.values() for c in CATS for v in e["cats"][c]["cells"].values()):
        print("  注意：目前沒有任何一個有圖的 13F 格，序列最後一點（6 位小數）和最新值原值經 fivePct 後顯示不同；「圖上最後一點＝最新值」照樣逐格比對，"
              "但這份資料分不出圖點用的是哪一個值（規格 T2 B5 這條路徑這次沒有測到）")
    T.PROBE = (with_see(with_lim(T.PROBE)).replace('"#news"', '"#profiles"')
               .replace('var tab = document.getElementById("tab-news");\n    var out', 'var tab = document.getElementById("tab-profiles");\n    var out')
               .replace("hidden: tab ? tab.hidden : null", "hidden: tab ? tab.hidden : null, ps: window.__ps || {}")
               .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".card").length')
               .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".pf5-card")')
               .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));', READY)
               .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
                        "if (ready || Date.now() - t0 > 20000) setTimeout(views, 300); else setTimeout(poll, 100);\n  }"
                        + VIEWS.replace("__INSTS__", json.dumps(keys)).replace("__LAB__", json.dumps({k: E[k]["label"] for k in keys}, ensure_ascii=False))
                        .replace("__NP__", json.dumps({k: E[k]["premise"]["nport"] for k in keys}))))
    assert "tab-news" not in T.PROBE and "__ps" in T.PROBE and "function views" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
    T.judge = make_judge(E, keys)
    sys.argv = [sys.argv[0], "--root", str(root)]
    rc = T.main()
    print("PROF SIMPLE WEB TEST", "PASSED" if rc == 0 else ("SKIPPED" if rc == 2 else "FAILED"))
    return rc


if __name__ == "__main__":
    sys.exit(main())
