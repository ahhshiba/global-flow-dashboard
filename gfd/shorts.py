"""機構具名空單（2026-11-23）：歐洲／英國／日本主管機關公開揭露的個別機構淨空部位。

為什麼要這份資料：13F 只有美股多頭；美國沒有個別機構空單的公開資料。歐盟 Short Selling Regulation（2012-11 起）與
英國（2012-11～2026-07-10）規定淨空部位 ≥ 發行股本 0.5% 要具名公開；日本東證公開「空売り残高割合 0.5% 以上」的回報。
這是唯一公開、看得到「哪一家機構做空哪一檔股票」的來源。

來源（只連各主管機關或其指定公告網站；2026-11-23 逐一確認格式）：
  UK  FCA（英國金融行為監理總署）  short-positions-daily-update.xlsx：舊制具名揭露的封存檔（2012-10-31～2026-07-09，約 10.9 萬列）。
       2026-07-13 起英國改新制，只公布每家公司的「合計」空單（匿名），不再具名 → 英國的具名資料停在 2026-07-09。
  DE  德國聯邦公報 Bundesanzeiger（BaFin 指定的公告處） Netto-Leerverkaufspositionen，勾「含歷史資料」後的 CSV（一次 3 個請求：
       開頁拿 session → 送搜尋表單 → 下載 CSV）。
  NL  荷蘭 AFM 登記簿匯出：netto-shortposities actueel（現行）＋ historie（歷史）兩個 CSV。
  JP  日本取引所 JPX「空売りの残高に關する情報」：每個營業日一個 .xls（BIFF8 舊格式，用本檔的最小讀取器），公開網站只留最近約 12 個月
       （本月一頁＋00-archives-01～12 共 13 頁）；更早的只在付費的 J-Quants，所以日本只有最近一年。
  沒有做的：法國 AMF（歷史檔放在 data.gouv.fr，不是 AMF 自己的網站；且 data.gouv 2026-08 公告更新中斷）、義大利 Consob
  （2026-11-23 下載 PncPubbl.xlsx 回的是 Radware 驗證碼頁＝被擋，依規定停下不繞過）、西班牙 CNMV（沒有確認到整批下載檔，沒有花請求去試）。

限制（網頁與 --md 常駐）：
- 只有跨過 0.5%（以及之後每 0.1% 變動）才申報；跌破 0.5% 就從公開資料「消失」——消失不代表回補完，只代表低於 0.5%。
- 只有歐洲（德、荷）、英國、日本的股票；看不到美股空單；看不到單純的指數期貨、債券、外匯空單。
- 口徑：歐盟／英國的「淨空部位」是經濟淨額，含衍生品（CFD、交換、選擇權 delta、指數與一籃子按權重攤入），所以期貨與交換已經算進
  每家公司的淨額裡，但分不出哪部分來自衍生品；日本只算「空賣現股的餘額」（ご利用の手引き：空売りをした指定有価証券に係る残高），不含衍生品。
- 日本的回報只在「有空賣的那天」提出，持有不動就不會再出現、跌破 0.5% 也不公開 → 日本看不出部位何時結束；本模組對日本只算
  「這個月有沒有公開回報」，現行清單＝最近 JP_WINDOW_DAYS 天內有回報的。
- 同一集團不同子公司各自申報（例：Citadel Advisors LLC 與 Citadel Europe LLP），檔數以「發行公司」去重；合計比例是各筆揭露比例直接相加
  （不同公司的股本比例相加沒有經濟意義，只是「量有多大」的粗指標）。

python3 -m gfd.shorts --backfill        首次回補（手動；事前估計約 270 次請求，每 3 秒最多 1 次，約 15 分鐘）
python3 -m gfd.shorts --md              團隊摘要（每家一節；最後附「名單外但空單最多的前 10 個主體」與名稱對照筆數）
python3 -m gfd.shorts --selftest        封閉自我測試（假檔，不連網、不寫正式 data/）
python3 -m gfd.shorts --check DE 2020-03-12 bridgewater   抽查：那一天、那一國、那一家的原始列與整理後的狀態
"""
import argparse
import collections
import csv
import datetime as dt
import http.cookiejar
import io
import json
import os
import pathlib
import re
import struct
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "raw" / "shorts"
OUT_DIR = ROOT / "data" / "shorts"
UA = "global-flow-dashboard research tool"     # 通用名稱，不放任何人的聯絡資訊
MIN_GAP = 3.05                                  # 規格：每 3 秒最多 1 次
TPE = dt.timezone(dt.timedelta(hours=8))
THRESHOLD = 0.5                                 # 公開門檻（% 發行股本）
STALE_DAYS = 365                                # 歐英：最後一筆 ≥0.5% 之後超過一年沒有任何更新 → 視為過期，不算現行（多半是下市或主管機關沒清）
JP_WINDOW_DAYS = 30                             # 日本：最近 30 天內有公開回報才算「現行」
UPDATE_MAX = 5                                  # analyze 每次最多幾次請求
REFRESH_HOURS = 20                              # 同一來源 20 小時內不再更新
BLOCK_FILE = "blocked.json"
BLOCK_COOLDOWN_H = 24
FIRST_MONTH = "2012-11"
OFFLINE_ENV = "GFD_SHORTS_OFFLINE"              # 設了就不連網（只讀快取）
SEAL_ENV = "GFD_SELFTEST_SEALED"                         # 歐盟 SSR 生效的月份

SOURCES = [
    dict(code="UK", name="英國", reg="FCA（金融行為監理總署）", start="2012-11-01", end="2026-07-09",
         url="https://www.fca.org.uk/publication/data/short-positions-daily-update.xlsx",
         page="https://www.fca.org.uk/markets/short-selling/notification-disclosure-net-short-positions",
         scope="淨空部位（經濟淨額，含 CFD、交換、選擇權 delta、指數按權重攤入）；2026-07-13 起改新制只公布匿名合計，具名資料停在 2026-07-09",
         cost=1, frozen=True),
    dict(code="DE", name="德國", reg="BaFin（經 Bundesanzeiger 聯邦公報公告）", start="2012-11-01", end=None,
         url="https://www.bundesanzeiger.de/pub/en/nlp?0", page="https://www.bundesanzeiger.de/pub/en/nlp?0",
         scope="淨空部位（歐盟 SSR 口徑，含衍生品經濟淨額）", cost=3, frozen=False),
    dict(code="NL", name="荷蘭", reg="AFM（金融市場管理局）", start="2012-11-01", end=None,
         url="https://www.afm.nl/en/sector/registers/meldingenregisters/netto-shortposities-historie",
         page="https://www.afm.nl/en/sector/registers/meldingenregisters/netto-shortposities-actueel",
         scope="淨空部位（歐盟 SSR 口徑，含衍生品經濟淨額）", cost=2, frozen=False),
    dict(code="JP", name="日本", reg="JPX 東京證券交易所", start=None, end=None,
         url="https://www.jpx.co.jp/markets/public/short-selling/index.html",
         page="https://www.jpx.co.jp/markets/public/short-selling/01.html",
         scope="空賣現股的餘額（不含衍生品）；只在有空賣的那天回報、跌破 0.5% 不公開；公開網站只留最近約 12 個月",
         cost=None, frozen=False),
]
SRC = {s["code"]: s for s in SOURCES}
SKIPPED = [
    dict(country="法國", reg="AMF", reason="歷史檔放在 data.gouv.fr（政府開放資料平台，不是 AMF 自己的網站），且該平台 2026-08 公告更新中斷；依規定只連主管機關網站，沒有做"),
    dict(country="義大利", reg="Consob", reason="2026-11-23 下載 PncPubbl.xlsx 回的是 Radware 驗證碼頁（被擋），依規定停下、不換方法繞過"),
    dict(country="西班牙", reg="CNMV", reason="沒有確認到整批下載的檔案（只看到逐家公司的頁面），沒有花請求去試"),
]
AFM_CUR = "https://www.afm.nl/export.aspx?type=8a46a4ef-f196-4467-a7ab-1ae1cb58f0e7&format=csv"
AFM_HIST = "https://www.afm.nl/export.aspx?type=3ca31b3d-23d9-4fa2-b846-29c7e3f0e5ff&format=csv"
DE_SEARCH = "https://www.bundesanzeiger.de/pub/en/nlp?0-1.-nlp~filter~form~panel-form"
JPX = "https://www.jpx.co.jp"
JP_PAGES = ["/markets/public/short-selling/index.html"] + [f"/markets/public/short-selling/00-archives-{k:02d}.html" for k in range(1, 13)]

# ───────────────────────── 名稱對照（精確比對；寫死，2026-11-23 由四國原始檔逐一確認） ─────────────────────────
# 只比對「去掉前後空白、連續空白併成一個」之後完全相同的字串，不做模糊比對、不忽略大小寫。
# 每個名稱後面註明在哪幾國的檔裡出現過（UK／DE／NL／JP）。since＝這個主體從哪天起算是這家集團的（收購）。
# 刻意不收：Citadel Securities 系列（造市商，和 Citadel 對沖基金是不同公司）、Highbridge、Marshall Wace（不在 10 家名單）。
INSTITUTIONS = [
    dict(key="bridgewater", label="Bridgewater", names=[
        ("Bridgewater Associates, LP", "DE NL"), ("Bridgewater Associates LP", "UK")]),
    dict(key="millennium", label="Millennium", names=[
        ("Millennium International Management LP", "UK DE NL"), ("Millennium Capital Partners LLP", "UK DE NL"),
        ("Millennium Capital (DIFC) Limited", "UK NL"), ("Millennium Capital Management (DIFC) Limited", "DE"),
        ("Millennium Capital Management France SAS", "UK NL"), ("Millennium Capital Jersey Limited", "UK"),
        ("Millennium Capital Management (Hong Kong) Limited", "UK DE NL"), ("Millennium Capital Management Asia Limited", "DE"),
        ("Millennium Capital Management (Australia) PTY LTD", "DE")]),
    dict(key="citadel", label="Citadel", names=[
        ("Citadel Advisors LLC", "UK DE NL"), ("Citadel Advisors II LLC", "UK DE NL"), ("Citadel Europe LLP", "UK DE NL"),
        ("Citadel Advisors Europe Limited", "UK DE NL"), ("Citadel Asia Limited", "DE"), ("Citadel GP LLC", "DE NL")]),
    dict(key="renaissance", label="Renaissance", names=[("Renaissance Technologies LLC", "UK DE NL")]),
    dict(key="twosigma", label="Two Sigma", names=[
        ("Two Sigma Investments, LP", "UK DE NL JP"), ("Two Sigma Advisers, LP", "UK DE"), ("Two Sigma Advisers, LLC", "NL"),
        ("Two Sigma Absolute Return Portfolio, LLC", "JP"), ("Two Sigma Equity Spectrum Portfolio, LLC", "JP")]),
    dict(key="deshaw", label="D. E. Shaw", names=[
        ("D. E. Shaw & Co. LP", "UK"), ("D. E. Shaw & Co., L.P.", "DE NL"), ("D.E. Shaw & Co., L.P.", "NL"),
        ("D. E. Shaw & Co. (London), LLP", "UK NL"), ("D.E. Shaw & Co. (London), LLP", "DE"), ("D. E. Shaw & Co. (U.K.), Ltd.", "UK DE"),
        ("D. E. Shaw Investment Management, L.L.C.", "UK"), ("D. E. Shaw Valence International, Inc.", "DE JP")]),
    dict(key="aqr", label="AQR", names=[("AQR Capital Management, LLC", "UK DE NL JP")]),
    dict(key="elliott", label="Elliott", names=[
        ("Elliott Investment Management, L.P", "UK NL"), ("Elliott Investment Management L.P.", "DE"),
        ("ELLIOTT MANAGEMENT CORPORATION", "UK"), ("Elliott Management Corporation", "NL"), ("Elliott Capital Advisors, L.P.", "DE")]),
    dict(key="man", label="Man Group", names=[
        ("GLG Partners LP", "UK DE NL"), ("AHL Partners LLP", "UK DE NL JP"), ("Man Investments Limited", "NL"), ("Man Solutions Limited", "JP"), ("MAN SOLUTIONS LIMITED", "JP"),
        ("Numeric Investors LLC", "UK DE NL JP")],
     since={"Numeric Investors LLC": "2014-10-01"},
     note="GLG Partners＝Man GLG、AHL Partners＝Man AHL（Man Group 子公司）；Numeric Investors 在 2014 年第 3 季被 Man Group 收購（確切完成日查不到），從 2014-10-01 起算"),
    dict(key="point72", label="Point72", names=[
        ("Point72 Asset Management, L.P.", "UK DE NL"), ("Point72 Europe (London) LLP", "UK DE"), ("POINT72 EUROPE (LONDON) LLP", "DE"),
        ("Point72 Europe (London), LLP", "NL"), ("Point72 (DIFC) Limited", "UK"), ("Point72 Asia (Singapore) Pte. Ltd.", "DE"),
        ("Point72 Italy S.R.L", "DE"), ("Point72 Middle East FZE", "DE"), ("Point72 Hong Kong Limited", "JP"),
        ("Point72 Asset Management, L.P., not individually, but solely in its capacity as the manager of Point72 Associates, LLC", "JP")]),
]
INST_KEYS = [i["key"] for i in INSTITUTIONS]


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


NAME_MAP = {_norm(n): i["key"] for i in INSTITUTIONS for n, _ in i["names"]}
NAME_SINCE = {_norm(n): d for i in INSTITUTIONS for n, d in (i.get("since") or {}).items()}


def match(name, date=None):
    """精確對照：回傳機構 key 或 None。date（ISO）早於 since 的不算。"""
    n = _norm(name)
    k = NAME_MAP.get(n)
    if k is None:
        return None
    s = NAME_SINCE.get(n)
    if s and date and date < s:
        return None
    return k


# ───────────────────────── 產業粗分（只看發行公司英文名稱的關鍵字；寫死，對不到的歸「未分類」並在頁面寫比例） ─────────────────────────
INDUSTRY_RULES = [
    ("金融", r"aberdeen|jupiter fund|st\. james|hargreaves|pfandbrief|virgin money|admiral group|close brothers|\bbank|banco|banca|bancorp|\bbnp\b|commerzbank|deutsche bank|\bing groep|abn amro|insurance|versicherung|assicurazion|allianz|\baxa\b|aegon|"
             r"nn group|munich re|hannover r|\bre\b.*insur|financ|asset management|holdings? plc.*invest|investment trust|securities|"
             r"\blloyds|barclays|hsbc|natwest|prudential|aviva|legal & general|standard chartered|\bmorgan|nomura|mizuho|sumitomo mitsui|"),
    ("醫療", r"pharming|gerresheimer|morphosys|livanova|indivior|carl zeiss meditec|convatec|apothek|pharma|therap|\bbio|health|medic|clinic|genom|diagnos|bayer|fresenius|qiagen|siemens healthineers|evotec|"
             r"astrazeneca|glaxo|\bgsk\b|hikma|smith & nephew|argenx|galapagos|philips|"),
    ("能源與公用事業", r"drax|pennon|severn trent|united utilities|encavis|enquest|hunting plc|alfen|utilit|water|\boil\b|\bgas\b|petro|energ|\bpower|solar|wind|\bshell\b|\bbp\b|\brwe\b|e\.on|uniper|nordex|tullow|\bsse\b|centrica|vopak|sbm offshore|fugro|inpex|eneos|"),
    ("原物料", r"johnson matthey|victrex|mondi|aperam|arcelormittal|\boci n\.v|imcd|symrise|kl[öo]ckner|croda|ds smith|synthomer|brenntag|heidelberg|cement|mining|\bmetal|steel|\bgold|silver|copper|chemi|chemie|basf|covestro|lanxess|evonik|wacker|k\+s|\bdsm|akzo|thyssen|salzgitter|aurubis|"
               r"glencore|anglo american|rio tinto|antofagasta|fresnillo|\bpaper|material|"),
    ("科技", r"aixtron|siltronic|teamviewer|ncc group|sage group|tomtom|kainos|cancom|scout24|rightmove|yougov|gb group|paypoint|tungsten|signify|osram|mony group|tech|software|semicond|micro|digital|\bdata|systems|electronic|\bsap\b|infineon|asml|\basm\b|besi|be semiconductor|adyen|"
             r"prosus|\bnetwork|online|internet|computing|cloud|\bai\b|"),
    ("通訊", r"telef[óo]nica|inmarsat|\bwpp\b|\bitv\b|pearson|future plc|telecom|telekom|communica|vodafone|\bbt group|kpn|1&1|freenet|united internet|\bmedia|music|"),
    ("汽車", r"\bauto|motor|automotive|volkswagen|porsche|daimler|mercedes|\bbmw\b|bayerische motoren|continental|schaeffler|traton|"
             r"stellantis|toyota|nissan|honda|mazda|subaru|"),
    ("不動產", r"wereldhave|hansteen|hammerson|euroshop|aroundtown|persimmon|taylor wimpey|berkeley group|vistry|crest nicholson|barratt|countryside|real estate|propert|immobil|wohnen|vonovia|\breit\b|realty|land securities|segro|british land|"),
    ("消費", r"hugo boss|kingfisher|burberry|whitbread|domino|greggs|delivery hero|wh smith|greencore|tate & lyle|william hill|currys|entain|flutter|halfords|next plc|just eat|marston|dairy crest|ladbrokes|greene king|cineworld|dunelm|ssp group|\bsaga\b|card factory|merlin|frasers|eventim|metro ag|basic-fit|evoke|\bthg\b|inchcape|howden|retail|\bfood|brew|beverage|supermarket|stores|fashion|apparel|adidas|puma|zalando|hellofresh|ahold|\bheineken|unilever|"
             r"\btesco|sainsbury|marks and spencer|\bboohoo|\basos|ocado|travel|hotel|airline|lufthansa|\btui\b|cinema|restaurant|"
             r"\bhome|consumer|\bsport|"),
    ("工業", r"weir group|john wood|capita|leoni|gea group|bilfinger|babcock|serco|\bamec\b|d[üu]rr|meggitt|ibstock|rentokil|genuit|senior plc|\bg4s\b|coats group|smiths group|kier group|renewi|renk|deutz|bunzl|spirax|intertek|spectris|\bimi plc|essentra|cobham|\bbam groep|aggreko|travis perkins|easyjet|wizz air|postnl|international distribution|mobico|fraport|firstgroup|trainline|\baa plc|industr|engineer|construct|\bbuild|aerospace|defen|airbus|siemens|\bmtu\b|rheinmetall|hochtief|thales|rolls-royce|\bbae\b|"
             r"logist|shipping|transport|\bpost\b|machin|elevator|kion|knorr|"),
]
_IND_RE = [(lab, re.compile(pat.rstrip("|"), re.I)) for lab, pat in INDUSTRY_RULES]


def industry(name):
    s = str(name or "")
    for lab, rx in _IND_RE:
        if rx.search(s):
            return lab
    return "未分類"


ISIN_COUNTRY = {"GB": "英國", "DE": "德國", "NL": "荷蘭", "JP": "日本", "IE": "愛爾蘭", "LU": "盧森堡", "JE": "澤西島", "GG": "根西島",
                "IM": "曼島", "US": "美國", "CH": "瑞士", "FR": "法國", "BE": "比利時", "AT": "奧地利", "IT": "義大利", "ES": "西班牙",
                "BM": "百慕達", "KY": "開曼", "CA": "加拿大", "AU": "澳洲", "SE": "瑞典", "DK": "丹麥", "FI": "芬蘭", "NO": "挪威"}


def issuer_country(isin):
    c = str(isin or "")[:2].upper()
    return ISIN_COUNTRY.get(c, c or "?")


# ───────────────────────── 抓取 ─────────────────────────
class Blocked(RuntimeError):
    """主管機關回 401／403／429、驗證碼頁或格式不對：這個來源停下。"""


class LimitReached(RuntimeError):
    """這次的請求數用完了。"""


def _real_open(opener, url, data=None, timeout=120):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, (e.read() or b"")


class Fetcher:
    """每個請求之間至少 MIN_GAP 秒；每次請求記在 requests.jsonl；被擋就寫 blocked.json，該來源 24 小時內不再問。
    getter(url, data)→(status, body) 可注入（selftest 用假伺服器）；有 cookie（德國要 session）。"""

    def __init__(self, cache=CACHE, getter=None, sleep=time.sleep, clock=time.monotonic, wall=None, max_requests=None, log=print):
        self.cache = pathlib.Path(cache)
        self.jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.getter = getter or (lambda url, data=None: _real_open(opener, url, data))
        self.sleep, self.clock = sleep, clock
        self.wall = wall or (lambda: dt.datetime.now(TPE))
        self.max_requests = max_requests
        self.log = log
        self.n = 0
        self.last = None

    def _blocks(self):
        try:
            return json.loads((self.cache / BLOCK_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def blocked_recently(self, src):
        b = self._blocks().get(src)
        if not b:
            return None
        try:
            at = dt.datetime.fromisoformat(b["at"])
        except (KeyError, ValueError, TypeError):
            return None
        return at if (self.wall() - at).total_seconds() < BLOCK_COOLDOWN_H * 3600 else None

    def request(self, src, url, data=None, expect=None):
        """expect：檢查回應內容的函式（不對就丟 Blocked）。回傳 body。"""
        at = self.blocked_recently(src)
        if at is not None:
            raise Blocked(f"{src}：{at:%m-%d %H:%M} 被擋過，{BLOCK_COOLDOWN_H} 小時內不再送請求（確認沒事後刪掉 {self.cache / BLOCK_FILE} 裡的 {src}）")
        if self.max_requests is not None and self.n >= self.max_requests:
            raise LimitReached("達到這次的請求上限")
        if self.last is not None:
            gap = self.clock() - self.last
            if gap < MIN_GAP:
                self.sleep(MIN_GAP - gap)
        self.last = self.clock()
        self.n += 1
        err, status, body = None, 0, b""
        try:
            status, body = self.getter(url, data)
            if status in (401, 403, 429):
                raise Blocked(f"{src} 回 HTTP {status}（疑似被擋），停下")
            if status != 200:
                raise RuntimeError(f"{src} 回 HTTP {status}")
            head = body[:2000].lower()
            if b"captcha" in head or b"radware" in head or b"access denied" in head:
                raise Blocked(f"{src} 回的是驗證碼／封鎖頁：{body[:80]!r}")
            if expect is not None:
                expect(body)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            err = RuntimeError(f"{src} 連線失敗：{e!r}")
        except Exception as e:  # noqa: BLE001
            err = e
        self._logreq(src, url, status, len(body), err)
        if isinstance(err, Blocked):
            try:
                b = self._blocks()
                b[src] = dict(at=self.wall().isoformat(timespec="seconds"), url=url, why=str(err))
                self.cache.mkdir(parents=True, exist_ok=True)
                (self.cache / BLOCK_FILE).write_text(json.dumps(b, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
        if err is not None:
            raise err
        return body

    def _logreq(self, src, url, status, size, err):
        try:
            self.cache.mkdir(parents=True, exist_ok=True)
            with open(self.cache / "requests.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(dict(at=self.wall().isoformat(timespec="seconds"), src=src, url=url, http=status, bytes=size,
                                        err=repr(err) if err else None), ensure_ascii=False) + "\n")
        except OSError:
            pass


def _save(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(body)                  # 原始檔逐位元組保存（抽查對照用）
    tmp.replace(path)


def _expect_zip(body):
    if body[:2] != b"PK":
        raise Blocked(f"回的不是 xlsx（疑似封鎖頁）：{body[:80]!r}")
    zipfile.ZipFile(io.BytesIO(body)).testzip()


def _expect_csv(first_cell):
    def f(body):
        if first_cell.encode() not in body[:300]:
            raise Blocked(f"回的不是預期的 CSV（開頭沒有 {first_cell}）：{body[:80]!r}")
    return f


def _expect_xls(body):
    if body[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise Blocked(f"回的不是 xls（疑似封鎖頁）：{body[:80]!r}")


def _expect_html(body):
    if b"<html" not in body[:3000].lower():
        raise Blocked(f"回的不是網頁：{body[:80]!r}")


def _state_path(cache):
    return pathlib.Path(cache) / "state.json"


def _load_state(cache):
    try:
        return json.loads(_state_path(cache).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(cache, st):
    _save(_state_path(cache), json.dumps(st, ensure_ascii=False, indent=1).encode("utf-8"))


def fetch_uk(fx, cache):
    body = fx.request("UK", SRC["UK"]["url"], expect=_expect_zip)
    _save(pathlib.Path(cache) / "uk" / "short-positions-daily-update.xlsx", body)


def fetch_nl(fx, cache):
    for name, url in (("netto-shortposities-actueel.csv", AFM_CUR), ("netto-shortposities-historie.csv", AFM_HIST)):
        body = fx.request("NL", url, expect=_expect_csv("Positie houder"))
        _save(pathlib.Path(cache) / "nl" / name, body)


def fetch_de(fx, cache):
    """開頁（拿 session cookie）→ 送「含歷史資料」的搜尋 → 從回應頁找 CSV 連結下載。"""
    fx.request("DE", SRC["DE"]["url"], expect=_expect_html)
    form = urllib.parse.urlencode({"fulltext": "", "isHistorical": "true", "nlp-search-button": "Search net short positions"}).encode()
    page = fx.request("DE", DE_SEARCH, data=form, expect=_expect_html)
    m = re.search(rb'href="(https://www\.bundesanzeiger\.de/pub/en/nlp\?\d+--top~csv~form~panel-form-csv~resource~link)"', page)
    if not m:
        raise Blocked("DE：搜尋結果頁找不到 CSV 連結（網站改版？）")
    if b'checked="checked" name="isHistorical"' not in page:
        raise RuntimeError("DE：搜尋結果頁沒有勾到「含歷史資料」，不下載（避免只拿到現行部位）")
    body = fx.request("DE", m.group(1).decode(), expect=_expect_csv("Positionsinhaber"))
    _save(pathlib.Path(cache) / "de" / "netto-leerverkaufspositionen.csv", body)


_JP_XLS = re.compile(r'href="(/markets/public/short-selling/[^"]+-att/(\d{8})_Short_Positions\.xls)"')


def fetch_jp(fx, cache, pages=None, max_files=None, log=print):
    """先讀清單頁（本月＋過去 12 個月），再下載快取裡還沒有的每日 xls。回傳 (新下載檔數, 清單上的檔數)。"""
    cache = pathlib.Path(cache)
    links = {}
    for pth in (pages if pages is not None else JP_PAGES):
        html = fx.request("JP", JPX + pth, expect=_expect_html)
        _save(cache / "jp" / "pages" / pth.rsplit("/", 1)[1], html)
        for href, ymd in _JP_XLS.findall(html.decode("utf-8", "replace")):
            links.setdefault(ymd, href)
    new = 0
    for ymd in sorted(links, reverse=True):          # 新的先下載（請求數不夠時至少有最近的）
        p = cache / "jp" / "xls" / f"{ymd}_Short_Positions.xls"
        if p.exists():
            continue
        if max_files is not None and new >= max_files:
            break
        body = fx.request("JP", JPX + links[ymd], expect=_expect_xls)
        _save(p, body)
        new += 1
    return new, len(links)


def estimate(cache=CACHE):
    """回補要送幾次請求（事前估計；日本的檔數要看清單頁，先用約 250 個營業日估）。"""
    cache = pathlib.Path(cache)
    n = dict(UK=0 if (cache / "uk" / "short-positions-daily-update.xlsx").exists() else 1,
             DE=0 if (cache / "de" / "netto-leerverkaufspositionen.csv").exists() else 3,
             NL=0 if (cache / "nl" / "netto-shortposities-historie.csv").exists() else 2)
    have = len(list((cache / "jp" / "xls").glob("*.xls"))) if (cache / "jp" / "xls").exists() else 0
    n["JP"] = len(JP_PAGES) + max(0, 250 - have)
    return n


def backfill(log=print, fetcher=None, cache=CACHE):
    cache = pathlib.Path(cache)
    est = estimate(cache)
    log(f"[shorts] 回補：預計 {sum(est.values())} 次請求（{est}），每 {MIN_GAP} 秒最多 1 次，約 {sum(est.values()) * MIN_GAP / 60:.0f} 分鐘以上")
    fx = fetcher or Fetcher(cache=cache, log=log)
    st = _load_state(cache)
    errs = {}
    for code, fn in (("UK", fetch_uk), ("NL", fetch_nl), ("DE", fetch_de), ("JP", None)):
        if code == "UK" and (cache / "uk" / "short-positions-daily-update.xlsx").exists():
            continue
        try:
            if fn is None:
                new, total = fetch_jp(fx, cache, log=log)
                log(f"[shorts]   JP 清單 {total} 個檔、新下載 {new} 個")
            else:
                fn(fx, cache)
                log(f"[shorts]   {code} 完成")
            st[code] = dict(at=fx.wall().isoformat(timespec="seconds"), ok=True)
        except Exception as e:  # noqa: BLE001
            errs[code] = e
            st[code] = dict(at=fx.wall().isoformat(timespec="seconds"), ok=False, err=str(e))
            log(f"[shorts]   {code} 失敗：{e}")
            if isinstance(e, Blocked):
                log(f"[shorts]   {code} 被擋：停下這個來源，不繞過")
    _save_state(cache, st)
    log(f"[shorts] 回補送出 {fx.n} 次請求")
    return fx.n, errs


def update(log=print, fetcher=None, cache=CACHE, budget=UPDATE_MAX):
    """analyze 用：每次最多 budget 次請求。挑「超過 REFRESH_HOURS 沒更新」的來源，最久沒更新的先；放不下就留到下次。回傳錯誤（沒有就 None）。"""
    cache = pathlib.Path(cache)
    fx = fetcher or Fetcher(cache=cache, log=log, max_requests=budget)
    fx.max_requests = budget
    st = _load_state(cache)
    now = fx.wall()

    def age(code):
        try:
            return (now - dt.datetime.fromisoformat(st[code]["at"])).total_seconds() / 3600
        except (KeyError, ValueError, TypeError):
            return 1e9
    todo = sorted((c for c in ("NL", "DE", "JP") if age(c) >= REFRESH_HOURS), key=lambda c: -age(c))
    if not (cache / "uk" / "short-positions-daily-update.xlsx").exists() and age("UK") >= REFRESH_HOURS:
        todo.insert(0, "UK")
    err = None
    for code in todo:
        left = budget - fx.n
        need = 2 if code == "JP" else SRC[code]["cost"]        # 日本：清單頁 1＋至少 1 個新檔
        if left < need:
            continue
        try:
            if code == "JP":
                new, _ = fetch_jp(fx, cache, pages=JP_PAGES[:1], max_files=left - 1, log=log)
                log(f"[shorts] JP 新下載 {new} 個每日檔")
            else:
                {"UK": fetch_uk, "NL": fetch_nl, "DE": fetch_de}[code](fx, cache)
                log(f"[shorts] {code} 已更新")
            st[code] = dict(at=now.isoformat(timespec="seconds"), ok=True)
        except LimitReached:
            break
        except Exception as e:  # noqa: BLE001
            st[code] = dict(at=now.isoformat(timespec="seconds"), ok=False, err=str(e))
            log(f"[shorts] 警告：{code} 更新失敗（沿用快取）：{e}")
            err = err or e
    _save_state(cache, st)
    return err


# ───────────────────────── 讀檔（最小 xlsx／xls 讀取器，只用標準庫） ─────────────────────────
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def read_xlsx(data):
    """回傳 [(分頁名, [[儲存格...], ...])]。只處理本模組用到的：共用字串、inlineStr、數字。"""
    z = zipfile.ZipFile(io.BytesIO(data))
    ss = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(_NS + "si"):
            ss.append("".join(t.text or "" for t in si.iter(_NS + "t")))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    rmap = {r.get("Id"): r.get("Target") for r in rels}
    out = []
    for sh in wb.iter(_NS + "sheet"):
        rid = sh.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        tgt = rmap.get(rid, "")
        path = "xl/" + tgt.lstrip("/").removeprefix("xl/")
        rows = []
        for r in ET.fromstring(z.read(path)).iter(_NS + "row"):
            row = {}
            for c in r.findall(_NS + "c"):
                col = re.match(r"[A-Z]+", c.get("r")).group()
                ci = 0
                for ch in col:
                    ci = ci * 26 + ord(ch) - 64
                v, t = c.find(_NS + "v"), c.get("t")
                if t == "s" and v is not None:
                    val = ss[int(v.text)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter(_NS + "t"))
                elif t in ("str", "e"):
                    val = v.text if v is not None else None
                else:
                    val = float(v.text) if v is not None and v.text not in (None, "") else None
                row[ci - 1] = val
            rows.append([row.get(k) for k in range(max(row) + 1)] if row else [])
        out.append((sh.get("name"), rows))
    return out


def _cfb_stream(data, want=("Workbook", "Book")):
    """OLE2（Compound File）容器裡取出 Workbook 串流。"""
    if data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise ValueError("不是 xls（OLE2）檔")
    ss = 1 << struct.unpack_from("<H", data, 0x1E)[0]
    nfat, dir1 = struct.unpack_from("<II", data, 0x2C)
    dif1, ndif = struct.unpack_from("<II", data, 0x44)
    difat = list(struct.unpack_from("<109I", data, 0x4C))
    s = dif1
    for _ in range(ndif):
        vals = struct.unpack_from("<%dI" % (ss // 4), data, 512 + s * ss)
        difat += vals[:-1]
        s = vals[-1]
    fat = []
    for sec in difat[:nfat]:
        fat += struct.unpack_from("<%dI" % (ss // 4), data, 512 + sec * ss)

    def chain(start):
        out, s, seen = [], start, set()
        while s < 0xFFFFFFFA and s not in seen and s < len(fat):
            seen.add(s)
            out.append(data[512 + s * ss: 512 + (s + 1) * ss])
            s = fat[s]
        return b"".join(out)
    d = chain(dir1)
    for i in range(0, len(d), 128):
        e = d[i:i + 128]
        nl = struct.unpack_from("<H", e, 64)[0]
        if e[:max(0, nl - 2)].decode("utf-16-le", "replace") in want:
            start, size = struct.unpack_from("<II", e, 116)
            if size < 4096:
                raise ValueError("Workbook 串流在 mini stream（這個讀取器不支援；JPX 的檔都大於 4 KB）")
            return chain(start)[:size]
    raise ValueError("xls 裡沒有 Workbook 串流")


def _rk(v):
    if v & 2:
        x = v >> 2
        x = float(x - (1 << 30) if x & (1 << 29) else x)
    else:
        x = struct.unpack("<d", struct.pack("<Q", (v & 0xFFFFFFFC) << 32))[0]
    return x / 100 if v & 1 else x


def _xl_ustr(b, p, lenbytes):
    n = b[p] if lenbytes == 1 else struct.unpack_from("<H", b, p)[0]
    p += lenbytes
    fl = b[p]
    p += 1
    if fl & 1:
        return b[p:p + 2 * n].decode("utf-16-le", "replace")
    return b[p:p + n].decode("latin-1")


def _xl_sst(parts):
    out = []
    pi, p = 0, 8
    total = struct.unpack_from("<I", parts[0], 4)[0]

    def need():
        nonlocal pi, p
        while p >= len(parts[pi]) and pi + 1 < len(parts):
            pi += 1
            p = 0
    for _ in range(total):
        need()
        if p + 3 > len(parts[pi]):
            break
        b = parts[pi]
        n = struct.unpack_from("<H", b, p)[0]
        fl = b[p + 2]
        p += 3
        rich = ext = 0
        if fl & 8:
            rich = struct.unpack_from("<H", parts[pi], p)[0]
            p += 2
        if fl & 4:
            ext = struct.unpack_from("<I", parts[pi], p)[0]
            p += 4
        hi, chars, left, first = fl & 1, [], n, True
        while left > 0:
            need()
            b = parts[pi]
            if p == 0 and not first:              # 字串跨 CONTINUE：新段開頭多一個旗標位元組
                hi = b[0] & 1
                p = 1
            first = False
            w = 2 if hi else 1
            take = min(left, (len(b) - p) // w)
            seg = b[p:p + take * w]
            chars.append(seg.decode("utf-16-le", "replace") if hi else seg.decode("latin-1"))
            p += take * w
            left -= take
            if left > 0:
                pi += 1
                p = 0
        skip = 4 * rich + ext
        while skip > 0:
            need()
            t = min(skip, len(parts[pi]) - p)
            p += t
            skip -= t
            if t == 0:
                break
        out.append("".join(chars))
    return out


def read_xls(data):
    """BIFF8（Excel 97–2003）最小讀取器：回傳 [(分頁名, [[儲存格...], ...])]。支援 SST／LABELSST／LABEL／NUMBER／RK／MULRK／FORMULA 數值。"""
    wb = _cfb_stream(data)
    recs, p = [], 0
    while p + 4 <= len(wb):
        rid, ln = struct.unpack_from("<HH", wb, p)
        recs.append((rid, wb[p + 4:p + 4 + ln]))
        p += 4 + ln
    sst, names, subs, cur, i = [], [], [], None, 0
    while i < len(recs):
        rid, b = recs[i]
        if rid == 0x0085:
            names.append(_xl_ustr(b, 6, 1))
        elif rid == 0x00FC:
            parts, j = [b], i + 1
            while j < len(recs) and recs[j][0] == 0x003C:
                parts.append(recs[j][1])
                j += 1
            sst = _xl_sst(parts)
            i = j
            continue
        elif rid == 0x0809:
            cur = {}
            subs.append(cur)
        elif cur is not None and len(subs) > 1:
            if rid == 0x00FD:
                r, c, _, k = struct.unpack_from("<HHHI", b)
                cur[(r, c)] = sst[k] if k < len(sst) else None
            elif rid == 0x0203:
                r, c, _, v = struct.unpack_from("<HHHd", b)
                cur[(r, c)] = v
            elif rid == 0x027E:
                r, c, _, v = struct.unpack_from("<HHHI", b)
                cur[(r, c)] = _rk(v)
            elif rid == 0x00BD:
                r, c = struct.unpack_from("<HH", b)
                for k in range((len(b) - 6) // 6):
                    cur[(r, c + k)] = _rk(struct.unpack_from("<I", b, 4 + 6 * k + 2)[0])
            elif rid == 0x0204:
                r, c, _ = struct.unpack_from("<HHH", b)
                cur[(r, c)] = _xl_ustr(b, 6, 2)
            elif rid == 0x0006:
                r, c, _ = struct.unpack_from("<HHH", b)
                if b[12:14] != b"\xff\xff":
                    cur[(r, c)] = struct.unpack_from("<d", b, 6)[0]
        i += 1
    out = []
    for k, cells in enumerate(subs[1:]):         # 第一個子串流是活頁簿全域
        nm = names[k] if k < len(names) else str(k)
        if not cells:
            out.append((nm, []))
            continue
        nr, nc = max(r for r, _ in cells) + 1, max(c for _, c in cells) + 1
        out.append((nm, [[cells.get((r, c)) for c in range(nc)] for r in range(nr)]))
    return out


_XL_EPOCH = dt.date(1899, 12, 30)


def _xl_date(v):
    return (_XL_EPOCH + dt.timedelta(days=int(round(float(v))))).isoformat()


def _pct(s):
    if isinstance(s, (int, float)):
        return float(s)
    s = str(s or "").strip().replace("%", "")
    if "," in s and "." not in s:
        s = s.replace(",", ".")
    return float(s)


# 每列整理成 dict(src, holder, issuer, isin, pct, date, fund?, raw?)；pct＝% 發行股本
def parse_uk(data):
    sheets = read_xlsx(data)
    out = []
    for _, rows in sheets:
        if not rows or [str(x or "").strip() for x in rows[0][:5]] != ["Position Holder", "Name of Share Issuer", "ISIN", "Net Short Position (%)", "Position Date"]:
            raise ValueError(f"FCA 檔欄位變了：{rows[0][:5] if rows else '空'}")
        for r in rows[1:]:
            if len(r) < 5 or not r[0] or r[3] is None or r[4] is None:
                continue
            d = _xl_date(r[4]) if isinstance(r[4], float) else str(r[4])[:10]
            out.append(dict(src="UK", holder=_norm(r[0]), issuer=_norm(r[1]), isin=_norm(r[2]), pct=_pct(r[3]), date=d))
    return out


def _csv_text(data):
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def parse_de(data):
    rows = list(csv.reader(io.StringIO(_csv_text(data))))
    if not rows or rows[0][:5] != ["Positionsinhaber", "Emittent", "ISIN", "Position", "Datum"]:
        raise ValueError(f"Bundesanzeiger 檔欄位變了：{rows[0][:5] if rows else '空'}")
    out = []
    for r in rows[1:]:
        if len(r) < 5 or not r[0]:
            continue
        out.append(dict(src="DE", holder=_norm(r[0]), issuer=_norm(r[1]), isin=_norm(r[2]), pct=_pct(r[3]), date=r[4][:10]))
    return out


def parse_nl(datas):
    out, seen = [], set()
    for data in datas:
        rows = list(csv.reader(io.StringIO(_csv_text(data)), delimiter=";"))
        if not rows or rows[0][:5] != ["Positie houder", "Naam van de emittent", "ISIN", "Netto Shortpositie", "Positiedatum"]:
            raise ValueError(f"AFM 檔欄位變了：{rows[0][:5] if rows else '空'}")
        for r in rows[1:]:
            if len(r) < 5 or not r[0] or not re.match(r"\d{4}-\d{2}-\d{2}", r[4]):
                continue                         # 檔尾的 Disclaimer、更新日期列
            k = tuple(r[:5])
            if k in seen:                        # 現行檔與歷史檔重複的同一筆只算一次
                continue
            seen.add(k)
            out.append(dict(src="NL", holder=_norm(r[0]), issuer=_norm(r[1]), isin=_norm(r[2]), pct=_pct(r[3]), date=r[4][:10]))
    return out


JP_HEAD_EN = "Date of Calculation"


def parse_jp(data, fname=""):
    """一個每日檔：表頭第 2 列英文「Date of Calculation」之後每列一筆回報。欄位：計算日、代碼、日文名、英文名、空賣者、地址、
    委託人（投資一任契約の相手方）、委託人地址、基金名、比例（小數）、股數、單位數、前次計算日、前次比例、備註。"""
    sheets = read_xls(data)
    if not sheets:
        raise ValueError(f"{fname} 沒有分頁")
    rows = sheets[0][1]
    hi = next((i for i, r in enumerate(rows[:20]) if len(r) > 1 and str(r[1] or "").strip() == JP_HEAD_EN), None)
    if hi is None:
        raise ValueError(f"{fname} 找不到表頭（JPX 改格式？）")
    pub = None
    for r in rows[:hi]:
        if len(r) > 2 and "Date of Disclosure" in str(r[1] or "") and isinstance(r[2], float):
            pub = _xl_date(r[2])
    out = []
    for r in rows[hi + 1:]:
        r = list(r) + [None] * (16 - len(r))
        if not isinstance(r[1], float) or r[10] is None:
            continue
        code = str(int(r[2])) if isinstance(r[2], float) else _norm(r[2])
        out.append(dict(src="JP", holder=_norm(r[5]), client=_norm(r[7]), fund=_norm(r[9]), issuer=_norm(r[4] or r[3]), issuer_ja=_norm(r[3]),
                        isin="JP:" + code, pct=round(float(r[10]) * 100, 4), date=_xl_date(r[1]), pub=pub,
                        prev_date=_xl_date(r[13]) if isinstance(r[13], float) else None,
                        prev_pct=round(float(r[14]) * 100, 4) if isinstance(r[14], float) else None))
    return out


def load_all(cache=CACHE, log=print):
    """讀快取裡所有來源。回傳 (rows, info)；info[來源]＝dict(rows, files, first, last, err)。讀不到的來源只記錯。"""
    cache = pathlib.Path(cache)
    rows, info = [], {}
    def add(code, rs, files):
        rows.extend(rs)
        ds = sorted(r["date"] for r in rs)
        info[code] = dict(rows=len(rs), files=files, first=ds[0] if ds else None, last=ds[-1] if ds else None, err=None)
    for code, fn in (("UK", lambda: parse_uk((cache / "uk" / "short-positions-daily-update.xlsx").read_bytes())),
                     ("DE", lambda: parse_de((cache / "de" / "netto-leerverkaufspositionen.csv").read_bytes())),
                     ("NL", lambda: parse_nl([(cache / "nl" / n).read_bytes() for n in ("netto-shortposities-actueel.csv", "netto-shortposities-historie.csv")
                                              if (cache / "nl" / n).exists()]))):
        try:
            add(code, fn(), 1)
        except FileNotFoundError:
            info[code] = dict(rows=0, files=0, first=None, last=None, err="快取裡沒有（還沒回補）")
        except Exception as e:  # noqa: BLE001
            info[code] = dict(rows=0, files=0, first=None, last=None, err=f"讀檔失敗：{e}")
            log(f"[shorts] 警告：{code} 讀檔失敗：{e}")
    files = sorted((cache / "jp" / "xls").glob("*_Short_Positions.xls")) if (cache / "jp" / "xls").exists() else []
    jr, bad = [], []
    for p in files:
        try:
            jr.extend(parse_jp(p.read_bytes(), p.name))
        except Exception as e:  # noqa: BLE001
            bad.append(f"{p.name}: {e}")
    if files:
        add("JP", jr, len(files))
        info["JP"]["first_file"] = files[0].name[:8]
        info["JP"]["last_file"] = files[-1].name[:8]
        if bad:
            info["JP"]["err"] = f"{len(bad)} 個檔讀不到：{bad[0]}"
    else:
        info["JP"] = dict(rows=0, files=0, first=None, last=None, err="快取裡沒有（還沒回補）")
    return rows, info


# ───────────────────────── 整理 ─────────────────────────
def _d(iso):
    return dt.date.fromisoformat(iso)


def _month_end(m):
    y, mo = map(int, m.split("-"))
    return (dt.date(y + mo // 12, mo % 12 + 1, 1) - dt.timedelta(days=1)).isoformat()


def months_between(a, b):
    y, m = map(int, a.split("-"))
    out = []
    while f"{y:04d}-{m:02d}" <= b:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def tag_rows(rows):
    """每列加上 inst（機構 key 或 None）與 entity（對到的申報主體名稱）。日本：空賣者、委託人、基金名稱依序，任一精確對到就算。"""
    for r in rows:
        k = match(r["holder"], r["date"])
        ent = r["holder"]
        for col in ("client", "fund"):                # 日本：空賣者是券商時，看委託人、再看基金名稱
            if k is None and r.get(col):
                k = match(r[col], r["date"])
                ent = r[col] if k else ent
        r["inst"], r["entity"] = k, ent
    return rows


def episodes(rows, asof):
    """把同一（來源、申報主體、發行公司）的申報接成一段一段的空單：從 ≥0.5% 那筆開始，到第一筆 <0.5% 那天結束；
    歐英沒結束的＝現行（最後一筆超過 STALE_DAYS 天沒更新＝過期）；日本：相鄰兩筆隔超過 JP_WINDOW_DAYS 天就切段，
    最後一筆在 asof[JP] 往前 JP_WINDOW_DAYS 天內＝現行。asof：{來源: 該來源資料的最後一天}。"""
    by = collections.defaultdict(list)
    for r in rows:
        by[(r["src"], r["entity"], r["isin"])].append(r)
    eps = []
    for (src, ent, isin), rs in by.items():
        rs.sort(key=lambda r: (r["date"], r["pct"]))
        cur = None
        last_d = None
        for r in rs:
            if src == "JP":
                if cur is not None and (_d(r["date"]) - _d(last_d)).days > JP_WINDOW_DAYS:
                    cur["end"], cur["state"] = last_d, "gap"
                    eps.append(cur)
                    cur = None
                if r["pct"] >= THRESHOLD:
                    if cur is None:
                        cur = dict(src=src, entity=ent, inst=r["inst"], isin=isin, issuer=r["issuer"], start=r["date"], end=None,
                                   peak=r["pct"], peak_date=r["date"], last=r["pct"], last_date=r["date"], n=0)
                    cur["n"] += 1
                    if r["pct"] > cur["peak"]:
                        cur["peak"], cur["peak_date"] = r["pct"], r["date"]
                    cur["last"], cur["last_date"] = r["pct"], r["date"]
                last_d = r["date"]
                continue
            if r["pct"] >= THRESHOLD:
                if cur is None:
                    cur = dict(src=src, entity=ent, inst=r["inst"], isin=isin, issuer=r["issuer"], start=r["date"], end=None,
                               peak=r["pct"], peak_date=r["date"], last=r["pct"], last_date=r["date"], n=0)
                cur["n"] += 1
                if r["pct"] > cur["peak"]:
                    cur["peak"], cur["peak_date"] = r["pct"], r["date"]
                cur["last"], cur["last_date"] = r["pct"], r["date"]
            elif cur is not None:
                cur["end"], cur["state"], cur["below"] = r["date"], "below", r["pct"]
                eps.append(cur)
                cur = None
        if cur is not None:
            a = asof.get(src)
            if src == "JP":
                cur["state"] = "open" if a and (_d(a) - _d(cur["last_date"])).days <= JP_WINDOW_DAYS else "gap"
                if cur["state"] == "gap":
                    cur["end"] = cur["last_date"]
            elif a and (_d(a) - _d(cur["last_date"])).days > STALE_DAYS:
                cur["state"] = "stale"               # 先判過期：英國停在 2026-07-09 時早就一年沒更新的，也是過期不是 cutoff
            elif SRC[src]["end"] and a and a >= SRC[src]["end"]:
                cur["state"] = "cutoff"              # 英國：具名揭露在 2026-07-09 停止時還在 ≥0.5%
            else:
                cur["state"] = "open"
            eps.append(cur)
    for e in eps:
        a = asof.get(e["src"])
        endd = e["end"] or (SRC[e["src"]]["end"] if e["state"] == "cutoff" else e["last_date"] if e["state"] == "stale" else a)
        e["days"] = (_d(endd) - _d(e["start"])).days if endd else None
        e["industry"] = industry(e["issuer"])
        e["country"] = issuer_country(e["isin"]) if e["src"] != "JP" else "日本"
    return eps


def open_at(eps_by_src, day, src):
    """某一天、某來源「揭露中」的段（歐英：start ≤ day < end，且最後一筆在 day 往前 STALE_DAYS 內；日本：那一天往前 30 天內有回報）。"""
    out = []
    for e in eps_by_src.get(src, []):
        if e["start"] > day:
            continue
        if e["src"] == "JP":
            continue
        if e["end"] is not None and e["end"] <= day:
            continue
        # 最後一筆 ≥0.5% 的申報距 day 超過一年 → 過期不算
        if e["end"] is None and (_d(day) - _d(e["last_date"])).days > STALE_DAYS:
            continue
        out.append(e)
    return out


def monthly(rows_inst, eps_inst, src_cov, months, asof):
    """每個月底（當月未完就用該來源最後一天）每個來源揭露中的發行公司數與比例加總。來源沒有涵蓋那個月＝None（不是 0）。
    日本：那個月有公開回報的（機構、股票）組數，比例取該月最後一筆。"""
    by_src = collections.defaultdict(list)
    for e in eps_inst:
        by_src[e["src"]].append(e)
    jp_by_month = collections.defaultdict(dict)
    for r in rows_inst:
        if r["src"] == "JP" and r["pct"] >= THRESHOLD:
            m = r["date"][:7]
            k = (r["entity"], r["isin"])
            if k not in jp_by_month[m] or r["date"] >= jp_by_month[m][k][0]:
                jp_by_month[m][k] = (r["date"], r["pct"])
    res = {c: dict(n=[], pct=[]) for c in src_cov}
    for m in months:
        for c, (a, b) in src_cov.items():
            me = _month_end(m)
            day = min(me, asof[c]) if asof.get(c) else me
            if a is None or b is None or me < a or m > b[:7] or (c != "JP" and SRC[c]["end"] and me > SRC[c]["end"]):
                res[c]["n"].append(None)
                res[c]["pct"].append(None)
                continue
            if c == "JP":
                got = jp_by_month.get(m, {})
                res[c]["n"].append(len({isin for (_, isin) in got}))
                res[c]["pct"].append(round(sum(p for _, p in got.values()), 2))
                continue
            op = open_at(by_src, day, c)
            res[c]["n"].append(len({e["isin"] for e in op}))
            res[c]["pct"].append(round(sum(_pct_at(e, rows_inst, day) for e in op), 2))
    return res


def _pct_at(e, rows_inst, day):
    """段 e 在 day 那天最新一筆申報的比例（用預先建好的索引）。"""
    seq = e.get("_seq")
    if seq is None:
        return e["last"]
    lo, hi = 0, len(seq) - 1
    best = seq[0][1]
    while lo <= hi:
        mid = (lo + hi) // 2
        if seq[mid][0] <= day:
            best = seq[mid][1]
            lo = mid + 1
        else:
            hi = mid - 1
    return best


def _attach_seq(eps, rows):
    idx = collections.defaultdict(list)
    for r in rows:
        idx[(r["src"], r["entity"], r["isin"])].append((r["date"], r["pct"]))
    for k in idx:
        idx[k].sort()
    for e in eps:
        seq = idx.get((e["src"], e["entity"], e["isin"]), [])
        e["_seq"] = [(d, p) for d, p in seq if d >= e["start"] and (e["end"] is None or d < e["end"])]


def _ep_out(e):
    return dict(src=e["src"], entity=e["entity"], issuer=e["issuer"], isin=e["isin"], start=e["start"], end=e["end"], state=e["state"],
                peak=e["peak"], peak_date=e["peak_date"], last=e["last"], last_date=e["last_date"], days=e["days"], n=e["n"],
                industry=e["industry"], country=e["country"])


# 有名的案例（描述＋出處；用資料核對當時揭露的檔數）。查不到出處的不寫。
CASES = [
    dict(inst="bridgewater", title="2018 年 2 月：Bridgewater 對歐洲大型股的空單（報導約 220 億美元）",
         window=("2018-01-15", "2018-03-31"), check_day="2018-02-15",
         claim="報導：Bridgewater 在歐洲多國揭露大量空單，合計約 220 億美元，德國超過 73 億美元、法國超過 45 億美元，集中在 Euro Stoxx 50 成分股。",
         urls=[("CNBC（轉載 Reuters），2018-02-15", "https://www.cnbc.com/2018/02/15/hedge-fund-bridgewater-makes-22-bln-bet-against-european-firms.html"),
               ("Bloomberg，2018-02-15", "https://www.bloomberg.com/news/articles/2018-02-15/dalio-causes-stir-with-18-billion-surge-in-european-short-bets")],
         source_quality="新聞報導（二手；金額是報社用股價換算的估計）"),
    dict(inst="bridgewater", title="2020 年 3 月：疫情崩盤時 Bridgewater 的歐洲空單（報導約 140 億美元）",
         window=("2020-02-15", "2020-04-30"), check_day="2020-03-13",
         claim="報導：2020-03-09 到 03-12 的揭露顯示 Bridgewater 對德國到義大利等多國公司下空單，合計約 140 億美元；03-18 起報導開始回補。",
         urls=[("BNN Bloomberg，2020-03-16", "https://www.bnnbloomberg.ca/bridgewater-makes-14-billion-short-against-european-stocks-1.1407161"),
               ("GlobalCapital（回補），2020-03", "https://www.globalcapital.com/article/28msrwf3i64sdcd3s6jk3/people-and-markets/regulation/bridgewater-unwinds-european-shorts-other-speculators-attack-bans")],
         source_quality="新聞報導（二手）"),
]


def check_case(c, eps_inst, rows_inst):
    """當時揭露的檔數（用這裡有的德、荷、英資料；報導裡的法、義、西我們沒有）。"""
    by_src = collections.defaultdict(list)
    for e in eps_inst:
        by_src[e["src"]].append(e)
    day = c["check_day"]
    per = {}
    for s in ("UK", "DE", "NL"):
        op = open_at(by_src, day, s)
        per[s] = len({e["isin"] for e in op})
    a, b = c["window"]
    new = [r for r in rows_inst if a <= r["date"] <= b and r["pct"] >= THRESHOLD]
    first = min((r["date"] for r in new), default=None)
    top = sorted({(r["issuer"], r["src"]): r for r in new}.values(), key=lambda r: -r["pct"])[:5]
    return dict(day=day, open=per, rows_in_window=len(new), first_in_window=first,
                top=[dict(issuer=r["issuer"], src=r["src"], pct=r["pct"], date=r["date"]) for r in top],
                note="這裡只有德國、荷蘭、英國（與日本最近一年）；報導中的法國、義大利、西班牙我們沒有抓，所以檔數只會比報導少。")


LIMITS = [
    "只有跨過 0.5%（之後每 0.1% 變動）才申報；跌破 0.5% 就從公開資料消失——「消失」不代表回補完，只代表低於 0.5%。",
    "只有歐洲（德國、荷蘭）、英國、日本的股票；看不到美股空單（美國沒有個別機構空單的公開資料），也看不到單純的債券、外匯、商品空單。",
    "口徑：歐盟與英國的「淨空部位」含衍生品（CFD、交換、選擇權 delta、指數按權重攤入），期貨與交換已經算進每家公司的淨額，但分不出來；"
    "日本只算空賣現股的餘額，不含衍生品。",
    "英國 2026-07-13 起改新制只公布匿名合計，具名資料停在 2026-07-09；日本公開網站只留最近約 12 個月，而且只在有空賣那天回報、跌破 0.5% 不公開，"
    f"所以日本只算「這個月有沒有回報」，現行＝最近 {JP_WINDOW_DAYS} 天內有回報；日本多數空單以券商名義回報（Barclays、Morgan Stanley MUFG、Goldman Sachs…），"
    "委託人與基金名稱常空白，機構自己的名字出現得很少，日本的數字只能算下限。",
    "法國、義大利、西班牙沒有抓（原因見下方來源表）；同一集團不同子公司各自申報，檔數以發行公司去重，合計比例是各筆直接相加（只是量的粗指標）。",
]


def build_site(rows, info, today=None):
    today = today or dt.datetime.now(TPE).date().isoformat()
    tag_rows(rows)
    asof = {c: info.get(c, {}).get("last") for c in SRC}
    cov = {}
    for c in SRC:
        i = info.get(c) or {}
        if not i.get("rows"):
            continue
        start = SRC[c]["start"] or i["first"]
        if c == "JP":                                # 日本：從第一個每日檔的日期起算（檔裡少數訂正列的計算日更早，不算涵蓋）
            ff = i.get("first_file")
            start = f"{ff[:4]}-{ff[4:6]}-{ff[6:]}" if ff else i["first"]
        cov[c] = (start, asof[c])
    last_m = max((v[1][:7] for v in cov.values() if v[1]), default=today[:7])
    months = months_between(FIRST_MONTH, last_m)
    mine = [r for r in rows if r["inst"]]
    eps = episodes(mine, asof)
    _attach_seq(eps, mine)
    inst_out = {}
    for I in INSTITUTIONS:
        k = I["key"]
        ri = [r for r in mine if r["inst"] == k]
        ei = [e for e in eps if e["inst"] == k]
        names = collections.Counter((r["src"], r["entity"]) for r in ri)
        mon = monthly(ri, ei, cov, months, asof)
        cur = sorted([e for e in ei if e["state"] == "open"], key=lambda e: (-e["last"], e["issuer"]))
        stale = [e for e in ei if e["state"] == "stale"]
        cutoff = [e for e in ei if e["state"] == "cutoff"]
        def dist(es, key):
            c = collections.Counter(e[key] for e in es)
            return [dict(k=a, n=b) for a, b in c.most_common()]
        hist = [e for e in ei]
        peak = sorted(hist, key=lambda e: (-e["peak"], e["start"]))[:10]
        longest = sorted([e for e in hist if e["days"] is not None], key=lambda e: (-e["days"], e["start"]))[:10]
        tot_n = [sum(v for v in (mon[c]["n"][j] for c in mon) if v is not None) if any(mon[c]["n"][j] is not None for c in mon) else None
                 for j in range(len(months))]
        mx = max(((v, months[j]) for j, v in enumerate(tot_n) if v is not None), default=(0, None))
        inst_out[k] = dict(
            key=k, label=I["label"], note=I.get("note"),
            names=[dict(src=s, name=n, rows=c) for (s, n), c in sorted(names.items(), key=lambda x: (x[0][0], -x[1]))],
            rows=len(ri), episodes=len(ei),
            monthly={c: mon[c] for c in mon}, total_n=tot_n, max_month=dict(n=mx[0], month=mx[1]),
            current=[_ep_out(e) for e in cur], current_by_src=dict(collections.Counter(e["src"] for e in cur)),
            current_issuers=len({e["isin"] for e in cur}),
            stale=len(stale), cutoff=[_ep_out(e) for e in sorted(cutoff, key=lambda e: -e["last"])],
            now_country=dist(cur, "country"), now_industry=dist(cur, "industry"),
            hist_country=dist(hist, "country"), hist_industry=dist(hist, "industry"), hist_src=dist(hist, "src"),
            top_peak=[_ep_out(e) for e in peak], top_long=[_ep_out(e) for e in longest],
            cases=[dict({kk: vv for kk, vv in c.items() if kk not in ("inst",)}, urls=[dict(label=a, url=b) for a, b in c["urls"]],
                        check=check_case(c, ei, ri)) for c in CASES if c["inst"] == k],
        )
    # 名單外但空單最多的前 10 個主體（只給 --md，不上網頁主體）
    others = collections.Counter()
    for r in rows:
        if not r["inst"] and r["pct"] >= THRESHOLD:
            others[r["entity"] if r["src"] != "JP" else r["holder"]] += 1
    ind_cov = collections.Counter(e["industry"] == "未分類" for e in eps)
    src_out = []
    for s in SOURCES:
        i = info.get(s["code"], {})
        src_out.append(dict(code=s["code"], name=s["name"], reg=s["reg"], url=s["url"], page=s["page"], scope=s["scope"],
                            end=s["end"], rows=i.get("rows", 0), files=i.get("files", 0), first=i.get("first"), last=i.get("last"),
                            err=i.get("err"), source_quality="主管機關官方原始檔"))
    return dict(
        version=1, built=today, threshold=THRESHOLD, months=months, limits=LIMITS,
        rules=dict(stale_days=STALE_DAYS, jp_window_days=JP_WINDOW_DAYS,
                   match="申報主體名稱精確比對（去掉多餘空白後完全相同；不忽略大小寫、不做模糊比對），對照表寫死在 gfd/shorts.py",
                   count="檔數＝那一天揭露中（最新一筆 ≥0.5%）的發行公司數，同集團多個子公司同一檔只算一次；合計比例＝各筆揭露比例直接相加",
                   stale=f"最新一筆 ≥0.5% 之後超過 {STALE_DAYS} 天沒有任何更新的，視為過期（多半是下市或主管機關沒清），不算現行",
                   jp=f"日本：每月＝這個月有公開回報的股票數；現行＝最近 {JP_WINDOW_DAYS} 天內有回報",
                   industry="產業＝發行公司英文名稱的關鍵字粗分（寫死在程式）；對不到的歸「未分類」",
                   industry_unclassified=round(ind_cov[True] / max(1, sum(ind_cov.values())), 3)),
        sources=src_out, skipped=SKIPPED, institutions=[inst_out[k] for k in INST_KEYS],
        others_top=[dict(name=n, rows=c) for n, c in others.most_common(10)],
    )


def build(log=print, out_dir=None, cache=CACHE, fetcher=None, offline=None):
    """analyze 用：先 update（≤5 次請求，失敗只回傳錯誤），再讀快取整理成 data/shorts/site.json。回傳 update 的錯誤（沒有就 None）。
    快取裡一個來源都沒有＝還沒回補：不寫檔、不連網（回補要手動）。"""
    cache = pathlib.Path(cache)
    out_dir = pathlib.Path(out_dir or OUT_DIR)
    if offline is None:
        offline = bool(os.environ.get(OFFLINE_ENV) or os.environ.get(SEAL_ENV))
    if not any((cache / d).exists() for d in ("uk", "de", "nl", "jp")):
        log("[shorts] 快取是空的（還沒回補：python3 -m gfd.shorts --backfill），這次略過")
        return None
    err = None
    if not offline:
        try:
            err = update(log=log, fetcher=fetcher, cache=cache)
        except Exception as e:  # noqa: BLE001
            err = e
    rows, info = load_all(cache, log=log)
    site = build_site(rows, info)
    st = _load_state(cache)
    site["fetch"] = {c: st.get(c) for c in SRC}
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir / "site.json.tmp"
    tmp.write_text(json.dumps(site, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(out_dir / "site.json")
    n_cur = sum(len(i["current"]) for i in site["institutions"])
    log(f"[shorts] {sum(s['rows'] for s in site['sources'])} 筆申報、10 家共 {sum(i['rows'] for i in site['institutions'])} 筆、現行 {n_cur} 檔 → {out_dir / 'site.json'}")
    return err


# ───────────────────────── 給團隊的 Markdown ─────────────────────────
def _fmt_ep(e):
    end = e["end"] or {"open": "現行", "cutoff": "英國停止具名時仍 ≥0.5%", "stale": "過期（一年沒更新）", "gap": "日本：之後沒回報"}.get(e["state"], "")
    return f"{e['issuer']}（{e['src']}，{e['entity']}）{e['start']}～{end}，最高 {e['peak']:.2f}%（{e['peak_date']}），{e['days'] if e['days'] is not None else '?'} 天"


def to_md(site):
    L = [f"# 機構具名空單（歐洲／英國／日本公開揭露）— {site['built']}", "", "## 常駐限制", ""]
    L += [f"- {x}" for x in site["limits"]]
    L += ["", "## 來源", "", "| 國 | 主管機關 | 筆數 | 檔數 | 期間 | 口徑 | 狀態 |", "|---|---|---|---|---|---|---|"]
    for s in site["sources"]:
        L.append(f"| {s['name']} | {s['reg']} | {s['rows']:,} | {s['files']} | {s['first']}～{s['last']} | {s['scope']} | {s['err'] or '正常'} |")
    L += ["", "沒有做的國家：", ""] + [f"- {x['country']}（{x['reg']}）：{x['reason']}" for x in site["skipped"]]
    r = site["rules"]
    L += ["", "## 規則", ""] + [f"- {r[k]}" for k in ("match", "count", "stale", "jp", "industry")]
    L.append(f"- 產業未分類比例（全部 10 家的空單段）：{r['industry_unclassified'] * 100:.0f}%")
    L += ["", "這份是描述性整理，沒有做任何「能不能預測」的檢定。", ""]
    months = site["months"]
    for I in site["institutions"]:
        L += [f"## {I['label']}", ""]
        if I.get("note"):
            L += [f"- 名稱對照說明：{I['note']}"]
        if not I["rows"]:
            L += ["- 四國揭露檔裡都沒有這家的具名空單（≥0.5%）。", ""]
            continue
        L.append(f"- 對到的申報主體與筆數：" + "；".join(f"{n['src']}「{n['name']}」{n['rows']}" for n in I["names"]))
        L.append(f"- 申報 {I['rows']:,} 筆、空單段 {I['episodes']} 段；國別（申報國）：" + "、".join(f"{x['k']} {x['n']}" for x in I["hist_src"]))
        mm = I["max_month"]
        L.append(f"- 月底揭露中檔數最多：{mm['month']}（{mm['n']} 檔，英德荷＋日本當月）")
        last = I["total_n"][-1] if I["total_n"] else None
        L.append(f"- 最新月份（{months[-1]}）揭露中：{last} 檔；現行清單 {I['current_issuers']} 家公司、{len(I['current'])} 筆（" +
                 "、".join(f"{a} {b}" for a, b in I["current_by_src"].items()) + f"）；過期不算 {I['stale']} 段；英國停止具名時仍 ≥0.5% 的 {len(I['cutoff'])} 檔")
        L.append("- 歷年產業分布（段數）：" + "、".join(f"{x['k']} {x['n']}" for x in I["hist_industry"][:8]))
        L.append("- 歷年發行公司國別（段數）：" + "、".join(f"{x['k']} {x['n']}" for x in I["hist_country"][:8]))
        L += ["", "比例最高的 5 段：", ""] + [f"1. {_fmt_ep(e)}" for e in I["top_peak"][:5]]
        L += ["", "持續最久的 5 段：", ""] + [f"1. {_fmt_ep(e)}" for e in I["top_long"][:5]]
        if I["current"]:
            L += ["", f"現行前 10（共 {len(I['current'])}）：", ""] + [f"- {e['issuer']}（{e['src']}）{e['last']:.2f}%，最新 {e['last_date']}，自 {e['start']}" for e in I["current"][:10]]
        for c in I["cases"]:
            ck = c["check"]
            L += ["", f"### 案例：{c['title']}", "", f"- {c['claim']}（{c['source_quality']}）"]
            L += [f"- 出處：[{u['label']}]({u['url']})" for u in c["urls"]]
            L.append(f"- 資料核對：{ck['day']} 揭露中檔數 英國 {ck['open']['UK']}、德國 {ck['open']['DE']}、荷蘭 {ck['open']['NL']}；"
                     f"{c['window'][0]}～{c['window'][1]} 共 {ck['rows_in_window']} 筆 ≥0.5% 申報，最早 {ck['first_in_window']}")
            L.append("- 當時比例最高：" + "；".join(f"{t['issuer']}（{t['src']}）{t['pct']:.2f}% {t['date']}" for t in ck["top"]))
            L.append(f"- {ck['note']}")
        L.append("")
    L += ["## 名單外但具名空單最多的前 10 個主體（≥0.5% 的申報筆數，供參考，不上網頁）", ""]
    L += [f"{k + 1}. {o['name']}：{o['rows']:,} 筆" for k, o in enumerate(site["others_top"])]
    return "\n".join(L) + "\n"


# ───────────────────────── 抽查 ─────────────────────────
def check(src, day, key, cache=CACHE):
    rows, info = load_all(cache, log=lambda *a: None)
    tag_rows(rows)
    asof = {c: info.get(c, {}).get("last") for c in SRC}
    mine = [r for r in rows if r["inst"] == key and r["src"] == src]
    on = [r for r in mine if r["date"] == day]
    print(f"== {src} {day} {key}：原始檔當天 {len(on)} 筆")
    for r in sorted(on, key=lambda r: -r["pct"])[:30]:
        print(f"  {r['entity']} | {r['issuer']} | {r['isin']} | {r['pct']:.2f}% | {r['date']}")
    eps = episodes(mine, asof)
    by = collections.defaultdict(list)
    for e in eps:
        by[e["src"]].append(e)
    if src == "JP":
        print("  （日本不判斷揭露中，只看當月回報）")
        return 0
    op = open_at(by, day, src)
    print(f"  整理後 {day} 揭露中：{len({e['isin'] for e in op})} 檔（{len(op)} 段）")
    for e in sorted(op, key=lambda e: e["issuer"])[:40]:
        print(f"    {e['issuer']} {e['isin']} 自 {e['start']}（{e['entity']}）")
    return 0


# ───────────────────────── 自我測試（封閉：假檔、假伺服器） ─────────────────────────
def _fake_xlsx(rows, sheet="Historic Disclosures"):
    ss, idx = [], {}

    def si(s):
        if s not in idx:
            idx[s] = len(ss)
            ss.append(s)
        return idx[s]
    xr = []
    for i, r in enumerate(rows, 1):
        cells = []
        for j, v in enumerate(r):
            ref = chr(65 + j) + str(i)
            if isinstance(v, (int, float)):
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="s"><v>{si(str(v))}</v></c>')
        xr.append(f'<row r="{i}">{"".join(cells)}</row>')
    from xml.sax.saxutils import escape
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   f'<sheet name="{sheet}" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="ws" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   + "".join(f"<si><t>{escape(s)}</t></si>" for s in ss) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                   + "".join(xr) + "</sheetData></worksheet>")
    return b.getvalue()


def _fake_xls(rows):
    """最小 BIFF8：一個分頁，字串用 SST（刻意切成兩段 CONTINUE 測跨段），數字用 NUMBER；包在 512 位元組磁區的 OLE2 容器裡。"""
    strs, idx = [], {}
    for r in rows:
        for v in r:
            if isinstance(v, str) and v not in idx:
                idx[v] = len(strs)
                strs.append(v)
    def rec(rid, b):
        return struct.pack("<HH", rid, len(b)) + b
    sst = struct.pack("<II", len(strs), len(strs))
    for s in strs:
        sst += struct.pack("<HB", len(s), 1) + s.encode("utf-16-le")
    cut = 8 + 3 + 4                               # 在第一個字串中間切一刀（第二段開頭補旗標位元組）
    first, rest = sst[:cut], sst[cut:]
    glob = rec(0x0809, struct.pack("<HHHHII", 0x600, 5, 0, 0, 0, 0))
    bsheet_pos = len(glob)
    glob += rec(0x0085, struct.pack("<IBB", 0, 0, 0) + struct.pack("<BB", 2, 0) + b"S1")
    glob += rec(0x00FC, first) + rec(0x003C, b"\x01" + rest) + rec(0x000A, b"")
    sheet = rec(0x0809, struct.pack("<HHHHII", 0x600, 0x10, 0, 0, 0, 0))
    for i, r in enumerate(rows):
        for j, v in enumerate(r):
            if v is None:
                continue
            if isinstance(v, str):
                sheet += rec(0x00FD, struct.pack("<HHHI", i, j, 0, idx[v]))
            else:
                sheet += rec(0x0203, struct.pack("<HHHd", i, j, 0, float(v)))
    sheet += rec(0x000A, b"")
    wb = glob + sheet
    wb += b"\x00" * (-len(wb) % 512)
    if len(wb) < 4096:
        wb += b"\x00" * (4096 - len(wb))
    nws = len(wb) // 512
    # 磁區：0..nws-1＝Workbook、nws＝目錄、nws+1＝FAT
    fat = list(range(1, nws)) + [0xFFFFFFFE, 0xFFFFFFFE, 0xFFFFFFFD]
    fat += [0xFFFFFFFF] * (128 - len(fat))
    def dirent(name, typ, start, size, child=0xFFFFFFFF):
        nm = name.encode("utf-16-le") + b"\x00\x00"
        e = nm.ljust(64, b"\x00") + struct.pack("<HBB", len(nm), typ, 1) + struct.pack("<III", 0xFFFFFFFF, 0xFFFFFFFF, child)
        e = e.ljust(116, b"\x00") + struct.pack("<II", start, size) + b"\x00" * 4
        return e
    d = dirent("Root Entry", 5, 0xFFFFFFFE, 0, child=1) + dirent("Workbook", 2, 0, len(wb)) + b"\x00" * 256
    hdr = bytearray(512)
    hdr[0:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    struct.pack_into("<HHHH", hdr, 0x18, 0x3E, 3, 0xFFFE, 9)
    struct.pack_into("<H", hdr, 0x20, 6)
    struct.pack_into("<IIII", hdr, 0x2C, 1, nws, 0, 4096)
    struct.pack_into("<IIII", hdr, 0x3C, 0xFFFFFFFE, 0, 0xFFFFFFFE, 0)
    difat = [nws + 1] + [0xFFFFFFFF] * 108
    struct.pack_into("<109I", hdr, 0x4C, *difat)
    return bytes(hdr) + wb + d + struct.pack("<128I", *fat)


def _xls_serial(iso):
    return float((_d(iso) - _XL_EPOCH).days)


def selftest():
    ok = []
    fails = []

    def t(cond, msg):
        (ok if cond else fails).append(msg)
    # 1. 名稱對照：精確、大小寫敏感、since
    t(match("Bridgewater Associates, LP") == "bridgewater", "名稱：Bridgewater 精確對到")
    t(match("  Bridgewater   Associates, LP ") == "bridgewater", "名稱：多餘空白不影響")
    t(match("bridgewater associates, lp") is None, "名稱：大小寫不同不算（不模糊）")
    t(match("Bridgewater Associates") is None, "名稱：少了 LP 不算（不模糊）")
    t(match("Marshall Wace LLP") is None, "名稱：Marshall Wace 不在名單")
    t(match("Citadel Securities (Europe) Limited") is None, "名稱：Citadel Securities（造市商）不算 Citadel")
    t(match("Numeric Investors LLC", "2014-06-30") is None and match("Numeric Investors LLC", "2015-01-05") == "man", "名稱：Numeric 2014-10 以後才算 Man")
    t(len(NAME_MAP) == sum(len(i["names"]) for i in INSTITUTIONS), "名稱：對照表沒有一個名稱對到兩家")
    # 2. 各國格式
    uk = _fake_xlsx([["Position Holder", "Name of Share Issuer", "ISIN", "Net Short Position (%)", "Position Date"],
                     ["Bridgewater Associates LP", "ALPHA BANK PLC", "GB0000000001", 0.62, _xls_serial("2020-03-09")],
                     ["Bridgewater Associates LP", "ALPHA BANK PLC", "GB0000000001", 0.71, _xls_serial("2020-03-12")],
                     ["Bridgewater Associates LP", "ALPHA BANK PLC", "GB0000000001", 0.42, _xls_serial("2020-03-20")],
                     ["Marshall Wace LLP", "BETA PHARMA PLC", "GB0000000002", 1.5, _xls_serial("2020-03-10")],
                     ["Citadel Europe LLP", "GAMMA OIL PLC", "GB0000000003", 0.55, _xls_serial("2018-01-02")],
                     ["Citadel Europe LLP", "DELTA RETAIL PLC", "GB0000000004", 0.61, _xls_serial("2026-06-30")]])
    ru = parse_uk(uk)
    t(len(ru) == 6 and ru[0]["date"] == "2020-03-09" and abs(ru[1]["pct"] - 0.71) < 1e-9, "英國 xlsx：日期序號與比例")
    de = ('﻿"Positionsinhaber","Emittent","ISIN","Position","Datum"\n'
          '"Bridgewater Associates, LP","Siemens Aktiengesellschaft","DE0007236101","0,55","2020-03-11"\n'
          '"Bridgewater Associates, LP","Siemens Aktiengesellschaft","DE0007236101","0,48","2020-03-19"\n'
          '"Citadel Advisors LLC","SAP SE","DE0007164600","0,70","2026-11-02"\n').encode("utf-8")
    rd = parse_de(de)
    t(len(rd) == 3 and abs(rd[0]["pct"] - 0.55) < 1e-9 and rd[0]["isin"] == "DE0007236101", "德國 CSV：逗號小數")
    nl_cur = ('"Positie houder";"Naam van de emittent";"ISIN";"Netto Shortpositie";"Positiedatum"\n'
              '"Citadel Advisors LLC";"TomTom N.V.";"NL0013332471";"0.58";"2026-11-19 00:00:00"\n\n"Disclaimer CSV"\n').encode("cp1252")
    nl_hist = ('"Positie houder";"Naam van de emittent";"ISIN";"Netto Shortpositie";"Positiedatum"\n'
               '"Citadel Advisors LLC";"TomTom N.V.";"NL0013332471";"0.58";"2026-11-19 00:00:00"\n'
               '"Citadel Advisors LLC";"Koninklijke Café N.V.";"NL0000000009";"0.66";"2025-01-10 00:00:00"\n').encode("cp1252")
    rn = parse_nl([nl_cur, nl_hist])
    t(len(rn) == 2 and any("Café" in r["issuer"] for r in rn), "荷蘭 CSV：cp1252、現行與歷史重複只算一次、檔尾略過")
    head = [[None, "空売り残高に関する情報"], [None, "公表年月日\nDate of Disclosure", _xls_serial("2026-11-20")], [],
            [None, "計算年月日"], [None, JP_HEAD_EN, "Code of Stock"]]
    body = [[None, _xls_serial("2026-11-18"), 1407.0, "ウエスト", "West Holdings Corporation", "Barclays Capital Securities Ltd", "London",
             "Citadel Advisors LLC", "", "Fund A", 0.0067, 312556.0, 3125.0, _xls_serial("2026-11-16"), 0.0076, None],
            [None, _xls_serial("2026-11-18"), 7203.0, "トヨタ", "Toyota Motor Corporation", "Man Solutions Limited", "London",
             "", "", "", 0.0052, 1.0, 1.0, None, None, None]]
    xls = _fake_xls(head + body)
    rj = parse_jp(xls, "fake.xls")
    t(len(rj) == 2 and rj[0]["isin"] == "JP:1407" and abs(rj[0]["pct"] - 0.67) < 1e-9 and rj[0]["pub"] == "2026-11-20", "日本 xls：BIFF8、SST 跨 CONTINUE、比例換成 %")
    t(rj[0]["client"] == "Citadel Advisors LLC", "日本 xls：委託人欄")
    tag_rows(rj)
    t(rj[0]["inst"] == "citadel" and rj[1]["inst"] == "man", "日本：空賣者或委託人任一精確對到就算")
    # 3. 0.5% 門檻消失、現行、過期、英國截止
    rows = ru + rd + rn + rj
    tag_rows(rows)
    asof = dict(UK="2026-07-09", DE="2026-11-20", NL="2026-11-19", JP="2026-11-18")
    eps = episodes([r for r in rows if r["inst"]], asof)
    bw_uk = [e for e in eps if e["inst"] == "bridgewater" and e["src"] == "UK"]
    t(len(bw_uk) == 1 and bw_uk[0]["end"] == "2020-03-20" and bw_uk[0]["state"] == "below" and bw_uk[0]["peak"] == 0.71, "門檻：跌破 0.5% 那天結束一段")
    by = collections.defaultdict(list)
    for e in eps:
        by[e["src"]].append(e)
    t(len(open_at(by, "2020-03-15", "UK")) >= 1 and not [e for e in open_at(by, "2020-03-25", "UK") if e["inst"] == "bridgewater"], "門檻：跌破後就不算揭露中")
    cit_uk = [e for e in eps if e["inst"] == "citadel" and e["src"] == "UK"]
    st_uk = {e["issuer"]: e["state"] for e in cit_uk}
    t(st_uk.get("DELTA RETAIL PLC") == "cutoff", "英國：停止具名時還 ≥0.5% 標成 cutoff（不算現行）")
    t(st_uk.get("GAMMA OIL PLC") == "stale", "英國：停止前就一年以上沒更新的是過期，不是 cutoff")
    t(not [e for e in open_at(by, "2019-06-01", "UK") if e["inst"] == "citadel"], f"過期：一年以上沒更新的不算揭露中（STALE_DAYS={STALE_DAYS}）")
    cnl = [e for e in eps if e["inst"] == "citadel" and e["src"] == "NL"]
    t(sorted(e["state"] for e in cnl) == ["open", "stale"], "荷蘭：2025-01 那筆過期、2026-11 那筆現行")
    t(all(e["state"] == "open" for e in eps if e["src"] == "JP"), "日本：30 天內有回報＝現行")
    t(not [r for r in rows if r["inst"] == "bridgewater" and "Marshall" in r["holder"]], "名單外不收")
    # 4. 整理成網站資料：月份、None 不是 0
    info = {}
    for c in ("UK", "DE", "NL", "JP"):
        rs = [r for r in rows if r["src"] == c]
        ds = sorted(r["date"] for r in rs)
        info[c] = dict(rows=len(rs), files=1, first=ds[0], last=ds[-1], err=None)
    site = build_site([dict(r) for r in ru + rd + rn + rj], info, today="2026-11-23")
    bw = next(i for i in site["institutions"] if i["key"] == "bridgewater")
    mi = site["months"].index("2020-02")
    t(bw["monthly"]["UK"]["n"][mi] == 0 and bw["monthly"]["UK"]["n"][mi + 1] == 0, "月底：2020-03 月底已跌破 → 0 檔")
    t(bw["monthly"]["UK"]["n"][site["months"].index("2026-08")] is None, "月底：英國 2026-07-09 之後是「沒有資料」不是 0")
    t(bw["monthly"]["JP"]["n"][site["months"].index("2020-03")] is None, "月底：日本沒有涵蓋的月份是 None")
    cit = next(i for i in site["institutions"] if i["key"] == "citadel")
    t(cit["monthly"]["NL"]["n"][site["months"].index("2025-01")] == 1 and cit["monthly"]["NL"]["pct"][site["months"].index("2025-01")] == 0.66, "月底：揭露中的算 1 檔、比例 0.66")
    t(any(e["isin"] == "JP:1407" for e in cit["current"]) and any(e["src"] == "NL" for e in cit["current"]), "現行清單：日本＋荷蘭")
    t(bw["cases"] and bw["cases"][0]["check"]["open"]["DE"] in (0, 1), "案例核對有算")
    md = to_md(site)
    t("常駐限制" in md and "消失不代表回補完" in md.replace("「消失」", "消失"), "--md 有常駐限制")
    # 5. 被擋：驗證碼頁 → Blocked、寫 blocked.json、之後不再送
    with tempfile.TemporaryDirectory() as td:
        sent = []

        def getter(url, data=None):
            sent.append(url)
            return 200, b"<!DOCTYPE html><html><head><title>Radware Captcha Page</title>"
        fx = Fetcher(cache=td, getter=getter, sleep=lambda s: None, log=lambda *a: None)
        try:
            fetch_uk(fx, td)
            t(False, "被擋：驗證碼頁要丟 Blocked")
        except Blocked:
            t(True, "被擋：驗證碼頁丟 Blocked")
        try:
            fetch_uk(fx, td)
        except Blocked as e:
            t("不再送請求" in str(e) and len(sent) == 1, "被擋：24 小時內不再送請求")
        # 速率：兩次請求間隔 ≥ MIN_GAP
        slept = []
        clock = iter([0.0, 0.5, 0.5, 10.0])
        fx2 = Fetcher(cache=td, getter=lambda u, d=None: (200, b"PK"), sleep=slept.append, clock=lambda: next(clock), log=lambda *a: None)
        fx2.request("X", "u1")
        fx2.request("X", "u2")
        t(slept and abs(slept[0] - (MIN_GAP - 0.5)) < 1e-9, "速率：不到 3 秒就先等")
        # 403
        fx3 = Fetcher(cache=td, getter=lambda u, d=None: (403, b""), sleep=lambda s: None, log=lambda *a: None)
        try:
            fx3.request("NL", AFM_CUR)
            t(False, "403 要丟 Blocked")
        except Blocked:
            t(True, "403 丟 Blocked")
        # 請求上限：update 最多 5 次
        n = []

        def g2(url, data=None):
            n.append(url)
            if "afm" in url:
                return 200, nl_hist
            if "jpx" in url and url.endswith(".html"):
                return 200, b'<html><a href="/markets/public/short-selling/x-att/20261120_Short_Positions.xls"></a>' \
                            b'<a href="/markets/public/short-selling/y-att/20261119_Short_Positions.xls"></a></html>'
            if url.endswith(".xls"):
                return 200, xls
            if "bundesanzeiger" in url and data:
                return 200, b'<html><input checked="checked" name="isHistorical"/><a href="https://www.bundesanzeiger.de/pub/en/nlp?2--top~csv~form~panel-form-csv~resource~link">c</a></html>'
            if "bundesanzeiger" in url and "csv" in url:
                return 200, de
            return 200, b"<html></html>"
        td2 = pathlib.Path(td) / "c2"
        (td2 / "uk").mkdir(parents=True)
        (td2 / "uk" / "short-positions-daily-update.xlsx").write_bytes(uk)
        fx4 = Fetcher(cache=td2, getter=g2, sleep=lambda s: None, log=lambda *a: None)
        update(log=lambda *a: None, fetcher=fx4, cache=td2)
        t(len(n) <= UPDATE_MAX and len(n) == 5, f"update：每次最多 {UPDATE_MAX} 次請求（實際 {len(n)}）")
        fx5 = Fetcher(cache=td2, getter=g2, sleep=lambda s: None, log=lambda *a: None)
        update(log=lambda *a: None, fetcher=fx5, cache=td2)
        t(len(n) > 5 and all("jpx" in u for u in n[5:]), f"update：20 小時內更新過的來源不再問，第二次只補日本（{len(n) - 5} 次）")
        rows2, info2 = load_all(td2, log=lambda *a: None)
        t(info2["DE"]["rows"] == 3 and info2["NL"]["rows"] == 2 and info2["UK"]["rows"] == 6, "快取讀回：德荷英都在")
    for m in ok:
        print("  ok  ", m)
    for m in fails:
        print("  FAIL", m)
    print(f"SHORTS SELFTEST {'PASSED' if not fails else 'FAILED'}（{len(ok)} 項通過、{len(fails)} 項失敗）")
    return 0 if not fails else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="機構具名空單（歐洲／英國／日本公開揭露）")
    ap.add_argument("--backfill", action="store_true", help="首次回補（手動，約 270 次請求）")
    ap.add_argument("--estimate", action="store_true", help="只印回補要送幾次請求")
    ap.add_argument("--md", action="store_true", help="印出給團隊的摘要（Markdown）")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--build", action="store_true", help="只讀快取整理成 data/shorts/site.json（不連網）")
    ap.add_argument("--check", nargs=3, metavar=("國", "YYYY-MM-DD", "機構"), help="抽查（只讀快取）")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.estimate:
        e = estimate()
        print(f"預計 {sum(e.values())} 次請求：{e}")
        return 0
    if a.backfill:
        n, errs = backfill()
        build(offline=True)
        return 0 if not errs else 3
    if a.build:
        build(offline=True)
        return 0
    if a.check:
        src, day, key = a.check
        return check(src.upper(), day, key)
    if a.md:
        p = OUT_DIR / "site.json"
        if not p.exists():
            build(offline=True)
        print(to_md(json.loads(p.read_text(encoding="utf-8"))))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
