#!/usr/bin/env python3
"""網頁測試（2026-12-03，規格 T）：機構檔案分頁精簡版（web/js/24-profiles.js、26-five.js、76-audit.js）。
file／http × 390／1280 × 亮／暗，每一組切 Berkshire、Man、AQR、D. E. Shaw、Bridgewater 五家（focus 按鈕），檢查：
  - 機構選擇列在主卡之前，1280 寬時在分頁內容最上面 600px 內；數字稽核只有一行、「不符 N」看得到、不在 <details> 裡。
  - 收合區（details.pf5-fold）存在、預設關、關著時裡面沒有卡片；分頁內（收合區關著）.card ≤ 2。
  - 主卡：總覽存在；每個「看得到」的類別（這支程式自己從 JSON 用規則算：某來源某類別的序列裡至少一期原始值 ≠ 0）都有一段、有數值、有 SVG 折線；
    每個「看不到」的類別不成段、出現在「這家看不到」那一行；主卡內沒有「每一期都是 0%」；總覽與各段的最新值＝JSON 原值經 fivePct 同一格式（每家抽 ≥ 3 個）；
    選擇權段：持股明細檔逐期 PUT／CALL 有非 0 才出現。常駐限制不在任何 <details> 裡。
  - 收合區點開後原有的卡都在（固定卡片標題＋每個掛件 data-extra），數量＝收合區標題寫的 N；開著時換機構，內容跟著換。
  - 「看明細」（稽核一行）與主卡「看標的 → 跳過去」（13F 持股明細）：點了以後收合區是開的、目標在畫面內。
  - 沒有 JS 錯誤、390px 不橫捲、對比（沿用 tests/test_news_tab.py 的判準）、畫面上沒有字面的 null／undefined／NaN。
用法：python3 tests/test_prof_simple.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面。
"""
import json
import pathlib
import sys
from decimal import Decimal, ROUND_HALF_UP

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

INSTS = ["berkshire", "man", "aqr", "deshaw", "bridgewater"]
CATS = ["equity", "bond", "fx", "commodity", "cash", "other"]
BSK = {"equity": ["equity", "eqm"], "bond": ["fixed"], "cash": ["cash", "tbills"], "other": ["rest"]}
FIXED = ["科技股大跌時，機構的 13F 怎麼跑", "跨機構總表：每家公開看得到多少", "一句話看懂", "總資產配置（公開看得到的部分）", "13F 持股明細（可以點進去看標的）",
         "投資習性（13F 美股多頭部位）", "產業比重逐年（13F 股票部位）", "比重變化：主動買賣 vs 股價漲跌", "常客標的", "最新一季持股", "公開大事時間軸"]

READY = ('var tab = document.getElementById("tab-profiles");\n'
         '    var ready = tab && !tab.hidden && tab.querySelector(".pf5-main .card") && tab.querySelector(".aud-bar") && !tab.querySelector(".loading");')
VIEWS = r"""
  function wait(cond, then, t1) { t1 = t1 || Date.now(); if (cond() || Date.now() - t1 > 12000) setTimeout(then, 80); else setTimeout(function () { wait(cond, then, t1); }, 100); }
  function junk(root) { var out = [], tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), nd;
    while ((nd = tw.nextNode())) { if (/(^|[^A-Za-z])(null|undefined|NaN)([^A-Za-z]|$)/.test(nd.nodeValue) && nd.parentElement && nd.parentElement.getClientRects().length) out.push(nd.nodeValue.trim().slice(0, 40)); } return out; }
  function inView(el) { if (!el) return false; var r = el.getBoundingClientRect(); return r.bottom > 0 && r.top < window.innerHeight; }
  function chip(tab, key) { var lab = { berkshire: "Berkshire Hathaway", man: "Man Group", aqr: "AQR", deshaw: "D. E. Shaw", bridgewater: "Bridgewater" }[key];
    var c = Array.prototype.find.call(tab.querySelectorAll(".prof-inst .chip"), function (x) { return x.textContent === lab; }); if (c) c.click(); return !!c; }
  function mainInfo(tab, key) {
    var card = tab.querySelector(".pf5-main .pf5-card"), fold = tab.querySelector("details.pf5-fold"), chips = tab.querySelector(".prof-inst");
    var X = { key: key, card: !!card };
    if (!card) return X;
    var tr = tab.getBoundingClientRect();
    X.chipsTop = chips ? Math.round(chips.getBoundingClientRect().top - tr.top) : -1;
    X.chipsFirst = !!(chips && (chips.compareDocumentPosition(card) & 4));
    var aud = tab.querySelector(":scope > .aud-bar");
    X.aud = aud ? { lines: aud.querySelectorAll("p").length, inDet: !!aud.closest("details"), fail: /不符 \d/.test(aud.textContent), afterChips: !!(chips && aud.previousElementSibling === chips) } : null;
    X.fold = fold ? { open: fold.open, cards: fold.querySelectorAll(".card").length, sum: fold.querySelector("summary").textContent } : null;
    X.cardsClosed = tab.querySelectorAll(".card").length;
    X.title = card.querySelector(".card-h h3").textContent;
    X.ov = !!card.querySelector(".pf5-ovs .pf5-ov");
    X.ovv = {};
    Array.prototype.forEach.call(card.querySelectorAll(".pf5-ov"), function (o) { var m = {}; Array.prototype.forEach.call(o.querySelectorAll("tr[data-mk]"), function (r) { m[r.dataset.mk] = r.querySelector(".pf5-v").textContent; });
      Array.prototype.forEach.call(o.querySelectorAll(".pf5-np .viz-row"), function (r) { m[r.querySelector(".viz-nm").textContent] = r.querySelector(".pf5-v").textContent; }); X.ovv[o.dataset.ov] = m; });
    X.secs = Array.prototype.map.call(card.querySelectorAll(".pf5-row[data-mk]"), function (s) { return { mk: s.dataset.mk, lines: s.querySelectorAll("svg.five-svg path.five-line").length,
      cells: Array.prototype.map.call(s.querySelectorAll(".five-src"), function (c) { return { kind: c.dataset.kind, val: (c.querySelector(".five-val") || {}).textContent || "" }; }) }; });
    var miss = card.querySelector(".pf5-miss");
    X.miss = miss ? { sum: miss.querySelector("summary").textContent, full: Array.prototype.map.call(miss.querySelectorAll("li[data-mk]"), function (l) { return l.dataset.mk; }) } : null;
    X.opt = !!card.querySelector(".pf5-opt:not([hidden]) svg.five-svg path.five-line");
    X.zero = card.textContent.indexOf("每一期都是 0%") >= 0;
    var pre = card.querySelector(".five-premise");
    X.premise = !!(pre && !pre.closest("details") && pre.getClientRects().length);
    X.junk = junk(tab);
    return X;
  }
  function views() {
    var tab = document.getElementById("tab-profiles"); var R = window.__ps = { insts: [] };
    var keys = __INSTS__, i = 0;
    function next() {
      if (i >= keys.length) return foldTest();
      var k = keys[i++];
      chip(tab, k);
      // 選擇權段要等持股明細檔載入（file 模式同頁 JSON、http 模式 fetch）
      wait(function () { var o = tab.querySelector(".pf5-main .pf5-opt"); return !o || !o.hidden; }, function () { R.insts.push(mainInfo(tab, k)); next(); });
    }
    function foldTest() {
      var fold = tab.querySelector("details.pf5-fold");
      if (!fold) return finish();
      fold.open = true;
      wait(function () { return fold.querySelector(".prof-page .card"); }, function () {
        var F = R.fold = { n: (fold.querySelector("summary").textContent.match(/共 (\d+) 張卡/) || [])[1] | 0 };
        F.cards = fold.querySelectorAll(".card").length;
        F.titles = Array.prototype.map.call(fold.querySelectorAll(".card > .card-h h3"), function (x) { return x.textContent; });
        F.extras = Array.prototype.map.call(fold.querySelectorAll(".prof-extra"), function (x) { return x.dataset.extra; });
        F.want = (window.PROF_EXTRA_SECTIONS || []).map(function (s) { return s.id; });
        F.toc = fold.querySelectorAll(".toc .chip").length;
        F.audFull = !!fold.querySelector(".aud-bar.aud-full table.aud-cats");
        F.one0 = (fold.querySelector(".prof-one") || {}).textContent || "";
        chip(tab, "deshaw");                     // 開著時換機構：重畫
        F.one1 = (fold.querySelector(".prof-one") || {}).textContent || "";
        F.openAfter = fold.open;
        // 連結 1：稽核一行的「看明細」——先關起來並換一家（關著時換機構會清空），再點
        fold.open = false;
        chip(tab, "aqr");
        F.clearedClosed = fold.querySelectorAll(".card").length === 0;
        var go = tab.querySelector(".aud-go"); if (go) go.click();
        setTimeout(function () {
          F.audLink = { open: fold.open, inView: inView(fold.querySelector(".aud-full")) };
          // 連結 2：主卡股市「看標的」→「跳過去」（13F 持股明細卡）
          fold.open = false; chip(tab, "berkshire");
          var b = tab.querySelector('.pf5-main .pf5-row[data-mk="equity"] .five-btn'); if (b) b.click();
          wait(function () { return tab.querySelector('.pf5-main .pf5-row[data-mk="equity"] .five-det .note .linkish'); }, function () {
            var j = tab.querySelector('.pf5-main .pf5-row[data-mk="equity"] .five-det .note .linkish');
            F.jumpBtn = !!j; if (j) j.click();
            setTimeout(function () {
              F.holdLink = { open: fold.open, inView: inView(fold.querySelector(".mix-hold")) };
              chip(tab, "aqr");
              setTimeout(function () { R.junkOpen = junk(tab); finish(); }, 400);
            }, 1200);
          });
        }, 1200);
      });
    }
    next();
  }"""


def five_pct(v):
    """fivePct（web/js/26-five.js）的 Python 版：JS toFixed 對正數是「最接近、同距取大」＝ROUND_HALF_UP（用原值的精確十進位）。"""
    if not isinstance(v, (int, float)) or v != v:
        return "—"
    if v == 0:
        return "0%"
    a, s = abs(v), ("−" if v < 0 else "")
    d = 0 if a >= 0.1 else 1 if a >= 0.001 else 2
    q = (Decimal(a) * 100).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP)
    return f"{s}{q}%"


def expect(P, root):
    """規則 f：某來源某類別看得到＝序列裡至少一期原始值 ≠ 0；回傳每家 {cat: {kind: 最新值顯示}}、看不到的類別、選擇權有沒有。"""
    out = {}
    nz = lambda v: isinstance(v, (int, float)) and v == v and v != 0   # noqa: E731
    for x in P["institutions"]:
        if x["key"] not in INSTS or not x.get("five"):
            continue
        V = x["five"]
        mk = {m["id"]: m for m in V["markets"]}
        vis = {}
        for c in CATS:
            cells = {}
            if c == "other":
                srcs = []
                if V.get("f13") and V.get("other13"):
                    srcs.append(("13f", V["other13"]["value"], None))
                if V.get("bs") and V.get("rest"):
                    srcs.append(("bs", V["rest"]["value"], None))
            else:
                srcs = [(s["kind"], s.get("value"), s) for s in mk[c]["sources"] if not s.get("none")]
            for kind, val, s in srcs:
                if kind == "13f":
                    ser = [[p["w"][c]] for p in V["f13"]["series"]]
                elif kind == "nport":
                    ser = [q["m"].get(c) or [] for q in V["nport"]["series"]]
                else:
                    ser = [[sum(b["pct"][k] for k in BSK[c])] for b in V["bs"]["series"]]
                if any(nz(v) for row in ser for v in row):
                    cells[kind] = ([f"多 {five_pct(s['long'])}", f"／空 {five_pct(s['short'])}／淨 {five_pct(s['net'])}"], five_pct(s["net"])) if kind == "nport" else ([five_pct(val)], five_pct(val))
            vis[c] = cells
        H = json.loads((root / "docs" / "data" / f"holdings_{x['key']}.json").read_text(encoding="utf-8"))
        opt = any(nz(y["opts"]["PUT"]["value"]) or nz(y["opts"]["CALL"]["value"]) for y in H["years"] if y.get("opts"))
        out[x["key"]] = {"vis": vis, "hidden": [c for c in CATS if not vis[c]], "opt": opt}
    return out


ZH = {"equity": "股市", "bond": "債市", "fx": "匯市", "commodity": "商品", "cash": "現金", "other": "其他"}


def make_judge(E):
    base = T.judge

    def judge(res):
        f = [x.replace("時事分頁", "機構檔案分頁").replace("時事", "機構檔案").replace("#news", "#profiles") for x in base(dict(res, notes=True, text=max(res.get("text", 0), 200)))
             if "內容沒有畫出來" not in x]
        R = res.get("ps") or {}
        got = {x["key"]: x for x in R.get("insts") or []}
        nchk = 0
        for k in INSTS:
            x, e = got.get(k), E.get(k)
            if not x or not x.get("card"):
                f.append(f"{k}：沒有主卡")
                continue
            bad = []
            if not x["chipsFirst"] or (res["w"] >= 1280 and not (0 <= x["chipsTop"] <= 600)):
                bad.append(f"機構選擇列位置（在主卡前 {x['chipsFirst']}、離分頁頂 {x['chipsTop']}px）")
            a = x.get("aud") or {}
            if not a or a.get("lines") != 1 or a.get("inDet") or not a.get("fail") or not a.get("afterChips"):
                bad.append(f"稽核一行 {a}")
            fo = x.get("fold") or {}
            if not fo or fo.get("open") or fo.get("cards"):
                bad.append(f"收合區應存在、預設關、關著沒有卡片 {fo}")
            if x["cardsClosed"] > 2:
                bad.append(f"收合區關著時分頁內 .card {x['cardsClosed']} 張（應 ≤ 2）")
            if not x["ov"]:
                bad.append("沒有總覽")
            if not x["premise"]:
                bad.append("常駐限制不見或在 <details> 裡")
            if x["zero"]:
                bad.append("主卡內有「每一期都是 0%」")
            if x["junk"]:
                bad.append(f"字面 null／undefined／NaN：{x['junk'][:3]}")
            vis = [c for c in CATS if e["vis"][c]]
            secs = {s["mk"]: s for s in x["secs"]}
            if [s["mk"] for s in x["secs"]] != vis:
                bad.append(f"成段的類別 {[s['mk'] for s in x['secs']]}（JSON 規則算出 {vis}）")
            hid = (x.get("miss") or {})
            for c in e["hidden"]:
                if ZH[c] not in (hid.get("sum") or "") or c not in (hid.get("full") or []):
                    bad.append(f"看不到的 {c} 沒有出現在「這家看不到」那一行（{hid}）")
            n = 0
            for c in vis:
                s = secs.get(c)
                if not s:
                    continue
                if s["lines"] < 1:
                    bad.append(f"{c} 沒有 SVG 折線")
                kinds = {q["kind"]: q["val"] for q in s["cells"]}
                if set(kinds) != set(e["vis"][c]):
                    bad.append(f"{c} 的來源格 {sorted(kinds)}（應 {sorted(e['vis'][c])}）")
                for kind, (want, ovw) in e["vis"][c].items():
                    if kind in kinds:
                        n += 1
                        if not all(w in kinds[kind] for w in want):
                            bad.append(f"{c}/{kind} 段落顯示「{kinds[kind][:40]}」不含 JSON 經 fivePct 的「{want}」")
                    ovk = {"13f": "13F（看穿 ETF）", "bs": "資產負債表", "nport": "N-PORT"}[kind]
                    ov = (x.get("ovv") or {}).get(ovk) or {}
                    key = ZH[c] if kind == "nport" else c
                    n += 1
                    if ov.get(key) != ovw:
                        bad.append(f"總覽 {ovk} {c}：「{ov.get(key)}」≠ JSON 經 fivePct「{ovw}」")
            nchk += n
            if n < 3:
                bad.append(f"抽查數值只有 {n} 個（應 ≥ 3）")
            if x["opt"] != e["opt"]:
                bad.append(f"選擇權段 {x['opt']}（持股明細檔逐期非 0：{e['opt']}）")
            if bad:
                f.append(f"{k}：{'；'.join(bad)}")
        F = R.get("fold") or {}
        miss = [t for t in FIXED if t not in (F.get("titles") or [])]
        if miss:
            f.append(f"收合區點開後缺卡：{miss}")
        if sorted(F.get("extras") or []) != sorted(F.get("want") or []) or not F.get("want"):
            f.append(f"收合區掛件 {F.get('extras')}（應 {F.get('want')}）")
        if not F.get("n") or F.get("cards") != F.get("n"):
            f.append(f"收合區標題寫 {F.get('n')} 張、實際 {F.get('cards')} 張")
        if F.get("toc", 0) < 4 or not F.get("audFull"):
            f.append(f"收合區裡的本頁目錄 {F.get('toc')} 顆、完整稽核 {F.get('audFull')}")
        if not F.get("openAfter") or "D. E. Shaw" not in (F.get("one1") or "") or F.get("one0") == F.get("one1"):
            f.append(f"開著時換機構沒有重畫（{(F.get('one0') or '')[:20]} → {(F.get('one1') or '')[:20]}）")
        if not F.get("clearedClosed"):
            f.append("關著時換機構，收合區裡還留著卡片")
        for nm in ("audLink", "holdLink"):
            L = F.get(nm) or {}
            if not (L.get("open") and L.get("inView")):
                f.append(f"{nm}：點了以後收合區開著 {L.get('open')}、目標在畫面內 {L.get('inView')}")
        if not F.get("jumpBtn"):
            f.append("主卡股市「看標的」裡沒有「跳過去」")
        if R.get("junkOpen"):
            f.append(f"收合區打開後有字面 null／undefined／NaN：{R['junkOpen'][:3]}")
        print(f"    抽查數值 {nchk} 個；收合區 {F.get('cards')} 張卡、目錄 {F.get('toc')} 顆；連結 {F.get('audLink')} {F.get('holdLink')}")
        return f
    return judge


def main():
    root = pathlib.Path(sys.argv[sys.argv.index("--root") + 1]).resolve() if "--root" in sys.argv else T.ROOT
    pj = root / "docs" / "data" / "profiles.json"
    if not pj.exists():
        print(f"SKIP：{pj} 不存在（先 python3 gfd.py build --public）")
        return 2
    E = expect(json.loads(pj.read_text(encoding="utf-8")), root)
    for k in INSTS:
        print(f"  期望 {k}：看得到 {[c for c in CATS if E[k]['vis'][c]]}、看不到 {E[k]['hidden']}、選擇權 {E[k]['opt']}")
    T.PROBE = (T.PROBE.replace('"#news"', '"#profiles"')
               .replace('var tab = document.getElementById("tab-news");\n    var out', 'var tab = document.getElementById("tab-profiles");\n    var out')
               .replace("hidden: tab ? tab.hidden : null", "hidden: tab ? tab.hidden : null, ps: window.__ps || {}")
               .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".card").length')
               .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".pf5-card")')
               .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));', READY)
               .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
                        "if (ready || Date.now() - t0 > 20000) setTimeout(views, 300); else setTimeout(poll, 100);\n  }" + VIEWS.replace("__INSTS__", json.dumps(INSTS))))
    assert "tab-news" not in T.PROBE and "__ps" in T.PROBE and "function views" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
    T.judge = make_judge(E)
    sys.argv = [sys.argv[0], "--root", str(root)]
    rc = T.main()
    print("PROF SIMPLE WEB TEST", "PASSED" if rc == 0 else ("SKIPPED" if rc == 2 else "FAILED"))
    return rc


if __name__ == "__main__":
    sys.exit(main())
