#!/usr/bin/env python3
"""網頁測試（2026-11-21）：「熱錢部位」分頁（web/js/23-cot.js）在 file／http、390／1280、亮／暗下
沒有 JS 錯誤、合成線畫出四條線、事件與危機標記點得開、熱度表／危機段表／檢定表有列、常駐限制與檢定結論看得到（不在點開裡）、
分頁鈕在「台股」後面、z／淨部位與期間切換都會改圖、沒有橫向捲動、對比足夠。
2026-11-25（規格 F）：危機段 10 段都有折線圖（四市場＋S&P 500 副圖、三條直線）、4～6 句常駐敘述、跨危機總結點狀圖、滑過有值、淨部位／z 切換。探針沿用 tests/test_news_tab.py。

用法：python3 tests/test_cot_tab.py [--root 專案根目錄]（先 python3 gfd.py analyze && build && build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

READY = ('var tab = document.getElementById("tab-cot");\n'
         '    var ready = tab && !tab.hidden && (tab.querySelector(".cot-chart") || tab.querySelector(".empty:not(.loading)"));')
T.PROBE = (T.PROBE.replace('"#news"', '"#cot"')
           .replace('var tab = document.getElementById("tab-news");\n    var out',
                    'var tab = document.getElementById("tab-cot");\n'
                    '    var btns = Array.prototype.map.call(document.querySelectorAll(".tabs [role=tab]"), function (b) { return b.dataset.tab; });\n'
                    '    var lim = tab ? tab.querySelector(".cot-limits") : null;\n'
                    '    var out')
           .replace("hidden: tab ? tab.hidden : null",
                    "hidden: tab ? tab.hidden : null, paths: tab ? tab.querySelectorAll('.cot-chart path').length : 0, "
                    "marks: tab ? tab.querySelectorAll('.cot-mark').length : 0, crisisBands: tab ? tab.querySelectorAll('.cot-chart .cot-crisis').length : 0, "
                    "fed: tab ? tab.querySelectorAll('.cot-chart .cot-fed').length : 0, "
                    "infoMark: !!(tab && tab.querySelector('.tw-info .tw-info-m')), "
                    "heatRows: tab ? tab.querySelectorAll('table.cot-heat tbody tr:not(.cot-grp)').length : 0, "
                    "crisisRows: tab ? tab.querySelectorAll('table.cot-crisis-t tbody tr.cot-cr-main').length : 0, "
                    "testRows: tab ? tab.querySelectorAll('table.cot-test tbody tr').length : 0, "
                    "limits: !!(lim && !lim.closest('details') && lim.textContent.indexOf('基差') >= 0 && lim.textContent.indexOf('檢定結論') >= 0 && lim.getClientRects().length), "
                    "order: btns.indexOf('cot') === btns.indexOf('twmarket') + 1, views: window.__cotViews || [], "
                    "segs: tab ? tab.querySelectorAll('.cot-seg').length : 0, "
                    "segCharts: tab ? Array.prototype.filter.call(tab.querySelectorAll('.cot-seg'), function (s) { return s.querySelector('svg.cot-seg-chart path.cot-seg-spx') && s.querySelectorAll('svg.cot-seg-chart path.cot-seg-line').length >= 3; }).length : 0, "
                    "segVl: tab ? Array.prototype.map.call(tab.querySelectorAll('.cot-seg'), function (s) { return s.querySelectorAll('.cot-vl').length + '/' + s.querySelectorAll('.cot-vlab').length; }) : [], "
                    "segStory: tab ? Array.prototype.map.call(tab.querySelectorAll('.cot-seg'), function (s) { var li = s.querySelectorAll('ol.cot-story > li'); return li.length + (li.length && li[li.length - 1].textContent.indexOf('不代表因果') >= 0 ? 'c' : ''); }) : [], "
                    "storyHidden: tab ? Array.prototype.some.call(tab.querySelectorAll('ol.cot-story'), function (o) { return !!o.closest('details') || !o.getClientRects().length; }) : true, "
                    "sumDots: tab ? tab.querySelectorAll('.cot-sum-chart .cot-dot').length : 0, "
                    "sumText: tab ? Array.prototype.filter.call(tab.querySelectorAll('.cot-cr-sum li'), function (l) { return !l.closest('details') && l.getClientRects().length; }).length : 0, "
                    "sumSample: !!(tab && tab.querySelector('.cot-cr-sum') && tab.querySelector('.cot-cr-sum').textContent.indexOf('樣本只有') >= 0), "
                    "hover: window.__cotHover || '', crViews: window.__cotCrViews || []")
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".cot-chart").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".cot-limits")')
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));', READY)
           .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
                    "if (ready || Date.now() - t0 > 20000) setTimeout(views, 300); else setTimeout(poll, 100);\n  }\n"
                    "  function views() {\n"
                    "    var tab = document.getElementById('tab-cot'); window.__cotViews = [];\n"
                    "    var chips = tab ? Array.prototype.slice.call(tab.querySelectorAll('.card .chips:not(.cot-cr-chips) .chip')) : [];\n"
                    "    chips.forEach(function (c) { c.click(); var s = tab.querySelector('.cot-chart'); window.__cotViews.push(c.textContent + ':' + (s ? s.getAttribute('aria-label') : 'none')); });\n"
                    "    if (chips.length) { chips[0].click(); var all = chips.filter(function (c) { return c.textContent === '全期'; })[0]; if (all) all.click(); }\n"
                    "    var mk = tab ? tab.querySelector('.cot-mark') : null;\n"
                    "    if (mk) mk.dispatchEvent(new MouseEvent('click', { bubbles: true }));\n"
                    "    window.__cotCrViews = [];\n"
                    "    var crc = tab ? Array.prototype.slice.call(tab.querySelectorAll('.cot-cr-chips .chip')) : [];\n"
                    "    crc.slice().reverse().concat(crc).forEach(function (c) { c.click(); var s = tab.querySelectorAll('.cot-seg-chart'); window.__cotCrViews.push(c.textContent + ':' + s.length + ':' + (s.length ? s[s.length - 1].getAttribute('aria-label') : 'none')); });\n"
                    "    var hit = tab ? tab.querySelector('.cot-seg-chart .hit') : null;\n"
                    "    if (hit) { var b = hit.getBoundingClientRect(); hit.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: b.left + b.width * 0.5, clientY: b.top + 20 }));\n"
                    "      var tip = document.getElementById('tip'); window.__cotHover = tip && !tip.hidden ? tip.textContent : ''; hit.dispatchEvent(new PointerEvent('pointerleave')); }\n"
                    "    setTimeout(finish, 300);\n"
                    "  }"))
assert "tab-news" not in T.PROBE and "__cotViews" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge


def judge(res):
    f = [x.replace("時事分頁", "熱錢部位分頁").replace("時事", "熱錢部位").replace("#news", "#cot") for x in _judge(res)]
    if res.get("paths") != 4:
        f.append(f"合成線 {res.get('paths')} 條（應有外匯、債券、股票、商品 4 條）")
    if res.get("marks", 0) < 5:
        f.append(f"事件／危機標記只有 {res.get('marks')} 個")
    if res.get("crisisBands", 0) < 1 or res.get("fed", 0) < 1:
        f.append(f"危機段底色 {res.get('crisisBands')}、聯準會循環色帶 {res.get('fed')}（都應該有）")
    if not res.get("infoMark"):
        f.append("點標記後說明框沒有內容")
    if res.get("heatRows", 0) < 20:
        f.append(f"熱度表只有 {res.get('heatRows')} 列")
    if res.get("crisisRows", 0) < 5:
        f.append(f"危機段表只有 {res.get('crisisRows')} 列")
    if res.get("testRows", 0) < 20:
        f.append(f"檢定表只有 {res.get('testRows')} 列")
    if not res.get("limits"):
        f.append("常駐限制（含基差交易）與檢定結論沒有直接看得到")
    if not res.get("order"):
        f.append("「熱錢部位」分頁鈕不在「台股」後面")
    if res.get("segs") != 10 or res.get("segCharts") != 10:
        f.append(f"危機段折線圖 {res.get('segCharts')}／{res.get('segs')} 段（應 10 段都有四條部位線＋S&P 500 副圖）")
    if any(x != "3/3" for x in res.get("segVl") or []) or not res.get("segVl"):
        f.append(f"危機段圖的三條直線（段前 4 週、段開始、低點）與標籤不齊：{res.get('segVl')}")
    st = res.get("segStory") or []
    if not st or any(not (x.endswith("c") and 4 <= int(x[:-1]) <= 6) for x in st):
        f.append(f"危機段敘述應每段 4～6 句、最後一句常駐「不代表因果」：{st}")
    if res.get("storyHidden"):
        f.append("危機段敘述被收進點開或看不到（要常駐）")
    if res.get("sumDots", 0) < 30 or res.get("sumText", 0) < 3 or not res.get("sumSample"):
        f.append(f"跨危機總結：點 {res.get('sumDots')} 個、常駐文字 {res.get('sumText')} 句、寫明樣本數 {res.get('sumSample')}")
    hv = res.get("hover") or ""
    if not ("外匯" in hv and "商品" in hv and "S&P 500" in hv and re.search(r"[+−±-]\d", hv)):
        f.append(f"危機段圖滑過沒有顯示四市場與 S&P 500 的數值：{hv[:80]!r}")
    cv = res.get("crViews") or []
    if len(cv) != 4 or len(set(x.split(":", 2)[2] for x in cv)) != 2 or any(x.split(":")[1] != "10" for x in cv):
        f.append(f"危機段圖「淨部位／3 年 z」切換沒有改圖：{cv}")
    v = res.get("views") or []
    if len(v) != 5 or len(set(x.split(":", 1)[1] for x in v)) < 4:     # z、淨部位、全期（和上一個相同）、10 年、5 年 → 4 種圖
        f.append(f"z／淨部位與期間切換沒有改變圖：{v}")
    return f


T.judge = judge

if __name__ == "__main__":
    sys.exit(T.main())
