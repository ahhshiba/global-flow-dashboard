"""數字稽核 Q：「推論」分頁的兩個事前登記檢定（data/infer/tests.json，gfd/infer_tests.py 產生），由獨立程式重算後逐項比對（2026-11-28）。

獨立性：不呼叫 gfd/infer_tests.py 的任何函式；只 import 它的常數＝登記內容（A_GROUPS、A、B、SECTOR_PX、SECTOR_UNMATCHED、SECTOR_PX_EXTRA、
POST_REG_CHANGES、CARD_RULE_V2、FIRST_RUN、GAP_DAYS、REGISTERED、VERSION）。CFTC 週資料用本稽核自己的讀取器（gfd/audit_cot.py），不用 gfd/cot.py 的解析；
價格自己讀 data/raw/daily_cascade.json 與 data/raw/infer_sectors.json、自己套壞價規則；相關、Spearman、區塊重排、AR(1)、BH 全部另寫。

檢查清單（2026-11-28 事前寫死；先 commit 清單與容許誤差，再跑）：
  A 設定與登記
    A1 tests.json 的 prereg（A_groups、A、B、sector_px、sector_unmatched）、post_reg 和程式常數逐條相同
    A2 登記紀律：登記 commit（2da1260、9df29af）早於實作（6efc40c）與第一次結果紀錄（06cbaad）；登記 commit 的判準區和現在逐項比對，
       每個差異要對到 POST_REG_CHANGES 的一條，對不到＝不符
    A3 多重比較的分母：自己數 A_GROUPS（16 組）→ 主要 32、可得性 16；檢定 B 的檢定清單（主要 1＋次要 14＝15）× 兩版（8／11 產業）＋各自的反向檢查 1＝32；
       對頁面 m_main、m_avail、n_tests、B.m、B.n_tests_all 與 sections 的「N 個檢定」
  B 檢定 A 的資料：每組的部位序列自己重建（Form PF 照抄 data/hfagg/site.json；CFTC 兩個口徑從原始 zip；13F 從 profiles.json 的拆解取跨機構中位數、至少 3 家）、
    價格（daily_cascade＋自己的壞價修正；修正筆數對 px_fixes）；期數 T、起訖日、AR(1) 的 φ／平均／殘差標準差／配對數
  C 檢定 A 每組：k＝−L…+L 每格的相關與配對數；H1（k＝−1）、H2（k＝+1）、H2_avail 的相關、n、起訖日、配對內容（季／年逐對比；週比雜湊）；k0
    正負號：用自己造的合成序列（部位變化＝上一期報酬）確認 k＝−1 是追價、k＝+1 是領先；頁面 H1 的相關＝頁面 leadlag 的 k＝−1 那一格
  D 可得性（最重要）：自己從日期算「公布後第一期」的起點（Form PF 季末＋180 天、13F 年底＋45 天、CFTC 部位日＋7 天後第一個收盤；政府停擺的週不算），
    配對內容要和頁面一致；「故意提前一期」（起點往前一期）重算的配對雜湊與相關要和頁面不同（證明窗口位置真的被用到）；
    檢定 B：每年的窗口起點＝隔年 3 月第一個交易日、晚於年底 13F 的申報期限（年底＋45 天）；提前一年重算平均 IC 要和頁面不同
  E 隨機模擬的量：區塊重排 p、AR(1) 隨機對照百分位、打亂標籤 p 與分位數
    (a) 用登記的種子（sha256 規則）與自己重寫的抽樣流程（random.Random）重現 → 逐位元比（exact／corr）；
    (b) 另一組種子獨立重做同樣次數 → mcp／mcpct／mcint（統計一致）
  F BH（q＝0.10）兩族（主要 32、可得性 16）、每格等級（四級規則）、卡片等級（原規則 v1 與更動 1 的 v2；v2 的隨機對照組數第 95 百分位：(a) 重現、(b) 統計一致）、
    BH 後成立數、原始 p ≤ 0.10 個數
  G 檢定 B：每家每年的拆解（年底對年底、相鄰）、等權／市值加權合計、窗口（m12、m3、pre12）、每個產業的相對報酬、每年 rank IC（平均名次 Spearman）、
    平均、t、年數、p（(a)(b)）、百分位、打亂分布的 5／50／95 分位、BH、等級、反向檢查、15 個檢定的組數門檻、11 產業版（更動 2）
  H 會議案例：主動加碼最多的那一家、比重、之後 12 個月相對報酬；「23% → 7%」等三個比重型態的搜尋
  I 規則產生的句子：檢定 A／B 的 seen、answer、effect、sections 的 summary——用自己的數字照同樣句型重組後逐字比
  J 對帳：CFTC 對沖基金口徑最新一週淨部位 vs data/cot/site.json now；data_until
  K 正負號：^TNX 的單位（殖利率百分比，bp＝×100）、美元指數「-%」單位；Form PF 匯市正負號沒有出處＝待人工核對
狀態與容許誤差照 audit_core。
"""
import bisect
import datetime as dt
import hashlib
import itertools
import json
import math
import operator
import pathlib
import random
import statistics

from . import audit_core as K
from . import audit_infer as AI     # 稽核自己的共用小工具（格式化、壞價、BH、登記紀律）
from . import infer_tests as IT     # 只用常數（登記內容）；不呼叫任何函式

CAT = "infertest"
TAB = "infer"
SRCF = "data/infer/tests.json"
INDEP = 7_000_003                   # (b) 獨立重做：種子＝sha256 規則算出的登記種子 XOR 這個數（事前寫死）
PERIOD_DAYS = dict(w=7, q=91, y=365)
GAP = dict(w=10, q=100, y=380)      # 登記在 A["stat"] 的文字裡：週 10 天、季 100 天、年 380 天


def ordn(iso):
    return dt.date(int(iso[:4]), int(iso[5:7]), int(iso[8:10])).toordinal()


def seed_of(base, *key):
    return int(hashlib.sha256("|".join(map(str, (base,) + key)).encode()).hexdigest()[:12], 16)


class Px:
    def __init__(self, sym, dates, closes):
        self.sym, self.dates, self.ords = sym, list(dates), [ordn(d) for d in dates]
        self.c = [float(v) for v in closes]

    def ok(self, i):
        return math.isfinite(self.c[i]) and self.c[i] > 0

    def le(self, d, gap=7):
        i = bisect.bisect_right(self.ords, d) - 1
        while i >= 0 and not self.ok(i):
            i -= 1
        return i if i >= 0 and d - self.ords[i] <= gap else None

    def ge(self, d, gap=7):
        i = bisect.bisect_left(self.ords, d)
        while i < len(self.ords) and not self.ok(i):
            i += 1
        return i if i < len(self.ords) and self.ords[i] - d <= gap else None

    def lt(self, d):
        i = bisect.bisect_left(self.ords, d) - 1
        while i >= 0 and not self.ok(i):
            i -= 1
        return i if i >= 0 else None

    def chg(self, i, j, unit):
        a, b = self.c[i], self.c[j]
        if unit == "bp":
            return -(b - a) * 100.0
        r = 100.0 * (b / a - 1)
        return -r if unit == "-%" else r

    def fwd(self, d, lag, hz, unit):
        i = self.ge(d + lag)
        if i is None:
            return None, None
        tgt = self.ords[i] + hz
        if tgt > self.ords[-1]:
            return None, None
        j = self.le(tgt)
        if j is None or j <= i:
            return None, None
        return self.chg(i, j, unit), self.dates[i]


def zs(v):
    n = len(v)
    m = sum(v) / n
    s = math.sqrt(sum((x - m) ** 2 for x in v) / n)
    return None if s == 0 else [(x - m) / s for x in v]


def pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    a = sum((x - mx) ** 2 for x in xs)
    b = sum((y - my) ** 2 for y in ys)
    if a == 0 or b == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(a * b)


def avg_ranks(v):
    srt = sorted(range(len(v)), key=lambda i: v[i])
    out = [0.0] * len(v)
    i = 0
    while i < len(srt):
        j = i
        while j + 1 < len(srt) and v[srt[j + 1]] == v[srt[i]]:
            j += 1
        for k in range(i, j + 1):
            out[srt[k]] = (i + j) / 2.0 + 1
        i = j + 1
    return out


def mid_pct(obs, null):
    if obs is None or not null:
        return None
    return 100.0 * (sum(1 for v in null if v < obs) + 0.5 * sum(1 for v in null if v == obs)) / len(null)


def bh_q(ps, q):
    idx = sorted((i for i, p in enumerate(ps) if p is not None), key=lambda i: (ps[i], i))
    m = len(idx)
    sig, qv = [False] * len(ps), [None] * len(ps)
    kmax = 0
    for r, i in enumerate(idx, 1):
        if ps[i] <= q * r / m:
            kmax = r
    for r, i in enumerate(idx, 1):
        sig[i] = r <= kmax
    run = 1.0
    for r in range(m, 0, -1):
        i = idx[r - 1]
        run = min(run, ps[i] * m / r)
        qv[i] = run
    return sig, qv


# ───────────────────────── 上游 ─────────────────────────
def load_up(data, year_now=None):
    data = pathlib.Path(data)
    up = dict(hf=AI.load_json(data / "hfagg" / "site.json"), prof=AI.load_json(data / "inst13f" / "profiles.json"), cot=AI.load_json(data / "cot" / "site.json"))
    syms = sorted({g["px"] for g in IT.A_GROUPS} | set(IT.SECTOR_PX.values()) | set(IT.SECTOR_PX_EXTRA.values()) | {"^GSPC"})
    P, fixes = AI.load_daily(data / "raw", syms, extra=set(IT.SECTOR_PX_EXTRA.values()))
    up["px"] = {s: Px(s, *P[s]) for s in P}
    up["fixes"] = fixes
    cache = data / "raw" / "cot"
    up["cftc"] = None
    if cache.exists() and any(cache.glob("*.zip")):
        from . import audit_cot as AC
        yn = year_now or dt.date.today().year
        dt_, St = AC.series_tff(AC.read_tff(cache, yn)[0])
        dl, Sl = AC.series_long(AC.read_legacy(cache, yn))
        up["cftc"] = dict(tff=(dt_, St), leg=(dl, Sl))
    return up


def fy_of(prof):
    out = {}
    for ins in (prof or {}).get("institutions", []):
        ys = {y["year"]: y for y in ins.get("years", [])}
        got = {}
        for t, y in sorted(ys.items()):
            p = ys.get(t - 1)
            if y.get("decomp") and not y.get("not_q4") and y.get("vs") == t - 1 and p is not None and not p.get("not_q4"):
                got[t] = y["decomp"]
        out[ins["key"]] = got
    return out


def obs_of(up, g):
    """每組的部位序列 [(日期, 值)]（自己重建）。"""
    if g["src"] == "pf":
        hf = up["hf"] or {}
        if not hf.get("ok"):
            return None
        p = g["pos"]
        if p == "gne_pct":
            v = hf["gne_pct"]
        elif p.startswith("markets."):
            _, mid, fld = p.split(".")
            v = next(m for m in hf["markets"] if m["id"] == mid)[fld]
        else:
            v = hf["cash"][p.split(".")[1]]
        return list(zip(hf["dates"], v))
    if g["src"] in ("tff", "leg"):
        if not up.get("cftc"):
            return None
        ds, S = up["cftc"][g["src"]]
        return [(d, v) for d, v in zip(ds, S[g["pos"]]["npct"]) if v is not None]
    fy = fy_of(up["prof"])
    out = []
    for t in sorted({t for v in fy.values() for t in v}):
        vals = [fy[k][t]["flow_pct"] for k in sorted(fy) if t in fy[k] and fy[k][t].get("flow_pct") is not None]
        if len(vals) >= IT.B["min_inst"]:
            out.append((f"{t}-12-31", 100.0 * statistics.median(vals)))
    return out


def shutdown(d):
    from . import cot as CO          # 只用常數
    return any(a <= d <= b for a, b, _ in CO.SHUTDOWNS)


def gdata(g, obs, px, lag_shift=0):
    f, unit = g["freq"], g["unit"]
    dates = [d for d, _ in obs]
    pos = [v for _, v in obs]
    T = len(dates)
    x, r, av, ent = [None] * T, [None] * T, [None] * T, [None] * T
    idx = [px.le(ordn(d)) for d in dates] if px else [None] * T
    for t in range(1, T):
        if ordn(dates[t]) - ordn(dates[t - 1]) > GAP[f]:
            continue
        if g["src"] != "f13" and pos[t] is not None and pos[t - 1] is not None:
            x[t] = g["orient"] * (pos[t] - pos[t - 1])
        if idx[t] is not None and idx[t - 1] is not None and idx[t] > idx[t - 1]:
            r[t] = px.chg(idx[t - 1], idx[t], unit)
    if g["src"] == "f13":
        for t in range(T):
            x[t] = None if pos[t] is None else g["orient"] * pos[t]
        if T and idx[0] is not None:
            i0 = px.le(ordn(f"{int(dates[0][:4]) - 1}-12-31"))
            if i0 is not None and idx[0] > i0:
                r[0] = px.chg(i0, idx[0], unit)
    lag = dict(pf=IT.A["avail"]["pf_days"], f13=IT.A["avail"]["f13_days"], tff=IT.A["avail"]["cot_days"], leg=IT.A["avail"]["cot_days"])[g["src"]]
    lag_used = lag - lag_shift * PERIOD_DAYS[f]
    hz = IT.A["avail"]["horizon"][f]
    for t in range(T):
        if x[t] is None or not px or (g["src"] in ("tff", "leg") and shutdown(dates[t])):
            continue
        av[t], ent[t] = px.fwd(ordn(dates[t]), lag_used, hz, unit)
    return dict(dates=dates, pos=pos, x=x, r=r, av=av, ent=ent, lag=lag, hz=hz)


def pairs(D, k):
    T = len(D["dates"])
    return [t for t in range(T) if D["x"][t] is not None and 0 <= t + k < T and D["r"][t + k] is not None]


def hyp_sets(D):
    return {"H1": [(t, D["r"][t - 1]) for t in pairs(D, -1)], "H2": [(t, D["r"][t + 1]) for t in pairs(D, 1)],
            "H2_avail": [(t, D["av"][t]) for t in range(len(D["dates"])) if D["x"][t] is not None and D["av"][t] is not None]}


def perm(xs, ys, block, perms, seed, two):
    zx, zy = zs(xs), zs(ys)
    if zx is None or zy is None:
        return None, None, []
    n = len(zx)
    obs = sum(map(operator.mul, zx, zy)) / n
    blocks = [zx[i:i + block] for i in range(0, n, block)]
    order = list(range(len(blocks)))
    rng = random.Random(seed)
    null = []
    for _ in range(perms):
        rng.shuffle(order)
        null.append(sum(map(operator.mul, itertools.chain.from_iterable(blocks[j] for j in order), zy)) / n)
    cnt = sum(1 for v in null if abs(v) >= abs(obs) - 1e-12) if two else sum(1 for v in null if v >= obs - 1e-12)
    return obs, (1 + cnt) / (1 + perms), null


def ar1(vals):
    v = [x for x in vals if x is not None]
    if len(v) < 5:
        return None
    m = sum(v) / len(v)
    pr = [(vals[t - 1] - m, vals[t] - m) for t in range(1, len(vals)) if vals[t] is not None and vals[t - 1] is not None]
    den = sum(a * a for a, _ in pr)
    if len(pr) < 4 or den == 0:
        return None
    phi = max(-0.99, min(0.99, sum(a * b for a, b in pr) / den))
    return m, phi, math.sqrt(sum((b - phi * a) ** 2 for a, b in pr) / len(pr)), len(pr)


def ar1_draws(g, D, sets, n, seed):
    fit = ar1(D["pos"])
    if not fit:
        return None, None
    m, phi, sd, _ = fit
    rng = random.Random(seed)
    T = len(D["pos"])
    gap_ok = [False] + [ordn(D["dates"][t]) - ordn(D["dates"][t - 1]) <= GAP[g["freq"]] for t in range(1, T)]
    ys = {k: zs([y for _, y in pl]) if len(pl) >= 3 else None for k, pl in sets.items()}
    out = {k: [] for k in sets}
    s0 = sd / math.sqrt(1 - phi * phi)
    for _ in range(n):
        cur = m + rng.gauss(0.0, s0)
        sim = [cur]
        for _t in range(1, T):
            cur = m + phi * (cur - m) + rng.gauss(0.0, sd)
            sim.append(cur)
        sim = [None if D["pos"][t] is None else sim[t] for t in range(T)]
        if g["src"] == "f13":
            xs = [None if v is None else g["orient"] * v for v in sim]
        else:
            xs = [None] + [g["orient"] * (sim[t] - sim[t - 1]) if gap_ok[t] and sim[t] is not None and sim[t - 1] is not None else None for t in range(1, T)]
        for k, pl in sets.items():
            if ys[k] is None:
                continue
            zx = zs([xs[t] for t, _ in pl])
            if zx is None:
                out[k].append(None)
                continue
            c = sum(map(operator.mul, zx, ys[k])) / len(zx)
            out[k].append(c if k == "H1" else abs(c))
    return out, fit


def p_from(v, sn, perms):
    return (1 + len(sn) - bisect.bisect_left(sn, v - 1e-12)) / (1 + perms)


def count_p95(draws):
    draws = [d for d in draws if d]
    if not draws:
        return None, {}
    n = min(len(d) for d in draws)
    cnts = sorted(sum(1 for d in draws if d[j] is not None and d[j] <= IT.CARD_RULE_V2["q"]) for j in range(n))
    if not cnts:
        return None, {}
    dist = {}
    for c in cnts:
        dist[c] = dist.get(c, 0) + 1
    return cnts[math.ceil(IT.CARD_RULE_V2["pct"] / 100 * len(cnts)) - 1], {str(k): dist[k] for k in sorted(dist)}


def grade_cell(n, sig, pctl, p, min_n):
    if n < min_n:
        return "資料不足"
    if sig and pctl is not None and pctl >= 95:
        return "站得住"
    if p is not None and p <= 0.10:
        return "有一點跡象"
    return "看不出來"


def card_v1(grades, m):
    if "站得住" in grades:
        return "站得住"
    if sum(1 for x in grades if x == "有一點跡象") > 0.10 * m:
        return "有一點跡象"
    if all(x == "資料不足" for x in grades):
        return "資料不足"
    return "看不出來"


def card_v2(grades, ps, p95):
    if "站得住" in grades:
        return "站得住"
    if all(x == "資料不足" for x in grades):
        return "資料不足"
    n = sum(1 for p in ps if p is not None and p <= IT.CARD_RULE_V2["q"])
    return "有一點跡象" if p95 is not None and n > p95 else "看不出來"


def _C(book):
    def C(item, page, calc, tol="exact", nd=None, subject="", period="", source=SRCF, note=""):
        return book.check(CAT, item, page, calc, tol=tol, nd=nd, subject=subject, period=period, source=source, note=note, tab=TAB)
    return C


def pairs_sha(D, pl):
    ts = [t for t, _ in pl]
    return hashlib.sha256(json.dumps([[D["dates"][t], D["x"][t], y] for t, y in pl]).encode()).hexdigest()[:16], ts


def audit_A(book, Ap, up, independent=True, log=print):
    """檢定 A。回傳自己算的彙總（給句子用）。"""
    C = _C(book)
    groups = IT.A_GROUPS
    cells_p = {c["id"]: c for c in Ap["cells"]}
    mine = []
    C("組數（自己數 A_GROUPS）", Ap.get("n_groups"), len(groups), subject="A3 多重比較的分母")
    for g in groups:
        cp = cells_p.get(g["id"]) or {}
        sub = f"檢定 A｜{g['name']}"
        obs = obs_of(up, g)
        px = up["px"].get(g["px"])
        if obs is None:
            book.unverifiable(CAT, "部位序列", None, "上游資料讀不到（CFTC 原始 zip 或 Form PF）", subject=sub, tab=TAB)
            continue
        D = gdata(g, obs, px)
        f = g["freq"]
        C("期數 T、起訖日", [cp.get("T"), cp.get("first"), cp.get("last")], [len(obs), obs[0][0] if obs else None, obs[-1][0] if obs else None], subject=sub)
        C("prov：期數與起訖", [(cp.get("prov") or {}).get("n_obs"), (cp.get("prov") or {}).get("first"), (cp.get("prov") or {}).get("last")],
          [len(obs), obs[0][0] if obs else None, obs[-1][0] if obs else None], subject=sub)
        C("可得性延遲（天）與公布後第一期長度", [cp.get("lag_days"), cp.get("horizon_days")], [D["lag"], D["hz"]], subject=sub,
          note="登記：Form PF 季末＋180、13F 年底＋45、CFTC 部位日＋7 天後第一個收盤；第一期 週 7／季 91／年 365 天")
        L = IT.A["lags"][f]
        ll = {v["k"]: v for v in cp.get("leadlag") or []}
        for k in range(-L, L + 1):
            ts = pairs(D, k)
            r_ = pearson([D["x"][t] for t in ts], [D["r"][t + k] for t in ts]) if len(ts) >= 3 else None
            C(f"k＝{k:+d} 的相關與配對數", [(ll.get(k) or {}).get("n")], [len(ts)], subject=sub)
            C(f"k＝{k:+d} 的相關", (ll.get(k) or {}).get("r"), r_, "corr", subject=sub)
        C("k0（同一期相關）", cp.get("k0"), (ll.get(0) or {}).get("r"), subject=sub)
        sets = hyp_sets(D)
        fit_seed = seed_of(IT.A["random_control"]["seed"], g["id"], "ar1")
        rand, fit = ar1_draws(g, D, sets, IT.A["random_control"]["n"], fit_seed)
        if fit:
            fp = cp.get("ar1") or {}
            C("AR(1) 平均、φ、殘差標準差", [fp.get("mean"), fp.get("phi"), fp.get("sd")], [fit[0], fit[1], fit[2]], subject=sub)
            C("AR(1) 配對數", fp.get("n_pairs"), fit[3], subject=sub)
        rand_b = None
        if independent and fit:
            rand_b, _ = ar1_draws(g, D, sets, IT.A["random_control"]["n"], fit_seed ^ INDEP)
        cm = dict(id=g["id"], name=g["name"], freq=f, hyp={}, k0=(ll.get(0) or {}).get("r"), rp={})
        for h, pl in sets.items():
            H = (cp.get("hyp") or {}).get(h) or {}
            subh = f"{sub}｜{h}"
            sha, ts = pairs_sha(D, pl)
            C("配對數 n、起訖日", [H.get("n"), H.get("first"), H.get("last")], [len(pl), D["dates"][ts[0]] if ts else None, D["dates"][ts[-1]] if ts else None], subject=subh)
            C("配對內容雜湊（日期、Δpos、報酬）", (H.get("recon") or {}).get("sha"), sha, subject=subh,
              note="逐位元相同＝部位變化、報酬、窗口位置都和網站一樣" + ("；可得性版本：報酬起點＝" + {"pf": "季末＋180 天", "f13": "年底＋45 天", "tff": "部位日＋7 天", "leg": "部位日＋7 天"}[g["src"]] + "後第一個收盤" if h == "H2_avail" else ""))
            if f != "w":
                pr = (H.get("recon") or {}).get("pairs") or []
                C("配對逐對（季／年）", json.dumps(pr), json.dumps([[D["dates"][t], D["x"][t], y] for t, y in pl]), subject=subh)
            if h == "H2_avail":
                gaps = [ordn(D["ent"][t]) - ordn(D["dates"][t]) for t, _ in pl if D["ent"][t]]
                C("可得性：每一對的報酬起點 − 部位日 ≥ 登記延遲", min(gaps) if gaps else None, min(gaps) if gaps and min(gaps) >= D["lag"] else f"< {D['lag']}", subject=subh,
                  period=(f"例：部位 {D['dates'][pl[0][0]]} → 起算 {D['ent'][pl[0][0]]}" if pl else ""), note=f"最小差 {min(gaps) if gaps else '—'} 天（登記 {D['lag']} 天）")
                Ds = gdata(g, obs, px, lag_shift=1)
                ps_ = [(t, Ds["av"][t]) for t in range(len(Ds["dates"])) if Ds["x"][t] is not None and Ds["av"][t] is not None]
                sha_s, _ = pairs_sha(Ds, ps_)
                rs = pearson([Ds["x"][t] for t, _ in ps_], [y for _, y in ps_]) if len(ps_) >= 3 else None
                differ = sha_s != (H.get("recon") or {}).get("sha") and (rs is None or H.get("r") is None or abs(rs - H["r"]) > 1e-6)
                (book.passed if differ else book.failed)(CAT, "「提前一期」重算（報酬起點往前一期）和頁面不同＝窗口位置真的被用到",
                                                          f"頁面 r {AI.fm(H.get('r'), 4)}", f"提前一期 r {AI.fm(rs, 4)}（雜湊 {sha_s}）", subject=subh, tab=TAB, tol="雜湊與相關都要不同")
            xs, ys = [D["x"][t] for t, _ in pl], [y for _, y in pl]
            two = h != "H1"
            seed = seed_of(IT.A["seed"], g["id"], h)
            C("區塊重排的種子（sha256 規則）", H.get("seed"), seed, subject=subh)
            C("重排次數、區塊長度", [H.get("perms"), H.get("block")], [IT.A["perms"], IT.A["block"][f]], subject=subh)
            obs_, p, null = perm(xs, ys, IT.A["block"][f], IT.A["perms"], seed, two) if len(pl) >= 3 else (None, None, [])
            C("相關（Pearson）", H.get("r"), pearson(xs, ys), "corr", subject=subh)
            C("區塊重排 p（登記種子重現）", H.get("p"), p, "corr", subject=subh, note="逐位元重現：random.Random(登記種子) 整塊打亂、抽樣迴圈自己寫")
            stat = None if obs_ is None else (obs_ if h == "H1" else abs(obs_))
            sn = sorted((v if h == "H1" else abs(v)) for v in null)
            C("重排分布第 95 百分位（登記種子重現）", H.get("perm_p95"), sn[int(0.95 * len(sn)) - 1] if sn else None, "corr", subject=subh, note="逐位元重現")
            if independent and len(pl) >= 3:
                _, pb, _ = perm(xs, ys, IT.A["block"][f], IT.A["perms"], seed ^ INDEP, two)
                C("區塊重排 p（獨立種子重做）", H.get("p"), pb, "mcp", nd=IT.A["perms"], subject=subh, note=f"統計一致：種子＝登記種子 XOR {INDEP}")
            rr = (rand or {}).get(h) or []
            rn = [v for v in rr if v is not None]
            pct = mid_pct(stat, rn)
            C("AR(1) 隨機對照百分位（登記種子重現）", H.get("pct"), pct, "corr", subject=subh, note="逐位元重現：random.Random(sha256 種子).gauss")
            C("AR(1) 隨機條數、第 95 百分位", [H.get("rand_n")], [len(rn)], subject=subh)
            C("AR(1) 隨機第 95 百分位的值", H.get("rand_p95"), sorted(rn)[int(0.95 * len(rn)) - 1] if len(rn) >= 20 else None, "corr", subject=subh)
            if rand_b is not None:
                rb = [v for v in rand_b.get(h) or [] if v is not None]
                if rb and H.get("pct") is not None:
                    C("AR(1) 隨機對照百分位（獨立種子重做）", H.get("pct"), mid_pct(stat, rb), "mcpct", nd=len(rb), subject=subh, note=f"統計一致：種子 XOR {INDEP}")
                cm.setdefault("rpb", {})[h] = [None if v is None else p_from(v, sn, IT.A["perms"]) for v in (rand_b.get(h) or [])] if sn else []
            cm["rp"][h] = [None if v is None else p_from(v, sn, IT.A["perms"]) for v in rr] if sn else []
            cm["hyp"][h] = dict(r=obs_, p=p, n=len(pl), pct=pct, page=H)
        C("頁面 H1（追價）的相關＝頁面 leadlag 的 k＝−1", (cp.get("hyp") or {}).get("H1", {}).get("r"), (ll.get(-1) or {}).get("r"), "corr", subject=sub,
          note="兩個是網站用不同公式（z 分數內積 vs Pearson）算的同一個量，只差浮點誤差")
        C("頁面 H2（領先）的相關＝頁面 leadlag 的 k＝+1", (cp.get("hyp") or {}).get("H2", {}).get("r"), (ll.get(1) or {}).get("r"), "corr", subject=sub)
        mine.append(cm)
    # BH 兩族、等級
    fam_main = [(c, h) for c in mine for h in ("H1", "H2")]
    fam_av = [(c, "H2_avail") for c in mine]
    C("主要檢定數 m（16 組 × 追價、領先）", Ap["summary"]["m_main"], sum(1 for c, h in fam_main if c["hyp"][h]["p"] is not None), subject="A3 多重比較的分母")
    C("可得性檢定數 m（16 組）", Ap["summary"]["m_avail"], sum(1 for c, h in fam_av if c["hyp"][h]["p"] is not None), subject="A3 多重比較的分母")
    C("登記的檢定數（主要、可得性）", [Ap["summary"]["m_registered_main"], Ap["summary"]["m_registered_avail"]], [2 * len(groups), len(groups)], subject="A3 多重比較的分母")
    C("頁面寫的檢定總數", Ap.get("n_tests"), 3 * len(groups), subject="A3 多重比較的分母")
    for fam in (fam_main, fam_av):
        sig, qv = bh_q([c["hyp"][h]["p"] for c, h in fam], IT.A["bh"]["q"])
        for (c, h), s_, q_ in zip(fam, sig, qv):
            H = c["hyp"][h]
            H.update(sig=bool(s_), q=q_, grade=grade_cell(H["n"], s_, H["pct"], H["p"], IT.A["min_n"]))
            subh = f"檢定 A｜{c['name']}｜{h}"
            C("BH 判定", H["page"].get("sig"), H["sig"], subject=subh)
            C("BH 調整後 q", H["page"].get("q"), q_, "corr", subject=subh)
            C("等級（四級規則）", H["page"].get("grade"), H["grade"], subject=subh)
    S = Ap["summary"]
    ms = dict(m_main=sum(1 for c, h in fam_main if c["hyp"][h]["p"] is not None), m_avail=sum(1 for c, h in fam_av if c["hyp"][h]["p"] is not None),
              n_sig_main=sum(1 for c, h in fam_main if c["hyp"][h]["sig"]), n_sig_avail=sum(1 for c, h in fam_av if c["hyp"][h]["sig"]),
              n_raw10_main=sum(1 for c, h in fam_main if (c["hyp"][h]["p"] or 1) <= 0.10), n_raw10_avail=sum(1 for c, h in fam_av if (c["hyp"][h]["p"] or 1) <= 0.10),
              n_sig_chase=sum(1 for c in mine if c["hyp"]["H1"]["sig"]))
    for key, h in (("lead", "H2"), ("chase", "H1"), ("avail", "H2_avail")):
        gr = [c["hyp"][h]["grade"] for c in mine]
        ms[f"grade_{key}_v1"] = card_v1(gr, len(gr))
        p95, dist = count_p95([c["rp"].get(h) for c in mine])
        ms[f"null_p95_{key}"], ms[f"null_dist_{key}"] = p95, dist
        ms[f"raw10_{key}"] = sum(1 for c in mine if (c["hyp"][h]["p"] or 1) <= 0.10)
        ms[f"grade_{key}"] = card_v2(gr, [c["hyp"][h]["p"] for c in mine], p95)
        if independent and all(c.get("rpb") for c in mine):
            pb, _ = count_p95([c["rpb"].get(h) for c in mine])
            C(f"卡片隨機對照：原始 p ≤ 0.10 組數第 95 百分位（{h}，獨立種子重做）", S.get(f"null_p95_{key}"), pb, "mcint", subject="F 檢定 A 卡片",
              note=f"統計一致；獨立重做時 v2 卡片等級＝{card_v2(gr, [c['hyp'][h]['p'] for c in mine], pb)}（頁面 {S.get(f'grade_{key}')}）")
    for k, v in ms.items():
        C(f"彙總 {k}" + ("（登記種子重現）" if k.startswith("null_") else ""), jAI(S.get(k)), jAI(v), subject="F 檢定 A 卡片")
    log(f"[audit infertest] 檢定 A：{len(mine)} 組")
    return dict(cells=mine, summary=ms)


def jAI(v):
    return AI.jnorm(v)


# ───────────────────────── 檢定 B ─────────────────────────
def windows(px, t, required=None, shift=0):
    """{窗口: (起日, 迄日, {代碼: 報酬})}；shift＝整個窗口往前移幾年（「提前一期」對照用）。迄起日取 ^GSPC 的日期。"""
    out = {}
    era = ordn("1998-12-22")
    t0 = t - shift
    specs = dict(m12=("mar", ordn(f"{t0 + 2}-03-01")), m3=("mar", ordn(f"{t0 + 1}-06-01")), pre12=("pre", None))
    for w, (kind, bound) in specs.items():
        rets, d0, d1, dead = {}, None, None, False
        for s, P in px.items():
            must = required is None or s in required
            if kind == "mar":
                i = P.ge(ordn(f"{t0 + 1}-03-01"))
                if i is None or P.ords[-1] < bound:
                    if must:
                        dead = True
                        break
                    continue
                j = P.lt(bound)
            else:
                i, j = P.le(ordn(f"{t0 - 1}-12-31")), P.le(ordn(f"{t0}-12-31"))
            if i is None or j is None or j <= i or P.ords[i] < era:
                if must:
                    dead = True
                    break
                continue
            rets[s] = P.chg(i, j, "%")
            if s == "^GSPC":
                d0, d1 = P.dates[i], P.dates[j]
        if not dead and rets:
            out[w] = (d0, d1, rets)
    return out


def agg(fy, keys, t, mode, secs):
    have = [k for k in keys if t in fy.get(k, {})]
    if len(have) < (IT.B["min_inst"] if len(keys) > 1 else 1):
        return None, have
    if mode == "vw":
        ws = [max(0.0, fy[k][t].get("v0") or 0.0) for k in have]
        tot = sum(ws)
        if tot <= 0:
            return None, have
        return [sum(w * (fy[k][t]["sectors"].get(s) or {}).get("active", 0.0) for w, k in zip(ws, have)) / tot for s in secs], have
    return [sum((fy[k][t]["sectors"].get(s) or {}).get("active", 0.0) for k in have) / len(have) for s in secs], have


def rows_b(fy, keys, px, mode, win, smap, required, shift=0):
    secs = list(smap)
    rows, det = [], []
    for t in sorted({t for k in keys for t in fy.get(k, {})}):
        a_, have = agg(fy, keys, t, mode, secs)
        if a_ is None:
            continue
        W = windows(px, t, required, shift).get(win)
        if not W:
            continue
        d0, d1, rets = W
        use = [i for i, s in enumerate(secs) if smap[s] in rets]
        rows.append((t, [a_[i] for i in use], [rets[smap[secs[i]]] - rets["^GSPC"] for i in use]))
        det.append(dict(year=t, n_inst=len(have), inst=have, win=[d0, d1], sectors=[secs[i] for i in use], spx=rets["^GSPC"]))
    return rows, det


def ic_calc(rows, perms, seed, two=False):
    years, za, zr = [], [], []
    for t, a, rr in rows:
        ra, rb = zs(avg_ranks(a)), zs(avg_ranks(rr))
        if ra is None or rb is None:
            continue
        years.append(t)
        za.append(ra)
        zr.append(rb)
    n = len(years)
    if n < 2:
        return dict(n=n, years=years, ic=[], mean=None, t=None, p=None, pct=None, null=[])
    ic = [sum(map(operator.mul, a, b)) / len(a) for a, b in zip(za, zr)]
    mean = sum(ic) / n
    sd = statistics.stdev(ic)
    rng = random.Random(seed)
    null = []
    for _ in range(perms):
        tot = 0.0
        for a, b in zip(za, zr):
            bb = b[:]
            rng.shuffle(bb)
            tot += sum(map(operator.mul, a, bb)) / len(a)
        null.append(tot / n)
    if two:
        cnt = sum(1 for v in null if abs(v) >= abs(mean) - 1e-12)
        pc = mid_pct(abs(mean), [abs(v) for v in null])
    else:
        cnt = sum(1 for v in null if v >= mean - 1e-12)
        pc = mid_pct(mean, null)
    sn = sorted(null)
    return dict(n=n, years=years, ic=ic, mean=mean, t=mean / (sd / math.sqrt(n)) if sd > 0 else None, p=(1 + cnt) / (1 + perms), pct=pc,
                null_lo=sn[int(0.05 * perms)], null_med=sn[perms // 2], null_hi=sn[int(0.95 * perms) - 1], null=null)


def spearman_plain(a, b):
    """每年 IC 的另一種算法（平均名次後直接 Pearson），和上面 z 分數內積的寫法互相對照。"""
    return AI_pearson(avg_ranks(a), avg_ranks(b))


def AI_pearson(x, y):
    return pearson(x, y)


def audit_B(book, Bp, up, smap, required, tag, independent=True, log=print):
    C = _C(book)
    fy = fy_of(up["prof"])
    prof = up["prof"] or {}
    labels = {i["key"]: i.get("label", i["key"]) for i in prof.get("institutions", [])}
    px = {s: up["px"][s] for s in list(smap.values()) + ["^GSPC"] if s in up["px"]}
    allk = sorted(fy)
    specs = [("main", "等權 12 個月（主要）", allk, "ew", "m12"), ("m3", "等權 3 個月", allk, "ew", "m3"), ("vw", "市值加權 12 個月", allk, "vw", "m12")]
    specs += [(f"inst_{k}", f"{labels.get(k, k)} 12 個月", [k], "ew", "m12") for k in allk]
    specs.append(("focus", "focus 五家等權 12 個月", [k for k in (prof.get("focus") or []) if k in fy], "ew", "m12"))
    sd = (lambda tid: seed_of(IT.B["null"]["seed"], tid)) if tag is None else (lambda tid: seed_of(IT.B["null"]["seed"], tag, tid))
    pt = {x["id"]: x for x in Bp["tests"]}
    nm = "檢定 B" + ("" if tag is None else "（11 產業版）")
    C("檢定清單（主要 1＋次要 14）", [x["id"] for x in Bp["tests"]], [s[0] for s in specs], subject=f"{nm}｜A3 多重比較的分母")
    C("檢定數 m", Bp["m"], len(specs), subject=f"{nm}｜A3 多重比較的分母", note="15＝主要 1＋等權 3 個月＋市值加權＋11 家＋focus")
    tests = []
    for tid, label, keys, mode, win in specs:
        x = pt.get(tid) or {}
        sub = f"{nm}｜{label}"
        rows, det = rows_b(fy, keys, px, mode, win, smap, required)
        T = ic_calc(rows, IT.B["null"]["perms"], sd(tid))
        C("種子（sha256 規則）", x.get("seed"), sd(tid), subject=sub)
        C("年數、年份", [x.get("n"), x.get("years")], [T["n"], T["years"]], subject=sub)
        for i, (v, w) in enumerate(zip(x.get("ic") or [], T["ic"])):
            C(f"{T['years'][i]} 年 rank IC", v, w, "corr", subject=sub)
            r_ = next(r for r in rows if r[0] == T["years"][i])
            C(f"{T['years'][i]} 年 rank IC（另一種算法：平均名次 Pearson）", v, spearman_plain(r_[1], r_[2]), "corr", subject=sub)
        dp = {d["year"]: d for d in x.get("detail") or []}
        for (t, a_, rel), d in zip(rows, det):
            y = dp.get(t) or {}
            subd = f"{sub}｜{t} 年"
            C("窗口起訖日", y.get("win"), d["win"], subject=subd)
            if win in ("m12", "m3"):
                C("可得性：窗口起點晚於年底 13F 申報期限（年底＋45 天）而且是隔年 3 月第一個交易日", d["win"][0] > (dt.date(t, 12, 31) + dt.timedelta(days=45)).isoformat()
                  and d["win"][0] >= f"{t + 1}-03-01" and d["win"][0] <= f"{t + 1}-03-08", True, subject=subd, period=f"{t}-12-31 → 起點 {d['win'][0]}")
            C("產業、家數、機構", [y.get("sectors"), y.get("n_inst"), y.get("inst")], [d["sectors"], d["n_inst"], d["inst"]], subject=subd)
            C("產業主動變化（合計）", json.dumps(y.get("active")), json.dumps(a_), subject=subd, note="浮點值逐位元相同")
            for i, s in enumerate(d["sectors"]):
                C(f"相對報酬（{s} − S&P 500）", (y.get("rel") or [None] * 99)[i], rel[i], "corr", subject=subd)
            C("S&P 500 報酬", y.get("spx"), d["spx"], "corr", subject=subd)
        C("平均 IC", x.get("mean"), T["mean"], "corr", subject=sub)
        C("t 值", x.get("t"), T["t"], "copy", subject=sub)
        C("打亂標籤 p（登記種子重現）", x.get("p"), T["p"], "corr", subject=sub, note="逐位元重現：random.Random(登記種子) 每年各自打亂")
        C("打亂分布百分位（登記種子重現）", x.get("pct"), T["pct"], "corr", subject=sub)
        if T["null"]:
            C("打亂分布 5／50／95 分位（登記種子重現）", [x.get("null_lo"), x.get("null_med"), x.get("null_hi")], [T["null_lo"], T["null_med"], T["null_hi"]], subject=sub)
        if independent and T["p"] is not None:
            Tb = ic_calc(rows, IT.B["null"]["perms"], sd(tid) ^ INDEP)
            C("打亂標籤 p（獨立種子重做）", x.get("p"), Tb["p"], "mcp", nd=IT.B["null"]["perms"], subject=sub, note=f"統計一致：種子 XOR {INDEP}")
            T["null_b"] = Tb["null"]
        tests.append(dict(T, id=tid, label=label, x=x))
    sig, qv = bh_q([t["p"] for t in tests], 0.10)
    for t, s_, q_ in zip(tests, sig, qv):
        g = grade_cell(t["n"], s_, t["pct"], t["p"], IT.B["min_years"])
        t["grade"], t["sig"] = g, s_
        C("BH 判定、等級", [t["x"].get("sig"), t["x"].get("grade")], [bool(s_), g], subject=f"{nm}｜{t['label']}")
        C("BH 調整後 q", t["x"].get("q"), q_, "corr", subject=f"{nm}｜{t['label']}")
    rows, det = rows_b(fy, allk, px, "ew", "pre12", smap, required)
    R = ic_calc(rows, IT.B["null"]["perms"], sd("reverse"), two=True)
    rv = Bp["reverse"]
    C("反向檢查：年數、平均 IC、t", [rv.get("n"), rv.get("years")], [R["n"], R["years"]], subject=f"{nm}｜反向檢查")
    C("反向檢查平均 IC", rv.get("mean"), R["mean"], "corr", subject=f"{nm}｜反向檢查")
    C("反向檢查雙尾 p（登記種子重現）", rv.get("p"), R["p"], "corr", subject=f"{nm}｜反向檢查")
    for d, y in zip(det, rv.get("detail") or []):
        C("反向檢查窗口（t−1 年底 → t 年底）", y.get("win"), d["win"], subject=f"{nm}｜反向檢查｜{d['year']}")
    rgrade = grade_cell(R["n"], R["p"] is not None and R["p"] <= 0.10, R["pct"], R["p"], IT.B["min_years"])
    C("反向檢查等級", rv.get("grade"), rgrade, subject=f"{nm}｜反向檢查")
    draws = []
    for t in tests:
        sn = sorted(t["null"])
        draws.append([(1 + len(sn) - bisect.bisect_left(sn, v - 1e-12)) / (1 + IT.B["null"]["perms"]) for v in t["null"]] if sn else [])
    p95, dist = count_p95(draws)
    n10 = sum(1 for t in tests if (t["p"] or 1) <= 0.10)
    g1 = tests[0]["grade"]
    g2 = g1 if g1 in ("站得住", "資料不足") else ("有一點跡象" if (tests[0]["p"] is not None and tests[0]["p"] <= 0.10 and p95 is not None and n10 > p95) else "看不出來")
    C("15 個檢定原始 p ≤ 0.10 個數、BH 後成立數", [Bp.get("n_raw10"), Bp.get("n_sig")], [n10, sum(1 for t in tests if t["sig"])], subject=f"{nm}｜卡片")
    C("隨機對照組數第 95 百分位與分布（登記種子重現）", [Bp.get("null_p95"), AI.jnorm(Bp.get("null_dist"))], [p95, dist], subject=f"{nm}｜卡片")
    C("卡片等級（更動 1 的 v2、原規則 v1）", [Bp.get("grade"), Bp.get("grade_v1")], [g2, g1], subject=f"{nm}｜卡片")
    if independent and all(t.get("null_b") for t in tests):
        db = []
        for t, t0 in zip(tests, draws):
            sn = sorted(t["null"])
            db.append([(1 + len(sn) - bisect.bisect_left(sn, v - 1e-12)) / (1 + IT.B["null"]["perms"]) for v in t["null_b"]])
        pb, _ = count_p95(db)
        C("隨機對照組數第 95 百分位（獨立種子重做）", Bp.get("null_p95"), pb, "mcint", subject=f"{nm}｜卡片", note="統計一致")
    # 提前一年（可得性）：主要檢定的窗口整個往前一年，平均 IC 要和頁面不同
    rs, _ = rows_b(fy, allk, px, "ew", "m12", smap, required, shift=1)
    Ts = ic_calc(rs, 1, 1)
    differ = Ts["mean"] is None or tests[0]["mean"] is None or abs(Ts["mean"] - tests[0]["mean"]) > 1e-6
    (book.passed if differ else book.failed)(CAT, "「提前一年」重算（窗口從 t 年 3 月起）主要檢定平均 IC 和頁面不同＝窗口位置真的被用到",
                                              AI.fm(tests[0]["x"].get("mean"), 4), AI.fm(Ts["mean"], 4), subject=f"{nm}｜可得性", tab=TAB, tol="要不同")
    log(f"[audit infertest] {nm}：{len(tests)} 個檢定")
    return dict(tests=tests, rev=R, m=len(specs), n_sig=sum(1 for t in tests if t["sig"]), n_raw10=n10, grade=g2, fy=fy, labels=labels, px=px)


def r_(v, nd=2):
    x = AI.hu(v, nd) if isinstance(v, (int, float)) and math.isfinite(v) else None
    return "—" if x is None else str(x)


def sg(v, nd=2):
    s = r_(v, nd)
    return s if s.startswith("-") or s == "—" else "+" + s


def audit_cases(book, cases_p, up, MB):
    C = _C(book)
    fy, labels, prof = MB["fy"], MB["labels"], up["prof"] or {}
    xpx = dict(MB["px"], **{v: up["px"][v] for v in IT.SECTOR_PX_EXTRA.values() if v in up["px"]})
    smap = dict(IT.SECTOR_PX, **{k: v for k, v in IT.SECTOR_PX_EXTRA.items() if v in xpx})
    req = set(IT.SECTOR_PX.values()) | {"^GSPC"}
    W = {}

    def win(t, s):
        sym = smap.get(s)
        if t not in W:
            W[t] = windows(xpx, t, req).get("m12")
        if not sym:
            return dict(rel=None)
        if not W[t] or sym not in W[t][2]:
            return dict(rel=None)
        d0, d1, rets = W[t]
        return dict(rel=rets[sym] - rets["^GSPC"], win=[d0, d1], px=sym)
    pc = {c["id"]: c for c in cases_p}
    for cid, t, secs in (("c2020", 2020, ["非必需消費", "必需消費", "醫療"]), ("c2023", 2023, ["科技"])):
        items = {i["sector"]: i for i in (pc.get(cid) or {}).get("items", [])}
        for s in secs:
            best = None
            for k in sorted(fy):
                d = fy[k].get(t)
                a = ((d or {}).get("sectors", {}).get(s) or {}).get("active") if d else None
                if a is not None and (best is None or a > best[1]):
                    best = (k, a, d["sectors"][s].get("w0"), d["sectors"][s].get("w1"))
            y = items.get(s) or {}
            sub = f"會議案例｜{t} {s}"
            if not best:
                C("找不到", y.get("found"), False, subject=sub)
                continue
            R = win(t, s)
            C("主動加碼最多的機構、主動變化、比重", [y.get("inst"), y.get("active"), y.get("w0"), y.get("w1")], [best[0], best[1], best[2], best[3]], subject=sub)
            C("之後 12 個月相對報酬", y.get("rel"), R.get("rel"), "corr", subject=sub)
            if R.get("rel") is not None:
                C("窗口與代碼", [y.get("win"), y.get("px")], [R["win"], R["px"]], subject=sub)
                txt = (f"{t} 年{s}主動加碼最多的是 {labels.get(best[0], best[0])}：比重 {r_(100 * best[2], 1)}% → {r_(100 * best[3], 1)}%，其中主動 {sg(100 * best[1], 1)} 個百分點；"
                       f"之後 12 個月（{R['win'][0]}～{R['win'][1]}）{R['px']} 相對 S&P 500 {sg(R['rel'], 1)} 個百分點。")
                if best[1] > 0:
                    C("案例句子", y.get("text"), txt, subject=sub)
    items = {i["pattern"]: i for i in (pc.get("c_weight") or {}).get("items", [])}
    for a_pct, b_pct in ((23, 7), (27, 7), (17, 35)):
        hits = []
        for ins in prof.get("institutions", []):
            q4 = {y["year"]: y for y in ins.get("years", []) if not y.get("not_q4")}
            for s in sorted({s for y in q4.values() for s in (y.get("sectors") or {}) if s != "未分類"}):
                for ya in sorted(q4):
                    wa = (q4[ya].get("sectors") or {}).get(s)
                    if wa is None or r_(100 * wa, 0) != str(a_pct):
                        continue
                    for yb in sorted(q4):
                        wb = (q4[yb].get("sectors") or {}).get(s)
                        if yb > ya and wb is not None and r_(100 * wb, 0) == str(b_pct):
                            hits.append((yb - ya, -abs(wb - wa), ya, ins["key"], s, yb, wa, wb))
        y = items.get(f"{a_pct}% → {b_pct}%") or {}
        sub = f"會議案例｜「{a_pct}% → {b_pct}%」"
        C("找到與否、符合組數", [y.get("found"), y.get("n_hits")], [bool(hits), len(hits) if hits else None], subject=sub)
        if hits:
            hits.sort(key=lambda h: (h[0], h[1], h[2], h[3], h[4]))
            _, _, ya, k, s, yb, wa, wb = hits[0]
            C("哪一家、哪個產業、哪兩年、比重", [y.get("inst"), y.get("sector"), y.get("y0"), y.get("y1"), y.get("w0"), y.get("w1")], [k, s, ya, yb, wa, wb], subject=sub)
            C("之後 12 個月相對報酬", y.get("rel"), win(yb, s).get("rel"), "corr", subject=sub)


def texts_A(SA, cells, Ap):
    nm = {c["id"]: c["name"] for c in cells}

    def names(h, g):
        return [nm[c["id"]] for c in cells if c["hyp"][h]["grade"] == g]
    T = [f"一共比了 {SA['m_main']} 個主要檢定（{len(cells)} 組 × 追價、領先），BH 校正（q = 0.10）後成立 {SA['n_sig_main']} 個；"
         f"原始 p ≤ 0.10 的有 {SA['n_raw10_main']} 個，純運氣預期約 {r_(0.10 * SA['m_main'], 1)} 個。"]
    for h, word in (("H1", "追價（部位跟在上一期價格後面）"), ("H2", "領先（部位走在下一期價格前面）")):
        ok, hint = names(h, "站得住"), names(h, "有一點跡象")
        T.append(f"{word}：站得住 {len(ok)} 組" + (f"（{'、'.join(ok)}）" if ok else "") + f"；有一點跡象 {len(hint)} 組" + (f"（{'、'.join(hint)}）" if hint else "") + "。")
    ok, hint = names("H2_avail", "站得住"), names("H2_avail", "有一點跡象")
    T.append(f"外人能用的版本（公布後才進場，另一族 {SA['m_avail']} 個檢定）：BH 後成立 {SA['n_sig_avail']} 個" + (f"（{'、'.join(ok)}）" if ok else "")
             + f"；原始 p ≤ 0.10 的 {SA['n_raw10_avail']} 個" + (f"（{'、'.join(hint)}）" if hint else "") + "。")
    big = max(cells, key=lambda c: abs(c["k0"] or 0))
    if big.get("k0") is not None:
        T.append(f"同一期（k = 0，沒有檢定，只是描述）相關最大的是{big['name']}：{sg(big['k0'], 2)}——部位和價格同時動，分不出誰先。")
    W = {"站得住": "站得住", "有一點跡象": "有一點跡象（還不能下結論）", "看不出來": "看不出來", "資料不足": "資料不足"}
    rs = [c["hyp"]["H1"]["r"] for c in cells if c["hyp"]["H1"]["grade"] == "站得住"]
    r2 = max(r * r for r in rs) if rs else None
    ans = (f"追價：{W[SA['grade_chase']]}" + (f"（{SA['n_sig_chase']} 組過校正，但上一期價格最多只解釋部位變化的約 {r_(100 * r2, 1)}%）" if r2 is not None else "")
           + f"；領先：{W[SA['grade_lead']]}（原始 p ≤ 0.10 的 {SA['raw10_lead']} 組，隨機對照第 95 百分位是 {SA['null_p95_lead']} 組）"
           + f"；公布後外人能不能用：{W[SA['grade_avail']]}（BH 後成立 {SA['n_sig_avail']}／{SA['m_avail']}）。")
    st = [(c["hyp"]["H1"]["r"], c) for c in cells if c["hyp"]["H1"]["grade"] == "站得住"]
    if st:
        lo, hi = min(r for r, _ in st), max(r for r, _ in st)
        unit = "週" if {c["freq"] for _, c in st} == {"w"} else "期"
        eff = (f"效果大小：追價站得住的 {len(st)} 組，相關 {r_(lo, 2)}～{r_(hi, 2)}；相關 {r_(lo, 2)}＝上一{unit}的報酬只能解釋這一{unit}部位變化的約 {r_(100 * lo * lo, 1)}%，"
               f"相關 {r_(hi, 2)} 也只有約 {r_(100 * hi * hi, 1)}%（r²）。「站得住」是說不是運氣，不是說很強；其餘 {r_(100 - 100 * hi * hi, 0)}% 以上的部位變化和上一{unit}價格無關。")
    else:
        eff = "沒有任何一組站得住，所以沒有效果大小可說。"
    gs = f"追價：{SA['grade_chase']}｜領先：{SA['grade_lead']}｜公布後可用：{SA['grade_avail']}"
    ns = [c["hyp"]["H2"]["n"] for c in cells]
    sec_n = f"{len(cells)} 組；每組 {min(ns)}～{max(ns)} 期；{SA['m_main'] + SA['m_avail']} 個檢定" if ns else "—"
    return T, ans, eff, gs, sec_n, r2


def texts_B(MB, MX):
    M, R = MB["tests"][0], MB["rev"]
    T = []
    if M["mean"] is not None:
        T.append(f"主要檢定（等權、12 個月）：{M['n']} 年（{M['years'][0]}～{M['years'][-1]} 的 13F），歷年 rank IC 平均 {sg(M['mean'], 3)}（t 值 {r_(M['t'], 2)}），"
                 f"在隨機打亂的第 {r_(M['pct'], 0)} 百分位，單尾 p = {r_(M['p'], 3)}；IC > 0 的年數 {sum(1 for v in M['ic'] if v > 0)}／{M['n']}。")
    T.append(f"一共 {MB['m']} 個檢定（主要 1 ＋ 次要 {MB['m'] - 1}）一起做 BH 校正（q = 0.10），成立 {MB['n_sig']} 個；原始 p ≤ 0.10 的 {MB['n_raw10']} 個，純運氣預期約 {r_(0.10 * MB['m'], 1)} 個。")
    sec = [x for x in MB["tests"][1:] if x["mean"] is not None and x["n"] >= IT.B["min_years"]]
    if sec:
        lo, hi = min(sec, key=lambda x: (x["mean"], x["id"])), max(sec, key=lambda x: (x["mean"], x["id"]))
        T.append(f"次要檢定（年數 ≥ {IT.B['min_years']} 的）裡平均 IC 最高的是{hi['label']}（{sg(hi['mean'], 3)}，{hi['n']} 年）、最低的是{lo['label']}（{sg(lo['mean'], 3)}，t 值 {r_(lo['t'], 2)}）；"
                 "登記的是單尾（IC > 0），反方向不檢定，只是描述。")
    if R["mean"] is not None:
        T.append(f"反向檢查（主動變化 vs 之前 12 個月相對報酬，追價）：平均 IC {sg(R['mean'], 3)}，雙尾 p = {r_(R['p'], 3)}，{R['n']} 年。")
    head = {"站得住": "主動加碼的產業之後一年比較好，過了校正與隨機對照", "有一點跡象": "方向偏正但還不能下結論", "資料不足": "資料不足，判斷不了"}.get(MB["grade"], "看不出主動加碼的產業之後一年比較好")
    ans = f"{head}（平均 IC {sg(M['mean'], 3)}，p = {r_(M['p'], 3)}，{M['n']} 年，8 個產業）"
    if MX:
        X = MX["tests"][0]
        ans += f"；加進醫療、通訊、房地產（登記後的更動）：平均 IC {sg(X['mean'], 3)}，p = {r_(X['p'], 3)}，{MX['grade']}"
    return T, ans + "。"


REG_MAP_T = {
    "CARD_RULE_V2": (1, "卡片層級「有一點跡象」改用隨機對照組數第 95 百分位"),
    "SECTOR_PX_EXTRA": (2, "補 XLV／XLC／XLRE 並列 11 產業版"),
    "INFER_SECTORS_CACHE": (2, "XLV／XLC／XLRE 的獨立快取檔"),
    "INFER_SECTORS_STALE_DAYS": (2, "XLV／XLC／XLRE 快取 7 天更新"),
    "FIRST_RUN": (0, "第一次對真資料跑的紀錄（程式 commit、輸入指紋、輸出雜湊），不是判準"),
}


def audit(book, site, up, root=None, independent=True, registration_check=True, log=print, viz=None):
    n0 = len(book.rows)
    C = _C(book)
    pr = site.get("prereg") or {}
    for k, v in (("A_groups", IT.A_GROUPS), ("A", IT.A), ("B", IT.B), ("sector_px", IT.SECTOR_PX), ("sector_unmatched", IT.SECTOR_UNMATCHED)):
        C(f"prereg.{k} 和程式常數相同", json.dumps(AI.jnorm(pr.get(k)), sort_keys=True, ensure_ascii=False), json.dumps(AI.jnorm(v), sort_keys=True, ensure_ascii=False), subject="A1 判準")
    C("post_reg 條數", len(site.get("post_reg") or []), len(IT.POST_REG_CHANGES), subject="A1 登記後更動")
    for i, (a, b) in enumerate(zip(site.get("post_reg") or [], IT.POST_REG_CHANGES)):
        C("post_reg 逐條和程式相同", a, b, subject=f"A1 登記後更動第 {i + 1} 條")
    gtxt = IT.A["stat"]
    C("相鄰兩期的間隔上限（登記文字 vs 稽核用的值）", all(f"{w}" in gtxt for w in ("10 天", "100 天", "380 天")), True, subject="A1 判準", note=f"稽核用 {GAP}")
    if registration_check and root is not None:
        AI.registration(book, CAT, TAB, root, "gfd/infer_tests.py", ["2da1260", "9df29af"], "6efc40c", IT.POST_REG_CHANGES, REG_MAP_T)
        log_ = AI.git_lines(root, "log", "--format=%h %cI", "-1", "06cbaad")
        if log_:
            C("第一次真資料結果紀錄（06cbaad）晚於登記", log_.split()[1] > (AI.git_lines(root, "log", "--format=%cI", "-1", "9df29af") or "").strip(), True,
              subject="A2 登記紀律", period=log_.strip())
    # 價格
    for s, n in sorted((site.get("px_fixes") or {}).items()):
        C("壞價修正筆數（自己套 casestudy 的規則常數）", n, up["fixes"].get(s), subject=f"價格｜{s}", source="data/raw/daily_cascade.json")
    for s, d in sorted(((site.get("data_until") or {}).get("px") or {}).items()):
        C("價格最後一天", d, up["px"][s].dates[-1] if s in up["px"] else None, subject=f"價格｜{s}")
    MA = audit_A(book, site["A"], up, independent, log)
    MB = audit_B(book, site["B"], up, IT.SECTOR_PX, None, None, independent, log)
    MX = None
    ext = site["B"].get("ext")
    xmap = dict(IT.SECTOR_PX, **{k: v for k, v in IT.SECTOR_PX_EXTRA.items() if v in up["px"]})
    C("11 產業版存在＝三檔快取都在", ext is not None, len(xmap) > len(IT.SECTOR_PX), subject="檢定 B（11 產業版）")
    if ext and len(xmap) > len(IT.SECTOR_PX):
        MX = audit_B(book, ext, up, xmap, set(IT.SECTOR_PX.values()) | {"^GSPC"}, "ext11", independent, log)
    nall = MB["m"] + 1 + ((MX["m"] + 1) if MX else 0)
    C("檢定 B 一共幾個檢定（兩版各 15＋反向 1）", site["B"].get("n_tests_all"), nall, subject="A3 多重比較的分母")
    audit_cases(book, site["B"].get("cases") or [], up, MB)
    if viz is not None:
        audit_viz_tests(book, viz.get("tests"), up, dict(MB, A_cells=site["A"]["cells"]))
    # 句子
    TA, ans, eff, gs, secn, _ = texts_A(MA["summary"], MA["cells"], site["A"])
    for i, (a, b) in enumerate(zip(site["A"]["seen"], TA)):
        C("檢定 A 事實句", a, b, subject=f"I 句子｜檢定 A 第 {i + 1} 句")
    C("檢定 A 句數", len(site["A"]["seen"]), len(TA), subject="I 句子")
    C("檢定 A 總表答案", site["A"]["answer"], ans, subject="I 句子")
    C("檢定 A 效果大小（r²）", site["A"]["effect"], eff, subject="I 句子")
    C("檢定 A 等級字串", site["A"]["grade_str"], gs, subject="I 句子")
    TB, bans = texts_B(MB, MX)
    for i, (a, b) in enumerate(zip(site["B"]["seen"], TB)):
        C("檢定 B 事實句", a, b, subject=f"I 句子｜檢定 B 第 {i + 1} 句")
    C("檢定 B 總表答案", site["B"]["answer"], bans, subject="I 句子")
    if MX:
        TX, _ = texts_B(MX, None)
        for i, (a, b) in enumerate(zip(ext.get("seen") or [], TX)):
            C("檢定 B 11 產業版事實句", a, b, subject=f"I 句子｜11 產業版第 {i + 1} 句")
    secs = {s["id"]: s["summary"] for s in site.get("sections") or []}
    C("sections 檢定 A：樣本數字串", (secs.get("leadlag") or {}).get("n"), secn, subject="I 句子")
    C("sections 檢定 A：答案與等級＝卡片", [(secs.get("leadlag") or {}).get("answer"), (secs.get("leadlag") or {}).get("grade")], [ans, gs], subject="I 句子")
    C("sections 檢定 B：樣本數字串", (secs.get("rotation") or {}).get("n"), f"{MB['tests'][0]['n']} 年 × 8 個產業；{nall} 個檢定", subject="I 句子")
    C("sections 檢定 B：答案與等級＝卡片", [(secs.get("rotation") or {}).get("answer"), (secs.get("rotation") or {}).get("grade")], [bans, MB["grade"]], subject="I 句子")
    # 對帳與正負號
    cot = up.get("cot") or {}
    now = {x["id"]: x for x in cot.get("now", [])}
    for g in IT.A_GROUPS:
        if g["src"] == "tff" and g["pos"] in now:
            obs = obs_of(up, g) or []
            if obs:
                C("對帳：CFTC 對沖基金口徑最新一週淨部位 vs data/cot/site.json now（網站存到一位小數）", now[g["pos"]]["npct"], obs[-1][1], "num", nd=1,
                  subject=f"J 對帳｜{g['id']}", period=obs[-1][0], source="data/cot/site.json now")
    syn_r = [math.sin(0.7 * t) + 0.3 * math.cos(1.9 * t) for t in range(80)]
    syn = dict(dates=[(dt.date(2000, 1, 4) + dt.timedelta(days=7 * t)).isoformat() for t in range(80)], x=[None] + syn_r[:-1], r=syn_r)
    c_m1 = pearson([syn["x"][t] for t in pairs(syn, -1)], [syn["r"][t - 1] for t in pairs(syn, -1)])
    c_p1 = pearson([syn["x"][t] for t in pairs(syn, 1)], [syn["r"][t + 1] for t in pairs(syn, 1)])
    C("正負號：合成序列「部位變化＝上一期報酬」在 k＝−1 的相關＝1（k<0＝追價）", round(c_m1, 12), 1.0, subject="K 正負號｜k 軸定義",
      note=f"同一序列 k＝+1 的相關 {c_p1:.3f}（不是 1）；稽核的 pairs(k) 和頁面 H1＝k−1、H2＝k+1 的對應見 C")
    tnx = up["px"].get("^TNX")
    if tnx:
        vals = [v for v in tnx.c if math.isfinite(v)]
        C("正負號：^TNX 是殖利率百分比（中位數在 0～20 之間，bp＝差 × 100）", 0 < AI.median(vals) < 20, True, subject="K 正負號｜單位", period=f"中位數 {AI.median(vals):.2f}")
    book.review(CAT, "Form PF 匯市淨曝險的正負號（正＝做多外幣？）", "登記為正＝做多外幣（A.pf_fx_note）", "沒有出處", subject="K 正負號｜pf_fx", tab=TAB,
                note="H1 單尾的方向取決於這個正負號；A_LIMITS 已常駐寫明不確定。H2 是雙尾不受影響")
    log(f"[audit infertest] 完成：{len(book.rows) - n0} 筆")
    return dict(A=MA, B=MB, X=MX)


# ───────────────────────── 自我測試（封閉：合成資料 → gfd/infer_tests.py 的函式產生頁面 → 稽核全部通過 → 改壞要抓得到） ─────────────────────────
def fake_up(seed=11):
    rnd = random.Random(seed)
    D = [d for d in ((dt.date(2005, 1, 3) + dt.timedelta(days=k)) for k in range(7600)) if d.weekday() < 5]
    px = {}
    for s in sorted({g["px"] for g in IT.A_GROUPS} | set(IT.SECTOR_PX.values()) | {"^GSPC"}):
        v, c = (4.0 if s == "^TNX" else 100.0), []
        for _ in D:
            v = v + rnd.gauss(0, 0.03) if s == "^TNX" else v * math.exp(rnd.gauss(0, 0.01))
            c.append(max(v, 0.1))
        px[s] = Px(s, [d.isoformat() for d in D], c)
    W = [(dt.date(2006, 6, 13) + dt.timedelta(days=7 * k)).isoformat() for k in range(400)]
    cf = {}
    for src in ("tff", "leg"):
        S = {}
        for iid in {g["pos"] for g in IT.A_GROUPS if g["src"] == src}:
            v, out = 0.0, []
            for k in range(len(W)):
                v = 0.8 * v + rnd.gauss(0, 3)
                out.append(None if k in (50, 51) else v)
            S[iid] = dict(npct=out)
        cf[src] = (W, S)
    Q = [AI.qend(f"{y}Q{q}") for y in range(2013, 2026) for q in (1, 2, 3, 4)]
    sv = lambda: [rnd.gauss(40, 5) for _ in Q]   # noqa: E731
    hf = dict(ok=True, dates=Q, markets=[dict(id="equity", net=sv()), dict(id="bonds", net=sv()), dict(id="fx", net=sv())], cash=dict(long=sv()), gne_pct=sv())
    insts = []
    for i, k in enumerate(("a1", "b2", "c3", "d4")):
        years = [dict(year=2000, report="2000-12-31", not_q4=False)]
        for y in range(2001, 2025):
            sec = {s: dict(active=rnd.gauss(0, 0.02), w0=rnd.uniform(0, 0.3), w1=rnd.uniform(0, 0.3)) for s in IT.SECTOR_PX}
            years.append(dict(year=y, report=f"{y}-12-31", not_q4=False, vs=y - 1, sectors={s: rnd.uniform(0, 0.3) for s in IT.SECTOR_PX},
                              decomp=dict(flow_pct=rnd.gauss(0, 0.05), v0=1e9 * (1 + i), sectors=sec)))
        insts.append(dict(key=k, label=k.upper(), years=years))
    return dict(px=px, fixes={}, cftc=cf, hf=hf, prof=dict(institutions=insts, focus=["a1", "b2", "c3"]), cot={})


def page_from(up):
    """用 gfd/infer_tests.py 的函式（只在自我測試裡）把合成資料做成頁面的檢定 A／B。"""
    from . import cot as CO
    tp = {s: IT.Px(s, P.dates, P.c) for s, P in up["px"].items()}
    data = {}
    for g in IT.A_GROUPS:
        obs = obs_of(up, g)
        data[g["id"]] = IT.group_data(g, obs, tp.get(g["px"]), shutdown=CO.in_shutdown if g["src"] in ("tff", "leg") else None)
    RA = IT.run_a(IT.A_GROUPS, data)
    for c in RA["cells"]:                              # compute() 另外補的 prov（期數與起訖）
        o = obs_of(up, next(g for g in IT.A_GROUPS if g["id"] == c["id"]))
        c["prov"] = dict(n_obs=len(o), first=o[0][0] if o else None, last=o[-1][0] if o else None)
    fy = IT.f13_years(up["prof"])
    bpx = {s: tp[s] for s in list(IT.SECTOR_PX.values()) + ["^GSPC"]}
    RB = IT.run_b(fy, bpx, {i["key"]: i["label"] for i in up["prof"]["institutions"]}, up["prof"]["focus"])
    return AI.jnorm(dict(RA, n_groups=len(IT.A_GROUPS), n_tests=RA["summary"]["m_main"] + RA["summary"]["m_avail"])), AI.jnorm(RB)


def selftest(ok):
    print("[audit selftest] 推論的事前登記檢定（合成資料 → gfd/infer_tests.py 的函式產生頁面）")
    up = fake_up()
    Ap, Bp = page_from(up)

    def runA(a, ind=False):
        b = K.Book()
        audit_A(b, a, up, independent=ind, log=lambda *x: None)
        return b, [r for r in b.rows if r["result"] == K.FAIL]

    def runB(bb):
        b = K.Book()
        audit_B(b, bb, up, IT.SECTOR_PX, None, None, independent=False, log=lambda *x: None)
        return b, [r for r in b.rows if r["result"] == K.FAIL]
    b, bad = runA(Ap, ind=True)
    ok(len(b.rows) > 1000 and not bad, f"檢定 A 合成資料 {len(b.rows)} 筆全部通過（含獨立種子重做的統計一致）" + (f"（不符：{[(r['subject'], r['item'], r['page'], r['calc']) for r in bad[:3]]}）" if bad else ""))
    b2, bad = runB(Bp)
    ok(len(b2.rows) > 300 and not bad, f"檢定 B 合成資料 {len(b2.rows)} 筆全部通過" + (f"（不符：{[(r['subject'], r['item'], r['page'], r['calc']) for r in bad[:3]]}）" if bad else ""))
    a2 = AI.jnorm(Ap)
    a2["cells"][5]["hyp"]["H1"]["r"] += 0.01
    _, bad = runA(a2)
    ok(any(r["item"] == "相關（Pearson）" for r in bad), "改壞一個數字（CFTC 一組 H1 的相關 +0.01）→ 不符")
    a3 = AI.jnorm(Ap)
    h = a3["cells"][0]["hyp"]["H2"]
    h["grade"] = "有一點跡象" if h["grade"] != "有一點跡象" else "看不出來"
    _, bad = runA(a3)
    ok(any(r["item"] == "等級（四級規則）" for r in bad), "改壞一個等級（Form PF 股市 H2）→ 不符")
    # 報酬窗口提前一期：頁面的可得性版本改成「起點往前一期」算出來的配對（季資料那組整串換掉）
    a4 = AI.jnorm(Ap)
    g = IT.A_GROUPS[0]
    Ds = gdata(g, obs_of(up, g), up["px"][g["px"]], lag_shift=1)
    pl = [(t, Ds["av"][t]) for t in range(len(Ds["dates"])) if Ds["x"][t] is not None and Ds["av"][t] is not None]
    sha, _ = pairs_sha(Ds, pl)
    a4["cells"][0]["hyp"]["H2_avail"]["recon"] = dict(sha=sha, pairs=[[Ds["dates"][t], Ds["x"][t], y] for t, y in pl])
    _, bad = runA(a4)
    ok(any(r["item"] == "配對內容雜湊（日期、Δpos、報酬）" for r in bad) and any(r["item"] == "配對逐對（季／年）" for r in bad),
       "把 Form PF 股市的公布後報酬窗口提前一季（季末＋89 天）→ 不符")
    b3 = AI.jnorm(Bp)
    det = b3["tests"][0]["detail"][3]
    det["win"] = [f"{int(det['win'][0][:4]) - 1}{det['win'][0][4:]}", f"{int(det['win'][1][:4]) - 1}{det['win'][1][4:]}"]
    _, bad = runB(b3)
    ok(any(r["item"] == "窗口起訖日" for r in bad), "把檢定 B 主要檢定某一年的報酬窗口提前一年 → 不符")
    b4 = AI.jnorm(Bp)
    b4["tests"][0]["ic"][2] = 0.05
    b4["grade"] = "有一點跡象" if b4["grade"] != "有一點跡象" else "看不出來"
    _, bad = runB(b4)
    ok(any("rank IC" in r["item"] for r in bad) and any(r["item"].startswith("卡片等級") for r in bad), "改壞檢定 B 一年的 IC（0.05）與卡片等級 → 都抓到")
    # V6～V8：用稽核自己重建的量組一份 viz.tests（r、n 另對 gfd/infer_tests.py 產生的檢定 A 頁面），全部通過；再各改壞一處
    MBs = audit_B(K.Book(), Bp, up, IT.SECTOR_PX, None, None, independent=False, log=lambda *x: None)
    MBs["A_cells"] = Ap["cells"]
    Vt = AI.jnorm(audit_viz_tests(K.Book(), {"scatter": {"group": "leg_es"}}, up, MBs))

    def runV(v):
        b = K.Book()
        audit_viz_tests(b, v, up, MBs)
        return b, [r for r in b.rows if r["result"] == K.FAIL]
    b5, bad = runV(Vt)
    ok(len(b5.rows) > 200 and not bad and Vt["b_cases"]["cases"], f"viz.tests 合成資料 {len(b5.rows)} 筆全部通過（含 r、n 和檢定 A 頁面相同）"
       + (f"（不符：{[(r['subject'], r['item']) for r in bad[:3]]}）" if bad else ""))
    for what, f, item in (("散布圖 k＝−1 的 r", lambda v: v["scatter"]["k_m1"].__setitem__("r", v["scatter"]["k_m1"]["r"] + 0.01), "r"),
                          ("b_groups 一年的前三平均", lambda v: v["b_groups"]["years"][2].__setitem__("top_rel", v["b_groups"]["years"][2]["top_rel"] + 0.5), "前三／中二／後三的平均相對報酬"),
                          ("b_cases 一條線的終點", lambda v: v["b_cases"]["cases"][0]["lines"][0]["pts"][-1].__setitem__(1, v["b_cases"]["cases"][0]["lines"][0]["pts"][-1][1] + 1.0), "窗口終點的值＝案例 rel"),
                          ("b_groups 一年的窗口提前一年", lambda v: v["b_groups"]["years"][1].__setitem__("win", [f"{int(x[:4]) - 1}{x[4:]}" for x in v["b_groups"]["years"][1]["win"]]),
                           "年、窗口、前三、後三、同值")):
        v = AI.jnorm(Vt)
        f(v)
        _, bad = runV(v)
        ok(any(r["item"] == item for r in bad), f"改壞 {what} → 不符")
    syn_r = [math.sin(0.7 * t) for t in range(50)]
    syn = dict(dates=[str(t) for t in range(50)], x=[None] + syn_r[:-1], r=syn_r)
    ok(abs(pearson([syn["x"][t] for t in pairs(syn, -1)], [syn["r"][t - 1] for t in pairs(syn, -1)]) - 1) < 1e-12, "k＝−1＝部位跟在上一期報酬後面（追價）")


# ───────────────────────── V6～V8：推論分頁圖用資料 viz.tests（2026-11-29） ─────────────────────────
def my_groups(rows, det):
    out = []
    for (t, a_, rel), d in zip(rows, det):
        order = sorted(range(len(a_)), key=lambda i: (-a_[i], i))
        n = len(order)
        top, bot, mid = order[:3], order[n - 3:], order[3:n - 3]
        mean = lambda ix: sum(rel[i] for i in ix) / len(ix) if ix else None   # noqa: E731
        out.append(dict(year=t, win=d["win"], top=[d["sectors"][i] for i in top], bot=[d["sectors"][i] for i in bot],
                        top_rel=mean(top), mid_rel=mean(mid), bot_rel=mean(bot), ties=len(set(a_)) < len(a_)))
    return out


def audit_viz_tests(book, Vt, up, MB):
    C = _C(book)
    src = "data/infer/site.json viz.tests"
    if not Vt:
        book.failed(CAT, "viz.tests 存在", None, "應該要有", subject="V6 scatter", tab=TAB, source=src)
        return
    # V6 散布圖
    from . import infer as IF                  # 只用常數 VIZ_SCATTER_GROUP
    sc = Vt.get("scatter") or {}
    C("散布圖用的組＝規格指定的 leg_es（程式常數）", [sc.get("group"), IF.VIZ_SCATTER_GROUP], ["leg_es", "leg_es"], subject="V6 scatter", source=src)
    C("leg_es 在登記的檢定 A 組別清單裡", any(g["id"] == "leg_es" for g in IT.A_GROUPS), True, subject="V6 scatter")
    g = next(x for x in IT.A_GROUPS if x["id"] == sc.get("group", "leg_es"))
    obs = obs_of(up, g)
    D = gdata(g, obs, up["px"].get(g["px"]))
    MY = dict(scatter=dict(group=g["id"], dates=D["dates"], dpos=D["x"], ret=D["r"]), b_cases=dict(cases=[]))
    C("期數與日期（自己從 CFTC 原始 zip 重建）", [len(sc.get("dates") or []), (sc.get("dates") or [None])[0], (sc.get("dates") or [None])[-1]],
      [len(D["dates"]), D["dates"][0], D["dates"][-1]], subject="V6 scatter", source=src)
    C("每期日期逐筆", sc.get("dates"), D["dates"], subject="V6 scatter", source=src)
    C("每期 Δpos 逐筆（浮點值完全相同）", json.dumps(sc.get("dpos")), json.dumps(D["x"]), subject="V6 scatter", source=src)
    C("每期報酬逐筆（浮點值完全相同）", json.dumps(sc.get("ret")), json.dumps(D["r"]), subject="V6 scatter", source=src)
    for k, key in ((-1, "k_m1"), (1, "k_p1")):
        ts = pairs(D, k)
        xs, ys = ([D["r"][t - 1] for t in ts], [D["x"][t] for t in ts]) if k == -1 else ([D["x"][t] for t in ts], [D["r"][t + 1] for t in ts])
        n = len(xs)
        mx, my = sum(xs) / n, sum(ys) / n
        sxx = sum((a - mx) ** 2 for a in xs)
        sl = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / sxx
        r = pearson(xs, ys)
        y = sc.get(key) or {}
        MY["scatter"][key] = dict(n=n, r=r, r2=r * r, slope=sl, intercept=my - sl * mx, first=D["dates"][ts[0]], last=D["dates"][ts[-1]])
        sub = f"V6 scatter｜k＝{k:+d}"
        C("n、起訖日", [y.get("n"), y.get("first"), y.get("last")], [n, D["dates"][ts[0]], D["dates"][ts[-1]]], subject=sub, source=src)
        C("r", y.get("r"), r, "corr", subject=sub, source=src)
        C("r²", y.get("r2"), r * r, "corr", subject=sub, source=src)
        C("最小平方斜率", y.get("slope"), sl, "corr", subject=sub, source=src)
        C("最小平方截距", y.get("intercept"), my - sl * mx, "corr", subject=sub, source=src)
        H = next(c for c in MB["A_cells"] if c["id"] == g["id"])["hyp"]["H1" if k == -1 else "H2"]
        C("r、n 和 tests.json 的檢定 A 同一格相同" + ("（H1）" if k == -1 else "（H2）"), [y.get("n")], [H["n"]], subject=sub, source=src)
        C("r 和 tests.json 相同", y.get("r"), H["r"], "corr", subject=sub, source=src)
    best = max((c for c in MB["A_cells"]), key=lambda c: abs(c["hyp"]["H1"]["r"] or 0))
    book.passed(CAT, "散布圖不是挑相關最大的組（只列出）", f"畫的是 {sc.get('group')}", f"H1 |r| 最大的是 {best['id']}（{best['hyp']['H1']['r']:.3f}）", subject="V6 scatter", tab=TAB, tol="只列出")
    # V7 分組
    bg = Vt.get("b_groups") or {}
    rows, det = rows_b(MB["fy"], sorted(MB["fy"]), MB["px"], "ew", "m12", IT.SECTOR_PX, None)
    mine = my_groups(rows, det)
    C("年數", [bg.get("n"), len(bg.get("years") or [])], [len(mine), len(mine)], subject="V7 b_groups", source=src)
    for y, w in zip(bg.get("years") or [], mine):
        sub = f"V7 b_groups｜{w['year']}"
        C("年、窗口、前三、後三、同值", [y.get("year"), y.get("win"), y.get("top"), y.get("bot"), y.get("ties")], [w["year"], w["win"], w["top"], w["bot"], w["ties"]], subject=sub, source=src)
        C("前三／中二／後三的平均相對報酬", [y.get("top_rel"), y.get("mid_rel"), y.get("bot_rel")], [w["top_rel"], w["mid_rel"], w["bot_rel"]], subject=sub, source=src,
          note="浮點值完全相同")
        C("可得性：窗口起點＝隔年 3 月第一個交易日、晚於年底＋45 天", w["win"][0] >= f"{w['year'] + 1}-03-01" and w["win"][0] <= f"{w['year'] + 1}-03-08"
          and w["win"][0] > (dt.date(w["year"], 12, 31) + dt.timedelta(days=45)).isoformat(), True, subject=sub, period=w["win"][0])
    avg = lambda k: sum(w[k] for w in mine) / len(mine) if mine else None   # noqa: E731
    MY["b_groups"] = dict(years=mine, n=len(mine), top=avg("top_rel"), mid=avg("mid_rel"), bot=avg("bot_rel"),
                          top_gt_bot=sum(1 for w in mine if w["top_rel"] > w["bot_rel"]))
    C("整體平均（前三、中二、後三）", [bg.get("top"), bg.get("mid"), bg.get("bot")], [avg("top_rel"), avg("mid_rel"), avg("bot_rel")], subject="V7 b_groups", source=src)
    C("前三 > 後三的年數", bg.get("top_gt_bot"), sum(1 for w in mine if w["top_rel"] > w["bot_rel"]), subject="V7 b_groups", source=src)
    rs, ds_ = rows_b(MB["fy"], sorted(MB["fy"]), MB["px"], "ew", "m12", IT.SECTOR_PX, None, shift=1)
    ms = my_groups(rs, ds_)
    sh = sum(w["top_rel"] for w in ms) / len(ms) if ms else None
    differ = sh is None or bg.get("top") is None or abs(sh - bg["top"]) > 1e-6
    (book.passed if differ else book.failed)(CAT, "「提前一年」重算（窗口從 t 年 3 月起）前三平均和頁面不同＝窗口位置真的被用到", AI.fm(bg.get("top"), 4), AI.fm(sh, 4),
                                              subject="V7 b_groups", tab=TAB, tol="要不同")
    # V8 案例
    xpx = dict(MB["px"], **{v: up["px"][v] for v in IT.SECTOR_PX_EXTRA.values() if v in up["px"]})
    smap = dict(IT.SECTOR_PX, **{k: v for k, v in IT.SECTOR_PX_EXTRA.items() if v in xpx})
    req = set(IT.SECTOR_PX.values()) | {"^GSPC"}
    fy, prof = MB["fy"], up["prof"] or {}
    want = {}
    for cid, t, secs in (("c2020", 2020, ["非必需消費", "必需消費", "醫療"]), ("c2023", 2023, ["科技"])):
        for s in secs:
            best_ = None
            for k in sorted(fy):
                a = ((fy[k].get(t) or {}).get("sectors", {}).get(s) or {}).get("active") if fy[k].get(t) else None
                if a is not None and (best_ is None or a > best_[1]):
                    best_ = (k, a)
            if best_:
                want.setdefault(cid, []).append(dict(sector=s, inst=best_[0], y0=t - 1, y1=t))
    for a_pct, b_pct in ((23, 7), (27, 7), (17, 35)):
        hits = []
        for ins in prof.get("institutions", []):
            q4 = {y["year"]: y for y in ins.get("years", []) if not y.get("not_q4")}
            for s in sorted({s for y in q4.values() for s in (y.get("sectors") or {}) if s != "未分類"}):
                for ya in sorted(q4):
                    wa = (q4[ya].get("sectors") or {}).get(s)
                    if wa is None or r_(100 * wa, 0) != str(a_pct):
                        continue
                    for yb in sorted(q4):
                        wb = (q4[yb].get("sectors") or {}).get(s)
                        if yb > ya and wb is not None and r_(100 * wb, 0) == str(b_pct):
                            hits.append((yb - ya, -abs(wb - wa), ya, ins["key"], s, yb))
        if hits:
            hits.sort(key=lambda h: (h[0], h[1], h[2], h[3], h[4]))
            _, _, ya, k, s, yb = hits[0]
            want.setdefault("c_weight", []).append(dict(sector=s, inst=k, y0=ya, y1=yb))
    spx = xpx["^GSPC"]
    six = {d: k for k, d in enumerate(spx.dates)}
    pc = {c["id"]: c for c in (Vt.get("b_cases") or {}).get("cases") or []}
    for cid, items in want.items():
        lines_mine = []
        for it in items:
            sym = smap.get(it["sector"])
            W = windows(xpx, it["y1"], req).get("m12")
            if not sym or not W or sym not in W[2]:
                continue
            w0, w1 = W[0], W[1]
            rel = W[2][sym] - W[2]["^GSPC"]
            P = xpx[sym]
            pix = {d: k for k, d in enumerate(P.dates)}
            a0 = f"{it['y0']}-12-31"
            dates = [d for d in P.dates if a0 <= d <= w1 and d in six]
            keep = set(dates[::5]) | {w0, w1, dates[0] if dates else w0}
            i0, j0 = pix[w0], six[w0]
            pts = [[d, 100.0 * (P.c[pix[d]] / P.c[i0] - 1) - 100.0 * (spx.c[six[d]] / spx.c[j0] - 1)] for d in dates
                   if d in keep and P.ok(pix[d]) and spx.ok(six[d])]
            lines_mine.append(dict(it, px=sym, win=[w0, w1], rel=rel, pts=pts, add=[a0, f"{it['y1']}-12-31"]))
        MY["b_cases"]["cases"].append(dict(id=cid, lines=[dict(sector=b["sector"], px=b["px"], inst=b["inst"], add=b["add"], win=b["win"], rel=b["rel"], pts=b["pts"])
                                                          for b in lines_mine]))
        lp = (pc.get(cid) or {}).get("lines") or []
        C("條數", len(lp), len(lines_mine), subject=f"V8 b_cases｜{cid}", source=src)
        for a, b in zip(lp, lines_mine):
            sub = f"V8 b_cases｜{cid}｜{b['sector']}"
            C("產業、代碼、機構、加碼年、窗口", [a.get("sector"), a.get("px"), a.get("inst"), a.get("add"), a.get("win")], [b["sector"], b["px"], b["inst"], b["add"], b["win"]],
              subject=sub, source=src)
            C("可得性：窗口起點＝加碼那年隔年 3 月第一個交易日", b["win"][0] >= f"{b['y1'] + 1}-03-01" and b["win"][0] <= f"{b['y1'] + 1}-03-08", True, subject=sub, period=b["win"][0])
            C("點數與日期", [len(a.get("pts") or []), [p[0] for p in a.get("pts") or []]], [len(b["pts"]), [p[0] for p in b["pts"]]], subject=sub, source=src)
            for p, q in zip(a.get("pts") or [], b["pts"]):
                C(f"{q[0]} 累積相對報酬", p[1], q[1], "corr", subject=sub, source=src)
            st = next((q[1] for q in b["pts"] if q[0] == b["win"][0]), None)
            C("窗口起點的值＝0", st, 0.0, "corr", subject=sub)
            C("窗口終點的值＝案例 rel", (a.get("pts") or [[None, None]])[-1][1], b["rel"], "corr", subject=sub, source=src)
            C("rel 欄＝自己算的相對報酬", a.get("rel"), b["rel"], "corr", subject=sub, source=src)
    return MY
