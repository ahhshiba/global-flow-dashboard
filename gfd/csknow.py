"""事件研究的三段知識整理（2026-11-21，研究會議修正雷曼簡報）：
  1. 機制鏈：settings/knowledge/mechanisms/<事件>.toml（目前只有 lehman08.toml）——6～9 格因果鏈，每格附有出處的數字、
     「常見誤解」小框、研究假說、當時的市場訊號（用系統既有日線描述鏈上幾個時點，不說可預測）。
  2. 10 家機構 20 年策略檔案：settings/knowledge/institutions.toml——策略類型、四大市場（外匯／債券／股票／商品）重心、槓桿與工具、
     2006～2026 有出處的公開大事、「13F 看得到／看不到」一行（key 和 gfd/inst13f.py 相同，網頁連到 13F 那一段）。
  3. 超額報酬拆解清單：settings/knowledge/excess_checklist.toml——報酬高於同幣別同期限水準時依序要問的六個問題，各附歷史例子。

外部數字的規則：每一條都要有 url（https）與 source_quality（high／medium／low）；查不到的不寫成事實，放進檔案裡的 [[pending]]（待查清單）。
四大市場格子與槓桿可以是 unverified（url 留空），網頁顯示「UNVERIFIED」。
格式錯（TOML 語法、缺欄位、等級不對、網址不是 https、日期格式錯、key 重複）→ 丟 KnowledgeError（帶檔名與位置），不會靜默略過；
analysis.run 呼叫 build() 時失敗只記進 SOFT_FAILS（網頁沿用上一次的 data/casestudy/knowledge.json）。

產出：data/casestudy/knowledge.json（gfd/build.py 併進延後載入鍵 casestudy 的 knowledge 欄；沒有這個檔就沒有這三段）。
python3 -m gfd.casestudy --mechanism lehman08 --md   機制鏈 Markdown（含超額報酬拆解清單）
python3 -m gfd.casestudy --institutions --md         10 家機構策略檔案 Markdown
python3 -m gfd.casestudy --scale --md                11 家規模排名＋橋水整體輪廓＋波克夏逐年＋四次大跌紀錄 Markdown（2026-11-26；
     settings/knowledge/inst_scale.toml、bridgewater_profile.toml、berkshire_profile.toml、crash_playbook.toml，併進 knowledge.json 的 scale 鍵）
python3 -m gfd.csknow --selftest                      封閉自我測試（合成日線、暫存目錄、不連網、不寫正式 data/）
"""
import argparse
import bisect
import json
import math
import pathlib
import re
import sys
import tomllib

ROOT = pathlib.Path(__file__).resolve().parent.parent
KNOW = ROOT / "settings" / "knowledge"
MECH_DIR = KNOW / "mechanisms"
INST_FILE = KNOW / "institutions.toml"
CHECK_FILE = KNOW / "excess_checklist.toml"
RAW = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "casestudy"
OUT_NAME = "knowledge.json"
MECH_ALIAS = {"lehman": "lehman08"}            # 事件代碼 → 機制檔名（事件庫裡雷曼的 id 是 lehman）

QUALITY = ("high", "medium", "low")
QUALITY_LABEL = {"high": "高（官方／法院／原始文件）", "medium": "中（主要媒體／可信二手）", "low": "低（維基／轉載）", "unverified": "UNVERIFIED（查不到）"}
MARKETS = (("fx", "外匯"), ("bonds", "債券"), ("equities", "股票"), ("commodities", "商品"))
LEVELS = {"main": "主要", "minor": "次要", "none": "幾乎沒有", "traded": "有交易（比重未公開）", "unverified": "UNVERIFIED"}
STEP_MIN, STEP_MAX = 6, 9
# 「當時的市場訊號」用的日線（data/raw/daily_cascade.json，和事件研究同一份）：價格類看 %，殖利率 bp，VIX 點
SIG_SERIES = (("^GSPC", "S&P 500"), ("XLF", "美國金融股"), ("HYG", "高收益債"), ("^TNX", "美 10 年殖利率"), ("^IRX", "美 3 個月利率"),
              ("DX-Y.NYB", "美元指數"), ("GC=F", "黃金"), ("^VIX", "VIX"))
CHART_FROM, CHART_TO, CHART_STEP = "2006-07-01", "2009-06-30", 5   # 走勢小圖：每 5 個交易日取一點
CHART_SERIES = ("^GSPC", "XLF", "^VIX")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
YEAR_RE = re.compile(r"^(19|20)\d{2}(-(19|20)\d{2})?$")
SIGNAL_NOTE = ("只描述當時市場怎麼走，不代表這些訊號事前能預測危機：只看出事的案例一定找得到徵兆。"
               "基準＝時點日之前最後一個收盤（週末或盤前發生的事件用前一個交易日）；「隔一個交易日」＝時點日當天或之後第一個收盤相對基準的變動。")


class KnowledgeError(ValueError):
    """知識檔格式錯：訊息帶檔名與位置。"""


# ───────────────────────── 驗證 ─────────────────────────

def _read(path):
    path = pathlib.Path(path)
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise KnowledgeError(f"{path.name}：找不到檔案") from None
    except tomllib.TOMLDecodeError as e:
        raise KnowledgeError(f"{path.name}：TOML 格式錯（{e}）") from None


def _s(d, key, where, empty=False):
    v = d.get(key) if isinstance(d, dict) else None
    if not isinstance(v, str) or (not empty and not v.strip()):
        raise KnowledgeError(f"{where}：缺少文字欄位 {key}")
    return v.strip()


def _list(d, key, where, need=True):
    v = d.get(key, [])
    if not isinstance(v, list) or (need and not v) or not all(isinstance(x, dict) for x in v):
        raise KnowledgeError(f"{where}：{key} 要是至少一筆的 [[{key}]] 表格")
    return v


def _src(d, where, allow_unverified=False, url_key="url", q_key="source_quality"):
    """出處：url＋source_quality。allow_unverified：可以寫 unverified（url 必須留空）。"""
    q = _s(d, q_key, where)
    url = d.get(url_key, "")
    if not isinstance(url, str):
        raise KnowledgeError(f"{where}：{url_key} 要是文字")
    if q == "unverified":
        if not allow_unverified:
            raise KnowledgeError(f"{where}：這裡不能是 unverified（查不到的請放進 [[pending]]）")
        if url.strip():
            raise KnowledgeError(f"{where}：unverified 的 {url_key} 要留空")
        return dict(url="", source_quality="unverified")
    if q not in QUALITY:
        raise KnowledgeError(f"{where}：{q_key} 只能是 {'／'.join(QUALITY)}{'／unverified' if allow_unverified else ''}（現在是 {q!r}）")
    if not url.startswith("https://"):
        raise KnowledgeError(f"{where}：{url_key} 要是 https:// 開頭的網址（現在是 {url!r}）")
    return dict(url=url.strip(), source_quality=q)


# 出處補強的兩個選用欄位（2026-11-26 規格 L，擁有者「驗證每項數字」）：
#   derived = "2008 - 1975 = 33"：敘述裡推算出來的數字寫成算式（多個用「；」隔開）；讀檔時真的算一遍，和等號右邊（四捨五入到它的位數）不符就報錯。
#             算式用出處的單位（例：billion），運算元要在 quote 或 more 的 quote 裡找得到（--check-quotes 檢查）。
#   more = [{url = "https://…", source_quality = "medium", quote = "…"}]：括號裡另一個出處的數字；每筆有自己的網址、等級、逐字原文。
MORE_KEYS = ("url", "source_quality", "quote", "source")
_DERIVED = re.compile(r"^(?P<expr>[0-9.,\s+\-*/×÷−()]+?)=\s*(?P<res>[-−]?\d[\d,]*(?:\.\d+)?)$")


def _calc(expr):
    import ast
    import operator as op
    ops = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv}

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return float(n.value)
        if isinstance(n, ast.BinOp) and type(n.op) in ops:
            return ops[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -ev(n.operand)
        raise ValueError("只能有數字、＋－×÷ 與括號")
    return ev(ast.parse(expr, mode="eval"))


def derived_parts(s, where="derived"):
    """'2008 - 1975 = 33；…' → [dict(expr, operands, result, value)]；格式錯、算不出或算出來和結果不符 → KnowledgeError。"""
    out = []
    for part in (p.strip() for p in re.split(r"[；;]", s)):
        if not part:
            continue
        m = _DERIVED.match(part)
        if not m:
            raise KnowledgeError(f"{where}：derived 要寫成「算式 = 結果」（例 2008 - 1975 = 33），現在是 {part!r}")
        expr = m.group("expr").replace("×", "*").replace("÷", "/").replace("−", "-")
        if re.search(r"\d,(?!\d{3}(?!\d))", expr):
            raise KnowledgeError(f"{where}：derived 的千分位逗號寫錯：{part!r}")
        res = m.group("res").replace("−", "-").replace(",", "")
        try:
            val = _calc(expr.replace(",", ""))
        except (ValueError, SyntaxError, ZeroDivisionError) as e:
            raise KnowledgeError(f"{where}：derived 算不出來（{e}）：{part!r}") from None
        nd = len(res.split(".")[1]) if "." in res else 0
        if abs(val - float(res)) > 0.5 * 10 ** -nd + 1e-9:
            raise KnowledgeError(f"{where}：derived 算出來是 {val:g}，和寫的結果 {res} 不符：{part!r}")
        operands = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", expr)]
        out.append(dict(expr=part, operands=operands, result=float(res), value=val))
    if not out:
        raise KnowledgeError(f"{where}：derived 是空的")
    return out


def _extra(x, where):
    """選用的 derived／more（沒寫就不加鍵，既有產出不變）。"""
    out = {}
    if "derived" in x:
        d = x["derived"]
        if not isinstance(d, str) or not d.strip():
            raise KnowledgeError(f"{where}：derived 要是文字")
        derived_parts(d, where)
        out["derived"] = d.strip()
    if "more" in x:
        mv = x["more"]
        if not isinstance(mv, list) or not mv or not all(isinstance(m, dict) for m in mv):
            raise KnowledgeError(f"{where}：more 要是至少一筆 {{url, source_quality, quote}} 的清單")
        items = []
        for k, m in enumerate(mv):
            wm = f"{where} more 第 {k + 1} 筆"
            bad = sorted(set(m) - set(MORE_KEYS))
            if bad:
                raise KnowledgeError(f"{wm}：不認得的欄位 {'、'.join(bad)}（只能有 {'／'.join(MORE_KEYS)}）")
            it = dict(quote=_s(m, "quote", wm), **_src(m, wm))
            if "source" in m:
                it["source"] = _s(m, "source", wm)
            items.append(it)
        out["more"] = items
    return out


def _fact(f, where):
    out = dict(text=_s(f, "text", where), value=_s(f, "value", where), as_of=_s(f, "as_of", where), source=_s(f, "source", where),
               quote=_s(f, "quote", where))
    out.update(_src(f, where))
    out.update(_extra(f, where))
    return out


def _pending(d, name):
    return [dict(text=_s(p, "text", f"{name} 第 {k + 1} 個 [[pending]]"), **({"inst": p["inst"]} if "inst" in p else {}))
            for k, p in enumerate(_list(d, "pending", name, need=False))]


def load_mechanism(path):
    path = pathlib.Path(path)
    name = path.name
    d = _read(path)
    steps = _list(d, "step", name)
    if not STEP_MIN <= len(steps) <= STEP_MAX:
        raise KnowledgeError(f"{name}：因果鏈要 {STEP_MIN}～{STEP_MAX} 格（現在 {len(steps)} 格）")
    ids = set()
    out_steps = []
    for k, s in enumerate(steps):
        w = f"{name} 第 {k + 1} 格"
        sid = _s(s, "id", w)
        if sid in ids:
            raise KnowledgeError(f"{w}：id {sid!r} 重複")
        ids.add(sid)
        facts = _list(s, "fact", w)
        if len(facts) > 4:
            raise KnowledgeError(f"{w}：每格最多 4 個數字（現在 {len(facts)} 個）")
        out_steps.append(dict(id=sid, title=_s(s, "title", w), plain=_s(s, "plain", w),
                              facts=[_fact(f, f"{w} 第 {j + 1} 個數字") for j, f in enumerate(facts)]))
    mis = d.get("misconception")
    if not isinstance(mis, dict):
        raise KnowledgeError(f"{name}：缺少 [misconception]（常見誤解）")
    w = f"{name} [misconception]"
    fisher = dict(text=_s(mis, "fisher", w), source=_s(mis, "fisher_source", w), quote=_s(mis, "fisher_quote", w))
    fisher.update(_src(mis, w + " 費雪方程式", url_key="fisher_url", q_key="fisher_quality"))
    misc = dict(title=_s(mis, "title", w), plain=_s(mis, "plain", w), fisher=fisher,
                facts=[_fact(f, f"{w} 第 {j + 1} 個數字") for j, f in enumerate(_list(mis, "fact", w))])
    sigs = []
    last = ""
    for k, s in enumerate(_list(d, "signal", name)):
        ws = f"{name} 第 {k + 1} 個 [[signal]]"
        day = _s(s, "date", ws)
        if not DATE_RE.match(day):
            raise KnowledgeError(f"{ws}：date 要是 YYYY-MM-DD（現在是 {day!r}）")
        if day <= last:
            raise KnowledgeError(f"{ws}：時點要照日期先後排（{day} 不晚於 {last}）")
        last = day
        sigs.append(dict(date=day, label=_s(s, "label", ws), what=_s(s, "what", ws), source=_s(s, "source", ws), **_src(s, ws)))
    hyps = [_s(x, "text", f"{name} 第 {k + 1} 個 [[hypothesis]]") for k, x in enumerate(_list(d, "hypothesis", name, need=False))]
    return dict(id=path.stem, event=_s(d, "event", name), title=_s(d, "title", name), lead=_s(d, "lead", name), caveat=_s(d, "caveat", name),
                steps=out_steps, misconception=misc, hypotheses=hyps, signals=sigs, pending=_pending(d, name), file=f"settings/knowledge/mechanisms/{name}")


def load_institutions(path=INST_FILE):
    path = pathlib.Path(path)
    name = path.name
    d = _read(path)
    insts = _list(d, "inst", name)
    keys = set()
    out = []
    for k, x in enumerate(insts):
        w = f"{name} 第 {k + 1} 家"
        key = _s(x, "key", w)
        if key in keys:
            raise KnowledgeError(f"{w}：key {key!r} 重複")
        keys.add(key)
        w = f"{name} {key}"
        kind = dict(text=_s(x, "kind", w), quote=_s(x, "kind_quote", w, empty=True))
        kind.update(_src(x, w + " kind", allow_unverified=True, url_key="kind_url", q_key="kind_quality"))
        mk = x.get("markets")
        if not isinstance(mk, dict) or set(mk) != {m for m, _ in MARKETS}:
            raise KnowledgeError(f"{w}：[inst.markets] 要剛好有 fx／bonds／equities／commodities 四格（現在 {sorted(mk) if isinstance(mk, dict) else mk}）")
        markets = {}
        for m, _lab in MARKETS:
            wm = f"{w} markets.{m}"
            lv = _s(mk[m], "level", wm)
            if lv not in LEVELS:
                raise KnowledgeError(f"{wm}：level 只能是 {'／'.join(LEVELS)}（現在是 {lv!r}）")
            src = _src(mk[m], wm, allow_unverified=True)
            if (lv == "unverified") != (src["source_quality"] == "unverified"):
                raise KnowledgeError(f"{wm}：level 是 unverified 時出處也要是 unverified（反之亦然）")
            markets[m] = dict(level=lv, note=_s(mk[m], "note", wm), **src)
        lev = x.get("leverage")
        if not isinstance(lev, dict):
            raise KnowledgeError(f"{w}：缺少 [inst.leverage]")
        leverage = dict(text=_s(lev, "text", w + " leverage"), quote=_s(lev, "quote", w + " leverage", empty=True),
                        **_src(lev, w + " leverage", allow_unverified=True), **_extra(lev, w + " leverage"))
        events = []
        for j, e in enumerate(_list(x, "event", w)):
            we = f"{w} 第 {j + 1} 件大事"
            yr = _s(e, "year", we)
            if not YEAR_RE.match(yr) or not "2006" <= yr[:4] <= "2026":
                raise KnowledgeError(f"{we}：year 要是 2006～2026 的 \"YYYY\" 或 \"YYYY-YYYY\"（現在是 {yr!r}）")
            events.append(dict(year=yr, text=_s(e, "text", we), quote=_s(e, "quote", we), **_src(e, we), **_extra(e, we)))
        events.sort(key=lambda e: e["year"])
        out.append(dict(key=key, label=_s(x, "label", w), kind=kind, markets=markets, leverage=leverage, events=events,
                        thirteenf=_s(x, "thirteenf", w)))
    pend = _pending(d, name)
    for p in pend:
        if p.get("inst") not in keys:
            raise KnowledgeError(f"{name} [[pending]]：inst {p.get('inst')!r} 不是上面任何一家的 key")
    sec = dict(url=_s(d, "sec_13f_url", name), quote=_s(d, "sec_13f_quote", name), source_quality="high")
    if not sec["url"].startswith("https://"):
        raise KnowledgeError(f"{name}：sec_13f_url 要是 https:// 開頭")
    return dict(note=_s(d, "note", name), sec_13f=sec, institutions=out, pending=pend, file=f"settings/knowledge/{name}",
                levels=LEVELS, markets=[dict(id=m, label=lab) for m, lab in MARKETS], quality_label=QUALITY_LABEL)


def load_checklist(path=CHECK_FILE):
    path = pathlib.Path(path)
    name = path.name
    d = _read(path)
    items = []
    for k, it in enumerate(_list(d, "item", name)):
        w = f"{name} 第 {k + 1} 項"
        items.append(dict(id=_s(it, "id", w), q=_s(it, "q", w), why=_s(it, "why", w), how=_s(it, "how", w),
                          examples=[dict(text=_s(e, "text", f"{w} 第 {j + 1} 個例子"), quote=_s(e, "quote", f"{w} 第 {j + 1} 個例子"),
                                         **_src(e, f"{w} 第 {j + 1} 個例子")) for j, e in enumerate(_list(it, "example", w))]))
    return dict(title=_s(d, "title", name), lead=_s(d, "lead", name), baseline=_s(d, "baseline", name), items=items, file=f"settings/knowledge/{name}")


# ───────────────────────── 規模、橋水輪廓、波克夏逐年、大跌紀錄（2026-11-26） ─────────────────────────

SCALE_KEYS = ("bridgewater", "millennium", "citadel", "renaissance", "twosigma", "deshaw", "aqr", "elliott", "man", "point72", "berkshire")
BASIS = {"net": "基金淨資產／客戶資產", "group": "集團總額（含承諾資本）", "unknown": "出處沒講口徑",
         "raum": "監理口徑 RAUM（Form ADV，含槓桿）", "book": "公司股東權益（不是管理資產）"}
CHANNELS = {"13f": "13F（美股多頭）", "nport": "N-PORT（美國註冊公開基金完整持股）", "eu_shorts": "歐洲／英國具名空單",
            "annual_report": "公司年報／資產負債表", "letters": "公開信／研究刊物"}
VIS_LEVELS = {"full": "看得到整體", "partial": "只看得到一部分", "none": "沒有", "unverified": "UNVERIFIED"}
BW_TOPICS = {"official": "橋水自己的文件", "robbins": "30/40/15/7.5/7.5 的來源", "allw": "ALLW ETF 官網"}
BW_FUNDS = ("Pure Alpha", "All Weather", "部位", "公司")
CRASH_IDS = ("dotcom", "gfc", "covid", "y2022")
ASOF_RE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
STALE_YEARS = 2          # 排名用的數字比查詢年早 2 年以上 → 標「舊」


def _f(x, where):
    """通用事實欄：text、as_of、url、source_quality、quote（不能 unverified）。"""
    a = _s(x, "as_of", where)
    if not ASOF_RE.match(a):
        raise KnowledgeError(f"{where}：as_of 要是 YYYY／YYYY-MM／YYYY-MM-DD（現在是 {a!r}）")
    return dict(text=_s(x, "text", where), as_of=a, quote=_s(x, "quote", where), **_src(x, where), **_extra(x, where))


def _yr(x, where, lo=2000, hi=2026):
    y = _s(x, "year", where)
    if not re.fullmatch(r"\d{4}", y) or not lo <= int(y) <= hi:
        raise KnowledgeError(f"{where}：year 要是 {lo}～{hi} 的 \"YYYY\"（現在是 {y!r}）")
    return y


def _num(x, key, where, need=True):
    v = x.get(key)
    if v is None and not need:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise KnowledgeError(f"{where}：{key} 要是數字（現在是 {v!r}）")
    return float(v)


def _rank(insts, today):
    """依「最新一筆不是 raum 的規模」排序；book（波克夏）不排名；raum 另列。"""
    rows = []
    for x in insts:
        cand = [a for a in x["aum"] if a["basis"] != "raum"]
        raum = [a for a in x["aum"] if a["basis"] == "raum"]
        last = max(cand, key=lambda a: a["as_of"]) if cand else None
        rr = max(raum, key=lambda a: a["as_of"]) if raum else None
        rows.append(dict(key=x["key"], label=x["label"], usd_bn=last["usd_bn"] if last else None, basis=last["basis"] if last else None,
                         as_of=last["as_of"] if last else None, source_quality=last["source_quality"] if last else "unverified",
                         stale=bool(last) and int(today[:4]) - int(last["as_of"][:4]) >= STALE_YEARS,
                         raum_bn=rr["usd_bn"] if rr else None, raum_as_of=rr["as_of"] if rr else None, ranked=bool(last) and last["basis"] != "book"))
    ranked = sorted((r for r in rows if r["ranked"]), key=lambda r: (-r["usd_bn"], r["key"]))
    for k, r in enumerate(ranked):
        r["rank"] = k + 1
    return ranked + [dict(r, rank=None) for r in rows if not r["ranked"]]


def load_scale(path):
    path = pathlib.Path(path)
    name = path.name
    d = _read(path)
    today = _s(d, "checked", name)
    if not DATE_RE.match(today):
        raise KnowledgeError(f"{name}：checked（查證日）要是 YYYY-MM-DD（現在是 {today!r}）")
    insts = _list(d, "inst", name)
    keys = [_s(x, "key", f"{name} 第 {k + 1} 家") for k, x in enumerate(insts)]
    if tuple(keys) != SCALE_KEYS:
        raise KnowledgeError(f"{name}：機構 key 要剛好是 {'、'.join(SCALE_KEYS)}（照這個順序；現在是 {'、'.join(keys)}）")
    out = []
    for x in insts:
        w = f"{name} {x['key']}"
        fd = x.get("founded")
        if not isinstance(fd, dict):
            raise KnowledgeError(f"{w}：缺少 [inst.founded]")
        yr = fd.get("year")
        if isinstance(yr, bool) or not isinstance(yr, int):
            raise KnowledgeError(f"{w} founded：year 要是整數（查不到寫 0）")
        src = _src(fd, w + " founded", allow_unverified=True)
        if (yr == 0) != (src["source_quality"] == "unverified"):
            raise KnowledgeError(f"{w} founded：year = 0（查不到）時出處要是 unverified，反之亦然")
        founded = dict(year=yr, text=_s(fd, "text", w + " founded", empty=True), as_of=fd.get("as_of", ""),
                       quote=_s(fd, "quote", w + " founded", empty=src["source_quality"] == "unverified"), **src, **_extra(fd, w + " founded"))
        aum = []
        for j, a in enumerate(_list(x, "aum", w)):
            wa = f"{w} 第 {j + 1} 個規模"
            b = _s(a, "basis", wa)
            if b not in BASIS:
                raise KnowledgeError(f"{wa}：basis 只能是 {'／'.join(BASIS)}（現在是 {b!r}）")
            if b == "book" and x["key"] != "berkshire":
                raise KnowledgeError(f"{wa}：basis = book 只用在波克夏")
            v = _num(a, "usd_bn", wa)
            if v <= 0:
                raise KnowledgeError(f"{wa}：usd_bn 要大於 0")
            aum.append(dict(usd_bn=v, basis=b, basis_note=_s(a, "basis_note", wa), **_f(a, wa)))
        if len(aum) < 2:
            raise KnowledgeError(f"{w}：[[inst.aum]] 至少要 2 個時點（現在 {len(aum)} 個）")
        aum.sort(key=lambda a: a["as_of"])
        mk = x.get("markets")
        if not isinstance(mk, dict) or set(mk) != {m for m, _ in MARKETS}:
            raise KnowledgeError(f"{w}：[inst.markets] 要剛好有 fx／bonds／equities／commodities 四格")
        markets = {}
        for m, _lab in MARKETS:
            wm = f"{w} markets.{m}"
            lv = _s(mk[m], "level", wm)
            if lv not in LEVELS:
                raise KnowledgeError(f"{wm}：level 只能是 {'／'.join(LEVELS)}（現在是 {lv!r}）")
            s2 = _src(mk[m], wm, allow_unverified=True)
            if (lv == "unverified") != (s2["source_quality"] == "unverified"):
                raise KnowledgeError(f"{wm}：level 是 unverified 時出處也要是 unverified（反之亦然）")
            markets[m] = dict(level=lv, note=_s(mk[m], "note", wm), **s2)
        vis = {}
        for j, v in enumerate(_list(x, "visibility", w)):
            wv = f"{w} 第 {j + 1} 個 visibility"
            ch, lv = _s(v, "channel", wv), _s(v, "level", wv)
            if ch not in CHANNELS:
                raise KnowledgeError(f"{wv}：channel 只能是 {'／'.join(CHANNELS)}（現在是 {ch!r}）")
            if ch in vis:
                raise KnowledgeError(f"{wv}：channel {ch!r} 重複")
            if lv not in VIS_LEVELS:
                raise KnowledgeError(f"{wv}：level 只能是 {'／'.join(VIS_LEVELS)}（現在是 {lv!r}）")
            vis[ch] = dict(level=lv, text=_s(v, "text", wv), **_src(v, wv, allow_unverified=True))
        if set(vis) != set(CHANNELS):
            raise KnowledgeError(f"{w}：visibility 要 {'／'.join(CHANNELS)} 五個管道各一筆（缺 {sorted(set(CHANNELS) - set(vis))}）")
        style = dict(text=_s(x, "style", w), quote=_s(x, "style_quote", w))
        style.update(_src(x, w + " style", url_key="style_url", q_key="style_quality"))
        out.append(dict(key=x["key"], label=_s(x, "label", w), style=style, visibility_summary=_s(x, "visibility_summary", w),
                        founded=founded, aum=aum, markets=markets, visibility=vis))
    pend = _pending(d, name)
    for p in pend:
        if "inst" in p and p["inst"] not in SCALE_KEYS:
            raise KnowledgeError(f"{name} [[pending]]：inst {p['inst']!r} 不是 11 家的 key")
    claims = d.get("meeting_claims", [])
    if not isinstance(claims, list) or not all(isinstance(c, str) and c.strip() for c in claims):
        raise KnowledgeError(f"{name}：meeting_claims 要是文字清單")
    return dict(title=_s(d, "title", name), checked=today, note=_s(d, "note", name), meeting_claims=claims, institutions=out, ranking=_rank(out, today),
                pending=pend, file=f"settings/knowledge/{name}")


def load_bridgewater(path):
    path = pathlib.Path(path)
    name = path.name
    d = _read(path)
    strat = []
    for k, s in enumerate(_list(d, "strategy", name)):
        w = f"{name} 第 {k + 1} 個 [[strategy]]"
        v = _num(s, "usd_bn", w, need=False)
        strat.append(dict(name=_s(s, "name", w), usd_bn=v if v else None, **_f(s, w)))
    aw = []
    for k, s in enumerate(_list(d, "all_weather", name)):
        w = f"{name} 第 {k + 1} 個 [[all_weather]]"
        t = _s(s, "topic", w)
        if t not in BW_TOPICS:
            raise KnowledgeError(f"{w}：topic 只能是 {'／'.join(BW_TOPICS)}（現在是 {t!r}）")
        aw.append(dict(topic=t, **_f(s, w)))
    if {a["topic"] for a in aw} != set(BW_TOPICS):
        raise KnowledgeError(f"{name}：[[all_weather]] 三個 topic（{'／'.join(BW_TOPICS)}）都要至少一條")
    years = []
    for k, s in enumerate(_list(d, "year", name)):
        w = f"{name} 第 {k + 1} 個 [[year]]"
        fund = _s(s, "fund", w)
        if fund not in BW_FUNDS:
            raise KnowledgeError(f"{w}：fund 只能是 {'／'.join(BW_FUNDS)}（現在是 {fund!r}）")
        years.append(dict(year=_yr(s, w), fund=fund, return_pct=_num(s, "return_pct", w, need=False), **_f(s, w)))
    years.sort(key=lambda y: (y["year"], BW_FUNDS.index(y["fund"])))
    concl = _s(d, "conclusion", name)
    if "整理者判斷" not in concl:
        raise KnowledgeError(f"{name}：conclusion 要標明「整理者判斷」")
    return dict(title=_s(d, "title", name), lead=_s(d, "lead", name), caveat=_s(d, "caveat", name), conclusion=concl,
                strategies=strat, all_weather=aw, topics=BW_TOPICS, years=years, pending=_pending(d, name), file=f"settings/knowledge/{name}")


def load_berkshire(path):
    path = pathlib.Path(path)
    name = path.name
    d = _read(path)
    years = sorted((dict(year=_yr(s, f"{name} 第 {k + 1} 個 [[year]]"), **_f(s, f"{name} 第 {k + 1} 個 [[year]]"))
                    for k, s in enumerate(_list(d, "year", name))), key=lambda y: (y["year"], y["as_of"]))
    cash = []
    for k, s in enumerate(_list(d, "cash", name, need=False)):
        w = f"{name} 第 {k + 1} 個 [[cash]]"
        cash.append(dict(year=_yr(s, w), usd_bn=_num(s, "usd_bn", w), basis_note=_s(s, "basis_note", w), **_f(s, w)))
    if len({c["year"] for c in cash}) != len(cash):
        raise KnowledgeError(f"{name}：[[cash]] 同一年不能有兩筆")
    cash.sort(key=lambda c: c["year"])
    bg = [_f(s, f"{name} 第 {k + 1} 個 [[background]]") for k, s in enumerate(_list(d, "background", name, need=False))]
    return dict(title=_s(d, "title", name), lead=_s(d, "lead", name), caveat=_s(d, "caveat", name), years=years, cash=cash, background=bg,
                pending=_pending(d, name), file=f"settings/knowledge/{name}")


def load_crash(path):
    path = pathlib.Path(path)
    name = path.name
    d = _read(path)
    crashes = []
    for k, c in enumerate(_list(d, "crash", name)):
        w = f"{name} 第 {k + 1} 段"
        cid = _s(c, "id", w)
        if cid not in CRASH_IDS:
            raise KnowledgeError(f"{w}：id 只能是 {'／'.join(CRASH_IDS)}（現在是 {cid!r}）")
        ents = []
        for j, e in enumerate(_list(c, "entry", w, need=False)):
            we = f"{w} 第 {j + 1} 條紀錄"
            inst = _s(e, "inst", we)
            if inst not in SCALE_KEYS:
                raise KnowledgeError(f"{we}：inst {inst!r} 不是 11 家的 key")
            ents.append(dict(inst=inst, **_f(e, we)))
        crashes.append(dict(id=cid, label=_s(c, "label", w), period=_s(c, "period", w),
                            market=[_f(m, f"{w} 第 {j + 1} 條市場") for j, m in enumerate(_list(c, "market", w))], entries=ents))
    if [c["id"] for c in crashes] != list(CRASH_IDS):
        raise KnowledgeError(f"{name}：要剛好四段、照順序 {'／'.join(CRASH_IDS)}")
    hyps = [_s(x, "text", f"{name} 第 {k + 1} 個 [[hypothesis]]") for k, x in enumerate(_list(d, "hypothesis", name))]
    if not 3 <= len(hyps) <= 5 or not all(h.startswith("假說") for h in hyps):
        raise KnowledgeError(f"{name}：[[hypothesis]] 要 3～5 條、每條以「假說」開頭（現在 {len(hyps)} 條）")
    pend = _pending(d, name)
    for p in pend:
        if "inst" in p and p["inst"] not in SCALE_KEYS:
            raise KnowledgeError(f"{name} [[pending]]：inst {p['inst']!r} 不是 11 家的 key")
    return dict(title=_s(d, "title", name), lead=_s(d, "lead", name), caveat=_s(d, "caveat", name), crashes=crashes, hypotheses=hyps,
                pending=pend, file=f"settings/knowledge/{name}")


def load_scale_all(know_dir=KNOW):
    """四份檔（inst_scale／bridgewater_profile／berkshire_profile／crash_playbook）都在才回傳；一份都沒有 → None（既有產出不變）。"""
    know_dir = pathlib.Path(know_dir)
    files = ("inst_scale.toml", "bridgewater_profile.toml", "berkshire_profile.toml", "crash_playbook.toml")
    have = [f for f in files if (know_dir / f).exists()]
    if not have:
        return None
    if len(have) != len(files):
        raise KnowledgeError(f"規模檔要四份一起：缺 {'、'.join(f for f in files if f not in have)}")
    S = load_scale(know_dir / files[0])
    S.update(bridgewater=load_bridgewater(know_dir / files[1]), berkshire=load_berkshire(know_dir / files[2]), crash=load_crash(know_dir / files[3]),
             basis=BASIS, channels=CHANNELS, vis_levels=VIS_LEVELS, levels=LEVELS, markets=[dict(id=m, label=lab) for m, lab in MARKETS],
             quality_label=QUALITY_LABEL)
    return S


# ───────────────────────── 出處自查（離線，--check-quotes；2026-11-26 規格 L） ─────────────────────────
# 和獨立稽核（gfd/audit_cite.py，feat/audit 分支）同樣的離線檢查：敘述（text／value）裡的每個數字、結構化的 usd_bn／return_pct，
# 都要出現在 quote ∪ more 的 quote ∪ derived 的結果裡（年份也可以對 as_of／網址；月份可以對英文月份名）。
# 抽數字與容許誤差照抄稽核的規則（四捨五入到敘述的位數後相等），另外加：derived 的結果算數（單位可差 10³／10⁶／10⁹／10¹²，
# 因為算式用出處的單位，例 billion）、derived 的每個運算元（1 與 100 這種換算常數除外）也要在 quote／more 裡找得到。
CITE_FILES = ("inst_scale.toml", "bridgewater_profile.toml", "berkshire_profile.toml", "crash_playbook.toml", "institutions.toml", "mechanisms/lehman08.toml")
_MONTHS = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"])}
_MONTHS.update({m[:3]: v for m, v in list(_MONTHS.items())})
_MONTHS["sept"] = 9
_ZH_UNIT = {"兆": 1e12, "億": 1e8, "萬": 1e4}
_EN_UNIT = {"trillion": 1e12, "tn": 1e12, "billion": 1e9, "bn": 1e9, "b": 1e9, "million": 1e6, "mn": 1e6, "m": 1e6, "mil": 1e6, "thousand": 1e3, "k": 1e3}
_ZNUM = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(兆|億|萬|%|％|個百分點|bp)?")
_ENUM = re.compile(r"(?:(?<=US\$)|(?<=USD)|(?<![\w.]))\$?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(trillion|tn|billion|bn|b|million|mn|mil|m|thousand|k|percent|per cent|%|bp|basis points)?(?![a-z])", re.I)
_ISO = re.compile(r"(?<!\d)((?:18|19|20)\d\d)-(\d\d)(?:-(\d\d))?(?!\d)")
_UNIT_STEPS = (1.0, 1e3, 1e6, 1e9, 1e12)


def cite_entries(know_dir=KNOW):
    """六份知識檔裡每一個有 quote 的表格（more 裡的不算一條，併進所屬那條）。"""
    out = []
    for fn in CITE_FILES:
        p = pathlib.Path(know_dir) / fn
        if not p.exists():
            continue
        d = _read(p)

        def walk(o, path):
            if isinstance(o, dict):
                if o.get("quote"):
                    more = [m for m in o.get("more", []) if isinstance(m, dict)]
                    out.append(dict(file=fn, path=path, text=str(o.get("text") or ""), value=str(o.get("value") or ""), quote=str(o["quote"]),
                                    url=str(o.get("url") or ""), as_of=str(o.get("as_of") or o.get("year") or ""), usd_bn=o.get("usd_bn"),
                                    return_pct=o.get("return_pct"), derived=o.get("derived") or "", more=more))
                for k, v in o.items():
                    if k != "more":
                        walk(v, f"{path}.{k}" if path else k)
            elif isinstance(o, list):
                for i, v in enumerate(o):
                    walk(v, f"{path}[{i}]")
        walk(d, "")
    return out


def _text_numbers(s):
    s = _ISO.sub(" ", s)
    ms = list(_ZNUM.finditer(s))
    out = []
    for k, m in enumerate(ms):
        unit = m.group(3)
        if unit is None and k + 1 < len(ms) and ms[k + 1].group(3) in _ZH_UNIT and re.fullmatch(r"\s*[～~\-–到至]\s*", s[m.end():ms[k + 1].start()]):
            unit = ms[k + 1].group(3)
        whole, dec = m.group(1).replace(",", ""), m.group(2) or ""
        v, mult = float(whole + dec), _ZH_UNIT.get(unit, 1.0)
        nd = len(dec) - 1 if dec else 0
        is_year = unit is None and not dec and 1800 <= v <= 2100 and len(whole) == 4
        is_month = unit is None and not dec and s[m.end():m.end() + 2].lstrip().startswith("月")
        out.append((m.group(0).strip(), v * mult, 0.5 * 10 ** -nd * mult, is_year, is_month))
    return out


def _quote_numbers(q):
    vals, months = [], set()
    for m in _ENUM.finditer(q):
        u = (m.group(3) or "").lower()
        v = float(m.group(1).replace(",", "") + (m.group(2) or ""))
        vals.append(v * _EN_UNIT.get(u, 1.0))
        if not u and "," in m.group(1):
            vals.append(v * 1e6)
        if u in ("b", "m") and not q[m.start():m.end()].startswith("$"):
            vals.append(v)
    for m in _ZNUM.finditer(q):
        vals.append(float(m.group(1).replace(",", "") + (m.group(2) or "")) * _ZH_UNIT.get(m.group(3), 1.0))
    for w in re.findall(r"[A-Za-z]+", q):
        if w.lower() in _MONTHS:
            months.add(_MONTHS[w.lower()])
    return vals, months


def check_entry(e):
    """→ 找不到的數字清單（空＝通過）。"""
    quotes = [e["quote"]] + [str(m.get("quote") or "") for m in e["more"]]
    urls = [e["url"]] + [str(m.get("url") or "") for m in e["more"]]
    qv, qm = [], set()
    for q in quotes:
        v, mo = _quote_numbers(q)
        qv += v
        qm |= mo
    years = set(re.findall(r"(?<!\d)(1[89]\d\d|20\d\d)(?!\d)", e["as_of"] + " " + " ".join(urls)))
    as_nums = {int(x) for x in re.findall(r"\d+", e["as_of"])}
    miss = []
    dv = []
    if e["derived"]:
        try:
            parts = derived_parts(str(e["derived"]))
        except KnowledgeError as ex:
            return [f"derived 格式錯：{ex}"]
        for p in parts:
            for o in p["operands"]:
                if o in (1.0, 100.0):
                    continue
                if not any(abs(o * u - q) <= 1e-6 * max(1.0, abs(q)) for q in qv for u in _UNIT_STEPS) and not (o == int(o) and str(int(o)) in years):
                    miss.append(f"derived 運算元 {o:g}")
            dv += [abs(p["value"]) * u for u in _UNIT_STEPS]
    pool = [abs(q) for q in qv] + dv
    for t in (e["text"], e["value"]):
        for disp, v, tol, is_year, is_month in _text_numbers(t):
            if any(abs(abs(v) - q) <= tol + 1e-9 * max(1.0, q) for q in pool):
                continue
            if is_year and str(int(v)) in years:
                continue
            if is_month and (int(v) in qm or int(v) in as_nums):
                continue
            miss.append(disp)
        for d in (m.group(0) for m in _ISO.finditer(t)):
            y, mo = d[:4], int(d[5:7])
            if (d[:7] in e["as_of"]) or (y in years and (mo in qm or any(str(mo) in u or d[:7].replace("-", "/") in u for u in urls))) or any(d in q for q in quotes):
                continue
            miss.append(d)
    for f, mult in (("usd_bn", 1e9), ("return_pct", 1.0)):
        x = e.get(f)
        if x in (None, "", 0, 0.0) or isinstance(x, bool):
            continue
        x = float(x)
        dec = len(str(x).split(".")[1].rstrip("0")) if "." in str(x) else 0
        tol = 0.5 * 10 ** -dec * mult
        if not any(abs(abs(x * mult) - q) <= tol + 1e-9 * q for q in pool):
            miss.append(f"{f}={x:g}")
    return miss


def check_quotes(know_dir=KNOW, log=print):
    """→ [(檔名｜位置, 找不到的數字, 敘述)]。"""
    bad = []
    E = cite_entries(know_dir)
    for e in E:
        miss = check_entry(e)
        if miss:
            bad.append((f"{e['file']}｜{e['path']}", miss, (e["text"] + (f"｜value：{e['value']}" if e["value"] else ""))[:200]))
    log(f"[csknow] 出處自查：{len(E)} 條有原文摘錄，{len(bad)} 條還有數字找不到")
    for w, miss, t in bad:
        log(f"  {w}：找不到 {'、'.join(miss)}｜{t}")
    return bad


# ───────────────────────── 市場訊號（既有日線，只描述） ─────────────────────────

def _r(v, nd=2):
    return round(float(v), nd) if v is not None and math.isfinite(float(v)) else None


def _chg(a, b, unit):
    if a is None or b is None or not (math.isfinite(a) and math.isfinite(b)):
        return None
    if unit == "bp":
        return (b - a) * 100
    if unit == "pt":
        return b - a
    return None if a <= 0 else 100 * (b / a - 1)          # 簡單報酬 %（和事件研究網頁同一口徑）


def _unit(sym):
    return "bp" if sym in ("^TNX", "^IRX") else "pt" if sym == "^VIX" else "%"


def _proxy_on(rec, day):
    p = rec.get("proxy") or None
    return dict(name=p.get("name"), until=p.get("until")) if p and p.get("until") and day <= p["until"] else None


def market_signals(daily, signals):
    """每個時點：每個序列「時點日之前最後一個收盤」的水準、相對上一個時點的變動、隔一個交易日的變動。只用描述，不做任何檢定。"""
    rows = []
    prev = {}
    for s in signals:
        cells = []
        for sym, label in SIG_SERIES:
            rec = (daily or {}).get(sym)
            if not rec or not rec.get("dates"):
                cells.append(dict(sym=sym, label=label, unit=_unit(sym), level=None))
                continue
            dates, c = rec["dates"], rec["closes"]
            i = bisect.bisect_left(dates, s["date"]) - 1            # 時點日之前最後一個收盤
            j = bisect.bisect_left(dates, s["date"])                # 時點日當天或之後第一個收盤
            if i < 0:
                cells.append(dict(sym=sym, label=label, unit=_unit(sym), level=None))
                continue
            u = _unit(sym)
            a = c[i]
            nxt = _chg(a, c[j], u) if j < len(c) else None
            since = _chg(c[prev[sym]], a, u) if sym in prev else None
            cells.append(dict(sym=sym, label=label, unit=u, base_date=dates[i], level=_r(a), next_date=dates[j] if j < len(c) else None,
                              next=_r(nxt), since_prev=_r(since), proxy=_proxy_on(rec, dates[i])))
            prev[sym] = i
        rows.append(dict(date=s["date"], label=s["label"], cells=cells))
    return rows


def chart_series(daily):
    out = {}
    for sym in CHART_SERIES:
        rec = (daily or {}).get(sym)
        if not rec:
            continue
        d, c = rec["dates"], rec["closes"]
        i0, i1 = bisect.bisect_left(d, CHART_FROM), bisect.bisect_right(d, CHART_TO)
        idx = list(range(i0, i1, CHART_STEP))
        if idx and idx[-1] != i1 - 1:
            idx.append(i1 - 1)
        pts = [[d[k], _r(c[k])] for k in idx if c[k] is not None and math.isfinite(c[k])]
        if pts:
            out[sym] = dict(name=rec.get("name", sym), unit=_unit(sym), pts=pts)
    return out


# ───────────────────────── 組裝、寫檔 ─────────────────────────

def payload(daily, know_dir=KNOW):
    """三段全部讀進來（任何一份格式錯 → KnowledgeError）。daily＝data/raw/daily_cascade.json 的 series（None → 沒有市場訊號）。"""
    know_dir = pathlib.Path(know_dir)
    mech = {}
    mdir = know_dir / "mechanisms"
    for p in sorted(mdir.glob("*.toml")) if mdir.exists() else []:
        m = load_mechanism(p)
        if m["event"] in mech:
            raise KnowledgeError(f"{p.name}：事件 {m['event']!r} 已經有另一份機制檔")
        m["market"] = market_signals(daily, m["signals"]) if daily else None
        m["chart"] = chart_series(daily) if daily else None
        m["signal_note"] = SIGNAL_NOTE
        m["quality_label"] = QUALITY_LABEL
        mech[m["event"]] = m
    P = dict(mech=mech, institutions=load_institutions(know_dir / "institutions.toml"), checklist=load_checklist(know_dir / "excess_checklist.toml"))
    S = load_scale_all(know_dir)                      # 2026-11-26：規模／橋水輪廓／波克夏逐年／大跌紀錄（新鍵 scale；沒有這些檔就不加）
    if S is not None:
        P["scale"] = S
    return P


def build(log=print, raw_dir=RAW, out_dir=OUT_DIR, know_dir=KNOW):
    """analysis.run 呼叫：寫 data/casestudy/knowledge.json。失敗由呼叫端記 SOFT_FAILS（網頁沿用上一次的檔）。"""
    p = pathlib.Path(raw_dir) / "daily_cascade.json"
    daily = json.loads(p.read_text(encoding="utf-8"))["series"] if p.exists() else None
    P = payload(daily, know_dir)
    out = pathlib.Path(out_dir) / OUT_NAME
    out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(P, ensure_ascii=False, separators=(",", ":"))
    if not out.exists() or out.read_text(encoding="utf-8") != text:
        tmp = out.with_name(out.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(out)
    I = P["institutions"]
    log(f"[csknow] 機制鏈 {len(P['mech'])} 份、機構 {len(I['institutions'])} 家（大事 {sum(len(x['events']) for x in I['institutions'])} 條、"
        f"待查 {len(I['pending'])} 條）、拆解清單 {len(P['checklist']['items'])} 項"
        + (f"、規模 {len(P['scale']['institutions'])} 家（大跌紀錄 {sum(len(c['entries']) for c in P['scale']['crash']['crashes'])} 條）" if "scale" in P else "")
        + f" → {out}")
    return P


# ───────────────────────── Markdown ─────────────────────────

def _q(x):
    return "UNVERIFIED" if x == "unverified" else x


def _cell(v):
    return str(v).replace("|", "／").replace("\n", " ")


def _fmt(v, unit, signed=True):
    if v is None:
        return "—"
    if unit == "bp":
        return f"{v:+.0f}bp" if signed else f"{v:.2f}%"
    if unit == "pt":
        return f"{v:+.1f} 點" if signed else f"{v:.1f}"
    return f"{v:+.1f}%" if signed else f"{v:,.2f}"


def markdown_mechanism(m, checklist=None):
    L = [f"# {m['title']}", "", m["lead"], "", f"> 限制：{m['caveat']}", "",
         "出處等級：high＝官方／法院／原始文件；medium＝主要媒體／可信二手；low＝維基／轉載。每個數字後面附原文摘錄，方便回去核對。", ""]
    L += ["## 因果鏈", ""]
    for k, s in enumerate(m["steps"]):
        L += [f"### {k + 1}. {s['title']}", "", s["plain"], ""]
        for f in s["facts"]:
            L.append(f"- **{f['value']}**：{f['text']}（{f['as_of']}；{f['source']}；出處等級 {f['source_quality']}）  ")
            L.append(f"  原文：\"{f['quote']}\" <{f['url']}>{_xmd(f)}")
        L.append("")
    M = m["misconception"]
    L += [f"## {M['title']}", "", M["plain"], ""]
    for f in M["facts"]:
        L.append(f"- {f['as_of']}：{f['text']}（{f['source']}；{f['source_quality']}）  ")
        L.append(f"  原文：\"{f['quote']}\" <{f['url']}>{_xmd(f)}")
    F = M["fisher"]
    L += ["", f"**{F['text']}**（{F['source']}；{F['source_quality']}；原文：\"{F['quote']}\" <{F['url']}>）", ""]
    if m["hypotheses"]:
        L += ["## 研究假說（不是事實，要另外檢驗）", ""] + [f"- {h}" for h in m["hypotheses"]] + [""]
    L += ["## 當時的市場訊號（只描述，不代表可預測）", "", m["signal_note"], ""]
    for s in m["signals"]:
        L.append(f"- **{s['date']} {s['label']}**：{s['what']}（{s['source']}；{s['source_quality']}；<{s['url']}>）")
    if m.get("market"):
        L += ["", "| 時點 | " + " | ".join(c["label"] for c in m["market"][0]["cells"]) + " |", "|" + "---|" * (1 + len(m["market"][0]["cells"]))]
        for row in m["market"]:
            cells = []
            for c in row["cells"]:
                if c.get("level") is None:
                    cells.append("—")
                    continue
                t = f"{_fmt(c['level'], c['unit'], signed=False)}；隔日 {_fmt(c['next'], c['unit'])}"
                if c.get("since_prev") is not None:
                    t += f"；比上一時點 {_fmt(c['since_prev'], c['unit'])}"
                if c.get("proxy"):
                    t += f"（代理：{c['proxy']['name']}）"
                cells.append(t)
            L.append(f"| {row['date']} {_cell(row['label'])} | " + " | ".join(_cell(x) for x in cells) + " |")
        L += ["", "數字＝時點日之前最後一個收盤（殖利率是 %，變動是 bp；VIX 是點）；「隔日」＝時點日當天或之後第一個收盤相對它的變動。"]
    if m["pending"]:
        L += ["", "## 待查清單（查不到或還沒開原頁，沒有寫進上面）", ""] + [f"- {p['text']}" for p in m["pending"]]
    if checklist:
        L += ["", markdown_checklist(checklist)]
    L += ["", f"（來源檔：{m['file']}；格式說明在檔頭）"]
    return "\n".join(L).rstrip() + "\n"


def markdown_checklist(C):
    L = [f"## {C['title']}", "", C["lead"], "", C["baseline"], "",
         "| # | 要問的問題 | 為什麼會讓報酬變高 | 怎麼查 | 歷史例子（出處等級） |", "|---|---|---|---|---|"]
    for k, it in enumerate(C["items"]):
        ex = "；".join(f"{e['text']}（{e['source_quality']}，<{e['url']}>）" for e in it["examples"])
        L.append(f"| {k + 1} | {_cell(it['q'])} | {_cell(it['why'])} | {_cell(it['how'])} | {_cell(ex)} |")
    return "\n".join(L)


def markdown_institutions(I):
    L = ["# 10 家大型資金機構：20 年（2006～2026）策略檔案", "", f"> {I['note']}", "",
         "四大市場格子：" + "、".join(f"{v}" for v in I["levels"].values()) + "。出處等級 high／medium／low；UNVERIFIED＝查不到可靠出處（見最後的待查清單）。", "",
         f"13F 涵蓋範圍（SEC 常見問答，high）：\"{I['sec_13f']['quote']}\" <{I['sec_13f']['url']}>", ""]
    L += ["## 一眼看完", "", "| 機構 | 策略類型 | " + " | ".join(lab["label"] for lab in I["markets"]) + " |", "|---|---|" + "---|" * len(I["markets"])]
    for x in I["institutions"]:
        L.append(f"| {x['label']} | {_cell(x['kind']['text'])} | " + " | ".join(I["levels"][x["markets"][m["id"]]["level"]] for m in I["markets"]) + " |")
    for x in I["institutions"]:
        L += ["", f"## {x['label']}", "", f"**策略類型**：{x['kind']['text']}（{_q(x['kind']['source_quality'])}"
              + (f"；原文：\"{x['kind']['quote']}\" <{x['kind']['url']}>" if x["kind"]["url"] else "") + "）", ""]
        for m in I["markets"]:
            c = x["markets"][m["id"]]
            L.append(f"- {m['label']}：**{I['levels'][c['level']]}**——{c['note']}" + (f"（{c['source_quality']}，<{c['url']}>）" if c["url"] else "（UNVERIFIED）"))
        lv = x["leverage"]
        L += ["", f"**槓桿與工具**：{lv['text']}" + (f"（{lv['source_quality']}；原文：\"{lv['quote']}\" <{lv['url']}>{_xmd(lv)}）" if lv["url"] else "（UNVERIFIED）"), "",
              "**公開大事**：", ""]
        for e in x["events"]:
            L.append(f"- {e['year']}：{e['text']}（{e['source_quality']}）  ")
            L.append(f"  原文：\"{e['quote']}\" <{e['url']}>{_xmd(e)}")
        L += ["", f"**13F 看得到／看不到（依 SEC 13F 常見問答推論）**：{x['thirteenf']}"]
        pend = [p["text"] for p in I["pending"] if p.get("inst") == x["key"]]
        if pend:
            L += ["", "待查：" + "；".join(pend)]
    L += ["", f"（來源檔：{I['file']}；格式說明在檔頭）"]
    return "\n".join(L).rstrip() + "\n"


def _bn(v):
    if v is None:
        return "—"
    return f"{v * 10:,.0f} 億美元" + (f"（約 {v / 1000:.1f} 兆）" if v >= 1000 else "")


def _xmd(x):
    """derived／more 的 Markdown 尾巴（沒有就是空字串）。"""
    t = f"（推算：{x['derived']}）" if x.get("derived") else ""
    for m in x.get("more") or []:
        t += f"；另見（出處等級 {m['source_quality']}）原文：\"{m['quote']}\" <{m['url']}>"
    return t


def _src_md(x):
    if not x.get("url"):
        return "（UNVERIFIED）"
    return f"（{x['as_of'] + '；' if x.get('as_of') else ''}出處等級 {x['source_quality']}；原文：\"{x['quote']}\" <{x['url']}>{_xmd(x)}）" if x.get("quote") \
        else f"（出處等級 {x['source_quality']} <{x['url']}>）"


def _pct(v):
    return "" if v is None else f"{v:+.1f}%"


def markdown_scale(S):
    B, Bk, C = S["bridgewater"], S["berkshire"], S["crash"]
    lab = {x["key"]: x["label"] for x in S["institutions"]}
    L = [f"# {S['title']}", "", f"查證日 {S['checked']}。", "", f"> 限制：{S['note']}", "",
         "出處等級：high＝官方／監理／公司文件；medium＝主要媒體；low＝維基、轉載、第三方轉錄。UNVERIFIED＝查不到。每個數字後面附原文摘錄與網址，方便回去核對。", ""]
    L += ["## 會議說法查證", ""] + [f"- {c}" for c in S["meeting_claims"]] + [""]
    L += ["## 規模排名（最新一筆，不含監理口徑）", "",
          "| 名次 | 機構 | 最新規模 | 口徑 | 時點 | 出處等級 | 監理口徑 RAUM（含槓桿，參考） |", "|---|---|---|---|---|---|---|"]
    for r in S["ranking"]:
        L.append(f"| {r['rank'] or '不排名'} | {r['label']} | {_bn(r['usd_bn'])} | {S['basis'].get(r['basis'], '—')} | {r['as_of'] or '—'}"
                 f"{'（舊，' + str(STALE_YEARS) + ' 年以上）' if r['stale'] else ''} | {_q(r['source_quality'])} | "
                 f"{_bn(r['raum_bn']) + '（' + r['raum_as_of'] + '）' if r['raum_bn'] else '—'} |")
    L += ["", "口徑不同的數字放在同一張表只為了排順序，差距小的名次不可靠；監理口徑是第三方轉錄（low），不連 sec.gov 核對。", ""]
    L += ["## 一眼看完：四大市場與整體輪廓公開程度", "",
          "| 機構 | 成立 | 策略一句話 | " + " | ".join(m["label"] for m in S["markets"]) + " | " + " | ".join(S["channels"][c].split("（")[0] for c in S["channels"]) + " |",
          "|---|---|---|" + "---|" * (len(S["markets"]) + len(S["channels"]))]
    for x in S["institutions"]:
        L.append(f"| {x['label']} | {x['founded']['year'] or 'UNVERIFIED'} | {_cell(x['style']['text'])} | "
                 + " | ".join(S["levels"][x["markets"][m["id"]]["level"]] for m in S["markets"]) + " | "
                 + " | ".join(S["vis_levels"][x["visibility"][c]["level"]] for c in S["channels"]) + " |")
    for x in S["institutions"]:
        f = x["founded"]
        L += ["", f"## {x['label']}", "", f"**策略**：{x['style']['text']}{_src_md(dict(x['style'], as_of=''))}", "",
              f"**成立**：{f['year'] or 'UNVERIFIED'}——{f['text']}{_src_md(dict(f, as_of=''))}", "", "**規模時點**：", ""]
        for a in x["aum"]:
            L.append(f"- {a['as_of']}：**{_bn(a['usd_bn'])}**（{S['basis'][a['basis']]}；{a['basis_note']}）——{a['text']}  ")
            L.append(f"  出處等級 {a['source_quality']}；原文：\"{a['quote']}\" <{a['url']}>{_xmd(a)}")
        L += ["", "**四大市場**：", ""]
        for m in S["markets"]:
            c = x["markets"][m["id"]]
            L.append(f"- {m['label']}：**{S['levels'][c['level']]}**——{c['note']}" + (f"（{c['source_quality']}，<{c['url']}>）" if c["url"] else "（UNVERIFIED）"))
        L += ["", f"**整體輪廓公開程度**：{x['visibility_summary']}", ""]
        for ch, chl in S["channels"].items():
            v = x["visibility"][ch]
            L.append(f"- {chl}：**{S['vis_levels'][v['level']]}**——{v['text']}" + (f"（{v['source_quality']}，<{v['url']}>）" if v["url"] else "（推論或查不到，無出處）"))
        pend = [p["text"] for p in S["pending"] if p.get("inst") == x["key"]]
        if pend:
            L += ["", "待查：" + "；".join(pend)]
    # 橋水
    L += ["", f"## {B['title']}", "", B["lead"], "", f"> 限制：{B['caveat']}", "", f"**{B['conclusion']}**", "", "### 旗下策略", ""]
    for s in B["strategies"]:
        L.append(f"- **{s['name']}**{'（約 ' + _bn(s['usd_bn']) + '）' if s['usd_bn'] else ''}：{s['text']}{_src_md(s)}")
    L += ["", "### All Weather：資產類別怎麼配", ""]
    for t, tl in B["topics"].items():
        L += [f"**{tl}**", ""] + [f"- {a['text']}{_src_md(a)}" for a in B["all_weather"] if a["topic"] == t] + [""]
    L += ["### 逐年（有紀錄的年份）", "", "| 年 | 類別 | 年報酬 | 內容 | 出處等級 | 出處 |", "|---|---|---|---|---|---|"]
    for y in B["years"]:
        L.append(f"| {y['year']} | {y['fund']} | {_pct(y['return_pct'])} | {_cell(y['text'] + _xmd(y))} | {y['source_quality']} | <{y['url']}> |")
    if B["pending"]:
        L += ["", "待查：", ""] + [f"- {p['text']}" for p in B["pending"]]
    # 波克夏
    L += ["", f"## {Bk['title']}", "", Bk["lead"], "", f"> 限制：{Bk['caveat']}", "", "### 背景", ""]
    L += [f"- {b['text']}{_src_md(b)}" for b in Bk["background"]]
    L += ["", "### 逐年大動作", "", "| 年 | 內容 | 出處等級 | 原文 | 出處 |", "|---|---|---|---|---|"]
    for y in Bk["years"]:
        L.append(f"| {y['year']} | {_cell(y['text'])} | {y['source_quality']} | {_cell(y['quote'] + _xmd(y))} | <{y['url']}> |")
    L += ["", "### 年底現金（口徑見各列）", "", "| 年底 | 現金 | 口徑 | 出處等級 | 出處 |", "|---|---|---|---|---|"]
    for c in Bk["cash"]:
        L.append(f"| {c['year']} | {_bn(c['usd_bn'])} | {_cell(c['basis_note'] + _xmd(c))} | {c['source_quality']} | <{c['url']}> |")
    if Bk["pending"]:
        L += ["", "待查：", ""] + [f"- {p['text']}" for p in Bk["pending"]]
    # 大跌
    L += ["", f"## {C['title']}", "", C["lead"], "", f"> 限制：{C['caveat']}", ""]
    for c in C["crashes"]:
        L += [f"### {c['period']} {c['label']}", "", "**當時市場**：", ""] + [f"- {m['text']}{_src_md(m)}" for m in c["market"]] + ["", "**各機構（有出處的才列）**：", ""]
        have = []
        for k in SCALE_KEYS:
            es = [e for e in c["entries"] if e["inst"] == k]
            if es:
                have.append(k)
                L += [f"- **{lab[k]}**：" + "；".join(f"{e['text']}（{e['as_of']}，{e['source_quality']}，<{e['url']}>{_xmd(e)}）" for e in es)]
        miss = [lab[k] for k in SCALE_KEYS if k not in have]
        L += ["", f"沒有公開紀錄（{len(miss)} 家）：{'、'.join(miss) or '無'}", ""]
    L += ["### 研究假說（不是事實，要另外檢驗）", ""] + [f"- {h}" for h in C["hypotheses"]]
    if C["pending"]:
        L += ["", "待查：", ""] + [f"- {(lab.get(p.get('inst'), '') + '：') if p.get('inst') else ''}{p['text']}" for p in C["pending"]]
    L += ["", "（來源檔：" + "、".join([S["file"], B["file"], Bk["file"], C["file"]]) + "；格式說明在各檔檔頭）"]
    return "\n".join(L).rstrip() + "\n"


# ───────────────────────── 自我測試（封閉） ─────────────────────────

def _selftest():
    import shutil
    import tempfile
    fails = []

    def ok(c, msg):
        print(("  PASS " if c else "  FAIL ") + msg)
        if not c:
            fails.append(msg)

    def raises(fn, frag, msg):
        try:
            fn()
        except KnowledgeError as e:
            ok(frag in str(e), f"{msg}（報錯：{e}）")
            return
        except Exception as e:  # noqa: BLE001
            ok(False, f"{msg}（丟的是 {type(e).__name__}：{e}，不是 KnowledgeError）")
            return
        ok(False, f"{msg}（沒有報錯，被靜默略過了）")

    # 合成日線：週一到週五，S&P 每天 +1，VIX 固定 20，殖利率 4.00 → 每天 +0.01
    import datetime as dt
    days, d0 = [], dt.date(2006, 1, 2)
    while d0 <= dt.date(2009, 12, 31):
        if d0.weekday() < 5:
            days.append(d0.isoformat())
        d0 += dt.timedelta(days=1)
    n = len(days)
    daily = {"^GSPC": dict(name="S&P 500", dates=days, closes=[100.0 + k for k in range(n)], proxy=None),
             "^VIX": dict(name="VIX", dates=days, closes=[20.0] * n, proxy=None),
             "^TNX": dict(name="10Y", dates=days, closes=[4.0 + 0.01 * k for k in range(n)], proxy=None),
             "HYG": dict(name="HYG", dates=days, closes=[50.0] * n, proxy=dict(id="X", name="代理基金", until="2007-04-10"))}
    with tempfile.TemporaryDirectory() as td:
        kd = pathlib.Path(td) / "knowledge"
        (kd / "mechanisms").mkdir(parents=True)
        for src, dst in ((MECH_DIR / "lehman08.toml", kd / "mechanisms" / "lehman08.toml"), (INST_FILE, kd / "institutions.toml"), (CHECK_FILE, kd / "excess_checklist.toml")):
            shutil.copyfile(src, dst)
        P = payload(daily, kd)
        m = P["mech"].get("lehman")
        ok(m is not None and STEP_MIN <= len(m["steps"]) <= STEP_MAX, f"現行機制檔讀得到、因果鏈 {len(m['steps']) if m else 0} 格（{STEP_MIN}～{STEP_MAX}）")
        ok(all(f["url"].startswith("https://") and f["source_quality"] in QUALITY for s in m["steps"] for f in s["facts"]), "每個數字都有 https 出處與等級")
        I = P["institutions"]
        ok(len(I["institutions"]) == 10, f"機構 10 家（{len(I['institutions'])}）")
        try:
            from . import inst13f as I13
            want = [x["key"] for x in I13.INSTITUTIONS if not x.get("extra")]     # 2026-11-26：波克夏是會議指定的對照，策略檔案還沒寫（要附出處）
        except Exception as e:  # noqa: BLE001
            want = None
            print(f"  （inst13f 載入失敗，略過 key 比對：{e}）")
        if want is not None:
            ok([x["key"] for x in I["institutions"]] == want, "機構 key 與順序和 13F 段落（gfd/inst13f.py）相同，網頁連得過去")
        ok(len(P["checklist"]["items"]) == 6 and all(it["examples"] for it in P["checklist"]["items"]), "拆解清單 6 項、每項都有歷史例子")
        # 市場訊號：基準＝時點日之前最後一個收盤；週日的時點 → 前一個週五；隔日＝下一個交易日
        sig = market_signals(daily, [dict(date="2007-02-07", label="a"), dict(date="2008-03-16", label="b")])
        g = {c["sym"]: c for c in sig[1]["cells"]}
        i = days.index("2008-03-14")
        ok(g["^GSPC"]["base_date"] == "2008-03-14" and g["^GSPC"]["level"] == 100.0 + i and g["^GSPC"]["next_date"] == "2008-03-17",
           "週日的時點用前一個週五收盤當基準、隔日是週一")
        ok(abs(g["^GSPC"]["next"] - 100 / (100.0 + i)) < 0.01, "價格類隔日變動是簡單報酬 %")
        j = days.index("2007-02-06")
        ok(abs(g["^TNX"]["since_prev"] - (i - j)) < 1e-6 and g["^VIX"]["since_prev"] == 0.0, "殖利率比上一時點用 bp、VIX 用點")
        h0 = {c["sym"]: c for c in sig[0]["cells"]}
        ok(h0["HYG"]["proxy"] is not None and g["HYG"]["proxy"] is None, "代理期間（HYG 2007-04-10 以前）標出代理")
        ok(g.get("XLF", {}).get("level") is None, "沒有的序列留空，不報錯")
        # 偷看檢查：時點之後的資料換成垃圾，基準水準與「比上一時點」不變
        bad = {k: dict(v, closes=[x if dd < "2008-03-16" else -999.0 for dd, x in zip(v["dates"], v["closes"])]) for k, v in daily.items()}
        g2 = {c["sym"]: c for c in market_signals(bad, [dict(date="2007-02-07", label="a"), dict(date="2008-03-16", label="b")])[1]["cells"]}
        ok(all(g2[s]["level"] == g[s]["level"] and g2[s]["since_prev"] == g[s]["since_prev"] for s in g if g[s].get("level") is not None),
           "時點之後的資料換成垃圾：基準水準與比上一時點都不變（只有「隔日」用到之後）")
        md = markdown_mechanism(m, P["checklist"])
        ok(md.startswith("# ") and "## 常見誤解" in md and "研究假說" in md and "## 超額報酬拆解清單" in md and "UNVERIFIED" not in md.split("## 待查")[0][:200],
           "--mechanism --md 有因果鏈、常見誤解、研究假說、拆解清單")
        mi = markdown_institutions(I)
        ok(mi.count("\n## ") == 11 and "13F 看得到" in mi and "UNVERIFIED" in mi, "--institutions --md 有一眼看完＋10 家、13F 對照、UNVERIFIED 標示")
        out = pathlib.Path(td) / "out"
        rd = pathlib.Path(td) / "raw"
        rd.mkdir()
        (rd / "daily_cascade.json").write_text(json.dumps(dict(series=daily)), encoding="utf-8")
        build(log=lambda *_: None, raw_dir=rd, out_dir=out, know_dir=kd)
        t1 = (out / OUT_NAME).read_bytes()
        build(log=lambda *_: None, raw_dir=rd, out_dir=out, know_dir=kd)
        ok((out / OUT_NAME).read_bytes() == t1 and b"generated_at" not in t1, "重跑兩次 knowledge.json 位元組相同（沒有時間戳）")

        # 改壞格式：每一種都要報錯（KnowledgeError），不能靜默略過
        mp, ip, cp = kd / "mechanisms" / "lehman08.toml", kd / "institutions.toml", kd / "excess_checklist.toml"
        good_m, good_i, good_c = mp.read_text(encoding="utf-8"), ip.read_text(encoding="utf-8"), cp.read_text(encoding="utf-8")

        def broken(p, good, old, new, frag, msg, count=1):
            assert old in good, f"自我測試的替換字串不在檔案裡：{old!r}"
            p.write_text(good.replace(old, new, count), encoding="utf-8")
            raises(lambda: payload(daily, kd), frag, msg)
            p.write_text(good, encoding="utf-8")

        broken(mp, good_m, 'event = "lehman"', 'event = "lehman', "TOML 格式錯", "機制檔 TOML 語法錯 → 報錯")
        broken(mp, good_m, 'source_quality = "high"', 'source_quality = "great"', "source_quality 只能是", "出處等級寫錯 → 報錯")
        broken(mp, good_m, 'url = "https://www.govinfo.gov', 'url = "http://www.govinfo.gov', "https://", "網址不是 https → 報錯")
        broken(mp, good_m, 'quote = "From June 2003', 'note = "From June 2003', "quote", "數字缺原文摘錄 → 報錯")
        broken(mp, good_m, 'date = "2007-06-07"', 'date = "2007/06/07"', "YYYY-MM-DD", "時點日期格式錯 → 報錯")
        broken(mp, good_m, 'source_quality = "high"', 'source_quality = "unverified"', "不能是 unverified", "機制鏈的數字不能寫 unverified（要放待查）→ 報錯")
        broken(mp, good_m, "\n[misconception]\n", "\n[misconceptionx]\n", "misconception", "缺常見誤解 → 報錯")
        broken(ip, good_i, 'level = "traded"', 'level = "big"', "level 只能是", "四大市場等級寫錯 → 報錯")
        broken(ip, good_i, "[inst.markets.commodities]", "[inst.markets.metal]", "四格", "四大市場少一格 → 報錯")
        broken(ip, good_i, 'year = "2008"', 'year = "2001"', "2006～2026", "大事年份超出 2006～2026 → 報錯")
        broken(ip, good_i, 'key = "aqr"', 'key = "man"', "重複", "機構 key 重複 → 報錯")
        broken(ip, good_i, 'inst = "aqr"', 'inst = "aqrx"', "不是上面任何一家", "待查清單指到不存在的機構 → 報錯")
        broken(ip, good_i, 'level = "unverified"\nnote = "官網策略清單沒有寫外匯"\nurl = ""',
               'level = "unverified"\nnote = "官網策略清單沒有寫外匯"\nurl = "https://x.example/"', "要留空", "unverified 卻填了網址 → 報錯")
        broken(cp, good_c, 'q = "有沒有槓桿？"', 'qq = "有沒有槓桿？"', "q", "拆解清單缺問題 → 報錯")
        (kd / "mechanisms" / "dup.toml").write_text(good_m, encoding="utf-8")
        raises(lambda: payload(daily, kd), "已經有另一份", "同一事件兩份機制檔 → 報錯")
        (kd / "mechanisms" / "dup.toml").unlink()
        # analysis 掛法：build 丟例外（呼叫端記 SOFT_FAILS），而且不覆蓋上一次的 knowledge.json
        mp.write_text(good_m.replace('event = "lehman"', 'event = "lehman', 1), encoding="utf-8")
        try:
            build(log=lambda *_: None, raw_dir=rd, out_dir=out, know_dir=kd)
            ok(False, "格式錯時 build 沒有丟例外")
        except KnowledgeError:
            ok((out / OUT_NAME).read_bytes() == t1, "格式錯時 build 丟例外、上一次的 knowledge.json 原封不動")
        mp.write_text(good_m, encoding="utf-8")
        ok("scale" not in payload(daily, kd), "沒有規模檔時 payload 沒有 scale 鍵（既有產出不變）")

        # ── 規模／橋水輪廓／波克夏逐年／大跌紀錄（2026-11-26） ──
        sfiles = ("inst_scale.toml", "bridgewater_profile.toml", "berkshire_profile.toml", "crash_playbook.toml")
        for f in sfiles:
            shutil.copyfile(KNOW / f, kd / f)
        P = payload(daily, kd)
        S = P.get("scale")
        ok(S is not None and [x["key"] for x in S["institutions"]] == list(SCALE_KEYS), "規模檔 11 家、key 與順序固定（前 10 家同 13F 段落＋berkshire）")
        if want is not None:
            ok(list(SCALE_KEYS[:10]) == want, "規模檔前 10 家 key 和 gfd/inst13f.py INSTITUTIONS 相同")
        R = S["ranking"]
        rk = [r for r in R if r["rank"]]
        ok([r["rank"] for r in rk] == list(range(1, len(rk) + 1)) and all(rk[k]["usd_bn"] >= rk[k + 1]["usd_bn"] for k in range(len(rk) - 1)),
           "排名依最新規模由大到小、名次連號")
        ok(all(r["basis"] != "raum" for r in R), "排名不用監理口徑（raum 另列）")
        bk = next(r for r in R if r["key"] == "berkshire")
        ok(bk["rank"] is None and bk["basis"] == "book", "波克夏（公司股東權益）不排名")
        ok(all(a["url"].startswith("https://") and a["source_quality"] in QUALITY and a["quote"] for x in S["institutions"] for a in x["aum"]),
           "每個規模數字都有 https 出處、等級、原文")
        ok(all(set(x["visibility"]) == set(CHANNELS) for x in S["institutions"]), "每家五個公開管道都有")
        ok("整理者判斷" in S["bridgewater"]["conclusion"] and {a["topic"] for a in S["bridgewater"]["all_weather"]} == set(BW_TOPICS),
           "橋水結論標整理者判斷、All Weather 三種出處都有")
        ok(all("2000" <= y["year"] <= "2026" for y in S["berkshire"]["years"]) and S["berkshire"]["cash"], "波克夏逐年在 2000～2026、有年底現金")
        ok([c["id"] for c in S["crash"]["crashes"]] == list(CRASH_IDS) and 3 <= len(S["crash"]["hypotheses"]) <= 5, "大跌紀錄四段照順序、假說 3～5 條")
        # 合成排名：口徑與時點規則
        fake = [dict(key="a", label="A", aum=[dict(usd_bn=50.0, basis="net", as_of="2020", source_quality="high"), dict(usd_bn=900.0, basis="raum", as_of="2026", source_quality="low")]),
                dict(key="b", label="B", aum=[dict(usd_bn=60.0, basis="unknown", as_of="2026-01", source_quality="medium")]),
                dict(key="c", label="C", aum=[dict(usd_bn=999.0, basis="book", as_of="2025", source_quality="high")])]
        fr = {r["key"]: r for r in _rank(fake, "2026-11-26")}
        ok(fr["b"]["rank"] == 1 and fr["a"]["rank"] == 2 and fr["a"]["raum_bn"] == 900.0 and fr["a"]["stale"] and not fr["b"]["stale"] and fr["c"]["rank"] is None,
           "合成排名：raum 不參與排名但另列、舊數字標舊、book 不排名")
        ms = markdown_scale(S)
        ok(ms.startswith("# ") and "## 規模排名" in ms and "## 會議說法查證" in ms and ms.count("\n## ") >= 15 and "研究假說" in ms and "整理者判斷" in ms,
           "--scale --md 有會議查證、排名表、11 家各一節、橋水、波克夏、大跌紀錄與假說")
        build(log=lambda *_: None, raw_dir=rd, out_dir=out, know_dir=kd)
        t2 = json.loads((out / OUT_NAME).read_text(encoding="utf-8"))
        ok({k: v for k, v in t2.items() if k != "scale"} == json.loads(t1) and "scale" in t2, "knowledge.json 只多了 scale 鍵，其他內容不變")
        sp = {f: kd / f for f in sfiles}
        sg = {f: p.read_text(encoding="utf-8") for f, p in sp.items()}
        bs = lambda f, old, new, frag, msg: broken(sp[f], sg[f], old, new, frag, msg)
        bs("inst_scale.toml", 'basis = "net"', 'basis = "nett"', "basis 只能是", "規模口徑寫錯 → 報錯")
        bs("inst_scale.toml", 'key = "aqr"', 'key = "aqrx"', "機構 key 要剛好是", "規模檔 key 不對 → 報錯")
        bs("inst_scale.toml", 'channel = "letters"', 'channel = "13f"', "重複", "公開管道重複 → 報錯")
        bs("inst_scale.toml", 'source_quality = "medium"', 'source_quality = "meh"', "source_quality 只能是", "規模檔出處等級寫錯 → 報錯")
        bs("inst_scale.toml", 'as_of = "2013-09"', 'as_of = "2013/09"', "as_of", "規模時點格式錯 → 報錯")
        bs("inst_scale.toml", 'checked = "2026-11-26"', 'checked = "today"', "checked", "查證日格式錯 → 報錯")
        bs("inst_scale.toml", 'basis = "book"', 'basis = "bookx"', "basis 只能是", "波克夏口徑寫錯 → 報錯")
        bs("bridgewater_profile.toml", 'topic = "robbins"', 'topic = "tony"', "topic 只能是", "All Weather 出處類別寫錯 → 報錯")
        bs("bridgewater_profile.toml", "整理者判斷", "結論", "整理者判斷", "橋水結論沒標整理者判斷 → 報錯")
        bs("bridgewater_profile.toml", 'fund = "公司"', 'fund = "company"', "fund 只能是", "橋水逐年類別寫錯 → 報錯")
        bs("berkshire_profile.toml", 'year = "2008"', 'year = "1999"', "2000～2026", "波克夏年份超出範圍 → 報錯")
        bs("berkshire_profile.toml", 'url = "https://www.berkshirehathaway.com', 'url = "http://www.berkshirehathaway.com', "https://", "波克夏網址不是 https → 報錯")
        bs("crash_playbook.toml", 'id = "covid"', 'id = "covid20"', "id 只能是", "大跌段代碼寫錯 → 報錯")
        bs("crash_playbook.toml", 'inst = "aqr"', 'inst = "aqrr"', "11 家", "大跌紀錄指到不存在的機構 → 報錯")
        bs("crash_playbook.toml", 'text = "假說', 'text = "猜想', "假說", "假說沒標「假說」→ 報錯")
        sp["inst_scale.toml"].write_text(sg["inst_scale.toml"].replace("\n[[inst.aum]]\n", "\n[[inst.aumx]]\n", len(S["institutions"][0]["aum"]) - 1), encoding="utf-8")
        raises(lambda: payload(daily, kd), "至少", "規模時點少於 2 個 → 報錯")
        sp["inst_scale.toml"].write_text(sg["inst_scale.toml"], encoding="utf-8")
        sp["crash_playbook.toml"].unlink()
        raises(lambda: payload(daily, kd), "四份一起", "四份規模檔缺一份 → 報錯")
        sp["crash_playbook.toml"].write_text(sg["crash_playbook.toml"], encoding="utf-8")

        # ── derived（推算算式）與 more（另一個出處）（2026-11-26 規格 L） ──
        ok([p["result"] for p in derived_parts("2008 - 1975 = 33；26 + 9 = 35")] == [33.0, 35.0], "derived：多個算式用「；」隔開、會真的算一遍")
        ok(derived_parts("100 / (100 - 55) * 100 - 100 = 122.2")[0]["operands"] == [100.0, 100.0, 55.0, 100.0, 100.0], "derived：括號、乘除、運算元清單")
        ok(derived_parts("1,600 + 20 = 1,620")[0]["value"] == 1620.0, "derived：千分位逗號")
        raises(lambda: derived_parts("2008 - 1975 = 34", "測試"), "不符", "derived 算出來和結果不符 → 報錯")
        raises(lambda: derived_parts("2008 - 1975", "測試"), "算式 = 結果", "derived 沒有等號 → 報錯")
        raises(lambda: derived_parts("2008 ** 2 = 1", "測試"), "算不出來", "derived 用了不允許的運算 → 報錯")
        raises(lambda: derived_parts("2008 - 1975 = 33；", "測試") and derived_parts("；", "測試"), "空的", "derived 只有分隔號 → 報錯")
        P2 = payload(daily, kd)
        bw = P2["scale"]["institutions"][0]["founded"]
        ok(bw.get("derived") == "2008 - 1975 = 33" and bw.get("more") and bw["more"][0]["url"].startswith("https://") and bw["more"][0]["quote"],
           "現行規模檔的 derived／more 讀進 knowledge.json（橋水成立年：33＝2008−1975，2008 另附出處）")
        ok(any("derived" in e for x in P2["institutions"]["institutions"] for e in x["events"]) and any("more" in x["leverage"] for x in P2["institutions"]["institutions"])
           and any("derived" in f for s in P2["mech"]["lehman"]["steps"] for f in s["facts"]),
           "機構檔案與機制鏈也有 derived／more")
        anchor = '\nderived = "2008 - 1975 = 33"'           # 行首那一條（檔頭註解裡也有同一個例子）
        bs("inst_scale.toml", anchor, '\nderived = "2008 - 1975 = 34"', "不符", "知識檔 derived 算錯 → 報錯")
        bs("inst_scale.toml", anchor, "\nderived = 33", "derived 要是文字", "知識檔 derived 不是文字 → 報錯")
        mline = next(l for l in sg["inst_scale.toml"].splitlines() if l.startswith("more = [") and "jbulow" in l)
        bs("inst_scale.toml", mline, 'more = [{ url = "http://x.example/", source_quality = "high", quote = "q" }]', "https://", "more 的網址不是 https → 報錯")
        bs("inst_scale.toml", mline, 'more = [{ url = "https://x.example/", source_quality = "great", quote = "q" }]', "source_quality 只能是", "more 的等級寫錯 → 報錯")
        bs("inst_scale.toml", mline, 'more = [{ url = "https://x.example/", source_quality = "high" }]', "quote", "more 缺原文 → 報錯")
        bs("inst_scale.toml", mline, 'more = [{ url = "https://x.example/", source_quality = "high", quote = "q", page = 3 }]', "不認得的欄位", "more 有不認得的欄位 → 報錯")
        bs("inst_scale.toml", mline, "more = []", "至少一筆", "more 是空清單 → 報錯")
        # 離線自查：數字要在 quote ∪ more.quote ∪ derived 的結果裡；derived 的運算元也要在原文裡
        base = dict(file="t", path="p", text="1975 年成立，比 2008 年早 33 年", value="", quote="founded in 1975", url="https://a.example/", as_of="1975",
                    usd_bn=None, return_pct=None, derived="", more=[])
        ok(set(check_entry(base)) == {"2008", "33"}, "自查：推算與另一出處的數字沒寫 → 列為找不到")
        full = dict(base, derived="2008 - 1975 = 33", more=[dict(url="https://b.example/", source_quality="high", quote="bankruptcy filing on September 15, 2008.")])
        ok(check_entry(full) == [], "自查：加 derived＋more 之後全部找得到")
        ok(any("運算元" in m for m in check_entry(dict(full, derived="2009 - 1975 = 34", text="1975 年成立，早 34 年"))), "自查：derived 的運算元不在原文 → 找不到")
        ok(check_entry(dict(base, text="規模 1,600 億美元", quote="has $160 billion under management")) == [], "自查：億與 billion 換算（照稽核的規則）")
        ok(check_entry(dict(base, text="規模 1,620 億美元", quote="has $160 billion under management")) == ["1,620 億"], "自查：差一位數就找不到")
    print("CSKNOW SELFTEST " + ("PASSED" if not fails else f"FAILED（{len(fails)}）"))
    return 0 if not fails else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="事件研究的機制鏈、機構策略檔案、超額報酬拆解清單")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--check", action="store_true", help="只驗證三份知識檔的格式")
    ap.add_argument("--build", action="store_true", help="寫 data/casestudy/knowledge.json")
    ap.add_argument("--check-quotes", action="store_true", help="離線自查：敘述裡的每個數字都要在 quote／more／derived 裡找得到（找不到的列出來，exit 1）")
    a = ap.parse_args(argv)
    if a.selftest:
        return _selftest()
    if a.check:
        P = payload(None)
        print(f"OK：機制鏈 {len(P['mech'])} 份、機構 {len(P['institutions']['institutions'])} 家、拆解清單 {len(P['checklist']['items'])} 項")
        return 0
    if a.build:
        build()
        return 0
    if a.check_quotes:
        payload(None)                     # 先確定格式（含 derived 算式）都對
        return 1 if check_quotes() else 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KnowledgeError as e:
        print(f"知識檔格式錯：{e}", file=sys.stderr)
        sys.exit(1)
