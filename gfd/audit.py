"""數字稽核（2026-11-26，規格 K）：機構檔案與熱錢部位兩個分頁上的數字，由獨立程式從原始申報／原始檔重算後逐項比對。

為什麼：擁有者要把這些數字拿去研究會議報告（「驗證每項數字」）。之前的驗收只是抽查；這裡做成每次資料更新都會重跑的全面稽核。
原則（規格 K）：
  1. 獨立重算：gfd/audit_13f.py、audit_nport.py、audit_shorts.py、audit_cot.py、audit_cite.py 各自寫最小的解析器讀原始檔，
     不呼叫 inst13f／inst13f_profiles／nport／shorts／cot／cot_long／sic 的解析與計算函式（只 import 它們的常數＝設定；設定本身由 F 類另查）。
  2. 逐項：每個檢查一筆紀錄 {id、類別、機構／標的、期間、頁面上的值、重算值、差、容許誤差、結果、原始來源、說明}；
     結果只有 通過／不符／無法驗證（另有「已揭露的差異」：封面總值對帳超過 ±0.5% 而網站 coverage 已註明的，不算不符）。
  3. 不藏：不符與無法驗證全部列在網頁與 CSV；容許誤差事前寫死在 gfd/audit_core.py，不因結果調整。
  4. 發現不符不改網站程式，列出來由主對話決定。
類別：13f（A）、nport（B）、shorts（C）、cot（D）、cite（E，知識檔出處）、config（F，設定表本身）、holdings／bs／alloc（G）、
      five（H，每家機構的五大市場卡）、brknote（I，波克夏債券附註）、hfagg（J，熱錢部位分頁的對沖基金業整體卡）；H～J 的檢查清單寫在 gfd/audit_five.py、audit_hfagg.py 檔頭。
      infer（P，推論分頁的推論 1／3／4）、infertest（Q，推論分頁的兩個事前登記檢定）：檢查清單寫在 gfd/audit_infer.py、audit_infertest.py 檔頭（2026-11-28）。

指令：
  python3 -m gfd.audit                  全部離線檢查（約 2～3 分鐘），寫 data/audit/site.json、audit_checks.csv
  python3 -m gfd.audit --only 13f       只跑一類（13f|nport|shorts|cot|holdings|bs|alloc|five|brknote|hfagg|infer|infertest|cite|config；只印結果、不寫檔）
  python3 -m gfd.audit --online         另外連線核對知識檔出處（抓一般網頁，不連 SEC／Yahoo／CFTC；結果存 data/audit/cite_online.json，之後的離線執行會一起列）
  python3 -m gfd.audit --md             摘要＋全部不符／無法驗證的 Markdown（讀上一次的 data/audit/site.json，不重算）
  python3 -m gfd.audit --selftest       封閉自我測試（假原始檔、不連網、不寫正式 data/）
有不符時 exit code 2。analyze 時呼叫 build()：輸入指紋沒變就沿用上一次的結果；失敗只記 SOFT_FAILS("audit")。
只用標準庫。
"""
import argparse
import collections
import csv
import datetime as dt
import hashlib
import io
import json
import os
import pathlib
import re
import sys
import tempfile
import time

from . import audit_core as K

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = DATA / "audit"
KNOW = ROOT / "settings" / "knowledge"
VERSION = "audit-1"
TPE = dt.timezone(dt.timedelta(hours=8))
CATS = ("13f", "nport", "shorts", "cot", "holdings", "bs", "alloc", "five", "brknote", "hfagg", "infer", "infertest", "cite", "config")
CAT_ZH = {"13f": "13F 持股", "nport": "N-PORT 基金持股", "shorts": "具名空單", "cot": "熱錢部位（CFTC）", "holdings": "持股瀏覽器與 N-PORT 明細",
          "bs": "波克夏資產負債表", "alloc": "總資產配置與跨機構總表", "five": "五大市場（13F 看穿 ETF／N-PORT／資產負債表）",
          "brknote": "波克夏債券附註（依發行人類別）", "hfagg": "對沖基金業整體（Form PF 合計＋聯準會）", "infer": "推論 1／3／4", "infertest": "推論檢定 A／B", "cite": "知識檔出處", "config": "設定表"}
CAT_TAB = {"cot": "cot", "hfagg": "cot", "infer": "infer", "infertest": "infer"}    # 類別主要在哪個分頁（網頁稽核橫條的類別表用）；沒列的＝機構檔案
TAB_ZH = {"profiles": "機構檔案", "cot": "熱錢部位", "infer": "推論"}
CSV_NAME = "audit_checks.csv"
CSV_PUBLIC = "audit_checks_public.csv"
ONLINE_NAME = "cite_online.json"
COT_PREV = "cot_test_prev.json"
SITE_FILES = {"inst13f": DATA / "inst13f" / "site.json", "profiles": DATA / "inst13f" / "profiles.json", "nport": DATA / "nport" / "site.json",
              "shorts": DATA / "shorts" / "site.json", "cot": DATA / "cot" / "site.json", "hfagg": DATA / "hfagg" / "site.json",
              "infer": DATA / "infer" / "site.json", "infertest": DATA / "infer" / "tests.json"}
METHOD = [
    "每個數字由獨立程式（gfd/audit_*.py）從原始檔重算：SEC 13F 與 N-PORT 原始申報、英德荷日主管機關的空單原始檔、CFTC 持倉報告壓縮檔；不呼叫產生網站數字的程式，只共用設定表（機構清單、分割表、SIC 對照表、標的代碼）。例外（抽樣）：具名空單的「每月揭露中檔數」每家抽 24 個月（固定種子）加最近 12 個月，不是每個月都重算；現行清單則是每一筆都重算。",
    "容許誤差事前寫死：整數與檔數完全相等；金額相對差 ≤ 1e-9（網站存整數美元的，四捨五入後相同）；比重 |差| ≤ 0.005 個百分點，網站存的位數較粗時取半個顯示單位；13F 封面總值對帳照原規則 ±0.5%。",
    "待人工核對＝規則找不到證據、但也不能判定是錯（知識檔敘述裡有原文摘錄沒有的數字；PDF 表格字都在但順序不同），逐條列出找不到的是什麼；知識檔可以加 derived 欄位寫明算式（例 \"2008 − 1975 = 33\"），稽核會真的算一遍、式中每個數字都要在原文摘錄裡。",
    "無法驗證＝沒有獨立的東西可比，原因寫在每一筆（例：頁面只列前 20 大的逐檔產業、同期價格來自 Yahoo 快取、第一次執行沒有上一版可比）。",
    "危機段與平時的起訖日來自事件研究的價格分段，本稽核照網站給的日期重算部位，不重算分段本身。",
    "熱錢部位的金額（億美元；2026-12-06 加）：每週四個市場兩個口徑的金額、債券拆成聯邦基金與美債期貨、各市場與各標的的金額第一週、標的熱度表每列的金額，"
    "由 gfd/audit_cot.py 從 CFTC 原始檔的口數與合約單位欄重算（另寫一次，不呼叫 gfd/cot_usd.py 的函式；只共用合約規模表與規則常數），比到半個顯示單位（0.05 億美元）。"
    "價格是 Yahoo 日收盤的快取，沒有第二個來源可比，記「無法驗證」一筆；合約規模表本身另有一支不 import 專案程式的測試（tests/test_cot_usd_anchor.py）用手寫的合約規格再算一遍。",
    "五大市場、波克夏債券附註、對沖基金業整體（2026-11-27 加）：13F 看穿 ETF 用稽核自己的 13F 解析＋自己套一次規則表 settings/etf_asset_class.toml；N-PORT 與資產負債表沿用本稽核的獨立重算；"
    "債券附註用自己的表格讀取器讀 10-K 附註頁；Form PF 與聯準會數字從 data/raw/hfagg/ 的原始回應重算。規則產生的句子照印出來的位數比（半個顯示單位）。"
    "這三類的「待人工核對」另包含：用和規則表無關的名稱線索找到的可疑分類、同一 CUSIP 寫法衝突、規則表檔頭說明與程式行為不同而判到不同類別的 CUSIP——只列出、不判錯。",
    "推論分頁（2026-11-28 加）：推論 1／3／4 與兩個事前登記檢定的每一個數字、等級、統計量由 gfd/audit_infer.py、audit_infertest.py 從上游重算（CFTC 原始 zip、"
    "data/raw/daily_cascade.json、profiles.json、hfagg、nport），不呼叫 gfd/infer.py、infer_tests.py 的函式，只用它們的登記常數（常數本身和登記 commit 逐項比對）。"
    "隨機模擬的量兩種都做：用登記種子重現（逐位元）、用另一個種子獨立重做同樣次數（落在事前寫死的蒙地卡羅誤差帶內＝統計一致）。"
    "可得性：自己從日期算報酬窗口的起點（13F 年底＋45 天、Form PF 季末＋180 天、CFTC 部位日＋7 天），並把窗口故意提前一期重算，確認結果會不同。",
]


def _load(p):
    try:
        return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ───────────────────────── F：設定表 ─────────────────────────
def audit_config(book, raw13, sic_dir, log=print):
    from . import inst13f as I
    from . import sic as SIC
    import tomllib
    n0 = len(book.rows)
    seen, by_q = {}, collections.Counter()
    for k, e in enumerate(I.SPLIT_TABLE):
        c8, tick, day, mult, url, q, new = e
        sub = f"分割表第 {k + 1} 列 {tick} {day}"
        bad = []
        if not re.fullmatch(r"[0-9A-Z]{8}", c8 or ""):
            bad.append("CUSIP 前 8 碼格式錯")
        try:
            d = dt.date.fromisoformat(day)
            if not dt.date(1990, 1, 1) <= d <= dt.date.today() + dt.timedelta(days=366):
                bad.append("日期不合理")
        except (TypeError, ValueError):
            bad.append("日期不是 YYYY-MM-DD")
        if not (isinstance(mult, (int, float)) and mult > 0):
            bad.append("倍數不是正數")
        if not str(url).startswith("https://"):
            bad.append("出處不是 https 網址")
        if q not in ("high", "medium", "low"):
            bad.append("出處等級不是 high／medium／low")
        if new is not None and not re.fullmatch(r"[0-9A-Z]{8}", new):
            bad.append("新 CUSIP 格式錯")
        key = (c8, day)
        if key in seen:
            bad.append(f"和第 {seen[key] + 1} 列重複（同一檔同一天）")
        seen[key] = k
        by_q[(c8, day[:4], (int(day[5:7]) - 1) // 3)] += 1
        tk = {x[1] for x in I.SPLIT_TABLE if x[0] == c8}
        if len(tk) > 1 and not (tick.startswith("GOOG") and tk <= {"GOOGL", "GOOG"}):
            bad.append(f"同一個 CUSIP 有不同代號 {sorted(tk)}")
        (book.failed if bad else book.passed)("config", "分割表一列的格式與日期", f"{c8} {tick} {day} ×{mult}", "；".join(bad) or "格式正確",
                                              subject=sub, source=str(url).split(" ")[0])
    for (c8, y, q), n in by_q.items():
        if n > 1:
            book.failed("config", "分割表同一檔同一季不重複", n, 1, subject=f"分割表 {c8} {y}Q{q + 1}", note="同一季兩筆分割會被連乘，要人看")
    book.passed("config", "分割表同一檔同一季不重複", len(by_q), len(by_q), subject="分割表", note=f"{len(I.SPLIT_TABLE)} 列、{len(by_q)} 個（CUSIP, 季）")
    # SIC 對照表：區間合法、沒有被前面的規則整段蓋掉、快取裡的 SIC 涵蓋率
    covered = set()
    for k, (lo, hi, sec, why) in enumerate(SIC.SIC_RULES):
        rng = set(range(lo, hi + 1))
        bad = []
        if not (100 <= lo <= hi <= 9999):
            bad.append("區間不合法")
        if sec not in I.SECTORS:
            bad.append(f"產業名稱 {sec} 不在清單")
        if rng and rng <= covered:
            bad.append("整段被前面的規則蓋掉（永遠用不到）")
        covered |= rng
        (book.failed if bad else book.passed)("config", "SIC 對照規則", f"{lo}～{hi} → {sec}", "；".join(bad) or "合法",
                                              subject=f"SIC 對照第 {k + 1} 條", note=why)
    codes = collections.Counter()
    sd = sic_dir / "submissions"
    for f in sorted(sd.glob("CIK*.json")) if sd.exists() else []:
        try:
            codes[str(json.loads(f.read_text(encoding="utf-8")).get("sic") or "")] += 1
        except ValueError:
            continue
    tot = sum(v for c, v in codes.items() if c)
    hit = sum(v for c, v in codes.items() if c and c.isdigit() and int(c) in covered)
    miss = sorted(((c, v) for c, v in codes.items() if c and not (c.isdigit() and int(c) in covered)), key=lambda kv: -kv[1])
    book.passed("config", "SIC 對照表涵蓋率（快取裡的公司）", f"{hit}/{tot}", f"{100 * hit / tot:.1f}%" if tot else None, subject="SIC 對照表",
                note="對不到的代碼（公司數）：" + "、".join(f"{c}（{v}）" for c, v in miss[:15]), tol="只列出、不設門檻")
    tick = set()
    tp = sic_dir / "company_tickers.json"
    if tp.exists():
        d = json.loads(tp.read_text(encoding="utf-8"))
        tick = {str(r.get("ticker") or "").upper() for r in (d.values() if isinstance(d, dict) else d)}
    for t in SIC.OVERRIDES:
        if tick:
            (book.passed if t in tick else book.failed)("config", "覆寫表的代號在 SEC 代號表裡", t, t in tick, subject=f"覆寫表 {t}")
    focus = I.load_focus()
    try:
        raw_focus = tomllib.loads(I.FOCUS_FILE.read_text(encoding="utf-8")).get("focus") or []
    except (OSError, ValueError):
        raw_focus = []
    keys = {i["key"] for i in I.INSTITUTIONS}
    for k in raw_focus:
        (book.passed if k in keys else book.failed)("config", "focus 清單的 key 存在", k, k in keys, subject="settings/inst_focus.toml")
    book.check("config", "focus 清單（載入後）", json.dumps(focus), json.dumps([k for k in raw_focus if k in keys]), subject="settings/inst_focus.toml")
    for inst in I.INSTITUTIONS:
        for cik, want in inst["ciks"]:
            p = raw13 / "submissions" / f"CIK{str(int(cik)).zfill(10)}.json"
            got = (_load(p) or {}).get("name")
            book.check("config", "機構 CIK 的 SEC 公司名", want, got, subject=f"{inst['label']} CIK {cik}", inst=inst["key"], source=str(p.relative_to(ROOT)) if p.exists() else "")
    log(f"[audit config] 完成：{len(book.rows) - n0} 筆")


# ───────────────────────── 全部跑一次 ─────────────────────────
def _holdings(data):
    out = {}
    for f in sorted((data / "inst13f").glob("holdings_*.json")):
        j = _load(f)
        if j:
            out[j.get("key") or f.stem[9:]] = j
    return out


DEPS = {"holdings": ("13f", "nport"), "alloc": ("13f", "nport", "shorts", "bs"), "bs": ("13f",), "five": ("13f", "nport", "bs"), "brknote": ("13f", "bs")}


def run_all(only=None, log=print, data=DATA, know=KNOW, out=OUT):
    """only＝只跑一類；那一類需要的前置類別（例：持股瀏覽器要先有 13F 與 N-PORT 的重算）另外跑，但不記進帳本。"""
    book = K.Book()
    t0 = time.monotonic()
    times = {}
    sites = {k: _load(data / p.relative_to(DATA)) for k, p in SITE_FILES.items()}
    H = _holdings(data)
    ctx = {}
    want = [only] if only else list(CATS)
    order = []
    for c in want:
        for d in DEPS.get(c, ()):
            for dd in DEPS.get(d, ()):
                if dd not in order:
                    order.append(dd)
            if d not in order:
                order.append(d)
        if c not in order:
            order.append(c)
    for cat in order:
        t = time.monotonic()
        bk = book if cat in want else K.Book()
        lg = log if cat in want else (lambda *a: None)
        try:
            if cat == "13f":
                from . import audit_13f as A
                if sites["inst13f"] is None:
                    bk.unverifiable("13f", "13F 網站資料", None, "data/inst13f/site.json 讀不到")
                else:
                    ctx["13f"] = A.audit(bk, data / "raw" / "inst13f", sites["inst13f"], sites["profiles"], log=lg, holdings=H)
            elif cat == "nport":
                from . import audit_nport as A
                if sites["nport"] is None:
                    bk.unverifiable("nport", "N-PORT 網站資料", None, "data/nport/site.json 讀不到")
                else:
                    ctx["nport"] = A.audit(bk, data / "raw" / "nport", sites["nport"], log=lg)
            elif cat == "shorts":
                from . import audit_shorts as A
                if sites["shorts"] is None:
                    bk.unverifiable("shorts", "空單網站資料", None, "data/shorts/site.json 讀不到")
                else:
                    ctx["shorts"] = A.audit(bk, data / "raw" / "shorts", sites["shorts"], log=lg)
            elif cat == "cot":
                from . import audit_cot as A
                if sites["cot"] is None:
                    bk.unverifiable("cot", "熱錢部位網站資料", None, "data/cot/site.json 讀不到", tab="cot")
                else:
                    A.audit(bk, data / "raw" / "cot", sites["cot"], out / COT_PREV, log=lg)
            elif cat == "holdings":
                from . import audit_alloc as A
                if not H or "13f" not in ctx:
                    bk.unverifiable("holdings", "持股瀏覽器", None, "沒有 data/inst13f/holdings_*.json 或 13F 重算失敗")
                else:
                    A.audit_holdings(bk, H, ctx["13f"], sites["profiles"], ctx.get("nport") or dict(fam={}, funds={}), log=lg)
            elif cat == "bs":
                from . import audit_alloc as A
                brk = next((x for x in (sites["profiles"] or {}).get("institutions") or [] if x["key"] == "berkshire"), None)
                if not brk or not brk.get("bs") or "13f" not in ctx:
                    bk.unverifiable("bs", "波克夏資產負債表", None, "profiles.json 沒有 bs 或 13F 重算失敗")
                    ctx["bs"] = {}
                else:
                    ctx["bs"] = A.audit_bs(bk, brk["bs"], data / "raw" / "berkshire_bs", data / "raw" / "sic" / "companyfacts_CIK0001067983.json", know, ctx["13f"], log=lg)
            elif cat == "alloc":
                from . import audit_alloc as A
                if not sites["profiles"] or "13f" not in ctx:
                    bk.unverifiable("alloc", "總資產配置", None, "profiles.json 讀不到或 13F 重算失敗")
                else:
                    A.audit_mix(bk, sites["profiles"], ctx["13f"], ctx.get("nport") or dict(fam={}, funds={}), ctx.get("shorts") or {}, ctx.get("bs") or {}, H, know,
                                sites["nport"], log=lg)
            elif cat == "five":
                from . import audit_five as A
                if not sites["profiles"] or "13f" not in ctx:
                    bk.unverifiable("five", "五大市場", None, "profiles.json 讀不到或 13F 重算失敗")
                else:
                    files = {}
                    for f in sorted((data / "inst13f").glob("five_*.json")):
                        j = _load(f)
                        if j:
                            files[j.get("key") or f.stem[5:]] = j
                    review = A.read_review(data / "inst13f" / "etf_class_review.csv")
                    if review is None:
                        bk.failed("five", "覆核表 etf_class_review.csv", None, "應該要有", source="data/inst13f/etf_class_review.csv")
                    A.audit(bk, sites["profiles"], files, review or [], ctx["13f"], ctx.get("nport") or dict(fam={}, funds={}), ctx.get("bs") or {}, H,
                            ROOT / "settings" / "etf_asset_class.toml", sites["nport"], log=lg)
            elif cat == "brknote":
                from . import audit_five as A
                brk = next((x for x in (sites["profiles"] or {}).get("institutions") or [] if x["key"] == "berkshire"), None)
                Fd = _load(data / "inst13f" / "five_berkshire.json")
                if not brk or not Fd:
                    bk.unverifiable("brknote", "波克夏債券附註", None, "profiles.json 沒有波克夏或讀不到 five_berkshire.json", inst="berkshire")
                else:
                    A.audit_notes(bk, brk, Fd, data / "raw" / "berkshire_bs", ctx.get("bs") or {}, log=lg)
            elif cat == "hfagg":
                from . import audit_hfagg as A
                if sites["hfagg"] is None:
                    bk.unverifiable("hfagg", "對沖基金業整體網站資料", None, "data/hfagg/site.json 讀不到", tab="cot")
                else:
                    A.audit(bk, data / "raw" / "hfagg", sites["hfagg"], ROOT / "settings" / "knowledge", log=lg)
            elif cat == "infer":
                from . import audit_infer as A
                if sites["infer"] is None:
                    bk.unverifiable("infer", "推論分頁網站資料", None, "data/infer/site.json 讀不到", tab="infer")
                else:
                    A.audit(bk, sites["infer"], A.load_up(data, log=lg), root=ROOT, log=lg)
            elif cat == "infertest":
                from . import audit_infertest as A
                if sites["infertest"] is None:
                    bk.unverifiable("infertest", "推論檢定網站資料", None, "data/infer/tests.json 讀不到", tab="infer")
                else:
                    A.audit(bk, sites["infertest"], A.load_up(data), root=ROOT, log=lg, viz=(sites.get("infer") or {}).get("viz"))
            elif cat == "cite":
                from . import audit_cite as A
                A.audit(bk, know, log=lg)
                on = _load(out / ONLINE_NAME)
                if on and on.get("rows"):
                    for r in on["rows"]:
                        bk.rows.append(dict(r, id=bk._id("cite"), note=(r.get("note") or "") + f"（連線核對 {on.get('at', '')[:10]}）"))
            elif cat == "config":
                audit_config(bk, data / "raw" / "inst13f", data / "raw" / "sic", log=lg)
        except Exception as exc:  # noqa: BLE001
            import traceback
            log(f"[audit] {cat} 失敗：{exc!r}｜{traceback.format_exc().strip().splitlines()[-3:]}")
            bk.unverifiable(cat, "這一類稽核", None, f"稽核程式本身出錯：{type(exc).__name__}: {exc}", tab=CAT_TAB.get(cat, "profiles"))
        if cat in want:
            times[cat] = round(time.monotonic() - t, 1)
    return book, dict(seconds=round(time.monotonic() - t0, 1), per_cat=times)


def _counts(rows):
    c = collections.Counter(r["result"] for r in rows)
    return dict(n=len(rows), pass_=c[K.PASS] + c[K.DISC], fail=c[K.FAIL], review=c[K.REVIEW], unverifiable=c[K.UNVER], disclosed=c[K.DISC])


def site_payload(book, meta, today=None):
    rows = book.rows
    by_cat = {c: _counts([r for r in rows if r["cat"] == c]) for c in CATS if any(r["cat"] == c for r in rows)}
    by_tab = {t: _counts([r for r in rows if r["tab"] == t]) for t in TAB_ZH}
    by_inst = {}
    for r in rows:
        if r.get("inst"):
            by_inst.setdefault(r["inst"], []).append(r)
    by_inst = {k: _counts(v) for k, v in by_inst.items()}
    cols = ["id", "cat", "tab", "inst", "subject", "period", "item", "page", "calc", "tol", "result", "source", "note"]

    def pack(r):
        out = []
        for c in cols:
            v = r.get(c)
            if isinstance(v, str) and len(v) > 200 and c in ("note", "page", "calc", "source"):
                v = v[:197] + "…"
            out.append(v)
        return out
    detail = [pack(r) for r in rows if r["result"] != K.PASS]
    why = collections.Counter((r["cat"], re.sub(r"[0-9０-９]+", "#", r["note"])[:60]) for r in rows if r["result"] == K.UNVER)
    fail_kinds = collections.Counter((r["cat"], re.sub(r"\d+", "#", r["item"])) for r in rows if r["result"] == K.FAIL)
    return dict(version=VERSION, built=today or dt.datetime.now(TPE).date().isoformat(), seconds=meta.get("seconds"), per_cat=meta.get("per_cat"),
                cat_zh=CAT_ZH, cat_tab={c: CAT_TAB.get(c, "profiles") for c in CATS}, tab_zh=TAB_ZH, method=METHOD, total=_counts(rows), by_cat=by_cat, by_tab=by_tab, by_inst=by_inst,
                fail_kinds=[dict(cat=c, item=i, n=n) for (c, i), n in fail_kinds.most_common(60)],
                unver_kinds=[dict(cat=c, why=w, n=n) for (c, w), n in why.most_common(40)],
                cols=cols, detail=detail, csv=f"data/{CSV_PUBLIC}", csv_local=f"data/audit/{CSV_NAME}")


def write_outputs(book, meta, out=OUT):
    out.mkdir(parents=True, exist_ok=True)
    cols = ["id", "類別", "分頁", "機構", "機構／標的", "期間", "項目", "頁面上的值", "重算值", "差", "容許誤差", "結果", "原始來源", "說明"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for r in book.rows:
        w.writerow([r["id"], CAT_ZH.get(r["cat"], r["cat"]), TAB_ZH.get(r["tab"], r["tab"]), r.get("inst") or "", r["subject"], r["period"], r["item"],
                    r["page"], r["calc"], "" if r["diff"] is None else f"{r['diff']:.6g}", r["tol"], K.RESULT_ZH[r["result"]], r["source"], r["note"]])
    # 公開版：只放不符、待人工核對、無法驗證、已揭露差異的全部明細＋每類別通過筆數彙總（通過的逐筆只留在本機 data/audit/audit_checks.csv）
    pub = io.StringIO()
    wp = csv.writer(pub)
    wp.writerow(cols)
    for cat in CATS:
        rs = [r for r in book.rows if r["cat"] == cat]
        if rs:
            n = sum(1 for r in rs if r["result"] == K.PASS)
            wp.writerow([f"{cat}-pass", CAT_ZH[cat], "", "", "（彙總）", "", f"通過 {n:,} 筆（逐筆在本機 data/audit/{CSV_NAME}）", "", "", "", "", "通過", "", ""])
    for r in book.rows:
        if r["result"] != K.PASS:
            wp.writerow([r["id"], CAT_ZH.get(r["cat"], r["cat"]), TAB_ZH.get(r["tab"], r["tab"]), r.get("inst") or "", r["subject"], r["period"], r["item"],
                         r["page"], r["calc"], "" if r["diff"] is None else f"{r['diff']:.6g}", r["tol"], K.RESULT_ZH[r["result"]], r["source"], r["note"]])
    for name, text in ((CSV_NAME, "\ufeff" + buf.getvalue()), (CSV_PUBLIC, "\ufeff" + pub.getvalue()),
                       ("site.json", json.dumps(site_payload(book, meta), ensure_ascii=False, separators=(",", ":")))):
        tmp = out / (name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(out / name)


# ───────────────────────── 指紋（analyze 用） ─────────────────────────
def fingerprint(data=DATA, know=KNOW):
    h = hashlib.sha256(VERSION.encode())
    for src in sorted(pathlib.Path(__file__).parent.glob("audit*.py")):
        h.update(src.read_bytes())
    for p in SITE_FILES.values():
        q = data / p.relative_to(DATA)
        h.update(hashlib.sha256(q.read_bytes()).digest() if q.exists() else b"-")
    for f in sorted((data / "inst13f").glob("five_*.json")) + [data / "inst13f" / "etf_class_review.csv", ROOT / "settings" / "etf_asset_class.toml"]:
        h.update(hashlib.sha256(f.read_bytes()).digest() if f.exists() else b"-")
    for f in (data / "raw" / "daily_cascade.json", data / "raw" / "infer_sectors.json"):      # 推論分頁兩類用的價格
        h.update(hashlib.sha256(f.read_bytes()).digest() if f.exists() else b"-")
    for sub in ("raw/inst13f", "raw/sic", "raw/nport", "raw/shorts", "raw/cot", "raw/berkshire_bs", "raw/hfagg"):
        d = data / sub
        for f in sorted(d.rglob("*")) if d.exists() else []:
            if f.is_file() and "extract" not in f.parts and f.name not in ("fetch_status.json", "requests.jsonl", "state.json"):
                st = f.stat()
                h.update(f"{f.relative_to(data)}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    for f in sorted(know.rglob("*.toml")):
        h.update(f.read_bytes())
    fp = ROOT / "settings" / "inst_focus.toml"
    h.update(fp.read_bytes() if fp.exists() else b"-")
    on = OUT / ONLINE_NAME
    h.update(on.read_bytes() if on.exists() else b"-")
    return h.hexdigest()[:16]


def build(log=print, force=False):
    """analysis.run 呼叫（放在 nport 之後）：輸入沒變就沿用；失敗由呼叫端記 SOFT_FAILS("audit")。"""
    fp = fingerprint()
    stamp = OUT / "fingerprint"
    if not force and stamp.exists() and (OUT / "site.json").exists() and stamp.read_text().strip() == fp:
        log("[audit] 輸入沒變（原始檔、網站資料、知識檔、稽核程式），沿用 data/audit/site.json")
        return None
    book, meta = run_all(log=log)
    write_outputs(book, meta)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "fingerprint").write_text(fingerprint() + "\n", encoding="utf-8")
    c = _counts(book.rows)
    log(f"[audit] {c['n']:,} 筆：通過 {c['pass_']:,}、不符 {c['fail']:,}、待人工核對 {c['review']:,}、無法驗證 {c['unverifiable']:,}（{meta['seconds']} 秒）→ {OUT / 'site.json'}")
    return c


# ───────────────────────── Markdown ─────────────────────────
def markdown(S):
    L = [f"# 數字稽核（{S['built']}，{S['version']}，跑一次 {S['seconds']} 秒）", ""]
    t = S["total"]
    L.append(f"全部 {t['n']:,} 筆：通過 {t['pass_']:,}（其中已揭露的差異 {t['disclosed']}）、不符 {t['fail']:,}、待人工核對 {t['review']:,}、無法驗證 {t['unverifiable']:,}。")
    L += ["", "| 類別 | 檢查 | 通過 | 不符 | 待人工核對 | 無法驗證 | 秒 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for c, v in S["by_cat"].items():
        L.append(f"| {S['cat_zh'][c]} | {v['n']:,} | {v['pass_']:,} | {v['fail']:,} | {v['review']:,} | {v['unverifiable']:,} | {(S.get('per_cat') or {}).get(c, '')} |")
    L += ["", "分頁：" + "；".join(f"{S['tab_zh'][k]} {v['n']:,} 筆（通過 {v['pass_']:,}、不符 {v['fail']:,}、待人工核對 {v['review']:,}、無法驗證 {v['unverifiable']:,}）" for k, v in S["by_tab"].items()), ""]
    L += ["## 做法與容許誤差", ""] + [f"- {x}" for x in S["method"]] + [""]
    L += ["## 不符的種類（前 60 種）", "", "| 類別 | 項目 | 筆數 |", "|---|---|---:|"] + [f"| {S['cat_zh'][x['cat']]} | {x['item']} | {x['n']} |" for x in S["fail_kinds"]]
    L += ["", "## 無法驗證的原因（前 40 種）", "", "| 類別 | 原因 | 筆數 |", "|---|---|---:|"] + [f"| {S['cat_zh'][x['cat']]} | {x['why']} | {x['n']} |" for x in S["unver_kinds"]]
    ix = {c: k for k, c in enumerate(S["cols"])}
    for res, title in ((K.FAIL, "全部不符"), (K.REVIEW, "全部待人工核對"), (K.UNVER, "全部無法驗證"), (K.DISC, "已揭露的差異")):
        rows = [r for r in S["detail"] if r[ix["result"]] == res]
        L += ["", f"## {title}（{len(rows):,} 筆）", "", "| id | 機構／標的 | 期間 | 項目 | 頁面值 | 重算值 | 來源 | 說明 |", "|---|---|---|---|---|---|---|---|"]
        for r in rows:
            cell = lambda v: str("" if v is None else v).replace("|", "｜").replace("\n", " ")   # noqa: E731
            L.append("| " + " | ".join(cell(r[ix[c]]) for c in ("id", "subject", "period", "item", "page", "calc", "source", "note")) + " |")
    return "\n".join(L) + "\n"


# ───────────────────────── 自我測試（封閉） ─────────────────────────
def selftest():
    os.environ["GFD_SELFTEST_SEALED"] = "1"
    import urllib.request
    def _no_net(*a, **k):
        raise RuntimeError("自我測試不連網")
    urllib.request.urlopen = _no_net
    fails = []

    def ok(cond, msg):
        print(("  ✓ " if cond else "  ✗ ") + msg)
        if not cond:
            fails.append(msg)
    print("[audit selftest] 容許誤差")
    b = K.Book()
    ok(b.check("t", "x", 0.12345, 0.12349, "frac"), "比重差 0.004 個百分點 → 通過")
    ok(not b.check("t", "x", 0.1234, 0.12346, "frac"), "比重差 0.006 個百分點 → 不符")
    ok(b.check("t", "x", 0.1, 0.1499, "frac", nd=1) and not b.check("t", "x", 0.1, 0.1501, "frac", nd=1), "存到 0.1（10 個百分點）的比重：半個顯示單位內通過、超過不符")
    ok(b.check("t", "x", 1e9, 1e9 * (1 + 5e-10), "money") and not b.check("t", "x", 1e9, 1e9 + 10, "money"), "金額相對 1e-9")
    ok(b.check("t", "x", 100, 100.4, "usd0") and not b.check("t", "x", 100, 100.6, "usd0"), "整數美元：四捨五入後相同")
    ok(not b.check("t", "x", 3, 4) and b.check("t", "x", "A", "A"), "整數與字串完全相等")

    print("[audit selftest] 13F 解析器（假申報）")
    from . import audit_13f as A13
    from . import inst13f as I
    xml = I._fake_xml([("APPLE INC", "037833100", 1000, 10, None), ("APPLE INC", "037833100", 500, 5, None), ("MICROSOFT CORP", "594918104", 300, 3, "PUT")], 1800, 3)
    p = A13.parse(xml, "2024-02-14")
    pos = A13.positions(p["rows"])
    ok(p["ok"] and p["sum"] == 1800 and p["declared"] == 1800, "XML：加總 1,800 美元＝封面（2023 年以後是美元）")
    ok(pos[("03783310", "SH")]["value"] == 1500 and pos[("59491810", "PUT")]["value"] == 300, "同一 CUSIP 兩列合併；PUT 分開")
    txt = I._fake_text([("APPLE INC", "037833100", 1000, 10000), ("MICROSOFT CORP", "594918104", 300, 3000)], 1300)
    p = A13.parse(txt, "2010-02-14")
    ok(p["ok"] and p["sum"] == 1_300_000 and p["fmt"] == "strict", "舊文字格式：CUSIP 分段寫也讀得到、千美元換成美元")
    p = A13.parse(txt.replace("$1,300", "$9,999"), "2010-02-14")
    ok(not p["ok"] and "封面" in p["why"], "加總對不上封面 → 讀不出來（之後記無法驗證），不硬猜")
    ok(A13.check_digit_ok("037833100") and not A13.check_digit_ok("037833101"), "CUSIP 檢查碼")
    ok(A13.norm_key("INTL BUSINESS MACHS CORP") == A13.norm_key("International Business Machines Corp"), "名稱正規化：縮寫展開、去公司型態字")

    print("[audit selftest] 13F 端到端（假 EDGAR 快取、只放一家機構）：網站程式產生頁面 → 稽核全部通過 → 改壞一個數字要抓得到")
    with tempfile.TemporaryDirectory() as td:
        raw = pathlib.Path(td) / "raw" / "inst13f"
        (raw / "submissions").mkdir(parents=True)
        cik = "0000000001"
        rows = [("13F-HR", "2021-12-31", "2022-02-10", "0000000001-22-000001"), ("13F-HR", "2022-12-31", "2023-02-10", "0000000001-23-000001")]
        (raw / "submissions" / f"CIK{cik}.json").write_text(I._fake_sub(cik, "TEST FUND LP", rows), encoding="utf-8")
        hold = {"2021": [("APPLE INC", "037833100", 1000, 10, None), ("MICROSOFT CORP", "594918104", 2000, 20, None), ("EXXON MOBIL CORP", "30231G102", 500, 5, None)],
                "2022": [("APPLE INC", "037833100", 1500, 20, None), ("EXXON MOBIL CORP", "30231G102", 900, 6, None), ("SPDR S&P 500 ETF TR", "78462F103", 700, 2, None)]}
        for (_, rep, filed, acc) in rows:
            h = hold[rep[:4]]
            mult = 1 if filed >= I.DOLLAR_UNIT_FROM else 1000
            fx = I._fake_xml([(n, c, v // mult if mult > 1 else v, s, pc) for n, c, v, s, pc in h], sum(v for _, _, v, _, _ in h) // mult, len(h))
            f = raw / "filings" / "1" / f"{acc}.txt.gz"
            f.parent.mkdir(parents=True, exist_ok=True)
            import gzip
            f.write_bytes(gzip.compress(fx.encode()))
        saved = I.INSTITUTIONS
        I.INSTITUTIONS = [dict(key="test", label="Test Fund", ciks=[(cik, "TEST FUND LP")], style="測試")]
        try:
            site = I.analyze(raw=raw, out=pathlib.Path(td) / "out", write=False, log=lambda *a: None)
            book = K.Book()
            A13.audit(book, raw, site, None, log=lambda *a: None)
            bad = [r for r in book.rows if r["result"] == K.FAIL]
            ok(len(book.rows) > 30 and not bad, f"假資料 {len(book.rows)} 筆全部通過" + (f"（不符：{[(r['item'], r['page'], r['calc']) for r in bad[:3]]}）" if bad else ""))
            site["institutions"][0]["years"][1]["top10"][0]["value"] += 1000
            book = K.Book()
            A13.audit(book, raw, site, None, log=lambda *a: None)
            bad = [r for r in book.rows if r["result"] == K.FAIL]
            ok(len(bad) == 1 and "前 10 大第 1 名市值" in bad[0]["item"], f"改壞 2022 年第 1 大持股市值 → 剛好抓到 1 筆不符（{[r['item'] for r in bad]}）")
        finally:
            I.INSTITUTIONS = saved

    print("[audit selftest] 空單讀取器（假 xlsx／xls／CSV）")
    from . import audit_shorts as ASH
    from . import shorts as SH
    with tempfile.TemporaryDirectory() as td:
        cache = pathlib.Path(td)
        (cache / "uk").mkdir()
        ser = lambda iso: float((dt.date.fromisoformat(iso) - dt.date(1899, 12, 30)).days)   # noqa: E731
        (cache / "uk" / "short-positions-daily-update.xlsx").write_bytes(SH._fake_xlsx([
            ["Position Holder", "Name of Share Issuer", "ISIN", "Net Short Position (%)", "Position Date"],
            ["Bridgewater Associates LP", "ACME PLC", "GB0000000001", 0.62, ser("2020-03-12")],
            ["Bridgewater Associates LP", "ACME PLC", "GB0000000001", 0.41, ser("2020-04-01")]]))
        (cache / "de").mkdir()
        (cache / "de" / "netto-leerverkaufspositionen.csv").write_text(
            '"Positionsinhaber","Emittent","ISIN","Position","Datum"\n"AQR Capital Management, LLC","Foo AG","DE0000000001","0,55","2026-11-01"\n', encoding="utf-8")
        (cache / "jp" / "xls").mkdir(parents=True)
        head = [[None, "Date of Disclosure", ser("2026-11-21")], [None, "Date of Calculation", "Code"]]
        body = [[None, ser("2026-11-20"), 7203.0, "トヨタ自動車", "TOYOTA MOTOR CORPORATION", "Goldman Sachs International", "London", "AQR Capital Management, LLC", "",
                 "", 0.0071, 1000.0, None, None, None]]
        (cache / "jp" / "xls" / "20261120_Short_Positions.xls").write_bytes(SH._fake_xls(head + body))
        have_xls = True
        rows, info = ASH.load(cache)
        uk = [r for r in rows if r["src"] == "UK"]
        de = [r for r in rows if r["src"] == "DE"]
        ok(len(uk) == 2 and uk[0]["pct"] == 0.62 and uk[0]["date"] == "2020-03-12" and uk[0]["inst"] == "bridgewater", "xlsx：比例、日期、機構對照")
        ok(len(de) == 1 and abs(de[0]["pct"] - 0.55) < 1e-12 and de[0]["inst"] == "aqr", "德國 CSV：逗號小數、引號裡的逗號")
        segs = ASH.segments([r for r in rows if r["inst"] and r["src"] == "UK"], {"UK": "2020-04-01"})
        ok(len(segs) == 1 and segs[0]["state"] == "below" and segs[0]["end"] == "2020-04-01", "分段：跌破 0.5% 那天結束")
        if have_xls:
            jp = [r for r in rows if r["src"] == "JP"]
            ok(len(jp) == 1 and abs(jp[0]["pct"] - 0.71) < 1e-9 and jp[0]["isin"] == "JP:7203" and jp[0]["inst"] == "aqr", "xls（CFB＋BIFF8）：日本每日檔讀得出比例、代碼、委託人對到機構")
        else:
            ok(True, "（網站的假 xls 產生器不接受這組欄位，略過日本 xls 的讀取測試）")

    print("[audit selftest] CFTC 讀取（假 zip）與合成")
    from . import audit_cot as ACO
    from . import cot as CO
    with tempfile.TemporaryDirectory() as td:
        cache = pathlib.Path(td)
        recs = [("099741", f"2024-{m:02d}-02", 1000, 300 + m, 100, 50, 20) for m in range(1, 4)]
        (cache / "fut_fin_txt_2024.zip").write_bytes(CO._fake_zip("fin", recs))
        tr, _ = ACO.read_tff(cache, 2024)
        ok(tr["fin"].get(("099741", "2024-01-02"), {}).get("l") == 301, "金融期貨 zip：Leveraged Funds 多單")
        d, S = ACO.series_tff(tr)
        ok(abs(S["eur"]["npct"][0] - 20.1) < 1e-9 and abs(S["eur"]["am"][0] - 3.0) < 1e-9, "淨部位占未平倉＝(301−100)÷1000＝20.1%；資產管理 3.0%")
        # 金額（億美元；2026-12-06）：稽核自己讀合約單位欄、自己對齊價格
        (cache / "fut_fin_txt_2024.zip").write_bytes(CO._fake_zip("fin", recs, units={"099741": "(CONTRACTS OF  EUR 125,000) "}))
        tr2, _ = ACO.read_tff(cache, 2024)
        u = tr2["fin"][("099741", "2024-01-02")]["u"]
        pxs = {"EURUSD=X": (["2023-12-29", "2024-01-02", "2024-01-03"], {"2023-12-29": 1.10, "2024-01-02": 1.20, "2024-01-03": 1.30})}
        ok(u == "(CONTRACTS OF EUR 125,000)" and tr["fin"][("099741", "2024-01-02")]["u"] == "" and ACO.usd_lot("099741", u, "2024-01-02", pxs) == 125000 * 1.20,
           "金額：合約單位欄自己讀（空白併成一個；沒有這一欄＝空字串）；歐元一口＝125,000 × 當天收盤 1.20＝150,000 美元")
        ok(ACO.usd_close_at(pxs, "EURUSD=X", "2024-01-01") == 1.10 and ACO.usd_close_at(pxs, "EURUSD=X", "2024-01-04") is None
           and ACO.usd_close_at({"EURUSD=X": (["2023-12-20", "2024-01-03"], {"2023-12-20": 1.1, "2024-01-03": 1.3})}, "EURUSD=X", "2024-01-02") is None,
           "金額：價格只用部位日當天或之前的（01-01 用 12-29 的 1.10，不用 01-02 的）；價格還沒更新到部位日、或往前 7 天內沒有收盤＝沒有價格")
        ok(ACO.usd_lot("099741", "(CONTRACTS OF EUR 250,000)", "2024-01-02", pxs) is None and ACO.usd_lot("042601", "(CONTRACTS OF $200,000 FACE VALUE)", "2024-01-02", {}) == 200000.0,
           "金額：合約單位欄的寫法不在規模表裡＝算不出來；債券用面額不需要價格")
        parts = ACO.usd_parts_tff(tr2)
        amt = ACO.usd_amounts(parts, pxs)
        ok(amt["eur"]["2024-01-02"] == (301 - 100) * 150000.0 and ACO.usd_markets(["2024-01-02"], amt)["fx"] == [None],
           "金額：單一標的＝淨口數 × 一口的美元值；外匯只有 1 個標的有資料（不到一半）→ 市場合計留空")
        bk = K.Book()
        ACO.audit_usd(bk, cache, dict(weekly=dict(dates=[], comp={}, pos={})), tr2, {}, ["2024-01-02"], [])
        ok(len(bk.rows) == 1 and bk.rows[0]["result"] == K.UNVER, "金額：網站資料沒有金額鍵（舊版或這次算不出來）→ 記一筆無法驗證，不當掉")
    ok(ACO.label(-1.0, 2.0) == "由淨空轉淨多" and ACO.label(1.0, 1.02) == "幾乎不變" and ACO.label(-2.0, -1.0) == "空單回補", "危機表標籤規則")

    print("[audit selftest] 出處（離線）")
    from . import audit_cite as AC
    e = dict(text="2013 年全公司管理約 1,450 億美元", value="", quote="The firm manages $145 billion overall.", url="https://x.test/2013", as_of="2013-09", usd_bn=145.0, return_pct=None)
    ok(AC.check_offline(e)[0] == "pass", "1,450 億＝145 billion、2013 對 as_of")
    e2 = dict(e, text="2013 年全公司管理約 1,550 億美元", usd_bn=155.0)
    r = AC.check_offline(e2)
    ok(r[0] == "review" and "1,550 億" in r[1] and "usd_bn=155" in r[1], "改壞一個數字（1,550 億）→ 待人工核對，並列出找不到的數字")
    e3 = dict(e, text="比 2008 年雷曼倒閉早 33 年", quote="founded in 1975; Lehman collapsed in 2008", usd_bn=None, derived="2008 − 1975 = 33")
    ok(AC.check_offline(e3)[0] == "pass", "derived「2008 − 1975 = 33」算式成立、式中數字都在原文 → 通過")
    ok(AC.check_offline(dict(e3, derived="2008 − 1975 = 34"))[0] == "fail", "derived 算式算錯 → 不符")
    ok(AC.check_offline(dict(e3, derived=None))[0] == "review", "敘述有原文沒有的數字（33）→ 待人工核對（不是不符）")
    ok(AC._norm_text("assets of $1, 234 mil-\nlion") == "assets of $1,234 million", "PDF 正規化：千分位空白、斷行連字號")
    e4 = dict(e3, text="利率 6.5%（另一出處 7.0%）", quote="rose 6 percent, then another 50 basis points", derived="6 + 50 / 100 = 6.5", more=[dict(url="", quote="up 7.0%", source_quality="high")])
    ok(AC.check_offline(e4)[0] == "pass", "more 的 quote 數字算數；derived 運算元的換算常數 100 不必在原文、50 要在")
    ok(AC.check_offline(dict(e4, derived="6 + 40 / 100 = 6.4", text="利率 6.4%"))[0] == "review", "derived 運算元 40 在 quote／more 都找不到 → 待人工核對")

    print("[audit selftest] 波克夏 R 頁（假檔：合併段＋兩大塊）與持股瀏覽器")
    from . import audit_alloc as AA
    from . import brk_bs as BSm
    page = BSm._fake_htm("Consolidated Balance Sheets - USD ($)", "$ in Millions", [
        ("Cash and cash equivalents", 50), ("Total assets", 1000), ("Berkshire shareholders' equity", 600),
        ("Insurance and Other", None), ("Cash and cash equivalents", 40), ("Short-term investments in U.S. Treasury Bills", 300),
        ("Investments in equity securities", 250), ("Equity method investments", 20), ("Total investments", 570), ("Inventories", 90), ("Total assets", 700),
        ("Railroad, Utilities and Energy", None), ("Cash and cash equivalents", 10), ("Property, plant and equipment", 290), ("Total assets", 300)])
    M = AA.bs_sum(AA.read_r_page(page))
    ok(M and M["assets"] == 1000e6 and M["sums"]["cash"] == 50e6 and M["sums"]["tbills"] == 300e6 and M["sums"]["equity"] == 250e6 and M["sums"]["eqm"] == 20e6
       and M["seg_total"] == 1000e6 and M["se"] == 600e6, "合併總資產、各大塊相加（合併段不重複算、小計不加）、股東權益")

    class _S:
        def sector(self, v, k):
            return "科技"

        def classify(self, *a):
            return ("科技", "", None)
    st = {f"C{i:07d}": dict(name=f"N{i}", value=float(1000 - i), shares=10.0, cusip=f"C{i:07d}0", cls="") for i in range(200)}
    Hp = AA.holdings_period(st, {}, None, [], _S(), False)
    eq = sum(v["value"] for v in st.values())
    ok(len(Hp["rows"]) + Hp["other"]["n"] == 200 and abs(sum(r[1] for r in Hp["rows"]) + Hp["other"]["value"] - eq) < 1e-6,
       f"持股瀏覽器：列出 {len(Hp['rows'])} 列＋其他 {Hp['other']['n']} 檔＝全部、比重合計 100%")
    selftest_five(ok)
    selftest_hfagg(ok)
    from . import audit_infer as AIN, audit_infertest as AIT
    AIN.selftest(ok)
    AIT.selftest(ok)
    print(f"[audit selftest] {'通過' if not fails else f'{len(fails)} 項失敗'}")
    return 0 if not fails else 1


def selftest_five(ok):
    """五大市場（H）與波克夏債券附註（I）：假 13F 部位／假附註頁 → 網站程式產生頁面 → 稽核全部通過 → 改壞一個數字要抓得到。"""
    print("[audit selftest] 五大市場（假 13F 部位、真的規則表）")
    from . import audit_five as AF
    from . import audit_13f as A13
    from . import inst_five as FV
    from . import inst13f as I
    S = lambda name, cls, v, cus: dict(name=name, cls=cls, value=v, shares=1.0, cusip=cus)   # noqa: E731
    st1 = {"03783310": S("APPLE INC", "COM", 500.0, "037833100"), "78462F10": S("SPDR S&P 500 ETF TR", "TR UNIT", 100.0, "78462F103"),
           "46428743": S("ISHARES TR", "20 YR TR BD ETF", 80.0, "464287432"), "78463V10": S("SPDR GOLD TR", "GOLD SHS", 60.0, "78463V107"),
           "46138K10": S("INVESCO CURRENCYSHARES JAPAN", "JAPANESE YEN", 40.0, "46138K103"), "78468R66": S("SPDR SER TR", "BLOOMBERG 1-3 MO", 50.0, "78468R663"),
           "46429B99": S("ISHARES TR", "", 30.0, "464299999"), "59491810:PRN": S("MICROSOFT CORP", "NOTE 1.0% 2030", 70.0, "594918104")}
    st2 = {k: dict(v, value=v["value"] * 1.5) for k, v in st1.items() if k != "46138K10"}
    keep = dict(stock={("t", 2024): st1, ("t", 2025): st2})
    prov = lambda acc: dict(src="13F-HR", acc=acc)   # noqa: E731
    Hh = {"t": dict(years=[dict(year=2024, report="2024-12-31", filed="2025-02-14", not_q4=False, latest=False, prov=prov("x-24"), recon=dict(equity=round(sum(v["value"] for v in st1.values())))),
                           dict(year=2025, report="2025-09-30", filed="2025-11-14", not_q4=True, latest=True, prov=prov("x-25"), recon=dict(equity=round(sum(v["value"] for v in st2.values()))))])}
    insts = [dict(key="t", label="Test")]
    with tempfile.TemporaryDirectory() as td:
        raw = pathlib.Path(td) / "data" / "raw" / "inst13f"
        raw.mkdir(parents=True)
        saved = I.CLASSIFIER
        I.CLASSIFIER = None                      # 網站端只用關鍵字判「是不是基金」
        try:
            files, site5, review = FV.build_all(insts, Hh, keep, raw, ["t"], log=lambda *a: None)
        finally:
            I.CLASSIFIER = saved
        (pathlib.Path(td) / "rv.csv").write_text("\ufeff" + FV.review_csv(review), encoding="utf-8")
        rv = AF.read_review(pathlib.Path(td) / "rv.csv")
    prof = dict(institutions=insts, five_site=site5, focus=["t"])

    class _Sec:
        def sector(self, v, k):
            return "ETF／基金" if A13._ETF.search(f"{v['name'] or ''} {v.get('cls') or ''}".upper()) else "科技"
    R13 = dict(R=dict(stock=keep["stock"], years={("t", 2024): dict(r=dict(report="2024-12-31", acc="x-24")), ("t", 2025): dict(r=dict(report="2025-09-30", acc="x-25"))}), S=_Sec())
    rules = ROOT / "settings" / "etf_asset_class.toml"
    b = K.Book()
    AF.audit(b, prof, files, rv, R13, dict(fam={}, funds={}), {}, Hh, rules, None, log=lambda *a: None)
    bad = [r for r in b.rows if r["result"] == K.FAIL]
    ok(len(b.rows) > 200 and not bad, f"假資料 {len(b.rows)} 筆全部通過" + (f"（不符：{[(r['item'], r['page'], r['calc']) for r in bad[:3]]}）" if bad else ""))
    insts[0]["five"]["f13"]["series"][-1]["w"]["bond"] += 0.01
    b = K.Book()
    AF.audit(b, prof, files, rv, R13, dict(fam={}, funds={}), {}, Hh, rules, None, log=lambda *a: None)
    bad = [r for r in b.rows if r["result"] == K.FAIL]
    ok(len(bad) == 1 and "債市比例" in bad[0]["item"], f"改壞卡片上 2025 的債市比例（+1 個百分點）→ 剛好抓到 1 筆不符（{[r['item'] for r in bad]}）")
    files["t"]["f13"]["periods"][0]["classes"]["commodity"]["rows"][0][2] += 5
    b = K.Book()
    AF.audit(b, prof, files, rv, R13, dict(fam={}, funds={}), {}, Hh, rules, None, log=lambda *a: None)
    ok(any(r["result"] == K.FAIL and "第 1 列：市值" in r["item"] for r in b.rows), "改壞明細檔 2024 商品第 1 列市值 → 抓到")
    rv[0]["max_usd"] = str(float(rv[0]["max_usd"]) + 10)
    b = K.Book()
    AF.audit_site(b, prof, rv, AF.Classes(*AF.load_rules(rules), keep["stock"].values(), _Sec()), R13["R"], {}, [])
    ok(any(r["result"] == K.FAIL and "歷年最大市值" in r["item"] for r in b.rows), "改壞覆核表第 1 列的歷年最大市值 → 抓到")
    t = "13F 看穿 ETF 後的債市比重：2024 年底 10% → 2025-09（最新一季） 20%；最高 2025-09（最新一季） 20%、最低 2024 年底 10%；相鄰兩期變化最大的是 2024 年底 → 2025-09（最新一季）（+10.0 個百分點）。只有 2 期，樣本少。"
    b = K.Book()
    AF.chk_see(b, "five", t, "13F 看穿 ETF 後的債市比重", [("2024 年底", 0.1), ("2025-09（最新一季）", 0.2)])
    ok(all(r["result"] == K.PASS for r in b.rows), "句子檢查：起點→終點、最高最低、變化最大的一段、樣本少")
    b = K.Book()
    AF.chk_see(b, "five", t.replace("→ 2025-09（最新一季） 20%", "→ 2025-09（最新一季） 21%"), "13F 看穿 ETF 後的債市比重", [("2024 年底", 0.1), ("2025-09（最新一季）", 0.2)])
    ok(any(r["result"] == K.FAIL for r in b.rows), "句子裡的終點改成 21% → 不符")
    ok(AF.money_text("$337.4B") == (337.4e9, 0.05e9) and AF.money_text("$1.22 兆")[0] == 1.22e12, "金額文字：B、兆")
    # 規則表測例重跑、合理性線索
    rl, cus = AF.load_rules(rules)
    ok(all(AF.match(rl, AF.text_of(*r["example"].partition(" | ")[::2]), True)["id"] == r["id"] for r in rl), f"規則表 {len(rl)} 條的測例用稽核自己的比對程式都命中自己")
    iss = AF.load_issuer(rules)
    b = K.Book()
    AF.audit_issuer(b, iss, AF.Classes(rl, cus, keep["stock"].values(), _Sec(), iss))
    ok(iss["rx"] is not None and not [r for r in b.rows if r["result"] == K.FAIL], f"[fund_issuer]：{len(iss['ex'])} 個正測例、{len(iss['not_'])} 個反測例用稽核自己的比對重跑都對")
    b = K.Book()
    AF.audit_issuer(b, dict(iss, not_=iss["not_"] + ["SCHWAB STRATEGIC TR | COM"]), AF.Classes(rl, cus, [], _Sec(), iss))
    ok(any(r["result"] == K.FAIL and "反測例" in r["item"] for r in b.rows), "反測例被 [fund_issuer] 命中 → 不符")
    stI = {"80852486": S("SCHWAB STRATEGIC TR", "SHT TM US TRES", 10.0, "808524862"), "11111111": S("SCHWAB STRATEGIC TR", "COM", 5.0, "111111111"),
           "22222222": S("ANGEL OAK FUNDS TRUST", "OAK ULTRASHORT", 3.0, "222222222")}
    CI = AF.Classes(rl, cus, [stI], _Sec(), iss)
    ok(CI.classify("80852486") == ("bond", "bond") and CI.issfund["80852486"] and not CI.secfund["80852486"], "發行人名稱命中 [fund_issuer] → 認成基金、依規則判債市（不是個股）")
    b = K.Book()
    AF.audit_issuer(b, iss, CI)
    its = {r["item"] for r in b.rows if r["result"] == K.REVIEW}
    ok("[fund_issuer] 認成基金、但看起來像一般公司" in its and "發行人像 ETF 信託、但仍被當個股" in its, "可疑清單：title 是 COM 卻被認成基金、像 ETF 信託卻仍是個股 → 待人工核對")
    b = K.Book()
    AF.chk_see(b, "five", "x：1998 年底～2000 年底 每一期都是 100%。", "x", [("1998 年底", 1.0), ("1999 年底", 0.99996), ("2000 年底", 1.0)])
    b2 = K.Book()
    AF.chk_see(b2, "five", "x：1998 年底～2000 年底 每一期都是 99%。", "x", [("1998 年底", 1.0), ("1999 年底", 0.99996), ("2000 年底", 1.0)])
    ok(all(r["result"] == K.PASS for r in b.rows) and any(r["result"] == K.FAIL for r in b2.rows), "幾乎不變的句型（最高−最低 < 0.05pp）：100% 通過、改成 99% 不符")

    print("[audit selftest] 波克夏債券附註（假 FilingSummary＋假附註頁：HTML 版與 2009 年式的跳脫 XML 版）")
    from . import brk_bs as BS
    td_ = lambda *c: "<tr>" + "".join(f"<td>{x}</td>" for x in c) + "</tr>"   # noqa: E731
    page = ("<table class=\"report\"><tr><th>Investments in fixed maturity securities</th></tr><tr><td class=\"text\"><div>Investments in fixed maturity securities are summarized by type "
            "below (in millions).</div><table>" + td_("", "Amortized<br/>Cost", "Unrealized Gains", "Unrealized Losses", "Fair Value") + td_("December 31, 2025")
            + td_("U.S. Treasury, U.S. government corporations and agencies", "$", "3,835", "$", "14", "$", "—", "$", "3,849")
            + td_("Foreign governments", "12,493", "58", "(", "9", ")", "12,542") + td_("Corporate and other", "1,197", "232", "(", "4", ")", "1,425")
            + td_("", "$", "17,525", "$", "304", "$", "(", "13", ")", "$", "17,816") + td_("December 31, 2024") + td_("Foreign governments", "9,443", "16", "(", "97", ")", "9,362")
            + td_("", "$", "9,443", "$", "16", "$", "(", "97", ")", "$", "9,362") + "</table></td></tr></table>")
    fs = ("<FilingSummary><MyReports><Report><HtmlFileName>R14.htm</HtmlFileName><ShortName>Investments in fixed maturity securities</ShortName></Report>"
          "<Report><HtmlFileName>R66.htm</HtmlFileName><ShortName>Investments in fixed maturity securities (Detail)</ShortName></Report></MyReports></FilingSummary>")
    N = AF.read_note(page, 2025)
    ok(N["rows"] and [r[0] for r in N["rows"]] == ["U.S. Treasury, U.S. government corporations and agencies", "Foreign governments", "Corporate and other"]
       and N["rows"][1][2] == 12542e6 and N["total"] == 17816e6, f"附註表（逐列讀）：列名、Fair Value 欄、合計、不收前一年 {N.get('why')}")
    x09 = ("<InstanceReport><Row><Cell><NonNumbericText>" + __import__("html").escape(
        "<div>as of December 31, 2009 and 2008 are summarized below (in millions).</div><table>" + td_("", "Amortized Cost", "Unrealized Gains", "Unrealized Losses *", "Fair Value")
        + td_("December 31, 2009") + td_("Corporate bonds", "$ 13,094", "$ 2,080", "$ (502 )", "$ 14,672") + td_("Mortgage-backed securities", "3,961", "310", "(26 )", "4,245")
        + td_("", "$ 17,055", "$ 2,390", "$ (528 )", "$ 18,917") + td_("Insurance and other", "$ 12,943", "$ 1,864", "$ (498 )", "$ 14,309")
        + td_("", "$ 17,055", "$ 2,390", "$ (528 )", "$ 18,917") + "</table>") + "</NonNumbericText></Cell></Row></InstanceReport>")
    N9 = AF.read_note(x09, 2009)
    ok(N9["rows"] and len(N9["rows"]) == 2 and N9["total"] == 18917e6, f"2009 式跳脫 XML：合計之後依部門再拆的列不收 {N9.get('why')}")
    with tempfile.TemporaryDirectory() as td:
        rb = pathlib.Path(td)
        (rb / "000000000126000001").mkdir()
        (rb / "000000000126000001" / "FilingSummary.xml").write_text(fs, encoding="utf-8")
        (rb / "000000000126000001" / "R14.htm").write_text(page, encoding="utf-8")
        r = BS.parse_fixed_note(page, 2025)          # 網站程式產生頁面
        r.update(year=2025, acc="0000000001-26-000001", page="R14.htm", url="u", bs_fixed=17816e6, bs_gap=0.0, bs_note=None)
        BN = FV.bond_notes([r])
        L = BN["years"][-1]
        x = dict(bs=dict(years=[dict(year=2025, acc="0000000001-26-000001")]),
                 five=dict(markets=[dict(id="bond", sources=[dict(kind="bs", sub=f"附註依類型（2025 年底，÷附註合計 {I._fmt_usd(L['total'])}）："
                                                                      + "、".join(f"{q[0]} {FV.fpct(q[3])}" for q in L["rows"]))])]))
        Fd = dict(bs=dict(bond_notes=BN))
        BSMf = {2025: dict(sums=dict(fixed=17816e6))}
        b = K.Book()
        AF.audit_notes(b, x, Fd, rb, BSMf, log=lambda *a: None)
        bad = [q for q in b.rows if q["result"] == K.FAIL]
        ok(len(b.rows) > 15 and not bad, f"假附註 {len(b.rows)} 筆全部通過" + (f"（不符：{[(q['item'], q['page'], q['calc']) for q in bad[:3]]}）" if bad else ""))
        BN["years"][0]["rows"][1][2] += 1e6
        b = K.Book()
        AF.audit_notes(b, x, Fd, rb, BSMf, log=lambda *a: None)
        bad = [q for q in b.rows if q["result"] == K.FAIL]
        ok(len(bad) == 1 and "Foreign governments" in bad[0]["note"] and "公允價值" in bad[0]["item"], f"改壞 2025 外國政府債 +1 百萬美元 → 剛好抓到 1 筆不符（{[q['item'] for q in bad]}）")
        b = K.Book()
        AF.audit_notes(b, x, Fd, rb, {2025: dict(sums=dict(fixed=17000e6))}, log=lambda *a: None)
        ok(any(q["result"] == K.FAIL and "差 > 1%" in q["item"] for q in b.rows), "附註合計和資產負債表差 4.8%、網站沒寫原因 → 不符")


def selftest_hfagg(ok):
    """對沖基金業整體（J）：假 OFR／聯準會快取 → 網站程式產生 site.json → 稽核全部通過 → 改壞一個數字要抓得到。"""
    print("[audit selftest] 對沖基金業整體（假 OFR／聯準會快取）")
    from . import audit_hfagg as AH
    from . import hfagg as HF
    # bump=2：假數字剛好不落在「兩位小數再四捨五入到一位」會錯的邊界（bump=0 時網站句子有 1 處雙重四捨五入，見最後一個測例）
    resp, dates, val = HF._fake_world(bump=2.0)
    with tempfile.TemporaryDirectory() as td:
        cache = pathlib.Path(td) / "raw"
        fx = HF.Fetcher(cache=cache, getter=lambda url, timeout=None: (200, resp[url]) if url in resp else (404, b""), sleep=lambda s: None, log=lambda *a: None)
        HF.refresh(cache=cache, fetcher=fx, log=lambda *a: None)
        site = HF.make_site(cache=cache)
        b = K.Book()
        AH.audit(b, cache, site, KNOW, log=lambda *a: None)
        bad = [r for r in b.rows if r["result"] == K.FAIL]
        ok(len(b.rows) > 1000 and not bad, f"假資料 {len(b.rows)} 筆全部通過" + (f"（不符：{[(r['subject'], r['item'], r['page'], r['calc']) for r in bad[:3]]}）" if bad else ""))
        site["markets"][2]["long"][1] = round(site["markets"][2]["long"][1] + 0.5, 2)
        b = K.Book()
        AH.audit(b, cache, site, KNOW, log=lambda *a: None)
        bad = [r for r in b.rows if r["result"] == K.FAIL]
        ok(len(bad) == 1 and bad[0]["item"] == "多方占淨資產" and "匯市" in bad[0]["subject"], f"改壞匯市第 2 季多方占淨資產 +0.5 個百分點 → 剛好抓到 1 筆不符（{[(r['subject'], r['item']) for r in bad]}）")
        site = HF.make_site(cache=cache)
        site["markets"][3]["long"] = [1.0] * len(site["dates"])
        b = K.Book()
        AH.audit(b, cache, site, KNOW, log=lambda *a: None)
        ok(any(r["result"] == K.FAIL and "商品列沒有任何數字" in r["item"] for r in b.rows), "商品列被塞了數字 → 不符")
        site = HF.make_site(cache=cache)
        site["cohort"]["rows"][0]["style"] += "（改過）"
        b = K.Book()
        AH.audit(b, cache, site, KNOW, log=lambda *a: None)
        ok(any(r["result"] == K.FAIL and "style 和 inst_scale.toml" in r["item"] for r in b.rows), "分群表的 style 和 inst_scale.toml 不同 → 不符")
    resp, dates, val = HF._fake_world()
    with tempfile.TemporaryDirectory() as td:
        cache = pathlib.Path(td) / "raw"
        fx = HF.Fetcher(cache=cache, getter=lambda url, timeout=None: (200, resp[url]) if url in resp else (404, b""), sleep=lambda s: None, log=lambda *a: None)
        HF.refresh(cache=cache, fetcher=fx, log=lambda *a: None)
        b = K.Book()
        AH.audit(b, cache, HF.make_site(cache=cache), KNOW, log=lambda *a: None)
        bad = [r for r in b.rows if r["result"] == K.FAIL]
        ok(not bad, "bump=0 的假資料（8.352% 這種 .x5 邊界）：網站改成從原始值格式化一次後，句子全部通過" + (f"（不符：{[(r['item'], r['page']) for r in bad[:2]]}）" if bad else ""))
    b = K.Book()
    AH.chk_seen(b, "x：2019Q4 8.3% → 2020Q1 8.3%（+0.0 個百分點）；最高 8.3%（2020Q1）、最低 8.3%（2019Q4）；2019Q4→2020Q1 8.3%→8.3%（+0.0）。", "x",
                ["2019-12-31", "2020-03-31"], [8.333, 8.352])
    ok(any(r["result"] == K.FAIL and "最新" in r["item"] for r in b.rows), "句子把 8.352% 印成 8.3%（雙重四捨五入，應為 8.4%）→ 不符")


def main(argv=None):
    ap = argparse.ArgumentParser(description="數字稽核：機構檔案與熱錢部位的每一個數字由獨立程式重算比對")
    ap.add_argument("--only", choices=CATS)
    ap.add_argument("--online", action="store_true", help="連線核對知識檔出處（手動）")
    ap.add_argument("--md", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.md:
        S = _load(OUT / "site.json")
        if not S:
            print("還沒有 data/audit/site.json，先跑 python3 -m gfd.audit")
            return 1
        sys.stdout.write(markdown(S))
        return 0
    if a.online:
        from . import audit_cite as AC
        book = K.Book()
        E = AC.entries(KNOW)
        st = AC.online(book, E, cache_dir=OUT / "cite_cache")
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / ONLINE_NAME).write_text(json.dumps(dict(at=dt.datetime.now(TPE).isoformat(timespec="seconds"), stats=st, rows=book.rows), ensure_ascii=False),
                                       encoding="utf-8")
        print(f"[audit] 連線核對 {st['n']} 條：找得到 {st['ok']}、待人工核對 {st['review']}、打不開 {st['closed']}、不符 {st['mismatch']}；請求 {st['requests']} 次（快取 {st['cached']}） → {OUT / ONLINE_NAME}")
        print("[audit] 重跑離線稽核把結果併進網頁：python3 -m gfd.audit")
        return 0
    book, meta = run_all(only=a.only)
    c = _counts(book.rows)
    if not a.only:
        write_outputs(book, meta)
        (OUT / "fingerprint").write_text(fingerprint() + "\n", encoding="utf-8")
    print(f"[audit] {c['n']:,} 筆：通過 {c['pass_']:,}（已揭露差異 {c['disclosed']}）、不符 {c['fail']:,}、待人工核對 {c['review']:,}、無法驗證 {c['unverifiable']:,}；{meta}")
    for cat, v in collections.OrderedDict((k, _counts([r for r in book.rows if r["cat"] == k])) for k in CATS).items():
        if v["n"]:
            print(f"  {CAT_ZH[cat]}：{v['n']:,} 筆、通過 {v['pass_']:,}、不符 {v['fail']:,}、待人工核對 {v['review']:,}、無法驗證 {v['unverifiable']:,}")
    return 2 if c["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
