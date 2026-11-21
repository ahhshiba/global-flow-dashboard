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

python3 -m gfd.cot --backfill     首次回補（手動）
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
UPDATE_MAX = 2                                  # 日常更新每次最多幾次請求（金融＋分類的當年度檔）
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
    need = [(k, n) for k, n in files_for(now.year) if not fx.path(n).exists()]
    log(f"[cot] 回補：{len(files_for(now.year))} 個檔、還缺 {len(need)} 個（預計 {len(need)} 次請求、約 {len(need) * MIN_GAP:.0f} 秒以上）")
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
    dict(id="ust5", m="bond", name="5 年美債", rep="fin", legs=[("044601", None, None)], orient=1, px=("d", "^FVX", 1, "bp", "Yahoo ^FVX 5 年殖利率（−變動）")),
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
    "沒有價格就不做檢定：瑞郎、加幣、墨西哥披索（系統沒有這三個匯率）、2 年美債（沒有 2 年殖利率）、羅素 2000（沒有 ^RUT）。歐元、英鎊、澳幣只有近 15 年的週收盤，檢定只從 2011-11 起。",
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
                out[(c, iso)] = rec
    return out


def extract(fetcher=None, cache=CACHE, year_now=None, log=print):
    """讀全部已快取的 zip，取出清單裡的合約。每個 zip 的取出結果依內容雜湊快取在 cache/extract/（大檔解析一次約 10 秒）。
    回傳 (rows：{rep: {(代碼, 日): rec}}, files：[(檔名, 雜湊前 12 碼, 列數)])。"""
    cache = pathlib.Path(cache)
    year_now = year_now or dt.datetime.now(TPE).year
    rows = {"fin": {}, "dis": {}}
    files = []
    key = hashlib.sha1(",".join(CODES).encode()).hexdigest()[:8]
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
        net, npct, am, oi, code = [], [], [], [], []
        for d in dates:
            rec = lr.get(d)
            if not rec or not rec.get("oi") or rec.get("lf_l") is None or rec.get("lf_s") is None:
                net.append(None), npct.append(None), am.append(None), oi.append(None), code.append(None)
                continue
            nv = rec["lf_l"] - rec["lf_s"]
            net.append(nv)
            npct.append(100.0 * nv / rec["oi"])
            am.append(100.0 * (rec["am_l"] - rec["am_s"]) / rec["oi"] if rec.get("am_l") is not None and rec.get("am_s") is not None else None)
            oi.append(rec["oi"])
            code.append(rec["code"])
        pct, z = roll_stats(dates, npct)
        S[x["id"]] = dict(net=net, npct=npct, am=am, oi=oi, code=code, pct=pct, z=z)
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
