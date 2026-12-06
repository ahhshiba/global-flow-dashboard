"""數字稽核 D：熱錢部位（data/cot/site.json）由獨立程式從 CFTC 原始壓縮檔重算（2026-11-26，規格 K）。

不呼叫 gfd/cot.py、cot_long.py 的解析與計算函式；只 import 設定（標的清單與代碼接點 INSTRUMENTS／LEGACY、欄名、市場、方向、
3 年窗的天數與最少週數、檔名規則）。淨部位占未平倉、3 年滾動百分位與 z、四市場合成、危機表、分期、平時逐年表、兩口徑相關
全部在這裡另寫一次。危機段的起訖日（段開始、低點日）與平時的段（S&P 500 高點→低點）來自事件研究的價格分段，
不是 CFTC 資料，本稽核照網站給的日期用，只重算部位；同期價格（px）來自系統的 Yahoo 快取，記「無法驗證」。
事前登記檢定的結果只檢查「和上一版相同」（上一版存在 data/audit/cot_test_prev.json）。

金額（億美元；2026-12-06，規格 Z）：每週四個市場兩個口徑的金額、債券拆成聯邦基金／美債期貨、各市場與各標的的金額第一週、標的熱度表每列的金額，
在這裡另寫一次重算（usd_closes／usd_lot／usd_amounts／usd_markets），不呼叫 gfd/cot_usd.py 的函式；只 import 它的設定
（合約規模表 CONTRACTS、人工修正 UNITS_FIX、已知壞價格 PX_BAD、價格合理範圍 PX_RANGE、價格代碼清單與規則常數）。
口數與合約單位欄自己從 CFTC 原始檔讀；價格是 Yahoo 日收盤的快取，沒有第二個來源可比（所以稽核驗的是「照規則算對了」，不是價格本身）。
另一支完全不 import gfd 的錨點測試 tests/test_cot_usd_anchor.py 用手寫的合約規格表（代碼 × 日期）再算一遍。
"""
import bisect
import csv
import datetime as dt
import hashlib
import io
import json
import math
import statistics
import zipfile

from . import cot as CO            # 只用常數
from . import cot_long as CL       # 只用常數
from . import cot_usd as CU        # 只用常數（規模表、規則常數）

CAT = "cot"
TAB = "cot"


def _int(s):
    t = (s or "").strip().replace(",", "")
    if t in ("", ".", "-"):
        return None
    try:
        return int(float(t))
    except ValueError:
        return None


def read_tff(cache, year_now):
    """金融期貨＋分類報告 zip → {"fin"/"dis": {(代碼, 日): dict(oi, l, s, am_l, am_s)}}。"""
    codes = {c for x in CO.INSTRUMENTS for c, _, _ in x["legs"]}
    files = [("fin", "fin_fut_txt_2006_2016.zip"), ("dis", "fut_disagg_txt_hist_2006_2016.zip")]
    for y in range(CO.FIRST_YEAR_SPLIT, year_now + 1):
        files += [("fin", f"fut_fin_txt_{y}.zip"), ("dis", f"fut_disagg_txt_{y}.zip")]
    out, used = {"fin": {}, "dis": {}}, []
    for rep, name in files:
        p = cache / name
        if not p.exists():
            continue
        cols = CO.FIN_COLS if rep == "fin" else CO.DIS_COLS
        z = zipfile.ZipFile(p)
        n = 0
        for nm in z.namelist():
            with z.open(nm) as f:
                rd = csv.reader(io.TextIOWrapper(f, encoding="latin-1", newline=""))
                head = next(rd, [])
                ix = {h: k for k, h in enumerate(head)}
                ku = ix.get("Contract_Units")
                for row in rd:
                    c = row[ix["CFTC_Contract_Market_Code"]].strip() if len(row) > ix["CFTC_Contract_Market_Code"] else ""
                    if c not in codes:
                        continue
                    d = row[ix[CO.DATE_COL]].strip()
                    if len(d) != 6 or not d.isdigit():
                        continue
                    g = lambda key: _int(row[ix[cols[key]]]) if cols.get(key) else None   # noqa: E731
                    out[rep][(c, f"20{d[:2]}-{d[2:4]}-{d[4:]}")] = dict(oi=g("oi"), l=g("lf_l"), s=g("lf_s"), am_l=g("am_l"), am_s=g("am_s"),
                                                                        u=" ".join(row[ku].split()) if ku is not None and len(row) > ku else "")
                    n += 1
        used.append((name, hashlib.sha1(p.read_bytes()).hexdigest()[:12], n))
    return out, used


def read_legacy(cache, year_now):
    codes = {c for v in CL.LEGACY.values() for c, _, _, _ in v}
    names = ["deacot1986_2016.zip"] + [f"deacot{y}.zip" for y in range(CO.FIRST_YEAR_SPLIT, year_now + 1)]
    out = {}
    for name in names:
        p = cache / name
        if not p.exists():
            continue
        z = zipfile.ZipFile(p)
        for nm in z.namelist():
            with z.open(nm) as f:
                rd = csv.reader(io.TextIOWrapper(f, encoding="latin-1", newline=""))
                head = [h.strip() for h in next(rd, [])]
                ix = {h: k for k, h in enumerate(head)}
                need = ["CFTC Contract Market Code", CL.LEG_DATE] + list(CL.LEG_COLS.values())
                if any(k not in ix for k in need):
                    continue
                for row in rd:
                    if len(row) < len(head):
                        continue
                    c = row[ix["CFTC Contract Market Code"]].strip()
                    d = row[ix[CL.LEG_DATE]].strip()[:10]
                    if c in codes and len(d) == 10 and d >= CL.LONG_START:
                        out[(c, d)] = {k: _int(row[ix[v]]) for k, v in CL.LEG_COLS.items()}
                        out[(c, d)]["u"] = " ".join(row[ix["Contract Units"]].split()) if "Contract Units" in ix else ""
    return out


def rolling(dates, vals):
    """3 年滾動百分位（窗內平均名次 ÷ (n−1)）與 z（母體標準差），只用當週以前（含當週）。"""
    ords = [dt.date.fromisoformat(d).toordinal() for d in dates]
    pct, z = [None] * len(vals), [None] * len(vals)
    for i, x in enumerate(vals):
        if x is None:
            continue
        lo = bisect.bisect_right(ords, ords[i] - CO.WIN_DAYS)
        w = [v for v in vals[lo:i + 1] if v is not None]
        if len(w) < CO.WIN_MIN:
            continue
        less = sum(1 for v in w if v < x)
        eq = sum(1 for v in w if v == x)
        pct[i] = 100.0 * (less + (eq - 1) / 2) / (len(w) - 1)
        mu = sum(w) / len(w)
        sd = math.sqrt(sum((v - mu) ** 2 for v in w) / len(w))
        z[i] = (x - mu) / sd if sd > 0 else None
    return pct, z


def series_tff(rows):
    per = {}
    alld = set()
    for x in CO.INSTRUMENTS:
        src = rows[x["rep"]]
        got = {}
        for code, a, b in x["legs"]:
            for (c, d), rec in src.items():
                if c == code and (a is None or d >= a) and (b is None or d <= b):
                    got[d] = rec
        per[x["id"]] = got
        alld |= set(got)
    dates = sorted(alld)
    S = {}
    for x in CO.INSTRUMENTS:
        g = per[x["id"]]
        net, npct, am, oi = [], [], [], []
        for d in dates:
            r = g.get(d)
            if not r or not r.get("oi") or r.get("l") is None or r.get("s") is None:
                net.append(None), npct.append(None), am.append(None), oi.append(None)
                continue
            nv = r["l"] - r["s"]
            net.append(nv)
            npct.append(100.0 * nv / r["oi"])
            oi.append(r["oi"])
            am.append(100.0 * (r["am_l"] - r["am_s"]) / r["oi"] if r.get("am_l") is not None and r.get("am_s") is not None else None)
        pc, z = rolling(dates, npct)
        S[x["id"]] = dict(net=net, npct=npct, am=am, oi=oi, pct=pc, z=z)
    return dates, S


def series_long(rows):
    dates = sorted({d for (_, d) in rows})
    S = {}
    for x in CO.INSTRUMENTS:
        legs = CL.LEGACY.get(x["id"], [])
        npct = []
        for d in dates:
            nv = ov = 0
            used = False
            for code, a, b, w in legs:
                if (a is not None and d < a) or (b is not None and d > b):
                    continue
                r = rows.get((code, d))
                if not r or not r.get("oi") or r.get("l") is None or r.get("s") is None:
                    continue
                nv += w * (r["l"] - r["s"])
                ov += w * r["oi"]
                used = True
            npct.append(100.0 * nv / ov if used and ov > 0 else None)
        pc, z = rolling(dates, npct)
        S[x["id"]] = dict(npct=npct, pct=pc, z=z)
    return dates, S


def composite(dates, S):
    comp, pos = {}, {}
    for m, _ in CO.MARKETS:
        ids = [x for x in CO.INSTRUMENTS if x["m"] == m]
        need = max(2, math.ceil(len(ids) / 2))
        cz, cp = [], []
        for i in range(len(dates)):
            zs = [x["orient"] * S[x["id"]]["z"][i] for x in ids if S[x["id"]]["z"][i] is not None]
            ps = [x["orient"] * S[x["id"]]["npct"][i] for x in ids if S[x["id"]]["npct"][i] is not None]
            cz.append(sum(zs) / len(zs) if len(zs) >= need else None)
            cp.append(sum(ps) / len(ps) if len(ps) >= need else None)
        comp[m], pos[m] = cz, cp
    return comp, pos


# ───────────────────────── 金額（億美元）：另寫一次 ─────────────────────────

def usd_closes(raw, cache):
    """{價格代碼: {日: 收盤}}＋每個代碼排序好的日子。規則（照網站「怎麼算」的文字另寫）：長歷史日線的代理段不用；已知壞價格不用；
    長歷史最後一天之後用每天更新的日線接上（同一個 Yahoo 代碼、最近 30 個重疊的收盤至少 5 天且都差不到 0.1%、不收週末）。"""
    def good(v):
        return isinstance(v, (int, float)) and math.isfinite(v) and v > 0

    def jload(p):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    book = {}
    sysd = (jload(raw / "daily_cascade.json") or {}).get("series") or {}
    daily = (jload(raw / "detail.json") or {}).get("items") or {}
    own = (jload(cache / CU.PX_FILE) or {}).get("series") or {}
    e0 = dt.date(1970, 1, 1)
    for sym in CU.CASCADE_SYMS:
        rec = sysd.get(sym) or {}
        stop = (rec.get("proxy") or {}).get("until") or ""
        m = {d: float(v) for d, v in zip(rec.get("dates") or [], rec.get("closes") or []) if d > stop and good(v) and (sym, d) not in CU.PX_BAD}
        if not m:
            continue
        it = daily.get(CU.DETAIL_IDS.get(sym, "")) or {}
        if it.get("src") == f"Yahoo Finance {sym}" and it.get("d"):
            near = {(e0 + dt.timedelta(days=int(n))).isoformat(): v for n, v in zip(it["d"][0], it["d"][1]) if good(v)}
            tailend = sorted(m)[-CU.TAIL_LOOK:]
            both = [d for d in tailend if d in near]
            if len(both) >= CU.TAIL_MIN and all(abs(near[d] / m[d] - 1) <= CU.TAIL_TOL for d in both):
                end = tailend[-1]
                for d, v in near.items():
                    if d > end and dt.date.fromisoformat(d).weekday() < 5 and (sym, d) not in CU.PX_BAD:
                        m[d] = float(v)
        book[sym] = m
    for sym in CU.YAHOO_SYMS:
        rec = own.get(sym) or {}
        m = {d: float(v) for d, v in zip(rec.get("dates") or [], rec.get("closes") or []) if good(v) and (sym, d) not in CU.PX_BAD}
        if m:
            book[sym] = m
    return {sym: (sorted(m), m) for sym, m in book.items()}


def usd_close_at(px, sym, day):
    """部位日當天或之前最近一個收盤：一天一天往回找，最多 MAX_STALE 天；價格還沒更新到部位日、或不在合理範圍內＝None。"""
    got = px.get(sym)
    if not got or got[0][-1] < day:
        return None
    d0 = dt.date.fromisoformat(day)
    for back in range(CU.MAX_STALE + 1):
        v = got[1].get((d0 - dt.timedelta(days=back)).isoformat())
        if v is not None:
            lo, hi = CU.PX_RANGE[sym]
            return v if lo <= v <= hi else None
    return None


def usd_lot(code, units, day, px):
    """一口值多少美元（算不出來＝None）：規模照原始檔那一列的合約單位欄查 CU.CONTRACTS（人工修正 CU.UNITS_FIX 優先）。"""
    spec = CU.CONTRACTS.get(code)
    if spec is None:
        return None
    qty = CU.UNITS_FIX[(code, day)][0] if (code, day) in CU.UNITS_FIX else spec["units"].get(" ".join((units or "").split()))
    if qty is None:
        return None
    if spec["face"]:
        return float(qty)
    if not spec["mul"] and not spec["div"]:
        return None
    up = [usd_close_at(px, s_, day) for s_ in spec["mul"]]
    dn = [usd_close_at(px, s_, day) for s_ in spec["div"]]
    if any(v is None for v in up + dn):
        return None
    return qty * spec["scale"] * math.prod(up) / math.prod(dn)


def usd_parts_tff(rows):
    """對沖基金口徑：{標的: {日: [(代碼, 淨口數, 合約單位欄)]}}（只有那一列有未平倉與多空才算有部位資料）。"""
    out = {}
    for x in CO.INSTRUMENTS:
        got = {}
        for code, a, b in x["legs"]:
            for (c, d), r in rows[x["rep"]].items():
                if c == code and (a is None or d >= a) and (b is None or d <= b) and r.get("oi") and r.get("l") is not None and r.get("s") is not None:
                    got[d] = [(code, r["l"] - r["s"], r.get("u") or "")]
        out[x["id"]] = got
    return out


def usd_parts_long(rows):
    """大型投機客口徑：同一個標的同時有效的每個合約各自一筆（淨口數不乘權重，各用各的規模）。"""
    out = {}
    for x in CO.INSTRUMENTS:
        got = {}
        for code, a, b, _w in CL.LEGACY.get(x["id"], []):
            for (c, d), r in rows.items():
                if c == code and (a is None or d >= a) and (b is None or d <= b) and r.get("oi") and r.get("l") is not None and r.get("s") is not None:
                    got.setdefault(d, []).append((code, r["l"] - r["s"], r.get("u") or ""))
        out[x["id"]] = got
    return out


def usd_amounts(parts, px):
    """{標的: {日: 美元（原始方向）或 None}}。"""
    out = {}
    for iid, by in parts.items():
        m = {}
        for d, legs in by.items():
            lots = [usd_lot(code, u, d, px) for code, _n, u in legs]
            m[d] = None if any(v is None for v in lots) else sum(n * v for (_c, n, _u), v in zip(legs, lots))
        out[iid] = m
    return out


def usd_markets(dates, amt):
    """{市場: [美元或 None]}（和 dates 等長）。有部位資料的標的不到一半不算；有一個算不出金額就留空；
    ABSENT_DAYS 天內出現過、這一週沒被公布的標的：上一次金額的絕對值 ≤ 其他標的金額絕對值合計 × ABSENT_MAX 當成 0，否則留空。"""
    out = {}
    for m, _ in CO.MARKETS:
        members = [x for x in CO.INSTRUMENTS if x["m"] == m]
        need = max(2, math.ceil(len(members) / 2))
        prev = {}
        col = []
        for d in dates:
            here = [x for x in members if d in amt[x["id"]]]
            v = None
            if len(here) >= need and all(amt[x["id"]][d] is not None for x in here):
                gross = sum(abs(amt[x["id"]][d]) for x in here)
                dd = dt.date.fromisoformat(d)
                ok_ = True
                for x in members:
                    k = x["id"]
                    if d in amt[k] or k not in prev or (dd - dt.date.fromisoformat(prev[k])).days > CU.ABSENT_DAYS:
                        continue
                    last = amt[k][prev[k]]
                    if last is None or abs(last) > CU.ABSENT_MAX * gross:
                        ok_ = False
                if ok_:
                    v = sum(x["orient"] * amt[x["id"]][d] for x in here)
            col.append(v)
            for x in here:
                prev[x["id"]] = d
        out[m] = col
    return out


def _yi(v):
    """美元 → 億美元（保留 6 位小數給比對用；容許誤差是半個顯示單位 0.05）。"""
    return None if v is None else round(v / CU.UNIT, 6)


def audit_usd(book, cache, site, tr, lr, dT, dL):
    C = book.check
    U = site.get("usd")
    W = site.get("weekly") or {}
    if not U or "usd" not in W:
        book.unverifiable(CAT, "金額（億美元）", None, "網站資料沒有金額（這一版還沒有，或金額那一段這次算不出來）", subject="金額", tab=TAB)
        return
    src = "CFTC 原始壓縮檔的口數與合約單位欄（data/raw/cot/*.zip）× Yahoo 日收盤快取（data/raw/daily_cascade.json、detail.json、data/raw/cot/usd_px.json）"
    px = usd_closes(cache.parent, cache)
    LW = (site.get("long") or {}).get("weekly") or {}
    for tag, basis, dates, parts, P in (("tff", "對沖基金口徑", dT, usd_parts_tff(tr), W), ("long", "大型投機客口徑", dL, usd_parts_long(lr), LW)):
        if "usd" not in P:
            book.unverifiable(CAT, f"{basis}：金額（億美元）", None, "網站沒有這個口徑的金額", subject=basis, tab=TAB)
            continue
        amt = usd_amounts(parts, px)
        mk = usd_markets(dates, amt)
        idx = {d: i for i, d in enumerate(dates)}
        split = (U.get("bond_split") or {}).get(tag)
        for j, d in enumerate(P["dates"]):
            i = idx.get(d)
            for m, mn in CO.MARKETS:
                C(CAT, f"{basis}：{mn}金額（億美元）", P["usd"][m][j], _yi(mk[m][i]) if i is not None else None, "num", nd=CU.ND, subject=mn, period=d, tab=TAB, source=src)
            if split:
                f = amt["ff"].get(d)
                t = mk["bond"][i] if i is not None else None
                C(CAT, f"{basis}：債券裡的 30 天聯邦基金（億美元）", split["ff"][j], _yi(CO.INST["ff"]["orient"] * f) if f is not None else None, "num", nd=CU.ND,
                  subject="債券", period=d, tab=TAB, source=src)
                C(CAT, f"{basis}：債券裡的美債期貨（億美元）", split["ust"][j], _yi(t - (CO.INST["ff"]["orient"] * f if f is not None else 0.0)) if t is not None else None,
                  "num", nd=CU.ND, subject="債券", period=d, tab=TAB, source=src)
        for m, mn in CO.MARKETS:
            C(CAT, f"{basis}：{mn}金額第一週", (U.get("first") or {}).get(tag, {}).get(m), next((d for d, v in zip(dates, mk[m]) if v is not None), None),
              subject=mn, tab=TAB, source=src)
        for z in U.get("sizes") or []:
            fd = min((d for d, v in amt[z["id"]].items() if v is not None), default=None)
            C(CAT, f"{basis}：金額第一週", z.get("first_tff" if tag == "tff" else "first_long"), fd, subject=z["name"], tab=TAB, source=src)
        if tag == "tff":
            for x in site.get("now") or []:
                v = amt[x["id"]].get(x.get("date"))
                C(CAT, "最新一週：金額（億美元，原始方向）", x.get("usd"), _yi(v), "num", nd=CU.ND, subject=CO.INST[x["id"]]["name"], period=x.get("date"), tab=TAB, source=src)
    book.unverifiable(CAT, "金額用的價格", json.dumps(U.get("px_until"), ensure_ascii=False),
                      "價格是 Yahoo 日收盤的快取，沒有第二個來源可比；稽核驗的是口數 × 規模 × 這份價格有沒有照規則算對", subject="金額", tab=TAB)


def label(a, b):
    """標籤規則（照網站 crisis_rules.labels 的文字另寫）。"""
    if a is None or b is None:
        return None
    d = b - a
    if abs(d) < 0.05:
        return "幾乎不變"
    if abs(b) < 0.05 and abs(a) >= 0.05:
        return "多單減到接近 0" if a > 0 else "空單補到接近 0"
    if a < 0 < b:
        return "由淨空轉淨多"
    if a > 0 > b:
        return "由淨多轉淨空"
    if a < 0:
        return "空單回補" if d > 0 else "加碼放空"
    if a > 0:
        return "加碼做多" if d > 0 else "多單減碼"
    return "轉為淨多" if b > 0 else "轉為淨空"


def _le(dates, day):
    i = bisect.bisect_right(dates, day) - 1
    return i if i >= 0 else None


def _r(v, nd):
    return None if v is None else round(v, nd)


def _corr(a, b):
    if len(a) < 10:
        return None
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if va == 0 or vb == 0:
        return None
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb)


def audit(book, cache, site, prev_path, log=print, year_now=None):
    C = book.check
    n0 = len(book.rows)
    year_now = year_now or dt.datetime.now(CO.TPE).year
    tr, files = read_tff(cache, year_now)
    dT, ST = series_tff(tr)
    cT, pT = composite(dT, ST)
    lr = read_legacy(cache, year_now)
    dL, SL = series_long(lr)
    cL, pL = composite(dL, SL)
    src = "CFTC Commitments of Traders 歷史壓縮檔（data/raw/cot/*.zip）"
    W = site["weekly"]
    C(CAT, "週數（對沖基金口徑）", site["n_weeks"], len(dT), subject="四市場合成", tab=TAB, source=src)
    C(CAT, "週日期清單（對沖基金口徑）", hashlib.sha1(json.dumps(W["dates"]).encode()).hexdigest()[:12], hashlib.sha1(json.dumps(dT).encode()).hexdigest()[:12],
      subject="四市場合成", tab=TAB, source=src, note="整串部位日的雜湊")
    C(CAT, "最新部位日", site["data_until"], dT[-1] if dT else None, subject="四市場合成", tab=TAB, source=src)
    fz = next((dT[i] for i in range(len(dT)) if any(cT[m][i] is not None for m, _ in CO.MARKETS)), None)
    C(CAT, "第一個有 z 的週", site["z_first"], fz, subject="四市場合成", tab=TAB, source=src)
    for nm, sha, n in files:
        f = next((x for x in site.get("files") or [] if x["name"] == nm), None)
        C(CAT, f"原始檔雜湊 {nm}", f and f["sha"], sha, subject="原始檔", tab=TAB, source=nm)
        C(CAT, f"原始檔取出列數 {nm}", f and f["rows"], n, subject="原始檔", tab=TAB, source=nm)
    for basis, dates, comp, pos, P in (("對沖基金口徑", dT, cT, pT, W), ("大型投機客口徑", dL, cL, pL, (site.get("long") or {}).get("weekly"))):
        if not P:
            book.unverifiable(CAT, f"{basis}週資料", None, "網站沒有這個口徑", subject=basis, tab=TAB)
            continue
        idx = {d: i for i, d in enumerate(dates)}
        for j, d in enumerate(P["dates"]):
            i = idx.get(d)
            for m, mn in CO.MARKETS:
                C(CAT, f"{basis}：{mn}合成淨部位（占未平倉 %）", P["pos"][m][j], _r(pos[m][i], 2) if i is not None else None, "pct", nd=2,
                  subject=mn, period=d, tab=TAB, source=src)
                C(CAT, f"{basis}：{mn}合成 z", P["comp"][m][j], _r(comp[m][i], 2) if i is not None else None, "num", nd=2, subject=mn, period=d, tab=TAB, source=src)
    for x in site["insts"]:
        S = ST[x["id"]]
        have = [k for k, v in enumerate(S["npct"]) if v is not None]
        C(CAT, "有資料的週數", x["weeks"], len(have), subject=x["name"], tab=TAB, source=src)
        C(CAT, "第一週", x["first"], dT[have[0]] if have else None, subject=x["name"], tab=TAB, source=src)
        C(CAT, "最後一週", x["last"], dT[have[-1]] if have else None, subject=x["name"], tab=TAB, source=src)
    for x in (site.get("long") or {}).get("insts") or []:
        S = SL[x["id"]]
        have = [k for k, v in enumerate(S["npct"]) if v is not None]
        nm = CO.INST[x["id"]]["name"]
        C(CAT, "大型投機客口徑：有資料的週數", x["weeks"], len(have), subject=nm, tab=TAB, source=src)
        C(CAT, "大型投機客口徑：第一週", x["first"], dL[have[0]] if have else None, subject=nm, tab=TAB, source=src)
    for x in site["now"]:
        S = ST[x["id"]]
        nm = CO.INST[x["id"]]["name"]
        i = next((k for k in range(len(dT) - 1, -1, -1) if S["npct"][k] is not None), None)
        j = i - CO.CHG_WEEKS if i is not None else None
        C(CAT, "最新一週：部位日", x["date"], dT[i] if i is not None else None, subject=nm, tab=TAB, source=src)
        if i is None:
            continue
        C(CAT, "最新一週：淨部位（口）", x["net"], S["net"][i], subject=nm, period=dT[i], tab=TAB, source=src)
        C(CAT, "最新一週：未平倉（口）", x["oi"], S["oi"][i], subject=nm, period=dT[i], tab=TAB, source=src)
        C(CAT, "最新一週：淨部位占未平倉 %", x["npct"], _r(S["npct"][i], 1), "pct", nd=1, subject=nm, period=dT[i], tab=TAB, source=src)
        C(CAT, "最新一週：3 年百分位", x["pct"], _r(S["pct"][i], 0), "num", nd=0, subject=nm, period=dT[i], tab=TAB, source=src)
        C(CAT, "最新一週：3 年 z", x["z"], _r(S["z"][i], 2), "num", nd=2, subject=nm, period=dT[i], tab=TAB, source=src)
        C(CAT, "最新一週：資產管理淨部位 %", x["am"], _r(S["am"][i], 1), "pct", nd=1, subject=nm, period=dT[i], tab=TAB, source=src)
        C(CAT, "最新一週：近 13 週變化", x["chg13"], _r(S["npct"][i] - S["npct"][j], 1) if j is not None and j >= 0 and S["npct"][j] is not None else None,
          "pct", nd=1, subject=nm, period=dT[i], tab=TAB, source=src)

    # ── 金額（億美元；規格 Z）──
    audit_usd(book, cache, site, tr, lr, dT, dL)

    # ── 危機／修正表、分期 ──
    B = {"tff": (dT, ST, cT, pT), "long": (dL, SL, cL, pL)}

    def table(c, basis, out_prefix, page_m, page_i, pre_rep, tr_rep):
        dates, S, comp, pos = B[basis]
        pre = (dt.date.fromisoformat(c["start"]) - dt.timedelta(days=28)).isoformat()
        i0, i1 = _le(dates, pre), _le(dates, c["trough_date"])
        sub = c["name"]
        C(CAT, f"{out_prefix}起算部位日（段前 4 週）", pre_rep, dates[i0] if i0 is not None else None, subject=sub, tab=TAB, source=src)
        C(CAT, f"{out_prefix}低點部位日", tr_rep, dates[i1] if i1 is not None else None, subject=sub, tab=TAB, source=src)
        if i0 is None or i1 is None:
            return None
        res = {}
        for m, mn in CO.MARKETS:
            a, b = pos[m][i0], pos[m][i1]
            za, zb = comp[m][i0], comp[m][i1]
            pm = page_m[m]
            C(CAT, f"{out_prefix}{mn} 起點", pm["pos0"], _r(a, 2), "pct", nd=2, subject=sub, tab=TAB, source=src)
            C(CAT, f"{out_prefix}{mn} 終點", pm["pos1"], _r(b, 2), "pct", nd=2, subject=sub, tab=TAB, source=src)
            C(CAT, f"{out_prefix}{mn} 變化", pm["d_pos"], _r(b - a, 2) if None not in (a, b) else None, "pct", nd=2, subject=sub, tab=TAB, source=src)
            if "z0" in pm:
                C(CAT, f"{out_prefix}{mn} 起點 z", pm["z0"], _r(za, 2), "num", nd=2, subject=sub, tab=TAB, source=src)
                C(CAT, f"{out_prefix}{mn} 終點 z", pm["z1"], _r(zb, 2), "num", nd=2, subject=sub, tab=TAB, source=src)
            C(CAT, f"{out_prefix}{mn} 標籤", pm.get("label"), label(_r(a, 2), _r(b, 2)), subject=sub, tab=TAB, source="寫死的標籤規則")
            res[m] = _r(b - a, 2) if None not in (a, b) else None
        if page_i is not None:
            mine = {}
            full = not out_prefix       # 危機並排只列三個標的，不比標的數
            for x in CO.INSTRUMENTS:
                a, b = S[x["id"]]["npct"][i0], S[x["id"]]["npct"][i1]
                if a is not None and b is not None:
                    mine[x["id"]] = (round(a, 1), round(b, 1), round(b - a, 1))
            if full:
                C(CAT, f"{out_prefix}有資料的標的數", len(page_i), len(mine), subject=sub, tab=TAB, source=src)
            for k, v in page_i.items():
                o = mine.get(k)
                nm = CO.INST[k]["name"]
                C(CAT, f"{out_prefix}{nm} 起點", v["a"], o and o[0], "pct", nd=1, subject=sub, tab=TAB, source=src)
                C(CAT, f"{out_prefix}{nm} 終點", v["b"], o and o[1], "pct", nd=1, subject=sub, tab=TAB, source=src)
                C(CAT, f"{out_prefix}{nm} 變化", v["d"], o and o[2], "pct", nd=1, subject=sub, tab=TAB, source=src)
                if "label" in v:
                    C(CAT, f"{out_prefix}{nm} 標籤", v["label"], label(o[0], o[1]) if o else None, subject=sub, tab=TAB, source="寫死的標籤規則")
        return res

    corr_d = {m: [] for m, _ in CO.MARKETS}
    for c in site.get("crisis") or []:
        basis = c.get("basis") or "tff"
        t0 = dT[0] if dT else None
        pre = (dt.date.fromisoformat(c["start"]) - dt.timedelta(days=28)).isoformat()
        C(CAT, "口徑（2006-06 以後開始的段用對沖基金口徑）", basis, "tff" if t0 and pre >= t0 else "long", subject=c["name"], tab=TAB)
        res = table(c, basis, "", c["markets"], c["insts"], c["pre_rep"], c["trough_rep"])
        if res and c.get("group") == "correction":
            for m in res:
                if res[m] is not None:
                    corr_d[m].append(res[m])
        if c.get("alt_long"):
            table(c, "long", "對照（大型投機客）：", c["alt_long"]["markets"], None, c["alt_long"]["pre_rep"], c["alt_long"]["trough_rep"])
        dates, S, comp, pos = B[basis]
        idx = {d: i for i, d in enumerate(dates)}
        for ph in c.get("phases") or []:
            i0, i1 = idx.get(ph["a"]), idx.get(ph["b"])
            sub = f"{c['name']}｜{ph['name']}"
            if i0 is None or i1 is None:
                book.failed(CAT, "分期的部位日", f"{ph['a']}→{ph['b']}", None, subject=sub, tab=TAB, note="部位日不在週資料裡")
                continue
            C(CAT, "分期：週數", ph["weeks"], i1 - i0, subject=sub, tab=TAB, source=src)
            for m, mn in CO.MARKETS:
                a, b = pos[m][i0], pos[m][i1]
                pm = ph["markets"][m]
                C(CAT, f"分期：{mn} 起點", pm["a"], _r(a, 1), "pct", nd=1, subject=sub, tab=TAB, source=src)
                C(CAT, f"分期：{mn} 終點", pm["b"], _r(b, 1), "pct", nd=1, subject=sub, tab=TAB, source=src)
                C(CAT, f"分期：{mn} 變化", pm["d"], _r(b - a, 1) if None not in (a, b) else None, "pct", nd=1, subject=sub, tab=TAB, source=src)
                C(CAT, f"分期：{mn} 標籤", pm["label"], label(a, b), subject=sub, tab=TAB, source="寫死的標籤規則")
        if c.get("px"):
            book.unverifiable(CAT, "同期價格（S&P、10 年殖利率、美元指數、黃金）", json.dumps(c["px"], ensure_ascii=False),
                              "價格來自系統既有的 Yahoo 日線快取，不是 CFTC 原始檔；本稽核沒有獨立來源可比", subject=c["name"], tab=TAB)
    cs = site.get("crisis_summary") or {}
    for m, mn in CO.MARKETS:
        x = (cs.get("markets") or {}).get(m)
        if not x:
            continue
        v = corr_d[m]
        C(CAT, f"修正組總結：{mn} 段數", x["n"], len(v), subject="修正組總結", tab=TAB)
        C(CAT, f"修正組總結：{mn} 下降段數", x["n_down"], sum(1 for y in v if y < 0), subject="修正組總結", tab=TAB)
        C(CAT, f"修正組總結：{mn} 中位數", x["median"], round(statistics.median(v), 1) if v else None, "pct", nd=1, subject="修正組總結", tab=TAB)
    for sg in (site.get("crisis_compare") or {}).get("segs") or []:
        c = next((x for x in site["crisis"] if x["id"] == sg["id"]), None)
        if c is None:
            continue
        table(dict(c, name=f"危機並排｜{c['name']}"), "long", "危機並排（大型投機客）：", sg["long"]["markets"], sg["long"]["insts"] and
              {k: v for k, v in sg["long"]["insts"].items() if v}, sg["pre_rep"], sg["trough_rep"])

    # ── 平時逐年表 ──
    N = site.get("normal")
    if N:
        spans = [(s["a"], s["b"]) for s in N["spans"]]
        inseg = [any(a <= d <= b for a, b in spans) for d in dL]
        nn = sum(1 for v in inseg if not v)
        C(CAT, "平時：總週數", N["n_weeks"], len(dL), subject="平時", tab=TAB, source=src)
        C(CAT, "平時：平時週數", N["n_normal"], nn, subject="平時", tab=TAB, source=src, note="段（S&P 500 高點→低點）照網站 normal.spans")
        C(CAT, "平時：占比 %", N["share"], round(100.0 * nn / len(dL), 1) if dL else None, "pct", nd=1, subject="平時", tab=TAB)
        for yr in N["years"]:
            y = yr["y"]
            ii = [i for i, d in enumerate(dL) if d[:4] == str(y)]
            sub = f"平時逐年表｜{y}"
            C(CAT, "週數", yr["weeks"], len(ii), subject=sub, period=y, tab=TAB, source=src)
            C(CAT, "不在段內的週數", yr["normal"], sum(1 for i in ii if not inseg[i]), subject=sub, period=y, tab=TAB, source=src)
            if not ii:
                continue
            ie = ii[-1]
            ib = _le(dL, f"{y - 1}-12-31")
            ib = ib if ib is not None and dL[ib][:4] == str(y - 1) else ii[0]
            for m, mn in CO.MARKETS:
                v = [pL[m][i] for i in ii if pL[m][i] is not None]
                a, b = pL[m][ib], pL[m][ie]
                C(CAT, f"{mn} 年平均", yr["markets"][m]["avg"], round(sum(v) / len(v), 1) if v else None, "pct", nd=1, subject=sub, period=y, tab=TAB, source=src)
                C(CAT, f"{mn} 年變化", yr["markets"][m]["chg"], round(b - a, 1) if None not in (a, b) else None, "pct", nd=1, subject=sub, period=y, tab=TAB, source=src)
            book.unverifiable(CAT, "同期價格與聯準會", json.dumps(dict(px=yr.get("px"), fed=yr.get("fed")), ensure_ascii=False),
                              "價格來自系統的 Yahoo 日線快取、聯準會事件來自央行政策模組，不是 CFTC 原始檔；沒有獨立來源可比", subject=sub, period=y, tab=TAB)

    # ── 兩口徑相關 ──
    O = site.get("overlap")
    if O:
        il = {d: i for i, d in enumerate(dL)}
        common = [(i, il[d]) for i, d in enumerate(dT) if d in il]

        def stats(va, vb):
            pr = [(va[i], vb[j]) for i, j in common if va[i] is not None and vb[j] is not None]
            ch = []
            for k in range(13, len(common)):
                (i0, j0), (i1, j1) = common[k - 13], common[k]
                if None not in (va[i0], va[i1], vb[j0], vb[j1]):
                    ch.append((va[i1] - va[i0], vb[j1] - vb[j0]))
            c = _corr([p[0] for p in pr], [p[1] for p in pr])
            c13 = _corr([p[0] for p in ch], [p[1] for p in ch])
            return len(pr), c, c13, (sum(b - a for a, b in pr) / len(pr) if pr else None)
        C(CAT, "重疊週數", O["n"], len(common), subject="兩口徑相關", tab=TAB, source=src)
        for key, page, va, vb, nm in ([("m", O["markets"][m], pT[m], pL[m], mn) for m, mn in CO.MARKETS]
                                      + [("i", O["insts"][x["id"]], ST[x["id"]]["npct"], SL[x["id"]]["npct"], x["name"]) for x in CO.INSTRUMENTS]):
            n, c, c13, d = stats(va, vb)
            sub = f"兩口徑相關｜{nm}"
            C(CAT, "重疊週數", page["n"], n, subject=sub, tab=TAB, source=src)
            C(CAT, "水準相關係數", page["corr"], _r(c, 2), "num", nd=2, subject=sub, tab=TAB, source=src)
            C(CAT, "13 週變化相關係數", page["corr13"], _r(c13, 2), "num", nd=2, subject=sub, tab=TAB, source=src)
            C(CAT, "平均差（大型投機客 − 對沖基金）", page["diff"], _r(d, 1), "pct", nd=1, subject=sub, tab=TAB, source=src)

    # ── 事前登記檢定：只看和上一版相同 ──
    T = site.get("test")
    if T:
        h = hashlib.sha256(json.dumps(dict(cells=T.get("cells"), pooled=T.get("pooled"), m=T.get("m"), n_sig=T.get("n_sig")), sort_keys=True,
                                      ensure_ascii=False).encode()).hexdigest()[:16]
        prev = None
        try:
            prev = json.loads(prev_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prev = None
        if prev is None:
            book.unverifiable(CAT, "事前登記檢定結果和上一版相同", h, "第一次執行，沒有上一版可比（這次的雜湊已存下，下次起比對）", subject="事前登記檢定", tab=TAB)
        elif prev.get("data_until") != site.get("data_until"):
            book.unverifiable(CAT, "事前登記檢定結果和上一版相同", h, f"資料多了新的週（上一版到 {prev.get('data_until')}、這版到 {site.get('data_until')}），結果本來就會變",
                              subject="事前登記檢定", tab=TAB)
        else:
            C(CAT, "事前登記檢定結果和上一版相同", h, prev.get("hash"), subject="事前登記檢定", tab=TAB, note="cells＋pooled＋m＋n_sig 的雜湊")
        try:
            prev_path.parent.mkdir(parents=True, exist_ok=True)
            prev_path.write_text(json.dumps(dict(hash=h, data_until=site.get("data_until")), ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    log(f"[audit cot] 完成：{len(book.rows) - n0} 筆")
