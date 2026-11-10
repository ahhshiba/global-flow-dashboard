"""日線避險加深（2026-11-10）：系統化掃描（樣本外＋多重比較）、對沖比例與實際效果、穩定度、前向帳本。

這個檔案的「準則」區塊（站得住的定義、FDR q、成本假設、樣本外切點、穩定度門檻）在寫任何掃描程式、跑任何結果之前先 commit，
git log 可證；之後只能新增功能，不能為了結果改準則（要改就升 VERSION、在 README 寫理由，舊版本的帳本列照舊保留）。

被保護資產：gfd/config.py 的 HEDGE_DD_TARGETS（台股加權、S&P 500、那斯達克 100、費城半導體；門檻同日線版 10／10／10／15%）。
  比特幣沒有日線來源（本站沒有追蹤），不列。
候選避險工具：HEDGE_DD_ASSETS 全部（債券基金含息日線、黃金、美元指數、日圓、美元對新台幣、公用事業、必需消費、各股價指數），
  扣掉被保護資產自己。VIX 指數本身不能直接買（期貨／ETN 有轉倉損耗，本站也沒有它們的日線），不列為候選。
下跌事件：沿用 hedge.build_daily 的 zigzag（從波段高點跌 ≥ 門檻開始，從低點反彈 ≥ 門檻才確認見底；一段只算一次，
  事件彼此不重疊），1990-01-01 以後的高點；只用已確認見底的段（最後一段還沒確認的不算）。
報酬：每個事件「高點 → 低點」同一天（或之前最近一天，最多 7 天）的收盤，同 build_daily 的對齊方式。
  避險工具的日線先去尖峰：某一天和前後兩天都差 DESPIKE_K 倍以上、而且方向相反（跳出去又跳回來）就當缺值
  （已知：TWD=X 2011-10-25 的 1.80、2014-12-31 的 3.67；JPY=X 2008-12-08）。既有月線版與日線版不受影響。

統計（每一對 × 三段：全期、前段、後段）：
  事件數 n（避險工具在高點與低點都有資料的）、上漲次數與比例、中位數；
  「平常同長度期間」＝隨機起點、同樣長度的視窗（每個事件各抽一個，整個視窗都在同一段、兩端都有資料）；
  超額＝事件中位數 − 隨機視窗中位數的中位數；
  p＝隨機視窗中位數 ≥ 事件中位數的比例（單尾，(1＋次數)／(PERM＋1)）。
  亂數：每一對、每一段各自一個種子（SEED 與「被保護|避險|段」的 crc32），和既有 hedge.py 的亂數完全分開，
  不會讓既有輸出的數字變動，也不因清單順序改變而變。
分段（樣本外切點 SPLIT）：前段＝低點在切點以前的事件；後段＝高點在切點以後的事件；跨切點的事件只算全期。
  隨機視窗也只在同一段的日期範圍內抽。

站得住（事前定好，網頁只把這些標成「站得住」）：
  1. 前段、後段的事件數都 ≥ MIN_N_SEG；
  2. 前段、後段的事件中位數都 > 0（真的會漲，不只是跌得比平常少）；
  3. 每一對的 p＝max(p前段, p後段)（兩段都要超出運氣：交集—聯集檢定），所有配對一起做 Benjamini-Hochberg，q＝Q_FDR，
     通過的才算。配對數 m＝全部配對（含資料不足、無法檢定的，那些 p 記為 1），不先挑掉。

對沖比例（只對站得住的配對）：
  只用切點以前的資料（被保護資產與避險工具的日線都截在切點前一天，zigzag 在截斷後的資料上重跑）；
  下跌段內每 HR_STEP 個交易日一段、不重疊的報酬，最小變異對沖比例 h＝−Cov(被保護, 避險)／Var(避險)，限制在 [H_MIN, H_MAX]
  （每 1 元被保護資產，另外持有 h 元避險工具；上限 1＝不持有比本金還多的避險部位）。
  至少 HR_MIN_OBS 段報酬才估，不足就不給比例。
實際效果（切點以後，套用上面的 h，不再調整）：
  每個後段事件：加避險後＝被保護報酬＋h×避險報酬−h×成本×交易日數／252；平均跌幅、最慘一次各減少多少；
  切點以後每天再平衡的路徑：最大回撤（未避險 vs 加避險）；
  平常日子（不在任何下跌段的交易日）：避險部位每年的報酬貢獻（h×避險日報酬−h×成本／252，年化×252；負＝拖累）。
  成本 COST_PA：每年避險部位的 2%（保守：涵蓋 ETF 內扣 ≤ 0.5%、換匯價差、持有低利率貨幣（日圓）的利差損失；
  持有高利率貨幣（美元對新台幣多數年份）的利息收入不計入，所以對美元是高估成本）。

穩定度：每一對，以每年年底為窗尾、往回 ROLL_YEARS 年（高點落在窗內的事件）的上漲比例；
  窗內事件 ≥ ROLL_MIN 而且上漲比例 < FAIL_UP% 的窗＝失效。網頁列出站得住的配對失效的年份範圍。

前向帳本 data/hedge_ledger/（只增不改、寫入前 ledger.prev.json 備份、原子寫入、鎖；比照 gfd/xsection.py）：
  每週（ISO 週）第一次執行記一筆：當時站得住的清單與對沖比例；
  帳本開始後，被保護資產每出現一個新的已確認下跌事件（同一個 zigzag 定義、確認見底日在帳本第一筆之後）記一筆：
  事件判定只用確認見底日（含）以前的資料；各候選避險工具同一段的報酬，清單上的（以高點當天有效的週記錄為準）另算加避險後的報酬與少跌多少。
"""

# ───────────────────────── 準則（事前定好，見上方說明） ─────────────────────────
VERSION = "hd1"
SPLIT = "2016-01-01"          # 樣本外切點：前段找、後段驗
Q_FDR = 0.10                  # Benjamini-Hochberg 的 q
MIN_N_SEG = 5                 # 前段、後段各自至少幾個事件
PERM = 5000                   # 隨機起點視窗的抽樣次數
SEED = 20261110               # 亂數種子（再和配對與分段的 crc32 合成）
DESPIKE_K = 1.15              # 日線去尖峰：和前後兩天都差 15% 以上、方向相反
HR_STEP = 5                   # 對沖比例：下跌段內每 5 個交易日一段報酬
HR_MIN_OBS = 20               # 至少 20 段才估
H_MIN, H_MAX = 0.0, 1.0       # 對沖比例的範圍
COST_PA = 2.0                 # 成本：每年避險部位的 2%
ROLL_YEARS = 5                # 穩定度：滾動 5 年窗
ROLL_MIN = 3                  # 窗內至少 3 個事件才判斷
FAIL_UP = 50                  # 上漲比例低於 50% 的窗＝失效
START = "1990-01-01"          # 事件的高點從這天起（同 config.HEDGE_DD_START）

# ───────────────────────── 以下是實作（準則 commit 之後才寫） ─────────────────────────
import argparse            # noqa: E402
import copy                # noqa: E402
import csv                 # noqa: E402
import datetime as dt      # noqa: E402
import io                  # noqa: E402
import json                # noqa: E402
import math                # noqa: E402
import os                  # noqa: E402
import pathlib             # noqa: E402
import shutil              # noqa: E402
import sys                 # noqa: E402
import tempfile            # noqa: E402
import zlib                # noqa: E402

import numpy as np         # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
LDIR = ROOT / "data" / "hedge_ledger"
CSV_FILES = ("hedge_scan.csv", "hedge_weekly.csv", "hedge_events.csv")
SEGS = ("all", "pre", "post")
SEG_LABEL = {"all": "全期", "pre": "前段（2016 年以前）", "post": "後段（2016 年以後）"}
TPE = dt.timezone(dt.timedelta(hours=8))
NULL_MIN = 20                 # 一段裡可抽的隨機起點少於這個數就不檢定
WATCH_P = 0.05                # 觀察名單（事後加的顯示規則，見 scan）：兩段各自 p ≤ 0.05


def _r(x, nd=2):
    return None if x is None or not math.isfinite(float(x)) else round(float(x), nd)


# ───────────────────────── 資料 ─────────────────────────

def despike(vals, k=DESPIKE_K):
    """回傳要保留的布林遮罩：和前後兩個有效值都差 k 倍以上、方向相反的點拿掉（跳出去又跳回來的錯價）。"""
    v = np.asarray(vals, float)
    keep = np.isfinite(v) & (v > 0)
    idx = np.where(keep)[0]
    for j in range(1, len(idx) - 1):
        a, b, c = v[idx[j - 1]], v[idx[j]], v[idx[j + 1]]
        if (b / a > k and b / c > k) or (a / b > k and c / b > k):
            keep[idx[j]] = False
    return keep


def zigzag(px, thr):
    """同 hedge._zigzag_down，另外回傳確認見底的索引：[(高點, 低點, 確認日或 None)]。"""
    out, hi, lo, down = [], 0, None, False
    for i in range(1, len(px)):
        if not down:
            if px[i] > px[hi]:
                hi = i
            elif px[i] <= px[hi] * (1 - thr):
                down, lo = True, i
        else:
            if px[i] < px[lo]:
                lo = i
            elif px[i] >= px[lo] * (1 + thr):
                out.append((hi, lo, i))
                down, hi = False, i
    if down:
        out.append((hi, lo, None))
    return out


def load_inputs(cascade_raw, hedge_raw):
    """被保護資產與候選避險工具（日線）。被保護資產的處理同 build_daily（只留有限正值）；避險工具先去尖峰。"""
    from . import config as C
    from . import hedge as HG
    cas = (cascade_raw or {}).get("series", {})
    hed = (hedge_raw or {}).get("series", {})
    src = {"cascade": cas, "hedge": hed}
    prot = []
    for tid, sym, sid, thr in C.HEDGE_DD_TARGETS:
        if sym not in cas:
            continue
        P0 = np.array(cas[sym]["closes"], float)
        keep = np.isfinite(P0) & (P0 > 0)
        prot.append(dict(tid=tid, sym=sym, sid=sid, thr=thr, name=HG.shortlabel(sid, {}, cas[sym].get("name") or sym).strip(),
                         D=[d for d, k in zip(cas[sym]["dates"], keep) if k], P=P0[keep]))
    cands = []
    for key, file, hsym, hsid, hname, inv in C.HEDGE_DD_ASSETS:
        s = src[file].get(hsym)
        if not s:
            continue
        v = np.array(s["closes"], float)
        keep = despike(v)
        name = hname or HG._SHORT.get(hsid) or s.get("name") or hsym
        cands.append(dict(key=key, sym=hsym, name=name, inv=inv, D=[d for d, k in zip(s["dates"], keep) if k], V=v[keep],
                          spikes=[d for d, k, x in zip(s["dates"], keep, v) if not k and np.isfinite(x) and x > 0]))
    return prot, cands


def align(dates_t, d_src, v_src, upto=None):
    """同 hedge._align；upto＝只用這天（含）以前的來源資料（時點檢查用）。"""
    from . import hedge as HG
    if upto is not None:
        n = sum(1 for d in d_src if d <= upto)
        d_src, v_src = d_src[:n], v_src[:n]
    if not len(d_src):
        return np.full(len(dates_t), np.nan)
    return HG._align(dates_t, d_src, v_src)


def _ret(A, s0, s1, inv):
    with np.errstate(all="ignore"):
        return 100 * ((A[s0] / A[s1] - 1) if inv else (A[s1] / A[s0] - 1))


# ───────────────────────── 掃描 ─────────────────────────

def events_of(D, P, thr):
    """已確認見底的事件（高點在 START 以後）＋所有下跌段（含最後一段還沒確認的，算「平常日子」時要排除）。"""
    legs = zigzag(P, thr / 100)
    ev = [dict(a=a, b=b, c=c, hi=D[a], lo=D[b], conf=D[c], days=int(b - a), ret=float((P[b] / P[a] - 1) * 100))
          for a, b, c in legs if c is not None and D[a] >= START]
    for e in ev:
        e["seg"] = "pre" if e["lo"] < SPLIT else ("post" if e["hi"] >= SPLIT else None)
    return ev, legs


def seg_range(D, seg):
    s0 = next((i for i, d in enumerate(D) if d >= START), 0)
    sp = next((i for i, d in enumerate(D) if d >= SPLIT), len(D))
    return {"all": (s0, len(D)), "pre": (s0, sp), "post": (sp, len(D))}[seg]


def null_test(A, inv, evs, rets, rng_key, lo, hi):
    """隨機起點、同樣長度的視窗（整個在 [lo, hi) 內、兩端都有資料）。回 (p, 隨機中位數的中位數) 或 (None, None)。"""
    fin = np.isfinite(A)
    rng = np.random.default_rng([SEED, zlib.crc32(rng_key.encode("utf-8"))])
    draws = []
    for e, r in zip(evs, rets):
        if not np.isfinite(r):
            continue
        L = e["b"] - e["a"]
        if hi - L - lo <= 0:
            return None, None
        ok = np.where(fin[lo:hi - L] & fin[lo + L:hi])[0] + lo
        if len(ok) < NULL_MIN:
            return None, None
        s0 = ok[rng.integers(0, len(ok), size=PERM)]
        draws.append(_ret(A, s0, s0 + L, inv))
    if not draws:
        return None, None
    obs = float(np.median([r for r in rets if np.isfinite(r)]))
    med = np.median(np.vstack(draws), axis=0)
    return float((1 + np.sum(med >= obs)) / (PERM + 1)), float(np.median(med))


def bh(ps, q=Q_FDR):
    """Benjamini-Hochberg：回 (每個是否通過, 門檻 p)。"""
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    k = 0
    for rank, i in enumerate(order, 1):
        if ps[i] <= rank * q / m:
            k = rank
    thr = (k * q / m) if k else 0.0
    passed = [False] * m
    for rank, i in enumerate(order, 1):
        if rank <= k:
            passed[i] = True
    return passed, thr


def hedge_ratio(p, c):
    """最小變異對沖比例：只用 SPLIT 以前的資料（兩邊都截斷、zigzag 在截斷的資料上重跑）。回 (h, 用了幾段, 原始值)。"""
    cut = sum(1 for d in p["D"] if d < SPLIT)
    D, P = p["D"][:cut], p["P"][:cut]
    nh = sum(1 for d in c["D"] if d < SPLIT)
    A = align(D, c["D"][:nh], c["V"][:nh]) if nh else np.full(len(D), np.nan)
    xs, ys = [], []
    for a, b, cf in zigzag(P, p["thr"] / 100):
        if cf is None or D[a] < START:
            continue
        for s in range(a, b - HR_STEP + 1, HR_STEP):
            e = s + HR_STEP
            rh = _ret(A, s, e, c["inv"])
            if np.isfinite(rh):
                xs.append((P[e] / P[s] - 1) * 100)
                ys.append(float(rh))
    if len(xs) < HR_MIN_OBS:
        return None, len(xs), None
    x, y = np.array(xs), np.array(ys)
    var = float(np.var(y, ddof=1))
    if var <= 0:
        return None, len(xs), None
    raw = -float(np.cov(x, y, ddof=1)[0, 1]) / var
    return float(min(H_MAX, max(H_MIN, raw))), len(xs), raw


def effect(p, c, h, evs, rets, legs):
    """切點以後套用 h：後段事件的平均與最慘、每天再平衡路徑的最大回撤、平常日子每年的避險貢獻。"""
    D, P = p["D"], p["P"]
    A = align(D, c["D"], c["V"])
    cost = COST_PA / 100
    post = [(e, r) for e, r in zip(evs, rets) if e["seg"] == "post" and np.isfinite(r)]
    un = [e["ret"] for e, _ in post]
    hd = [e["ret"] + h * r - h * COST_PA * e["days"] / 252 for e, r in post]
    sp = next((i for i, d in enumerate(D) if d >= SPLIT), len(D))
    t = np.arange(max(sp, 1), len(D))
    rp = P[t] / P[t - 1] - 1
    with np.errstate(all="ignore"):
        rh = (A[t - 1] / A[t] - 1) if c["inv"] else (A[t] / A[t - 1] - 1)
    rh = np.where(np.isfinite(rh), rh, 0.0)
    contrib = h * rh - h * cost / 252
    vu, vh = np.cumprod(1 + rp), np.cumprod(1 + rp + contrib)
    mdd = lambda v: float(np.min(v / np.maximum.accumulate(v) - 1) * 100)      # noqa: E731
    in_leg = np.zeros(len(D), bool)
    for a, b, _ in legs:
        in_leg[a:b + 1] = True
    calm = ~in_leg[t] & ~in_leg[t - 1]
    return dict(n=len(post), mean_un=_r(np.mean(un)) if un else None, mean_h=_r(np.mean(hd)) if hd else None,
                saved=_r(np.mean(hd) - np.mean(un)) if un else None,
                worst_un=_r(min(un)) if un else None, worst_h=_r(min(hd)) if hd else None,
                mdd_un=_r(mdd(vu)), mdd_h=_r(mdd(vh)),
                calm_days=int(calm.sum()), calm_contrib=_r(float(np.mean(contrib[calm])) * 252 * 100) if calm.any() else None,
                all_contrib=_r(float(np.mean(contrib)) * 252 * 100) if len(contrib) else None,
                cagr_un=_r((float(vu[-1]) ** (252 / len(t)) - 1) * 100) if len(t) else None,
                cagr_h=_r((float(vh[-1]) ** (252 / len(t)) - 1) * 100) if len(t) else None,
                calm_base=_r(float(np.mean(rp[calm])) * 252 * 100) if calm.any() else None)


def rolling(evs, rets):
    """以每年年底為窗尾、往回 ROLL_YEARS 年：[(窗尾年, 事件數, 上漲數)]。"""
    yrs = [int(e["hi"][:4]) for e in evs]
    if not yrs:
        return []
    y0, y1 = int(START[:4]) + ROLL_YEARS - 1, max(yrs)
    out = []
    for Y in range(y0, max(y0, y1) + 1):
        v = [r for e, r in zip(evs, rets) if Y - ROLL_YEARS < int(e["hi"][:4]) <= Y and np.isfinite(r)]
        out.append([Y, len(v), int(sum(1 for r in v if r > 0))])
    return out


def fail_spans(roll):
    """失效窗（事件 ≥ ROLL_MIN、上漲比例 < FAIL_UP%）合併成年份範圍 [(起, 迄)]：窗尾 Y 的窗涵蓋 Y−4～Y。"""
    bad = [Y for Y, n, u in roll if n >= ROLL_MIN and 100 * u / n < FAIL_UP]
    spans = []
    for Y in bad:
        a = Y - ROLL_YEARS + 1
        if spans and a <= spans[-1][1] + 1:
            spans[-1][1] = Y
        else:
            spans.append([a, Y])
    return spans


def _seg_stats(evs, rets, seg):
    v = [r for e, r in zip(evs, rets) if (seg == "all" or e["seg"] == seg) and np.isfinite(r)]
    return dict(n=len(v), up=int(sum(1 for r in v if r > 0)), med=_r(float(np.median(v))) if v else None)


def scan(prot, cands, log=print):
    """全部配對的掃描 → dict(pairs=[...], m, bh_thr, n_pass)。"""
    pairs = []
    for p in prot:
        evs, legs = events_of(p["D"], p["P"], p["thr"])
        for c in cands:
            if c["sym"] == p["sym"]:
                continue
            A = align(p["D"], c["D"], c["V"])
            rets = [_ret(A, e["a"], e["b"], c["inv"]) for e in evs]
            row = dict(tid=p["tid"], psym=p["sym"], pname=p["name"], thr=p["thr"], key=c["key"], hname=c["name"], inv=c["inv"],
                       rets=[_r(r, 3) for r in rets])
            for seg in SEGS:
                st = _seg_stats(evs, rets, seg)
                sub = [(e, r) for e, r in zip(evs, rets) if seg == "all" or e["seg"] == seg]
                lo, hi = seg_range(p["D"], seg)
                pv, nullmed = (None, None)
                if st["n"] >= (MIN_N_SEG if seg != "all" else 1):
                    pv, nullmed = null_test(A, c["inv"], [e for e, _ in sub], [r for _, r in sub], f"{p['tid']}|{c['key']}|{seg}", lo, hi)
                row[seg] = dict(st, p=_r(pv, 4), excess=_r(st["med"] - nullmed) if (nullmed is not None and st["med"] is not None) else None,
                                null_med=_r(nullmed))
            testable = row["pre"]["n"] >= MIN_N_SEG and row["post"]["n"] >= MIN_N_SEG and row["pre"]["p"] is not None and row["post"]["p"] is not None
            row["p_iut"] = max(row["pre"]["p"], row["post"]["p"]) if testable else 1.0
            row["testable"] = testable
            row["_evs"], row["_rets"], row["_legs"], row["_p"], row["_c"] = evs, rets, legs, p, c
            row["roll"] = rolling(evs, rets)
            row["fails"] = fail_spans(row["roll"])
            pairs.append(row)
    passed, thr = bh([r["p_iut"] for r in pairs])
    order = sorted(range(len(pairs)), key=lambda i: pairs[i]["p_iut"])
    for rank, i in enumerate(order, 1):
        pairs[i]["bh_need"] = rank * Q_FDR / len(pairs)          # 這一對的名次在 BH 要過的 p（說明「差多少」用）
    for r, ok in zip(pairs, passed):
        r["bh"] = ok
        dir_ok = (r["pre"]["med"] or 0) > 0 and (r["post"]["med"] or 0) > 0
        r["stand"] = bool(ok and r["testable"] and dir_ok)
        r["why"] = ("站得住" if r["stand"] else "事件不足（前段或後段少於 %d 次）" % MIN_N_SEG if not r["testable"]
                    else "跌的時候沒有漲（前段或後段中位數 ≤ 0）" if not dir_ok else "多重比較校正後不夠顯著")
        # 觀察名單（看過第一次掃描結果後才加的顯示規則，不是判定、不影響「站得住」）：兩段方向都對、兩段各自 p ≤ WATCH_P，
        # 但多重比較校正後沒過。一樣算對沖比例與效果、前向帳本一樣記，網頁收在「沒過」裡標明只供參考
        r["watch"] = bool(r["testable"] and dir_ok and not r["stand"] and r["pre"]["p"] <= WATCH_P and r["post"]["p"] <= WATCH_P)
        if r["stand"] or r["watch"]:
            h, nobs, raw = hedge_ratio(r["_p"], r["_c"])
            r.update(ratio=_r(h, 2), ratio_raw=_r(raw, 3), ratio_obs=nobs)
            r["eff"] = effect(r["_p"], r["_c"], h, r["_evs"], r["_rets"], r["_legs"]) if h is not None else None
    n_pass = sum(r["stand"] for r in pairs)
    log(f"[hedge_deep] 掃描 {len(pairs)} 對（可檢定 {sum(r['testable'] for r in pairs)}），BH 門檻 p ≤ {thr:.4g}，站得住 {n_pass} 對："
        + "、".join(f"{r['pname']}→{r['hname']}" for r in pairs if r["stand"]))
    return dict(pairs=pairs, m=len(pairs), bh_thr=thr, n_pass=n_pass)


# ───────────────────────── 前向帳本 ─────────────────────────

def _iso_week(d):
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def weekly_record(res, prot, today):
    return dict(id=f"HW-{_iso_week(today)}", week=_iso_week(today), monday=(today - dt.timedelta(days=today.weekday())).isoformat(),
                recorded=today.isoformat(), version=VERSION, data_asof={p["sym"]: p["D"][-1] for p in prot},
                n_pairs=res["m"], n_pass=res["n_pass"], bh_thr=_r(res["bh_thr"], 5),
                list=[_wrow(r) for r in res["pairs"] if r["stand"]], watch=[_wrow(r) for r in res["pairs"] if r.get("watch")])


def _wrow(r):
    return dict(tid=r["tid"], psym=r["psym"], pname=r["pname"], key=r["key"], hname=r["hname"], ratio=r.get("ratio"),
                n=r["all"]["n"], up=r["all"]["up"], n_post=r["post"]["n"], up_post=r["post"]["up"])


def event_record(p, cands, leg, wk, first, today):
    """一個已確認的新事件：只用確認見底日（含）以前的資料。wk＝高點當天有效的週記錄（沒有就用第一筆並標記）。"""
    a, b, cf = leg
    D, P = p["D"][:cf + 1], p["P"][:cf + 1]
    conf = D[cf]
    use = wk or first
    on = {r["key"]: r["ratio"] for r in use["list"] if r["tid"] == p["tid"]}
    watch = {r["key"]: r["ratio"] for r in use.get("watch") or [] if r["tid"] == p["tid"]}
    rP = float((P[b] / P[a] - 1) * 100)
    hs = []
    for c in cands:
        if c["sym"] == p["sym"]:
            continue
        A = align(D, c["D"], c["V"], upto=conf)
        rh = _ret(A, a, b, c["inv"])
        k = on.get(c["key"], watch.get(c["key"]))
        hedged = rP + k * rh - k * COST_PA * (b - a) / 252 if (k is not None and np.isfinite(rh)) else None
        hs.append(dict(key=c["key"], name=c["name"], ret=_r(rh), on_list=c["key"] in on, on_watch=c["key"] in watch, ratio=k,
                       hedged=_r(hedged), saved=_r(hedged - rP) if hedged is not None else None))
    return dict(id=f"HE-{p['tid']}-{D[a]}", tid=p["tid"], psym=p["sym"], pname=p["name"], thr=p["thr"], high=D[a], low=D[b],
                confirmed=conf, days=int(b - a), ret=_r(rP), recorded=today.isoformat(), list_week=use["week"],
                list_after_high=wk is None, version=VERSION, hedges=hs)


def _load(path):
    if not path.exists():
        if path.with_name("ledger.prev.json").exists():
            raise FileNotFoundError(f"{path} 不見了但 ledger.prev.json 還在：請確認後把備份改名回 ledger.json，不自動重建")
        return dict(version=VERSION, weekly=[], events=[])
    led = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(led.get("weekly"), list) or not isinstance(led.get("events"), list):
        raise ValueError(f"{path} 格式不對（沒有 weekly／events）")
    return led


def _atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def _write(path, led):
    if path.exists():
        shutil.copy2(path, path.with_name("ledger.prev.json"))
    head = json.dumps({k: v for k, v in led.items() if k not in ("weekly", "events")}, ensure_ascii=False, separators=(",", ":"))
    body = lambda xs: ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in xs)     # noqa: E731
    _atomic_write(path, head[:-1] + ',"weekly":[\n' + body(led["weekly"]) + '\n],"events":[\n' + body(led["events"]) + "\n]}\n")


def check_append_only(old, led):
    for k in ("weekly", "events"):
        o, n = old[k], led[k]
        if len(n) < len(o):
            raise RuntimeError(f"避險帳本的 {k} 筆數變少，拒絕寫入")
        for i, x in enumerate(o):
            if n[i] != x:
                raise RuntimeError(f"避險帳本 {k} 第 {i + 1} 筆（{x.get('id')}）被改動，拒絕寫入")


def _flock(path):
    from . import forecast as FC
    return FC._flock(path)


def update_ledger(res, prot, cands, today, dirpath, log=print):
    dirpath.mkdir(parents=True, exist_ok=True)
    with _flock(dirpath / ".lock"):
        lp = dirpath / "ledger.json"
        led = _load(lp)
        old = copy.deepcopy(led)
        new_w = new_e = 0
        if not any(w["week"] == _iso_week(today) for w in led["weekly"]):
            led["weekly"].append(weekly_record(res, prot, today))
            new_w = 1
        first = led["weekly"][0]
        have = {e["id"] for e in led["events"]}
        for p in prot:
            for a, b, cf in zigzag(p["P"], p["thr"] / 100):
                if cf is None or p["D"][a] < START or p["D"][cf] <= first["recorded"]:
                    continue
                if f"HE-{p['tid']}-{p['D'][a]}" in have:
                    continue
                wk = next((w for w in reversed(led["weekly"]) if w["recorded"] <= p["D"][a]), None)
                led["events"].append(event_record(p, cands, (a, b, cf), wk, first, today))
                new_e += 1
        check_append_only(old, led)
        if new_w or new_e or not lp.exists():
            led["version"] = VERSION
            led["updated"] = dt.datetime.now(TPE).isoformat(timespec="seconds")
            _write(lp, led)
        for name, body in (("hedge_scan.csv", scan_csv(res)), ("hedge_weekly.csv", weekly_csv(led)), ("hedge_events.csv", events_csv(led))):
            f = dirpath / name
            if not f.exists() or f.read_text(encoding="utf-8") != body:
                _atomic_write(f, body)
    log(f"[hedge_deep] 帳本：週記錄 {len(led['weekly'])} 筆（新增 {new_w}）、新下跌事件 {len(led['events'])} 筆（新增 {new_e}）")
    return led, new_w, new_e


# ───────────────────────── CSV ─────────────────────────

def _cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def _csv(header, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for r in rows:
        w.writerow([_cell(x) for x in r])
    return buf.getvalue()


SCAN_HEAD = (["被保護", "避險工具"] + [f"{SEG_LABEL[s][:2]}{k}" for s in SEGS for k in ("事件數", "上漲數", "中位數%", "超額%", "p")]
             + ["p（兩段取大）", "BH 門檻", "這一對的名次要過的 p", "BH 通過", "站得住", "觀察名單（沒過）", "原因", "對沖比例", "後段事件數", "後段平均（未避險）%", "後段平均（加避險）%",
                "後段少跌（百分點）", "後段最慘（未避險）%", "後段最慘（加避險）%", "2016 後最大回撤（未避險）%", "2016 後最大回撤（加避險）%",
                "平常日子避險每年貢獻%", "全部日子避險每年貢獻%", "2016 後年化（未避險）%", "2016 後年化（加避險）%", "失效年份（滾動 5 年窗）"])


def scan_csv(res):
    rows = []
    for r in res["pairs"]:
        e = r.get("eff") or {}
        rows.append([r["pname"], r["hname"]] + [r[s][k] for s in SEGS for k in ("n", "up", "med", "excess", "p")]
                    + [r["p_iut"], _r(res["bh_thr"], 5), _r(r["bh_need"], 5), r["bh"], r["stand"], r.get("watch"), r["why"], r.get("ratio"), e.get("n"), e.get("mean_un"), e.get("mean_h"),
                       e.get("saved"), e.get("worst_un"), e.get("worst_h"), e.get("mdd_un"), e.get("mdd_h"), e.get("calm_contrib"),
                       e.get("all_contrib"), e.get("cagr_un"), e.get("cagr_h"), "；".join(f"{a}–{b}" for a, b in r["fails"])])
    return _csv(SCAN_HEAD, rows)


def weekly_csv(led):
    rows = []
    for w in led["weekly"]:
        base = [w["week"], w["recorded"], w["version"], w["n_pairs"], w["n_pass"]]
        if not w["list"] and not w.get("watch"):
            rows.append(base + ["", "", "", "", "", ""])
        for kind, xs in (("站得住", w["list"]), ("觀察（沒過，只供參考）", w.get("watch") or [])):
            for x in xs:
                rows.append(base + [kind, x["pname"], x["hname"], x["ratio"], f"{x['up']}/{x['n']}", f"{x['up_post']}/{x['n_post']}"])
    return _csv(["週", "記錄日", "版本", "配對數", "站得住數", "名單", "被保護", "避險工具", "對沖比例", "全期上漲/事件", "2016 後上漲/事件"], rows)


def events_csv(led):
    rows = []
    for e in led["events"]:
        for x in e["hedges"]:
            rows.append([e["id"], e["pname"], e["high"], e["low"], e["confirmed"], e["days"], e["ret"], x["name"], x["on_list"], x.get("on_watch"),
                         x["ratio"], x["ret"], x["hedged"], x["saved"], e["list_week"], e["list_after_high"], e["recorded"]])
    return _csv(["事件編號", "被保護", "高點日", "低點日", "確認見底日", "交易日數", "被保護報酬%", "避險工具", "站得住清單上", "觀察名單上", "對沖比例",
                 "避險報酬%", "加避險後%", "少跌（百分點）", "清單週", "清單在高點之後才記", "記錄日"], rows)


# ───────────────────────── 網頁摘要 ─────────────────────────

def _row(r):
    e = r.get("eff") or {}
    return dict(tid=r["tid"], pname=r["pname"], key=r["key"], hname=r["hname"], n=r["all"]["n"], up=r["all"]["up"],
                n_pre=r["pre"]["n"], up_pre=r["pre"]["up"], n_post=r["post"]["n"], up_post=r["post"]["up"],
                med_pre=r["pre"]["med"], med_post=r["post"]["med"], p_pre=r["pre"]["p"], p_post=r["post"]["p"], p=r["p_iut"], need=_r(r["bh_need"], 5),
                ratio=r.get("ratio"), ratio_obs=r.get("ratio_obs"), saved=e.get("saved"), mean_un=e.get("mean_un"), mean_h=e.get("mean_h"),
                worst_un=e.get("worst_un"), worst_h=e.get("worst_h"), mdd_un=e.get("mdd_un"), mdd_h=e.get("mdd_h"),
                drag=e.get("calm_contrib"), calm_base=e.get("calm_base"), net=e.get("all_contrib"), cagr_un=e.get("cagr_un"), cagr_h=e.get("cagr_h"),
                fails=r["fails"], why=r["why"], roll=r["roll"],
                fell=[[ev["hi"], ev["lo"], _r(x, 1)] for ev, x in zip(r["_evs"], r["_rets"]) if np.isfinite(x) and x <= 0])


_WHY_SHORT = {"事件不足（前段或後段少於 %d 次）" % MIN_N_SEG: "次數不夠", "跌的時候沒有漲（前段或後段中位數 ≤ 0）": "跌時沒漲",
              "多重比較校正後不夠顯著": "校正後沒過"}


def summary(res, led, cands):
    pairs = res["pairs"]
    rows = [_row(r) for r in pairs if r["stand"]]
    watch = sorted((_row(r) for r in pairs if r.get("watch")), key=lambda x: x["p"])
    # 以前有效、2016 年後失效：前段 p ≤ 0.05 而且中位數 > 0，後段中位數 ≤ 0（例：股債齊跌的年份）
    broke = [dict(pname=r["pname"], hname=r["hname"], n_pre=r["pre"]["n"], up_pre=r["pre"]["up"], n_post=r["post"]["n"], up_post=r["post"]["up"],
                  p_pre=r["pre"]["p"], fails=r["fails"]) for r in pairs
             if r["pre"]["p"] is not None and r["pre"]["p"] <= 0.05 and (r["pre"]["med"] or 0) > 0 and (r["post"]["med"] or 0) <= 0]
    others = [dict(tid=r["tid"], pname=r["pname"], hname=r["hname"], n=r["all"]["n"], up=r["all"]["up"], n_pre=r["pre"]["n"], up_pre=r["pre"]["up"],
                   n_post=r["post"]["n"], up_post=r["post"]["up"], med_pre=r["pre"]["med"], med_post=r["post"]["med"],
                   p_pre=r["pre"]["p"], p_post=r["post"]["p"], p=r["p_iut"], why=r["why"], why_s=_WHY_SHORT.get(r["why"], r["why"]))
              for r in pairs if not r["stand"] and not r.get("watch")]
    others.sort(key=lambda x: (x["p"], x["pname"]))
    tested = sum(r["testable"] for r in pairs)
    last_ev = led["events"][-3:] if led else []
    names = []
    for r in pairs:
        if r["pname"] not in names:
            names.append(r["pname"])
    return dict(version=VERSION, split=SPLIT, q=Q_FDR, cost=COST_PA, min_n=MIN_N_SEG, perm=PERM, roll=ROLL_YEARS, fail_up=FAIL_UP, h_max=H_MAX,
                m=res["m"], tested=tested, n_pass=res["n_pass"], bh_thr=_r(res["bh_thr"], 5), bh_first=_r(Q_FDR / max(res["m"], 1), 5),
                targets=names, n_cands=len(cands), spikes={c["sym"]: c["spikes"] for c in cands if c["spikes"]},
                rows=rows, watch=watch, broke=broke, others=others,
                ledger=dict(weeks=len(led["weekly"]), events=len(led["events"]), first=led["weekly"][0]["recorded"] if led["weekly"] else None,
                            recent=[dict(pname=e["pname"], high=e["high"], low=e["low"], ret=e["ret"],
                                         on=[dict(name=x["name"], ret=x["ret"], saved=x["saved"], listed=x["on_list"]) for x in e["hedges"]
                                             if x["on_list"] or x.get("on_watch")]) for e in last_ev])
                if led else None,
                csv=[dict(kind="避險掃描（每一對）", path="data/hedge_scan.csv"), dict(kind="每週清單", path="data/hedge_weekly.csv"),
                     dict(kind="新下跌事件", path="data/hedge_events.csv")], local_dir="data/hedge_ledger/")


def build(cascade_raw, hedge_raw, log=print, today=None, dirpath=None):
    """analysis.run() 呼叫（hedge.build 之後）。出錯丟例外，由呼叫端記警告並把 run status 記成 partial。"""
    today = today or dt.datetime.now(TPE).date()
    prot, cands = load_inputs(cascade_raw, hedge_raw)
    if not prot or not cands:
        raise RuntimeError("沒有日線（daily_cascade.json／daily_hedge.json）可以掃描")
    res = scan(prot, cands, log=log)
    led, _, _ = update_ledger(res, prot, cands, today, dirpath or LDIR, log=log)
    out = summary(res, led, cands)
    json.dumps(out, ensure_ascii=False)
    return out


def format_scan(res):
    """回報用的 Markdown 表：每對全期／前段／後段的次數、上漲、p、FDR 是否通過。"""
    f = lambda s: f"{s['up']}/{s['n']}" + (f"（{100 * s['up'] / s['n']:.0f}%）" if s["n"] else "")       # noqa: E731
    lines = ["| 被保護 | 避險 | 全期 | 前段 | 後段 | 前段 p | 後段 p | 前/後中位% | BH | 站得住 |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(res["pairs"], key=lambda r: (r["tid"], r["p_iut"])):
        lines.append(f"| {r['pname']} | {r['hname']} | {f(r['all'])} | {f(r['pre'])} | {f(r['post'])} | {r['pre']['p']} | {r['post']['p']} | "
                     f"{r['pre']['med']}/{r['post']['med']} | {'過' if r['bh'] else '—'} | {'是' if r['stand'] else r['why']} |")
    lines.append(f"BH：m={res['m']}、q={Q_FDR}、門檻 p ≤ {res['bh_thr']:.4g}；站得住 {res['n_pass']} 對")
    return "\n".join(lines)


# ───────────────────────── 自我測試（封閉：合成資料、暫存目錄，不讀正式 data/） ─────────────────────────

def _bdays(start, end):
    d, out = dt.date.fromisoformat(start), []
    e = dt.date.fromisoformat(end)
    while d <= e:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def _synth(seed=3, end="2026-06-30"):
    """合成：一個被保護指數（有一段段下跌）、一個「跌的時候漲」的避險、一個無關的亂走、一個反向持有的匯率。"""
    rng = np.random.default_rng(seed)
    D = _bdays("1995-01-02", end)
    n = len(D)
    shock = rng.normal(0, 0.012, n)
    P = 100 * np.exp(np.cumsum(0.0003 + shock))
    good = 50 * np.exp(np.cumsum(-0.8 * shock + rng.normal(0, 0.003, n)))           # 被保護跌的時候漲
    noise = 30 * np.exp(np.cumsum(rng.normal(0.0001, 0.008, n)))
    jpy = 100 * np.exp(np.cumsum(0.8 * shock + rng.normal(0, 0.003, n)))           # 反向持有＝跌的時候漲
    prot = [dict(tid="t1", sym="^T", sid="eq_t", thr=10, name="指數", D=D, P=P)]
    cands = [dict(key="G", sym="G", name="好避險", inv=False, D=D, V=good, spikes=[]),
             dict(key="N", sym="N", name="亂走", inv=False, D=D, V=noise, spikes=[]),
             dict(key="J~inv", sym="J", name="反向", inv=True, D=D, V=jpy, spikes=[])]
    return prot, cands


def _selftest():
    from . import hedge as HG
    fails = []

    def ok(c, msg):
        if not c:
            fails.append(msg)
        print(("  ok   " if c else "  FAIL ") + msg)

    rng = np.random.default_rng(11)
    # (a) zigzag 與既有日線版完全相同（只多回傳確認日）
    same = True
    for _ in range(20):
        px = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, 1500)))
        a = [(x, y, c is not None) for x, y, c in zigzag(px, 0.1)]
        same &= a == HG._zigzag_down(px, 0.1)
        for x, y, c in zigzag(px, 0.1):
            same &= c is None or (px[c] >= px[y] * 1.1 and all(px[k] < px[y] * 1.1 for k in range(y, c)))
    ok(same, "zigzag 和 hedge._zigzag_down 相同、確認日＝第一次反彈過門檻")
    # (b) 去尖峰：拿掉跳出去又跳回來的錯價，不動真的崩跌
    v = np.array([30, 30.1, 3.67, 30.2, 30.3, 25.0, 24.8, 24.9])
    k = despike(v)
    ok(list(np.where(~k)[0]) == [2], "去尖峰只拿掉 3.67（25 的下跌不動）")
    # (c) BH
    pv = [0.001, 0.008, 0.039, 0.041, 0.042, 0.06, 0.074, 0.205, 0.212, 0.216]
    ps, thr = bh(pv, 0.05)
    ok(ps == [True, True] + [False] * 8 and abs(thr - 0.01) < 1e-12, "BH（q=0.05 教科書例：前 2 個過）")
    ok(bh([0.5, 0.9], 0.1)[0] == [False, False] and bh([0.5, 0.9], 0.1)[1] == 0.0, "BH：都不過時門檻 0")
    # (d) 掃描：好避險站得住、亂走不站得住、反向持有的方向正確
    prot, cands = _synth()
    res = scan(prot, cands, log=lambda *_: None)
    by = {r["key"]: r for r in res["pairs"]}
    ok(by["G"]["stand"] and by["G"]["pre"]["p"] < 0.01 and by["G"]["post"]["p"] < 0.01, f"好避險：兩段 p {by['G']['pre']['p']}／{by['G']['post']['p']}，站得住")
    ok(not by["N"]["stand"], f"亂走不站得住（p {by['N']['p_iut']}）")
    ok(by["J~inv"]["stand"] and by["J~inv"]["all"]["med"] > 0, "反向持有：跌的時候日圓升值＝上漲")
    ok(0 < by["G"]["ratio"] <= H_MAX and by["G"]["eff"]["saved"] > 0, f"對沖比例 {by['G']['ratio']}、樣本外少跌 {by['G']['eff']['saved']} 點")
    ok(all(e["seg"] in ("pre", "post", None) for e in by["G"]["_evs"]) and not any(e["lo"] >= SPLIT and e["seg"] == "pre" for e in by["G"]["_evs"]),
       "分段：前段＝低點在切點前、後段＝高點在切點後")
    # (e) 決定性與獨立亂數：重跑一樣、換清單順序一樣
    res2 = scan(prot, list(reversed(cands)), log=lambda *_: None)
    ok({r["key"]: (r["pre"]["p"], r["post"]["p"]) for r in res2["pairs"]} == {r["key"]: (r["pre"]["p"], r["post"]["p"]) for r in res["pairs"]},
       "亂數每對獨立：換候選順序 p 不變")
    # (f) 時點：切點以後換成垃圾，對沖比例不變
    p0, g0 = prot[0], cands[0]
    sp = sum(1 for d in p0["D"] if d < SPLIT)
    junk = dict(p0, P=np.concatenate([p0["P"][:sp], rng.uniform(1, 1e4, len(p0["P"]) - sp)]))
    gj = dict(g0, V=np.concatenate([g0["V"][:sp], rng.uniform(1, 1e4, len(g0["V"]) - sp)]))
    ok(hedge_ratio(p0, g0) == hedge_ratio(junk, gj), "偷看檢查：切點以後換成垃圾，對沖比例完全不變")
    # (g) 前向帳本：每週一筆、新事件只在確認見底後記、只用確認日以前的資料、只增不改、prev 備份、不自動重建
    with tempfile.TemporaryDirectory() as td:
        d = pathlib.Path(td)
        cut = lambda end: ([dict(p0, D=p0["D"][:i], P=p0["P"][:i]) for i in [sum(1 for x in p0["D"] if x <= end)]],      # noqa: E731
                           [dict(c, D=c["D"][:sum(1 for x in c["D"] if x <= end)], V=c["V"][:sum(1 for x in c["D"] if x <= end)]) for c in cands])
        legs = [(a, b, c) for a, b, c in zigzag(p0["P"], 0.1) if c is not None and p0["D"][a] >= "2020-01-01"]
        a1, b1, c1 = legs[0]
        start = p0["D"][a1 - 3]                                    # 帳本從這個事件的高點之前開始
        pr, cs = cut(start)
        r0 = scan(pr, cs, log=lambda *_: None)
        L1, w1, e1 = update_ledger(r0, pr, cs, dt.date.fromisoformat(start), d, log=lambda *_: None)
        ok(w1 == 1 and e1 == 0 and len(L1["weekly"]) == 1, "第一週：記一筆清單、沒有新事件")
        L1b, w1b, _ = update_ledger(r0, pr, cs, dt.date.fromisoformat(start) + dt.timedelta(days=1 if dt.date.fromisoformat(start).weekday() < 4 else 0), d,
                                    log=lambda *_: None)
        ok(w1b == 0 or dt.date.fromisoformat(start).weekday() >= 4, "同一週再跑不再記")
        before_conf = p0["D"][c1 - 1]
        pr, cs = cut(before_conf)
        _, _, e2 = update_ledger(r0, pr, cs, dt.date.fromisoformat(before_conf), d, log=lambda *_: None)
        ok(e2 == 0, "還沒確認見底 → 不記事件")
        conf = p0["D"][c1]
        pr, cs = cut(conf)
        L3, _, e3 = update_ledger(r0, pr, cs, dt.date.fromisoformat(conf), d, log=lambda *_: None)
        ev = [e for e in L3["events"] if e["high"] == p0["D"][a1]]
        ok(e3 >= 1 and ev and ev[0]["confirmed"] == conf and not ev[0]["list_after_high"], "確認見底當天記事件，清單＝高點前那週的")
        G = next(x for x in ev[0]["hedges"] if x["key"] == "G")
        ok(G["ret"] is not None and (not G["on_list"] or G["saved"] is not None), "事件記各候選的報酬，清單上的另算少跌多少")
        # 偷看檢查：確認日以後換成垃圾，事件紀錄不變
        pj = [dict(p0, P=np.concatenate([p0["P"][:c1 + 1], rng.uniform(1, 1e4, len(p0["P"]) - c1 - 1)]))]
        cj = [dict(c, V=np.concatenate([c["V"][:c1 + 1], rng.uniform(1, 1e4, len(c["V"]) - c1 - 1)])) for c in cands]
        wk = L3["weekly"][0]
        ok(event_record(prot[0], cands, (a1, b1, c1), wk, wk, dt.date(2030, 1, 1)) == event_record(pj[0], cj, (a1, b1, c1), wk, wk, dt.date(2030, 1, 1)),
           "偷看檢查：確認見底日以後換成垃圾，事件紀錄完全不變")
        ok((d / "ledger.prev.json").exists() and all((d / n).exists() for n in CSV_FILES), "寫入前備份 ledger.prev.json、三份 CSV")
        old = json.loads((d / "ledger.json").read_text(encoding="utf-8"))
        for mut, what in ((lambda L: L["weekly"][0]["list"].append({}), "週記錄被改"), (lambda L: L["events"].pop(), "事件被刪")):
            bad = copy.deepcopy(old)
            mut(bad)
            try:
                check_append_only(old, bad)
                ok(False, f"{what}要拒絕")
            except RuntimeError:
                ok(True, f"{what} → 拒絕寫入")
        n_ev = len(old["events"])
        _, _, e4 = update_ledger(r0, pr, cs, dt.date.fromisoformat(conf), d, log=lambda *_: None)
        ok(e4 == 0 and len(json.loads((d / "ledger.json").read_text(encoding="utf-8"))["events"]) == n_ev, "同一事件不重複記")
        (d / "ledger.json").unlink()
        try:
            update_ledger(r0, pr, cs, dt.date.fromisoformat(conf), d, log=lambda *_: None)
            ok(False, "帳本不見但備份在 → 不能重建")
        except FileNotFoundError:
            ok(True, "帳本不見但備份在 → 拒絕自動重建")
    # (h) build 的輸出可以 JSON 化、有網頁要的欄位
    s = summary(res, dict(weekly=[], events=[]), cands)
    json.dumps(s, ensure_ascii=False)
    ok(s["m"] == 3 and s["n_pass"] >= 1 and s["rows"] and "ratio" in s["rows"][0], "網頁摘要（站得住的表）")
    # (i) 帳本失敗不讓排程失敗、但這次記成 partial：gfd.py all 的流程全部換成假的（暫存的鎖與狀態檔，不碰正式 data/）
    import importlib.util
    from . import analysis as AN, build as BU, daily as DY, history as HI, runstatus as RS
    spec = importlib.util.spec_from_file_location("gfd_cli_selftest", ROOT / "gfd.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    saved = (RS.STATUS_DIR, RS.LOCK_PATH, AN.run, BU.run, DY.run, HI.refresh_daily, HI.run, cli._news, os.environ.get(RS.LOCK_FD_ENV))
    with tempfile.TemporaryDirectory() as td:
        try:
            RS.STATUS_DIR, RS.LOCK_PATH = pathlib.Path(td) / "status", pathlib.Path(td) / ".lock"
            os.environ.pop(RS.LOCK_FD_ENV, None)
            HI.refresh_daily = HI.run = DY.run = lambda *a, **k: None
            BU.run = lambda *a, **k: None
            cli._news = lambda *a, **k: None
            cli.history_is_stale = lambda: False

            def fake_analysis(log=print):
                AN.SOFT_FAILS.clear()
                AN.SOFT_FAILS.append(("hedge_ledger", RuntimeError("避險帳本的 events 筆數變少，拒絕寫入")))
            AN.run = fake_analysis
            rc = cli.run_all()
            pg = json.loads((RS.STATUS_DIR / "progress.json").read_text(encoding="utf-8"))
            ok(rc == 3 and pg["result"] == "partial" and pg["failed"] == ["hedge_ledger"] and "拒絕寫入" in pg["errors"]["hedge_ledger"],
               f"帳本失敗 → gfd.py all 結束碼 3、狀態 partial（{rc}、{pg['result']}、{pg['failed']}）")
            AN.run = lambda log=print: AN.SOFT_FAILS.clear()
            ok(cli.run_all() == 0, "帳本正常 → 結束碼 0")
        finally:
            RS.STATUS_DIR, RS.LOCK_PATH, AN.run, BU.run, DY.run, HI.refresh_daily, HI.run, cli._news, fd = saved
            if fd is not None:
                os.environ[RS.LOCK_FD_ENV] = fd
    print("HEDGE_DEEP SELFTEST " + ("PASSED" if not fails else f"FAILED（{len(fails)}）"))
    return 0 if not fails else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="日線避險加深：掃描、對沖比例、穩定度、前向帳本")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--scan", action="store_true", help="只印掃描結果表（不寫帳本）")
    ap.add_argument("--raw-dir")
    a = ap.parse_args(argv)
    if a.selftest:
        return _selftest()
    if a.scan:
        raw = pathlib.Path(a.raw_dir) if a.raw_dir else ROOT / "data" / "raw"
        prot, cands = load_inputs(json.loads((raw / "daily_cascade.json").read_text(encoding="utf-8")),
                                  json.loads((raw / "daily_hedge.json").read_text(encoding="utf-8")))
        res = scan(prot, cands)
        print(format_scan(res))
        for r in res["pairs"]:
            if r.get("eff"):
                e = r["eff"]
                print(f"{'站得住' if r['stand'] else '觀察'}｜{r['pname']}→{r['hname']}：比例 {r['ratio']}（原始 {r['ratio_raw']}，{r['ratio_obs']} 段）"
                      f"；2016 後 {e['n']} 次下跌 平均 {e['mean_un']}→{e['mean_h']}（少跌 {e['saved']}）、最慘 {e['worst_un']}→{e['worst_h']}、"
                      f"最大回撤 {e['mdd_un']}→{e['mdd_h']}、平常每年 {e['calm_contrib']}、全部日子每年 {e['all_contrib']}、年化 {e['cagr_un']}→{e['cagr_h']}"
                      f"；失效 {r['fails']}")
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
