"""事件研究（Case Study，2026-11-12）：每個 2005 年以後的重大事件一張四段研究表——背景／事前／事件中／事件後——
加上「資料顯示」的事實句與「可以拿去驗證的假說」。給研究團隊每週做一個事件用（成員不是工程師：文字白話、數字先）。

最重要的規則（網頁常駐）：只看出事的案例一定找得到徵兆，所以每個事前訊號都附上它「在其他時候亮過幾次、亮了之後有沒有出事」（基準率），
並且和「平常任一個月」的同一比例並列。

時點（point-in-time）規則：
- 事前段落（pre）只用事件日以前的資料：月資料只用事件所在月份之前的完整月（事件月的月值包含事件之後的日子）；
  日資料只用事件日之前的收盤；事前段落的基準率只用「結果在事件日以前已經揭曉」的月份（亮燈月 t 的 12 個月結果在 t+12 月底揭曉，
  所以 t ≤ 事件月 − 13）；同類事件也只數事件日以前的。selftest 與 --leakcheck 會把事件日之後的資料換成垃圾，事前段落必須一位元都不變。
- 「事後回看」的基準率（用到事件之後的年份）只放在「可以拿去驗證的假說」，明白標示，不混進事前段落。

口徑：
- 觸發訊號＝settings/knowledge/triggers.toml 的 39 個訊號（和沙盤推演、訊號劇本同一套月狀態矩陣：chains.transform＋chains.trigger_mask）。
- 大跌＝亮燈月月底之後 12 個月內，S&P 500 日收盤相對亮燈月月底收盤的最大跌幅 ≥ 15%（簡單報酬）。
- 事件中／事件後的報酬和「事件衝擊」分頁同一口徑（gfd/cascade.py）：基準＝事件日前最後一個收盤；殖利率 bp、VIX 點；
  「平常」＝同一標的全部歷史任意一天起算同樣天數的變動中位數；σ＝事件前 60 個交易日的日波動。唯一的差別：價格顯示簡單報酬 %
  （事件衝擊用對數報酬；大跌時兩者差很多，例 對數 −97% ＝ 簡單 −62%），對數報酬另存在 l<天數> 欄對照；超額＝簡單報酬減掉平常的簡單報酬。
- 事件清單的客觀影響：事件後 60 個交易日內 S&P 500 最大跌幅（簡單報酬）、VIX 最高收盤、美國 10 年殖利率變動。資料庫沒有 MSCI 全球指數，該欄留空。
- 外部影響金額讀 data/casestudy/impacts.json（研究代理整理、附來源；格式見規格 SPEC_impact_research.md）；沒有這個檔就留空、網頁寫「影響金額尚未整理」。

產出：data/casestudy/site.json（網頁的延後載入鍵 casestudy：事件清單＋全部研究表）、data/casestudy/tables/<事件>.json（每個事件一份）。
python3 -m gfd.casestudy --event lehman08 --md   印出 Markdown 版研究表（貼到群組用）
python3 -m gfd.casestudy --selftest              封閉自我測試（合成資料，不讀現行設定、不寫正式 data/）
python3 -m gfd.casestudy --leakcheck lehman      真實資料的偷看檢查（事件日之後換成垃圾，事前段落不變）
python3 -m gfd.casestudy --checkbase <訊號> --event <事件>   基準率手算對照（直接從月狀態矩陣數）
python3 -m gfd.casestudy --mechanism lehman08 --md   雷曼／次貸機制鏈＋超額報酬拆解清單（gfd/csknow.py，settings/knowledge/mechanisms/）
python3 -m gfd.casestudy --institutions --md         10 家機構 20 年策略檔案（gfd/csknow.py，settings/knowledge/institutions.toml）
python3 -m gfd.casestudy --scale --md                11 家規模排名＋橋水輪廓＋波克夏逐年＋四次大跌紀錄（gfd/csknow.py，settings/knowledge/inst_scale.toml 等四份）
"""
import argparse
import bisect
import copy
import datetime as dt
import json
import math
import pathlib
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "casestudy"
IMPACTS = "impacts.json"
SINCE = "2005-01-01"
DEFAULT_EVENT = "lehman"
ALIASES = {"lehman08": "lehman"}
DROP_THR = 15.0           # 「大跌」：12 個月內 S&P 500 最大跌幅 ≥ 15%
OUTCOME_M = 12            # 亮燈後看幾個月
PRE_MONTHS = 12           # 事前段落列幾個月
PRE_AT = (12, 6, 3, 1)    # 關鍵序列：事件前 12、6、3、1 個月（另加事件前最後一個收盤）
PCT_YEARS = 10            # 位階：過去 10 年的百分位
GAP = 3                   # 兩次亮燈間隔 ≤ 3 個月算同一段（和 chains.GAP 相同）
IN_DAYS = 10              # 事件中：前後 10 個交易日
POST_WINDOWS = (10, 21, 42, 63, 126, 252)
POST_LABEL = {10: "10 個交易日", 21: "21 個交易日", 42: "42 個交易日", 63: "3 個月", 126: "6 個月", 252: "12 個月"}
LIST_DAYS = 60            # 事件清單：事件後 60 個交易日
FLOW_WINDOWS = (21, 63, 252)
TIC_AT = (3, 6, 12)
MIN_EPISODES = 5          # 少於 5 段：網頁與假說標「樣本太少」
# 事件中／事件後表格顯示的主要資產（事件衝擊的 43 個標的裡挑非工程師最常看的）；「錢往哪裡跑」用全部價格類標的
CORE = ["^GSPC", "^NDX", "XLF", "^TWII", "^N225", "^HSI", "^GDAXI", "^FTSE", "^TNX", "^IRX", "DX-Y.NYB", "JPY=X",
        "GC=F", "CL=F", "HG=F", "TLT", "HYG", "^VIX"]
DISCLAIMER = "只看出事的案例一定找得到徵兆，所以每個訊號都附上它在沒出事時亮過幾次。"
EXT_NOTE = "外部金額的統計期間與口徑不一（單日、數天、整場危機都有），只能當參考；排序以系統自己算的跌幅為準。"
# 外部影響金額的種類（impacts.json 每筆的 kind）→ 白話標籤
KIND_LABEL = {"market_loss": "市值蒸發", "realized_loss": "已實現損失", "forecast_loss": "預測損失",
              "rescue_outlay": "紓困或支出（不是損失）", "exposure": "暴露規模（不是損失）", "gain": "增加", "other": "其他"}
# 月資料公布延遲：月均價／央行月資料（config.AVERAGED_SERIES）與政策利率，事件日在當月前 LAG_DAYS 天內時，前一個月的值當時多半還沒公布 → 再往前一個月
LAG_DAYS = 5
# 日資料壞值（單日尖刺）：價格類標的某天相對前一天、後一天都反向跳 ≥ SPIKE（簡單報酬），而且前一天與後一天彼此差 < SPIKE_NEAR
# → 視為壞值，改用前一個有效收盤。只用在事件中／事件後／清單（用到事件日之後的資料本來就允許）；事前段落用原始資料（判斷要看後一天，會碰到事件日之後）。
SPIKE, SPIKE_NEAR = 0.15, 0.05
# 規則抓到、但查證是真的行情（不換）
SPIKE_REAL = {("NG=F", "2018-11-14"): "2018-11-14 天然氣期貨軋空單日 +18%、隔天 −16.5%，是真的行情"}
# 規則抓不到、但查證是壞值（換）：同日台股加權 ±0.0%、同集團台塑 +1.4%，只有它 −8.2% 隔天 +9.9% 回原價
SPIKE_BAD = {("6505.TW", "2018-03-21"): "台塑化單日 −8.2%、隔天 +9.9% 回原價；同日加權指數 +0.0%、台塑 +1.4%，判定為壞值"}
STOCK_SUFFIX = (".TW", ".TWO", ".HK", ".T")


def r(v, nd=2):
    if v is None:
        return None
    v = float(v)
    return round(v, nd) if math.isfinite(v) else None


# ───────────────────────── 日資料工具 ─────────────────────────

def unit_of(sym):
    """和 cascade._unit 相同：殖利率 bp、VIX 點、其他 %。"""
    return "bp" if sym in ("^TNX", "^IRX") else "pt" if sym == "^VIX" else "%"


def change(c, i, j, unit):
    """和 cascade._change 相同口徑：c[i] → c[j] 的變動（% 是對數報酬）。"""
    if i < 0 or j < 0 or i >= len(c) or j >= len(c):
        return None
    a, b = c[i], c[j]
    if not (math.isfinite(a) and math.isfinite(b)):
        return None
    if unit == "%" and (a <= 0 or b <= 0):
        return None
    if unit == "bp":
        return (b - a) * 100
    if unit == "pt":
        return b - a
    return 100 * math.log(b / a)


def simple(v, unit):
    """對數報酬 % → 簡單報酬 %（網頁與 Markdown 給非工程師看，用簡單報酬：對數 −97% 其實是跌 62%）；bp／點不變。"""
    if v is None or unit != "%":
        return v
    return 100 * (math.exp(v / 100) - 1)


def idx_before(dates, day):
    """day 之前（不含當天）最後一個收盤的位置；沒有 → -1。"""
    return bisect.bisect_left(dates, day) - 1


def add_months(day, k):
    """day（date）加 k 個月（負數＝往前），日數超過該月天數時取月底。"""
    y, m = day.year, day.month + k
    while m <= 0:
        y, m = y - 1, m + 12
    while m > 12:
        y, m = y + 1, m - 12
    nd = [31, 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return dt.date(y, m, min(day.day, nd))


def month_add(m, k):
    y, mo = int(m[:4]), int(m[5:7]) + k
    while mo <= 0:
        y, mo = y - 1, mo + 12
    while mo > 12:
        y, mo = y + 1, mo - 12
    return f"{y:04d}-{mo:02d}"


def despike(sym, dates, c):
    """價格類日收盤的單日尖刺 → 用前一個有效收盤取代（規則見 SPIKE）。回傳 (新陣列, [修正紀錄])。"""
    c = c.copy()
    fixes = []
    n = len(c)
    for i in range(1, n):
        a, b = c[i - 1], c[i]
        x = c[i + 1] if i + 1 < n else np.nan
        key = (sym, dates[i])
        bad = key in SPIKE_BAD
        if not bad and key not in SPIKE_REAL and all(math.isfinite(v) and v > 0 for v in (a, b, x)):
            u, v = b / a - 1, x / b - 1
            bad = abs(u) >= SPIKE and abs(v) >= SPIKE and u * v < 0 and abs(x / a - 1) < SPIKE_NEAR
        if bad and math.isfinite(a):
            fixes.append(dict(id=sym, date=dates[i], was=r(float(b), 4), now=r(float(a), 4),
                              jump=r(100 * (b / a - 1), 1), back=r(100 * (x / b - 1), 1) if math.isfinite(x) else None,
                              why=SPIKE_BAD.get(key) or f"前後一天都反向跳 ≥ {SPIKE * 100:.0f}%"))
            c[i] = a
    return c, fixes


def _rec(daily, sym, clean=False):
    rec = daily.get(sym)
    if not rec:
        return None
    c = np.asarray(rec["closes"], dtype=float)
    fixes = []
    if clean and unit_of(sym) == "%":
        c, fixes = despike(sym, rec["dates"], c)
    for f in fixes:
        f["name"] = rec.get("name", sym)
    return dict(name=rec.get("name", sym), dates=rec["dates"], c=c, proxy=rec.get("proxy"), fixes=fixes)


def derived_daily(daily):
    """關鍵序列用的衍生日資料：殖利率曲線（10 年 − 3 個月，百分點）、信用（高收益債減長債的 63 日對數報酬差，百分點）。
    每一天只用到那天（含）以前的收盤。"""
    out = {}
    t, i = daily.get("^TNX"), daily.get("^IRX")
    if t and i:
        im = dict(zip(i["dates"], i["closes"]))
        ds = [d for d in t["dates"] if d in im]
        tm = dict(zip(t["dates"], t["closes"]))
        out["curve"] = dict(dates=ds, closes=[(tm[d] - im[d]) if tm[d] is not None and im[d] is not None else None for d in ds])
    h, l = daily.get("HYG"), daily.get("TLT")
    if h and l:
        lm = dict(zip(l["dates"], l["closes"]))
        ds = [d for d in h["dates"] if d in lm]
        hc = np.array([np.nan if v is None else v for v in (dict(zip(h["dates"], h["closes"]))[d] for d in ds)], dtype=float)
        lc = np.array([np.nan if lm[d] is None else lm[d] for d in ds], dtype=float)
        k = 63
        v = np.full(len(ds), np.nan)
        with np.errstate(all="ignore"):
            v[k:] = 100 * (np.log(hc[k:] / hc[:-k]) - np.log(lc[k:] / lc[:-k]))
        out["credit"] = dict(dates=ds, closes=[float(x) if math.isfinite(x) else None for x in v])
    s = daily.get("^GSPC")
    if s:
        c = np.asarray([np.nan if v is None else v for v in s["closes"]], dtype=float)
        v = np.full(len(c), np.nan)
        with np.errstate(all="ignore"):
            v[252:] = 100 * (c[252:] / c[:-252] - 1)
        out["spx12"] = dict(dates=s["dates"], closes=[float(x) if math.isfinite(x) else None for x in v])
    return out


# ───────────────────────── 月狀態矩陣與基準率 ─────────────────────────

class _G:
    """chains.transform 只用到 .arr；事前段落用「截到事件前一個月」的副本。"""
    def __init__(self, months, arr):
        self.months, self.arr = months, arr
        self.pos = {m: i for i, m in enumerate(months)}


def masks(g, series, triggers, end):
    """每個訊號的月狀態（亮／不亮）與「有沒有值」：(K, months) 兩個 bool 陣列。end＝最後一個可用的月（含）。"""
    from . import chains as CH
    n = len(g.months)
    on = np.zeros((len(triggers), n), bool)
    ok = np.zeros((len(triggers), n), bool)
    for k, t in enumerate(triggers):
        vals = CH.transform(g, t["sid"], t["op"], (series.get(t["sid"]) or {}).get("kind", "price"))
        if vals is None:
            continue
        on[k] = CH.trigger_mask(vals, t["cmp"], t["thr"], end)
        f = np.isfinite(vals)
        f[end + 1:] = False
        ok[k] = f
    return on, ok


def month_end_idx(spx_dates, months):
    """每個月最後一個交易日在 S&P 500 日資料裡的位置（沒有 → -1）。"""
    return np.array([bisect.bisect_right(spx_dates, m + "-32") - 1 for m in months])


def drops_12m(spx_c, me, months):
    """每個月 t：t 月底收盤之後 12 個月內（到 t+12 月底）S&P 500 的最大跌幅（%，正數＝跌幅）。資料不夠 → NaN。"""
    n = len(months)
    out = np.full(n, np.nan)
    for t in range(n - OUTCOME_M):
        a, b = me[t], me[t + OUTCOME_M]
        if a < 0 or b <= a or b >= len(spx_c):
            continue
        p0 = spx_c[a]
        seg = spx_c[a + 1:b + 1]
        seg = seg[np.isfinite(seg)]
        if not (math.isfinite(p0) and p0 > 0) or not len(seg):
            continue
        out[t] = max(0.0, 100 * (1 - seg.min() / p0))
    return out


def event_hits(months, events, cat, before=None):
    """每個月 t：t 月之後 12 個月內（t+1 月～t+12 月）有沒有同類事件（只數 before 以前的事件）。"""
    days = sorted(e["date"] for e in events if e["cat"] == cat and (before is None or e["date"] < before))
    out = np.zeros(len(months), bool)
    for t, m in enumerate(months):
        lo, hi = month_add(m, 1) + "-01", month_add(m, OUTCOME_M) + "-32"
        j = bisect.bisect_left(days, lo)
        out[t] = j < len(days) and days[j] <= hi
    return out


def episodes(mask_idx):
    """亮燈月（排序好的位置）→ 每段的起點（間隔 ≤ GAP 個月算同一段）。"""
    starts, last = [], None
    for t in mask_idx:
        if last is None or t - last > GAP:
            starts.append(int(t))
        last = t
    return starts


def _unify(b, b_all):
    """「平常任一個月」統一用同一個分母（全部結果已揭曉的月份），表頭、每列、事實句都是同一個數字。"""
    for k in ("months_all", "drop_all", "drop_all_k", "ev_all"):
        b[k] = b_all[k]
    b["first_all"], b["last_all"] = b_all["first"], b_all["last"]
    return b


def base_rate(on_k, ok_k, drops, hits, last_t, months):
    """一個訊號的基準率：只用 t ≤ last_t、結果已揭曉的月份。
    回傳亮燈月數、段數、亮後大跌比例（以月、以段）、亮後同類事件比例、平常任一個月的同兩個比例、沒出事的段數。"""
    n = len(months)
    T = np.arange(n) <= last_t
    elig = T & ok_k & np.isfinite(drops)
    lit = elig & on_k
    nl, ne = int(lit.sum()), int(elig.sum())
    big = np.where(np.isfinite(drops), drops >= DROP_THR, False)
    lit_idx = np.where(lit)[0]
    st = episodes(lit_idx)
    k_m = int((big & lit).sum())
    k_e = sum(1 for t in st if big[t])
    h_m = int((hits & lit).sum())
    h_e = sum(1 for t in st if hits[t])
    quiet = sum(1 for t in st if not big[t] and not hits[t])
    return dict(months_on=nl, episodes=len(st), months_all=ne,
                first=months[int(np.where(elig)[0][0])] if ne else None, last=months[int(np.where(elig)[0][-1])] if ne else None,
                drop_m=r(100 * k_m / nl, 1) if nl else None, drop_m_k=k_m,
                drop_e=r(100 * k_e / len(st), 1) if st else None, drop_e_k=k_e,
                drop_all=r(100 * int((big & elig).sum()) / ne, 1) if ne else None, drop_all_k=int((big & elig).sum()),
                ev_m=r(100 * h_m / nl, 1) if nl else None, ev_m_k=h_m,
                ev_e=r(100 * h_e / len(st), 1) if st else None, ev_e_k=h_e,
                ev_all=r(100 * int((hits & elig).sum()) / ne, 1) if ne else None,
                quiet=quiet, starts=[months[t] for t in st])


# ───────────────────────── 四段 ─────────────────────────

def _pct_rank(vals, v):
    vals = vals[np.isfinite(vals)]
    if not len(vals) or v is None:
        return None
    return r(100 * float(np.mean(vals <= v)), 0)


def _daily_point(rec, day, years=PCT_YEARS):
    """day 之前最後一個收盤的值與過去 years 年的百分位（只用 day 以前）。"""
    if not rec:
        return None
    dates = rec["dates"]
    i = idx_before(dates, day)
    if i < 0:
        return None
    c = np.asarray([np.nan if x is None else x for x in rec["closes"][:i + 1]], dtype=float)
    v = c[i]
    if not math.isfinite(v):
        return None
    lo = bisect.bisect_left(dates, add_months(dt.date.fromisoformat(dates[i]), -12 * years).isoformat())
    return dict(at=dates[i], v=r(v, 2), pct=_pct_rank(c[lo:i + 1], float(v)))


def _monthly_point(vals, day, years=PCT_YEARS, lag=False):
    """月資料 {YYYY-MM: 值}：只用 day 所在月份之前的完整月；lag（day 在月初 LAG_DAYS 天內）→ 再往前一個月（公布延遲）。"""
    cut = month_add(day[:7], -1) if lag else day[:7]
    ms = sorted(m for m, x in vals.items() if m < cut and x is not None)
    if not ms:
        return None
    m = ms[-1]
    hist = np.array([vals[x] for x in ms if x > month_add(m, -12 * years)], dtype=float)
    return dict(at=m, v=r(vals[m], 2), pct=_pct_rank(hist, float(vals[m])))


def _annual_point(vals, day, years=PCT_YEARS):
    """年資料（世界銀行 CPI 年增率）：保守假設前一年的數字 4 月才公布；只用當時已公布的年份。"""
    d = dt.date.fromisoformat(day)
    last_y = d.year - 1 if d.month >= 4 else d.year - 2
    ys = sorted(int(y) for y, x in vals.items() if int(y) <= last_y and x is not None)
    if not ys:
        return None
    y = ys[-1]
    hist = np.array([vals[str(x)] for x in ys if x > y - years], dtype=float)
    return dict(at=str(y), v=r(vals[str(y)], 2), pct=_pct_rank(hist, float(vals[str(y)])))


KEY_SERIES = [
    # (代碼, 名稱, 單位, 種類, 說明)
    ("policy", "美國政策利率", "%", "monthly", "月資料（BIS）；只用事件月之前的完整月"),
    ("^IRX", "美國 3 個月利率", "%", "daily", ""),
    ("^TNX", "美國 10 年殖利率", "%", "daily", ""),
    ("curve", "殖利率曲線（10 年 − 3 個月）", "百分點", "derived", "負值＝倒掛"),
    ("cpi", "美國通膨（CPI 年增率）", "%", "annual", "年資料（世界銀行）；假設前一年的數字 4 月才公布"),
    ("credit", "信用：高收益債減美國長債，3 個月報酬差", "百分點", "derived", "越低＝信用越緊；本站沒有信用利差資料，用 HYG 與 TLT 的報酬差代替（2007-04 以前 HYG 用 Vanguard 高收益債基金代理）"),
    ("DX-Y.NYB", "美元指數", "", "daily", ""),
    ("^VIX", "VIX 恐慌指數", "", "daily", ""),
    ("CL=F", "WTI 原油", "美元", "daily", ""),
    ("spx12", "S&P 500 過去 12 個月漲跌", "%", "derived", ""),
]


def pre_section(ev, ctx):
    """事前（事件前 12 個月）：只用事件日以前的資料。ctx 見 prepare()。"""
    day = ev["date"]
    M = day[:7]
    months = ctx["months"]
    if M not in ctx["pos"]:
        return None
    cm = ctx["pos"][M]                        # 事件月；可用的最後一個月＝cm − 1
    end = cm - 1
    lag = int(day[8:10]) <= LAG_DAYS          # 事件在月初：月均價／央行月資料的前一個月當時多半還沒公布
    held = sorted(s for s in ctx["g"].arr if s in ctx["averaged"]) if lag and cm >= 1 else []
    arr = {}
    for sid, a in ctx["g"].arr.items():
        b = a.copy()
        b[cm:] = np.nan                       # 事件月以後的月值一律不用
        if sid in held:
            b[cm - 1] = np.nan                # 公布延遲：再往前一個月
        arr[sid] = b
    gt = _G(months, arr)
    trig = ctx["triggers"]
    on, ok = masks(gt, ctx["series"], trig, end)
    # 大跌與同類事件：只用事件日以前的 S&P 500 日收盤與事件
    spx = ctx["daily"].get("^GSPC")
    i_ev = idx_before(spx["dates"], day)
    spx_c = np.asarray([np.nan if x is None else x for x in spx["closes"][:i_ev + 1]], dtype=float)
    me = month_end_idx(spx["dates"][:i_ev + 1], months)
    drops = drops_12m(spx_c, me, months)
    hits = event_hits(months, ctx["events"], ev["cat"], before=day)
    last_t = cm - 1 - OUTCOME_M              # 結果（t+12 月底）在事件月之前揭曉
    pre_ms = list(range(max(0, cm - PRE_MONTHS), cm))
    month_rows = []
    for t in pre_ms:
        lit = [k for k in range(len(trig)) if on[k, t]]
        month_rows.append(dict(m=months[t], n=len(lit), on=[trig[k]["id"] for k in lit],
                               new=[trig[k]["id"] for k in lit if t == 0 or not on[k, t - 1]]))
    lit_any = sorted({k for t in pre_ms for k in range(len(trig)) if on[k, t]})
    sigs = []
    for k in lit_any:
        t_ = trig[k]
        b = base_rate(on[k], ok[k], drops, hits, last_t, months)
        sigs.append(dict(id=t_["id"], plain=t_.get("plain") or t_["label"], label=t_["label"], theme=t_.get("theme"),
                         n_pre=sum(1 for t in pre_ms if on[k, t]), last=bool(on[k, end]) if end >= 0 else False,
                         since=next((months[t] for t in pre_ms if on[k, t]), None), base=b,
                         small=b["episodes"] < MIN_EPISODES))
    sigs.sort(key=lambda s: (not s["last"], -((s["base"]["drop_m"] or 0) - (s["base"]["drop_all"] or 0)), -s["n_pre"]))
    ev_day = dt.date.fromisoformat(day)
    keys = []
    for sid, name, unit, kind, note in KEY_SERIES:
        pts = []
        for k in PRE_AT + (0,):
            dd = (add_months(ev_day, -k) if k else ev_day).isoformat()
            if kind == "daily":
                p = _daily_point(ctx["daily"].get(sid), dd)
            elif kind == "derived":
                p = _daily_point(ctx["derived"].get(sid), dd)
            elif kind == "monthly":
                p = _monthly_point(ctx["policy"], dd, lag=int(dd[8:10]) <= LAG_DAYS) if ctx.get("policy") else None
            else:
                p = _annual_point(ctx["cpi"], dd) if ctx.get("cpi") else None
            pts.append(dict(k=k, **p) if p else dict(k=k, at=None, v=None, pct=None))
        keys.append(dict(id=sid, name=name, unit=unit, note=note, points=pts))
    b_all = base_rate(np.ones(len(months), bool), np.ones(len(months), bool), drops, hits, last_t, months)
    for s in sigs:
        _unify(s["base"], b_all)
    return dict(lag=dict(applied=bool(held), series=held, rule=f"事件日在當月前 {LAG_DAYS} 天內：月均價與央行月資料、政策利率改用再前一個月（公布延遲）")
                if held else None,
                months=month_rows, signals=sigs, keys=keys, cutoff=months[end] if end >= 0 else None,
                outcome_until=months[last_t] if last_t >= 0 else None,
                any_month=dict(months_all=b_all["months_all"], drop_all=b_all["drop_all"], ev_all=b_all["ev_all"],
                               first=b_all["first"], last=b_all["last"]))


def _baseline(c, unit, w):
    """和 cascade.baseline 相同：全部歷史任意一天起算 w 個交易日變動的中位數。"""
    a, b = c[:-w], c[w:]
    with np.errstate(all="ignore"):
        if unit == "%":
            okm = (a > 0) & (b > 0)
            d = 100 * np.log(b[okm] / a[okm])
        elif unit == "bp":
            d = (b - a) * 100
        else:
            d = b - a
    d = d[np.isfinite(d)]
    return float(np.median(d)) if len(d) else None


def _proxy(rec, dates_lo):
    px = rec.get("proxy")
    return px["name"] if px and dates_lo <= px["until"] else None


def during_section(ev, ctx):
    """事件中：事件前最後一個收盤（基準）前後 10 個交易日的路徑、最大跌幅、和平常的差。"""
    rows = []
    for sym in CORE:
        rec = ctx["recs"].get(sym)
        if not rec:
            continue
        dates, c = rec["dates"], rec["c"]
        i0 = idx_before(dates, ev["date"])
        if i0 < 61 + IN_DAYS or i0 + IN_DAYS >= len(c):
            continue
        unit = unit_of(sym)
        seg = c[i0 - 60:i0 + 1]
        with np.errstate(all="ignore"):
            rets = 100 * np.diff(np.log(seg)) if unit == "%" else (100 * np.diff(seg) if unit == "bp" else np.diff(seg))
        sigma = float(np.nanstd(rets))
        path = [r(simple(change(c, i0, i0 + j, unit), unit), 2) for j in range(-IN_DAYS, IN_DAYS + 1)]
        win = c[i0 - IN_DAYS:i0 + IN_DAYS + 1]
        win = win[np.isfinite(win)]
        dd = None
        if unit == "%" and len(win):
            peak = np.maximum.accumulate(win)
            dd = r(100 * float(np.max(1 - win / peak)), 1)
        rng = r((win.max() - win.min()) * (100 if unit == "bp" else 1), 1) if unit != "%" and len(win) else None
        lw10 = change(c, i0, i0 + IN_DAYS, unit)
        w10, b10 = simple(lw10, unit), simple(ctx["base"][sym].get(IN_DAYS), unit)
        rows.append(dict(id=sym, name=rec["name"], unit=unit, base_date=dates[i0], path=path,
                         pre10=r(simple(change(c, i0 - IN_DAYS, i0, unit), unit)), post10=r(w10), log10=r(lw10),
                         dd=dd, range=rng, base10=r(b10), excess10=r(w10 - b10) if w10 is not None and b10 is not None else None,
                         z10=r(lw10 / (sigma * math.sqrt(IN_DAYS)), 1) if lw10 is not None and sigma > 0 else None,
                         proxy=_proxy(rec, dates[i0 - 60])))
    return dict(days=IN_DAYS, assets=rows)


def post_section(ev, ctx):
    """事件後：10／21／42 交易日與 3／6／12 個月的報酬與超額、錢往哪裡跑、TIC 跨境資金。"""
    rows, fixes = {}, []
    for sym, rec in ctx["recs"].items():
        dates, c = rec["dates"], rec["c"]
        i0 = idx_before(dates, ev["date"])
        if i0 < 61:
            continue
        unit = unit_of(sym)
        row = dict(id=sym, name=rec["name"], unit=unit, proxy=_proxy(rec, dates[i0 - 60]))
        hi = dates[min(i0 + max(POST_WINDOWS), len(dates) - 1)]
        fixes.extend(f for f in rec.get("fixes", []) if dates[i0 - 60] <= f["date"] <= hi)
        for w in POST_WINDOWS:
            lv = change(c, i0, i0 + w, unit) if i0 + w < len(c) else None
            v, b = simple(lv, unit), simple(ctx["base"][sym].get(w), unit)
            row[f"w{w}"] = r(v)                      # 價格：簡單報酬 %；殖利率 bp；VIX 點
            row[f"l{w}"] = r(lv)                     # 和「事件衝擊」相同的對數報酬（對照用）
            row[f"x{w}"] = r(v - b) if v is not None and b is not None else None
        rows[sym] = row
    core = [rows[s] for s in CORE if s in rows]
    flow = []
    for w in FLOW_WINDOWS:
        px = [x for x in rows.values() if x["unit"] == "%" and x[f"w{w}"] is not None]
        if len(px) < 6:
            continue
        px.sort(key=lambda x: -x[f"w{w}"])
        pick = lambda xs: [dict(id=x["id"], name=x["name"], v=x[f"w{w}"], x=x[f"x{w}"], stock=x["id"].endswith(STOCK_SUFFIX)) for x in xs]  # noqa: E731
        flow.append(dict(w=w, label=POST_LABEL[w], n=len(px), up=pick(px[:3]), down=pick(px[-3:][::-1])))
    tic = None
    T = ctx.get("tic") or {}
    if T:
        from . import config as C
        m0 = month_add(ev["date"][:7], -1)
        hold = []
        for key, name in C.TIC_HOLDERS:
            vals = T.get(key) or {}
            if m0 not in vals:
                continue
            ch = {k: (r(vals[month_add(m0, k)] - vals[m0], 1) if month_add(m0, k) in vals else None) for k in TIC_AT}
            hold.append(dict(key=key, name=name, base=r(vals[m0], 1), **{f"c{k}": ch[k] for k in TIC_AT}))
        if hold:
            tot = next((x for x in hold if x["key"] == "grand total"), None)
            others = sorted((x for x in hold if x["key"] != "grand total"), key=lambda x: -abs(x["c6"] or 0))
            tic = dict(base_month=m0, total=tot, holders=others[:6],
                       note="外國持有美國公債的月底持有量（十億美元，美國財政部 TIC）；持有量變化含價格變動，不等於淨買賣。")
    return dict(windows=list(POST_WINDOWS), labels=POST_LABEL, assets=core, all=list(rows.values()), flow=flow, tic=tic,
                fixes=sorted(fixes, key=lambda f: (f["date"], f["id"])))


def list_impact(ev, ctx):
    """事件清單的客觀影響：事件後 60 個交易日內 S&P 500 最大跌幅、VIX 最高、美國 10 年殖利率變動。"""
    out = dict(spx_dd=None, spx_dd_day=None, vix_max=None, vix0=None, tnx=None, msci_dd=None)
    s = ctx["recs"].get("^GSPC")
    if s:
        i0 = idx_before(s["dates"], ev["date"])
        seg = s["c"][i0 + 1:i0 + 1 + LIST_DAYS]
        if i0 >= 0 and len(seg) and math.isfinite(s["c"][i0]):
            j = int(np.nanargmin(seg))
            out["spx_dd"] = r(max(0.0, 100 * (1 - seg[j] / s["c"][i0])), 1)
            out["spx_dd_day"] = j + 1
            out["spx_partial"] = len(seg) < LIST_DAYS
    v = ctx["recs"].get("^VIX")
    if v:
        i0 = idx_before(v["dates"], ev["date"])
        seg = v["c"][i0:i0 + 1 + LIST_DAYS]
        if i0 >= 0 and len(seg):
            out["vix0"], out["vix_max"] = r(v["c"][i0], 1), r(float(np.nanmax(seg)), 1)
    t = ctx["recs"].get("^TNX")
    if t:
        i0 = idx_before(t["dates"], ev["date"])
        out["tnx"] = r(change(t["c"], i0, min(i0 + LIST_DAYS, len(t["c"]) - 1), "bp"), 0) if i0 >= 0 else None
    return out


# ───────────────────────── 事實句與假說（規則產生） ─────────────────────────

def _fmt(v, d=1, signed=False, unit=""):
    if v is None:
        return "—"
    s = f"{v:+.{d}f}" if signed else f"{v:.{d}f}"
    return s + unit


def _usd(bn):
    """十億美元 → 給人看的金額：≥1 兆寫「兆」、≥10 億寫「億」、更小寫「萬」（避免 0.02 十億顯示成 0）。"""
    if bn is None:
        return "—"
    v = float(bn) * 1e9
    if v >= 1e12:
        return f"約 {v / 1e12:,.1f} 兆美元".replace(".0 兆", " 兆")
    if v >= 1e8:
        return f"約 {v / 1e8:,.0f} 億美元"
    return f"約 {v / 1e4:,.0f} 萬美元"


def _u(v, unit, d=1):
    return _fmt(v, 0 if unit == "bp" else d, True, {"%": "%", "bp": "bp", "pt": " 點"}.get(unit, ""))


def _fname(x):
    return x["name"] + ("（個股）" if x.get("stock") else "")


def facts(tab):
    """「資料顯示」：只有量到的事實，不寫推論。"""
    out = []
    pre, dur, post, imp = tab.get("pre"), tab.get("during"), tab.get("post"), tab.get("impact") or {}
    if pre and pre["months"]:
        last = pre["months"][-1]
        names = [s["plain"] for s in pre["signals"] if s["last"]]
        out.append(f"事件前一個月（{last['m']}）亮著 {last['n']} 個訊號" + (f"：{'、'.join(names[:8])}{'等' if len(names) > 8 else ''}。" if names else "。"))
        lit = [s for s in pre["signals"] if s["last"]]
        hi = [s for s in lit if s["base"]["drop_m"] is not None and s["base"]["drop_all"] is not None
              and s["base"]["drop_m"] > s["base"]["drop_all"]]

        def cite(s):
            b = s["base"]
            small = f"樣本少，{b['episodes']} 段；" if b["episodes"] < MIN_EPISODES else ""
            return f"{s['plain']}（{_fmt(b['drop_m'], 0)}%；{small}以段計 {b['drop_e_k']}/{b['episodes']}）"
        if lit:
            out.append(f"這些訊號裡，在事件以前的歷史中「亮後 12 個月 S&P 500 跌 ≥ 15%」比例（以月計）高於平常任一個月（{_fmt(pre['any_month']['drop_all'], 0)}%）的有 {len(hi)} 個"
                       + (f"：{'、'.join(cite(s) for s in hi[:5])}{'等' if len(hi) > 5 else ''}。" if hi else "。"))
        quiet = sum(s["base"]["quiet"] for s in lit)
        eps = sum(s["base"]["episodes"] for s in lit)
        if eps:
            out.append(f"事件前一個月亮著的這 {len(lit)} 個訊號，在事件以前合計亮過 {eps} 段（不同訊號的段落彼此重疊，同一場行情會被重複計到），"
                       f"其中 {quiet} 段之後 12 個月內既沒有大跌、也沒有同類事件。")
        for k in pre["keys"]:
            if k["id"] in ("^VIX", "curve", "credit"):
                p = next((x for x in k["points"] if x["k"] == 1), None)
                if p and p["v"] is not None:
                    out.append(f"事件前 1 個月 {k['name']} {_fmt(p['v'], 2)}{k['unit'] if k['unit'] not in ('', '美元') else ''}，"
                               f"位於過去 10 年第 {_fmt(p['pct'], 0)} 百分位。")
    if dur:
        s = next((a for a in dur["assets"] if a["id"] == "^GSPC"), None)
        if s:
            out.append(f"事件前 10 個交易日 S&P 500 {_u(s['pre10'], '%')}，事件後 10 個交易日 {_u(s['post10'], '%')}"
                       f"（平常 10 天的中位數 {_u(s['base10'], '%')}），前後 21 天內最大跌幅 {_fmt(s['dd'])}%。")
    if imp.get("spx_dd") is not None:
        out.append(f"事件後 60 個交易日內 S&P 500 最大跌幅 {_fmt(imp['spx_dd'])}%（第 {imp['spx_dd_day']} 個交易日），"
                   f"VIX 最高 {_fmt(imp['vix_max'])}（事件前 {_fmt(imp['vix0'])}），美國 10 年殖利率 {_u(imp['tnx'], 'bp')}。")
    if post:
        for f in post["flow"]:
            if f["w"] == 63:
                out.append(f"事件後 3 個月漲最多：{'、'.join(_fname(x) + ' ' + _u(x['v'], '%') for x in f['up'])}；"
                           f"跌最多：{'、'.join(_fname(x) + ' ' + _u(x['v'], '%') for x in f['down'])}（依漲跌排名，不是資金流向）。")
        t = post.get("tic")
        if t and t.get("total") and t["total"].get("c6") is not None:
            out.append(f"事件後 6 個月外國持有美國公債合計 {_fmt(t['total']['c6'], 1, True)} 十億美元（從 {t['base_month']} 起算，含價格變動）。")
    return out


def hypotheses(tab, full_base, cat_post, cat_name):
    """「可以拿去驗證的假說」：程式依規則產生。full_base＝事後回看（全期）的基準率 {訊號: base}；
    cat_post＝同類其他事件的事後超額 {資產: [(事件, 63 日超額)]}。"""
    out = []
    pre = tab.get("pre") or {}
    for s in [x for x in pre.get("signals", []) if x["last"]][:6]:
        b = full_base.get(s["id"])
        if not b or not b["months_on"]:
            continue
        out.append(dict(kind="signal", id=s["id"], small=b["episodes"] < MIN_EPISODES,
                        text=(f"「{s['plain']}」（{s['label']}）亮起後 12 個月內 S&P 500 跌 ≥ 15% 的比例是 {_fmt(b['drop_m'], 0)}%"
                              f"（{b['months_on']} 個月、{b['episodes']} 段；以段計 {b['drop_e_k']}/{b['episodes']}），"
                              f"平常任一個月是 {_fmt(b['drop_all'], 0)}%（{b['first_all']}～{b['last_all']}，{b['months_all']} 個月，含事件之後的年份）。"),
                        check=(f"把這 {b['episodes']} 段逐段列出來（起點：{'、'.join(b['starts'][:12])}{'…' if len(b['starts']) > 12 else ''}），"
                               "看差距是不是只來自同一場危機連續亮燈；樣本太少就先不下結論。" if b["episodes"] else "")))
    post = tab.get("post") or {}
    f63 = next((f for f in post.get("flow", []) if f["w"] == 63), None)
    if f63:
        for side, xs in (("up", f63["up"][:2]), ("down", f63["down"][:2])):
            for x in xs:
                others = [v for e, v in cat_post.get(x["id"], []) if e != tab["id"] and v is not None]
                if len(others) < 2:
                    continue
                k = sum(1 for v in others if (v > 0) == (side == "up"))
                out.append(dict(kind="flow", id=x["id"], small=len(others) < MIN_EPISODES,
                                text=(f"「{cat_name}」類事件後 3 個月，{x['name']}的超額報酬{'為正' if side == 'up' else '為負'}"
                                      f"（這次 {_u(x['x'], '%')}）。同類其他 {len(others)} 次裡有 {k} 次同方向。"),
                                check="平常（任意一天起算 3 個月）的超額中位數接近 0；同方向次數要明顯超過一半才值得繼續追。"))
    return out


# ───────────────────────── 組裝 ─────────────────────────

def triggers_of(series, st):
    """生效設定的觸發訊號（和沙盤推演同一份、同一順序），補上白話名稱與主題（settings 的 plain）。"""
    from . import playbook as PB
    return [dict(t, plain=(st.plain.get(t["id"]) or [t["label"]])[0], theme=(st.plain.get(t["id"]) or [None, None])[1])
            for t in PB._triggers(series)]


def prepare(g, series, daily, annual, events, cats, triggers, impacts=None, clean=True, averaged=None):
    """把原料整理成各段共用的 ctx。g／series：analysis.Grid 與 build_series（月狀態矩陣用）；daily：daily_cascade.json 的 series。"""
    recs = {s: _rec(daily, s, clean=clean) for s in daily}
    recs = {k: v for k, v in recs.items() if v}
    base = {s: {w: _baseline(rec["c"], unit_of(s), w) for w in (IN_DAYS,) + POST_WINDOWS} for s, rec in recs.items()}
    pol = ((annual or {}).get("policy") or {}).get("US") or {}
    cpi = ((annual or {}).get("cpi") or {}).get("USA") or {}
    if averaged is None:
        from . import config as C
        averaged = set(C.AVERAGED_SERIES)
    return dict(averaged=set(averaged), g=g, months=list(g.months), pos={m: i for i, m in enumerate(g.months)}, series=series, daily=daily,
                derived=derived_daily(daily), recs=recs, base=base, policy=pol, cpi=cpi, tic=(annual or {}).get("tic") or {},
                events=list(events), cats=dict(cats), triggers=list(triggers), impacts=impacts or {}, end=getattr(g, "end", len(g.months) - 1))


def full_base_rates(ctx, cat):
    """事後回看的基準率（全期：用到事件之後的年份），只給「可以拿去驗證的假說」用。"""
    months = ctx["months"]
    end = ctx["end"]
    on, ok = masks(ctx["g"], ctx["series"], ctx["triggers"], end)
    spx = ctx["recs"]["^GSPC"]
    me = month_end_idx(spx["dates"], months)
    drops = drops_12m(spx["c"], me, months)
    drops[max(0, end - OUTCOME_M + 1):] = np.nan        # 結果要在最後一個完整月以前揭曉
    hits = event_hits(months, ctx["events"], cat)
    n = len(months)
    b_all = base_rate(np.ones(n, bool), np.ones(n, bool), drops, hits, end - OUTCOME_M, months)
    return {t["id"]: _unify(base_rate(on[k], ok[k], drops, hits, end - OUTCOME_M, months), b_all) for k, t in enumerate(ctx["triggers"])}


def table(ev, ctx):
    imp_ext = ctx["impacts"].get(ev["id"])
    tab = dict(id=ev["id"], name=ev["name"], date=ev["date"], cat=ev["cat"], cat_name=ctx["cats"].get(ev["cat"], ev["cat"]),
               note=ev.get("note", ""), approx=bool(ev.get("approx")),
               background=dict(note=ev.get("note", ""), external=imp_ext))
    tab["pre"] = pre_section(ev, ctx)
    tab["during"] = during_section(ev, ctx)
    tab["post"] = post_section(ev, ctx)
    tab["impact"] = list_impact(ev, ctx)
    return tab


def _ext_max(x):
    """「外部估計金額」排序只用 headline（代表損失規模的那一筆）；沒有 → None（排最後）。"""
    v = ((x or {}).get("headline") or {}).get("usd_bn")
    return v if isinstance(v, (int, float)) else None


def build_all(ctx, since=SINCE, only=None, log=print):
    evs = sorted((e for e in ctx["events"] if e["date"] >= since), key=lambda e: e["date"])
    tabs = {e["id"]: table(e, ctx) for e in evs}
    # 同類事件的事後超額（假說用）與事後回看的基準率（每類算一次）
    cat_post = {}
    for t in tabs.values():
        d = cat_post.setdefault(t["cat"], {})
        for a in t["post"]["all"]:
            d.setdefault(a["id"], []).append((t["id"], a.get("x63")))
    fb = {}
    for t in tabs.values():
        if t["cat"] not in fb:
            fb[t["cat"]] = full_base_rates(ctx, t["cat"])
        t["facts"] = facts(t)
        t["hypotheses"] = hypotheses(t, fb[t["cat"]], cat_post.get(t["cat"], {}), t["cat_name"])
        t["post"].pop("all", None)            # 全部標的只在算「錢往哪裡跑」與假說時用；網頁只畫主要資產
        t["full_base_note"] = ("事後回看的基準率用 1995 年以來全部結果已揭曉的月份（含事件之後的年份），只放在這裡給團隊驗證，"
                               "不屬於事件當時看得到的資訊。")
    rows = []
    for t in tabs.values():
        ext = t["background"]["external"]
        rows.append(dict(id=t["id"], date=t["date"], name=t["name"], cat=t["cat"], cat_name=t["cat_name"], **t["impact"],
                         ext_max=_ext_max(ext), ext_kind=((ext or {}).get("headline") or {}).get("kind"),
                         ext_n=len((ext or {}).get("impacts") or [])))
    rows.sort(key=lambda x: -(x["spx_dd"] if x["spx_dd"] is not None else -1))
    return rows, tabs


# ───────────────────────── 前 10 大危機段（2026-11-17） ─────────────────────────
# 規則（寫死，網頁與 --top10 --md 照抄）：
# 1. 每個事件的「跌幅窗」＝事件前最後一個收盤 → 事件後 60 個交易日內最低收盤那天（和清單的 spx_dd 同一個窗；沒有下跌＝只有基準日）。
# 2. 跌幅窗彼此重疊（含相接）的事件合併成一段（依日期串接）。
# 3. 熊市延續：下一段開始前 S&P 500 一直沒有回到上一段的高點，而且下一段的低點比上一段更低 → 併進上一段（例：貝爾斯登→雷曼）。
# 4. 段前高點＝段開始前 SEG_LOOKBACK 個交易日內（不早於上一段結束）到段內低點之間的最高收盤；段內低點＝段開始到段結束的最低收盤；
#    最大跌幅＝1 − 低點／高點；跌勢天數＝高點到低點的交易日數；恢復天數＝低點之後第一次收盤 ≥ 高點的交易日數（還沒回到＝null）；
#    VIX 高點＝高點到段結束之間 VIX 的最高收盤。
# 5. 段名：段內有 SEG_NAMES 的事件就用那個名字，否則「年份＋段內 S&P 跌最多的事件」。
# 6. 外部口徑：段內所有事件的外部數字，市值蒸發／已實現損失／預測損失三種各取最大的一筆（分開標，不相加、不混成一個分數）。
SEG_LOOKBACK = 252
TOP_N = 10
SEG_NAMES = {"lehman": "2008 金融海嘯", "covid": "2020 新冠崩盤", "jackson22": "2022 升息熊市", "lira18": "2018 年第四季急跌",
             "usdowngrade": "2011 美國主權評等調降", "liberation25": "2025 對等關稅衝擊", "flash10": "2010 歐債危機與閃電崩盤",
             "china15": "2015–16 中國股災與人民幣貶值", "volmag18": "2018 波動率崩盤", "israel23": "2023 年秋季回檔"}
LOSS_KINDS = ("market_loss", "realized_loss", "forecast_loss")
TOP10_NOTE = "排名依 S&P 500 跌幅（系統用同一口徑算）；外部金額口徑不一，只當參考。"
SEG_MIN_DD = 10.0          # 規則 4：還沒回到上一段高點時出現、跌不到 10%（一般說的「回檔」門檻）的段＝熊市反彈途中的小波動，併進上一段
TOP10_RULES = [
    f"跌幅窗：事件前最後一個收盤 → 事件後 {LIST_DAYS} 個交易日內 S&P 500 最低收盤那天；跌幅窗重疊的事件合併成一段（決定哪些事件在同一段）。",
    "低點搜尋：從段開始一路找到「第一次收盤回到段前高點」與「下一段開始」兩者較早的那天（低點可能落在事件之間的空檔，例：2009-03-09）。",
    "熊市延續：下一段的低點出現在上一段回到高點之前、而且比上一段的低點更低 → 算同一段（例：貝爾斯登→雷曼）。",
    f"熊市反彈：下一段整段（到它的低點為止）都在上一段「高點 → 回到高點」之間、而且它自己的跌幅不到 {SEG_MIN_DD:.0f}% → 併進上一段（例：2009 H1N1 併進金融海嘯），標「反彈途中」，不當主要事件、不取它的外部數字。",
    f"最大跌幅＝段前高點（段開始前 {SEG_LOOKBACK} 個交易日內、不早於上一段的低點）到段內最低收盤；恢復天數＝低點之後第一次收盤回到高點的交易日數。",
    "外部數字：段內各事件研究整理的數字，市值蒸發、已實現損失、預測損失各取最大一筆，分開標示；外部名次只比市值蒸發。統計期間與範圍各不相同（單日、數天、整年都有），只當參考。",
    "段的範圍由事件庫決定：事件庫沒收的下跌（例 2018 年 10 月）會併進前後事件的段，或不出現。全部是歷史描述，不是預測。"]


def _seg_stats(c, start, end, lb):
    """段前高點 → 段內低點。c：S&P 500 日收盤；start／end：段的第一個基準日與低點搜尋的最後一天（位置）；lb：高點最早可以在哪一天（上一段的低點之後）。"""
    a = max(lb, start - SEG_LOOKBACK, 0)
    pk, best = a, (0.0, None, None)
    for t in range(a, end + 1):
        if not math.isfinite(c[t]):
            continue
        if not math.isfinite(c[pk]) or c[t] > c[pk]:
            pk = t
        if t >= start and c[pk] > 0:
            dd = 1 - c[t] / c[pk]
            if dd > best[0]:
                best = (dd, pk, t)
    return best


def _recover(c, pk, tr):
    """低點之後第一次收盤 ≥ 高點的位置；還沒回到 → None。"""
    return next((t for t in range(tr, len(c)) if math.isfinite(c[t]) and c[t] >= c[pk]), None) if pk is not None else None


def _seg_eval(c, g, lb, lim):
    """規則 1＋2：先在跌幅窗內找低點，再把低點搜尋延伸到「回到段前高點」與 lim（下一段開始前一天）較早的那天。"""
    dd, pk, tr = _seg_stats(c, g["start"], g["end"], lb)
    if pk is not None:
        rec = _recover(c, pk, tr)
        stop = min(lim, rec if rec is not None else len(c) - 1)
        if stop > g["end"]:
            dd, pk, tr = _seg_stats(c, g["start"], stop, lb)
    g.update(dd=dd, pk=pk, tr=tr, lb=lb, rec=_recover(c, pk, tr))
    return g


def crisis_segments(rows, ctx):
    """事件清單（build_all 的 rows：要有 id、date、name、spx_dd、spx_dd_day）→ 危機段（依最大跌幅排序，含名次）。"""
    s = ctx["recs"].get("^GSPC")
    if not s:
        return []
    D, c = s["dates"], s["c"]
    evs = []
    for x in sorted(rows, key=lambda x: (x["date"], x["id"])):
        i0 = idx_before(D, x["date"])
        if i0 < 0 or not math.isfinite(c[i0]):
            continue
        e1 = i0 + int(x["spx_dd_day"]) if x.get("spx_dd") and x.get("spx_dd_day") else i0
        evs.append(dict(x, i0=i0, e1=min(e1, len(c) - 1)))
    segs = []
    for e in evs:                                           # 跌幅窗重疊 → 同一段
        if segs and e["i0"] <= segs[-1]["end"]:
            segs[-1]["ev"].append(e)
            segs[-1]["end"] = max(segs[-1]["end"], e["e1"])
        else:
            segs.append(dict(start=e["i0"], end=e["e1"], ev=[e]))
    out = []
    for k, g in enumerate(segs):
        lim = segs[k + 1]["start"] - 1 if k + 1 < len(segs) else len(c) - 1
        _seg_eval(c, g, out[-1]["tr"] + 1 if out and out[-1]["tr"] is not None else 0, lim)
        if out and out[-1]["pk"] is not None:
            p = out[-1]
            inside = p["rec"] is None or (g["tr"] if g["tr"] is not None else g["end"]) < p["rec"]
            cont = g["tr"] is not None and c[g["tr"]] < c[p["tr"]]           # 熊市延續
            rebound = 100 * g["dd"] < SEG_MIN_DD                            # 熊市反彈
            if inside and (cont or rebound):
                p["ev"] += [dict(e, rebound=True) for e in g["ev"]] if not cont else g["ev"]
                p["end"] = max(p["end"], g["end"])
                _seg_eval(c, p, p["lb"], lim)
                continue
        out.append(g)
    for g in out:
        if g["tr"] is not None:
            g["end"] = max(g["end"], g["tr"])
    v = ctx["recs"].get("^VIX")
    res = []
    for g in out:
        if g["pk"] is None:
            res.append(dict(g, dd=0.0))
            continue
        core = [e for e in g["ev"] if not e.get("rebound")]       # 反彈途中併進來的事件：只列出，不當主要事件、不取外部數字
        main = max(core, key=lambda e: e.get("spx_dd") or 0)
        key = next((e["id"] for e in core if e["id"] in SEG_NAMES), None)
        rec = g["rec"]
        vix = None
        if v:
            a, b = bisect.bisect_left(v["dates"], D[g["pk"]]), bisect.bisect_right(v["dates"], D[g["end"]])
            seg = [(x, v["dates"][k]) for k, x in enumerate(v["c"][a:b], a) if math.isfinite(x)]
            if seg:
                vix = max(seg)
        ext = {}
        for e in core:
            for i in ((ctx["impacts"].get(e["id"]) or {}).get("impacts") or []):
                k, u = i.get("kind"), i.get("usd_bn")
                if k in LOSS_KINDS and isinstance(u, (int, float)) and (k not in ext or u > ext[k]["usd_bn"]):
                    ext[k] = dict(usd_bn=u, what=i.get("what"), source=i.get("source"), url=i.get("url"),
                                  source_quality=i.get("source_quality"), event=e["id"], event_name=e["name"])
        res.append(dict(id=main["id"], name=SEG_NAMES.get(key) or f"{main['date'][:4]} {main['name']}", main=main["id"],
                        events=[dict(id=e["id"], name=e["name"], date=e["date"], spx_dd=e.get("spx_dd"), rebound=bool(e.get("rebound"))) for e in g["ev"]],
                        chain="→".join(e["name"] for e in core),
                        start=D[g["start"]], end=D[g["end"]], peak_date=D[g["pk"]], peak=r(c[g["pk"]], 2), trough_date=D[g["tr"]], trough=r(c[g["tr"]], 2),
                        dd=r(100 * g["dd"], 1), fall_days=g["tr"] - g["pk"], recovery_days=(rec - g["tr"]) if rec is not None else None,
                        recovered=D[rec] if rec is not None else None, vix_max=r(vix[0], 1) if vix else None, vix_date=vix[1] if vix else None,
                        ext=[dict(kind=k, **ext[k]) for k in LOSS_KINDS if k in ext]))
    res = [x for x in res if x.get("main")]
    res.sort(key=lambda x: (-x["dd"], x["peak_date"]))
    for k, x in enumerate(res, 1):
        x["rank"] = k
    mkt = lambda x: next((e["usd_bn"] for e in x["ext"] if e["kind"] == "market_loss"), None)  # noqa: E731
    for k, x in enumerate(sorted((x for x in res if mkt(x) is not None), key=lambda x: -mkt(x)), 1):
        x["ext_rank"] = k                                   # 外部口徑的名次：只比「市值蒸發」（和 S&P 跌幅同一種東西；期間與範圍仍不一）
    return res


def top10_site(rows, ctx):
    segs = crisis_segments(rows, ctx)
    return dict(note=TOP10_NOTE, rules=TOP10_RULES, n=TOP_N, n_segments=len(segs), segments=segs[:TOP_N])


def _ext_cell(x, kl=KIND_LABEL):
    return "；".join(f"{_usd(e['usd_bn'])}〔{kl.get(e['kind'], e['kind'])}〕" for e in x["ext"]) or "—"


def markdown_top10(T):
    L = [f"# 近 20 年前 {T['n']} 大危機段（依 S&P 500 最大跌幅）", "", f"> {TOP10_NOTE}", "",
         f"共 {T['n_segments']} 段（事件庫 {SINCE[:4]} 年以後的事件合併而成），列前 {len(T['segments'])} 段。", ""]
    L += _md_table(["名次", "段名", "期間（高點→低點）", "S&P 500 最大跌幅", "跌勢（交易日）", "恢復到前高（交易日）", "VIX 高點", "外部代表數字（種類）", "外部名次（市值蒸發）"],
                   [[x["rank"], x["name"], f"{x['peak_date']}→{x['trough_date']}", f"−{x['dd']:.1f}%", x["fall_days"],
                     x["recovery_days"] if x["recovery_days"] is not None else "尚未恢復", _fmt(x["vix_max"]), _ext_cell(x), x.get("ext_rank") or "—"] for x in T["segments"]])
    L += ["", "## 段內事件與外部數字來源", ""]
    for x in T["segments"]:
        L.append(f"### {x['rank']}. {x['name']}")
        evd = lambda e: f"{e['name']}（{e['date']}，" + (f"{LIST_DAYS} 日內 S&P −{_fmt(e['spx_dd'])}%）" if e.get("spx_dd") else f"之後 {LIST_DAYS} 日沒有低於事件前）")  # noqa: E731
        L.append("- 段內事件：" + "；".join(evd(e) for e in x["events"] if not e.get("rebound")))
        if any(e.get("rebound") for e in x["events"]):
            L.append("- 反彈途中（還沒回到高點、跌不到 10%，併進這段但不取外部數字）：" + "；".join(evd(e) for e in x["events"] if e.get("rebound")))
        L.append(f"- 高點 {x['peak_date']}（{x['peak']}）→ 低點 {x['trough_date']}（{x['trough']}），"
                 + (f"{x['recovered']} 回到高點" if x["recovered"] else "還沒回到高點") + (f"；VIX 最高 {x['vix_max']}（{x['vix_date']}）" if x["vix_max"] else ""))
        for e in x["ext"]:
            L.append(f"- {KIND_LABEL.get(e['kind'])}：{_usd(e['usd_bn'])}——{e['what']}（{e['source']}" + ("，二手" if e.get("source_quality") == "secondary" else "")
                     + (f"，{e['url']}" if e.get("url") else "") + f"；記在事件「{e['event_name']}」）")
        if not x["ext"]:
            L.append("- 外部數字：沒有整理到損失類的數字。")
        L.append("")
    L += ["## 規則", ""] + [f"- {t}" for t in TOP10_RULES]
    return "\n".join(L)


def add_impacts(src, out_dir=OUT_DIR, log=print):
    """把補查檔（{"events":[{"id","impacts":[...]}]}）併進 data/casestudy/impacts.json：只新增（同一個 url＋金額已經有就略過），不改舊的；寫之前留 .bak。"""
    p = pathlib.Path(out_dir) / IMPACTS
    d = json.loads(p.read_text(encoding="utf-8"))
    items = d.get("events", []) if isinstance(d, dict) else d
    by = {x.get("id"): x for x in items if isinstance(x, dict)}
    add = json.loads(pathlib.Path(src).read_text(encoding="utf-8"))
    n = 0
    for e in add.get("events", []):
        tgt = by.get(e["id"])
        if tgt is None:
            log(f"[casestudy] 注意：impacts.json 沒有事件 {e['id']}，略過")
            continue
        have = {(i.get("url"), i.get("usd_bn")) for i in tgt.get("impacts") or []}
        for i in e.get("impacts", []):
            if (i.get("url"), i.get("usd_bn")) not in have:
                tgt.setdefault("impacts", []).append(i)
                n += 1
    if n:
        bak = p.with_name(p.name + ".bak-" + dt.date.today().strftime("%Y%m%d"))
        if not bak.exists():
            bak.write_bytes(p.read_bytes())
        _atomic(p, json.dumps(d, ensure_ascii=False, indent=1) + "\n")
    log(f"[casestudy] impacts.json 新增 {n} 筆")
    return n


def site(rows, tabs, ctx, impacts_present):
    last = max((rec["dates"][-1] for rec in ctx["recs"].values()), default=None)
    fixes = sorted((f for rec in ctx["recs"].values() for f in rec.get("fixes", []) if f["date"] >= "2004"),
                   key=lambda f: (f["date"], f["id"]))
    return dict(default=DEFAULT_EVENT if DEFAULT_EVENT in tabs else (rows[0]["id"] if rows else None),
                disclaimer=DISCLAIMER, ext_note=EXT_NOTE, kind_label=KIND_LABEL, fixes=fixes, since=SINCE[:4], data_until=last, impacts_present=impacts_present,
                drop_thr=DROP_THR, list_days=LIST_DAYS, events=rows, tables=tabs,
                notes=[DISCLAIMER,
                       "事前段落只用事件日以前的資料：月資料只到事件前一個月，基準率只用結果在事件前已經揭曉的月份（亮燈後 12 個月的結果要等 12 個月）。",
                       f"大跌＝亮燈那個月月底之後 12 個月內，S&P 500 比當時最多跌 {DROP_THR:.0f}% 以上；同類事件＝事件庫裡同一類的事件。",
                       "亮燈月份彼此相連（同一段連續亮好幾個月），以月計的比例會被同一段重複計算；所以也列出「段數」（間隔 3 個月以內算同一段）。",
                       "事件中、事件後的報酬和「事件衝擊」同一口徑：基準＝事件日前最後一個收盤，殖利率 bp、VIX 點；平常＝同一標的任意一天起算同樣天數的中位數。"
                       "價格用簡單報酬 %（事件衝擊用對數報酬，大跌時數字會比這裡大，例 對數 −97% ＝ 簡單 −62%）。",
                       "事件庫本身是事後挑的（出名的事件才會被收錄），同類事件比例只能當參考。全部是歷史描述，不是預測、不是投資建議。",
                       "資料庫沒有 MSCI 全球指數，事件清單的「MSCI 全球」欄留空。",
                       f"月資料公布延遲：事件日在當月前 {LAG_DAYS} 天內時，月均價（世界銀行、央行月均匯率）與政策利率的前一個月當時多半還沒公布，事前段落改用再前一個月。"
                       "其他月資料（月底收盤）當月底就知道，不延後。",
                       f"日資料壞值：價格類標的某天相對前後一天都反向跳 {SPIKE * 100:.0f}% 以上、前後一天又彼此接近時，視為壞值，事件中、事件後、清單改用前一個有效收盤；"
                       "另有查證過的個別修正與例外（研究表裡列出）。事前段落用原始資料。",
                       "「錢往哪裡跑」是依漲跌排名，不是實際的資金流向；標「個股」的是單一公司股價。",
                       EXT_NOTE],
                top10=top10_site(rows, ctx))


# ───────────────────────── 讀寫 ─────────────────────────

def _atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
    return True


def _dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def load_impacts(out_dir=OUT_DIR, log=print):
    """data/casestudy/impacts.json：陣列（每個事件一筆）或 {"events": [...]}；讀不到 → {}（網頁顯示「影響金額尚未整理」）。"""
    p = pathlib.Path(out_dir) / IMPACTS
    if not p.exists():
        return {}, False
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        items = d.get("events", []) if isinstance(d, dict) else d
        out = {}
        for x in items:
            if isinstance(x, dict) and x.get("id"):
                imps = [i for i in (x.get("impacts") or []) if isinstance(i, dict)]
                hd = x.get("headline") if isinstance(x.get("headline"), dict) else None
                out[x["id"]] = dict(background=x.get("background"), notes=x.get("notes"),
                                    headline={k: hd.get(k) for k in ("usd_bn", "kind", "what", "source", "url")} if hd else None,
                                    impacts=[{k: i.get(k) for k in ("what", "usd_bn", "range_bn", "as_of", "source", "url", "source_quality", "kind")}
                                             for i in imps])
        return out, True
    except (OSError, ValueError, AttributeError) as e:
        log(f"[casestudy] 注意：{p} 讀不到（{e}），影響金額這次不顯示")
        return {}, False


def load_inputs(raw_dir=RAW, log=print):
    """CLI 用：從 data/raw 重建月格與序列（和 analysis.run 相同的做法，但只讀不寫、不 activate 設定）。"""
    from . import analysis as AN
    from . import settings as ST
    from . import vixterm as VT
    raw_dir = pathlib.Path(raw_dir)
    st = ST.cur()
    sraw = json.loads((raw_dir / "series.json").read_text(encoding="utf-8"))
    vals = VT.augment(sraw["values"], st, raw_dir=raw_dir, log=log)
    g = AN.Grid(vals)
    series = AN.build_series(g, vals)
    daily = json.loads((raw_dir / "daily_cascade.json").read_text(encoding="utf-8"))["series"]
    ap = raw_dir / "annual.json"
    annual = json.loads(ap.read_text(encoding="utf-8")) if ap.exists() else {}
    return g, series, daily, annual, st


def build(g, series, log=print, raw_dir=RAW, out_dir=OUT_DIR, annual=None):
    """analysis.run 呼叫：算全部事件的研究表，寫 data/casestudy/。失敗由呼叫端記警告（SOFT_FAILS），不影響其他產出。"""
    from . import settings as ST
    raw_dir, out_dir = pathlib.Path(raw_dir), pathlib.Path(out_dir)
    p = raw_dir / "daily_cascade.json"
    if not p.exists():
        log("[casestudy] 找不到 data/raw/daily_cascade.json，略過事件研究")
        return None
    daily = json.loads(p.read_text(encoding="utf-8"))["series"]
    if annual is None:
        ap = raw_dir / "annual.json"
        annual = json.loads(ap.read_text(encoding="utf-8")) if ap.exists() else {}
    st = ST.cur()
    impacts, present = load_impacts(out_dir, log=log)
    ctx = prepare(g, series, daily, annual, st.events, st.cats, triggers_of(series, st), impacts)
    rows, tabs = build_all(ctx, log=log)
    s = site(rows, tabs, ctx, present)
    changed = 0
    for tid, t in tabs.items():
        changed += _atomic(out_dir / "tables" / f"{tid}.json", _dump(t))
    keep = {f"{tid}.json" for tid in tabs}
    for stale in (out_dir / "tables").glob("*.json"):
        if stale.name not in keep:
            stale.unlink()
    _atomic(out_dir / "site.json", _dump(s))
    log(f"[casestudy] 事件研究 {len(tabs)} 個事件（{SINCE[:4]} 起；更新 {changed} 份研究表；外部影響金額 {'有' if present else '尚未整理'}，"
        f"{sum(1 for x in rows if x['ext_n'])} 個事件有數字）→ {out_dir}（site.json {(out_dir / 'site.json').stat().st_size / 1024:.0f} KB）")
    return dict(n=len(tabs), changed=changed)


# ───────────────────────── Markdown ─────────────────────────

def _md_cell(v):
    return str(v).replace("|", "／").replace("\n", " ")


def _md_table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(_md_cell(c) for c in row) + " |" for row in rows]
    return out


def markdown(tab, trig_plain=None):
    trig_plain = trig_plain or {}
    L = [f"# 事件研究：{tab['name']}（{tab['date']}）", "", f"> {DISCLAIMER}", ""]
    L += ["## 一、背景", "", f"- 日期：{tab['date']}{'（概略日）' if tab.get('approx') else ''}", f"- 類別：{tab['cat_name']}",
          f"- 事件庫說明：{tab['note'] or '—'}"]
    ext = tab["background"].get("external")
    if ext and ext.get("impacts"):
        hd = ext.get("headline")
        L.append(f"- 外部影響金額（研究整理，附來源；不同性質的數字不能相加）。{EXT_NOTE}")
        if hd and hd.get("usd_bn") is not None:
            L.append(f"  - **代表數字**：{_usd(hd['usd_bn'])}〔{KIND_LABEL.get(hd.get('kind'), '其他')}〕{hd.get('what') or ''}")
        else:
            L.append("  - 代表數字：沒有（研究整理沒有挑出代表損失規模的一筆）")
        for i in ext["impacts"]:
            rng = i.get("range_bn")
            L.append(f"  - 〔{KIND_LABEL.get(i.get('kind'), '其他')}〕{_usd(i.get('usd_bn'))}"
                     + (f"（範圍 {_usd(rng[0])}～{_usd(rng[1])}）" if rng else "") + f"：{i.get('what')}｜{i.get('source') or ''}"
                     + (f"（{i.get('as_of')}）" if i.get("as_of") else "") + (f" {i.get('url')}" if i.get("url") else "")
                     + ("｜二手" if i.get("source_quality") == "secondary" else ""))
        if ext.get("notes"):
            L.append(f"  - 備註：{ext['notes']}")
    else:
        L.append("- 外部影響金額：尚未整理")
    imp = tab["impact"]
    L += [f"- 系統算得出的影響：事件後 60 個交易日內 S&P 500 最大跌幅 {_fmt(imp['spx_dd'])}%、VIX 最高 {_fmt(imp['vix_max'])}、"
          f"美國 10 年殖利率 {_u(imp['tnx'], 'bp')}（MSCI 全球：資料庫沒有）", ""]
    pre = tab["pre"]
    L += ["## 二、事前（事件前 12 個月，只用事件日以前的資料）", ""]
    if pre:
        L += [f"資料截止：月資料到 {pre['cutoff']}；基準率只用結果在事件前已揭曉的月份（到 {pre['outcome_until']}）。"
              + (f"{pre['lag']['rule']}（{len(pre['lag']['series'])} 條序列）。" if pre.get("lag") else ""), "",
              "### 逐月亮著的訊號", ""]
        L += _md_table(["月份", "亮燈數", "亮著的訊號（★＝這個月新亮）"],
                       [[m["m"], m["n"], "、".join(("★" if i in m["new"] else "") + trig_plain.get(i, i) for i in m["on"]) or "—"]
                        for m in pre["months"]])
        am = pre["any_month"]
        L += ["", f"### 每個亮過的訊號＋基準率（平常任一個月：12 個月內大跌 {_fmt(am['drop_all'], 0)}%、同類事件 {_fmt(am['ev_all'], 0)}%；"
              f"{am['first']}～{am['last']}，共 {am['months_all']} 個月）", ""]
        L += _md_table(["訊號", "事件前 12 個月亮了幾個月", "事件前一個月", "事件前歷史亮過", "亮後 12 個月大跌", "以段計", "平常",
                        "亮後同類事件", "沒出事的段數"],
                       [[f"{s['plain']}（{s['label']}）" + ("（樣本少）" if s["small"] else ""), s["n_pre"], "亮" if s["last"] else "—",
                         f"{s['base']['months_on']} 個月／{s['base']['episodes']} 段",
                         f"{_fmt(s['base']['drop_m'], 0)}%", f"{s['base']['drop_e_k']}/{s['base']['episodes']}",
                         f"{_fmt(s['base']['drop_all'], 0)}%", f"{_fmt(s['base']['ev_m'], 0)}%", s["base"]["quiet"]]
                        for s in pre["signals"]])
        L += ["", "### 關鍵序列（值／過去 10 年百分位）", ""]
        L += _md_table(["序列"] + [f"{k} 個月前" for k in PRE_AT] + ["事件前一日"],
                       [[k["name"] + (f"（{k['unit']}）" if k["unit"] else "")] +
                        [(f"{_fmt(p['v'], 2)}／{_fmt(p['pct'], 0)}" if p["v"] is not None else "—") for p in k["points"]] for k in pre["keys"]])
        notes = [f"{k['name']}：{k['note']}" for k in pre["keys"] if k["note"]]
        if notes:
            L += [""] + [f"- {n}" for n in notes]
    else:
        L.append("資料不足。")
    dur = tab["during"]
    L += ["", f"## 三、事件中（事件前後 {dur['days']} 個交易日）", ""]
    L += _md_table(["資產", "事件前 10 日", "事件後 10 日", "平常 10 日", "和平常的差", "幾倍平常波動", "前後 21 天最大跌幅／區間"],
                   [[a["name"] + (f"（代理：{a['proxy']}）" if a["proxy"] else ""), _u(a["pre10"], a["unit"]), _u(a["post10"], a["unit"]),
                     _u(a["base10"], a["unit"]), _u(a["excess10"], a["unit"]), _fmt(a["z10"], 1, True),
                     (f"{_fmt(a['dd'])}%" if a["unit"] == "%" else f"{_fmt(a['range'])}{'bp' if a['unit'] == 'bp' else ' 點'}")]
                    for a in dur["assets"]])
    post = tab["post"]
    L += ["", "## 四、事件後", "", "### 報酬（括號內＝減掉平常的超額）", ""]
    L += _md_table(["資產"] + [POST_LABEL.get(int(w), f"{w} 日") for w in post["windows"]],
                   [[a["name"]] + [f"{_u(a['w%d' % w], a['unit'])}（{_u(a['x%d' % w], a['unit'])}）" if a[f"w{w}"] is not None else "—"
                                   for w in post["windows"]] for a in post["assets"]])
    L += ["", "### 錢往哪裡跑：漲最多與跌最多（依漲跌排名，不是資金流向；全部價格類標的）", ""]
    for f in post["flow"]:
        L.append(f"- {f['label']}：漲最多 {'、'.join(_fname(x) + ' ' + _u(x['v'], '%') for x in f['up'])}｜"
                 f"跌最多 {'、'.join(_fname(x) + ' ' + _u(x['v'], '%') for x in f['down'])}")
    if post.get("fixes"):
        L += ["", "- 日資料壞值已修正（改用前一個有效收盤）：" + "；".join(
            f"{x['name']} {x['date']} {x['was']} → {x['now']}（{x['why']}）" for x in post["fixes"])]
    t = post.get("tic")
    if t:
        L += ["", f"### 跨境資金：外國持有美國公債（十億美元，從 {t['base_month']} 起算）", ""]
        L += _md_table(["持有者", f"{t['base_month']} 持有"] + [f"{k} 個月後變化" for k in TIC_AT],
                       [[x["name"], _fmt(x["base"], 1)] + [_fmt(x[f"c{k}"], 1, True) for k in TIC_AT]
                        for x in ([t["total"]] if t.get("total") else []) + t["holders"]])
        L += ["", f"- {t['note']}"]
    L += ["", "## 資料顯示（只有事實，不含推論）", ""] + [f"- {x}" for x in tab["facts"]]
    L += ["", "## 可以拿去驗證的假說（程式依規則產生，下週驗）", ""]
    for i, x in enumerate(tab["hypotheses"], 1):
        L.append(f"{i}. {x['text']}" + ("（樣本少）" if x["small"] else ""))
        if x.get("check"):
            L.append(f"   - 怎麼驗：{x['check']}")
    L += ["", f"> {tab['full_base_note']}", ""]
    return "\n".join(L)


# ───────────────────────── 檢查 ─────────────────────────

def _garbage(ctx_in, day, seed=7, keep=None):
    """事件日（含）之後的日資料與事件月（含）之後的月資料全部換成亂數，年資料的事件年以後也換掉；事件日（含）之後的其他事件換成別的類別。"""
    rng = np.random.default_rng(seed)
    daily = {}
    for s, rec in ctx_in["daily"].items():
        i = bisect.bisect_left(rec["dates"], day)
        cl = list(rec["closes"][:i]) + [float(x) for x in rng.uniform(1, 1e4, len(rec["closes"]) - i)]
        daily[s] = dict(rec, closes=cl)
    g = ctx_in["g"]
    cm = g.pos.get(day[:7], len(g.months))
    arr = {k: np.concatenate([v[:cm], rng.uniform(-1e3, 1e3, len(v) - cm)]) for k, v in g.arr.items()}
    g2 = _G(g.months, arr)
    g2.end = getattr(g, "end", len(g.months) - 1)
    ann = copy.deepcopy(ctx_in["annual"])
    for blk in ("policy",):
        for c, vals in (ann.get(blk) or {}).items():
            for m in list(vals):
                if m >= day[:7]:
                    vals[m] = float(rng.uniform(-50, 50))
    for c, vals in (ann.get("cpi") or {}).items():
        for y in list(vals):
            if int(y) >= int(day[:4]):
                vals[y] = float(rng.uniform(-50, 50))
    evs = [dict(e, cat="zzz") if e["date"] >= day and e["id"] != keep else e for e in ctx_in["events"]]
    return g2, daily, ann, evs


def leak_ok(g, series, daily, annual, events, cats, triggers, ev_id, log=print):
    ev = next(e for e in events if e["id"] == ev_id)
    ctx = prepare(g, series, daily, annual, events, cats, triggers)
    a = pre_section(ev, ctx)
    g2, d2, a2, e2 = _garbage(dict(daily=daily, g=g, annual=annual, events=events), ev["date"], keep=ev_id)
    ctx2 = prepare(g2, series, d2, a2, e2, cats, triggers)
    b = pre_section(next(e for e in e2 if e["id"] == ev_id), ctx2)
    same = _dump(a) == _dump(b)
    log(f"[casestudy] 偷看檢查 {ev_id}（{ev['date']}）：" + ("通過（事件日之後換成亂數，事前段落一位元不變）" if same else "失敗：事前段落變了"))
    return same


def leakcheck(ev_id, raw_dir=RAW):
    g, series, daily, annual, st = load_inputs(raw_dir, log=lambda *_: None)
    ev_id = ALIASES.get(ev_id, ev_id)
    return leak_ok(g, series, daily, annual, st.events, st.cats, triggers_of(series, st), ev_id)


def checkbase(trig_id, ev_id, raw_dir=RAW):
    """基準率手算：直接從月狀態矩陣與 S&P 500 日收盤逐月數，和 pre_section 的結果比對。"""
    g, series, daily, annual, st = load_inputs(raw_dir, log=lambda *_: None)
    from . import chains as CH
    ev_id = ALIASES.get(ev_id, ev_id)
    trig = triggers_of(series, st)
    ev = next(e for e in st.events if e["id"] == ev_id)
    t = next(x for x in trig if x["id"] == trig_id)
    cm = g.months.index(ev["date"][:7])
    vals = CH.transform(g, t["sid"], t["op"], series[t["sid"]]["kind"])
    spx = daily["^GSPC"]
    dates, c = spx["dates"], spx["closes"]
    lit = big_n = all_n = all_big = 0
    lines = []
    for i in range(cm - 12):                     # t ≤ 事件月 − 13；「平常」＝全部結果已揭曉的月份（不管這個訊號那時有沒有值）
        v = vals[i]
        m = g.months[i]
        a = max(k for k, d in enumerate(dates) if d <= m + "-31")
        mend = month_add(m, 12)
        b = max(k for k, d in enumerate(dates) if d <= mend + "-31")
        if b <= a or dates[b] >= ev["date"]:
            continue
        lo = min(c[a + 1:b + 1])
        big = (1 - lo / c[a]) * 100 >= DROP_THR
        on = math.isfinite(v) and ((v >= t["thr"]) if t["cmp"] == ">=" else (v <= t["thr"]))
        all_n += 1
        all_big += big
        if on:
            lit += 1
            big_n += big
            lines.append(f"{m} 值 {v:.2f} → 12 個月內最大跌幅 {(1 - lo / c[a]) * 100:.1f}%{' 大跌' if big else ''}")
    ctx = prepare(g, series, daily, annual, st.events, st.cats, trig)
    s = next((x for x in pre_section(ev, ctx)["signals"] if x["id"] == trig_id), None)
    print(f"手算：{t['label']}，事件 {ev['name']}（{ev['date']}）以前、結果已揭曉的月份")
    print("\n".join("  " + x for x in lines))
    print(f"手算：亮 {lit} 個月、其中大跌 {big_n}（{100 * big_n / lit if lit else 0:.1f}%）；平常 {all_big}/{all_n}（{100 * all_big / all_n:.1f}%）")
    if s is None:
        print("模組：這個訊號在事件前 12 個月沒有亮過（事前段落不列），只比對手算數字")
        return True
    b = s["base"]
    print(f"模組：亮 {b['months_on']} 個月、大跌 {b['drop_m_k']}（{b['drop_m']}%）；平常 {b['drop_all_k']}/{b['months_all']}（{b['drop_all']}%）")
    ok = b["months_on"] == lit and b["drop_m_k"] == big_n and b["months_all"] == all_n and b["drop_all_k"] == all_big
    print("一致" if ok else "不一致")
    return ok


def _synth():
    """合成資料：1995-01～2012-12 月格、S&P 500 日資料（2008 年大跌）、兩個訊號、三個事件。"""
    from . import analysis as AN
    months = AN.month_range("1995-01", "2012-12")
    rng = np.random.default_rng(3)
    n = len(months)
    a = np.cumsum(rng.normal(0, 1, n)) + 50
    b = np.where((np.arange(n) % 40) < 6, 10.0, 0.0)       # 每 40 個月亮 6 個月
    g = _G(months, {"x1": a, "x2": b})
    g.end = n - 1
    series = {"x1": dict(kind="price"), "x2": dict(kind="level")}
    trig = [dict(id="t_up", sid="x1", op="chg3", cmp=">=", thr=2.0, label="x1 3 個月漲 ≥ 2%", plain="x1 上漲", theme="股市"),
            dict(id="t_on", sid="x2", op="level", cmp=">=", thr=5.0, label="x2 ≥ 5", plain="x2 亮", theme="利率")]
    d0 = dt.date(1990, 1, 1)
    days, px = [], []
    p = 100.0
    k = 0
    while d0 <= dt.date(2012, 12, 31):
        if d0.weekday() < 5:
            k += 1
            shock = -0.004 if dt.date(2008, 6, 1) <= d0 <= dt.date(2009, 3, 1) else 0.0
            p *= math.exp(0.0003 + shock + 0.008 * math.sin(k / 7.0))
            days.append(d0.isoformat())
            px.append(p)
        d0 += dt.timedelta(days=1)

    def mk(name, scale=1.0, off=0.0):
        return dict(name=name, dates=days, closes=[x * scale + off for x in px])
    daily = {"^GSPC": mk("S&P 500"), "^VIX": mk("VIX", 0.0, 20.0), "^TNX": mk("十年", 0.0, 4.0), "^IRX": mk("三月", 0.0, 3.0),
             "HYG": mk("HYG", 0.5), "TLT": mk("TLT", 0.3, 50), "GC=F": mk("黃金", 3.0), "CL=F": mk("油", 0.4),
             "XLF": mk("金融", 0.2), "DX-Y.NYB": mk("美元", 0.0, 90.0), "^NDX": mk("NDX", 2.0), "HG=F": mk("銅", 0.03)}
    for i, s in enumerate(["^VIX", "^TNX", "^IRX", "DX-Y.NYB"]):
        daily[s]["closes"] = [daily[s]["closes"][j] + 0.5 * math.sin(j / (11.0 + i)) for j in range(len(days))]
    events = [dict(id="e1", date="2001-09-17", cat="crisis", name="事件一"), dict(id="e2", date="2008-09-15", cat="crisis", name="事件二", note="說明"),
              dict(id="e3", date="2010-05-06", cat="crash", name="事件三")]
    annual = dict(policy={"US": {m: 3.0 + 0.1 * (i % 7) for i, m in enumerate(months)}},
                  cpi={"USA": {str(y): 2.0 + 0.1 * (y % 5) for y in range(1995, 2013)}},
                  tic={"grand total": {m: 1000.0 + i for i, m in enumerate(months)}, "japan": {m: 500.0 + 0.5 * i for i, m in enumerate(months)}})
    return g, series, daily, annual, events, [("crisis", "金融危機"), ("crash", "崩盤")], trig


def _selftest():
    import tempfile
    fails = []

    def ok(c, msg):
        print(("  PASS " if c else "  FAIL ") + msg)
        if not c:
            fails.append(msg)
    g, series, daily, annual, events, cats, trig = _synth()
    ctx = prepare(g, series, daily, annual, events, cats, trig)
    ev = events[1]
    pre = pre_section(ev, ctx)
    ok(pre["cutoff"] == "2008-08" and pre["outcome_until"] == "2007-08", f"事前截止：月資料到事件前一個月、結果揭曉到事件月 − 13（{pre['cutoff']}／{pre['outcome_until']}）")
    ok([m["m"] for m in pre["months"]] == [month_add("2008-09", -k) for k in range(12, 0, -1)], "逐月列事件前 12 個月")
    # (a) 偷看檢查：事件日之後換成垃圾，事前段落一位元不變；反過來改事件前的資料一定會變（檢查本身有效）
    ok(leak_ok(g, series, daily, annual, events, cats, trig, "e2", log=lambda *_: None), "偷看檢查：事件日之後換成亂數，事前段落不變")
    d_bad = copy.deepcopy(daily)
    i = idx_before(d_bad["^VIX"]["dates"], "2008-08-15")
    d_bad["^VIX"]["closes"][i] = 99.0
    ok(_dump(pre_section(ev, prepare(g, series, d_bad, annual, events, cats, trig))) != _dump(pre), "對照：改事件前的資料，事前段落會變（檢查有效）")
    # (b) 基準率手算：訊號 t_on（x2 ≥ 5，每 40 個月亮 6 個月）
    on, okm = masks(g, series, trig, g.pos["2008-08"])
    spx = ctx["recs"]["^GSPC"]
    me = month_end_idx(spx["dates"], ctx["months"])
    dr = drops_12m(spx["c"], me, ctx["months"])
    last_t = g.pos["2008-09"] - 13
    lit = [t for t in range(last_t + 1) if on[1, t] and math.isfinite(dr[t])]
    s = next(x for x in pre["signals"] if x["id"] == "t_on") if any(x["id"] == "t_on" for x in pre["signals"]) else None
    b = s["base"] if s else base_rate(on[1], okm[1], dr, event_hits(ctx["months"], events, "crisis", "2008-09-15"), last_t, ctx["months"])
    ok(b["months_on"] == len(lit) and b["drop_m_k"] == sum(1 for t in lit if dr[t] >= DROP_THR), f"基準率＝逐月手數（亮 {len(lit)} 個月）")
    ok(b["episodes"] == len(episodes(lit)) and b["episodes"] == len([t for t in lit if t == 0 or not on[1, t - 1]]), f"段數＝亮起的次數（{b['episodes']} 段）")
    # 同類事件：e1（2001-09）在 2000-09～2001-08 亮燈月的 12 個月內
    hits = event_hits(ctx["months"], events, "crisis", before="2008-09-15")
    ok(hits[g.pos["2001-08"]] and hits[g.pos["2000-09"]] and not hits[g.pos["2000-08"]] and not hits[g.pos["2001-09"]], "同類事件：之後 1～12 個月內")
    ok(not event_hits(ctx["months"], events, "crisis", before="2008-09-15")[g.pos["2008-08"]], "同類事件只數事件日以前的")
    # (c) 大跌：手算一個月
    t0 = g.pos["2008-03"]
    a0, b0 = me[t0], me[t0 + 12]
    want = 100 * (1 - min(spx["c"][a0 + 1:b0 + 1]) / spx["c"][a0])
    ok(abs(dr[t0] - want) < 1e-9 and dr[t0] >= DROP_THR, f"12 個月最大跌幅（2008-03 起 {want:.1f}%）")
    # (d) 事件中／事件後和 cascade 同口徑（對數報酬、基準日＝事件前最後一個收盤、平常＝中位數）
    from . import cascade as CA
    dur = during_section(ev, ctx)
    sx = next(x for x in dur["assets"] if x["id"] == "^GSPC")
    c = spx["c"]
    i0 = idx_before(spx["dates"], ev["date"])
    ok(sx["base_date"] == "2008-09-12" and sx["log10"] == r(CA._change(c, i0, 10, "%"))
       and sx["post10"] == r(simple(CA._change(c, i0, 10, "%"), "%")), "事件後 10 日＝cascade._change（基準＝事件前最後一個收盤；顯示換成簡單報酬）")
    ok(sx["pre10"] == r(simple(CA._change(c, i0 - 10, 10, "%"), "%")), "事件前 10 日＝cascade 的 pre")
    ok(abs(simple(-96.8, "%") + 62.0) < 0.1 and simple(5.0, "bp") == 5.0, "對數 → 簡單報酬（−96.8% → −62.0%）；bp 不換")
    cb = CA.baseline(dict(closes=list(c)), "^GSPC")
    ok(r(ctx["base"]["^GSPC"][42]) == cb["w42"] and r(ctx["base"]["^GSPC"][10]) == cb["w10"], "平常＝cascade.baseline 的中位數")
    ok(len(sx["path"]) == 2 * IN_DAYS + 1 and sx["path"][IN_DAYS] == 0.0, "路徑 −10～+10、基準日為 0")
    post = post_section(ev, ctx)
    p63 = next(x for x in post["all"] if x["id"] == "^GSPC")
    lv = change(c, i0, i0 + 63, "%")
    ok(p63["l63"] == r(lv) and p63["w63"] == r(simple(lv, "%")) and p63["x63"] == r(simple(lv, "%") - simple(ctx["base"]["^GSPC"][63], "%")), "事件後 3 個月與超額")
    ok(post["tic"] and post["tic"]["total"]["c6"] == 6.0, "TIC：事件前一個月起算 6 個月變化")
    imp = list_impact(ev, ctx)
    seg = c[i0 + 1:i0 + 61]
    ok(imp["spx_dd"] == r(100 * (1 - seg.min() / c[i0]), 1) and imp["msci_dd"] is None, "清單：60 個交易日最大跌幅；MSCI 沒有資料 → 空")
    # (d2) 單日尖刺：換成前一個收盤；查證過的真行情不換；只用在事件中／事件後（事前段落用原始資料）
    cc = np.array([100.0, 101.0, 130.0, 100.5, 102.0, 80.0, 82.0])
    fixed, fx = despike("ZZ", [f"2000-01-0{i + 1}" for i in range(7)], cc)
    ok(fixed[2] == 101.0 and len(fx) == 1 and fx[0]["date"] == "2000-01-03" and fixed[5] == 80.0, "尖刺：前後都反向跳 ≥ 15% 才換（真的下跌、沒彈回的不換）")
    SPIKE_REAL[("ZZ", "2000-01-03")] = "測試"
    ok(despike("ZZ", [f"2000-01-0{i + 1}" for i in range(7)], cc)[1] == [], "查證過的真行情不換")
    del SPIKE_REAL[("ZZ", "2000-01-03")]
    d_sp = copy.deepcopy(daily)
    j = idx_before(d_sp["CL=F"]["dates"], "2008-09-12")
    d_sp["CL=F"]["closes"][j] *= 1.5
    ctx_sp = prepare(g, series, d_sp, annual, events, cats, trig)
    ok(next(a for a in post_section(ev, ctx_sp)["all"] if a["id"] == "CL=F")["w21"] == next(a for a in post_section(ev, ctx)["all"] if a["id"] == "CL=F")["w21"]
       and post_section(ev, ctx_sp)["fixes"], "基準日的尖刺被換掉，事件後報酬不受影響並列出修正")
    ok(all(x.get("stock") is False for f in post["flow"] for x in f["up"] + f["down"]) and "^GSPC".endswith(STOCK_SUFFIX) is False
       and "2330.TW".endswith(STOCK_SUFFIX), "個股標記")
    # (d3) 公布延遲：事件在月初 → 月均價序列的前一個月不用
    ev_early = dict(id="e4", date="2008-09-03", cat="crisis", name="月初事件")
    p_on = pre_section(ev_early, prepare(g, series, daily, annual, events, cats, trig, averaged={"x2"}))
    p_off = pre_section(ev_early, prepare(g, series, daily, annual, events, cats, trig, averaged=set()))
    lit08 = lambda P: "t_on" in next(m for m in P["months"] if m["m"] == "2008-08")["on"]  # noqa: E731
    ok(lit08(p_off) and not lit08(p_on) and p_on["lag"]["series"] == ["x2"] and p_off["lag"] is None, "月初事件：月均價序列再往前一個月")
    ok(pre_section(dict(ev_early, date="2008-09-08"), prepare(g, series, daily, annual, events, cats, trig, averaged={"x2"}))["lag"] is None, "第 6 天以後不延後")
    # (d4) 「平常」統一：每列＝表頭
    ok(all(x["base"]["drop_all"] == pre["any_month"]["drop_all"] and x["base"]["months_all"] == pre["any_month"]["months_all"] for x in pre["signals"]),
       "每個訊號的「平常」＝表頭的同一個數字（同一個分母）")
    # (e) 全部組裝、事實句、假說、Markdown、寫檔（暫存目錄，不寫正式 data/）
    rows, tabs = build_all(ctx, since="2000-01-01")
    ok([x["id"] for x in rows] == sorted([x["id"] for x in rows], key=lambda k: -(next(y for y in rows if y["id"] == k)["spx_dd"] or -1)), "清單依 S&P 500 最大跌幅排序")
    t2 = tabs["e2"]
    ok(t2["facts"] and all("可能" not in x and "因為" not in x for x in t2["facts"]), "事實句：有、不含推論字眼")
    ok(all(h["text"] for h in t2["hypotheses"]), f"假說 {len(t2['hypotheses'])} 則")
    md = markdown(t2, {x["id"]: x["plain"] for x in trig})
    ok(md.startswith("# 事件研究：事件二") and "## 二、事前" in md and DISCLAIMER in md and "尚未整理" in md, "Markdown 四段＋常駐提醒＋影響金額尚未整理")
    with tempfile.TemporaryDirectory() as td:
        d = pathlib.Path(td)
        (d / IMPACTS).write_text(json.dumps([
            dict(id="e2", name="x", impacts=[dict(what="損失", usd_bn=123.4, source="測試", url="http://example.invalid", kind="market_loss"),
                                             dict(what="紓困", usd_bn=999.0, source="測試", kind="rescue_outlay", source_quality="secondary")],
                 headline=dict(usd_bn=123.4, kind="market_loss", what="損失")),
            dict(id="e1", name="y", impacts=[dict(what="紓困", usd_bn=5000.0, kind="rescue_outlay")], headline=None)]), encoding="utf-8")
        imp_map, present = load_impacts(d, log=lambda *_: None)
        ok(present and imp_map["e2"]["impacts"][0]["usd_bn"] == 123.4, "讀 impacts.json")
        (d / IMPACTS).write_text("{壞掉", encoding="utf-8")
        ok(load_impacts(d, log=lambda *_: None) == ({}, False), "impacts.json 壞掉 → 當作沒有")
        ctx3 = prepare(g, series, daily, annual, events, cats, trig, imp_map)
        r3, t3 = build_all(ctx3, since="2000-01-01")
        ok(next(x for x in r3 if x["id"] == "e2")["ext_max"] == 123.4 and next(x for x in r3 if x["id"] == "e1")["ext_max"] is None,
           "外部估計只用 headline（紓困 5000 不算、沒有 headline → 空）")
        md3 = markdown(t3["e2"])
        ok("代表數字" in md3 and "〔紓困或支出（不是損失）〕" in md3 and "二手" in md3 and EXT_NOTE in md3, "Markdown：代表數字、種類白話標籤、二手、口徑提醒")
        s = site(r3, t3, ctx3, True)
        ok(s["default"] in t3 and s["disclaimer"] == DISCLAIMER, "網站資料：預設事件與常駐提醒")
        ok(list(s)[-1] == "top10" and s["top10"]["note"] == TOP10_NOTE, "網站資料：top10 加在最後（既有鍵位元組不變）")
    # (f) 前 10 大危機段（合成價格，手算）：A、B 跌幅窗重疊；C 沒回到高點又跌更低 → 熊市延續；D 回到高點之後 → 另一段
    days = [(dt.date(2000, 1, 3) + dt.timedelta(days=k)).isoformat() for k in range(300)]
    c = np.empty(300)
    c[:50], c[50:60] = 100.0, 120.0
    c[60:90] = np.linspace(120, 90, 30)
    c[90:130] = 95.0
    c[130:161] = np.linspace(95, 80, 31)
    c[161:200] = np.linspace(80, 125, 39)
    c[200:300] = 125.0
    c[201:231] = np.linspace(125, 112.5, 30)
    c[231:261] = np.linspace(112.5, 125, 30)
    vx = dict(name="VIX", dates=days, c=np.where(np.arange(300) == 100, 50.0, 20.0))
    sctx = dict(recs={"^GSPC": dict(name="S&P 500", dates=days, c=c), "^VIX": vx},
                impacts={"A": dict(impacts=[dict(kind="market_loss", usd_bn=100.0), dict(kind="rescue_outlay", usd_bn=999.0)]),
                         "C": dict(impacts=[dict(kind="market_loss", usd_bn=200.0, what="c")]),
                         "D": dict(impacts=[dict(kind="forecast_loss", usd_bn=5.0)])})
    sev = [dict(id=k, name=f"事件{k}", date=days[i]) for k, i in (("A", 70), ("B", 80), ("C", 140), ("D", 220))]
    srows = [dict(e, **list_impact(e, sctx)) for e in sev]
    sg = crisis_segments(srows, sctx)
    s1, s2 = sg[0], sg[1]
    rec = next(t for t in range(160, 300) if c[t] >= 120)
    ok([e["id"] for e in s1["events"]] == ["A", "B", "C"] and [e["id"] for e in s2["events"]] == ["D"], "危機段：跌幅窗重疊合併＋熊市延續；回到高點之後另起一段")
    ok(s1["dd"] == r(100 * (1 - 80 / 120), 1) and s1["peak_date"] == days[50] and s1["trough_date"] == days[160] and s1["fall_days"] == 110
       and s1["recovery_days"] == rec - 160 and s1["vix_max"] == 50.0, f"危機段數字手算（−33.3%、跌 110 天、恢復 {rec - 160} 天、VIX 50）")
    ok(s2["dd"] == 10.0 and s2["rank"] == 2 and s1["rank"] == 1 and s2["recovery_days"] == 30, "第二段 −10%、名次依跌幅")
    ok([(e["kind"], e["usd_bn"], e["event"]) for e in s1["ext"]] == [("market_loss", 200.0, "C")] and s1["ext_rank"] == 1 and "ext_rank" not in s2
       and s2["ext"][0]["kind"] == "forecast_loss", "外部：損失類各取最大、紓困不算；外部名次只比市值蒸發")
    # (f2) 低點落在事件空檔（2008→2009-03 那種）：X 的跌幅窗只到第 79 天，真正低點在第 120 天、中間沒有事件；
    #      Y 是反彈途中的小回檔（< 10%、還沒回到 X 的高點）→ 併進 X 段、標反彈、不取外部數字；Z 雖然也還沒回到高點，但自己跌 15% → 另一段（2010 那種）
    c = np.empty(400)
    c[:20] = 100.0
    c[20:121] = np.linspace(100, 50, 101)
    c[121:161] = np.linspace(50, 70, 40)
    c[161:171] = np.linspace(70, 66.5, 10)
    c[171:221] = np.linspace(66.5, 90, 50)
    c[221:231] = 90.0
    c[231:261] = np.linspace(90, 76.5, 30)
    c[261:400] = np.linspace(76.5, 110, 139)
    days = [(dt.date(2001, 1, 1) + dt.timedelta(days=k)).isoformat() for k in range(400)]
    gctx = dict(recs={"^GSPC": dict(name="S&P 500", dates=days, c=c)}, impacts={"Y": dict(impacts=[dict(kind="market_loss", usd_bn=9e3)])})
    gev = [dict(id=k, name=f"事件{k}", date=days[i]) for k, i in (("X", 20), ("Y", 150), ("Z", 230))]
    gs = crisis_segments([dict(e, **list_impact(e, gctx)) for e in gev], gctx)
    g1 = next(x for x in gs if x["main"] == "X")
    g3 = next(x for x in gs if x["main"] == "Z")
    rec = next(t for t in range(120, 400) if c[t] >= 100)
    ok(g1["trough_date"] == days[120] and g1["dd"] == 50.0 and g1["fall_days"] == 120 and g1["recovery_days"] == rec - 120,
       f"低點落在事件空檔：搜尋延伸到回到高點或下一段開始（−50%、跌 120 天、恢復 {rec - 120} 天；只看跌幅窗會停在第 79 天）")
    ok([(e["id"], e["rebound"]) for e in g1["events"]] == [("X", False), ("Y", True)] and g1["ext"] == [], "反彈途中的小回檔併進上一段、標反彈、不取外部數字")
    ok([e["id"] for e in g3["events"]] == ["Z"] and g3["dd"] == 15.0 and len(gs) == 2, "還沒回到高點但自己跌 ≥ 10% → 另一段")
    md10 = markdown_top10(dict(note=TOP10_NOTE, rules=TOP10_RULES, n=TOP_N, n_segments=len(sg), segments=sg))
    ok(TOP10_NOTE in md10 and "−33.3%" in md10 and "事件A" in md10, "--top10 --md")
    with tempfile.TemporaryDirectory() as td:
        d = pathlib.Path(td)
        (d / IMPACTS).write_text(json.dumps([dict(id="e1", impacts=[dict(usd_bn=1.0, url="u1")])], ensure_ascii=False, indent=1), encoding="utf-8")
        (d / "add.json").write_text(json.dumps(dict(events=[dict(id="e1", impacts=[dict(usd_bn=1.0, url="u1"), dict(usd_bn=2.0, url="u2")]),
                                                           dict(id="zz", impacts=[dict(usd_bn=3.0)])])), encoding="utf-8")
        n1, n2 = add_impacts(d / "add.json", d, log=lambda *_: None), add_impacts(d / "add.json", d, log=lambda *_: None)
        got = json.loads((d / IMPACTS).read_text(encoding="utf-8"))
        ok(n1 == 1 and n2 == 0 and [i["usd_bn"] for i in got[0]["impacts"]] == [1.0, 2.0] and list(d.glob("impacts.json.bak-*")),
           "--add-impacts：只新增、重跑不重複、留 .bak、沒有的事件略過")
    print("CASESTUDY SELFTEST " + ("PASSED" if not fails else f"FAILED（{len(fails)}）"))
    return 0 if not fails else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="事件研究（Case Study）")
    ap.add_argument("--event", help=f"事件代碼（例 lehman；lehman08 也可以）；預設 {DEFAULT_EVENT}")
    ap.add_argument("--md", action="store_true", help="印出 Markdown 版研究表")
    ap.add_argument("--build", action="store_true", help="重算全部事件、寫 data/casestudy/（不經過 analyze）")
    ap.add_argument("--raw-dir", default=str(RAW))
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--leakcheck", metavar="EVENT")
    ap.add_argument("--checkbase", metavar="TRIGGER")
    ap.add_argument("--top10", action="store_true", help="前 10 大危機段（配 --md 印 Markdown，否則印 JSON）")
    ap.add_argument("--add-impacts", metavar="FILE", help="把補查的外部數字併進 impacts.json（只新增、不改舊；先留 .bak）")
    ap.add_argument("--mechanism", metavar="EVENT", help="機制鏈（gfd/csknow.py；例 lehman08）：配 --md 印 Markdown（含超額報酬拆解清單），否則印 JSON")
    ap.add_argument("--institutions", action="store_true", help="10 家機構 20 年策略檔案（gfd/csknow.py）：配 --md 印 Markdown，否則印 JSON")
    ap.add_argument("--scale", action="store_true", help="11 家規模排名、橋水輪廓、波克夏逐年、大跌紀錄（gfd/csknow.py）：配 --md 印 Markdown，否則印 JSON")
    a = ap.parse_args(argv)
    if a.selftest:
        rc = _selftest()
        from . import csknow as CK
        return max(rc, CK._selftest())
    if a.scale:
        from . import csknow as CK
        try:
            S = CK.load_scale_all()
        except CK.KnowledgeError as e:
            print(f"知識檔格式錯：{e}", file=sys.stderr)
            return 1
        if S is None:
            print("沒有規模檔（settings/knowledge/inst_scale.toml 等四份）", file=sys.stderr)
            return 1
        print(CK.markdown_scale(S) if a.md else json.dumps(S, ensure_ascii=False, indent=1), end="" if a.md else "\n")
        return 0
    if a.mechanism or a.institutions:
        from . import csknow as CK
        try:
            p = pathlib.Path(a.raw_dir) / "daily_cascade.json"
            P = CK.payload(json.loads(p.read_text(encoding="utf-8"))["series"] if p.exists() else None)
        except CK.KnowledgeError as e:
            print(f"知識檔格式錯：{e}", file=sys.stderr)
            return 1
        if a.institutions:
            print(CK.markdown_institutions(P["institutions"]) if a.md else json.dumps(P["institutions"], ensure_ascii=False, indent=1), end="" if a.md else "\n")
            return 0
        ev = ALIASES.get(a.mechanism, a.mechanism)
        m = P["mech"].get(ev)
        if m is None:
            print(f"找不到事件 {a.mechanism} 的機制檔（settings/knowledge/mechanisms/；現有：{'、'.join(P['mech']) or '無'}）", file=sys.stderr)
            return 1
        print(CK.markdown_mechanism(m, P["checklist"]) if a.md else json.dumps(m, ensure_ascii=False, indent=1), end="" if a.md else "\n")
        return 0
    if a.leakcheck:
        return 0 if leakcheck(a.leakcheck, a.raw_dir) else 1
    if a.checkbase:
        return 0 if checkbase(a.checkbase, a.event or DEFAULT_EVENT, a.raw_dir) else 1
    if a.add_impacts:
        add_impacts(a.add_impacts, a.out_dir)
        return 0
    if a.top10:
        g, series, daily, annual, st = load_inputs(a.raw_dir, log=lambda *_: None)
        impacts, _ = load_impacts(a.out_dir, log=lambda *x: print(*x, file=sys.stderr))
        ctx = prepare(g, series, daily, annual, st.events, st.cats, triggers_of(series, st), impacts)
        evs = sorted((e for e in ctx["events"] if e["date"] >= SINCE), key=lambda e: e["date"])
        rows = [dict(id=e["id"], date=e["date"], name=e["name"], **list_impact(e, ctx)) for e in evs]
        T = top10_site(rows, ctx)
        print(markdown_top10(T) if a.md else json.dumps(T, ensure_ascii=False, indent=1))
        return 0
    if a.build:
        g, series, daily, annual, st = load_inputs(a.raw_dir)
        build(g, series, raw_dir=a.raw_dir, out_dir=a.out_dir, annual=annual)
        return 0
    if a.md:
        ev_id = ALIASES.get(a.event or DEFAULT_EVENT, a.event or DEFAULT_EVENT)
        g, series, daily, annual, st = load_inputs(a.raw_dir, log=lambda *_: None)
        trig = triggers_of(series, st)
        impacts, _ = load_impacts(a.out_dir, log=lambda *x: print(*x, file=sys.stderr))
        ctx = prepare(g, series, daily, annual, st.events, st.cats, trig, impacts)
        ev = next((e for e in st.events if e["id"] == ev_id), None)
        if ev is None:
            print(f"找不到事件 {ev_id}", file=sys.stderr)
            return 1
        rows, tabs = build_all(ctx, since=min(SINCE, ev["date"]))
        print(markdown(tabs[ev_id], {t["id"]: t.get("plain") or t["label"] for t in trig}))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
