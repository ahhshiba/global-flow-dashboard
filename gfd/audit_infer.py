"""數字稽核 P：「推論」分頁的推論 1、3、4（data/infer/site.json，gfd/infer.py 產生），由獨立程式從上游資料重算後逐項比對（2026-11-28）。

獨立性：不呼叫 gfd/infer.py 的任何函式；只 import 它的常數＝登記內容（PREREG、ACTIONS、PRICES、LEAD、NOW、GRADE_RULES、POST_REG_CHANGES、
SIGN_*、CORR_GRADE_TABLE、TREND_SHARE、NOW_MIN_INST、FEW_INST、CORR_SHOW、PRICE_GRADE、SEED、DRAWS）。這些常數本身由「登記紀律」一項另查
（和登記 commit 的版本逐項比對，每個差異都要對到 POST_REG_CHANGES 的一條）。CFTC 原始檔用本稽核自己的讀取器（gfd/audit_cot.py），
價格的壞價修正照 casestudy 的規則常數自己再寫一次。

檢查清單（2026-11-28 事前寫死；先 commit 清單與容許誤差，再跑）：
  A 設定與登記
    A1 site.prereg／post_reg／grade_rules／actions 和程式常數逐條相同（json 正規化後完全相等）
    A2 登記紀律：git log 裡登記判準的 commit（6fb5757、3baa588）早於第一次產出結果的 commit（實作 dc19069）；
       登記 commit 的判準區（檔案開頭到「以下是實作」那一行）和現在逐項比對，每個差異（PREREG 鍵、新增或改值的常數）
       要對到 POST_REG_CHANGES 的某一條；對不到＝不符。實作區裡登記後才出現的判準常數（CORR_GRADE_TABLE、SIGN_RAW_P、FEW_INST、CORR_SHOW）同樣要對得到
  B 分段：moves.segs＝data/cot/site.json crisis 裡 group 為 crisis／correction 的段（依開始日排）；groups 的段數（危機 3、修正 13）
  C 推論 1「動作 × 事件」每一格（32 個動作 × 16 段＋5 個價格背景列）
    C1 市場合成（cot_equity／bond／fx／commodity）：頁面 a、b＝cot site long.weekly.pos 在 pre_rep／trough_rep（照抄）；d＝b−a；
       另從 CFTC 原始 zip 重算未四捨五入的市場合成 → |d − d_raw| ≤ 0.01（ends）；方向用 d_raw 重判，不同而 |d_raw| 離門檻 ≤ 0.01＝已揭露的差異（COT_ROUND_NOTE）
    C2 逐標的（cot_es…cot_wti）：頁面 d＝cot crisis[].insts[x].d；a、b 從 CFTC 原始 zip 依段的口徑（basis tff／long）重算淨部位占未平倉（不乘方向），
       |頁面 − 重算| ≤ 半個顯示單位（0.05）；方向依門檻重判
    C3 13F：每家每格的變化量自己從 profiles.json／holdings_*.json 算（年底點、持股 ≥ 10 檔、跨年主動買賣逐年相加、PUT÷(PUT＋CALL)）；
       多數規則、↑／↓／持平家數、ya／yb／yc、段後方向與家數
    C4 單一序列（波克夏、Form PF、聯準會）與 N-PORT：自己寫時點規則（段前＝開始日以前最後一筆；低點附近＝離低點最近、季 ≤ 62／年 ≤ 183 天、在段前之後；
       段後＝低點 + 84 天以後第一筆、而且在低點那一筆之後），a、b、da、db、d、d_post、dc、方向
    C5 價格背景：data/raw/daily_cascade.json 自己讀、自己套壞價規則，部位日那一週週五以前最後一個收盤；殖利率 bp、日圓取倒數
    C6 每格文字（txt、txt_post）照 ROUND_HALF_UP 自己格式化後逐字比
  D 每一列的彙總：同一筆讀數只算一次（共用）、n、↑／↓／持平／不一致段數、一致與否、方向、k/n、top、等級（自己照 GRADE_RULES 寫一次；價格＝背景）
  E 推論 1 整卡：資金動作數 32、危機組可比的動作數（n ≥ 2，頁面寫 17）、一致的個數、純運氣預期 Σ2×0.5^n、整卡等級
  F 修正組逐動作符號檢定：每列 n／up／k／方向、精確雙尾 p（math.comb）、BH（q＝0.10）判定、等級（CORR_GRADE_TABLE）、檢定數 m（頁面寫 22）、原始 p ≤ 0.10 個數；
    隨機翻轉對照：(a) 用登記種子與自己重寫的抽樣迴圈重現（numpy default_rng(SIGN_SEED).binomial 依動作順序）→ 成立數百分位、中位數、最大、
    原始 p ≤ 0.10 個數的第 95 百分位（numpy 預設的線性內插，自己寫）逐位元比；(b) 另一個種子獨立重做 2000 次，百分位 mcpct、第 95 百分位 mcint；卡片等級照規則重判
  G 「跌 50%／70%」：dd ≥ 45 的段、每列的值、範圍、方向是否相同、文字；dd ≥ 65 的段數＝0 時的回答
  H 推論 3：每個量每個高點：13F 每家高點前一年／後一年（自己算）、多數、先減幾家、後才減幾家、中位數讀數；序列讀數（高點以前最後一筆 vs 往前 N 期）；
    可得性：讀數日期都 ≤ 高點日；13F 高點前那個年底的申報期限（年底 + 45 天）≤ 高點日；「提前一期」重算（窗口往前一期）讀數要不同；
    隨機對照：可抽的讀數池自己建（離任何高點 26 週／2 季／1 年以外）、池大小；(a) numpy default_rng([SEED, 序號]).integers 重現百分位逐位元比；
    (b) 池的精確累積分布（不抽樣）的百分位 vs 頁面的 500 次抽樣，mcpct；平均百分位、分不分得開、等級、先離開、修正組計數（共用只算一次）；整卡
  I 推論 4：13F 合計自己加總（家數 ≥ 5 的年份）、每個指標的最新值與日期、自己歷史的百分位、和四個高點前參考日的比較（參考日以前最後一筆、距離上限）、
    走向（年底對年底上升年數、75% 規則、歷史最高／最低）、筆數與家數範圍
  J 規則產生的句子：推論 1 的事實句與推論句、跌 50% 的事實句、推論 3／4 的事實句、三個總表答案、每段圖的「看到什麼」——用自己的數字照同樣句型重組後逐字比
    每段部位圖的四條線：數列＝該市場窗口內的值；2026-12-07 加：每條線自己的日期＝該市場窗口內有值的那幾天、頂層 dates＝各線日期的聯集（排序）
  K 正負號：日圓期貨（CFTC 代碼 097741）的原始市場名稱是 JAPANESE YEN（淨多＝做多日圓）；美元指數（098662）在外匯市場合成裡方向是 −1（做多外幣為正）；
    N-PORT 與 Form PF 的匯市淨曝險正負號沒有出處＝待人工核對
  V 圖用資料 viz（2026-11-29 加；先 commit 清單再跑；沿用既有誤差：整數／日期／旗標 exact、照抄的浮點值 copy、相關與斜率等統計量 corr）
    V0 viz 以外的鍵：既有檢查照舊（等級、計數全部重算比對）；viz.version／changes＝程式 VIZ_VERSION／VIZ_CHANGES
    V1 overview_lead：可比的量數＝自己算的 n_comp；need＝「至少一半」＝⌈n_comp／2⌉
    V2 bh_need：每個有檢定的修正組動作，自己把它的 p 換成精確二項 2×P(X ≥ k) 後重跑自己的 BH，找最小 k（max(up, down)…n），沒有就是 null；p_all、m、alone＝q／m
    V3 event：5 個序列 × 每個高點：0 期（高點（含）以前最後一筆；季／年資料剛好在高點當天退一筆；離高點超過 now_stale_days＝null）、
       窗口內每一點的 t（週＝天數／7 四捨五入、季＝季序差、年＝年差）、日期、v、d＝v − 0 期、公布日與 public（公布規則用本檔 pub_fn）
    V4 lead_null：登記種子重現的 500 次抽樣排序後的第 5（int(0.05n)）／50（中位數）／95（int(0.95n)−1）百分位、最小、最大，逐位元比
    V5 now：每列迷你走勢的取點（週資料從最新一筆往回每 4 週一筆，其他全取）、n_full、lo、hi；各高點前讀數在整段歷史裡的百分位（≤ 的比例）
    V6 tests.scatter：組別＝登記清單裡的 leg_es（規格指定，並列出 H1 相關最大的是哪一組）；每期 (日期, Δpos, 報酬) 對稽核自己從 CFTC 原始 zip 與日線重建的序列；
       k＝−1、+1 的 n、起訖日、r（Pearson）、r²、最小平方斜率與截距自己算；r、n 另和 tests.json 的 H1／H2 比
    V7 tests.b_groups：每年 8 個產業依主動加碼（同值依原本順序）分前三／中二／後三的成員、各組平均相對報酬、整體平均、前三 > 後三的年數；窗口起點＝隔年 3 月第一個交易日；
       整個窗口提前一年重算要和頁面不同
    V8 tests.b_cases：每條線：主動加碼最多的機構／產業／年（自己找）、從加碼前一年底到窗口終點每 5 個交易日一點＋窗口起訖、每點的累積相對報酬、終點＝案例 rel、起點 0
    V9 VIZ_CHANGES 涵蓋：viz 裡每一種「新算的量」都要對到 VIZ_CHANGES 的某一項，對不到＝不符；「只是取樣或照抄既有的量」不需要列（清單：sparkline 取點、
       event 的 v 與公布旗標、scatter 的 r 與 n、overview_lead）；event 的 d（相對 0 期的變化，新的窗口長度 VIZ_EVENT_WIN）算新算的量
狀態：照 audit_core（通過／不符／待人工核對／無法驗證／已揭露的差異）；容許誤差寫在 audit_core 檔頭，不因結果調整。
"""
import bisect
import datetime as dt
import hashlib
import json
import math
import pathlib
import random
import subprocess
from decimal import Decimal, ROUND_HALF_UP

from . import audit_core as K
from . import infer as IF          # 只用常數（登記內容）；不呼叫任何函式

CAT = "infer"
TAB = "infer"
TECH = ("科技", "通訊與網路媒體")
DEF_CLASSES = ("bond", "cash", "commodity")
NP_FAMS = ("aqr", "man")
COMPOSITE = ("cot_equity", "cot_bond", "cot_fx", "cot_commodity")
INDEP_SEED = 20261128 + 1000003          # (b) 獨立重做用的種子（和登記的不同；事前寫死）


# ───────────────────────── 共用小工具（infertest 也用） ─────────────────────────
def hu(v, nd=1):
    """ROUND_HALF_UP 到 nd 位（從 repr 的十進位表示），四捨五入成 0 不帶負號；回傳 Decimal。"""
    if v is None:
        return None
    x = (Decimal(v) if isinstance(v, int) else Decimal(repr(float(v)))).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP)
    return abs(x) if x == 0 else x


def fm(v, nd=1, suf="", sign=False):
    x = hu(v, nd)
    if x is None:
        return "—"
    return (f"{x:+}" if sign else f"{x}") + suf


def day(iso):
    return dt.date(int(iso[:4]), int(iso[5:7]), int(iso[8:10]))


def ddays(a, b):
    return (day(b) - day(a)).days


def qend(q):
    y, k = int(q[:4]), int(q[-1])
    return {1: f"{y}-03-31", 2: f"{y}-06-30", 3: f"{y}-09-30", 4: f"{y}-12-31"}[k]


def qlab(d):
    return f"{d[:4]}Q{(int(d[5:7]) + 2) // 3}"


def fin(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def np_percentile(xs, q):
    """numpy.percentile 預設（linear）的公式自己寫一次。"""
    s = sorted(xs)
    h = (len(s) - 1) * q / 100.0
    lo = math.floor(h)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (h - lo) * (s[hi] - s[lo])


def binom2(k, n):
    """雙尾符號檢定：2 × P(X ≥ max(k, n−k))，上限 1（精確，math.comb）。"""
    if n <= 0:
        return None
    m = max(k, n - k)
    return min(1.0, 2 * sum(math.comb(n, j) for j in range(m, n + 1)) / 2 ** n)


def bh_sig(ps, q):
    """BH：每個 p（None 不算進 m）是否成立。"""
    idx = sorted((i for i, p in enumerate(ps) if p is not None), key=lambda i: (ps[i], i))
    m = len(idx)
    kmax = 0
    for r, i in enumerate(idx, 1):
        if ps[i] <= q * r / m:
            kmax = r
    ok = set(idx[:kmax])
    return [None if p is None else (i in ok) for i, p in enumerate(ps)]


def jnorm(o):
    return json.loads(json.dumps(o, ensure_ascii=False, default=repr))


def load_json(p):
    try:
        return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# 壞價修正：照 casestudy 的規則常數（SPIKE、SPIKE_NEAR、SPIKE_BAD、SPIKE_REAL）自己再寫一次
def despike(sym, dates, c):
    from . import casestudy as CSY          # 只用常數
    c = list(c)
    n = len(c)
    fixes = 0
    for i in range(1, n):
        a, b = c[i - 1], c[i]
        x = c[i + 1] if i + 1 < n else float("nan")
        key = (sym, dates[i])
        bad = key in CSY.SPIKE_BAD
        if not bad and key not in CSY.SPIKE_REAL and all(math.isfinite(v) and v > 0 for v in (a, b, x)):
            u, v = b / a - 1, x / b - 1
            bad = abs(u) >= CSY.SPIKE and abs(v) >= CSY.SPIKE and u * v < 0 and abs(x / a - 1) < CSY.SPIKE_NEAR
        if bad and math.isfinite(a):
            c[i] = a
            fixes += 1
    return c, fixes


def load_daily(raw, syms, extra=None, no_despike=("^TNX",)):
    """{代碼: (日期串列, 收盤串列（缺值 nan）)}、{代碼: 修正筆數}。extra＝另一個快取檔（infer_sectors.json）裡的代碼。"""
    raw = pathlib.Path(raw)
    ser = (load_json(raw / "daily_cascade.json") or {}).get("series") or {}
    ext = (load_json(raw / "infer_sectors.json") or {}).get("series") or {} if extra else {}
    out, fixes = {}, {}
    for s in syms:
        rec = ser.get(s) or (ext.get(s) if extra and s in extra else None)
        if not rec:
            continue
        c = [float(v) if v is not None else float("nan") for v in rec["closes"]]
        if s not in no_despike:
            c, fixes[s] = despike(s, rec["dates"], c)
        out[s] = (list(rec["dates"]), c)
    return out, fixes


def fri_close(P, tue):
    """部位日（週二）那一週的週五收盤：週二 + 3 天（含）以前最後一個有效收盤，而且晚於週二 − 7 天。"""
    if not P:
        return None
    ds, c = P
    lim = (day(tue) + dt.timedelta(days=3)).isoformat()
    j = bisect.bisect_right(ds, lim) - 1
    while j >= 0 and not (c[j] == c[j]):
        j -= 1
    return c[j] if j >= 0 and day(ds[j]) > day(tue) - dt.timedelta(days=7) else None


def px_move(prices, key, a, b):
    x, y = fri_close(prices.get(key), a), fri_close(prices.get(key), b)
    if x is None or y is None or not x or not y:
        return None, None, None
    if key == "us10y":
        return (y - x) * 100.0, x, y
    if key == "jpy":
        return 100.0 * (x / y - 1.0), x, y
    return 100.0 * (y / x - 1.0), x, y


def git_lines(root, *args):
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=30)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def prereg_block(text):
    """檔案開頭到「═══…實作」那一行之前＝判準區。"""
    out = []
    for ln in text.splitlines():
        if ln.startswith("# ═") and "實作" in ln:
            break
        out.append(ln)
    return "\n".join(out)


def block_consts(text):
    """執行判準區（只有常數與小函式），回傳大寫名稱 → 值（函式記成原始碼）。"""
    ns = {"__name__": "_audit_prereg"}
    exec(compile(text, "<prereg>", "exec"), ns)       # noqa: S102 - 自己 repo 的舊版判準區，只有常數與純函式
    out = {}
    src_lines = text.splitlines()
    for k, v in ns.items():
        if k.startswith("_") or k in ("decimal", "Decimal", "ROUND_HALF_UP", "main"):     # main：登記版的空殼（只丟「還沒有實作」）
            continue
        if callable(v) and getattr(v, "__module__", None) == "_audit_prereg":
            lo = v.__code__.co_firstlineno - 1
            body = [src_lines[lo]]
            for ln in src_lines[lo + 1:]:
                if ln and not ln.startswith((" ", "\t")):
                    break
                body.append(ln)
            out[k] = "\n".join(body).rstrip()
        elif k.isupper() or (k[0].isupper() and "_" in k):
            out[k] = v
    return out


def registration(book, cat, tab, root, path, reg_commits, impl_commit, post_reg, mapping, below=None, cur_text=None):
    """登記紀律：commit 順序、判準區逐項比對（每個差異要對到 mapping 裡的 POST_REG 條目）。
    mapping＝{名稱或 'PREREG.鍵': (POST_REG 第幾條（1 起）, 說明)}；below＝實作區裡登記後才出現、也要對得到的判準常數名稱。"""
    log = git_lines(root, "log", "--format=%H %h %cI %s", "--", path)
    if not log:
        book.unverifiable(cat, "登記紀律（git log）", None, "讀不到 git log（不是 git checkout？）", subject=path, tab=tab)
        return
    rows = [ln.split(" ", 3) for ln in log.strip().splitlines()]
    when = {h: t for _, h, t, _ in rows}
    for c in reg_commits + [impl_commit]:
        book.check(cat, "commit 存在於這個檔的歷史", c in when, True, subject=f"{path} {c}", period=when.get(c, ""), tab=tab)
    if all(c in when for c in reg_commits + [impl_commit]):
        last_reg = max(dt.datetime.fromisoformat(when[c]) for c in reg_commits)
        t_impl = dt.datetime.fromisoformat(when[impl_commit])
        book.check(cat, "登記判準的 commit 早於第一次產出結果的 commit", last_reg < t_impl, True, subject=path,
                   period=f"登記 {'、'.join(f'{c}（{when[c]}）' for c in reg_commits)}；結果 {impl_commit}（{when[impl_commit]}）", tab=tab,
                   note=f"相差 {(t_impl - last_reg).total_seconds() / 60:.1f} 分鐘；git 只能證明 commit 的先後，不能證明實作 commit 之前沒有在本機先跑過")
        oldest = rows[-1][1]
        book.check(cat, "這個檔最早的 commit 是登記 commit", oldest, reg_commits[0], subject=path, tab=tab)
    old = git_lines(root, "show", f"{reg_commits[-1]}:{path}")
    if old is None:
        book.unverifiable(cat, "登記版判準區", None, f"git show {reg_commits[-1]}:{path} 失敗", subject=path, tab=tab)
        return
    cur = cur_text if cur_text is not None else (pathlib.Path(root) / path).read_text(encoding="utf-8")
    A0, A1 = block_consts(prereg_block(old)), block_consts(prereg_block(cur))
    diffs = []
    for k in sorted(set(A0) | set(A1)):
        if k == "POST_REG_CHANGES":
            continue
        a, b = A0.get(k, "<沒有>"), A1.get(k, "<沒有>")
        if isinstance(a, dict) and isinstance(b, dict):
            for kk in sorted(set(a) | set(b)):
                if jnorm(a.get(kk, "<沒有>")) != jnorm(b.get(kk, "<沒有>")):
                    diffs.append(f"{k}.{kk}")
        elif jnorm(a) != jnorm(b) if not isinstance(a, str) or not isinstance(b, str) else a != b:
            diffs.append(k)
    for k in below or []:
        diffs.append(k)
    book.passed(cat, "登記版 vs 現在：判準區有差異的項目", "、".join(diffs) or "無", len(diffs), subject=f"{path}（{reg_commits[-1]} → 現在）", tab=tab,
                tol="只列出")
    for k in diffs:
        m = mapping.get(k)
        if m is None:
            book.failed(cat, "登記後的判準差異有揭露", k, "POST_REG_CHANGES 裡對不到", subject=path, tab=tab,
                        note=f"登記版：{str(A0.get(k.split('.')[0], '<沒有>'))[:120]}｜現在：{str(A1.get(k.split('.')[0], '<沒有>'))[:120]}")
            continue
        i, why = m
        if isinstance(i, str):               # 關鍵字：找含這段字的那一條（條目增加後位置會變）
            i = next((n + 1 for n, x in enumerate(post_reg) if i in x), -1)
        if i == 0:
            book.passed(cat, "登記後的判準差異有揭露", k, "不是判準（紀錄）", subject=path, tab=tab, note=why)
            continue
        ok = 1 <= i <= len(post_reg)
        (book.passed if ok else book.failed)(cat, "登記後的判準差異有揭露", k, f"POST_REG_CHANGES 第 {i} 條" if ok else "條目不存在", subject=path,
                                              tab=tab, note=why + (f"｜揭露原文：{post_reg[i - 1][:90]}…" if ok else ""))


# ───────────────────────── 上游資料（自己讀） ─────────────────────────
def load_up(data, year_now=None, raw_cot=True, log=print):
    data = pathlib.Path(data)
    up = dict(cot=load_json(data / "cot" / "site.json"), prof=load_json(data / "inst13f" / "profiles.json"),
              hf=load_json(data / "hfagg" / "site.json"), npt=load_json(data / "nport" / "site.json"), hold={})
    for f in sorted((data / "inst13f").glob("holdings_*.json")):
        j = load_json(f)
        if j:
            up["hold"][j.get("key") or f.stem[9:]] = j
    P, fx = load_daily(data / "raw", ("^GSPC", "^TNX", "DX-Y.NYB", "GC=F", "JPY=X"))
    up["px"] = {"spx": P.get("^GSPC"), "us10y": P.get("^TNX"), "dxy": P.get("DX-Y.NYB"), "gold": P.get("GC=F"), "jpy": P.get("JPY=X")}
    sp = P.get("^GSPC")
    up["trade_days"] = [d for d, v in zip(*sp) if v == v and v > 0] if sp else []
    up["brk_filed"] = brk_10k_filed(data / "raw" / "inst13f" / "submissions")
    up["raw"] = None
    cache = data / "raw" / "cot"
    if raw_cot and cache.exists() and any(cache.glob("*.zip")):
        from . import audit_cot as AC
        yn = year_now or dt.date.today().year
        rows_t, _ = AC.read_tff(cache, yn)
        rows_l = AC.read_legacy(cache, yn)
        dt_, St = AC.series_tff(rows_t)
        dl, Sl = AC.series_long(rows_l)
        _, posl = AC.composite(dl, Sl)
        up["raw"] = dict(tff=(dt_, St), long=(dl, Sl), comp_long=(dl, posl), cache=cache)
    return up


def brk_10k_filed(subs, cik="0001067983"):
    """波克夏 10-K 的申報日 {年度: 申報日}：快取的 SEC submissions（不連網），表格 10-K（不含 10-K/A）、reportDate 是 12-31，同一年度取最早。"""
    out = {}
    for f in sorted(pathlib.Path(subs).glob(f"CIK{cik}*.json")):
        d = load_json(f) or {}
        b = (d.get("filings") or {}).get("recent") if "filings" in d else d
        for i, form in enumerate((b or {}).get("form") or []):
            rep = (b.get("reportDate") or [""] * (i + 1))[i] or ""
            if form != "10-K" or len(rep) != 10 or rep[5:] != "12-31":
                continue
            y, fd = int(rep[:4]), b["filingDate"][i]
            if y not in out or fd < out[y]:
                out[y] = fd
    return out


def pub_fn(kind, up):
    """公布日規則（2026-11-28 規格，自己寫）：13F 年底＋45 天；Form PF 季末＋180 天；CFTC 部位日＋3 天（週五；停擺期間取清單結束日）；
    波克夏 10-K 申報日（沒有就年底＋60 天）。回傳 (函式, 是否用了替代規則的函式)。"""
    plus = lambda d, n: (day(d) + dt.timedelta(days=n)).isoformat()   # noqa: E731
    if kind == "f13":
        return (lambda d: plus(d, 45)), (lambda d: False)
    if kind == "pf":
        return (lambda d: plus(d, 180)), (lambda d: False)
    if kind == "cot":
        from . import cot as CO              # 只用常數（停擺清單）
        days = IF.COT_PUB_DAYS               # 設定：週二部位 → 當週週五公布

        def f(d):
            x = plus(d, days)
            for a, b, _ in CO.SHUTDOWNS:     # 部位日在停擺期間：最早可能的公布日＝清單記的結束日
                if a <= d <= b and b > x:
                    x = b
            return x
        return f, (lambda d: False)
    fl = up.get("brk_filed") or {}
    return (lambda d: fl.get(int(d[:4])) or plus(d, 60)), (lambda d: int(d[:4]) not in fl)


def f13_build(prof, hold):
    """每家：{年: rec}、latest。rec＝report, eq, n_pos, vs, tech_active, flow, tech_w, def_w, eq5, put, call。"""
    out = {}
    for I in (prof or {}).get("institutions") or []:
        k = I["key"]
        yrs = {}
        for y in I.get("years") or []:
            if y.get("not_q4"):
                continue
            dc = y.get("decomp") or {}
            sec = dc.get("sectors") or {}
            yrs[y["year"]] = dict(report=y["report"], eq=y.get("equity"), n_pos=y.get("n_pos"), vs=y.get("vs"),
                                  tech_active=(sum((sec.get(s) or {}).get("active", 0.0) for s in TECH) if sec else None) if dc else None,
                                  flow=dc.get("flow") if dc else None,
                                  tech_w=sum((y.get("sectors") or {}).get(s, 0.0) for s in TECH) if y.get("sectors") else None)
        lat_y = next((y for y in reversed(I.get("years") or []) if y.get("not_q4")), None)
        lat = None
        if lat_y is not None:
            lat = dict(report=lat_y["report"], eq=lat_y.get("equity"), n_pos=lat_y.get("n_pos"),
                       tech_w=sum((lat_y.get("sectors") or {}).get(s, 0.0) for s in TECH) if lat_y.get("sectors") else None, def_w=None, eq5=None, put=None, call=None)
        for s in ((I.get("five") or {}).get("f13") or {}).get("series") or []:
            w = s.get("w") or {}
            if not s.get("not_q4") and s["year"] in yrs:
                yrs[s["year"]].update(def_w=sum(w.get(c, 0.0) for c in DEF_CLASSES), eq5=s.get("eq"))
            elif s.get("not_q4") and lat is not None and s.get("report") == lat["report"]:
                lat.update(def_w=sum(w.get(c, 0.0) for c in DEF_CLASSES), eq5=s.get("eq"))
        for hy in ((hold or {}).get(k) or {}).get("years") or []:
            o = hy.get("opts") or {}
            put, call = (o.get("PUT") or {}).get("value") or 0, (o.get("CALL") or {}).get("value") or 0
            if not hy.get("not_q4") and hy["year"] in yrs:
                yrs[hy["year"]].update(put=put, call=call)
            elif hy.get("not_q4") and lat is not None and hy.get("report") == lat["report"]:
                lat.update(put=put, call=call)
        out[k] = dict(label=I["label"], years=yrs, latest=lat)
    return out


def f13_good(r):
    return r is not None and (r.get("n_pos") or 0) >= IF.PREREG["f13_min_pos"]


def f13_span(yrs, y0, y1, what):
    if y0 is None or y1 is None or y1 <= y0:
        return None
    a, b = yrs.get(y0), yrs.get(y1)
    if not f13_good(a) or not f13_good(b):
        return None
    if what == "value":
        return 100.0 * (b["eq"] / a["eq"] - 1.0) if a.get("eq") and b.get("eq") else None
    if what in ("flow", "tech"):
        tot = 0.0
        for y in range(y0 + 1, y1 + 1):
            r = yrs.get(y)
            if not f13_good(r) or r.get("vs") != y - 1 or not f13_good(yrs.get(y - 1)):
                return None
            v = r.get("flow") if what == "flow" else r.get("tech_active")
            if v is None:
                return None
            tot += v
        return 100.0 * tot / a["eq"] if what == "flow" else 100.0 * tot
    if what == "def":
        return 100.0 * (b["def_w"] - a["def_w"]) if a.get("def_w") is not None and b.get("def_w") is not None else None
    if what == "put":
        sa, sb = (a.get("put") or 0) + (a.get("call") or 0), (b.get("put") or 0) + (b.get("call") or 0)
        if not sa or not sb:
            return None
        return 100.0 * (b["put"] / sb - a["put"] / sa)
    raise ValueError(what)


def ser(freq, dates, vals):
    keep = [(d, float(v)) for d, v in zip(dates, vals) if fin(v)]
    return dict(freq=freq, dates=[d for d, _ in keep], vals=[v for _, v in keep])


def sources(up):
    """自己從上游檔整理的序列（和網站的序列定義相同：資料欄位、單位）。"""
    S = {}
    cot, prof, hf, npt = up["cot"], up["prof"], up["hf"], up["npt"]
    if cot and cot.get("long"):
        W = cot["long"]["weekly"]
        raw = up.get("raw")
        for m in ("equity", "bond", "fx", "commodity"):
            S[f"cot_rnd_{m}"] = ser("w", W["dates"], W["pos"][m])          # 網站檔兩位小數版（只拿來列「方向因為進位而不同」的格子）
            if raw:                                                          # 2026-11-28：自己從 CFTC 原始 zip 重算的市場合成（沒有進位）
                dl, posl = raw["comp_long"]
                S[f"cot_{m}"] = ser("w", dl, posl[m])
            else:                                                            # 沒有原始 zip（自我測試）：退回網站檔的 pos_raw／weekly.pos
                S[f"cot_{m}"] = ser("w", W["dates"], (cot["long"].get("pos_raw") or {}).get(m) or W["pos"][m])
        S["_cot_from_raw"] = bool(raw)
    if cot and cot.get("weekly"):
        W = cot["weekly"]
        for m in ("equity", "bond", "fx", "commodity"):
            S[f"cotz_{m}"] = ser("w", W["dates"], W["comp"][m])
    B = next((I for I in (prof or {}).get("institutions") or [] if I["key"] == "berkshire"), None)
    bs = ((B or {}).get("five") or {}).get("bs") or {}
    if bs.get("series"):
        S["brk_cash"] = ser("y", [f"{x['year']}-12-31" for x in bs["series"]],
                            [100.0 * ((x["pct"].get("cash") or 0.0) + (x["pct"].get("tbills") or 0.0)) for x in bs["series"]])
    if hf and hf.get("ok", True) and hf.get("dates"):
        ds = hf["dates"]
        M = {m["id"]: m for m in hf.get("markets") or []}
        if "equity" in M:
            S["pf_eq_long"], S["pf_eq_short"], S["pf_eq_net"] = (ser("q", ds, M["equity"][f]) for f in ("long", "short", "net"))
        if "bonds" in M:
            S["pf_bond_net"] = ser("q", ds, M["bonds"]["net"])
        if "fx" in M:
            S["pf_fx_net"] = ser("q", ds, M["fx"]["net"])
        if hf.get("cash"):
            S["pf_cash"] = ser("q", ds, hf["cash"]["long"])
        if hf.get("gne_pct"):
            S["pf_gne"] = ser("q", ds, hf["gne_pct"])
        F = hf.get("fed") or {}
        G = {g["id"]: g for g in F.get("groups") or []}
        for gid, sid in (("cash", "fed_cash"), ("treasury", "fed_treasury"), ("equity", "fed_equity")):
            if gid in G and F.get("dates"):
                S[sid] = ser("q", F["dates"], G[gid]["pct"])
    npf = {}
    for I in (npt or {}).get("institutions") or []:
        if I.get("key") not in NP_FAMS or not I.get("family"):
            continue
        for m in ("equity", "bond", "fx", "commodity"):
            vals = []
            for r in I["family"]:
                x = (r.get("markets") or {}).get(m) or {}
                vals.append(100.0 * ((x.get("long") or 0) - (x.get("short") or 0)) / r["nav"] if r.get("nav") else None)
            npf.setdefault(m, {})[I["key"]] = ser("q", [qend(r["q"]) for r in I["family"]], vals)
    S["nport"] = npf
    S["f13"] = f13_build(prof, up.get("hold"))
    return S


def points(S, seg, shift=0):
    """時點規則（PREREG.points，自己寫）；shift＝把段前那一筆往前移幾筆（「提前一期」的對照用）。"""
    ds, f = S["dates"], S["freq"]
    if not ds:
        return dict(pre=None, low=None, post=None)
    if f == "w":
        ix = {d: i for i, d in enumerate(ds)}
        aft = seg.get("after") or {}
        pre = ix.get(seg.get("pre_rep"))
        if pre is not None and shift:
            pre = pre - shift if pre - shift >= 0 else None
        return dict(pre=pre, low=ix.get(seg.get("trough_rep")), post=ix.get(aft.get("date")) if aft.get("weeks", 0) > 0 else None)
    pre = None
    for i, d in enumerate(ds):
        if d < seg["start"]:
            pre = i
    if pre is not None and shift:
        pre = pre - shift if pre - shift >= 0 else None
    tr = seg["trough_date"]
    tol = IF.PREREG["low_tol_days"][f]
    low = None
    if pre is not None:
        best = None
        for j, d in enumerate(ds):
            if j > pre and abs(ddays(tr, d)) <= tol and (best is None or abs(ddays(tr, d)) < best[0]):
                best = (abs(ddays(tr, d)), j)
        low = best[1] if best else None
    cut = (day(tr) + dt.timedelta(days=IF.PREREG["post_days"])).isoformat()
    post = next((j for j, d in enumerate(ds) if d >= cut), len(ds))
    if low is not None and post <= low:
        post = low + 1
    post = post if post < len(ds) and pre is not None else None
    return dict(pre=pre, low=low, post=post)


def f13_pts(seg, shift=0):
    ds = [f"{y}-12-31" for y in range(1990, 2031)]
    P = points(dict(freq="y", dates=ds), seg, shift)
    today = dt.date.today().isoformat()
    return {k: (int(ds[v][:4]) if v is not None and ds[v] <= today else None) for k, v in P.items()}


def dirn(d, thr):
    if d is None:
        return None
    return "持平" if abs(d) < thr else ("↑" if d > 0 else "↓")


def major(dirs):
    got = [d for d in dirs if d is not None]
    cnt = {k: sum(1 for d in got if d == k) for k in ("↑", "↓", "持平")}
    n = len(got)
    if not n:
        return None, cnt, 0
    for k in ("↑", "↓", "持平"):
        if cnt[k] * 2 > n:
            return k, cnt, n
    return "不一致", cnt, n


def unit_of(aid):
    if aid in ("f13_value", "f13_flow", "px_spx", "px_dxy", "px_gold", "px_jpy"):
        return "%"
    return "bp" if aid == "px_us10y" else "pp"


def fmt_d(unit, d):
    if d is None:
        return "—"
    if unit == "bp":
        return fm(d, 0, "bp", sign=True)
    if unit == "%":
        return fm(d, 1, "%", sign=True)
    return fm(d, 1, " 個百分點", sign=True)


def thr_of(key):
    return IF.PREREG["flat"][key]


# ───────────────────────── 推論 1：每一格自己算 ─────────────────────────
def cell_calc(S, up, seg, aid, kind, thr_key, shift=0):
    """一個動作在一段的格子（自己算）。回傳 dict(dir, d, a, b, da, db, d_post, dc, dir_post, …) 或 dict(dir=None)。"""
    thr = thr_of(thr_key)
    if kind == "cftc" and aid in COMPOSITE or kind in ("brk", "pf", "fed"):
        s = S.get(aid)
        if not s:
            return dict(dir=None)
        P = points(s, seg, shift)
        v = s["vals"]
        if P["pre"] is None or P["low"] is None:
            return dict(dir=None)
        out = dict(dir=dirn(v[P["low"]] - v[P["pre"]], thr), d=v[P["low"]] - v[P["pre"]], a=v[P["pre"]], b=v[P["low"]],
                   da=s["dates"][P["pre"]], db=s["dates"][P["low"]])
        if P["post"] is not None:
            out.update(d_post=v[P["post"]] - v[P["pre"]], dc=s["dates"][P["post"]], dir_post=dirn(v[P["post"]] - v[P["pre"]], thr))
        return out
    if kind == "cftc":
        va, vb = raw_npct(up, seg, aid[4:])
        if va is not None and vb is not None:                                # 自己從 CFTC 原始 zip 重算（沒有進位）
            return dict(dir=dirn(vb - va, thr), d=vb - va, a=va, b=vb, da=seg["pre_rep"], db=seg["trough_rep"], basis=seg.get("basis"))
        x = (seg.get("insts") or {}).get(aid[4:])
        if not x or x.get("d") is None:
            return dict(dir=None)
        return dict(dir=dirn(x["d"], thr), d=x["d"], a=x.get("a"), b=x.get("b"), da=seg["pre_rep"], db=seg["trough_rep"], basis=seg.get("basis"))
    if kind == "13f":
        P = f13_pts(seg, shift)
        what = {"f13_value": "value", "f13_flow": "flow", "f13_tech": "tech", "f13_def": "def", "f13_put": "put"}[aid]
        per = {k: f13_span(I["years"], P["pre"], P["low"], what) for k, I in S["f13"].items()}
        perp = {k: f13_span(I["years"], P["pre"], P["post"], what) for k, I in S["f13"].items()}
        dirs = {k: dirn(v, thr) for k, v in per.items()}
        md, cnt, n = major(list(dirs.values()))
        mp, cp, npst = major([dirn(v, thr) for v in perp.values()])
        return dict(dir=md, cnt=cnt, n_inst=n, per={k: v for k, v in per.items() if v is not None}, ya=P["pre"], yb=P["low"], yc=P["post"],
                    dir_post=mp, cnt_post=cp, n_post=npst)
    if kind == "nport":
        fams = (S.get("nport") or {}).get(aid[3:]) or {}
        per, perp, dd = {}, {}, {}
        for k, s in fams.items():
            P = points(s, seg, shift)
            v = s["vals"]
            per[k] = v[P["low"]] - v[P["pre"]] if P["pre"] is not None and P["low"] is not None else None
            perp[k] = v[P["post"]] - v[P["pre"]] if P["pre"] is not None and P["post"] is not None else None
            if per[k] is not None:
                dd[k] = [s["dates"][P["pre"]], s["dates"][P["low"]]]
        md, cnt, n = major([dirn(v, thr) for v in per.values()])
        return dict(dir=md, cnt=cnt, n_inst=n, per={k: v for k, v in per.items() if v is not None}, dates=dd,
                    dir_post=major([dirn(v, thr) for v in perp.values()])[0])
    raise ValueError(kind)


def raw_npct(up, seg, iid):
    """段前與低點那兩個部位日的淨部位占未平倉（原始值）：有原始 zip 用自己的讀取器；沒有（自我測試）用網站檔 raw_insts。"""
    raw = up.get("raw")
    if raw:
        key = "tff" if seg.get("basis") == "tff" else "long"
        dl, SS = raw[key]
        ix = raw.setdefault("ix_" + key, {d: i for i, d in enumerate(dl)})
        npct = (SS.get(iid) or {}).get("npct") or []
        ia, ib = ix.get(seg["pre_rep"]), ix.get(seg["trough_rep"])
        return (npct[ia] if ia is not None and ia < len(npct) else None), (npct[ib] if ib is not None and ib < len(npct) else None)
    x = (seg.get("raw_insts") or {}).get(iid)
    return (x["a"], x["b"]) if x else (None, None)


def price_calc(px, seg, pid, thr_key):
    key = pid[3:]
    d, a, b = px_move(px, key, seg["pre_rep"], seg["trough_rep"])
    out = dict(dir=dirn(d, thr_of(thr_key)), d=d, a=a, b=b, da=seg["pre_rep"], db=seg["trough_rep"])
    aft = seg.get("after") or {}
    if aft.get("weeks", 0) > 0:
        dp, _, _ = px_move(px, key, seg["pre_rep"], aft["date"])
        out.update(d_post=dp, dir_post=dirn(dp, thr_of(thr_key)), dc=aft["date"])
    return out


def cell_key(c):
    if not c or c.get("dir") is None:
        return None
    if "ya" in c:
        return ("y", c.get("ya"), c.get("yb"))
    if "dates" in c:
        return ("np", tuple(sorted((k, tuple(v)) for k, v in (c.get("dates") or {}).items())))
    return ("d", c.get("da"), c.get("db"))


def dedup(cells, ids):
    seen, out, shared = {}, [], {}
    for i in ids:
        k = cell_key(cells[i])
        if k is not None and k in seen:
            shared[i] = seen[k]
            out.append(None)
            continue
        if k is not None:
            seen[k] = i
        out.append((cells[i] or {}).get("dir"))
    return out, shared


def my_grade(n, ok, separable=None):
    """GRADE_RULES 自己寫一次（描述性的一致性最高只到「有一點跡象」）。"""
    if n is None or n < 2:
        return "資料不足"
    if not ok or separable is False:
        return "看不出來"
    return "有一點跡象"


def consistent(dirs):
    got = [d for d in dirs if d is not None]
    n = len(got)
    if n >= 2 and got[0] in ("↑", "↓") and all(c == got[0] for c in got):
        return True, got[0], n
    return False, None, n


def txt_cell(aid, c):
    if not c or c.get("dir") is None:
        return "沒資料"
    if "cnt" in c:
        k = c["cnt"]
        return f"{c['dir']}（↑{k['↑']}／↓{k['↓']}／持平{k['持平']}，共 {c['n_inst']} 家）"
    return f"{c['dir']} {fmt_d(unit_of(aid), c['d'])}"


def compute_moves(S, up, segs):
    rows = []
    for aid, kind, name, thr_key in IF.ACTIONS:
        rows.append(dict(id=aid, kind=kind, name=name, unit=unit_of(aid), cells={s["id"]: cell_calc(S, up, s, aid, kind, thr_key) for s in segs}))
    prow = [dict(id=pid, kind="price", name=nm, unit=unit_of(pid), cells={s["id"]: price_calc(up["px"], s, pid, tk) for s in segs}) for pid, nm, tk in IF.PRICES]
    groups = {g: [s["id"] for s in segs if s["group"] == g] for g in ("crisis", "correction")}
    for r in rows + prow:
        r["sum"], r["shared"] = {}, {}
        for g, ids in groups.items():
            dirs, sh = dedup(r["cells"], ids)
            r["shared"].update(sh)
            got = [d for d in dirs if d is not None]
            cnt = {k: sum(1 for d in got if d == k) for k in ("↑", "↓", "持平", "不一致")}
            ok, dd, n = consistent(dirs)
            top = "↑" if cnt["↑"] > cnt["↓"] else "↓" if cnt["↓"] > cnt["↑"] else "持平" if cnt["持平"] and not (cnt["↑"] or cnt["↓"]) else "平手"
            r["sum"][g] = dict(n=n, cnt=cnt, consistent=ok, dir=dd, n_seg=len(ids), kn=f"{max(cnt['↑'], cnt['↓'])}/{n}" if n else "0/0", top=top,
                               shared=[i for i in ids if i in sh], grade=IF.PRICE_GRADE if r["kind"] == "price" else my_grade(n, ok))
    ns = [r["sum"]["crisis"]["n"] for r in rows]
    n_cons = sum(1 for r in rows if r["sum"]["crisis"]["consistent"])
    n_comp = sum(1 for n in ns if n >= 2)
    exp = sum(2 * 0.5 ** n for n in ns if n >= 2)
    card = "資料不足" if n_comp < 1 else ("有一點跡象" if n_cons > exp else "看不出來")
    return dict(rows=rows, prices=prow, groups=groups, n_cons=n_cons, n_comp=n_comp, expect=exp, grade=card)


def sign_calc(rows, ids):
    T = []
    for r in rows:
        dirs, _ = dedup(r["cells"], ids)
        dirs = [d for d in dirs if d in ("↑", "↓")]
        up_ = sum(1 for d in dirs if d == "↑")
        n = len(dirs)
        T.append(dict(id=r["id"], n=n, up=up_, down=n - up_, k=max(up_, n - up_) if n else 0,
                      dir=("↑" if up_ > n - up_ else "↓" if n - up_ > up_ else "平手") if n else None,
                      p=binom2(up_, n) if n >= IF.SIGN_MIN_N else None))
    flags = bh_sig([x["p"] for x in T], IF.SIGN_Q)
    for x, f in zip(T, flags):
        x["bh"] = f
    return T


def sign_null_registered(T):
    """(a) 用登記種子重現：numpy default_rng(SIGN_SEED)，依動作順序、只對有檢定的動作抽 binomial(n, 0.5)。抽樣迴圈自己寫。"""
    import numpy as np
    rng = np.random.default_rng(IF.SIGN_SEED)
    null, raw = [], []
    for _ in range(IF.SIGN_DRAWS):
        ps = [None if x["p"] is None else binom2(int(rng.binomial(x["n"], 0.5)), x["n"]) for x in T]
        null.append(sum(1 for f in bh_sig(ps, IF.SIGN_Q) if f))
        raw.append(sum(1 for v in ps if v is not None and v <= IF.SIGN_RAW_P))
    return null, raw


def sign_null_indep(T, seed=INDEP_SEED):
    """(b) 獨立重做：Python random、每段一個銅板（不是 binomial 抽樣），同樣 2000 次。"""
    rng = random.Random(seed)
    null, raw = [], []
    for _ in range(IF.SIGN_DRAWS):
        ps = []
        for x in T:
            if x["p"] is None:
                ps.append(None)
                continue
            u = sum(1 for _k in range(x["n"]) if rng.random() < 0.5)
            ps.append(binom2(u, x["n"]))
        null.append(sum(1 for f in bh_sig(ps, IF.SIGN_Q) if f))
        raw.append(sum(1 for v in ps if v is not None and v <= IF.SIGN_RAW_P))
    return null, raw


def corr_grade(x, beats):
    if x["p"] is None:
        return "資料不足（2 段同向）" if x["n"] >= 2 and x["k"] == x["n"] else "資料不足"
    if x["bh"] and beats:
        return "站得住"
    return "有一點跡象" if x["p"] <= IF.SIGN_RAW_P else "看不出來"


def mid_pct(null, obs):
    return 100.0 * (sum(1 for v in null if v < obs) + 0.5 * sum(1 for v in null if v == obs)) / len(null)


# ───────────────────────── 推論 3 ─────────────────────────
def qshift(d, k):
    y, q = int(d[:4]), (int(d[5:7]) + 2) // 3
    t = y * 4 + (q - 1) + k
    return f"{t // 4}Q{t % 4 + 1}"


def reading(s, peak, back, shift=0, pub=None):
    """高點（含）以前最後一筆 vs 往前 back 筆（年資料：back 年前的年底；季資料：中間不能缺季）。shift＝整個窗口往前移幾筆；
    pub＝公布日函式（「只用高點前已公布的讀數」版本：終點往前退到公布日 ≤ 高點的那一筆）。"""
    ds, v = s["dates"], s["vals"]
    i = bisect.bisect_right(ds, peak) - 1
    if i < 0:
        return None, None, None
    if s["freq"] in ("y", "q") and ds[i] == peak:
        i -= 1
    i -= shift
    if pub is not None:
        while i >= 0 and pub(ds[i]) > peak:
            i -= 1
    if i < 0:
        return None, None, None
    if s["freq"] == "y":
        tgt = f"{int(ds[i][:4]) - back}-12-31"
        j = ds.index(tgt) if tgt in ds else None
    else:
        j = i - back if i - back >= 0 else None
        if j is not None and s["freq"] == "q" and qlab(ds[j]) != qshift(ds[i], -back):
            j = None
    if j is None:
        return None, None, None
    return v[i] - v[j], ds[j], ds[i]


def far(d, peaks, days):
    return all(abs(ddays(d, p)) > days for p in peaks)


def ye_before(peak):
    y = int(peak[:4])
    return y - 1 if peak[5:] != "12-31" else y


def compute_lead(S, segs_all, shift=0, up=None):
    segs = sorted([s for s in segs_all if s.get("peak_date")], key=lambda s: s["peak_date"])
    peaks = [dict(id=s["id"], group=s["group"], peak=s["peak_date"]) for s in segs]
    pdays = [p["peak"] for p in peaks]
    out = []
    for li, (lid, name, want) in enumerate(IF.LEAD):
        rows, rows_pub, pool = [], [], []
        if lid.startswith("l_f13"):
            what = {"l_f13_tech": "tech", "l_f13_def": "def", "l_f13_put": "put"}[lid]
            thr = thr_of("putshare_pp" if what == "put" else "share_pp")
            pubf, _ = pub_fn("f13", up or {})

            def f13row(p, y0, post_too):
                pre = {k: f13_span(I["years"], y0 - 1, y0, what) for k, I in S["f13"].items()}
                dpre = {k: dirn(v, thr) for k, v in pre.items() if v is not None}
                md, cnt, n = major(list(dpre.values()))
                r = dict(p, ya=y0 - 1, yb=y0, n=n, cnt=cnt, dir=md, stat=median([v for v in pre.values() if v is not None]),
                         first=sum(1 for k in dpre if dpre[k] == want), per={k: (pre[k], None) for k in pre if pre[k] is not None},
                         public_date=pubf(f"{y0}-12-31"), public_before_peak=pubf(f"{y0}-12-31") <= p["peak"], kind="f13")
                if post_too:
                    post = {k: f13_span(I["years"], y0, y0 + 1, what) for k, I in S["f13"].items()}
                    dpost = {k: dirn(v, thr) for k, v in post.items() if v is not None}
                    both = [k for k in dpre if k in dpost]
                    r.update(yc=y0 + 1, after_only=sum(1 for k in both if dpre[k] != want and dpost[k] == want),
                             neither=sum(1 for k in both if dpre[k] != want and dpost[k] != want), n_both=len(both),
                             per={k: (pre[k], post.get(k)) for k in pre if pre[k] is not None})
                return r
            for p in peaks:
                y0 = ye_before(p["peak"]) - shift
                rows.append(f13row(p, y0, True))
                y1 = y0
                while pubf(f"{y1}-12-31") > p["peak"]:
                    y1 -= 1
                rows_pub.append(f13row(p, y1, False))
            for y in sorted({y for I in S["f13"].values() for y in I["years"]}):
                if not far(f"{y}-12-31", pdays, 365):
                    continue
                vals = [v for v in (f13_span(I["years"], y - 1, y, what) for I in S["f13"].values()) if v is not None]
                if len(vals) >= 2:
                    pool.append(median(vals))
        else:
            if lid == "l_brk_cash":
                s, back, thr, gap, kind = S.get("brk_cash"), IF.PREREG["lead"]["brk_years"], thr_of("share_pp"), 365, "brk"
            elif lid in ("l_pf_eq_net", "l_pf_cash"):
                s, back, thr, gap, kind = S.get(lid[2:]), IF.PREREG["lead"]["pf_quarters"], thr_of("share_pp"), 183, "pf"
            else:
                s, back, thr, gap, kind = S.get("cot_equity"), IF.PREREG["lead"]["cot_weeks"][0 if lid == "l_cot13" else 1], thr_of("cftc_pp"), 26 * 7, "cot"
            pubf, fb = pub_fn(kind, up or {})
            for p in peaks:
                for lst, pv in ((rows, None), (rows_pub, pubf)):
                    d, a, b = reading(s, p["peak"], back, shift, pub=pv) if s else (None, None, None)
                    r = dict(p, d=d, da=a, db=b, dir=dirn(d, thr), stat=d, back=back, freq=(s or {}).get("freq"), kind=kind)
                    if b:
                        r.update(public_date=pubf(b), public_before_peak=pubf(b) <= p["peak"])
                        if kind == "brk":
                            r["pub_fallback"] = fb(b)
                    lst.append(r)
            if s:
                for dd in s["dates"]:
                    if not far(dd, pdays, gap):
                        continue
                    d, _, _ = reading(s, (day(dd) + dt.timedelta(days=1)).isoformat() if s["freq"] != "w" else dd, back)
                    if d is not None:
                        pool.append(d)
        out.append(dict(id=lid, name=name, want=want, rows=rows, rows_pub=rows_pub, pool=pool, li=li))
    return dict(peaks=peaks, measures=out)


def lead_null_registered(pool, li):
    """(a) 用登記種子重現：numpy default_rng([SEED, 序號]).integers(0, len(pool), DRAWS)。"""
    import numpy as np
    if not pool:
        return []
    idx = np.random.default_rng([IF.SEED, li]).integers(0, len(pool), size=IF.DRAWS)
    return [pool[int(i)] for i in idx]


def le_pct(null, x):
    if x is None or not null:
        return None
    return 100.0 * sum(1 for v in null if v <= x) / len(null)


def lead_grade(rows, want):
    cr = [r for r in rows if r["group"] == "crisis"]
    ok, dd, n = consistent([r["dir"] for r in cr])
    pc = [r["pct"] for r in cr if r.get("pct") is not None]
    mp = sum(pc) / len(pc) if pc else None
    lo, hi = IF.PREREG["separable"]
    sep = None if mp is None else (mp <= lo or mp >= hi)
    seen = {}
    for r in [r for r in rows if r["group"] == "correction"]:
        key = (r.get("ya"), r.get("yb"), r.get("da"), r.get("db"))
        if r["dir"] is not None and key in seen:
            r["shared_with"] = seen[key]
        elif r["dir"] is not None:
            seen[key] = r["id"]
    cd = [r["dir"] for r in rows if r["group"] == "correction" and r["dir"] is not None and not r.get("shared_with")]
    return dict(n_crisis=n, consistent=ok, dir=dd, mean_pct=mp, separable=sep, grade=my_grade(n, ok, sep), leave=(ok and dd == want),
                corr=dict(n=len(cd), leave=sum(1 for d in cd if d == want), other=sum(1 for d in cd if d != want)))


def card_of(G):
    comp = [g for g in G if g["n_crisis"] >= 2]
    good = [g for g in comp if g["grade"] == "有一點跡象" and g["leave"]]
    return len(comp), len(good), "資料不足" if len(comp) < 2 else ("有一點跡象" if len(good) * 2 >= len(comp) else "看不出來")


def lead_finish(L):
    for m in L["measures"]:
        null = lead_null_registered(m["pool"], m["li"])
        m["null_n"] = len(null)
        m["null"] = null
        for r in m["rows"] + m["rows_pub"]:
            r["pct"] = le_pct(null, r.get("stat"))
            r["pct_exact"] = le_pct(m["pool"], r.get("stat"))
        m.update(lead_grade(m["rows"], m["want"]))
        m["pub"] = lead_grade(m["rows_pub"], m["want"])
        have = [r for r in m["rows"] if r.get("dir") is not None]
        m["n_read"], m["n_public"] = len(have), sum(1 for r in have if r.get("public_before_peak"))
    L["n_comp"], L["n_good"], L["grade"] = card_of(L["measures"])
    L["n_comp_pub"], L["n_good_pub"], L["grade_pub"] = card_of([m["pub"] for m in L["measures"]])
    L["n_read"] = sum(m["n_read"] for m in L["measures"])
    L["n_public"] = sum(m["n_public"] for m in L["measures"])
    return L


# ───────────────────────── 推論 4 ─────────────────────────
def f13_total(f13):
    by = {}
    for k, I in f13.items():
        recs = [(r["report"], r) for r in I["years"].values()] + ([(I["latest"]["report"], I["latest"])] if I.get("latest") else [])
        for d, r in recs:
            if not f13_good(r) or not r.get("eq"):
                continue
            b = by.setdefault(d, dict(eq=0.0, tech=0.0, eq5=0.0, dfn=0.0, put=0.0, call=0.0, n=0, n_o=0))
            b["n"] += 1
            if r.get("tech_w") is not None:
                b["eq"] += r["eq"]
                b["tech"] += r["eq"] * r["tech_w"]
            if r.get("def_w") is not None and r.get("eq5"):
                b["eq5"] += r["eq5"]
                b["dfn"] += r["eq5"] * r["def_w"]
            if r.get("put") is not None:
                b["put"] += r.get("put") or 0
                b["call"] += r.get("call") or 0
                b["n_o"] += 1 if (r.get("put") or 0) + (r.get("call") or 0) > 0 else 0
    return {d: dict(tech=100.0 * b["tech"] / b["eq"] if b["eq"] else None, dfn=100.0 * b["dfn"] / b["eq5"] if b["eq5"] else None,
                    pc=b["put"] / b["call"] if b["call"] else None, n=b["n"], n_opt=b["n_o"]) for d, b in sorted(by.items())}


def now_series(S):
    out = {}
    agg = f13_total(S["f13"])
    for nid, _ in IF.NOW:
        key = nid[2:]
        if key.startswith("cot_"):
            out[nid] = dict(S.get("cotz_" + key[4:]) or {}, unit="z") if S.get("cotz_" + key[4:]) else None
        elif key in ("f13_tech", "f13_def", "f13_pc"):
            fld = {"f13_tech": "tech", "f13_def": "dfn", "f13_pc": "pc"}[key]
            nk = "n_opt" if fld == "pc" else "n"
            ds = [d for d in agg if agg[d][fld] is not None and agg[d][nk] >= IF.NOW_MIN_INST]
            out[nid] = dict(freq="y", dates=ds, vals=[agg[d][fld] for d in ds], ninst=[agg[d][nk] for d in ds], unit="倍" if fld == "pc" else "%")
        else:
            s = S.get(key)
            unit = "% 淨資產" if key.startswith("pf_") else "% 總資產" if key.startswith("fed_") else "%"
            out[nid] = dict(s, unit=unit) if s else None
    return out


def lvl(v, unit):
    if v is None:
        return "—"
    if unit == "z":
        return fm(v, 2)
    if unit == "倍":
        return fm(v, 2, " 倍")
    return fm(v, 1, "%")


def compute_now(S):
    SS = now_series(S)
    rows = []
    for nid, name in IF.NOW:
        s = SS.get(nid)
        if not s or not s["dates"]:
            rows.append(dict(id=nid, name=name, cur=None))
            continue
        i = len(s["dates"]) - 1
        cur, f = s["vals"][i], s["freq"]
        stale = IF.PREREG["now_stale_days"][f]
        refs = {}
        for rid, _rn, rday in IF.PREREG["now_refs"]:
            j = bisect.bisect_right(s["dates"], rday) - 1
            if j < 0 or ddays(s["dates"][j], rday) > stale:
                refs[rid] = None
                continue
            refs[rid] = dict(v=s["vals"][j], date=s["dates"][j], ninst=s["ninst"][j] if s.get("ninst") else None, d=cur - s["vals"][j],
                             cmp="現在較高" if cur > s["vals"][j] else "現在較低" if cur < s["vals"][j] else "一樣")
        ye = {}
        for d, v in zip(s["dates"], s["vals"]):
            ye[d[:4]] = v
        yv = list(ye.values())
        ups = sum(1 for a, b in zip(yv, yv[1:]) if b > a)
        nyy = max(0, len(yv) - 1)
        word = "大致逐年上升" if nyy and ups >= IF.TREND_SHARE * nyy else "大致逐年下降" if nyy and ups <= (1 - IF.TREND_SHARE) * nyy else "有升有降"
        top = "最新值是歷史最高" if cur >= max(s["vals"]) else "最新值是歷史最低" if cur <= min(s["vals"]) else ""
        lab0 = qlab(s["dates"][0]) if f == "q" else s["dates"][0][:4]
        trend = (f"{lab0} 以來這個指標{word}（年底對年底上升 {ups}/{nyy} 年；{lab0} {lvl(s['vals'][0], s['unit'])} → 最新 {lvl(cur, s['unit'])}）"
                 + (f"，{top}" if top else "") + "。")
        ni = s.get("ninst")
        hist = f"{s['dates'][0][:4]} 起 {len(s['vals'])} 筆" + (f"，每筆 {min(ni)}～{max(ni)} 家" if ni else "")
        rows.append(dict(id=nid, name=name, cur=cur, date=s["dates"][i], freq=f, unit=s["unit"], pct=100.0 * sum(1 for a in s["vals"] if a <= cur) / len(s["vals"]),
                         first=s["dates"][0], n_hist=len(s["vals"]), refs=refs, trend=trend, hist=hist, ninst=ni[i] if ni else None))
    compute_now.series = SS
    return rows


# ───────────────────────── 句子（自己的數字照同樣句型重組） ─────────────────────────
def seg_short(name):
    return name.split(" ", 1)[1] if " " in name else name


def sent_moves(M, segs, CT):
    sd = {s["id"]: s for s in segs}
    cr, co = M["groups"]["crisis"], M["groups"]["correction"]
    F = [f"危機組 {len(cr)} 段：{'、'.join(sd[i]['name'] for i in cr)}；修正組 {len(co)} 段。"]
    for r in M["prices"]:
        s = r["sum"]["crisis"]
        ds = [r["cells"][i].get("d") for i in cr if r["cells"][i].get("d") is not None]
        if s["n"]:
            F.append(f"價格（背景，不評等）{r['name']}：危機組 {s['n']} 段裡 ↑ {s['cnt']['↑']} 段、↓ {s['cnt']['↓']} 段、持平 {s['cnt']['持平']} 段"
                     + (f"（{fmt_d(r['unit'], min(ds))}～{fmt_d(r['unit'], max(ds))}）" if len(ds) >= 2 else "") + "。")
    cons = [r for r in M["rows"] if r["sum"]["crisis"]["consistent"]]
    F.append(f"資金動作 {len(M['rows'])} 個，危機組有 2 段以上可比的 {M['n_comp']} 個；其中每段方向都相同的 {M['n_cons']} 個"
             + ("：" + "、".join(f"{r['name']}（{r['sum']['crisis']['dir']} {r['sum']['crisis']['kn']}）" for r in cons) if cons else "") + "。")
    for r in M["rows"]:
        s = r["sum"]["correction"]
        top = max(s["cnt"]["↑"], s["cnt"]["↓"])
        if s["n"] >= 5 and top >= IF.CORR_SHOW * s["n"]:
            F.append(f"修正組：{r['name']} {s['n']} 段裡 {'↑' if s['cnt']['↑'] >= s['cnt']['↓'] else '↓'} {top} 段。")
    INF = [f"推論：危機組可比的 {M['n_comp']} 個動作裡 {M['n_cons']} 個三段（或兩段）同向；如果每段方向都是擲銅板，純運氣一致的個數約 {fm(M['expect'], 1)} 個。"
           f"等級：{M['grade']}（樣本：危機 {len(cr)} 段、修正 {len(co)} 段；比了 {M['n_comp']} 個動作）。"]
    INF.append(f"修正組（登記後新增的逐動作檢定）：{CT['text']}{CT['card_text']}等級：{CT['card_grade']}（樣本：修正 {len(co)} 段；比了 {CT['m']} 個動作）。")
    if M["grade"] != "有一點跡象":
        INF.append("所以「大跌時錢固定去哪裡」這個說法，這批資料撐不住；同向的那幾個也只有 2～3 段，不能當規律。")
    return F, INF


def ct_texts(CT, n_co):
    q, sd, dr, raw_p = IF.SIGN_Q, IF.SIGN_SEED, IF.SIGN_DRAWS, IF.SIGN_RAW_P
    text = (f"修正組 {n_co} 段、資金動作一共比了 {CT['m']} 個（同向次數 n ≥ {IF.SIGN_MIN_N} 才檢定）：雙尾符號檢定＋BH（q＝{q}）後成立 {CT['n_sig']} 個；"
            f"隨機翻轉方向 {dr} 次（種子 {sd}），成立個數的中位數 {fm(CT['null_med'], 0)}、最多 {CT['null_max']}，"
            f"實際的 {CT['n_sig']} 個落在第 {fm(CT['null_pct'], 0)} 百分位（平手算一半）；隨機至少一樣多的比例 {fm(CT['ge_pct'], 0)}%。")
    card_text = (f"修正組整體：原始 p ≤ {raw_p} 的動作 {CT['raw_obs']} 個；方向隨機翻轉對照（同樣 {CT['m']} 個動作、{dr} 次）的第 95 百分位是 "
                 f"{fm(CT['raw_p95'], 1)} 個，中位數 {fm(CT['raw_null_med'], 0)} 個；{'超過' if CT['card_grade'] == '有一點跡象' else '沒有超過'}，整體等級：{CT['card_grade']}。")
    return text, card_text


def sent_dd50(segs50, rows):
    F = [f"跌幅 ≥ {fm(IF.PREREG['dd50'], 0)}% 的段只有 {len(segs50)} 段：" + "、".join(f"{s['name']}（S&P 500 高點→低點 −{fm(s['dd'], 1)}%）" for s in segs50) + "。"]
    for r in rows:
        if r["multi"]:
            F.append(f"{r['name']}：" + "；".join(f"{seg_short(s['name'])} {r['cells'][s['id']]}" for s in segs50) + "。")
        elif r["n"]:
            F.append(f"{r['name']}：" + "、".join(f"{seg_short(s['name'])} {fmt_d(r['unit'], r['vals'][s['id']]) if r['vals'][s['id']] is not None else '沒資料'}" for s in segs50)
                     + (f"；範圍 {r['text']}" if r["n"] >= 2 else "") + "。")
    return F


def sent_lead(L, names):
    F = []
    for m in L["measures"]:
        cr = [r for r in m["rows"] if r["group"] == "crisis"]
        bits = []
        for r in cr:
            yr = r["peak"][:4]
            if m["id"].startswith("l_f13"):
                if not r["n"]:
                    bits.append(f"{yr} 高點沒資料")
                    continue
                verb = "減" if m["want"] == "↓" else "升"
                bits.append(f"{yr} 高點前一年{verb}的 {r['first']}/{r['n']} 家、高點後一年才{verb}的 {r['after_only']} 家（前後兩年都有資料的 {r['n_both']} 家）")
            else:
                bits.append(f"{yr} 高點 {fmt_d('pp', r['d'])}（{r['da']}→{r['db']}）" if r.get("d") is not None else f"{yr} 高點沒資料")
        pc = [f"{r['peak'][:4]} 第 {fm(r['pct'], 0)}" for r in cr if r.get("pct") is not None]
        F.append(f"{names[m['id']]}：" + "；".join(bits) + "。"
                 + (f"隨機對照百分位：{'、'.join(pc)}（可抽的讀數 {len(m['pool'])} 個，抽 {m['null_n']} 次）。" if pc else "")
                 + (f"修正組 {m['corr']['n']} 個高點裡往「先離開」方向的 {m['corr']['leave']} 個。" if m["corr"]["n"] else ""))
    n_co = sum(1 for p in L["peaks"] if p["group"] == "correction")
    INF = [f"推論：危機高點可比的 {L['n_comp']} 個量裡，{L['n_good']} 個三個（或兩個）危機高點前都往「先離開」方向、而且和隨機對照分得開。"
           f"等級：{L['grade']}（樣本：危機高點 3 個、修正 {n_co} 個；比了 {len(L['measures'])} 個量）。"]
    F.append(f"公布日：{L['pub_count_txt']}")
    INF.append(f"只用高點前已公布的讀數（登記後新增的版本）：可比的 {L['n_comp_pub']} 個量裡 {L['n_good_pub']} 個在危機高點前都往「先離開」方向、而且和隨機對照分得開。"
               f"等級：{L['grade_pub']}（樣本：危機高點 3 個；比了 {len(L['measures'])} 個量）。")
    return F, INF


def sent_now(rows):
    F = []
    for r in rows:
        if r.get("cur") is None:
            F.append(f"{r['name']}：沒資料。")
            continue
        few = "家有選擇權" if r["id"] == "n_f13_pc" else "家有資料"
        cmp = "；".join(f"比 {x['date']} {'高' if x['cmp'] == '現在較高' else '低' if x['cmp'] == '現在較低' else '一樣'}"
                       + (f"（那時只有 {x['ninst']} {few}）" if x.get("ninst") is not None and x["ninst"] < IF.FEW_INST else "") for x in r["refs"].values() if x)
        F.append(f"{r['name']}：{lvl(r['cur'], r['unit'])}（{r['date']}），在自己的歷史（{r['hist']}）第 {fm(r['pct'], 0)} 百分位" + (f"；{cmp}" if cmp else "") + "。" + r["trend"])
    return F


def summaries(M, CT, L, rows_now, dd50_n, dd70_ans):
    cr, co = M["groups"]["crisis"], M["groups"]["correction"]
    cons = [r for r in M["rows"] if r["sum"]["crisis"]["consistent"]]
    px = {r["id"]: r for r in M["prices"]}
    a1 = (f"看不出固定的去處：危機組可比的 {M['n_comp']} 個資金動作只有 {M['n_cons']} 個每段同向" + (f"（{'、'.join(r['name'] for r in cons)}）" if cons else "")
          + f"，純運氣約 {fm(M['expect'], 1)} 個。修正組逐動作符號檢定：比了 {CT['m']} 個，BH 校正後成立 {CT['n_sig']} 個，"
          f"原始 p ≤ 0.10 的 {CT['raw_obs']} 個（隨機第 95 百分位 {fm(CT['raw_p95'], 1)} 個），修正組整體{CT['card_grade']}。"
          f"價格（背景，不評等）：S&P 500 {px['px_spx']['sum']['crisis']['kn']} 段跌（危機段本來就是用它定義的）、10 年殖利率 {px['px_us10y']['sum']['crisis']['kn']} 段降。"
          f"跌 50%：只有 {dd50_n} 段可看；跌 70%：{dd70_ans}。") if M["grade"] != "有一點跡象" else f"危機組 {M['n_cons']} 個動作每段同向（純運氣約 {fm(M['expect'], 1)} 個）。"
    s1 = dict(question="股市大跌時，錢往哪裡移？（含跌 50%／70%）", answer=a1, grade=M["grade"], n=f"危機 {len(cr)} 段、修正 {len(co)} 段")
    n_co = sum(1 for p in L["peaks"] if p["group"] == "correction")
    s3 = dict(question="大跌之前，機構有沒有先動？",
              answer=((f"看不出「先知」：{L['n_comp']} 個可比的量裡 {L['n_good']} 個在危機高點前都先往撤退方向動、又和隨機日期分得開。"
                       if L["grade"] != "有一點跡象" else f"{L['n_good']}／{L['n_comp']} 個量在危機高點前先往撤退方向動。")
                      + f"只用高點前已公布的讀數：{L['n_comp_pub']} 個裡 {L['n_good_pub']} 個（{L['grade_pub']}）；"
                      f"{L['n_read']} 筆高點前讀數裡外人在高點前看得到的只有 {L['n_public']} 筆。"),
              grade=L["grade"], n=f"危機高點 3 個、修正 {n_co} 個")
    hi = [r for r in rows_now if r.get("pct") is not None and r["pct"] >= 90]
    lo = [r for r in rows_now if r.get("pct") is not None and r["pct"] <= 10]
    s4 = dict(question="現在在歷史的什麼位置？",
              answer=(f"{len(rows_now)} 個指標裡在自己歷史第 90 百分位以上的 {len(hi)} 個（{'、'.join(r['name'] for r in hi)}）"
                      + (f"、第 10 百分位以下的 {len(lo)} 個（{'、'.join(r['name'] for r in lo)}）" if lo else "") + "；百分位高不代表接下來會跌。"),
              grade=IF.PREREG["now_grade"], n=f"{sum(1 for r in rows_now if r.get('cur') is not None)} 個指標")
    return s1, s3, s4


# ───────────────────────── 比對 ─────────────────────────
SRCF = "data/infer/site.json"


def _chk(book):
    def C(item, page, calc, tol="exact", nd=None, subject="", period="", source=SRCF, note="", disclosed=False):
        return book.check(CAT, item, page, calc, tol=tol, nd=nd, subject=subject, period=period, source=source, note=note, tab=TAB, disclosed=disclosed)
    return C


def audit(book, site, up, root=None, log=print, registration_check=True):
    n0 = len(book.rows)
    C = _chk(book)
    # A1 設定
    C("prereg 和 gfd/infer.py 的 PREREG 相同", json.dumps(jnorm(site.get("prereg")), sort_keys=True, ensure_ascii=False),
      json.dumps(jnorm(IF.PREREG), sort_keys=True, ensure_ascii=False), subject="A1 判準")
    C("post_reg 條數", len(site.get("post_reg") or []), len(IF.POST_REG_CHANGES), subject="A1 登記後更動")
    for i, (a, b) in enumerate(zip(site.get("post_reg") or [], IF.POST_REG_CHANGES)):
        C("post_reg 逐條和程式 POST_REG_CHANGES 相同", a, b, subject=f"A1 登記後更動第 {i + 1} 條")
    C("grade_rules 和 GRADE_RULES 相同", jnorm(site.get("grade_rules")), [dict(grade=g, rule=t) for g, t in IF.GRADE_RULES], subject="A1 等級規則")
    M = site["moves"]
    C("動作清單和 ACTIONS 相同", jnorm(M.get("actions")), [dict(id=a, kind=k, name=n, thr_key=t) for a, k, n, t in IF.ACTIONS], subject="A1 動作清單")
    if registration_check and root is not None:
        registration(book, CAT, TAB, root, "gfd/infer.py", ["6fb5757", "3baa588"], "dc19069", IF.POST_REG_CHANGES, REG_MAP,
                     below=["CORR_GRADE_TABLE", "SIGN_RAW_P", "FEW_INST", "CORR_SHOW", "PUB_RULES", "PF_LAG_DAYS", "F13_LAG_DAYS", "BRK_FALLBACK_DAYS"])
        C("登記後更動「CFTC 改用原始值」有揭露", any("raw_insts" in x and "原始值" in x for x in IF.POST_REG_CHANGES), True, subject="A2 登記紀律")
    # B 分段
    cot = up["cot"] or {}
    segs = sorted([s for s in cot.get("crisis") or [] if s.get("group") in ("crisis", "correction")], key=lambda s: s["start"])
    meta = [dict(id=s["id"], name=s["name"], group=s["group"], dd=s["dd"], peak=s.get("peak_date"), start=s["start"], trough=s["trough_date"],
                 pre_rep=s["pre_rep"], trough_rep=s["trough_rep"], post_rep=(s.get("after") or {}).get("date"), basis=s.get("basis")) for s in segs]
    C("段的清單＝cot crisis 的危機＋修正段（依開始日）", json.dumps(jnorm(M["segs"]), ensure_ascii=False), json.dumps(jnorm(meta), ensure_ascii=False),
      subject="B 分段", source="data/cot/site.json crisis")
    S = sources(up)
    R = compute_moves(S, up, segs)
    C("危機組段數", len(M["groups"]["crisis"]), len(R["groups"]["crisis"]), subject="B 分段")
    C("修正組段數", len(M["groups"]["correction"]), len(R["groups"]["correction"]), subject="B 分段")
    C("危機組段 id", M["groups"]["crisis"], R["groups"]["crisis"], subject="B 分段")
    sd = {s["id"]: s for s in segs}
    # C 每一格
    pg = {r["id"]: r for r in M["rows"] + M["prices"]}
    raw = up.get("raw")
    for r in R["rows"] + R["prices"]:
        P = pg.get(r["id"])
        if P is None:
            book.failed(CAT, "動作列存在", None, r["id"], subject=f"C {r['id']}", tab=TAB)
            continue
        for sid, c in r["cells"].items():
            pc = P["cells"].get(sid) or {}
            sub = f"推論 1｜{r['name']}｜{sd[sid]['name']}"
            C("方向", pc.get("dir"), c.get("dir"), subject=sub, note=f"門檻 {P.get('thr')}")
            if c.get("dir") is None:
                C("格子文字（沒資料）", (P.get("txt") or {}).get(sid, "")[:3], "沒資料", subject=sub)
                continue
            if "cnt" in c:
                C("↑／↓／持平家數", jnorm(pc.get("cnt")), c["cnt"], subject=sub)
                C("有資料家數", pc.get("n_inst"), c["n_inst"], subject=sub)
                for k, v in c["per"].items():
                    C(f"每家變化量（{k}）", ((pc.get("per") or {}).get(k) or {}).get("d"), v, "copy", subject=sub)
                C("有資料的機構", sorted((pc.get("per") or {}).keys()), sorted(c["per"].keys()), subject=sub)
                if "ya" in c:
                    C("年底：段前／低點附近／段後", [pc.get("ya"), pc.get("yb"), pc.get("yc")], [c["ya"], c["yb"], c["yc"]], subject=sub)
                    C("段後方向與家數", [pc.get("dir_post"), jnorm(pc.get("cnt_post")), pc.get("n_post")], [c["dir_post"], c["cnt_post"], c["n_post"]], subject=sub)
                else:
                    C("各家日期", jnorm(pc.get("dates")), c["dates"], subject=sub)
                    C("段後方向", pc.get("dir_post"), c["dir_post"], subject=sub)
            else:
                tol = "copy"
                C("變化量 d", pc.get("d"), c["d"], tol, subject=sub)
                C("段前值 a", pc.get("a"), c.get("a"), tol, subject=sub)
                C("低點附近值 b", pc.get("b"), c.get("b"), tol, subject=sub)
                C("段前日／低點日", [pc.get("da"), pc.get("db")], [c.get("da"), c.get("db")], subject=sub)
                if "d_post" in c or "d_post" in pc:
                    C("段後變化量", pc.get("d_post"), c.get("d_post"), tol, subject=sub)
                    C("段後日與方向", [pc.get("dc"), pc.get("dir_post")], [c.get("dc"), c.get("dir_post")], subject=sub)
                if r["kind"] in ("brk", "pf", "fed"):
                    C("可得性：段前那一筆早於段開始日", pc.get("da", "") < sd[sid]["start"], True, subject=sub, period=f"{pc.get('da')} < {sd[sid]['start']}")
            C("格子文字", (P.get("txt") or {}).get(sid), txt_cell(r["id"], c), subject=sub)
            if c.get("dir_post"):
                C("段後格子文字", (P.get("txt_post") or {}).get(sid), c["dir_post"] + (f" {fmt_d(r['unit'], c['d_post'])}" if c.get("d_post") is not None else ""), subject=sub)
            if r["kind"] == "cftc":
                rawp = pc.get("raw")
                if r["id"] not in COMPOSITE and rawp is not True:
                    book.failed(CAT, "逐標的格子用原始值判方向（raw＝True）", rawp, True, subject=sub, tab=TAB, note="2026-11-28 規格：逐標的列改讀 crisis[].raw_insts")
                if not S.get("_cot_from_raw"):
                    book.unverifiable(CAT, "CFTC 格子從原始 zip 重算", c.get("d"), "沒有 data/raw/cot 的原始 zip，稽核退回網站檔的原始值欄位", subject=sub, tab=TAB)
        # D 列彙總
        for g in ("crisis", "correction"):
            ps, ms = (P.get("sum") or {}).get(g) or {}, r["sum"][g]
            sub = f"推論 1｜{r['name']}｜{'危機組' if g == 'crisis' else '修正組'}"
            for k in ("n", "consistent", "dir", "n_seg", "kn", "top", "grade"):
                C(f"彙總 {k}", ps.get(k), ms[k], subject=sub)
            C("彙總 ↑／↓／持平／不一致", jnorm(ps.get("cnt")), ms["cnt"], subject=sub)
            C("共用同一筆讀數的段", ps.get("shared"), ms["shared"], subject=sub)
        for sid, w in r["shared"].items():
            C("共用同一筆：shared_with", (P["cells"].get(sid) or {}).get("shared_with"), w, subject=f"推論 1｜{r['name']}｜{sd[sid]['name']}")
    cftc_raw_checks(book, up, S, R, M, segs)
    # E 整卡
    C("資金動作數", len(M["rows"]), len(IF.ACTIONS), subject="E 推論 1 整卡")
    C("危機組可比的動作數（多重比較的分母）", M["n_comp"], R["n_comp"], subject="E 推論 1 整卡", note="頁面常駐寫的數字；自己數 n ≥ 2 的資金動作")
    C("每段同向的動作數", M["n_cons"], R["n_cons"], subject="E 推論 1 整卡")
    C("純運氣預期 Σ2×0.5^n", M["expect"], R["expect"], "corr", subject="E 推論 1 整卡")
    C("整卡等級", M["grade"], R["grade"], subject="E 推論 1 整卡")
    # F 修正組符號檢定
    CT = M["corr_test"]
    T = sign_calc(R["rows"], R["groups"]["correction"])
    pct_ = {x["id"]: x for x in CT["rows"]}
    m_ = sum(1 for x in T if x["p"] is not None)
    obs = sum(1 for x in T if x["bh"])
    raw_obs = sum(1 for x in T if x["p"] is not None and x["p"] <= IF.SIGN_RAW_P)
    C("檢定數 m（多重比較的分母）", CT["m"], m_, subject="F 修正組符號檢定", note="自己數 n ≥ 3 的動作")
    C("BH 後成立數", CT["n_sig"], obs, subject="F 修正組符號檢定")
    C("原始 p ≤ 0.10 個數", CT["raw_obs"], raw_obs, subject="F 修正組符號檢定")
    null, nraw = sign_null_registered(T)
    pct_obs = mid_pct(null, obs)
    beats = obs > 0 and pct_obs >= IF.SIGN_BEAT_PCT
    rp95 = np_percentile(nraw, 95)
    C("隨機翻轉：成立數百分位（登記種子重現）", CT["null_pct"], pct_obs, "corr", subject="F 修正組符號檢定", note="逐位元重現（numpy default_rng(20261128).binomial，抽樣迴圈自己寫）")
    C("隨機翻轉：成立數中位數、最大（登記種子重現）", [CT["null_med"], CT["null_max"]], [median(null), max(null)], subject="F 修正組符號檢定", note="逐位元重現")
    C("隨機翻轉：原始 p ≤ 0.10 個數的第 95 百分位（登記種子重現）", CT["raw_p95"], rp95, "corr", subject="F 修正組符號檢定", note="逐位元重現（numpy 線性內插自己寫）")
    C("隨機翻轉：原始 p ≤ 0.10 個數的中位數（登記種子重現）", CT["raw_null_med"], median(nraw), "corr", subject="F 修正組符號檢定", note="逐位元重現")
    C("勝過隨機（成立數 > 0 且 ≥ 第 95）", CT["beats"], beats, subject="F 修正組符號檢定")
    card = "有一點跡象" if raw_obs > rp95 else "看不出來"
    C("修正組卡片等級（原始 p ≤ 0.10 個數 > 隨機第 95 百分位）", CT["card_grade"], card, subject="F 修正組符號檢定")
    null_b, raw_b = sign_null_indep(T)
    C("隨機翻轉：成立數百分位（獨立種子重做）", CT["null_pct"], mid_pct(null_b, obs), "mcpct", nd=IF.SIGN_DRAWS, subject="F 修正組符號檢定",
      note=f"統計一致：Python random 逐段擲銅板、種子 {INDEP_SEED}")
    rb95 = np_percentile(raw_b, 95)
    C("隨機翻轉：原始 p ≤ 0.10 個數的第 95 百分位（獨立種子重做）", CT["raw_p95"], rb95, "mcint", subject="F 修正組符號檢定",
      note=f"統計一致；獨立重做時卡片等級＝{'有一點跡象' if raw_obs > rb95 else '看不出來'}（頁面 {CT['card_grade']}）")
    for x in T:
        y = pct_.get(x["id"]) or {}
        sub = f"推論 1 符號檢定｜{x['id']}"
        C("n／↑／↓／k／方向", [y.get("n"), y.get("up"), y.get("down"), y.get("k"), y.get("dir")], [x["n"], x["up"], x["down"], x["k"], x["dir"]], subject=sub)
        C("雙尾精確 p", y.get("p"), x["p"], "corr", subject=sub)
        C("BH 判定", y.get("bh"), x["bh"], subject=sub)
        C("等級（CORR_GRADE_TABLE）", y.get("grade"), corr_grade(x, beats), subject=sub)
        C("p 文字、k/n 文字", [y.get("p_txt"), y.get("kn")], [fm(x["p"], 3) if x["p"] is not None else "—", f"{x['k']}/{x['n']}（{x['dir']}）" if x["n"] else "0/0"], subject=sub)
    CTm = dict(m=m_, n_sig=obs, null_med=median(null), null_max=max(null), null_pct=pct_obs, ge_pct=100.0 * sum(1 for v in null if v >= obs) / len(null),
               raw_obs=raw_obs, raw_p95=rp95, raw_null_med=median(nraw), card_grade=card)
    t1, t2 = ct_texts(CTm, len(R["groups"]["correction"]))
    C("符號檢定說明句", CT["text"], t1, subject="J 句子")
    C("修正組卡片說明句", CT["card_text"], t2, subject="J 句子")
    # G 跌 50%／70%
    big = [s for s in segs if (s.get("dd") or 0) >= IF.PREREG["dd50"]]
    huge = [s for s in segs if (s.get("dd") or 0) >= IF.PREREG["dd70"]]
    D50 = M["dd50"]
    C("跌幅 ≥ 45% 的段", [s["id"] for s in D50["segs"]], [s["id"] for s in big], subject="G 跌 50%")
    C("跌幅 ≥ 65% 的段數", M["dd70"]["n"], len(huge), subject="G 跌 70%")
    if not huge:
        C("沒有樣本時的回答", M["dd70"].get("answer"), "沒有樣本，無法推論", subject="G 跌 70%")
    rows50 = []
    for r in R["rows"] + R["prices"]:
        dirs = [r["cells"][s["id"]].get("dir") for s in big]
        if not any(d is not None for d in dirs):
            continue
        if r["kind"] in ("13f", "nport"):
            rows50.append(dict(id=r["id"], name=r["name"], multi=True, cells={s["id"]: txt_cell(r["id"], r["cells"][s["id"]]) for s in big}, n=sum(1 for d in dirs if d)))
            continue
        vals = {s["id"]: r["cells"][s["id"]].get("d") for s in big}
        got = [v for v in vals.values() if v is not None]
        rows50.append(dict(id=r["id"], name=r["name"], unit=r["unit"], multi=False, vals=vals, lo=min(got) if got else None, hi=max(got) if got else None, n=len(got),
                           dirs=dirs, same=len(got) >= 2 and len(set(d for d in dirs if d)) == 1,
                           text=(f"{fmt_d(r['unit'], min(got))}～{fmt_d(r['unit'], max(got))}" if len(got) >= 2 else fmt_d(r["unit"], got[0]) if got else "沒資料")))
    C("跌 50% 列出的列", [x["id"] for x in D50["rows"]], [x["id"] for x in rows50], subject="G 跌 50%")
    p50 = {x["id"]: x for x in D50["rows"]}
    for x in rows50:
        y = p50.get(x["id"]) or {}
        sub = f"跌 50%｜{x['name']}"
        if x["multi"]:
            C("每段文字", y.get("cells"), x["cells"], subject=sub)
        else:
            C("最小、最大", [y.get("lo"), y.get("hi")], [x["lo"], x["hi"]], subject=sub)
            C("段數、方向、是否同向", [y.get("n"), y.get("dirs"), y.get("same")], [x["n"], x["dirs"], x["same"]], subject=sub)
            C("範圍文字", y.get("text"), x["text"], subject=sub)
    F50 = sent_dd50([dict(id=s["id"], name=s["name"], dd=s["dd"]) for s in big], rows50)
    for i, (a, b) in enumerate(zip(M["dd50_facts"], F50)):
        C("跌 50% 事實句", a, b, subject=f"J 句子｜跌 50% 第 {i + 1} 句")
    C("跌 50% 事實句句數", len(M["dd50_facts"]), len(F50), subject="J 句子")
    # J 推論 1 句子
    CTm["text"], CTm["card_text"] = t1, t2
    F1, I1 = sent_moves(R, meta, CTm)
    for nm_, pa, ca in (("事實句", M["facts"], F1), ("推論句", M["infer"], I1)):
        C(f"推論 1 {nm_}句數", len(pa), len(ca), subject="J 句子")
        for i, (a, b) in enumerate(zip(pa, ca)):
            C(f"推論 1 {nm_}", a, b, subject=f"J 句子｜推論 1 {nm_}第 {i + 1} 句")
    # H 推論 3
    L = lead_finish(compute_lead(S, cot.get("crisis") or [], up=up))
    Lp = site["lead"]
    C("高點清單", [(p["id"], p["peak"]) for p in Lp["peaks"]], [(p["id"], p["peak"]) for p in L["peaks"]], subject="H 推論 3")
    names = {m["id"]: m["name"] for m in Lp["measures"]}
    Ls = lead_finish(compute_lead(S, cot.get("crisis") or [], shift=1, up=up))
    scope = bool(Lp.get("scope"))
    C("卡片常駐說明「機構自己有沒有先動 vs 外人看不看得到」（lead.scope，28-infer.js 畫在點開以外）", scope, True, subject="H 推論 3 可得性")
    for m, mp in zip(L["measures"], Lp["measures"]):
        sub0 = f"推論 3｜{m['name']}"
        C("量的 id", mp["id"], m["id"], subject=sub0)
        C("可抽的讀數個數", mp["n_pool"], len(m["pool"]), subject=sub0)
        C("抽樣次數", mp["n_null"], m["null_n"], subject=sub0)
        for ver, rows, prow in (("原版本", m["rows"], mp["rows"]), ("只用已公布", m["rows_pub"], mp.get("rows_pub") or [])):
            C(f"{ver}：列數", len(prow), len(rows), subject=sub0)
            for r, rp in zip(rows, prow):
                lead_row(C, book, m, r, rp, f"{sub0}｜{ver}｜{r['id']}（高點 {r['peak']}）", ver, scope)
        for ver, G, Gp in (("原版本", m, mp), ("只用已公布", m["pub"], mp.get("pub") or {})):
            for k in ("n_crisis", "consistent", "dir", "separable", "grade", "leave"):
                C(f"{ver}：整列 {k}", Gp.get(k), G[k], subject=sub0)
            C(f"{ver}：危機高點平均百分位", Gp.get("mean_pct"), G["mean_pct"], "corr", subject=sub0)
            C(f"{ver}：修正組 可比／先離開／其他", jnorm(Gp.get("corr")), G["corr"], subject=sub0)
        C("高點前讀數筆數、其中高點前已公布", [mp.get("n_read"), mp.get("n_public")], [m["n_read"], m["n_public"]], subject=sub0)
        sm = next(x for x in Ls["measures"] if x["id"] == m["id"])
        a0 = [r.get("stat") for r in m["rows"] if r["group"] == "crisis"]
        a1 = [r.get("stat") for r in sm["rows"] if r["group"] == "crisis"]
        same = all((x is None and y is None) or (x is not None and y is not None and abs(x - y) < 1e-9) for x, y in zip(a0, a1))
        (book.failed if same else book.passed)(CAT, "「提前一期」重算：危機高點讀數和頁面不同（窗口位置真的被用到）", json.dumps([None if v is None else round(v, 4) for v in a0]),
                                                json.dumps([None if v is None else round(v, 4) for v in a1]), subject=sub0, tab=TAB, tol="至少一個不同")
    for k in ("n_comp", "n_good", "grade", "n_comp_pub", "n_good_pub", "grade_pub", "n_read", "n_public"):
        C(f"整卡 {k}", Lp.get(k), L[k], subject="H 推論 3 整卡", note="n_read／n_public＝高點前讀數總筆數／其中高點前已公布" if k.startswith("n_re") or k == "n_public" else "")
    C("CFTC 公布日延遲設定（週二部位 → 當週週五）", IF.COT_PUB_DAYS, 3, subject="H 推論 3 可得性｜CFTC", source="gfd/infer.py COT_PUB_DAYS（設定）")
    by = {}
    for m in L["measures"]:
        k = "13F" if m["id"].startswith("l_f13") else "波克夏" if m["id"] == "l_brk_cash" else "Form PF" if m["id"].startswith("l_pf") else "CFTC"
        a_ = by.setdefault(k, [0, 0])
        a_[0] += m["n_public"]
        a_[1] += m["n_read"]
    C("各來源：高點前已公布／高點前讀數", jnorm(Lp.get("pub_by")), jnorm(by), subject="H 推論 3 整卡")
    L["pub_count_txt"] = (f"{L['n_read']} 筆高點前讀數裡，高點前外人看得到（已公布）的有 {L['n_public']} 筆："
                          + "、".join(f"{k} {x}/{y}" for k, (x, y) in by.items()) + "。")
    C("公布筆數說明句", Lp.get("pub_count_txt"), L["pub_count_txt"], subject="J 句子")
    F3, I3 = sent_lead(L, names)
    for nm_, pa, ca in (("事實句", Lp["facts"], F3), ("推論句", Lp["infer"], I3)):
        C(f"推論 3 {nm_}句數", len(pa), len(ca), subject="J 句子")
        for i, (a, b) in enumerate(zip(pa, ca)):
            C(f"推論 3 {nm_}", a, b, subject=f"J 句子｜推論 3 {nm_}第 {i + 1} 句")
    # I 推論 4
    N = compute_now(S)
    Np = {r["id"]: r for r in site["now"]["rows"]}
    for r in N:
        rp = Np.get(r["id"]) or {}
        sub = f"推論 4｜{r['name']}"
        if r.get("cur") is None:
            C("沒資料", rp.get("cur"), None, subject=sub)
            continue
        C("最新值", rp.get("cur"), r["cur"], "copy", subject=sub)
        C("最新日期、頻率、單位", [rp.get("date"), rp.get("freq"), rp.get("unit")], [r["date"], r["freq"], r["unit"]], subject=sub)
        C("自己歷史的百分位", rp.get("pct"), r["pct"], "corr", subject=sub)
        C("歷史起點、筆數、家數", [rp.get("first"), rp.get("n_hist"), rp.get("ninst")], [r["first"], r["n_hist"], r["ninst"]], subject=sub)
        C("走向句", rp.get("trend"), r["trend"], subject=sub)
        C("歷史說明", rp.get("hist"), r["hist"], subject=sub)
        C("現在值文字、百分位文字", [rp.get("cur_txt"), rp.get("pct_txt")], [lvl(r["cur"], r["unit"]), f"第 {fm(r['pct'], 0)}"], subject=sub)
        for rid, x in r["refs"].items():
            y = (rp.get("refs") or {}).get(rid)
            subr = f"{sub}｜和 {rid} 高點前比"
            if x is None:
                C("沒有可比的讀數", y, None, subject=subr)
                continue
            C("參考讀數、日期、比較", [(y or {}).get("v"), (y or {}).get("date"), (y or {}).get("cmp"), (y or {}).get("ninst")], [x["v"], x["date"], x["cmp"], x["ninst"]], subject=subr)
            C("差", (y or {}).get("d"), x["d"], "copy", subject=subr)
            C("可得性：參考讀數日期 ≤ 參考日", x["date"] <= dict((a, c) for a, _b, c in IF.PREREG["now_refs"])[rid], True, subject=subr)
            few = "家有選擇權" if r["id"] == "n_f13_pc" else "家有資料"
            C("參考格文字", (y or {}).get("txt"), f"{lvl(x['v'], r['unit'])}（{x['date']}），{x['cmp']}" + (f"；那時只有 {x['ninst']} {few}" if x.get("ninst") is not None and x["ninst"] < IF.FEW_INST else ""),
              subject=subr)
    F4 = sent_now(N)
    C("推論 4 事實句句數", len(site["now"]["facts"]), len(F4), subject="J 句子")
    for i, (a, b) in enumerate(zip(site["now"]["facts"], F4)):
        C("推論 4 事實句", a, b, subject=f"J 句子｜推論 4 第 {i + 1} 句")
    C("推論 4 等級", site["now"]["grade"], IF.PREREG["now_grade"], subject="I 推論 4")
    # J 總表
    s1, s3, s4 = summaries(dict(R, n_cons=R["n_cons"]), CTm, L, N, len(big), M["dd70"].get("answer") or M["dd70"]["text"])
    for nm_, pa, ca in (("推論 1", M["summary"], s1), ("推論 3", Lp["summary"], s3), ("推論 4", site["now"]["summary"], s4)):
        for k in ("question", "answer", "grade", "n"):
            C(f"總表 {k}", pa.get(k), ca[k], subject=f"J 總表｜{nm_}")
    # J 每段圖的「看到什麼」
    nmz = dict(equity="股票", bond="債券", fx="外匯", commodity="商品")
    for s in segs:
        ch = (M.get("charts") or {}).get(s["id"]) or {}
        mv = [(m, R_cell(R, f"cot_{m}", s["id"]).get("d")) for m in ("equity", "bond", "fx", "commodity")]
        mv = [(m, d) for m, d in mv if d is not None]
        bigm = max(mv, key=lambda t: abs(t[1])) if mv else None
        spx = R_cell(R, "px_spx", s["id"])
        seen = ((f"段前（{s['pre_rep']}）到低點（{s['trough_rep']}）：大型投機客的四個市場裡變最多的是{nmz[bigm[0]]}（{fmt_d('pp', bigm[1])}）"
                 + (f"；S&P 500 同期 {fmt_d('%', spx.get('d'))}" if spx.get("d") is not None else "") + "。") if bigm else "這一段沒有對得上的部位日。")
        C("部位圖「看到什麼」", (ch.get("cot") or {}).get("seen"), seen, subject=f"J 句子｜圖｜{s['name']}")
        w0, w1 = s["win"]
        lines = (ch.get("cot") or {}).get("lines") or []
        for ln in lines:
            sx = S.get(f"cot_{ln['id']}") or {}
            want = [v for d, v in zip(sx.get("dates", []), sx.get("vals", [])) if w0 <= d <= w1]
            C("部位圖的數列＝cot long.weekly.pos 窗口內", ln["vals"], want, subject=f"圖｜{s['name']}｜{ln['name']}")
            # 2026-12-07：每條線自己的日期也要對（原本只比數值；四條線共用最後一個市場的日期時，數值全對、位置卻錯）
            C("部位圖這條線的日期＝這個市場窗口內有值的那幾天", ln.get("dates"), [d for d in sx.get("dates", []) if w0 <= d <= w1], subject=f"圖｜{s['name']}｜{ln['name']}")
        if lines:
            C("部位圖頂層 dates＝各線日期的聯集（排序）", (ch.get("cot") or {}).get("dates"),
              sorted({d for ln in lines for d in (S.get(f"cot_{ln['id']}") or {}).get("dates", []) if w0 <= d <= w1}), subject=f"圖｜{s['name']}")
        a = (day(s["start"]) - dt.timedelta(days=450)).isoformat()
        b = (day(s["trough_date"]) + dt.timedelta(days=450)).isoformat()
        pf = [sid for sid in ("pf_eq_net", "pf_eq_long", "pf_cash") if S.get(sid) and sum(1 for d in S[sid]["dates"] if a <= d <= b) >= 3]
        C("有沒有 Form PF 圖（窗口內 ≥ 3 筆）", "pf" in ch, bool(pf), subject=f"圖｜{s['name']}")
        if pf and "pf" in ch:
            c, cc = R_cell(R, "pf_eq_net", s["id"]), R_cell(R, "pf_cash", s["id"])
            parts = [x for x in (f"股市淨部位 {c['da']}→{c['db']} {fmt_d('pp', c['d'])}" if c.get("d") is not None else "",
                                 f"未設質現金 {cc['da']}→{cc['db']} {fmt_d('pp', cc['d'])}" if cc.get("d") is not None else "") if x]
            seen = ("Form PF：" + "；".join(parts) + "（占淨資產；分母淨資產同期也在變）。") if parts else "Form PF：低點附近沒有一季（離低點超過 62 天）。"
            C("Form PF 圖「看到什麼」", ch["pf"].get("seen"), seen, subject=f"J 句子｜圖｜{s['name']}")
    # K 正負號
    signs(book, up)
    if site.get("viz") is not None:
        audit_viz(book, site, up, S, R, CTm, T, L, N)
    log(f"[audit infer] 完成：{len(book.rows) - n0} 筆")
    return dict(R=R, L=L, N=N)


PUB_RULE_TXT = dict(f13="13F：季末（這裡是年底）＋ 45 天", pf="Form PF（OFR 合計）：季末 ＋ 180 天（規格 Q 登記的延遲）",
                    cot="CFTC：部位日（週二）＋ 3 天＝當週週五；停擺期間取 SHUTDOWNS 清單的結束日",
                    brk="波克夏：當年度 10-K 的申報日（快取的 SEC submissions）；查不到申報日的年度用年底 ＋ 60 天（表上標明）")


def pub_txt(r):
    if not r.get("public_date") or r.get("dir") is None:
        return ""
    fb = "（沒有申報日，用年底 ＋ 60 天）" if r.get("pub_fallback") else ""
    return (f"高點前已公布（{r['public_date']}）" if r["public_before_peak"] else f"高點時尚未公布（{r['public_date']} 才公布）") + fb


def lead_row(C, book, m, r, rp, sub, ver, scope):
    verb = "減" if m["want"] == "↓" else "升"
    if m["id"].startswith("l_f13"):
        C("年底 ya／yb" + ("／yc" if ver == "原版本" else ""), [rp.get("ya"), rp.get("yb")] + ([rp.get("yc")] if ver == "原版本" else []),
          [r["ya"], r["yb"]] + ([r["yc"]] if ver == "原版本" else []), subject=sub)
        C("有資料家數、↑↓持平、多數方向", [rp.get("n"), jnorm(rp.get("cnt")), rp.get("dir")], [r["n"], r["cnt"], r["dir"]], subject=sub)
        C("先離開家數", rp.get("first"), r["first"], subject=sub)
        if ver == "原版本":
            C("高點後才離開／都沒有／兩年都有", [rp.get("after_only"), rp.get("neither"), rp.get("n_both")], [r["after_only"], r["neither"], r["n_both"]], subject=sub)
        C("讀數（各家中位數）", rp.get("stat"), r["stat"], "copy", subject=sub)
        for k, (a, b) in r["per"].items():
            pp = (rp.get("per") or {}).get(k) or {}
            C(f"每家高點前" + ("／後" if ver == "原版本" else "") + f"（{k}）", [pp.get("pre")] + ([pp.get("post")] if ver == "原版本" else []),
              [a] + ([b] if ver == "原版本" else []), subject=sub, note="照抄的浮點值要完全相同")
        txt = ((f"{r['dir']}（前一年{verb} {r['first']}/{r['n']} 家；高點後才{verb} {r['after_only']} 家）" if ver == "原版本" else
                f"{r['dir']}（{r['yb']} 年底：前一年{verb} {r['first']}/{r['n']} 家）") if r["n"] else "沒資料")
    else:
        C("讀數 d、起訖日、方向", [rp.get("d"), rp.get("da"), rp.get("db"), rp.get("dir")], [r["d"], r["da"], r["db"], r["dir"]], subject=sub,
          tol="exact")
        if r["db"] is not None:
            C("可得性：讀數日期 ≤ 高點日", r["db"] <= r["peak"], True, subject=sub, period=f"{r['db']} ≤ {r['peak']}")
            if r["freq"] == "w":
                gap = ddays(r["da"], r["db"])
                (book.passed if gap == 7 * r["back"] else book.review)(CAT, "週資料往前 N 筆＝N 週（中間沒有缺週）", gap, 7 * r["back"], subject=sub, tab=TAB,
                                                                      note="程式往前數筆數、不檢查日期；缺週時窗口會比登記的長")
        txt = f"{r['dir']} {fmt_d('pp', r['d'])}（{r['da']}→{r['db']}）" if r.get("d") is not None else "沒資料"
    if r.get("public_date"):
        C(f"公布日（自己算：{PUB_RULE_TXT[r['kind']]}）", rp.get("public_date"), r["public_date"], subject=sub)
        C("public_before_peak 標示", rp.get("public_before_peak"), r["public_before_peak"], subject=sub)
        if r["kind"] == "brk":
            C("波克夏：有沒有用替代規則（年底＋60 天）", bool(rp.get("pub_fallback")), r["pub_fallback"], subject=sub)
        if r.get("dir") is not None:
            ok_mark = rp.get("public_before_peak") == r["public_before_peak"]
            C("可得性：這筆讀數在高點前已公布", rp.get("public_before_peak"), True, subject=sub, period=f"公布 {r['public_date']} vs 高點 {r['peak']}",
              disclosed=(ok_mark and scope and ver == "原版本"),
              note=("網站標示「高點時尚未公布」正確、卡片常駐說明這一節問的是機構自己有沒有先動" if ok_mark and scope else "標示錯或沒有常駐說明"))
    if ver == "原版本" and r.get("shared_with"):
        txt += "（和前一段共用同一筆讀數，不重複計）"
    C("格子文字", rp.get("txt"), txt, subject=sub)
    C("公布標示文字", rp.get("pub_txt"), pub_txt(r), subject=sub)
    C("隨機對照百分位（登記種子重現）", rp.get("pct"), r.get("pct"), "corr", subject=sub, note="逐位元重現（numpy default_rng([20261127, 序號]).integers）")
    if r.get("pct_exact") is not None and rp.get("pct") is not None:
        C("隨機對照百分位 vs 可抽讀數的精確累積分布", rp.get("pct"), r["pct_exact"], "mcpct", nd=IF.DRAWS, subject=sub, note="統計一致：不抽樣、直接用整個池算 ≤ 的比例")
    C("共用同一筆", rp.get("shared_with"), r.get("shared_with"), subject=sub)


CLAIMED_FLIPS = {("cot_tbond", "ltcm98", "低點"), ("cot_commodity", "ltcm98", "段後")}   # 網站（6448bb7）聲稱方向改變的格子


def cftc_raw_checks(book, up, S, R, M, segs):
    """2026-11-28：網站新增的原始值欄位逐筆對 CFTC 原始 zip；列出「進位值 vs 原始值」方向不同的全部格子，和網站聲稱的兩格比。"""
    C = _chk(book)
    cot = up["cot"] or {}
    raw = up.get("raw")
    pr = (cot.get("long") or {}).get("pos_raw")
    if raw and pr:
        dl, posl = raw["comp_long"]
        W = cot["long"]["weekly"]["dates"]
        C("long.pos_raw 的週數與日期＝原始檔", [len(W), W[0], W[-1]], [len(dl), dl[0], dl[-1]], subject="C 原始值欄位｜long.pos_raw", source="data/cot/site.json long.pos_raw")
        if W == dl:
            for m in ("equity", "bond", "fx", "commodity"):
                bad = [(W[i], x, y) for i, (x, y) in enumerate(zip(pr.get(m) or [], posl[m])) if not ((x is None and y is None) or
                       (x is not None and y is not None and abs(x - y) <= 1e-9))]
                n = sum(1 for x in pr.get(m) or [] if x is not None)
                (book.passed if not bad else book.failed)(CAT, f"long.pos_raw.{m} 逐週＝CFTC 原始 zip 重算（|差| ≤ 1e-9）", f"{n} 週有值", f"不同 {len(bad)} 週" + (f"，例 {bad[0]}" if bad else ""),
                                                          subject="C 原始值欄位｜long.pos_raw", tab=TAB, source="data/raw/cot deacot*.zip（audit_cot 讀取器）", tol="|差|≤1e-9（逐週）")
    elif not pr:
        book.failed(CAT, "data/cot/site.json 有 long.pos_raw", None, "應該要有（2026-11-28 規格）", subject="C 原始值欄位", tab=TAB)
    for s in cot.get("crisis") or []:
        ri = s.get("raw_insts")
        if ri is None:
            if s.get("group") in ("crisis", "correction"):
                book.failed(CAT, "crisis[] 有 raw_insts", None, "應該要有", subject=f"C 原始值欄位｜{s['id']}", tab=TAB)
            continue
        if not raw:
            continue
        for iid, x in sorted(ri.items()):
            va, vb = raw_npct(up, s, iid)
            C("raw_insts 段前、低點的淨部位占未平倉＝CFTC 原始 zip", [x.get("a"), x.get("b")], [va, vb], subject=f"C 原始值欄位｜{s['id']}｜{iid}",
              source="data/raw/cot（audit_cot 讀取器，" + ("對沖基金口徑" if s.get("basis") == "tff" else "舊口徑") + "）",
              note="比較用 json 正規化後完全相等（兩邊都是同一個公式的浮點值）")
            ins = (s.get("insts") or {}).get(iid) or {}
            if ins.get("d") is not None and va is not None and vb is not None:
                C("既有鍵 insts.d＝原始值相減後進位到一位", ins["d"], vb - va, "num", nd=1, subject=f"C 原始值欄位｜{s['id']}｜{iid}")
    # 方向因為進位而不同的格子（自己算：進位值版 vs 原始值版）
    flips = set()
    for r in R["rows"]:
        if r["kind"] != "cftc":
            continue
        thr = thr_of("cftc_pp")
        for s in segs:
            c = r["cells"][s["id"]]
            if r["id"] in COMPOSITE:
                sr = S.get(f"cot_rnd_{r['id'][4:]}")
                P = points(sr, s) if sr else dict(pre=None, low=None, post=None)
                v = (sr or {}).get("vals") or []
                old = dirn(v[P["low"]] - v[P["pre"]], thr) if P["pre"] is not None and P["low"] is not None else None
                oldp = dirn(v[P["post"]] - v[P["pre"]], thr) if P["pre"] is not None and P["post"] is not None else None
                if c.get("dir_post") is not None and oldp != c.get("dir_post"):
                    flips.add((r["id"], s["id"], "段後"))
            else:
                x = (s.get("insts") or {}).get(r["id"][4:]) or {}
                old = dirn(x.get("d"), thr)
            if c.get("dir") is not None and old != c.get("dir"):
                flips.add((r["id"], s["id"], "低點"))
    if raw:
        C("方向因為改用原始值而改變的格子（自己算的全部）＝網站聲稱的兩格", sorted("｜".join(f) for f in flips), sorted("｜".join(f) for f in CLAIMED_FLIPS),
          subject="C 原始值欄位｜方向改變", note="進位值版：市場合成用 long.weekly.pos（兩位小數）、逐標的用 insts.d（一位小數）；原始值版：CFTC 原始 zip")
    else:
        book.passed(CAT, "方向因為改用原始值而改變的格子（只列出；沒有原始 zip）", sorted("｜".join(f) for f in flips), len(flips), subject="C 原始值欄位｜方向改變", tab=TAB, tol="只列出")


def R_cell(R, rid, sid):
    for r in R["rows"] + R["prices"]:
        if r["id"] == rid:
            return r["cells"].get(sid) or {}
    return {}


def cftc_names(cache, codes):
    """CFTC 原始 zip 的市場名稱（最新一年的金融期貨檔）：{代碼: 名稱}。"""
    import csv
    import io
    import zipfile
    out = {}
    files = sorted(pathlib.Path(cache).glob("fut_fin_txt_20*.zip"))
    for p in reversed(files[-2:]):
        with zipfile.ZipFile(p) as z:
            for nm in z.namelist():
                with z.open(nm) as f:
                    rd = csv.reader(io.TextIOWrapper(f, encoding="latin-1", newline=""))
                    head = next(rd, [])
                    ix = {h: k for k, h in enumerate(head)}
                    if "CFTC_Contract_Market_Code" not in ix:
                        continue
                    for row in rd:
                        c = row[ix["CFTC_Contract_Market_Code"]].strip()
                        if c in codes and c not in out:
                            out[c] = row[ix.get("Market_and_Exchange_Names", 0)].strip()
        if len(out) == len(codes):
            break
    return out


def signs(book, up):
    from . import cot as CO        # 只用常數
    raw = up.get("raw")
    jpy = next(x for x in CO.INSTRUMENTS if x["id"] == "jpy")
    dxy = next(x for x in CO.INSTRUMENTS if x["id"] == "dxy")
    if raw:
        names = cftc_names(raw["cache"], {jpy["legs"][0][0], dxy["legs"][0][0]})
        nj, nd_ = names.get(jpy["legs"][0][0], ""), names.get(dxy["legs"][0][0], "")
        book.check(CAT, "日圓期貨代碼的原始市場名稱是日圓（淨多＝做多日圓、做空美元）", "JAPANESE YEN" in nj.upper(), True, subject=f"K 正負號｜CFTC {jpy['legs'][0][0]}",
                   period=nj, source="data/raw/cot fut_fin_txt_*.zip Market_and_Exchange_Names", tab=TAB,
                   note="頁面「投機客日圓期貨淨部位 ↑」＝做多日圓；格子用的是原始淨部位（不乘方向）")
        book.check(CAT, "美元指數期貨代碼的原始市場名稱是美元指數（淨多＝做多美元）", any(w in nd_.upper() for w in ("USD INDEX", "U.S. DOLLAR INDEX", "DOLLAR INDEX")), True,
                   subject=f"K 正負號｜CFTC {dxy['legs'][0][0]}", period=nd_, source="data/raw/cot", tab=TAB)
    else:
        book.unverifiable(CAT, "CFTC 原始市場名稱", None, "沒有原始 zip", subject="K 正負號", tab=TAB)
    fx = [x for x in CO.INSTRUMENTS if x["m"] == "fx"]
    book.check(CAT, "外匯市場合成：美元指數方向 −1、其他外幣 +1（合成值＝做多外幣為正）", [(x["id"], x["orient"]) for x in fx],
               [(x["id"], -1 if x["id"] == "dxy" else 1) for x in fx], subject="K 正負號｜cot_fx", source="gfd/cot.py INSTRUMENTS（設定）", tab=TAB,
               note="C1 的原始檔重算用同一個方向設定並和網站的市場合成吻合")
    book.review(CAT, "N-PORT 匯市淨曝險的正負號（多＝做多外幣？）", "（多 − 空）÷ 淨資產", "沒有出處", subject="K 正負號｜np_fx", tab=TAB,
                note="data/nport/site.json 的 fx long／short 是貨幣遠期與交換的名目；頁面沒有寫明正號是做多外幣還是做多美元，網站資料也沒有出處")
    book.review(CAT, "Form PF 匯市淨部位的正負號（多＝做多外幣？）", "OFR 匯市 long − short", "沒有出處", subject="K 正負號｜pf_fx_net", tab=TAB,
                note="OFR 沒有寫明匯市的多空是相對哪一個幣別；infer_tests 的 pf_fx_note 已揭露這個不確定性，推論 1 的列名沒有寫")


# 登記版（3baa588）→ 現在的判準差異 → POST_REG_CHANGES 第幾條（事前寫死；新的差異沒有列在這裡就是不符）
REG_MAP = {
    "PRICE_GRADE": (1, "價格列改為背景（不評等）"),
    "CORR_SHOW": (2, "(a) 修正組同向 ≥ 75%、n ≥ 5 列進事實句"),
    "FEW_INST": (2, "(b) 13F 合計家數 < 5 時寫出家數"),
    "SIGN_MIN_N": (3, "符號檢定 n ≥ 3 才做"),
    "SIGN_Q": (3, "BH q＝0.10"),
    "SIGN_SEED": (3, "隨機翻轉種子 20261128"),
    "SIGN_DRAWS": (3, "隨機翻轉 2000 次"),
    "SIGN_BEAT_PCT": (3, "成立數 ≥ 第 95＝勝過隨機"),
    "CORR_GRADE_TABLE": (4, "修正組逐動作等級表"),
    "SIGN_RAW_P": (4, "卡片層級：原始 p ≤ 0.10 個數 vs 隨機第 95 百分位"),
    "TREND_SHARE": ("推論 4 每一列常駐寫出自己的走向", "推論 4 走向的 75% 規則"),
    "NOW_MIN_INST": ("推論 4 的 13F 合計：那時有資料", "推論 4 13F 合計家數 < 5 的年份不進分布"),
    "PUB_RULES": ("public_before_peak", "推論 3 公布日規則（13F＋45、Form PF＋180、CFTC＋7 天後第一個收盤、波克夏 10-K）"),
    "PF_LAG_DAYS": ("public_before_peak", "Form PF 公布延遲 180 天"),
    "F13_LAG_DAYS": ("public_before_peak", "13F 公布延遲 45 天"),
    "BRK_FALLBACK_DAYS": ("public_before_peak", "波克夏查不到 10-K 申報日時用年底＋60 天"),
}


# ───────────────────────── 自我測試（封閉：假的上游檔 → gfd/infer.py 產生頁面 → 稽核全部通過 → 改壞要抓得到） ─────────────────────────
def fake_world(root):
    """在 root/data 下寫一套假的上游檔（cot、profiles、holdings、hfagg、nport、daily_cascade）。"""
    rnd = random.Random(7)
    data = pathlib.Path(root) / "data"
    for d in ("cot", "inst13f", "hfagg", "nport", "raw"):
        (data / d).mkdir(parents=True, exist_ok=True)
    W = [(dt.date(1999, 1, 5) + dt.timedelta(days=7 * k)).isoformat() for k in range(1440)]

    def at(d):
        return W[bisect.bisect_right(W, d) - 1]
    spec = [("c1", "2001 甲", "crisis", 49.0, "2000-03-21", "2001-01-02", "2002-10-08", "long"),
            ("c2", "2008 乙", "crisis", 56.0, "2007-10-09", "2008-03-11", "2009-03-03", "tff"),
            ("c3", "2020 丙", "crisis", 34.0, "2020-02-18", "2020-01-21", "2020-03-17", "tff"),
            ("r1", "2018 丁", "correction", 19.0, "2018-09-18", "2018-08-07", "2018-12-25", "tff"),
            ("r2", "2022 戊", "correction", 25.0, "2022-03-30", "2022-02-22", "2022-10-11", "tff"),
            ("r3", "2011 己", "correction", 19.0, "2011-04-29", "2011-08-04", "2011-10-03", "tff"),     # 2026-11-29 加兩段：修正組 ≥ 3 段才有符號檢定與 bh_need
            ("r4", "2015 庚", "correction", 14.0, "2015-05-21", "2015-08-10", "2016-02-11", "tff")]
    segs = []
    for sid, nm, g, dd, pk, st, tr, basis in spec:
        pre = at((day(st) - dt.timedelta(days=28)).isoformat())
        trr = at(tr)
        aft = W[W.index(trr) + 12]
        rawi = {k: dict(a=rnd.uniform(-20, 20), b=rnd.uniform(-20, 20)) for k in ("es", "ust10", "tbond", "jpy", "gold", "dxy")}
        ins = {k: dict(a=round(v["a"], 1), b=round(v["b"], 1), d=round(v["b"] - v["a"], 1)) for k, v in rawi.items()}
        segs.append(dict(id=sid, name=nm, group=g, dd=dd, peak_date=pk, start=st, trough_date=tr, pre_rep=pre, trough_rep=trr,
                         after=dict(weeks=12, date=aft), win=[at((day(st) - dt.timedelta(days=84)).isoformat()), aft], basis=basis, insts=ins, raw_insts=rawi))
    pos_raw = {m: [10 * math.sin(k / (17 + i)) + rnd.uniform(-2, 2) for k in range(len(W))] for i, m in enumerate(("equity", "bond", "fx", "commodity"))}
    pos = {m: [round(v, 2) for v in vs] for m, vs in pos_raw.items()}
    comp = {m: [round(math.sin(k / (23 + i)), 2) for k in range(len(W))] for i, m in enumerate(("equity", "bond", "fx", "commodity"))}
    cot = dict(crisis=segs, long=dict(weekly=dict(dates=W, pos=pos, comp=comp), pos_raw=pos_raw), weekly=dict(dates=W, comp=comp), test=dict(verdict="假的"), now=[])
    (data / "cot" / "site.json").write_text(json.dumps(cot, ensure_ascii=False), encoding="utf-8")
    insts, holds = [], []
    for i, k in enumerate(("aqr", "man", "deshaw", "elliott", "berkshire")):
        years, series = [], []
        for y in range(1999, 2027):
            q4 = y < 2026
            eq = 1e9 * (1 + 0.05 * i + 0.03 * (y % 5))
            tw = 0.2 + 0.02 * ((y + i) % 7)
            yy = dict(year=y, report=f"{y}-12-31" if q4 else "2026-09-30", not_q4=not q4, n_pos=40 + i, equity=eq,
                      sectors={"科技": tw, "通訊與網路媒體": 0.05, "金融": 0.3 - tw / 2},
                      vs=(y - 1 if y > 1999 else None) if q4 else None)
            if q4 and y > 1999:
                yy["decomp"] = dict(flow=eq * rnd.uniform(-0.1, 0.1), flow_pct=rnd.uniform(-0.1, 0.1),
                                    sectors={"科技": dict(active=rnd.uniform(-0.03, 0.03)), "通訊與網路媒體": dict(active=rnd.uniform(-0.01, 0.01))})
            years.append(yy)
            series.append(dict(year=y, report=yy["report"], not_q4=not q4, eq=eq, w=dict(bond=rnd.uniform(0.0, 0.08), cash=0.01, commodity=0.0, equity=0.9)))
        five = dict(f13=dict(series=series))
        if k == "berkshire":
            five["bs"] = dict(series=[dict(year=y, pct=dict(cash=0.05 + 0.01 * (y % 3), tbills=0.1)) for y in range(2009, 2026)])
        insts.append(dict(key=k, label=k.upper(), years=years, five=five))
        holds.append(dict(key=k, years=[dict(year=y["year"], report=y["report"], not_q4=y["not_q4"],
                                             opts=dict(PUT=dict(value=round(1e7 * rnd.uniform(0.5, 3))), CALL=dict(value=2e7))) for y in years]))
    (data / "inst13f" / "profiles.json").write_text(json.dumps(dict(institutions=insts, focus=["aqr"]), ensure_ascii=False), encoding="utf-8")
    for h in holds:
        (data / "inst13f" / f"holdings_{h['key']}.json").write_text(json.dumps(h, ensure_ascii=False), encoding="utf-8")
    Q = [qend(f"{y}Q{q}") for y in range(2013, 2027) for q in (1, 2, 3, 4)][:-2]
    sv = lambda b, a: [b + a * math.sin(j / 3) + rnd.uniform(-1, 1) for j in range(len(Q))]   # noqa: E731
    hf = dict(ok=True, dates=Q, markets=[dict(id="equity", long=sv(90, 10), short=sv(50, 5), net=sv(40, 8)), dict(id="bonds", net=sv(10, 5)), dict(id="fx", net=sv(2, 3))],
              cash=dict(long=sv(15, 3)), gne_pct=sv(300, 30),
              fed=dict(dates=[qend(f"{y}Q{q}") for y in range(2012, 2026) for q in (1, 2, 3, 4)][3:],
                       groups=[dict(id=g, name=g, pct=[10 + 3 * math.sin(j / 4) for j in range(53)]) for g in ("cash", "treasury", "equity")]))
    (data / "hfagg" / "site.json").write_text(json.dumps(hf), encoding="utf-8")
    fam = lambda b: [dict(q=f"{y}Q{q}", nav=1e9, markets={m: dict(long=1e9 * (b + 0.1 * math.sin(y + q)), short=1e8) for m in ("equity", "bond", "fx", "commodity")})  # noqa: E731
                     for y in range(2019, 2027) for q in (1, 2, 3, 4) if (y, q) >= (2019, 3) and (y, q) <= (2026, 2)]
    (data / "nport" / "site.json").write_text(json.dumps(dict(institutions=[dict(key="aqr", family=fam(0.5)), dict(key="man", family=fam(0.8))])), encoding="utf-8")
    D = [d for d in ((dt.date(1998, 1, 2) + dt.timedelta(days=k)) for k in range(10600)) if d.weekday() < 5]
    ser = {}
    for s, b in (("^GSPC", 1000.0), ("^TNX", 4.0), ("DX-Y.NYB", 100.0), ("GC=F", 300.0), ("JPY=X", 110.0)):
        v, out = b, []
        for _ in D:
            v *= math.exp(rnd.gauss(0, 0.01))
            out.append(round(v, 4))
        ser[s] = dict(dates=[d.isoformat() for d in D], closes=out)
    (data / "raw" / "daily_cascade.json").write_text(json.dumps(dict(series=ser)), encoding="utf-8")
    return data


def selftest(ok):
    import tempfile
    print("[audit selftest] 推論 1／3／4（假的上游檔 → gfd/infer.py 產生頁面）")
    with tempfile.TemporaryDirectory() as td:
        data = fake_world(td)
        # gfd/infer.py 的波克夏 10-K 申報日固定讀 repo 的 data/raw/inst13f（不跟著 root）：把那兩個快取檔複製進假世界，兩邊才看到同一份
        import shutil
        (data / "raw" / "inst13f" / "submissions").mkdir(parents=True, exist_ok=True)
        for f in (pathlib.Path(__file__).resolve().parent.parent / "data" / "raw" / "inst13f" / "submissions").glob("CIK0001067983*.json"):
            shutil.copy(f, data / "raw" / "inst13f" / "submissions" / f.name)
        site = jnorm(IF.build_site(root=pathlib.Path(td)))
        up = load_up(data, raw_cot=False)

        def run(s):
            b = K.Book()
            audit(b, s, up, root=None, log=lambda *a: None, registration_check=False)
            # V9（VIZ_CHANGES 沒列事件研究圖）是程式常數本身的發現，和假資料無關：自我測試不把它算進「全部通過」
            return b, [r for r in b.rows if r["result"] == K.FAIL and r["subject"] != "V9 VIZ_CHANGES 涵蓋"]
        b, bad = run(site)
        ok(len(b.rows) > 1000 and not bad, f"假資料 {len(b.rows)} 筆全部通過" + (f"（不符：{[(r['subject'], r['item'], r['page'], r['calc']) for r in bad[:3]]}）" if bad else ""))
        s2 = jnorm(site)
        c = next(r for r in s2["moves"]["rows"] if r["id"] == "pf_eq_net")["cells"]["c3"]
        c["d"] += 0.5
        _, bad = run(s2)
        ok(any(r["item"] == "變化量 d" and "Form PF 股市淨部位" in r["subject"] for r in bad), f"改壞一個數字（Form PF 股市淨部位 2020 丙的變化量 +0.5）→ 不符（{len(bad)} 筆）")
        s3 = jnorm(site)
        m = next(x for x in s3["lead"]["measures"] if x["id"] == "l_cot13")
        m["grade"] = "有一點跡象" if m["grade"] == "看不出來" else "看不出來"
        _, bad = run(s3)
        ok(any(r["item"] == "原版本：整列 grade" for r in bad), "改壞一個等級（推論 3 投機客股票 13 週）→ 不符")
        s4 = jnorm(site)
        r0 = next(x for x in s4["moves"]["rows"] if x["id"] == "cot_equity")
        r0["sum"]["crisis"]["grade"] = "有一點跡象" if r0["sum"]["crisis"]["grade"] != "有一點跡象" else "看不出來"
        _, bad = run(s4)
        ok(any(r["item"] == "彙總 grade" for r in bad), "改壞一個等級（推論 1 股票合成的危機組等級）→ 不符")
        s5 = jnorm(site)
        m = next(x for x in s5["lead"]["measures"] if x["id"] == "l_pf_eq_net")
        rr = next(r for r in m["rows"] if r["id"] == "c3")
        S = sources(up)
        ds = S["pf_eq_net"]["dates"]
        i, j = ds.index(rr["db"]), ds.index(rr["da"])
        rr.update(da=ds[j - 1], db=ds[i - 1], d=S["pf_eq_net"]["vals"][i - 1] - S["pf_eq_net"]["vals"][j - 1])
        _, bad = run(s5)
        ok(any(r["item"] == "讀數 d、起訖日、方向" for r in bad), "把推論 3 Form PF 的讀數窗口提前一季（頁面照提前的窗口算出一致的數字）→ 不符")
        s6 = jnorm(site)
        c = next(r for r in s6["moves"]["rows"] if r["id"] == "brk_cash")["cells"]["r2"]
        if c.get("da"):
            c["da"] = f"{int(c['da'][:4]) - 1}-12-31"
        _, bad = run(s6)
        ok(any(r["item"] == "段前日／低點日" for r in bad), "把推論 1 波克夏的段前那一筆提前一年 → 不符")
        s7 = jnorm(site)
        m = next(x for x in s7["lead"]["measures"] if x["id"] == "l_f13_tech")
        rr = next(r for r in m["rows"] if r["id"] == "r2")
        rr["public_before_peak"] = not rr["public_before_peak"]
        _, bad = run(s7)
        ok(any(r["item"] == "public_before_peak 標示" for r in bad), "public_before_peak 標錯（13F 2022 戊）→ 不符")
        s8 = jnorm(site)
        m = next(x for x in s8["lead"]["measures"] if x["id"] == "l_pf_cash")
        rr = next(r for r in m["rows_pub"] if r["id"] == "c3")
        ds = S["pf_cash"]["dates"]
        i, j = ds.index(rr["db"]), ds.index(rr["da"])
        rr.update(da=ds[j + 1], db=ds[i + 1], d=S["pf_cash"]["vals"][i + 1] - S["pf_cash"]["vals"][j + 1])
        _, bad = run(s8)
        ok(any(r["item"] == "讀數 d、起訖日、方向" and "只用已公布" in r["subject"] for r in bad), "「只用已公布」版本取錯期（Form PF 多取一季、還沒公布的那一季）→ 不符")
        s9 = jnorm(site)
        m = next(x for x in s9["lead"]["measures"] if x["id"] == "l_f13_def")
        rr = next(r for r in m["rows_pub"] if r["id"] == "r2")
        rr["yb"], rr["ya"] = rr["yb"] + 1, rr["ya"] + 1
        _, bad = run(s9)
        ok(any("年底 ya" in r["item"] and "只用已公布" in r["subject"] for r in bad), "「只用已公布」版本 13F 取到還沒公布的年底 → 不符")
        s10 = jnorm(site)
        c = next(r for r in s10["moves"]["rows"] if r["id"] == "cot_tbond")["cells"]["r1"]
        c["dir"] = dirn(round(c["d"], 1), 1.0) if c.get("d") is not None else c["dir"]
        c["d"] = round(c["d"], 1)
        _, bad = run(s10)
        ok(any(r["item"] == "變化量 d" and "長債" in r["subject"] for r in bad), "逐標的格子改回進位後的值（長債 2018 丁）→ 不符")
        s10b = jnorm(site)
        cc = next(iter(s10b["moves"]["charts"].values()))["cot"]
        cc["lines"][0]["dates"] = list(cc["lines"][0]["dates"][1:]) + ["2099-01-05"]      # 數值不動、日期整條往後挪一筆（數值全對、位置卻錯）
        _, bad = run(s10b)
        ok(any(r["item"] == "部位圖這條線的日期＝這個市場窗口內有值的那幾天" for r in bad), f"每段部位圖一條線的日期挪一筆（數值不動）→ 不符（{len(bad)} 筆）")
        s10c = jnorm(site)
        for ch_ in s10c["moves"]["charts"].values():
            for ln_ in ch_["cot"]["lines"]:
                ln_.pop("dates", None)
        _, bad = run(s10c)
        ok(sum(1 for r in bad if r["item"] == "部位圖這條線的日期＝這個市場窗口內有值的那幾天") == sum(len(c_["cot"]["lines"]) for c_ in site["moves"]["charts"].values()),
           "每段部位圖的線沒有自己的 dates（舊檔的形狀）→ 每條線都不符")
        s10d = jnorm(site)
        cd = next(iter(s10d["moves"]["charts"].values()))["cot"]
        cd["dates"] = list(cd["dates"][:-1])                                               # 頂層 dates 少最後一天（每條線自己的都沒動）
        _, bad = run(s10d)
        ok([r["item"] for r in bad] == ["部位圖頂層 dates＝各線日期的聯集（排序）"], f"每段部位圖頂層 dates 少一天（各線不動）→ 只有頂層那一筆不符（{len(bad)} 筆）")
        s11 = jnorm(site)
        rid, x = next(iter(s11["viz"]["bh_need"]["rows"].items()))
        x["need"] = x["n"] if x["need"] is None else x["need"] + 1
        _, bad = run(s11)
        ok(any("need" in r["item"] for r in bad), f"改壞 bh_need 一個最小 k（{rid}）→ 不符")
        s12 = jnorm(site)
        e = next(x for x in s12["viz"]["event"] if x.get("ok"))
        pe = next(v for v in e["per"].values() if v)
        pe["pts"][0][3] += 0.5
        _, bad = run(s12)
        ok(any("相對 0 期的變化" in r["item"] for r in bad), "改壞事件研究圖一個點的 d → 不符")
        s13 = jnorm(site)
        x = next(iter(s13["viz"]["lead_null"].values()))
        x["q95"] = (x["q95"] or 0) + 1
        _, bad = run(s13)
        ok(any("5／50／95" in r["item"] for r in bad), "改壞隨機對照第 95 百分位 → 不符")
    ok(binom2(11, 13) == 2 * (math.comb(13, 11) + math.comb(13, 12) + 1) / 2 ** 13 and bh_sig([0.01, 0.04, 0.2, None], 0.1) == [True, True, False, None], "精確符號檢定與 BH")
    ok(np_percentile([0, 1, 2, 3], 95) == 2.85 and median([3, 1, 2, 4]) == 2.5, "numpy 線性內插百分位、中位數（自己寫）")


# ───────────────────────── V：圖用資料 viz（2026-11-29） ─────────────────────────
VIZ_NEW = {   # viz 子鍵 → 是不是「新算的量」、VIZ_CHANGES 裡要找的字（None＝只是取樣或照抄既有的量）
    "bh_need": "同向段數要到多少", "scatter.slope": "最小平方線", "lead_null": "第 5／50／95 百分位", "now.ref_pct": "整段歷史",
    "b_groups": "前三／中間二／後三", "b_cases": "逐週累積相對報酬", "event.d": "事件研究",
}


def period_off(freq, a, b):
    if freq == "w":
        return int(round(ddays(a, b) / 7.0))
    if freq == "q":
        qa, qb = qlab(a), qlab(b)
        return (int(qb[:4]) * 4 + int(qb[-1])) - (int(qa[:4]) * 4 + int(qa[-1]))
    return int(b[:4]) - int(a[:4])


def audit_viz(book, site, up, S, R, CT, T, L, N):
    C = _chk(book)
    V = site["viz"]
    C("viz.version、changes＝程式常數", [V.get("version"), V.get("changes")], [IF.VIZ_VERSION, IF.VIZ_CHANGES], subject="V0 viz")
    ch = "".join(IF.VIZ_CHANGES)
    for key, word in VIZ_NEW.items():
        (book.passed if word in ch else book.failed)(CAT, "VIZ_CHANGES 有列出這個新算的量", key, f"找「{word}」：" + ("有" if word in ch else "沒有"),
                                                      subject="V9 VIZ_CHANGES 涵蓋", tab=TAB,
                                                      note=("事件研究圖的 d＝讀數 − 高點前最後一筆、窗口 VIZ_EVENT_WIN（週 26／13、季 8／4、年 3／2）是新的量與新的參數" if key == "event.d" else ""))
    # V1
    ol = V.get("overview_lead") or {}
    C("推論 3 規則門檻：可比的量數、need＝⌈n／2⌉", [ol.get("n_comp"), ol.get("need")], [L["n_comp"], -(-L["n_comp"] // 2)], subject="V1 overview_lead")
    # V2
    bn = V.get("bh_need") or {}
    ps = [x["p"] for x in T]
    m_ = sum(1 for p in ps if p is not None)
    C("bh_need 的 m、q、alone＝q／m", [bn.get("m"), bn.get("q"), bn.get("alone")], [m_, IF.SIGN_Q, IF.SIGN_Q / m_ if m_ else None], subject="V2 bh_need")
    rows = bn.get("rows") or {}
    C("bh_need 的動作清單＝有做檢定的動作", sorted(rows), sorted(x["id"] for x in T if x["p"] is not None), subject="V2 bh_need")
    for i, x in enumerate(T):
        if x["p"] is None:
            continue
        need = None
        for k in range(max(x["up"], x["down"]), x["n"] + 1):
            p2 = list(ps)
            p2[i] = binom2(k, x["n"])
            if bh_sig(p2, IF.SIGN_Q)[i]:
                need = k
                break
        y = rows.get(x["id"]) or {}
        C("n、k、最小同向段數 need（null＝n/n 也不成立）", [y.get("n"), y.get("k"), y.get("need")], [x["n"], x["k"], need], subject=f"V2 bh_need｜{x['id']}")
        C("全部同向時的 p", y.get("p_all"), binom2(x["n"], x["n"]), "corr", subject=f"V2 bh_need｜{x['id']}")
    # V3
    agg = f13_total(S["f13"])
    ds13 = [d for d in agg if d.endswith("-12-31") and agg[d]["tech"] is not None and agg[d]["n"] >= IF.NOW_MIN_INST]
    S13 = dict(freq="y", dates=ds13, vals=[agg[d]["tech"] for d in ds13])
    ev = {e["id"]: e for e in V.get("event") or []}
    C("事件研究序列清單", [e["id"] for e in V.get("event") or []], [a for a, _, _ in IF.VIZ_EVENT], subject="V3 event")
    for sid, _nm, kind in IF.VIZ_EVENT:
        s = S13 if sid == "f13_tech_w" else S.get(sid)
        e = ev.get(sid) or {}
        sub0 = f"V3 event｜{sid}"
        if not s or not s.get("dates"):
            C("沒有序列", e.get("ok"), False, subject=sub0)
            continue
        f = s["freq"]
        back, fwd = IF.VIZ_EVENT_WIN[f]
        C("頻率、往前／往後期數", [e.get("freq"), e.get("back"), e.get("fwd")], [f, back, fwd], subject=sub0)
        pubf, _ = pub_fn("f13" if kind == "f13" else kind, up)
        for pk in L["peaks"]:
            ds, v = s["dates"], s["vals"]
            i = bisect.bisect_right(ds, pk["peak"]) - 1
            if i >= 0 and f in ("y", "q") and ds[i] == pk["peak"]:
                i -= 1
            pe = (e.get("per") or {}).get(pk["id"])
            sub = f"{sub0}｜{pk['id']}（高點 {pk['peak']}）"
            if i < 0 or ddays(ds[i], pk["peak"]) > IF.PREREG["now_stale_days"][f]:
                C("0 期離高點太遠＝沒資料", pe, None, subject=sub)
                continue
            pts = [[period_off(f, ds[i], ds[j]), ds[j], v[j], v[j] - v[i], pubf(ds[j]) <= pk["peak"], pubf(ds[j])] for j in range(len(ds))
                   if -back <= period_off(f, ds[i], ds[j]) <= fwd]
            pe = pe or {}
            C("0 期日期與讀數", [pe.get("base_date")], [ds[i]], subject=sub)
            C("0 期讀數", pe.get("base"), v[i], "copy", subject=sub)
            pp = pe.get("pts") or []
            C("點數", len(pp), len(pts), subject=sub)
            for a, b in zip(pp, pts):
                C(f"t={b[0]}：t、日期、是否已公布、公布日", [a[0], a[1], a[4], a[5]], [b[0], b[1], b[4], b[5]], subject=sub)
                C(f"t={b[0]}：讀數 v、相對 0 期的變化 d", [a[2], a[3]], [b[2], b[3]], subject=sub, note="照抄與相減的浮點值要完全相同")
    # V4
    ln = V.get("lead_null") or {}
    for m in L["measures"]:
        sn = sorted(x for x in m["null"] if x is not None)
        n = len(sn)
        want = dict(n=n, q05=sn[int(0.05 * n)] if n else None, q50=median(sn) if n else None, q95=sn[int(0.95 * n) - 1] if n else None, lo=sn[0] if n else None, hi=sn[-1] if n else None)
        C("隨機對照 500 次抽樣的 5／50／95 百分位、最小、最大（登記種子重現）", jnorm(ln.get(m["id"])), jnorm(want), subject=f"V4 lead_null｜{m['id']}", note="逐位元重現")
    # V5
    SS = getattr(compute_now, "series", {})
    vn = V.get("now") or {}
    for r in N:
        s = SS.get(r["id"])
        y = vn.get(r["id"])
        sub = f"V5 now｜{r['id']}"
        if r.get("cur") is None or not s:
            C("沒有迷你走勢", y, None, subject=sub)
            continue
        ds, vs = s["dates"], s["vals"]
        ix = sorted(range(len(ds) - 1, -1, -IF.VIZ_SPARK_EVERY)) if s["freq"] == "w" else list(range(len(ds)))
        y = y or {}
        C("迷你走勢取點（日期）、頻率、整段筆數", [y.get("dates"), y.get("freq"), y.get("n_full")], [[ds[k] for k in ix], s["freq"], len(ds)], subject=sub)
        C("迷你走勢的值、最小、最大", [y.get("vals"), y.get("lo"), y.get("hi")], [[vs[k] for k in ix], min(vs), max(vs)], subject=sub)
        for rid, x in r["refs"].items():
            C(f"高點前讀數（{rid}）在整段歷史的百分位", (y.get("ref_pct") or {}).get(rid), (100.0 * sum(1 for a in vs if a <= x["v"]) / len(vs)) if x else None, "corr", subject=sub)
    # 等級沒有被新算的量改動：網站的各等級＝稽核自己照規則重算的等級（上面已逐項比對）；這裡另外列一筆總覽
    C("等級總覽（推論 1、推論 3 兩版、推論 4、修正組卡片）", [site["moves"]["grade"], site["lead"]["grade"], site["lead"].get("grade_pub"), site["now"]["grade"], site["moves"]["corr_test"]["card_grade"]],
      [R["grade"], L["grade"], L["grade_pub"], IF.PREREG["now_grade"], CT["card_grade"]], subject="V0 等級沒有被圖用的量改動")
