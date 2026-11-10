#!/usr/bin/env python3
"""網頁測試（2026-11-10）：沙盤推演頁的「方法成績」卡（web/js/68-reliability.js 的 methodsCard）在 file／http、390／1280、亮／暗
沒有 JS 錯誤、卡片有畫出來（表格列數＝方法數）、沒有橫向捲動、文字對比足夠。做法和 tests/test_news_tab.py 相同（同一個探針，只換分頁與檢查範圍）。

用法：python3 tests/test_methods_card.py [--root 專案根目錄]
  先要有 data/replay/methods_card.json（python3 -m gfd.replay --compare … --card），再 python3 gfd.py analyze && build && build --public。
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面／頁面沒有方法成績資料（沒有測）。
"""
import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

T.PROBE = (T.PROBE.replace('"#news"', '"#scenario"')
           .replace('var tab = document.getElementById("tab-news");\n    var out',
                    'var sc = document.getElementById("tab-scenario"); var tab = sc && sc.querySelector(".mc-card");\n    var out')
           .replace("hidden: tab ? tab.hidden : null", "hidden: sc ? sc.hidden : null")
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".mc-table tbody tr").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".mc-tag")')
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));',
                    'var tab = document.getElementById("tab-scenario");\n    var ready = tab && !tab.hidden && tab.querySelector(".mc-card");'))
assert "tab-news" not in T.PROBE and ".mc-card" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge


def judge(res):
    f = [x.replace("時事分頁", "沙盤推演頁").replace("時事", "方法成績") for x in _judge(dict(res, text=max(res["text"], 200)))]
    if not res["cards"]:
        f.append("方法成績卡沒有畫出來（沒有 .mc-card 或表格沒有列）")
    return f


T.judge = judge


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    card = root / "data" / "replay" / "methods_card.json"
    if not card.exists():
        print(f"SKIP：{card} 不存在（先跑 python3 -m gfd.replay --compare base,normal,garch,both --card）")
        return 2
    cj = json.loads(card.read_text(encoding="utf-8"))
    n = len(cj["rows"])
    if (cj.get("indep") or {}).get("text"):         # 第二期（2026-11-10）：「四面其實約等於 N 個獨立意見」那一行也要畫出來
        T.PROBE = T.PROBE.replace('!!tab.querySelector(".mc-tag")', '(!!tab.querySelector(".mc-tag") && !!tab.querySelector(".mc-indep"))')
        assert ".mc-indep" in T.PROBE, "探針替換失敗"
    if (cj.get("shrink") or {}).get("text"):        # 第四期（2026-11-10）：「往歷史頻率收縮」那一行也要畫出來
        T.PROBE = T.PROBE.replace('!!tab.querySelector(".mc-tag")', '(!!tab.querySelector(".mc-tag") && !!tab.querySelector(".mc-shrink"))', 1)
        assert ".mc-shrink" in T.PROBE, "探針替換失敗"
    sys.argv = [sys.argv[0], "--root", str(root)]
    rc = T.main()
    print(f"（方法成績卡應有 {n} 列；上面「時事卡」數字＝卡片表格列數）")
    return rc


if __name__ == "__main__":
    sys.exit(main())
