"""央行政策與資金流向（2026-11-12）：從 BIS 月底政策利率找出聯準會／歐洲央行／中國人民銀行每一次升降息，
做時點正確的事件研究：公布那個月之後 1／3／6／12 個月，美元、當地貨幣、當地股市、美國 10 年殖利率、黃金、亞洲股市
（與聯準會的美國 TIC 外國持有美債）怎麼走，減掉「平常任一個月」的同期中位數，並和隨機月份比。

最重要的規則（網頁常駐）：這是政策「之後發生了什麼」，不是政策「造成了什麼」。央行常常是在市場已經出事之後才動
（例如危機中降息），所以「降息後股市跌」不代表降息造成下跌。每張表另放「公布前 3 個月」一欄，讓人看見政策是在什麼情況下做的。

時點與口徑：
- 政策利率＝BIS WS_CBPOL 月底值（data/raw/annual.json 的 policy）。事件＝月底值和上個月底不同的那個月（只能精確到月）。
  同一個月內多次變動合併成一筆；月底最後一兩天決定、隔天才生效的，會落到下一個月（例 2019-07-31 降息在序列裡是 2019-08）。
  沒有每次決策確切日期的可靠來源（不連網、事件庫只有 9 個央行事件），所以全部用月資料，不用日線。
- 「循環第一次」＝前一次變動方向相反，或和前一次變動相隔 ≥ 12 個月；序列裡第一次變動（看不到前一次）標「不明」，不進第一次／其他分組。
- 報酬窗（月底 → 月底）：公布前 3 個月＝t−4 → t−1、公布當月＝t−1 → t（含公布前的日子）、之後 h 個月＝t → t+h（t＝變動月月底，此時決策一定已公布）。
  日資料（美元指數、S&P 500、DAX、10 年殖利率、黃金、恆生、台股）取每月最後一個收盤；歐元與人民幣只有月均匯率（央行月資料），
  月均價的起點包含月內公布前的日子，結果較平滑、時點較模糊；上證是月底收盤。價格是簡單報酬 %，殖利率是 bp。
- 超額＝報酬減掉「平常」：同一資產、同一報酬窗、該央行樣本期間內任一個月的中位數（用全期，事後口徑）。
- 隨機對照（事前定好：種子 SEED、B 次）：把同一組事件月份整組平移 k 個月（環狀，12 ≤ k ≤ L−12），保留事件彼此的間隔（升息常連著好幾個月），
  算同一個中位數超額，得到 90% 範圍與雙尾 p。超出範圍的格子標「超出隨機範圍」；同時寫明一共比了幾格、純運氣預期會有幾格超出。
- 時點檢查（--selftest、--leakcheck）：把變動月之後的資料全部換成垃圾，那個月以前的變動清單、循環旗標、公布前／公布當月的報酬一位元都不變。

產出：data/policyflow/site.json（網頁延後載入鍵 policyflow）。
python3 -m gfd.policyflow --md            印出 Markdown（給研究團隊）
python3 -m gfd.policyflow --selftest      封閉自我測試（合成資料，不讀現行設定、不寫正式 data/）
python3 -m gfd.policyflow --leakcheck     真實資料的偷看檢查
python3 -m gfd.policyflow --check fed 2015-12   抽查一次變動：利率、旗標與各資產月底值、3 個月報酬（手算對照）
"""
import argparse
import bisect
import json
import math
import pathlib
import sys
import zlib

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "policyflow"
SEED = 20261112           # 隨機對照的種子（事前定好，不再調）
B = 2000                  # 隨機對照次數
MIN_SHIFT = 12            # 平移至少 12 個月（避免和真的事件重疊）
SMALL_N, SMALL_CYC = 8, 4  # 次數 < 8 或循環數 < 4 → 標「樣本少」
EPS = 0.005               # 政策利率變動門檻（百分點）：小於這個當成沒變（浮點雜訊）
CYCLE_GAP = 12            # 和前一次相隔 ≥ 12 個月也算循環第一次
WINDOWS = [("pre3", -4, -1, "公布前 3 個月"), ("m0", -1, 0, "公布當月"), ("h1", 0, 1, "之後 1 個月"),
           ("h3", 0, 3, "之後 3 個月"), ("h6", 0, 6, "之後 6 個月"), ("h12", 0, 12, "之後 12 個月")]
WIN_LABEL = {w[0]: w[3] for w in WINDOWS}
AFTER = ("h1", "h3", "h6", "h12")
GROUPS = [("up", "升息（全部）"), ("down", "降息（全部）"), ("up_first", "循環第一次升息"), ("up_other", "其他升息"),
          ("down_first", "循環第一次降息"), ("down_other", "其他降息")]
GROUP_LABEL = dict(GROUPS)
DISCLAIMER = ("這是政策之後發生了什麼，不是政策造成了什麼：央行常常是在市場已經出事之後才動（例如危機中降息），"
              "所以「降息後股市跌」不代表降息造成下跌。")

SPX = dict(id="spx", name="S&P 500", kind="d", src="^GSPC", unit="%")
COMMON = [dict(id="dxy", name="美元指數", kind="d", src="DX-Y.NYB", unit="%"),
          dict(id="us10y", name="美國 10 年殖利率", kind="d", src="^TNX", unit="bp"),
          dict(id="gold", name="黃金", kind="d", src="GC=F", unit="%"),
          dict(id="hsi", name="恆生指數（亞洲參考）", kind="d", src="^HSI", unit="%"),
          dict(id="twii", name="台股加權（亞洲參考）", kind="d", src="^TWII", unit="%")]
TIC = [("grand total", "外國合計"), ("japan", "日本"), ("china", "中國大陸"), ("united kingdom", "英國")]
BANKS = [
    dict(id="fed", area="US", name="聯準會（Fed）", short="聯準會", since="1995-01", until=None,
         local=[dict(SPX, name="S&P 500（當地股市）")], tic=True,
         segment="BIS 月底政策利率（聯邦資金利率目標；2008-12 起是目標區間中點）。"),
    dict(id="ecb", area="XM", name="歐洲央行（ECB）", short="歐洲央行", since="1999-01", until=None,
         local=[dict(id="eur", name="歐元對美元（月均；正＝歐元升值）", kind="m", src="fx_eurusd", unit="%"),
                dict(id="dax", name="德國 DAX（歐元區股市代理）", kind="d", src="^GDAXI", unit="%"), SPX], tic=False,
         segment="BIS 月底政策利率：1999 年起是主要再融資利率，2024-09 起改用存款利率（歐洲央行 2024 年起以存款利率表示政策立場）。"
                 "2024-09 那一筆 −75bp 是口徑切換造成的（那次實際是存款利率降 25bp、主要再融資利率降 60bp）：方向正確，幅度不可靠。"),
    dict(id="pboc", area="CN", name="中國人民銀行", short="人行", since="1996-01", until="2019-07",
         local=[dict(id="cny", name="人民幣對美元（月均；正＝人民幣升值）", kind="m", src="fx_usdcny", unit="%", invert=True),
                dict(id="sse", name="上證指數（當地股市）", kind="m", src="eq_sse", unit="%"), SPX], tic=False,
         segment="只用 1996-01～2019-07：這段是一年期貸款基準利率，由人行直接決定。2019-08 起 BIS 序列換成一年期 LPR"
                 "（由報價行報價、人行透過中期借貸便利與 7 天逆回購引導；2019-08 那一筆 −10bp 只是 4.35% 基準利率換成 4.25% LPR），口徑不同，不用。"
                 "人行更常用的存款準備率（RRR）不在這個序列裡，所以人行的寬鬆／緊縮只看到一部分。"),
]
# 事件研究的央行事件（cat=cb）要列「同一家央行的變動」：日銀、英格蘭銀行只做變動清單（不做事件研究）
EXTRA_BANKS = [dict(id="boj", area="JP", name="日本央行", short="日銀", since="1995-01", until=None,
                    segment="BIS 月底政策利率（無擔保隔夜拆款利率目標；2016-09 起是政策利率餘額 −0.1%）。"),
               dict(id="boe", area="GB", name="英格蘭銀行", short="英格蘭銀行", since="1995-01", until=None, segment="BIS 月底政策利率（Bank Rate）。")]
KNOWN_NOTES = {("XM", "2024-09"): "口徑切換（主要再融資利率 → 存款利率）：方向正確，幅度不可靠",
               ("US", "2019-08"): "2019-07-31 決議、隔天生效，所以落在 8 月"}
# 央行事件 → 哪一家央行（依名稱關鍵字）
CB_KEYS = [("fed", ("聯準會", "鮑爾", "柏南奇", "Fed")), ("ecb", ("德拉吉", "歐洲央行", "拉加德")),
           ("boj", ("日銀", "日本央行")), ("pboc", ("人行", "人民銀行")), ("boe", ("英格蘭銀行",))]


def r(v, nd=2):
    if v is None:
        return None
    v = float(v)
    return round(v, nd) if math.isfinite(v) else None


def month_add(m, k):
    y, mo = int(m[:4]), int(m[5:7]) + k
    while mo <= 0:
        y, mo = y - 1, mo + 12
    while mo > 12:
        y, mo = y + 1, mo - 12
    return f"{y:04d}-{mo:02d}"


# ───────────────────────── 原料 ─────────────────────────

def month_end(dates, closes, months):
    """每個月最後一個有效收盤（必須落在那個月裡）；沒有 → NaN。"""
    out = np.full(len(months), np.nan)
    for i, m in enumerate(months):
        j = bisect.bisect_right(dates, m + "-32") - 1
        while j >= 0 and dates[j][:7] == m and not math.isfinite(closes[j]):
            j -= 1
        if j >= 0 and dates[j][:7] == m:
            out[i] = closes[j]
    return out


def monthly_from_dict(d, months):
    return np.array([float(d[m]) if d.get(m) is not None else np.nan for m in months], dtype=float)


def asset_values(spec, months, recs, marr, mpos):
    """資產的月值陣列（對齊 months）。recs：日資料（casestudy._rec 的格式，已修壞值）；marr／mpos：月資料陣列與它的月份位置。"""
    if spec["kind"] == "d":
        rec = recs.get(spec["src"])
        return month_end(rec["dates"], rec["c"], months) if rec else None
    a = marr.get(spec["src"])
    if a is None:
        return None
    return np.array([a[mpos[m]] if m in mpos else np.nan for m in months], dtype=float)


def change(v, i, j, unit, invert=False):
    if i < 0 or j < 0 or i >= len(v) or j >= len(v):
        return np.nan
    a, b = v[i], v[j]
    if not (math.isfinite(a) and math.isfinite(b)):
        return np.nan
    if unit == "bp":
        return (b - a) * 100
    if a <= 0 or b <= 0:
        return np.nan
    return 100 * (a / b - 1) if invert else 100 * (b / a - 1)


def change_matrix(v, unit, invert=False):
    """{窗: 長度 M 的陣列}：C[t]＝事件月 t 的那個窗的變動。"""
    M = len(v)
    return {w: np.array([change(v, t + a, t + b, unit, invert) for t in range(M)]) for w, a, b, _ in WINDOWS}


# ───────────────────────── 政策變動清單 ─────────────────────────

def rate_changes(rates, months, since, until=None):
    """rates：{"YYYY-MM": 值}。回傳變動清單（依時間），每筆只用到那個月（含）以前的利率與更早的變動。
    序列有缺月 → 缺口後第一筆不和缺口前比，循環旗標記「不明」。"""
    ms = [m for m in months if m >= since and (until is None or m <= until)]
    out, prev_m, prev_v = [], None, None
    last = None             # 前一次變動（同一段連續資料裡）
    cycle = 0
    for m in ms:
        v = rates.get(m)
        if v is None or not math.isfinite(float(v)):
            prev_m = prev_v = None
            last = None
            continue
        v = float(v)
        if prev_m is not None and month_add(prev_m, 1) == m and abs(v - prev_v) >= EPS:
            d = v - prev_v
            dr = "up" if d > 0 else "down"
            if last is None:
                first = None
            else:
                gap = (int(m[:4]) - int(last["m"][:4])) * 12 + int(m[5:7]) - int(last["m"][5:7])
                first = bool(last["dir"] != dr or gap >= CYCLE_GAP)
            if first is not False:
                cycle += 1
            ev = dict(m=m, bp=r(d * 100, 1), level=r(v, 3), prev=r(prev_v, 3), dir=dr, first=first, cycle=cycle)
            out.append(ev)
            last = ev
        prev_m, prev_v = m, v
    return out


def group_of(ev):
    gs = [ev["dir"]]
    if ev["first"] is True:
        gs.append(ev["dir"] + "_first")
    elif ev["first"] is False:
        gs.append(ev["dir"] + "_other")
    return gs


# ───────────────────────── 統計 ─────────────────────────

def _seed(*key):
    return SEED + zlib.crc32("|".join(key).encode("utf-8"))


def cell_stats(X, C, idx, lo, hi, key, cyc):
    """一組事件（月份位置 idx）在一個資產、一個窗的統計：次數、循環數、中位數（原始與超額）、同方向比例、隨機對照。"""
    idx = np.asarray(idx, dtype=int)
    if not len(idx):
        return None
    xv = X[idx]
    ok = np.isfinite(xv)
    n = int(ok.sum())
    if n == 0:
        return None
    med = float(np.median(xv[ok]))
    raw = float(np.median(C[idx][ok]))
    sgn = np.sign(med)
    same = int(np.sum(np.sign(xv[ok]) == sgn)) if sgn != 0 else 0
    out = dict(n=n, cyc=len({cyc[i] for i, o in zip(range(len(idx)), ok) if o}), raw=r(raw), ex=r(med), same=same)
    L = hi - lo + 1
    if n >= 3 and L > 2 * MIN_SHIFT + 1:
        rng = np.random.default_rng(_seed(*key))
        k = rng.integers(MIN_SHIFT, L - MIN_SHIFT + 1, size=B)
        sh = lo + (idx[None, :] - lo + k[:, None]) % L
        nv = X[sh]
        cnt = np.isfinite(nv).sum(axis=1)
        nv = np.where(np.isfinite(nv), nv, np.nan)
        with np.errstate(all="ignore"):
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                nm = np.nanmedian(nv, axis=1)
        nm = nm[(cnt >= max(2, n // 2)) & np.isfinite(nm)]
        if len(nm) >= 100:
            lo5, hi95 = np.percentile(nm, [5, 95])
            p = min(1.0, 2 * min(np.mean(nm <= med), np.mean(nm >= med)))
            out.update(lo=r(lo5), hi=r(hi95), p=r(p, 3), out=bool(med < lo5 or med > hi95))
    out["small"] = bool(n < SMALL_N or out["cyc"] < SMALL_CYC)
    return out


def bank_study(bank, months, rates, assets, recs, marr, mpos, tic=None):
    """一家央行的事件研究。assets：資產規格清單；回傳網頁／Markdown 用的 dict。"""
    M = len(months)
    pos = {m: i for i, m in enumerate(months)}
    evs = rate_changes(rates, months, bank["since"], bank.get("until"))
    for e in evs:
        note = KNOWN_NOTES.get((bank["area"], e["m"]))
        if note:
            e["note"] = note
    lo = pos.get(bank["since"], 0)
    hi = M - 1
    cols = []
    for a in assets:
        v = asset_values(a, months, recs, marr, mpos) if a.get("kind") != "tic" else monthly_from_dict(tic.get(a["src"]) or {}, months)
        if v is None or not np.isfinite(v).any():
            continue
        C = change_matrix(v, a["unit"], a.get("invert", False))
        base, X = {}, {}
        for w, *_ in WINDOWS:
            seg = C[w][lo:hi + 1]
            seg = seg[np.isfinite(seg)]
            base[w] = float(np.median(seg)) if len(seg) else np.nan
            X[w] = C[w] - base[w]
        cols.append(dict(spec=a, v=v, C=C, X=X, base=base))
    groups = {}
    for gid, glabel in GROUPS:
        ge = [e for e in evs if gid in group_of(e)]
        idx = [pos[e["m"]] for e in ge]
        cyc = [e["cycle"] for e in ge]
        cells = {}
        for c in cols:
            a = c["spec"]
            cells[a["id"]] = {w: cell_stats(c["X"][w], c["C"][w], idx, lo, hi, (bank["id"], gid, a["id"], w), cyc) for w, *_ in WINDOWS}
        groups[gid] = dict(label=glabel, n=len(ge), cyc=len(set(cyc)), cells=cells)
    for e in evs:
        t = pos[e["m"]]
        e["r"] = {c["spec"]["id"]: {w: [r(c["C"][w][t]), r(c["X"][w][t])] for w, *_ in WINDOWS} for c in cols}
    return dict(id=bank["id"], name=bank["name"], short=bank["short"], area=bank["area"], since=bank["since"],
                until=bank.get("until") or months[-1], segment=bank["segment"],
                assets=[dict(id=c["spec"]["id"], name=c["spec"]["name"], unit=c["spec"]["unit"], tic=c["spec"].get("kind") == "tic",
                             base={w: r(c["base"][w]) for w, *_ in WINDOWS}) for c in cols],
                counts=dict(n=len(evs), up=sum(e["dir"] == "up" for e in evs), down=sum(e["dir"] == "down" for e in evs),
                            up_first=sum(e["dir"] == "up" and e["first"] is True for e in evs),
                            down_first=sum(e["dir"] == "down" and e["first"] is True for e in evs),
                            unknown=sum(e["first"] is None for e in evs)),
                groups=groups, events=evs)


def bank_assets(bank):
    """當地貨幣、當地股市在前，接著美元指數、S&P 500（聯準會的當地股市就是它）、10 年殖利率、黃金、亞洲參考；聯準會另加 TIC。"""
    loc = [a for a in bank["local"] if a["id"] != "spx"]
    spx = next(a for a in bank["local"] if a["id"] == "spx")
    out = (loc + [COMMON[0], spx] + COMMON[1:]) if loc else ([spx] + COMMON)
    if bank.get("tic"):
        out += [dict(id="tic_" + k.replace(" ", "_"), name=f"TIC：{n}持有美國公債", kind="tic", src=k, unit="%") for k, n in TIC]
    return out


# ───────────────────────── 事實與假說 ─────────────────────────

def _fmt(v, unit):
    if v is None:
        return "—"
    return f"{v:+.0f}bp" if unit == "bp" else f"{v:+.1f}%"


def tests_count(banks):
    n = n_out = 0
    for b in banks:
        for g in b["groups"].values():
            for cells in g["cells"].values():
                for c in cells.values():
                    if c and c.get("lo") is not None:
                        n += 1
                        n_out += bool(c.get("out"))
    return dict(n=n, out=n_out, expect=round(n * 0.10, 1))


def facts_of(b):
    """只放量到的事實（數字），不寫推論。"""
    cn = b["counts"]
    F = [f"{b['since']}～{b['until']} {b['short']}政策利率變動 {cn['n']} 次（月資料，同一個月多次合併）：升息 {cn['up']} 次（循環第一次 {cn['up_first']} 次）、"
         f"降息 {cn['down']} 次（循環第一次 {cn['down_first']} 次）" + (f"；{cn['unknown']} 次看不到前一次變動，循環旗標不明。" if cn["unknown"] else "。")]
    stock = next((a for a in b["assets"] if a["id"] in ("spx", "dax", "sse") and a["id"] == {"fed": "spx", "ecb": "dax", "pboc": "sse"}[b["id"]]), None)
    if stock:
        for gid in ("up", "down"):
            c = b["groups"][gid]["cells"].get(stock["id"], {}).get("pre3")
            if c:
                F.append(f"{GROUP_LABEL[gid][:2]}公布前 3 個月，{stock['name']}中位數比平常 {_fmt(c['ex'], '%')}（{c['same']}/{c['n']} 次同方向）"
                         + ("，超出隨機月份的 90% 範圍" if c.get("out") else "，在隨機月份的 90% 範圍內") + "。")
    outs = []
    for gid in ("up", "down", "up_first", "down_first"):
        g = b["groups"][gid]
        for a in b["assets"]:
            for w in AFTER:
                c = g["cells"].get(a["id"], {}).get(w)
                if c and c.get("out"):
                    outs.append((c["p"], gid, a, w, c))
    outs.sort(key=lambda x: (x[0], x[1], x[2]["id"], x[3]))
    for p, gid, a, w, c in outs[:4]:
        F.append(f"{GROUP_LABEL[gid]}{WIN_LABEL[w]}，{a['name']}中位數比平常 {_fmt(c['ex'], a['unit'])}（{c['same']}/{c['n']} 次同方向、"
                 f"{c['cyc']} 個循環）；隨機月份 90% 範圍 {_fmt(c['lo'], a['unit'])}～{_fmt(c['hi'], a['unit'])}" + ("；樣本少" if c["small"] else "") + "。")
    if not outs:
        F.append("之後 1～12 個月沒有任何一格超出隨機月份的 90% 範圍。")
    return F


def hypotheses_of(b):
    """依規則產生、給團隊驗證的假說：超出隨機範圍的格子（之後 3～12 個月），每家最多 3 條。"""
    H = []
    cand = []
    for gid in ("up", "down", "up_first", "down_first", "up_other", "down_other"):
        for a in b["assets"]:
            for w in ("h3", "h6", "h12"):
                c = b["groups"][gid]["cells"].get(a["id"], {}).get(w)
                if c and c.get("out"):
                    cand.append((c["p"], gid, a, w, c))
    cand.sort(key=lambda x: (x[0], x[1], x[2]["id"], x[3]))
    seen = set()
    for p, gid, a, w, c in cand:
        if (a["id"], gid[:2]) in seen:
            continue
        seen.add((a["id"], gid[:2]))
        pre = b["groups"][gid]["cells"].get(a["id"], {}).get("pre3")
        H.append(dict(text=f"{b['short']}{GROUP_LABEL[gid]}之後，{a["name"]}{WIN_LABEL[w][2:].strip()}傾向{'高於' if c['ex'] > 0 else '低於'}平常"
                           f"（中位數 {_fmt(c['ex'], a['unit'])}，{c['same']}/{c['n']} 次同方向）。"
                           + (f"注意公布前 3 個月它已經 {_fmt(pre['ex'], a['unit'])}，可能是延續而不是政策的效果。" if pre and pre.get("ex") is not None and pre["ex"] * c["ex"] > 0 else ""),
                      small=bool(c["small"]),
                      check="拿掉危機中的緊急降息（2001、2008、2020）重算；換別家央行（日銀、英格蘭銀行）看同方向是否還在、之後新的變動再對一次；"
                            "改看決策確切日期的日線。"))
        if len(H) >= 3:
            break
    return H


# ───────────────────────── 央行事件（事件研究分頁 cat=cb）───────────────────────

def bank_of_event(ev):
    for bid, keys in CB_KEYS:
        if any(k in (ev.get("name") or "") for k in keys):
            return bid
    return None


def cb_context(ev, changes, rates, bank, k=3):
    em = ev["date"][:7]
    before = [c for c in changes if c["m"] < em][-k:]
    same = [c for c in changes if c["m"] == em]
    after = [c for c in changes if c["m"] > em][:k]

    def lite(c):
        gap = (int(c["m"][:4]) - int(em[:4])) * 12 + int(c["m"][5:7]) - int(em[5:7])
        return dict(m=c["m"], bp=c["bp"], level=c["level"], dir=c["dir"], first=c["first"], gap=gap, note=c.get("note"))
    lvl = rates.get(month_add(em, -1))
    return dict(bank=bank["id"], bank_name=bank["name"], month=em, level_before=r(lvl, 3) if lvl is not None else None,
                before=[lite(c) for c in before], same=[lite(c) for c in same], after=[lite(c) for c in after],
                until=bank.get("until"), segment=bank["segment"])


# ───────────────────────── 組裝 ─────────────────────────

NOTES = [
    "政策利率＝國際清算銀行（BIS）各央行月底政策利率。事件＝月底值和上個月底不同的月份，所以只能精確到月；同一個月內多次變動合併成一筆"
    "（例 2020-03 聯準會兩次緊急降息合計 −150bp）；月底最後一兩天決定、隔天才生效的會落到下一個月（例 2019-07-31 降息在這裡是 2019-08）。",
    "沒有每次決策確切日期的可靠來源，所以全部用月資料（不是日線）；報酬從變動月月底起算（那時決策一定已經公布），所以公布當天到月底的反應不在「之後」裡，另放在「公布當月」。",
    "「循環第一次」＝和前一次變動方向相反，或相隔 12 個月以上；序列裡第一次變動看不到前一次，標「不明」，不進第一次／其他分組。",
    "超額＝報酬減掉同一資產、同樣長度、該央行樣本期間內任一個月的中位數。同方向比例＝有幾次的超額和中位數同一個方向。",
    f"隨機對照：把同一組事件的月份整組往後平移 {MIN_SHIFT} 個月以上（繞回頭，保留事件彼此的間隔），重算 {B} 次，種子 {SEED}（事前定好）。"
    "超出這 2000 次的 90% 範圍才標「超出隨機範圍」；純運氣每 10 格會有 1 格超出，所以要看下面寫的總格數。",
    "同一個循環裡連續的升息（或降息）不是獨立的樣本：每格都寫了「幾個循環」，循環數少於 4 或次數少於 8 標「樣本少」。",
    "歐元、人民幣只有央行月均匯率，起點含月內公布前的日子，時點較模糊；德國 DAX 當歐元區股市的代理；資料庫沒有新興市場指數（如 MSCI EM），以恆生、台股加權當亞洲參考。",
    "美國 TIC＝外國持有美國公債的月底持有量，變化含價格變動，不等於淨買賣；只放聯準會。",
]


def build_site(ctx):
    months, recs, marr, mpos, policy, tic = ctx["months"], ctx["recs"], ctx["marr"], ctx["mpos"], ctx["policy"], ctx["tic"]
    banks = []
    for bk in BANKS:
        rates = policy.get(bk["area"]) or {}
        if not rates:
            continue
        b = bank_study(bk, months, rates, bank_assets(bk), recs, marr, mpos, tic=tic)
        b["facts"] = facts_of(b)
        b["hypotheses"] = hypotheses_of(b)
        banks.append(b)
    changes = {b["id"]: b["events"] for b in banks}
    allb = {b["id"]: b for b in BANKS + EXTRA_BANKS}
    for bk in EXTRA_BANKS:
        rates = policy.get(bk["area"]) or {}
        if rates:
            changes[bk["id"]] = rate_changes(rates, months, bk["since"], bk.get("until"))
    cb = {}
    for ev in ctx["events"]:
        if ev.get("cat") != "cb":
            continue
        bid = bank_of_event(ev)
        if bid in changes:
            cb[ev["id"]] = cb_context(ev, changes[bid], policy.get(allb[bid]["area"]) or {}, allb[bid])
    return dict(disclaimer=DISCLAIMER, data_end=months[-1], windows=[dict(id=w, label=l) for w, _, _, l in WINDOWS],
                groups=[dict(id=g, label=l) for g, l in GROUPS], seed=SEED, draws=B, small_n=SMALL_N, small_cyc=SMALL_CYC,
                tests=tests_count(banks), notes=NOTES, banks=banks, cb_events=cb)


def prepare(months, daily, marr, mpos, annual, events, clean=True):
    from . import casestudy as CSY
    syms = {a["src"] for bk in BANKS for a in bank_assets(bk) if a["kind"] == "d"}
    recs = {s: CSY._rec(daily, s, clean=clean) for s in syms if s in daily}
    recs = {k: v for k, v in recs.items() if v}
    return dict(months=list(months), recs=recs, marr=marr, mpos=mpos, policy=(annual or {}).get("policy") or {},
                tic=(annual or {}).get("tic") or {}, events=list(events))


def _complete_months(g):
    return list(g.months[: g.end + 1])


def _dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def build(g, log=print, raw_dir=RAW, out_dir=OUT_DIR, annual=None, events=None):
    """analysis.run 呼叫：寫 data/policyflow/site.json。失敗由呼叫端記警告（SOFT_FAILS），不影響其他產出。"""
    raw_dir, out_dir = pathlib.Path(raw_dir), pathlib.Path(out_dir)
    p = raw_dir / "daily_cascade.json"
    if not p.exists():
        log("[policyflow] 找不到 data/raw/daily_cascade.json，略過央行政策研究")
        return None
    daily = json.loads(p.read_text(encoding="utf-8"))["series"]
    if annual is None:
        ap = raw_dir / "annual.json"
        annual = json.loads(ap.read_text(encoding="utf-8")) if ap.exists() else {}
    if events is None:
        from . import settings as ST
        events = ST.cur().events
    months = _complete_months(g)
    ctx = prepare(months, daily, g.arr, g.pos, annual, events)
    site = build_site(ctx)
    out_dir.mkdir(parents=True, exist_ok=True)
    text = _dump(site)
    dest = out_dir / "site.json"
    if not dest.exists() or dest.read_text(encoding="utf-8") != text:
        tmp = dest.with_name(dest.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(dest)
    T = site["tests"]
    log(f"[policyflow] 央行政策研究：" + "、".join(f"{b['short']} {b['counts']['n']} 次" for b in site["banks"])
        + f"；比了 {T['n']} 格、{T['out']} 格超出隨機範圍（純運氣約 {T['expect']} 格）→ {dest}（{dest.stat().st_size / 1024:.0f} KB）")
    return site


# ───────────────────────── Markdown ─────────────────────────

def _cell_md(c, unit):
    if not c:
        return "—"
    s = f"{_fmt(c['ex'], unit)}（{c['same']}/{c['n']}）"
    if c.get("out"):
        s += "＊"
    if c["small"]:
        s += "†"
    return s


def markdown(site, events_list=False):
    T = site["tests"]
    L = ["# 央行政策與資金流向（Fed／ECB／人行）", "", f"> {site['disclaimer']}", "",
         f"資料到 {site['data_end']}（月資料）。每格＝中位數超額（同方向次數/次數）；＊＝超出隨機月份的 90% 範圍；†＝樣本少（次數 < {site['small_n']} 或循環數 < {site['small_cyc']}）。",
         f"一共比了 {T['n']} 格（3 家央行 × 6 組 × 各資產 × 6 個窗），{T['out']} 格超出隨機範圍；純運氣大約會有 {T['expect']} 格，所以單一格的＊不能當結論。", ""]
    for b in site["banks"]:
        cn = b["counts"]
        L += [f"## {b['name']}（{b['since']}～{b['until']}）", "", f"- 口徑：{b['segment']}",
              f"- 變動 {cn['n']} 次：升息 {cn['up']}（循環第一次 {cn['up_first']}）、降息 {cn['down']}（循環第一次 {cn['down_first']}）"
              + (f"、旗標不明 {cn['unknown']}" if cn["unknown"] else ""), ""]
        head = ["資產"] + [f"升息 {WIN_LABEL[w]}" for w in ("pre3", "h3", "h12")] + [f"降息 {WIN_LABEL[w]}" for w in ("pre3", "h3", "h12")]
        rows = []
        for a in b["assets"]:
            rows.append([a["name"]] + [_cell_md(b["groups"][g]["cells"].get(a["id"], {}).get(w), a["unit"]) for g in ("up", "down") for w in ("pre3", "h3", "h12")])
        L += _md_table(head, rows) + [""]
        L += ["循環第一次（之後 3／12 個月）：", ""]
        head = ["資產"] + [f"{GROUP_LABEL[g]} {WIN_LABEL[w]}" for g in ("up_first", "down_first") for w in ("h3", "h12")]
        rows = [[a["name"]] + [_cell_md(b["groups"][g]["cells"].get(a["id"], {}).get(w), a["unit"]) for g in ("up_first", "down_first") for w in ("h3", "h12")]
                for a in b["assets"] if not a["tic"]]
        L += _md_table(head, rows) + [""]
        firsts = [e for e in b["events"] if e["first"] is True]
        L.append("循環第一次的月份：" + "、".join(f"{e['m']}（{'升' if e['dir'] == 'up' else '降'} {e['bp']:+g}bp）" for e in firsts) + "。")
        L += ["", "**資料顯示**", ""] + [f"- {x}" for x in b["facts"]]
        L += ["", "**可以拿去驗證的假說**", ""]
        L += [f"{i}. {x['text']}{'（樣本少）' if x['small'] else ''} 怎麼驗：{x['check']}" for i, x in enumerate(b["hypotheses"], 1)] or ["（沒有超出隨機範圍的格子，不產生假說）"]
        L.append("")
        if events_list:
            ids = [a["id"] for a in b["assets"] if not a["tic"]]
            names = {a["id"]: a["name"] for a in b["assets"]}
            units = {a["id"]: a["unit"] for a in b["assets"]}
            L += ["逐次清單（之後 3 個月，原始變動）：", ""]
            L += _md_table(["月份", "幅度", "利率", "循環第一次"] + [names[i] for i in ids],
                           [[e["m"], f"{e['bp']:+g}bp", f"{e['level']:g}%", {True: "是", False: "", None: "不明"}[e["first"]]]
                            + [_fmt((e["r"].get(i) or {}).get("h3", [None])[0], units[i]) for i in ids] for e in b["events"]]) + [""]
    L += ["## 方法與限制", ""] + [f"- {x}" for x in site["notes"]]
    return "\n".join(L) + "\n"


def _md_table(head, rows):
    cell = lambda v: str(v).replace("|", "／").replace("\n", " ")  # noqa: E731
    return ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"] + ["| " + " | ".join(cell(c) for c in row) + " |" for row in rows]


# ───────────────────────── CLI：真實資料 ─────────────────────────

def _load_real():
    from . import casestudy as CSY
    g, series, daily, annual, st = CSY.load_inputs(log=lambda *a, **k: None)
    return g, daily, annual, st


def _real_site():
    g, daily, annual, st = _load_real()
    ctx = prepare(_complete_months(g), daily, g.arr, g.pos, annual, st.events)
    return build_site(ctx), ctx


def check(bank_id, month):
    site, ctx = _real_site()
    b = next(x for x in site["banks"] if x["id"] == bank_id)
    e = next((x for x in b["events"] if x["m"] == month), None)
    print(f"{b['name']} {month}：", "沒有變動" if not e else f"{e['bp']:+g}bp → {e['level']}%（前 {e['prev']}%）；循環第一次＝{e['first']}；{e.get('note') or ''}")
    m3 = month_add(month, 3)
    bk = next(x for x in BANKS if x["id"] == bank_id)
    for a in bank_assets(bk):
        if a["kind"] == "tic":
            d = ctx["tic"].get(a["src"]) or {}
            v0, v3 = d.get(month), d.get(m3)
        else:
            v = asset_values(a, ctx["months"], ctx["recs"], ctx["marr"], ctx["mpos"])
            i = ctx["months"].index(month)
            v0 = v[i]
            v3 = v[i + 3] if i + 3 < len(v) else None
        got = (e or {}).get("r", {}).get(a["id"], {}).get("h3")
        print(f"  {a['name']}：{month} 月底 {v0}，{m3} 月底 {v3}；表上 3 個月＝{got}")


def leakcheck():
    """真實資料：每個變動月 t，把 t 之後的利率、日資料、月資料、TIC 換成垃圾，t 以前的變動清單與公布前／公布當月的報酬不變。"""
    g, daily, annual, st = _load_real()
    months = _complete_months(g)
    full = build_site(prepare(months, daily, g.arr, g.pos, annual, st.events))
    bad = 0
    picks = [(b["id"], e["m"]) for b in full["banks"] for e in b["events"]][::7]
    for bid, m in picks:
        site = build_site(prepare(months, *_garble(daily, g.arr, g.pos, annual, m), st.events))
        bad += _compare(full, site, bid, m)
    print(f"偷看檢查：{len(picks)} 個變動月，{'全部一致' if not bad else f'{bad} 處不一致'}")
    return bad == 0


def _garble(daily, marr, mpos, annual, m):
    """m 月之後的資料全部換成垃圾（價格乘上隨月份變的倍數、利率加 7）。"""
    import copy
    D = {}
    for s, rec in daily.items():
        rec2 = dict(rec)
        rec2["closes"] = [(c * (3.7 + (k % 5)) if c is not None and d[:7] > m else c) for k, (d, c) in enumerate(zip(rec["dates"], rec["closes"]))]
        D[s] = rec2
    MA = {}
    for s, a in marr.items():
        a2 = np.array(a, dtype=float).copy()
        for mm, i in mpos.items():
            if mm > m and i < len(a2):
                a2[i] = a2[i] * 5.3 + 11
        MA[s] = a2
    A = copy.deepcopy(annual)
    for area, d in A.get("policy", {}).items():
        for mm in list(d):
            if mm > m:
                d[mm] = d[mm] + 7.0 + (int(mm[5:7]) % 3)
    for key, d in A.get("tic", {}).items():
        for mm in list(d):
            if mm > m:
                d[mm] = d[mm] * 9.1
    return D, MA, mpos, A


def _compare(full, site, bid, m):
    bad = 0
    fb = next(b for b in full["banks"] if b["id"] == bid)
    sb = next(b for b in site["banks"] if b["id"] == bid)
    fe = [e for e in fb["events"] if e["m"] <= m]
    se = [e for e in sb["events"] if e["m"] <= m]
    key = lambda e: (e["m"], e["bp"], e["level"], e["dir"], e["first"], e["cycle"])  # noqa: E731
    if [key(e) for e in fe] != [key(e) for e in se]:
        print(f"  ✗ {bid} {m}：變動清單（到 {m}）不同")
        bad += 1
    for a, b in zip(fe, se):
        for aid, rr in a["r"].items():
            for w in ("pre3", "m0"):
                if rr[w][0] != b["r"][aid][w][0]:
                    print(f"  ✗ {bid} {a['m']} {aid} {w}：{rr[w][0]} ≠ {b['r'][aid][w][0]}")
                    bad += 1
    return bad


# ───────────────────────── selftest（封閉） ─────────────────────────

def selftest():
    fails = []

    def ok(cond, msg):
        print(("  ✓ " if cond else "  ✗ ") + msg)
        if not cond:
            fails.append(msg)

    months = [month_add("1995-01", i) for i in range(240)]          # 1995-01 … 2014-12
    # 1) 變動清單與循環旗標
    rates = {m: 5.0 for m in months}
    path = {"1996-03": 5.25, "1996-04": 5.5, "1997-01": 5.25, "1999-06": 5.0, "2000-09": 5.25}
    level = 5.0
    for m in months:
        level = path.get(m, level)
        rates[m] = level
    evs = rate_changes(rates, months, "1995-01")
    ok([e["m"] for e in evs] == ["1996-03", "1996-04", "1997-01", "1999-06", "2000-09"], "變動清單抓到每一次變動")
    ok([e["first"] for e in evs] == [None, False, True, True, True], "循環第一次：第一筆不明、同方向接續＝否、反向＝是、相隔 ≥12 個月＝是")
    ok(evs[0]["bp"] == 25.0 and evs[2]["dir"] == "down", "幅度（bp）與方向")
    gap = dict(rates)
    gap.pop("1996-12")
    ev2 = rate_changes(gap, months, "1995-01")
    ok([e["first"] for e in ev2][:3] == [None, False, None], "缺月之後第一筆的循環旗標記不明")
    ok([e["m"] for e in rate_changes(rates, months, "1995-01", until="1997-12")] == ["1996-03", "1996-04", "1997-01"], "until 之後的變動不用")
    # 2) 報酬與月底值
    dates, closes = [], []
    for i, m in enumerate(months):
        for d in ("05", "15", "27"):
            dates.append(f"{m}-{d}")
            closes.append(100.0 * (1.01 ** i) * (1 + (0.002 if d == "27" else 0)))
    me = month_end(dates, np.array(closes), months)
    ok(abs(me[0] - 100.2) < 1e-9, "月底值＝那個月最後一個收盤")
    t = months.index("1996-03")
    ok(abs(change(me, t, t + 3, "%") - 100 * (1.01 ** 3 - 1)) < 1e-9, "3 個月報酬＝月底到 3 個月後月底的簡單報酬")
    ok(abs(change(me, t, t + 3, "%", invert=True) - 100 * (1 / 1.01 ** 3 - 1)) < 1e-9, "反向報價（美元/人民幣）轉成當地貨幣升值為正")
    ok(change(np.array([1.0, 1.25]), 0, 1, "bp") == 25.0, "殖利率用 bp")
    # 3) 整套：合成央行＋偷看檢查
    rng = np.random.default_rng(7)
    daily = {s: dict(name=s, dates=dates, closes=list(100 * np.exp(np.cumsum(rng.normal(0.003, 0.03, len(months) * 3)))))
             for s in ["^GSPC", "DX-Y.NYB", "^TNX", "GC=F", "^HSI", "^TWII", "^GDAXI"]}   # 各自獨立的隨機漫步（和事件無關）
    mpos = {m: i for i, m in enumerate(months)}
    marr = {"fx_eurusd": np.linspace(1.0, 1.5, len(months)), "fx_usdcny": np.linspace(8.0, 6.0, len(months)), "eq_sse": np.linspace(1000, 3000, len(months))}
    rng2 = np.random.default_rng(11)
    pol = {}
    for area in ("US", "XM", "CN", "JP", "GB"):
        lv, d = 4.0, {}
        for m in months:
            if rng2.random() < 0.12:
                lv += float(rng2.choice([-0.25, 0.25]))
            d[m] = lv
        pol[area] = d
    tic = {k: {m: 1000.0 + 3 * i for i, m in enumerate(months)} for k, _ in TIC}
    annual = dict(policy=pol, tic=tic)
    events = [dict(id="liftoff_t", date="2004-06-16", cat="cb", name="聯準會測試升息"), dict(id="ecb_t", date="2003-02-10", cat="cb", name="德拉吉測試"),
              dict(id="other", date="2003-01-01", cat="crash", name="無關")]
    site = build_site(prepare(months, daily, marr, mpos, annual, events, clean=False))
    ok([b["id"] for b in site["banks"]] == ["fed", "ecb", "pboc"], "三家央行都有事件研究")
    fed = site["banks"][0]
    ok(all(fed["groups"][g]["n"] == sum(g in group_of(e) for e in fed["events"]) for g, _ in GROUPS), "分組次數＝逐次清單裡屬於那一組的次數")
    ok(fed["groups"]["up"]["n"] == fed["groups"]["up_first"]["n"] + fed["groups"]["up_other"]["n"] + sum(e["dir"] == "up" and e["first"] is None for e in fed["events"]),
       "升息＝第一次＋其他＋不明")
    pb = site["banks"][2]
    ok(all(e["m"] <= "2019-07" for e in pb["events"]) and pb["until"] == "2019-07", "人行只用到 2019-07")
    ok(any(a["id"].startswith("tic_") for a in fed["assets"]) and not any(a["id"].startswith("tic_") for a in pb["assets"]), "TIC 只放聯準會")
    c = fed["groups"]["up"]["cells"]["spx"]["h3"]
    e0 = [e for e in fed["events"] if e["dir"] == "up"]
    xs = [e["r"]["spx"]["h3"][1] for e in e0 if e["r"]["spx"]["h3"][1] is not None]
    ok(c and abs(c["ex"] - r(float(np.median(xs)))) < 0.011, "格子的中位數超額＝逐次超額的中位數")
    site2 = build_site(prepare(months, daily, marr, mpos, annual, events, clean=False))
    ok(_dump(site) == _dump(site2), "同樣輸入、同樣種子 → 位元組相同（隨機對照可重現）")
    ok("liftoff_t" in site["cb_events"] and site["cb_events"]["liftoff_t"]["bank"] == "fed" and site["cb_events"]["ecb_t"]["bank"] == "ecb"
       and "other" not in site["cb_events"], "央行事件對到正確的央行，非央行事件不放")
    cx = site["cb_events"]["liftoff_t"]
    ok(all(x["m"] < "2004-06" for x in cx["before"]) and all(x["m"] > "2004-06" for x in cx["after"]) and len(cx["before"]) <= 3,
       "央行事件：之前／之後的變動分得對")
    # 偷看檢查：變動月 m 之後換成垃圾
    nbad = 0
    for m in [e["m"] for e in fed["events"]][1::4]:
        s2 = build_site(prepare(months, *_garble(daily, marr, mpos, annual, m), events, clean=False))
        nbad += _compare(site, s2, "fed", m) + _compare(site, s2, "ecb", m)
    ok(nbad == 0, "偷看檢查：變動月之後換成垃圾，之前的變動清單、循環旗標、公布前／公布當月報酬都不變")
    s3 = build_site(prepare(months, *_garble(daily, marr, mpos, annual, fed["events"][3]["m"]), events, clean=False))
    ok(_dump(s3) != _dump(site), "偷看檢查有效（垃圾確實改到之後的結果）")
    md = markdown(site, events_list=True)
    ok(DISCLAIMER in md and "## 聯準會" in md and "循環第一次" in md, "Markdown 有免責句與每家央行一張表")
    T = site["tests"]
    ok(T["n"] > 0 and T["expect"] == round(T["n"] * 0.1, 1), "總比較格數與純運氣預期格數")
    # 隨機事件 → 超出隨機範圍的比例不應離 10% 太遠
    ok(0.04 * T["n"] <= T["out"] <= 0.18 * T["n"], f"校準：合成資料（事件與價格無關）超出隨機範圍 {T['out']}/{T['n']} 格，接近 10%")
    print("selftest：" + ("全部通過" if not fails else f"{len(fails)} 項失敗"))
    return not fails


def main(argv=None):
    ap = argparse.ArgumentParser(description="央行政策（Fed／ECB／人行）與資金流向")
    ap.add_argument("--md", action="store_true", help="印出 Markdown（給研究團隊）")
    ap.add_argument("--events", action="store_true", help="--md 時附逐次清單")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--leakcheck", action="store_true")
    ap.add_argument("--check", nargs=2, metavar=("BANK", "YYYY-MM"))
    a = ap.parse_args(argv)
    if a.selftest:
        return 0 if selftest() else 1
    if a.leakcheck:
        return 0 if leakcheck() else 1
    if a.check:
        check(*a.check)
        return 0
    if a.md:
        p = OUT_DIR / "site.json"
        site = json.loads(p.read_text(encoding="utf-8")) if p.exists() else _real_site()[0]
        sys.stdout.write(markdown(site, events_list=a.events))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
