"""可能範圍＋風險高低（2026-11-10，方法升級第五期；[range].method、[range].risk_levels）。

為什麼：七種提高方向準確率的改法都證明四面量不到歷史頻率以外的資訊；本站量得到的只有波動與區間。主要輸出改成
「未來 h 個月可能落在什麼範圍、風險是不是比平常大」（避險與部位大小用），方向判斷照記照對答案、網頁降為點開後的細節。
方法與開啟準則先寫進程式與 README 並 commit，之後才跑歷史重播；看到結果後不改（gfd/replay.py 的 decide_range／decide_risk）。

五個區間方法（都只用起算月 t 以前的資料；每一列都記五組的 10／25／75／90 分位當影子，到期一起評）：
  A 現行：預測報酬＋（歷史 h 個月報酬的分位數 − 歷史平均）；[vol].model＝garch 時離差乘 GARCH 倍數（＝帳本原本的 lo／hi）。
  B 無條件歷史區間（基準）：歷史 h 個月報酬（和 σ_h 同一份樣本）的經驗分位數本身，不加任何預測。
  C GARCH：A 的形狀（歷史離差）× GARCH(1,1) 倍數（gfd/vol.py；估計失敗退回歷史離差）。
  D EWMA：A 的形狀 × EWMA 波動倍數 √(EWMA 變異 ÷ 長期變異)；日報酬 λ＝0.94（最近 2520 個、至少 750 個），沒有日線用月報酬 λ＝0.9（至少 120 個）；
    報酬先減掉視窗平均；長期變異＝同一個視窗的樣本變異（也是 EWMA 的起點）。不夠 → 退回歷史離差。
  E 校準：預測報酬＋（過去標準化殘差 z＝(實際 − 預測報酬) ÷ 歷史 σ_h 的經驗分位數）× 歷史 σ_h。z 只用「到期月 ≤ t」的已結算列
    （同一個期間 h、全部資產一起；重播 base 的列＋帳本已結算列），已到期的起算月少於 36 個 → 退回 A 的歷史離差。唯一會「學習」的方法。
風險比＝EWMA 倍數（＝D 的預測 σ_h ÷ 長期 σ_h，t 以前）：≥ 1.25 高、≤ 0.8 低、其餘正常（門檻事前定死）。
波動目標倍數（網頁的資訊欄，不是建議）＝min(1.5, 1 ÷ 風險比)。
大跌事件＝實際報酬 < 無條件 10 分位（B 的下緣）；機率＝歷史 h 個月報酬依風險比放大／縮小離差後 < 該門檻的比例（風險比 1 時約 10%）。

評分：涵蓋率、區間分數（Winkler：寬度＋(2/α)×超出的距離）、分位數損失（pinball，10／25／75／90 平均）。
用法：python3 -m gfd.rangerisk --selftest（封閉：合成資料、暫存目錄）
"""
import bisect
import gzip
import json
import math
import pathlib

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
HIST_FILE = ROOT / "data" / "replay" / "base" / "rows.json.gz"
METHODS = ("A", "B", "C", "D", "E")
NAMES = {"A": "現行（歷史離差＋預測報酬）", "B": "無條件歷史區間", "C": "GARCH 波動", "D": "EWMA 波動", "E": "依過去實際落點校準"}
QS = (10, 25, 75, 90)
LAM_D, LAM_M = 0.94, 0.9
DAILY_MIN, DAILY_WINDOW, MONTHLY_MIN = 750, 2520, 120      # 和 gfd/vol.py 的 GARCH 相同
RISK_HI, RISK_LO = 1.25, 0.8
HIGH, NORMAL, LOW = "高", "正常", "低"
MULT_CAP = 1.5
CONF_MIN_MONTHS = 36
CRASH_CLIM = 10.0                                         # 大跌事件的氣候基準機率（%）


def _r2(x):
    return None if x is None else round(float(x) + 0.0, 2)


# ───────────────────────── 波動倍數（EWMA） ─────────────────────────

def ewma_ratio(rets, lam):
    """√(EWMA 變異 ÷ 長期變異)。報酬先減視窗平均；起點＝長期變異；s²_{k+1}＝λ s²_k＋(1−λ) e²_k，最後一個＝t 之後的預測。"""
    e = np.asarray(rets, float)
    if len(e) < 2:
        return None
    e = e - e.mean()
    long = float(np.mean(e * e))
    if not long > 0:
        return None
    n = len(e)
    w = (1 - lam) * lam ** np.arange(n - 1, -1, -1)
    s2 = lam ** n * long + float(np.dot(w, e * e))
    return math.sqrt(s2 / long)


def ewma_from_prices(px, kind, daily):
    """價格（或殖利率）序列 → (倍數或 None, 說明)。日線用最近 2520 個報酬、λ 0.94；月資料用全部、λ 0.9。"""
    if kind == "yield":
        rets = [100 * (b - a) for a, b in zip(px, px[1:])]
    else:
        rets = [100 * math.log(b / a) for a, b in zip(px, px[1:])]
    lim, lam = (DAILY_MIN, LAM_D) if daily else (MONTHLY_MIN, LAM_M)
    src = "日報酬" if daily else "月報酬"
    if len(rets) < lim:
        return None, f"{src}只有 {len(rets)} 個（至少 {lim}）"
    if daily:
        rets = rets[-DAILY_WINDOW:]
    q = ewma_ratio(rets, lam)
    if q is None:
        return None, f"{src}沒有變異"
    return q, f"{src} n={len(rets)} λ={lam} 倍數 {q:.3f}"


def risk_level(ratio):
    if ratio is None:
        return None
    return HIGH if ratio >= RISK_HI else LOW if ratio <= RISK_LO else NORMAL


def vol_target(ratio):
    """波動目標倍數＝min(1.5, 長期 σ ÷ 預測 σ)。"""
    return None if not ratio else round(min(MULT_CAP, 1.0 / ratio), 2)


def crash_prob(v, ratio):
    """大跌機率（%）：歷史 h 個月報酬 v（t 以前）以平均為中心、離差乘風險比後，低於 v 的第 10 百分位的比例。"""
    v = np.asarray(v, float)
    if ratio is None or len(v) < 24:
        return None
    mu = float(v.mean())
    thr = float(np.percentile(v, 10))
    return _r2(100 * float(np.mean(mu + (v - mu) * ratio < thr)))


# ───────────────────────── 區間 ─────────────────────────

def spreads(v):
    """歷史 h 個月報酬的 (分位數 − 平均)（2 位小數，和 scenario_ledger.outcome_spread 同一個寫法）與分位數本身。樣本 < 24 → (None, None)。"""
    v = np.asarray(v, float)
    if len(v) < 24:
        return None, None
    mu = float(v.mean())
    pc = {q: float(np.percentile(v, q)) for q in QS}
    return {q: _r2(pc[q] - mu) for q in QS}, {q: _r2(pc[q]) for q in QS}


def shaped(pred, d, k=None):
    """pred＋離差（k＝倍數時離差先乘 k、2 位小數，和 scenario_ledger._spread_for 相同）→ 四個分位數。"""
    if pred is None or d is None:
        return None
    return tuple(_r2(pred + (d[q] if k is None else _r2(d[q] * k))) for q in QS)


def intervals(pred, v, sig_hist, q_cur=None, q_garch=None, q_ewma=None, z=None):
    """五個方法的 (q10, q25, q75, q90)；缺料的方法退回歷史離差（A 在 hist 時的值）。回 (dict, 每個方法是否退回)。
    q_cur＝現行設定的倍數（[vol].model＝garch 時＝GARCH 倍數，否則 None）。"""
    d, b = spreads(v)
    base = shaped(pred, d)
    out = dict(A=shaped(pred, d, q_cur), B=tuple(b[q] for q in QS) if b else None,
               C=shaped(pred, d, q_garch) if q_garch is not None else base,
               D=shaped(pred, d, q_ewma) if q_ewma is not None else base,
               E=tuple(_r2(pred + z[q] * sig_hist) for q in QS) if z is not None and pred is not None and sig_hist else base)
    fb = dict(A=False, B=False, C=q_garch is None, D=q_ewma is None, E=z is None)
    return out, fb


def interval_score(lo, hi, y, alpha):
    """區間分數（Winkler）：(上−下)＋(2/α)×(下−實際)［實際<下］＋(2/α)×(實際−上)［實際>上］。越小越好。"""
    if lo is None or hi is None or y is None:
        return None
    s = hi - lo
    if y < lo:
        s += 2 / alpha * (lo - y)
    elif y > hi:
        s += 2 / alpha * (y - hi)
    return s


def pinball(qv, y):
    """分位數損失（10／25／75／90 的平均）：τ(y−q)［y≥q］或 (1−τ)(q−y)。qv＝(q10, q25, q75, q90)。"""
    if qv is None or y is None or any(x is None for x in qv):
        return None
    tot = 0.0
    for q, x in zip(QS, qv):
        t = q / 100
        tot += t * (y - x) if y >= x else (1 - t) * (x - y)
    return tot / len(QS)


# ───────────────────────── E：過去標準化殘差（只用已到期列） ─────────────────────────

def z_item(r):
    """一列 → (起算月, 到期月, h, z)；z＝(實際 − 預測報酬) ÷ 歷史 σ_h。缺料 → None。"""
    if r.get("status") != "已結算":
        return None
    sig = r.get("sh_sig_hist")
    if sig is None and r.get("vol_model") in (None, "hist"):
        sig = r.get("sigma")
    a, p = r.get("actual"), r.get("pred")
    if sig is None or not sig > 0 or a is None or p is None or not r.get("start") or not r.get("due"):
        return None
    return (r["start"], r["due"], int(r["h"]), (float(a) - float(p)) / float(sig))


class ConfHistory:
    """已結算列的標準化殘差；estimate(t, h) 只用到期月 ≤ t 的列。"""

    def __init__(self, items=(), source=""):
        self.source = source
        self.by_h = {}
        for it in sorted((x for x in items if x), key=lambda x: (x[1], x[0])):
            self.by_h.setdefault(it[2], []).append(it)
        self.due = {h: [x[1] for x in v] for h, v in self.by_h.items()}
        self.z = {h: np.array([x[3] for x in v], float) for h, v in self.by_h.items()}
        self._cache = {}

    def __len__(self):
        return sum(len(v) for v in self.by_h.values())

    def estimate(self, t, h):
        """回 dict(z＝{10:…, 25:…, 75:…, 90:…} 或 None, months, n, note)。"""
        key = (t, h)
        if key in self._cache:
            return self._cache[key]
        v = self.by_h.get(h) or []
        n = bisect.bisect_right(self.due.get(h) or [], t)
        months = len({x[0] for x in v[:n]})
        if months < CONF_MIN_MONTHS:
            out = dict(z=None, months=months, n=n, note=f"已到期的起算月 {months} 個（至少 {CONF_MIN_MONTHS}），退回歷史離差")
        else:
            zz = self.z[h][:n]
            qz = {q: round(float(np.percentile(zz, q)), 4) for q in QS}
            out = dict(z=qz, months=months, n=n, note=f"依 {months} 個已到期起算月、{n} 列：z 10／90 分位 {qz[10]:+.2f}／{qz[90]:+.2f}")
        self._cache[key] = out
        return out


def load(path=None, ledger_rows=(), log=print):
    """重播 base 的列＋帳本已結算的列（同一個 id 用帳本的）。回 (ConfHistory, 警告或 None)。缺檔 → 只有帳本的列。"""
    path = pathlib.Path(path) if path else HIST_FILE
    rows, warn = [], None
    try:
        rows = json.loads(gzip.decompress(path.read_bytes()))
    except FileNotFoundError:
        warn = f"沒有 {path.name}（{path.parent.name}/），區間校準（E）只能用帳本已結算的列（不足 {CONF_MIN_MONTHS} 個月時退回歷史離差）"
    except (OSError, ValueError) as e:
        warn = f"{path.name} 讀不到（{type(e).__name__}），區間校準（E）只能用帳本已結算的列"
    led = [r for r in ledger_rows or () if r.get("status") == "已結算"]
    have = {r["id"] for r in led}
    items = [z_item(r) for r in [r for r in rows if r.get("id") not in have] + led]
    if warn:
        log(f"[rangerisk] 警告：{warn}")
    return ConfHistory(items, source=f"{path.name} {len(rows)} 列＋帳本 {len(led)} 列"), warn


# ───────────────────────── 自我測試（封閉） ─────────────────────────

def _selftest():
    res = []

    def check(name, cond, info=""):
        res.append(bool(cond))
        print(("  PASS " if cond else "  FAIL ") + name + (f"  {info}" if info and not cond else ""))

    rng = np.random.default_rng(7)
    # EWMA：平穩序列 → 倍數約 1；最後一段波動放大 3 倍 → 倍數 > 1.25
    calm = rng.normal(0, 1, 3000)
    q1 = ewma_ratio(calm, LAM_D)
    hot = np.concatenate([calm, rng.normal(0, 3, 60)])
    q2 = ewma_ratio(hot, LAM_D)
    check("(a) EWMA：平穩 → 倍數 0.6～1.6；最後 60 天波動 3 倍 → 倍數 ≥ 1.25（高）", 0.6 < q1 < 1.6 and q2 >= RISK_HI and risk_level(q2) == HIGH, f"{q1} {q2}")
    brute = np.mean((calm - calm.mean()) ** 2)
    s2 = brute
    for x in calm - calm.mean():
        s2 = LAM_D * s2 + (1 - LAM_D) * x * x
    check("(a) EWMA 向量化＝逐步遞迴", abs(math.sqrt(s2 / brute) - q1) < 1e-9)
    px = list(np.exp(np.cumsum(calm / 100)) * 100)
    qd, nd = ewma_from_prices(px[:500], "price", True)
    qm, nm = ewma_from_prices(px[:200], "price", False)
    check("(a) 樣本不足：日線 < 750 → None；月資料 ≥ 120 → 有倍數（λ 0.9）", qd is None and "至少 750" in nd and qm is not None and "λ=0.9" in nm, f"{nd} {nm}")
    check("(b) 風險分級門檻（事前定死）：1.25 高、0.8 低、1.0 正常；波動目標倍數＝min(1.5, 1÷風險比)",
          risk_level(1.25) == HIGH and risk_level(0.8) == LOW and risk_level(1.0) == NORMAL and risk_level(None) is None
          and vol_target(0.5) == 1.5 and vol_target(2.0) == 0.5 and vol_target(None) is None)
    v = rng.normal(2, 10, 300)
    p1 = crash_prob(v, 1.0)
    check("(b) 大跌機率：風險比 1 → 約 10%；風險比 1.5 → 更高；0.7 → 更低", 8 <= p1 <= 12 and crash_prob(v, 1.5) > p1 > crash_prob(v, 0.7), str(p1))
    # 區間
    d, b = spreads(v)
    iv, fb = intervals(5.0, v, 10.0, q_cur=None, q_garch=1.2, q_ewma=None, z={10: -1.5, 25: -0.7, 75: 0.7, 90: 1.5})
    check("(c) 區間：A＝pred＋離差；B＝無條件分位數；C 乘倍數；D 缺倍數 → 退回 A；E＝pred＋z×σ",
          iv["A"][0] == _r2(5.0 + d[10]) and iv["B"] == tuple(b[q] for q in QS) and iv["C"][3] == _r2(5.0 + _r2(d[90] * 1.2))
          and iv["D"] == iv["A"] and fb["D"] and not fb["C"] and iv["E"] == (-10.0, -2.0, 12.0, 20.0) and all(x[0] <= x[1] <= x[2] <= x[3] for x in iv.values()), str(iv))
    check("(c) 歷史樣本 < 24 → 全部 None（B 也 None）", intervals(1.0, v[:10], 10.0)[0]["B"] is None and intervals(1.0, v[:10], 10.0)[0]["A"] is None)
    # 評分
    check("(d) 區間分數：落在裡面＝寬度；低於下緣加 (2/α)×距離；pinball 手算",
          interval_score(-10, 10, 0, 0.2) == 20 and interval_score(-10, 10, -15, 0.2) == 20 + 10 * 5 and interval_score(-10, 10, 12, 0.5) == 20 + 2 * 4
          and abs(pinball((-10, -5, 5, 10), 0) - (0.1 * 10 + 0.25 * 5 + 0.25 * 5 + 0.1 * 10) / 4) < 1e-12 and pinball(None, 1) is None)
    # E：只用到期月 ≤ t
    def madd(m, k):
        y, mo = divmod(int(m[:4]) * 12 + int(m[5:7]) - 1 + k, 12)
        return f"{y:04d}-{mo + 1:02d}"
    rows = []
    for i in range(80):
        s = madd("2000-01", i)
        for j in range(5):
            rows.append(dict(id=f"r{i}-{j}", status="已結算", start=s, due=madd(s, 3), h=3, pred=1.0, actual=1.0 + 2.0 * float(rng.normal()), sh_sig_hist=2.0))
    H, w = load(pathlib.Path("/nonexistent/x.json.gz"), ledger_rows=rows, log=lambda *_a: None)
    e1 = H.estimate("2002-12", 3)
    e2 = H.estimate("2006-12", 3)
    check("(e) 校準：已到期起算月 < 36 → 退回；足夠 → z 分位數約 ±1.28（標準常態）", e1["z"] is None and e1["months"] == 33 and e2["z"] is not None
          and -1.6 < e2["z"][10] < -1.0 and 1.0 < e2["z"][90] < 1.6 and w, str(e2))
    junk = [r if r["due"] <= "2006-12" else dict(r, actual=999.0) for r in rows]
    junk += [dict(id=f"x{i}", status="已結算", start="2006-11", due="2007-02", h=3, pred=0.0, actual=-500.0, sh_sig_hist=1.0) for i in range(300)]
    eJ = ConfHistory([z_item(r) for r in junk]).estimate("2006-12", 3)
    check("(e) 偷看檢查：到期月 > t 的列（含還沒到期的）換成垃圾 → z 分位數、月數、列數都不變", eJ == e2, f"{eJ} vs {e2}")
    check("(e) z_item：未結算、缺 σ、GARCH 列沒有 sh_sig_hist → None；舊列用 sigma",
          z_item(dict(rows[0], status="未到期")) is None and z_item(dict(rows[0], sh_sig_hist=None, vol_model="garch", sigma=3.0)) is None
          and z_item({k: v_ for k, v_ in rows[0].items() if k != "sh_sig_hist"} | dict(sigma=4.0))[3] == (rows[0]["actual"] - 1.0) / 4.0)
    n_bad = res.count(False)
    print(f"RANGERISK SELF-TEST {'PASSED' if not n_bad else 'FAILED'}（{len(res)} 項" + (f"，{n_bad} 項失敗" if n_bad else "") + "）")
    return not n_bad


if __name__ == "__main__":
    import sys
    sys.exit(0 if _selftest() else 1)
