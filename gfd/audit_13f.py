"""數字稽核 A：13F（data/inst13f/site.json、profiles.json）由獨立程式從原始申報重算（2026-11-26，規格 K）。

原則：不呼叫 gfd/inst13f.py、inst13f_profiles.py、sic.py 的解析與計算函式；只 import 它們的「設定」常數
（機構清單與 CIK、路徑、單位切換日、容許值、分割表、SIC 對照表、覆寫表、名稱縮寫表、關鍵字表、門檻）。
解析器（XML 用正規表示式逐欄取、舊文字格式用「檢查碼正確的 CUSIP 後面兩個數字」）、選申報、合併、分割、換代碼配對、
產業分類、主動／漲跌拆解全部在這裡另寫一次。舊文字格式本檔只做「嚴格」與「8 碼／缺前導 0」兩種讀法，
讀出來和封面總值對不上（差 > VALUE_TOL）的年份，那一年所有數字記「無法驗證」，不硬猜。
"""
import collections
import gzip
import html
import json
import pathlib
import re
import statistics

from . import inst13f as I          # 只用常數
from . import inst13f_profiles as PRF  # 只用常數
from . import sic as SIC            # 只用常數

CAT = "13f"
TECH = I.TECH
SECTORS = I.SECTORS


# ───────────────────────── 原始檔 ─────────────────────────
def _cik10(c):
    return str(int(c)).zfill(10)


def filings_of(raw, cik):
    """submissions（主檔＋分頁檔）→ [dict(form, report, filed, acc, cik)]、名稱。"""
    rows, name = [], None
    d = raw / "submissions"
    for p in sorted(d.glob(f"CIK{_cik10(cik)}*.json")):
        j = json.loads(p.read_text(encoding="utf-8"))
        if "filings" in j:
            name = j.get("name")
            blk = j["filings"].get("recent") or {}
        else:
            blk = j
        forms = blk.get("form") or []
        reps = blk.get("reportDate") or []
        for k, f in enumerate(forms):
            rows.append(dict(form=f, report=(reps[k] if k < len(reps) else "") or "", filed=blk["filingDate"][k], acc=blk["accessionNumber"][k],
                             cik=str(int(cik))))
    return rows, name


def path_of(raw, cik, acc):
    return raw / "filings" / str(int(cik)) / f"{acc}.txt.gz"


def read_text(p):
    return gzip.decompress(p.read_bytes()).decode("utf-8", "replace")


_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def yearly_picks(inst, raw):
    """每年一份：13F-HR（不含 /A）、同一申報期間取最早申報；每年取申報期間最晚的那份；多個 CIK 同一年時取期間較晚、同期間取清單後面的 CIK。"""
    out = {}
    for cik, _ in inst["ciks"]:
        fl, _ = filings_of(raw, cik)
        first = {}
        for r in fl:
            if r["form"] != "13F-HR" or not _DATE.match(r["report"]):
                continue
            if r["report"] not in first or r["filed"] < first[r["report"]]["filed"]:
                first[r["report"]] = r
        per = {}
        for rep in sorted(first):
            y = int(rep[:4])
            if y not in per or rep > per[y]["report"]:
                per[y] = first[rep]
        for y, r in per.items():
            if y not in out or r["report"] >= out[y]["report"]:
                out[y] = r
    return out


def latest_two(inst, raw):
    by = {}
    for cik, _ in inst["ciks"]:
        fl, _ = filings_of(raw, cik)
        for r in fl:
            if r["form"] != "13F-HR" or not _DATE.match(r["report"]) or not path_of(raw, r["cik"], r["acc"]).exists():
                continue
            cur = by.get(r["report"])
            if cur is None or (r["filed"], r["cik"]) < (cur["filed"], cur["cik"]):
                by[r["report"]] = r
    return [by[k] for k in sorted(by)[-2:]]


# ───────────────────────── 解析（自己寫的） ─────────────────────────
def check_digit_ok(c):
    """CUSIP 第 9 碼檢查碼（模 10 雙倍加總）。"""
    if len(c) != 9 or not c[8].isdigit():
        return False
    s = 0
    for i, ch in enumerate(c[:8]):
        if ch.isdigit():
            v = int(ch)
        elif "A" <= ch <= "Z":
            v = ord(ch) - ord("A") + 10
        elif ch in "*@#":
            v = 36 + "*@#".index(ch)
        else:
            return False
        if i % 2:
            v *= 2
        s += v // 10 + v % 10
    return (10 - s % 10) % 10 == int(c[8])


def _tag(block, tag):
    m = re.search(rf"<(?:[\w-]+:)?{tag}\b[^>]*>(.*?)</(?:[\w-]+:)?{tag}\s*>", block, re.S | re.I)
    return html.unescape(m.group(1)).strip() if m else ""


def _fnum(s):
    s = (s or "").replace(",", "").replace("$", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def parse_xml_table(text):
    """XML 資訊表：每個 infoTable 區塊取 nameOfIssuer、titleOfClass、cusip、value、sshPrnamt、sshPrnamtType、putCall。"""
    rows = []
    for blk in re.findall(r"<(?:[\w-]+:)?infoTable\b[^>]*>(.*?)</(?:[\w-]+:)?infoTable\s*>", text, re.S | re.I):
        pc = _tag(blk, "putCall").upper()
        typ = _tag(blk, "sshPrnamtType").upper() or "SH"
        rows.append(dict(name=" ".join(_tag(blk, "nameOfIssuer").split()), cls=_tag(blk, "titleOfClass"), cusip=_tag(blk, "cusip").upper(),
                         value=_fnum(_tag(blk, "value")) or 0.0, shares=_fnum(_tag(blk, "sshPrnamt")) or 0.0, kind=pc or typ))
    return rows


def cover_xml(text):
    tv, te = _tag(text, "tableValueTotal"), _tag(text, "tableEntryTotal")
    return _fnum(tv) if tv else None, _fnum(te) if te else None


def _plain(text):
    if re.search(r"<t[dr][\s>]", text, re.I):
        text = re.sub(r"(?i)</t[dh]\s*>", "  ", text)
        text = re.sub(r"(?i)<br\s*/?>|</tr\s*>|</p\s*>|</div\s*>", "\n", text)
        text = re.sub(r"<[^>]+>", " ", text)
    return html.unescape(text).replace("\xa0", " ")


_C9 = re.compile(r"(?<![0-9A-Z])([0-9A-Z]{6})[ -]?([0-9A-Z]{2})[ -]?([0-9])(?![0-9A-Z])")
_C8 = re.compile(r"(?<![0-9A-Z.,$/-])([0-9A-Z]{8})(?![0-9A-Z.,/-])")
_NUMTOK = re.compile(r"(?<![\w.,$/-])\$?(\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\w,.%/-])")


def _numbers(s):
    out = []
    for m in _NUMTOK.finditer(s):
        v = _fnum(m.group(0))
        if v is not None:
            out.append(v)
    return out


def _kind_of(rest):
    """PUT／CALL 欄：寫成 PUT、CALL，或「SH P」「SH C」（股數類別欄後面一格）。"""
    if re.search(r"\bPUTS?\b|\bSHS?\s+P\b", rest):
        return "PUT"
    if re.search(r"\bCALLS?\b|\bSHS?\s+C\b", rest):
        return "CALL"
    if re.search(r"\bPRN\b", rest):
        return "PRN"
    return "SH"


def _pad_doc(body):
    """這份申報的 8 位純數字 CUSIP 是不是「前導 0 被吃掉」：補 0 後檢查碼正確的 ≥ 80% 才算（隨機約 10%）。"""
    toks = re.findall(r"(?<![\w.,$/-])(\d{8})(?=\s)", body.upper())
    return bool(toks) and sum(check_digit_ok("0" + t) for t in toks) >= 0.8 * len(toks)


KNOWN = set()          # 快取裡所有 XML 資訊表出現過、檢查碼正確的 9 碼 CUSIP（compute 先掃一遍）


def known_from_xml(raw):
    out = set()
    for f in sorted((raw / "filings").rglob("*.txt.gz")):
        t = read_text(f)
        if "nformationTable" not in t:
            continue
        for c in re.findall(r"<(?:[\w-]+:)?cusip>\s*([0-9A-Za-z]{9})\s*<", t):
            if check_digit_ok(c.upper()):
                out.add(c.upper())
    return out


def scan_text(body, mode):
    """mode＝strict：只收檢查碼正確的 9 碼 CUSIP；mode＝eight：另收 8 碼（整份申報多數補 0 後檢查碼正確、或補 0 後是別份 XML 申報過的 CUSIP 才補 0，否則當前 8 碼）、
    選擇權的替代 CUSIP、被吃掉前導 0 的 5～8 位數字。市值欄寫「-」＝0；市值和股數黏成一串（≥ 1e10）時用後面的投票權股數拆開，拆不開就不收。"""
    rows = []
    pad = mode == "eight" and _pad_doc(body)
    last, pend = None, []
    for line in body.splitlines():
        up = line.upper()
        hit = None
        if mode == "carry" and last is not None and not _C9.search(up):
            m = re.match(r"^\s{15,}\$?(\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s+(\d{1,3}(?:,\d{3})+|\d+)\s", line)
            if m:
                rows.append(dict(last, value=_fnum(m.group(1)), shares=_fnum(m.group(2))))
                pend = []
                continue
        for m in _C9.finditer(up):
            c = "".join(m.groups())
            if check_digit_ok(c) and len(set(c)) > 1:
                hit = (c, m.start(), m.end())
                break
        if hit is None:                      # 類別欄和 CUSIP 黏在一起（例 AMERICAN DEP SHS22943F100）
            for m in re.finditer(r"(?<=[A-Z])([0-9][0-9A-Z]{7}[0-9])(?![0-9A-Z])", up):
                if m.start() >= 8 and check_digit_ok(m.group(1)):
                    hit = (m.group(1), m.start(), m.end())
                    break
        if hit is None and mode == "eight":
            for m in _C8.finditer(up):
                c = m.group(1)
                if m.start() < 8 or sum(ch.isdigit() for ch in c) < 3 or len(set(c)) == 1:
                    continue
                if c.isdigit() and check_digit_ok("0" + c) and (pad or "0" + c in KNOWN):
                    c = "0" + c
                hit = (c, m.start(), m.end())
                break
        if hit is None and mode == "eight":     # 選擇權常用的替代 CUSIP（第 9 碼不是檢查碼，例 002824950）
            for m in re.finditer(r"(?<![0-9A-Z.,$/-])([0-9A-Z]{9})(?![0-9A-Z.,/-])", up):
                c = m.group(1)
                if m.start() >= 8 and sum(ch.isdigit() for ch in c) >= 3 and len(set(c)) > 1:
                    hit = (c, m.start(), m.end())
                    break
        if hit is None and mode == "eight":     # 前導 0 被試算表吃掉（例 2824100＝002824100）：名稱後第一個 5～8 位整數，補 0 後檢查碼正確
            m = re.compile(r"(?<![\w.,$/+-])\d+(?![\w.,%/-])").search(up, 8)
            if m and 5 <= len(m.group(0)) <= 8 and check_digit_ok(m.group(0).zfill(9)):
                hit = (m.group(0).zfill(9), m.start(), m.end())
        if hit is None:
            if mode == "carry":
                t = line.strip()
                if "<S>" in t or "---" in t or re.search(r"(?i)column|name of|issuer|title of|discretion|authority|total|investment\s*$", t):
                    pend = []
                elif t and re.fullmatch(r"[A-Za-z&.,'()/\- ]+", t) and re.search(r"[A-Za-z]{2,}", t):
                    pend = (pend + [t])[-3:]
            continue
        c, a, b = hit
        rest = re.sub(r"^\s+-(?=\s)", " 0", up[b:])
        nums = _numbers(rest)
        if len(nums) < 2:
            continue
        if nums[0] >= 1e10 and len(nums) >= 3:
            v0 = f"{nums[0]:.0f}"
            tail = next((f"{x:.0f}" for x in [sum(nums[1:4]), sum(nums[1:])] + nums[1:]
                         if x >= 1 and v0.endswith(f"{x:.0f}") and len(f"{x:.0f}") < len(v0)), None)
            if tail is None:
                continue
            nums = [float(v0[:-len(tail)]), float(tail)] + nums[1:]
        name = " ".join(line[:a].split()).strip(" |")
        if mode == "carry":
            name = " ".join(re.sub(r"\.{2,}", " ", " ".join(pend + [name])).split())
            pend = []
        name = name[:80]
        rows.append(dict(name=name, cls="", cusip=c, value=nums[0], shares=nums[1], kind=_kind_of(up[b:])))
        last = dict(name=name, cls="", cusip=c, kind=rows[-1]["kind"])
    return rows


def cover_text(body):
    m = re.search(r"(?is)information\s+table\s+value(?:\s*\([^)]*\))?\s+total", body)
    total = None
    if m:
        tail = re.sub(r"\([^)]*\)", " ", body[m.end():m.end() + 160])
        n = re.search(r"\$?\s*(\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", tail)
        total = _fnum(n.group(0)) if n else None
    m = re.search(r"(?is)information\s+table\s+entry\s+total\s*[:\-]?\s*([\d,]+)", body)
    return total, (_fnum(m.group(1)) if m else None)


CONF = re.compile(r"(?is)confidential\s+(?:information|treatment)|<(?:\w+:)?isConfidentialOmitted>\s*true")


def parse(text, filed):
    """→ dict(ok, why, fmt, rows（美元）, sum, declared, entries, confidential)。"""
    is_xml = re.search(r"<(?:[\w-]+:)?informationTable\b", text, re.I) is not None
    conf = bool(CONF.search(text))
    if is_xml:
        rows = parse_xml_table(text)
        declared, entries = cover_xml(text)
        fmt = "xml"
    else:
        body = _plain(text)
        declared, entries = cover_text(body)
        rows, fmt = scan_text(body, "strict"), "strict"
        if declared and (not rows or abs(sum(r["value"] for r in rows) / declared - 1) > I.VALUE_TOL):
            r8 = scan_text(body, "eight")
            if r8 and (not rows or abs(sum(r["value"] for r in r8) / declared - 1) < abs(sum(r["value"] for r in rows) / declared - 1)):
                rows, fmt = r8, "eight"
        if declared and (not rows or abs(sum(r["value"] for r in rows) / declared - 1) > I.VALUE_TOL):
            rc = scan_text(body, "carry")       # 同一檔股票分很多列、只有第一列有名稱與 CUSIP（波克夏 1998～2011）：對上封面才採用
            if rc and abs(sum(r["value"] for r in rc) / declared - 1) <= I.VALUE_TOL:
                rows, fmt = rc, "carry"
    raw_sum = sum(r["value"] for r in rows)
    res = dict(fmt=fmt, confidential=conf, entries=entries, ok=True, why="")
    if not rows:
        res.update(ok=False, why="獨立解析器讀不到任何持股列")
    elif not declared:
        res.update(ok=False, why="封面讀不到資訊表總值，沒有東西可以對帳")
    elif abs(raw_sum / declared - 1) > I.VALUE_TOL:
        res.update(ok=False, why=f"獨立解析器的加總和封面差 {100 * (raw_sum / declared - 1):+.1f}%（> {100 * I.VALUE_TOL:.0f}%），"
                                  f"{'舊文字格式（本稽核有嚴格、8 碼、多列接續三種讀法）' if not is_xml else 'XML'}，不硬猜")
    mult = 1.0 if filed >= I.DOLLAR_UNIT_FROM else 1000.0
    sh = [r for r in rows if r["kind"] == "SH" and r["shares"] > 0 and r["value"] > 0]
    if sh:
        med = statistics.median(r["value"] * mult / r["shares"] for r in sh)
        lo, hi = I.PRICE_OK
        alt = 1000.0 if mult == 1.0 else 1.0
        if not lo <= med <= hi and lo <= med * alt / mult <= hi:
            mult = alt
    for r in rows:
        r["value"] *= mult
    res.update(rows=rows, sum=raw_sum * mult, declared=declared * mult if declared is not None else None, mult=mult)
    return res


def amendment_kind(text):
    if re.search(r"(?is)<(?:\w+:)?amendmentType>\s*NEW\s+HOLDINGS", text) or re.search(r"(?is)\[\s*X\s*\]\s*adds\s+new\s+holdings", text):
        return "new"
    return "other"


def merge_new_holdings(parsed, inst, raw, report):
    """同期間「新增持股」型 13F-HR/A（快取裡有的）併進來；各自要對得上自己的封面。回傳併入的受理號。"""
    used = []
    am = []
    for cik, _ in inst["ciks"]:
        fl, _ = filings_of(raw, cik)
        am += [r for r in fl if r["form"] == "13F-HR/A" and r["report"] == report and path_of(raw, r["cik"], r["acc"]).exists()]
    for a in sorted(am, key=lambda r: (r["filed"], r["acc"])):
        t = read_text(path_of(raw, a["cik"], a["acc"]))
        if amendment_kind(t) != "new":
            continue
        pa = parse(t, a["filed"])
        if not (pa["ok"] and pa["rows"]):
            continue
        parsed["rows"] += pa["rows"]
        parsed["sum"] += pa["sum"]
        if parsed["declared"] is not None and pa["declared"] is not None:
            parsed["declared"] += pa["declared"]
        used.append(a["acc"])
    return used


# ───────────────────────── 整理 ─────────────────────────
def kind_class(k):
    return k if k in ("PUT", "CALL", "PRN") else "SH"


def positions(rows):
    pos = {}
    for r in rows:
        key = (r["cusip"][:8], kind_class(r["kind"]))
        p = pos.get(key)
        if p is None:
            p = pos[key] = dict(name=" ".join((r["name"] or "").split()), cls=r["cls"], cusip=r["cusip"], value=0.0, shares=0.0)
        elif len(r["cusip"]) > len(p["cusip"]):
            p["cusip"] = r["cusip"]
        p["value"] += r["value"]
        p["shares"] += r["shares"]
    return pos


def stock_of(pos):
    st = {}
    for (c8, k), v in pos.items():
        if k in ("PUT", "CALL") or v["value"] <= 0:
            continue
        st[c8 + ("" if k == "SH" else ":" + k)] = v
    return st


ALIAS = {e[6]: e[0] for e in I.SPLIT_TABLE if e[6]}
SPLITS_BY = collections.defaultdict(list)
for _e in I.SPLIT_TABLE:
    SPLITS_BY[_e[0]].append(_e)


def alias(st):
    for new, old in ALIAS.items():
        for suf in ("", ":PRN"):
            if new + suf in st and old + suf not in st:
                st[old + suf] = st.pop(new + suf)
    return st


def price(v):
    return v["value"] / v["shares"] if v["shares"] > 0 else None


def table_k(c, d0, d1):
    k, ev = 1.0, False
    for e in SPLITS_BY.get(c[:8], ()):
        if e[2] and d0 < e[2] <= d1:
            k *= e[3]
            ev = True
    return (c[:8] in SPLITS_BY), k, ev


def split_plan(prev_by, cur_by, periods, band):
    """依 inst13f.py 檔頭與 LIMITS 寫的規則另寫一次：表內照表；表內這段倍數 1 但像漏列的拆股 → 不確定；表外只標像分割的為不確定。"""
    hold, pr = collections.defaultdict(list), collections.defaultdict(list)
    for key, cur in cur_by.items():
        prev = prev_by[key]
        for c, v in cur.items():
            p = prev.get(c)
            if p is None or ":" in c or not (v["shares"] > 0 and p["shares"] > 0):
                continue
            hold[c].append((key, v["shares"] / p["shares"], price(p)))
            a, b = price(p), price(v)
            if a and b:
                pr[c].append(b / a)
    rmed = {c: statistics.median(x) for c, x in pr.items()}
    plan = collections.defaultdict(dict)
    for c, hs in hold.items():
        m = statistics.median(x[1] for x in hs)
        r = rmed.get(c)
        if c[:8] in SPLITS_BY:
            guard = r is not None and r <= I.SPLIT_TABLE_GUARD_R and m >= I.SPLIT_UNSURE_MED and I.SPLIT_NET_BAND[0] <= m * r <= I.SPLIT_NET_BAND[1]
            for key, s, _ in hs:
                _, k, ev = table_k(c, *periods[key])
                if k != 1.0:
                    plan[key][c] = k
                elif guard and not ev:
                    plan[key][c] = None
            continue
        if len(hs) < I.SPLIT_MIN_HOLDERS:
            continue
        p0s = [x[2] for x in hs if x[2]]
        if not p0s or r is None:
            continue
        p0 = statistics.median(p0s)
        if r <= I.SPLIT_NET_R and m >= I.SPLIT_NET_MED and I.SPLIT_NET_BAND[0] <= m * r <= I.SPLIT_NET_BAND[1]:
            for key, _, _ in hs:
                plan[key][c] = None
            continue
        fwd = m >= I.SPLIT_UNSURE_MED and p0 >= I.SPLIT_FWD_MIN_PRICE and r <= I.SPLIT_FWD_MAX_R
        rev = m <= I.SPLIT_UNSURE_MED_REV and p0 < I.SPLIT_REV_MAX_PRICE and r >= I.SPLIT_REV_MIN_R
        if fwd or rev:
            ks = I.SPLIT_COMMON_K if fwd else tuple(1 / x for x in I.SPLIT_COMMON_K)
            conc = any(sum(abs(s / k - 1) <= I.SPLIT_CONC_TOL for _, s, _ in hs) >= I.SPLIT_CONC_SHARE * len(hs) for k in ks)
            if conc and band[0] <= m * r <= band[1]:
                for key, _, _ in hs:
                    plan[key][c] = None
    return plan


def diffs_of(prev, cur, plan):
    out = []
    for c in sorted(set(prev) | set(cur)):
        p, v = prev.get(c), cur.get(c)
        if p is None:
            out.append(dict(key=c, cusip=v["cusip"], name=v["name"], kind="new", delta=v["value"], value=v["value"], prev_value=0.0, split=1.0))
        elif v is None:
            out.append(dict(key=c, cusip=p["cusip"], name=p["name"], kind="exit", delta=-p["value"], value=0.0, prev_value=p["value"], split=1.0))
        elif p["shares"] > 0 and v["shares"] > 0:
            s = v["shares"] / p["shares"]
            k = plan.get(c, 1.0) if ":" not in c else 1.0
            if k is None:
                out.append(dict(key=c, cusip=v["cusip"], name=v["name"], kind="unsure", delta=0.0, value=v["value"], prev_value=p["value"], split=1.0, ratio=s))
                continue
            adj = s / k
            delta = (v["shares"] - p["shares"] * k) * (v["value"] / v["shares"])
            if abs(delta) > 3 * max(v["value"], p["value"]):
                delta = v["value"] - p["value"]
            kind = "add" if adj >= 1 + I.ADD_MIN else ("cut" if adj <= 1 - I.ADD_MIN else "hold")
            out.append(dict(key=c, cusip=v["cusip"], name=v["name"], kind=kind, delta=delta, value=v["value"], prev_value=p["value"], split=k, ratio=adj))
    return out


def _nname(s):
    toks = re.sub(r"[^A-Z0-9 ]", " ", (s or "").upper().replace("&", " AND ")).split()
    return "".join(t for t in toks if t not in PRF._DROP)


def recode(prev, cur):
    ex = [k for k in prev if k not in cur]
    nw = [k for k in cur if k not in prev]
    nm0 = collections.Counter(_nname(v["name"]) for v in prev.values())
    nm1 = collections.Counter(_nname(v["name"]) for v in cur.values())
    is0 = collections.Counter(k[:6] for k in prev)
    is1 = collections.Counter(k[:6] for k in cur)
    by_nm, by_is = collections.defaultdict(list), collections.defaultdict(list)
    for n in nw:
        by_nm[_nname(cur[n]["name"])].append(n)
        by_is[n[:6]].append(n)
    cand = []
    for o in ex:
        po, nm = prev[o], _nname(prev[o]["name"])
        for n in sorted(set(by_nm.get(nm, []) if nm else []) | set(by_is.get(o[:6], []))):
            pn = cur[n]
            same_nm = bool(nm) and nm == _nname(pn["name"])
            same_is = o[:6] == n[:6]
            if not (same_nm or same_is) or ((":" in o) != (":" in n)) or not (po["shares"] > 0 and pn["shares"] > 0):
                continue
            r = pn["shares"] / po["shares"]
            if same_nm and nm0[nm] == 1 and nm1[nm] == 1 and PRF.NAME_TOL[0] <= r <= PRF.NAME_TOL[1]:
                pass
            elif same_is and is0[o[:6]] == 1 and is1[n[:6]] == 1 and PRF.ISSUER_TOL[0] <= r <= PRF.ISSUER_TOL[1]:
                pass
            else:
                continue
            cand.append((abs(r - 1), o, n))
    uo, un, out = set(), set(), []
    for _, o, n in sorted(cand):
        if o in uo or n in un:
            continue
        uo.add(o), un.add(n)
        out.append((o, n))
    return out


# ───────────────────────── 產業分類（依 sic.py 檔頭與常數另寫） ─────────────────────────
_ETF = re.compile(I.SECTOR_RULES[0][1])
_KW = [(s, re.compile(p)) for s, p in I.SECTOR_RULES]


def norm_key(name):
    s = (name or "").upper().replace("&", " AND ").replace("'", "")
    s = re.sub(r"\s*/\s*[A-Z]{0,4}\s*/?\s*$", "", s)
    toks = re.sub(r"[^A-Z0-9 ]", " ", s).split()
    for i, t in enumerate(toks):
        if i > 0 and t in SIC.DEBT_WORDS:
            toks = toks[:i]
            break
    joined, run = [], []
    for t in toks + [""]:
        if len(t) == 1 and t.isalpha():
            run.append(t)
            continue
        joined += ["".join(run)] if len(run) >= 2 else run
        run = []
        if t:
            joined.append(t)
    out = [SIC.ABBR.get(t, t) for t in joined if t not in SIC.DROP]
    return "".join(t for t in out if t not in SIC.DROP)


def sic_to_sector(code):
    try:
        c = int(code)
    except (TypeError, ValueError):
        return None
    for lo, hi, s, _ in SIC.SIC_RULES:
        if lo <= c <= hi:
            return s
    return None


class Sectors:
    def __init__(self, sic_dir, stocks):
        self.subs, self.found = {}, {}
        sd = sic_dir / "submissions"
        for f in sorted(sd.glob("CIK*.json")) if sd.exists() else []:
            try:
                x = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            self.subs[str(int(x["cik"]))] = x
        self.idx, self.info = collections.defaultdict(set), {}
        tp = sic_dir / "company_tickers.json"
        if tp.exists():
            d = json.loads(tp.read_text(encoding="utf-8"))
            for r in (d.values() if isinstance(d, dict) else d):
                c = str(int(r["cik_str"]))
                self.info.setdefault(c, dict(title=r.get("title") or "", tickers=[]))["tickers"].append(str(r.get("ticker") or "").upper())
                k = norm_key(r.get("title"))
                if k:
                    self.idx[k].add(c)
        self.former = collections.defaultdict(set)
        for c, s in self.subs.items():
            for f in s.get("formerNames") or []:
                k = norm_key(f.get("name"))
                if k:
                    self.former[k].add(c)
        srch = sic_dir / "search"
        for f in sorted(srch.glob("*.json")) if srch.exists() else []:
            try:
                for r in json.loads(f.read_text(encoding="utf-8")).get("results") or []:
                    self.found.setdefault(r["cik"], r)
            except ValueError:
                continue
        by = collections.defaultdict(dict)
        for c, r in self.found.items():
            if not r.get("sic"):
                continue
            for nm in [r["name"]] + list(r.get("formerly") or []):
                k = norm_key(nm)
                if k:
                    by[k][c] = r["sic"]
        self.search = {k: {min(v, key=int)} for k, v in by.items() if len(set(v.values())) == 1}
        groups = collections.defaultdict(lambda: collections.defaultdict(float))
        for st in stocks:
            for k, v in st.items():
                nm = " ".join((v.get("name") or "").split())
                if nm:
                    groups[k[:6]][nm] += v["value"]
                else:
                    groups[k[:6]]
        self.hit, self.amb = {}, set()
        for c6, names in groups.items():
            ciks = {}
            for nm in sorted(names, key=lambda n: -names[n]):
                k = norm_key(nm)
                if not k:
                    continue
                for ix in (self.idx, self.former, self.search):
                    s = ix.get(k)
                    if s and len(s) == 1:
                        ciks.setdefault(next(iter(s)), nm)
                        break
            if len(ciks) == 1:
                self.hit[c6] = next(iter(ciks))
            elif len(ciks) > 1:
                self.amb.add(c6)
        self.has_sic = bool(self.subs)
        self.memo = {}

    def cik(self, name, cusip):
        c6 = (cusip or "")[:6]
        if c6 in self.hit:
            return self.hit[c6]
        if c6 in self.amb:
            return None
        k = norm_key(name)
        for ix in (self.idx, self.former, self.search):
            s = ix.get(k)
            if s and len(s) == 1:
                return next(iter(s))
        return None

    def classify(self, name, cls="", cusip=None):
        """→ (產業, 來源, CIK)。"""
        key = (name, cls, (cusip or "")[:6])
        if key in self.memo:
            return self.memo[key]
        u = f"{name or ''} {cls or ''}".upper()
        out = None
        if _ETF.search(u):
            out = ("ETF／基金", "etf", None)
        else:
            c = self.cik(name, cusip) if (self.idx or self.search) else None
            if c is not None:
                tick = (self.subs.get(c) or {}).get("tickers") or (self.info.get(c) or {}).get("tickers") or []
                ov = next((SIC.OVERRIDES[t] for t in tick if t in SIC.OVERRIDES), None)
                if ov:
                    out = (ov[0], "override", c)
                else:
                    sub = self.subs.get(c) or self.found.get(c)
                    s = sic_to_sector(sub.get("sic")) if sub else None
                    if s:
                        out = (s, "sic", c)
            if out is None:
                s = next((lab for lab, rx in _KW if rx.search(u)), "未分類")
                out = (s, "keyword" if s != "未分類" else "none", None)
        self.memo[key] = out
        return out

    def sector(self, v, k):
        return self.classify(v["name"], v.get("cls", ""), v.get("cusip") or k)[0]


# ───────────────────────── 重算整套 ─────────────────────────
def compute(raw, log=print):
    """→ dict(years={(key, 年): Y}, skip={(key, 年): 原因}, stock, picks, quarters)。"""
    years, skip, stock, picks = {}, {}, {}, {}
    KNOWN.clear()
    KNOWN.update(known_from_xml(raw))
    for inst in I.INSTITUTIONS:
        pk = yearly_picks(inst, raw)
        picks[inst["key"]] = pk
        for y, r in sorted(pk.items()):
            p = path_of(raw, r["cik"], r["acc"])
            if not p.exists():
                skip[(inst["key"], y)] = "快取沒有這份申報"
                continue
            t = read_text(p)
            pr = parse(t, r["filed"])
            if not pr["ok"]:
                skip[(inst["key"], y)] = pr["why"]
                continue
            used = merge_new_holdings(pr, inst, raw, r["report"]) if pr["confidential"] else []
            pos = positions(pr["rows"])
            st = stock_of(pos)
            eq = sum(v["value"] for v in st.values())
            top = sorted(st.items(), key=lambda kv: -kv[1]["value"])[:I.TOPN]
            years[(inst["key"], y)] = dict(r=r, parsed=pr, pos=pos, st=st, eq=eq, total=pr["sum"], declared=pr["declared"], amend=used,
                                           options=sum(v["value"] for (c, k), v in pos.items() if k in ("PUT", "CALL")), top=top, n_pos=len(st))
            stock[(inst["key"], y)] = alias(dict(st))
    log(f"[audit 13f] 獨立解析：{len(years)} 個機構年可用，{len(skip)} 個讀不出來或對不上封面")
    quarters = {}
    for inst in I.INSTITUTIONS:
        two = latest_two(inst, raw)
        got = []
        for r in two:
            pr = parse(read_text(path_of(raw, r["cik"], r["acc"])), r["filed"])
            got.append((r, pr))
        if got and all(g[1]["ok"] for g in got):
            quarters[inst["key"]] = got
        elif got:
            quarters[inst["key"]] = None
    return dict(years=years, skip=skip, stock=stock, picks=picks, quarters=quarters)


# ───────────────────────── 逐項比對 ─────────────────────────
def _src(r):
    return f"13F-HR {r['acc']}"


def _sec_weights(st, S):
    eq = sum(v["value"] for v in st.values())
    agg = collections.defaultdict(float)
    for k, v in st.items():
        agg[S.sector(v, k)] += v["value"]
    return {s: (agg[s], agg[s] / eq if eq else None) for s in SECTORS if s in agg}, eq


def _decomp(prev, cur, dd, skip, S):
    S0, S1, A = collections.Counter(), collections.Counter(), collections.Counter()
    for k, v in prev.items():
        S0[S.sector(v, k)] += v["value"]
    for k, v in cur.items():
        S1[S.sector(v, k)] += v["value"]
    for d in dd:
        if d["key"] in skip or d["kind"] == "unsure":
            continue
        v = cur.get(d["key"]) or prev.get(d["key"])
        A[S.sector(v, d["key"])] += d["delta"]
    V0, V1, At = sum(S0.values()), sum(S1.values()), sum(A.values())
    Vp = V1 - At
    out = {}
    for s in SECTORS:
        if not (S0.get(s) or S1.get(s) or A.get(s)):
            continue
        w0 = S0[s] / V0 if V0 else 0.0
        w1 = S1[s] / V1 if V1 else 0.0
        wp = (S1[s] - A[s]) / Vp if Vp > 0 else w0
        out[s] = dict(w0=w0, w1=w1, dw=w1 - w0, price=wp - w0, active=w1 - wp, flow=A[s], flow_pct=A[s] / V0 if V0 else None)
    return dict(sectors=out, v0=V0, v1=V1, flow=At, flow_pct=At / V0 if V0 else None, passive_ret=(Vp / V0 - 1) if V0 else None)


def _top(dd, kind, key, n):
    return sorted((d for d in dd if d["kind"] == kind), key=lambda d: (key(d), d["key"]))[:n]


def audit(book, raw, site, prof, log=print, holdings=None):
    """site＝data/inst13f/site.json、prof＝profiles.json（可為 None）。回傳 dict(R, S)（給設定類與選做的人工核對表用）。"""
    R = compute(raw, log=log)
    Y = R["years"]
    labels = {i["key"]: i["label"] for i in I.INSTITUTIONS}
    S = Sectors(pathlib.Path(raw).parent / "sic", R["stock"].values())
    site_inst = {i["key"]: i for i in site["institutions"]}
    prof_inst = {i["key"]: i for i in (prof or {}).get("institutions") or []}
    C = book.check

    # ── 每家每年：選申報、總值、檔數、前 10 大、選擇權、產業 ──
    for inst in I.INSTITUTIONS:
        k = inst["key"]
        SI = site_inst.get(k)
        if SI is None:
            book.failed(CAT, "機構在網站資料裡", None, inst["label"], subject=inst["label"], inst=k, note="site.json 沒有這家機構")
            continue
        picks = R["picks"][k]
        cov = {c["year"]: c for c in SI["coverage"]}
        for y in sorted(set(cov) | set(picks)):
            r = picks.get(y)
            c = cov.get(y)
            if r is None or c is None:
                book.failed(CAT, "這一年有沒有申報", c and c.get("acc"), r and r["acc"], subject=inst["label"], period=y, inst=k,
                            note="網站 coverage 與獨立選出的年度申報不一致")
                continue
            C(CAT, "選出的年度申報（受理號）", c.get("acc"), r["acc"], subject=inst["label"], period=y, inst=k, source=_src(r),
              note="規則：13F-HR（不含 /A）、同期間取最早申報、每年取申報期間最晚的一份")
            mine_ok = (k, y) in Y
            site_ok = c["status"] == "有"
            if not site_ok:
                if mine_ok:
                    book.failed(CAT, "這一年可不可用", f"{c['status']}：{c['why']}", "獨立解析器對得上封面總值", subject=inst["label"], period=y, inst=k,
                                source=_src(r), note="網站略過了一個獨立解析器讀得出來、而且和封面總值對得上的年份")
                else:
                    book.passed(CAT, "這一年可不可用", f"{c['status']}：{c['why']}", f"也讀不出來：{R['skip'].get((k, y))}", subject=inst["label"], period=y,
                                inst=k, source=_src(r), note="兩邊都略過（網站照實標在 coverage）")
        sy = {s["year"]: s for s in SI["years"]}
        py = {s["year"]: s for s in (prof_inst.get(k) or {}).get("years") or []}
        for y, s in sorted(sy.items()):
            sub, src = inst["label"], _src(s)
            if (k, y) not in Y:
                for item in ("申報總市值", "持股檔數", "前 10 大", "產業比重"):
                    book.unverifiable(CAT, item, {"申報總市值": s.get("total"), "持股檔數": s.get("n_pos")}.get(item),
                                      R["skip"].get((k, y), "獨立解析器沒有這一年"), subject=sub, period=y, inst=k, source=src)
                continue
            m = Y[(k, y)]
            C(CAT, "申報總市值（我們加總，含選擇權列）", s["total"], m["total"], "money", subject=sub, period=y, inst=k, source=src)
            C(CAT, "封面申報總值 tableValueTotal", s["declared_total"], m["declared"], "money", subject=sub, period=y, inst=k, source=src)
            if m["declared"]:
                gap = m["total"] / m["declared"] - 1
                disclosed = "和封面總值差" in (next((c["why"] for c in SI["coverage"] if c["year"] == y), "") or "")
                C(CAT, "我們加總 vs 封面（±0.5%）", 0.0, gap, "cover", subject=sub, period=y, inst=k, source=src, disclosed=disclosed,
                  note=f"差 {100 * gap:+.3f}%" + ("；網站 coverage 已註明" if disclosed else ""))
                C(CAT, "封面差異比例（網站 check 欄）", s.get("check"), round(gap, 6), "num", nd=6, subject=sub, period=y, inst=k, source=src)
            C(CAT, "持股檔數（合併同 CUSIP 後）", s["n_pos"], m["n_pos"], subject=sub, period=y, inst=k, source=src)
            C(CAT, "資訊表列數", s["n_rows"], len(m["parsed"]["rows"]), subject=sub, period=y, inst=k, source=src)
            C(CAT, "股票部位市值（不含選擇權）", s["equity"], m["eq"], "money", subject=sub, period=y, inst=k, source=src)
            C(CAT, "選擇權名目（PUT＋CALL 列市值）", s["options"], m["options"], "money", subject=sub, period=y, inst=k, source=src)
            for i, t in enumerate(s["top10"]):
                mt = m["top"][i] if i < len(m["top"]) else None
                C(CAT, f"前 10 大第 {i + 1} 名名稱", t["name"], mt and mt[1]["name"], subject=sub, period=y, inst=k, source=src)
                C(CAT, f"前 10 大第 {i + 1} 名市值", t["value"], mt and mt[1]["value"], "money", subject=sub, period=y, inst=k, source=src)
                C(CAT, f"前 10 大第 {i + 1} 名權重", t["weight"], mt and mt[1]["value"] / m["eq"], "frac", subject=sub, period=y, inst=k, source=src)
            C(CAT, "前 10 大合計權重", s["top10_weight"], sum(v["value"] for _, v in m["top"]) / m["eq"] if m["eq"] else None, "frac",
              subject=sub, period=y, inst=k, source=src)
            sw, eq = _sec_weights(R["stock"][(k, y)], S)
            got = {x["sector"]: x for x in s["sectors"] or []}
            for sec in SECTORS:
                if sec not in got and sec not in sw:
                    continue
                C(CAT, f"產業金額：{sec}", (got.get(sec) or {}).get("value"), (sw.get(sec) or (None,))[0], "money", subject=sub, period=y, inst=k, source=src,
                  note="分類依 SIC 對照表（獨立實作的名稱比對＋覆寫表＋關鍵字）")
                C(CAT, f"產業比重：{sec}", (got.get(sec) or {}).get("weight"), (sw.get(sec) or (None, None))[1], "frac", subject=sub, period=y, inst=k, source=src)
            C(CAT, "產業比重合計＝100%", sum(x["weight"] for x in got.values() if x["weight"] is not None), 1.0, "frac", subject=sub, period=y, inst=k, source=src)
            p = py.get(y)
            if p is not None:
                C(CAT, "機構檔案：持股檔數", p["n_pos"], m["n_pos"], subject=sub, period=y, inst=k, source=src)
                C(CAT, "機構檔案：選擇權占申報總值", p["opt"], m["options"] / m["total"] if m["total"] else None, "frac", subject=sub, period=y, inst=k, source=src)
                C(CAT, "機構檔案：ETF 以外的檔數", p["n_single"], sum(1 for kk, v in R["stock"][(k, y)].items() if S.sector(v, kk) != "ETF／基金"),
                  subject=sub, period=y, inst=k, source=src)
                for sec in SECTORS:
                    if sec in p["sectors"] or sec in sw:
                        C(CAT, f"機構檔案：產業比重 {sec}", p["sectors"].get(sec), (sw.get(sec) or (None, None))[1], "frac", nd=4, subject=sub, period=y, inst=k, source=src)
    log(f"[audit 13f] 年度數字比完：{len(book.rows)} 筆")

    # ── 逐年變化、共同加減碼、主動 vs 漲跌 ──
    all_years = sorted({y for (_, y) in R["stock"]})
    mydiff, myprof = {}, {}
    for y in all_years:
        keys = [k for k in labels if (k, y - 1) in R["stock"] and (k, y) in R["stock"]]
        if not keys:
            continue
        prev_by = {k: R["stock"][(k, y - 1)] for k in keys}
        cur_by = {k: R["stock"][(k, y)] for k in keys}
        periods = {k: (Y[(k, y - 1)]["r"]["report"], Y[(k, y)]["r"]["report"]) for k in keys}
        plan = split_plan(prev_by, cur_by, periods, I.SPLIT_BAND_YEAR)
        dd = {k: diffs_of(prev_by[k], cur_by[k], plan.get(k, {})) for k in keys}
        for k in keys:
            mydiff[(k, y)] = dd[k]
        # 共同加減碼
        adds, cuts, names = collections.defaultdict(list), collections.defaultdict(list), {}
        for k in keys:
            for d in dd[k]:
                c = d["key"]
                if ":" in c:
                    continue
                names.setdefault(c, (d["name"], d["cusip"]))
                if d["kind"] in ("new", "add") and d["delta"] >= I.ADD_USD_MIN:
                    adds[c].append((labels[k], d["delta"]))
                elif d["kind"] in ("exit", "cut") and -d["delta"] >= I.ADD_USD_MIN:
                    cuts[c].append((labels[k], d["delta"]))

        def pack(mm):
            rows = [dict(cusip=names[c][1], n=len(v), usd=sum(x[1] for x in v)) for c, v in mm.items() if len(v) >= I.COMMON_MIN]
            return sorted(rows, key=lambda r: (-r["n"], -abs(r["usd"]), r["cusip"]))
        A_, C_ = pack(adds), pack(cuts)
        cm = next((c for c in site["common"] if c["year"] == y), None)
        if cm is None:
            book.failed(CAT, "共同加減碼這一年", None, y, subject="跨機構", period=y, note="site.json common 沒有這一年")
        else:
            sub = "跨機構共同加減碼"
            C(CAT, "可比較的機構數", cm["n_inst"], len(keys), subject=sub, period=y)
            C(CAT, f"≥{I.COMMON_MIN} 家同時加碼的檔數", cm["n_adds"], len(A_), subject=sub, period=y)
            C(CAT, f"≥{I.COMMON_MIN} 家同時減碼的檔數", cm["n_cuts"], len(C_), subject=sub, period=y)
            C(CAT, "分割不確定的逐檔筆數", cm["n_unsure"], sum(sum(x["kind"] == "unsure" for x in d) for d in dd.values()), subject=sub, period=y)
            C(CAT, "套用分割倍數的逐檔筆數", cm["n_split"], sum(sum(x["split"] != 1.0 for x in d) for d in dd.values()), subject=sub, period=y)
            for lab, pg, mine in (("共同加碼", cm["adds"], A_), ("共同減碼", cm["cuts"], C_)):
                for i, t in enumerate(pg):
                    mt = mine[i] if i < len(mine) else {}
                    C(CAT, f"{lab}第 {i + 1} 名 CUSIP", t["cusip"], mt.get("cusip"), subject=sub, period=y, note=t["name"])
                    C(CAT, f"{lab}第 {i + 1} 名家數", t["n"], mt.get("n"), subject=sub, period=y, note=t["name"])
                    C(CAT, f"{lab}第 {i + 1} 名合計金額", t["usd"], mt.get("usd"), "money", subject=sub, period=y, note=t["name"])
        for k in keys:
            sub = labels[k]
            s = next((x for x in site_inst[k]["years"] if x["year"] == y), None)
            ch = (s or {}).get("changes")
            d = dd[k]
            src = _src(Y[(k, y)]["r"]) + f" vs {Y[(k, y - 1)]['r']['acc']}"
            if not ch:
                book.failed(CAT, "和前一年比的變化", None, "有", subject=sub, period=y, inst=k, source=src, note="網站沒有這一年的變化")
                continue
            for nm, kind in (("新進檔數", "new"), ("出清檔數", "exit"), ("加碼檔數", "add"), ("減碼檔數", "cut"), ("分割不確定檔數", "unsure")):
                C(CAT, nm, ch["n_" + kind], sum(x["kind"] == kind for x in d), subject=sub, period=y, inst=k, source=src)
            C(CAT, "套用分割倍數檔數", ch["splits"], sum(x["split"] != 1.0 for x in d), subject=sub, period=y, inst=k, source=src)
            for kind, key in (("new", lambda x: -x["value"]), ("exit", lambda x: -x["prev_value"]), ("add", lambda x: -x["delta"]), ("cut", lambda x: x["delta"])):
                mt = _top(d, kind, key, I.CHG_N)
                for i, t in enumerate(ch[kind]):
                    o = mt[i] if i < len(mt) else {}
                    C(CAT, f"{kind} 前 {I.CHG_N} 第 {i + 1} 名", t["cusip"], o.get("cusip"), subject=sub, period=y, inst=k, source=src, note=t["name"])
                    C(CAT, f"{kind} 前 {I.CHG_N} 第 {i + 1} 名金額", t["delta"], o.get("delta"), "money", subject=sub, period=y, inst=k, source=src, note=t["name"])
            # 機構檔案：換手、主動 vs 漲跌
            p = next((x for x in (prof_inst.get(k) or {}).get("years") or [] if x["year"] == y), None)
            if p is None or "turn_n" not in p:
                continue
            prev, cur = R["stock"][(k, y - 1)], R["stock"][(k, y)]
            pairs = recode(prev, cur)
            skip = {o for o, _ in pairs} | {n for _, n in pairs}
            dk = [x for x in d if x["key"] not in skip]
            nn, ne = sum(x["kind"] == "new" for x in dk), sum(x["kind"] == "exit" for x in dk)
            eq0, eq1 = sum(v["value"] for v in prev.values()), sum(v["value"] for v in cur.values())
            C(CAT, "機構檔案：新進檔數（換代碼不算）", p["n_new"], nn, subject=sub, period=y, inst=k, source=src)
            C(CAT, "機構檔案：出清檔數（換代碼不算）", p["n_exit"], ne, subject=sub, period=y, inst=k, source=src)
            C(CAT, "機構檔案：檔數換手", p["turn_n"], (nn + ne) / len(prev) if prev else None, "frac", subject=sub, period=y, inst=k, source=src)
            C(CAT, "機構檔案：市值換手", p["turn_v"], 0.5 * sum(abs(x["delta"]) for x in dk) / ((eq0 + eq1) / 2) if eq0 + eq1 > 0 else None, "frac",
              subject=sub, period=y, inst=k, source=src)
            C(CAT, "機構檔案：疑似換代碼組數", len(p.get("recode") or []), len(pairs), subject=sub, period=y, inst=k, source=src)
            D = _decomp(prev, cur, d, skip, S)
            myprof[(k, y)] = D
            pd_ = p.get("decomp") or {}
            for sec in SECTORS:
                a, b = (pd_.get("sectors") or {}).get(sec), D["sectors"].get(sec)
                if a is None and b is None:
                    continue
                for f in ("w0", "w1", "dw", "price", "active"):
                    C(CAT, f"主動 vs 漲跌：{sec} {f}", (a or {}).get(f), (b or {}).get(f), "frac", nd=5, subject=sub, period=y, inst=k, source=src)
                C(CAT, f"主動 vs 漲跌：{sec} 淨買賣金額", (a or {}).get("flow"), (b or {}).get("flow"), "money", subject=sub, period=y, inst=k, source=src)
                if a is not None:
                    C(CAT, f"主動＋漲跌＝比重變化（頁面自洽）：{sec}", a["dw"], a["active"] + a["price"], "frac", nd=5, subject=sub, period=y, inst=k, source="頁面數字")
            for f, tol in (("v0", "money"), ("v1", "money"), ("flow", "money"), ("flow_pct", "frac"), ("passive_ret", "frac")):
                C(CAT, f"主動 vs 漲跌：合計 {f}", pd_.get(f), D[f], tol, subject=sub, period=y, inst=k, source=src)
    log(f"[audit 13f] 逐年變化比完：{len(book.rows)} 筆")

    # ── 最新兩季（機構檔案才有） ──
    by_pair = collections.defaultdict(list)
    Q, QD = {}, {}
    for inst in (I.INSTITUTIONS if prof else []):
        k = inst["key"]
        got = R["quarters"].get(k)
        pq = (prof_inst.get(k) or {}).get("quarter")
        if pq is None and got is None:
            continue
        if got is None:
            book.unverifiable(CAT, "最新一季", pq.get("acc"), "獨立解析器讀不出最新兩季其中一份", subject=inst["label"], inst=k)
            continue
        Q[k] = got
        if len(got) == 2:
            by_pair[(got[0][0]["report"], got[1][0]["report"])].append(k)
    qplan = {}
    for pair, keys in by_pair.items():
        pb = {k: alias(stock_of(positions(Q[k][0][1]["rows"]))) for k in keys}
        cb = {k: alias(stock_of(positions(Q[k][1][1]["rows"]))) for k in keys}
        qplan[pair] = (pb, cb, split_plan(pb, cb, {k: pair for k in keys}, I.SPLIT_BAND_QUARTER))
    for k, got in Q.items():
        sub = labels[k]
        pq = (prof_inst.get(k) or {}).get("quarter")
        r, pr = got[-1]
        src = _src(r)
        if pq is None:
            book.failed(CAT, "最新一季", None, r["acc"], subject=sub, inst=k, source=src, note="機構檔案沒有最新一季")
            continue
        pos = positions(pr["rows"])
        st = alias(stock_of(pos))
        eq = sum(v["value"] for v in st.values())
        C(CAT, "最新一季：受理號", pq["acc"], r["acc"], subject=sub, period=r["report"], inst=k, source=src)
        C(CAT, "最新一季：申報總市值", pq["total"], pr["sum"], "money", subject=sub, period=r["report"], inst=k, source=src)
        C(CAT, "最新一季：股票部位", pq["equity"], eq, "money", subject=sub, period=r["report"], inst=k, source=src)
        C(CAT, "最新一季：持股檔數", pq["n_pos"], len(st), subject=sub, period=r["report"], inst=k, source=src)
        top = sorted(st.items(), key=lambda kv: (-kv[1]["value"], kv[0]))[:PRF.Q_TOP]
        for i, t in enumerate(pq["top"]):
            o = top[i] if i < len(top) else (None, {})
            C(CAT, f"最新一季前 {PRF.Q_TOP} 第 {i + 1} 名", t["name"], o[1].get("name"), subject=sub, period=r["report"], inst=k, source=src)
            C(CAT, f"最新一季前 {PRF.Q_TOP} 第 {i + 1} 名市值", t["value"], o[1].get("value"), "money", subject=sub, period=r["report"], inst=k, source=src)
            C(CAT, f"最新一季前 {PRF.Q_TOP} 第 {i + 1} 名權重", t["weight"], (o[1].get("value") or 0) / eq if eq and o[0] else None, "frac",
              subject=sub, period=r["report"], inst=k, source=src)
        for kind in ("PUT", "CALL"):
            ops = sorted(((kk, v) for kk, v in pos.items() if kk[1] == kind and v["value"] > 0), key=lambda kv: (-kv[1]["value"], kv[0]))
            C(CAT, f"最新一季 {kind} 名目合計", pq["opt_total"][kind], sum(v["value"] for _, v in ops), "money", subject=sub, period=r["report"], inst=k, source=src)
            C(CAT, f"最新一季 {kind} 檔數", pq["opt_n"][kind], len(ops), subject=sub, period=r["report"], inst=k, source=src)
            for i, t in enumerate(pq["opts"][kind]):
                o = ops[i][1] if i < len(ops) else {}
                C(CAT, f"最新一季 {kind} 第 {i + 1} 名名目", t["value"], o.get("value"), "money", subject=sub, period=r["report"], inst=k, source=src, note=t["name"])
        if len(got) == 2 and "add" in pq:
            pair = (got[0][0]["report"], got[1][0]["report"])
            pb, cb, plan = qplan[pair]
            prev = pb[k]
            C(CAT, "最新一季：上一季受理號", pq["prev_acc"], got[0][0]["acc"], subject=sub, period=r["report"], inst=k, source=src)
            C(CAT, "同一對季別的機構數（分割判斷用）", pq["n_groups"], len(by_pair[pair]), subject=sub, period=r["report"], inst=k, source=src)
            dd = diffs_of(prev, cb[k], plan.get(k, {}))
            pairs = recode(prev, cb[k])
            QD[k] = dict(report=r["report"], prev_report=got[0][0]["report"], dd=dd, pairs=pairs)
            skip = {o for o, _ in pairs} | {n for _, n in pairs}
            dk = [x for x in dd if x["key"] not in skip]
            for kind in ("add", "cut", "new", "exit", "hold", "unsure"):
                C(CAT, f"最新一季 vs 上一季：{kind} 檔數", pq["counts"][kind], sum(x["kind"] == kind for x in dk), subject=sub, period=r["report"], inst=k, source=src)
            for kind, key in (("add", lambda x: -x["delta"]), ("cut", lambda x: x["delta"]), ("new", lambda x: -x["value"]), ("exit", lambda x: -x["prev_value"])):
                mt = _top(dk, kind, key, PRF.Q_CHG)
                for i, t in enumerate(pq[kind]):
                    o = mt[i] if i < len(mt) else {}
                    C(CAT, f"季變化 {kind} 前 {PRF.Q_CHG} 第 {i + 1} 名", t["cusip"], o.get("cusip"), subject=sub, period=r["report"], inst=k, source=src, note=t["name"])
                    C(CAT, f"季變化 {kind} 前 {PRF.Q_CHG} 第 {i + 1} 名金額", t["delta"], o.get("delta"), "money", subject=sub, period=r["report"], inst=k, source=src, note=t["name"])
        # 分類本身：最新一季前 30 大，產業是否等於 SIC 對照（或覆寫表）的結果；名稱對照列給人看
        top30 = sorted(st.items(), key=lambda kv: (-kv[1]["value"], kv[0]))[:30]
        pg = {t["cusip"]: t.get("sector") for t in pq["top"]}
        HY = ((holdings or {}).get(k) or {}).get("years") or []
        if HY and HY[-1]["report"] == r["report"]:       # 持股瀏覽器（每列都有產業）：前 30 大都有頁面值
            for row in HY[-1]["rows"]:
                pg.setdefault(row[7], row[3])
        for i, (kk, v) in enumerate(top30):
            sec, how, cik = S.classify(v["name"], v.get("cls", ""), v.get("cusip") or kk)
            sub2 = (S.subs.get(cik) or S.found.get(cik) or {}) if cik else {}
            sicsec = sic_to_sector(sub2.get("sic")) if sub2 else None
            tick = (S.subs.get(cik) or {}).get("tickers") or (S.info.get(cik) or {}).get("tickers") or [] if cik else []
            ov = next((t for t in tick if t in SIC.OVERRIDES), None)
            expect = SIC.OVERRIDES[ov][0] if ov else sicsec
            note = (f"13F 名稱「{v['name']}」；CIK {cik}；SEC 公司名「{sub2.get('name') or (S.info.get(cik) or {}).get('title')}」；SIC {sub2.get('sic')}"
                    + (f"；覆寫表 {ov}" if ov else "") if cik else f"13F 名稱「{v['name']}」；對不到 SEC 公司（來源：{how}）")
            if v["cusip"] in pg:
                if how == "etf":
                    C(CAT, f"分類抽查：最新一季第 {i + 1} 名的產業（ETF 關鍵字）", pg[v["cusip"]], "ETF／基金", subject=sub, period=r["report"], inst=k, source=src, note=note)
                elif expect is None:
                    book.unverifiable(CAT, f"分類抽查：最新一季第 {i + 1} 名的產業", pg[v["cusip"]], "對不到 SEC 公司或 SIC 不在對照表，沒有獨立的產業可比（" + note + "）",
                                      subject=sub, period=r["report"], inst=k, source=src)
                else:
                    C(CAT, f"分類抽查：最新一季第 {i + 1} 名的產業＝SIC 對照", pg[v["cusip"]], expect, subject=sub, period=r["report"], inst=k, source=src, note=note)
            else:
                book.unverifiable(CAT, f"分類抽查：最新一季第 {i + 1} 名的產業", None, "頁面（最新一季前 20 大與持股瀏覽器）沒有這一檔的逐檔產業；"
                                  f"獨立分類＝{sec}（{how}）；" + note, subject=sub, period=r["report"], inst=k, source=src, calc=sec)
    log(f"[audit 13f] 最新一季比完：{len(book.rows)} 筆")

    # ── 科技股大跌卡、20 年總表 ──
    if prof and prof.get("crash"):
        for Cr in prof["crash"]:
            spec = next(c for c in PRF.CRASHES if c["id"] == Cr["id"])
            ok_rows = []
            for row in Cr["rows"]:
                k = row["key"]
                sub = f"{Cr['label']}｜{row['label']}"
                ys = {yy for (kk, yy) in Y if kk == k and Y[(kk, yy)]["r"]["report"].endswith("-12-31")}
                have = [yy for yy in spec["years"] if yy in ys]
                if len(have) < 2:
                    book.failed(CAT, "大跌卡：這家有沒有兩個年底", row["y0"], None, subject=sub, inst=k)
                    continue
                y0, y1 = have[0], have[-1]
                C(CAT, "大跌卡：起訖年", f"{row['y0']}→{row['y1']}", f"{y0}→{y1}", subject=sub, inst=k)
                steps = [yy for yy in have[1:] if (k, yy) in myprof and yy - 1 in have]
                full = len(steps) == len(have) - 1 and have == list(range(y0, y1 + 1))
                C(CAT, "大跌卡：每年都能拆", row["full"], full, subject=sub, inst=k)
                w = lambda yy, sec: round(_sec_weights(R["stock"][(k, yy)], S)[0].get(sec, (0, 0))[1] or 0.0, 4)   # noqa: E731
                C(CAT, "大跌卡：起點持股檔數", row["n_pos0"], Y[(k, y0)]["n_pos"], subject=sub, inst=k)
                C(CAT, "大跌卡：終點持股檔數", row["n_pos1"], Y[(k, y1)]["n_pos"], subject=sub, inst=k)
                C(CAT, "大跌卡：起點科技＋通訊比重", row["tech0"], sum(w(y0, s) for s in TECH), "frac", nd=4, subject=sub, inst=k)
                C(CAT, "大跌卡：終點科技＋通訊比重", row["tech1"], sum(w(y1, s) for s in TECH), "frac", nd=4, subject=sub, inst=k)
                for f, sec in (("etf", "ETF／基金"), ("unc", "未分類")):
                    C(CAT, f"大跌卡：起點{sec}比重", row[f + "0"], w(y0, sec), "frac", nd=4, subject=sub, inst=k)
                    C(CAT, f"大跌卡：終點{sec}比重", row[f + "1"], w(y1, sec), "frac", nd=4, subject=sub, inst=k)
                C(CAT, "大跌卡：起點股票部位", row["eq0"], Y[(k, y0)]["eq"], "money", subject=sub, inst=k)
                C(CAT, "大跌卡：終點股票部位", row["eq1"], Y[(k, y1)]["eq"], "money", subject=sub, inst=k)
                C(CAT, "大跌卡：股票部位變化", row["eq_chg"], Y[(k, y1)]["eq"] / Y[(k, y0)]["eq"] - 1 if Y[(k, y0)]["eq"] else None, "frac", subject=sub, inst=k)
                if full:
                    act = collections.Counter()
                    price_t = 0.0
                    for yy in steps:
                        for sec, v in myprof[(k, yy)]["sectors"].items():
                            act[sec] += round(v["active"], 5)
                        price_t += sum(round(myprof[(k, yy)]["sectors"].get(s, {}).get("price", 0.0), 5) for s in TECH)
                    ta = sum(act.get(s, 0.0) for s in TECH)
                    C(CAT, "大跌卡：科技＋通訊的主動買賣", row["tech_active"], ta, "frac", nd=5, subject=sub, inst=k)
                    C(CAT, "大跌卡：科技＋通訊的股價漲跌", row["tech_price"], price_t, "frac", nd=5, subject=sub, inst=k)
                    buys = [(s, v) for s, v in sorted(act.items(), key=lambda kv: (-kv[1], SECTORS.index(kv[0]))) if v > 0 and s != "未分類"][:PRF.CRASH_TOP]
                    C(CAT, "大跌卡：主動買進最多的產業", "、".join(b["sector"] for b in row["buys"]), "、".join(s for s, _ in buys), subject=sub, inst=k)
                    for b, mb in zip(row["buys"], buys):
                        C(CAT, f"大跌卡：主動買進 {b['sector']}", b["active"], mb[1], "frac", nd=5, subject=sub, inst=k)
                    small = min(Y[(k, y0)]["n_pos"], Y[(k, y1)]["n_pos"]) < PRF.CRASH_MIN_POS
                    if not small:
                        ok_rows.append((ta, [s for s, _ in buys]))
            sub = Cr["label"]
            C(CAT, "大跌卡：可以拆的機構數", Cr["n_ok"], len(ok_rows), subject=sub)
            C(CAT, "大跌卡：主動減少科技比重的家數", Cr["n_cut"], sum(1 for ta, _ in ok_rows if ta < 0), subject=sub)
            cnt = collections.Counter(s for _, b in ok_rows for s in b)
            for bc in Cr["buy_counts"]:
                C(CAT, f"大跌卡：{bc['sector']} 進前 3 名的家數", bc["n"], cnt.get(bc["sector"], 0), subject=sub)
    for row in (site.get("summary") or {}).get("rows") or []:
        k = row["key"]
        used = set()
        q4 = sorted(yy for (kk, yy) in Y if kk == k and Y[(kk, yy)]["r"]["report"].endswith("-12-31"))
        for cell in row["cells"]:
            c = sorted((abs(yy - cell["target"]), yy) for yy in q4 if abs(yy - cell["target"]) <= I.SUM_NEAR and yy not in used)
            yy = c[0][1] if c else None
            if yy is not None:
                used.add(yy)
            C(CAT, f"20 年總表 {cell['target']} 欄的年份", cell.get("year"), yy, subject=row["label"], period=cell["target"], inst=k)
            if yy is not None and cell.get("year") == yy:
                C(CAT, f"20 年總表 {cell['target']} 欄總市值", cell["total"], Y[(k, yy)]["total"], "money", subject=row["label"], period=yy, inst=k)
                C(CAT, f"20 年總表 {cell['target']} 欄檔數", cell["n_pos"], Y[(k, yy)]["n_pos"], subject=row["label"], period=yy, inst=k)
    log(f"[audit 13f] 完成：{sum(1 for r in book.rows if r['cat'] == CAT)} 筆")
    return dict(R=R, S=S, diffs=mydiff, QD=QD, Q=Q)
