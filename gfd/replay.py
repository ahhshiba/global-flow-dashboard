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
import shutil
import sys
import tempfile
import time
import tomllib

import numpy as np

from . import analysis as A
from . import chains as CH
from . import facecorr as FCR
from . import hmm as HMM
from . import playbook as PB
from . import rangerisk as RR
from . import scenario as SC
from . import scenario_ledger as SL
from . import settings as ST
from . import shrink as SHR
from . import targets as TG
from . import vixterm as VT

ROOT = pathlib.Path(__file__).resolve().parent.parent
RDIR = ROOT / "data" / "replay"
CACHE_V = "r1"
SELECT = ("2005-01", "2015-12")        # 比較與選擇（可以看很多次）
CONFIRM_START = "2016-01"              # 確認期：只在最後看一次，不得拿它調參
BOOT = 2000
BLOCK = 12                             # 區塊自助法：以「起算月」為單位，12 個月一塊（同一塊內 31 資產 × 3 期間一起抽）
SEED = 20261110
S_KEYS = ("asof", "assets", "paths", "wave", "within")
LABELS = {"base": "現行（中心 0、歷史波動）", "normal": "持平帶以歷史中位數為中心", "garch": "GARCH(1,1) 波動", "both": "中位數中心＋GARCH",
          "vix": "VIX 期限結構與 VRP 訊號", "hmm": "市場狀態面（HMM）投票", "pca": "獨立資訊投票權重", "p2all": "第二期過關者合併",
          "shrink": "綜合機率往歷史頻率收縮", "range": "可能範圍＋風險高低（第五期，五個區間方法的影子）"}
VIX_TRIGGERS = ROOT / "research" / "variants" / "vix_triggers.toml"   # 第二期 VIX 期限結構／VRP 的觸發訊號（預設不在 settings/，--add-triggers 疊上去）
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


def model_key(st, data=""):
    """沙盤推演模型（S）的快取鍵：只和 [model]、[chain]、知識庫、模型程式本身與輸入資料內容（data＝data_sha）有關（帳本規則、方法開關不影響 S）。"""
    src = "".join((ROOT / "gfd" / f).read_text(encoding="utf-8") for f in ("scenario.py", "playbook.py", "chains.py", "targets.py", "analysis.py", "config.py", "vixterm.py"))
    blob = json.dumps(dict(v=CACHE_V, model=st.model, chain=st.chain, knowledge=st.norm["knowledge"], data=data), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256((blob + src).encode("utf-8")).hexdigest()[:12]


def data_sha(st, raw_dir=None):
    """輸入資料的內容雜湊（模型快取鍵的一部分，2026-11-10 第一期驗收者發現：資料更新後不能再用舊快取）：series.json；
    觸發訊號用到 VIX 期限結構／VRP 時再加 vix_term.json 與 daily_cascade.json（VRP 的原料）。"""
    raw_dir = pathlib.Path(raw_dir) if raw_dir else ROOT / "data" / "raw"
    h = hashlib.sha256((raw_dir / "series.json").read_bytes())
    if VT.needed(st):
        for f in (VT.TERM_FILE, "daily_cascade.json"):
            p = raw_dir / f
            h.update(p.read_bytes() if p.exists() else b"-")
    return h.hexdigest()[:12]


def with_triggers(extra, sdir=None):
    """把額外的觸發訊號（[[trigger]] 的 TOML 檔）接在一份 settings 的 triggers.toml 後面（順序＝模型欄位順序，接在最後），
    寫到暫存目錄（<暫存>/settings/），回傳那個 settings 目錄。不碰 settings/。"""
    src = pathlib.Path(sdir) if sdir else ROOT / "settings"
    td = pathlib.Path(tempfile.mkdtemp(prefix="gfd_replay_settings_")) / "settings"
    shutil.copytree(src, td)
    tp = td / "knowledge" / "triggers.toml"
    tp.write_text(tp.read_text(encoding="utf-8").rstrip("\n") + "\n\n" + pathlib.Path(extra).read_text(encoding="utf-8"), encoding="utf-8")
    return td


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


def batch_at(t, values, st, daily, cache_dir=None, face_hist=None, shr_hist=None, rng_hist=None):
    """t 月一批：資產列（make_batch，和正式排程同一個函式；AI 關閉）。回 (列, 是否用了快取, 秒數)。
    face_hist＝各面訊號的歷史（獨立資訊權重；make_batch 只用起算月 < t 的列）；shr_hist＝收縮的歷史（shrink.History；只用到期月 ≤ t 的列）。"""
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
    _b, arows, _e = SL.make_batch(g, series, S, tmap, _month_end(t), log=_q, lowbase_fn=lowbase_fn, daily=daily, face_hist=face_hist,
                                 shr_hist=shr_hist, rng_hist=rng_hist)
    return arows, hit, time.time() - t0


def _worker(t):
    d = _DATA
    try:
        rows, hit, sec = batch_at(t, d["values"], d["st"], d["daily"], d["cache"], d.get("face_hist"), d.get("shr_hist"), d.get("rng_hist"))
        return t, rows, hit, sec, None
    except Exception as e:                      # noqa: BLE001
        import traceback
        return t, [], False, 0.0, f"{type(e).__name__}: {e} ⏎ " + " ⏎ ".join(traceback.format_exc().strip().splitlines()[-4:])


def load_inputs(raw_dir=None, st=None):
    """月資料（＋生效設定用到時的 VIX 期限結構／VRP 原料，vixterm.augment）與日線。"""
    raw_dir = pathlib.Path(raw_dir) if raw_dir else ROOT / "data" / "raw"
    values = VT.augment(json.loads((raw_dir / "series.json").read_text(encoding="utf-8"))["values"], st or ST.cur(), raw_dir=raw_dir)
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


def shr_history(values, path=None, log=print):
    """收縮的歷史（第四期）：重播 base 的列（預設 data/replay/base/rows.json.gz；列裡沒有氣候機率時用現在的資料重算，仍是時點資料）。"""
    g = A.Grid(values)
    series = A.build_series(g, values)
    H, warn = SHR.load(pathlib.Path(path) if path else RDIR / "base" / "rows.json.gz", clim_fn=SL.clim_fn(g, series), log=log)
    return H, warn


def run(variant, overrides=None, toml_path=None, sdir=None, start="2005-01", end=None, step=1, jobs=None, out_dir=None, log=print, add_triggers=None, signals=None,
        shr_hist_path=None):
    """重播一個 variant：每個 t 建一批 → 全部到期對答案 → 寫 rows／meta／score。回 meta。
    add_triggers＝額外觸發訊號的 TOML（接在 triggers.toml 後面）；signals＝各面訊號歷史檔（預設 data/replay/face_signals.json.gz，沒有就不算權重）。"""
    T0 = time.time()
    sdir_eff = with_triggers(add_triggers, sdir) if add_triggers else sdir
    try:
        st, ov = variant_settings(overrides, toml_path, sdir_eff)
    finally:
        if add_triggers:
            shutil.rmtree(pathlib.Path(sdir_eff).parent, ignore_errors=True)
    install(st)
    values, daily = load_inputs(st=st)
    sig_path = pathlib.Path(signals) if signals else FCR.SIG_FILE
    face_hist = FCR.load(sig_path, log=log) if sig_path.exists() else None
    if st.methods.get("vote_w") == "pca" and not face_hist:
        raise ValueError(f"[vote].weighting＝pca 要先有各面訊號的歷史（{sig_path}；python3 -m gfd.replay --signals base）")
    shr_hist, shr_warn = shr_history(values, shr_hist_path, log=log)
    if st.methods.get("shrink") == "adaptive" and shr_warn:
        raise ValueError(f"[shrink].mode＝adaptive 要先有 base 的重播列：{shr_warn}")
    log(f"[replay] 收縮的歷史：{shr_hist.source}")
    rng_hist, _rw = RR.load(pathlib.Path(shr_hist_path) if shr_hist_path else RDIR / "base" / "rows.json.gz", log=log)   # 第五期：區間校準（E）的歷史（同一份 base 的列）
    log(f"[replay] 區間校準的歷史：{rng_hist.source}")
    g_full = A.Grid(values)
    last = g_full.months[g_full.end]
    end = end or SL._madd(last, -13)
    ts = months_between(start, end, step)
    key = model_key(st, data_sha(st))
    cache = RDIR / "_cache" / f"S-{key}"
    out_dir = pathlib.Path(out_dir) if out_dir else RDIR / variant
    log(f"[replay] {variant}：設定 {st.version}（覆寫 {json.dumps(ov, ensure_ascii=False)}），{ts[0]}～{ts[-1]} 每 {step} 個月共 {len(ts)} 批；"
        f"模型快取 {cache.relative_to(ROOT) if cache.is_relative_to(ROOT) else cache}；資料到 {last}")
    _DATA.update(values=values, st=st, daily=daily, cache=cache, face_hist=face_hist, shr_hist=shr_hist, rng_hist=rng_hist)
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
                add_triggers=str(add_triggers) if add_triggers else None, signals=str(sig_path) if face_hist else None, shr_hist=shr_hist.source,
                rng_hist=rng_hist.source,
                n_triggers=len(st.triggers),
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


def _blocks(rows, block=BLOCK):
    """區塊自助法的區塊：依起算月排序後每 block 個月一塊（回 [列的序號清單]）。"""
    ms = sorted({r["start"] for r in rows})
    pos = {m: i // block for i, m in enumerate(ms)}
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
    if "shrink" in names and base != "shrink":                          # 第四期：收縮用自己事前定好的準則（decide_shrink），不用 decide
        sc_ = shrink_compare(base, "shrink", base_dir)
        out["decision"]["shrink"] = sc_["decision"]
        out["shrink"] = sc_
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


# ───────────────────────── 第四期：綜合機率往氣候基準收縮的開啟準則（事前定好） ─────────────────────────

SHR_SEEDS = (SEED, SEED + 1, SEED + 2, SEED + 3)     # 4 個亂數種子
SHR_BLOCKS = (12, 24)                                # 區塊長度（起算月）
SHR_DIR_TOL = 1.0                                    # 方向命中率最多可以比現行低幾個百分點


def shrink_compare(base="base", name="shrink", base_dir=None):
    """收縮（name）對現行（base）的成對比較：兩段（選擇期、確認期）各自的 ΔRPSS 點估計，與 4 個種子 × 區塊 12／24 個月共 8 種設定的
    配對區塊自助法 90% 區間（同一批 id、同一批起算月一起抽，各 BOOT 次）；成績（score_block）。回 dict(select=…, confirm=…, decision=…)。"""
    R = {n: {r["id"]: r for r in load_rows(n, base_dir)} for n in (base, name)}
    out = {}
    for per, a, b in (("select", SELECT[0], SELECT[1]), ("confirm", CONFIRM_START, "9999-12")):
        ids = sorted(set.intersection(*[{i for i, r in R[n].items() if r["status"] == SL.DONE and a <= r["start"] <= b
                                          and r.get("rps") is not None and r.get("rps_clim") is not None} for n in (base, name)]))
        rb, rn = [R[base][i] for i in ids], [R[name][i] for i in ids]
        diff = lambda idx: _rpss(rn, idx) - _rpss(rb, idx)                 # noqa: E731
        grid = []
        for blk in SHR_BLOCKS:
            bl = _blocks(rb, blk)
            for sd in SHR_SEEDS:
                lo, hi = _boot(bl, diff, seed=sd)
                grid.append(dict(seed=sd, block=blk, lo=lo, hi=hi))
        sc = {n: score_block([r for r in R[n].values() if r["status"] == SL.DONE and a <= r["start"] <= b]) for n in (base, name)}
        out[per] = dict(n=len(ids), drpss=round(diff(range(len(ids))), 4) if ids else None, grid=grid, score=sc[name], score_base=sc[base])
    out["decision"] = decide_shrink(out)
    return out


def decide_shrink(c):
    """收縮的開啟準則（2026-11-10 事前定好：先 commit 進程式與 README，之後才跑重播；看到結果後不得再改）。對現行的成對 ΔRPSS：
    1. 選擇期（2005–2015）與確認期（2016 以後）兩段，主要設定（種子 SEED、區塊 12 個月）的 90% 區間下界都 > 0；
    2. 4 個種子 × 區塊 12 與 24 個月共 8 種設定，兩段的下界每一個都 > 0；
    3. 方向命中率（綜合機率判漲／跌的列裡判對的比例）兩段都不比現行低超過 1 個百分點（收縮後沒有任何漲／跌判斷＝算不出來＝不過）。
    三條都過 → 開啟；否則維持關閉、只記影子。"""
    why, oks = [], []
    lo_ok = lambda x: x["lo"] is not None and x["lo"] > 0                 # noqa: E731
    main = {p: next(x for x in c[p]["grid"] if x["seed"] == SEED and x["block"] == BLOCK) for p in ("select", "confirm")}
    ok1 = all(lo_ok(main[p]) for p in main)
    why.append("主要設定下界：選擇期 " + _f(main["select"]["lo"]) + "、確認期 " + _f(main["confirm"]["lo"]) + ("（過）" if ok1 else "（不過）"))
    bad = [f"{p} 種子 {x['seed']} 區塊 {x['block']}：{_f(x['lo'])}" for p in ("select", "confirm") for x in c[p]["grid"] if not lo_ok(x)]
    ok2 = not bad
    why.append(f"8 種設定 × 兩段：下界 ≤ 0 的有 {len(bad)} 個" + (f"（{'；'.join(bad[:6])}{'…' if len(bad) > 6 else ''}）" if bad else "") + ("（過）" if ok2 else "（不過）"))
    ok3 = True
    for p in ("select", "confirm"):
        dn, db = c[p]["score"].get("dir_hit"), c[p]["score_base"].get("dir_hit")
        okp = dn is not None and db is not None and dn >= db - SHR_DIR_TOL
        ok3 = ok3 and okp
        why.append(f"{'選擇期' if p == 'select' else '確認期'}方向命中 {_f(dn, 1)}%（現行 {_f(db, 1)}%）" + ("（過）" if okp else "（不過）"))
    oks = [ok1, ok2, ok3]
    return dict(enable=all(oks), checks=oks, why="；".join(why))


def _shr_fixed(rows, w):
    """資訊用（不進準則）：固定 w 的收縮（用每一列記下的收縮前機率與氣候機率重算）→ 只換 rps 與 cp_j 的列。"""
    out = []
    for r in rows:
        cp = SHR.mix(SHR.raw_cp(r), SHR.clim_of(r), w)
        out.append(dict(r, rps=SL.rps3(cp, r.get("actual_cls")) if cp else None, cp_j=SL.pjudge(cp)))
    return out


def shrink_report(base="base", name="shrink", base_dir=None, sc=None):
    """回報與網頁用的摘要（不影響開關）：收縮後對氣候基準的 RPSS 與區間、w 的時間序列摘要、判斷分布（現行 vs 收縮）、
    命中率與「一直猜最常見類別」對照、固定 w＝0.5／1 的資訊用成績（w＝1 的 RPSS 必為 0，當檢查）。"""
    sc = sc or shrink_compare(base, name, base_dir)
    Rb, Rn = load_rows(base, base_dir), load_rows(name, base_dir)
    out = dict(decision=sc["decision"], periods={})
    wm = {}
    for r in Rn:
        wm.setdefault(r["h"], {})[r["start"]] = (r.get("sh_w_shr"), str(r.get("sh_wn_shr") or "").startswith("依 "))
    wsum = {}
    for h, d in sorted(wm.items()):
        ms = sorted(d)
        est = [d[m][0] for m in ms if d[m][1]]
        sel = [d[m][0] for m in ms if d[m][1] and m <= SELECT[1]]
        con = [d[m][0] for m in ms if d[m][1] and m >= CONFIRM_START]
        med = lambda v: round(float(np.median(v)), 3) if v else None      # noqa: E731
        wsum[str(h)] = dict(first_est=next((m for m in ms if d[m][1]), None), n_default=sum(not d[m][1] for m in ms), median=med(est),
                            median_select=med(sel), median_confirm=med(con), last=ms[-1], last_w=d[ms[-1]][0],
                            share_ge_09=round(100 * sum(x >= 0.9 for x in est) / len(est), 1) if est else None, min=min(est) if est else None,
                            max=max(est) if est else None)
    out["w"] = wsum
    near1 = all(v["median"] is not None and v["median"] >= 0.9 for v in wsum.values())
    out["w_near_1"] = near1
    for per, a, b in (("select", SELECT[0], SELECT[1]), ("confirm", CONFIRM_START, "9999-12")):
        Pb, Pn = _period(Rb, a, b), _period(Rn, a, b)
        dist = lambda P: {c: round(100 * sum(r.get("cp_j") == c for r in P) / len(P), 1) for c in (SL.UP, SL.FLAT, SL.DOWN, SL.NONE)} if P else {}   # noqa: E731
        acc = lambda P: round(100 * sum(r.get("cp_j") == r.get("actual_cls") for r in P if r.get("cp_j") in SL.CLASSES) / max(1, sum(r.get("cp_j") in SL.CLASSES for r in P)), 1)  # noqa: E731
        act = {c: sum(r.get("actual_cls") == c for r in Pb) for c in SL.CLASSES}
        top = max(act, key=act.get)
        s_n = sc[per]["score"]
        info = {}
        idsb = {r["id"]: r for r in Pb}
        for w in (0.5, 1.0):
            fx = [r for r in _shr_fixed(Pn, w) if r.get("rps") is not None and r.get("rps_clim") is not None and r["id"] in idsb and idsb[r["id"]].get("rps") is not None]
            rb_ = [idsb[r["id"]] for r in fx]
            bl = _blocks(rb_)
            d = lambda idx: _rpss(fx, idx) - _rpss(rb_, idx)               # noqa: E731
            info[f"w{w:g}"] = dict(rpss=round(_rpss(fx, range(len(fx))), 4) if fx else None, drpss=round(d(range(len(fx))), 4) if fx else None,
                                   ci90=list(_boot(bl, d)) if fx else None, dist=dist(fx))
        out["periods"][per] = dict(rpss=s_n.get("rpss"), rpss_ci90=s_n.get("rpss_ci90"), rpss_base=sc[per]["score_base"].get("rpss"),
                                   drpss=sc[per]["drpss"], grid=sc[per]["grid"], dir_hit=s_n.get("dir_hit"), dir_hit_base=sc[per]["score_base"].get("dir_hit"),
                                   dist_base=dist(Pb), dist_shrink=dist(Pn), acc_base=acc(Pb), acc_shrink=acc(Pn),
                                   most_common=top, acc_most_common=round(100 * act[top] / max(1, sum(act.values())), 1), cov80=s_n.get("cov80"),
                                   n=len(Pn), info=info)
    s, c = out["periods"]["select"], out["periods"]["confirm"]
    info_lo = [p["rpss_ci90"][0] for p in (s, c) if p.get("rpss_ci90")]
    out["has_info"] = bool(info_lo) and len(info_lo) == 2 and all(x is not None and x > 0 for x in info_lo)
    return out


def shrink_text(rep):
    """網頁卡片的一句話（白話、數字先）：收縮後對「照歷史頻率猜」的成績、w、有沒有氣候基準以外的資訊、決定。"""
    s, c = rep["periods"]["select"], rep["periods"]["confirm"]
    wm = [v["median"] for v in rep["w"].values() if v["median"] is not None]
    wl = [v["last_w"] for v in rep["w"].values()]
    ci = lambda p: f"{p['rpss']:+.3f}（90% 區間 {p['rpss_ci90'][0]:+.3f}～{p['rpss_ci90'][1]:+.3f}）"   # noqa: E731
    t = (f"往歷史頻率收縮：w 中位數 {min(wm):.2f}～{max(wm):.2f}（最近一個月 {min(wl):.2f}～{max(wl):.2f}），收縮後比「照歷史頻率猜」{ci(s)}／{ci(c)}。")
    if rep["w_near_1"]:
        t += "w 長期貼近 1：四面目前沒有量得到的額外資訊，綜合機率等於照歷史頻率猜。"
    elif rep["has_info"]:
        t += "兩段的下界都 > 0：模型有氣候基準以外的資訊。"
    else:
        t += "區間含 0 或以下：量不到氣候基準以外的資訊。"
    t += "採用（事前定好的門檻全過）。" if rep["decision"]["enable"] else "沒有通過事前定好的門檻，只記錄、不採用。"
    return t


def format_shrink(rep):
    lines = ["[replay] 收縮（第四期）"]
    for per, lab in (("select", "選擇期 2005–2015"), ("confirm", "確認期 2016+")):
        p = rep["periods"][per]
        lines.append(f"  {lab}：收縮後 RPSS 對氣候 {_f(p['rpss'])} {p['rpss_ci90']}（現行 {_f(p['rpss_base'])}）；ΔRPSS {_f(p['drpss'])}；方向命中 {_f(p['dir_hit'], 1)}%（現行 {_f(p['dir_hit_base'], 1)}%）")
        lines.append("    8 種設定的下界：" + "、".join(f"種子{x['seed'] - SEED}/區塊{x['block']} {_f(x['lo'])}" for x in p["grid"]))
        lines.append(f"    判斷分布 現行 {p['dist_base']} → 收縮 {p['dist_shrink']}；命中率（三類）現行 {p['acc_base']}%、收縮 {p['acc_shrink']}%、一直猜{p['most_common']} {p['acc_most_common']}%")
        lines.append("    資訊用：" + "；".join(f"{k} RPSS {_f(v['rpss'])} ΔRPSS {_f(v['drpss'])} {v['ci90']}" for k, v in p["info"].items()))
    for h, v in rep["w"].items():
        lines.append(f"  w（{h} 個月）：中位數 {v['median']}（選擇期 {v['median_select']}、確認期 {v['median_confirm']}）、範圍 {v['min']}～{v['max']}、≥0.9 佔 {v['share_ge_09']}%、"
                     f"最後一個月 {v['last']} {v['last_w']}；0.5（歷史不足）{v['n_default']} 個月，第一次估計 {v['first_est']}")
    lines.append(f"  決定：{'開啟' if rep['decision']['enable'] else '維持關閉（只記影子）'}——{rep['decision']['why']}")
    lines.append(f"  網頁一句話：{shrink_text(rep)}")
    return "\n".join(lines)


# ───────────────────────── 第五期：可能範圍＋風險高低的評分與開啟準則（事前定好） ─────────────────────────

RNG_SEEDS, RNG_BLOCKS = SHR_SEEDS, SHR_BLOCKS          # 4 個種子 × 區塊 12／24 個月（和第四期相同）
RNG_COV = (75.0, 85.0)                                 # 兩段的 80% 涵蓋率都要在這個範圍（含端點）
RNG_CANDS = ("A", "C", "D", "E")                       # 和基準 B 比的候選
PERIODS = (("select", SELECT[0], SELECT[1]), ("confirm", CONFIRM_START, "9999-12"))


def _boot_vec(k, stat, B=BOOT, seed=SEED):
    """和 _boot 同一套抽樣（同一個亂數序列：每次抽 k 個區塊、可重複），但 stat 吃「每個區塊被抽到幾次」的權重向量（可加總的統計量用區塊加總算，快很多）。
    回 (第 5, 第 95 百分位)；有效值不到一半 → (None, None)。自我測試檢查和 _boot 結果相同。"""
    rng = random.Random(seed)
    vals = []
    for _ in range(B):
        w = np.bincount([rng.randrange(k) for _ in range(k)], minlength=k).astype(float)
        v = stat(w)
        if v is not None and math.isfinite(v):
            vals.append(v)
    if len(vals) < B // 2:
        return None, None
    vals.sort()
    return round(vals[int(0.05 * len(vals))], 4), round(vals[min(len(vals) - 1, int(0.95 * len(vals)))], 4)


def _bsum(rows, blocks, f):
    """每個區塊的 Σf(列)（f 回 None 的列算 0）→ np.array。"""
    return np.array([sum((f(rows[i]) or 0.0) for i in b) for b in blocks], float)


def _q4(r, m):
    return tuple(r.get(f"sh_q{q}_{m.lower()}") for q in RR.QS)


def range_rows(rows, a, b):
    """已結算、五個方法的分位數都有、有歷史 σ_h 的列（同一批列比較五個方法）。"""
    return [r for r in rows if r["status"] == SL.DONE and a <= r["start"] <= b and r.get("actual") is not None and r.get("sh_sig_hist")
            and all(x is not None for m in RR.METHODS for x in _q4(r, m))]


def _isn(r, m, alpha=0.2):
    q = _q4(r, m)
    lo, hi = (q[0], q[3]) if alpha == 0.2 else (q[1], q[2])
    return RR.interval_score(lo, hi, r["actual"], alpha) / r["sh_sig_hist"]


def _event(r):
    """風險事件：實際報酬落在無條件 80% 區間（B）之外。"""
    return r["actual"] < r["sh_q10_b"] or r["actual"] > r["sh_q90_b"]


def range_metrics(P, m):
    if not P:
        return {}
    n = len(P)
    q = [_q4(r, m) for r in P]
    y = [r["actual"] for r in P]
    return dict(n=n, n_eff=round(sum(1 / r["h"] for r in P), 1),
                cov80=round(100 * sum(a[0] <= v <= a[3] for a, v in zip(q, y)) / n, 2), cov50=round(100 * sum(a[1] <= v <= a[2] for a, v in zip(q, y)) / n, 2),
                isn80=round(sum(_isn(r, m) for r in P) / n, 4), isn50=round(sum(_isn(r, m, 0.5) for r in P) / n, 4),
                is80=round(sum(RR.interval_score(a[0], a[3], v, 0.2) for a, v in zip(q, y)) / n, 3),
                pin=round(sum(RR.pinball(a, v) for a, v in zip(q, y)) / n, 4), pinn=round(sum(RR.pinball(a, v) / r["sh_sig_hist"] for a, v, r in zip(q, y, P)) / n, 4),
                width80n=round(sum((a[3] - a[0]) / r["sh_sig_hist"] for a, r in zip(q, P)) / n, 4))


def range_compare(name="range", base_dir=None, rows=None):
    """第五期的成績：兩段各自，五個方法的涵蓋率（80／50）、區間分數（÷歷史 σ_h）、分位數損失；候選（A、C、D、E）對基準 B 的成對改善
    Δ＝平均 (IS80_B − IS80_X)÷σ_h 的 8 種 bootstrap 區間；風險分級（高／正常／低）的事件發生率與「高 − 低」的 8 種區間；大跌事件的 Brier 技術分數。"""
    rows = rows if rows is not None else load_rows(name, base_dir)
    out = {}
    for per, a, b in PERIODS:
        P = range_rows(rows, a, b)
        met = {m: range_metrics(P, m) for m in RR.METHODS}
        o = dict(n=len(P), metrics=met, delta={}, grid={}, by_h={})
        for h in SL.HORIZONS:
            Ph = [r for r in P if r["h"] == h]
            o["by_h"][str(h)] = {m: {k: v for k, v in range_metrics(Ph, m).items() if k in ("n", "cov80", "cov50", "isn80")} for m in RR.METHODS}
        for blk in RNG_BLOCKS:
            bl = _blocks(P, blk)
            cnt = np.array([len(x) for x in bl], float)
            isb = _bsum(P, bl, lambda r: _isn(r, "B"))
            for X in RNG_CANDS:
                dX = isb - _bsum(P, bl, lambda r, X=X: _isn(r, X))
                if blk == RNG_BLOCKS[0]:
                    o["delta"][X] = round(float(dX.sum() / cnt.sum()), 4) if P else None
                for sd in RNG_SEEDS:
                    lo, hi = _boot_vec(len(bl), lambda w, dX=dX: float(w @ dX / (w @ cnt)), seed=sd) if P else (None, None)
                    o["grid"].setdefault(X, []).append(dict(seed=sd, block=blk, lo=lo, hi=hi))
        # 風險分級
        lv = {k: [r for r in P if r.get("risk_lvl") == k] for k in (RR.HIGH, RR.NORMAL, RR.LOW)}
        rate = {k: (round(100 * sum(_event(r) for r in v) / len(v), 2) if v else None) for k, v in lv.items()}
        o["risk"] = dict(n={k: len(v) for k, v in lv.items()}, rate=rate, rate_all=round(100 * sum(_event(r) for r in P) / len(P), 2) if P else None,
                         diff=round(rate[RR.HIGH] - rate[RR.LOW], 2) if rate[RR.HIGH] is not None and rate[RR.LOW] is not None else None,
                         monotone=None if None in rate.values() else rate[RR.HIGH] >= rate[RR.NORMAL] >= rate[RR.LOW], grid=[])
        for blk in RNG_BLOCKS:
            bl = _blocks(P, blk)
            eh = _bsum(P, bl, lambda r: float(r.get("risk_lvl") == RR.HIGH and _event(r)))
            nh = _bsum(P, bl, lambda r: float(r.get("risk_lvl") == RR.HIGH))
            el = _bsum(P, bl, lambda r: float(r.get("risk_lvl") == RR.LOW and _event(r)))
            nl = _bsum(P, bl, lambda r: float(r.get("risk_lvl") == RR.LOW))
            st_ = lambda w, eh=eh, nh=nh, el=el, nl=nl: (100 * (w @ eh / (w @ nh) - w @ el / (w @ nl))) if w @ nh > 0 and w @ nl > 0 else None   # noqa: E731
            for sd in RNG_SEEDS:
                lo, hi = _boot_vec(len(bl), st_, seed=sd) if P else (None, None)
                o["risk"]["grid"].append(dict(seed=sd, block=blk, lo=lo, hi=hi))
        # 大跌事件（資訊用，不進準則）
        C_ = [r for r in P if r.get("p_crash") is not None]
        if C_:
            bl = _blocks(C_, BLOCK)
            bs = _bsum(C_, bl, lambda r: (r["p_crash"] / 100 - (r["actual"] < r["sh_q10_b"])) ** 2)
            bc = _bsum(C_, bl, lambda r: (RR.CRASH_CLIM / 100 - (r["actual"] < r["sh_q10_b"])) ** 2)
            o["crash"] = dict(n=len(C_), rate=round(100 * sum(r["actual"] < r["sh_q10_b"] for r in C_) / len(C_), 2),
                              p_mean=round(sum(r["p_crash"] for r in C_) / len(C_), 2), bs=round(float(bs.sum() / len(C_)), 4), bs_clim=round(float(bc.sum() / len(C_)), 4),
                              bss=round(float(1 - bs.sum() / bc.sum()), 4), bss_ci90=list(_boot_vec(len(bl), lambda w: float(1 - (w @ bs) / (w @ bc)))))
        out[per] = o
    out["decision"] = decide_range(out)
    out["risk_decision"] = decide_risk(out)
    return out


def decide_range(c):
    """區間方法的開啟準則（2026-11-10 事前定好：先 commit 進程式與 README，之後才跑重播；看到結果後不得再改）。
    候選 X ∈ A（現行）、C（GARCH）、D（EWMA）、E（校準），對基準 B（無條件歷史區間）的成對改善 Δ＝平均 (IS80_B − IS80_X)÷歷史 σ_h：
    1. 4 個種子 × 區塊 12／24 個月共 8 種設定、選擇期與確認期兩段，16 個 bootstrap 90% 區間下界都 > 0；
    2. 兩段的 80% 涵蓋率都在 75%～85%（含端點）。
    兩條都過＝通過。多個通過 → 取選擇期平均 IS80÷σ_h 最小的（確認期不得用來挑）。都不通過 → B（網頁寫明「區間＝歷史上常見的範圍，沒有量到能預測波動變化」）。"""
    passed, why, checks = [], [], {}
    for X in RNG_CANDS:
        lows = [g["lo"] for per in ("select", "confirm") for g in c[per]["grid"][X]]
        bad = sum(lo is None or not lo > 0 for lo in lows)
        cov = [c[per]["metrics"][X].get("cov80") for per in ("select", "confirm")]
        ok_c = all(v is not None and RNG_COV[0] <= v <= RNG_COV[1] for v in cov)
        checks[X] = [bad == 0 and len(lows) == 16, ok_c]
        if all(checks[X]):
            passed.append(X)
        why.append(f"{X}：16 個下界 ≤ 0 的有 {bad} 個、涵蓋率 {cov[0]}%／{cov[1]}%" + ("（過）" if all(checks[X]) else "（不過）"))
    chosen = min(passed, key=lambda X: c["select"]["metrics"][X]["isn80"]) if passed else "B"
    return dict(method=chosen, passed=passed, checks=checks, why="；".join(why) + f" → 採用 {chosen}" + ("" if passed else "（都不通過，用無條件歷史區間）"))


def decide_risk(c):
    """風險分級的顯示準則（事前定好）：選擇期與確認期，「高組事件發生率 − 低組」的 8 種 bootstrap 90% 區間下界都 > 0（共 16 個）才在網頁顯示分級與波動目標倍數。
    事件＝實際報酬落在無條件 80% 區間（B）之外；分級＝風險比（EWMA 倍數）≥ 1.25 高、≤ 0.8 低。"""
    lows = [g["lo"] for per in ("select", "confirm") for g in c[per]["risk"]["grid"]]
    bad = sum(lo is None or not lo > 0 for lo in lows)
    show = bad == 0 and len(lows) == 16
    r = {per: c[per]["risk"] for per in ("select", "confirm")}
    why = "；".join(f"{'選擇期' if per == 'select' else '確認期'} 高／正常／低 {v['rate'][RR.HIGH]}%／{v['rate'][RR.NORMAL]}%／{v['rate'][RR.LOW]}%（列數 {v['n'][RR.HIGH]}／{v['n'][RR.NORMAL]}／{v['n'][RR.LOW]}）"
                   for per, v in r.items()) + f"；16 個下界 ≤ 0 的有 {bad} 個" + ("（過：顯示分級）" if show else "（不過：不顯示分級）")
    return dict(show=show, bad=bad, why=why)


def range_text(rc):
    """網頁「方法成績」卡的一句話（白話、數字先）。"""
    d = rc["decision"]
    m = d["method"]
    s, c = rc["select"]["metrics"][m], rc["confirm"]["metrics"][m]
    t = f"可能範圍（80%）：實際落在範圍內 {s['cov80']:.0f}%／{c['cov80']:.0f}%（理想 80%）。"
    if m == "B":
        t += "沒有一個會隨情況調整寬度的方法穩定贏過「歷史上常見的範圍」，所以範圍＝歷史上常見的範圍，沒有量到能預測波動變化。"
        if rc["risk_decision"]["show"]:
            t += "（但風險高低的排序量得到：見下一句。）"
    else:
        rel = lambda per: 100 * (1 - rc[per]["metrics"][m]["isn80"] / rc[per]["metrics"]["B"]["isn80"])    # noqa: E731
        t += f"採用「{RR.NAMES[m]}」：區間分數比「歷史上常見的範圍」好 {rel('select'):.1f}%／{rel('confirm'):.1f}%（事前定好的門檻全過）。"
    t += "風險高低分級：" + ("高風險組實際超出常見範圍的比例明顯高於低風險組，顯示分級。" if rc["risk_decision"]["show"] else "高低兩組的差別沒有通過事前定好的門檻，不顯示分級。")
    return t


def format_range(rc):
    lines = ["[replay] 可能範圍＋風險高低（第五期）"]
    for per, lab in (("select", "選擇期 2005–2015"), ("confirm", "確認期 2016+")):
        o = rc[per]
        lines.append(f"  {lab}（{o['n']} 列）")
        lines.append("    方法  80%涵蓋  50%涵蓋  IS80÷σ   IS50÷σ   pinball÷σ  寬度80÷σ  Δ對B     [主要設定 90%]")
        for m in RR.METHODS:
            x = o["metrics"][m]
            g0 = next((g for g in o["grid"].get(m, []) if g["seed"] == SEED and g["block"] == BLOCK), None)
            lines.append(f"    {m}    {x['cov80']:6.2f}%  {x['cov50']:6.2f}%  {x['isn80']:.4f}  {x['isn50']:.4f}  {x['pinn']:.4f}     {x['width80n']:.4f}   "
                         + (f"{o['delta'][m]:+.4f} [{_f(g0['lo'])}, {_f(g0['hi'])}]" if m in o["delta"] else "—"))
        for X in RNG_CANDS:
            lines.append(f"    {X} 的 8 個下界：" + "、".join(f"種子{g['seed'] - SEED}/區塊{g['block']} {_f(g['lo'])}" for g in o["grid"][X]))
        for h, v in o["by_h"].items():
            lines.append(f"    {h} 個月：" + "；".join(f"{m} 涵蓋 {v[m].get('cov80')}%" for m in RR.METHODS))
        r = o["risk"]
        lines.append(f"    風險分級 事件率 高／正常／低 {r['rate']}（全部 {r['rate_all']}%）列數 {r['n']}；高−低 {r['diff']}；單調 {r['monotone']}")
        lines.append("      8 個下界：" + "、".join(f"種子{g['seed'] - SEED}/區塊{g['block']} {_f(g['lo'], 2)}" for g in r["grid"]))
        if o.get("crash"):
            x = o["crash"]
            lines.append(f"    大跌事件 發生率 {x['rate']}%、平均預測 {x['p_mean']}%；Brier {x['bs']}／氣候 10% {x['bs_clim']} → BSS {x['bss']} {x['bss_ci90']}")
    lines.append(f"  區間決定：{rc['decision']['why']}")
    lines.append(f"  分級決定：{rc['risk_decision']['why']}")
    lines.append(f"  網頁一句話：{range_text(rc)}")
    return "\n".join(lines)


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


def neff_line(sig_path=None):
    """「四面其實約等於 N 個獨立意見」：重播的各面訊號（全部期間）的有效獨立意見數 n²÷(1ᵀR1)。沒有訊號檔 → None。"""
    p = pathlib.Path(sig_path) if sig_path else FCR.SIG_FILE
    if not p.exists():
        return None
    w = FCR.load(p).weights("9999-12", ("macro", "chain", "analog", "level"))
    if w["neff"] is None:
        return None
    return dict(neff=w["neff"], months=w["months"], weights=w["w"],
                text=f"四面其實約等於 {w['neff']:.1f} 個獨立意見（四面的判斷彼此相關；歷史重播 {w['months']} 個月的各面訊號）。")


OVERRULED = {"hmm": "2026-11-10 獨立驗收改判不開（下界對種子與區塊長度敏感、氣候基準當第四面更好、六選一的多重比較）"}


def make_card(cmp_, metas, prev=None, shr=None):
    """網頁「方法成績」小卡（data/replay/methods_card.json；scenario_ledger.build 讀它）。數字＝確認期與選擇期分開、白話一句。
    prev＝既有的卡（這次沒有比較的方法的列照舊保留，同一個 key 用這次的）；shr＝shrink_report（第四期：卡片多一行、第一句改寫成結論）。
    OVERRULED 的方法一律標「不使用」（照數字過了準則，但獨立驗收改判）。"""
    rows = []
    for n, v in cmp_["variants"].items():
        rows.append(dict(key=n, name=LABELS.get(n, n), rpss_select=v["select"]["score"].get("rpss"), rpss_confirm=v["confirm"]["score"].get("rpss"),
                         cov_select=v["select"]["score"].get("cov80"), cov_confirm=v["confirm"]["score"].get("cov80"),
                         n_eff=round((v["select"]["score"].get("n_eff") or 0) + (v["confirm"]["score"].get("n_eff") or 0), 1),
                         enabled=(n == cmp_["base"]) if n == cmp_["base"] else bool(cmp_["decision"][n]["enable"]) and n not in OVERRULED))
    if prev and prev.get("rows"):
        mine = {r["key"]: r for r in rows}
        rows = [mine.pop(r["key"], r) for r in prev["rows"]] + list(mine.values())
    rows = [dict(r, enabled=False) if r["key"] in OVERRULED else r for r in rows]
    on = [r["name"] for r in rows if r["enabled"] and r["key"] != cmp_["base"]]
    n_try = sum(r["key"] != cmp_["base"] for r in rows)
    b = cmp_["variants"][cmp_["base"]]["select"]["score"]
    ctx = (f"把 {metas[cmp_['base']]['start']}～{metas[cmp_['base']]['end']} 每個月重新推演一次、到期對答案：現行綜合機率比「照歷史頻率猜」"
           + ("好一點" if (b.get("rpss") or 0) >= 0.005 else "還差一點" if (b.get("rpss") or 0) <= -0.005 else "差不多")
           + f"（2005–2015 的 RPSS {_f(b.get('rpss'), 3)}；> 0 才算比照歷史頻率猜好）。"
           + (f"試過 {n_try} 種改法，採用：{'、'.join(on)}。" if on else f"試過 {n_try} 種改法，沒有一種站得住，全部只記錄、不採用。"))
    if shr:
        if shr["w_near_1"]:
            first = "結論：四面目前沒有量得到的額外資訊，綜合機率最好的做法等於照歷史頻率猜。"
        elif shr["decision"]["enable"]:
            first = "結論：把綜合機率往歷史頻率收縮比現行好，已採用。"
        elif shr["has_info"]:
            first = "結論：模型有一點歷史頻率以外的資訊，但往歷史頻率收縮的進步沒有通過事前定好的門檻，維持現行做法。"
        else:
            first = "結論：量不到歷史頻率以外的資訊；往歷史頻率收縮也沒有通過事前定好的門檻，維持現行做法。"
        lead = first + ctx
    else:
        lead = ctx
    card = dict(title="方法成績", lead=lead, indep=neff_line(), note="歷史重播，非實盤：每個月只用當時已知的資料重算，但用的是現在的歷史資料（不是當時的版本）。",
                period=dict(select=list(SELECT), confirm=[CONFIRM_START, metas[cmp_["base"]]["end"]]), rows=rows,
                created=dt.datetime.now().isoformat(timespec="seconds"))
    if shr:
        card["shrink"] = dict(text=shrink_text(shr), enabled=bool(shr["decision"]["enable"]), w={h: v["last_w"] for h, v in shr["w"].items()})
    return card


def range_card(rc, meta=None):
    """方法成績卡的「可能範圍」一列（第五期）：採用的方法、兩段 80% 涵蓋率、對無條件區間的改善（區間分數，%）、是否顯示分級、一句話。"""
    m = rc["decision"]["method"]
    rel = lambda per: round(100 * (1 - rc[per]["metrics"][m]["isn80"] / rc[per]["metrics"]["B"]["isn80"]), 1)    # noqa: E731
    return dict(name=f"可能範圍：{RR.NAMES[m]}", method=m, cov_select=rc["select"]["metrics"][m]["cov80"], cov_confirm=rc["confirm"]["metrics"][m]["cov80"],
                rel_select=rel("select"), rel_confirm=rel("confirm"), risk_shown=bool(rc["risk_decision"]["show"]),
                n_eff=round(rc["select"]["metrics"][m]["n_eff"] + rc["confirm"]["metrics"][m]["n_eff"], 1), text=range_text(rc),
                variant=(meta or {}).get("variant"), created=dt.datetime.now().isoformat(timespec="seconds"))


# ───────────────────────── 偷看檢查 ─────────────────────────

def leakcheck(t, log=print, add_triggers=VIX_TRIGGERS, signals=None):
    """t 月一批：原始資料 vs. 把 t 之後的月資料換成亂數、日線換成亂數、各面訊號歷史 t 以後換成垃圾 → 資產列的預測欄必須完全相同。
    所有方法都開（中位數中心、GARCH、狀態面投票、pca 權重、VIX 期限結構／VRP 觸發訊號、第四期收縮），一次檢查全部。
    收縮的歷史：base 的重播列（沒有就合成）；垃圾版把到期月 > t 的列（含起算月 < t 但還沒到期的）換成垃圾、再加一批假的未到期列。"""
    sd = with_triggers(add_triggers) if add_triggers else None
    try:
        st, _ov = variant_settings({"ledger": {"band_center": "normal"}, "vol": {"model": "garch"},
                                    "hmm": {"enabled": True, "include_in_vote": True}, "vote": {"weighting": "pca"},
                                    "shrink": {"mode": "adaptive"}, "range": {"method": "E", "risk_levels": True}}, sdir=sd)
    finally:
        if sd:
            shutil.rmtree(pathlib.Path(sd).parent, ignore_errors=True)
    install(st)
    values, daily = load_inputs(st=st)
    sig_path = pathlib.Path(signals) if signals else FCR.SIG_FILE
    if sig_path.exists():
        items = json.loads(gzip.decompress(sig_path.read_bytes()))
    else:                                               # 還沒有重播訊號：用合成的歷史（檢查的是「t 以後的列不影響 t」）
        rr = random.Random(2)
        items = [[SL._madd("1999-01", i // 30), dict(macro=rr.gauss(0, 20), analog=rr.gauss(0, 20), level=rr.gauss(0, 20), chain=1.0, hmm=rr.gauss(0, 10))]
                 for i in range(30 * 400)]
    hist_a = FCR.History(items)
    hist_b = FCR.History([x if x[0] < t else [x[0], dict(macro=99.0, analog=-99.0, level=3.0, chain=-1.0, hmm=7.0)] for x in items])
    rng = random.Random(1)
    junk = {sid: {m: (v * (0.2 + 3 * rng.random()) if m > t and v is not None else v) for m, v in d.items()} for sid, d in values.items()}
    for sid in list(junk)[:5]:
        junk[sid]["2099-01"] = 1.0
    djunk = {sid: (ds, [(c * (0.2 + 3 * rng.random()) if d[:7] > t else c) for d, c in zip(ds, cs)]) for sid, (ds, cs) in (daily or {}).items()}
    sh_a, _w = shr_history(values, log=log)
    sitems = [x for v in sh_a.by_h.values() for x in v]
    if not sitems:                                      # 還沒有 base 的重播列：合成
        rr = random.Random(3)
        sitems = [(SL._madd("2000-01", i), SL._madd("2000-01", i + h), h, (40.0 + rr.uniform(-20, 20), 30.0, 30.0), (40.0, 30.0, 30.0), rr.choice(SL.CLASSES))
                  for i in range(150) for h in SL.HORIZONS for _ in range(5)]
        sh_a = SHR.History(sitems)
    sh_b = SHR.History([x if x[1] <= t else (x[0], x[1], x[2], (0.0, 0.0, 100.0), (100.0, 0.0, 0.0), SL.UP) for x in sitems]
                       + [(SL._madd(t, -1), SL._madd(t, h), h, (100.0, 0.0, 0.0), (0.0, 0.0, 100.0), SL.DOWN) for h in SL.HORIZONS for _ in range(300)])
    rh_a, _w = RR.load(RDIR / "base" / "rows.json.gz", log=log)          # 第五期：區間校準（E）的歷史；垃圾版把到期月 > t 的列換成垃圾、再加一批假的未到期列
    zitems = [x for v in rh_a.by_h.values() for x in v]
    if not zitems:
        rr = random.Random(4)
        zitems = [(SL._madd("2000-01", i), SL._madd("2000-01", i + h), h, rr.gauss(0, 1.2)) for i in range(150) for h in SL.HORIZONS for _ in range(5)]
        rh_a = RR.ConfHistory(zitems)
    rh_b = RR.ConfHistory([x if x[1] <= t else (x[0], x[1], x[2], 99.0) for x in zitems] + [(SL._madd(t, -1), SL._madd(t, h), h, -55.0) for h in SL.HORIZONS for _ in range(300)])
    a, _h, s1 = batch_at(t, values, st, daily, None, hist_a, sh_a, rh_a)
    SL._GARCH_FITS.clear()
    SL._EWMA_FITS.clear()
    HMM._FITS.clear()
    b, _h, s2 = batch_at(t, junk, st, djunk, None, hist_b, sh_b, rh_b)
    keys = [k for k in SL.A_PRED if k not in ("created",)]
    diff = [(x["id"], k) for x, y in zip(a, b) for k in keys if x.get(k) != y.get(k)]
    used = dict(hmm=sum(r.get("j_hmm") not in (None, SL.NONE) for r in a), pca=sum(str(r.get("vote_w", "")).startswith("pca：") for r in a),
                vix=sorted(x["id"] for x in st.triggers if x["sid"] in VT.OUT_SIDS),
                shr=sum(r.get("shr_mode") == "adaptive" and str(r.get("sh_wn_shr", "")).startswith("依 ") for r in a),
                rng=sum(r.get("rng_method") == "E" and str(r.get("sh_conf", "")).startswith("依 ") for r in a),
                ewd=sum("日報酬" in str(r.get("sh_ewma", "")) for r in a), ewm=sum("月報酬" in str(r.get("sh_ewma", "")) and r.get("risk_ratio") is not None for r in a))
    ok = len(a) == len(b) > 0 and not diff and used["hmm"] > 0 and used["pca"] == len(a) and used["shr"] > 0 and used["rng"] > 0 and used["ewd"] + used["ewm"] > 0
    log(f"[replay] 偷看檢查 {t}：{len(a)} 列（狀態面有訊號 {used['hmm']} 列、pca 權重 {used['pca']} 列、收縮 w 有估計 {used['shr']} 列、VIX 觸發訊號 {used['vix']}、"
        f"區間校準 E 有估計 {used['rng']} 列、EWMA 日線 {used['ewd']}／月資料 {used['ewm']} 列），"
        f"t 之後的月資料、日線與各面訊號換成亂數 → 預測欄差異 {len(diff)} 處（{s1:.0f}＋{s2:.0f} 秒）"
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
    # 第四期收縮的準則（事前定好）
    mkg = lambda lo: [dict(seed=sd, block=bk, lo=lo, hi=0.05) for bk in SHR_BLOCKS for sd in SHR_SEEDS]   # noqa: E731
    per = lambda lo, dn, db: dict(grid=mkg(lo), score=dict(dir_hit=dn), score_base=dict(dir_hit=db))       # noqa: E731
    gd = dict(select=per(0.002, 40.0, 40.5), confirm=per(0.001, 41.0, 41.0))
    check("(d2) 收縮準則：兩段 8 種設定下界都 > 0、方向命中沒低超過 1 點 → 開啟", decide_shrink(gd)["enable"] and len(gd["select"]["grid"]) == 8)
    g1 = copy.deepcopy(gd)
    g1["confirm"]["grid"][5]["lo"] = -0.0001
    g2 = copy.deepcopy(gd)
    g2["select"]["grid"][0]["lo"] = 0.0
    g3 = dict(gd, confirm=per(0.001, 39.9, 41.0))
    g4 = dict(gd, select=per(0.002, None, 40.0))
    check("(d2) 收縮準則：確認期一種設定下界 ≤ 0 → 不開（第 2 條）；主要設定下界 ＝ 0 → 不開（第 1、2 條）；方向命中低 1.1 點 → 不開；沒有漲跌判斷 → 不開",
          decide_shrink(g1)["checks"] == [True, False, True] and decide_shrink(g2)["checks"] == [False, False, True]
          and not decide_shrink(g3)["enable"] and not decide_shrink(g4)["enable"])
    blk24 = _blocks([dict(start=SL._madd("2005-01", i)) for i in range(60)], 24)
    check("(d2) 區塊長度 24：60 個起算月 → 3 塊（24、24、12）", [len(b) for b in blk24] == [24, 24, 12])
    # 第五期：可能範圍＋風險高低（事前定好的準則）
    blk_ = _blocks(noisy)
    cnt_ = np.array([len(b) for b in blk_], float)
    sm_ = np.array([sum(noisy[i]["rps"] for i in b) for b in blk_], float)
    check("(d3) 向量化自助法＝_boot（同一個亂數序列；可加總的統計量）",
          _boot_vec(len(blk_), lambda w: float(w @ sm_ / (w @ cnt_)), seed=SEED + 2) == _boot(blk_, lambda idx: sum(noisy[i]["rps"] for i in idx) / len(idx), seed=SEED + 2))
    gg = lambda lo: [dict(seed=sd, block=bk, lo=lo, hi=1.0) for bk in RNG_BLOCKS for sd in RNG_SEEDS]       # noqa: E731
    met = lambda cov, isn: dict(cov80=cov, isn80=isn)                                                     # noqa: E731
    def rcmk(lowC, lowD, covD=(80.0, 80.0), isC=1.0, isD=0.9, riskl=0.5):
        out = {}
        for k, per in enumerate(("select", "confirm")):
            out[per] = dict(metrics=dict(A=met(75.0, 1.2), B=met(80.0, 1.3), C=met(79.0, isC), D=met(covD[k], isD), E=met(70.0, 1.1)),
                            grid=dict(A=gg(-0.1), C=gg(lowC), D=gg(lowD), E=gg(0.2)), risk=dict(grid=gg(riskl), rate={RR.HIGH: 30, RR.NORMAL: 20, RR.LOW: 10}, n={RR.HIGH: 1, RR.NORMAL: 1, RR.LOW: 1}))
        return out
    d1 = decide_range(rcmk(0.01, 0.02))
    check("(k) 區間準則：C、D 兩個都過 → 取選擇期 IS÷σ 較小的 D；E 下界 > 0 但涵蓋率 70% → 不過；A 下界 < 0 → 不過",
          d1["method"] == "D" and d1["passed"] == ["C", "D"] and d1["checks"]["E"] == [True, False] and d1["checks"]["A"][0] is False)
    check("(k) 區間準則：D 的涵蓋率 85.0 算過、85.1 不過；只看選擇期挑（確認期 IS 不參與）",
          decide_range(rcmk(-0.01, 0.02, covD=(85.0, 75.0)))["method"] == "D" and decide_range(rcmk(-0.01, 0.02, covD=(85.1, 80.0)))["method"] == "B"
          and decide_range(rcmk(0.01, 0.02, isC=0.8))["method"] == "C")
    r3 = rcmk(0.01, -0.01)
    r3["confirm"]["grid"]["C"][7]["lo"] = 0.0
    check("(k) 區間準則：一個下界 ＝ 0（確認期、種子 4、區塊 24）→ 不過；都不過 → B", decide_range(r3)["method"] == "B" and decide_range(r3)["passed"] == [])
    r4 = rcmk(0.01, 0.02, riskl=0.3)
    r4["select"]["risk"]["grid"][3]["lo"] = None
    check("(k) 分級準則：16 個下界都 > 0 → 顯示；一個算不出來（None）→ 不顯示", decide_risk(rcmk(0.01, 0.02))["show"] and not decide_risk(r4)["show"])
    # 合成列走一次 range_compare：E＝完美校準、B 偏寬 → 至少可以算；風險高組事件率較高
    srng = random.Random(9)
    syn = []
    for i in range(24 * 12):
        st_m = SL._madd("2005-01", i)
        for j in range(6):
            hi_r = j % 3 == 0
            sig = 10.0
            y = srng.gauss(0, sig * (1.6 if hi_r else 0.7 if j % 3 == 1 else 1.0))
            base = dict(id=f"x{i}-{j}", status=SL.DONE, start=st_m, h=3, actual=y, sh_sig_hist=sig, risk_lvl=RR.HIGH if hi_r else RR.LOW if j % 3 == 1 else RR.NORMAL,
                        p_crash=20.0 if hi_r else 5.0)
            for m, k_ in (("a", 1.0), ("b", 1.6), ("c", 1.0), ("d", 1.6 if hi_r else 0.7 if j % 3 == 1 else 1.0), ("e", 1.0)):
                for q, z in zip(RR.QS, (-1.2816, -0.6745, 0.6745, 1.2816)):
                    base[f"sh_q{q}_{m}"] = round(z * sig * k_, 2)
            syn.append(base)
    rc_ = range_compare(rows=syn)
    check("(k) range_compare（合成，2005–2028）：兩段都有列、8 種設定 × 4 個候選、風險高組事件率 > 低組、配合波動調寬的 D 改善 > 0",
          rc_["select"]["n"] > 0 and rc_["confirm"]["n"] > 0 and all(len(rc_[p_]["grid"][X]) == 8 for p_ in ("select", "confirm") for X in RNG_CANDS)
          and rc_["select"]["risk"]["rate"][RR.HIGH] > rc_["select"]["risk"]["rate"][RR.LOW] and rc_["select"]["delta"]["D"] > 0 and "crash" in rc_["select"]
          and isinstance(range_text(rc_), str), str({k: rc_["select"][k] for k in ("n", "delta")}))
    # variant 設定：AI 關閉、覆寫驗證、模型快取鍵不受帳本規則影響
    NOSET = pathlib.Path(tempfile.mkdtemp(prefix="gfd_replay_st_")) / "settings"     # 不存在的 settings/ → 程式預設（封閉：不吃現行開關）
    st0, _ = variant_settings(sdir=NOSET)
    st1, _ = variant_settings({"ledger": {"band_center": "normal"}, "vol": {"model": "garch"}}, sdir=NOSET)
    st2, _ = variant_settings({"ledger": {"flat_k": 0.5}}, sdir=NOSET)
    st3, _ = variant_settings({"model": {"lambda": 30.0}}, sdir=NOSET)
    check("(e) variant：AI 判讀面與時事分析一律關閉；方法開關進 st.methods、換版本號",
          not st0.ai_face["enabled"] and not st1.news_events["enabled"] and st1.methods == dict(ST.METHOD_DEFAULTS, band_center="normal", vol="garch")
          and st0.methods == ST.METHOD_DEFAULTS and st1.version != st0.version)
    check("(e) 模型快取鍵：只改帳本規則或方法開關 → 同一個；改 [model] → 不同",
          model_key(st0) == model_key(st1) == model_key(st2) != model_key(st3))
    try:
        variant_settings({"vol": {"model": "egarch"}}, sdir=NOSET)
        bad = False
    except ValueError as e:
        bad = "[vol].model" in str(e)
    check("(e) 覆寫錯誤（不認得的值）→ ValueError 指出鍵", bad)
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td) / "o.toml"
        p.write_text('[ledger]\nband_center = "normal"\n', encoding="utf-8")
        st4, ov4 = variant_settings({"vol": {"model": "garch"}}, toml_path=p, sdir=NOSET)
        check("(e) TOML 覆寫檔＋dict 覆寫合併", st4.methods == dict(ST.METHOD_DEFAULTS, band_center="normal", vol="garch") and ov4 == {"ledger": {"band_center": "normal"}, "vol": {"model": "garch"}})
    # 第二期：額外觸發訊號（接在最後）、模型快取鍵含資料內容
    sd = with_triggers(VIX_TRIGGERS)
    try:
        st5, _ = variant_settings(sdir=sd)
        st6, _ = variant_settings({"hmm": {"enabled": True, "include_in_vote": True}, "vote": {"weighting": "pca"}}, sdir=NOSET)
    finally:
        shutil.rmtree(pathlib.Path(sd).parent, ignore_errors=True)
    ids0, ids5 = [x["id"] for x in st0.triggers], [x["id"] for x in st5.triggers]
    check("(g) --add-triggers：原本的觸發訊號順序不變、新的接在最後；用到 VIX 序列 → vixterm.needed；模型快取鍵不同；settings/ 沒被改",
          ids5[:len(ids0)] == ids0 and ids5[len(ids0):] == ["vix_ts_inv", "vix_ts_calm", "vrp_neg"] and VT.needed(st5) and not VT.needed(st0)
          and model_key(st5) != model_key(st0) and "vix_ts_inv" not in (ROOT / "settings" / "knowledge" / "triggers.toml").read_text(encoding="utf-8"))
    check("(g) 第二期方法開關（狀態面、pca）只影響帳本：模型快取鍵和現行相同", model_key(st6) == model_key(st0) and st6.methods["vote_w"] == "pca")
    with tempfile.TemporaryDirectory() as td:
        rd = pathlib.Path(td)
        (rd / "series.json").write_text('{"values": {}}', encoding="utf-8")
        k1 = data_sha(st0, rd)
        (rd / "series.json").write_text('{"values": {"x": {}}}', encoding="utf-8")
        k2 = data_sha(st0, rd)
        (rd / VT.TERM_FILE).write_text("{}", encoding="utf-8")
        check("(g) 模型快取鍵含資料內容（第一期驗收者發現）：series.json 變了 → 不同；vix_term.json 只在用到 VIX 序列時算進去",
              k1 != k2 and data_sha(st0, rd) == k2 and data_sha(st5, rd) != k2 and model_key(st0, k1) != model_key(st0, k2))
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
    p.add_argument("--add-triggers", metavar="TOML", help="額外的觸發訊號（[[trigger]]）接在 triggers.toml 後面，例 research/variants/vix_triggers.toml")
    p.add_argument("--signals", metavar="VARIANT", help="把這個 variant 的各面訊號寫成 data/replay/face_signals.json.gz（獨立資訊權重的歷史）")
    p.add_argument("--start", default=SELECT[0])
    p.add_argument("--end", default=None, help="最後一個起算月（預設＝資料最後一個完整月往前 13 個月，三個期間都能結算）")
    p.add_argument("--step", type=int, default=1, help="每幾個月一批（先抽樣跑通可以用 3）")
    p.add_argument("--jobs", type=int, default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--compare", help="逗號分隔的 variant 名稱；第一個是基準")
    p.add_argument("--card", action="store_true", help="和 --compare 一起：寫網頁「方法成績」卡（data/replay/methods_card.json）")
    p.add_argument("--range", metavar="VARIANT", help="第五期：可能範圍＋風險高低的成績與事前定好的準則（data/replay/range_report.json）；和 --card 一起：把區間成績寫進方法成績卡")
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
    if a.signals:
        rows = load_rows(a.signals)
        FCR.write(FCR.SIG_FILE, rows)
        H = FCR.load(FCR.SIG_FILE)
        w = H.weights("9999-12", ("macro", "chain", "analog", "level"))
        print(f"[replay] 各面訊號 {len(rows)} 列 → {FCR.SIG_FILE}；全部期間：{w['note']}")
        return 0
    if a.range:
        rc = range_compare(a.range)
        print(format_range(rc))
        RDIR.mkdir(parents=True, exist_ok=True)
        (RDIR / "range_report.json").write_text(json.dumps(rc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"[replay] → {RDIR / 'range_report.json'}")
        if a.card:
            cp_ = RDIR / SL.METHODS_CARD
            card = json.loads(cp_.read_text(encoding="utf-8")) if cp_.exists() else None
            if not card:
                print("[replay] 還沒有方法成績卡（先跑 --compare … --card），這次不寫")
                return 1
            card["range"] = range_card(rc, json.loads((RDIR / a.range / "meta.json").read_text(encoding="utf-8")))
            cp_.write_text(json.dumps(card, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(f"[replay] 方法成績卡加上區間成績 → {cp_}")
        return 0
    if a.compare:
        names = [x.strip() for x in a.compare.split(",") if x.strip()]
        cmp_ = compare(names)
        print(format_compare(cmp_))
        RDIR.mkdir(parents=True, exist_ok=True)
        (RDIR / "compare.json").write_text(json.dumps(cmp_, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        shr = None
        if "shrink" in cmp_:
            shr = shrink_report(cmp_["base"], "shrink", sc=cmp_["shrink"])
            (RDIR / "shrink_report.json").write_text(json.dumps(shr, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(format_shrink(shr))
        if a.card:
            metas = {n: json.loads((RDIR / n / "meta.json").read_text(encoding="utf-8")) for n in names}
            cp_ = RDIR / SL.METHODS_CARD
            prev = json.loads(cp_.read_text(encoding="utf-8")) if cp_.exists() else None
            card = make_card(cmp_, metas, prev=prev, shr=shr)
            (RDIR / SL.METHODS_CARD).write_text(json.dumps(card, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(f"[replay] 方法成績卡 → {RDIR / SL.METHODS_CARD}")
        return 0
    if not a.variant:
        p.error("要給 --variant、--compare、--leakcheck 或 --selftest")
    run(a.variant, overrides=parse_sets(a.set), toml_path=a.toml, sdir=a.settings_dir, start=a.start, end=a.end, step=a.step, jobs=a.jobs, out_dir=a.out,
        add_triggers=a.add_triggers)
    return 0


THREAD_ENV = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS")

if __name__ == "__main__":
    # 平行重播時每個行程只用一條 BLAS 執行緒（否則 10 個行程各開 12 條，互相搶 CPU，實測每批從 20 秒變 130 秒）；numpy 載入後才設沒有用，所以重新執行一次
    if any(os.environ.get(k) != "1" for k in THREAD_ENV):
        os.environ.update({k: "1" for k in THREAD_ENV})
        os.execv(sys.executable, [sys.executable, "-m", "gfd.replay"] + sys.argv[1:])
    sys.exit(main())
