#!/usr/bin/env python3
"""網頁測試（2026-12-07）：「推論」分頁推論 1 的「每段的折線」（web/js/28-infer.js 的 infSegCharts／infChart；資料 gfd/infer.py 的 seg_charts）。

起因：點「1997 國際炒家狙擊港幣」會丟 TypeError，整張圖畫不出來；「2003 SARS」不報錯但股票、債券、外匯有一點被畫在差 4 天的位置。
根因在資料檔：四條線共用一個 dates，而且那其實只是最後一條線（商品）的日期。修法（第二輪）：資料檔每條線各帶自己的 dates（和 vals 等長），
前端每條線用自己的日期定位（橫軸是時間，不是第幾筆）；每個市場固定自己的顏色；滑過讀數時某條線那一天沒有值就顯示「—」。
前端的防線留著：數值筆數和日期筆數對不上的線不畫、寫一句說明（.inf-seg-skip）。

期望值全部由這支程式從 docs/data/infer.json 算，不從頁面讀。兩輪：
  一、真實資料：file／http × 390／1280 × 亮／暗（8 個組合）
    - 資料檔：每一段的期貨部位圖都是 股票／債券／外匯／商品 四條線，每條線有自己的 dates、和 vals 等長（沒有就是資料沒重算）。
    - 段落鈕的個數與名稱＝資料的 危機組＋修正組（照順序）。每一顆都點：點完是按下的狀態、沒有 JS 錯誤（含圖的重畫函式丟出的）。
    - 每一段畫出的圖數、每張圖的線（順序與代號）、圖例、每張圖旁的「看到什麼」＝資料。
    - 每條線的點數＝這條線有數值的筆數；每一點的橫向位置＝這條線「自己的日期」在時間軸上的位置（容許 0.06 px）；
      同一張圖所有點的縱向位置和數值是同一條直線關係（數值和日期沒有配錯）。
    - 每條線的顏色＝該市場固定的顏色（股票 --s1、債券 --s2、外匯 --s3、商品 --s4；Form PF 三個量同理），圖例與讀數的色塊相同。
    - 讀數（鍵盤左右鍵逐日走完）：走過的日子＝這張圖所有線日期的聯集；每一天每條線的讀數＝這條線那一天的值，那一天沒有值就是「—」；
      十字線的位置＝那一天；用滑鼠指到同一個位置得到同樣的讀數。
    - 沒有任何一段出現「先不畫」那句（.inf-seg-skip）；「1997 國際炒家狙擊港幣」四條線都在。
    - 全部點完後：沒有 JS 錯誤、整頁不橫捲、對比（沿用 tests/test_news_tab.py 的判準）。
  二、假資料副本（只測 http：docs/ 複製到暫存、改 data/infer.json；390 暗＋1280 亮）：防線
    - 甲 舊檔的形狀且筆數對不上（線沒有自己的 dates、頂層 dates 少一天）：對不上的線不畫＋說明句寫出哪幾條、幾筆對幾天；剩下那條線的顏色不變（商品仍是 --s4，不重新編號）。
    - 乙 一條線的數值多一筆：只有那條線不畫，其餘三條顏色不變。
    - 丙 四條線全部對不上：這張圖不畫、有說明句、不報錯；同一段的 Form PF 圖照畫（Form PF 另外拿掉第一條線：剩下的線顏色不變）。
    - 丁 舊檔的形狀但筆數對得上：退回頂層 dates，四條線照畫。
    - 戊 一條線少一天（數值與日期等長）：照畫，那一天這條線的讀數是「—」。
等待一律等「畫面屬於目標狀態」；圖是在 requestAnimationFrame 才畫（10-core.js mount），無頭虛擬時間下點完之後常常不觸發，
停滯超過 1.2 秒就直接呼叫圖的 _render()（丟出的錯一樣記下來），並印出補畫次數。

用法：python3 tests/test_infer_segs.py [--root 專案根目錄]（先 python3 -m gfd.infer --report、python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面。
"""
import copy
import datetime as dt
import decimal
import functools
import http.server
import json
import pathlib
import re
import shutil
import sys
import tempfile
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

BASE = T._BASE_PROBE
BASE_JUDGE = T.judge        # main() 會把 T.judge 換成這支的判斷；共用的那幾項（JS 錯誤、橫捲、對比）一律用原本的
READY_OLD = ('var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));')
POLL_OLD = "if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }"
assert BASE.count('document.getElementById("tab-news")') == 2 and BASE.count('"#news"') == 2 and READY_OLD in BASE and POLL_OLD in BASE, "test_news_tab.py 的探針改過了？"

# 每個市場固定的顏色（規格；不從頁面或程式讀）
COLORS = dict(equity="var(--s1)", bond="var(--s2)", fx="var(--s3)", commodity="var(--s4)", pf_eq_net="var(--s1)", pf_eq_long="var(--s2)", pf_cash="var(--s3)")
MARKETS = ["equity", "bond", "fx", "commodity"]
TOL_X = 0.06        # 線的座標在頁面上進位到 0.1 px
TOL_Y = 0.11

STAGE = r"""
  function stage() {
    var tab = document.getElementById("tab-infer"), R = window.__segs = { chips: [], nudges: 0 };
    var box = tab && tab.querySelector(".inf-charts");
    if (!box) return finish();
    for (var d = box.closest("details"); d; d = d.parentElement && d.parentElement.closest("details")) d.open = true;     // 這一塊在「看數字」點開處
    var chipEls = function () { return Array.prototype.slice.call(box.querySelectorAll(".chips .chip")); };
    var names = R.names = chipEls().map(function (b) { return b.textContent; });
    var plots = function () { return Array.prototype.slice.call(box.querySelectorAll(".inf-segplot .inf-plot")); };
    var colOf = function (el) { var m = el && String(el.getAttribute("style") || "").match(/var\(--[a-z0-9-]+\)/); return m ? m[0] : null; };
    var tipEl = document.getElementById("tip");
    var readTip = function () {
      var hd = tipEl.querySelector(".tip-h");
      return { day: tipEl.hidden || !hd ? null : hd.textContent,
        rows: Array.prototype.map.call(tipEl.querySelectorAll(".tip-r"), function (r) { return [r.querySelector("span").textContent, r.querySelector("b").textContent, colOf(r.querySelector("i"))]; }) };
    };
    // 讀數：先按右鍵（停在最後一天），再一路按左鍵走到第一天；每一天再用滑鼠指到十字線的位置，讀數要一樣
    function tips(p) {
      var svg = p.querySelector("svg.inf-chart"), hit = svg && svg.querySelector("rect.hit"), cross = svg && svg.querySelector("line.hf-cross"), out = { days: [], ptrBad: [] }, prev = null;
      if (!hit || !cross) return out;
      var key = function (k) { hit.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true })); };
      key("ArrowRight");
      for (var n = 0; n < 800; n++) {
        var t = readTip();
        if (t.day === null || t.day === prev) break;
        out.days.push({ day: t.day, x: +cross.getAttribute("x1"), vis: cross.getAttribute("visibility"), rows: t.rows });
        prev = t.day;
        key("ArrowLeft");
      }
      var W = +(svg.getAttribute("viewBox") || "").split(" ")[2], b = svg.getBoundingClientRect();
      out.days.forEach(function (e) {
        var cx = b.left + (e.x / W) * b.width, cy = b.top + b.height / 2;
        hit.dispatchEvent(new PointerEvent("pointermove", { clientX: cx, clientY: cy, bubbles: true }));
        var t = readTip();
        if ((t.day !== e.day || JSON.stringify(t.rows) !== JSON.stringify(e.rows)) && out.ptrBad.length < 3) out.ptrBad.push(e.day + "→" + t.day + " " + JSON.stringify(t.rows).slice(0, 120));
      });
      hit.dispatchEvent(new PointerEvent("pointerleave", {}));
      out.hiddenAfter = tipEl.hidden && cross.getAttribute("visibility") === "hidden";
      return out;
    }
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
        var sp = box.querySelector(".inf-segplot"), skip = sp.querySelector(".inf-seg-skip"), rec;
        try {
          rec = { nm: nm, pressed: !!(on && on.textContent === nm),
            plots: plots().map(function (p) { var w = p.closest(".inf-plotwrap"), svg = p.querySelector("svg.inf-chart"), hit = svg && svg.querySelector("rect.hit");
              return { svg: p.querySelectorAll("svg.inf-chart").length, hit: hit ? { x: +hit.getAttribute("x"), w: +hit.getAttribute("width") } : null,
                lines: Array.prototype.map.call(p.querySelectorAll("svg.inf-chart path.inf-line"), function (q) { return { key: q.getAttribute("data-key"), col: colOf(q), d: q.getAttribute("d") }; }),
                legend: w ? Array.prototype.map.call(w.querySelectorAll(".inf-legend .hf-lg"), function (x) { return [x.textContent, colOf(x.querySelector("i"))]; }) : [],
                tips: tips(p) }; }),
            seen: sp.querySelectorAll(".inf-seen").length, skip: skip ? skip.textContent : null, skipVis: skip ? skip.getClientRects().length > 0 : null,
            nskip: sp.querySelectorAll(".inf-seg-skip").length, empty: !!sp.querySelector(".muted") };
        } catch (e) { errs.push("probe: " + ((e && e.stack) || e)); rec = { nm: nm, pressed: false, plots: [], seen: 0, skip: null, nskip: 0, empty: false }; }
        rec.errs = errs.slice(before).map(function (s) { return String(s).slice(0, 300); });
        R.chips.push(rec);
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


def fx(d):
    """日期在橫軸上的位置：年＋（當年第幾天 ÷ 365.25）——頁面時間軸的定義（年份刻度也照這個放）。"""
    y, m, dd = int(d[:4]), int(d[5:7]), int(d[8:10])
    return y + (dt.date(y, m, dd) - dt.date(y, 1, 1)).days / 365.25


def r1(v):
    """讀數的寫法：四捨五入（.x5 進位）到小數一位加 %；沒有值是「—」。"""
    if not is_num(v):
        return "—"
    q = decimal.Decimal(repr(v)).quantize(decimal.Decimal("0.1"), rounding=decimal.ROUND_HALF_UP)
    return ("0.0" if q == 0 else format(q, "f")) + "%"


def expect(I):
    """每一段：名稱、該畫幾張圖、每張圖哪幾條線（代號、名稱、顏色、自己的日期與數值）、哪幾條線因為筆數對不上不畫。"""
    M = I["moves"]
    segs = {s["id"]: s for s in M["segs"]}
    out = []
    for sid in list(M["groups"]["crisis"]) + list(M["groups"]["correction"]):
        C = (M.get("charts") or {}).get(sid) or {}
        plots, bad, seen = [], [], 0
        cot = C.get("cot")
        own = True          # 資料檔裡這一段的每條線都有自己的 dates（新形狀）
        if cot:
            ok = []
            for l in cot.get("lines") or []:
                if not isinstance(l.get("dates"), list):
                    own = False
                ds = l.get("dates") or cot.get("dates") or []
                vs = l.get("vals") or []
                (ok if len(vs) == len(ds) else bad).append(dict(id=l["id"], name=l["name"], dates=ds, vals=vs, nv=len(vs), nd=len(ds)))
            if any(x["nd"] for x in ok + bad):
                seen += 1
                if ok:
                    plots.append(dict(kind="cot", lines=ok))
            else:
                bad = []
        pf = C.get("pf")
        if pf:
            seen += 1
            plots.append(dict(kind="pf", lines=[dict(id=l["id"], name=l["name"], dates=l["dates"], vals=l["vals"]) for l in pf["lines"]]))
        out.append(dict(id=sid, name=segs[sid]["name"], plots=plots, bad=bad, seen=seen, own=own,
                        cot_ids=[l["id"] for l in (cot or {}).get("lines") or []]))
    return out


def check_plot(g, w, stat):
    """一張圖：線、顏色、每一點的位置、讀數。回傳問題清單。"""
    bad = []
    L = w["lines"]
    drawn = [l for l in L if any(is_num(v) for v in l["vals"])]
    if [x["key"] for x in g["lines"]] != [l["id"] for l in drawn]:
        return [f"畫出的線 {[x['key'] for x in g['lines']]}（資料應 {[l['id'] for l in drawn]}）"]
    if [x[0] for x in g["legend"]] != [l["name"] for l in L]:
        bad.append(f"圖例 {[x[0] for x in g['legend']]}（資料應 {[l['name'] for l in L]}）")
    for l, x in zip(L, g["legend"]):
        if x[1] != COLORS.get(l["id"]):
            bad.append(f"圖例「{l['name']}」的顏色 {x[1]}（這個市場固定是 {COLORS.get(l['id'])}）")
    xs = [fx(d) for l in L for d in l["dates"]]
    xa, xb = min(xs), max(xs)
    hit = g.get("hit")
    if not hit or not hit["w"]:
        return bad + ["圖沒有可以滑過的區域（rect.hit）"]
    X = lambda d: hit["x"] + (fx(d) - xa) / ((xb - xa) or 1) * hit["w"]      # noqa: E731
    vy = []
    for l, q in zip(drawn, g["lines"]):
        if q["col"] != COLORS.get(l["id"]):
            bad.append(f"{l['name']}線的顏色 {q['col']}（這個市場固定是 {COLORS.get(l['id'])}）")
        pts = [(float(a), float(b)) for a, b in re.findall(r"[ML](-?[\d.]+),(-?[\d.]+)", q["d"] or "")]
        want = [(d, v) for d, v in zip(l["dates"], l["vals"]) if is_num(v)]
        if len(pts) != len(want):
            bad.append(f"{l['name']}線畫了 {len(pts)} 點（資料有數值的 {len(want)} 筆）")
            continue
        off = [(d, round(p[0], 1), round(X(d), 2)) for (d, v), p in zip(want, pts) if abs(p[0] - X(d)) > TOL_X]
        if off:
            bad.append(f"{l['name']}線有 {len(off)} 點不在自己的日期上：{off[:2]}（日期、畫的位置、該在的位置 px）")
        stat["pts"] += len(pts)
        vy += [(v, p[1]) for (d, v), p in zip(want, pts)]
    if vy:
        (v0, y0), (v1, y1) = min(vy), max(vy)
        if v1 > v0:
            k = (y1 - y0) / (v1 - v0)
            offy = [(v, y) for v, y in vy if abs(y - (y0 + k * (v - v0))) > TOL_Y]
            if k >= 0 or offy:
                bad.append(f"點的高度和數值不是同一條直線關係（{len(offy)} 點不合：{offy[:2]}；斜率 {k:.3f} 應為負）")
    # 讀數
    tp = g.get("tips") or {}
    days = sorted({d for l in L for d in l["dates"]})
    got = tp.get("days") or []
    if [e["day"] for e in got] != days[::-1]:
        gd = [e["day"] for e in got]
        bad.append(f"鍵盤逐日走過 {len(gd)} 天（應走過所有線日期的聯集 {len(days)} 天）；多的 {sorted(set(gd) - set(days))[:3]}、少的 {sorted(set(days) - set(gd))[:3]}")
    else:
        val = [{d: v for d, v in zip(l["dates"], l["vals"])} for l in L]
        for e in got:
            wrows = [[l["name"], r1(m.get(e["day"])), COLORS.get(l["id"])] for l, m in zip(L, val)]
            if e["rows"] != wrows:
                bad.append(f"{e['day']} 的讀數 {e['rows']}（資料應 {wrows}）")
                break
            if abs(e["x"] - X(e["day"])) > 0.01 or e["vis"] != "visible":
                bad.append(f"{e['day']} 的十字線在 {e['x']:.2f}（該在 {X(e['day']):.2f}）、{e['vis']}")
                break
            stat["days"] += 1
            stat["dash"] += sum(1 for r in wrows if r[1] == "—")
    if tp.get("ptrBad"):
        bad.append(f"滑鼠指到某一天的位置，讀數和鍵盤走到那一天不同：{tp['ptrBad']}")
    if got and not tp.get("hiddenAfter"):
        bad.append("滑鼠離開後讀數或十字線沒有收起來")
    return bad


def make_judge(E, strict):
    """strict＝真實資料：另外要求資料檔每條線都有自己的 dates、每段四條線、沒有任何「先不畫」。"""
    base = BASE_JUDGE

    def judge(res):
        f = [x.replace("時事分頁", "推論分頁").replace("時事", "推論").replace("#news", "#infer") for x in base(dict(res, notes=True, text=max(res.get("text", 0), 200)))
             if "內容沒有畫出來" not in x]
        R = res.get("segs") or {}
        names = R.get("names") or []
        if names != [e["name"] for e in E]:
            f.append(f"段落鈕 {len(names)} 顆 {names[:3]}…（資料的危機組＋修正組 {len(E)} 段 {[e['name'] for e in E][:3]}…）")
        got = {c["nm"]: c for c in R.get("chips") or []}
        stat = dict(pts=0, days=0, dash=0, lines=0, skips=0)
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
                    stat["lines"] += len(g["lines"])
                    bad += check_plot(g, w, stat)
            if c["seen"] != e["seen"]:
                bad.append(f"「看到什麼」{c['seen']} 句（應 {e['seen']}）")
            if e["bad"]:
                sk = c.get("skip") or ""
                stat["skips"] += 1
                if (not sk or not c.get("skipVis") or c.get("nskip") != 1 or "先不畫" not in sk
                        or any(b["name"] not in sk or f"{b['nv']} 筆對 {b['nd']} 天" not in sk for b in e["bad"])
                        or any(p["kind"] == "cot" and l["name"] in sk for p in e["plots"] for l in p["lines"])):
                    bad.append(f"有線因為筆數對不上沒畫（{[(b['name'], b['nv'], b['nd']) for b in e['bad']]}），說明句不對（沒有、看不到、沒寫出是哪幾條與幾筆對幾天，或把有畫的線也寫進去）：「{sk[:80]}」")
            elif c.get("skip") or c.get("nskip"):
                bad.append(f"每條線的筆數都對得上，卻出現「先不畫」的說明：「{(c.get('skip') or '')[:40]}」")
            if not e["plots"] and not e["bad"] and not c.get("empty"):
                bad.append("這一段沒有可畫的資料，卻沒有寫「這一段沒有可畫的資料」")
            if strict:
                cot = [p for p in e["plots"] if p["kind"] == "cot"]
                if not e["own"]:
                    bad.append("資料檔裡這一段的線沒有自己的 dates（data/infer/site.json 還是舊的？先 python3 -m gfd.infer --report 再 build）")
                if e["cot_ids"] != MARKETS or e["bad"] or len(cot) != 1 or len(cot[0]["lines"]) != 4:
                    bad.append(f"期貨部位圖應該是 股票／債券／外匯／商品 四條線都畫（資料的線 {e['cot_ids']}、筆數對不上的 {[b['name'] for b in e['bad']]}）")
                elif len(gp) == len(e["plots"]) and [x["key"] for x in gp[e["plots"].index(cot[0])]["lines"]] != MARKETS:
                    bad.append(f"期貨部位圖畫出的線 {[x['key'] for x in gp[e['plots'].index(cot[0])]['lines']]}（應為四條）")
            if bad:
                f.append(f"「{e['name']}」：{'；'.join(bad)}")
        print(f"    點了 {len(got)} 顆段落鈕：{stat['lines']} 條線 {stat['pts']} 個點都在自己的日期上；讀數逐日 {stat['days']} 天（其中「—」{stat['dash']} 格）；"
              f"「先不畫」{stat['skips']} 段；等不到 requestAnimationFrame 由測試補畫 {R.get('nudges')} 張")
        return f
    return judge


def fake(I):
    """假資料副本：五種情況各放在一段（見檔頭）。回傳 (改過的資料, {情況: 段 id})。"""
    J = copy.deepcopy(I)
    M = J["moves"]
    order = list(M["groups"]["crisis"]) + list(M["groups"]["correction"])
    ch = M["charts"]
    same = lambda sid: len({tuple(l["dates"]) for l in ch[sid]["cot"]["lines"]}) == 1 and len(ch[sid]["cot"]["lines"]) == 4      # noqa: E731
    used, pick = [], {}

    def take(key, cond):
        sid = next(s for s in order if s not in used and cond(s))
        used.append(sid)
        pick[key] = sid
        return ch[sid]["cot"]
    c = take("甲", lambda s: True)            # 舊檔的形狀、筆數對不上：頂層 dates＝最後一條線的日期少一天，前三條線因此對不上
    last = c["lines"][-1]
    last["vals"] = last["vals"][:-1]
    c["dates"] = list(last["dates"][:-1])
    for l in c["lines"]:
        l.pop("dates")
    c = take("乙", lambda s: True)            # 第二條線的數值多一筆
    c["lines"][1]["vals"] = c["lines"][1]["vals"] + [1.0]
    c = take("丙", lambda s: ch[s].get("pf"))  # 四條線全部對不上；這一段另有 Form PF 圖
    for l in c["lines"]:
        l["dates"] = l["dates"][:-1]
    ch[pick["丙"]]["pf"]["lines"].pop(0)      # Form PF 少第一條線：剩下的線顏色不變
    c = take("丁", same)                      # 舊檔的形狀、筆數對得上：退回頂層 dates
    c["dates"] = list(c["lines"][0]["dates"])
    for l in c["lines"]:
        l.pop("dates")
    c = take("戊", same)                      # 第三條線少第 6 天（數值與日期等長）
    l = c["lines"][2]
    l["dates"] = l["dates"][:5] + l["dates"][6:]
    l["vals"] = l["vals"][:5] + l["vals"][6:]
    return J, pick


def run_fake(root, I):
    """第二輪：假資料副本（http、390 暗＋1280 亮）。回傳失敗清單。"""
    J, pick = fake(I)
    E = expect(J)
    by = {e["id"]: e for e in E}
    n = lambda k, kind="cot": sum(len(p["lines"]) for p in by[pick[k]]["plots"] if p["kind"] == kind)      # noqa: E731
    shape = {k: (len(by[pick[k]]["bad"]), n(k)) for k in pick}
    # 先確認假資料真的造出這五種情況（否則下面的判斷是空的）
    assert shape == {"甲": (3, 1), "乙": (1, 3), "丙": (4, 0), "丁": (0, 4), "戊": (0, 4)} and n("丙", "pf") >= 1, f"假資料沒有造出預期的五種情況：{shape}"
    assert by[pick["甲"]]["plots"][0]["lines"][0]["id"] == "commodity" and [l["id"] for l in by[pick["乙"]]["plots"][0]["lines"]] == ["equity", "fx", "commodity"]
    pfl = [l["id"] for p in by[pick["丙"]]["plots"] if p["kind"] == "pf" for l in p["lines"]]
    assert pfl and "pf_eq_net" not in pfl and COLORS[pfl[0]] != "var(--s1)", f"假資料的 Form PF 應該少第一條線：{pfl}"
    print("  假資料副本：" + "、".join(f"{k}＝{by[v]['name']}" for k, v in pick.items()))
    chrome = T.find_chrome()
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_segs_fake_"))
    fails, srv = [], None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        (site / "data" / "infer.json").write_text(json.dumps(J, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(T._Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        src = (site / "index.html").read_text(encoding="utf-8")
        judge = make_judge(E, strict=False)
        for theme, w in (("dark", 390), ("light", 1280)):
            page = site / f"probe_{theme}.html"
            page.write_text(T.inject(src, theme, probe()), encoding="utf-8")
            res, err = T.run_chrome(chrome, f"http://127.0.0.1:{srv.server_address[1]}/{page.name}", w, tmp / f"prof_{theme}_{w}")
            name = f"假資料 http {w}px {theme}"
            f = ["瀏覽器沒有回傳探針結果：" + (err or "")] if res is None else judge(res)
            print(("  PASS " if not f else "  FAIL ") + name + ("" if not f else "  ← " + "；".join(f)))
            if f:
                fails.append(name)
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    return fails


def main():
    root = pathlib.Path(sys.argv[sys.argv.index("--root") + 1]).resolve() if "--root" in sys.argv else T.ROOT
    ij = root / "docs" / "data" / "infer.json"
    if not ij.exists():
        print(f"SKIP：{ij} 不存在（先 python3 gfd.py build --public）")
        return 2
    I = json.loads(ij.read_text(encoding="utf-8"))
    E = expect(I)
    uneven = [e["name"] for e in E for p in e["plots"] if p["kind"] == "cot" and len({tuple(l["dates"]) for l in p["lines"]}) > 1]
    print(f"  期望：{len(E)} 段、共 {sum(len(p0) for p0 in [e['plots'] for e in E])} 張圖、{sum(len(p['lines']) for e in E for p in e['plots'])} 條線；"
          f"四條線日期不完全相同的段：{uneven or '沒有（這一點改由假資料副本的「戊」測）'}")
    T.PROBE = probe()
    T.judge = make_judge(E, strict=True)
    sys.argv = [sys.argv[0], "--root", str(root)]
    rc = T.main()
    if rc == 2:
        print("INFER SEGS WEB TEST SKIPPED")
        return 2
    fk = run_fake(root, I)
    rc = 1 if (rc or fk) else 0
    print("INFER SEGS WEB TEST", "PASSED（真實資料 8 個組合＋假資料副本 2 個組合）" if rc == 0 else f"FAILED（真實資料 {'有失敗' if rc and not fk else '見上'}；假資料副本失敗 {fk or '0'}）")
    return rc


if __name__ == "__main__":
    sys.exit(main())
