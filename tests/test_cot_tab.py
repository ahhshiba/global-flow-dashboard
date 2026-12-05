#!/usr/bin/env python3
"""網頁測試（2026-11-21）：「熱錢部位」分頁（web/js/23-cot.js）在 file／http、390／1280、亮／暗下
沒有 JS 錯誤、合成線畫出四條線、事件與危機標記點得開、熱度表／危機段表／檢定表有列、限制與檢定結論收在預設關閉的「先看限制」點開處、點開後看得到（2026-12-05 起，擁有者要求橘色框先收起）、
分頁鈕在分頁列裡（2026-11-28 起常駐、不再緊接「台股」）、z／淨部位與期間切換都會改圖、沒有橫向捲動、對比足夠。
2026-11-26（規格 G）：危機／修正分開（1995 起 16 段：危機 3、修正 13）、表格上方「不是價格漲跌」（2026-12-05 起收在限制點開處）、每格「起點 → 終點」＋標籤、同窗價格、
危機三段並排、2008 段內分期（雷曼／QE1 事件線）、口徑切換（對沖基金 2006 起／大型投機客 1995 起）與重疊期相關、平時走向卡（逐年圖 4 條線＋「看到什麼」、逐年表、6 組環境、輪動表）。
2026-11-25（規格 F）：危機段 10 段都有折線圖（四市場＋S&P 500 副圖、三條直線）、4～6 句常駐敘述、跨危機總結點狀圖、滑過有值、淨部位／z 切換。探針沿用 tests/test_news_tab.py。

用法：python3 tests/test_cot_tab.py [--root 專案根目錄]（先 python3 gfd.py analyze && build && build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402

READY = ('var tab = document.getElementById("tab-cot");\n'
         '    var ready = tab && !tab.hidden && (tab.querySelector(".cot-chart") || tab.querySelector(".empty:not(.loading)"));')
T.PROBE = (T.PROBE.replace('"#news"', '"#cot"')
           .replace('var tab = document.getElementById("tab-news");\n    var out',
                    'var tab = document.getElementById("tab-cot");\n'
                    '    var btns = Array.prototype.map.call(document.querySelectorAll(".tabs [role=tab]"), function (b) { return b.dataset.tab; });\n'
                    '    var lim = tab ? tab.querySelector(".cot-limits") : null;\n'
                    '    var out')
           .replace("hidden: tab ? tab.hidden : null",
                    "hidden: tab ? tab.hidden : null, paths: tab ? tab.querySelectorAll('.cot-chart:not(.cot-year-chart) path').length : 0, "
                    "marks: tab ? tab.querySelectorAll('.cot-mark').length : 0, crisisBands: tab ? tab.querySelectorAll('.cot-chart .cot-crisis').length : 0, "
                    "fed: tab ? tab.querySelectorAll('.cot-chart .cot-fed').length : 0, "
                    "infoMark: !!(tab && tab.querySelector('.tw-info .tw-info-m')), "
                    "heatRows: tab ? tab.querySelectorAll('table.cot-heat tbody tr:not(.cot-grp)').length : 0, "
                    "crisisRows: tab ? tab.querySelectorAll('table.cot-crisis-t tbody tr.cot-cr-main').length : 0, "
                    "testRows: tab ? tab.querySelectorAll('table.cot-test tbody tr').length : 0, "
                    "limits: !!(lim && limShown(lim) && limFold(lim).firstElementChild.textContent === '先看限制' && lim.textContent.indexOf('基差') >= 0 && lim.textContent.indexOf('檢定結論') >= 0), "   # 2026-12-05：收在預設關閉的 lim-fold、點開看得到（改前常駐：!lim.closest('details')）
                    "order: btns.indexOf('cot') >= 0, views: window.__cotViews || [], "
                    "segs: tab ? tab.querySelectorAll('.cot-seg').length : 0, "
                    "segCharts: tab ? Array.prototype.filter.call(tab.querySelectorAll('.cot-seg'), function (s) { return s.querySelector('svg.cot-seg-chart path.cot-seg-spx') && s.querySelectorAll('svg.cot-seg-chart path.cot-seg-line').length >= 3; }).length : 0, "
                    "segVl: tab ? Array.prototype.map.call(tab.querySelectorAll('.cot-seg'), function (s) { return s.querySelectorAll('.cot-vl').length + '/' + s.querySelectorAll('.cot-vlab').length; }) : [], "
                    "segStory: tab ? Array.prototype.map.call(tab.querySelectorAll('.cot-seg'), function (s) { var li = s.querySelectorAll('ol.cot-story > li'); return li.length + (li.length && li[li.length - 1].textContent.indexOf('不代表因果') >= 0 ? 'c' : ''); }) : [], "
                    "storyHidden: tab ? Array.prototype.some.call(tab.querySelectorAll('ol.cot-story'), function (o) { return !!o.closest('details') || !o.getClientRects().length; }) : true, "
                    "sumDots: tab ? tab.querySelectorAll('.cot-sum-chart .cot-dot').length : 0, "
                    "sumText: tab ? Array.prototype.filter.call(tab.querySelectorAll('.cot-cr-sum li'), function (l) { return !l.closest('details') && l.getClientRects().length; }).length : 0, "
                    "sumSample: !!(tab && tab.querySelector('.cot-cr-sum') && tab.querySelector('.cot-cr-sum').textContent.indexOf('樣本只有') >= 0), "
                    "hover: window.__cotHover || '', crViews: window.__cotCrViews || [], basisViews: window.__cotBasis || [], "
                    "tableNote: !!(tab && Array.prototype.some.call(tab.querySelectorAll('.ces-warn'), function (e) { return e.textContent.indexOf('不是價格漲跌') >= 0 && limShown(e); })), "   # 2026-12-05：同上
                    "crGroups: tab ? Array.prototype.map.call(tab.querySelectorAll('table.cot-crisis-t'), function (t) { return t.querySelectorAll('tbody tr.cot-cr-main').length; }) : [], "
                    "abCells: tab ? Array.prototype.filter.call(tab.querySelectorAll('table.cot-crisis-t td .cot-ab'), function (e) { return e.textContent.indexOf('→') > 0 && e.nextElementSibling && /空單回補|多單減碼|加碼做多|加碼放空|由淨空轉淨多|由淨多轉淨空|幾乎不變/.test(e.nextElementSibling.textContent); }).length : 0, "
                    "pxLines: tab ? Array.prototype.filter.call(tab.querySelectorAll('table.cot-crisis-t tr.cot-cr-text'), function (r) { return r.textContent.indexOf('同一窗的價格') >= 0 && r.textContent.indexOf('黃金') >= 0; }).length : 0, "
                    "cmpCols: tab && tab.querySelector('table.cot-cmp') ? tab.querySelectorAll('table.cot-cmp thead th').length : 0, "
                    "cmpText: !!(tab && Array.prototype.some.call(tab.querySelectorAll('.cot-cr-sum'), function (e) { return e.textContent.indexOf('只能逐段看') >= 0; })), "
                    "sumSample2: !!(tab && Array.prototype.some.call(tab.querySelectorAll('.cot-cr-sum'), function (e) { return e.textContent.indexOf('樣本只有') >= 0; })), "
                    "lehman: tab ? Array.prototype.filter.call(tab.querySelectorAll('.cot-seg'), function (s) { return s.getAttribute('aria-label') === '2008 金融海嘯'; }).map(function (s) { "
                    "  return s.querySelectorAll('table.cot-phase tbody tr').length + '|' + s.querySelectorAll('.cot-vl-ev').length + '|' + (s.querySelector('.cot-marks') ? s.querySelector('.cot-marks').textContent : ''); }).join('') : '', "
                    "yearPaths: tab ? tab.querySelectorAll('svg.cot-year-chart path').length : 0, "
                    "yearRows: tab ? tab.querySelectorAll('table.cot-years tbody tr').length : 0, "
                    "groupRows: tab ? tab.querySelectorAll('table.cot-groups tbody tr').length : 0, "
                    "rotRows: tab ? tab.querySelectorAll('table.cot-rot tbody tr').length : 0, "
                    "seen: tab ? Array.prototype.filter.call(tab.querySelectorAll('.cot-seen'), function (e) { return !e.closest('details') && e.getClientRects().length; }).length : 0, "
                    "normalFirst: (function () { var c = tab ? Array.prototype.map.call(tab.querySelectorAll('.card'), function (x) { var t = x.querySelector('h2,h3'); return t ? t.textContent : ''; }) : []; "
                    "  var a = c.findIndex(function (t) { return t.indexOf('平時走向') >= 0; }), b = c.findIndex(function (t) { return t.indexOf('危機與修正') >= 0; }); return a >= 0 && b > a; })(), "
                    "overlap: !!(tab && tab.textContent.indexOf('兩個口徑在重疊期') >= 0)")
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".cot-chart").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".cot-limits")')
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));', READY)
           .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
                    "if (ready || Date.now() - t0 > 20000) setTimeout(views, 300); else setTimeout(poll, 100);\n  }\n"
                    "  function views() {\n"
                    "    var tab = document.getElementById('tab-cot'); window.__cotViews = [];\n"
                    "    var chips = tab ? Array.prototype.slice.call(tab.querySelectorAll('.card .chips[aria-label=\"顯示\"] .chip')) : [];\n"
                    "    chips.forEach(function (c) { c.click(); var s = tab.querySelector('.cot-chart'); window.__cotViews.push(c.textContent + ':' + (s ? s.getAttribute('aria-label') : 'none')); });\n"
                    "    if (chips.length) { chips[0].click(); var all = chips.filter(function (c) { return c.textContent === '全期'; })[0]; if (all) all.click(); }\n"
                    "    window.__cotBasis = [];\n"
                    "    var bc = tab ? Array.prototype.slice.call(tab.querySelectorAll('.card .chips[aria-label=\"口徑\"] .chip')) : [];\n"
                    "    bc.slice().reverse().concat(bc).forEach(function (c) { c.click(); var s = tab.querySelector('.cot-chart'); window.__cotBasis.push(c.textContent + ':' + (s ? s.getAttribute('aria-label') : 'none')); });\n"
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
T.PROBE = with_lim(T.PROBE)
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
        f.append("限制（含基差交易）與檢定結論沒有收在預設關閉的「先看限制」點開處，或點開後看不到")
    if not res.get("order"):
        f.append("找不到「熱錢部位」分頁鈕（常駐或在「更多」裡都算；2026-11-28 分頁列收斂後它不再緊接「台股」）")
    if res.get("segs") != 16 or res.get("segCharts") != 16:
        f.append(f"危機／修正段折線圖 {res.get('segCharts')}／{res.get('segs')} 段（1995 起應 16 段都有四條部位線＋S&P 500 副圖）")
    if any(not (x.split("/")[0] == x.split("/")[1] and int(x.split("/")[0]) >= 3) for x in res.get("segVl") or []) or not res.get("segVl"):
        f.append(f"危機段圖的三條直線（段前 4 週、段開始、低點）與標籤不齊：{res.get('segVl')}")
    st = res.get("segStory") or []
    if not st or any(not (x.endswith("c") and 4 <= int(x[:-1]) <= 6) for x in st):
        f.append(f"危機段敘述應每段 4～6 句、最後一句常駐「不代表因果」：{st}")
    if res.get("storyHidden"):
        f.append("危機段敘述被收進點開或看不到（要常駐）")
    if res.get("sumDots", 0) < 30 or res.get("sumText", 0) < 3 or not res.get("sumSample2"):
        f.append(f"跨危機總結：點 {res.get('sumDots')} 個、常駐文字 {res.get('sumText')} 句、寫明樣本數 {res.get('sumSample')}")
    hv = res.get("hover") or ""
    if not ("外匯" in hv and "商品" in hv and "S&P 500" in hv and re.search(r"[+−±-]\d", hv)):
        f.append(f"危機段圖滑過沒有顯示四市場與 S&P 500 的數值：{hv[:80]!r}")
    cv = res.get("crViews") or []
    if len(cv) != 4 or len(set(x.split(":", 2)[2] for x in cv)) != 2 or any(x.split(":")[1] != "16" for x in cv):
        f.append(f"危機段圖「淨部位／3 年 z」切換沒有改圖：{cv}")
    if not res.get("tableNote"):
        f.append("危機表上方「不是價格漲跌」那一句沒有收在預設關閉的限制點開處，或點開後看不到")
    if res.get("crGroups") != [3, 13]:
        f.append(f"危機／修正兩張表的段數 {res.get('crGroups')}（應 3 與 13）")
    if res.get("abCells", 0) < 16 * 4 - 4:
        f.append(f"危機表「起點 → 終點」＋標籤的格子只有 {res.get('abCells')} 格")
    if res.get("pxLines") != 16:
        f.append(f"同一窗的價格行 {res.get('pxLines')}／16")
    if res.get("cmpCols") != 4 or not res.get("cmpText"):
        f.append(f"危機三段並排表欄數 {res.get('cmpCols')}（應 1＋3）、「只能逐段看」{res.get('cmpText')}")
    lh = res.get("lehman") or ""
    if not (lh.startswith("5|") and int(lh.split("|")[1]) >= 2 and "雷曼" in lh and "QE1" in lh):
        f.append(f"2008 段內分期／事件線不齊：{lh[:120]!r}")
    if res.get("yearPaths") != 4 or res.get("yearRows", 0) < 30 or res.get("groupRows") != 6 or res.get("rotRows", 0) < 30:
        f.append(f"平時走向：逐年圖 {res.get('yearPaths')} 條、逐年表 {res.get('yearRows')} 列、環境 {res.get('groupRows')} 組、輪動 {res.get('rotRows')} 列")
    if res.get("seen", 0) < 3 or not res.get("normalFirst") or not res.get("overlap"):
        f.append(f"「看到什麼」常駐 {res.get('seen')} 處、平時走向在危機卡之前 {res.get('normalFirst')}、口徑相關句 {res.get('overlap')}")
    bv = res.get("basisViews") or []
    if len(bv) != 4 or not ("大型投機客" in bv[0].split(":", 1)[1] and "1995" in bv[0] and "對沖基金" in bv[1].split(":", 1)[1] and "2006-06" in bv[1]):
        f.append(f"口徑切換沒有改圖：{bv}")
    v = res.get("views") or []
    if len(v) != 5 or len(set(x.split(":", 1)[1] for x in v)) < 4:     # z、淨部位、全期（和上一個相同）、10 年、5 年 → 4 種圖
        f.append(f"z／淨部位與期間切換沒有改變圖：{v}")
    return f


T.judge = judge

if __name__ == "__main__":
    sys.exit(T.main())
