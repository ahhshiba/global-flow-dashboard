#!/usr/bin/env python3
"""網頁測試（2026-11-12）：沙盤推演的「事件研究」檢視（#casestudy，web/js/71-casestudy.js）在 file／http、390／1280、亮／暗下
沒有 JS 錯誤、預設打開雷曼、四段研究表都有畫出來、「只看出事的案例…」那句常駐、沒有橫向捲動、對比足夠。
畫完先點清單裡另一個事件（公開版要另外下載那個事件的研究表），等它畫好、把收合的細節全部打開再量。探針沿用 tests/test_news_tab.py。

用法：python3 tests/test_casestudy_tab.py [--root 專案根目錄]（先 python3 gfd.py analyze && build && build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

OPEN = (
    'var sc = document.getElementById("tab-scenario"); var tab = sc && sc.querySelector(".view-root");\n'
    '    if (tab) Array.prototype.forEach.call(tab.querySelectorAll("details"), function (d) { d.open = true; });\n'
    '    var out')
T.PROBE = (T.PROBE.replace('"#news"', '"#casestudy"')
           .replace('var tab = document.getElementById("tab-news");\n    var out', OPEN)
           .replace("hidden: tab ? tab.hidden : null", "hidden: sc ? sc.hidden : null, first: window.__csFirst || null, second: window.__csSecond || null, "
                    "sections: tab ? tab.querySelectorAll('.ces-body > .card').length : 0, hook: Array.isArray(window.CS_EXTRA_SECTIONS)")
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".ces-list tbody tr").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".ces-warn")')
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));',
                    'var tab = document.getElementById("tab-scenario");\n    var ready = tab && !tab.hidden && tab.querySelector(".ces-body > .card");')
           .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
                    "if (ready || Date.now() - t0 > 15000) setTimeout(pickOther, 300); else setTimeout(poll, 100);\n  }\n"
                    "  function title() { var x = document.querySelector('#tab-scenario .ces-body > .card h3'); return x ? x.textContent : null; }\n"
                    "  function pickOther() {\n"
                    "    window.__csFirst = title();\n"
                    "    var btn = Array.prototype.find.call(document.querySelectorAll('#tab-scenario .ces-pick'), function (b) { return b.getAttribute('aria-pressed') !== 'true'; });\n"
                    "    if (!btn) return finish();\n"
                    "    btn.click();\n"
                    "    var t1 = Date.now();\n"
                    "    (function wait() {\n"
                    "      var t = title();\n"
                    "      if ((t && t !== window.__csFirst && document.querySelectorAll('#tab-scenario .ces-body > .card').length >= 5) || Date.now() - t1 > 10000) { window.__csSecond = t; setTimeout(finish, 300); }\n"
                    "      else setTimeout(wait, 100);\n"
                    "    })();\n"
                    "  }"))
assert "tab-news" not in T.PROBE and ".ces-warn" in T.PROBE and "pickOther" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge


def judge(res):
    f = [x.replace("時事分頁", "事件研究").replace("時事", "事件研究") for x in _judge(res)]
    if not res["cards"]:
        f.append("事件清單沒有畫出來（.ces-list 沒有列）")
    if not (res.get("first") or "").startswith("背景：雷曼"):
        f.append(f"預設沒有打開雷曼（第一張是「{res.get('first')}」）")
    if not res.get("second") or res.get("second") == res.get("first"):
        f.append("點清單裡另一個事件後，研究表沒有換（公開版的研究表沒有下載？）")
    if res.get("sections", 0) < 5:
        f.append(f"研究表段落不足（{res.get('sections')} 張卡，應有背景／事前／事件中／事件後／假說）")
    if not res.get("hook"):
        f.append("沒有掛點 window.CS_EXTRA_SECTIONS")
    return f


T.judge = judge


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    a = ap.parse_args()
    sys.argv = [sys.argv[0], "--root", str(pathlib.Path(a.root).resolve())]
    rc = T.main()
    print("（上面「時事卡」數字＝事件清單的列數；判斷另含：預設雷曼、點另一個事件會換、五張卡、掛點存在）")
    return rc


if __name__ == "__main__":
    sys.exit(main())
