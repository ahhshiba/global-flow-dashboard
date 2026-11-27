"""大型對沖基金的公開持股（SEC 13F-HR）年度整理（2026-11-12）。

這是什麼、不是什麼（網頁上常駐同一段話，見 LIMITS）：
  13F-HR 是美國 SEC 要求管理 1 億美元以上「13(f) 證券」的機構每季申報的持股表，只含美國上市股票（及部分 ETF、
  可轉債、選擇權）的**多頭**部位，季末後 45 天才公布；看不到債券、匯率、期貨、交換、空單、海外股票、槓桿與現金。
  Bridgewater 主要做宏觀（債券、匯率、期貨），Millennium／Citadel 大量用衍生品與槓桿——13F 只是冰山一角，
  **不等於這些機構的整體資金流向**。

做法：
1. 機構清單事前寫死（INSTITUTIONS，CIK 用 EDGAR 公司搜尋查到、名稱以 submissions JSON 的 name 為準）。
2. 抓取（只有 --refresh 才連網；只連 www.sec.gov 與 data.sec.gov；User-Agent 見 user_agent()：有聯絡信箱（環境變數
   GFD_SEC_CONTACT，或不進版控的 data/inst13f/contact.txt）才帶，信箱只送給 SEC、不寫進任何輸出／log／網頁（scrub()＋selftest 檢查）；
   每次請求間隔 ≥ GAP 秒 ≈ 每秒 4 次）：
   data.sec.gov/submissions/CIK##########.json（＋較舊的分頁檔）列出申報 → 每年取「申報期間是 12-31」的 13F-HR
   （不取 13F-HR/A 修正；同一期間有兩份原始申報取最早的）；那年沒有 Q4 就取當年最後一季並標明。
   每份申報抓完整申報文字檔（Archives/edgar/data/<CIK>/<受理號>.txt，一份檔含封面與資訊表），gzip 存到
   data/raw/inst13f/（已經有的不重抓；submissions 每次 --refresh 都重抓，因為會有新申報）。
   SEC 回 403／429 就整個停下（Refused），不換 User-Agent。
3. 解析：2013 年第 2 季以後是 XML 資訊表（nameOfIssuer、cusip、value、sshPrnamt、sshPrnamtType、putCall）；
   以前是純文字或 HTML 表——用「有效 CUSIP（檢查碼正確）後面的前兩個數字＝市值、股數」逐行抓，然後**和封面上申報的
   資訊表總市值（Form 13F Information Table Value Total）對帳**，差超過 VALUE_TOL 就整年略過並標明「舊格式解析不可靠」，不硬猜。
   金額單位：申報日 2023-01-03 以後是美元，以前是千美元（SEC 規則修正；Q4 2022 那份是 2023 年 2 月申報的，所以已是美元）。
   另做一個合理性檢查：中位數「市值÷股數」不在 PRICE_OK 範圍、換另一個單位才合理 → 換單位並標明 unit_fixed。
4. 年度整理（每家每年）：申報總市值（含選擇權列，等於申報的 tableValueTotal）、股票部位市值（不含選擇權）、持股檔數、
   前 10 大與權重（權重＝÷股票部位市值）、產業粗分（發行人名稱關鍵字，SECTOR_RULES；不是正式產業分類）、
   和前一年比的新增／出清／加碼最多／減碼最多前 5 檔。
   加碼金額＝(今年股數 − 去年股數×分割倍數) × 今年每股市值；新增＝去年沒有；出清＝今年沒有（金額＝去年市值）。
   分割偵測（2026-11-23 改寫，見 split_plan）：寫死的已知分割表（SPLIT_TABLE，附出處）內的股票照表套倍數；表外不調整，只有像分割
   （≥ 3 家持有、股數比中位數 ≥ 1.8、每股市值比 ≤ 0.75、市值連續、拆股前每股 ≥ 30 美元）的標「分割不確定」不算買賣。CUSIP 換號（併購、反分割常換號）會被看成「出清＋新增」。
   只比相鄰兩年（前一年沒有資料就不比）；選擇權列（PUT／CALL）的市值是標的名目價值，不列入加減碼。
5. 跨機構：每年「≥ COMMON_MIN 家同時加碼」（新增或股數增加 ≥ ADD_MIN）且每家加碼金額 ≥ ADD_USD_MIN 的標的；同樣列出共同減碼。
   這是 13F 上美股多頭部位的變化，不等於整體資金流向。
6. 輸出 data/inst13f/：site.json（網頁用，build 放成延後載入鍵 inst13f）、inst13f_years.csv、inst13f_top10.csv、
   inst13f_changes.csv、inst13f_common.csv、inst13f_coverage.csv（build --public 複製到 docs/data/）。

指令：
  python3 -m gfd.inst13f              只讀快取重算（不連網）
  python3 -m gfd.inst13f --refresh    連 SEC 抓新申報（13F 每季才變，不要每天跑；不在排程裡）
  python3 -m gfd.inst13f --selftest   封閉自我測試（假 EDGAR 回應，不連網、不寫正式 data/）
只用標準庫。
"""
import argparse
import csv
import datetime as dt
import gzip
import html
import io
import json
import pathlib
import re
import statistics
import sys
import tempfile
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "inst13f"
OUT = ROOT / "data" / "inst13f"
UA = "global-flow-dashboard research tool"          # 沒有聯絡信箱時的 User-Agent（www.sec.gov 會回 403，那就停下）
UA_WITH = "global-flow-dashboard research {}"       # 有聯絡信箱時（SEC 要求 User-Agent 帶聯絡方式）
CONTACT_ENV = "GFD_SEC_CONTACT"
CONTACT_FILE = OUT / "contact.txt"                  # data/ 整個不進版控（.gitignore）；信箱絕不寫進程式碼或會進版控的檔案
GAP = 0.5                                           # 每次請求間隔（秒）＝每秒最多 2 次（11-12 實跑每秒 4 次時 SEC 回 503，放慢）；SEC 上限是 10
RETRY_WAITS = (10, 30, 90, 180)   # 5xx／逾時的重試等待秒數；403／429 不重試（直接停）
DOLLAR_UNIT_FROM = "2023-01-03"                     # 這天以後申報的 13F 金額單位是美元，以前是千美元
VALUE_TOL = 0.02                                    # 舊文字格式：解析出的總市值和封面申報總值差 > 2% 就略過那一年
PRICE_OK = (0.5, 2000.0)                            # 中位數每股市值（美元）合理範圍：單位檢查用（Elliott 2000 以美元申報、誤當千美元時中位數約 4,000）
SPLITS = (2, 3, 4, 5, 6, 8, 10, 15, 20, 25, 30, 40, 50)
ADD_MIN = 0.10                                      # 股數增加 ≥ 10% 才算加碼（減少 ≥ 10% 才算減碼）
ADD_USD_MIN = 5e6                                   # 跨機構共同加碼：每家的加碼金額至少 500 萬美元
COMMON_MIN = 3                                      # 至少 3 家同時加碼
TOPN, CHG_N = 10, 5
VERSION = "i13f-1"

# 機構清單（事前寫死，2026-11-12）。理由：管理資產規模大、常被稱為對沖基金、在美國申報 13F。
# ciks：同一家機構不同時期的申報主體（舊的在前）；名稱是 submissions JSON 的 name（--check-ciks 會核對）。
INSTITUTIONS = [
    dict(key="bridgewater", label="Bridgewater", ciks=[("0001350694", "Bridgewater Associates, LP")],
         style="宏觀為主（債券、匯率、期貨），13F 只看得到它的美股與 ETF"),
    dict(key="millennium", label="Millennium", ciks=[("0001273087", "MILLENNIUM MANAGEMENT LLC")],
         style="多經理人平台，大量用衍生品與槓桿、持有期短"),
    dict(key="citadel", label="Citadel", ciks=[("0001423053", "CITADEL ADVISORS LLC")],
         style="多策略平台，大量用選擇權與槓桿、持有期短"),
    dict(key="renaissance", label="Renaissance", ciks=[("0001037389", "RENAISSANCE TECHNOLOGIES LLC")],
         style="量化，持股檔數多、周轉快"),
    dict(key="twosigma", label="Two Sigma", ciks=[("0001179392", "TWO SIGMA INVESTMENTS, LP")],
         style="量化，持股檔數多、周轉快"),
    dict(key="deshaw", label="D. E. Shaw", ciks=[("0001009207", "D. E. Shaw & Co., Inc.")],
         style="量化＋多策略，大量用選擇權"),
    dict(key="aqr", label="AQR", ciks=[("0001167557", "AQR CAPITAL MANAGEMENT LLC")],
         style="量化因子，含共同基金等非對沖基金資產"),
    dict(key="elliott", label="Elliott", ciks=[("0001048445", "ELLIOTT MANAGEMENT CORP"),
                                                ("0001791786", "Elliott Investment Management L.P.")],
         style="積極股東主義＋債權，13F 看不到它的債券與私人部位"),
    dict(key="man", label="Man Group", ciks=[("0001637460", "Man Group plc")],
         style="英國上市的量化與多策略集團，美股部位才進 13F"),
    dict(key="point72", label="Point72（前 SAC）", ciks=[("0001018103", "SAC CAPITAL ADVISORS LLC"), ("0001451928", "SAC Capital Advisors LP"),
                                                       ("0001603466", "Point72 Asset Management, L.P.")],
         style="多經理人基本面平台；2014 年前是 SAC Capital"),
    # 2026-11-26 擁有者會議指定的對照：不是對沖基金（保險控股集團），整體資產配置公開（gfd/sic.py brk_alloc）。extra＝不是原本 10 家（N-PORT 等其他段落不列）
    dict(key="berkshire", label="Berkshire Hathaway", ciks=[("0001067983", "BERKSHIRE HATHAWAY INC")], extra=True,
         style="不是對沖基金；會議指定的對照。保險控股集團，長期持有美股；13F 只看得到它的美股，現金、國庫券與債券看整體資產配置"),
]

LIMITS = [
    "13F 只含美國上市股票（及部分 ETF、可轉債、選擇權）的多頭部位；看不到債券、匯率、期貨、交換、空單、海外股票、槓桿與現金。",
    "Bridgewater 主要做宏觀（債券、匯率、期貨），Millennium／Citadel 大量用衍生品與槓桿：13F 只是冰山一角，不等於這些機構的整體資金流向。",
    "每年取第 4 季（12 月底）那一份，是季末那一天的快照，季末後 45 天才公布；一年中間的進出看不到。",
    "2013 年第 2 季以前是文字格式，對不上封面總值的年份已略過並標明；申報主體換過（SAC→Point72、Elliott）的年份也可能有缺。",
    "加碼／減碼用股數變化算；股票分割看寫死的已知分割表（附出處）；表外不調整，只有像分割（≥3 家股數比中位數 ≥ 1.8、每股市值比 ≤ 0.75、市值連續）的標「分割不確定」、不算買賣；CUSIP 換號會被看成出清再新增；選擇權不列入。",
    "產業依 SEC 的 SIC 代碼；未分類＝對不到代碼的公司（多為已下市或外國公司），不是別種資產。13F 全部是美國上市的股票、ETF 與選擇權。"
    "對不到 SIC 的才用公司名稱關鍵字粗分；金額 2023 年以後的申報是美元、以前是千美元，這裡一律換成美元。",
]


FOCUS_FILE = ROOT / "settings" / "inst_focus.toml"
FOCUS_DEFAULT = ["bridgewater", "berkshire"]


def load_focus(path=None):
    """settings/inst_focus.toml 的 focus 清單（機構檔案分頁預設顯示的機構）；檔案沒有或格式錯 → 預設；不認得的 key 丟掉。"""
    import tomllib
    p = pathlib.Path(path or FOCUS_FILE)
    keys = {i["key"] for i in INSTITUTIONS}
    try:
        got = tomllib.loads(p.read_text(encoding="utf-8")).get("focus") if p.exists() else None
    except (tomllib.TOMLDecodeError, OSError):
        got = None
    got = [k for k in (got if isinstance(got, list) else FOCUS_DEFAULT) if isinstance(k, str) and k in keys]
    return list(dict.fromkeys(got))


def contact(env=None, path=None):
    """聯絡信箱：環境變數優先，其次 data/inst13f/contact.txt；格式不像信箱就當沒有。"""
    import os
    v = ((env if env is not None else os.environ.get(CONTACT_ENV)) or "").strip()
    if not v:
        f = path or CONTACT_FILE
        try:
            v = f.read_text(encoding="utf-8").strip() if f.exists() else ""
        except OSError:
            v = ""
    return v if re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[A-Za-z]{2,}", v) else ""


def user_agent(c=None):
    c = contact() if c is None else c
    return UA_WITH.format(c) if c else UA


def scrub(text, c=None):
    """把聯絡信箱從要寫出去的文字（狀態、log、例外訊息）拿掉。"""
    c = contact() if c is None else c
    return text.replace(c, "<聯絡信箱>") if c and isinstance(text, str) else text


class Refused(RuntimeError):
    """SEC 拒絕（403／429）：整個抓取停下，不換 User-Agent。"""


# ── 連網（只有 --refresh 用） ──
class Fetcher:
    ALLOWED = ("https://www.sec.gov/", "https://data.sec.gov/")

    def __init__(self, gap=GAP, opener=None, log=print, ua=None, sleep=None):
        self.gap, self.log, self.n, self.bytes, self._last = gap, log, 0, 0, 0.0
        self.ua = ua or user_agent()
        self.opener = opener or urllib.request.urlopen
        self.sleep = sleep or time.sleep

    def get(self, url):
        if not url.startswith(self.ALLOWED):
            raise ValueError(f"只准連 SEC：{url}")
        wait = self._last + self.gap - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": self.ua, "Accept-Encoding": "gzip", "Host": url.split("/")[2]})
        # 2026-11-12 實跑：SEC 偶爾回 503（伺服器忙），以前直接中斷整次抓取；改成 5xx／連線逾時等待後重試，最多 RETRY_WAITS 次
        for attempt in range(len(RETRY_WAITS) + 1):
            self._last = time.monotonic()
            self.n += 1
            try:
                with self.opener(req, timeout=120) as r:
                    body = r.read()
                    if (r.headers.get("Content-Encoding") or "").lower() == "gzip":
                        body = gzip.decompress(body)
                break
            except urllib.error.HTTPError as e:
                if e.code in (403, 429):
                    raise Refused(f"SEC 回 {e.code}：{url}（User-Agent {'帶聯絡信箱' if self.ua != UA else '＝' + repr(UA) + '，沒有聯絡信箱'}；依規定停下）") from None
                if e.code == 404:
                    return None
                if e.code < 500 or attempt >= len(RETRY_WAITS):
                    raise
                why = f"HTTP {e.code}"
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt >= len(RETRY_WAITS):
                    raise
                why = type(e).__name__
            finally:
                self._last = time.monotonic()
            self.log(f"[inst13f] SEC {why}，{RETRY_WAITS[attempt]} 秒後重試（第 {attempt + 1}／{len(RETRY_WAITS)} 次）：{url}")
            self.sleep(RETRY_WAITS[attempt])
        self.bytes += len(body)
        return body


def _atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    tmp.replace(path)


def _cik10(cik):
    return str(int(cik)).zfill(10)


def _sub_paths(raw, cik):
    d = raw / "submissions"
    return sorted(d.glob(f"CIK{_cik10(cik)}*.json")) if d.exists() else []


def _filing_path(raw, cik, acc):
    return raw / "filings" / str(int(cik)) / f"{acc}.txt.gz"


def fetch_submissions(f, raw, cik):
    """submissions JSON 主檔＋較舊的分頁檔（filings.files），每次都重抓。回傳主檔 dict。"""
    c = _cik10(cik)
    body = f.get(f"https://data.sec.gov/submissions/CIK{c}.json")
    if body is None:
        raise RuntimeError(f"找不到 CIK {c} 的 submissions")
    _atomic(raw / "submissions" / f"CIK{c}.json", body)
    main = json.loads(body)
    for extra in (main.get("filings") or {}).get("files") or []:
        b = f.get(f"https://data.sec.gov/submissions/{extra['name']}")
        if b is not None:
            _atomic(raw / "submissions" / extra["name"], b)
    return main


def load_filings(raw, cik):
    """快取的 submissions → 申報清單 [dict(form, report, filed, acc, cik)]；另回傳 name。"""
    name, rows = None, []
    for p in _sub_paths(raw, cik):
        d = json.loads(p.read_text(encoding="utf-8"))
        block = (d.get("filings") or {}).get("recent") if "filings" in d else d
        if "filings" in d:
            name = d.get("name")
        if not block:
            continue
        for i, form in enumerate(block.get("form") or []):
            rows.append(dict(form=form, report=(block.get("reportDate") or [""])[i] or "", filed=block["filingDate"][i],
                             acc=block["accessionNumber"][i], cik=str(int(cik))))
    return name, rows


def pick_yearly(filings):
    """每年一份 13F-HR（不取 /A）：申報期間 12-31 那份；沒有就取當年最後一季（標 not_q4）。同一期間多份取最早申報的。"""
    by_rep = {}
    for r in filings:
        if r["form"] != "13F-HR" or not re.match(r"^\d{4}-\d{2}-\d{2}$", r["report"]):
            continue
        cur = by_rep.get(r["report"])
        if cur is None or r["filed"] < cur["filed"]:
            by_rep[r["report"]] = r
    out = {}
    for rep, r in sorted(by_rep.items()):
        y = int(rep[:4])
        cur = out.get(y)
        if cur is None or rep > cur["report"]:
            out[y] = dict(r, not_q4=not rep.endswith("-12-31"))
    return out


def picks_for(inst, raw):
    """一家機構所有 CIK 合併的每年一份（同一年兩個 CIK 都有時取申報期間較晚、再來是較晚的 CIK）。"""
    out, names = {}, {}
    for cik, _ in inst["ciks"]:
        name, fl = load_filings(raw, cik)
        names[cik] = name
        for y, r in pick_yearly(fl).items():
            if y not in out or r["report"] >= out[y]["report"]:
                out[y] = r
    return out, names


# ── 機密另報的後補修正（2026-11-26，波克夏）：年底原申報封面註明「Confidential Information has been omitted … filed separately」時，
# 機密期滿後會再申報 13F-HR/A。只併「新增持股」型（adds new holdings／amendmentType NEW HOLDINGS）的修正，每份各自對自己的封面總值；
# 「重編」型（restatement）不併（只取原申報＋新增持股）；看不出類型的也不併。後補的申報日常比年底晚好幾個月到一年，網頁與 coverage 寫明。
CONF_RE = re.compile(r"(?is)confidential\s+(?:information|treatment)|<isConfidentialOmitted>\s*true")


def amend_kind(text):
    if re.search(r"(?is)<amendmentType>\s*NEW\s+HOLDINGS", text) or re.search(r"(?is)\[\s*X\s*\]\s*adds\s+new\s+holdings", text):
        return "new"
    if re.search(r"(?is)<amendmentType>\s*RESTATEMENT", text) or re.search(r"(?is)\[\s*X\s*\]\s*is\s+a\s+restatement", text):
        return "restate"
    return "unknown"


def amendments_for(inst, raw, report, cached_only=True):
    out = []
    for cik, _ in inst["ciks"]:
        _, fl = load_filings(raw, cik)
        out += [r for r in fl if r["form"] == "13F-HR/A" and r["report"] == report and (not cached_only or _filing_path(raw, r["cik"], r["acc"]).exists())]
    return sorted(out, key=lambda r: (r["filed"], r["acc"]))


def merge_amendments(parsed, inst, raw, r, known=frozenset()):
    """把快取裡同一申報期間的「新增持股」型 13F-HR/A 併進 parsed（就地）。回傳 [dict(acc, filed, kind, used, why, n_rows, value)]。"""
    got = []
    for a in amendments_for(inst, raw, r["report"]):
        t = gzip.decompress(_filing_path(raw, a["cik"], a["acc"]).read_bytes()).decode("utf-8", "replace")
        k = amend_kind(t)
        try:
            pa = parse_filing(t, a["filed"], known)
        except ET.ParseError as e:
            got.append(dict(acc=a["acc"], filed=a["filed"], kind=k, used=False, why=f"XML 解析失敗：{e}", n_rows=0, value=0.0))
            continue
        use = k == "new" and pa["ok"] and pa["rows"]
        why = "" if use else ("重編型，不併" if k == "restate" else "看不出修正類型，不併" if k == "unknown" else pa["why"] or "沒有持股列")
        if use:
            parsed["rows"] = parsed["rows"] + pa["rows"]
            parsed["n_rows"] += pa["n_rows"]
            parsed["sum_total"] += pa["sum_total"]
            if parsed["declared_total"] is not None and pa["declared_total"] is not None:
                parsed["declared_total"] += pa["declared_total"]
        got.append(dict(acc=a["acc"], filed=a["filed"], kind=k, used=bool(use), why=why, n_rows=pa["n_rows"], value=pa["sum_total"] if use else 0.0))
    return got


def amend_note(amd):
    if not amd:
        return ""
    u = [a for a in amd if a["used"]]
    t = f"已併入 {len(u)} 份機密期滿後補的 13F-HR/A（新增持股，申報日 {'、'.join(a['filed'] for a in u)}）" if u else ""
    n = [a for a in amd if not a["used"]]
    return t + ("；" if t and n else "") + (f"另有 {len(n)} 份修正沒併（" + "、".join(f"{a['filed']} {a['why']}" for a in n) + "）" if n else "")


def refresh(raw=RAW, log=print, fetcher=None, only=None, amend=False):
    """連 SEC 抓新申報。回傳統計 dict。被拒（Refused）直接往上丟。"""
    f = fetcher or Fetcher(log=log)
    t0 = time.monotonic()
    insts = [i for i in INSTITUTIONS if not only or i["key"] in only]
    for inst in insts:
        for cik, _ in inst["ciks"]:
            fetch_submissions(f, raw, cik)
    todo = []
    for inst in insts:
        picks, _ = picks_for(inst, raw)
        for y, r in sorted(picks.items()):
            if not _filing_path(raw, r["cik"], r["acc"]).exists():
                todo.append((inst, y, r))
        # 機構檔案的「最新一季 vs 上一季」（2026-11-23）：最新兩份 13F-HR 也要在快取裡（每家最多多 1～2 次請求）
        from .inst13f_profiles import latest_two
        have = {t[2]["acc"] for t in todo}
        for r in latest_two(inst, raw, cached_only=False):
            if r["acc"] not in have and not _filing_path(raw, r["cik"], r["acc"]).exists():
                todo.append((inst, r["report"], r))
    if amend:     # 年底原申報註明機密另報的，把同期的 13F-HR/A 也抓進快取（不必等原申報先抓好：已在快取的才看得出要不要）
        have = {t[2]["acc"] for t in todo}
        for inst in insts:
            picks, _ = picks_for(inst, raw)
            for y, r in sorted(picks.items()):
                p = _filing_path(raw, r["cik"], r["acc"])
                if p.exists() and CONF_RE.search(gzip.decompress(p.read_bytes()).decode("utf-8", "replace")):
                    for a in amendments_for(inst, raw, r["report"], cached_only=False):
                        if a["acc"] not in have and not _filing_path(raw, a["cik"], a["acc"]).exists():
                            todo.append((inst, y, a))
                            have.add(a["acc"])
    log(f"[inst13f] submissions 已抓（{f.n} 次請求）；還要抓 {len(todo)} 份申報（預估再 {len(todo)} 次請求、約 {len(todo) * GAP / 60:.1f} 分鐘以上）")
    missing = []
    for k, (inst, y, r) in enumerate(todo, 1):
        acc_nd = r["acc"].replace("-", "")
        body = f.get(f"https://www.sec.gov/Archives/edgar/data/{r['cik']}/{r['acc']}.txt")
        if body is None:          # 少數舊申報的完整文字檔放在受理號資料夾裡
            body = f.get(f"https://www.sec.gov/Archives/edgar/data/{r['cik']}/{acc_nd}/{r['acc']}.txt")
        if body is None:
            missing.append(f"{inst['key']} {y} {r['acc']}")
            continue
        _atomic(_filing_path(raw, r["cik"], r["acc"]), gzip.compress(body, 6))
        if k % 10 == 0:
            log(f"[inst13f] {k}/{len(todo)}（{f.n} 次請求、{f.bytes / 1e6:.0f} MB）")
    st = dict(requests=f.n, mb=round(f.bytes / 1e6, 1), seconds=round(time.monotonic() - t0, 1), missing=missing)
    log(f"[inst13f] 抓取完成：{st}")
    return st


def _status(raw, **kw):
    """最近一次 --refresh 的結果（網頁顯示「資料抓到哪天、有沒有被拒」）。信箱一律拿掉。"""
    _atomic(raw / "fetch_status.json", scrub(json.dumps(dict(at=dt.datetime.now().isoformat(timespec="seconds"), **kw), ensure_ascii=False)))


# ── 解析 ──
def cusip_ok(c):
    """CUSIP 檢查碼（第 9 碼）。"""
    if not re.fullmatch(r"[0-9A-Z*@#]{8}[0-9]", c):
        return False
    tot = 0
    for i, ch in enumerate(c[:8]):
        v = int(ch) if ch.isdigit() else (ord(ch) - 55 if ch.isalpha() else {"*": 36, "@": 37, "#": 38}[ch])
        if i % 2 == 1:
            v *= 2
        tot += v // 10 + v % 10
    return (10 - tot % 10) % 10 == int(c[8])


def _documents(text):
    """完整申報文字檔 → [(TYPE, TEXT)]；另回傳表頭（FILED AS OF DATE 等）。"""
    head = text.split("<DOCUMENT>", 1)[0]
    docs = []
    for blk in text.split("<DOCUMENT>")[1:]:
        m = re.search(r"<TYPE>([^\n<]+)", blk)
        t = re.search(r"<TEXT>(.*?)(?:</TEXT>|\Z)", blk, re.S)
        docs.append(((m.group(1).strip() if m else ""), (t.group(1) if t else blk)))
    return head, docs


def _strip_ns(root):
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def _xml_block(doc):
    m = re.search(r"<XML>(.*?)</XML>", doc, re.S | re.I)
    return (m.group(1) if m else doc).strip()


def _num(s):
    s = (s or "").replace(",", "").replace("$", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def _parse_xml(info_doc, primary_doc):
    root = _strip_ns(ET.fromstring(_xml_block(info_doc)))
    rows = []
    for it in root.iter("infoTable"):
        g = lambda tag: (it.findtext(tag) or "").strip()   # noqa: E731
        sh = it.find("shrsOrPrnAmt")
        rows.append(dict(name=g("nameOfIssuer"), cls=g("titleOfClass"), cusip=g("cusip").upper(),
                         value=_num(g("value")) or 0.0,
                         shares=_num(sh.findtext("sshPrnamt") if sh is not None else "") or 0.0,
                         kind=(g("putCall").upper() or ((sh.findtext("sshPrnamtType") or "SH").strip().upper() if sh is not None else "SH"))))
    total = entries = None
    if primary_doc:
        try:
            p = _strip_ns(ET.fromstring(_xml_block(primary_doc)))
            total, entries = _num(p.findtext(".//tableValueTotal")), _num(p.findtext(".//tableEntryTotal"))
        except ET.ParseError:
            pass
    return rows, total, entries


_CUSIP_RE = re.compile(r"(?<![0-9A-Z])([0-9A-Z]{6})[ \-]?([0-9A-Z]{2})[ \-]?([0-9])(?![0-9A-Z])")
# 寬鬆模式（嚴格模式對不上封面總值時才用）：8 碼 CUSIP（沒有檢查碼，Elliott 2001–2011）、檢查碼不合的 9 碼（選擇權的替代 CUSIP，例 037833950）、
# 前導 0 被吃掉的純數字 CUSIP（補 0 後檢查碼要正確，Two Sigma 2010–2011、SAC 1999–2003）
_LOOSE_RE = re.compile(r"(?<![0-9A-Z.,$/\-])([0-9A-Z]{8,9})(?![0-9A-Z.,/\-])")
# 數字：千分位或不分位，可帶小數（Bridgewater 2008–2011 的市值寫成 4826.304 千美元）
_NUM_RE = re.compile(r"(?<![\w.,$/\-])\$?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\w,.%/\-])")
_TOTAL_RE = re.compile(r"(?is)information\s+table\s+value(?:\s*\([^)]*\))?\s+total\s*[:\-]?\s*(?:\(\s*x?\s*\$?\s*1,?000\s*\))?\s*\$?\s*([\d,]+(?:\.\d+)?)")


def _plain(text):
    if re.search(r"<t[dr][\s>]", text, re.I):
        text = re.sub(r"(?i)</t[dh]\s*>", "  ", text)
        text = re.sub(r"(?i)<br\s*/?>|</tr\s*>|</p\s*>|</div\s*>", "\n", text)
        text = re.sub(r"<[^>]+>", " ", text)
    return html.unescape(text).replace("\xa0", " ")


def _kind(rest):
    if re.search(r"\bPUT\b|\bSHS?\s+P\b", rest):
        return "PUT"
    if re.search(r"\bCALL\b|\bSHS?\s+C\b", rest):
        return "CALL"
    return "PRN" if re.search(r"\bPRN\b", rest) else "SH"


_SCI_RE = re.compile(r"\d\.\d+E\+\d")
_INT_TOK = re.compile(r"(?<![\w.,$/\-+])\d+(?![\w.,%/\-])")
_GLUED_RE = re.compile(r"(?<=[A-Z])([0-9][0-9A-Z]{7}[0-9])(?![0-9A-Z])")   # 類別黏在 CUSIP 前面（例 SH BEN INT NEW AD976391300）


def _zero_stripped_doc(body):
    """這份申報的 8 位純數字 CUSIP 是「前導 0 被吃掉的 9 碼」還是「沒有檢查碼的前 8 碼」：
    補一個 0 後檢查碼正確的比例 ≥ 80% 才當成前者（隨機只有約 10% 會碰巧正確）。"""
    toks = [m.group(1) for m in re.finditer(r"(?<![\w.,$/\-])(\d{8})(?=\s)", body.upper())]
    return bool(toks) and sum(cusip_ok("0" + t) for t in toks) >= 0.8 * len(toks)


_CARRY_RE = re.compile(r"^\s{15,}\$?(\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s+(\d{1,3}(?:,\d{3})+|\d+)\s")


def _scan(body, loose, known=frozenset(), carry=False):
    """carry（2026-11-26，波克夏 1998～2011 的格式）：同一檔股票分很多列（不同子公司經理人），只有第一列有名稱與 CUSIP，
    後面的列只有市值、股數 → 接續上一個 CUSIP；名稱跨好幾行時把 CUSIP 那行之前的純文字行接回名稱。只在嚴格與寬鬆模式都對不上封面時才試。"""
    rows = []
    pad8 = loose and _zero_stripped_doc(body)
    last, pend = None, []
    for line in body.splitlines():
        up = line.upper()
        hit = None
        if carry:
            m = _CARRY_RE.match(line)
            if m and last is not None and not _CUSIP_RE.search(up):
                rows.append(dict(last, value=_num(m.group(1)), shares=_num(m.group(2))))
                pend = []
                continue
        for cm in _CUSIP_RE.finditer(up):
            c = "".join(cm.groups())
            if cusip_ok(c) and not (c.isdigit() and len(set(c)) == 1):
                hit = (c, cm.start(), cm.end())
                break
        if hit is None:
            for cm in _GLUED_RE.finditer(up):
                if cm.start() >= 8 and cusip_ok(cm.group(1)):
                    hit = (cm.group(1), cm.start(), cm.end())
                    break
        if hit is None and loose and _SCI_RE.search(up):
            continue                                     # CUSIP 被改成科學記號（例 3.07E+108）：整列跳過，不讓後面的數字被誤當 CUSIP／市值
        if hit is None and loose:
            for cm in _LOOSE_RE.finditer(up):
                c = cm.group(1)
                if cm.start() >= 8 and sum(ch.isdigit() for ch in c) >= 3 and len(set(c)) > 1:
                    if len(c) == 8 and c.isdigit() and cusip_ok("0" + c) and (pad8 or "0" + c in known):
                        c = "0" + c                      # 37833100 → 037833100（AAPL），不要當成另一個前 8 碼；
                        #  8 碼前綴格式的申報（Elliott）裡只有補 0 後是別處申報過的真 CUSIP 才補（例 84670108 → 084670108 BRK）
                    hit = (c, cm.start(), cm.end())
                    break
        if hit is None and loose:
            # 被試算表吃掉前導 0 的 CUSIP（例 2824100＝002824100 ABBOTT）：名稱後第一個獨立整數、5～8 位，補 0 到 9 碼且檢查碼正確才收
            # （品名／類別和它之間不能有別的獨立數字，否則可能是把市值跳過、把股數補 0）
            first = _INT_TOK.search(up, 8)
            if first and 5 <= len(first.group(0)) <= 8 and cusip_ok(first.group(0).zfill(9)):
                hit = (first.group(0).zfill(9), first.start(), first.end())
        if hit is None:
            if carry:
                t = line.strip()
                if "<S>" in t or "---" in t or re.search(r"(?i)column|name of|issuer|title of|discretion|authority|total|investment\s*$", t):
                    pend = []                    # 表頭（欄名、分隔線）：前面累積的不是名稱
                elif t and re.fullmatch(r"[A-Za-z&.,'()/\- ]+", t) and re.search(r"[A-Za-z]{2,}", t):
                    pend = (pend + [t])[-3:]
            continue
        c, a, b = hit
        rest = up[b:]
        rest_n = re.sub(r"^\s+-(?=\s)", " 0", rest)      # 市值欄寫「-」＝0（Elliott 的權證、零值列）
        nums = [x for x in (_num(t) for t in _NUM_RE.findall(rest_n)) if x is not None]
        if len(nums) < 2:
            continue
        if nums[0] >= 1e10 and len(nums) >= 3:           # 固定欄寬：市值和股數黏在一起（例 109144316532000＝1091443｜16532000），用後面投票權股數（加總或單欄）拆開；拆不開就不收這一列
            v0 = f"{nums[0]:.0f}"
            cands = [sum(nums[1:4]), sum(nums[1:])] + nums[1:]        # 股數＝投票權三欄（單獨／共同／無）加總，或其中一欄
            tail = next((f"{x:.0f}" for x in cands if x >= 1 and v0.endswith(f"{x:.0f}") and len(f"{x:.0f}") < len(v0)), None)
            if tail is None:
                continue
            nums = [float(v0[:-len(tail)]), float(tail)] + nums[1:]
        pre = re.sub(r"\s{2,}", " ", line[:a]).strip(" |")
        if carry:
            pre = re.sub(r"\.{2,}", " ", " ".join(pend + [pre])).strip()
            pre = re.sub(r"\s{2,}", " ", pre)
        rows.append(dict(name=pre[:80], cls="", cusip=c, value=nums[0], shares=nums[1], kind=_kind(rest)))
        if carry:
            last, pend = dict(name=pre[:80], cls="", cusip=c, kind=_kind(rest)), []
    return rows


def _parse_text(docs, known=frozenset()):
    """2013 年以前的文字／HTML 資訊表：CUSIP 後面的前兩個數字＝市值（千美元）、股數。
    先用嚴格模式（9 碼、檢查碼正確）；總值對不上封面才試寬鬆模式（見 _LOOSE_RE）。兩種都要再過 parse_filing 的封面對帳。"""
    body = _plain("\n".join(t for _, t in docs))
    m = _TOTAL_RE.search(body)
    total = _num(m.group(1)) if m else None
    m = re.search(r"(?is)information\s+table\s+entry\s+total\s*[:\-]?\s*([\d,]+)", body)
    entries = _num(m.group(1)) if m else None
    rows, mode = _scan(body, False), "strict"
    if total and abs(sum(r["value"] for r in rows) / total - 1) > VALUE_TOL:
        lr = _scan(body, True, known)
        if abs(sum(r["value"] for r in lr) / total - 1) < abs(sum(r["value"] for r in rows) / total - 1):
            rows, mode = lr, "loose"
    if total and abs(sum(r["value"] for r in rows) / total - 1) > VALUE_TOL:
        cr = _scan(body, False, known, carry=True)      # 2026-11-26：只有對上封面才採用（不然維持原本的結果與略過原因）
        if cr and abs(sum(r["value"] for r in cr) / total - 1) <= VALUE_TOL:
            rows, mode = cr, "carry"
    return rows, total, entries, mode


def parse_filing(text, filed, known=frozenset()):
    """完整申報文字檔 → dict(fmt, rows（金額已換成美元）, declared_total（美元）, entries, unit, unit_fixed, ok, why)。"""
    head, docs = _documents(text)
    info = next((t for typ, t in docs if re.search(r"<(?:\w+:)?informationTable\b", t, re.I)), None)
    if info is not None:
        prim = next((t for typ, t in docs if re.search(r"<(?:\w+:)?edgarSubmission\b", t, re.I)), None)
        rows, total, entries = _parse_xml(info, prim)
        fmt = "xml"
    else:
        rows, total, entries, mode = _parse_text(docs, known)
        fmt = {"strict": "text", "loose": "text-loose", "carry": "text-multi"}[mode]
    mult = 1.0 if filed >= DOLLAR_UNIT_FROM else 1000.0
    res = dict(fmt=fmt, n_rows=len(rows), entries=entries, unit="美元" if mult == 1 else "千美元", unit_fixed=False, ok=True, why="")
    raw_sum = sum(r["value"] for r in rows)
    if fmt == "xml" and total and rows and abs(raw_sum / total - 1) > VALUE_TOL:
        res.update(ok=False, why=f"XML：資訊表加總 {raw_sum:,.0f} 和封面 tableValueTotal {total:,.0f} 差 {100 * (raw_sum / total - 1):+.1f}%，略過不硬猜")
    res["confidential"] = bool(re.search(r"(?is)confidential\s+(?:information|treatment)|<isConfidentialOmitted>\s*true", text))
    if fmt.startswith("text"):
        if not rows and (total == 0 or entries == 0 or total is None and res["confidential"]):
            res.update(ok=False, why="公開申報沒有任何持股列（封面寫明機密資訊另行申報）")
        elif not rows and entries:
            res.update(ok=False, why=f"封面寫有 {entries:,.0f} 筆，但電子申報裡的資訊表是空的，略過")
        elif not rows:
            res.update(ok=False, why="舊文字格式：資訊表沒有可辨識的持股列，略過")
        elif not total:
            res.update(ok=False, why="封面沒有資訊表總值可以對帳，略過不硬猜")
        elif abs(raw_sum / total - 1) > VALUE_TOL:
            gap = raw_sum - total
            typo = "（差額約整整 100 萬，疑似封面總值打錯一位數，但依規則不收）" if abs(abs(gap) - 1e6) <= 2 else ""
            sci = "（有 CUSIP 被試算表改成科學記號，例 2.553E+109，救不回來）" if re.search(r"\b\d\.\d+E\+\d{2,3}\b", text) else ""
            res.update(ok=False, why=f"舊文字格式：解析總值 {raw_sum:,.0f} 和封面 {total:,.0f} 差 {100 * (raw_sum / total - 1):+.1f}%{typo}{sci}，略過不硬猜")
    sh = [r for r in rows if r["kind"] == "SH" and r["shares"] > 0 and r["value"] > 0]
    if sh:
        med = statistics.median(r["value"] * mult / r["shares"] for r in sh)
        alt = 1000.0 if mult == 1 else 1.0
        if not PRICE_OK[0] <= med <= PRICE_OK[1] and PRICE_OK[0] <= med * alt / mult <= PRICE_OK[1]:
            mult, res["unit_fixed"] = alt, True
            res["unit"] = ("美元" if mult == 1 else "千美元") + "（依每股市值修正）"
    for r in rows:
        r["value"] *= mult
    res["rows"] = rows
    res["declared_total"] = total * mult if total is not None else None
    res["sum_total"] = raw_sum * mult
    return res


# ── 年度整理 ──
SECTOR_RULES = [   # (產業, 名稱關鍵字)：依序比對，第一個中的算；只是粗分。2026-11-26 起只在對不到 SEC SIC 代碼時才用（gfd/sic.py），產業名稱和 SIC 對照表一致
    ("ETF／基金", r"\bETF\b|SPDR|ISHARES|INVESCO QQQ|VANGUARD|SELECT SECTOR|PROSHARES|\bINDEX FD\b|\bTR UNIT\b|DIREXION|WISDOMTREE|\bFUND\b|\bFD\b"),
    ("科技", r"MICROSOFT|APPLE|NVIDIA|INTEL\b|ORACLE|CISCO|BROADCOM|ADVANCED MICRO|QUALCOMM|TEXAS INSTR|SALESFORCE|ADOBE|IBM|INTL BUSINESS|INTERNATIONAL BUSINESS|"
             r"MICRON|APPLIED MATL|LAM RESEARCH|KLA|SERVICENOW|INTUIT|PALANTIR|SNOWFLAKE|DELL|HEWLETT|\bHP\b|SEMICONDUCTOR|SOFTWARE|TECHNOLOG|SYSTEMS|COMPUTER|"
             r"MICRO|ELECTRONIC|DIGITAL|DATA|NETWORK|CLOUD|SEMI|ANALOG|MARVELL|AUTODESK|WORKDAY|CROWDSTRIKE|FORTINET|PALO ALTO|ACCENTURE|TAIWAN SEMICONDUCTOR"),
    ("通訊與網路媒體", r"ALPHABET|GOOGLE|META PLATFORMS|FACEBOOK|NETFLIX|COMCAST|VERIZON|AT&T|\bAT & T\b|T-MOBILE|DISNEY|WARNER|CHARTER COMM|COMMUNICATION|"
                 r"TELECOM|WIRELESS|MEDIA|BROADCAST|ENTERTAINMENT|YAHOO|TWITTER|PINTEREST|SNAP INC|SPOTIFY|BAIDU|TENCENT|NEWS CORP|VIACOM|CBS|TIME WARNER"),
    ("金融", r"BANK|BANCORP|FINANCIAL|FINL|JPMORGAN|J P MORGAN|GOLDMAN|MORGAN STANLEY|CITIGROUP|WELLS FARGO|BERKSHIRE|BLACKROCK|AMERICAN EXPRESS|"
            r"VISA\b|MASTERCARD|PAYPAL|INSURANCE|ASSURANCE|\bINS\b|CAPITAL ONE|SCHWAB|CHUBB|AMERICAN INTL|METLIFE|PRUDENTIAL|TRAVELERS|HOLDINGS CORP FINL|"
            r"CREDIT|LENDING|INVESTMENT|ASSET MANAGEMENT|EXCHANGE|NASDAQ INC|CME GROUP|S&P GLOBAL|MOODYS|BLACKSTONE|KKR|APOLLO"),
    ("醫療", r"PHARMA|THERAPEUT|BIO|HEALTH|MEDICAL|MEDTRONIC|JOHNSON & JOHNSON|JOHNSON&JOHNSON|PFIZER|MERCK|ABBVIE|ABBOTT|LILLY|AMGEN|GILEAD|BRISTOL|"
            r"UNITEDHEALTH|CVS|THERMO FISHER|DANAHER|SURGICAL|GENOMIC|ONCOLOGY|DIAGNOSTIC|LABORATOR|HOSPITAL|CARE\b|VERTEX|REGENERON|MODERNA|ELI LILLY|HUMANA|CIGNA|ANTHEM|ELEVANCE"),
    ("能源", r"EXXON|CHEVRON|CONOCO|PETROL|\bOIL\b|\bGAS\b|ENERGY|SCHLUMBERGER|HALLIBURTON|BAKER HUGHES|OCCIDENTAL|PIONEER NAT|DEVON|MARATHON|VALERO|"
            r"PHILLIPS 66|KINDER MORGAN|WILLIAMS COS|EOG|HESS|APACHE|ANADARKO|MIDSTREAM|PIPELINE|DRILLING|EXPLORATION|RESOURCES"),
    ("公用事業", r"UTILIT|ELECTRIC|\bPOWER\b|EDISON|DUKE ENERGY|SOUTHERN CO|NEXTERA|DOMINION|EXELON|WATER WORKS|AMERICAN WTR"),
    ("房地產", r"REIT|REALTY|PROPERTIES|PROPERTY|REAL ESTATE|AMERICAN TOWER|PROLOGIS|EQUINIX|SIMON PPTY|PUBLIC STORAGE|\bTOWER\b"),
    ("原物料", r"CHEMICAL|STEEL|MINING|\bMNG\b|GOLD|COPPER|ALUMIN|METAL|MATERIAL|PAPER|DOW INC|DUPONT|LINDE|FREEPORT|NEWMONT|NUCOR|MOSAIC|NUTRIEN|FERTILIZ|LITHIUM|SHERWIN"),
    ("工業", r"BOEING|LOCKHEED|RAYTHEON|GENERAL ELECTRIC|HONEYWELL|CATERPILLAR|DEERE|3M|UNION PAC|UNITED PARCEL|FEDEX|NORTHROP|GENERAL DYNAMICS|"
            r"AIRLINES|AIR LINES|RAILWAY|RAILROAD|AEROSPACE|DEFENSE|INDUSTR|MACHINE|EQUIPMENT|CONSTRUCTION|ENGINEERING|LOGISTICS|TRANSPORT|WASTE|EATON|EMERSON|ILLINOIS TOOL|UBER"),
    # 原本的「消費」拆成兩類（2026-11-26，和 SIC 對照表一致）：日用品、食品飲料、菸草、超市與量販 → 必需；其餘 → 非必需
    ("必需消費", r"WALMART|WAL-MART|WAL MART|COSTCO|PROCTER|COCA|PEPSI|PHILIP MORRIS|ALTRIA|MONDELEZ|KRAFT|FOODS|FOOD|BEVERAGE|COLGATE|KIMBERLY|ESTEE|KROGER|SYSCO|DOLLAR"),
    ("非必需消費", r"AMAZON|TESLA|HOME DEPOT|MCDONALD|NIKE|STARBUCKS|LOWES|TARGET|ALIBABA|BOOKING|GENERAL MOTORS|FORD MTR|FORD MOTOR|RETAIL|STORES|RESTAURANT|HOTEL|"
              r"RESORTS|CASINO|APPAREL|AUTO|MOTORS|BRANDS|TJX|EBAY|CHIPOTLE|MARRIOTT|HILTON|CRUISE|LULULEMON|ROSS STORES|BEST BUY"),
]
_SECTOR_RE = [(s, re.compile(p)) for s, p in SECTOR_RULES]
SECTORS = ["ETF／基金", "科技", "通訊與網路媒體", "非必需消費", "必需消費", "醫療", "金融", "工業", "能源", "原物料", "公用事業", "房地產", "未分類"]
TECH = ("科技", "通訊與網路媒體")      # 「科技股」＝科技＋通訊與網路媒體（Alphabet、Meta、Netflix 在後者）
CLASSIFIER = None                     # gfd/sic.py 的 Classifier；analyze() 讀完所有申報後建（沒有 SIC 快取時只剩關鍵字）


def keyword_sector(name, cls=""):
    """舊的名稱關鍵字粗分（對不到 SIC 時才用）。"""
    u = f"{name or ''} {cls or ''}".upper()
    for s, rx in _SECTOR_RE:
        if rx.search(u):
            return s
    return "未分類"


def sector_of(name, cls="", cusip=None):
    """產業：ETF 關鍵字 → SIC 覆寫表 → SIC 代碼 → 名稱關鍵字 → 未分類（見 gfd/sic.py）。CLASSIFIER 還沒建時只用關鍵字。"""
    return CLASSIFIER.sector(name, cls, cusip) if CLASSIFIER is not None else keyword_sector(name, cls)


def build_classifier(stocks, raw=RAW):
    """所有年度股票部位 → 設定 CLASSIFIER（SIC 快取在 raw 的上一層 sic/）。回傳分類器。"""
    global CLASSIFIER
    from . import sic as SIC
    CLASSIFIER = SIC.Classifier(SIC.groups_from_stock(stocks), pathlib.Path(raw).parent / "sic")
    return CLASSIFIER


def sector_weights(st):
    """股票部位 dict → [dict(sector, value, weight)]（依 SECTORS 順序；權重＝÷ 股票部位市值）。"""
    eq = sum(v["value"] for v in st.values())
    sec = {}
    for k, v in st.items():
        s = sector_of(v["name"], v.get("cls", ""), v.get("cusip") or k)
        sec[s] = sec.get(s, 0.0) + v["value"]
    return [dict(sector=s, value=sec[s], weight=sec[s] / eq if eq else None) for s in SECTORS if s in sec]


def positions(rows):
    """持股列（同一 CUSIP 可能分好幾列：不同經理人／投資裁量）→ {(cusip, kind): dict(name, cls, value, shares)}。"""
    out = {}
    for r in rows:   # 鍵用 CUSIP 前 8 碼（第 9 碼是檢查碼；Elliott 2001–2011 只申報 8 碼），顯示用第一次看到的完整 CUSIP
        k = (r["cusip"][:8], r["kind"] if r["kind"] in ("PUT", "CALL") else ("PRN" if r["kind"] == "PRN" else "SH"))
        p = out.setdefault(k, dict(name=" ".join((r["name"] or "").split()), cls=r["cls"], cusip=r["cusip"], value=0.0, shares=0.0))
        if len(r["cusip"]) > len(p["cusip"]):
            p["cusip"] = r["cusip"]
        p["value"] += r["value"]
        p["shares"] += r["shares"]
    return out


def _stock(pos):
    """股票與債券部位（不含選擇權），只留市值 > 0 的。"""
    return {k[0] + ("" if k[1] == "SH" else ":" + k[1]): v for k, v in pos.items() if k[1] not in ("PUT", "CALL") and v["value"] > 0}


def year_summary(parsed, meta, sectors=True):
    """sectors＝False：產業先留空（analyze 讀完所有申報、建好 SIC 分類器後再補）。"""
    pos = positions(parsed["rows"])
    st = _stock(pos)
    eq = sum(v["value"] for v in st.values())
    opt = sum(v["value"] for k, v in pos.items() if k[1] in ("PUT", "CALL"))
    top = sorted(st.items(), key=lambda kv: -kv[1]["value"])[:TOPN]
    total = parsed["sum_total"]
    return dict(year=meta["year"], report=meta["report"], filed=meta["filed"], acc=meta["acc"], cik=meta["cik"], not_q4=meta.get("not_q4", False),
                fmt=parsed["fmt"], unit=parsed["unit"], unit_fixed=parsed["unit_fixed"], confidential=parsed.get("confidential", False), total=total, declared_total=parsed["declared_total"],
                check=(round(total / parsed["declared_total"] - 1, 6) if parsed["declared_total"] else None),
                n_rows=parsed["n_rows"], entries=parsed["entries"], n_pos=len(st), equity=eq, options=opt,
                top10=[dict(cusip=v["cusip"], name=v["name"], value=v["value"], weight=v["value"] / eq if eq else None) for k, v in top],
                top10_weight=sum(v["value"] for _, v in top) / eq if eq else None,
                sectors=sector_weights(st) if sectors else None)


def _price(v):
    return v["value"] / v["shares"] if v["shares"] > 0 else None


def split_factors(prev_by_inst, cur_by_inst):
    """同一個 CUSIP 跨機構的每股市值比與股數比 → {cusip: k}（只放 ≥3 家可判斷的；其餘交給 _holder_split）。
    也回傳每股市值比中位數 {cusip: r}。"""
    ratios, prices = {}, {}
    for key, cur in cur_by_inst.items():
        prev = prev_by_inst.get(key)
        if prev is None:
            continue
        for c, v in cur.items():
            p = prev.get(c)
            if p is None or ":" in c or not (v["shares"] > 0 and p["shares"] > 0):
                continue
            ratios.setdefault(c, []).append(v["shares"] / p["shares"])
            pr0, pr1 = _price(p), _price(v)
            if pr0 and pr1:
                prices.setdefault(c, []).append(pr1 / pr0)
    r_med = {c: statistics.median(x) for c, x in prices.items()}
    ks = {}
    for c, s in ratios.items():
        if len(s) < 3 or c not in r_med:
            continue
        sm = statistics.median(s)
        for k in SPLITS + tuple(1 / x for x in SPLITS):
            if abs(sm / k - 1) <= 0.15 and 0.3 <= r_med[c] * k <= 3.0:
                ks[c] = k
                break
    return ks, r_med


def _holder_split(s, r):
    for k in SPLITS + tuple(1 / x for x in SPLITS):
        if abs(s / k - 1) <= 0.03 and r is not None and 0.3 <= r * k <= 3.0:
            return k
    return 1.0


# 分割判定（2026-11-23 第二次驗收退回後重寫）。原本 diff_year 直接套跨機構 split_factors 的倍數（2024 NVIDIA 判 5 倍、META 1/2、Cisco 1/3），
# 第一次修正改用「這一家股數比 ±3% 貼近倍數」，又因候選倍數太多而大量錯配（META 2022 判 8 倍、隨機抽 15 筆 14 筆那年根本沒分割），
# 也漏掉 NVIDIA 2021、Walmart 2024、Broadcom 2024 等真分割。現在：
#   (1) 已知分割表 SPLIT_TABLE（寫死，每筆附出處）：表內的股票，生效日落在兩期申報之間就對所有持有者套用該倍數（同一段有兩次就相乘）；
#       那段期間表內沒有分割 → 倍數 1；但跨持有者每股市值比中位數 ≤ 0.6（可能是漏列的分割）→ 不確定（倍數 1 的列＝確認不是分割，不套保險）。分割時換 CUSIP 的（Lam Research、Arista、Super Micro 2024）把新 CUSIP 併回舊 CUSIP（split_alias）。
#   (2) 不在表內：一律不指定倍數（2026-11-23 裁示；股數比湊整數倍的規則在大跌年會把逢低加碼誤判成分割）。
#   (3) 不在表內、但「像分割」→ kind＝unsure（分割倍數不確定，不算買賣、不進共同加減碼與換手）：≥ 3 家持有、股數比中位數 ≥ 1.8（合股 ≤ 0.55）、
#       每股市值比 ≤ 0.75（合股 ≥ 1.33）、中位數 × 每股市值比（市值變化）在 0.5～2（市值連續）、拆股前每股 ≥ 30 美元（合股前 < 10）、
#       而且集中：有某個常見倍數 k（SPLIT_COMMON_K）使 ≥ 60% 持有者的股數比在 k 的 ±8% 內。其他一律照一般買賣算（大跌年逢低加碼要算進去）。
SPLIT_FWD_MIN_PRICE = 30.0
SPLIT_REV_MAX_PRICE = 10.0
SPLIT_FWD_MAX_R = 0.75     # 拆股後每股市值一定變小：比 > 0.75（例：Abbott 2024 是 1.03）不當成拆股
SPLIT_REV_MIN_R = 1.33     # 合股後每股市值一定變大
SPLIT_UNSURE_MED = 1.8      # 表外標「分割不確定」：股數比中位數 ≥ 1.8（合股 ≤ 0.55）
SPLIT_UNSURE_MED_REV = 0.55
SPLIT_TABLE_GUARD_R = 0.6  # 表內股票的保險門檻（見 split_plan）
SPLIT_NET_R = 0.35         # 表外全域防漏網：每股市值比中位數 ≤ 0.35、股數比中位數 ≥ 2.5
SPLIT_NET_MED = 2.5
SPLIT_NET_BAND = (0.5, 2.5)
SPLIT_COMMON_K = (1.5, 2, 3, 4, 5, 6, 8, 10, 15, 20, 25, 50)
SPLIT_CONC_TOL = 0.08
SPLIT_CONC_SHARE = 0.6
SPLIT_MIN_HOLDERS = 3
SPLIT_BAND_YEAR = (0.5, 2.0)
SPLIT_BAND_QUARTER = (0.5, 2.0)

# 已知分割表（2026-11-23 以一般網頁查證；出處等級 high＝公司新聞稿／投資人關係頁或其 8-K 附件，medium＝主要財經媒體）。
# 欄位：CUSIP 前 8 碼、代號、生效日（分割後第一個交易日或股票股利發放日，落在兩期申報期間之間才套用）、倍數、出處、等級、分割後的新 CUSIP 前 8 碼。
# 查不到出處的不寫進來（例：Super Micro 2026 出現的 86800U50）。
SPLIT_TABLE = [
    ("67066G10", "NVDA", "2006-04-06", 2, "https://www.sec.gov/Archives/edgar/data/0001045810/000104581006000010/pressrelease.htm", "high", None),
    ("67066G10", "NVDA", "2007-09-10", 1.5, "https://www.sec.gov/Archives/edgar/data/1045810/000104581007000042/exhibit.htm", "high", None),
    ("67066G10", "NVDA", "2021-07-20", 4, "https://nvidianews.nvidia.com/news/nvidia-announces-four-for-one-stock-split-pending-stockholder-approval-at-annual-meeting-set-for-june-3", "high", None),
    ("67066G10", "NVDA", "2024-06-10", 10, "https://www.nasdaq.com/articles/nvidia-has-split-its-stock-480-1-2000-heres-when-expect-next-stock-split", "medium", None),
    ("03783310", "AAPL", "2005-02-28", 2, "https://www.fool.com/investing/how-to-invest/stocks/stock-split/apple-history", "medium", None),
    ("03783310", "AAPL", "2014-06-09", 7, "https://www.apple.com/newsroom/2014/04/23Apple-Expands-Capital-Return-Program-to-Over-130-Billion/", "high", None),
    ("03783310", "AAPL", "2020-08-31", 4, "https://www.apple.com/newsroom/2020/07/apple-reports-third-quarter-results/", "high", None),
    ("88160R10", "TSLA", "2020-08-31", 5, "https://ir.tesla.com/press-release/tesla-announces-five-one-stock-split", "high", None),
    ("88160R10", "TSLA", "2022-08-25", 3, "https://ir.tesla.com/press-release/tesla-announces-three-one-stock-split", "high", None),
    ("02313510", "AMZN", "2022-06-06", 20, "https://www.cnbc.com/2022/03/09/amazon-announces-20-for-1-stock-split-10-billion-buyback.html", "medium", None),
    ("02079K30", "GOOGL", "2022-07-18", 20, "https://fortune.com/2022/02/02/alphabet-20-to-1-stock-split-google-shares-masses-dow-djia/", "medium", None),
    ("02079K10", "GOOG", "2022-07-18", 20, "https://fortune.com/2022/02/02/alphabet-20-to-1-stock-split-google-shares-masses-dow-djia/", "medium", None),
    ("38259P50", "GOOGL", "2014-04-03", 1, "https://www.fool.com/investing/how-to-invest/stocks/stock-split/calendar 2014 年 C 股是另發新股（38259P70），A 股股數不變（倍數 1＝確認不是分割；每股市值腰斬不標不確定）", "medium", None),
    ("93114210", "WMT", "2024-02-26", 3, "https://corporate.walmart.com/news/2024/01/30/walmart-announces-3-for-1-stock-split", "high", None),
    ("11135F10", "AVGO", "2024-07-15", 10, "https://investors.broadcom.com/news-releases/news-release-details/broadcom-inc-announces-second-quarter-fiscal-year-2024-financial", "high", None),
    ("16965610", "CMG", "2024-06-26", 50, "https://ir.chipotle.com/2024-06-26-CHIPOTLE-NYSE-CMG-SHARES-TO-BEGIN-TRADING-ON-A-POST-SPLIT-BASIS-TODAY", "high", None),
    ("46120E60", "ISRG", "2017-10-06", 3, "https://investor.intuitivesurgical.com/news-releases/news-release-details/intuitive-board-directors-approves-three-one-stock-split", "high", None),
    ("46120E60", "ISRG", "2021-10-05", 3, "https://investor.intuitivesurgical.com/news-releases/news-release-details/intuitive-board-directors-approves-three-one-stock-split", "high", None),
    ("17290810", "CTAS", "2024-09-12", 4, "https://www.cintas.com/about/newsroom/details/news/2024/05/02/cintas-board-of-directors-approves-4-for-1-stock-split/", "high", None),
    ("24353710", "DECK", "2024-09-17", 6, "https://www.businesswire.com/news/home/20240913095482/en/Deckers-Brands-Announces-Stockholder-Approval-of-Six-For-One-Forward-Stock-Split-and-Proportionate-Increase-in-Authorized-Common-Stock", "high", None),
    ("67958010", "ODFL", "2010-08-23", 1.5, "https://ir.odfl.com/news-events/press-releases/detail/22/old-dominion-freight-line-declares-three-for-two-stock-split", "high", None),
    ("67958010", "ODFL", "2012-09-07", 1.5, "https://ir.odfl.com/news-events/press-releases/detail/61/old-dominion-freight-line-declares-three-for-two-stock-split", "high", None),
    ("67958010", "ODFL", "2020-03-24", 1.5, "https://www.sec.gov/Archives/edgar/data/878927/000156459020005651/odfl-ex991_6.htm", "high", None),
    ("67958010", "ODFL", "2024-03-28", 2, "https://www.sec.gov/Archives/edgar/data/878927/000095017024016210/odfl-ex99_1.htm", "high", None),
    ("89235610", "TSCO", "2024-12-20", 5, "https://corporate.tractorsupply.com/newsroom/news-releases/news-releases-details/2025/Tractor-Supply-Company-Reports-Fourth-Quarter-and-Fiscal-Year-2024-Financial-Results-Provides-Fiscal-Year-2025-Outlook/default.aspx", "high", None),
    ("21720410", "CPRT", "2017-04-11", 2, "https://www.sec.gov/Archives/edgar/data/0000900075/000090007517000023/cprt03272017ex991.htm", "high", None),
    ("21720410", "CPRT", "2023-08-22", 2, "https://www.businesswire.com/news/home/20230804863446/en", "high", None),
    ("28176E10", "EW", "2010-05-27", 2, "https://www.sec.gov/Archives/edgar/data/0001099800/000110465910019272/a10-7998_1ex99d1.htm", "high", None),
    ("28176E10", "EW", "2015-12-11", 2, "https://www.prnewswire.com/news-releases/edwards-lifesciences-announces-two-for-one-stock-split-300181321.html", "high", None),
    ("28176E10", "EW", "2020-05-29", 3, "https://www.edwards.com/gb/newsroom/news/2020-05-07-edwards-announces-updates-from-annual-meeting", "high", None),
    ("08467070", "BRK.B", "2010-01-21", 50, "https://berkshirehathaway.com/news/2010news.html", "high", None),
    ("65339F10", "NEE", "2020-10-27", 4, "https://www.investor.nexteraenergy.com/news-and-events/news-releases/2020/10-16-2020-194011006", "high", None),
    ("35671D85", "FCX", "2011-02-01", 2, "https://investors.fcx.com/investors/news-releases/news-release-details/2010/FCX-Declares-100-per-Share-Supplemental-Common-Stock-Dividend-and-Two-for-one-Stock-Split/default.aspx", "high", None),
    ("34341210", "FLR", "2008-07-16", 2, "https://www.sec.gov/Archives/edgar/data/0001124198/000110465908031775/a08-13918_1ex99d1.htm", "high", None),
    ("19244610", "CTSH", "2014-03-07", 2, "https://news.cognizant.com/2014-02-05-Cognizant-Reports-Fourth-Quarter-and-Full-Year-2013-Results", "high", None),
    ("20030N10", "CMCSA", "2017-02-17", 2, "https://corporate.comcast.com/news-information/news-feed/comcast-increases-dividend-announces-two-for-one-stock-split-and-expects-to-repurchase-5-billion-of-stock-in-2017", "high", None),
    ("20825C10", "COP", "2005-06-01", 2, "https://www.pr.com/press-release/1274", "medium", None),
    ("76171310", "RAI", "2006-08-14", 2, "https://www.sec.gov/Archives/edgar/data/0001275283/000095014406006928/g02524exv99w1.htm", "high", None),
    ("64110L10", "NFLX", "2015-07-15", 7, "https://www.prnewswire.com/news-releases/netflix-announces-seven-for-one-stock-split-300103305.html", "high", None),
    ("61174X10", "MNST", "2023-03-28", 2, "https://www.nasdaq.com/articles/the-monster-stock-split-stock-nobody-is-talking-about", "medium", None),
    ("61174X10", "MNST", "2026-08-11", 2, "https://seekingalpha.com/pr/20577115-monster-beverage-declares-two-for-one-stock-split", "high", None),
    ("22788C10", "CRWD", "2026-07-02", 4, "https://nasdaq.com/articles/crowdstrike-just-announced-4-1-stock-split-and-robust-results-stock-buy", "medium", None),
    ("14686910", "CVNA", "2026-05-07", 5, "https://press.carvana.com/carvana-board-of-directors-approves-5-for-1-forward-stock-split/", "high", None),
    ("09857L10", "BKNG", "2026-04-06", 25, "https://www.bloomberg.com/news/articles/2026-02-18/after-16-831-jump-booking-splits-one-of-the-priciest-us-stocks", "medium", None),
    ("57636Q10", "MA", "2014-01-22", 10, "https://investor.mastercard.com/investor-news/investor-news-details/2013/MasterCards-Board-of-Directors-Announces-Capital-Actions/default.aspx", "high", None),
    ("92826C83", "V", "2015-03-19", 4, "https://www.fool.com/investing/2016/09/01/mastercards-stock-split-history.aspx", "medium", None),
    ("82509L10", "SHOP", "2022-06-29", 10, "https://www.fool.com/investing/2022/06/29/with-stock-splits-underway-these-2-beaten-down-sto", "medium", None),
    ("25213110", "DXCM", "2022-06-13", 4, "https://www.nasdaq.com/articles/dexcoms-stock-split-is-complete%3A-is-it-time-to-buy", "medium", None),
    ("51280710", "LRCX", "2024-10-03", 10, "https://ca.finance.yahoo.com/news/lam-research-repurchase-10-billion-112740289.html", "medium", "51280730"),
    ("86800U10", "SMCI", "2024-10-01", 10, "https://www.nasdaq.com/articles/wall-streets-newest-artificial-intelligence-ai-stock-split-has-arrived-and-its-following", "medium", "86800U30"),
    ("04041310", "ANET", "2021-11-18", 4, "https://s21.q4cdn.com/861911615/files/doc_news/Arista-Networks-Completes-Four-for-One-Stock-Split-2021.pdf", "high", None),
    ("04041310", "ANET", "2024-12-04", 4, "https://investors.arista.com/Communications/Press-Releases-and-Events/Press-Release-Detail/2024/Arista-Networks-Completes-Four-for-One-Stock-Split-2024-UzV4VbnUJu/default.aspx", "high", "04041320"),
    ("88339J10", "TTD", "2021-06-17", 10, "https://businesswire.com/news/home/20210510005287/en/The-Trade-Desk-Announces-a-Ten-for-One-Stock-Split", "high", None),
    ("22160N10", "CSGP", "2021-06-28", 10, "https://www.businesswire.com/news/home/20210607005206/en", "high", None),
    ("12640810", "CSX", "2021-06-28", 3, "https://www.globenewswire.com/news-release/2021/06/04/2242069/0/en/CSX-Announces-Stock-Split.html", "high", None),
    ("54414710", "LO", "2013-01-15", 3, "https://finance.yahoo.com/news/lorillard-declares-3-1-stock-135447060.html", "medium", None),
    ("88023U10", "TPX", "2020-11-24", 4, "https://investor.tempursealy.com/node/20146", "high", None),
    ("64110L10", "NFLX", "2025-11-17", 10, "https://www.morningstar.com/news/dow-jones/2025103017295/netflix-approves-10-for-1-stock-split", "medium", None),
    ("21720410", "CPRT", "2012-03-28", 2, "https://www.northbaybusinessjournal.com/article/industry-news/copart-announces-two-for-one-stock-split/", "medium", None),
    ("21720410", "CPRT", "2022-11-04", 2, "https://www.tipranks.com/news/the-fly/copart-announces-2-for-1-stock-split", "medium", None),
    ("61174X10", "MNST", "2016-11-10", 3, "https://investors.monsterbevcorp.com/static-files/23d56c94-2518-4f92-8a82-95525568da16", "high", None),
    ("12640810", "CSX", "2006-08-15", 2, "https://www.ttnews.com/articles/csxs-2q-income-jumps-railroad-sets-stock-2-1-split", "medium", None),
    ("12640810", "CSX", "2011-06-15", 3, "https://www.prnewswire.com/news-releases/csx-announces-stock-split-dividend-increase-share-buyback-121245909.html", "high", None),
    ("76171310", "RAI", "2010-11-15", 2, "https://prnewswire.com/news-releases/reynolds-american-advisory-on-dividend-increase-stock-split-and-ceo-retirement-in-2011-105021509.html", "high", None),
    ("76171310", "RAI", "2015-08-31", 2, "https://www.prnewswire.com/news-releases/advisory-strong-operating-performance-drives-rais-2q15-results-300119632.html", "high", None),
    ("19244610", "CTSH", "2007-10-16", 2, "https://news.cognizant.com/pressreleases?item=20142", "high", None),
    ("20030N10", "CMCSA", "2007-02-21", 1.5, "https://cmcsa.gcs-web.com/node/12761", "high", None),
    ("24353710", "DECK", "2010-07-02", 3, "https://www.sec.gov/Archives/edgar/data/910521/000115752310003466/a6309167ex99_1.htm", "high", None),
    ("89235610", "TSCO", "2010-09-02", 2, "https://www.sec.gov/Archives/edgar/data/0000916365/000091636510000017/july292010pressrelease.htm", "high", None),
    ("89235610", "TSCO", "2013-09-27", 2, "https://www.fool.com/investing/general/2013/08/29/tractor-supply-to-split-stock-2-for-1.aspx", "medium", None),
    ("81762P10", "NOW", "2025-12-18", 5, "https://investor.servicenow.com/news/news-details/2025/ServiceNow-Shareholders-Approve-5-for-1-Stock-Split/default.aspx", "high", None),
    ("05675210", "BIDU", "2010-05-12", 10, "https://baidu.gcs-web.com/node/10316/html ADS 比例由 1 ADS＝1 股改成 10 ADS＝1 股（對 ADS 持有者等於 10 拆 1）", "high", None),
    ("54042410", "L", "2006-05-08", 3, "https://ir.loews.com/news-releases/news-release-details/loews-corporation-declares-three-one-split-loews-common-stock", "high", None),
    ("12526910", "CF", "2015-06-17", 5, "https://ir.cfindustries.com/Investors/news/news-details/2015/CF-Industries-Declares-Five-for-One-Stock-Split", "high", None),
    ("40621610", "HAL", "2006-07-17", 2, "https://ir.halliburton.com/node/18111/html", "high", None),
    ("29101110", "EMR", "2006-12-11", 2, "https://ir.emerson.com/sec-filings/all-sec-filings/content/0000950138-06-000830/exh99-1.htm", "high", None),
    ("65410610", "NKE", "2012-12-24", 2, "https://investors.nike.com/investors/news-events-and-reports/investor-news/investor-news-details/2012/NIKE-Inc-Announces-17-Percent-Increase-in-Quarterly-Dividend-and-Two-for-One-Stock-Split1131992/default.aspx", "high", None),
    ("67010020", "NVO", "2014-01-09", 5, "https://www.globenewswire.com/news-release/2013/12/10/595738/0/en/Novo-Nordisk-A-S-Stock-split-information.html", "high", None),
    ("G4776G10", "IR", "2005-09-01", 2, "https://investors.tranetechnologies.com/news-and-events/news-releases/news-release-details/2005/Ingersoll-Rand-Reports-Record-Third-Quarter-Earnings/default.aspx", "high", None),
    ("67066G10", "NVDA", "2001-09-12", 2, "https://www.nvidia.com/content/timeline/time_01.html", "high", None),
    ("48248010", "KLAC", "2026-06-12", 10, "https://www.benzinga.com/node/52389305", "medium", None),
    ("46120210", "INTU", "2026-01-01", 1, "https://stockscan.io/stocks/INTU/stock-split 查無 2026 分割公告，最近一次是 2006-07-07 的 2 拆 1（倍數 1＝確認 2026 不是分割）", "low", None),
    ("45866F10", "ICE", "2016-11-04", 5, "https://ir.theice.com/press/news-details/2016/Intercontinental-Exchange-Announces-Approval-of-5-for-1-Stock-Split/default.aspx", "high", None),
    ("19416210", "CL", "2013-05-15", 2, "https://www.aol.com/news/2013-03-07-colgate-announces-2-for-1-stock-split-and-10-divid.html", "medium", None),
    ("69743510", "PANW", "2022-09-14", 3, "https://capital.com/en-ae/analysis/palo-alto-networks-stock-split", "medium", None),
    ("69743510", "PANW", "2024-12-16", 2, "https://capital.com/en-ae/analysis/palo-alto-networks-stock-split", "medium", None),
    # 2026-11-26（加入波克夏後補其常見持股；一般網頁查證，不連 sec.gov／Yahoo）
    ("19121610", "KO", "2012-08-13", 2, "https://investors.coca-colacompany.com/news-events/press-releases/detail/385/shareowners-of-the-coca-cola-company-approve-two-for-one-stock-split 股權登記 2012-07-27、新股 2012-08-10 發放", "high", None),
    ("02581610", "AXP", "2000-05-11", 3, "https://money.cnn.com/2000/01/24/companies/americanexpress/ 2000-01-24 宣布 3 拆 1，2000-05-11 起以拆後價交易", "medium", None),
]
SPLIT_ALIAS = {e[6]: e[0] for e in SPLIT_TABLE if e[6]}          # 分割時換的新 CUSIP → 舊 CUSIP（併成同一檔）
_SPLIT_BY = {}
for _e in SPLIT_TABLE:
    _SPLIT_BY.setdefault(_e[0], []).append(_e)


def split_alias(st):
    """股票部位 dict 的鍵：分割時換號的新 CUSIP 併回舊 CUSIP（舊的不在才換；顯示用的完整 CUSIP 不動）。就地修改並回傳。"""
    for new, old in SPLIT_ALIAS.items():
        for suf in ("", ":PRN"):
            if new + suf in st and old + suf not in st:
                st[old + suf] = st.pop(new + suf)
    return st


def table_split(c, d0, d1):
    """已知分割表：(在表內嗎, d0 之後到 d1（含）之間的分割倍數乘積)。日期是申報期間（季末）。"""
    es = _SPLIT_BY.get(c[:8])
    if not es:
        return False, 1.0
    k = 1.0
    for e in es:
        if e[2] and d0 < e[2] <= d1:
            k *= e[3]
    return True, k


def _table_event(c, d0, d1):
    """這段期間表內有沒有任何一筆（含倍數 1 的「確認不是分割」）。"""
    return any(e[2] and d0 < e[2] <= d1 for e in _SPLIT_BY.get(c[:8], ()))


def split_plan(prev_by_inst, cur_by_inst, band=SPLIT_BAND_YEAR, periods=None):
    """{機構: {cusip: k（分割倍數）或 None（分割不確定）}}；沒列到的＝倍數 1。periods＝{機構: (前一期申報期間, 這一期申報期間)}（查分割表用）。
    也回傳 split_factors 的 (ks, r_med)（舊口徑，只留著給 diff_year 的舊路徑與報表）。"""
    ks, r_med = split_factors(prev_by_inst, cur_by_inst)
    hold = {}
    for key, cur in cur_by_inst.items():
        prev = prev_by_inst.get(key) or {}
        for c, v in cur.items():
            p = prev.get(c)
            if p is None or ":" in c or not (v["shares"] > 0 and p["shares"] > 0):
                continue
            hold.setdefault(c, []).append((key, v["shares"] / p["shares"], _price(p)))
    plan = {}
    for c, hs in hold.items():
        if c[:8] in _SPLIT_BY and periods:
            # 保險（2026-11-23 驗收）：表上這段倍數 1、但看起來像漏列的拆股 → 不確定（條件見下）
            p0s = [x[2] for x in hs if x[2]]
            p0, r = (statistics.median(p0s) if p0s else None), r_med.get(c)
            m = statistics.median(x[1] for x in hs)
            # 保險只在「像漏列的拆股」時：每股市值比中位數 ≤ 0.6、股數比中位數 ≥ 1.8、市值連續（中位數 × 價比 0.5～2.5）（NVDA 2022、AAPL 2008 這種大跌照一般買賣）
            guard = r is not None and r <= SPLIT_TABLE_GUARD_R and m >= SPLIT_UNSURE_MED and SPLIT_NET_BAND[0] <= m * r <= SPLIT_NET_BAND[1]
            for key, s, _ in hs:
                if key in periods:
                    _, k = table_split(c, *periods[key])
                    if k != 1.0:
                        plan.setdefault(key, {})[c] = k
                    elif guard and not _table_event(c, *periods[key]):
                        plan.setdefault(key, {})[c] = None
            continue
        # 表外：一律不指定倍數。只有「像分割」才標 unsure：≥ 3 家持有、股數比中位數 ≥ 1.8（合股 ≤ 0.55）、
        # 中位數 × 每股市值比（＝市值變化）在 0.5～2（市值連續，像分割而不是逢低大買）、拆股前每股 ≥ 30（合股 < 10）
        if len(hs) < SPLIT_MIN_HOLDERS:
            continue
        p0s = [x[2] for x in hs if x[2]]
        p0, r = (statistics.median(p0s) if p0s else None), r_med.get(c)
        if p0 is None or r is None:
            continue
        m = statistics.median(s for _, s, _ in hs)
        # 全域防漏網：每股市值比中位數 ≤ 0.35（約 ≥ 3 拆 1 的訊號）、股數比中位數 ≥ 2.5、市值連續（0.5～2.5）→ 不確定（不看集中）
        if r <= SPLIT_NET_R and m >= SPLIT_NET_MED and SPLIT_NET_BAND[0] <= m * r <= SPLIT_NET_BAND[1]:
            for key, s, _ in hs:
                plan.setdefault(key, {})[c] = None
            continue
        fwd = m >= SPLIT_UNSURE_MED and p0 >= SPLIT_FWD_MIN_PRICE
        rev = m <= SPLIT_UNSURE_MED_REV and p0 < SPLIT_REV_MAX_PRICE
        fwd = fwd and r <= SPLIT_FWD_MAX_R          # 每股市值比也要像分割（≤ 0.75；合股 ≥ 1.33）：股價沒動、各家同時加倍不算
        rev = rev and r >= SPLIT_REV_MIN_R
        # 集中：存在常見分割倍數 k，使 ≥ 60% 的持有者股數比在 k 的 ±8% 內（大跌年各家加碼的股數比很分散，例 META 2022、Adobe 2024）
        ks_ = SPLIT_COMMON_K if fwd else tuple(1 / x for x in SPLIT_COMMON_K)
        if (fwd or rev) and not any(sum(abs(s / k - 1) <= SPLIT_CONC_TOL for _, s, _ in hs) >= SPLIT_CONC_SHARE * len(hs) for k in ks_):
            fwd = rev = False
        if (fwd or rev) and band[0] <= m * r <= band[1]:
            for key, s, _ in hs:
                plan.setdefault(key, {})[c] = None
    return plan, ks, r_med


def diff_year(prev, cur, ks, r_med, plan=None):
    """一家機構相鄰兩年 → 每檔變化 [dict(cusip, name, kind=new/exit/add/cut/hold/unsure, delta（美元）, ratio, split)]。
    plan＝split_plan() 給這一家的 {cusip: k 或 None}；給了就只用它（None＝分割不確定 → unsure、delta 0）；沒給＝舊口徑（ks／_holder_split）。"""
    out = []
    for c in set(prev) | set(cur):
        p, v = prev.get(c), cur.get(c)
        if p is None:
            out.append(dict(key=c, cusip=v.get("cusip", c), name=v["name"], kind="new", delta=v["value"], value=v["value"], prev_value=0.0, ratio=None, split=1.0))
            continue
        if v is None:
            out.append(dict(key=c, cusip=p.get("cusip", c), name=p["name"], kind="exit", delta=-p["value"], value=0.0, prev_value=p["value"], ratio=None, split=1.0))
            continue
        if not (p["shares"] > 0 and v["shares"] > 0):
            continue
        s = v["shares"] / p["shares"]
        if plan is not None:
            k = plan.get(c, 1.0) if ":" not in c else 1.0
            if k is None:
                out.append(dict(key=c, cusip=v.get("cusip", c), name=v["name"], kind="unsure", delta=0.0, value=v["value"], prev_value=p["value"], ratio=s, split=1.0))
                continue
        else:
            k = ks.get(c) or (_holder_split(s, r_med.get(c)) if ":" not in c else 1.0)
        adj = s / k
        delta = (v["shares"] - p["shares"] * k) * (v["value"] / v["shares"])
        # 防呆：單一列的每股市值異常（例：Citadel 2010 認股權證，股數與市值欄位不成比例）會讓「股數變化 × 今年每股市值」
        # 爆成兆元；超過兩年市值較大者 3 倍時，改用市值差（不再用股數口徑）
        if abs(delta) > 3 * max(v["value"], p["value"]):
            delta = v["value"] - p["value"]
        kind = "add" if adj >= 1 + ADD_MIN else "cut" if adj <= 1 - ADD_MIN else "hold"
        out.append(dict(key=c, cusip=v.get("cusip", c), name=v["name"], kind=kind, delta=delta, value=v["value"], prev_value=p["value"], ratio=adj, split=k))
    return out


def _brief(d):
    return dict(cusip=d["cusip"], name=d["name"], delta=d["delta"], value=d["value"], prev_value=d["prev_value"],
                ratio=d["ratio"], split=d["split"] if d["split"] != 1.0 else None)


def changes_top(diffs):
    # 金額並列時用 CUSIP 鍵排（diffs 來自 set，沒有固定次序；2026-11-17 起排序穩定，每次重算同一份輸入結果位元組相同）
    by = lambda kind, key: [_brief(d) for d in sorted((d for d in diffs if d["kind"] == kind), key=lambda d: (key(d), d["key"]))[:CHG_N]]   # noqa: E731
    return dict(new=by("new", lambda d: -d["value"]), exit=by("exit", lambda d: -d["prev_value"]),
                add=by("add", lambda d: -d["delta"]), cut=by("cut", lambda d: d["delta"]),
                n_new=sum(d["kind"] == "new" for d in diffs), n_exit=sum(d["kind"] == "exit" for d in diffs),
                n_add=sum(d["kind"] == "add" for d in diffs), n_cut=sum(d["kind"] == "cut" for d in diffs),
                splits=sum(1 for d in diffs if d["split"] != 1.0), n_unsure=sum(d["kind"] == "unsure" for d in diffs))


def common_moves(diffs_by_inst, labels):
    """同一年各機構的變化 → 共同加碼／共同減碼（≥ COMMON_MIN 家、每家金額 ≥ ADD_USD_MIN）。"""
    adds, cuts, names = {}, {}, {}
    for key, diffs in diffs_by_inst.items():
        for d in diffs:
            c = d.get("key", d["cusip"])
            if ":" in c:
                continue
            names.setdefault(c, (d["name"], d["cusip"]))
            if d["kind"] in ("new", "add") and d["delta"] >= ADD_USD_MIN:
                adds.setdefault(c, []).append((labels[key], d["delta"], d["kind"]))
            elif d["kind"] in ("exit", "cut") and -d["delta"] >= ADD_USD_MIN:
                cuts.setdefault(c, []).append((labels[key], d["delta"], d["kind"]))

    def pack(m):
        rows = [dict(cusip=names[c][1], name=names[c][0], n=len(v), usd=sum(x[1] for x in v), sector=sector_of(names[c][0], "", names[c][1]),
                     who=[dict(inst=x[0], usd=x[1], kind=x[2]) for x in sorted(v, key=lambda x: (-abs(x[1]), x[0]))])
                for c, v in m.items() if len(v) >= COMMON_MIN]
        return sorted(rows, key=lambda r: (-r["n"], -abs(r["usd"]), r["cusip"]))
    return pack(adds), pack(cuts)


def known_cusips(raw):
    """快取裡所有 XML 資訊表出現過的 9 碼 CUSIP（檢查碼正確）：舊格式 8 位純數字要不要補前導 0 的參考。"""
    out = set()
    d = raw / "filings"
    for f in sorted(d.rglob("*.txt.gz")) if d.exists() else []:
        t = gzip.decompress(f.read_bytes()).decode("utf-8", "replace")
        out.update(c for c in re.findall(r"<(?:\w+:)?cusip>\s*([0-9A-Za-z]{9})\s*<", t) if cusip_ok(c.upper()))
    return frozenset(c.upper() for c in out)


def analyze(raw=RAW, out=OUT, log=print, write=True, keep=None):
    """只讀快取 → 年度整理、跨機構共同加碼 → site.json＋CSV。
    keep：給 dict 就把中間結果（每家每年的股票部位 stock、和前一年的逐檔變化 diffs、known CUSIP）放進去（機構檔案 gfd/inst13f_profiles.py 用；不影響輸出）。"""
    labels = {i["key"]: i["label"] for i in INSTITUTIONS}
    per_inst, coverage, stock = {}, [], {}
    known = known_cusips(raw)
    for inst in INSTITUTIONS:
        picks, names = picks_for(inst, raw)
        years, cov = [], []
        for y, r in sorted(picks.items()):
            p = _filing_path(raw, r["cik"], r["acc"])
            meta = dict(r, year=y)
            if not p.exists():
                cov.append(dict(year=y, status="未抓", why="快取沒有這份申報（跑 --refresh）", acc=r["acc"]))
                continue
            text = gzip.decompress(p.read_bytes()).decode("utf-8", "replace")
            try:
                parsed = parse_filing(text, r["filed"], known)
            except ET.ParseError as e:
                cov.append(dict(year=y, status="略過", why=f"XML 解析失敗：{e}", acc=r["acc"]))
                continue
            if not parsed["ok"]:
                cov.append(dict(year=y, status="略過", why=parsed["why"], acc=r["acc"], fmt=parsed["fmt"]))
                continue
            amd = merge_amendments(parsed, inst, raw, r, known) if parsed.get("confidential") else []
            s = year_summary(parsed, meta, sectors=False)
            if amd:
                s["amend"] = amd
            years.append(s)
            pos_y = positions(parsed["rows"])
            stock[(inst["key"], y)] = split_alias(_stock(pos_y))
            if keep is not None:      # 2026-11-26：選擇權部位（機構檔案的持股瀏覽器用；不影響輸出）
                keep.setdefault("opts", {})[(inst["key"], y)] = {k: v for k, v in pos_y.items() if k[1] in ("PUT", "CALL") and v["value"] > 0}
            note = "；".join(x for x in ("不是第 4 季（取當年最後一份）" if r.get("not_q4") else "", "單位依每股市值修正" if parsed["unit_fixed"] else "", "部分持股以機密方式另報，公開表不完整" if parsed.get("confidential") else "",
                                         "寬鬆模式解析（8 碼、選擇權或缺前導 0 的 CUSIP）" if parsed["fmt"] == "text-loose" else "",
                                         "多列接續模式解析（同一檔股票分很多列、只有第一列有 CUSIP）" if parsed["fmt"] == "text-multi" else "",
                                         amend_note(amd),
                                         f"和封面總值差 {100 * s['check']:+.2f}%" if s["check"] is not None and abs(s["check"]) > 0.005 else "") if x)
            cov.append(dict(year=y, status="有", why=note, acc=r["acc"], fmt=parsed["fmt"]))
        per_inst[inst["key"]] = dict(years=years, coverage=cov, names=names)
        coverage.append(dict(key=inst["key"], label=inst["label"], rows=cov))
        log(f"[inst13f] {inst['label']}：{sum(c['status'] == '有' for c in cov)} 年可用、{sum(c['status'] != '有' for c in cov)} 年略過或未抓")
    # 2026-11-26：所有申報讀完才建 SIC 分類器（同一 CUSIP6 不同年份的名稱寫法互通），再補每年的產業
    build_classifier(stock.values(), raw)
    for inst in INSTITUTIONS:
        for s in per_inst[inst["key"]]["years"]:
            s["sectors"] = sector_weights(stock[(inst["key"], s["year"])])
    all_years = sorted({y for (_, y) in stock})
    common, part = [], {}
    for y in all_years:
        prev_by = {k: stock[(k, y - 1)] for k in labels if (k, y - 1) in stock and (k, y) in stock}
        cur_by = {k: stock[(k, y)] for k in prev_by}
        if not cur_by:
            continue
        rep = lambda k, yy: next(s["report"] for s in per_inst[k]["years"] if s["year"] == yy)   # noqa: E731
        plan, ks, r_med = split_plan(prev_by, cur_by, periods={k: (rep(k, y - 1), rep(k, y)) for k in cur_by})
        diffs = {k: diff_year(prev_by[k], cur_by[k], ks, r_med, plan.get(k, {})) for k in cur_by}
        if keep is not None:
            keep.setdefault("diffs", {}).update({(k, y): d for k, d in diffs.items()})
        for k, d in diffs.items():
            ys = next(s for s in per_inst[k]["years"] if s["year"] == y)
            ys["changes"] = dict(changes_top(d), vs=y - 1)
        adds, cuts = common_moves(diffs, labels)
        part[y] = {lab: [sum(any(w["inst"] == lab for w in t["who"]) for t in adds), sum(any(w["inst"] == lab for w in t["who"]) for t in cuts)]
                   for lab in (labels[k] for k in cur_by)}
        nq = sorted({next(s["report"] for s in per_inst[k]["years"] if s["year"] == y) for k in cur_by})
        common.append(dict(year=y, n_inst=len(cur_by), insts=[labels[k] for k in cur_by], adds=adds[:15], cuts=cuts[:10],
                           not_q4=any(not r.endswith("-12-31") for r in nq), report=nq[-1],
                           n_adds=len(adds), n_cuts=len(cuts),
                           n_unsure=sum(sum(x["kind"] == "unsure" for x in d) for d in diffs.values()),        # 2026-11-23：分割不確定（不算買賣）的逐檔筆數
                           n_split=sum(sum(x["split"] != 1.0 for x in d) for d in diffs.values())))
    fs = raw / "fetch_status.json"
    site = dict(version=VERSION, built=dt.date.today().isoformat(), limits=LIMITS,
                fetch=json.loads(fs.read_text(encoding="utf-8")) if fs.exists() else None,
                rules=dict(add_min=ADD_MIN, add_usd_min=ADD_USD_MIN, common_min=COMMON_MIN, value_tol=VALUE_TOL, dollar_from=DOLLAR_UNIT_FROM),
                institutions=[dict(key=i["key"], label=i["label"], style=i["style"], ciks=[dict(cik=c, name=n, found=per_inst[i["key"]]["names"].get(c)) for c, n in i["ciks"]],
                                   years=per_inst[i["key"]]["years"], coverage=per_inst[i["key"]]["coverage"]) for i in INSTITUTIONS],
                common=common)
    site["summary"] = summarize(site, part)        # 2026-11-17：20 年總表（加在最後，前面的鍵位元組不變；CSV 不變）
    from . import sic as SIC
    site["sector_basis"] = dict(text=SIC.BASIS, has_sic=CLASSIFIER.has_sic, version=SIC.VERSION,       # 2026-11-26：產業分類依據
                                stats=SIC.stats(CLASSIFIER, SIC.groups_from_stock(stock.values())))
    site["focus"] = load_focus()                   # 2026-11-26：機構檔案分頁預設顯示的機構（settings/inst_focus.toml）
    if keep is not None:
        keep.update(stock=stock, known=known)
        keep.setdefault("diffs", {})
        keep.setdefault("opts", {})
    if write:
        write_outputs(site, out)
    return site


# ───────────────────────── 20 年總表（2026-11-17） ─────────────────────────
SUM_TARGETS = (2006, 2010, 2015, 2020, 2025)   # 總表的欄：這幾年（沒有就用 ±SUM_NEAR 年內最接近的年底申報，同樣近取較早的）
SUM_NEAR = 2
SUM_TOP_YEARS = 3                              # 每家列出參與「集體減碼／加碼」檔數最多的 3 年
SUM_RULES = [
    f"總市值與檔數：{'、'.join(map(str, SUM_TARGETS))} 年底的申報；那年沒有就用前後 {SUM_NEAR} 年內最接近的年底申報（格子裡標實際年份），再沒有就空白。不用非第 4 季的申報。",
    "產業重心：前 10 大持股的產業（SEC SIC 代碼；對不到的用公司名稱關鍵字），只看分得出產業的部分，依市值占比由大到小取到過半（最多 2 個）；另標前 10 大裡「未分類」的市值比例。",
    f"集體減碼年／加碼年：那一年這家參與了幾檔「≥ {COMMON_MIN} 家同時減碼（加碼）」的標的（每家金額 ≥ 500 萬美元、股數變化 ≥ 10%），取檔數最多的 {SUM_TOP_YEARS} 年；只算年底比年底。近年持股檔數多，近年比較容易排在前面。",
    "逐年圖：每年「≥ 3 家同時加碼」與「≥ 3 家同時減碼」的檔數。有資料的機構數與持股檔數逐年變多，所以檔數本身會變大；看同一年兩條線誰高（減碼多於加碼＝集體轉向減碼）。",
]


def _pick_year(ys, target, used):
    c = sorted((abs(y - target), y) for y in ys if abs(y - target) <= SUM_NEAR and y not in used)
    return c[0][1] if c else None


def _focus(top10):
    """前 10 大 → (產業重心字串, 未分類占比)。"""
    sec = {}
    for t in top10:
        k = sector_of(t["name"], "", t.get("cusip"))
        sec[k] = sec.get(k, 0.0) + (t["value"] or 0.0)
    tot = sum(sec.values())
    unc = sec.pop("未分類", 0.0)
    cls = sum(sec.values())
    out, cum = [], 0.0
    for k, v in sorted(sec.items(), key=lambda kv: (-kv[1], SECTORS.index(kv[0]))):
        if cum >= 0.5 * cls or len(out) >= 2:
            break
        out.append(k)
        cum += v
    return ("、".join(out) or "全部未分類"), (unc / tot if tot else None)


def summarize(site, part):
    """site（analyze 的結果）＋ part[年][機構]＝[參與共同加碼檔數, 參與共同減碼檔數] → 20 年總表與逐年集體加減碼。"""
    rows = []
    for I in site["institutions"]:
        ys = {s["year"]: s for s in I["years"] if not s["not_q4"]}
        cells, used = [], set()
        for t in SUM_TARGETS:
            y = _pick_year(ys, t, used)
            if y is None:
                cells.append(dict(target=t, year=None))
                continue
            used.add(y)
            s = ys[y]
            cells.append(dict(target=t, year=y, total=s["total"], n_pos=s["n_pos"]))
        have = [c for c in cells if c["year"] is not None]
        f0 = _focus(ys[have[0]["year"]]["top10"]) if have else (None, None)
        f1 = _focus(ys[have[-1]["year"]]["top10"]) if have else (None, None)
        py = [(y, v[I["label"]]) for y, v in sorted(part.items()) if I["label"] in v
              and not next((c["not_q4"] for c in site["common"] if c["year"] == y), False)]
        top = lambda k: [dict(year=y, n=v[k]) for y, v in sorted(py, key=lambda x: (-x[1][k], x[0]))[:SUM_TOP_YEARS] if v[k] > 0]  # noqa: E731
        rows.append(dict(key=I["key"], label=I["label"], cells=cells,
                         first=have[0]["year"] if have else None, last=have[-1]["year"] if have else None,
                         focus_from=f0[0], focus_to=f1[0], unc_from=f0[1], unc_to=f1[1],
                         n_pos_from=have[0]["n_pos"] if have else None, n_pos_to=have[-1]["n_pos"] if have else None,
                         cut_years=top(1), add_years=top(0)))
    yearly = [dict(year=c["year"], n_inst=c["n_inst"], n_adds=c["n_adds"], n_cuts=c["n_cuts"], not_q4=c["not_q4"], report=c["report"])
              for c in site["common"] if c["n_inst"] >= COMMON_MIN]
    return dict(targets=list(SUM_TARGETS), rules=SUM_RULES, rows=rows, yearly=yearly)


def _fmt_usd(v):
    if v is None:
        return "—"
    return f"${v / 1e12:.2f} 兆" if v >= 1e12 else f"${v / 1e9:.1f}B" if v >= 1e9 else f"${v / 1e6:.0f}M"


def markdown_summary(site):
    S = site["summary"]
    L = ["# 大型機構 13F：20 年總表（10 家對沖基金＋波克夏對照）", "", "> " + LIMITS[0], "> " + LIMITS[1], "> " + LIMITS[-1], "",
         "## 每家一列：申報總市值（持股檔數）", ""]
    head = ["機構"] + [str(t) for t in S["targets"]] + ["前 10 大產業重心（未分類比例）", "最大集體減碼年（檔數）", "最大集體加碼年（檔數）"]
    body = []
    for r in S["rows"]:
        cells = [(f"{_fmt_usd(c['total'])}（{c['n_pos']} 檔）" + (f"〔{c['year']}〕" if c["year"] != c["target"] else "")) if c["year"] else "—" for c in r["cells"]]
        foc = "—" if not r["first"] else (f"{r['focus_from']}（{100 * (r['unc_from'] or 0):.0f}%）→ {r['focus_to']}（{100 * (r['unc_to'] or 0):.0f}%）"
                                          f"〔{r['first']}→{r['last']}〕")
        yy = lambda xs: "、".join(f"{x['year']}（{x['n']}）" for x in xs) or "—"  # noqa: E731
        body.append([r["label"]] + cells + [foc, yy(r["cut_years"]), yy(r["add_years"])])
    L += _md_table(head, body)
    L += ["", "## 逐年：≥ 3 家同時加碼／減碼的檔數", ""]
    L += _md_table(["年", "有資料的機構", "同時加碼（檔）", "同時減碼（檔）", "減碼占比", "說明"],
                   [[y["year"], y["n_inst"], y["n_adds"], y["n_cuts"], f"{100 * y['n_cuts'] / (y['n_adds'] + y['n_cuts']):.0f}%" if y["n_adds"] + y["n_cuts"] else "—",
                     "；".join(x for x in ("減碼多於加碼" if y["n_cuts"] > y["n_adds"] else "", f"{y['report']} 比前一年底（不是年底比年底）" if y["not_q4"] else "") if x)]
                    for y in S["yearly"]])
    L += ["", "## 規則與限制", ""] + [f"- {t}" for t in S["rules"] + LIMITS[2:]]
    return "\n".join(L)


def _md_table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    return out + ["| " + " | ".join(str(c).replace("|", "／") for c in row) + " |" for row in rows]


def _csv_text(header, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


CSV_FILES = ("inst13f_years.csv", "inst13f_top10.csv", "inst13f_changes.csv", "inst13f_common.csv", "inst13f_coverage.csv")


def _r(v, d=0):
    return "" if v is None else (round(v, d) if d else int(round(v)))


def write_outputs(site, out):
    out.mkdir(parents=True, exist_ok=True)
    yrs, top, chg, cov = [], [], [], []
    for i in site["institutions"]:
        for s in i["years"]:
            yrs.append([i["label"], s["year"], s["report"], s["filed"], s["acc"], s["fmt"], s["unit"], _r(s["total"]), _r(s["declared_total"]),
                        "" if s["check"] is None else f"{s['check']:.6f}", _r(s["equity"]), _r(s["options"]), s["n_pos"], s["n_rows"],
                        "" if s["top10_weight"] is None else f"{s['top10_weight']:.4f}", "Y" if s["not_q4"] else ""])
            for rank, t in enumerate(s["top10"], 1):
                top.append([i["label"], s["year"], rank, t["cusip"], t["name"], _r(t["value"]), "" if t["weight"] is None else f"{t['weight']:.4f}",
                            sector_of(t["name"], "", t["cusip"])])
            c = s.get("changes")
            if c:
                for kind, zh in (("new", "新增"), ("exit", "出清"), ("add", "加碼"), ("cut", "減碼")):
                    for rank, t in enumerate(c[kind], 1):
                        chg.append([i["label"], s["year"], c["vs"], zh, rank, t["cusip"], t["name"], _r(t["delta"]), _r(t["prev_value"]), _r(t["value"]),
                                    "" if t["ratio"] is None else f"{t['ratio']:.4f}", "" if t["split"] is None else f"{t['split']:g}"])
        for c in i["coverage"]:
            cov.append([i["label"], c["year"], c["status"], c.get("fmt", ""), c["acc"], c["why"]])
    com = []
    for y in site["common"]:
        for side, zh in (("adds", "共同加碼"), ("cuts", "共同減碼")):
            for t in y[side]:
                com.append([y["year"], zh, t["cusip"], t["name"], t["n"], _r(t["usd"]), t["sector"], "；".join(f"{w['inst']} {w['usd'] / 1e6:+.0f}M" for w in t["who"])])
    files = {
        "inst13f_years.csv": _csv_text(["機構", "年", "申報期間", "申報日", "受理號", "格式", "原始單位", "總市值_美元", "封面總值_美元", "對帳差", "股票部位_美元",
                                        "選擇權名目_美元", "持股檔數", "資訊表列數", "前10大權重", "非第4季"], yrs),
        "inst13f_top10.csv": _csv_text(["機構", "年", "名次", "CUSIP", "發行人", "市值_美元", "權重", "產業"], top),
        "inst13f_changes.csv": _csv_text(["機構", "年", "比較年", "類別", "名次", "CUSIP", "發行人", "變化金額_美元", "去年市值_美元", "今年市值_美元",
                                          "分割調整後股數比", "分割倍數"], chg),
        "inst13f_common.csv": _csv_text(["年", "類別", "CUSIP", "發行人", "家數", "合計金額_美元", "產業", "各家"], com),
        "inst13f_coverage.csv": _csv_text(["機構", "年", "狀態", "格式", "受理號", "說明"], cov),
    }
    for name, text in files.items():
        _atomic(out / name, "﻿" + text)
    _atomic(out / "site.json", json.dumps(site, ensure_ascii=False, separators=(",", ":")))


def leak_check(c=None, roots=None):
    """聯絡信箱不得出現在輸出、狀態檔、網頁與 docs/：回傳出現的檔案清單（空＝乾淨）。"""
    c = contact() if c is None else c
    if not c:
        return []
    needle = c.encode("utf-8")
    hits = []
    for root in roots or (OUT, RAW / "fetch_status.json", ROOT / "docs", ROOT / "dashboard.html", ROOT / "dashboard.artifact.html", ROOT / "logs", ROOT / "web", ROOT / "gfd", ROOT / "tests", ROOT / "README.md"):
        files = [root] if root.is_file() else (sorted(x for x in root.rglob("*") if x.is_file()) if root.exists() else [])
        for f in files:
            if f == CONTACT_FILE:
                continue
            try:
                if needle in f.read_bytes():
                    hits.append(str(f))
            except OSError:
                pass
    return hits


def check_ciks(raw=RAW, log=print):
    """快取的 submissions 名稱和常數比對。"""
    bad = []
    for inst in INSTITUTIONS:
        for cik, want in inst["ciks"]:
            name, fl = load_filings(raw, cik)
            n13 = sum(r["form"] == "13F-HR" for r in fl)
            log(f"{inst['label']:<18} CIK {cik}  EDGAR：{name!r}  13F-HR {n13} 份")
            if name is None or name.lower().replace(",", "").replace(".", "") != want.lower().replace(",", "").replace(".", ""):
                bad.append((cik, want, name))
    return bad


# ── 封閉自我測試 ──
def _fake_sub(cik, name, rows):
    return json.dumps(dict(cik=cik, name=name, filings=dict(recent=dict(
        form=[r[0] for r in rows], reportDate=[r[1] for r in rows], filingDate=[r[2] for r in rows], accessionNumber=[r[3] for r in rows]), files=[])))


def _fake_xml(rows, total, entries):
    info = "".join(f"<infoTable><nameOfIssuer>{html.escape(n, quote=False)}</nameOfIssuer><titleOfClass>COM</titleOfClass><cusip>{c}</cusip><value>{v}</value>"
                   f"<shrsOrPrnAmt><sshPrnamt>{s}</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt>{f'<putCall>{pc}</putCall>' if pc else ''}"
                   f"<investmentDiscretion>SOLE</investmentDiscretion></infoTable>" for n, c, v, s, pc in rows)
    return ("<SEC-HEADER>\nFILED AS OF DATE:\t20250214\n</SEC-HEADER>\n<DOCUMENT>\n<TYPE>13F-HR\n<TEXT>\n<XML>\n<?xml version=\"1.0\"?>\n"
            "<edgarSubmission xmlns=\"http://www.sec.gov/edgar/thirteenffiler\"><formData><summaryPage>"
            f"<tableEntryTotal>{entries}</tableEntryTotal><tableValueTotal>{total}</tableValueTotal></summaryPage></formData></edgarSubmission>\n</XML>\n</TEXT>\n</DOCUMENT>\n"
            "<DOCUMENT>\n<TYPE>INFORMATION TABLE\n<TEXT>\n<XML>\n<?xml version=\"1.0\"?>\n"
            f"<ns1:informationTable xmlns:ns1=\"http://www.sec.gov/edgar/document/thirteenf/informationtable\">{info.replace('<', '<ns1:').replace('<ns1:/', '</ns1:')}</ns1:informationTable>\n"
            "</XML>\n</TEXT>\n</DOCUMENT>\n")


def _fake_text(rows, total):
    lines = "\n".join(f"{n:<28}COM       {c[:6]} {c[6:8]} {c[8]}  {v:>10,} {s:>12,} SH        SOLE        {s:,}" for n, c, v, s in rows)
    return ("<DOCUMENT>\n<TYPE>13F-HR\n<TEXT>\nFORM 13F SUMMARY PAGE\nForm 13F Information Table Entry Total:   %d\n"
            "Form 13F Information Table Value Total:   $%s\n(thousands)\n\nNAME OF ISSUER             TITLE     CUSIP        VALUE(x$1000) SHARES\n%s\n</TEXT>\n</DOCUMENT>\n"
            % (len(rows), f"{total:,}", lines))


def _selftest():
    global INSTITUTIONS
    ok = True

    def check(cond, msg):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + msg)
        ok &= bool(cond)

    check(sector_of("RANDOM XYZ CO") == "未分類" and sector_of("BARRICK MNG CORP") == "原物料"
          and all(not (rx.endswith("|") or rx.startswith("|") or "||" in rx) for _, rx in SECTOR_RULES), "產業粗分沒有空的關鍵字（空的會吃掉所有未分類）")
    _w = diff_year({"X:WT": dict(name="W", cusip="X", value=1_000_000.0, shares=5_000_000.0)},
                   {"X:WT": dict(name="W", cusip="X", value=10_000.0, shares=1.0)}, {}, {}, plan={})
    check(len(_w) == 1 and abs(_w[0]["delta"]) <= 3_000_000, f"每股市值異常的列不會爆成兆元（改用市值差）：{_w[0]['delta'] if _w else None}")
    check(cusip_ok("037833100") and cusip_ok("594918104") and cusip_ok("67066G104") and not cusip_ok("037833101"), "CUSIP 檢查碼")
    # 文字格式（千美元）
    t = _fake_text([("APPLE INC", "037833100", 1000, 50000), ("MICROSOFT CORP", "594918104", 3000, 100000)], 4000)
    p = parse_filing(t, "2012-02-14")
    check(p["fmt"] == "text" and p["ok"] and p["n_rows"] == 2 and p["sum_total"] == 4_000_000 and p["declared_total"] == 4_000_000, f"舊文字格式解析與千美元換算 {p['sum_total']}")
    p = parse_filing(_fake_text([("APPLE INC", "037833100", 1000, 50000)], 9999), "2012-02-14")
    check(not p["ok"] and "略過" in p["why"], "舊文字格式對不上封面總值就略過")
    # XML（2023 以後美元；含選擇權列）
    x = _fake_xml([("APPLE INC", "037833100", 20_000_000, 100_000, ""), ("APPLE INC", "037833100", 5_000_000, 25_000, ""),
                   ("NVIDIA CORPORATION", "67066G104", 10_000_000, 80_000, ""), ("NVIDIA CORPORATION", "67066G104", 1_000_000, 8000, "Call")],
                  36_000_000, 4)
    p = parse_filing(x, "2025-02-14")
    check(p["fmt"] == "xml" and p["n_rows"] == 4 and p["sum_total"] == p["declared_total"] == 36_000_000 and p["unit"] == "美元", "XML 解析、美元單位、對上封面總值")
    pos = positions(p["rows"])
    check(pos[("03783310", "SH")]["shares"] == 125_000 and ("67066G10", "CALL") in pos and pos[("03783310", "SH")]["cusip"] == "037833100", "同 CUSIP 多列合併、選擇權分開")
    # 真實舊格式的變體（2026-11-12 對真實申報改進）：(x $1000) 總值、小數市值、8 碼 CUSIP、選擇權替代 CUSIP、市值「-」、固定欄寬黏在一起
    odd = ("<DOCUMENT>\n<TYPE>13F-HR\n<TEXT>\nForm 13F Information Table Entry Total:  5\nForm 13F Information Table Value (x $1000) Total:  $4,000\n"
           "AGILE SOFTWARE CORP DEL          COM               00846X10    1,000     295,614 SHS        DEFINED   01       0        295,614\n"
           "APPLE COMPUTER INC              Option     037833950      1,500.5       25,000           Put    Shared-Defined         1        25,000\n"
           "CORMEDIX INC                 *W EXP 03/24/201 21900C118        -    390,720 SH       DEFINED    01          0    390,720    0\n"
           "AMERICAN INTL GROUP INC      COM              026874107    100045920375 SH       SOLE                 7296400        0 38623975\n"
           "MICROSOFT CORP              COM              594918104      499.5     10,000 SH  SOLE\n</TEXT>\n</DOCUMENT>\n")
    p = parse_filing(odd, "2008-02-14")
    byc = {r["cusip"]: r for r in p["rows"]}
    check(p["ok"] and p["fmt"] == "text-loose" and p["n_rows"] == 5 and abs(p["sum_total"] - 4_000_000) < 1, f"寬鬆模式對上 (x $1000) 封面總值 {p['sum_total']} {p['why']}")
    check(byc["037833950"]["kind"] == "PUT" and byc["21900C118"]["value"] == 0 and byc["026874107"]["value"] == 1_000_000 and byc["026874107"]["shares"] == 45_920_375,
          "選擇權 CUSIP、市值「-」＝0、黏在一起的市值｜股數用投票權加總拆開")
    p = parse_filing(odd.replace("$4,000", "$4,500"), "2008-02-14")
    check(not p["ok"], "寬鬆模式也一樣要對上封面總值")
    # 驗收退回（2026-11-12）：Two Sigma 2010 的科學記號 CUSIP 不可把股數補 0 當 CUSIP；8 位純數字先試補一個 0；類別黏在 CUSIP 前
    ts = ("<DOCUMENT>\n<TEXT>\nForm 13F Information Table Value Total: $5,000\n"
          "AMERISOURCEBERGEN CORP        COM              3.07E+108     4025      117986            SOLE        *          117986  0     0\n"
          "A H BELO CORP                 COM CL A         1282102       1000     52365          SOLE       *          52365  0        0\n"
          "APPLE INC                     COM              37833100      3900     20000          SOLE       *          20000  0        0\n"
          "WINTHROP RLTY TR             SH BEN INT NEW AD976391300     100  100924 SH       SOLE                   50500        0    50424\n"
          "</TEXT>\n</DOCUMENT>\n")
    p = parse_filing(ts, "2011-02-14")
    byc = {r["cusip"]: r for r in p["rows"]}
    check("000117986" not in byc and all(r["value"] != 117986 for r in p["rows"]), "科學記號 CUSIP 那一列整列跳過（不把股數補 0 當 CUSIP、不把投票權股數當市值）")
    check("037833100" in byc and "03783310" not in byc and "001282102" in byc and "976391300" in byc and p["ok"],
          f"8 位純數字先補一個 0 驗檢查碼（37833100→AAPL）、補 0 規則、類別黏在 CUSIP 前 {sorted(byc)}")
    check(not _zero_stripped_doc("X  00846X10  1  2\nY  07986010  1  2\nZ  12541W20 1 2\nW  17296710  1  2\n"), "8 碼前綴格式（Elliott）不會被補 0")
    el8 = ("<DOCUMENT>\n<TEXT>\nForm 13F Information Table Value Total: $3,000\n"
           "AGILE SOFTWARE CORP DEL          COM               00846X10    1,000     295,614 SHS        DEFINED   01\n"
           "BELLSOUTH CORP                   COM               07986010    1,000     378,640 SHS        DEFINED   01\n"
           "BERKSHIRE HATHAWAY INC DEL       CL A              84670108    1,000          10 SHS        DEFINED   01\n</TEXT>\n</DOCUMENT>\n")
    k8 = {r["cusip"] for r in parse_filing(el8, "2010-02-14", frozenset({"084670108"}))["rows"]}
    check(k8 == {"00846X10", "07986010", "084670108"}, f"8 碼前綴格式裡，補 0 後是已知 CUSIP 的才補（BRK 84670108）{sorted(k8)}")
    bad = _fake_xml([("APPLE INC", "037833100", 20_000_000, 100_000, "")], 30_000_000, 1)
    check(not parse_filing(bad, "2025-02-14")["ok"], "XML 年份也要對上封面 tableValueTotal ±2%")
    el = ("<DOCUMENT>\n<TYPE>13F-HR\n<TEXT>\nForm 13F Information Table Value Total: $1,987,500\n"
          "APPLE COMPUTER INC         COM        037833100    1,487,500       100,000    SHS     DEFINED    01\n"
          "MICROSOFT CORP COM         COM        594918104      500,000        10,000    SHS     DEFINED    01\n</TEXT>\n</DOCUMENT>\n")
    p = parse_filing(el, "2001-02-14")
    check(p["ok"] and p["unit_fixed"] and p["sum_total"] == 1_987_500, f"舊格式誤用美元申報（每股市值中位數 > 2,000）→ 改成美元 {p['sum_total']}")
    p = parse_filing("<DOCUMENT>\n<TEXT>\nForm 13F Information Table Entry Total: 0\nForm 13F Information Table Value Total: $0\n"
                     "Confidential information has been omitted from the public Form 13F report\n</TEXT>\n</DOCUMENT>\n", "2004-02-14")
    check(not p["ok"] and "機密" in p["why"] and p["confidential"], "全部機密另報的申報：略過並寫明原因")
    p2 = parse_filing(x, "2022-02-14")
    check(p2["unit_fixed"] and p2["sum_total"] == 36_000_000, "2023 前申報但每股市值顯示已是美元 → 修正單位")
    # 年度差異與分割
    A0 = {"AAA": dict(name="A", cls="", value=100e6, shares=1e6), "BBB": dict(name="B", cls="", value=50e6, shares=1e6), "CCC": dict(name="C", cls="", value=30e6, shares=1e6)}
    A1 = {"AAA": dict(name="A", cls="", value=200e6, shares=10e6), "BBB": dict(name="B", cls="", value=90e6, shares=1.5e6), "DDD": dict(name="D", cls="", value=20e6, shares=1e6)}
    ks, r = split_factors({"x": A0, "y": A0, "z": A0}, {"x": A1, "y": A1, "z": A1})
    check(ks.get("AAA") == 10 and "BBB" not in ks, f"跨機構偵測 10 倍分割 {ks}")
    d = {x["cusip"]: x for x in diff_year(A0, A1, ks, r)}
    check(d["AAA"]["kind"] == "hold" and abs(d["AAA"]["ratio"] - 1) < 1e-9, "分割不算加碼")
    check(d["BBB"]["kind"] == "add" and abs(d["BBB"]["delta"] - 0.5e6 * 60) < 1, "加碼金額＝增加股數×今年每股市值")
    check(d["CCC"]["kind"] == "exit" and d["CCC"]["delta"] == -30e6 and d["DDD"]["kind"] == "new", "出清與新增")
    ks1, r1 = split_factors({"x": A0}, {"x": A1})
    check(diff_year(A0, A1, ks1, r1)[0] and {x["cusip"]: x for x in diff_year(A0, A1, ks1, r1)}["AAA"]["kind"] == "hold", "單一機構的精確 10 倍也當分割")
    # 分割判定（2026-11-23 第二次退回後）：已知分割表優先；表外要 ≥ 3 家股數比中位數 ±5%；像分割又對不上 → unsure
    P_ = lambda v, sh: dict(name="X", cls="", value=v * sh, shares=sh)   # noqa: E731  v＝每股市值
    Y = lambda y: (f"{y - 1}-12-31", f"{y}-12-31")                      # noqa: E731

    def run(c, p0, p1, ss, year):
        prev = {f"h{i}": {c: P_(p0, 1e5)} for i in range(len(ss))}
        cur = {f"h{i}": {c: P_(p1, 1e5 * x)} for i, x in enumerate(ss)}
        pl, ks2, rm2 = split_plan(prev, cur, periods={h: Y(year) for h in prev})
        return {h: diff_year(prev[h], cur[h], ks2, rm2, pl.get(h, {}))[0] for h in prev}
    d = run("67066G10", 522, 294, [4.0, 1.0, 3.2, 0.7], 2021)          # NVIDIA 2021 4 拆 1（表內）
    check(all(x["split"] == 4 for x in d.values()) and d["h0"]["kind"] == "hold" and d["h1"]["kind"] == "cut", "表內 NVIDIA 2021：所有持有者套 4 倍（股數比 1.0 的那家其實是減碼 75%）")
    d = run("93114210", 155, 60, [3.0, 2.0, 4.5], 2024)                 # Walmart 2024 3 拆 1
    check(all(x["split"] == 3 for x in d.values()) and d["h1"]["kind"] == "cut" and d["h2"]["kind"] == "add", "表內 Walmart 2024：3 倍")
    d = run("11135F10", 1550, 230, [9.0, 10.0, 12.0], 2024)              # Broadcom 2024 10 拆 1
    check(all(x["split"] == 10 for x in d.values()) and d["h0"]["kind"] == "cut" and d["h1"]["kind"] == "hold", "表內 Broadcom 2024：10 倍（股數比 9 的那家是減碼，不是共同加碼）")
    d = run("30303M10", 336, 120, [8.0, 1.0, 0.6, 2.5], 2022)            # META 2022 沒分割、跌 64%（不在表內）
    check(all(x["split"] == 1.0 for x in d.values()) and d["h0"]["kind"] == "add" and d["h2"]["kind"] == "cut" and not any(x["split"] == 8 for x in d.values()),
          f"META 2022 不得判 8 倍 {[(x['kind'], x['split']) for x in d.values()]}")
    d = run("88160R10", 1056, 123, [3.0, 4.6, 2.2], 2022)                # Tesla 2022 3 拆 1（表內；舊口徑有一家判 5 倍）
    check(all(x["split"] == 3 for x in d.values()), "表內 Tesla 2022：3 倍（不是 5）")
    d = run("67066G10", 140, 290, [4.4], 2019)                           # 表內但那一年沒有分割 → 倍數 1
    check(d["h0"]["split"] == 1.0 and d["h0"]["kind"] == "add", "表內股票、那一年沒有分割：倍數 1")
    d = run("64110L10", 1130, 94, [10.0, 12.5, 7.0, 9.3], 2025)          # Netflix 2025 10 拆 1（表內）
    check(all(x["split"] == 10 for x in d.values()) and d["h0"]["kind"] == "hold" and d["h2"]["kind"] == "cut" and d["h1"]["kind"] == "add",
          "表內 Netflix 2025：10 倍（股數比 10 的那家是持平，不是加碼）")
    d = run("67066G10", 300, 140, [2.0, 2.2, 1.9], 2022)                 # 表內但表上那年沒分割、每股市值比 0.47、股數比約 2（像漏列）→ 不確定
    check(all(x["kind"] == "unsure" for x in d.values()), "表內股票、表上倍數 1、每股市值比 ≤ 0.6 且股數比 ≥ 1.8 → 分割不確定（防漏列）")
    d = run("67066G10", 300, 145, [1.3, 0.8, 1.1], 2022)                 # NVDA 2022 大跌、股數比 ≈ 1 → 照一般買賣
    check(d["h0"]["kind"] == "add" and d["h1"]["kind"] == "cut", "表內 NVDA 2022 大跌、股數比 ≈ 1：照一般買賣（保險不套）")
    d = run("05675210", 650, 72, [10.0, 8.0, 12.0], 2010)                # Baidu 2010 ADS 10 拆 1（表內）
    check(all(x["split"] == 10 for x in d.values()) and d["h0"]["kind"] == "hold", "表內 Baidu 2010：ADS 比例變更 10 倍")
    d = run("48248010", 1215, 194.9, [10.0, 6.0, 13.0], 2026)            # KLA 2026 10 拆 1（表內）
    check(all(x["split"] == 10 for x in d.values()) and d["h1"]["kind"] == "cut" and d["h2"]["kind"] == "add", "表內 KLA 2026：10 倍")
    d = run("ZZZZZZ10", 900, 200, [4.0, 6.5, 3.1], 2024)                 # 表外、每股市值比 0.22、股數比中位數 4、市值連續 → 全域防漏網
    check(all(x["kind"] == "unsure" for x in d.values()), "表外全域防漏網：每股市值比 ≤ 0.35、股數比中位數 ≥ 2.5、市值連續 → 不確定")
    d = run("67066G10", 140, 480, [1.5, 0.95, 1.2], 2023)                 # 表內大漲（每股市值比 3.4）→ 照一般買賣（大型股不會合股）
    check(d["h0"]["kind"] == "add" and d["h1"]["kind"] == "hold", "表內股票大漲（每股市值比 ≥ 1.67、前一期每股 ≥ 10 美元）：照一般買賣")
    d = run("ZZZZZZ10", 200, 110, [2.0, 2.02, 1.97], 2024)              # 表外 3 家巧合貼近 2：不指定倍數（股數比中位數 2.0 × 每股市值比 0.55 ＝ 1.1，市值連續 → 不確定）
    check(all(x["split"] == 1.0 for x in d.values()) and all(x["kind"] == "unsure" for x in d.values()), "表外 3 家貼近 2、市值連續：不指定倍數，標不確定")
    d = run("ZZZZZZ10", 200, 110, [2.0, 2.02], 2024)                     # 表外只有 2 家：不指定倍數、也不標不確定（照一般買賣）
    check(all(x["split"] == 1.0 and x["kind"] == "add" for x in d.values()), "表外 2 家巧合：不指定倍數，照一般買賣（加碼）")
    d = run("ZZZZZZ10", 200, 80, [1.3, 1.35, 1.25, 0.9], 2024)           # 大跌年逢低加碼 1.3 倍：一般加碼，不得標不確定
    check(all(x["kind"] != "unsure" and x["split"] == 1.0 for x in d.values()) and d["h0"]["kind"] == "add", "大跌年逢低加碼 1.3 倍：照一般買賣")
    d = run("ZZZZZZ10", 100, 102, [2.0, 2.1, 1.9, 2.05], 2024)            # 股價沒動、各家同時加倍：照一般加碼
    check(all(x["kind"] == "add" and x["split"] == 1.0 for x in d.values()), "股價沒動（每股市值比 1.02）、各家同時加倍：照一般加碼，不標不確定")
    d = run("ZZZZZZ10", 300, 120, [1.6, 2.1, 2.8, 2.4, 1.9], 2024)         # 大跌、各家股數比分散 1.6～2.8：照一般加碼
    check(all(x["kind"] == "add" for x in d.values()), "各家股數比分散（1.6～2.8）：照一般加碼，不標不確定")
    d = run("ZZZZZZ10", 300, 110, [3.0, 2.95, 3.05, 2.9], 2024)          # 各家都 ≈ 3.0、市值連續 → 不確定
    check(all(x["kind"] == "unsure" for x in d.values()), "各家股數比都 ≈ 3.0、市值連續：分割不確定")
    d = run("ZZZZZZ10", 2000, 105, [20.0, 19.0, 22.0, 18.5], 2024)       # 表外疑似 20 拆 1、市值連續 → 不確定
    check(all(x["kind"] == "unsure" for x in d.values()), "表外疑似 20 拆 1（股數比約 20、市值連續）：分割不確定")
    d = run("ZZZZZZ10", 200, 60, [9.8, 4.6, 2.9, 0.86], 2024)            # 股數比中位數 3.75 × 每股市值比 0.3 ＝ 1.1：像分割 → 不確定
    check(all(x["kind"] == "unsure" for x in d.values()), "表外：股數比不集中、但每股市值比 0.3 且中位數 3.75 → 全域防漏網接住（不確定）")
    d = run("ZZZZZZ10", 200, 110, [2.6, 1.7, 1.9, 2.9], 2024)            # 不集中、每股市值比 0.55（不到防漏網）→ 照一般買賣
    check(not any(x["kind"] == "unsure" for x in d.values()), "表外：股數比不集中、每股市值比 0.55 → 照一般買賣")
    d = run("ZZZZZZ10", 110, 113, [2.0, 3.0, 0.5], 2024)                 # 每股市值沒變小 → 不像分割，股數 2 倍就是加碼
    check(d["h0"]["kind"] == "add" and d["h0"]["split"] == 1.0, "表外：每股市值比 1.03（例 Abbott 2024）→ 不像分割，股數 2 倍＝加碼")
    st_ = split_alias({"51280730": dict(name="LAM", cls="", value=1.0, shares=1.0, cusip="512807306")})
    check(list(st_) == ["51280710"] and table_split("51280710", "2023-12-31", "2024-12-31") == (True, 10), "Lam Research 2024 換號：新 CUSIP 併回舊的、套 10 倍")
    # 跨機構共同加碼
    adds, cuts = common_moves({"x": diff_year(A0, A1, ks, r), "y": diff_year(A0, A1, ks, r), "z": diff_year(A0, A1, ks, r)}, dict(x="X", y="Y", z="Z"))
    check([a["cusip"] for a in adds] == ["BBB", "DDD"] and adds[0]["n"] == 3 and [c["cusip"] for c in cuts] == ["CCC"], f"共同加碼／減碼 {[a['cusip'] for a in adds]}")
    adds2, _ = common_moves({"x": diff_year(A0, A1, ks, r), "y": diff_year(A0, A1, ks, r)}, dict(x="X", y="Y"))
    check(adds2 == [], "不到 3 家不算共同加碼")
    # 端到端：假的快取目錄（不連網、不寫正式 data/）
    saved = INSTITUTIONS
    with tempfile.TemporaryDirectory() as td:
        raw, out = pathlib.Path(td) / "raw", pathlib.Path(td) / "out"
        rows_x = [("APPLE INC", "037833100", 25_000, 125_000, ""), ("MICROSOFT CORP", "594918104", 9_000, 150_000, "")]
        rows_t = [("APPLE INC", "037833100", 1000, 50000), ("MICROSOFT CORP", "594918104", 3000, 100000)]
        for cik, nm in (("1", "FUND ONE"), ("2", "FUND TWO"), ("3", "FUND THREE")):
            subs = [("13F-HR", "2012-12-31", "2013-02-14", f"000000000{cik}-13-000001"), ("13F-HR", "2013-12-31", "2014-02-14", f"000000000{cik}-14-000001"),
                    ("13F-HR/A", "2013-12-31", "2014-03-01", f"000000000{cik}-14-000009"), ("13F-HR", "2013-09-30", "2013-11-14", f"000000000{cik}-13-000005")]
            _atomic(raw / "submissions" / f"CIK{_cik10(cik)}.json", _fake_sub(cik, nm, subs))
            _atomic(_filing_path(raw, cik, f"000000000{cik}-13-000001"), gzip.compress(_fake_text(rows_t, 4000).encode()))
            _atomic(_filing_path(raw, cik, f"000000000{cik}-14-000001"), gzip.compress(_fake_xml(rows_x, 34_000, 2).encode()))
        INSTITUTIONS = [dict(key=k, label=k.upper(), ciks=[(c, n)], style="") for k, c, n in (("one", "1", "FUND ONE"), ("two", "2", "FUND TWO"), ("three", "3", "FUND THREE"))]
        try:
            picks, _ = picks_for(INSTITUTIONS[0], raw)
            check(sorted(picks) == [2012, 2013] and picks[2013]["acc"].endswith("14-000001"), "每年取第 4 季原始申報、不取修正")
            site = analyze(raw, out, log=lambda *a: None)
            ys = site["institutions"][0]["years"]
            check([s["year"] for s in ys] == [2012, 2013] and ys[0]["total"] == 4_000_000 and ys[1]["total"] == 34_000_000, "端到端年度總市值（千美元→美元）")
            ch = ys[1]["changes"]
            check(ch["n_add"] == 2 and ch["add"][0]["cusip"] == "037833100", f"端到端加碼 {ch['n_add']}")
            check(site["common"] and site["common"][0]["n_adds"] == 1 and site["common"][0]["adds"][0]["n"] == 3, "端到端共同加碼 ≥3 家、金額不到 500 萬不算")
            check(all((out / n).exists() for n in CSV_FILES + ("site.json",)), "輸出 CSV 與 site.json")
            S = site["summary"]
            check(list(site)[-3:] == ["summary", "sector_basis", "focus"] and [r["label"] for r in S["rows"]] == ["ONE", "TWO", "THREE"]
                  and S["yearly"] and S["yearly"][0]["n_adds"] == site["common"][0]["n_adds"], "端到端 20 年總表：加在既有鍵之後（再後面是 2026-11-26 的產業依據與 focus）、每家一列、逐年＝共同加碼檔數")
            r1 = S["rows"][0]
            check(r1["cells"][0]["year"] is None and r1["cut_years"] == [] and r1["add_years"] == [dict(year=2013, n=1)],
                  "總表：最接近的年份超過 ±2 年就空白；參與共同加碼 1 檔")
            # 機構檔案（2026-11-23）：最新兩季自動找快取裡有的兩份（2013-09-30 原本沒快取 → 2012 Q4／2013 Q4；放進快取後 → 2013 Q3／Q4）
            from . import inst13f_profiles as PR
            saved_pr = PR.I.INSTITUTIONS
            PR.I.INSTITUTIONS = INSTITUTIONS     # 用 python3 -m 執行時 PR.I 是另一份模組物件
            check([r["report"] for r in PR.latest_two(INSTITUTIONS[0], raw)] == ["2012-12-31", "2013-12-31"], "最新兩季：只用快取裡有的申報")
            q3 = [("APPLE INC", "037833100", 20_000, 100_000, ""), ("MICROSOFT CORP", "594918104", 9_000, 150_000, ""), ("INTEL CORP", "458140100", 1_000, 50_000, ""),
                  ("APPLE INC", "037833100", 500, 1_000, "Put")]
            for cik in ("1", "2", "3"):
                _atomic(_filing_path(raw, cik, f"000000000{cik}-13-000005"), gzip.compress(_fake_xml(q3, 30_500, 4).encode()))
            keep = {}
            site = analyze(raw, out, log=lambda *a: None, write=False, keep=keep)
            P = PR.payload(site, keep, raw, None, log=lambda *a: None)
            q = P["institutions"][0]["quarter"]
            check(q["prev_report"] == "2013-09-30" and q["report"] == "2013-12-31" and q["gap"] == 1, f"最新兩季：新的一季進快取後自動換成 {q.get('prev_report')}→{q.get('report')}")
            check([t["name"] for t in q["add"]] == ["APPLE INC"] and abs(q["add"][0]["delta"] - 25_000 * 25_000_000 / 125_000) < 1e-3
                  and [t["name"] for t in q["exit"]] == ["INTEL CORP"] and q["counts"]["hold"] == 1,
                  f"季對季：加碼金額＝增加股數×季底每股市值（千美元→美元）、出清、持平 {q['counts']}")
            P0 = P["institutions"][0]
            check(P0["years"][1]["turn_n"] == 0 and P0["med"]["hold"] == 2 and P0["regulars"][0]["n"] == 2, "端到端習性：換手 0、持有 2 年、前 10 大出現 2 次")
        finally:
            INSTITUTIONS = saved
            from . import inst13f_profiles as PR
            if PR.I is sys.modules[__name__]:       # 同一份模組（正常情形）：還原成真的清單
                PR.I.INSTITUTIONS = saved
            elif "saved_pr" in locals():
                PR.I.INSTITUTIONS = saved_pr
    # 連網只准 SEC、被拒就停
    f = Fetcher(gap=0, opener=lambda req, timeout: (_ for _ in ()).throw(urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)))
    try:
        f.get("https://data.sec.gov/submissions/CIK0000000001.json")
        check(False, "403 要停下")
    except Refused:
        check(True, "403 → Refused（停下）")
    try:
        f.get("https://example.com/")
        check(False, "非 SEC 網址要拒絕")
    except ValueError:
        check(True, "非 SEC 網址拒絕連線")
    check("@" not in UA, "沒有聯絡信箱時 User-Agent 不含 email")
    fake = "someone@example.org"
    check(user_agent(fake) == "global-flow-dashboard research someone@example.org" and contact(env=fake) == fake and contact(env="not-an-email", path=pathlib.Path("/nonexistent")) == "",
          "聯絡信箱從環境變數讀、格式不對就不用")
    f2 = Fetcher(gap=0, ua=user_agent(fake), opener=lambda req, timeout: (_ for _ in ()).throw(urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)))
    try:
        f2.get("https://www.sec.gov/Archives/x.txt")
    except Refused as e:
        check(fake not in str(e) and "帶聯絡信箱" in str(e), "被拒訊息不含信箱")
    check(scrub(f"UA {fake}", fake) == "UA <聯絡信箱>", "scrub 拿掉信箱")
    with tempfile.TemporaryDirectory() as td:
        (pathlib.Path(td) / "a.json").write_text(f'{{"x":"{fake}"}}')
        (pathlib.Path(td) / "b.json").write_text("{}")
        check(leak_check(fake, [pathlib.Path(td)]) == [str(pathlib.Path(td) / "a.json")], "leak_check 找得到含信箱的檔案")
    gi = (ROOT / ".gitignore").read_text(encoding="utf-8") if (ROOT / ".gitignore").exists() else ""
    check(re.search(r"(?m)^data/$", gi) is not None and CONTACT_FILE.is_relative_to(ROOT / "data"), "contact.txt 在不進版控的 data/ 裡")
    # 20 年總表的規則（合成）：最接近年份（同樣近取較早、不重複用）、產業重心取到過半、未分類比例、集體年排序、非第 4 季不算
    yrs = lambda *ys: [dict(year=y, not_q4=(y == 2026), total=y * 1.0, n_pos=y - 2000,  # noqa: E731
                            top10=[dict(name="APPLE INC", value=60.0), dict(name="PFIZER INC", value=30.0), dict(name="ZZZ CO", value=10.0)] if y < 2020
                            else [dict(name="EXXON MOBIL", value=50.0), dict(name="ZZZ CO", value=50.0)]) for y in ys]
    fs = dict(institutions=[dict(key="a", label="A", years=yrs(2005, 2009, 2011, 2016, 2021, 2026))],
              common=[dict(year=y, n_inst=3, n_adds=1, n_cuts=2, not_q4=(y == 2026), report=f"{y}-12-31") for y in (2011, 2016, 2021, 2026)])
    S = summarize(fs, {2011: {"A": [1, 5]}, 2016: {"A": [4, 5]}, 2021: {"A": [2, 0]}, 2026: {"A": [9, 9]}})
    c = S["rows"][0]
    check([x["year"] for x in c["cells"]] == [2005, 2009, 2016, 2021, None], "同樣近（2009／2011 對 2010）取較早；2025 只有 2026（非第 4 季）→ 空白")
    check(c["focus_from"] == "科技" and abs(c["unc_from"] - 0.1) < 1e-9 and c["focus_to"] == "能源" and abs(c["unc_to"] - 0.5) < 1e-9,
          "產業重心取到過半（科技 60/90 已過半）、未分類比例")
    check(c["cut_years"] == [dict(year=2011, n=5), dict(year=2016, n=5)] and c["add_years"] == [dict(year=2016, n=4), dict(year=2021, n=2), dict(year=2011, n=1)],
          "集體年：依檔數排、同數取早、0 不列、2026（非第 4 季）不算")
    md = markdown_summary(dict(fs, summary=S))
    check("| A |" in md and "〔2009〕" in md and "減碼多於加碼" in md and LIMITS[0] in md, "--summary --md")
    from . import inst13f_profiles as PR
    PR.selftest(check)
    from . import inst_alloc as AL          # 2026-11-26（規格 J）：資產配置、持股瀏覽器、波克夏資產負債表
    from . import brk_bs as BSX
    AL.selftest(check)
    BSX.selftest(check)
    from . import inst_five as FVX          # 2026-11-27（規格 M）：五大市場（規則表逐條測例、六類加總、N-PORT 多空淨、波克夏五類＋其餘）
    FVX.selftest(check)
    # 2026-11-26：波克夏 1998～2011 的多列接續格式、機密另報的後補 13F-HR/A
    bk = ("<DOCUMENT>\n<TYPE>13F-HR\n<TEXT>\nForm 13F Information Table Entry Total: 5\nForm 13F Information Table Value Total: $3,600\n"
          "Confidential Information has been omitted from the public Form 13F and filed separately with the Commission.\n"
          "    Column 1    Title of     CUSIP     Value (In   Principal\n Name of Issuer   Class     Number     Thousands)   Amount $\n"
          "- --------------- -------- ------------ ----------- -----------\n<S>             <C>      <C>          <C>         <C>\n"
          "American\n   Express Co.     Com    025816 10 9     1,000  10,000         X            4, 2, 5, 17           10,000\n"
          "                                          500   5,000         X            4, 13, 17              5,000\n"
          "                                          300   3,000         X            4, 17                  3,000\n"
          "Burlington\n   Northern\n   Santa Fe        Com    12189T 10 4   1,500  20,000         X            4, 14, 17             20,000\n"
          "                                          300   4,000         X            4                      4,000\n"
          "GRAND TOTAL                           $3,600\n</TEXT>\n</DOCUMENT>\n")
    p = parse_filing(bk, "2009-02-14")
    pos = _stock(positions(p["rows"]))
    check(p["ok"] and p["fmt"] == "text-multi" and p["n_rows"] == 5 and p["sum_total"] == 3_600_000 and pos["02581610"]["shares"] == 18_000
          and pos["12189T10"]["value"] == 1_800_000 and pos["12189T10"]["name"].startswith("Burlington Northern Santa Fe") and pos["02581610"]["name"].startswith("American Express"),
          f"多列接續（波克夏舊格式）：只有第一列有 CUSIP 的後續列併回同一檔、跨行名稱接回、對上封面總值 {p['sum_total']} {p['why']}")
    check(parse_filing(bk.replace("$3,600", "$9,999"), "2009-02-14")["ok"] is False, "多列接續模式也要對上封面總值，對不上照樣略過")
    check(amend_kind("This Amendment (Check only one.): [ ] is a restatement.  [X] adds new holdings entries.") == "new"
          and amend_kind("[X] is a restatement. [ ] adds new holdings entries.") == "restate" and amend_kind("<amendmentType>NEW HOLDINGS</amendmentType>") == "new"
          and amend_kind("Amendment Number: 1") == "unknown", "修正申報類型：新增持股／重編／看不出")
    with tempfile.TemporaryDirectory() as td:
        raw = pathlib.Path(td)
        _atomic(raw / "submissions" / "CIK0000000009.json", _fake_sub("9", "BRK", [("13F-HR", "2008-12-31", "2009-02-14", "0000000009-09-000001"),
                                                                              ("13F-HR/A", "2008-12-31", "2009-08-14", "0000000009-09-000002"),
                                                                              ("13F-HR/A", "2008-12-31", "2009-11-14", "0000000009-09-000003")]))
        _atomic(_filing_path(raw, "9", "0000000009-09-000001"), gzip.compress(bk.encode()))
        newh = _fake_text([("WELLS FARGO CO", "949746101", 2000, 30000)], 2000).replace("<TEXT>\n", "<TEXT>\n[X] adds new holdings entries.\n")
        _atomic(_filing_path(raw, "9", "0000000009-09-000002"), gzip.compress(newh.encode()))
        rest = _fake_text([("WELLS FARGO CO", "949746101", 2000, 30000)], 2000).replace("<TEXT>\n", "<TEXT>\n[X] is a restatement.\n")
        _atomic(_filing_path(raw, "9", "0000000009-09-000003"), gzip.compress(rest.encode()))
        ins = dict(key="brk", label="BRK", ciks=[("9", "BRK")], style="")
        p = parse_filing(bk, "2009-02-14")
        amd = merge_amendments(p, ins, raw, dict(report="2008-12-31"))
        check([a["used"] for a in amd] == [True, False] and p["sum_total"] == 5_600_000 and p["declared_total"] == 5_600_000 and "已併入 1 份" in amend_note(amd) and "重編型，不併" in amend_note(amd),
              f"機密另報：後補的新增持股 13F-HR/A 併入（各自對封面）、重編型不併 {amend_note(amd)}")
    from . import sic as SIC                          # 2026-11-26：SIC 分類與波克夏 companyfacts（假回應）
    SIC.selftest(check)
    print("selftest:", "OK" if ok else "FAILED")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="大型對沖基金 13F 年度整理")
    ap.add_argument("--refresh", action="store_true", help="連 SEC 抓新申報（每季一次就夠，不在排程裡）")
    ap.add_argument("--only", help="只抓這些機構（逗號分隔 key）")
    ap.add_argument("--amend", action="store_true", help="配 --refresh：年底原申報註明機密另報的，另抓同期的 13F-HR/A（後補的新增持股）")
    ap.add_argument("--check-ciks", action="store_true", help="核對快取的 submissions 名稱和常數")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--summary", action="store_true", help="20 年總表（配 --md 印 Markdown；只讀快取，不寫檔）")
    ap.add_argument("--md", action="store_true")
    ap.add_argument("--profiles", action="store_true", help="機構檔案（data/inst13f/profiles.json；配 --md 印 Markdown、不寫檔）")
    a = ap.parse_args(argv)
    if a.selftest:
        return _selftest()
    if a.profiles:
        from . import inst13f_profiles as PR
        if a.md:
            P, _ = PR.compute(log=lambda *_: None)
            print(PR.markdown(P))
        else:
            PR.build(force=True)
        return 0
    if a.summary:
        site = analyze(log=lambda *_: None, write=False)
        print(markdown_summary(site) if a.md else json.dumps(site["summary"], ensure_ascii=False, indent=1))
        return 0
    if a.refresh:
        f = Fetcher()
        try:
            st = refresh(only=set(a.only.split(",")) if a.only else None, fetcher=f, amend=a.amend)
            _status(RAW, ok=True, requests=st["requests"], missing=len(st["missing"]))
        except Refused as e:
            print(f"[inst13f] 停下：{e}")
            _status(RAW, ok=False, refused=str(e), requests=f.n)
            analyze()
            return 4
    if a.check_ciks:
        bad = check_ciks()
        if bad:
            print("名稱不符：", bad)
            return 1
        return 0
    keep = {}
    site = analyze(keep=keep)
    try:      # 機構檔案（2026-11-23）：同一批快取一起重算；失敗不影響 site.json
        from . import inst13f_profiles as PR
        P = PR.payload(site, keep, RAW, PR.load_know())
        PR.write(P)
        _atomic(OUT / "profiles.fingerprint", PR.fingerprint() + "\n")
    except Exception as e:  # noqa: BLE001
        print(f"[inst13f] 警告：機構檔案失敗，沿用上一次的 profiles.json：{e!r}")
    leaks = leak_check()
    if leaks:
        print(f"[inst13f] 錯誤：聯絡信箱出現在這些檔案：{leaks}")
        return 5
    return 0


if __name__ == "__main__":
    # `python3 -m gfd.inst13f` 時，這個檔是 __main__，而 inst13f_profiles／sic／inst_alloc import 的是另一個模組物件 gfd.inst13f：
    # CLASSIFIER 這類全域狀態只會設在其中一個（2026-11-26 稽核抓到：機構檔案的拆解、大跌卡、前 20 大產業因此全部退回關鍵字分類）。
    # 一律交給模組本尊執行，全程只有一份狀態。
    from gfd import inst13f as _self
    sys.exit(_self.main())
