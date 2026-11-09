"""GARCH(1,1) 波動（2026-11-10，沙盤推演方法升級第一期；settings/scenario.toml 的 [vol] model = "garch" 時用，預設 "hist" 不用）。

只用 Python 標準庫的數學（numpy 只拿來整理陣列）：高斯 MLE、Nelder-Mead 最佳化，參數限制 ω>0、α,β≥0、α+β<1（用變數變換保證）。
用法（scenario_ledger.band_ctx）：σ_h（GARCH）＝ σ_h（歷史）× √(GARCH 預測的未來 h 個月變異 ÷ GARCH 長期平均的 h 個月變異)。
  - 為什麼乘在歷史 σ_h 上、不直接用 GARCH 的變異：日線（期貨、ETF、指數）和本站月資料（世界銀行月均價、月底值）不是同一個定義；
    歷史 σ_h 和到期對答案用同一個序列、同一個報酬定義（chains.forward），GARCH 只提供「現在的波動比長期平均高或低多少」。
  - 未來 h 個月＝第 lag×21＋1 個交易日到第 (h＋lag)×21 個交易日（月均價序列 lag＝1，和 chains.forward 的起點相同）。
  - 日線優先（data/raw/daily_cascade.json，事件衝擊用的日線；只用起算月月底以前的日期）；沒有日線的資產用月報酬（N＝月數）。
  - 估計失敗（樣本太少、最佳化沒收斂、參數貼到邊界）→ 回 None，呼叫端退回歷史 σ_h 並記原因。
自我測試：python3 -m gfd.vol --selftest（封閉：只用合成資料）。
"""
import math
import random
import sys

DAILY_MIN = 750          # 日線至少 3 年才估
DAILY_WINDOW = 2520      # 只用最近 10 年的日報酬（估計更貼近現在的波動結構，也比較快）
MONTHLY_MIN = 120        # 月報酬至少 10 年
DAYS_PER_MONTH = 21
PERSIST_MAX = 0.9995     # α+β 上限（變數變換的天花板；貼到這裡＝近似單根，算估計失敗）


def _sig(x):
    return 1.0 / (1.0 + math.exp(-x)) if x > -60 else 0.0


def _params(x, var):
    """無限制參數 → (ω, α, β)。持續性 p＝α+β ∈ (0, PERSIST_MAX)，α＝p×s，β＝p×(1−s)，ω＝exp(x0)×var×(1−p)（var 只是尺度）。"""
    p = PERSIST_MAX * _sig(x[1])
    a = p * _sig(x[2])
    return math.exp(max(-50.0, min(50.0, x[0]))) * var * (1 - p), a, p - a


def _nll(e2, var, om, al, be):
    """高斯負對數概似（省略常數）：Σ log σ²_t + e²_t/σ²_t，σ²_0＝樣本變異。"""
    s2 = var
    tot = 0.0
    for x in e2:
        tot += math.log(s2) + x / s2
        s2 = om + al * x + be * s2
        if s2 <= 1e-300:
            return float("inf")
    return tot


def _nelder_mead(f, x0, step=0.5, iters=400, tol=1e-7):
    n = len(x0)
    pts = [list(x0)] + [[x0[j] + (step if j == i else 0.0) for j in range(n)] for i in range(n)]
    vals = [f(p) for p in pts]
    for _ in range(iters):
        order = sorted(range(n + 1), key=lambda i: vals[i])
        pts, vals = [pts[i] for i in order], [vals[i] for i in order]
        if abs(vals[-1] - vals[0]) <= tol * (abs(vals[0]) + 1e-12):
            break
        c = [sum(p[j] for p in pts[:-1]) / n for j in range(n)]
        xr = [c[j] + (c[j] - pts[-1][j]) for j in range(n)]
        fr = f(xr)
        if fr < vals[0]:
            xe = [c[j] + 2 * (c[j] - pts[-1][j]) for j in range(n)]
            fe = f(xe)
            pts[-1], vals[-1] = (xe, fe) if fe < fr else (xr, fr)
        elif fr < vals[-2]:
            pts[-1], vals[-1] = xr, fr
        else:
            xc = [c[j] + 0.5 * (pts[-1][j] - c[j]) for j in range(n)]
            fc = f(xc)
            if fc < vals[-1]:
                pts[-1], vals[-1] = xc, fc
            else:
                for i in range(1, n + 1):
                    pts[i] = [pts[0][j] + 0.5 * (pts[i][j] - pts[0][j]) for j in range(n)]
                    vals[i] = f(pts[i])
    i = min(range(n + 1), key=lambda k: vals[k])
    return pts[i], vals[i]


def fit(returns):
    """GARCH(1,1) 高斯 MLE。returns＝報酬序列（任何單位；先去掉平均）。回 dict(omega, alpha, beta, var, s2_next, n) 或 (None, 原因)。"""
    r = [float(x) for x in returns if x is not None and math.isfinite(x)]
    n = len(r)
    if n < 50:
        return None, f"樣本只有 {n} 個"
    mu = sum(r) / n
    e = [x - mu for x in r]
    e2 = [x * x for x in e]
    var = sum(e2) / n
    if not var > 0:
        return None, "報酬沒有變動"
    f = lambda x: _nll(e2, var, *_params(x, var))        # noqa: E731
    best = None
    for x0 in ([0.0, math.log(0.97 / (PERSIST_MAX - 0.97)), math.log(0.08 / 0.92)],
               [0.0, math.log(0.80 / (PERSIST_MAX - 0.80)), math.log(0.15 / 0.85)]):
        x, v = _nelder_mead(f, x0)
        if best is None or v < best[1]:
            best = (x, v)
    x, v = best
    if not math.isfinite(v):
        return None, "最佳化失敗（概似不是有限值）"
    om, al, be = _params(x, var)
    if al + be >= PERSIST_MAX * 0.9999:
        return None, f"α+β 貼到上限 {PERSIST_MAX}（近似單根）"
    s2 = var
    for x2 in e2:
        s2 = om + al * x2 + be * s2
    return dict(omega=om, alpha=al, beta=be, var=om / (1 - al - be), s2_next=s2, n=n), None


def ratio(par, k0, k1):
    """第 k0+1～k1 步的預測變異總和 ÷ 長期變異×步數 的平方根。E[σ²_{T+k}]＝V＋(α+β)^(k−1)(σ²_{T+1}−V)。"""
    V, p, d = par["var"], par["alpha"] + par["beta"], par["s2_next"] - par["var"]
    steps = k1 - k0
    if steps <= 0 or not V > 0:
        return None
    # Σ_{k=k0+1}^{k1} p^(k−1) ＝ p^k0 (1 − p^steps)/(1 − p)
    geo = (p ** k0) * (1 - p ** steps) / (1 - p) if p < 1 else float(steps)
    tot = steps * V + d * geo
    if not tot > 0:
        return None
    return math.sqrt(tot / (steps * V))


def h_ratio(returns, h, lag, daily):
    """h 個月（起點延後 lag 個月）的波動倍數。daily＝returns 是日報酬（否則月報酬）。回 (倍數, 說明) 或 (None, 失敗原因)。"""
    lim = DAILY_MIN if daily else MONTHLY_MIN
    r = [x for x in returns if x is not None and math.isfinite(x)]
    if len(r) < lim:
        return None, f"{'日' if daily else '月'}報酬只有 {len(r)} 個（至少 {lim}）"
    if daily:
        r = r[-DAILY_WINDOW:]
    par, why = fit(r)
    if par is None:
        return None, why
    u = DAYS_PER_MONTH if daily else 1
    q = ratio(par, lag * u, (h + lag) * u)
    if q is None:
        return None, "預測變異不是正數"
    return q, f"{'日線' if daily else '月報酬'} n={par['n']} α={par['alpha']:.3f} β={par['beta']:.3f} 倍數 {q:.2f}"


def _selftest():
    rng = random.Random(7)
    om, al, be = 0.02, 0.08, 0.90
    s2, r = om / (1 - al - be), []
    for _ in range(4000):
        x = math.sqrt(s2) * rng.gauss(0, 1)
        r.append(x)
        s2 = om + al * x * x + be * s2
    par, why = fit(r)
    assert par is not None, why
    print(f"  合成 GARCH(0.02, 0.08, 0.90) n=4000 → ω={par['omega']:.4f} α={par['alpha']:.3f} β={par['beta']:.3f}")
    assert abs(par["alpha"] - al) < 0.04 and abs(par["beta"] - be) < 0.05, par
    assert par["omega"] > 0 and par["alpha"] >= 0 and par["beta"] >= 0 and par["alpha"] + par["beta"] < 1
    # 倍數：σ²_{T+1} 高於長期 → 倍數 > 1，期間越長越接近 1；步數 0 → None
    hi = dict(par, s2_next=par["var"] * 4)
    q1, q12 = ratio(hi, 0, 21), ratio(hi, 0, 252)
    assert q1 > q12 > 1, (q1, q12)
    lo = dict(par, s2_next=par["var"] * 0.25)
    assert ratio(lo, 0, 21) < 1 and ratio(par, 5, 5) is None
    # 延後起點：越晚開始越接近 1
    assert abs(ratio(hi, 21, 42) - 1) < abs(ratio(hi, 0, 21) - 1)
    # 等變異的雜訊：α 小、倍數接近 1；樣本太少 → 失敗原因
    iid = [rng.gauss(0, 1) for _ in range(3000)]
    q, txt = h_ratio(iid, 3, 0, True)
    assert q is None or abs(q - 1) < 0.15, (q, txt)
    assert h_ratio(iid[:100], 3, 0, True)[0] is None and h_ratio(iid[:100], 3, 0, False)[0] is None
    assert fit([1.0] * 100)[0] is None
    print("  倍數：高波動 1 個月 %.2f／12 個月 %.2f；等變異雜訊 %s" % (q1, q12, txt))
    print("vol 自我測試 PASS")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        _selftest()
    else:
        print(__doc__)
