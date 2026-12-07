"""台股資金面（2026-11-17）：近 10 年加權指數、外資買賣超金額、新台幣匯率、融資餘額，加上時事與異常日標註。

資料來源（只連證交所 www.twse.com.tw）：
- 三大法人買賣金額統計表 BFI82U（type=day，逐日）：外資及陸資、投信、自營商的買進／賣出／買賣差額（元）。
  口徑：2016-01～2017-12-15 證交所只有一列「外資及陸資」；2017-12-18 起拆成「外資及陸資(不含外資自營商)」＋「外資自營商」。
  本模組的「外資」＝兩列相加（媒體常用的外資買賣超）；「合計」是證交所的合計列（不含外資自營商，證交所註明），
  對帳＝自營商(自行買賣)＋自營商(避險)＋投信＋外資及陸資(不含外資自營商) 必須等於合計列（逐元）。
- 信用交易統計 MI_MARGN（selectType=MS）：「融資金額(仟元)」那一列的買進／賣出／現金償還／前日餘額／今日餘額。
  證交所註明：前日餘額是最終正確數字，今日餘額只是輔助參考。所以「某天的融資餘額」＝下一個交易日那份表的「前日餘額」；
  只有最新一天沒有下一份表時才用「今日餘額」（標 provisional）。對帳＝今日餘額 ＝ 前日餘額 ＋ 買進 − 賣出 − 現金償還。
- 加權指數與新台幣匯率不另外抓：用系統既有的日線（data/raw/daily_cascade.json 的 ^TWII 與 TWD=X，Yahoo），
  匯率先過 casestudy.despike（已知壞價 2011-10-25、2014-12-31 等）。

請求數（事前估計，見 plan()）：2016-01 起約 2,640 個交易日。三大法人逐日 ≈ 2,640 次＋融資逐日再 ≈ 2,640 次會超過 3,000 次，
所以融資改成月口徑：只抓每個月第一個交易日那份表（它的「前日餘額」＝上個月最後一個交易日的最終餘額，≈ 131 次），
再加上異常日當天（≈ 40 次，算當天融資變化）；之後每天的日常更新會逐日補，所以近期起融資是日資料。
速率：兩次請求的開始時間至少相隔 MIN_GAP 秒（證交所會封鎖短時間大量請求）；遇 403／429／非 JSON 的回應（封鎖頁）立刻停下。
原始回應逐字快取在 data/raw/twmarket/<表>/<年>/<YYYYMMDD>.json（不重抓已有的日子），可中斷續抓；每次請求記在 requests.jsonl。

python3 -m gfd.twmarket --plan          只估計還要幾次請求（不連網）
python3 -m gfd.twmarket --backfill      首次大量回補（手動；07:20–07:40、18:20–18:40 自動暫停，避開排程）
python3 -m gfd.twmarket --md            印出給團隊的文字摘要（Markdown）
python3 -m gfd.twmarket --selftest      封閉自我測試（假證交所回應，不連網、不寫正式 data/）
python3 -m gfd.twmarket --check 2024-08-05   抽查一天：原始回應的數字 vs 整理後的數字
"""
import argparse
import bisect
import datetime as dt
import json
import math
import pathlib
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
CACHE = RAW / "twmarket"
OUT_DIR = ROOT / "data" / "twmarket"
BASE = "https://www.twse.com.tw/rwd/zh/"
UA = "Mozilla/5.0 (X11; Linux x86_64) GlobalFlowDashboard/1.0"   # 一般名稱，不放任何人的聯絡資訊
MIN_GAP = 3.2              # 兩次請求開始時間至少相隔幾秒（規格：每 3 秒最多 1 次，多留一點）
START = "2016-01-01"
NODATA_FINAL_DAYS = 5      # 「沒有資料」的回應：日期比今天早這麼多天以上才當成定案（休市日），否則下次再問
UPDATE_MAX = 10            # 日常更新每次最多幾次請求
QUIET = [((7, 20), (7, 40)), ((18, 20), (18, 40))]   # 大量回補避開排程（07:30／18:30 前後 10 分鐘）
TPE = dt.timezone(dt.timedelta(hours=8))
NODATA_RE = re.compile(r"沒有符合條件|查詢日期|查無資料")
KINDS = dict(bfi="fund/BFI82U", margin="marginTrading/MI_MARGN")
BLOCK_FILE = "blocked.json"   # 被封鎖時寫這個檔：BLOCK_COOLDOWN_H 小時內所有請求直接停（回補、日常更新都一樣）
BLOCK_COOLDOWN_H = 24


class Blocked(RuntimeError):
    """證交所回 403／429／封鎖頁（非 JSON）：整批停下，不再送請求。"""


class LimitReached(RuntimeError):
    """這次的請求數用完了（日常更新上限）。"""


class FormatError(RuntimeError):
    """回應是 JSON 但欄位認不得（證交所改格式）。"""


def _num(s):
    if s is None:
        return None
    t = str(s).replace(",", "").strip()
    if t in ("", "-", "--"):
        return None
    try:
        return int(t)
    except ValueError:
        try:
            return float(t)
        except ValueError:
            return None


def url_of(kind, ymd):
    if kind == "bfi":
        q = dict(type="day", dayDate=ymd, response="json")
    elif kind == "margin":
        q = dict(date=ymd, selectType="MS", response="json")
    elif kind == "bfi_month":
        return BASE + "fund/BFI82U?" + urllib.parse.urlencode(dict(type="month", monthDate=ymd, response="json"))
    else:
        raise ValueError(kind)
    return BASE + KINDS[kind] + "?" + urllib.parse.urlencode(q)


# ───────────────────────── 抓取（速率限制＋快取） ─────────────────────────

def _real_get(url, timeout=40):
    """回傳 (HTTP 狀態, 內容 bytes)。HTTP 錯誤也回傳狀態（交給呼叫端判斷封鎖）。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, (e.read() or b"")


def classify(status, body):
    """('ok', obj)｜('nodata', obj)｜拋 Blocked／FormatError。"""
    if status in (403, 429) or status == 401:
        raise Blocked(f"證交所回 HTTP {status}（疑似被封鎖），停下")
    if status >= 500:
        raise RuntimeError(f"證交所回 HTTP {status}")
    try:
        obj = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        head = body[:120].decode("utf-8", "replace").replace("\n", " ")
        raise Blocked(f"證交所回非 JSON（疑似封鎖頁）：{head!r}") from None
    if not isinstance(obj, dict):
        raise FormatError("回應不是物件")
    stat = str(obj.get("stat", ""))
    if stat == "OK":
        return "ok", obj
    if NODATA_RE.search(stat):
        return "nodata", obj
    raise FormatError(f"證交所 stat＝{stat[:60]!r}")


class Fetcher:
    """每次請求前等到距上一次 ≥ MIN_GAP 秒；回應原樣存 cache/<kind>/<年>/<YYYYMMDD>.json。
    get：快取有定案的回應就不連網。getter／sleep／now 可注入（selftest 用假證交所）。"""

    def __init__(self, cache=CACHE, getter=None, sleep=time.sleep, clock=time.monotonic, today=None,
                 max_requests=None, log=print, quiet_hours=False, wall=None):
        self.cache = pathlib.Path(cache)
        self.getter = getter or _real_get
        self.sleep, self.clock = sleep, clock
        self.today = today or dt.datetime.now(TPE).date()
        self.max_requests = max_requests
        self.log = log
        self.quiet_hours = quiet_hours
        self.wall = wall or (lambda: dt.datetime.now(TPE))
        self.n = 0
        self.last = None

    def path(self, kind, ymd):
        return self.cache / kind / ymd[:4] / f"{ymd}.json"

    def cached(self, kind, ymd):
        """('ok'|'nodata', obj) 或 None（沒有定案的快取）。"""
        p = self.path(kind, ymd)
        if not p.exists():
            return None
        try:
            st, obj = classify(200, p.read_bytes())
        except (Blocked, FormatError, RuntimeError):
            return None
        if st == "nodata":
            d = dt.date(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:]))
            if (self.today - d).days < NODATA_FINAL_DAYS:
                return None            # 近幾天的「沒有資料」可能只是還沒公布
        return st, obj

    def _wait_quiet(self):
        if not self.quiet_hours:
            return
        while True:
            now = self.wall()
            hm = (now.hour, now.minute)
            hit = next((b for a, b in QUIET if a <= hm < b), None)
            if not hit:
                return
            self.log(f"[twmarket] {now:%H:%M} 在排程前後的暫停時段，等到 {hit[0]:02d}:{hit[1]:02d}")
            self.sleep(60)

    def blocked_recently(self):
        p = self.cache / BLOCK_FILE
        try:
            at = dt.datetime.fromisoformat(json.loads(p.read_text(encoding="utf-8"))["at"])
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return at if (self.wall() - at).total_seconds() < BLOCK_COOLDOWN_H * 3600 else None

    def get(self, kind, ymd):
        c = self.cached(kind, ymd)
        if c is not None:
            return c
        at = self.blocked_recently()
        if at is not None:
            raise Blocked(f"{at:%m-%d %H:%M} 被證交所封鎖過，{BLOCK_COOLDOWN_H} 小時內不再送請求（確認沒事後刪掉 {self.cache / BLOCK_FILE}）")
        if self.max_requests is not None and self.n >= self.max_requests:
            raise LimitReached("達到這次的請求上限")
        self._wait_quiet()
        if self.last is not None:
            gap = self.clock() - self.last
            if gap < MIN_GAP:
                self.sleep(MIN_GAP - gap)
        url = url_of(kind, ymd)
        self.last = self.clock()
        self.n += 1
        err = None
        try:
            status, body = self.getter(url)
        except (urllib.error.URLError, TimeoutError, OSError) as e:   # 連線逾時：等一下再試一次（也算一次請求）
            self.log(f"[twmarket] {url} 連線失敗（{e!r}），30 秒後重試一次")
            self.sleep(30)
            self.last = self.clock()
            self.n += 1
            status, body = self.getter(url)
        try:
            st, obj = classify(status, body)
        except Exception as e:  # noqa: BLE001
            err = e
            st, obj = "error", None
        self._logreq(url, status, len(body), st, err)
        if isinstance(err, Blocked):
            try:
                self.cache.mkdir(parents=True, exist_ok=True)
                (self.cache / BLOCK_FILE).write_text(json.dumps(dict(at=self.wall().isoformat(timespec="seconds"), url=url, why=str(err)),
                                                                ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
        if err is not None:
            raise err
        p = self.path(kind, ymd)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_bytes(body)          # 原始回應逐字保存（抽查對照用）
        tmp.replace(p)
        return st, obj

    def _logreq(self, url, status, size, st, err):
        try:
            self.cache.mkdir(parents=True, exist_ok=True)
            with open(self.cache / "requests.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(dict(at=dt.datetime.now(TPE).isoformat(timespec="seconds"), url=url, http=status, bytes=size,
                                        result=st, err=repr(err) if err else None), ensure_ascii=False) + "\n")
        except OSError:
            pass


# ───────────────────────── 解析 ─────────────────────────

BFI_ROWS = [("dealer_self", ("自營商(自行買賣)",)), ("dealer_hedge", ("自營商(避險)",)), ("dealer", ("自營商",)),
            ("trust", ("投信",)), ("foreign_dealer", ("外資自營商",)), ("foreign_ex", ("外資及陸資",)), ("total", ("合計",))]


def parse_bfi(obj):
    """BFI82U 一天 → dict（元）：foreign＝外資及陸資（含外資自營商）買賣差額，trust、dealer（自行＋避險）、total（證交所合計列），
    *_buy／*_sell，fmt（'2016' 單列外資｜'split' 拆兩列），check（對帳差額，0＝相符）。"""
    f = obj.get("fields") or []
    try:
        ib, isl, inet = f.index("買進金額"), f.index("賣出金額"), f.index("買賣差額")
        iname = f.index("單位名稱")
    except ValueError:
        raise FormatError(f"BFI82U 欄位認不得：{f}") from None
    rows = {}
    for row in obj.get("data") or []:
        name = str(row[iname]).strip().replace(" ", "")
        key = None
        for k, pats in BFI_ROWS:
            if any(name.startswith(p) for p in pats):
                key = k
                break
        if key is None:
            continue
        if key == "foreign_ex" and "不含" not in name:
            key = "foreign_all"     # 2016～2017：單一列「外資及陸資」（當時沒有外資自營商這一列）
        vals = [_num(row[i]) for i in (ib, isl, inet)]
        if None in vals:
            raise FormatError(f"BFI82U 數字認不得：{row}")
        rows[key] = vals
    if "total" not in rows or not ({"foreign_ex", "foreign_all"} & set(rows)) or "trust" not in rows:
        raise FormatError(f"BFI82U 缺列：{sorted(rows)}")
    if "foreign_all" in rows:
        fx, fd, fmt = rows["foreign_all"], [0, 0, 0], "2016"
    else:
        fx, fd, fmt = rows["foreign_ex"], rows.get("foreign_dealer", [0, 0, 0]), "split"
    if "dealer_self" in rows or "dealer_hedge" in rows:
        dl = [a + b for a, b in zip(rows.get("dealer_self", [0, 0, 0]), rows.get("dealer_hedge", [0, 0, 0]))]
    else:
        dl = rows.get("dealer", [0, 0, 0])
    parts = fx[2] + rows["trust"][2] + dl[2]
    out = dict(foreign=fx[2] + fd[2], foreign_buy=fx[0] + fd[0], foreign_sell=fx[1] + fd[1], foreign_ex=fx[2], foreign_dealer=fd[2],
               trust=rows["trust"][2], dealer=dl[2], total=rows["total"][2], fmt=fmt,
               check=rows["total"][2] - parts)
    return out


def parse_margin(obj):
    """MI_MARGN 一天 → dict（仟元）：buy、sell、repay、prev（前日餘額，最終數字）、today（今日餘額，輔助）、check（對帳差額）。
    新格式：tables[*].fields／data；舊格式：creditFields／creditList。"""
    cands = []
    for t in obj.get("tables") or []:
        if isinstance(t, dict) and t.get("fields"):
            cands.append((t["fields"], t.get("data") or []))
    if obj.get("creditFields"):
        cands.append((obj["creditFields"], obj.get("creditList") or []))
    for fields, data in cands:
        if "今日餘額" not in fields or "前日餘額" not in fields:
            continue
        ii = fields.index("項目")
        ix = [fields.index(k) for k in ("買進", "賣出", "現金(券)償還", "前日餘額", "今日餘額")]
        for row in data:
            if str(row[ii]).strip().startswith("融資金額"):
                v = [_num(row[i]) for i in ix]
                if None in v:
                    raise FormatError(f"MI_MARGN 數字認不得：{row}")
                buy, sell, repay, prev, today = v
                return dict(buy=buy, sell=sell, repay=repay, prev=prev, today=today, check=today - (prev + buy - sell - repay))
    raise FormatError("MI_MARGN 找不到「融資金額」那一列")


# ───────────────────────── 請求計畫 ─────────────────────────

def _ymd(iso):
    return iso.replace("-", "")


def margin_table_date(obj):
    """融資表自己寫的日期（ISO）：先看含「融資」那張表的標題（例「115年12月01日 信用交易統計」），沒有才看回應的 date 欄；都認不出來回傳 None。
    用來擋「請求日是休市日、證交所卻回了別天的表」：那種表不能當成請求日的表（margin_points 會把有表的請求日當成交易日）。"""
    for t in obj.get("tables") or []:
        if isinstance(t, dict) and t.get("fields"):
            m = re.search(r"(\d{2,3})年(\d{1,2})月(\d{1,2})日", str(t.get("title") or ""))
            if m:
                try:
                    return dt.date(int(m.group(1)) + 1911, int(m.group(2)), int(m.group(3))).isoformat()
                except ValueError:
                    return None
    d = str(obj.get("date") or "")
    if re.fullmatch(r"\d{8}", d):
        try:
            return dt.date(int(d[:4]), int(d[4:6]), int(d[6:])).isoformat()
        except ValueError:
            return None
    return None


def _iso(ymd):
    return f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}"


def load_daily(raw=RAW):
    p = raw / "daily_cascade.json"
    return json.loads(p.read_text(encoding="utf-8")).get("series", {}) if p.exists() else {}


def trading_days(daily, start=START):
    rec = daily.get("^TWII") or {}
    return [d for d, c in zip(rec.get("dates", []), rec.get("closes", [])) if d >= start and c is not None]


def month_first_days(days):
    """每個月第一個交易日（它那份融資表的「前日餘額」＝上個月最後一個交易日的最終餘額）。"""
    out, seen = [], set()
    for d in days:
        if d[:7] not in seen:
            seen.add(d[:7])
            out.append(d)
    return out


def plan(fetcher, days, anomaly_days=()):
    """還要抓的 (kind, ymd) 清單：三大法人逐日、融資每月第一個交易日＋最後一個交易日（最新）＋異常日。"""
    need = []
    for d in days:
        if fetcher.cached("bfi", _ymd(d)) is None:
            need.append(("bfi", _ymd(d)))
    mdays = sorted(set(month_first_days(days)) | set(anomaly_days) | ({days[-1]} if days else set()))
    for d in mdays:
        if fetcher.cached("margin", _ymd(d)) is None:
            need.append(("margin", _ymd(d)))
    return need


def backfill(log=print, fetcher=None, daily=None):
    """首次大量回補（手動）。順序：融資月口徑 → 三大法人逐日 → 異常日的融資。被封鎖就停（拋 Blocked）。"""
    daily = daily if daily is not None else load_daily()
    days = trading_days(daily)
    if not days:
        raise RuntimeError("找不到加權指數日線（data/raw/daily_cascade.json 的 ^TWII），無法排交易日")
    fx = fetcher or Fetcher(quiet_hours=True, log=log)
    t0 = time.time()
    need = plan(fx, days)
    need.sort(key=lambda x: (x[0] != "margin", x[1]))
    log(f"[twmarket] 回補：交易日 {len(days)} 天（{days[0]}～{days[-1]}），還要 {len(need)} 次請求，"
        f"預估 {len(need) * (MIN_GAP + 0.4) / 60:.0f} 分鐘")
    for i, (kind, ymd) in enumerate(need):
        fx.get(kind, ymd)
        if (i + 1) % 50 == 0:
            log(f"[twmarket] {i + 1}/{len(need)}（{kind} {ymd}），已 {(time.time() - t0) / 60:.1f} 分鐘")
    # 異常日（要先有三大法人逐日才知道是哪幾天）
    an = anomaly_dates(days, daily, fx)
    extra = [("margin", _ymd(d)) for d in an if fx.cached("margin", _ymd(d)) is None]
    log(f"[twmarket] 異常日 {len(an)} 天，融資補抓 {len(extra)} 次")
    for kind, ymd in extra:
        fx.get(kind, ymd)
    log(f"[twmarket] 回補完成：這次送出 {fx.n} 次請求，{(time.time() - t0) / 60:.1f} 分鐘")
    return fx.n


def anomaly_dates(days, daily, fx):
    """單日跌幅 ≥ 4% 或外資單日賣超前 1% 的日子（只用快取，不連網）。之後的整理模組會再細算說明。"""
    bfi = {}
    for d in days:
        c = fx.cached("bfi", _ymd(d))
        if c and c[0] == "ok":
            try:
                bfi[d] = parse_bfi(c[1])["foreign"]
            except FormatError:
                pass
    tw = daily.get("^TWII") or {}
    px = {d: c for d, c in zip(tw.get("dates", []), tw.get("closes", [])) if c is not None}
    return sorted(set(drop_days(days, px)) | set(sell_days(bfi)))


def drop_days(days, px, thr=-4.0):
    out, prev = [], None
    allds = sorted(px)
    for d in days:
        j = bisect.bisect_left(allds, d) - 1
        prev = px[allds[j]] if j >= 0 else None
        if prev and d in px and 100 * (px[d] / prev - 1) <= thr:
            out.append(d)
    return out


def sell_days(bfi, frac=0.01):
    """外資賣超最大的前 1%（依金額；至少 1 天）。"""
    sells = sorted(bfi.items(), key=lambda kv: kv[1])
    k = max(1, int(math.ceil(len(sells) * frac))) if sells else 0
    return [d for d, v in sells[:k] if v < 0]


# ───────────────────────── 整理 ─────────────────────────

YI = 1e8                    # 元 → 億元
YI_K = 1e5                  # 仟元 → 億元
MARGIN_ROUND = 2            # 融資對帳差 ≤ 2 仟元＝證交所四捨五入（例 2019-04-01 差 1 仟元），不算不符
DROP_THR = -4.0             # 單日跌幅 ≥ 4% → 異常日
SELL_FRAC = 0.01            # 外資單日賣超最大的前 1% → 異常日
MIN_HIST = 24               # 融資月增率「過去排名」至少要有幾個月的歷史
HIST_WIN = 36               # 排名用過去幾個月（含當月）
MIN_SHIFT = 12              # 隨機月份對照：整段環狀平移至少 12 個月
NEWS_KEYS = ("台股", "台灣", "外資", "新台幣", "台積", "加權")
DISCLAIMER = ("這些都是「同時或之後發生了什麼」的描述，不是預測，也不是因果：相關不等於因果，"
              "外資買超和新台幣升值常常是同一件事（外資匯入要先換新台幣）的兩面。")


def r(v, nd=2):
    if v is None:
        return None
    v = float(v)
    return round(v, nd) if math.isfinite(v) else None


def load_cached(fx, days):
    """快取 → (bfi {日: 解析結果}, margin {請求日: 解析結果}, 品質紀錄)。只讀快取，不連網。"""
    bfi, mg, bad = {}, {}, []
    for d in days:
        c = fx.cached("bfi", _ymd(d))
        if c and c[0] == "ok":
            try:
                bfi[d] = parse_bfi(c[1])
            except FormatError as e:
                bad.append(f"三大法人 {d}：{e}")
    root = fx.cache / "margin"
    for p in sorted(root.glob("*/*.json")) if root.exists() else []:
        ymd = p.stem
        if not re.fullmatch(r"\d{8}", ymd):
            continue
        c = fx.cached("margin", ymd)
        if c and c[0] == "ok":
            got = margin_table_date(c[1])
            if got is not None and got != _iso(ymd):
                bad.append(f"融資 {_iso(ymd)}：表上的日期是 {got}，不是請求的這一天，這份表不用")
                continue
            try:
                mg[_iso(ymd)] = parse_margin(c[1])
            except FormatError as e:
                bad.append(f"融資 {_iso(ymd)}：{e}")
    return bfi, mg, bad


def _no_day_between(p, d, mg):
    """p、d（p < d，都是交易日）之間確定沒有別的交易日：兩天是連續的日曆日；或 p 那份表的「今日餘額」和 d 那份表的「前日餘額」
    一仟元不差（中間要是還有交易日，餘額會變）。只隔一個週末不算數：補行交易的週六不在日線裡，日常更新也不抓週末的表。
    證交所事後修正過的日子兩個數字會差一點（2026-12 實測：33 對相鄰的表有 15 對不同，差 5～100,000 仟元），這時只認連續的日曆日。"""
    if (dt.date.fromisoformat(d) - dt.date.fromisoformat(p)).days == 1:
        return True
    return p in mg and mg[p]["today"] == mg[d]["prev"]


def margin_points(mg, all_days):
    """請求日 D 的表：前日餘額 → D 的前一個交易日的最終餘額；今日餘額 → D 的輔助數字（之後有下一份表就被取代）。
    all_days：所有交易日（含 2016 以前，找前一個交易日用）。回傳 {日: (億元, 'final'|'provisional')}。
    all_days 來自每週才更新的日線，常比融資表落後幾天，中間也可能缺日。有表的請求日一定是交易日（休市日證交所回「沒有資料」，
    不會變成一份表），所以找前一個交易日時把請求日併進來；D 和找到的前一天都在 all_days 裡時照日曆（和原本相同），
    其中一個不在時，要確定兩天之間沒有別的交易日才放（_no_day_between）。不確定就不放：那一天暫時只有輔助數字或沒有值，
    等日線補齊就會有，不把前日餘額放到錯的日子（2026-12-05 修正：日曆只到 11-30 時，12 月初每一份表的前日餘額都被放到 11-30，
    後面的蓋掉前面的，11 月底的融資餘額變成 12 月某一天的數字）。"""
    out = {}
    known = set(all_days)
    cal = sorted(known | set(mg))
    for d in sorted(mg):
        m = mg[d]
        j = bisect.bisect_left(cal, d) - 1
        if j >= 0 and ((d in known and cal[j] in known) or _no_day_between(cal[j], d, mg)):
            out[cal[j]] = (m["prev"] / YI_K, "final")
        if d not in out:
            out[d] = (m["today"] / YI_K, "provisional")
    return out


def month_end_index(dates):
    """{月: 該月最後一個日期的索引}。"""
    out = {}
    for i, d in enumerate(dates):
        out[d[:7]] = i
    return out


def month_closed(last, days_all, mg):
    """last＝某個月在日線裡的最後一天。它是不是那個月最後一個交易日（＝這個月的資料到月底了）？只認兩種證據，都沒有就回 False：
    一、日線自己已經有之後月份的交易日（歷史月份都是這種，結果和原本相同）。
    二、日線還沒到下個月（日線每週才更新，常落後幾天），但 last 之後第一個有融資表的請求日（一定是交易日，見 margin_points）
        落在之後的月份，而且確定兩天之間沒有別的交易日（_no_day_between：連續的日曆日，或兩份表的餘額一仟元不差）。
    不另外用日曆或休市表推算：月底是週末或連假時，也要等下個月第一個交易日的資料進來才算。
    2026-12-07 修正：原本只看「日曆月份過了沒有」，月初日線還停在上個月下旬（或抓取落後）時，上個月就被當成完整，
    月報酬、外資月合計、月底匯率與融資月增減都拿「不是月底」的那一天算，還進了描述性關係。"""
    if days_all and days_all[-1][:7] > last[:7]:
        return True
    nxt = min((d for d in mg if d > last), default=None)
    return nxt is not None and nxt[:7] > last[:7] and _no_day_between(last, nxt, mg)


def _corr(x, y):
    pts = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
    n = len(pts)
    if n < 8:
        return None, n
    mx = sum(a for a, _ in pts) / n
    my = sum(b for _, b in pts) / n
    sxx = sum((a - mx) ** 2 for a, _ in pts)
    syy = sum((b - my) ** 2 for _, b in pts)
    if sxx <= 0 or syy <= 0:
        return None, n
    return sum((a - mx) * (b - my) for a, b in pts) / math.sqrt(sxx * syy), n


def _quantile(v, q):
    v = sorted(v)
    if not v:
        return None
    k = (len(v) - 1) * q
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def shift_null(x, y, stat):
    """隨機月份對照：y 整段環狀平移 k 個月（MIN_SHIFT ≤ k ≤ L − MIN_SHIFT，全部 k 都算，沒有亂數），保留各自的自我相關。
    回傳 (各次平移的統計量清單, 平移次數)；90% 範圍與雙尾 p 由呼叫端算。"""
    L = len(y)
    vals = []
    for k in range(MIN_SHIFT, L - MIN_SHIFT + 1):
        ys = y[k:] + y[:k]
        v = stat(x, ys)
        if v is not None:
            vals.append(v)
    return vals, len(vals)


def relation(name, x, y, *, unit_note, overlap=1, what=""):
    rr, n = _corr(x, y)
    vals, k = shift_null(x, y, lambda a, b: _corr(a, b)[0])
    out = dict(name=name, what=what, r=r(rr, 2), n=n, n_eff=(n // overlap if overlap > 1 else n), overlap=overlap, unit=unit_note,
               shifts=k, lo=None, hi=None, p=None, outside=None)
    if rr is not None and vals:
        out.update(lo=r(_quantile(vals, 0.05), 2), hi=r(_quantile(vals, 0.95), 2),
                   p=r(sum(1 for v in vals if abs(v) >= abs(rr) - 1e-12) / len(vals), 3))
        out["outside"] = bool(rr < out["lo"] or rr > out["hi"])
    return out


def bucket_rel(name, g, fwd, months, *, overlap=1):
    """融資月增率在「過去 HIST_WIN 個月（含當月、至少 MIN_HIST 個月歷史）」裡排前 1/3 的月份 vs 其他月份，之後報酬的平均。
    排名只用當月以前的資料（時點正確）；之後報酬是要描述的結果。"""
    flags = past_rank_flags(g)
    hi = [f for f, fl in zip(fwd, flags) if fl is True and f is not None]
    lo = [f for f, fl in zip(fwd, flags) if fl is False and f is not None]
    diff = (sum(hi) / len(hi) - sum(lo) / len(lo)) if hi and lo else None

    def stat(fl, fw):
        a = [f for f, x in zip(fw, fl) if x is True and f is not None]
        b = [f for f, x in zip(fw, fl) if x is False and f is not None]
        return (sum(a) / len(a) - sum(b) / len(b)) if a and b else None
    vals, k = shift_null(flags, fwd, stat)
    out = dict(name=name, hi_mean=r(sum(hi) / len(hi), 2) if hi else None, hi_n=len(hi), lo_mean=r(sum(lo) / len(lo), 2) if lo else None,
               lo_n=len(lo), diff=r(diff, 2), shifts=k, lo=None, hi=None, p=None, outside=None, overlap=overlap)
    if diff is not None and vals:
        out.update(lo=r(_quantile(vals, 0.05), 2), hi=r(_quantile(vals, 0.95), 2),
                   p=r(sum(1 for v in vals if abs(v) >= abs(diff) - 1e-12) / len(vals), 3))
        out["outside"] = bool(diff < out["lo"] or diff > out["hi"])
    return out


def past_rank_flags(g):
    """g[t] 在 g[t−HIST_WIN+1 .. t]（只用 t 以前）裡排前 1/3 → True，否則 False；歷史不夠 → None。"""
    out = []
    for t, v in enumerate(g):
        if v is None:
            out.append(None)
            continue
        hist = [x for x in g[max(0, t - HIST_WIN + 1):t + 1] if x is not None]
        if len(hist) < MIN_HIST:
            out.append(None)
            continue
        out.append(bool(v >= _quantile(hist, 2 / 3)))
    return out


def prepare(days_all, twii, fx_rec, bfi, mg, today=None):
    """純整理（不讀檔、不連網）。days_all＝加權指數所有交易日（含 2016 以前）；twii／fx_rec＝{dates, c}；bfi／mg＝快取解析結果。"""
    days = [d for d in days_all if d >= START]
    px = dict(zip(twii["dates"], twii["c"]))
    fxm = {d: c for d, c in zip(fx_rec["dates"], fx_rec["c"]) if c is not None and math.isfinite(c)}
    fx_dates = sorted(fxm)
    mpts = margin_points(mg, days_all)

    def fx_on(d):        # 當天或之前最後一個匯率（台股交易日和美元/新台幣報價日不完全一樣）
        j = bisect.bisect_right(fx_dates, d) - 1
        return fxm[fx_dates[j]] if j >= 0 and (dt.date.fromisoformat(d) - dt.date.fromisoformat(fx_dates[j])).days <= 7 else None
    daily = dict(dates=days, twii=[], ret=[], fgn=[], fx=[], margin=[], mflag=[])
    prev = None
    j0 = bisect.bisect_left(days_all, days[0]) - 1 if days else -1
    if j0 >= 0:
        prev = px.get(days_all[j0])
    for d in days:
        c = px.get(d)
        daily["twii"].append(r(c, 2))
        daily["ret"].append(r(100 * (c / prev - 1), 2) if c and prev else None)
        prev = c if c else prev
        b = bfi.get(d)
        daily["fgn"].append(r(b["foreign"] / YI, 2) if b else None)
        daily["fx"].append(r(fx_on(d), 4))
        m = mpts.get(d)
        daily["margin"].append(r(m[0], 2) if m else None)
        daily["mflag"].append(m[1][0] if m else None)
    # 近 20 日累計外資（要 20 天都有資料）
    f20 = []
    for i in range(len(days)):
        w = daily["fgn"][max(0, i - 19):i + 1]
        f20.append(r(sum(w), 1) if len(w) == 20 and None not in w else None)
    daily["fgn20"] = f20
    # 月彙總
    cur_m = (today or dt.date.today()).isoformat()[:7]
    months = sorted({d[:7] for d in days})
    me = month_end_index(days)
    mrows = []
    for k, m in enumerate(months):
        idx = [i for i, d in enumerate(days) if d[:7] == m]
        f = [daily["fgn"][i] for i in idx]
        row = dict(m=m, days=len(idx), fgn_days=sum(1 for v in f if v is not None),
                   complete=(m < cur_m and month_closed(days[idx[-1]], days_all, mg)))   # 當月永遠不算；過去的月份要資料到月底才算
        row["fgn"] = r(sum(bfi[days[i]]["foreign"] for i in idx) / YI, 1) if row["fgn_days"] == len(idx) else None   # 用逐元原值加總
        i = me[m]
        row["twii"] = daily["twii"][i]
        row["fx"] = daily["fx"][i]
        mm = mpts.get(days[i])
        row["margin"] = r(mm[0], 2) if mm else None
        row["margin_flag"] = mm[1] if mm else None
        mrows.append(row)
    # 上一年底（2015-12）基準：加權、匯率、融資
    base_d = days_all[j0] if j0 >= 0 else None
    base = dict(twii=px.get(base_d) if base_d else None, fx=fx_on(base_d) if base_d else None,
                margin=(mpts.get(base_d) or (None,))[0] if base_d else None)
    for k, row in enumerate(mrows):
        p = mrows[k - 1] if k else dict(twii=base["twii"], fx=base["fx"], margin=base["margin"])
        row["twii_ret"] = r(100 * (row["twii"] / p["twii"] - 1), 2) if row["twii"] and p.get("twii") else None
        row["twd_chg"] = r(100 * (p["fx"] / row["fx"] - 1), 2) if row["fx"] and p.get("fx") else None   # 正＝新台幣升值
        row["margin_chg"] = r(100 * (row["margin"] / p["margin"] - 1), 2) if row["margin"] and p.get("margin") else None
    for k, row in enumerate(mrows):
        for h in (1, 3):
            q = mrows[k + h] if k + h < len(mrows) else None
            row[f"fwd{h}"] = (r(100 * (q["twii"] / row["twii"] - 1), 2)
                              if q and q["complete"] and q["twii"] and row["twii"] else None)
    return dict(days_all=days_all, days=days, daily=daily, months=mrows, mpts=mpts, base=base, bfi=bfi, mg=mg)


def relations(ctx):
    M = [x for x in ctx["months"] if x["complete"]]
    fg = [x["fgn"] for x in M]
    tw = [x["twd_chg"] for x in M]
    tr = [x["twii_ret"] for x in M]
    g = [x["margin_chg"] for x in M]
    f1 = [x["fwd1"] for x in M]
    f3 = [x["fwd3"] for x in M]
    rel = [relation("外資當月買賣超 vs 當月新台幣升貶", fg, tw, unit_note="相關係數",
                    what="同一個月：外資買超越多，新台幣是否越升值（升值＝正）"),
           relation("外資當月買賣超 vs 當月加權指數報酬", fg, tr, unit_note="相關係數", what="同一個月"),
           relation("融資餘額月增率 vs 之後 1 個月加權指數報酬", g, f1, unit_note="相關係數", what="月底融資增減 → 下個月大盤"),
           relation("融資餘額月增率 vs 之後 3 個月加權指數報酬", g, f3, unit_note="相關係數", overlap=3,
                    what="月底融資增減 → 之後 3 個月大盤（3 個月報酬彼此重疊，有效樣本約 1/3）")]
    bk = [bucket_rel("融資月增率排過去 3 年前 1/3 的月份 → 之後 1 個月", g, f1, [x["m"] for x in M]),
          bucket_rel("融資月增率排過去 3 年前 1/3 的月份 → 之後 3 個月", g, f3, [x["m"] for x in M], overlap=3)]
    return rel, bk


def anomalies(ctx, headlines):
    D = ctx["daily"]
    days = D["dates"]
    drops = {d for d, v in zip(days, D["ret"]) if v is not None and v <= DROP_THR}
    fg = {d: v for d, v in zip(days, D["fgn"]) if v is not None}
    sells = set(sell_days(fg, SELL_FRAC))
    thr = max((fg[d] for d in sells), default=None)
    out = []
    for d in sorted(drops | sells):
        i = days.index(d)
        m = ctx["mg"].get(d)
        mchg = r((m["today"] - m["prev"]) / YI_K, 2) if m else None
        why = []
        if d in drops:
            why.append(f"大盤單日 {D['ret'][i]:+.2f}%")
        if d in sells:
            why.append("外資單日賣超在 10 年前 1%")
        out.append(dict(date=d, ret=D["ret"][i], twii=D["twii"][i], fgn=D["fgn"][i], margin_chg=mchg, why="、".join(why),
                        news=headlines.get(d, []), drop=d in drops, sell=d in sells))
    return out, r(thr, 1)


def load_headlines(daily_dir, dates):
    """鉅亨每日（data/daily/<日>.json）有那一天 → 前 3 則台股相關或頭條重點新聞標題（只有標題，不轉載摘要）。"""
    out = {}
    for d in dates:
        p = pathlib.Path(daily_dir) / f"{d}.json"
        if not p.exists():
            continue
        try:
            news = json.loads(p.read_text(encoding="utf-8")).get("news") or []
        except (ValueError, OSError):
            continue
        tw = [n for n in news if "台股" in (n.get("cats") or []) or any(k in str(n.get("title", "")) for k in NEWS_KEYS)]
        pick = sorted(tw or [n for n in news if n.get("highlight")], key=lambda n: -(n.get("score") or 0))[:3]
        out[d] = [dict(title=n.get("title"), url=n.get("url")) for n in pick if n.get("title")]
    return out


def event_marks(lib_events, news_events, cats, start=START):
    out = []
    for e in lib_events:
        if e.get("date", "") >= start:
            out.append(dict(date=e["date"], src="lib", name=e["name"], cat=cats.get(e.get("cat"), e.get("cat")), note=e.get("note") or ""))
    for e in news_events:
        txt = str(e.get("title", "")) + str(e.get("what", ""))
        if e.get("date", "") >= start and any(k in txt for k in NEWS_KEYS):
            out.append(dict(date=e["date"], src="news", name=e.get("title"), cat=e.get("cat_name") or "", note=e.get("what") or ""))
    out.sort(key=lambda x: (x["date"], x["src"]))
    return out


def years_table(ctx, events, anoms):
    rows = []
    days, D = ctx["days"], ctx["daily"]
    years = sorted({d[:4] for d in days})
    prev = dict(twii=ctx["base"]["twii"], fx=ctx["base"]["fx"], margin=ctx["base"]["margin"])
    for y in years:
        idx = [i for i, d in enumerate(days) if d[:4] == y]
        last = idx[-1]
        fg = [D["fgn"][i] for i in idx]
        mlast = next(((days[i], D["margin"][i], D["mflag"][i]) for i in reversed(idx) if D["margin"][i] is not None), (None, None, None))
        row = dict(y=y, end=days[last], twii=D["twii"][last], fgn=r(sum(v for v in fg if v is not None), 0), fgn_days=sum(v is not None for v in fg),
                   days=len(idx), fx=D["fx"][last], margin=mlast[1], margin_date=mlast[0], margin_flag=mlast[2])
        row["twii_ret"] = r(100 * (row["twii"] / prev["twii"] - 1), 1) if row["twii"] and prev["twii"] else None
        row["twd_chg"] = r(100 * (prev["fx"] / row["fx"] - 1), 1) if row["fx"] and prev["fx"] else None
        row["events"] = [e["name"] for e in events if e["date"][:4] == y and e["src"] == "lib"]
        row["n_news"] = sum(1 for e in events if e["date"][:4] == y and e["src"] == "news")
        row["anoms"] = [a["date"] for a in anoms if a["date"][:4] == y]
        rows.append(row)
        prev = dict(twii=row["twii"], fx=row["fx"], margin=row["margin"])
    return rows


def quality(ctx, bad):
    days, bfi, mg = ctx["days"], ctx["bfi"], ctx["mg"]
    miss = [d for d in days if d not in bfi]
    q = dict(days=len(days), bfi_days=len(bfi), bfi_missing=len(miss), bfi_missing_list=miss[:20],
             bfi_check_bad=[d for d, b in sorted(bfi.items()) if b["check"] != 0][:20],
             bfi_fmt={k: sum(1 for b in bfi.values() if b["fmt"] == k) for k in ("2016", "split")},
             bfi_first=min(bfi) if bfi else None, bfi_last=max(bfi) if bfi else None,
             margin_reqs=len(mg), margin_check_bad=[d for d, m in sorted(mg.items()) if abs(m["check"]) > MARGIN_ROUND][:20],
             margin_check_round=sum(1 for m in mg.values() if 0 < abs(m["check"]) <= MARGIN_ROUND),
             margin_first=min(ctx["mpts"]) if ctx["mpts"] else None, margin_last=max(ctx["mpts"]) if ctx["mpts"] else None,
             parse_errors=bad[:20])
    # 融資月底相鄰變化合理（|月增率| > 25% 列出來）
    q["margin_jumps"] = [dict(m=x["m"], chg=x["margin_chg"]) for x in ctx["months"] if x["margin_chg"] is not None and abs(x["margin_chg"]) > 25]
    q["incomplete_months"] = [x["m"] for x in ctx["months"] if x["complete"] and x["fgn"] is None]
    return q


def build_site(ctx, events, headlines, bad=(), sources=None):
    an, thr = anomalies(ctx, headlines)
    rel, bk = relations(ctx)
    D = ctx["daily"]
    marks = events + [dict(date=a["date"], src="anomaly", name=a["why"], cat="異常日",
                           note=("；".join(n["title"] for n in a["news"]) if a["news"] else "")) for a in an]
    marks.sort(key=lambda x: (x["date"], x["src"]))
    yrs = years_table(ctx, events, an)
    return dict(
        v=1, start=START, disclaimer=DISCLAIMER, sell_thr=thr, drop_thr=DROP_THR,
        daily=dict(dates=D["dates"], twii=D["twii"], fgn=D["fgn"], fgn20=D["fgn20"], fx=D["fx"], margin=D["margin"], mflag=D["mflag"]),
        months=[{k: x[k] for k in ("m", "twii", "twii_ret", "fgn", "fx", "twd_chg", "margin", "margin_chg", "complete")} for x in ctx["months"]],
        years=yrs, marks=marks, anomalies=an, relations=rel, buckets=bk, quality=quality(ctx, list(bad)),
        sources=sources or {}, notes=NOTES)


NOTES = [
    "外資＝證交所三大法人買賣金額統計表的「外資及陸資」（2017-12-18 起證交所拆出「外資自營商」一列，本站兩列相加），單位億元，正＝買超。",
    "融資餘額＝證交所信用交易統計的「融資金額」，用下一個交易日那份表的「前日餘額」（證交所註明這才是最終數字）。"
    "2016 年起到這次回補只有每個月底（請求數限制），之後每天更新後才有日資料。",
    "加權指數與美元兌新台幣是系統既有的 Yahoo 日線；匯率先修掉已知壞價，再取最近 5 個報價日的中位數"
    "（Yahoo 的美元兌新台幣在 2016 年前後常有和前後幾天差 2～4% 的單日錯價）。匯率數字變大＝新台幣貶值。",
    "異常日＝大盤單日跌幅 ≥ 4%，或外資單日賣超在這 10 年所有交易日的前 1%（門檻依整段算，是事後的標記，不是當時就知道的）。"
    "門檻是金額，台股市值與成交值這幾年放大很多，所以外資賣超的異常日大多落在 2024 年以後。",
    "沒有做「融資餘額／台股市值」：這次沒有取得每日市值（要另外大量請求證交所）。",
]


FX_MED = 5     # 匯率取最近 5 個報價的中位數（只用當天以前）：Yahoo TWD=X 在 2016 年前後常有單日錯價（例 2015-12-22 31.86、前後幾天約 32.8）


def trailing_median(c, k):
    out = []
    for i in range(len(c)):
        w = sorted(v for v in c[max(0, i - k + 1):i + 1] if v is not None)
        out.append(None if c[i] is None or not w else (w[len(w) // 2] if len(w) % 2 else (w[len(w) // 2 - 1] + w[len(w) // 2]) / 2))
    return out


def load_inputs(raw=RAW, root=ROOT, fetcher=None):
    from . import casestudy as CSY
    daily_raw = load_daily(raw)
    tw, fxr = daily_raw.get("^TWII"), daily_raw.get("TWD=X")
    if not tw or not fxr:
        raise RuntimeError("daily_cascade.json 缺 ^TWII 或 TWD=X")
    import numpy as np
    tc, _ = CSY.despike("^TWII", tw["dates"], np.asarray([c if c is not None else np.nan for c in tw["closes"]], dtype=float))
    fc, fixes = CSY.despike("TWD=X", fxr["dates"], np.asarray([c if c is not None else np.nan for c in fxr["closes"]], dtype=float))
    twii = dict(dates=tw["dates"], c=[float(x) if math.isfinite(x) else None for x in tc])
    fx = dict(dates=fxr["dates"], c=trailing_median([float(x) if math.isfinite(x) else None for x in fc], FX_MED))
    days_all = [d for d, c in zip(twii["dates"], twii["c"]) if c is not None]
    return daily_raw, twii, fx, days_all, fixes


def fx_vs_cb(daily_raw, raw=RAW, thr=1.0):
    """Yahoo 美元兌新台幣（修壞價後、未取中位數）的月平均 vs 台灣央行月均匯率（data/raw/series.json 的 fx_usdtwd）：
    差超過 thr% 的月份列出來（這些月份的新台幣升貶僅供參考）。"""
    from . import casestudy as CSY
    import numpy as np
    p = raw / "series.json"
    try:
        cb = json.loads(p.read_text(encoding="utf-8"))["values"]["fx_usdtwd"]
    except (OSError, ValueError, KeyError):
        return None
    rec = daily_raw.get("TWD=X") or {}
    c, _ = CSY.despike("TWD=X", rec.get("dates", []), np.asarray([x if x is not None else np.nan for x in rec.get("closes", [])], dtype=float))
    acc = {}
    for d, v in zip(rec.get("dates", []), c):
        if d >= "2015-12-01" and math.isfinite(v):      # 2015-12 是 2016 年與 2016-01 升貶的基準月
            acc.setdefault(d[:7], []).append(float(v))
    out = []
    for m in sorted(acc):
        if cb.get(m):
            dev = 100 * (sum(acc[m]) / len(acc[m]) / cb[m] - 1)
            if abs(dev) > thr:
                out.append(dict(m=m, dev=r(dev, 1)))
    return out


def _lib_events():
    from . import settings as ST
    st = ST.cur()
    return st.events, dict(st.cats) if hasattr(st, "cats") else {}


def _news_events(root=ROOT):
    p = root / "data" / "news_events" / "ledger.json"
    if not p.exists():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("events") or []
    except (ValueError, OSError):
        return []


def make_site(fx=None, raw=RAW, root=ROOT, today=None):
    daily_raw, twii, fxr, days_all, fixes = load_inputs(raw, root)
    fx = fx or Fetcher(today=today)
    days = [d for d in days_all if d >= START]
    bfi, mg, bad = load_cached(fx, days)
    ctx = prepare(days_all, twii, fxr, bfi, mg, today=today or dt.datetime.now(TPE).date())
    lib, cats = _lib_events()
    events = event_marks(lib, _news_events(root), cats)
    heads = load_headlines(root / "data" / "daily", [d for d in days if (root / "data" / "daily" / f"{d}.json").exists()])
    src = dict(twii=f"Yahoo ^TWII（{days[0]}～{days[-1]}）" if days else "", fx="Yahoo TWD=X（已修壞價 %d 處、取最近 5 個報價日中位數）" % len(fixes),
               bfi="證交所 BFI82U 逐日", margin="證交所 MI_MARGN（月底＋異常日＋日常更新）")
    site = build_site(ctx, events, heads, bad, src)
    site["quality"]["fx_dev"] = fx_vs_cb(daily_raw, raw)
    return site, ctx


def update(log=print, fetcher=None, now=None):
    """日常更新（analysis 呼叫）：只補最近缺的日子，最多 UPDATE_MAX 次請求。三大法人：今天 16:00 以後才問今天；融資只問今天以前的日子
    （證交所晚上才公布）。回傳送出的請求數。"""
    now = now or dt.datetime.now(TPE)
    fx = fetcher or Fetcher(today=now.date(), max_requests=UPDATE_MAX, log=log)
    days = []
    d = now.date() - dt.timedelta(days=14)
    while d <= now.date():
        if d.weekday() < 5:
            days.append(d.isoformat())
        d += dt.timedelta(days=1)
    need = []
    for d in days:
        if d == now.date().isoformat() and now.hour < 16:
            continue
        if fx.cached("bfi", _ymd(d)) is None:
            need.append(("bfi", _ymd(d)))
    for d in days:
        if d < now.date().isoformat() and fx.cached("margin", _ymd(d)) is None:
            need.append(("margin", _ymd(d)))
    LAST_UNKNOWN.clear()
    for kind, ymd in need[:UPDATE_MAX]:
        try:
            fx.get(kind, ymd)
        except LimitReached:      # 連線重試也算請求：用完就停，剩下的下次再補
            break
        except FormatError as e:  # 不認得的回應（2026-12-07）：get 不寫快取、不當資料；記下來跳過這一天，後面的日子照抓（下次更新會再問這一天）
            LAST_UNKNOWN.append(f"{'三大法人' if kind == 'bfi' else '融資'} {_iso(ymd)}：{e}")
            log(f"[twmarket] 警告：證交所回應認不得，這一天先跳過：{LAST_UNKNOWN[-1]}")
    return fx.n


LAST_UNKNOWN = []      # 最近一次日常更新裡認不得的回應（「三大法人 YYYY-MM-DD：原因」），build 寫進 quality.unknown_responses


def note_unknown(site, unknown):
    """有認不得的回應才在品質紀錄多一個鍵（沒有就不加，site.json 和原本逐位元組相同）。"""
    if unknown:
        site["quality"]["unknown_responses"] = list(unknown)
    return site


OFFLINE_ENV = "GFD_TWMARKET_OFFLINE"


def build(log=print, out_dir=None, fetcher=None, offline=None):
    """analysis.run 呼叫：先日常更新（失敗不擋），再寫 data/twmarket/site.json。回傳更新的錯誤（None＝沒事），呼叫端記 SOFT_FAILS。"""
    import os
    out_dir = pathlib.Path(out_dir or OUT_DIR)
    err = None
    offline = bool(os.environ.get(OFFLINE_ENV)) if offline is None else offline
    LAST_UNKNOWN.clear()
    if not offline:
        try:
            n = update(log=log, fetcher=fetcher)
            log(f"[twmarket] 日常更新：送出 {n} 次證交所請求")
        except Exception as exc:  # noqa: BLE001 - 證交所失敗不讓分析失敗
            err = exc
            log(f"[twmarket] 警告：證交所日常更新失敗，這次用快取：{exc!r}")
    site, ctx = make_site(fx=fetcher)
    note_unknown(site, LAST_UNKNOWN)
    if LAST_UNKNOWN and err is None:        # 照樣記一筆失敗（排程狀態看得到）：多半是證交所改了「沒有資料」的說法，要更新 NODATA_RE
        err = FormatError("證交所有認不得的回應，那幾天先跳過：" + "；".join(LAST_UNKNOWN[:5]))
    out_dir.mkdir(parents=True, exist_ok=True)
    text = json.dumps(site, ensure_ascii=False, separators=(",", ":"))
    dest = out_dir / "site.json"
    if not dest.exists() or dest.read_text(encoding="utf-8") != text:
        tmp = dest.with_name(dest.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(dest)
    q = site["quality"]
    log(f"[twmarket] 台股資金面：三大法人 {q['bfi_days']}/{q['days']} 天、融資 {q['margin_reqs']} 份表、異常日 {len(site['anomalies'])} 天、"
        f"標註 {len(site['marks'])} 個 → {dest}（{dest.stat().st_size / 1024:.0f} KB）")
    return err


# ───────────────────────── Markdown（給團隊） ─────────────────────────

def _f(v, nd=1, sign=False, suf=""):
    if v is None:
        return "—"
    s = f"{v:+,.{nd}f}" if sign else f"{v:,.{nd}f}"
    return s + suf


def _verdict(x):
    return "樣本不夠" if x.get("outside") is None else "超出隨機範圍" if x["outside"] else "在隨機範圍內"


def markdown(site):
    q, D = site["quality"], site["daily"]
    L = ["# 台股資金面：近 10 年大盤、外資、新台幣、融資餘額", ""]
    L.append(f"資料期間 {D['dates'][0]}～{D['dates'][-1]}（{len(D['dates'])} 個交易日）。來源：" + "；".join(f"{v}" for v in site["sources"].values()) + "。")
    L.append("")
    L.append(f"> {site['disclaimer']}")
    L.append("")
    L.append("## 每年一覽")
    L.append("")
    L.append("| 年 | 大盤年報酬 | 外資全年買賣超（億元） | 新台幣年變化（正＝升值） | 年底融資餘額（億元） | 當年主要事件 |")
    L.append("|---|---:|---:|---:|---:|---|")
    for y in site["years"]:
        part = "" if y["fgn_days"] == y["days"] else f"（{y['fgn_days']}/{y['days']} 天）"
        md = "" if (y["margin_date"] or "")[:4] == y["y"] and y["margin_date"] == y["end"] else (f"（{y['margin_date']}）" if y["margin_date"] else "")
        ev = "、".join(y["events"]) or "—"
        if y["anoms"]:
            ev += f"；異常日 {len(y['anoms'])} 天（{'、'.join(a[5:] for a in y['anoms'])}）"
        if y["n_news"]:
            ev += f"；時事帳本 {y['n_news']} 則台股相關"
        ytd = f"（到 {y['end'][5:]}）" if y is site["years"][-1] and int(y["end"][5:7]) < 12 else ""
        L.append(f"| {y['y']}{ytd} | {_f(y['twii_ret'], 1, True, '%')} | {_f(y['fgn'], 0, True)}{part} | {_f(y['twd_chg'], 1, True, '%')} | {_f(y['margin'], 0)}{md} | {ev} |")
    L.append("")
    L.append("## 描述性關係（月資料；不是預測）")
    L.append("")
    L.append("隨機月份對照＝把其中一條序列整段環狀平移 12 個月以上（每一種平移都算），看相關係數平常會落在哪裡；"
             "「超出」＝落在 90% 範圍外。這只說明不太像巧合，仍然不代表因果。")
    L.append("")
    L.append("| 關係 | 相關係數 | 月數（有效） | 隨機月份 90% 範圍 | 雙尾 p | |")
    L.append("|---|---:|---:|---:|---:|---|")
    for x in site["relations"]:
        L.append(f"| {x['name']} | {_f(x['r'], 2, True)} | {x['n']}（{x['n_eff']}） | {_f(x['lo'], 2, True)}～{_f(x['hi'], 2, True)} | {_f(x['p'], 2)} | "
                 f"{_verdict(x)} |")
    L.append("")
    L.append("| 分組（排名只用當月以前 3 年） | 前 1/3 月份之後平均 | 其他月份之後平均 | 差 | 隨機月份 90% 範圍 | |")
    L.append("|---|---:|---:|---:|---:|---|")
    for x in site["buckets"]:
        L.append(f"| {x['name']} | {_f(x['hi_mean'], 2, True, '%')}（{x['hi_n']} 個月） | {_f(x['lo_mean'], 2, True, '%')}（{x['lo_n']} 個月） | "
                 f"{_f(x['diff'], 2, True)} | {_f(x['lo'], 2, True)}～{_f(x['hi'], 2, True)} | {_verdict(x)} |")
    L.append("")
    L.append(f"## 異常日（{len(site['anomalies'])} 天）")
    L.append("")
    L.append(f"大盤單日跌幅 ≥ {-site['drop_thr']:.0f}%，或外資單日賣超在 10 年所有交易日的前 1%（這次的門檻：賣超 ≥ {_f(-(site['sell_thr'] or 0), 0)} 億元；依整段算，是事後標記）。")
    L.append("")
    L.append("| 日期 | 大盤 | 外資（億元） | 融資變化（億元，當天表） | 原因 | 當天新聞標題 |")
    L.append("|---|---:|---:|---:|---|---|")
    for a in site["anomalies"]:
        news = "；".join(n["title"] for n in a["news"]) or "（沒有當天的鉅亨每日）"
        L.append(f"| {a['date']} | {_f(a['ret'], 2, True, '%')} | {_f(a['fgn'], 0, True)} | {_f(a['margin_chg'], 1, True)} | {a['why']} | {news} |")
    L.append("")
    L.append("## 資料品質")
    L.append("")
    L.append(f"- 三大法人：{q['bfi_days']}/{q['days']} 個交易日（{q['bfi_first']}～{q['bfi_last']}），缺 {q['bfi_missing']} 天"
             + (f"（{'、'.join(q['bfi_missing_list'][:10])}）" if q["bfi_missing"] else "")
             + f"；格式：2016 單列外資 {q['bfi_fmt'].get('2016', 0)} 天、拆兩列 {q['bfi_fmt'].get('split', 0)} 天；"
             f"合計列對帳不符 {len(q['bfi_check_bad'])} 天。")
    L.append(f"- 融資：{q['margin_reqs']} 份表（{q['margin_first']}～{q['margin_last']}）；「今日＝前日＋買進−賣出−現金償還」不符 {len(q['margin_check_bad'])} 份"
             f"（差 1～{MARGIN_ROUND} 仟元的四捨五入 {q['margin_check_round']} 份不算）；月增率超過 ±25% 的月份："
             + ("、".join(f"{x['m']}（{x['chg']:+.1f}%）" for x in q["margin_jumps"]) or "沒有") + "。")
    if q.get("fx_dev"):
        L.append("- 匯率：Yahoo 美元兌新台幣的月平均和台灣央行月均匯率差超過 1% 的月份："
                 + "、".join(f"{x['m']}（{x['dev']:+.1f}%）" for x in q["fx_dev"]) + "；這幾個月（含跨到它們的年度）的新台幣升貶只供參考。")
    L.append("")
    L.append("## 說明")
    L.append("")
    for n in site["notes"]:
        L.append(f"- {n}")
    return "\n".join(L) + "\n"


# ───────────────────────── 抽查 ─────────────────────────

def check(day, fx=None):
    """抽查一天：原始回應的字串 vs 整理後的數字。"""
    fx = fx or Fetcher()
    site, ctx = make_site(fx=fx)
    D = site["daily"]
    print(f"== {day}")
    c = fx.cached("bfi", _ymd(day))
    if c and c[0] == "ok":
        print("  證交所 BFI82U 原始列：")
        for row in c[1]["data"]:
            print("   ", "｜".join(str(x) for x in row))
    else:
        print("  沒有三大法人快取")
    if day in D["dates"]:
        i = D["dates"].index(day)
        print(f"  整理後：外資 {D['fgn'][i]} 億元、加權 {D['twii'][i]}、美元/新台幣 {D['fx'][i]}、融資餘額 {D['margin'][i]} 億元（{D['mflag'][i]}）")
    days_all = ctx["days_all"]
    j = bisect.bisect_right(days_all, day)
    nxt = days_all[j] if j < len(days_all) else None
    for d in (day, nxt):
        if not d:
            continue
        m = fx.cached("margin", _ymd(d))
        if m and m[0] == "ok":
            row = next(r_ for t in m[1].get("tables") or [] if isinstance(t, dict) for r_ in t.get("data") or [] if str(r_[0]).startswith("融資金額"))
            print(f"  證交所 MI_MARGN {d} 融資金額列（仟元：買進｜賣出｜現金償還｜前日餘額｜今日餘額）：{'｜'.join(row[1:])}")


def check_month(month, fx=None):
    """1 個月彙總＝日加總：證交所 BFI82U type=month（1 次請求）對照逐日加總。"""
    fx = fx or Fetcher()
    st, obj = fx.get("bfi_month", month.replace("-", "") + "01")
    if st != "ok":
        print(f"{month}：證交所沒有月報")
        return False
    mon = parse_bfi(obj)
    site, ctx = make_site(fx=fx)
    days = [d for d in ctx["days"] if d[:7] == month]
    tot = {k: sum(ctx["bfi"][d][k] for d in days if d in ctx["bfi"]) for k in ("foreign", "trust", "dealer", "total")}
    have = sum(1 for d in days if d in ctx["bfi"])
    ok = have == len(days) and all(tot[k] == mon[k] for k in tot)
    print(f"{month}：逐日 {have}/{len(days)} 天")
    for k, name in (("foreign", "外資"), ("trust", "投信"), ("dealer", "自營商"), ("total", "合計")):
        print(f"  {name}：月報 {mon[k]:,} 元｜逐日加總 {tot[k]:,} 元｜差 {mon[k] - tot[k]:,}")
    print("  一致" if ok else "  不一致")
    return ok


# ───────────────────────── 偷看檢查 ─────────────────────────

SIGNAL_KEYS = ("fgn", "twd_chg", "twii_ret", "margin_chg")


def _signals(ctx):
    M = [x for x in ctx["months"] if x["complete"]]
    flags = past_rank_flags([x["margin_chg"] for x in M])
    return {x["m"]: tuple(x[k] for k in SIGNAL_KEYS) + (f,) for x, f in zip(M, flags)}


def _garble_inputs(twii, fxr, bfi, mg, cut):
    """cut 之後的日資料全部換成垃圾（價格乘上變動的倍數、外資與融資亂改）。
    融資的倍數也逐份表不同（2026-12-07）：原本每份表都乘同一個倍數，相鄰月底的比值幾乎不變，之後各月的融資月增率等於沒被弄亂，
    偷看未來月增率的排名只靠「日線最後那個月（當時被當成完整月）的輔助數字」才被抓到；那個月現在不算完整，所以改成真的弄亂。"""
    tw2 = dict(dates=twii["dates"], c=[(c * (2.3 + (k % 7)) if c is not None and d > cut else c) for k, (d, c) in enumerate(zip(twii["dates"], twii["c"]))])
    fx2 = dict(dates=fxr["dates"], c=[(c * (0.5 + (k % 3)) if c is not None and d > cut else c) for k, (d, c) in enumerate(zip(fxr["dates"], fxr["c"]))])
    b2 = {d: (dict(b, foreign=-b["foreign"] * 7 + 123) if d > cut else b) for d, b in bfi.items()}
    m2 = {d: (dict(m, prev=m["prev"] * (3 + k % 5) + 9, today=m["today"] * (5 + k % 3)) if d > cut else m) for k, (d, m) in enumerate(sorted(mg.items()))}
    return tw2, fx2, b2, m2


def leak_ok(days_all, twii, fxr, bfi, mg, today, months=None, log=print):
    """每個（抽樣的）月 t：把 t 月最後一個交易日之後的資料換成垃圾，t 以前（含）的訊號欄（外資月買賣超、新台幣升貶、大盤報酬、融資月增率、
    融資過去排名）一位元都不變。之後報酬（fwd）是要描述的結果，本來就用到之後的資料，不在檢查內。
    注意：融資月底值用「下個月第一個交易日那份表的前日餘額」——那份表是 t 之後才公布的，所以 cut 放在下個月第一個交易日（含）。"""
    full = _signals(prepare(days_all, twii, fxr, bfi, mg, today=today))
    ms = months or sorted(full)[::9]
    bad = 0
    for m in ms:
        nxt = next((d for d in days_all if d[:7] > m), None)
        if not nxt:
            continue
        cut = nxt     # 下個月第一個交易日那份融資表（含）以前的是真資料；之後的全換成垃圾
        tw2, fx2, b2, m2 = _garble_inputs(twii, fxr, bfi, mg, cut)
        sig = _signals(prepare(days_all, tw2, fx2, {d: b for d, b in b2.items()}, m2, today=today))
        for k in [x for x in full if x <= m]:
            if full[k] != sig.get(k):
                bad += 1
                log(f"  偷看：{m} 截斷後 {k} 的訊號變了 {full[k]} → {sig.get(k)}")
    return bad == 0, len(ms)


def leakcheck():
    daily_raw, twii, fxr, days_all, _ = load_inputs()
    fx = Fetcher()
    days = [d for d in days_all if d >= START]
    bfi, mg, _ = load_cached(fx, days)
    ok, n = leak_ok(days_all, twii, fxr, bfi, mg, dt.datetime.now(TPE).date())
    print(f"偷看檢查（真實資料）：{n} 個月，{'全部一致' if ok else '有不一致'}")
    return ok


# ───────────────────────── 封閉自我測試 ─────────────────────────

def _fake_bfi(d, k, fmt):
    roc = f"{int(d[:4]) - 1911}年{d[5:7]}月{d[8:]}日"
    fb, fs = 50_000_000_000 + k * 1_000_000, 49_000_000_000 - (k % 13) * 900_000_000
    tb, ts = 3_000_000_000, 2_500_000_000 + k * 1000
    db, ds = 4_000_000_000, 4_100_000_000
    hb, hs = 6_000_000_000, 5_000_000_000
    fdb, fds = 1_000_000, 400_000
    rows = [["自營商(自行買賣)", db, ds, db - ds], ["自營商(避險)", hb, hs, hb - hs], ["投信", tb, ts, tb - ts]]
    if fmt == "2016":
        rows.append(["外資及陸資", fb, fs, fb - fs])
        tot = [db + hb + tb + fb, ds + hs + ts + fs]
    else:
        rows += [["外資及陸資(不含外資自營商)", fb, fs, fb - fs], ["外資自營商", fdb, fds, fdb - fds]]
        tot = [db + hb + tb + fb, ds + hs + ts + fs]
    rows.append(["合計", tot[0], tot[1], tot[0] - tot[1]])
    data = [[r_[0]] + [f"{v:,}" for v in r_[1:]] for r_ in rows]
    return json.dumps(dict(stat="OK", date=_ymd(d), title=f"{roc} 三大法人買賣金額統計表", fields=["單位名稱", "買進金額", "賣出金額", "買賣差額"],
                           data=data), ensure_ascii=False).encode("utf-8")


def _fake_margin(d, k, old=False):
    prev = 200_000_000 + k * 37_000
    buy, sell, repay = 9_000_000 + k, 8_900_000, 63_000 + (k % 5)
    today = prev + buy - sell - repay
    row = ["融資金額(仟元)", f"{buy:,}", f"{sell:,}", f"{repay:,}", f"{prev:,}", f"{today:,}"]
    fields = ["項目", "買進", "賣出", "現金(券)償還", "前日餘額", "今日餘額"]
    if old:
        return json.dumps(dict(stat="OK", date=_ymd(d), creditFields=fields, creditList=[["融資(交易單位)", "1", "1", "0", "1", "1"], row]),
                          ensure_ascii=False).encode("utf-8")
    return json.dumps(dict(stat="OK", date=_ymd(d), tables=[dict(title="信用交易統計", fields=fields, data=[row]), {}]), ensure_ascii=False).encode("utf-8")


def _backfill_running():
    """正式回補在另一個行程跑時，data/raw/twmarket/ 本來就會變（這個檢查只在沒有回補時才有意義）。"""
    try:
        return any("gfd.twmarket" in pathlib.Path(f"/proc/{p}/cmdline").read_text(errors="ignore").replace("\0", " ")
                   and "--backfill" in pathlib.Path(f"/proc/{p}/cmdline").read_text(errors="ignore")
                   for p in __import__("os").listdir("/proc") if p.isdigit())
    except OSError:
        return False


def selftest():
    import shutil
    import tempfile
    fails = []

    def ok(cond, msg):
        print(("  OK   " if cond else "  FAIL ") + msg)
        if not cond:
            fails.append(msg)
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_twm_"))

    def snap():
        return sorted((str(p), p.stat().st_mtime_ns) for d in (OUT_DIR, CACHE) if d.exists() for p in d.rglob("*") if p.is_file())
    before = snap()
    try:
        # 合成交易日：2015-12-28 起 40 個月的平日（跳過每月 7 號當休市）
        base = dt.date(2015, 12, 28)
        days_all = []
        d = base
        while len(days_all) < 40 * 21:
            if d.weekday() < 5 and d.day != 7:
                days_all.append(d.isoformat())
            d += dt.timedelta(days=1)
        today = dt.date.fromisoformat(days_all[-1]) + dt.timedelta(days=30)
        days = [x for x in days_all if x >= START]
        MISSING = days[30]                       # 缺日：證交所回「沒有符合條件的資料」
        HOLIDAY_CHECK = days[-1]
        calls = []
        clock = [1000.0]
        sleeps = []

        def sleep(s):
            sleeps.append(s)
            clock[0] += s

        def getter(url):
            calls.append(url)
            clock[0] += 0.2
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            ymd = (q.get("dayDate") or q.get("date") or q.get("monthDate"))[0]
            iso = _iso(ymd)
            k = days.index(iso) if iso in days else 0
            if "BFI82U" in url:
                if iso == MISSING:
                    return 200, json.dumps(dict(stat="很抱歉，沒有符合條件的資料!"), ensure_ascii=False).encode("utf-8")
                return 200, _fake_bfi(iso, k, "2016" if iso < "2017-01-01" else "split")
            return 200, _fake_margin(iso, k, old=iso < "2016-06-01")
        fx = Fetcher(cache=tmp / "cache", getter=getter, sleep=sleep, clock=lambda: clock[0], today=today, log=lambda *a: None)
        # (1) 成功：解析兩種格式、對帳、速率
        for x in days[:3] + [days[300]]:
            fx.get("bfi", _ymd(x))
        b16 = parse_bfi(fx.cached("bfi", _ymd(days[0]))[1])
        b18 = parse_bfi(fx.cached("bfi", _ymd(days[300]))[1])
        ok(b16["fmt"] == "2016" and b18["fmt"] == "split", "2016 單列外資與之後拆兩列的格式都認得")
        ok(b16["check"] == 0 and b18["check"] == 0, "三大法人：分項加總＝合計列（逐元）")
        ok(b18["foreign"] == b18["foreign_ex"] + b18["foreign_dealer"] and b18["foreign_dealer"] == 600_000, "外資＝外資及陸資(不含外資自營商)＋外資自營商")
        ok(all(s > 0 for s in sleeps) and len(sleeps) >= 3 and min(sleeps) + 0.2 >= MIN_GAP - 1e-9,
           f"速率：每次請求前等到距上一次 ≥ {MIN_GAP} 秒（等了 {len(sleeps)} 次）")
        n0 = len(calls)
        fx.get("bfi", _ymd(days[0]))
        ok(len(calls) == n0, "快取：已有的日子不重抓")
        raw = (tmp / "cache" / "bfi" / days[0][:4] / f"{_ymd(days[0])}.json").read_bytes()
        ok(raw == _fake_bfi(days[0], 0, "2016"), "原始回應逐字存檔（抽查對照用）")
        m_old = parse_margin(json.loads(_fake_margin(days[1], 1, old=True)))
        m_new = parse_margin(json.loads(_fake_margin(days[1], 1)))
        ok(m_old == m_new and m_new["check"] == 0, "融資：新舊兩種格式結果相同，今日＝前日＋買進−賣出−現金償還")
        # (2) 格式變化：欄位改名 → FormatError，不寫快取
        bad = json.dumps(dict(stat="OK", fields=["名稱", "買", "賣", "差"], data=[["外資", "1", "1", "0"]])).encode()
        fx2 = Fetcher(cache=tmp / "cache2", getter=lambda u: (200, bad), sleep=sleep, clock=lambda: clock[0], today=today, log=lambda *a: None)
        st, obj = fx2.get("bfi", _ymd(days[5]))
        try:
            parse_bfi(obj)
            ok(False, "格式變化要拋 FormatError")
        except FormatError:
            ok(True, "格式變化（欄位改名）→ FormatError，不會默默算成 0")
        try:
            classify(200, json.dumps(dict(stat="系統忙碌中")).encode())
            ok(False, "不認得的 stat 要拋錯")
        except FormatError:
            ok(True, "不認得的 stat → FormatError")
        # (3) 封鎖頁：非 JSON 與 403 都停下；之後 24 小時不再送請求
        html_page = "<html><body>您的網路連線已被暫停</body></html>".encode("utf-8")
        cnt = []

        def blocked_getter(u):
            cnt.append(u)
            return 200, html_page
        fx3 = Fetcher(cache=tmp / "cache3", getter=blocked_getter, sleep=sleep, clock=lambda: clock[0], today=today, log=lambda *a: None,
                      wall=lambda: dt.datetime(2026, 1, 5, 10, 0, tzinfo=TPE))
        try:
            fx3.get("bfi", _ymd(days[9]))
            ok(False, "封鎖頁要拋 Blocked")
        except Blocked:
            ok(not (tmp / "cache3" / "bfi" / days[9][:4] / f"{_ymd(days[9])}.json").exists(), "封鎖頁 → Blocked，不寫快取")
        try:
            fx3.get("bfi", _ymd(days[10]))
            ok(False, "封鎖後要冷卻")
        except Blocked:
            ok(len(cnt) == 1, "被封鎖後 24 小時內不再送任何請求（blocked.json）")
        try:
            classify(403, b"Forbidden")
            ok(False, "403 要拋 Blocked")
        except Blocked:
            ok(True, "HTTP 403 → Blocked")
        # (4) 回補：全部日子；缺日與「近幾天沒資料」
        lim = Fetcher(cache=tmp / "cache", getter=getter, sleep=sleep, clock=lambda: clock[0], today=today, log=lambda *a: None)
        fake_daily = {"^TWII": dict(dates=days_all, closes=[10000 + 3 * i + (400 if i % 50 == 0 else 0) * (-1) ** i for i in range(len(days_all))])}
        backfill(log=lambda *a: None, fetcher=lim, daily=fake_daily)
        ok(lim.cached("bfi", _ymd(MISSING)) == ("nodata", lim.cached("bfi", _ymd(MISSING))[1]), "缺日：舊的「沒有資料」當定案，不再重問")
        near = Fetcher(cache=tmp / "cache", getter=getter, today=dt.date.fromisoformat(MISSING) + dt.timedelta(days=2), log=lambda *a: None)
        ok(near.cached("bfi", _ymd(MISSING)) is None, "近 5 天內的「沒有資料」不當定案（可能只是還沒公布）")
        n1 = len(calls)
        backfill(log=lambda *a: None, fetcher=lim, daily=fake_daily)
        ok(len(calls) == n1, "回補可中斷續抓：第二次跑不再送請求")
        mreq = sorted(p.stem for p in (tmp / "cache" / "margin").glob("*/*.json"))
        firsts = month_first_days(days)
        ok(all(_ymd(x) in mreq for x in firsts), f"融資月口徑：每個月第一個交易日都有（{len(mreq)} 份表）")
        # (5) 整理：缺日的月份不出月合計、品質列出缺日；月合計＝日加總
        twii = dict(dates=days_all, c=[float(c) for c in fake_daily["^TWII"]["closes"]])
        fxr = dict(dates=days_all, c=[30 + (i % 17) * 0.05 for i in range(len(days_all))])
        bfi, mg, badl = load_cached(lim, days)
        # 請求日和表上的日期不同（休市日拿到別天的表）→ 那份表不用、記進品質紀錄；日期相同或表上沒寫日期的照用
        stale_day = next(x for x in sorted(mg) if x in days and days.index(x) > 0 and "tables" in json.loads(lim.path("margin", _ymd(x)).read_bytes()))
        stale_p = lim.path("margin", _ymd(stale_day))
        stale_keep = stale_p.read_bytes()
        so = json.loads(stale_keep)
        prev_day = days[days.index(stale_day) - 1]
        so["tables"][0]["title"] = f"{int(prev_day[:4]) - 1911}年{prev_day[5:7]}月{prev_day[8:]}日 信用交易統計"
        stale_p.write_bytes(json.dumps(so, ensure_ascii=False).encode("utf-8"))
        _, mg_s, bad_s = load_cached(lim, days)
        ok(stale_day not in mg_s and len(mg_s) == len(mg) - 1 and any(stale_day in b and prev_day in b and "不用" in b for b in bad_s), "融資表上的日期不是請求日（標題）→ 不用那份表並記下來")
        so = json.loads(stale_keep)
        so["date"] = _ymd(prev_day)
        stale_p.write_bytes(json.dumps(so, ensure_ascii=False).encode("utf-8"))
        _, mg_s, bad_s = load_cached(lim, days)
        ok(stale_day not in mg_s and any(stale_day in b and "不用" in b for b in bad_s), "融資表上的日期不是請求日（date 欄）→ 不用那份表並記下來")
        so = json.loads(stale_keep)
        so["tables"][0]["title"] = f"{int(stale_day[:4]) - 1911}年{stale_day[5:7]}月{stale_day[8:]}日 信用交易統計"
        stale_p.write_bytes(json.dumps(so, ensure_ascii=False).encode("utf-8"))
        _, mg_s, bad_s = load_cached(lim, days)
        ok(mg_s == mg and bad_s == badl, "融資表標題的日期等於請求日 → 照用，結果不變")
        stale_p.write_bytes(stale_keep)
        ok(margin_table_date(dict(tables=[dict(title="115年12月01日 信用交易統計", fields=["x"])])) == "2026-12-01" and margin_table_date(dict(date="20261201")) == "2026-12-01"
           and margin_table_date(dict(creditFields=["x"])) is None and margin_table_date(dict(tables=[dict(title="115年13月40日", fields=["x"])])) is None, "融資表日期的解析（民國標題、date 欄、舊格式沒有日期、不存在的日期）")
        ctx = prepare(days_all, twii, fxr, bfi, mg, today=today)
        site = build_site(ctx, [dict(date=days[40], src="lib", name="測試事件", cat="測試", note="")], {days[60]: [dict(title="測試新聞", url="")]}, badl)
        q = site["quality"]
        ok(q["bfi_missing"] == 1 and q["bfi_missing_list"] == [MISSING], "品質：缺日列出來")
        mm = next(x for x in site["months"] if x["m"] == MISSING[:7])
        ok(mm["fgn"] is None, "缺日的那個月不出外資月合計（不會少算）")
        m2 = next(x for x in site["months"] if x["m"] == days[300][:7])
        s2 = sum(bfi[x]["foreign"] for x in days if x[:7] == m2["m"]) / YI
        ok(abs(m2["fgn"] - round(s2, 1)) < 1e-9, "月合計＝日加總")
        # 融資：月底值＝下個月第一份表的前日餘額
        last_of = [x for x in days if x[:7] == days[300][:7]][-1]
        nxt = days[days.index(last_of) + 1]
        ok(abs(m2["margin"] - round(mg[nxt]["prev"] / YI_K, 2)) < 1e-9, "融資月底值＝下個月第一個交易日那份表的「前日餘額」")
        ok(not q["margin_check_bad"] and not q["bfi_check_bad"], "合成資料對帳全部相符")
        # (5b) 融資：交易日曆落後融資表、或中間缺日時，前日餘額不放錯日（2026-12-05）
        def old_points(mg_, cal_):               # 修正前的算法（對照用）：只在日曆裡找前一個交易日
            o = {}
            for x in sorted(mg_):
                j = bisect.bisect_left(cal_, x) - 1
                if j >= 0:
                    o[cal_[j]] = (mg_[x]["prev"] / YI_K, "final")
                if x not in o:
                    o[x] = (mg_[x]["today"] / YI_K, "provisional")
            return o
        ok(len(mg) > 30 and margin_points(mg, days_all) == old_points(mg, days_all), f"融資：日曆完整時和修正前的算法逐項相同（{len(mg)} 份表）")
        T = ["2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04",
             "2026-12-05", "2026-12-07", "2026-12-08"]      # 真正的交易日；12-05 是補行交易的週六（日常更新不抓週末 → 沒有表）
        SAT, REV = "2026-12-05", {"2026-12-02": 24}       # REV：證交所事後修正，那天表上的今日餘額和隔天那份表的前日餘額差 24 仟元
        bal = {x: 430_000_000 + 2_345_678 * i + 9_001 * i * i for i, x in enumerate(T)}      # 每天真正的最終餘額（仟元）
        tm = {x: dict(prev=bal[T[i - 1]], today=bal[x] + REV.get(x, 0)) for i, x in enumerate(T) if i and x != SAT}

        def want(final, prov):
            return {**{x: (bal[x] / YI_K, "final") for x in final}, **{x: (tm[x]["today"] / YI_K, "provisional") for x in prov}}

        def lagged(cal_to, tab_to, drop=(), hole=()):      # 日曆只到 cal_to、融資表到 tab_to；drop＝沒抓到的表，hole＝日曆中間缺的日子
            return margin_points({x: v for x, v in tm.items() if x <= tab_to and x not in drop}, [x for x in T if x <= cal_to and x not in hole])
        ok(margin_points(tm, T) == old_points(tm, T) == want(T[:7] + [SAT, "2026-12-07"], ["2026-12-04", "2026-12-08"]),
           "融資：日曆完整（含補行交易的週六）時和修正前相同；週六沒有表 → 週五只有輔助數字")
        ok(lagged("2026-12-02", "2026-12-03") == want(T[:6], ["2026-12-03"]),
           "融資：日曆落後 1 天 → 每一天都是自己的最終餘額（隔天的表修正過 24 仟元也照放，兩天是連續的日曆日）")
        b3 = lagged("2026-11-30", "2026-12-03")
        ok(b3 == want(T[:6], ["2026-12-03"]) and b3["2026-11-30"][0] == bal["2026-11-30"] / YI_K,
           "融資：日曆落後 3 天、跨月 → 11 月底＝12-01 那份表的前日餘額，不是更晚的表")
        ok(old_points({x: v for x, v in tm.items() if x <= "2026-12-03"}, T[:4])["2026-11-30"][0] == bal["2026-12-02"] / YI_K,
           "（對照）修正前同一組資料會把 12-02 的餘額放到 11-30")
        c3 = prepare(T[:4], dict(dates=T[:4], c=[27000.0 + i for i in range(4)]), dict(dates=T[:4], c=[31.0] * 4), {},
                     {x: v for x, v in tm.items() if x <= "2026-12-03"}, today=dt.date(2026, 12, 5))
        ok(c3["months"][-1]["m"] == "2026-11" and c3["months"][-1]["margin"] == round(bal["2026-11-30"] / YI_K, 2)
           and c3["months"][-1]["margin_flag"] == "final" and c3["daily"]["margin"][-1] == round(bal["2026-11-30"] / YI_K, 2),
           "融資：日曆落後跨月時，月彙總的 11 月底值與日線最後一天都是 11-30 的最終餘額")
        ok(lagged("2026-11-26", "2026-11-30") == want(T[:3], ["2026-11-30"]),
           "融資：日曆停在週四、表到下週一 → 週五的今日餘額＝週一的前日餘額（一仟元不差），週五拿到最終餘額")
        tr = {x: (dict(v, today=v["today"] + 24) if x == "2026-11-27" else v) for x, v in tm.items() if x <= "2026-11-30"}
        ok(margin_points(tr, T[:2]) == {**want(T[:2], ["2026-11-30"]), "2026-11-27": (tr["2026-11-27"]["today"] / YI_K, "provisional")}
           and margin_points(tr, T[:4])["2026-11-27"] == (bal["2026-11-27"] / YI_K, "final"),
           "融資：同上但週五的今日餘額事後被修正 24 仟元 → 分不出是修正還是週六有交易，週五只留輔助數字；日曆補齊後換成最終餘額")
        ok(lagged("2026-12-03", "2026-12-08") == want(T[:7] + ["2026-12-07"], ["2026-12-04", "2026-12-08"]),
           "融資：中間有補行交易的週六（沒有表、日曆也還沒有）→ 週一那份表的前日餘額不放到週五，週五留輔助數字")
        ok(lagged("2026-11-30", "2026-12-03", drop=["2026-12-02"]) == want(T[:4], ["2026-12-01", "2026-12-03"]),
           "融資：兩份表之間缺一天（12-02 沒抓到）而日曆落後 → 12-03 的前日餘額不放，12-01 留輔助數字、12-02 沒有值")
        ok(lagged("2026-12-03", "2026-12-03", drop=["2026-12-02"]) == want(T[:4] + ["2026-12-02"], ["2026-12-01", "2026-12-03"]),
           "融資：同樣缺 12-02 的表但日曆完整 → 12-03 的前日餘額放在 12-02（和修正前相同）")
        ok(lagged("2026-12-03", "2026-12-03", hole=["2026-12-01"]) == want(T[:6], ["2026-12-03"]),
           "融資：日曆中間缺一天（那天有表）→ 隔天那份表的前日餘額放在缺的那一天，不放到更早的日子")
        rnd, wrong, n_final = random.Random(20261205), 0, 0
        for _ in range(300):                     # 任意缺表 × 日曆截在任何一天 × 日曆中間缺日（只缺有表的日子）
            sub = {x: v for x, v in tm.items() if rnd.random() < 0.8}
            for k in range(len(T) + 1):
                got = margin_points(sub, [x for x in T[:k] if x not in sub or rnd.random() < 0.85])
                n_final += sum(1 for v in got.values() if v[1] == "final")
                wrong += sum(1 for x, v in got.items() if v != ((bal[x] / YI_K, "final") if v[1] == "final" else (sub[x]["today"] / YI_K, "provisional")))
        ok(wrong == 0 and n_final > 5000, f"融資：300 組缺表 × 各種落後與缺日的日曆，放進去的 {n_final} 個最終餘額沒有一個放錯日")
        # (5c) 月彙總的「完整」：資料要到那個月最後一個交易日才算（2026-12-07 修正）。原本只看日曆月份過了沒有：月初日線還停在
        #      上個月下旬時，上個月就被當成完整，月報酬、外資月合計、月底匯率與融資都拿「不是月底」的那一天算，還進了描述性關係。
        CD, d = [], dt.date(2026, 8, 3)          # 真正的交易日：2026-08-03～2026-12-04 的平日，扣掉 09-28～09-30（放在月底的連假）
        while d <= dt.date(2026, 12, 4):
            if d.weekday() < 5 and not "2026-09-28" <= d.isoformat() <= "2026-09-30":
                CD.append(d.isoformat())
            d += dt.timedelta(days=1)
        cb = {x: 500_000_000 + 1_234_567 * i + 7_001 * i * i for i, x in enumerate(CD)}      # 每天真正的最終融資餘額（仟元）

        def mon(cal_to, today_, tabs=(), rev=()):
            """日線到 cal_to、手上有 tabs 這幾天的融資表（rev＝今日餘額事後被修正的日子）、今天是 today_ → ({月: 月彙總列}, ctx)。"""
            dd = [x for x in CD if x <= cal_to]
            mg_ = {x: dict(prev=cb[CD[CD.index(x) - 1]], today=cb[x] + (24 if x in rev else 0), check=0) for x in tabs}
            bf_ = {x: dict(foreign=(i % 7 - 3) * 1_000_000_000, check=0, fmt="split") for i, x in enumerate(dd)}
            c_ = prepare(dd, dict(dates=dd, c=[20000.0 + 37 * CD.index(x) for x in dd]), dict(dates=dd, c=[31.0 + 0.01 * CD.index(x) for x in dd]),
                         bf_, mg_, today=dt.date.fromisoformat(today_))
            return {x["m"]: x for x in c_["months"]}, c_

        def done(*a, **k):
            return [m for m, x in mon(*a, **k)[0].items() if x["complete"]]
        A = ["2026-08", "2026-09", "2026-10"]
        late = ["2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02"]
        ok(all(done("2026-11-26", t) == A for t in ("2026-12-01", "2026-12-02", "2026-12-03")),
           "月彙總：今天是 12 月 1～3 日、日線只到 11 月倒數第 3 個交易日（11-26）→ 11 月不算完整（修正前會算）")
        rows_l, c_l = mon("2026-11-26", "2026-12-03", tabs=late)
        ok([m for m, x in rows_l.items() if x["complete"]] == A, "月彙總：同上而且之後每天的融資表都有 → 仍不算（11 月還有交易日是日線沒有的）")
        full = mon("2026-12-04", "2026-12-07", tabs=CD[1:])[0]
        s_l = build_site(c_l, [], {})["months"][-1]
        ok(rows_l["2026-11"]["twii"] != full["2026-11"]["twii"] and rows_l["2026-11"]["fgn"] != full["2026-11"]["fgn"]
           and rows_l["2026-10"]["fwd1"] is None and "2026-11" not in _signals(c_l)
           and relations(c_l)[0][1]["n"] == 2            # 外資 vs 大盤報酬：只有 9、10 兩個月（8 月沒有上個月底的基準）；把 11 月算進去會是 3
           and s_l["m"] == "2026-11" and s_l["complete"] is False,
           "月彙總：沒到月底的 11 月（指數、外資合計都和真正的月底不同）不進描述性關係、不當 10 月的「之後 1 個月」，site.json 標 complete=false")
        ok(done("2026-12-01", "2026-12-02") == A + ["2026-11"] and [m for m, x in full.items() if x["complete"]] == A + ["2026-11"],
           "月彙總：日線已經有 12 月的交易日 → 11 月完整（12 月是當月，不算）")
        r2 = mon("2026-11-30", "2026-12-02", tabs=["2026-11-02", "2026-12-01"])[0]      # 11-02 那份表＝10 月底的最終餘額（算月增率用）
        ok(r2["2026-11"]["complete"] and r2["2026-11"]["margin_flag"] == "final" and r2["2026-11"]["margin"] == round(cb["2026-11-30"] / YI_K, 2)
           and all(r2["2026-11"][k] == full["2026-11"][k] for k in ("twii", "twii_ret", "fgn", "fx", "twd_chg", "margin", "margin_chg"))
           and done("2026-11-30", "2026-12-07", tabs=["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]) == A + ["2026-11"],
           "月彙總：日線到 11-30、有 12-01 的融資表（連續的日曆日）→ 11 月完整，每個數字都和日線補齊後相同；之後幾天的表也有時（看的是下一份，不是最後一份）一樣")
        ok(done("2026-11-30", "2026-12-01") == A and done("2026-11-30", "2026-12-01", tabs=["2026-11-30"]) == A,
           "月彙總：日線到 11-30 但之後沒有任何資料 → 先不算（隔天的融資表或日線一到就算）")
        ok(done("2026-10-30", "2026-11-02") == A[:2] and done("2026-10-30", "2026-11-03", tabs=["2026-10-30", "2026-11-02"]) == A,
           "月彙總：月底是週末（10-31 週六）、日線到 10-30 → 沒有 11 月的資料時先不算；11-02 那份融資表的前日餘額＝10-30 的今日餘額（一仟元不差）就算")
        ok(done("2026-10-30", "2026-11-03", tabs=["2026-10-30", "2026-11-02"], rev=["2026-10-30"]) == A[:2]
           and done("2026-11-02", "2026-11-03", tabs=["2026-10-30", "2026-11-02"], rev=["2026-10-30"]) == A,
           "月彙總：同上但 10-30 的今日餘額事後被修正（分不出是修正還是週六補行交易）→ 先不算；日線有 11 月的交易日後就算")
        ok(done("2026-09-25", "2026-10-01") == A[:1] and done("2026-09-25", "2026-10-02", tabs=["2026-09-25", "2026-10-01"]) == A[:2]
           and done("2026-10-01", "2026-10-02") == A[:2],
           "月彙總：月底是連假（09-28～09-30 休市）、日線到 09-25 → 先不算；10-01 那份融資表對得上、或日線有 10 月的交易日後就算")
        ok(done("2026-12-02", "2026-11-30") == A and done("2026-12-02", "2026-11-30", tabs=CD[1:]) == A
           and all("2026-12" not in done("2026-12-04", t, tabs=CD[1:]) for t in ("2026-12-04", "2026-12-07", "2026-12-31")),
           "月彙總：當月永遠不算完整（時鐘慢、資料已經有下個月的日子時也一樣；12 月沒有之後的資料也不算）")
        ok(done("2026-11-10", "2026-12-03", tabs=[x for x in CD if "2026-11-10" <= x <= "2026-12-02"]) == A and done("2026-11-10", "2026-12-25") == A
           and done("2026-11-27", "2026-12-02", tabs=["2026-11-27", "2026-12-01"]) == A,
           "月彙總：日線落後很多天（到 11-10）→ 11 月不算；日線到 11-27、11-30 的融資表沒抓到、只有 12-01 的 → 餘額對不上，也不算")
        cur_s, last_s = today.isoformat()[:7], days[-1][:7]
        hist = [x for x in ctx["months"] if x["m"] < last_s]
        ok(len(hist) >= 38 and all(x["complete"] for x in hist) and last_s < cur_s and not ctx["months"][-1]["complete"],
           f"月彙總：歷史月份（日線已有之後月份的交易日）{len(hist)} 個月全部完整，和修正前相同；日線最後那個月之後沒有資料，不算")
        ok(any(a["news"] for a in site["anomalies"]) or days[60] not in [a["date"] for a in site["anomalies"]], "異常日附上當天新聞（有的話）")
        ok(site["marks"] and any(m["src"] == "lib" for m in site["marks"]), "事件標註進得去")
        # (6) 偷看檢查
        good, n = leak_ok(days_all, twii, fxr, bfi, mg, today, log=lambda *a: None)
        ok(good and n > 3, f"偷看檢查：{n} 個月，截斷之後的資料換成垃圾，當月以前的訊號不變")
        # 反向驗證：故意讓排名偷看未來 → 檢查要抓得到
        global HIST_WIN
        saved = past_rank_flags
        try:
            def peeking(g):
                return [None if v is None else bool(v >= _quantile([x for x in g if x is not None], 2 / 3)) for v in g]
            globals()["past_rank_flags"] = peeking
            caught, _ = leak_ok(days_all, twii, fxr, bfi, mg, today, log=lambda *a: None)
            ok(not caught, "偷看檢查抓得到偷看（排名改用全期資料時會失敗）")
        finally:
            globals()["past_rank_flags"] = saved
        # (7) 隨機月份對照：完全相同的兩條序列 → 相關 1、超出範圍
        xs = [math.sin(i * 1.7) + (i % 5) * 0.3 for i in range(60)]
        rel = relation("t", xs, list(xs), unit_note="")
        ok(rel["r"] == 1.0 and rel["outside"] and rel["shifts"] == 60 - 2 * MIN_SHIFT + 1, "隨機月份對照：環狀平移、相同序列相關 1 且超出範圍")
        # (8) 日常更新：最多 10 次；今天 16:00 前不問今天的三大法人、融資不問今天
        cnt2 = []

        def g2(u):
            cnt2.append(u)
            return getter(u)
        fx4 = Fetcher(cache=tmp / "cache4", getter=g2, sleep=sleep, clock=lambda: clock[0], today=dt.date(2026, 3, 18), max_requests=UPDATE_MAX, log=lambda *a: None)
        try:
            update(log=lambda *a: None, fetcher=fx4, now=dt.datetime(2026, 3, 18, 7, 30, tzinfo=TPE))
        except LimitReached:
            pass
        ok(len(cnt2) <= UPDATE_MAX, f"日常更新最多 {UPDATE_MAX} 次請求（這次 {len(cnt2)}）")
        ok(not any("20260318" in u for u in cnt2), "早上的日常更新不問今天（還沒公布）")
        # (8b) 日常更新遇到平日休市與認不得的回應（2026-12-07；上線以來還沒遇過平日休市，第一次是 2027-01-01）
        HOL, ODD = "2027-01-01", "2026-12-31"
        nodata_b = json.dumps(dict(stat="很抱歉，沒有符合條件的資料!"), ensure_ascii=False).encode("utf-8")
        odd_b = json.dumps(dict(stat="系統維護中，請稍後再試"), ensure_ascii=False).encode("utf-8")
        seen, stamps = [], []

        def g8(u, odd=()):
            seen.append(u)
            stamps.append(clock[0])
            iso = _iso((urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get("dayDate") or urllib.parse.parse_qs(urllib.parse.urlparse(u).query)["date"])[0])
            if iso == HOL:
                return 200, nodata_b
            if iso in odd:
                return 200, odd_b
            return 200, (_fake_bfi(iso, 5, "split") if "BFI82U" in u else _fake_margin(iso, 5))
        now8 = dt.datetime(2027, 1, 5, 18, 0, tzinfo=TPE)
        win = [x for x in (dt.date(2026, 12, 22) + dt.timedelta(days=i) for i in range(15)) if x.weekday() < 5]

        def f8(cache, getter_, today_=now8.date()):
            return Fetcher(cache=tmp / cache, getter=getter_, sleep=sleep, clock=lambda: clock[0], today=today_, max_requests=UPDATE_MAX, log=lambda *a: None)
        for name in ("c8a", "c8b"):                                    # 先放好 12-30 以前的快取，只剩年底年初幾天要抓
            pre = Fetcher(cache=tmp / name, getter=g8, sleep=sleep, clock=lambda: clock[0], today=now8.date(), log=lambda *a: None)
            for x in win:
                if x.isoformat() <= "2026-12-30":
                    pre.get("bfi", _ymd(x.isoformat()))
                    pre.get("margin", _ymd(x.isoformat()))
        seen.clear()
        stamps.clear()
        fa = f8("c8a", g8)
        n8 = update(log=lambda *a: None, fetcher=fa, now=now8)
        after = ["2027-01-04", "2027-01-05"]
        ok(n8 == 7 and not LAST_UNKNOWN and all(fa.cached("bfi", _ymd(x)) and fa.cached("bfi", _ymd(x))[0] == "ok" for x in after)
           and all(fa.cached("margin", _ymd(x)) and fa.cached("margin", _ymd(x))[0] == "ok" for x in (ODD, "2027-01-04")),
           f"休市日（{HOL}）回「沒有符合條件的資料」→ 不中斷：後面的日子（01-04、01-05 的三大法人、之後的融資）照抓（{n8} 次請求）")
        bfi8, mg8, bad8 = load_cached(fa, [x.isoformat() for x in win])
        ok(HOL not in bfi8 and HOL not in mg8 and not bad8 and fa.cached("bfi", _ymd(HOL)) is None and fa.cached("margin", _ymd(HOL)) is None,
           "休市日：不當成資料（三大法人、融資都沒有那一天），近 5 天內也不當定案")
        seen.clear()
        n8b = update(log=lambda *a: None, fetcher=f8("c8a", g8), now=now8)
        ok(n8b == 2 and all(_ymd(HOL) in u for u in seen), f"休市日：同一天再更新只重問休市那天（三大法人＋融資 {n8b} 次），其他日子不重抓")
        seen.clear()
        later = dt.datetime(2027, 1, 7, 18, 0, tzinfo=TPE)
        update(log=lambda *a: None, fetcher=f8("c8a", g8, later.date()), now=later)
        ok(not any(_ymd(HOL) in u for u in seen), "休市日：過了 5 天以後「沒有資料」當定案，不再重問")
        seen.clear()
        stamps.clear()
        fb = f8("c8b", lambda u: g8(u, odd=(ODD,)))
        try:
            n8c = update(log=lambda *a: None, fetcher=fb, now=now8)
            raised = None
        except Exception as e:  # noqa: BLE001
            n8c, raised = -1, e
        ok(raised is None and n8c == 7 and LAST_UNKNOWN == [f"三大法人 {ODD}：證交所 stat＝'系統維護中，請稍後再試'", f"融資 {ODD}：證交所 stat＝'系統維護中，請稍後再試'"]
           and all(fb.cached("bfi", _ymd(x)) and fb.cached("bfi", _ymd(x))[0] == "ok" for x in after),
           f"認不得的回應（stat 不在 NODATA_RE 裡）：不拋錯、記下那一天，後面的日子照抓（{n8c} 次；{raised!r}）")
        bfi8, mg8, _ = load_cached(fb, [x.isoformat() for x in win])
        ok(not (tmp / "c8b" / "bfi" / "2026" / f"{_ymd(ODD)}.json").exists() and fb.cached("bfi", _ymd(ODD)) is None and ODD not in bfi8 and ODD not in mg8,
           "認不得的回應：不寫快取、絕不當成資料")
        s8 = note_unknown(dict(quality=dict(days=1)), LAST_UNKNOWN)
        ok(s8["quality"]["unknown_responses"] == LAST_UNKNOWN and note_unknown(dict(quality=dict(days=1)), []) == dict(quality=dict(days=1)),
           "認不得的回應寫進品質紀錄 quality.unknown_responses；沒有時不加這個鍵（site.json 不變）")
        ok(all(b - a >= MIN_GAP - 1e-9 for a, b in zip(stamps, stamps[1:])), f"速率：跳過認不得的回應後，請求之間仍 ≥ {MIN_GAP} 秒（{len(stamps)} 次）")
        seen.clear()
        stamps.clear()
        fz = Fetcher(cache=tmp / "c8z", getter=lambda u: (seen.append(u) or stamps.append(clock[0]) or (200, odd_b)), sleep=sleep, clock=lambda: clock[0],
                     today=now8.date(), max_requests=UPDATE_MAX, log=lambda *a: None)
        nz = update(log=lambda *a: None, fetcher=fz, now=now8)
        ok(nz == UPDATE_MAX == len(seen) and len(LAST_UNKNOWN) == UPDATE_MAX and not (tmp / "c8z" / "bfi").exists() and not (tmp / "c8z" / "margin").exists()
           and all(b - a >= MIN_GAP - 1e-9 for a, b in zip(stamps, stamps[1:])),
           f"每個回應都認不得：仍最多 {UPDATE_MAX} 次請求、間隔照速率限制、一份都不寫快取（{len(seen)} 次）")
        try:
            update(log=lambda *a: None, fetcher=Fetcher(cache=tmp / "c8y", getter=lambda u: (200, html_page), sleep=sleep, clock=lambda: clock[0],
                                                       today=now8.date(), max_requests=UPDATE_MAX, log=lambda *a: None, wall=lambda: now8), now=now8)
            ok(False, "封鎖頁在日常更新裡仍要整批停下")
        except Blocked:
            ok(True, "封鎖頁在日常更新裡仍整批停下（只有認不得的 stat 改成跳過）")
        # (9) 不寫正式 data/（整個自我測試前後比對 data/twmarket/ 與 data/raw/twmarket/ 的檔案清單與修改時間）
        ok(before == snap() or _backfill_running(), "自我測試沒有寫正式 data/twmarket/、data/raw/twmarket/")
        md = markdown(site)
        ok("每年一覽" in md and "相關不等於因果" in md, "--md 有每年一覽與「相關不等於因果」")
        ok(HOLIDAY_CHECK in site["daily"]["dates"], "日資料涵蓋到最後一個交易日")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("SELFTEST " + ("PASSED" if not fails else f"FAILED（{len(fails)}）"))
    return not fails


def main(argv=None):
    ap = argparse.ArgumentParser(description="台股資金面：大盤、外資、新台幣、融資餘額")
    ap.add_argument("--plan", action="store_true", help="估計還要幾次請求（不連網）")
    ap.add_argument("--backfill", action="store_true", help="首次大量回補（手動）")
    ap.add_argument("--md", action="store_true", help="印出給團隊的文字摘要（Markdown）")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--leakcheck", action="store_true")
    ap.add_argument("--check", metavar="YYYY-MM-DD", help="抽查一天（只讀快取）")
    ap.add_argument("--check-month", metavar="YYYY-MM", help="月報對照日加總（1 次證交所請求）")
    a = ap.parse_args(argv)
    if a.selftest:
        return 0 if selftest() else 1
    if a.leakcheck:
        return 0 if leakcheck() else 1
    if a.check:
        check(a.check)
        return 0
    if a.check_month:
        return 0 if check_month(a.check_month) else 1
    if a.md:
        site, _ = make_site()
        sys.stdout.write(markdown(site))
        return 0
    if a.plan:
        fx = Fetcher()
        days = trading_days(load_daily())
        need = plan(fx, days)
        print(f"交易日 {len(days)} 天；還要 {len(need)} 次（三大法人 {sum(k == 'bfi' for k, _ in need)}、融資 {sum(k == 'margin' for k, _ in need)}）＋異常日融資約 40 次")
        return 0
    if a.backfill:
        try:
            backfill()
        except Blocked as e:
            print(f"[twmarket] 停下：{e}")
            return 2
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
