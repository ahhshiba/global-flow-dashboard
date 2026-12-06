#!/usr/bin/env python3
"""網頁測試（2026-11-26，規格 J）：機構檔案分頁的「總資產配置（公開看得到的部分）」、13F 持股明細、N-PORT 基金明細、波克夏資產負債表、跨機構總表
（web/js/25-alloc.js）在 file／http、390／1280、亮／暗下：沒有 JS 錯誤、沒有橫向捲動、對比足夠；
跨機構總表 11 列、事實前提收在預設關閉的限制收合裡（2026-12-05 起；點開後看得到、含 Form PF）；11 家都有配置卡，而且在「一句話看懂」之後、「投資習性」之前；
持股明細的年份下拉、產業籤、搜尋框都會改表；點配置卡 13F 欄的產業列會跳到明細並套用那個產業；N-PORT 三家有基金明細表；
波克夏有資產負債表卡；數字可以點開看來源。
2026-12-07（擁有者：「最新占比 0% 的細小類別拿掉」「以收合為主」）：配置卡的類別表與各來源小圖不列最新一期顯示為 0 的類別（例：N-PORT 外匯「多 0%／空 0%」）、
13F 欄不列顯示為 0.0% 的產業，另有一句交代拿掉了哪些（文字、小圖列數由這支程式從 docs/data/profiles.json 算）；波克夏 13F 持股明細卡的產業表、長條、按鈕同樣不列 0.0% 的產業，對帳那行不變；
「看到什麼」改成只數收在預設關閉的點開處、點開後看得到的句子（tests/seefold_js.py）。量對比與橫捲時停在 AQR（表最多），所有「點開」打開。探針沿用 tests/test_news_tab.py。

用法：python3 tests/test_alloc_section.py [--root 專案根目錄]（先 python3 -m gfd.inst13f --profiles && python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import json
import pathlib
import re
import sys
from decimal import Decimal, ROUND_HALF_UP

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402
from seefold_js import with_see     # noqa: E402

# 2026-12-03 規格 T：這些卡片收進分頁最下面的收合區（details.pf5-fold，預設關、點開才畫）：探針先把它打開；開著時換機構會重畫
OPEN_FOLD = 'var __pf = tab && tab.querySelector("details.pf5-fold"); if (__pf && !__pf.open) { __pf.open = true; if (__pf._draw) __pf._draw(); }\n'
READY = ('var tab = document.getElementById("tab-profiles");\n    ' + OPEN_FOLD +
         '    var ready = tab && !tab.hidden && (tab.querySelector(".prof-page .card") || tab.querySelector(".empty:not(.loading)"));')
VIEWS = r"""
  function wait(cond, then, t1) { t1 = t1 || Date.now(); if (cond() || Date.now() - t1 > 15000) setTimeout(then, 50); else setTimeout(function () { wait(cond, then, t1); }, 100); }
  function pickInst(tab, re) {
    var c = Array.prototype.find.call(tab.querySelectorAll(".prof-inst .chip"), function (x) { return re.test(x.textContent); });
    if (c) { c.click(); return; }
    var s = tab.querySelector(".prof-inst select.prof-other");
    var o = s && Array.prototype.find.call(s.options, function (x) { return re.test(x.textContent); });
    if (o) { s.value = o.value; s.dispatchEvent(new Event("change")); }
  }
  // 2026-12-07「最新 0% 的細小類別拿掉」：一段文字裡的百分比全部顯示為 0（0%／0.0%／0.00%），而且至少有一個
  function allZero(t) { var m = (t || "").match(/[−-]?\d+(?:\.\d+)?%/g); return !!m && m.every(function (x) { return /^[−-]?0(\.0+)?%$/.test(x); }); }
  function zeroOf(root, sel) { return root ? Array.prototype.filter.call(root.querySelectorAll(sel), function (r) { return allZero(r.getAttribute("aria-label") || r.textContent); }).map(function (r) { return (r.getAttribute("aria-label") || r.textContent).slice(0, 30); }) : []; }
  function firstRow(tab) { var r = tab.querySelector(".mix-hold table.mix-tbl tbody tr"); return r ? r.textContent : ""; }
  function views() {
    var tab = document.getElementById("tab-profiles"); var R = window.__mix = { insts: [] };
    var xt = tab.querySelector(".mix-cross");
    R.cross = xt ? xt.querySelectorAll("table.mix-xt tbody tr").length : 0;
    var pre = xt && xt.querySelector(".mix-premise");
    // 2026-12-05 擁有者：橘色限制框預設收起（web/js/89-limfold.js）→ 事實前提要在預設關閉的 details.lim-fold 裡、摘要「事實前提」、點開後看得到；
    // 改前：!pre.closest("details:not(.pf5-fold)") && pre.getClientRects().length（常駐）
    R.premise = !!(pre && limShownIn(pre, ".pf5-fold") && limFold(pre).firstElementChild.textContent === "事實前提" && pre.textContent.indexOf("Form PF") >= 0);   // 規格 T：跨機構總表收進收合區；改前 closest("details")，改後只排除收合區本身，其他 <details> 仍算藏起來
    R.crossAfterCrash = !!(xt && tab.querySelector(".prof-crash") && (tab.querySelector(".prof-crash").compareDocumentPosition(xt) & 4));
    var picks = Array.prototype.map.call(tab.querySelectorAll(".prof-inst .chip"), function (c) { return c.textContent; });
    var sel = tab.querySelector(".prof-inst select.prof-other");
    if (sel) Array.prototype.forEach.call(sel.options, function (o) { if (o.value) picks.push(o.textContent); });
    picks.forEach(function (lab) {
      pickInst(tab, new RegExp("^" + lab.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "$"));
      var pg = tab.querySelector(".prof-page");
      var titles = Array.prototype.map.call(pg.querySelectorAll(":scope > .card > .card-h h3"), function (x) { return x.textContent; });
      R.insts.push({ lab: lab, titles: titles, items: pg.querySelectorAll(".mix-card table.mix-see tbody tr").length, cls: pg.querySelectorAll(".mix-card table.mix-cls tbody tr").length,
        // 2026-12-07：「看到什麼」收在預設關閉的 details.prof-seefold；改成只數「收著、點開後看得到」的句子（改前：數 .prof-see-line 有幾個）
        see: Array.prototype.filter.call(pg.querySelectorAll(".mix-card .prof-see-line"), function (p) { return seeShown(p); }).length, prov: pg.querySelectorAll(".mix-card .mix-prov").length, np: !!pg.querySelector(".mix-np"), bs: !!pg.querySelector(".mix-bs"),
        key: (tab.querySelector(".pf5-main .pf5-card") || { dataset: {} }).dataset.inst || "",
        zeroTbl: zeroOf(pg, ".mix-card table.mix-cls tbody tr"), zeroViz: zeroOf(pg, '.mix-card [data-viz="mix-class"] .viz-row'), vizRows: pg.querySelectorAll('.mix-card [data-viz="mix-class"] .viz-row').length,
        zeroNote: (pg.querySelector(".mix-card .mix-zero") || {}).textContent || "",
        bsRows: pg.querySelectorAll(".mix-bs table.mix-bst tbody tr").length, bsNone: !!pg.querySelector(".mix-bs .mix-bs-none"), bsLines: pg.querySelectorAll(".mix-bs svg.prof-lines").length,
        premise: limShownIn(pg.querySelector(".mix-card .mix-premise"), ".pf5-fold") });   // 2026-12-05：改成收在預設關閉的 lim-fold 裡、點開看得到（改前：不在 pf5-fold 以外的 details 裡）   // 規格 T：同上（改前 closest("details")）
    });
    pickInst(tab, /^AQR$/);
    wait(function () { return tab.querySelector(".mix-hold table.mix-tbl tbody tr") && tab.querySelector(".mix-np table.mix-npt"); }, function () {
      var H = R.hold = {};
      H.rows0 = tab.querySelectorAll(".mix-hold table.mix-tbl tbody tr").length; H.first0 = firstRow(tab);
      H.recon = (tab.querySelector(".mix-hold .mix-recon") || {}).textContent || "";
      var ys = tab.querySelector(".mix-hold select.mix-year"); H.years = ys ? ys.options.length : 0;
      if (ys) { ys.value = "0"; ys.dispatchEvent(new Event("change")); }
      H.first1 = firstRow(tab);
      ys = tab.querySelector(".mix-hold select.mix-year"); if (ys) { ys.value = String(ys.options.length - 1); ys.dispatchEvent(new Event("change")); }
      var chip = Array.prototype.find.call(tab.querySelectorAll(".mix-hold .mix-secs .chip"), function (c) { return /^科技/.test(c.textContent); });
      if (chip) chip.click();
      var secCells = Array.prototype.map.call(tab.querySelectorAll(".mix-hold table.mix-tbl tbody tr:not(.mix-oth) td:nth-child(6)"), function (t) { return t.textContent; });
      H.secRows = secCells.length; H.secOnly = secCells.length > 0 && secCells.every(function (t) { return t === "科技"; });
      var all = Array.prototype.find.call(tab.querySelectorAll(".mix-hold .mix-secs .chip"), function (c) { return c.textContent === "全部"; }); if (all) all.click();
      var q = tab.querySelector(".mix-hold input.mix-q"); if (q) { q.value = "APPLE"; q.dispatchEvent(new Event("input")); }
      var qr = Array.prototype.map.call(tab.querySelectorAll(".mix-hold table.mix-tbl tbody tr"), function (t) { return t.textContent; });
      H.qRows = qr.length; H.qOk = qr.length > 0 && qr.length < H.rows0 && qr.every(function (t) { return t.toUpperCase().indexOf("APPLE") >= 0; });
      q = tab.querySelector(".mix-hold input.mix-q"); if (q) { q.value = ""; q.dispatchEvent(new Event("input")); }
      var sb = Array.prototype.find.call(tab.querySelectorAll(".mix-card button.mix-sec"), function (b) { return b.dataset.sec === "醫療"; }) || tab.querySelector(".mix-card button.mix-sec");
      H.jumpSec = sb ? sb.dataset.sec : null;
      if (sb) sb.click();
      var pressed = tab.querySelector(".mix-hold .mix-secs .chip[aria-pressed=true]");
      H.jumpPressed = pressed ? pressed.textContent : "";
      var pv = tab.querySelector(".mix-card .mix-prov"); if (pv) pv.click();
      var pt = tab.querySelector(".mix-card .mix-prov-t:not([hidden])"); H.provOpen = pt ? pt.textContent.slice(0, 40) : "";
      H.npRows = tab.querySelectorAll(".mix-np table.mix-npt tbody tr").length;
      var mk = tab.querySelectorAll(".mix-np .mix-mk .chip"); H.npMk = mk.length;
      if (mk.length > 1) mk[1].click();
      H.npRows2 = tab.querySelectorAll(".mix-np table.mix-npt tbody tr").length;
      H.npRecon = (tab.querySelector(".mix-np .mix-recon") || {}).textContent || "";
      // 2026-12-07：13F 持股明細卡的產業（長條、表、按鈕）——比重顯示為 0.0% 的不列，另寫一句；用波克夏（最新一年有顯示為 0.0% 的產業時才測得到）
      pickInst(tab, /^Berkshire Hathaway$/);
      wait(function () { var c = tab.querySelector(".pf5-main .pf5-card"); return c && c.dataset.inst === "berkshire" && tab.querySelector(".mix-hold table.mix-sectbl tbody tr") && tab.querySelector(".mix-hold .mix-secs .chip"); }, function () {
        var hd = tab.querySelector(".mix-hold");
        R.sec = { tbl: Array.prototype.map.call(hd.querySelectorAll("table.mix-sectbl tbody tr"), function (r) { return [r.cells[0].textContent, r.cells[1].textContent]; }),
          viz: hd.querySelectorAll('[data-viz="hold-sector"] .viz-row').length, zeroViz: zeroOf(hd, '[data-viz="hold-sector"] .viz-row'),
          chips: Array.prototype.map.call(hd.querySelectorAll(".mix-secs .chip"), function (c) { return c.textContent; }), note: (hd.querySelector(".mix-secviz .mix-zero") || {}).textContent || "",
          recon: (hd.querySelector(".mix-recon") || {}).textContent || "" };
        pickInst(tab, /^AQR$/);
        setTimeout(function () {
          limOpenAll(tab);
          setTimeout(finish, 400);
        }, 300);
      });
    });
  }"""
T.PROBE = (T.PROBE.replace('"#news"', '"#profiles"')
           .replace('var tab = document.getElementById("tab-news");\n    var out', 'var tab = document.getElementById("tab-profiles");\n    var out')
           .replace("hidden: tab ? tab.hidden : null", "hidden: tab ? tab.hidden : null, mix: window.__mix || {}")
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".prof-page > .card").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".prof-limits")')
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));', READY)
           .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
                    "if (ready || Date.now() - t0 > 20000) setTimeout(views, 300); else setTimeout(poll, 100);\n  }" + VIEWS))
T.PROBE = with_see(with_lim(T.PROBE))
assert "tab-news" not in T.PROBE and "__mix" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge
N_INST = 11
NP_INST = {"Bridgewater", "AQR", "Man Group"}
ZERO_RE = re.compile(r"^[−-]?0(\.0+)?%$")


def js_pct(v, d=1):
    """mixPct（web/js/25-alloc.js）：(100 * v).toFixed(d) + "%"。"""
    return str(Decimal(100 * v).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP)) + "%"


def zero_expect(root):
    """2026-12-07「最新 0% 的細小類別拿掉」的期望（由 JSON 算，不從頁面讀）：
    每家配置卡「最新一期顯示為 0、不列出」那句（沒有就是空字串）、各來源小圖剩幾列；波克夏持股明細最新一年剩下的產業與被拿掉的產業。"""
    P = json.loads((root / "docs" / "data" / "profiles.json").read_text(encoding="utf-8"))
    out = {}
    for x in P["institutions"]:
        V = x.get("mix")
        if not V:
            continue
        segs, rows = [], 0
        for col in V["cols"]:
            cells = col.get("cells") or {}
            def gone(e, col=col):
                if not e:
                    return False
                ts = [js_pct(e["long"], 0), js_pct(e["short"], 0)] if col.get("ls") else [js_pct(e["long"])]
                return all(ZERO_RE.match(t) for t in ts)
            names = [r["label"] for r in V["rows"] if gone(cells.get(r["id"]))]
            rows += len(V["rows"]) - len(names)
            if names:
                segs.append(f"{col['label'].split('（')[0]}：{'、'.join(names)}")
        c13 = next((c for c in V["cols"] if c.get("id") == "13f"), None)
        secs = [s for s, w in (c13 or {}).get("sectors") or [] if ZERO_RE.match(js_pct(w))]
        if secs:
            segs.append(f"13F 的產業：{'、'.join(secs)}")
        out[x["key"]] = dict(note=f"最新一期顯示為 0 的不列出（合計與其他比例不變）——{'；'.join(segs)}。" if segs else "", rows=rows)
    H = json.loads((root / "docs" / "data" / "holdings_berkshire.json").read_text(encoding="utf-8"))
    S = sorted(((H["years"][-1].get("recon") or {}).get("sectors") or {}).items(), key=lambda kv: -kv[1])
    keep = [[k, js_pct(w)] for k, w in S if not ZERO_RE.match(js_pct(w))]
    gone = [k for k, w in S if ZERO_RE.match(js_pct(w))]
    out["_sec"] = dict(keep=keep, gone=gone, note=f"比重顯示為 0.0% 的產業不列出（合計不變）：{'、'.join(gone)}。" if gone else "")
    return out


ZERO = {}


def judge(res):
    f = [x.replace("時事分頁", "機構檔案分頁").replace("時事", "機構檔案").replace("#news", "#profiles") for x in _judge(res)]
    M = res.get("mix") or {}
    if M.get("cross") != N_INST:
        f.append(f"跨機構總表 {M.get('cross')} 列（應 {N_INST}）")
    if not M.get("premise"):
        f.append("跨機構總表的事實前提沒有收在預設關閉的「事實前提」點開處、點開看不到（或缺 Form PF）")
    if not M.get("crossAfterCrash"):
        f.append("跨機構總表沒有在科技股大跌卡之後")
    I = M.get("insts") or []
    if len(I) != N_INST:
        f.append(f"切了 {len(I)} 家（應 {N_INST}）")
    for x in I:
        t = x["titles"]
        bad = []
        try:
            i1, im = t.index("一句話看懂"), t.index("總資產配置（公開看得到的部分）")
            ih = t.index("投資習性（13F 美股多頭部位）") if "投資習性（13F 美股多頭部位）" in t else len(t)
            if not (i1 < im < ih):
                bad.append(f"卡片順序 {t}")
        except ValueError:
            bad.append(f"沒有配置卡 {t}")
        if "13F 持股明細（可以點進去看標的）" not in t:
            bad.append("沒有持股明細卡")
        if x["items"] < 3 or x["cls"] < 6 or x["see"] < 1 or x["prov"] < 3 or not x["premise"]:
            bad.append(f"配置卡內容不足（看得到多少 {x['items']} 列、類別 {x['cls']} 列、看到什麼 {x['see']}、來源 {x['prov']}、前提 {x['premise']}）")
        # 2026-12-07「最新 0% 的細小類別拿掉」：配置卡的類別表、各來源小圖沒有「顯示為 0」的列；小圖的列數與那一句交代＝JSON 算出的
        z = ZERO.get(x.get("key"))
        if x.get("zeroTbl") or x.get("zeroViz"):
            bad.append(f"配置卡還列著最新一期顯示為 0 的項目（類別表 {x.get('zeroTbl')}、小圖 {x.get('zeroViz')}）")
        if not z or x.get("zeroNote") != z["note"] or x.get("vizRows") != z["rows"]:
            bad.append(f"配置卡「不列出」那句「{x.get('zeroNote')}」、小圖 {x.get('vizRows')} 列（JSON 算出「{(z or {}).get('note')}」、{(z or {}).get('rows')} 列；機構 {x.get('key')}）")
        if (x["lab"] in NP_INST) != x["np"]:
            bad.append(f"N-PORT 基金明細 {x['np']}")
        if (x["lab"] == "Berkshire Hathaway") != x["bs"]:
            bad.append(f"資產負債表卡 {x['bs']}")
        if x["bs"] and not ((x["bsRows"] >= 1 and x["bsLines"] >= 2) or (x["bsNone"] and x["bsLines"] >= 1)):
            bad.append(f"資產負債表卡內容不足（表 {x['bsRows']} 列、圖 {x['bsLines']}、還沒抓 {x['bsNone']}）")
        if bad:
            f.append(f"{x['lab']}：{'；'.join(bad)}")
    # 2026-12-07：波克夏 13F 持股明細卡的產業——表＝JSON 裡顯示不是 0.0% 的產業（照比重排序、數字相同）、長條同數、按鈕不含被拿掉的產業、沒有「0%」的按鈕；合計那行不變
    S, zs = M.get("sec") or {}, ZERO.get("_sec") or {}
    chips = [c for c in S.get("chips") or [] if c != "全部"]
    if (S.get("tbl") != zs.get("keep") or S.get("viz") != len(zs.get("keep") or []) or S.get("zeroViz") or S.get("note") != zs.get("note")
            or len(chips) != len(zs.get("keep") or [None]) or any(c.split(" ")[0] in (zs.get("gone") or []) or ZERO_RE.match(c.split(" ")[-1]) for c in chips) or "100.00%" not in (S.get("recon") or "")):
        f.append(f"波克夏持股明細的產業：表 {S.get('tbl')}、長條 {S.get('viz')} 條（顯示為 0 的 {S.get('zeroViz')}）、按鈕 {chips}、那一句「{S.get('note')}」、對帳列 {(S.get('recon') or '')[:30]}"
                 f"（JSON 算出 {zs.get('keep')}、不列出 {zs.get('gone')}、「{zs.get('note')}」）")
    if not zs.get("gone"):
        print("    注意：波克夏最新一年沒有比重顯示為 0.0% 的產業，「不列出」這條路徑這次沒有測到")
    H = M.get("hold") or {}
    if not (H.get("rows0", 0) >= 50 and H.get("years", 0) >= 20 and H.get("first1") and H.get("first1") != H.get("first0")):
        f.append(f"持股明細的年份下拉沒有改表 {dict((k, H.get(k)) for k in ('rows0', 'years'))}／{(H.get('first0') or '')[:30]}／{(H.get('first1') or '')[:30]}")
    if not H.get("secOnly"):
        f.append(f"產業籤沒有只列那個產業（{H.get('secRows')} 列）")
    if not H.get("qOk"):
        f.append(f"搜尋框沒有篩表（{H.get('qRows')} 列）")
    if not H.get("jumpSec") or not (H.get("jumpPressed") or "").startswith(H.get("jumpSec") or "?"):
        f.append(f"點產業列沒有套用到明細（點 {H.get('jumpSec')}、明細選中 {H.get('jumpPressed')}）")
    if "100.00%" not in (H.get("recon") or "") or "封面" not in (H.get("recon") or ""):
        f.append(f"明細的對帳列不對：{(H.get('recon') or '')[:80]}")
    if not H.get("provOpen", "").startswith("來源"):
        f.append(f"點數字沒有展開來源 {H.get('provOpen')}")
    if H.get("npRows", 0) < 3 or H.get("npMk", 0) < 2 or "對帳" not in (H.get("npRecon") or ""):
        f.append(f"N-PORT 基金明細不足（{H.get('npRows')} 列、{H.get('npMk')} 類）")
    return f


T.judge = judge

if __name__ == "__main__":
    _root = pathlib.Path(sys.argv[sys.argv.index("--root") + 1]).resolve() if "--root" in sys.argv else T.ROOT
    if not (_root / "docs" / "data" / "profiles.json").exists():
        print(f"SKIP：{_root}/docs/data/profiles.json 不存在（先 python3 gfd.py build --public）")
        sys.exit(2)
    ZERO.update(zero_expect(_root))
    print("  期望（最新一期顯示為 0、不列出）：" + "；".join(f"{k} {v['note'].split('——', 1)[1]}" for k, v in ZERO.items() if k != "_sec" and v["note"]) + f"；波克夏持股明細產業 {ZERO['_sec']['gone']}")
    sys.exit(T.main())
