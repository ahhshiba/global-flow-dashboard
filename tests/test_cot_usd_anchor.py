#!/usr/bin/env python3
"""「熱錢部位」金額（億美元）的獨立錨點（2026-12-06，規格 Z 第 6 點）。

為什麼要有這支：python3 -m gfd.cot --selftest 用的是合成資料，網頁測試的期望值又是從 data/cot/site.json 算出來的——
gfd/cot_usd.py 的規模表或換算寫錯、site.json 跟著錯時，兩邊都會一起綠。這支測試不 import gfd（不借用被測的程式），只用標準庫，
從 data/raw/cot/ 的 CFTC 原始壓縮檔與價格快取（data/raw/daily_cascade.json、data/raw/detail.json、data/raw/cot/usd_px.json）
自己把每週四個市場、兩個口徑的金額重算一遍，再和 data/cot/site.json 比到小數 1 位。

寫法刻意和 gfd/cot_usd.py 不同，只共用文件（網頁「怎麼算」與 README）上寫明的規則：
  - 合約規模：這裡是「合約代碼 × 日期區間 → 一口多少」的手寫表（查交易所合約規格寫的），不看原始檔的合約單位欄；
    被測的程式則是照原始檔每一列的合約單位欄文字查表。兩條路對同一週算出不同數字＝其中一邊錯。
  - 一口的美元值＝數量 × 部位日當天或之前最近一個收盤（往前最多 7 個日曆日；之後的價格不用；價格還沒更新到部位日就當成沒有）；
    債券與利率期貨用面額、不乘價格。
  - 市場合計＝那一週有部位資料的標的金額相加（美元指數、VIX 反向）；有部位資料的標的不到一半不算；有一個算不出金額就整個市場留空；
    364 天內出現過、這一週卻沒被公布的標的：上一次金額（絕對值）≤ 其他標的金額絕對值合計的 5% 當成 0，否則整個市場留空。
  - 已知壞價格不用：Yahoo 的歐元與日圓匯率 2008 年每月 8 日（8 月除外）。
  - 長歷史日線（一週重抓一次）最後一天之後，用每天更新的日線（同一個 Yahoo 代碼）接上：兩份最近 30 個重疊的收盤至少 5 天、
    都差不到 0.1% 才接；週末的列不收。

比對內容：
  (a) 最近一週＋抽 5 週（2008-09-16、2011-08-09、2015-08-25、2020-03-17、2023-03-14）× 四個市場 × 兩個口徑，逐一列出；
      大型投機客口徑另外抽 1998-10-06、2002-07-23（外匯那時還沒有匯率，應該是空的）。
  (b) 全部的週（對沖基金口徑 2006-06 起、大型投機客口徑 1995 起）逐週比：數字差 ≤ 0.05 億美元、該空的要空。
  (c) 各市場金額的第一週、標的熱度表每一列的金額、債券拆成聯邦基金／美債期貨兩條。
  (d) 一份小 golden（不靠被測程式也不靠 site.json）：幾個日子「一口值多少美元」的已知合理值（例：2020-03-17 S&P 500 收 2,529.19 →
      E-mini 一口 126,459.5 美元），與最近一週每個標的一口的數量級。改了規則或價格快取壞掉時這裡會失敗。
  (e) 限制說明（網站資料的 usd.caveats／usd.rules）裡寫死的事實，從原始檔與價格快取自己算一遍再對：羅素 2000 換交易所那幾週
      「沒算進來的那一邊」有多少（例子裡的數字、其餘各週都不到 12 億美元、同時掛牌的月份）、外匯現貨匯率各幣別從哪個月起有、
      2008-08-19 那一週留空的是外匯與股票。
  (f) 2026-12-07 第二輪：限制說明裡「對沖基金口徑的羅素 2000 只算迷你合約，不含大合約…」那一句是寫死的（gfd/cot_usd.py 的 RTY_BIG_NOTE／RTY_BIG_DAY），
      句子裡的每個數字從原始檔重算：芝商所大合約（239741）與洲際交易所大合約（239777）在金融期貨報告裡的槓桿基金淨口數 × 500 美元 × 部位日的羅素 2000 收盤，
      各自絕對值最大的那一週（日期與金額）、有資料的起訖、芝商所那段是不是每一週都有部位；對沖基金口徑真的沒算、大型投機客口徑真的有算芝商所那個；
      網站資料涵蓋那段期間時，usd.caveats 必須恰好有這一句。

用法：python3 tests/test_cot_usd_anchor.py [--root 專案根目錄] [--require]（只讀檔，不連網，不寫任何檔案）
結束碼：0 全部相符，或資料不在而跳過（乾淨 checkout 沒有 data/；會印出「跳過」與原因）；1 有不符；加 --require 時資料不在回 2。
"""
import argparse
import bisect
import csv
import datetime as dt
import io
import json
import math
import pathlib
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
YI = 1e8                       # 億美元
TOL = 0.05 + 1e-9              # 小數 1 位：差不超過半個顯示單位
STALE_DAYS = 7
MEMBER_DAYS = 364
SMALL_SHARE = 0.05
LEGACY_SINCE = "1995-01-01"
SAMPLE_WEEKS = ["2008-09-16", "2011-08-09", "2015-08-25", "2020-03-17", "2023-03-14"]
SAMPLE_LONG_EXTRA = ["1998-10-06", "2002-07-23"]

GROUPS = [
    ("fx", "外匯", ["eur", "jpy", "gbp", "chf", "aud", "cad", "mxn", "dxy"]),
    ("bond", "債券", ["ust2", "ust5", "ust10", "tbond", "ultra", "ff"]),
    ("equity", "股票", ["es", "nq", "rty", "nk", "vix"]),
    ("commodity", "商品", ["wti", "ng", "gold", "silver", "copper", "corn", "soy", "wheat"]),
]
REVERSED = {"dxy", "vix"}      # 算進市場合計時方向反過來
DISAGG = {"wti", "ng", "gold", "silver", "copper", "corn", "soy", "wheat"}    # 商品在分類報告（管理資金），其他在金融期貨報告（槓桿基金）

# 對沖基金口徑：標的 → [(合約代碼, 起, 迄)]
HEDGE = {
    "eur": [("099741", None, None)], "jpy": [("097741", None, None)], "gbp": [("096742", None, None)], "chf": [("092741", None, None)],
    "aud": [("232741", None, None)], "cad": [("090741", None, None)], "mxn": [("095741", None, None)], "dxy": [("098662", None, None)],
    "ust2": [("042601", None, None)], "ust5": [("044601", None, None)], "ust10": [("043602", None, None)], "tbond": [("020601", None, None)],
    "ultra": [("020604", None, None)], "ff": [("045601", None, None)],
    "es": [("13874A", None, None)], "nq": [("209742", None, None)],
    "rty": [("239742", None, "2008-09-09"), ("23977A", "2008-09-16", "2017-09-05"), ("239742", "2017-09-12", None)],
    "nk": [("240743", None, None)], "vix": [("1170E1", None, None)],
    "wti": [("067651", None, None)], "ng": [("023651", None, None)], "gold": [("088691", None, None)], "silver": [("084691", None, None)],
    "copper": [("085692", None, None)], "corn": [("002602", None, None)], "soy": [("005602", None, None)], "wheat": [("001612", None, None)],
}
# 大型投機客口徑：同一個標的可以同時有大合約與迷你合約（各用各的規模）
SPEC = dict(HEDGE)
SPEC.update({
    "eur": [("094741", None, "1998-12-29"), ("099741", "1999-01-05", None)],
    "es": [("138741", None, None), ("13874A", None, None)],
    "nq": [("209741", None, None), ("209742", None, None)],
    "rty": [("239741", None, "2008-09-09"), ("239742", None, "2008-09-09"), ("23977A", "2008-09-16", "2017-09-05"), ("239742", "2017-09-12", None)],
    "nk": [("240741", None, "2004-11-23"), ("240743", "2004-11-30", None)],
    "corn": [("002601", None, "1997-12-30"), ("002602", "1998-01-06", None)],
    "soy": [("005601", None, "1997-12-30"), ("005602", "1998-01-06", None)],
    "wheat": [("001611", None, "1997-12-30"), ("001612", "1998-01-06", None)],
})

BAD_CLOSES = {(s, "2008-%02d-08" % m) for s in ("EURUSD=X", "JPY=X") for m in range(1, 13) if m != 8}
FROM_SYSTEM = ["JPY=X", "DX-Y.NYB", "^GSPC", "^NDX", "^N225", "^VIX", "CL=F", "NG=F", "GC=F", "SI=F", "HG=F", "ZC=F", "ZS=F", "KE=F"]
FROM_OWN = ["EURUSD=X", "GBPUSD=X", "AUDUSD=X", "CHF=X", "CAD=X", "MXN=X", "^RUT"]
DAILY_ITEM = {"JPY=X": "fx_usdjpy", "DX-Y.NYB": "fx_dxy", "^GSPC": "eq_spx", "^NDX": "eq_ndx", "^N225": "eq_n225", "^VIX": "v_vix",
              "CL=F": "c_wti", "NG=F": "c_natgas", "GC=F": "c_gold", "SI=F": "c_silver", "HG=F": "c_copper", "ZC=F": "c_maize",
              "ZS=F": "c_soy", "KE=F": "c_wheat"}


class NoData(RuntimeError):
    """沒有辦法測（缺檔、讀不出來）。"""


# ───────────────────────── 價格 ─────────────────────────

class Closes:
    def __init__(self):
        self.s = {}

    def add(self, sym, days, vals, after=""):
        dd, vv = [], []
        for d, v in zip(days, vals):
            if d <= after or (sym, d) in BAD_CLOSES:
                continue
            if not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
                continue
            dd.append(d), vv.append(float(v))
        if dd:
            self.s[sym] = (dd, vv)

    def at(self, sym, day):
        """部位日當天或之前最近一個收盤；沒有、離部位日超過 7 個日曆日、或這條價格還沒更新到部位日（最後一個收盤比部位日早）＝None。"""
        got = self.s.get(sym)
        if not got or got[0][-1] < day:
            return None
        k = bisect.bisect_right(got[0], day)
        if k == 0:
            return None
        if (dt.date.fromisoformat(day) - dt.date.fromisoformat(got[0][k - 1])).days > STALE_DAYS:
            return None
        return got[1][k - 1]


def read_closes(root):
    px = Closes()
    try:
        sysd = json.loads((root / "data" / "raw" / "daily_cascade.json").read_text(encoding="utf-8"))["series"]
        own = json.loads((root / "data" / "raw" / "cot" / "usd_px.json").read_text(encoding="utf-8"))["series"]
    except (OSError, ValueError, KeyError) as e:
        raise NoData(f"價格快取讀不出來：{e!r}") from None
    try:
        recent = json.loads((root / "data" / "raw" / "detail.json").read_text(encoding="utf-8")).get("items") or {}
    except (OSError, ValueError, AttributeError):
        recent = {}                                   # 沒有每天更新的日線：只用長歷史
    day0 = dt.date(1970, 1, 1).toordinal()
    for sym in FROM_SYSTEM:
        rec = sysd.get(sym)
        if not rec:
            continue
        px.add(sym, rec["dates"], rec["closes"], after=(rec.get("proxy") or {}).get("until") or "")       # 代理價接上的那段不用
        got = px.s.get(sym)
        it = recent.get(DAILY_ITEM[sym]) or {}
        if not got or it.get("src") != "Yahoo Finance " + sym or not it.get("d"):
            continue
        near = {}
        for n, v in zip(it["d"][0], it["d"][1]):
            if isinstance(v, (int, float)) and math.isfinite(v) and v > 0:
                near[dt.date.fromordinal(day0 + int(n)).isoformat()] = float(v)
        both = [(got[1][k], near[got[0][k]]) for k in range(max(0, len(got[0]) - 30), len(got[0])) if got[0][k] in near]
        if len(both) < 5 or any(abs(b / a - 1) > 0.001 for a, b in both):
            continue                                  # 對不上：不接
        end = got[0][-1]
        for d in sorted(near):
            if d > end and dt.date.fromisoformat(d).weekday() < 5 and (sym, d) not in BAD_CLOSES:
                got[0].append(d), got[1].append(near[d])
    for sym in FROM_OWN:
        rec = own.get(sym)
        if rec:
            px.add(sym, rec["dates"], rec["closes"])
    return px


# ───────────────────────── 一口值多少美元（手寫的合約規格表：代碼 × 日期） ─────────────────────────

def one_lot(code, day, px):
    """回傳美元，算不出來＝None。"""
    def times(qty, sym):
        p = px.at(sym, day)
        return None if p is None else qty * p

    def over(qty, sym):
        p = px.at(sym, day)
        return None if p is None else qty / p
    # 外匯（CME）
    if code == "099741":
        return times(125_000, "EURUSD=X")
    if code == "094741":
        return None                                   # 德國馬克：沒有匯率
    if code == "097741":
        return over(12_500_000, "JPY=X")
    if code == "096742":
        return times(62_500, "GBPUSD=X")
    if code == "092741":
        return over(125_000, "CHF=X")
    if code == "232741":
        return times(100_000, "AUDUSD=X")
    if code == "090741":
        return over(100_000, "CAD=X")
    if code == "095741":
        return over(500_000, "MXN=X")
    if code == "098662":
        return times(1_000, "DX-Y.NYB")               # ICE 美元指數：指數 × 1,000 美元
    # 債券／利率（CBOT）：面額
    if code == "042601":
        return 200_000.0
    if code in ("044601", "043602", "020601", "020604"):
        return 100_000.0
    if code == "045601":
        return 5_000_000.0
    # 股價指數
    if code == "13874A":
        return times(50, "^GSPC")
    if code == "138741":
        return times(500 if day <= "1997-10-28" else 250, "^GSPC")       # 大合約 1997-11 起乘數由 500 改 250 美元
    if code == "209742":
        return times(20, "^NDX")
    if code == "209741":
        return times(100, "^NDX")
    if code == "239742":
        return times(100 if day <= "2008-09-16" else 50, "^RUT")         # CME E-mini 羅素：2008 以前 100 美元（原始檔最後一列 2008-09-16），2017-08 重新掛牌後 50 美元
    if code == "23977A":
        return times(100 if day < "2016-12-06" else 50, "^RUT")          # ICE 羅素 mini：2016-12 起 50 美元
    if code in ("239741", "239777"):
        return times(500, "^RUT")                     # 大合約：芝商所 239741（到 2008-09）、洲際交易所 239777（2008-09～12），都是指數 × 500 美元
    if code == "240743":
        n = px.at("^N225", day)
        y = px.at("JPY=X", day)
        return None if n is None or y is None else 500 * n / y           # 日圓計價：指數 × 500 日圓 → 美元
    if code == "240741":
        return times(5, "^N225")
    if code == "1170E1":
        return times(1_000, "^VIX")
    # 商品
    if code == "067651":
        return times(1_000, "CL=F")
    if code == "023651":
        return times(10_000, "NG=F")
    if code == "088691":
        return times(100, "GC=F")
    if code == "084691":
        return times(5_000, "SI=F")
    if code == "085692":
        return times(25_000, "HG=F")
    if code == "002602":
        return times(5_000 / 100.0, "ZC=F")           # 美分／蒲式耳
    if code == "005602":
        return times(5_000 / 100.0, "ZS=F")
    if code == "001612":
        return times(5_000 / 100.0, "KE=F")
    if code in ("002601", "005601", "001611"):
        # 1997 年底以前的穀物舊代碼：原始檔的部位單位是千蒲式耳。那時沒有價格快取；真的有價格的話一樣是 1,000 蒲式耳 × 美分 ÷ 100。
        sym = {"002601": "ZC=F", "005601": "ZS=F", "001611": "KE=F"}[code]
        return times(1_000 / 100.0, sym)
    raise KeyError(code)


# ───────────────────────── CFTC 原始檔 ─────────────────────────

def _num(s):
    t = (s or "").strip().replace(",", "")
    if t in ("", ".", "-"):
        return None
    try:
        return int(float(t))
    except ValueError:
        return None


def _rows(path, code_col, wanted):
    """一個 zip 裡清單內合約的列：yield (欄名→位置, 列)。"""
    try:
        z = zipfile.ZipFile(io.BytesIO(path.read_bytes()))
    except (OSError, zipfile.BadZipFile) as e:
        raise NoData(f"{path.name} 讀不出來：{e!r}") from None
    for nm in z.namelist():
        with z.open(nm) as f:
            rd = csv.reader(io.TextIOWrapper(f, encoding="latin-1", newline=""))
            head = [h.strip() for h in next(rd, [])]
            col = {h: k for k, h in enumerate(head)}
            if code_col not in col:
                continue
            kc = col[code_col]
            for row in rd:
                if len(row) > kc and row[kc].strip() in wanted:
                    yield col, row


def read_hedge(cot):
    """對沖基金口徑：{種類: {(代碼, 部位日): 淨口數或 None（那一列沒有未平倉量或多空）}}。"""
    wanted = {c for legs in HEDGE.values() for c, _, _ in legs}
    out = {"fin": {}, "dis": {}}
    names = {"fin": ["fin_fut_txt_2006_2016.zip"] + sorted(p.name for p in cot.glob("fut_fin_txt_*.zip")),
             "dis": ["fut_disagg_txt_hist_2006_2016.zip"] + sorted(p.name for p in cot.glob("fut_disagg_txt_2*.zip"))}
    who = {"fin": ("Lev_Money_Positions_Long_All", "Lev_Money_Positions_Short_All"), "dis": ("M_Money_Positions_Long_All", "M_Money_Positions_Short_All")}
    for kind in ("fin", "dis"):
        for name in names[kind]:
            p = cot / name
            if not p.exists():
                continue
            for col, row in _rows(p, "CFTC_Contract_Market_Code", wanted):
                d = row[col["As_of_Date_In_Form_YYMMDD"]].strip()
                if len(d) != 6 or not d.isdigit():
                    continue
                day = "20%s-%s-%s" % (d[:2], d[2:4], d[4:])
                oi, lg, sh = (_num(row[col[k]]) for k in ("Open_Interest_All",) + who[kind])
                out[kind][(row[col["CFTC_Contract_Market_Code"]].strip(), day)] = (lg - sh) if oi and lg is not None and sh is not None else None
    return out


BIG_RTY = {"239741": "芝商所", "239777": "洲際交易所"}       # 羅素 2000 的大合約（指數 × 500 美元）：對沖基金口徑不算（HEDGE 的 rty 只有迷你合約）


def read_big_rty(cot):
    """金融期貨報告裡羅素 2000 大合約的槓桿基金淨口數：{代碼: {部位日: 淨口數或 None}}。另外讀一遍原始檔，不經 read_hedge（它只收 HEDGE 表裡的代碼）。"""
    out = {c: {} for c in BIG_RTY}
    for name in ["fin_fut_txt_2006_2016.zip"] + sorted(p.name for p in cot.glob("fut_fin_txt_*.zip")):
        p = cot / name
        if not p.exists():
            continue
        for col, row in _rows(p, "CFTC_Contract_Market_Code", set(BIG_RTY)):
            d = row[col["As_of_Date_In_Form_YYMMDD"]].strip()
            if len(d) != 6 or not d.isdigit():
                continue
            oi, lg, sh = (_num(row[col[k]]) for k in ("Open_Interest_All", "Lev_Money_Positions_Long_All", "Lev_Money_Positions_Short_All"))
            out[row[col["CFTC_Contract_Market_Code"]].strip()]["20%s-%s-%s" % (d[:2], d[2:4], d[4:])] = (lg - sh) if oi and lg is not None and sh is not None else None
    return out


def read_spec(cot):
    """大型投機客口徑（舊格式的非商業）：{(代碼, 部位日): 淨口數或 None}。"""
    wanted = {c for legs in SPEC.values() for c, _, _ in legs}
    out = {}
    for name in ["deacot1986_2016.zip"] + sorted(p.name for p in cot.glob("deacot2*.zip")):
        p = cot / name
        if not p.exists():
            continue
        for col, row in _rows(p, "CFTC Contract Market Code", wanted):
            if len(row) < len(col):
                continue
            day = row[col["As of Date in Form YYYY-MM-DD"]].strip()[:10]
            if len(day) != 10 or day < LEGACY_SINCE:
                continue
            oi = _num(row[col["Open Interest (All)"]])
            lg = _num(row[col["Noncommercial Positions-Long (All)"]])
            sh = _num(row[col["Noncommercial Positions-Short (All)"]])
            out[(row[col["CFTC Contract Market Code"]].strip(), day)] = (lg - sh) if oi and lg is not None and sh is not None else None
    return out


def _within(day, a, b):
    return (a is None or day >= a) and (b is None or day <= b)


def positions(legs_of, pick):
    """{標的: {部位日: [(代碼, 淨口數)]}}＋出現過的所有部位日。pick(標的)→{(代碼, 日): 淨口數或 None}。"""
    pos, days = {}, set()
    for iid, legs in legs_of.items():
        src = pick(iid)
        by_day = {}
        for (code, day), net in src.items():
            for c, a, b in legs:
                if c == code and _within(day, a, b):
                    days.add(day)
                    if net is not None:
                        by_day.setdefault(day, []).append((code, net))
        pos[iid] = by_day
    return pos, days


# ───────────────────────── 金額 ─────────────────────────

def amounts(pos, px):
    """{標的: {部位日: 美元（原始方向）或 None}}。"""
    out = {}
    for iid, by_day in pos.items():
        m = {}
        for day, lots in by_day.items():
            tot = 0.0
            for code, net in lots:
                v = one_lot(code, day, px)
                if v is None:
                    tot = None
                    break
                tot += net * v
            m[day] = tot
        out[iid] = m
    return out


def market_totals(amt, days):
    """{市場: {部位日: 美元或 None}}。"""
    out = {}
    for mk, _name, ids in GROUPS:
        need = max(2, math.ceil(len(ids) / 2))
        last = {}                                    # 標的 → 上一次有部位資料的日子
        res = {}
        for day in days:
            here = [k for k in ids if day in amt[k]]
            val = None
            if len(here) >= need and all(amt[k][day] is not None for k in here):
                gross = sum(abs(amt[k][day]) for k in here)
                today = dt.date.fromisoformat(day)
                blocked = False
                for k in ids:
                    if k in here or k not in last:
                        continue
                    if (today - dt.date.fromisoformat(last[k])).days > MEMBER_DAYS:
                        continue                     # 一年沒出現＝已退出
                    prev = amt[k][last[k]]
                    if prev is None or abs(prev) > SMALL_SHARE * gross:
                        blocked = True
                if not blocked:
                    val = sum((-1 if k in REVERSED else 1) * amt[k][day] for k in here)
            res[day] = val
            for k in here:
                last[k] = day
        out[mk] = res
    return out


def shown(v):
    return None if v is None else round(v / YI, 1)


# ───────────────────────── 主程式 ─────────────────────────

def main():
    ap = argparse.ArgumentParser(description="熱錢部位金額的獨立錨點（不 import gfd）")
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--require", action="store_true", help="資料不在時回 2（預設：印出跳過、回 0）")
    a = ap.parse_args()
    root = pathlib.Path(a.root)
    cot = root / "data" / "raw" / "cot"
    site_p = root / "data" / "cot" / "site.json"

    def skip(why):
        print(f"跳過（沒有測）：{why}")
        print("  這支測試要 data/cot/site.json、data/raw/cot/ 的 CFTC 原始壓縮檔、data/raw/daily_cascade.json 與 data/raw/cot/usd_px.json；"
              "乾淨 checkout 沒有 data/ 時跳過是正常的。")
        return 2 if a.require else 0
    need = [site_p, cot / "fin_fut_txt_2006_2016.zip", cot / "fut_disagg_txt_hist_2006_2016.zip", cot / "deacot1986_2016.zip",
            root / "data" / "raw" / "daily_cascade.json", cot / "usd_px.json"]
    lost = [str(p.relative_to(root)) for p in need if not p.exists()]
    if lost:
        return skip("缺少 " + "、".join(lost))
    try:
        site = json.loads(site_p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return skip(f"data/cot/site.json 讀不出來：{e!r}")
    if "usd" not in site or "usd" not in (site.get("weekly") or {}):
        return skip("data/cot/site.json 還沒有金額（舊版產物；先跑 python3 -m gfd.cot --build）")
    try:
        px = read_closes(root)
        hedge_raw = read_hedge(cot)
        spec_raw = read_spec(cot)
        big_raw = read_big_rty(cot)
    except NoData as e:
        return skip(str(e))

    fails = []

    def ok(cond, msg):
        print(("  OK   " if cond else "  FAIL ") + msg)
        if not cond:
            fails.append(msg)

    # (d) 小 golden：不靠被測程式、不靠 site.json
    print("(d) 一口值多少美元：已知合理值")
    gold = [
        ("13874A", "2008-09-16", 50 * 1213.60, 0.002, "E-mini S&P 500：2008-09-16 S&P 500 收 1,213.60 → 60,680 美元"),
        ("13874A", "2015-08-25", 50 * 1867.61, 0.002, "E-mini S&P 500：2015-08-25 收 1,867.61 → 93,380.5 美元"),
        ("13874A", "2020-03-17", 50 * 2529.19, 0.002, "E-mini S&P 500：2020-03-17 收 2,529.19 → 126,459.5 美元"),
        ("209742", "2020-03-17", 20 * 7473.95, 0.002, "E-mini 那斯達克 100：2020-03-17 收 7,473.95 → 149,479 美元"),
        ("239742", "2020-03-17", 50 * 1106.51, 0.002, "E-mini 羅素 2000：2020-03-17 收 1,106.51 → 55,325.5 美元"),
        ("239741", "2008-03-11", 500 * 673.81, 0.002, "羅素 2000 大合約（芝商所）：2008-03-11 羅素 2000 收 673.81 → 336,905 美元"),
        ("239777", "2008-10-28", 500 * 482.55, 0.002, "羅素 2000 大合約（洲際交易所）：2008-10-28 收 482.55 → 241,275 美元"),
        ("1170E1", "2020-03-17", 1000 * 75.91, 0.002, "VIX 期貨（用現貨指數）：2020-03-17 VIX 收 75.91 → 75,910 美元"),
        ("240743", "2020-03-17", 500 * 17011.53 / 107.0, 0.03, "日經（日圓計價）：17,011.53 × 500 日圓 ÷ 約 107 → 約 7.9 萬美元"),
        ("099741", "2015-08-25", 125000 * 1.15, 0.02, "歐元：2015-08-25 約 1.15 美元 → 約 14.4 萬美元"),
        ("096742", "2008-09-16", 62500 * 1.78, 0.02, "英鎊：2008-09-16 約 1.78 美元 → 約 11.1 萬美元"),
        ("097741", "2020-03-17", 12500000 / 107.0, 0.03, "日圓：2020-03-17 約 107 日圓 → 約 11.7 萬美元"),
        ("092741", "2011-08-09", 125000 / 0.75, 0.05, "瑞郎：2011-08-09 1 美元約 0.72～0.76 瑞郎 → 約 16.7 萬美元"),
        ("232741", "2011-08-09", 100000 * 1.02, 0.03, "澳幣：2011-08-09 約 1.02 美元 → 約 10.2 萬美元"),
        ("090741", "2015-08-25", 100000 / 1.33, 0.02, "加幣：2015-08-25 1 美元約 1.33 加幣 → 約 7.5 萬美元"),
        ("095741", "2020-03-17", 500000 / 22.9, 0.05, "披索：2020-03-17 1 美元約 22～23.5 披索 → 約 2.2 萬美元"),
        ("098662", "2020-03-17", 1000 * 99.58, 0.01, "美元指數：2020-03-17 約 99.6 → 約 9.96 萬美元"),
        ("067651", "2008-09-16", 1000 * 91.15, 0.002, "WTI 原油：2008-09-16 收 91.15 美元／桶 → 91,150 美元"),
        ("023651", "2008-09-16", 10000 * 7.28, 0.02, "天然氣：2008-09-16 約 7.28 美元 → 約 7.3 萬美元"),
        ("088691", "2020-03-17", 100 * 1525.0, 0.01, "黃金：2020-03-17 約 1,525 美元／盎司 → 約 15.25 萬美元"),
        ("088691", "2011-08-09", 100 * 1740.0, 0.01, "黃金：2011-08-09 約 1,740 美元／盎司 → 約 17.4 萬美元"),
        ("084691", "2011-08-09", 5000 * 37.9, 0.02, "白銀：2011-08-09 約 37.9 美元／盎司 → 約 19 萬美元"),
        ("085692", "2015-08-25", 25000 * 2.32, 0.02, "銅：2015-08-25 約 2.32 美元／磅 → 約 5.8 萬美元"),
        ("002602", "2020-03-17", 5000 * 3.44, 0.02, "玉米：2020-03-17 約 344 美分／蒲式耳 → 約 1.72 萬美元（不是 172 萬）"),
        ("005602", "2015-08-25", 5000 * 8.94, 0.02, "黃豆：2015-08-25 約 894 美分／蒲式耳 → 約 4.47 萬美元"),
        ("001612", "2011-08-09", 5000 * 7.63, 0.02, "小麥：2011-08-09 約 763 美分／蒲式耳 → 約 3.8 萬美元"),
        ("042601", "2020-03-17", 200000.0, 0.0, "2 年美債：面額 20 萬美元"),
        ("045601", "2020-03-17", 5000000.0, 0.0, "30 天聯邦基金：面額 500 萬美元"),
    ]
    for code, day, want, tol, msg in gold:
        got = one_lot(code, day, px)
        ok(got is not None and abs(got - want) <= tol * want + 1e-9, f"{msg}（算出 {got:,.1f}）" if got is not None else f"{msg}（算不出來）")

    def compare(tag, name, legs_of, pick, weekly, extra_samples):
        dates = weekly["dates"]
        usd = weekly["usd"]
        pos, days = positions(legs_of, pick)
        ok(sorted(days) == dates, f"{name}：原始檔裡的部位日和網站資料的日期一致（{len(dates)} 週，{dates[0]}～{dates[-1]}）")
        amt = amounts(pos, px)
        tot = market_totals(amt, dates)
        print(f"(a) {name}：最近一週與抽樣週（億美元；左＝這支重算，右＝網站資料）")
        at = {d: i for i, d in enumerate(dates)}
        for day in SAMPLE_WEEKS + extra_samples + [dates[-1]]:
            if day not in at:
                ok(False, f"{name} {day}：抽樣週不在資料裡")
                continue
            for mk, mn, _ids in GROUPS:
                mine, theirs = shown(tot[mk][day]), usd[mk][at[day]]
                same = (mine is None and theirs is None) or (mine is not None and theirs is not None and abs(tot[mk][day] / YI - theirs) <= TOL)
                ok(same, f"{name} {day} {mn}：{mine} ｜ {theirs}")
        print(f"(b) {name}：全部 {len(dates)} 週逐週比")
        for mk, mn, _ids in GROUPS:
            bad, n_val, n_null = [], 0, 0
            for i, day in enumerate(dates):
                mine, theirs = tot[mk][day], usd[mk][i]
                if mine is None and theirs is None:
                    n_null += 1
                elif mine is not None and theirs is not None and abs(mine / YI - theirs) <= TOL:
                    n_val += 1
                else:
                    bad.append((day, shown(mine), theirs))
            ok(not bad and len(usd[mk]) == len(dates),
               f"{name} {mn}：{n_val} 週有金額、{n_null} 週留空，全部相符" if not bad else f"{name} {mn}：{len(bad)} 週不符，前幾個（日, 重算, 網站）{bad[:5]}")
            first = next((d for d in dates if tot[mk][d] is not None), None)
            ok(site["usd"]["first"][tag][mk] == first, f"{name} {mn}：金額第一週 {first}（網站資料 {site['usd']['first'][tag][mk]}）")
        # 債券拆兩條
        bs = (site["usd"].get("bond_split") or {}).get(tag)
        if bs:
            bad = []
            for i, day in enumerate(dates):
                f = amt["ff"].get(day)
                t = tot["bond"][day]
                want_ff = shown(f) if f is not None else None
                want_ust = shown(t - (f or 0.0)) if t is not None else None
                for lab, want, got in (("聯邦基金", want_ff, bs["ff"][i]), ("美債期貨", want_ust, bs["ust"][i])):
                    if (want is None) != (got is None) or (want is not None and abs(want - got) > 0.1 + 1e-9):
                        bad.append((day, lab, want, got))
            ok(not bad, f"{name}：債券拆成聯邦基金／美債期貨兩條，逐週相符" if not bad else f"{name}：債券拆兩條有 {len(bad)} 處不符 {bad[:4]}")
        return pos, amt, tot

    print("對沖基金口徑（金融期貨報告的槓桿基金＋分類報告的管理資金，2006-06 起）")
    pos_h, amt_h, tot_h = compare("tff", "對沖基金口徑", HEDGE, lambda iid: hedge_raw["dis" if iid in DISAGG else "fin"], site["weekly"], [])
    lw = (site.get("long") or {}).get("weekly") or {}
    if "usd" in lw:
        print("大型投機客口徑（舊格式的非商業，1995 起）")
        _pos_s, _amt_s, tot_s = compare("long", "大型投機客口徑", SPEC, lambda iid: spec_raw, lw, SAMPLE_LONG_EXTRA)
    else:
        tot_s = None
        ok(False, "網站資料沒有大型投機客口徑的金額")

    # (c) 標的熱度表：每一列最新一週的金額（原始方向）
    print("(c) 標的熱度表每一列的金額")
    bad = []
    for row in site.get("now") or []:
        v = amt_h[row["id"]].get(row.get("date"))
        mine, theirs = shown(v), row.get("usd")
        if (mine is None) != (theirs is None) or (mine is not None and abs(v / YI - theirs) > TOL):
            bad.append((row["id"], row.get("date"), mine, theirs))
    ok(not bad and len(site.get("now") or []) == 27, "標的熱度表 27 列的金額全部相符" if not bad else f"標的熱度表有 {len(bad)} 列不符 {bad[:5]}")

    # (d) 續：最近一週每個標的一口的數量級（寬鬆，只擋單位錯 100 倍這一類）
    print("(d) 最近一週每個標的一口值多少美元（數量級）")
    latest = site["weekly"]["dates"][-1]
    band = {"eur": (6e4, 2.6e5), "jpy": (4e4, 2.5e5), "gbp": (4e4, 1.8e5), "chf": (5e4, 2.6e5), "aud": (3e4, 1.5e5), "cad": (4e4, 1.5e5),
            "mxn": (8e3, 1.1e5), "dxy": (5e4, 2e5), "es": (5e4, 2e6), "nq": (5e4, 3e6), "rty": (2e4, 6e5), "nk": (3e4, 8e5), "vix": (5e3, 1.5e5),
            "wti": (1e4, 5e5), "ng": (5e3, 3e5), "gold": (5e4, 2e6), "silver": (3e4, 2e6), "copper": (2e4, 6e5), "corn": (5e3, 8e4),
            "soy": (1.5e4, 1.5e5), "wheat": (7.5e3, 1.3e5)}
    for iid, (lo, hi) in band.items():
        lots = pos_h[iid].get(latest)
        if not lots:
            continue                                  # 那一週沒有這個標的（不是這支要抓的事）
        v = one_lot(lots[0][0], latest, px)
        ok(v is not None and lo <= v <= hi, f"{iid} {latest}：一口 {v:,.0f} 美元（合理範圍 {lo:,.0f}～{hi:,.0f}）" if v is not None else f"{iid} {latest}：算不出來")
    eq = tot_h["equity"][latest]
    ok(eq is not None and abs(eq) < 1e12, "對沖基金口徑最近一週股票金額的絕對值小於 1 兆美元（期貨淨部位是幾百到上千億美元的量級，不是幾兆）")

    # (e) 限制說明裡寫死的事實
    print("(e) 限制說明裡的數字（從原始檔與價格快取重算）")
    cav = site["usd"].get("caveats") or []
    rules = site["usd"].get("rules") or []
    note = next((t for t in cav if "羅素 2000 期貨換過" in t), "")
    ok(sum(1 for t in cav if "羅素 2000 期貨換過" in t) == 1 and "2008-09-16" in note and "2017-09-12" in note and "2008-07～09、2017-08～2018-06" in note,
       "限制說明有一句講羅素 2000 換交易所（2008-09-16、2017-09-12；同時掛牌 2008-07～09、2017-08～2018-06）")

    def left_out(legs, raw):
        """{部位日: 那一週沒算進來的羅素合約金額合計（美元）}：代碼在清單裡、那一天卻不在它的起訖區間內的列。"""
        out = {}
        for (code, day), net in raw.items():
            if net is None or not any(c == code for c, _, _ in legs) or any(c == code and _within(day, a, b) for c, a, b in legs):
                continue
            v = one_lot(code, day, px)
            if v is not None:
                out[day] = out.get(day, 0.0) + net * v
        return out

    def signed(v):
        return "{:+,.1f}".format(round(v / YI, 1))
    lo_h = left_out(HEDGE["rty"], hedge_raw["fin"])
    lo_s = left_out(SPEC["rty"], spec_raw)
    for name, day, tot, lo in (("對沖基金口徑", "2017-09-12", tot_h, lo_h), ("大型投機客口徑", "2008-09-16", tot_s, lo_s), ("大型投機客口徑", "2017-09-12", tot_s, lo_s)):
        t = (tot or {}).get("equity", {}).get(day)
        if t is None or day not in lo:
            ok(False, f"{name} {day}：算不出羅素 2000 換交易所那一週的例子")
            continue
        want = f"{day} 股票合計寫 {signed(t)}、都算進來約 {signed(t + lo[day])}"
        ok(want in note, f"{name} {want}（沒算進來的那一邊 {lo[day] / YI:+.1f} 億美元）——限制說明裡是同樣的數字")
    for name, lo, shown_days in (("對沖基金口徑", lo_h, {"2017-09-12"}), ("大型投機客口徑", lo_s, {"2008-09-16", "2017-09-12"})):
        rest = {d: v for d, v in lo.items() if d not in shown_days}
        if not rest:
            ok(False, f"{name}：原始檔裡找不到羅素 2000 同時掛牌的週")
            continue
        worst = max(rest, key=lambda d: abs(rest[d]))
        ok(abs(rest[worst]) < 12 * YI and "都不到 12 億美元" in note,
           f"{name}：其餘同時掛牌的 {len(rest)} 週，沒算進來的那一邊最多 {abs(rest[worst]) / YI:.1f} 億美元（{worst}）——限制說明寫「都不到 12 億美元」")
        days = sorted(lo)
        ok(all("2008-07" <= d[:7] <= "2008-09" or "2017-08" <= d[:7] <= "2018-06" for d in days),
           f"{name}：同時掛牌的 {len(days)} 週（{days[0]}～{days[-1]}）都落在 2008-07～09 與 2017-08～2018-06")
    by_month = {}
    for zh, sym in (("歐元", "EURUSD=X"), ("日圓", "JPY=X"), ("英鎊", "GBPUSD=X"), ("瑞郎", "CHF=X"), ("澳幣", "AUDUSD=X"), ("加幣", "CAD=X"), ("墨西哥披索", "MXN=X")):
        if sym in px.s:
            by_month.setdefault(px.s[sym][0][0][:7], []).append(zh)
    want = "外匯現貨匯率各幣別起點不同（" + "、".join("／".join(by_month[m]) + " " + m for m in sorted(by_month)) + " 起）"
    ok(len(by_month) > 0 and any(want in t for t in cav), f"限制說明裡的「{want}」＝價格快取裡每個匯率實際的第一個收盤")
    day = "2008-08-19"
    empty = {}
    for tag, tot in (("對沖基金口徑", tot_h), ("大型投機客口徑", tot_s)):          # 用這支自己重算的合計（和網站資料逐週相符已在 (b) 對過）
        if tot and day in tot["fx"]:
            empty[tag] = sorted(mk for mk, _mn, _ids in GROUPS if tot[mk][day] is None)
    ok(len(empty) == 2 and all(v == ["equity", "fx"] for v in empty.values()) and any("2008-08-19" in t and "外匯與股票（日經要換匯）留空" in t for t in rules),
       f"2008-08-19 那一週兩個口徑留空的都是外匯與股票（債券、商品有金額），規則說明也這樣寫（{empty}）")

    # (f) 羅素 2000 大合約那一句（寫死的句子）：每個數字從原始檔重算
    print("(f) 限制說明裡「羅素 2000 只算迷你合約，不含大合約」那一句（從原始檔重算）")
    KEY = "只算迷你合約，不含大合約"
    T = site["weekly"]["dates"]
    big_note = [t for t in cav if KEY in t]
    cme = {d: n for d, n in big_raw["239741"].items() if T[0] <= d <= T[-1]}
    ice = {d: n for d, n in big_raw["239777"].items() if T[0] <= d <= T[-1]}
    if not cme and not ice:
        ok(not big_note, f"原始檔在網站資料的期間（{T[0]}～{T[-1]}）裡沒有羅素 2000 大合約的列，限制說明就不該有這一句（現在 {len(big_note)} 句）")
    else:
        ok(len(big_note) == 1, f"原始檔在網站資料的期間裡有羅素 2000 大合約（芝商所 {len(cme)} 週、洲際交易所 {len(ice)} 週），限制說明要恰好有一句講它（現在 {len(big_note)} 句）")
        note_b = big_note[0] if big_note else ""
        ok(note_b.startswith("對沖基金口徑的羅素 2000 只算迷你合約，不含大合約（指數 × 500 美元）"), "那一句開頭寫明：對沖基金口徑、只算迷你合約、大合約是指數 × 500 美元")

        def biggest(code, rows):
            """絕對值最大的一週：(部位日, 淨口數, 那天的收盤, 美元)；有一週算不出來就回 None。"""
            amt = {}
            for d, n in rows.items():
                v = one_lot(code, d, px)
                if n is None or v is None:
                    return None
                amt[d] = n * v
            d = max(sorted(amt), key=lambda k: abs(amt[k]))
            return d, rows[d], one_lot(code, d, px) / 500, amt[d]
        at = {}
        for code, rows, where in (("239741", cme, "芝商所"), ("239777", ice, "洲際交易所")):
            days = sorted(rows)
            top = biggest(code, rows) if rows else None
            if not top:
                ok(False, f"{where}的大合約（{code}）：原始檔裡沒有列，或有一週算不出金額（缺淨口數或羅素 2000 的收盤）")
                continue
            d, n, close, usd = top
            if code == "239741":
                span = f"芝商所的大合約在 {days[0][:7]}～{days[-1][:7]} 每一週都有部位"
                inside = [x for x in T if days[0] <= x <= days[-1]]
                every = inside == days and all(rows[x] for x in days)
                ok(every and span in note_b, f"芝商所的大合約（{code}）：原始檔 {days[0]}～{days[-1]} 共 {len(days)} 列、網站資料同一段 {len(inside)} 週、淨口數是 0 的 {sum(1 for x in days if not rows[x])} 週"
                   f"——限制說明寫「{span}」")
            else:
                span = f"洲際交易所之後的大合約（{days[0]}～{days[-1]}）"
                ok(span in note_b, f"洲際交易所的大合約（{code}）：原始檔 {days[0]}～{days[-1]} 共 {len(days)} 列——限制說明寫「{span}」")
            want = f"最大的一週約 {usd / YI:+.1f} 億美元（{d}）"
            at[code] = (note_b.find(span), note_b.find(want))
            ok(want in note_b, f"{where}的大合約：絕對值最大的一週 {d}，淨 {n:+,} 口 × 500 美元 × 羅素 2000 收盤 {close:,.2f}＝{usd / YI:+.2f} 億美元——限制說明寫「{want}」")
            # 「沒有算」：對沖基金口徑那一週的股票合計（這支重算的，和網站逐週相符已在 (b) 對過）不含這一筆
            t = tot_h["equity"].get(d)
            ok(t is not None and abs(usd) > TOL * YI and not any(c == code for c, _a, _b in HEDGE["rty"]),
               f"對沖基金口徑 {d} 股票合計 {shown(t)} 億美元不含這一筆（加進去會是 {shown(t + usd) if t is not None else None}）")
        # 句子裡兩段的順序：芝商所的期間 → 它的最大週 → 洲際交易所的期間 → 它的最大週（兩個「最大的一週」不能對調）
        seq = [at.get("239741", (-1, -1))[0], at.get("239741", (-1, -1))[1], at.get("239777", (-1, -1))[0], at.get("239777", (-1, -1))[1]]
        ok(all(x >= 0 for x in seq) and seq == sorted(seq) and note_b.count("最大的一週約") == 2, "句子裡先講芝商所那段與它最大的一週，再講洲際交易所那段與它最大的一週（各一個數字）")
        # 「大型投機客口徑有算芝商所的大合約」：這支的大型投機客口徑把 239741 算進羅素（SPEC），逐週和網站相符（(b)）；而且那幾週它真的有部位
        d0 = (biggest("239741", cme) or [None])[0]
        n_spec = spec_raw.get(("239741", d0)) if d0 else None
        ok(any(c == "239741" for c, _a, _b in SPEC["rty"]) and bool(n_spec) and note_b.endswith("大型投機客口徑有算芝商所的大合約。"),
           f"大型投機客口徑有算芝商所的大合約（{d0} 那一週它在舊格式報告的非商業淨 {n_spec if n_spec is None else format(n_spec, '+,')} 口，算在羅素裡、逐週和網站相符）——限制說明最後一句這樣寫")

    print(("全部相符" if not fails else f"有 {len(fails)} 項不符") + f"（{site_p}）")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
