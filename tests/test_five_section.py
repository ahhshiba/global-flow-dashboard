#!/usr/bin/env python3
"""網頁測試（2026-11-27，規格 M）：機構檔案分頁的「五大市場：比例、走勢與標的」卡（web/js/26-five.js）在 file／http、390／1280、亮／暗下：
沒有 JS 錯誤、沒有橫向捲動、對比足夠；focus 五家都切過：每家都有這張卡，在「一句話看懂」之後、「13F 持股明細」之前；
限制（不同來源分母不同、13F 只有美國上市的多頭、N-PORT 只是公開基金）收在預設關閉的「讀這些數字要知道」點開處、點開後看得到（2026-12-05 起；改前常駐）；五列（股市、債市、匯市、商品、現金）每列都有數值與分母，
而且至少一張 SVG 折線或明確的「沒有公開資料」；點「看標的」會出現表格（13F 明細；N-PORT 三家另有基金多空表；波克夏另有資產負債表逐年表）。
量對比與橫捲時停在 AQR、五列的標的都打開。探針沿用 tests/test_news_tab.py。

2026-12-03 規格 T：這張卡改寫成分頁主卡（.pf5-main，在收合區外面），只畫「看得到」的類別。
2026-12-04 規格 T2：看得到的格子再分 一般（有圖）／微量、常數（一行、不畫圖）；期望值改由 docs/data/profiles.json 算（和 tests/test_prof_simple.py 共用 expect()），不再從頁面自己讀。
下面標「規格 T」「規格 T2」的斷言是跟著版面改的，改前改後寫在旁邊。

用法：python3 tests/test_five_section.py [--root 專案根目錄]（先 python3 gfd.py analyze && python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402
from seefold_js import with_see     # noqa: E402
import test_prof_simple as PS  # noqa: E402    （只借 expect()：從 JSON 算每家每格的期望；它在 import 時不動探針）

READY = ('var tab = document.getElementById("tab-profiles");\n'
         '    var ready = tab && !tab.hidden && (tab.querySelector(".pf5-main .card") || tab.querySelector(".empty:not(.loading)"));')
VIEWS = r"""
  function wait(cond, then, t1) { t1 = t1 || Date.now(); if (cond() || Date.now() - t1 > 15000) setTimeout(then, 80); else setTimeout(function () { wait(cond, then, t1); }, 100); }
  function junk(root) { var out = [], tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), nd;
    while ((nd = tw.nextNode())) { if (/(^|[^A-Za-z])(null|undefined|NaN)([^A-Za-z]|$)/.test(nd.nodeValue) && nd.parentElement && nd.parentElement.getClientRects().length) out.push(nd.nodeValue.trim().slice(0, 40)); } return out; }
  function pickInst(tab, re) {
    var c = Array.prototype.find.call(tab.querySelectorAll(".prof-inst .chip"), function (x) { return re.test(x.textContent); });
    if (c) { c.click(); return true; }
    var s = tab.querySelector(".prof-inst select.prof-other");
    var o = s && Array.prototype.find.call(s.options, function (x) { return re.test(x.textContent); });
    if (o) { s.value = o.value; s.dispatchEvent(new Event("change")); return true; }
    return false;
  }
  // 規格 T2：改前這裡量 .five-gap／.five-nodata／[data-flat0]（規格 T 之後頁面已經沒有這三種元素，斷言空轉）；改後逐格回報：有圖的來源格（.five-src）與只寫一行的格（.pf5-mini）
  function rowInfo(r) {
    return { mk: r.dataset.mk, vals: r.querySelectorAll(".five-val").length, dens: r.querySelectorAll(".five-den").length, svgs: r.querySelectorAll("svg.five-svg path.five-line").length, btn: !!r.querySelector(".five-btn"),
      cells: Array.prototype.map.call(r.querySelectorAll(".five-srcs > .five-src"), function (c) { return { kind: c.dataset.kind, see: c.querySelectorAll(".five-see").length, seeOk: Array.prototype.filter.call(c.querySelectorAll(".five-see"), function (p) { return seeShown(p); }).length, svg: c.querySelectorAll("svg.five-svg path.five-line").length }; }),
      minis: Array.prototype.map.call(r.querySelectorAll(".pf5-minis > .pf5-mini"), function (p) { return { kind: p.dataset.kind, lv: p.querySelectorAll(".pf5-lv").length, svg: p.querySelectorAll("svg").length }; }) };
  }
  function openAll(pg, then) {
    var bs = pg.querySelectorAll(".five-card .five-btn");
    Array.prototype.forEach.call(bs, function (b) { if (b.getAttribute("aria-expanded") !== "true") b.click(); });
    wait(function () { return Array.prototype.every.call(pg.querySelectorAll(".five-card .five-det"), function (d) { var np = d.querySelector(".five-npd");
      return (d.querySelector("table") || d.querySelector(".empty:not(.loading)")) && (!np || np.querySelector(".prof-two") || np.querySelector(".empty:not(.loading)")); }); }, then);
  }
  function views() {
    var tab = document.getElementById("tab-profiles"); var R = window.__five = { insts: [] };
    var chips = Array.prototype.map.call(tab.querySelectorAll(".prof-inst .chip"), function (c) { return c.textContent; });
    R.chips = chips;
    var i = 0;
    function next() {
      if (i >= chips.length) return last();
      var lab = chips[i++];
      pickInst(tab, new RegExp("^" + lab.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "$"));
      var pg = tab.querySelector(".pf5-main");      // 規格 T：改前 .prof-page
      var titles = Array.prototype.map.call(pg.querySelectorAll(":scope > .card > .card-h h3"), function (x) { return x.textContent; });
      var fold = tab.querySelector("details.pf5-fold");
      var card = pg.querySelector(".five-card");
      var pre = card && card.querySelector(".five-premise");
      var X = { lab: lab, titles: titles, card: !!card, beforeFold: !!(card && fold && (card.compareDocumentPosition(fold) & 4)), foldClosed: !!(fold && !fold.open),
        rows: card ? Array.prototype.map.call(card.querySelectorAll(".five-row[data-mk]"), rowInfo) : [],
        // 2026-12-05 擁有者「橘色的東西都先隱藏」：限制框改收在預設關閉的 details.lim-fold（摘要「讀這些數字要知道」）、外面沒有別的收合、點開看得到；
        // 改前：!pre.closest("details") && pre.getClientRects().length（常駐）。句子照舊逐條查
        premise: !!(pre && limShown(pre) && limFold(pre).firstElementChild.textContent === "讀這些數字要知道" && /13F 只有美國上市的多頭/.test(pre.textContent)),
        preNp: !!(pre && /N-PORT 只是/.test(pre.textContent)), preDen: !!(pre && /分母不同/.test(pre.textContent)), preEtf: !!(pre && /Form PF 不公開/.test(pre.textContent)),
        nsrc: card ? card.querySelectorAll(".pf5-srcs > li").length : 0,      // 規格 T2：改前數 .pf5-srcline 裡的「——」；來源列改成每個來源一行（ul.pf5-srcs > li）
        prov: card ? card.querySelectorAll(".five-row[data-mk] .mix-prov").length : 0,
        dupTicks: card ? Array.prototype.filter.call(card.querySelectorAll("svg.five-svg"), function (g) {
          var t = Array.prototype.map.call(g.querySelectorAll("text.five-yt"), function (x) { return x.textContent; }); return new Set(t).size !== t.length; }).length : 0,
        charts: card ? Array.prototype.map.call(card.querySelectorAll(".five-row[data-mk]"), function (r) { return r.dataset.mk + ":" + r.querySelectorAll(".five-srcs svg.five-svg").length; }).join(" ") : "" };
      R.insts.push(X);
      if (!card) return next();
      openAll(pg, function () {
        X.t13 = pg.querySelectorAll(".five-card .five-det table.five-tbl").length;
        X.tnp = pg.querySelectorAll(".five-card .five-det table.five-np").length;
        X.npSides = pg.querySelectorAll(".five-card .five-det .five-npd .prof-two").length;
        X.tbs = pg.querySelectorAll(".five-card .five-det table.five-bs").length;
        X.junkDet = junk(card);       // 規格 T2：每一段的「看標的」都打開之後，主卡上沒有字面的 null／undefined／NaN（波克夏的資產負債表明細原本會印出 nullnull）
        var bd = pg.querySelector('.five-card .five-row[data-mk="bond"] .five-det');
        X.bondNotes = bd ? { tbl: bd.querySelectorAll("table.five-bnt tbody tr").length, lines: bd.querySelectorAll(".five-bn svg.five-svg path.five-line").length,
          recon: bd.querySelectorAll("table.five-bnr tbody tr").length } : null;
        var pv = card.querySelector(".mix-prov"); if (pv) pv.click();
        var pt = card.querySelector(".mix-prov-t:not([hidden])"); X.provOpen = pt ? pt.textContent.slice(0, 30) : "";
        var ps = pg.querySelector(".five-card .five-det select.five-per");
        if (ps && ps.options.length > 1) { var a0 = (pg.querySelector(".five-card .five-det .note") || {}).textContent || ""; ps.value = "0"; ps.dispatchEvent(new Event("change"));
          var a1 = (pg.querySelector(".five-card .five-det .note") || {}).textContent || ""; X.perChange = a0 !== a1; X.nPer = ps.options.length; }
        next();
      });
    }
    function last() {
      pickInst(tab, /^AQR$/);
      var pg = tab.querySelector(".pf5-main");
      openAll(pg, function () { setTimeout(finish, 400); });
    }
    next();
  }"""
T.PROBE = (T.PROBE.replace('"#news"', '"#profiles"')
           .replace('var tab = document.getElementById("tab-news");\n    var out', 'var tab = document.getElementById("tab-profiles");\n    var out')
           .replace("hidden: tab ? tab.hidden : null", "hidden: tab ? tab.hidden : null, five: window.__five || {}")
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".pf5-main > .card").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".five-premise")')   # 規格 T：改前 .prof-limits（已收進收合區）
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));', READY)
           .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
                    "if (ready || Date.now() - t0 > 20000) setTimeout(views, 300); else setTimeout(poll, 100);\n  }" + VIEWS))
T.PROBE = with_see(with_lim(T.PROBE))     # 2026-12-07：「看到什麼」收在預設關閉的 prof-seefold（tests/seefold_js.py）
assert "tab-news" not in T.PROBE and "__five" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge


def make_judge(P, E):
    """P＝profiles.json、E＝test_prof_simple.expect() 的結果（鍵是機構 key）。focus 五家的標籤與期望都取自 JSON。"""
    by_label = {x["label"]: x["key"] for x in P["institutions"]}
    focus = [x["label"] for k in P.get("focus") or [] for x in P["institutions"] if x["key"] == k and k in E]

    def judge(res):
        f = [x.replace("時事分頁", "機構檔案分頁").replace("時事", "機構檔案").replace("#news", "#profiles") for x in _judge(res)]
        M = res.get("five") or {}
        I = {x["lab"]: x for x in M.get("insts") or []}
        miss = [k for k in focus if k not in I]
        if miss or len(focus) < 5:
            f.append(f"focus 沒切到：{miss}（按鈕 {M.get('chips')}；JSON 的 focus {focus}）")
        print("    圖數：" + "；".join(f"{k} {I[k].get('charts')}" for k in focus if k in I))
        for lab in focus:
            x = I.get(lab)
            if not x:
                continue
            e = E[by_label[lab]]
            bad = []
            t = x["titles"]
            if not x["card"]:
                bad.append(f"沒有五大市場卡 {t}")
            else:
                # 規格 T：改前＝卡片順序「一句話看懂 < 五大市場 < 13F 持股明細」、premise 三句都要有、五列固定（股、債、匯、商品、現金）且每列有數值或「沒有公開資料」。
                # 改後＝主卡在收合區之前（收合區預設關）、13F 那句必有、「分母不同」只在有 ≥ 2 個來源時、「N-PORT 只是」只在有 N-PORT 的機構。
                # 規格 T2：來源數、有沒有 N-PORT 改由 JSON 算（改前：來源數讀頁面自己的來源列、N-PORT 是寫死的三家名單）；成段的類別＝JSON 規則算出的清單（改前：只檢查是六類的子集且順序對）
                if t != [f"{lab}：看得到的資產類別"] or not x.get("beforeFold") or not x.get("foldClosed"):
                    bad.append(f"主卡 {t}、在收合區之前 {x.get('beforeFold')}、收合區關著 {x.get('foldClosed')}")
                pe = e["premise"]
                if not x["premise"] or x.get("preNp") != pe["nport"] or x.get("preDen") != pe["den"] or x.get("nsrc") != len(e["srcs"]):
                    bad.append(f"限制沒有收在預設關閉的「讀這些數字要知道」點開處、點開看不到或句子不對（N-PORT {x.get('preNp')}／應 {pe['nport']}、分母不同 {x.get('preDen')}／應 {pe['den']}、來源列 {x.get('nsrc')} 條／JSON {len(e['srcs'])} 個）")
                # 規格 T2：改前 gapInDetails（每個類別段裡常駐一段「13F 只看得到 ETF 形式…」，不能藏在點開裡；規格 T 之後那段已不存在，斷言空轉）。
                # 改後：那句限制收成限制框裡的一句（「…真正的債券、期貨、外匯遠期與交換沒有公開資料（Form PF 不公開）」）；13F 有股市以外的類別看得到的機構，限制框（2026-12-05 起收在預設關閉的 lim-fold，x["premise"] 已檢查點開看得到）要有它
                if x.get("preEtf") != (pe["f13"] and pe["etf"]):
                    bad.append(f"限制框的「Form PF 不公開」那句 {x.get('preEtf')}（13F 有股市以外的類別看得到：{pe['etf']}）")
                mks = [r["mk"] for r in x["rows"]]
                if mks != e["vis"]:
                    bad.append(f"類別段落 {mks}（JSON 規則算出 {e['vis']}）")
                n13 = nnp = ncell = 0
                for r in x["rows"]:
                    ec = (e["cats"].get(r["mk"]) or {}).get("cells") or {}
                    norm = sorted(k for k, v in ec.items() if v["how"] == "normal")
                    line = sorted(k for k, v in ec.items() if v["how"] != "normal")
                    n13 += "13f" in ec
                    nnp += "nport" in ec and r["mk"] != "other"
                    ncell += len(ec)
                    # 規格 T2：改前「全 0 的來源畫了圖」讀 [data-flat0]（已不存在）；改後：畫出來的格子＝JSON 算出看得到的來源（每一期都是 0 的來源不畫），一般格有圖、微量／常數格只有一行沒有圖
                    if sorted(c["kind"] for c in r["cells"]) != norm or sorted(m["kind"] for m in r["minis"]) != line:
                        bad.append(f"{r['mk']}：有圖的格 {[c['kind'] for c in r['cells']]}／一行的格 {[m['kind'] for m in r['minis']]}（JSON 算出 {norm}／{line}）")
                    if any(m["svg"] or not m["lv"] for m in r["minis"]):
                        bad.append(f"{r['mk']}：只寫一行的格畫了圖或沒有最新值（{r['minis']}）")
                    # 規格 T2：改前每個類別段都要有數值、分母、折線；改後只有「有一般格」的段要（只有微量／常數格的段是一行字，最新值由上一條檢查）
                    if norm and not (r["vals"] >= len(norm) and r["dens"] >= len(norm)):
                        bad.append(f"{r['mk']}：沒有數值／分母（{r}）")
                    if norm and any(c["svg"] < 1 for c in r["cells"]):
                        bad.append(f"{r['mk']}：沒有折線")
                    # 規格 T2：還原規格 T 拿掉的斷言——每個有圖的來源格都要有「看到什麼」，唯一例外是「其他」的 13F 格（JSON 的 other13.see 只講一個子類，和圖對不上，不放）
                    # 2026-12-07：那一句收在預設關閉的「看到什麼」點開處、點開看得到（seeOk；改前只數有沒有這一句）
                    for c in r["cells"]:
                        want = 0 if (r["mk"] == "other" and c["kind"] == "13f") else 1
                        if c["see"] != want or c["seeOk"] != want:
                            bad.append(f"{r['mk']}/{c['kind']}：「看到什麼」{c['see']} 句、收在預設關閉的點開處而且點開看得到 {c['seeOk']} 句（應 {want}）")
                    if not r["btn"] and ("13f" in ec or (r["mk"] != "other" and ec)):     # 規格 T：只有資產負債表「其餘」的「其他」段沒有明細可看
                        bad.append(f"{r['mk']}：沒有「看標的」按鈕")
                if x.get("t13", 0) != n13:      # 規格 T：改前「應 5」（每列一張）；改後＝有 13F 格的段數（規格 T2：由 JSON 算，含只寫一行的 13F 格）
                    bad.append(f"點「看標的」後 13F 表 {x.get('t13')} 張（應 {n13}）")
                if pe["nport"] and (x.get("npSides", 0) != nnp or x.get("tnp", 0) < 3):     # 規格 T：改前「應 5」；改後＝有 N-PORT 格的段數
                    bad.append(f"N-PORT 基金明細：畫出 {x.get('npSides')} 段多空（應 {nnp}）、表 {x.get('tnp')} 張（應 ≥ 3；沒有部位的那一邊寫「沒有」）")
                bn = x.get("bondNotes") or {}
                if lab == "Berkshire Hathaway" and not (bn.get("tbl", 0) >= 2 and bn.get("lines", 0) >= 2 and bn.get("recon", 0) >= 10):
                    bad.append(f"波克夏債市點開沒有債券依類型的表與折線 {bn}")
                if lab == "Berkshire Hathaway" and x.get("tbs", 0) < 3:
                    bad.append(f"資產負債表逐年表 {x.get('tbs')} 張（應 3：股、債、現金）")
                if x.get("junkDet") is None or x.get("junkDet"):
                    bad.append(f"「看標的」都打開後主卡有字面 null／undefined／NaN：{x.get('junkDet')}")
                if x.get("dupTicks"):
                    bad.append(f"{x['dupTicks']} 張折線的縱軸刻度標籤重複")
                if x["prov"] < ncell or not (x.get("provOpen") or "").startswith("來源"):      # 規格 T：改前 ≥ 5（五列各一）；改後 ≥ 來源格數（每格一個來源；規格 T2：格數由 JSON 算）
                    bad.append(f"來源（{x['prov']} 個、應 ≥ {ncell}；點開 {x.get('provOpen')}）")
                if x.get("nPer", 0) > 1 and not x.get("perChange"):
                    bad.append("期的下拉沒有改明細")
            if bad:
                f.append(f"{lab}：{'；'.join(bad)}")
        return f
    return judge


def main():
    root = pathlib.Path(sys.argv[sys.argv.index("--root") + 1]).resolve() if "--root" in sys.argv else T.ROOT
    pj = root / "docs" / "data" / "profiles.json"
    if not pj.exists():
        print(f"SKIP：{pj} 不存在（先 python3 gfd.py build --public）")
        return 2
    P = json.loads(pj.read_text(encoding="utf-8"))
    T.judge = make_judge(P, PS.expect(P, root, P.get("focus") or None))
    return T.main()


if __name__ == "__main__":
    sys.exit(main())
