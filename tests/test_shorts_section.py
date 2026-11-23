#!/usr/bin/env python3
"""網頁測試（2026-11-23）：「機構檔案」分頁裡的「公開揭露的空單（歐洲／英國／日本）」那一段（web/js/74-shorts.js 的 shortsSection）
在 file／http、390／1280、亮／暗沒有 JS 錯誤、限制說明常駐（不在點開裡，含「不代表回補完」與「美股」）、10 家都畫得出來、
有月別小圖與表格、沒有橫向捲動、文字對比足夠。

「機構檔案」分頁（另一個分支 feat/profiles）合併前沒有掛點，所以探針自己在 <main> 最前面放一個 .tab＋.grid 容器，
對 10 家機構各呼叫一次 window.PROF_EXTRA_SECTIONS 裡 id＝shorts 的 render(卡片內容區, {key})，並打開所有「點開」再量。
探針與判讀沿用 tests/test_news_tab.py。

用法：python3 tests/test_shorts_section.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

KEYS = ["bridgewater", "millennium", "citadel", "renaissance", "twosigma", "deshaw", "aqr", "elliott", "man", "point72"]

HOST_JS = r"""
  window.__shhost = function () {
    var h = document.getElementById("sh-host");
    if (h) return h;
    var main = document.querySelector("main"); if (!main) return null;
    var regs = (window.PROF_EXTRA_SECTIONS || []).filter(function (x) { return x.id === "shorts"; });
    if (regs.length !== 1) { errs.push("PROF_EXTRA_SECTIONS 裡 id=shorts 的段落不是 1 個"); return null; }
    var r = regs[0];
    if (r.order !== 10 || !/歐洲／英國／日本/.test(r.title)) errs.push("shorts 段落的 order／title 不對");
    h = document.createElement("section"); h.className = "tab"; h.id = "sh-host";
    var g = document.createElement("div"); g.className = "grid"; h.appendChild(g);
    main.insertBefore(h, main.firstChild);
    __KEYS__.forEach(function (k) {
      var c = card({ title: r.title + "・" + k, span: 12 }); c.el.setAttribute("data-key", k); g.appendChild(c.el);
      r.render(c.body, { key: k });
    });
    return h;
  };
  function openAll() { var d = document.querySelectorAll("#sh-host details"); for (var i = 0; i < d.length; i++) d[i].open = true; }
"""


def make_probe():
    p = T._BASE_PROBE
    p = p.replace('  function lum(c) {', HOST_JS.replace("__KEYS__", repr(KEYS).replace("'", '"')) + '  function lum(c) {', 1)
    p = p.replace('  function finish() {\n    var tab = document.getElementById("tab-news");', '  function finish() {\n    openAll();\n    var tab = window.__shhost();', 1)
    p = p.replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".sh-tbl tbody tr").length')
    p = p.replace('!!tab.querySelector(".ne-notes")',
                  '(function () { var n = tab.querySelectorAll(".sh-notes"); if (n.length !== __N__) return false;'
                  ' for (var i = 0; i < n.length; i++) { var t = n[i].textContent; if (n[i].closest("details") || !n[i].getClientRects().length'
                  ' || t.indexOf("不代表回補完") < 0 || t.indexOf("美股") < 0) return false; } return true; })()')
    p = p.replace('    var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));',
                  '    var tab = window.__shhost();\n    var ready = tab && tab.querySelectorAll(".sh-notes, #sh-host .empty:not(.loading)").length >= __N__ && !tab.querySelector(".loading");')
    p = p.replace("tables: tab ? tab.querySelectorAll(\"table\").length : 0,",
                  "tables: tab ? tab.querySelectorAll(\"table\").length : 0, charts: tab ? tab.querySelectorAll(\"svg.sh-chart\").length : 0,"
                  " bars: tab ? tab.querySelectorAll(\"svg.sh-chart rect.sh-bar\").length : 0,")
    p = p.replace("__N__", str(len(KEYS)))
    for must in ("__shhost();\n    var ready", "openAll();", ".sh-tbl tbody tr", ".sh-notes", "svg.sh-chart"):
        if must not in p:
            raise SystemExit(f"探針替換失敗（test_news_tab.py 的探針改過了？）：{must}")
    return p.replace("document.getElementById(\"tab-news\")", "window.__shhost()")


_ORIG_JUDGE = T.judge


def judge(res):
    f = [x.replace("時事分頁沒有顯示（#news 沒有打開）", "空單段落沒有畫出來").replace("時事分頁", "空單段落").replace("限制說明", "常駐限制說明（10 家每段都要有）")
         for x in _ORIG_JUDGE(dict(res, text=max(res["text"], 200)))]
    if res.get("cards", 0) < 50:
        f.append(f"表格列數 {res.get('cards')} < 50（最大空單／現行表沒有畫出來？）")
    if res.get("charts", 0) < 8:
        f.append(f"月別小圖只有 {res.get('charts')} 張（有資料的機構都應該有）")
    if res.get("bars", 0) < 200:
        f.append(f"月別小圖的長條只有 {res.get('bars')} 根")
    return f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    if not (root / "dashboard.html").exists() or not (root / "docs" / "index.html").exists():
        print(f"SKIP：{root} 沒有建好的 dashboard.html 或 docs/index.html")
        return 2
    if not (root / "docs" / "data" / "shorts.json").exists():
        print(f"FAIL：{root}/docs/data/shorts.json 不存在（build.py 沒有加 shorts 延後載入鍵，或還沒 build --public）")
        return 1
    T.PROBE = make_probe()
    T.judge = judge
    sys.argv = [sys.argv[0], "--root", str(root)]
    r = T.main()
    print("（上面「時事卡」數字＝空單段落裡的表格列數）")
    print("SHORTS WEB TEST", "PASSED" if r == 0 else ("SKIPPED" if r == 2 else "FAILED"))
    return r


if __name__ == "__main__":
    sys.exit(main())
