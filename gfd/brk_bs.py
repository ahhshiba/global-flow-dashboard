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
PAGES = ("R2.htm", "R3.htm", "R4.htm", "R2.xml")          # R2.htm 存在（新版檢視器）時的順序
PAGES_XML = ("R2.htm", "R2.xml", "R3.xml", "R4.xml")      # R2.htm 404＝2010 年以前的 XML 檢視器（實檔：2009 年度 R2.xml 是 Entity Information，資產負債表在後面）
PER_FILING = 4                                            # 每份 10-K 每次抓取最多 4 次新請求


def page_seq(raw, acc):
    """依快取決定試的順序：R2.htm 404 → XML 序列；另把以前試過的頁（舊順序留下的）排在後面，讀快取時也會看。"""
    seq = PAGES_XML if _page_path(raw, acc, "R2.htm.404").exists() else PAGES
    extra = [pg for pg in PAGES + PAGES_XML if pg not in seq]
    return list(seq) + [pg for pg in dict.fromkeys(extra)]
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
    "2015 年度以前的國庫券沒有單獨一列（含在現金及約當現金裡），2016 年度起才分開列；2017 年以前另有「財務與金融產品」一塊，裡面有一列股債合計，算在「其餘」並另列金額。",
    "2008 年度以前沒有 XBRL：只畫股東信／年報的年底現金（口徑不一、出處另列），其他科目不硬湊。",
]


def _zh_unit(s):
    s = (s or "").lower()
    m = re.search(r"(?:\$|usd)[^,;]*?\bin\s+(billions?|millions?|thousands?)", s)   # 多幣別頁首（例 2019：€ in Millions, £ in Millions, $ in Millions, ¥ in Billions）取美元那一個
    if m:
        s = m.group(1)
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
        tds = re.findall(r"<td([^>]*)>(.*?)</td>", tr, re.S | re.I)
        if not tds:
            continue
        lab = _clean_label(_text(tds[0][1]))
        # 第一個數字欄＝該年底。2018 年起標籤和數字中間多一格註腳欄（class="th"），數字後面還有註腳欄（class="fn"）：只看 nump／num／text 格
        vals = [c for a, c in tds[1:] if re.search(r'class="?(nump|num|text|numn)\b', a)]
        rows.append((lab, _num(vals[0]) if vals and _text(vals[0]) else None))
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


SEG_RE = r"insurance and other|railroad|utilities and energy|finance and financial"


def extract(p):
    """解析好的資產負債表頁 → 各類別金額（美元）＋每一列的歸類。
    真檔結構（2010～2025 實檔）：最上面是合併數（只有部分科目、最後是全公司 Total assets 與負債、股東權益），
    接著每一大塊（Insurance and Other、Railroad, Utilities and Energy、2017 年以前還有 Finance and Financial Products）各自完整的資產列與自己的 Total assets。
    → 總資產＝合併段的 Total assets（全表最大的那個）；各科目＝各大塊同名列相加（合併段的列不重複算）；沒有分塊的表才用合併段。
    對帳：各大塊 Total assets 相加＝合併總資產（seg_gap）。"""
    mult = _zh_unit(p["unit"]) or 1e6
    blocks, order = {}, []
    section, header = "", ""
    for lab, v in p["rows"]:
        if not lab or re.match(r"^\[\d+\]$", lab):
            continue
        low = lab.lower()
        if v is None:
            if re.search(SEG_RE, low):
                section = lab
            header = lab
            continue
        B = blocks.get(section)
        if B is None:
            B = blocks[section] = dict(rows=[], total=None, cash=0.0)
            order.append(section)
        if re.match(r"^total assets$", low):
            if B["total"] is None:
                B["total"] = v
            continue
        if B["total"] is not None:          # 這一塊的資產段已結束（負債、權益）：合併段優先，沒有合併段才用最後一塊的
            if re.match(r"^total liabilities\b.*\b(shareholders|stockholders).? equity", low):
                B.setdefault("tle", v)
            elif re.match(r"^total liabilities$", low):
                B.setdefault("tl", v)
            elif re.search(r"berkshire( hathaway)? shareholders.? equity", low) or re.match(r"^total shareholders.? equity", low):
                B.setdefault("se", v)
            continue
        if re.match(r"^total\b", low):          # 小計列（例：Total investments）不重複算
            B["rows"].append(dict(section=section, label=lab, value=v, cat="subtotal"))
            continue
        c = _cat(lab, header)
        if c == "cash":
            B["cash"] += v
        B["rows"].append(dict(section=section, label=lab, value=v, cat=c))
    src = blocks.get("") if blocks.get("") and blocks[""]["total"] is not None else (blocks[order[-1]] if order else {})
    se, tle, tl = src.get("se"), src.get("tle"), src.get("tl")
    totals = [b["total"] for b in blocks.values() if b["total"] is not None]
    if not totals:
        return None
    segs = [k for k in order if k]
    cons = blocks.get("")
    assets = cons["total"] if cons and cons["total"] is not None else max(totals)
    if assets < max(totals):                 # 合併總資產一定是全表最大的
        assets = max(totals)
    has_cons = bool(cons and cons["total"] is not None)
    if has_cons and segs:                    # 實檔格式：合併段＋各大塊（各有 Total assets）→ 只加各大塊
        use = [blocks[k] for k in segs if blocks[k]["total"] is not None]
        seg_sum = sum(b["total"] for b in use)
    else:                                    # 沒有分塊、或只有最後一個 Total assets 的簡式表：全部的列都算
        use, seg_sum = [blocks[k] for k in order], None
    # 單位：XML 檢視器的 NumericAmount 有時是原值（美元）→ 總資產已經 > 1e9 就不乘
    if assets > 1e9:
        mult = 1.0
    sums = {c: 0.0 for c, _, _ in CATS}
    sums["rest"] = 0.0
    rows = [r for b in use for r in b["rows"]]
    for r in rows:
        if r["cat"] != "subtotal":
            sums[r["cat"]] += r["value"]
    out = {c: v * mult for c, v in sums.items()}
    sc = lambda x: x * mult if x is not None else None   # noqa: E731
    out.update(assets=assets * mult, se=sc(se), tle=sc(tle), tl=sc(tl), cash_sec={(k or "（合併）"): blocks[k]["cash"] * mult for k in (segs or [""])},
               seg_total=sc(seg_sum), seg_gap=(seg_sum / assets - 1) if seg_sum else None, n_segments=len(segs), mult=mult, unit=p["unit"],
               rows=[dict(r, value=r["value"] * mult) for r in rows])
    return out


FACT_MAP = {   # 同名科目和 companyfacts（us-gaap 標準概念，gfd/sic.py 抓的）逐年比對：(我們的欄, 概念候選, 說明)
    "assets": (["Assets"], "總資產（同一個數字，應該完全相同）"),
    "cash": (["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"],
             "現金：R 頁是各大塊相加；companyfacts 有的年份用含受限制現金的概念，差幾個百分點是口徑"),
    "fixed": (["AvailableForSaleSecuritiesDebtSecurities", "MarketableSecuritiesFixedMaturities", "DebtSecuritiesAvailableForSaleExcludingAccruedInterest", "HeldToMaturitySecurities"],
              "固定到期證券"),
    "equity": (["EquitySecuritiesFvNi", "MarketableSecuritiesEquitySecurities", "AvailableForSaleSecuritiesEquitySecurities"],
               "權益證券：R 頁是各大塊相加（含鐵路公用能源、財務部門的少量持股）；2017 年以前 companyfacts 用「可供出售」權益證券概念、範圍較窄，差 1%～4% 是口徑"),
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
    return dict(year=y, acc=acc, page=page, url=url, unit=ext.get("unit"), assets=A, seg_total=ext.get("seg_total"), seg_gap=ext.get("seg_gap"), n_segments=ext.get("n_segments"), se=ext["se"], cash=ext["cash"], tbills=ext["tbills"], mixed=ext["mixed"],
                otherinv=ext["otherinv"], cash_sec=ext.get("cash_sec") or {}, parts=parts, pct={k: v / A for k, v in parts.items()}, check=chk,
                check_bad=chk is not None and abs(chk) > CHECK_TOL, recon=recon, facts_cmp=fc, rows=ext["rows"])


def gate(r):
    """每年都要過的對帳；不過就回傳原因（那一年不顯示比例）。"""
    if r["check"] is None:
        return "companyfacts 沒有這一年的 Assets，無法核對總資產"
    if abs(r["check"]) > CHECK_TOL:
        return f"總資產 {r['assets'] / 1e9:,.1f}B 和 companyfacts {100 * r['check']:+.2f}%（容許 ±{100 * CHECK_TOL:.1f}%）"
    if not r["recon"]["sum_le_assets"]:
        return "四類科目合計大於總資產"
    if r.get("seg_gap") is not None and abs(r["seg_gap"]) > CHECK_TOL:
        return f"各大塊 Total assets 相加和合併總資產差 {100 * r['seg_gap']:+.2f}%"
    return None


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
    years, missing, failed = [], [], []
    for f in tenks(subs):
        got = None
        tried = []
        for pg in page_seq(raw, f["acc"].replace("-", "")):
            pp = _page_path(raw, f["acc"].replace("-", ""), pg)
            if pp.exists():
                p = parse_page(pp.read_bytes())
                tried.append(pg)
                if is_bs(p):
                    ext = extract(p)
                    if ext:
                        got = year_row(f["year"], ext, fa.get(f["year"]), pg, f["acc"], facts=F)
                        bad = gate(got)
                        if bad:
                            failed.append(dict(year=f["year"], acc=f["acc"], page=pg, why="解析失敗：" + bad, assets=got["assets"], check=got["check"]))
                            got = None
                            tried.append(pg + "（解析失敗）")
                        break
            elif pp.with_name(pg + ".404").exists():
                tried.append(pg + "（404）")
        if got:
            years.append(got)
        elif any(x["year"] == f["year"] for x in failed):
            missing.append(next(x for x in failed if x["year"] == f["year"]))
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
        done = any(_page_path(raw, a, pg).exists() and is_bs(parse_page(_page_path(raw, a, pg).read_bytes())) for pg in page_seq(raw, a))
        left = [pg for pg in page_seq(raw, a)[:4] if not _page_path(raw, a, pg).exists() and not _page_path(raw, a, pg + ".404").exists()][:PER_FILING]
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
        hit, n_f = False, fetcher.n
        for i in range(len(PAGES_XML) + len(PAGES)):
            seq = page_seq(raw, a)             # R2.htm 的結果決定之後試 .htm 還是 .xml
            if i >= len(seq) or (i >= 4 and not _page_path(raw, a, seq[i]).exists()):
                break                          # 第 5 頁以後只讀快取（以前舊順序抓過的），不再新抓
            pg = seq[i]
            if fetcher.n - n_f >= PER_FILING:
                break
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
    for L in recon_table(B, _early_from_know()):
        log(L)
    return B


def _early_from_know(path=ROOT / "data" / "casestudy" / "knowledge.json"):
    try:
        K = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return early_cash(((K.get("scale") or {}).get("berkshire")))


def recon_table(B, early):
    """--report 最後的逐年對帳表（也給 --md 用）。"""
    ec = {c["year"]: c for c in early}
    pc = {c["year"]: c for c in cash_vs_profile(B, early)}
    pct = lambda v: "—" if v is None else f"{100 * v:+.2f}%"   # noqa: E731
    L = ["", "逐年對帳表（R 頁 vs companyfacts／berkshire_profile.toml）：",
         "| 年 | 總資產 | 對 companyfacts | 各塊相加 vs 合併 | 負債＋權益 vs 總資產 | 現金 vs companyfacts | 權益證券 vs companyfacts | 現金＋國庫券 | 年報現金 | 差（最接近的口徑） |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for r in B["years"]:
        fc = {x["item"]: x for x in r["facts_cmp"]}
        c = pc.get(r["year"])
        L.append(f"| {r['year']} | {r['assets'] / 1e9:,.1f}B | {pct(r['check'])} | {pct(r.get('seg_gap'))} | {pct(r['recon']['le_gap'])} | "
                 f"{pct(fc['cash']['gap'])}（{fc['cash']['concept'] or '無'}） | {pct(fc['equity']['gap'])}（{fc['equity']['concept'] or '無'}） | "
                 f"{(r['cash'] + r['tbills']) / 1e9:,.1f}B | {ec[r['year']]['usd'] / 1e9:,.1f}B" if r["year"] in ec else
                 f"| {r['year']} | {r['assets'] / 1e9:,.1f}B | {pct(r['check'])} | {pct(r.get('seg_gap'))} | {pct(r['recon']['le_gap'])} | "
                 f"{pct(fc['cash']['gap'])}（{fc['cash']['concept'] or '無'}） | {pct(fc['equity']['gap'])}（{fc['equity']['concept'] or '無'}） | "
                 f"{(r['cash'] + r['tbills']) / 1e9:,.1f}B | —")
        L[-1] += (f" | {pct(c['gap'])}（{c['nearest']}）|" if c else " | 年報沒有這一年 |")
    for m in B["missing"]:
        L.append(f"| {m['year']} | {m.get('why')} |||||||||")
    return L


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
    # 真檔縮出來的結構（2011 年度 10-K R2.htm：最上面是合併段、再來三大塊各自的資產列與 Total assets；數字是原表）
    r11 = _fake_htm("Consolidated Balance Sheets (USD $)", "In Millions, unless otherwise specified", [
        ("ASSETS", None), ("Cash and cash equivalents", 37299), ("Investments in equity securities", 76991), ("Inventories", 8975), ("Goodwill", 53213),
        ("Total assets", 392647), ("LIABILITIES", None), ("Total liabilities", 223686), ("SHAREHOLDERS' EQUITY", None), ("Berkshire Hathaway shareholders' equity", 164850),
        ("Noncontrolling interests", 4111), ("Total shareholders' equity", 168961), ("Total liabilities and shareholders' equity", 392647),
        ("Insurance and Other", None), ("ASSETS", None), ("Cash and cash equivalents", 33513), ("Investments in fixed maturity securities", 31222),
        ("Investments in equity securities", 76063), ("Other investments", 13111), ("Receivables", 19012), ("Inventories", 8975), ("Property, plant and equipment", 18177),
        ("Goodwill", 32125), ("Other", 18121), ("Total assets", 250319), ("LIABILITIES", None), ("Total liabilities", 114887),
        ("Railroad, Utilities and Energy", None), ("ASSETS", None), ("Cash and cash equivalents", 2246), ("Property, plant and equipment", 82214), ("Goodwill", 20056),
        ("Other", 12861), ("Total assets", 117377), ("LIABILITIES", None), ("Total liabilities", 45596),
        ("Finance and Financial Products", None), ("ASSETS", None), ("Cash and cash equivalents", 1540), ("Investments in fixed maturity securities", 966),
        ("Other investments", 3810), ("Loans and finance receivables", 13934), ("Goodwill", 1032), ("Other", 3669), ("Total assets", 24951), ("LIABILITIES", None),
        ("Total liabilities", 25399)], cols=("Dec. 31, 2011", "Dec. 31, 2010"))
    e11 = extract(parse_page(r11))
    y11 = year_row(2011, e11, facts_assets=392647e6)
    check(abs(e11["assets"] - 392647e6) < 1 and abs(e11["cash"] - 37299e6) < 1 and abs(e11["equity"] - 76063e6) < 1 and abs(e11["fixed"] - 32188e6) < 1
          and abs(e11["otherinv"] - 16921e6) < 1 and e11["seg_gap"] == 0 and e11["n_segments"] == 3 and abs(e11["se"] - 164850e6) < 1 and y11["recon"]["le_gap"] == 0
          and gate(y11) is None and abs(sum(y11["pct"].values()) - 1) < 1e-12,
          "真檔結構 2011：總資產取合併段（不是最後一塊的 24,951）、科目只加三大塊（合併段不重複）、三塊 Total assets 相加＝合併、對帳過關")
    # 真檔結構（2019 年度起：標籤和數字中間多一格註腳欄 th、數字後面有註腳欄 fn；頁首多幣別「¥ in Billions」；股東權益用彎引號）
    def h19(rows):
        th = ('<th class="tl" colspan="2" rowspan="1"><div style="width: 200px;"><strong>Consolidated Balance Sheets<br> &#8364; in Millions, &#163; in Millions, $ in Millions, &#165; in Billions</strong></div></th>'
              '<th class="th" colspan="2"><div>Dec. 31, 2019 </div><div>USD ($)</div></th><th class="th" colspan="2"><div>Dec. 31, 2018 </div><div>USD ($)</div></th>')
        tr = []
        for lab, v, fn in rows:
            cell = '<td class="text">&#160;<span></span></td>' if v is None else f'<td class="nump">{"$ " if v > 1000 else ""}{v:,.0f}<span></span></td>'
            tr.append(f'<tr class="re"><td class="pl " valign="top"><a class="a" href="javascript:void(0);">{lab}</a></td><td class="th"><sup>{fn}</sup></td>{cell}'
                      f'<td class="fn"></td><td class="nump">1<span></span></td><td class="fn"><sup>[2]</sup></td></tr>')
        return f'<table class="report" border="0" cellspacing="2"><tr>{th}</tr>{"".join(tr)}</table>'.encode()
    r19 = h19([("<strong>ASSETS</strong>", None, ""), ("Investments in fixed maturity securities", 18685, ""), ("Investments in equity securities", 248027, ""),
               ("Total assets", 817729, ""), ("Total liabilities", 393177, ""), ("Berkshire Hathaway shareholders’ equity", 424791, ""),
               ("Total liabilities and shareholders' equity", 817729, ""), ("Insurance and Other [Member]", None, ""), ("<strong>ASSETS</strong>", None, ""),
               ("Cash and cash equivalents", 61151, "[3]"), ("Short-term investments in U.S. Treasury Bills", 63822, ""), ("Investments in fixed maturity securities", 18685, ""),
               ("Investments in equity securities", 248027, ""), ("Equity method investments", 17505, ""), ("Property, plant and equipment", 191000, ""), ("Total assets", 600190, ""),
               ("Railroad, Utilities and Energy [Member]", None, ""), ("<strong>ASSETS</strong>", None, ""), ("Cash and cash equivalents", 3024, "[3]"),
               ("Property, plant and equipment", 214515, ""), ("Total assets", 217539, ""), ("[1]", 67, "")])
    p19 = parse_page(r19)
    e19 = extract(p19)
    y19 = year_row(2019, e19, facts_assets=817729e6)
    check(is_bs(p19) and _zh_unit(p19["unit"]) == 1e6 and abs(e19["cash"] - 64175e6) < 1 and abs(e19["tbills"] - 63822e6) < 1 and abs(e19["assets"] - 817729e6) < 1
          and abs(e19["se"] - 424791e6) < 1 and e19["seg_gap"] == 0 and gate(y19) is None,
          "真檔結構 2019：跳過註腳欄取第一個數字、多幣別頁首取美元單位（不是 ¥ in Billions）、兩大塊現金相加、彎引號的股東權益、註腳列不算")
    y19b = year_row(2019, e19, facts_assets=817729e3)
    check(gate(y19b) and "companyfacts" in gate(y19b), "總資產對 companyfacts 超過 ±0.5% → 解析失敗（不顯示比例）")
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
        check(all(u.startswith("https://www.sec.gov/Archives/edgar/data/1067983/") for u in calls) and len(calls) == 6 and st["found"] == 3,
              f"抓取：只連 SEC Archives；2009 R2.htm 404 就改試 R2.xml（2 次）、2019 R2 就中（1 次）、2020 R2 不是、R3 404、R4 中（3 次）＝{len(calls)} 次")
        check((raw / "000121000001" / "R3.htm.404").exists() and (raw / "000121000001" / "R4.htm").exists(), "404 存標記、R 頁原樣存快取")
        n1 = len(calls)
        refresh(raw, td / "subs", fetcher=FakeF(), log=lambda *a: None)
        check(len(calls) == n1, f"已經找到的不重抓（第二次 {len(calls) - n1} 次）")
        fx = td / "facts.json"
        fx.write_text(json.dumps(dict(facts=dict(Assets=[dict(end=f"{y}-12-31", val=v, form="10-K", filed=f"{y + 1}-02-28") for y, v in ((2009, 297e9), (2019, 745000e6), (2020, 745000e6))]))), encoding="utf-8")
        B = load(raw, td / "subs", facts=fx)
        B0 = load(raw, td / "subs", facts=td / "none.json")
        check(not B0["years"] and all("解析失敗" in m["why"] for m in B0["missing"]), "沒有 companyfacts 可以核對總資產 → 每年都標解析失敗、不顯示比例")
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
    selftest_notes(check)              # 2026-11-27（規格 M 第二階段）：債券附註（假頁面）
    if check is chk:
        print("selftest:", "OK" if ok[0] else "FAILED")
    return 0 if ok[0] else 1


# ── 第二階段（2026-11-27，規格 M）：債券依發行人類別（10-K 附註「Investments in fixed maturity securities」）──
# 每份 10-K 先抓 FilingSummary.xml（列出這份申報所有 R 頁的名稱），再抓名稱像「固定到期證券附註（明細）」的 R 頁（每份 ≤ NOTE_PER_FILING 頁）。
# 只有 --refresh-notes 才連網（主對話執行；規則同 --refresh）；--plan-notes 只讀快取、列出要抓的網址。
FS_NAME = "FilingSummary.xml"
NOTE_RE = r"fixed maturit"                       # R 頁名稱（ShortName／LongName）含這個才抓
NOTE_PREFER = r"details|amortized cost|fair value|by type|issuer"
NOTE_PER_FILING = 2
NOTE_MAX_REQ = 60
FS_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/FilingSummary.xml"



def parse_fs(body):
    """FilingSummary.xml → [dict(file, short, long)]（新版 HtmlFileName、舊版 XmlFileName 都收）。"""
    t = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
    out = []
    for r in re.findall(r"<Report\b[^>]*>(.*?)</Report>", t, re.S | re.I):
        g = lambda tag: _text((re.search(rf"<{tag}>(.*?)</{tag}>", r, re.S | re.I) or [None, ""])[1])   # noqa: E731
        f = g("HtmlFileName") or g("XmlFileName")
        if f:
            out.append(dict(file=f, short=g("ShortName"), long=g("LongName")))
    return out


def note_block(fs):
    """附註全文頁（ShortName 剛好是「Investments in fixed maturity securities」：整段附註原文，含依類型的表）。2026-11-27 對真實快取確認 2009～2025 都有。"""
    return next((r["file"] for r in fs if re.fullmatch(r"\s*investments in fixed maturity securities\s*", r["short"], re.I)), None)


def note_pages(fs):
    """FilingSummary 的報表清單 → 要抓的附註頁：附註全文頁排第一（解析用），其次名稱含 details 等字的明細頁；最多 NOTE_PER_FILING 頁。"""
    hit = [r for r in fs if re.search(NOTE_RE, f"{r['short']} {r['long']}", re.I) and not re.search(r"policies|parenthetical", r["short"], re.I)]
    blk = note_block(fs)
    hit.sort(key=lambda r: (r["file"] != blk, not re.search(NOTE_PREFER, f"{r['short']} {r['long']}", re.I), r["file"]))
    return [r["file"] for r in hit[:NOTE_PER_FILING]]


def plan_notes(raw=RAW, subs=SUBS, log=print):
    """不連網：列出要抓的網址（還沒有 FilingSummary 的先列 FilingSummary；有了就列它指到的附註頁）。"""
    raw = pathlib.Path(raw)
    urls, have = [], 0
    for f in tenks(subs):
        a = f["acc"].replace("-", "")
        fp = _page_path(raw, a, FS_NAME)
        if not fp.exists():
            urls.append((f["year"], FS_URL.format(cik=CIK, acc=a), "FilingSummary（找附註頁的檔名）"))
            continue
        for pg in note_pages(parse_fs(fp.read_bytes())):
            if _page_path(raw, a, pg).exists():
                have += 1
            elif not _page_path(raw, a, pg + ".404").exists():
                urls.append((f["year"], URL.format(cik=CIK, acc=a, page=pg), "附註頁（固定到期證券明細）"))
    n_fs = sum(1 for u in urls if "FilingSummary" in u[2])
    log(f"[brk_bs] 債券附註：10-K {len(tenks(subs))} 份；還要抓 {len(urls)} 個網址（FilingSummary {n_fs} 個；有了 FilingSummary 之後每份再抓 ≤ {NOTE_PER_FILING} 頁附註，"
        f"最多約 {n_fs * NOTE_PER_FILING} 次）；已快取附註頁 {have} 頁；每 {GAP} 秒 1 次；總上限 {NOTE_MAX_REQ} 次")
    for y, u, why in urls:
        log(f"  {y} 年度  {u}  ← {why}")
    return dict(urls=[u for _, u, _ in urls], n_fs=n_fs, have=have)


def refresh_notes(raw=RAW, subs=SUBS, fetcher=None, log=print, limit=NOTE_MAX_REQ):
    """連 SEC（主對話手動執行）：FilingSummary → 附註頁；原始回應存 data/raw/berkshire_bs/<受理號>/，404 存標記。"""
    raw = pathlib.Path(raw)
    if fetcher is None:
        if not I.contact():
            raise RuntimeError(f"沒有聯絡方式（環境變數 {I.CONTACT_ENV} 或 data/inst13f/contact.txt）：依規定停下，不抓")
        fetcher = I.Fetcher(gap=GAP, log=log)
    n0, got = fetcher.n, 0
    for f in tenks(subs):
        a = f["acc"].replace("-", "")
        fp = _page_path(raw, a, FS_NAME)
        if not fp.exists() and not fp.with_name(FS_NAME + ".404").exists():
            if fetcher.n - n0 >= limit:
                break
            b = fetcher.get(FS_URL.format(cik=CIK, acc=a))
            I._atomic(fp if b is not None else fp.with_name(FS_NAME + ".404"), b if b is not None else b"")
        if not fp.exists():
            continue
        for pg in note_pages(parse_fs(fp.read_bytes())):
            pp = _page_path(raw, a, pg)
            if pp.exists() or pp.with_name(pg + ".404").exists():
                continue
            if fetcher.n - n0 >= limit:
                break
            b = fetcher.get(URL.format(cik=CIK, acc=a, page=pg))
            I._atomic(pp if b is not None else pp.with_name(pg + ".404"), b if b is not None else b"")
            got += b is not None
    st = dict(requests=fetcher.n - n0, note_pages=got)
    log(f"[brk_bs] 債券附註抓取完成：{st}")
    return st


# ── 附註全文頁 → 依類型的年底公允價值（2026-11-27 對真實快取寫的）──
# 真實版面（2009～2025 共 17 份）：附註全文是一段 HTML（2009、2010 年的 R*.xml 裡是跳脫過的 HTML），表頭「Amortized Cost／Unrealized Gains／Unrealized Losses／
# Fair Value」（2013 年度多一欄 Carrying Value）；先列當年底「December 31, YYYY」一段、再列前一年；每段是「列名＋各欄數字」，最後一列沒有列名＝合計。
# 2009、2010 合計後面還有「Insurance and other／Finance and financial products」依部門再拆一次（不是類型，不收）；2013 有「Available for sale:／Held to maturity:」小標。
# 列名照原文（歷年不同：2018 年度以前有 States, municipalities…、Mortgage-backed securities；2019～2023 Corporate bonds＋Other；2024 起 Corporate and other）。
_TOK = re.compile(r"\(\s*[\d,]+(?:\.\d+)?\s*\)|[\d,]*\d(?:\.\d+)?|—|[^\s$*]+")


def note_plain(body):
    t = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
    for _ in range(2):                      # XML 版的附註是跳脫過的 HTML：解兩次
        t = html.unescape(t)
    t = re.sub(r"<[^>]+>", " ", t).replace("\xa0", " ")
    return " ".join(t.split())


def parse_fixed_note(body, year):
    """附註全文頁 → dict(rows=[dict(label, group, fv)], total, cols, fv_col, unit, why)；解析不出 → dict(rows=[], why=原因)。"""
    s = note_plain(body)
    m = re.search(r"Amortized\s+Cost(?:\s+(?:Unrealized\s+Gains|Unrealized\s+Losses|\*|Fair\s+Value|Carrying\s+Value))+", s, re.I)
    if not m:
        return dict(rows=[], why="找不到「Amortized Cost … Fair Value」表頭")
    cols = re.findall(r"Amortized Cost|Unrealized Gains|Unrealized Losses|Fair Value|Carrying Value", m.group(0), re.I)
    if not any(c.lower() == "fair value" for c in cols):
        return dict(rows=[], why="表頭沒有 Fair Value 欄")
    fv = [c.lower() for c in cols].index("fair value")
    unit = 1e6 if re.search(r"in millions", s[:m.start()], re.I) else None
    if unit is None:
        return dict(rows=[], why="表前沒有寫單位（in millions），不硬猜")
    rest = s[m.end():]
    a = re.search(rf"December 31,\s*{year}\b", rest)
    if not a:
        return dict(rows=[], why=f"表裡找不到 December 31, {year} 一段")
    seg = rest[a.end():]
    b = re.search(r"December 31,\s*(19|20)\d\d\b|Insurance and other\b|Investments in fixed maturity securities are|Unrealized losses include|\* Includes", seg)
    seg = seg[:b.start()] if b else seg
    rows, words, nums, group = [], [], [], None
    for t in _TOK.findall(seg):
        if re.fullmatch(r"\(\s*[\d,.]+\s*\)|[\d,]*\d(?:\.\d+)?|—", t):
            nums.append(0.0 if t == "—" else (-1 if t.startswith("(") else 1) * float(re.sub(r"[^\d.]", "", t)))
            if len(nums) == len(cols):
                lab = " ".join(words).strip()
                if ":" in lab:
                    group, lab = (x.strip() for x in lab.rsplit(":", 1))
                rows.append(dict(label=lab, group=group, fv=nums[fv] * unit, vals=[x * unit for x in nums]))
                words, nums = [], []
        elif not nums:
            words.append(t)
        else:
            return dict(rows=[], why=f"列「{' '.join(words)}」的數字欄數和表頭（{len(cols)} 欄）對不上")
    items = [r for r in rows if r["label"]]
    tots = [r for r in rows if not r["label"]]
    if not items or not tots:
        return dict(rows=[], why="段落裡沒有類型列或合計列")
    total = tots[-1]["fv"]
    sm = sum(r["fv"] for r in items)
    return dict(rows=[dict(label=r["label"], group=r["group"], fv=r["fv"]) for r in items], total=total, sum=sm, sum_gap=(sm / total - 1) if total else None,
                subtotals=[r["fv"] for r in tots[:-1]], cols=cols, fv_col=cols[fv], unit="百萬美元", why=None)


def load_notes(raw=RAW, subs=SUBS, bs_years=None):
    """只讀快取 → 每份 10-K 當年底的「依類型」表＋對資產負債表 fixed 的對帳。bs_years＝load() 的 years（對帳用）。"""
    raw = pathlib.Path(raw)
    fixed = {b["year"]: b for b in (bs_years or [])}
    out = []
    for f in tenks(subs):
        a = f["acc"].replace("-", "")
        fp = _page_path(raw, a, FS_NAME)
        base = dict(year=f["year"], acc=f["acc"])
        if not fp.exists():
            out.append(dict(base, rows=[], why="還沒抓 FilingSummary.xml（python3 -m gfd.brk_bs --refresh-notes）"))
            continue
        pg = note_block(parse_fs(fp.read_bytes()))
        if not pg or not _page_path(raw, a, pg).exists():
            out.append(dict(base, page=pg, rows=[], why=f"附註全文頁 {pg or '（FilingSummary 裡沒有）'} 還沒抓"))
            continue
        r = parse_fixed_note(_page_path(raw, a, pg).read_bytes(), f["year"])
        r.update(base, page=pg, url=URL.format(cik=CIK, acc=a, page=pg))
        b = fixed.get(f["year"])
        if r["rows"] and b:
            bf = b["parts"]["fixed"]
            r["bs_fixed"] = bf
            r["bs_gap"] = (r["total"] / bf - 1) if bf else None
            r["bs_note"] = None
            if r["bs_gap"] is not None and abs(r["bs_gap"]) > 0.01:
                mixed = b.get("mixed") or 0
                r["bs_note"] = (f"資產負債表的固定到期證券只含保險及其他那一塊；財務部門的債券和股票合併成一列（{mixed / 1e9:,.1f}B，brk_bs 歸「其餘」），所以比附註合計少"
                                if mixed else "原因不明：資產負債表固定到期證券和附註合計對不上，沒有逐列核對")
            elif r["bs_gap"] is not None and abs(r["bs_gap"]) > 0.0005:
                r["bs_note"] = "差在 1% 以內：" + ("附註用公允價值、資產負債表用帳面價值（持有至到期的 Wrigley 票據）" if any(x["group"] for x in r["rows"]) else
                                                 "財務部門的債券在資產負債表上和股票合併成一列（brk_bs 歸「其餘」）" if (b.get("mixed") or 0) else "四捨五入或口徑")
        out.append(r)
    return out


def selftest_notes(check):
    fs = ("<FilingSummary><MyReports><Report instance='x'><HtmlFileName>R7.htm</HtmlFileName><ShortName>Investments in fixed maturity securities</ShortName>"
          "<LongName>2104 - Disclosure - Investments in fixed maturity securities</LongName></Report>"
          "<Report><HtmlFileName>R40.htm</HtmlFileName><ShortName>Investments in fixed maturity securities (Detail)</ShortName><LongName>4105 - Details</LongName></Report>"
          "<Report><HtmlFileName>R41.htm</HtmlFileName><ShortName>Investments in fixed maturity securities - Amortized cost and estimated fair value</ShortName><LongName>4106</LongName></Report>"
          "<Report><HtmlFileName>R3.htm</HtmlFileName><ShortName>Consolidated Balance Sheets</ShortName><LongName>1003 - Statement</LongName></Report>"
          "<Report><XmlFileName>R9.xml</XmlFileName><ShortName>Significant accounting policies - fixed maturity</ShortName><LongName>p</LongName></Report></MyReports></FilingSummary>")
    F = parse_fs(fs)
    check(len(F) == 5 and note_block(F) == "R7.htm" and note_pages(F) == ["R7.htm", "R40.htm"], f"FilingSummary：附註全文頁排第一（解析用），會計政策不抓 {note_pages(F)}")
    # 縮減過的真實版面（2025 年度 R14.htm 的寫法：HTML 表、「( 9 )」中間有空白、「—」＝0、合計列沒有列名、前一年一段在後面）
    td = lambda *c: "<tr>" + "".join(f"<td>{x}</td>" for x in c) + "</tr>"   # noqa: E731
    h25 = ("<table class=\"report\"><tr><th>Investments in fixed maturity securities</th></tr><tr><td class=\"text\"><div>Investments in fixed maturity securities are summarized by type "
           "below (in millions).</div><table>" + td("", "Amortized Cost", "Unrealized Gains", "Unrealized Losses", "Fair Value") + td("December 31, 2025")
           + td("U.S. Treasury, U.S. government corporations and agencies", "$", "3,835", "$", "14", "$", "—", "$", "3,849")
           + td("Foreign governments", "12,493", "58", "(", "9", ")", "12,542") + td("Corporate and other", "1,197", "232", "(", "4", ")", "1,425")
           + td("", "$", "17,525", "$", "304", "$", "(", "13", ")", "$", "17,816") + td("December 31, 2024") + td("Foreign governments", "9,443", "16", "(", "97", ")", "9,362")
           + td("", "$", "9,443", "$", "16", "$", "(", "97", ")", "$", "9,362") + "</table></td></tr></table>")
    r = parse_fixed_note(h25, 2025)
    check(r["rows"] and [x["label"] for x in r["rows"]] == ["U.S. Treasury, U.S. government corporations and agencies", "Foreign governments", "Corporate and other"]
          and abs(r["rows"][1]["fv"] - 12542e6) < 1 and abs(r["total"] - 17816e6) < 1 and abs(r["sum_gap"]) < 1e-12,
          f"附註全文（HTML）：列名照原文、取 Fair Value 欄、合計列對帳、不收前一年 {r.get('why')}")
    check(parse_fixed_note(h25, 2023)["why"].startswith("表裡找不到 December 31, 2023"), "找不到當年那一段：寫原因，不估計")
    # 2009 年度 R12.xml：跳脫過的 HTML、表頭有「*」、合計後面依部門再拆（不是類型）
    x09 = ("<InstanceReport><Row><Cell><NonNumbericText>" + __import__("html").escape(
        "<div>Investments in securities with fixed maturities as of December 31, 2009 and 2008 are summarized below (in millions).</div><table>"
        + td("", "Amortized Cost", "Unrealized Gains", "Unrealized Losses *", "Fair Value") + td("December 31, 2009")
        + td("Corporate bonds", "$ 13,094", "$ 2,080", "$ (502 )", "$ 14,672") + td("Mortgage-backed securities", "3,961", "310", "(26 )", "4,245")
        + td("", "$ 17,055", "$ 2,390", "$ (528 )", "$ 18,917") + td("Insurance and other", "$ 12,943", "$ 1,864", "$ (498 )", "$ 14,309")
        + td("Finance and financial products", "4,112", "526", "(30 )", "4,608") + td("", "$ 17,055", "$ 2,390", "$ (528 )", "$ 18,917") + "</table>")
        + "</NonNumbericText></Cell></Row></InstanceReport>")
    r = parse_fixed_note(x09, 2009)
    check(r["rows"] and len(r["rows"]) == 2 and abs(r["total"] - 18917e6) < 1 and abs(r["rows"][0]["fv"] - 14672e6) < 1,
          f"2009、2010 的 XML（跳脫 HTML）：表頭的 * 不算欄、依部門再拆的列不收 {r.get('why')}")
    # 2013 年度：多一欄 Carrying Value、Available for sale／Held to maturity 小標、小計列
    h13 = ("<div>summarized by type below (in millions).</div><table>" + td("", "Amortized Cost", "Unrealized Gains", "Unrealized Losses", "Fair Value", "Carrying Value")
           + td("December 31, 2013") + td("Available for sale:") + td("Foreign governments", "11,001", "182", "(110 )", "11,073", "11,073")
           + td("", "11,001", "182", "(110 )", "11,073", "11,073") + td("Held to maturity:") + td("Wm. Wrigley Jr. Company notes", "679", "17", "—", "696", "679")
           + td("", "$ 11,680", "$ 199", "$ (110 )", "$ 11,769", "$ 11,752") + td("December 31, 2012") + "</table>")
    r = parse_fixed_note(h13, 2013)
    check(r["rows"] and [(x["group"], x["fv"]) for x in r["rows"]] == [("Available for sale", 11073e6), ("Held to maturity", 696e6)] and abs(r["total"] - 11769e6) < 1
          and r["fv_col"].lower() == "fair value", f"2013：Carrying Value 欄不取、小標記成 group、合計取最後一列 {r.get('why')}")
    check(parse_fixed_note(h13.replace("(in millions)", ""), 2013)["why"].startswith("表前沒有寫單位"), "沒有單位：不硬猜")

def main(argv=None):
    ap = argparse.ArgumentParser(description="波克夏 10-K 資產負債表（R 頁）")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--plan-notes", action="store_true", help="第二階段：不連網，列出債券附註要抓的網址（FilingSummary.xml＋附註 R 頁）")
    ap.add_argument("--refresh-notes", action="store_true", help="第二階段：連 SEC 抓債券附註（主對話手動執行）")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.plan_notes:
        plan_notes()
        return 0
    if a.refresh_notes:
        try:
            refresh_notes()
        except I.Refused as e:
            print(f"[brk_bs] 停下：{e}")
            return 4
        except RuntimeError as e:
            print(f"[brk_bs] 停下：{I.scrub(str(e))}")
            return 4
        leaks = I.leak_check(roots=[RAW])
        if leaks:
            print(f"[brk_bs] 錯誤：聯絡信箱出現在這些檔案：{leaks}")
            return 5
        return 0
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
    from gfd import brk_bs as _self      # 交給模組本尊執行，避免 __main__ 與 gfd.brk_bs 兩份全域狀態（見 inst13f.py 檔尾說明）
    sys.exit(_self.main())
