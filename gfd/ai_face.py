"""沙盤推演的第五面「AI 判讀面」（2026-10-17）：每個資料月份建批時呼叫一次這台機器已登入的 Claude Code（claude -p，headless），
讀最近新聞、從歷史事件庫檢索最像現在的事件（RAG）、看目前亮著的訊號與傳導鏈現況，對每個資產 × 3／6／12 個月給 P漲／P持平／P跌與一句原因。

設定（settings/scenario.toml 的 [ai_face] 與 settings/prompts/ai_face.md；說明見 README「怎麼調整沙盤推演」）：
  enabled          開關（預設關閉；關閉時這一面的欄位留空、狀態寫「關閉」，其他四面和沒有這一面時完全相同）
  model            傳給 claude --model 的值
  include_in_vote  是否和其他四面一起投票、納入綜合機率（不投票也照樣記錄、到期對答案、算 Brier）
  timeout_sec      一次呼叫最多等幾秒（逾時就砍掉整個行程群組，這一批記「不可用」）
  news_days／news_max_items／rag_events_k  新聞取幾天幾則、歷史事件取幾個
  prompt_file      prompt 模板（佔位符見 settings.PLACEHOLDERS）

輸入（全部來自現有資料，不另外連網）：
  新聞      data/daily/<日期>.json；只取「起算月月底」以前（報酬從起算月月底起算，之後的新聞等於偷看）、最近 news_days 天，
            重點新聞優先、再依重點分數與時間，最多 news_max_items 則；每則：日期、標題、重點分數。
  歷史事件  設定檔的事件庫（含人工新增）。相似度＝事件發生那個月亮著的觸發訊號集合和現在亮著的集合的 Jaccard
            （觸發訊號的月狀態矩陣＝scenario._masks）；同分再看事件類別是否是現在亮燈訊號對應的事件類型、事件名稱與說明和新聞關鍵字的重疊，
            再同分取較近的事件。每筆附：日期、名稱、類別、當時亮的訊號、之後 3／6／12 個月主要資產的報酬（chains.forward，和帳本對答案同一個定義）。
  目前狀態  亮著的訊號（S.active）、傳導鏈現況（✓◎○）、最像現在的歷史月份（S.similar：月份、重疊程度、共同亮著的訊號）、各資產目前的 10 年位階。
  不給 AI   其他四面的結果（總經面的模型超額、產業鏈面的條件機率、歷史類比面與位階面的中位報酬）：避免它跟著投，才量得出它有沒有獨立資訊。

呼叫（規格 SPEC_ai_face，2026-10-17 在這台機器實測）：
  先 `claude auth status`（exit 0、已登入、authMethod 是 claude.ai 或 oauth_token）；再
  `claude -p <一句指示> --safe-mode --tools "" --strict-mcp-config --mcp-config '{"mcpServers":{}}' --no-session-persistence
   --permission-mode dontAsk --model <model> --max-turns 2 --output-format json --json-schema <schema>`，prompt 從標準輸入送。
  執行檔用絕對路徑；環境變數去掉 ANTHROPIC_API_KEY／ANTHROPIC_AUTH_TOKEN 與巢狀 Claude Code 工作階段的標記（只用這台機器的登入）；
  工作目錄是專用的空目錄 data/ai_face/run/。不用 --bare（會忽略 subscription 登入）。
  判定可用：exit 0、stdout 是 JSON、is_error 為 false、subtype＝success、有 structured_output；否則這一批記「不可用：原因」。
  每批只呼叫一次、失敗不重試；任何錯誤都不往外丟（排程絕不因 AI 失敗而失敗）。
  呼叫紀錄 data/ai_face/<批次>.json：每次呼叫一筆（prompt 原文、指令、回傳信封、耗時、usage、total_cost_usd、正規化結果），只增不改。
  同一批已經有成功的紀錄（例如上次呼叫成功但帳本沒寫成）→ 沿用那一筆、不再呼叫。

回答的正規化：三個機率和不是 100 → 等比例調整（2 位小數，P持平＝100−P漲−P跌）；缺的 (資產, 期間) → 那一格無訊號；
不認得的資產或期間、重複的格 → 略過並記警告。判斷用帳本同一個 40% 規則（P漲或 P跌 ≥ 門檻判該方向，否則持平）。
事件（選填）：AI 對「可能會發生什麼」的候選事件各給一個機率，記在事件列，不參與事件的分組與對答案。

自我測試：python3 -m gfd.ai_face --selftest（不呼叫真的 claude，用假執行檔）；帳本端的整合測試在 python3 -m gfd.scenario_ledger --selftest 的 (o)。
"""
import copy
import datetime as dt
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import tempfile
import time

import numpy as np

from . import chains as CH
from . import config as C
from . import settings as ST

ROOT = pathlib.Path(__file__).resolve().parent.parent
REC_DIR = ROOT / "data" / "ai_face"                 # 呼叫紀錄（每批一個檔，只增不改）
RUN_DIR = REC_DIR / "run"                           # claude 的工作目錄（專用空目錄）
DAILY_DIR = ROOT / "data" / "daily"                 # 每日新聞（gfd/daily.py）
CLAUDE_BIN = "/home/simon/.local/bin/claude"        # 這台機器的 Claude Code（絕對路徑：cron 的 PATH 不一定有 ~/.local/bin）
BIN_ENV = "GFD_AI_FACE_BIN"                         # 只給測試用：指定假的執行檔（故障注入）
SEAL_ENV = "GFD_SELFTEST_SEALED"                    # 自我測試封閉中（seal() 設定；子行程也繼承）：_run 拒絕執行真的 claude
TPE = dt.timezone(dt.timedelta(hours=8))
HORIZONS = (3, 6, 12)
EV_HORIZONS = (6, 12)
AUTH_METHODS = ("claude.ai", "oauth_token")
AUTH_TIMEOUT = 30
INSTRUCTION = "標準輸入是資金流向觀測台的沙盤推演資料與要做的事。請只根據其中的資料判斷，依「要做的事」完成，只輸出符合指定 JSON Schema 的結果。"
# 只帶這台機器的登入：去掉 API 金鑰與巢狀 Claude Code 工作階段的標記（cron 裡本來就沒有；在 Claude Code 裡手動跑時也和排程一樣）
ENV_DROP = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDECODE", "CLAUDE_PID", "CLAUDE_AGENT_SDK_VERSION", "CLAUDE_EFFORT", "AI_AGENT")
ENV_KEEP = ("CLAUDE_CODE_OAUTH_TOKEN",)              # oauth_token 登入方式靠它，不能去掉
OFF, OK_S, NA_PREFIX = "關閉", "成功", "不可用："
FACE_NAME = "AI 判讀面"
MAIN_SIDS = ("eq_spx", "eq_twii", "c_gold", "b_ust_long", "fx_dxy", "c_wti")    # RAG 事件附「之後報酬」的主要資產
REASON_MAX = 200

# 輸出格式（--json-schema；claude 照它驗證後放在 structured_output）
SCHEMA = {
    "type": "object",
    "properties": {
        "assets": {"type": "array", "items": {"type": "object", "properties": {
            "sid": {"type": "string"}, "h": {"type": "integer", "enum": [3, 6, 12]},
            "p_up": {"type": "number", "minimum": 0, "maximum": 100}, "p_flat": {"type": "number", "minimum": 0, "maximum": 100},
            "p_down": {"type": "number", "minimum": 0, "maximum": 100},
            "reason": {"type": "string", "maxLength": REASON_MAX}}, "required": ["sid", "h", "p_up", "p_flat", "p_down", "reason"]}},
        "events": {"type": "array", "items": {"type": "object", "properties": {
            "trigger": {"type": "string"}, "H": {"type": "integer", "enum": [6, 12]}, "p": {"type": "number", "minimum": 0, "maximum": 100},
            "reason": {"type": "string", "maxLength": REASON_MAX}}, "required": ["trigger", "H", "p", "reason"]}},
        "note": {"type": "string", "maxLength": 300}},
    "required": ["assets"]}


# ───────────────────────── 小工具 ─────────────────────────

def _now():
    return dt.datetime.now(TPE)


def _r2(x):
    if x is None:
        return None
    x = float(x)
    if not np.isfinite(x):
        return None
    r = round(x, 2)
    return r + 0.0 if r == 0 else r


def _sg(v, nd=1):
    return "—" if v is None else f"{v:+.{nd}f}"


def _month_end(m):
    y, mo = int(m[:4]), int(m[5:7])
    return (dt.date(y + (mo == 12), mo % 12 + 1, 1) - dt.timedelta(days=1))


def _bin():
    return os.environ.get(BIN_ENV) or CLAUDE_BIN


REAL_CLAUDE = CLAUDE_BIN                            # 模組載入時的真實路徑（seal() 會改 CLAUDE_BIN，這個不改）


def _is_real_claude(path):
    """path 是不是這台機器真的 claude（同一個檔案、或 PATH 上叫 claude 的那個）。"""
    import shutil as _sh
    cands = {os.path.realpath(REAL_CLAUDE)}
    w = _sh.which("claude")
    if w:
        cands.add(os.path.realpath(w))
    try:
        s = str(path)
        if "/" not in s:                                # 只寫名稱：照 PATH 找
            w2 = _sh.which(s)
            return w2 is not None and os.path.realpath(w2) in cands
        return os.path.realpath(s) in cands
    except (OSError, ValueError):
        return True


def seal(tmp, log=print):
    """自我測試的封閉環境（2026-11-09）：一開始就呼叫。
    - 設定固定成程式預設（不讀 settings/ 現行的開關，例如 [ai_face].enabled＝true）；設定狀態目錄導到暫存（不寫 data/settings/）。
    - claude 執行檔導到暫存裡不存在的路徑（環境變數與模組常數都改）；AI 判讀面與時事分析的紀錄、工作、新聞目錄全部導到暫存。
    - 設 GFD_SELFTEST_SEALED：子行程（例如 forecast 的自我測試再跑 scenario_ledger 的）也封閉；_run 遇到真的 claude 一律中止。
    - 最後檢查實際會叫到的執行檔不是真的 claude，是就中止（SystemExit）。回傳暫存目錄。"""
    tmp = pathlib.Path(tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    global CLAUDE_BIN, REC_DIR, RUN_DIR, DAILY_DIR
    nobin = tmp / "sealed_no_claude" / "claude-sealed"
    os.environ[BIN_ENV] = str(nobin)
    os.environ[SEAL_ENV] = "1"
    CLAUDE_BIN = str(nobin)
    REC_DIR, RUN_DIR, DAILY_DIR = tmp / "ai_face", tmp / "ai_face" / "run", tmp / "daily"
    ST._ACTIVE = ST.Settings(ST.default_norm(), "default")
    ST.STATE_DIR = tmp / "settings_state"
    ST._HIST_CACHE.clear()
    try:
        from . import news_events as NE
        NE.seal_dirs(tmp / "news_events")
    except ImportError as e:                            # 封閉不完整就不跑（時事分析的目錄還指在正式 data/）
        raise SystemExit(f"自我測試封閉失敗：載入 gfd.news_events 失敗（{e}），中止")
    if _is_real_claude(_bin()) or _is_real_claude(CLAUDE_BIN):
        raise SystemExit("自我測試封閉失敗：claude 執行檔仍指向真的 claude，中止")
    if ST.cur().ai_face.get("enabled") or ST.cur().norm.get("news_events", {}).get("enabled"):
        raise SystemExit("自我測試封閉失敗：設定不是程式預設（AI 開關是開的），中止")
    return tmp


def _env():
    return {k: v for k, v in os.environ.items()
            if k not in ENV_DROP and (k in ENV_KEEP or not k.startswith("CLAUDE_CODE_")) and k != BIN_ENV}


def _clean(text):
    """狀態文字會進 CSV 與公開版網頁：去掉本機路徑（專案根目錄、家目錄）。"""
    return (text or "").replace(str(ROOT) + "/", "").replace(str(ROOT), ".").replace(os.path.expanduser("~"), "~")


def _short(text, n=300):
    text = (text or "").strip()
    return text if len(text) <= n else text[:n] + "…"


def judge(p, th):
    """40% 規則（和帳本 pjudge 相同）：P漲 ≥ 門檻且 ≥ P跌 → 漲；P跌 ≥ 門檻 → 跌；否則持平。沒有機率 → 無訊號。"""
    if p is None:
        return "無訊號"
    pu, _pf, pd = p
    if pu >= th and pu >= pd:
        return "漲"
    if pd >= th:
        return "跌"
    return "持平"


# ───────────────────────── 輸入（RAG 與上下文） ─────────────────────────

def news_items(start_month, created, days, max_items, daily_dir=None):
    """新聞：截止日＝min(建批日, 起算月月底)，往前 days 天（含截止日）；重點優先、再依重點分數與時間，最多 max_items 則。
    回 (選中的新聞清單, 截止日, 讀到的檔數)。每則 dict(date, title, score, highlight, keywords, id)。"""
    d = pathlib.Path(daily_dir) if daily_dir else DAILY_DIR
    cut = min(created, _month_end(start_month))
    first = cut - dt.timedelta(days=days - 1)
    pool, seen, nfile = [], set(), 0
    for i in range(days):
        day = first + dt.timedelta(days=i)
        p = d / f"{day.isoformat()}.json"
        if not p.exists():
            continue
        try:
            js = json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, OSError, UnicodeDecodeError):
            continue
        nfile += 1
        for n in js.get("news") or []:
            title = (n.get("title") or "").strip()
            key = n.get("id") or title
            if not title or key in seen or title in seen:
                continue
            seen.update((key, title))
            pool.append(dict(date=day.isoformat(), title=title, score=int(n.get("score") or 0), highlight=bool(n.get("highlight")),
                             keywords=[k for k in (n.get("keywords") or []) if isinstance(k, str)], id=n.get("id"), ts=int(n.get("ts") or 0)))
    pool.sort(key=lambda n: (n["highlight"], n["score"], n["ts"]), reverse=True)
    picked = pool[:max_items]
    picked.sort(key=lambda n: (n["date"], n["highlight"], n["score"], n["ts"]), reverse=True)
    return picked, cut, nfile


def _active_ids(S):
    return [a["id"] for a in S.get("active") or [] if a.get("id")]


def rag_events(g, series, S, st, news, k):
    """從事件庫挑最像現在的 k 個事件。回 (清單, 全部候選數)。每筆 dict(id, date, name, cat, cat_name, jaccard, cat_hit, kw_hit, lit, after)。"""
    if k <= 0:
        return [], 0
    from . import playbook as PB
    from . import scenario as SC
    trig = PB._triggers(series)
    ids = [t["id"] for t in trig]
    if not trig:
        return [], 0
    X = SC._masks(g, series, trig, g.end)                 # (月, 觸發訊號) 的亮燈矩陣：scenario.py 同一套判斷
    now = set(_active_ids(S)) & set(ids)
    cats_now = {c for a in now for c in st.event_types.get(a, [])}
    kws = sorted({w for n in news for w in n["keywords"] if len(w) >= 2})
    cat_name = dict(st.cats)
    out = []
    for ev in st.events:
        m = (ev.get("date") or "")[:7]
        if m not in g.pos or g.pos[m] > g.end:
            continue
        t = g.pos[m]
        lit = {ids[j] for j in range(len(ids)) if X[t, j]}
        union = lit | now
        jac = len(lit & now) / len(union) if union else 0.0
        text = f"{ev.get('name', '')} {ev.get('note', '')}"
        after = {}
        for sid in MAIN_SIDS:
            if sid not in g.arr or sid not in series:
                continue
            vals = []
            for h in HORIZONS:
                f = CH.forward(g, sid, h, series[sid]["kind"])
                vals.append(_r2(f[t]) if t < len(f) and np.isfinite(f[t]) else None)
            after[sid] = vals
        out.append(dict(id=ev["id"], date=ev["date"], name=ev["name"], cat=ev["cat"], cat_name=cat_name.get(ev["cat"], ev["cat"]),
                        jaccard=round(jac, 4), cat_hit=int(ev["cat"] in cats_now), kw_hit=sum(1 for w in kws if w in text),
                        lit=[x for x in ids if x in lit], after=after))
    n = len(out)
    out.sort(key=lambda e: (-e["jaccard"], -e["cat_hit"], -e["kw_hit"], _neg_date(e["date"]), e["id"]))
    return out[:k], n


def _neg_date(d):
    """同分時較近的事件在前：日期轉成可以遞增排序的負值。"""
    y, m, dd = (int(x) for x in d.split("-"))
    return -(y * 10000 + m * 100 + dd)


def levels(g, series, sids):
    """各資產目前（最後一個完整月）在過去 10 年的位階（%；0＝10 年最低、100＝10 年最高；和 targets._lowbase_hist 同一個算法）。"""
    out = {}
    W = C.LOWBASE_WINDOW
    for sid in sids:
        a = g.arr.get(sid)
        if a is None or g.end >= len(a) or not np.isfinite(a[g.end]):
            out[sid] = None
            continue
        w = a[max(0, g.end - W + 1):g.end + 1]
        w = w[np.isfinite(w)]
        out[sid] = round(float(100 * (w < a[g.end]).mean() + 50 * (w == a[g.end]).mean())) if len(w) >= 36 else None
    return out


# ───────────────────────── prompt ─────────────────────────

def _plain(st, tid, label):
    return (st.plain.get(tid) or [label])[0] if tid else label


def context(g, series, S, head, cells, cands, chains, st, today=None, daily_dir=None):
    """組 prompt 的十個佔位符。cells＝[dict(sid, name, h, band, sigma, base)]（帳本算好的持平帶）；cands＝事件候選
    [dict(trigger, plain, label, cond, H, base)]；chains＝帳本的 chains_overview。回 (佔位符 → 文字, 給呼叫紀錄的摘要)。"""
    cfg = st.ai_face
    created = today or dt.date.fromisoformat(head["created"])
    news, cut, nfile = news_items(head["start"], created, int(cfg["news_days"]), int(cfg["news_max_items"]), daily_dir)
    rag, n_rag = rag_events(g, series, S, st, news, int(cfg["rag_events_k"]))
    names = {}
    for c in cells:
        names.setdefault(c["sid"], c["name"])
    sids = list(names)
    lv = levels(g, series, sids)
    tm = {t["id"]: t for t in st.triggers}
    sname = lambda sid: (series.get(sid) or {}).get("name", sid)   # noqa: E731

    hz = (f"3、6、12 個月。報酬＝對數報酬×100（%），從起算月份 {head['start']} 的月底起算"
          "（世界銀行、央行月均價這類月均價序列從下個月的均價起算）；到期後用同一個定義對答案。")
    by = {}
    for c in cells:
        by.setdefault(c["sid"], {})[c["h"]] = c
    a_lines = []
    for sid in sids:
        parts = []
        for h in HORIZONS:
            c = by[sid].get(h)
            if c and c.get("band") is not None:
                parts.append(f"{h} 個月 持平帶 ±{c['band']:.2f}%（σ {c['sigma']:.2f}%，歷史平均 {_sg(c.get('base'), 2)}%）")
            elif c:
                parts.append(f"{h} 個月 持平帶 —（歷史樣本不足）")
        a_lines.append(f"- {sid}｜{names[sid]}｜" + "；".join(parts))
    s_lines = []
    for a in S.get("active") or []:
        cur = a.get("current")
        s_lines.append(f"- {_plain(st, a.get('id'), a.get('label'))}（{a.get('label')}）：目前 {cur if cur is not None else '—'}"
                       + (f"（{a['current_at']}）" if a.get("current_at") else "")
                       + (f"，這一段連續亮了 {a['run']} 個月" if a.get("run") else "")
                       + (f"，歷史上 {a['episodes']} 段" if a.get("episodes") else "")
                       + (f"。為什麼看它：{a['why']}" if a.get("why") else ""))
    c_lines = []
    for c in chains or []:
        why = st.chain_why.get(c.get("id"), "")
        c_lines.append(f"- {c.get('name')}｜{c.get('flow')}" + (f"（{why}）" if why else ""))
    sim_lines = [f"- {s['m']}：重疊程度 {s['jaccard']:.2f}；共同亮著的訊號：{'、'.join(s.get('shared') or []) or '—'}" for s in S.get("similar") or []]
    lv_lines = [f"- {names[sid]}：{lv[sid]}%" if lv.get(sid) is not None else f"- {names[sid]}：—（10 年資料不足）" for sid in sids]
    n_lines = [f"- {n['date']}｜{'★' if n['highlight'] else ''}{n['score']}｜{n['title']}" for n in news]
    e_lines = []
    for e in rag:
        aft = "；".join(f"{sname(sid)} " + "／".join(_sg(v) for v in vals) + "%" for sid, vals in e["after"].items())
        lit = "、".join(_plain(st, x, (tm.get(x) or {}).get("label", x)) for x in e["lit"]) or "（沒有）"
        e_lines.append(f"- {e['date']}｜{e['name']}（類別：{e['cat_name']}；和現在的重疊程度 {e['jaccard']:.2f}）\n"
                       f"  當時亮著的訊號：{lit}\n  之後 3／6／12 個月的報酬：{aft or '—'}")
    ev_lines = []
    seen = set()
    for c in cands:
        if c["trigger"] in seen:
            continue
        seen.add(c["trigger"])
        bases = "、".join(f"{x['H']} 個月內 {x['base']:.0f}%" for x in cands if x["trigger"] == c["trigger"] and x.get("base") is not None)
        ev_lines.append(f"  · {c['trigger']}｜{c['plain']}（{c['label']}）" + (f"｜平常 {bases}" if bases else ""))
    n_cells = len(cells)
    schema_txt = (
        "一個 JSON 物件：\n"
        f"- assets（必填）：陣列，每個資產每個期間一個物件，共 {n_cells} 個（{len(sids)} 個資產 × 3 個期間）："
        '{"sid": 資產代號（上面清單第一欄）, "h": 3／6／12, "p_up": P漲, "p_flat": P持平, "p_down": P跌, "reason": 一句原因}。\n'
        "- events（選填）：下列候選事件在 6 個月內、12 個月內發生的機率（H＝6 或 12），"
        '{"trigger": 代號, "H": 6／12, "p": 機率 0～100, "reason": 一句原因}：\n'
        + ("\n".join(ev_lines) if ev_lines else "  （這一批沒有候選事件）")
        + "\n- note（選填）：整體判斷一句話（300 字以內）。\n"
        "JSON Schema：\n" + json.dumps(SCHEMA, ensure_ascii=False))
    vals = dict(asof=head["asof"], horizons=hz, assets="\n".join(a_lines) or "（沒有）", signals="\n".join(s_lines) or "（目前沒有亮著的訊號）",
                chains="\n".join(c_lines) or "（沒有傳導鏈有成立的層）", news="\n".join(n_lines) or "（這段期間沒有新聞資料）",
                events="\n".join(e_lines) or "（沒有取歷史事件）", similar="\n".join(sim_lines) or "（沒有相似的歷史月份）",
                levels="\n".join(lv_lines) or "（沒有）", output_schema=schema_txt)
    info = dict(news_cut=cut.isoformat(), news_days=int(cfg["news_days"]), news_files=nfile, news_n=len(news),
                news=[dict(date=n["date"], id=n["id"], score=n["score"], highlight=n["highlight"], title=n["title"]) for n in news],
                rag_k=int(cfg["rag_events_k"]), rag_pool=n_rag,
                rag=rag,
                cells=n_cells, assets=len(sids), candidates=sorted(seen))
    return vals, info


def render(template, vals):
    """把模板的佔位符換成內容；{{ 與 }} 換回單一大括號（只處理模板本身，換進去的內容不再處理）。"""
    def rep(m):
        s = m.group(0)
        if s == "{{":
            return "{"
        if s == "}}":
            return "}"
        return vals.get(m.group(1), s)
    return re.sub(r"\{\{|\}\}|\{([A-Za-z_][A-Za-z0-9_]*)\}", rep, template)


# ───────────────────────── 呼叫 ─────────────────────────

def _run(args, stdin, timeout, cwd):
    """執行並等它結束；逾時就砍掉整個行程群組。回 dict(code, out, err, timeout, elapsed, error)。"""
    t0 = time.monotonic()
    if os.environ.get(SEAL_ENV) and _is_real_claude(args[0]):
        # 自我測試封閉中：絕不執行這台機器真的 claude（seal() 已把執行檔導到暫存；這裡是最後一道防線）
        raise SystemExit(f"自我測試封閉中卻要執行真的 claude（{args[0]}），中止")
    try:
        p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(cwd), env=_env(),
                             start_new_session=True)
    except OSError as e:
        return dict(code=None, out=b"", err=b"", timeout=False, elapsed=round(time.monotonic() - t0, 2), error=f"{type(e).__name__}: {e}")
    try:
        out, err = p.communicate(stdin, timeout=timeout)
        return dict(code=p.returncode, out=out, err=err, timeout=False, elapsed=round(time.monotonic() - t0, 2), error=None)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            p.kill()
        try:
            out, err = p.communicate(timeout=15)   # 有子行程脫離行程群組、還握著管線時，最多再等 15 秒就放棄讀輸出
        except subprocess.TimeoutExpired:
            out, err = b"", b""
        return dict(code=p.returncode, out=out or b"", err=err or b"", timeout=True, elapsed=round(time.monotonic() - t0, 2), error=None)


def _dec(b):
    return (b or b"").decode("utf-8", "replace")


def auth_status(run_dir):
    """claude auth status：回 (可用與否, 原因, 紀錄用的摘要)。摘要只留 exit code、loggedIn、authMethod（不存 email、組織）。"""
    r = _run([_bin(), "auth", "status"], b"", AUTH_TIMEOUT, run_dir)
    rec = dict(exit_code=r["code"], timeout=r["timeout"], elapsed_sec=r["elapsed"])
    if r["error"]:
        return False, f"找不到或無法執行 claude（{r['error']}）", rec
    if r["timeout"]:
        return False, f"登入狀態檢查逾時（{AUTH_TIMEOUT} 秒）", rec
    try:
        js = json.loads(_dec(r["out"]))
    except ValueError:
        js = None
    if isinstance(js, dict):
        rec.update(loggedIn=js.get("loggedIn"), authMethod=js.get("authMethod"))
    if r["code"] != 0:
        return False, f"未登入（claude auth status exit {r['code']}）", rec
    if not isinstance(js, dict) or not js.get("loggedIn"):
        return False, "未登入（claude auth status 沒有回報已登入）", rec
    if js.get("authMethod") not in AUTH_METHODS:
        return False, f"登入方式是 {js.get('authMethod')!r}，不是 claude.ai／oauth_token", rec
    return True, None, rec


def command(model, schema=None, instruction=None):
    """claude -p 的完整參數（prompt 另外從標準輸入送）。schema／instruction 沒給＝AI 判讀面的（時事分析 gfd/news_events.py 傳自己的）。"""
    return [_bin(), "-p", instruction or INSTRUCTION, "--safe-mode", "--tools", "", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--no-session-persistence", "--permission-mode", "dontAsk", "--model", model, "--max-turns", "2",
            "--output-format", "json", "--json-schema", json.dumps(SCHEMA if schema is None else schema, ensure_ascii=False, separators=(",", ":"))]


def call(prompt, cfg, run_dir=None, schema=None, instruction=None):
    """呼叫一次。回 dict(ok, reason, envelope, structured, usage, cost, elapsed_sec, exit_code, timeout, auth, command, stdout_head, stderr_tail)。不丟例外。
    cfg 要有 model、timeout_sec；schema／instruction 沒給＝AI 判讀面的（gfd/news_events.py 共用這個函式，傳自己的 schema 與一句指示）。"""
    run_dir = pathlib.Path(run_dir) if run_dir else RUN_DIR
    run_dir.mkdir(parents=True, exist_ok=True)
    cmd = command(cfg["model"], schema, instruction)
    rec = dict(ok=False, reason=None, envelope=None, structured=None, usage=None, cost=None, elapsed_sec=None, exit_code=None, timeout=False,
               command=["claude"] + cmd[1:-1] + ["<JSON Schema：見這筆紀錄的 schema 欄>"],   # 執行檔只記名稱（紀錄不放本機路徑）；prompt 從標準輸入送（見 prompt 欄）
               stdout_head=None, stderr_tail=None)
    ok, why, auth = auth_status(run_dir)
    rec["auth"] = auth
    if not ok:
        rec["reason"] = why
        return rec
    r = _run(cmd, prompt.encode("utf-8"), int(cfg["timeout_sec"]), run_dir)
    out, err = _dec(r["out"]), _dec(r["err"])
    rec.update(elapsed_sec=r["elapsed"], exit_code=r["code"], timeout=r["timeout"], stderr_tail=_short(err[-600:], 600) or None)
    if r["error"]:
        rec["reason"] = f"無法執行 claude（{r['error']}）"
        return rec
    if r["timeout"]:
        rec["reason"] = f"逾時（{cfg['timeout_sec']} 秒）"
        rec["stdout_head"] = _short(out, 300) or None
        return rec
    try:
        env = json.loads(out)
    except ValueError:
        env = None
    if r["code"] != 0:
        rec["reason"] = f"claude 結束碼 {r['code']}" + (f"（{_short(err, 120)}）" if err.strip() else "")
        rec["envelope"] = env if isinstance(env, dict) else None
        rec["stdout_head"] = None if isinstance(env, dict) else (_short(out, 300) or None)
        return rec
    if not isinstance(env, dict):
        rec["reason"] = "回傳不是 JSON"
        rec["stdout_head"] = _short(out, 300) or None
        return rec
    rec["envelope"] = env
    rec["usage"], rec["cost"] = env.get("usage"), env.get("total_cost_usd")
    if env.get("is_error"):
        rec["reason"] = f"claude 回報錯誤（subtype {env.get('subtype')}）" + (f"：{_short(str(env.get('result')), 120)}" if env.get("result") else "")
        return rec
    if env.get("subtype") != "success":
        rec["reason"] = f"claude 沒有成功完成（subtype {env.get('subtype')}）"
        return rec
    so = env.get("structured_output")
    if not isinstance(so, dict):
        rec["reason"] = "回傳缺 structured_output"
        return rec
    rec.update(ok=True, structured=so)
    return rec


# ───────────────────────── 正規化 ─────────────────────────

def normalize(so, keys, ev_keys=(), th=40.0):
    """structured_output → (格 → dict(p, j, reason), 事件 → dict(p, reason), 統計)。keys＝這一批的 (sid, h)；ev_keys＝(trigger, H)。"""
    keys, ev_keys = set(keys), set(ev_keys)
    cells, events, warn = {}, {}, []
    stat = dict(answered=0, rescaled=0, missing=0, unknown=0, dup=0, invalid=0, events=0, events_unknown=0)
    for it in (so or {}).get("assets") or []:
        if not isinstance(it, dict):
            stat["invalid"] += 1
            continue
        sid, h = it.get("sid"), it.get("h")
        try:
            h = int(h)
        except (TypeError, ValueError):
            h = None
        if (sid, h) not in keys:
            stat["unknown"] += 1
            warn.append(f"不認得的格 {sid!r}／{it.get('h')!r}，略過")
            continue
        if (sid, h) in cells:
            stat["dup"] += 1
            warn.append(f"{sid}／{h} 個月重複出現，只用第一個")
            continue
        try:
            pu, pf, pd = (float(it.get(k)) for k in ("p_up", "p_flat", "p_down"))
        except (TypeError, ValueError):
            stat["invalid"] += 1
            warn.append(f"{sid}／{h} 個月的機率不是數字，略過")
            continue
        if not all(np.isfinite(x) and x >= 0 for x in (pu, pf, pd)) or pu + pf + pd <= 0:
            stat["invalid"] += 1
            warn.append(f"{sid}／{h} 個月的機率不合理（{pu}、{pf}、{pd}），略過")
            continue
        s = pu + pf + pd
        if abs(s - 100) > 0.01:
            stat["rescaled"] += 1
        pu2, pd2 = _r2(pu * 100 / s), _r2(pd * 100 / s)
        p = (pu2, _r2(100 - pu2 - pd2), pd2)
        reason = str(it.get("reason") or "").strip()[:REASON_MAX] or None
        cells[(sid, h)] = dict(p=p, j=judge(p, th), reason=reason, raw=[pu, pf, pd])
        stat["answered"] += 1
    stat["missing"] = len(keys - set(cells))
    for it in (so or {}).get("events") or []:
        if not isinstance(it, dict):
            continue
        try:
            key = (it.get("trigger"), int(it.get("H")))
            p = float(it.get("p"))
        except (TypeError, ValueError):
            stat["events_unknown"] += 1
            continue
        if key not in ev_keys or key in events or not (np.isfinite(p) and 0 <= p <= 100):
            stat["events_unknown"] += 1
            continue
        events[key] = dict(p=_r2(p), reason=str(it.get("reason") or "").strip()[:REASON_MAX] or None)
        stat["events"] += 1
    if stat["missing"]:
        warn.append(f"缺 {stat['missing']} 格（那幾格記無訊號）")
    return cells, events, stat, warn


# ───────────────────────── 呼叫紀錄（只增不改） ─────────────────────────

def rec_path(batch, rec_dir=None):
    return (pathlib.Path(rec_dir) if rec_dir else REC_DIR) / f"{batch}.json"


def _read_rec(path):
    try:
        js = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    except (ValueError, OSError, UnicodeDecodeError):
        return None, "壞檔"
    if js is None:
        return None, None
    if not isinstance(js, dict) or not isinstance(js.get("calls"), list):
        return None, "格式不對"
    return js, None


def append_call(path, batch, call_rec, note=None):
    """把一次呼叫接在紀錄檔最後（舊的每一筆原樣保留；檔案壞了就另存 <批次>.<時間>.json，不覆蓋）。回寫入的路徑。
    note＝新檔的說明（沒給＝AI 判讀面；時事分析傳自己的）。"""
    old, bad = _read_rec(path)
    if bad:
        path = path.with_name(f"{batch}.{_now().strftime('%Y%m%dT%H%M%S')}.json")
        old = None
    doc = old or dict(batch=batch, note=note or "AI 判讀面的呼叫紀錄（gfd/ai_face.py）：每次呼叫一筆，只增不改", calls=[])
    prev = copy.deepcopy(doc["calls"])
    doc["calls"].append(dict(call_rec, n=len(prev) + 1))
    assert doc["calls"][:len(prev)] == prev
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return path


def last_call(rec_dir=None):
    """最近一批的最後一次呼叫（網頁「目前設定」卡用）：dict(batch, at, ok, status, model, elapsed_sec, answered, cells) 或 None。"""
    d = pathlib.Path(rec_dir) if rec_dir else REC_DIR
    if not d.exists():
        return None
    files = sorted((p for p in d.glob("SC-*.json") if re.fullmatch(r"SC-\d{4}-\d{2}\.json", p.name)), key=lambda p: p.name)
    for p in reversed(files):
        js, bad = _read_rec(p)
        if bad or not js or not js["calls"]:
            continue
        c = js["calls"][-1]
        norm = c.get("normalized") or {}
        return dict(batch=js.get("batch"), at=c.get("at"), ok=bool(c.get("ok")), status=_clean(c.get("status")), model=c.get("model"),
                    elapsed_sec=c.get("elapsed_sec"), answered=norm.get("answered"), cells=(c.get("context") or {}).get("cells"),
                    calls=len(js["calls"]))
    return None


# ───────────────────────── 一批 ─────────────────────────

class Result:
    """一批的 AI 判讀面結果（帳本 make_batch 用）。enabled＝False 時其他欄位都是空的、狀態「關閉」。"""

    def __init__(self, enabled=False, status=OFF, model=None, include=False, cells=None, events=None, info=None):
        self.enabled, self.status, self.model, self.include = enabled, status, model, include
        self.cells, self.events, self.info = cells or {}, events or {}, info or {}

    @property
    def ok(self):
        return self.enabled and self.status == OK_S

    def cell(self, sid, h):
        return self.cells.get((sid, h))

    def batch_info(self):
        if not self.enabled:
            return dict(status=OFF)
        return dict(status=self.status, model=self.model, include_in_vote=self.include, **{k: self.info.get(k) for k in
                    ("file", "call", "at", "elapsed_sec", "answered", "missing", "rescaled", "unknown", "total_cost_usd", "reused")})


def off():
    return Result()


def for_batch(g, series, S, head, cells, cands, chains, st=None, today=None, log=print, rec_dir=None, daily_dir=None, run_dir=None):
    """建批時呼叫：設定關閉 → 關閉；同批已有成功紀錄 → 沿用；否則呼叫一次並把紀錄接在 data/ai_face/<批次>.json。
    cells＝[dict(sid, name, h, band, sigma, base)]，cands＝[dict(trigger, plain, label, cond, H, base)]。任何錯誤 → 不可用，不丟例外。"""
    st = st or ST.cur()
    cfg = st.ai_face
    if not cfg.get("enabled"):
        return off()
    model, include = cfg["model"], bool(cfg["include_in_vote"])
    th = st.ledger["prob_th"]
    keys = [(c["sid"], c["h"]) for c in cells]
    ev_keys = [(c["trigger"], c["H"]) for c in cands]
    batch = head["batch"]
    try:
        path = rec_path(batch, rec_dir)
        old, bad = _read_rec(path)
        prev = next((c for c in reversed((old or {}).get("calls") or []) if c.get("ok") and isinstance(c.get("structured"), dict)), None)
        if prev is not None:
            cmap, emap, stat, warn = normalize(prev["structured"], keys, ev_keys, th)
            log(f"[ai_face] {batch} 已有成功的呼叫紀錄（第 {prev.get('n')} 次，{prev.get('at')}），沿用、不再呼叫；回答 {stat['answered']}／{len(keys)} 格")
            info = dict(file=str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path), call=prev.get("n"), at=prev.get("at"),
                        elapsed_sec=prev.get("elapsed_sec"), total_cost_usd=prev.get("total_cost_usd"), reused=True, **stat)
            return Result(True, OK_S, prev.get("model") or model, include, cmap, emap, info)
        vals, info = context(g, series, S, head, cells, cands, chains, st, today, daily_dir)
        prompt = render(cfg["prompt"], vals)
        left = sorted(set(re.findall(r"(?<!\{)\{(" + "|".join(ST.PLACEHOLDERS) + r")\}(?!\})", prompt)))
        if left:
            log(f"[ai_face] 注意：prompt 裡還有沒替換的佔位符 {left}")
        at = _now().isoformat(timespec="seconds")
        log(f"[ai_face] {batch}：呼叫 claude（模型 {model}，prompt {len(prompt):,} 字、新聞 {info['news_n']} 則、歷史事件 {len(info['rag'])} 個、"
            f"{len(keys)} 格；最多等 {cfg['timeout_sec']} 秒）")
        r = call(prompt, cfg, run_dir)
        cmap, emap, stat, warn = ({}, {}, None, [])
        if r["ok"]:
            cmap, emap, stat, warn = normalize(r["structured"], keys, ev_keys, th)
            if not cmap:
                r["ok"], r["reason"] = False, "回答裡沒有任何可用的格"
        status = OK_S if r["ok"] else NA_PREFIX + _clean(r["reason"] or "原因不明")
        rec = dict(at=at, batch=batch, asof=head["asof"], start=head["start"], settings_version=st.version, provider=cfg["provider"], model=model,
                   include_in_vote=include, timeout_sec=cfg["timeout_sec"], ok=r["ok"], status=status, reason=r["reason"],
                   elapsed_sec=r["elapsed_sec"], exit_code=r["exit_code"], timeout=r["timeout"], auth=r.get("auth"), command=r["command"],
                   usage=r["usage"], total_cost_usd=r["cost"], prompt_chars=len(prompt), prompt=prompt, schema=SCHEMA, context=info,
                   envelope=r["envelope"], structured=r["structured"], stdout_head=r["stdout_head"], stderr_tail=r["stderr_tail"],
                   normalized=stat, warnings=warn)
        file, call_n = None, None
        try:
            wp = append_call(path, batch, rec)
            file = str(wp.relative_to(ROOT)) if wp.is_relative_to(ROOT) else str(wp)
            call_n = len(_read_rec(wp)[0]["calls"])
        except Exception as e:                                  # noqa: BLE001  紀錄寫不進去也不影響這一批
            log(f"[ai_face] 警告：呼叫紀錄寫入失敗：{type(e).__name__}: {e}")
        if r["ok"]:
            log(f"[ai_face] {batch}：成功，{r['elapsed_sec']} 秒；回答 {stat['answered']}／{len(keys)} 格（等比例調整 {stat['rescaled']}、缺 {stat['missing']}、"
                f"不認得 {stat['unknown']}）、事件 {stat['events']} 個；usage {json.dumps(r['usage'] or {}, ensure_ascii=False)[:160]}、"
                f"total_cost_usd {r['cost']}" + (f"；警告 {warn[:3]}" if warn else ""))
        else:
            log(f"[ai_face] 警告：{batch} 的 AI 判讀面這次沒有訊號（{status}）；其他四面照常、不重試")
        out_info = dict(file=file, call=call_n, at=at, elapsed_sec=r["elapsed_sec"], total_cost_usd=r["cost"], reused=False, **(stat or {}))
        return Result(True, status, model, include, cmap, emap, out_info)
    except Exception as e:                                      # noqa: BLE001  任何程式錯誤都只讓這一面沒有訊號
        import traceback
        tb = " ⏎ ".join(x for x in traceback.format_exc().strip().splitlines()[-4:] if x.strip())
        log(f"[ai_face] 警告：AI 判讀面發生錯誤，這一批沒有 AI 訊號（其他四面照常）：{type(e).__name__}: {e}｜{tb}")
        return Result(True, NA_PREFIX + f"程式錯誤（{type(e).__name__}）", model, include)


# ───────────────────────── 自我測試 ─────────────────────────

FAKE = r'''#!/usr/bin/env python3
import json, os, sys, time
mode = os.environ.get("FAKE_AI_MODE", "ok")
log = os.environ.get("FAKE_AI_LOG")
args = sys.argv[1:]
data = sys.stdin.read() if args[:2] != ["auth", "status"] else ""
if log:
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(args=args, cwd=os.getcwd(), stdin_len=len(data), api_key=("ANTHROPIC_API_KEY" in os.environ),
                                token=("ANTHROPIC_AUTH_TOKEN" in os.environ), nested=("CLAUDECODE" in os.environ),
                                oauth=os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"), mode=mode), ensure_ascii=False) + "\n")
if args[:2] == ["auth", "status"]:
    if mode == "noauth":
        print(json.dumps({"loggedIn": False, "authMethod": "none"})); sys.exit(1)
    if mode == "apikey":
        print(json.dumps({"loggedIn": True, "authMethod": "api_key"})); sys.exit(0)
    print(json.dumps({"loggedIn": True, "authMethod": "claude.ai", "email": "someone@example.com", "orgId": "x"})); sys.exit(0)
if mode == "exit1":
    sys.stderr.write("boom\n"); sys.exit(3)
if mode == "notjson":
    print("not json at all"); sys.exit(0)
if mode == "iserror":
    print(json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": True, "result": "max turns"})); sys.exit(0)
if mode == "timeout":
    time.sleep(float(os.environ.get("FAKE_AI_SLEEP", "30")))
if mode == "nostructured":
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "{}", "usage": {"input_tokens": 1}})); sys.exit(0)
ans = json.load(open(os.environ["FAKE_AI_ANSWER"], encoding="utf-8"))
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "structured_output": ans, "session_id": "fake",
                  "usage": {"input_tokens": 1234, "output_tokens": 567}, "total_cost_usd": 0.0123}))
'''


def _seal_blocks():
    """封閉中直接要求執行真的 claude → SystemExit（不會真的執行）。"""
    try:
        _run([REAL_CLAUDE, "--version"], b"", 5, tempfile.gettempdir())
    except SystemExit:
        return True
    return False


def write_fake(path):
    path = pathlib.Path(path)
    path.write_text(FAKE, encoding="utf-8")
    path.chmod(0o755)
    return path


def _validate(inst, sch, path="$"):
    """極簡 JSON Schema 驗證（只支援這份 schema 用到的關鍵字），自我測試用。回錯誤清單。"""
    errs = []
    t = sch.get("type")
    tmap = dict(object=dict, array=list, string=str, integer=int, number=(int, float))
    if t and not (isinstance(inst, tmap[t]) and not (t in ("integer", "number") and isinstance(inst, bool))):
        return [f"{path}：型別要是 {t}"]
    if "enum" in sch and inst not in sch["enum"]:
        errs.append(f"{path}：不在 {sch['enum']}")
    if "minimum" in sch and inst < sch["minimum"]:
        errs.append(f"{path}：小於 {sch['minimum']}")
    if "maximum" in sch and inst > sch["maximum"]:
        errs.append(f"{path}：大於 {sch['maximum']}")
    if "maxLength" in sch and len(inst) > sch["maxLength"]:
        errs.append(f"{path}：長度超過 {sch['maxLength']}")
    if t == "object":
        for k in sch.get("required", []):
            if k not in inst:
                errs.append(f"{path}：缺 {k}")
        for k, v in inst.items():
            if k in sch.get("properties", {}):
                errs += _validate(v, sch["properties"][k], f"{path}.{k}")
    if t == "array":
        for i, v in enumerate(inst):
            errs += _validate(v, sch.get("items", {}), f"{path}[{i}]")
    return errs


def _schema_wellformed(sch):
    """schema 本身合法：每個節點的 type 是合法值、properties／items／required／enum／數值界限的形狀正確、required 都在 properties 裡。"""
    ok_types = {"object", "array", "string", "integer", "number", "boolean", "null"}
    if not isinstance(sch, dict) or sch.get("type") not in ok_types:
        return False
    if sch["type"] == "object":
        props = sch.get("properties", {})
        if not isinstance(props, dict) or not all(_schema_wellformed(v) for v in props.values()):
            return False
        req = sch.get("required", [])
        if not isinstance(req, list) or not all(isinstance(k, str) and k in props for k in req):
            return False
    if sch["type"] == "array" and not _schema_wellformed(sch.get("items", {})):
        return False
    if "enum" in sch and not (isinstance(sch["enum"], list) and sch["enum"]):
        return False
    for k in ("minimum", "maximum", "maxLength"):
        if k in sch and not isinstance(sch[k], (int, float)):
            return False
    return True


def _selftest():
    results = []

    def check(name, cond, detail=""):
        results.append((name, bool(cond)))
        print(("  PASS " if cond else "  FAIL ") + name + ("" if cond else f"  ← {str(detail)[:600]}"))

    t0 = time.time()
    sealed = pathlib.Path(tempfile.mkdtemp(prefix="gfd_ai_sealed_"))
    seal(sealed)                                        # 封閉：程式預設設定、claude 導到暫存、紀錄目錄導到暫存
    check("(0) 封閉：設定＝程式預設（AI 判讀面關閉）、執行檔不是真的 claude、紀錄目錄在暫存、_run 拒絕執行真的 claude",
          not ST.cur().ai_face["enabled"] and not _is_real_claude(_bin()) and str(REC_DIR).startswith(str(sealed))
          and _is_real_claude(REAL_CLAUDE) and _seal_blocks())
    # (a) schema
    check("(a) 輸出 schema 本身合法（型別、properties、required、enum、界限），可以 JSON 序列化；要求 assets，events／note 選填",
          _schema_wellformed(SCHEMA) and json.loads(json.dumps(SCHEMA)) == SCHEMA and SCHEMA["required"] == ["assets"]
          and SCHEMA["properties"]["assets"]["items"]["properties"]["h"]["enum"] == [3, 6, 12])
    good = dict(assets=[dict(sid="eq_spx", h=3, p_up=50, p_flat=30, p_down=20, reason="測試")], events=[dict(trigger="x", H=6, p=40, reason="r")])
    bad = dict(assets=[dict(sid="eq_spx", h=4, p_up=150, p_flat=30, reason="x" * 201)])
    check("(a) 用這份 schema 驗證：合法回答沒有錯；h＝4、機率 150、缺 p_down、原因超過 200 字都被抓到",
          _validate(good, SCHEMA) == [] and len(_validate(bad, SCHEMA)) == 4 and _validate({}, SCHEMA) == ["$：缺 assets"], _validate(bad, SCHEMA))
    # (b) 正規化
    keys = [("eq_spx", 3), ("eq_spx", 6), ("c_gold", 3), ("c_gold", 6)]
    so = dict(assets=[dict(sid="eq_spx", h=3, p_up=62, p_flat=20, p_down=18, reason="a"),
                      dict(sid="eq_spx", h=6, p_up=30, p_flat=30, p_down=20, reason="b"),          # 和 80 → 等比例到 100
                      dict(sid="c_gold", h=3, p_up=10, p_flat=20, p_down=70, reason="c"),
                      dict(sid="zz_nope", h=3, p_up=50, p_flat=25, p_down=25, reason="d"),
                      dict(sid="eq_spx", h=3, p_up=1, p_flat=1, p_down=98, reason="dup")],
              events=[dict(trigger="carry_spx", H=6, p=55.5, reason="e"), dict(trigger="nope", H=6, p=10, reason="f")])
    cm, em, stat, warn = normalize(so, keys, [("carry_spx", 6), ("carry_spx", 12)], 40.0)
    p6 = cm[("eq_spx", 6)]["p"]
    check("(b) 正規化：和不是 100 → 等比例調整（30／30／20 → 37.5／37.5／25）、三個加總 100；40% 規則判斷（62% → 漲、70% 跌 → 跌、37.5／25 → 持平）",
          p6 == (37.5, 37.5, 25.0) and abs(sum(p6) - 100) < 1e-9 and cm[("eq_spx", 3)]["j"] == "漲" and cm[("c_gold", 3)]["j"] == "跌"
          and cm[("eq_spx", 6)]["j"] == "持平" and stat["rescaled"] == 1, (cm, stat))
    check("(b) 缺的格（c_gold 6 個月）→ 沒有這一格（帳本記無訊號）；不認得的資產 → 略過並警告；重複的格只用第一個；事件只收候選清單裡的",
          ("c_gold", 6) not in cm and stat["missing"] == 1 and stat["unknown"] == 1 and stat["dup"] == 1 and cm[("eq_spx", 3)]["p"][0] == 62
          and em == {("carry_spx", 6): dict(p=55.5, reason="e")} and stat["events_unknown"] == 1
          and any("zz_nope" in w for w in warn) and any("缺 1 格" in w for w in warn), (stat, warn, em))
    check("(b) 門檻跟著設定：同一組 45／30／25，門檻 40 → 漲、門檻 49 → 持平；機率全 0 或負數 → 略過",
          judge((45, 30, 25), 40) == "漲" and judge((45, 30, 25), 49) == "持平" and judge((25, 30, 45), 40) == "跌" and judge(None, 40) == "無訊號"
          and normalize(dict(assets=[dict(sid="eq_spx", h=3, p_up=0, p_flat=0, p_down=0, reason="")]), keys)[2]["invalid"] == 1
          and normalize(dict(assets=[dict(sid="eq_spx", h=3, p_up=-5, p_flat=50, p_down=55, reason="")]), keys)[2]["invalid"] == 1)
    # (c) prompt 模板：佔位符全部替換、雙大括號、內容裡的大括號不再處理
    tpl = ST.cur().ai_face["prompt"]
    vals = {k: f"<{k.upper()}>" for k in ST.PLACEHOLDERS}
    vals["output_schema"] = json.dumps(SCHEMA, ensure_ascii=False)
    out = render(tpl, vals)
    check("(c) 目前的 prompt 模板：十個佔位符全部被替換（替換後沒有任何 {佔位符}），schema 的大括號原樣保留",
          all(f"<{k.upper()}>" in out for k in ST.PLACEHOLDERS if k != "output_schema") and json.dumps(SCHEMA, ensure_ascii=False) in out
          and not re.search(r"(?<!\{)\{(" + "|".join(ST.PLACEHOLDERS) + r")\}(?!\})", out) and len(ST.PLACEHOLDERS) == 10)
    check("(c) 模板的 {{ }} 換成單一大括號；換進去的內容含 {asof} 也不會再被替換",
          render("a {{b}} {asof} {news}", dict(asof="X", news="{asof}")) == "a {b} X {asof}")
    # (d) 執行與故障：假執行檔
    work = pathlib.Path(tempfile.mkdtemp(prefix="gfd_ai_"))
    old_env = {k: os.environ.get(k) for k in (BIN_ENV, "FAKE_AI_MODE", "FAKE_AI_LOG", "FAKE_AI_ANSWER", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
                                               "CLAUDECODE", "CLAUDE_CODE_OAUTH_TOKEN", "FAKE_AI_SLEEP")}
    try:
        fake = write_fake(work / "claude")
        ans = work / "ans.json"
        ans.write_text(json.dumps(so), encoding="utf-8")
        logf = work / "fake.log"
        os.environ.update({BIN_ENV: str(fake), "FAKE_AI_LOG": str(logf), "FAKE_AI_ANSWER": str(ans), "ANTHROPIC_API_KEY": "sk-test",
                           "ANTHROPIC_AUTH_TOKEN": "t", "CLAUDECODE": "1", "CLAUDE_CODE_OAUTH_TOKEN": "keep-me", "FAKE_AI_SLEEP": "30"})
        cfg = dict(ST.cur().ai_face, enabled=True, timeout_sec=10)
        runs = {}
        for mode in ("ok", "exit1", "notjson", "iserror", "timeout", "nostructured", "noauth", "apikey"):
            os.environ["FAKE_AI_MODE"] = mode
            t1 = time.time()
            runs[mode] = (call("測試 prompt", cfg, work / "run"), time.time() - t1)
        r_ok = runs["ok"][0]
        check("(d) 成功信封 → ok、structured_output、usage、total_cost_usd、耗時都取到",
              r_ok["ok"] and r_ok["structured"] == so and r_ok["usage"] == {"input_tokens": 1234, "output_tokens": 567} and r_ok["cost"] == 0.0123
              and r_ok["elapsed_sec"] is not None, r_ok)
        expect = dict(exit1="結束碼 3", notjson="不是 JSON", iserror="回報錯誤", timeout="逾時（10 秒）", nostructured="缺 structured_output",
                      noauth="未登入", apikey="不是 claude.ai")
        check("(d) 故障：exit≠0、非 JSON、is_error、逾時、缺 structured_output、未登入、登入方式不對 → 全部不可用且原因寫清楚，不丟例外",
              all(not runs[m][0]["ok"] and expect[m] in (runs[m][0]["reason"] or "") for m in expect), {m: runs[m][0]["reason"] for m in expect})
        check("(d) 逾時：10 秒就砍掉（假執行檔睡 30 秒），不會卡住排程", runs["timeout"][1] < 20 and runs["timeout"][0]["timeout"], runs["timeout"][1])
        check("(d) 呼叫紀錄的 command 不含本機路徑（執行檔只記名稱 claude）",
              all(runs[m][0]["command"][0] == "claude" and not any(str(a).startswith("/") for a in runs[m][0]["command"]) for m in runs),
              [runs[m][0]["command"][:2] for m in runs])
        calls = [json.loads(x) for x in logf.read_text(encoding="utf-8").splitlines()]
        mains = [c for c in calls if c["args"][:1] == ["-p"]]
        check("(d) 未登入、登入方式不對時不呼叫 claude -p（只問 auth status）；每個其他情況各呼叫一次 -p",
              len(mains) == 6 and sum(1 for c in calls if c["args"][:2] == ["auth", "status"]) == 8, len(mains))
        a0 = mains[0]["args"]
        need = ["--safe-mode", "--tools", "", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}', "--no-session-persistence",
                "--permission-mode", "dontAsk", "--model", cfg["model"], "--max-turns", "2", "--output-format", "json", "--json-schema"]
        check("(d) 指令：-p＋規格的每個旗標（--safe-mode、--tools \"\"、--strict-mcp-config、空的 MCP、--no-session-persistence、dontAsk、"
              "--model、--max-turns 2、json 輸出、--json-schema＝SCHEMA），沒有 --bare；prompt 從標準輸入送；工作目錄是專用目錄",
              a0[0] == "-p" and a0[2:2 + len(need)] == need and json.loads(a0[-1]) == SCHEMA and "--bare" not in a0
              and mains[0]["stdin_len"] == len("測試 prompt") and mains[0]["cwd"] == str(work / "run"), a0)
        check("(d) 環境變數：去掉 ANTHROPIC_API_KEY、ANTHROPIC_AUTH_TOKEN 與巢狀工作階段標記，保留 CLAUDE_CODE_OAUTH_TOKEN；auth 紀錄不存 email",
              all(not c["api_key"] and not c["token"] and not c["nested"] and c["oauth"] == "keep-me" for c in calls)
              and "email" not in json.dumps(r_ok["auth"]) and r_ok["auth"]["authMethod"] == "claude.ai")
        os.environ[BIN_ENV] = str(work / "no_such_claude")
        r_miss = call("x", cfg, work / "run")
        check("(d) 執行檔不存在 → 不可用（找不到或無法執行 claude），不丟例外", not r_miss["ok"] and "claude" in (r_miss["reason"] or ""), r_miss["reason"])
        os.environ[BIN_ENV] = str(fake)
        # (e) 紀錄只增不改
        rp = work / "rec" / "SC-2026-09.json"
        append_call(rp, "SC-2026-09", dict(ok=False, status="不可用：x"))
        b1 = rp.read_text(encoding="utf-8")
        append_call(rp, "SC-2026-09", dict(ok=True, status="成功"))
        js = json.loads(rp.read_text(encoding="utf-8"))
        check("(e) 呼叫紀錄只增不改：第二次呼叫接在後面、第一筆原樣保留、編號 1、2；last_call 取最近一批的最後一次",
              [c["n"] for c in js["calls"]] == [1, 2] and json.loads(b1)["calls"][0] == js["calls"][0]
              and last_call(work / "rec")["status"] == "成功" and last_call(work / "rec")["calls"] == 2 and last_call(work / "none") is None)
        (work / "rec" / "SC-2026-10.json").write_text("{壞", encoding="utf-8")
        p2 = append_call(work / "rec" / "SC-2026-10.json", "SC-2026-10", dict(ok=True))
        check("(e) 紀錄檔壞掉 → 不覆蓋，另存 <批次>.<時間>.json", p2.name.startswith("SC-2026-10.2") and (work / "rec" / "SC-2026-10.json").read_text(encoding="utf-8") == "{壞")
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        import shutil
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(sealed, ignore_errors=True)
    n_ok = sum(1 for _n, c in results if c)
    print(f"（{time.time() - t0:.1f} 秒）")
    if n_ok != len(results):
        print(f"AI FACE SELF-TEST FAILED（{len(results) - n_ok}／{len(results)} 項失敗）")
        return 1
    print(f"AI FACE SELF-TEST PASSED（{n_ok} 項）")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print("用法：python3 -m gfd.ai_face --selftest")
    sys.exit(2)
