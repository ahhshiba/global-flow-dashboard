#!/usr/bin/env python3
"""網頁測試（2026-12-07）：機構檔案分頁每一句「看到什麼：…」預設收起來（web/js/24-profiles.js 的 profSeeFold／profSeeWatch）。
擁有者 2026-12-07：「以收合為主」。file／http × 390／1280 × 亮／暗，每一組把 11 家機構都切過（收合區打開、主卡每一段的「看標的」都按開，
所以這個分頁會畫出來的「看到什麼」都在場，包含別的檔畫進來的：27-hfagg 的 .hf-seen、75-instscale 的 .is-see、76-audit 的 .aud-seen）：

  1. 預設全部關閉：分頁裡沒有任何一個打開的 details.prof-seefold；畫面上看得到的文字裡沒有「看到什麼：」（不靠 class 找，直接掃文字節點）。
  2. 數量與改動前相同：分頁文字裡「看到什麼：」出現幾次（＝改動前的句數；句子一個字都沒改，這個數字不受收合影響）＝ 收合的個數 ＝ 探針找到的句數，
     而且句數 ≥ 由 JSON 算得出來的那幾句＋別的檔畫進來的 4 句（規模 2、稽核 2）。
  3. 打開後文字逐字相同：由 JSON 算得出來的每一句（主卡各來源格的 see、選擇權那句由這支程式重算、產業比重兩句、比重變化最新一年那句、
     兩段科技股大跌的 lead、總資產配置的 see 與 N-PORT 那句、波克夏資產負債表的 see）都要在打開後讀到的句子裡，整句完全相等（含開頭的「看到什麼：」）。
  4. 每一句：收在預設關閉的 prof-seefold、一個收合只收一句、摘要是「看到什麼」（開頭多出來的字放進括號：「看到什麼（N-PORT 公開基金）」）、
     點開後整句看得到、開頭那段和摘要重複的「…看到什麼：」在畫面上看不到（文字還在）。
  5. 摘要可以用鍵盤聚焦（原生 <summary>，沒有 tabindex=-1）、按一下打開、再按一下關上；字級 ≥ 12px、對比 ≥ 次要文字門檻；390px 寬時可點高度 ≥ 24px。
  6. 「比重變化」卡換一年：重畫出來的那一句同樣收著、預設關，文字＝JSON 那一年的句子。
  7. 沒有 JS 錯誤、整頁不橫捲、對比（沿用 tests/test_news_tab.py 的判準；量的時候所有「看到什麼」都是打開的）。

別的分頁的「看到什麼」照舊常駐，由原本的測試守著（test_hfagg_section 的 #hfagg、test_infer_viz、test_viz_cot…）。
改動前的句子清單（11 家 × file／http，共 173 句 × 2）在改動前用探針存過一份，改動後逐句比對完全相同；那是一次性的比對，這支測試守的是上面 1～7。

用法：python3 tests/test_prof_seefold.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面。
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402
from seefold_js import with_see     # noqa: E402
import test_prof_simple as PS  # noqa: E402    （只借 expect()：主卡每格的 see 與選擇權那句；它在 import 時不動探針）

LEAD = "看到什麼："
NP_LEAD = "N-PORT 公開基金，看到什麼："
MIN_FONT = 12
MIN_TAP = 24
OTHERS = 4          # 別的檔畫進這個分頁、每家都有的句子：規模卡、四次大跌卡（75-instscale）各 1、稽核一行版與完整版（76-audit）各 1

READY = ('var tab = document.getElementById("tab-profiles");\n'
         '    var ready = tab && !tab.hidden && tab.querySelector(".pf5-main .card") && tab.querySelector(".aud-bar") && !tab.querySelector(".loading");')
VIEWS = r"""
  var LAB = __LAB__, NP = __NP__, DEC = __DEC__;
  function wait(cond, then, t1) { t1 = t1 || Date.now(); var ok = false; try { ok = cond(); } catch (e) {} if (ok || Date.now() - t1 > 12000) setTimeout(then, 80); else setTimeout(function () { wait(cond, then, t1); }, 100); }
  function each(root, sel, fn) { return root ? Array.prototype.map.call(root.querySelectorAll(sel), fn) : []; }
  function pick(tab, key) {
    var c = Array.prototype.find.call(tab.querySelectorAll(".prof-inst .chip"), function (x) { return x.textContent === LAB[key]; });
    if (c) { c.click(); return true; }
    var s = tab.querySelector(".prof-inst select.prof-other");
    var o = s && Array.prototype.find.call(s.options, function (x) { return x.value === key; });
    if (o) { s.value = key; s.dispatchEvent(new Event("change")); return true; }
    return false;
  }
  function npReady() { try { return typeof dataReady === "function" ? dataReady("nport") : true; } catch (e) { return true; } }
  function optReady(tab) { var o = tab.querySelector(".pf5-main .pf5-opt"); return !o || !o.hidden; }
  // 畫面上看得到的「看到什麼：」：文字節點含這幾個字、父元素有版面；藏成 1px 的 .prof-see-dup（打開後和摘要重複的那幾個字）不算
  function rawVisible(root) {
    var out = [], tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), nd;
    while ((nd = tw.nextNode())) {
      if (nd.nodeValue.indexOf("看到什麼：") < 0) continue;
      var pe = nd.parentElement; if (!pe || !pe.getClientRects().length) continue;
      var dup = pe.closest(".prof-see-dup");
      if (dup) { var r = dup.getBoundingClientRect(); if (r.width <= 1 && r.height <= 1) continue; }
      out.push((pe.parentElement || pe).textContent.slice(0, 30));
    }
    return out;
  }
  function views() {
    var tab = document.getElementById("tab-profiles"); var R = window.__sf = { insts: [] };
    var keys = __INSTS__, i = 0, fold = tab.querySelector("details.pf5-fold");
    if (!fold) return finish();
    fold.open = true; if (fold._draw) fold._draw();
    function next() {
      if (i >= keys.length) return finish();
      var k = keys[i++], X = { key: k, picked: pick(tab, k) }; R.insts.push(X);
      wait(function () { var c = tab.querySelector(".pf5-main .pf5-card"); return c && c.dataset.inst === k && optReady(tab) && (!NP[k] || npReady()) && fold.querySelector(".prof-page .card") && !tab.querySelector(".loading"); }, function () {
        var card = tab.querySelector(".pf5-main .pf5-card");
        if (!card) return next();
        each(card, ".five-btn", function (b) { b.click(); });
        wait(function () { return Array.prototype.every.call(card.querySelectorAll(".five-det"), function (d) { return d.hidden || (!d.querySelector(".loading") && (d.querySelector("table") || d.querySelector(".empty"))); }) && !tab.querySelector(".loading"); }, function () {
          var ps = seeAll(tab), folds = tab.querySelectorAll("details.prof-seefold");
          X.raw = (tab.textContent.match(/看到什麼：/g) || []).length;
          X.folds = folds.length; X.n = ps.length;
          X.openAtStart = tab.querySelectorAll("details.prof-seefold[open]").length;
          X.vis0 = rawVisible(tab);
          X.sumBad = each(tab, "details.prof-seefold > summary", function (s) { return /^看到什麼(（[^（）]+）)?$/.test(s.textContent) ? null : s.textContent; }).filter(Boolean);
          // 摘要：鍵盤可以聚焦、按一下打開、再按一下關上；字級、對比、可點高度
          var d0 = tab.querySelector(".pf5-main details.prof-seefold") || folds[0], s0 = d0 && d0.querySelector(":scope > summary");
          if (s0) {
            var cs = getComputedStyle(s0), fg = lum(cs.color), rc = s0.getBoundingClientRect();
            s0.focus();
            X.kb = { focus: document.activeElement === s0, tabIndex: s0.tabIndex, disp: cs.display, font: parseFloat(cs.fontSize), h: Math.round(rc.height), w: Math.round(rc.width), ratio: fg ? ratio(fg.L, bgOf(s0)) : 0 };
            s0.click(); X.kb.open = d0.open; X.kb.vis = d0.querySelector(":scope > p").getClientRects().length > 0;
            s0.click(); X.kb.closed = !d0.open;
          }
          X.sees = ps.map(function (p) {
            var d = seeFold(p), closed = seeClosed(p), one = d ? d.querySelectorAll(":scope > *").length === 2 : false, ok = seeShown(p);
            return { text: p.textContent, closed: closed, ok: ok, one: one, sum: d ? d.firstElementChild.textContent : null, main: !!p.closest(".pf5-main"), cls: p.className };
          });
          X.vis1 = rawVisible(tab);          // 全部打開之後：開頭重複的「看到什麼：」都藏著，畫面上還是沒有這幾個字
          // 「比重變化」卡換到最早那一年：重畫的那一句也要收著
          var dc = Array.prototype.find.call(fold.querySelectorAll(".card"), function (c) { var h3 = c.querySelector(":scope > .card-h h3"); return h3 && h3.textContent === "比重變化：主動買賣 vs 股價漲跌"; });
          var sel = dc && dc.querySelector("select");
          if (sel && DEC[k]) {
            sel.value = String(DEC[k]); sel.dispatchEvent(new Event("change"));
            var q = seeAll(dc);
            X.dec = { n: q.length, closed: q.length ? seeClosed(q[0]) : false, open: q.length && seeFold(q[0]) ? seeFold(q[0]).open : null, ok: q.length ? seeShown(q[0]) : false, text: q.length ? q[0].textContent : "" };
          } else X.dec = null;
          X.sw = [Math.max(document.documentElement.scrollWidth, document.body.scrollWidth), document.documentElement.clientWidth];
          next();
        });
      });
    }
    next();
  }"""


def expect(P, root):
    """每家機構：由 JSON 算得出來的「看到什麼」句子（整句，含開頭）、主卡句數、比重變化卡最早那一年與那一年的句子。"""
    E5 = PS.expect(P, root)
    out = {}
    for x in P["institutions"]:
        k = x["key"]
        if k not in E5:
            continue
        e = E5[k]
        main = [LEAD + v["see"] for c in e["vis"] for sk, v in e["cats"][c]["cells"].items() if v["how"] == "normal" and v["see"] and not (c == "other" and sk == "13f")]
        if e["opt"]["kind"] == "chart":
            main.append(e["opt"]["see"])
        must = list(main)
        ys = [r for r in x.get("years") or [] if not r.get("not_q4")]
        if len(ys) >= 2:
            must += [LEAD + x["lines"]["sector"], LEAD + (x["lines"].get("etf") or "")]
        drows = [r for r in x.get("years") or [] if r.get("decomp") and not r.get("not_q4") and not r.get("pq4")]
        if drows:
            must.append(LEAD + (drows[-1]["decomp"].get("text") or ""))
        must += [LEAD + C["lead"] for C in P.get("crash") or []]
        V = x.get("mix")
        if V:
            must.append(LEAD + V["see"])
            if V.get("nport_series"):
                must.append(NP_LEAD + (V.get("nport_see") or ""))
        B = x.get("bs")
        if B and B.get("years"):
            must.append(LEAD + B["see"])
        dec = None
        if len(drows) >= 2:
            dec = dict(year=drows[0]["year"], text=LEAD + (drows[0]["decomp"].get("text") or ""))
        out[k] = dict(label=x["label"], main=main, must=must, dec=dec, nport=e["premise"]["nport"], np_see=bool(V and V.get("nport_series")))
    return out


def check_inst(k, x, e, w):
    bad = []
    if not x.get("picked") or "sees" not in x:
        return [f"沒有切到這一家或沒有畫完（{ {kk: x.get(kk) for kk in ('picked', 'n')} }）"], 0
    S = x["sees"]
    texts = [s["text"] for s in S]
    # 1. 預設全部關閉、畫面上沒有「看到什麼：」
    if x["openAtStart"] or x["vis0"]:
        bad.append(f"預設應全部關閉：打開的收合 {x['openAtStart']} 個、畫面上看得到的「看到什麼：」{len(x['vis0'])} 處 {x['vis0'][:3]}")
    # 2. 數量：文字裡的「看到什麼：」次數（＝改動前的句數）＝ 收合數 ＝ 找到的句數；不少於 JSON 算得出來的＋別的檔的 4 句
    if not (x["raw"] == x["folds"] == x["n"]) or x["n"] < len(e["must"]) + OTHERS:
        bad.append(f"句數對不上：分頁文字裡「看到什麼：」{x['raw']} 次、收合 {x['folds']} 個、找到 {x['n']} 句（三個要相等，而且 ≥ JSON 的 {len(e['must'])} 句＋別的檔 {OTHERS} 句）")
    # 3. 打開後逐字相同
    miss = [t for t in e["must"] if t not in texts]
    if miss:
        bad.append(f"打開後讀不到 JSON 的句子（或文字不完全相同）{len(miss)} 句：{[t[:36] for t in miss[:3]]}")
    got_main = sorted(s["text"] for s in S if s["main"] and "five-see" in s["cls"])
    if got_main != sorted(e["main"]):
        bad.append(f"主卡各格的「看到什麼」{len(got_main)} 句和 JSON 的 {len(e['main'])} 句不完全相同")
    # 4. 每一句都收著、一個收合一句、摘要對、點開看得到
    off = [s["text"][:24] for s in S if not (s["closed"] and s["ok"] and s["one"])]
    if off:
        bad.append(f"沒有收在預設關閉的點開處、一個收合不只一句，或點開後看不到／開頭重複的字沒藏：{len(off)} 句 {off[:3]}")
    if x["sumBad"]:
        bad.append(f"摘要不是「看到什麼」或「看到什麼（…）」：{x['sumBad'][:3]}")
    want_np = sum(1 for s in S if s["text"].startswith(NP_LEAD))
    got_np = sum(1 for s in S if s["sum"] == "看到什麼（N-PORT 公開基金）")
    if want_np != got_np or (want_np > 0) != e["np_see"] or any(s["sum"] != "看到什麼" for s in S if s["text"].startswith(LEAD)):
        bad.append(f"摘要和句子開頭對不上（開頭是「{NP_LEAD}」的 {want_np} 句、摘要「看到什麼（N-PORT 公開基金）」{got_np} 個、JSON 有 N-PORT 那句 {e['np_see']}）")
    if x["vis1"]:
        bad.append(f"全部打開後，開頭重複的「看到什麼：」還看得到 {len(x['vis1'])} 處：{x['vis1'][:3]}")
    # 5. 鍵盤與外觀
    kb = x.get("kb") or {}
    if not (kb.get("focus") and kb.get("tabIndex", -1) >= 0 and kb.get("disp") != "none" and kb.get("open") and kb.get("vis") and kb.get("closed")):
        bad.append(f"摘要不能用鍵盤聚焦，或按一下沒有打開／再按一下沒有關上（{kb}）")
    if kb.get("font", 0) < MIN_FONT or kb.get("ratio", 0) < T.MIN_ANY or (w <= 720 and kb.get("h", 0) < MIN_TAP):
        bad.append(f"摘要字級 {kb.get('font')}px（應 ≥ {MIN_FONT}）、對比 {kb.get('ratio', 0):.2f}（應 ≥ {T.MIN_ANY}）、高 {kb.get('h')}px（窄螢幕應 ≥ {MIN_TAP}）")
    # 6. 比重變化卡換年
    d, ed = x.get("dec"), e["dec"]
    if ed and (not d or d["n"] != 1 or not d["closed"] or d["open"] is not False or not d["ok"] or d["text"] != ed["text"]):
        bad.append(f"「比重變化」卡換到 {ed['year']} 年：重畫的那一句沒有收著或文字不對（{d and dict(d, text=d['text'][:30])}；應「{ed['text'][:30]}」）")
    if x["sw"][0] > x["sw"][1] + 1:
        bad.append(f"整頁橫向捲動（{x['sw']}）")
    return bad, len(S)


def make_judge(E, keys):
    base = T.judge

    def judge(res):
        f = [x.replace("時事分頁", "機構檔案分頁").replace("時事", "機構檔案").replace("#news", "#profiles") for x in base(dict(res, notes=True, text=max(res.get("text", 0), 200)))
             if "內容沒有畫出來" not in x]
        R = res.get("sf") or {}
        got = {x["key"]: x for x in R.get("insts") or []}
        tot, per = 0, []
        for k in keys:
            x = got.get(k)
            if not x:
                f.append(f"{k}：沒有切到")
                continue
            bad, n = check_inst(k, x, E[k], res["w"])
            tot += n
            per.append(f"{k} {n}")
            if bad:
                f.append(f"{k}：{'；'.join(bad)}")
        if len(got) != len(keys):
            f.append(f"只切到 {len(got)} 家（應 {len(keys)} 家）")
        print(f"    {len(got)} 家共 {tot} 句「看到什麼」都收著（{'、'.join(per)}）")
        return f
    return judge


def main():
    root = pathlib.Path(sys.argv[sys.argv.index("--root") + 1]).resolve() if "--root" in sys.argv else T.ROOT
    pj = root / "docs" / "data" / "profiles.json"
    if not pj.exists():
        print(f"SKIP：{pj} 不存在（先 python3 gfd.py build --public）")
        return 2
    P = json.loads(pj.read_text(encoding="utf-8"))
    E = expect(P, root)
    focus = [k for k in P.get("focus") or [] if k in E]
    keys = focus + [k for k in E if k not in focus]
    print("  期望（JSON 算得出來的句數；另有別的檔畫進來的）：" + "、".join(f"{k} {len(E[k]['must'])}（主卡 {len(E[k]['main'])}）" for k in keys))
    T.PROBE = (with_see(with_lim(T.PROBE)).replace('"#news"', '"#profiles"')
               .replace('var tab = document.getElementById("tab-news");\n    var out', 'var tab = document.getElementById("tab-profiles");\n    var out')
               .replace("hidden: tab ? tab.hidden : null", "hidden: tab ? tab.hidden : null, sf: window.__sf || {}")
               .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll("details.prof-seefold").length')
               .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".pf5-card")')
               .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));', READY)
               .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
                        "if (ready || Date.now() - t0 > 20000) setTimeout(views, 300); else setTimeout(poll, 100);\n  }"
                        + VIEWS.replace("__INSTS__", json.dumps(keys)).replace("__LAB__", json.dumps({k: E[k]["label"] for k in keys}, ensure_ascii=False))
                        .replace("__NP__", json.dumps({k: E[k]["nport"] for k in keys}))
                        .replace("__DEC__", json.dumps({k: (E[k]["dec"] or {}).get("year") for k in keys}))))
    assert "tab-news" not in T.PROBE and "__sf" in T.PROBE and "function views" in T.PROBE and "function seeShown" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
    T.judge = make_judge(E, keys)
    sys.argv = [sys.argv[0], "--root", str(root)]
    rc = T.main()
    print("PROF SEEFOLD WEB TEST", "PASSED" if rc == 0 else ("SKIPPED" if rc == 2 else "FAILED"))
    return rc


if __name__ == "__main__":
    sys.exit(main())
