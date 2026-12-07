#!/usr/bin/env python3
"""網頁測試（2026-11-26，規格 K）：數字稽核橫條（web/js/76-audit.js）。
機構檔案（#profiles）與熱錢部位（#cot）兩個分頁，在 file／http、390／1280、亮／暗下：沒有 JS 錯誤、橫條在分頁最上面（沒有不符時常駐；有不符時是橘色，2026-12-05 起收在預設關閉的 lim-fold、摘要寫出筆數、點開看得到）、
橫條上的筆數（N、通過、不符、無法驗證）＝ data/audit/site.json 的 by_tab、不符 > 0 時用警示色、明細點得開而且有列、有 CSV 連結、
機構檔案每家有「數字稽核（這家機構）」一段且筆數＝by_inst、沒有橫向捲動、文字對比足夠。探針與判讀沿用 tests/test_news_tab.py。

用法：python3 tests/test_audit_bar.py [--root 專案根目錄]（先 python3 -m gfd.audit && python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402
from seefold_js import with_see     # noqa: E402

TABS = ("profiles", "cot", "infer")
_ORIG_JUDGE = T.judge
EXTRA = r"""
  // 2026-12-03 規格 T：機構檔案頂端只留一行，完整橫條（.aud-full）與「這家機構」那段收進分頁最下面的收合區（details.pf5-fold，點開才畫）：先打開收合區
  function audOpen(tab) { var pf = tab && tab.querySelector("details.pf5-fold"); if (pf && !pf.open) { pf.open = true; if (pf._draw) pf._draw(); }
    // 2026-12-07：「看到什麼」的收合（details.prof-seefold，只有機構檔案分頁有）不在這裡先打開，留給 audInfo 檢查「預設關、點開看得到」
    var d = tab ? tab.querySelectorAll(".aud-bar details:not(.prof-seefold), .prof-extra[data-extra=audit] details:not(.prof-seefold)") : []; for (var i = 0; i < d.length; i++) d[i].open = true; }
  function audInfo(tab) {
    var b = tab ? tab.querySelector(".aud-bar") : null, out = { bar: !!b };
    if (!b) return out;
    var line = b.querySelector(".aud-line"), t = line ? line.textContent.replace(/,/g, "") : "";
    var m = t.match(/這一頁 (\d+) 個數字.*?通過 (\d+)、不符 (\d+)、待人工核對 (\d+)、無法驗證 (\d+)/);
    out.nums = m ? [+m[1], +m[2], +m[3], +m[4], +m[5]] : null;
    out.warn = b.classList.contains("aud-warn");
    // 2026-12-05 第二輪（擁有者「橘色的東西都先隱藏」）：有不符時橫條是橘色，收進預設關閉的 details.lim-fold，摘要直接寫出筆數；
    // 那時改查「收在 lim-fold、預設關閉、外面沒有別的收合、點開看得到」，位置以那個收合計。沒有不符時照舊常駐、不在任何 <details> 裡
    var fold = limFold(b);
    out.label = fold ? fold.firstElementChild.textContent : null;
    out.inDetails = out.warn ? !limShown(b) : !!b.closest("details");
    out.visible = !!b.getClientRects().length;
    var box = fold || b, idx = Array.prototype.indexOf.call(tab.children, box);
    // 規格 T：機構檔案的稽核一行緊接在機構選擇列（.prof-inst）後面＝第 3 個子元素。改前：idx ≤ 1
    out.top = idx >= 0 && (idx <= 1 || (idx === 2 && !!box.previousElementSibling && box.previousElementSibling.classList.contains("prof-inst")));
    // 2026-12-07 規格 HS1：熱錢部位分頁的橫條移到分頁最下面（第一屏留給問題、結論與第一張圖）＝分頁的最後一個子元素
    out.bottom = idx >= 0 && idx === tab.children.length - 1;
    var full = tab.querySelector(".aud-bar.aud-full") || b;     // 規格 T：明細、CSV、看到什麼在收合區裡的完整橫條；其他分頁就是頂端那條
    out.rows = full.querySelectorAll("table.aud-tbl tbody tr").length;
    out.csv = !!full.querySelector('a[href$="audit_checks.csv"], a[href$="audit_checks_public.csv"]');
    out.seen = !!(full.querySelector(".aud-seen") && /看到什麼/.test(full.querySelector(".aud-seen").textContent));
    // 2026-12-07 擁有者「以收合為主」：機構檔案分頁裡那一句收在預設關閉的 details.prof-seefold（摘要「看到什麼」）、點開看得到＝"fold"；
    // 別的分頁照舊常駐（不在 prof-seefold 裡、看得到）＝"plain"；其餘＝"bad"
    var sn = full.querySelector(".aud-seen");
    out.seenFold = !sn ? null : seeFold(sn) ? (seeShown(sn) && /^看到什麼：/.test(sn.textContent) ? "fold" : "bad") : (!sn.closest("details.prof-seefold") && sn.getClientRects().length ? "plain" : "bad");
    out.seenAll = Array.prototype.map.call(tab.querySelectorAll(".aud-seen"), function (e) { return seeFold(e) ? (seeShown(e) ? "fold" : "bad") : "plain"; });
    out.junk = [];
    var tw = document.createTreeWalker(b, NodeFilter.SHOW_TEXT), nd;
    while ((nd = tw.nextNode())) { var s0 = nd.nodeValue.trim(); if (s0 === "null" || s0 === "undefined" || s0.indexOf("[object ") >= 0) out.junk.push(s0.slice(0, 40)); }
    tw = document.createTreeWalker(full, NodeFilter.SHOW_TEXT);   // 規格 T：收合區裡的完整橫條也查
    while ((nd = tw.nextNode())) { var s = nd.nodeValue.trim(); if (s === "null" || s === "undefined" || s.indexOf("[object ") >= 0) out.junk.push(s.slice(0, 40)); }
    var inst = tab.querySelector(".prof-extra[data-extra=audit] .aud-line");
    out.inst = inst ? inst.textContent.replace(/,/g, "") : null;
    out.instRows = tab.querySelectorAll(".prof-extra[data-extra=audit] table.aud-tbl tbody tr").length;
    out.key = (function () { try { return JSON.parse(localStorage.getItem("gfd:prof:inst")); } catch (e) { return null; } })();
    return out;
  }
"""


def make_probe(tab):
    p = T._BASE_PROBE.replace('"#news"', f'"#{tab}"').replace('document.getElementById("tab-news")', f'document.getElementById("tab-{tab}")')
    p = p.replace('  function lum(c) {', EXTRA + '  function lum(c) {', 1)
    old_ready = f'    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));'
    if old_ready not in p:
        raise SystemExit("探針替換失敗（test_news_tab.py 的探針改過了？）")
    p = p.replace(old_ready, '    var ready = tab && !tab.hidden && tab.querySelector(".aud-bar") && !tab.querySelector(".loading");')
    p = p.replace('  function finish() {\n    var tab = document.getElementById("tab-' + tab + '");',
                  '  function finish() {\n    var tab = document.getElementById("tab-' + tab + '");\n    audOpen(tab);', 1)
    p = p.replace("tables: tab ? tab.querySelectorAll(\"table\").length : 0,", "tables: tab ? tab.querySelectorAll(\"table\").length : 0, aud: audInfo(tab),")
    if "aud: audInfo(tab)" not in p or "audOpen(tab);" not in p:
        raise SystemExit("探針替換失敗（finish）")
    return with_see(with_lim(p))


def make_judge(tab, A):
    want = A["by_tab"][tab]

    def judge(res):
        f = [x for x in _ORIG_JUDGE(dict(res, notes=True, text=max(res.get("text", 0), 200)))
             if "時事分頁內容" not in x]
        f = [x.replace("時事分頁沒有顯示（#news 沒有打開）", f"#{tab} 分頁沒有顯示") for x in f]
        a = res.get("aud") or {}
        if not a.get("bar"):
            f.append("沒有稽核橫條")
            return f
        exp = [want["n"], want["pass_"], want["fail"], want.get("review", 0), want["unverifiable"]]
        if a.get("nums") != exp:
            f.append(f"橫條數字 {a.get('nums')} ≠ JSON {exp}")
        if a.get("warn") != (want["fail"] > 0):
            f.append(f"警示色 {a.get('warn')}（不符 {want['fail']}）")
        where_ok = a.get("bottom") if tab == "cot" else a.get("top")      # 熱錢部位（規格 HS1）：在分頁最下面；其他分頁照舊在最上面
        where = "最下面" if tab == "cot" else "最上面"
        if a.get("inDetails") or not a.get("visible") or not where_ok:
            f.append(f"橫條不在分頁{where}，或有不符時沒有收在預設關閉、摘要正確的 lim-fold 裡、點開看不到" if want["fail"] > 0 else f"橫條不是常駐在分頁{where}")
        want_label = f"數字稽核：{want['n']:,} 個數字裡有 {want['fail']:,} 個不符" if want["fail"] > 0 else None
        if a.get("label") != want_label:
            f.append(f"收合摘要「{a.get('label')}」≠「{want_label}」")
        if (want["fail"] + want.get("review", 0) + want["unverifiable"]) and not a.get("rows"):
            f.append("明細點開後沒有列")
        if not a.get("csv"):
            f.append("沒有 CSV 連結")
        if not a.get("seen"):
            f.append("沒有規則產生的「看到什麼」")
        # 2026-12-07：只有機構檔案分頁把「看到什麼」收起來（預設關、點開看得到）；別的分頁照舊常駐
        want_fold = "fold" if tab == "profiles" else "plain"
        if a.get("seenFold") != want_fold or any(v != want_fold for v in a.get("seenAll") or [""]):
            f.append(f"「看到什麼」{a.get('seenFold')}（這個分頁每一句都應是 {want_fold}：fold＝收在預設關閉的點開處、plain＝常駐；全部 {a.get('seenAll')}）")
        if a.get("junk"):
            f.append(f"稽核列或明細裡有文字等於 null／undefined 或含 [object ：{a['junk'][:3]}")
        if tab == "profiles":
            key = a.get("key")
            c = A["by_inst"].get(key) if key else None
            if a.get("inst") is None:
                f.append("機構頁沒有「數字稽核（這家機構）」")
            elif c:
                m = re.search(r"：(\d+) 個數字.*?通過 (\d+)、不符 (\d+)、待人工核對 (\d+)、無法驗證 (\d+)", a["inst"])
                if not m or [int(x) for x in m.groups()] != [c["n"], c["pass_"], c["fail"], c.get("review", 0), c["unverifiable"]]:
                    f.append(f"機構 {key} 的筆數 {m.groups() if m else a['inst'][:60]} ≠ JSON {c}")
                if (c["fail"] + c.get("review", 0) + c["unverifiable"]) and not a.get("instRows"):
                    f.append("機構的明細點開後沒有列")
        return f
    return judge


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    sp = root / "data" / "audit" / "site.json"
    if not (root / "dashboard.html").exists() or not (root / "docs" / "index.html").exists() or not sp.exists():
        print(f"SKIP：{root} 沒有建好的 dashboard.html／docs/index.html 或 data/audit/site.json")
        return 2
    A = json.loads(sp.read_text(encoding="utf-8"))
    rc = 0
    for tab in TABS:
        T.PROBE = make_probe(tab)
        T.judge = make_judge(tab, A)
        sys.argv = [sys.argv[0], "--root", str(root)]
        print(f"== #{tab}")
        r = T.main()
        rc = max(rc, r)
    print("AUDIT BAR WEB TEST", "PASSED" if rc == 0 else ("SKIPPED" if rc == 2 else "FAILED"))
    return rc


if __name__ == "__main__":
    sys.exit(main())
