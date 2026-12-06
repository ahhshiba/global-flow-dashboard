#!/usr/bin/env python3
"""網頁測試（2026-12-07）：「推論」分頁推論 1 的「每段的折線」——每顆段落鈕點過都不報錯（web/js/28-infer.js 的 infSegCharts／infChart）。

起因：點「1997 國際炒家狙擊港幣」會丟 TypeError（Cannot read properties of undefined (reading 'slice')，infX ← infChart），整張圖畫不出來。
根因在資料檔（gfd/infer.py 的 seg_charts）：四條線共用一個 dates，可是那其實只是最後一條線（商品）的日期；某一週只有商品缺值時，
股票、債券、外匯的數值比日期多一筆（1997 那一段：25 筆對 24 天）。前端的修法：數值筆數和日期筆數對不上的線先不畫、寫明原因，其餘照畫。

file／http × 390／1280 × 亮／暗。期望值由這支程式從 docs/data/infer.json 算，不從頁面讀：
  - 段落鈕的個數與名稱＝資料的 危機組＋修正組（照順序）。
  - 每一顆都點：點完那一顆是按下的狀態、沒有 JS 錯誤（含圖的重畫函式丟出的）；
    畫出的圖數＝這一段有的資料（期貨部位一張、Form PF 一張）、每張圖的線數與圖例＝資料裡筆數對得上而且有數值的線；每張圖旁有「看到什麼」。
  - 有線因為筆數對不上而沒畫的段：有一句說明（.inf-seg-skip），寫出是哪幾條線、幾筆對幾天；沒有這種線的段不能出現這句。
  - 全部點完後：沒有 JS 錯誤、整頁不橫捲、對比（沿用 tests/test_news_tab.py 的判準）。
等待一律等「畫面屬於目標狀態」；圖是在 requestAnimationFrame 才畫（10-core.js mount），無頭虛擬時間下點完之後常常不觸發，
停滯超過 1.2 秒就直接呼叫圖的 _render()（丟出的錯一樣記下來），並印出補畫次數。

用法：python3 tests/test_infer_segs.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面。
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

BASE = T._BASE_PROBE
READY_OLD = ('var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));')
POLL_OLD = "if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }"
assert BASE.count('document.getElementById("tab-news")') == 2 and BASE.count('"#news"') == 2 and READY_OLD in BASE and POLL_OLD in BASE, "test_news_tab.py 的探針改過了？"

STAGE = r"""
  function stage() {
    var tab = document.getElementById("tab-infer"), R = window.__segs = { chips: [], nudges: 0 };
    var box = tab && tab.querySelector(".inf-charts");
    if (!box) return finish();
    for (var d = box.closest("details"); d; d = d.parentElement && d.parentElement.closest("details")) d.open = true;     // 這一塊在「看數字」點開處
    var chipEls = function () { return Array.prototype.slice.call(box.querySelectorAll(".chips .chip")); };
    var names = R.names = chipEls().map(function (b) { return b.textContent; });
    var plots = function () { return Array.prototype.slice.call(box.querySelectorAll(".inf-segplot .inf-plot")); };
    var i = 0;
    function next() {
      if (i >= names.length) return setTimeout(finish, 200);
      var nm = names[i++], before = errs.length, t1 = Date.now(), nudged = 0;
      var b = chipEls().filter(function (x) { return x.textContent === nm; })[0];
      try { b.click(); } catch (e) { errs.push("click: " + ((e && e.stack) || e)); }
      (function wait() {
        var on = chipEls().filter(function (x) { return x.getAttribute("aria-pressed") === "true"; })[0];
        var ok = on && on.textContent === nm && plots().every(function (p) { return p.querySelector("svg"); });
        if (!ok && errs.length === before && Date.now() - t1 < 4000) {
          if (Date.now() - t1 > 1200 && !nudged) {      // rAF 沒來：直接呼叫圖的重畫函式（和頁面自己會做的是同一件事）
            nudged = 1;
            plots().forEach(function (p) { if (!p.querySelector("svg") && p._render) { R.nudges++; try { p._w = p.clientWidth; p._render(); } catch (e) { errs.push("render: " + ((e && e.stack) || e)); } } });
          }
          return setTimeout(wait, 100);
        }
        var sp = box.querySelector(".inf-segplot"), skip = sp.querySelector(".inf-seg-skip");
        R.chips.push({ nm: nm, pressed: !!(on && on.textContent === nm), errs: errs.slice(before).map(function (s) { return String(s).slice(0, 300); }),
          plots: plots().map(function (p) { var w = p.closest(".inf-plotwrap");
            return { svg: p.querySelectorAll("svg.inf-chart").length, lines: p.querySelectorAll("svg.inf-chart path.inf-line").length,
              legend: w ? Array.prototype.map.call(w.querySelectorAll(".inf-legend .hf-lg"), function (x) { return x.textContent; }) : [] }; }),
          seen: sp.querySelectorAll(".inf-seen").length, skip: skip ? skip.textContent : null, skipVis: skip ? skip.getClientRects().length > 0 : null,
          empty: !!sp.querySelector(".muted") });
        next();
      })();
    }
    next();
  }"""


def probe():
    p = BASE.replace('"#news"', '"#infer"').replace('document.getElementById("tab-news")', 'document.getElementById("tab-infer")')
    p = p.replace(READY_OLD, 'var ready = tab && !tab.hidden && (tab.querySelector(".inf-charts .chips .chip") || tab.querySelector(".empty:not(.loading)"));')
    p = p.replace("hidden: tab ? tab.hidden : null", "hidden: tab ? tab.hidden : null, segs: window.__segs || {}")
    p = p.replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".inf-charts .chips .chip").length')
    p = p.replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".inf-charts")')
    p = p.replace(POLL_OLD, "if (ready || Date.now() - t0 > 20000) setTimeout(stage, 300); else setTimeout(poll, 100);\n  }" + STAGE)
    assert "tab-news" not in p and "__segs" in p and "function stage" in p, "探針替換失敗（test_news_tab.py 的探針改過了？）"
    return p


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def expect(I):
    """每一段：名稱、該畫幾張圖、每張圖哪幾條線（筆數對得上、至少一個數值）、哪幾條線因為筆數對不上不畫。"""
    M = I["moves"]
    segs = {s["id"]: s for s in M["segs"]}
    out = []
    for sid in list(M["groups"]["crisis"]) + list(M["groups"]["correction"]):
        C = (M.get("charts") or {}).get(sid) or {}
        plots, bad, seen = [], [], 0
        cot = C.get("cot")
        if cot and cot.get("dates"):
            seen += 1
            ok = []
            for l in cot["lines"]:
                ds = l.get("dates") or cot["dates"]
                (ok if len(l["vals"]) == len(ds) else bad).append(dict(name=l["name"], nv=len(l["vals"]), nd=len(ds), any=any(is_num(v) for v in l["vals"])))
            if ok:
                plots.append(dict(legend=[l["name"] for l in ok], lines=sum(1 for l in ok if l["any"])))
        pf = C.get("pf")
        if pf:
            seen += 1
            plots.append(dict(legend=[l["name"] for l in pf["lines"]], lines=sum(1 for l in pf["lines"] if any(is_num(v) for v in l["vals"]))))
        out.append(dict(id=sid, name=segs[sid]["name"], plots=plots, bad=bad, seen=seen))
    return out


def make_judge(E):
    base = T.judge

    def judge(res):
        f = [x.replace("時事分頁", "推論分頁").replace("時事", "推論").replace("#news", "#infer") for x in base(dict(res, notes=True, text=max(res.get("text", 0), 200)))
             if "內容沒有畫出來" not in x]
        R = res.get("segs") or {}
        names = R.get("names") or []
        if names != [e["name"] for e in E]:
            f.append(f"段落鈕 {len(names)} 顆 {names[:3]}…（資料的危機組＋修正組 {len(E)} 段 {[e['name'] for e in E][:3]}…）")
        got = {c["nm"]: c for c in R.get("chips") or []}
        nline = 0
        for e in E:
            c = got.get(e["name"])
            if not c:
                f.append(f"「{e['name']}」沒有點到")
                continue
            bad = []
            if c["errs"]:
                bad.append(f"點了以後報錯：{c['errs'][:2]}")
            if not c["pressed"]:
                bad.append("點了以後這一顆不是按下的狀態")
            gp = c["plots"]
            if len(gp) != len(e["plots"]) or any(p["svg"] != 1 for p in gp):
                bad.append(f"圖 {len(gp)} 張、各有 svg {[p['svg'] for p in gp]}（資料應畫 {len(e['plots'])} 張）")
            else:
                for g, w in zip(gp, e["plots"]):
                    nline += g["lines"]
                    if g["lines"] != w["lines"] or g["legend"] != w["legend"]:
                        bad.append(f"線 {g['lines']} 條、圖例 {g['legend']}（資料應 {w['lines']} 條、{w['legend']}）")
            if c["seen"] != e["seen"]:
                bad.append(f"「看到什麼」{c['seen']} 句（應 {e['seen']}）")
            if e["bad"]:
                sk = c.get("skip") or ""
                if not sk or not c.get("skipVis") or any(b["name"] not in sk or f"{b['nv']} 筆對 {b['nd']} 天" not in sk for b in e["bad"]) or "先不畫" not in sk:
                    bad.append(f"有線因為筆數對不上沒畫（{[(b['name'], b['nv'], b['nd']) for b in e['bad']]}），卻沒有說明或說明沒寫出是哪幾條、幾筆對幾天：「{sk[:60]}」")
            elif c.get("skip"):
                bad.append(f"每條線的筆數都對得上，卻出現「先不畫」的說明：「{c['skip'][:40]}」")
            if not e["plots"] and not e["bad"] and not c.get("empty"):
                bad.append("這一段沒有可畫的資料，卻沒有寫「這一段沒有可畫的資料」")
            if bad:
                f.append(f"「{e['name']}」：{'；'.join(bad)}")
        print(f"    點了 {len(got)} 顆段落鈕、共 {nline} 條線；等不到 requestAnimationFrame 由測試補畫 {R.get('nudges')} 張")
        return f
    return judge


def main():
    root = pathlib.Path(sys.argv[sys.argv.index("--root") + 1]).resolve() if "--root" in sys.argv else T.ROOT
    ij = root / "docs" / "data" / "infer.json"
    if not ij.exists():
        print(f"SKIP：{ij} 不存在（先 python3 gfd.py build --public）")
        return 2
    E = expect(json.loads(ij.read_text(encoding="utf-8")))
    skipped = [(e["name"], [(b["name"], b["nv"], b["nd"]) for b in e["bad"]]) for e in E if e["bad"]]
    print(f"  期望：{len(E)} 段、共 {sum(len(e['plots']) for e in E)} 張圖、{sum(p['lines'] for e in E for p in e['plots'])} 條線；筆數對不上、不畫的線：{skipped or '沒有'}")
    if not skipped:
        print("  注意：目前資料裡沒有任何一段有筆數對不上的線，「先不畫」那句這次沒有測到（每顆段落鈕點過不報錯照測）")
    T.PROBE = probe()
    T.judge = make_judge(E)
    sys.argv = [sys.argv[0], "--root", str(root)]
    rc = T.main()
    print("INFER SEGS WEB TEST", "PASSED" if rc == 0 else ("SKIPPED" if rc == 2 else "FAILED"))
    return rc


if __name__ == "__main__":
    sys.exit(main())
