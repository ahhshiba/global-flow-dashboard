#!/usr/bin/env python3
"""網頁測試（2026-11-10，方法升級第五期）：沙盤推演頁的「可能範圍」卡（web/js/65r-range.js 的 rangeCard）在 file／http、390／1280、亮／暗
沒有 JS 錯誤、卡片有畫出來（每個資產一行）、點開後的細節也畫得出來、沒有橫向捲動、文字對比足夠；方法成績卡有「可能範圍」那一列。
做法和 tests/test_methods_card.py 相同（同一個探針，只換分頁與檢查範圍；量之前先打開前三行）。

用法：python3 tests/test_range_card.py [--root 專案根目錄]
  先要 settings/scenario.toml 的 [range].method ≠ "off"，再 python3 gfd.py analyze && build && build --public。
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面／頁面沒有可能範圍資料（沒有測）。
"""
import argparse
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

T.PROBE = (T.PROBE.replace('"#news"', '"#scenario"')
           .replace('var tab = document.getElementById("tab-news");\n    var out',
                    'var sc = document.getElementById("tab-scenario"); var tab = sc && sc.querySelector(".rg-card");\n    var out')
           .replace("hidden: tab ? tab.hidden : null", "hidden: sc ? sc.hidden : null, mcRange: sc ? !!sc.querySelector(\".mc-range-row\") : false, "
                    "details: tab ? tab.querySelectorAll(\".rg-detail\").length : 0")
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".rg-row").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".rg-span")')
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));',
                    'var tab = document.getElementById("tab-scenario");\n    var ready = tab && !tab.hidden && tab.querySelector(".rg-card");')
           .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300);",
                    "if (ready || Date.now() - t0 > 15000) { var rr = tab ? tab.querySelectorAll(\".rg-row\") : []; for (var k = 0; k < Math.min(3, rr.length); k++) rr[k].open = true; setTimeout(finish, 600); }"))
assert "tab-news" not in T.PROBE and ".rg-card" in T.PROBE and "rr[k].open" in T.PROBE and "mcRange" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge
N_ROWS = [0]


def judge(res):
    f = [x.replace("時事分頁", "沙盤推演頁").replace("時事", "可能範圍") for x in _judge(dict(res, text=max(res["text"], 200)))]
    if res["cards"] != N_ROWS[0]:
        f.append(f"可能範圍卡的行數 {res['cards']}，應該是 {N_ROWS[0]}（目前期間的資產數）")
    if res["details"] < min(3, N_ROWS[0]):
        f.append(f"點開後的細節只畫出 {res['details']} 個")
    if not res["mcRange"]:
        f.append("方法成績卡沒有「可能範圍」那一列（.mc-range-row）")
    return f


T.judge = judge


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    sj = root / "docs" / "data" / "scenario.json"
    if not sj.exists():
        print(f"SKIP：{sj} 不存在（先 python3 gfd.py build --public）")
        return 2
    S = json.loads(sj.read_text(encoding="utf-8"))
    R = (S.get("sc_ledger") or {}).get("range")
    if not R or not R.get("rows"):
        print("SKIP：頁面沒有可能範圍資料（[range].method＝off）")
        return 2
    h0 = S["horizons"][0]                               # 探針清掉 localStorage → 期間＝預設 3（和 65-scenario.js 的 store.get("scH", 3) 相同）
    hz = 3 if 3 in S["horizons"] else h0
    N_ROWS[0] = sum(r["h"] == hz for r in R["rows"])
    if not re.search(r"mc-range-row", (root / "web" / "js" / "68-reliability.js").read_text(encoding="utf-8")):
        print("FAIL：68-reliability.js 沒有 mc-range-row")
        return 1
    sys.argv = [sys.argv[0], "--root", str(root)]
    rc = T.main()
    print(f"（可能範圍卡應有 {N_ROWS[0]} 行（{hz} 個月）；上面「時事卡」數字＝卡片行數；方法 {R['method']}、分級 {'顯示' if R['risk_shown'] else '不顯示'}）")
    return rc


if __name__ == "__main__":
    sys.exit(main())
