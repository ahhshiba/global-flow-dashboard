#!/usr/bin/env python3
"""網頁測試（2026-11-12）：事件研究檢視（#casestudy）裡「央行政策與資金流」那一段（web/js/71-policyflow.js）在 file／http、390／1280、亮／暗下
沒有 JS 錯誤、三家央行的小表都畫出來、「這是政策之後發生了什麼，不是政策造成了什麼」（2026-12-05 起收在預設關閉的限制點開處，點開看得到）、沒有橫向捲動、對比足夠；
預設事件改成央行事件 liftoff15（聯準會海嘯後首次升息），研究表最後要有「同一家央行這次之前／之後的變動」；
再切到「之後 12 個月」、把收合的細節全部打開再量。探針沿用 tests/test_news_tab.py。

用法：python3 tests/test_policyflow_section.py [--root 專案根目錄]（先 python3 gfd.py analyze && build && build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402

EVENT = "liftoff15"
OPEN = (
    'var sc = document.getElementById("tab-scenario"); var tab = sc && sc.querySelector(".view-root");\n'
    '    if (tab) limOpenAll(tab);\n'      # 2026-12-05：lim-fold 打開前先記下「原本是關的」
    '    var ev = tab ? Array.prototype.find.call(tab.querySelectorAll(".ces-extra"), function (c) { var x = c.querySelector("h3"); return x && x.textContent.indexOf("同一家央行") >= 0; }) : null;\n'
    '    var out')
T.PROBE = (T.PROBE.replace('"#news"', '"#casestudy"')
           .replace('try { localStorage.clear(); } catch (e) {}', 'try { localStorage.clear(); } catch (e) {}\n  window.cesSel = "%s";' % EVENT)
           .replace('var tab = document.getElementById("tab-news");\n    var out', OPEN)
           .replace("hidden: tab ? tab.hidden : null",
                    "hidden: sc ? sc.hidden : null, banks: tab ? tab.querySelectorAll('.pfw-bank').length : 0, "
                    "warn: !!(tab && tab.querySelector('.pfw-warn') && limShown(tab.querySelector('.pfw-warn')) && tab.querySelector('.pfw-warn').textContent.indexOf('不是政策造成了什麼') >= 0), "   # 2026-12-05：橘色框收在預設關閉的 lim-fold、點開看得到（改前只查文字）
                    "evRows: ev ? ev.querySelectorAll('tbody tr').length : -1, evShown: ev ? ev.style.display !== 'none' : false, "
                    "h12: !!(tab && Array.prototype.some.call(tab.querySelectorAll('.pfw-banks ~ .note, .chips .chip[aria-pressed=\"true\"]'), function (b) { return b.textContent.indexOf('之後 12 個月') >= 0; })), "
                    "listRows: tab ? tab.querySelectorAll('table.pfw-list tbody tr').length : 0, hook: Array.isArray(window.CS_EXTRA_SECTIONS)")
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".pfw-tbl tbody tr").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".ces-warn")')
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));',
                    'var tab = document.getElementById("tab-scenario");\n    var ready = tab && !tab.hidden && tab.querySelector(".pfw-bank") && tab.querySelector(".ces-body > .card");')
           .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
                    "if (ready || Date.now() - t0 > 20000) setTimeout(pick12, 300); else setTimeout(poll, 100);\n  }\n"
                    "  function pick12() {\n"
                    # 2026-12-05：.pfw-warn 包進 details.lim-fold 之後不再和期間籤同層（改前 .pfw-warn ~ .chips）；改從緊接在後的說明段 .pfw-lead 找同一排期間籤
                    "    var btn = Array.prototype.find.call(document.querySelectorAll('#tab-scenario .pfw-lead ~ .chips .chip'), function (b) { return b.textContent === '之後 12 個月'; });\n"
                    "    if (btn) btn.click();\n"
                    "    setTimeout(finish, 400);\n"
                    "  }"))
T.PROBE = with_lim(T.PROBE)
assert "tab-news" not in T.PROBE and "pick12" in T.PROBE and EVENT in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge


def judge(res):
    f = [x.replace("時事分頁", "事件研究").replace("時事", "事件研究") for x in _judge(res)]
    if res.get("banks") != 3:
        f.append(f"央行小表數量 {res.get('banks')}（應有聯準會、歐洲央行、人行 3 張）")
    if not res.get("warn"):
        f.append("「這是政策之後發生了什麼，不是政策造成了什麼」沒有收在預設關閉的限制點開處（點開看得到）")
    if not res["cards"]:
        f.append("央行小表沒有列")
    if not res.get("evShown") or res.get("evRows", 0) < 3:
        f.append(f"{EVENT} 的研究表沒有「同一家央行這次之前／之後的變動」（顯示 {res.get('evShown')}、{res.get('evRows')} 列）")
    if not res.get("h12"):
        f.append("切換「之後 12 個月」沒有生效")
    if res.get("listRows", 0) < 30:
        f.append(f"逐次清單列數太少（{res.get('listRows')}）")
    if not res.get("hook"):
        f.append("沒有掛點 window.CS_EXTRA_SECTIONS")
    return f


T.judge = judge

if __name__ == "__main__":
    sys.exit(T.main())
