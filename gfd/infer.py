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
# 跑過真資料之後改判準要寫在這裡（頁面常駐）。2026-11-28 第一次加（主對話讀報告後要求的六項修正之中改到判準或挑選的部分）；原結果見下面每一條
POST_REG_CHANGES = [
    "2026-11-28（看過結果之後）價格列（S&P 500、10 年殖利率、美元、黃金、日圓）改為「背景（不評等）」：危機段本身就是用 S&P 500 下跌定義的，給等級是循環論證。"
    "原本 S&P 500 與 10 年殖利率顯示「有一點跡象」；價格本來就不算進動作數與純運氣預期，所以推論 1 的整卡等級不變。",
    "2026-11-27（看過結果之後才加，不改任何數字與等級）兩條顯示規則：(a) 修正組裡同一方向占 ≥ 75%、而且 n ≥ 5 的動作列進事實句（這個門檻是看到結果後才定的，它決定哪些事實被點名）；"
    "(b) 13F 合計那時的家數 < 5 家時，在比較旁邊寫出家數。",
    "2026-11-28（看過結果之後新增）修正組逐動作的雙尾符號檢定：持平、不一致、沒資料、共用同一筆不計入 n；n ≥ 3 才檢定；全部動作一起 BH（q＝0.10）；"
    "隨機對照＝每段每個動作的方向隨機翻轉（種子 20261128、2000 次），看校正後成立的動作數落在第幾百分位（中位排名、平手算一半；成立數 > 0 而且 ≥ 第 95＝勝過隨機）。原本的判準對修正組只列 ↑／↓／持平的段數與「全部同向」的等級，沒有逐動作的檢定；原結果保留在矩陣的「修正組」欄。",
    "2026-11-28（看過結果之後，第 3 條的補充）修正組逐動作的等級照一張明確的表給：BH 校正後成立而且整體勝過隨機＝站得住；有做檢定、原始 p ≤ 0.10 但校正後不成立＝有一點跡象；"
    "有做檢定、原始 p > 0.10＝看不出來；n < 3 沒做檢定：全部同向（2/2）＝資料不足（2 段同向），其他＝資料不足。原本 2/2 給「有一點跡象」、11/13（p＝0.022）給「看不出來」，證據強的反而等級低，所以改。"
    "卡片層級：原始 p ≤ 0.10 的動作數超過方向隨機翻轉對照（同樣動作數）的第 95 百分位，修正組整體才算「有一點跡象」，否則「看不出來」（和規格 Q 同一條規則）。危機組的規則不變。",
    "2026-11-28（獨立稽核後修正錯誤）推論 1 的 CFTC 列改用沒有進位的原始值判方向與相減：data/cot/site.json 只新增 crisis[].raw_insts 與 long.pos_raw（既有鍵的值不變）。"
    "原本拿已進位到一位的值和 ±1 門檻比，長債在 1998 LTCM 那段 +0.9997 被判成 ↑（應為持平）；市場合成原本由已取兩位的值相減。推論 3 的 CFTC 讀數也一起改用原始值。",
    "2026-11-28（看過結果之後新增）推論 3 分清楚「機構自己有沒有先動」與「外人當時看不看得到」：每一筆高點前讀數加公布日與 public_before_peak"
    "（13F 年底 ＋ 45 天、Form PF 季末 ＋ 180 天、CFTC 部位日 ＋ 7 天後第一個收盤、波克夏 10-K 申報日，沒有就年底 ＋ 60 天）；"
    "另外並列「只用高點前已公布的讀數」版本（還沒公布的換成當時已公布的最近一筆，13F 用再前一期），隨機對照用同一組抽樣，等級照同一套規則。原版本保留。",
    "2026-11-28（獨立稽核後修正錯誤）推論 3 的 CFTC 公布日原本誤用回測進場延遲（部位日 ＋ 7 天後第一個收盤），因此頁面寫「CFTC 高點前外人看得到 0 筆」是錯的；"
    "改成部位日 ＋ 3 天（當週週五公布），政府停擺期間取 SHUTDOWNS 清單的結束日。「只用高點前已公布的讀數」版本的 CFTC 讀數改取公布日 ≤ 高點的最近一個部位日重算；原版本（機構自己有沒有先動）的數字不變。",
    "2026-11-28（看過結果之後）同一組裡兩段用到同一筆讀數（例：2018 年兩次修正的高點前讀數都是 2017 年底）只算一次，後面那段標「共用同一筆」。"
    "推論 1 的危機組與修正組 k/n、推論 3 的修正組計數因此重算；推論 1 的危機組沒有共用的讀數，k/n 不變。",
    "2026-11-28（看過結果之後，不改數字與等級）推論 4 每一列常駐寫出自己的走向（年底對年底上升幾年；上升年數 ≥ 75%＝「大致逐年上升」）與是不是歷史最高／最低："
    "百分位 100 單獨出現容易被讀成警訊，其實可能只是長期趨勢的最新一點。",
    "2026-11-28（看過結果之後）推論 4 的 13F 合計：那時有資料（PUT÷CALL：有選擇權）的家數 < 5 家的年份不進「自己歷史的百分位」，也不拿來和高點前比"
    "（原本 1999 年 PUT÷CALL 只有 1 家，比值 1404.8 倍留在分布裡）。",
]
PRICE_GRADE = "背景（不評等）"
SIGN_MIN_N = 3                  # 登記後新增：符號檢定 n ≥ 3 才做
SIGN_Q = 0.10
SIGN_SEED = 20261128
SIGN_DRAWS = 2000
SIGN_BEAT_PCT = 95.0
TREND_SHARE = 0.75              # 顯示規則（登記後加）：年底對年底上升的年數 ≥ 75%＝「大致逐年上升」、≤ 25%＝「大致逐年下降」
NOW_MIN_INST = 5                # 登記後更動：13F 合計家數 < 5 的年份不進歷史分布與比較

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


# ═════════════════════════ 以下是實作（判準在上面，跑過真資料後不改） ═════════════════════════
import argparse
import bisect
import datetime as dt
import hashlib
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "infer"
SRC = dict(cot="data/cot/site.json", prof="data/inst13f/profiles.json", hfagg="data/hfagg/site.json", nport="data/nport/site.json")
HOLD_GLOB = "holdings_*.json"
TPE = dt.timezone(dt.timedelta(hours=8))
SEAL_ENV = "GFD_SELFTEST_SEALED"
FORBIDDEN = ("因為", "所以", "可能", "預期", "將會")       # 事實句不准出現的字眼（selftest 檢查）
TECH = ("科技", "通訊與網路媒體")
DEF_CLASSES = ("bond", "cash", "commodity")
NP_FAMS = ("aqr", "man")
LIMITS = [
    "危機（S&P 500 跌 ≥ 30%）只有 3 段：2000–02 .com、2008 金融海嘯、2020 新冠；任何「一致」都只是 2～3 段的描述，不是統計。",
    "各來源的起始年不同，所以每一段能比的來源不同：CFTC 1995 起（舊口徑；對沖基金口徑 2006 起）、13F 1998 起（各家不同）、波克夏資產負債表 2009 起、聯準會 2012Q4～2025Q4（已停更）、Form PF 2013 起、N-PORT 2019Q3 起。2000 與 2008 兩段看不到 Form PF 與 N-PORT。",
    "名目不是風險：期貨、選擇權與交換用名目金額，多空加起來可以超過 100%，也不等於會賠多少。",
    "合計不是任何一家：Form PF 與聯準會是全體對沖基金的合計；13F「11 家合計」也只是這 11 家加起來，各年有資料的家數不同。",
    "看得到的只是公開的那一塊：13F 只有美國上市股票的多頭；N-PORT 只有 AQR、Man 的幾檔公開基金；CFTC 只有期貨。看不到私募帳戶、交換、海外與真正的現金。",
]
TRAPS = [
    "期貨淨部位上升可能只是空單回補（空單變少），不一定是新的做多；美債期貨的空單很大部分是基差交易。",
    "13F 總值下降包含股價下跌：這裡另外列「淨買賣金額」與「科技＋通訊比重的主動變化」（主動 vs 漲跌拆解），才是自己買賣的部分。",
    "Form PF 的比例分母是淨資產，大跌時淨資產自己也在跌：比例上升可能只是分母變小。",
    "CFTC 兩個口徑（對沖基金口徑 2006 起、舊口徑 1995 起）是不同的人，不能接起來；這裡的市場合成一律用舊口徑（每一段同一口徑），逐標的那幾列 2006 年以前是舊口徑、以後是對沖基金口徑。",
]
COT_ROUND_NOTE = ("這一列由 data/cot/site.json 已取兩位小數的週資料相減（原始週資料沒有存在網站檔裡），變化量可能差 0.01，"
                  "進位到一位時末位可能差 0.1；離 ±1 個百分點的持平門檻 0.01 以內的格子方向可能不同。")
ROUND_NOTE = "數字一律從未四捨五入的原始值只進位一次（ROUND_HALF_UP）；變化量＝兩端原始值相減後才進位，所以兩端進位後的差可能和變化量差 0.1。"


def _load(rel, root=ROOT):
    p = pathlib.Path(root) / rel
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _day(iso):
    return dt.date(int(iso[:4]), int(iso[5:7]), int(iso[8:10]))


def _ddays(a, b):
    return (_day(b) - _day(a)).days


def _qend(q):
    y, k = int(q[:4]), int(q[-1])
    return {1: f"{y}-03-31", 2: f"{y}-06-30", 3: f"{y}-09-30", 4: f"{y}-12-31"}[k]


def _qlab(d):
    return f"{d[:4]}Q{(int(d[5:7]) + 2) // 3}"


def _fin(v):
    return isinstance(v, (int, float)) and v == v and v not in (float("inf"), float("-inf"))


# ───────────────────────── 讀資料：每個來源整理成時間序列 ─────────────────────────
# 單一序列：dict(freq, dates, vals, prov)；多家：{機構: 單一序列}。vals 是原始值（未四捨五入），單位寫在 prov.unit。

def _ser(freq, dates, vals, prov):
    keep = [(d, v) for d, v in zip(dates, vals) if _fin(v)]
    return dict(freq=freq, dates=[d for d, _ in keep], vals=[float(v) for _, v in keep], prov=prov)


def load_sources(root=ROOT):
    """回傳 (src, meta)。src[id] 是序列或多家序列；meta 記檔案雜湊與缺什麼。"""
    root = pathlib.Path(root)
    cot, prof, hf, npt = (_load(SRC[k], root) for k in ("cot", "prof", "hfagg", "nport"))
    meta = dict(files={}, missing=[])
    for k, rel in SRC.items():
        p = root / rel
        if p.exists():
            meta["files"][rel] = hashlib.sha256(p.read_bytes()).hexdigest()[:12]
        else:
            meta["missing"].append(rel)
    src = {}
    # CFTC 舊口徑市場合成（每週，淨部位占未平倉比，site.json 存到小數 2 位）
    if cot and cot.get("long"):
        W = cot["long"]["weekly"]
        for m in ("equity", "bond", "fx", "commodity"):
            raw = (cot["long"].get("pos_raw") or {}).get(m)       # 2026-11-28：有原始值就用原始值（沒有進位）；舊檔沒有這個鍵才退回兩位小數
            src[f"cot_{m}"] = _ser("w", W["dates"], raw if raw else W["pos"][m],
                                   dict(src=SRC["cot"], field=f"long.pos_raw.{m}" if raw else f"long.weekly.pos.{m}", unit="個百分點", rounded=not raw,
                                        how="CFTC 舊口徑（非商業＝大型投機客）市場內各標的淨部位占未平倉比的平均"
                                            + ("（原始值，沒有進位）" if raw else "（site.json 存到小數 2 位）")))
            src[f"cotz_long_{m}"] = _ser("w", W["dates"], W["comp"][m], dict(src=SRC["cot"], field=f"long.weekly.comp.{m}", unit="z",
                                         how="舊口徑市場合成 z（各標的 3 年 z 的平均）"))
    if cot and cot.get("weekly"):
        W = cot["weekly"]
        for m in ("equity", "bond", "fx", "commodity"):
            src[f"cotz_{m}"] = _ser("w", W["dates"], W["comp"][m], dict(src=SRC["cot"], field=f"weekly.comp.{m}", unit="z",
                                    how="對沖基金口徑（Leveraged Funds／Managed Money）市場合成 z：市場內各標的淨部位占未平倉比的 3 年 z 分數平均（只用當時以前）"))
    # 13F（年底；每家）
    f13 = {}
    if prof:
        hold = {}
        for hp in sorted((root / "data" / "inst13f").glob(HOLD_GLOB)):
            H = _load(hp.relative_to(root), root)
            if H:
                hold[H.get("key") or hp.stem[len("holdings_"):]] = H
        for I in prof.get("institutions") or []:
            k = I["key"]
            yrs = {}
            for y in I.get("years") or []:
                if y.get("not_q4"):
                    continue
                dc = y.get("decomp") or {}
                sec = dc.get("sectors") or {}
                tech = sum((sec.get(s) or {}).get("active", 0.0) for s in TECH) if sec else None
                yrs[y["year"]] = dict(report=y["report"], eq=y.get("equity"), n_pos=y.get("n_pos"), vs=y.get("vs"),
                                      tech_active=tech if dc else None, flow=dc.get("flow") if dc else None,
                                      tech_w=sum((y.get("sectors") or {}).get(s, 0.0) for s in TECH) if y.get("sectors") else None)
            latest = next((y for y in reversed(I.get("years") or []) if y.get("not_q4")), None)
            for s in ((I.get("five") or {}).get("f13") or {}).get("series") or []:
                w = s.get("w") or {}
                rec = yrs.get(s["year"]) if not s.get("not_q4") else None
                if rec is not None:
                    rec["def_w"] = sum(w.get(c, 0.0) for c in DEF_CLASSES)
                    rec["eq5"] = s.get("eq")
                elif s.get("not_q4") and latest is not None and s.get("report") == latest["report"]:
                    latest = dict(latest, def_w=sum(w.get(c, 0.0) for c in DEF_CLASSES), eq5=s.get("eq"))
            H = hold.get(k)
            for hy in (H or {}).get("years") or []:
                o = hy.get("opts") or {}
                put, call = (o.get("PUT") or {}).get("value") or 0, (o.get("CALL") or {}).get("value") or 0
                tgt = yrs.get(hy["year"]) if not hy.get("not_q4") else (latest if latest is not None and hy.get("report") == latest["report"] else None)
                if tgt is not None:
                    tgt.update(put=put, call=call, put_acc=(hy.get("prov") or {}).get("acc"))
            lat = None
            if latest is not None:
                lat = dict(report=latest["report"], eq=latest.get("equity"), n_pos=latest.get("n_pos"),
                           tech_w=sum((latest.get("sectors") or {}).get(s, 0.0) for s in TECH) if latest.get("sectors") else None,
                           def_w=latest.get("def_w"), eq5=latest.get("eq5"), put=latest.get("put"), call=latest.get("call"))
            f13[k] = dict(label=I["label"], years=yrs, latest=lat)
        # 波克夏資產負債表（年底，2009 起）
        B = next((I for I in prof.get("institutions") or [] if I["key"] == "berkshire"), None)
        bs = ((B or {}).get("five") or {}).get("bs") or {}
        if bs.get("series"):
            src["brk_cash"] = _ser("y", [f"{x['year']}-12-31" for x in bs["series"]],
                                   [100.0 * ((x["pct"].get("cash") or 0.0) + (x["pct"].get("tbills") or 0.0)) for x in bs["series"]],
                                   dict(src=SRC["prof"], field="institutions[berkshire].five.bs.series[].pct.cash＋tbills", unit="%",
                                        how="波克夏年報資產負債表：（現金及約當現金＋短期美國國庫券）÷ 總資產（2016 年度起國庫券分開列）"))
    src["f13"] = f13
    # Form PF 合計（季）與聯準會（季，已停更）
    if hf and hf.get("ok", True) and hf.get("dates"):
        ds = hf["dates"]
        M = {m["id"]: m for m in hf.get("markets") or []}
        pv = lambda f, how: dict(src=SRC["hfagg"], field=f, unit="% 淨資產", how=how)
        if "equity" in M:
            src["pf_eq_long"] = _ser("q", ds, M["equity"]["long"], pv("markets[equity].long", "OFR Form PF 合計：股市多方名目 ÷ 淨資產"))
            src["pf_eq_short"] = _ser("q", ds, M["equity"]["short"], pv("markets[equity].short", "OFR Form PF 合計：股市空方名目 ÷ 淨資產"))
            src["pf_eq_net"] = _ser("q", ds, M["equity"]["net"], pv("markets[equity].net", "OFR Form PF 合計：股市（多 − 空）÷ 淨資產"))
        if "bonds" in M:
            src["pf_bond_net"] = _ser("q", ds, M["bonds"]["net"], pv("markets[bonds].net", "OFR Form PF 合計：債市（多 − 空）÷ 淨資產"))
        if "fx" in M:
            src["pf_fx_net"] = _ser("q", ds, M["fx"]["net"], pv("markets[fx].net", "OFR Form PF 合計：匯市（多 − 空）÷ 淨資產"))
        if hf.get("cash"):
            src["pf_cash"] = _ser("q", ds, hf["cash"]["long"], pv("cash.long", "OFR 九種策略的未設質現金比 × 該策略總資產相加 ÷ 全體淨資產（gfd/hfagg.py 回推）"))
        if hf.get("gne_pct"):
            src["pf_gne"] = _ser("q", ds, hf["gne_pct"], pv("gne_pct", "OFR Form PF 合計：總名目曝險（多＋空）÷ 淨資產"))
        F = hf.get("fed") or {}
        G = {g["id"]: g for g in F.get("groups") or []}
        for gid, sid in (("cash", "fed_cash"), ("treasury", "fed_treasury"), ("equity", "fed_equity")):
            if gid in G and F.get("dates"):
                src[sid] = _ser("q", F["dates"], G[gid]["pct"], dict(src=SRC["hfagg"], field=f"fed.groups[{gid}].pct", unit="% 總資產",
                                how=f"聯準會 Enhanced Financial Accounts 對沖基金資產負債表：{G[gid]['name']} ÷ 總資產（2025Q4 後停更）"))
    # N-PORT（AQR、Man 公開基金，季）
    npf = {}
    if npt:
        for I in npt.get("institutions") or []:
            if I.get("key") not in NP_FAMS or not I.get("family"):
                continue
            rows = I["family"]
            for m in ("equity", "bond", "fx", "commodity"):
                vals = []
                for r in rows:
                    x = (r.get("markets") or {}).get(m) or {}
                    vals.append(100.0 * ((x.get("long") or 0) - (x.get("short") or 0)) / r["nav"] if r.get("nav") else None)
                npf.setdefault(m, {})[I["key"]] = _ser("q", [_qend(r["q"]) for r in rows], vals,
                                                      dict(src=SRC["nport"], field=f"institutions[{I['key']}].family[].markets.{m}", unit="% 淨資產",
                                                           how="這幾檔公開基金的名目曝險（多 − 空）相加 ÷ 淨資產相加"))
    src["nport"] = npf
    return src, dict(meta, cot=cot, prof=prof, hf=hf)


def load_prices(root=ROOT):
    """價格（背景）：系統既有的 Yahoo 日線（gfd/cot.py load_prices，不連網）。"""
    from . import cot as C
    p = C.load_prices(pathlib.Path(root) / "data" / "raw")
    return {k: p.get(("d", s)) for k, s in (("spx", "^GSPC"), ("us10y", "^TNX"), ("dxy", "DX-Y.NYB"), ("gold", "GC=F"), ("jpy", "JPY=X"))}


def _fri(prices, key, tue):
    from . import cot as C
    p = prices.get(key)
    if not p or not p[0]:
        return None
    return C._fri_close(p[0], p[1], tue)


def px_move(prices, key, a, b):
    """價格變化（原始值）：殖利率是 bp，日圓是日圓兌美元（USD/JPY 取倒數）的 %，其他是 %。"""
    x, y = _fri(prices, key, a), _fri(prices, key, b)
    if x is None or y is None or not x or not y:
        return None, None, None
    if key == "us10y":
        return (y - x) * 100.0, x, y
    if key == "jpy":
        return 100.0 * (x / y - 1.0), x, y
    return 100.0 * (y / x - 1.0), x, y


# ───────────────────────── 時點 ─────────────────────────

def _idx_le(dates, day):
    i = bisect.bisect_right(dates, day) - 1
    return i if i >= 0 else None


def seg_points(S, seg):
    """一個序列在一段裡的三個時點（索引；PREREG.points）。回傳 dict(pre, low, post)，沒有就是 None。"""
    ds, f = S["dates"], S["freq"]
    if not ds:
        return dict(pre=None, low=None, post=None)
    if f == "w":
        def at(day):
            if not day:
                return None
            i = _idx_le(ds, day)
            return i if i is not None and ds[i] == day else None
        aft = seg.get("after") or {}
        return dict(pre=at(seg.get("pre_rep")), low=at(seg.get("trough_rep")), post=at(aft.get("date")) if aft.get("weeks", 0) > 0 else None)
    pre = bisect.bisect_left(ds, seg["start"]) - 1
    pre = pre if pre >= 0 else None
    tr = seg["trough_date"]
    tol = PREREG["low_tol_days"][f]
    cand = [(abs(_ddays(tr, d)), j) for j, d in enumerate(ds) if (pre is None or j > pre) and abs(_ddays(tr, d)) <= tol]
    low = min(cand)[1] if cand and pre is not None else None
    cut = (_day(tr) + dt.timedelta(days=PREREG["post_days"])).isoformat()
    post = bisect.bisect_left(ds, cut)
    if low is not None and post <= low:
        post = low + 1
    post = post if post < len(ds) and pre is not None else None
    return dict(pre=pre, low=low, post=post)


# ───────────────────────── 13F：兩個年底之間的量 ─────────────────────────

def f13_ok(rec):
    return rec is not None and (rec.get("n_pos") or 0) >= PREREG["f13_min_pos"]


def f13_span(yrs, y0, y1, what):
    """13F 一家從 y0 年底到 y1 年底的量（原始值）：value＝總值變化 %、flow＝淨買賣合計占 y0 股票部位 %、tech＝科技＋通訊主動變化（個百分點）、
    def＝看穿 ETF 防禦類比例變化（個百分點）、put＝PUT 占 PUT＋CALL 的變化（個百分點）。沒資料＝None。"""
    if y0 is None or y1 is None or y1 <= y0:
        return None
    a, b = yrs.get(y0), yrs.get(y1)
    if not f13_ok(a) or not f13_ok(b):
        return None
    if what == "value":
        return 100.0 * (b["eq"] / a["eq"] - 1.0) if a.get("eq") and b.get("eq") else None
    if what in ("flow", "tech"):
        tot = 0.0
        for y in range(y0 + 1, y1 + 1):
            r = yrs.get(y)
            if not f13_ok(r) or r.get("vs") != y - 1 or not f13_ok(yrs.get(y - 1)):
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


F13_WHAT = dict(f13_value="value", f13_flow="flow", f13_tech="tech", f13_def="def", f13_put="put")


def _yr(iso):
    return int(iso[:4]) if iso else None


def f13_points(seg):
    """13F 的段前／低點附近／段後年底（同 seg_points 的年資料規則，用一條虛擬的年底序列）。"""
    ds = [f"{y}-12-31" for y in range(1990, 2031)]
    P = seg_points(dict(freq="y", dates=ds, vals=[0.0] * len(ds)), seg)
    return {k: (_yr(ds[v]) if v is not None and ds[v] <= dt.date.today().isoformat() else None) for k, v in P.items()}


# ───────────────────────── 推論 1：大跌時錢往哪裡移 ─────────────────────────

def _cell(d, thr, **kw):
    return dict(dir=direction(d, thr), d=d, **kw)


def _multi_cell(per, thr):
    """多家的格子：per＝{機構: 變化量或 None}。"""
    dirs = {k: direction(v, thr) for k, v in per.items()}
    md, cnt, n = majority(list(dirs.values()))
    return dict(dir=md, n_inst=n, cnt=cnt, per={k: dict(d=v, dir=dirs[k]) for k, v in per.items() if v is not None})


def action_cells(src, seg, aid, kind, thr_key, cot_site=None):
    """一個動作在一段的格子：pre→低點 與 pre→段後 兩個變化。"""
    thr = PREREG["flat"][thr_key]
    if kind == "cftc" and aid in ("cot_equity", "cot_bond", "cot_fx", "cot_commodity"):
        S = src.get(aid)
        if not S:
            return None
        P = seg_points(S, seg)
        v = S["vals"]
        if P["pre"] is None or P["low"] is None:
            return dict(dir=None, why="這一段沒有對得上的部位日")
        out = _cell(v[P["low"]] - v[P["pre"]], thr, a=v[P["pre"]], b=v[P["low"]], da=S["dates"][P["pre"]], db=S["dates"][P["low"]])
        if P["post"] is not None:
            out.update(d_post=v[P["post"]] - v[P["pre"]], dc=S["dates"][P["post"]], dir_post=direction(v[P["post"]] - v[P["pre"]], thr))
        return out
    if kind == "cftc":
        x = (seg.get("insts") or {}).get(aid[4:])
        xr = (seg.get("raw_insts") or {}).get(aid[4:])         # 2026-11-28：用沒有進位的原始值判方向與相減
        if xr:
            return _cell(xr["b"] - xr["a"], thr, a=xr["a"], b=xr["b"], da=seg["pre_rep"], db=seg["trough_rep"], basis=seg.get("basis"), raw=True)
        if not x or x.get("d") is None:
            return dict(dir=None, why="這一段沒有這個標的")
        return _cell(x["d"], thr, a=x.get("a"), b=x.get("b"), da=seg["pre_rep"], db=seg["trough_rep"], basis=seg.get("basis"), raw=False)
    if kind == "13f":
        P = f13_points(seg)
        what = F13_WHAT[aid]
        per = {k: f13_span(I["years"], P["pre"], P["low"], what) for k, I in src.get("f13", {}).items()}
        c = _multi_cell(per, thr)
        c.update(ya=P["pre"], yb=P["low"])
        perp = {k: f13_span(I["years"], P["pre"], P["post"], what) for k, I in src.get("f13", {}).items()}
        cp = _multi_cell(perp, thr)
        c.update(dir_post=cp["dir"], cnt_post=cp["cnt"], n_post=cp["n_inst"], yc=P["post"])
        if not c["n_inst"]:
            c["why"] = ("年底資料離低點超過 183 天" if P["low"] is None else "這幾年沒有可比的 13F")
        return c
    if kind == "nport":
        m = aid[3:]
        fams = (src.get("nport") or {}).get(m) or {}
        per, perp, dd = {}, {}, {}
        for k, S in fams.items():
            P = seg_points(S, seg)
            v = S["vals"]
            per[k] = v[P["low"]] - v[P["pre"]] if P["pre"] is not None and P["low"] is not None else None
            perp[k] = v[P["post"]] - v[P["pre"]] if P["pre"] is not None and P["post"] is not None else None
            if per[k] is not None:
                dd[k] = (S["dates"][P["pre"]], S["dates"][P["low"]])
        c = _multi_cell(per, thr)
        c["dates"] = dd
        c["dir_post"] = _multi_cell(perp, thr)["dir"]
        if not c["n_inst"]:
            c["why"] = "N-PORT 2019Q3 起"
        return c
    S = src.get(aid)
    if not S:
        return dict(dir=None, why="沒有這個來源")
    P = seg_points(S, seg)
    v = S["vals"]
    if P["pre"] is None or P["low"] is None:
        first = S["dates"][0] if S["dates"] else "—"
        return dict(dir=None, why=(f"資料 {first[:4]} 起" if S["dates"] and seg["start"] <= first else "低點附近沒有一筆（離低點太遠）" if P["pre"] is not None else "沒有段前的資料"))
    out = _cell(v[P["low"]] - v[P["pre"]], thr, a=v[P["pre"]], b=v[P["low"]], da=S["dates"][P["pre"]], db=S["dates"][P["low"]])
    if P["post"] is not None:
        out.update(d_post=v[P["post"]] - v[P["pre"]], dc=S["dates"][P["post"]], dir_post=direction(v[P["post"]] - v[P["pre"]], thr))
    return out


def price_cells(prices, seg):
    out = {}
    for pid, _, thr_key in PRICES:
        key = pid[3:]
        d, a, b = px_move(prices, key, seg["pre_rep"], seg["trough_rep"])
        c = _cell(d, PREREG["flat"][thr_key], a=a, b=b, da=seg["pre_rep"], db=seg["trough_rep"])
        aft = seg.get("after") or {}
        if aft.get("weeks", 0) > 0:
            dp, _, _ = px_move(prices, key, seg["pre_rep"], aft["date"])
            c.update(d_post=dp, dir_post=direction(dp, PREREG["flat"][thr_key]), dc=aft["date"])
        if d is None:
            c["why"] = "沒有價格"
        out[pid] = c
    return out


def _seg_meta(seg):
    return dict(id=seg["id"], name=seg["name"], group=seg["group"], dd=seg["dd"], peak=seg.get("peak_date"), start=seg["start"],
                trough=seg["trough_date"], pre_rep=seg["pre_rep"], trough_rep=seg["trough_rep"], post_rep=(seg.get("after") or {}).get("date"),
                basis=seg.get("basis"))


def _fmt_d(aid_or_unit, d):
    """變化量的文字（從原始值進位一次）。"""
    if d is None:
        return "—"
    if aid_or_unit == "bp":
        return fnum(d, 0, "bp", sign=True)
    if aid_or_unit == "%":
        return fnum(d, 1, "%", sign=True)
    return fnum(d, 1, " 個百分點", sign=True)


def _unit_of(aid):
    if aid in ("f13_value", "f13_flow", "px_spx", "px_dxy", "px_gold", "px_jpy"):
        return "%"
    if aid == "px_us10y":
        return "bp"
    return "pp"


def _txt_cell(aid, c):
    """格子的一句（事實）：方向＋變化量；多家格子寫各方向家數。"""
    if not c or c.get("dir") is None:
        return "沒資料" + (f"（{c['why']}）" if c and c.get("why") else "")
    if "cnt" in c:
        k = c["cnt"]
        return f"{c['dir']}（↑{k['↑']}／↓{k['↓']}／持平{k['持平']}，共 {c['n_inst']} 家）"
    return f"{c['dir']} {_fmt_d(_unit_of(aid), c['d'])}"


def _cell_key(c):
    """同一筆讀數的鍵：年／季／週序列用 (段前日, 低點日)，13F 用 (段前年, 低點年)，N-PORT 用各家日期。沒資料＝None。"""
    if not c or c.get("dir") is None:
        return None
    if "ya" in c:
        return ("y", c.get("ya"), c.get("yb"))
    if "dates" in c:
        return ("np", tuple(sorted((k, tuple(v)) for k, v in (c.get("dates") or {}).items())))
    return ("d", c.get("da"), c.get("db"))


def _dedup_dirs(r, ids):
    """登記後更動 3（2026-11-28）：同一組裡兩段用到同一筆讀數（例：年資料兩段共用同一個年底）時只算一次；後面那段標「共用同一筆」、方向當沒資料。"""
    seen, out = {}, []
    for i in ids:
        c = r["cells"][i]
        k = _cell_key(c)
        if k is not None and k in seen:
            c["shared_with"] = seen[k]
            out.append(None)
            continue
        if k is not None:
            seen[k] = i
        out.append((c or {}).get("dir"))
    return out


def binom_two_sided(k, n):
    """雙尾符號檢定（p＝0.5）：2 × P(X ≥ max(k, n−k))，上限 1。"""
    import math
    if n <= 0:
        return None
    m = max(k, n - k)
    tail = sum(math.comb(n, j) for j in range(m, n + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def bh_flags(ps, q):
    """Benjamini–Hochberg：回傳每個 p 是否在 q 之下成立（None 不參加）。"""
    idx = [i for i, p in enumerate(ps) if p is not None]
    m = len(idx)
    order = sorted(idx, key=lambda i: ps[i])
    cut = 0
    for rank, i in enumerate(order, 1):
        if ps[i] <= q * rank / m:
            cut = rank
    ok = set(order[:cut])
    return [(i in ok) if ps[i] is not None else None for i in range(len(ps))]


CORR_GRADE_TABLE = [
    ("BH 校正後成立，而且整體勝過隨機對照", "站得住"),
    ("有做檢定（n ≥ 3）、原始 p ≤ 0.10 但校正後不成立", "有一點跡象"),
    ("有做檢定、原始 p > 0.10", "看不出來"),
    ("n < 3 沒做檢定、全部同向（例 2/2）", "資料不足（2 段同向）"),
    ("n < 3 沒做檢定、其他", "資料不足"),
]
SIGN_RAW_P = 0.10


def corr_grade(x, beats):
    """修正組逐動作的等級（CORR_GRADE_TABLE，2026-11-28 登記後更動）。"""
    if x["p"] is None:
        return "資料不足（2 段同向）" if x["n"] >= 2 and x["k"] == x["n"] else "資料不足"
    if x["bh"] and beats:
        return "站得住"
    if x["p"] <= SIGN_RAW_P:
        return "有一點跡象"
    return "看不出來"


def sign_tests(rows, ids):
    """登記後新增（2026-11-28，POST_REG_CHANGES）：修正組逐動作的雙尾符號檢定（持平、不一致、沒資料、共用同一筆不計入 n），
    全部動作一起 BH（q＝0.10）；隨機對照＝每段每個動作的方向隨機翻轉（種子 SIGN_SEED、SIGN_DRAWS 次），看「校正後成立的動作數」落在第幾百分位。"""
    import numpy as np
    T = []
    for r in rows:
        dirs = [d for d in _dedup_dirs(r, ids) if d in ("↑", "↓")]
        up = sum(1 for d in dirs if d == "↑")
        n = len(dirs)
        T.append(dict(id=r["id"], name=r["name"], n=n, up=up, down=n - up, k=max(up, n - up) if n else 0,
                      dir=("↑" if up > n - up else "↓" if n - up > up else "平手") if n else None,
                      p=binom_two_sided(up, n) if n >= SIGN_MIN_N else None))
    flags = bh_flags([x["p"] for x in T], SIGN_Q)
    for x, f in zip(T, flags):
        x["bh"] = f
    obs = sum(1 for f in flags if f)
    rng = np.random.default_rng(SIGN_SEED)
    null, null_raw = [], []
    for _ in range(SIGN_DRAWS):
        ps = []
        for x in T:
            if x["p"] is None:
                ps.append(None)
                continue
            u = int(rng.binomial(x["n"], 0.5))
            ps.append(binom_two_sided(u, x["n"]))
        null.append(sum(1 for f in bh_flags(ps, SIGN_Q) if f))
        null_raw.append(sum(1 for v in ps if v is not None and v <= SIGN_RAW_P))
    pct = 100.0 * (sum(1 for v in null if v < obs) + 0.5 * sum(1 for v in null if v == obs)) / len(null)   # 中位排名：平手算一半
    beats = obs > 0 and pct >= SIGN_BEAT_PCT
    for x in T:
        x["grade"] = corr_grade(x, beats)
        x["p_txt"] = fnum(x["p"], 3) if x["p"] is not None else "—"
        x["kn"] = f"{x['k']}/{x['n']}（{x['dir']}）" if x["n"] else "0/0"
    tested = sum(1 for x in T if x["p"] is not None)
    raw_obs = sum(1 for x in T if x["p"] is not None and x["p"] <= SIGN_RAW_P)
    raw_p95 = float(np.percentile(null_raw, 95))
    card = "有一點跡象" if raw_obs > raw_p95 else "看不出來"
    card_text = (f"修正組整體：原始 p ≤ {SIGN_RAW_P} 的動作 {raw_obs} 個；方向隨機翻轉對照（同樣 {tested} 個動作、{SIGN_DRAWS} 次）的第 95 百分位是 "
                 f"{fnum(raw_p95, 1)} 個，中位數 {fnum(float(np.median(null_raw)), 0)} 個；{'超過' if card == '有一點跡象' else '沒有超過'}，整體等級：{card}。")
    return dict(rows=T, m=tested, raw_obs=raw_obs, raw_p95=raw_p95, raw_null_med=float(np.median(null_raw)), card_grade=card, card_text=card_text,
                grade_table=[dict(rule=a, grade=b) for a, b in CORR_GRADE_TABLE], n_sig=obs, null_pct=pct, beats=beats, null_max=max(null), null_med=float(np.median(null)),
                q=SIGN_Q, seed=SIGN_SEED, draws=SIGN_DRAWS,
                text=(f"修正組 {len(ids)} 段、資金動作一共比了 {tested} 個（同向次數 n ≥ {SIGN_MIN_N} 才檢定）：雙尾符號檢定＋BH（q＝{SIGN_Q}）後成立 {obs} 個；"
                      f"隨機翻轉方向 {SIGN_DRAWS} 次（種子 {SIGN_SEED}），成立個數的中位數 {fnum(float(np.median(null)), 0)}、最多 {max(null)}，"
                      f"實際的 {obs} 個落在第 {fnum(pct, 0)} 百分位（平手算一半）；隨機至少一樣多的比例 {fnum(100.0 * sum(1 for v in null if v >= obs) / len(null), 0)}%。"))


def infer_moves(src, prices, cot):
    segs = [s for s in (cot or {}).get("crisis") or [] if s.get("group") in ("crisis", "correction")]
    segs.sort(key=lambda s: s["start"])
    rows = []
    for aid, kind, name, thr_key in ACTIONS:
        cells = {s["id"]: action_cells(src, s, aid, kind, thr_key) for s in segs}
        rows.append(dict(id=aid, kind=kind, name=name, thr=PREREG["flat"][thr_key], unit=_unit_of(aid), cells=cells))
    pcells = {s["id"]: price_cells(prices, s) for s in segs}
    prow = [dict(id=pid, kind="price", name=nm, thr=PREREG["flat"][tk], unit=_unit_of(pid), cells={sid: pcells[sid][pid] for sid in pcells})
            for pid, nm, tk in PRICES]
    groups = {}
    for g in ("crisis", "correction"):
        ids = [s["id"] for s in segs if s["group"] == g]
        for r in rows + prow:
            dirs = _dedup_dirs(r, ids)
            got = [d for d in dirs if d is not None]
            cnt = {k: sum(1 for d in got if d == k) for k in ("↑", "↓", "持平", "不一致")}
            ok, dd, n = consistent(dirs)
            r.setdefault("sum", {})[g] = dict(n=n, cnt=cnt, consistent=ok, dir=dd, n_seg=len(ids),
                                               kn=(f"{max(cnt['↑'], cnt['↓'])}/{n}" if n else "0/0"),
                                               top=("↑" if cnt["↑"] > cnt["↓"] else "↓" if cnt["↓"] > cnt["↑"] else "持平" if cnt["持平"] and not (cnt["↑"] or cnt["↓"]) else "平手"),
                                               shared=[i for i in ids if (r["cells"][i] or {}).get("shared_with")])
            # 2026-11-28 登記後更動 1：價格列只當背景，不評等、不算進動作數
            r["sum"][g]["grade"] = PRICE_GRADE if r["kind"] == "price" else grade(n, ok)
        groups[g] = ids
    # 整卡等級（PREREG.chance）：危機組（只算資金動作，價格不算）
    ns = [r["sum"]["crisis"]["n"] for r in rows]
    n_cons = sum(1 for r in rows if r["sum"]["crisis"]["consistent"])
    n_comp = sum(1 for n in ns if n >= 2)
    exp = chance_expect(ns)
    card_grade = "資料不足" if n_comp < 1 else ("有一點跡象" if n_cons > exp else "看不出來")
    corr_test = sign_tests(rows, groups["correction"])
    # 跌 50%／70%
    big = [s for s in segs if (s.get("dd") or 0) >= PREREG["dd50"]]
    huge = [s for s in segs if (s.get("dd") or 0) >= PREREG["dd70"]]
    dd50 = dict(thr=PREREG["dd50"], segs=[_seg_meta(s) for s in big], rows=[])
    for r in rows + prow:
        vals = [(s["id"], (r["cells"][s["id"]] or {}).get("d")) for s in big]
        dirs = [(r["cells"][s["id"]] or {}).get("dir") for s in big]
        got = [v for _, v in vals if v is not None]
        if not any(d is not None for d in dirs):
            continue                      # 兩段都沒資料的來源不列（例：Form PF、N-PORT 2013／2019 起）
        if r["kind"] in ("13f", "nport"):
            dd50["rows"].append(dict(id=r["id"], name=r["name"], kind=r["kind"], unit=r["unit"], multi=True,
                                     cells={s["id"]: _txt_cell(r["id"], r["cells"][s["id"]]) for s in big}, n=sum(1 for d in dirs if d is not None)))
            continue
        dd50["rows"].append(dict(id=r["id"], name=r["name"], kind=r["kind"], unit=r["unit"], multi=False,
                                 vals={sid: v for sid, v in vals}, lo=min(got) if got else None, hi=max(got) if got else None, n=len(got),
                                 dirs=dirs, same=len(got) >= 2 and len(set(d for d in dirs if d)) == 1,
                                 text=(f"{_fmt_d(r['unit'], min(got))}～{_fmt_d(r['unit'], max(got))}" if len(got) >= 2 else _fmt_d(r["unit"], got[0]) if got else "沒資料")))
    dd70 = dict(thr=PREREG["dd70"], n=len(huge), segs=[_seg_meta(s) for s in huge],
                text=("樣本裡沒有跌幅 ≥ 65% 的段（資料 1995 年起；1929 年那種跌法不在資料內）：沒有樣本，無法推論，也不外插。" if not huge
                      else f"跌幅 ≥ 65% 的有 {len(huge)} 段。"))
    if not huge:
        dd70["answer"] = "沒有樣本，無法推論"
    return dict(segs=[_seg_meta(s) for s in segs], groups=groups, rows=rows, prices=prow, n_cons=n_cons, n_comp=n_comp, expect=exp,
                grade=card_grade, dd50=dd50, dd70=dd70, corr_test=corr_test)


# ───────────────────────── 推論 3：大跌之前，機構有沒有先動 ─────────────────────────

def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def pct_rank(null, x):
    """x 在隨機分布裡的百分位：≤ x 的比例 × 100（原始值）。"""
    if x is None or not null:
        return None
    return 100.0 * sum(1 for v in null if v <= x) / len(null)


def draw_null(pool, key):
    """從可抽的讀數裡抽 DRAWS 次（有放回；種子＝(SEED, 量的序號)，可重現）。"""
    import numpy as np
    if not pool:
        return []
    rng = np.random.default_rng([SEED, key])
    idx = rng.integers(0, len(pool), size=DRAWS)
    return [pool[int(i)] for i in idx]


def _far(day, peaks, days):
    return all(abs(_ddays(day, p)) > days for p in peaks)


def lead_series_reading(S, peak, back, pub=None):
    """單一序列：高點（含）以前最後一筆 vs 往前 back 筆（週／季）或 back 年（年）。回傳 (變化, 日期 a, 日期 b)。
    pub＝公布日函式（2026-11-28 登記後新增「只用高點前已公布的讀數」版本）：給了就往前退到公布日 ≤ 高點的那一筆。"""
    ds, v = S["dates"], S["vals"]
    i = _idx_le(ds, peak)
    if i is None:
        return None, None, None
    if S["freq"] in ("y", "q") and ds[i] == peak:
        i -= 1
    if pub is not None:
        while i >= 0 and pub(ds[i]) > peak:
            i -= 1
    if i < 0:
        return None, None, None
    if S["freq"] == "y":
        tgt = f"{int(ds[i][:4]) - back}-12-31"
        j = ds.index(tgt) if tgt in ds else None
    else:
        j = i - back if i - back >= 0 else None
        if j is not None and S["freq"] == "q" and _qlab(ds[j]) != _qlab_shift(ds[i], -back):
            j = None             # 中間缺季（例如 2013Q2）就不算
    if j is None:
        return None, None, None
    return v[i] - v[j], ds[j], ds[i]


# ───────────────────────── 公布日（2026-11-28 登記後新增：機構自己有沒有先動 vs 外人當時看不看得到） ─────────────────────────
PUB_RULES = dict(
    f13="13F：季末（這裡是年底）＋ 45 天",
    pf=f"Form PF（OFR 合計）：季末 ＋ {180} 天（規格 Q 登記的延遲）",
    cot=("CFTC：部位日（週二）＋ 3 天＝當週週五公布；部位日落在政府停擺期間（gfd/cot.py SHUTDOWNS）的，公布日取停擺清單記的結束日（補發的確切日期沒有查證，這是最早可能的日子）；"
         "清單沒有涵蓋的假日延後（例：週五假日延到下週一）不處理。這是公布日，和「熱錢部位」檢定卡用的回測進場延遲（部位日 ＋ 7 天後第一個收盤）是兩件事"),
    brk="波克夏：當年度 10-K 的申報日（快取的 SEC submissions）；查不到申報日的年度用年底 ＋ 60 天（表上標明）",
)
PF_LAG_DAYS = 180
F13_LAG_DAYS = 45
COT_PUB_DAYS = 3                # CFTC 週二部位、當週週五公布（2026-11-28 稽核後修正：原本誤用回測進場延遲 ＋ 7 天）
BRK_FALLBACK_DAYS = 60


def _plus(day, n):
    return (_day(day) + dt.timedelta(days=n)).isoformat()


def make_pub(kind, trade_days=None, brk_filed=None):
    """回傳 公布日(讀數日期) 的函式。"""
    if kind == "f13":
        return lambda d: _plus(d, F13_LAG_DAYS)
    if kind == "pf":
        return lambda d: _plus(d, PF_LAG_DAYS)
    if kind == "cot":
        from . import cot as CT
        def f(d):
            x = _plus(d, COT_PUB_DAYS)
            for a, b, _ in CT.SHUTDOWNS:          # 停擺期間：公布日取清單記的結束日
                if a <= d <= b:
                    x = max(x, b)
            return x
        return f
    if kind == "brk":
        fl = brk_filed or {}
        return lambda d: fl.get(int(d[:4])) or _plus(d, BRK_FALLBACK_DAYS)
    raise ValueError(kind)


def load_brk_filed():
    """波克夏 10-K 申報日 {年度: 申報日}（快取的 submissions，不連網）；讀不到就是空的（改用年底 ＋ 60 天）。"""
    try:
        from . import brk_bs as BB
        return {r["year"]: r["filed"] for r in BB.tenks()}
    except Exception:  # noqa: BLE001
        return {}


def _qlab_shift(d, k):
    y, q = int(d[:4]), (int(d[5:7]) + 2) // 3
    t = y * 4 + (q - 1) + k
    return f"{t // 4}Q{t % 4 + 1}"


def _ye_before(peak):
    y = int(peak[:4])
    return y - 1 if peak[5:] != "12-31" else y


def _lead_grade(rows, want):
    cr = [r for r in rows if r["group"] == "crisis"]
    ok, dd, n = consistent([r["dir"] for r in cr])
    pcts = [r["pct"] for r in cr if r.get("pct") is not None]
    mp = sum(pcts) / len(pcts) if pcts else None
    lo, hi = PREREG["separable"]
    sep = None if mp is None else (mp <= lo or mp >= hi)
    co = [r for r in rows if r["group"] == "correction"]
    seen = {}
    for r in co:                    # 登記後更動：同一筆讀數（例：2018 兩次修正都用 2017 年底）只算一次
        key = (r.get("ya"), r.get("yb"), r.get("da"), r.get("db"))
        if r["dir"] is not None and key in seen:
            r["shared_with"] = seen[key]
        elif r["dir"] is not None:
            seen[key] = r["id"]
    cd = [r["dir"] for r in co if r["dir"] is not None and not r.get("shared_with")]
    return dict(n_crisis=n, consistent=ok, dir=dd, mean_pct=mp, separable=sep, grade=grade(n, ok, separable=sep), leave=(ok and dd == want),
                corr=dict(n=len(cd), leave=sum(1 for d in cd if d == want), other=sum(1 for d in cd if d != want)))


def _card(ms, key=None):
    G = [m if key is None else m[key] for m in ms]
    comp = [g for g in G if g["n_crisis"] >= 2]
    good = [g for g in comp if g["grade"] == "有一點跡象" and g["leave"]]
    return len(comp), len(good), ("資料不足" if len(comp) < 2 else ("有一點跡象" if len(good) * 2 >= len(comp) else "看不出來"))


def infer_lead(src, cot, trade_days=None, brk_filed=None, keep=None):
    """keep＝dict 時把每個量的隨機對照抽樣存進 keep[量 id]（只給圖用，2026-11-28 新增；不影響回傳值）。"""
    segs = sorted([s for s in (cot or {}).get("crisis") or [] if s.get("peak_date")], key=lambda s: s["peak_date"])
    peaks = [dict(id=s["id"], name=s["name"], group=s["group"], peak=s["peak_date"], dd=s["dd"]) for s in segs]
    pdays = [p["peak"] for p in peaks]
    f13 = src.get("f13") or {}
    out = []
    for li, (lid, name, want) in enumerate(LEAD):
        rows, rows_pub, pool = [], [], []
        if lid.startswith("l_f13"):
            what = {"l_f13_tech": "tech", "l_f13_def": "def", "l_f13_put": "put"}[lid]
            thr = PREREG["flat"]["putshare_pp" if what == "put" else "share_pp"]
            pub = make_pub("f13")
            cut = "↓" if want == "↓" else "↑"     # 「先離開」的方向

            def f13_row(p, y0, with_post):
                pre = {k: f13_span(I["years"], y0 - 1, y0, what) for k, I in f13.items()}
                dpre = {k: direction(v, thr) for k, v in pre.items() if v is not None}
                md, cnt, n = majority(list(dpre.values()))
                r = dict(p, ya=y0 - 1, yb=y0, n=n, cnt=cnt, dir=md, stat=_median([v for v in pre.values() if v is not None]),
                         first=sum(1 for k in dpre if dpre[k] == cut), per={k: dict(pre=pre[k]) for k in pre if pre[k] is not None},
                         public_date=pub(f"{y0}-12-31"), pub_rule=PUB_RULES["f13"])
                r["public_before_peak"] = r["public_date"] <= p["peak"]
                if with_post:
                    post = {k: f13_span(I["years"], y0, y0 + 1, what) for k, I in f13.items()}
                    dpost = {k: direction(v, thr) for k, v in post.items() if v is not None}
                    both = [k for k in dpre if k in dpost]
                    r.update(yc=y0 + 1, after_only=sum(1 for k in both if dpre[k] != cut and dpost[k] == cut),
                             neither=sum(1 for k in both if dpre[k] != cut and dpost[k] != cut), n_both=len(both))
                    for k in r["per"]:
                        r["per"][k]["post"] = post.get(k)
                return r
            for p in peaks:
                y0 = _ye_before(p["peak"])
                rows.append(f13_row(p, y0, True))
                y1 = y0
                while pub(f"{y1}-12-31") > p["peak"]:
                    y1 -= 1
                rows_pub.append(f13_row(p, y1, False))
            for y in sorted({y for I in f13.values() for y in I["years"]}):
                if not _far(f"{y}-12-31", pdays, 365):
                    continue
                vals = [v for v in (f13_span(I["years"], y - 1, y, what) for I in f13.values()) if v is not None]
                if len(vals) >= 2:
                    pool.append(_median(vals))
        else:
            if lid == "l_brk_cash":
                S, back, thr, gap, pub, rule = src.get("brk_cash"), PREREG["lead"]["brk_years"], PREREG["flat"]["share_pp"], 365, make_pub("brk", brk_filed=brk_filed), "brk"
            elif lid in ("l_pf_eq_net", "l_pf_cash"):
                S, back, thr, gap, pub, rule = src.get(lid[2:]), PREREG["lead"]["pf_quarters"], PREREG["flat"]["share_pp"], 183, make_pub("pf"), "pf"
            else:
                S, back, thr, gap, pub, rule = src.get("cot_equity"), (13 if lid == "l_cot13" else 26), PREREG["flat"]["cftc_pp"], 26 * 7, make_pub("cot", trade_days), "cot"
            for p in peaks:
                for version, lst in ((None, rows), (pub, rows_pub)):
                    d, a, b = lead_series_reading(S, p["peak"], back, pub=version) if S else (None, None, None)
                    r = dict(p, d=d, da=a, db=b, dir=direction(d, thr), stat=d, pub_rule=PUB_RULES[rule])
                    if b:
                        r["public_date"] = pub(b)
                        r["public_before_peak"] = r["public_date"] <= p["peak"]
                        if rule == "brk":
                            r["pub_fallback"] = int(b[:4]) not in (brk_filed or {})
                    lst.append(r)
            if S:
                for k in range(len(S["dates"])):
                    day = S["dates"][k]
                    if not _far(day, pdays, gap):
                        continue
                    d, _, _ = lead_series_reading(S, (_day(day) + dt.timedelta(days=1)).isoformat() if S["freq"] != "w" else day, back)
                    if d is not None:
                        pool.append(d)
        null = draw_null(pool, li)
        if keep is not None:
            keep[lid] = null
        for r in rows + rows_pub:
            r["pct"] = pct_rank(null, r.get("stat"))
        G = _lead_grade(rows, want)
        GP = _lead_grade(rows_pub, want)
        have = [r for r in rows if r.get("dir") is not None]
        out.append(dict(id=lid, name=name, want=want, rows=rows, rows_pub=rows_pub, n_pool=len(pool), n_null=len(null), pub=GP,
                        n_read=len(have), n_public=sum(1 for r in have if r.get("public_before_peak")), **G))
    n_comp, n_good, card = _card(out)
    pc, pg, card_pub = _card(out, "pub")
    n_read = sum(m["n_read"] for m in out)
    n_public = sum(m["n_public"] for m in out)
    by = {}
    for m in out:
        k = "13F" if m["id"].startswith("l_f13") else "波克夏" if m["id"] == "l_brk_cash" else "Form PF" if m["id"].startswith("l_pf") else "CFTC"
        a = by.setdefault(k, [0, 0])
        a[0] += m["n_public"]
        a[1] += m["n_read"]
    pub_count_txt = (f"{n_read} 筆高點前讀數裡，高點前外人看得到（已公布）的有 {n_public} 筆："
                     + "、".join(f"{k} {a}/{b}" for k, (a, b) in by.items()) + "。")
    return dict(peaks=peaks, measures=out, n_comp=n_comp, n_good=n_good, grade=card, n_comp_pub=pc, n_good_pub=pg, grade_pub=card_pub,
                n_read=n_read, n_public=n_public, pub_by=by, pub_count_txt=pub_count_txt, pub_rules=PUB_RULES,
                scope=("這一節問的是機構自己有沒有先動（部位日期早於高點），不是外人當時看不看得到。13F 在季末後 45 天才公布、Form PF 約半年後才公布（登記的延遲），"
                       "所以即使機構先動了，外人在高點前多半看不到——能不能靠公開資料跟上，見「熱錢領先還是落後」那張卡的公布後版本。"))


# ───────────────────────── 推論 4：現在的位置 ─────────────────────────

def f13_agg(f13):
    """11 家 13F 合計（年底＋最新一季）：{日期: dict(tech, def, pc, n, insts)}。分子分母都是有資料各家相加。"""
    by = {}
    for k, I in f13.items():
        recs = [(r["report"], r) for y, r in I["years"].items()] + ([(I["latest"]["report"], I["latest"])] if I.get("latest") else [])
        for d, r in recs:
            if not f13_ok(r) or not r.get("eq"):
                continue
            b = by.setdefault(d, dict(eq=0.0, tech=0.0, eq5=0.0, dfn=0.0, put=0.0, call=0.0, insts=[], n_t=0, n_d=0, n_o=0))
            b["insts"].append(k)
            if r.get("tech_w") is not None:
                b["eq"] += r["eq"]
                b["tech"] += r["eq"] * r["tech_w"]
                b["n_t"] += 1
            if r.get("def_w") is not None and r.get("eq5"):
                b["eq5"] += r["eq5"]
                b["dfn"] += r["eq5"] * r["def_w"]
                b["n_d"] += 1
            if r.get("put") is not None:
                b["put"] += r.get("put") or 0
                b["call"] += r.get("call") or 0
                b["n_o"] += 1 if (r.get("put") or 0) + (r.get("call") or 0) > 0 else 0
    out = {}
    for d, b in sorted(by.items()):
        out[d] = dict(tech=100.0 * b["tech"] / b["eq"] if b["eq"] else None, dfn=100.0 * b["dfn"] / b["eq5"] if b["eq5"] else None,
                      pc=b["put"] / b["call"] if b["call"] else None, n=len(b["insts"]), insts=sorted(b["insts"]), n_opt=b["n_o"],
                      put=b["put"], call=b["call"])
    return out


def _hist_pct(vals, x):
    """x 在自己歷史（含自己）裡的百分位：≤ x 的比例 × 100。"""
    v = [a for a in vals if a is not None]
    return 100.0 * sum(1 for a in v if a <= x) / len(v) if v and x is not None else None


def infer_now(src, keep=None):
    """keep＝dict 時把每個指標用到的整段序列存進 keep[指標 id]（只給圖用，2026-11-28 新增；不影響回傳值）。"""
    freq_of = {}
    S = {}
    for nid, _ in NOW:
        key = nid[2:]
        if key.startswith("cot_"):
            S[nid] = src.get("cotz_" + key[4:])
        elif key in ("f13_tech", "f13_def", "f13_pc"):
            agg = f13_agg(src.get("f13") or {})
            fld = {"f13_tech": "tech", "f13_def": "dfn", "f13_pc": "pc"}[key]
            nk = "n_opt" if fld == "pc" else "n"
            ds = [d for d in agg if agg[d][fld] is not None and agg[d][nk] >= NOW_MIN_INST]   # 登記後更動：家數 < 5 的年份不進分布與比較
            S[nid] = dict(freq="y", dates=ds, vals=[agg[d][fld] for d in ds], ninst=[agg[d]["n_opt" if fld == "pc" else "n"] for d in ds],
                          prov=dict(src=f"{SRC['prof']}＋data/inst13f/holdings_*.json", unit="%" if fld != "pc" else "倍",
                                    field={"tech": "institutions[].years[].sectors（科技＋通訊與網路媒體）× equity",
                                           "dfn": "institutions[].five.f13.series[].w（bond＋cash＋commodity）× eq",
                                           "pc": "holdings_*.json years[].opts.PUT.value ÷ CALL.value"}[fld],
                                    how="有資料各家的分子相加 ÷ 分母相加（每年有資料的家數不同；最新一季＝2026-09-30）"))
        else:
            S[nid] = src.get(key)
    if keep is not None:
        keep.update(S)
    rows = []
    for nid, name in NOW:
        s = S.get(nid)
        if not s or not s["dates"]:
            rows.append(dict(id=nid, name=name, cur=None))
            continue
        i = len(s["dates"]) - 1
        cur, cd = s["vals"][i], s["dates"][i]
        f = s["freq"]
        stale = PREREG["now_stale_days"][f]
        refs = {}
        for rid, rname, rday in PREREG["now_refs"]:
            j = _idx_le(s["dates"], rday)
            if j is None or _ddays(s["dates"][j], rday) > stale:
                refs[rid] = None
                continue
            refs[rid] = dict(v=s["vals"][j], date=s["dates"][j], ninst=s["ninst"][j] if s.get("ninst") else None, cmp=("現在較高" if cur > s["vals"][j] else "現在較低" if cur < s["vals"][j] else "一樣"),
                             d=cur - s["vals"][j])
        # 年底對年底的走向（事實；每年取最後一筆）
        ye = {}
        for d, v in zip(s["dates"], s["vals"]):
            ye[d[:4]] = v
        yv = list(ye.values())
        ups = sum(1 for a, b in zip(yv, yv[1:]) if b > a)
        nyy = max(0, len(yv) - 1)
        word = ("大致逐年上升" if nyy and ups >= TREND_SHARE * nyy else "大致逐年下降" if nyy and ups <= (1 - TREND_SHARE) * nyy else "有升有降")
        top = "最新值是歷史最高" if cur >= max(s["vals"]) else "最新值是歷史最低" if cur <= min(s["vals"]) else ""
        lab0 = _qlab(s['dates'][0]) if f == 'q' else s['dates'][0][:4]
        trend = (f"{lab0} 以來這個指標{word}（年底對年底上升 {ups}/{nyy} 年；{lab0} {_lvl(s['vals'][0], s['prov'].get('unit'))} → 最新 {_lvl(cur, s['prov'].get('unit'))}）"
                 + (f"，{top}" if top else "") + "。")
        ni = s.get("ninst")
        hist = f"{s['dates'][0][:4]} 起 {len(s['vals'])} 筆" + (f"，每筆 {min(ni)}～{max(ni)} 家" if ni else "")
        rows.append(dict(id=nid, name=name, cur=cur, date=cd, freq=f, trend=trend, hist=hist, unit=s["prov"].get("unit"), pct=_hist_pct(s["vals"], cur),
                         first=s["dates"][0], n_hist=len(s["vals"]), refs=refs, prov=s["prov"], ninst=(s.get("ninst") or [None])[i] if s.get("ninst") else None,
                         stopped=nid.startswith("n_fed")))
    return dict(rows=rows, refs=[dict(id=a, name=b, date=c) for a, b, c in PREREG["now_refs"]], grade=PREREG["now_grade"])


# ───────────────────────── 句子（事實句與推論句分開；全部由規則產生） ─────────────────────────
FEW_INST = 5           # 顯示規則：13F 合計那時有資料（PUT÷CALL：有選擇權）的家數 < 5 家時，在比較旁邊寫出家數
CORR_SHOW = 0.75        # 顯示規則（不是檢定）：修正組裡同一方向的段數占 ≥ 75%、而且 n ≥ 5 的動作，列進事實句
UNIT_TXT = {"%": "%", "% 淨資產": "%", "% 總資產": "%", "個百分點": "%", "z": "", "倍": " 倍"}


def _lvl(v, unit, nd=1):
    if v is None:
        return "—"
    if unit == "z":
        return fnum(v, 2)
    if unit == "倍":
        return fnum(v, 2, " 倍")
    return fnum(v, nd, "%")


def _seg_short(name):
    return name.split(" ", 1)[1] if " " in name else name


def moves_text(R):
    segs = {s["id"]: s for s in R["segs"]}
    cr = R["groups"]["crisis"]
    F, INF = [], []
    names = "、".join(segs[i]["name"] for i in cr)
    F.append(f"危機組 {len(cr)} 段：{names}；修正組 {len(R['groups']['correction'])} 段。")
    for r in R["prices"]:
        s = r["sum"]["crisis"]
        ds = [r["cells"][i].get("d") for i in cr if r["cells"][i].get("d") is not None]
        if s["n"]:
            F.append(f"價格（背景，不評等）{r['name']}：危機組 {s['n']} 段裡 ↑ {s['cnt']['↑']} 段、↓ {s['cnt']['↓']} 段、持平 {s['cnt']['持平']} 段"
                     + (f"（{_fmt_d(r['unit'], min(ds))}～{_fmt_d(r['unit'], max(ds))}）" if len(ds) >= 2 else "") + "。")
    cons = [r for r in R["rows"] if r["sum"]["crisis"]["consistent"]]
    F.append(f"資金動作 {len(R['rows'])} 個，危機組有 2 段以上可比的 {R['n_comp']} 個；其中每段方向都相同的 {R['n_cons']} 個"
             + ("：" + "、".join(f"{r['name']}（{r['sum']['crisis']['dir']} {r['sum']['crisis']['kn']}）" for r in cons) if cons else "") + "。")
    for r in R["rows"]:
        s = r["sum"]["correction"]
        top = max(s["cnt"]["↑"], s["cnt"]["↓"])
        if s["n"] >= 5 and top >= CORR_SHOW * s["n"]:
            F.append(f"修正組：{r['name']} {s['n']} 段裡 {'↑' if s['cnt']['↑'] >= s['cnt']['↓'] else '↓'} {top} 段。")
    INF.append(f"推論：危機組可比的 {R['n_comp']} 個動作裡 {R['n_cons']} 個三段（或兩段）同向；如果每段方向都是擲銅板，純運氣一致的個數約 {fnum(R['expect'], 1)} 個。"
               f"等級：{R['grade']}（樣本：危機 {len(cr)} 段、修正 {len(R['groups']['correction'])} 段；比了 {R['n_comp']} 個動作）。")
    CT = R.get("corr_test")
    if CT:
        best = [x for x in CT["rows"] if x["grade"] == "站得住"]
        INF.append(f"修正組（登記後新增的逐動作檢定）：{CT['text']}{CT['card_text']}"
                   f"等級：{CT['card_grade']}（樣本：修正 {len(R['groups']['correction'])} 段；比了 {CT['m']} 個動作）。")
    if R["grade"] != "有一點跡象":
        INF.append("所以「大跌時錢固定去哪裡」這個說法，這批資料撐不住；同向的那幾個也只有 2～3 段，不能當規律。")
    return F, INF


def dd50_text(R):
    D50 = R["dd50"]
    segs = D50["segs"]
    F = [f"跌幅 ≥ {fnum(D50['thr'], 0)}% 的段只有 {len(segs)} 段：" + "、".join(f"{s['name']}（S&P 500 高點→低點 −{fnum(s['dd'], 1)}%）" for s in segs) + "。"]
    for r in D50["rows"]:
        if r["multi"]:
            F.append(f"{r['name']}：" + "；".join(f"{_seg_short(s['name'])} {r['cells'][s['id']]}" for s in segs) + "。")
        elif r["n"]:
            F.append(f"{r['name']}：" + "、".join(f"{_seg_short(s['name'])} {_fmt_d(r['unit'], r['vals'][s['id']]) if r['vals'][s['id']] is not None else '沒資料'}" for s in segs)
                     + (f"；範圍 {r['text']}" if r["n"] >= 2 else "") + "。")
    return F


def lead_text(L):
    F, INF = [], []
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
                bits.append(f"{yr} 高點 {_fmt_d('pp', r['d'])}（{r['da']}→{r['db']}）" if r.get("d") is not None else f"{yr} 高點沒資料")
        pc = [f"{r['peak'][:4]} 第 {fnum(r['pct'], 0)}" for r in cr if r.get("pct") is not None]
        F.append(f"{m['name']}：" + "；".join(bits) + "。"
                 + (f"隨機對照百分位：{'、'.join(pc)}（可抽的讀數 {m['n_pool']} 個，抽 {m['n_null']} 次）。" if pc else "")
                 + (f"修正組 {m['corr']['n']} 個高點裡往「先離開」方向的 {m['corr']['leave']} 個。" if m["corr"]["n"] else ""))
    INF.append(f"推論：危機高點可比的 {L['n_comp']} 個量裡，{L['n_good']} 個三個（或兩個）危機高點前都往「先離開」方向、而且和隨機對照分得開。"
               f"等級：{L['grade']}（樣本：危機高點 3 個、修正 {sum(1 for p in L['peaks'] if p['group'] == 'correction')} 個；比了 {len(L['measures'])} 個量）。")
    if "grade_pub" in L:
        F.append(f"公布日：{L['pub_count_txt']}")
        INF.append(f"只用高點前已公布的讀數（登記後新增的版本）：可比的 {L['n_comp_pub']} 個量裡 {L['n_good_pub']} 個在危機高點前都往「先離開」方向、而且和隨機對照分得開。"
                   f"等級：{L['grade_pub']}（樣本：危機高點 3 個；比了 {len(L['measures'])} 個量）。")
    return F, INF


def now_text(N):
    F = []
    for r in N["rows"]:
        if r.get("cur") is None:
            F.append(f"{r['name']}：沒資料。")
            continue
        few = "家有選擇權" if r["id"] == "n_f13_pc" else "家有資料"
        cmp = "；".join(f"比 {x['date']} {'高' if x['cmp'] == '現在較高' else '低' if x['cmp'] == '現在較低' else '一樣'}"
                       + (f"（那時只有 {x['ninst']} {few}）" if x.get("ninst") is not None and x["ninst"] < FEW_INST else "") for x in r["refs"].values() if x)
        F.append(f"{r['name']}：{_lvl(r['cur'], r['unit'])}（{r['date']}），在自己的歷史（{r['hist']}）第 {fnum(r['pct'], 0)} 百分位"
                 + (f"；{cmp}" if cmp else "") + "。" + r["trend"])
    return F


def summaries(R, L, N):
    cr = R["groups"]["crisis"]
    cons = [r for r in R["rows"] if r["sum"]["crisis"]["consistent"]]
    px = {r["id"]: r for r in R["prices"]}
    s1 = dict(question="股市大跌時，錢往哪裡移？（含跌 50%／70%）",
              answer=(f"看不出固定的去處：危機組可比的 {R['n_comp']} 個資金動作只有 {R['n_cons']} 個每段同向"
                      + (f"（{'、'.join(r['name'] for r in cons)}）" if cons else "")
                      + f"，純運氣約 {fnum(R['expect'], 1)} 個。修正組逐動作符號檢定：比了 {R['corr_test']['m']} 個，BH 校正後成立 {R['corr_test']['n_sig']} 個，"
                      f"原始 p ≤ 0.10 的 {R['corr_test']['raw_obs']} 個（隨機第 95 百分位 {fnum(R['corr_test']['raw_p95'], 1)} 個），修正組整體{R['corr_test']['card_grade']}。"
                      f"價格（背景，不評等）：S&P 500 {px['px_spx']['sum']['crisis']['kn']} 段跌（危機段本來就是用它定義的）、10 年殖利率 {px['px_us10y']['sum']['crisis']['kn']} 段降。"
                      f"跌 50%：只有 {len(R['dd50']['segs'])} 段可看；跌 70%：{R['dd70'].get('answer') or R['dd70']['text']}。")
              if R["grade"] != "有一點跡象" else f"危機組 {R['n_cons']} 個動作每段同向（純運氣約 {fnum(R['expect'], 1)} 個）。",
              grade=R["grade"], n=f"危機 {len(cr)} 段、修正 {len(R['groups']['correction'])} 段")
    s3 = dict(question="大跌之前，機構有沒有先動？",
              answer=((f"看不出「先知」：{L['n_comp']} 個可比的量裡 {L['n_good']} 個在危機高點前都先往撤退方向動、又和隨機日期分得開。"
                       if L["grade"] != "有一點跡象" else f"{L['n_good']}／{L['n_comp']} 個量在危機高點前先往撤退方向動。")
                      + (f"只用高點前已公布的讀數：{L['n_comp_pub']} 個裡 {L['n_good_pub']} 個（{L['grade_pub']}）；"
                         f"{L['n_read']} 筆高點前讀數裡外人在高點前看得到的只有 {L['n_public']} 筆。" if "grade_pub" in L else "")),
              grade=L["grade"], n=f"危機高點 3 個、修正 {sum(1 for p in L['peaks'] if p['group'] == 'correction')} 個")
    hi = [r for r in N["rows"] if r.get("pct") is not None and r["pct"] >= 90]
    lo = [r for r in N["rows"] if r.get("pct") is not None and r["pct"] <= 10]
    s4 = dict(question="現在在歷史的什麼位置？",
              answer=(f"{len(N['rows'])} 個指標裡在自己歷史第 90 百分位以上的 {len(hi)} 個（{'、'.join(r['name'] for r in hi)}）"
                      + (f"、第 10 百分位以下的 {len(lo)} 個（{'、'.join(r['name'] for r in lo)}）" if lo else "")
                      + "；百分位高不代表接下來會跌。"),
              grade=N["grade"], n=f"{sum(1 for r in N['rows'] if r.get('cur') is not None)} 個指標")
    return s1, s3, s4


# ───────────────────────── 圖表資料（每段一張：橫軸時間、縱軸淨部位％） ─────────────────────────

def seg_charts(src, R, cot):
    out = {}
    segs = {s["id"]: s for s in (cot or {}).get("crisis") or []}
    for sm in R["segs"]:
        seg = segs[sm["id"]]
        w0, w1 = seg["win"]
        lines = []
        for m, nm in (("equity", "股票"), ("bond", "債券"), ("fx", "外匯"), ("commodity", "商品")):
            S = src.get(f"cot_{m}")
            if not S:
                continue
            ix = [k for k, d in enumerate(S["dates"]) if w0 <= d <= w1]
            # 2026-12-07：每條線帶自己的日期（和 vals 等長）。原本四條線共用一個 dates、而且只留最後一個市場（商品）的：
            # 各市場缺的週不同（_ser 各自濾掉缺值）時，別的線會多一筆（1997 那段 25 筆對 24 天）或被畫在差幾天的位置（2003 SARS）。
            lines.append(dict(id=m, name=nm, dates=[S["dates"][k] for k in ix], vals=[S["vals"][k] for k in ix]))
        dates = sorted({d for ln in lines for d in ln["dates"]})      # 頂層 dates＝四條線日期的聯集（排序）；不是任何一條線的日期，線的位置一律用線自己的 dates
        cells = {r["id"]: r["cells"][sm["id"]] for r in R["rows"] if r["id"] in ("cot_equity", "cot_bond", "cot_fx", "cot_commodity")}
        mv = [(r[4:], c["d"]) for r, c in cells.items() if c and c.get("d") is not None]
        big = max(mv, key=lambda t: abs(t[1])) if mv else None
        spx = next((r["cells"][sm["id"]] for r in R["prices"] if r["id"] == "px_spx"), {})
        nm = dict(equity="股票", bond="債券", fx="外匯", commodity="商品")
        seen = (f"段前（{seg['pre_rep']}）到低點（{seg['trough_rep']}）：大型投機客的四個市場裡變最多的是{nm[big[0]]}（{_fmt_d('pp', big[1])}）"
                + (f"；S&P 500 同期 {_fmt_d('%', spx.get('d'))}" if spx and spx.get("d") is not None else "") + "。") if big else "這一段沒有對得上的部位日。"
        ch = dict(cot=dict(dates=dates, lines=lines, marks=[dict(name="段前", date=seg["pre_rep"]), dict(name="低點", date=seg["trough_rep"])]
                           + ([dict(name="段後", date=seg["after"]["date"])] if (seg.get("after") or {}).get("weeks", 0) > 0 else []),
                           seen=seen, unit="淨部位占未平倉比（%）", basis="大型投機客（舊口徑）"))
        # Form PF（季）：段開始前 450 天到低點後 450 天內至少 3 筆才畫
        a = (_day(seg["start"]) - dt.timedelta(days=450)).isoformat()
        b = (_day(seg["trough_date"]) + dt.timedelta(days=450)).isoformat()
        pf = []
        for sid, nm2 in (("pf_eq_net", "股市淨部位"), ("pf_eq_long", "股市多方"), ("pf_cash", "未設質現金")):
            S = src.get(sid)
            if not S:
                continue
            ix = [k for k, d in enumerate(S["dates"]) if a <= d <= b]
            if len(ix) >= 3:
                pf.append(dict(id=sid, name=nm2, dates=[S["dates"][k] for k in ix], vals=[S["vals"][k] for k in ix]))
        if pf:
            c = next((r["cells"][sm["id"]] for r in R["rows"] if r["id"] == "pf_eq_net"), None)
            cc = next((r["cells"][sm["id"]] for r in R["rows"] if r["id"] == "pf_cash"), None)
            seen = ("Form PF：" + "；".join(x for x in (
                f"股市淨部位 {c['da']}→{c['db']} {_fmt_d('pp', c['d'])}" if c and c.get("d") is not None else "",
                f"未設質現金 {cc['da']}→{cc['db']} {_fmt_d('pp', cc['d'])}" if cc and cc.get("d") is not None else "") if x) + "（占淨資產；分母淨資產同期也在變）。"
                    if (c and c.get("d") is not None) or (cc and cc.get("d") is not None) else "Form PF：低點附近沒有一季（離低點超過 62 天）。")
            ch["pf"] = dict(lines=pf, seen=seen, unit="占淨資產（%）", marks=[dict(name="低點", date=seg["trough_date"])])
        out[sm["id"]] = ch
    return out


def seg_chart_problems(charts, cot):
    """段落圖（期貨部位那張）的形狀檢查，回傳問題清單（空＝沒問題）：每條線 len(vals)==len(dates)、日期嚴格遞增且都在該段的窗口內、
    頂層 dates＝各線日期的聯集（排序）。--selftest 與 --report 都會跑（2026-12-07：原本四條線共用最後一個市場的日期，沒有任何檢查看得出來）。"""
    out = []
    segs = {s["id"]: s for s in (cot or {}).get("crisis") or []}
    for sid, ch in (charts or {}).items():
        C = (ch or {}).get("cot")
        if not C:
            continue
        w0, w1 = segs[sid]["win"] if sid in segs else ("", "9999-99-99")
        if sid not in segs:
            out.append(f"{sid}：data/cot/site.json 的 crisis 沒有這一段")
        for ln in C.get("lines") or []:
            ds, vs, who = ln.get("dates"), ln.get("vals") or [], f"{sid}／{ln.get('name')}"
            if not isinstance(ds, list):
                out.append(f"{who}：這條線沒有自己的 dates")
                continue
            if len(ds) != len(vs):
                out.append(f"{who}：數值 {len(vs)} 筆、日期 {len(ds)} 個，筆數對不上")
            if any(b <= a for a, b in zip(ds, ds[1:])):
                out.append(f"{who}：日期沒有嚴格遞增")
            if any(not (w0 <= d <= w1) for d in ds):
                out.append(f"{who}：有日期不在窗口 {w0}～{w1} 內")
            if any(not _fin(v) for v in vs):
                out.append(f"{who}：有不是數字的值")
        if C.get("dates") != sorted({d for ln in C.get("lines") or [] for d in (ln.get("dates") or [])}):
            out.append(f"{sid}：頂層 dates 不是各線日期的聯集（排序）")
    return out


# ───────────────────────── 圖用的資料（2026-11-28 規格 R：只為呈現，不改任何判準、等級、檢定） ─────────────────────────
# 全部放在 site.json 的新鍵 viz（既有鍵一個值都不動）。這裡算的新統計量只畫在圖上、不進任何等級規則，見 VIZ_CHANGES（頁面常駐）。
VIZ_VERSION = "infer-viz-1"
VIZ_CHANGES = [
    "2026-11-28（規格 R，看過結果之後，只為呈現、不改任何判準、等級與檢定）推論分頁加圖：新增 site.json 的 viz 鍵。為了畫圖新算的量只有這幾個，都不進等級規則："
    "(1) 修正組逐動作「其他動作不變時，這個動作的同向段數要到多少，BH 才會判它成立」；(2) 熱錢追價散布圖（CFTC 大型投機客 S&P 500）的最小平方線；"
    "(3) 推論 3 每個量隨機對照 500 次抽樣的第 5／50／95 百分位；(4) 推論 4 各高點前讀數在「到今天為止的整段歷史」裡的百分位；"
    "(5) 檢定 B 每年依主動加碼把 8 個產業分成前三／中間二／後三，各組之後 12 個月相對 S&P 500 的平均；(6) 三個會議案例的逐週累積相對報酬（每 5 個交易日取一點）；"
    "(7) 推論 3 事件研究圖：每個讀數相對「高點前最後一筆」的變化，窗口是高點往前／往後 26／13 週、8／4 季、3／2 年；"
    "(8) 散布圖上寫的 r²（相關係數的平方，「只解釋約幾 %」那個數）；(9) 推論 4 每個指標整段歷史的最低與最高（提示框用）。",
]
VIZ_EVENT_WIN = dict(w=(26, 13), q=(8, 4), y=(3, 2))        # 事件研究圖：往前／往後幾期（週、季、年）
VIZ_EVENT = [("pf_eq_net", "Form PF 股市淨部位占淨資產", "pf"), ("pf_cash", "Form PF 未設質現金占淨資產", "pf"),
             ("cot_equity", "投機客股票期貨淨部位（市場合成，舊口徑）", "cot"), ("f13_tech_w", "11 家 13F 合計：科技＋通訊比重", "f13"),
             ("brk_cash", "波克夏現金＋國庫券占總資產", "brk")]
VIZ_SCATTER_GROUP = "leg_es"     # 規格 R 指定的組（CFTC 大型投機客 S&P 500）；不是挑相關最大的那組（最大的是 leg_dxy）
VIZ_SPARK_EVERY = 4              # 週資料的迷你走勢每 4 週取一筆（最新一筆一定保留）；百分位仍用整段每週資料


def _period_off(freq, a, b):
    """b 相對 a 差幾期（週＝天數 ÷ 7 四捨五入、季＝季序差、年＝年差）。"""
    if freq == "w":
        return int(round(_ddays(a, b) / 7.0))
    if freq == "q":
        qa, qb = _qlab(a), _qlab(b)
        return (int(qb[:4]) * 4 + int(qb[-1])) - (int(qa[:4]) * 4 + int(qa[-1]))
    return int(b[:4]) - int(a[:4])


def viz_event(src, peaks, brk_filed=None):
    """推論 3 事件研究圖：每個序列、每個高點，高點（含）以前最後一筆＝0 期，往前／往後 VIZ_EVENT_WIN 期的讀數與「相對 0 期的變化」。
    0 期的取法同 lead_series_reading（季／年資料剛好落在高點當天時退一筆）；0 期離高點超過 PREREG.now_stale_days 就算沒資料。"""
    agg = f13_agg(src.get("f13") or {})
    ds13 = [d for d in agg if d.endswith("-12-31") and agg[d]["tech"] is not None and agg[d]["n"] >= NOW_MIN_INST]
    S13 = dict(freq="y", dates=ds13, vals=[agg[d]["tech"] for d in ds13], ninst=[agg[d]["n"] for d in ds13],
               prov=dict(src=f"{SRC['prof']}", field="institutions[].years[].sectors（科技＋通訊與網路媒體）× equity，只取年底、家數 ≥ 5",
                         unit="%", how="有資料各家的分子相加 ÷ 分母相加（同推論 4 的 11 家 13F 合計；注意推論 3 的檢定用的是每家主動變化的中位數，不是這個水準）"))
    out = []
    for sid, name, kind in VIZ_EVENT:
        S = S13 if sid == "f13_tech_w" else src.get(sid)
        if not S or not S.get("dates"):
            out.append(dict(id=sid, name=name, ok=False))
            continue
        f = S["freq"]
        pub = make_pub(kind, brk_filed=brk_filed)
        back, fwd = VIZ_EVENT_WIN[f]
        per = {}
        for p in peaks:
            ds, v = S["dates"], S["vals"]
            i = _idx_le(ds, p["peak"])
            if i is not None and f in ("y", "q") and ds[i] == p["peak"]:
                i -= 1
            if i is None or i < 0 or _ddays(ds[i], p["peak"]) > PREREG["now_stale_days"][f]:
                per[p["id"]] = None
                continue
            pts = []
            for j in range(len(ds)):
                t = _period_off(f, ds[i], ds[j])
                if -back <= t <= fwd:
                    pts.append([t, ds[j], v[j], v[j] - v[i], pub(ds[j]) <= p["peak"], pub(ds[j])])
            per[p["id"]] = dict(base_date=ds[i], base=v[i], pts=pts)
        out.append(dict(id=sid, name=name, ok=True, freq=f, unit=(S.get("prov") or {}).get("unit"), back=back, fwd=fwd, per=per,
                        prov=dict(S.get("prov") or {}, pub_rule=PUB_RULES[kind],
                                  viz="pts 每筆＝[t 期, 日期, 讀數 v, d＝v − 0 期讀數（原始值相減）, public＝公布日 ≤ 高點, 公布日]；"
                                      "0 期＝高點（含）以前最後一筆（季／年資料剛好在高點當天退一筆），離高點超過 now_stale_days 就是 null")))
    return out


def viz_null_q(nulls):
    """推論 3 每個量的隨機對照（draw_null 的 500 次抽樣，和 pct 用的是同一組）：第 5／50／95 百分位（排序後取 int(0.05n)、中位數、int(0.95n) − 1）。"""
    out = {}
    for lid, null in nulls.items():
        sn = sorted(x for x in null if x is not None)
        n = len(sn)
        out[lid] = dict(n=n, q05=sn[int(0.05 * n)] if n else None, q50=_median(sn) if n else None, q95=sn[int(0.95 * n) - 1] if n else None,
                        lo=sn[0] if n else None, hi=sn[-1] if n else None)
    return out


def viz_now(N, series):
    """推論 4：每列的迷你走勢（週資料每 VIZ_SPARK_EVERY 週一筆）與各高點前讀數在整段歷史裡的百分位（_hist_pct，同現值的算法）。"""
    out = {}
    for r in N["rows"]:
        s = series.get(r["id"])
        if r.get("cur") is None or not s or not s.get("dates"):
            continue
        ds, vs = s["dates"], s["vals"]
        ix = list(range(len(ds) - 1, -1, -VIZ_SPARK_EVERY))[::-1] if s["freq"] == "w" else list(range(len(ds)))
        out[r["id"]] = dict(freq=s["freq"], dates=[ds[k] for k in ix], vals=[vs[k] for k in ix], n_full=len(ds),
                            lo=min(vs), hi=max(vs),
                            ref_pct={rid: (_hist_pct(vs, x["v"]) if x else None) for rid, x in r["refs"].items()})
    return out


def viz_bh_need(CT):
    """修正組逐動作：其他動作的 p 不變，這個動作在多數方向的段數 k 要到多少，BH（q＝SIGN_Q）才判它成立（n/n 也不夠＝None）。"""
    ps = [x["p"] for x in CT["rows"]]
    out = {}
    for i, x in enumerate(CT["rows"]):
        if x["p"] is None:
            continue
        need = None
        for k in range(max(x["up"], x["down"]), x["n"] + 1):
            ps2 = list(ps)
            ps2[i] = binom_two_sided(k, x["n"])
            if bh_flags(ps2, SIGN_Q)[i]:
                need = k
                break
        out[x["id"]] = dict(n=x["n"], k=x["k"], need=need, p_all=binom_two_sided(x["n"], x["n"]))
    m = CT["m"]
    return dict(rows=out, m=m, q=SIGN_Q, alone=SIGN_Q / m if m else None,
                how="把這個動作的 p 換成 binom_two_sided(k, n)、其他動作的 p 不動，重跑同一個 BH（bh_flags），找最小的 k；n/n 也不成立＝null")


def viz_tests(root):
    """檢定 A／B 的圖用資料：直接用 gfd/infer_tests.py 的函式與同一份輸入（不讀 tests.json，不重排、不重算任何 p）。"""
    from . import infer_tests as IT, cot as C, cot_long as CL
    root = pathlib.Path(root)
    raw = root / "data" / "raw"
    out = {}
    # (2a) 散布圖：VIZ_SCATTER_GROUP 的 Δpos 與報酬（和檢定 A 同一個 group_data／pairs）
    g = next(x for x in IT.A_GROUPS if x["id"] == VIZ_SCATTER_GROUP)
    px, _ = IT.load_px(raw, [g["px"]])
    rows_l, _ = CL.extract_legacy(cache=raw / "cot")
    obs = IT.cot_series(g["src"], g["pos"], rows_l)
    D = IT.group_data(g, obs, px.get(g["px"]), shutdown=C.in_shutdown)
    sc = dict(group=g["id"], name=g["name"], freq=g["freq"], dates=D["dates"], dpos=D["x"], ret=D["r"])
    for k, key in ((-1, "k_m1"), (1, "k_p1")):
        ts = IT.pairs(D, k)
        if k == -1:      # x＝上一期報酬、y＝這一期部位變化
            xs, ys = [D["r"][t - 1] for t in ts], [D["x"][t] for t in ts]
        else:            # x＝這一期部位變化、y＝下一期報酬
            xs, ys = [D["x"][t] for t in ts], [D["r"][t + 1] for t in ts]
        n = len(xs)
        mx, my = sum(xs) / n, sum(ys) / n
        sxx = sum((a - mx) ** 2 for a in xs)
        slope = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / sxx if sxx else None
        r = IT.corr(xs, ys)
        sc[key] = dict(n=n, r=r, r2=r * r if r is not None else None, slope=slope, intercept=(my - slope * mx) if slope is not None else None,
                       first=D["dates"][ts[0]] if ts else None, last=D["dates"][ts[-1]] if ts else None)
    sc["prov"] = dict(src="data/raw/cot（CFTC 舊口徑原始快取）＋data/raw/daily_cascade.json（^GSPC）", field="gfd.infer_tests.group_data(leg_es)：x＝Δpos、r＝報酬",
                      how="k_m1：x＝r_{t−1}（上一週 S&P 500 報酬 %）、y＝Δpos_t（這一週淨部位占未平倉比變化，個百分點）；k_p1：x＝Δpos_t、y＝r_{t+1}；"
                          "r＝Pearson（母體標準差，同 infer_tests.corr）；slope／intercept＝y 對 x 的最小平方線（只為畫圖）")
    out["scatter"] = sc
    # (5b) 檢定 B 分組：主要檢定（等權、12 個月、全部機構）的每年明細，同 run_b 的 b_rows
    prof = json.loads((root / SRC["prof"]).read_text(encoding="utf-8"))
    fy = IT.f13_years(prof)
    syms = sorted(set(IT.SECTOR_PX.values()) | set(IT.SECTOR_PX_EXTRA.values()) | {"^GSPC"})
    pxb, _ = IT.load_px(raw, syms)
    bpx = {s: pxb[s] for s in list(IT.SECTOR_PX.values()) + ["^GSPC"] if s in pxb}
    _rows, detail = IT.b_rows(fy, sorted(fy), bpx, "ew", "m12")
    yrs = []
    for d in detail:
        order = sorted(range(len(d["sectors"])), key=lambda i: (-d["active"][i], i))     # 主動加碼由大到小；同值依產業原本順序
        n = len(order)
        top, bot = order[:3], order[n - 3:]
        mid = order[3:n - 3]
        mean = lambda ix: sum(d["rel"][i] for i in ix) / len(ix) if ix else None
        yrs.append(dict(year=d["year"], win=d["win"], top=[d["sectors"][i] for i in top], bot=[d["sectors"][i] for i in bot],
                        top_rel=mean(top), mid_rel=mean(mid), bot_rel=mean(bot),
                        ties=len(set(d["active"])) < len(d["active"])))
    avg = lambda key: sum(y[key] for y in yrs) / len(yrs) if yrs else None
    out["b_groups"] = dict(years=yrs, n=len(yrs), top=avg("top_rel"), mid=avg("mid_rel"), bot=avg("bot_rel"),
                           top_gt_bot=sum(1 for y in yrs if y["top_rel"] > y["bot_rel"]),
                           prov=dict(src=f"{SRC['prof']}＋data/raw/daily_cascade.json", field="gfd.infer_tests.b_rows(fy, 全部機構, 8 個產業, ew, m12) 的 detail（和 tests.json B.tests[main].detail 同一份）",
                                     how="每年依 active（等權合計的主動變化）由大到小排 8 個產業：前 3＝前三、後 3＝後三、其他＝中間；各組 rel（產業 − S&P 500，個百分點）簡單平均；"
                                         "整體＝各年的組平均再簡單平均；只為畫圖，檢定仍是 rank IC"))
    # (5c) 三個會議案例：累積相對報酬（以窗口起點為 0）
    xmap = dict(IT.SECTOR_PX, **{k: v for k, v in IT.SECTOR_PX_EXTRA.items() if v in pxb})
    xpx = dict(bpx, **{v: pxb[v] for v in IT.SECTOR_PX_EXTRA.values() if v in pxb})
    labels = {ins["key"]: ins.get("label", ins["key"]) for ins in prof.get("institutions", [])}
    CS = IT.cases(prof, fy, xpx, labels)
    spx = xpx["^GSPC"]
    cs_out = []
    for cs in CS:
        lines = []
        for it in cs["items"]:
            if it.get("rel") is None or not it.get("win") or it.get("px") not in xpx:
                continue
            P = xpx[it["px"]]
            y0, y1 = (it["year"] - 1, it["year"]) if "year" in it else (it["y0"], it["y1"])
            a0, w0, w1 = f"{y0}-12-31", it["win"][0], it["win"][1]
            pix, six = {d: k for k, d in enumerate(P.dates)}, {d: k for k, d in enumerate(spx.dates)}
            i0, j0 = pix[w0], six[w0]
            pts = []
            dates = [d for d in P.dates if a0 <= d <= w1 and d in six]
            keep = set(dates[::5]) | {w0, w1, dates[0] if dates else w0}
            for d in dates:
                if d not in keep:
                    continue
                pi, si = pix[d], six[d]
                if not (P.ok(pi) and spx.ok(si)):
                    continue
                pts.append([d, 100.0 * (P.c[pi] / P.c[i0] - 1) - 100.0 * (spx.c[si] / spx.c[j0] - 1)])
            lines.append(dict(sector=it["sector"], px=it["px"], inst=it.get("inst"), add=[a0, f"{y1}-12-31"], win=[w0, w1], rel=it["rel"],
                              post_reg=it.get("post_reg"), pts=pts))
        cs_out.append(dict(id=cs["id"], title=cs["title"], lines=lines))
    out["b_cases"] = dict(cases=cs_out, prov=dict(src="data/raw/daily_cascade.json＋data/raw/infer_sectors.json（XLV／XLC／XLRE）", field="gfd.infer_tests.cases 的 win／px／year（或 y0、y1）",
                                                   how="值＝(產業收盤 ÷ 窗口起點收盤 − 1) × 100 − (S&P 500 收盤 ÷ 窗口起點收盤 − 1) × 100（個百分點）；"
                                                       "從加碼那一年的前一個年底畫到窗口終點，每 5 個交易日一筆＋窗口起訖；窗口終點的值＝tests.json 案例的 rel"))
    return out


def build_viz(src, R, L, N, nulls, now_series, peaks, brk_filed, root=None):
    V = dict(version=VIZ_VERSION, changes=VIZ_CHANGES,
             overview_lead=dict(n_comp=L["n_comp"], need=(L["n_comp"] + 1) // 2, rule=PREREG["lead_card"]),
             bh_need=viz_bh_need(R["corr_test"]),
             event=viz_event(src, peaks, brk_filed),
             lead_null=viz_null_q(nulls),
             now=viz_now(N, now_series))
    V["tests"] = None
    V["tests_why"] = None
    if root is not None:
        try:
            V["tests"] = viz_tests(root)
        except Exception as e:  # noqa: BLE001  圖用資料失敗不影響推論本身
            V["tests_why"] = repr(e)
    return V


# ───────────────────────── 組成 site.json ─────────────────────────

def _strip(o):
    """JSON 化：float 保留原始值（不四捨五入，給稽核重算）；NaN／inf → None。"""
    if isinstance(o, float):
        return o if _fin(o) else None
    if isinstance(o, Decimal):
        return float(o)
    if isinstance(o, dict):
        return {k: _strip(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_strip(v) for v in o]
    return o


def _txt_rows(R):
    """矩陣每格的文字（Python 進位一次，網頁直接顯示，不在瀏覽器端重新進位）。"""
    for r in R["rows"] + R["prices"]:
        r["txt"] = {sid: _txt_cell(r["id"], c) for sid, c in r["cells"].items()}
        r["txt_post"] = {}
        for sid, c in r["cells"].items():
            if c and c.get("dir_post"):
                r["txt_post"][sid] = (c["dir_post"] + (f" {_fmt_d(r['unit'], c['d_post'])}" if c.get("d_post") is not None else ""))
        if r["kind"] in ("13f",):
            r["prov"] = dict(src=SRC["prof"] + ("＋data/inst13f/holdings_*.json" if r["id"] == "f13_put" else ""),
                             field={"f13_value": "years[].equity", "f13_flow": "years[].decomp.flow（逐年相加）÷ 段前年底 equity",
                                    "f13_tech": "years[].decomp.sectors[科技、通訊與網路媒體].active（逐年相加）",
                                    "f13_def": "five.f13.series[].w.bond＋cash＋commodity", "f13_put": "holdings years[].opts.PUT ÷（PUT＋CALL）"}[r["id"]],
                             how="每家一格：段前年底 → 低點附近年底（年資料規則）；持股 < 10 檔的年份不用")
        elif r["kind"] == "cftc" and r["id"] not in ("cot_equity", "cot_bond", "cot_fx", "cot_commodity"):
            r["prov"] = dict(src=SRC["cot"], field=f"crisis[].raw_insts.{r['id'][4:]}（b − a，原始值）", how="段前 4 週（pre_rep）→ 段內低點（trough_rep）的淨部位占未平倉比變化；2006 年以前舊口徑、以後對沖基金口徑（crisis[].basis）")
        elif r["kind"] == "price":
            r["prov"] = dict(src="data/raw/daily_cascade.json（Yahoo 日線，gfd/cot.py load_prices）", field=r["id"][3:],
                             how="部位日那一週的週五收盤；殖利率是 bp 變化，日圓是 USD/JPY 取倒數")
        elif r["kind"] == "nport":
            r["prov"] = dict(src=SRC["nport"], field=f"institutions[aqr,man].family[].markets.{r['id'][3:]}", how="（多 − 空）÷ 淨資產；季資料規則")


def _pub_txt(r):
    if not r.get("public_date") or r.get("dir") is None:
        return ""
    fb = "（沒有申報日，用年底 ＋ 60 天）" if r.get("pub_fallback") else ""
    return (f"高點前已公布（{r['public_date']}）" if r["public_before_peak"] else f"高點時尚未公布（{r['public_date']} 才公布）") + fb


def _txt_lead(L):
    """推論 3 表格每格的文字（Python 進位一次）。"""
    for m in L["measures"]:
        verb = "減" if m["want"] == "↓" else "升"
        for r in m["rows"]:
            if m["id"].startswith("l_f13"):
                r["txt"] = (f"{r['dir']}（前一年{verb} {r['first']}/{r['n']} 家；高點後才{verb} {r['after_only']} 家）" if r["n"] else "沒資料")
            else:
                r["txt"] = (f"{r['dir']} {_fmt_d('pp', r['d'])}（{r['da']}→{r['db']}）" if r.get("d") is not None else "沒資料")
            if r.get("shared_with"):
                r["txt"] += "（和前一段共用同一筆讀數，不重複計）"
            r["pct_txt"] = f"隨機第 {fnum(r['pct'], 0)} 百分位" if r.get("pct") is not None else ""
            r["pub_txt"] = _pub_txt(r)
        for r in m.get("rows_pub") or []:
            if m["id"].startswith("l_f13"):
                r["txt"] = (f"{r['dir']}（{r['yb']} 年底：前一年{verb} {r['first']}/{r['n']} 家）" if r["n"] else "沒資料")
            else:
                r["txt"] = (f"{r['dir']} {_fmt_d('pp', r['d'])}（{r['da']}→{r['db']}）" if r.get("d") is not None else "沒資料")
            r["pct_txt"] = f"隨機第 {fnum(r['pct'], 0)} 百分位" if r.get("pct") is not None else ""
            r["pub_txt"] = _pub_txt(r)
        if m.get("pub"):
            m["pub"]["mean_pct_txt"] = fnum(m["pub"]["mean_pct"], 0) if m["pub"].get("mean_pct") is not None else "—"
        m["mean_pct_txt"] = fnum(m["mean_pct"], 0) if m.get("mean_pct") is not None else "—"
        m["prov"] = dict(src=SRC["prof"] if m["id"].startswith(("l_f13", "l_brk")) else SRC["hfagg"] if m["id"].startswith("l_pf") else SRC["cot"],
                         how=PREREG["lead_text"], null=PREREG["null_text"] + PREREG["lead_null_stat"])


def _txt_now(N):
    for r in N["rows"]:
        if r.get("cur") is None:
            continue
        r["cur_txt"] = _lvl(r["cur"], r["unit"])
        r["pct_txt"] = f"第 {fnum(r['pct'], 0)}"
        few = "家有選擇權" if r["id"] == "n_f13_pc" else "家有資料"
        for x in r["refs"].values():
            if x:
                x["txt"] = (f"{_lvl(x['v'], r['unit'])}（{x['date']}）" + ("，" + x["cmp"])
                            + (f"；那時只有 {x['ninst']} {few}" if x.get("ninst") is not None and x["ninst"] < FEW_INST else ""))


def build_site(root=ROOT, src=None, prices=None, meta=None):
    real = src is None           # 只有讀真資料時才算檢定 A／B 的圖用資料（selftest 的假資料不讀 data/raw）
    if src is None:
        src, meta = load_sources(root)
        meta["brk_filed"] = load_brk_filed()
    if prices is None:
        prices = load_prices(root)
    cot = meta.get("cot")
    if not cot or not cot.get("crisis"):
        raise RuntimeError("data/cot/site.json 沒有 crisis（分段），推論 1／3 無法計算")
    R = infer_moves(src, prices, cot)
    for r in R["rows"]:
        if r["kind"] not in ("13f", "cftc", "price", "nport") or r["id"] in ("cot_equity", "cot_bond", "cot_fx", "cot_commodity"):
            r["prov"] = (src.get(r["id"]) or {}).get("prov")
    for r in R["rows"]:
        if r["id"] in ("cot_equity", "cot_bond", "cot_fx", "cot_commodity") and (src.get(r["id"]) or {}).get("prov", {}).get("rounded", True):
            r["note"] = COT_ROUND_NOTE
        elif r["kind"] == "cftc" and any(c and c.get("raw") is False for c in r["cells"].values()):
            r["note"] = "這一列有格子沒有原始值，是從 data/cot/site.json 已進位到一位的值判方向。"
    _txt_rows(R)
    nulls, now_series = {}, {}
    L = infer_lead(src, cot, trade_days=list((prices.get("spx") or [[]])[0] or []), brk_filed=meta.get("brk_filed") or {}, keep=nulls)
    N = infer_now(src, keep=now_series)
    _txt_lead(L)
    _txt_now(N)
    F1, I1 = moves_text(R)
    F3, I3 = lead_text(L)
    F4 = now_text(N)
    s1, s3, s4 = summaries(R, L, N)
    test = (cot.get("test") or {})
    viz = build_viz(src, R, L, N, nulls, now_series, L["peaks"], meta.get("brk_filed") or {}, root=root if real else None)
    site = dict(
        version="infer-1", built=dt.datetime.now(TPE).date().isoformat(), registered=REGISTERED, prereg=PREREG, post_reg=POST_REG_CHANGES,
        grade_rules=[dict(grade=g, rule=t) for g, t in GRADE_RULES], limits=LIMITS, traps=TRAPS, round_note=ROUND_NOTE,
        files=meta.get("files"), missing=meta.get("missing"),
        moves=dict(R, facts=F1, infer=I1, dd50_facts=dd50_text(R), charts=seg_charts(src, R, cot), summary=s1,
                   actions=[dict(id=a, kind=k, name=n, thr_key=t) for a, k, n, t in ACTIONS]),
        lead=dict(L, facts=F3, infer=I3, summary=s3),
        now=dict(N, facts=F4, summary=s4, cot_verdict=test.get("verdict"),
                 warn="百分位高不代表接下來會跌：站上先前的檢定顯示擁擠度沒有預測力（見「熱錢部位」分頁的事前登記檢定卡）。"),
        viz=viz,
    )
    return _strip(site)


def write(site, out_dir=OUT_DIR):
    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / "site.json"
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(site, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(p)
    return p


def build(log=print, root=ROOT):
    """analysis.py 呼叫：只讀既有的 data/ 產出，寫 data/infer/site.json。失敗丟例外（呼叫端記 SOFT_FAILS）。"""
    site = build_site(root)
    p = write(site, pathlib.Path(root) / "data" / "infer")
    log(f"[infer] 推論分頁：推論 1 {site['moves']['grade']}、推論 3 {site['lead']['grade']}、推論 4 {len(site['now']['rows'])} 個指標 → {p}（{p.stat().st_size / 1024:.0f} KB）")
    return site


# ───────────────────────── 給團隊念的摘要（--md） ─────────────────────────

def markdown(site, extra=None):
    """extra＝其他 section（規格 Q 的 data/infer/tests.json 若有 summary 也列進總表；沒有就只列這三條）。"""
    M, L, N = site["moves"], site["lead"], site["now"]
    rows = [(10, M["summary"]), (30, L["summary"]), (40, N["summary"])] + list(extra or [])
    rows.sort(key=lambda t: t[0])
    o = ["# 推論：哪些說法資料撐得住、哪些撐不住", "",
         f"判準 {site['registered']} 先寫進程式並 commit 才跑真資料（門檻、窗口、等級規則、隨機種子 {SEED}、{DRAWS} 次）。"
         + ("登記後的改動：" + "；".join(site["post_reg"]) if site.get("post_reg") else "登記後沒有改過判準。"), "",
         "## 總表", "", "| 問題 | 一句話答案 | 等級 | 樣本數 |", "|---|---|---|---|"]
    for _, s in rows:
        if s:
            o.append(f"| {s['question']} | {s['answer']} | {s['grade']} | {s['n']} |")
    o += ["", "等級規則（寫死，由程式給）：" + "；".join(f"「{g['grade']}」＝{g['rule']}" for g in site["grade_rules"]), "",
          "## 先看限制（每一條推論都適用）", ""] + [f"- {t}" for t in site["limits"]] + [""]
    o += ["## 推論 1：股市大跌時，錢往哪裡移？", "", "**資料顯示（事實）**", ""] + [f"- {t}" for t in M["facts"]]
    o += ["", "**推論與等級**", ""] + [f"- {t}" for t in M["infer"]]
    o += ["", "**跌 50% 時**（只列跌幅 ≥ 45% 的段，這是那幾段實際發生的變化範圍，不是預測）", ""] + [f"- {t}" for t in M["dd50_facts"]]
    o += ["", f"**跌 70% 時**：{M['dd70']['text']}", "", "**陷阱與限制**", ""] + [f"- {t}" for t in site["traps"]]
    segs = {s["id"]: s for s in M["segs"]}
    cr, co = M["groups"]["crisis"], M["groups"]["correction"]
    o += ["", "**動作 × 事件（危機組；格子＝段前 → 低點附近）**", "",
          "| 動作 | " + " | ".join(_seg_short(segs[i]["name"]) for i in cr) + " | 危機組 k/n | 修正組 ↑／↓／持平（n） |",
          "|---|" + "---|" * len(cr) + "---|---|"]
    for r in M["rows"] + M["prices"]:
        sc, so = r["sum"]["crisis"], r["sum"]["correction"]
        o.append(f"| {r['name']} | " + " | ".join(r["txt"][i] for i in cr)
                 + f" | {sc['kn']}（{sc['top']}）{'，背景（不評等）' if r['kind'] == 'price' else ''} | ↑{so['cnt']['↑']}／↓{so['cnt']['↓']}／持平{so['cnt']['持平']}"
                 + (f"／不一致{so['cnt']['不一致']}" if so["cnt"].get("不一致") else "") + f"（{so['n']}） |")
    CT = M.get("corr_test")
    if CT:
        o += ["", f"**修正組逐動作（登記後新增）**：{CT['text']}", "", "| 動作 | k/n | 原始 p | BH 校正後 | 等級 |", "|---|---|---|---|---|"]
        o += [f"| {x['name']} | {x['kn']} | {x['p_txt']} | {'成立' if x['bh'] else '不成立' if x['bh'] is False else '未檢定（n < 3）'} | {x['grade']} |" for x in CT["rows"]]
        o += ["", CT["card_text"], "", "等級規則表：" + "；".join(f"{g['rule']}＝{g['grade']}" for g in CT["grade_table"])]
    o += ["", "## 推論 3：大跌之前，機構有沒有先動？", "", "**資料顯示（事實）**", ""] + [f"- {t}" for t in L["facts"]]
    o += ["", "**推論與等級**", ""] + [f"- {t}" for t in L["infer"]]
    o += ["", f"- 窗口與對照：{PREREG['lead_text']}{PREREG['null_text']}", f"- {PREREG['lead_cap']}"]
    if L.get("scope"):
        o += [f"- **{L['scope']}**", "", "| 量 | 原版本等級 | 只用已公布讀數的等級 | 高點前讀數中已公布的 |", "|---|---|---|---|"]
        o += [f"| {m['name']} | {m['grade']} | {m['pub']['grade']} | {m['n_public']}/{m['n_read']} |" for m in L["measures"]]
        o += ["", f"- {L['pub_count_txt']}", "- 公布日規則：" + "；".join(L["pub_rules"].values()) + "。"]
    o += ["", "## 推論 4：現在的位置（描述，不是預測）", "", f"**{N['warn']}**", ""]
    o += ["| 指標 | 現在 | 日期 | 自己歷史的百分位 | " + " | ".join(x["name"] for x in N["refs"]) + " |", "|---|---|---|---|" + "---|" * len(N["refs"])]
    for r in N["rows"]:
        if r.get("cur") is None:
            o.append(f"| {r['name']} | 沒資料 | | |" + " |" * len(N["refs"]))
            continue
        cells = []
        for x in N["refs"]:
            v = r["refs"].get(x["id"])
            cells.append("沒資料" if not v else f"{_lvl(v['v'], r['unit'])}（{v['date']}，{v['cmp']}）")
        o.append(f"| {r['name']} | {_lvl(r['cur'], r['unit'])} | {r['date']} | 第 {fnum(r['pct'], 0)}（{r['first'][:4]} 起 {r['n_hist']} 筆） | " + " | ".join(cells) + " |")
    o += [""] + [f"- {t}" for t in N["facts"] if "那時只有" in t]
    o += ["", f"擁擠度的事前登記檢定：{N.get('cot_verdict') or '—'}", "", ROUND_NOTE, ""]
    return "\n".join(o)


# ───────────────────────── 自我測試（封閉：假資料，不連網） ─────────────────────────

def _fixture(dd_extra=None):
    """假資料：3 段危機＋2 段修正、週／季／年各一種序列、兩家 13F、一家 N-PORT。"""
    import numpy as np
    def weeks(a, n):
        d0 = _day(a)
        return [(d0 + dt.timedelta(days=7 * k)).isoformat() for k in range(n)]
    W = weeks("1999-01-05", 1400)       # 週二
    segs = []
    spec = [("c1", "2001 甲", "crisis", 49.0, "2000-03-21", "2001-01-02", "2002-10-08"),
            ("c2", "2008 乙", "crisis", 56.0, "2007-10-09", "2008-03-11", "2009-03-03"),
            ("c3", "2020 丙", "crisis", 34.0, "2020-02-18", "2020-01-21", "2020-03-17"),
            ("r1", "2018 丁", "correction", 19.0, "2018-09-18", "2018-08-07", "2018-12-25"),
            ("r2", "2022 戊", "correction", 25.0, "2022-01-04", "2022-02-22", "2022-10-11")]
    if dd_extra:
        spec.append(("x1", "假的大跌", "crisis", dd_extra, "2011-04-26", "2011-05-03", "2011-10-04"))
    def at(day):
        i = _idx_le(W, day)
        return W[i]
    for sid, nm, g, dd, pk, st, tr in spec:
        pre = at((_day(st) - dt.timedelta(days=28)).isoformat())
        trr = at(tr)
        aft = W[W.index(trr) + 12]
        segs.append(dict(id=sid, name=nm, group=g, dd=dd, peak_date=pk, start=st, trough_date=tr, pre_rep=pre, trough_rep=trr,
                         after=dict(weeks=12, date=aft), win=[at((_day(st) - dt.timedelta(days=84)).isoformat()), aft], basis="long",
                         insts=dict(ust10=dict(a=1.0, b=-2.0, d=-3.0), gold=dict(a=0.0, b=5.0, d=5.0))))
    eq = [10.0 - (5.0 if any(s["pre_rep"] < d <= s["trough_rep"] for s in segs) else 0.0) for d in W]   # 段內股票部位一律降 5
    flat = [1.0] * len(W)
    src = {f"cot_{m}": dict(freq="w", dates=W, vals=(eq if m == "equity" else flat), prov={}) for m in ("equity", "bond", "fx", "commodity")}
    for m in ("equity", "bond", "fx", "commodity"):
        src[f"cotz_{m}"] = dict(freq="w", dates=W, vals=[0.1 * (k % 20) for k in range(len(W))], prov=dict(unit="z"))
    Q = [_qend(f"{y}Q{q}") for y in range(2013, 2027) for q in (1, 2, 3, 4)][:-2]
    src["pf_eq_net"] = dict(freq="q", dates=Q, vals=[30.0 + k for k in range(len(Q))], prov=dict(unit="% 淨資產"))
    src["pf_cash"] = dict(freq="q", dates=Q, vals=[10.0] * len(Q), prov=dict(unit="% 淨資產"))
    src["brk_cash"] = dict(freq="y", dates=[f"{y}-12-31" for y in range(2009, 2026)], vals=[10.0 + y % 3 for y in range(2009, 2026)], prov=dict(unit="%"))
    def yrs(base):
        out = {}
        for y in range(1999, 2026):
            out[y] = dict(report=f"{y}-12-31", eq=1e9 * (1 + 0.1 * (y % 4)), n_pos=50, vs=y - 1 if y > 1999 else None,
                          tech_active=(-0.02 if y in (2001, 2002, 2008) else 0.01) * base, flow=-1e8 * base, tech_w=0.3, def_w=0.05, eq5=1e9,
                          put=1e8, call=2e8)
        return out
    src["f13"] = dict(a=dict(label="甲", years=yrs(1), latest=None), b=dict(label="乙", years=yrs(1), latest=None))
    src["nport"] = dict(equity=dict(aqr=dict(freq="q", dates=Q, vals=[50.0] * len(Q), prov={})))
    prices = {"spx": (W, np.array([100.0 - (30.0 if any(s["pre_rep"] < d <= s["trough_rep"] for s in segs) else 0.0) for d in W])),
              "us10y": (W, np.array([4.0] * len(W))), "dxy": (W, np.array([100.0] * len(W))), "gold": (W, np.array([100.0] * len(W))),
              "jpy": (W, np.array([110.0] * len(W)))}
    cot = dict(crisis=segs, test=dict(verdict="假的檢定結論"))
    return src, prices, dict(cot=cot, files={}, missing=[])


def selftest():
    import numpy as np  # noqa: F401
    bad = []
    def ok(c, msg):
        (print("  ok  ", msg) if c else (bad.append(msg), print("  FAIL", msg)))
    # 等級規則每一級
    ok(grade(6, True, prereg_pass=True, beats_null=True, descriptive=False) == "站得住", "站得住：事前登記＋校正後成立＋勝過隨機、段數 ≥ 5")
    ok(grade(6, True, prereg_pass=True, beats_null=True, descriptive=True) == "有一點跡象", "描述性的一致性最高只到「有一點跡象」")
    ok(grade(4, True, prereg_pass=True, beats_null=True, descriptive=False) == "有一點跡象", "樣本 < 5 段：最高「有一點跡象」")
    ok(grade(3, True) == "有一點跡象", "有一點跡象：方向一致但只有 3 段")
    ok(grade(3, False) == "看不出來", "看不出來：方向不一致")
    ok(grade(3, True, separable=False) == "看不出來", "看不出來：和隨機對照分不開")
    ok(grade(1, True) == "資料不足" and grade(0, False) == "資料不足", "資料不足：少於 2 段可比")
    # 方向、多數、一致、純運氣預期
    ok(direction(0.99, 1.0) == "持平" and direction(-1.0, 1.0) == "↓" and direction(1.2, 1.0) == "↑" and direction(None, 1.0) is None, "持平門檻：|變化| < 門檻＝持平")
    ok(majority(["↑", "↑", "↓"])[0] == "↑" and majority(["↑", "↓"])[0] == "不一致" and majority(["持平", "持平", "↑"])[0] == "持平" and majority([None])[0] is None, "多家格子的多數規則")
    ok(consistent(["↓", "↓", None]) == (True, "↓", 2) and consistent(["↓", "持平", "↓"])[0] is False and consistent(["↑"])[0] is False, "方向一致＝n ≥ 2 而且全部同一個非持平方向")
    ok(abs(chance_expect([3, 3, 2, 1]) - (0.25 + 0.25 + 0.5)) < 1e-12, "純運氣預期＝Σ 2 × 0.5^n（n < 2 不算）")
    # 四捨五入
    ok(str(dq(0.05, 1)) == "0.1" and str(dq(-0.05, 1)) == "-0.1" and str(dq(2.675, 2)) == "2.68" and str(dq(-0.04, 1)) == "0.0", "ROUND_HALF_UP（.x5 進位、負數往離 0 的方向；進位成 0 不帶負號）")
    # 時點規則
    S = dict(freq="q", dates=["2019-12-31", "2020-03-31", "2020-06-30", "2020-09-30"], vals=[1.0, 2.0, 3.0, 4.0])
    P = seg_points(S, dict(start="2020-01-17", trough_date="2020-03-23"))
    ok(P == dict(pre=0, low=1, post=2), f"季資料：段前＝開始日以前最後一筆、低點附近＝最近一筆、段後＝低點 + 84 天以後第一筆（{P}）")
    P2 = seg_points(dict(freq="y", dates=["2019-12-31", "2020-12-31", "2021-12-31"], vals=[1.0, 2.0, 3.0]), dict(start="2020-01-17", trough_date="2020-03-23"))
    ok(P2["low"] is None, "年資料：離低點超過 183 天就算沒資料（2020 新冠：年底離低點 283 天）")
    P3 = seg_points(dict(freq="y", dates=["2007-12-31", "2008-12-31", "2009-12-31"], vals=[1.0, 2.0, 3.0]), dict(start="2008-03-13", trough_date="2009-03-09"))
    ok(P3 == dict(pre=0, low=1, post=2), f"年資料：段後在低點附近那一筆之後（{P3}）")
    yrs = {2000: dict(eq=100.0, n_pos=50, vs=1999, tech_active=0.01, flow=5.0), 2001: dict(eq=90.0, n_pos=50, vs=2000, tech_active=-0.02, flow=-3.0),
           2002: dict(eq=80.0, n_pos=50, vs=2001, tech_active=-0.01, flow=-1.0), 2004: dict(eq=80.0, n_pos=50, vs=None, tech_active=None, flow=None)}
    ok(abs(f13_span(yrs, 2000, 2002, "tech") - (-3.0)) < 1e-9 and abs(f13_span(yrs, 2000, 2002, "flow") - (-4.0)) < 1e-9, "13F 跨年主動變化＝逐年相加")
    ok(f13_span(yrs, 2002, 2004, "tech") is None, "13F 中間缺一年就算沒資料")
    yrs[2001]["n_pos"] = 5
    ok(f13_span(yrs, 2000, 2002, "tech") is None, "13F 持股 < 10 檔的年份不用")
    # 隨機對照：固定種子可重現
    pool = [float(k) for k in range(37)]
    a1, a2, b1 = draw_null(pool, 3), draw_null(pool, 3), draw_null(pool, 4)
    ok(a1 == a2 and len(a1) == DRAWS and a1 != b1, f"隨機對照：同一個種子（{SEED}, 序號）重跑一模一樣、不同的量用不同序號")
    ok(pct_rank([1.0, 2.0, 3.0, 4.0], 2.0) == 50.0 and pct_rank([], 1.0) is None, "百分位＝隨機讀數 ≤ 實際的比例 × 100")
    # 整條流程（假資料）：k/n、事實句、跌 70%
    src, prices, meta = _fixture()
    site = build_site(src=src, prices=prices, meta=meta)
    M = site["moves"]
    r_eq = next(r for r in M["rows"] if r["id"] == "cot_equity")
    ok(r_eq["sum"]["crisis"]["kn"] == "3/3" and r_eq["sum"]["crisis"]["dir"] == "↓" and r_eq["sum"]["crisis"]["grade"] == "有一點跡象",
       f"k/n：假資料段內股票部位一律降 5 → 危機組 3/3 ↓（{r_eq['sum']['crisis']}）")
    ok(r_eq["sum"]["correction"]["cnt"]["↓"] == 2 and r_eq["sum"]["correction"]["n"] == 2, "k/n：修正組另外算（2/2）")
    r_b = next(r for r in M["rows"] if r["id"] == "cot_bond")
    ok(r_b["sum"]["crisis"]["cnt"]["持平"] == 3 and not r_b["sum"]["crisis"]["consistent"], "持平不算方向一致")
    r_g = next(r for r in M["rows"] if r["id"] == "cot_gold")
    ok(r_g["sum"]["crisis"]["kn"] == "3/3" and r_g["sum"]["crisis"]["dir"] == "↑", "逐標的格子讀 crisis[].insts 的 d")
    ok(M["dd70"]["n"] == 0 and M["dd70"].get("answer") == "沒有樣本，無法推論" and "不外插" in M["dd70"]["text"], "跌 70%：沒有樣本時寫「沒有樣本，無法推論」、不外插")
    ok(len(M["dd50"]["segs"]) == 2 and {s["id"] for s in M["dd50"]["segs"]} == {"c1", "c2"}, "跌 50%：只列跌幅 ≥ 45% 的段")
    # 段落圖（2026-12-07）：每條線帶自己的日期。原本四條線共用最後一個市場（商品）的日期，各市場缺的週不同就會錯位或筆數對不上
    nl = sum(len(c["cot"]["lines"]) for c in M["charts"].values())
    pr = seg_chart_problems(M["charts"], meta["cot"])
    ok(nl == 4 * len(M["segs"]) and not pr, f"段落圖：{len(M['charts'])} 段 {nl} 條線，每條線數值與日期等長、日期遞增且在窗口內、頂層 dates＝各線日期的聯集（{pr[:2]}）")
    c3 = next(s_ for s_ in meta["cot"]["crisis"] if s_["id"] == "c3")
    Wc = [d for d in src["cot_equity"]["dates"] if c3["win"][0] <= d <= c3["win"][1]]
    gap = dict(equity=Wc[5], bond=Wc[5], fx=Wc[5], commodity=Wc[6])       # 仿 2003 SARS：股債匯缺同一週、商品缺另一週（筆數相等、日期不同）
    def drop(S, days):
        keep = [(d, v) for d, v in zip(S["dates"], S["vals"]) if d not in days]
        return dict(S, dates=[d for d, _ in keep], vals=[v for _, v in keep])
    srcg = dict(src, **{f"cot_{m}": drop(src[f"cot_{m}"], {g}) for m, g in gap.items()})
    Rg = infer_moves(src, prices, meta["cot"])
    Cg = seg_charts(srcg, Rg, meta["cot"])
    Lg = {ln["id"]: ln for ln in Cg["c3"]["cot"]["lines"]}
    ok(all(Lg[m]["dates"] == [d for d in Wc if d != g] and len(Lg[m]["vals"]) == len(Wc) - 1 for m, g in gap.items())
       and Lg["equity"]["dates"] != Lg["commodity"]["dates"] and Cg["c3"]["cot"]["dates"] == Wc and not seg_chart_problems(Cg, meta["cot"]),
       f"段落圖：各市場缺的週不同時，每條線的日期是自己的（股票缺 {gap['equity']}、商品缺 {gap['commodity']}，筆數都是 {len(Wc) - 1}）、頂層 dates 是聯集（{len(Wc)} 天）")
    srch = dict(src, cot_commodity=drop(src["cot_commodity"], {Wc[6]}))      # 仿 1997：只有商品缺一週
    Ch = seg_charts(srch, Rg, meta["cot"])
    Lh = {ln["id"]: ln for ln in Ch["c3"]["cot"]["lines"]}
    ok(len(Lh["equity"]["vals"]) == len(Lh["equity"]["dates"]) == len(Wc) and len(Lh["commodity"]["vals"]) == len(Lh["commodity"]["dates"]) == len(Wc) - 1
       and not seg_chart_problems(Ch, meta["cot"]), f"段落圖：只有商品缺一週時，股票 {len(Wc)} 筆對 {len(Wc)} 天、商品 {len(Wc) - 1} 筆對 {len(Wc) - 1} 天")
    def broke(fn):
        X = json.loads(json.dumps(Cg))
        fn(X["c3"]["cot"])
        return seg_chart_problems(X, meta["cot"])
    # 每一種改壞都要被「對應的那一項」抓到（只看有沒有任何問題不夠：頂層聯集那一項會順便抓到別種錯）
    caught = [("線沒有自己的 dates（舊檔的形狀）", "沒有自己的 dates", broke(lambda c: [ln.pop("dates") for ln in c["lines"]])),
              ("數值比日期多一筆", "筆數對不上", broke(lambda c: c["lines"][0]["vals"].append(1.0))),
              ("四條線共用商品的日期（原本的錯）", "頂層 dates 不是各線日期的聯集", broke(lambda c: [ln.update(dates=list(c["lines"][3]["dates"])) for ln in c["lines"]])),
              ("日期順序顛倒", "沒有嚴格遞增", broke(lambda c: c["lines"][1]["dates"].reverse())),
              ("日期在窗口外", "不在窗口", broke(lambda c: c["lines"][2]["dates"].__setitem__(0, "1990-01-02"))),
              ("有一筆不是數字", "不是數字", broke(lambda c: c["lines"][0]["vals"].__setitem__(0, None))),
              ("頂層 dates 只是最後一條線的", "頂層 dates 不是各線日期的聯集", broke(lambda c: c.update(dates=list(c["lines"][3]["dates"]))))]
    hit = [(n, any(w in x for x in pb)) for n, w, pb in caught]
    ok(all(h for _, h in hit), "段落圖的形狀檢查抓得到：" + "、".join(f"{n}{'' if h else '（沒抓到）'}" for n, h in hit))
    src2, prices2, meta2 = _fixture(dd_extra=70.0)
    M2 = build_site(src=src2, prices=prices2, meta=meta2)["moves"]
    ok(M2["dd70"]["n"] == 1 and "answer" not in M2["dd70"], "跌 70%：有 ≥ 65% 的段時照實列出")
    facts = M["facts"] + M["dd50_facts"] + site["lead"]["facts"] + site["now"]["facts"]
    hit = [(w, t) for t in facts for w in FORBIDDEN if w in t]
    ok(not hit, f"事實句不含推論字眼（{FORBIDDEN}）：{hit[:2]}")
    infs = M["infer"][:1] + site["lead"]["infer"]
    ok(all("等級：" in t and "樣本" in t for t in infs), "推論句一定帶等級與樣本數")
    for k in ("moves", "lead", "now"):
        s = site[k]["summary"]
        ok(set(s) == {"question", "answer", "grade", "n"} and s["grade"] in GRADES + (PREREG["now_grade"],), f"{k} 的 summary＝{{question, answer, grade, n}}")
    ok(site["now"]["summary"]["grade"] == "描述，不是預測", "推論 4 等級固定寫「描述，不是預測」")
    L = site["lead"]
    ok(L["grade"] in GRADES and all(m["grade"] in GRADES for m in L["measures"]), "推論 3 每個量的等級由規則給")
    site_b = build_site(src=src, prices=prices, meta=meta)
    ok(json.dumps(site_b["lead"], sort_keys=True) == json.dumps(L, sort_keys=True), "推論 3 重跑一模一樣（隨機對照固定種子）")
    # 2026-11-28 修正：價格不評等、同一筆只算一次、13F 家數門檻、符號檢定與 BH
    ok(all(r["sum"][g]["grade"] == PRICE_GRADE for r in M["prices"] for g in ("crisis", "correction")), "價格列等級一律「背景（不評等）」")
    ok(all(r["kind"] != "price" for r in M["rows"]) and M["n_comp"] <= len(ACTIONS), "價格列不算進動作數與 k/n 的動作清單")
    dup = dict(cells={"a": dict(dir="↑", ya=2017, yb=2018), "b": dict(dir="↑", ya=2017, yb=2018), "c": dict(dir="↓", ya=2019, yb=2020)})
    ok(_dedup_dirs(dup, ["a", "b", "c"]) == ["↑", None, "↓"] and dup["cells"]["b"]["shared_with"] == "a", "同一組兩段用同一筆讀數只算一次，後面那段標共用")
    ok(abs(binom_two_sided(11, 13) - 0.0224609375) < 1e-12 and binom_two_sided(3, 6) == 1.0 and abs(binom_two_sided(5, 5) - 0.0625) < 1e-12, "雙尾符號檢定（11/13＝0.0225、5/5＝0.0625）")
    ok(bh_flags([0.01, 0.04, 0.2, None], 0.10) == [True, True, False, None] and bh_flags([0.05, 0.5], 0.10) == [True, False], "BH（q＝0.10）")
    CT = M["corr_test"]
    ok(CT["m"] == sum(1 for x in CT["rows"] if x["p"] is not None) and all(x["grade"] in GRADES + ("資料不足（2 段同向）",) for x in CT["rows"]), "修正組逐動作：比了幾個、等級在規則表裡")
    ok(corr_grade(dict(p=0.001, bh=True, n=13, k=13), True) == "站得住", "規則表 1：BH 成立而且整體勝過隨機＝站得住")
    ok(corr_grade(dict(p=0.001, bh=True, n=13, k=13), False) == "有一點跡象", "規則表 1 反例：BH 成立但整體沒勝過隨機＝有一點跡象（原始 p ≤ 0.10）")
    ok(corr_grade(dict(p=0.022, bh=False, n=13, k=11), False) == "有一點跡象", "規則表 2：原始 p ≤ 0.10、校正後不成立＝有一點跡象（11/13）")
    ok(corr_grade(dict(p=0.125, bh=False, n=4, k=4), False) == "看不出來", "規則表 3：原始 p > 0.10＝看不出來（4/4）")
    ok(corr_grade(dict(p=None, bh=None, n=2, k=2), False) == "資料不足（2 段同向）", "規則表 4：n < 3、2/2 同向＝資料不足（2 段同向）")
    ok(corr_grade(dict(p=None, bh=None, n=2, k=1), False) == "資料不足" and corr_grade(dict(p=None, bh=None, n=0, k=0), False) == "資料不足", "規則表 5：n < 3 其他＝資料不足")
    ok(CT["card_grade"] == ("有一點跡象" if CT["raw_obs"] > CT["raw_p95"] else "看不出來") and "第 95 百分位" in CT["card_text"], "卡片層級：原始 p ≤ 0.10 的個數要超過隨機第 95 百分位")
    ok(json.dumps(sign_tests(M["rows"], M["groups"]["correction"]), sort_keys=True) == json.dumps(CT, sort_keys=True), "符號檢定的隨機翻轉固定種子可重現")
    agg_rows = {r["id"]: r for r in site["now"]["rows"]}
    ok(agg_rows["n_f13_tech"].get("cur") is None, "13F 合計家數 < 5 的讀數不進分布與比較（假資料只有 2 家＝沒資料）")
    big = {k: dict(label=k, years={y: dict(report=f"{y}-12-31", eq=1e9, n_pos=50, tech_w=0.1 * (y % 3), def_w=0.0, eq5=1e9, put=1.0, call=1.0) for y in (2019, 2020, 2021)}, latest=None)
           for k in ("a", "b", "c", "d", "e")}
    big["a"]["years"][2018] = dict(report="2018-12-31", eq=1e9, n_pos=50, tech_w=0.99, def_w=0.0, eq5=1e9, put=1.0, call=1.0)
    rr = {r["id"]: r for r in infer_now(dict(f13=big))["rows"]}["n_f13_tech"]
    ok(rr["first"] == "2019-12-31" and rr["n_hist"] == 3 and "5～5 家" in rr["hist"], f"13F 合計：只有 1 家的 2018 不進歷史（{rr.get('hist')}）")
    ok(all("以來這個指標" in r["trend"] for r in site["now"]["rows"] if r.get("cur") is not None), "推論 4 每列常駐走向（年底對年底上升幾年）")
    ok(len(POST_REG_CHANGES) >= 5 and all("2026-11-2" in x for x in POST_REG_CHANGES), "登記後的改動寫進 POST_REG_CHANGES")
    # 2026-11-28 規格 R：圖用資料（viz）只加鍵、不改既有結果
    V = site["viz"]
    ok(V["tests"] is None and V["changes"] == VIZ_CHANGES and "只為呈現" in VIZ_CHANGES[0], "viz：假資料不讀 data/raw（檢定 A／B 的圖用資料是 null）、只為呈現的說明常駐")
    nulls2, ser2 = {}, {}
    L2 = infer_lead(src, meta["cot"], keep=nulls2)
    N2 = infer_now(src, keep=ser2)
    ok(json.dumps(_strip(L2["measures"]), sort_keys=True) == json.dumps(_strip(infer_lead(src, meta["cot"])["measures"]), sort_keys=True)
       and json.dumps(_strip(N2), sort_keys=True) == json.dumps(_strip(infer_now(src)), sort_keys=True), "viz：keep 參數不改推論 3／4 的回傳值")
    ok(all(V["lead_null"][k]["q05"] <= V["lead_null"][k]["q50"] <= V["lead_null"][k]["q95"] for k in V["lead_null"] if V["lead_null"][k]["n"]), "viz：隨機對照第 5 ≤ 50 ≤ 95 百分位")
    ev = {e["id"]: e for e in V["event"]}
    z = [pt for e in V["event"] if e["ok"] for v in e["per"].values() if v for pt in v["pts"] if pt[0] == 0]
    ok(z and all(pt[3] == 0 for pt in z) and ev["cot_equity"]["ok"], "viz：事件研究圖 0 期的變化一律是 0")
    ctx = dict(rows=[dict(id="a", n=13, up=11, down=2, k=11, p=binom_two_sided(11, 13)), dict(id="b", n=5, up=5, down=0, k=5, p=binom_two_sided(5, 5)),
                     dict(id="c", n=10, up=5, down=5, k=5, p=1.0), dict(id="d", n=10, up=5, down=5, k=5, p=1.0)], m=4)
    bn = viz_bh_need(ctx)["rows"]
    ok(bn["a"]["need"] == 11 and bn["b"]["need"] is None and bn["c"]["need"] == 9,
       f"viz：BH 要多一致（m＝4：11/13 的 p＝0.022 ≤ 0.1 × 1 ÷ 4 已成立；5/5 的 p＝0.0625 > 0.1 × 2 ÷ 4，全部同向也不成立；5/10 要到 9/10：p＝0.021，和 11/13 一起排前兩名、≤ 0.1 × 2 ÷ 4）（{bn}）")
    # 2026-11-28 稽核後：方向用原始值、公布日規則、只用已公布讀數的版本
    segx = dict(pre_rep="1998-08-25", trough_rep="1998-10-06", insts=dict(tbond=dict(a=8.6, b=9.6, d=1.0)),
                raw_insts=dict(tbond=dict(a=8.604572806531467, b=9.604319676661515)))
    cx = action_cells({}, segx, "cot_tbond", "cftc", "cftc_pp")
    ok(cx["dir"] == "持平" and abs(cx["d"] - 0.999746870130048) < 1e-12, f"邊界值：原始 +0.9997 判持平（進位後的 +1.0 不拿來判）（{cx['dir']}）")
    cy = action_cells({}, dict(segx, raw_insts={}), "cot_tbond", "cftc", "cftc_pp")
    ok(cy["raw"] is False, "沒有原始值時標明是從已進位的值判的")
    ok(make_pub("f13")("2019-12-31") == "2020-02-14", "公布日 13F：年底 ＋ 45 天（2019 年底 → 2020-02-14）")
    ok(make_pub("pf")("2019-12-31") == "2020-06-28", "公布日 Form PF：季末 ＋ 180 天（2019Q4 → 2020-06-28）")
    ok(make_pub("cot")("2020-02-18") == "2020-02-21", "公布日 CFTC：週二部位 → 當週週五公布（2020-02-18 → 02-21）")
    ok(make_pub("cot")("2019-01-08") == "2019-03-05" and make_pub("cot")("2019-03-12") == "2019-03-15", "公布日 CFTC：停擺期間取清單的結束日（2019-01-08 → 2019-03-05），停擺後照常週五")
    Sw = dict(freq="w", dates=["2020-01-28", "2020-02-04", "2020-02-11", "2020-02-18"], vals=[0.0, 1.0, 2.0, 3.0])
    ok(lead_series_reading(Sw, "2020-02-19", 1, pub=make_pub("cot"))[2] == "2020-02-11" and lead_series_reading(Sw, "2020-02-21", 1, pub=make_pub("cot"))[2] == "2020-02-18",
       "只用已公布讀數：CFTC 高點 02-19 時 02-18 的部位還沒公布（02-21）→ 用 02-11；高點在 02-21 就用 02-18")
    ok(make_pub("brk", brk_filed={2019: "2020-02-24"})("2019-12-31") == "2020-02-24" and make_pub("brk", brk_filed={})("2018-12-31") == "2019-03-01",
       "公布日 波克夏：10-K 申報日；沒有申報日用年底 ＋ 60 天")
    Sq = dict(freq="q", dates=[_qend(f"{y}Q{q}") for y in (2018, 2019) for q in (1, 2, 3, 4)], vals=[float(k) for k in range(8)])
    d0, a0, b0 = lead_series_reading(Sq, "2020-02-19", 4)
    d1, a1, b1 = lead_series_reading(Sq, "2020-02-19", 4, pub=make_pub("pf"))
    ok(b0 == "2019-12-31" and b1 == "2019-06-30" and a1 == "2018-06-30", f"只用已公布讀數：Form PF 退到 2019Q2（{b1}）")
    m13 = next(m for m in L["measures"] if m["id"] == "l_f13_tech")
    rp = {r["id"]: r for r in m13["rows_pub"]}
    ro = {r["id"]: r for r in m13["rows"]}
    ok(ro["r2"]["yb"] == 2021 and not ro["r2"]["public_before_peak"] and rp["r2"]["yb"] == 2020 and rp["r2"]["public_before_peak"],
       "只用已公布讀數：13F 高點 2022-01-04 時 2021 年底還沒公布 → 用再前一期 2020 年底")
    ok(ro["c3"]["public_before_peak"] and ro["c3"]["public_date"] == "2020-02-14", "13F 2019 年底在 2020-02-14 公布、高點 2020-02-18 前看得到")
    ok("grade_pub" in L and L["grade_pub"] in GRADES and all(m["pub"]["grade"] in GRADES for m in L["measures"]), "兩個版本都照同一套等級規則")
    md = markdown(site)
    ok("## 總表" in md and "推論 1" in md and "推論 3" in md and "推論 4" in md, "--md 有總表與三條推論")
    ok(all(w not in md for w in ("@", "mailto")), "--md 沒有 email")
    print(f"INFER SELFTEST {'PASSED' if not bad else 'FAILED'}（{len(bad)} 項失敗）")
    return not bad


def main(argv=None):
    ap = argparse.ArgumentParser(description="推論分頁：大跌時錢去哪、大跌前有沒有先動、現在的位置（只讀既有 data/，不連網）")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--md", action="store_true", help="印出給團隊在會議上念的摘要（Markdown）")
    ap.add_argument("--report", action="store_true", help="重算 data/infer/site.json 並印總表")
    a = ap.parse_args(argv)
    if a.selftest:
        return 0 if selftest() else 1
    if a.md:
        site = build_site()
        extra = []
        T = _load("data/infer/tests.json")
        for s in ((T or {}).get("sections") or []):
            if isinstance(s, dict) and s.get("summary") and s.get("order") is not None:
                extra.append((s["order"], s["summary"]))
        sys.stdout.write(markdown(site, extra))
        return 0
    if a.report:
        site = build(log=print)
        pr = seg_chart_problems(site["moves"]["charts"], _load(SRC["cot"]))
        print(f"[infer] 段落圖形狀檢查：{len(site['moves']['charts'])} 段、{sum(len((c.get('cot') or {}).get('lines') or []) for c in site['moves']['charts'].values())} 條線，"
              + ("每條線數值與日期等長、日期遞增且在窗口內" if not pr else f"有 {len(pr)} 個問題：{pr[:5]}"))
        if pr:
            return 1
        for k in ("moves", "lead", "now"):
            s = site[k]["summary"]
            print(f"- {s['question']}｜{s['grade']}｜{s['n']}｜{s['answer']}")
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    # `python3 -m gfd.infer` 時這個檔是 __main__，analysis／build import 的是另一個模組物件 gfd.infer：一律交給模組本尊執行（同 gfd/inst13f.py）
    from gfd import infer as _self
    sys.exit(_self.main())
