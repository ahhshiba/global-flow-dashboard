"""把 analysis.json 與最近幾天的每日資料內嵌成單一 HTML。

產出兩份：
  dashboard.html           完整 HTML 文件，直接用瀏覽器開
  dashboard.artifact.html  只有頁面內容（無 doctype/head/body），發佈成 Artifact 用
公開版（--public）另外產出 docs/index.html 與 docs/data/*.json，並把預測帳本的四份 CSV（forecast.csv、forecast_rules.csv、forecast_columns.csv、
forecast_results.csv）、沙盤推演帳本的五份 CSV（scenario_*.csv）、時事分析的三份 CSV（news_events.csv、news_judgments.csv、news_stats.csv）、沙盤推演簡表（scenario_simple.xlsx／.csv 與每批一份 scenario_simple_<批次>.xlsx／.csv）與每週 xlsx（forecast_<ISO週>.xlsx）複製到 docs/data/
（Google 試算表用 IMPORTDATA 讀；網頁有下載連結）。

載入速度（2026-10-02）：開頁只需要總覽與各市場分頁的資料，事件衝擊、訊號劇本、沙盤推演、完整日線、歷史每日
占了頁面資料的八成以上。這幾塊拆出來（LAZY_KEYS），用到才拿：
  公開版   放成 docs/data/<鍵>.json，網址帶內容雜湊（?v=），頁面用到才下載
  本機版   仍是單一檔案（file:// 不能 fetch），但放在另外的 <script type="application/json">，用到才解析
頁面內嵌的日線只留總覽 KPI 用得到的尾巴（DETAIL_TAIL_D、DETAIL_TAIL_W_DAYS），完整日線在單一標的檢視打開時才載入。
"""
import datetime as dt
import hashlib
import html as _html
import json
import pathlib
import re
import shutil

from . import config as C
from . import faq as FQ
from . import glossary as GL

ROOT = pathlib.Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
OUT = ROOT / "dashboard.html"
OUT_ARTIFACT = ROOT / "dashboard.artifact.html"
OUT_PUBLIC = ROOT / "docs" / "index.html"
OUT_PUBLIC_DATA = ROOT / "docs" / "data"
# gfd/forecast.py 產出的四份 CSV：公開版原樣複製到 docs/data/（試算表 IMPORTDATA 讀）。
# forecast.csv＝預測帳本（只有即時列）；forecast_rules.csv＝判斷條件；forecast_columns.csv＝欄位說明；
# forecast_results.csv＝系統到期結果（列順序與 forecast.csv 相同，v4）
FORECAST_CSVS = ("forecast.csv", "forecast_rules.csv", "forecast_columns.csv", "forecast_results.csv")
# 沙盤推演帳本（gfd/scenario_ledger.py）的五份 CSV：資產推演、事件推演、統計、規則、欄位說明，公開版同樣原樣複製到 docs/data/
SCENARIO_CSVS = ("scenario_assets.csv", "scenario_events.csv", "scenario_stats.csv", "scenario_rules.csv", "scenario_columns.csv")
# 沙盤推演簡表（xlsx，值直接寫在儲存格，給人工填真實結果）：data/scenario/scenario_simple.xlsx，公開版同樣原樣複製到 docs/data/（網頁有下載連結）
SCENARIO_SIMPLE = ("scenario_simple.xlsx", "scenario_simple.csv")   # 簡表：xlsx 四分頁＋攤平成一張表的 CSV（全部批次，給網站）
# 每個批次各一份簡表（scenario_simple_<批次>.xlsx／.csv，只放該批的列，上傳 Google 用）：每次重產，公開版複製到 docs/data/，來源已不存在的批次檔要清掉。
# 樣式和 scenario_ledger.SIMPLE_BATCH_RE 相同（自我測試比對），清舊檔時只認這個命名樣式。
SCENARIO_BATCH_RE = re.compile(r"^scenario_simple_(SC-\d{4}-\d{2})\.(xlsx|csv)$")
# 每週一份 xlsx（data/forecast/weekly/forecast_<ISO週>.xlsx）：公開版複製到 docs/data/，檔名不變
FORECAST_WEEKLY = ROOT / "data" / "forecast" / "weekly"
# 橫斷面排名帳本（gfd/xsection.py，2026-11-10）的三份 CSV：公開版原樣複製到 docs/data/
XSECTION_CSVS = ("xsection.csv", "xsection_ranks.csv", "xsection_stats.csv")
# 避險掃描與前向帳本（gfd/hedge_deep.py，2026-11-10）的三份 CSV：公開版原樣複製到 docs/data/
HEDGE_CSVS = ("hedge_scan.csv", "hedge_weekly.csv", "hedge_events.csv")
LAZY_KEYS = ("cascade", "playbook", "scenario", "detail", "daily_latest", "daily", "news_events", "news_history", "casestudy", "inst13f", "policyflow",
             "twmarket", "cot", "profiles", "shorts", "nport", "audit", "hfagg", "infer", "infer_tests", "longview")
# 時間軸（gfd/longview.py，2026-12-04）：data/longview/site.json（延後載入鍵 longview；「時間軸」分頁，沒有就是 null）
LONGVIEW_SITE = ROOT / "data" / "longview" / "site.json"
# 機構檔案（gfd/inst13f_profiles.py，2026-11-23）：data/inst13f/profiles.json（延後載入鍵 profiles；「機構檔案」分頁，沒有就是 null）
PROFILES_SITE = ROOT / "data" / "inst13f" / "profiles.json"
# 機構具名空單（gfd/shorts.py，2026-11-23）：data/shorts/site.json（延後載入鍵 shorts；「機構檔案」分頁的一段，沒有就是 null）
SHORTS_SITE = ROOT / "data" / "shorts" / "site.json"
# 註冊基金完整持股（gfd/nport.py，2026-11-23）：data/nport/site.json（延後載入鍵 nport；「機構檔案」分頁的一段，沒有就是 null）
NPORT_SITE = ROOT / "data" / "nport" / "site.json"
# 四大市場熱錢部位（gfd/cot.py，2026-11-21）：data/cot/site.json（延後載入鍵 cot；「熱錢部位」分頁，沒有就是 null）
COT_SITE = ROOT / "data" / "cot" / "site.json"
# 對沖基金業整體（gfd/hfagg.py，2026-11-27）：data/hfagg/site.json（延後載入鍵 hfagg；「熱錢部位」分頁 #hfagg 與機構檔案的「同類基金合計」，沒有就是 null）
HFAGG_SITE = ROOT / "data" / "hfagg" / "site.json"
# 推論分頁（gfd/infer.py，2026-11-27）：data/infer/site.json（延後載入鍵 infer；「推論」分頁，沒有就是 null）
INFER_SITE = ROOT / "data" / "infer" / "site.json"
# 推論分頁的兩個事前登記檢定（gfd/infer_tests.py，2026-11-27）：data/infer/tests.json（延後載入鍵 infer_tests；web/js/29-infer-tests.js 自己載入，沒有就是 null）
INFER_TESTS_SITE = ROOT / "data" / "infer" / "tests.json"
# 數字稽核（gfd/audit.py，2026-11-26）：data/audit/site.json（延後載入鍵 audit；機構檔案與熱錢部位分頁最上面的稽核橫條，沒有就是 null）；
# 公開版複製 docs/data/audit_checks_public.csv（通過的逐筆只留在本機 data/audit/audit_checks.csv）
AUDIT_SITE = ROOT / "data" / "audit" / "site.json"
AUDIT_CSV = ROOT / "data" / "audit" / "audit_checks_public.csv"     # 公開版只放不符／待人工核對／無法驗證的明細＋通過筆數彙總
# 台股資金面（gfd/twmarket.py，2026-11-17）：data/twmarket/site.json（延後載入鍵 twmarket；「台股」分頁，沒有就是 null）
TWMARKET_SITE = ROOT / "data" / "twmarket" / "site.json"
# 事件研究（gfd/casestudy.py，2026-11-12）：data/casestudy/site.json＝事件清單＋全部研究表（延後載入鍵 casestudy；沒有就是 null）
CASESTUDY_SITE = ROOT / "data" / "casestudy" / "site.json"
# 機制鏈＋10 家機構策略檔案＋超額報酬拆解清單（gfd/csknow.py，2026-11-21）：併進 casestudy 的 knowledge 欄
CASESTUDY_KNOW = ROOT / "data" / "casestudy" / "knowledge.json"
# 央行政策與資金流（gfd/policyflow.py，2026-11-12）：data/policyflow/site.json（延後載入鍵 policyflow；事件研究檢視的一段，沒有就是 null）
POLICYFLOW_SITE = ROOT / "data" / "policyflow" / "site.json"
# 時事分析（gfd/news_events.py，2026-11-09）：網站資料 site.json（延後載入鍵 news_events；沒有就是 null）與三份 CSV（公開版複製到 docs/data/）；
# 2026-11-11 起「過去的時事」每一天的時事卡在 history.json（延後載入鍵 news_history；點開某一天才載入）
NEWS_DIR = ROOT / "data" / "news_events"
NEWS_CSVS = ("news_events.csv", "news_judgments.csv", "news_stats.csv")
# 大型對沖基金 13F 年度整理（gfd/inst13f.py，2026-11-12）：site.json＝延後載入鍵 inst13f（沒有就是 null），五份 CSV 公開版複製到 docs/data/
INST13F_DIR = ROOT / "data" / "inst13f"
INST13F_CSVS = ("inst13f_years.csv", "inst13f_top10.csv", "inst13f_changes.csv", "inst13f_common.csv", "inst13f_coverage.csv",
                "etf_class_review.csv")    # 2026-11-27（規格 M）：13F 看穿 ETF 的覆核表
# 總覽 KPI 用到的日線尾巴：走勢小圖取日線最後 120 點（留 130）；「12 月」漲跌往回找「最新收盤日 − 365 天」以前
# 最後一個週收盤，所以週線依日期截：最後一週往前 450 天，再多留一點在那之前（週線有缺口也找得到同一點）
DETAIL_TAIL_D = 130
DETAIL_TAIL_W_DAYS = 450
TPE = dt.timezone(dt.timedelta(hours=8))


def _write(path, text):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _json(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


# 分頁列的排法（2026-11-28）：settings/nav.toml 決定哪些分頁常駐、哪些收進「更多 ▾」。
# web/template.html 的 <!--__NAV_TABS__-->…<!--__NAV_TABS_END__--> 之間是「全部常駐」的 16 顆按鈕（分頁的 id 與名稱以它為準），
# build 時依設定重排；設定檔不存在、格式錯、primary 是空的 → 回到全部常駐；漏列的分頁歸進「更多」最後一組；不認得的 id 丟掉。
# 只印一行警告、不中斷 build（不認得的 id、重複列的 id、漏列的分頁都會進這一行）。按鈕的 id／data-tab／role／aria-controls 一律原樣（許多測試與程式靠它們切分頁）。
NAV_TOML = ROOT / "settings" / "nav.toml"
NAV_MORE_LABEL = "更多"
_NAV_BLOCK_RE = re.compile(r"<!--__NAV_TABS__-->\n(.*?)<!--__NAV_TABS_END__-->\n", re.S)
_NAV_BTN_RE = re.compile(r'<button role="tab" id="t-(\w+)" data-tab="\1"[^>]*>.*?</button>', re.S)


def load_nav(path=NAV_TOML):
    """讀 settings/nav.toml。回傳 (設定 dict 或 None, 警告清單)；檔案不存在或格式錯誤 → (None, [警告])，由呼叫端退回全部常駐。"""
    path = pathlib.Path(path)
    if not path.exists():
        return None, [f"找不到 {path.name}，分頁全部常駐"]
    try:
        import tomllib
        cfg = tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - TOML 語法錯、讀不到檔、編碼錯、沒有 tomllib 都一樣：不擋 build
        return None, [f"{path.name} 讀不了（{type(exc).__name__}: {exc}），分頁全部常駐"]
    return cfg, []


def nav_layout(cfg, all_ids):
    """依設定排出 (常駐 id 清單, [(小標, [id…])…], 警告清單)。all_ids＝template 裡全部分頁的 id（依預設順序）。
    cfg 是 None 或 primary 篩完是空的 → 全部常駐（沒有「更多」）。"""
    warns = []
    known = set(all_ids)
    if cfg is None:
        return list(all_ids), [], warns
    if not isinstance(cfg, dict):
        return list(all_ids), [], ["設定不是表格，分頁全部常駐"]
    seen, dropped, dups = set(), [], []

    def take(raw, where):
        out = []
        if not isinstance(raw, list):
            warns.append(f"{where} 不是清單，略過")
            return out
        for t in raw:
            if not isinstance(t, str) or t not in known:
                dropped.append(f"{t!r}")
            elif t not in seen:
                seen.add(t)
                out.append(t)
            else:
                dups.append(f"{t!r}")
        return out

    primary = take(cfg.get("primary"), "primary")
    if not primary:
        warns.append("primary 是空的或全部不認得，分頁全部常駐")
        return list(all_ids), [], warns
    groups = []
    more = cfg.get("more", [])
    if not isinstance(more, list):
        warns.append("more 不是 [[more]] 清單，略過")
        more = []
    for i, g in enumerate(more):
        if not isinstance(g, dict):
            warns.append(f"第 {i + 1} 個 [[more]] 不是表格，略過")
            continue
        label = g.get("label")
        if not isinstance(label, str) or not label.strip():
            label = NAV_MORE_LABEL
        tabs = take(g.get("tabs"), f"第 {i + 1} 個 [[more]] 的 tabs")
        if tabs:
            groups.append((label.strip(), tabs))
    if dropped:
        warns.append("不認得的分頁 id 已丟掉：" + "、".join(dropped))
    if dups:
        warns.append("重複列的分頁 id 已丟掉（以先出現的為準，同時在 primary 與 [[more]] 以 primary 為準）：" + "、".join(dict.fromkeys(dups)))
    missing = [t for t in all_ids if t not in seen]
    if missing:
        warns.append("漏列的分頁歸進「更多」最後一組：" + "、".join(missing))
        if groups:
            groups[-1] = (groups[-1][0], groups[-1][1] + missing)
        else:
            groups.append((NAV_MORE_LABEL, missing))
    return primary, groups, warns


def nav_html(body, cfg_path=NAV_TOML, log=print):
    """把 template 裡「全部常駐」的分頁鈕依 settings/nav.toml 重排：常駐鈕留在 .tabs-row，其餘依組搬進「更多 ▾」面板。"""
    m = _NAV_BLOCK_RE.search(body)
    if body.count("<!--__NAV_TABS__-->") != 1 or body.count("<!--__NAV_MORE__-->") != 1 or not m:
        raise SystemExit("template.html 的 <!--__NAV_TABS__-->…<!--__NAV_TABS_END__--> 與 <!--__NAV_MORE__--> 標記必須各剛好出現一次")
    btn = {b.group(1): b.group(0) for b in _NAV_BTN_RE.finditer(m.group(1))}
    all_ids = [b.group(1) for b in _NAV_BTN_RE.finditer(m.group(1))]
    cfg, warns = load_nav(cfg_path)
    primary, groups, w2 = nav_layout(cfg, all_ids)
    warns += w2
    if warns:
        log("[build] 警告：settings/nav.toml：" + "；".join(warns))
    row = "".join("    " + btn[t] + "\n" for t in primary)
    if groups:
        panel = "".join(
            '      <div class="tabs-group"><span class="tabs-group-h">%s</span><div class="tabs-group-items">\n%s      </div></div>\n'
            % (_html.escape(label), "".join("        " + btn[t] + "\n" for t in tabs)) for label, tabs in groups)
        more = ('    <div class="tab-more-wrap">\n'
                '      <button type="button" class="tab-more" id="t-more" aria-haspopup="true" aria-expanded="false" aria-controls="tabs-panel">'
                '<span class="tab-more-text">%s</span><span class="tab-more-caret" aria-hidden="true"> ▾</span><span class="tab-dot" id="more-dot" hidden></span></button>\n'
                '      <div class="tabs-panel" id="tabs-panel" hidden>\n%s      </div>\n'
                '    </div>\n' % (NAV_MORE_LABEL, panel))
    else:
        more = ""
    body = body[:m.start()] + row + body[m.end():]
    return body.replace("<!--__NAV_MORE__-->\n", more, 1)


def _detail_tail(items):
    """每個標的只留日／週線尾巴與中繼資料；月／年線與更早的日線等打開單一標的檢視時再載入。"""
    out = {}
    for sid, D in items.items():
        t = {k: v for k, v in D.items() if k not in ("d", "w", "m", "y")}
        if D.get("d"):
            t["d"] = [D["d"][0][-DETAIL_TAIL_D:], D["d"][1][-DETAIL_TAIL_D:]]
        if D.get("w"):
            days = D["w"][0]
            cut = days[-1] - DETAIL_TAIL_W_DAYS
            i = next((k for k, n in enumerate(days) if n >= cut), len(days))
            i = max(0, i - 1)
            t["w"] = [days[i:], D["w"][1][i:]]
        out[sid] = t
    return out


def run(log=print, public=False, run_status=None):
    """run_status：gfd.py all 傳入這次更新的狀態 dict(failed=[步驟...], at=ISO)；有失敗步驟時頁首顯示「部分步驟失敗」（90-boot.js）。
    只放步驟名稱，不放錯誤訊息（公開版看得到）。"""
    ana_path = ROOT / "data" / "analysis.json"
    if not ana_path.exists():
        raise SystemExit("找不到 data/analysis.json，請先執行：python3 gfd.py analyze")
    analysis = json.loads(ana_path.read_text(encoding="utf-8"))
    day_files = sorted((ROOT / "data" / "daily").glob("????-??-??.json"))[-C.DAILY_KEEP_IN_HTML:]
    daily = [json.loads(p.read_text(encoding="utf-8")) for p in reversed(day_files)]
    if public:
        # 公開示範版：新聞只留標題與連結，不轉載鉅亨網的摘要內文
        daily = [dict(d, news=[{k: v for k, v in n.items() if k != "summary"} for n in d["news"]]) for d in daily]
    detail_path = ROOT / "data" / "raw" / "detail.json"
    detail = json.loads(detail_path.read_text(encoding="utf-8")) if detail_path.exists() else {}
    detail_items = detail.get("items", {})
    # 鉅亨每日分頁先只拿最新一天（daily_latest），選了別的日期才拿全部（daily）
    news_site = news_hist = None
    try:
        if (NEWS_DIR / "site.json").exists():
            news_site = json.loads((NEWS_DIR / "site.json").read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 時事分析的資料壞了只讓那一頁顯示「還沒有資料」
        log(f"[build] 警告：data/news_events/site.json 讀不到，時事分頁這次沒有資料：{e}")
    try:
        if (NEWS_DIR / "history.json").exists():
            news_hist = json.loads((NEWS_DIR / "history.json").read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 過去的時事讀不到：只有點開某一天時顯示沒有資料
        log(f"[build] 警告：data/news_events/history.json 讀不到，過去的時事這次點不開：{e}")
    inst13f = None
    try:
        if (INST13F_DIR / "site.json").exists():
            inst13f = json.loads((INST13F_DIR / "site.json").read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 13F 整理壞了只讓那一段顯示「還沒有資料」
        log(f"[build] 警告：data/inst13f/site.json 讀不到，13F 那一段這次沒有資料：{e}")
    case_site = None
    try:
        if CASESTUDY_SITE.exists():
            case_site = json.loads(CASESTUDY_SITE.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 事件研究的資料壞了只讓那個檢視顯示「還沒有資料」
        log(f"[build] 警告：data/casestudy/site.json 讀不到，事件研究這次沒有資料：{e}")
    # 機制鏈／機構策略檔案／超額報酬拆解清單（gfd/csknow.py，2026-11-21）：併進 casestudy 的 knowledge 欄（沒有這個檔就不加這個鍵，既有產出不變）
    try:
        if case_site is not None and CASESTUDY_KNOW.exists():
            case_site = dict(case_site, knowledge=json.loads(CASESTUDY_KNOW.read_text(encoding="utf-8")))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 只讓那三段不顯示
        log(f"[build] 警告：data/casestudy/knowledge.json 讀不到，機制鏈與機構檔案這次沒有資料：{e}")
    policy_site = None
    try:
        if POLICYFLOW_SITE.exists():
            policy_site = json.loads(POLICYFLOW_SITE.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 只讓事件研究的「央行政策與資金流」那一段顯示「還沒有資料」
        log(f"[build] 警告：data/policyflow/site.json 讀不到，央行政策那一段這次沒有資料：{e}")
    tw_site = None
    try:
        if TWMARKET_SITE.exists():
            tw_site = json.loads(TWMARKET_SITE.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 只讓「台股」分頁顯示「還沒有資料」
        log(f"[build] 警告：data/twmarket/site.json 讀不到，台股分頁這次沒有資料：{e}")
    long_site = None
    try:
        if LONGVIEW_SITE.exists():
            long_site = json.loads(LONGVIEW_SITE.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 只讓「時間軸」分頁顯示「還沒有資料」
        log(f"[build] 警告：data/longview/site.json 讀不到，時間軸分頁這次沒有資料：{e}")
    cot_site = None
    try:
        if COT_SITE.exists():
            cot_site = json.loads(COT_SITE.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 只讓「熱錢部位」分頁顯示「還沒有資料」
        log(f"[build] 警告：data/cot/site.json 讀不到，熱錢部位分頁這次沒有資料：{e}")
    prof_site = None
    try:
        if PROFILES_SITE.exists():
            prof_site = json.loads(PROFILES_SITE.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 只讓「機構檔案」分頁顯示「還沒有資料」
        log(f"[build] 警告：data/inst13f/profiles.json 讀不到，機構檔案分頁這次沒有資料：{e}")
    shorts_site = None
    try:
        if SHORTS_SITE.exists():
            shorts_site = json.loads(SHORTS_SITE.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 只讓「機構檔案」裡的空單那一段顯示「還沒有資料」
        log(f"[build] 警告：data/shorts/site.json 讀不到，機構空單那一段這次沒有資料：{e}")
    nport_site = None
    try:
        if NPORT_SITE.exists():
            nport_site = json.loads(NPORT_SITE.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 只讓 N-PORT 那一段顯示「還沒有資料」
        log(f"[build] 警告：data/nport/site.json 讀不到，N-PORT 那一段這次沒有資料：{e}")
    # 機構檔案的持股明細（2026-11-26，規格 J）：data/inst13f/holdings_<機構>.json，每家一個檔、點到才載入。
    # 公開版放 docs/data/holdings_<機構>.json（第一層，deploy_pages.sh 會一起推）；本機版放成同頁另外的 JSON 區塊。網址寫進 profiles 的 holdings_src
    hold_text = {}
    if prof_site is not None:
        for hp in sorted(INST13F_DIR.glob("holdings_*.json")):
            try:
                hold_text[hp.stem[len("holdings_"):]] = _json(json.loads(hp.read_text(encoding="utf-8")))
            except (ValueError, OSError, UnicodeDecodeError) as e:      # 只讓那一家的持股瀏覽器顯示載入失敗
                log(f"[build] 警告：{hp.name} 讀不到，那一家的持股明細這次沒有：{e}")
        if hold_text:
            prof_site = dict(prof_site, holdings_src={k: (f"data/holdings_{k}.json?v={hashlib.sha256(t.encode('utf-8')).hexdigest()[:10]}" if public
                                                          else f"#gfd-hold-{k}") for k, t in hold_text.items()})
    # 五大市場的標的明細（2026-11-27，規格 M）：data/inst13f/five_<機構>.json，寫法同持股明細（公開版 docs/data/five_<機構>.json；本機版同頁 JSON 區塊）
    five_text = {}
    if prof_site is not None:
        for fp in sorted(INST13F_DIR.glob("five_*.json")):
            try:
                five_text[fp.stem[len("five_"):]] = _json(json.loads(fp.read_text(encoding="utf-8")))
            except (ValueError, OSError, UnicodeDecodeError) as e:      # 只讓那一家的五大市場明細顯示載入失敗
                log(f"[build] 警告：{fp.name} 讀不到，那一家的五大市場明細這次沒有：{e}")
        if five_text:
            prof_site = dict(prof_site, five_src={k: (f"data/five_{k}.json?v={hashlib.sha256(t.encode('utf-8')).hexdigest()[:10]}" if public
                                                      else f"#gfd-five-{k}") for k, t in five_text.items()})
    audit_site = None
    try:
        if AUDIT_SITE.exists():
            audit_site = json.loads(AUDIT_SITE.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 只讓稽核橫條顯示「還沒有稽核結果」
        log(f"[build] 警告：data/audit/site.json 讀不到，數字稽核橫條這次沒有資料：{e}")
    hfagg_site = None
    try:
        if HFAGG_SITE.exists():
            hfagg_site = json.loads(HFAGG_SITE.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 只讓 #hfagg 卡與「同類基金合計」顯示「資料暫時取不到」
        log(f"[build] 警告：data/hfagg/site.json 讀不到，對沖基金業整體這次沒有資料：{e}")
    infer_site = None
    try:
        if INFER_SITE.exists():
            infer_site = json.loads(INFER_SITE.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 只讓「推論」分頁顯示「還沒有資料」
        log(f"[build] 警告：data/infer/site.json 讀不到，推論分頁這次沒有資料：{e}")
    infer_tests_site = None
    try:
        if INFER_TESTS_SITE.exists():
            infer_tests_site = json.loads(INFER_TESTS_SITE.read_text(encoding="utf-8"))
    except (ValueError, OSError, UnicodeDecodeError) as e:      # 只讓推論分頁的兩張檢定卡顯示「資料暫時取不到」
        log(f"[build] 警告：data/infer/tests.json 讀不到，推論檢定這次沒有資料：{e}")
    case_tables = {}
    if public and case_site and case_site.get("tables"):
        # 公開版：事件研究的研究表每個事件一個檔（docs/data/casestudy_<事件>.json，點到才下載；放在 docs/data/ 第一層，deploy_pages.sh 才會一起推）；
        # 延後載入的那包（casestudy.json）只放清單＋預設事件
        dflt = case_site.get("default")
        case_tables = {k: _json(v) for k, v in case_site["tables"].items()}
        case_site = dict(case_site, tables={k: v for k, v in case_site["tables"].items() if k == dflt},
                         table_src={k: f"data/casestudy_{k}.json?v={hashlib.sha256(t.encode('utf-8')).hexdigest()[:10]}"
                                    for k, t in case_tables.items()})
    lazy = dict(cascade=analysis.get("cascade"), playbook=analysis.get("playbook"), scenario=analysis.get("scenario"), detail=detail_items,
                daily_latest=daily[0] if daily else None, daily=daily, news_events=news_site, news_history=news_hist, casestudy=case_site, inst13f=inst13f,
                policyflow=policy_site, twmarket=tw_site, cot=cot_site, profiles=prof_site, shorts=shorts_site, nport=nport_site, audit=audit_site,
                hfagg=hfagg_site, infer=infer_site, infer_tests=infer_tests_site, longview=long_site)
    lazy_text = {k: _json(v) for k, v in lazy.items()}
    if public:
        # 公開版：大塊資料各自一個檔，網址帶內容雜湊，內容沒變就沿用瀏覽器快取
        OUT_PUBLIC_DATA.mkdir(parents=True, exist_ok=True)
        lazy_src = {}
        for k, text in lazy_text.items():
            _write(OUT_PUBLIC_DATA / f"{k}.json", text)
            lazy_src[k] = f"data/{k}.json?v={hashlib.sha256(text.encode('utf-8')).hexdigest()[:10]}"
        for stale in OUT_PUBLIC_DATA.glob("*.json"):  # docs/data 是產物目錄：不再產出的舊檔不留著被部署出去
            if stale.stem not in LAZY_KEYS:
                stale.unlink()
        for k, text in case_tables.items():                   # 上面已經清掉不在 LAZY_KEYS 的舊檔（含已經沒有的事件），這裡重寫現有事件的
            _write(OUT_PUBLIC_DATA / f"casestudy_{k}.json", text)
        for k, text in hold_text.items():                     # 持股明細同樣在清舊檔之後寫
            _write(OUT_PUBLIC_DATA / f"holdings_{k}.json", text)
        for k, text in five_text.items():                     # 五大市場明細同樣在清舊檔之後寫
            _write(OUT_PUBLIC_DATA / f"five_{k}.json", text)
        # 預測帳本的四份 CSV、沙盤推演帳本的五份 CSV 與簡表 xlsx、每週 xlsx 原樣複製（位元組不動：試算表靠列位置對齊）；上面只清 *.json，不會動到這些檔
        weekly = sorted(FORECAST_WEEKLY.glob("forecast_*.xlsx")) if FORECAST_WEEKLY.exists() else []
        scen_dir = ROOT / "data" / "scenario"
        per_batch = sorted(p for p in scen_dir.iterdir() if SCENARIO_BATCH_RE.match(p.name)) if scen_dir.exists() else []
        for src in ([ROOT / "data" / "forecast" / n for n in FORECAST_CSVS] + [scen_dir / n for n in SCENARIO_CSVS + SCENARIO_SIMPLE]
                    + per_batch + weekly + [NEWS_DIR / n for n in NEWS_CSVS] + [ROOT / "data" / "xsection" / n for n in XSECTION_CSVS]
                    + [ROOT / "data" / "hedge_ledger" / n for n in HEDGE_CSVS] + [INST13F_DIR / n for n in INST13F_CSVS] + [AUDIT_CSV]):
            if src.exists():
                dest = OUT_PUBLIC_DATA / src.name
                tmp = dest.with_name(dest.name + ".tmp")
                shutil.copyfile(src, tmp)
                tmp.replace(dest)
        keep = {p.name for p in weekly}
        for stale in OUT_PUBLIC_DATA.glob("forecast_*.xlsx"):   # 來源已經沒有的週檔不留著被部署出去
            if stale.name not in keep:
                stale.unlink()
        keep_b = {p.name for p in per_batch}
        for stale in OUT_PUBLIC_DATA.iterdir():                 # 來源已經沒有的每批簡表也一樣（只清自己的命名樣式）
            if SCENARIO_BATCH_RE.match(stale.name) and stale.name not in keep_b:
                stale.unlink()
        lazy_tags = ""
    else:
        lazy_src = {k: f"#gfd-lazy-{k}" for k in LAZY_KEYS}
        # 本機版：同一個檔案裡另外的 JSON 區塊，開頁時瀏覽器只當文字收下，用到才解析
        lazy_tags = "".join('<script id="gfd-lazy-%s" type="application/json">%s</script>\n' % (k, lazy_text[k].replace("</", "<\\/"))
                            for k in LAZY_KEYS)
        lazy_tags += "".join('<script id="gfd-hold-%s" type="application/json">%s</script>\n' % (k, t.replace("</", "<\\/")) for k, t in hold_text.items())
        lazy_tags += "".join('<script id="gfd-five-%s" type="application/json">%s</script>\n' % (k, t.replace("</", "<\\/")) for k, t in five_text.items())
    core = {k: v for k, v in analysis.items() if k not in ("cascade", "playbook", "scenario")}
    # 報頭、報價跑馬燈、KPI 只用最新一天的收盤（不含走勢小圖）與重點則數；新聞列表在鉅亨每日分頁載入完整資料後才畫
    latest = dict(date=daily[0]["date"], quotes=[{k: v for k, v in q.items() if k != "spark"} for q in daily[0]["quotes"]],
                  highlights=sum(1 for n in daily[0]["news"] if n.get("highlight"))) if daily else None
    day_index = [dict(date=d["date"], highlights=sum(1 for n in d["news"] if n.get("highlight"))) for d in daily]
    payload = dict(built_at=dt.datetime.now(TPE).isoformat(timespec="seconds"), analysis=core, latest=latest, day_index=day_index,
                   sections=[dict(id=a, label=b) for a, b in C.SECTIONS],
                   detail=_detail_tail(detail_items), detail_fetched_at=detail.get("fetched_at"), public=public,
                   glossary=GL.payload(), faq=FQ.payload(), lazy=lazy_src,
                   run_status=dict(failed=list((run_status or {}).get("failed") or []), at=(run_status or {}).get("at")) if run_status else None)
    data = _json(payload).replace("</", "<\\/")
    js = "\n;\n".join(p.read_text(encoding="utf-8") for p in sorted((WEB / "js").glob("*.js")))

    body = nav_html((WEB / "template.html").read_text(encoding="utf-8"), log=log)
    for marker, content in (("/*__CSS__*/", (WEB / "app.css").read_text(encoding="utf-8")),
                            ("/*__JS__*/", js), ("/*__DATA__*/", data), ("<!--__LAZY__-->\n", lazy_tags)):
        if body.count(marker) != 1:
            raise SystemExit(f"template.html 的 {marker} 標記必須剛好出現一次")
        body = body.replace(marker, content, 1)

    full = ('<!doctype html>\n<html lang="zh-Hant">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n</head>\n<body>\n'
            + body + "\n</body>\n</html>\n")
    if public:
        from . import gate
        OUT_PUBLIC.parent.mkdir(parents=True, exist_ok=True)
        _write(OUT_PUBLIC, gate.wrap(full, gate.password()))
        extra = sum((OUT_PUBLIC_DATA / f"{k}.json").stat().st_size for k in LAZY_KEYS) / 1024
        extra += sum(len(t.encode("utf-8")) for t in hold_text.values()) / 1024
        extra += sum(len(t.encode("utf-8")) for t in five_text.values()) / 1024
        log(f"[build] 公開版 {OUT_PUBLIC}（{OUT_PUBLIC.stat().st_size / 1024:.0f} KB，前面有登入頁；新聞不含摘要；"
            f"用到才載入的 docs/data/ 另 {extra:.0f} KB）")
        return OUT_PUBLIC
    _write(OUT, full)
    _write(OUT_ARTIFACT, body)
    log(f"[build] {OUT}（{OUT.stat().st_size / 1024:.0f} KB，內嵌 {len(daily)} 天每日資料）")
    return OUT
