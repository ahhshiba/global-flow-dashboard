"""數字稽核 C：機構具名空單（data/shorts/site.json）由獨立程式從各國主管機關原始檔重算（2026-11-26，規格 K）。

不呼叫 gfd/shorts.py 的讀檔、解析與整理函式；只 import 它的設定（機構名稱對照表 INSTITUTIONS、門檻、過期天數、日本視窗天數、
來源表 SOURCES、起算月）。xlsx（英國 FCA）用 zipfile＋XML 自己讀；xls（日本 JPX，BIFF8 舊格式）自己寫複合文件（CFB）與 BIFF 記錄的讀取器；
德國、荷蘭是 CSV。分段（≥ 0.5% 起、第一筆 < 0.5% 止）、過期、每月揭露中檔數的規則照 shorts.py 檔頭與 rules 的文字另寫。
"""
import collections
import csv
import datetime as dt
import io
import random
import re
import struct
import xml.etree.ElementTree as ET
import zipfile

from . import shorts as SH          # 只用常數

CAT = "shorts"
EPOCH = dt.date(1899, 12, 30)


def _xd(v):
    return (EPOCH + dt.timedelta(days=int(v))).isoformat()


def _ns(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


# ───────────────────────── xlsx ─────────────────────────
def read_xlsx(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    L = lambda t: t.split("}", 1)[1] if "}" in t else t   # noqa: E731
    sst = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")):
            sst.append("".join(t.text or "" for t in si.iter() if L(t.tag) == "t"))
    rels = {}
    for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")):
        rels[r.get("Id")] = r.get("Target")
    out = []
    for sh in (e for e in ET.fromstring(z.read("xl/workbook.xml")).iter() if L(e.tag) == "sheet"):
        rid = next(v for k, v in sh.attrib.items() if k.endswith("}id"))
        tgt = rels[rid].lstrip("/")
        path = tgt if tgt.startswith("xl/") else "xl/" + tgt
        rows = {}
        for c in (e for e in ET.fromstring(z.read(path)).iter() if L(e.tag) == "c"):
            ref = c.get("r")
            m = re.match(r"([A-Z]+)(\d+)", ref)
            col = 0
            for ch in m.group(1):
                col = col * 26 + ord(ch) - 64
            t = c.get("t")
            v = next((x.text for x in c if L(x.tag) == "v"), None)
            if t == "s":
                val = sst[int(v)] if v is not None else None
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter() if L(x.tag) == "t")
            elif t in ("str", "e"):
                val = v
            elif t == "b":
                val = v == "1"
            else:
                val = float(v) if v not in (None, "") else None
            rows.setdefault(int(m.group(2)), {})[col - 1] = val
        grid = []
        for rn in sorted(rows):
            r = rows[rn]
            grid.append([r.get(i) for i in range(max(r) + 1)] if r else [])
        out.append((sh.get("name"), grid))
    return out


# ───────────────────────── xls（CFB＋BIFF8） ─────────────────────────
def _cfb_stream(data, names=("Workbook", "Book")):
    ss = 1 << struct.unpack_from("<H", data, 0x1E)[0]
    mss = 1 << struct.unpack_from("<H", data, 0x20)[0]
    n_fat, dir0 = struct.unpack_from("<II", data, 0x2C)
    cutoff, mf0, _n_mf, dif0, n_dif = struct.unpack_from("<IIIII", data, 0x38)
    sec = lambda i: data[512 + i * ss: 512 + (i + 1) * ss]   # noqa: E731
    difat = list(struct.unpack_from("<109I", data, 0x4C))
    d = dif0
    for _ in range(n_dif):
        if d >= 0xFFFFFFFA:
            break
        vals = struct.unpack(f"<{ss // 4}I", sec(d))
        difat += list(vals[:-1])
        d = vals[-1]
    fat = []
    for s in difat[:n_fat]:
        fat += struct.unpack(f"<{ss // 4}I", sec(s))

    def chain(start):
        out, s, seen = [], start, set()
        while s < 0xFFFFFFFA and s not in seen:
            seen.add(s)
            out.append(s)
            s = fat[s]
        return out
    dirs = b"".join(sec(s) for s in chain(dir0))
    ents = []
    for k in range(len(dirs) // 128):
        e = dirs[k * 128:(k + 1) * 128]
        nl = struct.unpack_from("<H", e, 0x40)[0]
        name = e[:max(0, nl - 2)].decode("utf-16-le", "replace")
        typ = e[0x42]
        start, size = struct.unpack_from("<II", e, 0x74)
        ents.append((name, typ, start, size))
    root = next(x for x in ents if x[1] == 5)
    for name, typ, start, size in ents:
        if typ == 2 and name in names:
            if size >= cutoff:
                return b"".join(sec(s) for s in chain(start))[:size]
            mini = b"".join(sec(s) for s in chain(root[2]))
            mfat = []
            for s in chain(mf0):
                mfat += struct.unpack(f"<{ss // 4}I", sec(s))
            out, s = [], start
            while s < 0xFFFFFFFA:
                out.append(mini[s * mss:(s + 1) * mss])
                s = mfat[s]
            return b"".join(out)[:size]
    raise ValueError("CFB 裡沒有 Workbook 串流")


class _Chunks:
    """SST 的資料被 CONTINUE 記錄切成好幾段；字元跨段時新的一段開頭多一個旗標位元組。"""

    def __init__(self, chunks):
        self.c, self.i, self.p = chunks, 0, 0

    def _need(self):
        while self.p >= len(self.c[self.i]):
            self.i += 1
            self.p = 0

    def take(self, n):
        out = b""
        while n > 0:
            self._need()
            b = self.c[self.i][self.p:self.p + n]
            out += b
            self.p += len(b)
            n -= len(b)
        return out

    def chars(self, n, high):
        out = []
        while n > 0:
            if self.p >= len(self.c[self.i]):
                self.i += 1
                self.p = 0
                high = self.c[self.i][0] & 1
                self.p = 1
            w = 2 if high else 1
            avail = (len(self.c[self.i]) - self.p) // w
            k = min(n, avail)
            b = self.c[self.i][self.p:self.p + k * w]
            out.append(b.decode("utf-16-le" if high else "latin-1"))
            self.p += k * w
            n -= k
        return "".join(out)


def _sst(chunks):
    r = _Chunks(chunks)
    _total, uniq = struct.unpack("<II", r.take(8))
    out = []
    for _ in range(uniq):
        cch, = struct.unpack("<H", r.take(2))
        fl = r.take(1)[0]
        runs = struct.unpack("<H", r.take(2))[0] if fl & 8 else 0
        ext = struct.unpack("<I", r.take(4))[0] if fl & 4 else 0
        out.append(r.chars(cch, fl & 1))
        if runs:
            r.take(4 * runs)
        if ext:
            r.take(ext)
    return out


def _rk(v):
    """RK 數值：第 1 位元＝整數（帶號 30 位元）、否則是 IEEE 雙精度的高 30 位元；第 0 位元＝再除以 100。"""
    if v & 2:
        x = float(struct.unpack("<i", struct.pack("<I", v))[0] >> 2)
    else:
        x = struct.unpack("<d", struct.pack("<Q", (v & 0xFFFFFFFC) << 32))[0]
    return x / 100 if v & 1 else x


def read_xls(data):
    """→ [(工作表名, [[值...]...])]。只讀儲存格的值（字串、數字、公式的數字結果）。"""
    wb = _cfb_stream(data)
    recs, p = [], 0
    while p + 4 <= len(wb):
        t, n = struct.unpack_from("<HH", wb, p)
        recs.append((t, p, wb[p + 4:p + 4 + n]))
        p += 4 + n
    sst, sheets = [], []
    for k, (t, off, b) in enumerate(recs):
        if t == 0x00FC:
            ch = [b]
            j = k + 1
            while j < len(recs) and recs[j][0] == 0x003C:
                ch.append(recs[j][2])
                j += 1
            sst = _sst(ch)
        elif t == 0x0085:
            pos = struct.unpack_from("<I", b, 0)[0]
            nl, fl = b[6], b[7]
            name = b[8:8 + nl * (2 if fl & 1 else 1)].decode("utf-16-le" if fl & 1 else "latin-1")
            sheets.append((name, pos))
    out = []
    by_off = {off: k for k, (_, off, _) in enumerate(recs)}
    bofs = [k for k, (t, _, b) in enumerate(recs) if t == 0x0809 and len(b) >= 4 and struct.unpack_from("<H", b, 2)[0] == 0x10]
    for j, (name, pos) in enumerate(sheets):
        k = by_off.get(pos)
        if k is None or k not in bofs:                 # 位移不對（有些產生器寫 0）：改用第 j 個工作表 BOF
            k = bofs[j] if j < len(bofs) else None
        if k is None:
            continue
        cells = {}
        for t, _, b in recs[k + 1:]:
            if t == 0x000A:
                break
            if t == 0x00FD:
                r, c, _x, i = struct.unpack_from("<HHHI", b, 0)
                cells[(r, c)] = sst[i] if i < len(sst) else None
            elif t == 0x0203:
                r, c, _x, v = struct.unpack_from("<HHHd", b, 0)
                cells[(r, c)] = v
            elif t == 0x027E:
                r, c, _x, v = struct.unpack_from("<HHHI", b, 0)
                cells[(r, c)] = _rk(v)
            elif t == 0x00BD:
                r, c0 = struct.unpack_from("<HH", b, 0)
                n = (len(b) - 6) // 6
                for j in range(n):
                    _x, v = struct.unpack_from("<HI", b, 4 + 6 * j)
                    cells[(r, c0 + j)] = _rk(v)
            elif t == 0x0204:
                r, c, _x, cch = struct.unpack_from("<HHHH", b, 0)
                fl = b[8]
                cells[(r, c)] = b[9:9 + cch * (2 if fl & 1 else 1)].decode("utf-16-le" if fl & 1 else "latin-1")
            elif t == 0x0006:
                r, c, _x = struct.unpack_from("<HHH", b, 0)
                if b[12:14] != b"\xff\xff":
                    cells[(r, c)] = struct.unpack_from("<d", b, 6)[0]
        nr = max((r for r, _ in cells), default=-1) + 1
        rows = collections.defaultdict(dict)
        for (r, c), v in cells.items():
            rows[r][c] = v
        grid = [[rows[r].get(c) for c in range(max(rows[r]) + 1)] if rows.get(r) else [] for r in range(nr)]
        out.append((name, grid))
    return out


# ───────────────────────── 四國原始檔 → 列 ─────────────────────────
def _pct(s):
    if isinstance(s, (int, float)):
        return float(s)
    s = str(s or "").strip().replace("%", "")
    if "," in s and "." not in s:
        s = s.replace(",", ".")
    return float(s)


def _dec(b):
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass
    return b.decode("latin-1")


def rows_uk(data):
    out = []
    for _, g in read_xlsx(data):
        if not g or [str(x or "").strip() for x in g[0][:5]] != ["Position Holder", "Name of Share Issuer", "ISIN", "Net Short Position (%)", "Position Date"]:
            raise ValueError("FCA 檔表頭不對")
        for r in g[1:]:
            if len(r) < 5 or not r[0] or r[3] is None or r[4] is None:
                continue
            out.append(dict(src="UK", holder=_ns(r[0]), issuer=_ns(r[1]), isin=_ns(r[2]), pct=_pct(r[3]),
                            date=_xd(r[4]) if isinstance(r[4], float) else str(r[4])[:10]))
    return out


def rows_de(data):
    rr = list(csv.reader(io.StringIO(_dec(data))))
    if not rr or rr[0][:5] != ["Positionsinhaber", "Emittent", "ISIN", "Position", "Datum"]:
        raise ValueError("德國檔表頭不對")
    return [dict(src="DE", holder=_ns(r[0]), issuer=_ns(r[1]), isin=_ns(r[2]), pct=_pct(r[3]), date=r[4][:10]) for r in rr[1:] if len(r) >= 5 and r[0]]


def rows_nl(datas):
    out, seen = [], set()
    for data in datas:
        rr = list(csv.reader(io.StringIO(_dec(data)), delimiter=";"))
        if not rr or rr[0][:5] != ["Positie houder", "Naam van de emittent", "ISIN", "Netto Shortpositie", "Positiedatum"]:
            raise ValueError("荷蘭檔表頭不對")
        for r in rr[1:]:
            if len(r) < 5 or not r[0] or not re.match(r"\d{4}-\d{2}-\d{2}", r[4]) or tuple(r[:5]) in seen:
                continue
            seen.add(tuple(r[:5]))
            out.append(dict(src="NL", holder=_ns(r[0]), issuer=_ns(r[1]), isin=_ns(r[2]), pct=_pct(r[3]), date=r[4][:10]))
    return out


def rows_jp(data):
    g = read_xls(data)[0][1]
    hi = next((i for i, r in enumerate(g[:20]) if len(r) > 1 and str(r[1] or "").strip() == "Date of Calculation"), None)
    if hi is None:
        raise ValueError("JPX 檔找不到表頭")
    out = []
    for r in g[hi + 1:]:
        r = list(r) + [None] * (16 - len(r))
        if not isinstance(r[1], float) or r[10] is None:
            continue
        code = str(int(r[2])) if isinstance(r[2], float) else _ns(r[2])
        out.append(dict(src="JP", holder=_ns(r[5]), client=_ns(r[7]), fund=_ns(r[9]), issuer=_ns(r[4] or r[3]), isin="JP:" + code,
                        pct=round(float(r[10]) * 100, 4), date=_xd(r[1])))
    return out


# ───────────────────────── 整理 ─────────────────────────
NAME = {_ns(n): i["key"] for i in SH.INSTITUTIONS for n, _ in i["names"]}
SINCE = {_ns(n): d for i in SH.INSTITUTIONS for n, d in (i.get("since") or {}).items()}


def who(name, date):
    k = NAME.get(_ns(name))
    if k and SINCE.get(_ns(name)) and date < SINCE[_ns(name)]:
        return None
    return k


def _d(s):
    return dt.date.fromisoformat(s)


def segments(rows, asof):
    by = collections.defaultdict(list)
    for r in rows:
        by[(r["src"], r["entity"], r["isin"])].append(r)
    out = []
    for (src, ent, isin), rs in by.items():
        rs.sort(key=lambda r: (r["date"], r["pct"]))
        cur, last = None, None
        for r in rs:
            if src == "JP" and cur is not None and (_d(r["date"]) - _d(last)).days > SH.JP_WINDOW_DAYS:
                cur.update(end=last, state="gap")
                out.append(cur)
                cur = None
            if r["pct"] >= SH.THRESHOLD:
                if cur is None:
                    cur = dict(src=src, entity=ent, inst=r["inst"], isin=isin, issuer=r["issuer"], start=r["date"], end=None, last=r["pct"], last_date=r["date"])
                cur.update(last=r["pct"], last_date=r["date"])
            elif cur is not None and src != "JP":
                cur.update(end=r["date"], state="below")
                out.append(cur)
                cur = None
            last = r["date"]
        if cur is not None:
            a = asof.get(src)
            if src == "JP":
                cur["state"] = "open" if a and (_d(a) - _d(cur["last_date"])).days <= SH.JP_WINDOW_DAYS else "gap"
            elif a and (_d(a) - _d(cur["last_date"])).days > SH.STALE_DAYS:
                cur["state"] = "stale"
            elif SH.SRC[src]["end"] and a and a >= SH.SRC[src]["end"]:
                cur["state"] = "cutoff"
            else:
                cur["state"] = "open"
            out.append(cur)
    return out


def _month_end(m):
    y, mo = map(int, m.split("-"))
    return (dt.date(y + mo // 12, mo % 12 + 1, 1) - dt.timedelta(days=1)).isoformat()


def month_counts(rows_i, segs_i, cov, months, asof):
    """每月底（未完的月用該來源最後一天）每個來源揭露中的發行公司數與比例加總；日本＝那個月有 ≥0.5% 回報的股票數。"""
    seq = collections.defaultdict(list)
    for r in rows_i:
        seq[(r["src"], r["entity"], r["isin"])].append((r["date"], r["pct"]))
    for v in seq.values():
        v.sort()
    jp = collections.defaultdict(dict)
    for r in rows_i:
        if r["src"] == "JP" and r["pct"] >= SH.THRESHOLD:
            k = (r["entity"], r["isin"])
            m = r["date"][:7]
            if k not in jp[m] or r["date"] >= jp[m][k][0]:
                jp[m][k] = (r["date"], r["pct"])
    res = {c: dict(n=[], pct=[]) for c in cov}
    for m in months:
        for c, (a, b) in cov.items():
            me = _month_end(m)
            day = min(me, asof[c]) if asof.get(c) else me
            if a is None or b is None or me < a or m > b[:7] or (c != "JP" and SH.SRC[c]["end"] and me > SH.SRC[c]["end"]):
                res[c]["n"].append(None)
                res[c]["pct"].append(None)
                continue
            if c == "JP":
                got = jp.get(m, {})
                res[c]["n"].append(len({i for _, i in got}))
                res[c]["pct"].append(round(sum(p for _, p in got.values()), 2))
                continue
            op = [e for e in segs_i if e["src"] == c and e["start"] <= day and not (e["end"] is not None and e["end"] <= day)
                  and not (e["end"] is None and (_d(day) - _d(e["last_date"])).days > SH.STALE_DAYS)]
            res[c]["n"].append(len({e["isin"] for e in op}))
            tot = 0.0
            for e in op:
                s = [(d, p) for d, p in seq[(e["src"], e["entity"], e["isin"])] if d >= e["start"] and (e["end"] is None or d < e["end"])]
                v = s[0][1] if s else e["last"]
                for d, p in s:
                    if d <= day:
                        v = p
                tot += v
            res[c]["pct"].append(round(tot, 2))
    return res


def load(cache):
    rows, info = [], {}
    for code, fn in (("UK", lambda: rows_uk((cache / "uk" / "short-positions-daily-update.xlsx").read_bytes())),
                     ("DE", lambda: rows_de((cache / "de" / "netto-leerverkaufspositionen.csv").read_bytes())),
                     ("NL", lambda: rows_nl([(cache / "nl" / n).read_bytes() for n in ("netto-shortposities-actueel.csv", "netto-shortposities-historie.csv")
                                             if (cache / "nl" / n).exists()]))):
        try:
            rs = fn()
        except FileNotFoundError:
            continue
        rows += rs
        ds = sorted(r["date"] for r in rs)
        info[code] = dict(rows=len(rs), files=1, first=ds[0] if ds else None, last=ds[-1] if ds else None)
    files = sorted((cache / "jp" / "xls").glob("*_Short_Positions.xls")) if (cache / "jp" / "xls").exists() else []
    jr, bad = [], []
    for p in files:
        try:
            jr += rows_jp(p.read_bytes())
        except Exception as e:  # noqa: BLE001
            bad.append(f"{p.name}: {e}")
    if files:
        rows += jr
        ds = sorted(r["date"] for r in jr)
        info["JP"] = dict(rows=len(jr), files=len(files), first=ds[0] if ds else None, last=ds[-1] if ds else None, first_file=files[0].name[:8], bad=bad)
    for r in rows:
        k, ent = who(r["holder"], r["date"]), r["holder"]
        for col in ("client", "fund"):
            if k is None and r.get(col):
                k = who(r[col], r["date"])
                ent = r[col] if k else ent
        r["inst"], r["entity"] = k, ent
    return rows, info


def audit(book, cache, site, log=print):
    C = book.check
    n0 = len(book.rows)
    rows, info = load(cache)
    if info.get("JP", {}).get("bad"):
        book.unverifiable(CAT, "日本每日檔", None, f"{len(info['JP']['bad'])} 個檔獨立讀取器讀不了：{info['JP']['bad'][0]}", subject="日本")
    srcs = {s["code"]: s for s in site["sources"]}
    for c, i in info.items():
        s = srcs.get(c) or {}
        src = s.get("url") or c
        C(CAT, "原始檔列數", s.get("rows"), i["rows"], subject=s.get("name", c), source=src, tab="profiles")
        C(CAT, "檔案數", s.get("files"), i["files"], subject=s.get("name", c), source=src)
        C(CAT, "最早日期", s.get("first"), i["first"], subject=s.get("name", c), source=src)
        C(CAT, "最晚日期", s.get("last"), i["last"], subject=s.get("name", c), source=src)
    asof = {c: (info.get(c) or {}).get("last") for c in SH.SRC}
    cov = {}
    for c in SH.SRC:
        i = info.get(c)
        if not i or not i["rows"]:
            continue
        start = SH.SRC[c]["start"] or i["first"]
        if c == "JP" and i.get("first_file"):
            ff = i["first_file"]
            start = f"{ff[:4]}-{ff[4:6]}-{ff[6:]}"
        cov[c] = (start, asof[c])
    months = site["months"]
    mine = [r for r in rows if r["inst"]]
    segs = segments(mine, asof)
    rng = random.Random(20261126)          # 事前固定的種子：每家抽 24 個月
    OUT = {}
    for I in site["institutions"]:
        k, lab = I["key"], I["label"]
        ri = [r for r in mine if r["inst"] == k]
        si = [e for e in segs if e["inst"] == k]
        C(CAT, "申報筆數（全部國家）", I["rows"], len(ri), subject=lab, inst=k)
        C(CAT, "分段數", I["episodes"], len(si), subject=lab, inst=k)
        byc = collections.Counter(r["src"] for r in ri)
        pg = collections.Counter()
        for n in I["names"]:
            pg[n["src"]] += n["rows"]
        for c in sorted(set(byc) | set(pg)):
            C(CAT, f"申報筆數：{c}", pg.get(c, 0), byc.get(c, 0), subject=lab, inst=k, source=(srcs.get(c) or {}).get("url", c))
        nm = collections.Counter((r["src"], r["entity"]) for r in ri)
        for n in I["names"]:
            C(CAT, f"申報主體筆數：{n['src']}｜{n['name']}", n["rows"], nm.get((n["src"], n["name"]), 0), subject=lab, inst=k)
        cur = sorted([e for e in si if e["state"] == "open"], key=lambda e: (-e["last"], e["issuer"]))
        OUT[k] = dict(current_issuers=len({e["isin"] for e in cur}), n_current=len(cur))
        C(CAT, "現行清單筆數", len(I["current"]), len(cur), subject=lab, inst=k)
        C(CAT, "現行清單的發行公司數", I["current_issuers"], len({e["isin"] for e in cur}), subject=lab, inst=k)
        C(CAT, "過期段數", I["stale"], sum(1 for e in si if e["state"] == "stale"), subject=lab, inst=k)
        C(CAT, "英國停止具名時仍在的段數", len(I["cutoff"]), sum(1 for e in si if e["state"] == "cutoff"), subject=lab, inst=k)
        mc = {(e["src"], e["entity"], e["isin"], e["start"]): e for e in cur}
        for e in I["current"]:
            o = mc.get((e["src"], e["entity"], e["isin"], e["start"]))
            sub = f"{lab}｜{e['src']}｜{e['issuer']}"
            if o is None:
                book.failed(CAT, "現行清單這一筆", f"{e['issuer']} {e['last']}% {e['last_date']}", None, subject=sub, inst=k, note="獨立重算的現行清單沒有這一筆")
                continue
            C(CAT, "現行：公司", e["issuer"], o["issuer"], subject=sub, inst=k, period=e["last_date"])
            C(CAT, "現行：最新比例（%）", e["last"], o["last"], "pct", subject=sub, inst=k, period=e["last_date"])
            C(CAT, "現行：最新申報日", e["last_date"], o["last_date"], subject=sub, inst=k, period=e["last_date"])
            C(CAT, "現行：開始日", e["start"], o["start"], subject=sub, inst=k, period=e["last_date"])
        seen = {(e["src"], e["entity"], e["isin"], e["start"]) for e in I["current"]}
        for key, o in mc.items():
            if key not in seen:
                book.failed(CAT, "現行清單這一筆", None, f"{o['issuer']} {o['last']}% {o['last_date']}", subject=f"{lab}｜{o['src']}｜{o['issuer']}", inst=k,
                            note="網站的現行清單少了這一筆")
        mon = month_counts(ri, si, cov, months, asof)
        idx = list(range(len(months)))
        pick = sorted(set(rng.sample(idx[:-12], min(24, len(idx) - 12)) + idx[-12:]))
        for c in mon:
            for j in pick:
                pv = (I["monthly"].get(c) or {}).get("n", [None] * len(months))[j]
                C(CAT, f"每月揭露中檔數：{c}", pv, mon[c]["n"][j], subject=lab, inst=k, period=months[j])
                pp = (I["monthly"].get(c) or {}).get("pct", [None] * len(months))[j]
                C(CAT, f"每月揭露中比例合計：{c}", pp, mon[c]["pct"][j], "pct", nd=2, subject=lab, inst=k, period=months[j])
    log(f"[audit shorts] 完成：{len(book.rows) - n0} 筆")
    return OUT
