#!/usr/bin/env python3
"""網頁測試（2026-11-21）：「熱錢部位」分頁（web/js/23-cot.js）在 file／http、390／1280、亮／暗下
沒有 JS 錯誤、熱度表／危機段表／檢定表有列、限制與檢定結論收在預設關閉的「先看限制」點開處、點開後看得到（2026-12-05 起，擁有者要求橘色框先收起）、
分頁鈕在分頁列裡（2026-11-28 起常駐、不再緊接「台股」）、沒有橫向捲動、對比足夠。
2026-12-06（規格 Y）：「四大市場熱錢合成線」改成看得懂的版本——綜整（四條線一張圖，可只看一個市場）／分開（四張小圖）兩種看法、十字線同步、
灰色直帶與編號、事件開關、聯準會色帶、白話切換鈕、「這張圖怎麼讀」。探針與逐點比對在 tests/cot_chart_js.py（期望值全部由 docs/data/cot.json 算），
另外把第一次跑完的 localStorage 種回去重新載入兩次（記得看法、縱軸、只看哪個市場、事件開關）。
2026-12-06（規格 W）：縱軸預設「金額（億美元）」、兩軸寫上名稱、金額模式的債券線＝美債期貨（聯邦基金另計）…（細目見 tests/cot_chart_js.py 檔頭）。
多一次重新載入：只種舊鍵 gfd:cot:mode（要被忽略，看到的仍是金額）；http 模式另開一份「拿掉金額鍵」的副本（docs/data/cot.json 去掉 usd、weekly.usd、long.weekly.usd、now[].usd）
載入兩次（空的 localStorage、存過 yaxis＝usd）：沒有「金額」那顆鈕、退回 z、不報錯。
2026-12-07（小瑕疵收尾）：圖上的字不壓線（全部狀態掃一遍）、債券線在這張卡用較深的綠、聯邦基金括號不斷行、手機合約表直排、標的熱度表多「金額」欄、
手機縱軸鈕「金額（億美元）」…（細目見 tests/cot_chart_js.py 檔頭）。
2026-12-07（規格 HS1「高中生看得懂」）：預設看法改四張小圖（新鍵 gfd:cot:look；舊鍵 gfd:cot:view／gfd:cot:mode 被忽略）、問句標題、每張小圖一句結論、
0 線上下塗賭漲／賭跌色、聯準會色帶預設關（新鍵 gfd:cot:fed）、縱軸／口徑／事件／升降息收進預設關閉的「進階」；其他卡的長表、限制、統計細節收進
details.plain-adv（這裡的限制框檢查允許外層是它）。共用元件與原則 2／3／4 的檢查在 tests/test_plain_cot.py。
2026-12-07（第二輪）：沒有畫「0＝…」的圖，0 線旁不可以有放得下、不壓線的空白（全部狀態掃一遍時另外沿 0 線找一遍；每一格印出畫了幾張／沒畫幾張）；
標的熱度「看數字」的摘要寫出「金額」（沒有金額鍵的副本不寫）。
2026-11-26（規格 G）：危機／修正分開（1995 起 16 段：危機 3、修正 13）、表格上方「不是價格漲跌」（2026-12-05 起收在限制點開處）、每格「起點 → 終點」＋標籤、同窗價格、
危機三段並排、2008 段內分期（雷曼／QE1 事件線）、口徑切換（對沖基金 2006 起／大型投機客 1995 起）與重疊期相關、平時走向卡（逐年圖 4 條線＋「看到什麼」、逐年表、6 組環境、輪動表）。
2026-11-25（規格 F）：危機段 10 段都有折線圖（四市場＋S&P 500 副圖、三條直線）、4～6 句常駐敘述、跨危機總結點狀圖、滑過有值、淨部位／z 切換。探針沿用 tests/test_news_tab.py。

用法：python3 tests/test_cot_tab.py [--root 專案根目錄] [--only file-390-light,…]（先 python3 gfd.py analyze && build && build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import functools
import http.server
import json
import pathlib
import re
import shutil
import sys
import tempfile
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402
from limfold_js import with_lim     # noqa: E402
import cot_chart_js as CY     # noqa: E402

READY = ('var tab = document.getElementById("tab-cot");\n'
         '    var ready = tab && !tab.hidden && (tab.querySelector(".cot-chart") || tab.querySelector(".empty:not(.loading)"));')
T.PROBE = (T.PROBE.replace('"#news"', '"#cot"')
           .replace('var tab = document.getElementById("tab-news");\n    var out',
                    'var tab = document.getElementById("tab-cot");\n'
                    '    var btns = Array.prototype.map.call(document.querySelectorAll(".tabs [role=tab]"), function (b) { return b.dataset.tab; });\n'
                    '    var lim = tab ? tab.querySelector(".cot-limits") : null;\n'
                    '    var out')
           .replace("hidden: tab ? tab.hidden : null",
                    "hidden: tab ? tab.hidden : null, cotY: window.__cotY || null, "
                    "heatRows: tab ? tab.querySelectorAll('table.cot-heat tbody tr:not(.cot-grp)').length : 0, "
                    "crisisRows: tab ? tab.querySelectorAll('table.cot-crisis-t tbody tr.cot-cr-main').length : 0, "
                    "testRows: tab ? tab.querySelectorAll('table.cot-test tbody tr').length : 0, "
                    "limits: !!(lim && limShown(lim) && limFold(lim).firstElementChild.textContent === '先看限制' && lim.textContent.indexOf('基差') >= 0 && lim.textContent.indexOf('檢定結論') >= 0), "   # 2026-12-05：收在預設關閉的 lim-fold、點開看得到（改前常駐：!lim.closest('details')）
                    "order: btns.indexOf('cot') >= 0, "
                    "segs: tab ? tab.querySelectorAll('.cot-seg').length : 0, "
                    "segCharts: tab ? Array.prototype.filter.call(tab.querySelectorAll('.cot-seg'), function (s) { return s.querySelector('svg.cot-seg-chart path.cot-seg-spx') && s.querySelectorAll('svg.cot-seg-chart path.cot-seg-line').length >= 3; }).length : 0, "
                    "segVl: tab ? Array.prototype.map.call(tab.querySelectorAll('.cot-seg'), function (s) { return s.querySelectorAll('.cot-vl').length + '/' + s.querySelectorAll('.cot-vlab').length; }) : [], "
                    "segStory: tab ? Array.prototype.map.call(tab.querySelectorAll('.cot-seg'), function (s) { var li = s.querySelectorAll('ol.cot-story > li'); return li.length + (li.length && li[li.length - 1].textContent.indexOf('不代表因果') >= 0 ? 'c' : ''); }) : [], "
                    "storyHidden: tab ? Array.prototype.some.call(tab.querySelectorAll('ol.cot-story'), function (o) { return !!o.closest('details:not(.plain-adv)') || !o.getClientRects().length; }) : true, "   # 2026-12-07 規格 HS1：收在「進階」（details.plain-adv），views() 已打開；改前 closest('details')
                    "sumDots: tab ? tab.querySelectorAll('.cot-sum-chart .cot-dot').length : 0, "
                    "sumText: tab ? Array.prototype.filter.call(tab.querySelectorAll('.cot-cr-sum li'), function (l) { return !l.closest('details:not(.plain-adv)') && l.getClientRects().length; }).length : 0, "
                    "sumSample: !!(tab && tab.querySelector('.cot-cr-sum') && tab.querySelector('.cot-cr-sum').textContent.indexOf('樣本只有') >= 0), "
                    "hover: window.__cotHover || '', crViews: window.__cotCrViews || [], "
                    "tableNote: !!(tab && Array.prototype.some.call(tab.querySelectorAll('.ces-warn'), function (e) { return e.textContent.indexOf('不是價格漲跌') >= 0 && limShownIn(e, '.plain-adv'); })), "   # 2026-12-05：同上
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
                    "seen: tab ? Array.prototype.filter.call(tab.querySelectorAll('.cot-seen'), function (e) { return !e.closest('details:not(.plain-adv)') && e.getClientRects().length; }).length : 0, "
                    "advClosed0: window.__advClosed0 || [], advNow: tab ? tab.querySelectorAll('details.plain-adv').length : 0, "
                    "normalFirst: (function () { var c = tab ? Array.prototype.map.call(tab.querySelectorAll('.card'), function (x) { var t = x.querySelector('h2,h3'); return t ? t.textContent : ''; }) : []; "
                    "  var a = c.findIndex(function (t) { return /^\\d{4} 年以來，大戶通常站哪一邊/.test(t); }), b = c.findIndex(function (t) { return t.indexOf('股市大跌的時候') >= 0; }); return a >= 0 && b > a; })(), "
                    "overlap: !!(tab && tab.textContent.indexOf('兩個口徑在重疊期') >= 0)")
           .replace('tab.querySelectorAll(".ne-event").length', 'tab.querySelectorAll(".cot-chart").length')
           .replace('!!tab.querySelector(".ne-notes")', '!!tab.querySelector(".cot-limits")')
           .replace('var tab = document.getElementById("tab-news");\n    var ready = tab && !tab.hidden && (tab.querySelector(".ne-event") || tab.querySelector(".ne-notes") || tab.querySelector(".empty:not(.loading)"));', READY)
           .replace("if (ready || Date.now() - t0 > 15000) setTimeout(finish, 300); else setTimeout(poll, 100);\n  }",
                    "if (ready || Date.now() - t0 > 20000) setTimeout(cotY, 300); else setTimeout(poll, 100);\n  }\n"
                    + CY.COT_Y +
                    "  function views() {\n"
                    "    var tab = document.getElementById('tab-cot');\n"
                    "    if (tab) Array.prototype.forEach.call(tab.querySelectorAll('details.plain-adv'), function (d) { d.open = true; });\n"   # 規格 HS1：進階預設關（cotY 開頭記在 __advClosed0），打開後照舊查裡面的內容
                    "    window.__cotCrViews = [];\n"
                    "    var crc = tab ? Array.prototype.slice.call(tab.querySelectorAll('.cot-cr-chips .chip')) : [];\n"
                    "    crc.slice().reverse().concat(crc).forEach(function (c) { c.click(); var s = tab.querySelectorAll('.cot-seg-chart'); window.__cotCrViews.push(c.textContent + ':' + s.length + ':' + (s.length ? s[s.length - 1].getAttribute('aria-label') : 'none')); });\n"
                    "    var hit = tab ? tab.querySelector('.cot-seg-chart .hit') : null;\n"
                    "    if (hit) { var b = hit.getBoundingClientRect(); hit.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: b.left + b.width * 0.5, clientY: b.top + 20 }));\n"
                    "      var tip = document.getElementById('tip'); window.__cotHover = tip && !tip.hidden ? tip.textContent : ''; hit.dispatchEvent(new PointerEvent('pointerleave')); }\n"
                    "    setTimeout(finish, 300);\n"
                    "  }"))
T.PROBE = with_lim(T.PROBE)
assert "tab-news" not in T.PROBE and "__cotCrViews" in T.PROBE and "function cotY()" in T.PROBE, "探針替換失敗（test_news_tab.py 的探針改過了？）"
_judge = T.judge


def judge(res):
    f = [x.replace("時事分頁", "熱錢部位分頁").replace("時事", "熱錢部位").replace("#news", "#cot") for x in _judge(res)]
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
        f.append("危機段敘述看不到（規格 HS1 起收在危機卡的「進階」裡，點開要看得到；不能再多包一層點開）")
    ac = res.get("advClosed0") or []
    if len(ac) < 6 or any(o for _, o in ac) or any(len(t) < 8 or not t.startswith("進階：") for t, _ in ac):
        f.append(f"「進階」點開處應每張卡都有（≥ 6 個）、預設全部關著、摘要是「進階：…」的完整句子：{ac}")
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
    # 2026-12-06：合成線卡的「兩個口徑不是同一群人」那段收進「這張圖怎麼讀」（cot_chart_js.check_all 查），常駐的「看到什麼」剩平時走向卡的 2 處
    if res.get("seen", 0) != 2 or not res.get("normalFirst") or not res.get("overlap"):
        f.append(f"「看到什麼」{res.get('seen')} 處（應 2，規格 HS1 起在平時走向卡的進階裡）、平時走向在危機卡之前 {res.get('normalFirst')}、口徑相關句 {res.get('overlap')}")
    return f


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT), help="專案根目錄（要有建好的 dashboard.html 與 docs/）")
    ap.add_argument("--only", default="", help="只跑其中幾格（除錯用，逗號分隔），例：file-390-light,http-1280-dark；不給＝8 格全跑")
    a = ap.parse_args()
    only = {x.strip() for x in a.only.split(",") if x.strip()}
    root = pathlib.Path(a.root).resolve()
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium（設 GFD_CHROME 或安裝 Playwright 的 chromium_headless_shell）")
        return 2
    local, pub, cj = root / "dashboard.html", root / "docs" / "index.html", root / "docs" / "data" / "cot.json"
    if not (local.exists() and pub.exists() and cj.exists()):
        print(f"SKIP：{root} 沒有建好的 dashboard.html／docs/（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    S = json.loads(cj.read_text(encoding="utf-8"))
    mkprobe = lambda persist: T.PROBE.replace("__COT_CFG__", json.dumps(CY.config(S, persist), ensure_ascii=False))     # noqa: E731
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_cottest_"))
    results, srv, srv2 = [], None, None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src = {"file": local.read_text(encoding="utf-8"), "http": pub.read_text(encoding="utf-8")}
        # 拿掉金額鍵的副本（另一個埠）：其他檔案用連結指回 site，只有 data/cot.json 換成沒有金額的
        S2 = CY.strip_usd(S)
        site2 = tmp / "site_nousd"
        (site2 / "data").mkdir(parents=True)
        for x in site.iterdir():
            if x.name != "data":
                (site2 / x.name).symlink_to(x, target_is_directory=x.is_dir())
        for x in (site / "data").iterdir():
            if x.name != "cot.json":
                (site2 / "data" / x.name).symlink_to(x)
        (site2 / "data" / "cot.json").write_text(json.dumps(S2, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        srv2 = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(site2)))
        threading.Thread(target=srv2.serve_forever, daemon=True).start()
        port2 = srv2.server_address[1]

        def load(mode, theme, w, tag, probe):
            if mode == "file":
                page = tmp / f"local_{tag}.html"
                url = page.as_uri()
            elif mode == "nousd":
                page = site2 / f"probe_{tag}.html"
                url = f"http://127.0.0.1:{port2}/{page.name}"
                mode = "http"
            else:
                page = site / f"probe_{tag}.html"
                url = f"http://127.0.0.1:{port}/{page.name}"
            page.write_text(T.inject(src[mode], theme, probe), encoding="utf-8")
            return T.run_chrome(chrome, url, w, tmp / f"prof_{tag}_{w}")

        for mode in ("file", "http"):
            for theme in T.THEMES:
                for w in T.WIDTHS:
                    name = f"{mode} {w}px {theme}"
                    if only and f"{mode}-{w}-{theme}" not in only:
                        continue
                    res, err = load(mode, theme, w, f"{mode}_{theme}", mkprobe(False))
                    if res is None:
                        results.append((name, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                        print(f"  FAIL {name}：沒有探針結果")
                        continue
                    f = judge(res) + CY.check_all(res, S, w, theme)
                    R = res.get("cotY") or {}
                    seeded = lambda seed: mkprobe(True).replace("try { localStorage.clear(); } catch (e) {}",     # noqa: E731
                                                                "try { localStorage.clear(); var SEED = %s; for (var sk in SEED) localStorage.setItem(sk, SEED[sk]); } catch (e) {}" % json.dumps(seed))
                    assert "var SEED" in seeded({}), "探針裡找不到 localStorage.clear()（test_news_tab.py 改過了？）"
                    # 重新載入：把這一次跑完的 localStorage（最後：綜整・金額・只看債券・事件開；中途：分開・占比）原樣種回去；
                    # 第三次只種舊鍵 gfd:cot:mode＝占比（擁有者的瀏覽器存過）：要被忽略，看到的是預設的金額
                    for tag2, label, seed in (("a", "重載 綜整＋金額＋債券", (R.get("fin") or {}).get("store")), ("b", "重載 分開＋占比", R.get("storeSplit")),
                                              ("c", "重載 只有舊鍵 cot:mode＝占比、cot:view＝綜整（都要被忽略）", {"gfd:cot:mode": '"pos"', "gfd:cot:view": '"all"'})):
                        if not seed:
                            f.append(f"{label}：第一次沒有留下 localStorage，無法驗證")
                            continue
                        r2, err2 = load(mode, theme, w, f"{mode}_{theme}_{tag2}", seeded(seed))
                        f += [f"{label}：瀏覽器沒有回傳探針結果 {err2 or ''}"] if r2 is None else (CY.check_persist(r2, S, w, seed, theme) + [f"{label}：JS 錯誤 {r2['errs'][:2]}" for _ in [0] if r2["errs"]])
                    # 資料沒有金額鍵的副本（只有 http 模式能換資料檔）：空的 localStorage、以及存過「金額」的瀏覽器
                    n_no = 0
                    if mode == "http":
                        for tag2, label, seed in (("n0", "沒有金額鍵的資料", {}), ("n1", "沒有金額鍵的資料（瀏覽器存過 yaxis＝usd）", {"gfd:cot:yaxis": '"usd"'})):
                            r3, err3 = load("nousd", theme, w, f"nousd_{theme}_{tag2}", seeded(seed))
                            f += [f"{label}：瀏覽器沒有回傳探針結果 {err3 or ''}"] if r3 is None else CY.check_nousd(r3, S2, w, label, theme)
                            n_no += 1
                    results.append((name, f))
                    n_snap = sum(1 for v in R.values() if isinstance(v, dict) and "svgs" in v) + len(R.get("solo") or {})
                    sw = R.get("sweep") or {}
                    print(("  PASS " if not f else "  FAIL ") + f"{name}：合成線快照 {n_snap} 張＋重載 3 次" + (f"＋沒有金額鍵的副本 {n_no} 次" if n_no else "")
                          + f"、全部狀態 {sw.get('n')} 張圖「0＝…」畫在圖上 {sw.get('zeros')} 張／沒畫 {sw.get('znone')} 張（其中 0 線旁其實放得下的 {len(sw.get('zmiss') or [])} 張）"
                          + f"、表格 {res['tables']}、檢查文字 {res['checked']} 個、"
                          f"最低對比 一般 {res['minMain']:.2f}／全部 {res['minAny']:.2f}、頁寬 {res['sw']}／{res['cw']}、背景亮度 {res['bodyL']:.3f}"
                          + ("" if not f else f"  ← （{len(f)} 項）" + "；".join(f[:8])))
                    if theme == "dark" and res["bodyL"] > 0.2:
                        results.append((name + " 暗色", ["暗色主題沒有生效（背景太亮）"]))
                    if theme == "light" and res["bodyL"] < 0.5:
                        results.append((name + " 亮色", ["亮色主題沒有生效（背景太暗）"]))
    finally:
        for x in (srv, srv2):
            if x:
                x.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, f in results if f]
    if bad:
        print(f"COT TAB WEB TEST FAILED（{len(bad)}／{len(results)}）：{bad}")
        return 1
    if only:
        print(f"COT TAB WEB TEST PASSED（只跑了 {len(results)} 格：{sorted(only)}；完整是 8 格）")
        return 0 if results else 2
    print(f"COT TAB WEB TEST PASSED（{len(results)} 項：file／http × 390／1280 × 亮／暗，每項另重新載入 3 次；http 另跑沒有金額鍵的副本 2 次）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
