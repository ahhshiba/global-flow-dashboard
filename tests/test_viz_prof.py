#!/usr/bin/env python3
"""網頁測試（2026-11-28，S2 組）：「機構檔案」分頁新加的圖表（web/js/24v-viz.js、24-profiles.js、25-alloc.js、74-shorts.js、81-nport.js、75-instscale.js）。
在 file／http 兩種模式、390／1280 寬、亮／暗色下，11 家機構逐一切換，檢查：
  - 每張新圖都畫出來（用 data-viz 屬性定位；機構專屬的圖每家都要有，N-PORT 圖只有有公開基金的 3 家有），列數、標記數量達到下限、列數和 JSON 對得上；
  - 每張圖上面有「怎麼讀」、系列 ≥ 2 的有圖例（≥ 系列數個項目）、下面有「看數字」（點開後原表還在、列數不變）；
  - 滑過會出現提示框且有數字；每張圖只有一列在 Tab 順序、方向鍵能在列之間移動（以前 20 大為例）；點產業長條會篩持股明細、再點取消；
  - 沒有 JS 錯誤、390 寬整頁不橫捲、圖裡的文字對比 ≥ 4.5、限制框（.prof-persist，橘色）2026-12-05 起收在預設關閉的 details.lim-fold、摘要＝框開頭的粗體字、外面只能有收合區 pf5-fold。
探針沿用 tests/test_news_tab.py 的做法（注入一段腳本、--dump-dom 讀回結果）；為了切 11 家，這支用自己的探針與較長的虛擬時間。

用法：python3 tests/test_viz_prof.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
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

ROOT = pathlib.Path(__file__).resolve().parent.parent
WIDTHS = (390, 1280)
THEMES = ("light", "dark")
MIN_CONTRAST = 4.5

PROBE = r"""<script>
(function () {
  var errs = window.__errs = [];
  window.addEventListener("error", function (e) { errs.push("error: " + (e.message || e.type) + " @" + (e.filename || "") + ":" + (e.lineno || "")); }, true);
  window.addEventListener("unhandledrejection", function (e) { errs.push("rejection: " + ((e.reason && e.reason.message) || e.reason)); });
  var ce = console.error;
  console.error = function () { errs.push("console.error: " + Array.prototype.map.call(arguments, String).join(" ")); return ce.apply(console, arguments); };
  document.documentElement.setAttribute("data-theme", "__THEME__");
  try { localStorage.clear(); } catch (e) {}
  try { history.replaceState(null, "", "#profiles"); } catch (e) { location.hash = "#profiles"; }
  document.addEventListener("DOMContentLoaded", function () { document.documentElement.classList.remove("gfd-locked"); });
  var tab = function () { return document.getElementById("tab-profiles"); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  function lum(c) {
    var m = String(c).match(/rgba?\(([^)]+)\)/); if (!m) return null;
    var p = m[1].split(",").map(function (x) { return parseFloat(x); });
    var f = function (v) { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return { L: 0.2126 * f(p[0]) + 0.7152 * f(p[1]) + 0.0722 * f(p[2]), a: p.length > 3 ? p[3] : 1 };
  }
  function bgOf(el) {
    for (var e = el; e; e = e.parentElement) { var l = lum(getComputedStyle(e).backgroundColor); if (l && l.a > 0.5) return l.L; }
    return lum(getComputedStyle(document.body).backgroundColor).L;
  }
  function ratio(a, b) { var x = Math.max(a, b), y = Math.min(a, b); return (x + 0.05) / (y + 0.05); }
  function lowText(root) {
    var low = [], min = 99, n = 0;
    $$("*", root).forEach(function (el) {
      var own = Array.prototype.some.call(el.childNodes, function (k) { return k.nodeType === 3 && k.textContent.trim(); });
      if (!own || !el.getClientRects().length) return;
      var cs = getComputedStyle(el); if (cs.visibility === "hidden" || cs.display === "none") return;
      var fg = lum(el instanceof SVGElement ? cs.fill : cs.color); if (!fg) return;
      var r = ratio(fg.L, bgOf(el)); n++; min = Math.min(min, r);
      if (r < __MIN_CONTRAST__ && low.length < 4) low.push(el.tagName + "." + (el.getAttribute("class") || "") + " " + r.toFixed(2) + " 「" + el.textContent.trim().slice(0, 14) + "」");
    });
    return { min: min, low: low, n: n };
  }
  /* 往前找兄弟（最多往上 4 層，碰到卡片標題就停）；也找自己裡面第一層的 */
  function prevSel(root, sel) {
    var inner = root.querySelector(":scope > " + sel); if (inner) return inner;
    var cur = root;
    for (var up = 0; up < 4 && cur && cur !== tab(); up++, cur = cur.parentElement) {
      for (var s = cur.previousElementSibling; s; s = s.previousElementSibling) { if (s.matches(sel)) return s; if (s.matches("h3")) break; }
    }
    return null;
  }
  function nextDetails(root) {
    var cur = root;
    for (var up = 0; up < 4 && cur && cur !== tab(); up++, cur = cur.parentElement) {
      for (var s = cur.nextElementSibling; s; s = s.nextElementSibling) { if (s.matches("details[data-viz-numbers]")) return s; if (s.matches("h3, article.card")) break; }
    }
    return null;
  }
  function hover(row) {
    var r = row.getBoundingClientRect();
    row.dispatchEvent(new PointerEvent("pointermove", { clientX: r.left + 24, clientY: r.top + 8, bubbles: true }));
    var tip = document.getElementById("tip");
    var o = { shown: !!tip && !tip.hidden, text: tip ? tip.textContent.trim().slice(0, 90) : "" };
    row.dispatchEvent(new PointerEvent("pointerleave", { bubbles: false }));
    return o;
  }
  function rove(root) {
    var rows = $$(".viz-row:not(.viz-head)", root); if (rows.length < 2) return null;
    var tabbable = rows.filter(function (r) { return r.getAttribute("tabindex") === "0"; }).length;
    rows[0].focus(); rows[0].dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
    var moved = document.activeElement === rows[1];
    rows[1].dispatchEvent(new KeyboardEvent("keydown", { key: "End", bubbles: true }));
    var end = document.activeElement === rows[rows.length - 1];
    if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
    return { tabbable: tabbable, moved: moved, end: end };
  }
  function snap(lab) {
    var t = tab(), out = { lab: lab, charts: [], persistBad: [], persistN: 0 };
    // 規格 T：常駐限制所在的卡整張收進收合區（details.pf5-fold）；收合區以外的 <details> 仍算「藏起來」。改前：任何 <details> 都算
    // 2026-12-05 擁有者「橘色的東西都先隱藏」：.prof-persist 都是橘色框（.cs-warn），改收在預設關閉的 details.lim-fold（摘要＝框開頭的粗體字），
    // lim-fold 外面只能有收合區 pf5-fold；這裡只查結構、不打開（收合區可能關著）。改前：!e.closest("details:not(.pf5-fold)")＝常駐
    $$(".prof-persist", t).forEach(function (e) {
      out.persistN++;
      var d = limFold(e);
      var ok = e.classList.contains("cs-warn") ? !!(d && limClosed(e) && limLabelOk(e) && !d.parentElement.closest("details:not(.pf5-fold)")) : !e.closest("details:not(.pf5-fold)");
      if (!ok) out.persistBad.push((e.textContent || "").trim().slice(0, 24));
    });
    $$("details[data-viz-numbers]", t).forEach(function (d) { d.open = true; });
    $$("[data-viz]", t).forEach(function (root) {
      var id = root.getAttribute("data-viz"), rows = $$(".viz-row:not(.viz-head)", root);
      var lg = prevSel(root, ".viz-lg"), det = nextDetails(root), tb = det ? det.querySelector("table") : null;
      var o = { id: id, period: root.getAttribute("data-period"), rows: rows.length, series: Number(root.getAttribute("data-series") || 1),
        marks: $$(".viz-bar, .viz-dbar, .viz-post", root).length, how: !!prevSel(root, ".viz-how"), legend: lg ? lg.querySelectorAll(".viz-lg-i").length : 0,
        details: !!det, tables: det ? det.querySelectorAll("table").length : 0, trs: tb ? tb.querySelectorAll("tbody tr").length : 0,
        hover: rows.length ? hover(rows[0]) : null, contrast: lowText(root), visible: root.getClientRects().length > 0, rove: id === "top20" ? rove(root) : null };
      // 2026-11-30：空心長條是哪幾列（規模排名與跨機構「管理資產規模」要同一個規則）、「怎麼讀」文字
      o.hollowRows = rows.filter(function (r) { return r.querySelector(".viz-bar.hollow"); }).map(function (r) { return r.querySelector(".viz-nm").textContent; });
      o.solidRows = rows.filter(function (r) { return r.querySelector(".viz-bar:not(.hollow)"); }).map(function (r) { return r.querySelector(".viz-nm").textContent; });
      var hw = prevSel(root, ".viz-how"); o.howTxt = hw ? hw.textContent : "";
      var lgn = lg ? lg.textContent : ""; o.legTxt = lgn;
      out.charts.push(o);
    });
    return out;
  }
  function settle(cb) {
    var t1 = Date.now();
    (function p() { var t = tab(); var busy = t ? t.querySelectorAll(".loading").length : 0; if (!busy || Date.now() - t1 > 8000) setTimeout(cb, 250); else setTimeout(p, 100); })();
  }
  function sectorClick() {
    var t = tab(), row = t.querySelector("[data-viz=hold-sector] .viz-row");
    if (!row) return { ok: false };
    var name = row.querySelector(".viz-nm").textContent, total = t.querySelectorAll(".mix-tbl tbody tr").length;
    row.click();
    var chip = t.querySelector(".mix-secs .chip[aria-pressed=true]"), pr = t.querySelector("[data-viz=hold-sector] .viz-row[aria-pressed=true]");
    var o = { ok: true, name: name, chip: chip ? chip.textContent : "", pressedRow: !!pr, filtered: t.querySelectorAll(".mix-tbl tbody tr").length, total: total };
    t.querySelector("[data-viz=hold-sector] .viz-row").click();
    var chip2 = t.querySelector(".mix-secs .chip[aria-pressed=true]"); o.after = chip2 ? chip2.textContent : "";
    return o;
  }
  function finish(res) {
    var t = tab();
    res.errs = errs; res.w = window.innerWidth; res.sw = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth); res.cw = document.documentElement.clientWidth;
    res.bodyL = lum(getComputedStyle(document.body).backgroundColor).L; res.wide = [];
    var all = t ? $$("*", t) : [];
    for (var j = 0; j < all.length && res.wide.length < 5; j++) {
      var rc = all[j].getBoundingClientRect();
      if (rc.right <= window.innerWidth + 1 || !rc.width) continue;
      var inScroll = false;
      for (var p = all[j].parentElement; p && p !== t; p = p.parentElement) { var ox = getComputedStyle(p).overflowX; if (ox === "auto" || ox === "scroll" || ox === "hidden") { inScroll = true; break; } }
      if (!inScroll) res.wide.push(all[j].tagName + "." + all[j].className + " right=" + Math.round(rc.right));
    }
    var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(res); document.body.appendChild(pre);
  }
  function run() {
    var res = { views: [], page: null };
    var chips0 = $$(".prof-inst .chip", tab()), sel0 = tab().querySelector(".prof-inst select.prof-other");
    var picks = chips0.map(function (c) { return { lab: c.textContent, how: "chip" }; });
    if (sel0) $$("option", sel0).forEach(function (o) { if (o.value) picks.push({ lab: o.textContent, how: "sel", value: o.value }); });
    var i = 0;
    (function next() {
      if (i >= picks.length) { res.click = sectorClick(); return finish(res); }
      var pk = picks[i++];
      if (pk.how === "chip") { var c = $$(".prof-inst .chip", tab()).filter(function (x) { return x.textContent === pk.lab; })[0]; if (i > 1 || c.getAttribute("aria-pressed") !== "true") c.click(); }
      else { var s = tab().querySelector(".prof-inst select.prof-other"); s.value = pk.value; s.dispatchEvent(new Event("change")); }
      settle(function () {
        var sn = snap(pk.lab); sn.key = pk.how === "sel" ? pk.value : null;
        res.views.push(sn);
        if (res.views.length === 1) res.page = sn;
        next();
      });
    })();
  }
  var t0 = Date.now();
  function poll() {
    var t = tab();
    // 2026-12-03 規格 T：這些卡片收進分頁最下面的收合區（預設關、點開才畫）：先打開；開著時換機構會重畫
    var pf = t && t.querySelector("details.pf5-fold"); if (pf && !pf.open) { pf.open = true; if (pf._draw) pf._draw(); }
    var ready = t && !t.hidden && t.querySelector(".prof-page .card") && t.querySelector("[data-viz=crash]");
    if (ready || Date.now() - t0 > 25000) settle(run); else setTimeout(poll, 100);
  }
  window.addEventListener("load", function () { setTimeout(poll, 50); });
})();
</script>"""

PER_INST = ["top20", "chg", "decomp", "reg-n", "reg-years", "mix-see", "mix-class", "hold-sector", "scale-rank"]
PAGE_LEVEL = {"crash": 2, "cross-13f": 1, "cross-aum": 1, "cross-ratio": 1}
NP_FILTER = {"aqr", "man", "bridgewater"}


def run_chrome(chrome, url, width, profile):
    args = [chrome, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", f"--window-size={width},1400",
            f"--user-data-dir={profile}", "--virtual-time-budget=180000", "--run-all-compositor-stages-before-draw", "--dump-dom", url]
    r = subprocess.run(args, capture_output=True, text=True, timeout=300)
    m = re.search(r'<pre id="__probe">(.*?)</pre>', r.stdout, re.S)
    if not m:
        return None, (r.stderr or "")[-800:]
    return json.loads(H.unescape(m.group(1))), None


def expected(root):
    """從 JSON 算每家應該有哪些圖、列數多少（獨立於網頁程式）。"""
    P = json.loads((root / "data" / "inst13f" / "profiles.json").read_text(encoding="utf-8"))
    out = {"crash": [len(C["rows"]) for C in P["crash"]], "n_inst": len(P["institutions"]), "inst": {}}
    # 規模排名（knowledge.json scale.ranking）與跨機構「管理資產規模」（profiles.json alloc_site.table）的空心判斷要一致：口徑不是「基金淨資產／客戶資產」就空心
    SC = json.loads((root / "data" / "casestudy" / "knowledge.json").read_text(encoding="utf-8"))["scale"]
    out["scale_hollow"] = sorted(r["label"] for r in SC["ranking"] if r.get("rank") and r["basis"] != "net")
    out["scale_solid"] = sorted(r["label"] for r in SC["ranking"] if r.get("rank") and r["basis"] == "net")
    aum = [r for r in P["alloc_site"]["table"] if r.get("aum") and isinstance(r["aum"].get("usd"), (int, float)) and r["aum"].get("label") == "管理資產規模"]
    out["cross_hollow"] = sorted(r["label"] for r in aum if r["aum"]["basis"] != "基金淨資產／客戶資產")
    out["cross_solid"] = sorted(r["label"] for r in aum if r["aum"]["basis"] == "基金淨資產／客戶資產")
    np_site = root / "data" / "nport" / "site.json"
    npd = json.loads(np_site.read_text(encoding="utf-8")) if np_site.exists() else {"institutions": []}
    np_ok = {i["key"] for i in npd.get("institutions", []) if any(not q.get("error") for f in i.get("funds", []) for q in f.get("quarters", []))}
    for x in P["institutions"]:
        q = x.get("quarter") or {}
        dec = [r for r in x["years"] if r.get("decomp") and not r["not_q4"] and not r["pq4"]]
        e = {"label": x["label"], "top20": len(q.get("top", [])), "reg-n": len(x["regulars"]), "reg-years": len(x["longest"]),
             "chg": sum(len(q.get(k, [])) for k in ("add", "cut", "new", "exit")) if q.get("prev_report") else None,
             "decomp": len(dec[-1]["decomp"]["sectors"]) if dec else None, "mix-see": len((x.get("mix") or {}).get("items", [])),
             "np": x["key"] in np_ok}
        out["inst"][x["label"]] = e
    return out


def judge(res, exp, width):
    f = []
    if res["errs"]:
        f.append(f"JS 錯誤：{res['errs'][:3]}")
    if width <= 420 and res["sw"] > res["cw"] + 1:
        f.append(f"整頁橫向捲動（scrollWidth {res['sw']} > {res['cw']}）")
    if res["wide"]:
        f.append(f"有元素超出視窗右邊：{res['wide']}")
    views = res.get("views") or []
    if len(views) != exp["n_inst"]:
        f.append(f"切了 {len(views)} 家機構（應有 {exp['n_inst']} 家）")
    # 頁面級的圖（科技股大跌 2 張、跨機構三張）看第一個畫面
    pg = res.get("page") or {"charts": []}
    ids = [c["id"] for c in pg["charts"]]
    for cid, n in PAGE_LEVEL.items():
        if ids.count(cid) != n:
            f.append(f"頁面級的圖 {cid} 有 {ids.count(cid)} 張（應有 {n}）")
    if exp["scale_hollow"] != exp["cross_hollow"] or exp["scale_solid"] != exp["cross_solid"]:
        f.append(f"JSON 層：規模排名與跨機構規模的實心／空心分法不同（排名 {exp['scale_hollow']}／{exp['scale_solid']}；跨機構 {exp['cross_hollow']}／{exp['cross_solid']}）")
    ca = [c for c in pg["charts"] if c["id"] == "cross-aum"]
    if ca and (sorted(ca[0]["hollowRows"]) != exp["cross_hollow"] or sorted(ca[0]["solidRows"]) != exp["cross_solid"]):
        f.append(f"cross-aum 的空心列 {ca[0]['hollowRows']}／實心列 {ca[0]['solidRows']} 和 JSON 不同（空心應 {exp['cross_hollow']}）")
    crash = [c for c in pg["charts"] if c["id"] == "crash"]
    for c, want in zip(crash, exp["crash"]):
        if c["rows"] != want:
            f.append(f"科技股大跌 {c['period']} 圖有 {c['rows']} 列（JSON 有 {want} 列）")
        if c["marks"] < 8:
            f.append(f"科技股大跌 {c['period']} 圖標記只有 {c['marks']} 個")
        if c["trs"] != want:
            f.append(f"科技股大跌 {c['period']}「看數字」裡的原表有 {c['trs']} 列（JSON 有 {want} 列）")
    for v in views:
        e = exp["inst"].get(v["lab"].replace("（前 SAC）", "").strip()) or next((x for k, x in exp["inst"].items() if k.split("（")[0] == v["lab"].split("（")[0]), None)
        if e is None:
            f.append(f"{v['lab']}：JSON 裡找不到這家")
            continue
        by = {}
        for c in v["charts"]:
            by.setdefault(c["id"], []).append(c)
        want = list(PER_INST) + (["np-mk"] if e["np"] else [])
        for cid in want:
            if cid not in by:
                f.append(f"{v['lab']}：缺圖 {cid}")
        if not e["np"] and "np-mk" in by:
            f.append(f"{v['lab']}：沒有公開基金卻畫了 np-mk")
        if v["persistBad"]:
            f.append(f"{v['lab']}：限制框沒有收在預設關閉的限制點開處（摘要不對，或被別的點開藏住）：{v['persistBad']}")
        if not v["persistN"]:
            f.append(f"{v['lab']}：找不到任何常駐限制（.prof-persist）")
        for cid, cs in by.items():
            for c in cs:
                tag = f"{v['lab']}／{cid}{('／' + c['period']) if c['period'] else ''}"
                if not c["visible"]:
                    f.append(f"{tag}：圖沒有顯示（高度 0）")
                if c["rows"] < 1 or c["marks"] < 1:
                    f.append(f"{tag}：列 {c['rows']}、標記 {c['marks']}")
                if c["hover"] is None or not c["hover"]["shown"] or not re.search(r"\d", c["hover"]["text"]):
                    f.append(f"{tag}：滑過沒有出現含數字的提示框 {c['hover']}")
                if c["contrast"]["low"]:
                    f.append(f"{tag}：圖裡文字對比 < {MIN_CONTRAST}：{c['contrast']['low']}")
                if cid == "top20" and (not c["rove"] or c["rove"]["tabbable"] != 1 or not c["rove"]["moved"] or not c["rove"]["end"]):
                    f.append(f"{tag}：每張圖只有一列在 Tab 順序、方向鍵要能在列之間移動 {c['rove']}")
                if cid in ("cross", "chg-add", "chg-cut", "chg-new", "chg-exit"):
                    continue          # cross 是三張圖的外框（各張圖自己查）、chg 的四張子圖由外層 chg 查
                if not c["how"]:
                    f.append(f"{tag}：圖上面沒有「怎麼讀」")
                if c["series"] >= 2 and c["legend"] < 2:
                    f.append(f"{tag}：{c['series']} 個系列但圖例只有 {c['legend']} 項")
                if not c["details"] or not c["tables"]:
                    f.append(f"{tag}：下面沒有「看數字」或裡面沒有表")
        # 列數對 JSON
        def one(cid):
            return (by.get(cid) or [None])[0]
        for cid in ("top20", "reg-n", "reg-years", "mix-see"):
            c = one(cid)
            if c and c["rows"] != e[cid]:
                f.append(f"{v['lab']}／{cid}：{c['rows']} 列（JSON 有 {e[cid]} 列）")
        for cid in ("top20", "mix-see", "decomp", "scale-rank", "hold-sector", "np-mk"):
            c = one(cid)
            if c and c["trs"] != c["rows"]:
                f.append(f"{v['lab']}／{cid}：「看數字」原表 {c['trs']} 列 ≠ 圖 {c['rows']} 列")
        c = one("decomp")
        if c and e["decomp"] and c["rows"] != e["decomp"]:
            f.append(f"{v['lab']}／decomp：{c['rows']} 列（JSON 最新一年有 {e['decomp']} 個產業）")
        c = one("chg")
        if c and e["chg"] is not None:
            n = sum(x["rows"] for x in v["charts"] if x["id"].startswith("chg-"))
            if n != e["chg"]:
                f.append(f"{v['lab']}／chg：四張清單共 {n} 列（JSON 有 {e['chg']} 筆）")
        c = one("scale-rank")
        if c and c["rows"] != exp["n_inst"]:
            f.append(f"{v['lab']}／scale-rank：{c['rows']} 列（應有 {exp['n_inst']} 家）")
        if c and (sorted(c["hollowRows"]) != exp["scale_hollow"] or sorted(c["solidRows"]) != exp["scale_solid"]):
            f.append(f"{v['lab']}／scale-rank：空心列 {c['hollowRows']}／實心列 {c['solidRows']}（應和跨機構規模圖同一個規則：空心＝{exp['scale_hollow']}）")
        if c and (c["legend"] != 2 or "空心" not in c["howTxt"] or "實心" not in c["howTxt"] or "基金淨資產／客戶資產" not in c["legTxt"] or "其他口徑" not in c["legTxt"]):
            f.append(f"{v['lab']}／scale-rank：圖例或「怎麼讀」沒寫明實心／空心（圖例 {c['legend']} 項：{c['legTxt'][:40]}）")
    k = res.get("click") or {}
    if not k.get("ok") or not k.get("pressedRow") or not k.get("chip", "").startswith(k.get("name", "\0")) or not (0 < k.get("filtered", 0) < k.get("total", 0)) or k.get("after") != "全部":
        f.append(f"點產業長條沒有篩持股明細／再點沒有取消：{k}")
    return f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium")
        return 2
    local, pub = root / "dashboard.html", root / "docs" / "index.html"
    if not local.exists() or not pub.exists() or not (root / "data" / "inst13f" / "profiles.json").exists():
        print(f"SKIP：{root} 沒有建好的 dashboard.html／docs/index.html 或 data/inst13f/profiles.json")
        return 2
    exp = expected(root)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_vizprof_"))
    results, srv = [], None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(T._Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src_local, src_pub = local.read_text(encoding="utf-8"), pub.read_text(encoding="utf-8")
        probe = with_lim(PROBE).replace("__MIN_CONTRAST__", str(MIN_CONTRAST))
        jobs = []
        for mode in ("file", "http"):
            for theme in THEMES:
                if mode == "file":
                    page = tmp / f"local_{theme}.html"
                    page.write_text(T.inject(src_local, theme, probe), encoding="utf-8")
                    url = page.as_uri()
                else:
                    page = site / f"probe_{theme}.html"
                    page.write_text(T.inject(src_pub, theme, probe), encoding="utf-8")
                    url = f"http://127.0.0.1:{port}/{page.name}"
                for w in WIDTHS:
                    jobs.append((f"{mode} {w}px {theme}", url, w, tmp / f"prof_{mode}_{theme}_{w}", theme))

        def work(j):
            name, url, w, prof, theme = j
            res, err = run_chrome(chrome, url, w, prof)
            return j, res, err

        with cf.ThreadPoolExecutor(max_workers=4) as ex:
            for j, res, err in ex.map(work, jobs):
                name, _, w, _, theme = j
                if res is None:
                    results.append((name, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                    print(f"  FAIL {name}：沒有結果")
                    continue
                fl = judge(res, exp, w)
                if theme == "dark" and res["bodyL"] > 0.2:
                    fl.append("暗色主題沒有生效（背景太亮）")
                if theme == "light" and res["bodyL"] < 0.5:
                    fl.append("亮色主題沒有生效（背景太暗）")
                n_charts = sum(len(v["charts"]) for v in res["views"])
                mins = min([c["contrast"]["min"] for v in res["views"] for c in v["charts"]] or [99])
                results.append((name, fl))
                print(("  PASS " if not fl else "  FAIL ") + f"{name}：{len(res['views'])} 家機構、共 {n_charts} 張圖（含頁面級）、圖內文字最低對比 {mins:.2f}、頁寬 {res['sw']}／{res['cw']}"
                      + ("" if not fl else "  ← " + "；".join(fl[:6]) + (f"（還有 {len(fl) - 6} 項）" if len(fl) > 6 else "")))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, fl in results if fl]
    if bad:
        print(f"VIZ PROF WEB TEST FAILED（{len(bad)}／{len(results)}）：{bad}")
        return 1
    print(f"VIZ PROF WEB TEST PASSED（{len(results)} 項：file／http × 390／1280 × 亮／暗；11 家機構逐一切換）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
