#!/usr/bin/env python3
"""網頁測試（2026-11-26）：「機構檔案」分頁的兩段（web/js/75-instscale.js）——「規模、策略與整體輪廓」（order 1）與「四次股市大跌的公開紀錄」（order 2）
在 file／http、390／1280、亮／暗沒有 JS 錯誤、限制（2026-12-05 起收在預設關閉的「先看限制」點開處、點開看得到，含「口徑」與「媒體」）、11 家（含 berkshire）都畫得出來、
每家的排名表剛好 11 列且只標出自己那一列、橋水有整理者判斷與 All Weather、波克夏有逐年與年底現金、大跌段每家 4 段、沒有橫向捲動、文字對比足夠。

探針自己在 <main> 最前面放一個 .tab＋.grid 容器，對 11 家各呼叫 window.PROF_EXTRA_SECTIONS 裡 id＝scale／crash 的 render(卡片內容區, {key})，
並打開所有「點開」再量（berkshire 在機構檔案分頁可能還沒有，所以不靠分頁本身）。探針與判讀沿用 tests/test_news_tab.py。

用法：python3 tests/test_instscale_section.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402

KEYS = ["bridgewater", "millennium", "citadel", "renaissance", "twosigma", "deshaw", "aqr", "elliott", "man", "point72", "berkshire"]

HOST_JS = r"""
  window.__ishost = function () {
    var h = document.getElementById("is-host");
    if (h) return h;
    var main = document.querySelector("main"); if (!main) return null;
    var regs = (window.PROF_EXTRA_SECTIONS || []).filter(function (x) { return x.id === "scale" || x.id === "crash"; });
    if (regs.length !== 2) { errs.push("PROF_EXTRA_SECTIONS 裡 id=scale／crash 的段落不是各 1 個（" + regs.length + "）"); return null; }
    regs.forEach(function (r) {
      if ((r.id === "scale" && (r.order !== 1 || !/規模/.test(r.title))) || (r.id === "crash" && (r.order !== 2 || !/大跌/.test(r.title)))) errs.push(r.id + " 段落的 order／title 不對");
    });
    h = document.createElement("section"); h.className = "tab"; h.id = "is-host";
    var g = document.createElement("div"); g.className = "grid"; h.appendChild(g);
    main.insertBefore(h, main.firstChild);
    __KEYS__.forEach(function (k) {
      regs.forEach(function (r) {
        var c = card({ title: r.title + "・" + k, span: 12 }); c.el.setAttribute("data-key", k); c.el.setAttribute("data-sec", r.id); g.appendChild(c.el);
        r.render(c.body, { key: k, label: k });
      });
    });
    return h;
  };
  function openAll() { limOpenAll(document.getElementById("is-host")); }   // lim-fold 打開前先記下「原本是關的」
  function isCheck() {
    var host = document.getElementById("is-host"), bad = [];
    if (!host) return ["沒有探針容器"];
    __KEYS__.forEach(function (k) {
      var s = host.querySelector('[data-key="' + k + '"][data-sec="scale"]'), c = host.querySelector('[data-key="' + k + '"][data-sec="crash"]');
      if (!s || !c) { bad.push(k + " 少一段"); return; }
      var rows = s.querySelectorAll("table.is-rank tbody tr"), sel = s.querySelectorAll("table.is-rank tbody tr.sel");
      if (rows.length !== 11) bad.push(k + " 排名表 " + rows.length + " 列（要 11）");
      if (sel.length !== 1) bad.push(k + " 排名表標出 " + sel.length + " 列（要 1）");
      [s, c].forEach(function (x) {
        var lim = x.querySelector(".is-limits");
        // 2026-12-05 擁有者「橘色的東西都先隱藏」：限制框改收在預設關閉的 details.lim-fold（摘要「先看限制」）、外面沒有別的收合、點開看得到；
        // 改前：!lim.closest("details") && lim.getClientRects().length（常駐）
        if (!lim || !limShown(lim) || limFold(lim).firstElementChild.textContent !== "先看限制") bad.push(k + " " + x.dataset.sec + " 限制沒有收在預設關閉的「先看限制」點開處或點開看不到");
      });
      var sl = s.querySelector(".is-limits");
      if (sl && (sl.textContent.indexOf("口徑") < 0 || sl.textContent.indexOf("媒體") < 0)) bad.push(k + " 規模限制沒寫口徑／媒體");
      if (!s.querySelector(".is-see") || !/排第|不排名/.test(s.querySelector(".is-see").textContent)) bad.push(k + " 沒有排名的「看到什麼」");
      if (c.querySelectorAll("h4.sub-h").length !== 4) bad.push(k + " 大跌段不是 4 段");
      if (!s.querySelector(".ck-q")) bad.push(k + " 沒有出處等級");
      if (k === "bridgewater" && (s.textContent.indexOf("整理者判斷") < 0 || s.textContent.indexOf("All Weather") < 0 || s.textContent.indexOf("30/40/15/7.5/7.5") < 0)) bad.push("橋水輪廓缺整理者判斷／All Weather／30/40/15/7.5/7.5");
      if (k === "bridgewater") {   // 2026-11-26 規格 L：推算算式與另一個出處
        var dv = s.querySelector(".ck-derived"), mo = s.querySelector(".ck-more a[href^='https://']");
        if (!dv || dv.textContent.indexOf("推算：2008 − 1975 = 33") < 0) bad.push("橋水成立年沒有顯示「推算：2008 − 1975 = 33」");
        if (!mo) bad.push("沒有顯示另一個出處（more）的連結");
      }
      if (k === "berkshire" && (s.textContent.indexOf("逐年大動作") < 0 || s.textContent.indexOf("年底現金") < 0)) bad.push("波克夏缺逐年或年底現金");
    });
    return bad;
  }
"""


def make_probe():
    p = T._BASE_PROBE
    keys = repr(KEYS).replace("'", '"')
    p = p.replace('  function lum(c) {', HOST_JS.replace("__KEYS__", keys) + '  function lum(c) {', 1)
    p = p.replace('  function finish() {\n    var tab = document.getElementById("tab-news");', '  function finish() {\n    openAll();\n    var tab = window.__ishost();', 1)
    p = p.replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll("table.is-rank tbody tr").length')
    p = p.replace('!!tab.querySelector(".ne-notes")', 'tab.querySelectorAll(".is-limits").length === __N__ * 2')
    p = p.replace('    var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));',
                  '    var tab = window.__ishost();\n    var ready = tab && tab.querySelectorAll(".is-limits, #is-host .empty:not(.loading)").length >= __N__ * 2 && !tab.querySelector(".loading");')
    p = p.replace("tables: tab ? tab.querySelectorAll(\"table\").length : 0,", "tables: tab ? tab.querySelectorAll(\"table\").length : 0, isbad: isCheck(),")
    p = p.replace("__N__", str(len(KEYS)))
    for must in ("__ishost();\n    var ready", "openAll();", "table.is-rank tbody tr", ".is-limits\").length ===", "isbad: isCheck()"):
        if must not in p:
            raise SystemExit(f"探針替換失敗（test_news_tab.py 的探針改過了？）：{must}")
    return with_lim(p.replace("document.getElementById(\"tab-news\")", "window.__ishost()"))


_ORIG_JUDGE = T.judge


def judge(res):
    f = [x.replace("時事分頁沒有顯示（#news 沒有打開）", "規模段落沒有畫出來").replace("時事分頁", "規模段落").replace("限制說明", "限制框（22 段每段都要有）")
         for x in _ORIG_JUDGE(dict(res, hidden=False if res.get("hidden") is None else res["hidden"]))]
    if res.get("cards", 0) != 11 * len(KEYS):
        f.append(f"排名表列數合計 {res.get('cards')}（要 {11 * len(KEYS)}）")
    if res.get("isbad"):
        f.append(f"內容檢查：{res['isbad'][:6]}")
    return f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    if not (root / "dashboard.html").exists() or not (root / "docs" / "index.html").exists():
        print(f"SKIP：{root} 沒有建好的 dashboard.html 或 docs/index.html")
        return 2
    T.PROBE = make_probe()
    T.judge = judge
    sys.argv = [sys.argv[0], "--root", str(root)]
    r = T.main()
    print("（上面「時事卡」數字＝11 家排名表的列數合計）")
    print("INSTSCALE WEB TEST", "PASSED" if r == 0 else ("SKIPPED" if r == 2 else "FAILED"))
    return r


if __name__ == "__main__":
    sys.exit(main())
