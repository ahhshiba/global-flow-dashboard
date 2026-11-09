"""每日觀察：從鉅亨網匯入新聞與報價，自動標註重點 → data/daily/YYYY-MM-DD.json。

鉅亨網公開 API 沒有期貨／VIX／公債代碼，這些列改用 Yahoo Finance 與日本財務省，並逐列標註來源。
"""
import datetime as dt
import json
import pathlib
import statistics
import time

from . import config as C
from . import sources as S

ROOT = pathlib.Path(__file__).resolve().parent.parent
DAILY = ROOT / "data" / "daily"
TPE = dt.timezone(dt.timedelta(hours=8))
SOURCE_LABEL = {"cnyes": "鉅亨網", "yahoo": "Yahoo", "mof": "日本財務省"}
WATCH_SYMBOLS = {cn: name for cfg in C.LEADERS.values() for _t, name, cn, _k in cfg["items"]}


def day_bounds(day):
    start = dt.datetime(day.year, day.month, day.day, tzinfo=TPE)
    return int(start.timestamp()), int((start + dt.timedelta(days=1)).timestamp()) - 1


def _rows(src, symbol, cache):
    key = (src, symbol)
    if key not in cache:
        if src == "cnyes":
            cache[key] = S.cnyes_history(symbol, 150)
        elif src == "yahoo":
            cache[key] = S.yahoo_daily(symbol, "6mo")
        elif src == "mof":
            cache[key] = S.mof_jgb_daily("10Y")[-160:]
        else:
            raise ValueError(src)
    return cache[key]


def quote_entry(rows, day, unit, refs=None):
    """refs：台股除權息日的漲跌基準 {日期: {base, kind, value}}；其他日子以前一日收盤為基準。"""
    rows = [(d, v) for d, v in rows if d <= day.isoformat()]
    if len(rows) < 2:
        return None
    refs = refs or {}
    d_last, v_last = rows[-1]

    def delta(a, b):
        return (b - a) * 100 if unit == "bp" else (b / a - 1) * 100

    def base(i):
        r = refs.get(rows[i][0])
        return r["base"] if r else rows[i - 1][1]

    chg = delta(base(len(rows) - 1), v_last)
    hist = [delta(base(i), rows[i][1]) for i in range(max(1, len(rows) - 61), len(rows) - 1)]
    sd = statistics.pstdev(hist) if len(hist) >= 20 else 0
    z = chg / sd if sd > 0 else None
    ex = refs.get(d_last)
    note = f"除{ex['kind']} {ex['value']:.2f} 元" if ex and ex.get("value") is not None else None
    return dict(asof=d_last, close=round(v_last, 4), chg=round(chg, 3), z=round(z, 2) if z is not None else None,
                flag=bool(z is not None and abs(z) >= C.MOVER_Z), note=note,
                stale=(day - dt.date.fromisoformat(d_last)).days > 4,
                spark=[round(v, 4) for _, v in rows[-30:]])


def score_news(item, cats, flagged_names):
    title = item.get("title") or ""
    tl = title.lower()
    kws = [k for k in (item.get("keyword") or []) if isinstance(k, str)]
    sections, reasons, hits_all = {}, [], []
    for sec, words in C.SECTION_KEYWORDS.items():
        t_hits = [w for w in words if w.lower() in tl]
        k_hits = [w for w in words if w not in t_hits and any(w.lower() in k.lower() for k in kws)]
        s = 2 * len(t_hits) + len(k_hits)
        if s:
            sections[sec] = s
            hits_all += t_hits
    score = sum(min(v, 4) for v in sections.values())
    if hits_all:
        reasons.append("命中：" + "、".join(list(dict.fromkeys(hits_all))[:4]))
    if item.get("isCategoryHeadline") or "頭條" in cats:
        score += 2
        reasons.append("鉅亨頭條")
    if "TOP" in kws:
        score += 1
    stocks = [m.get("name") for m in (item.get("market") or []) if isinstance(m, dict)]
    watch = [WATCH_SYMBOLS[m["symbol"]] for m in (item.get("market") or [])
             if isinstance(m, dict) and m.get("symbol") in WATCH_SYMBOLS]
    if watch:
        score += min(2, len(set(watch)))
        sections["equity"] = sections.get("equity", 0) + 1
        reasons.append("龍頭股：" + "、".join(list(dict.fromkeys(watch))[:3]))
    movers = [n for n in flagged_names if n and n in title]
    if movers:
        score += 2
        reasons.append("對應異常波動：" + "、".join(movers[:2]))
    return sections, score, reasons, [s for s in stocks if s][:6]


def run(day=None, log=print):
    day = day or dt.datetime.now(TPE).date()
    errors, cache = [], {}

    # 台股漲跌基準：除權息日用證交所「開盤競價基準」，不是前一日收盤
    tw_refs = {}
    tw_codes = {sym.split(":")[1] for _s, _g, src, sym, _n, _u in C.DAILY_QUOTES
                if src == "cnyes" and sym.startswith("TWS:") and sym.endswith(":STOCK")}
    try:
        for (code, iso), info in S.twse_ex_rights(day - dt.timedelta(days=150), day).items():
            if code in tw_codes:
                tw_refs.setdefault(code, {})[iso] = info
    except Exception as ex:  # noqa: BLE001 - 查不到就退回前一日收盤，並記錄
        errors.append(f"證交所除權息表：{type(ex).__name__}: {ex}；台股漲跌暫以前一日收盤計算"[:200])

    quotes = []
    for sec, group, src, symbol, name, unit in C.DAILY_QUOTES:
        try:
            refs = tw_refs.get(symbol.split(":")[1]) if symbol.startswith("TWS:") and symbol.endswith(":STOCK") else None
            e = quote_entry(_rows(src, symbol, cache), day, unit, refs)
            if e is None:
                raise RuntimeError("資料不足")
            quotes.append(dict(section=sec, group=group, source=SOURCE_LABEL[src], symbol=symbol, name=name,
                               unit=unit, **e))
        except Exception as ex:  # noqa: BLE001 - 單一報價失敗不影響其他
            errors.append(f"報價 {name}（{symbol}）：{type(ex).__name__}: {ex}"[:200])
        time.sleep(0.15 if src == "cnyes" else 0.3)
    log(f"[daily] {day} 報價 {len(quotes)}/{len(C.DAILY_QUOTES)}")

    start, end = day_bounds(day)
    raw = {}
    for cat, label in C.CNYES_NEWS_CATEGORIES:
        try:
            for it in S.cnyes_news(cat, start, end):
                if not (start <= int(it.get("publishAt") or 0) <= end):
                    continue
                rec = raw.setdefault(it["newsId"], dict(item=it, cats=[]))
                if label not in rec["cats"]:
                    rec["cats"].append(label)
        except Exception as ex:  # noqa: BLE001
            errors.append(f"新聞分類 {label}：{type(ex).__name__}: {ex}"[:200])
        time.sleep(0.3)

    flagged = [q["name"].replace(" B", "") for q in quotes if q["flag"]]
    news = []
    for nid, rec in raw.items():
        it = rec["item"]
        sections, score, reasons, stocks = score_news(it, rec["cats"], flagged)
        ts = int(it.get("publishAt") or 0)
        news.append(dict(id=nid, title=it.get("title"), summary=S.strip_html(it.get("summary") or it.get("content"), 140),
                         url=f"https://news.cnyes.com/news/id/{nid}", ts=ts,
                         time=dt.datetime.fromtimestamp(ts, TPE).strftime("%H:%M"), cats=rec["cats"],
                         keywords=[k for k in (it.get("keyword") or []) if isinstance(k, str) and k != "TOP"][:6],
                         stocks=stocks, sections=sections, score=score,
                         highlight=score >= C.HIGHLIGHT_SCORE, reasons=reasons))
    news.sort(key=lambda n: (n["highlight"], n["score"], n["ts"]), reverse=True)
    log(f"[daily] {day} 新聞 {len(news)} 則、重點 {sum(n['highlight'] for n in news)} 則")

    summary = {}
    for sec, label in C.SECTIONS:
        sec_news = [n for n in news if sec in n["sections"]]
        summary[sec] = dict(label=label, news=len(sec_news), highlights=sum(n["highlight"] for n in sec_news),
                            movers=[q["name"] for q in quotes if q["section"] == sec and q["flag"]],
                            top=[n["id"] for n in sec_news if n["highlight"]][:3])

    out = dict(date=day.isoformat(), generated_at=dt.datetime.now(TPE).isoformat(timespec="seconds"),
               quotes=quotes, news=news, sections=summary, errors=errors,
               rules=dict(mover_z=C.MOVER_Z, highlight_score=C.HIGHLIGHT_SCORE))
    DAILY.mkdir(parents=True, exist_ok=True)
    path = DAILY / f"{day.isoformat()}.json"
    if errors:
        log(f"[daily] {len(errors)} 個錯誤，第一個：{errors[0]}")
    old = _read_old(path)
    why = keep_old_reason(old, out)
    if why:
        # 2026-11-09：鉅亨／網路故障時重抓會拿到空的新聞或大量缺報價，以前無條件覆寫，會把完整的舊檔蓋掉（時事分析也跟著讀到空檔）
        note = f"{dt.datetime.now(TPE).strftime('%m-%d %H:%M')} 重抓{why}，保留先前較完整的資料（這次的錯誤 {len(errors)} 個）"
        log(f"[daily] {day} 警告：{note}")
        prev = [e for e in (old.get("errors") or []) if not str(e).endswith(KEEP_NOTE_TAIL)][-20:]
        notes = [e for e in (old.get("errors") or []) if str(e).endswith(KEEP_NOTE_TAIL)][-4:]
        kept = dict(old, errors=prev + notes + [note + KEEP_NOTE_TAIL])
        _write_atomic(path, kept)
        return kept
    _write_atomic(path, out)
    return out


KEEP_NOTE_TAIL = "（未覆寫）"


def _read_old(path):
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def keep_old_reason(old, new):
    """新結果明顯比舊檔殘缺就回傳原因（不覆寫），否則 None。
    規則：舊檔有新聞而新的 0 則或不到一半；或報價數不到舊檔一半。舊檔不存在或讀不到一律寫新的。"""
    if not old:
        return None
    on, nn = len(old.get("news") or []), len(new.get("news") or [])
    oq, nq = len(old.get("quotes") or []), len(new.get("quotes") or [])
    if on > 0 and (nn == 0 or nn * 2 < on):
        return f"只拿到新聞 {nn} 則（舊檔 {on} 則）"
    if oq > 0 and nq * 2 < oq:
        return f"只拿到報價 {nq} 檔（舊檔 {oq} 檔）"
    return None


def _write_atomic(path, obj):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def backfill(days, log=print):
    today = dt.datetime.now(TPE).date()
    for i in range(days - 1, -1, -1):
        run(today - dt.timedelta(days=i), log=log)
