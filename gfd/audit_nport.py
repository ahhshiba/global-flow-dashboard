"""數字稽核 B：N-PORT（data/nport/site.json）由獨立程式從原始 primary_doc.xml 重算（2026-11-26，規格 K）。

不呼叫 gfd/nport.py 的解析與計算函式；只 import 它的設定（基金清單 FUNDS、資產類別→市場對照 ASSET_MARKET、幣別關鍵字 CUR_WORDS、
前 N 名的 N、路徑）。名目、方向、市場的規則照 nport.RULES 寫的文字另寫一次。XML 用標準庫 ElementTree 讀樹，取欄位與計算都在這裡。
"""
import collections
import gzip
import json
import re
import statistics
import xml.etree.ElementTree as ET

from . import nport as NP          # 只用常數

CAT = "nport"
NA = {"N/A", "NA", "NONE", "-", "—", "NULL", "UNKNOWN"}
USDX = re.compile(r"DOLLAR\s+INDEX", re.I)
DER_TAG = {"futrDeriv": "FUT", "fwdDeriv": "FWD", "swapDeriv": "SWP", "optionSwaptionWarrantDeriv": "OPT", "othDeriv": "OTH"}


def _local(t):
    return t.split("}", 1)[1] if isinstance(t, str) and "}" in t else t


def _children(el, name):
    return [c for c in el if _local(c.tag) == name]


def _child(el, name):
    for c in el:
        if _local(c.tag) == name:
            return c
    return None


def _txt(el, name):
    c = _child(el, name) if el is not None else None
    return (c.text or "").strip() if c is not None and c.text else ""


def _walk(el, name):
    return [c for c in el.iter() if _local(c.tag) == name]


def _num(s):
    try:
        v = float(str(s).replace(",", "").strip())
        return v if v == v else None
    except (TypeError, ValueError):
        return None


def _clean(v):
    v = (v or "").strip()
    return "" if v.upper().replace(" ", "") in NA else v


def parse(body):
    root = ET.fromstring(body.decode("utf-8", "replace").strip() if isinstance(body, bytes) else body.strip())
    gi = next(iter(_walk(root, "genInfo")), None)
    fi = next(iter(_walk(root, "fundInfo")), None)
    out = dict(report=_txt(gi, "repPdDate"), series=_txt(gi, "seriesId"), name=_txt(gi, "seriesName"),
               nav=_num(_txt(fi, "netAssets")) if fi is not None else None, holdings=[])
    for it in _walk(root, "invstOrSec"):
        cc = _child(it, "currencyConditional")
        if cc is not None:
            cur, rate = (cc.get("curCd") or "").upper() or None, _num(cc.get("exchangeRt"))
        else:
            cur, rate = _txt(it, "curCd").upper() or None, None
        cat = _txt(it, "assetCat").upper()
        if not cat:
            ac = _child(it, "assetConditional")
            cat = (ac.get("assetCat") or "OTHER").upper() if ac is not None else "OTHER"
        md = next(iter(_walk(it, "maturityDt")), None)
        h = dict(name=_clean(_txt(it, "name")), title=_clean(_txt(it, "title")), cat=cat, cur=cur, rate=rate, val=_num(_txt(it, "valUSD")) or 0.0,
                 payoff=_txt(it, "payoffProfile"), country=_txt(it, "invCountry").upper(),
                 maturity=(md.text or "").strip() if md is not None and md.text else "", d=None)
        di = _child(it, "derivativeInfo")
        d = next(iter(di), None) if di is not None else None
        if d is not None:
            kind = (d.get("derivCat") or DER_TAG.get(_local(d.tag), "OTH")).upper()
            ref = ""
            dr = [x for x in d.iter() if _local(x.tag) == "descRefInstrmnt"]
            for nm in ("issueTitle", "indexName", "name", "title", "othIndName"):
                for blk in dr:
                    for e in blk.iter():
                        if _local(e.tag) == nm and _clean(e.text):
                            ref = _clean(e.text)
                            break
                    if ref:
                        break
                if ref:
                    break
            exp = next((_txt(d, t) for t in ("expDate", "terminationDt", "expDt", "settlementDt") if _txt(d, t)), "")[:10]
            D = dict(kind=kind, ref=ref, exp=exp)
            if kind == "FWD" and _child(d, "amtCurPur") is not None:
                D.update(pur_amt=_num(_txt(d, "amtCurPur")), pur_cur=_txt(d, "curPur").upper(), sold_amt=_num(_txt(d, "amtCurSold")),
                         sold_cur=_txt(d, "curSold").upper())
            else:
                D.update(notional=_num(_txt(d, "notionalAmt")), ncur=_txt(d, "curCd").upper() or cur, payoff=_txt(d, "payOffProf"))
            if kind == "SWP":
                tags = [(_local(e.tag), (e.get("fixedOrFloating") or "").lower()) for e in d]
                D.update(fixed_rec=any(t == "fixedRecDesc" or (t.endswith("RecDesc") and f == "fixed") for t, f in tags),
                         fixed_pay=any(t == "fixedPmntDesc" or (t.endswith("PmntDesc") and f == "fixed") for t, f in tags))
            if kind in ("OPT", "SWO", "WAR"):
                D.update(put_call=_txt(d, "putOrCall").lower(), written=_txt(d, "writtenOrPur").lower(), shares=_num(_txt(d, "shareNo")),
                         strike=_num(_txt(d, "exercisePrice")), strike_cur=_txt(d, "exercisePriceCurCd").upper() or cur, delta=_num(_txt(d, "delta")))
            h["d"] = D
        out["holdings"].append(h)
    return out


def rates(hs):
    seen = collections.defaultdict(list)
    for x in hs:
        if x["cur"] and x["cur"] != "USD" and x["rate"]:
            seen[x["cur"]].append(x["rate"])
    tab = {k: statistics.median(v) for k, v in seen.items()}
    if "JPY" in tab and tab["JPY"] < 1:
        tab = {k: 1 / v for k, v in tab.items() if v}
    imp = collections.defaultdict(list)
    for x in hs:
        d = x["d"] or {}
        if d.get("kind") == "FWD" and d.get("pur_cur") and d.get("pur_amt") and d.get("sold_amt"):
            if d["sold_cur"] == "USD" and d["pur_cur"] != "USD":
                imp[d["pur_cur"]].append(abs(d["pur_amt"]) / abs(d["sold_amt"]))
            elif d["pur_cur"] == "USD" and d["sold_cur"] != "USD":
                imp[d["sold_cur"]].append(abs(d["sold_amt"]) / abs(d["pur_amt"]))
    for k, v in imp.items():
        tab.setdefault(k, statistics.median(v))
    tab["USD"] = 1.0
    return tab


def _usd(a, cur, tab):
    if a is None:
        return None
    r = tab.get((cur or "USD").upper())
    return abs(a) / r if r else None


def _fx_name(text):
    up = (text or "").upper()
    return next((c for c, pat in NP.CUR_WORDS if re.search(pat, up)), None)


def legs(p):
    """→ [dict(market, side, usd, name, fx_cur)]、未換算筆數。"""
    tab = rates(p["holdings"])
    rows, unconv = [], 0
    for x in p["holdings"]:
        mk = "bond" if x["cat"].startswith("ABS") else NP.ASSET_MARKET.get(x["cat"], "other")
        d = x["d"]
        if d:
            nm = d.get("ref") or x["title"] or x["name"] or "（申報沒有名稱）"
            if re.match(r"\d{4}-\d{2}", d.get("exp") or "") and d["kind"] != "FWD":
                nm += f"（{d['exp'][:7]} 到期）"
        else:
            nm = x["name"] or x["title"] or "（申報沒有名稱）"
        if d and d["kind"] == "FWD" and d.get("pur_cur"):
            pu, so = _usd(d.get("pur_amt"), d["pur_cur"], tab), _usd(d.get("sold_amt"), d["sold_cur"], tab)
            pu = pu if pu is not None else so
            so = so if so is not None else pu
            if pu is None:
                unconv += 1
                continue
            fm = mk if mk != "other" else "fx"
            fwd = f"買 {d['pur_cur']}／賣 {d['sold_cur']} 遠期"
            if d["pur_cur"] != "USD":
                rows.append(dict(market=fm, side="long", usd=pu, name=fwd, fx_cur=d["pur_cur"], cur=d["pur_cur"], country=x["country"], label=f"外匯遠期（買 {d['pur_cur']}／賣 {d['sold_cur']}）"))
            if d["sold_cur"] != "USD":
                rows.append(dict(market=fm, side="short", usd=so, name=fwd, fx_cur=d["sold_cur"], cur=d["sold_cur"], country=x["country"], label=f"外匯遠期（買 {d['pur_cur']}／賣 {d['sold_cur']}）"))
            continue
        if d and d["kind"] in ("OPT", "SWO", "WAR"):
            dl = d.get("delta")
            n = (d.get("shares") or 0) * (d.get("strike") or 0) * (abs(dl) if dl is not None and abs(dl) <= 1 else 1)
            usd = _usd(n, d.get("strike_cur"), tab) if n else abs(x["val"])
            if usd is None:
                unconv += 1
                continue
            bull = (d.get("put_call") == "call") == (d.get("written") != "written")
            rows.append(dict(market=mk, side="long" if bull else "short", usd=usd, name=nm, fx_cur=_fx_name(d.get("ref")) if mk == "fx" else None, cur=x["cur"], country=x["country"],
                             label=f"{NP.DERIV_ZH.get(d['kind'], d['kind'])}（{'賣出' if d.get('written') == 'written' else '買進'}{'買權' if d.get('put_call') == 'call' else '賣權'}）"))
            continue
        if d and d.get("notional") is not None:
            usd = _usd(d["notional"], d.get("ncur"), tab)
            if usd is None:
                unconv += 1
                continue
            pay = (d.get("payoff") or x["payoff"] or "").lower()
            if pay.startswith("long"):
                side = "long"
            elif pay.startswith("short"):
                side = "short"
            elif d["kind"] == "SWP" and (d.get("fixed_rec") or d.get("fixed_pay")) and mk == "bond":
                side = "long" if d.get("fixed_rec") and not d.get("fixed_pay") else "short"
            else:
                side = "short" if d["notional"] < 0 else ("long" if d["notional"] > 0 else "unknown")
            text = " ".join([d.get("ref") or "", x["title"], x["name"]])
            fxc = None
            if USDX.search(text):
                mk = "usdx"
            elif mk == "fx":
                fxc = d.get("ncur") if d.get("ncur") not in (None, "", "USD") else _fx_name(text)
            rows.append(dict(market=mk, side=side, usd=usd, name=nm, fx_cur=fxc, cur=x["cur"], country=x["country"], label=NP.DERIV_ZH.get(d["kind"], d["kind"])))
            continue
        side = "short" if (x["payoff"].lower().startswith("short") or x["val"] < 0) else "long"
        rows.append(dict(market=mk, side=side, usd=abs(x["val"]), name=nm, fx_cur=x["cur"] if x["cur"] not in (None, "", "USD") and not d else None, cur=x["cur"], country=x["country"],
                         label=(NP.DERIV_ZH.get(d["kind"], d["kind"]) + "（以市值計）") if d else NP.ASSET_ZH.get(x["cat"], x["cat"])))
    return rows, unconv


def summary(p):
    rows, unconv = legs(p)
    nav = p["nav"] or None
    mk = {k: dict(long=0.0, short=0.0) for k in [m for m, _ in NP.MARKETS + NP.EXTRA]}
    unk = 0.0
    for r in rows:
        if r["side"] == "unknown":
            unk += r["usd"]
        else:
            mk[r["market"]][r["side"]] += r["usd"]
    lo = sorted((r for r in rows if r["side"] == "long" and r["market"] != "cash"), key=lambda r: -r["usd"])[:NP.TOPN]
    sh = sorted((r for r in rows if r["side"] == "short"), key=lambda r: -r["usd"])[:NP.TOPN]
    cur = collections.defaultdict(float)
    for r in rows:
        c = r.get("fx_cur")
        if c and c != "USD" and r["side"] in ("long", "short"):
            cur[c] += r["usd"] if r["side"] == "long" else -r["usd"]
    cs = sorted(cur.items(), key=lambda kv: -abs(kv[1]))[:NP.CUR_N]
    return dict(nav=nav, n=len(p["holdings"]), mk=mk, unk=unk, unconv=unconv, top_long=lo, top_short=sh, cur=cs, rows=rows, mv=sum(h["val"] for h in p["holdings"]),
                gross=sum(v["long"] + v["short"] for k, v in mk.items() if k != "cash") / nav if nav else None)


def _atom(path):
    if not path.exists():
        return {}
    t = path.read_bytes().decode("utf-8", "replace")
    out = {}
    for ent in re.findall(r"<entry>(.*?)</entry>", t, re.S):
        a = re.search(r"(\d{10}-\d{2}-\d{6})", ent)
        f = re.search(r"<filing-date>\s*(\d{4}-\d{2}-\d{2})", ent) or re.search(r"<updated>\s*(\d{4}-\d{2}-\d{2})", ent)
        if a and f:
            out.setdefault(a.group(1), f.group(1))
    return out


def _trust_filed(raw, cik):
    out = {}
    for p in sorted((raw / "submissions").glob(f"CIK{str(int(cik)).zfill(10)}*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        b = d["filings"]["recent"] if "filings" in d else d
        for i, f in enumerate(b.get("form") or []):
            if str(f).upper().startswith("NPORT-P"):
                out.setdefault(b["accessionNumber"][i], b["filingDate"][i])
    return out


def qkey(rep):
    return f"{rep[:4]}Q{(int(rep[5:7]) - 1) // 3 + 1}"


def audit(book, raw, site, log=print):
    C = book.check
    index = json.loads((raw / "series_index.json").read_text(encoding="utf-8")) if (raw / "series_index.json").exists() else {}
    n0 = len(book.rows)
    OUT = dict(fam={}, funds={})
    for inst in site["institutions"]:
        k = inst["key"]
        fam_mine = collections.defaultdict(list)
        for f in inst["funds"]:
            if not f.get("quarters"):
                continue
            s = f["series"]
            sub = f"{inst['label']}｜{f['name']}"
            filed = _atom(raw / "series" / f"{s}.atom")
            for a, d in _trust_filed(raw, f["trust_cik"]).items():
                filed.setdefault(a, d)
            best = {}
            for acc, h in index.items():
                if h.get("series") != s or not h.get("report") or h["report"] < "2019-01-01":
                    continue
                p = raw / "docs" / str(int(f["trust_cik"])) / f"{acc}.xml.gz"
                if not p.exists():
                    continue
                key = (h["report"], filed.get(acc, ""), acc)
                q = qkey(h["report"])
                if q not in best or key > best[q][0]:
                    best[q] = (key, p)
            C(CAT, "有資料的季數", len(f["quarters"]), len(best), subject=sub, inst=k, source=f"series {s}；data/raw/nport/series_index.json")
            for q in f["quarters"]:
                src = f"NPORT-P {q.get('acc')}"
                if q["q"] not in best:
                    book.failed(CAT, "這一季的申報", q.get("acc"), None, subject=sub, period=q["q"], inst=k, source=src)
                    continue
                (rep, fd, acc), p = best[q["q"]]
                C(CAT, "選出的申報（受理號）", q.get("acc"), acc, subject=sub, period=q["q"], inst=k, source=src,
                  note="規則：同一日曆季取報告期間最晚、同期間取最晚申報")
                if q.get("error"):
                    book.unverifiable(CAT, "這一季的數字", q.get("error"), "網站自己就標了解析失敗", subject=sub, period=q["q"], inst=k, source=src)
                    continue
                try:
                    P = parse(gzip.decompress(p.read_bytes()))
                except (ET.ParseError, OSError, EOFError) as e:
                    book.unverifiable(CAT, "這一季的數字", q.get("nav"), f"獨立解析器讀不了：{type(e).__name__}", subject=sub, period=q["q"], inst=k, source=src)
                    continue
                M = summary(P)
                nav = M["nav"]
                C(CAT, "報告期間", q["report"], P["report"], subject=sub, period=q["q"], inst=k, source=src)
                C(CAT, "淨資產 netAssets", q["nav"], round(nav) if nav else None, subject=sub, period=q["q"], inst=k, source=src)
                C(CAT, "持股筆數", q["n_holdings"], M["n"], subject=sub, period=q["q"], inst=k, source=src)
                C(CAT, "未換算筆數（缺匯率）", q["unconverted"], M["unconv"], subject=sub, period=q["q"], inst=k, source=src)
                C(CAT, "方向不明的名目", q["unknown_side"], round(M["unk"]), subject=sub, period=q["q"], inst=k, source=src)
                C(CAT, "總曝險占淨資產（不含現金類）", q["gross_pct"], M["gross"], "frac", nd=4, subject=sub, period=q["q"], inst=k, source=src)
                for m, lab in NP.MARKETS + NP.EXTRA:
                    for side, zh in (("long", "多"), ("short", "空")):
                        C(CAT, f"{lab}{zh}方名目", q["markets"][m][side], M["mk"][m][side], "usd0", subject=sub, period=q["q"], inst=k, source=src)
                        C(CAT, f"{lab}{zh}方名目占淨資產", q["markets"][m][side + "_pct"], M["mk"][m][side] / nav if nav else None, "frac", nd=4,
                          subject=sub, period=q["q"], inst=k, source=src)
                for side, zh in (("top_long", "多"), ("top_short", "空")):
                    mine = M[side]
                    C(CAT, f"最大{zh}方筆數", len(q[side]), len(mine), subject=sub, period=q["q"], inst=k, source=src)
                    for i, t in enumerate(q[side]):
                        o = mine[i] if i < len(mine) else {}
                        C(CAT, f"最大{zh}方第 {i + 1} 名名稱", t["name"], (o.get("name") or "")[:70] or None, subject=sub, period=q["q"], inst=k, source=src)
                        C(CAT, f"最大{zh}方第 {i + 1} 名金額", t["usd"], o.get("usd"), "usd0", subject=sub, period=q["q"], inst=k, source=src, note=t["name"])
                        C(CAT, f"最大{zh}方第 {i + 1} 名占淨資產", t["pct"], o["usd"] / nav if o and nav else None, "frac", nd=4, subject=sub, period=q["q"],
                          inst=k, source=src, note=t["name"])
                for i, c in enumerate(q["currencies"][:5]):
                    o = M["cur"][i] if i < len(M["cur"]) else (None, None)
                    C(CAT, f"幣別淨曝險第 {i + 1} 名幣別", c["cur"], o[0], subject=sub, period=q["q"], inst=k, source=src)
                    C(CAT, f"幣別淨曝險第 {i + 1} 名金額", c["net"], o[1], "usd0", subject=sub, period=q["q"], inst=k, source=src, note=c["cur"])
                    C(CAT, f"幣別淨曝險第 {i + 1} 名占淨資產", c["pct"], o[1] / nav if o[1] is not None and nav else None, "frac", nd=4, subject=sub,
                      period=q["q"], inst=k, source=src, note=c["cur"])
                OUT["funds"][(k, f["name"], q["q"])] = dict(M=M, acc=acc)
                fam_mine[q["q"]].append(dict(name=f["name"], nav=round(nav) if nav else None, mk={m: {sd: round(M["mk"][m][sd]) for sd in ("long", "short")}
                                                                                                  for m in M["mk"]},
                                             cur={c: round(v) for c, v in M["cur"]}))
        OUT["fam"][k] = fam_mine
        for fq in inst.get("family") or []:
            sub = f"{inst['label']}｜家級加總"
            mine = [x for x in fam_mine.get(fq["q"], []) if x["nav"]]
            C(CAT, "家級：基金數", fq["n_funds"], len(mine), subject=sub, period=fq["q"], inst=k)
            nav = sum(x["nav"] for x in mine)
            C(CAT, "家級：淨資產＝各基金相加", fq["nav"], nav, "usd0", subject=sub, period=fq["q"], inst=k)
            for m, lab in NP.MARKETS + NP.EXTRA:
                for side, zh in (("long", "多"), ("short", "空")):
                    v = sum(x["mk"][m][side] for x in mine)
                    C(CAT, f"家級：{lab}{zh}方名目＝各基金相加", fq["markets"][m][side], v, "usd0", subject=sub, period=fq["q"], inst=k)
                    C(CAT, f"家級：{lab}{zh}方占淨資產", fq["markets"][m][side + "_pct"], v / nav if nav else None, "frac", nd=4, subject=sub, period=fq["q"], inst=k)
            cur = collections.Counter()
            for x in mine:
                cur.update(x["cur"])
            cs = sorted(cur.items(), key=lambda kv: -abs(kv[1]))
            for i, c in enumerate(fq["currencies"][:5]):
                o = cs[i] if i < len(cs) else (None, None)
                C(CAT, f"家級：幣別淨曝險第 {i + 1} 名", c["cur"], o[0], subject=sub, period=fq["q"], inst=k)
                C(CAT, f"家級：幣別淨曝險第 {i + 1} 名金額", c["net"], o[1], "usd0", subject=sub, period=fq["q"], inst=k, note=c["cur"])
    log(f"[audit nport] 完成：{len(book.rows) - n0} 筆")
    return OUT
