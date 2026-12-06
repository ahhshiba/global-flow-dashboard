"""網頁測試共用（2026-12-06，規格 Y＋規格 W）：「四大市場熱錢合成線」那張卡（web/js/23-cot.js 的 cotChart）的探針與比對。
tests/test_cot_tab.py 用：COT_Y 是放進探針的一段 JS（function cotY，做完呼叫 views()），check_all()／check_persist() 用 docs/data/cot.json 算期望值逐項比對。

這張卡有兩種看法：綜整（四條線一張圖，可只看一個市場）與分開（四張小圖，一張一個市場），三種縱軸：金額（億美元，預設）／z 分數／淨部位占未平倉 %。
探針照下面的順序操作並在每一步拍一張「快照」：
  預設（綜整・金額・對沖基金口徑・全期）→ 十字線三週（含算不出金額的一週、滿 1 萬億的一週）／觸控／鍵盤 → 逐一只看一個市場 → 回全部 →
  點編號、點直帶、鍵盤 Enter／空白鍵選段 → 事件開關 → z（十字線，含 z 還沒開始的一週）→ 占比 → 分開（十字線在三張不同的圖上、點編號、點直帶）→ z →
  金額（每張小圖自己的 Y 範圍）→ 大型投機客口徑（線開始前的空白處小字）→ 回綜整（小字改寫在讀數格）→ 只看商品 → 分開・z → 10 年（Home 鍵）→ 5 年 →
  回綜整（Home 鍵）→ 金額 → 只看債券。
另外三次「重新載入」：把第一次跑完時 localStorage 裡的 gfd:cot:* 原樣種回去再開一次頁面，看它記不記得看法、縱軸（新鍵 gfd:cot:yaxis）、只看哪個市場、事件開關；
以及只種舊鍵 gfd:cot:mode（擁有者的瀏覽器存過「占比」）→ 要被忽略，看到的仍是金額。check_nousd()：資料沒有金額鍵的副本 → 沒有「金額」那顆鈕、退回 z、不報錯。

快照比對（每一張）：幾張圖、每張幾條線、線是哪個市場與顏色；每條線逐點的 x＝那一週的日期、y＝那一週的值（用 svg 上標的座標換算）；
Y 範圍四張圖相同、包住資料而且不多留；刻度文字＝格式化的刻度值、格線在刻度值的位置、0 那條線比別的粗並寫著「0＝平常／0＝多空相等」；
灰色直帶數＝期間內的段數、左右邊＝段前 4 週／段內低點；編號 1…N 在直帶正上方；聯準會色帶；年份刻度；事件圓點；標題列的最新值與白話；
切換鈕的字與按下狀態；沒有「事件」「段」兩個孤立小字；卡片裡沒有東西超出視窗右邊；圖上的字對比 ≥ 4.5。
規格 W 另外比：兩軸名稱（縱軸隨模式換、在圖內、不壓刻度；橫軸「時間（年）」恰好一個）；金額模式債券線＝usd.bond_split 的美債期貨、讀數附聯邦基金；
分開＋金額每張圖自己的 Y 範圍；刻度千分位；滿 1 萬億加「約 … 兆美元」；「0＝…」不壓在線上（放不下就寫在圖例）；線開始前空白處的小字日期對 usd.first；
圖下方常駐灰字只在金額模式、不落入 89-limfold.js 的選擇器；「這張圖怎麼讀」的金額段逐句等於資料（rules／caveats／note／sources／27 列表）。
說明文字（usd.rules、usd.caveats…）一律和資料逐句比，不把句子寫死在這裡（後端會微調措辭）。
"""
import copy
import datetime
import json
import pathlib
import re
from decimal import ROUND_HALF_UP, Decimal

UP = {"fx": "往上＝做多外幣（做空美元）", "bond": "往上＝做多美債（賭殖利率跌）", "equity": "往上＝做多股票", "commodity": "往上＝做多商品"}      # 規格寫死的四句
COLOR = {"fx": "var(--s1)", "bond": "var(--s3)", "equity": "var(--s2)", "commodity": "var(--s7)"}                                          # 23-cot.js 的 COT_COLOR
ZERO = {"usd": "0＝多空金額相等", "z": "0＝平常", "pos": "0＝多空相等"}
ARROW = {"usd": ["↑ 淨多單", "↓ 淨空單"], "z": ["↑ 比平常偏多", "↓ 比平常偏空"], "pos": ["↑ 淨多單", "↓ 淨空單"]}
YNAME = {"usd": "淨部位金額（億美元）", "z": "和自己平常比（z 分數）", "pos": "淨部位占未平倉（%）"}       # 規格 W 寫死的縱軸名稱
YSHORT = {"usd": "金額（億美元）", "z": "z 分數", "pos": "占未平倉（%）"}                                # 分開看的小圖放不下整句，用短的
XNAME = "時間（年）"
AXIS_UNIT = {"usd": "億美元", "z": "z 分數", "pos": "%"}
BOND_USD, FF_USD = "債券（美債期貨）", "聯邦基金期貨另計"
MODE_BTN = {"usd": "金額（億美元）", "z": "和自己平常比（z 分數）", "pos": "淨部位占未平倉（%）"}


def ctl(usd_ok=True):
    modes = [MODE_BTN[k] for k in ("usd", "z", "pos") if usd_ok or k != "usd"]
    return ["看法:綜整（一張圖）|分開（四張小圖）", "縱軸:" + "|".join(modes), "期間:全期|10 年|5 年", "口徑:對沖基金口徑（2006 起）|大型投機客口徑（1995 起）"]


def lim_sel():
    """89-limfold.js 會自動收合的選擇器（常駐灰字不可落入）。讀原始檔，不寫死。"""
    js = (pathlib.Path(__file__).resolve().parent.parent / "web" / "js" / "89-limfold.js").read_text(encoding="utf-8")
    m = re.search(r'const LIMFOLD_SEL = "([^"]+)";', js)
    if not m:
        raise SystemExit("web/js/89-limfold.js 裡找不到 LIMFOLD_SEL")
    return m.group(1)


def strip_usd(S):
    """拿掉金額鍵的副本（＝規格 Z 之前的 site.json；後端金額那一段出錯時也長這樣）。"""
    S2 = copy.deepcopy(S)
    S2.pop("usd", None)
    S2["weekly"].pop("usd", None)
    if S2.get("long"):
        S2["long"]["weekly"].pop("usd", None)
    for x in S2.get("now") or []:
        x.pop("usd", None)
    return S2


HINT = "點圖上方的編號或灰色直帶，看那一段的說明和當週四個市場的數字。"
OLD_SUB = "每條線＝一個市場內各標的的平均；z 分數 0＝和自己過去 3 年平均一樣，+1＝比平常多做多一個標準差。灰底＝危機段（段前 4 週到段內低點），底下色帶＝聯準會升／降息循環，點上排標記看說明。"
OV_HEAD = "兩個口徑：大型投機客（CFTC 舊口徑「非商業」，1995 起）和對沖基金（Leveraged Funds／Managed Money，2006 起）不是同一群人，兩條線並存、沒有接在一起。"
BMIN, FMIN = 2.5, 2.0          # 直帶、聯準會色帶最窄的寬度（px）
PH = {("all", False): 300, ("all", True): 220, ("split", False): 110, ("split", True): 90}       # 圖高：桌機／手機（寬 < 560）
TOL = 0.011                    # 座標寫到小數兩位

COT_Y = r"""
  function cotY() {
    var CFG = __COT_CFG__;
    var tab = document.getElementById("tab-cot"), host = tab && tab.querySelector(".cot-plot"), card = host && host.closest(".card");
    var R = window.__cotY = { ok: false, persist: !!CFG.persist };
    function q(s, r) { return (r || card).querySelector(s); }
    function qa(s, r) { return Array.prototype.slice.call((r || card).querySelectorAll(s)); }
    function txt(e) { return e ? e.textContent : null; }
    function num(e, a) { return e ? parseFloat(e.getAttribute(a)) : null; }
    function day(iso) { return Date.parse(iso + "T00:00:00Z") / 864e5; }
    function svgs() { return qa("svg.cot-mp"); }
    function stored() { var o = {}; for (var i = 0; i < localStorage.length; i++) { var k = localStorage.key(i); if (k.indexOf("gfd:cot:") === 0) o[k] = localStorage.getItem(k); } return o; }
    function shown(e) { return !!e && e.getClientRects().length > 0 && (typeof e.checkVisibility !== "function" || e.checkVisibility({ contentVisibilityAuto: true, visibilityProperty: true })); }
    function cells() { return qa(".cot-cell").map(function (c) { var sw = q(".cot-sw", c), x = q(".cot-cell-x", c), g = q(".cot-cell-gap", c); return { m: c.dataset.m, nm: txt(q(".cot-cell-nm", c)), up: txt(q(".cot-cell-up", c)), d: txt(q(".cot-cell-d", c)),
      v: txt(q(".cot-cell-v", c)), big: txt(q(".cot-cell-big", c)), w: txt(q(".cot-cell-w", c)), x: x && shown(x) ? x.textContent : null, gap: g && shown(g) ? g.textContent : null,
      sw: sw ? sw.style.background : "", inPanel: !!c.closest(".cot-panel"), vis: c.getClientRects().length > 0 }; }); }
    function crossOf(s) { var l = q("line.cot-x", s); return { vis: l.getAttribute("visibility"), x: num(l, "x1"),
      dots: qa("circle.cot-dot", s).map(function (c) { return { vis: c.getAttribute("visibility"), cx: num(c, "cx"), cy: num(c, "cy") }; }) }; }
    function state() { return { when: txt(q(".cot-when")), cells: cells(), cross: svgs().map(crossOf) }; }
    function contrast(el, prop) { var c = lum(getComputedStyle(el)[prop]); return c ? ratio(c.L, bgOf(card)) : null; }
    // 文字在自己那張 svg 裡的位置（畫面像素，相對 svg 左上角；svg 沒有縮放所以＝svg 座標）
    function rel(el, s) { var a = el.getBoundingClientRect(), b = s.getBoundingClientRect(); return { x0: a.left - b.left, y0: a.top - b.top, x1: a.right - b.left, y1: a.bottom - b.top, w: a.width, h: a.height }; }
    function pts(s) { var out = []; qa("path.cot-line", s).forEach(function (p) { (p.getAttribute("d") || "").replace(/[ML](-?[\d.]+),(-?[\d.]+)/g, function (_, x, y) { out.push([+x, +y]); return ""; }); }); return out; }
    // 在可以自己橫捲的容器裡（例：「這張圖怎麼讀」裡的表格外框；關著的 details 內容在 Chrome 仍有版面）
    function inScroll(e) { for (var p = e.parentElement; p && p !== card; p = p.parentElement) { var ox = getComputedStyle(p).overflowX; if (ox === "auto" || ox === "scroll" || ox === "hidden") return true; } return false; }
    function snap() {
      var w = q(".cot-wrap"), evb = q(".cot-ev-toggle"), mn = q(".cot-money-note");
      var o = { view: w.dataset.view, mode: w.dataset.mode, basis: w.dataset.basis, solo: w.dataset.solo, i0: +w.dataset.i0, n: +w.dataset.n, iw: window.innerWidth,
        pressed: qa(".cot-ctl .chip[aria-pressed=true]").map(function (b) { return b.dataset.g + "=" + b.dataset.k; }).sort(),
        ctl: qa(".cot-ctl .chips").map(function (g) { return g.getAttribute("aria-label") + ":" + qa(".chip", g).map(txt).join("|"); }),
        soloBtns: qa(".cot-solo .chip").map(function (b) { var sw = q(".cot-sw", b); return [b.dataset.m, b.textContent, b.getAttribute("aria-pressed"), sw ? sw.style.background : ""]; }),
        when: txt(q(".cot-when")), axis: txt(q(".cot-axis-t")), axisX: txt(q(".cot-axis-x")), gapAll: txt(q(".cot-gap-all")), cap: txt(q(".cot-cap-t")), evBtn: evb ? [evb.textContent, evb.getAttribute("aria-pressed")] : null,
        cells: cells(), legend: qa(".cot-key > span").map(txt), legendZero: txt(q(".cot-key > .cot-key-zero")), info: txt(q(".tw-info")), store: stored(),
        note: mn ? { t: mn.textContent, vis: shown(mn), inDetails: !!mn.closest("details"), lim: mn.matches(CFG.limSel) || !!mn.closest(CFG.limSel) || !!mn.querySelector(CFG.limSel),
          afterStack: mn.previousElementSibling === q(".cot-stack"), c: contrast(mn, "color"), right: mn.getBoundingClientRect().right } : null,
        notes: qa(".cot-money-note").length,
        panels: qa(".cot-stack > .cot-panel").map(function (p) { return [p.dataset.m, !!(p.firstElementChild && p.firstElementChild.classList.contains("cot-cell")), !!q("svg.cot-mp", p)]; }),
        over: qa("*").filter(function (e) { var r = e.getBoundingClientRect(); return r.width && r.right > window.innerWidth + 1 && !inScroll(e); }).map(function (e) { return e.tagName + "." + (e.getAttribute("class") || ""); }).slice(0, 5),
        sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth), cw: document.documentElement.clientWidth };
      var tc = 99;
      qa("svg.cot-mp text").forEach(function (t) { if (t.closest('.cot-segmark[aria-pressed="true"]')) return; var c = contrast(t, "fill"); if (c != null && c < tc) tc = c; });
      o.minText = tc;
      o.xnames = qa("text.cot-xname").length;
      o.svgs = svgs().map(function (s) {
        var vb = s.viewBox.baseVal, r = s.getBoundingClientRect(), P = pts(s);
        return { m: s.dataset.m, ml: num(s, "data-ml"), pw: num(s, "data-pw"), oy: num(s, "data-oy"), ph: num(s, "data-ph"), y0: num(s, "data-y0"), y1: num(s, "data-y1"), d0: num(s, "data-d0"), d1: num(s, "data-d1"),
          W: vb.width, H: vb.height, bw: r.width, bh: r.height, left: r.left, right: r.right,
          paths: qa("path.cot-line", s).map(function (p) { var cs = getComputedStyle(p); return { m: p.dataset.m, d: p.getAttribute("d"), stroke: p.style.stroke, color: cs.stroke, sw: parseFloat(cs.strokeWidth), op: parseFloat(cs.opacity), c: contrast(p, "stroke") }; }),
          ticks: qa("text.cot-tk", s).map(function (t) { return { v: num(t, "data-v"), t: t.textContent, r: rel(t, s) }; }),
          grid: qa("line.cot-grid, line.cot-zero", s).map(function (l) { return { v: num(l, "data-v"), y: num(l, "y1"), x1: num(l, "x1"), x2: num(l, "x2"), zero: l.classList.contains("cot-zero"), sw: parseFloat(getComputedStyle(l).strokeWidth) }; }),
          zeroT: qa("text.cot-zero-t", s).map(txt), dir: qa("text.cot-dir", s).map(txt),
          // 「0＝…」的字框裡有幾個線上的點（字框上下各縮 2px、左右各縮 1px＝字實際有墨的範圍）：應該是 0
          zero: qa("text.cot-zero-t", s).map(function (t) { var b = rel(t, s); return { t: t.textContent, r: b, hit: P.filter(function (p) { return p[0] >= b.x0 + 1 && p[0] <= b.x1 - 1 && p[1] >= b.y0 + 2 && p[1] <= b.y1 - 2; }).length }; }),
          dirs: qa("text.cot-dir", s).map(function (t) { return { t: t.textContent, d: t.getAttribute("data-dir"), y: num(t, "y"), r: rel(t, s) }; }),
          yname: qa("text.cot-yname", s).map(function (t) { return { t: t.textContent, r: rel(t, s) }; }),
          xname: qa("text.cot-xname", s).map(function (t) { return { t: t.textContent, r: rel(t, s) }; }),
          yearR: qa("text.cot-yr", s).map(function (t) { return rel(t, s); }),
          gaps: qa("text.cot-gap", s).map(function (t) { return { m: t.getAttribute("data-m"), t: t.textContent, r: rel(t, s), rows: t.querySelectorAll("tspan").length }; }),
          bands: qa("rect.cot-band", s).map(function (b) { return { id: b.dataset.id, x: num(b, "x"), w: num(b, "width"), y: num(b, "y"), h: num(b, "height"), on: b.classList.contains("cot-band-on") }; }),
          fed: qa("rect.cot-fed", s).map(function (b) { return { dir: b.classList.contains("cot-fed-up") ? "up" : b.classList.contains("cot-fed-down") ? "down" : "?", x: num(b, "x"), w: num(b, "width") }; }),
          fedT: qa("text.cot-fed-t", s).map(txt),
          years: qa("text.cot-yr", s).map(function (t) { return [+t.textContent, num(t, "x")]; }),
          marks: qa(".cot-segmark", s).map(function (g) { return { id: g.dataset.id, k: g.dataset.k, t: txt(g.querySelector("text")), x: num(g.querySelector("circle"), "cx"), on: g.getAttribute("aria-pressed"), role: g.getAttribute("role"), tab: g.getAttribute("tabindex") }; }),
          evs: qa(".cot-mark", s).map(function (g) { return { id: g.dataset.id, x: num(g.querySelector("circle"), "cx"), on: g.getAttribute("aria-pressed") }; }),
          orphan: qa("text", s).filter(function (t) { return /^(事件|段)$/.test(t.textContent.trim()); }).length,
          cross: crossOf(s) };
      });
      return o;
    }
    function xy(s, px) { var r = s.getBoundingClientRect(), vb = s.viewBox.baseVal; return [r.left + px * r.width / vb.width, r.top + (num(s, "data-oy") + 12) * r.height / vb.height]; }
    function pxOf(s, iso) { return num(s, "data-ml") + (day(iso) - num(s, "data-d0")) / (num(s, "data-d1") - num(s, "data-d0")) * num(s, "data-pw"); }
    function ptr(type, pi, px, kind) { var s = svgs()[pi], c = xy(s, px); s.querySelector(".hit").dispatchEvent(new PointerEvent(type, { bubbles: true, clientX: c[0], clientY: c[1], pointerType: kind || "mouse" })); }
    function hover(pi, iso) { ptr("pointermove", pi, pxOf(svgs()[pi], iso)); var o = state(); o.date = iso; o.panel = pi; return o; }
    function leave(pi) { ptr("pointerleave", pi, 0); return state(); }
    // 點一下（MouseEvent 的座標會被瀏覽器取成整數）：回傳實際點到的 x（svg 座標），期望的那一週由它換算
    function clickAt(pi, px) { var s = svgs()[pi], c = xy(s, px), ev = new MouseEvent("click", { bubbles: true, clientX: c[0], clientY: c[1] }), r = s.getBoundingClientRect();
      s.querySelector(".hit").dispatchEvent(ev); return (ev.clientX - r.left) * s.viewBox.baseVal.width / r.width; }
    function press(g, k) { var b = q('.cot-ctl .chip[data-g="' + g + '"][data-k="' + k + '"]'); if (!b) throw new Error("找不到切換鈕 " + g + "=" + k); b.click(); }
    function soloTo(m) { var b = q('.cot-solo .chip[data-m="' + m + '"]'); if (!b) throw new Error("找不到市場鈕 " + m); b.click(); }
    function click(el) { if (!el) throw new Error("找不到要點的東西"); el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }
    function key(el, k) { if (!el) throw new Error("找不到要按鍵的東西"); var ev = new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }); el.dispatchEvent(ev); return ev.defaultPrevented; }
    function sel() { return { info: txt(q(".tw-info")), hasM: !!q(".tw-info .tw-info-m"), bandsOn: svgs().map(function (s) { return qa("rect.cot-band-on", s).map(function (b) { return b.dataset.id; }); }),
      marksOn: qa('.cot-segmark[aria-pressed="true"]').map(function (g) { return g.dataset.id; }), evsOn: qa('.cot-mark[aria-pressed="true"]').map(function (g) { return g.dataset.id; }), state: state() }; }
    function bandPx(pi, id) { var b = q('rect.cot-band[data-id="' + id + '"]', svgs()[pi]); if (!b) throw new Error("找不到直帶 " + id); return num(b, "x") + num(b, "width") / 2; }
    // 鍵盤 Home：回傳按完之後圖上方（綜整）或第一張小圖標題列（分開）的日期字，然後讓焦點離開
    function home() { var st = q(".cot-stack"), pd = key(st, "Home"), w = txt(q(".cot-when")) || txt(q(".cot-cell-d")), vis = svgs()[0].querySelector("line.cot-x").getAttribute("visibility");
      st.dispatchEvent(new FocusEvent("blur")); return [w, pd, vis]; }
    function run() {
      R.title = txt(q("h3")); R.sub = txt(q(".card-sub")); R.note = txt(q(":scope > .note"));
      R.init = snap();
      var how = q("details.cot-how");
      R.how = { exists: !!how };
      if (how) {
        R.how.open0 = how.open; R.how.summary = txt(how.firstElementChild); R.how.inFold = !!how.parentElement.closest("details"); R.how.text = how.textContent;
        R.how.shown0 = qa(".more-b > *", how).some(shown);
        how.open = true;
        R.how.shown1 = qa(".more-b > *", how).every(shown) && qa(".more-b > *", how).length;
        // 金額怎麼算：後端給的規則、限制、債券拆兩條的說明、來源、27 個標的的表（點開之後量：整頁不可橫捲，表格自己可以）
        var tw = q(".cot-usd-tbl", how);
        R.how.usd = { has: !!q(".cot-usd-rules", how), heads: qa("h4", how).map(txt), rules: qa(".cot-usd-rules > li", how).map(txt), caveats: qa(".cot-usd-caveats > li", how).map(txt),
          split: txt(q(".cot-usd-split", how)), src: txt(q(".cot-usd-src", how)), th: qa(".cot-usd-sizes thead th", how).map(txt),
          rows: qa(".cot-usd-sizes tbody tr", how).map(function (tr) { return qa("td", tr).map(txt); }),
          rowsShown: qa(".cot-usd-sizes tbody tr", how).filter(shown).length,
          sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth), cw: document.documentElement.clientWidth,
          wrapRight: tw ? tw.getBoundingClientRect().right : null, wrapOx: tw ? getComputedStyle(tw).overflowX : null, iw: window.innerWidth,
          lim: !!how.querySelector(CFG.limSel) };
        how.open = false;
      }
      R.outside = (function () { var c = card.cloneNode(true); Array.prototype.forEach.call(c.querySelectorAll("details"), function (d) { d.remove(); }); return c.textContent; })();
      if (CFG.persist) return;
      // 金額的格式（真實資料裡沒有「顯示出來剛好是 0.0」的週，直接拿幾個數字問頁面上的格式化函式；23-cot.js 的函式是全域的）
      R.fmt = typeof cotValText === "function" && typeof cotWord === "function" && typeof cotUsdBig === "function"
        ? CFG.fmtVals.map(function (v) { return [cotValText(v, "usd"), cotUsdBig(v), cotWord(v, "usd", false)]; }) : null;
      // 十字線：綜整圖（金額）上三週（算不出金額的一週、滿 1 萬億的一週、最近）、移開
      R.hov0 = CFG.hovUsd.map(function (d) { return hover(0, d); });
      R.leave0 = leave(0);
      // 觸控：滑過不動、點一下把直線放在那一週、離開焦點回到最新
      ptr("pointermove", 0, pxOf(svgs()[0], CFG.hovTff[1]), "touch");
      R.touchMove = state();
      var cpx = clickAt(0, pxOf(svgs()[0], CFG.hovTff[1]));
      R.touchClick = state(); R.touchClick.px = cpx;
      var stack = q(".cot-stack");
      stack.dispatchEvent(new FocusEvent("blur"));
      R.touchBlur = state();
      // 鍵盤
      R.kbd = ["ArrowLeft", "PageUp", "Home", "ArrowRight", "End", "PageDown"].map(function (k) {
        var ev = new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true }); stack.dispatchEvent(ev); return [k, txt(q(".cot-when")), ev.defaultPrevented, svgs()[0].querySelector("line.cot-x").getAttribute("visibility")]; });
      stack.dispatchEvent(new FocusEvent("blur"));
      R.kbdBlur = txt(q(".cot-when"));
      R.stackAttr = [stack.getAttribute("tabindex"), stack.getAttribute("role"), stack.getAttribute("aria-label")];
      // 只看一個市場
      R.solo = {}; R.soloHov = {}; R.soloStore = {};
      CFG.markets.forEach(function (m) { soloTo(m); R.solo[m] = snap(); R.soloStore[m] = localStorage.getItem("gfd:cot:solo"); R.soloHov[m] = hover(0, CFG.hovUsd[1]); leave(0); });
      soloTo("all");
      R.soloBack = snap();
      // 點編號、點直帶
      click(q('.cot-segmark[data-k="' + CFG.markK + '"]'));
      R.mark = sel();
      clickAt(0, bandPx(0, CFG.bandId));
      R.band = sel();
      leave(0);
      // 編號用鍵盤選：Enter、空白鍵（別的鍵不選）
      R.keyOther = key(q('.cot-segmark[data-k="' + CFG.keyK[0] + '"]'), "a"); R.markOther = sel();
      R.keyEnter = key(q('.cot-segmark[data-k="' + CFG.keyK[0] + '"]'), "Enter"); R.markEnter = sel();
      R.keySpace = key(q('.cot-segmark[data-k="' + CFG.keyK[1] + '"]'), " "); R.markSpace = sel();
      // 事件開關
      click(q(".cot-ev-toggle"));
      R.evOn = snap();
      click(qa(".cot-mark")[CFG.evIdx]);
      R.evSel = sel();
      click(q(".cot-ev-toggle"));
      R.evOff = snap();
      click(q(".cot-ev-toggle"));
      // z 分數（事件開著）
      press("mode", "z");
      R.z = snap();
      R.storeZ = stored();
      R.zHov = CFG.hovTff.map(function (d) { return hover(0, d); });
      leave(0);
      // 占比
      press("mode", "pos");
      R.pos = snap();
      R.posHov = hover(0, CFG.hovTff[1]);
      leave(0);
      // 分開：四張小圖
      press("view", "split");
      R.split = snap();
      R.storeSplit = stored();
      R.hovS = [hover(0, CFG.hovTff[0]), hover(2, CFG.hovTff[1]), hover(3, CFG.hovTff[2])];
      R.leaveS = leave(3);
      click(q('.cot-segmark[data-k="' + CFG.markK2 + '"]'));
      R.markS = sel();
      clickAt(2, bandPx(2, CFG.bandId));
      R.bandS = sel();
      leave(2);
      press("mode", "z");
      R.splitZ = snap();
      // 分開・金額：每張小圖自己的 Y 範圍
      press("mode", "usd");
      R.splitUsd = snap();
      R.infoUsd = sel();
      R.hovSU = [hover(1, CFG.hovUsd[0]), hover(3, CFG.hovUsd[1])];
      leave(3);
      // 大型投機客口徑・金額：外匯、商品的線比較晚才開始（空白處的小字）
      press("basis", "long");
      R.splitLongUsd = snap();
      R.hovLU = [hover(0, CFG.hovLong[0]), hover(2, CFG.hovLong[1])];
      leave(2);
      press("view", "all");
      R.allLongUsd = snap();
      soloTo("commodity");
      R.soloLongCom = snap();
      soloTo("all");
      press("view", "split");
      press("mode", "z");
      R.splitLong = snap();
      R.hovL = [hover(1, CFG.hovLong[0]), hover(3, CFG.hovLong[1])];
      leave(3);
      press("yrs", "10");
      R.split10 = snap();
      R.home10 = home();
      press("yrs", "5");
      R.split5 = snap();
      press("view", "all");
      R.all5 = snap();
      R.home5 = home();
      press("mode", "usd");
      R.all5usd = snap();
      soloTo("bond");
      R.fin = snap();
    }
    if (card) { try { run(); R.ok = true; } catch (e) { R.err = String((e && e.stack) || e); } } else R.err = "找不到合成線那張卡（.cot-plot）";
    return views();
  }
"""


# ── 格式（照 web/js/10-core.js 的 fmtSigned／fmtAxis 與 23-cot.js 的 cotUsdNum／cotUsdBig／cotUsdTick）──
def fin(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def tofixed(v, d):
    return str(Decimal(abs(v)).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP))


def fsigned(v, d=1, suf=""):
    t = tofixed(v, d)
    return ("±" if float(t) == 0 else "+" if v > 0 else "−") + t + suf


def usd_num(v):
    """金額：千分位、小數 1 位；顯示出來是 0 的不帶正負號（規格：「0.0 億美元」）。"""
    t = Decimal(tofixed(v, 1))
    return ("" if t == 0 else "+" if v > 0 else "−") + f"{t:,.1f}"


def usd_amt(v):
    return usd_num(v) + " 億美元" if fin(v) else "—"


def usd_big(v):
    """絕對值滿 1 萬億：加括號換算成兆。"""
    return f"（約 {tofixed(abs(v) / 10000, 2)} 兆美元）" if fin(v) and abs(v) >= 10000 else ""


def usd_tick(v):
    a = abs(v)
    t = f"{a:,.0f}" if float(a).is_integer() else f"{Decimal(tofixed(a, 1)):,.1f}"
    return ("−" if v < 0 else "") + t


def val_text(v, mode):
    if mode == "usd":
        return usd_amt(v)
    return "—" if not fin(v) else fsigned(v, 2 if mode == "z" else 1, "" if mode == "z" else "%")


def word(v, mode, early):
    """值後面的白話：只看正負號（規格：正→偏多／淨多單、負→偏空／淨空單；顯示出來是 0 → 一樣／相等）。"""
    if not fin(v):
        return "這一週算不出金額" if mode == "usd" else "還沒滿 3 年歷史" if mode == "z" and early else ""
    zero = float(tofixed(v, 2 if mode == "z" else 1)) == 0
    if mode == "usd":
        return "多空金額相等" if zero else "淨多單" if v > 0 else "淨空單"
    if mode == "z":
        return "和平常一樣" if zero else "比平常偏多" if v > 0 else "比平常偏空"
    return "多空相等" if zero else "淨多單" if v > 0 else "淨空單"


def fmt_axis(v):
    return f"{round(v, 2) + 0.0:g}"


def tick_text(v, mode):
    return usd_tick(v) if mode == "usd" else fmt_axis(v) + ("" if mode == "z" else "%")


def day(iso):
    if len(iso) == 7:
        iso += "-01"
    return (datetime.date.fromisoformat(iso) - datetime.date(1970, 1, 1)).days


def month_end(m):
    y, mo = int(m[:4]), int(m[5:7])
    nxt = datetime.date(y + (mo == 12), mo % 12 + 1, 1)
    return (nxt - datetime.timedelta(days=1) - datetime.date(1970, 1, 1)).days


def near(a, b, tol=TOL):
    return fin(a) and fin(b) and abs(a - b) <= tol


def overlap(a, b, pad=0.0):
    """兩個字框有沒有重疊（各縮 pad）。"""
    return a["x0"] + pad < b["x1"] - pad and b["x0"] + pad < a["x1"] - pad and a["y0"] + pad < b["y1"] - pad and b["y0"] + pad < a["y1"] - pad


class Data:
    """一種口徑、期間、模式下的期望值（全部由 cot.json 算）。金額模式的債券線＝usd.bond_split 的美債期貨（ust），聯邦基金（ff）另計。"""

    def __init__(self, S, basis, yrs, mode):
        self.S, self.basis, self.yrs, self.mode = S, basis, yrs, mode
        W8 = S["long"]["weekly"] if basis == "long" else S["weekly"]
        self.dates = W8["dates"]
        self.n = len(self.dates)
        self.xs = [day(d) for d in self.dates]
        self.last = self.xs[-1]
        self.i0 = 0
        if yrs != "all":
            frm = self.last - float(yrs) * 365.25
            self.i0 = next(i for i, x in enumerate(self.xs) if x >= frm)
        self.d0 = self.xs[self.i0]
        self.markets = [m["id"] for m in S["markets"]]
        self.name = {m["id"]: m["name"] for m in S["markets"]}        # 市場鈕上的名字
        self.cname = dict(self.name)                                    # 讀數格／說明區的名字
        self.ff = None
        if mode == "usd":
            sp = S["usd"]["bond_split"][basis]
            self.src = dict(W8["usd"], bond=sp["ust"])
            self.ff = sp["ff"]
            self.cname["bond"] = BOND_USD
        else:
            self.src = W8["comp" if mode == "z" else "pos"]
        self.first = {m: next((i for i, v in enumerate(self.src[m]) if fin(v)), -1) for m in self.markets}
        # 期間內的危機／修正段（照段前 4 週的日期排）、聯準會循環、事件
        self.segs = sorted([c for c in S["crisis"] if day(c["trough_rep"]) > self.d0 and day(c["pre_rep"]) < self.last], key=lambda c: day(c["pre_rep"]))
        self.fed = [f for f in S["fed"] if month_end(f["end"]) > self.d0 and day(f["start"]) < self.last]
        self.evs = [e for e in S["events"] if self.d0 <= day(e["date"]) <= self.last]

    def near(self, iso):
        """離這一天最近的那一週（平手取前面那週，同 23-cot.js 的 idxNear）：說明區用。"""
        d = day(iso)
        return min(range(self.n), key=lambda i: (abs(self.xs[i] - d), i))

    def idx(self, iso):
        """十字線用：同上，但不早於期間起點（23-cot.js 的 idxOf）。"""
        return max(self.i0, self.near(iso))

    def lohi(self, ms):
        vs = [v for m in ms for v in self.src[m][self.i0:] if fin(v)]
        return (min(vs + [0]), max(vs + [0])) if vs else (-1, 1)

    def cell(self, m, i):
        """讀數格那一週要有的字：值、兆換算（金額才有）、白話、聯邦基金另計（金額模式的債券才有）。"""
        v = self.src[m][i]
        out = dict(v=val_text(v, self.mode), w=word(v, self.mode, self.first[m] < 0 or i < self.first[m]),
                   big=usd_big(v) if self.mode == "usd" else None, x=None)
        if self.mode == "usd" and m == "bond":
            out["x"] = f"{FF_USD}：{usd_amt(self.ff[i])}{usd_big(self.ff[i])}"
        return out

    def gap(self, m):
        """線開始之前的空白處要寫的那一行（期間一開始就有值、或占比模式：None）。金額的日期取 usd.first，z 取第一個有值的週。"""
        f = self.first[m]
        if f <= self.i0:
            return None
        if self.mode == "usd":
            return f"金額從 {self.S['usd']['first'][self.basis][m][:7]} 起（更早沒有價格資料）"
        if self.mode == "z":
            return f"z 分數要滿 3 年才有（{self.dates[f][:7]} 起）"
        return None


def parse_path(d):
    """'M1,2L3,4M5,6' → [[(1,2),(3,4)], [(5,6)]]"""
    segs = []
    for cmd, x, y in re.findall(r"([ML])(-?[\d.]+),(-?[\d.]+)", d or ""):
        if cmd == "M":
            segs.append([])
        segs[-1].append((float(x), float(y)))
    return segs


def check_snap(f, tag, S, sn, view, mode, basis, yrs, solo="all", events=False, narrow=False, full=True, theme=None, usd_ok=True):
    """一張快照對資料。full＝False 時不逐點比線（只比結構與讀數）。theme 有給時另外比亮色主題債券線加粗。"""
    D = Data(S, basis, yrs, mode)
    e = lambda msg: f.append(f"{tag}：{msg}")     # noqa: E731
    if (sn["view"], sn["mode"], sn["basis"], sn["solo"]) != (view, mode, basis, solo if view == "all" else "all"):
        e(f"狀態 {(sn['view'], sn['mode'], sn['basis'], sn['solo'])}（應 {(view, mode, basis, solo)}）")
        return D
    if sn["i0"] != D.i0 or sn["n"] != D.n:
        e(f"期間起點／週數 {sn['i0']}／{sn['n']}（資料 {D.i0}／{D.n}）")
    want_pressed = sorted([f"view={view}", f"mode={mode}", f"yrs={yrs}", f"basis={basis}"])
    if sn["pressed"] != want_pressed:
        e(f"切換鈕按下的是 {sn['pressed']}（應 {want_pressed}）")
    if sn["ctl"] != ctl(usd_ok):
        e(f"切換鈕的字 {sn['ctl']}（應 {ctl(usd_ok)}：{'金額排第一' if usd_ok else '資料沒有金額時不該有「金額」那顆鈕'}）")
    shown = D.markets if (view == "split" or solo == "all") else [solo]
    svgs = sn["svgs"]
    # 幾張圖、每張幾條線、是哪個市場、顏色
    want_panels = [[m] for m in D.markets] if view == "split" else [shown]
    got_panels = [[p["m"] for p in s["paths"]] for s in svgs]
    drawn = [[m for m in ms if any(fin(v) for v in D.src[m][D.i0:])] for ms in want_panels]      # 期間內完全沒有值的線不畫
    if got_panels != drawn:
        e(f"線 {got_panels}（應 {drawn}：{'一張圖一條線' if view == 'split' else '全部＝4 條、只看一個市場＝1 條'}）")
        return D
    if [s["m"] for s in svgs] != (D.markets if view == "split" else [solo]):
        e(f"圖的 data-m {[s['m'] for s in svgs]}")
    if [p[0] for p in sn["panels"]] != [s["m"] for s in svgs] or any(not p[2] or p[1] != (view == "split") for p in sn["panels"]):
        e(f"小圖的結構不對（分開時每張圖上面要有自己的標題列，綜整時沒有）：{sn['panels']}")
    cols, sws = {}, {}
    for s in svgs:
        for p in s["paths"]:
            if p["stroke"] != COLOR[p["m"]]:
                e(f"{D.name[p['m']]}的線顏色 {p['stroke']}（應 {COLOR[p['m']]}）")
            cols[p["m"]] = p["color"]
            sws[p["m"]] = p["sw"]
            if not (p["c"] and p["c"] >= 2.5):
                e(f"{D.name[p['m']]}的線對背景的對比只有 {p['c']}")
            if not (p["sw"] >= 1.3 and p["op"] >= 0.8):
                e(f"{D.name[p['m']]}的線太細或太淡（線寬 {p['sw']}、不透明度 {p['op']}）")
    if len(set(cols.values())) != len(cols):
        e(f"線的顏色有重複：{cols}")
    if view == "all" and solo != "all" and svgs[0]["paths"] and svgs[0]["paths"][0]["sw"] <= 1.7:
        e(f"只看一個市場時線要加粗（現在 {svgs[0]['paths'][0]['sw']}）")
    # 亮色主題債券線的綠對底色只有 2.8:1：只在這張圖加粗（暗色主題和其他線一樣粗）
    if theme and "bond" in sws and len(sws) > 1:
        other = max(v for m, v in sws.items() if m != "bond")
        if theme == "light" and not (sws["bond"] >= other + 0.35):
            e(f"亮色主題債券線要比其他線粗（債券 {sws['bond']}、其他最粗 {other}）")
        if theme == "dark" and abs(sws["bond"] - other) > 0.01:
            e(f"暗色主題債券線應該和其他線一樣粗（債券 {sws['bond']}、其他 {other}）")
    # Y 範圍：包住畫出來的線、不多留（上下各不超過資料範圍的 10%）。z／占比：每張圖相同；金額＋分開：每張圖是自己那個市場的範圍
    own = view == "split" and mode == "usd"
    rng = [(s["y0"], s["y1"]) for s in svgs]
    if not own and len(set(rng)) != 1:
        e(f"各圖的 Y 範圍不一樣（z／占比要四張共用同一個）：{rng}")
    if own and len(set(rng)) < 2:
        e(f"金額＋分開：每張小圖應該用自己的 Y 範圍，現在都一樣 {rng[:1]}")
    for s, ms in zip(svgs, want_panels):
        lo, hi = D.lohi(ms if own else shown)
        span = (hi - lo) or 1
        if not (s["y0"] <= lo and s["y1"] >= hi and lo - s["y0"] <= 0.1 * span and s["y1"] - hi <= 0.1 * span):
            e(f"{s['m']} 圖的 Y 範圍 {s['y0']:.3f}～{s['y1']:.3f} 沒有貼著資料 {lo}～{hi}（{'、'.join(D.name[m] for m in (ms if own else shown))}）")
    want_ph = PH[(view, narrow)]
    zero_missing = 0
    for k, s in enumerate(svgs):
        st = f"{tag}・{D.name.get(s['m'], '綜整')}圖"
        ee = lambda msg, st=st: f.append(f"{st}：{msg}")     # noqa: E731
        ml, pw, oy, ph, y0, y1 = s["ml"], s["pw"], s["oy"], s["ph"], s["y0"], s["y1"]
        if ph != want_ph:
            ee(f"圖高 {ph}（應 {want_ph}）")
        if (ml, pw) != (svgs[0]["ml"], svgs[0]["pw"]) or s["W"] != svgs[0]["W"]:
            ee("左邊界或寬度和第一張圖不同（週對不齊）")
        if s["d0"] != D.d0 or s["d1"] != D.last:
            ee(f"X 軸頭尾 {s['d0']}～{s['d1']}（資料 {D.d0}～{D.last}）")
        if not (ml > 0 and pw > 0.6 * s["W"] and ml + pw <= s["W"] and oy + ph <= s["H"] and abs(s["bw"] - s["W"]) < 1.5):
            ee(f"圖的座標不合理（繪圖區至少占圖寬六成）：ml {ml}、pw {pw}、W {s['W']}、oy {oy}、ph {ph}、H {s['H']}、畫面寬 {s['bw']}")
        X = lambda d: ml + (d - D.d0) / ((D.last - D.d0) or 1) * pw     # noqa: E731
        Y = lambda v: oy + (1 - (v - y0) / ((y1 - y0) or 1)) * ph     # noqa: E731
        # 線：逐點（中途算不出來的週要斷開）
        if full:
            for p in s["paths"]:
                vals = D.src[p["m"]]
                want, run = [], None
                for i in range(D.i0, D.n):
                    if fin(vals[i]):
                        if run is None:
                            run = []
                            want.append(run)
                        run.append((X(D.xs[i]), Y(vals[i])))
                    else:
                        run = None
                got = parse_path(p["d"])
                if [len(r) for r in got] != [len(r) for r in want]:
                    ee(f"{D.name[p['m']]}的線 {sum(len(r) for r in got)} 點分 {len(got)} 段（資料 {sum(len(r) for r in want)} 點 {len(want)} 段；沒有值的週要斷開）")
                    continue
                bad = [(a, b) for rg, rw in zip(got, want) for a, b in zip(rg, rw) if not (near(a[0], b[0]) and near(a[1], b[1]))]
                if bad:
                    ee(f"{D.name[p['m']]}的線有 {len(bad)} 點的位置和資料對不上（例：畫在 {bad[0][0]}，應 ({bad[0][1][0]:.2f}, {bad[0][1][1]:.2f})）")
        # 刻度、格線、0 線
        tv = [t["v"] for t in s["ticks"]]
        if not (2 <= len(tv) <= (5 if view == "split" else 8)) or 0 not in tv or any(not (y0 <= v <= y1) for v in tv):
            ee(f"刻度 {tv}（小圖 2～5 個、大圖 2～8 個，要有 0，都在 Y 範圍內）")
        if len(tv) > 2 and len({round(b - a, 6) for a, b in zip(tv, tv[1:])}) != 1:
            ee(f"刻度不等距：{tv}")
        for t in s["ticks"]:
            if t["t"] != tick_text(t["v"], mode):
                ee(f"刻度 {t['v']} 寫成「{t['t']}」（應「{tick_text(t['v'], mode)}」：{'金額加千分位、不帶單位、不用 k 或科學記號' if mode == 'usd' else 'z 分數不加單位' if mode == 'z' else '占比要加 %'}）")
            if mode == "usd" and not re.fullmatch(r"−?\d{1,3}(,\d{3})*(\.\d)?", t["t"]):
                ee(f"金額刻度「{t['t']}」不是千分位數字")
            if t["r"]["x0"] < -0.5:
                ee(f"刻度「{t['t']}」被圖的左邊裁掉（x0 {t['r']['x0']:.1f}）")
        gv = sorted(g["v"] for g in s["grid"])
        if gv != sorted(tv):
            ee(f"格線 {gv} 和刻度 {sorted(tv)} 不一致")
        for g in s["grid"]:
            if not (near(g["y"], Y(g["v"])) and near(g["x1"], ml) and near(g["x2"], ml + pw)):
                ee(f"刻度 {g['v']} 的格線畫在 y={g['y']}（應 {Y(g['v']):.2f}）")
        zs = [g for g in s["grid"] if g["zero"]]
        others = [g["sw"] for g in s["grid"] if not g["zero"]]
        if len(zs) != 1 or zs[0]["v"] != 0 or (others and zs[0]["sw"] <= max(others)):
            ee(f"0 那條線要只有一條、比其他格線粗：{zs}／其他 {others[:3]}")
        # 「0＝…」：寫在線上就不能壓到線；放不下的那張圖不寫（改寫在圖例，下面查）
        if s["zeroT"] not in ([ZERO[mode]], []):
            ee(f"0 線的標籤 {s['zeroT']}（應「{ZERO[mode]}」）")
        zero_missing += not s["zeroT"]
        for z in s["zero"]:
            if z["hit"]:
                ee(f"「{z['t']}」壓在線上（字框裡有 {z['hit']} 個線上的點）")
            if not (z["r"]["x0"] >= ml and z["r"]["x1"] <= ml + pw and z["r"]["y0"] >= oy - 2 and z["r"]["y1"] <= oy + ph + 2):
                ee(f"「{z['t']}」超出繪圖區：{z['r']}")
            if zs and not (abs((z["r"]["y0"] + z["r"]["y1"]) / 2 - zs[0]["y"]) <= 22):
                ee(f"「{z['t']}」離 0 那條線太遠（字在 y≈{(z['r']['y0'] + z['r']['y1']) / 2:.0f}、線在 {zs[0]['y']:.0f}）")
        if s["orphan"]:
            ee("圖裡還有「事件」「段」這種孤立的小字")
        # 縱軸名稱：隨模式換、每張圖一個、在圖內（沒被裁掉）、在刻度數字左邊（不壓刻度、不進繪圖區）、對著這張圖的中間
        want_y = (YSHORT if view == "split" else YNAME)[mode]
        if [y["t"] for y in s["yname"]] != [want_y]:
            ee(f"縱軸名稱 {[y['t'] for y in s['yname']]}（應「{want_y}」）")
        else:
            yr = s["yname"][0]["r"]
            if not (yr["x0"] >= -0.5 and yr["y0"] >= oy - 1 and yr["y1"] <= oy + ph + 1 and yr["w"] >= 6 and yr["h"] >= 20):
                ee(f"縱軸名稱「{want_y}」被裁掉或超出這張圖的高度（字框 {yr}、圖 {oy}～{oy + ph}）")
            if yr["h"] <= yr["w"]:
                ee(f"縱軸名稱應該是直的（轉 90 度）：字框 {yr}")
            if abs((yr["y0"] + yr["y1"]) / 2 - (oy + ph / 2)) > 3:
                ee(f"縱軸名稱沒有對著圖的中間：字框 {yr}")
            hit = [t["t"] for t in s["ticks"] if overlap(yr, t["r"])]
            if hit or yr["x1"] > ml - 4:
                ee(f"縱軸名稱壓到刻度數字或繪圖區：壓到 {hit}、字框右緣 {yr['x1']:.1f}（繪圖區從 {ml} 開始）")
        # 灰色直帶
        want_ids = [c["id"] for c in D.segs]
        if [b["id"] for b in s["bands"]] != want_ids:
            ee(f"直帶 {len(s['bands'])} 條 {[b['id'] for b in s['bands']]}（期間內的段：{want_ids}）")
        else:
            for b, c in zip(s["bands"], D.segs):
                a, z = max(X(day(c["pre_rep"])), ml), min(X(day(c["trough_rep"])), ml + pw)
                ok = near(b["x"], a) and near(b["x"] + b["w"], z) if z - a >= BMIN else (near(b["w"], BMIN) and abs(b["x"] - a) <= BMIN + TOL)
                if not ok or not near(b["y"], oy) or not near(b["h"], ph):
                    ee(f"直帶 {c['name']} 畫在 x={b['x']:.2f}～{b['x'] + b['w']:.2f}（段前 4 週 {c['pre_rep']}＝{a:.2f}、低點 {c['trough_rep']}＝{z:.2f}）")
        # 編號與事件：只在最上面那張圖
        if k == 0:
            if [m["id"] for m in s["marks"]] != want_ids or [m["t"] for m in s["marks"]] != [str(i + 1) for i in range(len(want_ids))] or [m["k"] for m in s["marks"]] != [m["t"] for m in s["marks"]]:
                ee(f"編號 {[(m['t'], m['id']) for m in s['marks']]}（應照時間 1…{len(want_ids)}：{want_ids}）")
            elif len(s["bands"]) == len(s["marks"]):
                for m, b in zip(s["marks"], s["bands"]):
                    if not near(m["x"], b["x"] + b["w"] / 2) or m["role"] != "button" or m["tab"] != "0":
                        ee(f"編號 {m['t']} 不在直帶正上方或不能用鍵盤點：{m}")
            want_ev = [f"{x['date']}|{x['name']}" for x in D.evs] if events else []
            if [x["id"] for x in s["evs"]] != want_ev:
                ee(f"事件圓點 {len(s['evs'])} 顆（{'開著，期間內事件 ' + str(len(D.evs)) + ' 個' if events else '預設不畫，應 0 顆'}）")
            else:
                for x, ev in zip(s["evs"], D.evs):
                    if not near(x["x"], X(day(ev["date"]))):
                        ee(f"事件 {ev['name']} 的圓點 x={x['x']}（應 {X(day(ev['date'])):.2f}）")
        elif s["marks"] or s["evs"]:
            ee("編號／事件圓點只該在最上面那張圖")
        # 聯準會色帶、年份、橫軸名稱：只在最下面那張圖
        if k == len(svgs) - 1:
            if [x["dir"] for x in s["fed"]] != [x["dir"] for x in D.fed]:
                ee(f"聯準會色帶 {[x['dir'] for x in s['fed']]}（期間內的循環 {[x['dir'] for x in D.fed]}）")
            else:
                for x, fd in zip(s["fed"], D.fed):
                    a, z = max(X(day(fd["start"])), ml), min(X(month_end(fd["end"])), ml + pw)
                    if not (near(x["x"], a) and near(x["w"], max(FMIN, z - a))):
                        ee(f"聯準會 {fd['start']}～{fd['end']} 的色帶 x={x['x']:.2f} 寬 {x['w']:.2f}（應 {a:.2f}、{max(FMIN, z - a):.2f}）")
            if s["fedT"] != ["聯準會"]:
                ee(f"色帶左邊的標籤 {s['fedT']}（應「聯準會」）")
            yrs_ = s["years"]
            if len(yrs_) < 2 or any(not near(x, X(day(f"{y}-01-01"))) for y, x in yrs_) or any(not (D.d0 <= day(f"{y}-01-01") <= D.last) for y, x in yrs_):
                ee(f"年份刻度不在那一年 1 月 1 日的位置：{yrs_[:4]}")
            # 橫軸名稱：「時間（年）」在年份刻度正下方置中、在圖內、不壓年份
            if [x["t"] for x in s["xname"]] != [XNAME]:
                ee(f"橫軸名稱 {[x['t'] for x in s['xname']]}（應「{XNAME}」，在最下面那張圖）")
            else:
                xr = s["xname"][0]["r"]
                yb = max((r["y1"] for r in s["yearR"]), default=0)
                if not (xr["y1"] <= s["H"] + 0.5 and xr["x0"] >= ml and xr["x1"] <= ml + pw and xr["y0"] >= oy + ph):
                    ee(f"橫軸名稱被裁掉或不在圖的下方：字框 {xr}（圖高 {s['H']}、繪圖區到 {oy + ph}）")
                if abs((xr["x0"] + xr["x1"]) / 2 - (ml + pw / 2)) > 2:
                    ee(f"橫軸名稱沒有置中：字框中心 {(xr['x0'] + xr['x1']) / 2:.1f}（繪圖區中心 {ml + pw / 2:.1f}）")
                if any(overlap(xr, r, 1.5) for r in s["yearR"]) or (xr["y0"] + xr["y1"]) / 2 <= yb - 3:
                    ee(f"橫軸名稱壓到年份刻度（應在年份正下方）：字框 {xr}、年份底 {yb:.1f}")
        elif s["fed"] or s["fedT"] or s["years"] or s["xname"]:
            ee("聯準會色帶、年份與橫軸名稱只該在最下面那張圖")
        if s["cross"]["vis"] != "hidden" or any(d["vis"] != "hidden" for d in s["cross"]["dots"]):
            ee("沒有滑過時不該有十字線")
        # 綜整圖的方向字：「↑ …」在 0 線上面、「↓ …」在 0 線下面（靠 0 線太近的那一個可以不畫）；小圖的標題列已經寫了「往上＝…」
        zy = zs[0]["y"] if zs else None
        if view == "all" and zy is not None:
            up = [d for d in s["dirs"] if d["d"] == "up"]
            dn = [d for d in s["dirs"] if d["d"] == "down"]
            if len(up) + len(dn) != len(s["dirs"]) or len(up) > 1 or len(dn) > 1 or (not up and not dn):
                ee(f"綜整圖上的方向字 {[d['t'] for d in s['dirs']]}（應最多各一個「↑ …」「↓ …」，至少一個）")
            if (not up and zy - oy > 60) or (not dn and oy + ph - zy > 60):
                ee(f"綜整圖少了方向字（↑ {len(up)} 個、↓ {len(dn)} 個；0 線在 {zy:.0f}，圖 {oy}～{oy + ph}）")
            for d in up:
                if d["t"] != ARROW[mode][0] or not (d["y"] < zy and d["r"]["y1"] <= zy + 1):
                    ee(f"「{d['t']}」應是「{ARROW[mode][0]}」而且在 0 線（y={zy:.0f}）上面：y={d['y']}")
            for d in dn:
                if d["t"] != ARROW[mode][1] or not (d["y"] > zy and d["r"]["y0"] >= zy - 1):
                    ee(f"「{d['t']}」應是「{ARROW[mode][1]}」而且在 0 線（y={zy:.0f}）下面：y={d['y']}")
        elif view == "split" and s["dirs"]:
            ee("分開看的小圖不該有「↑／↓」方向字（標題列已經寫了）")
    # 橫軸名稱整張卡恰好一個
    if sn["xnames"] != 1:
        e(f"橫軸名稱「{XNAME}」應恰好一個（現在 {sn['xnames']} 個）")
    # 「0＝…」沒有寫在圖上的（壓到線）→ 圖例要寫「粗橫線：0＝…」；都寫在圖上就不重複
    want_lz = f"粗橫線：{ZERO[mode]}" if zero_missing else None
    if sn["legendZero"] != want_lz:
        e(f"圖例的 0 線說明 {sn['legendZero']!r}（應 {want_lz!r}：{zero_missing} 張圖的「0＝…」沒有寫在圖上）")
    if mode == "z" and yrs == "all" and basis == "tff" and not narrow and zero_missing:
        e("桌機的 z 分數圖左邊有三年空白，「0＝平常」應該寫在圖上（現在沒有）")
    # 線開始之前的空白：一行小字（日期對資料）。綜整四條線：四條一樣寫在圖上方一次，不一樣寫在各自的讀數格；一張圖一條線：寫在圖上的空白處，放不下才寫在讀數格
    gaps = {m: D.gap(m) for m in shown}
    svg_gap = {g["m"]: (g, s) for s in svgs for g in s["gaps"]}
    cell_gap = {c["m"]: c["gap"] for c in sn["cells"] if c.get("gap")}
    multi = view == "all" and solo == "all"
    same = multi and all(gaps.values()) and len(set(gaps.values())) == 1
    if (sn["gapAll"] or None) != (gaps[shown[0]] if same else None):
        e(f"圖上方的空白說明 {sn['gapAll']!r}（應 {gaps[shown[0]] if same else None!r}）")
    for m in shown:
        where = [w for w, has in (("圖上", m in svg_gap), ("讀數格", m in cell_gap)) if has]
        if not gaps[m] or same:
            if where:
                e(f"{D.name[m]}不該有空白處的小字（{where}）")
            continue
        got = svg_gap[m][0]["t"] if m in svg_gap else cell_gap.get(m)
        if len(where) != 1 or got != gaps[m] or (multi and where != ["讀數格"]):
            e(f"{D.name[m]}的線從 {D.dates[D.first[m]]} 才開始，空白處的小字 {got!r} 在 {where}（應「{gaps[m]}」，{'寫在讀數格' if multi else '圖上或讀數格擇一'}）")
        if m in svg_gap:
            g, s = svg_gap[m]
            x1 = s["ml"] + (D.xs[D.first[m]] - D.d0) / ((D.last - D.d0) or 1) * s["pw"]
            if not (g["r"]["x0"] >= s["ml"] and g["r"]["x1"] <= x1 + 1 and g["r"]["y0"] >= s["oy"] - 1 and g["r"]["y1"] <= s["oy"] + s["ph"] + 1):
                e(f"{D.name[m]}空白處的小字超出空白（字框 {g['r']}；線從 x={x1:.1f} 開始）")
            if any(overlap(g["r"], z["r"], 1) for z in s["zero"]) or any(overlap(g["r"], d["r"], 1) for d in s["dirs"]):
                e(f"{D.name[m]}空白處的小字和「0＝…」或方向字疊在一起")
        elif not multi and not narrow and (D.xs[D.first[m]] - D.d0) / ((D.last - D.d0) or 1) * svgs[0]["pw"] >= 300:
            e(f"{D.name[m]}的空白有 {(D.xs[D.first[m]] - D.d0) / ((D.last - D.d0) or 1) * svgs[0]['pw']:.0f}px 寬，小字應該寫在圖上的空白處（現在在讀數格）")
    # 讀數（標題列）：最新一週
    check_cells(f, tag, D, sn["cells"], sn.get("when"), view, shown, None)
    # 圖上方的說明、開關、圖例
    ax = sn["axis"] or ""
    if AXIS_UNIT[mode] not in ax or "0＝" not in ax or "縱軸" not in ax:
        e(f"圖上方沒有寫清楚縱軸單位與 0 的意思：{sn['axis']!r}")
    if view == "split" and (("每張圖的刻度不同" in ax) != own or ("同一個刻度" in ax) == own):
        e(f"分開看時圖上方要寫明刻度是不是共用（金額：每張圖的刻度不同；z／占比：同一個刻度）：{ax!r}")
    big_hint = mode == "usd" and view == "all" and solo == "all"
    if bool(sn["axisX"]) != big_hint or (big_hint and not all(x in sn["axisX"] for x in ("債券", "比其他市場大很多", "貼近 0", "市場鈕", "單獨放大"))):
        e(f"「債券期貨金額比其他市場大很多…點市場鈕單獨放大看」那句只在金額＋綜整＋全部時出現：{sn['axisX']!r}")
    # 圖正下方常駐的一行灰字：金額模式才有；不是橘色限制框（不落入 89-limfold.js 的選擇器、不在任何點開處裡）
    nt = sn["note"]
    if mode != "usd":
        if nt or sn["notes"]:
            e(f"常駐灰字只該在金額模式出現：{nt and nt['t'][:30]!r}")
    elif not nt or sn["notes"] != 1:
        e(f"金額模式圖下方應有一行常駐灰字（現在 {sn['notes']} 個）")
    else:
        miss = [x for x in ("金額＝", "淨口數", "合約規模", "價格", "名目", "不是保證金", "流進流出", "面額", "自己和自己") if x not in nt["t"]]
        if miss or not nt["vis"] or nt["inDetails"] or nt["lim"] or not nt["afterStack"] or not (nt["c"] and nt["c"] >= 4.5) or nt["right"] > sn["iw"] + 1:
            e(f"常駐灰字不對：少了 {miss}、看得到 {nt['vis']}、在點開處裡 {nt['inDetails']}、落入限制框選擇器 {nt['lim']}、緊接在圖下方 {nt['afterStack']}、對比 {nt['c']}")
    nseg = len(D.segs)
    cap = sn["cap"] or ""
    if not ((f"1～{nseg}＝危機／修正段" in cap if nseg > 1 else "危機／修正段" in cap) and ("點" in cap or not nseg)):
        e(f"直帶編號那一行的說明不對：{cap!r}（期間內 {nseg} 段）")
    if ("事件" in cap.replace("危機／修正段", "")) != bool(events):
        e(f"事件圓點的說明只在開著的時候出現：{cap!r}")
    if sn["evBtn"] != [f"顯示重大事件（{len(D.evs)} 個）", "true" if events else "false"]:
        e(f"事件開關 {sn['evBtn']}（應「顯示重大事件（{len(D.evs)} 個）」、{'開' if events else '關'}）")
    lg = "".join(sn["legend"])
    if not (len(sn["legend"]) <= 4 + bool(zero_missing) and "危機／修正段（段前 4 週 → 低點）" in lg and "聯準會" in lg and "升息" in lg and "降息" in lg) or any(D.name[m] in lg for m in D.markets):
        e(f"圖例應只剩灰色直帶與聯準會（外加放不進圖上的 0 線說明）：{sn['legend']}")
    if view == "all":
        want_btns = [["all", "全部", "true" if solo == "all" else "false", ""]] + [[m, D.name[m], "true" if solo == m else "false", COLOR[m]] for m in D.markets]
        if sn["soloBtns"] != want_btns:
            e(f"市場鈕 {sn['soloBtns']}（應 {want_btns}）")
    elif sn["soloBtns"]:
        e("分開看的時候不該有「只看一個市場」的鈕")
    if sn["over"] or sn["sw"] > sn["cw"] + 1:
        e(f"有東西超出視窗右邊：{sn['over']}（頁寬 {sn['sw']}／{sn['cw']}）")
    if not (sn["minText"] >= 4.5):
        e(f"圖上的字對比只有 {sn['minText']:.2f}（要 ≥ 4.5）")
    return D


def check_cells(f, tag, D, cells, when, view, shown, iso):
    """標題列／讀數：iso＝None 是最新一週，否則是十字線停的那一週。"""
    i = D.n - 1 if iso is None else D.idx(iso)
    label = f"最新一週 {D.dates[i]}" if iso is None else f"{D.dates[i]} 那週"
    if [c["m"] for c in cells] != shown:
        f.append(f"{tag}：讀數的市場 {[c['m'] for c in cells]}（應 {shown}）")
        return
    if view == "all" and when != label:
        f.append(f"{tag}：圖上方的日期「{when}」（應「{label}」）")
    for c in cells:
        want = dict(D.cell(c["m"], i), nm=D.cname[c["m"]], up=UP[c["m"]], d=label if view == "split" else None, sw=COLOR[c["m"]], inPanel=view == "split", vis=True)
        got = {k: c[k] for k in want}
        if got != want:
            diff = {k: (got[k], want[k]) for k in want if got[k] != want[k]}
            f.append(f"{tag}：{D.name[c['m']]}的讀數不對（資料 {D.dates[i]}＝{D.src[c['m']][i]}"
                     + (f"、聯邦基金 {D.ff[i]}" if D.ff and c["m"] == "bond" else "") + f"）：{ {k: f'現在 {a!r}，應 {b!r}' for k, (a, b) in diff.items()} }")


def check_hover(f, tag, D, hv, view, shown, svgs):
    """十字線停在 hv['date'] 那一週：讀數換成那一週、每張圖同一個 x 一條直線、每條線上一個點在那一週的值（各圖用自己的 Y 範圍）。"""
    check_cells(f, tag, D, hv["cells"], hv.get("when"), view, shown, hv["date"])
    i = D.idx(hv["date"])
    panels = [[m] for m in D.markets] if view == "split" else [shown]
    if len(hv["cross"]) != len(svgs):
        f.append(f"{tag}：十字線 {len(hv['cross'])} 條（圖 {len(svgs)} 張）")
        return
    for s, c, ms in zip(svgs, hv["cross"], panels):
        x = s["ml"] + (D.xs[i] - D.d0) / ((D.last - D.d0) or 1) * s["pw"]
        if c["vis"] != "visible" or not near(c["x"], x, 0.02):
            f.append(f"{tag}：{s['m']} 圖的十字線 {c['vis']} x={c['x']}（{D.dates[i]} 應在 {x:.2f}）")
        drawn = [m for m in ms if any(fin(v) for v in D.src[m][D.i0:])]
        if len(c["dots"]) != len(drawn):
            f.append(f"{tag}：{s['m']} 圖線上的點 {len(c['dots'])} 個（線 {len(drawn)} 條）")
            continue
        for d, m in zip(c["dots"], drawn):
            v = D.src[m][i]
            if not fin(v):
                if d["vis"] != "hidden":
                    f.append(f"{tag}：{D.name[m]}在 {D.dates[i]} 沒有值，線上不該有點")
                continue
            y = s["oy"] + (1 - (v - s["y0"]) / ((s["y1"] - s["y0"]) or 1)) * s["ph"]
            if d["vis"] != "visible" or not near(d["cx"], x, 0.02) or not near(d["cy"], y, 0.02):
                f.append(f"{tag}：{D.name[m]}線上的點在 ({d['cx']}, {d['cy']})（{D.dates[i]}＝{v} 應在 ({x:.2f}, {y:.2f})）")


def check_latest(f, tag, D, st, view, shown):
    """移開之後：讀數回到最新一週、十字線收起來。"""
    check_cells(f, tag, D, st["cells"], st.get("when"), view, shown, None)
    if any(c["vis"] != "hidden" or any(d["vis"] != "hidden" for d in c["dots"]) for c in st["cross"]):
        f.append(f"{tag}：十字線沒有收起來")


def info_want(D, c):
    """點一段之後說明區要有的字（23-cot.js showInfo）：段前 4 週的日期、段名、分類與起訖、S&P 高低點那句、說明、那一週四個市場的數字
    （金額模式顯示金額；債券用美債期貨，另附聯邦基金）。"""
    i = D.near(c["pre_rep"])
    grp = "危機" if c.get("group") == "crisis" else "修正" if c.get("group") == "correction" else "危機段"
    unit = "" if D.mode == "z" else " 個百分點"
    out = [c["pre_rep"], "危機段", c["name"], f"{grp}・段前 4 週 {c['pre_rep']} → 低點 {c['trough_rep']}", f"{D.dates[i]} 那週"]
    out += [x for x in (c.get("title_dates"), c.get("text")) if x]
    if D.mode == "usd":
        out += [D.cname[m] + usd_amt(D.src[m][i]) for m in D.markets] + [FF_USD + usd_amt(D.ff[i])]
    else:
        out += [D.name[m] + (fsigned(D.src[m][i], 2 if D.mode == "z" else 1) + unit if fin(D.src[m][i]) else "—") for m in D.markets]
    return out


def check_sel(f, tag, D, sl, c, n_svgs):
    miss = [x for x in info_want(D, c) if x not in (sl["info"] or "")]
    if miss or not sl["hasM"]:
        f.append(f"{tag}：點「{c['name']}」後說明區少了 {miss[:3]}（現在：{(sl['info'] or '')[:80]!r}）")
    if D.mode != "usd" and ("億美元" in (sl["info"] or "") or FF_USD in (sl["info"] or "")):
        f.append(f"{tag}：不是金額模式，說明區不該出現金額")
    if sl["bandsOn"] != [[c["id"]]] * n_svgs:
        f.append(f"{tag}：選到的直帶 {sl['bandsOn']}（應每張圖都只有 {c['id']} 換成強調色）")
    if sl["marksOn"] != [c["id"]] or sl["evsOn"]:
        f.append(f"{tag}：按下的編號 {sl['marksOn']}／事件 {sl['evsOn']}（應只有 {c['id']}）")


def config(S, persist=False):
    """給探針的設定：要停十字線的週（z：第一週在 z 分數開始之前；金額：一週算不出金額、一週美債期貨滿 1 萬億）、要點的編號與直帶、要點的事件。"""
    T, L = S["weekly"]["dates"], S["long"]["weekly"]["dates"]
    D = Data(S, "tff", "all", "z")
    zf = max(D.first.values())
    out = dict(persist=persist, markets=D.markets, hovTff=[T[max(1, zf - 20)], T[len(T) // 2 + 3], T[-9]], hovLong=[L[40], L[len(L) * 2 // 3]],
               markK=3, markK2=len(D.segs), keyK=[2, len(D.segs) - 1], bandId=D.segs[5]["id"], evIdx=len(D.evs) // 2, limSel=lim_sel(), fmtVals=FMT_VALS)
    if S.get("usd"):
        U = Data(S, "tff", "all", "usd")
        nul = next((i for i in range(U.first["fx"] + 1, U.n) if not fin(U.src["fx"][i])), 5)                  # 中途算不出金額的一週（2008-08-19）
        big = next((i for i in range(U.n - 10, 0, -1) if fin(U.src["bond"][i]) and abs(U.src["bond"][i]) >= 10000), U.n // 2)     # 美債期貨滿 1 萬億的一週
        out.update(hovUsd=[T[nul], T[big], T[-9]])
    else:
        out.update(hovUsd=out["hovTff"])
    return out


FMT_VALS = [0, 0.04, -0.04, 0.05, -1057.5, 345.0, 9999.94, 9999.96, 10000, -13142.9, -36080.1, None]
# 規格 W 寫死的例子（不是後端的句子）：值、兆換算、白話
FMT_SPEC = {0: ["0.0 億美元", "", "多空金額相等"], -1057.5: ["−1,057.5 億美元", "", "淨空單"], 345.0: ["+345.0 億美元", "", "淨多單"],
            -13142.9: ["−13,142.9 億美元", "（約 1.31 兆美元）", "淨空單"], None: ["—", "", "這一週算不出金額"]}


def check_fmt(f, R):
    """金額的格式化：千分位、小數 1 位、顯示出來是 0 的不帶正負號、滿 1 萬億加兆、白話只看正負號。"""
    got = R.get("fmt")
    if not got:
        f.append("探針拿不到頁面上的金額格式化函式（cotValText／cotUsdBig／cotWord 改名了？）")
        return
    for v, g in zip(FMT_VALS, got):
        want = [val_text(v, "usd"), usd_big(v), word(v, "usd", False)]
        if g != want or (v in FMT_SPEC and g != FMT_SPEC[v]):
            f.append(f"金額 {v} 的讀數寫成 {g}（應 {FMT_SPEC.get(v, want)}）")


def check_how_usd(f, S, H):
    """「這張圖怎麼讀」的金額段：規則、限制、債券拆兩條的說明、來源逐句等於資料；27 個標的的表逐列等於資料；手機上整頁不橫捲。"""
    U, hu = S["usd"], H.get("usd") or {}
    if not hu.get("has"):
        f.append("「這張圖怎麼讀」沒有「金額怎麼算」那一段")
        return
    if not any("金額怎麼算" in (x or "") for x in hu["heads"]):
        f.append(f"「這張圖怎麼讀」少了「金額怎麼算」小標：{hu['heads']}")
    for label, got, want in (("usd.rules", hu["rules"], U["rules"]), ("usd.caveats", hu["caveats"], U["caveats"])):
        if got != want:
            bad = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
            f.append(f"「這張圖怎麼讀」的 {label} 和資料不是逐句相同：頁面 {len(got)} 句、資料 {len(want)} 句，第 {bad + 1} 句起不同"
                     f"（頁面 {(got[bad] if bad < len(got) else '')[:30]!r}／資料 {(want[bad] if bad < len(want) else '')[:30]!r}）")
    if hu["split"] != U["bond_split"]["note"]:
        f.append(f"「這張圖怎麼讀」的債券拆兩條說明不是 usd.bond_split.note 原文：{(hu['split'] or '')[:40]!r}")
    if hu["src"] != U["sources"]:
        f.append(f"「這張圖怎麼讀」的來源不是 usd.sources 原文：{(hu['src'] or '')[:40]!r}")
    mk = {m["id"]: m["name"] for m in S["markets"]}
    want_rows = [[x["name"], mk[x["m"]], x["size_text"], x["price_text"]] for x in U["sizes"]]
    if hu["rows"] != want_rows or hu["rowsShown"] != len(want_rows) or len(hu["th"]) != 4:
        bad = next((i for i, (a, b) in enumerate(zip(hu["rows"], want_rows)) if a != b), min(len(hu["rows"]), len(want_rows)))
        f.append(f"「一口是多少、用哪個價格」的表 {len(hu['rows'])} 列（看得到 {hu['rowsShown']}）、{len(hu['th'])} 欄（資料 {len(want_rows)} 個標的、應 4 欄：標的／市場／一口／價格），第 {bad + 1} 列起不同："
                 f"{hu['rows'][bad] if bad < len(hu['rows']) else None}")
    if hu["sw"] > hu["cw"] + 1 or (hu["wrapRight"] or 0) > hu["iw"] + 1 or hu["wrapOx"] not in ("auto", "scroll"):
        f.append(f"點開「這張圖怎麼讀」後整頁橫捲了（頁寬 {hu['sw']}／{hu['cw']}），或表格外框超出視窗（右緣 {hu['wrapRight']}、overflow-x {hu['wrapOx']}）")
    if hu["lim"]:
        f.append("「這張圖怎麼讀」裡有會被 89-limfold.js 收合的橘色框")
    miss = [x[:24] for x in list(U["rules"]) + list(U["caveats"]) + [U["bond_split"]["note"], U["sources"]] if x not in H["text"]]
    if miss:
        f.append(f"「這張圖怎麼讀」少了金額說明的原文：{miss[:4]}")


def check_all(res, S, width, theme=None):
    """第一次載入（localStorage 是空的）整套操作的比對。回傳失敗清單。"""
    R = res.get("cotY") or {}
    f = []
    narrow = width < 560
    if not R.get("ok"):         # 操作到一半就找不到要點的東西：除了說在哪裡停下，預設那張快照照樣比（通常就是原因）
        f.append("合成線探針沒有跑完：" + " ".join(str(R.get("err")).split())[:200])
        if R.get("init"):
            check_snap(f, "預設（綜整・金額・全部）", S, R["init"], "all", "usd", "tff", "all", narrow=narrow, theme=theme)
        return f
    C = config(S)
    mk = C["markets"]
    kw = dict(narrow=narrow, theme=theme)
    # 卡片：短副標；原本的定義收進預設關閉的「這張圖怎麼讀」，一個字不少
    if not (R["sub"] and len(R["sub"]) <= 40 and "往上" in R["sub"] and "灰色直帶" in R["sub"]) or R["note"]:
        f.append(f"卡片副標要一句短的（≤ 40 字，講往上＝什麼、灰色直帶＝什麼），原本的註記收進點開處：副標 {R['sub']!r}、註記 {R['note']!r}")
    H = R["how"]
    old_note = (f"z 分數要有 3 年歷史才算，所以對沖基金口徑 {S['z_first']} 才開始、大型投機客口徑 {S['long']['z_first']} 才開始；"
                "各標的加入的時間不同（Ultra Bond 2010 起），平均的組成會變。")
    keep = [OLD_SUB, old_note, OV_HEAD] + [f"{m['name']}：{m['dir']}" for m in S["markets"]] + list(S["overlap"]["text"])
    if not H.get("exists") or H.get("open0") or H.get("summary") != "這張圖怎麼讀" or H.get("inFold") or H.get("shown0") or not H.get("shown1"):
        f.append(f"「這張圖怎麼讀」要是預設關閉、點開看得到的點開處：{ {k: v for k, v in H.items() if k not in ('text', 'usd')} }")
    else:
        miss = [x for x in keep if x not in H["text"]]
        if miss:
            f.append(f"「這張圖怎麼讀」少了原本的字：{[x[:24] for x in miss]}")
        check_how_usd(f, S, H)
    gone = [x[:20] for x in keep + list(S["usd"]["rules"]) + list(S["usd"]["caveats"]) if x in (R.get("outside") or "")]
    if gone:
        f.append(f"定義與金額的規則、限制應該收進點開處，卻常駐在卡片上：{gone[:4]}")
    # 預設：綜整・金額・對沖基金口徑・全期・全部・事件關
    D = check_snap(f, "預設（綜整・金額・全部）", S, R["init"], "all", "usd", "tff", "all", **kw)
    s0 = R["init"]["svgs"]
    if R["init"]["info"] != HINT:
        f.append(f"還沒點任何東西時說明區應是提示：{R['init']['info']!r}")
    if "gfd:cot:mode" in R["init"]["store"]:
        f.append("不該再寫舊的 gfd:cot:mode")
    check_fmt(f, R)
    for hv in R["hov0"]:
        check_hover(f, f"綜整金額十字線 {hv['date']}", D, hv, "all", mk, s0)
    # 這三週真的涵蓋到：一週外匯算不出金額、一週美債期貨滿 1 萬億、每一週都有聯邦基金另計
    i_n, i_b = D.idx(C["hovUsd"][0]), D.idx(C["hovUsd"][1])
    if R["hov0"] and R["hov0"][0]["cells"]:
        c0 = {c["m"]: c for c in R["hov0"][0]["cells"]}
        if not fin(D.src["fx"][i_n]) and (c0["fx"]["v"], c0["fx"]["w"]) != ("—", "這一週算不出金額"):
            f.append(f"{D.dates[i_n]} 外匯算不出金額，讀數應寫「—　這一週算不出金額」：{(c0['fx']['v'], c0['fx']['w'])}")
        c1 = {c["m"]: c for c in R["hov0"][1]["cells"]}
        if fin(D.src["bond"][i_b]) and abs(D.src["bond"][i_b]) >= 10000 and not re.fullmatch(r"（約 \d+\.\d\d 兆美元）", c1["bond"]["big"] or ""):
            f.append(f"{D.dates[i_b]} 美債期貨 {D.src['bond'][i_b]} 億美元滿 1 萬億，後面應加「（約 … 兆美元）」：{c1['bond']['big']!r}")
        if not all((c["x"] or "").startswith(FF_USD + "：") for c in (c0["bond"], c1["bond"])):
            f.append(f"金額模式債券那一格要附「{FF_USD}：…」：{c0['bond']['x']!r}")
    check_latest(f, "綜整移開之後", D, R["leave0"], "all", mk)
    check_latest(f, "觸控滑過（不該動）", D, R["touchMove"], "all", mk)
    if s0:      # 點到的 x（整數像素）換回日期，十字線要停在離它最近的那一週；而且就在想點的那一週附近（一個像素以內）
        dd = D.d0 + (R["touchClick"]["px"] - s0[0]["ml"]) / s0[0]["pw"] * (D.last - D.d0)
        ci = min(range(D.n), key=lambda i: (abs(D.xs[i] - dd), i))
        if abs(D.xs[ci] - day(C["hovTff"][1])) > (D.last - D.d0) / s0[0]["pw"] * 1.5 + 7:
            f.append(f"觸控點一下：點到的位置換算成 {D.dates[ci]}，離想點的 {C['hovTff'][1]} 太遠")
        check_hover(f, "觸控點一下", D, dict(R["touchClick"], date=D.dates[ci]), "all", mk, s0)
    check_latest(f, "觸控後焦點離開", D, R["touchBlur"], "all", mk)
    n = D.n
    want_k = [["ArrowLeft", n - 2], ["PageUp", n - 15], ["Home", 0], ["ArrowRight", 1], ["End", n - 1], ["PageDown", n - 1]]
    got_k = [[k, w] for k, w, pd, vis in R["kbd"] if pd and vis == "visible"]
    if got_k != [[k, f"{D.dates[i]} 那週"] for k, i in want_k] or R["kbdBlur"] != f"最新一週 {D.dates[-1]}":
        f.append(f"鍵盤逐週（←、PageUp 13 週、Home、→、End、PageDown）：{R['kbd']}、離開後 {R['kbdBlur']!r}")
    if R["stackAttr"][:2] != ["0", "group"] or "方向鍵" not in (R["stackAttr"][2] or ""):
        f.append(f"圖的外框要能用鍵盤聚焦並說明方向鍵：{R['stackAttr']}")
    # 只看一個市場
    for m in mk:
        Dm = check_snap(f, f"只看{D.name[m]}（金額）", S, R["solo"][m], "all", "usd", "tff", "all", solo=m, **kw)
        sm = R["solo"][m]["svgs"]
        if sm:
            check_hover(f, f"只看{D.name[m]}十字線", Dm, R["soloHov"][m], "all", [m], sm)
        if R["soloStore"][m] != json.dumps(m):
            f.append(f"只看{D.name[m]}沒有記進 gfd:cot:solo（{R['soloStore'][m]!r}）")
    ranges = {m: (R["solo"][m]["svgs"][0]["y0"], R["solo"][m]["svgs"][0]["y1"]) for m in mk if R["solo"][m]["svgs"]}
    yy = (s0[0]["y0"], s0[0]["y1"]) if s0 else (0, 1)
    if len(set(ranges.values())) < len(ranges) or sum(r == yy for r in ranges.values()) > 1:
        f.append(f"只看一個市場時 Y 範圍沒有跟著換：{ranges}（全部 {yy}）")
    check_snap(f, "回到全部", S, R["soloBack"], "all", "usd", "tff", "all", full=False, **kw)
    # 點編號、點直帶
    check_sel(f, f"綜整點編號 {C['markK']}", D, R["mark"], D.segs[C["markK"] - 1], 1)
    cb = next(c for c in D.segs if c["id"] == C["bandId"])
    check_sel(f, "綜整點直帶", D, R["band"], cb, 1)
    if R["band"]["info"] == R["mark"]["info"]:
        f.append("點直帶之後說明區沒有換")
    w = (R["band"]["state"].get("when") or "")
    if not (re.fullmatch(r"\d{4}-\d{2}-\d{2} 那週", w) and cb["pre_rep"] <= w[:10] <= cb["trough_rep"]):
        f.append(f"點直帶時十字線應停在那一段裡的一週：{w!r}（{cb['pre_rep']}～{cb['trough_rep']}）")
    # 編號用鍵盤選：別的鍵不動、Enter 選第一個、空白鍵選第二個（都要擋掉預設動作，空白鍵才不會捲頁）
    if R["keyOther"] or R["markOther"]["info"] != R["band"]["info"]:
        f.append("在編號上按別的鍵（a）不該選段")
    if not R["keyEnter"] or not R["keySpace"]:
        f.append(f"在編號上按 Enter／空白鍵要擋掉預設動作：Enter {R['keyEnter']}、空白鍵 {R['keySpace']}")
    check_sel(f, f"編號 {C['keyK'][0]} 按 Enter", D, R["markEnter"], D.segs[C["keyK"][0] - 1], 1)
    check_sel(f, f"編號 {C['keyK'][1]} 按空白鍵", D, R["markSpace"], D.segs[C["keyK"][1] - 1], 1)
    # 事件開關
    check_snap(f, "事件打開", S, R["evOn"], "all", "usd", "tff", "all", events=True, full=False, **kw)
    ev = D.evs[C["evIdx"]]
    es = R["evSel"]
    if any(x not in (es["info"] or "") for x in (ev["date"], ev["name"], ev["cat"], "事件庫")) or es["evsOn"] != [f"{ev['date']}|{ev['name']}"] or es["marksOn"] or any(es["bandsOn"][0]):
        f.append(f"點事件圓點後說明區／選取狀態不對：{(es['info'] or '')[:60]!r}、{es['evsOn']}、{es['marksOn']}")
    check_snap(f, "事件關掉", S, R["evOff"], "all", "usd", "tff", "all", full=False, **kw)
    if R["evOff"]["info"] != HINT:
        f.append(f"關掉事件後，原本選的事件已經不在圖上，說明區應回到提示：{R['evOff']['info'][:40]!r}")
    if R["evOn"]["store"].get("gfd:cot:events") != "true" or R["evOff"]["store"].get("gfd:cot:events") != "false":
        f.append("事件開關沒有記進 gfd:cot:events")
    # z 分數（事件開著）
    Dz0 = check_snap(f, "綜整・z", S, R["z"], "all", "z", "tff", "all", events=True, **kw)
    sz = R["z"]["svgs"]
    for hv in R["zHov"]:
        check_hover(f, f"綜整 z 十字線 {hv['date']}", Dz0, hv, "all", mk, sz)
    if R["zHov"] and R["zHov"][0]["cells"] and R["zHov"][0]["cells"][0]["v"] != "—":
        f.append("z 分數開始之前的那一週，值應寫「—」")
    if R["storeZ"].get("gfd:cot:yaxis") != '"z"' or "gfd:cot:mode" in R["storeZ"]:
        f.append(f"切到 z 分數要記進新的鍵 gfd:cot:yaxis（不寫舊的 gfd:cot:mode）：{R['storeZ']}")
    # 占比模式
    Dp = check_snap(f, "綜整・占比", S, R["pos"], "all", "pos", "tff", "all", events=True, **kw)
    sp = R["pos"]["svgs"]
    if sp:
        check_hover(f, "綜整占比十字線", Dp, R["posHov"], "all", mk, sp)
    # 分開：四張小圖
    Ds = check_snap(f, "分開・占比", S, R["split"], "split", "pos", "tff", "all", events=True, **kw)
    ss = R["split"]["svgs"]
    if len(ss) == 4:
        for hv in R["hovS"]:
            check_hover(f, f"分開十字線（滑第 {hv['panel'] + 1} 張圖）{hv['date']}", Ds, hv, "split", mk, ss)
        check_latest(f, "分開移開之後", Ds, R["leaveS"], "split", mk)
        check_sel(f, f"分開點編號 {C['markK2']}", Ds, R["markS"], Ds.segs[C["markK2"] - 1], 4)
        check_sel(f, "分開點直帶（第 3 張圖）", Ds, R["bandS"], cb, 4)
    Dz = check_snap(f, "分開・z", S, R["splitZ"], "split", "z", "tff", "all", events=True, **kw)
    if (R["splitZ"]["info"] or "") == (R["bandS"]["info"] or "") or any(x not in (R["splitZ"]["info"] or "") for x in info_want(Dz, cb)):
        f.append("換模式之後，說明區那一週的數字沒有跟著換成新模式")
    # 分開・金額：每張小圖自己的 Y 範圍；說明區換成金額（債券＝美債期貨，另附聯邦基金）
    Du = check_snap(f, "分開・金額", S, R["splitUsd"], "split", "usd", "tff", "all", events=True, **kw)
    su = R["splitUsd"]["svgs"]
    check_sel(f, "分開・金額的說明區", Du, R["infoUsd"], cb, 4)
    if len(su) == 4:
        for hv in R["hovSU"]:
            check_hover(f, f"分開金額十字線（滑第 {hv['panel'] + 1} 張圖）{hv['date']}", Du, hv, "split", mk, su)
    # 大型投機客口徑・金額：外匯、商品比較晚才有金額（空白處的小字，日期對 usd.first）
    Dlu = check_snap(f, "分開・金額・大型投機客口徑", S, R["splitLongUsd"], "split", "usd", "long", "all", events=True, **kw)
    slu = R["splitLongUsd"]["svgs"]
    if len(slu) == 4:
        for hv in R["hovLU"]:
            check_hover(f, f"大型投機客口徑金額十字線 {hv['date']}", Dlu, hv, "split", mk, slu)
    late = [m for m in mk if Dlu.gap(m)]
    if S["usd"]["first"]["long"]["fx"] > S["long"]["weekly"]["dates"][0] and "fx" not in late:
        f.append("測試的前提不成立：大型投機客口徑外匯金額應該比部位資料晚開始")
    check_snap(f, "綜整・金額・大型投機客口徑", S, R["allLongUsd"], "all", "usd", "long", "all", events=True, **kw)
    check_snap(f, "綜整・金額・大型投機客口徑・只看商品", S, R["soloLongCom"], "all", "usd", "long", "all", solo="commodity", events=True, **kw)
    Dl = check_snap(f, "分開・z・大型投機客口徑", S, R["splitLong"], "split", "z", "long", "all", events=True, **kw)
    sl = R["splitLong"]["svgs"]
    if len(sl) == 4:
        for hv in R["hovL"]:
            check_hover(f, f"大型投機客口徑十字線 {hv['date']}", Dl, hv, "split", mk, sl)
        if any(c["v"] != "—" or c["w"] != "還沒滿 3 年歷史" for c in R["hovL"][0]["cells"]):
            f.append(f"z 分數開始之前的那一週應寫「—　還沒滿 3 年歷史」：{[(c['v'], c['w']) for c in R['hovL'][0]['cells']]}")
    D10 = check_snap(f, "分開・10 年", S, R["split10"], "split", "z", "long", "10", events=True, **kw)
    D5 = check_snap(f, "分開・5 年", S, R["split5"], "split", "z", "long", "5", events=True, **kw)
    check_snap(f, "綜整・5 年", S, R["all5"], "all", "z", "long", "5", events=True, **kw)
    # 鍵盤 Home 在 10 年／5 年期間要停在期間的第一週（不是整份資料的第一週）
    for label, got, Dx in (("10 年", R["home10"], D10), ("5 年", R["home5"], D5)):
        want = f"{Dx.dates[Dx.i0]} 那週"
        if Dx.i0 <= 0 or got[0] != want or not got[1] or got[2] != "visible":
            f.append(f"期間 {label} 按 Home 應停在期間第一週「{want}」（i0={Dx.i0}）：{got}")
    check_snap(f, "綜整・5 年・金額", S, R["all5usd"], "all", "usd", "long", "5", events=True, **kw)
    check_snap(f, "綜整・5 年・金額・只看債券", S, R["fin"], "all", "usd", "long", "5", solo="bond", events=True, **kw)
    want_store = {"gfd:cot:view": '"all"', "gfd:cot:yaxis": '"usd"', "gfd:cot:basis": '"long"', "gfd:cot:range": '"5"', "gfd:cot:solo": '"bond"', "gfd:cot:events": "true"}
    if R["fin"]["store"] != want_store:
        f.append(f"最後記住的設定 {R['fin']['store']}（應 {want_store}）")
    if R["storeSplit"].get("gfd:cot:view") != '"split"' or R["storeSplit"].get("gfd:cot:yaxis") != '"pos"':
        f.append(f"切到分開・占比時沒有記進 gfd:cot:view／gfd:cot:yaxis：{R['storeSplit']}")
    return f


def check_persist(res, S, width, seed, theme=None):
    """把上一次的 localStorage 種回去重新載入：畫面要直接是記住的看法／縱軸／市場／事件開關（也對資料）。
    縱軸只認新鍵 gfd:cot:yaxis；只有舊鍵 gfd:cot:mode（擁有者的瀏覽器存過占比）時要被忽略，看到的是預設的金額。"""
    R = res.get("cotY") or {}
    if not R.get("ok") or not R.get("persist"):
        return [f"重新載入的探針沒有跑完：{R.get('err')}"]
    g = lambda k, d: json.loads(seed.get("gfd:cot:" + k, json.dumps(d)))     # noqa: E731
    f = []
    check_snap(f, f"重新載入（記住 {g('view', 'all')}／{g('yaxis', 'usd')}／{g('solo', 'all')}／事件 {g('events', False)}）", S, R["init"], g("view", "all"), g("yaxis", "usd"), g("basis", "tff"), g("range", "all"),
               solo=g("solo", "all"), events=g("events", False), narrow=width < 560, theme=theme)
    return f


def check_nousd(res, S2, width, label, theme=None):
    """資料沒有金額鍵的副本（舊資料、或後端金額那一段出錯）：沒有「金額」那顆鈕、退回 z、沒有金額說明與常駐灰字、不報錯。S2＝strip_usd(S)。"""
    R = res.get("cotY") or {}
    f = []
    if res.get("errs"):
        f.append(f"{label}：JS 錯誤 {res['errs'][:2]}")
    if not R.get("ok") or not R.get("init"):
        return f + [f"{label}：探針沒有跑完：{R.get('err')}"]
    check_snap(f, label, S2, R["init"], "all", "z", "tff", "all", narrow=width < 560, theme=theme, usd_ok=False)
    H = R.get("how") or {}
    if (H.get("usd") or {}).get("has") or "金額怎麼算" in (H.get("text") or "") or "億美元" in (R.get("outside") or ""):
        f.append(f"{label}：資料沒有金額，卡片上不該出現金額的說明或「億美元」")
    return f
