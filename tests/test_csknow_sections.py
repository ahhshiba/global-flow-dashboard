#!/usr/bin/env python3
"""網頁測試（2026-11-21）：事件研究分頁的三段知識整理（web/js/72-csknow.js）——雷曼事件的「機制鏈」（scope event）、
「大型機構 20 年策略檔案」與「超額報酬拆解清單」（scope page）——在 file／http、390／1280、亮／暗下沒有 JS 錯誤、
因果鏈 6～9 格、策略檔案連結卡（10 顆打開鈕，2026-11-23 起策略檔案在「機構檔案」分頁）、拆解清單 6 項、限制（橘色 .cs-warn.ck-persist）收在預設關閉的 details.lim-fold 裡、點開看得到（2026-12-05 起；藍色 .cs-info 照舊常駐）、出處等級標示、
沒有橫向捲動、文字對比足夠。打開 #casestudy（預設雷曼），把所有「點開」打開再量。探針沿用 tests/test_news_tab.py。

用法：python3 tests/test_csknow_sections.py [--root 專案根目錄]（先 python3 -m gfd.csknow --build && python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402

OPEN = (
    'var sc = document.getElementById("tab-scenario"); var tab = sc && sc.querySelector(".view-root");\n'
    '    if (tab) limOpenAll(tab);\n'
    '    var q = function (s) { return tab ? tab.querySelectorAll(s).length : 0; };\n'
    # 2026-12-05 擁有者：橘色限制框預設收起 → 每則限制說明要收在預設關閉的 details.lim-fold（摘要＝開頭粗體字）、外面沒有別的收合、點開看得到
    # （改前：!e.closest("details")＝常駐）；不是橘色的 .cs-info（第 0 步比較基準）照舊常駐。變數名沿用 persistInDetails＝不合規則的則數
    '    var persistInDetails = tab ? Array.prototype.filter.call(tab.querySelectorAll(".ck-persist"), function (e) { return e.classList.contains("cs-warn") ? !limShown(e) : (!!e.closest("details") || !e.getClientRects().length); }).length : 0;\n'
    '    var out')
EXTRA = ("hidden: sc ? sc.hidden : null, steps: q('.ck-chain > .ck-step'), insts: q('.ck-go-prof'), moved: q('.ck-moved'), "
         "xr: q('.ck-xi'), mis: q('.ck-mis'), misLim: tab ? Array.prototype.filter.call(tab.querySelectorAll('.ck-mis'), limShown).length : 0, persist: q('.ck-persist'), persistInDetails: persistInDetails, quality: q('.ck-q'), "
         "hyp: q('.ck-hyp li'), chart: q('.ck-chart svg path'), mkt: q('.ck-mkt tbody tr'), "
         "title: (function () { var x = document.querySelector('#tab-scenario .ces-body > .card h3'); return x ? x.textContent : null; })()")
T.PROBE = (T.PROBE.replace('"#news"', '"#casestudy"')
           .replace('var tab = document.getElementById("tab-news");\n    var out', OPEN)
           .replace("hidden: tab ? tab.hidden : null", EXTRA)
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".ck-go-prof").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".ck-persist")')
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));',
                    'var tab = document.getElementById("tab-scenario");\n    var ready = tab && !tab.hidden && tab.querySelector(".ck-chain") && tab.querySelector(".ck-go-prof") && tab.querySelector(".ck-chart svg");'))
T.PROBE = with_lim(T.PROBE)
assert "tab-news" not in T.PROBE and ".ck-chain" in T.PROBE and "persistInDetails" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge


def judge(res):
    f = [x.replace("時事分頁", "事件研究").replace("時事", "事件研究") for x in _judge(res)]
    if not (res.get("title") or "").startswith("背景：雷曼"):
        f.append(f"預設沒有打開雷曼（第一張是「{res.get('title')}」）")
    if not 6 <= res.get("steps", 0) <= 9:
        f.append(f"機制鏈應有 6～9 格（{res.get('steps')}）")
    # 2026-11-23：策略檔案搬到「機構檔案」分頁，這裡只剩一張連結卡＋10 顆「打開」鈕（四格與「看 13F」在 tests/test_profiles_tab.py 測）
    if res.get("moved") != 1 or res.get("insts") != 10:
        f.append(f"策略檔案連結卡 {res.get('moved')} 張、打開鈕 {res.get('insts')} 顆（應 1 張、10 顆）")
    if res.get("xr") != 6:
        f.append(f"超額報酬拆解清單應有 6 項（{res.get('xr')}）")
    if res.get("mis") != 1:
        f.append("沒有「常見誤解」小框")
    # 2026-12-05 第二輪：「常見誤解」是橘色框（.ck-mis），也收進預設關閉的 details.lim-fold（摘要＝框文字前 14 字加「…」，小標太長不當摘要）、點開看得到
    if res.get("mis") and res.get("misLim") != res.get("mis"):
        f.append(f"「常見誤解」小框沒有收在預設關閉、摘要正確的 lim-fold 裡，或點開後看不到（{res.get('misLim')}／{res.get('mis')}）")
    if res.get("persist", 0) < 3 or res.get("persistInDetails"):     # 2026-11-23：策略檔案那一則常駐說明搬到機構檔案分頁（.prof-limits），這裡剩 3 則
        f.append(f"限制說明要收在預設關閉的限制點開處、點開看得到（共 {res.get('persist')} 則、不合的 {res.get('persistInDetails')} 則）")
    if res.get("quality", 0) < 50:
        f.append(f"出處等級標示太少（{res.get('quality')}）")
    if not res.get("hyp"):
        f.append("研究假說沒有另外標示")
    if res.get("chart", 0) < 2 or res.get("mkt", 0) < 5:
        f.append(f"當時的市場訊號：走勢圖 {res.get('chart')} 條、表格 {res.get('mkt')} 列")
    return f


T.judge = judge


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    a = ap.parse_args()
    sys.argv = [sys.argv[0], "--root", str(pathlib.Path(a.root).resolve())]
    rc = T.main()
    print("（上面「時事卡」數字＝機構卡張數；判斷另含：預設雷曼、機制鏈 6～9 格、策略檔案連結卡、拆解清單 6 項、限制收在預設關閉的點開處、出處等級、市場訊號圖表）")
    return rc


if __name__ == "__main__":
    sys.exit(main())
