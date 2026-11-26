"""數字稽核（2026-11-26，規格 K）：機構檔案與熱錢部位兩個分頁上的數字，由獨立程式從原始申報／原始檔重算後逐項比對。

為什麼：擁有者要把這些數字拿去研究會議報告（「驗證每項數字」）。之前的驗收只是抽查；這裡做成每次資料更新都會重跑的全面稽核。
原則（規格 K）：
  1. 獨立重算：gfd/audit_13f.py、audit_nport.py、audit_shorts.py、audit_cot.py、audit_cite.py 各自寫最小的解析器讀原始檔，
     不呼叫 inst13f／inst13f_profiles／nport／shorts／cot／cot_long／sic 的解析與計算函式（只 import 它們的常數＝設定；設定本身由 F 類另查）。
  2. 逐項：每個檢查一筆紀錄 {id、類別、機構／標的、期間、頁面上的值、重算值、差、容許誤差、結果、原始來源、說明}；
     結果只有 通過／不符／無法驗證（另有「已揭露的差異」：封面總值對帳超過 ±0.5% 而網站 coverage 已註明的，不算不符）。
  3. 不藏：不符與無法驗證全部列在網頁與 CSV；容許誤差事前寫死在 gfd/audit_core.py，不因結果調整。
  4. 發現不符不改網站程式，列出來由主對話決定。
類別：13f（A）、nport（B）、shorts（C）、cot（D）、cite（E，知識檔出處）、config（F，設定表本身）。

指令：
  python3 -m gfd.audit                  全部離線檢查（約 2～3 分鐘），寫 data/audit/site.json、audit_checks.csv
  python3 -m gfd.audit --only 13f       只跑一類（13f|nport|shorts|cot|cite|config；只印結果、不寫檔）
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
CATS = ("13f", "nport", "shorts", "cot", "holdings", "bs", "alloc", "cite", "config")
CAT_ZH = {"13f": "13F 持股", "nport": "N-PORT 基金持股", "shorts": "具名空單", "cot": "熱錢部位（CFTC）", "holdings": "持股瀏覽器與 N-PORT 明細",
          "bs": "波克夏資產負債表", "alloc": "總資產配置與跨機構總表", "cite": "知識檔出處", "config": "設定表"}
TAB_ZH = {"profiles": "機構檔案", "cot": "熱錢部位"}
CSV_NAME = "audit_checks.csv"
CSV_PUBLIC = "audit_checks_public.csv"
ONLINE_NAME = "cite_online.json"
COT_PREV = "cot_test_prev.json"
SITE_FILES = {"inst13f": DATA / "inst13f" / "site.json", "profiles": DATA / "inst13f" / "profiles.json", "nport": DATA / "nport" / "site.json",
              "shorts": DATA / "shorts" / "site.json", "cot": DATA / "cot" / "site.json"}
METHOD = [
    "每個數字由獨立程式（gfd/audit_*.py）從原始檔重算：SEC 13F 與 N-PORT 原始申報、英德荷日主管機關的空單原始檔、CFTC 持倉報告壓縮檔；不呼叫產生網站數字的程式，只共用設定表（機構清單、分割表、SIC 對照表、標的代碼）。例外（抽樣）：具名空單的「每月揭露中檔數」每家抽 24 個月（固定種子）加最近 12 個月，不是每個月都重算；現行清單則是每一筆都重算。",
    "容許誤差事前寫死：整數與檔數完全相等；金額相對差 ≤ 1e-9（網站存整數美元的，四捨五入後相同）；比重 |差| ≤ 0.005 個百分點，網站存的位數較粗時取半個顯示單位；13F 封面總值對帳照原規則 ±0.5%。",
    "待人工核對＝規則找不到證據、但也不能判定是錯（知識檔敘述裡有原文摘錄沒有的數字；PDF 表格字都在但順序不同），逐條列出找不到的是什麼；知識檔可以加 derived 欄位寫明算式（例 \"2008 − 1975 = 33\"），稽核會真的算一遍、式中每個數字都要在原文摘錄裡。",
    "無法驗證＝沒有獨立的東西可比，原因寫在每一筆（例：頁面只列前 20 大的逐檔產業、同期價格來自 Yahoo 快取、第一次執行沒有上一版可比）。",
    "危機段與平時的起訖日來自事件研究的價格分段，本稽核照網站給的日期重算部位，不重算分段本身。",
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


DEPS = {"holdings": ("13f", "nport"), "alloc": ("13f", "nport", "shorts", "bs"), "bs": ("13f",)}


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
            bk.unverifiable(cat, "這一類稽核", None, f"稽核程式本身出錯：{type(exc).__name__}: {exc}", tab="cot" if cat == "cot" else "profiles")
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
                cat_zh=CAT_ZH, tab_zh=TAB_ZH, method=METHOD, total=_counts(rows), by_cat=by_cat, by_tab=by_tab, by_inst=by_inst,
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
    for sub in ("raw/inst13f", "raw/sic", "raw/nport", "raw/shorts", "raw/cot"):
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
    print(f"[audit selftest] {'通過' if not fails else f'{len(fails)} 項失敗'}")
    return 0 if not fails else 1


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
