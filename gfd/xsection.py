"""橫斷面排名帳本（2026-11-10，沙盤推演方法升級第三期）：31 個資產「誰比較會漲」的排名能力。

為什麼要有：沙盤推演的漲／持平／跌是「絕對方向」，已知做不出來（≈一直猜漲）；但就算大盤方向猜不準，
把 31 個資產排出「相對誰比較強」仍可能有用。這裡只量排名能力，不改任何判斷。

做法：
1. 每個沙盤推演批次 × 3／6／12 個月各一個「橫斷面」：分數＝帳本已寫好的綜合機率 P漲 − P跌（cp_up − cp_down，
   不重算判斷），依分數排名（同分取平均名次）。基準：12-1 動能＝起算月前 12 個月到前 1 個月的對數報酬
   （只用起算月以前的月資料，100×ln(a[T−1]／a[T−12])），同樣排名；隨機排名用置換（PERM 次）。
2. 到期：實際報酬＝沙盤推演帳本結算好的 actual（chains.forward，同一個定義）；超額＝actual − 同一橫斷面已結算資產的等權平均。
   IC＝分數與超額的 Spearman 相關；另記「前 1/3 減後 1/3」的平均超額差（每組 ⌊n/3⌋ 個）。
3. 統計（衍生物，隨時可重算）：每個期間各算 IC 平均、標準差、IR＝平均 IC／標準差×√(12／h)（每年獨立期數＝12／h）、
   有效樣本數＝橫斷面數÷h（重疊的 h 個月只算一個）、平均 IC 的區塊自助法 90% 區間（起算月 12 個月一塊）、
   動能的同一組數字、模型減動能的差與區間、隨機排名下平均 IC 的分布（每個置換序號跨橫斷面取平均）與 p 值。
4. 帳本 data/xsection/ledger.json（只增不改：預測欄寫入後不改、已結算不改；寫入前 ledger.prev.json 備份、原子寫入、鎖）；
   CSV：xsection.csv（每個橫斷面一列）、xsection_ranks.csv（每個資產一列）、xsection_stats.csv（前向帳本＋歷史重播的統計），
   build --public 複製到 docs/data/。
5. 歷史重播：python3 -m gfd.xsection --history 讀第一期重播（data/replay/base/rows.json.gz，每列＝當時建的帳本資產列＋到期結果）
   ＋ data/raw/series.json（動能），寫 data/xsection/history.json；2005-01～2015-12 是選擇期、2016-01 以後只看一次當確認。

判讀準則（事前定好，寫在 verdict，跑 --history 之前就定了；只是網頁上的用詞，不開關任何方法）：
  「有排名能力」＝選擇期平均 IC 的 90% 區間下界 > 0、隨機置換 p < 0.10，而且確認期平均 IC > 0；
  「有一點跡象」＝選擇期平均 IC > 0 但不到上面的標準；其餘「沒有排名能力」。
  「勝過動能」＝選擇期（模型 − 動能）平均 IC 差的 90% 區間下界 > 0，而且確認期差 ≥ 0。
"""
import argparse
import copy
import csv
import datetime as dt
import gzip
import io
import json
import math
import pathlib
import sys
import tempfile
import zlib

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
XDIR = ROOT / "data" / "xsection"
VERSION = "xs1"
HORIZONS = (3, 6, 12)
MOM_LONG, MOM_SKIP = 12, 1          # 12-1 動能：前 12 個月到前 1 個月
PERM = 1000                         # 隨機排名的置換次數
BOOT = 2000
BLOCK = 12                          # 區塊自助法：起算月 12 個月一塊
SEED = 20261110
SELECT = ("2005-01", "2015-12")
CONFIRM_START = "2016-01"
MIN_N = 10                          # 一個橫斷面至少 10 個資產有分數與實際報酬才算
LATE = 3                            # 到期後 3 個月還有資產沒結算（資料斷了）→ 用已結算的資產結算
PENDING, DONE = "未到期", "已結算"
SEC_PRED = ("id", "batch", "start", "h", "due", "created", "settings_version", "items")
SEC_RES = ("status", "settled_on", "n", "actual", "ic", "ic_mom", "spread", "spread_mom", "rand_q05", "rand_q95", "rand_p", "ic_base", "spread_base")
ITEM_KEYS = ("sid", "name", "score", "rank", "mom", "mom_rank", "base")
BASES = ("mom", "base")      # 基準：12-1 動能、平常報酬（帳本列的 base＝該資產 h 個月的歷史平均報酬，「什麼都不看、只看平常誰漲得多」）
CSV_FILES = ("xsection.csv", "xsection_ranks.csv", "xsection_stats.csv")
HISTORY = "history.json"


# ───────────────────────── 基本計算 ─────────────────────────

def _madd(m, k):
    y, mo = map(int, m.split("-"))
    t = y * 12 + mo - 1 + k
    return f"{t // 12:04d}-{t % 12 + 1:02d}"


def _r(x, nd=4):
    return None if x is None or not math.isfinite(x) else round(float(x), nd)


def rankdata(v):
    """平均名次（1＝最小）；同分取平均。"""
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def _corr(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    a, b = a - a.mean(), b - b.mean()
    d = math.sqrt(float((a * a).sum() * (b * b).sum()))
    return None if d == 0 else float((a * b).sum() / d)


def spearman(x, y):
    if len(x) < 3:
        return None
    return _corr(rankdata(x), rankdata(y))


def desc_rank(v):
    """排名（1＝分數最高）；None 不排。"""
    idx = [i for i, x in enumerate(v) if x is not None]
    r = rankdata([-v[i] for i in idx])
    out = [None] * len(v)
    for i, k in zip(idx, r):
        out[i] = k
    return out


def score_of(row):
    u, d = row.get("cp_up"), row.get("cp_down")
    return None if u is None or d is None else round(u - d, 2)


def momentum(g, sid, T):
    """12-1 動能（%）：100×ln(a[T−1]／a[T−12])，只用起算月 T 以前的月資料。"""
    a = g.arr.get(sid)
    if a is None or T - MOM_LONG < 0:
        return None
    p1, p0 = a[T - MOM_SKIP], a[T - MOM_LONG]
    if not (np.isfinite(p1) and np.isfinite(p0)) or p0 <= 0 or p1 <= 0:
        return None
    return round(100 * math.log(p1 / p0), 2)


def spread(score, exc):
    """前 1/3 減後 1/3 的平均超額（依分數；每組 ⌊n/3⌋ 個）。"""
    pr = sorted(zip(score, exc), key=lambda t: t[0])     # 只依分數排（同分不拿實際值排，免得偷看）
    k = len(pr) // 3
    if k < 1:
        return None
    return sum(e for _, e in pr[-k:]) / k - sum(e for _, e in pr[:k]) / k


def _rng(key):
    return np.random.default_rng([SEED, zlib.crc32(key.encode("utf-8"))])


def perm_ics(key, score, exc, n=PERM):
    """隨機排名：把分數的名次隨機打亂 n 次，每次的 IC（決定性：種子由橫斷面編號決定）。"""
    rs = np.asarray(rankdata(score), float)
    re_ = np.asarray(rankdata(exc), float)
    re_ = re_ - re_.mean()
    P = _rng(key).permuted(np.tile(rs, (n, 1)), axis=1)
    P = P - P.mean(axis=1, keepdims=True)
    den = np.sqrt((P * P).sum(axis=1) * (re_ * re_).sum())
    with np.errstate(all="ignore"):
        return np.where(den > 0, (P * re_).sum(axis=1) / den, 0.0)


def evaluate(key, items, actual):
    """一個橫斷面到期：items＝[{sid, score, mom}]、actual＝{sid: 實際報酬}。回結果欄（不足 MIN_N 個回 None）。"""
    got = [(it, actual[it["sid"]]) for it in items if actual.get(it["sid"]) is not None]
    if not got:
        return None
    mean = sum(a for _, a in got) / len(got)
    exc = {it["sid"]: a - mean for it, a in got}
    sc = [(it["score"], exc[it["sid"]]) for it, _a in got if it.get("score") is not None]
    if len(sc) < MIN_N:
        return None
    s, e = [a for a, _ in sc], [b for _, b in sc]
    ic = spearman(s, e)
    pi = perm_ics(key, s, e)
    out = dict(n=len(sc), ic=_r(ic), spread=_r(spread(s, e), 2),
               rand_q05=_r(float(np.quantile(pi, 0.05))), rand_q95=_r(float(np.quantile(pi, 0.95))),
               rand_p=_r(float((pi >= (ic if ic is not None else 0) - 1e-12).mean()), 3))
    for k in BASES:
        mo = [(it[k], exc[it["sid"]]) for it, _a in got if it.get(k) is not None]
        ok = len(mo) >= MIN_N
        out[f"ic_{k}"] = _r(spearman([a for a, _ in mo], [b for _, b in mo])) if ok else None
        out[f"spread_{k}"] = _r(spread([a for a, _ in mo], [b for _, b in mo]), 2) if ok else None
    return out, pi


# ───────────────────────── 統計（衍生物） ─────────────────────────

def _boot_mean(starts, vals, B=BOOT, seed=SEED):
    """平均的區塊自助法 90% 區間：起算月 BLOCK 個月一塊，整塊抽。"""
    blocks = {}
    for m, v in zip(starts, vals):
        y, mo = map(int, m.split("-"))
        blocks.setdefault((y * 12 + mo - 1) // BLOCK, []).append(v)
    bl = list(blocks.values())
    if len(bl) < 2:
        return None, None
    rng = np.random.default_rng(seed)
    sums = np.array([sum(b) for b in bl])
    cnts = np.array([len(b) for b in bl])
    idx = rng.integers(0, len(bl), size=(B, len(bl)))
    mb = sums[idx].sum(axis=1) / cnts[idx].sum(axis=1)
    return float(np.quantile(mb, 0.05)), float(np.quantile(mb, 0.95))


def _ir(v, h):
    if len(v) < 2:
        return None
    sd = float(np.std(v, ddof=1))
    return None if sd == 0 else float(np.mean(v)) / sd * math.sqrt(12 / h)


def stats_block(secs, h, perms=None):
    """一組已結算橫斷面（同一期間 h）的統計。perms＝{id: 置換 IC 陣列}（隨機排名下平均 IC 的分布）。"""
    S = [s for s in secs if s.get("ic") is not None]
    if not S:
        return dict(h=h, sections=0)
    ic = [s["ic"] for s in S]
    st = [s["start"] for s in S]
    lo, hi = _boot_mean(st, ic)
    out = dict(h=h, sections=len(S), n_eff=round(len(S) / h, 1), start=min(st), end=max(st),
               ic=_r(float(np.mean(ic))), ic_sd=_r(float(np.std(ic, ddof=1))) if len(ic) > 1 else None, ir=_r(_ir(ic, h), 3),
               ic_lo=_r(lo), ic_hi=_r(hi), hit=_r(100 * sum(1 for x in ic if x > 0) / len(ic), 1),
               spread=_r(float(np.mean([s["spread"] for s in S if s.get("spread") is not None])), 2))
    for k in BASES:
        M = [s for s in S if s.get(f"ic_{k}") is not None]
        if not M:
            continue
        im = [s[f"ic_{k}"] for s in M]
        d = [s["ic"] - s[f"ic_{k}"] for s in M]
        dlo, dhi = _boot_mean([s["start"] for s in M], d)
        lo_k, hi_k = ("d_lo", "d_hi") if k == "mom" else (f"d_{k}_lo", f"d_{k}_hi")      # 動能沿用 d_lo／d_hi（判讀用）
        out.update({f"ic_{k}": _r(float(np.mean(im))), f"ir_{k}": _r(_ir(im, h), 3), f"d_{k}": _r(float(np.mean(d))), lo_k: _r(dlo), hi_k: _r(dhi),
                    f"spread_{k}": _r(float(np.mean([s[f"spread_{k}"] for s in M if s.get(f"spread_{k}") is not None])), 2)})
    if perms:
        P = np.mean([perms[s["id"]] for s in S], axis=0)
        out.update(rand_q05=_r(float(np.quantile(P, 0.05))), rand_q95=_r(float(np.quantile(P, 0.95))),
                   rand_p=_r(float((P >= out["ic"] - 1e-12).mean()), 3))
    return out


def stats_all(secs, perms=None, split=True):
    """每個期間（3／6／12）＋三個期間合併（h＝0；IR 用各期間 IR 的平均）× 期間（全部／選擇期／確認期）。"""
    out = []
    periods = [("全部", None, None)] + ([("選擇期", *SELECT), ("確認期", CONFIRM_START, "9999-12")] if split else [])
    for pname, a, b in periods:
        sub = [s for s in secs if s.get("status") == DONE and (a is None or a <= s["start"] <= b)]
        rows = [dict(stats_block([s for s in sub if s["h"] == h], h, perms), period=pname) for h in HORIZONS]
        out += rows
        out.append(dict(_pooled(sub, rows, perms), period=pname))
    return out


def _pooled(sub, rows, perms):
    """三個期間合併：平均 IC 對所有橫斷面平均；區間用同一套區塊自助法；IR 取三個期間 IR 的平均（各自折算重疊）。"""
    S = [s for s in sub if s.get("ic") is not None]
    if not S:
        return dict(h=0, sections=0)
    lo, hi = _boot_mean([s["start"] for s in S], [s["ic"] for s in S])
    irs = [r["ir"] for r in rows if r.get("ir") is not None]
    out = dict(h=0, sections=len(S), n_eff=round(sum(r.get("n_eff") or 0 for r in rows), 1), start=min(s["start"] for s in S),
               end=max(s["start"] for s in S), ic=_r(float(np.mean([s["ic"] for s in S]))), ic_lo=_r(lo), ic_hi=_r(hi),
               ir=_r(float(np.mean(irs)), 3) if irs else None,
               spread=_r(float(np.mean([s["spread"] for s in S if s.get("spread") is not None])), 2))
    for k in BASES:
        M = [s for s in S if s.get(f"ic_{k}") is not None]
        if not M:
            continue
        d = [s["ic"] - s[f"ic_{k}"] for s in M]
        dlo, dhi = _boot_mean([s["start"] for s in M], d)
        irm = [r[f"ir_{k}"] for r in rows if r.get(f"ir_{k}") is not None]
        lo_k, hi_k = ("d_lo", "d_hi") if k == "mom" else (f"d_{k}_lo", f"d_{k}_hi")
        out.update({f"ic_{k}": _r(float(np.mean([s[f"ic_{k}"] for s in M]))), f"ir_{k}": _r(float(np.mean(irm)), 3) if irm else None,
                    f"d_{k}": _r(float(np.mean(d))), lo_k: _r(dlo), hi_k: _r(dhi),
                    f"spread_{k}": _r(float(np.mean([s[f"spread_{k}"] for s in M if s.get(f"spread_{k}") is not None])), 2)})
    if perms:
        P = np.mean([perms[s["id"]] for s in S], axis=0)
        out.update(rand_q05=_r(float(np.quantile(P, 0.05))), rand_q95=_r(float(np.quantile(P, 0.95))),
                   rand_p=_r(float((P >= out["ic"] - 1e-12).mean()), 3))
    return out


def verdict(sel, con):
    """事前定好的判讀（見模組說明）。sel／con＝選擇期／確認期的同一個期間（或合併）統計。"""
    if not sel or not sel.get("sections"):
        return dict(rank="還沒有資料", vs_mom="還沒有資料")
    ok = (sel.get("ic_lo") is not None and sel["ic_lo"] > 0 and (sel.get("rand_p") is None or sel["rand_p"] < 0.10)
          and con and con.get("ic") is not None and con["ic"] > 0)
    rank = "有排名能力" if ok else ("有一點跡象" if (sel.get("ic") or 0) > 0 else "沒有排名能力")
    beat = (sel.get("d_lo") is not None and sel["d_lo"] > 0 and con and con.get("d_mom") is not None and con["d_mom"] >= 0)
    return dict(rank=rank, vs_mom="勝過動能" if beat else "沒有勝過動能")


def _perms_for(secs, items_of):
    """重算每個已結算橫斷面的置換 IC（統計是衍生物：從帳本存的分數與實際報酬決定性地重算）。"""
    out = {}
    for s in secs:
        if s.get("status") != DONE or s.get("ic") is None:
            continue
        r = evaluate(s["id"], items_of(s), s["actual"])
        if r:
            out[s["id"]] = r[1]
    return out


# ───────────────────────── 前向帳本 ─────────────────────────

def _sec_id(batch, h):
    return f"XS-{batch[3:]}-H{h}"


def make_section(batch, h, rows, g, today):
    """一個新的橫斷面（預測欄）：rows＝沙盤推演帳本同一批同一期間的資產列；動能用起算月以前的月資料。"""
    start = rows[0]["start"]
    T = g.pos.get(start)
    items = [dict(sid=r["sid"], name=r["name"], score=score_of(r), mom=momentum(g, r["sid"], T) if T is not None else None,
                  base=r.get("base")) for r in rows]
    for key, rk in (("score", "rank"), ("mom", "mom_rank")):
        for it, k in zip(items, desc_rank([it[key] for it in items])):
            it[rk] = k
    return dict(id=_sec_id(batch, h), batch=batch, start=start, h=h, due=rows[0]["due"], created=today.isoformat(),
                settings_version=rows[0].get("settings_version"), items=[{k: it[k] for k in ITEM_KEYS} for it in items],
                status=PENDING, settled_on=None, n=None, actual=None, ic=None, ic_mom=None, spread=None, spread_mom=None,
                rand_q05=None, rand_q95=None, rand_p=None, ic_base=None, spread_base=None)


def settle_section(sec, rows, last_month, today):
    """rows＝沙盤推演帳本同一批同一期間的資產列（已結算的有 actual）。全部結算、或到期 LATE 個月後已結算 ≥ MIN_N → 結算。"""
    if sec["status"] == DONE:
        return False
    done = {r["sid"]: r["actual"] for r in rows if r.get("status") == "已結算" and r.get("actual") is not None}
    if len(done) < len(rows) and not (last_month and _madd(sec["due"], LATE) <= last_month and len(done) >= MIN_N):
        return False
    r = evaluate(sec["id"], sec["items"], done)
    if r is None:
        return False
    sec.update(r[0], status=DONE, settled_on=today.isoformat(), actual={sid: done[sid] for sid in sorted(done)})
    return True


def _load(path):
    if not path.exists():
        if path.with_name("ledger.prev.json").exists():
            raise FileNotFoundError(f"{path} 不見了但 ledger.prev.json 還在：請確認後把備份改名回 ledger.json，不自動重建")
        return dict(version=VERSION, sections=[])
    led = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(led.get("sections"), list):
        raise ValueError(f"{path} 格式不對（沒有 sections）")
    return led


def _atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
        f.flush()
        import os
        os.fsync(f.fileno())
    tmp.replace(path)


def _write(path, led):
    if path.exists():
        import shutil
        shutil.copy2(path, path.with_name("ledger.prev.json"))
    head = json.dumps({k: v for k, v in led.items() if k != "sections"}, ensure_ascii=False, separators=(",", ":"))
    body = ",\n".join(json.dumps(s, ensure_ascii=False, separators=(",", ":")) for s in led["sections"])
    _atomic_write(path, head[:-1] + ',"sections":[\n' + body + "\n]}\n")


def check_append_only(old, led):
    o, n = old["sections"], led["sections"]
    if len(n) < len(o):
        raise RuntimeError("橫斷面帳本的列數變少，拒絕寫入")
    for i, s in enumerate(o):
        r = n[i]
        if any(s.get(k) != r.get(k) for k in SEC_PRED):
            raise RuntimeError(f"橫斷面帳本第 {i + 1} 列（{s.get('id')}）的預測欄被改動，拒絕寫入")
        if s.get("status") == DONE and any(s.get(k) != r.get(k) for k in SEC_RES):
            raise RuntimeError(f"橫斷面帳本第 {i + 1} 列（{s.get('id')}）已結算卻被改動，拒絕寫入")


def _flock(path):
    from . import forecast as FC
    return FC._flock(path)


def update(g, sled, today, dirpath, log=print):
    """建新的橫斷面（沙盤推演帳本有、這裡還沒有的批次 × 期間）→ 到期結算 → 寫帳本與 CSV。sled＝沙盤推演帳本（只讀）。"""
    dirpath.mkdir(parents=True, exist_ok=True)
    last = g.months[g.end] if g is not None else None
    by = {}
    for r in sled.get("assets") or []:
        by.setdefault((r["batch"], r["h"]), []).append(r)
    with _flock(dirpath / ".lock"):
        lp = dirpath / "ledger.json"
        led = _load(lp)
        old = copy.deepcopy(led)
        have = {s["id"] for s in led["sections"]}
        new = 0
        for b in sled.get("batches") or []:
            for h in HORIZONS:
                rows = by.get((b["id"], h))
                if rows and _sec_id(b["id"], h) not in have:
                    led["sections"].append(make_section(b["id"], h, rows, g, today))
                    new += 1
        settled = sum(settle_section(s, by.get((s["batch"], s["h"]), []), last, today) for s in led["sections"])
        check_append_only(old, led)
        if new or settled or not lp.exists():
            led["version"] = VERSION
            led["updated"] = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds")
            _write(lp, led)
        hist = load_history(dirpath / HISTORY, log=log)
        fstats = stats_all(led["sections"], _perms_for(led["sections"], lambda s: s["items"]), split=False)
        for name, body in (("xsection.csv", sections_csv(led["sections"])), ("xsection_ranks.csv", ranks_csv(led["sections"])),
                           ("xsection_stats.csv", stats_csv(fstats, (hist or {}).get("stats") or []))):
            f = dirpath / name
            if not f.exists() or f.read_text(encoding="utf-8") != body:
                _atomic_write(f, body)
    log(f"[xsection] 橫斷面帳本 {len(led['sections'])} 個（新增 {new}、本次結算 {settled}）")
    return dict(led=led, new=new, settled=settled, stats=fstats, history=hist)


# ───────────────────────── CSV ─────────────────────────

SEC_COLS = [("id", "編號"), ("batch", "沙盤推演批次"), ("start", "起算月"), ("h", "期間（月）"), ("due", "到期月"), ("created", "建立日"),
            ("settings_version", "設定版本"), ("status", "狀態"), ("settled_on", "結算日"), ("n", "排名資產數"),
            ("ic", "IC（綜合機率排名 vs 實際超額，Spearman）"), ("ic_mom", "動能 IC（12-1）"), ("spread", "前1/3減後1/3（%）"),
            ("spread_mom", "動能 前1/3減後1/3（%）"), ("rand_q05", "隨機排名 IC 5%"), ("rand_q95", "隨機排名 IC 95%"), ("rand_p", "隨機 p 值"),
            ("ic_base", "平常報酬 IC（只看歷史平均報酬排名）"), ("spread_base", "平常報酬 前1/3減後1/3（%）")]
RANK_HEAD = ["編號", "資產代號", "名稱", "分數（P漲−P跌）", "排名（1＝最看好）", "動能 12-1（%）", "動能排名", "實際報酬（%）", "超額（%，減同期等權平均）",
             "平常報酬（%，h 個月歷史平均）"]
STAT_COLS = [("source", "來源"), ("period", "期間"), ("h", "持有（月；0＝三個期間合併）"), ("sections", "橫斷面數"), ("n_eff", "有效樣本數（÷h）"),
             ("start", "最早起算月"), ("end", "最晚起算月"), ("ic", "平均 IC"), ("ic_lo", "平均 IC 90% 區間下界"), ("ic_hi", "平均 IC 90% 區間上界"),
             ("ic_sd", "IC 標準差"), ("ir", "IR（平均÷標準差×√(12/h)）"), ("hit", "IC > 0 比例（%）"), ("spread", "前1/3減後1/3（%）"),
             ("ic_mom", "動能 平均 IC"), ("ir_mom", "動能 IR"), ("spread_mom", "動能 前1/3減後1/3（%）"), ("d_mom", "模型減動能 平均 IC 差"),
             ("d_lo", "差 90% 區間下界"), ("d_hi", "差 90% 區間上界"), ("rand_q05", "隨機排名 平均 IC 5%"), ("rand_q95", "隨機排名 平均 IC 95%"),
             ("rand_p", "隨機 p 值"), ("ic_base", "平常報酬 平均 IC"), ("ir_base", "平常報酬 IR"), ("spread_base", "平常報酬 前1/3減後1/3（%）"),
             ("d_base", "模型減平常報酬 平均 IC 差"), ("d_base_lo", "差 90% 區間下界"), ("d_base_hi", "差 90% 區間上界")]


def _cell(v):
    if v is None:
        return ""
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


def sections_csv(secs):
    return _csv([b for _, b in SEC_COLS], ([s.get(k) for k, _ in SEC_COLS] for s in secs))


def ranks_csv(secs):
    out = []
    for s in secs:
        act = s.get("actual") or {}
        mean = sum(act.values()) / len(act) if act else None
        for it in s["items"]:
            a = act.get(it["sid"])
            out.append([s["id"], it["sid"], it["name"], it["score"], it["rank"], it["mom"], it["mom_rank"], a,
                        None if a is None else round(a - mean, 2), it.get("base")])
    return _csv(RANK_HEAD, out)


def stats_csv(fwd, hist):
    rows = [dict(r, source="前向帳本") for r in fwd] + [dict(r, source="歷史重播") for r in hist]
    return _csv([b for _, b in STAT_COLS], ([r.get(k) for k, _ in STAT_COLS] for r in rows))


# ───────────────────────── 歷史重播 ─────────────────────────

def history_sections(rows, g):
    """第一期重播的列（帳本資產列＋到期結果）→ 每個起算月 × 期間一個已結算橫斷面；動能用 g（全部資料，但只讀 T 以前）。
    回 (橫斷面清單, 置換 IC)。"""
    by = {}
    for r in rows:
        by.setdefault((r["batch"], r["h"]), []).append(r)
    secs, perms = [], {}
    for (b, h) in sorted(by, key=lambda k: (k[0], k[1])):
        rs = by[(b, h)]
        sec = make_section(b, h, rs, g, dt.date.fromisoformat(rs[0]["created"]))
        done = {r["sid"]: r["actual"] for r in rs if r.get("status") == "已結算" and r.get("actual") is not None}
        r = evaluate(sec["id"], sec["items"], done)
        if r is None:
            continue
        sec.update(r[0], status=DONE, settled_on=rs[0].get("settled_on"), actual=done)
        secs.append(sec)
        perms[sec["id"]] = r[1]
    return secs, perms


def run_history(variant="base", replay_dir=None, raw_dir=None, out_dir=None, log=print):
    from . import analysis as A
    replay_dir = pathlib.Path(replay_dir) if replay_dir else ROOT / "data" / "replay"
    raw_dir = pathlib.Path(raw_dir) if raw_dir else ROOT / "data" / "raw"
    out_dir = pathlib.Path(out_dir) if out_dir else XDIR
    rows = json.loads(gzip.decompress((replay_dir / variant / "rows.json.gz").read_bytes()))
    meta = json.loads((replay_dir / variant / "meta.json").read_text(encoding="utf-8"))
    values = json.loads((raw_dir / "series.json").read_text(encoding="utf-8"))["values"]
    g = A.Grid(values)
    secs, perms = history_sections(rows, g)
    st = stats_all(secs, perms)
    pick = lambda p, h: next((r for r in st if r["period"] == p and r["h"] == h), None)   # noqa: E731
    ver = {str(h): verdict(pick("選擇期", h), pick("確認期", h)) for h in (0,) + HORIZONS}
    out = dict(version=VERSION, variant=variant, replay_settings=meta.get("settings_version"), replay_created=meta.get("created"),
               select=list(SELECT), confirm_start=CONFIRM_START, perm=PERM, boot=BOOT, block=BLOCK, sections=len(secs),
               stats=st, verdict=ver, created=dt.datetime.now().isoformat(timespec="seconds"),
               per_section_cols=["id", "start", "h", "n", "ic", "ic_mom", "ic_base", "spread", "spread_mom", "spread_base"],
               per_section=[[s[k] for k in ("id", "start", "h", "n", "ic", "ic_mom", "ic_base", "spread", "spread_mom", "spread_base")] for s in secs])
    out_dir.mkdir(parents=True, exist_ok=True)
    _atomic_write(out_dir / HISTORY, json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    log(format_stats(st, ver))
    return out


def leakcheck(t, variant="base", replay_dir=None, raw_dir=None, log=print):
    """真實資料的偷看檢查：起算月 t 的橫斷面，用全部資料算、和「t 之後的月資料換成亂數」算，預測欄（分數、動能、平常報酬、名次）必須完全相同。"""
    from . import analysis as A
    replay_dir = pathlib.Path(replay_dir) if replay_dir else ROOT / "data" / "replay"
    raw_dir = pathlib.Path(raw_dir) if raw_dir else ROOT / "data" / "raw"
    rows = [r for r in json.loads(gzip.decompress((replay_dir / variant / "rows.json.gz").read_bytes())) if r["start"] == t]
    values = json.loads((raw_dir / "series.json").read_text(encoding="utf-8"))["values"]
    rng = np.random.default_rng(1)
    junk = {sid: {m: (v if m <= t else float(rng.uniform(1, 1e6))) for m, v in d.items()} for sid, d in values.items()}
    g0, g1 = A.Grid(values), A.Grid(junk)
    bad = 0
    for h in HORIZONS:
        rs = [r for r in rows if r["h"] == h]
        a, b = make_section(rs[0]["batch"], h, rs, g0, dt.date(2000, 1, 1)), make_section(rs[0]["batch"], h, rs, g1, dt.date(2000, 1, 1))
        bad += a != b
    log(f"[xsection] 偷看檢查 {t}：{'通過（t 之後換成亂數，橫斷面不變）' if not bad else f'失敗（{bad} 個期間不同）'}")
    return bad == 0


def load_history(path, log=print):
    if not path.exists():
        return None
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(d.get("stats"), list):
            raise ValueError("沒有 stats")
        return d
    except (OSError, ValueError) as e:
        log(f"[xsection] 注意：{path.name} 讀不到（{e}），網頁不顯示歷史排名能力")
        return None


def _f(v, nd=3, sign=True):
    return "—" if v is None else (f"{v:+.{nd}f}" if sign else f"{v:.{nd}f}")


def format_stats(st, ver=None):
    lines = ["| 期間 | 持有 | 橫斷面 | 有效樣本 | 模型 IC [90%] | IR | 動能 IC | 動能 IR | 模型−動能 [90%] | 平常報酬 IC | 模型−平常 [90%] | 前−後1/3 模型／動能／平常 | 隨機 90% 帶 |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in st:
        if not r.get("sections"):
            continue
        hh = "合併" if r["h"] == 0 else f"{r['h']} 個月"
        lines.append(f"| {r['period']} | {hh} | {r['sections']} | {r.get('n_eff')} | {_f(r.get('ic'))} [{_f(r.get('ic_lo'))}, {_f(r.get('ic_hi'))}] | "
                     f"{_f(r.get('ir'), 2)} | {_f(r.get('ic_mom'))} | {_f(r.get('ir_mom'), 2)} | {_f(r.get('d_mom'))} [{_f(r.get('d_lo'))}, {_f(r.get('d_hi'))}] | "
                     f"{_f(r.get('ic_base'))} | {_f(r.get('d_base'))} [{_f(r.get('d_base_lo'))}, {_f(r.get('d_base_hi'))}] | "
                     f"{_f(r.get('spread'), 2)}／{_f(r.get('spread_mom'), 2)}／{_f(r.get('spread_base'), 2)} | {_f(r.get('rand_q05'))}～{_f(r.get('rand_q95'))} |")
    if ver:
        lines.append("判讀：" + "；".join(f"{'合併' if k == '0' else k + ' 個月'} {v['rank']}、{v['vs_mom']}" for k, v in ver.items()))
    return "\n".join(lines)


# ───────────────────────── 網頁摘要 ─────────────────────────

def ledger_score(sled):
    """沙盤推演帳本（前向）的到期成績，網頁用：以氣候基準（RPSS）為主、舊的「三類各 1/3」Brier 放次要。只讀帳本已結算的列。"""
    from . import scenario_ledger as SL
    A = sled.get("assets") or []
    pend = sorted(r["due"] for r in A if r.get("status") != SL.DONE)
    rows = SL._face_stats(A, (("cprob", "綜合機率判斷"),))
    nb = len(SL.BASE_STATS_COLS)
    ib = SL.BASE_STATS_COLS.index("多類 Brier（平均）")
    out = []
    for h, r in zip(HORIZONS, rows):
        ext = r[nb:]
        out.append(dict(h=h, n=r[3], rps=ext[0], rps_clim=ext[1], rpss=ext[2], n_eff=ext[3], brier=r[ib], brier_uniform=SL.BRIER_UNIFORM))
    n = sum(x["n"] or 0 for x in out)
    rp = [(x["rps"], x["rps_clim"], x["n"]) for x in out if x["rps"] is not None and x["rps_clim"]]
    tot = None
    if rp:
        a = sum(p * k for p, _c, k in rp) / sum(k for *_x, k in rp)
        c = sum(q * k for _p, q, k in rp) / sum(k for *_x, k in rp)
        tot = round(1 - a / c, 4) if c else None
    bs = [(x["brier"], x["n"]) for x in out if x["brier"] is not None]
    return dict(n=n, rpss=tot, brier=round(sum(b * k for b, k in bs) / sum(k for _b, k in bs), 4) if bs else None,
                brier_uniform=SL.BRIER_UNIFORM, first_due=pend[0] if pend else None, by_h=out)


def summary(res, sled):
    hist = res.get("history")
    head = None
    if hist:
        st = hist["stats"]
        pick = lambda p: next((r for r in st if r["period"] == p and r["h"] == 0), None)   # noqa: E731
        a, s, c = pick("全部"), pick("選擇期"), pick("確認期")
        if a and a.get("sections"):
            head = dict(ic=a.get("ic"), ic_mom=a.get("ic_mom"), ic_base=a.get("ic_base"), base_select=s and s.get("ic_base"), base_confirm=c and c.get("ic_base"), ir=a.get("ir"), ir_mom=a.get("ir_mom"), rand_q95=a.get("rand_q95"),
                        ic_select=s and s.get("ic"), ic_confirm=c and c.get("ic"), mom_select=s and s.get("ic_mom"), mom_confirm=c and c.get("ic_mom"),
                        start=a.get("start"), end=a.get("end"), sections=a.get("sections"),
                        verdict=(hist.get("verdict") or {}).get("0"))
    fw = next((r for r in res["stats"] if r["h"] == 0), None)
    return dict(version=VERSION, history=head, forward=dict(sections=len(res["led"]["sections"]),
                                                            settled=sum(1 for s in res["led"]["sections"] if s["status"] == DONE),
                                                            ic=fw and fw.get("ic"), ic_mom=fw and fw.get("ic_mom")),
                ledger_score=ledger_score(sled),
                csv=[dict(kind="橫斷面排名", path="data/xsection.csv"), dict(kind="排名明細", path="data/xsection_ranks.csv"),
                     dict(kind="排名統計", path="data/xsection_stats.csv")], local_dir="data/xsection/")


def build(g, series, log=print, today=None, dirpath=None, scen_dir=None):
    """analysis.run() 呼叫（沙盤推演帳本之後）：讀沙盤推演帳本（只讀）→ 更新橫斷面帳本與 CSV → 回網頁摘要。出錯丟例外，由呼叫端記警告。"""
    from . import scenario_ledger as SL
    today = today or dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
    scen_dir = scen_dir or SL.SDIR
    sp = scen_dir / "ledger.json"
    sled = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else dict(batches=[], assets=[])
    res = update(g, sled, today, dirpath or XDIR, log=log)
    out = summary(res, sled)
    json.dumps(out, ensure_ascii=False)
    return out


# ───────────────────────── 自我測試（封閉：合成資料、暫存目錄） ─────────────────────────

class _G:
    def __init__(self, months, arr, end=None):
        self.months, self.arr = months, arr
        self.pos = {m: i for i, m in enumerate(months)}
        self.end = len(months) - 1 if end is None else end


def _synth(n_assets=31, n_months=60, seed=7):
    rng = np.random.default_rng(seed)
    months = [_madd("2020-01", i) for i in range(n_months)]
    arr = {f"s{i:02d}": 100 * np.exp(np.cumsum(rng.normal(0.003, 0.04, n_months))) for i in range(n_assets)}
    return _G(months, arr)


def _sled_from(g, batches, skill=0.0, seed=1):
    """合成的沙盤推演帳本：分數＝skill×未來報酬＋雜訊；已到期的列填 actual（＝未來 h 個月的對數報酬）。"""
    rng = np.random.default_rng(seed)
    B, Arows = [], []
    for b in batches:
        T = g.pos[b]
        B.append(dict(id=f"SC-{b}", asof=b, start=b))
        for h in HORIZONS:
            for sid, a in g.arr.items():
                fut = 100 * math.log(a[T + h] / a[T]) if T + h <= g.end else None
                sc = (skill * (fut or 0)) + rng.normal(0, 5)
                done = fut is not None
                Arows.append(dict(batch=f"SC-{b}", h=h, sid=sid, name=sid, start=b, due=_madd(b, h), settings_version="S-test",
                                  cp_up=round(40 + sc / 2, 2), cp_down=round(40 - sc / 2, 2),
                                  status="已結算" if done else "未到期", actual=None if fut is None else round(fut, 2)))
    return dict(batches=B, assets=Arows)


def _selftest():
    fails = []

    def ok(c, msg):
        if not c:
            fails.append(msg)
        print(("  ok   " if c else "  FAIL ") + msg)

    # (a) 名次、Spearman
    ok(rankdata([3, 1, 2, 2]) == [4.0, 1.0, 2.5, 2.5], "平均名次（同分取平均）")
    ok(abs(spearman([1, 2, 3, 4], [10, 20, 30, 40]) - 1) < 1e-12 and abs(spearman([1, 2, 3, 4], [4, 3, 2, 1]) + 1) < 1e-12, "Spearman ±1")
    ok(desc_rank([5, None, 9, 5]) == [2.5, None, 1.0, 2.5], "排名 1＝分數最高，None 不排")
    ok(abs(spread([1, 2, 3, 4, 5, 6], [0, 0, 1, 2, 3, 9]) - 6) < 1e-12 and spread([1, 1, 1], [5, 0, -5]) == -10, "前 1/3 減後 1/3（同分照原順序，不拿實際值排）")
    # (b) 置換：決定性、平均約 0
    p1, p2 = perm_ics("k", list(range(31)), list(range(31))), perm_ics("k", list(range(31)), list(range(31)))
    ok(np.array_equal(p1, p2) and abs(float(p1.mean())) < 0.03, f"隨機排名決定性、平均≈0（{float(p1.mean()):+.3f}）")
    pn = perm_ics("k", list(range(31)), list(range(31)), n=4000)
    ok(abs(float(np.quantile(pn, 0.95)) - 1.645 / math.sqrt(30)) < 0.05, f"隨機排名 IC 的 95% 分位≈1.645/√(n−1)（{float(np.quantile(pn, 0.95)):.3f}）")
    # (c) 動能：只用 T 以前；偷看檢查（T 之後換成垃圾，T 的動能與整個橫斷面不變）
    g = _synth()
    T = g.pos["2023-06"]
    a = g.arr["s00"]
    ok(momentum(g, "s00", T) == round(100 * math.log(a[T - 1] / a[T - 12]), 2) and momentum(g, "s00", 5) is None, "12-1 動能定義、資料不足 → None")
    sled = _sled_from(g, ["2023-06"], skill=1.0)
    rows = [r for r in sled["assets"] if r["h"] == 6]
    s0 = make_section("SC-2023-06", 6, rows, g, dt.date(2023, 7, 1))
    gj = _G(g.months, {k: np.concatenate([v[:T + 1], np.random.default_rng(9).uniform(-1e6, 1e6, len(v) - T - 1)]) for k, v in g.arr.items()})
    s1 = make_section("SC-2023-06", 6, rows, gj, dt.date(2023, 7, 1))
    ok(s0 == s1, "偷看檢查：起算月之後的資料換成垃圾，橫斷面的預測欄完全不變")
    # (d) 有能力的分數 IC 高、隨機 p 低；沒有能力的 IC≈0
    r_sk = evaluate("x", s0["items"], {r["sid"]: r["actual"] for r in rows})[0]
    ok(r_sk["ic"] > 0.4 and r_sk["rand_p"] < 0.05 and r_sk["ic"] > r_sk["rand_q95"], f"有能力的分數：IC {r_sk['ic']:+.2f}、p {r_sk['rand_p']}")
    sl0 = _sled_from(g, ["2023-06"], skill=0.0)
    r0 = [r for r in sl0["assets"] if r["h"] == 6]
    z = evaluate("y", make_section("SC-2023-06", 6, r0, g, dt.date(2023, 7, 1))["items"], {r["sid"]: r["actual"] for r in r0})[0]
    ok(z["rand_q05"] <= z["ic"] <= z["rand_q95"] or z["rand_p"] > 0.02, f"沒有能力的分數：IC {z['ic']:+.2f} 落在隨機帶附近")
    ok(abs(sum(r["actual"] - sum(x["actual"] for x in rows) / len(rows) for r in rows)) < 1e-6, "超額＝減同期等權平均（加總為 0）")
    # (e) 帳本：建立、只增不改、到期結算、prev 備份、CSV
    with tempfile.TemporaryDirectory() as td:
        d = pathlib.Path(td)
        gp = _G(g.months, g.arr, end=g.pos["2023-09"])          # 「現在」＝2023-09：3 個月的到期了，6／12 個月的還沒
        sl = _sled_from(gp, ["2023-06"], skill=0.5)
        r1 = update(gp, sl, dt.date(2023, 10, 1), d, log=lambda *_: None)
        st = {s["h"]: s["status"] for s in r1["led"]["sections"]}
        ok(r1["new"] == 3 and st == {3: DONE, 6: PENDING, 12: PENDING}, f"建 3 個橫斷面、只有到期的結算（{st}）")
        ok((d / "ledger.json").exists() and not (d / "ledger.prev.json").exists() and all((d / n).exists() for n in CSV_FILES), "帳本與三份 CSV")
        before = (d / "ledger.json").read_text(encoding="utf-8")
        r2 = update(gp, sl, dt.date(2023, 10, 2), d, log=lambda *_: None)
        ok(r2["new"] == 0 and r2["settled"] == 0 and (d / "ledger.json").read_text(encoding="utf-8") == before, "沒有新東西 → 帳本不重寫")
        # 分數事後被改（模擬帳本被動過）：已建立的橫斷面不跟著變
        gp2 = _G(g.months, g.arr, end=g.pos["2024-08"])
        sl3 = _sled_from(gp2, ["2023-06"], skill=0.5)
        for r in sl3["assets"]:
            r["cp_up"] = 99.0
        r3 = update(gp2, sl3, dt.date(2024, 9, 1), d, log=lambda *_: None)
        ok(r3["settled"] == 2 and all(s["status"] == DONE for s in r3["led"]["sections"]), "之後到期的再結算")
        ok(r3["led"]["sections"][0]["items"] == r1["led"]["sections"][0]["items"], "已建立的預測欄不因來源改動而變")
        ok((d / "ledger.prev.json").exists(), "寫入前備份 ledger.prev.json")
        old = json.loads((d / "ledger.json").read_text(encoding="utf-8"))
        bad = copy.deepcopy(old)
        bad["sections"][0]["ic"] = 0.99
        try:
            check_append_only(old, bad)
            ok(False, "已結算被改要拒絕")
        except RuntimeError:
            ok(True, "已結算被改 → 拒絕寫入")
        bad = copy.deepcopy(old)
        bad["sections"][1]["items"][0]["score"] = -1
        try:
            check_append_only(old, bad)
            ok(False, "預測欄被改要拒絕")
        except RuntimeError:
            ok(True, "預測欄被改 → 拒絕寫入")
        (d / "ledger.json").unlink()
        try:
            update(gp2, sl3, dt.date(2024, 9, 2), d, log=lambda *_: None)
            ok(False, "帳本不見但備份在 → 不能重建")
        except FileNotFoundError:
            ok(True, "帳本不見但備份在 → 拒絕自動重建")
        ids = [ln.split(",")[0] for ln in (d / "xsection.csv").read_text(encoding="utf-8").splitlines()[1:]]
        ok(ids == ["XS-2023-06-H3", "XS-2023-06-H6", "XS-2023-06-H12"], "xsection.csv 每個橫斷面一列、順序＝帳本")
        ok(len((d / "xsection_ranks.csv").read_text(encoding="utf-8").splitlines()) == 1 + 3 * 31, "xsection_ranks.csv 每個資產一列")
    # (f) 資料斷掉的資產：到期 LATE 個月後用已結算的資產結算
    sec = make_section("SC-2023-06", 3, [r for r in sled["assets"] if r["h"] == 3], g, dt.date(2023, 7, 1))
    rs = [dict(r) for r in sled["assets"] if r["h"] == 3]
    rs[0]["status"], rs[0]["actual"] = "未到期", None
    ok(not settle_section(copy.deepcopy(sec), rs, "2023-10", dt.date(2023, 11, 1)), "有資產還沒結算 → 先不結算")
    s2 = copy.deepcopy(sec)
    ok(settle_section(s2, rs, "2023-12", dt.date(2024, 1, 1)) and s2["n"] == 30, "到期 3 個月後 → 用已結算的 30 個資產結算")
    # (g) 統計、IR、判讀
    secs = []
    for i in range(48):
        m = _madd("2006-01", i)
        for h in HORIZONS:
            secs.append(dict(id=f"X{m}{h}", start=m, h=h, status=DONE, ic=0.1 + 0.05 * math.sin(i), ic_mom=0.0, spread=1.0, spread_mom=0.0))
    st = stats_all(secs)
    s3 = next(r for r in st if r["period"] == "全部" and r["h"] == 3)
    v = [x["ic"] for x in secs if x["h"] == 3]
    ok(abs(s3["ir"] - round(np.mean(v) / np.std(v, ddof=1) * math.sqrt(4), 3)) < 1e-3 and s3["n_eff"] == 16.0, "IR＝平均÷標準差×√(12/h)、有效樣本＝數÷h")
    sel = next(r for r in st if r["period"] == "選擇期" and r["h"] == 0)
    ok(sel["ic_lo"] > 0 and sel["d_lo"] > 0, "區塊自助法區間")
    ok(verdict(sel, dict(ic=0.1, d_mom=0.1)) == dict(rank="有排名能力", vs_mom="勝過動能"), "判讀：全過")
    ok(verdict(sel, dict(ic=-0.1, d_mom=-0.1))["rank"] == "有一點跡象", "判讀：確認期轉負 → 只有一點跡象")
    ok(verdict(dict(sections=5, ic=-0.01, ic_lo=-0.05), None)["rank"] == "沒有排名能力", "判讀：IC ≤ 0 → 沒有排名能力")
    # (h) 前向帳本統計 ledger_score（沙盤推演帳本已結算的列）不寫任何檔
    from . import scenario_ledger as SL
    ls = ledger_score(dict(assets=[]))
    ok(ls["n"] == 0 and ls["rpss"] is None and ls["brier_uniform"] == SL.BRIER_UNIFORM, "前向成績：沒有到期 → 空白")
    print("XSECTION SELFTEST " + ("PASSED" if not fails else f"FAILED（{len(fails)}）"))
    return 0 if not fails else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="橫斷面排名帳本")
    ap.add_argument("--history", action="store_true", help="用第一期的重播結果算歷史 IC／IR（寫 data/xsection/history.json）")
    ap.add_argument("--variant", default="base")
    ap.add_argument("--replay-dir")
    ap.add_argument("--raw-dir")
    ap.add_argument("--out-dir")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--leakcheck", metavar="YYYY-MM", help="真實資料的偷看檢查（起算月）")
    a = ap.parse_args(argv)
    if a.selftest:
        return _selftest()
    if a.leakcheck:
        return 0 if leakcheck(a.leakcheck, a.variant, a.replay_dir, a.raw_dir) else 1
    if a.history:
        run_history(a.variant, a.replay_dir, a.raw_dir, a.out_dir)
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
