#!/usr/bin/env python3
"""網頁測試（2026-12-07，第二輪）：「看到什麼」預設收起只影響機構檔案分頁，別的分頁照舊常駐。

web/js/24-profiles.js 的 profSeeWatch(root) 用 MutationObserver 看著機構檔案分頁（#tab-profiles），別的檔畫進來的「看到什麼：…」一出現就收進
<details class="prof-seefold">。它只該看這個分頁：如果改成看整個 document.body，使用者先開過機構檔案、再切到熱錢部位／推論…時，
那些分頁的「看到什麼」也會被收起來（tests/test_prof_seefold.py 只開機構檔案分頁，抓不到）。

做法：file／http × 390／1280，每一組載入兩次，兩次都照同一個順序把機構檔案以外的每個分頁切過一遍（等的是「分頁畫完、內容不再變」這個狀態）：
  甲（對照）：從頭到尾不開機構檔案。
  乙：先開 #profiles（等主卡與稽核橫條畫好、把「更多資料」打開、等裡面的卡畫好——這時 profSeeWatch 已經在看），再切其他分頁。
檢查：
  1. 乙：#tab-profiles 之外沒有任何 .prof-seefold（每切一個分頁量一次，最後再量整頁一次）；#tab-profiles 裡面有（確認收合真的啟動了）。
  2. 每個分頁「看到什麼：」的句數甲乙相同：分頁文字裡出現幾次、畫面上看得到幾次（不靠 class，直接掃文字節點）兩個數字都要一樣；
     而且推論分頁畫面上至少有一句（不然這個比對是空的；熱錢部位在規格 HS1 後預設畫面沒有「看到什麼」，改由第 3 項守）。
  3. 乙的最後直接放兩句新的「<p><b>看到什麼：</b>…</p>」：放進 #tab-cot 的不可以被收、放進 #tab-profiles 的要被收（先 profSeeFlush）。
  4. 兩次載入都沒有 JS 錯誤。

用法：python3 tests/test_prof_seefold_scope.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import functools
import http.server
import pathlib
import re
import shutil
import sys
import tempfile
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402    （借 find_chrome、run_chrome、_Quiet、ROOT；不用它的探針）

WIDTHS = (390, 1280)
# 這個分頁畫面上一定有「看到什麼：」（沒有的話比對是空的）。合併 HS1 時拿掉熱錢部位：規格 HS1 把該分頁的「看到什麼」全部收進點開處（以收合為主），
# 預設畫面本來就沒有；熱錢部位仍由第 3 項（直接放兩句進 #tab-cot，不可以被收）守著
MUST_HAVE = {"infer": "推論"}
LEAD = "看到什麼："

PROBE = r"""<script>
(function () {
  var errs = [];
  window.addEventListener("error", function (e) { errs.push("error: " + (e.message || e.type) + " @" + (e.filename || "") + ":" + (e.lineno || "")); }, true);
  window.addEventListener("unhandledrejection", function (e) { errs.push("rejection: " + ((e.reason && e.reason.message) || e.reason)); });
  var ce = console.error;
  console.error = function () { errs.push("console.error: " + Array.prototype.map.call(arguments, String).join(" ")); return ce.apply(console, arguments); };
  var VIA_PROF = __VIA_PROF__, LEAD = "看到什麼：";
  document.documentElement.setAttribute("data-theme", "light");
  try { localStorage.clear(); } catch (e) {}
  var R = { errs: errs, viaProf: VIA_PROF, tabs: [], order: [] };
  function done() { var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(R); document.body.appendChild(pre); }
  function tabEl(id) { return document.getElementById("tab-" + id); }
  function count(s, sub) { var n = 0, i = 0; while ((i = s.indexOf(sub, i)) >= 0) { n++; i += sub.length; } return n; }
  // 畫面上看得到的「看到什麼：」：文字節點含這幾個字、父元素真的看得到（關著的 <details> 裡面的內容在 Chrome 仍有版面，所以要用 checkVisibility 問）
  function seen(e) { return !!e && e.getClientRects().length > 0 && (typeof e.checkVisibility !== "function" || e.checkVisibility({ contentVisibilityAuto: true, visibilityProperty: true })); }
  function visible(root) {
    var n = 0, tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), nd;
    while ((nd = tw.nextNode())) { if (nd.nodeValue.indexOf(LEAD) >= 0 && seen(nd.parentElement)) n += count(nd.nodeValue, LEAD); }
    return n;
  }
  function flush() { if (typeof window.profSeeFlush === "function") window.profSeeFlush(); }
  function outside() { return Array.prototype.filter.call(document.querySelectorAll("details.prof-seefold"), function (d) { return !d.closest("#tab-profiles"); }); }
  // 等一個條件成立，而且之後連續三次（每 150ms 一次）量到的內容都一樣才往下（等狀態，不是等固定時間）；最多 12 秒
  function settle(cond, sig, then) {
    var t1 = Date.now(), last = null, same = 0;
    (function tick() {
      var ok = false, s = null; try { ok = !!cond(); s = ok ? sig() : null; } catch (e) {}
      if (ok && s === last) same++; else same = 0;
      last = s;
      if (same >= 3 || Date.now() - t1 > 12000) { then(same >= 3); return; }
      setTimeout(tick, 150);
    })();
  }
  function visit(ids, k, then) {
    if (k >= ids.length) return then();
    var id = ids[k];
    location.hash = "#" + id;
    settle(function () { var t = tabEl(id); return t && !t.hidden && !t.querySelector(".loading") && t.textContent.length > 0; },
      function () { var t = tabEl(id); return t.textContent.length + "/" + t.getElementsByTagName("*").length; },
      function (ok) {
        flush();
        var t = tabEl(id);
        R.tabs.push({ id: id, settled: ok, shown: !!t && !t.hidden, raw: t ? count(t.textContent, LEAD) : -1, vis: t ? visible(t) : -1,
          folds: t ? t.querySelectorAll("details.prof-seefold").length : -1, outside: outside().length });
        visit(ids, k + 1, then);
      });
  }
  function tour() {
    var ids = Array.prototype.map.call(document.querySelectorAll(".tabs [role=tab]"), function (b) { return b.dataset.tab; }).filter(function (x, i, a) { return x && x !== "profiles" && a.indexOf(x) === i; });
    R.order = ids;
    visit(ids, 0, function () {
      flush();
      var out = outside();
      R.outside = out.length;
      R.outsideWhere = out.slice(0, 4).map(function (d) { var t = d.closest(".tab-panel, [id^=tab-]"); return (t ? t.id : "?") + "：" + d.textContent.slice(0, 30); });
      R.inProf = document.querySelectorAll("#tab-profiles details.prof-seefold").length;
      if (VIA_PROF) {
        // 直接放兩句新的：別的分頁裡的不可以被收，機構檔案分頁裡的要被收
        var mk = function (host) { var p = document.createElement("p"); var b = document.createElement("b"); b.textContent = LEAD; p.appendChild(b); p.appendChild(document.createTextNode("測試用的一句。")); host.appendChild(p); return p; };
        var a = mk(tabEl("cot")), c = mk(tabEl("profiles"));
        flush();
        R.inject = { other: !!a.closest("details.prof-seefold"), prof: !!c.closest("details.prof-seefold") };
        a.remove(); (c.closest("details.prof-seefold") || c).remove();
      }
      done();
    });
  }
  function start() {
    if (!VIA_PROF) return tour();
    location.hash = "#profiles";
    var tab = tabEl("profiles");
    settle(function () { return tab && !tab.hidden && tab.querySelector(".pf5-main .card") && tab.querySelector(".aud-bar") && !tab.querySelector(".loading"); },
      function () { return String(tab.textContent.length); },
      function (ok1) {
        var fold = tab.querySelector("details.pf5-fold");
        if (fold) { fold.open = true; if (fold._draw) fold._draw(); }
        settle(function () { return fold && fold.querySelector(".prof-page .card") && !tab.querySelector(".loading"); },
          function () { return tab.textContent.length + "/" + tab.getElementsByTagName("*").length; },
          function (ok2) {
            flush();
            R.prof = { settled: ok1 && ok2, folds: tab.querySelectorAll("details.prof-seefold").length, open: tab.querySelectorAll("details.prof-seefold[open]").length, raw: count(tab.textContent, LEAD) };
            tour();
          });
      });
  }
  document.addEventListener("DOMContentLoaded", function () { document.documentElement.classList.remove("gfd-locked"); });
  window.addEventListener("load", function () { setTimeout(start, 300); });
})();
</script>
"""


def inject(html, via_prof):
    m = re.search(r"<head>\s*(<meta charset=\"utf-8\">)?", html)
    if not m:
        raise SystemExit("頁面沒有 <head>，無法注入探針")
    return html[:m.end()] + "\n" + PROBE.replace("__VIA_PROF__", "true" if via_prof else "false") + html[m.end():]


def judge(base, prof):
    """base＝沒開過機構檔案的那次、prof＝先開機構檔案的那次。"""
    f = []
    for name, R in (("甲（不開機構檔案）", base), ("乙（先開機構檔案）", prof)):
        if R["errs"]:
            f.append(f"{name} JS 錯誤：{R['errs'][:2]}")
        lost = [t["id"] for t in R["tabs"] if not t["shown"] or not t["settled"]]
        if lost or len(R["tabs"]) != len(R["order"]) or len(R["order"]) < 5:
            f.append(f"{name} 有分頁沒切到或沒畫完：{lost}（切了 {len(R['tabs'])}／{len(R['order'])} 個）")
    if base["order"] != prof["order"]:
        f.append(f"兩次載入切的分頁不一樣：{base['order']}／{prof['order']}")
        return f
    P = prof.get("prof") or {}
    if not P.get("settled") or not P.get("folds") or P.get("open") or P.get("folds") != P.get("raw"):
        f.append(f"乙：機構檔案分頁沒有畫完，或裡面的「看到什麼」沒有全部收著（測試的前提）：{P}")
    # 1. 機構檔案分頁之外不可以有 .prof-seefold
    hit = [f"{t['id']}（分頁裡 {t['folds']} 個、整頁在機構檔案之外 {t['outside']} 個）" for t in prof["tabs"] if t["folds"] or t["outside"]]
    if hit or prof.get("outside"):
        f.append(f"乙：#tab-profiles 之外出現了 .prof-seefold（別的分頁的「看到什麼」被收起來了）：{hit[:5]}；最後整頁 {prof.get('outside')} 個 {prof.get('outsideWhere')}")
    if not prof.get("inProf"):
        f.append("乙：切完其他分頁後 #tab-profiles 裡面沒有任何 .prof-seefold（收合沒有啟動？）")
    if base.get("outside") or base.get("inProf"):
        f.append(f"甲：沒開過機構檔案，整頁卻有 .prof-seefold（機構檔案之外 {base.get('outside')} 個、裡面 {base.get('inProf')} 個）")
    # 2. 每個分頁的句數甲乙相同
    B = {t["id"]: t for t in base["tabs"]}
    diff = [f"{t['id']}：文字裡 {B[t['id']]['raw']} → {t['raw']} 次、畫面上 {B[t['id']]['vis']} → {t['vis']} 次" for t in prof["tabs"]
            if t["id"] in B and (B[t["id"]]["raw"] != t["raw"] or B[t["id"]]["vis"] != t["vis"])]
    if diff:
        f.append(f"先開過機構檔案之後，別的分頁「看到什麼：」的句數變了（甲 → 乙）：{diff[:5]}")
    empty = [zh for k, zh in MUST_HAVE.items() if not (B.get(k) or {}).get("vis")]
    if empty:
        f.append(f"{'、'.join(empty)}分頁畫面上沒有任何「看到什麼：」（這個比對是空的；分頁改版了？）")
    # 3. 直接放進去的兩句
    inj = prof.get("inject") or {}
    if inj.get("other") is not False or inj.get("prof") is not True:
        f.append(f"直接放進分頁的「看到什麼：」：放進熱錢部位的不可以被收（現在 {inj.get('other')}）、放進機構檔案的要被收（現在 {inj.get('prof')}）")
    return f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT), help="專案根目錄（要有建好的 dashboard.html 與 docs/）")
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium（設 GFD_CHROME 或安裝 Playwright 的 chromium_headless_shell）")
        return 2
    local, pub = root / "dashboard.html", root / "docs" / "index.html"
    if not local.exists() or not pub.exists():
        print(f"SKIP：{root} 沒有建好的 dashboard.html 或 docs/index.html（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_webtest_"))
    fails, srv = [], None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(T._Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src = {"file": local.read_text(encoding="utf-8"), "http": pub.read_text(encoding="utf-8")}
        for mode in ("file", "http"):
            urls = {}
            for via in (False, True):
                nm = f"scope_{mode}_{'prof' if via else 'base'}.html"
                page = (tmp if mode == "file" else site) / nm
                page.write_text(inject(src[mode], via), encoding="utf-8")
                urls[via] = page.as_uri() if mode == "file" else f"http://127.0.0.1:{port}/{nm}"
            for w in WIDTHS:
                name = f"{mode} {w}px"
                got = {}
                for via in (False, True):
                    res, err = T.run_chrome(chrome, urls[via], w, tmp / f"prof_{mode}_{w}_{int(via)}")
                    if res is None:
                        fails.append(f"{name}：{'乙' if via else '甲'} 瀏覽器沒有回傳探針結果：{err or ''}")
                    got[via] = res
                if got[False] is None or got[True] is None:
                    print(f"  FAIL {name}：瀏覽器沒有回傳探針結果")
                    continue
                f = judge(got[False], got[True])
                vis0 = {t["id"]: t["vis"] for t in got[False]["tabs"] if t["vis"]}
                vis1 = sum(t["vis"] for t in got[True]["tabs"])
                print(("  PASS " if not f else "  FAIL ") + f"{name}：切了 {len(got[True]['tabs'])} 個分頁；先開機構檔案那次，機構檔案裡收著 {got[True].get('inProf')} 句、之外 {got[True].get('outside')} 個收合；"
                      f"別的分頁畫面上看得到的「看到什麼：」沒開過機構檔案時 {sum(vis0.values())} 句（{'、'.join(f'{k} {v}' for k, v in vis0.items())}）、先開過之後 {vis1} 句"
                      + ("" if not f else "  ← " + "；".join(f)))
                fails += [f"{name}：{x}" for x in f]
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    print("PROF SEEFOLD SCOPE WEB TEST", "PASSED" if not fails else f"FAILED（{len(fails)} 項）")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
