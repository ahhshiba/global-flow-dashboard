"""每家機構的「五大市場：比例、走勢與標的」（2026-11-27，規格 M；由 gfd/inst13f_profiles.py 呼叫，只讀快取、不連網）。

五大市場＝股市 equity、債市 bond、匯市 fx、商品 commodity、現金 cash（13F 另有 other：加密資產、波動率、多資產、分不出的基金）。
三種來源，分母不同、絕不相加（每個數字旁邊常駐寫分母）：
  (1) 13F「看穿 ETF」（11 家；每年年底＋最新一季）：分母＝13F 股票部位市值（股票＋ETF＋可轉債，不含選擇權；和 holdings 檔的 recon.equity 相同）。
      個股 → equity；申報為 PRN（多為可轉債）→ bond；「ETF／基金」的列 → settings/etf_asset_class.toml 的規則表（名稱＋titleOfClass）；
      判不出的基金 → other（標「基金未細分」，不當成股票）。13F 看不到真正的現金：cash 只是持有的國庫券／貨幣市場型 ETF。
  (2) N-PORT 公開基金（aqr、man、bridgewater）：分母＝這幾檔基金淨資產合計；每季多方％、空方％、淨（多−空）；美元指數期貨（usdx）併進匯市。
  (3) 波克夏資產負債表（2009–2025）：分母＝總資產；equity＝上市股票＋權益法投資（分開列）、bond＝固定到期證券、cash＝現金＋國庫券（分開列）、
      其餘（營運事業資產）另列一行讓加總 100%；外匯、商品在資產負債表沒有這一類。
某家某市場完全沒有來源 → 明寫「沒有公開資料（Form PF 不公開）」並指向「熱錢部位」分頁的對沖基金業整體卡，不留白、不估計。
「看到什麼」由規則產生（起點→終點、最高最低、變化最大的一段），不寫原因推測。

產出：profiles.json 每家的 `five`（小）、data/inst13f/five_<key>.json（標的明細，點開才載入；單檔 ≤ 2 MB）、
     data/inst13f/etf_class_review.csv（每個 CUSIP 一列，依歷年最大市值排序，給人從上往下覆核分類）。
對帳值（recon，稽核程式會重算）：每期六類比例加總＝100%、分母＝holdings 檔 recon.equity、六類市值加總＝分母；N-PORT 各類＝site.json；
  波克夏五類＋其餘＝100%。

指令：
  python3 -m gfd.inst_five --selftest   封閉自我測試（假資料，不連網、不寫正式 data/）
  python3 -m gfd.inst_five --md         讀已產出的 profiles.json／five_*.json，印團隊可讀的摘要（focus 五家各市場最新比例、基金未細分 > 2% 的機構年、規則表覆蓋率）
只用標準庫。
"""
import argparse
import collections
import csv
import hashlib
import io
import json
import pathlib
import re
import sys
import tomllib

from . import inst13f as I

VERSION = "five-1"
RULES = I.ROOT / "settings" / "etf_asset_class.toml"
REVIEW_NAME = "etf_class_review.csv"
CLASSES = [("equity", "股市"), ("bond", "債市"), ("fx", "匯市"), ("commodity", "商品"), ("cash", "現金"), ("other", "其他")]
CLASS_ZH = dict(CLASSES)
MARKETS = [c for c, _ in CLASSES if c != "other"]
SUBS = dict(stock="個股", etf="ETF／基金（規則判定）", prn="PRN（多為可轉債）", unresolved="基金未細分", override="CUSIP 覆寫")
TOP = 30
MAX_BYTES = 2_000_000
UNRES_MAX = 0.02            # focus 五家 2010 年以後每一年「基金未細分」占 13F 部位要 < 2%
UNRES_FROM = 2010
FUND = "ETF／基金"
LAST_ERROR = None           # build_all 失敗時放例外（analysis.py 記進 SOFT_FAILS；profiles 照常產出、不含 five）
NO_SOURCE = "沒有公開資料（Form PF 不公開）；整個對沖基金業的合計見「熱錢部位」分頁的對沖基金業整體卡。"
PREMISE = ["不同來源分母不同、不能相加：13F 的分母是 13F 股票部位市值、N-PORT 的分母是那幾檔公開基金的淨資產、資產負債表的分母是總資產。",
           "13F 只有美國上市的多頭（股票、ETF、可轉債）：看不到空單、期貨、外匯遠期、海外股票與真正的現金。13F 的「現金」只是持有的國庫券／貨幣市場型 ETF，「匯市」只是貨幣信託 ETF。",
           "N-PORT 只是幾檔公開基金、不是整家機構；名目不是風險（期貨與交換用名目，多空加起來可以超過 100%）。"]
BS_NOTE = dict(fx="資產負債表沒有外匯這一類：波克夏的外匯曝險來自外幣計價債務（例如日圓、歐元公司債）與非美國掛牌的持股，資產負債表不單列。",
               commodity="資產負債表沒有商品這一類：波克夏幾乎不持有商品（營運事業的存貨不算）。")


# ── 規則表 ──
def load_rules(path=RULES):
    text = pathlib.Path(path).read_text(encoding="utf-8")
    d = tomllib.loads(text)
    rules, seen = [], set()
    for r in d.get("rule") or []:
        for k in ("id", "class", "pattern", "why", "example"):
            if not r.get(k):
                raise ValueError(f"規則缺 {k}：{r}")
        if r["class"] not in CLASS_ZH:
            raise ValueError(f"規則 {r['id']} 的 class 不認得：{r['class']}")
        if r["id"] in seen:
            raise ValueError(f"規則 id 重複：{r['id']}")
        seen.add(r["id"])
        sc = r.get("scope", "fund")
        if sc not in ("fund", "any"):
            raise ValueError(f"規則 {r['id']} 的 scope 只能是 fund／any：{sc}")
        rules.append(dict(id=r["id"], cls=r["class"], scope=sc, rx=re.compile(r["pattern"]), pattern=r["pattern"], why=r["why"], example=r["example"]))
    cus = {}
    for c in d.get("cusip") or []:
        if c.get("class") not in CLASS_ZH or not c.get("cusip") or not c.get("why"):
            raise ValueError(f"CUSIP 覆寫格式錯：{c}")
        cus[c["cusip"].upper()[:8]] = dict(cls=c["class"], why=c["why"])
    fi = d.get("fund_issuer") or {}
    return dict(rules=rules, cusip=cus, sha=hashlib.sha256(text.encode("utf-8")).hexdigest()[:12], path=str(path),
                fund_issuer=re.compile(fi["pattern"]) if fi.get("pattern") else None, fund_ex=fi.get("examples") or [], fund_not=fi.get("not_examples") or [])


def fund_name(R, text):
    """寫法的名稱那一段（| 之前）像 ETF 發行信託 → True。"""
    return bool(R.get("fund_issuer") and R["fund_issuer"].search(text.split(" | ", 1)[0]))


def norm_text(name, cls=""):
    return " ".join(f"{name or ''} | {cls or ''}".upper().split())


def first_rule(R, text, fund):
    for r in R["rules"]:
        if (fund or r["scope"] == "any") and r["rx"].search(text):
            return r
    return None


def sub_of(cls, rule_id):
    if rule_id == "prn":
        return "prn"
    if rule_id == "stock":
        return "stock"
    if rule_id == "unresolved":
        return "unresolved"
    if rule_id.startswith("cusip:"):
        return "override"
    return "etf"


class LookThrough:
    """所有機構年的股票部位 → 每個 CUSIP（前 8 碼）判一次類別（同一個 CUSIP 的所有寫法一起看）。"""

    def __init__(self, R, stocks, sector=None):
        self.R = R
        self.sector = sector or I.sector_of
        self.var = collections.defaultdict(collections.Counter)    # c8 → {寫法: 市值合計}
        self.fund = collections.defaultdict(bool)
        self.memo = {}
        for st in stocks:
            for k, v in st.items():
                if k.endswith(":PRN"):
                    continue
                t = norm_text(v["name"], v.get("cls", ""))
                self.var[k][t] += v["value"]
                if not self.fund[k] and (self.sector(v["name"], v.get("cls", ""), v.get("cusip") or k) == FUND or fund_name(R, t)):
                    self.fund[k] = True

    def decide(self, c8):
        if c8 in self.memo:
            return self.memo[c8]
        V = self.var.get(c8) or {}
        fund = self.fund.get(c8, False)
        ov = self.R["cusip"].get(c8)
        hits = []
        for t, val in sorted(V.items(), key=lambda kv: (-kv[1], kv[0])):
            r = first_rule(self.R, t, fund)
            if r:
                hits.append((t, val, r))
        if ov:
            D = dict(cls=ov["cls"], rule="cusip:" + c8, why=ov["why"], text=next(iter(sorted(V, key=lambda t: -V[t])), ""), conflict=[])
        elif hits:
            # 寫法之間判到不同規則時，取規則表裡排在最前面的那條（規則表由具體排到籠統：加密、現金、外匯、礦業股、商品、多資產、債券、股票）
            order = {r["id"]: i for i, r in enumerate(self.R["rules"])}
            t, _, r = min(hits, key=lambda h: (order[h[2]["id"]], -h[1], h[0]))
            D = dict(cls=r["cls"], rule=r["id"], why=r["why"], text=t, conflict=sorted({h[2]["cls"] for h in hits} - {r["cls"]}))
        elif fund:
            D = dict(cls="other", rule="unresolved", why="名稱與 title 判斷不出是哪一類基金（不當成股票）", text=next(iter(sorted(V, key=lambda t: -V[t])), ""), conflict=[])
        else:
            D = dict(cls="equity", rule="stock", why="個股", text="", conflict=[])
        D["fund"] = fund
        self.memo[c8] = D
        return D

    def classify(self, k):
        """股票部位的鍵（CUSIP 前 8 碼，PRN 另加 :PRN）→ (類別, 規則 id)。"""
        if k.endswith(":PRN"):
            return "bond", "prn"
        D = self.decide(k)
        return D["cls"], D["rule"]


# ── 13F 每一期 ──
def period(st, LT, top=TOP):
    """一期股票部位 → dict(w 六類比例, v 六類市值, n, subs, unres, classes 明細, recon)。"""
    eq = sum(v["value"] for v in st.values())
    val = collections.Counter()
    n = collections.Counter()
    sub_v = collections.Counter()
    rows = collections.defaultdict(list)
    rule_v = collections.Counter()
    for k, v in st.items():
        c, rid = LT.classify(k)
        s = sub_of(c, rid)
        val[c] += v["value"]
        n[c] += 1
        sub_v[f"{c}:{s}"] += v["value"]
        rule_v[rid] += v["value"]
        if s != "stock":
            rows[c].append((v["value"], k, v, rid))
    C = {}
    for c, _ in CLASSES:
        xs = sorted(rows.get(c, []), key=lambda t: (-t[0], t[1]))
        C[c] = dict(n=n[c], value=round(val[c]), w=val[c] / eq if eq else None, n_listed=len(xs),
                    subs={s.split(":", 1)[1]: round(x) for s, x in sorted(sub_v.items()) if s.startswith(c + ":")},
                    rows=[[" ".join((v["name"] or "").split())[:70], " ".join((v.get("cls") or "").split())[:40], round(x), round(x / eq, 6) if eq else None, v.get("cusip") or k, rid]
                          for x, k, v, rid in xs[:top]])
        if c == "equity":
            C[c].update(n_stock=n[c] - len(xs), stock_value=round(sub_v.get("equity:stock", 0.0)))
    w = {c: (val[c] / eq if eq else None) for c, _ in CLASSES}
    unres = sub_v.get("other:unresolved", 0.0)
    recon = dict(equity=round(eq), sum_value=round(sum(val.values())), w_sum=sum(x for x in w.values() if x is not None) if eq else None, n_pos=len(st),
                 n_by_class={c: n[c] for c, _ in CLASSES}, rules={k: round(x) for k, x in sorted(rule_v.items())},
                 note="六類市值加總＝13F 股票部位市值（holdings 檔 recon.equity）；比例＝該類市值 ÷ 分母")
    return dict(w=w, v={c: round(val[c]) for c, _ in CLASSES}, unres=(unres / eq if eq else None), unres_value=round(unres),
                other_subs={s.split(":", 1)[1]: round(x) for s, x in sub_v.items() if s.startswith("other:")}, classes=C, recon=recon)


# ── 「看到什麼」：規則句（不寫原因） ──
def fpct(v):
    if v is None:
        return "—"
    if v == 0:
        return "0%"
    a = abs(v)
    t = f"{100 * a:.0f}%" if a >= 0.1 else f"{100 * a:.1f}%" if a >= 0.001 else f"{100 * a:.2f}%"
    return ("−" + t) if v < 0 and t.strip("0.%") else t


def see_series(pts, what, small=4):
    """pts＝[(標籤, 值)] 依時間排；what＝「13F 看穿後的債市比重」之類。"""
    P = [(lab, v) for lab, v in pts if v is not None]
    if not P:
        return f"{what}：沒有資料。"
    if len(P) == 1:
        return f"{what}：只有 1 期（{P[0][0]} {fpct(P[0][1])}），畫不出變化。"
    if all(v == 0 for _, v in P):
        return f"{what}：{P[0][0]}～{P[-1][0]} 每一期都是 0%（這個來源裡沒有這一類）。"
    if max(v for _, v in P) - min(v for _, v in P) < 0.0005:      # 幾乎不變（最高−最低 < 0.05 個百分點）：一句就好（2026-11-27）
        return f"{what}：{P[0][0]}～{P[-1][0]} 每一期都是 {fpct(P[-1][1])}。"
    hi = max(P, key=lambda t: t[1])
    lo = min(P, key=lambda t: t[1])
    jumps = [(P[i + 1][1] - P[i][1], P[i][0], P[i + 1][0]) for i in range(len(P) - 1)]
    j = max(jumps, key=lambda t: abs(t[0]))
    t = (f"{what}：{P[0][0]} {fpct(P[0][1])} → {P[-1][0]} {fpct(P[-1][1])}；最高 {hi[0]} {fpct(hi[1])}、最低 {lo[0]} {fpct(lo[1])}；"
         f"相鄰兩期變化最大的是 {j[1]} → {j[2]}（{'+' if j[0] >= 0 else '−'}{abs(100 * j[0]):.1f} 個百分點）。")
    if len(P) < small:
        t += f"只有 {len(P)} 期，樣本少。"
    return t


def xpos(date):
    """期末日期 → 橫軸位置（刻度＝各年 12 月底：2025-12-31 → 2025.0、2026-09-30 → 2025.75）。"""
    s = str(date)
    return int(s[:4]) + (int(s[5:7]) - 12) / 12 if len(s) >= 7 else float(s[:4])


def plabel(Y):
    return f"{Y['year']} 年底" if not Y["not_q4"] else f"{Y['report'][:7]}{'（最新一季）' if Y.get('latest') else ''}"


# ── N-PORT ──
def nport_part(np_inst):
    """N-PORT 家級逐季 → dict(series, latest, prov)；usdx 併進 fx；cash 也進來。比例用原始金額重算（site.json 的 _pct 是四捨五入到 4 位）。"""
    fam = (np_inst or {}).get("family") or []
    if not fam:
        return None
    ser = []
    for f in fam:
        nav = f["nav"] or None
        m = {}
        for mk in MARKETS:
            src = [mk, "usdx"] if mk == "fx" else [mk]
            lo = sum(f["markets"][k]["long"] or 0 for k in src if k in f["markets"])
            sh = sum(f["markets"][k]["short"] or 0 for k in src if k in f["markets"])
            m[mk] = [lo / nav if nav else None, sh / nav if nav else None, (lo - sh) / nav if nav else None, round(lo), round(sh)]
        ser.append(dict(q=f["q"], x=int(f["q"][:4]) + (3 * int(f["q"][-1]) - 12) / 12, n_funds=f["n_funds"], nav=f["nav"], funds=f["funds"], reports=f.get("reports"), m=m,
                        usdx=[f["markets"].get("usdx", {}).get("long", 0), f["markets"].get("usdx", {}).get("short", 0)]))
    dq = np_inst.get("default_q")
    L = next((s for s in ser if s["q"] == dq), ser[-1])
    return dict(series=ser, latest_q=L["q"], latest=L, n_q=len(ser))


def nport_see(ser, mk):
    zh = CLASS_ZH[mk]
    P = [(s["q"], s["m"][mk]) for s in ser if s["m"][mk][0] is not None]
    if not P:
        return f"N-PORT {zh}：沒有資料。"
    if len(P) == 1:
        q, (lo, sh, nt, *_r) = P[0]
        return f"N-PORT {zh}：只有 1 季（{q}：多 {fpct(lo)}、空 {fpct(sh)}、淨 {fpct(nt)}），畫不出變化。"
    (q0, a), (q1, b) = P[0], P[-1]
    if max(abs(v) for _, m in P for v in m[:2]) < 0.0005:
        return f"N-PORT {zh}：{q0}～{q1} 每一季多空都是 0%。"
    hi = max(P, key=lambda t: t[1][2])
    lo = min(P, key=lambda t: t[1][2])
    t = (f"N-PORT {zh}名目（占淨資產）：{q0}→{q1} 多方 {fpct(a[0])} → {fpct(b[0])}、空方 {fpct(a[1])} → {fpct(b[1])}、淨 {fpct(a[2])} → {fpct(b[2])}；"
         f"淨部位最高 {hi[0]} {fpct(hi[1][2])}、最低 {lo[0]} {fpct(lo[1][2])}。")
    nf = sorted({s["n_funds"] for s in ser})
    if len(nf) > 1:
        t += f"每季納入的基金 {nf[0]}～{nf[-1]} 檔，比例會跟著組成變。"
    if len(P) < 4:
        t += f"只有 {len(P)} 季，樣本少。"
    return t


# ── 波克夏資產負債表 ──
def bs_part(bs):
    Y = (bs or {}).get("years") or []
    if not Y:
        return None
    ser = []
    for b in Y:
        A = b["assets"]
        v = dict(cash=b["cash"], tbills=b["tbills"], fixed=b["parts"]["fixed"], equity=b["parts"]["equity"], eqm=b["parts"]["eqm"], rest=b["parts"]["rest"])
        pct = {k: x / A for k, x in v.items()}
        ser.append(dict(year=b["year"], x=float(b["year"]), assets=A, acc=b["acc"], url=b["url"], v={k: round(x) for k, x in v.items()}, pct=pct,
                        recon=dict(sum_pct=sum(pct.values()), cashtb=b["parts"]["cashtb"], cashtb_ok=abs(b["cash"] + b["tbills"] - b["parts"]["cashtb"]) <= 1,
                                   note="現金＋國庫券＋固定到期＋上市股票＋權益法＋其餘＝總資產")))
    return dict(series=ser)


def bond_notes(N):
    """brk_bs.load_notes 的結果 → 債市「看標的」的資料：逐年各類（列名照年報原文）公允價值、占附註合計比例、對資產負債表的差。"""
    if not N:
        return None
    ok = [r for r in N if r.get("rows")]
    years = []
    for r in N:
        e = dict(year=r["year"], acc=r["acc"], page=r.get("page"), url=r.get("url"), why=r.get("why"))
        if r.get("rows"):
            T = r["total"]
            e.update(rows=[[x["label"], x["group"], round(x["fv"]), (x["fv"] / T) if T else None] for x in r["rows"]], total=round(T), sum_gap=r["sum_gap"],
                     bs_fixed=round(r["bs_fixed"]) if r.get("bs_fixed") is not None else None, bs_gap=r.get("bs_gap"), bs_note=r.get("bs_note"))
        years.append(e)
    labels = []
    for r in ok:
        for x in r["rows"]:
            if x["label"] not in labels:
                labels.append(x["label"])
    see = None
    if ok:
        L = ok[-1]
        big = max(L["rows"], key=lambda x: x["fv"])
        lab = big["label"]
        pts = [(str(r["year"]), sum(x["fv"] for x in r["rows"] if x["label"] == lab) / r["total"]) for r in ok if any(x["label"] == lab for x in r["rows"])]
        see = (f"{L['year']} 年底附註合計 {I._fmt_usd(L['total'])}：" + "、".join(f"{x['label']} {fpct(x['fv'] / L['total'])}" for x in L["rows"]) + "。"
               + see_series(pts, f"最大的一類「{lab}」占附註合計"))
    first = {}
    for r in ok:
        for x in r["rows"]:
            first.setdefault(x["label"], r["year"])
    gone = {lab: max(r["year"] for r in ok if any(x["label"] == lab for x in r["rows"])) for lab in labels}
    changes = [f"「{lab}」{first[lab]}～{gone[lab]} 年" for lab in labels if first[lab] != ok[0]["year"] or gone[lab] != ok[-1]["year"]] if ok else []
    return dict(years=years, labels=labels, see=see, bad=[dict(year=r["year"], why=r["why"]) for r in N if not r.get("rows")],
                label_note=("列名照年報原文、不合併改名；歷年列名不同：" + "；".join(changes) + "。") if changes else "列名照年報原文。",
                how="10-K 附註「Investments in fixed maturity securities」依類型的表，當年底那一段的 Fair Value 欄；比例＝該類 ÷ 附註合計（不是 ÷ 總資產）",
                recon_note="附註合計 vs 資產負債表的固定到期證券（gfd/brk_bs.py）；差超過 1% 的年份寫原因")


def bs_see(ser, keys, what):
    return see_series([(f"{s['year']}", sum(s["pct"][k] for k in keys)) for s in ser], what)


# ── 組合每家 ──
def _prov13(Y):
    p = dict(Y["prov"])
    p.update(denom="13F 股票部位市值（股票＋ETF＋可轉債，不含選擇權）", how="每一列依 settings/etf_asset_class.toml 分類（個股＝股市、PRN＝債市、基金看名稱與 titleOfClass）；比例＝該類市值 ÷ 分母")
    return p


def inst_five(x, F13, NP, BSp, rules_sha):
    """一家 → profiles.json 的 five（小）。F13＝[期]（period() 的結果加上年份與來源）。"""
    mk_rows = []
    f13s = [dict(year=Y["year"], report=Y["report"], x=xpos(Y["report"]), latest=Y["latest"], not_q4=Y["not_q4"], label=plabel(Y), eq=Y["recon"]["equity"],
                 w={c: (round(v, 6) if v is not None else None) for c, v in Y["w"].items()}, unres=round(Y["unres"] or 0, 6)) for Y in F13]
    last = F13[-1] if F13 else None
    for mk in MARKETS:
        zh = CLASS_ZH[mk]
        S = []
        if last:
            e = dict(kind="13f", label="13F（看穿 ETF）", value=last["w"][mk], usd=last["v"][mk], date=last["report"], n=last["classes"][mk]["n"],
                     denom=f"13F 股票部位市值 {I._fmt_usd(last['recon']['equity'])}（{last['report']}）",
                     see=see_series([(plabel(Y), Y["w"][mk]) for Y in F13], f"13F 看穿 ETF 後的{zh}比重"), prov=_prov13(last))
            if mk == "equity":
                c = last["classes"]["equity"]
                e["sub"] = f"其中個股 {fpct(c['stock_value'] / last['recon']['equity'] if last['recon']['equity'] else None)}、股票型 ETF {fpct((c['value'] - c['stock_value']) / last['recon']['equity'] if last['recon']['equity'] else None)}"
            elif mk == "bond":
                sv = last["classes"]["bond"]["subs"]
                e["sub"] = f"其中 PRN（多為可轉債）{fpct(sv.get('prn', 0) / last['recon']['equity'] if last['recon']['equity'] else None)}、債券 ETF {fpct(sv.get('etf', 0) / last['recon']['equity'] if last['recon']['equity'] else None)}"
            e["flat0"] = all(Y["w"][mk] == 0 for Y in F13)          # 整條序列都是 0：網頁不畫圖（2026-11-27）
            S.append(e)
        if NP:
            L = NP["latest"]
            lo, sh, nt, lusd, susd = L["m"][mk]
            e = dict(kind="nport", label=f"N-PORT 公開基金（{L['n_funds']} 檔）", long=lo, short=sh, net=nt, long_usd=lusd, short_usd=susd, date=L["q"],
                     denom=f"這 {L['n_funds']} 檔基金淨資產合計 {I._fmt_usd(L['nav'])}（{L['q']}）", see=nport_see(NP["series"], mk),
                     prov=dict(src="N-PORT-P", period=L["q"], reports=L.get("reports"), denom="這幾檔公開基金淨資產（netAssets）合計",
                               how="各基金名目曝險（gfd/nport.py exposures）相加 ÷ 淨資產相加；多、空分開，淨＝多−空" + ("；美元指數期貨（usdx）併進匯市" if mk == "fx" else "")))
            if mk == "fx":
                e["sub"] = f"含美元指數期貨 多 {I._fmt_usd(L['usdx'][0])}／空 {I._fmt_usd(L['usdx'][1])}" if (L["usdx"][0] or L["usdx"][1]) else "美元指數期貨（併進匯市）這一季是 0"
            e["flat0"] = all(not (s["m"][mk][0] or s["m"][mk][1]) for s in NP["series"])
            S.append(e)
        if BSp:
            b = BSp["series"][-1]
            A = b["assets"]
            pv = dict(src="10-K R 頁", acc=b["acc"], url=b["url"], period=f"{b['year']}-12-31", denom="總資產", how="各科目 ÷ Total assets")
            if mk == "equity":
                S.append(dict(kind="bs", label="資產負債表", value=b["pct"]["equity"] + b["pct"]["eqm"], usd=b["v"]["equity"] + b["v"]["eqm"], date=f"{b['year']}-12-31",
                              parts=[["上市股票（權益證券）", b["pct"]["equity"], b["v"]["equity"]], ["權益法投資", b["pct"]["eqm"], b["v"]["eqm"]]],
                              denom=f"總資產 {I._fmt_usd(A)}（{b['year']} 年底）", see=bs_see(BSp["series"], ("equity", "eqm"), "資產負債表的上市股票＋權益法投資占總資產"), prov=pv))
            elif mk == "bond":
                S.append(dict(kind="bs", label="資產負債表", value=b["pct"]["fixed"], usd=b["v"]["fixed"], date=f"{b['year']}-12-31",
                              denom=f"總資產 {I._fmt_usd(A)}（{b['year']} 年底）", see=bs_see(BSp["series"], ("fixed",), "資產負債表的固定到期證券（債券）占總資產"), prov=pv,
                              sub=BSp.get("bond_sub") or "依發行人類別的拆分：10-K 附註解析不出（見看標的）"))
            elif mk == "cash":
                S.append(dict(kind="bs", label="資產負債表", value=b["pct"]["cash"] + b["pct"]["tbills"], usd=b["v"]["cash"] + b["v"]["tbills"], date=f"{b['year']}-12-31",
                              parts=[["現金及約當現金", b["pct"]["cash"], b["v"]["cash"]], ["短期美國國庫券", b["pct"]["tbills"], b["v"]["tbills"]]],
                              denom=f"總資產 {I._fmt_usd(A)}（{b['year']} 年底）", see=bs_see(BSp["series"], ("cash", "tbills"), "資產負債表的現金＋國庫券占總資產"), prov=pv,
                              sub="2015 年度以前國庫券沒有單獨一列（含在現金及約當現金裡），2016 年度起才分開列"))
            else:
                S.append(dict(kind="bs", label="資產負債表", none=BS_NOTE[mk], date=f"{b['year']}-12-31"))
        real = [s for s in S if s["kind"] != "13f" and not s.get("none")]
        gap = None
        if not S:
            gap = NO_SOURCE
        elif mk != "equity" and not real:
            gap = (f"13F 只看得到 ETF 形式的{zh}部位；真正的{zh}部位（" + dict(bond="直接持有的債券、利率期貨與交換", fx="外匯遠期、期貨與交換", commodity="商品期貨與交換",
                   cash="現金、附買回、貨幣市場帳戶")[mk] + "）" + NO_SOURCE)
        mk_rows.append(dict(id=mk, label=zh, sources=S, gap=gap))
    rest = None
    if BSp:
        b = BSp["series"][-1]
        rest = dict(label="其餘（營運事業資產：鐵路、電力與能源、製造零售的應收、存貨、廠房設備、商譽等）", value=b["pct"]["rest"], usd=b["v"]["rest"], date=f"{b['year']}-12-31",
                    see=bs_see(BSp["series"], ("rest",), "資產負債表的其餘（營運事業）占總資產"), sum_pct=b["recon"]["sum_pct"])
    oth = None
    if last:
        o = last["classes"]["other"]
        rv = last["recon"]["rules"]
        eq = last["recon"]["equity"] or None
        oth = dict(value=last["w"]["other"], usd=o["value"], unres=last["unres"], date=last["report"],
                   parts={k: (rv.get(k, 0) / eq if eq else None) for k in ("crypto-trust", "crypto-fund", "vix", "multi-asset", "unresolved")},
                   see=see_series([(plabel(Y), Y["unres"]) for Y in F13], "13F 的「基金未細分」比重"))
    return dict(version=VERSION, rules_sha=rules_sha, premise=PREMISE, markets=mk_rows, rest=rest, other13=oth,
                f13=dict(series=f13s, denom="13F 股票部位市值（股票＋ETF＋可轉債，不含選擇權）", note="每年年底＋最新一季；橫軸刻度＝各年 12 月底；最後一點若不是年底（最新一季）不和前一點連線。") if F13 else None,
                nport=dict(series=[dict(q=s["q"], x=s["x"], n_funds=s["n_funds"], nav=s["nav"], m={k: [round(v, 6) if v is not None else None for v in s["m"][k][:3]] for k in MARKETS}) for s in NP["series"]],
                           latest_q=NP["latest_q"], funds=NP["latest"]["funds"], note="每季多方、空方、淨（多−空）名目占這幾檔基金淨資產合計；美元指數期貨併進匯市；可以超過 100%。") if NP else None,
                bs=dict(series=[dict(year=s["year"], x=s["x"], pct={k: round(v, 6) for k, v in s["pct"].items()}, assets=s["assets"]) for s in BSp["series"]],
                        note="橫軸年底、縱軸占總資產；帳面價值（權益法投資與營運事業是帳面成本）。") if BSp else None)


def trim_file(Fd, limit=MAX_BYTES, keep_recent=3, small=10):
    def size():
        return len(json.dumps(Fd, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    cut = []
    ps = Fd["f13"]["periods"]
    for P in ps[:max(0, len(ps) - keep_recent)]:
        if size() <= limit:
            break
        for c in P["classes"].values():
            c["rows"] = c["rows"][:small]
        P["trimmed"] = True
        cut.append(P["year"])
    Fd["trimmed_years"] = cut
    Fd["bytes"] = size()
    return cut


def build_all(insts, H, keep, raw, focus, log=print, rules_path=RULES):
    """profiles payload 的最後一步：每家 x['five']、five_<key>.json 內容、覆核表列、跨機構摘要（five_site）。"""
    from . import inst_alloc as AL
    R = load_rules(rules_path)
    S = AL._src_paths(raw)
    npsite = AL._load(S["nport_site"]) or {}
    npby = {i["key"]: i for i in npsite.get("institutions") or []}
    LT = LookThrough(R, keep["stock"].values())
    files, unres_rows, stats = {}, [], collections.Counter()
    meta = {}
    for (k, y), st in keep["stock"].items():
        for kk, v in st.items():
            if kk.endswith(":PRN"):
                continue
            c, rid = LT.classify(kk)
            if rid == "stock":
                continue
            m = meta.setdefault(kk, dict(maxv=0.0, at="", insts=set(), n=0, cusip=v.get("cusip") or kk, best=("", "")))
            m["insts"].add(k)
            m["n"] += 1
            if v["value"] > m["maxv"]:
                m.update(maxv=v["value"], at=f"{k} {y}")
            stats[rid] += v["value"]
    for x in insts:
        k = x["key"]
        Fh = H.get(k) or {}
        stock = {y: keep["stock"][(kk, y)] for (kk, y) in keep["stock"] if kk == k}
        F13 = []
        for Yh in Fh.get("years") or []:
            P = period(stock[Yh["year"]], LT)
            P.update(year=Yh["year"], report=Yh["report"], filed=Yh["filed"], not_q4=Yh["not_q4"], latest=Yh["latest"], prov=Yh["prov"])
            P["recon"].update(holdings_equity=Yh["recon"]["equity"], equity_ok=P["recon"]["equity"] == Yh["recon"]["equity"])
            F13.append(P)
            if k in focus and Yh["year"] >= UNRES_FROM and (P["unres"] or 0) >= UNRES_MAX:
                unres_rows.append(dict(key=k, label=x["label"], year=Yh["year"], report=Yh["report"], unres=P["unres"], usd=P["unres_value"],
                                       top=[r[:2] + [r[2]] for r in P["classes"]["other"]["rows"] if r[5] == "unresolved"][:5]))
        NP = nport_part(npby.get(k))
        BSp = bs_part(x.get("bs")) if k == "berkshire" else None
        BN = None
        if BSp:                 # 2026-11-27（規格 M 第二階段）：債券依類型（10-K 附註全文頁，只讀快取）
            from . import brk_bs as BS
            BN = bond_notes(BS.load_notes(S["bs_raw"], subs=raw, bs_years=(x.get("bs") or {}).get("years")))
            L = next((y for y in reversed((BN or {}).get("years") or []) if y.get("rows")), None)
            if L:
                BSp["bond_sub"] = f"附註依類型（{L['year']} 年底，÷附註合計 {I._fmt_usd(L['total'])}）：" + "、".join(f"{r[0]} {fpct(r[3])}" for r in L["rows"])
        x["five"] = inst_five(x, F13, NP, BSp, R["sha"])
        Fd = dict(version=VERSION, key=k, label=x["label"], top=TOP, rules_sha=R["sha"],
                  f13=dict(periods=[dict(year=P["year"], report=P["report"], filed=P["filed"], latest=P["latest"], not_q4=P["not_q4"], label=plabel(P), prov=_prov13(P),
                                         classes=P["classes"], recon=P["recon"], unres=P["unres"], trimmed=False) for P in F13],
                           note=f"每期每個市場列前 {TOP} 大（股市只列股票型 ETF；個股見 13F 持股明細卡）；列＝[名稱, titleOfClass, 市值, 占 13F, CUSIP, 判定規則]。"),
                  nport_note="N-PORT 的標的明細沿用 holdings_<機構>.json 的 nport.funds[].groups（每檔基金最新一季、各市場多空前 30 筆；含現金類、美元指數期貨另列）。" if NP else None,
                  bs=dict(years=[dict(year=s["year"], assets=s["assets"], acc=s["acc"], url=s["url"], **s["v"], recon=s["recon"]) for s in BSp["series"]], bond_notes=BN) if BSp else None)
        trim_file(Fd)
        files[k] = Fd
        x["five"]["detail"] = dict(bytes=Fd["bytes"], trimmed=Fd["trimmed_years"])
    # 覆核表
    review = []
    for kk, m in sorted(meta.items(), key=lambda kv: (-kv[1]["maxv"], kv[0])):
        D = LT.decide(kk)
        V = LT.var[kk]
        best = max(V, key=lambda t: (V[t], t)) if V else ""
        nm, _, tl = best.partition(" | ")
        review.append(dict(cusip=m["cusip"], cusip8=kk, name=nm, title=tl, cls=D["cls"], cls_zh=CLASS_ZH[D["cls"]], rule=D["rule"], why=D["why"], matched=D["text"],
                           max_usd=round(m["maxv"]), max_at=m["at"], insts=",".join(sorted(m["insts"])), n_periods=m["n"], n_variants=len(V),
                           conflict="、".join(CLASS_ZH[c] for c in D["conflict"]), is_fund="是" if D["fund"] else "否（規則 scope=any）"))
    fund_v = sum(stats.values())
    rule_stats = [dict(id=r["id"], cls=r["cls"], why=r["why"], n_cusip=sum(1 for v in review if v["rule"] == r["id"]), value=round(stats.get(r["id"], 0)))
                  for r in R["rules"]] + [dict(id="unresolved", cls="other", why="基金未細分", n_cusip=sum(1 for v in review if v["rule"] == "unresolved"), value=round(stats.get("unresolved", 0)))] \
        + [dict(id="cusip", cls="—", why="CUSIP 覆寫", n_cusip=sum(1 for v in review if v["rule"].startswith("cusip:")), value=round(sum(x for k, x in stats.items() if k.startswith("cusip:"))))]
    unres_max = {}
    for x in insts:
        if x["key"] in focus and x.get("five") and x["five"]["f13"]:
            ys = [s for s in x["five"]["f13"]["series"] if s["year"] >= UNRES_FROM]
            if ys:
                mx = max(ys, key=lambda s: s["unres"])
                unres_max[x["key"]] = dict(year=mx["year"], report=mx["report"], unres=mx["unres"])
    site = dict(version=VERSION, rules_sha=R["sha"], rules_file="settings/etf_asset_class.toml", premise=PREMISE, no_source=NO_SOURCE, unres_max=UNRES_MAX, unres_from=UNRES_FROM,
                unres_over=unres_rows, unres_focus_max=unres_max, rule_stats=rule_stats, fund_value=round(fund_v),
                coverage=(1 - stats.get("unresolved", 0) / fund_v) if fund_v else None, n_review=len(review),
                note="覆蓋率＝所有機構年裡「被規則（或 CUSIP 覆寫）分到某一類」的基金市值 ÷ 基金市值合計（同一檔重複出現在不同機構年會重複算）。")
    log(f"[five] 五大市場：{len(files)} 家；基金 CUSIP {len(review)} 個、規則覆蓋 {100 * (site['coverage'] or 0):.2f}% 的基金市值；focus 基金未細分 ≥ {100 * UNRES_MAX:.0f}% 的機構年 {len(unres_rows)} 個")
    return files, site, review


REVIEW_COLS = [("cusip", "CUSIP"), ("name", "名稱"), ("title", "titleOfClass"), ("cls_zh", "判到哪一類"), ("cls", "class"), ("rule", "命中規則"), ("why", "規則說明"),
               ("matched", "用來判定的寫法"), ("max_usd", "歷年最大市值（美元）"), ("max_at", "最大市值在哪家哪年"), ("insts", "出現在哪幾家"), ("n_periods", "出現期數（機構年）"),
               ("n_variants", "寫法數"), ("conflict", "寫法衝突（其他寫法判到的類別）"), ("is_fund", "產業分類是否為基金")]


def review_csv(review):
    b = io.StringIO()
    w = csv.writer(b, lineterminator="\n")
    w.writerow([z for _, z in REVIEW_COLS])
    for r in review:
        w.writerow([r[k] for k, _ in REVIEW_COLS])
    return b.getvalue()


def write(files, review, out):
    out = pathlib.Path(out)
    keep = set()
    for k, Fd in files.items():
        p = out / f"five_{k}.json"
        I._atomic(p, json.dumps(Fd, ensure_ascii=False, separators=(",", ":")))
        keep.add(p.name)
    for p in out.glob("five_*.json"):
        if p.name not in keep:
            p.unlink()
    I._atomic(out / REVIEW_NAME, "﻿" + review_csv(review))


def fingerprint_parts(rules_path=RULES):
    p = pathlib.Path(rules_path)
    return [VERSION, p.read_text(encoding="utf-8") if p.exists() else "none", pathlib.Path(__file__).read_text(encoding="utf-8")]


# ── Markdown（讀已產出的檔） ──
def md(out=I.OUT):
    out = pathlib.Path(out)
    P = json.loads((out / "profiles.json").read_text(encoding="utf-8"))
    S = P.get("five_site")
    if not S:
        return "# 五大市場\n\n這個版本的 profiles.json 沒有 five（先跑 python3 gfd.py analyze）。"
    focus = P.get("focus") or []
    by = {x["key"]: x for x in P["institutions"]}
    L = ["# 五大市場：比例、走勢與標的（13F 看穿 ETF／N-PORT 公開基金／波克夏資產負債表）", "", f"規則表 {S['rules_file']}（sha {S['rules_sha']}）、程式版本 {S['version']}。", ""]
    L += [f"> {t}" for t in S["premise"]]
    L += ["", "## focus 五家各市場最新比例（每格各自的分母；不同欄不能相加）", ""]
    rows = []
    for k in focus:
        x = by.get(k)
        V = (x or {}).get("five")
        if not V:
            continue
        for m in V["markets"]:
            c = {s["kind"]: s for s in m["sources"]}
            f = c.get("13f")
            n = c.get("nport")
            b = c.get("bs")
            rows.append([x["label"], m["label"],
                         f"{fpct(f['value'])}（{f['date']}）" if f else "—",
                         f"多 {fpct(n['long'])}／空 {fpct(n['short'])}／淨 {fpct(n['net'])}（{n['date']}）" if n else "—",
                         ("—（" + b["none"][:18] + "…）" if b.get("none") else f"{fpct(b['value'])}（{b['date']}）") if b else "—"])
    L += I._md_table(["機構", "市場", "13F 看穿 ETF（÷13F 股票部位）", "N-PORT 公開基金（÷基金淨資產）", "資產負債表（÷總資產）"], rows)
    L += ["", "沒有任何來源（或只有 13F 的 ETF 部位）的格子，網頁寫：" + S["no_source"]]
    L += ["", f"## 「基金未細分」占 13F ≥ {100 * S['unres_max']:.0f}% 的機構年（focus 五家、{S['unres_from']} 年以後）", ""]
    if S["unres_over"]:
        L += I._md_table(["機構", "期", "未細分", "金額", "最大的幾檔"], [[r["label"], r["report"], fpct(r["unres"]), I._fmt_usd(r["usd"]), "；".join(f"{a} {b}" for a, b, *_ in r["top"])] for r in S["unres_over"]])
    else:
        L.append("沒有。各家 2010 年以後最高的一期：" + "；".join(f"{by[k]['label']} {v['report']} {fpct(v['unres'])}" for k, v in S["unres_focus_max"].items()) + "。")
    L += ["", "## 規則表覆蓋率", "", f"基金 CUSIP {S['n_review']:,} 個；被規則分到某一類的基金市值占 {100 * (S['coverage'] or 0):.2f}%。{S['note']}", ""]
    L += I._md_table(["規則", "類別", "CUSIP 數", "命中市值（各機構年加總）", "說明"],
                     [[r["id"], CLASS_ZH.get(r["cls"], r["cls"]), r["n_cusip"], I._fmt_usd(r["value"]), r["why"][:40]] for r in S["rule_stats"]])
    L += ["", "## 每家 13F 最新一期六類（看穿 ETF；÷13F 股票部位）", ""]
    rows = []
    for x in P["institutions"]:
        V = x.get("five")
        if not V or not V.get("f13"):
            continue
        s = V["f13"]["series"][-1]
        rows.append([x["label"] + ("（focus）" if x["key"] in focus else ""), s["report"]] + [fpct(s["w"][c]) for c, _ in CLASSES] + [fpct(s["unres"]), fpct(sum(s["w"].values()))])
    L += I._md_table(["機構", "期", *[z for _, z in CLASSES], "其中未細分", "六類加總"], rows)
    return "\n".join(L)


# ── 自我測試（封閉：假資料，不連網、不寫正式 data/） ──
def selftest(check=None):
    ok = True

    def chk(cond, msg):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + msg)
        ok &= bool(cond)
    check = check or chk
    R = load_rules()
    for r in R["rules"]:
        nm, _, tl = r["example"].partition(" | ")
        t = norm_text(nm, tl)
        h = first_rule(R, t, True)
        check(h is not None and h["id"] == r["id"], f"規則 {r['id']}（{CLASS_ZH[r['cls']]}）的測例「{r['example']}」命中這一條（實際：{h and h['id']}）")
        if r["scope"] == "any":
            h2 = first_rule(R, t, False)
            check(h2 is not None and h2["id"] == r["id"], f"規則 {r['id']} scope=any：不是基金的列也會命中")
    check(R["fund_issuer"] is not None and all(fund_name(R, norm_text(*e.split(" | ", 1))) for e in R["fund_ex"]) and not any(fund_name(R, norm_text(*e.split(" | ", 1))) for e in R["fund_not"]),
          f"[fund_issuer]：ETF 發行信託名稱 {len(R['fund_ex'])} 個測例都認成基金、一般公司（REIT、權利信託、銀行）{len(R['fund_not'])} 個都不中")
    # 2026-11-27 獨立稽核找到的八檔（產業分類沒認出是基金）：真實申報的寫法，假產業一律「不是基金」
    au = [("SCHWAB STRATEGIC TR", "SHT TM US TRES", "bond"), ("SCHWAB STRATEGIC TR", "INTRM TRM TRES", "bond"), ("SCHWAB STRATEGIC TR", "US AGGREGATE B", "bond"),
          ("GLOBAL X FDS", "1-3 MONTH T-BILL", "cash"), ("J P MORGAN EXCHANGE TRADED F", "MORTGAGE BACKED", "bond"), ("PACER FDS TR", "TRENDPILOT US BD", "bond"),
          ("SIMPLIFY EXCHANGE TRADED FUN", "VOLATILITY PREM", "other"), ("J P MORGAN EXCHANGE TRADED F", "BETABUILDERS EUR", "equity")]
    sta = {f"Z{i:07d}": dict(name=n, cls=c, value=1.0, shares=1.0, cusip=f"Z{i:07d}1") for i, (n, c, _) in enumerate(au)}
    LTa = LookThrough(R, [sta], sector=lambda n, c, cu: "科技")
    got = [LTa.decide(f"Z{i:07d}") for i in range(len(au))]
    check(all(g["cls"] == w and g["fund"] and g["rule"] not in ("stock", "unresolved") for g, (_, _, w) in zip(got, au)),
          f"稽核八檔：發行人名稱認成基金後依規則分類（不是個股）{[(g['cls'], g['rule']) for g in got]}")
    check(len({r["id"] for r in R["rules"]}) == len(R["rules"]) and all(r["cls"] in CLASS_ZH for r in R["rules"]), f"規則表 {len(R['rules'])} 條：id 不重複、類別都認得")
    sec = lambda n, c, cu: FUND if cu.startswith("F") else "科技"   # noqa: E731   假產業：CUSIP 開頭 F＝基金
    S = lambda name, cls, v, cus: dict(name=name, cls=cls, value=v, shares=1.0, cusip=cus)   # noqa: E731
    st = {"A0000001": S("APPLE INC", "COM", 500.0, "A00000011"),
          "F0000001": S("SPDR S&P 500 ETF TR", "TR UNIT", 100.0, "F00000011"),
          "F0000002": S("ISHARES TR", "20 YR TR BD ETF", 80.0, "F00000021"),
          "F0000003": S("SPDR GOLD TR", "GOLD SHS", 60.0, "F00000031"),
          "F0000004": S("INVESCO CURRENCYSHARES JAPAN", "JAPANESE YEN", 40.0, "F00000041"),
          "F0000005": S("SPDR SER TR", "BLOOMBERG 1-3 MO", 50.0, "F00000051"),
          "F0000006": S("ISHARES TR", "", 30.0, "F00000061"),              # title 判不出 → other（未細分），不當股票
          "F0000007": S("ISHARES BITCOIN TRUST ETF", "SHS BEN INT", 20.0, "F00000071"),
          "B0000001:PRN": S("MICROSOFT CORP", "NOTE 1.0% 2030", 70.0, "B00000011"),
          "A0000002": S("FIDELITY WISE ORIGIN BITCOIN", "SHS", 10.0, "A00000021"),   # 不是基金的列：scope=any 的規則照樣命中
          "A0000003": S("GOLDMAN SACHS GROUP INC", "COM", 40.0, "A00000031")}
    LT = LookThrough(R, [st], sector=sec)
    P = period(st, LT)
    eq = sum(v["value"] for v in st.values())
    check(abs(P["recon"]["w_sum"] - 1) < 1e-12 and P["recon"]["sum_value"] == round(eq) and abs(sum(P["w"].values()) - 1) < 1e-12, f"六類加總 100%、六類市值加總＝分母 {P['recon']['w_sum']}")
    check(LT.classify("F0000006") == ("other", "unresolved") and abs(P["unres"] - 30 / eq) < 1e-12, "title 判不出 → other（基金未細分），不預設當股票")
    check(LT.classify("B0000001:PRN") == ("bond", "prn") and P["classes"]["bond"]["subs"].get("prn") == 70, "PRN → 債市")
    check(LT.classify("A0000002") == ("other", "crypto-trust") and LT.classify("A0000003") == ("equity", "stock"), "不是基金的列：只有 scope=any 的規則會比；其餘是個股")
    want = dict(equity=(500 + 100 + 40) / eq, bond=(80 + 70) / eq, fx=40 / eq, commodity=60 / eq, cash=50 / eq, other=(30 + 20 + 10) / eq)
    check(all(abs(P["w"][c] - want[c]) < 1e-12 for c in want), f"六類手算相符 {P['w']}")
    check(P["classes"]["equity"]["n_stock"] == 2 and P["classes"]["equity"]["stock_value"] == 540 and [r[4] for r in P["classes"]["equity"]["rows"]] == ["F00000011"],
          "股市明細只列股票型 ETF，個股只算檔數與合計")
    # 同一個 CUSIP 不同年份寫法不同：取規則表排在最前面的那條，並標寫法衝突
    st2 = {"F0000009": S("ISHARES TR", "MSCI EMG MKT", 10.0, "F00000091")}
    st3 = {"F0000009": S("ISHARES TR", "JPMORGAN USD EMG BD", 5.0, "F00000091")}
    LT2 = LookThrough(R, [st2, st3], sector=sec)
    D = LT2.decide("F0000009")
    check(D["cls"] == "bond" and D["conflict"] == ["equity"], f"寫法衝突：取較具體的規則（債券先於股票）並標出衝突 {D}")
    R2 = dict(R, cusip={"F0000006": dict(cls="bond", why="測試覆寫")})
    check(LookThrough(R2, [st], sector=sec).classify("F0000006") == ("bond", "cusip:F0000006"), "CUSIP 覆寫優先於規則")
    # N-PORT：多、空、淨；usdx 併進 fx；cash 進來
    mkt = lambda lo, sh: dict(long=lo, short=sh)   # noqa: E731
    fam = [dict(q="2025Q4", nav=100.0, n_funds=2, funds=["a", "b"], markets=dict(fx=mkt(30, 50), usdx=mkt(10, 0), bond=mkt(120, 20), equity=mkt(60, 40), commodity=mkt(5, 1), cash=mkt(25, 0), other=mkt(1, 0))),
           dict(q="2026Q1", nav=200.0, n_funds=3, funds=["a", "b", "c"], markets=dict(fx=mkt(40, 20), usdx=mkt(0, 0), bond=mkt(100, 100), equity=mkt(100, 20), commodity=mkt(0, 0), cash=mkt(60, 0), other=mkt(0, 0)))]
    NP = nport_part(dict(family=fam, default_q="2026Q1"))
    m0 = NP["series"][0]["m"]
    check(abs(m0["fx"][0] - 0.40) < 1e-12 and abs(m0["fx"][1] - 0.50) < 1e-12 and abs(m0["fx"][2] + 0.10) < 1e-12 and abs(m0["cash"][0] - 0.25) < 1e-12
          and abs(NP["latest"]["m"]["equity"][2] - 0.40) < 1e-12 and NP["latest_q"] == "2026Q1" and abs(NP["series"][1]["x"] - 2025.25) < 1e-12,
          "N-PORT：多方％、空方％、淨＝多−空；美元指數期貨併進匯市；現金類進來；季的橫軸位置")
    t = nport_see(NP["series"], "fx")
    check(t.startswith("N-PORT 匯市名目（占淨資產）：2025Q4→2026Q1 多方 40% → 20%、空方 50% → 10%、淨 −10% → 10%") and "2～3 檔" in t and "樣本少" in t, f"N-PORT 規則句 {t}")
    # 波克夏：五類＋其餘＝100%
    bs = dict(years=[dict(year=2024, assets=1000.0, acc="a-1", url="u", cash=50.0, tbills=250.0, parts=dict(cashtb=300.0, fixed=20.0, equity=300.0, eqm=30.0, rest=350.0)),
                     dict(year=2025, assets=1100.0, acc="a-2", url="u2", cash=40.0, tbills=330.0, parts=dict(cashtb=370.0, fixed=15.0, equity=280.0, eqm=35.0, rest=400.0))])
    B = bs_part(bs)
    b = B["series"][-1]
    check(all(abs(s["recon"]["sum_pct"] - 1) < 1e-12 and s["recon"]["cashtb_ok"] for s in B["series"]) and abs(b["pct"]["tbills"] - 330 / 1100) < 1e-12,
          "波克夏：現金、國庫券、固定到期、上市股票、權益法、其餘＝100%（現金與國庫券分開）")
    x = dict(key="berkshire", label="波克夏")
    Yh = dict(year=2025, report="2025-12-31", filed="2026-02-14", not_q4=False, latest=True, prov=dict(src="13F-HR", acc="x-1"))
    P.update(Yh)
    V = inst_five(x, [P], None, B, R["sha"])
    mk = {m["id"]: m for m in V["markets"]}
    eqs = next(s for s in mk["equity"]["sources"] if s["kind"] == "bs")
    cas = next(s for s in mk["cash"]["sources"] if s["kind"] == "bs")
    check(abs(eqs["value"] - 315 / 1100) < 1e-12 and [p[0] for p in eqs["parts"]] == ["上市股票（權益證券）", "權益法投資"] and abs(cas["parts"][1][1] - 330 / 1100) < 1e-12
          and any(s.get("none") for s in mk["fx"]["sources"]) and abs(V["rest"]["value"] - 400 / 1100) < 1e-12
          and abs(sum(s["value"] for m in ("equity", "bond", "cash") for s in mk[m]["sources"] if s["kind"] == "bs") + V["rest"]["value"] - 1) < 1e-12,
          "波克夏五大市場：股市＝上市＋權益法（分開列）、現金拆現金／國庫券、外匯與商品寫明資產負債表沒有、加其餘＝100%")
    V2 = inst_five(dict(key="t", label="T"), [P], None, None, R["sha"])
    g = {m["id"]: m["gap"] for m in V2["markets"]}
    check(g["equity"] is None and all(g[m] and "Form PF 不公開" in g[m] for m in ("bond", "fx", "commodity", "cash")), "只有 13F 的市場：常駐寫「沒有公開資料（Form PF 不公開）」")
    V3 = inst_five(dict(key="t", label="T"), [], None, None, R["sha"])
    check(all(m["gap"] == NO_SOURCE and not m["sources"] for m in V3["markets"]), "完全沒有來源：每個市場都寫沒有公開資料，不留白、不估計")
    N = [dict(year=2023, acc="a-3", page="R13.htm", url="u3", rows=[dict(label="Foreign governments", group=None, fv=60.0), dict(label="Corporate bonds", group=None, fv=30.0),
                                                                   dict(label="Other", group=None, fv=10.0)], total=100.0, sum_gap=0.0, bs_fixed=100.0, bs_gap=0.0, bs_note=None),
         dict(year=2024, acc="a-4", page="R14.htm", url="u4", rows=[], why="表裡找不到 December 31, 2024 一段"),
         dict(year=2025, acc="a-5", page="R14.htm", url="u5", rows=[dict(label="Foreign governments", group=None, fv=70.0), dict(label="Corporate and other", group=None, fv=30.0)],
              total=100.0, sum_gap=0.0, bs_fixed=98.0, bs_gap=100 / 98 - 1, bs_note="x")]
    BN = bond_notes(N)
    check(BN["labels"] == ["Foreign governments", "Corporate bonds", "Other", "Corporate and other"] and BN["bad"] == [dict(year=2024, why="表裡找不到 December 31, 2024 一段")]
          and BN["years"][2]["rows"][0] == ["Foreign governments", None, 70, 0.7] and "Corporate bonds」2023～2023 年" in BN["label_note"]
          and BN["see"].startswith("2025 年底附註合計") and "60% → 2025 70%" in BN["see"],
          f"波克夏債券附註：列名照原文不合併、解析不出的年份照列、比例 ÷ 附註合計、列名變動寫出來 {BN['see']}")
    Pz = [dict(P, w=dict(P["w"], fx=0.0, cash=0.0005), year=2024 + i, report=f"{2024 + i}-12-31", latest=bool(i)) for i in range(2)]
    Vz = {m["id"]: m for m in inst_five(dict(key="t", label="T"), Pz, NP, None, R["sha"])["markets"]}
    fz = {k: next(s for s in Vz[k]["sources"] if s["kind"] == "13f") for k in ("fx", "equity", "cash")}
    nz = {k: next(s for s in Vz[k]["sources"] if s["kind"] == "nport") for k in ("commodity", "fx")}
    check(fz["fx"]["flat0"] and not fz["equity"]["flat0"] and not fz["cash"]["flat0"] and not nz["fx"]["flat0"]
          and nz["commodity"]["flat0"] is False and "每一期都是 0%（這個來源裡沒有這一類）" in fz["fx"]["see"],
          "整條序列都是 0 才標 flat0（網頁不畫圖）；有一點點不是 0 的不標")
    Fam0 = nport_part(dict(family=[dict(fam[0], markets=dict(fam[0]["markets"], commodity=mkt(0, 0)))], default_q="2025Q4"))
    check(inst_five(dict(key="t", label="T"), [], Fam0, None, R["sha"])["markets"][3]["sources"][0]["flat0"], "N-PORT 多空都是 0：flat0")
    check(see_series([("1998 年底", 1.0), ("1999 年底", 0.99996), ("2000 年底", 1.0)], "x") == "x：1998 年底～2000 年底 每一期都是 100%。"
          and see_series([("a", 0.0004), ("b", 0.0004)], "x") == "x：a～b 每一期都是 0.04%。", "幾乎不變（最高−最低 < 0.05 個百分點）：一句「每一期都是 X%」")
    s1 = see_series([("2020 年底", 0.10), ("2021 年底", 0.30), ("2022 年底", 0.05), ("2023 年底", 0.20)], "測試")
    check(s1 == "測試：2020 年底 10% → 2023 年底 20%；最高 2021 年底 30%、最低 2022 年底 5.0%；相鄰兩期變化最大的是 2021 年底 → 2022 年底（−25.0 個百分點）。", f"規則句：起點→終點、最高最低、變化最大的一段 {s1}")
    check("每一期都是 0%" in see_series([("a", 0.0), ("b", 0.0)], "x") and "只有 1 期" in see_series([("a", 0.1)], "x") and "樣本少" in see_series([("a", 0.1), ("b", 0.2)], "x"), "規則句：全 0、只有一期、樣本少")
    check(abs(xpos("2025-12-31") - 2025.0) < 1e-12 and abs(xpos("2026-09-30") - 2025.75) < 1e-12, "橫軸位置：刻度＝12 月底")
    Fd = dict(f13=dict(periods=[dict(year=2000 + i, classes={c: dict(rows=[["n" * 50, "t", 1, 0.1, "c", "r"]] * 30) for c, _ in CLASSES}) for i in range(8)]))
    cut = trim_file(Fd, limit=60000)
    check(cut and cut[0] == 2000 and len(Fd["f13"]["periods"][0]["classes"]["bond"]["rows"]) == 10 and len(Fd["f13"]["periods"][-1]["classes"]["bond"]["rows"]) == 30, f"檔案太大：從最舊的期降到前 10 列 {cut}")
    csvt = review_csv([dict(cusip="F00000011", name="SPDR", title="TR UNIT", cls_zh="股市", cls="equity", rule="equity-index", why="w", matched="m", max_usd=1, max_at="a 2025", insts="a",
                            n_periods=1, n_variants=1, conflict="", is_fund="是")])
    check(csvt.splitlines()[0].startswith("CUSIP,名稱,titleOfClass,判到哪一類") and len(csvt.splitlines()) == 2, "覆核表欄位")
    if check is chk:
        print("ALL PASS" if ok else "SOME FAILED")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="五大市場：13F 看穿 ETF／N-PORT／波克夏資產負債表（只讀快取）")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--md", action="store_true", help="讀已產出的 profiles.json 印摘要")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.md:
        print(md())
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    # `python3 -m gfd.inst_five` 時這個檔是 __main__；一律交給模組本尊執行（同 gfd/inst13f.py 檔尾），全程只有一份狀態。
    from gfd import inst_five as _self
    sys.exit(_self.main())
