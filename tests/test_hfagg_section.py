#!/usr/bin/env python3
"""網頁測試（2026-11-27，規格 N）：對沖基金業整體（web/js/27-hfagg.js）在 file／http、390／1280、亮／暗下：
(a) 用網址 #hfagg 打開：會切到「熱錢部位」分頁（網址換成 #cot）、有 id=hfagg 的卡；七列：股市、債市、匯市、現金、利率衍生品、其他（含商品）有數值與 SVG 折線，商品列沒有任何百分比與折線、只寫「沒有單獨的商品欄」並連到 CFTC、
    每列有「看到什麼」；限制（2026-12-05 起橘色框收在預設關閉的點開處，點開後逐條照查：合計不是任何一家、合格對沖基金門檻、名目曝險不是風險、落後兩季會修訂、兩張表不能加減）；
    商品列「沒有單獨的商品欄」；聯準會那段「已停止更新」；策略分群表 9 列、規模分群表 3 列、11 家歸群表。
(b) 機構檔案分頁：Bridgewater 與 D. E. Shaw 有 peer 段（「不是 Form PF 的實際申報」，收在限制點開處、4 格數字、兩張折線、連到 #hfagg）；Berkshire Hathaway 顯示「不是對沖基金，不適用」。
兩者都要：沒有 JS 錯誤、沒有橫向捲動（點開全部打開之後也是）、對比足夠。探針與瀏覽器沿用 tests/test_news_tab.py。

用法：python3 tests/test_hfagg_section.py [--root 專案根目錄] [--expect-unavailable]
  （先 python3 gfd.py build && python3 gfd.py build --public）
  --expect-unavailable：原始快取不在時（data/hfagg/site.json 是 ok=false），卡片與 peer 段要顯示「資料暫時取不到」、其他照樣不能有錯。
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
from seefold_js import with_see     # noqa: E402

BASE = T._BASE_PROBE
assert BASE.count('document.getElementById("tab-news")') == 2 and BASE.count('"#news"') == 2, "test_news_tab.py 的探針改過了？"

READY_OLD = ('var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));')
POLL_OLD = "if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }"
assert READY_OLD in BASE and POLL_OLD in BASE

COT_STAGE = r"""
  // 2026-12-07 規格 HS1「以收合為主」：卡片預設只攤開股市／債市／匯市三列，其餘四列、限制、聯準會、策略、規模、歸群、對帳收在預設關閉的「進階」（details.plain-adv）；
  // 每列的「看到什麼」收在預設關閉的「這一列的歷史變化（看到什麼）」。先記下預設狀態，打開進階（折線在打開後才畫，等一下）再照舊查內容
  function stage() {
    var card = document.getElementById("hfagg"), adv = card ? card.querySelectorAll("details.plain-adv") : [];
    window.__hf0 = { advClosed: adv.length > 0 && Array.prototype.every.call(adv, function (d) { return !d.open; }), nAdv: adv.length,
      advSum: adv.length ? adv[0].firstElementChild.textContent : "",
      where: card ? Array.prototype.map.call(card.querySelectorAll(".hf-row"), function (r) { return [r.getAttribute("data-m"), !r.closest("details") ? "default" : r.closest("details").classList.contains("plain-adv") ? "adv" : "other"]; }) : [],
      take: card && card.querySelector(".plain-take") ? card.querySelector(".plain-take").textContent : "", keep: card ? Array.prototype.map.call(card.querySelectorAll(".plain-keep"), function (e) { return [e.textContent, !e.closest("details")]; }) : [],
      title: card ? card.querySelector(".card-h h3").textContent : "" };
    Array.prototype.forEach.call(adv, function (d) { d.open = true; });
    setTimeout(stage2, 600);
  }
  function stage2() {
    var card = document.getElementById("hfagg");
    // 2026-12-03 規格 T：掛件卡整張收進收合區（details.pf5-fold）；收合區以外的 <details> 仍算藏起來。改前：closest("details")
    var vis = function (e) { return !!(e && !e.closest("details:not(.pf5-fold)") && e.getClientRects().length); };
    // 2026-12-05 擁有者「橘色的東西都先隱藏」：橘色框（.hf-warn／.hf-limits）改收在預設關閉的 details.lim-fold、點開看得到（web/js/89-limfold.js）；
    // 改前：vis(e)＝常駐，而且列裡的警語用 :scope > .hf-warn 找（包進收合後多一層 details.lim-fold）
    var lv = function (e) { return !!(e && limShownIn(e, ".pf5-fold, .plain-adv")); };
    var X = window.__hfx = { hash: location.hash, card: !!card, inCot: !!(card && card.closest("#tab-cot")), rows: [], na: !!(card && card.querySelector(".hf-na")), d0: window.__hf0 || {} };
    // 「看到什麼」：在列裡預設關閉的點開處（details.more），點開看得到
    var seenOf = function (r) { var p = r.querySelector(".hf-seen"), d = p && p.closest("details"); if (!p || !d || !d.classList.contains("more") || d.open || d.parentElement.closest(".hf-row") !== r) return 0; d.open = true; var n = p.getClientRects().length ? p.textContent.length : 0; d.open = false; return n; };
    if (card) {
      Array.prototype.forEach.call(card.querySelectorAll(".hf-row"), function (r) {
        var nums = Array.prototype.map.call(r.querySelectorAll(":scope > .hf-vals b.num"), function (b) { return b.textContent; });
        X.rows.push({ m: r.getAttribute("data-m"), nums: nums, pct: /\d%/.test(r.textContent),
          svgs: r.querySelectorAll("svg").length, cftc: !!r.querySelector("a.hf-cftc"), paths: r.querySelectorAll(":scope > .hf-plotwrap svg.hf-chart path.hf-line").length,
          seen: seenOf(r),
          warn: Array.prototype.filter.call(r.querySelectorAll(":scope > details.lim-fold > .hf-warn"), lv).map(function (e) { return e.textContent; }) });
      });
      var lim = card.querySelector(".hf-limits");
      X.limits = lv(lim) && limFold(lim).firstElementChild.textContent === "先看限制" ? lim.textContent : "";
      X.fedStop = Array.prototype.some.call(card.querySelectorAll(".hf-sec .hf-warn"), function (e) { return lv(e) && e.textContent.indexOf("已停止更新") >= 0; });
      X.strat = card.querySelectorAll("table.hf-strat-t tbody tr").length;
      X.size = card.querySelectorAll("table.hf-size-t tbody tr").length;
      X.coh = card.querySelectorAll("table.hf-coh-t tbody tr").length;
      X.fedRows = card.querySelectorAll("table.hf-fed-t tbody tr").length;
      X.svgs = card.querySelectorAll("svg.hf-chart").length;
      X.cohNote = Array.prototype.some.call(card.querySelectorAll(".hf-warn"), function (e) { return lv(e) && e.textContent.indexOf("不是 Form PF 的實際申報") >= 0; });
      X.toc = Array.prototype.some.call(document.querySelectorAll("#tab-cot .toc .chip"), function (c) { return c.textContent.indexOf("全美國的對沖基金") >= 0; });   // 規格 HS1：標題改成問題（改前「對沖基金業整體」）
      limOpenAll(card);
      X.partsPaths = card.querySelectorAll(".hf-part svg.hf-chart path.hf-line").length;
    }
    setTimeout(finish, 500);
  }"""

PROF_STAGE = r"""
  function stage() {
    var tab = document.getElementById("tab-profiles");
    var X = window.__hfx = { views: [] };
    var want = ["Bridgewater", "D. E. Shaw", "Berkshire Hathaway"];
    // 2026-12-03 規格 T：掛件卡整張收進收合區（details.pf5-fold）；收合區以外的 <details> 仍算藏起來。改前：closest("details")
    var vis = function (e) { return !!(e && !e.closest("details:not(.pf5-fold)") && e.getClientRects().length); };
    // 2026-12-05 擁有者「橘色的東西都先隱藏」：橘色框（.hf-warn／.hf-limits）改收在預設關閉的 details.lim-fold、點開看得到（web/js/89-limfold.js）；
    // 改前：vis(e)＝常駐，而且列裡的警語用 :scope > .hf-warn 找（包進收合後多一層 details.lim-fold）
    var lv = function (e) { return !!(e && limShownIn(e, ".pf5-fold")); };
    function pick(lab) {
      var c = Array.prototype.find.call(tab.querySelectorAll(".prof-inst .chip"), function (x) { return x.textContent === lab; });
      if (c) { c.click(); return true; }
      var s = tab.querySelector(".prof-inst select.prof-other");
      var o = s ? Array.prototype.find.call(s.options, function (x) { return x.textContent === lab; }) : null;
      if (o) { s.value = o.value; s.dispatchEvent(new Event("change")); return true; }
      return false;
    }
    function one(k) {
      if (k >= want.length) { Array.prototype.forEach.call(tab.querySelectorAll(".prof-extra[data-extra=peer] details"), function (d) { d.open = true; }); setTimeout(finish, 400); return; }
      var ok = pick(want[k]), t1 = Date.now();
      (function wait() {
        var sec = tab.querySelector(".prof-extra[data-extra=peer]");
        var done = sec && ((sec.querySelector(".hf-peer-why") && sec.querySelectorAll("svg.hf-chart").length >= 2) || sec.querySelector(".hf-na-t") || sec.querySelector(".hf-na") || sec.querySelector(".muted"));   // 折線在 requestAnimationFrame 才畫
        if (!done && Date.now() - t1 < 10000) return setTimeout(wait, 100);
        X.views.push({ lab: want[k], picked: ok, sec: !!sec, title: sec ? sec.querySelector(".card-h h3").textContent : "",
          warn: !!(sec && Array.prototype.some.call(sec.querySelectorAll(".hf-warn"), function (e) { return lv(e) && e.textContent.indexOf("不是 Form PF 的實際申報") >= 0; })),
          why: sec && sec.querySelector(".hf-peer-why") ? sec.querySelector(".hf-peer-why").textContent.slice(0, 60) : "",
          tiles: sec ? sec.querySelectorAll(".stat-tile").length : 0, paths: sec ? sec.querySelectorAll("svg.hf-chart path.hf-line").length : 0,
          link: !!(sec && sec.querySelector('a[href="#hfagg"]')),
          // 2026-12-07 擁有者「以收合為主」：機構檔案分頁裡的「看到什麼」收在預設關閉的 details.prof-seefold（摘要「看到什麼」）、外面除了收合區沒有別的收合、點開看得到；
          // 改前：vis(.hf-seen)＝常駐。熱錢部位分頁（上面 COT_STAGE）不收，照舊查常駐
          seen: (function () { var p = sec && sec.querySelector(".hf-seen"), d = p && seeFold(p); return !!(d && !d.parentElement.closest("details:not(.pf5-fold)") && seeShown(p) && p.textContent.length > 30); })(),
          na: sec ? sec.textContent.indexOf("不是對沖基金，不適用") >= 0 : false, unavail: sec ? sec.textContent.indexOf("資料暫時取不到") >= 0 : false });
        one(k + 1);
      })();
    }
    one(0);
  }"""


def probe(hash_, tab_id, ready, stage):
    p = BASE.replace('"#news"', f'"{hash_}"').replace('document.getElementById("tab-news")', f'document.getElementById("{tab_id}")')
    p = p.replace(READY_OLD, f"var ready = {ready};")
    p = p.replace("hidden: tab ? tab.hidden : null", "hidden: tab ? tab.hidden : null, hfx: window.__hfx || {}")
    return with_see(with_lim(p)).replace(POLL_OLD, "if (ready || Date.now() - t0 > 20000) setTimeout(stage, 300); else setTimeout(poll, 100);\n  }" + stage)


PROBE_COT = probe("#hfagg", "tab-cot", 'tab && !tab.hidden && document.getElementById("hfagg") && document.getElementById("hfagg").querySelector(".hf-rows, .hf-na")', COT_STAGE)
# 2026-12-03 規格 T：掛件卡在分頁最下面的收合區（預設關、點開才畫）：等待條件先把它打開（開著時換機構會重畫）
OPEN_FOLD = '(function () { var pf = tab && tab.querySelector("details.pf5-fold"); if (pf && !pf.open) { pf.open = true; if (pf._draw) pf._draw(); } return true; })() && '
PROBE_PROF = probe("#profiles", "tab-profiles", OPEN_FOLD + 'tab && !tab.hidden && (tab.querySelector(".prof-page .card") || tab.querySelector(".empty:not(.loading)"))', PROF_STAGE)
SIX = ["equity", "bonds", "fx", "commodity", "cash", "ird", "other"]
UNAVAIL = "--expect-unavailable" in sys.argv


def generic(res):
    f = []
    if res["errs"]:
        f.append(f"JS 錯誤：{res['errs'][:3]}")
    if res["hidden"] is not False:
        f.append("分頁沒有顯示")
    if res["sw"] > res["cw"] + 1:
        f.append(f"整頁有橫向捲動（scrollWidth {res['sw']} > {res['cw']}）")
    if res["wide"]:
        f.append(f"有元素超出視窗右邊：{res['wide']}")
    if res["low"]:
        f.append(f"對比不足：{res['low']}")
    return f


def judge_cot(res):
    f = generic(res)
    X = res.get("hfx") or {}
    if not X.get("card") or not X.get("inCot"):
        f.append("熱錢部位分頁沒有 id=hfagg 的卡")
    if X.get("hash") != "#cot":
        f.append(f"#hfagg 沒有換成 #cot（{X.get('hash')}）")
    if UNAVAIL:
        if not X.get("na"):
            f.append("快取不在時卡片沒有顯示「資料暫時取不到」")
        return f
    d0 = X.get("d0") or {}
    want_where = [[m, "default" if m in ("equity", "bonds", "fx") else "adv"] for m in SIX]
    if d0.get("where") != want_where or not d0.get("advClosed") or d0.get("nAdv") != 1 or not (d0.get("advSum") or "").startswith("進階："):
        f.append(f"規格 HS1：預設只攤開股市／債市／匯市，其餘四列在預設關閉的「進階」：{d0.get('where')}、進階關著 {d0.get('advClosed')}（{d0.get('nAdv')} 個，摘要 {d0.get('advSum')!r}）")
    if d0.get("title") != "全美國的對沖基金，把錢押在哪些市場？賭漲多還是賭跌多？" or not (d0.get("take") or "").startswith("現在：") or "每 100 元本金" not in (d0.get("take") or ""):
        f.append(f"標題要是問題、標題下要有「現在：每 100 元本金…」一句：{d0.get('title')!r}／{d0.get('take')!r}")
    # 驗收第 1 輪：第一句補上「不代表看漲或看跌」（hfagg.json limits 第 3 句），第二句說明和最上面 CFTC 那幾張範圍不同
    if d0.get("keep") != [["超過 100 是因為借錢放大（槓桿）；賭漲和賭跌常是同一筆交易的兩邊，所以不代表看漲或看跌。", True],
                          ["這張算的是大型對沖基金申報的全部部位（股票、債券本身和各種合約都算）；最上面幾張只算美國期貨的一小塊，所以方向可能和上面不一樣，兩個都對，只是算的範圍不同。", True]]:
        f.append(f"常駐一行「超過 100 是因為借錢放大…」不對：{d0.get('keep')}")
    rows = {r["m"]: r for r in X.get("rows") or []}
    if list(rows) != SIX:
        f.append(f"列 {list(rows)}（應是 {SIX}）")
    for m in SIX:
        r = rows.get(m)
        if not r:
            continue
        if m == "commodity":
            if r["nums"] or r["pct"] or r["svgs"] or not r["cftc"] or not any("沒有單獨的商品欄" in w for w in r["warn"]):
                f.append(f"商品列應該沒有百分比數字與折線、要有「沒有單獨的商品欄」（收在預設關閉的限制點開處）並連到 CFTC：{r}")
            continue
        if not r["nums"] or not any("%" in t for t in r["nums"]) or r["paths"] < 1 or r["seen"] < 30:
            f.append(f"{m} 列缺數值／折線／看到什麼（收在列裡預設關閉的點開處、點開看得到）：{r}")
        if m in ("equity", "bonds", "fx", "other", "ird") and (r["paths"] < 2 or sum("%" in t for t in r["nums"]) < 3):
            f.append(f"{m} 列應有多／空／淨三個數與兩條線：{r}")
    if rows.get("other") and not any("不是商品" in w for w in rows["other"]["warn"]):
        f.append("「其他」列沒有「不是商品」（要收在預設關閉的限制點開處、點開看得到）")
    if rows.get("cash") and not any("2013Q2" in w for w in rows["cash"]["warn"]):
        f.append("現金列沒有寫出缺值的 2013Q2")
    lim = X.get("limits") or ""
    for k in ("合計不是任何一家", "合格對沖基金", "5 億美元", "名目曝險不是風險", "落後兩季", "修訂", "不能互相加減"):
        if k not in lim:
            f.append(f"限制（預設關閉的「先看限制」點開處）少了「{k}」")
    if not X.get("fedStop"):
        f.append("聯準會那段沒有「已停止更新」（要收在預設關閉的限制點開處、點開看得到）")
    if X.get("strat") != 9 or X.get("size") != 3 or X.get("coh") != 11 or (X.get("fedRows") or 0) < 10:
        f.append(f"表格列數：策略 {X.get('strat')}／規模 {X.get('size')}／歸群 {X.get('coh')}／聯準會 {X.get('fedRows')}")
    if not X.get("cohNote"):
        f.append("歸群表沒有「不是 Form PF 的實際申報」（要收在預設關閉的限制點開處、點開看得到）")
    if (X.get("partsPaths") or 0) < 12:
        f.append(f"債市三類＋公債、股票現貨／衍生品點開後的折線只有 {X.get('partsPaths')} 條")
    return f


def judge_prof(res):
    f = generic(res)
    V = {v["lab"]: v for v in (res.get("hfx") or {}).get("views") or []}
    for lab in ("Bridgewater", "D. E. Shaw", "Berkshire Hathaway"):
        v = V.get(lab)
        if not v or not v["picked"] or not v["sec"]:
            f.append(f"{lab}：沒有 peer 段（{v}）")
            continue
        if "同類基金合計" not in v["title"]:
            f.append(f"{lab}：peer 段標題 {v['title']}")
        if UNAVAIL:
            if not v["unavail"]:
                f.append(f"{lab}：快取不在時沒有顯示「資料暫時取不到」")
            continue
        if lab == "Berkshire Hathaway":
            if not v["na"]:
                f.append("Berkshire Hathaway 沒有顯示「不是對沖基金，不適用」")
        elif not (v["warn"] and v["why"] and v["tiles"] == 4 and v["paths"] >= 2 and v["link"] and v["seen"]):
            f.append(f"{lab}：peer 段內容不足 {v}")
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
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_hfagg_"))
    results, srv = [], None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(T._Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src = {"file": local.read_text(encoding="utf-8"), "http": pub.read_text(encoding="utf-8")}
        for kind, pr, judge in (("熱錢部位 #hfagg", PROBE_COT, judge_cot), ("機構檔案 peer", PROBE_PROF, judge_prof)):
            for mode in ("file", "http"):
                for theme in T.THEMES:
                    name_ = f"{'cot' if judge is judge_cot else 'prof'}_{mode}_{theme}.html"
                    page = (tmp if mode == "file" else site) / name_
                    page.write_text(T.inject(src[mode], theme, pr), encoding="utf-8")
                    url = page.as_uri() if mode == "file" else f"http://127.0.0.1:{port}/{name_}"
                    for w in T.WIDTHS:
                        res, err = T.run_chrome(chrome, url, w, tmp / f"p_{name_}_{w}")
                        label = f"{kind} {mode} {w}px {theme}"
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
                        X = res.get("hfx") or {}
                        info = (f"列 {[r['m'] for r in X.get('rows', [])]}、折線 {X.get('svgs')}、點開後子圖線 {X.get('partsPaths')}" if judge is judge_cot
                                else f"{[(v['lab'], v['tiles'], v['paths'], v['na'] or v['unavail']) for v in X.get('views', [])]}")
                        print(("  PASS " if not f else "  FAIL ") + f"{label}：{info}、檢查文字 {res['checked']} 個、最低對比 一般 {res['minMain']:.2f}／全部 {res['minAny']:.2f}、"
                              f"頁寬 {res['sw']}／{res['cw']}" + ("" if not f else "  ← " + "；".join(f)))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, f in results if f]
    if bad:
        print(f"HFAGG WEB TEST FAILED（{len(bad)}／{len(results)}）：{bad}")
        return 1
    print(f"HFAGG WEB TEST PASSED（{len(results)} 項：2 頁 × file／http × 390／1280 × 亮／暗{'；快取不在模式' if UNAVAIL else ''}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
