"""四大市場熱錢部位（2026-11-21）：CFTC 持倉報告（Commitments of Traders）2006-06 起的週資料。

為什麼用這份資料：研究焦點從單一市場價格轉向「熱錢如何在外匯、債券、股票、商品四大市場間移動」；13F 只反映股票部位。
CFTC 持倉報告是唯一公開、免費、20 年、四大市場都有的「投機資金部位」資料：
- Traders in Financial Futures（TFF，金融期貨）：Leveraged Funds（對沖基金／CTA）與 Asset Manager（資產管理）在外匯、美債、股價指數期貨的多空。
- Disaggregated（分類報告，商品）：Managed Money（管理資金＝CTA／商品基金）在能源、金屬、農產品期貨的多空。

限制（網頁與 --md 常駐，不收進點開）：
- 只有美國掛牌期貨（不含遠期外匯、現貨債、OTC 交換）；是「類別」不是個別機構（看不到單一基金的部位）。
- 部位是每週二的數字、通常週五下午（美東）才公布，晚 3 天；事件研究一律從公布之後起算（見 entry_day）。
- 期貨部位常是避險的另一腳：Leveraged Funds 的美債空單很大部分是「現貨多＋期貨空」的基差交易，不是看空美債。

資料來源（只連 www.cftc.gov，歷史壓縮檔，Futures-only）：
  金融期貨  fin_fut_txt_2006_2016.zip（2006-06～2016）＋ fut_fin_txt_YYYY.zip（2017 起每年一檔）
  分類報告  fut_disagg_txt_hist_2006_2016.zip ＋ fut_disagg_txt_YYYY.zip（2017 起）
  檔名 2026-11-21 由 https://www.cftc.gov/MarketReports/CommitmentsofTraders/HistoricalCompressed/index.htm 確認。
  首次回補 2×(1＋2026−2017＋1)＝22 次請求；兩次請求的開始時間至少相隔 MIN_GAP 秒；原始 zip 逐位元組快取在 data/raw/cot/，
  已有的不重抓（當年度檔每週更新，日常最多重抓 2 檔：週五美東公布後、而且快取裡還沒有最新一週才抓）。每次請求記在 requests.jsonl。

2026-12-06（規格 Z）：每週淨部位另外換算成金額（億美元）＝淨口數 × 合約規模 × 部位日的價格，見 gfd/cot_usd.py；
  site.json 只加鍵（weekly.usd、long.weekly.usd、now[].usd、usd），既有鍵的值不變。價格另有 7 個 Yahoo 代碼的快取 data/raw/cot/usd_px.json。

python3 -m gfd.cot --backfill     首次回補（手動）
python3 -m gfd.cot --build        離線重算 data/cot/site.json（只讀快取，不連任何網站；價格快取用 python3 -m gfd.cot_usd --fetch 補）
python3 -m gfd.cot --md           團隊摘要（Markdown）：分類與標的清單、危機段撤退表、檢定結果、現在的熱度
python3 -m gfd.cot --selftest     封閉自我測試（合成資料，不連網、不寫正式 data/）
python3 -m gfd.cot --leakcheck    真實資料的偷看檢查（改掉某一週之後的資料，那週以前的百分位、z、合成一位元都不變）
python3 -m gfd.cot --check 2020-03-17 099741   抽查一週一個標的：原始檔那一列的欄位 vs 整理後的數字
"""
import argparse
import bisect
import csv
import datetime as dt
import hashlib
import io
import json
import math
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request
import zipfile

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
CACHE = RAW / "cot"
OUT_DIR = ROOT / "data" / "cot"
BASE = "https://www.cftc.gov/files/dea/history/"
UA = "global-flow-dashboard research tool"     # 通用名稱，不放任何人的聯絡資訊
MIN_GAP = 2.1                                   # 規格：每 2 秒最多 1 次，多留一點
TPE = dt.timezone(dt.timedelta(hours=8))
FIRST_YEAR_SPLIT = 2017                         # 2017 起每年一檔
UPDATE_MAX = 3                                  # 日常更新每次最多幾次請求（金融＋分類＋舊口徑的當年度檔；舊口徑 2026-11-26 起）
RETRY_HOURS = 20                                # 同一個當年度檔失敗或還沒更新：20 小時內不再問
BLOCK_FILE = "blocked.json"
BLOCK_COOLDOWN_H = 24


def files_for(year_now):
    """[(種類, 檔名)]：fin＝金融期貨（TFF）、dis＝分類報告（Disaggregated）。"""
    out = [("fin", "fin_fut_txt_2006_2016.zip"), ("dis", "fut_disagg_txt_hist_2006_2016.zip")]
    for y in range(FIRST_YEAR_SPLIT, year_now + 1):
        out += [("fin", f"fut_fin_txt_{y}.zip"), ("dis", f"fut_disagg_txt_{y}.zip")]
    return out


class Blocked(RuntimeError):
    """CFTC 回 401／403／429 或不是 zip（封鎖頁）：整批停下。"""


class LimitReached(RuntimeError):
    """這次的請求數用完了。"""


def _real_get(url, timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, (e.read() or b"")


class Fetcher:
    """get(name)：快取有就不連網（force＝當年度檔要重抓）。getter／sleep／clock／wall 可注入（selftest 用假 CFTC）。"""

    def __init__(self, cache=CACHE, getter=None, sleep=time.sleep, clock=time.monotonic, wall=None, max_requests=None, log=print):
        self.cache = pathlib.Path(cache)
        self.getter = getter or _real_get
        self.sleep, self.clock = sleep, clock
        self.wall = wall or (lambda: dt.datetime.now(TPE))
        self.max_requests = max_requests
        self.log = log
        self.n = 0
        self.last = None

    def path(self, name):
        return self.cache / name

    def blocked_recently(self):
        try:
            at = dt.datetime.fromisoformat(json.loads((self.cache / BLOCK_FILE).read_text(encoding="utf-8"))["at"])
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return at if (self.wall() - at).total_seconds() < BLOCK_COOLDOWN_H * 3600 else None

    def get(self, name, force=False):
        p = self.path(name)
        if p.exists() and not force:
            return p.read_bytes()
        at = self.blocked_recently()
        if at is not None:
            raise Blocked(f"{at:%m-%d %H:%M} 被 CFTC 擋過，{BLOCK_COOLDOWN_H} 小時內不再送請求（確認沒事後刪掉 {self.cache / BLOCK_FILE}）")
        if self.max_requests is not None and self.n >= self.max_requests:
            raise LimitReached("達到這次的請求上限")
        if self.last is not None:
            gap = self.clock() - self.last
            if gap < MIN_GAP:
                self.sleep(MIN_GAP - gap)
        url = BASE + name
        self.last = self.clock()
        self.n += 1
        err = None
        status, body = 0, b""
        try:
            status, body = self.getter(url)
            if status in (401, 403, 429):
                raise Blocked(f"CFTC 回 HTTP {status}（疑似被擋），停下")
            if status != 200:
                raise RuntimeError(f"CFTC 回 HTTP {status}")
            if body[:2] != b"PK":
                raise Blocked(f"CFTC 回的不是 zip（疑似封鎖頁）：{body[:80]!r}")
            zipfile.ZipFile(io.BytesIO(body)).testzip()
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            err = RuntimeError(f"連線失敗：{e!r}")
        except Exception as e:  # noqa: BLE001
            err = e
        self._logreq(url, status, len(body), err)
        if isinstance(err, Blocked):
            try:
                self.cache.mkdir(parents=True, exist_ok=True)
                (self.cache / BLOCK_FILE).write_text(json.dumps(dict(at=self.wall().isoformat(timespec="seconds"), url=url, why=str(err)),
                                                                ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
        if err is not None:
            raise err
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_bytes(body)              # 原始 zip 逐位元組保存（抽查對照用）
        tmp.replace(p)
        return body

    def _logreq(self, url, status, size, err):
        try:
            self.cache.mkdir(parents=True, exist_ok=True)
            with open(self.cache / "requests.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(dict(at=self.wall().isoformat(timespec="seconds"), url=url, http=status, bytes=size,
                                        err=repr(err) if err else None), ensure_ascii=False) + "\n")
        except OSError:
            pass


def backfill(log=print, fetcher=None, now=None):
    now = now or dt.datetime.now(TPE)
    fx = fetcher or Fetcher(log=log)
    from . import cot_long as CL
    allf = files_for(now.year) + CL.legacy_files(now.year)
    need = [(k, n) for k, n in allf if not fx.path(n).exists()]
    log(f"[cot] 回補：{len(allf)} 個檔、還缺 {len(need)} 個（預計 {len(need)} 次請求、約 {len(need) * MIN_GAP:.0f} 秒以上）")
    for k, n in need:
        b = fx.get(n)
        log(f"[cot]   {n}  {len(b) / 1024:.0f} KB")
    return fx.n


# ───────────────────────── 四大市場標的清單（寫死；代碼 2026-11-21 由原始檔逐一確認） ─────────────────────────
# 每個標的：id、市場、名稱、報告（fin＝金融期貨 TFF，用 Leveraged Funds；dis＝分類報告，用 Managed Money）、
# CFTC 合約代碼（legs＝[(代碼, 起, 迄)]，換代碼的接起來）、合成方向 orient（+1＝多單算「熱錢流入這個市場」的方向）、
# 檢定用的價格 px（None＝系統沒有這個價格，不做檢定並寫明）。
MARKETS = [("fx", "外匯"), ("bond", "債券"), ("equity", "股票"), ("commodity", "商品")]
MARKET_NAME = dict(MARKETS)
MARKET_DIR = {
    "fx": "做多外幣（＝做空美元）為正；美元指數的部位反過來算",
    "bond": "做多美債期貨（賭殖利率下跌）為正",
    "equity": "做多股價指數期貨為正；VIX 期貨反過來算（做多 VIX＝避險）",
    "commodity": "做多商品期貨為正",
}
# px：(來源, 代碼, 方向, 單位, 說明)。來源 d＝data/raw/daily_cascade.json 日收盤、t＝daily_targets.json（含息還原）、
# w＝data/raw/detail.json 的週收盤（只有近 15 年）。方向 −1＝報價和合約反向（美元/日圓報價 vs 日圓期貨）；
# 單位 bp＝殖利率，報酬改成「−殖利率變動」（期貨價格方向，殖利率跌＝正）。
INSTRUMENTS = [
    dict(id="eur", m="fx", name="歐元", rep="fin", legs=[("099741", None, None)], orient=1, px=("w", "fx_eurusd", 1, "%", "Yahoo EURUSD=X 週收盤（2011-11 起）")),
    dict(id="jpy", m="fx", name="日圓", rep="fin", legs=[("097741", None, None)], orient=1, px=("d", "JPY=X", -1, "%", "Yahoo 美元/日圓（反過來＝日圓兌美元）")),
    dict(id="gbp", m="fx", name="英鎊", rep="fin", legs=[("096742", None, None)], orient=1, px=("w", "fx_gbpusd", 1, "%", "Yahoo GBPUSD=X 週收盤（2011-11 起）")),
    dict(id="chf", m="fx", name="瑞郎", rep="fin", legs=[("092741", None, None)], orient=1, px=None),
    dict(id="aud", m="fx", name="澳幣", rep="fin", legs=[("232741", None, None)], orient=1, px=("w", "fx_audusd", 1, "%", "Yahoo AUDUSD=X 週收盤（2011-11 起）")),
    dict(id="cad", m="fx", name="加幣", rep="fin", legs=[("090741", None, None)], orient=1, px=None),
    dict(id="mxn", m="fx", name="墨西哥披索", rep="fin", legs=[("095741", None, None)], orient=1, px=None),
    dict(id="dxy", m="fx", name="美元指數", rep="fin", legs=[("098662", None, None)], orient=-1, px=("d", "DX-Y.NYB", 1, "%", "Yahoo DX-Y.NYB")),
    dict(id="ust2", m="bond", name="2 年美債", rep="fin", legs=[("042601", None, None)], orient=1, px=None),
    dict(id="ust5", m="bond", name="5 年美債", rep="fin", legs=[("044601", None, None)], orient=1, px=("w", "b_us5y", 1, "bp", "Yahoo ^FVX 5 年殖利率週收盤（−變動；2011-11 起）")),
    dict(id="ust10", m="bond", name="10 年美債", rep="fin", legs=[("043602", None, None)], orient=1, px=("d", "^TNX", 1, "bp", "Yahoo ^TNX 10 年殖利率（−變動）")),
    dict(id="tbond", m="bond", name="美債 Bond（15 年以上）", rep="fin", legs=[("020601", None, None)], orient=1, px=("t", "TLT", 1, "%", "TLT 含息還原收盤")),
    dict(id="ultra", m="bond", name="Ultra Bond（25 年以上）", rep="fin", legs=[("020604", None, None)], orient=1, px=("t", "TLT", 1, "%", "TLT 含息還原收盤")),
    dict(id="ff", m="bond", name="30 天聯邦基金", rep="fin", legs=[("045601", None, None)], orient=1, px=("d", "^IRX", 1, "bp", "Yahoo ^IRX 3 個月國庫券殖利率（−變動；代理）")),
    dict(id="es", m="equity", name="E-mini S&P 500", rep="fin", legs=[("13874A", None, None)], orient=1, px=("d", "^GSPC", 1, "%", "Yahoo ^GSPC")),
    dict(id="nq", m="equity", name="E-mini 那斯達克 100", rep="fin", legs=[("209742", None, None)], orient=1, px=("d", "^NDX", 1, "%", "Yahoo ^NDX")),
    dict(id="rty", m="equity", name="E-mini 羅素 2000", rep="fin",
         legs=[("239742", None, "2008-09-09"), ("23977A", "2008-09-16", "2017-09-05"), ("239742", "2017-09-12", None)], orient=1, px=None),
    dict(id="nk", m="equity", name="日經 225（日圓計價）", rep="fin", legs=[("240743", None, None)], orient=1, px=("d", "^N225", 1, "%", "Yahoo ^N225")),
    dict(id="vix", m="equity", name="VIX 期貨", rep="fin", legs=[("1170E1", None, None)], orient=-1, px=("d", "^VIX", 1, "%", "Yahoo ^VIX 現貨指數（代理，期貨有轉倉成本）")),
    dict(id="wti", m="commodity", name="WTI 原油", rep="dis", legs=[("067651", None, None)], orient=1, px=("d", "CL=F", 1, "%", "Yahoo CL=F 近月連續")),
    dict(id="ng", m="commodity", name="天然氣", rep="dis", legs=[("023651", None, None)], orient=1, px=("d", "NG=F", 1, "%", "Yahoo NG=F 近月連續")),
    dict(id="gold", m="commodity", name="黃金", rep="dis", legs=[("088691", None, None)], orient=1, px=("d", "GC=F", 1, "%", "Yahoo GC=F 近月連續")),
    dict(id="silver", m="commodity", name="白銀", rep="dis", legs=[("084691", None, None)], orient=1, px=("d", "SI=F", 1, "%", "Yahoo SI=F 近月連續")),
    dict(id="copper", m="commodity", name="銅", rep="dis", legs=[("085692", None, None)], orient=1, px=("d", "HG=F", 1, "%", "Yahoo HG=F 近月連續")),
    dict(id="corn", m="commodity", name="玉米", rep="dis", legs=[("002602", None, None)], orient=1, px=("d", "ZC=F", 1, "%", "Yahoo ZC=F 近月連續")),
    dict(id="soy", m="commodity", name="黃豆", rep="dis", legs=[("005602", None, None)], orient=1, px=("d", "ZS=F", 1, "%", "Yahoo ZS=F 近月連續")),
    dict(id="wheat", m="commodity", name="小麥（堪薩斯硬紅冬麥）", rep="dis", legs=[("001612", None, None)], orient=1, px=("d", "KE=F", 1, "%", "Yahoo KE=F 近月連續")),
]
INST = {x["id"]: x for x in INSTRUMENTS}
CODES = sorted({c for x in INSTRUMENTS for c, _, _ in x["legs"]})
# 清單的理由與接點（網頁「標的清單」與 --md 照抄）
LIST_NOTES = [
    "每個市場挑未平倉量最大、2006 年起連續有資料的美國期貨；代碼 2026-11-21 由 CFTC 原始檔逐一確認。2022-02 起 CFTC 把很多合約改名（例「2-YEAR U.S. TREASURY NOTES」→「UST 2Y NOTE」），代碼沒變，用代碼接起來不受影響。",
    "股票用 E-mini S&P 500（13874A）一個代碼：大合約（138741，2021-09 下市）與 2010-06 起的「合併」口徑（13874+）不混進來，所以 2021 年以前的大合約部位不在裡面；占未平倉比只和自己比，口徑前後一致。",
    "羅素 2000 換過交易所：CME（239742）到 2008-09-09 → ICE（23977A）2008-09-16～2017-09-05 → 回到 CME（239742）2017-09-12 起。兩次轉換期間兩邊同時掛牌（2008-07～09、2017-08～2018-06），接點取「未平倉量較大的一邊換手」的那一週。系統沒有羅素 2000 的價格，不做檢定。",
    "日經用日圓計價（240743，2006 年起連續）；美元計價（240741）2026-03 起已沒有資料。",
    "Ultra Bond（020604）2010-03 起才有；超長期另有 Ultra 10 年（043607，2016-03 起），因為只有 10 年歷史、和 10 年期重疊，沒有放進來。",
    "利率期貨用 30 天聯邦基金（045601，2006 年起連續）；SOFR 3 個月（134741）2018-07 才開始、歐洲美元（132741）2023-06 停止，都不是 20 年連續序列。",
    "小麥用堪薩斯硬紅冬麥（001612）而不是芝加哥軟紅冬麥（001602）：系統既有的小麥日線是 KE=F（堪薩斯），價格和部位要同一個合約。",
    "外匯、債券、股票用 Leveraged Funds（對沖基金／CTA）；商品用 Managed Money（管理資金）。Asset Manager（資產管理）也留著，在標的熱度表看得到。",
    "沒有價格就不做檢定：瑞郎、加幣、墨西哥披索（系統沒有這三個匯率）、2 年美債（沒有 2 年殖利率）、羅素 2000（沒有 ^RUT）。歐元、英鎊、澳幣與 5 年殖利率只有近 15 年的週收盤，檢定只從 2011-11 起（週收盤＝那一週最後一個交易日，起算日因此可能比日線晚幾天）。",
]
LIMITS = [
    "只有美國掛牌期貨：不含遠期外匯、現貨債券、OTC 交換，所以不是「全部熱錢」，只是看得到的那一塊。",
    "是「類別」不是個別機構：Leveraged Funds、Managed Money 是一群交易人的合計，看不到單一基金的部位。",
    "部位是週二的數字、通常週五才公布（晚 3 天）；這裡的檢定一律從部位日 7 天後的第一個收盤起算，不偷看。",
    "期貨部位常是避險的另一腳：Leveraged Funds 的美債空單很大部分是基差交易（買現貨、賣期貨），不是看空美債；所以債券的「熱錢方向」要打折看。",
]
SHUTDOWNS = [("2013-09-30", "2013-11-05", "2013 年美國政府停擺"), ("2018-12-18", "2019-03-05", "2018～2019 年美國政府停擺"),
             ("2025-09-29", "2026-01-20", "2025 年美國政府停擺")]   # 這些週的實際公布日晚了數週（精確補發日沒有查證），檢定保守排除

FIN_COLS = dict(oi="Open_Interest_All", lf_l="Lev_Money_Positions_Long_All", lf_s="Lev_Money_Positions_Short_All",
                am_l="Asset_Mgr_Positions_Long_All", am_s="Asset_Mgr_Positions_Short_All")
DIS_COLS = dict(oi="Open_Interest_All", lf_l="M_Money_Positions_Long_All", lf_s="M_Money_Positions_Short_All",
                am_l=None, am_s=None)
DATE_COL = "As_of_Date_In_Form_YYMMDD"         # 兩種年度檔都一樣（Report_Date 欄在 2006–2016 檔是 M/D/YYYY，不用）


def _int(s):
    t = (s or "").strip().replace(",", "")
    if t in ("", ".", "-"):
        return None
    try:
        return int(float(t))
    except ValueError:
        return None


def parse_zip(body, rep, codes=None):
    """原始 zip → {(代碼, 部位日 ISO): dict(oi, lf_l, lf_s, am_l, am_s, name)}；只留 codes 裡的合約。"""
    codes = set(codes or CODES)
    cols = FIN_COLS if rep == "fin" else DIS_COLS
    z = zipfile.ZipFile(io.BytesIO(body))
    out = {}
    for nm in z.namelist():
        with z.open(nm) as f:
            rd = csv.DictReader(io.TextIOWrapper(f, encoding="latin-1", newline=""))
            for row in rd:
                c = (row.get("CFTC_Contract_Market_Code") or "").strip()
                if c not in codes:
                    continue
                d = (row.get(DATE_COL) or "").strip()
                if len(d) != 6 or not d.isdigit():
                    continue
                iso = f"20{d[:2]}-{d[2:4]}-{d[4:]}"
                rec = {k: (_int(row.get(v)) if v else None) for k, v in cols.items()}
                rec["name"] = (row.get("Market_and_Exchange_Names") or "").strip()
                rec["units"] = " ".join((row.get("Contract_Units") or "").split())     # 合約單位欄（換算金額用，gfd/cot_usd.py）
                out[(c, iso)] = rec
    return out


def extract(fetcher=None, cache=CACHE, year_now=None, log=print):
    """讀全部已快取的 zip，取出清單裡的合約。每個 zip 的取出結果依內容雜湊快取在 cache/extract/（大檔解析一次約 10 秒）。
    回傳 (rows：{rep: {(代碼, 日): rec}}, files：[(檔名, 雜湊前 12 碼, 列數)])。"""
    cache = pathlib.Path(cache)
    year_now = year_now or dt.datetime.now(TPE).year
    rows = {"fin": {}, "dis": {}}
    files = []
    key = hashlib.sha1((",".join(CODES) + "|units1").encode()).hexdigest()[:8]      # units1：2026-12-06 起每列多存合約單位欄
    for rep, name in files_for(year_now):
        p = cache / name
        if not p.exists():
            continue
        body = p.read_bytes()
        h = hashlib.sha1(body).hexdigest()[:12]
        ep = cache / "extract" / f"{name}.{key}.json"
        got = None
        try:
            obj = json.loads(ep.read_text(encoding="utf-8"))
            if obj.get("sha") == h:
                got = {(c, d): v for c, d, v in obj["rows"]}
        except (OSError, ValueError, KeyError, TypeError):
            got = None
        if got is None:
            got = parse_zip(body, rep)
            try:
                ep.parent.mkdir(parents=True, exist_ok=True)
                tmp = ep.with_name(ep.name + ".tmp")
                tmp.write_text(json.dumps(dict(sha=h, rows=[[c, d, v] for (c, d), v in sorted(got.items())]), ensure_ascii=False), encoding="utf-8")
                tmp.replace(ep)
            except OSError:
                pass
        rows[rep].update(got)                 # 後面的檔（較新的年度）覆蓋前面的（同一週只會在一個檔）
        files.append((name, h, len(got)))
    return rows, files


# ───────────────────────── 整理：週資料、淨部位、3 年百分位與 z、四大市場合成 ─────────────────────────
WIN_DAYS = 1095        # 3 年滾動窗（部位日往前 1095 天內、含當週）
WIN_MIN = 130          # 窗內至少要有幾週才算百分位與 z（3 年約 156 週）
CHG_WEEKS = 13         # 「近 13 週變化」


def r(v, nd=2):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, nd) if math.isfinite(f) else None


def _day(iso):
    return dt.date(int(iso[:4]), int(iso[5:7]), int(iso[8:10]))


def _iso(d):
    return d.isoformat()


def leg_rows(inst, rows):
    """標的的各週原始列（換代碼的依 legs 接起來）→ {日: rec(含 code)}。"""
    src = rows[inst["rep"]]
    out = {}
    for code, a, b in inst["legs"]:
        for (c, d), rec in src.items():
            if c == code and (a is None or d >= a) and (b is None or d <= b):
                out[d] = dict(rec, code=code)
    return out


def roll_stats(dates, vals):
    """每週的 3 年滾動百分位（0～100，窗內排名，同值取平均名次）與 z（只用當週以前，含當週）。"""
    n = len(dates)
    days = [_day(d).toordinal() for d in dates]
    pct, z = [None] * n, [None] * n
    for i in range(n):
        x = vals[i]
        if x is None:
            continue
        lo = bisect.bisect_right(days, days[i] - WIN_DAYS)
        w = [v for v in vals[lo:i + 1] if v is not None]
        if len(w) < WIN_MIN:
            continue
        less = sum(1 for v in w if v < x)
        eq = sum(1 for v in w if v == x)
        rank = less + (eq - 1) / 2.0                  # 0-based 平均名次
        pct[i] = 100.0 * rank / (len(w) - 1)
        m = sum(w) / len(w)
        sd = math.sqrt(sum((v - m) ** 2 for v in w) / len(w))
        z[i] = (x - m) / sd if sd > 0 else None
    return pct, z


def prepare(rows):
    """rows（extract 的結果）→ 每週資料。只用每一週當時以前的資料算百分位、z、合成（--leakcheck 驗證）。"""
    per = {}
    alld = set()
    for x in INSTRUMENTS:
        lr = leg_rows(x, rows)
        per[x["id"]] = lr
        alld.update(lr)
    dates = sorted(alld)
    S = {}
    for x in INSTRUMENTS:
        lr = per[x["id"]]
        net, npct, am, oi, code, parts = [], [], [], [], [], []
        for d in dates:
            rec = lr.get(d)
            if not rec or not rec.get("oi") or rec.get("lf_l") is None or rec.get("lf_s") is None:
                net.append(None), npct.append(None), am.append(None), oi.append(None), code.append(None), parts.append(None)
                continue
            nv = rec["lf_l"] - rec["lf_s"]
            parts.append([(rec["code"], nv, rec.get("units") or "")])      # 換算金額用：[(合約代碼, 淨口數, 合約單位欄文字)]
            net.append(nv)
            npct.append(100.0 * nv / rec["oi"])
            am.append(100.0 * (rec["am_l"] - rec["am_s"]) / rec["oi"] if rec.get("am_l") is not None and rec.get("am_s") is not None else None)
            oi.append(rec["oi"])
            code.append(rec["code"])
        pct, z = roll_stats(dates, npct)
        S[x["id"]] = dict(net=net, npct=npct, am=am, oi=oi, code=code, pct=pct, z=z, parts=parts)
    comp, pos, cnt = {}, {}, {}
    for mk, _ in MARKETS:
        ids = [x["id"] for x in INSTRUMENTS if x["m"] == mk]
        need = max(2, math.ceil(len(ids) / 2))
        cz, cp, cn = [], [], []
        for i in range(len(dates)):
            zs = [INST[k]["orient"] * S[k]["z"][i] for k in ids if S[k]["z"][i] is not None]
            ps = [INST[k]["orient"] * S[k]["npct"][i] for k in ids if S[k]["npct"][i] is not None]
            cz.append(sum(zs) / len(zs) if len(zs) >= need else None)
            cp.append(sum(ps) / len(ps) if len(ps) >= need else None)
            cn.append(len(zs))
        comp[mk], pos[mk], cnt[mk] = cz, cp, cn
    return dict(dates=dates, S=S, comp=comp, pos=pos, cnt=cnt)


# ───────────────────────── 價格（系統既有日線，不另外連網） ─────────────────────────

def load_prices(raw=RAW):
    """{(來源, 代碼): (日期 ISO 串列, 收盤 np.array)}。日線先過 casestudy.despike（已知壞價）。"""
    from . import casestudy as CSY
    out = {}
    try:
        dc = json.loads((raw / "daily_cascade.json").read_text(encoding="utf-8")).get("series", {})
    except (OSError, ValueError):
        dc = {}
    try:
        tg = json.loads((raw / "daily_targets.json").read_text(encoding="utf-8")).get("series", {})
    except (OSError, ValueError):
        tg = {}
    try:
        de = json.loads((raw / "detail.json").read_text(encoding="utf-8")).get("items", {})
    except (OSError, ValueError):
        de = {}
    for x in INSTRUMENTS:
        if not x["px"]:
            continue
        src, sym = x["px"][0], x["px"][1]
        key = (src, sym)
        if key in out:
            continue
        if src == "d" and sym in dc:
            rec = dc[sym]
            c = np.asarray([v if v is not None else np.nan for v in rec["closes"]], dtype=float)
            if x["px"][3] == "%":
                c, _ = CSY.despike(sym, rec["dates"], c)
            out[key] = (list(rec["dates"]), c)
        elif src == "t" and sym in tg:
            rec = tg[sym]
            out[key] = (list(rec["dates"]), np.asarray([v if v is not None else np.nan for v in rec["closes"]], dtype=float))
        elif src == "w" and sym in de and de[sym].get("w"):
            days, vals = de[sym]["w"]
            out[key] = ([_iso(dt.date(1970, 1, 1) + dt.timedelta(days=int(n))) for n in days],
                        np.asarray([v if v is not None else np.nan for v in vals], dtype=float))
    return out


def price_range(prices, inst):
    p = prices.get((inst["px"][0], inst["px"][1])) if inst.get("px") else None
    return (p[0][0], p[0][-1]) if p and p[0] else (None, None)


# ───────────────────────── 事前登記的檢定（2026-11-21 先 commit 判準，再對真資料跑） ─────────────────────────
# 問題：熱錢部位極端（3 年百分位 ≥ 90 或 ≤ 10）之後 4／13 週，該標的價格是延續（往擁擠的方向走）還是反轉？
# 判準全部寫在 PREREG，跑過真資料之後不改（要改就是另一個檢定，要另外登記、另外寫明）。
PREREG = dict(
    registered="2026-11-21",
    signal="Leveraged Funds（金融）／Managed Money（商品）淨部位占未平倉比的 3 年滾動百分位（只用部位日以前，含當週；窗內至少 130 週）",
    hi=90.0, lo=10.0,
    entry_rule="進入極端：這週百分位 ≥ 90（或 ≤ 10），而且前 4 個有資料的週都不在同一個極端（一段只算第一週）",
    refractory=4,
    entry_lag_days=7,
    entry="從部位日 7 天後（含）的第一個收盤起算（部位日是週二，週五才公布；7 天後＝公布後的下一個週二，假日延後公布也不會偷看）",
    horizons=[(4, 28), (13, 91)],
    exit="出場＝起算日 + 28／91 天（含）以前最後一個收盤；出場日距離目標超過 7 天、或還沒到期，不算",
    ret="簡單報酬 %（報價和合約反向的取倒數，例：美元/日圓 → 日圓兌美元）；殖利率代理用 −變動（bp，殖利率跌＝債券期貨漲）",
    signed="延續方向的報酬＝高檔（≥90）用 +報酬、低檔（≤10）用 −報酬；> 0＝延續、< 0＝反轉",
    stats="每格：事件數、延續方向的平均報酬、延續比例（命中率＝延續方向報酬 > 0 的比例）",
    null="隨機週對照（區塊）：把同一格的事件週在該標的「可用週」序列上整組環狀平移 k 週（26 ≤ k ≤ 可用週數 − 26），保留事件彼此的間隔與叢聚；"
         "每個種子 500 次、4 個種子共 2000 次",
    seeds=[20261121, 20261122, 20261123, 20261124],
    draws_per_seed=500,
    p="雙尾 p＝(1 + 隨機平均報酬離隨機中位數至少和實際一樣遠的次數) / (1 + 2000)；另列 4 個種子各自的 p（看穩不穩）",
    pooled="合併格（每個方向 × 期間，全部標的一起）：每筆報酬先除以該標的全部可用週同期報酬的標準差（只用來換單位），隨機對照每個標的各自平移",
    min_events=5,
    multiple="多重比較：全部格子（標的 × 高／低 × 4／13 週）加 4 個合併格一起做 Benjamini–Hochberg，q = 0.10；事件數 < 5 的格子不檢定（列「樣本太少」）",
    verdict="BH 過關而且實際平均 > 隨機中位數＝延續；BH 過關而且 < 隨機中位數＝反轉；其他＝看不出來",
    exclude="政府停擺期間（公布日晚了數週、精確補發日未查證）的部位日不當事件、也不當隨機週",
)
SIDES = (("hi", "高檔（≥ 90）"), ("lo", "低檔（≤ 10）"))


def in_shutdown(day):
    return any(a <= day <= b for a, b, _ in SHUTDOWNS)


def fwd_returns(inst, prices, dates, horizon_days, lag_days=None):
    """每個部位日的「之後 h 週」報酬（延續方向前，原始方向）；沒有價格、沒到期、停擺週＝None。"""
    lag_days = PREREG["entry_lag_days"] if lag_days is None else lag_days
    out = [None] * len(dates)
    if not inst.get("px"):
        return out
    p = prices.get((inst["px"][0], inst["px"][1]))
    if not p or not p[0]:
        return out
    pd_, pc = p
    sign, unit = inst["px"][2], inst["px"][3]
    pord = [_day(d).toordinal() for d in pd_]
    for k, d in enumerate(dates):
        if in_shutdown(d):
            continue
        e0 = _day(d).toordinal() + lag_days
        i = bisect.bisect_left(pord, e0)
        while i < len(pord) and not (math.isfinite(pc[i]) and pc[i] > 0):
            i += 1
        if i >= len(pord) or pord[i] - e0 > 7:
            continue
        tgt = pord[i] + horizon_days
        if tgt > pord[-1]:
            continue                                    # 還沒到期
        j = bisect.bisect_right(pord, tgt) - 1
        while j > i and not (math.isfinite(pc[j]) and pc[j] > 0):
            j -= 1
        if j <= i or tgt - pord[j] > 7:
            continue
        a, b = float(pc[i]), float(pc[j])
        if unit == "bp":
            out[k] = -(b - a) * 100.0
        elif sign > 0:
            out[k] = 100.0 * (b / a - 1)
        else:
            out[k] = 100.0 * (a / b - 1)
    return out


def entry_weeks(pct, side, refractory=None):
    """進入極端的那幾週（索引）。前 refractory 個有百分位的週都不在同一個極端才算。"""
    refractory = PREREG["refractory"] if refractory is None else refractory
    hit = (lambda v: v >= PREREG["hi"]) if side == "hi" else (lambda v: v <= PREREG["lo"])
    out, prev = [], []
    for i, v in enumerate(pct):
        if v is None:
            continue
        if hit(v) and not any(hit(u) for u in prev[-refractory:]):
            out.append(i)
        prev.append(v)
    return out


def _cell_seed(seed, *key):
    return int(hashlib.sha256(("|".join(map(str, (seed,) + key))).encode()).hexdigest()[:12], 16)


def _shift_null(L, E, vals, sgn, seed, key, draws):
    """L＝可用週數、E＝事件在可用週序列上的位置、vals＝可用週的報酬（np.array）。回傳每次平移的平均（延續方向）。"""
    rng = np.random.default_rng(_cell_seed(seed, *key))
    lo, hi = 26, L - 26
    if hi <= lo:
        return np.array([])
    ks = rng.integers(lo, hi + 1, size=draws)
    E = np.asarray(E)
    return np.array([float(np.mean(sgn * vals[(E + k) % L])) for k in ks])


def _pval(obs, null):
    if not len(null):
        return None
    med = float(np.median(null))
    return (1 + int(np.sum(np.abs(null - med) >= abs(obs - med) - 1e-12))) / (1 + len(null))


def bh(ps, q=0.10):
    """Benjamini–Hochberg：回傳 (每個 p 是否過關, 每個 p 的調整後 q 值)。None 的不算進 m。"""
    idx = [i for i, p in enumerate(ps) if p is not None]
    m = len(idx)
    sig = [False] * len(ps)
    qv = [None] * len(ps)
    if not m:
        return sig, qv
    order = sorted(idx, key=lambda i: ps[i])
    kmax = 0
    for rank, i in enumerate(order, 1):
        if ps[i] <= q * rank / m:
            kmax = rank
    for rank, i in enumerate(order, 1):
        sig[i] = rank <= kmax
    run = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        run = min(run, ps[i] * m / rank)
        qv[i] = run
    return sig, qv


def run_test(P, prices, seeds=None, draws=None):
    """事前登記的檢定。P＝prepare() 的結果。回傳 dict(cells, pooled, m, n_sig, ...)。"""
    seeds = seeds or PREREG["seeds"]
    draws = draws or PREREG["draws_per_seed"]
    dates = P["dates"]
    cells, pool_parts = [], {}
    for x in INSTRUMENTS:
        if not x.get("px"):
            continue
        S = P["S"][x["id"]]
        for hw, hd in PREREG["horizons"]:
            fr = fwd_returns(x, prices, dates, hd)
            elig = [i for i in range(len(dates)) if S["pct"][i] is not None and fr[i] is not None]
            if not elig:
                continue
            pos = {i: k for k, i in enumerate(elig)}
            vals = np.array([fr[i] for i in elig])
            sd = float(np.std(vals)) if len(vals) > 1 else 0.0
            for side, _ in SIDES:
                sgn = 1.0 if side == "hi" else -1.0
                E = [pos[i] for i in entry_weeks(S["pct"], side) if i in pos]
                cell = dict(inst=x["id"], side=side, h=hw, n=len(E), unit=x["px"][3], elig=len(elig),
                            first=dates[elig[0]], last=dates[elig[-1]], events=[dates[elig[e]] for e in E])
                if len(E) < PREREG["min_events"]:
                    cell.update(verdict="樣本太少", p=None)
                    cells.append(cell)
                    continue
                obs = float(np.mean(sgn * vals[E]))
                hit = float(np.mean(sgn * vals[E] > 0))
                nulls = [_shift_null(len(elig), E, vals, sgn, s, (x["id"], side, hw), draws) for s in seeds]
                allnull = np.concatenate(nulls)
                cell.update(mean=obs, hit=hit, null_med=float(np.median(allnull)), null_lo=float(np.quantile(allnull, 0.05)),
                            null_hi=float(np.quantile(allnull, 0.95)), p=_pval(obs, allnull), p_seeds=[_pval(obs, nn) for nn in nulls],
                            base_hit=float(np.mean(sgn * vals > 0)))
                cells.append(cell)
                if sd > 0:
                    pool_parts.setdefault((side, hw), []).append((len(elig), E, vals / sd, sgn, x["id"]))
    pooled = []
    for side, _ in SIDES:
        for hw, _hd in PREREG["horizons"]:
            parts = pool_parts.get((side, hw), [])
            nE = sum(len(E) for _, E, _, _, _ in parts)
            cell = dict(inst="_pool", side=side, h=hw, n=nE, unit="σ", k=len(parts))
            if nE < PREREG["min_events"]:
                cell.update(verdict="樣本太少", p=None)
                pooled.append(cell)
                continue
            obs_v = np.concatenate([sgn * v[E] for _, E, v, sgn, _ in parts])
            obs = float(np.mean(obs_v))
            nulls = []
            for s in seeds:
                sums = np.zeros(draws)
                for L, E, v, sgn, iid in parts:
                    nn = _shift_null(L, E, v, sgn, s, ("_pool", iid, side, hw), draws)
                    sums += nn * len(E)
                nulls.append(sums / nE)
            allnull = np.concatenate(nulls)
            cell.update(mean=obs, hit=float(np.mean(obs_v > 0)), null_med=float(np.median(allnull)),
                        null_lo=float(np.quantile(allnull, 0.05)), null_hi=float(np.quantile(allnull, 0.95)),
                        p=_pval(obs, allnull), p_seeds=[_pval(obs, nn) for nn in nulls])
            pooled.append(cell)
    allc = cells + pooled
    sig, qv = bh([c.get("p") for c in allc], 0.10)
    for c, s_, q_ in zip(allc, sig, qv):
        c["q"] = q_
        c["sig"] = bool(s_)
        if c.get("p") is None:
            continue
        c["verdict"] = ("延續" if c["mean"] > c["null_med"] else "反轉") if s_ else "看不出來"
    m = sum(1 for c in allc if c.get("p") is not None)
    n_raw = sum(1 for c in allc if c.get("p") is not None and c["p"] <= 0.05)
    return dict(cells=cells, pooled=pooled, m=m, n_sig=sum(1 for c in allc if c.get("sig")), n_raw05=n_raw,
                expect05=r(0.05 * m, 1), n_small=sum(1 for c in allc if c.get("p") is None),
                n_inst=len({c["inst"] for c in cells}))


# ───────────────────────── 時間序列比對：危機段、聯準會循環、事件庫 ─────────────────────────

def _last_le(dates, day):
    i = bisect.bisect_right(dates, day) - 1
    return i if i >= 0 else None


def crisis_table(P, segments, prices=None, events=None, fed_events=None):
    """casestudy 前 10 大危機段（2006-06 以後）：段前 4 週 → 段內低點，四大市場熱錢部位怎麼變。
    給了 prices 就再加折線圖資料與規則敘述（crisis_detail）。"""
    dates = P["dates"]
    out = []
    for g in segments or []:
        st, tr = g.get("start"), g.get("trough_date")
        if not st or not tr or not dates:
            continue
        pre_day = _iso(_day(st) - dt.timedelta(days=28))
        if pre_day < dates[0]:
            continue
        i0, i1 = _last_le(dates, pre_day), _last_le(dates, tr)
        if i0 is None or i1 is None or i1 <= i0:
            continue
        mk = {}
        for m, _ in MARKETS:
            a, b = P["pos"][m][i0], P["pos"][m][i1]
            za, zb = P["comp"][m][i0], P["comp"][m][i1]
            mk[m] = dict(pos0=r(a), pos1=r(b), d_pos=r(b - a) if a is not None and b is not None else None,
                         z0=r(za), z1=r(zb), d_z=r(zb - za) if za is not None and zb is not None else None)
        ins = {}
        for x in INSTRUMENTS:
            a, b = P["S"][x["id"]]["npct"][i0], P["S"][x["id"]]["npct"][i1]
            if a is not None and b is not None:
                ins[x["id"]] = dict(a=r(a, 1), b=r(b, 1), d=r(b - a, 1))
        dd = [(m, mk[m]["d_pos"]) for m, _ in MARKETS if mk[m]["d_pos"] is not None]
        text = ""
        if len(dd) >= 2:
            lo, hi = min(dd, key=lambda t: t[1]), max(dd, key=lambda t: t[1])
            text = (f"段前 4 週（{dates[i0]}）到段內低點（{dates[i1]}）：{MARKET_NAME[lo[0]]}降最多（{lo[1]:+.1f} 個百分點）"
                    + (f"，{MARKET_NAME[hi[0]]}升最多（{hi[1]:+.1f}）" if hi[1] > 0 else f"，四個市場都下降（降最少的是{MARKET_NAME[hi[0]]} {hi[1]:+.1f}）") + "。")
        out.append(dict(id=g.get("id"), name=g.get("name"), rank=g.get("rank"), start=st, trough_date=tr, dd=g.get("dd"),
                        pre_rep=dates[i0], trough_rep=dates[i1], weeks=i1 - i0, markets=mk, insts=ins, text=text))
        if prices is not None:
            out[-1].update(peak_date=g.get("peak_date"), fall_days=g.get("fall_days"))
            crisis_detail(out[-1], P, prices, events, fed_events)
    out.sort(key=lambda x: x["start"])
    return out


# 危機段的折線圖資料與規則敘述（2026-11-25，規格 F）。全部由下面寫死的規則從資料產生，不手寫形容詞、不臆測原因。
# 這是事後描述：可以用低點之後的資料（低點後 12 週），但不影響上面「現在熱錢在哪裡」與事前登記的檢定。
CR_PRE = 12             # 圖的 x 軸：段開始前 12 週起
CR_POST = 12            # 低點後 12 週
TURN_MIN = 52           # 「最先轉向」的 3 年標準差至少要有幾週歷史（不到 130 週照算，但敘述裡寫明週數）
CR_CAVEAT = "這是部位的變化，不代表因果；期貨部位常是避險的另一腳（例如美債基差交易）。"
TURN_DEF = "淨部位第一次比段前 4 週那天高或低超過 1 個 3 年標準差的週"
FX_NOTE = "外匯期貨的淨多單＝做多該外幣、做空美元；美元指數相反"


def _fri_close(pdates, px, tue):
    """部位日（週二）那一週的週五收盤：週五以前最後一個有效收盤（日線，不連網）。"""
    if not pdates:
        return None
    j = bisect.bisect_right(pdates, _iso(_day(tue) + dt.timedelta(days=3))) - 1
    while j >= 0 and not (px[j] == px[j]):
        j -= 1
    return float(px[j]) if j >= 0 and _day(pdates[j]) > _day(tue) - dt.timedelta(days=7) else None


def _pos_sd(dates, vals, i):
    """第 i 週（含）往前 3 年內的淨部位占未平倉比的標準差（只用當時以前；回傳 (sd, 週數)）。"""
    d0 = _day(dates[i]).toordinal() - WIN_DAYS
    w = [vals[k] for k in range(i, -1, -1) if _day(dates[k]).toordinal() > d0 and vals[k] is not None]
    if len(w) < TURN_MIN:
        return None, len(w)
    m = sum(w) / len(w)
    sd = math.sqrt(sum((v - m) ** 2 for v in w) / len(w))
    return (sd if sd > 0 else None), len(w)


def _first_turn(dates, vals, i0, i1, sd):
    """段前 4 週（i0）之後到低點（i1）之間，第一次 |部位 − 段前 4 週| > 1 個 3 年標準差的週。"""
    a = vals[i0]
    if a is None or not sd:
        return None
    for k in range(i0 + 1, i1 + 1):
        v = vals[k]
        if v is not None and abs(v - a) > sd:
            return dict(date=dates[k], i=k, dir="down" if v < a else "up", d=r(v - a, 1), wk=k - i0)
    return None


def _fmt_pp(v):
    return f"{v:+.1f}"


def crisis_story(c):
    """一段的 4～6 句敘述（寫死的規則）。c＝crisis_table 一列（含 crisis_detail 加的欄位）。"""
    S = []
    S.append(f"{c['name']}：S&P 500 從 {c.get('peak_date') or '段前高點'} 的高點跌到 {c['trough_date']} 的低點，最大跌幅 {c['dd']}%"
             + (f"（{c['fall_days']} 個交易日）" if c.get("fall_days") is not None else "")
             + f"；部位從段開始（{c['start']}）前 4 週的 {c['pre_rep']} 比到低點那週 {c['trough_rep']}，共 {c['weeks']} 週。")
    mk = [(m, c["markets"][m]["d_pos"]) for m, _ in MARKETS if c["markets"][m]["d_pos"] is not None]
    mk.sort(key=lambda t: t[1])
    miss = [MARKET_NAME[m] for m, _ in MARKETS if c["markets"][m]["d_pos"] is None]
    tr = c.get("turn") or {}
    order = c.get("turn_order") or []
    if order:
        tt = "最先轉向（" + TURN_DEF + "）依序是 " + "、".join(
            f"{MARKET_NAME[m]} {tr[m]['date']}（{'下降' if tr[m]['dir'] == 'down' else '上升'}，段前 4 週後第 {tr[m]['wk']} 週）" for m in order)
        rest = [MARKET_NAME[m] for m, _ in MARKETS if m not in order and c["markets"][m]["d_pos"] is not None]
        tt += (f"；{'、'.join(rest)}到低點都沒有超過" if rest else "")
    else:
        tt = "最先轉向（" + TURN_DEF + "）：到低點都沒有任何市場超過"
    nsd = [c["sd"][m]["n"] for m, _ in MARKETS if (c.get("sd") or {}).get(m) and c["sd"][m]["n"] < WIN_MIN]
    if nsd:
        tt += f"（這段之前只有 {min(nsd)}" + (f"～{max(nsd)}" if max(nsd) != min(nsd) else "") + " 週資料，標準差不滿 3 年）"
    S.append("四大市場段前 4 週 → 低點的變化，由撤最多到加最多：" + "、".join(f"{MARKET_NAME[m]} {_fmt_pp(v)}" for m, v in mk) + " 個百分點"
             + (f"（{'、'.join(miss)}沒有資料）" if miss else "") + "；" + tt + "。")
    ins = [(k, v["d"]) for k, v in c["insts"].items() if v.get("d") is not None]
    outs = sorted([t for t in ins if t[1] < 0], key=lambda t: t[1])[:3]
    adds = sorted([t for t in ins if t[1] > 0], key=lambda t: -t[1])[:3]
    if outs or adds:
        parts = []
        if outs:
            parts.append("淨部位下降最多的標的是 " + "、".join(f"{INST[k]['name']} {_fmt_pp(v)}" for k, v in outs) + " 個百分點")
        if adds:
            parts.append("上升最多的是 " + "、".join(f"{INST[k]['name']} {_fmt_pp(v)}" for k, v in adds) + " 個百分點")
        fxn = any(INST[k]["m"] == "fx" for k, _ in outs + adds)
        S.append("標的層級（原始方向，多單 − 空單占未平倉比）：" + "；".join(parts) + (f"（{FX_NOTE}）" if fxn else "") + "。")
    a = c.get("after") or {}
    am = [(m, a.get("markets", {}).get(m)) for m, _ in MARKETS]
    am_txt = "、".join(f"{MARKET_NAME[m]} {_fmt_pp(v)}" for m, v in am if v is not None)
    spx = a.get("spx")
    spx_txt = (f"S&P 500 同期 {spx:+.1f}%" if spx is not None else "S&P 500 同期沒有價格")
    if a.get("weeks", 0) <= 0:
        S.append(f"低點後還不到 12 週：資料到 {a.get('last') or c['trough_rep']}，還沒有低點之後的週。")
    elif a.get("complete"):
        S.append(f"低點後 12 週（{c['trough_rep']} → {a['date']}）各市場又變了：{am_txt or '都沒有資料'}"
                 + (" 個百分點" if am_txt else "") + f"；{spx_txt}。")
    else:
        S.append(f"低點後還不到 12 週（資料只到 {a['date']}，{a['weeks']} 週）：{am_txt or '都沒有資料'}"
                 + (" 個百分點" if am_txt else "") + f"；{spx_txt}。")
    ev = c.get("events_in") or []
    fd = c.get("fed_in") or {}
    if ev or fd.get("n"):
        b = []
        if ev:
            b.append(f"事件庫落在段內（{c['start']}～{c['trough_date']}）的有 " + "、".join(f"{e['name']}（{e['date']}）" for e in ev[:3])
                     + (f"等 {c['n_events_in']} 個（列最早 3 個）" if c.get("n_events_in", 0) > 3 else ""))
        if fd.get("n"):
            ff = []
            if fd.get("down"):
                ff.append(f"{fd['down']} 個月下調")
            if fd.get("up"):
                ff.append(f"{fd['up']} 個月上調")
            b.append(f"聯準會政策利率段內有 {'、'.join(ff)}（月資料，同一個月調好幾次算一個月），累計 {fd['bp']:+.0f} bp")
        else:
            b.append("聯準會段內沒有調整政策利率（月資料）")
        S.append("背景（只引用既有資料）：" + "；".join(b) + "。")
    S.append(CR_CAVEAT)
    return S


def crisis_detail(c, P, prices, events, fed_events):
    """crisis_table 一列加上：圖的週範圍、S&P 500 週五收盤累積報酬、最先轉向、低點後 12 週、段內事件與聯準會、敘述。"""
    dates = P["dates"]
    n = len(dates)
    i0, i1 = dates.index(c["pre_rep"]), dates.index(c["trough_rep"])
    i_st = _last_le(dates, c["start"])
    ia = max(0, (i_st if i_st is not None else i0) - CR_PRE)
    ib = min(n - 1, i1 + CR_POST)
    c["win"] = [dates[ia], dates[ib]]
    c["start_rep"] = dates[i_st] if i_st is not None else None
    sp = prices.get(("d", "^GSPC"))
    base = _fri_close(sp[0], sp[1], dates[i0]) if sp else None
    curve = []
    for k in range(ia, ib + 1):
        v = _fri_close(sp[0], sp[1], dates[k]) if sp and base else None
        curve.append(r(100 * (v / base - 1), 2) if v is not None else None)
    c["spx"] = curve
    have = [(k, v) for k, v in enumerate(curve) if v is not None]
    if have:
        k, v = min(have, key=lambda t: t[1])
        c["spx_min"] = dict(date=dates[ia + k], v=v)
    else:
        c["spx_min"] = None
    sd, turn = {}, {}
    for m, _ in MARKETS:
        s, nw = _pos_sd(dates, P["pos"][m], i0)
        sd[m] = dict(sd=r(s, 2), n=nw) if s else None
        t = _first_turn(dates, P["pos"][m], i0, i1, s)
        if t:
            turn[m] = {k: t[k] for k in ("date", "dir", "d", "wk")}
    c["sd"], c["turn"] = sd, turn
    c["turn_order"] = sorted(turn, key=lambda m: (turn[m]["date"], [x for x, _ in MARKETS].index(m)))
    j = min(n - 1, i1 + CR_POST)
    after = dict(weeks=j - i1, complete=(j - i1) == CR_POST, date=dates[j], last=dates[-1], markets={})
    for m, _ in MARKETS:
        a, b = P["pos"][m][i1], P["pos"][m][j]
        after["markets"][m] = r(b - a, 1) if a is not None and b is not None and j > i1 else None
    s0 = _fri_close(sp[0], sp[1], dates[i1]) if sp else None
    s1 = _fri_close(sp[0], sp[1], dates[j]) if sp and j > i1 else None
    after["spx"] = r(100 * (s1 / s0 - 1), 1) if s0 and s1 else None
    c["after"] = after
    ev = sorted([e for e in (events or []) if c["start"] <= e["date"] <= c["trough_date"]], key=lambda e: e["date"])
    c["events_in"] = [dict(date=e["date"], name=e["name"]) for e in ev[:3]]
    c["n_events_in"] = len(ev)
    fm = [e for e in (fed_events or []) if e.get("dir") in ("up", "down") and c["start"][:7] <= e["m"] <= c["trough_date"][:7]]
    c["fed_in"] = dict(n=len(fm), up=sum(1 for e in fm if e["dir"] == "up"), down=sum(1 for e in fm if e["dir"] == "down"),
                       bp=r(sum(e.get("bp") or 0 for e in fm), 0))
    c["story"] = crisis_story(c)
    return c


def crisis_summary(crisis, label=None, since_note=None):
    """跨危機總結：各市場段前 4 週 → 低點下降幾段、中位數；最先轉向最常是哪個市場。label／since_note：規格 G 的修正組用。"""
    N = len(crisis)
    mk = {}
    for m, _ in MARKETS:
        v = [c["markets"][m]["d_pos"] for c in crisis if c["markets"][m]["d_pos"] is not None]
        mk[m] = dict(n=len(v), n_down=sum(1 for x in v if x < 0), median=r(float(np.median(v)), 1) if v else None,
                     vals=[dict(id=c["id"], v=c["markets"][m]["d_pos"]) for c in crisis if c["markets"][m]["d_pos"] is not None])
    first = {m: 0 for m, _ in MARKETS}
    none, ties = 0, 0
    for c in crisis:
        o = c.get("turn_order") or []
        if not o:
            none += 1
            continue
        d0 = c["turn"][o[0]]["date"]
        top = [m for m in o if c["turn"][m]["date"] == d0]
        ties += len(top) > 1
        for m in top:
            first[m] += 1
    rank = sorted([m for m, _ in MARKETS if first[m]], key=lambda m: (-first[m], [x for x, _ in MARKETS].index(m)))
    T = []
    if N:
        T.append(f"{N} 段（{label or '事件研究前 10 大危機段裡、部位資料涵蓋得到的'}）段前 4 週 → 低點：" + "、".join(
            f"{MARKET_NAME[m]} {mk[m]['n_down']}／{mk[m]['n']} 段下降（中位數 {_fmt_pp(mk[m]['median'])} 個百分點）" for m, _ in MARKETS if mk[m]["n"]) + "。")
        T.append("最先轉向（" + TURN_DEF + "）：" + ("、".join(f"{MARKET_NAME[m]} {first[m]} 段" for m in rank) if rank else "沒有")
                 + (f"；{none} 段到低點都沒有任何市場超過" if none else "") + (f"；{ties} 段有兩個以上市場同一週轉向，都算" if ties else "") + "。")
        T.append(f"樣本只有 {N} 段、而且是 {since_note or '2006 年以後'}；這是事後描述，不是預測，各段長短不同（{min(c['weeks'] for c in crisis)}～{max(c['weeks'] for c in crisis)} 週），也不能拿來推論下一次。")
    return dict(n=N, markets=mk, first=first, none=none, ties=ties, rank=rank, text=T, turn_def=TURN_DEF, caveat=CR_CAVEAT)


def fed_cycles(fed_events, since="2006-06"):
    """policyflow 的聯準會變動（月資料）→ 升息／降息循環（同方向、相隔 < 12 個月接成一段）。"""
    cyc = []
    for e in sorted(fed_events or [], key=lambda e: e["m"]):
        d = e.get("dir")
        if d not in ("up", "down"):
            continue
        if cyc and cyc[-1]["dir"] == d and _months_between(cyc[-1]["end"], e["m"]) < 12:
            cyc[-1]["end"] = e["m"]
            cyc[-1]["n"] += 1
            cyc[-1]["bp"] += e.get("bp") or 0
        else:
            cyc.append(dict(dir=d, start=e["m"], end=e["m"], n=1, bp=e.get("bp") or 0))
    return [dict(c, bp=r(c["bp"], 0)) for c in cyc if c["end"] >= since]


def _months_between(a, b):
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7])


def _lib_events(since):
    try:
        from . import settings as ST
        st = ST.cur()
        cats = dict(st.cats)
        return [dict(date=e["date"], name=e["name"], cat=cats.get(e["cat"], e["cat"])) for e in st.events if e.get("date", "") >= since]
    except Exception:  # noqa: BLE001 - 事件庫讀不到只少標記
        return []


def _load_json(p):
    try:
        return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ───────────────────────── 網站資料 ─────────────────────────

def _verdict_line(T):
    if not T or not T.get("m"):
        return "檢定還沒有結果。"
    if T["n_sig"] == 0:
        return (f"擁擠不代表接下來會反轉或延續，歷史上看不出來：{T['m']} 組比較（{T['n_inst']} 個有價格的標的 × 高／低檔 × 4／13 週，加 4 個合併格），"
                f"多重比較校正（BH，q = 0.10）後 0 組成立；未校正 p ≤ 0.05 的有 {T['n_raw05']} 組，純運氣預期約 {T['expect05']} 組。")
    sig = [c for c in T["cells"] + T["pooled"] if c.get("sig")]
    names = "、".join(f"{INST[c['inst']]['name'] if c['inst'] in INST else '全部標的合併'} {dict(SIDES)[c['side']][:2]} {c['h']} 週（{c['verdict']}）" for c in sig[:6])
    return (f"{T['m']} 組比較、BH 校正（q = 0.10）後 {T['n_sig']} 組成立：{names}。其他 {T['m'] - T['n_sig']} 組看不出來；"
            f"未校正 p ≤ 0.05 的有 {T['n_raw05']} 組，純運氣預期約 {T['expect05']} 組。")


def _cell_out(c):
    keep = ("inst", "side", "h", "n", "unit", "elig", "first", "last", "verdict", "sig", "k")
    o = {k: c[k] for k in keep if k in c}
    for k in ("mean", "null_med", "null_lo", "null_hi"):
        if k in c:
            o[k] = r(c[k], 2)
    for k in ("hit", "base_hit"):
        if k in c:
            o[k] = r(100 * c[k], 0)
    for k in ("p", "q"):
        if c.get(k) is not None:
            o[k] = r(c[k], 4)
    if c.get("p_seeds"):
        o["p_seeds"] = [r(p, 3) for p in c["p_seeds"]]
    return o


def now_table(P):
    dates = P["dates"]
    rows = []
    for x in INSTRUMENTS:
        S = P["S"][x["id"]]
        i = next((k for k in range(len(dates) - 1, -1, -1) if S["npct"][k] is not None), None)
        if i is None:
            continue
        j = i - CHG_WEEKS
        rows.append(dict(id=x["id"], m=x["m"], date=dates[i], net=S["net"][i], oi=S["oi"][i], npct=r(S["npct"][i], 1),
                         pct=r(S["pct"][i], 0), z=r(S["z"][i], 2), am=r(S["am"][i], 1),
                         chg13=r(S["npct"][i] - S["npct"][j], 1) if j >= 0 and S["npct"][j] is not None else None))
    return rows


POST_REG_CHANGES = ("2026-11-21 第一次跑真資料後改過一處：5 年美債的價格原本登記用 ^FVX 日線，但系統裡沒有這個序列，"
                    "改用 detail.json 的 b_us5y 週收盤（2011-11 起）；因此多了 3 格可檢定、合併格內容跟著變。門檻、期間、種子、校正方法都沒改；"
                    "5 年美債最小 p 0.108，算不算進去都是 0 組成立。")


def build_site(P, prices, T, segments, fed_events, files, today=None, long=None, usd=None):
    """long＝gfd/cot_long.build_long 的結果（規格 G：1995 起的危機／修正、段內分期、平時走向、舊口徑長序列）；None＝只用 2006 起的前 10 大（自我測試）。
    usd＝gfd/cot_usd.build_usd 的結果（規格 Z：金額，只加鍵）；None＝不加。"""
    dates = P["dates"]
    events = _lib_events(long["long"]["first"] if long and long.get("long") else (dates[0] if dates else "2006-06-13"))
    insts = []
    for x in INSTRUMENTS:
        S = P["S"][x["id"]]
        have = [k for k, v in enumerate(S["npct"]) if v is not None]
        a, b = price_range(prices, x)
        insts.append(dict(id=x["id"], m=x["m"], name=x["name"], rep=x["rep"], who="Leveraged Funds" if x["rep"] == "fin" else "Managed Money",
                          codes=[dict(code=c, a=a_, b=b_) for c, a_, b_ in x["legs"]], orient=x["orient"],
                          first=dates[have[0]] if have else None, last=dates[have[-1]] if have else None, weeks=len(have),
                          px=x["px"][4] if x.get("px") else None, px_unit=x["px"][3] if x.get("px") else None,
                          px_first=a, px_last=b, tested=bool(x.get("px") and a)))
    test = dict(prereg={k: v for k, v in PREREG.items()}, cells=[_cell_out(c) for c in T["cells"]], pooled=[_cell_out(c) for c in T["pooled"]],
                m=T["m"], n_sig=T["n_sig"], n_raw05=T["n_raw05"], expect05=T["expect05"], n_small=T["n_small"], n_inst=T["n_inst"],
                verdict=_verdict_line(T))
    zfirst = next((dates[i] for i in range(len(dates)) if any(P["comp"][m][i] is not None for m, _ in MARKETS)), None)
    site = dict(
        data_until=dates[-1] if dates else None, first=dates[0] if dates else None, n_weeks=len(dates), z_first=zfirst,
        markets=[dict(id=m, name=n, dir=MARKET_DIR[m], insts=[x["id"] for x in INSTRUMENTS if x["m"] == m]) for m, n in MARKETS],
        insts=insts,
        weekly=dict(dates=dates, comp={m: [r(v, 2) for v in P["comp"][m]] for m, _ in MARKETS},
                    pos={m: [r(v, 2) for v in P["pos"][m]] for m, _ in MARKETS}),
        now=now_table(P), crisis=crisis_table(P, segments, prices, events, fed_events) if long is None else long["crisis"],
        fed=fed_cycles(fed_events, since="1995-01" if long and long.get("long") else "2006-06"), events=events,
        test=dict(test, post_reg=POST_REG_CHANGES), limits=LIMITS, list_notes=LIST_NOTES,
        shutdowns=[dict(a=a, b=b, name=n) for a, b, n in SHUTDOWNS],
        sources=dict(cot="CFTC Commitments of Traders 歷史壓縮檔（Futures-only）：金融期貨 TFF、分類報告 Disaggregated（https://www.cftc.gov/MarketReports/CommitmentsofTraders/HistoricalCompressed/index.htm）",
                     prices="價格是系統既有的 Yahoo 日線／週線（不另外連網）"),
        files=[dict(name=n, sha=h, rows=k) for n, h, k in files],
    )
    site["crisis_summary"] = crisis_summary(site["crisis"]) if long is None else long["crisis_summary"]
    if long is not None:
        for k, v in long.items():
            if k not in ("crisis", "crisis_summary"):
                site[k] = v
    site["meeting"] = meeting_check(site)
    if usd is not None:
        from . import cot_usd as CU
        CU.attach(site, usd, P)
    return site


def make_site(raw=RAW, root=ROOT, cache=CACHE, today=None):
    rows, files = extract(cache=cache)
    P = prepare(rows)
    prices = load_prices(raw)
    T = run_test(P, prices)
    case = _load_json(root / "data" / "casestudy" / "site.json") or {}
    pol = _load_json(root / "data" / "policyflow" / "site.json") or {}
    fed = next((b.get("events") for b in pol.get("banks", []) if b.get("id") == "fed"), [])
    from . import cot_long as CL
    long, Pl = CL.build_long(P, prices, fed, cache=cache, raw=raw)
    usd = None
    try:                                         # 金額（規格 Z）算不出來不擋既有的輸出：少了金額鍵，錯誤記在 P["usd_err"]（build 回報）
        from . import cot_usd as CU
        usd = CU.build_usd(P, Pl, raw=raw, cache=cache)
    except Exception as exc:  # noqa: BLE001
        P["usd_err"] = exc
    site = build_site(P, prices, T, (case.get("top10") or {}).get("segments") or [], fed, files, today=today, long=long, usd=usd)
    return site, P, T


# ───────────────────────── 日常更新 ─────────────────────────

def latest_expected(now):
    """現在應該已經公布的最新部位日（週二；週五美東 15:30 公布 ≈ 台北週六 04:30，保守抓週六 06:00）。"""
    d = now.date()
    for back in range(0, 15):
        t = d - dt.timedelta(days=back)
        if t.weekday() != 1:
            continue
        rel = dt.datetime(t.year, t.month, t.day, 6, 0, tzinfo=TPE) + dt.timedelta(days=4)
        if now >= rel:
            return t.isoformat()
    return None


def update(log=print, fetcher=None, now=None, cache=CACHE):
    """analysis 呼叫：當年度兩個檔裡還沒有「應該已公布」的最新一週才重抓，每次最多 UPDATE_MAX 次請求；
    同一個檔 RETRY_HOURS 小時內問過就不再問（公布延後、停擺時不會一直打）。回傳送出的請求數。"""
    now = now or dt.datetime.now(TPE)
    cache = pathlib.Path(cache)
    fx = fetcher or Fetcher(cache=cache, max_requests=UPDATE_MAX, log=log)
    want = latest_expected(now)
    if not want:
        return 0
    y = int(want[:4])
    names = [n for k, n in files_for(y) if n.endswith(f"_{y}.zip")] if y >= FIRST_YEAR_SPLIT else []
    if y >= FIRST_YEAR_SPLIT and (cache / "deacot1986_2016.zip").exists():
        names.append(f"deacot{y}.zip")          # 規格 G：舊口徑回補過才日常更新它的當年度檔
    st_p = cache / "update_state.json"
    state = _load_json(st_p) or {}
    for n in names:
        p = cache / n
        have = None
        if p.exists():
            try:
                if n.startswith("deacot"):
                    from . import cot_long as CL
                    rows = CL.parse_legacy_zip(p.read_bytes(), codes={"099741", "088691"}, since=f"{y}-01-01")
                else:
                    rows = parse_zip(p.read_bytes(), "fin" if "_fin_" in n else "dis", codes={"099741", "088691"})
                have = max((d for _, d in rows), default=None)
            except (zipfile.BadZipFile, OSError, ValueError):
                have = None
        if have and have >= want:
            continue
        last = state.get(n)
        if last:
            try:
                if (now - dt.datetime.fromisoformat(last)).total_seconds() < RETRY_HOURS * 3600:
                    continue
            except ValueError:
                pass
        state[n] = now.isoformat(timespec="seconds")
        try:
            cache.mkdir(parents=True, exist_ok=True)
            st_p.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        try:
            fx.get(n, force=True)
        except LimitReached:
            break
    return fx.n


OFFLINE_ENV = "GFD_COT_OFFLINE"
SEAL_ENV = "GFD_SELFTEST_SEALED"


def build(log=print, out_dir=None, fetcher=None, offline=None, raw=RAW, root=ROOT, cache=CACHE, px_getter=None):
    """analysis.run 呼叫：先日常更新（失敗不擋），再寫 data/cot/site.json。回傳更新的錯誤（None＝沒事），呼叫端記 SOFT_FAILS。"""
    out_dir = pathlib.Path(out_dir or OUT_DIR)
    err = None
    offline = bool(os.environ.get(OFFLINE_ENV) or os.environ.get(SEAL_ENV)) if offline is None else offline
    if not offline:
        try:
            n = update(log=log, fetcher=fetcher, cache=cache)
            log(f"[cot] 日常更新：送出 {n} 次 CFTC 請求")
        except Exception as exc:  # noqa: BLE001 - CFTC 失敗不讓分析失敗
            err = exc
            log(f"[cot] 警告：CFTC 日常更新失敗，這次用快取：{exc!r}")
        try:                                     # 金額用的 7 個 Yahoo 價格（只在快取還沒有最新部位日的收盤時才抓；失敗沿用舊快取）
            from . import cot_usd as CU
            n, perrs = CU.update_px(cache=cache, log=log, getter=px_getter)
            log(f"[cot] 價格快取：送出 {n} 次 Yahoo 請求" + (f"，{len(perrs)} 個代碼沒有更新" if perrs else ""))
            if perrs and err is None:
                err = RuntimeError("金額用的價格沒有更新：" + "；".join(perrs))
        except Exception as exc:  # noqa: BLE001 - 價格更新失敗不讓分析失敗
            err = err or exc
            log(f"[cot] 警告：價格快取更新失敗，這次用舊快取：{exc!r}")
    site, P, T = make_site(raw=raw, root=root, cache=cache)
    if P.get("usd_err") is not None:
        err = err or P["usd_err"]
        log(f"[cot] 警告：金額（億美元）算不出來，這次的網站資料沒有金額鍵：{P['usd_err']!r}")
    for w in (site.get("usd") or {}).get("warnings") or []:
        log(f"[cot] 警告：{w}")
    if not site["n_weeks"]:
        raise RuntimeError(f"沒有 CFTC 快取（先執行 python3 -m gfd.cot --backfill）：{cache}")
    out_dir.mkdir(parents=True, exist_ok=True)
    text = json.dumps(site, ensure_ascii=False, separators=(",", ":"))
    dest = out_dir / "site.json"
    if not dest.exists() or dest.read_text(encoding="utf-8") != text:
        tmp = dest.with_name(dest.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(dest)
    log(f"[cot] 熱錢部位：{site['first']}～{site['data_until']}（{site['n_weeks']} 週、{len(INSTRUMENTS)} 個標的）、"
        f"檢定 {T['m']} 組（BH 後成立 {T['n_sig']}）→ {dest}（{dest.stat().st_size / 1024:.0f} KB）")
    if site.get("usd"):
        W = site["weekly"]["usd"]
        log("[cot] 金額（億美元，對沖基金口徑最新一週）：" + "、".join(
            f"{n} {W[m][-1] if W[m][-1] is not None else '留空'}" for m, n in MARKETS))
    return err


# ───────────────────────── Markdown（給團隊） ─────────────────────────

def _f(v, nd=1, sign=False, suf=""):
    if v is None:
        return "—"
    return (f"{v:+,.{nd}f}" if sign else f"{v:,.{nd}f}") + suf


def _name(iid):
    return INST[iid]["name"] if iid in INST else "全部標的合併"


def _md_crisis_old(site):
    """2006 起前 10 大（規格 F）的危機段表；沒有長歷史結果時用（自我測試）。"""
    L = []
    L += ["", "## 危機段：段前 4 週 → 段內低點，四大市場熱錢部位怎麼變", "",
          "數字＝市場內各標的「淨部位占未平倉比」（依合成方向）的平均變化，單位：個百分點；括號裡是合成 z 分數的變化（2008-12 起才有）。這是描述，不是因果。", "",
          "| 危機段 | 段前 4 週 → 低點 | 外匯 | 債券 | 股票 | 商品 |", "|---|---|---|---|---|---|"]
    for c in site["crisis"]:
        cells = []
        for m, _ in MARKETS:
            x = c["markets"][m]
            cells.append(_f(x["d_pos"], 1, True) + (f"（z {_f(x['d_z'], 2, True)}）" if x["d_z"] is not None else ""))
        L.append(f"| {c['name']}（S&P 500 −{c['dd']}%） | {c['pre_rep']} → {c['trough_rep']}（{c['weeks']} 週） | " + " | ".join(cells) + " |")
    L.append("")
    for c in site["crisis"]:
        if c["text"]:
            L.append(f"- {c['name']}：{c['text']}")
    CS = site.get("crisis_summary")
    if CS and CS.get("text"):
        L += ["", "### 跨危機總結", ""] + [f"- {t}" for t in CS["text"]]
        L += ["", "| 市場 | 下降段數 | 中位數變化（個百分點） | 最先轉向段數 |", "|---|---|---|---|"]
        for m, nm in MARKETS:
            x = CS["markets"][m]
            L.append(f"| {nm} | {x['n_down']}／{x['n']} | {_f(x['median'], 1, True)} | {CS['first'][m]} |")
    return L


def markdown(site):
    L = ["# 四大市場熱錢部位（CFTC 持倉報告）", ""]
    L.append(f"資料期間 {site['first']}～{site['data_until']}（{site['n_weeks']} 週，每週二的部位）。來源：{site['sources']['cot']}；{site['sources']['prices']}。")
    L += ["", "## 限制（會改變結論，請一起看）", ""] + [f"- {t}" for t in site["limits"]]
    L += ["", "## 四大市場分類與標的清單", "",
          "| 市場 | 標的 | 誰的部位 | CFTC 代碼 | 有資料 | 檢定用價格 |", "|---|---|---|---|---|---|"]
    for x in site["insts"]:
        codes = " → ".join(f"{c['code']}" + (f"（{c['a'] or '起'}～{c['b'] or '今'}）" if c["a"] or c["b"] else "") for c in x["codes"])
        L.append(f"| {MARKET_NAME[x['m']]} | {x['name']} | {x['who']} | {codes} | {x['first']}～{x['last']}（{x['weeks']} 週） | "
                 f"{x['px'] or '沒有（不做檢定）'} |")
    L += ["", "合成方向：" + "；".join(f"{m['name']}＝{m['dir']}" for m in site["markets"]) + "。", ""]
    L += [f"- {t}" for t in site["list_notes"]]
    if site.get("crisis_rules"):
        from . import cot_long as CL
        L += CL.markdown(site).split("\n")
    else:
        L += _md_crisis_old(site)
    for c in site["crisis"]:
        if c.get("story"):
            L += ["", f"### {c['name']}（詳細敘述，由規則從資料產生）", ""] + [f"{k}. {t}" for k, t in enumerate(c["story"], 1)]
    T = site["test"]
    L += ["", "## 事前登記的檢定：部位極端之後是延續還是反轉？", "", f"**{T['verdict']}**", "",
          f"判準（2026-11-21 先 commit 再跑）：{T['prereg']['signal']}；{T['prereg']['entry_rule']}；{T['prereg']['entry']}；{T['prereg']['null']}；{T['prereg']['multiple']}。", "", f"登記後的改動：{T.get('post_reg', '無')}", "",
          "| 標的 | 極端 | 期間 | 事件數 | 延續方向平均 | 延續比例 | 隨機 90% 範圍 | p | BH q | 判定 |", "|---|---|---|---|---|---|---|---|---|---|"]
    for c in T["cells"] + T["pooled"]:
        u = "bp" if c["unit"] == "bp" else ("σ" if c["unit"] == "σ" else "%")
        L.append(f"| {_name(c['inst'])} | {dict(SIDES)[c['side']]} | {c['h']} 週 | {c['n']} | {_f(c.get('mean'), 2, True, ' ' + u)} | "
                 f"{_f(c.get('hit'), 0, False, '%')} | {_f(c.get('null_lo'), 2, True)}～{_f(c.get('null_hi'), 2, True)} | {_f(c.get('p'), 3)} | {_f(c.get('q'), 3)} | {c.get('verdict')} |")
    L += ["", "## 現在熱錢在哪裡（最新一週，3 年百分位由高到低）", "",
          f"> {T['verdict']}", "", "| 標的 | 市場 | 部位日 | 淨部位占未平倉比 | 3 年百分位 | 近 13 週變化 | Asset Manager 占比 |", "|---|---|---|---|---|---|---|"]
    for x in sorted(site["now"], key=lambda x: -(x["pct"] if x["pct"] is not None else -1)):
        L.append(f"| {INST[x['id']]['name']} | {MARKET_NAME[x['m']]} | {x['date']} | {_f(x['npct'], 1, True, '%')} | {_f(x['pct'], 0)} | "
                 f"{_f(x['chg13'], 1, True)} | {_f(x['am'], 1, True, '%')} |")
    L += ["", "會議提到的「債券可能有布局價值、黃金不宜追高」：這裡只能拿上面的檢定對照——" + site["meeting"], ""]
    U = site.get("usd")
    if U:                                              # 規格 Z：金額（億美元）
        L += ["## 淨部位換算成金額（" + U["unit"] + "）", "", "限制（會改變讀法，請一起看）：", ""] + [f"- {t}" for t in U["caveats"]]
        L += ["", "| 口徑 | 部位日 | " + " | ".join(n for _, n in MARKETS) + " | 債券裡：聯邦基金 | 債券裡：美債期貨 |", "|---|---|" + "---:|" * (len(MARKETS) + 2)]
        for tag, nm, W in (("tff", "對沖基金口徑", site["weekly"]), ("long", "大型投機客口徑", (site.get("long") or {}).get("weekly") or {})):
            if "usd" not in W:
                continue
            bs = (U.get("bond_split") or {}).get(tag) or {}
            for k in range(max(0, len(W["dates"]) - 4), len(W["dates"])):
                L.append(f"| {nm} | {W['dates'][k]} | " + " | ".join(_f(W["usd"][m][k], 1, True) for m, _ in MARKETS)
                         + f" | {_f((bs.get('ff') or [None] * (k + 1))[k], 1, True)} | {_f((bs.get('ust') or [None] * (k + 1))[k], 1, True)} |")
        L += ["", "各市場金額的第一週：" + "；".join(
            f"{nm} " + "、".join(f"{n} {U['first'][tag].get(m) or '沒有'}" for m, n in MARKETS) for tag, nm in (("tff", "對沖基金口徑"), ("long", "大型投機客口徑"))) + "。", "",
              "怎麼算：", ""] + [f"- {t}" for t in U["rules"]]
        L += ["", "| 標的 | 市場 | 一口的規模 | 用哪個價格 | 金額第一週（對沖基金口徑／大型投機客口徑） | 最新一週金額 |", "|---|---|---|---|---|---:|"]
        nowu = {x["id"]: x.get("usd") for x in site["now"]}
        for z in U["sizes"]:
            L.append(f"| {z['name']} | {MARKET_NAME[z['m']]} | {z['size_text']} | {z['price_text']} | {z['first_tff'] or '—'}／{z['first_long'] or '—'} | {_f(nowu.get(z['id']), 1, True)} |")
        if U.get("warnings"):
            L += ["", "這次的警告：", ""] + [f"- {t}" for t in U["warnings"]]
        L.append("")
    return "\n".join(L) + "\n"


def meeting_check(site):
    """會議看法（「債券可能有布局價值、黃金不宜追高」）的對照：只引用現在的位置與檢定結果，不下建議。"""
    now = {x["id"]: x for x in site["now"]}
    cell = {(c["inst"], c["side"], c["h"]): c for c in site["test"]["cells"]}

    def res(iid, side):
        c = cell.get((iid, side, 13))
        if not c or c.get("p") is None:
            return f"過去{dict(SIDES)[side]}的次數太少，沒有檢定"
        u = " bp" if c["unit"] == "bp" else "%"
        return (f"過去{dict(SIDES)[side]}之後 13 週 {c['n']} 次，延續方向平均 {c['mean']:+.2f}{u}"
                f"（隨機週 90% 範圍 {c['null_lo']:+.2f}～{c['null_hi']:+.2f}），判定「{c['verdict']}」")
    out = []
    for iid in ("gold", "ust10", "tbond"):
        x = now.get(iid)
        if not x or x["pct"] is None:
            continue
        t = f"{INST[iid]['name']}現在 3 年百分位 {x['pct']:.0f}（{x['date']}）"
        if x["pct"] >= PREREG["hi"]:
            t += "，在高檔；" + res(iid, "hi")
        elif x["pct"] <= PREREG["lo"]:
            t += "，在低檔；" + res(iid, "lo")
        else:
            t += "，不在極端，這個檢定不適用" + (f"（參考：{res(iid, 'hi')}）" if iid == "gold" else "")
        out.append(t)
    tail = ("債券的 Leveraged Funds 部位大多是基差交易的空單，百分位高只代表「空得比較少」，不等於看多。"
            + ("極端部位之後的走勢在歷史上和隨機週分不開，所以部位位置不能拿來支持或反駁這兩個看法。" if site["test"]["n_sig"] == 0 else ""))
    return "；".join(out) + "。" + tail


# ───────────────────────── 抽查、偷看檢查 ─────────────────────────

def check(day, code, cache=CACHE):
    """抽查一週一個合約：原始 zip 那一列的欄位（原樣）vs 整理後的數字。"""
    rows, _ = extract(cache=cache)
    P = prepare(rows)
    for rep in ("fin", "dis"):
        for name in [n for k, n in files_for(dt.datetime.now(TPE).year) if k == rep]:
            p = pathlib.Path(cache) / name
            if not p.exists():
                continue
            z = zipfile.ZipFile(p)
            for nm in z.namelist():
                with z.open(nm) as f:
                    for row in csv.DictReader(io.TextIOWrapper(f, encoding="latin-1", newline="")):
                        d = (row.get(DATE_COL) or "").strip()
                        if row.get("CFTC_Contract_Market_Code", "").strip() != code or f"20{d[:2]}-{d[2:4]}-{d[4:]}" != day:
                            continue
                        cols = FIN_COLS if rep == "fin" else DIS_COLS
                        print(f"原始檔 {name}：{row['Market_and_Exchange_Names'].strip()}（{row['Report_Date_as_YYYY-MM-DD'].strip()}）")
                        for k, v in cols.items():
                            if v:
                                print(f"  {v} = {row.get(v, '').strip()}")
                        x = next((i for i in INSTRUMENTS if any(c == code for c, _, _ in i["legs"])), None)
                        if x and day in P["dates"]:
                            i = P["dates"].index(day)
                            S = P["S"][x["id"]]
                            print(f"整理後（{x['name']}）：淨部位 {S['net'][i]}、占未平倉 {r(S['npct'][i], 3)}%、3 年百分位 {r(S['pct'][i], 1)}、z {r(S['z'][i], 3)}、"
                                  f"Asset Manager {r(S['am'][i], 3)}%、代碼 {S['code'][i]}")
                        return True
    print(f"原始檔裡找不到 {code} {day}")
    return False


def _sig(P, upto):
    """upto（含）以前每一週的百分位、z、合成（偷看檢查比的東西）。"""
    k = bisect.bisect_right(P["dates"], upto)
    return dict(pct={i: P["S"][i]["pct"][:k] for i in INST}, z={i: P["S"][i]["z"][:k] for i in INST},
                comp={m: P["comp"][m][:k] for m, _ in MARKETS}, pos={m: P["pos"][m][:k] for m, _ in MARKETS})


def _garble(rows, cut):
    """cut 之後的每一週：部位換成垃圾（多空對調再放大、未平倉減半）。"""
    out = {}
    for rep, R in rows.items():
        out[rep] = {}
        for (c, d), v in R.items():
            if d > cut and v.get("oi"):
                v = dict(v, lf_l=(v.get("lf_s") or 0) * 3 + 17, lf_s=(v.get("lf_l") or 0) // 2, oi=max(1, v["oi"] // 2))
            out[rep][(c, d)] = v
    return out


def leak_ok(rows, cuts=None, log=print):
    full = prepare(rows)
    cuts = cuts or full["dates"][200::97]
    bad = 0
    for cut in cuts:
        P2 = prepare(_garble(rows, cut))
        if _sig(full, cut) != _sig(P2, cut):
            bad += 1
            log(f"  偷看：{cut} 之後的資料改掉，{cut} 以前的百分位／z／合成變了")
    return bad == 0, len(cuts)


def leakcheck():
    rows, _ = extract()
    ok, n = leak_ok(rows)
    print(f"偷看檢查（真實資料）：{n} 個截斷週，{'全部一致' if ok else '有不一致'}")
    return ok


# ───────────────────────── 封閉自我測試 ─────────────────────────

def _fake_zip(rep, recs, fmt_old=False, units=None):
    """合成一個 CFTC 年度檔：recs＝[(代碼, ISO 日, oi, 多, 空, am多, am空)]。units＝{代碼: 合約單位欄文字}（給了才多一欄 Contract_Units）。"""
    if rep == "fin":
        head = ["Market_and_Exchange_Names", "As_of_Date_In_Form_YYMMDD", "Report_Date_as_YYYY-MM-DD", "CFTC_Contract_Market_Code",
                "Open_Interest_All", "Dealer_Positions_Long_All", "Asset_Mgr_Positions_Long_All", "Asset_Mgr_Positions_Short_All",
                "Lev_Money_Positions_Long_All", "Lev_Money_Positions_Short_All"]
    else:
        head = ["Market_and_Exchange_Names", "As_of_Date_In_Form_YYMMDD", "Report_Date_as_YYYY-MM-DD", "CFTC_Contract_Market_Code",
                "Open_Interest_All", "Prod_Merc_Positions_Long_All", "M_Money_Positions_Long_All", "M_Money_Positions_Short_All"]
    if units is not None:
        head = head + ["Contract_Units"]
    buf = io.StringIO()
    w = csv.writer(buf, quoting=csv.QUOTE_NONNUMERIC)
    w.writerow(head)
    for c, d, oi, lo, sh, al, as_ in recs:
        yymmdd = d[2:4] + d[5:7] + d[8:10]
        rd = f"{int(d[5:7])}/{int(d[8:10])}/{d[:4]} 0:00:00" if fmt_old else d
        tail = [units.get(c, "")] if units is not None else []
        if rep == "fin":
            w.writerow([f"FAKE {c} - EXCH", yymmdd, rd, c, f"{oi:>10}", 1, al, as_, lo, sh] + tail)
        else:
            w.writerow([f"FAKE {c} - EXCH", yymmdd, rd, c, oi, 1, lo, sh] + tail)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("f.txt", buf.getvalue())
    return b.getvalue()


def selftest():
    import shutil
    import tempfile
    os.environ[SEAL_ENV] = "1"                     # 封閉：build() 一律不連網
    fails = []

    def ok(cond, msg):
        print(("  OK   " if cond else "  FAIL ") + msg)
        if not cond:
            fails.append(msg)

    def snap():
        out = {}
        for d in (OUT_DIR, CACHE):
            if d.exists():
                for p in d.rglob("*"):
                    if p.is_file():
                        out[str(p)] = p.stat().st_mtime_ns
        return out
    before = snap()
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="cot_selftest_"))
    try:
        # (1) 抓取：速率、快取、封鎖即停、請求上限
        clock = [0.0]
        slept = []
        starts = []

        def sleep(s):
            slept.append(s)
            clock[0] += s
        body = _fake_zip("fin", [("099741", "2017-01-03", 100, 10, 5, 1, 1)])

        def getter(u):
            starts.append(clock[0])
            clock[0] += 0.3
            return 200, body
        fx = Fetcher(cache=tmp / "c1", getter=getter, sleep=sleep, clock=lambda: clock[0], log=lambda *a: None)
        for n in ("a.zip", "b.zip", "c.zip"):
            fx.get(n)
        ok(fx.n == 3 and all(b - a >= MIN_GAP - 1e-9 for a, b in zip(starts, starts[1:])), f"兩次請求開始時間至少相隔 {MIN_GAP} 秒")
        fx.get("a.zip")
        ok(fx.n == 3, "已快取的檔不重抓")
        fx2 = Fetcher(cache=tmp / "c2", getter=lambda u: (403, b"<html>blocked</html>"), sleep=sleep, clock=lambda: clock[0], log=lambda *a: None)
        try:
            fx2.get("x.zip")
            ok(False, "403 要停下")
        except Blocked:
            ok((tmp / "c2" / BLOCK_FILE).exists(), "403 → 停下並寫封鎖檔")
        try:
            fx2.get("y.zip")
            ok(False, "封鎖後 24 小時內不再送請求")
        except Blocked:
            ok(fx2.n == 1, "封鎖後 24 小時內不再送請求")
        fx3 = Fetcher(cache=tmp / "c3", getter=lambda u: (200, b"<html>not a zip</html>"), sleep=sleep, clock=lambda: clock[0], log=lambda *a: None)
        try:
            fx3.get("z.zip")
            ok(False, "不是 zip 要當成封鎖")
        except Blocked:
            ok(not (tmp / "c3" / "z.zip").exists(), "回應不是 zip → 當成封鎖頁、不寫快取")
        ok(len(files_for(2026)) == 22, "首次回補 22 個檔（< 60 次請求）")
        # (2) 日常更新：只在快取沒有最新一週時重抓、最多 3 次（含舊口徑當年度檔）、20 小時內不重問
        now = dt.datetime(2026, 11, 21, 9, 0, tzinfo=TPE)          # 週六上午：11-17（週二）的應該已公布
        ok(latest_expected(now) == "2026-11-17", "週六上午：最新應公布的部位日＝本週二")
        ok(latest_expected(dt.datetime(2026, 11, 20, 20, 0, tzinfo=TPE)) == "2026-11-10", "週五晚上（美東還沒公布）：還是上週二")
        c4 = tmp / "c4"
        c4.mkdir()
        old = _fake_zip("fin", [("099741", "2026-11-10", 100, 10, 5, 1, 1)])
        (c4 / "fut_fin_txt_2026.zip").write_bytes(old)
        (c4 / "fut_disagg_txt_2026.zip").write_bytes(_fake_zip("dis", [("088691", "2026-11-17", 100, 10, 5, 0, 0)]))
        calls = []

        def g4(u):
            calls.append(u)
            return 200, _fake_zip("fin", [("099741", "2026-11-17", 100, 10, 5, 1, 1)])
        fx4 = Fetcher(cache=c4, getter=g4, sleep=sleep, clock=lambda: clock[0], max_requests=UPDATE_MAX, log=lambda *a: None)
        update(log=lambda *a: None, fetcher=fx4, now=now, cache=c4)
        ok(len(calls) == 1 and calls[0].endswith("fut_fin_txt_2026.zip"), "日常更新只重抓還沒有最新一週的那個檔")
        fx5 = Fetcher(cache=c4, getter=g4, sleep=sleep, clock=lambda: clock[0], max_requests=UPDATE_MAX, log=lambda *a: None)
        update(log=lambda *a: None, fetcher=fx5, now=now + dt.timedelta(hours=1), cache=c4)
        ok(fx5.n == 0, "抓到最新一週之後不再抓")
        (c4 / "fut_fin_txt_2026.zip").write_bytes(old)
        fx6 = Fetcher(cache=c4, getter=g4, sleep=sleep, clock=lambda: clock[0], max_requests=UPDATE_MAX, log=lambda *a: None)
        update(log=lambda *a: None, fetcher=fx6, now=now + dt.timedelta(hours=2), cache=c4)
        ok(fx6.n == 0, f"{RETRY_HOURS} 小時內問過就不再問（公布延後、停擺時不會一直打）")
        # (3) 解析：兩種日期格式、只留清單裡的代碼、換代碼接起來
        recs = [("239742", "2008-09-09", 500, 60, 40, 0, 0), ("239742", "2008-09-16", 400, 1, 1, 0, 0), ("23977A", "2008-09-16", 700, 90, 20, 5, 1),
                ("999999", "2008-09-16", 9, 9, 9, 9, 9)]
        R = parse_zip(_fake_zip("fin", recs, fmt_old=True), "fin")
        ok(("239742", "2008-09-09") in R and ("999999", "2008-09-16") not in R, "2006–2016 檔（M/D/YYYY）用 YYMMDD 欄解析、只留清單裡的代碼")
        lr = leg_rows(INST["rty"], {"fin": R, "dis": {}})
        ok(lr["2008-09-09"]["code"] == "239742" and lr["2008-09-16"]["code"] == "23977A", "羅素 2000 依接點換代碼（2008-09-16 起取 ICE）")
        ok(R[("23977A", "2008-09-16")]["oi"] == 700, "數字欄前後有空白也讀得到")
        Ru = parse_zip(_fake_zip("fin", recs[:1], units={"239742": "(RUSSEL  2000 INDEX X $100) "}), "fin")
        ok(Ru[("239742", "2008-09-09")]["units"] == "(RUSSEL 2000 INDEX X $100)" and R[("239742", "2008-09-09")]["units"] == "",
           "合約單位欄照抄（多的空白併成一個）；原始檔沒有這一欄就是空字串")
        # (4) 百分位與 z：只用當週以前；合成方向（美元指數、VIX 反過來）
        start = dt.date(2006, 6, 13)
        W = 600
        wd = [_iso(start + dt.timedelta(weeks=i)) for i in range(W)]
        rng = np.random.default_rng(3)
        walk = {k: np.cumsum(rng.normal(0, 3, W)) for k in INST}
        walk["es"] = 60 * np.sin(2 * np.pi * np.arange(W) / 70) + rng.normal(0, 4, W)     # 來回擺盪：常進出極端（埋效果用）
        rows = {"fin": {}, "dis": {}}
        for x in INSTRUMENTS:
            code = x["legs"][-1][0]
            for i, d in enumerate(wd):
                lo = int(5000 + 40 * walk[x["id"]][i])
                rows[x["rep"]][(code, d)] = dict(oi=20000, lf_l=lo, lf_s=5000, am_l=3000, am_s=1000, name="FAKE")
        P = prepare(rows)
        S = P["S"]["eur"]
        k = next(i for i, v in enumerate(S["pct"]) if v is not None)
        ok(k == WIN_MIN - 1, f"3 年百分位要窗內 ≥ {WIN_MIN} 週才算（第一個在第 {k + 1} 週）")
        i = 400
        lo_ = bisect.bisect_right([_day(d).toordinal() for d in wd], _day(wd[i]).toordinal() - WIN_DAYS)
        w = [v for v in S["npct"][lo_:i + 1]]
        exp = 100.0 * (sum(1 for v in w if v < S["npct"][i]) + (sum(1 for v in w if v == S["npct"][i]) - 1) / 2) / (len(w) - 1)
        ok(abs(S["pct"][i] - exp) < 1e-9, "百分位＝3 年窗內（含當週）的名次")
        zz = [P["S"][k_]["z"][i] for k_ in ("eur", "jpy", "gbp", "chf", "aud", "cad", "mxn")] + [-P["S"]["dxy"]["z"][i]]
        ok(abs(P["comp"]["fx"][i] - sum(zz) / 8) < 1e-9, "外匯合成＝各標的 z 平均，美元指數反過來（做多外幣＝做空美元為正）")
        ez = [P["S"][k_]["z"][i] for k_ in ("es", "nq", "rty", "nk") if P["S"][k_]["z"][i] is not None] + [-P["S"]["vix"]["z"][i]]
        ok(P["S"]["rty"]["z"][i] is None and abs(P["comp"]["equity"][i] - sum(ez) / len(ez)) < 1e-9, "股票合成：VIX 期貨反過來；沒有資料的標的（這裡的羅素）不算進平均")
        good, n = leak_ok(rows, cuts=[wd[300], wd[450]], log=lambda *a: None)
        ok(good, f"偷看檢查：改掉某週之後的資料，那週以前的百分位／z／合成一位元都不變（{n} 個截斷週）")
        # 反過來確認偷看檢查抓得到偷看：故意用全期平均算的 z 會被抓到
        bad_rows = _garble(rows, wd[300])
        ok(_sig(prepare(rows), wd[500]) != _sig(prepare(bad_rows), wd[500]), "偷看檢查抓得到（截斷點之前比、之後改，要不一樣）")
        # (5) 起算日：部位日 +7 天；停擺週排除；沒到期不算
        pdays = [_iso(start + dt.timedelta(days=j)) for j in range(W * 7 + 30) if (start + dt.timedelta(days=j)).weekday() < 5]
        flat = np.linspace(100, 200, len(pdays))
        prices = {("d", "^GSPC"): (pdays, flat)}
        fr = fwd_returns(INST["es"], prices, ["2008-01-01"], 28)
        a = flat[bisect.bisect_left(pdays, "2008-01-08")]
        e_day = _day(pdays[bisect.bisect_left(pdays, "2008-01-08")]) + dt.timedelta(days=28)
        b = flat[bisect.bisect_right(pdays, _iso(e_day)) - 1]
        ok(abs(fr[0] - 100 * (b / a - 1)) < 1e-9, "報酬從部位日 7 天後的第一個收盤起算，到 28 天後以前最後一個收盤")
        ok(fwd_returns(INST["es"], prices, ["2013-10-08", "2019-01-08"], 28) == [None, None], "政府停擺期間的部位日不算")
        ok(fwd_returns(INST["es"], prices, [pdays[-3]], 28) == [None], "還沒到期的不算")
        ok(fwd_returns(INST["jpy"], {("d", "JPY=X"): (pdays, flat)}, ["2008-01-01"], 28)[0] < 0, "美元/日圓上漲＝日圓期貨下跌（反向報價取倒數）")
        bp = fwd_returns(INST["ust10"], {("d", "^TNX"): (pdays, np.linspace(5.0, 2.0, len(pdays)))}, ["2008-01-01"], 28)[0]
        ok(bp is not None and bp > 0, "殖利率下跌＝債券期貨上漲（−變動，bp）")
        # (6) 檢定：埋了延續效果要抓得到、純隨機不該一堆成立、同種子結果相同
        ent = set(entry_weeks(S["pct"], "hi"))
        valid = [i for i, v in enumerate(S["pct"]) if v is not None]
        ok(ent and all(not any(S["pct"][j] >= 90 for j in valid[valid.index(i) - 4:valid.index(i)]) for i in ent),
           f"進入極端：{len(ent)} 次，每次前 4 個有資料的週都不在同一個極端")
        prices_rw = {}
        for x in INSTRUMENTS:
            if x.get("px"):
                prices_rw[(x["px"][0], x["px"][1])] = (pdays, 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(pdays)))))
        T0 = run_test(P, prices_rw, draws=200)
        ok(T0["n_sig"] <= 2, f"純隨機價格：BH 後成立 {T0['n_sig']} 組（應該幾乎沒有）")
        T0b = run_test(P, prices_rw, draws=200)
        ok([c.get("p") for c in T0["cells"]] == [c.get("p") for c in T0b["cells"]], "事前定好的種子：重跑結果一位元相同")
        # 埋效果：E-mini S&P 每次高檔進入之後 13 週內漲 15%
        px = np.ones(len(pdays)) * 100.0
        es_ent = [P["dates"][i] for i in entry_weeks(P["S"]["es"]["pct"], "hi")]
        lift = np.zeros(len(pdays))
        for d in es_ent:
            j0 = bisect.bisect_left(pdays, _iso(_day(d) + dt.timedelta(days=7)))
            lift[j0:j0 + 70] += np.linspace(0, 0.15, len(lift[j0:j0 + 70]))
        px = px * np.exp(np.cumsum(rng.normal(0, 0.002, len(pdays)))) * np.exp(lift)
        prices_p = dict(prices_rw)
        prices_p[("d", "^GSPC")] = (pdays, px)
        T1 = run_test(P, prices_p, draws=200)
        c13 = next(c for c in T1["cells"] if c["inst"] == "es" and c["side"] == "hi" and c["h"] == 13)
        ok(c13.get("verdict") == "延續", f"埋了延續效果（{c13['n']} 次）：判定「{c13.get('verdict')}」、p＝{c13.get('p')}")
        sig, q = bh([0.001, 0.01, 0.03, 0.2, None, 0.9], 0.10)
        ok(sig == [True, True, True, False, False, False] and q[4] is None, "BH：None 不算進比較數，q＝0.10")
        # (7) 整套：網站資料與 Markdown（假 casestudy／policyflow）
        segs = [dict(id="s1", name="假危機", rank=1, start=wd[350], trough_date=wd[360], dd=30.0)]
        fed = [dict(m="2015-12", dir="up", bp=25), dict(m="2016-06", dir="up", bp=25), dict(m="2017-06", dir="up", bp=25), dict(m="2019-08", dir="down", bp=-25)]
        site = build_site(P, prices_rw, T0, segs, fed, [("x.zip", "abc", 1)])
        ok(site["crisis"] and site["crisis"][0]["weeks"] == 14 and "降最多" in site["crisis"][0]["text"], "危機段：段前 4 週 → 低點，寫出哪個市場降最多")
        # (7b) 危機段詳細敘述（規格 F，2026-11-25）：最先轉向、低點後不到 12 週、段內沒有事件不寫背景句
        ok(_first_turn(["a", "b", "c", "d", "e"], [0.0, 0.5, -0.9, 1.2, -3.0], 0, 4, 1.0) == dict(date="d", i=3, dir="up", d=1.2, wk=3),
           "最先轉向：段前 4 週之後第一次 |變化| > 1 個標準差的週（0.5、−0.9 不算，+1.2 算；方向＝上升）")
        ok(_first_turn(["a", "b", "c"], [0.0, 0.9, -1.0], 0, 2, 1.0) is None, "最先轉向：剛好 1 個標準差不算（要超過），到低點都沒有就是 None")
        ok(_first_turn(["a", "b", "c"], [0.0, 5.0, 5.0], 0, 2, None) is None, "最先轉向：標準差算不出來（歷史不夠）就不判定")
        dc = crisis_table(P, segs + [dict(id="s2", name="假尾段", rank=2, start=wd[585], trough_date=wd[594], dd=12.0, peak_date=wd[580], fall_days=30)],
                          prices_rw, [dict(date=wd[352], name="假事件甲", cat="x"), dict(date=wd[355], name="假事件乙", cat="x")],
                          [dict(m=wd[356][:7], dir="down", bp=-50)])
        d1, d2 = dc[0], dc[1]
        ok(4 <= len(d1["story"]) <= 6 and d1["story"][-1] == CR_CAVEAT and all(t.endswith("。") for t in d1["story"]),
           f"危機段敘述 4～6 句（{len(d1['story'])} 句）、最後一句常駐「不代表因果」")
        ok(d1["after"]["complete"] and d1["after"]["weeks"] == CR_POST and "低點後 12 週" in d1["story"][-3 if d1["fed_in"]["n"] or d1["events_in"] else -2],
           "低點後 12 週：資料夠就寫「低點後 12 週」")
        ok(not d2["after"]["complete"] and d2["after"]["weeks"] == 5 and any("還不到 12 週" in t for t in d2["story"]),
           f"低點後 12 週超過資料尾端：寫「還不到 12 週」（只有 {d2['after']['weeks']} 週）")
        ok(any(t.startswith("背景") and "假事件甲（" in t and "1 個月下調" in t and "-50 bp" in t for t in d1["story"]), "段內有事件與聯準會變動：背景句附日期、次數、累計 bp")
        ok(not any(t.startswith("背景") for t in d2["story"]), "段內沒有事件、聯準會也沒動：不寫背景句")
        ok(d1["win"][0] == wd[350 - CR_PRE] and d1["win"][1] == wd[360 + CR_POST] and len(d1["spx"]) == CR_PRE + 10 + CR_POST + 1
           and d1["spx"][CR_PRE - 4] == 0.0, "圖的週範圍＝段開始前 12 週到低點後 12 週；S&P 500 以段前 4 週那週的週五收盤為 0")
        tw = d1["turn"]
        ok(all(tw[m]["wk"] >= 1 and d1["pre_rep"] < tw[m]["date"] <= d1["trough_rep"] for m in tw)
           and d1["turn_order"] == sorted(tw, key=lambda m: (tw[m]["date"], [x for x, _ in MARKETS].index(m))), "最先轉向只在段前 4 週之後到低點之間找，依日期排")
        cs = crisis_summary(dc)
        ok(cs["n"] == 2 and all(cs["markets"][m]["n_down"] == sum(1 for c in dc if (c["markets"][m]["d_pos"] or 0) < 0) for m, _ in MARKETS)
           and "樣本只有 2 段" in cs["text"][-1], "跨危機總結：下降段數照數、寫明樣本只有 N 段")
        ok([(c["dir"], c["n"]) for c in site["fed"]] == [("up", 2), ("up", 1), ("down", 1)], "聯準會循環：同方向相隔 < 12 個月接成一段、相隔 12 個月另起一段")
        ok(len(site["now"]) == len(INSTRUMENTS), "現在熱度表每個標的一列")
        # (7c) 規格 Z：加上金額之後，既有的輸出一個字都不變（只多出金額鍵）
        from . import cot_usd as CU
        site_u = build_site(P, prices_rw, T0, segs, fed, [("x.zip", "abc", 1)], usd=CU.build_usd(P, None, px={}, info={}))
        txt0 = json.dumps(site, ensure_ascii=False, separators=(",", ":"))
        ok("usd" not in site and "usd" not in site["weekly"] and all("usd" not in x for x in site["now"]), "沒有給金額結果時，網站資料沒有任何金額鍵")
        ok(set(site_u) - set(site) == {"usd"} and set(site_u["weekly"]) - set(site["weekly"]) == {"usd"} and all("usd" in x for x in site_u["now"])
           and all(len(site_u["weekly"]["usd"][m]) == len(site_u["weekly"]["dates"]) for m, _ in MARKETS), "加上金額：只多出四個地方的金額鍵，每週金額和日期等長")
        site_u.pop("usd")
        site_u["weekly"].pop("usd")
        for x in site_u["now"]:
            x.pop("usd")
        ok(json.dumps(site_u, ensure_ascii=False, separators=(",", ":")) == txt0, "加上金額：把金額鍵拿掉後，和原本的輸出逐字相同（既有數字不變）")
        md = markdown(site)
        ok("基差交易" in md and "限制" in md and "事前登記" in md and "危機段" in md, "--md 有常駐限制、檢定、危機段")
        ok(site["test"]["verdict"].startswith("擁擠不代表") == (T0["n_sig"] == 0), "檢定沒有任何一組成立時，直接寫「擁擠不代表接下來會反轉或延續」")
        # (8) build() 在封閉狀態不連網
        c9 = tmp / "c9"
        c9.mkdir()
        (c9 / "fut_fin_txt_2017.zip").write_bytes(_fake_zip("fin", [(x["legs"][-1][0], d, 20000, 6000, 5000, 1, 1) for x in INSTRUMENTS if x["rep"] == "fin" for d in wd[:10]]))
        hits = []
        build(log=lambda *a: None, out_dir=tmp / "out", fetcher=Fetcher(cache=c9, getter=lambda u: hits.append(u) or (200, b"")),
              raw=tmp, root=tmp, cache=c9)
        ok(not hits and (tmp / "out" / "site.json").exists(), "封閉自我測試：build() 不送任何請求，照樣寫出網站資料")
        # (8b) 規格 Z 整條路：假原始檔（含合約單位欄）＋假價格快取 → build() → site.json 的金額＝手算
        c10, r10 = tmp / "c10", tmp / "r10"
        c10.mkdir(), r10.mkdir()
        umap = {x["legs"][-1][0]: list(CU.CONTRACTS[x["legs"][-1][0]]["units"])[0] for x in INSTRUMENTS}
        for rep_ in ("fin", "dis"):
            (c10 / ("fut_fin_txt_2017.zip" if rep_ == "fin" else "fut_disagg_txt_2017.zip")).write_bytes(_fake_zip(
                rep_, [(x["legs"][-1][0], d, 20000, 6000, 5000, 1, 1) for x in INSTRUMENTS if x["rep"] == rep_ for d in wd[:10]], units=umap))
        pdd = [_iso(_day(wd[0]) + dt.timedelta(days=j)) for j in range(-5, 80)]
        lvl = {"EURUSD=X": 1.1, "GBPUSD=X": 1.3, "AUDUSD=X": 0.65, "CHF=X": 0.9, "CAD=X": 1.4, "MXN=X": 20.0, "^RUT": 2000.0, "JPY=X": 160.0, "DX-Y.NYB": 100.0,
               "^GSPC": 3000.0, "^NDX": 10000.0, "^N225": 40000.0, "^VIX": 25.0, "CL=F": 80.0, "NG=F": 3.0, "GC=F": 2000.0, "SI=F": 25.0, "HG=F": 4.0,
               "ZC=F": 450.0, "ZS=F": 1200.0, "KE=F": 600.0}
        (r10 / "daily_cascade.json").write_text(json.dumps(dict(series={k: dict(dates=pdd, closes=[lvl[k]] * len(pdd)) for k in CU.CASCADE_SYMS})), encoding="utf-8")
        (c10 / CU.PX_FILE).write_text(json.dumps(dict(series={k: dict(dates=pdd, closes=[lvl[k]] * len(pdd)) for k in CU.YAHOO_SYMS})), encoding="utf-8")
        yh = []
        build(log=lambda *a: None, out_dir=tmp / "out10", fetcher=Fetcher(cache=c10, getter=lambda u: hits.append(u) or (200, b"")),
              raw=r10, root=tmp, cache=c10, px_getter=lambda sym, start: yh.append(sym) or [])
        s10 = json.loads((tmp / "out10" / "site.json").read_text(encoding="utf-8"))
        fx10 = 1000 * (125000 * 1.1 + 12500000 / 160 + 62500 * 1.3 + 125000 / 0.9 + 100000 * 0.65 + 100000 / 1.4 + 500000 / 20 - 1000 * 100)
        eq10 = 1000 * (50 * 3000 + 20 * 10000 + 100 * 2000 + 500 * 40000 / 160 - 1000 * 25)
        cm10 = 1000 * (1000 * 80 + 10000 * 3 + 100 * 2000 + 5000 * 25 + 25000 * 4 + 5000 * 4.5 + 5000 * 12 + 5000 * 6)
        W10 = s10["weekly"]["usd"]
        ok(not hits and not yh, "封閉自我測試：build() 也不抓 Yahoo 價格")
        ok(W10["bond"] == [56.0] * 10 and W10["fx"] == [round(fx10 / 1e8, 1)] * 10 and W10["equity"] == [round(eq10 / 1e8, 1)] * 10
           and W10["commodity"] == [round(cm10 / 1e8, 1)] * 10 and round(fx10 / 1e8, 1) == 5.0 and round(eq10 / 1e8, 1) == 6.5 and round(cm10 / 1e8, 1) == 6.5,
           f"整條路（原始檔合約單位欄 → 淨口數 → 價格 → 市場合計）＝手算：債券 56.0、外匯 5.0、股票 6.5、商品 6.5 億美元（得到 {[W10[m][0] for m, _ in MARKETS]}）")
        n10 = {x["id"]: x["usd"] for x in s10["now"]}
        ok(n10["dxy"] == 1.0 and n10["ff"] == 50.0 and n10["corn"] == 0.2 and n10["eur"] == 1.4 and n10["gold"] == 2.0,
           "標的熱度表的金額（原始方向，不反過來）：美元指數 +1.0、聯邦基金 50.0、玉米 0.2、歐元 1.4、黃金 2.0 億美元")
        ok(s10["usd"]["first"]["tff"] == {m: wd[0] for m, _ in MARKETS} and s10["usd"]["first"]["long"] == {m: None for m, _ in MARKETS}
           and "usd" not in ((s10.get("long") or {}).get("weekly") or {}), "各市場金額的第一週；沒有大型投機客口徑的資料就不加那一組")
        # (8c) 金額那一段出錯：既有的輸出照樣產出（沒有金額鍵、其他一字不差），build 回報錯誤（分析那邊記成部分失敗）
        real_bu = CU.build_usd

        def boom(*a, **k):
            raise RuntimeError("金額壞掉")
        CU.build_usd = boom
        try:
            e11 = build(log=lambda *a: None, out_dir=tmp / "out11", fetcher=Fetcher(cache=c10, getter=lambda u: hits.append(u) or (200, b"")),
                        raw=r10, root=tmp, cache=c10, px_getter=lambda sym, start: yh.append(sym) or [])
        finally:
            CU.build_usd = real_bu
        s11 = json.loads((tmp / "out11" / "site.json").read_text(encoding="utf-8"))
        s10b = json.loads(json.dumps(s10))
        s10b.pop("usd")
        s10b["weekly"].pop("usd")
        for x in s10b["now"]:
            x.pop("usd")
        ok(isinstance(e11, RuntimeError) and "usd" not in s11 and "usd" not in s11["weekly"] and s11 == s10b,
           "金額那一段出錯：網站資料照樣產出（沒有金額鍵，其他和有金額時一字不差），build 回報錯誤而不是整個當掉")
        # (8d) 不是離線時：7 個 Yahoo 代碼各問一次（走注入的假 getter）；Yahoo 那邊失敗只回報錯誤，金額照舊快取算；CFTC 與 Yahoo 各走各的
        gap0, CU.PX_GAP = CU.PX_GAP, 0.0
        try:
            cf, yh2 = [], []
            e12 = build(log=lambda *a: None, out_dir=tmp / "out12", offline=False, fetcher=Fetcher(cache=c10, getter=lambda u: cf.append(u) or (404, b"")),
                        raw=r10, root=tmp, cache=c10, px_getter=lambda sym, start: yh2.append(sym) or (_ for _ in ()).throw(RuntimeError("連不上")))
        finally:
            CU.PX_GAP = gap0
        s12 = json.loads((tmp / "out12" / "site.json").read_text(encoding="utf-8"))
        ok(yh2 == list(CU.YAHOO_SYMS) and all(u.startswith(BASE) for u in cf) and e12 is not None and s12["weekly"]["usd"] == s10["weekly"]["usd"]
           and json.loads((c10 / CU.PX_FILE).read_text(encoding="utf-8"))["series"]["EURUSD=X"]["closes"][0] == 1.1,
           "連網時：只多問 7 個 Yahoo 代碼各一次；Yahoo 失敗 → 價格快取不動、金額照舊快取算出來、build 回報錯誤")
        # (9) 規格 G（2026-11-26）：舊口徑、口徑並存、分期、標籤、危機／修正門檻、平時週
        from . import cot_long as CL
        CL.selftest(ok)
        # (10) 規格 Z（2026-12-06）：金額換算的手算例子、缺價格、不偷看、方向、四捨五入、守門、價格快取
        CU.selftest(ok)
        ok(before == snap(), "自我測試沒有寫正式 data/cot/、data/raw/cot/")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("SELFTEST " + ("PASSED" if not fails else f"FAILED（{len(fails)}）"))
    return not fails


def main(argv=None):
    ap = argparse.ArgumentParser(description="四大市場熱錢部位（CFTC 持倉報告）")
    ap.add_argument("--backfill", action="store_true", help="首次回補（手動，約 22 次請求）")
    ap.add_argument("--build", action="store_true", help="離線重算 data/cot/site.json（只讀快取，不連任何網站）")
    ap.add_argument("--md", action="store_true", help="印出給團隊的文字摘要（Markdown）")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--leakcheck", action="store_true")
    ap.add_argument("--check", nargs=2, metavar=("YYYY-MM-DD", "代碼"), help="抽查一週一個合約（只讀快取）")
    a = ap.parse_args(argv)
    if a.selftest:
        return 0 if selftest() else 1
    if a.leakcheck:
        return 0 if leakcheck() else 1
    if a.check:
        return 0 if check(*a.check) else 1
    if a.build:
        err = build(offline=True)
        return 0 if err is None else 3
    if a.md:
        site, _, _ = make_site()
        sys.stdout.write(markdown(site))
        return 0
    if a.backfill:
        try:
            backfill()
        except Blocked as e:
            print(f"[cot] 停下：{e}")
            return 2
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
