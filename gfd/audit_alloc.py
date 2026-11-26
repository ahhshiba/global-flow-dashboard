"""數字稽核 G（2026-11-26，規格 K 第 2 輪）：持股瀏覽器（data/inst13f/holdings_<機構>.json）、總資產配置卡與跨機構總表（profiles.json 的 mix／alloc_site）、
波克夏資產負債表（profiles.json 的 bs）由獨立程式重算比對。

不呼叫 gfd/inst_alloc.py、brk_bs.py、inst13f*.py 的計算函式；只 import 設定（列數門檻 H_TOP／H_MIN_W／H_OLD_TOP／OPT_TOP／EXIT_TOP／NP_TOP、
變化代碼表 KIND、倍數規則 RATIO_RULES、日期差門檻、資產負債表科目規則 CATS 與分塊名稱 SEG_RE、FACT_MAP 的概念清單）。
13F 的股票部位、逐年與季變化、產業分類沿用本稽核 audit_13f 的獨立重算；N-PORT 沿用 audit_nport；空單沿用 audit_shorts。
波克夏 R 頁（10-K 的 CONSOLIDATED BALANCE SHEETS，HTML 或 2010 年以前的 XML 檢視器）用自己的讀取器解析，對 companyfacts 與 berkshire_profile.toml 的年報現金。
"""
import collections
import json
import re
import tomllib
import xml.etree.ElementTree as ET

from . import inst_alloc as AL      # 只用常數
from . import brk_bs as BS          # 只用常數
from . import audit_13f as A13
from . import audit_nport as ANP

CH, MIX, BSC = "holdings", "alloc", "bs"


def _row_eq(page, mine, money_idx):
    """持股列逐欄：字串完全相等；金額與股數欄 |差| ≤ 0.5（網站四捨五入到整數）。"""
    if mine is None or page is None or len(page) != len(mine):
        return False
    for i, (a, b) in enumerate(zip(page, mine)):
        if i in money_idx:
            if a is None or b is None or abs(float(a) - float(b)) > 0.5 + 1e-9 * abs(float(b)):
                return False
        elif a != b:
            return False
    return True


def _cmp_row(book, cat, item, page, mine, money_idx, **kw):
    ok = _row_eq(page, mine, money_idx)
    (book.passed if ok else book.failed)(cat, item, json.dumps(page, ensure_ascii=False), json.dumps(mine, ensure_ascii=False, default=lambda x: round(x, 2)),
                                         tol="字串相同；金額、股數 |差|≤0.5", **kw)
    return ok


# ───────────────────────── 持股瀏覽器 ─────────────────────────
def holdings_period(st, opts, dd, pairs, S, trimmed):
    eq = sum(v["value"] for v in st.values())
    dm = {d["key"]: d for d in dd} if dd is not None else None
    rn = {n for _, n in pairs or []}
    ro = {o for o, _ in pairs or []}
    items = sorted(st.items(), key=lambda kv: (-kv[1]["value"], kv[0]))
    rows, oth, secw = [], dict(n=0, value=0.0, by=collections.defaultdict(lambda: [0, 0.0])), collections.Counter()
    listed = 0
    for i, (k, v) in enumerate(items):
        s = S.sector(v, k)
        secw[s] += v["value"]
        show = i < AL.H_TOP or (eq and v["value"] / eq >= AL.H_MIN_W)
        if show and trimmed and listed >= AL.H_OLD_TOP:
            show = False
        if show:
            listed += 1
            d = dm.get(k) if dm is not None else None
            code = "R" if k in rn else (AL.KIND.get(d["kind"], "") if d else "")
            delta = 0.0 if code in ("R", "U", "") else (d["delta"] if d else 0.0)
            rows.append([v["name"], v["value"], v["shares"], s, code, delta, 1 if k.endswith(":PRN") else 0, v.get("cusip") or k])
        else:
            oth["n"] += 1
            oth["value"] += v["value"]
            oth["by"][s][0] += 1
            oth["by"][s][1] += v["value"]
    exits, n_exit, ev = [], 0, 0.0
    if dm is not None:
        ex = sorted((d for d in dd if d["kind"] == "exit" and d["key"] not in ro), key=lambda d: (-d["prev_value"], d["key"]))
        n_exit, ev = len(ex), sum(d["prev_value"] for d in ex)
        exits = [[d["name"], d["prev_value"], S.classify(d["name"], "", d["cusip"])[0], d["cusip"]] for d in ex[:AL.EXIT_TOP]]
    O = {}
    for kind in ("CALL", "PUT"):
        xs = sorted(((k, v) for k, v in (opts or {}).items() if k[1] == kind), key=lambda kv: (-kv[1]["value"], kv[0]))
        O[kind] = dict(n=len(xs), value=sum(v["value"] for _, v in xs),
                       rows=[[v["name"], v["value"], v["shares"], S.classify(v["name"], v.get("cls", ""), v.get("cusip"))[0]] for _, v in xs[:AL.OPT_TOP]])
    if dm is not None:
        counts = collections.Counter("R" if d["key"] in rn else AL.KIND.get(d["kind"], "") for d in dd if d["key"] in st)
        counts["X"] = n_exit
    else:
        counts = collections.Counter(r[4] for r in rows)
    return dict(rows=rows, other=oth, exits=exits, n_exit=n_exit, exit_value=ev, opts=O, counts=dict(counts), eq=eq, n_pos=len(st),
                secw={k: v / eq for k, v in secw.items()} if eq else {}, w_rows=sum(r[1] for r in rows) / eq if eq else None)


def audit_holdings(book, H, R13, prof, NPO, log=print):
    R, S, diffs, QD, Q = R13["R"], R13["S"], R13["diffs"], R13["QD"], R13["Q"]
    Y = R["years"]
    n0 = len(book.rows)
    C = book.check
    for k, F in sorted(H.items()):
        lab = F.get("label") or k
        ys = sorted(y for (kk, y) in R["stock"] if kk == k)
        if not F.get("years"):
            book.unverifiable(CH, "持股瀏覽器", None, "這家機構的持股明細檔沒有任何一期", subject=lab, inst=k)
        for P in F.get("years") or []:
            y = P["year"]
            sub = f"{lab}｜持股瀏覽器"
            if (k, y) not in Y:
                book.unverifiable(CH, "這一期的持股明細", P["report"], "獨立解析器沒有這一年", subject=sub, period=y, inst=k)
                continue
            src = f"13F-HR {Y[(k, y)]['r']['acc']}"
            st = R["stock"][(k, y)]
            q = QD.get(k)
            if y == ys[-1] and q is not None and q["report"] == Y[(k, y)]["r"]["report"]:
                dd, pairs, vs = q["dd"], q["pairs"], q["prev_report"]
            elif (k, y) in diffs and (k, y - 1) in R["stock"]:
                dd, pairs, vs = diffs[(k, y)], A13.recode(R["stock"][(k, y - 1)], st), Y[(k, y - 1)]["r"]["report"]
            else:
                dd, pairs, vs = None, [], None
            C(CH, "比較的前一期", P.get("vs"), vs, subject=sub, period=y, inst=k, source=src)
            C(CH, "受理號", P["prov"].get("acc"), Y[(k, y)]["r"]["acc"], subject=sub, period=y, inst=k, source=src)
            opts = {kk: v for kk, v in Y[(k, y)]["pos"].items() if kk[1] in ("PUT", "CALL") and v["value"] > 0}
            M = holdings_period(st, opts, dd, pairs, S, bool(P.get("trimmed")))
            rc = P["recon"]
            C(CH, "分母：股票部位市值", rc["equity"], M["eq"], "usd0", subject=sub, period=y, inst=k, source=src)
            C(CH, "持股檔數", rc["n_pos"], M["n_pos"], subject=sub, period=y, inst=k, source=src)
            C(CH, "列出的列數", len(P["rows"]), len(M["rows"]), subject=sub, period=y, inst=k, source=src,
              note=f"規則：前 {AL.H_TOP} 大＋比重 ≥ {100 * AL.H_MIN_W:.1f}%" + (f"；這一年因檔案大小降到前 {AL.H_OLD_TOP} 大" if P.get("trimmed") else ""))
            for i, row in enumerate(P["rows"]):
                o = M["rows"][i] if i < len(M["rows"]) else None
                _cmp_row(book, CH, f"第 {i + 1} 列（名稱、市值、股數、產業、變化、主動買賣、PRN、CUSIP）", row, o, (1, 2, 5), subject=sub, period=y, inst=k, source=src)
            ot = P["other"]
            C(CH, "其他列：檔數", ot["n"], M["other"]["n"], subject=sub, period=y, inst=k, source=src)
            C(CH, "其他列：市值", ot["value"], M["other"]["value"], "usd0", subject=sub, period=y, inst=k, source=src)
            for s, (n, v) in sorted(ot["by"].items()):
                mo = M["other"]["by"].get(s, [0, 0.0])
                C(CH, f"其他列：{s} 檔數", n, mo[0], subject=sub, period=y, inst=k, source=src)
                C(CH, f"其他列：{s} 市值", v, mo[1], "usd0", subject=sub, period=y, inst=k, source=src)
            wr = sum(r[1] for r in P["rows"]) / rc["equity"] if rc["equity"] else None
            wo = ot["value"] / rc["equity"] if rc["equity"] else None
            C(CH, "各列比重＋其他＝100%（頁面數字）", (wr or 0) + (wo or 0), 1.0, "frac", subject=sub, period=y, inst=k, source="頁面數字")
            C(CH, "列出各列的比重合計", rc["w_rows"], M["w_rows"], "frac", subject=sub, period=y, inst=k, source=src)
            C(CH, "產業比重合計＝100%", rc["sector_sum"], 1.0, "frac", subject=sub, period=y, inst=k, source=src)
            for s in sorted(set(rc["sectors"]) | set(M["secw"])):
                C(CH, f"產業比重：{s}", rc["sectors"].get(s), M["secw"].get(s), "frac", nd=6, subject=sub, period=y, inst=k, source=src)
            C(CH, "我們加總（含選擇權）", rc["sum_total"], Y[(k, y)]["total"], "money", subject=sub, period=y, inst=k, source=src)
            C(CH, "封面總值", rc["declared_total"], Y[(k, y)]["declared"], "money", subject=sub, period=y, inst=k, source=src)
            C(CH, "資訊表列數", rc["n_filing_rows"], len(Y[(k, y)]["parsed"]["rows"]), subject=sub, period=y, inst=k, source=src)
            C(CH, "選擇權名目合計", rc["options"], Y[(k, y)]["options"], "money", subject=sub, period=y, inst=k, source=src)
            for kind in ("CALL", "PUT"):
                po, mo = P["opts"][kind], M["opts"][kind]
                C(CH, f"{kind} 檔數", po["n"], mo["n"], subject=sub, period=y, inst=k, source=src)
                C(CH, f"{kind} 名目", po["value"], mo["value"], "usd0", subject=sub, period=y, inst=k, source=src)
                for i, row in enumerate(po["rows"]):
                    _cmp_row(book, CH, f"{kind} 第 {i + 1} 列", row, mo["rows"][i] if i < len(mo["rows"]) else None, (1, 2), subject=sub, period=y, inst=k, source=src)
            C(CH, "出清檔數", P.get("n_exit"), M["n_exit"], subject=sub, period=y, inst=k, source=src)
            C(CH, "出清合計（前一期市值）", P.get("exit_value"), M["exit_value"], "usd0", subject=sub, period=y, inst=k, source=src)
            for i, row in enumerate(P.get("exits") or []):
                _cmp_row(book, CH, f"出清第 {i + 1} 列", row, M["exits"][i] if i < len(M["exits"]) else None, (1,), subject=sub, period=y, inst=k, source=src)
            C(CH, "變化代碼檔數", json.dumps(P["counts"], sort_keys=True), json.dumps(M["counts"], sort_keys=True), subject=sub, period=y, inst=k, source=src)
        # N-PORT 明細
        for f in ((F.get("nport") or {}).get("funds")) or []:
            sub = f"{lab}｜N-PORT 明細｜{f['name']}"
            if f.get("error"):
                book.unverifiable(CH, "N-PORT 明細", f["error"], "網站自己就標了讀不到", subject=sub, inst=k)
                continue
            got = NPO["funds"].get((k, f["name"], f["q"]))
            if got is None:
                book.unverifiable(CH, "N-PORT 明細", f.get("q"), "獨立稽核沒有這一季", subject=sub, inst=k)
                continue
            M = got["M"]
            src = f"NPORT-P {got['acc']}"
            C(CH, "受理號", f["prov"].get("acc"), got["acc"], subject=sub, period=f["q"], inst=k, source=src)
            nav = M["nav"]
            G = collections.defaultdict(lambda: collections.defaultdict(list))
            for r in M["rows"]:
                if r["side"] in ("long", "short"):
                    G[r["market"]][r["side"]].append(r)
            for mk in sorted(set(f["groups"]) | set(G)):
                for sd in ("long", "short"):
                    pg = (f["groups"].get(mk) or {}).get(sd)
                    xs = sorted(G[mk][sd], key=lambda r: (-r["usd"], r["name"])) if mk in G else []
                    if pg is None and not xs:
                        continue
                    tot = sum(r["usd"] for r in xs)
                    C(CH, f"{mk} {sd} 筆數", (pg or {}).get("n"), len(xs), subject=sub, period=f["q"], inst=k, source=src)
                    C(CH, f"{mk} {sd} 名目合計", (pg or {}).get("usd"), tot, "usd0", subject=sub, period=f["q"], inst=k, source=src)
                    C(CH, f"{mk} {sd} 占淨資產", (pg or {}).get("pct"), tot / nav if nav else None, "frac", nd=4, subject=sub, period=f["q"], inst=k, source=src)
                    for i, row in enumerate((pg or {}).get("rows") or []):
                        o = xs[i] if i < len(xs) else None
                        mine = [o["name"][:70], o["label"], o.get("fx_cur") or o["cur"], o["country"], o["usd"], round(o["usd"] / nav, 4) if nav else None] if o else None
                        _cmp_row(book, CH, f"{mk} {sd} 第 {i + 1} 筆（名稱、種類、幣別、國家、美元、占淨資產）", row, mine, (4,), subject=sub, period=f["q"], inst=k, source=src)
            rc = f.get("recon") or {}
            C(CH, "持股市值合計（valUSD）", rc.get("holdings_value"), M["mv"], "usd0", subject=sub, period=f["q"], inst=k, source=src)
            C(CH, "淨資產", rc.get("nav"), nav, "usd0", subject=sub, period=f["q"], inst=k, source=src)
            C(CH, "持股市值 ÷ 淨資產", rc.get("value_vs_nav"), M["mv"] / nav if nav else None, "frac", subject=sub, period=f["q"], inst=k, source=src)
    log(f"[audit holdings] 完成：{len(book.rows) - n0} 筆")


# ───────────────────────── 波克夏資產負債表 ─────────────────────────
def _clean(t):
    t = re.sub(r"\[(member|abstract|line items)\]", "", t, flags=re.I)
    t = re.sub(r"[\*†‡]+|\(\s*\d\s*\)", "", t)
    return " ".join(t.split()).strip(" :")


def _txt(s):
    import html
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s or "")).replace("\xa0", " ").split())


def _amt(s):
    s = _txt(s)
    m = re.search(r"(\()?\s*\$?\s*(-)?\s*([\d,]+(?:\.\d+)?)\s*(\))?", s)
    if not m or not re.search(r"\d", s):
        return None
    v = float(m.group(3).replace(",", ""))
    return -v if (m.group(1) and m.group(4)) or m.group(2) else v


def read_r_page(body):
    t = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
    if "<InstanceReport" in t:
        root = ET.fromstring(body if isinstance(body, bytes) else body.encode("utf-8"))
        title = (root.findtext("ReportName") or "").strip()
        unit = (root.findtext("RoundingOption") or "").strip()
        rows = []
        for r in root.iter("Row"):
            lab = _clean(_txt(r.findtext("Label") or ""))
            v = None
            cell = next(iter(r.iter("Cell")), None)
            if cell is not None and (cell.findtext("IsNumeric") or "").strip().lower() == "true":
                try:
                    v = float(cell.findtext("NumericAmount"))
                except (TypeError, ValueError):
                    v = None
            rows.append((lab, v))
        return dict(title=title, unit=unit, rows=rows)
    m = re.search(r'<table[^>]*class="?report"?[^>]*>(.*?)</table>', t, re.S | re.I)
    if not m:
        return None
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(1), re.S | re.I)
    title = _txt((re.findall(r"<th[^>]*>(.*?)</th>", trs[0], re.S | re.I) or [""])[0]) if trs else ""
    rows = []
    for tr in trs[1:]:
        tds = re.findall(r"<td([^>]*)>(.*?)</td>", tr, re.S | re.I)
        if not tds:
            continue
        nums = [c for a, c in tds[1:] if re.search(r'class="?(nump|num|numn|text)\b', a)]
        rows.append((_clean(_txt(tds[0][1])), _amt(nums[0]) if nums and _txt(nums[0]) else None))
    return dict(title=title, unit=title, rows=rows)


def bs_sum(p):
    """R 頁 → 合併總資產、各科目（各大塊相加；沒有分塊才用合併段）、各大塊現金、股東權益。"""
    unit = p["unit"].lower()
    mult = 1e6 if "million" in unit else 1e3 if "thousand" in unit else 1e9 if "billion" in unit else 1e6
    cats = [(c, re.compile(pat)) for c, _, pat in BS.CATS]
    blocks, order, sec, head = {}, [], "", ""
    for lab, v in p["rows"]:
        if not lab or re.match(r"^\[\d+\]$", lab):
            continue
        low = lab.lower()
        if v is None:
            if re.search(BS.SEG_RE, low):
                sec = lab
            head = lab
            continue
        b = blocks.setdefault(sec, dict(rows=[], total=None, se=None))
        if sec not in order:
            order.append(sec)
        if re.match(r"^total assets$", low):
            b["total"] = b["total"] if b["total"] is not None else v
            continue
        if b["total"] is not None:
            if b["se"] is None and (re.search(r"berkshire( hathaway)? shareholders.? equity", low) or re.match(r"^total shareholders.? equity", low)):
                b["se"] = v
            continue
        if re.match(r"^total\b", low):         # 小計列：列出、不加總
            b["rows"].append((sec, lab, v, "subtotal"))
            continue
        c = next((c for c, rx in cats if rx.search(low)), None)
        if c is None:
            c = "otherinv" if low == "other" and "investment" in head.lower() else "rest"
        b["rows"].append((sec, lab, v, c))
    tots = [b["total"] for b in blocks.values() if b["total"] is not None]
    if not tots:
        return None
    segs = [s for s in order if s]
    cons = blocks.get("")
    assets = max(tots)
    use = [blocks[s] for s in segs if blocks[s]["total"] is not None] if cons and cons["total"] is not None and segs else [blocks[s] for s in order]
    if assets > 1e9:
        mult = 1.0
    sums = collections.Counter()
    cash_sec = collections.Counter()
    for b in use:
        for s, lab, v, c in b["rows"]:
            if c == "subtotal":
                continue
            sums[c] += v * mult
            if c == "cash":
                cash_sec[s or "（合併）"] += v * mult
    src = cons if cons and cons["total"] is not None else (blocks[order[-1]] if order else {})
    rows = [(s, lab, v * mult, c) for b in use for s, lab, v, c in b["rows"]]
    seg_sum = sum(blocks[s]["total"] for s in segs if blocks[s]["total"] is not None) * mult if cons and cons["total"] is not None and segs else None
    return dict(assets=assets * mult, sums=sums, cash_sec=dict(cash_sec), se=(src.get("se") or 0) * mult if src.get("se") is not None else None, rows=rows, seg_total=seg_sum)


def facts_by_year(path):
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {}
    for c, xs in (d.get("facts") or {}).items():
        best = {}
        for x in xs or []:
            e = str(x.get("end") or "")
            if e.endswith("-12-31") and str(x.get("form") or "").startswith("10-K") and x.get("val") is not None:
                y = int(e[:4])
                if y not in best or str(x.get("filed") or "") < best[y][0]:
                    best[y] = (str(x.get("filed") or ""), float(x["val"]))
        out[c] = {y: v for y, (_, v) in best.items()}
    return out


def audit_bs(book, bsj, raw_bs, facts_path, know_dir, R13, log=print):
    n0 = len(book.rows)
    C = book.check
    F = facts_by_year(facts_path)
    prof = tomllib.loads((know_dir / "berkshire_profile.toml").read_text(encoding="utf-8"))
    cash_prof = {int(c["year"]): float(c["usd_bn"]) * 1e9 for c in prof.get("cash") or [] if c.get("usd_bn") is not None}
    mine_by = {}
    for Y in bsj.get("years") or []:
        y = Y["year"]
        sub = f"波克夏資產負債表｜{y}"
        p = raw_bs / Y["acc"].replace("-", "") / Y["page"]
        src = f"10-K {Y['acc']} {Y['page']}"
        if not p.exists():
            book.unverifiable(BSC, "這一年的 R 頁", Y["assets"], "快取沒有原始 R 頁", subject=sub, period=y)
            continue
        P = read_r_page(p.read_bytes())
        if not P or not re.search(r"consolidated\s+balance\s+sheets?", P["title"], re.I) or re.search(r"parenthetical", P["title"], re.I):
            book.failed(BSC, "R 頁是合併資產負債表", Y["page"], (P or {}).get("title"), subject=sub, period=y, source=src)
            continue
        M = bs_sum(P)
        if M is None:
            book.unverifiable(BSC, "資產負債表", Y["assets"], "獨立讀取器找不到 Total assets", subject=sub, period=y, source=src)
            continue
        s = M["sums"]
        mine_by[y] = M
        A = M["assets"]
        C(BSC, "總資產（合併段 Total assets）", Y["assets"], A, "money", subject=sub, period=y, source=src)
        if M["seg_total"] is not None:
            C(BSC, "各大塊 Total assets 相加＝合併總資產", A, M["seg_total"], "money", subject=sub, period=y, source=src)
        for f in ("cash", "tbills", "mixed", "otherinv"):
            C(BSC, f"科目：{BS.CAT_ZH[f]}", Y[f], s.get(f, 0.0), "money", subject=sub, period=y, source=src)
        parts = dict(cashtb=s.get("cash", 0) + s.get("tbills", 0), fixed=s.get("fixed", 0), equity=s.get("equity", 0), eqm=s.get("eqm", 0))
        parts["rest"] = A - sum(parts.values())
        for k, v in parts.items():
            C(BSC, f"大塊：{k}", Y["parts"][k], v, "money", subject=sub, period=y, source=src)
            C(BSC, f"大塊占總資產：{k}", Y["pct"][k], v / A, "frac", subject=sub, period=y, source=src)
        C(BSC, "各大塊合計 ≤ 總資產（其餘 ≥ 0）", True, parts["rest"] >= -1e-6 * A, subject=sub, period=y, source=src)
        C(BSC, "歸屬波克夏股東權益", Y["se"], M["se"], "money", subject=sub, period=y, source=src)
        for kk, v in (Y.get("cash_sec") or {}).items():
            C(BSC, f"現金：{kk}", v, M["cash_sec"].get(kk), "money", subject=sub, period=y, source=src)
        C(BSC, "資產列數", len(Y.get("rows") or []), len(M["rows"]), subject=sub, period=y, source=src)
        for i, r in enumerate(Y.get("rows") or []):
            o = M["rows"][i] if i < len(M["rows"]) else None
            _cmp_row(book, BSC, f"第 {i + 1} 列（分塊、科目、金額、歸類）", [r["section"], r["label"], r["value"], r["cat"]], list(o) if o else None, (2,),
                     subject=sub, period=y, source=src)
        for fc in Y.get("facts_cmp") or []:
            item = fc["item"]
            ours = A if item == "assets" else (M["se"] if item == "se" else s.get(item, 0.0))
            cons, _why = BS.FACT_MAP[item]
            got = next(((c, F[c][y]) for c in cons if y in F.get(c, {})), None)
            C(BSC, f"companyfacts 概念（{item}）", fc.get("concept"), got[0] if got else None, subject=sub, period=y, source="SEC companyfacts（data/raw/sic）")
            if got:
                C(BSC, f"R 頁 vs companyfacts：{item}", got[1], ours, "money", subject=sub, period=y, source=f"companyfacts {got[0]}",
                  disclosed=item != "assets", note=fc.get("note") or "")
            C(BSC, f"頁面寫的 companyfacts 值（{item}）", fc.get("facts"), got[1] if got else None, "money", subject=sub, period=y)
    for cc in bsj.get("cash_check") or []:
        y = cc["year"]
        sub = f"波克夏資產負債表｜{y}｜年報現金對帳"
        C(BSC, "年報現金（berkshire_profile.toml）", cc["profile"], cash_prof.get(y), "money", subject=sub, period=y, source="settings/knowledge/berkshire_profile.toml")
        M = mine_by.get(y)
        if M:
            ins = sum(v for kk, v in M["cash_sec"].items() if "insurance" in kk.lower())
            C(BSC, "R 頁「保險及其他」現金", cc.get("bs_ins"), ins or None, "money", subject=sub, period=y)
            tot = M["sums"].get("cash", 0) + M["sums"].get("tbills", 0)
            cands = (("保險及其他那一塊的現金", ins), ("全公司現金＋國庫券", tot), ("全公司現金（不含國庫券）", M["sums"].get("cash", 0)))
            if cash_prof.get(y):
                near = min(cands, key=lambda kv: abs(kv[1] - cash_prof[y]) if kv[1] else 9e99)
                C(BSC, "R 頁最接近年報口徑的是哪一個數", cc.get("nearest"), near[0], subject=sub, period=y)
                C(BSC, "差異比例（頁面 gap）", cc.get("gap"), near[1] / cash_prof[y] - 1 if near[1] else None, "num", nd=9, subject=sub, period=y)
                C(BSC, f"年報現金 vs R 頁（{near[0]}）", cash_prof[y], near[1], "money", subject=sub, period=y, disclosed=True,
                  note=(cc.get("note") or "") + "（口徑不同，網站逐年列出差異）")
    Y13 = R13["R"]["years"]
    for g in bsj.get("gaps") or []:
        y = g["year"]
        M = mine_by.get(y)
        sub = f"波克夏資產負債表｜{y}｜對 13F"
        f13 = Y13.get(("berkshire", y), {}).get("eq") if Y13.get(("berkshire", y), {}).get("r", {}).get("report", "").endswith("12-31") else None
        C(BSC, "13F 股票部位（年底）", g["f13"], f13, "money", subject=sub, period=y)
        if M and f13 is not None:
            C(BSC, "權益證券 − 13F", g["gap"], M["sums"].get("equity", 0) - f13, "money", subject=sub, period=y)
    log(f"[audit bs] 完成：{len(book.rows) - n0} 筆")
    return mine_by


# ───────────────────────── 總資產配置卡、跨機構總表 ─────────────────────────
def _months(a, b):
    def ym(s):
        s = str(s or "")
        return int(s[:4]) * 12 + (int(s[5:7]) - 1 if len(s) >= 7 else 11)
    try:
        return abs(ym(a) - ym(b))
    except ValueError:
        return None


def audit_mix(book, prof, R13, NPO, SHO, BSM, H, know_dir, nport_site, log=print):
    n0 = len(book.rows)
    C = book.check
    scale = tomllib.loads((know_dir / "inst_scale.toml").read_text(encoding="utf-8"))
    sby = {i["key"]: i for i in scale.get("inst") or []}
    npby = {i["key"]: i for i in (nport_site or {}).get("institutions") or []}
    Q = R13["Q"]
    mine_tab = {}
    for x in prof.get("institutions") or []:
        k, lab = x["key"], x["label"]
        V = x.get("mix")
        if not V:
            continue
        sub = f"{lab}｜總資產配置"
        it = {i["id"]: i for i in V["items"]}
        A = (sby.get(k) or {}).get("aum") or []
        nr = [a for a in A if a.get("basis") != "raum"]
        aum = (nr or A)[-1] if (nr or A) else None
        raum = ([a for a in A if a.get("basis") == "raum"] or [None])[-1]
        mine = {}
        if aum:
            mine["aum"] = aum["usd_bn"] * 1e9
            C(MIX, "規模（對 inst_scale.toml）", (it.get("aum") or {}).get("usd"), aum["usd_bn"] * 1e9, "money", subject=sub, inst=k, source="settings/knowledge/inst_scale.toml")
            C(MIX, "規模時點", (it.get("aum") or {}).get("date"), aum["as_of"], subject=sub, inst=k, source="settings/knowledge/inst_scale.toml")
            C(MIX, "規模出處 quote", ((it.get("aum") or {}).get("prov") or {}).get("quote"), aum.get("quote"), subject=sub, inst=k)
        if raum:
            C(MIX, "監理口徑規模（對 inst_scale.toml）", (it.get("raum") or {}).get("usd"), raum["usd_bn"] * 1e9, "money", subject=sub, inst=k)
        got = Q.get(k)
        if got:
            r, pr = got[-1]
            pos = A13.positions(pr["rows"])
            st = A13.alias(A13.stock_of(pos))
            eq = sum(v["value"] for v in st.values())
            mine["eq13f"] = eq
            C(MIX, "13F 股票多頭市值（最新一季）", (it.get("eq13f") or {}).get("usd"), eq, "money", subject=sub, period=r["report"], inst=k, source=f"13F-HR {r['acc']}")
            C(MIX, "13F 受理號", ((it.get("eq13f") or {}).get("prov") or {}).get("acc"), r["acc"], subject=sub, period=r["report"], inst=k)
            for kind in ("CALL", "PUT"):
                ops = [v for kk, v in pos.items() if kk[1] == kind and v["value"] > 0]
                mine[f"opt_{kind}"] = sum(v["value"] for v in ops)
                C(MIX, f"13F 選擇權名目 {kind}", (it.get(f"opt_{kind}") or {}).get("usd"), sum(v["value"] for v in ops), "money", subject=sub, period=r["report"], inst=k)
                C(MIX, f"13F 選擇權檔數 {kind}", (it.get(f"opt_{kind}") or {}).get("n"), len(ops), subject=sub, period=r["report"], inst=k)
        npi = npby.get(k)
        fam = None
        if npi and npi.get("family"):
            dq = npi.get("default_q")
            mf = (NPO["fam"].get(k) or {}).get(dq) or []
            nav = sum(f["nav"] for f in mf if f["nav"])
            mine["nport"] = nav
            fam = dict(q=dq, rows=mf)
            C(MIX, "N-PORT 淨資產合計（家級預設季）", (it.get("nport") or {}).get("usd"), nav, "usd0", subject=sub, period=dq, inst=k, source="N-PORT 原始申報（audit_nport 重算）")
            C(MIX, "N-PORT 基金檔數", len((it.get("nport") or {}).get("funds") or []), len(mf), subject=sub, period=dq, inst=k)
        if k in SHO:
            mine["shorts"] = SHO[k]["current_issuers"]
            C(MIX, "具名空單現行檔數", (it.get("shorts") or {}).get("count"), SHO[k]["current_issuers"], subject=sub, inst=k, source="主管機關原始檔（audit_shorts 重算）")
        if k == "berkshire" and BSM:
            yb = max(BSM)
            mine["assets"] = BSM[yb]["assets"]
            C(MIX, "總資產（R 頁）", (it.get("assets") or {}).get("usd"), BSM[yb]["assets"], "money", subject=sub, period=yb, inst=k)
        # 倍數
        ratio = V.get("ratio") or {}
        den = mine.get("assets") if k == "berkshire" else (mine.get("aum") if aum and aum.get("basis") != "book" else None)
        den_date = f"{max(BSM)}-12-31" if k == "berkshire" and BSM else (aum or {}).get("as_of")
        if den and mine.get("eq13f"):
            rv = mine["eq13f"] / den
            mine["ratio"] = rv
            C(MIX, "倍數＝13F 股票多頭 ÷ 分母", ratio.get("value"), rv, "num", nd=9, subject=sub, inst=k, source="分子 13F 原始申報、分母 inst_scale.toml 或 R 頁")
            txt = next((t for lo, hi, t in AL.RATIO_RULES if (lo is None or rv >= lo) and (hi is None or rv < hi)), "")
            C(MIX, "倍數的規則句", ratio.get("text"), txt, subject=sub, inst=k)
            gap = _months(got[-1][0]["report"], den_date) if got else None
            C(MIX, "日期差超過門檻的警示", any("日期差" in f for f in ratio.get("flags") or []), bool(gap is not None and gap > AL.DATE_GAP_MONTHS), subject=sub, inst=k,
              note=f"日期差 {gap} 個月（門檻 {AL.DATE_GAP_MONTHS}）")
        elif ratio.get("value") is not None:
            book.failed(MIX, "倍數", ratio.get("value"), None, subject=sub, inst=k, note="獨立重算沒有分母或分子")
        # 三欄
        cols = {c["id"]: c for c in V.get("cols") or []}
        c13 = cols.get("13f")
        HY = ((H.get(k) or {}).get("years") or [])
        if c13 and got:
            C(MIX, "13F 欄分母", c13["denom"], mine["eq13f"], "money", subject=sub, inst=k)
            prn = sum(v["value"] for kk, v in st.items() if kk.endswith(":PRN")) / mine["eq13f"] if mine["eq13f"] else 0.0
            C(MIX, "13F 欄：股票比例（1 − 可轉債）", c13["cells"]["equity"]["long"], 1 - prn, "frac", subject=sub, inst=k)
            C(MIX, "13F 欄：可轉債比例", (c13["cells"].get("bond") or {}).get("long", 0.0), prn, "frac", subject=sub, inst=k)
            ly = max(yy for (kk, yy) in R13["R"]["stock"] if kk == k)
            sw, _ = A13._sec_weights(R13["R"]["stock"][(k, ly)], R13["S"])
            for s, w in c13["sectors"]:
                C(MIX, f"13F 欄產業：{s}", w, (sw.get(s) or (0, 0))[1], "frac", nd=4, subject=sub, period=ly, inst=k)
        cn = cols.get("nport")
        if cn and fam:
            nav = mine["nport"]
            for mk, cell in cn["cells"].items():
                for sd in ("long", "short"):
                    if mk == "other":
                        v = sum(f["mk"]["other"][sd] + f["mk"]["usdx"][sd] for f in fam["rows"])
                    else:
                        v = sum(f["mk"][mk][sd] for f in fam["rows"])
                    C(MIX, f"N-PORT 欄：{mk} {sd}", cell.get(sd), v / nav if nav else None, "frac", nd=4, subject=sub, period=fam["q"], inst=k)
        cb = cols.get("bs")
        if cb and BSM:
            M = BSM[max(BSM)]
            s = M["sums"]
            A_ = M["assets"]
            C(MIX, "資產負債表欄：現金＋國庫券", cb["cells"]["cash"]["long"], (s.get("cash", 0) + s.get("tbills", 0)) / A_, "frac", subject=sub, inst=k)
            C(MIX, "資產負債表欄：債券", cb["cells"]["bond"]["long"], s.get("fixed", 0) / A_, "frac", subject=sub, inst=k)
            C(MIX, "資產負債表欄：股票＋權益法", cb["cells"]["equity"]["long"], (s.get("equity", 0) + s.get("eqm", 0)) / A_, "frac", subject=sub, inst=k)
        for ns in V.get("nport_series") or []:
            mf = (NPO["fam"].get(k) or {}).get(ns["q"]) or []
            mf = [f for f in mf if f["nav"]]
            nav = sum(f["nav"] for f in mf)
            C(MIX, "N-PORT 逐季：淨資產", ns["nav"], nav, "usd0", subject=f"{lab}｜N-PORT 逐季", period=ns["q"], inst=k)
            C(MIX, "N-PORT 逐季：基金數", ns["n_funds"], len(mf), subject=f"{lab}｜N-PORT 逐季", period=ns["q"], inst=k)
            for mk, (lo, sh) in ns["m"].items():
                C(MIX, f"N-PORT 逐季：{mk} 多", lo, sum(f["mk"][mk]["long"] for f in mf) / nav if nav else None, "frac", nd=4, subject=f"{lab}｜N-PORT 逐季", period=ns["q"], inst=k)
                C(MIX, f"N-PORT 逐季：{mk} 空", sh, sum(f["mk"][mk]["short"] for f in mf) / nav if nav else None, "frac", nd=4, subject=f"{lab}｜N-PORT 逐季", period=ns["q"], inst=k)
        mine_tab[k] = mine
    # 跨機構總表：每一格對獨立重算
    for row in (prof.get("alloc_site") or {}).get("table") or []:
        k, m = row["key"], mine_tab.get(row["key"], {})
        sub = f"跨機構總表｜{row['label']}"
        C(MIX, "規模", (row.get("aum") or {}).get("usd"), m.get("aum"), "money", subject=sub, inst=k)
        C(MIX, "13F 股票多頭", (row.get("eq13f") or {}).get("usd"), m.get("eq13f"), "money", subject=sub, inst=k)
        C(MIX, "倍數", row.get("ratio"), m.get("ratio"), "num", nd=9, subject=sub, inst=k)
        C(MIX, "選擇權名目（CALL＋PUT）", row.get("opt"), (m.get("opt_CALL") or 0) + (m.get("opt_PUT") or 0) if "opt_CALL" in m else None, "money", subject=sub, inst=k)
        C(MIX, "N-PORT 淨資產", (row.get("nport") or {}).get("usd"), m.get("nport"), "usd0", subject=sub, inst=k)
        C(MIX, "具名空單現行檔數", (row.get("shorts") or {}).get("count"), m.get("shorts"), subject=sub, inst=k)
        C(MIX, "總資產", (row.get("assets") or {}).get("usd"), m.get("assets"), "money", subject=sub, inst=k)
    log(f"[audit alloc] 完成：{len(book.rows) - n0} 筆")
