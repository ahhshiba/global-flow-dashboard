"""推論分頁（2026-11-27，規格 P）：大跌時錢去哪、大跌前有沒有先動、現在的位置。

只讀既有的 data/ 產出與快取（data/cot/site.json、data/inst13f/profiles.json 與 holdings_*.json、data/hfagg/site.json、
data/nport/site.json、data/raw 的價格），不連網、不連 SEC。產出 data/infer/site.json（延後載入鍵 infer，「推論」分頁）。

每一條推論都照這個順序：問題 → 資料顯示（只有事實）→ 推論與等級 → 反例與限制 → 樣本數。
等級由下面寫死的規則給（grade），不能手寫；危機只有 3 段，描述性的一致性（k/n）最高只能給「有一點跡象」。

判準（PREREG：門檻、窗口、等級規則、隨機種子）先寫進程式並 commit，之後才對真資料跑；跑過之後不改。
要改就寫進 POST_REG_CHANGES，頁面常駐揭露（比照 gfd/cot.py），並保留原結果。
"""
import decimal
from decimal import Decimal, ROUND_HALF_UP

# ───────────────────────── 判準（2026-11-27 事前登記；先 commit 再跑真資料） ─────────────────────────
REGISTERED = "2026-11-27"
SEED = 20261127                 # 隨機對照的種子（事前定好）
DRAWS = 500                     # 隨機對照的次數

PREREG = dict(
    registered=REGISTERED,
    segments="危機與修正的分段一律沿用 data/cot/site.json 的 crisis（gfd/cot_long.long_segments：S&P 500 高點→低點跌幅 ≥ 30%＝全球性危機、10～30%＝修正），不重新定義。",
    dd50=45.0,                  # 「跌 50% 時」＝只列跌幅 ≥ 45% 的段
    dd70=65.0,                  # 「跌 70% 時」＝只列跌幅 ≥ 65% 的段（沒有就寫「沒有樣本，無法推論」，不外插）
    points=("三個時點：段前＝週資料用 cot 的 pre_rep（段開始前 4 週的部位日）；季／年資料用段開始日以前最後一筆。"
            "低點附近＝週資料用 cot 的 trough_rep；季／年資料取離低點日最近、在段前那一筆之後的一筆，季資料相差 ≤ 62 天、年資料 ≤ 183 天，超過就算沒資料。"
            "段後＝週資料用 cot 的 after.date（低點後 12 週）；季／年資料取低點日 + 84 天（含）以後的第一筆。"),
    low_tol_days=dict(q=62, y=183),
    post_days=84,
    # 「持平」門檻（變化量的絕對值小於門檻＝持平；變化量一律是兩端原始值相減）
    flat=dict(cftc_pp=1.0,      # CFTC 淨部位占未平倉比：±1 個百分點
              share_pp=1.0,     # 比例（13F 產業比重、看穿 ETF 的防禦類比例、波克夏現金占比、Form PF 占淨資產、聯準會占總資產、N-PORT 占淨資產）：±1 個百分點
              value_pct=5.0,    # 13F 股票部位總值、淨買賣金額占前一年股票部位：±5%
              putshare_pp=5.0,  # PUT 名目占 PUT＋CALL 名目：±5 個百分點
              px_pct=1.0,       # 價格（S&P 500、美元指數、黃金、日圓）：±1%
              bp=10.0),         # 10 年殖利率：±10bp
    majority=("多家機構的格子（13F、N-PORT）：↑ 的家數 > 有資料家數的一半＝↑、↓ 的家數 > 一半＝↓、持平的家數 > 一半＝持平，其他＝不一致；"
              "格子裡同時寫出 ↑／↓／持平各幾家。"),
    consistent="方向一致＝這一組（危機組或修正組）有資料的段數 n ≥ 2，而且 n 段全部是同一個非持平方向（k＝n）。",
    chance=("多組比較：每個動作在每段方向若是擲銅板（↑、↓ 各半，忽略持平），n 段全部同向的機率是 2 × 0.5^n；"
            "預期純運氣一致的動作數＝Σ 2 × 0.5^n。推論 1 的整卡等級：一致的動作數 > 純運氣預期＝有一點跡象，否則看不出來（危機組少於 2 段可比的動作不算）。"),
    lead=dict(f13_years=1, brk_years=2, pf_quarters=4, cot_weeks=(13, 26)),
    lead_text=("推論 3 窗口：13F＝高點前最後一個年底 vs 再前一年的年底（高點前一年；主動 vs 漲跌用那一年的拆解），高點後一年＝同一個年底 → 下一個年底；"
               "波克夏＝高點前最後一個年底 vs 2 年前；Form PF＝高點前最後一個季底 vs 4 季前；CFTC＝高點當週（含）以前最後一個部位日 vs 13 週、26 週前（大型投機客口徑，1995 起同一口徑）。"),
    null_text=(f"隨機對照：同一個量在「非高點」日期上算 {DRAWS} 次（種子 {SEED}，numpy default_rng）；非高點＝離任何一個段的 S&P 500 高點 26 週（季資料 2 季、年資料 1 年）以外。"
               "報告每個高點的讀數落在隨機分布的第幾百分位（≤ 的比例 × 100）。"),
    separable=(20.0, 80.0),     # 危機高點讀數的平均百分位 ≤ 20 或 ≥ 80＝和隨機對照分得開；介於中間＝分不開
    lead_cap="推論 3 只有 3 個危機高點（＋修正組），等級上限「有一點跡象」。",
    now_refs=[("2000", ".com 高點前", "1999-12-31"), ("2008", "2008 高點前", "2007-09-30"), ("2020", "2020 高點前", "2019-12-31"), ("2022", "2022 高點前", "2021-12-31")],
    now_stale_days=dict(w=14, q=92, y=366),   # 和歷史高點前一筆並列時：取參考日（含）以前最後一筆，距離超過就算沒資料
    now_grade="描述，不是預測",
    # 2026-11-27 補（仍在第一次跑真資料之前）：
    post_after_low="季／年資料的段後那一筆必須在低點附近那一筆之後（同一筆時改取下一筆）。",
    f13_min_pos=10,             # 13F 持股 < 10 檔的年份不用（沿用 profiles.json 的 crash_min_pos：檔數太少時比重一檔就是 100%）
    f13_chain="13F 跨好幾年的主動變化＝每一年（年底對年底）的主動買賣相加；中間缺任何一年、或那一年不是和前一年底比，就算沒資料。",
    lead_null_stat="多家機構的量（13F）在隨機對照裡用「有資料各家的中位數」當那一年的讀數；高點的讀數也用同一個中位數。",
    lead_card=("推論 3 整卡：可比（危機高點 ≥ 2 個）的量裡，至少一半是「有一點跡象」而且方向都是「先離開」＝有一點跡象；"
               "否則看不出來；可比的量 < 2＝資料不足。"),
)
POST_REG_CHANGES = []            # 跑過真資料之後改判準要寫在這裡（頁面常駐）；空＝沒有改過

# 推論 1 的動作清單（事前定好；(id, 來源, 名稱, 持平門檻鍵)）。價格是背景，不算進「一致的動作數」與純運氣預期。
ACTIONS = [
    ("cot_equity", "cftc", "投機客股票期貨淨部位（市場合成，舊口徑）", "cftc_pp"),
    ("cot_bond", "cftc", "投機客債券期貨淨部位（市場合成，舊口徑）", "cftc_pp"),
    ("cot_fx", "cftc", "投機客外匯期貨淨部位（做多外幣為正，市場合成，舊口徑）", "cftc_pp"),
    ("cot_commodity", "cftc", "投機客商品期貨淨部位（市場合成，舊口徑）", "cftc_pp"),
    ("cot_es", "cftc", "投機客 S&P 500 期貨淨部位", "cftc_pp"),
    ("cot_ust2", "cftc", "投機客 2 年美債期貨淨部位", "cftc_pp"),
    ("cot_ust10", "cftc", "投機客 10 年美債期貨淨部位", "cftc_pp"),
    ("cot_tbond", "cftc", "投機客長債（Bond）期貨淨部位", "cftc_pp"),
    ("cot_dxy", "cftc", "投機客美元指數期貨淨部位", "cftc_pp"),
    ("cot_jpy", "cftc", "投機客日圓期貨淨部位", "cftc_pp"),
    ("cot_gold", "cftc", "投機客黃金期貨淨部位", "cftc_pp"),
    ("cot_wti", "cftc", "投機客原油期貨淨部位", "cftc_pp"),
    ("f13_value", "13f", "13F 股票部位總值（含股價漲跌）", "value_pct"),
    ("f13_flow", "13f", "13F 淨買賣金額（主動，占前一年股票部位）", "value_pct"),
    ("f13_tech", "13f", "13F 科技＋通訊比重的主動變化", "share_pp"),
    ("f13_def", "13f", "13F 看穿 ETF 後防禦類（債市＋現金＋商品）比例", "share_pp"),
    ("f13_put", "13f", "13F PUT 名目占 PUT＋CALL 名目", "putshare_pp"),
    ("brk_cash", "brk", "波克夏現金＋國庫券占總資產", "share_pp"),
    ("pf_eq_long", "pf", "Form PF 股市多方占淨資產", "share_pp"),
    ("pf_eq_short", "pf", "Form PF 股市空方占淨資產", "share_pp"),
    ("pf_eq_net", "pf", "Form PF 股市淨部位占淨資產", "share_pp"),
    ("pf_bond_net", "pf", "Form PF 債市淨部位占淨資產", "share_pp"),
    ("pf_fx_net", "pf", "Form PF 匯市淨部位占淨資產", "share_pp"),
    ("pf_cash", "pf", "Form PF 未設質現金占淨資產", "share_pp"),
    ("pf_gne", "pf", "Form PF 總名目曝險 ÷ 淨資產", "share_pp"),
    ("fed_cash", "fed", "聯準會對沖基金資產負債表：現金類占總資產", "share_pp"),
    ("fed_treasury", "fed", "聯準會對沖基金資產負債表：美國公債占總資產", "share_pp"),
    ("fed_equity", "fed", "聯準會對沖基金資產負債表：股票占總資產", "share_pp"),
    ("np_equity", "nport", "N-PORT（AQR、Man 公開基金）股市淨曝險占淨資產", "share_pp"),
    ("np_bond", "nport", "N-PORT（AQR、Man 公開基金）債市淨曝險占淨資產", "share_pp"),
    ("np_fx", "nport", "N-PORT（AQR、Man 公開基金）匯市淨曝險占淨資產", "share_pp"),
    ("np_commodity", "nport", "N-PORT（AQR、Man 公開基金）商品淨曝險占淨資產", "share_pp"),
]
PRICES = [("px_spx", "S&P 500", "px_pct"), ("px_us10y", "美國 10 年殖利率（bp）", "bp"), ("px_dxy", "美元指數", "px_pct"),
          ("px_gold", "黃金", "px_pct"), ("px_jpy", "日圓（兌美元，日圓升值為正）", "px_pct")]
# 推論 3 的量（事前定好；(id, 名稱, 「先離開」的方向)）
LEAD = [
    ("l_f13_tech", "13F 科技＋通訊比重的主動變化（每家）", "↓"),
    ("l_f13_def", "13F 看穿 ETF 後防禦類比例（每家）", "↑"),
    ("l_f13_put", "13F PUT 名目占 PUT＋CALL（每家）", "↑"),
    ("l_brk_cash", "波克夏現金＋國庫券占總資產（2 年）", "↑"),
    ("l_pf_eq_net", "Form PF 股市淨部位占淨資產（4 季）", "↓"),
    ("l_pf_cash", "Form PF 未設質現金占淨資產（4 季）", "↑"),
    ("l_cot13", "投機客股票期貨淨部位（市場合成，13 週）", "↓"),
    ("l_cot26", "投機客股票期貨淨部位（市場合成，26 週）", "↓"),
]
# 推論 4 的指標（事前定好）
NOW = [
    ("n_pf_eq_long", "Form PF 股市多方占淨資產"), ("n_pf_cash", "Form PF 未設質現金占淨資產"), ("n_pf_gne", "Form PF 總名目曝險 ÷ 淨資產"),
    ("n_fed_cash", "聯準會：現金類占總資產（已停更）"), ("n_fed_equity", "聯準會：股票占總資產（已停更）"),
    ("n_cot_fx", "CFTC 外匯擁擠度（合成 z）"), ("n_cot_bond", "CFTC 債券擁擠度（合成 z）"), ("n_cot_equity", "CFTC 股票擁擠度（合成 z）"),
    ("n_cot_commodity", "CFTC 商品擁擠度（合成 z）"),
    ("n_f13_tech", "11 家 13F 合計：科技＋通訊比重"), ("n_f13_def", "11 家 13F 合計：看穿 ETF 後防禦類比例"), ("n_f13_pc", "11 家 13F 合計：PUT ÷ CALL 名目"),
    ("n_brk_cash", "波克夏現金＋國庫券占總資產"),
]

GRADES = ("站得住", "有一點跡象", "看不出來", "資料不足")
GRADE_RULES = [
    ("站得住", "事前登記的檢定在多重比較校正後成立，而且勝過隨機對照（段數 ≥ 5）。"),
    ("有一點跡象", "方向一致，但樣本 < 5 段或沒有通過校正；描述性的一致性（k/n）最高只能到這一級。"),
    ("看不出來", "方向不一致，或和隨機對照分不開。"),
    ("資料不足", "少於 2 段可比。"),
]


def grade(n, consistent, prereg_pass=False, beats_null=False, descriptive=True, separable=None):
    """寫死的等級規則（GRADE_RULES）。n＝可比的段數；consistent＝方向一致；separable＝和隨機對照分不分得開（None＝沒有做對照）。"""
    if n is None or n < 2:
        return "資料不足"
    if not consistent or separable is False:
        return "看不出來"
    if prereg_pass and beats_null and not descriptive and n >= 5:
        return "站得住"
    return "有一點跡象"


def direction(d, thr):
    """變化量 → ↑／↓／持平（|d| < 門檻＝持平）；None＝沒資料。"""
    if d is None:
        return None
    if abs(d) < thr:
        return "持平"
    return "↑" if d > 0 else "↓"


def majority(dirs):
    """多家機構的格子（PREREG.majority）：回傳 (方向, {↑:k, ↓:k, 持平:k}, 有資料家數)。"""
    got = [d for d in dirs if d is not None]
    cnt = {k: sum(1 for d in got if d == k) for k in ("↑", "↓", "持平")}
    n = len(got)
    if not n:
        return None, cnt, 0
    for k in ("↑", "↓", "持平"):
        if cnt[k] * 2 > n:
            return k, cnt, n
    return "不一致", cnt, n


def consistent(cells):
    """方向一致（PREREG.consistent）：回傳 (一致與否, 方向, n)。cells＝每段的方向（None＝沒資料）。"""
    got = [c for c in cells if c is not None]
    n = len(got)
    if n >= 2 and got[0] in ("↑", "↓") and all(c == got[0] for c in got):
        return True, got[0], n
    return False, None, n


def chance_expect(ns):
    """多組比較：每個動作 n 段全部同向的機率 2 × 0.5^n 相加（n < 2 的不算）。"""
    return sum(2 * 0.5 ** n for n in ns if n >= 2)


# ───────────────────────── 四捨五入（全檔一致：ROUND_HALF_UP，從未四捨五入的原始值只進位一次） ─────────────────────────
DCTX = decimal.Context(prec=28)


def D(v):
    if v is None or isinstance(v, Decimal):
        return v
    if isinstance(v, int):
        return Decimal(v)
    return Decimal(repr(float(v)))


def dq(v, nd=1):
    """ROUND_HALF_UP 到 nd 位；四捨五入成 0 時不帶負號。"""
    if v is None:
        return None
    x = D(v).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP)
    return abs(x) if x == 0 else x


def fnum(v, nd=1, suf="", sign=False):
    x = dq(v, nd)
    if x is None:
        return "—"
    return (f"{x:+}" if sign else f"{x}") + suf
