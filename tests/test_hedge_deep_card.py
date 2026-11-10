#!/usr/bin/env python3
"""網頁測試（2026-11-10）：避險檢視（#hedge）最上面的「站得住的避險」卡（web/js/66-hedge.js 的 hedgeDeepCard）
在 file／http、390／1280、亮／暗沒有 JS 錯誤、有畫出來（表格有列、可信度那句常駐）、沒有橫向捲動、對比足夠。
卡片裡收合的細節（沒過的配對、怎麼算的）先全部打開再量，展開後也不能撐出橫捲。探針沿用 tests/test_news_tab.py（換分頁與檢查對象）。

用法：python3 tests/test_hedge_deep_card.py [--root 專案根目錄]（先 python3 gfd.py analyze && build && build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

T.PROBE = (T.PROBE.replace('"#news"', '"#hedge"')
           .replace('var tab = document.getElementById("tab-news");\n    var out',
                    'var sc = document.getElementById("tab-scenario"); var tab = sc && sc.querySelector(".hd-card");\n'
                    '    if (tab) Array.prototype.forEach.call(tab.querySelectorAll("details"), function (d) { d.open = true; });\n    var out')
           .replace("hidden: tab ? tab.hidden : null", "hidden: sc ? sc.hidden : null")
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".hd-table tbody tr").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".hd-cred")')
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));',
                    'var tab = document.getElementById("tab-scenario");\n    var ready = tab && !tab.hidden && tab.querySelector(".hd-card");'))
assert "tab-news" not in T.PROBE and ".hd-card" in T.PROBE and ".hd-cred" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge


def judge(res):
    f = [x.replace("時事分頁", "避險檢視").replace("時事", "站得住的避險") for x in _judge(res)]
    if not res["cards"]:
        f.append("站得住的避險卡沒有畫出來（沒有 .hd-card 或表格沒有列）")
    return f


T.judge = judge


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    a = ap.parse_args()
    sys.argv = [sys.argv[0], "--root", str(pathlib.Path(a.root).resolve())]
    rc = T.main()
    print("（上面「時事卡」數字＝站得住的避險卡裡表格的列數，含點開後的觀察名單）")
    return rc


if __name__ == "__main__":
    sys.exit(main())
