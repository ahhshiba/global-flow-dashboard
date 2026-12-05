#!/usr/bin/env python3
"""網頁測試（2026-11-09 起網頁測試放在 repo 的 tests/）：「時事」分頁在 file／http 兩種模式、390／1280 寬、亮／暗色下
沒有 JS 錯誤、沒有橫向捲動、文字對比足夠。只用標準庫＋一個無頭 Chromium（Playwright 下載的 headless_shell，或 PATH 上的 chromium）。

做法：把建好的頁面複製到暫存、在 <head> 最前面注入一段探針（收集 error／unhandledrejection／console.error、設定主題、打開 #news），
用無頭瀏覽器 --dump-dom 執行，探針把結果寫進 <pre id="__probe">，這支程式讀回來判斷。
  file 模式：dashboard.html（本機單檔版，延後載入的資料在同頁 JSON 區塊）
  http 模式：docs/（公開版，延後載入的資料用 fetch 讀 docs/data/*.json；登入頁由探針拿掉）

用法：
  python3 tests/test_news_tab.py [--root 專案根目錄]     # 先 python3 gfd.py build && python3 gfd.py build --public
  GFD_CHROME=/path/to/chrome 指定瀏覽器
結束碼：0 全部通過、1 有失敗、2 沒有瀏覽器或沒有建好的頁面（沒有測）。
"""
import argparse
import functools
import glob
import http.server
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from limfold_js import with_lim     # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
WIDTHS = (390, 1280)
THEMES = ("light", "dark")
MIN_MAIN = 4.5          # 一般文字（標題、內文、表格）的最低對比
MIN_ANY = 3.0           # 次要文字（灰字、標籤）的最低對比

PROBE = r"""<script>
(function () {
  var errs = window.__errs = [];
  window.addEventListener("error", function (e) { errs.push("error: " + (e.message || e.type) + " @" + (e.filename || "") + ":" + (e.lineno || "")); }, true);
  window.addEventListener("unhandledrejection", function (e) { errs.push("rejection: " + ((e.reason && e.reason.message) || e.reason)); });
  var ce = console.error;
  console.error = function () { errs.push("console.error: " + Array.prototype.map.call(arguments, String).join(" ")); return ce.apply(console, arguments); };
  document.documentElement.setAttribute("data-theme", "__THEME__");
  try { localStorage.clear(); } catch (e) {}
  try { history.replaceState(null, "", "#news"); } catch (e) { location.hash = "#news"; }
  document.addEventListener("DOMContentLoaded", function () { document.documentElement.classList.remove("gfd-locked"); });
  function lum(c) {
    var m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    var p = m[1].split(",").map(function (x) { return parseFloat(x); });
    var f = function (v) { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return { L: 0.2126 * f(p[0]) + 0.7152 * f(p[1]) + 0.0722 * f(p[2]), a: p.length > 3 ? p[3] : 1 };
  }
  function bgOf(el) {
    for (var e = el; e; e = e.parentElement) {
      var b = getComputedStyle(e).backgroundColor, l = lum(b);
      if (l && l.a > 0.5) return l.L;
    }
    return lum(getComputedStyle(document.body).backgroundColor).L;
  }
  function ratio(a, b) { var x = Math.max(a, b), y = Math.min(a, b); return (x + 0.05) / (y + 0.05); }
  function finish() {
    var tab = document.getElementById("tab-news");
    var out = { errs: errs, hidden: tab ? tab.hidden : null, w: window.innerWidth,
      sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth), cw: document.documentElement.clientWidth,
      cards: tab ? tab.querySelectorAll(".ne-event").length : 0, notes: tab ? !!tab.querySelector(".ne-notes") : false,
      tables: tab ? tab.querySelectorAll("table").length : 0, text: tab ? tab.textContent.length : 0,
      bodyL: lum(getComputedStyle(document.body).backgroundColor).L, low: [], minMain: 99, minAny: 99, checked: 0, wide: [] };
    if (tab) {
      var els = tab.querySelectorAll("h2, h3, h4, p, li, td, th, a, .pill, .tag, .v, .lab, .sub, b, code");
      for (var i = 0; i < els.length; i++) {
        var el = els[i];
        var own = Array.prototype.some.call(el.childNodes, function (n) { return n.nodeType === 3 && n.textContent.trim(); });
        if (!own || !el.getClientRects().length) continue;
        var cs = getComputedStyle(el);
        if (cs.visibility === "hidden" || cs.display === "none") continue;
        var fg = lum(cs.color); if (!fg) continue;
        var r = ratio(fg.L, bgOf(el));
        var main = /^(H2|H3|H4|P|TD|TH|LI|A)$/.test(el.tagName) && !el.classList.contains("muted") && !el.classList.contains("empty")
          && !el.classList.contains("note") && !el.classList.contains("card-sub") && !el.classList.contains("sub");
        out.checked++;
        out.minAny = Math.min(out.minAny, r);
        if (main) out.minMain = Math.min(out.minMain, r);
        if (r < (main ? __MIN_MAIN__ : __MIN_ANY__) && out.low.length < 8) out.low.push(el.tagName + "." + el.className + " " + r.toFixed(2) + " 「" + el.textContent.trim().slice(0, 20) + "」");
      }
      var all = tab.querySelectorAll("*");
      for (var j = 0; j < all.length && out.wide.length < 5; j++) {   // 超出視窗右邊、又不在可以橫捲的容器裡的元素
        var rc = all[j].getBoundingClientRect();
        if (rc.right <= window.innerWidth + 1 || !rc.width) continue;
        var inScroll = false;
        for (var p = all[j].parentElement; p && p !== tab; p = p.parentElement) {
          var ox = getComputedStyle(p).overflowX;
          if (ox === "auto" || ox === "scroll" || ox === "hidden") { inScroll = true; break; }
        }
        if (!inScroll) out.wide.push(all[j].tagName + "." + all[j].className + " right=" + Math.round(rc.right));
      }
    }
    var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(out);
    document.body.appendChild(pre);
  }
  var t0 = Date.now();
  function poll() {
    var tab = document.getElementById("tab-news");
    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));
    if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);
  }
  window.addEventListener("load", function () { setTimeout(poll, 50); });
})();
</script>
"""
_BASE_PROBE = PROBE     # 別的網頁測試（test_range_card 等）會改 PROBE 再呼叫 main()：只有原樣的探針才加「過去的時事」那段

# 2026-11-11「過去的時事」：多量幾個數，畫完先打開第一個有時事的日子（點開才載入 news_history），等時事卡畫出來再量（對比、橫捲也含點開的內容）
NEWS_HISTORY_PATCH = (
    ('      tables: tab ? tab.querySelectorAll("table").length : 0,',
     '      days: tab ? tab.querySelectorAll("details.ne-day").length : 0, bf: tab ? tab.querySelectorAll("details.ne-day .ne-bf").length : 0,\n'
     '      opened: tab ? tab.querySelectorAll(".ne-day-body .ne-event").length : 0, statRows: tab ? tab.querySelectorAll("table.ne-stats tbody tr").length : 0,\n'
     '      tables: tab ? tab.querySelectorAll("table").length : 0,'),
    ("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
     "if (ready || Date.now() - t0 > 15000) setTimeout(openDay, 300); else setTimeout(poll, 100);\n  }\n"
     "  function openDay() {\n"
     "    var tab = document.getElementById(\"tab-news\");\n"
     "    var det = tab ? Array.prototype.find.call(tab.querySelectorAll(\"details.ne-day\"), function (d) { return !d.querySelector(\".pill-warn\"); }) : null;\n"
     "    if (!det) return finish();\n"
     "    det.open = true;\n"
     "    var t1 = Date.now();\n"
     "    (function wait() {\n"
     "      if (det.querySelector(\".ne-event\") || det.querySelector(\".ne-day-body .empty:not(.loading)\") || Date.now() - t1 > 10000) setTimeout(finish, 300);\n"
     "      else setTimeout(wait, 100);\n"
     "    })();\n"
     "  }"),
)


# 2026-12-05：最上面的限制說明（.ne-notes，橘色）收在預設關閉的 details.lim-fold 裡（web/js/89-limfold.js）：
# 收合、預設關閉、摘要對、外面沒有別的 <details>、點開後看得到（規則見 tests/limfold_js.py）。只有這支自己的探針檢查（別的測試借用探針時不加）
NOTES_LIM_PATCH = (
    '      cards: tab ? tab.querySelectorAll(".ne-event").length : 0, notes: tab ? !!tab.querySelector(".ne-notes") : false,',
    '      cards: tab ? tab.querySelectorAll(".ne-event").length : 0, notes: tab ? !!tab.querySelector(".ne-notes") : false,\n'
    '      notesLim: (function () { var n = tab && tab.querySelector(".ne-notes"); return n ? limShown(n) : null; })(),',
)


def news_probe(probe):
    for a, b in NEWS_HISTORY_PATCH + (NOTES_LIM_PATCH,):
        if probe.count(a) != 1:
            raise SystemExit("探針加「過去的時事」與限制收合那段失敗（PROBE 改過了？）")
        probe = probe.replace(a, b)
    return with_lim(probe)


def find_chrome():
    env = os.environ.get("GFD_CHROME")
    if env and os.path.exists(env):
        return env
    for pat in ("~/.cache/ms-playwright/chromium_headless_shell-*/chrome-linux/headless_shell", "~/.cache/ms-playwright/chromium-*/chrome-linux/chrome"):
        hits = sorted(glob.glob(os.path.expanduser(pat)))
        if hits:
            return hits[-1]
    for name in ("chromium", "chromium-browser", "google-chrome", "headless_shell"):
        w = shutil.which(name)
        if w:
            return w
    return None


def inject(html, theme, probe=None):
    probe = (probe or PROBE).replace("__THEME__", theme).replace("__MIN_MAIN__", str(MIN_MAIN)).replace("__MIN_ANY__", str(MIN_ANY))
    m = re.search(r"<head>\s*(<meta charset=\"utf-8\">)?", html)
    if not m:
        raise SystemExit("頁面沒有 <head>，無法注入探針")
    return html[:m.end()] + "\n" + probe + html[m.end():]


def run_chrome(chrome, url, width, profile):
    args = [chrome, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", f"--window-size={width},1400",
            f"--user-data-dir={profile}", "--virtual-time-budget=30000", "--run-all-compositor-stages-before-draw", "--dump-dom", url]
    r = subprocess.run(args, capture_output=True, text=True, timeout=180)
    m = re.search(r'<pre id="__probe">(.*?)</pre>', r.stdout, re.S)
    if not m:
        return None, (r.stderr or "")[-800:]
    import html as H
    return json.loads(H.unescape(m.group(1))), None


def judge(res, want_days=0):
    """want_days：資料裡「過去的時事」應該列出的天數（最新一天以外）；> 0 時要全部列出來，而且點開第一天要畫出時事卡。"""
    fails = []
    if want_days and res.get("days") != want_days:
        fails.append(f"過去的時事列了 {res.get('days')} 天（資料有 {want_days} 天）")
    if want_days and not res.get("opened"):
        fails.append("過去的時事點開一天後沒有畫出時事卡（news_history 沒有載入？）")
    if want_days and res.get("statRows") != 2:
        fails.append(f"成績表應該是即時、回補兩行（現在 {res.get('statRows')} 行）")
    if res["errs"]:
        fails.append(f"JS 錯誤：{res['errs'][:3]}")
    if res["hidden"] is not False:
        fails.append("時事分頁沒有顯示（#news 沒有打開）")
    if not res["notes"] or res["text"] < 200:
        fails.append(f"時事分頁內容沒有畫出來（限制說明 {res['notes']}、文字 {res['text']} 字）")
    if "notesLim" in res and res["notesLim"] is not True:
        fails.append(f"最上面的限制說明（.ne-notes）沒有收在預設關閉、摘要正確的 lim-fold 裡，或點開後看不到（{res['notesLim']}）")
    if res["sw"] > res["cw"] + 1:
        fails.append(f"整頁有橫向捲動（scrollWidth {res['sw']} > {res['cw']}）")
    if res["wide"]:
        fails.append(f"有元素超出視窗右邊：{res['wide']}")
    if res["low"]:
        fails.append(f"對比不足（一般文字 < {MIN_MAIN}、次要文字 < {MIN_ANY}）：{res['low']}")
    return fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT), help="專案根目錄（要有建好的 dashboard.html 與 docs/）")
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    chrome = find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium（設 GFD_CHROME 或安裝 Playwright 的 chromium_headless_shell）")
        return 2
    local, pub = root / "dashboard.html", root / "docs" / "index.html"
    if not local.exists() or not pub.exists():
        print(f"SKIP：{root} 沒有建好的 dashboard.html 或 docs/index.html（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    hist = PROBE == _BASE_PROBE
    probe, want_days = (news_probe(PROBE) if hist else PROBE), 0
    nj = root / "docs" / "data" / "news_events.json"
    if hist and nj.exists():
        N = json.loads(nj.read_text(encoding="utf-8")) or {}
        latest = (N.get("latest") or {}).get("date")
        want_days = sum(1 for d in N.get("days") or [] if d.get("date") != latest)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_webtest_"))
    results = []
    srv = None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src_local, src_pub = local.read_text(encoding="utf-8"), pub.read_text(encoding="utf-8")
        for mode in ("file", "http"):
            for theme in THEMES:
                if mode == "file":
                    page = tmp / f"local_{theme}.html"
                    page.write_text(inject(src_local, theme, probe), encoding="utf-8")
                    url = page.as_uri()
                else:
                    page = site / f"probe_{theme}.html"
                    page.write_text(inject(src_pub, theme, probe), encoding="utf-8")
                    url = f"http://127.0.0.1:{port}/{page.name}"
                for w in WIDTHS:
                    res, err = run_chrome(chrome, url, w, tmp / f"prof_{mode}_{theme}_{w}")
                    name = f"{mode} {w}px {theme}"
                    if res is None:
                        results.append((name, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                    else:
                        f = judge(res, want_days) if hist else judge(res)   # 別的測試換掉的 judge 只收一個參數
                        results.append((name, f))
                        print(("  PASS " if not f else "  FAIL ") + f"{name}：時事卡 {res['cards']}、"
                              + (f"過去 {res.get('days')} 天（回補 {res.get('bf')}、點開畫出 {res.get('opened')} 張）、" if hist else "") + f"表格 {res['tables']}、檢查文字 {res['checked']} 個、"
                              f"最低對比 一般 {res['minMain']:.2f}／全部 {res['minAny']:.2f}、頁寬 {res['sw']}／{res['cw']}、背景亮度 {res['bodyL']:.3f}"
                              + ("" if not f else "  ← " + "；".join(f)))
                        if theme == "dark" and res["bodyL"] > 0.2:
                            results.append((name + " 暗色", ["暗色主題沒有生效（背景太亮）"]))
                        if theme == "light" and res["bodyL"] < 0.5:
                            results.append((name + " 亮色", ["亮色主題沒有生效（背景太暗）"]))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, f in results if f]
    if bad:
        print(f"NEWS TAB WEB TEST FAILED（{len(bad)}／{len(results)}）：{bad}")
        return 1
    print(f"NEWS TAB WEB TEST PASSED（{len(results)} 項：file／http × 390／1280 × 亮／暗）")
    return 0


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


if __name__ == "__main__":
    sys.exit(main())
