#!/usr/bin/env python3
"""網頁測試（2026-11-17）：「台股」分頁（web/js/22-twmarket.js）在 file／http、390／1280、亮／暗下
沒有 JS 錯誤、四列同步時間軸畫出來（四列＋三排標記）、點一個異常日標記後說明框有內容、異常日表與描述性關係表有列、
「相關不等於因果」常駐、分頁鈕在「股市」後面、1／3／10 年都切得動、沒有橫向捲動、對比足夠。探針沿用 tests/test_news_tab.py。

另外一條不用瀏覽器的檢查（2026-12-07）：這個分頁不畫月彙總（S.months）；月資料只經由後端算好的描述性關係出現，而後端只把「資料到月底」的月份
（complete，見 gfd/twmarket.py 的 month_closed）算進去。以後 22-twmarket.js 要是開始讀 S.months，就一定要看 complete，不然月初會把還沒到月底的上個月當成完整月畫出來。

用法：python3 tests/test_twmarket_tab.py [--root 專案根目錄]（先 python3 gfd.py analyze && build && build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

T.PROBE = (T.PROBE.replace('"#news"', '"#twmarket"')
           .replace('var tab = document.getElementById("tab-news");\n    var out',
                    'var tab = document.getElementById("tab-twmarket");\n'
                    '    var btns = Array.prototype.map.call(document.querySelectorAll(".tabs [role=tab]"), function (b) { return b.dataset.tab; });\n'
                    '    var out')
           .replace("hidden: tab ? tab.hidden : null",
                    "hidden: tab ? tab.hidden : null, rows: tab ? tab.querySelectorAll('.tw-chart .tw-row-name').length : 0, "
                    "lanes: tab ? tab.querySelectorAll('.tw-chart .tw-lane').length : 0, marks: tab ? tab.querySelectorAll('.tw-mark').length : 0, "
                    "info: tab && tab.querySelector('.tw-info') ? tab.querySelector('.tw-info').textContent.length : 0, "
                    "infoMark: !!(tab && tab.querySelector('.tw-info .tw-info-m')), "
                    "anomRows: tab ? tab.querySelectorAll('table.tw-anom tbody tr').length : 0, relRows: tab ? tab.querySelectorAll('table.tw-rel tbody tr').length : 0, "
                    "warn: !!(tab && tab.querySelector('.tw-warn') && tab.querySelector('.tw-warn').textContent.indexOf('相關不等於因果') >= 0), "
                    "order: btns.indexOf('twmarket') === btns.indexOf('equity') + 1, ranges: window.__twRanges || []")
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".tw-chart").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".tw-chart")')
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));',
                    'var tab = document.getElementById("tab-twmarket");\n    var ready = tab && !tab.hidden && (tab.querySelector(".tw-chart") || tab.querySelector(".empty:not(.loading)"));')
           .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
                    "if (ready || Date.now() - t0 > 20000) setTimeout(ranges, 300); else setTimeout(poll, 100);\n  }\n"
                    "  function ranges() {\n"
                    "    var tab = document.getElementById('tab-twmarket'); window.__twRanges = [];\n"
                    "    var chips = tab ? Array.prototype.slice.call(tab.querySelectorAll('.card .tools .chip')) : [];\n"
                    "    chips.forEach(function (c) { c.click(); var s = tab.querySelector('.tw-chart'); window.__twRanges.push(c.textContent + ':' + (s ? s.getAttribute('aria-label') : 'none')); });\n"
                    "    var mk = tab ? Array.prototype.find.call(tab.querySelectorAll('.tw-mark'), function (g) { return (g.getAttribute('aria-label') || '').indexOf('異常日') >= 0; }) "
                    "|| tab.querySelector('.tw-mark') : null;\n"
                    "    if (mk) mk.dispatchEvent(new MouseEvent('click', { bubbles: true }));\n"
                    "    setTimeout(finish, 300);\n"
                    "  }"))
assert "tab-news" not in T.PROBE and "__twRanges" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge


def judge(res):
    f = [x.replace("時事分頁", "台股分頁").replace("時事", "台股").replace("#news", "#twmarket") for x in _judge(res)]
    if res.get("rows") != 4:
        f.append(f"時間軸列數 {res.get('rows')}（應有大盤、外資、新台幣、融資 4 列）")
    if res.get("lanes") != 3:
        f.append(f"標記排數 {res.get('lanes')}（應有事件、時事、異常 3 排）")
    if res.get("marks", 0) < 1:
        f.append("沒有任何事件標記")
    if not res.get("infoMark"):
        f.append("點標記後說明框沒有事件說明")
    if res.get("anomRows", 0) < 1:
        f.append("異常日表沒有列")
    if res.get("relRows", 0) < 6:
        f.append(f"描述性關係表列數 {res.get('relRows')}（應有 4＋2）")
    if not res.get("warn"):
        f.append("沒有常駐「相關不等於因果」")
    if not res.get("order"):
        f.append("「台股」分頁鈕不在「股市」後面")
    rg = res.get("ranges") or []
    if len(rg) != 3 or len(set(rg)) != 3:
        f.append(f"1／3／10 年切換沒有改變時間軸：{rg}")
    return f


T.judge = judge


def months_guard(js=None):
    """22-twmarket.js 讀了月彙總（.months）卻沒有看 .complete → 回傳失敗訊息（註解不算）。"""
    js = js if js is not None else (T.ROOT / "web" / "js" / "22-twmarket.js").read_text(encoding="utf-8")
    code = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    code = "\n".join(re.sub(r"(^|\s)//.*$", "", ln) for ln in code.splitlines())
    if re.search(r"\.months\b", code) and not re.search(r"\.complete\b", code):
        return ["22-twmarket.js 讀了月彙總（.months）但沒有看 .complete：還沒到月底的月份會被當成完整月畫出來（跳過 complete=false 的月份，或標明「未到月底」）"]
    return []


if __name__ == "__main__":
    g = months_guard()
    print(("  FAIL " + "；".join(g)) if g else "  PASS 月彙總：分頁沒有直接畫月彙總，或有看 complete")
    rc = T.main()
    sys.exit(1 if g else rc)
