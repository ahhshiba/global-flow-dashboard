#!/usr/bin/env python3
"""網頁測試（2026-11-23）：N-PORT 段（web/js/81-nport.js）掛在 window.PROF_EXTRA_SECTIONS，在 file／http、390／1280、亮／暗下：
「機構檔案」分頁還沒合併時，用最小假頁面掛載——在建好的頁面上另外放 10 個容器，每家呼叫一次 render(host, {key})：
  第一輪＝真的 data/nport/site.json（走 needData 延後載入；還沒抓時 AQR／Bridgewater／Man 要列基金清單，其他 7 家一行「沒有」）；
  第二輪＝假申報做的 site（python3 -m gfd.nport --fake-site）：要畫出堆疊圖、最大多空表、幣別淨曝險，切換基金會換圖。
兩輪都檢查：沒有 JS 錯誤、限制（2026-12-05 起收在預設關閉的「先看這裡」點開處，點開後看得到「不是整家機構／名目本金不是風險／晚 60 天」）、沒有橫向捲動、對比足夠。
探針的對比與橫捲量法沿用 tests/test_news_tab.py。
2026-12-07 第二輪（擁有者：「最新占比 0% 的細小類別拿掉」，比照總資產配置卡）：「四大市場多空」那一段，畫面上顯示為 0 的類別列不列出。
  第一輪（真的資料）對 AQR／Bridgewater／Man 把每一顆基金鈕 × 每一季都切過一遍（切換是同步的），每個畫面：
  - 表（table.np-mkt）列出的每一列六個字（類別、多的占比與金額、空的占比與金額、淨）＝這支測試自己從 docs/data/nport.json 算的「沒有顯示為 0」的列，順序相同；
    圖（data-viz=np-mk）的列與表同一份、每列的說明文字相同；
  - 「顯示為 0」＝那一列五個字每一個都是 0（0%、$0K、0.0%…；多 0% 但金額 $9M 的照列）；被拿掉的類別寫在「看數字」裡的一句「這一季顯示為 0 的不列出…：外匯、其他。」
    （p.np-zero；沒有被拿掉的就沒有這一句；不是橘色限制框、不落入 89-limfold.js 的選擇器）；
  - 合計不重算：上面那句的「四大市場名目合計」與「空的部位」、數字方塊的三個值＝用全部類別算的（和有沒有拿掉哪一列無關）；
  - 幣別淨曝險：顯示為 0.0%（含「−0.0%」）的幣別不列出，留下的每一行（幣別、數字）＝JSON 算的、順序相同；拿掉了哪些寫在列表下一句（p.np-zero-cur，不是限制框）；
    債券「國家：…」那一行（只有單一基金的畫面有）：顯示為 0% 的國家不列出，括號裡交代；
  - 真的資料裡至少有一個畫面拿掉四大市場之一、至少有一個畫面什麼都沒拿掉、至少有一行幣別與一個債券國家被拿掉（不然這個比對是空的）。

用法：python3 tests/test_nport_section.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import functools
import http.server
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402

KEYS = ["bridgewater", "millennium", "citadel", "renaissance", "twosigma", "deshaw", "aqr", "elliott", "man", "point72"]
WITH_FUNDS = {"aqr", "bridgewater", "man"}

PROBE_RAW = r"""<script>
(function () {
  var errs = window.__errs = [];
  window.addEventListener("error", function (e) { errs.push("error: " + (e.message || e.type) + " @" + (e.filename || "") + ":" + (e.lineno || "")); }, true);
  window.addEventListener("unhandledrejection", function (e) { errs.push("rejection: " + ((e.reason && e.reason.message) || e.reason)); });
  var ce = console.error;
  console.error = function () { errs.push("console.error: " + Array.prototype.map.call(arguments, String).join(" ")); return ce.apply(console, arguments); };
  document.documentElement.setAttribute("data-theme", "__THEME__");
  try { localStorage.clear(); } catch (e) {}
  document.addEventListener("DOMContentLoaded", function () { document.documentElement.classList.remove("gfd-locked"); });
  var KEYS = __KEYS__, FAKE = __FAKE__, WALK = __WALK__, LIMSEL = __LIMSEL__;
  function lum(c) {
    var m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    var p = m[1].split(",").map(function (x) { return parseFloat(x); });
    var f = function (v) { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return { L: 0.2126 * f(p[0]) + 0.7152 * f(p[1]) + 0.0722 * f(p[2]), a: p.length > 3 ? p[3] : 1 };
  }
  function bgOf(el) {
    for (var e = el; e; e = e.parentElement) { var l = lum(getComputedStyle(e).backgroundColor); if (l && l.a > 0.5) return l.L; }
    return lum(getComputedStyle(document.body).backgroundColor).L;
  }
  function ratio(a, b) { var x = Math.max(a, b), y = Math.min(a, b); return (x + 0.05) / (y + 0.05); }
  function measure(root, out) {
    var els = root.querySelectorAll("h2, h3, h4, p, li, td, th, a, .lab, .sub, b, span, .st-l, .st-v, .st-s");
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      var own = Array.prototype.some.call(el.childNodes, function (n) { return n.nodeType === 3 && n.textContent.trim(); });
      if (!own || !el.getClientRects().length || el.closest("details:not([open])")) continue;
      var cs = getComputedStyle(el); if (cs.visibility === "hidden" || cs.display === "none") continue;
      var fg = lum(cs.color); if (!fg) continue;
      var r = ratio(fg.L, bgOf(el));
      var main = /^(H3|H4|P|TD|TH|LI|A)$/.test(el.tagName) && !el.classList.contains("muted") && !el.classList.contains("note") && !el.classList.contains("sub") && !el.classList.contains("empty");
      out.checked++; out.minAny = Math.min(out.minAny, r); if (main) out.minMain = Math.min(out.minMain, r);
      if (r < (main ? __MIN_MAIN__ : __MIN_ANY__) && out.low.length < 8) out.low.push(el.tagName + "." + el.className + " " + r.toFixed(2) + " 「" + el.textContent.trim().slice(0, 20) + "」");
    }
    var all = root.querySelectorAll("*");
    for (var j = 0; j < all.length && out.wide.length < 5; j++) {
      var rc = all[j].getBoundingClientRect(); if (rc.right <= window.innerWidth + 1 || !rc.width) continue;
      var inScroll = false;
      for (var p = all[j].parentElement; p && p !== root; p = p.parentElement) { var ox = getComputedStyle(p).overflowX; if (ox === "auto" || ox === "scroll" || ox === "hidden") { inScroll = true; break; } }
      if (!inScroll) out.wide.push(all[j].tagName + "." + all[j].className + " right=" + Math.round(rc.right));
    }
  }
  function mountAll(tag) {
    var wrap = document.createElement("div"); wrap.className = "np-test grid"; wrap.id = "np-test-" + tag; wrap.style.padding = "16px";
    document.body.insertBefore(wrap, document.body.firstChild);
    var sec = (window.PROF_EXTRA_SECTIONS || []).filter(function (s) { return s.id === "nport"; })[0];
    var hosts = {};
    KEYS.forEach(function (k) {
      var card = document.createElement("article"); card.className = "card span-12"; card.dataset.key = k;
      var hd = document.createElement("h3"); hd.textContent = (sec ? sec.title : "?") + "：" + k; card.appendChild(hd);
      var host = document.createElement("div"); card.appendChild(host); wrap.appendChild(card); hosts[k] = host;
      if (sec) sec.render(host, { key: k });
    });
    return { wrap: wrap, hosts: hosts, sec: sec };
  }
  function read(m) {
    var o = {};
    KEYS.forEach(function (k) {
      var host = m.hosts[k], lim = host.querySelector(".np-limits");
      o[k] = { none: !!host.querySelector(".np-none"), funds: host.querySelectorAll(".np-funds tbody tr").length,
        // 2026-12-05 擁有者「橘色的東西都先隱藏」：限制欄收在預設關閉的 details.lim-fold（摘要「先看這裡」）、點開看得到；改前 !lim.closest("details") && 看得到（常駐）
        limits: !!(lim && limShown(lim) && limFold(lim).firstElementChild.textContent === "先看這裡" && /不是整家機構/.test(lim.textContent) && /名目本金不是風險/.test(lim.textContent) && /晚 60 天/.test(lim.textContent)),
        rects: host.querySelectorAll(".np-chart rect").length, topRows: host.querySelectorAll("table.np-tbl tbody tr").length,
        curBars: host.querySelectorAll(".np-bar").length, chips: host.querySelectorAll(".np-chips .chip").length,
        loading: !!host.querySelector(".loading"), text: host.textContent.length,
        lead: lim ? (lim.firstChild && lim.childNodes[2] ? lim.childNodes[2].textContent : lim.textContent).slice(0, 80) : "",
        names: Array.prototype.map.call(host.querySelectorAll("table.np-tbl tbody tr td:nth-child(2)"), function (td) { return td.firstChild ? td.firstChild.textContent : ""; }).filter(function (s) { return !/^(外匯|債券|股票|商品|現金類|其他|美元指數)/.test(s); }) };
    });
    return o;
  }
  // 2026-12-07 第二輪：一個畫面的「四大市場多空」——表的每一列、圖的每一列、那句「不列出」、上面的合計與數字方塊
  function mkRead(host) {
    var sel = host.querySelector("select.i13-sel"), nt = host.querySelector(".np-zero"), viz = host.querySelector('[data-viz="np-mk"]'), nums = nt ? nt.closest("details") : null;
    function own(td) { return td.firstChild && td.firstChild.nodeType === 3 ? td.firstChild.textContent : ""; }
    function sub(td) { var x = td.querySelector(".sub"); return x ? x.textContent : ""; }
    return { q: sel ? sel.value : null,
      lead: Array.prototype.map.call(host.querySelectorAll(".np-lead b.num"), function (b) { return b.textContent; }),
      tiles: Array.prototype.map.call(host.querySelectorAll(".stat-tile .st-v"), function (b) { return b.textContent; }).slice(0, 3),
      viz: viz ? Array.prototype.map.call(viz.querySelectorAll(".viz-row"), function (r) { var n = r.querySelector(".viz-nm"), t = r.querySelector(".viz-tot b"); return [n ? n.textContent : "", r.getAttribute("aria-label"), t ? t.textContent : ""]; }) : null,
      rows: Array.prototype.map.call(host.querySelectorAll("table.np-mkt tbody tr"), function (tr) { var c = tr.children; return [tr.getAttribute("data-k"), c[0].textContent, own(c[1]), sub(c[1]), own(c[2]), sub(c[2]), c[3].textContent]; }),
      tables: host.querySelectorAll("table.np-mkt").length,
      notes: host.querySelectorAll(".np-zero").length, note: nt ? nt.textContent : null, noteCls: nt ? nt.className : null, noteTag: nt ? nt.tagName : null,
      noteIn: nt ? !!(nums && nums.hasAttribute("data-viz-numbers") && nums.contains(host.querySelector("table.np-mkt"))) : null,
      noteLim: nt ? (nt.matches(LIMSEL) || !!nt.closest(LIMSEL) || !!nt.closest("details.lim-fold")) : null,
      // 幣別淨曝險的每一行、那一句「不列出」；債券國家那一行（在「債券：國家與到期年數」點開處裡，讀文字）
      curs: Array.prototype.map.call(host.querySelectorAll(".np-bars .np-bar"), function (b) { return [b.querySelector(".np-bl").textContent, b.querySelector(".np-bv").textContent]; }),
      curNote: (function () { var x = host.querySelectorAll(".np-zero-cur"); return x.length > 1 ? "（" + x.length + " 句）" : x.length ? x[0].textContent : null; })(),
      curLim: (function () { var x = host.querySelector(".np-zero-cur"); return x ? (x.matches(LIMSEL) || !!x.closest(LIMSEL)) : null; })(),
      bc: (function () { var x = host.querySelectorAll(".np-bc"); return x.length > 1 ? "（" + x.length + " 行）" : x.length ? x[0].textContent : null; })() };
  }
  // 每一顆基金鈕（沒有鈕＝只有一檔）× 每一季
  function mkWalk(host) {
    var out = [], n = Math.max(1, host.querySelectorAll(".np-chips .chip").length);
    for (var c = 0; c < n; c++) {
      var chips = host.querySelectorAll(".np-chips .chip");
      if (chips.length) chips[c].click();
      var sel = host.querySelector("select.i13-sel");
      if (!sel) { out.push({ chip: c, err: "沒有季別選單" }); continue; }
      var qs = Array.prototype.map.call(sel.options, function (o) { return o.value; }), dflt = sel.value;
      qs.forEach(function (qv) {
        var s2 = host.querySelector("select.i13-sel"); s2.value = qv; s2.dispatchEvent(new Event("change", { bubbles: true }));
        if (typeof window.limFoldFlush === "function") window.limFoldFlush();
        var r = mkRead(host); r.chip = c; r.want = qv; r.dflt = qv === dflt; out.push(r);
      });
    }
    var first = host.querySelectorAll(".np-chips .chip")[0];
    if (first) first.click();        // 切回「全部加總」（基金鈕會記在瀏覽器，第二輪要從預設開始）
    return out;
  }
  function finish(res) {
    res.errs = errs; res.w = window.innerWidth; res.sw = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth);
    res.cw = document.documentElement.clientWidth; res.bodyL = lum(getComputedStyle(document.body).backgroundColor).L;
    res.low = []; res.minMain = 99; res.minAny = 99; res.checked = 0; res.wide = [];
    document.querySelectorAll(".np-test").forEach(function (w) { measure(w, res); });
    var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(res); document.body.appendChild(pre);
  }
  window.addEventListener("load", function () {
    setTimeout(function () {
      var res = { hook: !!window.PROF_EXTRA_SECTIONS };
      var a = mountAll("real"); res.hasSec = !!a.sec;
      setTimeout(function () {
        res.real = read(a);
        res.zero = {}; WALK.forEach(function (k) { try { res.zero[k] = mkWalk(a.hosts[k]); } catch (e) { res.zero[k] = [{ err: String(e && e.stack || e) }]; } });
        applyLazy("nport", FAKE); LAZY_DONE["nport"] = true;
        var b = mountAll("fake");
        setTimeout(function () {
          res.fake = read(b);
          var host = b.hosts.aqr, chips = host.querySelectorAll(".np-chips .chip"), labels = [];
          Array.prototype.forEach.call(chips, function (c) { c.click(); var s = host.querySelector(".np-chart"); labels.push(s ? s.getAttribute("aria-label") : "none"); });
          res.views = labels;
          setTimeout(function () { finish(res); }, 200);
        }, 300);
      }, 1500);
    }, 100);
  });
})();
</script>
"""
PROBE = with_lim(PROBE_RAW)      # 2026-12-05：加入限制框收合的檢查函式（tests/limfold_js.py）


EXCH = __import__("re").compile(r"^\s*N/?A\s*$|Exchange|Board of Trade|Eurex Deutschland|Clearing|Commodities Exchange Center", __import__("re").I)
EXPECT = {}     # 機構 → 家級預設季的檔數（從 docs/data/nport.json 讀；限制欄主句要用同一組）


# ───────────────────────── 2026-12-07 第二輪：顯示為 0 的類別列不列出（期望值由 docs/data/nport.json 獨立算） ─────────────────────────

NP_MK = [("fx", "外匯"), ("bond", "債券"), ("equity", "股票"), ("commodity", "商品")]
ZERO_RE = __import__("re").compile(r"^[−-]?\$?0(?:\.0+)?[%KMB]?$")          # 畫面上的字是不是 0：0%、0.0%、$0K、−0.0%…（規則同 web/js/24-profiles.js 的 profZero）
ZERO_LEAD = "這一季顯示為 0 的不列出（合計與其他數字不變）："


def _fixed(x, d):
    """同 JavaScript 的 Number.prototype.toFixed：對浮點數的精確十進位值四捨五入（.5 進位）。"""
    from decimal import Decimal, ROUND_HALF_UP
    q = Decimal(x).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP)
    return f"{q:.{d}f}"


def _fin(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def np_pct(v, d=0):
    return _fixed(100 * v, d) + "%" if _fin(v) else "—"


def np_signed(v, d=1):
    if not _fin(v):
        return "—"
    return ("+" if v > 0 else "−" if v < 0 else "") + _fixed(abs(100 * v), d) + "%"


def np_usd(v):
    if not _fin(v):
        return "—"
    a, sgn = abs(v), "−" if v < 0 else ""
    if a >= 1e12:
        return f"{sgn}${_fixed(a / 1e12, 2)} 兆"
    if a >= 1e9:
        return f"{sgn}${_fixed(a / 1e9, 0 if a >= 1e11 else 1)}B"
    if a >= 1e6:
        return f"{sgn}${_fixed(a / 1e6, 0)}M"
    return f"{sgn}${__import__('math').floor(a / 1e3 + 0.5)}K"


def zero_expect(site):
    """{機構: [每顆基金鈕: {季: 期望}]}。鈕的順序＝全部加總、再來是有資料的基金（照 JSON 的順序）；只有一檔基金時頁面沒有基金鈕，只看得到「全部加總」那一個。"""
    out = {}
    for inst in (site or {}).get("institutions") or []:
        funds = [f for f in inst.get("funds") or [] if any(not q.get("error") for q in f.get("quarters") or [])]
        if not funds:
            continue
        sets = [inst.get("family") or []] + ([[q for q in f["quarters"] if not q.get("error")] for f in funds] if len(funds) > 1 else [])
        views = []
        for qs in sets:
            by_q = {}
            for q in qs:
                mk = q["markets"]
                ux = mk.get("usdx")
                order = NP_MK + ([("usdx", "美元指數期貨（另列）")] if ux and (ux.get("long") or ux.get("short")) else []) + [("cash", "現金類"), ("other", "其他")]
                rows, gone = [], []
                for k, zh in order:
                    m = mk.get(k)
                    if not m:
                        continue
                    net = np_signed(m["long_pct"] - m["short_pct"], 1) if _fin(m.get("long_pct")) else "—"
                    cells = [np_pct(m.get("long_pct")), np_usd(m.get("long")), np_pct(m.get("short_pct")), np_usd(m.get("short")), net]
                    if all(ZERO_RE.match(c) for c in cells):
                        gone.append((k, zh))
                    else:
                        rows.append([k, zh] + cells)
                gross = sum((mk[k].get("long_pct") or 0) + (mk[k].get("short_pct") or 0) for k, _ in NP_MK)
                short = sum((mk[k].get("short_pct") or 0) for k, _ in NP_MK)
                # 幣別淨曝險：顯示為 0.0% 的幣別不列出（有留下的才寫那一句）；債券國家：顯示為 0% 的不列出（只有單一基金的畫面有債券段）
                cv = [(c["cur"], np_signed(c.get("pct"), 1)) for c in q.get("currencies") or []]
                ck = [list(c) for c in cv if not ZERO_RE.match(c[1])]
                cg = [c[0] for c in cv if ZERO_RE.match(c[1])]
                bd = q.get("bonds") if qs is not sets[0] else None
                bc = None
                if bd and bd.get("countries"):
                    bv = [(c["country"], np_pct(c.get("share"))) for c in bd["countries"]]
                    bk = [f"{a} {b}" for a, b in bv if not ZERO_RE.match(b)]
                    bg = [a for a, b in bv if ZERO_RE.match(b)]
                    bc = "國家：" + ("、".join(bk) if bk else "每一國都顯示為 0%") + (f"（顯示為 0% 的不列出：{'、'.join(bg)}）" if bg and bk else "")
                by_q[q["q"]] = dict(rows=rows, gone=gone, note=(ZERO_LEAD + "、".join(zh for _, zh in gone) + "。") if gone else None,
                                    curs=ck, cur_gone=cg, cur_note=(f"淨曝險顯示為 0.0% 的幣別不列出：{'、'.join(cg)}。" if cg and ck else None), bc=bc,
                                    lead=[np_pct(gross), np_pct(short)], tiles=[np_usd(q.get("nav")), np_pct(gross), np_pct(short)])
            views.append(by_q)
        out[inst["key"]] = views
    return out


def judge_zero(res, want, lim_sel):
    """每個畫面（機構 × 基金鈕 × 季）的表、圖、「不列出」那一句、合計。回傳 (失敗訊息, 統計)。"""
    f, st = [], dict(views=0, gone=0, with_note=0, big4=0, none=0, cur_gone=0, bc_gone=0)
    Z = res.get("zero") or {}
    for key, views in want.items():
        got = Z.get(key) or []
        errs = [g["err"] for g in got if g.get("err")]
        if errs:
            f.append(f"{key}：切換基金／季別時出錯：{errs[:2]}")
            continue
        n_want = sum(len(v) for v in views)
        if len(got) != n_want:
            f.append(f"{key}：切過的畫面 {len(got)} 個 ≠ JSON 的 基金鈕 × 季 {n_want} 個（{len(views)} 顆鈕）")
            continue
        bad = []
        for g in got:
            tag = f"{key}／第 {g['chip']} 顆鈕／{g['want']}"
            w = views[g["chip"]].get(g["want"]) if g["chip"] < len(views) else None
            if w is None or g["q"] != g["want"]:
                bad.append(f"{tag}：JSON 裡沒有這一季，或季別選單沒有切過去（現在 {g['q']}）")
                continue
            st["views"] += 1
            st["gone"] += len(w["gone"])
            st["with_note"] += 1 if w["gone"] else 0
            st["big4"] += 1 if any(k in dict(NP_MK) for k, _ in w["gone"]) else 0
            st["none"] += 0 if w["gone"] else 1
            if g["tables"] != 1 or g["rows"] != w["rows"]:
                extra = [r[1] for r in g["rows"] if r[:2] not in [x[:2] for x in w["rows"]]]
                lost = [r[1] for r in w["rows"] if r[:2] not in [x[:2] for x in g["rows"]]]
                bad.append(f"{tag}：表列出的列和 JSON 算的不一樣（多列了 {extra}、少列了 {lost}；應不列出 {[zh for _, zh in w['gone']]}）" if extra or lost
                           else f"{tag}：表裡的字和 JSON 算的不一樣：{[(a, b) for a, b in zip(g['rows'], w['rows']) if a != b][:2]}")
            want_viz = [[r[1], f"{r[1]}：多 {r[2]}、空 {r[4]}、淨 {r[6]}", r[6]] for r in w["rows"]]
            if g["viz"] != want_viz:
                bad.append(f"{tag}：圖的列和表不是同一份：圖 {[v[0] for v in g['viz'] or []]}、應 {[v[0] for v in want_viz]}（或某一列的說明文字不同）")
            if g["note"] != w["note"] or g["notes"] != (1 if w["note"] else 0):
                bad.append(f"{tag}：「不列出」那一句寫 {g['note']!r}（{g['notes']} 句），應 {w['note']!r}")
            elif w["note"] and (not g["noteIn"] or g["noteLim"] or g["noteTag"] != "P" or set((g["noteCls"] or "").split()) & set(__import__("re").findall(r"\.([\w-]+)", lim_sel))):
                bad.append(f"{tag}：「不列出」那一句要放在「看數字」裡（和表同一個點開處）、不可以是會被自動收合的限制框：在看數字裡 {g['noteIn']}、落入限制框 {g['noteLim']}、class {g['noteCls']!r}")
            st["cur_gone"] += len(w["cur_gone"])
            st["bc_gone"] += 1 if w["bc"] and "不列出" in w["bc"] else 0
            if g["curs"] != w["curs"] or g["curNote"] != w["cur_note"] or g["curLim"]:
                bad.append(f"{tag}：幣別淨曝險列出 {[c[0] for c in g['curs']][:8]}、那一句 {g['curNote']!r}；應列出 {[c[0] for c in w['curs']][:8]}（不列出 {w['cur_gone']}）、那一句 {w['cur_note']!r}"
                           + ("；而且那一句落入限制框" if g["curLim"] else ""))
            if g["bc"] != w["bc"]:
                bad.append(f"{tag}：債券國家那一行寫 {g['bc']!r}，應 {w['bc']!r}")
            if g["lead"] != w["lead"] or g["tiles"] != w["tiles"]:
                bad.append(f"{tag}：合計不該重算——上面那句 {g['lead']}（應 {w['lead']}）、數字方塊 {g['tiles']}（應 {w['tiles']}）")
        if bad:
            f.append(f"{key}：{len(bad)}／{len(got)} 個畫面不對：{bad[:3]}")
    lost = sorted(set(want) - set(Z))
    if lost:
        f.append(f"有基金的機構沒有被切過：{lost}")
    if want and not (st["big4"] and st["none"] and st["with_note"] and st["cur_gone"] and st["bc_gone"]):
        f.append(f"測試的前提不成立（真的資料裡要同時有：拿掉四大市場之一的畫面、有拿掉東西的畫面、什麼都沒拿掉的畫面）：{st}")
    return f, st


def judge(res):
    f = []
    for k, n in EXPECT.items():
        o = (res.get("real") or {}).get(k) or {}
        if f"這 {n} 檔" not in o.get("lead", ""):
            f.append(f"real {k}：限制欄主句的檔數不是家級預設季的 {n} 檔：{o.get('lead')!r}")
        bad = [x for x in o.get("names", []) if EXCH.search(x)]
        if not o.get("names"):
            f.append(f"real {k}：沒有最大多空表")
        if bad:
            f.append(f"real {k}：最大多空的名稱是 N/A 或交易所／交易對手：{bad[:4]}")
    if res.get("errs"):
        f.append(f"JS 錯誤：{res['errs'][:3]}")
    if not res.get("hasSec"):
        f.append("window.PROF_EXTRA_SECTIONS 裡沒有 id=nport 的段")
    for rnd in ("real", "fake"):
        for k, o in (res.get(rnd) or {}).items():
            if o["loading"]:
                f.append(f"{rnd} {k}：還在載入（needData 沒回來）")
            if k in WITH_FUNDS and rnd == "real" and not (o["limits"] and (o["funds"] >= 1 or o["rects"] > 0)):
                f.append(f"{rnd} {k}：限制沒有收在預設關閉的「先看這裡」點開處（點開看得到）或基金清單沒列出（{o}）")
            if k not in WITH_FUNDS and not o["none"]:
                f.append(f"{rnd} {k}：沒有基金的機構應顯示一行「沒有」（{o}）")
        if not res.get(rnd):
            f.append(f"{rnd}：沒有結果")
    fk = res.get("fake") or {}
    for k in ("aqr", "bridgewater"):
        o = fk.get(k) or {}
        if not (o.get("limits") and o.get("rects", 0) >= 10 and o.get("topRows", 0) >= 10 and o.get("curBars", 0) >= 2):
            f.append(f"fake {k}：堆疊圖／最大多空表／幣別淨曝險沒有畫出來或限制不在預設關閉的「先看這裡」點開處（{o}）")
    v = res.get("views") or []
    if len(v) < 2 or len(set(v)) < 2:
        f.append(f"切換基金沒有換圖：{v}")
    if res.get("sw", 0) > res.get("cw", 0) + 1:
        f.append(f"整頁有橫向捲動（{res.get('sw')} > {res.get('cw')}）")
    if res.get("wide"):
        f.append(f"有元素超出視窗右邊：{res['wide']}")
    if res.get("low"):
        f.append(f"對比不足：{res['low']}")
    return f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium")
        return 2
    local, pub = root / "dashboard.html", root / "docs" / "index.html"
    if not local.exists() or not pub.exists():
        print(f"SKIP：{root} 沒有建好的頁面（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    nj = root / "docs" / "data" / "nport.json"
    site_real = json.loads(nj.read_text(encoding="utf-8")) if nj.exists() else None
    for inst in (site_real or {}).get("institutions") or []:
        fam = {x["q"]: x for x in inst.get("family") or []}
        if inst.get("default_q") in fam:
            EXPECT[inst["key"]] = fam[inst["default_q"]]["n_funds"]
    fake = subprocess.run([sys.executable, "-m", "gfd.nport", "--fake-site"], cwd=root, capture_output=True, text=True, check=True).stdout
    json.loads(fake)
    zero_want = zero_expect(site_real)
    if not zero_want:
        print("SKIP：docs/data/nport.json 沒有任何一家有 N-PORT 資料，沒辦法檢查「顯示為 0 的類別列不列出」")
        return 2
    m = __import__("re").search(r'const LIMFOLD_SEL = "([^"]+)";', (root / "web" / "js" / "89-limfold.js").read_text(encoding="utf-8"))
    if not m:
        raise SystemExit("web/js/89-limfold.js 裡找不到 LIMFOLD_SEL")
    lim_sel = m.group(1)
    probe = (PROBE.replace("__KEYS__", json.dumps(KEYS)).replace("__FAKE__", fake.replace("</", "<\\/"))
             .replace("__WALK__", json.dumps(sorted(zero_want))).replace("__LIMSEL__", json.dumps(lim_sel)))
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_nport_webtest_"))
    results, srv = [], None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(T._Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src_local, src_pub = local.read_text(encoding="utf-8"), pub.read_text(encoding="utf-8")
        for mode in ("file", "http"):
            for theme in T.THEMES:
                if mode == "file":
                    page = tmp / f"local_{theme}.html"
                    page.write_text(T.inject(src_local, theme, probe), encoding="utf-8")
                    url = page.as_uri()
                else:
                    page = site / f"probe_{theme}.html"
                    page.write_text(T.inject(src_pub, theme, probe), encoding="utf-8")
                    url = f"http://127.0.0.1:{port}/{page.name}"
                for w in T.WIDTHS:
                    res, err = T.run_chrome(chrome, url, w, tmp / f"prof_{mode}_{theme}_{w}")
                    name = f"{mode} {w}px {theme}"
                    if res is None:
                        results.append((name, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                        print(f"  FAIL {name}：沒有探針結果 {err}")
                        continue
                    fl = judge(res)
                    fz, zst = judge_zero(res, zero_want, lim_sel)
                    fl += fz
                    if theme == "dark" and res["bodyL"] > 0.2:
                        fl.append("暗色主題沒有生效")
                    if theme == "light" and res["bodyL"] < 0.5:
                        fl.append("亮色主題沒有生效")
                    results.append((name, fl))
                    print(("  PASS " if not fl else "  FAIL ") + f"{name}：檢查文字 {res['checked']} 個、最低對比 一般 {res['minMain']:.2f}／全部 {res['minAny']:.2f}、"
                          f"頁寬 {res['sw']}／{res['cw']}、AQR 假資料 圖 {res['fake']['aqr']['rects']} 塊、表 {res['fake']['aqr']['topRows']} 列、切換 {len(set(res.get('views') or []))} 種圖、"
                          f"顯示為 0 的列：切了 {zst['views']} 個畫面（基金鈕 × 季），{zst['with_note']} 個有拿掉東西（共 {zst['gone']} 列，其中 {zst['big4']} 個畫面拿掉四大市場之一）、{zst['none']} 個沒有；幣別不列出 {zst['cur_gone']} 行、債券國家有拿掉的 {zst['bc_gone']} 個畫面"
                          + ("" if not fl else "  ← " + "；".join(fl)))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, fl in results if fl]
    if bad:
        print(f"NPORT SECTION WEB TEST FAILED（{len(bad)}／{len(results)}）：{bad}")
        return 1
    print(f"NPORT SECTION WEB TEST PASSED（{len(results)} 項：file／http × 390／1280 × 亮／暗）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
