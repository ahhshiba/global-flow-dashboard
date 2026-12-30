#!/usr/bin/env python3
"""網頁測試（2026-12-10，擁有者「都要加時間在橫軸」）：全站每一張「橫軸是時間」的圖，橫軸都要有看得懂的時間標籤。
在 file／http 兩種模式、390／1280 寬、亮／暗色下，逐一打開每個分頁（沙盤推演的七個檢視、機構檔案的幾家機構），
把分頁裡所有 <details> 都點開（收合、進階的圖也算），對每張時間軸圖檢查：
  1. 有 ≥ 2 個時間標籤（SVG <text class="xtime">；年份 2024、月份 2024-03、季別 2025Q2、日期 03-15、97/08、
     或事件前後的相對時間 −8／+4 季／第 5 天／2 週／1 個月），而且看得見；
  2. 標籤的中心在圖的橫向範圍內（圖裡線、框的左右邊界，左右各放寬 2px），由左到右時間遞增；
  3. 標籤彼此不重疊，也不壓到圖上別的字（刻度、直帶名稱、空白說明…）與事件編號圓圈（[role=button] 裡的圖形）；
  4. 標籤沒有被 SVG 的 viewBox 裁掉（字框整個在 SVG 的畫面框內）；
  5. 小倍數：時間軸（①③ 每張小圖）、熱錢部位（四張小圖）每張 SVG 各自有標籤；台股四列時間軸每一列下面都有標籤；
  6. 涵蓋：每個分頁上預期的時間軸圖（下面 PAGES 的選擇器）至少有那麼多張，而且每一張都要過 1～4——渲染程式拿掉標籤會被抓到；
     另外分頁上任何帶 text.xtime 的 SVG 也一律要過 1～4。
不是時間軸的圖（長條排名、值對值的散佈圖、啞鈴圖、領先落後的 k 軸、殖利率曲線的天期軸）不在範圍內；表格與數字磚裡 20～26px 高、
清單見 PAGES 下面的註解。數字磚、表格、鉅亨每日報價列的迷你走勢（svg.spark-t）2026-12-10 起也算，頭尾各要有時間。
只用標準庫＋一個無頭 Chromium；沿用 tests/test_news_tab.py 的找瀏覽器與探針注入方式。

用法：python3 tests/test_xaxis_time.py [--root 專案根目錄] [--only 分頁,分頁] [--jobs N]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面（沒有測）。
"""
import argparse
import concurrent.futures as cf
import functools
import html as H
import http.server
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

ROOT = T.ROOT


def _ongoing_ep():
    """進行中那一段（排在最後、谷底就是最後一個月）的代碼會跟著每日資料變（2026-12 從 ep2026-11 變成 ep2026-12），從 site.json 讀。"""
    try:
        eps = json.loads((ROOT / "data" / "longview" / "site.json").read_text(encoding="utf-8"))["events"]["episodes"]
        return max(eps, key=lambda e: e["trough_date"])["id"]
    except Exception:   # noqa: BLE001
        return "ep2026-12"

# 每頁：(名稱, 網址 hash, 事先寫進 localStorage 的設定, [(選擇器, 至少幾張, 額外條件)][, ②½ 要選的那一段])
# 額外條件 rows＝這張 SVG 裡至少要有幾排不同高度的標籤（一張 SVG 裡疊好幾列的小倍數）
LC = "svg.line-chart"
PAGES = [
    ("overview", "overview", {}, [(LC, 1, {}), ("svg.spark-t", 4, {})]),
    ("long", "long", {}, [("svg.lng-svg", 8, {}), ("svg.lng-zm-svg", 11, {})]),     # 2026-12-10：②½ 一段展開的 11 張小圖（預設第 1 名，每個標的都有資料）
    # 2026-12-12：②½ 換別段再量一次（驗收抓到 2018、1997 的橫軸頭尾標籤被往內移後蓋住鄰居）；第 5 欄＝載入後在 ②½ 選單選這一段
    ("long:2018", "long", {}, [("svg.lng-zm-svg", 11, {})], "ep2018-12"),
    ("long:1997", "long", {}, [("svg.lng-zm-svg", 10, {})], "ep1997-11"),      # 外資 2004-04 才有月資料，這段沒有圖
    ("long:2000", "long", {}, [("svg.lng-zm-svg", 10, {})], "ep2002-10"),
    ("long:2026", "long", {}, [("svg.lng-zm-svg", 11, {})], _ongoing_ep()),      # 進行中：谷底就是最後一個月（代碼從 site.json 讀）
    ("long:1990", "long", {}, [("svg.lng-zm-svg", 10, {})], "ep1990-09"),      # 高點在月份軸第一個月
    ("cot", "cot", {}, [("svg.cot-mp", 4, {}), ("svg.cot-year-chart", 1, {}), ("svg.cot-seg-chart", 16, {}), ("svg.hf-chart", 12, {})]),
    ("profiles", "profiles", {}, [("svg.five-svg", 4, {}), ("svg.prof-lines", 2, {}), ("svg.prof-mini", 5, {})]),
    ("profiles:bridgewater", "profiles", {"prof:inst": "bridgewater"}, [("svg.five-svg", 4, {}), ("svg.prof-lines", 1, {}), ("svg.np-chart", 1, {})]),
    ("profiles:aqr", "profiles", {"prof:inst": "aqr"}, [("svg.five-svg", 4, {}), ("svg.np-chart", 1, {}), ("svg.sh-chart", 1, {})]),
    ("profiles:man", "profiles", {"prof:inst": "man"}, [("svg.five-svg", 4, {}), ("svg.np-chart", 1, {}), ("svg.sh-chart", 1, {})]),
    ("infer", "infer", {}, [("svg.inf-chart", 1, {}), ('[data-viz="5a"] svg.it-chart', 1, {}), ('[data-viz="5c"] svg.ivz-svg', 3, {}),
                            ('[data-viz="3a"] svg.ivz-svg', 5, {}), ("svg.ivz-spark", 13, {})]),
    ("scenario", "scenario", {}, [(LC, 1, {})]),
    ("hedge", "hedge", {}, []),
    ("ledger", "ledger", {}, []),
    ("cascade", "cascade", {}, [('svg[aria-label="事件後傳導時間軸"]', 1, {}), (LC, 1, {})]),
    ("casestudy", "casestudy", {}, [(".ces-chart " + LC, 1, {}), (".i13-chart svg", 1, {}), (".ck-chart svg", 1, {})]),
    ("chains", "chains", {}, [('svg[aria-label="事件後各月平均變動"]', 1, {})]),
    ("playbook", "playbook", {}, []),
    ("news", "news", {}, []),
    ("glossary", "glossary", {}, []),
    ("fx", "fx", {}, [(LC, 8, {}), ("svg.spark-t", 2, {})]),
    ("bond", "bond", {}, [(LC, 7, {}), ("svg.spark-t", 2, {})]),
    ("equity", "equity", {}, [(LC, 4, {}), ("svg.spark-t", 4, {})]),
    ("twmarket", "twmarket", {}, [("svg.tw-chart", 1, {"rows": 4})]),
    ("commodity", "commodity", {}, [(LC, 13, {}), ("svg.spark-t", 2, {})]),
    ("flow", "flow", {}, [(LC, 3, {}), ("svg.spark-t", 2, {})]),
    ("vol", "vol", {}, [(LC, 2, {})]),
    ("daily", "daily", {}, [(".qrow svg.spark-t", 30, {"w": 1280})]),     # 窄螢幕（≤ 某寬）報價列本來就不畫走勢
]
# 不在範圍內（不是時間軸）：
#   vzRowsChart（19v-viz.js，總覽／VIX／債市／台股／時事／事件研究的分組長條）、scvChart（49v-viz.js，沙盤推演與預測帳本的長條）、
#   lagChart（10-core.js）與 itBars 的 k 軸（29-infer-tests.js）、28v-infer-viz.js 的 2b 領先落後小圖（橫軸是落後期數 k）、
#   殖利率曲線形狀（20-markets.js，橫軸是天期）、cvzPanels／cvzTestChart（23v-viz.js：熱圖、分組長條、p 值排名）、cotCrSumChart（點狀圖）、
#   28v-infer-viz.js 的 0／1a／1b／1c／2a／2c／3b／4a 百分位軌道／5a 平均 IC／5b（值對值或分組）、24v-viz.js 的啞鈴圖、
#   （迷你走勢 sparkline() 原本列在這裡；2026-12-10 擁有者決定也要標時間，改列進上面各頁的 svg.spark-t）

TIME_RE = (r"^(?:(?:1[89]|20)\d{2}(?:年|\*|Q[1-4]|[-/.](?:0?[1-9]|1[0-2])(?:[-/.]\d{1,2})?)?"
           r"|\d{2}/(?:0[1-9]|1[0-2])|(?:0[1-9]|1[0-2])-\d{2}"
           r"|[−+-]?\d{1,3}(?:\s*(?:季|週|年|天|日|個月|個交易日))?|第\s*\d+\s*天|\d+\s*(?:週|個月)|\d+\s*交易日前)$")

PROBE = r"""<script>
(function () {
  var CFG = __CFG__;
  var errs = window.__errs = [];
  window.addEventListener("error", function (e) { errs.push("error: " + (e.message || e.type) + " @" + (e.filename || "") + ":" + (e.lineno || "")); }, true);
  window.addEventListener("unhandledrejection", function (e) { errs.push("rejection: " + ((e.reason && e.reason.message) || e.reason)); });
  document.documentElement.setAttribute("data-theme", "__THEME__");
  try { localStorage.clear(); for (var k in CFG.pre) localStorage.setItem("gfd:" + k, JSON.stringify(CFG.pre[k])); } catch (e) {}
  try { history.replaceState(null, "", "#" + CFG.hash); } catch (e) { location.hash = "#" + CFG.hash; }
  document.addEventListener("DOMContentLoaded", function () { document.documentElement.classList.remove("gfd-locked"); });
  var RE = new RegExp(CFG.re);
  function tab() { return document.querySelector(".tab:not([hidden])"); }
  function stable(cb) {
    var last = -1, same = 0, t0 = Date.now();
    (function loop() {
      var t = tab(), n = t ? t.querySelectorAll("svg").length * 7 + t.querySelectorAll("text.xtime").length + t.textContent.length : -1;
      var busy = !t || t.querySelector(".loading");
      if (n === last && !busy) same++; else same = 0;
      last = n;
      if (same >= 8 || Date.now() - t0 > 25000) cb(); else setTimeout(loop, 150);
    })();
  }
  function vis(el) {
    if (!el.getClientRects().length) return false;
    for (var e = el; e && e.nodeType === 1; e = e.parentElement) {
      var cs = getComputedStyle(e);
      if (cs.display === "none" || cs.visibility === "hidden" || cs.opacity === "0") return false;
      if (e.getAttribute && e.getAttribute("visibility") === "hidden") return false;
    }
    return true;
  }
  function box(el) { var r = el.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; }
  function measure(s, idx) {
    var sr = s.getBoundingClientRect(), o = [sr.left, sr.top];
    var rel = function (b) { return [b[0] - o[0], b[1] - o[1], b[2] - o[0], b[3] - o[1]].map(function (v) { return Math.round(v * 10) / 10; }); };
    var labs = [], others = [], badges = [], lo = Infinity, hi = -Infinity;
    Array.prototype.forEach.call(s.querySelectorAll("text"), function (t) {
      if (!vis(t) || !t.textContent.trim()) return;
      var b = rel(box(t));
      if (t.classList.contains("xtime")) labs.push({ t: t.textContent.trim(), b: b });
      else others.push({ t: t.textContent.trim().slice(0, 24), b: b });
    });
    Array.prototype.forEach.call(s.querySelectorAll("[role=button] circle, [role=button] rect, [role=button] path"), function (g) {
      if (!vis(g)) return;
      var b = rel(box(g)); if (b[2] - b[0] > 0.5 && b[3] - b[1] > 0.5) badges.push(b);
    });
    Array.prototype.forEach.call(s.querySelectorAll("line, path, rect, polyline, circle"), function (g) {
      if (g.closest("[role=button]") || g.closest("defs") || g.closest("clipPath")) return;
      var b = box(g); if (b[2] - b[0] < 0.01 && b[3] - b[1] < 0.01) return;
      lo = Math.min(lo, b[0] - o[0]); hi = Math.max(hi, b[2] - o[0]);
    });
    var vb = (s.getAttribute("viewBox") || "").split(/[ ,]+/).map(Number);
    var vz = s.closest("[data-viz]");
    return { i: idx, cls: s.getAttribute("class") || "", aria: (s.getAttribute("aria-label") || "").slice(0, 60), viz: vz ? vz.getAttribute("data-viz") : "",
      w: Math.round(sr.width * 10) / 10, h: Math.round(sr.height * 10) / 10, vb: vb, plot: [lo, hi], labs: labs, others: others, badges: badges };
  }
  function finish() {
    var t = tab(), out = { errs: errs, tab: t ? t.id : null, w: innerWidth, sel: {}, svgs: [] };
    if (t) {
      var seen = new Map();
      CFG.sels.forEach(function (q) {
        var list = Array.prototype.filter.call(t.querySelectorAll(q), function (s) { return s.tagName.toLowerCase() === "svg" && vis(s); });
        out.sel[q] = list.map(function (s) { if (!seen.has(s)) seen.set(s, seen.size); return seen.get(s); });
      });
      Array.prototype.forEach.call(t.querySelectorAll("svg"), function (s) { if (!seen.has(s) && s.querySelector("text.xtime") && vis(s)) seen.set(s, seen.size); });
      seen.forEach(function (i, s) { out.svgs[i] = measure(s, i); });
      out.bodyBg = getComputedStyle(document.body).backgroundColor;
    }
    var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
  }
  function openAll(round) {
    var t = tab(), ds = t ? t.querySelectorAll("details:not([open])") : [];
    Array.prototype.forEach.call(ds, function (d) { d.open = true; });
    if (ds.length && round < 6) setTimeout(function () { stable(function () { openAll(round + 1); }); }, 250);
    else setTimeout(function () { stable(finish); }, 400);
  }
  // 有指定 ②½ 那一段時：等選單出現、選那一段，再等畫完
  function act(cb) {
    if (!CFG.zm) return cb();
    var t0 = Date.now();
    (function w() {
      var sl = document.querySelector("#lng-zoom .lng-zm-sel");
      if (!sl || !sl.querySelector('option[value="' + CFG.zm + '"]')) { if (Date.now() - t0 > 20000) { errs.push("找不到 ②½ 選單的 " + CFG.zm); return cb(); } return setTimeout(w, 150); }
      sl.value = CFG.zm; sl.dispatchEvent(new Event("change", { bubbles: true }));
      var t1 = Date.now();
      (function w2() {
        var ld = document.querySelector("#lng-zoom .lng-zm-lead");
        if (ld && ld.getAttribute("data-id") === CFG.zm) return stable(cb);
        if (Date.now() - t1 > 15000) { errs.push("②½ 沒有換到 " + CFG.zm); return cb(); }
        setTimeout(w2, 100);
      })();
    })();
  }
  window.addEventListener("load", function () { setTimeout(function () { stable(function () { act(function () { openAll(0); }); }); }, 300); });
})();
</script>
"""


GAP = 2.0          # 兩個字之間至少要空這麼多 px，貼住也算重疊
MIN_BOX_H = 8.0    # 時間標籤縮放後的字框高下限（px）


def _ov(a, b, pad=0.0):
    """兩個字框 [x0, y0, x1, y1] 有沒有重疊（交集兩個方向都超過 pad px 才算）"""
    return min(a[2], b[2]) - max(a[0], b[0]) > pad and min(a[3], b[3]) - max(a[1], b[1]) > pad


def _ovxy(a, b, px, py):
    return min(a[2], b[2]) - max(a[0], b[0]) > px and min(a[3], b[3]) - max(a[1], b[1]) > py


def _tval(t):
    """把標籤換成可以比大小的數（年份＝年、月份＝年＋月/12…；相對時間＝帶正負號的數），比不了的回 None"""
    t = t.replace("−", "-").replace("*", "").strip()
    m = re.match(r"^((?:1[89]|20)\d{2})(?:年)?(?:Q([1-4])|[-/.](\d{1,2})(?:[-/.](\d{1,2}))?)?$", t)
    if m:
        y = int(m.group(1))
        if m.group(2):
            return y + (int(m.group(2)) - 1) / 4
        return y + ((int(m.group(3)) - 1) / 12 if m.group(3) else 0) + ((int(m.group(4)) - 1) / 372 if m.group(4) else 0)
    m = re.match(r"^(\d{2})/(\d{2})$", t)
    if m:
        return 1900 + int(m.group(1)) + (100 if int(m.group(1)) < 50 else 0) + (int(m.group(2)) - 1) / 12
    m = re.match(r"^(\d{2})-(\d{2})$", t)
    if m:
        return int(m.group(1)) * 31 + int(m.group(2))
    m = re.match(r"^(\d+)\s*交易日前$", t)
    if m:
        return -int(m.group(1))
    m = re.match(r"^第\s*(\d+)\s*天$", t)
    if m:
        return int(m.group(1))
    m = re.match(r"^(\d+)\s*(週|個月)$", t)
    if m:
        return int(m.group(1)) * (5 if m.group(2) == "週" else 21)
    m = re.match(r"^([+-]?\d+)", t)
    return int(m.group(1)) if m else None


def judge_svg(s, rows=0):
    """一張時間軸圖的問題清單（空＝通過）"""
    f, labs = [], s["labs"]
    W, Hh = s["w"], s["h"]
    if len(labs) < 2:
        return [f"時間標籤只有 {len(labs)} 個（至少 2 個）"]
    bad = [x["t"] for x in labs if not re.match(TIME_RE, x["t"])]
    if bad:
        f.append(f"標籤不是年／月／日期／相對時間：{bad[:4]}")
    lo, hi = s["plot"]
    if lo is None or hi is None:          # 圖內沒有可量的線（例如內層 svg 縮放）→ 用整張圖寬
        lo, hi = 0, W
    out = [x["t"] for x in labs if not (lo - 2 <= (x["b"][0] + x["b"][2]) / 2 <= hi + 2)]
    if out:
        f.append(f"標籤不在圖的橫向範圍內（{lo:.0f}～{hi:.0f}px）：{out[:4]}")
    clip = [(x["t"], x["b"]) for x in labs if x["b"][0] < -0.5 or x["b"][1] < -0.5 or x["b"][2] > W + 0.5 or x["b"][3] > Hh + 0.5]
    if clip:
        f.append(f"標籤被 SVG 邊框裁掉（圖 {W}×{Hh}）：{clip[:3]}")
    # 縮放後實際字高：字框高 < 8px 就是太小看不清（例：固定寬的圖在手機上縮成 0.45 倍）
    tiny = [(x["t"], round(x["b"][3] - x["b"][1], 1)) for x in labs if x["b"][3] - x["b"][1] < MIN_BOX_H]
    if tiny:
        f.append(f"標籤縮放後太小（字框高 < {MIN_BOX_H}px）：{tiny[:3]}")
    # 互相「貼住」也算重疊：左右間隔要至少 GAP px
    for i, a in enumerate(labs):
        for b in labs[i + 1:]:
            if _ovxy(a["b"], b["b"], -GAP, 0.5):
                f.append(f"標籤互相重疊或貼住（間隔 < {GAP}px）：「{a['t']}」{a['b']}／「{b['t']}」{b['b']}")
                break
    # 和別的字（含 y 軸刻度數字）：字框上下各含 2～3px 的行距空白，所以上下要疊超過 3px 才算同一排；同一排左右間隔要至少 GAP px
    hit = [(a["t"], o["t"]) for a in labs for o in s["others"] if _ovxy(a["b"], o["b"], -GAP, 3.0)]
    if hit:
        f.append(f"標籤壓到圖上別的字：{hit[:3]}")
    hitb = [a["t"] for a in labs for b in s["badges"] if _ov(a["b"], b, 0.5)]
    if hitb:
        f.append(f"標籤壓到事件編號：{hitb[:3]}")
    # 同一排（基線差 < 4px）由左到右時間要遞增
    byrow = {}
    for x in labs:
        byrow.setdefault(round(x["b"][3] / 4), []).append(x)
    for r in byrow.values():
        r.sort(key=lambda x: x["b"][0])
        vals = [_tval(x["t"]) for x in r]
        if None not in vals and any(b <= a for a, b in zip(vals, vals[1:])):
            f.append(f"同一排的時間標籤沒有由左到右遞增：{[x['t'] for x in r][:8]}")
            break
    if rows:
        ys = sorted({round(x["b"][3]) for x in labs})
        bands = [y for k, y in enumerate(ys) if not k or y - ys[k - 1] > 8]
        if len(bands) < rows:
            f.append(f"疊在一張圖裡的 {rows} 列，每列下面都要有時間標籤（現在只有 {len(bands)} 排）")
    return f


def judge(res, page):
    name, _, _, sels = page[:4]
    fails = []
    if res["errs"]:
        fails.append(f"JS 錯誤：{res['errs'][:3]}")
    svgs = res["svgs"]
    rowsOf = {}
    for q, need, extra in sels:
        got = res["sel"].get(q, [])
        if len(got) < need and not (extra.get("w") and extra["w"] != res["w"]):
            fails.append(f"預期至少 {need} 張「{q}」時間軸圖，只找到 {len(got)} 張")
        for i in got:
            rowsOf[i] = max(rowsOf.get(i, 0), extra.get("rows", 0))
    for s in svgs:
        if s is None:
            continue
        f = judge_svg(s, rowsOf.get(s["i"], 0))
        if f:
            fails.append(f"［{s['cls'] or s['viz'] or '—'}］{s['aria'][:40]}：" + "；".join(f[:3]))
    return fails


def run_one(chrome, url, width, profile):
    args = [chrome, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", f"--window-size={width},1400",
            f"--user-data-dir={profile}", "--virtual-time-budget=60000", "--run-all-compositor-stages-before-draw", "--dump-dom", url]
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=400)
    except subprocess.TimeoutExpired:
        return None, "瀏覽器逾時"
    m = re.search(r'<pre id="__probe">(.*?)</pre>', r.stdout, re.S)
    if not m:
        return None, (r.stderr or "")[-600:]
    return json.loads(H.unescape(m.group(1))), None


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--only", default="", help="只測這些頁（逗號分隔的名稱，例：long,cot）")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--modes", default="file,http")
    ap.add_argument("--widths", default="390,1280")
    ap.add_argument("--themes", default="light,dark")
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium（設 GFD_CHROME 或安裝 Playwright 的 chromium_headless_shell）")
        return 2
    local, pub = root / "dashboard.html", root / "docs" / "index.html"
    if not local.exists() or not pub.exists():
        print(f"SKIP：{root} 沒有建好的 dashboard.html 或 docs/index.html（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    only = set(x for x in a.only.split(",") if x)
    pages = [p for p in PAGES if not only or p[0] in only]
    modes, widths, themes = a.modes.split(","), [int(w) for w in a.widths.split(",")], a.themes.split(",")
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_xaxis_"))
    srv = None
    results = []
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src_local, src_pub = local.read_text(encoding="utf-8"), pub.read_text(encoding="utf-8")
        jobs = []
        for k, page in enumerate(pages):
            name, hsh, pre, sels = page[:4]
            cfg = json.dumps({"hash": hsh, "pre": pre, "sels": [q for q, _, _ in sels], "re": TIME_RE, "zm": page[4] if len(page) > 4 else None}, ensure_ascii=False)
            for mode in modes:
                for theme in themes:
                    probe = PROBE.replace("__CFG__", cfg)
                    if mode == "file":
                        f = tmp / f"p{k}_{theme}.html"
                        f.write_text(T.inject(src_local, theme, probe), encoding="utf-8")
                        url = f.as_uri()
                    else:
                        f = site / f"probe{k}_{theme}.html"
                        f.write_text(T.inject(src_pub, theme, probe), encoding="utf-8")
                        url = f"http://127.0.0.1:{port}/{f.name}"
                    for w in widths:
                        jobs.append((page, mode, theme, w, url, tmp / f"prof{k}_{mode}_{theme}_{w}"))

        def work(j):
            page, mode, theme, w, url, prof = j
            res, err = run_one(chrome, url, w, prof)
            shutil.rmtree(prof, ignore_errors=True)
            return j, res, err

        with cf.ThreadPoolExecutor(max(1, a.jobs)) as ex:
            for (page, mode, theme, w, _, _), res, err in ex.map(work, jobs):
                tag = f"{page[0]} {mode} {w}px {theme}"
                if res is None:
                    results.append((tag, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                    print(f"  FAIL {tag}：瀏覽器沒有回傳探針結果")
                    continue
                f = judge(res, page)
                n = len([s for s in res["svgs"] if s])
                nl = sum(len(s["labs"]) for s in res["svgs"] if s)
                results.append((tag, f))
                print(("  PASS " if not f else "  FAIL ") + f"{tag}：時間軸圖 {n} 張、時間標籤 {nl} 個" + ("" if not f else "  ← " + "；".join(f[:6])))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, f in results if f]
    if bad:
        print(f"XAXIS TIME WEB TEST FAILED（{len(bad)}／{len(results)}）：{bad[:12]}")
        return 1
    print(f"XAXIS TIME WEB TEST PASSED（{len(results)} 項：{len(pages)} 頁 × {'／'.join(modes)} × {'／'.join(map(str, widths))} × {'／'.join(themes)}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
