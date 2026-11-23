"""「機構檔案」分頁的資料（2026-11-23）：10 家機構從 13F 算出來的投資習性與常客標的，加上 institutions.toml 的公開大事。

全部數字只來自 13F 的美股多頭部位（gfd/inst13f.py 解析的同一批快取申報），不是機構的整體投資習性。
只讀快取（data/raw/inst13f/、data/casestudy/knowledge.json），不連網。

每家機構：
  習性（逐年、年底比年底）：持股檔數、前 10 大集中度、檔數換手、市值換手、選擇權名目占比、產業粗分；
    連續持有年數（一檔股票連續出現在年度申報裡的年數）的中位數與分布。
    習性描述＝ HABIT_RULES 的固定門檻套在中位數上（網頁照抄規則），不是人工形容詞。
  常客標的：前 10 大出現次數最多的 10 檔、連續持有最久的 10 檔；每年最大的新進與出清。
  最新一季：快取裡最新一份 13F 的前 20 大、前 10 大 PUT／CALL（名目市值）；和前一份比的加碼／減碼／新進／出清前 8。
    「最新兩季」由 latest_two() 從 submissions 自動找（--refresh 之後自動換），不寫死日期。
  疑似換代碼：同一年（或同一季）一出一進、名稱正規化後相同（股數比 0.5～2）或同發行人前 6 碼（股數比 0.8～1.25）→
    標成「疑似換代碼，不算買賣」，不算進換手、新進、出清，持有年數接續計算。

輸出 data/inst13f/profiles.json（build.py 的延後載入鍵 profiles）。analysis.run 呼叫 build()：輸入（快取申報、知識檔、程式）沒變就不重算。
指令：python3 -m gfd.inst13f --profiles [--md]
"""
import collections
import datetime as dt
import gzip
import hashlib
import json
import pathlib
import re
import statistics

from . import inst13f as I

VERSION = "prof-1"
KNOW = I.ROOT / "data" / "casestudy" / "knowledge.json"
OUT_NAME = "profiles.json"
TOP_N, LONG_N, Q_TOP, Q_CHG, OPT_N = 10, 10, 20, 8, 10
NAME_TOL = (0.5, 2.0)        # 換代碼：名稱相同時股數比的範圍
ISSUER_TOL = (0.8, 1.25)     # 換代碼：只有發行人前 6 碼相同時股數比的範圍
MIN_PAIRS = 5                # 年底比年底的組數少於這個 → 標「樣本少」
RUN_BUCKETS = ((1, 1, "1 年"), (2, 2, "2 年"), (3, 4, "3～4 年"), (5, 9, "5～9 年"), (10, 99, "10 年以上"))

# 習性描述的門檻（寫死；網頁照抄 text）。值都是「年底申報」的逐年中位數。
HABIT_RULES = [
    dict(id="npos", label="持股檔數", text="持股檔數中位數 ≥ 1000 檔＝很分散；200～999＝分散；50～199＝中等；< 50＝集中持股。"),
    dict(id="top10", label="前 10 大集中度", text="前 10 大占股票部位市值的中位數 ≥ 60%＝集中；30%～60%＝中等；< 30%＝分散。"),
    dict(id="turn_n", label="檔數換手", text="檔數換手＝（新進檔數＋出清檔數）÷ 前一年檔數；中位數 ≥ 50%＝高換手；25%～50%＝中換手；< 25%＝低換手。"),
    dict(id="turn_v", label="市值換手", text="市值換手＝½ ×（每檔股數變化 × 每股市值的絕對值加總，新進算今年市值、出清算去年市值）÷ 兩年股票部位市值平均；100%＝全部換掉。門檻同檔數換手。"),
    dict(id="hold", label="連續持有年數", text="一檔股票連續出現在年度申報裡的年數（中間少一年就重算）；中位數 ≥ 5 年＝長抱；2～4 年＝中期；< 2 年＝短抱。"),
    dict(id="opt", label="選擇權", text="選擇權名目市值 ÷ 申報總市值的中位數 ≥ 20%＝大量用選擇權；5%～20%＝有用選擇權；> 0 但 < 5%＝少量；0＝沒有申報選擇權。"),
    dict(id="sector", label="產業傾向", text="逐年產業粗分（公司名稱關鍵字，不是正式分類）平均權重最高的產業；「未分類」平均 ≥ 40% 時加註產業判讀參考價值低。"),
]
LIMITS = [
    "這一頁的「習性」全部是 13F 美股多頭部位的習性：13F 只含美國上市股票、部分 ETF、可轉債與股票選擇權的多頭；看不到債券、外匯、期貨、交換、空單、槓桿與現金，也看不到海外股票。",
    "每年只看年底（第 4 季）那一份，是季末一天的快照、季末後 45 天才公布；一年裡面買了又賣掉的看不到，換手與持有年數都只是「年底對年底」的下限／粗估。",
    "量化與多經理人平台（Renaissance、Two Sigma、D. E. Shaw、Millennium、Citadel 等）換手很高，單季或單年的加減碼參考價值有限。",
    "選擇權列的市值是標的股票的名目價值，不是權利金，會放大 Citadel、Millennium 這類機構的申報總額；這裡的股票部位、前 10 大、換手都不含選擇權。",
    "CUSIP 換號（例：Exxon 改組成 ExxonMobil Holdings）會顯示成一出一進：同期一出一進、名稱相同或同發行人且股數相近的，標成「疑似換代碼，不算買賣」；"
    "股數差太多、或改名又換號的仍會被當成買賣，同發行人不同股別也可能被誤標。",
    "股票分割只靠申報本身判斷（沒有外部股價）：季對季要調整後每股市值比在 0.8～1.25 才當分割；被當成分割的列會標「已調整 N 倍分割」，仍可能誤判。",
    "產業是依公司名稱關鍵字粗分；ETF、可轉債與冷門名稱常落在「未分類」，未分類比例高的年份產業傾向不可靠。",
]


# ── 換代碼偵測 ──
_DROP = {"INC", "CORP", "CORPORATION", "CO", "COMPANY", "LTD", "PLC", "NEW", "DEL", "THE", "COM", "CL", "A", "B", "HLDGS", "HOLDINGS", "HLDG",
         "HOLDING", "LP", "LLC", "NV", "SA", "AG", "SHS", "ORD", "GROUP", "GRP", "INCORPORATED", "LIMITED", "N", "V"}


def norm_name(name):
    toks = re.sub(r"[^A-Z0-9 ]", " ", (name or "").upper().replace("&", " AND ")).split()
    return "".join(t for t in toks if t not in _DROP)


def recode_pairs(prev, cur):
    """prev／cur＝_stock() 的 {鍵: dict(name, value, shares)}（同一家機構相鄰兩期）。
    回傳 [dict(old, new, name_old, name_new, ratio, why)]：同期一出一進、疑似只是換 CUSIP。每個舊鍵、新鍵最多配一次（股數比最接近 1 的先配）。"""
    exits = [k for k in prev if k not in cur]
    news = [k for k in cur if k not in prev]
    # 只配「唯一」的：同一個正規化名稱（或同一個發行人前 6 碼）在前一期、這一期各只有一檔（ETF 信託名稱與發行人碼共用，例 ISHARES TR 有上百檔，不配）
    cnt = lambda d, f: collections.Counter(f(k, v) for k, v in d.items())   # noqa: E731
    nm0, nm1 = cnt(prev, lambda k, v: norm_name(v["name"])), cnt(cur, lambda k, v: norm_name(v["name"]))
    is0, is1 = cnt(prev, lambda k, v: k[:6]), cnt(cur, lambda k, v: k[:6])
    by_name, by_iss = {}, {}
    for n in news:          # 先依名稱與發行人分組：量化基金一年上千檔進出，兩兩比太慢
        nm = norm_name(cur[n]["name"])
        if nm:
            by_name.setdefault(nm, []).append(n)
        by_iss.setdefault(n[:6], []).append(n)
    cands = []
    for o in exits:
        po = prev[o]
        nm = norm_name(po["name"])
        for n in sorted(set(by_name.get(nm, []) if nm else []) | set(by_iss.get(o[:6], []))):
            pn = cur[n]
            if (":" in o) != (":" in n) or not (po["shares"] > 0 and pn["shares"] > 0):
                continue
            r = pn["shares"] / po["shares"]
            same_name = bool(nm) and nm == norm_name(pn["name"]) and nm0[nm] == 1 and nm1[nm] == 1
            same_iss = o[:6] == n[:6] and is0[o[:6]] == 1 and is1[n[:6]] == 1
            if same_name and NAME_TOL[0] <= r <= NAME_TOL[1]:
                why = "名稱相同"
            elif same_iss and ISSUER_TOL[0] <= r <= ISSUER_TOL[1]:
                why = "同發行人（CUSIP 前 6 碼）"
            else:
                continue
            cands.append((abs(r - 1), o, n, r, why))
    out, used_o, used_n = [], set(), set()
    for _, o, n, r, why in sorted(cands):
        if o in used_o or n in used_n:
            continue
        used_o.add(o)
        used_n.add(n)
        out.append(dict(old=o, new=n, name_old=prev[o]["name"], name_new=cur[n]["name"], cusip_old=prev[o].get("cusip", o), cusip_new=cur[n].get("cusip", n),
                        ratio=r, value=cur[n]["value"], why=why))
    return sorted(out, key=lambda p: (-p["value"], p["new"]))


def turnover(prev, cur, diffs, pairs):
    """檔數換手與市值換手（換代碼的一出一進不算）。回傳 dict(n_new, n_exit, turn_n, turn_v)。"""
    skip = {p["old"] for p in pairs} | {p["new"] for p in pairs}
    d = [x for x in diffs if x["key"] not in skip]
    n_new = sum(x["kind"] == "new" for x in d)
    n_exit = sum(x["kind"] == "exit" for x in d)
    eq0, eq1 = sum(v["value"] for v in prev.values()), sum(v["value"] for v in cur.values())
    gross = sum(abs(x["delta"]) for x in d)
    return dict(n_new=n_new, n_exit=n_exit, turn_n=(n_new + n_exit) / len(prev) if prev else None,
                turn_v=0.5 * gross / ((eq0 + eq1) / 2) if eq0 + eq1 > 0 else None)


def holding_runs(stock_by_year, pairs_by_year):
    """{年: 股票部位 dict}＋{年: 換代碼配對}（只有和前一年相鄰的年份有）→ (每檔的 cid 對照 {年: {鍵: cid}}, runs {cid: [年...]})。
    一檔股票連續出現在年度申報裡就接續；那一年機構沒有可用的申報（年份中斷）就重新起算；換代碼配對的新鍵接續舊鍵。"""
    cid, runs = {}, {}
    years = sorted(stock_by_year)
    for y in years:
        cur, m = stock_by_year[y], {}
        prev = cid.get(y - 1)
        link = {p["new"]: p["old"] for p in pairs_by_year.get(y, [])}
        for k in sorted(cur):
            if prev is not None and k in prev:
                c = prev[k]
            elif prev is not None and k in link and link[k] in prev:
                c = prev[link[k]]
            else:
                c = f"{k}@{y}"
            m[k] = c
            runs.setdefault(c, []).append(y)
        cid[y] = m
    return cid, runs


def _med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def describe(m):
    """習性中位數 → [dict(id, label, text)]（HABIT_RULES 的固定門檻）。"""
    out = []
    pct = lambda v: f"{100 * v:.1f}%" if 0 < abs(v) < 0.01 else f"{100 * v:.0f}%"   # noqa: E731
    v = m.get("npos")
    if v is not None:
        t = "很分散" if v >= 1000 else "分散" if v >= 200 else "中等" if v >= 50 else "集中持股"
        out.append(dict(id="npos", label=t, text=f"{t}：持股檔數中位數 {v:,.0f} 檔"))
    v = m.get("top10")
    if v is not None:
        t = "集中" if v >= 0.6 else "中等集中" if v >= 0.3 else "分散"
        out.append(dict(id="top10", label=t, text=f"{t}：前 10 大占股票部位 {pct(v)}（中位數）"))
    v = m.get("turn_n")
    if v is not None:
        t = "高換手" if v >= 0.5 else "中換手" if v >= 0.25 else "低換手"
        out.append(dict(id="turn_n", label=t, text=f"{t}：每年約 {round(10 * v):.0f} 成持股（以檔數計）換掉（中位數 {pct(v)}）" if v < 1
                        else f"{t}：每年新進加出清的檔數比前一年的持股檔數還多（中位數 {pct(v)}）"))
    v = m.get("turn_v")
    if v is not None:
        t = "高換手" if v >= 0.5 else "中換手" if v >= 0.25 else "低換手"
        out.append(dict(id="turn_v", label=t, text=f"以市值計{t}：每年約 {pct(v)} 的部位換手（中位數）"))
    v = m.get("hold")
    if v is not None:
        t = "長抱" if v >= 5 else "中期持有" if v >= 2 else "短抱"
        one = m.get("hold_one")
        out.append(dict(id="hold", label=t, text=f"{t}：連續持有年數中位數 {v:g} 年" + (f"，{pct(one)} 的持股只出現 1 年" if one is not None else "")))
    v = m.get("opt")
    if v is not None:
        t = "大量用選擇權" if v >= 0.2 else "有用選擇權" if v >= 0.05 else "少量選擇權" if v > 0 else "沒有申報選擇權"
        out.append(dict(id="opt", label=t, text=f"{t}：選擇權名目占申報總市值 {pct(v)}（中位數）" if v > 0 else f"{t}（中位數 0）"))
    s = m.get("sector")
    if s:
        warn = m.get("unc") is not None and m["unc"] >= 0.4
        out.append(dict(id="sector", label=s, text=f"產業傾向：{s}（平均權重 {pct(m['sector_w'])}）" + (f"；未分類平均 {pct(m['unc'])}，產業判讀參考價值低" if warn else "")))
    return out


def _cid_name(runs_names, c):
    return runs_names.get(c, c)


def profile_inst(Isite, stock, diffs, know=None):
    """一家機構：Isite＝site.json 的 institutions[]；stock＝{年: 股票部位}；diffs＝{年: diff_year 結果（和前一年相鄰才有）}。"""
    ys = {s["year"]: s for s in Isite["years"]}
    years = sorted(y for y in ys if y in stock)
    pairs = {y: recode_pairs(stock[y - 1], stock[y]) for y in years if y in diffs and y - 1 in stock}
    cid, runs = holding_runs({y: stock[y] for y in years}, pairs)
    rows = []
    for y in years:
        s = ys[y]
        r = dict(year=y, report=s["report"], not_q4=s["not_q4"], n_pos=s["n_pos"], top10=s["top10_weight"], equity=s["equity"], total=s["total"],
                 opt=(s["options"] / s["total"]) if s["total"] else None,
                 sectors={x["sector"]: round(x["weight"], 4) for x in s["sectors"] if x["weight"] is not None})
        if y in pairs:
            t = turnover(stock[y - 1], stock[y], diffs[y], pairs[y])
            skip = {p["old"] for p in pairs[y]} | {p["new"] for p in pairs[y]}
            dd = [x for x in diffs[y] if x["key"] not in skip]
            bn = max((x for x in dd if x["kind"] == "new"), key=lambda x: (x["value"], x["key"]), default=None)
            be = max((x for x in dd if x["kind"] == "exit"), key=lambda x: (x["prev_value"], x["key"]), default=None)
            r.update(t, vs=y - 1, pq4=ys[y - 1]["not_q4"], recode=[dict(old=p["name_old"], new=p["name_new"], cusip_old=p["cusip_old"], cusip_new=p["cusip_new"],
                                                                        ratio=round(p["ratio"], 3), value=p["value"], why=p["why"]) for p in pairs[y]],
                     big_new=dict(name=bn["name"], cusip=bn["cusip"], value=bn["value"]) if bn else None,
                     big_exit=dict(name=be["name"], cusip=be["cusip"], value=be["prev_value"]) if be else None)
        rows.append(r)
    q4 = [r for r in rows if not r["not_q4"]]
    q4p = [r for r in q4 if "turn_n" in r and not r["pq4"]]
    lens = [len(v) for v in runs.values()]
    last = years[-1] if years else None
    # 名稱：每個 cid 用最後一年的名稱
    cname, clast = {}, {}
    for y in years:
        for k, c in cid[y].items():
            cname[c], clast[c] = stock[y][k]["name"], (y, stock[y][k]["value"], stock[y][k].get("cusip", k))
    # 產業平均（年底申報）
    secs = {}
    for r in q4:
        for k, v in r["sectors"].items():
            secs[k] = secs.get(k, 0.0) + v
    secs = {k: v / len(q4) for k, v in secs.items()} if q4 else {}
    cls = {k: v for k, v in secs.items() if k != "未分類"}
    top_sec = max(cls.items(), key=lambda kv: (kv[1], -I.SECTORS.index(kv[0])), default=(None, None))
    eq_last = sum(v["value"] for v in stock[last].values()) if last else 0
    long5 = sum(stock[last][k]["value"] for k, c in cid[last].items() if len(runs[c]) >= 5) / eq_last if last and eq_last else None
    med = dict(npos=_med([r["n_pos"] for r in q4]), top10=_med([r["top10"] for r in q4]), turn_n=_med([r["turn_n"] for r in q4p]),
               turn_v=_med([r["turn_v"] for r in q4p]), hold=_med(lens), hold_one=(sum(x == 1 for x in lens) / len(lens)) if lens else None,
               opt=_med([r["opt"] for r in q4]), sector=top_sec[0], sector_w=top_sec[1], unc=secs.get("未分類"), long5=long5,
               n_years=len(q4), n_pairs=len(q4p), n_runs=len(lens))
    dist = [dict(label=lab, n=sum(a <= x <= b for x in lens)) for a, b, lab in RUN_BUCKETS]
    # 常客標的：前 10 大出現次數（以 cid 計，換代碼接續）
    hits = {}
    for y in years:
        for t in ys[y]["top10"]:
            k8 = t["cusip"][:8]
            k = k8 if k8 in cid[y] else (k8 + ":PRN" if k8 + ":PRN" in cid[y] else None)
            c = cid[y][k] if k else f"{k8}@top{y}"
            h = hits.setdefault(c, dict(name=t["name"], n=0, years=[], w=0.0))
            h["n"] += 1
            h["years"].append(y)
            h["w"] += t["weight"] or 0.0
            h["name"] = cname.get(c, t["name"])
    regulars = sorted(hits.items(), key=lambda kv: (-kv[1]["n"], -kv[1]["w"], kv[0]))[:TOP_N]
    longest = sorted(runs.items(), key=lambda kv: (-len(kv[1]), -clast[kv[0]][1], kv[0]))[:LONG_N]
    return dict(
        key=Isite["key"], label=Isite["label"], style=Isite.get("style"), first=years[0] if years else None, last=last,
        years=rows, med=med, habits=describe(med), small=med["n_pairs"] < MIN_PAIRS, runs_dist=dist,
        regulars=[dict(name=v["name"], n=v["n"], first=min(v["years"]), last=max(v["years"]), avg_w=v["w"] / v["n"], cusip=clast.get(c, (None, None, None))[2]) for c, v in regulars],
        longest=[dict(name=cname[c], years=len(v), first=v[0], last=v[-1], ongoing=v[-1] == last, left_cens=v[0] == years[0], value=clast[c][1] if clast[c][0] == last else None,
                      cusip=clast[c][2]) for c, v in longest],
        know=know)


# ── 最新兩季 ──
def latest_two(inst, raw, cached_only=True):
    """一家機構所有 CIK 的 13F-HR（不取 /A；同一期間取最早申報）→ 最新兩個申報期間 [較舊, 較新]（cached_only＝只看快取裡有的申報）。"""
    by = {}
    for cik, _ in inst["ciks"]:
        _, fl = I.load_filings(raw, cik)
        for r in fl:
            if r["form"] != "13F-HR" or not re.match(r"^\d{4}-\d{2}-\d{2}$", r["report"]):
                continue
            if cached_only and not I._filing_path(raw, r["cik"], r["acc"]).exists():
                continue
            cur = by.get(r["report"])
            if cur is None or (r["filed"], r["cik"]) < (cur["filed"], cur["cik"]):
                by[r["report"]] = r
    return [by[k] for k in sorted(by)[-2:]]


def _qgap(a, b):
    (y0, m0), (y1, m1) = (int(a[:4]), int(a[5:7])), (int(b[:4]), int(b[5:7]))
    return ((y1 - y0) * 12 + m1 - m0) // 3


def _parse_stock(raw, r, known):
    text = gzip.decompress(I._filing_path(raw, r["cik"], r["acc"]).read_bytes()).decode("utf-8", "replace")
    p = I.parse_filing(text, r["filed"], known)
    if not p["ok"]:
        raise ValueError(p["why"])
    return I.positions(p["rows"]), p


def quarters(raw, known, log=print):
    """每家機構最新兩季：{key: dict(...)}（前 20 大、PUT／CALL 前 10、季對季變化）。"""
    got = {}
    for inst in I.INSTITUTIONS:
        two = latest_two(inst, raw)
        if not two:
            continue
        try:
            parsed = [_parse_stock(raw, r, known) for r in two]
        except (ValueError, I.ET.ParseError) as e:
            log(f"[profiles] {inst['label']} 最新一季解析失敗，略過：{e}")
            continue
        got[inst["key"]] = (two, parsed)
    groups = {}
    for k, (two, parsed) in got.items():
        if len(two) == 2:
            groups.setdefault((two[0]["report"], two[1]["report"]), []).append(k)
    ks_by = {}
    for pair, keys in groups.items():
        ks_by[pair] = I.split_factors({k: I._stock(got[k][1][0][0]) for k in keys}, {k: I._stock(got[k][1][1][0]) for k in keys})
    out = {}
    for k, (two, parsed) in got.items():
        pos, p = parsed[-1]
        st = I._stock(pos)
        eq = sum(v["value"] for v in st.values())
        top = sorted(st.items(), key=lambda kv: (-kv[1]["value"], kv[0]))[:Q_TOP]
        opts = {kind: sorted(((kk, v) for kk, v in pos.items() if kk[1] == kind and v["value"] > 0), key=lambda kv: (-kv[1]["value"], kv[0]))
                for kind in ("PUT", "CALL")}
        q = dict(report=two[-1]["report"], filed=two[-1]["filed"], acc=two[-1]["acc"], total=p["sum_total"], equity=eq, n_pos=len(st),
                 top=[dict(name=v["name"], cusip=v["cusip"], value=v["value"], weight=v["value"] / eq if eq else None, sector=I.sector_of(v["name"], v["cls"]),
                           prn=kk.endswith(":PRN")) for kk, v in top],
                 opt_total={kind: sum(v["value"] for _, v in opts[kind]) for kind in opts}, opt_n={kind: len(opts[kind]) for kind in opts},
                 opts={kind: [dict(name=v["name"], cusip=v["cusip"], value=v["value"], shares=v["shares"]) for _, v in opts[kind][:OPT_N]] for kind in opts})
        if len(two) == 2:
            prev = I._stock(parsed[0][0])
            ks, r_med = ks_by[(two[0]["report"], two[1]["report"])]
            diffs = qfix_splits(I.diff_year(prev, st, ks, r_med), prev, st, r_med)
            pairs = recode_pairs(prev, st)
            skip = {x["old"] for x in pairs} | {x["new"] for x in pairs}
            d = [x for x in diffs if x["key"] not in skip]
            pick = lambda kind, key: [I._brief(x) for x in sorted((x for x in d if x["kind"] == kind), key=lambda x: (key(x), x["key"]))[:Q_CHG]]  # noqa: E731
            q.update(prev_report=two[0]["report"], prev_filed=two[0]["filed"], prev_acc=two[0]["acc"], gap=_qgap(two[0]["report"], two[1]["report"]),
                     n_groups=len(groups[(two[0]["report"], two[1]["report"])]),
                     add=pick("add", lambda x: -x["delta"]), cut=pick("cut", lambda x: x["delta"]),
                     new=pick("new", lambda x: -x["value"]), exit=pick("exit", lambda x: -x["prev_value"]),
                     counts={kind: sum(x["kind"] == kind for x in d) for kind in ("add", "cut", "new", "exit", "hold")},
                     recode=[dict(old=x["name_old"], new=x["name_new"], cusip_old=x["cusip_old"], cusip_new=x["cusip_new"], ratio=round(x["ratio"], 3),
                                  value=x["value"], why=x["why"]) for x in pairs])
        out[k] = q
    return out


Q_SPLIT_BAND = (0.8, 1.25)   # 季對季：分割調整後的每股市值比（r×k）要落在這裡才算分割（年度口徑是 0.3～3，一季的股價變動小，太寬會把真加碼當分割）


def qfix_splits(diffs, prev, cur, r_med):
    """季對季用：diff_year 判成分割、但調整後每股市值比 r×k 不在 Q_SPLIT_BAND 的，改回不算分割重算（2026-11-23 抽查 Bridgewater
    應用材料 Q2→Q3 股數 1.93 倍、每股市值 0.71 倍，年度口徑會當成 2 倍分割，不算加碼）。"""
    out = []
    for d in diffs:
        k = d["split"]
        r = r_med.get(d["key"])
        if k != 1.0 and d["kind"] not in ("new", "exit") and not (r is not None and Q_SPLIT_BAND[0] <= r * k <= Q_SPLIT_BAND[1]):
            p, v = prev[d["key"]], cur[d["key"]]
            s = v["shares"] / p["shares"]
            d = dict(d, split=1.0, ratio=s, delta=(v["shares"] - p["shares"]) * (v["value"] / v["shares"]),
                     kind="add" if s >= 1 + I.ADD_MIN else "cut" if s <= 1 - I.ADD_MIN else "hold")
        out.append(d)
    return out


def load_know(path=KNOW):
    """data/casestudy/knowledge.json 的 institutions 段（csknow.build 驗證過的 institutions.toml）；沒有就 None。"""
    p = pathlib.Path(path)
    if not p.exists():
        return None
    return (json.loads(p.read_text(encoding="utf-8")) or {}).get("institutions")


def payload(site, keep, raw=I.RAW, know=None, log=print):
    """site＝inst13f.analyze() 的結果；keep＝analyze(keep=...) 收集的 stock／diffs／known。"""
    K = know or {}
    kby = {x["key"]: x for x in K.get("institutions") or []}
    pend = K.get("pending") or []
    Q = quarters(raw, keep["known"], log=log)
    insts = []
    for Isite in site["institutions"]:
        k = Isite["key"]
        stock = {y: keep["stock"][(k, y)] for (kk, y) in keep["stock"] if kk == k}
        diffs = {y: keep["diffs"][(k, y)] for (kk, y) in keep["diffs"] if kk == k}
        x = kby.get(k)
        kn = None if x is None else dict(kind=x["kind"], markets=x["markets"], leverage=x["leverage"], thirteenf=x["thirteenf"], events=x["events"],
                                         pending=[p for p in pend if p.get("inst") == k])
        P = profile_inst(Isite, stock, diffs, kn)
        P["quarter"] = Q.get(k)
        P["coverage"] = dict(have=sum(c["status"] == "有" for c in Isite["coverage"]), skipped=[dict(year=c["year"], why=c["why"]) for c in Isite["coverage"] if c["status"] != "有"])
        insts.append(P)
    return dict(version=VERSION, built=dt.date.today().isoformat(), limits=LIMITS, rules=HABIT_RULES, i13_limits=I.LIMITS,
                recode_rule=f"同期一出一進：名稱正規化後相同且股數比 {NAME_TOL[0]}～{NAME_TOL[1]}，或 CUSIP 前 6 碼（發行人）相同且股數比 {ISSUER_TOL[0]}～{ISSUER_TOL[1]}；"
                            "該名稱（或發行人碼）在前後兩期都只有這一檔才配（ETF 信託多檔共用名稱，不配）。",
                min_pairs=MIN_PAIRS, markets=K.get("markets"), levels=K.get("levels"), know_note=K.get("note"), sec_13f=K.get("sec_13f"),
                know_file=K.get("file"), institutions=insts)


def compute(raw=I.RAW, know_path=KNOW, log=print):
    keep = {}
    site = I.analyze(raw, write=False, log=lambda *a: None, keep=keep)
    return payload(site, keep, raw, load_know(know_path), log=log), site


def write(P, out=I.OUT):
    out.mkdir(parents=True, exist_ok=True)
    I._atomic(out / OUT_NAME, json.dumps(P, ensure_ascii=False, separators=(",", ":")))


def fingerprint(raw=I.RAW, know_path=KNOW):
    """輸入的指紋：快取申報與 submissions（路徑、大小、修改時間）、知識檔機構段、兩支程式的內容。"""
    h = hashlib.sha256(VERSION.encode())
    for sub in ("filings", "submissions"):
        d = pathlib.Path(raw) / sub
        for f in sorted(d.rglob("*")) if d.exists() else []:
            if f.is_file():
                st = f.stat()
                h.update(f"{f.relative_to(raw)}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    K = load_know(know_path)
    h.update(json.dumps(K, ensure_ascii=False, sort_keys=True).encode())
    for src in (pathlib.Path(I.__file__), pathlib.Path(__file__)):
        h.update(src.read_bytes())
    return h.hexdigest()[:16]


def build(log=print, raw=I.RAW, out=I.OUT, know_path=KNOW, force=False):
    """analysis.run 呼叫：輸入沒變就不重算（約 40 秒）；失敗由呼叫端記 SOFT_FAILS（網頁沿用上一次的檔）。"""
    fp = fingerprint(raw, know_path)
    stamp = pathlib.Path(out) / "profiles.fingerprint"
    if not force and stamp.exists() and (pathlib.Path(out) / OUT_NAME).exists() and stamp.read_text().strip() == fp:
        log("[profiles] 輸入沒變（快取申報、知識檔、程式），沿用 data/inst13f/profiles.json")
        return None
    P, _ = compute(raw, know_path, log=log)
    write(P, pathlib.Path(out))
    I._atomic(stamp, fp + "\n")
    log(f"[profiles] 機構檔案 {len(P['institutions'])} 家（最新一季：{sum(1 for x in P['institutions'] if x['quarter'])} 家）→ {pathlib.Path(out) / OUT_NAME}")
    return P


# ── Markdown ──
def _usd(v):
    return I._fmt_usd(v) if v is not None else "—"


def _pct(v, d=0):
    return "—" if v is None else f"{100 * v:.{d}f}%"


def markdown(P):
    L = ["# 機構檔案：10 家機構的投資習性與標的（13F 美股多頭部位）", "", f"資料版本 {P['version']}、產出 {P['built']}。", "", "## 先看限制", ""]
    L += [f"- {t}" for t in P["limits"]]
    L += ["", "## 習性摘要（每家一列）", ""]
    L += I._md_table(["機構", "年份", "持股檔數（中位數）", "前 10 大", "檔數換手", "市值換手", "持有年數中位數", "選擇權占比", "產業重心", "備註"],
                     [[x["label"], f"{x['first']}～{x['last']}（年底 {x['med']['n_years']} 年）", f"{x['med']['npos']:,.0f}" if x["med"]["npos"] is not None else "—",
                       _pct(x["med"]["top10"]), _pct(x["med"]["turn_n"]), _pct(x["med"]["turn_v"]), f"{x['med']['hold']:g} 年" if x["med"]["hold"] is not None else "—",
                       _pct(x["med"]["opt"], 1), x["med"]["sector"] or "—", f"樣本少（{x['med']['n_pairs']} 組年對年）" if x["small"] else ""] for x in P["institutions"]])
    L += ["", "## 描述規則（門檻寫死）", ""] + [f"- {r['label']}：{r['text']}" for r in P["rules"]] + [f"- 疑似換代碼：{P['recode_rule']}"]
    for x in P["institutions"]:
        L += ["", f"## {x['label']}", ""]
        kn = x.get("know")
        if kn:
            L += [f"- 策略類型：{kn['kind']['text']}", f"- 13F：{kn['thirteenf']}"]
        L += [f"- {h['text']}" for h in x["habits"]]
        if x["small"]:
            L.append(f"- 樣本少：只有 {x['med']['n_pairs']} 組年底比年底")
        L += ["", "逐年（年底申報；非第 4 季標 *）：", ""]
        L += I._md_table(["年", "檔數", "前 10 大", "檔數換手", "市值換手", "選擇權占比", "疑似換代碼", "最大新進", "最大出清"],
                         [[f"{r['year']}{'*' if r['not_q4'] else ''}", r["n_pos"], _pct(r["top10"]), _pct(r.get("turn_n")), _pct(r.get("turn_v")), _pct(r["opt"], 1),
                           len(r.get("recode") or []) or "", f"{r['big_new']['name']} {_usd(r['big_new']['value'])}" if r.get("big_new") else "—",
                           f"{r['big_exit']['name']} {_usd(r['big_exit']['value'])}" if r.get("big_exit") else "—"] for r in x["years"]])
        L += ["", "常客標的（前 10 大出現次數）：", ""]
        L += I._md_table(["標的", "次數", "年份", "平均權重"], [[t["name"], t["n"], f"{t['first']}～{t['last']}", _pct(t["avg_w"], 1)] for t in x["regulars"]])
        L += ["", "持有最久（連續年數）：", ""]
        L += I._md_table(["標的", "連續年數", "年份", "現在還有"], [[t["name"], t["years"], f"{t['first']}～{t['last']}", "是" if t["ongoing"] else ""] for t in x["longest"]])
        q = x.get("quarter")
        if q:
            L += ["", f"最新一季（{q['report']}，申報 {q['filed']}）前 10 大：", ""]
            L += I._md_table(["名次", "標的", "市值", "權重", "產業"], [[i + 1, t["name"], _usd(t["value"]), _pct(t["weight"], 1), t["sector"]] for i, t in enumerate(q["top"][:10])])
            if q.get("prev_report"):
                L += ["", f"和上一份（{q['prev_report']}{'，相隔 ' + str(q['gap']) + ' 季' if q['gap'] != 1 else ''}）比：", ""]
                for kind, zh in (("add", "加碼"), ("cut", "減碼"), ("new", "新進"), ("exit", "出清")):
                    L.append(f"- {zh}（共 {q['counts'][kind]} 檔）：" + ("、".join(f"{t['name']} {'+' if t['delta'] >= 0 else '−'}{_usd(abs(t['delta']))}" for t in q[kind][:5]) or "—"))
                if q["recode"]:
                    L.append("- 疑似換代碼，不算買賣：" + "、".join(f"{p['old']} → {p['new']}" for p in q["recode"]))
            for kind in ("PUT", "CALL"):
                if q["opts"][kind]:
                    L.append(f"- {kind} 前 5（名目）：" + "、".join(f"{t['name']} {_usd(t['value'])}" for t in q["opts"][kind][:5]) + ("（PUT 不一定是看空，可能是避險）" if kind == "PUT" else ""))
        if kn and kn["events"]:
            L += ["", "公開大事：", ""] + [f"- {e['year']}：{e['text']}（出處等級 {e.get('source_quality') or 'UNVERIFIED'}{'，' + e['url'] if e.get('url') else ''}）" for e in kn["events"]]
    return "\n".join(L)


# ── 自我測試（由 inst13f._selftest 呼叫） ──
def selftest(check):
    S = lambda name, v, sh, cus=None: dict(name=name, cls="", value=v, shares=sh, cusip=cus or "")   # noqa: E731
    # 換代碼：名稱相同（Exxon 型）、同發行人；不像的不算
    prev = {"30231G10": S("EXXON MOBIL CORP", 100e6, 1e6), "11111111": S("ALPHA INC", 50e6, 1e6), "22222210": S("BETA CORP", 10e6, 1e5),
            "33333333": S("GAMMA CO", 20e6, 2e5)}
    cur = {"30233Q10": S("EXXONMOBIL HOLDINGS CORP", 130e6, 1.3e6), "22222299": S("BETA CORP NEW", 12e6, 1.1e5), "44444444": S("DELTA INC", 20e6, 2e5),
           "11111199": S("OMEGA INC", 40e6, 1e6)}
    pr = recode_pairs(prev, cur)
    got = {(p["old"], p["new"]) for p in pr}
    check(got == {("30231G10", "30233Q10"), ("22222210", "22222299"), ("11111111", "11111199")} and norm_name("EXXON MOBIL CORP") == norm_name("ExxonMobil Holdings Corp"),
          f"換代碼偵測：名稱相同（Exxon）、同名＋同發行人、同發行人股數相近；名稱不同又不同發行人的不算 {sorted(got)}")
    e0 = {"46428710": S("ISHARES TR", 10e6, 1e5), "46428720": S("ISHARES TR", 10e6, 1e5)}
    e1 = {"46428730": S("ISHARES TR", 10e6, 1e5), "46428740": S("ISHARES TR", 10e6, 1e5)}
    check(recode_pairs(e0, e1) == [], "ETF 信託多檔共用名稱與發行人碼：不配成換代碼")
    cur2 = dict(cur, **{"11111199": S("OMEGA INC", 40e6, 3e6)})
    check(("11111111", "11111199") not in {(p["old"], p["new"]) for p in recode_pairs(prev, cur2)}, "同發行人但股數差 3 倍：不算換代碼")
    # 換手：3 檔 → 新進 1、出清 1（換代碼不算）
    A0 = {"AAA": S("A", 100e6, 1e6), "BBB": S("B", 50e6, 1e6), "CCC": S("C", 30e6, 1e6), "XOM0": S("EXXON MOBIL CORP", 20e6, 1e5)}
    A1 = {"AAA": S("A", 100e6, 1e6), "BBB": S("B", 100e6, 2e6), "DDD": S("D", 40e6, 1e6), "XOM1": S("EXXONMOBIL HOLDINGS CORP", 20e6, 1e5)}
    d = I.diff_year(A0, A1, {}, {})
    pr = recode_pairs(A0, A1)
    t = turnover(A0, A1, d, pr)
    # 市值換手：BBB +1e6 股 × 50 = 50e6、DDD 新進 40e6、CCC 出清 30e6 → ½ × 120e6 ÷ ((200e6 + 260e6)/2) = 60/230
    check(len(pr) == 1 and t["n_new"] == 1 and t["n_exit"] == 1 and abs(t["turn_n"] - 2 / 4) < 1e-12 and abs(t["turn_v"] - 60 / 230) < 1e-12,
          f"換手：檔數 (1+1)/4、市值 ½×Σ|變化|÷平均，換代碼的一出一進不算 {t}")
    # 連續持有年數：AAA 2010–2013 連續；BBB 2010、2012（中斷）；XOM 換代碼接續；2015 年機構沒有申報 → 2016 重新起算
    sy = {2010: {"AAA": 1, "BBB": 1, "XOM0": 1}, 2011: {"AAA": 1, "XOM1": 1}, 2012: {"AAA": 1, "BBB": 1, "XOM1": 1}, 2013: {"AAA": 1}, 2014: {"AAA": 1}, 2016: {"AAA": 1}}
    cid, runs = holding_runs(sy, {2011: [dict(old="XOM0", new="XOM1")]})
    L = sorted(len(v) for v in runs.values())
    check(len(runs[cid[2014]["AAA"]]) == 5 and len(runs[cid[2016]["AAA"]]) == 1 and len(runs[cid[2012]["XOM1"]]) == 3 and L == [1, 1, 1, 3, 5],
          f"連續持有年數：連續就接續、中間缺一年重算、換代碼接續 {L}")
    # 描述規則
    hb = {x["id"]: x for x in describe(dict(npos=1500, top10=0.2, turn_n=0.62, turn_v=0.3, hold=1, hold_one=0.55, opt=0.25, sector="科技", sector_w=0.3, unc=0.45))}
    check(hb["npos"]["label"] == "很分散" and hb["top10"]["label"] == "分散" and "約 6 成" in hb["turn_n"]["text"] and hb["turn_v"]["label"] == "中換手"
          and hb["hold"]["label"] == "短抱" and hb["opt"]["label"] == "大量用選擇權" and "參考價值低" in hb["sector"]["text"], "習性描述照固定門檻")
    hb = {x["id"]: x for x in describe(dict(npos=40, top10=0.7, turn_n=0.1, turn_v=0.1, hold=6, opt=0.0, sector="能源", sector_w=0.5, unc=0.1))}
    check(hb["npos"]["label"] == "集中持股" and hb["top10"]["label"] == "集中" and hb["turn_n"]["label"] == "低換手" and hb["hold"]["label"] == "長抱"
          and hb["opt"]["label"] == "沒有申報選擇權" and "參考價值低" not in hb["sector"]["text"], "習性描述：另一端的門檻")
    q0, q1 = {"AAA": S("A", 72e6, 1e5)}, {"AAA": S("A", 102e6, 2e5)}
    fx = qfix_splits(I.diff_year(q0, q1, {"AAA": 2}, {"AAA": 0.71}), q0, q1, {"AAA": 0.71})[0]
    ok2 = qfix_splits(I.diff_year(q0, q1, {"AAA": 2}, {"AAA": 0.5}), q0, q1, {"AAA": 0.5})[0]
    check(fx["kind"] == "add" and fx["split"] == 1.0 and abs(fx["delta"] - 1e5 * 510) < 1e-6 and ok2["split"] == 2,
          "季對季分割要調整後每股市值比 0.8～1.25（股數 2 倍、股價 0.71 倍＝加碼，不是分割）")
    check(_qgap("2026-06-30", "2026-09-30") == 1 and _qgap("2025-12-31", "2026-06-30") == 2, "季距")
