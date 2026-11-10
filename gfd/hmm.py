"""市場狀態面：2 狀態高斯 HMM（2026-11-10，沙盤推演方法升級第二期）。

輸入（每個月一個觀測，二維）：S&P 500 月對數報酬（%，月資料 eq_spx）與 log(月實現波動)（該月日對數報酬（%）平方和開根號；
日線＝data/raw/daily_cascade.json 的 ^GSPC，只用該月的日期）。沒有日線的月份用 log(|月報酬|＋0.5) 代替（只在自我測試／缺檔時）。
不加信用利差：高收益債月資料（b_hy）2007 年才開始，加了 2005–2007 的批次就沒有狀態面；而且信用利差和實現波動高度同步，資訊重疊。

估計：Baum-Welch（EM，縮放的前向—後向），完整 2×2 共變異（加 1e-3 的對角避免退化），初始值＝依實現波動中位數分兩組（決定性，不用亂數）；
每個起算月 t 只用 t（含）以前的觀測重估一次。狀態依平均實現波動排序：0＝平穩、1＝動盪。
**只用濾波機率**（前向：P(狀態_s | 觀測_1..s)），不用平滑機率（那會用到 s 之後的觀測）。

狀態面（scenario_ledger.face_hmm）：資產 × h 的歷史 h 個月報酬（和 σ_h 同一份樣本）依各起算月 s 的濾波機率 γ_s(k) 加權，
得到每個狀態下的三類頻率；再用 t 的濾波機率 π_t(k) 混合 → P漲／持平／跌。狀態沒有資訊時退化成氣候基準。
"""
import math

import numpy as np

K = 2
MAX_ITER = 200
TOL = 1e-7
REG = 1e-3
MIN_OBS = 120          # 至少 10 年的月觀測才估
_FITS = {}


def monthly_obs(g, daily=None, sid="eq_spx"):
    """每個月格的觀測 (n×2)：月對數報酬（%）、log(月實現波動)。缺 → NaN。日線 daily＝{sid: (日期清單, 收盤清單)}（scenario_ledger.load_daily）。"""
    a = g.arr.get(sid)
    n = len(g.months)
    X = np.full((n, 2), np.nan)
    if a is None:
        return X
    with np.errstate(all="ignore"):
        r = np.full(n, np.nan)
        r[1:] = 100 * np.log(a[1:] / a[:-1])
    X[:, 0] = r
    rv = np.full(n, np.nan)
    if daily and sid in daily:
        dates, closes = daily[sid]
        ss = {}
        prev = None
        for d, c in zip(dates, closes):
            if c is None:
                continue
            c = float(c)
            if not math.isfinite(c) or c <= 0:
                continue
            if prev is not None:
                ss.setdefault(d[:7], []).append((100 * math.log(c / prev)) ** 2)
            prev = c
        for m, v in ss.items():
            i = g.pos.get(m)
            if i is not None and len(v) >= 10:
                rv[i] = 0.5 * math.log(sum(v))
    miss = ~np.isfinite(rv) & np.isfinite(r)
    rv[miss] = np.log(np.abs(r[miss]) + 0.5)
    X[:, 1] = rv
    X[~np.isfinite(X[:, 0]), :] = np.nan
    return X


def _logpdf(X, mu, cov):
    """每列在每個狀態的對數密度 (n×K)。"""
    n, d = X.shape
    out = np.empty((n, len(mu)))
    for k in range(len(mu)):
        c = cov[k]
        inv = np.linalg.inv(c)
        _s, ld = np.linalg.slogdet(c)
        z = X - mu[k]
        out[:, k] = -0.5 * (np.einsum("ij,jk,ik->i", z, inv, z) + ld + d * math.log(2 * math.pi))
    return out


def _forward(B, A, p0):
    """縮放的前向：B＝發射機率 (n×K)。回 (濾波機率 n×K, 對數概似, 每步縮放 c)。"""
    n = len(B)
    al = np.empty((n, K))
    c = np.empty(n)
    a = p0 * B[0]
    c[0] = a.sum()
    al[0] = a / c[0]
    for t in range(1, n):
        a = (al[t - 1] @ A) * B[t]
        c[t] = a.sum()
        al[t] = a / c[t]
    return al, float(np.log(c).sum()), c


def fit(X):
    """X＝連續月份的觀測（不含缺值）。回參數 dict(mu, cov, A, p0, loglik, iters)；觀測太少回 None。"""
    n = len(X)
    if n < MIN_OBS:
        return None
    med = np.median(X[:, 1])
    grp = [X[X[:, 1] <= med], X[X[:, 1] > med]]
    mu = np.array([g_.mean(0) for g_ in grp])
    cov = np.array([np.cov(g_.T) + REG * np.eye(2) for g_ in grp])
    A = np.array([[0.95, 0.05], [0.05, 0.95]])
    p0 = np.array([0.5, 0.5])
    ll_old = -np.inf
    it = 0
    for it in range(1, MAX_ITER + 1):
        lp = _logpdf(X, mu, cov)
        m = lp.max(1, keepdims=True)
        B = np.exp(lp - m)
        al, ll, c = _forward(B, A, p0)
        ll += float(m.sum())
        be = np.empty((n, K))
        be[-1] = 1.0
        for t in range(n - 2, -1, -1):
            be[t] = (A @ (B[t + 1] * be[t + 1])) / c[t + 1]
        ga = al * be
        ga /= ga.sum(1, keepdims=True)
        xi = (al[:-1, :, None] * A[None] * (B[1:] * be[1:])[:, None, :]) / c[1:, None, None]
        A = xi.sum(0)
        A /= A.sum(1, keepdims=True)
        p0 = ga[0]
        w = ga.sum(0)
        mu = (ga.T @ X) / w[:, None]
        cov = np.array([((X - mu[k]).T * ga[:, k]) @ (X - mu[k]) / w[k] + REG * np.eye(2) for k in range(K)])
        if abs(ll - ll_old) < TOL * max(1.0, abs(ll)):
            break
        ll_old = ll
    order = np.argsort(mu[:, 1])                          # 0＝平穩（實現波動低）、1＝動盪
    return dict(mu=mu[order], cov=cov[order], A=A[np.ix_(order, order)], p0=p0[order], loglik=ll, iters=it, n=n)


def filtered(X, par):
    """濾波機率（只用前向）：回 n×K；第 s 列只用 X[0..s]。缺值的月份當作沒有觀測（發射機率 1）。"""
    lp = _logpdf(np.nan_to_num(X), par["mu"], par["cov"])
    lp[~np.isfinite(X).all(1)] = 0.0
    m = lp.max(1, keepdims=True)
    B = np.exp(lp - m)
    al, _ll, _c = _forward(B, par["A"], par["p0"])
    return al


def state_at(g, T, daily=None):
    """第 T 個月月底的狀態估計：只用 T（含）以前的觀測。回 dict(filt＝(T+1)×K 濾波機率（第一個有效觀測以前是 NaN）, par, note) 或 None。
    同一行程內依觀測內容快取（偷看檢查換了資料不會拿到舊的估計）。"""
    X = monthly_obs(g, daily)[:T + 1]
    ok = np.isfinite(X).all(1)
    if not ok.any():
        return None
    first = int(np.argmax(ok))
    Xs = X[first:]
    key = (T, Xs.tobytes())
    if key in _FITS:
        return _FITS[key]
    good = Xs[np.isfinite(Xs).all(1)]
    par = fit(good)
    if par is None:
        res = None
    else:
        f = np.full((T + 1, K), np.nan)
        f[first:] = filtered(Xs, par)
        vol = np.exp(par["mu"][:, 1])
        res = dict(filt=f, par=par, note=f"HMM {par['n']} 個月、{par['iters']} 次疊代；平穩／動盪的平均月實現波動 {vol[0]:.1f}%／{vol[1]:.1f}%")
    if len(_FITS) > 2000:
        _FITS.clear()
    _FITS[key] = res
    return res


MIN_W = 12.0           # 每個狀態的有效樣本（濾波機率加總）至少 12 個月才給狀態面


def face_probs(fwd, last, filt, T, band, c=0.0):
    """狀態面的三類機率：fwd＝這個資產的 h 個月報酬序列（chains.forward）、last＝最後一個已知結果的起算位置（T−h−lag）。
    回 (P漲, P持平, P跌, 預估, 說明) 或 None（樣本不足）。"""
    if last < 0 or band is None:
        return None
    r = fwd[:last + 1]
    w = filt[:last + 1]
    ok = np.isfinite(r) & np.isfinite(w).all(1)
    if ok.sum() < 24 or not np.isfinite(filt[T]).all():
        return None
    r, w = r[ok], w[ok]
    pi = filt[T]
    nk = w.sum(0)
    if any(nk[k] < MIN_W and pi[k] >= 0.1 for k in range(K)):
        return None
    up = (r > c + band).astype(float)
    dn = (r < c - band).astype(float)
    pu = pd = est = 0.0
    for k in range(K):
        if nk[k] <= 0:
            continue
        pu += pi[k] * float(w[:, k] @ up) / nk[k]
        pd += pi[k] * float(w[:, k] @ dn) / nk[k]
        est += pi[k] * float(w[:, k] @ r) / nk[k]
    return 100 * pu, 100 * pd, est, f"動盪狀態機率 {100 * pi[1]:.0f}%；歷史樣本 平穩 {nk[0]:.0f}／動盪 {nk[1]:.0f} 個月（濾波機率加權）"


def _selftest():
    res = []

    def check(name, cond, info=""):
        res.append(bool(cond))
        print(("  PASS " if cond else "  FAIL ") + name + (f"  {info}" if info and not cond else ""))

    rng = np.random.default_rng(7)
    n = 400
    s = np.zeros(n, int)
    for t in range(1, n):
        s[t] = s[t - 1] if rng.random() < 0.95 else 1 - s[t - 1]
    mu = np.array([[1.0, 1.0], [-1.5, 2.0]])
    X = mu[s] + rng.normal(0, 0.3, (n, 2)) * np.array([3.0, 1.0])
    par = fit(X)
    f = filtered(X, par)
    acc = float(((f[:, 1] > 0.5).astype(int) == s).mean())
    check("(a) 合成兩狀態：EM 收斂、狀態依波動排序（動盪的平均波動較高）、濾波機率分類正確率 > 85%",
          par is not None and par["mu"][1, 1] > par["mu"][0, 1] and acc > 0.85, f"acc={acc:.2f} mu={par and par['mu']}")
    check("(a) 轉移矩陣每列和為 1、停留機率高", np.allclose(par["A"].sum(1), 1) and par["A"][0, 0] > 0.8 and par["A"][1, 1] > 0.8, str(par["A"]))
    Xj = X.copy()
    Xj[300:] = rng.normal(5, 5, (n - 300, 2))
    f2 = filtered(Xj, par)
    check("(b) 濾波機率只用前向：第 s 列只看 s 以前（s 之後換成垃圾，前 300 列完全不變）", np.array_equal(f[:300], f2[:300]))
    check("(c) 觀測太少 → 不估", fit(X[:50]) is None)
    # 狀態面：報酬在動盪狀態一定跌、平穩一定漲；現在 100% 動盪 → P跌 100%
    filt = np.column_stack([1 - (s == 1), (s == 1)]).astype(float)
    fwd = np.where(s == 1, -5.0, 5.0)
    T = n - 1
    filt[T] = [0.0, 1.0]
    out = face_probs(fwd, T - 12, filt, T, 1.0)
    check("(d) 狀態面：現在 100% 動盪、動盪時歷史都跌 → P跌 100%、P漲 0", out is not None and abs(out[1] - 100) < 1e-9 and out[0] == 0, str(out))
    flat = np.full((n, 2), 0.5)
    out2 = face_probs(fwd, T - 12, flat, T, 1.0)
    clim_up = 100 * float((fwd[:T - 11] > 1.0).mean())
    check("(d) 狀態沒有資訊（機率都 0.5）→ 退化成氣候頻率", out2 is not None and abs(out2[0] - clim_up) < 1e-9, f"{out2} vs {clim_up}")
    filt3 = filt.copy()
    filt3[:, :] = [1.0, 0.0]
    filt3[T] = [0.0, 1.0]
    check("(d) 現在的狀態在歷史上幾乎沒出現過（有效樣本 < 12）→ 無訊號", face_probs(fwd, T - 12, filt3, T, 1.0) is None)
    n_bad = res.count(False)
    print(f"HMM SELF-TEST {'PASSED' if not n_bad else 'FAILED'}（{len(res)} 項" + (f"，{n_bad} 項失敗" if n_bad else "") + "）")
    return not n_bad


if __name__ == "__main__":
    import sys
    sys.exit(0 if _selftest() else 1)
