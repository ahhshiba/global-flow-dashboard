"""「推論」分頁的兩個事前登記檢定（2026-11-27，規格 Q）。

檢定 A（order 20）：熱錢部位的變化是走在價格前面（領先），還是跟在價格後面（追價）？外人在資料公布之後還剩多少資訊？
檢定 B（order 50）：機構在 13F 上主動加碼的產業，之後一年相對 S&P 500 有沒有比較好？

這一版只有判準（PREREG），還沒有任何程式碰過真資料：判準先 commit，之後的實作 commit 才跑。
跑過真資料之後不改判準；真的要改，寫進 POST_REG_CHANGES 並在頁面常駐揭露，原結果保留。
"""

# ───────────────────────── 事前登記的判準（2026-11-27 先 commit，再對真資料跑） ─────────────────────────
PREREG_VERSION = "infer-tests-prereg-1"
REGISTERED = "2026-11-27"

# ── 檢定 A：領先還是落後 ──
A_GROUPS = [
    # (組別 id, 來源, 部位序列, 方向, 價格序列, 價格單位, 頻率)
    # Form PF 合計（OFR；data/hfagg/site.json；季，2013Q1 起）
    dict(id="pf_equity", src="pf", pos="markets.equity.net", orient=1, px="^GSPC", unit="%", freq="q",
         name="Form PF 股市淨曝險占淨資產 × S&P 500"),
    dict(id="pf_bonds", src="pf", pos="markets.bonds.net", orient=1, px="^TNX", unit="bp", freq="q",
         name="Form PF 債市淨曝險占淨資產 × 10 年美債（殖利率 −變動）"),
    dict(id="pf_fx", src="pf", pos="markets.fx.net", orient=1, px="DX-Y.NYB", unit="-%", freq="q",
         name="Form PF 匯市淨曝險占淨資產 × 外幣兌美元（美元指數報酬取負號）"),
    dict(id="pf_cash", src="pf", pos="cash.long", orient=-1, px="^GSPC", unit="%", freq="q",
         name="Form PF 未設質現金占淨資產（取負號：現金減少＝加碼風險）× S&P 500"),
    dict(id="pf_gne", src="pf", pos="gne_pct", orient=1, px="^GSPC", unit="%", freq="q",
         name="Form PF 總名目曝險 ÷ 淨資產 × S&P 500"),
    # CFTC 對沖基金口徑（TFF Leveraged Funds／分類報告 Managed Money；2006-06 起；週）
    dict(id="tff_es", src="tff", pos="es", orient=1, px="^GSPC", unit="%", freq="w", name="CFTC 對沖基金口徑 E-mini S&P 500 × S&P 500"),
    dict(id="tff_ust10", src="tff", pos="ust10", orient=1, px="^TNX", unit="bp", freq="w", name="CFTC 對沖基金口徑 10 年美債 × 10 年殖利率 −變動"),
    dict(id="tff_dxy", src="tff", pos="dxy", orient=1, px="DX-Y.NYB", unit="%", freq="w", name="CFTC 對沖基金口徑 美元指數 × 美元指數"),
    dict(id="tff_gold", src="tff", pos="gold", orient=1, px="GC=F", unit="%", freq="w", name="CFTC Managed Money 黃金 × 黃金"),
    dict(id="tff_wti", src="tff", pos="wti", orient=1, px="CL=F", unit="%", freq="w", name="CFTC Managed Money WTI 原油 × 原油"),
    # CFTC 大型投機客口徑（舊口徑「非商業」；1995 起；週）——和上面不是同一群人，不接起來，分開做
    dict(id="leg_es", src="leg", pos="es", orient=1, px="^GSPC", unit="%", freq="w", name="CFTC 大型投機客口徑 S&P 500 × S&P 500"),
    dict(id="leg_ust10", src="leg", pos="ust10", orient=1, px="^TNX", unit="bp", freq="w", name="CFTC 大型投機客口徑 10 年美債 × 10 年殖利率 −變動"),
    dict(id="leg_dxy", src="leg", pos="dxy", orient=1, px="DX-Y.NYB", unit="%", freq="w", name="CFTC 大型投機客口徑 美元指數 × 美元指數"),
    dict(id="leg_gold", src="leg", pos="gold", orient=1, px="GC=F", unit="%", freq="w", name="CFTC 大型投機客口徑 黃金 × 黃金"),
    dict(id="leg_wti", src="leg", pos="wti", orient=1, px="CL=F", unit="%", freq="w", name="CFTC 大型投機客口徑 WTI 原油 × 原油"),
    # 13F 合計（11 家；年底申報；年）
    dict(id="f13_flow", src="f13", pos="decomp.flow_pct", orient=1, px="^GSPC", unit="%", freq="y",
         name="13F 11 家淨買進占前一年股票部位（跨機構中位數）× S&P 500"),
]
A = dict(
    hypotheses=dict(
        H1="追價：corr(Δpos_t, r_{t−1}) > 0（單尾）",
        H2="領先：corr(Δpos_t, r_{t+1}) ≠ 0（雙尾）",
        H2_avail="外人能用的領先：corr(Δpos_t, 公布後第一期報酬) ≠ 0（雙尾）",
    ),
    primary="主要檢定只看 k = −1（H1）與 k = +1（H2）兩格；其他 k 只畫圖、不算顯著性",
    lags=dict(w=13, q=4, y=3),                 # 圖上畫的 k 範圍 −L…+L
    block=dict(w=13, q=4, y=2),                # 區塊重排的區塊長度（期）
    perms=2000,
    seed=20261127,                             # 每格的種子＝sha256(f"{seed}|{組別}|{假說}") 前 12 碼（16 進位）
    stat="Pearson 相關（母體標準差）；Δpos_t＝部位_t − 部位_{t−1}（相鄰兩期都有值才算；相鄰＝該序列自己的前一筆，週資料相隔超過 10 天、季超過 100 天、年超過 380 天當缺值，那一期的報酬也當缺值）；13F 的部位序列本身就是當年淨買進（已經是變化），不再差分",
    returns=dict(
        w="週：部位日（週二）當天或以前最後一個收盤（距部位日 ≤ 7 天）之間的變化；r_t＝第 t−1 個部位日 → 第 t 個部位日",
        q="季：季末當天或以前最後一個收盤（≤ 7 天）之間的變化；r_t＝季 t−1 末 → 季 t 末",
        y="年：年底當天或以前最後一個收盤（≤ 7 天）之間的變化；r_t＝年 t−1 底 → 年 t 底",
        units="%＝簡單報酬；bp＝殖利率變動 × −100（殖利率跌＝債券漲）；-%＝簡單報酬取負號（美元指數漲＝外幣跌）",
        px_src="價格只用 data/raw/daily_cascade.json 既有日線（含 casestudy.despike 已知壞價修正），不連網",
    ),
    p_values=dict(
        H1="單尾 p＝(1 + 重排後相關 ≥ 實際相關的次數) / (1 + 2000)",
        H2="雙尾 p＝(1 + 重排後 |相關| ≥ |實際相關| 的次數) / (1 + 2000)",
        perm="區塊重排：配對好的 (Δpos_t, r_{t+k}) 依時間排好，把 Δpos 切成固定長度的連續區塊（最後一塊可以較短），整塊打亂順序，r 不動",
    ),
    bh=dict(
        main="全部 16 組 × {H1, H2}＝32 個檢定一起做 Benjamini–Hochberg，q = 0.10",
        avail="可得性版本另成一族：16 組 × H2_avail＝16 個檢定一起做 BH，q = 0.10",
        fixed_m="檢定數 m 事前固定：樣本不足的格子照樣算 p、照樣算進 m（比較保守）；只有完全算不出 p 的格子（沒有任何配對）不算進 m，並寫明",
        q=0.10,
    ),
    avail=dict(
        pf_days=180,    # Form PF：季末 + 180 天（data/raw/hfagg：最新 2026Q2 在 2026-09-16 更新＝季末後 78 天；顧問季末後 60 天內申報；保守取 180）
        f13_days=45,    # 13F：季末（年底）+ 45 天
        cot_days=7,     # CFTC：部位日 + 7 天後（含）的第一個收盤（沿用 gfd/cot.py 的 entry_lag_days）
        horizon=dict(w=7, q=91, y=365),         # 公布後第一期：起算＝公布日當天或以後第一個收盤（距離 ≤ 7 天）；出場＝起算日 + 天數（含）以前最後一個收盤（距離目標 ≤ 7 天）
        shutdown="CFTC 政府停擺期間的部位日（公布日晚了數週）不進可得性版本（同 gfd/cot.py）",
    ),
    random_control=dict(
        n=500,
        seed=20261128,                           # 每組的種子＝sha256(f"{seed}|{組別}|ar1") 前 12 碼
        how="把部位序列換成 AR(1) 隨機序列：係數 φ 與殘差標準差取自實際部位序列（相鄰兩期都有值的配對做最小平方，先去平均），"
            "φ 限制在 [−0.99, 0.99]；起點取平穩分布；缺值的位置照實際序列留空；13F 直接模擬淨買進序列（不差分）。"
            "每條隨機序列算同樣三個統計量（H1 的相關、H2 的 |相關|、H2_avail 的 |相關|），報告實際值落在 500 條的第幾百分位",
        pct="百分位＝100 × (隨機值 < 實際值的條數 + 0.5 × 相等的條數) / 500",
    ),
    min_n=20,                                    # 配對期數 < 20＝資料不足
    grade=[
        "資料不足：配對期數 < 20",
        "站得住：BH 校正後成立，而且實際值勝過隨機對照的第 95 百分位（H1 比相關、H2 比 |相關|）",
        "有一點跡象：原始 p ≤ 0.10，但沒過校正（或沒勝過隨機對照的第 95 百分位）",
        "看不出來：其他",
    ],
    card_grade="卡片總等級＝H2（原始時點）16 組裡最高的等級；但「有一點跡象」的組數沒有超過純運氣預期（0.10 × 16 ＝ 1.6 組）時，總等級降為「看不出來」。"
               "追價（H1）與可得性（H2_avail）用同一條規則各給一個等級，一起列在卡上",
    excluded="13F 最新一季（2026-09-30，和前一年底比是 9 個月）不放進年序列；13F 只用前後兩期都是年底、而且相鄰兩年的拆解；一年至少 3 家才算",
    pf_fx_note="Form PF 匯市＝貨幣交換與非美元存款，OFR 沒有寫明正負號是否等於「做多外幣」；這裡登記為正＝做多外幣，H1 的方向因此有不確定性（H2 是雙尾，不受影響）",
)

# ── 檢定 B：主動加碼的產業之後有沒有比較好 ──
SECTOR_PX = {      # 13F 產業（SIC 分類，gfd/inst13f.py SECTORS）→ 既有日線（data/raw/daily_cascade.json）
    "科技": "XLK", "非必需消費": "XLY", "必需消費": "XLP", "金融": "XLF", "工業": "XLI",
    "能源": "XLE", "原物料": "XLB", "公用事業": "XLU",
}
SECTOR_UNMATCHED = {   # 既有快取沒有對應序列；不硬配、不新抓（清單交主對話決定）
    "醫療": "快取裡沒有醫療產業 ETF（XLV）或代理基金",
    "通訊與網路媒體": "快取裡沒有通訊服務 ETF（XLC，2018 年才有）或代理基金",
    "房地產": "快取裡沒有房地產 ETF（XLRE，2015 年才有）或代理基金",
}
B = dict(
    sectors="11 個產業（SIC 分類；「ETF／基金」「未分類」不納入）；其中 8 個對得到價格（SECTOR_PX），IC 只用這 8 個；對不到的 3 個列在 SECTOR_UNMATCHED",
    signal="每家每年各產業的主動變化 active（gfd/inst13f_profiles.decompose：實際比重 − 一整年不交易時的比重）；只用前後兩期都是年底、相鄰兩年的拆解（vs＝year−1、兩期 not_q4＝False），沒有持有的產業 active＝0",
    agg=dict(ew="等權：當年有拆解的機構 active 簡單平均（主要）", vw="市值加權：權重＝各機構前一年底 13F 股票部位市值 v0"),
    min_inst=3,     # 合計：一年至少 3 家才算
    windows=dict(
        m12="可得性：年 t 的年底 13F 在 t+1 年 2 月中公布 → 報酬從 t+1 年 3 月第一個交易日的收盤起算，到 t+2 年 3 月 1 日以前最後一個收盤（12 個月）",
        m3="3 個月版：t+1 年 3 月第一個交易日收盤 → t+1 年 6 月 1 日以前最後一個收盤",
        pre12="反向檢查（追價）：t−1 年底（12-31 當天或以前最後一個收盤）→ t 年底，也就是主動變化發生的那一年",
        rel="相對報酬＝產業 ETF 簡單報酬 − S&P 500（^GSPC）簡單報酬；兩邊都是價格（不含息）",
        era="窗口起點早於 1998-12-22（XL 系列 ETF 上市）的不算（不用代理基金）；窗口沒走完的不算",
    ),
    ic="每年一個 rank IC＝Spearman（同值取平均名次）：產業主動變化 vs 之後相對報酬（8 個產業；任一邊全部相同＝那年不算）；歷年 IC 的平均與 t 值（平均 ÷ (樣本標準差 / √年數)）",
    primary="主要檢定只有一個：等權、12 個月、全部機構的平均 IC > 0（單尾）",
    secondary=["等權 3 個月", "市值加權 12 個月", "每家機構各自的 12 個月 IC（11 個）", "focus 五家（data/inst13f/profiles.json 的 focus）等權合計 12 個月"],
    m=15,           # 主要 1 ＋ 次要 14 ＝ 15 個檢定一起做 BH（q = 0.10）
    reverse="反向檢查：等權合計的主動變化 vs 之前 12 個月相對報酬的平均 IC（雙尾），單獨一個檢定，不併入上面 15 個（回答的是另一個問題：機構是不是買已經漲的）",
    null=dict(perms=2000, seed=20261129,
              how="隨機對照＝每年把 8 個產業的報酬標籤打亂（每一次抽樣裡，每一年各自獨立打亂），算平均 IC，2000 次；種子＝sha256(f\"{seed}|{檢定 id}\") 前 12 碼",
              p="單尾 p＝(1 + 打亂後平均 IC ≥ 實際的次數) / (1 + 2000)；反向檢查雙尾：|平均 IC| 比較"),
    min_years=15,   # 年數 < 15＝資料不足（照樣算 p、算進 m）
    grade=[
        "資料不足：IC 年數 < 15",
        "站得住：BH 校正後成立，而且實際平均 IC 勝過隨機對照的第 95 百分位",
        "有一點跡象：原始 p ≤ 0.10，但沒過校正",
        "看不出來：其他",
    ],
    card_grade="卡片總等級＝主要檢定的等級",
    cases=[
        "案例 1（2020 消費／醫療）：2020 年（2019 底 → 2020 底）非必需消費、必需消費、醫療三個產業，各找主動加碼（active）最多的那一家；之後 12 個月的相對報酬用檢定 B 的可得性窗口",
        "案例 2（2023 科技）：2023 年科技產業主動加碼最多的那一家；同上",
        "案例 3（「某類別 23% → 7%」，另查規格動機裡的 27% → 7%、17% → 35%）：所有機構、所有產業（含 ETF／基金，不含未分類）的年底比重，"
        "找兩年 a < b 使 a 年比重四捨五入到整數 % 等於前一個數、b 年等於後一個數；有多組時取 b − a 最小、再取 |比重變化| 最大、再取最早；"
        "報告 b 年之後 12 個月（b+1 年 3 月起）的相對報酬；找不到就寫找不到；沒有價格序列就寫沒有",
    ],
)

ROUNDING = "規則產生的句子裡的數字一律從未四捨五入的原始值只四捨五入一次（ROUND_HALF_UP）"
FINGERPRINT = "輸入指紋＝CFTC 原始 zip 的雜湊清單、daily_cascade.json 位元組雜湊、Form PF 用到的序列、13F 用到的欄位、判準與程式原始碼雜湊；沒變就沿用 data/infer/tests.json"
POST_REG_CHANGES = []   # 跑過真資料之後的任何更動都記在這裡（頁面常駐揭露），原結果保留


def main(argv=None):
    raise SystemExit("判準登記版：還沒有實作（下一個 commit 才實作、才跑真資料）")


if __name__ == "__main__":
    import sys
    from gfd import infer_tests as _self
    sys.exit(_self.main())
