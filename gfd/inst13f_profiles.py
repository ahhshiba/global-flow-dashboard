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

VERSION = "prof-3"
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
    dict(id="sector", label="產業傾向", text="逐年產業（SEC SIC 代碼；對不到的用公司名稱關鍵字）平均權重最高的產業（不含 ETF／基金）；「未分類」平均 ≥ 40% 時加註產業判讀參考價值低。"),
]
LIMITS = [   # 分割表筆數由程式帶入（見最後一行）
    "這一頁的「習性」全部是 13F 美股多頭部位的習性：13F 只含美國上市股票、部分 ETF、可轉債與股票選擇權的多頭；看不到債券、外匯、期貨、交換、空單、槓桿與現金，也看不到海外股票。",
    "每年只看年底（第 4 季）那一份，是季末一天的快照、季末後 45 天才公布；一年裡面買了又賣掉的看不到，換手與持有年數都只是「年底對年底」的下限／粗估。",
    "量化與多經理人平台（Renaissance、Two Sigma、D. E. Shaw、Millennium、Citadel 等）換手很高，單季或單年的加減碼參考價值有限。",
    "選擇權列的市值是標的股票的名目價值，不是權利金，會放大 Citadel、Millennium 這類機構的申報總額；這裡的股票部位、前 10 大、換手都不含選擇權。",
    "CUSIP 換號（例：Exxon 改組成 ExxonMobil Holdings）會顯示成一出一進：同期一出一進、名稱相同或同發行人且股數相近的，標成「疑似換代碼，不算買賣」；"
    "股數差太多、或改名又換號的仍會被當成買賣；同發行人不同股別、同一信託的不同 ETF 也可能被配成換代碼。",
    "股票分割：已知分割表（寫死、附出處）內的股票照表調整倍數；表上那年沒有分割但每股市值腰斬（≤ 0.6 倍）的標「分割不確定」。"
    "表外的股票不調整倍數，只有多數持有者股數比集中在同一個常見倍數、而且價格與市值像分割時才標「分割不確定」；不確定的不算買賣、不進換手。被當成分割的列會標「已調整 N 倍分割」。",
    f"分割表是人工查證的 {sum(1 for e in I.SPLIT_TABLE if e[3] != 1)} 筆；表外偶有漏列，會造成個別年份加減碼金額偏大。",
    I.LIMITS[-1].split("對不到 SIC")[0],
    "比重變化＝主動買賣＋股價漲跌：主動買賣用年底對年底的股數變化算，一年裡面買了又賣掉的看不到；出清的股票假設年底股價不變（不知道它出清後的股價）。",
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
        src = collections.Counter()
        eq_y = sum(v["value"] for v in stock[y].values()) or 1.0
        n_single = 0
        for k, v in stock[y].items():
            sct, how, _ = I.CLASSIFIER.source(v["name"], v.get("cls", ""), v.get("cusip") or k) if I.CLASSIFIER is not None else (I.sector_of(v["name"], v.get("cls", "")), "keyword", None)
            src[how] += v["value"] / eq_y
            n_single += sct != "ETF／基金"
        r = dict(year=y, report=s["report"], not_q4=s["not_q4"], n_pos=s["n_pos"], top10=s["top10_weight"], equity=s["equity"], total=s["total"],
                 opt=(s["options"] / s["total"]) if s["total"] else None,
                 sectors={x["sector"]: round(x["weight"], 4) for x in s["sectors"] if x["weight"] is not None},
                 n_single=n_single, confidential=bool(s.get("confidential")), src={k: round(v, 4) for k, v in sorted(src.items())})
        if y in pairs:
            t = turnover(stock[y - 1], stock[y], diffs[y], pairs[y])
            skip = {p["old"] for p in pairs[y]} | {p["new"] for p in pairs[y]}
            dd = [x for x in diffs[y] if x["key"] not in skip]
            bn = max((x for x in dd if x["kind"] == "new"), key=lambda x: (x["value"], x["key"]), default=None)
            be = max((x for x in dd if x["kind"] == "exit"), key=lambda x: (x["prev_value"], x["key"]), default=None)
            D = decompose(stock[y - 1], stock[y], diffs[y], skip)
            r["decomp"] = dict(sectors={k: {kk: (round(vv, 5) if isinstance(vv, float) and kk != "flow" else vv) for kk, vv in v.items()} for k, v in D["sectors"].items()},
                               v0=D["v0"], v1=D["v1"], flow=D["flow"], flow_pct=D["flow_pct"], passive_ret=D["passive_ret"], text=decomp_text(y, D))
            r.update(t, vs=y - 1, pq4=ys[y - 1]["not_q4"], n_unsure=sum(x["kind"] == "unsure" for x in dd), recode=[dict(old=p["name_old"], new=p["name_new"], cusip_old=p["cusip_old"], cusip_new=p["cusip_new"],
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
    cls = {k: v for k, v in secs.items() if k not in ("未分類", "ETF／基金")}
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
        key=Isite["key"], label=Isite["label"], style=Isite.get("style"), extra=any(i.get("extra") for i in I.INSTITUTIONS if i["key"] == Isite["key"]), first=years[0] if years else None, last=last,
        lines=line_texts(rows),
        years=rows, med=med, habits=describe(med), small=med["n_pairs"] < MIN_PAIRS, runs_dist=dist,
        regulars=[dict(name=v["name"], n=v["n"], first=min(v["years"]), last=max(v["years"]), avg_w=v["w"] / v["n"], cusip=clast.get(c, (None, None, None))[2]) for c, v in regulars],
        longest=[dict(name=cname[c], years=len(v), first=v[0], last=v[-1], ongoing=v[-1] == last, left_cens=v[0] == years[0], value=clast[c][1] if clast[c][0] == last else None,
                      cusip=clast[c][2]) for c, v in longest],
        know=know)



# ── 產業比重：主動買賣 vs 股價漲跌（2026-11-26） ──
def _sec(v, k):
    return I.sector_of(v["name"], v.get("cls", ""), v.get("cusip") or k)


def decompose(prev, cur, diffs, skip=frozenset()):
    """同一家相鄰兩年 → {產業: dict(w0, w1, dw, active, price, flow, flow_pct)}＋合計。
    flow＝該產業各股「股數變化 × 年底每股市值」合計（diff_year 的 delta：新進＝今年市值、出清＝−去年市值、分割照 split_plan、
         分割不確定與疑似換代碼不算）；flow_pct＝flow ÷ 前一年股票部位市值（規格的「主動買賣金額」）。
    比重變化 dw＝w1 − w0 拆成兩塊，加總剛好等於 dw：
      price（股價漲跌）＝假設一整年都沒買賣、去年的持股放到今年（出清的股票假設股價不變）時的比重 wp，減去 w0；
      active（主動買賣）＝w1 − wp。所有產業的 active 加總為 0（比重加總固定是 100%）。
    為什麼不直接用 flow_pct 當主動那一塊：資金整體流入、各產業等比例買進時，flow_pct 每個產業都是正的、比重其實沒動，
    「其餘」就會變成每個產業都「股價跌」（錯）；反事實比重沒有這個問題。flow 與 flow_pct 照樣列出（買了多少錢）。"""
    S0, S1, A = collections.Counter(), collections.Counter(), collections.Counter()
    for k, v in prev.items():
        S0[_sec(v, k)] += v["value"]
    for k, v in cur.items():
        S1[_sec(v, k)] += v["value"]
    for d in sorted(diffs, key=lambda d: d["key"]):     # 固定順序加總（diff_year 的順序來自 set，會隨 PYTHONHASHSEED 變，浮點尾數跟著變；2026-11-27）
        if d["key"] in skip or d["kind"] == "unsure":
            continue
        v = cur.get(d["key"]) or prev.get(d["key"])
        A[_sec(v, d["key"])] += d["delta"]
    V0, V1, At = sum(S0.values()), sum(S1.values()), sum(A.values())
    Vp = V1 - At
    out = {}
    for sct in I.SECTORS:
        if not (S0.get(sct) or S1.get(sct) or A.get(sct)):
            continue
        w0 = S0[sct] / V0 if V0 else 0.0
        w1 = S1[sct] / V1 if V1 else 0.0
        wp = (S1[sct] - A[sct]) / Vp if Vp > 0 else w0
        out[sct] = dict(w0=w0, w1=w1, dw=w1 - w0, price=wp - w0, active=w1 - wp, flow=A[sct], flow_pct=A[sct] / V0 if V0 else None)
    return dict(sectors=out, v0=V0, v1=V1, flow=At, flow_pct=At / V0 if V0 else None, passive_ret=(Vp / V0 - 1) if V0 else None)


def _pp(v):
    return f"{100 * v:+.1f}"


def decomp_text(year, D):
    """規則產生的一句：比重變化最大的產業（不含未分類），拆成主動買賣與股價漲跌。"""
    xs = [(k, v) for k, v in D["sectors"].items() if k != "未分類"]
    if not xs:
        return None
    k, v = max(xs, key=lambda kv: (abs(kv[1]["dw"]), -I.SECTORS.index(kv[0])))
    return (f"{year} 年{k}比重 {_pp(v['dw'])} 個百分點（{100 * v['w0']:.1f}% → {100 * v['w1']:.1f}%），其中主動買賣 {_pp(v['active'])}、股價漲跌 {_pp(v['price'])}"
            f"（淨{'買進' if v['flow'] >= 0 else '賣出'} {I._fmt_usd(abs(v['flow']))}，占前一年 13F 股票部位 {100 * abs(v['flow_pct'] or 0):.1f}%）。")


def line_texts(rows):
    """產業比重折線、ETF vs 個股折線旁邊那一句（規則產生）。rows＝profile_inst 的逐年列。"""
    q = [r for r in rows if not r["not_q4"]]
    if len(q) < 2:
        return dict(sector="年底資料不到 2 年，畫不出變化。" if q else "沒有年底資料。", etf=None)
    f, l = q[0], q[-1]
    keys = {k for r in q for k in r["sectors"]} - {"未分類", "ETF／基金"}
    ch = sorted(((l["sectors"].get(k, 0) - f["sectors"].get(k, 0), k) for k in keys), key=lambda x: (-abs(x[0]), I.SECTORS.index(x[1])))
    big = max(((l["sectors"].get(k, 0), k) for k in keys), key=lambda x: (x[0], -I.SECTORS.index(x[1])), default=(0, None))
    t = []
    if ch:
        d, k = ch[0]
        t.append(f"變化最大的產業是{k}：{f['year']} 年 {100 * f['sectors'].get(k, 0):.0f}% → {l['year']} 年 {100 * l['sectors'].get(k, 0):.0f}%。")
    if big[1]:
        t.append(f"{l['year']} 年比重最高的產業是{big[1]}（{100 * big[0]:.0f}%）。")
    u = l["sectors"].get("未分類", 0)
    if u >= 0.10:
        t.append(f"{l['year']} 年仍有 {100 * u:.0f}% 未分類（對不到 SIC 代碼，多為已下市或外國公司）。")
    e = [(r["year"], r["sectors"].get("ETF／基金", 0.0)) for r in q]
    hi, lo = max(e, key=lambda x: (x[1], -x[0])), min(e, key=lambda x: (x[1], x[0]))
    if hi[1] - lo[1] < 0.05:
        et = f"ETF／基金一直在 {100 * lo[1]:.0f}%～{100 * hi[1]:.0f}% 之間；"
    elif hi[0] < lo[0]:
        et = f"ETF／基金從 {hi[0]} 年 {100 * hi[1]:.0f}% 降到 {lo[0]} 年 {100 * lo[1]:.0f}%；"
    else:
        et = f"ETF／基金從 {lo[0]} 年 {100 * lo[1]:.0f}% 升到 {hi[0]} 年 {100 * hi[1]:.0f}%；"
    et += f"{l['year']} 年 {100 * e[-1][1]:.0f}%、持有 {l['n_single']:,} 檔個股。"
    return dict(sector="".join(t), etf=et)


# ── 科技股大跌時怎麼跑（跨機構，2026-11-26） ──
CRASHES = [
    dict(id="dotcom", label=".com 泡沫破裂（2000-03～2002-10）", years=[1999, 2000, 2001, 2002], peak="2000-03-10", trough="2002-10-09",
         note="比 1999 年底、2000、2001、2002 年底的申報；那斯達克 100 在 2000-03-10 見頂、2002-10-09 見底。"),
    dict(id="y2022", label="2022 年科技股修正", years=[2021, 2022], peak="2021-11-19", trough="2022-12-28",
         note="比 2021 年底 vs 2022 年底的申報；那斯達克 100 在 2021-11-19 見頂。"),
]
CRASH_MIN_POS = 10         # 持股不到 10 檔的機構年不算進跨機構統計（例：D. E. Shaw 2000～2002 只有 1 檔；波克夏集中持股約 15～40 檔，要算進來）
CRASH_TOP = 3
DECOMP_RULE = ("比重變化＝主動買賣＋股價漲跌（兩塊加總剛好等於比重變化）。股價漲跌＝假設一整年都沒有買賣、去年底的持股放到今年底的價格時的比重變化"
               "（出清的股票假設股價不變）；主動買賣＝實際比重 − 沒買賣時的比重，所有產業的主動買賣加總為 0。"
               "淨買賣金額＝各股「股數變化 × 年底每股市值」合計（新進算今年市值、出清算去年市值；分割照已知分割表；分割不確定與疑似換代碼不算），括號是占前一年 13F 股票部位的比例。")
CRASH_LIMIT = "13F 只有美股多頭；看不到他們是否轉去債券、黃金、現金或放空。"


def _index_moves(daily):
    """daily＝daily_cascade.json 的 series；→ {crash id: {sym: dict(name, y0, y1, chg, peak, trough, dd)}}。沒有那斯達克就只寫 S&P 並標明。"""
    import bisect
    out = {}
    for C in CRASHES:
        m = {}
        for sym in ("^NDX", "^GSPC"):
            x = (daily or {}).get(sym)
            if not x or not x.get("dates"):
                continue
            ds, cs = x["dates"], x["closes"]

            def at(d):
                i = bisect.bisect_right(ds, d) - 1
                return (ds[i], cs[i]) if i >= 0 else (None, None)
            y0, y1 = at(f"{C['years'][0]}-12-31"), at(f"{C['years'][-1]}-12-31")
            pk, tr = at(C["peak"]), at(C["trough"])
            if y0[1] and y1[1]:
                m[sym] = dict(name=x.get("name"), d0=y0[0], d1=y1[0], chg=y1[1] / y0[1] - 1, peak=pk[0], trough=tr[0],
                              dd=(tr[1] / pk[1] - 1) if pk[1] and tr[1] else None)
        out[C["id"]] = m
    return out


def crash_rows(profiles, alloc=None):
    """profiles＝profile_inst 的結果清單 → 每段大跌：每家一列＋跨機構統計。"""
    res = []
    for C in CRASHES:
        rows = []
        for P in profiles:
            by = {r["year"]: r for r in P["years"] if not r["not_q4"]}
            have = [y for y in C["years"] if y in by]
            if len(have) < 2:
                continue
            y0, y1 = have[0], have[-1]
            steps = [by[y] for y in have[1:] if by[y].get("decomp") and by[y].get("vs") == y - 1]
            full = len(steps) == len(have) - 1 and have == list(range(y0, y1 + 1))
            tw = lambda r: sum(r["sectors"].get(k, 0.0) for k in I.TECH)   # noqa: E731
            act = collections.Counter()
            price_t = 0.0
            for r in steps:
                for k, v in r["decomp"]["sectors"].items():
                    act[k] += v["active"]
                price_t += sum(r["decomp"]["sectors"].get(k, {}).get("price", 0.0) for k in I.TECH)
            tech_act = sum(act.get(k, 0.0) for k in I.TECH) if full else None
            buys = [dict(sector=k, active=v) for k, v in sorted(act.items(), key=lambda kv: (-kv[1], I.SECTORS.index(kv[0])))
                    if v > 0 and k != "未分類"][:CRASH_TOP] if full else []
            r0, r1 = by[y0], by[y1]
            row = dict(key=P["key"], label=P["label"], y0=y0, y1=y1, full=full, late=y0 > C["years"][0], n_pos0=r0["n_pos"], n_pos1=r1["n_pos"],
                       small=min(r0["n_pos"], r1["n_pos"]) < CRASH_MIN_POS, tech0=tw(r0), tech1=tw(r1), tech_active=tech_act, tech_price=price_t if full else None,
                       buys=buys, eq0=r0["equity"], eq1=r1["equity"], eq_chg=(r1["equity"] / r0["equity"] - 1) if r0["equity"] else None,
                       etf0=r0["sectors"].get("ETF／基金", 0.0), etf1=r1["sectors"].get("ETF／基金", 0.0),
                       unc0=r0["sectors"].get("未分類", 0.0), unc1=r1["sectors"].get("未分類", 0.0),
                       missing=[y for y in range(y0, y1 + 1) if y not in by])
            if P["key"] == "berkshire" and alloc:
                ay = {a["year"]: a for a in alloc["years"]}
                row["cash"] = [dict(year=y, pct=ay[y]["cash_pct"]) for y in C["years"] if y in ay and ay[y].get("cash_pct") is not None]
                row["cash_label"] = alloc.get("cash_label")
                if not row["cash"]:
                    row["cash_note"] = f"整體資產配置（XBRL）{alloc['years'][0]['year'] if alloc['years'] else '—'} 年起才有，這一段沒有"
            rows.append(row)
        ok = [r for r in rows if not r["small"] and r["full"]]
        cnt = collections.Counter(b["sector"] for r in ok for b in r["buys"])
        n_cut = sum(1 for r in ok if r["tech_active"] < 0)
        top = sorted(cnt.items(), key=lambda kv: (-kv[1], I.SECTORS.index(kv[0])))
        lead = (f"{len(ok)} 家可以拆（持股 ≥ {CRASH_MIN_POS} 檔、每年都有年底申報）裡，{n_cut} 家主動減少科技（含通訊與網路媒體）比重；"
                + (f"主動買進最多的產業前 3 名出現最多次的是 " + "、".join(f"{k}（{v} 家）" for k, v in top[:3]) + "。" if top else "沒有主動買進的產業。")) if ok else "沒有機構能完整拆解這一段。"
        res.append(dict(id=C["id"], label=C["label"], years=C["years"], note=C["note"], rows=rows, n_ok=len(ok), n_cut=n_cut,
                        buy_counts=[dict(sector=k, n=v) for k, v in top], lead=lead))
    return res


def crash_text(C):
    """--md 與網頁共用：每家一句。"""
    out = []
    for r in C["rows"]:
        t = f"{r['label']}（{r['y0']}→{r['y1']}）：科技＋通訊比重 {100 * r['tech0']:.0f}% → {100 * r['tech1']:.0f}%"
        if r["full"]:
            t += f"，其中主動買賣 {_pp(r['tech_active'])}、股價漲跌 {_pp(r['tech_price'])} 個百分點"
            if r["buys"]:
                t += "；主動買進最多：" + "、".join(f"{b['sector']} {_pp(b['active'])}" for b in r["buys"])
        else:
            t += f"（中間缺 {'、'.join(map(str, r['missing'])) or '相鄰年份的比較'}，拆不出主動／漲跌）"
        t += f"；13F 股票部位 {I._fmt_usd(r['eq0'])} → {I._fmt_usd(r['eq1'])}；ETF {100 * r['etf0']:.0f}% → {100 * r['etf1']:.0f}%"
        if r.get("cash"):
            t += f"；整體資產配置的{r.get('cash_label') or '現金＋國庫券'}比重 " + " → ".join(f"{c['year']} 年 {100 * c['pct']:.0f}%" for c in r["cash"])
        flags = [x for x in ("持股太少，不算進跨機構統計" if r["small"] else "", f"資料從 {r['y0']} 年底才有，錯過前一段跌幅" if r["late"] else "",
                             f"未分類 {100 * r['unc1']:.0f}%" if r["unc1"] >= 0.10 else "") if x]
        out.append(t + ("（" + "；".join(flags) + "）" if flags else "") + "。")
    return out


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


def quarters(raw, known, log=print, full=None):
    """每家機構最新兩季：{key: dict(...)}（前 20 大、PUT／CALL 前 10、季對季變化）。
    full：給 dict 就放進每家最新一季的完整股票部位、選擇權、逐檔變化與換代碼配對（持股瀏覽器用；不影響輸出）。"""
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
    plan_by = {}
    for pair, keys in groups.items():
        plan_by[pair] = I.split_plan({k: I.split_alias(I._stock(got[k][1][0][0])) for k in keys}, {k: I.split_alias(I._stock(got[k][1][1][0])) for k in keys},
                                     band=I.SPLIT_BAND_QUARTER, periods={k: pair for k in keys})
    out = {}
    for k, (two, parsed) in got.items():
        pos, p = parsed[-1]
        st = I.split_alias(I._stock(pos))
        eq = sum(v["value"] for v in st.values())
        top = sorted(st.items(), key=lambda kv: (-kv[1]["value"], kv[0]))[:Q_TOP]
        opts = {kind: sorted(((kk, v) for kk, v in pos.items() if kk[1] == kind and v["value"] > 0), key=lambda kv: (-kv[1]["value"], kv[0]))
                for kind in ("PUT", "CALL")}
        if full is not None:
            full[k] = dict(report=two[-1]["report"], st=st, opts={kk: v for kk, v in pos.items() if kk[1] in ("PUT", "CALL") and v["value"] > 0})
        q = dict(report=two[-1]["report"], filed=two[-1]["filed"], acc=two[-1]["acc"], total=p["sum_total"], equity=eq, n_pos=len(st),
                 top=[dict(name=v["name"], cusip=v["cusip"], value=v["value"], weight=v["value"] / eq if eq else None, sector=I.sector_of(v["name"], v["cls"], v["cusip"] or kk[:8]),
                           prn=kk.endswith(":PRN")) for kk, v in top],
                 opt_total={kind: sum(v["value"] for _, v in opts[kind]) for kind in opts}, opt_n={kind: len(opts[kind]) for kind in opts},
                 opts={kind: [dict(name=v["name"], cusip=v["cusip"], value=v["value"], shares=v["shares"]) for _, v in opts[kind][:OPT_N]] for kind in opts})
        if len(two) == 2:
            prev = I.split_alias(I._stock(parsed[0][0]))
            plan, ks, r_med = plan_by[(two[0]["report"], two[1]["report"])]
            diffs = I.diff_year(prev, st, ks, r_med, plan.get(k, {}))
            pairs = recode_pairs(prev, st)
            skip = {x["old"] for x in pairs} | {x["new"] for x in pairs}
            d = [x for x in diffs if x["key"] not in skip]
            if full is not None:
                full[k].update(prev_report=two[0]["report"], diffs=diffs, pairs=pairs, prev=prev)
            pick = lambda kind, key: [I._brief(x) for x in sorted((x for x in d if x["kind"] == kind), key=lambda x: (key(x), x["key"]))[:Q_CHG]]  # noqa: E731
            q.update(prev_report=two[0]["report"], prev_filed=two[0]["filed"], prev_acc=two[0]["acc"], gap=_qgap(two[0]["report"], two[1]["report"]),
                     n_groups=len(groups[(two[0]["report"], two[1]["report"])]),
                     add=pick("add", lambda x: -x["delta"]), cut=pick("cut", lambda x: x["delta"]),
                     new=pick("new", lambda x: -x["value"]), exit=pick("exit", lambda x: -x["prev_value"]),
                     counts={kind: sum(x["kind"] == kind for x in d) for kind in ("add", "cut", "new", "exit", "hold", "unsure")},
                     unsure=[dict(name=x["name"], cusip=x["cusip"], value=x["value"], ratio=round(x["ratio"], 3)) for x in sorted((x for x in d if x["kind"] == "unsure"), key=lambda x: (-x["value"], x["key"]))[:Q_CHG]],
                     recode=[dict(old=x["name_old"], new=x["name_new"], cusip_old=x["cusip_old"], cusip_new=x["cusip_new"], ratio=round(x["ratio"], 3),
                                  value=x["value"], why=x["why"]) for x in pairs])
        out[k] = q
    return out


def load_know(path=KNOW):
    """data/casestudy/knowledge.json 的 institutions 段（csknow.build 驗證過的 institutions.toml）；沒有就 None。"""
    p = pathlib.Path(path)
    if not p.exists():
        return None
    return (json.loads(p.read_text(encoding="utf-8")) or {}).get("institutions")


def payload(site, keep, raw=I.RAW, know=None, log=print):
    """site＝inst13f.analyze() 的結果；keep＝analyze(keep=...) 收集的 stock／diffs／known。"""
    # 守門（2026-11-26 稽核）：analyze() 一定會建分類器；這裡拿不到就表示有兩份 inst13f 模組（__main__ vs gfd.inst13f），
    # 產業會悄悄退回關鍵字分類——直接報錯，不產出錯的檔。selftest 用 keep["allow_keyword"] 明講才放行。
    if I.CLASSIFIER is None and not (keep or {}).get("allow_keyword"):
        raise RuntimeError("inst13f.CLASSIFIER 沒有建立（可能是 __main__ 與 gfd.inst13f 兩份模組）；拒絕用關鍵字分類產出機構檔案")
    K = know or {}
    kby = {x["key"]: x for x in K.get("institutions") or []}
    pend = K.get("pending") or []
    Qfull = {}
    Q = quarters(raw, keep["known"], log=log, full=Qfull)
    from . import sic as SIC
    from . import inst_alloc as AL
    alloc = SIC.brk_alloc(pathlib.Path(raw).parent / "sic")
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
        if k == "berkshire":
            P["alloc"] = alloc
        P["coverage"] = dict(have=sum(c["status"] == "有" for c in Isite["coverage"]), skipped=[dict(year=c["year"], why=c["why"]) for c in Isite["coverage"] if c["status"] != "有"])
        insts.append(P)
    # 2026-11-26（規格 J）：每家「總資產配置（公開看得到的部分）」、持股明細檔、波克夏資產負債表、跨機構總表
    focus = site.get("focus") or I.load_focus()
    H, alloc_site = AL.build_all(insts, site, keep, Qfull, pathlib.Path(raw), focus, log=log)
    from . import inst_five as FV          # 2026-11-27（規格 M）：五大市場；失敗只讓這一塊沒有（FV.LAST_ERROR → analysis 記 SOFT_FAILS），其餘照常產出
    FV.LAST_ERROR = None
    try:
        FH, five_site, five_rev = FV.build_all(insts, H, keep, pathlib.Path(raw), focus, log=log)
    except Exception as exc:  # noqa: BLE001
        FV.LAST_ERROR = exc
        log(f"[five] 警告：五大市場失敗，這次機構檔案不含這一塊：{exc!r}")
        FH = five_site = five_rev = None
        for x in insts:
            x.pop("five", None)
    bsx = next((x.get("bs") for x in insts if x["key"] == "berkshire"), None)
    crash_alloc = alloc
    if bsx and bsx["years"]:       # 大跌卡的波克夏現金改用資產負債表的「現金＋國庫券占總資產」
        crash_alloc = dict(years=[dict(year=b["year"], cash_pct=b["pct"]["cashtb"]) for b in bsx["years"]], cash_label="現金＋國庫券（占總資產）")
    return dict(version=VERSION, built=dt.date.today().isoformat(), limits=LIMITS, rules=HABIT_RULES, i13_limits=I.LIMITS,
                recode_rule=f"同期一出一進：名稱正規化後相同且股數比 {NAME_TOL[0]}～{NAME_TOL[1]}，或 CUSIP 前 6 碼（發行人）相同且股數比 {ISSUER_TOL[0]}～{ISSUER_TOL[1]}；"
                            "該名稱（或發行人碼）在前後兩期都只有這一檔才配（ETF 信託多檔共用名稱，不配）。",
                min_pairs=MIN_PAIRS, markets=K.get("markets"), levels=K.get("levels"), know_note=K.get("note"), sec_13f=K.get("sec_13f"),
                know_file=K.get("file"), institutions=insts,
                # 2026-11-26：產業依據（SIC）、focus 清單、科技股大跌兩段（跨機構）
                sector_basis=site.get("sector_basis") or dict(text=SIC.BASIS), sic_rules=[dict(lo=a, hi=b, sector=c, why=d) for a, b, c, d in SIC.SIC_RULES],
                overrides=[dict(ticker=t, sector=v[0], why=v[1]) for t, v in SIC.OVERRIDES.items()],
                focus=focus, crash=crash_rows(insts, crash_alloc), crash_index=_index_moves(_daily(raw)),
                crash_limit=CRASH_LIMIT, crash_min_pos=CRASH_MIN_POS, decomp_rule=DECOMP_RULE, alloc_site=alloc_site, _holdings=H,
                **(dict(five_site=five_site, _five=FH, _five_review=five_rev) if five_site is not None else {}))


def _daily(raw):
    p = pathlib.Path(raw).parent / "daily_cascade.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8")).get("series") or {}
    except (OSError, ValueError):
        return {}
    return {k: d[k] for k in ("^NDX", "^GSPC") if k in d}


def compute(raw=I.RAW, know_path=KNOW, log=print):
    keep = {}
    site = I.analyze(raw, write=False, log=lambda *a: None, keep=keep)
    return payload(site, keep, raw, load_know(know_path), log=log), site


def write(P, out=I.OUT):
    """profiles.json＋每家持股明細 holdings_<key>.json（P 的 _holdings 鍵不寫進 profiles.json）。"""
    from . import inst_alloc as AL
    out = pathlib.Path(out)
    out.mkdir(parents=True, exist_ok=True)
    H = P.get("_holdings")
    I._atomic(out / OUT_NAME, json.dumps({k: v for k, v in P.items() if k not in ("_holdings", "_five", "_five_review")}, ensure_ascii=False, separators=(",", ":")))
    if H is not None:
        AL.write_holdings(H, out)
    if P.get("_five") is not None:         # 2026-11-27（規格 M）：五大市場標的明細 five_<key>.json＋覆核表
        from . import inst_five as FV
        FV.write(P["_five"], P["_five_review"], out)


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
    from . import sic as SIC
    sd = pathlib.Path(raw).parent / "sic"          # 2026-11-26：SIC 快取、波克夏 companyfacts、focus 清單、大跌段的指數值
    for f in sorted(sd.rglob("*")) if sd.exists() else []:
        if f.is_file() and f.name != "fetch_status.json":
            st = f.stat()
            h.update(f"sic/{f.relative_to(sd)}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    h.update(json.dumps(I.load_focus()).encode())
    from . import inst_alloc as AL          # 2026-11-26（規格 J）：規模知識、N-PORT／空單網站檔、資產負債表快取、兩支程式
    for part in AL.fingerprint_parts(raw):
        h.update(part.encode("utf-8", "replace"))
    h.update(json.dumps(_index_moves(_daily(raw)), sort_keys=True).encode())
    from . import inst_five as FV          # 2026-11-27（規格 M）：規則表 settings/etf_asset_class.toml、程式與版本號
    for part in FV.fingerprint_parts():
        h.update(part.encode("utf-8", "replace"))
    for src in (pathlib.Path(I.__file__), pathlib.Path(__file__), pathlib.Path(SIC.__file__)):
        h.update(src.read_bytes())
    return h.hexdigest()[:16]


def build(log=print, raw=I.RAW, out=I.OUT, know_path=KNOW, force=False):
    """analysis.run 呼叫：輸入沒變就不重算（約 40 秒）；失敗由呼叫端記 SOFT_FAILS（網頁沿用上一次的檔）。"""
    fp = fingerprint(raw, know_path)
    stamp = pathlib.Path(out) / "profiles.fingerprint"
    if (not force and stamp.exists() and (pathlib.Path(out) / OUT_NAME).exists() and stamp.read_text().strip() == fp
            and any(pathlib.Path(out).glob("holdings_*.json"))):
        log("[profiles] 輸入沒變（快取申報、知識檔、程式），沿用 data/inst13f/profiles.json")
        return None
    P, _ = compute(raw, know_path, log=log)
    write(P, pathlib.Path(out))
    from . import inst_five as FV
    if FV.LAST_ERROR is None:              # 五大市場失敗時不蓋指紋：下一次照樣重算
        I._atomic(stamp, fp + "\n")
    log(f"[profiles] 機構檔案 {len(P['institutions'])} 家（最新一季：{sum(1 for x in P['institutions'] if x['quarter'])} 家）→ {pathlib.Path(out) / OUT_NAME}")
    return P


# ── Markdown ──
def _usd(v):
    return I._fmt_usd(v) if v is not None else "—"


def _pct(v, d=0):
    return "—" if v is None else f"{100 * v:.{d}f}%"


def markdown(P):
    L = [f"# 機構檔案：{len(P['institutions'])} 家機構的投資習性與標的（13F 美股多頭部位；10 家對沖基金＋波克夏對照）", "",
         f"資料版本 {P['version']}、產出 {P['built']}。", "", "## 先看限制", ""]
    L += [f"- {t}" for t in P["limits"]]
    from . import inst_alloc as AL
    L += md_sector_basis(P) + md_crash(P) + AL.md(P, P.get("_holdings") or {})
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
        L += md_inst_sectors(x)
        q = x.get("quarter")
        if q:
            L += ["", f"最新一季（{q['report']}，申報 {q['filed']}）前 10 大：", ""]
            L += I._md_table(["名次", "標的", "市值", "權重", "產業"], [[i + 1, t["name"], _usd(t["value"]), _pct(t["weight"], 1), t["sector"]] for i, t in enumerate(q["top"][:10])])
            if q.get("prev_report"):
                L += ["", f"和上一份（{q['prev_report']}{'，相隔 ' + str(q['gap']) + ' 季' if q['gap'] != 1 else ''}）比：", ""]
                for kind, zh in (("add", "加碼"), ("cut", "減碼"), ("new", "新進"), ("exit", "出清")):
                    L.append(f"- {zh}（共 {q['counts'][kind]} 檔）：" + ("、".join(f"{t['name']} {'+' if t['delta'] >= 0 else '−'}{_usd(abs(t['delta']))}" for t in q[kind][:5]) or "—"))
                if q["counts"].get("unsure"):
                    L.append(f"- 分割倍數不確定，不算買賣（{q['counts']['unsure']} 檔）：" + "、".join(t["name"] for t in q["unsure"][:5]))
                if q["recode"]:
                    L.append("- 疑似換代碼，不算買賣：" + "、".join(f"{p['old']} → {p['new']}" for p in q["recode"]))
            for kind in ("PUT", "CALL"):
                if q["opts"][kind]:
                    L.append(f"- {kind} 前 5（名目）：" + "、".join(f"{t['name']} {_usd(t['value'])}" for t in q["opts"][kind][:5]) + ("（PUT 不一定是看空，可能是避險）" if kind == "PUT" else ""))
        if kn and kn["events"]:
            L += ["", "公開大事：", ""] + [f"- {e['year']}：{e['text']}（出處等級 {e.get('source_quality') or 'UNVERIFIED'}{'，' + e['url'] if e.get('url') else ''}）" for e in kn["events"]]
    return "\n".join(L)


def md_sector_basis(P):
    B = P.get("sector_basis") or {}
    st = B.get("stats") or {}
    L = ["", "## 產業分類依據", "", f"> {B.get('text', '')}", ""]
    if st:
        L.append(f"- 13F 發行人（CUSIP 前 6 碼）{st.get('groups', 0):,} 組；名稱精確比對到 SEC 公司名單 {st.get('matched', 0):,} 組（占 13F 合計市值 {100 * (st.get('matched_value') or 0):.1f}%），"
                 f"其中有 SIC 代碼 {100 * (st.get('sic_value') or 0):.1f}%；對到兩家以上不用 {st.get('ambiguous', 0)} 組。" + ("" if B.get("has_sic") else "**這個版本還沒抓 SIC（gfd/sic.py --refresh），產業全部是名稱關鍵字粗分。**"))
    L.append(f"- 覆寫表 {len(P.get('overrides') or [])} 筆（每筆附理由）、SIC 對照表 {len(P.get('sic_rules') or [])} 列；完整對照見 gfd/sic.py。")
    return L


def md_crash(P):
    L = ["", "## 科技股大跌時怎麼跑（跨機構）", "", f"> {P['crash_limit']}", "", f"- 拆解規則：{P['decomp_rule']}",
         f"- 科技股＝科技＋通訊與網路媒體；持股不到 {P['crash_min_pos']} 檔的機構不算進跨機構統計。"]
    for C in P["crash"]:
        ix = (P.get("crash_index") or {}).get(C["id"]) or {}
        L += ["", f"### {C['label']}", "", C["note"]]
        for sym in ("^NDX", "^GSPC"):
            m = ix.get(sym)
            if m:
                L.append(f"- {m['name']}：{m['d0']} → {m['d1']} {100 * m['chg']:+.0f}%（那斯達克 100 高點 {m['peak']} 到低點 {m['trough']} 這段 {100 * (m['dd'] or 0):+.0f}%）")
        if "^NDX" not in ix:
            L.append("- 系統沒有那斯達克日線，只列 S&P 500。")
        L += ["", f"**{C['lead']}**", ""]
        L += I._md_table(["機構", "年底", "科技＋通訊比重", "主動買賣（百分點）", "股價漲跌（百分點）", "主動買進最多的 3 個產業", "13F 股票部位", "ETF 比重", "備註"],
                         [[r["label"], f"{r['y0']}→{r['y1']}", f"{100 * r['tech0']:.0f}% → {100 * r['tech1']:.0f}%",
                           _pp(r["tech_active"]) if r["full"] else "拆不出", _pp(r["tech_price"]) if r["full"] else "—",
                           "、".join(f"{b['sector']} {_pp(b['active'])}" for b in r["buys"]) or "—",
                           f"{_usd(r['eq0'])} → {_usd(r['eq1'])}（{100 * (r['eq_chg'] or 0):+.0f}%）", f"{100 * r['etf0']:.0f}% → {100 * r['etf1']:.0f}%",
                           "；".join(x for x in ("持股太少，不算" if r["small"] else "", f"從 {r['y0']} 才有" if r["late"] else "", f"缺 {'、'.join(map(str, r['missing']))}" if r["missing"] else "",
                                                 f"未分類 {100 * r['unc1']:.0f}%" if r["unc1"] >= 0.10 else "",
                                                 ((r.get("cash_label") or "現金＋國庫券") + " " + " → ".join(f"{c['year']} {100 * c['pct']:.0f}%" for c in r["cash"])) if r.get("cash") else "",
                                                 r.get("cash_note") or "") if x)]
                          for r in C["rows"]])
        if C["buy_counts"]:
            L += ["", "主動買進前 3 名的產業出現次數：" + "、".join(f"{b['sector']} {b['n']} 家" for b in C["buy_counts"])]
    return L


def md_inst_sectors(x):
    L = []
    q = [r for r in x["years"] if not r["not_q4"]]
    if not q:
        return ["", "（還沒有 13F 年底資料。）"]
    keys = [k for k in I.SECTORS if any(k in r["sectors"] for r in q)]
    L += ["", "產業比重逐年（占 13F 股票部位市值；年底申報）：" + (x["lines"]["sector"] or ""), ""]
    L += I._md_table(["年"] + keys, [[r["year"]] + [_pct(r["sectors"].get(k)) if k in r["sectors"] else "—" for k in keys] for r in q])
    L += ["", "ETF／基金 vs 個股：" + (x["lines"]["etf"] or ""), ""]
    L += I._md_table(["年", "ETF／基金比重", "個股比重", "個股檔數", "SIC 對到（市值）", "備註"],
                     [[r["year"], _pct(r["sectors"].get("ETF／基金", 0.0)), _pct(1 - r["sectors"].get("ETF／基金", 0.0)), f"{r['n_single']:,}",
                       _pct((r.get("src") or {}).get("sic", 0) + (r.get("src") or {}).get("override", 0)), "部分持股機密另報" if r.get("confidential") else ""] for r in q])
    rows = []
    for r in x["years"]:
        D = r.get("decomp")
        if not D or r["not_q4"] or r.get("pq4"):
            continue
        for k, v in sorted(D["sectors"].items(), key=lambda kv: -abs(kv[1]["dw"])):
            if abs(v["dw"]) >= 0.01 or abs(v["active"]) >= 0.01:
                rows.append([r["year"], k, f"{100 * v['w0']:.1f}% → {100 * v['w1']:.1f}%", _pp(v["dw"]), _pp(v["active"]), _pp(v["price"]),
                             f"{'+' if v['flow'] >= 0 else '−'}{_usd(abs(v['flow']))}（{100 * (v['flow_pct'] or 0):+.1f}%）"])
    L += ["", "主動買賣 vs 股價漲跌（年底比前一年底；只列比重變化或主動買賣 ≥ 1 個百分點的產業）：", ""]
    L += [f"- {r['decomp']['text']}" for r in x["years"] if r.get("decomp") and r["decomp"].get("text") and not r["not_q4"] and not r.get("pq4")]
    L += [""] + I._md_table(["年", "產業", "比重", "變化（百分點）", "主動買賣", "股價漲跌", "淨買賣金額（占前一年部位）"], rows) if rows else []
    A = x.get("alloc")
    if x["key"] == "berkshire":
        L += ["", "波克夏整體資產配置（SEC XBRL companyfacts；現金＋國庫券／債券／股票 占三者合計）：", ""]
        if not A:
            L.append("（還沒抓 companyfacts：python3 -m gfd.sic --refresh。）")
        else:
            L.append(A["note"])
            if A.get("warn"):
                L.append("**" + A["warn"].replace("**", "") + "**")
            L.append("用到的概念：" + "；".join(f"{A['labels'][b]}＝{'、'.join(A['used'][b]) or '找不到'}（{len(A['have'][b])} 年）" for b in A["used"]))
            L += [""] + I._md_table(["年", A.get("cash_label") or "現金＋國庫券", "債券", "股票", "三者合計", "占總資產", "缺"],
                                    [[a["year"], _pct(a["cash_pct"]), _pct(a["bond_pct"]), _pct(a["stock_pct"]), _usd(a["total3"]), _pct(a["cover"]),
                                      "、".join(A["labels"][b] for b in a["partial"])] for a in A["years"]])
    return L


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
    check(_qgap("2026-06-30", "2026-09-30") == 1 and _qgap("2025-12-31", "2026-06-30") == 2, "季距")
    # 2026-11-26：比重變化拆成主動買賣＋股價漲跌
    saved = I.CLASSIFIER
    I.CLASSIFIER = None          # 只用關鍵字（名稱裡放產業關鍵字）
    try:
        P0 = {"T1": S("NVIDIA CORP", 60e6, 1e6), "T2": S("MICROSOFT CORP", 40e6, 1e6), "B1": S("JPMORGAN CHASE", 50e6, 1e6), "E1": S("EXXON MOBIL", 50e6, 1e6),
              "X1": S("ZZZ PLAIN CO", 10e6, 1e6)}
        # 科技股價腰斬、金融加碼 1 倍（股價不變）、能源出清、新買醫療
        P1 = {"T1": S("NVIDIA CORP", 30e6, 1e6), "T2": S("MICROSOFT CORP", 20e6, 1e6), "B1": S("JPMORGAN CHASE", 100e6, 2e6), "H1": S("PFIZER INC", 30e6, 1e6),
              "X1": S("ZZZ PLAIN CO", 10e6, 1e6)}
        d = I.diff_year(P0, P1, {}, {}, plan={})
        D = decompose(P0, P1, d)
        X = D["sectors"]
        check(all(abs(v["active"] + v["price"] - v["dw"]) < 1e-12 for v in X.values()) and abs(sum(v["active"] for v in X.values())) < 1e-12
              and abs(sum(v["price"] for v in X.values())) < 1e-12, "拆解：每個產業 主動＋漲跌＝比重變化；主動與漲跌各自加總為 0")
        # 手算：V0＝210、V1＝190、淨買賣 A＝金融 +50、能源 −50、醫療 +30 → 30；沒買賣的部位 Vp＝160（科技 50、金融 50、能源 50、其他 10）
        check(abs(X["科技"]["w0"] - 100 / 210) < 1e-12 and abs(X["科技"]["price"] - (50 / 160 - 100 / 210)) < 1e-12 and abs(X["科技"]["active"] - (50 / 190 - 50 / 160)) < 1e-12
              and abs(X["金融"]["flow"] - 50e6) < 1 and abs(X["金融"]["flow_pct"] - 50 / 210) < 1e-12 and abs(X["能源"]["active"] - (0 - 50 / 160)) < 1e-12
              and abs(D["passive_ret"] - (160 / 210 - 1)) < 1e-12, "拆解手算：科技股價腰斬＝漲跌、出清能源＝主動、淨買進金額 ÷ 前一年市值")
        # 資金整體流入、各產業等比例加碼（股價不變）→ 比重不變、主動 0（flow_pct 每個產業都 > 0）
        Q1 = {k: S(v["name"], v["value"] * 2, v["shares"] * 2) for k, v in P0.items()}
        Dq = decompose(P0, Q1, I.diff_year(P0, Q1, {}, {}, plan={}))["sectors"]
        check(all(abs(v["active"]) < 1e-12 and abs(v["price"]) < 1e-12 and v["flow_pct"] > 0 for v in Dq.values()),
              "等比例加碼：比重沒動 → 主動 0、漲跌 0（只看 flow ÷ 前一年市值會誤判成每個產業都「股價跌」）")
        txt = decomp_text(2022, D)
        check(txt.startswith("2022 年金融比重 +28.8 個百分點（23.8% → 52.6%）") and "主動買賣 +21.4" in txt and "股價漲跌 +7.4" in txt and "淨買進 $50M" in txt, f"規則句：比重變化最大的產業 {txt}")
        du = I.diff_year(P0, P1, {}, {}, plan={"T1": None})
        check(abs(decompose(P0, P1, du)["sectors"]["科技"]["flow"]) < 1e-6, "分割不確定（unsure）不算主動買賣")
        rows = [dict(year=2020, not_q4=False, n_single=5, sectors={"科技": 0.2, "ETF／基金": 0.8}), dict(year=2021, not_q4=False, n_single=50, sectors={"科技": 0.6, "ETF／基金": 0.3, "未分類": 0.1}),
                dict(year=2022, not_q4=False, n_single=600, sectors={"科技": 0.5, "醫療": 0.32, "ETF／基金": 0.18})]
        lt = line_texts(rows)
        check("醫療：2020 年 0% → 2022 年 32%" in lt["sector"] and "比重最高的產業是科技（50%）" in lt["sector"] and lt["etf"].startswith("ETF／基金從 2020 年 80% 降到 2022 年 18%") and "持有 600 檔個股" in lt["etf"],
              f"折線旁的句子：變化最大的產業、ETF 從最高降到最低、個股檔數 {lt}")
        # 科技股大跌：每家一列、跨機構統計、持股太少不算
        mk = lambda key, yrs: dict(key=key, label=key.upper(), years=yrs)   # noqa: E731
        yr = lambda y, tech, n=100, dec=None, vs=None: dict(year=y, not_q4=False, n_pos=n, equity=100.0 * y, sectors={"科技": tech, "金融": 1 - tech}, decomp=dec, vs=vs)   # noqa: E731
        dec = lambda a: dict(sectors={"科技": dict(active=a, price=-0.05), "金融": dict(active=-a, price=0.05)})   # noqa: E731
        cr = crash_rows([mk("a", [yr(2021, 0.4), yr(2022, 0.3, dec=dec(-0.05), vs=2021)]), mk("b", [yr(2021, 0.2), yr(2022, 0.25, dec=dec(0.1), vs=2021)]),
                         mk("c", [yr(2021, 0.5, n=3), yr(2022, 0.1, n=3, dec=dec(-0.3), vs=2021)]), mk("d", [yr(2000, 0.5), yr(2002, 0.2)])])
        c22 = next(c for c in cr if c["id"] == "y2022")
        cdc = next(c for c in cr if c["id"] == "dotcom")
        check(c22["n_ok"] == 2 and c22["n_cut"] == 1 and [r["key"] for r in c22["rows"]] == ["a", "b", "c"] and c22["rows"][2]["small"]
              and c22["rows"][0]["buys"] == [dict(sector="金融", active=0.05)] and abs(c22["rows"][0]["tech_active"] + 0.05) < 1e-12,
              "大跌 2022：持股不到 20 檔不算、主動減科技的家數、主動買進最多的產業")
        check(cdc["rows"][0]["late"] and not cdc["rows"][0]["full"] and cdc["rows"][0]["missing"] == [2001] and cdc["n_ok"] == 0,
              ".com 段：2000 年底才有（錯過前一段）、缺 2001 → 拆不出")
    finally:
        I.CLASSIFIER = saved
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        f = pathlib.Path(td) / "f.toml"
        f.write_text('focus = ["berkshire", "nope", "bridgewater", "berkshire"]\n', encoding="utf-8")
        g = pathlib.Path(td) / "g.toml"
        g.write_text("focus = [", encoding="utf-8")
        check(I.load_focus(f) == ["berkshire", "bridgewater"] and I.load_focus(g) == I.FOCUS_DEFAULT and I.load_focus(pathlib.Path(td) / "none.toml") == I.FOCUS_DEFAULT,
              "focus 清單：不認得的 key 丟掉、重複去掉；格式錯或沒有檔 → 預設")
