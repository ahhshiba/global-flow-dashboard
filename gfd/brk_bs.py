"""波克夏完整資產負債表（2026-11-26，規格 J）：每年 10-K 的「CONSOLIDATED BALANCE SHEETS」頁，逐年拆成
現金＋國庫券／固定到期證券／權益證券／權益法投資／其餘（營運事業）占總資產。

為什麼要讀 R 頁：波克夏用公司自訂的 XBRL 概念列「Short-term investments in U.S. Treasury Bills」，SEC 的 companyfacts
只收標準 us-gaap 概念，抓不到國庫券（近年國庫券遠大於現金）。SEC 為每份有 XBRL 的申報產生「R 頁」（R2.htm、R3.htm…，
財報檢視器用的表格），資產負債表就在其中一頁，列名與數字照原表。

抓取（只有 --refresh 才連網；規則同 gfd/inst13f.py：只連 www.sec.gov、User-Agent＝inst13f.user_agent()，
聯絡方式只從環境變數 GFD_SEC_CONTACT 或 data/inst13f/contact.txt 讀，沒有就停下；403／429 整個停下）：
  申報清單＝快取的 data/raw/inst13f/submissions/CIK0001067983*.json（13F 抓取時已經存了，包含 10-K）裡 isXBRL＝1 的 10-K
  （2009 年度起）。每份依序試 R2.htm、R3.htm、R4.htm、R2.xml（2010 年以前的檢視器是 XML），標題含 CONSOLIDATED BALANCE SHEETS
  （不含 Parenthetical）的那頁就停：每年 ≤ 4 次、總數 ≤ MAX_REQ 次、每 GAP 秒 1 次（≤ 5 次／秒）。
  原始回應存 data/raw/berkshire_bs/<受理號>/<頁>（404 存成 <頁>.404 標記，不重抓）。
解析（只用第一個數字欄＝該年底、當年公布的數字；不用之後年報的比較數）：
  資產段（「Total assets」之前）每一列依列名歸類，兩大塊（Insurance and Other、Railroad, Utilities and Energy；2017 年以前還有
  Finance and Financial Products）都有的同名列相加。單位照頁首（In Millions／Thousands／Billions）。
  對不上的列全部算「其餘」（營運事業的應收、存貨、廠房設備、商譽、鐵路與能源資產等），列名逐年記下來（--report 印出）。
  核對：總資產和 companyfacts 的 Assets 比（差 > 0.5% 標「核對不符」）。
指令：
  python3 -m gfd.brk_bs --plan       不連網：列出要抓的 10-K 與預估請求數
  python3 -m gfd.brk_bs --refresh    連 SEC（手動）
  python3 -m gfd.brk_bs --report     不連網：逐年列出解析到的每一列與歸類
  python3 -m gfd.brk_bs --selftest   封閉自我測試（假 R 頁，不連網、不寫正式 data/）
只用標準庫。
"""
import argparse
import html
import json
import pathlib
import re
import sys
import time

from . import inst13f as I

ROOT = I.ROOT
RAW = ROOT / "data" / "raw" / "berkshire_bs"
SUBS = I.RAW                       # data/raw/inst13f（submissions 快取）
FACTS = ROOT / "data" / "raw" / "sic" / "companyfacts_CIK0001067983.json"
CIK = "1067983"
FIRST_YEAR = 2009                  # 2009 年度（2010 年申報）起有 XBRL
PAGES = ("R2.htm", "R3.htm", "R4.htm", "R2.xml")
MAX_REQ = 80
GAP = 0.25                          # 秒；每秒最多 4 次（規格 ≤ 5）
URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{page}"
VERSION = "brkbs-1"
CHECK_TOL = 0.005

CATS = [   # (類別, 中文, 規則)：依序比對列名（小寫、去掉註腳記號），第一個中的算
    ("tbills", "短期美國國庫券", r"treasury bills"),
    ("mixed", "股債合計列（財務部門）", r"equity and fixed maturity|fixed maturity and equity"),
    ("fixed", "固定到期證券", r"fixed maturit"),
    ("equity", "權益證券（上市股票）", r"^(investments in )?equity securities|^investments in equity securities"),
    ("eqm", "權益法投資", r"equity method|^investments? in (the )?(kraft heinz|h\.? ?j\.? heinz|bnsf|burlington northern|pilot)"),
    ("cash", "現金及約當現金", r"^cash and cash equivalents|^cash$|^cash and equivalents"),
    ("otherinv", "其他投資（優先股、認股權證等）", r"^other investments"),
]
CAT_ZH = {c: z for c, z, _ in CATS}
CAT_ZH["rest"] = "其餘（營運事業：應收、存貨、廠房設備、商譽、鐵路與能源資產等）"
PARTS = [("cashtb", "現金＋國庫券"), ("fixed", "固定到期證券（債券）"), ("equity", "上市股票（權益證券）"), ("eqm", "權益法投資"), ("rest", "其餘（營運事業等）")]
LIMITS = [
    "資產負債表是帳面價值：權益證券與固定到期證券是公允價值（年底市價），權益法投資（Kraft Heinz、Occidental 等）與營運事業是帳面成本，不是市價。",
    "「其餘」主要是子公司的營運資產（鐵路、電力與能源、製造與零售的應收、存貨、廠房設備、商譽），也含保險業務的應收與再保資產；不是現金。",
    "2018 年以前的國庫券沒有單獨一列（含在現金及約當現金裡）；2017 年以前另有「財務與金融產品」一塊，裡面有一列股債合計，算在「其餘」並另列金額。",
    "2008 年度以前沒有 XBRL：只畫股東信／年報的年底現金（口徑不一、出處另列），其他科目不硬湊。",
]


def _zh_unit(s):
    s = (s or "").lower()
    return 1e9 if "billion" in s else 1e6 if "million" in s else 1e3 if "thousand" in s else None


def tenks(subs=SUBS):
    """快取 submissions → [dict(year, acc, filed, report)]（有 XBRL 的 10-K，FIRST_YEAR 年度起；同一年度取最早申報，不取 10-K/A）。"""
    by = {}
    for p in I._sub_paths(pathlib.Path(subs), CIK):
        d = json.loads(p.read_text(encoding="utf-8"))
        b = (d.get("filings") or {}).get("recent") if "filings" in d else d
        if not b:
            continue
        for i, form in enumerate(b.get("form") or []):
            rep = (b.get("reportDate") or [""] * (i + 1))[i] or ""
            x = (b.get("isXBRL") or [0] * (i + 1))[i]
            if form != "10-K" or not x or not re.match(r"^\d{4}-12-31$", rep) or int(rep[:4]) < FIRST_YEAR:
                continue
            r = dict(year=int(rep[:4]), acc=b["accessionNumber"][i], filed=b["filingDate"][i], report=rep)
            if r["year"] not in by or r["filed"] < by[r["year"]]["filed"]:
                by[r["year"]] = r
    return [by[y] for y in sorted(by)]


def _page_path(raw, acc, page):
    return pathlib.Path(raw) / acc / page


# ── 解析 ──
def _num(s):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or "")).replace("\xa0", " ").strip()
    m = re.search(r"(\()?\s*\$?\s*(-)?\s*([\d,]+(?:\.\d+)?)\s*(\))?", s)
    if not m or not re.search(r"\d", s):
        return None
    v = float(m.group(3).replace(",", ""))
    return -v if (m.group(1) and m.group(4)) or m.group(2) else v


def _text(s):
    t = html.unescape(re.sub(r"<[^>]+>", " ", s or "")).replace("\xa0", " ")
    return " ".join(t.split())


def _clean_label(t):
    t = re.sub(r"\[(member|abstract|line items)\]", "", t, flags=re.I)
    t = re.sub(r"[\*†‡]+|\(\s*\d\s*\)", "", t)
    return " ".join(t.split()).strip(" :")


def parse_page(body):
    """R 頁（HTML 或 2010 年以前的 XML）→ dict(title, unit, rows=[(label, value 或 None)]) 或 None（不是表格頁）。"""
    t = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
    if re.search(r"<InstanceReport", t):
        title = _text((re.search(r"<ReportName>(.*?)</ReportName>", t, re.S) or [None, ""])[1])
        unit = _text((re.search(r"<RoundingOption>(.*?)</RoundingOption>", t, re.S) or [None, ""])[1])
        rows = []
        for r in re.findall(r"<Row>(.*?)</Row>", t, re.S):
            lab = _text((re.search(r"<Label>(.*?)</Label>", r, re.S) or [None, ""])[1])
            cell = re.search(r"<Cell>(.*?)</Cell>", r, re.S)
            v = None
            if cell and re.search(r"<IsNumeric>\s*true", cell.group(1)):
                m = re.search(r"<NumericAmount>(.*?)</NumericAmount>", cell.group(1), re.S)
                try:
                    v = float(m.group(1)) if m else None
                except ValueError:
                    v = None
            rows.append((_clean_label(lab), v))
        return dict(title=title, unit=unit, rows=rows, fmt="xml")
    tab = re.search(r"<table[^>]*class=\"?report\"?[^>]*>(.*?)</table>", t, re.S | re.I)
    if not tab:
        return None
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", tab.group(1), re.S | re.I)
    if not trs:
        return None
    head = _text(" ".join(re.findall(r"<th[^>]*>(.*?)</th>", trs[0], re.S | re.I)[:1]))
    rows = []
    for tr in trs[1:]:
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)
        if not tds:
            continue
        lab = _clean_label(_text(tds[0]))
        rows.append((lab, _num(tds[1]) if len(tds) > 1 and _text(tds[1]) else None))
    return dict(title=head, unit=head, rows=rows, fmt="htm")


def is_bs(p):
    return bool(p) and bool(re.search(r"consolidated\s+balance\s+sheets?", p["title"], re.I)) and not re.search(r"parenthetical", p["title"], re.I)


def _cat(label, header):
    s = label.lower()
    for c, _, pat in CATS:
        if re.search(pat, s):
            return c
    if s == "other" and "investment" in (header or "").lower():
        return "otherinv"
    return "rest"


def extract(p):
    """解析好的資產負債表頁 → 各類別金額（美元）＋每一列的歸類。"""
    mult = _zh_unit(p["unit"]) or 1e6
    rows, header, section, sums = [], "", "", {c: 0.0 for c, _, _ in CATS}
    sums["rest"] = 0.0
    assets = se = tle = tl = None
    cash_sec = {}
    in_assets = True
    for lab, v in p["rows"]:
        if not lab:
            continue
        low = lab.lower()
        if v is None:
            header = lab
            if re.search(r"insurance and other|railroad|utilities and energy|finance and financial", low):
                section = lab
            continue
        if re.match(r"^total assets$", low):
            assets = v
            in_assets = False
            continue
        if not in_assets:
            if re.match(r"^total liabilities and (shareholders|stockholders).? equity", low):
                tle = v
            elif re.match(r"^total liabilities$", low):
                tl = v
            if re.search(r"berkshire( hathaway)? shareholders.? equity", low) and se is None:
                se = v
            elif re.match(r"^total shareholders.? equity", low) and se is None:
                se = v
            continue
        if re.match(r"^total\b", low):          # 小計列（例：Total investments）不重複算
            rows.append(dict(section=section, label=lab, value=v, cat="subtotal"))
            continue
        c = _cat(lab, header)
        if c == "cash":
            cash_sec[section or "（未分塊）"] = cash_sec.get(section or "（未分塊）", 0.0) + v
        rows.append(dict(section=section, label=lab, value=v, cat=c))
    if assets is None:
        return None
    # 單位：XML 檢視器的 NumericAmount 有時是原值（美元）→ 總資產已經 > 1e9 就不乘
    if assets > 1e9:
        mult = 1.0
    for r in rows:
        if r["cat"] != "subtotal":
            sums[r["cat"]] += r["value"]
    out = {c: v * mult for c, v in sums.items()}
    sc = lambda x: x * mult if x is not None else None   # noqa: E731
    out.update(assets=assets * mult, se=sc(se), tle=sc(tle), tl=sc(tl), cash_sec={k: v * mult for k, v in cash_sec.items()}, mult=mult, unit=p["unit"],
               rows=[dict(r, value=r["value"] * mult) for r in rows])
    return out


FACT_MAP = {   # 同名科目和 companyfacts（us-gaap 標準概念，gfd/sic.py 抓的）逐年比對：(我們的欄, 概念候選, 說明)
    "assets": (["Assets"], "總資產（同一個數字，應該完全相同）"),
    "cash": (["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"],
             "現金：R 頁是各大塊相加；companyfacts 有的年份用含受限制現金的概念，差幾個百分點是口徑"),
    "fixed": (["AvailableForSaleSecuritiesDebtSecurities", "MarketableSecuritiesFixedMaturities", "DebtSecuritiesAvailableForSaleExcludingAccruedInterest", "HeldToMaturitySecurities"],
              "固定到期證券"),
    "equity": (["EquitySecuritiesFvNi", "MarketableSecuritiesEquitySecurities", "AvailableForSaleSecuritiesEquitySecurities"], "權益證券"),
    "se": (["StockholdersEquity"], "歸屬波克夏股東權益"),
}


def year_row(y, ext, facts_assets=None, page=None, acc=None, facts=None):
    A = ext["assets"]
    ctb = ext["cash"] + ext["tbills"]
    parts = dict(cashtb=ctb, fixed=ext["fixed"], equity=ext["equity"], eqm=ext["eqm"])
    parts["rest"] = A - sum(parts.values())
    chk = None
    if facts_assets:
        chk = A / facts_assets - 1
    recon = dict(sum_le_assets=sum(v for k, v in parts.items() if k != "rest") <= A * (1 + 1e-9),
                 liab_plus_equity=ext.get("tle"), le_gap=(ext["tle"] / A - 1) if ext.get("tle") else None,
                 le_note=None if ext.get("tle") else "頁面上沒有「Total liabilities and shareholders' equity」列，無法對帳")
    fc = []
    for k, (cs, why) in FACT_MAP.items():
        ours = ext.get(k) if k != "assets" else A
        got = None
        for c in cs:
            v = ((facts or {}).get(c) or {}).get(y)
            if v is not None:
                got = (c, v)
                break
        fc.append(dict(item=k, ours=ours, concept=got[0] if got else None, facts=got[1] if got else None,
                       gap=(ours / got[1] - 1) if got and ours and got[1] else None, note=why if got else "companyfacts 沒有這個概念的這一年，無法對帳"))
    url = f"https://www.sec.gov/Archives/edgar/data/{CIK}/{acc.replace('-', '')}/{page}" if acc and page else None
    return dict(year=y, acc=acc, page=page, url=url, unit=ext.get("unit"), assets=A, se=ext["se"], cash=ext["cash"], tbills=ext["tbills"], mixed=ext["mixed"],
                otherinv=ext["otherinv"], cash_sec=ext.get("cash_sec") or {}, parts=parts, pct={k: v / A for k, v in parts.items()}, check=chk,
                check_bad=chk is not None and abs(chk) > CHECK_TOL, recon=recon, facts_cmp=fc, rows=ext["rows"])


def _facts(path=FACTS):
    """companyfacts（gfd/sic.py 縮減過的檔）→ {概念: {年: 值}}（年底、10-K、同一年取最早申報＝當年公布的數字）。"""
    try:
        d = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    res = {}
    for c, xs in (d.get("facts") or {}).items():
        out = {}
        for x in xs or []:
            e = str(x.get("end") or "")
            if e.endswith("-12-31") and str(x.get("form") or "").startswith("10-K") and x.get("val") is not None:
                y = int(e[:4])
                if y not in out or str(x.get("filed") or "") < out[y][0]:
                    out[y] = (str(x.get("filed") or ""), float(x["val"]))
        res[c] = {y: v for y, (_, v) in out.items()}
    return res


def _facts_assets(path=FACTS):
    return _facts(path).get("Assets") or {}


def load(raw=RAW, subs=SUBS, facts=FACTS):
    """只讀快取 → dict(years=[year_row], missing=[dict(year, why)], ...)；一份 R 頁都沒有 → years 為空。"""
    raw = pathlib.Path(raw)
    F = _facts(facts)
    fa = F.get("Assets") or {}
    years, missing = [], []
    for f in tenks(subs):
        got = None
        tried = []
        for pg in PAGES:
            pp = _page_path(raw, f["acc"].replace("-", ""), pg)
            if pp.exists():
                p = parse_page(pp.read_bytes())
                tried.append(pg)
                if is_bs(p):
                    ext = extract(p)
                    if ext:
                        got = year_row(f["year"], ext, fa.get(f["year"]), pg, f["acc"], facts=F)
                        break
            elif pp.with_name(pg + ".404").exists():
                tried.append(pg + "（404）")
        if got:
            years.append(got)
        else:
            missing.append(dict(year=f["year"], acc=f["acc"], why=("還沒抓（python3 -m gfd.brk_bs --refresh）" if not tried else f"試過 {'、'.join(tried)}，沒有找到資產負債表頁")))
    return dict(version=VERSION, years=years, missing=missing, parts=[dict(id=a, label=b) for a, b in PARTS], cat_zh=CAT_ZH, limits=LIMITS,
                source="SEC 10-K 的 R 頁（https://www.sec.gov/Archives/edgar/data/1067983/<受理號>/R2.htm 等），標題 CONSOLIDATED BALANCE SHEETS")


# ── 抓取 ──
def plan(raw=RAW, subs=SUBS, log=print):
    raw = pathlib.Path(raw)
    fs = tenks(subs)
    todo = []
    for f in fs:
        a = f["acc"].replace("-", "")
        done = any(_page_path(raw, a, pg).exists() and is_bs(parse_page(_page_path(raw, a, pg).read_bytes())) for pg in PAGES)
        left = [pg for pg in PAGES if not _page_path(raw, a, pg).exists() and not _page_path(raw, a, pg + ".404").exists()]
        if not done:
            todo.append((f, left))
    n = sum(len(x[1]) for x in todo)
    lo = len([1 for _, l in todo if l])
    log(f"[brk_bs] 有 XBRL 的 10-K {len(fs)} 份（{fs[0]['year'] if fs else '—'}～{fs[-1]['year'] if fs else '—'} 年度）；還要抓 {len(todo)} 份；"
        f"請求最少 {lo} 次（R2 就是資產負債表）、最多 {min(n, MAX_REQ)} 次（每份 ≤ {len(PAGES)} 次、總上限 {MAX_REQ}）；每 {GAP} 秒 1 次約 {min(n, MAX_REQ) * GAP / 60:.1f} 分鐘")
    return dict(filings=len(fs), todo=len(todo), min=lo, max=min(n, MAX_REQ))


def refresh(raw=RAW, subs=SUBS, fetcher=None, log=print, limit=MAX_REQ):
    raw = pathlib.Path(raw)
    if fetcher is None:
        if not I.contact():
            raise RuntimeError(f"沒有聯絡方式（環境變數 {I.CONTACT_ENV} 或 data/inst13f/contact.txt）：依規定停下，不抓")
        fetcher = I.Fetcher(gap=GAP, log=log)
    t0, n0, found, miss = time.monotonic(), fetcher.n, 0, []
    for f in tenks(subs):
        a = f["acc"].replace("-", "")
        hit = False
        for pg in PAGES:
            pp = _page_path(raw, a, pg)
            if pp.exists():
                if is_bs(parse_page(pp.read_bytes())):
                    hit = True
                    break
                continue
            if pp.with_name(pg + ".404").exists():
                continue
            if fetcher.n - n0 >= limit:
                log(f"[brk_bs] 到達請求上限 {limit} 次，停下")
                break
            b = fetcher.get(URL.format(cik=CIK, acc=a, page=pg))
            if b is None:
                I._atomic(pp.with_name(pg + ".404"), b"")
                continue
            I._atomic(pp, b)
            if is_bs(parse_page(b)):
                hit = True
                break
        found += hit
        if not hit:
            miss.append(f["year"])
        if fetcher.n - n0 >= limit:
            break
    st = dict(requests=fetcher.n - n0, seconds=round(time.monotonic() - t0, 1), found=found, missing=miss)
    I._atomic(raw / "fetch_status.json", I.scrub(json.dumps(dict(at=time.strftime("%Y-%m-%dT%H:%M:%S"), ok=True, **st), ensure_ascii=False)))
    log(f"[brk_bs] 完成：{st}")
    return st


# ── 「看到什麼」與早年現金 ──
def see_text(B):
    Y = [r for r in B["years"]]
    if len(Y) < 2:
        return "資產負債表不到 2 年，畫不出變化。" if Y else "還沒有資產負債表資料。"
    f, l = Y[0], Y[-1]
    hi = max(Y, key=lambda r: (r["pct"]["cashtb"], -r["year"]))
    t = (f"現金＋國庫券占總資產從 {f['year']} 年 {100 * f['pct']['cashtb']:.0f}% 到 {l['year']} 年 {100 * l['pct']['cashtb']:.0f}%"
         f"（最高 {hi['year']} 年 {100 * hi['pct']['cashtb']:.0f}%）；上市股票 {100 * f['pct']['equity']:.0f}% → {100 * l['pct']['equity']:.0f}%；"
         f"其餘（營運事業等）{100 * f['pct']['rest']:.0f}% → {100 * l['pct']['rest']:.0f}%。")
    return t


def early_cash(know_berkshire):
    """berkshire_profile.toml 的 [[cash]]（股東信／年報，十億美元）→ [dict(year, usd, basis_note, url, source_quality)]。"""
    out = []
    for c in (know_berkshire or {}).get("cash") or []:
        try:
            out.append(dict(year=int(c["year"]), usd=float(c["usd_bn"]) * 1e9, basis_note=c.get("basis_note"), url=c.get("url"), source_quality=c.get("source_quality")))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def cash_vs_profile(B, early):
    """年報現金（berkshire_profile.toml，十億美元、口徑各年不同）vs R 頁：同一年都有的逐年列出差異與口徑說明。
    R 頁取兩個數：「保險及其他」那一塊的現金（年報文字多半引這個）、全公司現金＋國庫券。"""
    by = {r["year"]: r for r in B["years"]}
    out = []
    for c in early:
        r = by.get(c["year"])
        if not r:
            continue
        ins = sum(v for k, v in (r.get("cash_sec") or {}).items() if "insurance" in k.lower())
        tot = r["cash"] + r["tbills"]
        near = min((("保險及其他那一塊的現金", ins), ("全公司現金＋國庫券", tot), ("全公司現金（不含國庫券）", r["cash"])),
                   key=lambda kv: abs(kv[1] - c["usd"]) if kv[1] else 9e99)
        out.append(dict(year=c["year"], profile=c["usd"], basis_note=c["basis_note"], url=c["url"], bs_ins=ins or None, bs_cash=r["cash"], bs_cashtb=tot,
                        nearest=near[0], gap=(near[1] / c["usd"] - 1) if near[1] else None,
                        note=f"年報口徑：{c['basis_note']}；R 頁最接近的是「{near[0]}」" + ("" if near[1] and abs(near[1] / c["usd"] - 1) <= 0.03 else "（差 > 3%：年報數字是四捨五入到億、或口徑不同，見口徑說明）")))
    return out


def report(log=print):
    B = load()
    for r in B["years"]:
        ck = "—" if r["check"] is None else f"{100 * r['check']:+.2f}%"
        log(f"== {r['year']}（{r['acc']} {r['page']}）總資產 {r['assets'] / 1e9:,.1f}B；核對 companyfacts {ck}" + ("（核對不符）" if r["check_bad"] else ""))
        for x in r["rows"]:
            log(f"   [{x['cat']:<8}] {x['section'][:28]:<28} {x['label'][:60]:<60} {x['value'] / 1e9:>10,.2f}B")
        log("   → " + "、".join(f"{lab} {100 * r['pct'][k]:.1f}%" for k, lab in PARTS))
    for m in B["missing"]:
        log(f"缺 {m['year']}：{m['why']}")
    return B


# ── 封閉自我測試 ──
def _fake_htm(title, unit_line, rows, cols=("Dec. 31, 2020", "Dec. 31, 2019")):
    th = f'<th class="tl" colspan="1" rowspan="1"><div style="width: 200px;"><strong>{title}<br> {unit_line}</strong></div></th>' + "".join(f'<th class="th"><div>{c}</div></th>' for c in cols)
    trs = []
    for lab, v in rows:
        if v is None:
            trs.append(f'<tr class="re"><td class="pl"><a class="a" href="javascript:void(0);">{lab}</a></td><td class="text">&#160;<span></span></td><td class="text">&#160;</td></tr>')
        else:
            s = f"$ {v:,.0f}" if v >= 0 else f"({-v:,.0f})"
            trs.append(f'<tr class="ro"><td class="pl"><a class="a" href="javascript:void(0);">{lab}</a></td><td class="nump">{s}<span></span></td><td class="nump">1<span></span></td></tr>')
    return (f'<html><body><table class="report" border="0" cellspacing="2" id="idm1"><tr>{th}</tr>{"".join(trs)}</table></body></html>').encode()


def _fake_xml(title, rows):
    rs = "".join(f"<Row><Label>{html.escape(l)}</Label><Cells>" + (f"<Cell><Id>1</Id><IsNumeric>true</IsNumeric><NumericAmount>{v}</NumericAmount></Cell>" if v is not None else "<Cell><Id>1</Id><IsNumeric>false</IsNumeric></Cell>")
                 + "</Cells></Row>" for l, v in rows)
    return f"<?xml version='1.0'?><InstanceReport><ReportName>{title}</ReportName><RoundingOption>In Millions</RoundingOption><Rows>{rs}</Rows></InstanceReport>".encode()


def selftest(check=None):
    import tempfile
    ok = [True]

    def chk(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg)
        ok[0] &= bool(cond)
    check = check or chk
    # 新格式（2019 起）：兩大塊同名列相加、國庫券、權益法、註腳記號、小計列不重複
    new = _fake_htm("Consolidated Balance Sheets - USD ($)", "$ in Millions", [
        ("Insurance and Other [Member]", None), ("Cash and cash equivalents*", 30000), ("Short-term investments in U.S. Treasury Bills", 100000),
        ("Investments in fixed maturity securities", 20000), ("Investments in equity securities", 300000), ("Equity method investments", 25000),
        ("Loans and finance receivables", 15000), ("Inventories", 20000), ("Railroad, Utilities and Energy [Member]", None),
        ("Cash and cash equivalents*", 5000), ("Property, plant and equipment", 150000), ("Goodwill", 80000), ("Total assets", 745000),
        ("Liabilities and Shareholders' Equity", None), ("Notes payable and other borrowings", 40000), ("Berkshire Hathaway shareholders' equity", 450000),
        ("Total shareholders' equity", 458000), ("Total liabilities and shareholders' equity", 745000)])
    p = parse_page(new)
    check(is_bs(p) and p["fmt"] == "htm" and _zh_unit(p["unit"]) == 1e6, f"R 頁 HTML：標題、單位（百萬） {p['title']!r}")
    e = extract(p)
    r = year_row(2020, e, facts_assets=745000e6, facts={"Assets": {2020: 745000e6}, "EquitySecuritiesFvNi": {2020: 290000e6}})
    fcm = {x["item"]: x for x in r["facts_cmp"]}
    check(r["recon"]["sum_le_assets"] and r["recon"]["le_gap"] == 0 and fcm["assets"]["gap"] == 0 and abs(fcm["equity"]["gap"] - (300 / 290 - 1)) < 1e-12
          and fcm["fixed"]["facts"] is None and "無法對帳" in fcm["fixed"]["note"] and abs(e["cash_sec"]["Insurance and Other"] - 30000e6) < 1,
          "對帳值：四類合計 ≤ 總資產、負債＋權益＝總資產、companyfacts 同名科目逐年差異（沒有的標無法對帳）、分塊現金")
    cv = cash_vs_profile(dict(years=[dict(r, year=2020)]), [dict(year=2020, usd=30e9, basis_note="保險及其他", url="u")])
    check(cv[0]["nearest"] == "保險及其他那一塊的現金" and cv[0]["gap"] == 0, f"年報現金 vs R 頁：找最接近的口徑 {cv}")
    check(abs(e["cash"] - 35000e6) < 1 and abs(e["tbills"] - 100000e6) < 1 and abs(e["eqm"] - 25000e6) < 1 and abs(e["equity"] - 300000e6) < 1
          and abs(e["assets"] - 745000e6) < 1 and abs(e["se"] - 450000e6) < 1, "兩大塊的現金相加（30,000＋5,000）、國庫券、權益法、股東權益取「Berkshire Hathaway shareholders' equity」")
    check(abs(r["pct"]["cashtb"] - 135000 / 745000) < 1e-12 and abs(sum(r["pct"].values()) - 1) < 1e-12 and abs(r["parts"]["rest"] - (745000 - 135000 - 20000 - 300000 - 25000) * 1e6) < 1
          and r["check"] == 0 and not r["check_bad"], "五類占總資產加總 100%；其餘＝總資產 − 四類；核對 companyfacts 相符")
    # 舊格式（2012 年左右）：三大塊、Investments 小標下的 Other、財務部門股債合計列、沒有國庫券列、Total investments 小計
    old = _fake_htm("CONSOLIDATED BALANCE SHEETS (USD $)", "In Millions", [
        ("Insurance and Other:", None), ("Cash and cash equivalents", 33513), ("Investments:", None), ("Fixed maturity securities", 31222),
        ("Equity securities", 76063), ("Other", 13111), ("Total investments", 120396), ("Investments in H.J. Heinz Holding Corporation", 12000),
        ("Receivables", 21000), ("Railroad, Utilities and Energy:", None), ("Cash and cash equivalents", 2570), ("Property, plant and equipment", 100000),
        ("Finance and Financial Products:", None), ("Cash and cash equivalents", 2000), ("Investments in equity and fixed maturity securities", 1500),
        ("Loans and finance receivables", 13000), ("Total assets", 427452), ("Total Berkshire shareholders' equity", 187647)])
    e2 = extract(parse_page(old))
    check(abs(e2["cash"] - (33513 + 2570 + 2000) * 1e6) < 1 and e2["tbills"] == 0 and abs(e2["fixed"] - 31222e6) < 1 and abs(e2["equity"] - 76063e6) < 1
          and abs(e2["otherinv"] - 13111e6) < 1 and abs(e2["mixed"] - 1500e6) < 1 and abs(e2["eqm"] - 12000e6) < 1 and abs(e2["se"] - 187647e6) < 1,
          "舊格式：三大塊現金相加、「Fixed maturity securities」「Equity securities」舊寫法、Investments 下的 Other＝其他投資、股債合計列另計、Heinz＝權益法、Total investments 小計不重複、「Total Berkshire shareholders' equity」")
    r2 = year_row(2012, e2, facts_assets=430000e6)
    check(r2["check_bad"] and abs(sum(r2["pct"].values()) - 1) < 1e-12 and r2["parts"]["rest"] > e2["otherinv"], "總資產和 companyfacts 差 > 0.5% → 核對不符；其他投資與股債合計列算進其餘")
    par = parse_page(_fake_htm("Consolidated Balance Sheets (Parenthetical)", "$ in Millions", [("Common stock par value", 1)]))
    check(not is_bs(par), "Parenthetical 頁不算資產負債表")
    xm = parse_page(_fake_xml("Consolidated Balance Sheets", [("Insurance and Other:", None), ("Cash and cash equivalents", 28223000000), ("Equity securities", 59034000000),
                                                              ("Total assets", 297119000000)]))
    e3 = extract(xm)
    check(xm["fmt"] == "xml" and is_bs(xm) and abs(e3["cash"] - 28223e6) < 1 and abs(e3["assets"] - 297119e6) < 1, "2010 年以前的 XML 檢視器：NumericAmount 是美元原值、不再乘單位")
    check(_num("(1,234)") == -1234 and _num("$ 44,333") == 44333 and _num("&#160;") is None, "數字：括號負數、$ 與千分位、空白")
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        subs = td / "subs" / "submissions"
        subs.mkdir(parents=True)
        recent = dict(form=["10-K", "10-Q", "10-K", "10-K", "10-K/A", "10-K"], accessionNumber=["0001-21-000001", "0001-21-000002", "0001-20-000003", "0001-10-000004", "0001-21-000005", "0001-09-000006"],
                      filingDate=["2021-03-01", "2020-11-01", "2020-02-24", "2010-03-01", "2021-05-01", "2009-03-02"],
                      reportDate=["2020-12-31", "2020-09-30", "2019-12-31", "2009-12-31", "2020-12-31", "2008-12-31"], isXBRL=[1, 1, 1, 1, 1, 0])
        (subs / "CIK0001067983.json").write_text(json.dumps(dict(cik="1067983", filings=dict(recent=recent))), encoding="utf-8")
        T = tenks(td / "subs")
        check([t["year"] for t in T] == [2009, 2019, 2020] and T[-1]["acc"] == "0001-21-000001", f"10-K 清單：只取有 XBRL 的 10-K（不取 10-Q、10-K/A、2008 年度）{[t['year'] for t in T]}")
        pages = {"000121000001/R2.htm": _fake_htm("Document and Entity Information", "", [("Entity Registrant Name", None)]),
                 "000121000001/R4.htm": new, "000120000003/R2.htm": new, "000110000004/R2.xml": _fake_xml("Consolidated Balance Sheets", [("Cash and cash equivalents", 28e9), ("Total assets", 297e9)])}
        calls = []

        class FakeF:
            n = 0

            def get(self, url):
                calls.append(url)
                FakeF.n += 1
                self.n = FakeF.n
                m = re.search(r"/data/1067983/(\d+)/(R\d\.(?:htm|xml))$", url)
                return pages.get(f"{m.group(1)}/{m.group(2)}") if m else None
        raw = td / "bs"
        P0 = plan(raw, td / "subs", log=lambda *a: None)
        check(P0["todo"] == 3 and P0["min"] == 3 and P0["max"] == 12, f"--plan：3 份、最少 3 次、最多 12 次 {P0}")
        st = refresh(raw, td / "subs", fetcher=FakeF(), log=lambda *a: None)
        check(all(u.startswith("https://www.sec.gov/Archives/edgar/data/1067983/") for u in calls) and len(calls) == 8 and st["found"] == 3,
              f"抓取：只連 SEC Archives；2009 試到 R2.xml（4 次）、2019 R2 就中（1 次）、2020 R2 不是、R3 404、R4 中（3 次）＝{len(calls)} 次")
        check((raw / "000121000001" / "R3.htm.404").exists() and (raw / "000121000001" / "R4.htm").exists(), "404 存標記、R 頁原樣存快取")
        n1 = len(calls)
        refresh(raw, td / "subs", fetcher=FakeF(), log=lambda *a: None)
        check(len(calls) == n1, f"已經找到的不重抓（第二次 {len(calls) - n1} 次）")
        B = load(raw, td / "subs", facts=td / "none.json")
        check([r["year"] for r in B["years"]] == [2009, 2019, 2020] and B["years"][-1]["page"] == "R4.htm" and not B["missing"], "load：逐年取到資產負債表頁")
        cap = refresh(td / "bs2", td / "subs", fetcher=FakeF(), log=lambda *a: None, limit=2)
        check(cap["requests"] == 2, f"總請求上限 {cap}")

        class Ref:
            n = 0

            def get(self, url):
                raise I.Refused("SEC 回 403")
        try:
            refresh(td / "bs3", td / "subs", fetcher=Ref(), log=lambda *a: None)
            check(False, "403 要停下")
        except I.Refused:
            check(True, "403／429 → Refused（整個停下）")
    check("現金＋國庫券占總資產從 2019 年" in see_text(dict(years=[year_row(2019, e), year_row(2020, e2)])), "看到什麼：規則句")
    ec = early_cash(dict(cash=[dict(year="2004", usd_bn=40.0, basis_note="x", url="u", source_quality="high"), dict(year="bad")]))
    check(ec == [dict(year=2004, usd=40e9, basis_note="x", url="u", source_quality="high")], "早年現金：股東信／年報（十億美元 → 美元），壞的列略過")
    if check is chk:
        print("selftest:", "OK" if ok[0] else "FAILED")
    return 0 if ok[0] else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="波克夏 10-K 資產負債表（R 頁）")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.report:
        report()
        return 0
    if a.refresh:
        try:
            refresh()
        except I.Refused as e:
            print(f"[brk_bs] 停下：{e}")
            I._atomic(RAW / "fetch_status.json", I.scrub(json.dumps(dict(at=time.strftime("%Y-%m-%dT%H:%M:%S"), ok=False, refused=str(e)), ensure_ascii=False)))
            return 4
        except RuntimeError as e:
            print(f"[brk_bs] 停下：{I.scrub(str(e))}")
            return 4
        leaks = I.leak_check(roots=[RAW])
        if leaks:
            print(f"[brk_bs] 錯誤：聯絡信箱出現在這些檔案：{leaks}")
            return 5
        print("[brk_bs] 下一步：python3 -m gfd.inst13f --profiles（重算機構檔案）")
        return 0
    plan()
    return 0


if __name__ == "__main__":
    sys.exit(main())
