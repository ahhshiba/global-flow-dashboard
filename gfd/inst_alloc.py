"""每家機構的「總資產配置（公開看得到的部分）」與標的明細（2026-11-26，規格 J；由 gfd/inst13f_profiles.py 呼叫，只讀快取、不連網）。

事實前提（網頁常駐）：10 家對沖基金沒有公開的整家公司總資產配置（Form PF 只交給監理機關、不公開）。公開看得到的是幾塊拼圖，
各有各的分母與日期，不能相加當成整體：(1) 13F 美股多頭與選擇權；(2) N-PORT 公開基金（只有 AQR、Man、Bridgewater 有）；
(3) 歐洲／英國／日本 ≥ 0.5% 具名空單（比例，不是金額）；(4) 管理資產規模（口徑不一）。只有波克夏有完整的公開資產負債表。

產出（併進 profiles.json；每家的持股明細另寫 data/inst13f/holdings_<key>.json，網頁點到才載入）：
  每家 alloc：看得到多少（每個數字帶 prov＝來源、申報受理號／檔名、期間、分母、怎麼算）、13F 多頭 ÷ 管理資產倍數與規則句、
             資產類別比例（13F／N-PORT／資產負債表三欄、各自的分母）、N-PORT 逐季折線、波克夏資產負債表逐年、規則產生的「看到什麼」。
  跨機構總表 alloc_table（focus 排前面）。
  holdings_<key>.json：每年（含最新一季）13F 持股前 H_TOP 大＋比重 ≥ H_MIN_W 的列、其餘合併一列（依產業拆開）、和前一期比、
             選擇權另列、出清前 EXIT_TOP；N-PORT 每檔基金最新一季依資產類別各「最大 NP_TOP 筆多、NP_TOP 筆空」；每期的對帳值。
對帳值（recon，稽核程式會重算）：13F 加總 vs 封面總值、列數；瀏覽器各列比重＋其他＝100%；產業比重合計＝100%；
  N-PORT 持股市值合計 vs 淨資產、各類多空名目加總 vs site.json；波克夏見 gfd/brk_bs.py。
"""
import collections
import gzip
import json
import pathlib
import re

from . import inst13f as I
from . import brk_bs as BS

VERSION = "alloc-1"
H_TOP, H_MIN_W, H_OLD_TOP = 150, 0.001, 80
H_MAX_BYTES = 2_000_000
OPT_TOP, EXIT_TOP, NP_TOP = 30, 30, 30
KIND = {"new": "N", "add": "A", "cut": "C", "hold": "H", "unsure": "U", "recode": "R"}
KIND_ZH = {"N": "新進", "A": "加碼", "C": "減碼", "H": "持平", "U": "分割不確定", "R": "疑似換代碼", "": "—"}
CLASS_ROWS = [("cash", "現金與短期國庫券"), ("bond", "債券（含利率衍生）"), ("equity", "股票"), ("commodity", "商品"), ("fx", "外匯"), ("other", "其他")]
PREMISE = [
    "10 家對沖基金沒有任何公開的「整家公司總資產配置」：那是只交給監理機關的 Form PF，不公開。",
    "公開看得到的是幾塊拼圖，各有各的分母與日期，不能相加當成整體：",
    "(1) 13F：美國上市股票／ETF 的多頭部位與選擇權（季末、晚 45 天）；",
    "(2) N-PORT：只有 AQR（9 檔）、Man（5 檔）、Bridgewater（ALLW ETF 1 檔）的公開基金——債券、外匯、期貨、交換、空單都看得到，但只是那幾檔基金；",
    "(3) 歐洲／英國／日本 ≥ 0.5% 具名空單（比例，不是金額）；",
    "(4) 管理資產規模（settings/knowledge/inst_scale.toml，口徑不一）。",
    "只有波克夏有完整的公開資產負債表（它是上市公司）。",
]
RATIO_RULES = [   # (下限含, 上限不含, 句子)：13F 股票多頭 ÷ 管理資產
    (1.5, None, "多頭市值大於管理資產，表示用了槓桿（多空都做）或規模口徑是淨資產。"),
    (0.7, 1.5, "美股多頭和管理資產差不多大：13F 看得到的美股是主要部位之一，但看不出有沒有空單或其他資產。"),
    (0.3, 0.7, "美股多頭約是管理資產的三到七成：其餘在 13F 看不到的地方（債券、外匯、期貨、海外股票、現金或空單）。"),
    (None, 0.3, "美股多頭只是整體的一小部分，主力在 13F 看不到的地方。"),
]
DATE_GAP_MONTHS = 6
DATE_ZH = dict(aum="規模", eq13f="13F", nport="N-PORT", shorts="空單", assets="總資產")


def _src_paths(raw):
    raw = pathlib.Path(raw)
    D = raw.parent.parent
    return dict(know=D / "casestudy" / "knowledge.json", nport_site=D / "nport" / "site.json", nport_raw=raw.parent / "nport",
                shorts=D / "shorts" / "site.json", bs_raw=raw.parent / "berkshire_bs", facts=raw.parent / "sic" / "companyfacts_CIK0001067983.json")


def _load(p):
    try:
        return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def fingerprint_parts(raw):
    """profiles 指紋要多算的輸入：規模知識、N-PORT／空單網站檔、資產負債表快取、兩支程式。"""
    S = _src_paths(raw)
    out = []
    K = _load(S["know"]) or {}
    out.append(json.dumps(K.get("scale"), ensure_ascii=False, sort_keys=True))
    for k in ("nport_site", "shorts"):
        p = S[k]
        out.append(f"{k}|{p.stat().st_size}|{p.stat().st_mtime_ns}" if p.exists() else f"{k}|none")
    d = S["bs_raw"]
    for f in sorted(d.rglob("*")) if d.exists() else []:
        if f.is_file() and f.name != "fetch_status.json":
            out.append(f"bs/{f.relative_to(d)}|{f.stat().st_size}|{f.stat().st_mtime_ns}")
    for src in (pathlib.Path(__file__), pathlib.Path(BS.__file__)):
        out.append(src.read_bytes().decode("utf-8", "replace"))
    return out


def filing_url(cik, acc):
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{acc}-index.htm" if cik and acc else None


def prov(src, **kw):
    return dict(src=src, **{k: v for k, v in kw.items() if v is not None})


# ── 13F 持股瀏覽器 ──
def _sec(v, k):
    return I.sector_of(v["name"], v.get("cls", ""), v.get("cusip") or k)


def holdings_period(st, opts, diffs, pairs, top=H_TOP, min_w=H_MIN_W):
    """一期 → dict(rows, other, exits, opts, counts, recon)。rows＝[名稱, 市值, 股數, 產業, 變化代碼, 主動買賣金額, 是否 PRN, CUSIP]。
    diffs＝None 表示沒有可比的前一期。"""
    eq = sum(v["value"] for v in st.values())
    dm = {d["key"]: d for d in diffs} if diffs is not None else None
    rn = {p["new"] for p in pairs or []}
    ro = {p["old"] for p in pairs or []}
    items = sorted(st.items(), key=lambda kv: (-kv[1]["value"], kv[0]))
    rows, oth = [], dict(n=0, value=0.0, by={})
    v_rows = 0.0
    secw = collections.Counter()
    for i, (k, v) in enumerate(items):
        s = _sec(v, k)
        secw[s] += v["value"]
        if i < top or (eq and v["value"] / eq >= min_w):
            d = dm.get(k) if dm is not None else None
            code = "R" if k in rn else KIND.get(d["kind"], "") if d else ""
            delta = 0.0 if code in ("R", "U", "") else (d["delta"] if d else 0.0)
            v_rows += v["value"]
            rows.append([v["name"], round(v["value"]), round(v["shares"]), s, code, round(delta), 1 if k.endswith(":PRN") else 0, v.get("cusip") or k])
        else:
            oth["n"] += 1
            oth["value"] += v["value"]
            b = oth["by"].setdefault(s, [0, 0.0])
            b[0] += 1
            b[1] += v["value"]
    v_oth = oth["value"]
    oth["value"] = round(oth["value"])
    oth["by"] = {k: [n, round(x)] for k, (n, x) in sorted(oth["by"].items())}
    exits, n_exit, exit_v = [], 0, 0.0
    if dm is not None:
        ex = sorted((d for d in diffs if d["kind"] == "exit" and d["key"] not in ro), key=lambda d: (-d["prev_value"], d["key"]))
        n_exit, exit_v = len(ex), sum(d["prev_value"] for d in ex)
        exits = [[d["name"], round(d["prev_value"]), I.sector_of(d["name"], "", d["cusip"]), d["cusip"]] for d in ex[:EXIT_TOP]]
    O = {}
    for kind in ("CALL", "PUT"):
        xs = sorted(((k, v) for k, v in (opts or {}).items() if k[1] == kind), key=lambda kv: (-kv[1]["value"], kv[0]))
        O[kind] = dict(n=len(xs), value=round(sum(v["value"] for _, v in xs)), rows=[[v["name"], round(v["value"]), round(v["shares"]), I.sector_of(v["name"], v.get("cls", ""), v.get("cusip"))] for _, v in xs[:OPT_TOP]])
    counts = collections.Counter(r[4] for r in rows)
    if dm is not None:      # 全部持股（不只列出的）的變化檔數；X＝出清
        counts = collections.Counter("R" if d["key"] in rn else KIND.get(d["kind"], "") for d in diffs if d["key"] in st)
        counts["X"] = n_exit
    w_rows = v_rows / eq if eq else None        # 用未四捨五入的市值算（列裡的市值是四捨五入到美元）
    w_oth = v_oth / eq if eq else None
    recon = dict(equity=round(eq), n_pos=len(st), n_rows=len(rows), n_other=oth["n"], w_rows=w_rows, w_other=w_oth,
                 w_sum=(w_rows or 0) + (w_oth or 0), sector_sum=sum(secw.values()) / eq if eq else None,
                 sectors={k: round(v / eq, 6) for k, v in sorted(secw.items())} if eq else {},
                 prn_value=round(sum(v["value"] for k, v in st.items() if k.endswith(":PRN"))))       # 全部部位（含併進「其他」的）的可轉債／債券市值
    return dict(rows=rows, other=oth, exits=exits, n_exit=n_exit, exit_value=round(exit_v), opts=O, counts=dict(sorted(counts.items())), recon=recon)


def holdings_file(x, Isite, stock, opts, diffs, qfull, nport=None):
    """一家機構 → holdings_<key>.json 的內容（大小控制見 trim_to_size）。x＝profile_inst 的結果；Isite＝site.json 的 institutions[]。"""
    sy = {s["year"]: s for s in Isite["years"]}
    years = sorted(y for y in sy if y in stock)
    out = []
    from .inst13f_profiles import recode_pairs
    for y in years:
        s = sy[y]
        latest = y == years[-1] and qfull is not None and qfull.get("report") == s["report"] and qfull.get("diffs") is not None
        if latest:
            dd, pr, vs, vs_kind = qfull["diffs"], qfull["pairs"], qfull["prev_report"], "上一季"
        elif y in diffs and y - 1 in stock:
            dd, pr, vs, vs_kind = diffs[y], recode_pairs(stock[y - 1], stock[y]), sy[y - 1]["report"], "前一年年底" if not sy[y - 1]["not_q4"] else "前一年最後一份"
        else:
            dd, pr, vs, vs_kind = None, [], None, None
        H = holdings_period(stock[y], opts.get(y), dd, pr)
        H["recon"].update(sum_total=s["total"], declared_total=s["declared_total"], cover_gap=s.get("check"), n_filing_rows=s["n_rows"], options=s["options"],
                          note=None if s["declared_total"] else "封面沒有總值，無法對帳")
        out.append(dict(year=y, report=s["report"], filed=s["filed"], not_q4=s["not_q4"], latest=y == years[-1], vs=vs, vs_kind=vs_kind,
                        prov=prov("13F-HR", cik=s["cik"], acc=s["acc"], url=filing_url(s["cik"], s["acc"]), period=s["report"], filed=s["filed"],
                                  denom="13F 股票部位市值（股票＋ETF＋可轉債，不含選擇權）",
                                  how="申報資訊表逐列加總（同一 CUSIP 前 8 碼合併）；比重＝該檔市值 ÷ 分母"),
                        trimmed=False, **H))
    return dict(version=VERSION, key=x["key"], label=x["label"], top=H_TOP, min_w=H_MIN_W, kinds=KIND_ZH, years=out, nport=nport,
                note=f"每期收市值前 {H_TOP} 大＋所有比重 ≥ {100 * H_MIN_W:.1f}% 的，其餘合併成「其他」一列（依產業拆開），各列比重加「其他」＝100%。")


def trim_to_size(F, limit=H_MAX_BYTES, keep_recent=3):
    """檔案超過 limit 位元組：從最舊的年份起，把列數降到前 H_OLD_TOP 大（其餘併進「其他」），直到夠小；回傳被降的年份。"""
    def size():
        return len(json.dumps(F, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    cut = []
    ys = F["years"]
    for Y in ys[:max(0, len(ys) - keep_recent)]:
        if size() <= limit:
            break
        if len(Y["rows"]) <= H_OLD_TOP:
            continue
        extra = Y["rows"][H_OLD_TOP:]
        Y["rows"] = Y["rows"][:H_OLD_TOP]
        o = Y["other"]
        for r in extra:
            o["n"] += 1
            o["value"] += r[1]
            b = o["by"].setdefault(r[3], [0, 0])
            b[0] += 1
            b[1] += r[1]
        eq = Y["recon"]["equity"]
        Y["recon"].update(n_rows=len(Y["rows"]), n_other=o["n"], w_rows=sum(r[1] for r in Y["rows"]) / eq if eq else None, w_other=o["value"] / eq if eq else None)
        Y["recon"]["w_sum"] = (Y["recon"]["w_rows"] or 0) + (Y["recon"]["w_other"] or 0)
        Y["trimmed"] = True
        cut.append(Y["year"])
    F["trimmed_years"] = cut
    F["bytes"] = size()
    if cut:
        F["note"] += f" 檔案超過 {limit / 1e6:.0f} MB，{cut[0]}～{cut[-1]} 年降到前 {H_OLD_TOP} 大（其餘併進「其他」）。"
    return cut


# ── N-PORT：每檔基金最新一季，依資產類別各最大 NP_TOP 筆多、空 ──
def nport_detail(inst_site, nport_raw):
    from . import nport as NP
    if not inst_site:
        return None
    funds = []
    for f in inst_site["funds"]:
        qs = [q for q in f["quarters"] if not q.get("error")]
        if not qs:
            continue
        q = qs[-1]
        p = NP._doc_path(pathlib.Path(nport_raw), f["trust_cik"], q["acc"])
        base = dict(name=f["name"], ticker=f["ticker"], active=f.get("active"), q=q["q"], report=q["report"], filed=q["filed"], nav=q["nav"],
                    prov=prov("N-PORT-P", cik=f["trust_cik"], acc=q["acc"], url=filing_url(f["trust_cik"], q["acc"]), period=q["report"], filed=q["filed"],
                              series=f["series"], denom="該基金淨資產（netAssets）", how="名目曝險（gfd/nport.py exposures）÷ 淨資產"))
        if not p.exists():
            funds.append(dict(base, error="快取沒有這份申報的原始檔"))
            continue
        try:
            parsed = NP.parse_nport(gzip.decompress(p.read_bytes()))
        except Exception as e:  # noqa: BLE001
            funds.append(dict(base, error=f"解析失敗：{type(e).__name__}"))
            continue
        rows, unconv, _ = NP.exposures(parsed)
        nav = parsed["nav"] or None
        G = {}
        for r in rows:
            if r["side"] not in ("long", "short"):
                continue
            g = G.setdefault(r["market"], {}).setdefault(r["side"], [])
            g.append(r)
        groups = {}
        for mk, sides in G.items():
            groups[mk] = {}
            for sd, xs in sides.items():
                xs.sort(key=lambda r: (-r["usd"], r["name"]))
                tot = sum(r["usd"] for r in xs)
                groups[mk][sd] = dict(n=len(xs), usd=round(tot), pct=round(tot / nav, 4) if nav else None,
                                      rows=[[r["name"][:70], r["label"], r.get("fx_cur") or r["cur"], r["country"], round(r["usd"]), round(r["usd"] / nav, 4) if nav else None]
                                            for r in xs[:NP_TOP]])
        mv = sum(h["val"] for h in parsed["holdings"])
        sm = q["markets"]
        cmp = {mk: dict(long=(groups.get(mk, {}).get("long") or {}).get("usd", 0) - sm[mk]["long"], short=(groups.get(mk, {}).get("short") or {}).get("usd", 0) - sm[mk]["short"])
               for mk in sm}
        funds.append(dict(base, groups=groups, recon=dict(holdings_value=round(mv), nav=round(nav) if nav else None, value_vs_nav=(mv / nav) if nav else None,
                                                          n_holdings=len(parsed["holdings"]), unconverted=unconv, vs_site=cmp,
                                                          vs_site_ok=all(abs(v["long"]) <= 2 and abs(v["short"]) <= 2 for v in cmp.values()),
                                                          note="持股市值合計（valUSD，衍生品是未實現損益、不是名目）÷ 淨資產；各類多空名目合計 − site.json（四捨五入差 ≤ 2 美元算相符）")))
    return dict(funds=funds, top=NP_TOP, markets=[dict(id=k, label=v) for k, v in NP.MARKETS + NP.EXTRA])


# ── 看得到多少 ──
def _months(a, b):
    def ym(s):
        s = str(s or "")
        return int(s[:4]) * 12 + (int(s[5:7]) - 1 if len(s) >= 7 else 11)
    try:
        return abs(ym(a) - ym(b))
    except ValueError:
        return None


def ratio_text(r):
    for lo, hi, t in RATIO_RULES:
        if (lo is None or r >= lo) and (hi is None or r < hi):
            return t
    return ""


def pick_aum(scale_inst):
    """最新一筆不是監理口徑（raum）的規模；都沒有就最新一筆。"""
    A = (scale_inst or {}).get("aum") or []
    nr = [a for a in A if a["basis"] != "raum"]
    a = (nr or A)[-1] if (nr or A) else None
    raum = [x for x in A if x["basis"] == "raum"]
    return a, (raum[-1] if raum else None)


def view(x, scale, scale_inst, np_inst, sh_inst, sh_site, bs):
    """一家機構的「總資產配置（公開看得到的部分）」。"""
    q = x.get("quarter") or {}
    Y = [r for r in x["years"]]
    last = Y[-1] if Y else None
    basis_zh = (scale or {}).get("basis") or {}
    aum, raum = pick_aum(scale_inst)
    items = []
    if aum:
        items.append(dict(id="aum", label="管理資產規模" if aum["basis"] != "book" else "股東權益（公司，不是管理資產）", usd=aum["usd_bn"] * 1e9, date=aum["as_of"],
                          basis=basis_zh.get(aum["basis"], aum["basis"]),
                          prov=prov("知識檔 settings/knowledge/inst_scale.toml", url=aum["url"], source_quality=aum["source_quality"], period=aum["as_of"], quote=aum.get("quote"),
                                    how=f"出處原文數字（{aum['basis_note']}）")))
    if raum:
        items.append(dict(id="raum", label="監理口徑 RAUM（Form ADV，含槓桿，參考）", usd=raum["usd_bn"] * 1e9, date=raum["as_of"], basis=basis_zh.get("raum", "raum"),
                          prov=prov("知識檔 settings/knowledge/inst_scale.toml", url=raum["url"], source_quality=raum["source_quality"], period=raum["as_of"], how=raum["basis_note"])))
    if q:
        qp = prov("13F-HR", cik=x.get("_qcik"), acc=q.get("acc"), url=filing_url(x.get("_qcik"), q.get("acc")), period=q["report"], filed=q["filed"])
        items.append(dict(id="eq13f", label="13F 股票多頭市值", usd=q["equity"], date=q["report"],
                          prov=dict(qp, denom=None, how="股票＋ETF＋可轉債（不含選擇權）逐列加總")))
        for kind in ("CALL", "PUT"):
            items.append(dict(id=f"opt_{kind}", label=f"13F 選擇權名目（{kind}）", usd=q["opt_total"][kind], date=q["report"], n=q["opt_n"][kind],
                              prov=dict(qp, how="標的股票的名目市值（不是權利金，看不出買方或賣方）")))
    fam = None
    if np_inst and np_inst.get("family"):
        fam = next((f for f in np_inst["family"] if f["q"] == np_inst["default_q"]), np_inst["family"][-1])
        items.append(dict(id="nport", label=f"公開基金淨資產合計（N-PORT，{fam['n_funds']} 檔）", usd=fam["nav"], date=fam["q"], funds=fam["funds"],
                          prov=prov("N-PORT-P", period=fam["q"], how="家級預設季（所有現有基金都申報了的最近一季）各基金 netAssets 相加；各基金受理號見持股明細",
                                    reports=fam["reports"])))
    if sh_inst is not None:
        items.append(dict(id="shorts", label="具名空單現行檔數（≥ 0.5%）", count=sh_inst.get("current_issuers"), n_pos=len(sh_inst.get("current") or []),
                          date=(sh_site or {}).get("built"),
                          prov=prov("具名空單 data/shorts/site.json", period=(sh_site or {}).get("built"), how="各主管機關公開名單中還沒降到門檻以下的部位；發行人去重後的檔數（比例，不是金額）")))
    B = bs if x["key"] == "berkshire" else None
    if B and B.get("years"):
        b = B["years"][-1]
        items.append(dict(id="assets", label="總資產（資產負債表）", usd=b["assets"], date=f"{b['year']}-12-31",
                          prov=prov("10-K R 頁", acc=b["acc"], url=b["url"], period=f"{b['year']}-12-31", how=f"Total assets 列（單位：{b['unit']}）")))
    CF = None      # 波克夏還沒抓 R 頁時：總資產先用 companyfacts 的 Assets（gfd/sic.py brk_alloc）
    if x["key"] == "berkshire" and not (B and B.get("years")):
        cf = [a for a in ((x.get("alloc") or {}).get("years") or []) if a.get("assets")]
        if cf:
            CF = cf[-1]
            items.append(dict(id="assets", label="總資產（companyfacts；資產負債表 R 頁還沒抓）", usd=CF["assets"], date=f"{CF['year']}-12-31",
                              prov=prov("SEC XBRL companyfacts", url="https://data.sec.gov/api/xbrl/companyfacts/CIK0001067983.json", period=f"{CF['year']}-12-31",
                                        how=f"us-gaap {CF['used'].get('assets', 'Assets')}，年底 10-K 最早申報")))
    # 倍數
    ratio = None
    if q and q.get("equity"):
        den, den_lab, den_date = None, None, None
        if B and B.get("years"):
            den, den_lab, den_date = B["years"][-1]["assets"], "總資產（波克夏是公司，沒有管理資產）", f"{B['years'][-1]['year']}-12-31"
        elif CF:
            den, den_lab, den_date = CF["assets"], "總資產（companyfacts；波克夏是公司，沒有管理資產）", f"{CF['year']}-12-31"
        elif aum and aum["basis"] != "book":
            den, den_lab, den_date = aum["usd_bn"] * 1e9, f"管理資產規模（{basis_zh.get(aum['basis'], aum['basis'])}）", aum["as_of"]
        if den:
            r = q["equity"] / den
            gap = _months(q["report"], den_date)
            flags = []
            if gap is not None and gap > DATE_GAP_MONTHS:
                flags.append(f"兩個數字的日期差 {gap} 個月（13F {q['report']}、分母 {den_date}），倍數只能當量級參考")
            if aum and aum.get("basis_note") and not B and (gap is not None and gap > DATE_GAP_MONTHS):
                flags.append(f"分母的說明：{aum['basis_note']}")        # 2026-11-26 驗收：過期的規模數字到底涵蓋什麼要常駐（例 Renaissance 2016 年的數字）
            if aum and aum["basis"] == "unknown" and not B:
                flags.append("規模出處沒講口徑（淨資產或含槓桿），倍數的意思跟著不同")
            ratio = dict(value=r, text=ratio_text(r), flags=flags, denom=den_lab, num_date=q["report"], den_date=den_date,
                         prov=prov("計算", how=f"13F 股票多頭 {q['equity']:,.0f} ÷ {den_lab} {den:,.0f}"))
        else:
            ratio = dict(value=None, text="沒有規模數字可以當分母，算不出倍數。", flags=[], denom=None)
    # 資產類別比例
    cols = []
    if last and q:
        st_sec = last.get("sectors") or {}
        prn = q_prn(x)
        cols.append(dict(id="13f", label=f"13F（分母：13F 股票部位 {I._fmt_usd(q['equity'])}，{q['report']}）", denom=q["equity"], date=q["report"],
                         cells=dict(equity=dict(long=1 - prn), bond=dict(long=prn) if prn else None),
                         sectors=sorted(([k, v] for k, v in st_sec.items()), key=lambda kv: -kv[1]),
                         prov=prov("13F-HR", acc=q.get("acc"), period=q["report"], denom="13F 股票部位（不含選擇權）",
                                   how="股票含 ETF（產業依 SEC SIC 代碼）；債券＝申報為 PRN 的部位（多為可轉債）；選擇權不在分母"),
                         note="只有美國上市股票／ETF／可轉債的多頭；看不到債券、外匯、期貨、空單、現金。"))
    if fam:
        m = fam["markets"]
        cell = lambda k: dict(long=m[k]["long_pct"], short=m[k]["short_pct"])   # noqa: E731
        oth = dict(long=round((m["other"]["long_pct"] or 0) + (m["usdx"]["long_pct"] or 0), 4), short=round((m["other"]["short_pct"] or 0) + (m["usdx"]["short_pct"] or 0), 4))
        cols.append(dict(id="nport", label=f"N-PORT（分母：{fam['n_funds']} 檔公開基金淨資產合計 {I._fmt_usd(fam['nav'])}，{fam['q']}）", denom=fam["nav"], date=fam["q"], ls=True,
                         cells=dict(cash=cell("cash"), bond=cell("bond"), equity=cell("equity"), commodity=cell("commodity"), fx=cell("fx"), other=oth),
                         prov=prov("N-PORT-P", period=fam["q"], denom="這幾檔公開基金淨資產合計", how="各基金名目曝險相加 ÷ 淨資產相加（多、空分開；期貨與交換用名目，可超過 100%）"),
                         note=f"只是這 {fam['n_funds']} 檔公開基金（{'、'.join(fam['funds'])}），不是整家機構；名目不是風險，多空加起來可以超過 100%。"))
    if B and B.get("years"):
        b = B["years"][-1]
        P = b["pct"]
        cols.append(dict(id="bs", label=f"資產負債表（分母：總資產 {I._fmt_usd(b['assets'])}，{b['year']} 年底）", denom=b["assets"], date=f"{b['year']}-12-31",
                         cells=dict(cash=dict(long=P["cashtb"]), bond=dict(long=P["fixed"]), equity=dict(long=P["equity"] + P["eqm"], sub=f"上市股票 {100 * P['equity']:.1f}%＋權益法投資 {100 * P['eqm']:.1f}%"),
                                    other=dict(long=P["rest"], sub="營運事業（鐵路、能源、製造零售等）的資產")),
                         prov=prov("10-K R 頁", acc=b["acc"], url=b["url"], period=f"{b['year']}-12-31", denom="總資產", how="各科目 ÷ Total assets"),
                         note="帳面價值：股票與債券是年底市價，權益法投資與營運事業是帳面成本。"))
    # N-PORT 逐季
    nser = None
    if np_inst and np_inst.get("family"):
        nser = [dict(q=f["q"], x=int(f["q"][:4]) + (int(f["q"][-1]) - 1) / 4, n_funds=f["n_funds"], nav=f["nav"],
                     m={k: [f["markets"][k]["long_pct"], f["markets"][k]["short_pct"]] for k in ("fx", "bond", "equity", "commodity")}) for f in np_inst["family"]]
    return dict(items=items, ratio=ratio, cols=cols, rows=[dict(id=a, label=b) for a, b in CLASS_ROWS], nport_series=nser,
                nport_see=nport_see(nser) if nser else None, see=see_line(x, items, ratio),
                visible=visible(x, q, fam, sh_inst, B))


def q_prn(x):
    """最新一季 13F 的 PRN（可轉債／債券）占股票部位比例：由 holdings 計算後填進 x['_prn']。"""
    return x.get("_prn") or 0.0


def visible(x, q, fam, sh, B):
    m = (fam or {}).get("markets") or {}
    has = lambda k: bool(m.get(k) and ((m[k]["long"] or 0) + (m[k]["short"] or 0)) > 0)   # noqa: E731
    out = dict(equity=[], bond=[], fx=[], commodity=[])
    if q:
        out["equity"].append("13F")
    if has("equity"):
        out["equity"].append("N-PORT")
    if sh and sh.get("current_issuers"):
        out["equity"].append("具名空單")
    if B and B.get("years"):
        out["equity"].append("資產負債表")
        out["bond"].append("資產負債表")
    if x.get("_prn"):
        out["bond"].append("13F 可轉債")
    if has("bond"):
        out["bond"].append("N-PORT")
    if has("fx"):
        out["fx"].append("N-PORT")
    if has("commodity"):
        out["commodity"].append("N-PORT")
    return out


def see_line(x, items, ratio):
    if not ratio or ratio.get("value") is None:
        return "看得到的拼圖：" + "、".join(i["label"] for i in items) + "；沒有規模數字當分母，算不出 13F 占多少。"
    t = f"13F 美股多頭是{ratio['denom']}的 {ratio['value']:.2f} 倍：{ratio['text']}"
    if ratio["flags"]:
        t += "（" + "；".join(ratio["flags"]) + "）"
    return t


def nport_see(ser):
    if len(ser) < 2:
        return "N-PORT 只有一季，畫不出變化。"
    f, l = ser[0], ser[-1]
    zh = dict(fx="外匯", bond="債券", equity="股票", commodity="商品")
    best = max(((abs((l["m"][k][i] or 0) - (f["m"][k][i] or 0)), k, i) for k in zh for i in (0, 1)), key=lambda t: (t[0], t[1], -t[2]))
    _, k, i = best
    t = (f"{f['q']}～{l['q']}，四大市場多空 8 條線裡變化最大的是{zh[k]}{'多' if i == 0 else '空'}方名目：占淨資產 {100 * (f['m'][k][i] or 0):.0f}% → {100 * (l['m'][k][i] or 0):.0f}%。")
    if f["n_funds"] != l["n_funds"]:
        t += f"基金檔數從 {f['n_funds']} 變 {l['n_funds']}，比例會跟著組成變。"
    return t


def bs_view(B, x13, early, profile_cash):
    """波克夏資產負債表卡的資料：逐年比例＋金額、13F vs 權益證券差額、早年現金、年報現金對帳。"""
    if B is None:
        return None
    y13 = {r["year"]: r for r in x13["years"] if not r["not_q4"]}
    gaps = []
    for b in B["years"]:
        r = y13.get(b["year"])
        if r:
            gaps.append(dict(year=b["year"], bs_equity=b["parts"]["equity"], bs_eqm=b["parts"]["eqm"], f13=r["equity"],
                             gap=b["parts"]["equity"] - r["equity"], gap2=b["parts"]["equity"] + b["parts"]["eqm"] - r["equity"]))
    g = gaps[-1] if gaps else None
    gap_text = (f"{g['year']} 年底資產負債表的權益證券 {I._fmt_usd(g['bs_equity'])}，13F 申報的美股多頭 {I._fmt_usd(g['f13'])}，差 {I._fmt_usd(g['gap'])}。"
                "差額是 13F 不涵蓋的部分（例如非美國掛牌的股票：日本商社、比亞迪等）加上口徑差異；13F 也包含 Kraft Heinz、Occidental 這類在資產負債表上用權益法、按帳面記的持股，"
                f"所以把權益法投資加進來比（差 {I._fmt_usd(g['gap2'])}）也只是量級；這裡沒有逐檔核對。") if g else "沒有同一年的資產負債表與 13F 可以比。"
    return dict(years=B["years"], missing=B["missing"], parts=B["parts"], cat_zh=B["cat_zh"], limits=B["limits"], source=B["source"], see=BS.see_text(B),
                gaps=gaps, gap_text=gap_text, early=early, cash_check=profile_cash,
                early_note="2008 年度以前沒有 XBRL：只畫股東信／年報的年底現金（虛線，十億美元；口徑各年不同：2000～2015 多半是「保險及其他、不含金融業務」的現金，不含國庫券）；其他科目不硬湊。")


def cross_table(insts, focus):
    rank = lambda k: focus.index(k) if k in focus else 99   # noqa: E731
    rows = []
    for x in sorted(insts, key=lambda x: (rank(x["key"]), insts.index(x))):
        V = x.get("mix")
        if not V:
            continue
        it = {i["id"]: i for i in V["items"]}
        rows.append(dict(key=x["key"], label=x["label"], focus=x["key"] in focus,
                         aum=it.get("aum"), eq13f=it.get("eq13f"), ratio=(V["ratio"] or {}).get("value"), ratio_flags=(V["ratio"] or {}).get("flags") or [],
                         opt=(it["opt_CALL"]["usd"] + it["opt_PUT"]["usd"]) if "opt_CALL" in it else None,
                         nport=it.get("nport"), shorts=it.get("shorts"), assets=it.get("assets"), visible=V["visible"], ratio_denom=(V["ratio"] or {}).get("denom"),
                         dates={k: it[k]["date"] for k in ("aum", "eq13f", "nport", "shorts", "assets") if k in it}))
    return rows


def build_all(insts, site, keep, Qfull, raw, focus, log=print):
    """profiles payload 的最後一步：每家 alloc、跨機構總表、持股明細檔（回傳 {key: holdings dict}）、波克夏資產負債表。"""
    S = _src_paths(raw)
    K = _load(S["know"]) or {}
    scale = K.get("scale")
    sby = {i["key"]: i for i in (scale or {}).get("institutions") or []}
    npsite = _load(S["nport_site"]) or {}
    npby = {i["key"]: i for i in npsite.get("institutions") or []}
    shsite = _load(S["shorts"])
    shby = {i["key"]: i for i in (shsite or {}).get("institutions") or []}
    try:
        B = BS.load(S["bs_raw"], subs=raw, facts=S["facts"])
    except Exception as exc:  # noqa: BLE001   資產負債表快取讀不到：只讓那張卡顯示「還沒抓」，其他機構檔案照常產出
        import tempfile
        print(f"[alloc] 警告：波克夏資產負債表快取讀不到，這次那張卡沒有資料：{exc!r}")
        B = BS.load(pathlib.Path(tempfile.mkdtemp(prefix="gfd_bs_empty_")), subs=raw, facts=S["facts"])
    early = BS.early_cash((scale or {}).get("berkshire"))
    pc = BS.cash_vs_profile(B, early)
    Iby = {i["key"]: i for i in site["institutions"]}
    H = {}
    for x in insts:
        k = x["key"]
        stock = {y: keep["stock"][(kk, y)] for (kk, y) in keep["stock"] if kk == k}
        opts = {y: (keep.get("opts") or {}).get((k, y)) for y in stock}
        diffs = {y: keep["diffs"][(kk, y)] for (kk, y) in keep["diffs"] if kk == k}
        F = holdings_file(x, Iby[k], stock, opts, diffs, Qfull.get(k), nport_detail(npby.get(k), S["nport_raw"]) if npby.get(k) and npby[k].get("family") else None)
        trim_to_size(F)
        H[k] = F
        if F["years"]:
            Ly = F["years"][-1]
            eq = Ly["recon"]["equity"]
            x["_prn"] = (Ly["recon"]["prn_value"] / eq) if eq else 0.0     # 用全部部位算（2026-11-26 稽核：只加列出來的幾列會低估）
        x["_qcik"] = next((s["cik"] for s in Iby[k]["years"] if x.get("quarter") and s["acc"] == x["quarter"].get("acc")), None) or (Iby[k]["years"][-1]["cik"] if Iby[k]["years"] else None)
        x["mix"] = view(x, scale, sby.get(k), npby.get(k), shby.get(k) if shsite else None, shsite, B if k == "berkshire" else None)
        x["holdings_meta"] = dict(years=[[Y["year"], Y["report"], Y["latest"]] for Y in F["years"]], bytes=F["bytes"], trimmed=F["trimmed_years"],
                                  nport_funds=len((F.get("nport") or {}).get("funds") or []))
        if k == "berkshire":
            x["bs"] = bs_view(B, x, early, pc)
        x.pop("_prn", None)
        x.pop("_qcik", None)
    return H, dict(premise=PREMISE, ratio_rules=[dict(lo=a, hi=b, text=c) for a, b, c in RATIO_RULES], date_gap_months=DATE_GAP_MONTHS,
                   table=cross_table(insts, focus), class_rows=[dict(id=a, label=b) for a, b in CLASS_ROWS], version=VERSION,
                   holdings_note=f"持股明細：每期市值前 {H_TOP} 大＋比重 ≥ {100 * H_MIN_W:.1f}% 的列，其餘合併；選擇權前 {OPT_TOP}、出清前 {EXIT_TOP}；N-PORT 每類多空各前 {NP_TOP}。")


def write_holdings(H, out):
    out = pathlib.Path(out)
    keep = set()
    for k, F in H.items():
        p = out / f"holdings_{k}.json"
        I._atomic(p, json.dumps(F, ensure_ascii=False, separators=(",", ":")))
        keep.add(p.name)
    for p in out.glob("holdings_*.json"):
        if p.name not in keep:
            p.unlink()


# ── Markdown ──
def _pct(v, d=0):
    return "—" if v is None else f"{100 * v:.{d}f}%"


def md(P, H):
    A = P.get("alloc_site") or {}
    L = ["", "## 總資產配置（公開看得到的部分）", ""] + [f"> {t}" for t in A.get("premise") or []]
    L += ["", "### 跨機構總表（focus 排前面）", ""]
    vz = lambda v: "、".join(f"{k}：{'＋'.join(s)}" for k, s in ((dict(equity="股票", bond="債券", fx="外匯", commodity="商品")[a], b) for a, b in v.items()) if s) or "—"   # noqa: E731
    L += I._md_table(["機構", "管理資產規模", "13F 股票多頭", "倍數", "選擇權名目", "公開基金淨資產", "具名空單（檔）", "看得到的資產類別", "日期"],
                     [[r["label"] + ("（focus）" if r["focus"] else ""),
                       f"{I._fmt_usd(r['aum']['usd'])}（{r['aum']['basis']}）" if r.get("aum") else "—",
                       I._fmt_usd(r["eq13f"]["usd"]) if r.get("eq13f") else "—", f"{r['ratio']:.2f}" + ("＊" if r["ratio_flags"] else "") if r["ratio"] is not None else "—",
                       I._fmt_usd(r["opt"]) if r.get("opt") else "—", I._fmt_usd(r["nport"]["usd"]) if r.get("nport") else "—",
                       str(r["shorts"]["count"]) if r.get("shorts") else "—", vz(r["visible"]),
                       "；".join(f"{DATE_ZH.get(k, k)} {v}" for k, v in r["dates"].items())] for r in A.get("table") or []])
    L += ["", "＊日期差超過 6 個月或規模口徑不明，倍數只能當量級參考。倍數規則：" + "；".join(f"{'≥ ' + str(r['lo']) if r['lo'] else ''}{'＜ ' + str(r['hi']) if r['hi'] else ''}：{r['text']}" for r in A.get("ratio_rules") or [])]
    for x in P["institutions"]:
        V = x.get("mix")
        if not V:
            continue
        L += ["", f"### {x['label']}：資產配置（各欄分母不同，不能相加）", "", f"- 看到什麼：{V['see']}"]
        for i in V["items"]:
            v = I._fmt_usd(i["usd"]) if i.get("usd") is not None else f"{i.get('count')} 檔（{i.get('n_pos')} 筆部位）"
            L.append(f"- {i['label']}：{v}（{i.get('date') or '—'}；來源 {i['prov']['src']}{'，' + i['prov']['acc'] if i['prov'].get('acc') else ''}{'，' + i['prov']['url'] if i['prov'].get('url') else ''}）")
        if V["cols"]:
            head = ["資產類別"] + [c["label"] for c in V["cols"]]
            rows = []
            for r in V["rows"]:
                cells = []
                for c in V["cols"]:
                    e = (c["cells"] or {}).get(r["id"])
                    if not e:
                        cells.append("看不到")
                    elif c.get("ls"):
                        cells.append(f"多 {_pct(e['long'])}／空 {_pct(e['short'])}")
                    else:
                        cells.append(_pct(e["long"], 1) + (f"（{e['sub']}）" if e.get("sub") else ""))
                rows.append([r["label"]] + cells)
            L += [""] + I._md_table(head, rows)
            c13 = next((c for c in V["cols"] if c["id"] == "13f"), None)
            if c13:
                L += ["", "13F 股票部位的產業：" + "、".join(f"{k} {_pct(v, 1)}" for k, v in c13["sectors"])]
        if V.get("nport_see"):
            L.append(f"- N-PORT 逐季：{V['nport_see']}")
        F = H.get(x["key"])
        if F and F["years"]:
            Y = F["years"][-1]
            eq = Y["recon"]["equity"]
            cg = "—" if Y["recon"]["cover_gap"] is None else f"{100 * Y['recon']['cover_gap']:+.2f}%"
            L += ["", f"前 30 大（{Y['report']}；和{Y['vs_kind'] or '—'}（{Y['vs'] or '—'}）比；對帳：列出各列 {_pct(Y['recon']['w_rows'], 2)}＋其他 {_pct(Y['recon']['w_other'], 2)}"
                  f"＝{_pct(Y['recon']['w_sum'], 2)}；13F 加總 vs 封面 {cg}）：", ""]
            L += I._md_table(["#", "標的", "產業", "市值", "比重", "和前一期比", "主動買賣"],
                             [[i + 1, r[0], r[3], I._fmt_usd(r[1]), _pct(r[1] / eq, 2) if eq else "—", KIND_ZH.get(r[4], r[4]), I._fmt_usd(r[5]) if r[5] else "—"]
                              for i, r in enumerate(Y["rows"][:30])])
        if x.get("bs"):
            Bv = x["bs"]
            L += ["", "#### 波克夏資產負債表（10-K R 頁，占總資產）", "", f"- 看到什麼：{Bv['see']}", f"- {Bv['gap_text']}"]
            if Bv["years"]:
                L += [""] + I._md_table(["年", "總資產", "現金＋國庫券", "固定到期", "上市股票", "權益法", "其餘", "核對 companyfacts 總資產", "負債＋權益－總資產"],
                                        [[b["year"], I._fmt_usd(b["assets"])] + [_pct(b["pct"][k], 1) for k in ("cashtb", "fixed", "equity", "eqm", "rest")]
                                         + ["—" if b["check"] is None else f"{100 * b['check']:+.2f}%" + ("（不符）" if b["check_bad"] else ""),
                                            "無法對帳" if b["recon"]["le_gap"] is None else f"{100 * b['recon']['le_gap']:+.2f}%"] for b in Bv["years"]])
            for m in Bv["missing"]:
                L.append(f"- 缺 {m['year']}：{m['why']}")
            if Bv["cash_check"]:
                L += ["", "年報現金（berkshire_profile.toml）vs R 頁：", ""] + I._md_table(["年", "年報", "R 頁最接近的口徑", "差", "說明"],
                                                                                           [[c["year"], I._fmt_usd(c["profile"]), c["nearest"], _pct(c["gap"], 1), c["note"]] for c in Bv["cash_check"]])
    return L


def selftest(check):
    S = lambda name, v, sh, cus="": dict(name=name, cls="", value=v, shares=sh, cusip=cus)   # noqa: E731
    saved = I.CLASSIFIER
    I.CLASSIFIER = None
    try:
        st = {f"K{i:03d}": S(f"NVIDIA CORP {i}" if i % 2 else f"JPMORGAN CHASE {i}", 1000.0 - i, 10) for i in range(200)}
        st["P1:PRN"] = S("MICROSOFT CORP NOTE", 0.5, 1)
        prev = {k: v for k, v in list(st.items())[:150]}
        prev["GONE"] = S("EXXON MOBIL", 500.0, 5)
        d = I.diff_year(prev, st, {}, {}, plan={})
        Hp = holdings_period(st, {("O1", "PUT"): S("SPDR S&P 500 ETF", 70.0, 1), ("O2", "CALL"): S("APPLE", 30.0, 1)}, d, [])
        R = Hp["recon"]
        eq = sum(v["value"] for v in st.values())
        check(len(Hp["rows"]) == 150 + sum(1 for i in range(150, 200) if (1000 - i) / eq >= H_MIN_W) and abs(R["w_sum"] - 1) < 1e-9 and abs(R["sector_sum"] - 1) < 1e-12
              and Hp["other"]["n"] + len(Hp["rows"]) == len(st), f"持股瀏覽器：前 {H_TOP} 大＋比重 ≥ 0.1%，其餘合併；列＋其他＝100%、產業合計＝100% {R['w_sum']}")
        oth_by = sum(v[1] for v in Hp["other"]["by"].values())
        check(oth_by == Hp["other"]["value"] and Hp["n_exit"] == 1 and Hp["exits"][0][0] == "EXXON MOBIL" and Hp["opts"]["PUT"]["value"] == 70 and Hp["opts"]["CALL"]["n"] == 1,
              "其他列依產業拆開加總相符、出清另列、選擇權 CALL／PUT 分開")
        check({r[4] for r in Hp["rows"][:150]} == {"H"} and any(r[4] == "N" for r in Hp["rows"][150:]) and Hp["counts"].get("X") == 1, "和前一期比：持平、新進、出清的代碼")
        F = dict(note="", years=[dict(year=2000 + i, rows=[[f"n{j}", 10, 1, "科技", "", 0, 0, "c"] for j in range(150)], other=dict(n=0, value=0, by={}),
                                      recon=dict(equity=1500, w_rows=1.0, w_other=0.0, w_sum=1.0), trimmed=False) for i in range(6)])
        cut = trim_to_size(F, limit=24000)
        Y0 = F["years"][0]
        check(cut and cut[0] == 2000 and len(Y0["rows"]) == H_OLD_TOP and abs(Y0["recon"]["w_sum"] - 1) < 1e-12 and Y0["other"]["n"] == 70 and Y0["trimmed"]
              and not F["years"][-1]["trimmed"] and "降到前 80 大" in F["note"], f"檔案太大：從最舊年份降到前 {H_OLD_TOP} 大、其餘併進其他、比例仍是 100% {cut}")
        check(ratio_text(2.0).startswith("多頭市值大於管理資產") and ratio_text(0.1).startswith("美股多頭只是整體的一小部分") and ratio_text(1.0).startswith("美股多頭和管理資產差不多大")
              and ratio_text(0.5).startswith("美股多頭約是") and ratio_text(1.5).startswith("多頭市值大於") and ratio_text(0.3).startswith("美股多頭約是"), "倍數規則句（≥1.5、0.7～1.5、0.3～0.7、<0.3；邊界含下限）")
        x = dict(key="t", label="T", years=[dict(year=2025, not_q4=False, sectors={"科技": 0.6, "金融": 0.4}, equity=100.0)],
                 quarter=dict(report="2026-09-30", filed="2026-11-14", acc="a-1", equity=300e9, opt_total=dict(CALL=5e9, PUT=7e9), opt_n=dict(CALL=3, PUT=4)))
        sc = dict(aum=[dict(usd_bn=100.0, basis="unknown", basis_note="b", as_of="2024-12", url="u", source_quality="medium", text="t"),
                       dict(usd_bn=900.0, basis="raum", basis_note="r", as_of="2026-08", url="u2", source_quality="low")])
        V = view(x, dict(basis=dict(unknown="出處沒講口徑", raum="RAUM")), sc, None, None, None, None)
        check(abs(V["ratio"]["value"] - 3.0) < 1e-12 and any("日期差 21 個月" in f for f in V["ratio"]["flags"]) and any("沒講口徑" in f for f in V["ratio"]["flags"])
              and V["see"].startswith("13F 美股多頭是管理資產規模（出處沒講口徑）的 3.00 倍") and {i["id"] for i in V["items"]} >= {"aum", "raum", "eq13f", "opt_CALL", "opt_PUT"}
              and all(i.get("prov", {}).get("src") for i in V["items"]), "看得到多少：規模用最新一筆非 RAUM、倍數、日期差 > 6 個月要標、每個數字帶來源")
        check(nport_see([dict(q="2025Q1", n_funds=2, m=dict(fx=[0.1, 0.2], bond=[1.0, 0.5], equity=[0.3, 0.1], commodity=[0.1, 0.1])),
                         dict(q="2026Q2", n_funds=3, m=dict(fx=[0.1, 0.2], bond=[1.6, 0.5], equity=[0.3, 0.1], commodity=[0.1, 0.1]))]).startswith("2025Q1～2026Q2，四大市場多空 8 條線裡變化最大的是債券多方名目：占淨資產 100% → 160%"),
              "N-PORT 逐季的規則句")
    finally:
        I.CLASSIFIER = saved
