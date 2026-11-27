"""對沖基金業整體：五大市場放了多少（2026-11-27，規格 N）。

為什麼要這份資料：13F 只有美股多頭；單一對沖基金的整體配置不公開（Form PF 只交給監理機關）。
但 Form PF 的「合計」是公開的，而且按資產類別分——這是 13F 之外最接近「熱錢在各市場放多少」的官方資料。

資料來源（兩個站都不是 SEC；不需要金鑰）：
  1. 美國財政部 OFR Hedge Fund Monitor API（SEC Form PF 合格對沖基金的合計，季，2013Q1 起）
       目錄  https://data.financialresearch.gov/hf/v1/metadata/mnemonics
       序列  https://data.financialresearch.gov/hf/v1/series/full?mnemonic=<代碼>（回傳值＋metadata；每個代碼的定義一律用 metadata 原文，不從代碼名字猜）
  2. 聯準會 Enhanced Financial Accounts「Hedge Funds」資產負債表（季，2012Q4 起）
       說明頁 https://www.federalreserve.gov/releases/efa/efa-hedge-funds.htm
       資料   https://www.federalreserve.gov/releases/efa/all_hedge_funds_balance_sheet.csv

原始回應逐位元組存在 data/raw/hfagg/（OFR 每個代碼一檔＋目錄、Fed CSV＋說明頁），每次請求記在 requests.jsonl，
整理結果寫 data/hfagg/site.json（build 進 docs/data/hfagg.json，延後載入）。每個數字都可以從原始檔重算（--check）。

限制（網頁與 --md 常駐）：合計不是任何一家；名目曝險不是風險、多空加起來可以遠超過 100%；資料大約落後兩季且會修訂；
Form PF 與聯準會兩張表口徑不同、不能互相加減；這份統計沒有單獨的商品欄。

python3 -m gfd.hfagg --plan        只列出會抓哪些網址（不連網）
python3 -m gfd.hfagg --refresh     抓兩個來源（手動；約 140 次請求、間隔 ≥ 0.6 秒）
python3 -m gfd.hfagg --report      重算 data/hfagg/site.json 並印出一段摘要（只讀快取）
python3 -m gfd.hfagg --md          團隊摘要（Markdown）：最新一季五大市場、2013Q1 vs 最新、策略分群、每個代碼的原文定義
python3 -m gfd.hfagg --selftest    封閉自我測試（假回應，不連網、不寫正式 data/）
python3 -m gfd.hfagg --check FPF-ASSETCLASS_FX_LGNE_SUM 2026-06-30   抽查：原始檔那一格 vs site.json
"""
import argparse
import csv
import datetime as dt
import decimal
from decimal import Decimal, ROUND_HALF_UP
import io
import json
import os
import pathlib
import re
import shutil
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "hfagg"
OUT_DIR = ROOT / "data" / "hfagg"
COHORT_TOML = ROOT / "settings" / "knowledge" / "hf_cohort.toml"
SCALE_TOML = ROOT / "settings" / "knowledge" / "inst_scale.toml"
OFR_BASE = "https://data.financialresearch.gov/hf/v1/"
OFR_CATALOG = OFR_BASE + "metadata/mnemonics"
OFR_SERIES = OFR_BASE + "series/full?mnemonic="
OFR_PAGE = "https://www.financialresearch.gov/hedge-fund-monitor/datasets/fpf/"
FED_CSV = "https://www.federalreserve.gov/releases/efa/all_hedge_funds_balance_sheet.csv"
FED_PAGE = "https://www.federalreserve.gov/releases/efa/efa-hedge-funds.htm"
FED_DICT = "https://www.federalreserve.gov/releases/efa/all_hedge_funds_balance_sheet.txt"   # 說明頁連到的 Data Dictionary（單位寫在這裡）
UA = "global-flow-dashboard research tool"     # 通用名稱，不放任何人的聯絡資訊
MIN_GAP = 0.6                                   # 規格：請求間隔 ≥ 0.5 秒，多留一點
TPE = dt.timezone(dt.timedelta(hours=8))
STALE_DAYS = 7                                  # analyze：上次成功超過 7 天才嘗試更新
OFFLINE_ENV = "GFD_HFAGG_OFFLINE"
SEAL_ENV = "GFD_SELFTEST_SEALED"
FED_CSV_NAME = "fed_all_hedge_funds_balance_sheet.csv"
FED_PAGE_NAME = "fed_efa_hedge_funds.htm"
FED_DICT_NAME = "fed_all_hedge_funds_balance_sheet.txt"
OFR_PAGE_NAME = "ofr_fpf_datasets.htm"
CATALOG_NAME = "ofr_mnemonics.json"

# ───────────────────────── 要抓的代碼 ─────────────────────────
CLASSES = ("EQUITIES", "USGOV", "SOVEREIGN", "CREDIT", "IRD", "FX", "OTHER")
STRATS = ("EQUITY", "MACRO", "MULTI", "RV", "CREDIT", "EVENT", "FUTURES", "FOF", "OTHER")
SIZES = ("GAVN10", "GAVN11TO50", "GAVN51")


def wanted_codes():
    """規格列的代碼族（目錄裡沒有的代碼不抓，記在 fetch_status 的 missing）。"""
    out = []
    for c in CLASSES:
        out += [f"FPF-ASSETCLASS_{c}_{k}_SUM" for k in ("LGNE", "SGNE", "GNE", "N10_GNE")]
    out += [f"FPF-ASSETCLASS_{k}_SUM" for k in ("LEQYSEC", "SEQYSEC", "LEQYDERIV", "SEQYDERIV", "LTREASURY", "STREASURY")]
    out += ["FPF-ASSETCLASS_REPO_REPO_SUM", "FPF-ASSETCLASS_REPO_REVERSEREPO_SUM"]
    out += [f"FPF-ALLQHF_{k}" for k in ("NAV_SUM", "GAV_SUM", "GNE_SUM", "COUNT", "N10_GNE_PERCENT")]
    for s in SIZES:
        out += [f"FPF-ALLQHF_{s}_{k}" for k in ("CASHRATIO_AVERAGE", "LEVERAGERATIO_AVERAGE", "COUNT_AVERAGE", "SHARE_AVERAGE", "GAV_SHARE")]
    for s in STRATS:
        out += [f"FPF-STRATEGY_{s}_{k}" for k in ("COUNT", "GAV_SUM", "NAV_SUM", "GNE_SUM", "BORROWING_SUM",
                                                   "LEVERAGERATIO_GAVWMEAN", "LEVERAGERATIO_NAVWMEAN", "CASHRATIO_GAVWMEAN", "CASHRATIO_NAVWMEAN")]
    # 現金類：讀 metadata 原文判斷能不能當「現金」用（見 CASH_NOTE）
    out += [f"FPF-COLLATERALTYPE_{k}_COLLATERAL_SUM" for k in ("CASH", "SECURITIES", "OTHER")]
    return out


def plan(catalog=None):
    codes = wanted_codes() if catalog is None else [c for c in wanted_codes() if c in set(catalog)]
    return [OFR_CATALOG] + [OFR_SERIES + c for c in codes] + [OFR_PAGE, FED_CSV, FED_PAGE, FED_DICT]


# ───────────────────────── 抓取 ─────────────────────────

class FetchError(RuntimeError):
    pass


def _real_get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, (e.read() or b"")


class Fetcher:
    """get(url, check)：間隔 ≥ MIN_GAP、逾時、網路錯誤與 5xx 重試（指數退避），每次請求記 requests.jsonl。getter／sleep／clock 可注入（selftest）。"""

    def __init__(self, cache=RAW, getter=None, sleep=time.sleep, clock=time.monotonic, timeout=30, retries=2, deadline=None, log=print):
        self.cache = pathlib.Path(cache)
        self.getter = getter or _real_get
        self.sleep, self.clock = sleep, clock
        self.timeout, self.retries = timeout, retries
        self.deadline = deadline          # clock() 超過就不再送（analyze 日常更新用）
        self.log = log
        self.n = 0
        self.last = None

    def get(self, url, check=None):
        err = None
        for attempt in range(self.retries + 1):
            if self.deadline is not None and self.clock() > self.deadline:
                raise FetchError(f"這次的時間用完了（{url}）")
            if self.last is not None:
                gap = self.clock() - self.last
                if gap < MIN_GAP:
                    self.sleep(MIN_GAP - gap)
            self.last = self.clock()
            self.n += 1
            status, body, err = 0, b"", None
            try:
                status, body = self.getter(url, timeout=self.timeout)
                if status != 200:
                    raise FetchError(f"HTTP {status}")
                if check is not None:
                    check(body)
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                err = FetchError(f"連線失敗：{e!r}")
            except Exception as e:  # noqa: BLE001
                err = e if isinstance(e, FetchError) else FetchError(f"回應格式不對：{e!r}")
            self._logreq(url, status, len(body), err, attempt)
            if err is None:
                return body
            if 400 <= status < 500 and status not in (408, 429):
                break                                  # 4xx（除了逾時／太多請求）重試也沒用
            if attempt < self.retries:
                self.sleep(2.0 * (2 ** attempt))
        raise err

    def _logreq(self, url, status, size, err, attempt):
        try:
            self.cache.mkdir(parents=True, exist_ok=True)
            with open(self.cache / "requests.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(dict(at=dt.datetime.now(TPE).isoformat(timespec="seconds"), url=url, http=status, bytes=size,
                                        attempt=attempt, err=repr(err) if err else None), ensure_ascii=False) + "\n")
        except OSError:
            pass


def _check_catalog(body):
    d = json.loads(body)
    if not isinstance(d, list) or len(d) < 100 or not any(str(x).startswith("FPF-") for x in d):
        raise FetchError("OFR 目錄不是代碼清單")


def _check_series(code):
    def f(body):
        d = json.loads(body)
        v = d.get(code) if isinstance(d, dict) else None
        if not v or "metadata" not in v or not isinstance((v.get("timeseries") or {}).get("aggregation"), list):
            raise FetchError(f"OFR 回應裡沒有 {code} 的 timeseries／metadata")
    return f


def _check_fed_csv(body):
    head = "\n".join(body.decode("utf-8-sig", "replace").splitlines()[:5])
    if "Total assets" not in head:
        raise FetchError("聯準會 CSV 前幾列沒有 Total assets（格式變了？）")


def _check_fed_page(body):
    t = body.decode("utf-8", "replace")
    if "Hedge" not in t or "<html" not in t.lower():
        raise FetchError("聯準會說明頁不像那一頁")


def _check_fed_dict(body):
    if "billions of dollars" not in body.decode("utf-8", "replace"):
        raise FetchError("聯準會 Data Dictionary 裡沒有單位說明（格式變了？）")


def _check_ofr_page(body):
    if "Qualifying Hedge Fund" not in body.decode("utf-8", "replace"):
        raise FetchError("OFR Form PF 說明頁裡沒有 Qualifying Hedge Fund 的定義（格式變了？）")


def _atomic(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(p)


def _now():
    return dt.datetime.now(TPE)


def _load_json(p):
    try:
        return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None


FED_SAME_N = 2          # 聯準會 CSV 連續幾次檢查內容一樣，就改成 FED_SLOW_DAYS 才查一次（這張表已停止更新）
FED_SLOW_DAYS = 90


def _probe_key(body, code):
    """OFR 探測的比較鍵：(metadata 的 last_update, 最後一季日期)。"""
    v = json.loads(body)[code]
    agg = v["timeseries"]["aggregation"]
    return (v["metadata"].get("schedule", {}).get("last_update"), max((d for d, _ in agg), default=None))


def refresh(cache=RAW, fetcher=None, log=print, probe=False, now=None):
    """抓兩個來源。OFR 先抓到暫存資料夾、全部成功才整批換掉 ofr/（不會新舊混在一起）；其他檔各自成功才換。
    probe＝analyze 的日常更新（手動 --refresh 是 probe=False，全部重抓）：
      OFR：只送 1 次請求（FPF-ALLQHF_NAV_SUM 的 series/full），(last_update, 最後一季) 和快取一樣就只記檢查時間、不重抓；
           不一樣（新一季或修訂）才整批抓目錄＋全部代碼＋OFR 說明頁。
      聯準會：只抓 CSV 1 次、和快取逐位元組比；連續 FED_SAME_N 次一樣之後改成 FED_SLOW_DAYS 天才查一次；
           CSV 變了（或說明頁、字典不在）才補抓說明頁與 Data Dictionary。
    回傳 fetch_status（dict）；任一來源失敗時 status["errors"] 不是空的（舊快取保留）。"""
    cache = pathlib.Path(cache)
    fx = fetcher or Fetcher(cache=cache, log=log)
    t0 = time.monotonic()
    now = now or _now()
    old = _load_json(cache / "fetch_status.json") or {}
    st = dict(old)
    st.pop("fed", None)                 # 舊版的鍵（2026-11-27 第一版），改記在 pages
    st["attempt_at"] = now.isoformat(timespec="seconds")
    errors = []
    n0 = fx.n
    pages = []                          # 這次要抓的說明頁 (檔名, 網址, 檢查)
    # 1) OFR
    ofr_ok = False
    try:
        skip = False
        if probe and (cache / "ofr").exists():
            code = "FPF-ALLQHF_NAV_SUM"
            new_k = _probe_key(fx.get(OFR_SERIES + code, _check_series(code)), code)
            try:
                old_k = _probe_key((cache / "ofr" / f"{code}.json").read_bytes(), code)
            except (OSError, ValueError, KeyError):
                old_k = None
            st["ofr_probe"] = dict(at=now.isoformat(timespec="seconds"), remote=list(new_k), cached=list(old_k) if old_k else None)
            if new_k[0] and old_k == new_k and (cache / OFR_PAGE_NAME).exists():
                skip = True
                log(f"[hfagg] OFR 沒有新資料（last_update {new_k[0]}、最後一季 {new_k[1]}），不重抓其他代碼")
        if not skip:
            cat_body = fx.get(OFR_CATALOG, _check_catalog)
            catalog = set(json.loads(cat_body))
            codes = [c for c in wanted_codes() if c in catalog]
            missing = [c for c in wanted_codes() if c not in catalog]
            cache.mkdir(parents=True, exist_ok=True)
            stage = pathlib.Path(tempfile.mkdtemp(prefix=".stage-ofr-", dir=cache))
            try:
                for c in codes:
                    (stage / f"{c}.json").write_bytes(fx.get(OFR_SERIES + c, _check_series(c)))
                dest = cache / "ofr"
                bak = cache / ".ofr-old"
                if bak.exists():
                    shutil.rmtree(bak)
                if dest.exists():
                    dest.rename(bak)
                stage.rename(dest)
                os.chmod(dest, 0o755)            # mkdtemp 建的是 0700
                if bak.exists():
                    shutil.rmtree(bak)
                _atomic(cache / CATALOG_NAME, cat_body)
            finally:
                if stage.exists():
                    shutil.rmtree(stage, ignore_errors=True)
            st["ofr"] = dict(ok_at=now.isoformat(timespec="seconds"), codes=len(codes), missing=missing)
            pages.append((OFR_PAGE_NAME, OFR_PAGE, _check_ofr_page))
        else:
            st.setdefault("ofr", {})["ok_at"] = now.isoformat(timespec="seconds")
        ofr_ok = True
    except Exception as e:  # noqa: BLE001
        errors.append(f"OFR：{e}")
        log(f"[hfagg] 警告：OFR 抓取失敗，保留舊快取：{e!r}")
    # 2) 聯準會
    fed_ok = True
    fc = dict(st.get("fed_check") or {})
    due = True
    if probe and (cache / FED_CSV_NAME).exists() and fc.get("same", 0) >= FED_SAME_N:
        age = _age_days(fc.get("at"), now)
        due = age is None or age >= FED_SLOW_DAYS
    if due:
        try:
            body = fx.get(FED_CSV, _check_fed_csv)
            try:
                same = (cache / FED_CSV_NAME).read_bytes() == body
            except OSError:
                same = False
            _atomic(cache / FED_CSV_NAME, body)
            st.setdefault("pages", {})[FED_CSV_NAME] = now.isoformat(timespec="seconds")
            fc = dict(at=now.isoformat(timespec="seconds"), same=(fc.get("same", 0) + 1) if same else 0,
                      changed_at=fc.get("changed_at") if same else now.isoformat(timespec="seconds"))
            if not probe or not same or not (cache / FED_PAGE_NAME).exists() or not (cache / FED_DICT_NAME).exists():
                pages += [(FED_PAGE_NAME, FED_PAGE, _check_fed_page), (FED_DICT_NAME, FED_DICT, _check_fed_dict)]
        except Exception as e:  # noqa: BLE001
            fed_ok = False
            errors.append(f"{FED_CSV_NAME}：{e}")
            log(f"[hfagg] 警告：{FED_CSV_NAME} 抓取失敗，保留舊快取：{e!r}")
    else:
        log(f"[hfagg] 聯準會 CSV 已連續 {fc.get('same')} 次沒變（這張表已停止更新），{FED_SLOW_DAYS} 天才再查（上次 {fc.get('at')}）")
    st["fed_check"] = fc
    if not probe and (OFR_PAGE_NAME, OFR_PAGE, _check_ofr_page) not in pages:
        pages.append((OFR_PAGE_NAME, OFR_PAGE, _check_ofr_page))
    for name, url, chk in pages:
        try:
            _atomic(cache / name, fx.get(url, chk))
            st.setdefault("pages", {})[name] = now.isoformat(timespec="seconds")
        except Exception as e:  # noqa: BLE001
            fed_ok = False
            errors.append(f"{name}：{e}")
            log(f"[hfagg] 警告：{name} 抓取失敗，保留舊快取：{e!r}")
    st["errors"] = errors
    st["requests"] = fx.n - n0
    st["seconds"] = round(time.monotonic() - t0, 1)
    if ofr_ok and fed_ok:
        st["ok_at"] = now.isoformat(timespec="seconds")
    try:
        _atomic(cache / "fetch_status.json", json.dumps(st, ensure_ascii=False, indent=1).encode("utf-8"))
    except OSError:
        pass
    return st


# ───────────────────────── 讀快取 ─────────────────────────

MARKETS = (   # (id, 中文名, OFR 資產類別)；債市三類分開存、網頁可展開；利率衍生品另列一行不併入債市
    ("equity", "股市", ("EQUITIES",)),
    ("bonds", "債市", ("USGOV", "SOVEREIGN", "CREDIT")),
    ("fx", "匯市", ("FX",)),
    ("commodity", "商品", ()),            # 沒有單獨的欄：不放數字（2026-11-27 主對話裁示），商品在「其他」整類裡、另成一列
    ("cash", "現金", ()),
    ("ird", "利率衍生品", ("IRD",)),
    ("other", "其他（含商品，拆不開）", ("OTHER",)),
)
SEEN_SUBJ = {"other": "「其他」類（含商品、MBS、不動產、美元存款）"}
NULL_QUOTE = "Blank or null values are intentional to avoid potential disclosure of proprietary information of individual filers."
CLASS_ZH = {"EQUITIES": "股票", "USGOV": "美國政府債（含公債期貨、市政債、GSE）", "SOVEREIGN": "外國主權債", "CREDIT": "信用（公司債、槓桿貸款、CDS、結構型）",
            "IRD": "利率衍生品（10 年期約當）", "FX": "外匯", "OTHER": "其他（MBS、ABCP、商品、不動產、美元現金存款）"}
STRAT_ZH = {"EQUITY": "股票", "MACRO": "總經", "MULTI": "多策略", "RV": "相對價值", "CREDIT": "信用", "EVENT": "事件驅動",
            "FUTURES": "管理期貨", "FOF": "組合基金（投資其他基金）", "OTHER": "其他"}
SIZE_ZH = {"GAVN10": "前 10 大", "GAVN11TO50": "第 11～50 大", "GAVN51": "第 51 名以後"}
# 原文句子（從快取的說明頁裡找；找不到就標「原文沒找到」，不改寫）
OFR_QUOTES = {
    "qhf": "A Qualifying Hedge Fund is any hedge fund with net assets of at least $500 million that is advised by a Large Hedge Fund Adviser.",
    "lhfa": "Large Hedge Fund Advisers, according to SEC Form PF, have at least $1.5 billion in hedge fund assets under management across one or more funds.",
    "filing": "Large Hedge Fund Advisers file quarterly within 60 days after the advisers' fiscal quarter-end.",
    "revision": "the Hedge Fund Monitor’s historical aggregate measures are subject to revision due to amended filings.",
    "multi": "We classify funds with less than 75% of assets concentrated in a single strategy as multi-strategy.",
    "other": "Other is a roll-up of several asset classes including mortgage-backed securities, asset-backed commercial paper, commodity exposures (physical and synthetic), real estate, and dollar-denominated cash deposits.",
    "masked": "Masked data are displayed as blank values within charts and null values within data downloads via the API.",
}
FED_QUOTES = {
    "discontinued": "With these improvements to the Financial Accounts, the hedge fund EFA project has been discontinued.",
    "scope": "this table presents data on all hedge funds that file Form PF, both domestic and foreign.",
    "deriv": "The first part of the table reports the long position for the respective asset categories, with derivative exposure being excluded.",
    "memo": "A memo item reports total long derivative exposure.",
    "diff": "Different methodological choices and revisions to Form PF filings can lead to small differences between the hedge funds’ aggregate balance sheet presented here and the SEC’s private fund statistics.",
}
FED_GROUPS = (   # (id, 中文名, CSV 欄)
    ("cash", "現金類（外幣＋存款＋其他約當現金＋貨幣基金）", ("Foreign currency; asset", "Deposits; asset", "Other cash and cash equivalents; asset", "Money market fund shares; asset")),
    ("repo", "附買回（借錢給別人、收證券當擔保）", ("Security repurchase agreements; asset",)),
    ("treasury", "美國公債", ("Treasury securities; asset",)),
    ("corp", "公司債與外國債", ("Corporate and foreign bonds; asset",)),
    ("otherdebt", "其他債券", ("Other debt securities; asset",)),
    ("loans", "放款（含槓桿貸款）", ("Total loans; asset",)),
    ("equity", "股票", ("Corporate equities; asset",)),
    ("misc", "其他資產", ("Miscellaneous assets; asset",)),
)
FED_DERIV = "Derivatives (long value)"
FED_TOTAL = "Total assets"
FED_NET = "Total net assets"
FED_LIAB = "Total liabilities"


def _page_text(p):
    import html as H
    try:
        t = pathlib.Path(p).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    t = re.sub(r"(?s)<script.*?</script>|<style.*?</style>|<!--.*?-->", " ", t)
    t = H.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"\s+", " ", t)


def _quotes(text, want, url):
    return {k: dict(quote=q, url=url, found=q in text) for k, q in want.items()}


def load_ofr(cache=RAW):
    """{代碼: dict(obs={日期: 值或 None}, meta=原始 metadata)}；只讀 data/raw/hfagg/ofr/*.json。"""
    out = {}
    d = pathlib.Path(cache) / "ofr"
    for p in sorted(d.glob("FPF-*.json")) if d.exists() else []:
        code = p.stem
        v = json.loads(p.read_text(encoding="utf-8"), parse_float=Decimal)[code]   # 原文的十進位數字原樣保留（不經二進位浮點）
        out[code] = dict(obs={a: b for a, b in v["timeseries"]["aggregation"]}, meta=v["metadata"])
    return out


def _fed_q(s):
    m = re.fullmatch(r"(\d{4}):Q([1-4])", s.strip())
    if not m:
        raise ValueError(f"聯準會 CSV 的日期格式不對：{s!r}")
    y, q = int(m.group(1)), int(m.group(2))
    return f"{y}-{('03-31', '06-30', '09-30', '12-31')[q - 1]}"


def load_fed(cache=RAW):
    """(欄名清單, [{欄: 值}]（Date 已轉成季末日期）, {欄: 字典原文})。"""
    p = pathlib.Path(cache) / FED_CSV_NAME
    if not p.exists():
        return None
    rd = csv.reader(io.StringIO(p.read_text(encoding="utf-8-sig")))
    head = [h.strip() for h in next(rd)]
    rows = []
    for r in rd:
        if not r or not r[0].strip():
            continue
        x = {"Date": _fed_q(r[0])}
        for h, v in zip(head[1:], r[1:]):
            v = v.strip()
            x[h] = Decimal(v) if v not in ("", "NA", "ND") else None
        rows.append(x)
    dic = {}
    dp = pathlib.Path(cache) / FED_DICT_NAME
    if dp.exists():
        for line in dp.read_text(encoding="utf-8", errors="replace").splitlines():
            if ":" in line and "\t" in line:
                k, v = line.split(":\t", 1) if ":\t" in line else line.split(":", 1)
                dic[_colkey(k)] = v.strip()
    return head, rows, dic


def _colkey(name):
    """欄名正規化（CSV 與 Data Dictionary 的空白不一致，例：「…domestic prime brokerages ; liability」）：連續空白變一個、分號前的空白拿掉。"""
    return re.sub(r"\s+;", ";", re.sub(r"\s+", " ", name.strip()))


def fed_def(dic, col):
    return dic.get(_colkey(col))


def qlabel(d):
    y, m = int(d[:4]), int(d[5:7])
    return f"{y}Q{(m + 2) // 3}"


# ───────────────────────── 整理 ─────────────────────────

def r2(v, nd=2):
    return None if v is None else round(float(v), nd)


# 四捨五入規則（全檔一致，2026-11-27 稽核後）：數字一律用 decimal 的 ROUND_HALF_UP（.x5 進位、負數往離 0 的方向），
# 從「沒有四捨五入過」的值格式化一次：OFR／Fed 原始數字用 Decimal 讀進來，比例＝Decimal(原始)×100÷Decimal(分母)（28 位有效數字），
# 變化量＝兩端原始比例相減後才四捨五入。site.json 存的比例是「比例四捨五入到小數 10 位」的數字（給圖表與網頁）；
# 網頁顯示時用同一規則對 JSON 數字的十進位字串做 .x5 進位（27-hfagg.js 的 hfRound）。
DCTX = decimal.Context(prec=28)
Q10 = Decimal("1e-10")


def D(v):
    if v is None or isinstance(v, Decimal):
        return v
    if isinstance(v, int):
        return Decimal(v)
    return Decimal(repr(float(v)))


def dq(v, nd=1):
    """ROUND_HALF_UP 到 nd 位；四捨五入成 0 時不帶負號。"""
    if v is None:
        return None
    x = D(v).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP)
    return abs(x) if x == 0 else x


def fnum(v, nd=1, suf="", sign=False, comma=False):
    x = dq(v, nd)
    if x is None:
        return "—"
    return (f"{x:+,}" if sign and comma else f"{x:+}" if sign else f"{x:,}" if comma else f"{x}") + suf


def pct(a, b):
    """精確比例（Decimal，未四捨五入）；寫進 site.json 前由 _jsonable 轉成小數 10 位的 float。"""
    if a is None or b is None or b == 0:
        return None
    return DCTX.divide(D(a) * 100, D(b))


def _jsonable(o):
    if isinstance(o, Decimal):
        return float(o.quantize(Q10, rounding=ROUND_HALF_UP)) if o == o.to_integral_value() or abs(o) < Decimal("1e15") else float(o)
    if isinstance(o, dict):
        return {k: _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    return o


def _seen(label, dates, vals, unit="%", nd=1):
    """規則產生的「看到什麼」：起點→最新、最高最低各在哪一季、2019Q4→2020Q1、2021Q4→2022Q4。只講數字。"""
    pts = [(d, v) for d, v in zip(dates, vals) if v is not None]
    if len(pts) < 2:
        return f"{label}：資料不足（{len(pts)} 季）。"
    pts = [(d, D(v)) for d, v in pts]
    f = lambda v: fnum(v, nd, unit)
    (d0, v0), (d1, v1) = pts[0], pts[-1]
    hi = max(pts, key=lambda x: x[1])
    lo = min(pts, key=lambda x: x[1])
    pp = "個百分點" if unit == "%" else unit
    s = f"{label}：{qlabel(d0)} {f(v0)} → {qlabel(d1)} {f(v1)}（{fnum(v1 - v0, nd, sign=True)} {pp}）；最高 {f(hi[1])}（{qlabel(hi[0])}）、最低 {f(lo[1])}（{qlabel(lo[0])}）"
    m = dict(pts)
    for a, b in (("2019-12-31", "2020-03-31"), ("2021-12-31", "2022-12-31")):
        if m.get(a) is not None and m.get(b) is not None:
            s += f"；{qlabel(a)}→{qlabel(b)} {f(m[a])}→{f(m[b])}（{fnum(m[b] - m[a], nd, sign=True)}）"
    return s + "。"


def _def(code, ofr, fetched):
    m = ofr[code]["meta"]
    d = m.get("description") or {}
    return dict(name=d.get("name"), notes=d.get("notes"), description=d.get("description") or None, unit=(m.get("unit") or {}).get("name"),
                last_update=(m.get("schedule") or {}).get("last_update"), start=(m.get("schedule") or {}).get("start_date"),
                url=OFR_SERIES + code, fetched=fetched)


def _recon(name, rows, tol, unit):
    """rows＝[(季, 左, 右)]：|左−右| ≤ tol 算相符。回傳摘要（逐季不相符的列出來）。"""
    ok = [(q, D(a), D(b)) for q, a, b in rows if a is not None and b is not None]
    bad = [dict(q=qlabel(q), left=r2(a, 3), right=r2(b, 3), diff=r2(a - b, 3)) for q, a, b in ok if abs(a - b) > tol]
    return dict(check=name, n=len(ok), n_bad=len(bad), max_abs_diff=r2(max((abs(a - b) for _, a, b in ok), default=None), 3),
                tol=tol, unit=unit, bad=bad[:12], ok=not bad and len(ok) > 0)


def make_site(cache=RAW, cohort_path=COHORT_TOML, scale_path=SCALE_TOML, today=None):
    cache = pathlib.Path(cache)
    today = today or _now().date()
    ofr = load_ofr(cache)
    if "FPF-ALLQHF_NAV_SUM" not in ofr:
        raise FileNotFoundError("沒有 OFR 快取 data/raw/hfagg/ofr/（先執行 python3 -m gfd.hfagg --refresh）")   # 不放絕對路徑（會進公開版）
    st = _load_json(cache / "fetch_status.json") or {}
    f_ofr = (st.get("ofr") or {}).get("ok_at")
    dates = sorted(d for d, v in ofr["FPF-ALLQHF_NAV_SUM"]["obs"].items())
    S = lambda code: [ofr[code]["obs"].get(d) if code in ofr else None for d in dates]
    used = set()

    def U(code):
        used.add(code)
        return S(code)

    nav = U("FPF-ALLQHF_NAV_SUM")
    gav, gne, cnt = U("FPF-ALLQHF_GAV_SUM"), U("FPF-ALLQHF_GNE_SUM"), U("FPF-ALLQHF_COUNT")
    to_pct = lambda xs: [pct(x, n) for x, n in zip(xs, nav)]
    cls = {}
    for c in CLASSES:
        L, Sx, G = U(f"FPF-ASSETCLASS_{c}_LGNE_SUM"), U(f"FPF-ASSETCLASS_{c}_SGNE_SUM"), U(f"FPF-ASSETCLASS_{c}_GNE_SUM")
        N10 = U(f"FPF-ASSETCLASS_{c}_N10_GNE_SUM")
        cls[c] = dict(id=c.lower(), name=CLASS_ZH[c], long_usd=L, short_usd=Sx, gross_usd=G,
                      long=to_pct(L), short=to_pct(Sx), net=[pct(None if a is None or b is None else a - b, n) for a, b, n in zip(L, Sx, nav)],
                      top10=N10, codes=dict(long=f"FPF-ASSETCLASS_{c}_LGNE_SUM", short=f"FPF-ASSETCLASS_{c}_SGNE_SUM",
                                            gross=f"FPF-ASSETCLASS_{c}_GNE_SUM", top10=f"FPF-ASSETCLASS_{c}_N10_GNE_SUM"))
    # 股票拆現貨／衍生品，美國公債（USGOV 的子集）
    eq_parts = []
    for key, nm, lc, sc in (("eqsec", "股票現貨", "FPF-ASSETCLASS_LEQYSEC_SUM", "FPF-ASSETCLASS_SEQYSEC_SUM"),
                            ("eqderiv", "股票衍生品", "FPF-ASSETCLASS_LEQYDERIV_SUM", "FPF-ASSETCLASS_SEQYDERIV_SUM")):
        L, Sx = U(lc), U(sc)
        eq_parts.append(dict(id=key, name=nm, long_usd=L, short_usd=Sx, long=to_pct(L), short=to_pct(Sx),
                             net=[pct(None if a is None or b is None else a - b, n) for a, b, n in zip(L, Sx, nav)], codes=dict(long=lc, short=sc)))
    LT, ST = U("FPF-ASSETCLASS_LTREASURY_SUM"), U("FPF-ASSETCLASS_STREASURY_SUM")
    treasury = dict(id="treasury", name="其中：美國公債（現貨＋期貨等衍生品）", long_usd=LT, short_usd=ST, long=to_pct(LT), short=to_pct(ST),
                    net=[pct(None if a is None or b is None else a - b, n) for a, b, n in zip(LT, ST, nav)],
                    codes=dict(long="FPF-ASSETCLASS_LTREASURY_SUM", short="FPF-ASSETCLASS_STREASURY_SUM"))
    RP, RR = U("FPF-ASSETCLASS_REPO_REPO_SUM"), U("FPF-ASSETCLASS_REPO_REVERSEREPO_SUM")
    repo = dict(repo_usd=RP, reverse_usd=RR, repo=to_pct(RP), reverse=to_pct(RR),
                codes=dict(repo="FPF-ASSETCLASS_REPO_REPO_SUM", reverse="FPF-ASSETCLASS_REPO_REVERSEREPO_SUM"))

    # 策略分群
    strategies = []
    for s in STRATS:
        g = lambda k: U(f"FPF-STRATEGY_{s}_{k}") if f"FPF-STRATEGY_{s}_{k}" in ofr else [None] * len(dates)
        x = dict(id=s, name=STRAT_ZH[s], count=g("COUNT"), gav=g("GAV_SUM"), nav=g("NAV_SUM"), gne=g("GNE_SUM"), borrowing=g("BORROWING_SUM"),
                 lev_gav=g("LEVERAGERATIO_GAVWMEAN"), lev_nav=g("LEVERAGERATIO_NAVWMEAN"), cash_gav=g("CASHRATIO_GAVWMEAN"), cash_nav=g("CASHRATIO_NAVWMEAN"),
                 has_borrowing=f"FPF-STRATEGY_{s}_BORROWING_SUM" in ofr)
        x["nav_share"] = [pct(a, b) for a, b in zip(x["nav"], nav)]
        x["en"] = (ofr.get(f"FPF-STRATEGY_{s}_NAV_SUM", {}).get("meta", {}).get("description") or {}).get("name", "").split(":")[0]
        strategies.append(x)

    # 現金：OFR 沒有整體的現金金額，只有九種策略各自的「未設質現金比」。Form PF 每檔基金只歸一種策略（OFR：單一策略不到 75% 歸多策略），
    # 所以 Σ(策略的總資產加權現金比 × 該策略總資產) ＝ 全體未設質現金；用淨資產加權那組再算一次，兩個回推應該幾乎一樣（recon）。
    cash_g, cash_n, cash_gaps = [], [], []
    for i in range(len(dates)):
        a = [(x["cash_gav"][i], x["gav"][i]) for x in strategies]
        b = [(x["cash_nav"][i], x["nav"][i]) for x in strategies]
        miss = [f"FPF-STRATEGY_{x['id']}_{k}" for x in strategies for k, v in (("CASHRATIO_GAVWMEAN", x["cash_gav"][i]), ("GAV_SUM", x["gav"][i])) if v is None]
        if miss:
            cash_gaps.append(dict(q=qlabel(dates[i]), date=dates[i], missing=miss))
        cash_g.append(None if any(r is None or w is None for r, w in a) else sum(D(r) / 100 * D(w) for r, w in a))
        cash_n.append(None if any(r is None or w is None for r, w in b) else sum(D(r) / 100 * D(w) for r, w in b))
    cash = dict(id="cash", gaps=cash_gaps, usd=cash_g, usd_navw=cash_n, long=to_pct(cash_g), of_gav=[pct(a, b) for a, b in zip(cash_g, gav)],
                codes=[f"FPF-STRATEGY_{s}_{k}" for s in STRATS for k in ("CASHRATIO_GAVWMEAN", "GAV_SUM")])

    # 規模分群
    sizes = []
    for z in SIZES:
        g = lambda k: U(f"FPF-ALLQHF_{z}_{k}") if f"FPF-ALLQHF_{z}_{k}" in ofr else None
        sizes.append(dict(id=z, name=SIZE_ZH[z], lev=g("LEVERAGERATIO_AVERAGE"), cash=g("CASHRATIO_AVERAGE"), creditors=g("COUNT_AVERAGE"),
                          top3=g("SHARE_AVERAGE"), gav_share=g("GAV_SHARE"),
                          codes={k: f"FPF-ALLQHF_{z}_{k}" for k in ("LEVERAGERATIO_AVERAGE", "CASHRATIO_AVERAGE", "COUNT_AVERAGE", "SHARE_AVERAGE", "GAV_SHARE")
                                 if f"FPF-ALLQHF_{z}_{k}" in ofr}))
    n10_gne = U("FPF-ALLQHF_N10_GNE_PERCENT")

    # 五大市場
    def mk_market(mid, name, classes):
        if mid == "cash":
            return dict(id=mid, name=name, long=cash["long"], short=None, net=None, long_usd=cash["usd"], short_usd=None,
                        derived=True, prov_codes=cash["codes"], parts=[], gaps=cash["gaps"])
        if mid == "commodity":
            return dict(id=mid, name=name, no_data=True, no_own_column=True, long=None, short=None, net=None, long_usd=None, short_usd=None,
                        parts=[], prov_codes=["FPF-ASSETCLASS_OTHER_LGNE_SUM"], see="other")
        Ls = [sum(cls[c]["long_usd"][i] for c in classes) if all(cls[c]["long_usd"][i] is not None for c in classes) else None for i in range(len(dates))]
        Ss = [sum(cls[c]["short_usd"][i] for c in classes) if all(cls[c]["short_usd"][i] is not None for c in classes) else None for i in range(len(dates))]
        parts = [cls[c] for c in classes] if len(classes) > 1 else []
        if mid == "equity":
            parts = eq_parts
        if mid == "bonds":
            parts = parts + [treasury]
        return dict(id=mid, name=name, classes=list(classes), long_usd=Ls, short_usd=Ss, long=to_pct(Ls), short=to_pct(Ss),
                    net=[pct(None if a is None or b is None else a - b, n) for a, b, n in zip(Ls, Ss, nav)],
                    top10=cls[classes[0]]["top10"] if len(classes) == 1 else None, parts=parts,
                    prov_codes=[cls[c]["codes"][k] for c in classes for k in ("long", "short", "gross", "top10")])
    markets = [mk_market(*m) for m in MARKETS]
    for m in markets:
        if m.get("no_data"):
            m["seen"] = "這份統計沒有單獨的商品欄，所以這一列沒有數字（商品期貨部位看同頁 CFTC 的商品標的；商品曝險合在下面「其他」類裡、拆不開）。"
            m["latest"] = dict(q=qlabel(dates[-1]), date=dates[-1], long=None, short=None, net=None, long_usd=None, short_usd=None, nav_usd=nav[-1], top10=None)
            m["first"] = dict(q=qlabel(dates[0]), long=None, short=None, net=None)
            continue
        subj = SEEN_SUBJ.get(m["id"], m["name"])
        m["seen"] = _seen(f"{subj}多方占淨資產" if m["id"] != "cash" else "未設質現金占淨資產", dates, m["long"])
        if m.get("net") is not None:
            m["seen_net"] = _seen(f"{subj}淨（多−空）占淨資產", dates, m["net"])
        if "gaps" not in m:
            m["gaps"] = [dict(q=qlabel(d), date=d) for d, v in zip(dates, m["long"]) if v is None]
        for p in m.get("parts") or []:
            p["seen"] = _seen(f"{p['name']}多方占淨資產", dates, p["long"])
        i = max(j for j, v in enumerate(m["long"]) if v is not None)
        m["latest"] = dict(q=qlabel(dates[i]), date=dates[i], long=m["long"][i], short=(m["short"] or [None] * (i + 1))[i],
                           net=(m["net"] or [None] * (i + 1))[i], long_usd=m["long_usd"][i], short_usd=(m["short_usd"] or [None] * (i + 1))[i],
                           nav_usd=nav[i], top10=(m.get("top10") or [None] * (i + 1))[i])
        m["first"] = dict(q=qlabel(dates[0]), long=m["long"][0], short=(m["short"] or [None])[0], net=(m["net"] or [None])[0])
    mk = {m["id"]: m for m in markets}
    mk["commodity"]["note"] = ("這份統計沒有單獨的商品欄。OFR 的原文：商品曝險（實體與合成）和不動產抵押證券（MBS）、資產擔保商業本票（ABCP）、不動產、"
                               "美元現金存款一起歸在「其他」（Other）這一類，拆不開，所以這一列不放數字。商品期貨的部位請看本頁 CFTC「標的熱度」的商品那幾列。")
    mk["other"]["note"] = ("「其他」整類（OFR 原文：MBS、ABCP、商品曝險（實體與合成）、不動產、美元現金存款合計），不是商品；"
                           "OFR 沒有公布裡面各項各占多少。")
    mk["cash"]["note"] = ("OFR 沒有全體的現金金額，只有九種策略各自的「未設質現金比」（未拿去當擔保的現金 ÷ 總資產，依總資產加權）；"
                          "這一列是「Σ 各策略現金比 × 該策略總資產」回推的全體未設質現金 ÷ 淨資產（每檔基金只歸一種策略，所以可以這樣加總；用淨資產加權那組再算一次核對）。"
                          "只有持有、沒有空方。美元現金存款同時也算在「其他」類的曝險裡，兩列有重疊、不能相加。"
                          + "".join(f"{g['q']} 沒有數字（折線在這一季斷開、最高最低不含這一季）：{'、'.join(g['missing'])} 在 OFR 是空值——"
                                    f"OFR 原文：{NULL_QUOTE}" for g in cash["gaps"]))
    mk["ird"]["note"] = "利率衍生品（利率交換、選擇權、隔夜指數交換、遠期利率協議）用 10 年期約當名目計，金額極大，另列一行、不併入債市。"
    mk["bonds"]["note"] = "債市＝美國政府債＋外國主權債＋信用三類相加（點開看三條）；美國公債曝險用存續期間或 10 年期約當調整。附買回不算在這裡（見下方）。"
    mk["equity"]["note"] = "股市＝美國與外國上市股票與股價指數的現貨＋衍生品（點開看現貨與衍生品各多少）。"
    mk["fx"]["note"] = "匯市＝貨幣交換與非美元存款。"

    # 對帳（recon）
    recon = []
    for c in CLASSES:
        recon.append(_recon(f"{c}：多＋空＝總名目（LGNE＋SGNE＝GNE）", [(d, a + b if a is not None and b is not None else None, g)
                                                               for d, a, b, g in zip(dates, cls[c]["long_usd"], cls[c]["short_usd"], cls[c]["gross_usd"])
                                                               if g is not None], 1.5e9, "美元"))
    sum_g = [sum(cls[c]["gross_usd"][i] for c in CLASSES) if all(cls[c]["gross_usd"][i] is not None for c in CLASSES) else None for i in range(len(dates))]
    recon.append(_recon("七類總名目相加＝全體總名目（FPF-ALLQHF_GNE_SUM）", list(zip(dates, sum_g, gne)), 4e9, "美元"))
    recon.append(_recon("股票：現貨多＋衍生品多＝股票多方", [(d, a + b if a is not None and b is not None else None, c) for d, a, b, c in
                                              zip(dates, eq_parts[0]["long_usd"], eq_parts[1]["long_usd"], cls["EQUITIES"]["long_usd"])], 1.5e9, "美元"))
    recon.append(_recon("股票：現貨空＋衍生品空＝股票空方", [(d, a + b if a is not None and b is not None else None, c) for d, a, b, c in
                                              zip(dates, eq_parts[0]["short_usd"], eq_parts[1]["short_usd"], cls["EQUITIES"]["short_usd"])], 1.5e9, "美元"))
    recon.append(_recon("美國公債多方 ≤ 美國政府債多方（差＝政府債多方−公債多方，負數才算不符）",
                        [(d, min(Decimal(0), b - a) if a is not None and b is not None else None, 0.0) for d, a, b in zip(dates, LT, cls["USGOV"]["long_usd"])], 0.0, "美元"))
    recon.append(_recon("美國公債空方 ≤ 美國政府債空方",
                        [(d, min(Decimal(0), b - a) if a is not None and b is not None else None, 0.0) for d, a, b in zip(dates, ST, cls["USGOV"]["short_usd"])], 0.0, "美元"))
    for k, tot, tol, unit in (("nav", nav, 4e9, "美元"), ("gav", gav, 4e9, "美元"), ("gne", gne, 8e9, "美元"), ("count", cnt, 0.5, "檔")):
        ss = [sum(x[k][i] for x in strategies) if all(x[k][i] is not None for x in strategies) else None for i in range(len(dates))]
        recon.append(_recon(f"九種策略的 {k.upper()} 相加＝全體", list(zip(dates, ss, tot)), tol, unit))
    recon.append(_recon("現金回推：總資產加權 vs 淨資產加權（兩種回推的全體未設質現金）", list(zip(dates, cash_g, cash_n)), 0.01 * 1e12, "美元"))

    # 聯準會資產負債表
    fed = None
    F = load_fed(cache)
    fed_text = _page_text(cache / FED_PAGE_NAME)
    if F:
        head, rows, dic = F
        fd = [r["Date"] for r in rows]
        col = lambda c: [r.get(c) for r in rows]
        ta = col(FED_TOTAL)
        groups = []
        for gid, gname, cols in FED_GROUPS:
            vals = [sum(r[c] for c in cols) if all(r.get(c) is not None for c in cols) else None for r in rows]
            groups.append(dict(id=gid, name=gname, cols=list(cols), usd_bn=vals, pct=[pct(v, t) for v, t in zip(vals, ta)],
                               defs={c: fed_def(dic, c) for c in cols}))
        for gg in groups:
            gg["seen"] = _seen(f"{gg['name'].split('（')[0]}占總資產", fd, gg["pct"])
        der = col(FED_DERIV)
        net_a = col(FED_NET)
        liab = col(FED_LIAB)
        sum_parts = [sum(g["usd_bn"][i] for g in groups) if all(g["usd_bn"][i] is not None for g in groups) else None for i in range(len(rows))]
        f_recon = [
            _recon("聯準會：八類相加＝Total assets", list(zip(fd, sum_parts, ta)), 0.05, "十億美元"),
            _recon("聯準會：Total assets − Total liabilities＝Total net assets",
                   [(d, a - b if a is not None and b is not None else None, c) for d, a, b, c in zip(fd, ta, liab, net_a)], 0.05, "十億美元"),
            _recon("聯準會：公債＋公司與外國債＋其他債＝Total debt securities",
                   [(r["Date"], (r.get("Treasury securities; asset") or 0) + (r.get("Corporate and foreign bonds; asset") or 0) + (r.get("Other debt securities; asset") or 0),
                     r.get("Total debt securities; asset")) for r in rows], 0.05, "十億美元"),
            _recon("聯準會：槓桿貸款＋其他放款＝Total loans（資產）",
                   [(r["Date"], (r.get("Leveraged loans; asset") or 0) + (r.get("Other loans; asset") or 0), r.get("Total loans; asset")) for r in rows], 0.05, "十億美元"),
        ]
        li = len(rows) - 1
        fed = dict(dates=fd, total_assets_bn=ta, net_assets_bn=net_a, liabilities_bn=liab, groups=groups,
                   deriv=dict(name="衍生品（多方價值）", col=FED_DERIV, usd_bn=der, pct=[pct(v, t) for v, t in zip(der, ta)], in_total=False, defn=fed_def(dic, FED_DERIV),
                              seen=_seen("衍生品多方價值 ÷ 總資產（不在總資產裡）", fd, [pct(v, t) for v, t in zip(der, ta)])),
                   net_pct=[pct(a, b) for a, b in zip(net_a, ta)], recon=f_recon, unit="十億美元（billions of dollars，未經季節調整；Data Dictionary 原文）",
                   defs={c: fed_def(dic, c) for c in head[1:]}, columns=head,
                   defs_missing=[c for c in head[1:] if not fed_def(dic, c)],
                   latest=dict(q=qlabel(fd[li]), date=fd[li], total_bn=ta[li], net_bn=net_a[li],
                               rows=[dict(id=g["id"], name=g["name"], bn=g["usd_bn"][li], pct=g["pct"][li]) for g in groups],
                               deriv_bn=der[li], deriv_pct=pct(der[li], ta[li]), net_pct=pct(net_a[li], ta[li])),
                   quotes=_quotes(fed_text, FED_QUOTES, FED_PAGE),
                   prov=dict(source="聯準會 Enhanced Financial Accounts：Hedge Funds’ Balance Sheet（全體申報 Form PF 的對沖基金，含境內外）",
                             url=FED_CSV, page=FED_PAGE, dict_url=FED_DICT, fetched=(st.get("pages") or {}).get(FED_CSV_NAME)))
        recon += f_recon

    # 策略分群最新一季
    li = len(dates) - 1
    for x in strategies:
        x["latest"] = {k: x[k][li] for k in ("count", "gav", "nav", "gne", "borrowing", "lev_gav", "lev_nav", "cash_gav", "cash_nav", "nav_share")}
        x["first"] = {k: x[k][0] for k in ("count", "nav", "lev_gav", "cash_gav", "nav_share")}
        x["seen"] = _seen(f"{x['name']}策略的槓桿（總資產加權）", dates, x["lev_gav"], unit=" 倍", nd=2)
        x["seen_cash"] = _seen(f"{x['name']}策略的未設質現金比（占總資產）", dates, x["cash_gav"])
        x["seen_share"] = _seen(f"{x['name']}策略占全體淨資產", dates, x["nav_share"])
    top = lambda k, f: "、".join(f"{x['name']} {f(x['latest'][k])}" for x in sorted((x for x in strategies if x["latest"][k] is not None),
                                                                                  key=lambda x: -x["latest"][k])[:3])
    strat_lead = (f"{qlabel(dates[li])} 淨資產最多的三群：{top('nav_share', lambda v: fnum(v, 1, '%'))}；"
                  f"槓桿（總資產加權）最高：{top('lev_gav', lambda v: fnum(v, 1, ' 倍'))}；未設質現金比（占總資產）最高：{top('cash_gav', lambda v: fnum(v, 1, '%'))}。")
    for z in sizes:
        z["seen"] = _seen(f"{z['name']}的槓桿（簡單平均）", dates, z["lev"], unit=" 倍", nd=2) if z["lev"] else "沒有資料。"
        z["seen_cash"] = _seen(f"{z['name']}的未設質現金比", dates, z["cash"]) if z["cash"] else "沒有資料。"

    cohort = load_cohort(cohort_path, scale_path)
    ofr_text = _page_text(cache / OFR_PAGE_NAME)
    oq = _quotes(ofr_text, OFR_QUOTES, OFR_PAGE)
    latest_d = dates[li]
    lag_days = (today - dt.date.fromisoformat(latest_d)).days
    lu = (ofr["FPF-ALLQHF_NAV_SUM"]["meta"].get("schedule") or {}).get("last_update")
    limits = [
        "合計不是任何一家：這是全體合格對沖基金加總，看不出任何一家基金或公司放在哪裡。",
        f"合格對沖基金（Qualifying Hedge Fund）＝淨資產至少 5 億美元、而且由「大型對沖基金顧問」（對沖基金管理資產至少 15 億美元）管理的對沖基金（OFR 原文見下）；"
        f"{qlabel(latest_d)} 共 {int(cnt[li]) if cnt[li] is not None else '—'} 檔。小基金不在裡面。",
        "名目曝險不是風險：期貨、交換的名目金額遠大於實際投入的錢，多空加起來可以遠超過 100%；多和空也常是同一筆交易的兩腳（例如公債基差交易），不代表看多或看空。",
        f"資料大約落後兩季、而且會修訂：最新一季是 {qlabel(latest_d)}（季末 {latest_d}，OFR 最後更新 {lu or '查不到'}），距今 {lag_days} 天；顧問在季末後 60 天內申報，舊數字會因更正申報而改。",
        "Form PF（OFR）與聯準會兩張表口徑不同：一個是名目曝險（含衍生品、多空分開），一個是資產負債表上的市值（衍生品另列），而且聯準會這張表已停止更新（只到 "
        + (fed["latest"]["q"] if fed else "—") + "）——兩邊的數字不能互相加減。",
        "這份統計沒有單獨的商品欄：商品和 MBS、不動產、美元現金存款等合在「其他」類；現金沒有全體金額，是用九種策略的現金比回推的（見各列說明）。",
    ]
    defs = {c: _def(c, ofr, f_ofr) for c in sorted(used) if c in ofr}
    # 看過、但沒有拿來當「現金」的代碼（原文寫的是擔保品，含公債與機構債，不是現金部位）
    considered = {c: dict(_def(c, ofr, f_ofr), why_not="原文是「送出去的擔保品」（cash collateral 含約當現金與美國公債、機構債），不是基金持有的現金部位，所以不當現金列。")
                  for c in ("FPF-COLLATERALTYPE_CASH_COLLATERAL_SUM", "FPF-COLLATERALTYPE_SECURITIES_COLLATERAL_SUM", "FPF-COLLATERALTYPE_OTHER_COLLATERAL_SUM") if c in ofr}
    site = dict(ok=True, generated_from="data/raw/hfagg/", dates=dates, quarters=[qlabel(d) for d in dates], first=dates[0], latest=latest_d,
                latest_q=qlabel(latest_d), lag_days=lag_days, ofr_last_update=lu, nav_usd=nav, gav_usd=gav, gne_usd=gne, count=cnt,
                gne_pct=to_pct(gne), markets=markets, classes={c.lower(): {k: v for k, v in cls[c].items()} for c in CLASSES},
                repo=repo, cash=cash, strategies=strategies, strat_lead=strat_lead, sizes=sizes, n10_gne_pct=n10_gne, fed=fed, cohort=cohort,
                limits=limits, quotes=oq, defs=defs, considered=considered, recon=recon,
                recon_summary=dict(n=len(recon), n_ok=sum(1 for x in recon if x["ok"]), bad=[x["check"] for x in recon if not x["ok"]]),
                fetch=dict(ofr_ok_at=f_ofr, attempt_at=st.get("attempt_at"), ok_at=st.get("ok_at"), errors=st.get("errors") or [],
                           missing_codes=(st.get("ofr") or {}).get("missing") or []),
                prov=dict(ofr=dict(source="美國財政部 OFR Hedge Fund Monitor（SEC Form PF 合格對沖基金合計）", api=OFR_BASE, page=OFR_PAGE, fetched=f_ofr,
                                   series_url=OFR_SERIES + "<代碼>", note="每個代碼的原文定義在 defs；值是美元（ratio 類是 % 或倍數，見 defs.unit）"),
                          fed=(fed or {}).get("prov")))
    return _jsonable(site)


# ───────────────────────── 分群知識檔 ─────────────────────────

class CohortError(ValueError):
    pass


def load_cohort(path=COHORT_TOML, scale_path=SCALE_TOML):
    """hf_cohort.toml ＋ inst_scale.toml 的 style 原文。格式錯丟 CohortError。"""
    try:
        K = tomllib.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        Sc = tomllib.loads(pathlib.Path(scale_path).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise CohortError(f"讀不到分群知識檔：{e}") from e
    scale = {x["key"]: x for x in Sc.get("inst", [])}
    rows = K.get("inst") or []
    keys = [x.get("key") for x in rows]
    if keys != list(scale):
        raise CohortError(f"hf_cohort.toml 的 key {keys} 要和 inst_scale.toml 的 11 家同順序 {list(scale)}")
    out = []
    for x in rows:
        k = x["key"]
        coh, alt, conf, reason = x.get("cohort"), x.get("alt", ""), x.get("confidence"), (x.get("reason") or "").strip()
        if coh not in STRATS + ("none",):
            raise CohortError(f"{k}：cohort {coh!r} 不是 OFR 九種策略之一或 none")
        if alt and alt not in STRATS:
            raise CohortError(f"{k}：alt {alt!r} 不是 OFR 九種策略之一")
        if conf not in ("high", "medium", "low"):
            raise CohortError(f"{k}：confidence 要是 high／medium／low")
        if not reason:
            raise CohortError(f"{k}：reason 是空的")
        sc = scale[k]
        for f in ("style", "style_url", "style_quality", "style_quote"):
            if not sc.get(f):
                raise CohortError(f"{k}：inst_scale.toml 沒有 {f}")
        out.append(dict(key=k, label=sc.get("label"), cohort=coh, cohort_name=STRAT_ZH.get(coh, "不適用"), alt=alt or None,
                        alt_name=STRAT_ZH.get(alt) if alt else None, confidence=conf, reason=reason,
                        style=sc["style"], style_url=sc["style_url"], style_quality=sc["style_quality"], style_quote=sc["style_quote"],
                        source="settings/knowledge/inst_scale.toml"))
    return dict(rows=out, note="這是我們依各家官網的策略描述做的歸類，不是 Form PF 的實際申報；合計數字不是這一家的數字。"
                               "Form PF 是每一檔基金各自歸一種策略，一家公司旗下的不同基金可能分在不同群。",
                multi_rule=OFR_QUOTES["multi"])


# ───────────────────────── analyze 掛點 ─────────────────────────

RETRY_HOURS = 20       # 日常更新失敗：20 小時內不再試（不會每次 analyze 都打）


def _age_days(iso, now):
    try:
        return (now - dt.datetime.fromisoformat(iso)).total_seconds() / 86400
    except (TypeError, ValueError):
        return None


def _write_site(site, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    text = json.dumps(site, ensure_ascii=False, separators=(",", ":"))
    dest = out_dir / "site.json"
    if not dest.exists() or dest.read_text(encoding="utf-8") != text:
        tmp = dest.with_name(dest.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(dest)
    return dest


def build(log=print, out_dir=None, fetcher=None, offline=None, cache=RAW, now=None, cohort_path=COHORT_TOML, scale_path=SCALE_TOML):
    """analysis.run 呼叫：快取超過 STALE_DAYS 天才嘗試更新（逾時短、最多約 150 秒、失敗 20 小時內不再試），再寫 data/hfagg/site.json。
    回傳錯誤（None＝沒事），呼叫端記 SOFT_FAILS。快取整個不在時寫一份 ok=false 的 site.json（網頁顯示「資料暫時取不到」）並回傳錯誤。"""
    out_dir = pathlib.Path(out_dir or OUT_DIR)
    cache = pathlib.Path(cache)
    now = now or _now()
    err = None
    offline = bool(os.environ.get(OFFLINE_ENV) or os.environ.get(SEAL_ENV)) if offline is None else offline
    if not offline:
        st = _load_json(cache / "fetch_status.json") or {}
        age = _age_days(st.get("ok_at"), now)
        tried = _age_days(st.get("attempt_at"), now)
        if (age is None or age > STALE_DAYS) and (tried is None or tried * 24 > RETRY_HOURS or not st.get("errors")):
            try:
                fx = fetcher or Fetcher(cache=cache, timeout=15, retries=1, deadline=time.monotonic() + 150, log=log)
                st2 = refresh(cache=cache, fetcher=fx, log=log, probe=True, now=now)
                log(f"[hfagg] 日常更新：送出 {st2['requests']} 次請求、{st2['seconds']} 秒")
                if st2["errors"]:
                    err = RuntimeError("；".join(st2["errors"]))
            except Exception as exc:  # noqa: BLE001 - 更新失敗不讓分析失敗
                err = exc
                log(f"[hfagg] 警告：日常更新失敗，這次用快取：{exc!r}")
    try:
        site = make_site(cache=cache, cohort_path=cohort_path, scale_path=scale_path, today=now.date())
    except FileNotFoundError as exc:
        dest = _write_site(dict(ok=False, why=f"原始快取不在（{exc}）"), out_dir)
        log(f"[hfagg] 警告：{exc}；寫了一份「資料暫時取不到」→ {dest}")
        return err or RuntimeError(str(exc))
    dest = _write_site(site, out_dir)
    rs = site["recon_summary"]
    log(f"[hfagg] 對沖基金業整體：{site['quarters'][0]}～{site['latest_q']}（{len(site['dates'])} 季、{len(site['defs'])} 個 OFR 代碼）、"
        f"聯準會到 {(site['fed'] or {}).get('latest', {}).get('q', '—')}、對帳 {rs['n_ok']}/{rs['n']} 相符 → {dest}（{dest.stat().st_size / 1024:.0f} KB）")
    return err


# ───────────────────────── Markdown（給團隊） ─────────────────────────

def _p(v, nd=1):
    return fnum(v, nd, "%")


def _t(v):
    return "—" if v is None else fnum(D(v) / 10 ** 12, 2)


def markdown(site):
    if not site.get("ok"):
        return f"# 對沖基金業整體\n\n資料暫時取不到：{site.get('why')}\n"
    L = [f"# 對沖基金業整體：五大市場放了多少（Form PF 合計）", "",
         f"資料：OFR Hedge Fund Monitor（SEC Form PF 合格對沖基金合計）{site['quarters'][0]}～{site['latest_q']}；聯準會 EFA 對沖基金資產負債表"
         f"{('到 ' + site['fed']['latest']['q']) if site.get('fed') else '（沒有）'}。原始檔：data/raw/hfagg/。", "", "## 先看限制（常駐）", ""]
    L += [f"- {t}" for t in site["limits"]]
    L += ["", "OFR 原文：", ""]
    for k, q in site["quotes"].items():
        L.append(f"- [{k}] {q['quote']}（{'原文在快取頁裡找到' if q['found'] else '原文沒找到'}；{q['url']}）")
    i = len(site["dates"]) - 1
    L += ["", f"## 最新一季五大市場（{site['latest_q']}；分母＝淨資產合計 {_t(site['nav_usd'][i])} 兆美元）", "",
          "| 市場 | 多方占淨資產 | 空方占淨資產 | 淨（多−空） | 多（兆美元） | 空（兆美元） | 前 10 大占該類 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for m in site["markets"]:
        x = m["latest"]
        if m.get("no_data"):
            L.append(f"| {m['name']} | 這份統計沒有單獨的商品欄（商品在「其他」類裡、拆不開；商品期貨看 CFTC） | | | | | |")
            continue
        nm = m["name"] + ("（回推）" if m.get("derived") else "")
        L.append(f"| {nm} | {_p(x['long'])} | {_p(x['short'])} | {_p(x['net'])} | {_t(x['long_usd'])} | {_t(x['short_usd'])} | {_p(x['top10'])} |")
        for p in m.get("parts") or []:
            L.append(f"| 　└ {p['name']} | {_p(p['long'][i])} | {_p(p['short'][i])} | {_p(p['net'][i])} | {_t(p['long_usd'][i])} | {_t(p['short_usd'][i])} | |")
    L += ["", f"全體總名目曝險 {_t(site['gne_usd'][i])} 兆美元＝淨資產的 {_p(site['gne_pct'][i])}；附買回（借入現金、送出證券）{_p(site['repo']['repo'][i])}、"
          f"附賣回（借出現金）{_p(site['repo']['reverse'][i])}。", ""]
    L += [f"## {site['quarters'][0]} vs {site['latest_q']}（占淨資產）", "", "| 市場 | 多（起） | 多（最新） | 空（起） | 空（最新） | 淨（起） | 淨（最新） |", "|---|---:|---:|---:|---:|---:|---:|"]
    for m in site["markets"]:
        a, b = m["first"], m["latest"]
        if m.get("no_data"):
            L.append(f"| {m['name']} | 沒有單獨的欄 | | | | | |")
            continue
        L.append(f"| {m['name']} | {_p(a['long'])} | {_p(b['long'])} | {_p(a['short'])} | {_p(b['short'])} | {_p(a['net'])} | {_p(b['net'])} |")
    L += ["", "### 看到什麼（規則產生，只講數字）", ""]
    for m in site["markets"]:
        L.append(f"- {m['seen']}" + (f" {m['seen_net']}" if m.get("seen_net") else ""))
    for m in site["markets"]:
        if m.get("note"):
            L.append(f"- 註（{m['name']}）：{m['note']}")
    L += ["", f"## 策略分群（{site['latest_q']}）", "", "| 策略 | 檔數 | 淨資產（十億美元） | 占全體淨資產 | 總資產 | 總名目 | 借款 | 槓桿（總資產加權） | 槓桿（淨資產加權） | 現金比（占總資產） | 現金比（占淨資產） |",
          "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    bn = lambda v: fnum(None if v is None else D(v) / 10 ** 9, 0, comma=True)
    for x in site["strategies"]:
        y = x["latest"]
        L.append(f"| {x['name']}（{x['en']}） | {fnum(y['count'], 0)} | {bn(y['nav'])} | {_p(y['nav_share'])} | {bn(y['gav'])} | {bn(y['gne'])} | "
                 f"{bn(y['borrowing']) if x['has_borrowing'] else '沒有這個代碼'} | {fnum(y['lev_gav'], 2)} | {fnum(y['lev_nav'], 2)} | {_p(y['cash_gav'])} | {_p(y['cash_nav'])} |")
    L += ["", f"## 規模分群（依總資產每季排名；{site['latest_q']}）", "", "| 分群 | 槓桿（簡單平均） | 未設質現金比（總資產加權） | 平均債權人數 | 前 3 大債權人占借款 | 占全體總資產 |", "|---|---:|---:|---:|---:|---:|"]
    for z in site["sizes"]:
        g = lambda k: (z.get(k) or [None] * (i + 1))[i]
        L.append(f"| {z['name']} | {fnum(g('lev'), 2)} | {_p(g('cash'))} | {fnum(g('creditors'), 0)} | {_p(g('top3'))} | {_p(g('gav_share')) if z.get('gav_share') else '沒有這個代碼'} |")
    L.append(f"\n前 10 大（依總資產）占全體總名目曝險 {_p(site['n10_gne_pct'][i])}。")
    F = site.get("fed")
    if F:
        x = F["latest"]
        L += ["", f"## 聯準會資產負債表（{x['q']}；單位 {F['unit']}）", "", "| 項目 | 十億美元 | 占總資產 |", "|---|---:|---:|"]
        for r in x["rows"]:
            L.append(f"| {r['name']} | {fnum(r['bn'], 1, comma=True)} | {_p(r['pct'])} |")
        L.append(f"| 合計（Total assets） | {fnum(x['total_bn'], 1, comma=True)} | 100% |")
        L.append(f"| 衍生品多方價值（不在總資產裡，另列） | {fnum(x['deriv_bn'], 1, comma=True)} | {_p(x['deriv_pct'])} |")
        L.append(f"| 淨資產（Total net assets） | {fnum(x['net_bn'], 1, comma=True)} | {_p(x['net_pct'])} |")
        L += ["", "聯準會原文："] + [f"- [{k}] {q['quote']}（{'找到' if q['found'] else '沒找到'}）" for k, q in F["quotes"].items()]
        L += [f"- {g['seen']}" for g in F["groups"]]
    L += ["", "## 11 家機構各屬哪一群（我們依官網描述的歸類，不是 Form PF 申報）", "", "| 機構 | 歸群 | 也可能 | 信心 | 理由 | style 原文（inst_scale.toml） |", "|---|---|---|---|---|---|"]
    for c in site["cohort"]["rows"]:
        L.append(f"| {c['label']} | {c['cohort_name']} | {c['alt_name'] or ''} | {c['confidence']} | {c['reason']} | {c['style_quote']}（{c['style_url']}） |")
    rs = site["recon_summary"]
    L += ["", f"## 對帳（{rs['n_ok']}/{rs['n']} 相符）", ""]
    for r in site["recon"]:
        L.append(f"- {'相符' if r['ok'] else '**不符**'}：{r['check']}（{r['n']} 季、最大差 {r['max_abs_diff']} {r['unit']}、容許 {r['tol']}）" + (f" 不符：{r['bad'][:3]}" if r["bad"] else ""))
    L += ["", f"## 用到的 OFR 代碼與原文定義（{len(site['defs'])} 個）", ""]
    for c, d in site["defs"].items():
        L.append(f"- `{c}`：{d['name']}（單位 {d['unit']}；起 {d['start']}；最後更新 {d['last_update']}）— {d['notes']}")
    for c, d in (site.get("considered") or {}).items():
        L.append(f"- （看過、沒用）`{c}`：{d['name']} — {d['notes']} → {d['why_not']}")
    if site["fetch"]["missing_codes"]:
        L.append(f"\n規格列了、但 OFR 目錄裡沒有的代碼（沒有抓）：{', '.join(site['fetch']['missing_codes'])}")
    return "\n".join(L) + "\n"


def check(code, date, cache=RAW):
    """抽查：原始檔那一格 vs site.json。"""
    ofr = load_ofr(cache)
    if code not in ofr:
        print(f"快取裡沒有 {code}")
        return False
    raw = ofr[code]["obs"].get(date)
    nav = ofr["FPF-ALLQHF_NAV_SUM"]["obs"].get(date)
    site = _load_json(OUT_DIR / "site.json") or {}
    print(f"原始檔 data/raw/hfagg/ofr/{code}.json 的 {date}：{raw!r}；同季淨資產 {nav!r}；÷ 淨資產 = {pct(raw, nav)}%")
    print(f"定義：{ofr[code]['meta']['description']['name']}")
    if site.get("ok") and date in site["dates"]:
        i = site["dates"].index(date)
        for c, x in (site.get("classes") or {}).items():
            for k in ("long", "short"):
                if x["codes"][k] == code:
                    print(f"site.json classes.{c}.{k}_usd[{i}] = {x[k + '_usd'][i]!r}；{k}[{i}] = {x[k][i]!r}%")
                    return D(x[k + "_usd"][i]) == raw and fnum(x[k][i], 6) == fnum(pct(raw, nav), 6)
    return True


# ───────────────────────── 自我測試（封閉：假回應、不連網、不寫正式 data/） ─────────────────────────

def _fake_world(n_q=6, bump=0.0):
    """假 OFR／Fed：數字設計成所有對帳都成立；bump 讓 last_update 與數值改變（模擬新一季）。"""
    dates = [f"{2019 + (k + 3) // 4}-{('03-31', '06-30', '09-30', '12-31')[(k + 3) % 4]}" for k in range(n_q)]   # 2019-12-31 起
    val = {}
    nav = [900e9 + 10e9 * k for k in range(n_q)]
    for c_i, c in enumerate(CLASSES):
        L = [(100 + 10 * c_i + k + bump) * 1e9 for k in range(n_q)]
        Sx = [(50 + 5 * c_i) * 1e9 for _ in range(n_q)]
        val[f"FPF-ASSETCLASS_{c}_LGNE_SUM"], val[f"FPF-ASSETCLASS_{c}_SGNE_SUM"] = L, Sx
        val[f"FPF-ASSETCLASS_{c}_GNE_SUM"] = [a + b for a, b in zip(L, Sx)]
        val[f"FPF-ASSETCLASS_{c}_N10_GNE_SUM"] = [40.0] * n_q
    val["FPF-ALLQHF_GNE_SUM"] = [sum(val[f"FPF-ASSETCLASS_{c}_GNE_SUM"][k] for c in CLASSES) for k in range(n_q)]
    eL, eS = val["FPF-ASSETCLASS_EQUITIES_LGNE_SUM"], val["FPF-ASSETCLASS_EQUITIES_SGNE_SUM"]
    val["FPF-ASSETCLASS_LEQYSEC_SUM"] = [a * 0.6 for a in eL]
    val["FPF-ASSETCLASS_LEQYDERIV_SUM"] = [a * 0.4 for a in eL]
    val["FPF-ASSETCLASS_SEQYSEC_SUM"] = [a * 0.5 for a in eS]
    val["FPF-ASSETCLASS_SEQYDERIV_SUM"] = [a * 0.5 for a in eS]
    val["FPF-ASSETCLASS_LTREASURY_SUM"] = [a * 0.9 for a in val["FPF-ASSETCLASS_USGOV_LGNE_SUM"]]
    val["FPF-ASSETCLASS_STREASURY_SUM"] = [a * 0.9 for a in val["FPF-ASSETCLASS_USGOV_SGNE_SUM"]]
    val["FPF-ASSETCLASS_REPO_REPO_SUM"] = [300e9] * n_q
    val["FPF-ASSETCLASS_REPO_REVERSEREPO_SUM"] = [100e9] * n_q
    val["FPF-ALLQHF_NAV_SUM"] = nav
    val["FPF-ALLQHF_GAV_SUM"] = [2 * x for x in nav]
    val["FPF-ALLQHF_COUNT"] = [90.0] * n_q
    val["FPF-ALLQHF_N10_GNE_PERCENT"] = [30.0] * n_q
    for z in SIZES:
        for k, v in (("CASHRATIO_AVERAGE", 5.0), ("LEVERAGERATIO_AVERAGE", 3.0), ("COUNT_AVERAGE", 10.0), ("SHARE_AVERAGE", 50.0)):
            val[f"FPF-ALLQHF_{z}_{k}"] = [v] * n_q
    val["FPF-ALLQHF_GAVN10_GAV_SHARE"] = [20.0] * n_q
    for s in STRATS:
        val[f"FPF-STRATEGY_{s}_COUNT"] = [10.0] * n_q
        val[f"FPF-STRATEGY_{s}_NAV_SUM"] = [x / 9 for x in nav]
        val[f"FPF-STRATEGY_{s}_GAV_SUM"] = [2 * x / 9 for x in nav]
        val[f"FPF-STRATEGY_{s}_GNE_SUM"] = [x / 9 for x in val["FPF-ALLQHF_GNE_SUM"]]
        if s not in ("FUTURES", "FOF"):
            val[f"FPF-STRATEGY_{s}_BORROWING_SUM"] = [x / 9 for x in nav]
        val[f"FPF-STRATEGY_{s}_LEVERAGERATIO_GAVWMEAN"] = [2.0] * n_q
        val[f"FPF-STRATEGY_{s}_LEVERAGERATIO_NAVWMEAN"] = [2.0] * n_q
        val[f"FPF-STRATEGY_{s}_CASHRATIO_GAVWMEAN"] = [5.0] * n_q      # 現金＝5% × 總資產＝10% × 淨資產
        val[f"FPF-STRATEGY_{s}_CASHRATIO_NAVWMEAN"] = [10.0] * n_q
    for k in ("CASH", "SECURITIES", "OTHER"):
        val[f"FPF-COLLATERALTYPE_{k}_COLLATERAL_SUM"] = [1e9] * n_q
    lu = "2026-09-16 15:19:27" if not bump else "2026-12-16 10:00:00"
    resp = {}
    for code, vs in val.items():
        resp[OFR_SERIES + code] = json.dumps({code: {"timeseries": {"aggregation": [[d, v] for d, v in zip(dates, vs)]},
                                                     "metadata": {"mnemonic": code, "description": {"name": f"假：{code}", "notes": f"假定義 {code}", "description": ""},
                                                                  "schedule": {"last_update": lu, "start_date": dates[0]}, "unit": {"name": "U.S. dollars"}}}}).encode()
    resp[OFR_CATALOG] = json.dumps(sorted(val) + [f"FICC-X{i}" for i in range(120)]).encode()
    resp[OFR_PAGE] = ("<html><body>" + " ".join(OFR_QUOTES.values()) + " Qualifying Hedge Fund</body></html>").encode()
    resp[FED_PAGE] = ("<html><body>Hedge Funds " + " ".join(FED_QUOTES.values()) + "</body></html>").encode()
    cols = [c for _, _, cs in FED_GROUPS for c in cs]
    odd = "Loans, secured borrowing via domestic prime brokerages ; liability"     # 真實 CSV 就是這樣（分號前多一個空白），字典裡沒有
    head = ["Date", FED_TOTAL] + cols + ["Total debt securities; asset", "Leveraged loans; asset", "Other loans; asset", FED_LIAB, FED_NET, FED_DERIV, odd]
    lines = [",".join(f'"{c}"' if "," in c else c for c in head)]   # 真實 CSV 一樣用雙引號包住含逗號的欄名
    for k, q in enumerate(("2025:Q3", "2025:Q4")):
        parts = {c: 10.0 + j + k for j, c in enumerate(cols)}
        ta = sum(parts.values())
        td = parts["Treasury securities; asset"] + parts["Corporate and foreign bonds; asset"] + parts["Other debt securities; asset"]
        tl = parts["Total loans; asset"]
        row = [q, f"{ta:.2f}"] + [f"{parts[c]:.2f}" for c in cols] + [f"{td:.2f}", f"{tl * 0.7:.2f}", f"{tl * 0.3:.2f}", f"{ta * 0.6:.2f}", f"{ta * 0.4:.2f}", f"{ta * 0.9:.2f}", "1.00"]
        lines.append(",".join(row))
    resp[FED_CSV] = ("\n".join(lines) + "\n").encode()
    resp[FED_DICT] = "\r\n".join(f"{c.replace(' ;', ';')}:\t\tTotal value. Levels are not seasonally adjusted and are reported in billions of dollars." for c in head[1:]).encode()
    return resp, dates, val


def md_all(site):
    return markdown(site)


def selftest():
    ok = True

    def chk(cond, msg):
        nonlocal ok
        print(("  OK   " if cond else "  FAIL ") + msg)
        ok = ok and bool(cond)

    hits = []
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        cache, out = td / "raw", td / "out"
        resp, dates, val = _fake_world()

        def getter(url, timeout=None):
            hits.append(url)
            if url.startswith("https://") and url in resp:
                return 200, resp[url]
            return 404, b"not found"

        fake_clock = [0.0]
        slept = []
        fx = Fetcher(cache=cache, getter=getter, sleep=lambda s: (slept.append(s), fake_clock.__setitem__(0, fake_clock[0] + s)),
                     clock=lambda: fake_clock[0], log=lambda *a: None)
        st = refresh(cache=cache, fetcher=fx, log=lambda *a: None)
        n_codes = len([c for c in wanted_codes() if c in val])
        chk(not st["errors"] and st.get("ok_at"), f"首次抓取成功（錯誤 {st['errors']}）")
        chk(st["requests"] == 1 + n_codes + 4, f"請求數 {st['requests']}＝目錄 1＋代碼 {n_codes}＋說明頁與聯準會 4")
        chk(len(list((cache / "ofr").glob("*.json"))) == n_codes, "每個代碼一個原始檔")
        chk(set(st["ofr"]["missing"]) == {c for c in wanted_codes() if c not in val}, f"目錄裡沒有的代碼記成 missing：{st['ofr']['missing']}")
        chk(all(s >= 0 for s in slept) and len(slept) >= n_codes, f"請求間隔有等（等了 {len(slept)} 次）")
        chk(all(u.startswith(("https://data.financialresearch.gov/", "https://www.financialresearch.gov/", "https://www.federalreserve.gov/")) for u in hits),
            "只連 OFR 與聯準會（沒有 sec.gov）")
        chk(not any("sec.gov" in u for u in plan()), "--plan 的網址沒有 sec.gov")
        # 失敗保留舊快取
        before = {p.name: p.read_bytes() for p in (cache / "ofr").glob("*.json")}
        fed_before = (cache / FED_CSV_NAME).read_bytes()
        n_hit = len(hits)

        def bad_getter(url, timeout=None):
            hits.append(url)
            if "NAV_SUM" in url and "STRATEGY" not in url or url == OFR_CATALOG:
                return 200, resp[url]
            raise urllib.error.URLError("模擬 DNS 斷線")

        fx2 = Fetcher(cache=cache, getter=bad_getter, sleep=lambda s: None, clock=lambda: 0.0, retries=1, log=lambda *a: None)
        st2 = refresh(cache=cache, fetcher=fx2, log=lambda *a: None)
        chk(st2["errors"] and st2["ok_at"] == st["ok_at"], f"斷線時記錯誤、ok_at 不前進（{len(st2['errors'])} 個錯誤）")
        chk({p.name: p.read_bytes() for p in (cache / "ofr").glob("*.json")} == before and (cache / FED_CSV_NAME).read_bytes() == fed_before,
            "斷線時舊快取一個位元組都沒變（OFR 整批換、Fed 各自換）")
        chk(not list(cache.glob(".stage-ofr-*")), "暫存資料夾清掉了")
        chk(len(hits) - n_hit >= 3, f"網路錯誤有重試（送了 {len(hits) - n_hit} 次）")
        # probe：last_update 沒變就只抓 1＋4 次
        fx3 = Fetcher(cache=cache, getter=getter, sleep=lambda s: None, clock=lambda: 0.0, log=lambda *a: None)
        st3 = refresh(cache=cache, fetcher=fx3, log=lambda *a: None, probe=True)
        chk(st3["requests"] == 2 and not st3["errors"] and st3["fed_check"]["same"] == 1,
            f"日常更新沒有新資料：只送 {st3['requests']} 次（OFR NAV 1＋聯準會 CSV 1，說明頁不重抓）")
        # 整理
        site = make_site(cache=cache, today=dt.date(2026, 11, 27))
        i = len(dates) - 1
        eq = next(m for m in site["markets"] if m["id"] == "equity")
        nav = val["FPF-ALLQHF_NAV_SUM"]
        chk(fnum(eq["latest"]["long"], 6) == fnum(pct(val["FPF-ASSETCLASS_EQUITIES_LGNE_SUM"][i], nav[i]), 6), f"股市多方％＝LGNE ÷ NAV（{eq['latest']['long']}）")
        bd = next(m for m in site["markets"] if m["id"] == "bonds")
        want = sum(val[f"FPF-ASSETCLASS_{c}_SGNE_SUM"][i] for c in ("USGOV", "SOVEREIGN", "CREDIT"))
        chk(bd["latest"]["short_usd"] == want and len(bd["parts"]) == 4, "債市空方＝三類相加、可展開三類＋公債")
        chk(next(m for m in site["markets"] if m["id"] == "ird")["classes"] == ["IRD"] and "IRD" not in bd["classes"], "利率衍生品另列、不併入債市")
        cm = next(m for m in site["markets"] if m["id"] == "commodity")
        chk(cm.get("no_data") and cm["long"] is None and cm["latest"]["long"] is None and "沒有單獨的商品欄" in cm["note"] and "%" not in cm["seen"],
            "商品列沒有數字、標明沒有單獨的欄")
        ot = next(m for m in site["markets"] if m["id"] == "other")
        chk(ot["classes"] == ["OTHER"] and ot["seen"].startswith("「其他」類（含商品") and "商品多方" not in md_all(site), "「其他」類另成一列、主詞不是「商品」")
        cs0 = next(m for m in site["markets"] if m["id"] == "cash")
        chk(cs0["gaps"] == [] , "假資料沒有缺值季")
        cs = next(m for m in site["markets"] if m["id"] == "cash")
        chk(abs(cs["latest"]["long"] - 10.0) < 1e-6, f"現金回推＝Σ 5%×總資產 ÷ 淨資產＝10%（{cs['latest']['long']}）")
        chk(site["recon_summary"]["n_ok"] == site["recon_summary"]["n"], f"對帳全部相符：{site['recon_summary']}")
        chk(all(q["found"] for q in site["quotes"].values()) and all(q["found"] for q in site["fed"]["quotes"].values()), "原文句子都在快取頁裡找到")
        chk(site["defs"]["FPF-ASSETCLASS_FX_GNE_SUM"]["notes"] == "假定義 FPF-ASSETCLASS_FX_GNE_SUM", "defs 存的是 metadata 原文")
        chk(all(m["seen"].count("→") >= 2 and "2019Q4→2020Q1" in m["seen"] for m in site["markets"] if not m.get("no_data")), "每個市場一句「看到什麼」（起點→最新、2020Q1）")
        chk(site["fed"]["latest"]["q"] == "2025Q4" and site["fed"]["deriv"]["in_total"] is False, "聯準會最新一季、衍生品不在總資產內")
        chk(site["fed"]["defs_missing"] == [] and site["fed"]["defs"]["Loans, secured borrowing via domestic prime brokerages ; liability"],
            "聯準會欄名「… ; liability」（多一個空白）也對到字典定義")
        # 四捨五入：ROUND_HALF_UP 從原始值格式化一次；變化量用原始值相減
        sq = _seen("測", ["2019-12-31", "2020-03-31"], [Decimal("2.25"), Decimal("7.10")])
        chk("2.3%" in sq and "+4.9 個百分點" in sq and "+4.8" not in sq, f".x5 進位、變化量用原始值相減（{sq}）")
        p1 = pct(Decimal("2825.0"), Decimal("10000.0"))
        chk(fnum(p1) == "28.3" and fnum(pct(2825.0, 10000.0)) == "28.3" and fnum(_jsonable(p1)) == "28.3" and fnum(Decimal("-2.25")) == "-2.3"
            and fnum(9.45) == "9.5" and fnum(-0.04) == "0.0", "28.25→28.3、-2.25→-2.3、9.45→9.5（經過 site.json 的數字也一樣）")
        chk(len(site["cohort"]["rows"]) == 11 and next(c for c in site["cohort"]["rows"] if c["key"] == "berkshire")["cohort"] == "none", "11 家分群、波克夏不歸群")
        md = markdown(site)
        chk("最新一季五大市場" in md and "原文定義" in md and "策略分群" in md, "--md 有五大市場表、策略分群、代碼原文定義")
        # 錯的分群檔
        bad = td / "bad.toml"
        bad.write_text(COHORT_TOML.read_text(encoding="utf-8").replace('cohort = "MACRO"', 'cohort = "GLOBAL"', 1), encoding="utf-8")
        try:
            load_cohort(bad)
            chk(False, "錯的 cohort 要丟例外")
        except CohortError:
            chk(True, "錯的 cohort 丟 CohortError（不靜默略過）")
        # build：離線、快取不在
        n_hit = len(hits)
        e = build(log=lambda *a: None, out_dir=out, offline=True, cache=cache)
        chk(e is None and json.loads((out / "site.json").read_text(encoding="utf-8"))["ok"], "離線 build 只讀快取、寫 site.json")
        e = build(log=lambda *a: None, out_dir=out, offline=True, cache=td / "nope")
        s2 = json.loads((out / "site.json").read_text(encoding="utf-8"))
        chk(e is not None and s2["ok"] is False, "快取不在：回傳錯誤（給 SOFT_FAILS）並寫 ok=false")
        # build：上線但快取很新 → 不送請求；過期 → probe
        e = build(log=lambda *a: None, out_dir=out, offline=False, cache=cache, fetcher=Fetcher(cache=cache, getter=getter, sleep=lambda s: None, clock=lambda: 0.0))
        chk(len(hits) == n_hit and e is None, "快取未滿 7 天：analyze 不送任何請求")
        later = _now() + dt.timedelta(days=8)
        e = build(log=lambda *a: None, out_dir=out, offline=False, cache=cache, now=later,
                  fetcher=Fetcher(cache=cache, getter=getter, sleep=lambda s: None, clock=lambda: 0.0))
        chk(len(hits) - n_hit == 2 and e is None, f"快取過期：analyze 只送探測 2 次（OFR NAV＋聯準會 CSV；{len(hits) - n_hit} 次）")
        FX = lambda: Fetcher(cache=cache, getter=getter, sleep=lambda s: None, clock=lambda: 0.0)
        t = _now()
        st5 = refresh(cache=cache, fetcher=FX(), log=lambda *a: None, probe=True, now=t + dt.timedelta(days=9))
        chk(st5["requests"] == 1 and st5["fed_check"]["same"] == 2 and not st5["errors"],
            f"聯準會 CSV 連續 2 次沒變：之後只送 OFR 探測 1 次（{st5['requests']} 次）")
        st6 = refresh(cache=cache, fetcher=FX(), log=lambda *a: None, probe=True, now=t + dt.timedelta(days=100))
        chk(st6["requests"] == 2 and st6["fed_check"]["same"] == 3, f"滿 90 天才再查聯準會（{st6['requests']} 次）")
        # 新一季：探測發現 (last_update, 最後一季) 變了 → 整批重抓（聯準會還沒到 90 天，不查）
        resp2, _, _ = _fake_world(bump=1.0)
        fed_bytes = resp[FED_CSV]
        resp.clear()
        resp.update(resp2)
        st4 = refresh(cache=cache, fetcher=FX(), log=lambda *a: None, probe=True, now=t + dt.timedelta(days=101))
        chk(st4["requests"] == 3 + n_codes and not st4["errors"], f"OFR 有新資料：探測＋目錄＋全部代碼＋OFR 說明頁（{st4['requests']} 次）")
        chk(json.loads((cache / "ofr" / "FPF-ALLQHF_NAV_SUM.json").read_text())["FPF-ALLQHF_NAV_SUM"]["metadata"]["schedule"]["last_update"] == "2026-12-16 10:00:00",
            "整批換成新一季")
        resp[FED_CSV] = fed_bytes.replace(b"2025:Q4", b"2026:Q1")
        st7 = refresh(cache=cache, fetcher=FX(), log=lambda *a: None, probe=True, now=t + dt.timedelta(days=200))
        chk(st7["requests"] == 4 and st7["fed_check"]["same"] == 0 and (cache / FED_CSV_NAME).read_bytes() == resp[FED_CSV],
            f"聯準會 CSV 變了：補抓說明頁與字典、計數歸零（{st7['requests']} 次）")
        # 缺值季：FOF 現金比在某一季是 null → 現金那一季沒有數字、記在 gaps、看到什麼不拿它當最高最低
        fp = cache / "ofr" / "FPF-STRATEGY_FOF_CASHRATIO_GAVWMEAN.json"
        d0 = json.loads(fp.read_text())
        d0["FPF-STRATEGY_FOF_CASHRATIO_GAVWMEAN"]["timeseries"]["aggregation"][1][1] = None
        fp.write_text(json.dumps(d0))
        s3 = make_site(cache=cache, today=dt.date(2026, 11, 27))
        c3 = next(m for m in s3["markets"] if m["id"] == "cash")
        gq = qlabel(dates[1])
        chk(c3["long"][1] is None and c3["gaps"] == [dict(q=gq, date=dates[1], missing=["FPF-STRATEGY_FOF_CASHRATIO_GAVWMEAN"])]
            and gq in c3["note"] and f"（{gq}）" not in c3["seen"], f"缺值季 {gq}：現金沒有數字、說明寫出缺哪個代碼、不當最高最低")
    chk(True, f"selftest 共送假請求 {len(hits)} 次、沒有真的連網")
    print("HFAGG SELFTEST", "PASSED" if ok else "FAILED")
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser(description="對沖基金業整體：五大市場放了多少（OFR Form PF 合計＋聯準會資產負債表）")
    ap.add_argument("--plan", action="store_true", help="只列出會抓哪些網址（不連網）")
    ap.add_argument("--refresh", action="store_true", help="抓兩個來源（手動；約 140 次請求）")
    ap.add_argument("--report", action="store_true", help="只讀快取重算 data/hfagg/site.json 並印摘要")
    ap.add_argument("--md", action="store_true", help="印出給團隊的文字摘要（Markdown）")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--check", nargs=2, metavar=("代碼", "YYYY-MM-DD"), help="抽查一格：原始檔 vs site.json")
    a = ap.parse_args(argv)
    if a.selftest:
        return 0 if selftest() else 1
    if a.plan:
        cat = _load_json(RAW / CATALOG_NAME)
        urls = plan(cat)
        print("\n".join(urls))
        print(f"共 {len(urls)} 個網址（{'依快取的 OFR 目錄過濾' if cat else '還沒有 OFR 目錄快取，列的是規格的全部代碼'}）")
        return 0
    if a.refresh:
        st = refresh()
        print(json.dumps({k: v for k, v in st.items() if k != "ofr"}, ensure_ascii=False))
        if st["errors"]:
            return 1
        e = build(offline=True)
        return 0 if e is None else 1
    if a.check:
        return 0 if check(*a.check) else 1
    if a.report or a.md:
        e = build(offline=True, log=(lambda *x: None) if a.md else print)
        site = _load_json(OUT_DIR / "site.json") or {}
        if a.md:
            sys.stdout.write(markdown(site))
        elif site.get("ok"):
            i = len(site["dates"]) - 1
            for m in site["markets"]:
                x = m["latest"]
                print(f"{m['name']:<6} 多 {_p(x['long'])}  空 {_p(x['short'])}  淨 {_p(x['net'])}")
            print(f"對帳 {site['recon_summary']}")
        return 0 if e is None else 1
    ap.print_help()
    return 0


if __name__ == "__main__":
    # `python3 -m gfd.hfagg` 時這個檔是 __main__，analysis／build import 的是另一個模組物件 gfd.hfagg：一律交給模組本尊執行（同 gfd/inst13f.py）
    from gfd import hfagg as _self
    sys.exit(_self.main())
