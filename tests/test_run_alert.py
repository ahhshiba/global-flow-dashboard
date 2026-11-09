#!/usr/bin/env python3
"""網頁測試（2026-11-09）：頁首「資料過期／部分步驟失敗」提醒（web/js/90-boot.js gfdRunAlert）。file 模式（本機單檔 dashboard.html）。

把頁面內嵌的 built_at（頁面產出時間）改成舊的／新的、run_status 改成有失敗步驟，用無頭 Chromium 打開，檢查：
  舊的（3 天前、31 小時前）→ 提醒出現且文字正確；新的 → 不出現；有失敗步驟 → 出現「部分步驟失敗」
  390／1280 寬 × 亮／暗色：沒有 JS 錯誤、沒有橫向捲動、提醒文字對比 ≥ 4.5、暗色背景真的是暗的
瀏覽器尋找、--dump-dom 探針的做法與 tests/test_news_tab.py 相同（共用它的 find_chrome、run_chrome）。

用法：python3 tests/test_run_alert.py [--root 專案根目錄]   # 先 python3 gfd.py build
結束碼：0 全部通過、1 有失敗、2 沒有瀏覽器或沒有建好的頁面（沒有測）。
"""
import argparse
import datetime as dt
import json
import pathlib
import re
import shutil
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as NT  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
TPE = dt.timezone(dt.timedelta(hours=8))

PROBE = r"""<script>
(function () {
  var errs = [];
  window.addEventListener("error", function (e) { errs.push("error: " + (e.message || e.type)); }, true);
  var ce = console.error;
  console.error = function () { errs.push("console.error: " + Array.prototype.map.call(arguments, String).join(" ")); return ce.apply(console, arguments); };
  document.documentElement.setAttribute("data-theme", "__THEME__");
  try { localStorage.clear(); } catch (e) {}
  document.addEventListener("DOMContentLoaded", function () { document.documentElement.classList.remove("gfd-locked"); });
  function lum(c) {
    var m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    var p = m[1].split(",").map(function (x) { return parseFloat(x); });
    var f = function (v) { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return { L: 0.2126 * f(p[0]) + 0.7152 * f(p[1]) + 0.0722 * f(p[2]), a: p.length > 3 ? p[3] : 1 };
  }
  function bgOf(el) {
    for (var e = el; e; e = e.parentElement) { var l = lum(getComputedStyle(e).backgroundColor); if (l && l.a > 0.5) return l.L; }
    return 1;
  }
  window.addEventListener("load", function () { setTimeout(function () {
    var el = document.getElementById("run-alert"), out = { errs: errs, exists: !!el, hidden: el ? el.hidden : null,
      text: el ? el.textContent : "", w: window.innerWidth, sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
      cw: document.documentElement.clientWidth, bodyL: lum(getComputedStyle(document.body).backgroundColor).L, minRatio: 99, right: 0 };
    if (el && !el.hidden) {
      var ps = el.querySelectorAll("p");
      for (var i = 0; i < ps.length; i++) {
        var a = lum(getComputedStyle(ps[i]).color).L, b = bgOf(ps[i]);
        out.minRatio = Math.min(out.minRatio, (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05));
      }
      out.right = el.getBoundingClientRect().right; out.height = el.getBoundingClientRect().height;
    }
    var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
  }, 400); });
})();
</script>
"""


def tamper(html, built_at, run_status=None):
    m = re.search(r'(<script id="gfd-data" type="application/json">)(.*?)(</script>)', html, re.S)
    if not m:
        raise SystemExit("頁面沒有 gfd-data 區塊")
    data = json.loads(m.group(2).replace("<\\/", "</"))
    data["built_at"] = built_at
    data["run_status"] = run_status
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return html[:m.start(2)] + text + html[m.end(2):]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    chrome = NT.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium（設 GFD_CHROME）")
        return 2
    page = root / "dashboard.html"
    if not page.exists():
        print(f"SKIP：{page} 不存在（先 python3 gfd.py build）")
        return 2
    src = page.read_text(encoding="utf-8")
    now = dt.datetime.now(TPE)
    iso = lambda t: t.isoformat(timespec="seconds")  # noqa: E731
    old3 = now - dt.timedelta(days=3, hours=2)
    cases = [  # (名稱, built_at, run_status, 期望出現, 期望文字片段, 寬度, 主題)
        *[("3 天前", iso(old3), None, True, [f"資料最後更新 {old3.strftime('%m-%d %H:%M')}", "已 3 天沒有更新"], w, th)
          for w in NT.WIDTHS for th in NT.THEMES],
        *[("剛產出", iso(now), None, False, [], w, th) for w in NT.WIDTHS for th in NT.THEMES],
        ("31 小時前", iso(now - dt.timedelta(hours=31)), None, True, ["已超過一天沒有更新"], 1280, "light"),
        ("29 小時前", iso(now - dt.timedelta(hours=29)), None, False, [], 1280, "light"),
        *[("部分步驟失敗", iso(now), dict(failed=["analyze", "news"], at=iso(now)), True,
           ["部分步驟失敗：重算分析、時事分析", "沿用上一次的結果"], w, th) for w in NT.WIDTHS for th in NT.THEMES],
        ("過期＋部分失敗", iso(old3), dict(failed=["daily"], at=iso(old3)), True, ["已 3 天沒有更新", "匯入鉅亨每日"], 390, "dark"),
    ]
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_alert_"))
    fails = []
    try:
        for i, (name, built, rs, want, frags, w, th) in enumerate(cases):
            html = tamper(src, built, rs)
            pm = re.search(r"<head>\s*(<meta charset=\"utf-8\">)?", html)
            f = tmp / f"p{i}.html"
            f.write_text(html[:pm.end()] + "\n" + PROBE.replace("__THEME__", th) + html[pm.end():], encoding="utf-8")
            res, err = NT.run_chrome(chrome, f.as_uri(), w, tmp / f"prof{i}")
            label = f"{name} {w}px {th}"
            bad = []
            if res is None:
                bad.append("瀏覽器沒有回傳探針結果：" + (err or ""))
            else:
                if res["errs"]:
                    bad.append(f"JS 錯誤 {res['errs'][:3]}")
                if not res["exists"]:
                    bad.append("頁面沒有 #run-alert")
                elif (res["hidden"] is False) != want:
                    bad.append(f"提醒{'應該出現卻沒有' if want else '不該出現卻出現'}（文字「{res['text']}」）")
                for fr in frags:
                    if fr not in res["text"]:
                        bad.append(f"缺文字「{fr}」（實際「{res['text']}」）")
                if res["sw"] > res["cw"] + 1:
                    bad.append(f"橫向捲動 {res['sw']}>{res['cw']}")
                if want and res["right"] > res["w"] + 1:
                    bad.append(f"提醒超出視窗右邊 {res['right']}")
                if want and res["minRatio"] < 4.5:
                    bad.append(f"提醒文字對比 {res['minRatio']:.2f} < 4.5")
                if th == "dark" and res["bodyL"] > 0.2:
                    bad.append("暗色沒有生效")
                if th == "light" and res["bodyL"] < 0.5:
                    bad.append("亮色沒有生效")
            print(("  PASS " if not bad else "  FAIL ") + label + (f"：「{res['text']}」對比 {res['minRatio']:.2f}" if res and want else "")
                  + ("" if not bad else "  ← " + "；".join(bad)))
            if bad:
                fails.append(label)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if fails:
        print(f"RUN ALERT WEB TEST FAILED（{len(fails)}／{len(cases)}）：{fails}")
        return 1
    print(f"RUN ALERT WEB TEST PASSED（{len(cases)} 項：過期／新／部分失敗 × 390／1280 × 亮／暗）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
