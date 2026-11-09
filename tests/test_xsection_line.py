#!/usr/bin/env python3
"""網頁測試（2026-11-10，方法升級第三期）：「方法成績」卡最後面的「排名能力」「實盤帳本」兩行（web/js/68x-xsection.js）
在 file／http、390／1280、亮／暗沒有 JS 錯誤、有畫出來、沒有橫向捲動、對比足夠。探針沿用 tests/test_methods_card.py（再換檢查對象）。

用法：python3 tests/test_xsection_line.py [--root 專案根目錄]（先 python3 -m gfd.xsection --history，再 analyze、build、build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面／沒有歷史排名資料（沒有測）。
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_methods_card as MC     # noqa: E402  匯入時已把探針換成沙盤推演頁的方法成績卡
T = MC.T

T.PROBE = T.PROBE.replace('tab.querySelectorAll(".mc-table tbody tr").length', 'tab.querySelectorAll(".xs-lines .xs-line").length')
assert ".xs-line" in T.PROBE, "探針替換失敗（test_methods_card.py 的探針改過了？）"
_judge = T.judge


def judge(res):
    f = [x.replace("方法成績卡沒有畫出來（沒有 .mc-card 或表格沒有列）", "排名能力那兩行沒有畫出來") for x in _judge(res)]
    if res["cards"] and res["cards"] != 2:
        f.append(f"排名能力／實盤帳本應該是 2 行，畫了 {res['cards']} 行")
    return f


T.judge = judge


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    if not (root / "data" / "xsection" / "history.json").exists():
        print("SKIP：沒有 data/xsection/history.json（先 python3 -m gfd.xsection --history）")
        return 2
    sys.argv = [sys.argv[0], "--root", str(root)]
    rc = MC.main()
    print("（上面「時事卡」數字＝排名能力那幾行的行數，應為 2）")
    return rc


if __name__ == "__main__":
    sys.exit(main())
