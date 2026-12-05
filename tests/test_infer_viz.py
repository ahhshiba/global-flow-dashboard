#!/usr/bin/env python3
"""網頁測試（2026-11-28，規格 R）：「推論」分頁的圖（web/js/28v-infer-viz.js）在 file／http、390／1280、亮／暗下：
  13 張圖（data-viz＝0、1a、1b、1c、2a、2b、2c、3a、3b、4a、5a、5b、5c）都在、SVG 標記數量有下限、≥ 2 個系列的圖有圖例（≥ 2 項）、
  每張圖有常駐的「怎麼讀這張圖」、有表格替代（「看數字」點開後看得到表格）、有「看到什麼」；
  滑過會出現數值（熱圖格子、長條、折線各測一次：#tip 出現而且有數字）；沒有 JS 錯誤；整頁不橫捲；文字對比足夠（沿用 tests/test_news_tab.py 的探針）；
  限制（分頁最上面的限制、推論 1／3／4 的「反例與限制」是橘色框，2026-12-05 起收在預設關閉的點開處、點開看得到；檢定 A／B 的 .it-lim 不是橘色，照舊常駐）。
另外檢查圖用的資料（docs/data/infer.json 的 viz 鍵）和既有結果對得上：散布圖的 r 等於 tests.json 檢定 A 那一組的 r；
檢定 B 分組的年份與相對報酬等於 tests.json 主要檢定的明細；三個案例窗口終點的值等於 tests.json 案例的 rel。

用法：python3 tests/test_infer_viz.py [--root 專案根目錄]   （先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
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

BASE = T._BASE_PROBE
READY_OLD = ('var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));')
POLL_OLD = "if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }"
assert READY_OLD in BASE and POLL_OLD in BASE

FIGS = ["0", "1a", "1b", "1c", "2a", "2b", "2c", "3a", "3b", "4a", "5a", "5b", "5c"]
# 每張圖的 SVG 標記與下限
MARKS = {"0": ("rect.ivz-ov-bar", 7), "1a": ("g.ivz-cell", 500), "1b": ("circle.ivz-db-a, circle.ivz-db-b", 20), "1c": ("svg.ivz-svg g rect", 22),
         "2a": ("rect.ivz-dens", 50), "2b": ("rect.ivz-llbar", 100), "2c": ("rect.ivz-nullbar", 15), "3a": ("path.ivz-fgline", 5),
         "3b": ("circle.ivz-dot", 8), "4a": ("circle.ivz-now", 13), "5a": ("rect.it-bar", 20), "5b": ("circle.ivz-yrdot", 60), "5c": ("path.ivz-fgline", 5)}
LEGEND = {"1a", "1b", "1c", "2b", "3a", "3b", "4a", "5c"}      # 兩個系列以上的圖：要有圖例
HOVER = {"heat": ('[data-viz="1a"] rect.ivz-hit', 0), "bar": ('[data-viz="1c"] rect.ivz-hit', 3), "line": ('[data-viz="3a"] rect.ivz-hit', 2)}

STAGE = r"""
  function stage() {
    var tab = document.getElementById("tab-infer");
    var vis = function (e) { return !!(e && !e.closest("details") && e.getClientRects().length); };
    var X = window.__viz = { figs: {}, hover: {}, limits: {} };
    var FIGS = __FIGS__, MARKS = __MARKS__, HOVER = __HOVER__;
    FIGS.forEach(function (id) {
      var f = tab.querySelector('figure.ivz[data-viz="' + id + '"]');
      if (!f) { X.figs[id] = null; return; }
      var how = f.querySelector(".ivz-how"), seen = f.querySelector(".ivz-seen, .it-seen");
      X.figs[id] = { how: vis(how) ? how.textContent.length : 0, seen: vis(seen) ? seen.textContent.length : 0,
        marks: f.querySelectorAll(MARKS[id][0]).length, legend: Array.prototype.filter.call(f.querySelectorAll(".ivz-legend .ivz-lg"), vis).length,
        details: !!f.querySelector(":scope > details.more"), svgVis: Array.prototype.some.call(f.querySelectorAll("svg"), vis) };
    });
    Object.keys(HOVER).forEach(function (k) {
      var el = tab.querySelectorAll(HOVER[k][0])[HOVER[k][1]];
      var tip = document.getElementById("tip");
      if (!el || !tip) { X.hover[k] = "沒有可滑過的標記"; return; }
      tip.hidden = true;
      var b = el.getBoundingClientRect();
      var ev = new PointerEvent("pointermove", { bubbles: true, clientX: b.left + b.width / 2, clientY: b.top + b.height / 2 });
      el.dispatchEvent(ev);
      X.hover[k] = tip.hidden ? "提示沒有出現" : tip.textContent;
      el.dispatchEvent(new PointerEvent("pointerleave", { bubbles: true }));
    });
    // 2026-12-05 擁有者「橘色的東西都先隱藏」：分頁最上面的限制與各卡的「反例與限制」是橘色框（.ces-warn），改收在預設關閉的 details.lim-fold、
    // 摘要＝框開頭的粗體字／小標、點開看得到；改前 vis()＝常駐。.it-lim（不是橘色）照舊常駐
    var top = tab.querySelector(".inf-top");
    X.limits.top = limShown(top) && limFold(top).firstElementChild.textContent === "先看限制";
    ["moves", "lead", "now"].forEach(function (id) { var c = document.getElementById("inf-" + id); var l = c && c.querySelector(".inf-limits"); X.limits[id] = !!(l && limShown(l) && limFold(l).firstElementChild.textContent === "反例與限制"); });
    var lims = tab.querySelectorAll(".it-lim");
    X.limits.itA = lims.length > 0 && vis(lims[0]);
    X.limits.itB = lims.length > 1 && vis(lims[1]);
    var vr = tab.querySelector(".inf-vizreg");      // 在分頁最上面的限制框裡：框要合新規則、點開後看得到
    X.vizreg = !!(vr && top && top.contains(vr) && limShown(top) && vr.getClientRects().length);
    // 2026-11-30：檢定 B「反方向不檢定，只是描述。」後面緊接的常駐說明（每個含這句話的 li 各一個）
    X.rev = Array.prototype.filter.call(tab.querySelectorAll(".it-revnote"), vis).map(function (e) { return e.parentNode.textContent; });
    limOpenAll(tab);
    setTimeout(function () {
      FIGS.forEach(function (id) {
        var f = tab.querySelector('figure.ivz[data-viz="' + id + '"]');
        if (!f || !X.figs[id]) return;
        var d = f.querySelector(":scope > details.more");
        var t = d ? d.querySelector("table") : null;
        X.figs[id].table = !!(t && t.getClientRects().length && t.querySelectorAll("tbody tr").length);
      });
      setTimeout(finish, 400);
    }, 400);
  }"""


def make_probe():
    st = STAGE.replace("__FIGS__", json.dumps(FIGS)).replace("__MARKS__", json.dumps(MARKS)).replace("__HOVER__", json.dumps(HOVER))
    p = BASE.replace('"#news"', '"#infer"').replace('document.getElementById("tab-news")', 'document.getElementById("tab-infer")')
    p = p.replace(READY_OLD, 'var ready = tab && !tab.hidden && (tab.querySelectorAll("figure.ivz").length >= 13 && tab.querySelectorAll("figure.ivz svg").length >= 40 || tab.querySelector(".empty:not(.loading)"));')
    p = p.replace("hidden: tab ? tab.hidden : null", "hidden: tab ? tab.hidden : null, viz: window.__viz || {}")
    return with_lim(p).replace(POLL_OLD, "if (ready || Date.now() - t0 > 25000) setTimeout(stage, 600); else setTimeout(poll, 100);\n  }" + st)


PROBE = make_probe()
REV_WANT = []      # data_checks 從 tests.json 填：[(含「反方向不檢定」的描述, 各家自己的檢定數)]，judge 用來比對頁面上的常駐說明


def judge(res):
    f = []
    if res["errs"]:
        f.append(f"JS 錯誤：{res['errs'][:3]}")
    if res["hidden"] is not False:
        f.append("推論分頁沒有顯示")
    if res["sw"] > res["cw"] + 1:
        f.append(f"整頁有橫向捲動（scrollWidth {res['sw']} > {res['cw']}）")
    if res["wide"]:
        f.append(f"有元素超出視窗右邊：{res['wide']}")
    if res["low"]:
        f.append(f"對比不足：{res['low']}")
    X = res.get("viz") or {}
    F = X.get("figs") or {}
    for fid in FIGS:
        o = F.get(fid)
        if not o:
            f.append(f"圖 {fid} 不在頁面上")
            continue
        if o["how"] < 20:
            f.append(f"圖 {fid} 沒有常駐的「怎麼讀這張圖」")
        if o["seen"] < 15:
            f.append(f"圖 {fid} 沒有常駐的「看到什麼」")
        if o["marks"] < MARKS[fid][1]:
            f.append(f"圖 {fid} 的標記 {MARKS[fid][0]} 只有 {o['marks']} 個（下限 {MARKS[fid][1]}）")
        if fid in LEGEND and o["legend"] < 2:
            f.append(f"圖 {fid} 有兩個以上的系列，圖例只有 {o['legend']} 項")
        if not o["details"] or not o.get("table"):
            f.append(f"圖 {fid} 沒有「看數字」的表格替代（點開後看得到）")
        if not o["svgVis"]:
            f.append(f"圖 {fid} 的 SVG 看不到")
    for k, v in (X.get("hover") or {}).items():
        if not v or "沒有" in v[:12] or "提示沒有出現" in v or not any(ch.isdigit() for ch in v):
            f.append(f"滑過（{k}）沒有顯示數值：{(v or '')[:40]}")
    if len(X.get("hover") or {}) != 3:
        f.append("滑過測試沒有跑完三種（熱圖、長條、折線）")
    L = X.get("limits") or {}
    for k in ("top", "moves", "lead", "now", "itA", "itB"):
        if not L.get(k):
            f.append(f"限制沒有收在預設關閉的限制點開處或點開看不到（橘色框）／沒有常駐（.it-lim）：{k}")
    if not X.get("vizreg"):
        f.append("圖用資料（只為呈現）的說明沒有在分頁最上面的「先看限制」點開處")
    got = X.get("rev") or []
    if not REV_WANT or len(got) != len(REV_WANT):
        f.append(f"檢定 B「反方向不檢定」後面的常駐說明有 {len(got)} 個（tests.json 裡有 {len(REV_WANT)} 句）")
    for txt, (_, n) in zip(got, REV_WANT):
        tag = "反方向不檢定，只是描述。"
        note = f"反方向沒有事前登記檢定；這是看到結果之後，才從所有次要檢定（各家機構自己的，加上幾個合計版本）裡挑出最極端的一個。事後才看到的方向不能當成「跟它反著做」的依據，要另外登記、用之後的新資料才能檢驗。"
        i = txt.find(tag)
        if i < 0 or txt[i + len(tag):].strip() != note:
            f.append(f"常駐說明沒有緊接在「{tag}」後面或文字不對：{txt[-80:]!r}")
        if i >= 0 and "運氣範圍內" in txt[i + len(tag):]:
            f.append("這句常駐說明不可以出現「運氣範圍內」（資料不支持這個說法）")
    return f


def data_checks(root):
    """圖用的新鍵和既有結果對得上（只讀 docs/data）。"""
    f = []
    S = json.loads((root / "docs" / "data" / "infer.json").read_text(encoding="utf-8"))
    TT = json.loads((root / "docs" / "data" / "infer_tests.json").read_text(encoding="utf-8"))
    V = S.get("viz") or {}
    VT = V.get("tests") or {}
    REV_WANT[:] = [(t, sum(1 for x in tests if str(x["id"]).startswith("inst_"))) for blk in (TT["B"], TT["B"].get("ext") or {}) for tests in [blk.get("tests") or []]
                   for t in blk.get("seen", []) if "反方向不檢定" in t]
    if not VT:
        return [f"viz.tests 是空的：{V.get('tests_why')}"]
    sc = VT["scatter"]
    cell = next(c for c in TT["A"]["cells"] if c["id"] == sc["group"])
    if sc["k_m1"]["r"] != cell["hyp"]["H1"]["r"] or sc["k_m1"]["n"] != cell["hyp"]["H1"]["n"]:
        f.append(f"散布圖（k = −1）的 r／n {sc['k_m1']['r']}／{sc['k_m1']['n']} 和檢定 A 的 {cell['hyp']['H1']['r']}／{cell['hyp']['H1']['n']} 不同")
    if abs(sc["k_p1"]["r"] - cell["hyp"]["H2"]["r"]) > 1e-12 or sc["k_p1"]["n"] != cell["hyp"]["H2"]["n"]:
        f.append(f"散布圖（k = +1）的 r／n 和檢定 A 的 H2 不同：{sc['k_p1']['r']} vs {cell['hyp']['H2']['r']}")
    G = VT["b_groups"]
    main = TT["B"]["tests"][0]
    if [y["year"] for y in G["years"]] != main["years"]:
        f.append("檢定 B 分組的年份和主要檢定不同")
    for y, d in zip(G["years"], main["detail"]):
        order = sorted(range(len(d["sectors"])), key=lambda i: (-d["active"][i], i))
        top = sum(d["rel"][i] for i in order[:3]) / 3
        if abs(top - y["top_rel"]) > 1e-9 or y["top"] != [d["sectors"][i] for i in order[:3]]:
            f.append(f"檢定 B 分組 {y['year']} 年的前三名和 tests.json 明細重算不同")
            break
    rel = {(cs["id"], it.get("sector")): it.get("rel") for cs in TT["B"]["cases"] for it in cs["items"] if it.get("rel") is not None}
    for cs in VT["b_cases"]["cases"]:
        for ln in cs["lines"]:
            want = rel.get((cs["id"], ln["sector"]))
            end = ln["pts"][-1]
            if want is None or end[0] != ln["win"][1] or abs(end[1] - want) > 1e-9 or abs(ln["rel"] - want) > 1e-12:
                f.append(f"案例 {cs['id']} {ln['sector']} 窗口終點 {end} 和 tests.json 的 rel {want} 不同")
    for k, q in V["lead_null"].items():
        if q["n"] and not (q["q05"] <= q["q50"] <= q["q95"]):
            f.append(f"推論 3 隨機對照百分位順序錯：{k}")
    M = S["moves"]["corr_test"]
    for x in M["rows"]:
        nd = V["bh_need"]["rows"].get(x["id"])
        if (x["p"] is None) != (nd is None):
            f.append(f"BH 要多一致：{x['id']} 有沒有檢定和 corr_test 不同")
        elif nd and nd["need"] is not None and nd["need"] <= x["k"] and not x["bh"]:
            f.append(f"BH 要多一致：{x['id']} 目前 k＝{x['k']} 已達需要的 {nd['need']}，但 corr_test 說沒成立")
    return f


def main():
    root = pathlib.Path(sys.argv[sys.argv.index("--root") + 1]).resolve() if "--root" in sys.argv else T.ROOT
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium")
        return 2
    local, pub = root / "dashboard.html", root / "docs" / "index.html"
    if not local.exists() or not pub.exists() or not (root / "docs" / "data" / "infer.json").exists():
        print("SKIP：沒有建好的 dashboard.html 或 docs/（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    results = []
    dc = data_checks(root)
    results.append(("圖用資料對帳", dc))
    print(("  PASS " if not dc else "  FAIL ") + "圖用資料對帳" + ("" if not dc else "  ← " + "；".join(dc)))
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_inferviz_"))
    srv = None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(T._Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src = {"file": local.read_text(encoding="utf-8"), "http": pub.read_text(encoding="utf-8")}
        for mode in ("file", "http"):
            for theme in T.THEMES:
                name_ = f"inferviz_{mode}_{theme}.html"
                page = (tmp if mode == "file" else site) / name_
                page.write_text(T.inject(src[mode], theme, PROBE), encoding="utf-8")
                url = page.as_uri() if mode == "file" else f"http://127.0.0.1:{port}/{name_}"
                for w in T.WIDTHS:
                    res, err = T.run_chrome(chrome, url, w, tmp / f"p_{name_}_{w}")
                    label = f"推論圖 {mode} {w}px {theme}"
                    if res is None:
                        results.append((label, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                        print(f"  FAIL {label}：沒有探針結果")
                        continue
                    f = judge(res)
                    if theme == "dark" and res["bodyL"] > 0.2:
                        f.append("暗色主題沒有生效")
                    if theme == "light" and res["bodyL"] < 0.5:
                        f.append("亮色主題沒有生效")
                    results.append((label, f))
                    F = (res.get("viz") or {}).get("figs") or {}
                    print(("  PASS " if not f else "  FAIL ") + f"{label}：圖 {sum(1 for x in F.values() if x)}／{len(FIGS)} 張、"
                          f"標記 {', '.join(f'{k}={v[chr(109) + 'arks']}' for k, v in F.items() if v)}；檢查文字 {res['checked']} 個、"
                          f"最低對比 一般 {res['minMain']:.2f}／全部 {res['minAny']:.2f}、頁寬 {res['sw']}／{res['cw']}" + ("" if not f else "  ← " + "；".join(f)))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, f in results if f]
    if bad:
        print(f"INFER VIZ TEST FAILED（{len(bad)}／{len(results)}）：{bad}")
        return 1
    print(f"INFER VIZ TEST PASSED（{len(results)} 項：資料對帳＋file／http × 390／1280 × 亮／暗）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
