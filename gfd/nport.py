"""註冊基金完整持股（SEC N-PORT）：看得到債券、外匯遠期、期貨、交換與空單（2026-11-23）。

這是什麼、不是什麼（網頁上常駐，見 LIMITS）：
  美國的「註冊基金」（共同基金、ETF）每季要在 N-PORT 公開**完整**持股，包括債券、外匯遠期、期貨、交換、選擇權與空單（負部位）。
  這是看到這些機構在四大市場實際部位的唯一公開管道，但**只是那幾檔公開基金**，不是整家機構（私募對沖基金不申報 N-PORT）。
  名目本金不是風險（2 年期公債期貨和 30 年期的名目一樣、風險差很多）；季末快照，季末後 60 天才公開。

基金清單（FUNDS，事前寫死，2026-11-23 用一般網頁搜尋找到；沒有連 sec.gov）：
  每檔附申報主體（trust）的 CIK、series id（查得到才填）、代號、角色（顧問／子顧問）與依據。series id 不確定的，--refresh 時
  用三種方法之一解析，而且**一律用抓到的 N-PORT 表頭 seriesName 核對**，名稱對不上就不收：
    1. 寫死的 series id；2. SEC 公開的代號表 company_tickers_mf.json（代號 → series）；3. 掃該 trust 最近一季與 2019 年底的 N-PORT，
    依基金名稱比對（只掃 2 季：期間中途成立又清算的基金會漏掉，網頁標「查不到」）。
  10 家裡只有 AQR、Bridgewater（子顧問）、Man Group（自己的 ETF＋American Beacon 的子顧問）找得到；Two Sigma 與 D. E. Shaw
  只是 Blackstone 多經理人基金的部分子顧問（持股和其他子顧問混在同一份 N-PORT，分不開）——不收、網頁寫明；其他 5 家查不到。

抓取（只有 --refresh 才連網；連線規則同 gfd/inst13f.py：只連 www.sec.gov 與 data.sec.gov、User-Agent＝inst13f.user_agent()、
聯絡方式只從環境變數 GFD_SEC_CONTACT 或 data/inst13f/contact.txt 讀，沒有就停下；請求間隔 GAP 秒；403／429 整個停下）：
  每個 series：browse-edgar（output=atom，CIK＝series id，type=NPORT-P）列出申報 → 每份抓 primary_doc.xml，gzip 存 data/raw/nport/。
  atom 列不出來時退回：trust 的 submissions JSON 裡同期間的 NPORT-P 一份一份抓表頭比對 series（貴，log 會寫）。
  原始回應都快取，已經有的不重抓；series 對照存 data/raw/nport/series_index.json（受理號 → series）。

解析（primary_doc.xml，每檔每個日曆季取期間最晚、再來是最晚申報的那份；2019 年以前的 N-Q／N-CSR 是文字報告，不硬猜、略過並標明）：
  每筆持股：assetCat（EC 股票、DBT 債券、DFE 外匯衍生、DIR 利率衍生、DCO 商品衍生、DE 股票衍生、DCR 信用衍生…）、
  payoffProfile（Long／Short）、valUSD、幣別與匯率、國家、發行人；衍生品的名目：
    期貨／交換：notionalAmt（以該筆幣別計，用匯率換成美元）；外匯遠期：兩腳（買進的幣＝多、賣出的幣＝空，各自換成美元）；
    選擇權：股數 × 履約價（有 delta 時再乘 |delta|）＝估計名目；買權買進／賣權賣出＝多，賣權買進／買權賣出＝空。
  匯率：currencyConditional 的 exchangeRt（每 1 美元換多少外幣；若同一份申報的日圓匯率 < 1 就判定該份是反過來寫的、整份倒數），
  缺的幣別用同一份申報裡「一腳是美元」的外匯遠期推算；都沒有就這筆標「未換算」、不進比例（數量寫在網頁上）。
整理：
  每檔每季：四大市場（外匯／債券＝債券＋利率與信用衍生／股票＝股票＋股票衍生／商品）× 多／空 的名目曝險占淨資產比；
  另列現金類（短期投資工具、附買回）與其他。最大 10 筆多、10 筆空；幣別淨曝險（以外幣計價的證券＋外匯衍生品，不含其他期貨）；
  債券的國家分布與到期年數（市值加權），以及基金自報 DV01（有報的話）換算的組合存續期間。
  家級：同一機構所有基金加總（名目口徑：各基金名目相加 ÷ 淨資產相加）。

輸出 data/nport/site.json（build 放成延後載入鍵 nport）。analyze 只讀快取（gfd/analysis.py 呼叫 build()，失敗記 SOFT_FAILS）。
指令：
  python3 -m gfd.nport --refresh     連 SEC（手動，需要聯絡方式；N-PORT 每季才變，不在排程裡）
  python3 -m gfd.nport --plan        不連網：列出 --refresh 會抓什麼、預估請求數
  python3 -m gfd.nport --md          給團隊的文字摘要
  python3 -m gfd.nport --selftest    封閉自我測試（假 N-PORT XML，不連網、不寫正式 data/）
只用標準庫。
"""
import argparse
import datetime as dt
import gzip
import json
import os
import pathlib
import re
import statistics
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

from . import inst13f as I13

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "nport"
OUT = ROOT / "data" / "nport"
SEAL_ENV = "GFD_SELFTEST_SEALED"
GAP = 0.25                          # 每次請求間隔（秒）＝每秒最多 4 次（規格上限 5、SEC 上限 10；13F 實跑每秒 4 次曾回 503，Fetcher 會等待重試）
FIRST_FILED = "2019-04-01"          # N-PORT 公開申報從 2019 年第 1 季的期間開始；更早是 N-Q／N-CSR 文字報告
TOPN = 10
CUR_N = 12
VERSION = "nport-1"
TICKERS_MF_URL = "https://www.sec.gov/files/company_tickers_mf.json"

MARKETS = [("fx", "外匯"), ("bond", "債券"), ("equity", "股票"), ("commodity", "商品")]
EXTRA = [("usdx", "美元指數期貨"), ("cash", "現金類"), ("other", "其他")]
ASSET_MARKET = {
    "DFE": "fx", "DIR": "bond", "DCR": "bond", "DBT": "bond", "LON": "bond", "SN": "bond", "ABS-MBS": "bond", "ABS-ASBS": "bond",
    "ABS-CBDO": "bond", "ABS-O": "bond", "ABS-APCP": "bond", "ABS-CMBS": "bond", "ABS-RMBS": "bond",
    "EC": "equity", "EP": "equity", "DE": "equity",
    "DCO": "commodity", "COMM": "commodity",
    "STIV": "cash", "RA": "cash",
}
ASSET_ZH = {"EC": "股票", "EP": "特別股", "DBT": "債券", "LON": "貸款", "SN": "結構型票券", "STIV": "短期投資工具", "RA": "附買回",
            "DFE": "外匯衍生", "DIR": "利率衍生", "DCO": "商品衍生", "DE": "股票衍生", "DCR": "信用衍生", "DO": "其他衍生",
            "COMM": "商品", "RE": "不動產", "OTHER": "其他"}
DERIV_ZH = {"FUT": "期貨", "FWD": "遠期", "SWP": "交換", "OPT": "選擇權", "SWO": "交換選擇權", "WAR": "權證", "OTH": "其他衍生"}
# 外匯期貨（CME）多以美元計價，幣別要從合約名稱看：只認這些字（不在表上的外匯期貨，幣別淨曝險不計，網頁寫明）
CUR_WORDS = [("JPY", r"\bJPY\b|JAPANESE YEN|\bYEN\b"), ("EUR", r"\bEUR\b|\bEURO\b(?! ?(?:STOXX|BUND|BOBL|SCHATZ|BTP|OAT|DOLLAR))"),
             ("GBP", r"\bGBP\b|BRITISH POUND|POUND STERLING"), ("AUD", r"\bAUD\b|AUSTRALIAN DOLLAR"), ("CAD", r"\bCAD\b|CANADIAN DOLLAR"),
             ("CHF", r"\bCHF\b|SWISS FRANC"), ("NZD", r"\bNZD\b|NEW ZEALAND DOLLAR"), ("MXN", r"\bMXN\b|MEXICAN PESO"),
             ("BRL", r"\bBRL\b|BRAZILIAN REAL"), ("ZAR", r"\bZAR\b|SOUTH AFRICAN RAND"), ("NOK", r"\bNOK\b|NORWEGIAN KRONE"),
             ("SEK", r"\bSEK\b|SWEDISH KRONA"), ("CNH", r"\bCNH\b|\bCNY\b|CHINESE (?:YUAN|RENMINBI)")]

# ── 基金清單（事前寫死，2026-11-23）──
# basis：怎麼找到的（一般網頁搜尋的結果頁；series id 的出處）。series=None 的由 --refresh 解析（見檔頭），一律以 N-PORT 表頭名稱核對。
_AQR = dict(trust="AQR Funds", trust_cik="0001444822", role="顧問")
_AQR_BASIS = "AQR 官網基金頁（funds.aqr.com）；trust CIK 與 811-22235 見搜尋到的 EDGAR 申報索引頁"
FUNDS = [
    dict(inst="aqr", name="AQR Managed Futures Strategy Fund", series="S000027214", ticker="AQMIX", **_AQR,
         basis=_AQR_BASIS + "；series 見 NPORT-P 索引頁 0001752724-24-113466（搜尋結果）"),
    dict(inst="aqr", name="AQR Managed Futures Strategy HV Fund", series="S000041117", ticker="QMHIX", **_AQR,
         basis=_AQR_BASIS + "；series 見 NPORT-P 索引頁（搜尋結果）"),
    dict(inst="aqr", name="AQR Long-Short Equity Fund", series=None, ticker="QLEIX", **_AQR, basis=_AQR_BASIS),
    dict(inst="aqr", name="AQR Style Premia Alternative Fund", series=None, ticker="QSPIX", **_AQR, basis=_AQR_BASIS),
    dict(inst="aqr", name="AQR Macro Opportunities Fund", series=None, ticker=None, **_AQR, basis=_AQR_BASIS + "（可能已清算）"),
    dict(inst="aqr", name="AQR Diversified Arbitrage Fund", series=None, ticker="ADAIX", **_AQR, basis=_AQR_BASIS),
    dict(inst="aqr", name="AQR Equity Market Neutral Fund", series=None, ticker="QMNIX", **_AQR, basis=_AQR_BASIS),
    dict(inst="aqr", name="AQR Alternative Risk Premia Fund", series=None, ticker=None, **_AQR, basis=_AQR_BASIS + "（可能已清算）"),
    dict(inst="aqr", name="AQR Multi-Strategy Alternative Fund", series=None, ticker=None, **_AQR, basis=_AQR_BASIS + "（可能已改名或清算）"),
    dict(inst="bridgewater", name="SPDR Bridgewater All Weather ETF", aliases=["State Street Bridgewater All Weather ETF"],
         series="S000089966", ticker="ALLW", trust="SSGA Active Trust", trust_cik="0001516212",
         role="子顧問（Bridgewater 每天提供模型投組，SSGA 執行、可偏離）",
         basis="ssga.com 基金頁（子顧問 Bridgewater Associates, LP、2025-03-05 成立）；series 見 Bloomberg LEI 紀錄（待 N-PORT 表頭核對）"),
    dict(inst="man", name="American Beacon AHL Managed Futures Strategy Fund", series="S000046078", ticker="AHLIX",
         trust="American Beacon Funds", trust_cik="0000809593", role="子顧問（Man AHL）",
         basis="Hedgeweek／Private Banker International 報導 American Beacon 與 Man AHL；series 見 2019 年申報索引頁（搜尋結果）"),
    dict(inst="man", name="American Beacon AHL TargetRisk Fund", series="S000064066", ticker="AHTIX",
         trust="American Beacon Funds", trust_cik="0000809593", role="子顧問（Man AHL）", basis="同上；series 見 2019 年申報索引頁（搜尋結果）"),
    dict(inst="man", name="American Beacon AHL Multi-Alternatives Fund", series=None, ticker=None,
         trust="American Beacon Funds", trust_cik="0000809593", role="子顧問（Man AHL）", basis="2023 年 485APOS 註冊文件（搜尋結果）"),
    dict(inst="man", name="Man Active Income ETF", series=None, ticker="MANI", trust="Man ETF Series Trust", trust_cik="0002065379",
         role="顧問", basis="man.com 產品頁；InvestmentNews 2025-09 報導 Man 自任顧問；trust 見 N-1A（811-24097，搜尋結果）"),
    dict(inst="man", name="Man Active High Yield ETF", series=None, ticker="MHY", trust="Man ETF Series Trust", trust_cik="0002065379",
         role="顧問", basis="man.com 產品頁；同上"),
    dict(inst="man", name="Man Active Trend Enhanced ETF", series=None, ticker="MATE", trust="Man ETF Series Trust", trust_cik="0002065379",
         role="顧問", basis="man.com 產品頁（2025-12-16 成立）；同上"),
]
# 沒有收的機構：一句話原因（網頁照登）
NONE_NOTES = {
    "twosigma": "Two Sigma 是 Blackstone Alternative Multi-Strategy Fund 的部分子顧問，持股和其他子顧問混在同一份 N-PORT、分不開，不收；網頁搜尋沒找到它自己的美國註冊基金。",
    "deshaw": "D. E. Shaw 曾是 Blackstone 多經理人基金（2015 起）與 Arden 基金（2013）的部分子顧問，持股分不開，不收；網頁搜尋沒找到它自己的美國註冊基金。",
    "millennium": "網頁搜尋沒找到 Millennium 的美國註冊基金（共同基金／ETF）。",
    "citadel": "網頁搜尋沒找到 Citadel 的美國註冊基金（共同基金／ETF）。",
    "renaissance": "網頁搜尋沒找到 Renaissance 的美國註冊基金（共同基金／ETF）。",
    "elliott": "網頁搜尋沒找到 Elliott 的美國註冊基金（共同基金／ETF）。",
    "point72": "網頁搜尋沒找到 Point72 的美國註冊基金（共同基金／ETF）。",
}

LIMITS = [
    "只是這幾檔公開的美國註冊基金，不是整家機構：私募對沖基金（這些機構的主體）不申報 N-PORT。",
    "名目本金不是風險：2 年期公債期貨和 30 年期的名目一樣、價格敏感度差很多；外匯遠期的名目通常是避險，不一定是看法。",
    "季末（或基金會計季末）那一天的快照，季末後 60 天才公開；兩季中間的進出看不到。",
    "子顧問的基金（Bridgewater 的 ALLW、Man AHL 的 American Beacon 基金）是別家公司當顧問，部位由子顧問的模型決定、但不等於子顧問自己的私募基金。",
    "2019 年以前是 N-Q／N-CSR 文字報告，不硬猜、略過；名目換成美元時缺匯率的筆數另外標出、不進比例。",
]
RULES = dict(
    notional="期貨與交換＝notionalAmt；外匯遠期＝兩腳各自換成美元（買進的幣＝多、賣出的幣＝空，美元那一腳不算外匯部位）；選擇權＝股數×履約價（有 delta 乘 |delta|）；其他＝市值 valUSD 的絕對值。",
    side="證券看 payoffProfile（Short 或市值為負＝空）；期貨看 payOffProf；交換先看 payoffProfile，沒有就看收固定利率＝多（債券）、付固定＝空；選擇權看買賣權與買進賣出。",
    market="外匯＝DFE；債券＝DBT、ABS、貸款、結構型票券＋利率衍生 DIR＋信用衍生 DCR；股票＝EC、EP＋股票衍生 DE；商品＝DCO、COMM；現金類＝短期投資工具 STIV、附買回 RA。",
    ratio="占淨資產比＝名目 ÷ 該季淨資產（netAssets）；家級＝各基金名目相加 ÷ 淨資產相加。",
    currency="幣別淨曝險＝以外幣計價的證券（多加空減）＋外匯衍生品各腳；以美元計價的外匯期貨只在合約名稱認得出幣別時才計。美元指數期貨（DX）另列「美元指數期貨」，不算外匯多空、不進幣別淨曝險（做多 DX＝做多美元、做空一籃子貨幣）。",
    calendar="季別：以各基金的報告期間結算日歸到日曆季（5-31 與 6-30 都算 Q2、7-31 算 Q3）。不同基金結算日不同，家級加總把同一日曆季的申報加在一起；家級預設看「所有仍在申報的基金都有資料」的最近一季。",
    names="最大多空的名稱：衍生品用標的名稱（descRefInstrmnt 的 issueTitle／indexName）或持股 title；申報 name 欄多半是交易所或交易對手，只當副標；外匯遠期寫成「買 X／賣 Y 遠期」。",
    pick="每檔每個日曆季取報告期間最晚的一份，同期間取最晚申報的（修正版優先）；每一筆都在網頁標明受理號。",
)


# ───────────────────────── 連網（只有 --refresh） ─────────────────────────

class NoContact(RuntimeError):
    """沒有聯絡方式：依規格停下，不換別人的信箱、不用沒聯絡方式的 User-Agent 硬抓。"""


def _atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    tmp.replace(path)


def _load_json(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
    except (ValueError, OSError):
        return default


def _doc_path(raw, cik, acc):
    return raw / "docs" / str(int(cik)) / f"{acc}.xml.gz"


def _series_list_path(raw, series):
    return raw / "series" / f"{series}.atom"


def _primary_url(cik, acc):
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/primary_doc.xml"


def _atom_url(series):
    return (f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={series}&type=NPORT-P"
            "&dateb=&owner=include&count=100&output=atom")


def parse_atom(body):
    """browse-edgar 的 atom → [dict(acc, filed, form)]（只留 NPORT-P 與 NPORT-P/A）。"""
    text = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
    out = []
    for ent in re.findall(r"<entry>(.*?)</entry>", text, re.S):
        acc = re.search(r"<accession-n(?:umber|um)>\s*([\d-]{20})\s*<", ent) or re.search(r"(\d{10}-\d{2}-\d{6})", ent)
        filed = re.search(r"<filing-date>\s*(\d{4}-\d{2}-\d{2})", ent) or re.search(r"<updated>\s*(\d{4}-\d{2}-\d{2})", ent)
        form = re.search(r"<filing-type>\s*([^<\s]+)", ent) or re.search(r'<category[^>]*term="([^"]+)"', ent)
        if acc and filed and form and form.group(1).upper().startswith("NPORT-P"):
            out.append(dict(acc=acc.group(1), filed=filed.group(1), form=form.group(1).upper()))
    return out


def _trust_nport(raw, cik):
    """快取的 trust submissions → [dict(acc, filed, report, form)]（NPORT-P 系列）。"""
    rows = []
    for p in sorted((raw / "submissions").glob(f"CIK{str(int(cik)).zfill(10)}*.json")) if (raw / "submissions").exists() else []:
        d = _load_json(p, {})
        block = (d.get("filings") or {}).get("recent") if "filings" in d else d
        for i, form in enumerate((block or {}).get("form") or []):
            if str(form).upper().startswith("NPORT-P"):
                rows.append(dict(acc=block["accessionNumber"][i], filed=block["filingDate"][i], report=(block.get("reportDate") or [""])[i] or "",
                                 form=str(form).upper()))
    return rows


def _norm(s):
    # 商標符號（(R)、(TM)、®、™）不算名稱差異：State Street 的表頭寫成 "State Street(R) Bridgewater(R) All Weather(R) ETF"
    s = re.sub(r"\((?:r|tm|sm)\)|[®™℠]", " ", (s or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", s.replace("&", " and ")).strip()


def name_ok(fund, series_name):
    return _norm(series_name) in {_norm(n) for n in [fund["name"]] + list(fund.get("aliases") or [])}


def plan(raw=RAW):
    """不連網：依快取估計 --refresh 要送幾次請求。回傳 dict。"""
    index = _load_json(raw / "series_index.json", {})
    by_series = {}
    for acc, v in index.items():
        by_series.setdefault(v.get("series"), []).append(acc)
    rows, est = [], 0
    trusts = sorted({f["trust_cik"] for f in FUNDS})
    unresolved = [f for f in FUNDS if not (f["series"] or _resolved(raw).get(f["name"]))]
    est += 1 if any(f["ticker"] for f in unresolved) else 0                     # 代號表
    scan_trusts = sorted({f["trust_cik"] for f in unresolved})
    est += len(scan_trusts) * 2                                                  # trust submissions（主檔＋可能的舊分頁）
    for f in FUNDS:
        s = f["series"] or _resolved(raw).get(f["name"])
        lst = parse_atom(_series_list_path(raw, s).read_bytes()) if s and _series_list_path(raw, s).exists() else None
        have = sum(1 for a in (by_series.get(s) or []) if _doc_path(raw, f["trust_cik"], a).exists())
        if lst is None:
            years = max(0, dt.date.today().year - (2025 if f["inst"] in ("bridgewater",) or f["trust_cik"] == "0002065379" else 2019) + 1)
            need = 4 * years
        else:
            need = sum(1 for e in lst if e["filed"] >= FIRST_FILED and not _doc_path(raw, f["trust_cik"], e["acc"]).exists())
        est += 1 + need
        rows.append(dict(fund=f["name"], series=s or "（待解析）", cached=have, need=need))
    est += sum(1 for _ in scan_trusts) * 45 * 2 // 3                           # 依名稱掃 trust：AQR 約 40 檔×2 季、其他 trust 幾檔
    return dict(requests=est, minutes=round(est * GAP / 60 + est * 0.3 / 60, 1), rows=rows, trusts=trusts, scan_trusts=scan_trusts)


def _resolved(raw):
    return _load_json(raw / "resolved.json", {})


def refresh(raw=RAW, log=print, fetcher=None, only=None):
    """連 SEC 抓 N-PORT。回傳統計 dict。沒有聯絡方式 → NoContact；SEC 拒絕 → inst13f.Refused（都往上丟、整個停下）。"""
    if fetcher is None:
        if not I13.contact():
            raise NoContact(f"沒有聯絡方式（環境變數 {I13.CONTACT_ENV} 或 data/inst13f/contact.txt）：依規定停下，不抓")
        fetcher = I13.Fetcher(gap=GAP, log=log)
    f, t0 = fetcher, time.monotonic()
    funds = [x for x in FUNDS if not only or x["inst"] in only or x["name"] in only]
    index = _load_json(raw / "series_index.json", {})          # 受理號 → dict(series, name, report)
    resolved = _resolved(raw)                                  # 基金名稱 → series（核對過的）
    rejected = []

    def get_doc(cik, acc):
        p = _doc_path(raw, cik, acc)
        if p.exists():
            return gzip.decompress(p.read_bytes())
        body = f.get(_primary_url(cik, acc))
        if body is None:
            return None
        _atomic(p, gzip.compress(body, 6))
        return body

    def head_of(cik, acc, body=None, keep=True):
        if acc in index:
            return index[acc]
        body = body if body is not None else (get_doc(cik, acc) if keep else f.get(_primary_url(cik, acc)))
        if body is None:
            return None
        try:
            h = header(body)
        except ET.ParseError:
            h = dict(series=None, name=None, report=None)
        index[acc] = h
        return h

    # 1. 解析 series：寫死 → 代號表 → 依名稱掃 trust（兩季）
    todo = [x for x in funds if not (x["series"] or resolved.get(x["name"]))]
    cand = {x["name"]: x["series"] or resolved.get(x["name"]) for x in funds}
    if any(x["ticker"] for x in todo):
        body = f.get(TICKERS_MF_URL)
        if body:
            _atomic(raw / "company_tickers_mf.json", body)
            d = json.loads(body)
            fi = {k: n for n, k in enumerate(d.get("fields") or [])}
            by_tk = {str(r[fi["symbol"]]).upper(): r[fi["seriesId"]] for r in d.get("data") or [] if "symbol" in fi and "seriesId" in fi}
            for x in todo:
                if x["ticker"] and by_tk.get(x["ticker"].upper()):
                    cand[x["name"]] = by_tk[x["ticker"].upper()]
                    log(f"[nport] 代號 {x['ticker']} → {cand[x['name']]}（待 N-PORT 表頭核對）")
    still = [x for x in todo if not cand.get(x["name"])]
    for cik in sorted({x["trust_cik"] for x in still}):
        I13.fetch_submissions(f, raw, cik)
        fl = [r for r in _trust_nport(raw, cik) if r["filed"] >= FIRST_FILED and re.match(r"\d{4}-\d{2}-\d{2}", r["report"])]
        reps = sorted({r["report"] for r in fl})
        scan = sorted({reps[-1], next((r for r in reps if r >= "2019-12-31"), reps[0])}) if reps else []
        log(f"[nport] 依名稱掃 trust {cik} 的 {scan}（{sum(r['report'] in scan for r in fl)} 份表頭）")
        for r in fl:
            if r["report"] not in scan:
                continue
            h = head_of(cik, r["acc"], keep=False)
            for x in still:
                if x["trust_cik"] == cik and h and h.get("series") and name_ok(x, h.get("name")):
                    cand[x["name"]] = h["series"]
    # 2. 每個 series 列申報、抓 primary_doc、用表頭名稱核對
    for x in funds:
        s = cand.get(x["name"])
        if not s:
            log(f"[nport] 查不到 series：{x['name']}（不收）")
            continue
        body = f.get(_atom_url(s))
        lst = parse_atom(body) if body else []
        if body:
            _atomic(_series_list_path(raw, s), body)
        if not lst:                      # 退回：trust submissions 逐份比對（貴）
            log(f"[nport] {s} 的 atom 列不出申報，退回逐份比對 trust {x['trust_cik']}（請求數會多）")
            I13.fetch_submissions(f, raw, x["trust_cik"])
            lst = []
            for r in _trust_nport(raw, x["trust_cik"]):
                if r["filed"] < FIRST_FILED:
                    continue
                h = head_of(x["trust_cik"], r["acc"], keep=False)
                if h and h.get("series") == s:
                    lst.append(r)
        ok = None
        for e in sorted(lst, key=lambda e: e["filed"], reverse=True):
            if e["filed"] < FIRST_FILED:
                continue
            body = get_doc(x["trust_cik"], e["acc"])
            if body is None:
                continue
            h = head_of(x["trust_cik"], e["acc"], body)
            if ok is None:
                ok = bool(h and h.get("series") == s and name_ok(x, h.get("name")))
                if not ok:
                    rejected.append(f"{x['name']}：series {s} 的表頭是 {h.get('series') if h else None}／{h.get('name') if h else None!r}，名稱對不上，不收")
                    log("[nport] " + rejected[-1])
                    break
        if ok:
            resolved[x["name"]] = s
        _atomic(raw / "series_index.json", json.dumps(index, ensure_ascii=False, sort_keys=True))
        _atomic(raw / "resolved.json", json.dumps(resolved, ensure_ascii=False, sort_keys=True))
    st = dict(at=dt.datetime.now().isoformat(timespec="seconds"), requests=f.n, mb=round(f.bytes / 1e6, 1),
              seconds=round(time.monotonic() - t0, 1), rejected=rejected, resolved=len(resolved))
    _atomic(raw / "fetch_status.json", I13.scrub(json.dumps(st, ensure_ascii=False)))
    log(I13.scrub(f"[nport] 抓取完成：{st}"))
    return st


# ───────────────────────── 解析 ─────────────────────────

def _f(s):
    try:
        v = float(str(s).replace(",", "").strip())
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def _root(body):
    text = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
    return I13._strip_ns(ET.fromstring(text.strip()))


def header(body):
    """只要表頭：series、基金名稱、報告期間。"""
    r = _root(body)
    gi = r.find(".//genInfo")
    sid = (r.findtext(".//headerData//seriesId") or (gi.findtext("seriesId") if gi is not None else "") or "").strip()
    return dict(series=sid or None, name=((gi.findtext("seriesName") if gi is not None else "") or "").strip() or None,
                report=((gi.findtext("repPdDate") if gi is not None else "") or "").strip() or None)


def _cur_rate(el):
    cc = el.find("currencyConditional")
    if cc is not None:
        return (cc.get("curCd") or "").upper() or None, _f(cc.get("exchangeRt"))
    return ((el.findtext("curCd") or "").strip().upper() or None), None


def _cat(el, tag, cond):
    v = (el.findtext(tag) or "").strip()
    if v:
        return v.upper(), ""
    c = el.find(cond)
    return ((c.get(tag) or "OTHER").upper(), c.get("desc") or "") if c is not None else ("OTHER", "")


_NA = {"N/A", "NA", "NONE", "-", "—", "NULL", "UNKNOWN"}


def _clean(v):
    """申報常用 "N/A" 代替空值：大小寫、空白都當空的。"""
    v = (v or "").strip()
    return "" if v.upper().replace(" ", "") in _NA else v


def _ref_name(d):
    """衍生品的標的名稱（descRefInstrmnt）：issueTitle → indexName → name → title，"N/A" 不算。"""
    for p in (".//descRefInstrmnt//issueTitle", ".//descRefInstrmnt//indexName", ".//descRefInstrmnt//name", ".//descRefInstrmnt//title",
              ".//descRefInstrmnt//othIndName"):
        for el in d.iterfind(p):
            v = _clean(el.text)
            if v:
                return v
    return ""


USDX_RE = re.compile(r"DOLLAR\s+INDEX", re.I)    # 美元指數期貨（ICE／NYBOT DX）：做多＝美元對一籃子貨幣升值，不是單一外幣的多空


def parse_nport(body):
    """primary_doc.xml → dict(series, name, reg, reg_cik, report, nav, assets, holdings, rates, dv01)。holdings 已含名目（原幣）與方向。"""
    r = _root(body)
    gi, fi = r.find(".//genInfo"), r.find(".//fundInfo")
    hd = header(body)
    out = dict(hd, reg=((gi.findtext("regName") if gi is not None else "") or "").strip(),
               reg_cik=((gi.findtext("regCik") if gi is not None else "") or "").strip(),
               fy_end=((gi.findtext("repPdEnd") if gi is not None else "") or "").strip(),
               nav=_f(fi.findtext("netAssets")) if fi is not None else None, assets=_f(fi.findtext("totAssets")) if fi is not None else None,
               holdings=[], dv01={})
    if fi is not None:
        for m in fi.iter("curMetric"):
            cur = (m.findtext("curCd") or "").strip().upper()
            d1 = m.find("intrstRtRiskdv01")
            if cur and d1 is not None:
                out["dv01"][cur] = sum(_f(v) or 0.0 for k, v in d1.attrib.items() if k.startswith("period"))
    for it in r.iter("invstOrSec"):
        g = lambda t: (it.findtext(t) or "").strip()   # noqa: E731
        cur, rate = _cur_rate(it)
        cat, cat_desc = _cat(it, "assetCat", "assetConditional")
        icat, _ = _cat(it, "issuerCat", "issuerConditional")
        h = dict(name=_clean(g("name")), title=_clean(g("title")), lei=g("lei"), cusip=g("cusip"), cat=cat, cat_desc=cat_desc, issuer_cat=icat,
                 country=g("invCountry").upper(), cur=cur, rate=rate, val=_f(g("valUSD")) or 0.0, pct=_f(g("pctVal")),
                 payoff=g("payoffProfile"), units=g("units"), balance=_f(g("balance")), maturity=(it.findtext(".//debtSec/maturityDt") or "").strip(),
                 deriv=None)
        di = it.find("derivativeInfo")
        d = next(iter(di), None) if di is not None else None
        if d is not None:
            kind = (d.get("derivCat") or {"futrDeriv": "FUT", "fwdDeriv": "FWD", "swapDeriv": "SWP", "optionSwaptionWarrantDeriv": "OPT",
                                          "othDeriv": "OTH"}.get(d.tag, "OTH")).upper()
            dd = dict(kind=kind, ref=_ref_name(d), exp=(d.findtext("expDate") or d.findtext("terminationDt") or d.findtext("expDt") or d.findtext("settlementDt") or "").strip()[:10])
            if kind == "FWD" and d.find("amtCurPur") is not None:
                dd.update(pur_amt=_f(d.findtext("amtCurPur")), pur_cur=(d.findtext("curPur") or "").strip().upper(),
                          sold_amt=_f(d.findtext("amtCurSold")), sold_cur=(d.findtext("curSold") or "").strip().upper())
            else:
                dd.update(notional=_f(d.findtext("notionalAmt")), ncur=((d.findtext("curCd") or "").strip().upper() or cur),
                          payoff=(d.findtext("payOffProf") or "").strip())
            if kind == "SWP":
                tags = {e.tag for e in d}
                fixed_rec = "fixedRecDesc" in tags or any(e.tag.endswith("RecDesc") and (e.get("fixedOrFloating") or "").lower() == "fixed" for e in d)
                fixed_pay = "fixedPmntDesc" in tags or any(e.tag.endswith("PmntDesc") and (e.get("fixedOrFloating") or "").lower() == "fixed" for e in d)
                dd.update(fixed_rec=fixed_rec, fixed_pay=fixed_pay)
            if kind in ("OPT", "SWO", "WAR"):
                dd.update(put_call=(d.findtext("putOrCall") or "").strip().lower(), written=(d.findtext("writtenOrPur") or "").strip().lower(),
                          shares=_f(d.findtext("shareNo")), strike=_f(d.findtext("exercisePrice")),
                          strike_cur=(d.findtext("exercisePriceCurCd") or "").strip().upper() or cur, delta=_f(d.findtext("delta")))
            h["deriv"] = dd
        out["holdings"].append(h)
    return out


def rate_table(holdings):
    """幣別 → 每 1 美元換多少外幣。先用 exchangeRt（日圓 < 1 就整份倒數），缺的用一腳是美元的外匯遠期推算。回傳 (table, inverted)。"""
    seen = {}
    for x in holdings:
        if x["cur"] and x["cur"] != "USD" and x["rate"]:
            seen.setdefault(x["cur"], []).append(x["rate"])
    tab = {k: statistics.median(v) for k, v in seen.items() if v}
    inverted = "JPY" in tab and tab["JPY"] < 1
    if inverted:
        tab = {k: 1 / v for k, v in tab.items() if v}
    implied = {}
    for x in holdings:
        d = x.get("deriv") or {}
        if d.get("kind") == "FWD" and d.get("pur_cur") and d.get("pur_amt") and d.get("sold_amt"):
            if d["sold_cur"] == "USD" and d["pur_cur"] != "USD":
                implied.setdefault(d["pur_cur"], []).append(abs(d["pur_amt"]) / abs(d["sold_amt"]))
            elif d["pur_cur"] == "USD" and d["sold_cur"] != "USD":
                implied.setdefault(d["sold_cur"], []).append(abs(d["sold_amt"]) / abs(d["pur_amt"]))
    for k, v in implied.items():
        tab.setdefault(k, statistics.median(v))
    tab["USD"] = 1.0
    return tab, inverted


def _usd(amt, cur, tab):
    if amt is None:
        return None
    cur = (cur or "USD").upper()
    return abs(amt) / tab[cur] if tab.get(cur) else None


def _fx_from_name(text):
    up = (text or "").upper()
    return next((c for c, pat in CUR_WORDS if re.search(pat, up)), None)


def exposures(p):
    """一份 N-PORT → [dict(market, side, usd, cur_legs, label, ...)]（每筆持股一到兩列）；另回傳未換算筆數與匯率是否倒數。"""
    tab, inverted = rate_table(p["holdings"])
    rows, unconv = [], 0
    for x in p["holdings"]:
        mk = ASSET_MARKET.get(x["cat"], "other")
        if x["cat"].startswith("ABS"):
            mk = "bond"
        d = x.get("deriv")
        kind = d["kind"] if d else None
        # 顯示名稱：衍生品用標的名稱（descRefInstrmnt）或持股 title；name 欄通常是交易所或交易對手，只當副標 venue
        if d:
            disp, venue = (d.get("ref") or x["title"] or x["name"] or "（申報沒有名稱）"), x["name"]
            if re.match(r"\d{4}-\d{2}", d.get("exp") or "") and kind != "FWD":
                disp += f"（{d['exp'][:7]} 到期）"      # 同一標的不同月份的合約分得開
        else:
            disp, venue = (x["name"] or x["title"] or "（申報沒有名稱）"), ""
        base = dict(name=disp, venue=venue if venue and venue != disp else "", cat=x["cat"], kind=kind, country=x["country"], cur=x["cur"], val=x["val"],
                    maturity=x["maturity"], issuer_cat=x["issuer_cat"], ref=(d or {}).get("ref", ""))
        if d and kind == "FWD" and d.get("pur_cur"):
            pu, so = _usd(d.get("pur_amt"), d["pur_cur"], tab), _usd(d.get("sold_amt"), d["sold_cur"], tab)
            pu = pu if pu is not None else so          # 缺一腳的匯率：兩腳在交割日等值，用另一腳的美元值
            so = so if so is not None else pu
            if pu is None:
                unconv += 1
                continue
            legs = []
            if d["pur_cur"] != "USD":
                legs.append(("long", pu, d["pur_cur"]))
            if d["sold_cur"] != "USD":
                legs.append(("short", so, d["sold_cur"]))
            fxm = mk if mk != "other" else "fx"
            for side, usd, c in legs:
                rows.append(dict(base, name=f"買 {d['pur_cur']}／賣 {d['sold_cur']} 遠期", market=fxm, side=side, usd=usd, fx_cur=c, cur=c, label=f"外匯遠期（買 {d['pur_cur']}／賣 {d['sold_cur']}）"))
            continue
        if d and kind in ("OPT", "SWO", "WAR"):
            n = (d.get("shares") or 0) * (d.get("strike") or 0) * (abs(d["delta"]) if d.get("delta") is not None and abs(d["delta"]) <= 1 else 1)
            usd = _usd(n, d.get("strike_cur"), tab) if n else abs(x["val"])
            if usd is None:
                unconv += 1
                continue
            bullish = (d.get("put_call") == "call") == (d.get("written") != "written")
            side = "long" if bullish else "short"
            rows.append(dict(base, market=mk, side=side, usd=usd, fx_cur=_fx_from_name(d.get("ref")) if mk == "fx" else None,
                             label=f"{DERIV_ZH.get(kind, kind)}（{'賣出' if d.get('written') == 'written' else '買進'}{'買權' if d.get('put_call') == 'call' else '賣權'}）"))
            continue
        if d and d.get("notional") is not None:
            usd = _usd(d["notional"], d.get("ncur"), tab)
            if usd is None:
                unconv += 1
                continue
            pay = (d.get("payoff") or x["payoff"] or "").lower()
            if pay.startswith("long"):
                side = "long"
            elif pay.startswith("short"):
                side = "short"
            elif kind == "SWP" and (d.get("fixed_rec") or d.get("fixed_pay")) and mk == "bond":
                side = "long" if d.get("fixed_rec") and not d.get("fixed_pay") else "short"
            else:
                side = "short" if d["notional"] < 0 else ("long" if d["notional"] > 0 else "unknown")
            fxc = None
            if USDX_RE.search(" ".join([d.get("ref") or "", x["title"], x["name"]])):
                mk = "usdx"          # 美元指數期貨：另列，不算外匯多空、不進幣別淨曝險
            elif mk == "fx":
                fxc = d.get("ncur") if d.get("ncur") not in (None, "", "USD") else _fx_from_name(" ".join([d.get("ref") or "", x["title"], x["name"]]))
            rows.append(dict(base, market=mk, side=side, usd=usd, fx_cur=fxc, label=DERIV_ZH.get(kind, kind)))
            continue
        # 一般證券（或沒有名目的衍生品）：市值
        side = "short" if (x["payoff"].lower().startswith("short") or x["val"] < 0) else "long"
        rows.append(dict(base, market=mk, side=side, usd=abs(x["val"]), fx_cur=x["cur"] if x["cur"] not in (None, "", "USD") and not d else None,
                         label=(DERIV_ZH.get(kind, kind) + "（以市值計）") if d else ASSET_ZH.get(x["cat"], x["cat"])))
    return rows, unconv, inverted


def _years_between(a, b):
    try:
        return (dt.date.fromisoformat(a[:10]) - dt.date.fromisoformat(b[:10])).days / 365.25
    except ValueError:
        return None


def _qkey(report):
    y, m = int(report[:4]), int(report[5:7])
    return f"{y}Q{(m - 1) // 3 + 1}"


def summarize_filing(p, acc, filed):
    """一份申報 → 網頁用的一季摘要。"""
    rows, unconv, inverted = exposures(p)
    nav = p["nav"] or None
    mk = {k: dict(long=0.0, short=0.0) for k, _ in MARKETS + EXTRA}
    unknown = 0.0
    for r in rows:
        if r["side"] == "unknown":
            unknown += r["usd"]
            continue
        mk[r["market"]][r["side"]] += r["usd"]
    markets = {k: dict(long=round(v["long"]), short=round(v["short"]),
                       long_pct=round(v["long"] / nav, 4) if nav else None, short_pct=round(v["short"] / nav, 4) if nav else None) for k, v in mk.items()}

    def brief(r):
        return dict(name=r["name"][:70], venue=(r.get("venue") or "")[:50], label=r["label"], market=r["market"], cur=r.get("fx_cur") or r["cur"], country=r["country"],
                    usd=round(r["usd"]), pct=round(r["usd"] / nav, 4) if nav else None)
    top_long = [brief(r) for r in sorted((r for r in rows if r["side"] == "long" and r["market"] != "cash"), key=lambda r: -r["usd"])[:TOPN]]
    top_short = [brief(r) for r in sorted((r for r in rows if r["side"] == "short"), key=lambda r: -r["usd"])[:TOPN]]
    cur = {}
    for r in rows:
        c = r.get("fx_cur")
        if c and c != "USD" and r["side"] in ("long", "short"):
            cur[c] = cur.get(c, 0.0) + (r["usd"] if r["side"] == "long" else -r["usd"])
    currencies = [dict(cur=c, net=round(v), pct=round(v / nav, 4) if nav else None) for c, v in sorted(cur.items(), key=lambda kv: -abs(kv[1]))[:CUR_N]]
    bonds = [r for r in rows if r["market"] == "bond" and r["kind"] is None and r["side"] == "long"]
    bv = sum(r["usd"] for r in bonds)
    ctry = {}
    for r in bonds:
        ctry[r["country"] or "—"] = ctry.get(r["country"] or "—", 0.0) + r["usd"]
    mats = [(yrs, r["usd"]) for r in bonds if r["maturity"] for yrs in [_years_between(r["maturity"], p["report"] or "")] if yrs is not None]
    dv01 = sum(p["dv01"].values()) if p["dv01"] else None
    bond_info = dict(value=round(bv), countries=[dict(country=c, share=round(v / bv, 4)) for c, v in sorted(ctry.items(), key=lambda kv: -kv[1])[:8]] if bv else [],
                     maturity_years=round(sum(y * w for y, w in mats) / sum(w for _, w in mats), 2) if mats and sum(w for _, w in mats) else None,
                     dv01=round(dv01) if dv01 is not None else None, dv01_by_cur={k: round(v) for k, v in sorted(p["dv01"].items())},
                     # 保留正負號：DV01＝利率升 1bp 的價值變化，負＝利率升會虧＝淨多存續期間；換算的存續期間取 −DV01÷淨資產（正＝淨多、負＝淨空）
                     duration_from_dv01=round(-dv01 / nav * 1e4, 2) if dv01 and nav else None)
    if bond_info["duration_from_dv01"] is not None:
        net_bond = mk["bond"]["long"] - mk["bond"]["short"]
        bond_info["dur_side"] = "淨多" if bond_info["duration_from_dv01"] > 0 else "淨空"
        # 符號和債券名目多空相反：可能是申報的正負號習慣不同（例 Man Active Income ETF 全是多頭債券但 DV01 為正），網頁照登並標明
        bond_info["dv01_sign_mismatch"] = bool(net_bond and (net_bond > 0) != (bond_info["duration_from_dv01"] > 0) and abs(net_bond) > 0.1 * nav)
    kinds = {}
    for x in p["holdings"]:
        k = (x.get("deriv") or {}).get("kind") or "SEC"
        kinds[k] = kinds.get(k, 0) + 1
    return dict(q=_qkey(p["report"]), report=p["report"], filed=filed, acc=acc, nav=round(nav) if nav else None, n_holdings=len(p["holdings"]),
                kinds=kinds, markets=markets, unknown_side=round(unknown), unconverted=unconv, rates_inverted=inverted,
                gross_pct=round(sum(v["long"] + v["short"] for k, v in mk.items() if k != "cash") / nav, 4) if nav else None,
                top_long=top_long, top_short=top_short, currencies=currencies, bonds=bond_info)


def fund_quarters(raw, fund, series):
    """快取裡這個 series 的申報 → 每個日曆季一份摘要（期間最晚、再來申報最晚）。"""
    index = _load_json(raw / "series_index.json", {})
    lst = parse_atom(_series_list_path(raw, series).read_bytes()) if _series_list_path(raw, series).exists() else []
    filed = {e["acc"]: e["filed"] for e in lst}
    for r in _trust_nport(raw, fund["trust_cik"]):
        filed.setdefault(r["acc"], r["filed"])
    best, skipped = {}, []
    for acc, h in index.items():
        if h.get("series") != series or not h.get("report"):
            continue
        p = _doc_path(raw, fund["trust_cik"], acc)
        if not p.exists():
            continue
        if h["report"] < "2019-01-01":
            skipped.append(acc)
            continue
        key = (h["report"], filed.get(acc, ""), acc)
        q = _qkey(h["report"])
        if q not in best or key > best[q][0]:
            best[q] = (key, p)
    out = []
    for q in sorted(best):
        (rep, fd, acc), p = best[q]
        try:
            parsed = parse_nport(gzip.decompress(p.read_bytes()))
        except (ET.ParseError, OSError, EOFError) as e:
            out.append(dict(q=q, report=rep, acc=acc, error=f"解析失敗：{type(e).__name__}"))
            continue
        out.append(summarize_filing(parsed, acc, fd))
    return out


STOP_DAYS = 200      # 最後一份申報比同機構最新的一份早 200 天以上＝已停止申報（清算、合併或改名），不算「現有」


def fund_activity(quarters_by_fund):
    """每檔最後一份的報告期間 → (現有基金, 已停止申報的基金 {名稱: 最後一季})。"""
    last = {n: max(q["report"] for q in qq) for n, qq in quarters_by_fund.items() if qq}
    if not last:
        return [], {}
    top = dt.date.fromisoformat(max(last.values()))
    active = [n for n, r in last.items() if (top - dt.date.fromisoformat(r)).days <= STOP_DAYS]
    stopped = {n: _qkey(r) for n, r in last.items() if n not in active}
    return active, stopped


def default_quarter(fam, active):
    """家級預設季：所有現有基金都有資料的最近一季（各基金結算日不同，最新一季常常只有一部分基金申報了）；沒有就最新一季。"""
    for f in reversed(fam):
        if all(n in f["funds"] for n in active):
            return f["q"]
    return fam[-1]["q"] if fam else None


def family(quarters_by_fund):
    """家級：同一日曆季所有基金名目相加 ÷ 淨資產相加（各基金結算日不同：5-31 與 6-30 都算 Q2）。"""
    qs = sorted({q["q"] for qq in quarters_by_fund.values() for q in qq if q.get("nav")})
    out = []
    for q in qs:
        rows = [(n, x) for n, qq in quarters_by_fund.items() for x in qq if x["q"] == q and x.get("nav")]
        nav = sum(x["nav"] for _, x in rows)
        mk = {}
        for k, _ in MARKETS + EXTRA:
            lo, sh = sum(x["markets"][k]["long"] for _, x in rows), sum(x["markets"][k]["short"] for _, x in rows)
            mk[k] = dict(long=lo, short=sh, long_pct=round(lo / nav, 4) if nav else None, short_pct=round(sh / nav, 4) if nav else None)
        cur = {}
        for _, x in rows:
            for c in x["currencies"]:
                cur[c["cur"]] = cur.get(c["cur"], 0) + c["net"]
        out.append(dict(q=q, nav=nav, n_funds=len(rows), funds=[n for n, _ in rows], reports={n: x["report"] for n, x in rows}, markets=mk,
                        currencies=[dict(cur=c, net=v, pct=round(v / nav, 4) if nav else None) for c, v in sorted(cur.items(), key=lambda kv: -abs(kv[1]))[:CUR_N]]))
    return out


def make_site(raw=RAW):
    resolved = _resolved(raw)
    st = _load_json(raw / "fetch_status.json", None)
    insts = []
    for inst in (x for x in I13.INSTITUTIONS if not x.get("extra")):     # 2026-11-26：波克夏（extra＝會議指定的對照）沒有 N-PORT 基金，不列
        funds, qbf = [], {}
        for fd in (x for x in FUNDS if x["inst"] == inst["key"]):
            s = fd["series"] if fd["series"] and resolved.get(fd["name"], fd["series"]) == fd["series"] else resolved.get(fd["name"])
            verified = fd["name"] in resolved
            qs = fund_quarters(raw, fd, s) if s and verified else []      # 沒通過 N-PORT 表頭名稱核對的一律不出數字
            status = ("有資料" if qs else "已核對、沒有 2019 年以後的申報") if verified else ("還沒抓" if st is None else "查不到（未通過名稱核對或找不到 series）")
            funds.append(dict(name=fd["name"], trust=fd["trust"], trust_cik=fd["trust_cik"], series=s, series_given=fd["series"], ticker=fd["ticker"],
                              role=fd["role"], basis=fd["basis"], verified=verified, status=status, quarters=qs))
            if qs:
                qbf[fd["name"]] = [q for q in qs if not q.get("error")]
        active, stopped = fund_activity(qbf)
        for f in funds:
            if f["name"] in stopped:
                f["status"] = f"已停止申報（最後一季 {stopped[f['name']]}）"
            f["active"] = f["name"] in active
        fam = family(qbf) if qbf else []
        for x in fam:
            x["missing_active"] = [n for n in active if n not in x["funds"]]
        insts.append(dict(key=inst["key"], label=inst["label"], funds=funds, family=fam, active=active, stopped=stopped,
                          default_q=default_quarter(fam, active), unresolved=[f["name"] for f in funds if f["status"].startswith("查不到")],
                          none_note=None if funds else NONE_NOTES.get(inst["key"], "網頁搜尋沒找到這家的美國註冊基金。")))
    n_q = sum(len(f["quarters"]) for i in insts for f in i["funds"])
    return dict(version=VERSION, limits=LIMITS, rules=RULES, markets=[dict(id=k, label=v) for k, v in MARKETS + EXTRA],
                fetched=I13.scrub(json.dumps(st, ensure_ascii=False)) if st else None, n_quarters=n_q,
                pre2019="2019 年以前的 N-Q／N-CSR 是文字報告，格式各家不同，不硬猜、全部略過。", institutions=insts)


def build(log=print, raw=RAW, out=OUT):
    """analysis.run 呼叫：只讀快取，寫 data/nport/site.json。沒有快取也寫（網頁顯示基金清單與「還沒抓」）。"""
    site = make_site(raw)
    text = json.dumps(site, ensure_ascii=False, separators=(",", ":"))
    dest = out / "site.json"
    if not dest.exists() or dest.read_text(encoding="utf-8") != text:
        _atomic(dest, text)
    nf = sum(1 for i in site["institutions"] for f in i["funds"] if f["quarters"])
    log(f"[nport] 註冊基金完整持股：{nf}／{len(FUNDS)} 檔有資料、{site['n_quarters']} 季 → {dest}（{dest.stat().st_size / 1024:.0f} KB）")
    return site


# ───────────────────────── Markdown ─────────────────────────

def _pct(v, d=0):
    return "—" if v is None else f"{100 * v:.{d}f}%"


def _usd_s(v):
    if v is None:
        return "—"
    a = abs(v)
    s = "−" if v < 0 else ""
    return f"{s}${a / 1e9:.2f}B" if a >= 1e9 else f"{s}${a / 1e6:.0f}M"


def markdown(site):
    L = ["# 註冊基金完整持股（SEC N-PORT）", "", "**限制（先看）**", ""] + [f"- {t}" for t in site["limits"]] + [""]
    L += ["**口徑**", ""] + [f"- {v}" for v in site["rules"].values()] + [""]
    if not site["fetched"]:
        L += ["> 還沒抓：要先執行 `python3 -m gfd.nport --refresh`（需要聯絡方式）。下面只有基金清單。", ""]
    for i in site["institutions"]:
        L += [f"## {i['label']}", ""]
        if not i["funds"]:
            L += [f"這家沒有公開完整持股的美國註冊基金。{i['none_note']}", ""]
            continue
        L += ["| 基金 | 角色 | trust（CIK） | series | 狀態 | 依據 |", "|---|---|---|---|---|---|"]
        for f in i["funds"]:
            L.append(f"| {f['name']}（{f['ticker'] or '—'}） | {f['role']} | {f['trust']}（{f['trust_cik']}） | {f['series'] or '待解析'} | {f['status']} | {f['basis']} |")
        L.append("")
        for f in i["funds"]:
            qs = [q for q in f["quarters"] if not q.get("error")]
            if not qs:
                continue
            q = qs[-1]
            L += [f"### {f['name']}：{q['report']}（{q['acc']}，淨資產 {_usd_s(q['nav'])}，{len(qs)} 季）", "",
                  "| 市場 | 多（占淨資產） | 空（占淨資產） |", "|---|---|---|"]
            for k, zh in MARKETS + EXTRA:
                m = q["markets"][k]
                L.append(f"| {zh} | {_usd_s(m['long'])}（{_pct(m['long_pct'])}） | {_usd_s(m['short'])}（{_pct(m['short_pct'])}） |")
            if q["unconverted"]:
                L.append(f"\n缺匯率未換算 {q['unconverted']} 筆（不進比例）。")
            L += ["", "最大多：" + "；".join(f"{t['name']}（{t['label']}，{_pct(t['pct'], 1)}）" for t in q["top_long"][:5]),
                  "", "最大空：" + ("；".join(f"{t['name']}（{t['label']}，{_pct(t['pct'], 1)}）" for t in q["top_short"][:5]) or "沒有"),
                  "", "幣別淨曝險：" + ("、".join(f"{c['cur']} {_pct(c['pct'], 1)}" for c in q["currencies"][:8]) or "沒有"), ""]
        if i["family"]:
            fq = i["family"][-1]
            L += [f"**家級加總 {fq['q']}**（{fq['n_funds']} 檔、淨資產 {_usd_s(fq['nav'])}，名目相加）：" +
                  "、".join(f"{zh} 多 {_pct(fq['markets'][k]['long_pct'])}／空 {_pct(fq['markets'][k]['short_pct'])}" for k, zh in MARKETS), ""]
    return "\n".join(L) + "\n"


# ───────────────────────── 封閉自我測試 ─────────────────────────

def _h(name, cat, val, payoff="Long", cur="USD", rate=None, country="US", deriv="", debt="", pct=None, cond_cat=False):
    curx = f'<currencyConditional curCd="{cur}" exchangeRt="{rate}"/>' if rate else f"<curCd>{cur}</curCd>"
    catx = f'<assetConditional assetCat="{cat}" desc="x"/>' if cond_cat else f"<assetCat>{cat}</assetCat>"
    return (f"<invstOrSec><name>{name}</name><lei>N/A</lei><title>{name}</title><cusip>000000000</cusip><balance>1</balance><units>NC</units>"
            f"{curx}<valUSD>{val}</valUSD><pctVal>{pct or 0}</pctVal><payoffProfile>{payoff}</payoffProfile>{catx}<issuerCat>CORP</issuerCat>"
            f"<invCountry>{country}</invCountry>{debt}{('<derivativeInfo>' + deriv + '</derivativeInfo>') if deriv else ''}</invstOrSec>")


def fake_nport(series, name, report, nav, holdings, dv01=None):
    met = ""
    if dv01:
        met = "<curMetrics>" + "".join(f'<curMetric><curCd>{c}</curCd><intrstRtRiskdv01 period3Mon="0" period1Yr="{v / 2}" period5Yr="{v / 2}" period10Yr="0" period30Yr="0"/></curMetric>'
                                       for c, v in dv01.items()) + "</curMetrics>"
    return (f'<?xml version="1.0" encoding="UTF-8"?><edgarSubmission xmlns="http://www.sec.gov/edgar/nport" xmlns:com="http://www.sec.gov/edgar/common">'
            f"<headerData><submissionType>NPORT-P</submissionType><filerInfo><seriesClassInfo><seriesId>{series}</seriesId></seriesClassInfo></filerInfo></headerData>"
            f"<formData><genInfo><regName>Fake Trust</regName><regCik>0000000001</regCik><seriesName>{name}</seriesName><seriesId>{series}</seriesId>"
            f"<repPdEnd>2024-12-31</repPdEnd><repPdDate>{report}</repPdDate></genInfo>"
            f"<fundInfo><totAssets>{nav * 1.1}</totAssets><totLiabs>{nav * 0.1}</totLiabs><netAssets>{nav}</netAssets>{met}</fundInfo>"
            f"<invstOrSecs>{''.join(holdings)}</invstOrSecs></formData></edgarSubmission>").encode("utf-8")


def _fake_holdings(inverted=False):
    jr = (1 / 150) if inverted else 150                     # 日圓匯率：每 1 美元 150 日圓（inverted＝反過來寫）
    er = (1 / 0.9) if inverted else 0.9
    fut = lambda pay, n, c, ref: f'<futrDeriv derivCat="FUT"><descRefInstrmnt><otherRefInst><issueTitle>{ref}</issueTitle></otherRefInst></descRefInstrmnt><payOffProf>{pay}</payOffProf><expDate>2025-03-20</expDate><notionalAmt>{n}</notionalAmt><curCd>{c}</curCd><unrealizedAppr>0</unrealizedAppr></futrDeriv>'  # noqa: E731
    return [
        _h("Apple Inc", "EC", 50e6),
        _h("Toyota Motor", "EC", 20e6, cur="JPY", rate=jr, country="JP"),
        _h("Short Tesla", "EC", -10e6, payoff="Short"),
        _h("US Treasury 2034", "DBT", 100e6, debt="<debtSec><maturityDt>2034-12-31</maturityDt><couponKind>Fixed</couponKind></debtSec>", country="US"),
        _h("Bund 2029", "DBT", 30e6, cur="EUR", rate=er, country="DE", debt="<debtSec><maturityDt>2029-12-31</maturityDt></debtSec>"),
        _h("Money Market", "STIV", 40e6),
        # 期貨：日經（日圓計價，名目 30 億日圓＝2,000 萬美元）多；10 年美債 空 8,000 萬；原油 多 1,500 萬；JPY 期貨（美元計價）空 500 萬
        _h("NIKKEI 225 FUT", "DE", 0.1e6, cur="JPY", rate=jr, country="JP", deriv=fut("Long", 3e9, "JPY", "Nikkei 225")),
        _h("US 10YR NOTE FUT", "DIR", -0.2e6, deriv=fut("Short", -80e6, "USD", "10-Year T-Note")),
        _h("WTI CRUDE FUT", "DCO", 0.3e6, deriv=fut("Long", 15e6, "USD", "WTI Crude Oil")),
        _h("JAPANESE YEN FUT", "DFE", 0.0, deriv=fut("Short", -5e6, "USD", "Japanese Yen Currency Futures")),
        # 外匯遠期兩腳：買 EUR 900 萬／賣 USD 1,000 萬；買 USD 1,000 萬／賣 JPY 15 億；交叉 買 GBP 400 萬／賣 EUR 450 萬（GBP 匯率只能從另一腳推）
        _h("FWD EUR/USD", "DFE", 0.1e6, payoff="N/A", deriv='<fwdDeriv derivCat="FWD"><amtCurSold>10000000</amtCurSold><curSold>USD</curSold><amtCurPur>9000000</amtCurPur><curPur>EUR</curPur><settlementDt>2025-01-15</settlementDt></fwdDeriv>'),
        _h("FWD USD/JPY", "DFE", 0.1e6, payoff="N/A", deriv='<fwdDeriv derivCat="FWD"><amtCurSold>1500000000</amtCurSold><curSold>JPY</curSold><amtCurPur>10000000</amtCurPur><curPur>USD</curPur><settlementDt>2025-01-15</settlementDt></fwdDeriv>'),
        _h("FWD GBP/EUR", "DFE", 0.0, payoff="N/A", deriv='<fwdDeriv derivCat="FWD"><amtCurSold>4500000</amtCurSold><curSold>EUR</curSold><amtCurPur>4000000</amtCurPur><curPur>GBP</curPur><settlementDt>2025-01-15</settlementDt></fwdDeriv>'),
        # 利率交換：收固定（多債券）名目 5,000 萬；股票總報酬交換 Short 名目 1,200 萬
        _h("IRS receive fixed", "DIR", 0.5e6, payoff="N/A", deriv='<swapDeriv derivCat="SWP"><fixedRecDesc curCd="USD" fixedOrFloating="Fixed" fixedRt="4" amount="0"/><floatingPmntDesc curCd="USD" fixedOrFloating="Floating" floatingRtIndex="SOFR" amount="0"/><notionalAmt>50000000</notionalAmt><curCd>USD</curCd></swapDeriv>'),
        _h("TRS on index", "DE", -0.2e6, payoff="Short", deriv='<swapDeriv derivCat="SWP"><otherRecDesc fixedOrFloating="Other"/><notionalAmt>12000000</notionalAmt><curCd>USD</curCd></swapDeriv>'),
        # 選擇權：買進 S&P 賣權 1,000 口 × 4,000 × |−0.5| ＝ 200 萬（空）
        _h("SPX PUT", "DE", 0.3e6, deriv='<optionSwaptionWarrantDeriv derivCat="OPT"><putOrCall>Put</putOrCall><writtenOrPur>Purchased</writtenOrPur><shareNo>1000</shareNo><exercisePrice>4000</exercisePrice><exercisePriceCurCd>USD</exercisePriceCurCd><delta>-0.5</delta></optionSwaptionWarrantDeriv>'),
        # 沒有匯率的幣別（BRL 期貨）→ 未換算
        _h("BOVESPA FUT", "DE", 0.0, cur="BRL", deriv=fut("Long", 1e6, "BRL", "Bovespa")),
        # assetConditional 寫法
        _h("Weird other", "OTHER", 1e6, cond_cat=True),
    ]


def selftest():
    ok = True

    def chk(cond, msg):
        nonlocal ok
        print(("  ok  " if cond else "  FAIL ") + msg)
        ok = ok and bool(cond)

    os.environ[SEAL_ENV] = "1"
    import urllib.request
    real = urllib.request.urlopen

    def no_net(*a, **k):
        raise AssertionError("selftest 不准連網")
    urllib.request.urlopen = no_net
    try:
        nav = 400e6
        for inv in (False, True):
            p = parse_nport(fake_nport("S000000001", "Fake Fund", "2024-12-31", nav, _fake_holdings(inv), dv01={"USD": -60000, "EUR": -10000}))
            tag = "（匯率反寫）" if inv else ""
            q = summarize_filing(p, "0000000000-24-000001", "2025-02-20")
            m = q["markets"]
            close = lambda a, b, tol=1: a is not None and abs(a - b) <= tol   # noqa: E731
            chk(p["series"] == "S000000001" and p["name"] == "Fake Fund" and p["nav"] == nav, f"表頭 series／名稱／淨資產{tag}")
            chk(len(p["holdings"]) == 18, f"18 筆持股都讀到{tag}（{len(p['holdings'])}）")
            # 股票：多＝Apple 50M + Toyota 20M + 日經期貨 30 億/150＝20M ＋ BOVESPA 未換算不算；空＝Tesla 10M + TRS 12M + SPX 賣權 2M
            chk(close(m["equity"]["long"], 90e6), f"股票多 90M（股票＋日圓計價期貨換美元）{tag}：{m['equity']['long']}")
            chk(close(m["equity"]["short"], 24e6), f"股票空 24M（空單＋總報酬交換 Short＋買進賣權×delta）{tag}：{m['equity']['short']}")
            # 債券：多＝UST 100M + Bund 30M + 收固定交換 50M；空＝10 年期貨 80M
            chk(close(m["bond"]["long"], 180e6) and close(m["bond"]["short"], 80e6), f"債券多 180M／空 80M（含利率交換、期貨）{tag}：{m['bond']}")
            chk(close(m["commodity"]["long"], 15e6) and m["commodity"]["short"] == 0, f"商品多 15M{tag}")
            # 外匯：多＝EUR 10M（900 萬歐元 / 0.9）+ GBP 4.5M/0.9＝5M（另一腳推）；空＝JPY 10M + EUR 5M + JPY 期貨 5M
            chk(close(m["fx"]["long"], 15e6, 2) and close(m["fx"]["short"], 20e6, 2), f"外匯遠期兩腳＋外匯期貨：多 15M／空 20M{tag}：{m['fx']}")
            chk(close(m["cash"]["long"], 40e6) and close(m["other"]["long"], 1e6), f"現金類與 assetConditional 其他{tag}")
            chk(q["unconverted"] == 1 and q["rates_inverted"] == inv, f"缺匯率 1 筆未換算、匯率反寫偵測＝{inv}")
            chk(close(m["bond"]["long_pct"], 0.45, 1e-4), f"占淨資產比 180M/400M＝45%{tag}")
            cur = {c["cur"]: c["net"] for c in q["currencies"]}
            # JPY：Toyota +20M、日經期貨不算（非外匯）、賣 JPY 遠期 −10M、JPY 期貨 −5M ＝ +5M；EUR：Bund +30M + 遠期 +10M − 5M ＝ 35M；GBP +5M
            chk(close(cur.get("JPY"), 5e6, 2) and close(cur.get("EUR"), 35e6, 2) and close(cur.get("GBP"), 5e6, 2) and "USD" not in cur,
                f"幣別淨曝險 JPY +5M、EUR +35M、GBP +5M{tag}：{cur}")
            chk(q["top_long"][0]["name"] == "US Treasury 2034" and q["top_short"][0]["name"] == "10-Year T-Note（2025-03 到期）"
                and q["top_short"][0]["venue"] == "US 10YR NOTE FUT", f"最大多／空（衍生品用標的名稱＋到期月，name 欄當副標）{tag}：{q['top_short'][0]}")
            b = q["bonds"]
            chk(b["countries"][0]["country"] == "US" and abs(b["countries"][0]["share"] - 100 / 130) < 1e-3, f"債券國家分布{tag}")
            chk(b["maturity_years"] and abs(b["maturity_years"] - (100 * 10.0 + 30 * 5.0) / 130) < 0.02, f"到期年數市值加權{tag}：{b['maturity_years']}")
            chk(b["dv01"] == -70000 and abs(b["duration_from_dv01"] - 1.75) < 1e-6 and b["dur_side"] == "淨多" and not b["dv01_sign_mismatch"],
                f"DV01 加總、保留正負號（負 DV01＝淨多存續期間）{tag}")
        # 名稱是 "N/A"：用 descRefInstrmnt 的 issueTitle；name／title 都 N/A 時用標的名稱；美元指數期貨另列、不算外匯多空
        gas = ('<futrDeriv derivCat="FUT"><counterparties><counterpartyName>ICE Clear Europe</counterpartyName></counterparties><payOffProf>Long</payOffProf>'
               '<descRefInstrmnt><otherRefInst><issuerName>N/A</issuerName><issueTitle>Gasoil</issueTitle></otherRefInst></descRefInstrmnt>'
               '<expDate>2026-07-31</expDate><notionalAmt>3000000</notionalAmt><curCd>USD</curCd></futrDeriv>')
        dx = ('<futrDeriv derivCat="FUT"><payOffProf>Long</payOffProf><descRefInstrmnt><indexBasketInfo><indexName>NYBOT FINEX U.S. Dollar Index Futures</indexName>'
              '</indexBasketInfo></descRefInstrmnt><expDate>2026-09-14</expDate><notionalAmt>7000000</notionalAmt><curCd>USD</curCd></futrDeriv>')
        aud = ('<futrDeriv derivCat="FUT"><payOffProf>Short</payOffProf><descRefInstrmnt><indexBasketInfo><indexName>CME Australian Dollar Currency Futures</indexName>'
               '</indexBasketInfo></descRefInstrmnt><expDate>2026-09-14</expDate><notionalAmt>-2000000</notionalAmt><curCd>USD</curCd></futrDeriv>')
        hs = [_h(" n/a ", "DCO", 0, deriv=gas), _h("ICE Futures U.S.", "DFE", 0, deriv=dx), _h("Chicago Mercantile Exchange", "DFE", 0, deriv=aud),
              _h("N/A", "DBT", 5e6).replace("<title>N/A</title>", "<title>Bund 2030</title>")]
        q2 = summarize_filing(parse_nport(fake_nport("S2", "x", "2026-06-30", 100e6, hs)), "a", "b")
        names = [t["name"] for t in q2["top_long"]] + [t["name"] for t in q2["top_short"]]
        chk("Gasoil（2026-07 到期）" in names and "Bund 2030" in names and not any(n.strip().upper() == "N/A" or "Exchange" in n or n.startswith("ICE ") for n in names),
            f"名稱 N/A 當空值、交易所名稱不當主名稱：{names}")
        chk(next(t for t in q2["top_short"] if "Australian" in t["name"])["venue"] == "Chicago Mercantile Exchange", "交易所名稱留作副標")
        m2 = q2["markets"]
        chk(m2["usdx"]["long"] == 7e6 and m2["fx"]["long"] == 0 and m2["fx"]["short"] == 2e6 and {c["cur"] for c in q2["currencies"]} == {"AUD"},
            f"美元指數期貨另列、不算外匯多、不進幣別：usdx {m2['usdx']}、fx {m2['fx']}、幣別 {q2['currencies']}")
        # 家級預設季：A 有 Q1～Q3（ETF 8-31 結算）、B 只到 Q2（6-30）、C 2020 年就停止申報 → 預設 Q2、C 不算現有
        mkq = lambda n, rep: dict(q=_qkey(rep), report=rep, nav=1e8, currencies=[], markets={k: dict(long=0, short=0) for k, _ in MARKETS + EXTRA})   # noqa: E731
        qbf = {"A": [mkq("A", "2026-02-28"), mkq("A", "2026-05-31"), mkq("A", "2026-08-31")], "B": [mkq("B", "2026-03-31"), mkq("B", "2026-06-30")],
               "C": [mkq("C", "2020-09-30")]}
        act, stp = fund_activity(qbf)
        fam = family(qbf)
        chk(sorted(act) == ["A", "B"] and stp == {"C": "2020Q3"}, f"已停止申報的基金不算現有：{act} {stp}")
        chk(default_quarter(fam, act) == "2026Q2" and next(f for f in fam if f["q"] == "2026Q2")["n_funds"] == 2,
            "家級預設季＝所有現有基金都有資料的最近一季（5-31 與 6-30 都算 Q2；最新 Q3 只有 A）")
        # 選擇權方向：賣出買權＝空、賣出賣權＝多
        hs = [_h("C", "DE", 0, deriv='<optionSwaptionWarrantDeriv derivCat="OPT"><putOrCall>Call</putOrCall><writtenOrPur>Written</writtenOrPur><shareNo>10</shareNo><exercisePrice>100</exercisePrice></optionSwaptionWarrantDeriv>'),
              _h("P", "DE", 0, deriv='<optionSwaptionWarrantDeriv derivCat="OPT"><putOrCall>Put</putOrCall><writtenOrPur>Written</writtenOrPur><shareNo>10</shareNo><exercisePrice>100</exercisePrice></optionSwaptionWarrantDeriv>')]
        rows, _, _ = exposures(parse_nport(fake_nport("S1", "x", "2024-03-31", 1e6, hs)))
        chk([r["side"] for r in rows] == ["short", "long"], "賣出買權＝空、賣出賣權＝多")
        chk(_qkey("2024-12-31") == "2024Q4" and _qkey("2025-02-28") == "2025Q1", "季別")
        chk(name_ok(FUNDS[0], "AQR Managed Futures Strategy Fund") and not name_ok(FUNDS[0], "AQR Managed Futures Strategy HV Fund"), "名稱核對（HV 不能誤配）")
        atom = ('<feed><entry><content type="text/xml"><accession-number>0001752724-24-113466</accession-number><filing-date>2024-05-24</filing-date>'
                '<filing-type>NPORT-P</filing-type></content></entry><entry><content><accession-number>0001752724-24-000001</accession-number>'
                '<filing-date>2024-01-02</filing-date><filing-type>497K</filing-type></content></entry></feed>')
        chk(parse_atom(atom) == [dict(acc="0001752724-24-113466", filed="2024-05-24", form="NPORT-P")], "atom 只留 NPORT-P")
        chk(name_ok(dict(name="X", aliases=["State Street Bridgewater All Weather ETF"]), "State Street(R) Bridgewater(R) All Weather(R) ETF"), "商標符號 (R) 不影響名稱核對")
        chk(not name_ok(dict(name="AQR Managed Futures Strategy Fund"), "AQR Managed Futures Strategy HV Fund"), "HV 仍然對不上")
        # 端到端：假 SEC（Fetcher 的 opener 換成假的）→ 快取 → site；HV 的 series 回傳主基金的表頭 → 名稱對不上、不收
        with tempfile.TemporaryDirectory() as td:
            raw, out = pathlib.Path(td) / "raw", pathlib.Path(td) / "out"
            docs = {
                "0000000001-24-000010": fake_nport("S000027214", "AQR Managed Futures Strategy Fund", "2024-12-31", nav, _fake_holdings()),
                "0000000001-24-000009": fake_nport("S000027214", "AQR Managed Futures Strategy Fund", "2024-09-30", nav, _fake_holdings()),
                "0000000001-24-000011": fake_nport("S000027214", "AQR Managed Futures Strategy Fund", "2024-12-31", nav * 2, _fake_holdings()),  # 同期修正版（較晚申報）
                "0000000001-24-000020": fake_nport("S000027214", "AQR Managed Futures Strategy Fund", "2024-12-31", nav, _fake_holdings()),
            }
            atoms = {"S000027214": [("0000000001-24-000009", "2024-11-25"), ("0000000001-24-000010", "2025-02-20"), ("0000000001-24-000011", "2025-03-01")],
                     "S000041117": [("0000000001-24-000020", "2025-02-20")]}
            seen = []

            class Resp:
                def __init__(self, b):
                    self.b, self.headers = b, {}

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

                def read(self):
                    return self.b

            def opener(req, timeout=None):
                url = req.full_url
                seen.append((url, req.get_header("User-agent")))
                m = re.search(r"CIK=(S\d+)", url)
                if m:
                    ents = "".join(f"<entry><content><accession-number>{a}</accession-number><filing-date>{d}</filing-date><filing-type>NPORT-P</filing-type></content></entry>"
                                   for a, d in atoms.get(m.group(1), []))
                    return Resp(f"<feed>{ents}</feed>".encode())
                m = re.search(r"/(\d{18})/primary_doc\.xml$", url)
                if m:
                    acc = f"{m.group(1)[:10]}-{m.group(1)[10:12]}-{m.group(1)[12:]}"
                    if acc in docs:
                        return Resp(docs[acc])
                if url.endswith("company_tickers_mf.json"):
                    return Resp(json.dumps(dict(fields=["cik", "seriesId", "classId", "symbol"], data=[])).encode())
                if "/submissions/" in url:
                    return Resp(json.dumps(dict(cik="1", name="x", filings=dict(recent=dict(form=[], filingDate=[], accessionNumber=[], reportDate=[]), files=[]))).encode())
                import urllib.error
                raise urllib.error.HTTPError(url, 404, "nf", {}, None)
            secret = "selftest-person@example.org"
            fx = I13.Fetcher(gap=0, opener=opener, log=lambda *a: None, ua=I13.user_agent(secret), sleep=lambda s: None)
            logs = []
            st = refresh(raw=raw, log=logs.append, fetcher=fx, only=["aqr"])
            chk(all(u.startswith(("https://www.sec.gov/", "https://data.sec.gov/")) for u, _ in seen), f"只連 SEC（{len(seen)} 次）")
            chk(all(secret in (ua or "") for _, ua in seen), "User-Agent 帶聯絡方式（只送 SEC）")
            chk(any("HV" in r for r in st["rejected"]), "HV 的 series 表頭名稱對不上 → 不收")
            site = build(log=logs.append, raw=raw, out=out)
            text = (out / "site.json").read_text(encoding="utf-8")
            chk(secret not in text and secret not in "\n".join(map(str, logs)) and secret not in (raw / "fetch_status.json").read_text(encoding="utf-8"),
                "聯絡方式不在 site.json／log／狀態檔")
            A = next(i for i in site["institutions"] if i["key"] == "aqr")
            mf = next(f for f in A["funds"] if f["name"] == "AQR Managed Futures Strategy Fund")
            chk([q["q"] for q in mf["quarters"]] == ["2024Q3", "2024Q4"] and mf["quarters"][-1]["acc"] == "0000000001-24-000011",
                f"每季一份、同期取較晚申報的修正版：{[(q['q'], q['acc']) for q in mf['quarters']]}")
            chk(A["family"] and A["family"][-1]["nav"] == 2 * nav and A["family"][-1]["n_funds"] == 1, "家級加總")
            hv = next(f for f in A["funds"] if f["name"] == "AQR Managed Futures Strategy HV Fund")
            chk(not hv["quarters"] and not hv["verified"], "未核對的基金不出數字")
            ts = next(i for i in site["institutions"] if i["key"] == "twosigma")
            chk(not ts["funds"] and "Blackstone" in ts["none_note"], "沒有基金的機構有一句原因")
            chk("# 註冊基金完整持股" in markdown(site), "--md 可產出")
            # 沒有聯絡方式 → 停下
            try:
                os.environ.pop(I13.CONTACT_ENV, None)
                saved = I13.CONTACT_FILE
                I13.CONTACT_FILE = pathlib.Path(td) / "none.txt"
                refresh(raw=raw, log=lambda *a: None)
                chk(False, "沒有聯絡方式要停下")
            except NoContact:
                chk(True, "沒有聯絡方式 → NoContact 停下")
            finally:
                I13.CONTACT_FILE = saved
    finally:
        urllib.request.urlopen = real
    print("selftest:", "OK" if ok else "FAILED")
    return ok


def fake_site():
    """網頁測試用：假申報做出的 site（tests/test_nport_section.py）。不連網、不寫檔。"""
    with tempfile.TemporaryDirectory() as td:
        raw = pathlib.Path(td)
        index, atoms = {}, {}
        funds = [("S000027214", "AQR Managed Futures Strategy Fund", "0001444822"), ("S000041117", "AQR Managed Futures Strategy HV Fund", "0001444822"),
                 ("S000089966", "SPDR Bridgewater All Weather ETF", "0001516212")]
        for k, (s, name, cik) in enumerate(funds):
            lst = []
            for j, rep in enumerate(["2023-12-31", "2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31"]):
                acc = f"00000000{k}{j}-24-0000{j}{k}"
                _atomic(_doc_path(raw, cik, acc), gzip.compress(fake_nport(s, name, rep, 400e6 * (1 + 0.1 * j) * (1 + k), _fake_holdings(k == 1))))
                index[acc] = dict(series=s, name=name, report=rep)
                lst.append(f"<entry><content><accession-number>{acc}</accession-number><filing-date>{rep[:8]}28</filing-date><filing-type>NPORT-P</filing-type></content></entry>")
            atoms[s] = "<feed>" + "".join(lst) + "</feed>"
            _atomic(_series_list_path(raw, s), atoms[s])
        _atomic(raw / "series_index.json", json.dumps(index))
        _atomic(raw / "resolved.json", json.dumps({n: s for s, n, _ in funds}))
        _atomic(raw / "fetch_status.json", json.dumps(dict(at="2026-11-23T00:00:00", requests=0)))
        return make_site(raw)


def main(argv=None):
    ap = argparse.ArgumentParser(description="註冊基金完整持股（SEC N-PORT）")
    ap.add_argument("--refresh", action="store_true", help="連 SEC 抓 N-PORT（手動，需要聯絡方式）")
    ap.add_argument("--only", nargs="*", help="只抓這些機構 key 或基金名稱")
    ap.add_argument("--plan", action="store_true", help="不連網：預估 --refresh 的請求數")
    ap.add_argument("--md", action="store_true", help="印出給團隊的文字摘要（Markdown）")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--fake-site", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.selftest:
        return 0 if selftest() else 1
    if a.fake_site:
        sys.stdout.write(json.dumps(fake_site(), ensure_ascii=False))
        return 0
    if a.plan:
        P = plan()
        for r in P["rows"]:
            print(f"  {r['fund']:<52} {r['series']:<12} 已快取 {r['cached']:>3}  還要抓約 {r['need']:>3}")
        print(f"預估 {P['requests']} 次請求（約 {P['minutes']} 分鐘；依名稱掃描的 trust：{P['scan_trusts']}）")
        return 0
    if a.md:
        sys.stdout.write(markdown(make_site()))
        return 0
    if a.refresh:
        try:
            refresh(only=a.only)
        except NoContact as e:
            print(f"[nport] 停下：{e}")
            return 2
        except I13.Refused as e:
            print(I13.scrub(f"[nport] 停下：{e}"))
            return 2
        build()
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
