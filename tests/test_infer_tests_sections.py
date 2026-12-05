#!/usr/bin/env python3
"""網頁測試（2026-11-27，規格 Q）：推論分頁的兩個事前登記檢定（web/js/29-infer-tests.js，window.INFER_SECTIONS 的 leadlag／rotation）
在 file／http、390／1280、亮／暗下：
  兩張卡各有圖（SVG 長條）、結果表（A：16 組 × 3 列；B：15 個檢定＋反向檢查）、等級標籤、樣本數欄、常駐限制（不在點開裡）、「一共比了幾個檢定」（2026-12-05 起是橘色框，收在預設關閉的限制點開處）、
  summary() 在 load() 之後回傳 {question, answer, grade, n}；沒有 JS 錯誤、沒有橫向捲動（點開全部打開之後也是）、文字對比足夠。
分頁骨架（#tab-infer、28-infer.js）由另一份規格做：頁面上找不到 #tab-infer 時，這支測試在頁面上建一個臨時容器（id 同名，只在測試裡），
用 card() 包起來、自己呼叫 render／summary；有 #tab-infer 時就直接打開 #infer、找分頁畫出來的兩段。探針與瀏覽器沿用 tests/test_news_tab.py。

用法：python3 tests/test_infer_tests_sections.py [--root 專案根目錄]   （先 python3 gfd.py build && python3 gfd.py build --public）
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
assert BASE.count('document.getElementById("tab-news")') == 2 and BASE.count('"#news"') == 2, "test_news_tab.py 的探針改過了？"
READY_OLD = ('var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));')
POLL_OLD = "if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }"
LOAD_OLD = 'window.addEventListener("load", function () { setTimeout(poll, 50); });'
assert READY_OLD in BASE and POLL_OLD in BASE and LOAD_OLD in BASE

SETUP = r"""
  function setup() {
    var X = window.__itx = { injected: false };
    if (document.getElementById("tab-infer")) return;
    X.injected = true;
    var ref = document.getElementById("tab-cot");
    var sec = document.createElement("section");
    sec.className = "tab"; sec.id = "tab-infer";
    ref.parentElement.insertBefore(sec, ref);
    Array.prototype.forEach.call(document.querySelectorAll("section.tab"), function (s) { s.hidden = s !== sec; });
    var list = (window.INFER_SECTIONS || []).filter(function (s) { return s.id === "leadlag" || s.id === "rotation"; })
      .sort(function (a, b) { return a.order - b.order; });
    X.registered = list.map(function (s) { return [s.id, s.order]; });
    list.forEach(function (s) {
      var c = card({ title: s.title, span: 12 });
      c.el.setAttribute("data-infer", s.id);
      sec.appendChild(c.el);
      s.render(c.body, {});
    });
  }"""

STAGE = r"""
  function stage() {
    var tab = document.getElementById("tab-infer");
    var X = window.__itx = window.__itx || {};
    var vis = function (e) { return !!(e && !e.closest("details") && e.getClientRects().length); };
    var secs = (window.INFER_SECTIONS || []).filter(function (s) { return s.id === "leadlag" || s.id === "rotation"; });
    X.nSecs = secs.length;
    X.cards = {};
    ["a", "b"].forEach(function (k) {
      var t = tab ? tab.querySelector("table.it-tab-" + k) : null;
      var root = t ? t.closest(".card") || tab : null;
      var o = X.cards[k] = { table: !!t };
      if (!root) return;
      o.rows = t.querySelectorAll("tbody tr").length;
      o.bars = root.querySelectorAll("svg.it-chart rect.it-bar").length;
      o.svg = root.querySelectorAll("svg.it-chart").length;
      o.grades = Array.prototype.filter.call(root.querySelectorAll(".it-grade"), vis).length;
      o.nCol = Array.prototype.some.call(t.querySelectorAll("thead th"), function (th) { return th.textContent.indexOf("樣本數") >= 0; });
      var nCells = Array.prototype.map.call(t.querySelectorAll("tbody tr"), function (r) { var td = r.querySelectorAll("td"); return td.length >= 7 ? td[td.length - 2].textContent : ""; });
      o.nOk = nCells.length > 0 && nCells.every(function (s) { return /^\d+$/.test(s); });
      var lim = root.querySelector(".it-lim");
      o.lim = vis(lim) ? lim.textContent : "";
      var cnt = root.querySelector(".it-count");
      // 2026-12-05 擁有者「橘色的東西都先隱藏」：「一共比了幾個檢定」是橘色框（.ces-warn），改收在預設關閉的 details.lim-fold（摘要「限制與注意事項」）、點開看得到；改前 vis(cnt)＝常駐
      o.count = limShown(cnt) ? cnt.textContent : "";
      o.seen = Array.prototype.filter.call(root.querySelectorAll(".it-seen"), vis).map(function (e) { return e.textContent.length; });
      o.post = vis(root.querySelector(".it-post"));
      o.cases = root.querySelectorAll(".it-case").length;
      // 2026-12-05 第二輪：效果大小（.it-effect）是橘色框，也收進預設關閉的 details.lim-fold（摘要＝框文字前 14 字加「…」）、點開看得到；改前 vis(effect)＝常駐
      var eff = root.querySelector(".it-effect");
      o.effect = eff && limShown(eff) ? eff.textContent : "";
      o.v1 = Array.prototype.filter.call(root.querySelectorAll(".it-v1"), vis).length;
      var bx = root.querySelector("table.it-tab-bx");
      o.extRows = bx ? bx.querySelectorAll("tbody tr").length : 0;
    });
    X.hasReady = secs.map(function (s) { return typeof s.ready === "function"; });
    var selA = tab ? tab.querySelector("select.it-sel") : null;
    if (selA && selA.options.length > 1) { selA.value = String(selA.options.length - 1); selA.dispatchEvent(new Event("change")); }
    X.selOpts = selA ? selA.options.length : 0;
    Promise.all(secs.map(function (s) { return s.ready ? s.ready() : null; })).then(function () {
      X.sum = secs.map(function (s) { return s.summary ? s.summary({}) : null; });
    }, function (e) { X.sumErr = String(e); }).then(function () {
      if (tab) limOpenAll(tab);
      X.barsAfter = tab ? tab.querySelectorAll("svg.it-chart rect.it-bar").length : 0;
      setTimeout(finish, 500);
    });
  }"""


def make_probe():
    p = BASE.replace('"#news"', '"#infer"').replace('document.getElementById("tab-news")', 'document.getElementById("tab-infer")')
    p = p.replace(READY_OLD, 'var ready = tab && !tab.hidden && ((tab.querySelector("table.it-tab-a") && tab.querySelector("table.it-tab-b") && tab.querySelectorAll("svg.it-chart").length >= 2) || tab.querySelectorAll(".it-na").length >= 2);')   # 圖在 requestAnimationFrame 才畫
    p = p.replace("hidden: tab ? tab.hidden : null", "hidden: tab ? tab.hidden : null, itx: window.__itx || {}")
    p = p.replace(LOAD_OLD, 'window.addEventListener("load", function () { setTimeout(function () { setup(); poll(); }, 50); });')
    return with_lim(p).replace(POLL_OLD, "if (ready || Date.now() - t0 > 20000) setTimeout(stage, 300); else setTimeout(poll, 100);\n  }" + SETUP + STAGE)


PROBE = make_probe()


def judge(res, data):
    f = []
    if res["errs"]:
        f.append(f"JS 錯誤：{res['errs'][:3]}")
    if res["hidden"] is not False:
        f.append("推論容器沒有顯示")
    if res["sw"] > res["cw"] + 1:
        f.append(f"整頁有橫向捲動（scrollWidth {res['sw']} > {res['cw']}）")
    if res["wide"]:
        f.append(f"有元素超出視窗右邊：{res['wide']}")
    if res["low"]:
        f.append(f"對比不足：{res['low']}")
    X = res.get("itx") or {}
    if X.get("nSecs") != 2:
        f.append(f"INFER_SECTIONS 裡 leadlag／rotation 有 {X.get('nSecs')} 個（應 2）")
    if X.get("injected") and X.get("registered") != [["leadlag", 20], ["rotation", 50]]:
        f.append(f"order 不對：{X.get('registered')}")
    want_rows = dict(a=3 * sum(1 for c in data["A"]["cells"] if c.get("hyp")), b=len(data["B"]["tests"]) + 1)
    for k in ("a", "b"):
        o = (X.get("cards") or {}).get(k) or {}
        if not o.get("table"):
            f.append(f"卡 {k.upper()} 沒有結果表")
            continue
        if o.get("rows") != want_rows[k]:
            f.append(f"卡 {k.upper()} 結果表 {o.get('rows')} 列（應 {want_rows[k]}）")
        if (o.get("svg") or 0) < 1 or (o.get("bars") or 0) < 5:
            f.append(f"卡 {k.upper()} 沒有圖（svg {o.get('svg')}、長條 {o.get('bars')}）")
        if (o.get("grades") or 0) < 2:
            f.append(f"卡 {k.upper()} 等級標籤只有 {o.get('grades')} 個")
        if not o.get("nCol") or not o.get("nOk"):
            f.append(f"卡 {k.upper()} 沒有樣本數欄或樣本數不是整數")
        for w in ("限制", "登記後的更動"):
            if w not in (o.get("lim") or ""):
                f.append(f"卡 {k.upper()} 常駐限制少了「{w}」")
        if "一共" not in (o.get("count") or "") or "檢定" not in (o.get("count") or ""):
            f.append(f"卡 {k.upper()} 沒有「一共比了幾個檢定」（要收在預設關閉的限制點開處、點開看得到）")
        if not o.get("seen") or min(o["seen"]) < 30:
            f.append(f"卡 {k.upper()} 圖旁邊沒有「看到什麼」")
    if ((X.get("cards") or {}).get("b") or {}).get("cases") != 3:
        f.append("卡 B 的會議案例不是 3 個")
    if (X.get("selOpts") or 0) < 16:
        f.append(f"卡 A 的組別選單只有 {X.get('selOpts')} 項")
    S = X.get("sum") or []
    want = {s["id"]: s["summary"] for s in data.get("sections") or []}
    if any(s != want.get(k) for s, k in zip(S, ("leadlag", "rotation"))):
        f.append("summary() 和 tests.json 的 sections[].summary 不是同一份")
    if X.get("hasReady") != [True, True]:
        f.append(f"section 沒有 ready()：{X.get('hasReady')}")
    ca, cb = (X.get("cards") or {}).get("a") or {}, (X.get("cards") or {}).get("b") or {}
    if "r²" not in (ca.get("effect") or "") or "%" not in (ca.get("effect") or ""):
        f.append("卡 A 推論句旁沒有效果大小（r²），或沒有收在預設關閉、摘要正確的限制點開處、點開看不到")
    if not ca.get("v1") or not cb.get("v1"):
        f.append("沒有常駐原規則的等級（登記後的更動 1 並列）")
    if data["B"].get("ext") and cb.get("extRows") != len(data["B"]["ext"]["tests"]) + 1:
        f.append(f"卡 B 的 11 產業並列表 {cb.get('extRows')} 列")
    for k, w in (("a", "更動 1"), ("b", "更動 2")):
        if w not in ((ca if k == "a" else cb).get("lim") or ""):
            f.append(f"卡 {k.upper()} 常駐限制沒有揭露「{w}」")
    if len(S) != 2 or not all(s and s.get("question") and s.get("answer") and s.get("grade") and s.get("n") for s in S):
        f.append(f"summary() 結果不完整：{S}（{X.get('sumErr')}）")
    return f


def main():
    root = pathlib.Path(sys.argv[sys.argv.index("--root") + 1]).resolve() if "--root" in sys.argv else T.ROOT
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium")
        return 2
    local, pub, dj = root / "dashboard.html", root / "docs" / "index.html", root / "docs" / "data" / "infer_tests.json"
    if not local.exists() or not pub.exists() or not dj.exists():
        print("SKIP：沒有建好的 dashboard.html、docs/index.html 或 docs/data/infer_tests.json（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    data = json.loads(dj.read_text(encoding="utf-8"))
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_infertest_"))
    results, srv = [], None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(T._Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src = {"file": local.read_text(encoding="utf-8"), "http": pub.read_text(encoding="utf-8")}
        for mode in ("file", "http"):
            for theme in T.THEMES:
                name_ = f"infer_{mode}_{theme}.html"
                page = (tmp if mode == "file" else site) / name_
                page.write_text(T.inject(src[mode], theme, PROBE), encoding="utf-8")
                url = page.as_uri() if mode == "file" else f"http://127.0.0.1:{port}/{name_}"
                for w in T.WIDTHS:
                    res, err = T.run_chrome(chrome, url, w, tmp / f"p_{name_}_{w}")
                    label = f"{mode} {w}px {theme}"
                    if res is None:
                        results.append((label, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                        print(f"  FAIL {label}：沒有探針結果")
                        continue
                    f = judge(res, data)
                    if theme == "dark" and res["bodyL"] > 0.2:
                        f.append("暗色主題沒有生效")
                    if theme == "light" and res["bodyL"] < 0.5:
                        f.append("亮色主題沒有生效")
                    results.append((label, f))
                    X = res.get("itx") or {}
                    C = X.get("cards") or {}
                    info = (f"{'臨時容器' if X.get('injected') else '#tab-infer'}；A 表 {C.get('a', {}).get('rows')} 列、長條 {C.get('a', {}).get('bars')}；"
                            f"B 表 {C.get('b', {}).get('rows')} 列、長條 {C.get('b', {}).get('bars')}；summary 等級 {[s and s.get('grade') for s in X.get('sum') or []]}")
                    print(("  PASS " if not f else "  FAIL ") + f"{label}：{info}、檢查文字 {res['checked']} 個、最低對比 一般 {res['minMain']:.2f}／全部 {res['minAny']:.2f}、"
                          f"頁寬 {res['sw']}／{res['cw']}" + ("" if not f else "  ← " + "；".join(f)))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, f in results if f]
    if bad:
        print(f"INFER TESTS WEB TEST FAILED（{len(bad)}／{len(results)}）：{bad}")
        return 1
    print(f"INFER TESTS WEB TEST PASSED（{len(results)} 項：file／http × 390／1280 × 亮／暗）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
