#!/usr/bin/env python3
"""網頁測試（2026-11-28，規格 S 的 S3 組：沙盤推演各檢視加圖表）。
每張新圖（用 data-viz 屬性定位）在 file／http × 390／1280 × 亮／暗下檢查：
  存在、SVG 標記數量有下限、≥ 2 個系列有圖例、有「怎麼讀」「看到什麼」與「看數字」（點開前後原表列數一樣、等於資料裡的筆數）、
  滑過（pointermove）與鍵盤聚焦都會出現含數字的提示框、沒有 JS 錯誤、390px 整頁不橫捲、圖裡圖外的文字對比 ≥ 4.5、
  原本常駐的說明不在 <details> 裡；橘色的範圍說明（.rg-note）與「先看這個」（.fc-banner）2026-12-05 起收在預設關閉的 lim-fold 裡、點開後看得到。
探針沿用 tests/test_news_tab.py 的做法（注入 <head>、--dump-dom、讀 <pre id="__probe">）。圖的數字與表對得上由 JSON 逐筆比對（見 expected_points）。

用法：python3 tests/test_viz_scn.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器或沒有建好的頁面（沒有測）。
"""
import argparse
import concurrent.futures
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
from limfold_js import with_lim     # noqa: E402

WIDTHS = (390, 1280)
THEMES = ("light", "dark")
MIN_TEXT = 4.5
# 每個檢視要有的圖（data-viz）
VIEWS = {
    "scenario": ["rg-range", "rl-score", "rl-calib", "mc-rpss", "sc-wave", "sc-cases", "sc-wf"],
    "ledger": ["fc-cred", "fc-live", "fc-fill", "fc-recent"],
    "playbook": ["pb-fdr"],
}
# 「看數字」裡原表的列選擇器；常駐元素（要存在、且不在 <details> 裡，相對於圖所在的卡片）
ROWSEL = {"rg-range": ".rg-row", "mc-rpss": ".mc-table tbody tr"}
KEEP = {
    "rg-range": [".rg-note", ".card-sub", "p.note"],
    "rl-score": [".rl-rows .rl-row .pill", ".card-sub"], "rl-calib": [".rl-rows .rl-row .pill", ".card-sub"],
    "mc-rpss": [".mc-tag", ".mc-range", "p.note"],
    "sc-wave": ["p.note"], "sc-cases": [".stat-tiles", "p.note"], "sc-wf": ["ul.finds", "p.note"],
    "fc-cred": [".fc-banner", ".card-sub"], "fc-live": [".card-sub"], "fc-fill": [".card-sub", "p.note"], "fc-recent": [".card-sub"],
    "pb-fdr": ["p.note", ".card-sub"],
}
# 2026-12-05 擁有者「橘色的東西都先隱藏」：KEEP 裡這幾個是橘色框（.sc-banner.t-meh），改成要收在預設關閉的 details.lim-fold 裡、
# 摘要正確、外面沒有別的 <details>、點開後看得到（web/js/89-limfold.js；規則見 tests/limfold_js.py）
LIMKEEP = [".rg-note", ".fc-banner"]

PROBE = r"""<script>
(function () {
  var errs = window.__errs = [];
  window.addEventListener("error", function (e) { errs.push("error: " + (e.message || e.type) + " @" + (e.filename || "") + ":" + (e.lineno || "")); }, true);
  window.addEventListener("unhandledrejection", function (e) { errs.push("rejection: " + ((e.reason && e.reason.message) || e.reason)); });
  var ce = console.error;
  console.error = function () { errs.push("console.error: " + Array.prototype.map.call(arguments, String).join(" ")); return ce.apply(console, arguments); };
  document.documentElement.setAttribute("data-theme", "__THEME__");
  try { localStorage.clear(); } catch (e) {}
  try { history.replaceState(null, "", "#__VIEW__"); } catch (e) { location.hash = "#__VIEW__"; }
  document.addEventListener("DOMContentLoaded", function () { document.documentElement.classList.remove("gfd-locked"); });
  var IDS = __IDS__, ROWSEL = __ROWSEL__, KEEP = __KEEP__, LIMKEEP = __LIMKEEP__;
  function lum(c) {
    var m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    var p = m[1].split(",").map(function (x) { return parseFloat(x); });
    var f = function (v) { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return { L: 0.2126 * f(p[0]) + 0.7152 * f(p[1]) + 0.0722 * f(p[2]), a: p.length > 3 ? p[3] : 1 };
  }
  function bgOf(el) {
    for (var e = el; e; e = e.parentElement) {
      var l = lum(getComputedStyle(e).backgroundColor);
      if (l && l.a > 0.5) return l.L;
    }
    return lum(getComputedStyle(document.body).backgroundColor).L;
  }
  function ratio(a, b) { var x = Math.max(a, b), y = Math.min(a, b); return (x + 0.05) / (y + 0.05); }
  function ptr(type, el) {
    var b = el.getBoundingClientRect();
    el.dispatchEvent(new PointerEvent(type, { bubbles: true, clientX: b.left + Math.min(b.width / 2, 200), clientY: b.top + b.height / 2 }));
  }
  function check(id) {
    var fig = document.querySelector('[data-viz="' + id + '"]');
    var o = { id: id, found: !!fig };
    if (!fig) return o;
    var svg = fig.querySelector("svg");
    o.svg = !!svg;
    o.svgW = svg ? Math.round(svg.getBoundingClientRect().width) : 0;
    o.hits = fig.querySelectorAll("svg .hit").length;
    o.marks = fig.querySelectorAll("svg circle, svg path, svg rect:not(.hit):not(.scv-bg)").length;
    o.legend = fig.querySelectorAll(".scv-legend .scv-lg").length;
    o.swatch = fig.querySelectorAll(".scv-legend .scv-sw").length;
    var rd = fig.querySelector(".scv-read"), se = fig.querySelector(".scv-see"), sm = fig.querySelector("details.more > summary");
    o.read = rd ? rd.textContent.length : 0; o.readHas = !!rd && rd.textContent.indexOf("怎麼讀") >= 0;
    o.see = se ? se.textContent.length : 0; o.seeHas = !!se && se.textContent.indexOf("看到什麼") >= 0;
    o.summary = sm ? sm.textContent : "";
    // 看數字：點開前後原表列數
    var det = fig.querySelector("details.more");
    var sel = ROWSEL[id] || "table tbody tr";
    o.rowsClosed = det ? det.querySelectorAll(sel).length : -1;
    if (det) det.open = true;
    o.rowsOpen = det ? det.querySelectorAll(sel).length : -1;
    // 常駐元素不在 <details> 裡
    var card = fig.closest(".card");
    o.keepBad = [];
    (KEEP[id] || []).forEach(function (s) {
      var els = card ? card.querySelectorAll(s) : [];
      if (!els.length) { o.keepBad.push(s + "（找不到）"); return; }
      Array.prototype.forEach.call(els, function (e) {
        if (LIMKEEP.indexOf(s) >= 0) { if (!limShown(e)) o.keepBad.push(s + "（橘色框沒有收在預設關閉、摘要正確的 lim-fold 裡，或點開後看不到）"); }
        else if (e.closest("details")) o.keepBad.push(s + "（在 <details> 裡）");
      });
    });
    // 滑過與聚焦都要出現含數字的提示框
    var tip = document.getElementById("tip");
    var hits = Array.prototype.slice.call(fig.querySelectorAll("svg .hit"));
    var h1 = hits.filter(function (x) { return /\d/.test(x.getAttribute("aria-label") || ""); })[0] || hits[0];
    o.tipHover = ""; o.tipFocus = ""; o.tipGone = null;
    if (h1) {
      h1.scrollIntoView({ block: "center" });
      ptr("pointermove", h1);
      o.tipHover = tip.hidden ? "" : tip.textContent;
      ptr("pointerleave", h1);
      o.tipGone = tip.hidden;
      h1.focus();
      o.tipFocus = tip.hidden ? "" : tip.textContent;
      h1.blur();
      o.aria = h1.getAttribute("aria-label");
      o.tabindex = h1.getAttribute("tabindex");
    }
    // 文字對比（圖外的說明文字與圖裡的 SVG 文字）
    o.low = []; o.checked = 0; o.minC = 99;
    var els = fig.querySelectorAll("p, summary, .scv-lg, h4, svg text");
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      if (!el.getClientRects().length) continue;
      var cs = getComputedStyle(el);
      if (cs.visibility === "hidden" || cs.display === "none") continue;
      if (el.tagName !== "text" && !Array.prototype.some.call(el.childNodes, function (n) { return n.nodeType === 3 && n.textContent.trim(); }) && !el.querySelector("b")) continue;
      var fg = lum(el.tagName === "text" ? cs.fill : cs.color); if (!fg) continue;
      var r = ratio(fg.L, bgOf(el));
      o.checked++; o.minC = Math.min(o.minC, r);
      if (r < __MIN__ && o.low.length < 5) o.low.push(el.tagName + "." + (el.getAttribute("class") || "") + " " + r.toFixed(2) + " 「" + el.textContent.trim().slice(0, 16) + "」");
    }
    // 超出視窗右邊又不在可橫捲容器裡的元素
    o.wide = [];
    var all = fig.querySelectorAll("*");
    for (var j = 0; j < all.length && o.wide.length < 4; j++) {
      var rc = all[j].getBoundingClientRect();
      if (rc.right <= window.innerWidth + 1 || !rc.width) continue;
      var inScroll = false;
      for (var p = all[j].parentElement; p && p !== fig; p = p.parentElement) {
        var ox = getComputedStyle(p).overflowX;
        if (ox === "auto" || ox === "scroll" || ox === "hidden") { inScroll = true; break; }
      }
      if (!inScroll) o.wide.push(all[j].tagName + "." + (all[j].getAttribute("class") || "") + " right=" + Math.round(rc.right));
    }
    // 圖上第一個資料點的位置資訊（對照 JSON 用）：每個 .hit 的 aria-label
    o.labels = hits.slice(0, 400).map(function (x) { return x.getAttribute("aria-label"); });
    return o;
  }
  function finish() {
    var out = { errs: errs, w: window.innerWidth, sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth), cw: document.documentElement.clientWidth,
      bodyL: lum(getComputedStyle(document.body).backgroundColor).L, figs: IDS.map(check) };
    var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  var t0 = Date.now();
  function poll() {
    var all = IDS.every(function (id) { var f = document.querySelector('[data-viz="' + id + '"]'); return f && f.querySelector("svg"); });
    if (all || Date.now() - t0 > 20000) setTimeout(finish, 900); else setTimeout(poll, 100);
  }
  window.addEventListener("load", function () { setTimeout(poll, 50); });
})();
</script>
"""


def build_probe(view):
    return (with_lim(PROBE).replace("__VIEW__", view).replace("__LIMKEEP__", json.dumps(LIMKEEP)).replace("__IDS__", json.dumps(VIEWS[view])).replace("__ROWSEL__", json.dumps(ROWSEL))
            .replace("__KEEP__", json.dumps(KEEP)).replace("__MIN__", str(MIN_TEXT)))


def load_expect(root):
    """從 JSON 算出各圖的原表應有列數（點開「看數字」後要一樣）與要核對的點。"""
    S = json.loads((root / "docs" / "data" / "scenario.json").read_text(encoding="utf-8"))
    P = json.loads((root / "docs" / "data" / "playbook.json").read_text(encoding="utf-8"))
    R = (S.get("sc_ledger") or {}).get("range") or {}
    hz = 3 if 3 in S["horizons"] else S["horizons"][0]
    rc = (S.get("reliability") or {}).get("chain") or {}
    M = (S.get("sc_ledger") or {}).get("methods_card") or {}
    F = S["forecast"]
    meth = ["ensemble", "ridge", "knn", "avg", "momentum"]
    wf = sum(1 for k in meth for x in S["horizons"] if S["backtest"][str(x)].get(k))
    cred = sum(1 for x in F["horizons"] if (F.get("backtest") or {}).get(str(x["h"])) and isinstance(F["backtest"][str(x["h"])].get("dir"), (int, float)))
    return {
        "rg-range": (sum(1 for r in R.get("rows", []) if r["h"] == hz),) * 2,
        "rl-score": (3, 4), "rl-calib": (len(rc.get("bins", [])),) * 2,
        "mc-rpss": (len(M.get("rows", [])) + (1 if M.get("range") else 0),) * 2,
        "sc-wave": (len(S["wave"]),) * 2, "sc-cases": (len(S["cases"]),) * 2, "sc-wf": (wf,) * 2,
        "fc-cred": (cred,) * 2, "fc-live": (len(F["horizons"]),) * 2, "fc-fill": (len(F["horizons"]),) * 2, "fc-recent": (len(F["recent"]),) * 2,
        "pb-fdr": (len(P["stats"]["buckets"]),) * 2,
    }


def judge(res, view, width, expect):
    fails = []
    if res["errs"]:
        fails.append(f"JS 錯誤：{res['errs'][:3]}")
    if width <= 390 and res["sw"] > res["cw"] + 1:
        fails.append(f"整頁有橫向捲動（scrollWidth {res['sw']} > {res['cw']}）")
    byid = {f["id"]: f for f in res["figs"]}
    for vid in VIEWS[view]:
        f = byid.get(vid)
        if not f or not f.get("found"):
            fails.append(f"{vid}：圖沒有畫出來（找不到 data-viz）")
            continue
        p = lambda m: fails.append(f"{vid}：{m}")      # noqa: E731
        if not f["svg"] or f["svgW"] < 200:
            p(f"SVG 不存在或太窄（{f['svgW']}px）")
        if f["svgW"] > width + 1:
            p(f"SVG 比視窗寬（{f['svgW']} > {width}）")
        if f["hits"] < 3:
            p(f"可互動的列只有 {f['hits']} 個（< 3）")
        if f["marks"] < max(3, f["hits"] // 2):
            p(f"SVG 標記只有 {f['marks']} 個（列數 {f['hits']}，下限 {max(3, f['hits'] // 2)}）")
        if f["legend"] < 2 or f["swatch"] < 2:
            p(f"圖例只有 {f['legend']} 項（≥ 2 個系列要有圖例）")
        if not f["readHas"] or f["read"] < 30:
            p("缺「怎麼讀這張圖」")
        if not f["seeHas"] or f["see"] < 20:
            p("缺「看到什麼」")
        if f["summary"] != "看數字" and "看數字" not in f["summary"]:
            p(f"缺「看數字」（summary＝「{f['summary']}」）")
        lo, hi = expect[vid]
        if f["rowsClosed"] != f["rowsOpen"]:
            p(f"點開「看數字」前後原表列數不一樣（{f['rowsClosed']} → {f['rowsOpen']}）")
        if not (lo <= f["rowsOpen"] <= hi):
            p(f"原表列數 {f['rowsOpen']}，資料裡應該是 {lo if lo == hi else f'{lo}～{hi}'}")
        if f["keepBad"]:
            p(f"原本常駐的內容被收進點開或不見了：{f['keepBad']}")
        if not any(c.isdigit() for c in f["tipHover"]):
            p(f"滑過沒有出現含數字的提示框（{f['tipHover'][:30]!r}）")
        if f["tipGone"] is not True:
            p("滑開後提示框沒有消失")
        if not any(c.isdigit() for c in f["tipFocus"]):
            p(f"鍵盤聚焦沒有出現含數字的提示框（{f['tipFocus'][:30]!r}）")
        if f.get("tabindex") != "0" or not f.get("aria"):
            p("互動列缺 tabindex／aria-label")
        if f["low"]:
            p(f"文字對比 < {MIN_TEXT}：{f['low']}")
        if f["wide"]:
            p(f"有元素超出視窗右邊：{f['wide']}")
    return fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT), help="專案根目錄（要有建好的 dashboard.html 與 docs/）")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium（設 GFD_CHROME 或安裝 Playwright 的 chromium_headless_shell）")
        return 2
    local, pub = root / "dashboard.html", root / "docs" / "index.html"
    if not local.exists() or not pub.exists() or not (root / "docs" / "data" / "scenario.json").exists():
        print(f"SKIP：{root} 沒有建好的 dashboard.html／docs/（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    expect = load_expect(root)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_viz_scn_"))
    jobs, results = [], []
    srv = None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(T._Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src_local, src_pub = local.read_text(encoding="utf-8"), pub.read_text(encoding="utf-8")
        for mode in ("file", "http"):
            for theme in THEMES:
                for view in VIEWS:
                    probe = build_probe(view)
                    if mode == "file":
                        page = tmp / f"local_{theme}_{view}.html"
                        page.write_text(T.inject(src_local, theme, probe), encoding="utf-8")
                        url = page.as_uri()
                    else:
                        page = site / f"probe_{theme}_{view}.html"
                        page.write_text(T.inject(src_pub, theme, probe), encoding="utf-8")
                        url = f"http://127.0.0.1:{port}/{page.name}"
                    for w in WIDTHS:
                        jobs.append((f"{mode} {w}px {theme} #{view}", url, w, view, theme, tmp / f"prof_{mode}_{theme}_{view}_{w}"))

        def run(j):
            name, url, w, view, theme, prof = j
            res, err = T.run_chrome(chrome, url, w, prof)
            return j, res, err

        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, a.jobs)) as ex:
            for j, res, err in ex.map(run, jobs):
                name, url, w, view, theme, prof = j
                if res is None:
                    results.append((name, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                    print(f"  FAIL {name}：沒有探針結果")
                    continue
                f = judge(res, view, w, expect)
                if theme == "dark" and res["bodyL"] > 0.2:
                    f.append("暗色主題沒有生效（背景太亮）")
                if theme == "light" and res["bodyL"] < 0.5:
                    f.append("亮色主題沒有生效（背景太暗）")
                results.append((name, f))
                figs = {x["id"]: x for x in res["figs"]}
                brief = "、".join(f"{k}:{figs[k].get('marks', 0)}標記/{figs[k].get('hits', 0)}列" for k in VIEWS[view] if k in figs)
                print(("  PASS " if not f else "  FAIL ") + f"{name}：{brief}、頁寬 {res['sw']}／{res['cw']}" + ("" if not f else "  ← " + "；".join(f)))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, f in results if f]
    if bad:
        print(f"VIZ SCN WEB TEST FAILED（{len(bad)}／{len(results)}）：{bad}")
        return 1
    print(f"VIZ SCN WEB TEST PASSED（{len(results)} 項：file／http × 390／1280 × 亮／暗 × {len(VIEWS)} 個檢視，共 {sum(len(v) for v in VIEWS.values())} 張圖）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
