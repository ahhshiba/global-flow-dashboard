#!/usr/bin/env python3
"""網頁測試（2026-11-12）：「大型對沖基金公開持股（13F）」那一段（web/js/71-inst13f.js 的 inst13fSection）
在 file／http、390／1280、亮／暗沒有 JS 錯誤、限制說明常駐、有畫出表格、沒有橫向捲動、文字對比足夠。

事件研究分頁（另一個分支）合併前沒有掛點，所以探針自己在 <main> 最前面放一個 .tab＋.grid 容器，
呼叫 window.CS_EXTRA_SECTIONS 裡 id＝inst13f 的 render(host)，並打開所有「點開」再量。
兩組資料各測一次：
  fixture＝假 EDGAR 快取（3 家 × 3 年，gfd.inst13f 的自我測試產生器）跑出來的 site.json：有共同加碼、前 10 大、變化
  current＝專案現在的 data/inst13f/site.json（可能是空的：SEC 擋下時只有覆蓋表）
探針與判讀沿用 tests/test_news_tab.py。

用法：python3 tests/test_inst13f_section.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import gzip
import json
import pathlib
import re
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import test_news_tab as T     # noqa: E402
from gfd import inst13f as I  # noqa: E402

HOST_JS = r"""
  window.__i13host = function () {
    var h = document.getElementById("i13-host");
    if (h) return h;
    var main = document.querySelector("main"); if (!main) return null;
    var regs = (window.CS_EXTRA_SECTIONS || []).filter(function (x) { return /^inst13f/.test(x.id); });
    if (regs.length !== 2) { errs.push("CS_EXTRA_SECTIONS 裡的 inst13f 段落不是 2 個（page＋event）"); return null; }
    h = document.createElement("section"); h.className = "tab"; h.id = "i13-host";
    var g = document.createElement("div"); g.className = "grid"; h.appendChild(g);
    main.insertBefore(h, main.firstChild);
    regs.forEach(function (r) {   // 和 71-casestudy.js 的 cesExtras 一樣：每段一張卡片，render(卡片內容區, ctx)
      var c = card({ title: r.title, span: 12 }); g.appendChild(c.el);
      var node = r.render(c.body, r.scope === "event" ? { event: { id: "x", date: "__EVDATE__" }, site: {} } : { site: {} });
      if (node && node.nodeType) c.body.appendChild(node);
    });
    return h;
  };
  function openAll() { var d = document.querySelectorAll("#i13-host details"); for (var i = 0; i < d.length; i++) d[i].open = true; }
"""


def make_probe(evdate="2014-06-01"):
    p = T._BASE_PROBE.replace("__EVDATE__", evdate) if "__EVDATE__" in T._BASE_PROBE else T._BASE_PROBE
    p = p.replace('  function lum(c) {', HOST_JS + '  function lum(c) {', 1)
    p = p.replace('  function finish() {\n    var tab = document.getElementById("tab-news");', '  function finish() {\n    openAll();\n    var tab = window.__i13host();', 1)
    p = p.replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".i13-tbl tbody tr").length')
    p = p.replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".i13-notes")')
    p = p.replace('    var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));',
                  '    var tab = window.__i13host();\n    var ready = tab && tab.querySelector(".i13-notes") && !tab.querySelector(".loading");')
    for must in ("__i13host();\n    var ready", "openAll();", ".i13-tbl tbody tr", ".i13-notes"):
        if must not in p:
            raise SystemExit(f"探針替換失敗（test_news_tab.py 的探針改過了？）：{must}")
    return p.replace("document.getElementById(\"tab-news\")", "window.__i13host()").replace("__EVDATE__", evdate)


def fixture_site():
    """3 家 × 3 年（2012 文字格式、2013／2014 XML）的假快取 → analyze → site dict。"""
    rows_t = [("APPLE INC", "037833100", 1000, 50000), ("MICROSOFT CORP", "594918104", 3000, 100000), ("EXXON MOBIL CORP", "30231G102", 2000, 40000)]
    rows_x = [[("APPLE INC", "037833100", 25_000, 125_000, ""), ("MICROSOFT CORP", "594918104", 9_000, 150_000, ""), ("NVIDIA CORPORATION", "67066G104", 7_000, 60_000, "")],
              [("APPLE INC", "037833100", 40_000, 200_000, ""), ("NVIDIA CORPORATION", "67066G104", 10_500, 600_000, ""), ("JPMORGAN CHASE & CO", "46625H100", 12_000, 100_000, ""),
               ("NVIDIA CORPORATION", "67066G104", 2_000, 10_000, "Call")]]
    saved = I.INSTITUTIONS
    td = tempfile.TemporaryDirectory()
    raw, out = pathlib.Path(td.name) / "raw", pathlib.Path(td.name) / "out"
    try:
        I.INSTITUTIONS = []
        for k, (key, label) in enumerate((("alpha", "Alpha Capital"), ("beta", "Beta Partners"), ("gamma", "Gamma Fund（測試）")), 1):
            cik = str(k)
            accs = [f"000000000{cik}-13-000001", f"000000000{cik}-14-000001", f"000000000{cik}-15-000001"]
            subs = [("13F-HR", "2012-12-31", "2013-02-14", accs[0]), ("13F-HR", "2013-12-31", "2014-02-14", accs[1]), ("13F-HR", "2014-12-31", "2015-02-14", accs[2])]
            I._atomic(raw / "submissions" / f"CIK{I._cik10(cik)}.json", I._fake_sub(cik, label, subs))
            I._atomic(I._filing_path(raw, cik, accs[0]), gzip.compress(I._fake_text(rows_t, 6000).encode()))
            for acc, rx in zip(accs[1:], rows_x):
                I._atomic(I._filing_path(raw, cik, acc), gzip.compress(I._fake_xml(rx, sum(r[2] for r in rx), len(rx)).encode()))
            I.INSTITUTIONS.append(dict(key=key, label=label, ciks=[(cik, label)], style="測試用的假機構"))
        site = I.analyze(raw, out, log=lambda *a: None)
        site["fetch"] = dict(at="2026-11-12T20:00:00", ok=False, refused="測試：SEC 回 403（假的）", requests=0)
        return site
    finally:
        I.INSTITUTIONS = saved
        td.cleanup()


def swap_data(root, site_obj, workdir):
    """複製 dashboard.html 與 docs/，把 inst13f 的延後載入資料換成 site_obj。回傳新的 root。"""
    import shutil
    new = workdir / "root"
    if new.exists():
        shutil.rmtree(new)
    (new / "docs").parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(root / "docs", new / "docs")
    text = json.dumps(site_obj, ensure_ascii=False, separators=(",", ":"))
    html = (root / "dashboard.html").read_text(encoding="utf-8")
    pat = re.compile(r'(<script id="gfd-lazy-inst13f" type="application/json">)(.*?)(</script>)', re.S)
    if not pat.search(html):
        raise SystemExit("dashboard.html 沒有 gfd-lazy-inst13f 區塊（build.py 沒有加 inst13f 延後載入鍵？）")
    html = pat.sub(lambda m: m.group(1) + text.replace("</", "<\\/") + m.group(3), html, count=1)
    (new / "dashboard.html").write_text(html, encoding="utf-8")
    (new / "docs" / "data" / "inst13f.json").write_text(text, encoding="utf-8")
    return new


_ORIG_JUDGE = T.judge


def judge(res):
    f = [x.replace("時事分頁沒有顯示（#news 沒有打開）", "13F 段落沒有畫出來").replace("時事分頁", "13F 段落").replace("限制說明", "常駐限制說明")
         for x in _ORIG_JUDGE(dict(res, text=max(res["text"], 200)))]
    if WANT_ROWS and res["cards"] < WANT_ROWS:
        f.append(f"表格列數 {res['cards']} < {WANT_ROWS}（共同加碼／前 10 大／歷年／覆蓋表沒有畫出來？）")
    return f


WANT_ROWS = 0


def main():
    global WANT_ROWS
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    if not (root / "dashboard.html").exists() or not (root / "docs" / "index.html").exists():
        print(f"SKIP：{root} 沒有建好的 dashboard.html 或 docs/index.html")
        return 2
    T.PROBE = make_probe()
    T.judge = judge
    cur = root / "data" / "inst13f" / "site.json"
    sets = [("fixture", fixture_site(), 10)]
    if cur.exists():
        sets.append(("current", json.loads(cur.read_text(encoding="utf-8")), 1))
    rc = 0
    with tempfile.TemporaryDirectory() as td:
        for name, site, want in sets:
            print(f"── 資料：{name}")
            WANT_ROWS = want
            T.PROBE = make_probe("2014-06-01" if name == "fixture" else "2020-03-11")   # 事件研究表那一段：fixture 有 2013／2014
            new = swap_data(root, site, pathlib.Path(td) / name)
            sys.argv = [sys.argv[0], "--root", str(new)]
            r = T.main()
            if r == 2:
                return 2
            rc = rc or r
    print("（上面「時事卡」數字＝13F 段落裡的表格列數）")
    print("INST13F WEB TEST", "PASSED" if rc == 0 else "FAILED")
    return rc


if __name__ == "__main__":
    sys.exit(main())
