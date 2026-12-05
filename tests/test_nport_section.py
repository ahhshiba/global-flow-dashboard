#!/usr/bin/env python3
"""網頁測試（2026-11-23）：N-PORT 段（web/js/81-nport.js）掛在 window.PROF_EXTRA_SECTIONS，在 file／http、390／1280、亮／暗下：
「機構檔案」分頁還沒合併時，用最小假頁面掛載——在建好的頁面上另外放 10 個容器，每家呼叫一次 render(host, {key})：
  第一輪＝真的 data/nport/site.json（走 needData 延後載入；還沒抓時 AQR／Bridgewater／Man 要列基金清單，其他 7 家一行「沒有」）；
  第二輪＝假申報做的 site（python3 -m gfd.nport --fake-site）：要畫出堆疊圖、最大多空表、幣別淨曝險，切換基金會換圖。
兩輪都檢查：沒有 JS 錯誤、限制（2026-12-05 起收在預設關閉的「先看這裡」點開處，點開後看得到「不是整家機構／名目本金不是風險／晚 60 天」）、沒有橫向捲動、對比足夠。
探針的對比與橫捲量法沿用 tests/test_news_tab.py。

用法：python3 tests/test_nport_section.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import functools
import http.server
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402

KEYS = ["bridgewater", "millennium", "citadel", "renaissance", "twosigma", "deshaw", "aqr", "elliott", "man", "point72"]
WITH_FUNDS = {"aqr", "bridgewater", "man"}

PROBE_RAW = r"""<script>
(function () {
  var errs = window.__errs = [];
  window.addEventListener("error", function (e) { errs.push("error: " + (e.message || e.type) + " @" + (e.filename || "") + ":" + (e.lineno || "")); }, true);
  window.addEventListener("unhandledrejection", function (e) { errs.push("rejection: " + ((e.reason && e.reason.message) || e.reason)); });
  var ce = console.error;
  console.error = function () { errs.push("console.error: " + Array.prototype.map.call(arguments, String).join(" ")); return ce.apply(console, arguments); };
  document.documentElement.setAttribute("data-theme", "__THEME__");
  try { localStorage.clear(); } catch (e) {}
  document.addEventListener("DOMContentLoaded", function () { document.documentElement.classList.remove("gfd-locked"); });
  var KEYS = __KEYS__, FAKE = __FAKE__;
  function lum(c) {
    var m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    var p = m[1].split(",").map(function (x) { return parseFloat(x); });
    var f = function (v) { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return { L: 0.2126 * f(p[0]) + 0.7152 * f(p[1]) + 0.0722 * f(p[2]), a: p.length > 3 ? p[3] : 1 };
  }
  function bgOf(el) {
    for (var e = el; e; e = e.parentElement) { var l = lum(getComputedStyle(e).backgroundColor); if (l && l.a > 0.5) return l.L; }
    return lum(getComputedStyle(document.body).backgroundColor).L;
  }
  function ratio(a, b) { var x = Math.max(a, b), y = Math.min(a, b); return (x + 0.05) / (y + 0.05); }
  function measure(root, out) {
    var els = root.querySelectorAll("h2, h3, h4, p, li, td, th, a, .lab, .sub, b, span, .st-l, .st-v, .st-s");
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      var own = Array.prototype.some.call(el.childNodes, function (n) { return n.nodeType === 3 && n.textContent.trim(); });
      if (!own || !el.getClientRects().length || el.closest("details:not([open])")) continue;
      var cs = getComputedStyle(el); if (cs.visibility === "hidden" || cs.display === "none") continue;
      var fg = lum(cs.color); if (!fg) continue;
      var r = ratio(fg.L, bgOf(el));
      var main = /^(H3|H4|P|TD|TH|LI|A)$/.test(el.tagName) && !el.classList.contains("muted") && !el.classList.contains("note") && !el.classList.contains("sub") && !el.classList.contains("empty");
      out.checked++; out.minAny = Math.min(out.minAny, r); if (main) out.minMain = Math.min(out.minMain, r);
      if (r < (main ? __MIN_MAIN__ : __MIN_ANY__) && out.low.length < 8) out.low.push(el.tagName + "." + el.className + " " + r.toFixed(2) + " 「" + el.textContent.trim().slice(0, 20) + "」");
    }
    var all = root.querySelectorAll("*");
    for (var j = 0; j < all.length && out.wide.length < 5; j++) {
      var rc = all[j].getBoundingClientRect(); if (rc.right <= window.innerWidth + 1 || !rc.width) continue;
      var inScroll = false;
      for (var p = all[j].parentElement; p && p !== root; p = p.parentElement) { var ox = getComputedStyle(p).overflowX; if (ox === "auto" || ox === "scroll" || ox === "hidden") { inScroll = true; break; } }
      if (!inScroll) out.wide.push(all[j].tagName + "." + all[j].className + " right=" + Math.round(rc.right));
    }
  }
  function mountAll(tag) {
    var wrap = document.createElement("div"); wrap.className = "np-test grid"; wrap.id = "np-test-" + tag; wrap.style.padding = "16px";
    document.body.insertBefore(wrap, document.body.firstChild);
    var sec = (window.PROF_EXTRA_SECTIONS || []).filter(function (s) { return s.id === "nport"; })[0];
    var hosts = {};
    KEYS.forEach(function (k) {
      var card = document.createElement("article"); card.className = "card span-12"; card.dataset.key = k;
      var hd = document.createElement("h3"); hd.textContent = (sec ? sec.title : "?") + "：" + k; card.appendChild(hd);
      var host = document.createElement("div"); card.appendChild(host); wrap.appendChild(card); hosts[k] = host;
      if (sec) sec.render(host, { key: k });
    });
    return { wrap: wrap, hosts: hosts, sec: sec };
  }
  function read(m) {
    var o = {};
    KEYS.forEach(function (k) {
      var host = m.hosts[k], lim = host.querySelector(".np-limits");
      o[k] = { none: !!host.querySelector(".np-none"), funds: host.querySelectorAll(".np-funds tbody tr").length,
        // 2026-12-05 擁有者「橘色的東西都先隱藏」：限制欄收在預設關閉的 details.lim-fold（摘要「先看這裡」）、點開看得到；改前 !lim.closest("details") && 看得到（常駐）
        limits: !!(lim && limShown(lim) && limFold(lim).firstElementChild.textContent === "先看這裡" && /不是整家機構/.test(lim.textContent) && /名目本金不是風險/.test(lim.textContent) && /晚 60 天/.test(lim.textContent)),
        rects: host.querySelectorAll(".np-chart rect").length, topRows: host.querySelectorAll("table.np-tbl tbody tr").length,
        curBars: host.querySelectorAll(".np-bar").length, chips: host.querySelectorAll(".np-chips .chip").length,
        loading: !!host.querySelector(".loading"), text: host.textContent.length,
        lead: lim ? (lim.firstChild && lim.childNodes[2] ? lim.childNodes[2].textContent : lim.textContent).slice(0, 80) : "",
        names: Array.prototype.map.call(host.querySelectorAll("table.np-tbl tbody tr td:nth-child(2)"), function (td) { return td.firstChild ? td.firstChild.textContent : ""; }).filter(function (s) { return !/^(外匯|債券|股票|商品|現金類|其他|美元指數)/.test(s); }) };
    });
    return o;
  }
  function finish(res) {
    res.errs = errs; res.w = window.innerWidth; res.sw = Math.max(document.documentElement.scrollWidth, document.body.scrollWidth);
    res.cw = document.documentElement.clientWidth; res.bodyL = lum(getComputedStyle(document.body).backgroundColor).L;
    res.low = []; res.minMain = 99; res.minAny = 99; res.checked = 0; res.wide = [];
    document.querySelectorAll(".np-test").forEach(function (w) { measure(w, res); });
    var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(res); document.body.appendChild(pre);
  }
  window.addEventListener("load", function () {
    setTimeout(function () {
      var res = { hook: !!window.PROF_EXTRA_SECTIONS };
      var a = mountAll("real"); res.hasSec = !!a.sec;
      setTimeout(function () {
        res.real = read(a);
        applyLazy("nport", FAKE); LAZY_DONE["nport"] = true;
        var b = mountAll("fake");
        setTimeout(function () {
          res.fake = read(b);
          var host = b.hosts.aqr, chips = host.querySelectorAll(".np-chips .chip"), labels = [];
          Array.prototype.forEach.call(chips, function (c) { c.click(); var s = host.querySelector(".np-chart"); labels.push(s ? s.getAttribute("aria-label") : "none"); });
          res.views = labels;
          setTimeout(function () { finish(res); }, 200);
        }, 300);
      }, 1500);
    }, 100);
  });
})();
</script>
"""
PROBE = with_lim(PROBE_RAW)      # 2026-12-05：加入限制框收合的檢查函式（tests/limfold_js.py）


EXCH = __import__("re").compile(r"^\s*N/?A\s*$|Exchange|Board of Trade|Eurex Deutschland|Clearing|Commodities Exchange Center", __import__("re").I)
EXPECT = {}     # 機構 → 家級預設季的檔數（從 docs/data/nport.json 讀；限制欄主句要用同一組）


def judge(res):
    f = []
    for k, n in EXPECT.items():
        o = (res.get("real") or {}).get(k) or {}
        if f"這 {n} 檔" not in o.get("lead", ""):
            f.append(f"real {k}：限制欄主句的檔數不是家級預設季的 {n} 檔：{o.get('lead')!r}")
        bad = [x for x in o.get("names", []) if EXCH.search(x)]
        if not o.get("names"):
            f.append(f"real {k}：沒有最大多空表")
        if bad:
            f.append(f"real {k}：最大多空的名稱是 N/A 或交易所／交易對手：{bad[:4]}")
    if res.get("errs"):
        f.append(f"JS 錯誤：{res['errs'][:3]}")
    if not res.get("hasSec"):
        f.append("window.PROF_EXTRA_SECTIONS 裡沒有 id=nport 的段")
    for rnd in ("real", "fake"):
        for k, o in (res.get(rnd) or {}).items():
            if o["loading"]:
                f.append(f"{rnd} {k}：還在載入（needData 沒回來）")
            if k in WITH_FUNDS and rnd == "real" and not (o["limits"] and (o["funds"] >= 1 or o["rects"] > 0)):
                f.append(f"{rnd} {k}：限制沒有收在預設關閉的「先看這裡」點開處（點開看得到）或基金清單沒列出（{o}）")
            if k not in WITH_FUNDS and not o["none"]:
                f.append(f"{rnd} {k}：沒有基金的機構應顯示一行「沒有」（{o}）")
        if not res.get(rnd):
            f.append(f"{rnd}：沒有結果")
    fk = res.get("fake") or {}
    for k in ("aqr", "bridgewater"):
        o = fk.get(k) or {}
        if not (o.get("limits") and o.get("rects", 0) >= 10 and o.get("topRows", 0) >= 10 and o.get("curBars", 0) >= 2):
            f.append(f"fake {k}：堆疊圖／最大多空表／幣別淨曝險沒有畫出來或限制不在預設關閉的「先看這裡」點開處（{o}）")
    v = res.get("views") or []
    if len(v) < 2 or len(set(v)) < 2:
        f.append(f"切換基金沒有換圖：{v}")
    if res.get("sw", 0) > res.get("cw", 0) + 1:
        f.append(f"整頁有橫向捲動（{res.get('sw')} > {res.get('cw')}）")
    if res.get("wide"):
        f.append(f"有元素超出視窗右邊：{res['wide']}")
    if res.get("low"):
        f.append(f"對比不足：{res['low']}")
    return f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium")
        return 2
    local, pub = root / "dashboard.html", root / "docs" / "index.html"
    if not local.exists() or not pub.exists():
        print(f"SKIP：{root} 沒有建好的頁面（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    nj = root / "docs" / "data" / "nport.json"
    site_real = json.loads(nj.read_text(encoding="utf-8")) if nj.exists() else None
    for inst in (site_real or {}).get("institutions") or []:
        fam = {x["q"]: x for x in inst.get("family") or []}
        if inst.get("default_q") in fam:
            EXPECT[inst["key"]] = fam[inst["default_q"]]["n_funds"]
    fake = subprocess.run([sys.executable, "-m", "gfd.nport", "--fake-site"], cwd=root, capture_output=True, text=True, check=True).stdout
    json.loads(fake)
    probe = PROBE.replace("__KEYS__", json.dumps(KEYS)).replace("__FAKE__", fake.replace("</", "<\\/"))
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_nport_webtest_"))
    results, srv = [], None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(T._Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src_local, src_pub = local.read_text(encoding="utf-8"), pub.read_text(encoding="utf-8")
        for mode in ("file", "http"):
            for theme in T.THEMES:
                if mode == "file":
                    page = tmp / f"local_{theme}.html"
                    page.write_text(T.inject(src_local, theme, probe), encoding="utf-8")
                    url = page.as_uri()
                else:
                    page = site / f"probe_{theme}.html"
                    page.write_text(T.inject(src_pub, theme, probe), encoding="utf-8")
                    url = f"http://127.0.0.1:{port}/{page.name}"
                for w in T.WIDTHS:
                    res, err = T.run_chrome(chrome, url, w, tmp / f"prof_{mode}_{theme}_{w}")
                    name = f"{mode} {w}px {theme}"
                    if res is None:
                        results.append((name, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                        print(f"  FAIL {name}：沒有探針結果 {err}")
                        continue
                    fl = judge(res)
                    if theme == "dark" and res["bodyL"] > 0.2:
                        fl.append("暗色主題沒有生效")
                    if theme == "light" and res["bodyL"] < 0.5:
                        fl.append("亮色主題沒有生效")
                    results.append((name, fl))
                    print(("  PASS " if not fl else "  FAIL ") + f"{name}：檢查文字 {res['checked']} 個、最低對比 一般 {res['minMain']:.2f}／全部 {res['minAny']:.2f}、"
                          f"頁寬 {res['sw']}／{res['cw']}、AQR 假資料 圖 {res['fake']['aqr']['rects']} 塊、表 {res['fake']['aqr']['topRows']} 列、切換 {len(set(res.get('views') or []))} 種圖"
                          + ("" if not fl else "  ← " + "；".join(fl)))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, fl in results if fl]
    if bad:
        print(f"NPORT SECTION WEB TEST FAILED（{len(bad)}／{len(results)}）：{bad}")
        return 1
    print(f"NPORT SECTION WEB TEST PASSED（{len(results)} 項：file／http × 390／1280 × 亮／暗）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
