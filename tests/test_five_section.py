#!/usr/bin/env python3
"""網頁測試（2026-11-27，規格 M）：機構檔案分頁的「五大市場：比例、走勢與標的」卡（web/js/26-five.js）在 file／http、390／1280、亮／暗下：
沒有 JS 錯誤、沒有橫向捲動、對比足夠；focus 五家都切過：每家都有這張卡，在「一句話看懂」之後、「13F 持股明細」之前；
限制（不同來源分母不同、13F 只有美國上市的多頭、N-PORT 只是公開基金）常駐、不在點開裡；五列（股市、債市、匯市、商品、現金）每列都有數值與分母，
而且至少一張 SVG 折線或明確的「沒有公開資料」；點「看標的」會出現表格（13F 明細；N-PORT 三家另有基金多空表；波克夏另有資產負債表逐年表）。
量對比與橫捲時停在 AQR、五列的標的都打開。探針沿用 tests/test_news_tab.py。

用法：python3 tests/test_five_section.py [--root 專案根目錄]（先 python3 gfd.py analyze && python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

# 2026-12-03 規格 T：這張卡改寫成分頁主卡（.pf5-main，在收合區外面），只畫「看得到」的類別；下面標「規格 T」的斷言是跟著新版面改的
READY = ('var tab = document.getElementById("tab-profiles");\n'
         '    var ready = tab && !tab.hidden && (tab.querySelector(".pf5-main .card") || tab.querySelector(".empty:not(.loading)"));')
VIEWS = r"""
  function wait(cond, then, t1) { t1 = t1 || Date.now(); if (cond() || Date.now() - t1 > 15000) setTimeout(then, 80); else setTimeout(function () { wait(cond, then, t1); }, 100); }
  function pickInst(tab, re) {
    var c = Array.prototype.find.call(tab.querySelectorAll(".prof-inst .chip"), function (x) { return re.test(x.textContent); });
    if (c) { c.click(); return true; }
    var s = tab.querySelector(".prof-inst select.prof-other");
    var o = s && Array.prototype.find.call(s.options, function (x) { return re.test(x.textContent); });
    if (o) { s.value = o.value; s.dispatchEvent(new Event("change")); return true; }
    return false;
  }
  function rowInfo(r) {
    var gap = r.querySelector(".five-gap"); var nod = r.querySelectorAll(".five-nodata").length;
    return { mk: r.dataset.mk, vals: r.querySelectorAll(".five-val").length, dens: r.querySelectorAll(".five-den").length, svgs: r.querySelectorAll("svg.five-svg path.five-line").length,
      see: r.querySelectorAll(".five-see").length, srcs: r.querySelectorAll(".five-src").length, flat0: r.querySelectorAll(".five-src[data-flat0]").length, nodata: (gap && gap.textContent.indexOf("沒有公開資料") >= 0) || nod > 0, gapInDetails: !!(gap && gap.closest("details")), btn: !!r.querySelector(".five-btn") };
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
        rowKinds: card ? Array.prototype.map.call(card.querySelectorAll(".five-row[data-mk]"), function (r) { return Array.prototype.map.call(r.querySelectorAll(".five-src"), function (c) { return c.dataset.kind; }); }) : [], rows: card ? Array.prototype.map.call(card.querySelectorAll(".five-row[data-mk]"), rowInfo) : [],
        premise: !!(pre && !pre.closest("details") && pre.getClientRects().length && /13F 只有美國上市的多頭/.test(pre.textContent)),
        preNp: !!(pre && /N-PORT 只是/.test(pre.textContent)), preDen: !!(pre && /分母不同/.test(pre.textContent)), nsrc: card ? (card.querySelector(".pf5-srcline").textContent.match(/——/g) || []).length : 0,
        prov: card ? card.querySelectorAll(".mix-prov").length : 0,
        flat0: card ? card.querySelectorAll(".five-src[data-flat0]").length : 0,
        flat0Svg: card ? card.querySelectorAll(".five-src[data-flat0] svg").length : 0,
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
assert "tab-news" not in T.PROBE and "__five" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge
FOCUS = ["Berkshire Hathaway", "Man Group", "AQR", "D. E. Shaw", "Bridgewater"]
NP_INST = {"Bridgewater", "AQR", "Man Group"}
MKS = ["equity", "bond", "fx", "commodity", "cash"]


def judge(res):
    f = [x.replace("時事分頁", "機構檔案分頁").replace("時事", "機構檔案").replace("#news", "#profiles") for x in _judge(res)]
    M = res.get("five") or {}
    I = {x["lab"]: x for x in M.get("insts") or []}
    miss = [k for k in FOCUS if k not in I]
    if miss:
        f.append(f"focus 沒切到：{miss}（按鈕 {M.get('chips')}）")
    print("    圖數：" + "；".join(f"{k} {I[k].get('charts')}（全 0 不畫 {I[k].get('flat0')} 格）" for k in FOCUS if k in I))
    for lab in FOCUS:
        x = I.get(lab)
        if not x:
            continue
        bad = []
        t = x["titles"]
        if not x["card"]:
            bad.append(f"沒有五大市場卡 {t}")
        else:
            # 規格 T：改前＝卡片順序「一句話看懂 < 五大市場 < 13F 持股明細」、premise 三句都要有、五列固定（股、債、匯、商品、現金）且每列有數值或「沒有公開資料」。
            # 改後＝主卡在收合區之前（收合區預設關）、13F 那句必有、「分母不同」只在有 ≥ 2 個來源時、「N-PORT 只是」只在有 N-PORT 的三家；成段的類別依序是規格的六類的子集（看不到的不成段，另見 test_prof_simple.py 對 JSON 的核對）
            if t != [f"{lab}：看得到的資產類別"] or not x.get("beforeFold") or not x.get("foldClosed"):
                bad.append(f"主卡 {t}、在收合區之前 {x.get('beforeFold')}、收合區關著 {x.get('foldClosed')}")
            if not x["premise"] or x.get("preNp") != (lab in NP_INST) or x.get("preDen") != (x.get("nsrc", 0) > 1):
                bad.append(f"限制沒有常駐或句子不對（N-PORT {x.get('preNp')}、分母不同 {x.get('preDen')}、來源 {x.get('nsrc')} 個）")
            mks = [r["mk"] for r in x["rows"]]
            if not mks or mks != [m for m in MKS + ["other"] if m in mks]:
                bad.append(f"類別段落不對 {mks}")
            for r in x["rows"]:
                if r["gapInDetails"]:
                    bad.append(f"{r['mk']}：看不到的說明藏在點開裡")
                if not (r["vals"] >= 1 and r["dens"] >= 1):
                    bad.append(f"{r['mk']}：沒有數值／分母（{r}）")
                if not r["svgs"] >= 1:
                    bad.append(f"{r['mk']}：沒有折線")
            for r, k in zip(x["rows"], x.get("rowKinds") or []):     # 規格 T：只有資產負債表「其餘」的「其他」段沒有明細可看（改前那一段也沒有按鈕、也沒有檢查）
                if r["vals"] and not r["btn"] and ("13f" in k or (r["mk"] != "other" and k)):
                    bad.append(f"{r['mk']}：沒有「看標的」按鈕")
            ncell = sum(len(k) for k in x.get("rowKinds") or [])
            n13 = sum(1 for k in x.get("rowKinds") or [] if "13f" in k)
            nnp = sum(1 for m, k in zip(mks, x.get("rowKinds") or []) if "nport" in k and m != "other")
            if x.get("t13", 0) != n13:      # 規格 T：改前「應 5」（每列一張）；改後＝有 13F 格的段數
                bad.append(f"點「看標的」後 13F 表 {x.get('t13')} 張（應 {n13}）")
            if (lab in NP_INST) and (x.get("npSides", 0) != nnp or x.get("tnp", 0) < 3):     # 規格 T：改前「應 5」；改後＝有 N-PORT 格的段數
                bad.append(f"N-PORT 基金明細：畫出 {x.get('npSides')} 段多空（應 {nnp}）、表 {x.get('tnp')} 張（應 ≥ 3；沒有部位的那一邊寫「沒有」）")
            bn = x.get("bondNotes") or {}
            if lab == "Berkshire Hathaway" and not (bn.get("tbl", 0) >= 2 and bn.get("lines", 0) >= 2 and bn.get("recon", 0) >= 10):
                bad.append(f"波克夏債市點開沒有債券依類型的表與折線 {bn}")
            if lab == "Berkshire Hathaway" and x.get("tbs", 0) < 3:
                bad.append(f"資產負債表逐年表 {x.get('tbs')} 張（應 3：股、債、現金）")
            if x.get("flat0Svg"):
                bad.append(f"全 0 的來源畫了圖（{x['flat0Svg']} 張）")
            if x.get("dupTicks"):
                bad.append(f"{x['dupTicks']} 張折線的縱軸刻度標籤重複")
            if x["prov"] < ncell or not (x.get("provOpen") or "").startswith("來源"):      # 規格 T：改前 ≥ 5（五列各一）；改後 ≥ 來源格數（每格一個來源）
                bad.append(f"來源（{x['prov']} 個、應 ≥ {ncell}；點開 {x.get('provOpen')}）")
            if x.get("nPer", 0) > 1 and not x.get("perChange"):
                bad.append("期的下拉沒有改明細")
        if bad:
            f.append(f"{lab}：{'；'.join(bad)}")
    return f


T.judge = judge

if __name__ == "__main__":
    sys.exit(T.main())
