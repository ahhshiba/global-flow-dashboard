"""數字稽核 H、I（2026-11-27）：每家機構的「五大市場」卡（five）與波克夏債券附註明細（brknote），由獨立程式從原始檔重算比對。

獨立性：不呼叫 gfd/inst_five.py、brk_bs.py、inst13f*.py、inst_alloc.py 的解析與計算函式；只 import 常數（市場清單、前 N 名的 N、門檻）。
  13F 的股票部位沿用本稽核 audit_13f 的獨立解析（R13["R"]["stock"]），「是不是基金」用 audit_13f 的獨立產業分類器（Sectors）；
  N-PORT 沿用 audit_nport 的獨立重算（每檔基金每季的多空名目）；波克夏資產負債表沿用 audit_alloc.audit_bs 的獨立 R 頁讀取；
  規則表 settings/etf_asset_class.toml 由本檔自己讀（tomllib）、自己套（照檔頭寫的規則另寫一次比對程式）。
  債券附註頁（data/raw/berkshire_bs/<受理號>/）用本檔自己的表格讀取器（逐列 <tr>／<td> 讀，不是網站的逐字切法）。

檢查清單（事前寫死；容許誤差見 gfd/audit_core.py）：
 five（類別 H）
  A1 每家每期（每年年底＋最新一季）：期別、報告日、受理號完全相等；分母＝13F 股票部位市值（usd0）；部位數、各類檔數完全相等；
     六類市值（usd0）、六類比例（frac）；六類加總＝100%（frac）；各規則命中市值（usd0，規則集合完全相等）；子類（個股／ETF／PRN／未細分）市值（usd0）；
     「基金未細分」比例（frac）；profiles.json 的 f13.series 每期 eq、六類比例、未細分（frac，存 6 位）、標籤與橫軸位置（完全相等）。
  A2 five_<key>.json 每期每市場：檔數、列出筆數（完全相等）；前 30 大（瘦身過的期是前 10 大）每一列的名稱、title、CUSIP、規則（完全相等）、
     市值（usd0）、占 13F 比重（frac，存 6 位）；股市的個股檔數與個股市值。
  A3 N-PORT（aqr、man、bridgewater）每季各市場多／空／淨（frac，存 6 位；cash 進來、usdx 併進 fx）、基金數（完全相等）、淨資產合計（usd0）；
     最新一季卡片的多空淨（frac）、多空金額（usd0）、日期、基金數。
  A4 波克夏資產負債表五類＋其餘：每年現金、國庫券、固定到期、上市股票、權益法、其餘（usd0）、各占總資產（frac）、加總 100%、現金＋國庫券＝cashtb；
     卡片上股市（上市＋權益法，分開列）、債市、現金（現金、國庫券分開列）、其餘；外匯與商品要寫明「資產負債表沒有這一類」、不放數字。
  A5 規則產生的句子（看到什麼、sub、denom）：句子裡的每個數字照印出來的位數對重算值（半個顯示單位）；起點與終點那一期、最高最低那一期、
     變化最大的那一段（點名的那一期值在半個顯示單位內就算對）；金額（$xx.xB）照印出來的位數。
  A6 沒有來源的市場：只有 13F 的非股市市場、或完全沒有來源，gap 要寫「沒有公開資料（Form PF 不公開）」；有其他來源時 gap 要是空的。
  A7 跨機構摘要 five_site：每條規則命中的 CUSIP 數（完全相等）與市值（usd0）、規則覆蓋率（frac）、覆核表筆數、基金未細分超過 2% 的機構年清單、
     focus 五家 2010 年以後的最高未細分（frac）。
  A8 etf_class_review.csv：每一列（CUSIP 前 8 碼）的名稱、title、類別、規則、用來判定的寫法、歷年最大市值（usd0）、最大在哪家哪年、出現在哪幾家、
     期數、寫法數、寫法衝突（完全相等）；排序依最大市值。
  A9 規則表本身：每條規則格式、class、scope、pattern 編譯得過、id 不重複；每條 example 用本檔的比對程式要命中「這一條」；CUSIP 覆寫格式；
     沒有命中任何 CUSIP 的規則只列出（通過，附註）。
  A10 分類合理性（待人工核對，不判不符）：用和規則表無關的獨立線索（名稱／title 含 BOND、TREASURY、GOLD、CURRENCY、BITCOIN…）
     找「線索說是 X、被判成 Y」的 CUSIP，逐一列出、依歷年最大市值排序；etf_class_review.csv 標「寫法衝突」的 CUSIP 也逐一列出（依市值）；
     （第二輪：規則表檔頭已改成和程式一致，原本「檔頭說明 vs 程式」的列表拿掉；另加 [fund_issuer] 的正反測例重跑與兩份可疑清單：
     被 [fund_issuer] 認成基金但 title／名稱像一般公司、名稱像 ETF 發行信託卻仍被當個股。）
 brknote（類別 I）
  B1 每年：附註頁檔名＝本檔自己從 FilingSummary.xml 找到的「Investments in fixed maturity securities」全文頁；受理號＝資產負債表那一年的受理號。
  B2 每年每類：列名、小標（group）完全相等；當年底一段 Fair Value 欄（money）；占附註合計（frac）；類數完全相等。
  B3 各類加總＝附註合計（money）；頁面的 sum_gap（num，9 位）。
  B4 附註合計 vs 資產負債表固定到期證券（audit_alloc 的獨立 R 頁讀取）：頁面 bs_fixed（money）、bs_gap（num，9 位）；
     兩者相差 ≤ 1% 通過，> 1% 而網站已寫原因記「已揭露的差異」，沒寫記不符（rel1）。
  B5 卡片上的債市 sub 句、bond_notes.see 句的數字；列名清單、解析不出的年份清單（完全相等）。
"""
import collections
import csv
import html
import io
import json
import math
import pathlib
import re
import tomllib

from . import inst_five as FV        # 只用常數（市場清單、前 N 名、門檻、沒有來源時的固定句）
from . import audit_core as K

CAT, CATN = "five", "brknote"
FUND = "ETF／基金"
CLASSES = [c for c, _ in FV.CLASSES]
ZH = dict(FV.CLASSES)
MKTS = list(FV.MARKETS)
PCT = r"−?\d+(?:\.\d+)?%"


# ───────────────────────── 小工具 ─────────────────────────
def pnum(s):
    """「44%」「0.09%」「−92%」→ (值（個百分點）, 小數位數)。"""
    s = s.strip()
    neg = s.startswith("−") or s.startswith("-")
    t = s.lstrip("−-").rstrip("%")
    nd = len(t.split(".")[1]) if "." in t else 0
    v = float(t)
    return (-v if neg else v), nd


def money_text(s):
    """「$337.4B」「$1.22 兆」「$22M」→ (美元, 半個顯示單位)。"""
    m = re.fullmatch(r"\$([\d,]+(?:\.(\d+))?)\s*(兆|B|M)", s.strip())
    if not m:
        return None, None
    mult = {"兆": 1e12, "B": 1e9, "M": 1e6}[m.group(3)]
    nd = len(m.group(2) or "")
    return float(m.group(1).replace(",", "")) * mult, 0.5 * 10 ** -nd * mult


def chk_money_text(book, cat, item, text, value, **kw):
    v, half = money_text(text or "")
    if v is None or value is None:
        book.failed(cat, item, text, value, note="句子裡的金額讀不出來", **kw)
        return
    ok = abs(v - value) <= half + 1e-6 * abs(value)
    (book.passed if ok else book.failed)(cat, item, text, round(value), tol="照印出來的位數（半個顯示單位）", **kw)


def chk_pct_text(book, cat, item, text, frac_value, **kw):
    """句子裡的百分比（例「44%」）vs 重算的比例（1＝100%）。"""
    if frac_value is None:
        book.failed(cat, item, text, None, note="重算值是空的", **kw)
        return
    v, nd = pnum(text)
    book.check(cat, item, v, 100 * frac_value, "num", nd=nd, **kw)


def _close_txt(text, val, unit_mult=100):
    v, nd = pnum(text)
    return abs(v - unit_mult * val) <= 0.5 * 10 ** -nd + 1e-9


# ───────────────────────── 規則表（自己讀、自己套） ─────────────────────────
def load_rules(path):
    d = tomllib.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    rules, bad = [], []
    for i, r in enumerate(d.get("rule") or []):
        e = []
        for k in ("id", "class", "pattern", "why", "example"):
            if not r.get(k):
                e.append(f"缺 {k}")
        if r.get("class") not in CLASSES:
            e.append(f"class {r.get('class')!r} 不認得")
        sc = r.get("scope", "fund")
        if sc not in ("fund", "any"):
            e.append(f"scope {sc!r} 不是 fund／any")
        try:
            rx = re.compile(r.get("pattern") or "")
        except re.error as x:
            rx, _ = None, e.append(f"pattern 編譯不過：{x}")
        rules.append(dict(i=i, id=r.get("id"), cls=r.get("class"), scope=sc, rx=rx, pattern=r.get("pattern"), example=r.get("example") or "", bad=e))
    cus = {}
    for c in d.get("cusip") or []:
        e = [] if (c.get("class") in CLASSES and re.fullmatch(r"[0-9A-Z]{8,9}", str(c.get("cusip") or "").upper()) and c.get("why")) else ["格式錯"]
        cus[str(c.get("cusip") or "").upper()[:8]] = dict(cls=c.get("class"), bad=e, why=c.get("why"))
    return rules, cus


def load_issuer(path):
    """規則表的 [fund_issuer]（2026-11-27 加）：ETF 發行信託名稱的正規式、正反測例。名稱那一段（| 之前）命中就認成基金。"""
    d = tomllib.loads(pathlib.Path(path).read_text(encoding="utf-8")).get("fund_issuer") or {}
    bad = []
    try:
        rx = re.compile(d["pattern"]) if d.get("pattern") else None
    except re.error as x:
        rx, _ = None, bad.append(f"pattern 編譯不過：{x}")
    return dict(rx=rx, pattern=d.get("pattern"), ex=list(d.get("examples") or []), not_=list(d.get("not_examples") or []), bad=bad)


def issuer_hit(I_, text):
    return bool(I_ and I_.get("rx") is not None and I_["rx"].search(text.split(" | ", 1)[0]))


def text_of(name, title):
    # 規則表檔頭：比對文字＝「發行人名稱 | titleOfClass」轉大寫、連續空白縮成一個
    return " ".join(f"{name or ''} | {title or ''}".upper().split())


def match(rules, text, fund):
    for r in rules:
        if r["rx"] is not None and (fund or r["scope"] == "any") and r["rx"].search(text):
            return r
    return None


class Classes:
    """每個 CUSIP（前 8 碼）判一次：所有機構年的所有寫法一起看（照 inst_five 的規格寫法另寫一次）。"""

    def __init__(self, rules, cus, stocks, S, issuer=None):
        self.rules, self.cus, self.S, self.issuer = rules, cus, S, issuer
        self.secfund = collections.defaultdict(bool)        # 產業分類認成基金
        self.issfund = collections.defaultdict(bool)        # [fund_issuer] 名稱命中
        self.maxv = {}
        self.var = collections.defaultdict(collections.Counter)
        self.fund = collections.defaultdict(bool)
        for st in stocks:
            for k, v in st.items():
                if k.endswith(":PRN"):
                    continue
                tx = text_of(v["name"], v.get("cls", ""))
                self.var[k][tx] += v["value"]
                self.maxv[k] = max(self.maxv.get(k, 0.0), v["value"])
                if not self.secfund[k] and S.sector(v, k) == FUND:
                    self.secfund[k] = True
                if not self.issfund[k] and issuer_hit(issuer, tx):
                    self.issfund[k] = True
                self.fund[k] = self.secfund[k] or self.issfund[k]
        self.memo = {}
        self.order = {r["id"]: r["i"] for r in rules}

    def decide(self, c8):
        if c8 in self.memo:
            return self.memo[c8]
        V = self.var.get(c8) or {}
        fund = self.fund.get(c8, False)
        hits = [(t, val, r) for t, val in V.items() for r in [match(self.rules, t, fund)] if r]
        top = max(V, key=lambda t: (V[t], t)) if V else ""
        by_v = next(iter(sorted(V, key=lambda t: -V[t])), "")
        if c8 in self.cus:
            D = dict(cls=self.cus[c8]["cls"], rule="cusip:" + c8, conflict=[], text=by_v)
        elif hits:
            t, _, r = min(hits, key=lambda h: (self.order[h[2]["id"]], -h[1], h[0]))
            D = dict(cls=r["cls"], rule=r["id"], text=t, conflict=sorted({h[2]["cls"] for h in hits} - {r["cls"]}))
            # 規則表檔頭的說明：取「出現時市值合計最大」的那種寫法的結果（只拿來列出差異，不拿來判不符）
            tv = [h for h in hits if h[0] == top]
            D["doc_cls"] = tv[0][2]["cls"] if tv else None
        elif fund:
            D = dict(cls="other", rule="unresolved", conflict=[], text=by_v)
        else:
            D = dict(cls="equity", rule="stock", conflict=[], text="")
        D["fund"], D["top"] = fund, top
        self.memo[c8] = D
        return D

    def classify(self, k):
        if k.endswith(":PRN"):
            return "bond", "prn"
        D = self.decide(k)
        return D["cls"], D["rule"]


def sub_of(rid):
    return {"prn": "prn", "stock": "stock", "unresolved": "unresolved"}.get(rid, "override" if rid.startswith("cusip:") else "etf")


def period_mine(st, C):
    eq = sum(v["value"] for v in st.values())
    val, n, subv, rulev = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    rows = collections.defaultdict(list)
    for k, v in st.items():
        c, rid = C.classify(k)
        s = sub_of(rid)
        val[c] += v["value"]
        n[c] += 1
        subv[(c, s)] += v["value"]
        rulev[rid] += v["value"]
        if s != "stock":
            rows[c].append((v["value"], k, v, rid))
    for c in rows:
        rows[c].sort(key=lambda t: (-t[0], t[1]))
    return dict(eq=eq, val=val, n=n, subv=subv, rulev=rulev, rows=rows, n_pos=len(st))


def plabel(year, report, latest):
    not_q4 = not str(report).endswith("-12-31")
    return (f"{year} 年底" if not not_q4 else f"{str(report)[:7]}" + ("（最新一季）" if latest else "")), not_q4


def xpos(report):
    s = str(report)
    return int(s[:4]) + (int(s[5:7]) - 12) / 12


# ───────────────────────── 句子 ─────────────────────────
def chk_see(book, cat, sent, what, pts, small=4, **kw):
    """inst_five 的「看到什麼」句：pts＝[(標籤, 比例)]（重算值，依時間排）。"""
    P = [(a, v) for a, v in pts if v is not None]
    item = "看到什麼：" + what
    if not P:
        (book.passed if sent == f"{what}：沒有資料。" else book.failed)(cat, item, sent, "沒有資料", **kw)
        return
    if len(P) == 1:
        m = re.fullmatch(rf"{re.escape(what)}：只有 1 期（(.+) ({PCT})），畫不出變化。", sent or "")
        ok = bool(m) and m.group(1) == P[0][0] and _close_txt(m.group(2), P[0][1])
        (book.passed if ok else book.failed)(cat, item, sent, f"只有 1 期 {P[0]}", **kw)
        return
    if all(v == 0 for _, v in P):
        exp = f"{what}：{P[0][0]}～{P[-1][0]} 每一期都是 0%（這個來源裡沒有這一類）。"
        (book.passed if sent == exp else book.failed)(cat, item, sent, exp, **kw)
        return
    if max(v for _, v in P) - min(v for _, v in P) < 0.0005:
        # 2026-11-27 規格變更：幾乎不變（最高−最低 < 0.05 個百分點）→「起點期～終點期 每一期都是 X%。」；X 照印出來的位數對每一期（最後一期）
        m = re.fullmatch(rf"{re.escape(what)}：(.+?)～(.+?) 每一期都是 ({PCT})。", sent or "")
        ok = bool(m) and m.group(1) == P[0][0] and m.group(2) == P[-1][0] and _close_txt(m.group(3), P[-1][1])
        (book.passed if ok else book.failed)(cat, item + "（幾乎不變）", sent, f"{P[0][0]}～{P[-1][0]} 最後一期 {100 * P[-1][1]:.4f}%（範圍 {100 * (max(v for _, v in P) - min(v for _, v in P)):.4f}pp）",
                                            tol="句子印出來的位數（半個顯示單位）", **kw)
        return
    m = re.fullmatch(rf"{re.escape(what)}：(?P<L0>.+?) (?P<p0>{PCT}) → (?P<L1>.+?) (?P<p1>{PCT})；最高 (?P<Lh>.+?) (?P<ph>{PCT})、最低 (?P<Ll>.+?) (?P<pl>{PCT})；"
                     rf"相鄰兩期變化最大的是 (?P<La>.+?) → (?P<Lb>.+?)（(?P<sg>[+−])(?P<d>\d+\.\d) 個百分點）。(?:只有 (?P<n>\d+) 期，樣本少。)?", sent or "")
    if not m:
        book.failed(cat, item + "（句型）", sent, "句型對不上（起點→終點；最高、最低；變化最大的一段）", **kw)
        return
    g = m.groupdict()
    mp = dict(P)
    labs = [a for a, _ in P]
    hi, lo = max(v for _, v in P), min(v for _, v in P)
    res = []
    res.append(("起點", g["L0"] == P[0][0] and _close_txt(g["p0"], P[0][1]), f"{P[0][0]} {100 * P[0][1]:.4f}%"))
    res.append(("終點", g["L1"] == P[-1][0] and _close_txt(g["p1"], P[-1][1]), f"{P[-1][0]} {100 * P[-1][1]:.4f}%"))
    res.append(("最高", g["Lh"] in mp and _close_txt(g["ph"], mp[g["Lh"]]) and _close_txt(g["ph"], hi), f"最大值 {100 * hi:.4f}%"))
    res.append(("最低", g["Ll"] in mp and _close_txt(g["pl"], mp[g["Ll"]]) and _close_txt(g["pl"], lo), f"最小值 {100 * lo:.4f}%"))
    jumps = [(P[i + 1][1] - P[i][1], P[i][0], P[i + 1][0]) for i in range(len(P) - 1)]
    jmax = max(abs(j[0]) for j in jumps)
    ja = g["La"] in labs and labs.index(g["La"]) + 1 < len(labs) and labs[labs.index(g["La"]) + 1] == g["Lb"]
    if ja:
        dj = mp[g["Lb"]] - mp[g["La"]]
        d = float(g["d"]) * (1 if g["sg"] == "+" else -1)
        ja = abs(d - 100 * dj) <= 0.05 + 1e-9 and abs(abs(d) - 100 * jmax) <= 0.05 + 1e-9
    res.append(("變化最大的一段", ja, f"最大的相鄰變化 {100 * jmax:.3f} 個百分點"))
    res.append(("樣本少的註記", (g["n"] is not None) == (len(P) < small) and (g["n"] is None or int(g["n"]) == len(P)), f"{len(P)} 期"))
    for nm, ok, calc in res:
        (book.passed if ok else book.failed)(cat, f"{item}｜{nm}", sent, calc, tol="句子印出來的位數（半個顯示單位）", **kw)


def chk_nport_see(book, sent, zh, ser, **kw):
    """ser＝[(季, 多, 空, 淨, 基金數)]（重算，依季排）。"""
    item = f"看到什麼：N-PORT {zh}"
    P = [s for s in ser if s[1] is not None]
    if not P:
        (book.passed if sent == f"N-PORT {zh}：沒有資料。" else book.failed)(CAT, item, sent, "沒有資料", **kw)
        return
    if len(P) == 1:
        q, lo, sh, nt, _ = P[0]
        m = re.fullmatch(rf"N-PORT {zh}：只有 1 季（(\d{{4}}Q\d)：多 ({PCT})、空 ({PCT})、淨 ({PCT})），畫不出變化。", sent or "")
        ok = bool(m) and m.group(1) == q and _close_txt(m.group(2), lo) and _close_txt(m.group(3), sh) and _close_txt(m.group(4), nt)
        (book.passed if ok else book.failed)(CAT, item, sent, f"{q} {lo} {sh} {nt}", **kw)
        return
    if max(max(abs(s[1]), abs(s[2])) for s in P) < 0.0005:
        exp = f"N-PORT {zh}：{P[0][0]}～{P[-1][0]} 每一季多空都是 0%。"
        (book.passed if sent == exp else book.failed)(CAT, item, sent, exp, **kw)
        return
    Q = r"\d{4}Q\d"
    m = re.fullmatch(rf"N-PORT {zh}名目（占淨資產）：(?P<q0>{Q})→(?P<q1>{Q}) 多方 (?P<a0>{PCT}) → (?P<b0>{PCT})、空方 (?P<a1>{PCT}) → (?P<b1>{PCT})、"
                     rf"淨 (?P<a2>{PCT}) → (?P<b2>{PCT})；淨部位最高 (?P<qh>{Q}) (?P<vh>{PCT})、最低 (?P<ql>{Q}) (?P<vl>{PCT})。"
                     rf"(?:每季納入的基金 (?P<f0>\d+)～(?P<f1>\d+) 檔，比例會跟著組成變。)?(?:只有 (?P<n>\d+) 季，樣本少。)?", sent or "")
    if not m:
        book.failed(CAT, item + "（句型）", sent, "句型對不上", **kw)
        return
    g = m.groupdict()
    a, b = P[0], P[-1]
    mp = {s[0]: s for s in P}
    hi, lo = max(s[3] for s in P), min(s[3] for s in P)
    nf = sorted({s[4] for s in ser})
    res = [("起訖季", g["q0"] == a[0] and g["q1"] == b[0], f"{a[0]}→{b[0]}")]
    for j, nm in ((1, "多方"), (2, "空方"), (3, "淨")):
        res.append((f"{nm}起點", _close_txt(g[f"a{j - 1}"], a[j]), f"{100 * a[j]:.4f}%"))
        res.append((f"{nm}終點", _close_txt(g[f"b{j - 1}"], b[j]), f"{100 * b[j]:.4f}%"))
    res.append(("淨部位最高", g["qh"] in mp and _close_txt(g["vh"], mp[g["qh"]][3]) and _close_txt(g["vh"], hi), f"{100 * hi:.4f}%"))
    res.append(("淨部位最低", g["ql"] in mp and _close_txt(g["vl"], mp[g["ql"]][3]) and _close_txt(g["vl"], lo), f"{100 * lo:.4f}%"))
    res.append(("基金數範圍", (g["f0"] is None and len(nf) == 1) or (g["f0"] is not None and [int(g["f0"]), int(g["f1"])] == [nf[0], nf[-1]]), f"{nf[0]}～{nf[-1]}"))
    res.append(("樣本少的註記", (g["n"] is not None) == (len(P) < 4), f"{len(P)} 季"))
    for nm, ok, calc in res:
        (book.passed if ok else book.failed)(CAT, f"{item}｜{nm}", sent, calc, tol="句子印出來的位數（半個顯示單位）", **kw)


# ───────────────────────── A：五大市場 ─────────────────────────
def nport_family(k, NPO):
    """audit_nport 的每檔基金每季重算 → {季: dict(nav, funds, m={市場: [多, 空]}, usdx)}（fx 含 usdx）。"""
    by = collections.defaultdict(list)
    for (kk, name, q), d in (NPO.get("funds") or {}).items():
        if kk == k and d["M"]["nav"]:
            by[q].append((name, d["M"]))
    out = {}
    for q, xs in by.items():
        nav = sum(M["nav"] for _, M in xs)
        m = {}
        for mk in MKTS:
            src = [mk, "usdx"] if mk == "fx" else [mk]
            m[mk] = [sum(M["mk"][s]["long"] for _, M in xs for s in src if s in M["mk"]), sum(M["mk"][s]["short"] for _, M in xs for s in src if s in M["mk"])]
        # 金額欄另算「各基金整數美元相加」：N-PORT 分頁的家級金額就是這樣定義的（audit_nport 已逐檔核對各基金的整數美元）
        mr = {mk: [sum(round(M["mk"][s]["long"]) for _, M in xs for s in ([mk, "usdx"] if mk == "fx" else [mk]) if s in M["mk"]),
                   sum(round(M["mk"][s]["short"]) for _, M in xs for s in ([mk, "usdx"] if mk == "fx" else [mk]) if s in M["mk"])] for mk in MKTS}
        out[q] = dict(nav=nav, nav_r=sum(round(M["nav"]) for _, M in xs), funds=sorted(n for n, _ in xs), m=m, m_r=mr,
                      usdx=[sum(M["mk"]["usdx"]["long"] for _, M in xs), sum(M["mk"]["usdx"]["short"] for _, M in xs)])
    return out


def audit(book, prof, files, review, R13, NPO, BSM, H, rules_path, nport_site, log=print):
    """prof＝profiles.json、files＝{key: five_<key>.json}、review＝etf_class_review.csv 的列（dict）。回傳 dict(C=分類器, review=待人工核對的 CUSIP)。"""
    n0 = len(book.rows)
    Ck = book.check
    R, S = R13["R"], R13["S"]
    rules, cus = load_rules(rules_path)
    issuer = load_issuer(rules_path)
    C = Classes(rules, cus, R["stock"].values(), S, issuer)
    audit_rules(book, rules, cus, C, review)
    audit_issuer(book, issuer, C)
    npsite = {i["key"]: i for i in (nport_site or {}).get("institutions") or []}
    focus = prof.get("focus") or []
    my_series = {}
    for x in prof.get("institutions") or []:
        k, lab = x["key"], x["label"]
        V = x.get("five")
        sub = f"{lab}｜五大市場"
        kw = dict(subject=sub, inst=k)
        if not V:
            book.unverifiable(CAT, "五大市場卡", None, "profiles.json 這家沒有 five", **kw)
            continue
        Fd = files.get(k)
        if Fd is None:
            book.failed(CAT, "標的明細檔 five_<機構>.json", None, f"five_{k}.json", note="讀不到", **kw)
        # A1／A2：13F 每一期
        F13 = (V.get("f13") or {}).get("series") or []
        Fp = {P["year"]: P for P in ((Fd or {}).get("f13") or {}).get("periods") or []}
        Hy = {P["year"]: P for P in (H.get(k) or {}).get("years") or []}
        mine = []
        Ck(CAT, "13F 期數（卡片＝明細檔＝持股明細檔）", len(F13), len(Hy), **kw)
        Ck(CAT, "13F 期數（明細檔）", len(Fp), len(Hy), **kw)
        for i, s in enumerate(F13):
            y = s["year"]
            pkw = dict(kw, period=y)
            if (k, y) not in R["years"]:
                book.unverifiable(CAT, "這一期的五大市場", s.get("report"), "獨立解析器沒有這一年", **pkw)
                mine.append(None)
                continue
            r = R["years"][(k, y)]["r"]
            src = f"13F-HR {r['acc']}"
            pkw["source"] = src
            M = period_mine(R["stock"][(k, y)], C)
            latest = i == len(F13) - 1
            labl, not_q4 = plabel(y, r["report"], latest)
            mine.append(dict(label=labl, M=M, report=r["report"], year=y))
            eq = M["eq"]
            Ck(CAT, "報告期間", s["report"], r["report"], **pkw)
            Ck(CAT, "標籤", s["label"], labl, **pkw)
            Ck(CAT, "不是年底（最新一季）", s["not_q4"], not_q4, **pkw)
            Ck(CAT, "最新一期", s["latest"], latest, **pkw)
            Ck(CAT, "橫軸位置", s["x"], xpos(r["report"]), "num", nd=9, **pkw)
            Ck(CAT, "分母：13F 股票部位市值", s["eq"], eq, "usd0", **pkw)
            for c in CLASSES:
                Ck(CAT, f"{ZH[c]}比例（卡片折線）", s["w"][c], M["val"][c] / eq if eq else None, "frac", nd=6, **pkw)
            Ck(CAT, "基金未細分比例（卡片折線）", s["unres"], M["subv"][("other", "unresolved")] / eq if eq else 0, "frac", nd=6, **pkw)
            P = Fp.get(y)
            if P is None:
                book.failed(CAT, "明細檔有這一期", None, y, **pkw)
                continue
            Ck(CAT, "明細檔：受理號", P["prov"].get("acc"), r["acc"], **pkw)
            Ck(CAT, "明細檔：報告期間", P["report"], r["report"], **pkw)
            rc = P["recon"]
            Ck(CAT, "明細檔：分母", rc["equity"], eq, "usd0", **pkw)
            Ck(CAT, "明細檔：分母＝持股明細檔 recon.equity", rc["equity"], (Hy.get(y) or {}).get("recon", {}).get("equity"), **pkw)
            Ck(CAT, "明細檔：六類市值加總", rc["sum_value"], sum(M["val"].values()), "usd0", **pkw)
            Ck(CAT, "明細檔：六類比例加總＝100%", rc["w_sum"], 1.0, "frac", **pkw)
            Ck(CAT, "明細檔：部位數", rc["n_pos"], M["n_pos"], **pkw)
            for c in CLASSES:
                Ck(CAT, f"明細檔：{ZH[c]}檔數（recon）", rc["n_by_class"].get(c), M["n"][c], **pkw)
            Ck(CAT, "明細檔：命中的規則（集合）", sorted(rc["rules"]), sorted(M["rulev"]), **pkw)
            for rid in sorted(set(rc["rules"]) | set(M["rulev"])):
                Ck(CAT, f"明細檔：規則 {rid} 命中市值", rc["rules"].get(rid), M["rulev"].get(rid), "usd0", **pkw)
            Ck(CAT, "明細檔：基金未細分比例", P["unres"], M["subv"][("other", "unresolved")] / eq if eq else None, "frac", **pkw)
            top = (Fd or {}).get("top") or FV.TOP
            for c in CLASSES:
                E = P["classes"][c]
                ckw = dict(pkw, subject=f"{sub}｜{ZH[c]}")
                Ck(CAT, "檔數", E["n"], M["n"][c], **ckw)
                Ck(CAT, "市值", E["value"], M["val"][c], "usd0", **ckw)
                Ck(CAT, "比例", E["w"], M["val"][c] / eq if eq else None, "frac", **ckw)
                xs = M["rows"].get(c, [])
                Ck(CAT, "可列出的檔數（不含個股）", E["n_listed"], len(xs), **ckw)
                subs = {s2: v for (cc, s2), v in M["subv"].items() if cc == c}
                Ck(CAT, "子類（集合）", sorted(E["subs"]), sorted(subs), **ckw)
                for s2 in sorted(set(E["subs"]) | set(subs)):
                    Ck(CAT, f"子類 {s2} 市值", E["subs"].get(s2), subs.get(s2), "usd0", **ckw)
                if c == "equity":
                    Ck(CAT, "個股檔數", E.get("n_stock"), M["n"][c] - len(xs), **ckw)
                    Ck(CAT, "個股市值", E.get("stock_value"), subs.get("stock", 0.0), "usd0", **ckw)
                want = min(len(xs), 10 if P.get("trimmed") else top)
                Ck(CAT, "明細列數", len(E["rows"]), want, **ckw, note="前 30 大（瘦身過的期是前 10 大）")
                for j, row in enumerate(E["rows"]):
                    o = xs[j] if j < len(xs) else None
                    rkw = dict(ckw, note=str(row[0]))
                    if o is None:
                        book.failed(CAT, f"第 {j + 1} 列", json.dumps(row, ensure_ascii=False), None, **rkw)
                        continue
                    val, kk, v, rid = o
                    Ck(CAT, f"第 {j + 1} 列：名稱", row[0], " ".join((v["name"] or "").split())[:70], **rkw)
                    Ck(CAT, f"第 {j + 1} 列：title", row[1], " ".join((v.get("cls") or "").split())[:40], **rkw)
                    Ck(CAT, f"第 {j + 1} 列：市值", row[2], val, "usd0", **rkw)
                    Ck(CAT, f"第 {j + 1} 列：占 13F", row[3], val / eq if eq else None, "frac", nd=6, **rkw)
                    Ck(CAT, f"第 {j + 1} 列：CUSIP", row[4], v.get("cusip") or kk, **rkw)
                    Ck(CAT, f"第 {j + 1} 列：判定規則", row[5], rid, **rkw)
        my_series[k] = mine
        last = mine[-1] if mine and mine[-1] else None
        mk = {m["id"]: m for m in V["markets"]}
        Ck(CAT, "市場列（順序）", [m["id"] for m in V["markets"]], MKTS, **kw)
        # A3：N-PORT
        fam = nport_family(k, NPO) if NPO else {}
        NPV = V.get("nport")
        nps = npsite.get(k) or {}
        if nps.get("family") and not NPV:
            book.failed(CAT, "N-PORT 來源", None, "N-PORT site.json 有這家的家級資料", **kw)
        npser = []
        if NPV:
            Ck(CAT, "N-PORT 最新一季（＝N-PORT 分頁的預設季）", NPV["latest_q"], nps.get("default_q") or (nps.get("family") or [{}])[-1].get("q"), **kw)
            Ck(CAT, "N-PORT 季數", len(NPV["series"]), len(nps.get("family") or []), **kw)
            for s in NPV["series"]:
                q = s["q"]
                qkw = dict(kw, period=q, source="N-PORT-P（audit_nport 逐檔重算）")
                f = fam.get(q)
                if f is None:
                    book.unverifiable(CAT, "N-PORT 這一季", s.get("nav"), "audit_nport 沒有這一季的逐檔重算", **qkw)
                    continue
                Ck(CAT, "N-PORT 基金數", s["n_funds"], len(f["funds"]), **qkw)
                Ck(CAT, "N-PORT 淨資產合計（各基金整數美元相加）", s["nav"], f["nav_r"], "usd0", **qkw)
                Ck(CAT, "N-PORT 橫軸位置", s["x"], int(q[:4]) + (3 * int(q[-1]) - 12) / 12, "num", nd=9, **qkw)
                for m_ in MKTS:
                    lo, sh = f["m"][m_]
                    for j, (nm, v) in enumerate((("多方", lo), ("空方", sh), ("淨", lo - sh))):
                        Ck(CAT, f"N-PORT {ZH[m_]}{nm}占淨資產" + ("（含美元指數期貨）" if m_ == "fx" else ""), s["m"][m_][j], v / f["nav"], "frac", nd=6, **qkw)
                npser.append((q, f))
            Lq = NPV["latest_q"]
            Ck(CAT, "N-PORT 最新一季的基金", sorted(NPV.get("funds") or []), (fam.get(Lq) or {}).get("funds"), **kw)
        # 卡片每個市場
        BSY = {b["year"]: b for b in ((x.get("bs") or {}).get("years") or [])}
        bsv = bs_mine(BSM, BSY) if k == "berkshire" else None
        for m_ in MKTS:
            E = mk.get(m_)
            mkw = dict(kw, subject=f"{sub}｜{ZH[m_]}")
            if E is None:
                book.failed(CAT, "市場列", None, m_, **mkw)
                continue
            srcs = {s["kind"]: s for s in E["sources"]}
            Ck(CAT, "來源（集合）", sorted(srcs), sorted((["13f"] if mine else []) + (["nport"] if NPV else []) + (["bs"] if bsv else [])), **mkw)
            if last and "13f" in srcs:
                s = srcs["13f"]
                M = last["M"]
                eq = M["eq"]
                lkw = dict(mkw, period=last["report"])
                Ck(CAT, "13F 最新值", s["value"], M["val"][m_] / eq if eq else None, "frac", **lkw)
                Ck(CAT, "13F 最新金額", s["usd"], M["val"][m_], "usd0", **lkw)
                Ck(CAT, "13F 最新檔數", s["n"], M["n"][m_], **lkw)
                Ck(CAT, "13F 日期", s["date"], last["report"], **lkw)
                dm = re.fullmatch(r"13F 股票部位市值 (\S+(?: 兆)?)（(\d{4}-\d{2}-\d{2})）", s.get("denom") or "")
                if dm:
                    chk_money_text(book, CAT, "13F 分母文字的金額", dm.group(1), eq, **lkw)
                    Ck(CAT, "13F 分母文字的日期", dm.group(2), last["report"], **lkw)
                else:
                    book.failed(CAT, "13F 分母文字", s.get("denom"), "13F 股票部位市值 $…（日期）", **lkw)
                Ck(CAT, "13F 整條是 0（flat0，網頁不畫圖）", s.get("flat0"), all(p["M"]["val"][m_] == 0 for p in mine if p), **lkw)
                chk_see(book, CAT, s["see"], f"13F 看穿 ETF 後的{ZH[m_]}比重",
                        [(p["label"], p["M"]["val"][m_] / p["M"]["eq"] if p["M"]["eq"] else None) for p in mine if p], **lkw)
                if m_ in ("equity", "bond"):
                    if m_ == "equity":
                        a, b = M["subv"][("equity", "stock")], M["val"]["equity"] - M["subv"][("equity", "stock")]
                        sm = re.fullmatch(rf"其中個股 ({PCT})、股票型 ETF ({PCT})", s.get("sub") or "")
                    else:
                        a, b = M["subv"][("bond", "prn")], M["subv"][("bond", "etf")]
                        sm = re.fullmatch(rf"其中 PRN（多為可轉債）({PCT})、債券 ETF ({PCT})", s.get("sub") or "")
                    if sm and eq:
                        chk_pct_text(book, CAT, "13F 拆項句：第一項", sm.group(1), a / eq, **lkw)
                        chk_pct_text(book, CAT, "13F 拆項句：第二項", sm.group(2), b / eq, **lkw)
                    else:
                        book.failed(CAT, "13F 拆項句（句型）", s.get("sub"), "其中…、…", **lkw)
            if NPV and "nport" in srcs and npser:
                s = srcs["nport"]
                q, f = next(((q, f) for q, f in npser if q == NPV["latest_q"]), npser[-1])
                lkw = dict(mkw, period=q, source="N-PORT-P（audit_nport 逐檔重算）")
                lo, sh = f["m"][m_]
                Ck(CAT, "N-PORT 最新多方", s["long"], lo / f["nav"], "frac", **lkw)
                Ck(CAT, "N-PORT 最新空方", s["short"], sh / f["nav"], "frac", **lkw)
                Ck(CAT, "N-PORT 最新淨", s["net"], (lo - sh) / f["nav"], "frac", **lkw)
                Ck(CAT, "N-PORT 最新多方金額（各基金整數美元相加）", s["long_usd"], f["m_r"][m_][0], "usd0", **lkw)
                Ck(CAT, "N-PORT 最新空方金額（各基金整數美元相加）", s["short_usd"], f["m_r"][m_][1], "usd0", **lkw)
                Ck(CAT, "N-PORT 日期", s["date"], q, **lkw)
                Ck(CAT, "N-PORT 標籤裡的基金數", s["label"], f"N-PORT 公開基金（{len(f['funds'])} 檔）", **lkw)
                dm = re.fullmatch(r"這 (\d+) 檔基金淨資產合計 (\S+(?: 兆)?)（(\d{4}Q\d)）", s.get("denom") or "")
                if dm:
                    Ck(CAT, "N-PORT 分母文字的基金數", int(dm.group(1)), len(f["funds"]), **lkw)
                    chk_money_text(book, CAT, "N-PORT 分母文字的金額", dm.group(2), f["nav"], **lkw)
                    Ck(CAT, "N-PORT 分母文字的季", dm.group(3), q, **lkw)
                else:
                    book.failed(CAT, "N-PORT 分母文字", s.get("denom"), "這 n 檔基金淨資產合計 $…（季）", **lkw)
                Ck(CAT, "N-PORT 多空整條是 0（flat0）", s.get("flat0"), all(not (ff["m"][m_][0] or ff["m"][m_][1]) for _, ff in npser), **lkw)
                chk_nport_see(book, s["see"], ZH[m_], [(qq, ff["m"][m_][0] / ff["nav"], ff["m"][m_][1] / ff["nav"], (ff["m"][m_][0] - ff["m"][m_][1]) / ff["nav"],
                                                         len(ff["funds"])) for qq, ff in npser], **lkw)
                if m_ == "fx":
                    ux = f["usdx"]
                    if ux[0] or ux[1]:
                        sm = re.fullmatch(r"含美元指數期貨 多 (\S+(?: 兆)?)／空 (\S+(?: 兆)?)", s.get("sub") or "")
                        if sm:
                            chk_money_text(book, CAT, "美元指數期貨多方（文字）", sm.group(1), ux[0], **lkw) if ux[0] >= 1e6 else None
                            chk_money_text(book, CAT, "美元指數期貨空方（文字）", sm.group(2), ux[1], **lkw) if ux[1] >= 1e6 else None
                        else:
                            book.failed(CAT, "美元指數期貨句", s.get("sub"), "含美元指數期貨 多 …／空 …", **lkw)
                    else:
                        Ck(CAT, "美元指數期貨句", s.get("sub"), "美元指數期貨（併進匯市）這一季是 0", **lkw)
            if bsv:
                audit_bs_source(book, m_, srcs.get("bs"), bsv, mkw)
            # A6：沒有來源
            real = [s for s in E["sources"] if s["kind"] != "13f" and not s.get("none")]
            if not E["sources"]:
                Ck(CAT, "沒有任何來源：寫明沒有公開資料", E.get("gap"), FV.NO_SOURCE, **mkw)
            elif m_ != "equity" and not real:
                (book.passed if (E.get("gap") or "").endswith(FV.NO_SOURCE) and "13F 只看得到 ETF" in (E.get("gap") or "") else book.failed)(
                    CAT, "只有 13F 的 ETF 部位：寫明沒有公開資料（Form PF 不公開）", E.get("gap"), "13F 只看得到 ETF…" + FV.NO_SOURCE, **mkw)
            else:
                Ck(CAT, "有其他來源：不寫「沒有公開資料」", E.get("gap"), None, **mkw)
        # 其他（13F 的 other）
        if last and V.get("other13"):
            o = V["other13"]
            M = last["M"]
            eq = M["eq"]
            okw = dict(kw, subject=f"{sub}｜其他", period=last["report"])
            Ck(CAT, "13F 其他：比例", o["value"], M["val"]["other"] / eq if eq else None, "frac", **okw)
            Ck(CAT, "13F 其他：金額", o["usd"], M["val"]["other"], "usd0", **okw)
            Ck(CAT, "13F 其他：基金未細分", o["unres"], M["subv"][("other", "unresolved")] / eq if eq else None, "frac", **okw)
            for rid, v in (o.get("parts") or {}).items():
                Ck(CAT, f"13F 其他：{rid}", v, M["rulev"].get(rid, 0) / eq if eq else None, "frac", **okw)
            chk_see(book, CAT, o["see"], "13F 的「基金未細分」比重", [(p["label"], p["M"]["subv"][("other", "unresolved")] / p["M"]["eq"] if p["M"]["eq"] else None)
                                                                  for p in mine if p], **okw)
        if bsv:
            audit_bs_rest(book, V, Fd, bsv, dict(kw, subject=f"{sub}｜波克夏資產負債表"))
        elif V.get("rest") or V.get("bs"):
            book.failed(CAT, "只有波克夏有資產負債表欄", "有", "沒有", **kw)
    audit_site(book, prof, review, C, R, my_series, focus)
    log(f"[audit five] 完成：{len(book.rows) - n0} 筆")
    return dict(C=C)


# ───────────────────────── A4：波克夏資產負債表 ─────────────────────────
def bs_mine(BSM, BSY):
    out = []
    for y in sorted(BSY):
        M = (BSM or {}).get(y)
        if not M:
            continue
        s = M["sums"]
        v = dict(cash=s.get("cash", 0.0), tbills=s.get("tbills", 0.0), fixed=s.get("fixed", 0.0), equity=s.get("equity", 0.0), eqm=s.get("eqm", 0.0))
        v["rest"] = M["assets"] - sum(v.values())
        out.append(dict(year=y, A=M["assets"], v=v, acc=BSY[y]["acc"], url=BSY[y].get("url")))
    return out


BS_SEE = dict(equity=(("equity", "eqm"), "資產負債表的上市股票＋權益法投資占總資產"), bond=(("fixed",), "資產負債表的固定到期證券（債券）占總資產"),
              cash=(("cash", "tbills"), "資產負債表的現金＋國庫券占總資產"))


def audit_bs_source(book, m_, s, bsv, kw):
    Ck = book.check
    b = bsv[-1]
    A = b["A"]
    lkw = dict(kw, period=b["year"], source=f"10-K {b['acc']} R 頁（audit_alloc 獨立讀取）")
    if s is None:
        book.failed(CAT, "資產負債表來源", None, "應該有（波克夏）", **lkw)
        return
    Ck(CAT, "資產負債表：日期", s.get("date"), f"{b['year']}-12-31", **lkw)
    if m_ in ("fx", "commodity"):
        ok = bool(s.get("none")) and all(s.get(f) is None for f in ("value", "usd", "parts"))
        (book.passed if ok else book.failed)(CAT, "資產負債表沒有這一類：寫明、不放數字", s.get("none") or s.get("value"), "寫明沒有這一類、沒有數字", **lkw)
        return
    keys, what = BS_SEE[m_]
    Ck(CAT, "資產負債表：比例", s["value"], sum(b["v"][k] for k in keys) / A, "frac", **lkw)
    Ck(CAT, "資產負債表：金額", s["usd"], sum(b["v"][k] for k in keys), "usd0", **lkw)
    Ck(CAT, "資產負債表：受理號", (s.get("prov") or {}).get("acc"), b["acc"], **lkw)
    dm = re.fullmatch(r"總資產 (\S+(?: 兆)?)（(\d{4}) 年底）", s.get("denom") or "")
    if dm:
        chk_money_text(book, CAT, "資產負債表分母文字的金額", dm.group(1), A, **lkw)
        Ck(CAT, "資產負債表分母文字的年", int(dm.group(2)), b["year"], **lkw)
    else:
        book.failed(CAT, "資產負債表分母文字", s.get("denom"), "總資產 $…（年 年底）", **lkw)
    if m_ in ("equity", "cash"):
        want = [("上市股票（權益證券）", "equity"), ("權益法投資", "eqm")] if m_ == "equity" else [("現金及約當現金", "cash"), ("短期美國國庫券", "tbills")]
        pr = s.get("parts") or []
        Ck(CAT, "資產負債表拆項：名稱", [p[0] for p in pr], [w for w, _ in want], **lkw)
        for p, (w, kk) in zip(pr, want):
            Ck(CAT, f"資產負債表拆項：{w} 比例", p[1], b["v"][kk] / A, "frac", **lkw)
            Ck(CAT, f"資產負債表拆項：{w} 金額", p[2], b["v"][kk], "usd0", **lkw)
    chk_see(book, CAT, s.get("see"), what, [(str(x["year"]), sum(x["v"][k] for k in keys) / x["A"]) for x in bsv], **lkw)


def audit_bs_rest(book, V, Fd, bsv, kw):
    Ck = book.check
    b = bsv[-1]
    r = V.get("rest") or {}
    lkw = dict(kw, period=b["year"])
    Ck(CAT, "其餘（營運事業）：比例", r.get("value"), b["v"]["rest"] / b["A"], "frac", **lkw)
    Ck(CAT, "其餘（營運事業）：金額", r.get("usd"), b["v"]["rest"], "usd0", **lkw)
    Ck(CAT, "五類＋其餘＝100%（卡片 sum_pct）", r.get("sum_pct"), 1.0, "frac", **lkw)
    chk_see(book, CAT, r.get("see"), "資產負債表的其餘（營運事業）占總資產", [(str(x["year"]), x["v"]["rest"] / x["A"]) for x in bsv], **lkw)
    ser = {s["year"]: s for s in (V.get("bs") or {}).get("series") or []}
    fy = {s["year"]: s for s in ((Fd or {}).get("bs") or {}).get("years") or []}
    Ck(CAT, "資產負債表年數（卡片）", len(ser), len(bsv), **kw)
    Ck(CAT, "資產負債表年數（明細檔）", len(fy), len(bsv), **kw)
    for x in bsv:
        y = x["year"]
        ykw = dict(kw, period=y, source=f"10-K {x['acc']}")
        s = ser.get(y)
        if s is None:
            book.failed(CAT, "卡片有這一年", None, y, **ykw)
        else:
            Ck(CAT, "卡片：總資產", s["assets"], x["A"], "money", **ykw)
            for kk, v in x["v"].items():
                Ck(CAT, f"卡片：{kk} 占總資產", s["pct"].get(kk), v / x["A"], "frac", nd=6, **ykw)
        f = fy.get(y)
        if f is None:
            book.failed(CAT, "明細檔有這一年", None, y, **ykw)
            continue
        Ck(CAT, "明細檔：總資產", f["assets"], x["A"], "money", **ykw)
        Ck(CAT, "明細檔：受理號", f["acc"], x["acc"], **ykw)
        for kk, v in x["v"].items():
            Ck(CAT, f"明細檔：{kk}", f.get(kk), v, "usd0", **ykw)
        rc = f.get("recon") or {}
        Ck(CAT, "明細檔：六項占總資產加總", rc.get("sum_pct"), sum(v / x["A"] for v in x["v"].values()), "frac", **ykw)
        Ck(CAT, "明細檔：現金＋國庫券", rc.get("cashtb"), x["v"]["cash"] + x["v"]["tbills"], "money", **ykw)
        Ck(CAT, "明細檔：現金＋國庫券對得上", rc.get("cashtb_ok"), True, **ykw)


# ───────────────────────── A9：規則表本身 ─────────────────────────
def audit_rules(book, rules, cus, C, review):
    sub = "settings/etf_asset_class.toml"
    ids = [r["id"] for r in rules]
    (book.passed if len(set(ids)) == len(ids) else book.failed)(CAT, "規則 id 不重複", len(ids), len(set(ids)), subject=sub)
    for r in rules:
        rs = f"{sub}｜規則 {r['id']}"
        (book.failed if r["bad"] else book.passed)(CAT, "規則格式（id、class、pattern、why、example、scope）", r["pattern"], "；".join(r["bad"]) or "格式正確", subject=rs)
        nm, _, tl = r["example"].partition(" | ")
        h = match(rules, text_of(nm, tl), True)
        (book.passed if h is not None and h["id"] == r["id"] else book.failed)(CAT, "測例命中這一條（重跑）", r["example"], h and h["id"], subject=rs)
        if r["scope"] == "any":
            h2 = match(rules, text_of(nm, tl), False)
            (book.passed if h2 is not None and h2["id"] == r["id"] else book.failed)(CAT, "scope=any：不是基金的列也命中（重跑）", r["example"], h2 and h2["id"], subject=rs)
    for c8, o in cus.items():
        (book.failed if o["bad"] else book.passed)(CAT, "CUSIP 覆寫格式", c8, o["cls"], subject=f"{sub}｜CUSIP {c8}", note=o.get("why") or "")
    n = collections.Counter(C.decide(k)["rule"] for k in C.var)
    for r in rules:
        book.passed(CAT, "這條規則命中的 CUSIP 數（只列出）", n.get(r["id"], 0), n.get(r["id"], 0), subject=f"{sub}｜規則 {r['id']}",
                    note="沒有命中任何 CUSIP" if not n.get(r["id"]) else "", tol="只列出、不設門檻")


# ───────────────────────── A9b：[fund_issuer] 本身 ─────────────────────────
TITLE_CO = re.compile(r"\|\s*(COM\b|COMMON|CL [A-Z]\b|CLASS [A-Z]\b|ADR|ADS\b|SPONSORED|SPON ADR|ORD\b|ORDINARY|SH BEN INT|UNIT LTD|REIT)")
NAME_CO = re.compile(r"\b(INC|CORP|CORPORATION|LTD|PLC|CO|COMPANY|HLDGS|HOLDINGS|GROUP|BANCORP|N ?V|S ?A|AG)\b")
ETF_ISSUER = re.compile(r"\bETF\b|\bETN\b|\bFUNDS?\b|\bFDS?\b|ISHARES|SPDR|PROSHARES|POWERSHARES|VANGUARD|WISDOMTREE|DIREXION|IPATH|STRATEGIC TR|EXCH(ANGE)?[- ]TRAD|"
                        r"\bETF TR|INDEX SHS|\bSER(IES)? TR|\bPORTFOLIOS?\b|\bSHARES TR|\bTR II\b")


def audit_issuer(book, I_, C):
    sub = "settings/etf_asset_class.toml｜[fund_issuer]"
    if not I_ or not I_.get("pattern"):
        book.unverifiable(CAT, "[fund_issuer]", None, "規則表沒有 [fund_issuer]", subject=sub)
        return
    (book.failed if I_["bad"] else book.passed)(CAT, "[fund_issuer] 格式（pattern 編譯得過、有正反測例）", I_["pattern"][:120], "；".join(I_["bad"]) or "格式正確", subject=sub)
    for e in I_["ex"]:
        nm, _, tl = e.partition(" | ")
        h = issuer_hit(I_, text_of(nm, tl))
        (book.passed if h else book.failed)(CAT, "正測例要認成基金（重跑）", e, h, subject=sub)
    for e in I_["not_"]:
        nm, _, tl = e.partition(" | ")
        h = issuer_hit(I_, text_of(nm, tl))
        (book.failed if h else book.passed)(CAT, "反測例不能認成基金（重跑）", e, h, subject=sub)
    only = [k for k in C.var if C.issfund[k] and not C.secfund[k]]
    book.passed(CAT, "只因為 [fund_issuer] 才認成基金的 CUSIP 數（只列出）", len(only), len(only), subject=sub, tol="只列出、不設門檻")
    out = []
    for k in only:
        txt = " ‖ ".join(C.var[k])
        why = []
        if TITLE_CO.search(txt):
            why.append("title 像一般公司股票（COM／CL A／ADR／ORD…）")
        if NAME_CO.search(" ‖ ".join(t.split(" | ")[0] for t in C.var[k])):
            why.append("名稱有公司型態字（INC／CORP／LTD…）")
        if why:
            out.append((C.maxv.get(k, 0), k, "；".join(why), C.decide(k)))
    out.sort(key=lambda x: (-x[0], x[1]))
    for mv, k, why, D in out:
        book.review(CAT, "[fund_issuer] 認成基金、但看起來像一般公司", f"{ZH[D['cls']]}（規則 {D['rule']}）", why, subject=f"{D['top']}（{k}）",
                    note=f"歷年最大市值 {usd_short(mv)}", source=sub, tol="獨立線索，只列出")
    out = []
    for k, V in C.var.items():
        D = C.decide(k)
        names = " ‖ ".join(t.split(" | ")[0] for t in V)
        if D["rule"] == "stock" and ETF_ISSUER.search(names) and not NAME_CO.search(names):
            out.append((C.maxv.get(k, 0), k, D))
    out.sort(key=lambda x: (-x[0], x[1]))
    for mv, k, D in out:
        book.review(CAT, "發行人像 ETF 信託、但仍被當個股", "股市（規則 stock）", "名稱像 ETF 發行信託（獨立線索）、產業分類與 [fund_issuer] 都沒認成基金", subject=f"{D['top']}（{k}）",
                    note=f"歷年最大市值 {usd_short(mv)}", source=sub, tol="獨立線索，只列出")


# ───────────────────────── A7／A8／A10：跨機構摘要、覆核表、分類合理性 ─────────────────────────
def usd_short(v):
    return f"${v / 1e9:,.2f}B" if v >= 1e9 else f"${v / 1e6:,.1f}M"


def audit_site(book, prof, review, C, R, my_series, focus):
    Ck = book.check
    S5 = prof.get("five_site") or {}
    sub = "五大市場｜跨機構摘要"
    meta, stats, maxall = {}, collections.Counter(), {}
    for (k, y), st in R["stock"].items():
        for kk, v in st.items():
            if kk.endswith(":PRN"):
                continue
            mx = maxall.setdefault(kk, [0.0, set()])
            mx[0] = max(mx[0], v["value"])
            mx[1].add(k)
            c, rid = C.classify(kk)
            if rid == "stock":
                continue
            m = meta.setdefault(kk, dict(maxv=0.0, at="", insts=set(), n=0, cusip=v.get("cusip") or kk))
            m["insts"].add(k)
            m["n"] += 1
            if v["value"] > m["maxv"]:
                m.update(maxv=v["value"], at=f"{k} {y}")
            stats[rid] += v["value"]
    rs = {r["id"]: r for r in S5.get("rule_stats") or []}
    rule_ids = [r["id"] for r in C.rules] + ["unresolved"]
    for rid in rule_ids:
        p = rs.get(rid) or {}
        Ck(CAT, f"規則 {rid}：命中的 CUSIP 數", p.get("n_cusip"), sum(1 for kk in meta if C.decide(kk)["rule"] == rid), subject=sub)
        Ck(CAT, f"規則 {rid}：命中市值（各機構年加總）", p.get("value"), stats.get(rid, 0.0), "usd0", subject=sub)
    p = rs.get("cusip") or {}
    Ck(CAT, "CUSIP 覆寫：命中的 CUSIP 數", p.get("n_cusip"), sum(1 for kk in meta if C.decide(kk)["rule"].startswith("cusip:")), subject=sub)
    Ck(CAT, "CUSIP 覆寫：命中市值", p.get("value"), sum(v for kk, v in stats.items() if kk.startswith("cusip:")), "usd0", subject=sub)
    fv = sum(stats.values())
    Ck(CAT, "基金市值合計", S5.get("fund_value"), fv, "usd0", subject=sub)
    Ck(CAT, "規則覆蓋率", S5.get("coverage"), (1 - stats.get("unresolved", 0) / fv) if fv else None, "frac", subject=sub)
    Ck(CAT, "覆核表筆數", S5.get("n_review"), len(meta), subject=sub)
    Ck(CAT, "覆核表 CSV 列數", len(review), len(meta), subject=sub, source="data/inst13f/etf_class_review.csv")
    # 基金未細分 ≥ 2%（focus、2010 年以後）
    over, fmax = [], {}
    by = {x["key"]: x for x in prof.get("institutions") or []}
    for k in focus:
        ser = [p for p in my_series.get(k) or [] if p and p["year"] >= FV.UNRES_FROM]
        for p in ser:
            u = p["M"]["subv"][("other", "unresolved")] / p["M"]["eq"] if p["M"]["eq"] else 0
            if u >= FV.UNRES_MAX:
                over.append((k, p["year"], u))
        if ser:
            us = [(round(p["M"]["subv"][("other", "unresolved")] / p["M"]["eq"], 6) if p["M"]["eq"] else 0, p) for p in ser]
            mv = max(u for u, _ in us)
            fmax[k] = (mv, [p["year"] for u, p in us if u == mv])
    Ck(CAT, "基金未細分 ≥ 2% 的機構年", [(r["key"], r["year"]) for r in S5.get("unres_over") or []], [(k, y) for k, y, _ in over], subject=sub)
    for r, (k, y, u) in zip(S5.get("unres_over") or [], over):
        Ck(CAT, "基金未細分 ≥ 2%：比例", r["unres"], u, "frac", subject=sub, inst=k, period=y)
    for k, (mv, ys) in fmax.items():
        pg = (S5.get("unres_focus_max") or {}).get(k) or {}
        Ck(CAT, "focus 2010 年以後最高的基金未細分", pg.get("unres"), mv, "frac", nd=6, subject=sub, inst=k)
        (book.passed if pg.get("year") in ys else book.failed)(CAT, "focus 2010 年以後最高的基金未細分在哪一年", pg.get("year"), ys, subject=sub, inst=k)
    # A8：覆核表逐列
    want = sorted(meta.items(), key=lambda kv: (-kv[1]["maxv"], kv[0]))
    src = "data/inst13f/etf_class_review.csv"
    for i, (kk, m) in enumerate(want):
        row = review[i] if i < len(review) else None
        D = C.decide(kk)
        nm, _, tl = D["top"].partition(" | ")
        mine = [m["cusip"], nm, tl, ZH[D["cls"]], D["cls"], D["rule"], D["text"] or "", m["at"], ",".join(sorted(m["insts"])), str(m["n"]), str(len(C.var[kk])),
                "、".join(ZH[c] for c in D["conflict"]), "是" if D["fund"] else "否（規則 scope=any）"]
        rkw = dict(subject=f"覆核表第 {i + 1} 列 {kk}", source=src)
        if row is None:
            book.failed(CAT, "覆核表一列", None, json.dumps(mine, ensure_ascii=False), **rkw)
            continue
        page = [row.get(c) for c in ("cusip", "name", "title", "cls_zh", "cls", "rule", "matched", "max_at", "insts", "n_periods", "n_variants", "conflict", "is_fund")]
        (book.passed if page == mine else book.failed)(CAT, "覆核表一列（CUSIP、名稱、title、類別、規則、判定寫法、最大在哪、哪幾家、期數、寫法數、寫法衝突、是否基金）",
                                                        json.dumps(page, ensure_ascii=False), json.dumps(mine, ensure_ascii=False), tol="完全相等", **rkw)
        Ck(CAT, "覆核表：歷年最大市值", float(row["max_usd"]) if row["max_usd"] not in ("", None) else None, m["maxv"], "usd0", **rkw)
    audit_sense(book, C, meta, maxall, review)


# 和規則表無關的獨立線索（自己寫、刻意寬鬆；命中只代表「值得人看一眼」，不判不符）。
# 列出的只有四種情況（判成股市卻有非股票的線索；名稱像基金卻被當個股；基金未細分卻有線索；判成商品／匯市／現金卻沒有任何非股票線索），
# 「判成債市但名稱縮寫看不出債券」不列（債券 ETF 的 title 縮寫太多種，列了只是雜訊）。
CUE = [("bond", re.compile(r"\bBOND|\bBDS?\b|BD ETF|TREASUR|\bTREAS\b|\bTRES\b|\bTRSRY\b|\bTIPS\b|\bMUNI|MUNICIPAL|FIXED INC|FXD INC|HIGH YIELD|HIGH YLD|\bHI YLD|INV GRD|"
                             r"INVESTMENT GRADE|\bMBS\b|MORTGAGE|\bLOAN|AGGREGATE|\bAGG\b|CONVERTIBLE|\bCONV\b|PREFERRED|\bPFD\b|\bCORP BD|CREDIT|\bCLO\b")),
       ("commodity", re.compile(r"\bGOLD\b|\bSILVER\b|PLATINUM|PALLADIUM|\bOIL\b|CRUDE|NATURAL GAS|NAT GAS|COMMODIT|\bCOPPER\b|AGRICULT|\bGRAIN|\bWHEAT\b|\bCORN\b")),
       ("fx", re.compile(r"CURRENCY|\bYEN\b|\bEURO\b|\bFRANC\b|\bDOLLAR\b|\bPOUND\b|\bYUAN\b|STERLING")),
       ("cash", re.compile(r"T-?BILL|TREASURY BILL|TREAS BILL|MONEY MARKET|MONEY MKT|0-3 ?MO|1-3 ?MO|3 MONTH|ULTRA ?SHORT|SHORT TREAS|SHRT TREAS|0-1 ?YR|FLOATING RATE|FLTG RT|FLT RT")),
       ("other", re.compile(r"BITCOIN|ETHER|CRYPTO|\bVIX\b|VOLATILITY|MANAGED FUTURES|RISK PARITY|MULTI.?ASSET|ALLOCATION")),
       ("equity", re.compile(r"MINERS|MINING|PRODUCERS|EXPLORATION|\bE&P\b|SERVICES|\bSVC|EQUIP|HEDGED|\bHDG\b|EQUITY|EQTY|STOCK|S&P|MSCI|RUSSELL|NASDAQ|DOW JONES|DIVIDEND|\bDIV\b|HOLDRS|"
                               r"REIT|RLTY|REALTY|\bMTG INVT|\bINC\b|\bCORP\b|\bCOM\b"))]
FUNDLIKE = re.compile(r"\bETF\b|\bETN\b|\bFUND\b|\bFD\b|\bFDS\b|ISHARES|SPDR|PROSHARES|INVESCO|POWERSHARES|VANGUARD|WISDOMTREE|DIREXION|IPATH|SCHWAB STRATEGIC|PIMCO ETF|"
                      r"STRATEGIC TR|ETF TR|EXCHANGE TRADED")


def audit_sense(book, C, meta, maxall, review):
    src = "data/inst13f/etf_class_review.csv"
    out = []
    for kk, V in C.var.items():
        D = C.decide(kk)
        txt = " ‖ ".join(V)
        cues = {c for c, rx in CUE if rx.search(txt)}
        cls = D["cls"]
        why = None
        if D["rule"] == "stock":
            nonq = cues - {"equity"}
            if nonq and FUNDLIKE.search(txt) and "equity" not in cues:
                why = f"名稱像基金、有{'／'.join(ZH[c] for c in sorted(nonq))}的線索，但被當成個股（產業分類不是基金、也沒有 scope=any 的規則命中）"
        elif D["rule"] == "unresolved":
            if cues - {"equity"}:
                why = f"判成「基金未細分」，但名稱有{'／'.join(ZH[c] for c in sorted(cues - {'equity'}))}的線索"
        elif cls == "equity" and (cues - {"equity"}) and "equity" not in cues:
            why = f"判成股市，但名稱有{'／'.join(ZH[c] for c in sorted(cues - {'equity'}))}的線索、沒有股票的線索"
        elif cls in ("commodity", "fx", "cash") and not (cues - {"equity"}):
            why = f"判成{ZH[cls]}，但名稱沒有任何非股票的線索" + (f"（只有股票的線索）" if cues else "")
        if why:
            out.append((maxall.get(kk, [0, set()])[0], kk, D, why, sorted(maxall.get(kk, [0, set()])[1])))
    out.sort(key=lambda t: (-t[0], t[1]))
    for mv, kk, D, why, insts in out:
        book.review(CAT, "分類合理性（獨立線索）", f"{ZH[D['cls']]}（規則 {D['rule']}）", why, subject=f"{D['top']}（{kk}）",
                    note=f"歷年最大市值 {usd_short(mv)}；出現在 {','.join(insts)}", source=src, tol="獨立線索，只列出")
    book.passed(CAT, "分類合理性：檢查的 CUSIP 數", len(C.var), f"列出 {len(out)} 個", subject="分類合理性", tol="只列出、不設門檻")
    cf = sorted(((float(r["max_usd"] or 0), r) for r in review if r.get("conflict")), key=lambda t: (-t[0], t[1]["cusip8"]))
    for mv, r in cf:
        book.review(CAT, "寫法衝突（同一 CUSIP 不同寫法判到不同類別）", f"{r['cls_zh']}（規則 {r['rule']}）", f"其他寫法判到：{r['conflict']}",
                    subject=f"{r['name']} | {r['title']}（{r['cusip8']}）", note=f"歷年最大市值 {usd_short(mv)}；出現在 {r['insts']}；寫法 {r['n_variants']} 種", source=src)
    # （2026-11-27 第二輪：規則表檔頭已改成和程式一致——所有寫法裡取規則表排最前面命中的那條——「檔頭說明 vs 程式」的列表不再適用，拿掉）


def read_review(path):
    """etf_class_review.csv → [dict]（欄名照 inst_five.REVIEW_COLS 的中文表頭對回英文鍵）。"""
    p = pathlib.Path(path)
    if not p.exists():
        return None
    rd = csv.reader(io.StringIO(p.read_text(encoding="utf-8-sig")))
    head = next(rd)
    zh2k = {z: k for k, z in FV.REVIEW_COLS}
    keys = [zh2k.get(h, h) for h in head]
    out = []
    for r in rd:
        d = dict(zip(keys, r))
        d["cusip8"] = d.get("cusip", "")[:8]
        out.append(d)
    return out


# ───────────────────────── B：波克夏債券附註 ─────────────────────────
NOTE_NAME = "investments in fixed maturity securities"


def fs_note_page(body):
    """FilingSummary.xml → 簡稱（ShortName）剛好是「Investments in fixed maturity securities」那一頁（附註全文）的檔名。"""
    t = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
    hits = []
    for rep in re.findall(r"<Report\b.*?</Report>", t, re.S):
        sn = re.search(r"<ShortName>(.*?)</ShortName>", rep, re.S)
        fn = re.search(r"<(?:HtmlFileName|XmlFileName)>(.*?)</", rep, re.S)
        if sn and fn and " ".join(html.unescape(sn.group(1)).split()).lower() == NOTE_NAME:
            hits.append(fn.group(1).strip())
    return hits


def _cell_text(s):
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).replace("\xa0", " ").split())


NUM = re.compile(r"\(\s*[\d,]+(?:\.\d+)?\s*\)|[\d,]*\d(?:\.\d+)?|—")


def read_note(body, year):
    """附註全文頁 → dict(rows=[(列名, 小標, Fair Value)], total, subtotals, ncols, why)。逐表、逐列（<tr>／<td>）讀。"""
    t = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
    if "<InstanceReport" in t or "&lt;table" in t.lower():
        t = html.unescape(t)
    pre = _cell_text(t[:t.lower().find("<table", t.lower().find("summarized")) if "summarized" in t.lower() else 0])
    for tb in re.findall(r"<table\b(?:(?!<table\b).)*?</table>", t, re.S | re.I):
        trs = [[_cell_text(c) for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", tr, re.S | re.I)] for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", tb, re.S | re.I)]
        head = next((r for r in trs if any(c.startswith("Amortized Cost") for c in r) and any(c.startswith("Fair Value") for c in r)), None)
        if head is None:
            continue
        cols = [c for c in head if c]
        fv = next(i for i, c in enumerate(cols) if c.startswith("Fair Value"))
        rows, sec, group, totals, stop, after_total = [], None, None, [], False, False
        for r in trs[trs.index(head) + 1:]:
            lab = r[0] if r else ""
            nums = NUM.findall(" ".join(r[1:]))
            m = re.fullmatch(r"December 31, (\d{4})", lab)
            if m and not nums:
                if sec == year:
                    break
                sec, group, after_total = int(m.group(1)), None, False
                continue
            if sec != year or stop:
                continue
            if not nums:
                if lab.endswith(":"):
                    group, after_total = lab[:-1].strip(), False
                continue
            if len(nums) != len(cols):
                return dict(rows=[], why=f"「{lab}」這一列 {len(nums)} 個數字，表頭 {len(cols)} 欄")
            v = [0.0 if x == "—" else (-1 if x.startswith("(") else 1) * float(re.sub(r"[^\d.]", "", x)) for x in nums]
            if not lab:
                totals.append(v[fv])
                after_total = True
                continue
            if after_total:          # 合計之後又有列、而且前面沒有新的小標 → 那是依部門再拆（2009、2010），不收
                stop = True
                continue
            rows.append((lab, group, v[fv]))
        if sec is None and not rows:
            continue
        if not rows or not totals:
            return dict(rows=[], why=f"表裡找不到 December 31, {year} 的類型列或合計列")
        mult = 1e6 if re.search(r"in\s+millions", pre, re.I) else None
        if mult is None:
            return dict(rows=[], why="表前沒有寫單位（in millions）")
        return dict(rows=[(a, b, c * mult) for a, b, c in rows], total=totals[-1] * mult, subtotals=[x * mult for x in totals[:-1]], ncols=len(cols), why=None)
    return dict(rows=[], why="頁面裡沒有 Amortized Cost／Fair Value 表頭的表")


def audit_notes(book, x, Fd, raw_bs, BSM, log=print):
    n0 = len(book.rows)
    Ck = book.check
    BN = ((Fd or {}).get("bs") or {}).get("bond_notes")
    sub0 = "波克夏債券附註"
    if not BN:
        book.unverifiable(CATN, "債券附註", None, "five_berkshire.json 沒有 bond_notes", subject=sub0, inst="berkshire")
        return
    bsy = {b["year"]: b for b in ((x.get("bs") or {}).get("years") or [])}
    mine_ok = []
    for Y in BN["years"]:
        y = Y["year"]
        kw = dict(subject=f"{sub0}｜{y}", period=y, inst="berkshire")
        a = Y["acc"].replace("-", "")
        Ck(CATN, "受理號＝資產負債表那一年的 10-K", Y["acc"], (bsy.get(y) or {}).get("acc"), **kw)
        fs = raw_bs / a / "FilingSummary.xml"
        if not fs.exists():
            book.unverifiable(CATN, "附註頁", Y.get("page"), "快取沒有 FilingSummary.xml", **kw)
            continue
        pages = fs_note_page(fs.read_bytes())
        Ck(CATN, "附註全文頁（FilingSummary 簡稱＝Investments in fixed maturity securities）", Y.get("page"), pages[0] if len(pages) == 1 else pages, **kw)
        pg = Y.get("page") or (pages[0] if pages else None)
        src = f"10-K {Y['acc']} {pg}"
        kw["source"] = src
        if not pg or not (raw_bs / a / pg).exists():
            book.unverifiable(CATN, "附註頁", pg, "快取沒有這一頁", **kw)
            continue
        N = read_note((raw_bs / a / pg).read_bytes(), y)
        if not N["rows"]:
            if Y.get("rows"):
                book.failed(CATN, "附註表解析", f"{len(Y['rows'])} 類", N["why"], note="網站解析得出、獨立讀取器解析不出", **kw)
            else:
                book.passed(CATN, "兩邊都解析不出", Y.get("why"), N["why"], **kw)
            continue
        if not Y.get("rows"):
            book.failed(CATN, "附註表解析", Y.get("why"), f"{len(N['rows'])} 類", note="獨立讀取器解析得出、網站沒有", **kw)
            continue
        mine_ok.append((y, N))
        T = N["total"]
        Ck(CATN, "類數", len(Y["rows"]), len(N["rows"]), **kw)
        for i, (lab, grp, v) in enumerate(N["rows"]):
            r = Y["rows"][i] if i < len(Y["rows"]) else None
            rkw = dict(kw, note=lab)
            if r is None:
                book.failed(CATN, f"第 {i + 1} 類", None, lab, **rkw)
                continue
            Ck(CATN, f"第 {i + 1} 類：列名（照原文）", r[0], lab, **rkw)
            Ck(CATN, f"第 {i + 1} 類：小標", r[1], grp, **rkw)
            Ck(CATN, f"第 {i + 1} 類：年底公允價值", r[2], v, "money", **rkw)
            Ck(CATN, f"第 {i + 1} 類：占附註合計", r[3], v / T if T else None, "frac", **rkw)
        Ck(CATN, "附註合計（表最後一列）", Y["total"], T, "money", **kw)
        sm = sum(v for _, _, v in N["rows"])
        Ck(CATN, "各類加總＝附註合計", sm, T, "money", **kw)
        Ck(CATN, "頁面的 sum_gap（各類加總÷合計−1）", Y.get("sum_gap"), sm / T - 1 if T else None, "num", nd=9, **kw)
        M = (BSM or {}).get(y)
        if not M:
            book.unverifiable(CATN, "附註合計 vs 資產負債表", Y.get("bs_fixed"), "audit_alloc 沒有這一年的資產負債表", **kw)
            continue
        bf = M["sums"].get("fixed", 0.0)
        Ck(CATN, "頁面寫的資產負債表固定到期證券", Y.get("bs_fixed"), bf, "money", **kw)
        Ck(CATN, "頁面的 bs_gap（附註合計÷資產負債表−1）", Y.get("bs_gap"), T / bf - 1 if bf else None, "num", nd=9, **kw)
        Ck(CATN, "附註合計 vs 資產負債表固定到期證券（差 > 1% 要寫原因）", T, bf, "rel1", disclosed=bool(Y.get("bs_note")), note=Y.get("bs_note") or "", **kw)
    # B5：列名清單、解析不出的年份、句子
    labs = []
    for _, N in mine_ok:
        for lab, _, _ in N["rows"]:
            if lab not in labs:
                labs.append(lab)
    kw = dict(subject=sub0, inst="berkshire")
    Ck(CATN, "歷年列名（照原文、依出現順序）", BN.get("labels"), labs, **kw)
    Ck(CATN, "解析不出的年份", [b["year"] for b in BN.get("bad") or []], [Y["year"] for Y in BN["years"] if not Y.get("rows")], **kw)
    if mine_ok:
        y, N = mine_ok[-1]
        T = N["total"]
        big = max(N["rows"], key=lambda r: r[2])
        pts = [(str(yy), sum(v for l2, _, v in NN["rows"] if l2 == big[0]) / NN["total"]) for yy, NN in mine_ok if any(l2 == big[0] for l2, _, _ in NN["rows"])]
        see = BN.get("see") or ""
        head = f"{y} 年底附註合計 "
        m = re.match(rf"{y} 年底附註合計 (\S+(?: 兆)?)：(.*?)。最大的一類「(.+?)」占附註合計", see)
        if not m:
            book.failed(CATN, "看到什麼（句型）", see, head + "…：各類 …。最大的一類「…」占附註合計…", **kw)
        else:
            chk_money_text(book, CATN, "看到什麼：附註合計金額", m.group(1), T, **dict(kw, period=y))
            items = m.group(2).split("、")
            Ck(CATN, "看到什麼：列出的類數", len(items), len(N["rows"]), **dict(kw, period=y))
            for it, (lab, _, v) in zip(items, N["rows"]):
                im = re.fullmatch(rf"(.+) ({PCT})", it)
                if im and im.group(1) == lab:
                    chk_pct_text(book, CATN, f"看到什麼：{lab} 占附註合計", im.group(2), v / T, **dict(kw, period=y))
                else:
                    book.failed(CATN, f"看到什麼：{lab}", it, lab, **dict(kw, period=y))
            Ck(CATN, "看到什麼：最大的一類", m.group(3), big[0], **dict(kw, period=y))
            chk_see(book, CATN, see[see.index("最大的一類"):], f"最大的一類「{big[0]}」占附註合計", pts, **dict(kw, period=y))
        # 卡片上的債市 sub 句
        brk = next((s for m_ in (x.get("five") or {}).get("markets") or [] if m_["id"] == "bond" for s in m_["sources"] if s["kind"] == "bs"), None)
        sb = (brk or {}).get("sub") or ""
        m = re.fullmatch(rf"附註依類型（{y} 年底，÷附註合計 (\S+(?: 兆)?)）：(.*)", sb)
        if not m:
            book.failed(CATN, "卡片債市拆項句（句型）", sb, f"附註依類型（{y} 年底，÷附註合計 $…）：…", **kw)
        else:
            chk_money_text(book, CATN, "卡片債市拆項句：附註合計", m.group(1), T, **dict(kw, period=y))
            items = m.group(2).split("、")
            Ck(CATN, "卡片債市拆項句：類數", len(items), len(N["rows"]), **dict(kw, period=y))
            for it, (lab, _, v) in zip(items, N["rows"]):
                im = re.fullmatch(rf"(.+) ({PCT})", it)
                if im and im.group(1) == lab:
                    chk_pct_text(book, CATN, f"卡片債市拆項句：{lab}", im.group(2), v / T, **dict(kw, period=y))
                else:
                    book.failed(CATN, f"卡片債市拆項句：{lab}", it, lab, **dict(kw, period=y))
    log(f"[audit brknote] 完成：{len(book.rows) - n0} 筆")
