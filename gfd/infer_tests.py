"""「推論」分頁的兩個事前登記檢定（2026-11-27，規格 Q）。

檢定 A（order 20）：熱錢部位的變化是走在價格前面（領先），還是跟在價格後面（追價）？外人在資料公布之後還剩多少資訊？
檢定 B（order 50）：機構在 13F 上主動加碼的產業，之後一年相對 S&P 500 有沒有比較好？

判準（下面的 A_GROUPS／A／SECTOR_PX／B）在 commit 2da1260、9df29af 先登記，之後的 commit 才實作、才對真資料跑。
跑過真資料之後不改判準；真的要改，寫進 POST_REG_CHANGES 並在頁面常駐揭露，原結果保留。

輸入（全部已在 data/，不連網）：data/hfagg/site.json（Form PF）、data/raw/cot/（CFTC 原始快取，經 gfd/cot.py、gfd/cot_long.py 的既有解析）、
data/inst13f/profiles.json（13F 拆解）、data/raw/daily_cascade.json（價格日線）。輸出 data/infer/tests.json（build 進 docs/data/infer_tests.json，延後載入）。

python3 -m gfd.infer_tests            輸入指紋沒變就沿用，否則重算（約 1 分鐘）
python3 -m gfd.infer_tests --force    不管指紋重算
python3 -m gfd.infer_tests --md       會議用摘要（Markdown）
python3 -m gfd.infer_tests --selftest 封閉自我測試（合成資料：一組真的領先、一組純雜訊；不連網、不讀正式 data/）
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
# 跑過真資料之後的任何更動都記在這裡（頁面常駐揭露），原結果保留。下面三條都在第一次結果（06cbaad）之後、由主對話要求，先 commit 這段再跑。
POST_REG_CHANGES = [
    "更動 1（2026-11-27，方向更保守）：卡片層級的「有一點跡象」門檻改嚴。原規則（2da1260）：卡片總等級＝各組最高等級，但「有一點跡象」的組數沒有超過 0.10 × 組數時降為「看不出來」。"
    "新規則：「站得住」不變（任一組站得住）；要給「有一點跡象」，原始 p ≤ 0.10 的組數必須超過隨機對照在同樣組數下「原始 p ≤ 0.10 組數」分布的第 95 百分位（最近名次法），否則「看不出來」。"
    "隨機對照：檢定 A 用已有的 AR(1) 隨機序列（每組 500 條；第 j 條的 p 值用該組自己的 2000 次區塊重排分布換算，再把同一族各組的第 j 條放在一起數）；"
    "檢定 B 用已有的標籤打亂（每個檢定第 j 次打亂的平均 IC 用自己的 2000 次分布換算 p，再把 15 個檢定的第 j 次放在一起數）。"
    "組與組之間當作獨立（實際上兩個 CFTC 口徑、各檢定 B 的版本彼此重疊，真實分布更寬，這個門檻可能偏低）。追價、領先、公布後可用、檢定 B 都套用；新舊等級並列。",
    "更動 2（2026-11-27，主對話決定可以抓）：補醫療 XLV、通訊與網路媒體 XLC、房地產 XLRE 的 Yahoo 日線（和 daily_cascade 同一個抓取函式、未還原收盤；另存 data/raw/infer_sectors.json，不進 cascade 清單）。"
    "原本 8 個產業的結果仍是主要結果；另外並列 11 個產業版（同樣 15 個檢定＋反向檢查，自成一族做 BH；XLC 2018-06、XLRE 2015-10 上市以前的窗口那個產業照實缺，那一年只用有價格的產業）；會議案例的醫療格改用 XLV。",
    "更動 3（2026-11-27，只改文字、不改檢定）：總表的答案改成追價／領先／公布後可用三段；推論句旁常駐效果大小（r²＝一期報酬能解釋的部位變化比例）。",
]
CARD_RULE_V2 = dict(q=0.10, pct=95, n_null_a="AR(1) 每組 500 條", n_null_b="標籤打亂 2000 次")
SECTOR_PX_EXTRA = {"醫療": "XLV", "通訊與網路媒體": "XLC", "房地產": "XLRE"}
INFER_SECTORS_CACHE = "data/raw/infer_sectors.json"      # 更動 2 的快取；analyze 只讀，超過 7 天且不是 GFD_INFER_OFFLINE=1 才更新
INFER_SECTORS_STALE_DAYS = 7
# 第一次對真資料跑（2026-11-27）：程式＝commit 6efc40c，輸入指紋 499eb19442ffa4df8806，data/infer/tests.json sha256 f96d331b280e…（PYTHONHASHSEED 1／2 相同）。
FIRST_RUN = dict(code_commit="6efc40c", fingerprint="499eb19442ffa4df8806", tests_sha256="f96d331b280e745f404fd10bf0d3ccecd55ef71f662887a2f130099595e52a40")


# ═════════════════════════ 實作（2026-11-27，判準 commit 2da1260／9df29af 之後才寫、才跑） ═════════════════════════
# 只用標準庫做統計（重排、AR(1)、BH 都自己寫）；讀 CFTC 原始快取沿用 gfd/cot.py、gfd/cot_long.py 的既有函式，
# 價格的已知壞價修正沿用 gfd/casestudy.despike（這幾個既有模組本身用 numpy，這裡只呼叫、不直接用）。
import argparse
import bisect
import datetime as dt
import hashlib
import itertools
import json
import math
import operator
import os
import pathlib
import random
import statistics
import sys
from decimal import Decimal, ROUND_HALF_UP

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = DATA / "infer" / "tests.json"
VERSION = "infer-tests-1"
GRADES = ("站得住", "有一點跡象", "看不出來", "資料不足")
GAP_DAYS = dict(w=10, q=100, y=380)
FREQ_NAME = dict(w="週", q="季", y="年")
PX_NAME = {"^GSPC": "S&P 500（^GSPC，價格指數）", "^TNX": "美國 10 年殖利率（^TNX）", "DX-Y.NYB": "美元指數（DX-Y.NYB）",
           "GC=F": "黃金近月（GC=F；2000-08-29 以前接倫敦黃金下午定盤價）", "CL=F": "WTI 原油近月（CL=F；2000-08-22 以前接 EIA 現貨價）"}
SRC_NAME = dict(pf="Form PF 合計（OFR，data/hfagg/site.json）", tff="CFTC 對沖基金口徑（gfd/cot.py 原始快取）",
                leg="CFTC 大型投機客口徑（gfd/cot_long.py 原始快取）", f13="13F 11 家年底申報拆解（data/inst13f/profiles.json）")


# ───────────────────────── 小工具 ─────────────────────────
def rnd(v, nd=2):
    """ROUND_HALF_UP，從原始值（最短十進位表示）只進位一次；回傳字串（None → "—"）。"""
    if v is None or not isinstance(v, (int, float)) or not math.isfinite(v):
        return "—"
    q = Decimal(1).scaleb(-nd) if nd > 0 else Decimal(1)
    s = str(Decimal(repr(float(v))).quantize(q, rounding=ROUND_HALF_UP))
    if s.startswith("-") and not any(c in "123456789" for c in s):
        s = s[1:]
    return s


def sgn(v, nd=2):
    s = rnd(v, nd)
    return s if s.startswith("-") or s == "—" else "+" + s


def _ord(iso):
    return dt.date(int(iso[:4]), int(iso[5:7]), int(iso[8:10])).toordinal()


def _iso(o):
    return dt.date.fromordinal(o).isoformat()


def _seed(base, *key):
    return int(hashlib.sha256("|".join(map(str, (base,) + key)).encode()).hexdigest()[:12], 16)


def _f(v):
    return v if v is None else float(v)


def corr(xs, ys):
    """Pearson（母體標準差）；任一邊沒有變異 → None。"""
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs) / n)
    sy = math.sqrt(sum((y - my) ** 2 for y in ys) / n)
    if sx == 0 or sy == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (n * sx * sy)


def _z(v):
    n = len(v)
    m = sum(v) / n
    s = math.sqrt(sum((x - m) ** 2 for x in v) / n)
    return None if s == 0 else [(x - m) / s for x in v]


def ranks(v):
    """平均名次（1 起）。"""
    order = sorted(range(len(v)), key=lambda i: v[i])
    out = [0.0] * len(v)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2.0 + 1
        i = j + 1
    return out


def spearman(a, b):
    return corr(ranks(a), ranks(b))


def bh(ps, q=0.10):
    """Benjamini–Hochberg：回傳 (每個 p 是否過關, 調整後 q 值)。None 不算進 m。"""
    idx = [i for i, p in enumerate(ps) if p is not None]
    m = len(idx)
    sig, qv = [False] * len(ps), [None] * len(ps)
    if not m:
        return sig, qv
    order = sorted(idx, key=lambda i: (ps[i], i))
    kmax = 0
    for rank, i in enumerate(order, 1):
        if ps[i] <= q * rank / m:
            kmax = rank
    for rank, i in enumerate(order, 1):
        sig[i] = rank <= kmax
    run = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        run = min(run, ps[i] * m / rank)
        qv[i] = run
    return sig, qv


def pct_of(obs, null):
    if obs is None or not null:
        return None
    lt = sum(1 for v in null if v < obs)
    eq = sum(1 for v in null if v == obs)
    return 100.0 * (lt + 0.5 * eq) / len(null)


# ───────────────────────── 價格 ─────────────────────────
class Px:
    """一條日線：dates（ISO）、ords、closes（float，缺值 nan）。"""

    def __init__(self, sym, dates, closes):
        self.sym = sym
        self.dates = list(dates)
        self.ords = [_ord(d) for d in self.dates]
        self.c = [float(v) if v is not None else float("nan") for v in closes]

    def ok(self, i):
        v = self.c[i]
        return math.isfinite(v) and v > 0

    def le(self, day, maxgap=7):
        """day（ordinal）當天或以前最後一個有效收盤的位置（距離 ≤ maxgap 天），沒有 → None。"""
        i = bisect.bisect_right(self.ords, day) - 1
        while i >= 0 and not self.ok(i):
            i -= 1
        return i if i >= 0 and day - self.ords[i] <= maxgap else None

    def ge(self, day, maxgap=7):
        i = bisect.bisect_left(self.ords, day)
        while i < len(self.ords) and not self.ok(i):
            i += 1
        return i if i < len(self.ords) and self.ords[i] - day <= maxgap else None

    def lt(self, day):
        """day 之前（不含）最後一個有效收盤。"""
        i = bisect.bisect_left(self.ords, day) - 1
        while i >= 0 and not self.ok(i):
            i -= 1
        return i if i >= 0 else None

    def chg(self, i, j, unit):
        a, b = self.c[i], self.c[j]
        if unit == "bp":
            return -(b - a) * 100.0
        r = 100.0 * (b / a - 1)
        return -r if unit == "-%" else r

    def fwd(self, day, lag, horizon, unit):
        """公布後第一期：起算＝day + lag 當天或以後第一個收盤（≤ 7 天）；出場＝起算 + horizon 天（含）以前最後一個收盤（距目標 ≤ 7 天）；沒走完 → None。"""
        e0 = day + lag
        i = self.ge(e0)
        if i is None:
            return None, None, None
        tgt = self.ords[i] + horizon
        if tgt > self.ords[-1]:
            return None, None, None
        j = self.le(tgt)
        if j is None or j <= i:
            return None, None, None
        return self.chg(i, j, unit), self.dates[i], self.dates[j]


def load_px(raw, syms):
    from . import casestudy as CSY
    ser = json.loads((pathlib.Path(raw) / "daily_cascade.json").read_text(encoding="utf-8")).get("series", {})
    ext = _sectors_cache(raw).get("series") or {}
    ser = dict(ser, **{s: ext[s] for s in SECTOR_PX_EXTRA.values() if s in ext and s not in ser and s in syms})
    out, fixes = {}, {}
    for s in syms:
        rec = ser.get(s)
        if not rec:
            continue
        c = [float(v) if v is not None else float("nan") for v in rec["closes"]]
        if s != "^TNX":
            c, fx = CSY.despike(s, rec["dates"], c)
            fixes[s] = len(fx)
        out[s] = Px(s, rec["dates"], c)
    return out, fixes


# ───────────────────────── 更動 2：XLV／XLC／XLRE 的獨立快取 ─────────────────────────
LAST_FETCH_ERROR = None


def _sectors_cache(raw):
    p = pathlib.Path(raw) / pathlib.Path(INFER_SECTORS_CACHE).name
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def offline():
    return os.environ.get("GFD_INFER_OFFLINE") == "1"


def refresh_sectors(raw=None, log=print, fetcher=None, now=None, force=False):
    """快取上次成功超過 7 天（而且上次嘗試超過 20 小時）才抓；GFD_INFER_OFFLINE=1 一律不連網。三檔各一次請求（Yahoo 日線，
    和 daily_cascade 同一個函式 gfd.sources.yahoo_chart、未還原收盤；User-Agent 是 gfd/sources.py 的通用名稱）。
    回傳 None＝沒事或成功；字串＝失敗原因（呼叫端記 SOFT_FAILS）。失敗的那一檔保留舊資料。"""
    global LAST_FETCH_ERROR
    LAST_FETCH_ERROR = None
    if offline():
        return None
    raw = pathlib.Path(raw or ROOT / "data" / "raw")
    now = now or dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    old = _sectors_cache(raw)
    def age_h(k):
        try:
            return (now - dt.datetime.fromisoformat(old[k])).total_seconds() / 3600
        except (KeyError, TypeError, ValueError):
            return 1e9
    if not force and (age_h("ok_at") < 24 * INFER_SECTORS_STALE_DAYS or age_h("attempt_at") < 20):
        return None
    if fetcher is None:
        from . import config as CF, sources as S
        def fetcher(sym):
            rows, _meta = S.yahoo_chart(sym, interval="1d", start=CF.CASCADE_START, adjusted=False, completed_only=True)
            return rows
    series = dict(old.get("series") or {})
    errs, reqs = [], list(old.get("requests") or [])
    for sym in SECTOR_PX_EXTRA.values():
        try:
            rows = fetcher(sym)
            if len(rows) < 250:
                raise RuntimeError(f"日線只有 {len(rows)} 筆")
            series[sym] = dict(dates=[d.isoformat() if hasattr(d, "isoformat") else str(d) for d, _v in rows], closes=[float(v) for _d, v in rows])
            reqs.append(dict(at=now.isoformat(timespec="seconds"), sym=sym, host="query1.finance.yahoo.com", ok=True, rows=len(rows)))
        except Exception as e:  # noqa: BLE001 - 失敗保留舊資料、記原因
            errs.append(f"{sym}：{type(e).__name__}: {e}")
            reqs.append(dict(at=now.isoformat(timespec="seconds"), sym=sym, host="query1.finance.yahoo.com", ok=False, err=type(e).__name__))
    out = dict(old, series=series, attempt_at=now.isoformat(timespec="seconds"), errors=errs, requests=reqs[-60:],
               source="Yahoo 日線（gfd.sources.yahoo_chart，adjusted=False，同 daily_cascade）")
    if not errs:
        out["ok_at"] = now.isoformat(timespec="seconds")
    p = raw / pathlib.Path(INFER_SECTORS_CACHE).name
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)
    log(f"[infer_tests] 產業日線（XLV／XLC／XLRE）：{len(SECTOR_PX_EXTRA) - len(errs)}／{len(SECTOR_PX_EXTRA)} 成功" + (f"；失敗：{'；'.join(errs)}" if errs else ""))
    LAST_FETCH_ERROR = "；".join(errs) or None
    return LAST_FETCH_ERROR


# ───────────────────────── 部位序列 ─────────────────────────
def pf_series(hf, path):
    if path == "gne_pct":
        return list(hf["gne_pct"])
    a, b, c = (path.split(".") + [None])[:3]
    if a == "markets":
        m = next(x for x in hf["markets"] if x["id"] == b)
        return list(m[c])
    if a == "cash":
        return list(hf["cash"][b])
    raise KeyError(path)


def cot_series(src, iid, rows):
    """CFTC 某標的的週序列（只取有值的週）：[(部位日, 淨部位占未平倉 %)]。公式同 gfd/cot.py prepare／gfd/cot_long.py prepare_long。"""
    from . import cot as C, cot_long as CL
    out = []
    if src == "tff":
        lr = C.leg_rows(C.INST[iid], rows)
        for d in sorted(lr):
            rec = lr[d]
            if rec.get("oi") and rec.get("lf_l") is not None and rec.get("lf_s") is not None:
                out.append((d, 100.0 * (rec["lf_l"] - rec["lf_s"]) / rec["oi"]))
        return out
    legs = CL.LEGACY.get(iid, [])
    for d in sorted({d for (_c, d) in rows}):
        nv, ov, used = 0, 0, 0
        for leg in legs:
            if not CL._active(leg, d):
                continue
            rec = rows.get((leg[0], d))
            if not rec or not rec.get("oi") or rec.get("l") is None or rec.get("s") is None:
                continue
            nv += leg[3] * (rec["l"] - rec["s"])
            ov += leg[3] * rec["oi"]
            used += 1
        if used and ov > 0:
            out.append((d, 100.0 * nv / ov))
    return out


def f13_years(prof):
    """{機構 key: {年: 拆解}}：只留前後兩期都是年底、相鄰兩年的拆解。"""
    out = {}
    for ins in prof.get("institutions", []):
        ys = {y["year"]: y for y in ins.get("years", [])}
        got = {}
        for t, y in sorted(ys.items()):
            p = ys.get(t - 1)
            if y.get("decomp") and not y.get("not_q4") and y.get("vs") == t - 1 and p is not None and not p.get("not_q4"):
                got[t] = y["decomp"]
        out[ins["key"]] = got
    return out


def f13_flow_series(fy, min_inst):
    years = sorted({t for v in fy.values() for t in v})
    out = []
    for t in years:
        vals = [fy[k][t]["flow_pct"] for k in sorted(fy) if t in fy[k] and fy[k][t].get("flow_pct") is not None]
        if len(vals) >= min_inst:
            out.append((f"{t}-12-31", 100.0 * statistics.median(vals), len(vals)))
    return out


# ───────────────────────── 檢定 A：一組的資料 ─────────────────────────
def group_data(g, obs, px, shutdown=None):
    """obs＝[(日期, 部位值)]（依日期排好；部位值可為 None）→ 一組的期序列：x（方向調整後的 Δpos）、r（該期報酬）、av（公布後第一期報酬）。"""
    f, unit = g["freq"], g["unit"]
    gap = GAP_DAYS[f]
    dates = [d for d, _ in obs]
    pos = [v for _, v in obs]
    T = len(dates)
    x, r, av, av_win = [None] * T, [None] * T, [None] * T, [None] * T
    idx = [px.le(_ord(d)) for d in dates] if px else [None] * T
    for t in range(1, T):
        if _ord(dates[t]) - _ord(dates[t - 1]) > gap:
            continue
        if g["src"] != "f13" and pos[t] is not None and pos[t - 1] is not None:
            x[t] = g["orient"] * (pos[t] - pos[t - 1])
        if idx[t] is not None and idx[t - 1] is not None and idx[t] > idx[t - 1]:
            r[t] = px.chg(idx[t - 1], idx[t], unit)
    if g["src"] == "f13":
        for t in range(T):
            x[t] = None if pos[t] is None else g["orient"] * pos[t]
        if T and idx[0] is not None:
            # 第一年的報酬：前一年底 → 這一年底
            i0 = px.le(_ord(f"{int(dates[0][:4]) - 1}-12-31"))
            if i0 is not None and idx[0] > i0:
                r[0] = px.chg(i0, idx[0], unit)
    lag = dict(pf=A["avail"]["pf_days"], f13=A["avail"]["f13_days"], tff=A["avail"]["cot_days"], leg=A["avail"]["cot_days"])[g["src"]]
    hz = A["avail"]["horizon"][f]
    for t in range(T):
        if x[t] is None or not px:
            continue
        if shutdown and shutdown(dates[t]):
            continue
        v, a0, a1 = px.fwd(_ord(dates[t]), lag, hz, unit)
        av[t], av_win[t] = v, (a0, a1) if v is not None else None
    return dict(dates=dates, pos=pos, x=x, r=r, av=av, av_win=av_win, lag=lag, horizon=hz)


def pairs(D, k):
    """(Δpos_t, r_{t+k}) 都有值的 t。"""
    T = len(D["dates"])
    return [t for t in range(T) if D["x"][t] is not None and 0 <= t + k < T and D["r"][t + k] is not None]


def pairs_av(D):
    return [t for t in range(len(D["dates"])) if D["x"][t] is not None and D["av"][t] is not None]


def perm_test(xs, ys, block, perms, seed, two_sided):
    """區塊重排：x 切成連續區塊、整塊打亂順序，y 不動。回傳 (實際相關, p, 重排相關串列)。"""
    zx, zy = _z(xs), _z(ys)
    if zx is None or zy is None:
        return None, None, []
    n = len(zx)
    obs = sum(map(operator.mul, zx, zy)) / n
    blocks = [zx[i:i + block] for i in range(0, n, block)]
    order = list(range(len(blocks)))
    rng = random.Random(seed)
    null = []
    for _ in range(perms):
        rng.shuffle(order)
        xp = list(itertools.chain.from_iterable(blocks[j] for j in order))
        null.append(sum(map(operator.mul, xp, zy)) / n)
    if two_sided:
        cnt = sum(1 for v in null if abs(v) >= abs(obs) - 1e-12)
    else:
        cnt = sum(1 for v in null if v >= obs - 1e-12)
    return obs, (1 + cnt) / (1 + perms), null


def ar1_fit(vals):
    """vals＝期序列（可有 None）。相鄰兩期都有值的配對、先去平均做最小平方。回傳 (平均, φ, 殘差標準差, 配對數)。"""
    v = [x for x in vals if x is not None]
    if len(v) < 5:
        return None
    m = sum(v) / len(v)
    pr = [(vals[t - 1] - m, vals[t] - m) for t in range(1, len(vals)) if vals[t] is not None and vals[t - 1] is not None]
    den = sum(a * a for a, _ in pr)
    if len(pr) < 4 or den == 0:
        return None
    phi = sum(a * b for a, b in pr) / den
    phi = max(-0.99, min(0.99, phi))
    sd = math.sqrt(sum((b - phi * a) ** 2 for a, b in pr) / len(pr))
    return m, phi, sd, len(pr)


def ar1_control(g, D, gap_ok, idx_sets, n, seed):
    """AR(1) 隨機序列取代部位序列，算三個統計量（H1 相關、H2 |相關|、H2_avail |相關|）。回傳 {stat: [值...]}、擬合參數。"""
    is13 = g["src"] == "f13"
    base = D["pos"]
    fit = ar1_fit(base)
    if not fit:
        return None, None
    m, phi, sd, npairs = fit
    rng = random.Random(seed)
    T = len(base)
    ys = {k: _z([y for _, y in idx_sets[k]]) if len(idx_sets[k]) >= 3 else None for k in idx_sets}
    out = {k: [] for k in idx_sets}
    s0 = sd / math.sqrt(1 - phi * phi)
    for _ in range(n):
        cur = m + rng.gauss(0.0, s0)
        sim = [cur]
        for _t in range(1, T):
            cur = m + phi * (cur - m) + rng.gauss(0.0, sd)
            sim.append(cur)
        sim = [None if base[t] is None else sim[t] for t in range(T)]
        if is13:
            xs = [None if v is None else g["orient"] * v for v in sim]
        else:
            xs = [None] * T
            for t in range(1, T):
                if gap_ok[t] and sim[t] is not None and sim[t - 1] is not None:
                    xs[t] = g["orient"] * (sim[t] - sim[t - 1])
        for k, pl in idx_sets.items():
            zy = ys[k]
            if zy is None:
                continue
            zx = _z([xs[t] for t, _ in pl])
            if zx is None:
                out[k].append(None)           # 保留第 j 條的位置（更動 1 要把各組的第 j 條放在一起數）
                continue
            c = sum(map(operator.mul, zx, zy)) / len(zx)
            out[k].append(c if k == "H1" else abs(c))
    return out, dict(mean=m, phi=phi, sd=sd, n_pairs=npairs)


def grade_cell(n, sig, pctl, p, min_n):
    if n < min_n:
        return "資料不足"
    if sig and pctl is not None and pctl >= 95:
        return "站得住"
    if p is not None and p <= 0.10:
        return "有一點跡象"
    return "看不出來"


def card_grade(grades, m):
    """卡片總等級（登記的規則）：最高等級；「有一點跡象」組數不超過 0.10 × m 時降為「看不出來」。"""
    if "站得住" in grades:
        return "站得住"
    n_hint = sum(1 for x in grades if x == "有一點跡象")
    if n_hint > 0.10 * m:
        return "有一點跡象"
    if all(x == "資料不足" for x in grades):
        return "資料不足"
    return "看不出來"


def card_grade_v2(grades, ps, null_p95):
    """更動 1 的卡片總等級：任一組站得住＝站得住；原始 p ≤ 0.10 的組數 > 隨機對照組數分布第 95 百分位＝有一點跡象；否則看不出來。"""
    if "站得住" in grades:
        return "站得住"
    if all(x == "資料不足" for x in grades):
        return "資料不足"
    n = sum(1 for p in ps if p is not None and p <= CARD_RULE_V2["q"])
    return "有一點跡象" if null_p95 is not None and n > null_p95 else "看不出來"


def _p_from_null(v, sorted_null, perms):
    """一個隨機序列的統計量 v，在某組自己的重排分布裡的 p（≥ 的次數，同 perm_test）。"""
    cnt = len(sorted_null) - bisect.bisect_left(sorted_null, v - 1e-12)
    return (1 + cnt) / (1 + perms)


def null_count_p95(draws):
    """draws＝每組一串（第 j 個元素＝第 j 條隨機序列的 p，None＝這條算不出來）。回傳 (第 95 百分位（最近名次法）, 分布 {組數: 條數})。"""
    draws = [d for d in draws if d]
    if not draws:
        return None, {}
    n = min(len(d) for d in draws)
    cnts = sorted(sum(1 for d in draws if d[j] is not None and d[j] <= CARD_RULE_V2["q"]) for j in range(n))
    if not cnts:
        return None, {}
    dist = {}
    for c in cnts:
        dist[c] = dist.get(c, 0) + 1
    return cnts[math.ceil(CARD_RULE_V2["pct"] / 100 * len(cnts)) - 1], {str(k): dist[k] for k in sorted(dist)}


def run_a(groups, data, perms=None, n_rand=None):
    """groups＝A_GROUPS 形狀；data＝{組別 id: group_data 結果}。回傳 cells 與彙總。"""
    perms = perms or A["perms"]
    n_rand = n_rand or A["random_control"]["n"]
    cells = []
    for g in groups:
        D = data.get(g["id"])
        f = g["freq"]
        c = dict(id=g["id"], name=g["name"], src=g["src"], freq=f, px=g["px"], unit=g["unit"], orient=g["orient"])
        if not D:
            c.update(missing=True)
            cells.append(c)
            continue
        T = len(D["dates"])
        gap_ok = [False] + [_ord(D["dates"][t]) - _ord(D["dates"][t - 1]) <= GAP_DAYS[f] for t in range(1, T)]
        L = A["lags"][f]
        ll = []
        for k in range(-L, L + 1):
            ts = pairs(D, k)
            cc = corr([D["x"][t] for t in ts], [D["r"][t + k] for t in ts]) if len(ts) >= 3 else None
            ll.append(dict(k=k, r=cc, n=len(ts)))
        sets = {"H1": [(t, D["r"][t - 1]) for t in pairs(D, -1)], "H2": [(t, D["r"][t + 1]) for t in pairs(D, 1)],
                "H2_avail": [(t, D["av"][t]) for t in pairs_av(D)]}
        rand, fit = ar1_control(g, D, gap_ok, sets, n_rand, _seed(A["random_control"]["seed"], g["id"], "ar1"))
        hyp = {}
        for h, pl in sets.items():
            xs, ys = [D["x"][t] for t, _ in pl], [y for _, y in pl]
            seed = _seed(A["seed"], g["id"], h)
            obs, p, null = perm_test(xs, ys, A["block"][f], perms, seed, two_sided=(h != "H1")) if len(pl) >= 3 else (None, None, [])
            stat = None if obs is None else (obs if h == "H1" else abs(obs))
            rraw = (rand or {}).get(h) or []
            rn = [v for v in rraw if v is not None]
            ts = [t for t, _ in pl]
            sn = sorted((v if h == "H1" else abs(v)) for v in null)
            c.setdefault("_rp", {})[h] = [None if v is None else _p_from_null(v, sn, perms) for v in rraw] if sn else []
            hyp[h] = dict(r=obs, p=p, n=len(pl), first=D["dates"][ts[0]] if ts else None, last=D["dates"][ts[-1]] if ts else None,
                          pct=pct_of(stat, rn), rand_n=len(rn), rand_p95=(sorted(rn)[int(0.95 * len(rn)) - 1] if len(rn) >= 20 else None),
                          perm_p95=(sorted(abs(v) if h != "H1" else v for v in null)[int(0.95 * len(null)) - 1] if null else None),
                          seed=seed, perms=perms, block=A["block"][f],
                          recon=dict(sha=hashlib.sha256(json.dumps([[D["dates"][t], x, y] for t, x, y in zip(ts, xs, ys)]).encode()).hexdigest()[:16]))
            if f != "w":                                    # 季、年的配對很短：整組附上，稽核可以直接重算
                hyp[h]["recon"]["pairs"] = [[D["dates"][t], x, y] for t, x, y in zip(ts, xs, ys)]
        c.update(T=T, first=D["dates"][0] if T else None, last=D["dates"][-1] if T else None, leadlag=ll, hyp=hyp, ar1=fit,
                 lag_days=D["lag"], horizon_days=D["horizon"], k0=next((v["r"] for v in ll if v["k"] == 0), None))
        cells.append(c)
    fam_main = [(c, h) for c in cells if c.get("hyp") for h in ("H1", "H2")]
    fam_av = [(c, "H2_avail") for c in cells if c.get("hyp")]
    for fam in (fam_main, fam_av):
        sig, qv = bh([c["hyp"][h]["p"] for c, h in fam], A["bh"]["q"])
        for (c, h), s_, q_ in zip(fam, sig, qv):
            H = c["hyp"][h]
            H.update(sig=bool(s_), q=q_)
            H["grade"] = grade_cell(H["n"], H["sig"], H["pct"], H["p"], A["min_n"])
    m_main = sum(1 for c, h in fam_main if c["hyp"][h]["p"] is not None)
    m_av = sum(1 for c, h in fam_av if c["hyp"][h]["p"] is not None)
    gr = {h: [c["hyp"][h]["grade"] for c in cells if c.get("hyp")] for h in ("H1", "H2", "H2_avail")}
    S = dict(m_main=m_main, m_avail=m_av, m_registered_main=2 * len(groups), m_registered_avail=len(groups),
             n_sig_main=sum(1 for c, h in fam_main if c["hyp"][h].get("sig")), n_sig_avail=sum(1 for c, h in fam_av if c["hyp"][h].get("sig")),
             n_raw10_main=sum(1 for c, h in fam_main if (c["hyp"][h]["p"] or 1) <= 0.10),
             n_raw10_avail=sum(1 for c, h in fam_av if (c["hyp"][h]["p"] or 1) <= 0.10),
             grade_lead=card_grade(gr["H2"], len(gr["H2"])), grade_chase=card_grade(gr["H1"], len(gr["H1"])),
             grade_avail=card_grade(gr["H2_avail"], len(gr["H2_avail"])),
             n_sig_chase=sum(1 for c in cells if c.get("hyp") and c["hyp"]["H1"].get("sig")))
    # 更動 1：原等級改名 *_v1 並列；新等級用隨機對照的組數門檻
    for key, h in (("lead", "H2"), ("chase", "H1"), ("avail", "H2_avail")):
        hc = [c for c in cells if c.get("hyp")]
        p95, dist = null_count_p95([c["_rp"].get(h) for c in hc])
        S[f"grade_{key}_v1"] = S[f"grade_{key}"]
        S[f"grade_{key}"] = card_grade_v2([c["hyp"][h]["grade"] for c in hc], [c["hyp"][h]["p"] for c in hc], p95)
        S[f"raw10_{key}"] = sum(1 for c in hc if (c["hyp"][h]["p"] or 1) <= 0.10)
        S[f"null_p95_{key}"] = p95
        S[f"null_dist_{key}"] = dist
    for c in cells:
        c.pop("_rp", None)
    return dict(cells=cells, summary=S)


# ───────────────────────── 檢定 B ─────────────────────────
def b_windows(px, t, required=None):
    """回傳 {窗口: (起日 ISO, 迄日 ISO, {代碼: 報酬 %})}，窗口沒走完或早於 XL 系列 ETF 上市的不給。
    required＝必須有報酬的代碼（None＝全部）；其他代碼（更動 2 的 XLV／XLC／XLRE）缺就照實缺。"""
    out = {}
    era = _ord("1998-12-22")
    specs = dict(m12=("start_mar", _ord(f"{t + 2}-03-01")), m3=("start_mar", _ord(f"{t + 1}-06-01")), pre12=("pre", None))
    for w, (kind, bound) in specs.items():
        rets, d0, d1 = {}, None, None
        for s, P in px.items():
            must = required is None or s in required
            if kind == "start_mar":
                i = P.ge(_ord(f"{t + 1}-03-01"))
                if i is None or P.ords[-1] < bound:
                    if must:
                        rets = None
                        break
                    continue
                j = P.lt(bound)
            else:
                i, j = P.le(_ord(f"{t - 1}-12-31")), P.le(_ord(f"{t}-12-31"))
            if i is None or j is None or j <= i or P.ords[i] < era:
                if must:
                    rets = None
                    break
                continue
            rets[s] = P.chg(i, j, "%")
            if must:
                d0, d1 = P.dates[i], P.dates[j]
        if rets:
            out[w] = (d0, d1, rets)
    return out


def b_agg(fy, keys, t, mode, secs=None):
    """t 年的產業主動變化合計（secs 的順序；預設 8 個對得到的產業）；不到 min_inst 家 → None。"""
    have = [k for k in keys if t in fy.get(k, {})]
    if len(have) < (B["min_inst"] if len(keys) > 1 else 1):
        return None, have
    secs = list(SECTOR_PX) if secs is None else secs
    if mode == "vw":
        ws = [max(0.0, fy[k][t].get("v0") or 0.0) for k in have]
        tot = sum(ws)
        if tot <= 0:
            return None, have
        return [sum(w * (fy[k][t]["sectors"].get(s) or {}).get("active", 0.0) for w, k in zip(ws, have)) / tot for s in secs], have
    return [sum((fy[k][t]["sectors"].get(s) or {}).get("active", 0.0) for k in have) / len(have) for s in secs], have


def ic_test(rows, perms, seed, two_sided=False):
    """rows＝[(年, 主動變化, 相對報酬)]（同一年兩串等長）。回傳平均 IC、t、p、百分位與每年 IC；_null＝打亂分布（只在記憶體，輸出前拿掉）。"""
    years, za, zr = [], [], []
    for t, a, rr in rows:
        ra, rb = _z(ranks(a)), _z(ranks(rr))
        if ra is None or rb is None:
            continue
        years.append(t)
        za.append(ra)
        zr.append(rb)
    n = len(years)
    if n < 2:
        return dict(n=n, years=years, ic=[], mean=None, t=None, p=None, pct=None, _null=[])
    ic = [sum(map(operator.mul, a, b)) / len(a) for a, b in zip(za, zr)]
    mean = sum(ic) / n
    sd = statistics.stdev(ic) if n > 1 else 0.0
    tv = mean / (sd / math.sqrt(n)) if sd > 0 else None
    rng = random.Random(seed)
    null = []
    for _ in range(perms):
        tot = 0.0
        for a, b in zip(za, zr):
            bb = b[:]
            rng.shuffle(bb)
            tot += sum(map(operator.mul, a, bb)) / len(a)
        null.append(tot / n)
    if two_sided:
        cnt = sum(1 for v in null if abs(v) >= abs(mean) - 1e-12)
        pc = pct_of(abs(mean), [abs(v) for v in null])
    else:
        cnt = sum(1 for v in null if v >= mean - 1e-12)
        pc = pct_of(mean, null)
    sn = sorted(null)
    return dict(n=n, years=years, ic=ic, mean=mean, t=tv, p=(1 + cnt) / (1 + perms), pct=pc,
                null_lo=sn[int(0.05 * perms)], null_med=sn[perms // 2], null_hi=sn[int(0.95 * perms) - 1], perms=perms, seed=seed, _null=null)


def b_rows(fy, keys, px, mode, window, smap=None, required=None):
    smap = SECTOR_PX if smap is None else smap
    secs = list(smap)
    rows, detail = [], []
    yrs = sorted({t for k in keys for t in fy.get(k, {})})
    for t in yrs:
        agg, have = b_agg(fy, keys, t, mode, secs)
        if agg is None:
            continue
        W = b_windows(px, t, required).get(window)
        if not W:
            continue
        d0, d1, rets = W
        use = [i for i, s in enumerate(secs) if smap[s] in rets]
        a = [agg[i] for i in use]
        rel = [rets[smap[secs[i]]] - rets["^GSPC"] for i in use]
        rows.append((t, a, rel))
        detail.append(dict(year=t, n_inst=len(have), inst=have, win=[d0, d1], sectors=[secs[i] for i in use], active=a, rel=rel, spx=rets["^GSPC"]))
    return rows, detail


def run_b(fy, px, labels, focus, perms=None, smap=None, required=None, seed_tag=None):
    """seed_tag＝None：原本 8 個產業（種子同登記）；"ext11"：更動 2 的 11 個產業版（種子＝sha256(f"{seed}|ext11|{檢定 id}")）。"""
    perms = perms or B["null"]["perms"]
    smap = SECTOR_PX if smap is None else smap
    sd = (lambda tid: _seed(B["null"]["seed"], tid)) if seed_tag is None else (lambda tid: _seed(B["null"]["seed"], seed_tag, tid))
    allk = sorted(fy)
    specs = [("main", "等權 12 個月（主要）", allk, "ew", "m12"), ("m3", "等權 3 個月", allk, "ew", "m3"),
             ("vw", "市值加權 12 個月", allk, "vw", "m12")]
    specs += [(f"inst_{k}", f"{labels.get(k, k)} 12 個月", [k], "ew", "m12") for k in allk]
    specs.append(("focus", "focus 五家等權 12 個月", [k for k in focus if k in fy], "ew", "m12"))
    tests = []
    for tid, label, keys, mode, win in specs:
        rows, detail = b_rows(fy, keys, px, mode, win, smap, required)
        T = ic_test(rows, perms, sd(tid))
        for d, icv in zip([d for d in detail if d["year"] in T["years"]], T["ic"]):
            d["ic"] = icv
        tests.append(dict(id=tid, label=label, keys=keys, mode=mode, window=win, primary=(tid == "main"), detail=detail, **T))
    sig, qv = bh([x["p"] for x in tests], 0.10)
    for x, s_, q_ in zip(tests, sig, qv):
        x.update(sig=bool(s_), q=q_, grade=grade_cell(x["n"], s_, x["pct"], x["p"], B["min_years"]))
    rows, detail = b_rows(fy, allk, px, "ew", "pre12", smap, required)
    R = ic_test(rows, perms, sd("reverse"), two_sided=True)
    for d, icv in zip([d for d in detail if d["year"] in R["years"]], R["ic"]):
        d["ic"] = icv
    rev = dict(id="reverse", label="反向檢查：之前 12 個月（追價）", window="pre12", detail=detail, **R)
    rev.update(sig=bool(R["p"] is not None and R["p"] <= 0.10), q=R["p"])
    rev["grade"] = grade_cell(rev["n"], rev["sig"], rev["pct"], rev["p"], B["min_years"])
    main = tests[0]
    # 更動 1：15 個檢定「原始 p ≤ 0.10 的個數」的隨機對照分布（第 j 次打亂的平均 IC 用各自的打亂分布換算 p）
    draws = []
    for x in tests:
        sn = sorted(x["_null"])
        draws.append([_p_from_null(v, sn, perms) for v in x["_null"]] if sn else [])
    p95, dist = null_count_p95(draws)
    n10 = sum(1 for x in tests if (x["p"] or 1) <= 0.10)
    g1 = main["grade"]
    if g1 in ("站得住", "資料不足"):
        g2 = g1
    else:
        g2 = "有一點跡象" if (main["p"] is not None and main["p"] <= 0.10 and p95 is not None and n10 > p95) else "看不出來"
    for x in tests + [rev]:
        x.pop("_null", None)
    return dict(tests=tests, reverse=rev, m=sum(1 for x in tests if x["p"] is not None), m_registered=B["m"],
                n_sig=sum(1 for x in tests if x["sig"]), n_raw10=n10, grade=g2, grade_v1=g1, null_p95=p95, null_dist=dist,
                card_rule_b="更動 1 套到檢定 B：主要檢定站得住／資料不足照舊；要「有一點跡象」，主要檢定原始 p ≤ 0.10，而且 15 個檢定裡原始 p ≤ 0.10 的個數要超過隨機對照個數分布的第 95 百分位；否則看不出來",
                sectors=list(smap))


# ───────────────────────── 會議案例 ─────────────────────────
def cases(prof, fy, px, labels):
    out = []
    W = {}

    smap = dict(SECTOR_PX, **{k: v for k, v in SECTOR_PX_EXTRA.items() if v in px})      # 更動 2：醫療等三類有快取就用
    req = set(SECTOR_PX.values()) | {"^GSPC"}

    def win(t, sector):
        s = smap.get(sector)
        if t not in W:
            W[t] = b_windows(px, t, req).get("m12")
        if not s:
            return dict(rel=None, why=SECTOR_UNMATCHED.get(sector, "這一類沒有價格序列"))
        if not W[t]:
            return dict(rel=None, why="之後 12 個月的窗口還沒走完或沒有價格")
        d0, d1, rets = W[t]
        if s not in rets:
            return dict(rel=None, why=f"{s} 在這個窗口還沒有日線")
        return dict(rel=rets[s] - rets["^GSPC"], sec_ret=rets[s], spx=rets["^GSPC"], win=[d0, d1], px=s,
                    post_reg=(s in SECTOR_PX_EXTRA.values()))

    def top_add(t, sector):
        best = None
        for k in sorted(fy):
            d = fy[k].get(t)
            if not d:
                continue
            v = (d["sectors"].get(sector) or {})
            a = v.get("active")
            if a is None:
                continue
            if best is None or a > best[1]:
                best = (k, a, v.get("w0"), v.get("w1"))
        return best

    for cid, title, t, secs in (("c2020", "2020 年疫情：消費與醫療", 2020, ["非必需消費", "必需消費", "醫療"]),
                                ("c2023", "2023 年轉進科技", 2023, ["科技"])):
        items = []
        for s in secs:
            b = top_add(t, s)
            if not b:
                items.append(dict(sector=s, found=False, text=f"{t} 年沒有任何一家有{s}的拆解。"))
                continue
            k, a, w0, w1 = b
            R = win(t, s)
            txt = (f"{t} 年{s}主動加碼最多的是 {labels.get(k, k)}：比重 {rnd(100 * w0, 1)}% → {rnd(100 * w1, 1)}%，其中主動 {sgn(100 * a, 1)} 個百分點；"
                   + (f"之後 12 個月（{R['win'][0]}～{R['win'][1]}）{R['px']} 相對 S&P 500 {sgn(R['rel'], 1)} 個百分點。" if R.get("rel") is not None
                      else f"之後 12 個月的相對報酬：{R['why']}。"))
            if a <= 0:
                txt = f"{t} 年 11 家都沒有主動加碼{s}（主動變化最大的 {labels.get(k, k)} 也是 {sgn(100 * a, 1)} 個百分點）。"
            items.append(dict(sector=s, found=a > 0, inst=k, active=a, w0=w0, w1=w1, year=t, **R, text=txt))
        out.append(dict(id=cid, title=title, items=items))
    items = []
    for a_pct, b_pct in ((23, 7), (27, 7), (17, 35)):
        hits = []
        for ins in prof.get("institutions", []):
            q4 = {y["year"]: y for y in ins.get("years", []) if not y.get("not_q4")}
            secs = sorted({s for y in q4.values() for s in (y.get("sectors") or {}) if s != "未分類"})
            for s in secs:
                for ya in sorted(q4):
                    wa = (q4[ya].get("sectors") or {}).get(s)
                    if wa is None or rnd(100 * wa, 0) != str(a_pct):
                        continue
                    for yb in sorted(q4):
                        if yb <= ya:
                            continue
                        wb = (q4[yb].get("sectors") or {}).get(s)
                        if wb is None or rnd(100 * wb, 0) != str(b_pct):
                            continue
                        hits.append((yb - ya, -abs(wb - wa), ya, ins["key"], s, yb, wa, wb))
        if not hits:
            items.append(dict(pattern=f"{a_pct}% → {b_pct}%", found=False, text=f"「{a_pct}% → {b_pct}%」：11 家的年底產業比重裡找不到。"))
            continue
        hits.sort(key=lambda h: (h[0], h[1], h[2], h[3], h[4]))
        span, _, ya, k, s, yb, wa, wb = hits[0]
        R = win(yb, s)
        txt = (f"「{a_pct}% → {b_pct}%」：{labels.get(k, k)} 的{s}比重 {ya} 年底 {rnd(100 * wa, 1)}% → {yb} 年底 {rnd(100 * wb, 1)}%（相隔 {span} 年；符合的共 {len(hits)} 組，取相隔最短的）；"
               + (f"之後 12 個月（{R['win'][0]}～{R['win'][1]}）{R['px']} 相對 S&P 500 {sgn(R['rel'], 1)} 個百分點。" if R.get("rel") is not None
                  else f"之後 12 個月的相對報酬：{R['why']}。"))
        items.append(dict(pattern=f"{a_pct}% → {b_pct}%", found=True, inst=k, sector=s, y0=ya, y1=yb, w0=wa, w1=wb, n_hits=len(hits), **R, text=txt))
    out.append(dict(id="c_weight", title="「某類別 23% → 7%」（另查 27% → 7%、17% → 35%）", items=items))
    return out


# ───────────────────────── 文字（規則產生） ─────────────────────────
def a_texts(RA):
    S, cells = RA["summary"], [c for c in RA["cells"] if c.get("hyp")]
    nm = {c["id"]: c["name"] for c in cells}

    def names(h, grade):
        return [nm[c["id"]] for c in cells if c["hyp"][h]["grade"] == grade]

    T = []
    T.append(f"一共比了 {S['m_main']} 個主要檢定（{len(cells)} 組 × 追價、領先），BH 校正（q = 0.10）後成立 {S['n_sig_main']} 個；"
             f"原始 p ≤ 0.10 的有 {S['n_raw10_main']} 個，純運氣預期約 {rnd(0.10 * S['m_main'], 1)} 個。")
    for h, word in (("H1", "追價（部位跟在上一期價格後面）"), ("H2", "領先（部位走在下一期價格前面）")):
        ok = names(h, "站得住")
        hint = names(h, "有一點跡象")
        T.append(f"{word}：站得住 {len(ok)} 組" + (f"（{'、'.join(ok)}）" if ok else "") + f"；有一點跡象 {len(hint)} 組" + (f"（{'、'.join(hint)}）" if hint else "") + "。")
    ok = names("H2_avail", "站得住")
    hint = names("H2_avail", "有一點跡象")
    T.append(f"外人能用的版本（公布後才進場，另一族 {S['m_avail']} 個檢定）：BH 後成立 {S['n_sig_avail']} 個" + (f"（{'、'.join(ok)}）" if ok else "")
             + f"；原始 p ≤ 0.10 的 {S['n_raw10_avail']} 個" + (f"（{'、'.join(hint)}）" if hint else "") + "。")
    big = max(cells, key=lambda c: abs(c["k0"] or 0))
    if big.get("k0") is not None:
        T.append(f"同一期（k = 0，沒有檢定，只是描述）相關最大的是{big['name']}：{sgn(big['k0'], 2)}——部位和價格同時動，分不出誰先。")
    return T


def a_answer(S, RA=None):
    """總表那一列：一句三段（追價／領先／公布後外人能不能用），等級是更動 1 之後的卡片層級。全部由規則產生。"""
    W = {"站得住": "站得住", "有一點跡象": "有一點跡象（還不能下結論）", "看不出來": "看不出來", "資料不足": "資料不足"}
    r2 = None
    if RA:
        rs = [c["hyp"]["H1"]["r"] for c in RA["cells"] if c.get("hyp") and c["hyp"]["H1"]["grade"] == "站得住"]
        r2 = max(r * r for r in rs) if rs else None
    chase = f"追價：{W[S['grade_chase']]}" + (f"（{S['n_sig_chase']} 組過校正，但上一期價格最多只解釋部位變化的約 {rnd(100 * r2, 1)}%）" if r2 is not None else "")
    lead = f"領先：{W[S['grade_lead']]}（原始 p ≤ 0.10 的 {S['raw10_lead']} 組，隨機對照第 95 百分位是 {S['null_p95_lead']} 組）"
    avail = f"公布後外人能不能用：{W[S['grade_avail']]}（BH 後成立 {S['n_sig_avail']}／{S['m_avail']}）"
    return f"{chase}；{lead}；{avail}。"


def a_grade_str(S):
    return f"追價：{S['grade_chase']}｜領先：{S['grade_lead']}｜公布後可用：{S['grade_avail']}"


def effect_text(RA):
    """常駐的效果大小（更動 3）：站得住的組，相關與 r²（上一期報酬能解釋的部位變化比例）。"""
    rs = [(c["hyp"]["H1"]["r"], c) for c in RA["cells"] if c.get("hyp") and c["hyp"]["H1"]["grade"] == "站得住"]
    if not rs:
        return "沒有任何一組站得住，所以沒有效果大小可說。"
    lo, hi = min(r for r, _ in rs), max(r for r, _ in rs)
    fr = {c["freq"] for _, c in rs}
    unit = "週" if fr == {"w"} else "期"
    return (f"效果大小：追價站得住的 {len(rs)} 組，相關 {rnd(lo, 2)}～{rnd(hi, 2)}；相關 {rnd(lo, 2)}＝上一{unit}的報酬只能解釋這一{unit}部位變化的約 {rnd(100 * lo * lo, 1)}%，"
            f"相關 {rnd(hi, 2)} 也只有約 {rnd(100 * hi * hi, 1)}%（r²）。「站得住」是說不是運氣，不是說很強；其餘 {rnd(100 - 100 * hi * hi, 0)}% 以上的部位變化和上一{unit}價格無關。")


def b_texts(RB):
    M, R = RB["tests"][0], RB["reverse"]
    T = []
    if M["mean"] is not None:
        T.append(f"主要檢定（等權、12 個月）：{M['n']} 年（{M['years'][0]}～{M['years'][-1]} 的 13F），歷年 rank IC 平均 {sgn(M['mean'], 3)}（t 值 {rnd(M['t'], 2)}），"
                 f"在隨機打亂的第 {rnd(M['pct'], 0)} 百分位，單尾 p = {rnd(M['p'], 3)}；IC > 0 的年數 {sum(1 for v in M['ic'] if v > 0)}／{M['n']}。")
    T.append(f"一共 {RB['m']} 個檢定（主要 1 ＋ 次要 {RB['m'] - 1}）一起做 BH 校正（q = 0.10），成立 {RB['n_sig']} 個；原始 p ≤ 0.10 的 {RB['n_raw10']} 個，純運氣預期約 {rnd(0.10 * RB['m'], 1)} 個。")
    sec = [x for x in RB["tests"][1:] if x["mean"] is not None and x["n"] >= B["min_years"]]
    if sec:
        lo, hi = min(sec, key=lambda x: (x["mean"], x["id"])), max(sec, key=lambda x: (x["mean"], x["id"]))
        T.append(f"次要檢定（年數 ≥ {B['min_years']} 的）裡平均 IC 最高的是{hi['label']}（{sgn(hi['mean'], 3)}，{hi['n']} 年）、最低的是{lo['label']}（{sgn(lo['mean'], 3)}，t 值 {rnd(lo['t'], 2)}）；"
                 "登記的是單尾（IC > 0），反方向不檢定，只是描述。")
    if R["mean"] is not None:
        T.append(f"反向檢查（主動變化 vs 之前 12 個月相對報酬，追價）：平均 IC {sgn(R['mean'], 3)}，雙尾 p = {rnd(R['p'], 3)}，{R['n']} 年。")
    return T


def b_answer(RB, RX=None):
    M = RB["tests"][0]
    g = RB["grade"]
    head = {"站得住": "主動加碼的產業之後一年比較好，過了校正與隨機對照",
            "有一點跡象": "方向偏正但還不能下結論",
            "資料不足": "資料不足，判斷不了"}.get(g, "看不出主動加碼的產業之後一年比較好")
    s = f"{head}（平均 IC {sgn(M['mean'], 3)}，p = {rnd(M['p'], 3)}，{M['n']} 年，8 個產業）"
    if RX:
        X = RX["tests"][0]
        s += f"；加進醫療、通訊、房地產（登記後的更動）：平均 IC {sgn(X['mean'], 3)}，p = {rnd(X['p'], 3)}，{RX['grade']}"
    return s + "。"


A_LIMITS = [
    "相關不是因果：部位和價格常在同一期一起動（k = 0 沒有檢定，只畫圖）；領先落後只看前後一期。",
    "Form PF 只有 54 季（2013Q1～2026Q2），而且用的是 OFR 現在的版本（舊數字會因更正申報而改），不是當時公布的版本；可得性版本只改了起算日，沒有處理改版。",
    "CFTC 兩個口徑（對沖基金 2006 起、大型投機客 1995 起）是不同的人，分開檢定、不接起來；期貨部位常是避險或基差交易的另一腳，不一定是看多看空。",
    "13F 只有美股多頭；淨買進包含客戶申購贖回，不全是「看好」；每年納入的機構不同（2000 年代初只有幾家）。11 家是今天還在的知名機構（選樣偏誤）。",
    "價格是價格指數（不含息）；黃金 2000-08 以前接倫敦定盤價、原油 2000-08 以前接 EIA 現貨。",
    "Form PF 匯市的正負號 OFR 沒有寫明是否等於做多外幣，這組的「追價」方向不確定（領先是雙尾，不受影響）。",
]
B_LIMITS = [
    "主要結果只用登記時對得到價格的 8 個產業（科技 XLK、非必需消費 XLY、必需消費 XLP、金融 XLF、工業 XLI、能源 XLE、原物料 XLB、公用事業 XLU）；醫療 XLV、通訊 XLC、房地產 XLRE 是登記後補抓的，另外並列（XLC 2018-06、XLRE 2015-10 以前缺）。",
    "產業 ETF 與 S&P 500 都是價格（不含息）：高股息產業（公用事業、能源、必需消費）的相對報酬每年大約少算股息差（約 1～2 個百分點）。",
    "13F 是年底對年底：一年內買了又賣看不到；年底持股要到隔年 2 月中才公布，所以報酬從 3 月起算。",
    "每年只有 8 個產業排名，一年的 IC 雜訊很大；年數約 20 多年。",
    "11 家是今天還在的知名機構（選樣偏誤）；每年納入的家數不同，早年只有幾家。",
]


# ───────────────────────── 組裝 ─────────────────────────
def fingerprint(raw, root, src_text, extra=None):
    """輸入指紋（不讀大檔內容以外的東西；沒變就沿用）。"""
    from . import cot as C, cot_long as CL
    h = hashlib.sha256()
    _rows, files_t = C.extract(cache=pathlib.Path(raw) / "cot")
    _rows2, files_l = CL.extract_legacy(cache=pathlib.Path(raw) / "cot")
    h.update(json.dumps([files_t, files_l]).encode())
    h.update(hashlib.sha256((pathlib.Path(raw) / "daily_cascade.json").read_bytes()).digest())
    h.update(json.dumps(_sectors_cache(raw).get("series") or {}, sort_keys=True).encode())     # 只看序列，不看抓取時間
    hf = json.loads((pathlib.Path(root) / "data" / "hfagg" / "site.json").read_text(encoding="utf-8"))
    used = dict(dates=hf.get("dates"), ok=hf.get("ok"), **({g["id"]: pf_series(hf, g["pos"]) for g in A_GROUPS if g["src"] == "pf"} if hf.get("ok") else {}))
    h.update(json.dumps(used, sort_keys=True).encode())
    prof = json.loads((pathlib.Path(root) / "data" / "inst13f" / "profiles.json").read_text(encoding="utf-8"))
    pu = [[ins["key"], ins.get("label"), [[y["year"], y.get("report"), y.get("not_q4"), y.get("vs"), y.get("sectors"), y.get("decomp")] for y in ins.get("years", [])]]
          for ins in prof.get("institutions", [])]
    h.update(json.dumps([pu, prof.get("focus")], sort_keys=True, ensure_ascii=False).encode())
    h.update(src_text.encode())
    if extra:
        h.update(json.dumps(extra, sort_keys=True).encode())
    return h.hexdigest()[:20], (hf, prof)


def compute(raw=None, root=None, log=print):
    raw = pathlib.Path(raw or ROOT / "data" / "raw")
    root = pathlib.Path(root or ROOT)
    from . import cot as C, cot_long as CL
    src_text = pathlib.Path(__file__).read_text(encoding="utf-8")
    fp, (hf, prof) = fingerprint(raw, root, src_text)
    syms = sorted({g["px"] for g in A_GROUPS} | set(SECTOR_PX.values()) | set(SECTOR_PX_EXTRA.values()) | {"^GSPC"})
    px, fixes = load_px(raw, syms)
    rows_t, _ = C.extract(cache=raw / "cot")
    rows_l, _ = CL.extract_legacy(cache=raw / "cot")
    fy = f13_years(prof)
    flow = f13_flow_series(fy, B["min_inst"])
    data, srcinfo = {}, {}
    for g in A_GROUPS:
        if g["src"] == "pf":
            if not hf.get("ok"):
                continue
            obs = list(zip(hf["dates"], pf_series(hf, g["pos"])))
            sd = None
        elif g["src"] in ("tff", "leg"):
            obs = cot_series(g["src"], g["pos"], rows_t if g["src"] == "tff" else rows_l)
            sd = C.in_shutdown
        else:
            obs = [(d, v) for d, v, _n in flow]
            sd = None
        data[g["id"]] = group_data(g, obs, px.get(g["px"]), shutdown=sd)
        srcinfo[g["id"]] = dict(src=SRC_NAME[g["src"]], pos=g["pos"], px=PX_NAME.get(g["px"], g["px"]), n_obs=len(obs),
                                first=obs[0][0] if obs else None, last=obs[-1][0] if obs else None)
    RA = run_a(A_GROUPS, data)
    for c in RA["cells"]:
        c["prov"] = srcinfo.get(c["id"])
        if c["src"] == "f13":
            c["prov"]["n_inst"] = [[d, n] for d, _v, n in flow]
    labels = {ins["key"]: ins.get("label", ins["key"]) for ins in prof.get("institutions", [])}
    bpx = {s: px[s] for s in list(SECTOR_PX.values()) + ["^GSPC"] if s in px}
    RB = run_b(fy, bpx, labels, prof.get("focus") or [])
    # 更動 2：11 個產業版（並列；原本 8 個產業的 RB 仍是主要結果）
    xmap = dict(SECTOR_PX, **{k: v for k, v in SECTOR_PX_EXTRA.items() if v in px})
    xpx = dict(bpx, **{v: px[v] for v in SECTOR_PX_EXTRA.values() if v in px})
    RX = None
    if len(xmap) > len(SECTOR_PX):
        RX = run_b(fy, xpx, labels, prof.get("focus") or [], smap=xmap, required=set(SECTOR_PX.values()) | {"^GSPC"}, seed_tag="ext11")
        RX.update(seen=b_texts(RX), label=f"加進{'、'.join(k for k in SECTOR_PX_EXTRA if k in xmap)}之後（{len(xmap)} 個產業；登記後的更動 2）",
                  sector_px={s: dict(px=xmap[s], first=xpx[xmap[s]].dates[0]) for s in xmap})
    missing_x = {k: v for k, v in SECTOR_PX_EXTRA.items() if v not in px}
    CS = cases(prof, fy, xpx, labels)
    # 稽核用：tff/leg 的最新一週淨部位應等於 data/cot/site.json 的 now（同公式）
    recon = []
    try:
        cs = json.loads((root / "data" / "cot" / "site.json").read_text(encoding="utf-8"))
        now = {x["id"]: x for x in cs.get("now", [])}
        for g in A_GROUPS:
            if g["src"] == "tff" and g["pos"] in now:
                D = data[g["id"]]
                v = D["pos"][-1]
                recon.append(dict(check=f"{g['id']} 最新一週淨部位 vs data/cot/site.json now", date=D["dates"][-1], ours=v,
                                  site=now[g["pos"]]["npct"], ok=now[g["pos"]]["date"] == D["dates"][-1] and abs(v - now[g["pos"]]["npct"]) <= 0.051))
    except (OSError, ValueError, KeyError):
        recon.append(dict(check="data/cot/site.json 讀不到，沒有對帳", ok=None))
    SA = RA["summary"]
    site = dict(
        version=VERSION, prereg_version=PREREG_VERSION, registered=REGISTERED, fingerprint=fp,
        prereg=dict(A_groups=A_GROUPS, A=A, B=B, sector_px=SECTOR_PX, sector_unmatched=SECTOR_UNMATCHED, rounding=ROUNDING),
        post_reg=POST_REG_CHANGES,
        data_until=dict(cot=max((data[g["id"]]["dates"][-1] for g in A_GROUPS if g["src"] == "tff" and data.get(g["id"], {}).get("dates")), default=None),
                        pf=hf.get("latest"), px={s: px[s].dates[-1] for s in sorted(px)}, f13=flow[-1][0] if flow else None),
        px_fixes=fixes,
        A=dict(order=20, question="熱錢部位的變化是走在價格前面（領先），還是跟在價格後面（追價）？外人等資料公布後再用，還剩多少資訊？",
               method="每一組把部位的變化和前一期、下一期的價格報酬算相關；用區塊重排（保留自相關）算 p 值、全部一起做多重比較校正，再和 500 條同樣自相關的隨機部位序列比。",
               cells=RA["cells"], summary=SA, seen=a_texts(RA), answer=a_answer(SA, RA), grade_str=a_grade_str(SA), effect=effect_text(RA), limits=A_LIMITS,
               n_groups=len(A_GROUPS), n_tests=SA["m_main"] + SA["m_avail"]),
        B=dict(order=50, question="機構在 13F 上主動加碼的產業，之後一年相對 S&P 500 有沒有比較好？",
               method="每年把 8 個產業依 11 家的主動變化排名，和 13F 公布後（隔年 3 月起）12 個月的「產業 − S&P 500」報酬排名算等級相關（rank IC）；隨機對照是每年把產業標籤打亂 2000 次。",
               **RB, seen=b_texts(RB), answer=b_answer(RB, RX), limits=B_LIMITS, cases=CS, ext=RX,
               n_tests_all=RB["m"] + 1 + ((RX["m"] + 1) if RX else 0),
               sector_px={s: dict(px=p, first=px[p].dates[0] if p in px else None) for s, p in SECTOR_PX.items()},
               sector_unmatched={k: v for k, v in SECTOR_UNMATCHED.items() if k in missing_x},
               sector_unmatched_prereg=SECTOR_UNMATCHED),
        recon=recon,
    )
    site["sections"] = make_sections(site["A"], site["B"])
    return site


def make_sections(SA_, SB_):
    """tests.json 的 sections（推論分頁總表與 gfd/infer.py --md 讀這份；JS 的 summary() 直接回傳同一份，不另外組字串）。"""
    out = []
    if SA_:
        ns = [c["hyp"]["H2"]["n"] for c in SA_["cells"] if c.get("hyp")]
        out.append(dict(id="leadlag", order=20, summary=dict(question=SA_["question"], answer=SA_["answer"], grade=SA_["grade_str"],
                                                               n=f"{SA_['n_groups']} 組；每組 {min(ns)}～{max(ns)} 期；{SA_['n_tests']} 個檢定" if ns else "—")))
    if SB_:
        out.append(dict(id="rotation", order=50, summary=dict(question=SB_["question"], answer=SB_["answer"], grade=SB_["grade"],
                                                                n=f"{SB_['tests'][0]['n']} 年 × 8 個產業；{SB_['n_tests_all']} 個檢定")))
    return out


def _dump(site):
    return json.dumps(site, ensure_ascii=False, separators=(",", ":"), sort_keys=False, allow_nan=False)


def build(log=print, raw=None, root=None, out=None, force=False):
    """analysis.run 呼叫：輸入指紋沒變就沿用 data/infer/tests.json（重排很慢，不每天重算）。"""
    import time
    t0 = time.monotonic()
    raw = pathlib.Path(raw or ROOT / "data" / "raw")
    root = pathlib.Path(root or ROOT)
    out = pathlib.Path(out or root / "data" / "infer" / "tests.json")
    refresh_sectors(raw, log=log)                  # 更動 2 的快取：超過 7 天且不是離線模式才抓；失敗記在 LAST_FETCH_ERROR
    src_text = pathlib.Path(__file__).read_text(encoding="utf-8")
    fp, _ = fingerprint(raw, root, src_text)
    if not force and out.exists():
        try:
            old = json.loads(out.read_text(encoding="utf-8"))
            if old.get("fingerprint") == fp and old.get("version") == VERSION:
                log(f"[infer_tests] 輸入沒變（指紋 {fp}），沿用 {out}（{time.monotonic() - t0:.1f} 秒）")
                return out
        except (OSError, ValueError):
            pass
    site = compute(raw=raw, root=root, log=log)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(_dump(site), encoding="utf-8")
    tmp.replace(out)
    S = site["A"]["summary"]
    log(f"[infer_tests] 檢定 A：{S['m_main']}＋{S['m_avail']} 個檢定（BH 後成立 {S['n_sig_main']}＋{S['n_sig_avail']}）；"
        f"檢定 B：{site['B']['m']} 個（成立 {site['B']['n_sig']}）→ {out}（{out.stat().st_size / 1024:.0f} KB，{time.monotonic() - t0:.1f} 秒）")
    return out


# ───────────────────────── 會議用摘要 ─────────────────────────
def markdown(site):
    A_, B_ = site["A"], site["B"]
    L = [f"# 推論：兩個事前登記檢定（判準 {site['registered']} 先 commit 再跑；輸入指紋 {site['fingerprint']}）", "",
         "登記後的更動：" + ("" if site["post_reg"] else "無"), *[f"- {x}" for x in site["post_reg"]], "",
         "總表：", *[f"- {s['summary']['question']}｜{s['summary']['grade']}｜{s['summary']['n']}｜{s['summary']['answer']}" for s in site.get("sections", [])], "",
         f"## 檢定 A：{A_['question']}", "", f"做法：{A_['method']}", "", f"**答案（{A_['grade_str']}）**：{A_['answer']}", "",
         f"卡片層級（更動 1 之後）：{A_['grade_str']}；原規則（登記時）：追價 {A_['summary']['grade_chase_v1']}｜領先 {A_['summary']['grade_lead_v1']}｜公布後可用 {A_['summary']['grade_avail_v1']}。"
         f"原始 p ≤ 0.10 的組數 vs 隨機對照第 95 百分位：追價 {A_['summary']['raw10_chase']} vs {A_['summary']['null_p95_chase']}、領先 {A_['summary']['raw10_lead']} vs {A_['summary']['null_p95_lead']}、"
         f"公布後 {A_['summary']['raw10_avail']} vs {A_['summary']['null_p95_avail']}。", "", A_["effect"], ""]
    L += [f"- {t}" for t in A_["seen"]] + [""]
    L += ["| 組別 | 頻率 | 假說 | 期間 | n | 相關 | 原始 p | BH q | 校正後成立 | 隨機對照百分位 | 等級 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in A_["cells"]:
        if not c.get("hyp"):
            L.append(f"| {c['name']} | — | — | — | 0 | — | — | — | — | — | 資料不足（沒有資料） |")
            continue
        for h, hn in (("H1", "追價 k=−1"), ("H2", "領先 k=+1"), ("H2_avail", "公布後")):
            H = c["hyp"][h]
            L.append(f"| {c['name']} | {FREQ_NAME[c['freq']]} | {hn} | {H['first']}～{H['last']} | {H['n']} | {sgn(H['r'], 3)} | {rnd(H['p'], 3)} | {rnd(H.get('q'), 3)} | "
                     f"{'是' if H.get('sig') else '否'} | {rnd(H['pct'], 0)} | {H['grade']} |")
    L += ["", "限制（常駐）："] + [f"- {t}" for t in A_["limits"]] + [""]
    L += [f"## 檢定 B：{B_['question']}", "", f"做法：{B_['method']}", "", f"**答案（等級 {B_['grade']}；原規則 {B_['grade_v1']}）**：{B_['answer']}", "",
         f"原始 p ≤ 0.10 的檢定數 {B_['n_raw10']}，隨機對照第 95 百分位 {B_['null_p95']}。{B_['card_rule_b']}。", ""]
    L += [f"- {t}" for t in B_["seen"]] + [""]
    L += ["| 檢定 | 年數 | 平均 IC | t 值 | 原始 p | BH q | 校正後成立 | 隨機對照百分位 | 等級 |", "|---|---|---|---|---|---|---|---|---|"]
    for x in B_["tests"] + [B_["reverse"]]:
        L.append(f"| {x['label']} | {x['n']} | {sgn(x['mean'], 3)} | {rnd(x['t'], 2)} | {rnd(x['p'], 3)} | {rnd(x.get('q'), 3)} | {'是' if x.get('sig') else '否'} | {rnd(x['pct'], 0)} | {x['grade']} |")
    X_ = B_.get("ext")
    if X_:
        L += ["", f"### {X_['label']}", "", *[f"- {t}" for t in X_["seen"]], "",
              f"卡片層級：{X_['grade']}（原規則 {X_['grade_v1']}）；原始 p ≤ 0.10 的檢定數 {X_['n_raw10']}，隨機對照第 95 百分位 {X_['null_p95']}。", "",
              "| 檢定 | 年數 | 平均 IC | t 值 | 原始 p | BH q | 校正後成立 | 隨機對照百分位 | 等級 |", "|---|---|---|---|---|---|---|---|---|"]
        for x in X_["tests"] + [X_["reverse"]]:
            L.append(f"| {x['label']} | {x['n']} | {sgn(x['mean'], 3)} | {rnd(x['t'], 2)} | {rnd(x['p'], 3)} | {rnd(x.get('q'), 3)} | {'是' if x.get('sig') else '否'} | {rnd(x['pct'], 0)} | {x['grade']} |")
    L += ["", f"檢定 B 一共 {B_['n_tests_all']} 個檢定（8 產業版 15＋1、11 產業版 15＋1）。", "", "產業對應：" + "、".join(f"{s} {v['px']}（{v['first']} 起）" for s, v in B_["sector_px"].items())
          + "；登記時對不到、登記後補抓：" + "、".join(f"{s} {SECTOR_PX_EXTRA[s]}" + (f"（{X_['sector_px'][s]['first']} 起）" if X_ and s in X_["sector_px"] else "（沒抓到）") for s in B_["sector_unmatched_prereg"]), ""]
    L += ["### 會議提到的三個例子（只列事實）", ""]
    for cs in B_["cases"]:
        L.append(f"**{cs['title']}**")
        L += [f"- {it['text']}" for it in cs["items"]]
        L.append("")
    L += ["限制（常駐）："] + [f"- {t}" for t in B_["limits"]] + [""]
    L += ["## 對帳", ""] + [f"- {'相符' if r.get('ok') else ('沒有對帳' if r.get('ok') is None else '不符')}：{r['check']}" for r in site.get("recon", [])]
    return "\n".join(L) + "\n"


# ───────────────────────── 封閉自我測試 ─────────────────────────
def selftest():
    fails = []

    def ok(cond, msg):
        print(("  ok   " if cond else "  FAIL ") + msg)
        if not cond:
            fails.append(msg)

    # 1. 四捨五入：從原始值只進位一次（ROUND_HALF_UP）
    ok(rnd(0.125, 2) == "0.13" and rnd(2.45, 1) == "2.5" and rnd(-0.05, 1) == "-0.1" and rnd(-0.04, 1) == "0.0" and rnd(1.449, 1) == "1.4",
       "rnd：0.125→0.13、2.45→2.5、−0.05→−0.1、−0.04→0.0、1.449→1.4（不先取兩位再取一位）")
    # 2. BH
    sig, q = bh([0.01, 0.02, 0.03, 0.5, None, 0.04], 0.10)
    ok(sig == [True, True, True, False, False, True] and q[4] is None, "BH：None 不算進 m，q = 0.10")
    # 3. 合成資料：一組真的領先、一組純雜訊
    rng = random.Random(7)
    T = 400
    d0 = _ord("2000-01-04")
    dates = [_iso(d0 + 7 * i) for i in range(T)]
    pxd = [_iso(d0 + i) for i in range(7 * T + 400)]
    z = [rng.gauss(0, 1) for _ in range(T)]
    pos_lead = list(itertools.accumulate(z))
    noise_pos = list(itertools.accumulate(rng.gauss(0, 1) for _ in range(T)))
    # 價格：每週的報酬＝0.6 × 上一週的部位變化 + 雜訊（部位走在價格前面一週）；日線在週與週之間線性
    wk = [0.0] + [0.6 * z[t - 1] + rng.gauss(0, 1) for t in range(1, T)]
    lvl = [100.0]
    for t in range(1, T):
        lvl.append(lvl[-1] * (1 + wk[t] / 100))
    closes = []
    for i in range(len(pxd)):
        t = min(T - 1, i // 7)
        closes.append(lvl[t])
    P = Px("SYN", pxd, closes)
    g1 = dict(id="syn_lead", src="tff", pos="x", orient=1, px="SYN", unit="%", freq="w", name="合成：領先")
    g2 = dict(id="syn_noise", src="tff", pos="x", orient=1, px="SYN", unit="%", freq="w", name="合成：純雜訊")
    D = {"syn_lead": group_data(g1, list(zip(dates, pos_lead)), P), "syn_noise": group_data(g2, list(zip(dates, noise_pos)), P)}
    R1 = run_a([g1, g2], D, perms=600, n_rand=200)
    c1, c2 = R1["cells"]
    ok(c1["hyp"]["H2"]["grade"] == "站得住", f"合成領先組 H2 判「站得住」（r = {rnd(c1['hyp']['H2']['r'], 3)}，p = {rnd(c1['hyp']['H2']['p'], 4)}，百分位 {rnd(c1['hyp']['H2']['pct'], 0)}）")
    ok(c2["hyp"]["H2"]["grade"] == "看不出來", f"合成雜訊組 H2 判「看不出來」（r = {rnd(c2['hyp']['H2']['r'], 3)}，p = {rnd(c2['hyp']['H2']['p'], 3)}）")
    ok(c2["hyp"]["H1"]["grade"] in ("看不出來",) and c2["hyp"]["H2_avail"]["grade"] == "看不出來", "合成雜訊組 H1、H2_avail 也是「看不出來」")
    R2 = run_a([g1, g2], D, perms=600, n_rand=200)
    ok(json.dumps(R1, sort_keys=True) == json.dumps(R2, sort_keys=True), "同樣輸入、同樣種子：結果逐位元相同")
    # 4. 區塊重排保留 x 的所有值、種子可重現、換種子會變
    xs = [float(i) for i in range(30)]
    ys = [rng.gauss(0, 1) for _ in range(30)]
    o1, p1, n1 = perm_test(xs, ys, 4, 50, 123, True)
    o2, p2, n2 = perm_test(xs, ys, 4, 50, 123, True)
    o3, p3, n3 = perm_test(xs, ys, 4, 50, 124, True)
    ok(n1 == n2 and n1 != n3 and p1 == p2, "區塊重排：同種子可重現、換種子不同")
    blocks = [xs[i:i + 4] for i in range(0, 30, 4)]
    order = list(range(len(blocks)))
    random.Random(1).shuffle(order)
    xp = list(itertools.chain.from_iterable(blocks[j] for j in order))
    chunks, k0 = [], 0
    for j in order:
        chunks.append(xp[k0:k0 + len(blocks[j])])
        k0 += len(blocks[j])
    ok(sorted(xp) == xs and chunks == [blocks[j] for j in order], "區塊重排：所有值都在、區塊內部順序不變")
    # 5. 可得性：公布前的價格怎麼改都不影響公布後的報酬
    day = _ord("2001-01-02")
    a1 = P.fwd(day, 7, 7, "%")
    c2_ = list(P.c)
    for i, o in enumerate(P.ords):
        if o < day + 7:
            c2_[i] = c2_[i] * 3.0
    P2 = Px("SYN", pxd, c2_)
    a2 = P2.fwd(day, 7, 7, "%")
    ok(a1 == a2 and a1[1] >= _iso(day + 7), f"可得性：起算日 {a1[1]} ≥ 部位日 + 7 天，公布前的價格改掉結果不變")
    ok(P.fwd(_ord(pxd[-1]) - 3, 7, 7, "%")[0] is None, "可得性：窗口沒走完 → None")
    # 6. 檢定 B：合成 20 年 × 8 產業，一組主動變化真的預測之後報酬、一組沒有
    secs = list(SECTOR_PX)
    rows_good, rows_bad = [], []
    for t in range(2000, 2020):
        a = [rng.gauss(0, 1) for _ in secs]
        rows_good.append((t, a, [2.0 * v + rng.gauss(0, 1) for v in a]))
        rows_bad.append((t, a, [rng.gauss(0, 1) for _ in secs]))
    G = ic_test(rows_good, 500, 11)
    N = ic_test(rows_bad, 500, 11)
    sg, _q = bh([G["p"], N["p"]], 0.10)
    ok(grade_cell(G["n"], sg[0], G["pct"], G["p"], B["min_years"]) == "站得住", f"合成 B：有關係的判「站得住」（平均 IC {rnd(G['mean'], 2)}，p = {rnd(G['p'], 4)}）")
    ok(grade_cell(N["n"], sg[1], N["pct"], N["p"], B["min_years"]) == "看不出來", f"合成 B：沒關係的判「看不出來」（平均 IC {rnd(N['mean'], 2)}，p = {rnd(N['p'], 3)}）")
    ok(ic_test(rows_good, 500, 11) == G, "合成 B：同種子可重現")
    ok(grade_cell(10, True, 99, 0.001, 15) == "資料不足" and grade_cell(25, False, 99, 0.05, 15) == "有一點跡象", "等級：樣本不足優先；未過校正的 p ≤ 0.10＝有一點跡象")
    ok(card_grade(["有一點跡象", "看不出來"] + ["看不出來"] * 14, 16) == "看不出來" and card_grade(["有一點跡象"] * 2 + ["看不出來"] * 14, 16) == "有一點跡象",
       "卡片總等級：有一點跡象的組數 ≤ 0.10 × 16 時降為看不出來")
    ok(spearman([1, 2, 2, 3], [4, 3, 3, 1]) is not None and ranks([5, 1, 5]) == [2.5, 1.0, 2.5], "Spearman：同值取平均名次")
    # 8. 更動 1：卡片層級門檻（隨機對照的「原始 p ≤ 0.10 組數」第 95 百分位）
    rr = random.Random(5)
    draws = [[rr.random() for _ in range(500)] for _ in range(16)]
    p95, dist = null_count_p95(draws)
    ok(p95 in (3, 4, 5), f"更動 1：16 組獨立均勻 p 的組數分布第 95 百分位 = {p95}（二項分布約 4）")
    ok(card_grade_v2(["有一點跡象"] * 2 + ["看不出來"] * 14, [0.06, 0.07] + [0.5] * 14, p95) == "看不出來"
       and card_grade_v2(["有一點跡象"] * 6 + ["看不出來"] * 10, [0.05] * 6 + [0.5] * 10, p95) == "有一點跡象"
       and card_grade_v2(["站得住"] + ["看不出來"] * 15, [0.001] + [0.5] * 15, p95) == "站得住",
       "更動 1：2 組 p ≤ 0.10 → 看不出來；6 組 → 有一點跡象；任一組站得住 → 站得住")
    S1 = R1["summary"]
    ok(all(k in S1 for k in ("grade_lead_v1", "grade_chase_v1", "grade_avail_v1", "null_p95_lead", "raw10_lead")), "更動 1：新舊等級並列、組數與門檻都有輸出")
    # 9. sections 欄位與總表文字（三段）
    SA_ = dict(question="Q", answer=a_answer(S1, R1), grade_str=a_grade_str(S1), cells=R1["cells"], n_groups=2, n_tests=S1["m_main"] + S1["m_avail"])
    sec = make_sections(SA_, None)
    ok(len(sec) == 1 and sec[0]["id"] == "leadlag" and sec[0]["order"] == 20 and set(sec[0]["summary"]) == {"question", "answer", "grade", "n"},
       "sections：[{id, order, summary: {question, answer, grade, n}}]")
    ok(all(w in SA_["answer"] for w in ("追價：", "領先：", "公布後外人能不能用：")) and SA_["grade_str"].count("｜") == 2 and SA_["grade_str"].startswith("追價："),
       f"總表：答案三段、等級「{SA_['grade_str']}」")
    # 10. 更動 2：離線旗標下不連網；線上用假抓取器，三檔各一次、7 天內不重抓
    import tempfile
    calls = []

    def fake(sym):
        calls.append(sym)
        return [(dt.date(2020, 1, 1) + dt.timedelta(days=i), 10.0 + i) for i in range(300)]

    def boom(sym):
        raise AssertionError("離線模式不該連網")

    with tempfile.TemporaryDirectory() as td:
        old_env = os.environ.get("GFD_INFER_OFFLINE")
        os.environ["GFD_INFER_OFFLINE"] = "1"
        try:
            r0 = refresh_sectors(raw=td, fetcher=boom, force=True, log=lambda *_: None)
        finally:
            if old_env is None:
                os.environ.pop("GFD_INFER_OFFLINE", None)
            else:
                os.environ["GFD_INFER_OFFLINE"] = old_env
        ok(r0 is None and not list(pathlib.Path(td).iterdir()), "更動 2：GFD_INFER_OFFLINE=1 時不呼叫抓取、不寫檔")
        os.environ.pop("GFD_INFER_OFFLINE", None)
        try:
            now = dt.datetime(2026, 11, 27, 12, tzinfo=dt.timezone.utc)
            r1 = refresh_sectors(raw=td, fetcher=fake, now=now, log=lambda *_: None)
            r2 = refresh_sectors(raw=td, fetcher=fake, now=now + dt.timedelta(days=3), log=lambda *_: None)
            c = _sectors_cache(td)
            ok(r1 is None and r2 is None and calls == list(SECTOR_PX_EXTRA.values()) and set(c["series"]) == set(SECTOR_PX_EXTRA.values()),
               f"更動 2：三檔各抓一次（{calls}），7 天內不重抓")
        finally:
            if old_env is not None:
                os.environ["GFD_INFER_OFFLINE"] = old_env
    # 7. 封閉：沒有連網的程式碼路徑
    src = pathlib.Path(__file__).read_text(encoding="utf-8")
    bad = ("url" + "lib.request", "http" + ".client", "sock" + "et.")
    ok(not any(b in src for b in bad), "這個模組沒有直接連網的程式碼（更動 2 的抓取只透過 gfd.sources.yahoo_chart，離線旗標下不呼叫）")
    print(f"INFER_TESTS SELFTEST {'PASSED' if not fails else 'FAILED'}（{len(fails)} 項失敗）")
    return 0 if not fails else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="推論分頁的兩個事前登記檢定（data/infer/tests.json）")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--md", action="store_true", help="會議用摘要（讀 data/infer/tests.json；沒有就先算）")
    ap.add_argument("--force", action="store_true", help="不管指紋，重算")
    ap.add_argument("--refresh-sectors", action="store_true", help="更動 2：抓 XLV／XLC／XLRE 日線到 data/raw/infer_sectors.json（三次請求；GFD_INFER_OFFLINE=1 不連網）")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.refresh_sectors:
        err = refresh_sectors(force=True)
        print("離線模式，沒有連網" if offline() else (f"失敗：{err}" if err else "成功"))
        return 1 if err else 0
    if a.md:
        if not OUT.exists():
            build()
        sys.stdout.write(markdown(json.loads(OUT.read_text(encoding="utf-8"))))
        return 0
    build(force=a.force)
    return 0


if __name__ == "__main__":
    # `python3 -m gfd.infer_tests` 時這個檔是 __main__；一律交給模組本尊執行（同 gfd/inst13f.py），全程只有一份狀態
    from gfd import infer_tests as _self
    sys.exit(_self.main())
