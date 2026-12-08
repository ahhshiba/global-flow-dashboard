#!/usr/bin/env python3
"""網頁測試（2026-12-07，規格 HS1「高中生看得懂」）：共用元件 web/js/12-plain.js 的單元檢查，以及「熱錢部位」分頁的新規則。

檢查什麼（file／http × 390／1280 × 亮／暗，視窗高 844／900＝第一屏）：
  單元   plainTakeaway：內容缺（空字串、null、句子裡有 null／undefined／NaN／Infinity）整行不顯示；「現在：」＋內容＋灰字「資料到 YYYY-MM-DD」，
         日期格式不對就不寫日期；可以收節點。plainKeep：缺就不顯示、是 p.plain-keep、不落入 89-limfold.js 的 LIMFOLD_SEL、放進頁面也不會被收起來。
         plainAdvanced：預設關閉、摘要一字不差、內容在裡面。PLAIN_TERMS 至少涵蓋規格列的詞；plainTerm 第一次「白話（原名）」之後只寫白話；
         plainTermNode 有滑過提示（原名）。
  原則 2  造一份副本（GFD.cot 深拷貝）：某標的 3 年排第 95 但實際賭跌的多、另一個排第 5 但實際賭漲的多。頁首結論與標的熱度結論必須寫
         「仍是賭跌的多，只是 3 年來賭跌最少」／「（仍是賭跌的多）」，不可出現「擁擠做多／擁擠做空／在賭漲／在賭跌」；資料全缺時頁首結論整行不顯示。
  原則 3  四句限制（美國期貨這一塊／債券的賭跌多半是套利／歷史上看不出來／金額不能互相比）在預設畫面看得到、不在任何 <details> 裡、
         不是 LIMFOLD_SEL、顏色是 --ink-2 灰字、沒有底色。
  原則 4  「進階」至少 6 個、全部預設關閉、摘要以「進階：」開頭；點開後裡面有內容。收進去的內容和改動前逐字相同：
         基準＝tests/fixtures/plain_cot_baseline.json.gz（改動前 d513fca 的頁面抓下來的原文），只在資料日期一樣時比（資料更新後跳過並印出）。
  原則 5  第一張圖塗色用的賭漲／賭跌雙色不是漲跌紅綠（--up／--down）。
  頁首    「現在：…」那一句逐字等於由 docs/data/cot.json 算出來的句子（四大市場最新一週方向＋3 年排最高／最低的標的，套原則 2）。
  各卡    （驗收第 1 輪）標的熱度、對沖基金、平時走向、危機、檢定的「現在：…」與檢定卡「不嚴格算的話…」逐字等於由 cot.json／hfagg.json 另外算的期望值；
         對沖基金股市／債市／匯市三列的賭漲、賭跌、賭漲減賭跌與季別逐字對 hfagg.json；常駐限制逐句列出（頁首、合成線、標的熱度、對沖基金、平時走向、危機）。
  其他    每句「現在：…」都不含程式字；第一屏（1280×900、390×844）看得到第一張圖的開頭；390 寬不橫捲；沒有 JS 錯誤。

用法：python3 tests/test_plain_cot.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 全部通過、1 有失敗、2 沒有瀏覽器或沒有建好的頁面（沒有測）。
"""
import argparse
import functools
import gzip
import hashlib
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

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "plain_cot_baseline.json.gz"


def data_sha():
    """收合內容來自的兩個資料檔的指紋；和基準抓取時不同就跳過逐字比對（只在資料日期相同時比還不夠：同一週內 p 值、落後天數每天會變）。"""
    h = hashlib.sha256()
    for n in ("cot.json", "hfagg.json"):
        h.update((ROOT / "docs" / "data" / n).read_bytes())
    return h.hexdigest()[:16]
SIZES = ((1280, 900), (390, 844))
THEMES = ("light", "dark")
KEEP_US = "只看得到美國期貨這一塊，不是全部的錢。"
KEEP_BASIS = "債券的賭跌多半是套利交易（買債券、同時賣期貨）的另一半，不等於看壞債券。"
KEEP_TEST0 = "賭得特別多（3 年來最極端）不代表接下來會漲或會跌，歷史上看不出來。"
KEEP_CMP = "四個市場的金額不能互相比大小，只能各自和過去比。"
TERMS = ["淨部位", "淨多單", "淨空單", "做多", "做空", "未平倉", "占未平倉", "z 分數", "3 年百分位", "擁擠", "口徑", "對沖基金", "大型投機客", "名目金額", "保證金",
         "基差交易", "殖利率", "聯邦基金", "危機段", "修正段", "升息循環", "降息循環", "Form PF", "資產管理"]
# 頁首那一句（cotHeadTake）的期望值：由 docs/data/cot.json 算，規則和 web/js/23-cot.js 一樣但另外寫一份（改壞 JS 時才抓得到）
HEAD_ORDER = ["equity", "bond", "fx", "commodity"]
HEAD_BET = {"fx": ("賭美元跌", "賭美元漲"), "bond": ("賭漲", "賭跌"), "equity": ("賭漲", "賭跌"), "commodity": ("賭漲", "賭跌")}
PLAIN_NAME = {"es": "美股大盤（S&P 500）", "nq": "美股科技股（那斯達克 100）", "rty": "美股小型股（羅素 2000）", "nk": "日股（日經 225）", "vix": "恐慌指數（VIX）",
              "ust2": "2 年期美國公債", "ust5": "5 年期美國公債", "ust10": "10 年期美國公債", "tbond": "美國長期公債（15 年以上）", "ultra": "美國超長期公債（25 年以上）",
              "ff": "美國短期利率（30 天聯邦基金）", "eur": "歐元", "jpy": "日圓", "gbp": "英鎊", "chf": "瑞士法郎", "aud": "澳幣", "cad": "加幣", "mxn": "墨西哥披索",
              "dxy": "美元指數", "wti": "美國原油（WTI）", "ng": "天然氣", "gold": "黃金", "silver": "白銀", "copper": "銅", "corn": "玉米", "soy": "黃豆", "wheat": "小麥"}


def jsnum(v):
    """JS 把數字變字串的樣子（30.0 → "30"）。"""
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


def _fin(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def rank_word(x):
    hi, ext = x["pct"] >= 50, x["pct"] >= 90 or x["pct"] <= 10
    if float(f"{abs(x['npct']):.1f}") == 0:
        return f"賭漲賭跌差不多一樣多（和自己 3 年比的分數 {x['pct']:.0f}）"
    long_now = x["npct"] > 0
    same, side = hi == long_now, "賭漲" if long_now else "賭跌"
    if ext:
        return f"{side}的多，而且是 3 年來{side}最多" if same else f"仍是{side}的多，只是 3 年來{side}最少"
    return f"{side}的多，比 3 年來多數時候多" if same else f"{side}的多，比 3 年來多數時候少"


def head_want(c):
    names = {m["id"]: m["name"] for m in c["markets"]}
    groups = {}
    for mid in HEAD_ORDER:
        if mid not in names:
            continue
        ust = ((c.get("usd") or {}).get("bond_split") or {}).get("tff", {}).get("ust")
        v = (ust if mid == "bond" and ust else c["weekly"]["usd"].get(mid) or [None])[-1]
        if not _fin(v):
            continue
        say = "賭漲賭跌差不多" if float(f"{abs(v):.1f}") == 0 else ("%s的多" % HEAD_BET[mid][0 if v > 0 else 1])
        groups.setdefault(say, []).append(names[mid])
    s = ("最新一週" + "，".join("、".join(ns) + say for say, ns in groups.items()) + "。") if groups else ""
    ranked = sorted([x for x in c["now"] if _fin(x.get("pct")) and _fin(x.get("npct"))], key=lambda x: -x["pct"])
    inst = {i["id"]: i["name"] for i in c["insts"]}
    nm = lambda i: PLAIN_NAME.get(i) or inst.get(i) or i   # noqa: E731
    if len(ranked) >= 2:
        a, b = ranked[0], ranked[-1]
        s += f"和過去 3 年比：{nm(a['id'])}{rank_word(a)}；{nm(b['id'])}{rank_word(b)}。"
    return s


def ext_long(x):
    if not _fin(x.get("npct")) or float(f"{abs(x['npct']):.1f}") == 0:
        return "賭漲賭跌差不多"
    side = "賭漲" if x["npct"] > 0 else "賭跌"
    return f"{side}的多，而且{side} 3 年來最多" if (x["pct"] >= 50) == (x["npct"] > 0) else f"仍是{side}的多，只是{side} 3 年來最少"


def heat_want(c):
    """標的熱度那一句（cotHeatTake）：分數 ≥90／≤10 的標的，同一種說法併在一起，括號講完整的方向（原則 2）。"""
    xs = [x for x in c["now"] if _fin(x.get("pct"))]
    inst = {i["id"]: i["name"] for i in c["insts"]}
    nm = lambda i: PLAIN_NAME.get(i) or inst.get(i) or i   # noqa: E731
    hi = sorted([x for x in xs if x["pct"] >= 90], key=lambda x: -x["pct"])
    lo = sorted([x for x in xs if x["pct"] <= 10], key=lambda x: x["pct"])

    def lst(arr):
        g = {}
        for x in arr:
            g.setdefault(ext_long(x), []).append(nm(x["id"]))
        out = []
        for k, ns in g.items():
            k2 = k if len(ns) < 2 else ("都" + k if k.startswith("仍是") or k.startswith("賭漲賭跌") else "都是" + k)
            out.append(f"{'、'.join(ns)}（{k2}）")
        return "；".join(out)
    mid = len(xs) - len(hi) - len(lo)
    return f"和自己 3 年比，分數最高（90 以上）：{lst(hi) if hi else '沒有'}。分數最低（10 以下）：{lst(lo) if lo else '沒有'}。其餘 {mid} 個在中間。"


def normal_want(c):
    """平時走向那一句（cotNormal）：normal.years[].markets[].avg（整年平均）大於 0 的年數，依年數由多到少（同數照 markets 順序）。"""
    Y = c["normal"]["years"]
    cnt = []
    for m in c["markets"]:
        v = [y["markets"][m["id"]]["avg"] for y in Y if _fin(y["markets"][m["id"]]["avg"])]
        if v:
            cnt.append((m["name"], sum(1 for x in v if x > 0)))
    cnt.sort(key=lambda t: -t[1])
    # 驗收第 2 輪：開頭「這 N 年來：」（不叫「現在：」）；最後一年沒過完（partial）註明只算到哪一天
    part = f"；{Y[-1]['y']} 年只算到 {Y[-1]['end']}" if Y[-1].get("partial") and Y[-1].get("end") else ""
    return f"（{Y[0]['y']}～{Y[-1]['y']}{part}）年平均是賭漲的多的年數：" + "、".join(f"{n} {u} 年" for n, u in cnt) + "。"


def crisis_want(c):
    CS, R, names = c["crisis_summary"], c["crisis_rules"], {m["id"]: m["name"] for m in c["markets"]}
    ids = sorted([i for i in HEAD_ORDER if i in CS["markets"]], key=lambda i: -CS["markets"][i]["n_down"])
    js = jsnum
    return (f"（每次跌 {js(R['corr_dd'])}～{js(R['crisis_dd'])}%）從大跌前一個月到最低那週，大戶的部位往賭跌那邊移的次數："
            + "、".join(f"{names.get(i, i)} {CS['markets'][i]['n_down']} 次" + ("（往賭外幣跌、美元漲那邊移）" if i == "fx" else "") for i in ids) + "。"
            # 驗收第 3 輪：同一句交代大危機的次數（crisis[] 裡 group＝crisis）
            + (f"另外 {nb} 次大危機（跌 {js(R['crisis_dd'])}% 以上）不算在這裡，畫在下圖最上面那一組。" if (nb := sum(1 for x in c["crisis"] if x.get("group") == "crisis")) else ""))


def test_want(c):
    T = c["test"]
    if T["n_sig"] == 0:
        return f"看不出價格會照他們賭的方向走、還是反過來：我們比了 {T['m']} 種情況，通過嚴格標準的是 0 種。 結論：看不出來"
    return f"我們比了 {T['m']} 種情況，通過嚴格標準的有 {T['n_sig']} 種（細節在進階）。 結論：有通過的"


def hf_round(v, d):
    """同 27-hfagg.js hfRound：對最短十進位字串 ROUND_HALF_UP。"""
    from decimal import Decimal, ROUND_HALF_UP
    q = Decimal(repr(abs(v))).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP)
    return ("-" if v < 0 and q != 0 else "") + (f"{q:.{d}f}" if d else str(int(q)))


def hf_want(hf):
    """對沖基金卡那一句（hfTake）與股市／債市／匯市三列的數字（hf-vals）。"""
    ms = [m for i in ("equity", "bonds", "fx") for m in hf["markets"] if m["id"] == i and m.get("latest") and _fin(m["latest"].get("long")) and _fin(m["latest"].get("short"))]
    q = re.sub(r"^(\d{4})Q([1-4])$", r"\1 年第 \2 季", ms[0]["latest"]["q"])
    take = f"{q}，每 100 元本金：" + "；".join(f"{m['name']}賭漲 {hf_round(m['latest']['long'], 0)} 元、賭跌 {hf_round(m['latest']['short'], 0)} 元" for m in ms) + "。"
    vals = {m["id"]: [hf_round(m["latest"]["long"], 1) + "%", hf_round(m["latest"]["short"], 1) + "%", hf_round(m["latest"]["net"], 1) + "%",
                      f"每 100 元本金押了幾元（%）；{q}"] for m in ms}
    return take, vals


KEEP_CR0 = "這是大戶期貨部位的變化，不是價格漲跌。"
HF_KEEP_LEV = "超過 100 是因為借錢放大（槓桿）；賭漲和賭跌常是同一筆交易的兩邊，所以不代表看漲或看跌。"
HF_KEEP_SCOPE = "這張算的是大型對沖基金申報的全部部位（股票、債券本身和各種合約都算）；最上面幾張只算美國期貨的一小塊，所以方向可能和上面不一樣，兩個都對，只是算的範圍不同。"


def keeps_want(c):
    """預設畫面必須常駐的每一句（原則 3）：頁首兩句、合成線一句、標的熱度一句、對沖基金兩句、平時走向一句、危機三句。"""
    out = [KEEP_US, KEEP_BASIS, KEEP_CMP, KEEP_CR0, f"只有 {len(c['crisis'])} 次，不能拿來預測下一次。", HF_KEEP_LEV, HF_KEEP_SCOPE,
           f"這張算的是範圍更大的一群人（所有大額的投機交易人，{c['long']['first'][:4]} 起），和最上面那張（對沖基金，{c['first'][:4]} 起）不是同一群，不要互相比數字。"]
    if c["test"]["n_sig"] == 0:
        out.append(KEEP_TEST0)
    if any(x.get("basis") == "long" for x in c["crisis"]):
        out.append(f"＊＝{c['first'][:4]} 年以前的大跌，算的是另一群人（所有大額的投機交易人），不要和沒有＊的那幾段比大小。")
    return out


BAD_WORDS = re.compile(r"擁擠做多|擁擠做空|(?<!不代表)(?<!現)在賭[漲跌]")   # 「排得高不代表在賭漲」是正確的提醒；「現在賭漲的多」（圖例）是實際方向、不算

PROBE = r"""<script>
(function () {
  var errs = window.__errs = [];
  window.addEventListener("error", function (e) { errs.push("error: " + (e.message || e.type) + " @" + (e.filename || "") + ":" + (e.lineno || "")); }, true);
  window.addEventListener("unhandledrejection", function (e) { errs.push("rejection: " + ((e.reason && e.reason.message) || e.reason)); });
  var ce = console.error;
  console.error = function () { errs.push("console.error: " + Array.prototype.map.call(arguments, String).join(" ")); return ce.apply(console, arguments); };
  document.documentElement.setAttribute("data-theme", "__THEME__");
  try { localStorage.clear(); } catch (e) {}
  try { history.replaceState(null, "", "#cot"); } catch (e) { location.hash = "#cot"; }
  document.addEventListener("DOMContentLoaded", function () { document.documentElement.classList.remove("gfd-locked"); });
  var SELS = __SELS__, TERMS = __TERMS__, t0 = Date.now();
  var txt = function (e) { return e ? e.textContent : null; };
  var shown = function (e) { if (!e || !e.getClientRects().length) return false; var r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  function colorOf(v) { var s = document.createElement("span"); s.style.color = v; document.getElementById("tab-cot").appendChild(s); var c = getComputedStyle(s).color; s.remove(); return c; }
  function unit() {
    var U = [], ok = function (name, cond, info) { U.push([name, !!cond, info === undefined ? null : String(info)]); };
    var tryit = function (name, fn) { try { fn(); } catch (e) { U.push([name, false, "例外：" + e.message]); } };
    tryit("take-empty", function () { ok("plainTakeaway 空字串／null／false 不顯示", plainTakeaway("", "2026-12-01") === null && plainTakeaway(null, "2026-12-01") === null && plainTakeaway(false) === null && plainTakeaway([null]) === null); });
    tryit("take-bad", function () {
      var bad = ["值是 null 元", "NaN 億美元", "股票 undefined", "Infinity 倍"].filter(function (s) { return plainTakeaway(s, "2026-12-01") !== null; });
      ok("plainTakeaway 句子有程式字就整行不顯示", !bad.length, bad.join("｜"));
    });
    tryit("take-ok", function () {
      var e = plainTakeaway("股票賭漲的多。", "2026-12-01");
      ok("plainTakeaway：p.plain-take＝「現在：」＋內容＋「資料到 日期」", e && e.tagName === "P" && e.className === "plain-take" && txt(e.querySelector(".plain-take-k")) === "現在："
        && txt(e.querySelector(".plain-take-t")) === "股票賭漲的多。" && txt(e.querySelector(".plain-asof")) === "資料到 2026-12-01" && e.textContent === "現在：股票賭漲的多。資料到 2026-12-01", e && e.outerHTML);
    });
    tryit("take-date", function () {
      var a = plainTakeaway("甲", "2026/12/01"), b = plainTakeaway("甲", null), c = plainTakeaway("甲", "2026Q2"), d = plainTakeaway("甲", "2026-12");
      ok("plainTakeaway 日期格式不對就不寫「資料到」", a && b && c && !a.querySelector(".plain-asof") && !b.querySelector(".plain-asof") && !c.querySelector(".plain-asof") && txt(d.querySelector(".plain-asof")) === "資料到 2026-12");
    });
    tryit("take-lead", function () {
      var a = plainTakeaway("甲", "2026-12-01", "這 32 年來："), b = plainTakeaway("甲", "2026-12-01", "null："), c = plainTakeaway("甲", "2026-12-01", "");
      ok("plainTakeaway 第三個參數換開頭（講歷史的卡）；開頭缺或有程式字就退回「現在：」", a && txt(a.querySelector(".plain-take-k")) === "這 32 年來：" && a.textContent === "這 32 年來：甲資料到 2026-12-01"
        && b && txt(b.querySelector(".plain-take-k")) === "現在：" && c && txt(c.querySelector(".plain-take-k")) === "現在：", [a && a.textContent, b && b.textContent, c && c.textContent].join("｜"));
    });
    tryit("take-nodes", function () {
      var e = plainTakeaway(["甲", h("b", {}, "乙")], "2026-12-01");
      ok("plainTakeaway 可以收節點", e && txt(e.querySelector(".plain-take-t")) === "甲乙" && e.querySelector(".plain-take-t > b"));
    });
    tryit("keep", function () {
      var nul = [null, "", "  ", "a NaN b", "undefined 元"].filter(function (s) { return plainKeep(s) !== null; });
      var e = plainKeep("只看得到這一塊。"), tab = document.getElementById("tab-cot");
      tab.appendChild(e); if (typeof window.limFoldFlush === "function") window.limFoldFlush();
      var parentOk = e.parentElement === tab; e.remove();
      ok("plainKeep：缺就不顯示；p.plain-keep、一字不差、不是 LIMFOLD_SEL、放進頁面不會被收起來", !nul.length && e.tagName === "P" && e.className === "plain-keep" && e.textContent === "只看得到這一塊。"
        && !e.matches(LIMFOLD_SEL) && parentOk, nul.join("｜") + " " + e.outerHTML + " parentOk=" + parentOk);
    });
    tryit("adv", function () {
      var e = plainAdvanced("進階：甲、乙、丙", h("p", {}, "內容一"), null, h("p", {}, "內容二"));
      ok("plainAdvanced：details.plain-adv 預設關、摘要一字不差、內容在裡面", e.tagName === "DETAILS" && e.classList.contains("plain-adv") && !e.open && e.firstElementChild.tagName === "SUMMARY"
        && e.firstElementChild.textContent === "進階：甲、乙、丙" && txt(e.querySelector(".plain-adv-b")) === "內容一內容二" && !e.matches(LIMFOLD_SEL), e.outerHTML);
    });
    tryit("terms", function () {
      var miss = TERMS.filter(function (k) { return typeof PLAIN_TERMS[k] !== "string" || !PLAIN_TERMS[k] || PLAIN_TERMS[k] === k; });
      ok("PLAIN_TERMS 涵蓋規格列的詞（白話不等於原名）", !miss.length, miss.join("、"));
    });
    tryit("term", function () {
      var seen = new Set(), a = plainTerm("淨多單", seen), b = plainTerm("淨多單", seen), c = plainTerm("做空", seen), d = plainTerm("沒有這個詞", seen), e1 = plainTerm("做多"), e2 = plainTerm("做多");
      ok("plainTerm：同一張卡第一次「白話（原名）」、之後只寫白話；沒收錄的原樣；不給 seen 每次都寫原名",
        a === "賭漲的多（淨多單）" && b === "賭漲的多" && c === "賭跌（做空）" && d === "沒有這個詞" && e1 === "賭漲（做多）" && e2 === "賭漲（做多）", [a, b, c, d, e1, e2].join("｜"));
    });
    tryit("termnode", function () {
      var e = plainTermNode("淨部位", new Set());
      ok("plainTermNode：span.plain-term、滑過提示以原名開頭", e.tagName === "SPAN" && e.className === "plain-term" && e.textContent === "賭漲減賭跌的差額（淨部位）" && /^淨部位/.test(e.title), e.outerHTML);
    });
    return U;
  }
  // 原則 2：造副本，讓排最高的實際賭跌的多、排最低的實際賭漲的多
  function p2() {
    var R = {};
    try {
      var S2 = JSON.parse(JSON.stringify(GFD.cot)), xs = S2.now.filter(function (x) { return fin(x.pct) && fin(x.npct); });
      xs.forEach(function (x) { x.pct = 50; x.npct = 1.5; });
      var A = xs[0], B = xs[1]; A.pct = 95; A.npct = -3.2; B.pct = 5; B.npct = 2.4;
      R.nameA = cotPlainName(S2, A.id); R.nameB = cotPlainName(S2, B.id);
      R.head = txt(cotHeadTake(S2)); R.heat = txt(cotHeatTake(S2));
      var blk = cvzHeatBlock(S2); R.cvz = blk ? blk.textContent : null;
      R.same = cotRankWord({ pct: 95, npct: 3 }); R.sameLo = cotRankWord({ pct: 4, npct: -3 }); R.zero = cotRankWord({ pct: 95, npct: 0.04 }); R.nul = cotRankWord({ pct: null, npct: 1 });
      // 資料全缺：最後一週金額全是 null、沒有百分位 → 頁首結論整行不顯示
      var S3 = JSON.parse(JSON.stringify(GFD.cot)), n = S3.weekly.dates.length;
      Object.keys(S3.weekly.usd || {}).forEach(function (k) { if (Array.isArray(S3.weekly.usd[k])) S3.weekly.usd[k][n - 1] = null; });
      if (S3.usd && S3.usd.bond_split && S3.usd.bond_split.tff && S3.usd.bond_split.tff.ust) S3.usd.bond_split.tff.ust[n - 1] = null;
      S3.now.forEach(function (x) { x.pct = null; });
      R.headNull = cotHeadTake(S3); R.headNull = R.headNull === null ? null : R.headNull.textContent;
    } catch (e) { R.err = e.message; }
    return R;
  }
  // 驗收第 3 輪：30 天聯邦基金的白話名是「美國短期利率」，方向要照利率講（正＝賭短期利率跌）。造副本把它推到 3 年分數 ≥ 90
  function p3() {
    var R = {};
    try {
      [["up", 95, 3.1], ["contra", 96, -2.2], ["low", 4, -1.5]].forEach(function (cs) {
        var S4 = JSON.parse(JSON.stringify(GFD.cot)), ff = S4.now.filter(function (x) { return x.id === "ff"; })[0];
        if (!ff) { R.err = "資料沒有 ff"; return; }
        S4.now.forEach(function (x) { if (fin(x.pct)) x.pct = 50; });
        ff.pct = cs[1]; ff.npct = cs[2];
        var spec = cvzHeatSpec(S4, "x-ff", false).spec, row = spec.rows.filter(function (r) { return r.x && r.x.id === "ff"; })[0];
        R[cs[0]] = { head: txt(cotHeadTake(S4)), heat: txt(cotHeatTake(S4)), sub: row ? row.sub : null, name: cotPlainName(S4, "ff") };
      });
      var real = GFD.cot.now.filter(function (x) { return x.id === "ff"; })[0];
      if (real) { var sp = cvzHeatSpec(GFD.cot, "x-ff2", false).spec, rr = sp.rows.filter(function (r) { return r.x && r.x.id === "ff"; })[0]; R.realSub = rr ? rr.sub : null; R.realTag = cotExtTag(real); }
    } catch (e) { R.err = e.message; }
    return R;
  }
  // 驗收第 3 輪（原則 5）：紅綠只代表價格漲跌。分頁裡（含收合處）所有元素的文字色、底色、填色、線色都不可以是 --up／--down 算出來的顏色
  function redGreen() {
    var tab = document.getElementById("tab-cot"), red = colorOf("var(--up)"), green = colorOf("var(--down)"), bad = [], n = 0;
    Array.prototype.forEach.call(tab.querySelectorAll("*"), function (e) {
      if (e.closest(".lim-fold > summary")) return;
      var cs = getComputedStyle(e); n++;
      var hit = ["color", "backgroundColor", "fill", "stroke", "borderTopColor", "borderBottomColor"].filter(function (k) {
        var v = cs[k]; if (k === "color" && !(e.childNodes && Array.prototype.some.call(e.childNodes, function (c) { return c.nodeType === 3 && c.textContent.trim(); }))) return false;
        if ((k === "borderTopColor" || k === "borderBottomColor") && parseFloat(cs[k === "borderTopColor" ? "borderTopWidth" : "borderBottomWidth"]) === 0) return false;
        return v === red || v === green; });
      var cn = function (x) { return x ? x.tagName.toLowerCase() + "." + String(x.className && x.className.baseVal !== undefined ? x.className.baseVal : x.className || "").replace(/\s+/g, ".") : ""; };
      if (hit.length) bad.push(cn(e.parentElement) + " > " + cn(e) + "：" + hit.join("/") + "：" + (e.textContent || "").slice(0, 30));
    });
    return { n: n, bad: bad.slice(0, 8), nbad: bad.length, red: red, green: green };
  }
  function finish() {
    var tab = document.getElementById("tab-cot"), out = { errs: errs, hidden: tab ? tab.hidden : null, ih: innerHeight, iw: innerWidth,
      sw: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth), cw: document.documentElement.clientWidth,
      bodyL: null, du: GFD.cot && GFD.cot.data_until, hq: GFD.hfagg && GFD.hfagg.latest_q, nsig: GFD.cot && GFD.cot.test ? GFD.cot.test.n_sig : null };
    var bg = getComputedStyle(document.body).backgroundColor.match(/\d+/g).map(Number); out.bodyL = (bg[0] + bg[1] + bg[2]) / 765;
    var c = tab.querySelector(".cot-g1 .cot-mp, .cot-g1 .cot-chart"); out.chartTop = c ? Math.round(c.getBoundingClientRect().top + scrollY) : null;
    var c1 = c && c.closest(".card"), h3 = c1 && c1.querySelector("h3"); out.c1Title = h3 ? Math.round(h3.getBoundingClientRect().bottom + scrollY) : null;
    var ink2 = colorOf("var(--ink-2)");
    out.keep = Array.prototype.map.call(tab.querySelectorAll(".plain-keep"), function (e) {
      var cs = getComputedStyle(e);
      return { t: e.textContent, shown: shown(e), det: !!e.closest("details"), lim: !!e.closest(LIMFOLD_SEL), fold: !!e.closest(".lim-fold"), gray: cs.color === ink2, bg: cs.backgroundColor, bl: cs.borderLeftWidth };
    });
    out.head = txt(tab.querySelector(".cot-head-x .plain-take .plain-take-t"));
    out.takes = Array.prototype.map.call(tab.querySelectorAll(".plain-take"), function (e) { var cd = e.closest(".card"), h3 = cd && cd.querySelector(".card-h h3");
      return { t: e.textContent, k: txt(e.querySelector(".plain-take-k")), tt: txt(e.querySelector(".plain-take-t")), card: h3 ? h3.textContent : "頁首", shown: shown(e), det: !!e.closest("details"), asof: txt(e.querySelector(".plain-asof")) }; });
    // 標的熱度的圓點：顏色＝現在實際方向（data-dir 由 npct 的正負號來），要和第一張圖的賭漲／賭跌雙色一樣
    out.heatDots = Array.prototype.map.call(tab.querySelectorAll('svg[data-viz-svg="cot-heat"] circle.cvz-dot'), function (c) { return [c.getAttribute("data-dir"), getComputedStyle(c).fill]; });
    // 驗收第 2 輪：標的熱度橫軸兩端的字（每個寬度）都要有「比平常」，而且沒有被截斷（不以…結尾）
    out.heatEnds = Array.prototype.map.call(tab.querySelectorAll('svg[data-viz-svg="cot-heat"] text.cvz-axend'), function (t) { return t.textContent; });
    // 驗收第 2 輪：平時走向縱軸名與刻度單位一致（刻度帶 %，軸名也寫 %）；對沖基金橫條圖、標的熱度的軸名不可被截斷
    var yc = tab.querySelector("svg.cot-year-chart");
    out.yearAx = yc ? { name: txt(yc.querySelector("text.cot-yname")), ticks: Array.prototype.map.call(yc.querySelectorAll("text"), function (t) { return t.textContent; }).filter(function (t) { return /^[−+-]?[\d.]+%$/.test(t); }) } : null;
    out.axCut = Array.prototype.map.call(tab.querySelectorAll('svg[data-viz-svg="hf-overview"] text.cvz-axt, svg[data-viz-svg="cot-heat"] text.cvz-axt'), function (t) { return t.textContent; });
    // 驗收第 2 輪：寬螢幕「本頁」目錄的每顆按鈕都在視窗裡看得到（不藏在右邊要橫捲的地方）
    var toc = tab.querySelector(":scope > .toc");
    out.toc = toc ? Array.prototype.map.call(toc.querySelectorAll(".chip"), function (b) { var r = b.getBoundingClientRect(), t = toc.getBoundingClientRect(); return [b.textContent, Math.round(r.left), Math.round(r.right), Math.round(t.left), Math.round(t.right)]; }) : null;
    // 驗收第 2 輪：對沖基金預設三列的原文 note 搬進該列「代碼與原文定義」點開處（預設關），預設只留一句白話
    out.hfNotes = {}; Array.prototype.forEach.call(tab.querySelectorAll(".hf-rows:not(.hf-rows-more) > .hf-row[data-m]"), function (r) {
      var pn = r.querySelector(":scope > p.hf-plain-note"), on = r.querySelector("p.hf-orig-note"), d = on && on.closest("details");
      out.hfNotes[r.getAttribute("data-m")] = { plain: txt(pn), plainShown: shown(pn), orig: txt(on), inDefs: !!(d && d.classList.contains("more") && /^代碼與原文定義（\d+ 個）$/.test(d.firstElementChild.textContent) && d.parentElement.closest(".hf-row") === r),
        closed: !!(d && !d.open), first: !!(d && d.querySelector(".more-b") && d.querySelector(".more-b").firstElementChild === on),
        defaultNotes: Array.prototype.filter.call(r.querySelectorAll("p"), function (p) { return !p.closest("details") && shown(p); }).map(function (p) { return p.textContent; }) }; });
    out.heatCol = { up: colorOf("var(--cot-up)"), dn: colorOf("var(--cot-dn)") };
    out.ansSub = Array.prototype.map.call(tab.querySelectorAll("p.cot-answer-sub"), function (e) { return [e.textContent, shown(e), !!e.closest("details")]; });
    out.hfVals = {}; Array.prototype.forEach.call(tab.querySelectorAll(".hf-rows:not(.hf-rows-more) > .hf-row[data-m]"), function (r) {
      var v = r.querySelector(".hf-vals"); if (!v) return;
      out.hfVals[r.getAttribute("data-m")] = Array.prototype.map.call(v.querySelectorAll(".hf-v b"), function (b) { return b.textContent; }).concat([txt(v.querySelector(".hf-when"))]).concat([shown(v)]); });
    out.adv = Array.prototype.map.call(tab.querySelectorAll("details.plain-adv"), function (d) { return { sum: d.firstElementChild.textContent, open: d.open }; });
    // 原則 5：塗色雙色不是漲跌紅綠
    var fu = tab.querySelector("path.cot-fill-up"), fd = tab.querySelector("path.cot-fill-dn");
    out.fills = { up: fu ? getComputedStyle(fu).fill : null, dn: fd ? getComputedStyle(fd).fill : null, red: colorOf("var(--up)"), green: colorOf("var(--down)") };
    out.unit = unit(); out.p2 = p2(); out.p3 = p3(); out.rg = redGreen();
    // 基準比對用的原文（textContent 不受 details 開關影響）
    out.sel = {}; SELS.forEach(function (s) { out.sel[s] = Array.prototype.map.call(tab.querySelectorAll(s), function (e) { return e.textContent; }); });
    out.notes = Array.prototype.map.call(tab.querySelectorAll(".note"), function (e) { return e.textContent; });
    out.sums = Array.prototype.map.call(tab.querySelectorAll("details.more > summary"), function (e) { return e.textContent; });
    // 點開進階：裡面要有看得到的內容
    out.advOpen = Array.prototype.map.call(tab.querySelectorAll("details.plain-adv"), function (d) { d.open = true; var b = d.querySelector(".plain-adv-b"); return [b ? b.textContent.length : 0, shown(b)]; });
    var pre = document.createElement("pre"); pre.id = "__probe"; pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
  }
  function poll() {
    var tab = document.getElementById("tab-cot");
    var ok = tab && !tab.hidden && tab.querySelector(".cot-mp, .cot-chart") && tab.querySelector(".hf-rows") && tab.querySelector(".aud-bar");
    if (ok || Date.now() - t0 > 20000) setTimeout(finish, 800); else setTimeout(poll, 100);
  }
  window.addEventListener("load", function () { setTimeout(poll, 50); });
})();
</script>
"""


def run_chrome(chrome, url, w, hgt, profile):
    args = [chrome, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", f"--window-size={w},{hgt}", f"--user-data-dir={profile}",
            "--virtual-time-budget=30000", "--run-all-compositor-stages-before-draw", "--dump-dom", url]
    r = subprocess.run(args, capture_output=True, text=True, timeout=240)
    m = re.search(r'<pre id="__probe">(.*?)</pre>', r.stdout, re.S)
    if not m:
        return None, (r.stderr or "")[-800:]
    import html as H
    return json.loads(H.unescape(m.group(1))), None


def judge(res, w, theme, fx):
    f = []
    if res["errs"]:
        f.append(f"JS 錯誤：{res['errs'][:3]}")
    if res["hidden"] is not False:
        f.append("熱錢部位分頁沒有打開")
    if theme == "dark" and res["bodyL"] > 0.3 or theme == "light" and res["bodyL"] < 0.5:
        f.append(f"{theme} 主題沒有生效（背景亮度 {res['bodyL']:.2f}）")
    # 單元
    for name, ok, info in res.get("unit") or []:
        if not ok:
            f.append(f"單元：{name}（{info}）")
    if len(res.get("unit") or []) < 10:
        f.append(f"單元檢查少了：{len(res.get('unit') or [])} 項")
    # 原則 2
    P = res.get("p2") or {}
    if P.get("err"):
        f.append(f"原則 2 副本跑出例外：{P['err']}")
    else:
        a, b = P.get("nameA"), P.get("nameB")
        for k, need in (("head", [f"{a}仍是賭跌的多，只是 3 年來賭跌最少", f"{b}仍是賭漲的多，只是 3 年來賭漲最少"]), ("heat", [f"{a}（仍是賭跌的多，只是賭跌 3 年來最少）", f"{b}（仍是賭漲的多，只是賭漲 3 年來最少）"]),
                        ("cvz", ["（仍是賭跌的多）", "（仍是賭漲的多）"])):
            t = P.get(k) or ""
            miss = [n for n in need if n not in t]
            if miss or BAD_WORDS.search(t):
                f.append(f"原則 2（{k}）：缺 {miss}、不可有的字 {BAD_WORDS.findall(t)}：{t[:240]!r}")
        if (P.get("same"), P.get("sameLo"), P.get("nul")) != ("賭漲的多，而且是 3 年來賭漲最多", "賭跌的多，而且是 3 年來賭跌最多", None) or "差不多" not in (P.get("zero") or ""):
            f.append(f"cotRankWord 同方向極端／接近 0／缺值不對：{P.get('same')!r}／{P.get('sameLo')!r}／{P.get('zero')!r}／{P.get('nul')!r}")
        if P.get("headNull") is not None:
            f.append(f"資料全缺時頁首結論應該整行不顯示：{P.get('headNull')!r}")
    # 驗收第 3 輪：30 天聯邦基金（白話「美國短期利率」）的方向詞照利率講（正＝賭短期利率跌；gfd/cot.py ff orient=1、價格＝100 − 利率）
    P3 = res.get("p3") or {}
    if P3.get("err"):
        f.append(f"短期利率副本跑出例外：{P3['err']}")
    else:
        nm = PLAIN_NAME["ff"]
        need = {"up": (f"{nm}賭短期利率跌的多，而且是 3 年來賭短期利率跌最多", f"{nm}（賭短期利率跌的多，而且賭短期利率跌 3 年來最多）", "現在賭短期利率跌的多"),
                "contra": (f"{nm}仍是賭短期利率漲的多，只是 3 年來賭短期利率漲最少", f"{nm}（仍是賭短期利率漲的多，只是賭短期利率漲 3 年來最少）", "現在仍是賭短期利率漲的多"),
                "low": (f"{nm}賭短期利率漲的多，而且是 3 年來賭短期利率漲最多", f"{nm}（賭短期利率漲的多，而且賭短期利率漲 3 年來最多）", "現在賭短期利率漲的多")}
        for k, (hd, ht, sub) in need.items():
            g = P3.get(k) or {}
            if hd not in (g.get("head") or "") or ht not in (g.get("heat") or "") or g.get("sub") != sub:
                f.append(f"短期利率副本（{k}）方向詞要照利率講：頁首 {g.get('head')!r}、熱度 {g.get('heat')!r}、小字 {g.get('sub')!r}（應含 {hd!r}／{ht!r}／小字 {sub!r}）")
        rf = fx["_ff_real"]
        if rf and (P3.get("realTag") != rf or P3.get("realSub") != "現在" + rf):
            f.append(f"真資料的短期利率小字 {P3.get('realSub')!r}／{P3.get('realTag')!r}（應「現在{rf}」）")
    RG = res.get("rg") or {}
    if not RG.get("n") or RG.get("nbad") or not RG.get("red") or RG.get("red") == RG.get("green"):
        f.append(f"熱錢部位分頁不可以用漲跌紅綠（--up／--down）：{RG.get('nbad')} 個元素：{RG.get('bad')}")
    # 頁首結論逐字對資料
    if res.get("head") != fx.get("_head_want"):
        f.append(f"頁首結論和資料算的不一樣：{res.get('head')!r} ≠ {fx.get('_head_want')!r}")
    # 其他卡的「現在：…」逐字對資料（驗收第 1 輪：改壞結論句時要抓得到）
    takes = res.get("takes") or []
    for key, want_t in fx["_takes_want"].items():
        hit = [t for t in takes if t.get("card", "").startswith(key)]
        if not hit or hit[0].get("tt") != want_t:
            f.append(f"「{key}…」那張卡的結論和資料算的不一樣：{(hit[0].get('tt') if hit else None)!r} ≠ {want_t!r}")
        want_k = fx["_takes_lead"].get(key, "現在：")      # 驗收第 2 輪：講歷史統計的卡開頭不叫「現在：」
        if hit and hit[0].get("k") != want_k:
            f.append(f"「{key}…」那張卡的開頭 {hit[0].get('k')!r}（應 {want_k!r}）")
    dots = res.get("heatDots") or []
    if sorted(d[0] for d in dots) != fx["_heat_dirs"]:
        f.append(f"標的熱度圓點的方向和資料（npct 正負號）不一樣：{sorted(d[0] for d in dots)} ≠ {fx['_heat_dirs']}")
    he = res.get("heatEnds") or []
    if len(he) < 2 or any("比平常" not in t or t.endswith("…") for t in he):
        f.append(f"標的熱度橫軸兩端要寫「比平常…」且不截斷（避免 99 分被讀成在賭漲）：{he}")
    if w >= 1000:
        tc = res.get("toc") or []
        hid = [c[0] for c in tc if c[1] < c[3] - 1 or c[2] > c[4] + 1]
        if len(tc) < 5 or hid:
            f.append(f"寬螢幕「本頁」目錄有按鈕藏在看不到的地方（要換行或縮短）：{hid or tc}")
    if res.get("hq") == fx["_hf_q"]:
        hn = res.get("hfNotes") or {}
        for mid, (plain, orig) in fx["_hf_notes"].items():
            g = hn.get(mid) or {}
            if g.get("plain") != plain or not g.get("plainShown") or g.get("orig") != orig or not g.get("inDefs") or not g.get("closed") or not g.get("first") \
                    or any(orig in t for t in g.get("defaultNotes") or []):
                f.append(f"對沖基金「{mid}」：預設要只有白話「{plain}」，原文要一字不差地在該列「代碼與原文定義」點開處（預設關、放最前面）：{g}")
    ya = res.get("yearAx") or {}
    if not ya or "%" not in (ya.get("name") or "") or "份" in (ya.get("name") or "").split("（")[0] or len(ya.get("ticks") or []) < 3:
        f.append(f"平時走向縱軸名要和刻度單位一致（刻度 %、軸名也寫 %）：{ya}")
    ac = res.get("axCut") or []
    if len(ac) < 2 or any(t.endswith("…") for t in ac):
        f.append(f"對沖基金／標的熱度的橫軸名被截斷了（窄版要換短句）：{ac}")
    hc = res.get("heatCol") or {}
    bad = [d for d in dots if d[0] in ("up", "dn") and d[1] != hc.get(d[0])]
    if bad or not dots:
        f.append(f"標的熱度圓點的顏色要＝現在實際方向（金＝賭漲的多、青＝賭跌的多）：{bad[:3]}／{hc}")
    ans = res.get("ansSub") or []
    if [a[0] for a in ans] != [fx["_ans_want"]] or not all(a[1] and not a[2] for a in ans):
        f.append(f"檢定卡「不嚴格算的話…」那一句不對或被收起來：{ans} ≠ {fx['_ans_want']!r}")
    if res.get("hq") == fx["_hf_q"]:
        hv = res.get("hfVals") or {}
        for mid, want_v in fx["_hf_vals"].items():
            got = hv.get(mid)
            if not got or got[:4] != want_v or not got[4]:
                f.append(f"對沖基金「{mid}」那列的數字和資料算的不一樣或看不到：{got} ≠ {want_v}")
    # 原則 3：每一句常駐（頁首兩句、合成線、標的熱度、對沖基金兩句、平時走向、危機三句）
    want = fx["_keeps_want"]
    keeps = res.get("keep") or []
    for s in filter(None, want):
        hit = [k for k in keeps if k["t"] == s]
        if not hit:
            f.append(f"原則 3：找不到常駐的「{s}」")
            continue
        k = hit[0]
        if not k["shown"] or k["det"] or k["lim"] or k["fold"] or not k["gray"] or k["bg"] not in ("rgba(0, 0, 0, 0)", "transparent") or k["bl"] not in ("0px", ""):
            f.append(f"原則 3：「{s[:12]}…」要看得到、不在 details／限制框裡、灰字、沒有底色或左框：{k}")
    for k in keeps:
        if k["det"] or k["lim"] or k["fold"]:
            f.append(f"常駐限制被收起來了：{k['t'][:30]!r}")
    # 原則 4：進階
    adv = res.get("adv") or []
    if len(adv) < 6 or any(a["open"] for a in adv) or any(not a["sum"].startswith("進階：") or a["sum"].endswith("…") for a in adv):
        f.append(f"進階要至少 6 個、預設全關、摘要以「進階：」開頭的完整句：{adv}")
    if any(n < 20 or not vis for n, vis in res.get("advOpen") or []):
        f.append(f"進階點開後沒有看得到的內容：{res.get('advOpen')}")
    # 每句「現在：…」
    takes = res.get("takes") or []
    if len(takes) < 5:
        f.append(f"「現在：…」少於 5 句：{len(takes)}")
    for t in takes:
        if re.search(r"\b(null|undefined|NaN)\b|Infinity", t["t"]) or not re.match(r"(現在|這 \d+ 年來|過去 \d+ 次中型下跌)：", t["t"]) or not t["shown"] or t["det"] or not re.fullmatch(r"資料到 \d{4}-\d{2}(-\d{2})?", t["asof"] or ""):
            f.append(f"「現在：…」不對（程式字／看不到／在收合裡／沒有資料日期）：{t}")
    # 原則 5
    F = res.get("fills") or {}
    if not F.get("up") or not F.get("dn") or {F["up"], F["dn"]} & {F.get("red"), F.get("green")} or F["up"] == F["dn"]:
        f.append(f"第一張圖的賭漲／賭跌塗色不可用漲跌紅綠：{F}")
    # 第一屏、橫捲
    # 第一屏要看得到第一張圖的卡片標題，以及圖本身的開頭（至少 20px）
    if res.get("chartTop") is None or res.get("c1Title") is None or res["chartTop"] + 20 > res["ih"] or res["c1Title"] > res["ih"]:
        f.append(f"第一屏看不到第一張圖的開頭：卡片標題下緣 {res.get('c1Title')}、圖的上緣 {res.get('chartTop')}、視窗高 {res['ih']}")
    if res["sw"] > res["cw"] + 1:
        f.append(f"整頁有橫向捲動（{res['sw']} > {res['cw']}）")
    # 收合的內容逐字等於改動前
    base = fx["w"].get(str(w))
    note = ""
    if fx.get("data_sha") and fx["data_sha"] != data_sha():
        note = "cot.json／hfagg.json 內容和抓基準時不同（排程每天會重算檢定 p 值、更新「距今幾天」），跳過逐字比對"
    elif res.get("du") != fx["data_until"] or res.get("hq") != fx["hf_latest_q"]:
        note = f"資料日期 {res.get('du')}／{res.get('hq')} 和基準 {fx['data_until']}／{fx['hf_latest_q']} 不同，跳過逐字比對"
    elif base:
        for s, texts in base["sel"].items():
            got = res["sel"].get(s)
            if got != texts:
                i = next((i for i, (x, y) in enumerate(zip(got or [], texts)) if x != y), None)
                f.append(f"收合的內容和改動前不一樣：{s}（{len(got or [])}／{len(texts)} 個；第 {i} 個：{(got or [''])[i or 0][:80]!r} ≠ {texts[i or 0][:80]!r}）")
        miss = [n[:40] for n in base["notes"] if n not in res.get("notes", [])]
        if miss:
            f.append(f"改動前卡片下方的說明不見了（要在某個 .note 裡一字不差）：{miss}")
        left = list(res.get("sums") or [])
        for s in base["summaries"]:
            s = fx["_sum_renamed"].get(s, s)      # 規定要改的用詞（第二輪合併：標的熱度「看數字」摘要改白話＋金額）
            if s in left:
                left.remove(s)
            else:
                f.append(f"改動前的點開處「{s}」不見了")
        note = f"逐字比對 {len(base['sel'])} 區塊＋{len(base['notes'])} 段說明＋{len(base['summaries'])} 個點開處"
    return f, note


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    chrome = T.find_chrome()
    if not chrome:
        print("SKIP：找不到無頭 Chromium")
        return 2
    local, pub = root / "dashboard.html", root / "docs" / "index.html"
    if not local.exists() or not pub.exists():
        print("SKIP：沒有建好的 dashboard.html 或 docs/index.html（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    fx = json.loads(gzip.decompress(FIX.read_bytes()).decode("utf-8"))
    cj = json.loads((root / "docs" / "data" / "cot.json").read_text(encoding="utf-8"))
    hj = json.loads((root / "docs" / "data" / "hfagg.json").read_text(encoding="utf-8"))
    fx["_head_want"] = head_want(cj)
    hf_take, fx["_hf_vals"] = hf_want(hj)
    fx["_hf_q"] = hj.get("latest_q")
    HF_PLAIN = {"equity": "股市＝股票本身，加上跟著股價漲跌的合約。", "bonds": "債市＝美國和外國政府的債券，加上公司債這類借錢給別人的債券。", "fx": "匯市＝換外幣的合約和外幣存款。"}
    fx["_hf_notes"] = {m["id"]: (HF_PLAIN[m["id"]], m["note"]) for m in hj["markets"] if m["id"] in HF_PLAIN and m.get("note")}
    fx["_takes_want"] = {"和過去 3 年比，大戶現在": heat_want(cj), "全美國的對沖基金": hf_take, f"{cj['normal']['years'][0]['y']} 年以來": normal_want(cj),
                         "股市大跌的時候": crisis_want(cj), "大戶都擠到同一邊之後": test_want(cj)}
    fx["_takes_lead"] = {f"{cj['normal']['years'][0]['y']} 年以來": f"這 {len(cj['normal']['years'])} 年來：", "股市大跌的時候": f"過去 {cj['crisis_summary']['n']} 次中型下跌："}
    fx["_heat_dirs"] = sorted(("flat" if not _fin(x.get("npct")) or float(f"{abs(x['npct']):.1f}") == 0 else "up" if x["npct"] > 0 else "dn") for x in cj["now"]
                              if _fin(x.get("pct")) and (x["pct"] >= 90 or x["pct"] <= 10))
    T0 = cj["test"]
    fx["_ans_want"] = f"不嚴格算的話有 {jsnum(T0['n_raw05'])} 種看起來有效，但純靠運氣本來就會出現大約 {jsnum(T0['expect05'])} 種。"
    fx["_keeps_want"] = keeps_want(cj)
    ffr = next((x for x in cj["now"] if x["id"] == "ff"), None)
    fx["_ff_real"] = None
    if ffr and _fin(ffr.get("npct")) and _fin(ffr.get("pct")):
        if float(f"{abs(ffr['npct']):.1f}") == 0:
            fx["_ff_real"] = "賭漲賭跌差不多"
        else:
            side = "賭短期利率跌" if ffr["npct"] > 0 else "賭短期利率漲"
            fx["_ff_real"] = f"{side}的多" if (ffr["pct"] >= 50) == (ffr["npct"] > 0) else f"仍是{side}的多"
    # 改動前的點開處摘要裡，有規定要改用詞的（只列這裡，其餘仍逐字比）：標的熱度「看數字」摘要（白話、原名在括號；有金額欄才寫金額）
    has_usd = bool(cj.get("usd")) and bool(cj["weekly"].get("usd")) and any("usd" in x for x in cj["now"])
    fx["_sum_renamed"] = {f"看數字：{len(cj['now'])} 個標的的淨部位、百分位、近 13 週、資產管理":
                          f"看數字：{len(cj['now'])} 個標的的賭漲減賭跌（淨部位）、{'金額（億美元）、' if has_usd else ''}和自己 3 年比（百分位）、近 13 週變化、大型基金（資產管理）"}
    sels = sorted({s for v in fx["w"].values() for s in v["sel"]})
    probe = PROBE.replace("__SELS__", json.dumps(sels, ensure_ascii=False)).replace("__TERMS__", json.dumps(TERMS, ensure_ascii=False))
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_plain_"))
    results, srv = [], None
    try:
        site = tmp / "site"
        shutil.copytree(root / "docs", site)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(T._Quiet, directory=str(site)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        src_local, src_pub = local.read_text(encoding="utf-8"), pub.read_text(encoding="utf-8")
        for mode in ("file", "http"):
            for theme in THEMES:
                if mode == "file":
                    page = tmp / f"local_{theme}.html"
                    page.write_text(T.inject(src_local, theme, probe), encoding="utf-8")
                    url = page.as_uri()
                else:
                    page = site / f"probe_{theme}.html"
                    page.write_text(T.inject(src_pub, theme, probe), encoding="utf-8")
                    url = f"http://127.0.0.1:{port}/{page.name}"
                for w, hgt in SIZES:
                    name = f"{mode} {w}×{hgt} {theme}"
                    res, err = run_chrome(chrome, url, w, hgt, tmp / f"prof_{mode}_{theme}_{w}")
                    if res is None:
                        results.append((name, ["瀏覽器沒有回傳探針結果：" + (err or "")]))
                        print(f"  FAIL {name}：沒有結果 {err}")
                        continue
                    f, note = judge(res, w, theme, fx)
                    results.append((name, f))
                    print(("  PASS " if not f else "  FAIL ") + f"{name}：單元 {len(res.get('unit') or [])} 項、常駐 {len(res.get('keep') or [])} 句、進階 {len(res.get('adv') or [])} 個、"
                          f"現在 {len(res.get('takes') or [])} 句、圖上緣 {res.get('chartTop')}／視窗 {res['ih']}、頁寬 {res['sw']}／{res['cw']}；{note}" + ("" if not f else "  ← " + "；".join(f)))
    finally:
        if srv:
            srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [n for n, f in results if f]
    if bad:
        print(f"PLAIN COT WEB TEST FAILED（{len(bad)}／{len(results)}）：{bad}")
        return 1
    print(f"PLAIN COT WEB TEST PASSED（{len(results)} 項：file／http × 390／1280 × 亮／暗）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
