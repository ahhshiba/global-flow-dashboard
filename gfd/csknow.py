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


def _fact(f, where):
    out = dict(text=_s(f, "text", where), value=_s(f, "value", where), as_of=_s(f, "as_of", where), source=_s(f, "source", where),
               quote=_s(f, "quote", where))
    out.update(_src(f, where))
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
                        **_src(lev, w + " leverage", allow_unverified=True))
        events = []
        for j, e in enumerate(_list(x, "event", w)):
            we = f"{w} 第 {j + 1} 件大事"
            yr = _s(e, "year", we)
            if not YEAR_RE.match(yr) or not "2006" <= yr[:4] <= "2026":
                raise KnowledgeError(f"{we}：year 要是 2006～2026 的 \"YYYY\" 或 \"YYYY-YYYY\"（現在是 {yr!r}）")
            events.append(dict(year=yr, text=_s(e, "text", we), quote=_s(e, "quote", we), **_src(e, we)))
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
    return dict(mech=mech, institutions=load_institutions(know_dir / "institutions.toml"), checklist=load_checklist(know_dir / "excess_checklist.toml"))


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
        f"待查 {len(I['pending'])} 條）、拆解清單 {len(P['checklist']['items'])} 項 → {out}")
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
            L.append(f"  原文：\"{f['quote']}\" <{f['url']}>")
        L.append("")
    M = m["misconception"]
    L += [f"## {M['title']}", "", M["plain"], ""]
    for f in M["facts"]:
        L.append(f"- {f['as_of']}：{f['text']}（{f['source']}；{f['source_quality']}）  ")
        L.append(f"  原文：\"{f['quote']}\" <{f['url']}>")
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
        L += ["", f"**槓桿與工具**：{lv['text']}" + (f"（{lv['source_quality']}；原文：\"{lv['quote']}\" <{lv['url']}>）" if lv["url"] else "（UNVERIFIED）"), "",
              "**公開大事**：", ""]
        for e in x["events"]:
            L.append(f"- {e['year']}：{e['text']}（{e['source_quality']}）  ")
            L.append(f"  原文：\"{e['quote']}\" <{e['url']}>")
        L += ["", f"**13F 看得到／看不到（依 SEC 13F 常見問答推論）**：{x['thirteenf']}"]
        pend = [p["text"] for p in I["pending"] if p.get("inst") == x["key"]]
        if pend:
            L += ["", "待查：" + "；".join(pend)]
    L += ["", f"（來源檔：{I['file']}；格式說明在檔頭）"]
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
            want = [x["key"] for x in I13.INSTITUTIONS]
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
    print("CSKNOW SELFTEST " + ("PASSED" if not fails else f"FAILED（{len(fails)}）"))
    return 0 if not fails else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="事件研究的機制鏈、機構策略檔案、超額報酬拆解清單")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--check", action="store_true", help="只驗證三份知識檔的格式")
    ap.add_argument("--build", action="store_true", help="寫 data/casestudy/knowledge.json")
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
    ap.print_help()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KnowledgeError as e:
        print(f"知識檔格式錯：{e}", file=sys.stderr)
        sys.exit(1)
