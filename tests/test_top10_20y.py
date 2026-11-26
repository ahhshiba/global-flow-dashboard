#!/usr/bin/env python3
"""網頁測試（2026-11-17）：事件研究檢視（#casestudy）最上面的「前 10 大危機段」卡（web/js/71-casestudy.js cesTop10）與
13F 段落最上面的「20 年總表」＋逐年集體加減碼圖（web/js/71-inst13f.js i13Summary／i13Yearly）在 file／http、390／1280、亮／暗下
沒有 JS 錯誤、沒有橫向捲動、對比足夠；前 10 大有 10 列、常駐「排名依 S&P 500 跌幅…」那句；點第 2 名（新冠段）會打開段內主要事件的研究表；
20 年總表 10 列、逐年圖有兩條線。探針沿用 tests/test_news_tab.py（把收合的細節全部打開再量）。

用法：python3 tests/test_top10_20y.py [--root 專案根目錄]（先 python3 gfd.py analyze && build && build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

NOTE = "排名依 S&P 500 跌幅（系統用同一口徑算）；外部金額口徑不一，只當參考。"
OPEN = (
    'var sc = document.getElementById("tab-scenario"); var tab = sc && sc.querySelector(".view-root");\n'
    '    if (tab) Array.prototype.forEach.call(tab.querySelectorAll("details"), function (d) { d.open = true; });\n'
    '    var top = tab ? tab.querySelector(".ces-top10") : null;\n'
    '    var out')
T.PROBE = (T.PROBE.replace('"#news"', '"#casestudy"')
           .replace('var tab = document.getElementById("tab-news");\n    var out', OPEN)
           .replace("hidden: tab ? tab.hidden : null",
                    "hidden: sc ? sc.hidden : null, picked: window.__t10Picked || null, "
                    "topRows: top ? top.querySelectorAll('tbody tr').length : 0, "
                    "note: !!(top && top.querySelector('.ces-top-note') && top.querySelector('.ces-top-note').textContent.indexOf(%r) >= 0), "
                    "sumRows: tab ? tab.querySelectorAll('table.i13-sum tbody tr').length : 0, "
                    "lines: tab ? tab.querySelectorAll('.i13-chart svg path').length : 0" % NOTE)
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".ces-top10 tbody tr, table.i13-sum tbody tr").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".ces-warn")')
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));',
                    'var tab = document.getElementById("tab-scenario");\n    var ready = tab && !tab.hidden && tab.querySelector(".ces-top10") && tab.querySelector(".ces-body > .card") && tab.querySelector("table.i13-sum");')
           .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
                    "if (ready || Date.now() - t0 > 25000) setTimeout(pickSecond, 300); else setTimeout(poll, 100);\n  }\n"
                    "  function title() { var x = document.querySelector('#tab-scenario .ces-body > .card h3'); return x ? x.textContent : null; }\n"
                    "  function pickSecond() {\n"
                    "    var first = title();\n"
                    "    var btn = document.querySelectorAll('#tab-scenario .ces-top10 tbody tr')[1];\n"
                    "    btn = btn && btn.querySelector('.ces-pick');\n"
                    "    if (!btn) return finish();\n"
                    "    btn.click();\n"
                    "    var t1 = Date.now();\n"
                    "    (function wait() {\n"
                    "      var t = title();\n"
                    "      if ((t && t !== first && document.querySelector('#tab-scenario table.i13-sum')) || Date.now() - t1 > 15000) { window.__t10Picked = t; setTimeout(finish, 400); }\n"
                    "      else setTimeout(wait, 100);\n"
                    "    })();\n"
                    "  }"))
assert "tab-news" not in T.PROBE and "pickSecond" in T.PROBE and ".ces-top10" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge


def judge(res):
    f = [x.replace("時事分頁", "事件研究").replace("時事", "事件研究") for x in _judge(res)]
    if res.get("topRows") != 10:
        f.append(f"前 10 大危機段的列數 {res.get('topRows')}（應為 10）")
    if not res.get("note"):
        f.append("前 10 大沒有常駐「排名依 S&P 500 跌幅…」那句")
    if "新冠" not in (res.get("picked") or ""):
        f.append(f"點第 2 名（新冠段）沒有打開段內主要事件的研究表（現在是「{res.get('picked')}」）")
    if res.get("sumRows") != 11:      # 2026-11-26：10 家對沖基金＋波克夏（會議指定的對照）
        f.append(f"13F 20 年總表列數 {res.get('sumRows')}（應為 11 家）")
    if res.get("lines", 0) < 2:
        f.append(f"逐年集體加減碼圖的線不足（{res.get('lines')}）")
    return f


T.judge = judge


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    a = ap.parse_args()
    sys.argv = [sys.argv[0], "--root", str(pathlib.Path(a.root).resolve())]
    rc = T.main()
    print("（上面「時事卡」數字＝前 10 大列數＋20 年總表列數；判斷另含：10 列、常駐那句、點新冠段會換研究表、總表 11 家、圖兩條線）")
    return rc


if __name__ == "__main__":
    sys.exit(main())
