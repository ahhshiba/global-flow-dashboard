"""熱錢部位的長歷史（2026-11-26，規格 G）：CFTC 舊口徑（Legacy，Futures-only）1995 起，危機／修正分組、段內分期、平時走向。

為什麼要舊口徑：TFF（金融期貨）與 Disaggregated（商品）2006-06 才開始；擁有者要從 2000 年 .com 泡沫看起。
舊口徑只有「非商業（Non-Commercial）＝大型投機客」一類：對沖基金、CTA 和其他投機者都在裡面（金融期貨的資產管理也多半算這一類），
所以它和 2006 起的 Leveraged Funds／Managed Money **不是同一群人**。兩組序列並存、不接在一起；重疊期（2006-06 起）逐標的算相關與平均差寫在頁面上。

全部敘述由下面寫死的規則從資料產生，不臆測原因。這裡都是事後描述（可以用低點之後、整段結束之後的資料），
不影響 gfd/cot.py 的「現在熱錢在哪裡」與事前登記的檢定（PREREG、run_test 一行都沒動）。

資料：www.cftc.gov/files/dea/history/ deacot1986_2016.zip（1986～2016，一檔）＋ deacot2017.zip … deacotYYYY.zip（每年一檔），
檔名 2026-11-26 由 https://www.cftc.gov/MarketReports/CommitmentsofTraders/HistoricalCompressed/index.htm 的「Futures Only Reports」確認；
只取 1995 年以後。抓取規則同 gfd/cot.py 的 Fetcher（通用 UA、兩次請求至少相隔 2.1 秒、快取 data/raw/cot/、被擋即停）。
"""
import bisect
import csv
import datetime as dt
import hashlib
import io
import json
import math
import pathlib
import zipfile

import numpy as np

from . import cot as C

ROOT = C.ROOT
LONG_START = "1995-01-01"
CRISIS_DD = 30.0          # S&P 500 高點 → 低點跌幅 ≥ 30%＝全球性危機
CORR_DD = 10.0            # 10～30%＝修正（< 10% 的段不列）
LOW_CORR = 0.5            # 重疊期相關 < 0.5 的標的標出來
MAX_CUTS = 4              # 段內分期最多用幾個事件日
SMALL_N = 52              # 平時分組：少於 52 週標「樣本少」
EXTRA_EVENTS = ROOT / "settings" / "knowledge" / "cot_extra_events.toml"
LEG_DATE = "As of Date in Form YYYY-MM-DD"
LEG_COLS = dict(oi="Open Interest (All)", l="Noncommercial Positions-Long (All)", s="Noncommercial Positions-Short (All)")


def legacy_files(year_now):
    return [("leg", "deacot1986_2016.zip")] + [("leg", f"deacot{y}.zip") for y in range(C.FIRST_YEAR_SPLIT, year_now + 1)]


# 舊口徑的合約對應（現有 27 個標的裡當時存在的；代碼 2026-11-26 由原始檔逐一確認）。
# 每段 (代碼, 起, 迄, 權重)：同一週有好幾段同時有效的，多空與未平倉都乘上權重後相加（大合約換成小合約的口數）。
LEGACY = {
    "eur": [("094741", None, "1998-12-29", 1), ("099741", "1999-01-05", None, 1)],
    "jpy": [("097741", None, None, 1)], "gbp": [("096742", None, None, 1)], "chf": [("092741", None, None, 1)],
    "aud": [("232741", None, None, 1)], "cad": [("090741", None, None, 1)], "mxn": [("095741", None, None, 1)],
    "dxy": [("098662", None, None, 1)],
    "ust2": [("042601", None, None, 1)], "ust5": [("044601", None, None, 1)], "ust10": [("043602", None, None, 1)],
    "tbond": [("020601", None, None, 1)], "ultra": [("020604", None, None, 1)], "ff": [("045601", None, None, 1)],
    "es": [("138741", None, None, 5), ("13874A", None, None, 1)],
    "nq": [("209741", None, None, 5), ("209742", None, None, 1)],
    "rty": [("239741", None, "2008-09-09", 5), ("239742", None, "2008-09-09", 1), ("23977A", "2008-09-16", "2017-09-05", 1),
            ("239742", "2017-09-12", None, 1)],
    "nk": [("240741", None, "2004-11-23", 1), ("240743", "2004-11-30", None, 1)],
    "vix": [("1170E1", None, None, 1)],
    "wti": [("067651", None, None, 1)], "ng": [("023651", None, None, 1)], "gold": [("088691", None, None, 1)],
    "silver": [("084691", None, None, 1)], "copper": [("085692", None, None, 1)],
    "corn": [("002601", None, "1997-12-30", 1), ("002602", "1998-01-06", None, 1)],
    "soy": [("005601", None, "1997-12-30", 1), ("005602", "1998-01-06", None, 1)],
    "wheat": [("001611", None, "1997-12-30", 1), ("001612", "1998-01-06", None, 1)],
}
LEG_CODES = sorted({c for v in LEGACY.values() for c, _, _, _ in v})
LONG_NOTES = [
    "口徑：舊口徑只有「非商業（Non-Commercial）」一類＝大型投機客（對沖基金、CTA、其他投機者；金融期貨的資產管理多半也在這類）。"
    "和 2006 起的 Leveraged Funds（金融）／Managed Money（商品）不是同一群人，所以兩組序列並存、不接在一起。淨部位＝非商業多單 − 空單（不含價差部位）÷ 未平倉。",
    "歐元：1999-01 以前用德國馬克（094741，到 1998-12-29），1999-01-05 起用歐元（099741）；代碼 099741 在 1986 年是歐洲通貨單位（ECU），那段不在 1995 年以後。",
    "S&P 500：大合約（138741，每點 250 美元，2021-09 下市）× 5 ＋ E-mini（13874A，每點 50 美元，1997-09 起）換成 E-mini 口數後相加；"
    "那斯達克 100 同樣是大合約（209741，到 2015-06）× 5 ＋ E-mini（209742，1999-06 起）。2006 起的口徑只用 E-mini，所以兩個口徑在股票上本來就不完全相同。",
    "羅素 2000：2008-09-09 以前大合約（239741）× 5 ＋ 迷你（239742）；2008-09-16～2017-09-05 用 ICE（23977A）；2017-09-12 起回到 CME（239742），接點同 2006 起的口徑。",
    "日經：2004-11-23 以前用美元計價（240741），2004-11-30 起改用日圓計價（240743，和 2006 起的口徑同一個合約）。",
    "玉米、黃豆、堪薩斯小麥 1998-01 換過代碼（002601→002602、005601→005602、001611→001612），是同一個合約重新編號，照實接起來。",
    "Ultra Bond 2010-03 起、VIX 期貨 2004-07 起、墨西哥披索 1995-05 起、那斯達克 100 1996-04 起才有；沒有資料的標的不算進市場平均（市場內至少一半的標的有資料才算）。",
    "歐洲美元利率期貨（132741）不在現有 27 個標的裡（2023-06 停止），沒有加進來，兩個口徑的債券市場平均才是同一組標的。",
]
# 熱錢部位分頁自己的段名（只在這裡用；事件研究分頁的段名不變）：段內有這個事件就用這個名字
COT_SEG_NAMES = {"fedcut01": "2000–02 .com 泡沫破裂", "russia98": "1998 俄羅斯違約", "ltcm98": "1998 LTCM 紓困後"}
PRE_WHY = ("起算點＝段開始前 4 週的部位日：部位每週二才有一筆，段開始那週的部位可能已經反應了消息，往前退 4 週才是「出事之前」的部位；"
           "它不是 S&P 500 的高點日（高點可能早很多，例如 2008 那段的高點在 2007-10）。")
TABLE_NOTE = "這張表是熱錢（對沖基金；2006 年以前是大型投機客）期貨部位的變化，不是價格漲跌；正數可能只是空單變少。"
BASIS_NAME = {"tff": "對沖基金口徑（Leveraged Funds／Managed Money，2006 起）", "long": "大型投機客口徑（非商業，1995 起）"}
FED_NAME = {"up": "升息期", "down": "降息期", "hold": "不動期"}
SMA_NAME = {True: "S&P 500 在 200 日線上", False: "S&P 500 在 200 日線下"}
BASIS_TRADE = "提醒：美債期貨的空單很大部分是基差交易（買現貨、賣期貨），債券淨部位為負多半不是看空美債。"


# ───────────────────────── 舊口徑：解析與整理 ─────────────────────────

def parse_legacy_zip(body, codes=None, since=LONG_START):
    """舊口徑 zip → {(代碼, 部位日 ISO): dict(oi, l, s, name)}；只留 codes 裡、since 以後的列。欄名前後的空白去掉。"""
    codes = set(codes or LEG_CODES)
    out = {}
    z = zipfile.ZipFile(io.BytesIO(body))
    for nm in z.namelist():
        with z.open(nm) as f:
            rd = csv.reader(io.TextIOWrapper(f, encoding="latin-1", newline=""))
            head = [h.strip() for h in next(rd, [])]
            ix = {h: k for k, h in enumerate(head)}
            need = ["CFTC Contract Market Code", LEG_DATE] + list(LEG_COLS.values())
            if any(k not in ix for k in need):
                continue
            for row in rd:
                if len(row) < len(head):
                    continue
                c = row[ix["CFTC Contract Market Code"]].strip()
                if c not in codes:
                    continue
                d = row[ix[LEG_DATE]].strip()[:10]
                if len(d) != 10 or d < since:
                    continue
                rec = {k: C._int(row[ix[v]]) for k, v in LEG_COLS.items()}
                rec["name"] = row[ix["Market and Exchange Names"]].strip() if "Market and Exchange Names" in ix else ""
                rec["units"] = " ".join(row[ix["Contract Units"]].split()) if "Contract Units" in ix else ""   # 合約單位欄（換算金額用）
                out[(c, d)] = rec
    return out


def extract_legacy(cache=C.CACHE, year_now=None):
    """讀全部已快取的舊口徑 zip（依內容雜湊快取取出結果）。回傳 (rows {(代碼, 日): rec}, files [(檔名, 雜湊, 列數)])。"""
    cache = pathlib.Path(cache)
    year_now = year_now or dt.datetime.now(C.TPE).year
    rows, files = {}, []
    key = hashlib.sha1((",".join(LEG_CODES) + LONG_START + "|units1").encode()).hexdigest()[:8]     # units1：2026-12-06 起每列多存合約單位欄
    for _, name in legacy_files(year_now):
        p = cache / name
        if not p.exists():
            continue
        body = p.read_bytes()
        h = hashlib.sha1(body).hexdigest()[:12]
        ep = cache / "extract" / f"{name}.leg{key}.json"
        got = None
        try:
            obj = json.loads(ep.read_text(encoding="utf-8"))
            if obj.get("sha") == h:
                got = {(c, d): v for c, d, v in obj["rows"]}
        except (OSError, ValueError, KeyError, TypeError):
            got = None
        if got is None:
            got = parse_legacy_zip(body)
            try:
                ep.parent.mkdir(parents=True, exist_ok=True)
                tmp = ep.with_name(ep.name + ".tmp")
                tmp.write_text(json.dumps(dict(sha=h, rows=[[c, d, v] for (c, d), v in sorted(got.items())]), ensure_ascii=False), encoding="utf-8")
                tmp.replace(ep)
            except OSError:
                pass
        rows.update(got)
        files.append((name, h, len(got)))
    return rows, files


def _active(leg, d):
    _c, a, b, _w = leg
    return (a is None or d >= a) and (b is None or d <= b)


def composite(dates, S):
    """四大市場合成（同 gfd/cot.py prepare：依 orient 翻方向後平均；市場內至少一半的標的有資料才算）。"""
    comp, pos, cnt = {}, {}, {}
    for mk, _ in C.MARKETS:
        ids = [x["id"] for x in C.INSTRUMENTS if x["m"] == mk]
        need = max(2, math.ceil(len(ids) / 2))
        cz, cp, cn = [], [], []
        for i in range(len(dates)):
            zs = [C.INST[k]["orient"] * S[k]["z"][i] for k in ids if S[k]["z"][i] is not None]
            ps = [C.INST[k]["orient"] * S[k]["npct"][i] for k in ids if S[k]["npct"][i] is not None]
            cz.append(sum(zs) / len(zs) if len(zs) >= need else None)
            cp.append(sum(ps) / len(ps) if len(ps) >= need else None)
            cn.append(len(ps))
        comp[mk], pos[mk], cnt[mk] = cz, cp, cn
    return comp, pos, cnt


def prepare_long(rows):
    """舊口徑 rows → 和 gfd/cot.py prepare 同形狀的週資料（dates、S[id]{net,npct,oi,code,pct,z}、comp、pos、cnt）。只用當週以前算百分位與 z。"""
    dates = sorted({d for (_c, d) in rows})
    S = {}
    for x in C.INSTRUMENTS:
        legs = LEGACY.get(x["id"], [])
        net, npct, oi, code, parts = [], [], [], [], []
        for d in dates:
            nv, ov, used, pp = 0, 0, [], []
            for leg in legs:
                if not _active(leg, d):
                    continue
                rec = rows.get((leg[0], d))
                if not rec or not rec.get("oi") or rec.get("l") is None or rec.get("s") is None:
                    continue
                nv += leg[3] * (rec["l"] - rec["s"])
                ov += leg[3] * rec["oi"]
                used.append(leg[0] if leg[3] == 1 else f"{leg[0]}×{leg[3]}")
                pp.append((leg[0], rec["l"] - rec["s"], rec.get("units") or ""))     # 換算金額用：每個合約自己的淨口數（沒有乘權重）與合約單位欄
            if used and ov > 0:
                net.append(nv), npct.append(100.0 * nv / ov), oi.append(ov), code.append("+".join(used)), parts.append(pp)
            else:
                net.append(None), npct.append(None), oi.append(None), code.append(None), parts.append(None)
        pct, z = C.roll_stats(dates, npct)
        S[x["id"]] = dict(net=net, npct=npct, oi=oi, code=code, pct=pct, z=z, parts=parts)
    comp, pos, cnt = composite(dates, S)
    return dict(dates=dates, S=S, comp=comp, pos=pos, cnt=cnt)


def _corr(a, b):
    if len(a) < 10:
        return None
    a, b = np.asarray(a, float), np.asarray(b, float)
    if a.std() == 0 or b.std() == 0:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def overlap(Pt, Pl):
    """重疊期（兩個口徑都有的週）逐標的與四市場合成：水準相關、13 週變化相關、平均差（舊口徑 − 2006 起口徑，個百分點）。"""
    if not Pt["dates"] or not Pl["dates"]:
        return None
    il = {d: i for i, d in enumerate(Pl["dates"])}
    common = [(i, il[d]) for i, d in enumerate(Pt["dates"]) if d in il]
    if not common:
        return None

    def stats(va, vb):
        pr = [(va[i], vb[j]) for i, j in common if va[i] is not None and vb[j] is not None]
        ch = []
        for k in range(13, len(common)):
            (i0, j0), (i1, j1) = common[k - 13], common[k]
            if None not in (va[i0], va[i1], vb[j0], vb[j1]):
                ch.append((va[i1] - va[i0], vb[j1] - vb[j0]))
        c = _corr([p[0] for p in pr], [p[1] for p in pr])
        c13 = _corr([p[0] for p in ch], [p[1] for p in ch])
        return dict(n=len(pr), corr=C.r(c, 2), corr13=C.r(c13, 2),
                    diff=C.r(float(np.mean([b - a for a, b in pr])), 1) if pr else None, low=bool(c is None or c < LOW_CORR))
    mk = {m: stats(Pt["pos"][m], Pl["pos"][m]) for m, _ in C.MARKETS}
    ins = {x["id"]: stats(Pt["S"][x["id"]]["npct"], Pl["S"][x["id"]]["npct"]) for x in C.INSTRUMENTS}
    a, b = Pt["dates"][common[0][0]], Pt["dates"][common[-1][0]]
    low = [C.INST[k]["name"] + (f" {v['corr']:+.2f}" if v["corr"] is not None else "（算不出來）") for k, v in ins.items() if v["n"] and v["low"]]
    text = (f"兩個口徑在重疊期（{a}～{b}，{len(common)} 週）四大市場合成的相關係數："
            + "、".join(f"{C.MARKET_NAME[m]} {mk[m]['corr']:+.2f}" if mk[m]["corr"] is not None else f"{C.MARKET_NAME[m]} —" for m, _ in C.MARKETS)
            + "（水準）；13 週變化的相關："
            + "、".join(f"{C.MARKET_NAME[m]} {mk[m]['corr13']:+.2f}" if mk[m]["corr13"] is not None else f"{C.MARKET_NAME[m]} —" for m, _ in C.MARKETS)
            + "。平均差（大型投機客 − 對沖基金，個百分點）："
            + "、".join(f"{C.MARKET_NAME[m]} {mk[m]['diff']:+.1f}" for m, _ in C.MARKETS if mk[m]["diff"] is not None) + "。")
    text2 = (f"相關低於 {LOW_CORR} 的標的（{len(low)} 個／{sum(1 for v in ins.values() if v['n'])} 個）：" + "、".join(low) + "。" if low
             else f"每個標的的重疊期相關都在 {LOW_CORR} 以上。")
    return dict(first=a, last=b, n=len(common), markets=mk, insts=ins, low_corr=LOW_CORR, text=[text, text2])


# ───────────────────────── 段：1995 起的危機與修正 ─────────────────────────

def lib_events():
    """事件庫（settings/knowledge/events.toml，含人工新增）：id、date、name、cat。"""
    try:
        from . import settings as ST
        return [dict(id=e["id"], date=e["date"], name=e["name"], cat=e.get("cat")) for e in ST.cur().events]
    except Exception:  # noqa: BLE001
        return []


def extra_events(path=EXTRA_EVENTS):
    try:
        import tomllib
        d = tomllib.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, ImportError):
        return []
    return [dict(e, extra=True) for e in d.get("event", []) if e.get("id") and e.get("date") and e.get("url")]


def long_segments(daily, events, since=LONG_START):
    """1995 起的段（規則同 gfd/casestudy.py crisis_segments，只是事件從 1995 起；事件研究分頁的「近 20 年前 10 大」不受影響）。
    回傳 (跌幅 ≥ 10% 的段（依開始日排序，含 group）, 事件 id → 事件後 60 日 S&P 最大跌幅)。"""
    from . import casestudy as CSY
    recs = {k: CSY._rec(daily, k, clean=True) for k in ("^GSPC", "^VIX")}
    recs = {k: v for k, v in recs.items() if v}
    if "^GSPC" not in recs:
        return [], {}
    ctx = dict(recs=recs, impacts={})
    last = recs["^GSPC"]["dates"][-1]
    rows = []
    for e in events:
        if since <= e["date"] <= last:
            rows.append(dict(id=e["id"], date=e["date"], name=e["name"], **CSY.list_impact(e, ctx)))
    segs = CSY.crisis_segments(rows, ctx)
    out = []
    for s in segs:
        if (s.get("dd") or 0) < CORR_DD:
            continue
        ids = [e["id"] for e in s["events"]]
        nm = next((COT_SEG_NAMES[i] for i in ids if i in COT_SEG_NAMES), None)
        out.append(dict(s, name=nm or s["name"], group="crisis" if s["dd"] >= CRISIS_DD else "correction"))
    out.sort(key=lambda s: s["start"])
    return out, {x["id"]: x.get("spx_dd") for x in rows}


def pos_label(a, b):
    """寫死的標籤：跨過 0 優先；同號時看絕對值變大或變小。"""
    if a is None or b is None:
        return None
    d = b - a
    if abs(d) < 0.05:
        return "幾乎不變"
    if abs(b) < 0.05 and abs(a) >= 0.05:      # 終點四捨五入後是 0.0：不說「轉成另一邊」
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


PX = [("spx", ("d", "^GSPC"), "%", "S&P 500"), ("us10y", ("d", "^TNX"), "bp", "美國 10 年殖利率"),
      ("dxy", ("d", "DX-Y.NYB"), "%", "美元指數"), ("gold", ("d", "GC=F"), "%", "黃金")]
PX_NOTE = ("價格是系統既有的 Yahoo 日線，取部位日那一週的週五收盤（不連網）；黃金 2000-08-29 以前用倫敦黃金下午定盤價接在 GC=F 前面；"
           "美國 10 年殖利率是變化（bp），殖利率下跌＝債券價格上漲。")


def px_change(prices, key, unit, d0, d1):
    p = prices.get(key)
    if not p or not p[0]:
        return None
    a, b = C._fri_close(p[0], p[1], d0), C._fri_close(p[0], p[1], d1)
    if a is None or b is None or not a:
        return None
    return C.r((b - a) * 100.0, 0) if unit == "bp" else C.r(100.0 * (b / a - 1), 1)


def px_window(prices, d0, d1):
    return {k: px_change(prices, key, u, d0, d1) for k, key, u, _ in PX}


def idx_of(dates, day):
    return dates.index(day)


def _rep(dates, day):
    i = C._last_le(dates, day)
    return dates[i] if i is not None else None


def enrich(c, g, P, prices, spx_dd_of, extras, lib):
    """crisis_table 一列再加：口徑、分組、每格的標籤、同窗價格、段名日期說明、段內分期與折線圖上的事件線。"""
    dates = P["dates"]
    for m, _ in C.MARKETS:
        x = c["markets"][m]
        x["label"] = pos_label(x["pos0"], x["pos1"])
    for k, v in c["insts"].items():
        v["label"] = pos_label(v["a"], v["b"])
    c["group"] = g["group"]
    c["px"] = px_window(prices, c["pre_rep"], c["trough_rep"])
    evs = sorted(g.get("events") or [], key=lambda e: e["date"])
    first = next((e for e in evs if not e.get("rebound")), evs[0] if evs else None)
    c["start_event"] = dict(name=first["name"], date=first["date"]) if first else None
    # 段內分期：事件日對應到「公布日當天或之前最後一個部位日」，落在段開始那週之後、低點那週之前的才當分期點
    st_rep, tr_rep = c.get("start_rep") or c["pre_rep"], c["trough_rep"]
    st_day = c["start_event"]["date"] if c["start_event"] else c["start"]      # 段開始的事件本身（和它同一天的）不當分期點
    cand = []
    for e in extras:
        rp = _rep(dates, e["date"])
        if rp and st_rep < rp < tr_rep and e["date"] > st_day:
            cand.append(dict(e, rep=rp, rank=(0, 0)))
    for e in lib:
        if not (st_day < e["date"] <= c["trough_date"]):
            continue
        rp = _rep(dates, e["date"])
        if rp and st_rep < rp < tr_rep:
            cand.append(dict(e, rep=rp, rank=(1, -(spx_dd_of.get(e["id"]) or 0))))
    cuts, seen = [], set()
    for e in sorted(cand, key=lambda e: (e["rank"], e["date"])):
        if e["rep"] in seen or len(cuts) >= MAX_CUTS:
            continue
        seen.add(e["rep"])
        cuts.append(e)
    cuts.sort(key=lambda e: e["date"])
    after = c.get("after") or {}
    pk_rep = _rep(dates, c.get("peak_date") or "")
    pre_pts = [("S&P 高點", pk_rep, None)] if pk_rep and idx_of(dates, c["pre_rep"]) - idx_of(dates, pk_rep) >= 4 else []
    pts = pre_pts + [("起算（段前 4 週）", c["pre_rep"], None)] +[(e.get("short") or e["name"], e["rep"], e) for e in cuts] + [("低點", tr_rep, None)]
    if after.get("weeks", 0) > 0:
        pts.append(("低點後 12 週" if after.get("complete") else f"低點後 {after['weeks']} 週（資料到這裡）", after["date"], None))
    idx = {d: i for i, d in enumerate(dates)}
    ph = []
    for (la, da, ea), (lb, db, eb) in zip(pts, pts[1:]):
        i0, i1 = idx[da], idx[db]
        mk = {}
        for m, _ in C.MARKETS:
            a, b = P["pos"][m][i0], P["pos"][m][i1]
            mk[m] = dict(a=C.r(a, 1), b=C.r(b, 1), d=C.r(b - a, 1) if a is not None and b is not None else None, label=pos_label(a, b))
        ph.append(dict(name=f"{la} → {lb}", a=da, b=db, weeks=i1 - i0, markets=mk, px=px_window(prices, da, db)))
    c["phases"] = ph
    c["cuts"] = [dict(id=e["id"], name=e["name"], short=e.get("short"), date=e["date"], rep=e["rep"], url=e.get("url"), extra=bool(e.get("extra"))) for e in cuts]
    # 折線圖上的事件線：分期點＋補充事件裡落在圖範圍內的（例：QE1 擴大在低點之後）
    marks = list(c["cuts"])
    for e in extras:
        rp = _rep(dates, e["date"])
        if rp and c["win"][0] <= rp <= c["win"][1] and all(m["id"] != e["id"] for m in marks):
            marks.append(dict(id=e["id"], name=e["name"], short=e.get("short"), date=e["date"], rep=rp, url=e.get("url"), extra=True))
    marks.sort(key=lambda e: e["date"])
    for k, m in enumerate(marks, 1):
        m["n"] = k
    c["marks"] = marks
    bits = [f"S&P 500 高點 {c.get('peak_date')} → 低點 {c['trough_date']}"]
    if c["start_event"]:
        bits.append(f"段開始＝{c['start_event']['name']}（{c['start_event']['date']}）")
    bits += [f"{m.get('short') or m['name']} {m['date']}" for m in marks]
    c["title_dates"] = "；".join(bits)
    c["phase_text"] = phase_text(c)
    return c


def phase_text(c):
    """分期的一句（規則）：每期四市場哪個變最多、S&P 同期漲跌。"""
    out = []
    for p in c.get("phases") or []:
        mv = [(m, p["markets"][m]["d"]) for m, _ in C.MARKETS if p["markets"][m]["d"] is not None]
        if not mv:
            continue
        big = max(mv, key=lambda t: abs(t[1]))
        spx = p["px"].get("spx")
        out.append(f"{p['name']}（{p['a']}→{p['b']}，{p['weeks']} 週）：變最多的是{C.MARKET_NAME[big[0]]} {big[1]:+.1f} 個百分點"
                   f"（{p['markets'][big[0]]['label']}）" + (f"；S&P 500 同期 {spx:+.1f}%" if spx is not None else "") + "。")
    return out


def compare_crises(rows, alt):
    """危機組（≥ 30%）三段並排：一律用大型投機客口徑比（三段都有），2006 起的段另附對沖基金口徑。"""
    keys = [("ust10", "10 年美債期貨"), ("tbond", "美債 Bond 期貨"), ("gold", "黃金期貨")]
    segs = []
    for c in rows:
        L = alt.get(c["id"]) or c
        segs.append(dict(id=c["id"], name=c["name"], basis_main=c["basis"], pre_rep=L["pre_rep"], trough_rep=L["trough_rep"], weeks=L["weeks"],
                         dd=c["dd"], long=dict(markets={m: {k: L["markets"][m][k] for k in ("pos0", "pos1", "d_pos", "label")} for m, _ in C.MARKETS},
                                               insts={k: L["insts"].get(k) for k, _ in keys}),
                         tff=(dict(markets={m: {k: c["markets"][m][k] for k in ("pos0", "pos1", "d_pos", "label")} for m, _ in C.MARKETS},
                                   insts={k: c["insts"].get(k) for k, _ in keys}) if c["basis"] == "tff" else None),
                         px=c["px"]))
    n = len(segs)
    T = [f"危機組只有 {n} 段，只能逐段看，不能統計。"]
    if n:
        def cnt(f):
            hit = [s["name"] for s in segs if f(s)]
            return f" {len(hit)}／{n} 段" + (f"（{'、'.join(hit)}）" if hit else "")
        T.append("同期價格（起算→低點）：10 年美債殖利率下降（債券價格上漲）" + cnt(lambda s: (s["px"].get("us10y") or 0) < 0)
                 + "；黃金價格上漲" + cnt(lambda s: (s["px"].get("gold") or 0) > 0) + "；美元指數上漲" + cnt(lambda s: (s["px"].get("dxy") or 0) > 0) + "。")
        T.append("大型投機客期貨部位（起算→低點，原始方向）：10 年美債淨部位上升" + cnt(lambda s: ((s["long"]["insts"].get("ust10") or {}).get("d") or 0) > 0)
                 + "；黃金淨部位上升" + cnt(lambda s: ((s["long"]["insts"].get("gold") or {}).get("d") or 0) > 0)
                 + "；債券市場合成上升" + cnt(lambda s: (s["long"]["markets"]["bond"]["d_pos"] or 0) > 0) + "。")
        T.append("對照會議說法「危機時債券是避險去處、黃金也會漲」：上面是這 3 段的資料，價格和期貨部位要分開看（價格漲不代表投機客加碼，"
                 "部位變化也可能是基差交易或避險的另一腳）；3 段不足以下結論。")
    return dict(n=n, segs=segs, inst_keys=[dict(id=k, name=v) for k, v in keys], text=T)


# ───────────────────────── 平時走向 ─────────────────────────

def _year_end_idx(dates, y):
    i = C._last_le(dates, f"{y}-12-31")
    return i if i is not None and dates[i][:4] == str(y) else None


def _close_le(p, day):
    if not p or not p[0]:
        return None
    j = bisect.bisect_right(p[0], day) - 1
    while j >= 0 and not (p[1][j] == p[1][j]):
        j -= 1
    return (p[0][j], float(p[1][j])) if j >= 0 else None


def sma_above(prices, dates, n=200):
    """每個部位日：S&P 500 當天（或之前最後一個）收盤是否在 200 日均線之上（只用當天以前的收盤）。"""
    p = prices.get(("d", "^GSPC"))
    out = [None] * len(dates)
    if not p:
        return out
    pd_, pc = p
    ok = np.isfinite(pc)
    vals = np.where(ok, pc, np.nan)
    for k, d in enumerate(dates):
        j = bisect.bisect_right(pd_, d) - 1
        if j < 0:
            continue
        w = vals[max(0, j - 400):j + 1]
        w = w[np.isfinite(w)][-n:]
        if len(w) < n:
            continue
        out[k] = bool(w[-1] > w.mean())
    return out


def fed_regime(cycles, dates):
    """每週的聯準會狀態：落在某個升息／降息循環（gfd/cot.py fed_cycles：同方向、相隔 < 12 個月接成一段）的第一個月到最後一個月之間＝升息期／降息期，其他＝不動期。"""
    out = []
    for d in dates:
        m = d[:7]
        cy = next((c for c in cycles if c["start"] <= m <= c["end"]), None)
        out.append(cy["dir"] if cy else "hold")
    return out


def normal_times(P, prices, segs, fed_events, today=None):
    """平時＝不在任何 S&P 500 跌 10% 以上的段（高點 → 低點，含兩端）內的週。P＝舊口徑（1995 起）。"""
    dates = P["dates"]
    if not dates:
        return None
    spans = [(s["peak_date"], s["trough_date"], s["name"], s["group"]) for s in segs]
    inseg = [any(a <= d <= b for a, b, _, _ in spans) for d in dates]
    n_norm = sum(1 for v in inseg if not v)
    share = 100.0 * n_norm / len(dates)
    head = (f"{dates[0]}～{dates[-1]} 共 {len(dates)} 週，有 {n_norm} 週（{share:.0f}%）不在任何 S&P 500 跌 10% 以上的段（高點→低點）內，"
            f"這裡叫「平時」；在段內的 {len(dates) - n_norm} 週（{100 - share:.0f}%）分屬 {sum(1 for s in segs if s['group'] == 'crisis')} 段危機與 "
            f"{sum(1 for s in segs if s['group'] == 'correction')} 段修正。")
    cycles = C.fed_cycles(fed_events, since="1990-01")
    reg = fed_regime(cycles, dates)
    above = sma_above(prices, dates)
    # 逐年表
    years = []
    y0, y1 = int(dates[0][:4]), int(dates[-1][:4])
    for y in range(y0, y1 + 1):
        ii = [i for i, d in enumerate(dates) if d[:4] == str(y)]
        if not ii:
            continue
        ie = ii[-1]
        ib = _year_end_idx(dates, y - 1)
        ib = ib if ib is not None else ii[0]
        mk = {}
        for m, _ in C.MARKETS:
            v = [P["pos"][m][i] for i in ii if P["pos"][m][i] is not None]
            a, b = P["pos"][m][ib], P["pos"][m][ie]
            mk[m] = dict(avg=C.r(float(np.mean(v)), 1) if v else None, chg=C.r(b - a, 1) if a is not None and b is not None else None)
        e0, e1 = f"{y - 1}-12-31", f"{y}-12-31"
        px = {}
        for k, key, u, _ in PX:
            a, b = _close_le(prices.get(key), e0), _close_le(prices.get(key), e1)
            if a and b and a[1] and a[0][:4] == str(y - 1):
                px[k] = C.r((b[1] - a[1]) * 100, 0) if u == "bp" else C.r(100 * (b[1] / a[1] - 1), 1)
            else:
                px[k] = None
        fm = [e for e in fed_events or [] if e.get("m", "")[:4] == str(y) and e.get("dir") in ("up", "down")]
        up, dn = sum(1 for e in fm if e["dir"] == "up"), sum(1 for e in fm if e["dir"] == "down")
        fed = "升" if up and not dn else "降" if dn and not up else "升降都有" if up and dn else "不動"
        sg = [dict(name=nm, group=gr) for a, b, nm, gr in spans if a[:4] <= str(y) <= b[:4]]
        partial = dates[ie][:4] == str(y) and y == y1 and dates[ie] < f"{y}-12-20"
        years.append(dict(y=y, weeks=len(ii), normal=sum(1 for i in ii if not inseg[i]), markets=mk, px=px,
                          fed=fed, fed_up=up, fed_down=dn, fed_bp=C.r(sum(e.get("bp") or 0 for e in fm), 0), segs=sg, partial=partial,
                          end=dates[ie]))
    ytext = []
    for m, nm in C.MARKETS:
        v = [(x["y"], x["markets"][m]["avg"]) for x in years if x["markets"][m]["avg"] is not None]
        if v:
            hi, lo = max(v, key=lambda t: t[1]), min(v, key=lambda t: t[1])
            pos = sum(1 for _, a in v if a > 0)
            ytext.append(f"{nm}：年平均最高 {hi[0]}（{hi[1]:+.1f}%）、最低 {lo[0]}（{lo[1]:+.1f}%），{len(v)} 年裡 {pos} 年平均為淨多")
    year_text = "逐年平均（大型投機客口徑，占未平倉 %）：" + "；".join(ytext) + "。"
    # 依環境分組（只用平時的週）
    groups = []
    for fd in ("up", "down", "hold"):
        for ab in (True, False):
            ii = [i for i in range(len(dates)) if not inseg[i] and reg[i] == fd and above[i] is ab]
            mk = {}
            for m, _ in C.MARKETS:
                v = [P["pos"][m][i] for i in ii if P["pos"][m][i] is not None]
                mk[m] = dict(n=len(v), median=C.r(float(np.median(v)), 1) if v else None,
                             long_share=C.r(100.0 * sum(1 for x in v if x > 0) / len(v), 0) if v else None)
            groups.append(dict(fed=fd, above=ab, name=f"{FED_NAME[fd]} × {SMA_NAME[ab]}", weeks=len(ii), small=len(ii) < SMALL_N, markets=mk,
                               text=_group_text(fd, ab, len(ii), mk)))
    gtext = (f"{len(groups)} 組環境 × 4 個市場＝{len(groups) * 4} 個中位數，只是描述、沒有做檢定；聯準會循環的起訖是事後才知道的"
             "（循環＝同方向調整、相隔不到 12 個月接成一段），200 日線只用當天以前的收盤。")
    # 現在
    i = len(dates) - 1
    now = dict(date=dates[i], fed=reg[i], above=above[i], in_segment=inseg[i], markets={})
    for m, _ in C.MARKETS:
        x = P["pos"][m][i]
        hist = [P["pos"][m][k] for k in range(i) if not inseg[k] and reg[k] == reg[i] and above[k] is above[i] and P["pos"][m][k] is not None]
        pct = 100.0 * sum(1 for v in hist if v < x) / len(hist) if hist and x is not None else None
        now["markets"][m] = dict(pos=C.r(x, 1), pct=C.r(pct, 0), n=len(hist))
    last_fed = next((e for e in sorted(fed_events or [], key=lambda e: e["m"], reverse=True) if e.get("dir") in ("up", "down")), None)
    env = f"{FED_NAME[reg[i]]} × {SMA_NAME[above[i]]}" if above[i] is not None else FED_NAME[reg[i]]
    now["text"] = (f"最新一週（{dates[i]}）的環境：{env}"
                   + (f"（最近一次聯準會調整是 {last_fed['m']} {'升' if last_fed['dir'] == 'up' else '降'} {abs(last_fed.get('bp') or 0):.0f} bp）" if last_fed else "")
                   + ("；這週在一段跌 10% 以上的段內，不算平時" if inseg[i] else "")
                   + "。四市場淨部位在同環境平時週裡的百分位："
                   + "、".join(f"{C.MARKET_NAME[m]} {v['pos']:+.1f}%（第 {v['pct']:.0f} 百分位，{v['n']} 週）" for m, v in now["markets"].items()
                               if v["pos"] is not None and v["pct"] is not None) + "。")
    # 輪動：每年淨部位增加最多與減少最多的 3 個標的（原始方向）
    rot = []
    for y in range(y0, y1 + 1):
        ie = _year_end_idx(dates, y)
        if ie is None:
            continue
        ib = _year_end_idx(dates, y - 1)
        if ib is None:
            ib = next(k for k, d in enumerate(dates) if d[:4] == str(y))
        ch = []
        for x in C.INSTRUMENTS:
            a, b = P["S"][x["id"]]["npct"][ib], P["S"][x["id"]]["npct"][ie]
            if a is not None and b is not None:
                ch.append((x["id"], C.r(b - a, 1)))
        ch.sort(key=lambda t: t[1])
        rot.append(dict(y=y, n=len(ch), up=[dict(id=k, d=v) for k, v in ch[::-1][:3]], down=[dict(id=k, d=v) for k, v in ch[:3]],
                        partial=y == y1 and dates[ie] < f"{y}-12-20"))
    cnt_up = {}
    for x in rot:
        for t in x["up"]:
            cnt_up[t["id"]] = cnt_up.get(t["id"], 0) + 1
    top = sorted(cnt_up.items(), key=lambda t: (-t[1], t[0]))[:3]
    rot_text = (f"{len(rot)} 年裡最常進「增加最多前 3 名」的標的：" + "、".join(f"{C.INST[k]['name']} {v} 年" for k, v in top)
                + "（原始方向，美元指數與 VIX 沒有反過來；年變化＝當年最後一週 − 前一年最後一週，含段內的週）。")
    return dict(share=C.r(share, 1), n_weeks=len(dates), n_normal=n_norm, head=head, years=years, year_text=year_text,
                groups=groups, group_text=gtext, basis_trade=BASIS_TRADE, now=now, rotation=rot, rotation_text=rot_text,
                spans=[dict(a=a, b=b, name=n, group=g) for a, b, n, g in spans])


def _group_text(fd, ab, n, mk):
    def lean(s):
        if s is None:
            return ""
        return "多數時間淨做多" if s >= 60 else "多數時間淨放空" if s <= 40 else "多空時間差不多"
    parts = [f"{C.MARKET_NAME[m]}中位數 {v['median']:+.1f}%（{lean(v['long_share'])}，淨多週數 {v['long_share']:.0f}%）"
             for m, v in mk.items() if v["median"] is not None]
    return (f"{FED_NAME[fd]} × {SMA_NAME[ab]}（{n} 週{'，樣本少' if n < SMALL_N else ''}）：" + ("；".join(parts) if parts else "沒有資料") + "。")


def missed_drawdowns(prices, segs, since=LONG_START, thr=CORR_DD):
    """事件庫沒收的下跌：S&P 500 從歷史高點回落 ≥ 10%（到再創新高為止）的每一段，如果它的低點不在任何段的高點→低點之間，列出來。"""
    p = prices.get(("d", "^GSPC"))
    if not p:
        return []
    D, c = p
    k0 = bisect.bisect_left(D, since)
    out, pk, tr, active = [], None, None, False
    for k in range(k0, len(D)):
        v = c[k]
        if not math.isfinite(v):
            continue
        if pk is None or v >= c[pk]:
            if active and tr is not None:
                out.append((D[pk_a], D[tr], 100 * (1 - c[tr] / c[pk_a])))
            pk, tr, active = k, None, False
            continue
        if 1 - v / c[pk] >= thr / 100:
            if not active:
                active, pk_a = True, pk
            if tr is None or v < c[tr]:
                tr = k
    if active and tr is not None:
        out.append((D[pk_a], D[tr], 100 * (1 - c[tr] / c[pk_a])))
    return [dict(peak=a, trough=b, dd=C.r(dd, 1)) for a, b, dd in out
            if not any(s["peak_date"] <= b <= s["trough_date"] for s in segs)]


# ───────────────────────── 給 gfd/cot.py build_site 用 ─────────────────────────

def build_long(Pt, prices, fed_events, cache=C.CACHE, raw=C.RAW, extras=None, events=None, daily=None):
    """回傳要併進 site 的鍵：long、overlap、crisis（危機＋修正，1995 起）、crisis_summary（只放修正組）、crisis_compare、normal、segment_rules。"""
    rows, files = extract_legacy(cache=cache)
    Pl = prepare_long(rows)
    if daily is None:
        try:
            daily = json.loads((pathlib.Path(raw) / "daily_cascade.json").read_text(encoding="utf-8")).get("series", {})
        except (OSError, ValueError):
            daily = {}
    events = lib_events() if events is None else events
    extras = extra_events() if extras is None else extras
    segs, spx_dd_of = long_segments(daily, events)
    return assemble(Pt, Pl, prices, fed_events, segs, spx_dd_of, extras, events, files)


def assemble(Pt, Pl, prices, fed_events, segs, spx_dd_of, extras, events, files):
    t0 = Pt["dates"][0] if Pt["dates"] else None
    lib = [e for e in events]
    evd = [dict(date=e["date"], name=e["name"], cat=e.get("cat")) for e in events]
    rows, alt, skipped = [], {}, []
    for g in segs:
        pre = C._iso(C._day(g["start"]) - dt.timedelta(days=28))
        basis = "tff" if t0 and pre >= t0 else "long"
        P = Pt if basis == "tff" else Pl
        got = C.crisis_table(P, [g], prices, evd, fed_events)
        if not got:
            skipped.append(dict(name=g["name"], start=g["start"], why="部位資料涵蓋不到（還沒有舊口徑快取，或段在資料開始以前）"))
            continue
        c = got[0]
        c["basis"] = basis
        enrich(c, g, P, prices, spx_dd_of, extras, lib)
        # 2026-11-28（推論分頁稽核）：只新增鍵 raw_insts＝段前 4 週與低點那週的淨部位占未平倉比原始值（沒有進位），既有鍵的值不變；
        # 推論分頁用它判方向（insts 的 d 已進位到一位，拿來和 ±1 門檻比會判錯，例：+0.9997 → +1.0）
        i0, i1 = P["dates"].index(c["pre_rep"]), P["dates"].index(c["trough_rep"])
        c["raw_insts"] = {x["id"]: dict(a=float(P["S"][x["id"]]["npct"][i0]), b=float(P["S"][x["id"]]["npct"][i1]))
                          for x in C.INSTRUMENTS if P["S"][x["id"]]["npct"][i0] is not None and P["S"][x["id"]]["npct"][i1] is not None}
        rows.append(c)
        if basis == "tff" and Pl["dates"]:
            la = C.crisis_table(Pl, [g], None)
            if la:
                L = la[0]
                for m, _ in C.MARKETS:
                    L["markets"][m]["label"] = pos_label(L["markets"][m]["pos0"], L["markets"][m]["pos1"])
                for v in L["insts"].values():
                    v["label"] = pos_label(v["a"], v["b"])
                alt[c["id"]] = L
                c["alt_long"] = dict(markets=L["markets"], pre_rep=L["pre_rep"], trough_rep=L["trough_rep"])
    rows.sort(key=lambda c: c["start"])
    cr = [c for c in rows if c["group"] == "crisis"]
    co = [c for c in rows if c["group"] == "correction"]
    summ = C.crisis_summary(co, label=f"修正組（S&P 500 跌 {CORR_DD:.0f}～{CRISIS_DD:.0f}%）", since_note="1995 年以後（2006-06 以前用大型投機客口徑）")
    out = dict(
        crisis=rows, crisis_summary=summ, crisis_compare=compare_crises(cr, alt), crisis_skipped=skipped,
        crisis_rules=dict(crisis_dd=CRISIS_DD, corr_dd=CORR_DD, table_note=TABLE_NOTE, pre_why=PRE_WHY, px_note=PX_NOTE,
                          labels="標籤（寫死）：起點 < 0、終點 > 0＝由淨空轉淨多；起點 > 0、終點 < 0＝由淨多轉淨空；同號時，起點 < 0 且變化 > 0＝空單回補、變化 < 0＝加碼放空；"
                                 "起點 > 0 且變化 < 0＝多單減碼、變化 > 0＝加碼做多；變化不到 0.05 個百分點＝幾乎不變。",
                          groups=f"分組（寫死）：S&P 500 段前高點 → 段內低點跌幅 ≥ {CRISIS_DD:.0f}%＝全球性危機；{CORR_DD:.0f}～{CRISIS_DD:.0f}%＝修正；不到 {CORR_DD:.0f}% 的段不列。"
                                 "段的切法同事件研究（事件庫的事件合併成段），只是從 1995 年起找；事件研究分頁的「近 20 年前 10 大」不變。",
                          cuts=f"段內分期（寫死）：段開始的事件本身不算；之後、而且部位日在段開始那週之後、低點那週之前的事件日（對應到公布日當天或之前最後一個部位日）切開整段；"
                               f"熱錢部位分頁的補充事件（settings/knowledge/cot_extra_events.toml，聯準會新聞稿）一律列入，其餘從事件庫依事件後 60 個交易日 S&P 500 最大跌幅取大的，"
                               f"總數最多 {MAX_CUTS} 個；S&P 500 高點比起算點早 4 週以上的，前面多一期「S&P 高點 → 起算」（段開始以前就在跌的那段）；"
                               "最後再加「低點 → 低點後 12 週」一期。",
                          names="熱錢部位分頁另取的段名：" + "、".join(f"段內有 {k} 事件＝「{v}」" for k, v in COT_SEG_NAMES.items()) + "（其他段名同事件研究）。",
                          basis="2006-06 以後開始的段用對沖基金口徑（Leveraged Funds／Managed Money），以前的用大型投機客口徑（非商業），表上標明。"),
        extra_events=[{k: e.get(k) for k in ("id", "date", "name", "short", "url", "source_quality", "note")} for e in extras],
        missed=missed_drawdowns(prices, segs),
    )
    if Pl["dates"]:
        ov = overlap(Pt, Pl) if Pt["dates"] else None
        out["long"] = dict(first=Pl["dates"][0], data_until=Pl["dates"][-1], n_weeks=len(Pl["dates"]),
                           z_first=next((Pl["dates"][i] for i in range(len(Pl["dates"])) if any(Pl["comp"][m][i] is not None for m, _ in C.MARKETS)), None),
                           weekly=dict(dates=Pl["dates"], comp={m: [C.r(v, 2) for v in Pl["comp"][m]] for m, _ in C.MARKETS},
                                       pos={m: [C.r(v, 2) for v in Pl["pos"][m]] for m, _ in C.MARKETS}),
                           # 2026-11-28 只新增：市場合成淨部位的原始值（沒有進位；推論分頁判方向與相減用），weekly.pos 不變
                           pos_raw={m: [float(v) if v is not None and v == v else None for v in Pl["pos"][m]] for m, _ in C.MARKETS},
                           insts=[dict(id=x["id"], codes=[dict(code=c, a=a, b=b, w=w) for c, a, b, w in LEGACY.get(x["id"], [])],
                                       first=next((Pl["dates"][i] for i, v in enumerate(Pl["S"][x["id"]]["npct"]) if v is not None), None),
                                       weeks=sum(1 for v in Pl["S"][x["id"]]["npct"] if v is not None)) for x in C.INSTRUMENTS],
                           notes=LONG_NOTES, files=[dict(name=n, sha=h, rows=k) for n, h, k in files], basis_name=BASIS_NAME)
        out["overlap"] = ov
        out["normal"] = normal_times(Pl, prices, segs, fed_events)
    else:
        out["long"] = None
        out["overlap"] = None
        out["normal"] = None
    return out, Pl


# ───────────────────────── Markdown ─────────────────────────

def _f(v, nd=1, sign=True, suf=""):
    return C._f(v, nd, sign, suf)


def _cell(x):
    if x.get("pos0") is None or x.get("pos1") is None:
        return "—"
    return f"{x['pos0']:+.1f} → {x['pos1']:+.1f}（{x['label']}）"


def _pxline(px):
    return "；".join(f"{nm} {_f(px.get(k), 0 if u == 'bp' else 1, True, ' bp' if u == 'bp' else '%')}" for k, _key, u, nm in PX)


def markdown(site):
    L = []
    R = site.get("crisis_rules") or {}
    NT = site.get("normal")
    LG = site.get("long")
    OV = site.get("overlap")
    if LG:
        L += ["", "## 長歷史：大型投機客口徑（CFTC 舊口徑，1995 起）", "",
              f"{LG['first']}～{LG['data_until']}（{LG['n_weeks']} 週）。"] + [f"- {t}" for t in LG["notes"]]
    if OV:
        L += ["", "### 兩個口徑在重疊期的比較", ""] + [f"- {t}" for t in OV["text"]]
        L += ["", "| 標的 | 週數 | 水準相關 | 13 週變化相關 | 平均差（大型投機客 − 對沖基金） |", "|---|---|---|---|---|"]
        for x in C.INSTRUMENTS:
            v = OV["insts"][x["id"]]
            if v["n"]:
                L.append(f"| {x['name']}{'（相關低）' if v['low'] else ''} | {v['n']} | {_f(v['corr'], 2)} | {_f(v['corr13'], 2)} | {_f(v['diff'], 1)} |")
    if NT:
        L += ["", "## 平時走向（不在任何跌 10% 以上的段內的週）", "", NT["head"], "", NT["year_text"], "",
              "### 逐年表（大型投機客口徑；淨部位＝年平均〔全年變化〕，占未平倉 %）", "",
              "| 年 | 外匯 | 債券 | 股票 | 商品 | S&P 500 | 10 年殖利率 | 美元指數 | 黃金 | 聯準會 | 危機／修正段 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
        for y in NT["years"]:
            mk = " | ".join(f"{_f(y['markets'][m]['avg'], 1)}〔{_f(y['markets'][m]['chg'], 1)}〕" for m, _ in C.MARKETS)
            L.append(f"| {y['y']}{'（到 ' + y['end'] + '）' if y['partial'] else ''} | {mk} | {_f(y['px']['spx'], 1, True, '%')} | {_f(y['px']['us10y'], 0, True, ' bp')} | "
                     f"{_f(y['px']['dxy'], 1, True, '%')} | {_f(y['px']['gold'], 1, True, '%')} | {y['fed']}"
                     + (f"（升 {y['fed_up']}、降 {y['fed_down']} 個月）" if y['fed_up'] or y['fed_down'] else "") + " | "
                     + ("、".join(f"{s['name']}（{'危機' if s['group'] == 'crisis' else '修正'}）" for s in y["segs"]) or "—") + " |")
        L += ["", "### 依環境分組（只用平時的週）", "", NT["group_text"], "", NT["basis_trade"], "",
              "| 環境 | 週數 | 外匯 | 債券 | 股票 | 商品 |", "|---|---|---|---|---|---|"]
        for g in NT["groups"]:
            L.append(f"| {g['name']}{'（樣本少）' if g['small'] else ''} | {g['weeks']} | "
                     + " | ".join(f"{_f(g['markets'][m]['median'], 1)}（淨多 {_f(g['markets'][m]['long_share'], 0, False, '%')}）" for m, _ in C.MARKETS) + " |")
        L += [""] + [f"- {g['text']}" for g in NT["groups"]]
        L += ["", "### 現在", "", NT["now"]["text"], "", "### 平時的輪動：每年淨部位增加最多／減少最多的 3 個標的", "", NT["rotation_text"], "",
              "| 年 | 增加最多 | 減少最多 |", "|---|---|---|"]
        for x in NT["rotation"]:
            L.append(f"| {x['y']}{'（未滿一年）' if x['partial'] else ''} | " + "、".join(f"{C.INST[t['id']]['name']} {t['d']:+.1f}" for t in x["up"]) + " | "
                     + "、".join(f"{C.INST[t['id']]['name']} {t['d']:+.1f}" for t in x["down"]) + " |")
    L += ["", "## 危機段與修正段：段前 4 週 → 段內低點（分組、標籤、同期價格）", "", f"> {R.get('table_note', '')}", "",
          f"- {R.get('groups', '')}", f"- {R.get('basis', '')}", f"- {R.get('labels', '')}", f"- {R.get('pre_why', '')}", f"- {R.get('cuts', '')}",
          f"- {R.get('names', '')}", f"- {R.get('px_note', '')}"]
    if site.get("missed"):
        L.append("- 事件庫沒收、所以不在段裡的 ≥ 10% 下跌（S&P 500 從新高回落、到再創新高為止）：" + "、".join(
            f"{x['peak']}→{x['trough']}（−{x['dd']}%）" for x in site["missed"]) + "。")
    for grp, title in (("crisis", f"全球性危機（跌幅 ≥ {CRISIS_DD:.0f}%）"), ("correction", f"修正（跌幅 {CORR_DD:.0f}～{CRISIS_DD:.0f}%）")):
        rows = [c for c in site["crisis"] if c.get("group") == grp]
        L += ["", f"### {title}：{len(rows)} 段", "", "熱錢期貨淨部位（占未平倉 %）：起點 → 終點（標籤）", "",
              "| 段 | 口徑 | 起算 → 低點 | 外匯 | 債券 | 股票 | 商品 | 同期價格 |", "|---|---|---|---|---|---|---|---|"]
        for c in rows:
            L.append(f"| {c['name']}（−{c['dd']}%；{c['title_dates']}） | {'對沖基金' if c['basis'] == 'tff' else '大型投機客'} | {c['pre_rep']} → {c['trough_rep']}（{c['weeks']} 週） | "
                     + " | ".join(_cell(c["markets"][m]) for m, _ in C.MARKETS) + f" | {_pxline(c['px'])} |")
    CC = site.get("crisis_compare")
    if CC:
        L += ["", "### 危機三段並排（一律大型投機客口徑；括號＝對沖基金口徑）", ""] + [f"- {t}" for t in CC["text"]]
        L += ["", "| 項目 | " + " | ".join(s["name"] for s in CC["segs"]) + " |", "|---|" + "---|" * len(CC["segs"])]
        L.append("| 起算 → 低點 | " + " | ".join(f"{s['pre_rep']} → {s['trough_rep']}" for s in CC["segs"]) + " |")
        for m, nm in C.MARKETS:
            L.append(f"| {nm}（合成） | " + " | ".join(_cell(s["long"]["markets"][m]) + (f"（{_cell(s['tff']['markets'][m])}）" if s["tff"] else "") for s in CC["segs"]) + " |")
        for k in CC["inst_keys"]:
            L.append(f"| {k['name']}淨部位 | " + " | ".join(
                (f"{v['a']:+.1f} → {v['b']:+.1f}（{v['label']}）" if (v := s["long"]["insts"].get(k["id"])) else "—") for s in CC["segs"]) + " |")
        for k, _key, u, nm in PX:
            L.append(f"| {nm}（價格） | " + " | ".join(_f(s["px"].get(k), 0 if u == "bp" else 1, True, " bp" if u == "bp" else "%") for s in CC["segs"]) + " |")
    CS = site.get("crisis_summary")
    if CS and CS.get("text"):
        L += ["", "### 修正組的跨段總結", ""] + [f"- {t}" for t in CS["text"]]
    for c in site["crisis"]:
        if c.get("phases"):
            L += ["", f"### {c['name']}：段內分期（{'對沖基金' if c['basis'] == 'tff' else '大型投機客'}口徑）", "", c["title_dates"], "",
                  "| 期 | 部位日 | 週數 | 外匯 | 債券 | 股票 | 商品 | S&P 500 |", "|---|---|---|---|---|---|---|---|"]
            for p in c["phases"]:
                L.append(f"| {p['name']} | {p['a']} → {p['b']} | {p['weeks']} | "
                         + " | ".join((f"{v['a']:+.1f} → {v['b']:+.1f}（{v['label']}）" if v["a"] is not None and v["b"] is not None else "—") for v in (p["markets"][m] for m, _ in C.MARKETS))
                         + f" | {_f(p['px'].get('spx'), 1, True, '%')} |")
            L += [""] + [f"- {t}" for t in c.get("phase_text") or []]
    if site.get("extra_events"):
        L += ["", "補充事件（只給這個分頁的分期用）：" + "；".join(f"{e['date']} {e['name']}（{e['url']}）" for e in site["extra_events"]) + "。"]
    return "\n".join(L) + "\n"


# ───────────────────────── 封閉自我測試（gfd/cot.py --selftest 會呼叫） ─────────────────────────

def _fake_legacy_zip(recs, annual=False, units=None):
    """合成舊口徑檔：recs＝[(代碼, ISO 日, oi, 非商業多, 非商業空)]。欄名照原始檔（含前面有空白的欄）。
    units＝{代碼: 合約單位欄的文字}：給了才多一欄「Contract Units」（原始檔在最後面幾欄；gfd/cot_usd.py 的自我測試用）。"""
    head = ["Market and Exchange Names", "As of Date in Form YYMMDD", "As of Date in Form YYYY-MM-DD", "CFTC Contract Market Code",
            "CFTC Market Code in Initials", "Open Interest (All)", "Noncommercial Positions-Long (All)", "Noncommercial Positions-Short (All)",
            "Noncommercial Positions-Spreading (All)", " Total Reportable Positions-Long (All)"] + (["Contract Units"] if units is not None else [])
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_NONNUMERIC)
    w.writerow(head)
    for c, d, oi, lo, sh in recs:
        w.writerow([f"FAKE {c}", d[2:4] + d[5:7] + d[8:10], d, c, "X", f"{oi:>9}", lo, sh, 7, 1] + ([units.get(c, "")] if units is not None else []))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("annual.txt" if annual else "FUT86_16.txt", buf.getvalue())
    return b.getvalue()


def selftest(ok):
    rng = np.random.default_rng(11)
    # (1) 舊口徑解析：欄名前後空白、YYYY-MM-DD、只留清單代碼與 1995 以後
    R = parse_legacy_zip(_fake_legacy_zip([("138741", "1994-12-27", 100, 10, 5), ("138741", "1995-01-03", 100, 30, 10),
                                           ("13874A", "1998-01-06", 500, 200, 100), ("999999", "1998-01-06", 9, 9, 9)]))
    ok(("138741", "1995-01-03") in R and ("138741", "1994-12-27") not in R and ("999999", "1998-01-06") not in R
       and R[("13874A", "1998-01-06")]["oi"] == 500, "舊口徑解析：只留清單代碼、1995 起、數字欄有空白也讀得到")
    # (2) 合約合併：大合約 × 5 ＋ E-mini；歐元 1999 前用馬克；玉米 1998 換代碼
    rows = {("138741", "1998-01-06"): dict(oi=100, l=30, s=10), ("13874A", "1998-01-06"): dict(oi=500, l=200, s=100),
            ("094741", "1998-01-06"): dict(oi=1000, l=600, s=100), ("099741", "1998-01-06"): dict(oi=1000, l=0, s=900),
            ("094741", "1999-01-05"): dict(oi=1000, l=600, s=100), ("099741", "1999-01-05"): dict(oi=2000, l=100, s=300),
            ("002601", "1998-01-06"): dict(oi=10, l=9, s=0), ("002602", "1998-01-06"): dict(oi=100, l=10, s=40)}
    P = prepare_long(rows)
    i98, i99 = P["dates"].index("1998-01-06"), P["dates"].index("1999-01-05")
    ok(abs(P["S"]["es"]["npct"][i98] - 100 * (5 * 20 + 100) / (5 * 100 + 500)) < 1e-9, "S&P 500 舊口徑＝大合約 × 5 ＋ E-mini（換成 E-mini 口數）")
    ok(abs(P["S"]["eur"]["npct"][i98] - 50.0) < 1e-9 and abs(P["S"]["eur"]["npct"][i99] - (-10.0)) < 1e-9,
       "歐元：1998-12-29 以前用德國馬克、1999-01-05 起用歐元（同一週不混）")
    ok(abs(P["S"]["corn"]["npct"][i98] - (-30.0)) < 1e-9, "玉米 1998-01 起用新代碼 002602（舊代碼那週不算進來）")
    # (3) 標籤規則
    cases = [(-10.6, -1.5, "空單回補"), (5.0, 2.0, "多單減碼"), (-3.0, 4.0, "由淨空轉淨多"), (3.0, -4.0, "由淨多轉淨空"),
             (2.0, 6.0, "加碼做多"), (-2.0, -6.0, "加碼放空"), (1.0, 1.02, "幾乎不變")]
    ok(all(pos_label(a, b) == want for a, b, want in cases), "標籤：空單回補／多單減碼／跨 0／加碼做多與放空／幾乎不變")
    # (4) 合成資料：舊口徑 1995 起、2006 起口徑另一組；段、分期、平時
    start = dt.date(1995, 1, 3)
    W = 760
    wd = [(start + dt.timedelta(weeks=k)).isoformat() for k in range(W)]
    lrows, trows = {}, {"fin": {}, "dis": {}}
    walk = {x["id"]: np.cumsum(rng.normal(0, 2, W)) for x in C.INSTRUMENTS}
    for x in C.INSTRUMENTS:
        code = LEGACY[x["id"]][-1][0]
        for k, d in enumerate(wd):
            lrows[(code, d)] = dict(oi=10000, l=int(4000 + 30 * walk[x["id"]][k]), s=4000)
            if d >= "2006-06-13":
                trows[x["rep"]][(x["legs"][-1][0], d)] = dict(oi=10000, lf_l=int(3000 - 30 * walk[x["id"]][k]), lf_s=3000, am_l=1, am_s=1, name="F")
    Pl, Pt = prepare_long(lrows), C.prepare(trows)
    pdays = [(start + dt.timedelta(days=j)).isoformat() for j in range(W * 7 + 10) if (start + dt.timedelta(days=j)).weekday() < 5]
    px = 1000 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, len(pdays))))
    prices = {("d", "^GSPC"): (pdays, px), ("d", "^TNX"): (pdays, np.linspace(6, 3, len(pdays))),
              ("d", "DX-Y.NYB"): (pdays, np.linspace(80, 90, len(pdays))), ("d", "GC=F"): (pdays, np.linspace(300, 900, len(pdays)))}
    segs = [dict(id="a", name="甲（2001）", start=wd[320], trough_date=wd[360], peak_date=wd[300], dd=40.0, fall_days=200, group="crisis",
                 events=[dict(id="e0", name="段開始事件", date=wd[320]), dict(id="e1", name="段內事件", date=wd[340])]),
            dict(id="b", name="乙（2007）", start=wd[650], trough_date=wd[680], peak_date=wd[645], dd=15.0, fall_days=80, group="correction",
                 events=[dict(id="e2", name="段開始事件二", date=wd[650])])]
    lib = [dict(id="e0", name="段開始事件", date=wd[320]), dict(id="e1", name="段內事件", date=wd[340]), dict(id="e2", name="段開始事件二", date=wd[650])]
    for k in range(5):
        lib.append(dict(id=f"x{k}", name=f"雜事{k}", date=wd[656 + k * 4]))
    extras = [dict(id="q", name="補充事件", short="補充", date=wd[665], url="https://example.invalid/q", extra=True)]
    out, _ = assemble(Pt, Pl, prices, [], segs, {"e1": 30.0, "x0": 1.0, "x1": 2.0, "x2": 3.0, "x3": 4.0, "x4": 5.0}, extras, lib, [])
    ca, cb = out["crisis"]
    ok(ca["basis"] == "long" and cb["basis"] == "tff", "口徑並存：2006-06 以前開始的段用大型投機客口徑、以後的用對沖基金口徑")
    ref = C.crisis_table(Pt, [segs[1]], None)[0]
    ok(all(cb["markets"][m]["d_pos"] == ref["markets"][m]["d_pos"] for m, _ in C.MARKETS), "2006 起的段數字＝只用 2006 起口徑算的（舊口徑沒有混進來）")
    refl = C.crisis_table(Pl, [segs[1]], None)[0]
    ok(cb.get("alt_long") and all(cb["alt_long"]["markets"][m]["d_pos"] == refl["markets"][m]["d_pos"] for m, _ in C.MARKETS)
       and any(cb["markets"][m]["d_pos"] != refl["markets"][m]["d_pos"] for m, _ in C.MARKETS), "舊口徑另放在 alt_long，和主數字分開（兩組不同）")
    ok(ca["group"] == "crisis" and cb["group"] == "correction" and out["crisis_summary"]["n"] == 1 and out["crisis_compare"]["n"] == 1
       and out["crisis_compare"]["text"][0].startswith("危機組只有 1 段"), "危機（≥30%）與修正分開：總結只算修正組、危機組寫「只能逐段看」")
    ok([x["id"] for x in ca["cuts"]] == ["e1"] and len(ca["phases"]) == 4 and ca["phases"][0]["name"].startswith("S&P 高點")
       and ca["phases"][1]["b"] == _rep(Pl["dates"], wd[340]),
       "分期：段開始那週的事件不切、段內事件切開；高點早於起算 4 週以上多一期；共 4 期")
    ok(len(cb["cuts"]) == MAX_CUTS and "q" in [x["id"] for x in cb["cuts"]] and "x0" not in [x["id"] for x in cb["cuts"]],
       f"分期點最多 {MAX_CUTS} 個：補充事件一律列入，其他依事件後跌幅取大的")
    ok(all(abs((p["markets"]["fx"]["d"] or 0) - C.r(Pt["pos"]["fx"][Pt["dates"].index(p["b"])] - Pt["pos"]["fx"][Pt["dates"].index(p["a"])], 1)) < 0.051
           for p in cb["phases"]), "每期的變化＝期末週 − 期初週（同口徑的 site.weekly）")
    ok(C.r(segs[0]["dd"]) >= CRISIS_DD and CORR_DD <= segs[1]["dd"] < CRISIS_DD, "門檻：≥ 30% 危機、10～30% 修正")
    NT = out["normal"]
    ins = sum(1 for d in Pl["dates"] if any(s["peak_date"] <= d <= s["trough_date"] for s in segs))
    ok(NT["n_normal"] == len(Pl["dates"]) - ins and NT["n_weeks"] == len(Pl["dates"]), f"平時週＝不在任何段的高點→低點（含兩端）內：{NT['n_normal']}／{NT['n_weeks']}")
    ok(sum(g["weeks"] for g in NT["groups"]) <= NT["n_normal"] and all(g["small"] == (g["weeks"] < SMALL_N) for g in NT["groups"]),
       "環境分組只用平時的週，少於 52 週標樣本少")
    ok(NT["years"][0]["y"] == 1995 and all(x["n"] for x in NT["rotation"]), "逐年表從 1995 起、每年都有輪動")
    ok(out["overlap"] and out["overlap"]["markets"]["fx"]["corr"] is not None and out["overlap"]["markets"]["fx"]["corr"] < 0,
       "重疊期相關：兩組合成資料設計成反向，相關要算得出來而且是負的")
    md = markdown(dict(out, crisis=out["crisis"]))
    ok("平時走向" in md and "段內分期" in md and "危機三段並排" in md and TABLE_NOTE in md, "--md 有平時走向、分期、危機並排、常駐「不是價格漲跌」")
    # (5) 段的分組（用合成 S&P 500：跌 35%、15%、8% 三段）
    days = [(dt.date(1995, 1, 2) + dt.timedelta(days=j)) for j in range(4000)]
    days = [d.isoformat() for d in days if d.weekday() < 5]
    lvl = np.ones(len(days)) * 100.0
    for a, depth in ((300, 0.35), (1200, 0.15), (2200, 0.08)):
        for k in range(60):
            lvl[a + k] = 100 * (1 - depth * (k + 1) / 60)
        for k in range(60, 400):
            lvl[a + k] = min(100.0, 100 * (1 - depth) + (k - 60) * 0.2)
    daily = {"^GSPC": dict(dates=days, closes=list(lvl))}
    evs = [dict(id=f"s{k}", date=days[a], name=f"假跌{k}") for k, a in enumerate((300, 1200, 2200))]
    sg, _ = long_segments(daily, evs)
    ok([s["group"] for s in sg] == ["crisis", "correction"], f"段：跌 35%＝危機、15%＝修正、8% 不列（{[s['dd'] for s in sg]}）")
