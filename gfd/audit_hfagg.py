"""數字稽核 J（2026-11-27）：「熱錢部位」分頁的對沖基金業整體卡（data/hfagg/site.json）由獨立程式從 data/raw/hfagg/ 的原始回應重算比對。

獨立性：不呼叫 gfd/hfagg.py 的讀取與計算函式（load_ofr、load_fed、make_site、_seen…）；只 import 常數（代碼族清單、市場對照、原文句子、聯準會欄位分組），
  常數本身另外檢查（市場對照要和 OFR metadata 原文一致、hf_cohort.toml 的 style 要和 inst_scale.toml 一致）。
  OFR 每個代碼一檔 JSON、聯準會 CSV／Data Dictionary／說明頁，都由本檔自己讀。

檢查清單（事前寫死；容許誤差見 gfd/audit_core.py）：
  C1 季別：日期清單＝FPF-ALLQHF_NAV_SUM 原始檔的日期（完全相等）；季標籤；最新一季。
  C2 全體：淨資產、總資產、總名目、檔數（copy）；總名目占淨資產（pct，2 位）。
  C3 七類資產（股票、美國政府債、外國主權債、信用、利率衍生品、外匯、其他）每季：多、空、總名目（copy）、多／空／淨占淨資產（pct，2 位）、
     前 10 大占該類（copy）；多＋空＝總名目（money）。
  C4 五大市場每季：股市＝EQUITIES；債市＝USGOV＋SOVEREIGN＋CREDIT 三項相加（money），多／空／淨（pct）；匯市＝FX；利率衍生品另列；
     「其他」列的數字來自 OTHER 代碼；「商品」列沒有任何數字（long/short/net 全是空值）；股票現貨／衍生品、美國公債拆項（copy＋pct）；
     附買回、附賣回（copy＋pct）；最新一季、第一季卡片數字。
  C5 現金回推：每季 Σ（九種策略 CASHRATIO_GAVWMEAN ÷ 100 × GAV_SUM）（money）、淨資產加權版、占淨資產與占總資產（pct）；
     任一策略缺值的季要是空值，且列在 gaps。
  C6 聯準會資產負債表每季：八組（現金類四欄相加、附買回、公債、公司與外國債、其他債、放款、股票、其他資產）十億美元（money）÷ Total assets（pct）；
     衍生品多方 ÷ Total assets（pct）；淨資產 ÷ 總資產（pct）；Total assets／net／liabilities（copy）；最新一季表。
  C7 策略分群（九種）每季：檔數、GAV、NAV、GNE、借款、槓桿與現金比四個比率（copy）、占全體淨資產（pct）；最新一季與第一季（copy）；
     規模分群（前 10 大／11–50／51 以後）槓桿、現金比、債權人數、前 3 大債權人占比、總資產占比（copy）；N10_GNE_PERCENT（copy）。
  C8 規則產生的句子（市場、拆項、聯準會各組、策略、規模、strat_lead）：起點→最新、最高最低各在哪一季、2019Q4→2020Q1 與 2021Q4→2022Q4，
     照印出來的位數對重算值（半個顯示單位）；點名的最高（最低）那一季值在半個顯示單位內就算對。
  C9 原文定義：site.json defs／considered 的 name、notes、unit、last_update、start 要和快取的 OFR 原始回應逐字相同；
     網站引用的 OFR／聯準會原文句子（quotes）要真的在快取的說明頁裡（找不到＝待人工核對；網站寫 found 的旗標要和重找的結果一致）；
     聯準會欄位定義要和 Data Dictionary 原文相同；網站自己的中文說明（市場 note）裡提到的對應，要在 OFR metadata 原文找得到關鍵字（找不到＝待人工核對）。
  C10 分群表：hf_cohort.toml 每家的 cohort／alt 是九種策略之一或 none、key 與順序同 inst_scale.toml；網頁 cohort 列的 style、style_url、style_quality、
     style_quote 要和 inst_scale.toml 逐字相同；波克夏＝none。
  C11 對帳（網站 recon）：網站列的每一項對帳，由本檔從原始值重算 n、不相符筆數、最大差（money／exact）。
"""
import collections
import csv
import datetime as dt
import html
import io
import json
import pathlib
import re
import tomllib

from . import hfagg as HF          # 只用常數（代碼族、市場對照、原文句子、聯準會欄位分組、中文名）

CAT = "hfagg"
OFR_SERIES = "https://data.financialresearch.gov/hf/v1/series/full?mnemonic="
CLASSES = ("EQUITIES", "USGOV", "SOVEREIGN", "CREDIT", "IRD", "FX", "OTHER")
STRATS = ("EQUITY", "MACRO", "MULTI", "RV", "CREDIT", "EVENT", "FUTURES", "FOF", "OTHER")
SIZES = ("GAVN10", "GAVN11TO50", "GAVN51")
# 五大市場對照（規格 N 寫的，這裡另寫一次）：股市＝EQUITIES；債市＝USGOV＋SOVEREIGN＋CREDIT；匯市＝FX；商品＝沒有單獨的欄；現金＝回推；利率衍生品、其他另列
MKT = {"equity": ("EQUITIES",), "bonds": ("USGOV", "SOVEREIGN", "CREDIT"), "fx": ("FX",), "ird": ("IRD",), "other": ("OTHER",)}
# 聯準會資產負債表分組（規格 N 寫的，這裡另寫一次）
FED = [("cash", ("Foreign currency; asset", "Deposits; asset", "Other cash and cash equivalents; asset", "Money market fund shares; asset")),
       ("repo", ("Security repurchase agreements; asset",)), ("treasury", ("Treasury securities; asset",)), ("corp", ("Corporate and foreign bonds; asset",)),
       ("otherdebt", ("Other debt securities; asset",)), ("loans", ("Total loans; asset",)), ("equity", ("Corporate equities; asset",)),
       ("misc", ("Miscellaneous assets; asset",))]
# 網站中文說明裡講到的對應 → OFR metadata 原文要找得到的關鍵字（找不到＝待人工核對）
NOTE_KW = {"equity": ("FPF-ASSETCLASS_EQUITIES_LGNE_SUM", ["cash securities and derivative positions", "U.S. and foreign-listed stocks and stock indices"]),
           "fx": ("FPF-ASSETCLASS_FX_LGNE_SUM", ["currency swaps", "non-U.S. denominated deposits"]),
           "ird": ("FPF-ASSETCLASS_IRD_LGNE_SUM", ["10-year equivalent", "interest rate swaps", "options", "overnight index swaps", "forward rate agreements"]),
           "bonds": ("FPF-ASSETCLASS_USGOV_LGNE_SUM", ["duration", "10-year equivalent"]),
           "other": ("FPF-ASSETCLASS_OTHER_LGNE_SUM", ["mortgage-backed securities", "asset-backed commercial paper", "commodity exposures (physical and synthetic)", "real estate",
                                                     "dollar-denominated cash deposits"]),
           "commodity": ("FPF-ASSETCLASS_OTHER_LGNE_SUM", ["commodity exposures (physical and synthetic)"]),
           "cash": ("FPF-STRATEGY_EQUITY_CASHRATIO_GAVWMEAN", ["unencumbered cash-to-gross assets", "weighted by their gross assets", "mapped into one of nine broad strategies"])}
SIZE_KW = {"lev": ("LEVERAGERATIO_AVERAGE", "equal-weighted average"), "cash": ("CASHRATIO_AVERAGE", "unencumbered cash"),
           "creditors": ("COUNT_AVERAGE", "number of creditors"), "top3": ("SHARE_AVERAGE", "three largest creditors"), "gav_share": ("GAV_SHARE", "share of gross assets")}


# ───────────────────────── 讀原始檔（自己寫） ─────────────────────────
def read_ofr(raw):
    out = {}
    d = pathlib.Path(raw) / "ofr"
    for p in sorted(d.glob("*.json")) if d.exists() else []:
        j = json.loads(p.read_text(encoding="utf-8"))
        for code, v in j.items():
            out[code] = dict(obs=dict((a, b) for a, b in v["timeseries"]["aggregation"]), meta=v["metadata"], file=p.name)
    return out


def qend(s):
    y, q = s.strip().split(":Q")
    return f"{int(y)}-{['03-31', '06-30', '09-30', '12-31'][int(q) - 1]}"


def read_fed(raw):
    p = pathlib.Path(raw) / "fed_all_hedge_funds_balance_sheet.csv"
    if not p.exists():
        return None
    rows = list(csv.reader(io.StringIO(p.read_text(encoding="utf-8-sig"))))
    head = [h.strip() for h in rows[0]]
    data = []
    for r in rows[1:]:
        if not r or not r[0].strip():
            continue
        x = {"Date": qend(r[0])}
        for h, v in zip(head[1:], r[1:]):
            v = v.strip()
            try:
                x[h] = float(v)
            except ValueError:
                x[h] = None
        data.append(x)
    dic = {}
    dp = pathlib.Path(raw) / "fed_all_hedge_funds_balance_sheet.txt"
    for line in (dp.read_text(encoding="utf-8", errors="replace").splitlines() if dp.exists() else []):
        m = re.match(r"^(.+?): *\t+(.*)$", line)
        if m:
            dic[m.group(1).strip()] = m.group(2).strip()
    return head, data, dic


def page_text(p):
    try:
        t = pathlib.Path(p).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", t)
    t = re.sub(r"(?s)<!--.*?-->", " ", t)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", t)).split())


def qlab(d):
    return f"{d[:4]}Q{(int(d[5:7]) + 2) // 3}"


def pct(a, b):
    return None if a is None or not b else 100.0 * a / b


def add(xs):
    return None if any(x is None for x in xs) else sum(xs)


# ───────────────────────── 句子（hfagg 的「看到什麼」） ─────────────────────────
def chk_seen(book, sent, label, dates, vals, unit="%", nd=1, **kw):
    """vals＝重算值（% 或倍），dates＝季末日期。"""
    item = f"看到什麼：{label}"
    pts = [(d, v) for d, v in zip(dates, vals) if v is not None]
    if len(pts) < 2:
        (book.passed if sent == f"{label}：資料不足（{len(pts)} 季）。" else book.failed)(CAT, item, sent, f"資料不足（{len(pts)} 季）", **kw)
        return
    N = r"-?\d+(?:\.\d+)?"
    U = re.escape(unit)
    Q = r"\d{4}Q[1-4]"
    pp = "個百分點" if unit == "%" else unit.strip()
    m = re.fullmatch(rf"{re.escape(label)}：(?P<q0>{Q}) (?P<v0>{N}){U} → (?P<q1>{Q}) (?P<v1>{N}){U}（(?P<d>[+-]{N})\s+{re.escape(pp)}）；"
                     rf"最高 (?P<vh>{N}){U}（(?P<qh>{Q})）、最低 (?P<vl>{N}){U}（(?P<ql>{Q})）(?P<rest>.*)。", sent or "")
    if not m:
        book.failed(CAT, item + "（句型）", sent, "句型對不上（起點→最新；最高、最低；2020Q1、2022 的變化）", **kw)
        return
    g = m.groupdict()
    half = 0.5 * 10 ** -nd + 1e-9
    mp = {qlab(d): v for d, v in pts}
    (d0, v0), (d1, v1) = pts[0], pts[-1]
    hi, lo = max(v for _, v in pts), min(v for _, v in pts)
    close = lambda s, v: abs(float(s) - v) <= half   # noqa: E731
    res = [("起點", g["q0"] == qlab(d0) and close(g["v0"], v0), f"{qlab(d0)} {v0:.4f}"),
           ("最新", g["q1"] == qlab(d1) and close(g["v1"], v1), f"{qlab(d1)} {v1:.4f}"),
           ("變化", close(g["d"], v1 - v0) or abs(float(g["d"]) - (float(g["v1"]) - float(g["v0"]))) <= half, f"{v1 - v0:+.4f}"),
           ("最高", g["qh"] in mp and close(g["vh"], mp[g["qh"]]) and close(g["vh"], hi), f"{hi:.4f}"),
           ("最低", g["ql"] in mp and close(g["vl"], mp[g["ql"]]) and close(g["vl"], lo), f"{lo:.4f}")]
    want = [(a, b) for a, b in (("2019-12-31", "2020-03-31"), ("2021-12-31", "2022-12-31")) if dict(pts).get(a) is not None and dict(pts).get(b) is not None]
    segs = re.findall(rf"；({Q})→({Q}) ({N}){U}→({N}){U}（([+-]{N})）", g["rest"])
    ok = len(segs) == len(want) and "".join(f"；{a}→{b} {x}{unit}→{y}{unit}（{z}）" for a, b, x, y, z in segs) == g["rest"]
    for (a, b), s in zip(want, segs):
        va, vb = dict(pts)[a], dict(pts)[b]
        ok = ok and s[0] == qlab(a) and s[1] == qlab(b) and close(s[2], va) and close(s[3], vb) and (close(s[4], vb - va) or abs(float(s[4]) - (float(s[3]) - float(s[2]))) <= half)
    res.append(("2019Q4→2020Q1、2021Q4→2022Q4 兩段", ok, "；".join(f"{qlab(a)}→{qlab(b)} {dict(pts)[a]:.3f}→{dict(pts)[b]:.3f}" for a, b in want)))
    for nm, ok_, calc in res:
        (book.passed if ok_ else book.failed)(CAT, f"{item}｜{nm}", sent, calc, tol="句子印出來的位數（半個顯示單位）", **kw)


# ───────────────────────── 逐項比對 ─────────────────────────
def _series(book, item, page, calc, tol, dates, nd=None, **kw):
    """一條逐季序列：長度完全相等，每一季一筆比對（None 對 None 才算對）。"""
    if page is None or len(page) != len(calc):
        book.failed(CAT, f"{item}（季數）", None if page is None else len(page), len(calc), **kw)
        return
    for d, a, b in zip(dates, page, calc):
        if a is None and b is None:
            book.passed(CAT, item, None, None, period=qlab(d), tol="兩邊都是空值（原始檔沒有數字）", **kw)
        else:
            book.check(CAT, item, a, b, tol, nd=nd, period=qlab(d), **kw)


def audit(book, raw, site, know_dir, log=print):
    n0 = len(book.rows)
    Ck = book.check
    raw = pathlib.Path(raw)
    T = dict(tab="cot")
    if not site.get("ok"):
        book.unverifiable(CAT, "對沖基金業整體", site.get("why"), "網站這次寫的是「資料暫時取不到」", **T)
        return
    O = read_ofr(raw)
    if "FPF-ALLQHF_NAV_SUM" not in O:
        book.unverifiable(CAT, "OFR 原始檔", None, "data/raw/hfagg/ofr/ 讀不到 FPF-ALLQHF_NAV_SUM", **T)
        return
    dates = sorted(O["FPF-ALLQHF_NAV_SUM"]["obs"])
    ser = lambda c: [O[c]["obs"].get(d) if c in O else None for d in dates]   # noqa: E731
    src = lambda *cs: "OFR " + "、".join(cs)                                   # noqa: E731
    sub = "對沖基金業整體"
    kw0 = dict(subject=sub, **T)
    Ck(CAT, "季別（日期清單）", site["dates"], dates, source=src("FPF-ALLQHF_NAV_SUM"), **kw0)
    Ck(CAT, "季標籤", site["quarters"], [qlab(d) for d in dates], **kw0)
    Ck(CAT, "第一季", site["first"], dates[0], **kw0)
    Ck(CAT, "最新一季", site["latest"], dates[-1], **kw0)
    Ck(CAT, "最新一季標籤", site["latest_q"], qlab(dates[-1]), **kw0)
    Ck(CAT, "OFR 最後更新", site.get("ofr_last_update"), (O["FPF-ALLQHF_NAV_SUM"]["meta"].get("schedule") or {}).get("last_update"), **kw0)
    nav = ser("FPF-ALLQHF_NAV_SUM")
    gav, gne, cnt = ser("FPF-ALLQHF_GAV_SUM"), ser("FPF-ALLQHF_GNE_SUM"), ser("FPF-ALLQHF_COUNT")
    for k, v, c in (("nav_usd", nav, "FPF-ALLQHF_NAV_SUM"), ("gav_usd", gav, "FPF-ALLQHF_GAV_SUM"), ("gne_usd", gne, "FPF-ALLQHF_GNE_SUM"), ("count", cnt, "FPF-ALLQHF_COUNT")):
        _series(book, f"全體：{k}", site.get(k), v, "copy", dates, source=src(c), **kw0)
    _series(book, "全體：總名目占淨資產", site.get("gne_pct"), [pct(a, b) for a, b in zip(gne, nav)], "pct", dates, nd=2, source=src("FPF-ALLQHF_GNE_SUM", "NAV_SUM"), **kw0)
    _series(book, "前 10 大占全體總名目", site.get("n10_gne_pct"), ser("FPF-ALLQHF_N10_GNE_PERCENT"), "copy", dates, source=src("FPF-ALLQHF_N10_GNE_PERCENT"), **kw0)
    # C3：七類
    cls = {}
    for c in CLASSES:
        L, S, G, N10 = (ser(f"FPF-ASSETCLASS_{c}_{k}_SUM") for k in ("LGNE", "SGNE", "GNE", "N10_GNE"))
        cls[c] = dict(L=L, S=S, G=G, N10=N10)
        P = (site.get("classes") or {}).get(c.lower())
        ckw = dict(subject=f"{sub}｜資產類別 {c}", **T)
        if P is None:
            book.failed(CAT, "資產類別", None, c, **ckw)
            continue
        Ck(CAT, "代碼", P.get("codes"), dict(long=f"FPF-ASSETCLASS_{c}_LGNE_SUM", short=f"FPF-ASSETCLASS_{c}_SGNE_SUM", gross=f"FPF-ASSETCLASS_{c}_GNE_SUM",
                                             top10=f"FPF-ASSETCLASS_{c}_N10_GNE_SUM"), **ckw)
        s_ = src(f"FPF-ASSETCLASS_{c}_*")
        _series(book, "多方名目", P.get("long_usd"), L, "copy", dates, source=s_, **ckw)
        _series(book, "空方名目", P.get("short_usd"), S, "copy", dates, source=s_, **ckw)
        _series(book, "總名目", P.get("gross_usd"), G, "copy", dates, source=s_, **ckw)
        _series(book, "前 10 大占該類", P.get("top10"), N10, "copy", dates, source=s_, **ckw)
        _series(book, "多方占淨資產", P.get("long"), [pct(a, n) for a, n in zip(L, nav)], "pct", dates, nd=2, source=s_, **ckw)
        _series(book, "空方占淨資產", P.get("short"), [pct(a, n) for a, n in zip(S, nav)], "pct", dates, nd=2, source=s_, **ckw)
        _series(book, "淨占淨資產", P.get("net"), [pct(None if a is None or b is None else a - b, n) for a, b, n in zip(L, S, nav)], "pct", dates, nd=2, source=s_, **ckw)
        for d, a, b, g in zip(dates, L, S, G):
            if None not in (a, b, g):
                Ck(CAT, "原始檔：多＋空＝總名目", a + b, g, "money", period=qlab(d), source=s_, **ckw)
        if P.get("seen"):
            chk_seen(book, P["seen"], f"{P['name']}多方占淨資產", dates, [pct(a, n) for a, n in zip(L, nav)], **ckw)
    # C4：五大市場
    eqp = {"eqsec": ("FPF-ASSETCLASS_LEQYSEC_SUM", "FPF-ASSETCLASS_SEQYSEC_SUM"), "eqderiv": ("FPF-ASSETCLASS_LEQYDERIV_SUM", "FPF-ASSETCLASS_SEQYDERIV_SUM"),
           "treasury": ("FPF-ASSETCLASS_LTREASURY_SUM", "FPF-ASSETCLASS_STREASURY_SUM")}
    cash = cash_mine(O, dates, gav, nav, ser)
    mk = {m["id"]: m for m in site.get("markets") or []}
    Ck(CAT, "市場列（順序）", [m["id"] for m in site.get("markets") or []], ["equity", "bonds", "fx", "commodity", "cash", "ird", "other"], **kw0)
    for mid, m in mk.items():
        mkw = dict(subject=f"{sub}｜市場 {m.get('name')}", **T)
        if mid == "commodity":
            nums = {k: m.get(k) for k in ("long", "short", "net", "long_usd", "short_usd", "top10")}
            lat = {k: (m.get("latest") or {}).get(k) for k in ("long", "short", "net", "long_usd", "short_usd", "top10")}
            fst = {k: (m.get("first") or {}).get(k) for k in ("long", "short", "net")}
            ok = all(v is None for v in list(nums.values()) + list(lat.values()) + list(fst.values())) and m.get("no_data") is True and not m.get("parts")
            (book.passed if ok else book.failed)(CAT, "商品列沒有任何數字（OFR 沒有單獨的商品欄）", json.dumps(dict(nums, latest=lat, first=fst), ensure_ascii=False), "全部空值", **mkw)
            Ck(CAT, "商品列：出處指向 OTHER 代碼", m.get("prov_codes"), ["FPF-ASSETCLASS_OTHER_LGNE_SUM"], **mkw)
            continue
        if mid == "cash":
            _series(book, "現金：回推金額", m.get("long_usd"), cash["usd"], "money", dates, source="OFR 九種策略 CASHRATIO_GAVWMEAN × GAV_SUM", **mkw)
            L, S = cash["usd"], None
            _series(book, "現金：占淨資產", m.get("long"), [pct(a, n) for a, n in zip(L, nav)], "pct", dates, nd=2, **mkw)
            Ck(CAT, "現金：沒有空方與淨", [m.get("short"), m.get("net"), m.get("short_usd")], [None, None, None], **mkw)
        else:
            cs = MKT.get(mid)
            if cs is None:
                book.failed(CAT, "市場對照", mid, "不認得的市場", **mkw)
                continue
            Ck(CAT, "對應的 OFR 資產類別", m.get("classes"), list(cs), **mkw)
            L = [add([cls[c]["L"][i] for c in cs]) for i in range(len(dates))]
            S = [add([cls[c]["S"][i] for c in cs]) for i in range(len(dates))]
            s_ = src(*[f"FPF-ASSETCLASS_{c}_LGNE／SGNE_SUM" for c in cs])
            _series(book, "多方名目" + ("（三類相加）" if len(cs) > 1 else ""), m.get("long_usd"), L, "money", dates, source=s_, **mkw)
            _series(book, "空方名目" + ("（三類相加）" if len(cs) > 1 else ""), m.get("short_usd"), S, "money", dates, source=s_, **mkw)
            _series(book, "多方占淨資產", m.get("long"), [pct(a, n) for a, n in zip(L, nav)], "pct", dates, nd=2, source=s_, **mkw)
            _series(book, "空方占淨資產", m.get("short"), [pct(a, n) for a, n in zip(S, nav)], "pct", dates, nd=2, source=s_, **mkw)
            _series(book, "淨占淨資產", m.get("net"), [pct(None if a is None or b is None else a - b, n) for a, b, n in zip(L, S, nav)], "pct", dates, nd=2, source=s_, **mkw)
            if len(cs) == 1:
                _series(book, "前 10 大占該類", m.get("top10"), cls[cs[0]]["N10"], "copy", dates, source=s_, **mkw)
            else:
                Ck(CAT, "三類相加沒有「前 10 大」", m.get("top10"), None, **mkw)
            Ck(CAT, "出處代碼", m.get("prov_codes"), [f"FPF-ASSETCLASS_{c}_{k}_SUM" for c in cs for k in ("LGNE", "SGNE", "GNE", "N10_GNE")], **mkw)
            want_parts = {"equity": ["eqsec", "eqderiv"], "bonds": ["usgov", "sovereign", "credit", "treasury"]}.get(mid, [])
            Ck(CAT, "點開的拆項", [p["id"] for p in m.get("parts") or []], want_parts, **mkw)
            for p in m.get("parts") or []:
                pkw = dict(mkw, subject=f"{mkw['subject']}｜{p.get('name')}")
                if p["id"] in eqp:
                    lc, sc = eqp[p["id"]]
                    pL, pS = ser(lc), ser(sc)
                    Ck(CAT, "拆項代碼", p.get("codes"), dict(long=lc, short=sc), **pkw)
                else:
                    c = p["id"].upper()
                    pL, pS = cls[c]["L"], cls[c]["S"]
                _series(book, "拆項多方名目", p.get("long_usd"), pL, "copy", dates, **pkw)
                _series(book, "拆項空方名目", p.get("short_usd"), pS, "copy", dates, **pkw)
                _series(book, "拆項多方占淨資產", p.get("long"), [pct(a, n) for a, n in zip(pL, nav)], "pct", dates, nd=2, **pkw)
                _series(book, "拆項空方占淨資產", p.get("short"), [pct(a, n) for a, n in zip(pS, nav)], "pct", dates, nd=2, **pkw)
                _series(book, "拆項淨占淨資產", p.get("net"), [pct(None if a is None or b is None else a - b, n) for a, b, n in zip(pL, pS, nav)], "pct", dates, nd=2, **pkw)
                if p.get("seen"):
                    chk_seen(book, p["seen"], f"{p['name']}多方占淨資產", dates, [pct(a, n) for a, n in zip(pL, nav)], **pkw)
        # 最新一季、第一季、句子
        Lp = [pct(a, n) for a, n in zip(L, nav)]
        idx = max((i for i, v in enumerate(Lp) if v is not None), default=None)
        lat = m.get("latest") or {}
        if idx is not None:
            i = idx
            lkw = dict(mkw, period=qlab(dates[i]))
            Ck(CAT, "最新一季：季", lat.get("q"), qlab(dates[i]), **lkw)
            Ck(CAT, "最新一季：多方占淨資產", lat.get("long"), Lp[i], "pct", nd=2, **lkw)
            Ck(CAT, "最新一季：多方金額", lat.get("long_usd"), L[i], "money", **lkw)
            Ck(CAT, "最新一季：淨資產", lat.get("nav_usd"), nav[i], "copy", **lkw)
            if S is not None:
                Ck(CAT, "最新一季：空方占淨資產", lat.get("short"), pct(S[i], nav[i]), "pct", nd=2, **lkw)
                Ck(CAT, "最新一季：淨占淨資產", lat.get("net"), pct(L[i] - S[i], nav[i]), "pct", nd=2, **lkw)
                Ck(CAT, "最新一季：空方金額", lat.get("short_usd"), S[i], "money", **lkw)
            fs = m.get("first") or {}
            Ck(CAT, "第一季：多方占淨資產", fs.get("long"), Lp[0], "pct", nd=2, **dict(mkw, period=qlab(dates[0])))
        subj = "「其他」類（含商品、MBS、不動產、美元存款）" if mid == "other" else m.get("name")
        chk_seen(book, m.get("seen"), "未設質現金占淨資產" if mid == "cash" else f"{subj}多方占淨資產", dates, Lp, **mkw)
        if S is not None and m.get("seen_net"):
            chk_seen(book, m["seen_net"], f"{subj}淨（多−空）占淨資產", dates, [pct(None if a is None or b is None else a - b, n) for a, b, n in zip(L, S, nav)], **mkw)
    # 現金細節
    C = site.get("cash") or {}
    ckw = dict(subject=f"{sub}｜現金回推", **T)
    _series(book, "現金：回推金額（總資產加權）", C.get("usd"), cash["usd"], "money", dates, **ckw)
    _series(book, "現金：回推金額（淨資產加權，核對用）", C.get("usd_navw"), cash["usd_n"], "money", dates, **ckw)
    _series(book, "現金：占淨資產", C.get("long"), [pct(a, n) for a, n in zip(cash["usd"], nav)], "pct", dates, nd=2, **ckw)
    _series(book, "現金：占總資產", C.get("of_gav"), [pct(a, n) for a, n in zip(cash["usd"], gav)], "pct", dates, nd=2, **ckw)
    Ck(CAT, "現金：缺值的季與缺的代碼", [(g["q"], g["missing"]) for g in C.get("gaps") or []], cash["gaps"], **ckw)
    Ck(CAT, "現金：用到的代碼", C.get("codes"), [f"FPF-STRATEGY_{s}_{k}" for s in STRATS for k in ("CASHRATIO_GAVWMEAN", "GAV_SUM")], **ckw)
    # 附買回
    rp = site.get("repo") or {}
    rkw = dict(subject=f"{sub}｜附買回", **T)
    for k, c in (("repo", "FPF-ASSETCLASS_REPO_REPO_SUM"), ("reverse", "FPF-ASSETCLASS_REPO_REVERSEREPO_SUM")):
        _series(book, f"{k} 金額", rp.get(f"{k}_usd"), ser(c), "copy", dates, source=src(c), **rkw)
        _series(book, f"{k} 占淨資產", rp.get(k), [pct(a, n) for a, n in zip(ser(c), nav)], "pct", dates, nd=2, source=src(c), **rkw)
    audit_strats(book, site, O, dates, nav, ser)
    audit_fed(book, site, raw)
    audit_text(book, site, O, raw)
    audit_cohort(book, site, pathlib.Path(know_dir))
    audit_recon(book, site, O, dates, cls, nav, gav, gne, cnt, cash, ser, raw)
    log(f"[audit hfagg] 完成：{len(book.rows) - n0} 筆")


def cash_mine(O, dates, gav, nav, ser):
    usd, usd_n, gaps = [], [], []
    G = {s: (ser(f"FPF-STRATEGY_{s}_CASHRATIO_GAVWMEAN"), ser(f"FPF-STRATEGY_{s}_GAV_SUM"), ser(f"FPF-STRATEGY_{s}_CASHRATIO_NAVWMEAN"), ser(f"FPF-STRATEGY_{s}_NAV_SUM"))
         for s in STRATS}
    for i, d in enumerate(dates):
        miss = [f"FPF-STRATEGY_{s}_{k}" for s in STRATS for k, v in (("CASHRATIO_GAVWMEAN", G[s][0][i]), ("GAV_SUM", G[s][1][i])) if v is None]
        if miss:
            gaps.append((qlab(d), miss))
        usd.append(None if miss else sum(G[s][0][i] / 100.0 * G[s][1][i] for s in STRATS))
        bn = [(G[s][2][i], G[s][3][i]) for s in STRATS]
        usd_n.append(None if any(a is None or b is None for a, b in bn) else sum(a / 100.0 * b for a, b in bn))
    return dict(usd=usd, usd_n=usd_n, gaps=gaps)


def audit_strats(book, site, O, dates, nav, ser):
    Ck = book.check
    T = dict(tab="cot")
    st = {x["id"]: x for x in site.get("strategies") or []}
    Ck(CAT, "策略分群（順序）", [x["id"] for x in site.get("strategies") or []], list(STRATS), subject="對沖基金業整體｜策略分群", **T)
    li = len(dates) - 1
    keys = dict(count="COUNT", gav="GAV_SUM", nav="NAV_SUM", gne="GNE_SUM", borrowing="BORROWING_SUM", lev_gav="LEVERAGERATIO_GAVWMEAN",
                lev_nav="LEVERAGERATIO_NAVWMEAN", cash_gav="CASHRATIO_GAVWMEAN", cash_nav="CASHRATIO_NAVWMEAN")
    for s in STRATS:
        x = st.get(s)
        kw = dict(subject=f"對沖基金業整體｜策略 {s}", **T)
        if x is None:
            book.failed(CAT, "策略", None, s, **kw)
            continue
        mine = {k: ser(f"FPF-STRATEGY_{s}_{c}") for k, c in keys.items()}
        for k, c in keys.items():
            _series(book, f"{k}", x.get(k), mine[k], "copy", dates, source=f"OFR FPF-STRATEGY_{s}_{c}", **kw)
        Ck(CAT, "有沒有借款序列", x.get("has_borrowing"), f"FPF-STRATEGY_{s}_BORROWING_SUM" in O, **kw)
        share = [pct(a, b) for a, b in zip(mine["nav"], nav)]
        _series(book, "占全體淨資產", x.get("nav_share"), share, "pct", dates, nd=2, **kw)
        mine["nav_share"] = share
        en = ((O.get(f"FPF-STRATEGY_{s}_NAV_SUM") or {}).get("meta", {}).get("description") or {}).get("name", "").split(":")[0]
        Ck(CAT, "英文名稱（OFR 原文）", x.get("en"), en, **kw)
        for k in ("count", "gav", "nav", "gne", "borrowing", "lev_gav", "lev_nav", "cash_gav", "cash_nav", "nav_share"):
            Ck(CAT, f"最新一季：{k}", (x.get("latest") or {}).get(k), mine[k][li], "pct" if k == "nav_share" else "copy", nd=2 if k == "nav_share" else None,
               period=qlab(dates[li]), **kw)
        for k in ("count", "nav", "lev_gav", "cash_gav", "nav_share"):
            Ck(CAT, f"第一季：{k}", (x.get("first") or {}).get(k), mine[k][0], "pct" if k == "nav_share" else "copy", nd=2 if k == "nav_share" else None,
               period=qlab(dates[0]), **kw)
        nm = x.get("name")
        chk_seen(book, x.get("seen"), f"{nm}策略的槓桿（總資產加權）", dates, mine["lev_gav"], unit=" 倍", nd=2, **kw)
        chk_seen(book, x.get("seen_cash"), f"{nm}策略的未設質現金比（占總資產）", dates, mine["cash_gav"], **kw)
        chk_seen(book, x.get("seen_share"), f"{nm}策略占全體淨資產", dates, share, **kw)
    # strat_lead
    lead = site.get("strat_lead") or ""
    kw = dict(subject="對沖基金業整體｜策略分群最新一季摘要句", period=qlab(dates[li]), **T)
    m = re.fullmatch(r"(\d{4}Q\d) 淨資產最多的三群：(.+?)；槓桿（總資產加權）最高：(.+?)；未設質現金比（占總資產）最高：(.+?)。", lead)
    if not m:
        book.failed(CAT, "摘要句（句型）", lead, "季 淨資產最多的三群：…；槓桿…；未設質現金比…", **kw)
    else:
        Ck(CAT, "摘要句：季", m.group(1), qlab(dates[li]), **kw)
        val = {s: dict(nav_share=pct(ser(f"FPF-STRATEGY_{s}_NAV_SUM")[li], nav[li]), lev_gav=ser(f"FPF-STRATEGY_{s}_LEVERAGERATIO_GAVWMEAN")[li],
                       cash_gav=ser(f"FPF-STRATEGY_{s}_CASHRATIO_GAVWMEAN")[li]) for s in STRATS}
        zh2s = {(st.get(s) or {}).get("name"): s for s in STRATS}
        for grp, k, unit in ((m.group(2), "nav_share", "%"), (m.group(3), "lev_gav", " 倍"), (m.group(4), "cash_gav", "%")):
            items = [re.fullmatch(rf"(.+) (-?\d+\.\d){re.escape(unit)}", it) for it in grp.split("、")]
            top = sorted((s for s in STRATS if val[s][k] is not None), key=lambda s: -val[s][k])[:3]
            got = [zh2s.get(it.group(1)) if it else None for it in items]
            vals = {s: val[s][k] for s in STRATS if val[s][k] is not None}
            # 前三名：點名的三群要是重算值最大的三群（並列在半個顯示單位內不算錯）、數字照印出來的位數
            third = sorted(vals.values(), reverse=True)[2] if len(vals) >= 3 else None
            ok = len(got) == 3 and all(g in vals and vals[g] >= third - 0.05 for g in got) and all(abs(float(it.group(2)) - vals[g]) <= 0.05 + 1e-9 for it, g in zip(items, got))
            (book.passed if ok else book.failed)(CAT, f"摘要句：{k} 前三名", grp, "、".join(f"{s} {vals[s]:.3f}" for s in top), tol="句子印出來的位數（半個顯示單位）", **kw)
    # 規模分群
    zz = {z["id"]: z for z in site.get("sizes") or []}
    for z in SIZES:
        x = zz.get(z)
        kw = dict(subject=f"對沖基金業整體｜規模 {z}", **T)
        if x is None:
            book.failed(CAT, "規模分群", None, z, **kw)
            continue
        for k, (c, _) in SIZE_KW.items():
            code = f"FPF-ALLQHF_{z}_{c}"
            if code in O:
                _series(book, k, x.get(k), ser(code), "copy", dates, source=f"OFR {code}", **kw)
            else:
                Ck(CAT, f"{k}：OFR 沒有這個代碼 → 空值", x.get(k), None, source=f"OFR 目錄沒有 {code}", **kw)
        Ck(CAT, "代碼", x.get("codes"), {c: f"FPF-ALLQHF_{z}_{c}" for c in ("LEVERAGERATIO_AVERAGE", "CASHRATIO_AVERAGE", "COUNT_AVERAGE", "SHARE_AVERAGE", "GAV_SHARE")
                                        if f"FPF-ALLQHF_{z}_{c}" in O}, **kw)
        if x.get("lev"):
            chk_seen(book, x.get("seen"), f"{x['name']}的槓桿（簡單平均）", dates, ser(f"FPF-ALLQHF_{z}_LEVERAGERATIO_AVERAGE"), unit=" 倍", nd=2, **kw)
        if x.get("cash"):
            chk_seen(book, x.get("seen_cash"), f"{x['name']}的未設質現金比", dates, ser(f"FPF-ALLQHF_{z}_CASHRATIO_AVERAGE"), **kw)


def audit_fed(book, site, raw):
    Ck = book.check
    T = dict(tab="cot")
    F = site.get("fed")
    R = read_fed(raw)
    kw = dict(subject="對沖基金業整體｜聯準會資產負債表", **T, source="聯準會 all_hedge_funds_balance_sheet.csv")
    if R is None:
        (book.passed if F is None else book.failed)(CAT, "聯準會 CSV", "有" if F else None, "快取沒有", **kw)
        return
    head, rows, dic = R
    fd = [r["Date"] for r in rows]
    Ck(CAT, "季別", F.get("dates"), fd, **kw)
    Ck(CAT, "欄名", F.get("columns"), head, **kw)
    col = lambda c: [r.get(c) for r in rows]   # noqa: E731
    ta = col("Total assets")
    for k, c in (("total_assets_bn", "Total assets"), ("net_assets_bn", "Total net assets"), ("liabilities_bn", "Total liabilities")):
        _series(book, k, F.get(k), col(c), "copy", fd, **kw)
    gg = {g["id"]: g for g in F.get("groups") or []}
    Ck(CAT, "分組（順序）", [g["id"] for g in F.get("groups") or []], [g for g, _ in FED], **kw)
    sums = []
    for gid, cols in FED:
        g = gg.get(gid) or {}
        gkw = dict(kw, subject=f"{kw['subject']}｜{g.get('name') or gid}")
        Ck(CAT, "這一組的欄", g.get("cols"), list(cols), **gkw)
        v = [add([r.get(c) for c in cols]) for r in rows]
        sums.append(v)
        _series(book, "十億美元", g.get("usd_bn"), v, "money", fd, **gkw)
        p_ = [pct(a, t) for a, t in zip(v, ta)]
        _series(book, "占總資產", g.get("pct"), p_, "pct", fd, nd=2, **gkw)
        for c in cols:
            Ck(CAT, f"欄定義（Data Dictionary 原文）：{c}", (g.get("defs") or {}).get(c), dic.get(c), **gkw)
        chk_seen(book, g.get("seen"), f"{(g.get('name') or '').split('（')[0]}占總資產", fd, p_, **gkw)
    tot8 = [add([s[i] for s in sums]) for i in range(len(rows))]
    for d, a, b in zip(fd, tot8, ta):
        if a is not None and b is not None:
            ok = abs(a - b) <= 11 * 0.005 + 1e-9
            (book.passed if ok else book.failed)(CAT, "原始檔：八組相加＝Total assets（衍生品不在總資產裡）", round(a, 2), b, period=qlab(d), **kw,
                                                tol="CSV 每欄四捨五入到 0.01；十一欄（含總資產）各差半個顯示單位：|差|≤0.055")
    der = col("Derivatives (long value)")
    D = F.get("deriv") or {}
    _series(book, "衍生品多方價值", D.get("usd_bn"), der, "copy", fd, **kw)
    dp = [pct(a, t) for a, t in zip(der, ta)]
    _series(book, "衍生品 ÷ 總資產", D.get("pct"), dp, "pct", fd, nd=2, **kw)
    Ck(CAT, "衍生品不在總資產裡", D.get("in_total"), False, **kw)
    Ck(CAT, "衍生品定義（Data Dictionary 原文）", D.get("defn"), dic.get("Derivatives (long value)"), **kw)
    chk_seen(book, D.get("seen"), "衍生品多方價值 ÷ 總資產（不在總資產裡）", fd, dp, **kw)
    _series(book, "淨資產 ÷ 總資產", F.get("net_pct"), [pct(a, t) for a, t in zip(col("Total net assets"), ta)], "pct", fd, nd=2, **kw)
    li = len(rows) - 1
    L = F.get("latest") or {}
    lkw = dict(kw, period=qlab(fd[li]))
    Ck(CAT, "最新一季：季", L.get("q"), qlab(fd[li]), **lkw)
    Ck(CAT, "最新一季：總資產", L.get("total_bn"), ta[li], "copy", **lkw)
    Ck(CAT, "最新一季：淨資產", L.get("net_bn"), col("Total net assets")[li], "copy", **lkw)
    Ck(CAT, "最新一季：衍生品", L.get("deriv_bn"), der[li], "copy", **lkw)
    Ck(CAT, "最新一季：衍生品 ÷ 總資產", L.get("deriv_pct"), dp[li], "pct", nd=2, **lkw)
    for r, (gid, _), v in zip(L.get("rows") or [], FED, sums):
        Ck(CAT, f"最新一季：{gid} 十億美元", r.get("bn"), v[li], "money", **lkw)
        Ck(CAT, f"最新一季：{gid} 占總資產", r.get("pct"), pct(v[li], ta[li]), "pct", nd=2, **lkw)
    # 全部欄位定義
    nodef = []
    for c in head[1:]:
        p, mine = (F.get("defs") or {}).get(c), dic.get(c)
        note = ""
        if mine is None:
            near = next((k for k in dic if re.sub(r"\s+", "", k) == re.sub(r"\s+", "", c)), None)
            if near:
                mine, note = dic[near], f"CSV 欄名和 Data Dictionary 的「{near}」只差空白，視為同一欄"
        if mine is None:
            nodef.append(c)
        Ck(CAT, f"欄定義：{c}", p, mine, note=note, **kw)
    Ck(CAT, "Data Dictionary 找不到定義的欄（defs_missing）", F.get("defs_missing"), nodef, **kw)
    Ck(CAT, "最新一季：淨資產 ÷ 總資產", L.get("net_pct"), pct(col("Total net assets")[li], ta[li]), "pct", nd=2, **lkw)
    unit_ok = all("reported in billions of dollars" in (dic.get(c) or "") for c in ("Total assets", "Total net assets", "Derivatives (long value)"))
    (book.passed if unit_ok and "十億美元" in (F.get("unit") or "") else book.failed)(CAT, "單位（Data Dictionary：billions of dollars）", F.get("unit"), "billions of dollars" if unit_ok else "字典沒寫", **kw)


def audit_text(book, site, O, raw):
    Ck = book.check
    T = dict(tab="cot")
    kw = dict(subject="對沖基金業整體｜原文定義", **T)
    for grp, D in (("defs", site.get("defs") or {}), ("considered", site.get("considered") or {})):
        for code, d in D.items():
            ckw = dict(kw, subject=f"{kw['subject']}｜{code}", source=f"data/raw/hfagg/ofr/{code}.json")
            if code not in O:
                book.failed(CAT, f"{grp}：原始檔有這個代碼", code, None, **ckw)
                continue
            m = O[code]["meta"]
            ds = m.get("description") or {}
            mine = dict(name=ds.get("name"), notes=ds.get("notes"), description=ds.get("description") or None, unit=(m.get("unit") or {}).get("name"),
                        last_update=(m.get("schedule") or {}).get("last_update"), start=(m.get("schedule") or {}).get("start_date"), url=OFR_SERIES + code)
            for k, v in mine.items():
                Ck(CAT, f"{grp}：{k}（逐字）", d.get(k), v, **ckw)
            if grp == "considered":
                (book.passed if d.get("why_not") else book.failed)(CAT, "considered：寫了為什麼不用", d.get("why_not"), "要有", **ckw)
    used = set()
    for c in (site.get("classes") or {}).values():
        used |= set((c.get("codes") or {}).values())
    for m in site.get("markets") or []:
        used |= set(m.get("prov_codes") or [])
        for p in m.get("parts") or []:
            used |= set((p.get("codes") or {}).values())
    used |= set((site.get("cash") or {}).get("codes") or [])
    used |= set(((site.get("repo") or {}).get("codes") or {}).values())
    for z in site.get("sizes") or []:
        used |= set((z.get("codes") or {}).values())
    miss = sorted(c for c in used if c not in (site.get("defs") or {}))
    (book.passed if not miss else book.failed)(CAT, "網站用到的每個代碼都附原文定義", len(used), "；".join(miss) or "都有", **kw)
    # 原文句子
    for name, url_page, Q in (("OFR", raw / "ofr_fpf_datasets.htm", site.get("quotes") or {}), ("聯準會", raw / "fed_efa_hedge_funds.htm", (site.get("fed") or {}).get("quotes") or {})):
        text = page_text(url_page)
        for k, q in Q.items():
            qkw = dict(kw, subject=f"{kw['subject']}｜{name}原文 {k}", source=str(url_page.relative_to(raw.parent.parent)) if raw.parent.parent in url_page.parents else url_page.name)
            hit = (q.get("quote") or "") in text
            Ck(CAT, "網站寫的「找到」旗標＝重找的結果", q.get("found"), hit, **qkw)
            if hit:
                book.passed(CAT, "原文句子在快取的說明頁裡", q.get("quote"), "找到", **qkw)
            else:
                book.review(CAT, "原文句子在快取的說明頁裡", q.get("quote"), "快取頁裡找不到這一句（逐字）", **qkw)
    # 網站自己的中文說明 → metadata 原文關鍵字
    mk = {m["id"]: m for m in site.get("markets") or []}
    for mid, (code, kws) in NOTE_KW.items():
        notes = (((O.get(code) or {}).get("meta") or {}).get("description") or {}).get("notes") or ""
        miss = [w for w in kws if w.lower() not in notes.lower()]
        nkw = dict(kw, subject=f"對沖基金業整體｜市場 {(mk.get(mid) or {}).get('name')}｜說明", source=f"OFR {code} metadata")
        if miss:
            book.review(CAT, "網站說明的對應在 OFR 原文找得到", (mk.get(mid) or {}).get("note"), "找不到：" + "；".join(miss), **nkw)
        else:
            book.passed(CAT, "網站說明的對應在 OFR 原文找得到", ((mk.get(mid) or {}).get("note") or "")[:120], "、".join(kws), **nkw)
    for z in SIZES:
        for k, (c, w) in SIZE_KW.items():
            code = f"FPF-ALLQHF_{z}_{c}"
            if code not in O:
                continue
            d = (O[code]["meta"].get("description") or {})
            hit = w.lower() in f"{d.get('name')} {d.get('notes')}".lower()
            (book.passed if hit else book.review)(CAT, f"規模分群欄位 {k} 的意思（OFR 原文關鍵字「{w}」）", k, "找到" if hit else "找不到", subject=f"對沖基金業整體｜規模 {z}",
                                                 source=f"OFR {code} metadata", **T)
    # 限制句裡的數字
    lim = " ".join(site.get("limits") or [])
    li = len(site["dates"]) - 1
    cnt = (O.get("FPF-ALLQHF_COUNT") or {}).get("obs", {}).get(site["dates"][li])
    m = re.search(r"(\d{4}Q\d) 共 (\d+) 檔", lim)
    Ck(CAT, "限制句：最新一季的合格對沖基金檔數", int(m.group(2)) if m else None, int(cnt) if cnt is not None else None, subject="對沖基金業整體｜限制", **T)
    m = re.search(r"最新一季是 (\d{4}Q\d)（季末 (\d{4}-\d{2}-\d{2})，OFR 最後更新 ([^）]+)）", lim)
    Ck(CAT, "限制句：最新一季、季末、OFR 最後更新", list(m.groups()) if m else None,
       [site["latest_q"], site["latest"], (O["FPF-ALLQHF_NAV_SUM"]["meta"].get("schedule") or {}).get("last_update")], subject="對沖基金業整體｜限制", **T)
    fq = ((site.get("fed") or {}).get("latest") or {}).get("q")
    m = re.search(r"只到 (\d{4}Q\d)", lim)
    Ck(CAT, "限制句：聯準會這張表只到哪一季", m.group(1) if m else None, fq, subject="對沖基金業整體｜限制", **T)


def audit_cohort(book, site, know):
    Ck = book.check
    try:
        K = tomllib.loads((know / "hf_cohort.toml").read_text(encoding="utf-8"))
        Sc = tomllib.loads((know / "inst_scale.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as e:
        book.failed(CAT, "分群知識檔", None, f"讀不到：{e}", subject="settings/knowledge/hf_cohort.toml")
        return
    scale = {x["key"]: x for x in Sc.get("inst") or []}
    rows = K.get("inst") or []
    sub = "settings/knowledge/hf_cohort.toml"
    Ck(CAT, "分群表的 key 與順序＝inst_scale.toml", [x.get("key") for x in rows], list(scale), subject=sub)
    page = {r["key"]: r for r in (site.get("cohort") or {}).get("rows") or []}
    for x in rows:
        k = x.get("key")
        kw = dict(subject=f"{sub}｜{k}", inst=k, tab="profiles")
        ok = x.get("cohort") in STRATS + ("none",) and (not x.get("alt") or x.get("alt") in STRATS) and x.get("confidence") in ("high", "medium", "low") and (x.get("reason") or "").strip()
        (book.passed if ok else book.failed)(CAT, "分群格式（cohort、alt、confidence、reason）", f"{x.get('cohort')}／{x.get('alt')}／{x.get('confidence')}", "格式正確" if ok else "格式錯", **kw)
        P = page.get(k)
        if P is None:
            book.failed(CAT, "網頁有這一家的分群", None, k, **kw)
            continue
        Ck(CAT, "網頁的 cohort", P.get("cohort"), x.get("cohort"), **kw)
        Ck(CAT, "網頁的 alt", P.get("alt"), x.get("alt") or None, **kw)
        Ck(CAT, "網頁的 reason", P.get("reason"), (x.get("reason") or "").strip(), **kw)
        Ck(CAT, "網頁的 confidence", P.get("confidence"), x.get("confidence"), **kw)
        sc = scale.get(k) or {}
        for f in ("style", "style_url", "style_quality", "style_quote"):
            Ck(CAT, f"{f} 和 inst_scale.toml 逐字相同", P.get(f), sc.get(f), source="settings/knowledge/inst_scale.toml", **kw)
        Ck(CAT, "名稱", P.get("label"), sc.get("label"), **kw)
        Ck(CAT, "策略中文名", P.get("cohort_name"), HF.STRAT_ZH.get(x.get("cohort"), "不適用"), **kw)
    b = next((x for x in rows if x.get("key") == "berkshire"), None)
    (book.passed if b and b.get("cohort") == "none" else book.failed)(CAT, "波克夏不是對沖基金、不歸群", (b or {}).get("cohort"), "none", subject=sub, inst="berkshire", tab="profiles")
    Ck(CAT, "多策略的 75% 原文", (site.get("cohort") or {}).get("multi_rule"), (site.get("quotes") or {}).get("multi", {}).get("quote"), subject=sub, tab="cot")


def audit_recon(book, site, O, dates, cls, nav, gav, gne, cnt, cash, ser, raw):
    """網站列的每一項對帳：用本檔的原始值重算 n、不相符筆數、最大差（照網站寫的容許值 tol 判相符）。"""
    T = dict(tab="cot")
    Ck = book.check
    mine = {}
    for c in CLASSES:
        mine[f"{c}：多＋空＝總名目（LGNE＋SGNE＝GNE）"] = [(a + b if a is not None and b is not None else None, g) for a, b, g in zip(cls[c]["L"], cls[c]["S"], cls[c]["G"]) if g is not None]
    mine["七類總名目相加＝全體總名目（FPF-ALLQHF_GNE_SUM）"] = [(add([cls[c]["G"][i] for c in CLASSES]), gne[i]) for i in range(len(dates))]
    for side, k, zh in (("L", "LEQY", "多"), ("S", "SEQY", "空")):
        a, b = ser(f"FPF-ASSETCLASS_{k}SEC_SUM"), ser(f"FPF-ASSETCLASS_{k}DERIV_SUM")
        mine[f"股票：現貨{zh}＋衍生品{zh}＝股票{zh}方"] = [(add([x, y]), z) for x, y, z in zip(a, b, cls["EQUITIES"][side])]
    for side, k, nm in (("L", "LTREASURY", "美國公債多方 ≤ 美國政府債多方（差＝政府債多方−公債多方，負數才算不符）"), ("S", "STREASURY", "美國公債空方 ≤ 美國政府債空方")):
        mine[nm] = [(min(0.0, b - a) if a is not None and b is not None else None, 0.0) for a, b in zip(ser(f"FPF-ASSETCLASS_{k}_SUM"), cls["USGOV"][side])]
    for k, tot, c in (("nav", nav, "NAV_SUM"), ("gav", gav, "GAV_SUM"), ("gne", gne, "GNE_SUM"), ("count", cnt, "COUNT")):
        mine[f"九種策略的 {k.upper()} 相加＝全體"] = [(add([ser(f"FPF-STRATEGY_{s}_{c}")[i] for s in STRATS]), tot[i]) for i in range(len(dates))]
    mine["現金回推：總資產加權 vs 淨資產加權（兩種回推的全體未設質現金）"] = list(zip(cash["usd"], cash["usd_n"]))
    F = read_fed(raw)
    if F:
        head, rows, _ = F
        g = lambda r, c: r.get(c)   # noqa: E731
        mine["聯準會：八類相加＝Total assets"] = [(add([add([r.get(c) for c in cols]) for _, cols in FED]), r.get("Total assets")) for r in rows]
        mine["聯準會：Total assets − Total liabilities＝Total net assets"] = [(r["Total assets"] - r["Total liabilities"] if None not in (r.get("Total assets"), r.get("Total liabilities")) else None,
                                                                        r.get("Total net assets")) for r in rows]
        mine["聯準會：公債＋公司與外國債＋其他債＝Total debt securities"] = [((g(r, "Treasury securities; asset") or 0) + (g(r, "Corporate and foreign bonds; asset") or 0)
                                                               + (g(r, "Other debt securities; asset") or 0), g(r, "Total debt securities; asset")) for r in rows]
        mine["聯準會：槓桿貸款＋其他放款＝Total loans（資產）"] = [((g(r, "Leveraged loans; asset") or 0) + (g(r, "Other loans; asset") or 0), g(r, "Total loans; asset")) for r in rows]
    recs = list(site.get("recon") or [])
    names = [r["check"] for r in recs]
    Ck(CAT, "對帳項目（集合）", sorted(set(names)), sorted(mine), subject="對沖基金業整體｜對帳", **T)
    seen = set()
    for r in recs:
        nm = r["check"]
        kw = dict(subject=f"對沖基金業整體｜對帳｜{nm}", **T)
        if nm in seen or nm not in mine:
            continue
        seen.add(nm)
        pairs = [(a, b) for a, b in mine[nm] if a is not None and b is not None]
        tol = r.get("tol") or 0
        diffs = [abs(a - b) for a, b in pairs]
        Ck(CAT, "對帳：比了幾季", r.get("n"), len(pairs), **kw)
        Ck(CAT, "對帳：不相符的季數", r.get("n_bad"), sum(1 for d in diffs if d > tol), **kw)
        Ck(CAT, "對帳：最大差", r.get("max_abs_diff"), max(diffs) if diffs else None, "num", nd=3, **kw)
        Ck(CAT, "對帳：結論（相符）", r.get("ok"), bool(pairs) and all(d <= tol for d in diffs), **kw)
