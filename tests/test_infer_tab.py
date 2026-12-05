#!/usr/bin/env python3
"""網頁測試（2026-11-27，規格 P）：「推論」分頁（web/js/28-infer.js）在 file／http、390／1280、亮／暗下：
分頁鈕「推論」在「機構檔案」後面；總表有推論 1／3／4 三列（另外 push 一個假 section 時它照 order 插進總表與卡片之間）；
推論 1／3／4 的卡片各有「資料顯示（事實）」段、等級標籤、樣本數、「反例與限制」；分頁最上面的限制（2026-12-05 起橘色框收在預設關閉的點開處，摘要＝框開頭的粗體字，點開後內容照查）；
推論 1 有「跌 50%」與「跌 70%（沒有樣本）」兩段、動作 × 事件矩陣、至少一張折線；推論 4「百分位高不代表接下來會跌」（限制點開處）並連到 #cot；
沒有 JS 錯誤、沒有橫向捲動（點開全部打開之後也是）、對比足夠。探針與瀏覽器沿用 tests/test_news_tab.py。

用法：python3 tests/test_infer_tab.py [--root 專案根目錄]   （先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import functools
import http.server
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
HEAD_OLD = 'document.documentElement.setAttribute("data-theme", "__THEME__");'
assert READY_OLD in BASE and POLL_OLD in BASE and HEAD_OLD in BASE

# 假 section（order 25）：在頁面程式之前先放進 window.INFER_SECTIONS，28-infer.js 沿用這個陣列再 push 自己的三條
FAKE = r"""
  window.INFER_SECTIONS = [{ id: "fake", order: 25, title: "假的推論（測試用）",
    summary: function () { return { question: "假問題", answer: "假答案", grade: "資料不足", n: "0 段" }; },
    render: function (host) { var p = document.createElement("p"); p.className = "fake-body"; p.textContent = "假內容"; host.appendChild(p); } }];"""

STAGE = r"""
  function stage() {
    var tab = document.getElementById("tab-infer");
    var vis = function (e) { return !!(e && !e.closest("details") && e.getClientRects().length); };
    // 2026-12-05 擁有者「橘色的東西都先隱藏」：橘色框（.ces-warn：反例與限制、分頁最上面的限制、.inf-warn 各句）改收在預設關閉的 details.lim-fold，
    // 摘要＝框開頭的粗體字／小標、點開看得到（web/js/89-limfold.js）；改前用 vis()＝常駐。lv＝框本身、vin＝框裡面的元素（先檢查它所在的框）
    var lv = function (e) { return !!(e && limShown(e)); };
    var vin = function (e) { var b = e && e.closest(".ces-warn"); return !!(b && limShown(b) && e.getClientRects().length); };
    var btn = document.getElementById("t-infer");
    var X = window.__inf = { btn: btn ? btn.textContent : null, prev: btn && btn.previousElementSibling ? btn.previousElementSibling.id : null,
      sum: [], secs: [], cards: {} };
    if (tab) {
      Array.prototype.forEach.call(tab.querySelectorAll("table.inf-sum tbody tr"), function (r) { X.sum.push(r.getAttribute("data-sec")); });
      Array.prototype.forEach.call(tab.querySelectorAll(".inf-sec"), function (c) { X.secs.push(c.getAttribute("data-sec")); });
      ["moves", "lead", "now"].forEach(function (id) {
        var c = document.getElementById("inf-" + id);
        if (!c) return;
        var facts = c.querySelector(".inf-facts"), lim = c.querySelector(".inf-limits"), inf = c.querySelector(".inf-infer");
        X.cards[id] = { facts: vis(facts) ? facts.querySelectorAll("li").length : 0,
          grade: !!(inf && vis(inf.querySelector(".inf-grade")) && inf.querySelector(".inf-grade").textContent.length),
          headGrade: vis(c.querySelector(".card-h .inf-grade")), n: vis(c.querySelector(".inf-infer .inf-n")) ? c.querySelector(".inf-infer .inf-n").textContent : "",
          limits: lv(lim) && limFold(lim).firstElementChild.textContent === "反例與限制" ? lim.querySelectorAll("li").length : 0,
          svg: c.querySelectorAll("svg.inf-chart path.inf-line").length, seen: vis(c.querySelector(".inf-seen")),
          rows: c.querySelectorAll("table.data tbody tr").length,
          dd50: vis(c.querySelector('figure[data-viz="1b"] svg')) ? c.querySelectorAll("table.inf-dd50-t tbody tr").length : 0,   // 2026-11-28 規格 R：原表收進「看數字」，常駐的是 1b 啞鈴圖
          dd50Same: !!c.querySelector("table.inf-dd50-t") && Array.prototype.some.call(c.querySelectorAll("table.inf-dd50-t thead th"), function (e) { return e.textContent.indexOf("兩段方向是否相同") >= 0; }),
          dd50Bg: c.querySelectorAll("table.inf-dd50-t tbody tr[data-dd50^=\"px_\"]").length,
          dd70: lv(c.querySelector(".inf-dd70")) ? c.querySelector(".inf-dd70").textContent : "",
          cotLink: !!c.querySelector('.inf-warn a[href="#cot"]'),
          warn: Array.prototype.some.call(c.querySelectorAll(".inf-warn"), function (e) { return lv(e) && e.textContent.indexOf("百分位高不代表接下來會跌") >= 0; }) };
      });
      var top = tab.querySelector(".inf-top");
      X.top = lv(top) && limFold(top).firstElementChild.textContent === "先看限制" ? top.textContent : "";
      X.fake = !!tab.querySelector("#inf-fake .fake-body");
      var pr = tab.querySelectorAll('#inf-moves tr[data-act^="px_"]');
      X.pxRows = pr.length;
      X.pxGraded = Array.prototype.filter.call(pr, function (r) { return r.querySelector(".inf-grade"); }).length;
      X.pxBg = Array.prototype.filter.call(pr, function (r) { var b = r.querySelector(".inf-bg"); return b && b.textContent.indexOf("不評等") >= 0; }).length;
      var pg = tab.querySelector(".inf-top .inf-postreg");
      X.postreg = vin(pg) ? pg.textContent : "";
      X.postregLi = pg ? Array.prototype.filter.call(pg.querySelectorAll("ul.inf-postreg-list > li"), function (li) { return vin(li) && li.firstElementChild && li.firstElementChild.tagName === "B" && /^\d{4}-\d{2}-\d{2}$/.test(li.firstElementChild.textContent); }).length : 0;
      var ctm = tab.querySelector("#inf-moves .inf-ct-m");
      X.ctText = lv(ctm) ? ctm.textContent : "";
      X.ctRows = tab.querySelectorAll("#inf-moves table.inf-corr tbody tr").length;
      X.ctVis = !!tab.querySelector("#inf-moves table.inf-corr") && vis(tab.querySelector('#inf-moves figure[data-viz="1c"] svg'));   // 規格 R：表收進「看數字」，常駐的是 1c 圖
      var cc = tab.querySelector("#inf-moves .inf-ct-card");
      X.ctCard = lv(cc) && limFold(cc).firstElementChild.textContent === "修正組整體" ? cc.textContent : "";
      var sc = tab.querySelector("#inf-lead .inf-scope");
      X.scope = lv(sc) && limFold(sc).firstElementChild.textContent === "這一節問什麼" ? sc.textContent : "";
      X.pubMarks = vis(tab.querySelector('#inf-lead figure[data-viz="3a"] circle.ivz-hollow')) ? tab.querySelectorAll("#inf-lead .inf-pubmark").length : 0;   // 規格 R：表收進「看數字」，常駐的是 3a 的空心點
      X.notPub = tab.querySelectorAll("#inf-lead .inf-pubmark.inf-notpub").length;
      X.twoVer = !!tab.querySelector("#inf-lead table.inf-lead-orig") && !!tab.querySelector("#inf-lead table.inf-lead-pub");
      var pc = tab.querySelector("#inf-lead .inf-pubcount");
      X.pubCount = vis(pc) ? pc.textContent : "";
      X.trend = Array.prototype.filter.call(tab.querySelectorAll("#inf-now .inf-trend"), vis).length;
      limOpenAll(tab);
    }
    setTimeout(finish, 600);
  }"""


def probe():
    p = BASE.replace('"#news"', '"#infer"').replace('document.getElementById("tab-news")', 'document.getElementById("tab-infer")')
    p = p.replace(HEAD_OLD, HEAD_OLD + FAKE)
    p = p.replace(READY_OLD, 'var ready = tab && !tab.hidden && (tab.querySelectorAll(".inf-sec").length >= 3 && tab.querySelector("svg.inf-chart") || tab.querySelector(".empty:not(.loading)"));')
    p = p.replace("hidden: tab ? tab.hidden : null", "hidden: tab ? tab.hidden : null, inf: window.__inf || {}")
    return with_lim(p).replace(POLL_OLD, "if (ready || Date.now() - t0 > 20000) setTimeout(stage, 300); else setTimeout(poll, 100);\n  }" + STAGE)


PROBE = probe()


def judge(res):
    f = []
    if res["errs"]:
        f.append(f"JS 錯誤：{res['errs'][:3]}")
    if res["hidden"] is not False:
        f.append("推論分頁沒有顯示（#infer 沒有打開）")
    if res["sw"] > res["cw"] + 1:
        f.append(f"整頁有橫向捲動（scrollWidth {res['sw']} > {res['cw']}）")
    if res["wide"]:
        f.append(f"有元素超出視窗右邊：{res['wide']}")
    if res["low"]:
        f.append(f"對比不足：{res['low']}")
    X = res.get("inf") or {}
    if X.get("btn") != "推論" or X.get("prev") != "t-profiles":
        f.append(f"分頁鈕：{X.get('btn')}（前一個 {X.get('prev')}，應是機構檔案 t-profiles）")
    mine = [s for s in X.get("sum") or [] if s in ("moves", "fake", "lead", "now")]
    if mine != ["moves", "fake", "lead", "now"]:
        f.append(f"總表的列（只看推論 1／假／3／4）：{X.get('sum')}（應依 order 10、25、30、40）")
    cards = [s for s in X.get("secs") or [] if s in ("moves", "fake", "lead", "now")]
    if cards != ["moves", "fake", "lead", "now"]:
        f.append(f"卡片順序：{X.get('secs')}")
    if not X.get("fake"):
        f.append("假 section 的 render 沒有被呼叫")
    top = X.get("top") or ""
    for k in ("3 段", "名目不是風險", "合計不是任何一家", "公開的那一塊", "起始年不同"):
        if k not in top:
            f.append(f"分頁最上面的限制（預設關閉的「先看限制」點開處）少了「{k}」")
    C = X.get("cards") or {}
    for sid in ("moves", "lead", "now"):
        c = C.get(sid)
        if not c:
            f.append(f"沒有 {sid} 卡")
            continue
        if c["facts"] < 1 or not c["grade"] or not c["headGrade"] or "樣本" not in c["n"] or c["limits"] < 1:
            f.append(f"{sid} 卡缺事實段／等級標籤／樣本數／反例與限制（預設關閉的點開處、點開看得到）：{c}")
    m = C.get("moves") or {}
    if m and (m["dd50"] < 3 or "沒有樣本" not in m["dd70"] or m["svg"] < 1 or not m["seen"] or m["rows"] < 30):
        f.append(f"推論 1：跌 50%／跌 70%／折線／看到什麼／矩陣不足：{ {k: m[k] for k in ('dd50', 'dd70', 'svg', 'seen', 'rows')} }")
    n = C.get("now") or {}
    if n and (not n["warn"] or not n["cotLink"] or n["rows"] < 10):
        f.append(f"推論 4：「百分位高不代表接下來會跌」（限制點開處）／連到 #cot／表格列數：{n}")
    lead = C.get("lead") or {}
    if lead and lead["rows"] < 8:
        f.append(f"推論 3：表格只有 {lead['rows']} 列（應 8 個量）")
    if X.get("pxRows") != 10 or X.get("pxGraded") or X.get("pxBg") != 10:
        f.append(f"價格列（危機組＋修正組各 5 列）應沒有等級標籤、寫「背景（不評等）」：{X.get('pxRows')} 列、有標籤 {X.get('pxGraded')}、背景 {X.get('pxBg')}")
    if "登記後的改動" not in (X.get("postreg") or "") or "2026-11-28" not in (X.get("postreg") or ""):
        f.append(f"POST_REG_CHANGES 沒有在「先看限制」點開處顯示：{(X.get('postreg') or '')[:60]}")
    if not X.get("ctVis") or (X.get("ctRows") or 0) < 20 or "一共比了" not in (X.get("ctText") or ""):
        f.append(f"修正組逐動作表：可見 {X.get('ctVis')}、{X.get('ctRows')} 列、說明 {(X.get('ctText') or '')[:40]}")
    if "第 95 百分位" not in (X.get("ctCard") or "") or "修正組整體" not in (X.get("ctCard") or ""):
        f.append(f"修正組逐動作表下面沒有卡片層級結論（摘要「修正組整體」的點開處）：{(X.get('ctCard') or '')[:40]}")
    if (X.get("postregLi") or 0) < 5 or f"共 {X.get('postregLi')} 條" not in (X.get("postreg") or ""):
        f.append(f"登記後的改動應該一條一個 <li>（日期粗體開頭）、點開「先看限制」看得到，而且第一行寫共幾條：{X.get('postregLi')} 條")
    m2 = (X.get("cards") or {}).get("moves") or {}
    if not m2.get("dd50Same") or m2.get("dd50Bg") != 5:
        f.append(f"跌 50% 應是一張表、有「兩段方向是否相同」欄、價格 5 列當背景：{ {k: m2.get(k) for k in ('dd50', 'dd50Same', 'dd50Bg')} }")
    if "機構自己有沒有先動" not in (X.get("scope") or "") or "外人當時看不看得到" not in (X.get("scope") or ""):
        f.append("推論 3 沒有「機構自己有沒有先動 vs 外人當時看不看得到」的說明")
    if (X.get("pubMarks") or 0) < 10 or not X.get("notPub") or not X.get("twoVer") or "外人看得到" not in (X.get("pubCount") or ""):
        f.append(f"推論 3 公布標記／兩個版本並列／看得到幾筆：標記 {X.get('pubMarks')}、未公布 {X.get('notPub')}、兩版 {X.get('twoVer')}、{(X.get('pubCount') or '')[:30]}")
    if (X.get("trend") or 0) < 10:
        f.append(f"推論 4 的走向說明常駐只有 {X.get('trend')} 列")
    return f


def main():
    root = pathlib.Path(sys.argv[sys.argv.index("--root") + 1]).resolve() if "--root" in sys.argv else T.ROOT
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium")
        return 2
    local, pub = root / "dashboard.html", root / "docs" / "index.html"
    if not local.exists() or not pub.exists():
        print("SKIP：沒有建好的 dashboard.html 或 docs/index.html（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_infer_"))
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
                    label = f"推論 {mode} {w}px {theme}"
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
                    X = res.get("inf") or {}
                    print(("  PASS " if not f else "  FAIL ") + f"{label}：總表 {X.get('sum')}、卡片 {X.get('secs')}、"
                          f"檢查文字 {res['checked']} 個、最低對比 一般 {res['minMain']:.2f}／全部 {res['minAny']:.2f}、頁寬 {res['sw']}／{res['cw']}"
                          + ("" if not f else "  ← " + "；".join(f)))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, f in results if f]
    if bad:
        print(f"INFER WEB TEST FAILED（{len(bad)}／{len(results)}）：{bad}")
        return 1
    print(f"INFER WEB TEST PASSED（{len(results)} 項：file／http × 390／1280 × 亮／暗）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
