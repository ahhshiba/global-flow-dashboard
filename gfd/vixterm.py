"""VIX 期限結構與波動風險溢酬（2026-11-10，沙盤推演方法升級第二期）。

兩條新的月序列（只在有觸發訊號用到它們時才放進月格，預設設定完全不碰；見 augment）：
  d_vix_ts  VIX ÷ VIX3M（月底收盤的比）：≥ 1＝期限結構倒掛（未來 30 天的隱含波動高於未來 3 個月，短期恐慌）。
            VIX3M（Yahoo ^VIX3M，舊名 VXV）2006 年以後才有，之前的月份是空值 → 用它的觸發訊號在那些月份不亮。
  d_vrp     波動風險溢酬＝VIX²÷12（隱含的月變異，%²）− 過去 21 個交易日 S&P 500 日對數報酬（%）的平方和（實現的月變異，%²）。
            兩邊都是「一個月」的變異、同一個單位（年化口徑一致：VIX² 是年化變異，÷12＝月；21 個交易日≈一個月）。
            < 0＝實際波動比市場定價的還大（通常在急跌中）。日線用 data/raw/daily_cascade.json 的 ^VIX、^GSPC（只用該月月底以前的日期）。

資料：python3 -m gfd.vixterm --fetch 對 Yahoo 打 1 個請求（^VIX3M 日線），原始回應存 data/raw/vix3m_yahoo.json，
整理後的月底值存 data/raw/vix_term.json。排程不會自己抓（預設沒有任何觸發訊號用到這兩條序列）；要正式啟用時見 README。
時點資料：月值只用該月（含）以前的日線；歷史重播再把月格截斷到 t，所以 t 的訊號看不到 t 之後。
"""
import argparse
import datetime as dt
import json
import math
import pathlib
import sys
import time
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
RAW_FILE = "vix3m_yahoo.json"
TERM_FILE = "vix_term.json"
SYMBOL = "^VIX3M"
START = "2006-01-01"
RV_DAYS = 21
IN_SIDS = ("v_vix3m", "x_vrp")              # 放進月格的原料（不在 config.SERIES：不進 series 輸出，只給衍生序列用）
OUT_SIDS = ("d_vix_ts", "d_vrp")            # analysis.build_series 算出來的衍生序列（觸發訊號用）


def _month(d):
    return d[:7]


def monthly_last(dates, vals):
    """日線 → {YYYY-MM: 該月最後一個有限值}（日期要排序）。"""
    out = {}
    for d, v in zip(dates, vals):
        if v is not None and math.isfinite(float(v)):
            out[_month(d)] = float(v)
    return out


def vrp_monthly(vix_d, vix_c, spx_d, spx_c, n=RV_DAYS):
    """每個月月底：VIX²÷12 − 過去 n 個交易日 S&P 500 日對數報酬（%）平方和。只用該月（含）以前的日期。回 {YYYY-MM: 值（4 位小數）}。"""
    px = [(d, float(c)) for d, c in zip(spx_d, spx_c) if c is not None and math.isfinite(float(c)) and float(c) > 0]
    r2 = [(px[i][0], (100 * math.log(px[i][1] / px[i - 1][1])) ** 2) for i in range(1, len(px))]
    last_idx = {}
    for i, (d, _x) in enumerate(r2):
        last_idx[_month(d)] = i
    vix_m = monthly_last(vix_d, vix_c)
    vix_day = {}
    for d, v in zip(vix_d, vix_c):
        if v is not None and math.isfinite(float(v)):
            vix_day[_month(d)] = d
    out = {}
    for m, i in last_idx.items():
        if m not in vix_m or i + 1 < n:
            continue
        rv = sum(x for _d, x in r2[i + 1 - n:i + 1])
        out[m] = round(vix_m[m] ** 2 / 12 - rv, 4)
    return out


def fetch(raw_dir=None, log=print):
    """Yahoo ^VIX3M 日線（1 個請求）：原始回應 → vix3m_yahoo.json；月底收盤 → vix_term.json。回 {月份: 值}。"""
    from . import sources as SRC
    raw_dir = pathlib.Path(raw_dir) if raw_dir else RAW_DIR
    q = {"interval": "1d", "period1": int(dt.datetime.fromisoformat(START).replace(tzinfo=dt.timezone.utc).timestamp()),
         "period2": int(time.time()) + 86400}
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(SYMBOL)}?{urllib.parse.urlencode(q)}"
    d = SRC.get_json(url)
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / RAW_FILE).write_text(json.dumps(dict(url=url, fetched_at=dt.datetime.now().isoformat(timespec="seconds"), response=d),
                                               ensure_ascii=False), encoding="utf-8")
    return write_term(d, raw_dir, log)


def write_term(d, raw_dir=None, log=print):
    """Yahoo 原始回應 → vix_term.json（月底收盤）。--parse 用已存的原始回應重做這一步，不連網。"""
    raw_dir = pathlib.Path(raw_dir) if raw_dir else RAW_DIR
    dates, closes = parse_chart(d)
    m = monthly_last(dates, closes)
    (raw_dir / TERM_FILE).write_text(json.dumps(dict(symbol=SYMBOL, fetched_at=dt.datetime.now().isoformat(timespec="seconds"),
                                                     first=dates[0] if dates else None, last=dates[-1] if dates else None, n_days=len(dates),
                                                     vix3m=m), ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    log(f"[vixterm] {SYMBOL}：{len(dates)} 個交易日（{dates[0] if dates else '—'}～{dates[-1] if dates else '—'}），{len(m)} 個月底值 → {raw_dir / TERM_FILE}")
    return m


def parse_chart(d):
    """Yahoo chart 回應 → (日期清單, 收盤清單)；日期換算和 sources.yahoo_chart 同一個函式（交易所時區）。"""
    from . import sources as SRC
    res = ((d or {}).get("chart") or {}).get("result")
    if not res:
        raise RuntimeError(f"Yahoo 無資料：{SYMBOL}")
    r = res[0]
    to_day = SRC._yahoo_day(r["meta"])
    ts = r.get("timestamp") or []
    close = r["indicators"]["quote"][0].get("close") or []
    out_d, out_c = [], []
    for t, c in zip(ts, close):
        if c is None:
            continue
        day = to_day(t)
        out_d.append(day.isoformat() if hasattr(day, "isoformat") else str(day))
        out_c.append(float(c))
    return out_d, out_c


def needed(st):
    """生效設定的觸發訊號有沒有用到這兩條序列。"""
    return any(t["sid"] in OUT_SIDS for t in (st.triggers if st is not None else []))


def augment(values, st=None, raw_dir=None, force=False, log=print):
    """月資料 values（series.json 的 values）＋VIX3M 與 VRP 的月值。只有 force 或生效設定的觸發訊號用到 d_vix_ts／d_vrp 時才加
    （預設設定：原樣傳回同一個物件，所有產出一位元都不變）。檔案讀不到 → 記注意、原樣傳回（觸發訊號因序列不存在而略過）。"""
    if not force and not needed(st):
        return values
    raw_dir = pathlib.Path(raw_dir) if raw_dir else RAW_DIR
    out = dict(values)
    try:
        term = json.loads((raw_dir / TERM_FILE).read_text(encoding="utf-8"))
        out["v_vix3m"] = {m: v for m, v in term["vix3m"].items()}
    except (OSError, ValueError, KeyError) as e:
        log(f"[vixterm] 注意：讀不到 {TERM_FILE}（{type(e).__name__}；先跑 python3 -m gfd.vixterm --fetch），VIX 期限結構訊號不亮")
    try:
        dc = json.loads((raw_dir / "daily_cascade.json").read_text(encoding="utf-8"))["series"]
        v, s = dc["^VIX"], dc["^GSPC"]
        out["x_vrp"] = vrp_monthly(v["dates"], v["closes"], s["dates"], s["closes"])
    except (OSError, ValueError, KeyError) as e:
        log(f"[vixterm] 注意：讀不到 daily_cascade.json 的 ^VIX／^GSPC（{type(e).__name__}），VRP 訊號不亮")
    return out


def raw_sha(raw_dir=None):
    """重播模型快取鍵用：vix_term.json 的內容雜湊（沒有檔＝空字串）。"""
    import hashlib
    p = (pathlib.Path(raw_dir) if raw_dir else RAW_DIR) / TERM_FILE
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12] if p.exists() else ""


def _selftest():
    res = []

    def check(name, cond, info=""):
        res.append(bool(cond))
        print(("  PASS " if cond else "  FAIL ") + name + (f"  {info}" if info and not cond else ""))

    days = []
    d0 = dt.date(2010, 1, 1)
    while len(days) < 90:
        if d0.weekday() < 5:
            days.append(d0.isoformat())
        d0 += dt.timedelta(days=1)
    spx = [100 * math.exp(0.01 * ((-1) ** i)) for i in range(len(days))]           # 每天 ±1%：日報酬平方≈ 4（%²）
    vix = [20.0] * len(days)
    m = vrp_monthly(days, vix, days, spx)
    first = sorted(m)[0]
    check("(a) VRP＝VIX²÷12 − 21 日報酬平方和：VIX 20、日報酬 ±2% → 400÷12 − 21×4", abs(m[first] - (400 / 12 - 21 * 4.0)) < 0.01, str(m))
    check("(a) 不足 21 個日報酬的月份不給值", "2010-01" not in m and len(m) >= 2, str(sorted(m)))
    spx2 = list(spx)
    cut = next(i for i, d in enumerate(days) if d[:7] > "2010-02")
    for i in range(cut, len(spx2)):
        spx2[i] *= 3.0 if i % 2 else 0.2
    m2 = vrp_monthly(days, vix, days, spx2)
    check("(b) 偷看檢查：月底之後的日線換成垃圾 → 該月（含）以前的值不變", all(m2[k] == m[k] for k in m if k <= "2010-02"))
    check("(c) monthly_last：每月最後一個有限值", monthly_last(["2010-01-29", "2010-01-31", "2010-02-01"], [1.0, None, 2.0]) == {"2010-01": 1.0, "2010-02": 2.0})

    class _St:
        triggers = [dict(id="x", sid="eq_spx")]
    vals = {"eq_spx": {"2010-01": 1.0}}
    check("(d) 預設（沒有觸發訊號用到）→ 原樣傳回同一個物件", augment(vals, _St()) is vals)
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        tdp = pathlib.Path(td)
        (tdp / TERM_FILE).write_text(json.dumps(dict(vix3m={"2010-01": 22.0})), encoding="utf-8")
        (tdp / "daily_cascade.json").write_text(json.dumps(dict(series={"^VIX": dict(dates=days, closes=vix), "^GSPC": dict(dates=days, closes=spx)})), encoding="utf-8")
        _St.triggers = [dict(id="x", sid="d_vix_ts")]
        a = augment(vals, _St(), raw_dir=tdp, log=lambda *_: None)
        check("(d) 有觸發訊號用到 → 加 v_vix3m 與 x_vrp（不改原物件）", a["v_vix3m"] == {"2010-01": 22.0} and a["x_vrp"] == m and "v_vix3m" not in vals)
        b = augment(vals, None, raw_dir=tdp / "none", force=True, log=lambda *_: None)
        check("(d) 檔案讀不到 → 不丟例外、沒有這兩條", "v_vix3m" not in b and "x_vrp" not in b)
    n_bad = res.count(False)
    print(f"VIXTERM SELF-TEST {'PASSED' if not n_bad else 'FAILED'}（{len(res)} 項" + (f"，{n_bad} 項失敗" if n_bad else "") + "）")
    return not n_bad


def main(argv=None):
    p = argparse.ArgumentParser(description="VIX 期限結構與波動風險溢酬")
    p.add_argument("--fetch", action="store_true", help="抓 Yahoo ^VIX3M（1 個請求）")
    p.add_argument("--parse", action="store_true", help="用已存的原始回應（vix3m_yahoo.json）重新整理月底值，不連網")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args(argv)
    if a.selftest:
        return 0 if _selftest() else 1
    if a.fetch:
        fetch()
        return 0
    if a.parse:
        write_term(json.loads((RAW_DIR / RAW_FILE).read_text(encoding="utf-8"))["response"])
        return 0
    p.error("要給 --fetch、--parse 或 --selftest")


if __name__ == "__main__":
    sys.exit(main())
