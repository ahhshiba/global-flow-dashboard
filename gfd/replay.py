"""沙盤推演的歷史重播（walk-forward；2026-11-10，方法升級第一期，之後的期別也用它）。

為什麼要有：前向帳本（data/scenario/ledger.json）每月才一批、最早 2026-12 才到期，好幾年都答不出「哪個方法比較好」。
重播＝對過去每個月 t，只用 t 以前的資料，照正式排程同一套程式（analysis.Grid → chains／playbook／scenario／targets → scenario_ledger.make_batch）
建一批沙盤推演，再用之後真正發生的資料對答案（scenario_ledger.settle_asset，同一個結算與評分函式），最後算成績。

時點資料（point-in-time）：
  - 月資料：data/raw/series.json 的每條序列只留 ≤ t 的月份（截斷後 Grid 的最後一個完整月就是 t），所以訊號、模型（ridge、校準斜率、走步回測）、
    相似時點、位階、傳導鏈機率、σ_h、氣候基準全部只看得到 t 以前；GARCH 的日線只用 t 月月底以前的日期（scenario_ledger._garch_fit）。
  - 限制（殘留風險）：series.json 是「現在抓到的」歷史，不是當時的版本（資料修正、還原價、指數成分變動都用現在的值）。
  - 事件衝擊（日線事件研究）不進重播：帳本的資產列用不到它，只影響網頁的事件類型說明。確切標的的日線（追蹤誤差）也不進：帳本只用它的相似時點與位階表。
  - AI 判讀面在重播中一律關閉（沒有歷史的 AI 回答）。

和 scenario.py 既有評估的異同：scenario.py 的走步回測（eval_start、split、boot、perm）評的是「期望值排名前幾名有沒有跑贏全體」，
在 scenario.build 裡每次排程都重算；重播評的是帳本的「漲／持平／跌三類機率與 80% 區間」，對象不同。重播直接呼叫 scenario.build，
所以每個 t 的模型本身就含當時的走步回測與校準（eval_start／split／boot／perm 都照設定），兩者共用同一套程式，不另寫一份判斷規則。

方法（variant）：一份 settings（預設＝settings/ 目前的設定檔）＋覆寫（和 scenario.toml 同形狀的 dict 或 TOML 檔），
例 {"ledger": {"band_center": "normal"}, "vol": {"model": "garch"}}。覆寫走 settings.overlay 同一套驗證。
要改知識庫（觸發訊號、傳導鏈）時用 --settings-dir 指到另一份 settings/ 目錄。
沙盤推演的模型（S）只和 [model]、[chain] 與知識庫有關：同一組的 variant 共用快取（data/replay/_cache/），只差帳本規則的 variant 不必重算模型。

用法：
  python3 -m gfd.replay --variant base [--start 2005-01] [--end 2025-09] [--step 1] [--jobs 10]
  python3 -m gfd.replay --variant garch --set vol.model=garch
  python3 -m gfd.replay --variant both --set ledger.band_center=normal --set vol.model=garch
  python3 -m gfd.replay --variant x --toml my_overrides.toml          # 覆寫寫成 TOML（同 scenario.toml 的區塊）
  python3 -m gfd.replay --compare base,normal,garch,both [--card]    # 比較表、事前定好的開啟準則；--card 寫網頁「方法成績」卡
  python3 -m gfd.replay --leakcheck 2010-06                          # 偷看檢查：t 之後的資料換成垃圾，t 的一批完全不變
  python3 -m gfd.replay --selftest
輸出：data/replay/<variant>/rows.json.gz（每一列＝帳本資產列＋到期結果）、meta.json（設定版本、覆寫、期間、耗時）、score.json（成績）。
不碰 data/scenario/。
"""
import argparse
import copy
import datetime as dt
import gzip
import hashlib
import json
import math
import os
import pathlib
import random
import sys
import tempfile
import time
import tomllib

import numpy as np

from . import analysis as A
from . import chains as CH
from . import playbook as PB
from . import scenario as SC
from . import scenario_ledger as SL
from . import settings as ST
from . import targets as TG

ROOT = pathlib.Path(__file__).resolve().parent.parent
RDIR = ROOT / "data" / "replay"
CACHE_V = "r1"
SELECT = ("2005-01", "2015-12")        # 比較與選擇（可以看很多次）
CONFIRM_START = "2016-01"              # 確認期：只在最後看一次，不得拿它調參
BOOT = 2000
BLOCK = 12                             # 區塊自助法：以「起算月」為單位，12 個月一塊（同一塊內 31 資產 × 3 期間一起抽）
SEED = 20261110
S_KEYS = ("asof", "assets", "paths", "wave", "within")
LABELS = {"base": "現行（中心 0、歷史波動）", "normal": "持平帶以歷史中位數為中心", "garch": "GARCH(1,1) 波動", "both": "中位數中心＋GARCH"}
_DATA = {}


def _q(*_a, **_k):
    return None


def months_between(a, b, step=1):
    out, m = [], a
    while m <= b:
        out.append(m)
        m = SL._madd(m, step)
    return out


def _month_end(m):
    y, mo = int(m[:4]), int(m[5:7])
    return dt.date(y + mo // 12, mo % 12 + 1, 1) - dt.timedelta(days=1)


# ───────────────────────── 方法（variant）與設定 ─────────────────────────

def parse_sets(items):
    """--set sec.key=value（可重複）→ 覆寫 dict。值照 TOML 的寫法解析（數字、true/false、"文字"；沒加引號的文字當字串）。"""
    out = {}
    for it in items or []:
        k, sep, v = it.partition("=")
        if not sep or "." not in k:
            raise ValueError(f"--set 要寫成 區塊.鍵=值，現在是 {it!r}")
        sec, key = k.strip().split(".", 1)
        try:
            val = tomllib.loads(f"x = {v.strip()}")["x"]
        except tomllib.TOMLDecodeError:
            val = v.strip()
        out.setdefault(sec, {})[key] = val
    return out


def merge(a, b):
    out = copy.deepcopy(a or {})
    for sec, body in (b or {}).items():
        if isinstance(body, dict):
            out.setdefault(sec, {}).update(body)
        else:
            out[sec] = body
    return out


def variant_settings(overrides=None, toml_path=None, sdir=None):
    """一個 variant 的設定物件：settings 目錄（預設 settings/）＋TOML 覆寫檔＋dict 覆寫；AI 判讀面與時事分析一律關閉。不寫任何檔。"""
    base = ST.load(sdir=sdir)
    if not base.ok:
        raise ValueError(f"設定檔驗證失敗：{'；'.join(base.errors[:3])}")
    ov = {}
    if toml_path:
        ov = merge(ov, tomllib.loads(pathlib.Path(toml_path).read_text(encoding="utf-8")))
    ov = merge(ov, overrides)
    norm = ST.overlay(base.norm, ov, where=str(toml_path or "覆寫"))
    norm["ai_face"] = dict(norm["ai_face"], enabled=False)
    norm["news_events"] = dict(norm.get("news_events") or ST.ne_default(), enabled=False)
    return ST.Settings(norm, "file"), ov


def install(st):
    """把 variant 的設定設成這個行程的生效設定（ST.cur()），並放進版本快取（結算時 for_version 查得到）。"""
    ST._ACTIVE = st
    ST._HIST_CACHE[st.version] = st


def model_key(st):
    """沙盤推演模型（S）的快取鍵：只和 [model]、[chain]、知識庫與模型程式本身有關（帳本規則、方法開關不影響 S）。"""
    src = "".join((ROOT / "gfd" / f).read_text(encoding="utf-8") for f in ("scenario.py", "playbook.py", "chains.py", "targets.py", "analysis.py", "config.py"))
    blob = json.dumps(dict(v=CACHE_V, model=st.model, chain=st.chain, knowledge=st.norm["knowledge"]), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256((blob + src).encode("utf-8")).hexdigest()[:12]


# ───────────────────────── 時點資料 ─────────────────────────

def truncate(values, t):
    """月資料只留 ≤ t 的月份（時點資料）。"""
    return {sid: {m: v for m, v in d.items() if m <= t} for sid, d in values.items()}


def grid_at(values, t):
    """t 月月底的月格與序列（analysis 同一套）。截斷後最後一個完整月必須是 t（否則這個月不能重播）。"""
    vals = truncate(values, t)
    g = A.Grid(vals)
    if g.months[g.end] != t:
        raise ValueError(f"{t}：截斷後最後一個完整月是 {g.months[g.end]}")
    series = A.build_series(g, vals)
    return g, series


def _trim(S):
    """快取只留帳本用得到的鍵（確切標的只留相似時點與位階表）。"""
    out = {k: S.get(k) for k in S_KEYS}
    tg = (S.get("targets") or {}).get("assets") or {}
    out["targets"] = dict(assets={k: dict(similar=v.get("similar"), lowbase=v.get("lowbase")) for k, v in tg.items()})
    return json.loads(json.dumps(out, ensure_ascii=False))


def scen_at(g, series):
    """t 月月底的沙盤推演（正式排程同一套：chains → playbook → scenario → targets；事件衝擊與標的日線不進）。"""
    cb, _f = CH.build(g, series, g.months, log=_q)
    play = PB.build(g, series, g.months, log=_q)
    S = SC.build(g, series, g.months, play, cb, None, log=_q)
    S["targets"] = TG.build(g, series, S, None, log=_q)
    return _trim(S)


def _cache_path(cache_dir, t):
    return cache_dir / f"{t}.json.gz"


def _atomic_gz(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    with os.fdopen(fd, "wb") as f:
        f.write(gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), mtime=0))
    os.replace(tmp, path)


def batch_at(t, values, st, daily, cache_dir=None):
    """t 月一批：資產列（make_batch，和正式排程同一個函式；AI 關閉）。回 (列, 是否用了快取, 秒數)。"""
    t0 = time.time()
    g, series = grid_at(values, t)
    S, hit = None, False
    cp = _cache_path(cache_dir, t) if cache_dir else None
    if cp and cp.exists():
        try:
            S, hit = json.loads(gzip.decompress(cp.read_bytes())), True
        except (OSError, ValueError):
            S = None
    if S is None:
        S = scen_at(g, series)
        if cp:
            _atomic_gz(cp, S)
    trig = PB._triggers(series)
    tmap = {x["id"]: x for x in trig}
    lowbase_fn = lambda sid: TG._lowbase_hist(g, sid, series[sid]["kind"], False)     # noqa: E731
    _b, arows, _e = SL.make_batch(g, series, S, tmap, _month_end(t), log=_q, lowbase_fn=lowbase_fn, daily=daily)
    return arows, hit, time.time() - t0


def _worker(t):
    d = _DATA
    try:
        rows, hit, sec = batch_at(t, d["values"], d["st"], d["daily"], d["cache"])
        return t, rows, hit, sec, None
    except Exception as e:                      # noqa: BLE001
        import traceback
        return t, [], False, 0.0, f"{type(e).__name__}: {e} ⏎ " + " ⏎ ".join(traceback.format_exc().strip().splitlines()[-4:])


def load_inputs(raw_dir=None):
    raw_dir = pathlib.Path(raw_dir) if raw_dir else ROOT / "data" / "raw"
    values = json.loads((raw_dir / "series.json").read_text(encoding="utf-8"))["values"]
    daily = SL.load_daily(raw_dir / "daily_cascade.json", log=print)
    return values, daily


def settle_rows(rows, values, st, today=None):
    """用全部資料（現在）對答案：scenario_ledger.settle_asset，同一個函式（只結算資料已經到期的列）。"""
    g = A.Grid(values)
    series = A.build_series(g, values)
    tmap = {x["id"]: dict(x) for x in st.triggers if x["sid"] in series}
    today = today or dt.date.today()
    n = 0
    for r in rows:
        if r["status"] != SL.DONE and SL.settle_asset(r, g, series, tmap, [], today, st):
            n += 1
    return n, g.months[g.end]


def run(variant, overrides=None, toml_path=None, sdir=None, start="2005-01", end=None, step=1, jobs=None, out_dir=None, log=print):
    """重播一個 variant：每個 t 建一批 → 全部到期對答案 → 寫 rows／meta／score。回 meta。"""
    T0 = time.time()
    st, ov = variant_settings(overrides, toml_path, sdir)
    install(st)
    values, daily = load_inputs()
    g_full = A.Grid(values)
    last = g_full.months[g_full.end]
    end = end or SL._madd(last, -13)
    ts = months_between(start, end, step)
    key = model_key(st)
    cache = RDIR / "_cache" / f"S-{key}"
    out_dir = pathlib.Path(out_dir) if out_dir else RDIR / variant
    log(f"[replay] {variant}：設定 {st.version}（覆寫 {json.dumps(ov, ensure_ascii=False)}），{ts[0]}～{ts[-1]} 每 {step} 個月共 {len(ts)} 批；"
        f"模型快取 {cache.relative_to(ROOT) if cache.is_relative_to(ROOT) else cache}；資料到 {last}")
    _DATA.update(values=values, st=st, daily=daily, cache=cache)
    jobs = jobs or max(1, min(len(ts), (os.cpu_count() or 2) - 2))
    rows, errs, hits, secs = [], [], 0, []
    if jobs > 1:
        import multiprocessing as mp
        with mp.get_context("fork").Pool(jobs) as pool:
            for i, (t, rs, hit, sec, err) in enumerate(pool.imap(_worker, ts)):
                rows += rs
                hits += hit
                secs.append(sec)
                if err:
                    errs.append(f"{t}：{err}")
                if (i + 1) % 24 == 0 or i + 1 == len(ts):
                    log(f"[replay]   {i + 1}/{len(ts)} 批（{time.time() - T0:.0f} 秒）")
    else:
        for t in ts:
            t_, rs, hit, sec, err = _worker(t)
            rows += rs
            hits += hit
            secs.append(sec)
            if err:
                errs.append(f"{t}：{err}")
    for e in errs:
        log(f"[replay] 警告：{e}")
    t1 = time.time()
    n_set, data_end = settle_rows(rows, values, st)
    t2 = time.time()
    score = score_rows(rows)
    meta = dict(variant=variant, settings_version=st.version, overrides=ov, toml=str(toml_path) if toml_path else None,
                settings_dir=str(sdir) if sdir else None, methods=st.methods, start=ts[0], end=ts[-1], step=step, batches=len(ts),
                rows=len(rows), settled=n_set, data_end=data_end, errors=errs, cache=str(cache), cache_hits=hits, jobs=jobs,
                seconds=dict(total=round(time.time() - T0, 1), batches=round(t1 - T0, 1), settle=round(t2 - t1, 1),
                             per_batch_mean=round(float(np.mean(secs)), 2) if secs else None),
                created=dt.datetime.now().isoformat(timespec="seconds"))
    out_dir.mkdir(parents=True, exist_ok=True)
    _atomic_gz(out_dir / "rows.json.gz", rows)
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out_dir / "score.json").write_text(json.dumps(score, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    log(f"[replay] {variant}：{len(rows)} 列、結算 {n_set}；耗時 {meta['seconds']}（模型快取命中 {hits}/{len(ts)}）→ {out_dir}")
    log(format_score(variant, score))
    return meta


def load_rows(variant, base_dir=None):
    d = pathlib.Path(base_dir) if base_dir else RDIR
    return json.loads(gzip.decompress((d / variant / "rows.json.gz").read_bytes()))


# ───────────────────────── 成績 ─────────────────────────

def _period(rows, a, b):
    return [r for r in rows if r["status"] == SL.DONE and a <= r["start"] <= b]


def _blocks(rows):
    """區塊自助法的區塊：依起算月排序後每 BLOCK 個月一塊（回 [列的序號清單]）。"""
    ms = sorted({r["start"] for r in rows})
    pos = {m: i // BLOCK for i, m in enumerate(ms)}
    out = {}
    for i, r in enumerate(rows):
        out.setdefault(pos[r["start"]], []).append(i)
    return [out[k] for k in sorted(out)]


def _boot(blocks, stat, B=BOOT, seed=SEED):
    """移動區塊改成「整塊放回抽樣」：每次抽和原本一樣多的區塊（可重複），算 stat(序號清單)。回 (第 5, 第 95 百分位)。"""
    rng = random.Random(seed)
    k = len(blocks)
    vals = []
    for _ in range(B):
        idx = [i for _ in range(k) for i in blocks[rng.randrange(k)]]
        v = stat(idx)
        if v is not None and math.isfinite(v):
            vals.append(v)
    if len(vals) < B // 2:
        return None, None
    vals.sort()
    return round(vals[int(0.05 * len(vals))], 4), round(vals[min(len(vals) - 1, int(0.95 * len(vals)))], 4)


def _rpss(rows, idx, a="rps", b="rps_clim"):
    s1 = sum(rows[i][a] for i in idx)
    s2 = sum(rows[i][b] for i in idx)
    return 1 - s1 / s2 if s2 > 0 else None


def score_block(rows):
    """一組已結算列的成績：RPS、氣候 RPS、RPSS（＋區塊自助法 90% 區間）、80% 區間涵蓋率、方向命中率、有效樣本數。"""
    sc = [r for r in rows if r.get("rps") is not None and r.get("rps_clim") is not None]
    out = dict(n=len(rows), n_scored=len(sc), n_eff=round(sum(1 / r["h"] for r in sc), 1) if sc else 0)
    if sc:
        out.update(rps=round(sum(r["rps"] for r in sc) / len(sc), 4), rps_clim=round(sum(r["rps_clim"] for r in sc) / len(sc), 4),
                   rpss=round(_rpss(sc, range(len(sc))), 4))
        out["rpss_ci90"] = list(_boot(_blocks(sc), lambda idx: _rpss(sc, idx)))
    ib = [r for r in rows if r.get("in_band") in ("是", "否")]
    out["cov80"] = round(100 * sum(r["in_band"] == "是" for r in ib) / len(ib), 2) if ib else None
    dj = [r for r in rows if r.get("cp_j") in (SL.UP, SL.DOWN)]
    out["dir_n"] = len(dj)
    out["dir_hit"] = round(100 * sum(r["actual_cls"] == r["cp_j"] for r in dj) / len(dj), 2) if dj else None
    out["up_share"] = round(100 * sum(r["actual_cls"] == SL.UP for r in dj) / len(dj), 2) if dj else None   # 對照：一直猜漲在同一批列的命中率
    return out


def score_rows(rows, select=SELECT, confirm_start=CONFIRM_START):
    """選擇期（2005–2015）與確認期（2016 以後）各一份，另分 3／6／12 個月。"""
    out = {}
    for name, a, b in (("select", select[0], select[1]), ("confirm", confirm_start, "9999-12")):
        P = _period(rows, a, b)
        out[name] = dict(all=score_block(P), **{f"h{h}": score_block([r for r in P if r["h"] == h]) for h in SL.HORIZONS})
    return out


def _f(v, nd=4):
    return "—" if v is None else f"{v:.{nd}f}"


def format_score(variant, score):
    lines = [f"[replay] {variant} 成績"]
    for name, lab in (("select", "2005–2015（選擇期）"), ("confirm", "2016 以後（確認期）")):
        for k in ("all", "h3", "h6", "h12"):
            s = score[name][k]
            ci = s.get("rpss_ci90") or [None, None]
            lines.append(f"  {lab} {k:>3}：RPS {_f(s.get('rps'))}／氣候 {_f(s.get('rps_clim'))} → RPSS {_f(s.get('rpss'))} "
                         f"[{_f(ci[0])}, {_f(ci[1])}]；80% 涵蓋 {_f(s.get('cov80'), 1)}%；方向 {_f(s.get('dir_hit'), 1)}%（{s.get('dir_n')} 判，"
                         f"同列實際漲 {_f(s.get('up_share'), 1)}%）；n={s.get('n_scored')}、有效 {s.get('n_eff')}")
    return "\n".join(lines)


def compare(names, base=None, base_dir=None, period=None):
    """以 base（預設第一個）為基準，其他 variant 的成績與配對區塊自助法的 ΔRPSS（同一批起算月一起抽）。回 dict。"""
    base = base or names[0]
    R = {n: {r["id"]: r for r in load_rows(n, base_dir)} for n in names}
    out = dict(base=base, variants={})
    for name, a, b in (("select", SELECT[0], SELECT[1]), ("confirm", CONFIRM_START, "9999-12")):
        ids = sorted(set.intersection(*[{i for i, r in R[n].items() if r["status"] == SL.DONE and a <= r["start"] <= b
                                          and r.get("rps") is not None and r.get("rps_clim") is not None} for n in names]))
        rows_b = [R[base][i] for i in ids]
        blocks = _blocks(rows_b)
        for n in names:
            rows_n = [R[n][i] for i in ids]
            s = score_block([R[n][i] for i in R[n] if R[n][i]["status"] == SL.DONE and a <= R[n][i]["start"] <= b])
            d = None
            if n != base and ids:
                diff = lambda idx: _rpss(rows_n, idx) - _rpss(rows_b, idx)      # noqa: E731
                d = dict(drpss=round(diff(range(len(ids))), 4), ci90=list(_boot(blocks, diff)), n=len(ids))
            out["variants"].setdefault(n, {})[name] = dict(score=s, delta=d)
    out["decision"] = {n: decide(out["variants"][n], out["variants"][base]) for n in names if n != base}
    return out


def decide(v, b):
    """開啟準則（事前定好，2026-11-10 寫進程式與 README 後才跑全部重播）：
    1. 選擇期（2005–2015）ΔRPSS > 0 且配對區塊自助法 90% 區間下界 > 0；
    2. 選擇期 80% 涵蓋率和 80 的距離不比現行大（方法不動區間時兩者相等，算通過）；
    3. 確認期（2016 以後）ΔRPSS ≥ 0，且涵蓋率和 80 的距離不比現行大超過 1 個百分點（「沒有變差」）。
    三條都過 → 開啟；否則維持關閉、只記影子。"""
    s, c = v["select"], v["confirm"]
    gap = lambda x: abs(x["score"]["cov80"] - 80) if x["score"].get("cov80") is not None else None     # noqa: E731
    why = []
    ok1 = bool(s["delta"] and s["delta"]["drpss"] > 0 and s["delta"]["ci90"][0] is not None and s["delta"]["ci90"][0] > 0)
    why.append(f"選擇期 ΔRPSS {_f(s['delta'] and s['delta']['drpss'])}，90% 區間 {s['delta'] and s['delta']['ci90']}" + ("（過）" if ok1 else "（不過）"))
    gs, gb = gap(s), gap(b["select"])
    ok2 = gs is not None and gb is not None and gs <= gb + 1e-9
    why.append(f"選擇期涵蓋率 {s['score'].get('cov80')}%（現行 {b['select']['score'].get('cov80')}%）" + ("（過）" if ok2 else "（不過）"))
    gc, gbc = gap(c), gap(b["confirm"])
    ok3 = bool(c["delta"] and c["delta"]["drpss"] >= 0) and gc is not None and gbc is not None and gc <= gbc + 1.0
    why.append(f"確認期 ΔRPSS {_f(c['delta'] and c['delta']['drpss'])}、涵蓋率 {c['score'].get('cov80')}%（現行 {b['confirm']['score'].get('cov80')}%）"
               + ("（過）" if ok3 else "（不過）"))
    return dict(enable=ok1 and ok2 and ok3, checks=[ok1, ok2, ok3], why="；".join(why))


def format_compare(cmp_):
    lines = [f"[replay] 比較（基準 {cmp_['base']}）"]
    for name, lab in (("select", "2005–2015 選擇期"), ("confirm", "2016 以後 確認期")):
        lines.append(f"  {lab}")
        lines.append("    方法                      RPS     氣候RPS  RPSS    [90% 區間]          ΔRPSS   [90% 區間]          80%涵蓋  方向命中  n／有效")
        for n, v in cmp_["variants"].items():
            s, d = v[name]["score"], v[name]["delta"]
            ci = s.get("rpss_ci90") or [None, None]
            dd = f"{_f(d['drpss'])} [{_f(d['ci90'][0])}, {_f(d['ci90'][1])}]" if d else "—"
            lines.append(f"    {LABELS.get(n, n)[:22]:<24}{_f(s.get('rps'))}  {_f(s.get('rps_clim'))}  {_f(s.get('rpss'))} [{_f(ci[0])}, {_f(ci[1])}]  "
                         f"{dd:<26}{_f(s.get('cov80'), 1):>6}%  {_f(s.get('dir_hit'), 1):>6}%  {s.get('n_scored')}／{s.get('n_eff')}")
    for n, d in cmp_["decision"].items():
        lines.append(f"  決定 {LABELS.get(n, n)}：{'開啟' if d['enable'] else '維持關閉（只記影子）'}——{d['why']}")
    return "\n".join(lines)


def make_card(cmp_, metas):
    """網頁「方法成績」小卡（data/replay/methods_card.json；scenario_ledger.build 讀它）。數字＝確認期與選擇期分開、白話一句。"""
    rows = []
    for n, v in cmp_["variants"].items():
        rows.append(dict(key=n, name=LABELS.get(n, n), rpss_select=v["select"]["score"].get("rpss"), rpss_confirm=v["confirm"]["score"].get("rpss"),
                         cov_select=v["select"]["score"].get("cov80"), cov_confirm=v["confirm"]["score"].get("cov80"),
                         n_eff=round((v["select"]["score"].get("n_eff") or 0) + (v["confirm"]["score"].get("n_eff") or 0), 1),
                         enabled=(n == cmp_["base"]) if n == cmp_["base"] else bool(cmp_["decision"][n]["enable"])))
    on = [LABELS.get(n, n) for n, d in cmp_["decision"].items() if d["enable"]]
    b = cmp_["variants"][cmp_["base"]]["select"]["score"]
    lead = (f"把 {metas[cmp_['base']]['start']}～{metas[cmp_['base']]['end']} 每個月重新推演一次、到期對答案：綜合機率比「照歷史頻率猜」"
            + ("好一點" if (b.get("rpss") or 0) >= 0.005 else "還差一點" if (b.get("rpss") or 0) <= -0.005 else "差不多")
            + f"（2005–2015 的 RPSS {_f(b.get('rpss'), 3)}；> 0 才算比照歷史頻率猜好）。"
            + (f"採用：{'、'.join(on)}。" if on else "新方法都沒有通過事前定好的門檻，維持現行做法。"))
    return dict(title="方法成績", lead=lead, note="歷史重播，非實盤：每個月只用當時已知的資料重算，但用的是現在的歷史資料（不是當時的版本）。",
                period=dict(select=list(SELECT), confirm=[CONFIRM_START, metas[cmp_["base"]]["end"]]), rows=rows,
                created=dt.datetime.now().isoformat(timespec="seconds"))


# ───────────────────────── 偷看檢查 ─────────────────────────

def leakcheck(t, log=print):
    """t 月一批：原始資料 vs. 把 t 之後的月資料換成亂數、日線換成亂數 → 資產列的預測欄必須完全相同。"""
    st, _ov = variant_settings({"ledger": {"band_center": "normal"}, "vol": {"model": "garch"}})
    install(st)
    values, daily = load_inputs()
    rng = random.Random(1)
    junk = {sid: {m: (v * (0.2 + 3 * rng.random()) if m > t and v is not None else v) for m, v in d.items()} for sid, d in values.items()}
    for sid in list(junk)[:5]:
        junk[sid]["2099-01"] = 1.0
    djunk = {sid: (ds, [(c * (0.2 + 3 * rng.random()) if d[:7] > t else c) for d, c in zip(ds, cs)]) for sid, (ds, cs) in (daily or {}).items()}
    a, _h, s1 = batch_at(t, values, st, daily, None)
    SL._GARCH_FITS.clear()
    b, _h, s2 = batch_at(t, junk, st, djunk, None)
    keys = [k for k in SL.A_PRED if k not in ("created",)]
    diff = [(x["id"], k) for x, y in zip(a, b) for k in keys if x.get(k) != y.get(k)]
    ok = len(a) == len(b) > 0 and not diff
    log(f"[replay] 偷看檢查 {t}：{len(a)} 列，t 之後的月資料與日線換成亂數 → 預測欄差異 {len(diff)} 處（{s1:.0f}＋{s2:.0f} 秒）"
        + ("：PASS" if ok else f"：FAIL {diff[:5]}"))
    return ok


# ───────────────────────── 自我測試（封閉：合成資料、暫存目錄） ─────────────────────────

def _selftest():
    res = []

    def check(name, cond, info=""):
        res.append(bool(cond))
        print(("  PASS " if cond else "  FAIL ") + name + (f"  {info}" if info and not cond else ""))

    t0 = time.time()
    check("(a) --set 解析：數字、字串（有沒有引號都可以）、布林", parse_sets(["vol.model=garch", "ledger.flat_k=0.5", 'ledger.band_center="normal"', "model.boot=50"])
          == {"vol": {"model": "garch"}, "ledger": {"flat_k": 0.5, "band_center": "normal"}, "model": {"boot": 50}})
    try:
        parse_sets(["novalue"])
        bad = False
    except ValueError:
        bad = True
    check("(a) --set 格式錯 → ValueError", bad)
    vals = {"x": {"2005-01": 1.0, "2005-02": 2.0, "2005-03": 3.0}, "y": {"2005-03": 5.0}}
    check("(b) 時點截斷：只留 ≤ t 的月份", truncate(vals, "2005-02") == {"x": {"2005-01": 1.0, "2005-02": 2.0}, "y": {}})
    check("(b) 月份序列：起訖含、每 3 個月", months_between("2005-01", "2005-10", 3) == ["2005-01", "2005-04", "2005-07", "2005-10"]
          and _month_end("2005-02") == dt.date(2005, 2, 28) and _month_end("2005-12") == dt.date(2005, 12, 31))
    # 成績：合成列（綜合機率＝氣候 → RPSS 0；完美 → 1）
    mk = lambda i, rps, clim, inb, cj, act, h=3: dict(id=f"r{i}", status=SL.DONE, start=SL._madd("2005-01", i // 3), h=h, rps=rps, rps_clim=clim,   # noqa: E731
                                                      in_band=inb, cp_j=cj, actual_cls=act)
    rows = [mk(i, 0.2, 0.2, "是" if i % 5 else "否", SL.UP, SL.UP if i % 2 else SL.DOWN) for i in range(120)]
    s = score_block(rows)
    check("(c) 成績：RPS＝氣候 → RPSS 0、區間包含 0；涵蓋率 80%；方向命中 50%；有效樣本＝Σ1/h",
          s["rpss"] == 0 and s["rpss_ci90"][0] <= 0 <= s["rpss_ci90"][1] and s["cov80"] == 80.0 and s["dir_hit"] == 50.0 and s["n_eff"] == 40.0, str(s))
    rows2 = [dict(r, rps=0.1) for r in rows]
    s2 = score_block(rows2)
    check("(c) RPS 減半 → RPSS 0.5、自助法區間退化成一點（每列一樣）", s2["rpss"] == 0.5 and s2["rpss_ci90"] == [0.5, 0.5], str(s2))
    noisy = [dict(r, rps=0.2 + (0.05 if i % 7 == 0 else -0.01)) for i, r in enumerate(rows)]
    blocks = _blocks(noisy)
    check("(c) 區塊：12 個起算月一塊（40 個月 → 4 塊）、每列只出現一次",
          len(blocks) == 4 and sorted(i for b in blocks for i in b) == list(range(120)))
    lo, hi = _boot(blocks, lambda idx: _rpss(noisy, idx))
    check("(c) 自助法區間包住點估計、決定性（同一個種子結果相同）", lo <= _rpss(noisy, range(120)) <= hi and (lo, hi) == _boot(blocks, lambda idx: _rpss(noisy, idx)))
    # 開啟準則
    sc = lambda rpss, cov: dict(rpss=rpss, cov80=cov)                       # noqa: E731
    vb = dict(select=dict(score=sc(0.01, 72.0), delta=None), confirm=dict(score=sc(0.0, 70.0), delta=None))
    good = dict(select=dict(score=sc(0.03, 76.0), delta=dict(drpss=0.02, ci90=[0.005, 0.03])), confirm=dict(score=sc(0.01, 71.0), delta=dict(drpss=0.01, ci90=[-0.01, 0.02])))
    check("(d) 準則：選擇期提升且下界 > 0、涵蓋率更近 80、確認期沒變差 → 開啟", decide(good, vb)["enable"])
    for nm, v in (("下界 ≤ 0", dict(good, select=dict(good["select"], delta=dict(drpss=0.02, ci90=[-0.001, 0.03])))),
                  ("涵蓋率變遠", dict(good, select=dict(good["select"], score=sc(0.03, 90.0)))),
                  ("確認期變差", dict(good, confirm=dict(good["confirm"], delta=dict(drpss=-0.001, ci90=[-0.01, 0.0])))),
                  ("確認期涵蓋率變遠 > 1 點", dict(good, confirm=dict(good["confirm"], score=sc(0.01, 67.0))))):
        check(f"(d) 準則：{nm} → 不開", not decide(v, vb)["enable"])
    same_cov = dict(good, select=dict(good["select"], score=sc(0.03, 72.0)))
    check("(d) 準則：方法不動區間（涵蓋率相等）算通過第 2 條", decide(same_cov, vb)["checks"][1])
    # variant 設定：AI 關閉、覆寫驗證、模型快取鍵不受帳本規則影響
    st0, _ = variant_settings()
    st1, _ = variant_settings({"ledger": {"band_center": "normal"}, "vol": {"model": "garch"}})
    st2, _ = variant_settings({"ledger": {"flat_k": 0.5}})
    st3, _ = variant_settings({"model": {"lambda": 30.0}})
    check("(e) variant：AI 判讀面與時事分析一律關閉；方法開關進 st.methods、換版本號",
          not st0.ai_face["enabled"] and not st1.news_events["enabled"] and st1.methods == {"band_center": "normal", "vol": "garch"}
          and st0.methods == ST.METHOD_DEFAULTS and st1.version != st0.version)
    check("(e) 模型快取鍵：只改帳本規則或方法開關 → 同一個；改 [model] → 不同",
          model_key(st0) == model_key(st1) == model_key(st2) != model_key(st3))
    try:
        variant_settings({"vol": {"model": "egarch"}})
        bad = False
    except ValueError as e:
        bad = "[vol].model" in str(e)
    check("(e) 覆寫錯誤（不認得的值）→ ValueError 指出鍵", bad)
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td) / "o.toml"
        p.write_text('[ledger]\nband_center = "normal"\n', encoding="utf-8")
        st4, ov4 = variant_settings({"vol": {"model": "garch"}}, toml_path=p)
        check("(e) TOML 覆寫檔＋dict 覆寫合併", st4.methods == {"band_center": "normal", "vol": "garch"} and ov4 == {"ledger": {"band_center": "normal"}, "vol": {"model": "garch"}})
    # 合成世界的一批：make_batch 用 variant 設定（帳本同一個函式）；t 之後的資料換成垃圾 → 預測欄不變（偷看檢查的封閉版）
    months, arr, series = SL._synth_world()
    E = 300
    base_st = ST._ACTIVE
    try:
        install(st1)
        trig = PB._triggers(series)
        tmap = {x["id"]: x for x in trig}
        S = SL._synth_scen(months[E])
        g = SL._G(months, {k: v.copy() for k, v in arr.items()}, E)
        junk = {k: v.copy() for k, v in arr.items()}
        for k in junk:
            junk[k][E + 1:] *= 3.0
        gj = SL._G(months, junk, len(months) - 1)
        gj.end = E
        a = SL.make_batch(g, series, S, tmap, dt.date(2020, 1, 1), log=_q)[1]
        SL._GARCH_FITS.clear()
        b = SL.make_batch(gj, series, S, tmap, dt.date(2020, 1, 1), log=_q)[1]
        check("(f) 合成一批（中位數中心＋GARCH）：t 之後的資料換成垃圾 → 每一列的預測欄完全相同",
              len(a) == 9 and all(x.get(k) == y.get(k) for x, y in zip(a, b) for k in SL.A_PRED), str([(x["id"], k) for x, y in zip(a, b) for k in SL.A_PRED if x.get(k) != y.get(k)][:3]))
        check("(f) 這一批照 variant 的方法：vol_model＝garch（月報酬 GARCH）、持平帶中心＝歷史中位數",
              all(r["vol_model"] == "garch" and r["band_c"] == r["sh_med"] and r["sigma"] == r["sh_sig_garch"] for r in a), str([(r["vol_model"], r["band_c"], r["sh_med"]) for r in a[:2]]))
    finally:
        ST._ACTIVE = base_st
    print(f"（{time.time() - t0:.1f} 秒）")
    n_bad = res.count(False)
    print(f"REPLAY SELF-TEST {'PASSED' if not n_bad else 'FAILED'}（{len(res)} 項" + (f"，{n_bad} 項失敗" if n_bad else "") + "）")
    return not n_bad


def main(argv=None):
    p = argparse.ArgumentParser(description="沙盤推演的歷史重播（walk-forward）")
    p.add_argument("--variant", help="方法名稱（輸出到 data/replay/<名稱>/）")
    p.add_argument("--set", action="append", default=[], metavar="區塊.鍵=值", help="覆寫設定（可重複），例 vol.model=garch")
    p.add_argument("--toml", help="覆寫設定的 TOML 檔（和 scenario.toml 同樣的區塊）")
    p.add_argument("--settings-dir", help="另一份 settings/ 目錄（要改知識庫時用）")
    p.add_argument("--start", default=SELECT[0])
    p.add_argument("--end", default=None, help="最後一個起算月（預設＝資料最後一個完整月往前 13 個月，三個期間都能結算）")
    p.add_argument("--step", type=int, default=1, help="每幾個月一批（先抽樣跑通可以用 3）")
    p.add_argument("--jobs", type=int, default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--compare", help="逗號分隔的 variant 名稱；第一個是基準")
    p.add_argument("--card", action="store_true", help="和 --compare 一起：寫網頁「方法成績」卡（data/replay/methods_card.json）")
    p.add_argument("--leakcheck", metavar="YYYY-MM")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args(argv)
    try:
        sys.stdout.reconfigure(line_buffering=True)     # 導到檔案時也逐行寫出（看得到進度）
    except (AttributeError, ValueError):
        pass
    if a.selftest:
        return 0 if _selftest() else 1
    if a.leakcheck:
        return 0 if leakcheck(a.leakcheck) else 1
    if a.compare:
        names = [x.strip() for x in a.compare.split(",") if x.strip()]
        cmp_ = compare(names)
        print(format_compare(cmp_))
        RDIR.mkdir(parents=True, exist_ok=True)
        (RDIR / "compare.json").write_text(json.dumps(cmp_, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        if a.card:
            metas = {n: json.loads((RDIR / n / "meta.json").read_text(encoding="utf-8")) for n in names}
            card = make_card(cmp_, metas)
            (RDIR / SL.METHODS_CARD).write_text(json.dumps(card, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(f"[replay] 方法成績卡 → {RDIR / SL.METHODS_CARD}")
        return 0
    if not a.variant:
        p.error("要給 --variant、--compare、--leakcheck 或 --selftest")
    run(a.variant, overrides=parse_sets(a.set), toml_path=a.toml, sdir=a.settings_dir, start=a.start, end=a.end, step=a.step, jobs=a.jobs, out_dir=a.out)
    return 0


THREAD_ENV = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")

if __name__ == "__main__":
    # 平行重播時每個行程只用一條 BLAS 執行緒（否則 10 個行程各開 12 條，互相搶 CPU，實測每批從 20 秒變 130 秒）；numpy 載入後才設沒有用，所以重新執行一次
    if any(os.environ.get(k) != "1" for k in THREAD_ENV):
        os.environ.update({k: "1" for k in THREAD_ENV})
        os.execv(sys.executable, [sys.executable, "-m", "gfd.replay"] + sys.argv[1:])
    sys.exit(main())
