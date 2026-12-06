"""熱錢部位換算成金額（2026-12-06，規格 Z）：每週淨口數 × 合約規模 × 部位日的價格 → 億美元。

為什麼：擁有者看四大市場合成線說「縱軸寫錢、橫軸寫時間」；原本的縱軸是淨部位占未平倉比或 3 年 z 分數，不是金額。
這支只做資料（gfd/cot.py build_site 把結果併進 data/cot/site.json，只加鍵、既有鍵的值不變）。寧可留空，也不給站不住的數字：

- 合約規模以 CFTC 原始檔每一列的合約單位欄（Contract_Units／Contract Units）為準：CONTRACTS 把「代碼 × 那一欄的文字」逐一對到數量，
  沒列在表裡的寫法（CFTC 哪天改了合約規模或換了寫法）那一週就留空並記進 warnings，不猜。python3 -m gfd.cot_usd --check 把整份原始檔對一遍。
- 價格只用部位日（週二）當天或之前最近一個交易日的收盤（px_asof：不用之後的；往前超過 MAX_STALE 天＝沒有），
  而且要落在 PX_RANGE 的合理範圍內（擋報價單位搞錯：玉米是美分／蒲式耳、銅是美元／磅…）。
- 市場合計：那一週有部位資料的標的全部都算得出金額才相加；缺一個就整個市場留空（不用部分標的湊）。
- 債券／利率期貨用面額（不乘價格）：是面額不是市值。
- 兩個口徑各算各的（對沖基金口徑＝gfd/cot.py prepare；大型投機客口徑＝gfd/cot_long.py prepare_long，大合約與迷你合約各用各的規模）。

價格來源：系統既有的 data/raw/daily_cascade.json（Yahoo 日收盤，未還原；代理接上的那段不用；一週才全量重抓一次）
＋ data/raw/detail.json 的日線（每天更新、近三年、同一個 Yahoo 代碼；只拿來接在 daily_cascade 最後一天之後，接之前先比對重疊的日子）
＋這支自己的快取 data/raw/cot/usd_px.json（Yahoo：歐元、英鎊、澳幣、瑞郎、加幣、墨西哥披索、羅素 2000 共 7 個代碼，每日收盤）。
價格還沒更新到部位日（最後一個收盤比部位日早）就當成沒有價格：不拿前幾天的舊價格先頂著（2026-12-06 實測：daily_cascade 週三重抓、
CFTC 週六公布週二的部位，不接 detail 的話最新一週會用到週一的收盤）。
快取規則：離線（GFD_COT_OFFLINE／封閉自我測試）只讀快取；抓失敗不動舊檔；新抓到的和舊檔重疊的日子對不上就整批不收；只往後加、不改已存的日子；
日期等於今天（台北）或落在週末的列不存；
兩次請求至少隔 PX_GAP 秒；同一個代碼 RETRY_HOURS 小時內問過就不再問。只連 query1.finance.yahoo.com，不連 CFTC。

python3 -m gfd.cot_usd --fetch       只抓／補價格快取（7 個代碼，最多 7 次請求；不連 CFTC）
python3 -m gfd.cot_usd --check       合約規模表 vs 原始檔的合約單位欄逐一對（寫法在不在表裡、文字裡寫的數字和表裡的數量一不一樣）、
                                     每個標的最新一週「一口值多少美元」的數量級（只讀快取）
python3 -m gfd.cot_usd --selftest    封閉自我測試（合成資料，不連網、不寫正式 data/；python3 -m gfd.cot --selftest 也會跑）
python3 -m gfd.cot --build           離線重算 data/cot/site.json（只讀快取，不連任何網站）
"""
import argparse
import bisect
import datetime as dt
import json
import math
import pathlib
import re
import sys
import time
import urllib.error

from . import cot as C

UNIT = 1e8                      # 輸出單位：億美元
UNIT_NAME = "億美元"
ND = 1                          # 四捨五入到小數 1 位
MAX_STALE = 7                   # 部位日往前最多幾個日曆日找收盤（超過＝沒有價格）
ABSENT_DAYS = 364               # 一個標的最近一次出現在 CFTC 報告是 364 天內＝還算這個市場的成員（之後才算已經退出）
ABSENT_MAX = 0.05               # 成員那一週沒被公布時：它上一次的金額（絕對值）÷ 其他成員金額絕對值合計 ≤ 5% 才當成 0 照樣相加，超過就整個市場留空
PX_FILE = "usd_px.json"
PX_STATE = "usd_px_state.json"
PX_START = "1994-12-01"         # 第一次抓從這天起（大型投機客口徑 1995 起）
PX_GAP = 1.5                    # 兩次 Yahoo 請求的開始時間至少相隔幾秒（規格：每個代碼之間停 1 秒以上）
PX_MIN_ROWS = 250               # 第一次抓至少要有幾個收盤才收
PX_OVERLAP_TOL = 0.02           # 新抓到的和舊檔重疊的日子，收盤差超過 2%＝壞資料，整批不收
PX_BACK_DAYS = 10               # 續抓時往回多抓幾天（拿來和舊檔對重疊）
RETRY_HOURS = 20

# 這支自己抓的 Yahoo 代碼（系統既有日線沒有的）
YAHOO_SYMS = ("EURUSD=X", "GBPUSD=X", "AUDUSD=X", "CHF=X", "CAD=X", "MXN=X", "^RUT")
# 系統既有日線（data/raw/daily_cascade.json）裡要用的代碼
CASCADE_SYMS = ("JPY=X", "DX-Y.NYB", "^GSPC", "^NDX", "^N225", "^VIX", "CL=F", "NG=F", "GC=F", "SI=F", "HG=F", "ZC=F", "ZS=F", "KE=F")

# 系統既有日線的代碼 → data/raw/detail.json 的項目（每天更新的近三年日線；src 欄要是「Yahoo Finance 同一個代碼」才用）
DETAIL_IDS = {"JPY=X": "fx_usdjpy", "DX-Y.NYB": "fx_dxy", "^GSPC": "eq_spx", "^NDX": "eq_ndx", "^N225": "eq_n225", "^VIX": "v_vix",
              "CL=F": "c_wti", "NG=F": "c_natgas", "GC=F": "c_gold", "SI=F": "c_silver", "HG=F": "c_copper",
              "ZC=F": "c_maize", "ZS=F": "c_soy", "KE=F": "c_wheat"}
TAIL_LOOK = 30                  # 接之前：拿長歷史最後 30 個收盤和每日日線同一天的值比
TAIL_MIN = 5                    # 至少要有 5 天重疊
TAIL_TOL = 0.001                # 重疊的日子差超過 0.1%＝不是同一條序列（每日日線只四捨五入到 4～5 位有效數字，正常差 < 0.01%），不接

# 每個價格的合理範圍（收盤落在外面＝當成沒有價格）。用途是擋報價單位搞錯（差 100 倍）與壞值，範圍刻意放寬到歷史極值之外。
# 例：玉米 1995 年以來約 175～830 美分／蒲式耳；誤當成美元（1.75～8.3）或誤乘 100 都會落在範圍外。
PX_RANGE = {
    "EURUSD=X": (0.6, 2.0), "GBPUSD=X": (0.9, 2.6), "AUDUSD=X": (0.4, 1.3), "JPY=X": (50.0, 250.0), "CHF=X": (0.5, 2.5),
    "CAD=X": (0.8, 2.0), "MXN=X": (5.0, 40.0), "DX-Y.NYB": (50.0, 200.0),
    "^GSPC": (300.0, 30000.0), "^NDX": (300.0, 100000.0), "^RUT": (150.0, 10000.0), "^N225": (5000.0, 200000.0), "^VIX": (5.0, 150.0),
    "CL=F": (1.0, 500.0), "NG=F": (0.5, 30.0), "GC=F": (150.0, 15000.0), "SI=F": (2.0, 300.0), "HG=F": (0.3, 20.0),
    "ZC=F": (100.0, 1500.0), "ZS=F": (300.0, 3000.0), "KE=F": (150.0, 2500.0),
}
# 已知壞值（不用，改用前一個交易日的收盤）：Yahoo 的歐元（EURUSD=X）與日圓（JPY=X）日線把 2008-08-01～08-12 的收盤錯放到 2008 年各月的 8 日
# （日與月對調：例 EURUSD=X 2008-01-08＝1.5571，前後兩天是 1.4683／1.4664；2008-07-08＝1.5334，前後 1.5720／1.5736），
# 所以這兩條序列 2008 年 8 月只剩 08-08 一天（07-31 → 08-08 → 08-26）。2026-12-06 逐日比對確認：2008 年每月 8 日和前後兩天平均的差，
# 這兩條平均 5.6%／4.9%，其他年份與其他匯率都在 1% 以下。08-08 本身（日＝月）是對的。
PX_BAD = {(sym, f"2008-{mm:02d}-08") for sym in ("EURUSD=X", "JPY=X") for mm in range(1, 13) if mm != 8}
PX_TEXT = {
    "EURUSD=X": "Yahoo EURUSD=X 每日收盤（1 歐元＝幾美元，現貨匯率）",
    "GBPUSD=X": "Yahoo GBPUSD=X 每日收盤（1 英鎊＝幾美元，現貨匯率）",
    "AUDUSD=X": "Yahoo AUDUSD=X 每日收盤（1 澳幣＝幾美元，現貨匯率）",
    "JPY=X": "Yahoo JPY=X 每日收盤（1 美元＝幾日圓，倒過來用）",
    "CHF=X": "Yahoo CHF=X 每日收盤（1 美元＝幾瑞郎，倒過來用）",
    "CAD=X": "Yahoo CAD=X 每日收盤（1 美元＝幾加幣，倒過來用）",
    "MXN=X": "Yahoo MXN=X 每日收盤（1 美元＝幾披索，倒過來用）",
    "DX-Y.NYB": "Yahoo DX-Y.NYB 美元指數每日收盤",
    "^GSPC": "Yahoo ^GSPC S&P 500 現貨指數每日收盤（代替期貨價格）",
    "^NDX": "Yahoo ^NDX 那斯達克 100 現貨指數每日收盤（代替期貨價格）",
    "^RUT": "Yahoo ^RUT 羅素 2000 現貨指數每日收盤（代替期貨價格）",
    "^N225": "Yahoo ^N225 日經 225 現貨指數每日收盤（代替期貨價格）",
    "^VIX": "Yahoo ^VIX 現貨指數每日收盤（代理：VIX 期貨價格和現貨指數常差一成以上）",
    "CL=F": "Yahoo CL=F 近月連續期貨每日收盤（美元／桶）",
    "NG=F": "Yahoo NG=F 近月連續期貨每日收盤（美元／百萬英熱單位）",
    "GC=F": "Yahoo GC=F 近月連續期貨每日收盤（美元／盎司）",
    "SI=F": "Yahoo SI=F 近月連續期貨每日收盤（美元／盎司）",
    "HG=F": "Yahoo HG=F 近月連續期貨每日收盤（美元／磅）",
    "ZC=F": "Yahoo ZC=F 近月連續期貨每日收盤（美分／蒲式耳，除以 100 換成美元）",
    "ZS=F": "Yahoo ZS=F 近月連續期貨每日收盤（美分／蒲式耳，除以 100 換成美元）",
    "KE=F": "Yahoo KE=F 近月連續期貨每日收盤（美分／蒲式耳，除以 100 換成美元）",
}


# ───────────────────────── 合約規模表（寫死；2026-12-06 和 data/raw/cot 的 33 個原始檔逐列對過，--check 可重做） ─────────────────────────
# CONTRACTS[CFTC 代碼] = dict(units={合約單位欄的文字（空白併成一個）: 數量}, mul／div＝乘、除哪些價格, scale＝報價換成美元的倍數, face＝面額不乘價格)
# 一口的美元值＝數量 × scale × Π(mul 的收盤) ÷ Π(div 的收盤)。mul 與 div 都沒有而且不是 face＝沒有可用的價格（德國馬克），算不出來。
CONTRACTS = {
    # 外匯：一口＝多少外幣；× 該外幣兌美元（報價是「1 美元＝幾外幣」的倒過來除）
    "099741": dict(mul=("EURUSD=X",), div=(), scale=1.0, face=False,
                   units={"(CONTRACTS OF EUR 125,000)": 125000, "(CONTRACTS OF 125,000 EUROS)": 125000}),
    "094741": dict(mul=(), div=(), scale=1.0, face=False, noprice="德國馬克（1998 年底以前的歐元欄）沒有匯率",
                   units={"(CONTRACTS OF 125,000 DEUTSCHE MARKS)": 125000}),
    "097741": dict(mul=(), div=("JPY=X",), scale=1.0, face=False,
                   units={"(CONTRACTS OF JPY 12,500,000)": 12500000, "(CONTRACTS OF 12,500,000 JAPANESE YEN)": 12500000}),
    "096742": dict(mul=("GBPUSD=X",), div=(), scale=1.0, face=False,
                   units={"(CONTRACTS OF GBP 62,500)": 62500, "(CONTRACTS OF 62,500 POUNDS STERLING)": 62500}),
    "092741": dict(mul=(), div=("CHF=X",), scale=1.0, face=False,
                   units={"(CONTRACTS OF CHF 125,000)": 125000, "(CONTRACTS OF 125,000 SWISS FRANCS)": 125000}),
    "232741": dict(mul=("AUDUSD=X",), div=(), scale=1.0, face=False,
                   units={"(CONTRACTS OF AUD 100,000)": 100000, "(CONTRACTS OF 100,000 AUSTRALIAN DOLLAR)": 100000,
                          "(CONTRACTS OF 100,000 AUSTRALIAN DOLLARS)": 100000}),
    "090741": dict(mul=(), div=("CAD=X",), scale=1.0, face=False,
                   units={"(CONTRACTS OF CAD 100,000)": 100000, "(CONTRACTS OF 100,000 CANADIAN DOLLARS)": 100000}),
    "095741": dict(mul=(), div=("MXN=X",), scale=1.0, face=False,
                   units={"(CONTRACTS OF MXN 500,000)": 500000, "(CONTRACTS OF 500,000 MEXICAN PESOS)": 500000,
                          "(CONTRACTS OF 1,000,000 MEXICAN PESOS)": 1000000}),     # 1995-05-23～06-06 三週原始檔寫 100 萬（那時沒有匯率，用不到）
    "098662": dict(mul=("DX-Y.NYB",), div=(), scale=1.0, face=False, units={"(U.S. DOLLAR INDEX X $1000)": 1000}),
    # 債券／利率：面額（不乘價格）
    "042601": dict(mul=(), div=(), scale=1.0, face=True, units={"(CONTRACTS OF $200,000 FACE VALUE)": 200000}),
    "044601": dict(mul=(), div=(), scale=1.0, face=True, units={"(CONTRACTS OF $100,000 FACE VALUE)": 100000}),
    "043602": dict(mul=(), div=(), scale=1.0, face=True, units={"(CONTRACTS OF $100,000 FACE VALUE)": 100000}),
    "020601": dict(mul=(), div=(), scale=1.0, face=True, units={"(CONTRACTS OF $100,000 FACE VALUE)": 100000}),
    "020604": dict(mul=(), div=(), scale=1.0, face=True, units={"(CONTRACTS OF $100,000 FACE VALUE)": 100000}),
    "045601": dict(mul=(), div=(), scale=1.0, face=True,
                   units={"(CONTRACTS OF $5,000,000)": 5000000, "(INTEREST ON $5,000,000 FED FUNDS)": 5000000}),
    # 股價指數：一口＝指數 × 多少美元（日圓計價的日經＝指數 × 500 日圓 ÷ 美元/日圓）
    "13874A": dict(mul=("^GSPC",), div=(), scale=1.0, face=False, units={"($50 X S&P 500 INDEX)": 50}),
    "138741": dict(mul=("^GSPC",), div=(), scale=1.0, face=False,
                   units={"(S&P 500 INDEX X $500.00)": 500, "(S&P 500 INDEX X $250.00)": 250}),
    "209742": dict(mul=("^NDX",), div=(), scale=1.0, face=False,
                   units={"(NASDAQ 100 STOCK INDEX X $20)": 20, "( NASDAQ 100 STOCK INDEX X $20)": 20}),
    "209741": dict(mul=("^NDX",), div=(), scale=1.0, face=False, units={"(NASDAQ 100 INDEX X $100)": 100}),
    "239742": dict(mul=("^RUT",), div=(), scale=1.0, face=False,
                   units={"(RUSSEL 2000 INDEX X $100)": 100, "(RUSSEL 2000 INDEX X $50)": 50}),      # CME：2008 以前 100 美元、2017 回來後 50 美元
    "23977A": dict(mul=("^RUT",), div=(), scale=1.0, face=False,
                   units={"(RUSSELL 2000 INDEX X $100.00)": 100, "(RUSSELL 2000 IND X $100.00)": 100,
                          "(RUSSELL 2000 INDEX X $50)": 50}),                                         # ICE：2016-12-06 起 50 美元（那週未平倉量翻倍）
    "239741": dict(mul=("^RUT",), div=(), scale=1.0, face=False, units={"(RUSSEL 2000 INDEX X $500)": 500}),
    "240743": dict(mul=("^N225",), div=("JPY=X",), scale=1.0, face=False,
                   units={"(NIKKEI INDEX X JPY 500)": 500, "(NIKKEI INDEX X 500 YEN)": 500}),
    "240741": dict(mul=("^N225",), div=(), scale=1.0, face=False, units={"(NIKKEI INDEX X $5.00)": 5}),
    # VIX：2007-03-20 以前原始檔寫「$100 X VBI」——那時的標的是 10 倍的 VIX（VBI），乘數 100 美元；2007-03-27 起改成 VIX × 1000 美元。
    # 換算前後一口的名目相同（未平倉量那週沒有 10 倍的跳動），所以兩種寫法都是 VIX × 1000 美元。
    "1170E1": dict(mul=("^VIX",), div=(), scale=1.0, face=False, units={"($1000 X INDEX)": 1000, "($100 X VBI)": 1000}),
    # 商品：一口＝多少實物單位 × 近月價格；玉米、黃豆、小麥報價是美分／蒲式耳（scale 0.01）
    "067651": dict(mul=("CL=F",), div=(), scale=1.0, face=False, units={"(CONTRACTS OF 1,000 BARRELS)": 1000}),
    "023651": dict(mul=("NG=F",), div=(), scale=1.0, face=False,
                   units={"(10,000 MMBTU'S)": 10000, "(Contracts of 10,000 MMBTU'S)": 10000}),
    "088691": dict(mul=("GC=F",), div=(), scale=1.0, face=False, units={"(CONTRACTS OF 100 TROY OUNCES)": 100}),
    "084691": dict(mul=("SI=F",), div=(), scale=1.0, face=False, units={"(CONTRACTS OF 5,000 TROY OUNCES)": 5000}),
    "085692": dict(mul=("HG=F",), div=(), scale=1.0, face=False, units={"(CONTRACTS OF 25,000 POUNDS)": 25000}),
    "002602": dict(mul=("ZC=F",), div=(), scale=0.01, face=False, units={"(CONTRACTS OF 5,000 BUSHELS)": 5000}),
    "005602": dict(mul=("ZS=F",), div=(), scale=0.01, face=False, units={"(CONTRACTS OF 5,000 BUSHELS)": 5000}),
    "001612": dict(mul=("KE=F",), div=(), scale=0.01, face=False, units={"(CONTRACTS OF 5,000 BUSHELS)": 5000}),
    # 1997 年底以前的穀物舊代碼：原始檔的部位單位是「千蒲式耳」不是口數（那時沒有 Yahoo 價格，用不到）
    "002601": dict(mul=("ZC=F",), div=(), scale=0.01, face=False, units={"(THOUSAND BUSHELS)": 1000}),
    "005601": dict(mul=("ZS=F",), div=(), scale=0.01, face=False, units={"(THOUSAND BUSHELS)": 1000}),
    "001611": dict(mul=("KE=F",), div=(), scale=0.01, face=False, units={"(THOUSAND BUSHELS)": 1000}),
}
# 人工修正（代碼, 部位日）→ (數量, 理由)：只收原始檔自己就能證明合約單位欄寫錯的列。
UNITS_FIX = {
    ("138741", "1997-10-28"): (500, "S&P 500 大合約 1997-11 才把乘數由 500 美元改成 250 美元（未平倉量 1997-11-04 那週才翻倍：205,898 → 401,572 口），"
                                    "原始檔 1997-10-28 這一列的合約單位欄提早一週寫成 250 美元，這一週仍用 500 美元"),
}

# 每個標的的白話規模（網頁照抄；和 CONTRACTS 的數量一致，selftest 會對）
SIZE_TEXT = {
    "eur": "一口＝12.5 萬歐元", "jpy": "一口＝1,250 萬日圓", "gbp": "一口＝6.25 萬英鎊", "chf": "一口＝12.5 萬瑞士法郎",
    "aud": "一口＝10 萬澳幣", "cad": "一口＝10 萬加幣", "mxn": "一口＝50 萬墨西哥披索", "dxy": "一口＝美元指數 × 1,000 美元",
    "ust2": "一口＝面額 20 萬美元", "ust5": "一口＝面額 10 萬美元", "ust10": "一口＝面額 10 萬美元", "tbond": "一口＝面額 10 萬美元",
    "ultra": "一口＝面額 10 萬美元", "ff": "一口＝面額 500 萬美元",
    "es": "一口＝S&P 500 指數 × 50 美元", "nq": "一口＝那斯達克 100 指數 × 20 美元",
    "rty": "一口＝羅素 2000 指數 × 50 美元（2016-12 以前 × 100 美元）", "nk": "一口＝日經 225 指數 × 500 日圓（再換成美元）",
    "vix": "一口＝VIX 指數 × 1,000 美元",
    "wti": "一口＝1,000 桶", "ng": "一口＝10,000 百萬英熱單位", "gold": "一口＝100 金衡盎司", "silver": "一口＝5,000 金衡盎司",
    "copper": "一口＝25,000 磅", "corn": "一口＝5,000 蒲式耳", "soy": "一口＝5,000 蒲式耳", "wheat": "一口＝5,000 蒲式耳",
}
# 大型投機客口徑另外用到的合約（網頁照抄，接在白話規模後面）
SIZE_TEXT_LONG = {
    "eur": "1998 年底以前是德國馬克合約（一口 12.5 萬馬克），沒有馬克匯率，那段算不出金額",
    "es": "另含大合約：指數 × 250 美元（1997-10 以前 × 500 美元）",
    "nq": "另含大合約：指數 × 100 美元（到 2015-06）",
    "rty": "2008-09 以前另含大合約：指數 × 500 美元",
    "nk": "2004-11 以前用美元計價的合約：指數 × 5 美元",
}
# 合約單位欄的文字裡寫的數字和規模表的數量不一樣的寫法（明列；selftest 會把規模表每一筆的文字和數量對一遍，不在這裡的都要相等）。
# (代碼, 文字) → (文字裡的數字, 理由)
UNITS_TEXT_EXC = {
    ("1170E1", "($100 X VBI)"): (100, "2007-03-20 以前 VIX 期貨的標的是 10 倍的 VIX（VBI）、乘數 100 美元，一口的名目＝VIX × 1,000 美元，"
                                      "和後來的「$1000 X INDEX」相同（改寫法那一週未平倉量沒有 10 倍的跳動），所以表裡的數量是 1000"),
}
# 羅素 2000 換過兩次交易所（合約代碼跟著換；接點＝gfd/cot.py INSTRUMENTS 與 gfd/cot_long.py LEGACY 的 legs，這裡不改算法，只在限制說明裡講）。
# 新舊合約同時掛牌的週（原始檔：2008-07-22～2008-09-16、2017-08-15～2018-06-05）只算接點那一邊；換手那一週另一邊的部位還很大，股票金額會偏。
# 2026-12-06 直接讀原始 zip 核對（另寫的腳本，不經這支程式；^RUT 收盤 2008-09-16＝710.65、2017-09-12＝1,423.46）：
#   對沖基金口徑 2017-09-12：算進來的 239742 淨 +59,617 口 × 50 美元＝+42.4 億；沒算的 23977A 淨 −64,083 口 × 50 美元＝−45.6 億。
#   大型投機客口徑 2008-09-16：算進來的 23977A 淨 −6,069 口 × 100 美元＝−4.3 億；沒算的 239741 淨 −4,686 口 × 500 美元＋239742 淨 −62,895 口 × 100 美元＝−61.3 億。
#   大型投機客口徑 2017-09-12：算進來的 239742 淨 +38,318 口 × 50 美元＝+27.3 億；沒算的 23977A 淨 −102,325 口 × 50 美元＝−72.8 億。
#   其餘同時掛牌的週，沒算的那一邊（絕對值）：對沖基金口徑最多 11.2 億（2017-10-10）、大型投機客口徑最多 4.4 億（2017-11-07）。
# RTY_SWITCH_EX＝(口徑, 部位日, 網站上寫的股票合計, 同時掛牌的合約都算進來的股票合計)，億美元。算出來的股票合計和第三欄對不上（資料變了）就不舉那個例子；
# tests/test_cot_usd_anchor.py 另外從原始檔重算這幾個數字，例子不見或對不上會失敗。
RTY_SWITCH = ("2008-09-16", "2017-09-12")
RTY_SWITCH_EX = (("tff", "2017-09-12", -120.9, -166.5), ("long", "2008-09-16", -10.3, -71.6), ("long", "2017-09-12", 307.5, 234.7))
RTY_SWITCH_REST = 12            # 其餘同時掛牌的週，沒算進來的那一邊都不到幾億美元（說明文字用；錨點測試會對）
# 羅素 2000 的大合約（指數 × 500 美元）對沖基金口徑沒有算：gfd/cot.py INSTRUMENTS 的接點只有迷你合約（239742 → 23977A → 239742），
# 芝商所的大合約 239741 與洲際交易所的大合約 239777 都不在裡面（大型投機客口徑有算 239741，見 gfd/cot_long.py LEGACY）。這裡不改算法，只在限制說明裡講。
# 2026-12-07 直接讀原始 zip（fin_fut_txt_2006_2016.zip）核對（另寫的腳本，不經這支程式；Leveraged Funds 多單 − 空單 × 500 美元 × ^RUT 部位日收盤）：
#   239741（CME）：2006-06-13～2008-09-16 共 119 列、每一週淨口數都不是 0；絕對值最大 2008-03-11 淨 −13,337 口 × 500 × 673.81＝−44.9 億美元
#     （其次 2008-03-04 −44.4、2008-03-18 −41.8；最大正值 2006-12-12 +23.9）。
#   239777（ICE）：2008-09-30～2008-12-16 共 12 列；絕對值最大 2008-10-28 淨 −8,565 口 × 500 × 482.55＝−20.7 億美元。
# 句子是寫死的（數字不由程式重算）；資料涵蓋到那一週才寫。
RTY_BIG_DAY = "2008-03-11"
RTY_BIG_NOTE = ("對沖基金口徑的羅素 2000 只算迷你合約，不含大合約（指數 × 500 美元）：芝商所的大合約在 2006-06～2008-09 每一週都有部位，沒有算進股票金額，"
                "最大的一週約 -44.9 億美元（2008-03-11）；換到洲際交易所之後的大合約（2008-09-30～2008-12-16）同樣沒有算，最大的一週約 -20.7 億美元（2008-10-28）。"
                "大型投機客口徑有算芝商所的大合約。")
# 最新一週「一口值多少美元」的合理範圍（數量級檢查；--check 與 selftest 用，寬鬆到只擋單位錯）
ONE_RANGE = {
    "eur": (60e3, 260e3), "jpy": (50e3, 250e3), "gbp": (40e3, 180e3), "chf": (50e3, 250e3), "aud": (30e3, 150e3), "cad": (40e3, 150e3),
    "mxn": (10e3, 110e3), "dxy": (50e3, 200e3),
    "ust2": (200e3, 200e3), "ust5": (100e3, 100e3), "ust10": (100e3, 100e3), "tbond": (100e3, 100e3), "ultra": (100e3, 100e3), "ff": (5e6, 5e6),
    "es": (15e3, 1500e3), "nq": (6e3, 2000e3), "rty": (7.5e3, 500e3), "nk": (15e3, 700e3), "vix": (5e3, 150e3),
    "wti": (1e3, 500e3), "ng": (5e3, 300e3), "gold": (15e3, 1500e3), "silver": (10e3, 1500e3), "copper": (7.5e3, 500e3),
    "corn": (5e3, 75e3), "soy": (15e3, 150e3), "wheat": (7.5e3, 125e3),
}


def norm_units(s):
    return " ".join((s or "").split())


_INDEX_NAMES = ("S&P 500", "NASDAQ 100", "RUSSELL 2000", "RUSSEL 2000")      # 指數名稱裡的數字不是合約規模


def units_number(text):
    """合約單位欄的文字裡寫的那個數量（selftest 拿來和規模表對）：先拿掉指數名稱裡的數字（S&P 500、NASDAQ 100、RUSSEL(L) 2000），
    「THOUSAND」當成 1000，剩下的數字要剛好一個；不是剛好一個＝None（看不懂，不猜）。"""
    t = norm_units(text).upper()
    for nm in _INDEX_NAMES:
        t = t.replace(nm, " ")
    t = re.sub(r"\bTHOUSAND\b", "1000", t)
    nums = re.findall(r"\d[\d,]*(?:\.\d+)?", t)
    if len(nums) != 1:
        return None
    v = float(nums[0].replace(",", ""))
    return int(v) if v == int(v) else v


def rnd(v):
    """美元 → 億美元、四捨五入到小數 1 位；算不出來＝None；不輸出 −0.0。"""
    if v is None:
        return None
    try:
        x = round(float(v) / UNIT, ND)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    return 0.0 if x == 0 else x


# ───────────────────────── 價格：快取、載入、對齊 ─────────────────────────

def _valid(v):
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v) and v > 0


def _tail(sym, dd, cc, items):
    """每天更新的日線（data/raw/detail.json）裡、長歷史最後一天之後的收盤。回傳 (列, 接不上的原因或 None)。
    只接在後面、不改長歷史已有的日子；項目的來源要是同一個 Yahoo 代碼；兩份重疊的日子要對得上。週六、週日的列不收。"""
    it = (items or {}).get(DETAIL_IDS.get(sym, ""))
    if not it or not it.get("d"):
        return [], "每天更新的日線裡沒有這個代碼"
    if it.get("src") != f"Yahoo Finance {sym}":
        return [], f"每天更新的日線來源不是同一個代碼（{it.get('src')}）"
    try:
        ep = dt.date(1970, 1, 1)
        m = {(ep + dt.timedelta(days=int(k))).isoformat(): v for k, v in zip(it["d"][0], it["d"][1])}
    except (TypeError, ValueError, IndexError):
        return [], "每天更新的日線讀不出來"
    common = [(d, v) for d, v in zip(dd[-TAIL_LOOK:], cc[-TAIL_LOOK:]) if _valid(m.get(d))]
    if len(common) < TAIL_MIN:
        return [], f"和長歷史重疊的日子只有 {len(common)} 天（至少要 {TAIL_MIN} 天）"
    off = [d for d, v in common if abs(m[d] / v - 1) > TAIL_TOL]
    if off:
        return [], f"和長歷史重疊的 {len(common)} 天裡有 {len(off)} 天對不上（例 {off[0]}）"
    return [(d, float(m[d])) for d in sorted(m) if d > dd[-1] and _valid(m[d]) and (sym, d) not in PX_BAD and C._day(d).weekday() < 5], None


def load_px(raw=None, cache=None):
    """{代碼: (日期 ISO 串列, 收盤串列)}＋每個代碼的說明。系統既有日線的代理段（proxy.until 以前）不用；沒有收盤的日子丟掉；
    長歷史（一週重抓一次）最後一天之後，用每天更新的日線接上（_tail）。"""
    raw = pathlib.Path(raw if raw is not None else C.RAW)
    cache = pathlib.Path(cache if cache is not None else C.CACHE)
    px, info = {}, {}
    dc = (C._load_json(raw / "daily_cascade.json") or {}).get("series") or {}
    det = C._load_json(raw / "detail.json")
    items = (det or {}).get("items") if isinstance(det, dict) else None
    for sym in CASCADE_SYMS:
        rec = dc.get(sym)
        if not rec or not rec.get("dates"):
            continue
        cut = (rec.get("proxy") or {}).get("until") or ""
        dd, cc = [], []
        for d, v in zip(rec["dates"], rec["closes"]):
            if d > cut and _valid(v) and (sym, d) not in PX_BAD:
                dd.append(d), cc.append(float(v))
        if dd:
            base_last = dd[-1]
            rows, terr = _tail(sym, dd, cc, items) if items is not None else ([], "找不到每天更新的日線檔")
            for d, v in rows:
                dd.append(d), cc.append(v)
            px[sym] = (dd, cc)
            info[sym] = dict(src="系統既有的 Yahoo 日線", first=dd[0], last=dd[-1], cut=cut or None, base_last=base_last, tail=len(rows), tail_err=terr)
    own = (C._load_json(cache / PX_FILE) or {}).get("series") or {}
    for sym in YAHOO_SYMS:
        rec = own.get(sym)
        if not rec or not rec.get("dates"):
            continue
        dd, cc = [], []
        for d, v in zip(rec["dates"], rec["closes"]):
            if _valid(v) and (sym, d) not in PX_BAD:
                dd.append(d), cc.append(float(v))
        if dd:
            px[sym] = (dd, cc)
            info[sym] = dict(src="這個分頁自己的 Yahoo 快取", first=dd[0], last=dd[-1], cut=None)
    return px, info


def px_asof(series, day, sym=None):
    """部位日當天或之前最近一個收盤（絕不用之後的）；往前超過 MAX_STALE 個日曆日、或收盤不在合理範圍內＝None。回傳 (收盤日, 收盤)。
    價格序列的最後一天比部位日早（快取還沒更新到部位日）也是 None：那時「之前最近一個收盤」還不一定是最後的答案，
    先拿舊價格頂著的話，價格補上後同一週的金額會變。序列只往後加，所以一旦算得出來，之後就不會再變。"""
    if not series:
        return None
    dates, closes = series
    if not dates or day > dates[-1]:
        return None
    j = bisect.bisect_right(dates, day) - 1
    if j < 0:
        return None
    if (C._day(day) - C._day(dates[j])).days > MAX_STALE:
        return None
    v = closes[j]
    if not _valid(v):
        return None
    rg = PX_RANGE.get(sym) if sym else None
    if rg and not (rg[0] <= v <= rg[1]):
        return None
    return dates[j], float(v)


def one_contract(code, units, day, px):
    """一口的美元值。回傳 (值, None) 或 (None, 原因)。原因：("units", 代碼, 文字)／("px", 價格代碼)／("noprice", 代碼)。"""
    c = CONTRACTS.get(code)
    if c is None:
        return None, ("units", code, units)
    fix = UNITS_FIX.get((code, day))
    qty = fix[0] if fix else c["units"].get(norm_units(units))
    if qty is None:
        return None, ("units", code, norm_units(units))
    if c["face"]:
        return float(qty), None
    if not c["mul"] and not c["div"]:
        return None, ("noprice", code)
    v = float(qty) * c["scale"]
    for sym in c["mul"]:
        p = px_asof(px.get(sym), day, sym)
        if p is None:
            return None, ("px", sym)
        v *= p[1]
    for sym in c["div"]:
        p = px_asof(px.get(sym), day, sym)
        if p is None:
            return None, ("px", sym)
        v /= p[1]
    return v, None


def compute(P, px):
    """P＝gfd/cot.py prepare 或 gfd/cot_long.py prepare_long 的結果（S[id]["parts"]＝每週 [(代碼, 淨口數, 合約單位欄文字)]）。
    回傳 dict(inst={id: [美元（原始方向：多單 − 空單為正）或 None]}, why={id: [原因或 None]}, market={m: [美元（依合成方向）或 None]}, warn=[…])。"""
    dates = P["dates"]
    n = len(dates)
    inst, why = {}, {}
    unknown = {}
    for x in C.INSTRUMENTS:
        parts = P["S"][x["id"]].get("parts") or [None] * n
        out, wy = [None] * n, [None] * n
        for i, d in enumerate(dates):
            pp = parts[i]
            if not pp:
                continue
            tot, bad = 0.0, None
            for code, net, units in pp:
                one, err = one_contract(code, units, d, px)
                if err is not None:
                    bad = err
                    if err[0] == "units":
                        k = (err[1], err[2])
                        u = unknown.setdefault(k, [d, d, 0])
                        u[1] = d
                        u[2] += 1
                    break
                tot += net * one
            if bad is None:
                out[i] = tot
            else:
                wy[i] = bad
        inst[x["id"]], why[x["id"]] = out, wy
    market, mwhy, partial = {}, {}, {}
    ords = [C._day(d).toordinal() for d in dates]
    for mk, _ in C.MARKETS:
        ids = [x["id"] for x in C.INSTRUMENTS if x["m"] == mk]
        need = max(2, math.ceil(len(ids) / 2))                 # 同 prepare 的合成：市場內至少一半的標的有部位資料才算
        pk = {k: (P["S"][k].get("parts") or [None] * n) for k in ids}
        seen = {k: None for k in ids}                          # 每個成員最近一次有部位資料是第幾週（只看這一週以前）
        row, wy, pt = [], [], []
        for i in range(n):
            have = [k for k in ids if pk[k][i]]
            val, reason, miss = None, None, []
            if len(have) < need:
                reason = ("few", [])
            elif any(inst[k][i] is None for k in have):
                reason = ("px", [k for k in have if inst[k][i] is None])
            else:
                gross = sum(abs(inst[k][i]) for k in have)
                # 已經是成員、這一週卻沒被 CFTC 公布的標的：上一次的金額不大才當成 0，否則這一週不算（不拿少了一大塊的合計充數）
                miss = [k for k in ids if not pk[k][i] and seen[k] is not None and ords[i] - ords[seen[k]] <= ABSENT_DAYS]
                big = [k for k in miss if inst[k][seen[k]] is None or abs(inst[k][seen[k]]) > ABSENT_MAX * gross]
                if big:
                    reason = ("absent", big)
                else:
                    val = sum(C.INST[k]["orient"] * inst[k][i] for k in have)
            row.append(val), wy.append(reason), pt.append(miss if val is not None else [])
            for k in have:
                seen[k] = i
        market[mk], mwhy[mk], partial[mk] = row, wy, pt
    warn = [f"合約單位欄有沒看過的寫法、那幾週留空：代碼 {code}「{txt}」{a}～{b}（{k} 週）" for (code, txt), (a, b, k) in sorted(unknown.items())]
    return dict(inst=inst, why=why, market=market, mwhy=mwhy, partial=partial, warn=warn)


def _first(dates, vals):
    return next((dates[i] for i, v in enumerate(vals) if v is not None), None)


def _why_text(err, info, day=None):
    if err[0] == "px":
        sym = err[1]
        inf = info.get(sym)
        if not inf:
            return f"沒有 {sym} 的價格快取"
        if day and day > inf["last"]:
            return f"{sym} 的收盤只到 {inf['last']}，還沒有更新到部位日"
        if day and day >= inf["first"]:
            return f"{sym} 在部位日往前 {MAX_STALE} 天內沒有可用的收盤"
        return f"{sym} 的收盤從 {inf['first']} 才有" + ("（更早是代理價，不用）" if inf.get("cut") else "")
    if err[0] == "noprice":
        return CONTRACTS[err[1]].get("noprice") or "沒有可用的價格"
    return f"合約單位欄的寫法不在規模表裡（代碼 {err[1]}「{err[2]}」）"


def _describe(P, U, info, basis_name):
    """一個口徑的說明資料：各市場第一週與原因、後來加入的標的、第一週之後留空的週（依原因）、少了某個成員照樣相加的週。"""
    dates = P["dates"]
    n = len(dates)
    out = dict(first={}, why={}, joins={}, holes={}, partial={})

    def reason_text(i, mk):
        r = U["mwhy"][mk][i]
        if r is None:
            return ""
        if r[0] == "few":
            return "有部位資料的標的不到一半"
        if r[0] == "px":
            return "；".join(f"{C.INST[k]['name']}（{_why_text(U['why'][k][i], info, dates[i])}）" for k in r[1] if U["why"][k][i])
        return "、".join(C.INST[k]["name"] for k in r[1]) + "那一週沒有出現在 CFTC 報告，而它的份量不小"
    for mk, mn in C.MARKETS:
        ids = [x["id"] for x in C.INSTRUMENTS if x["m"] == mk]
        vals = U["market"][mk]
        pk = {k: (P["S"][k].get("parts") or [None] * n) for k in ids}
        f = next((i for i, v in enumerate(vals) if v is not None), None)
        out["first"][mk] = dates[f] if f is not None else None
        need = max(2, math.ceil(len(ids) / 2))
        d0 = next((i for i in range(n) if sum(1 for k in ids if pk[k][i]) >= need), None)
        if f is None:
            last = next((i for i in range(n - 1, -1, -1) if U["mwhy"][mk][i] and U["mwhy"][mk][i][0] != "few"), None)
            why = ("算不出來：" + reason_text(last, mk)) if last is not None else "沒有部位資料"
        elif d0 is not None and f > d0:
            why = f"部位資料從 {dates[d0]} 起，但那之前算不出來：" + reason_text(f - 1, mk)
        else:
            why = "和部位資料同一週開始"
        out["why"][mk] = why
        if f is not None:
            jn = [(k, _first(dates, [1 if pk[k][i] else None for i in range(n)])) for k in ids]
            out["joins"][mk] = [(k, d) for k, d in jn if d and d > dates[f]]
            out["holes"][mk] = [(dates[i], U["mwhy"][mk][i][0]) for i in range(f, n) if vals[i] is None]
            pt = {}
            for i in range(f, n):
                for k in U["partial"][mk][i]:
                    pt.setdefault(k, []).append(dates[i])
            out["partial"][mk] = pt
        else:
            out["joins"][mk], out["holes"][mk], out["partial"][mk] = [], [], {}
    return out


RULES = [
    "金額＝淨口數（多單 − 空單；和「淨部位占未平倉比」是同一群人、同一個淨口數）× 一口的合約規模 × 部位日的價格，換成美元，以億美元表示、四捨五入到小數 1 位。",
    "市場合計＝這個市場裡那一週有部位資料的標的金額相加（是相加，不是平均）。外匯以做多外幣為正，所以美元指數的金額反過來算；股票裡的 VIX 期貨也反過來算。"
    "標的熱度表上單一標的的金額是原始方向（多單比空單多為正），沒有反過來。",
    "價格只用部位日（週二）當天或之前最近一個交易日的收盤，不用之後的價格；往前 7 天內都沒有收盤，就當成沒有價格。價格用當天收盤的原值，不做修勻。",
    "價格還沒有更新到部位日（手上最後一個收盤比部位日早）時，那一週先留空，等價格補上才算，不拿前幾天的舊價格先頂著。",
    "價格有兩份：一週重抓一次的長歷史，和每天更新的近三年日線（同一個 Yahoo 代碼，數字四捨五入到 4～5 位有效數字）。長歷史最後一天之後的日子用每天更新的那份接上，"
    "接之前先比對兩份重疊的日子，對不上就不接。所以最近一週的金額在長歷史重抓之後，最後一位可能差 0.1；更早的週不會變。",
    "已知的壞價格不用：Yahoo 的歐元與日圓匯率把 2008 年 8 月 1～12 日的收盤錯放到 2008 年各月的 8 日（8 月因此只剩 8 日一天有收盤），"
    "這些日子改用前一個交易日的收盤；2008-08-19 那一週往前 7 天內沒有收盤，外匯與股票（日經要換匯）留空。",
    "同一個市場只要有一個當週有部位的標的算不出金額（缺價格），那一週整個市場的金額就留空，不拿其他標的湊數。",
    "已經在算的標的某一週沒有出現在 CFTC 報告時（交易人太少 CFTC 就不公布，或那一週交易所停開）：它上一次公布的金額不到這個市場其他標的金額（絕對值合計）的 5%，"
    "就當成 0、其他標的照樣相加；超過 5%，那一週整個市場留空。一年以上沒再出現的標的視為已經退出。",
    "債券與利率期貨用面額、不乘價格：2 年期一口 20 萬美元，5 年、10 年、Bond、Ultra Bond 一口 10 萬美元，30 天聯邦基金一口 500 萬美元。",
    "合約規模照 CFTC 原始檔每一列的「合約單位」欄；遇到沒看過的寫法就把那一週留空，不猜。價格落在合理範圍之外（例如玉米不在每蒲式耳 100～1,500 美分之間）也留空。",
    "報價單位：原油是美元／桶、天然氣是美元／百萬英熱單位、黃金與白銀是美元／盎司、銅是美元／磅；玉米、黃豆、小麥是美分／蒲式耳（先除以 100 換成美元）。"
    "日圓、瑞郎、加幣、披索的匯率報價是「1 美元換幾單位外幣」，換算時倒過來除；日圓計價的日經期貨＝指數 × 500 日圓 ÷ 美元兌日圓。",
    "大型投機客口徑裡同一個標的有大合約和迷你合約時，各自的淨口數乘各自的規模再相加（例：S&P 500 大合約一口＝指數 × 250 美元、E-mini 一口＝指數 × 50 美元）。",
    "唯一一筆人工修正：" + UNITS_FIX[("138741", "1997-10-28")][1] + "。",
]


def build_usd(Pt, Pl, raw=None, cache=None, px=None, info=None):
    """兩個口徑的金額＋說明。Pt＝對沖基金口徑（prepare）、Pl＝大型投機客口徑（prepare_long；None 或沒有資料就不算）。
    回傳 dict(tff=compute 結果, long=compute 結果或 None, meta=要放進 site["usd"] 的 dict)。"""
    if px is None:
        px, info = load_px(raw, cache)
    info = info or {}
    Ut = compute(Pt, px)
    Ul = compute(Pl, px) if Pl and Pl.get("dates") else None
    Dt = _describe(Pt, Ut, info, "對沖基金口徑")
    Dl = _describe(Pl, Ul, info, "大型投機客口徑") if Ul else None
    from . import cot_long as CL
    sizes = []
    for x in C.INSTRUMENTS:
        iid = x["id"]
        codes_t = [c for c, _, _ in x["legs"]]
        codes_l = [c for c, _, _, _ in CL.LEGACY.get(iid, [])]
        face = all(CONTRACTS[c]["face"] for c in codes_t if c in CONTRACTS)
        syms = []
        for c in codes_t:
            for s in CONTRACTS.get(c, {}).get("mul", ()) + CONTRACTS.get(c, {}).get("div", ()):
                if s not in syms:
                    syms.append(s)
        if face:
            ptxt = "不乘價格：用期貨面額（是面額，不是市值）"
        else:
            bits = []
            for s in syms:
                inf = info.get(s)
                bits.append(PX_TEXT[s] + (f"，{inf['first']} 起" + ("（更早是代理價，不用）" if inf.get("cut") else "") if inf else "，目前沒有這個價格的快取"))
            ptxt = "；".join(bits)
        src = []
        for bname, P, codes in (("對沖基金口徑", Pt, codes_t), ("大型投機客口徑", Pl if Ul else None, codes_l)):
            if not P:
                continue
            seen = {}
            for d, pp in zip(P["dates"], P["S"][iid].get("parts") or []):
                for code, _net, units in pp or ():
                    v = seen.setdefault((code, norm_units(units)), [d, d])
                    v[1] = d
            for (code, txt), (a, b) in sorted(seen.items(), key=lambda t: (t[1][0], t[0])):
                src.append(f"CFTC 原始檔的合約單位欄（{bname}，合約代碼 {code}）：{txt or '（空白）'}，{a}～{b}")
        st = SIZE_TEXT[iid] + ("（大型投機客口徑：" + SIZE_TEXT_LONG[iid] + "）" if iid in SIZE_TEXT_LONG else "")
        sizes.append(dict(id=iid, name=x["name"], m=x["m"], size_text=st, price_text=ptxt,
                          first_tff=_first(Pt["dates"], Ut["inst"][iid]), first_long=_first(Pl["dates"], Ul["inst"][iid]) if Ul else None,
                          kind="face" if face else "price", source=src))
    first = dict(tff=Dt["first"], long=Dl["first"] if Dl else {m: None for m, _ in C.MARKETS})
    cav = [
        "債券的金額是期貨的面額，不是市值；而且短天期一口的面額特別大（2 年期 20 萬美元、30 天聯邦基金 500 萬美元，其他 10 萬美元），"
        "所以債券的金額天生比股票、商品大很多。金額只適合同一個市場自己和自己比（這一週和以前比），不適合拿四個市場互比大小。",
        "金額是名目曝險（這些合約代表的總值），不是投入的保證金，也不是「流進或流出的錢」：部位一口都沒變，價格漲了金額也會變大。",
        "用代理價格的地方：VIX 期貨用 VIX 現貨指數代替期貨價格（兩者常差一成以上）；股價指數期貨用現貨指數、外匯期貨用現貨匯率、"
        "商品用近月連續期貨（和實際持有的月份可能不同，差距通常不大）；債券與利率期貨不乘價格。",
        "兩個口徑的金額各算各的，不能相加、也不接在一起：大型投機客口徑的人群比較廣，股票還多算了大合約。",
    ]

    def first_line(bname, D):
        return (f"{bname}各市場金額的第一週：" + "；".join(
            f"{mn} {D['first'][m] or '沒有'}（{D['why'][m]}）" for m, mn in C.MARKETS) + "。")
    cav.append(first_line("對沖基金口徑", Dt))
    if Dl:
        cav.append(first_line("大型投機客口徑", Dl))
        # 外匯現貨匯率各幣別從哪個月起有：照價格快取實際的第一個收盤寫（2026-12-06：日圓 1996-10、瑞郎／加幣 2003-09、歐元／英鎊／墨西哥披索 2003-12、澳幣 2006-05）
        fxm = {}
        for x in C.INSTRUMENTS:
            cc = CONTRACTS.get(x["legs"][-1][0]) or {}
            sym = next(iter(cc.get("mul", ()) + cc.get("div", ())), None)
            if x["m"] == "fx" and x["id"] != "dxy" and sym in info:
                fxm.setdefault(info[sym]["first"][:7], []).append(x["name"])
        fxs = "（" + "、".join("／".join(fxm[ym]) + " " + ym for ym in sorted(fxm)) + " 起）" if fxm else ""
        cav.append(f"價格只有 Yahoo 有的年份：外匯現貨匯率各幣別起點不同{fxs}、商品近月期貨多半 2000 年 8～9 月才有，更早不外插、不另找來源，所以大型投機客口徑的外匯與商品金額不是從 1995 年開始。")

    def join_line(bname, D):
        bits = [f"{mn}：" + "、".join(f"{C.INST[k]['name']} {d}" for k, d in D["joins"][m]) for m, mn in C.MARKETS if D["joins"][m]]
        return (f"{bname}後來才加入的標的（加入那一週合計會多出它的金額，不是資金流入）：" + "；".join(bits) + "。") if bits else ""
    for ln in (join_line("對沖基金口徑", Dt), join_line("大型投機客口徑", Dl) if Dl else ""):
        if ln:
            cav.append(ln)

    WHY_ZH = {"px": "缺價格", "absent": "有份量不小的標的沒被 CFTC 公布", "few": "有部位資料的標的不到一半"}

    def hole_line(bname, D):
        bits = []
        for m, mn in C.MARKETS:
            h = D["holes"][m]
            if not h:
                continue
            cnt = {}
            for _d, w in h:
                cnt[w] = cnt.get(w, 0) + 1
            when = "、".join(d for d, _w in h) if len(h) <= 8 else f"{h[0][0]}～{h[-1][0]} 之間"
            bits.append(f"{mn} {len(h)} 週（" + "、".join(f"{WHY_ZH[w]} {k} 週" for w, k in cnt.items()) + f"；{when}）")
        return (f"{bname}第一週之後仍然留空的週：" + "；".join(bits) + "。") if bits else ""
    for ln in (hole_line("對沖基金口徑", Dt), hole_line("大型投機客口徑", Dl) if Dl else ""):
        if ln:
            cav.append(ln)

    def partial_line(bname, D):
        bits = []
        for m, mn in C.MARKETS:
            for k, dd in D["partial"][m].items():
                bits.append(f"{mn}有 {len(dd)} 週沒有「{C.INST[k]['name']}」（{dd[0]}" + (f"～{dd[-1]} 之間" if len(dd) > 1 else "") + "）")
        return (f"{bname}少了一個標的照樣相加的週（那個標的那幾週沒有出現在 CFTC 報告，上一次公布的金額不到其他標的的 5%，當成 0）：" + "；".join(bits) + "。") if bits else ""
    for ln in (partial_line("對沖基金口徑", Dt), partial_line("大型投機客口徑", Dl) if Dl else ""):
        if ln:
            cav.append(ln)

    # 羅素 2000 換交易所（RTY_SWITCH）：資料涵蓋到接點才寫；例子只在算出來的股票合計和核對時的數字相同時才舉
    bases = [("tff", "對沖基金口徑", Pt, Ut)] + ([("long", "大型投機客口徑", Pl, Ul)] if Ul else [])
    if any(P["dates"] and P["dates"][0] <= d <= P["dates"][-1] for _t, _b, P, _u in bases for d in RTY_SWITCH):
        exs, n_ex = [], 0
        for tag, bname, P, U in bases:
            at = {d: i for i, d in enumerate(P["dates"])}
            got = [(day, shown, both) for t, day, shown, both in RTY_SWITCH_EX if t == tag and day in at and rnd(U["market"]["equity"][at[day]]) == shown]
            n_ex += len(got)
            if got:
                exs.append(bname + " " + "、".join(f"{day} 股票合計寫 {shown:+,.1f}、都算進來約 {both:+,.1f}" for day, shown, both in got))
        cav.append(f"羅素 2000 期貨換過兩次交易所，合約代碼跟著換：{RTY_SWITCH[0]} 那一週起由芝商所（CME）換到洲際交易所（ICE），{RTY_SWITCH[1]} 那一週起又換回芝商所。"
                   "新舊合約同時掛牌的那幾個月（2008-07～09、2017-08～2018-06），每一週只算其中一邊（接點之前算舊的、接點那一週起算新的），另一邊的部位沒有算進來；"
                   "換手那一週另一邊的部位可能還很大，股票金額會偏。"
                   + (f"例（億美元）：{'；'.join(exs)}。" if exs else "")
                   + (f"其餘同時掛牌的週，沒算進來的那一邊都不到 {RTY_SWITCH_REST} 億美元。" if n_ex == len(RTY_SWITCH_EX) else ""))
    # 羅素 2000 大合約（× 500 美元）對沖基金口徑沒有算（RTY_BIG_NOTE）：資料涵蓋到 2008-03-11 那一週才寫
    if Pt["dates"] and Pt["dates"][0] <= RTY_BIG_DAY <= Pt["dates"][-1]:
        cav.append(RTY_BIG_NOTE)

    # 債券拆成「30 天聯邦基金」與「美債期貨」：聯邦基金一口 500 萬美元，常常決定債券合計的正負號
    def split(P, U):
        ff, ust = [], []
        for i in range(len(P["dates"])):
            tot = U["market"]["bond"][i]
            f = U["inst"]["ff"][i]
            ff.append(rnd(C.INST["ff"]["orient"] * f) if f is not None else None)
            ust.append(rnd(tot - (C.INST["ff"]["orient"] * f if f is not None else 0.0)) if tot is not None else None)
        return dict(ff=ff, ust=ust)
    bsplit = dict(tff=split(Pt, Ut), long=split(Pl, Ul) if Ul else None,
                  names=dict(ff="30 天聯邦基金", ust="美債期貨（2 年、5 年、10 年、Bond、Ultra Bond）"),
                  note="債券合計＝美債期貨＋30 天聯邦基金。聯邦基金期貨一口面額 500 萬美元，口數不多金額就很大，債券合計的正負號常常是它決定的；"
                       "要看對沖基金在美債期貨上的方向，請看「美債期貨」那一條。")
    i = next((k for k in range(len(Pt["dates"]) - 1, -1, -1) if Ut["market"]["bond"][k] is not None and bsplit["tff"]["ff"][k] is not None), None)
    if i is not None:
        cav.insert(1, f"債券合計裡 30 天聯邦基金的份量很大（一口面額 500 萬美元）：對沖基金口徑最新一週（{Pt['dates'][i]}）聯邦基金 {bsplit['tff']['ff'][i]:+,.1f} 億美元、"
                      f"其他美債期貨合計 {bsplit['tff']['ust'][i]:+,.1f} 億美元，加起來 {rnd(Ut['market']['bond'][i]):+,.1f} 億美元。"
                      "債券合計的正負號常常是聯邦基金決定的，不代表對沖基金在美債期貨上做多或做空；美債期貨與聯邦基金分開的數字另外附在資料裡。")
    part = dict(tff={m: sorted({d for dd in Dt["partial"][m].values() for d in dd}) for m, _ in C.MARKETS},
                long={m: sorted({d for dd in Dl["partial"][m].values() for d in dd}) for m, _ in C.MARKETS} if Dl else None)
    pw = []
    last_day = Pt["dates"][-1] if Pt.get("dates") else None
    lag = sorted(s for s in info if last_day and info[s]["last"] < last_day)
    if lag:
        pw.append("價格還沒有更新到最新一週的部位日（" + last_day + "）：" + "、".join(f"{s} 只到 {info[s]['last']}" for s in lag)
                  + "；用到這些價格的市場最新一週留空。" + "".join(f"{s}：{info[s]['tail_err']}。" for s in lag if info[s].get("tail_err")))
    meta = dict(unit=UNIT_NAME, first=first, sizes=sizes, rules=list(RULES), caveats=cav, bond_split=bsplit, partial=part,
                warnings=Ut["warn"] + ([f"（大型投機客口徑）{w}" for w in Ul["warn"]] if Ul else []) + pw,
                px_until={s: info[s]["last"] for s in sorted(info)},
                sources="合約規模：CFTC 持倉報告原始檔每一列的合約單位欄；價格：Yahoo 每日收盤（系統既有日線，加上歐元、英鎊、澳幣、瑞郎、加幣、墨西哥披索、羅素 2000 七個另外快取的序列）。")
    return dict(tff=Ut, long=Ul, meta=meta, desc=dict(tff=Dt, long=Dl))


def attach(site, usd, Pt):
    """把金額併進 site（只加鍵）：weekly.usd、long.weekly.usd、now[].usd、usd。"""
    site["weekly"]["usd"] = {m: [rnd(v) for v in usd["tff"]["market"][m]] for m, _ in C.MARKETS}
    idx = {d: i for i, d in enumerate(Pt["dates"])}
    for row in site.get("now") or []:
        i = idx.get(row.get("date"))
        row["usd"] = rnd(usd["tff"]["inst"][row["id"]][i]) if i is not None else None
    lg = site.get("long")
    if lg and usd.get("long") and lg.get("weekly"):
        lg["weekly"]["usd"] = {m: [rnd(v) for v in usd["long"]["market"][m]] for m, _ in C.MARKETS}
    site["usd"] = usd["meta"]
    return site


# ───────────────────────── 價格快取：抓取與合併（只連 Yahoo） ─────────────────────────

def _yahoo_rows(sym, start):
    from . import sources as S
    rows, _meta = S.yahoo_chart(sym, interval="1d", start=start, adjusted=False, completed_only=True)
    return [(d.isoformat() if hasattr(d, "isoformat") else str(d), float(v)) for d, v in rows]


def merge_rows(old, rows, sym, today=None):
    """新抓到的列併進舊序列（只往後加）。壞資料丟 ValueError，舊序列不動。回傳 (日期, 收盤, 新增幾天)。
    today（台北日期）給了就只收那天以前的列：台北比倫敦、紐約早，日期等於今天的那一根一定還沒收完。
    日期落在週六、週日的列不收：那不是收盤，是 Yahoo 在週末回的「最新報價」那一根（2026-12-06 週日第一次抓時 AUDUSD=X、CAD=X 各有一根 12-05）。"""
    clean = {}
    for d, v in rows:
        if _valid(v) and isinstance(d, str) and len(d) == 10 and (today is None or d < today) and C._day(d).weekday() < 5:
            clean[d] = float(v)                      # 同一天出現兩次取後面那筆
    days = sorted(clean)
    if not days:
        raise ValueError("沒有任何收盤")
    rg = PX_RANGE.get(sym)
    if rg:
        bad = sum(1 for d in days if not (rg[0] <= clean[d] <= rg[1]))
        if bad > max(1, len(days) // 100):
            raise ValueError(f"{bad}／{len(days)} 個收盤不在合理範圍 {rg[0]:g}～{rg[1]:g} 內")
    if not old or not old.get("dates"):
        if len(days) < PX_MIN_ROWS:
            raise ValueError(f"第一次抓只有 {len(days)} 個收盤（至少要 {PX_MIN_ROWS}）")
        return days, [clean[d] for d in days], len(days)
    od = dict(zip(old["dates"], old["closes"]))
    common = [d for d in days if d in od]
    if not common:
        raise ValueError("新抓到的和舊檔沒有任何重疊的日子，無法確認是同一條序列")
    off = [d for d in common if abs(clean[d] / od[d] - 1) > PX_OVERLAP_TOL]
    if off:
        raise ValueError(f"和舊檔重疊的 {len(common)} 天裡有 {len(off)} 天收盤差超過 {PX_OVERLAP_TOL:.0%}（例 {off[0]}：舊 {od[off[0]]:g}、新 {clean[off[0]]:g}）")
    last = old["dates"][-1]
    add = [d for d in days if d > last]
    return list(old["dates"]) + add, list(old["closes"]) + [clean[d] for d in add], len(add)


def update_px(cache=None, now=None, getter=None, sleep=time.sleep, clock=time.monotonic, log=print, force=False, syms=YAHOO_SYMS):
    """補價格快取：快取裡還沒有「應該已公布的最新部位日」的收盤才抓；每個代碼一次請求、彼此至少隔 PX_GAP 秒；
    被擋（401／403／429）就整批停。失敗、壞資料都不動舊檔。回傳 (送出的請求數, [錯誤訊息])。"""
    cache = pathlib.Path(cache if cache is not None else C.CACHE)
    now = now or dt.datetime.now(C.TPE)
    getter = getter or _yahoo_rows
    want = C.latest_expected(now)
    obj = C._load_json(cache / PX_FILE) or {}
    series = dict(obj.get("series") or {})
    state = C._load_json(cache / PX_STATE) or {}
    sent, errs, changed, last_t = 0, [], False, None
    for sym in syms:
        old = series.get(sym)
        last = old["dates"][-1] if old and old.get("dates") else None
        if not force and last and want and last >= want:
            continue
        tried = state.get(sym)
        if not force and tried:
            try:
                if (now - dt.datetime.fromisoformat(tried)).total_seconds() < RETRY_HOURS * 3600:
                    continue
            except ValueError:
                pass
        if last_t is not None:
            gap = clock() - last_t
            if gap < PX_GAP:
                sleep(PX_GAP - gap)
        start = (C._day(last) - dt.timedelta(days=PX_BACK_DAYS)).isoformat() if last else PX_START
        state[sym] = now.isoformat(timespec="seconds")
        _save(cache / PX_STATE, state)
        last_t = clock()
        sent += 1
        t0 = time.monotonic()
        err, n_new, stop = None, 0, False
        try:
            rows = getter(sym, start)
            dd, cc, n_new = merge_rows(old, rows, sym, today=now.date().isoformat())
            if n_new:
                series[sym] = dict(dates=dd, closes=cc, updated_at=now.isoformat(timespec="seconds"))
                changed = True
        except urllib.error.HTTPError as e:
            err = f"Yahoo 回 HTTP {e.code}"
            stop = e.code in (401, 403, 429)
        except Exception as e:  # noqa: BLE001 - 單一代碼失敗不擋其他代碼，舊檔不動
            err = repr(e)
        _logreq(cache, now, sym, start, n_new, err, time.monotonic() - t0)
        if err:
            errs.append(f"{sym}：{err}")
            log(f"[cot] 警告：{sym} 價格沒有更新（沿用舊快取）：{err}")
            if stop:
                log("[cot] Yahoo 疑似擋下請求，這次不再送")
                break
        else:
            log(f"[cot]   {sym} 新增 {n_new} 個收盤（到 {series[sym]['dates'][-1] if sym in series else '—'}）")
    if changed:
        _save(cache / PX_FILE, dict(version=1, source="Yahoo Finance 每日收盤（未還原；query1.finance.yahoo.com v8 chart）",
                                    note="只往後加、不改已存的日子；規則見 gfd/cot_usd.py", series=series))
    return sent, errs


def _save(path, obj):
    path = pathlib.Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def _logreq(cache, now, sym, start, n_new, err, secs):
    try:
        with open(pathlib.Path(cache) / "requests.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(at=now.isoformat(timespec="seconds"), url=f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&from={start}",
                                    new_rows=n_new, secs=round(secs, 2), err=err), ensure_ascii=False) + "\n")
    except OSError:
        pass


# ───────────────────────── 檢查：規模表 vs 原始檔、數量級 ─────────────────────────

def units_table(Pt, Pl):
    """兩個口徑實際用到的每一種（代碼, 合約單位欄文字）：起訖、週數、規模表的數量（None＝表裡沒有）。"""
    out = []
    for bname, P in (("對沖基金口徑", Pt), ("大型投機客口徑", Pl)):
        if not P or not P.get("dates"):
            continue
        seen = {}
        for x in C.INSTRUMENTS:
            for d, pp in zip(P["dates"], P["S"][x["id"]].get("parts") or []):
                for code, _net, units in pp or ():
                    v = seen.setdefault((x["id"], code, norm_units(units)), [d, d, 0])
                    v[1] = d
                    v[2] += 1
        for (iid, code, txt), (a, b, k) in sorted(seen.items(), key=lambda t: (C.INSTRUMENTS.index(C.INST[t[0][0]]), t[0][1], t[1][0])):
            qty = (CONTRACTS.get(code) or {}).get("units", {}).get(txt)
            out.append(dict(basis=bname, id=iid, code=code, text=txt, first=a, last=b, weeks=k, qty=qty, ok=qty is not None))
    return out


def one_now(Pt, px):
    """每個標的最新一週一口的美元值與數量級判定（對沖基金口徑）。"""
    out = []
    for x in C.INSTRUMENTS:
        parts = Pt["S"][x["id"]].get("parts") or []
        i = next((k for k in range(len(parts) - 1, -1, -1) if parts[k]), None)
        if i is None:
            out.append(dict(id=x["id"], date=None, one=None, ok=False, why="沒有部位資料"))
            continue
        code, _net, units = parts[i][0]
        one, err = one_contract(code, units, Pt["dates"][i], px)
        lo, hi = ONE_RANGE[x["id"]]
        out.append(dict(id=x["id"], date=Pt["dates"][i], code=code, units=norm_units(units), one=one, lo=lo, hi=hi,
                        ok=one is not None and lo <= one <= hi, why=None if err is None else str(err)))
    return out


def check(cache=None, raw=None, log=print):
    from . import cot_long as CL
    cache = pathlib.Path(cache if cache is not None else C.CACHE)
    rows, _ = C.extract(cache=cache)
    Pt = C.prepare(rows)
    lrows, _ = CL.extract_legacy(cache=cache)
    Pl = CL.prepare_long(lrows)
    px, info = load_px(raw, cache)
    tab = units_table(Pt, Pl)
    bad = [t for t in tab if not t["ok"]]
    log(f"合約規模表 vs CFTC 原始檔的合約單位欄：{len(tab)} 種（口徑 × 代碼 × 寫法），{len(bad)} 種對不上")
    for t in tab:
        log(f"  {'OK  ' if t['ok'] else 'FAIL'} {t['basis']} {C.INST[t['id']]['name']} {t['code']} {t['first']}～{t['last']}（{t['weeks']} 週）"
            f"「{t['text']}」→ {t['qty'] if t['qty'] is not None else '表裡沒有'}")
    odd = [t for t in tab if t["ok"] and units_number(t["text"]) != t["qty"]]
    unlisted = [t for t in odd if (t["code"], t["text"]) not in UNITS_TEXT_EXC]
    log(f"合約單位欄文字裡寫的數字 vs 表裡的數量：{len(odd)} 種不一樣，其中 {len(unlisted)} 種不在明列的例外裡")
    for t in odd:
        why = UNITS_TEXT_EXC.get((t["code"], t["text"]))
        log(f"  {'例外' if why else 'FAIL'} {t['basis']} {C.INST[t['id']]['name']} {t['code']}「{t['text']}」文字寫 {units_number(t['text'])}、表裡 {t['qty']}"
            + (f"：{why[1]}" if why else "：不在明列的例外裡"))
    ones = one_now(Pt, px)
    nb = [o for o in ones if not o["ok"]]
    log(f"最新一週一口值多少美元（數量級）：{len(ones)} 個標的，{len(nb)} 個不在合理範圍或算不出來")
    for o in ones:
        log(f"  {'OK  ' if o['ok'] else 'FAIL'} {C.INST[o['id']]['name']} {o.get('date')}：" + (f"{o['one']:,.0f} 美元" if o["one"] is not None else f"算不出來 {o['why']}")
            + (f"（合理範圍 {o['lo']:,.0f}～{o['hi']:,.0f}）" if o.get("lo") is not None else ""))
    for s in sorted(info):
        log(f"  價格 {s}：{info[s]['first']}～{info[s]['last']}（{info[s]['src']}" + (f"；{info[s]['cut']} 以前是代理價、不用" if info[s].get("cut") else "")
            + (f"；{info[s]['base_last']} 之後的 {info[s]['tail']} 天接自每天更新的日線" if info[s].get("tail") else "")
            + (f"；每天更新的日線沒有接上：{info[s]['tail_err']}" if info[s].get("tail_err") else "") + "）")
    return not bad and not nb and not unlisted


# ───────────────────────── 封閉自我測試（python3 -m gfd.cot --selftest 也會呼叫） ─────────────────────────

def _mkP(dates, parts):
    """合成的週資料：parts＝{標的 id: {日: [(代碼, 淨口數, 合約單位欄文字)]}}。"""
    S = {}
    for x in C.INSTRUMENTS:
        S[x["id"]] = dict(parts=[(parts.get(x["id"]) or {}).get(d) for d in dates])
    return dict(dates=list(dates), S=S)


def selftest(ok):
    import tempfile
    from . import cot_long as CL
    tue = ["2020-03-03", "2020-03-10", "2020-03-17"]
    U_EUR, U_JPY, U_DX = "(CONTRACTS OF EUR 125,000)", "(CONTRACTS OF JPY 12,500,000)", "(U.S. DOLLAR INDEX X $1000)"
    U_FACE1, U_FACE2, U_FF = "(CONTRACTS OF $100,000 FACE VALUE)", "(CONTRACTS OF $200,000 FACE VALUE)", "(CONTRACTS OF $5,000,000)"
    U_BU, U_NK, U_ES, U_VIX = "(CONTRACTS OF 5,000 BUSHELS)", "(NIKKEI INDEX X JPY 500)", "($50 X S&P 500 INDEX)", "($1000 X INDEX)"
    daily = lambda v, a="2020-02-24", n=30: ([(C._day(a) + dt.timedelta(days=k)).isoformat() for k in range(n) if (C._day(a) + dt.timedelta(days=k)).weekday() < 5],   # noqa: E731
                                              [v] * len([k for k in range(n) if (C._day(a) + dt.timedelta(days=k)).weekday() < 5]))
    px = {"EURUSD=X": daily(1.10), "JPY=X": daily(160.0), "DX-Y.NYB": daily(100.0), "^N225": daily(40000.0), "^GSPC": daily(3000.0),
          "^VIX": daily(20.0), "ZC=F": daily(450.0), "CHF=X": daily(0.9), "^NDX": daily(10000.0)}
    # (1) 手算例子：外匯、日經（要換匯）、債券（面額）、商品（美分報價）
    one, err = one_contract("099741", U_EUR, tue[0], px)
    ok(err is None and abs(one - 137500.0) < 1e-6, "手算｜外匯：歐元一口＝125,000 歐元 × 1.10＝137,500 美元")
    one, err = one_contract("097741", U_JPY, tue[0], px)
    ok(err is None and abs(one - 78125.0) < 1e-6, "手算｜外匯反向報價：日圓一口＝12,500,000 日圓 ÷ 160＝78,125 美元（不是乘）")
    one, err = one_contract("240743", U_NK, tue[0], px)
    ok(err is None and abs(one - 125000.0) < 1e-6, "手算｜日經（日圓計價）：40,000 × 500 日圓 ÷ 160＝125,000 美元")
    one, err = one_contract("042601", U_FACE2, tue[0], {})
    one5, _ = one_contract("045601", U_FF, tue[0], {})
    ok(err is None and one == 200000.0 and one5 == 5000000.0, "手算｜債券用面額、不需要價格：2 年期 20 萬美元、聯邦基金 500 萬美元")
    one, err = one_contract("002602", U_BU, tue[0], px)
    ok(err is None and abs(one - 22500.0) < 1e-6, "手算｜商品美分報價：玉米一口＝5,000 蒲式耳 × 450 美分 ÷ 100＝22,500 美元（不是 225 萬）")
    # (2) 市場合計、方向、四捨五入
    # 每個市場要有一半以上的標的有部位資料才算合計：多放一個淨口數 0 的標的（瑞郎、5 年美債、那斯達克）湊滿，不影響金額
    parts = dict(eur={d: [("099741", 8000, U_EUR)] for d in tue}, jpy={d: [("097741", -4000, U_JPY)] for d in tue},
                 dxy={d: [("098662", 3000, U_DX)] for d in tue}, chf={d: [("092741", 0, "(CONTRACTS OF CHF 125,000)")] for d in tue},
                 ust2={d: [("042601", -10000, U_FACE2)] for d in tue}, ust10={d: [("043602", 2500, U_FACE1)] for d in tue},
                 ust5={d: [("044601", 0, U_FACE1)] for d in tue},
                 es={d: [("13874A", 1000, U_ES)] for d in tue}, vix={d: [("1170E1", 2000, U_VIX)] for d in tue},
                 nq={d: [("209742", 0, "(NASDAQ 100 STOCK INDEX X $20)")] for d in tue})
    P = _mkP(tue, parts)
    U = compute(P, px)
    fx = 8000 * 137500.0 - 4000 * 78125.0 - 3000 * 100000.0
    ok(abs(U["market"]["fx"][0] - fx) < 1e-3 and rnd(U["market"]["fx"][0]) == 4.9,
       "外匯合計＝歐元 +11.0 億、日圓 −3.125 億、美元指數反向 −3.0 億＝4.875 億 → 4.9 億美元")
    ok(U["inst"]["dxy"][0] == 3000 * 100000.0 and U["market"]["fx"][0] < 8000 * 137500.0 - 4000 * 78125.0,
       "方向：美元指數的多單在單一標的是正的（原始方向），算進外匯合計時反過來（減掉）")
    ok(abs(U["market"]["equity"][0] - (1000 * 150000.0 - 2000 * 20000.0)) < 1e-3, "方向：VIX 期貨的多單算進股票合計時反過來")
    ok(rnd(U["market"]["bond"][0]) == -17.5 and U["market"]["bond"][0] == -10000 * 200000.0 + 2500 * 100000.0,
       "債券合計＝−10,000 口 × 20 萬 ＋ 2,500 口 × 10 萬＝−17.5 億美元（面額）")
    ok(rnd(123456789.0) == 1.2 and rnd(-4.0e6) == 0.0 and str(rnd(-4.0e6)) == "0.0" and rnd(None) is None and rnd(float("nan")) is None
       and rnd(-96.0e6) == -1.0 and rnd(1.26e8) == 1.3,
       "四捨五入到 0.1 億美元：123,456,789 → 1.2；−400 萬 → 0.0（不印 −0.0）；算不出來＝空")
    # (3) 缺價格 → 那個市場那一週留空；其他市場、其他週不受影響；沒有部位資料的標的不擋
    # 外匯 8 個標的要 4 個有部位才算合計。這裡放 5 個有部位的（多一個英鎊）：缺價格的日圓就算被濾掉，剩下 4 個仍然夠數，
    # 所以「留空」只能是因為缺價格（原因要是缺價格，不是「不到一半」）——只放 4 個的話，濾掉日圓會因為不到一半而留空，測不出湊數。
    px5 = dict(px, **{"GBPUSD=X": daily(1.30)})
    P5 = _mkP(tue, dict(parts, gbp={d: [("096742", 2000, "(CONTRACTS OF GBP 62,500)")] for d in tue}))
    fx5 = fx + 2000 * 62500 * 1.30
    U5 = compute(P5, px5)
    ok(sum(1 for k in ("eur", "jpy", "gbp", "chf", "dxy") if P5["S"][k]["parts"][0]) == 5 and abs(U5["market"]["fx"][0] - fx5) < 1e-3 and U5["mwhy"]["fx"][0] is None,
       "對照：5 個外匯標的有部位、價格都在 → 外匯合計＝五個相加（英鎊 2,000 口 × 62,500 × 1.30＝+1.625 億）")
    px2 = dict(px5)
    px2["JPY=X"] = (["2020-03-10", "2020-03-11", "2020-03-12", "2020-03-13", "2020-03-16", "2020-03-17"], [160.0] * 6)
    U2 = compute(P5, px2)
    ok(U2["market"]["fx"][0] is None and U2["mwhy"]["fx"][0] == ("px", ["jpy"]) and abs(U2["market"]["fx"][1] - fx5) < 1e-3 and U2["market"]["bond"][0] is not None
       and U2["why"]["jpy"][0] == ("px", "JPY=X") and all(U2["inst"][k][0] is not None for k in ("eur", "gbp", "chf", "dxy")),
       "缺價格：5 個有部位的外匯標的裡日圓那一週沒有匯率 → 外匯那一週整個留空，原因是缺價格（不是「不到一半」；其他 4 個算得出來也不湊數），債券與下一週照算")
    ok(U["inst"]["gbp"][0] is None and U["why"]["gbp"][0] is None and U["market"]["fx"][0] is not None,
       "沒有部位資料的標的（還沒加入）不算缺價格、不擋市場合計")
    Pn = _mkP(tue, dict(eur=parts["eur"]))
    ok(compute(Pn, px)["market"]["fx"][0] is None, "市場裡有部位資料的標的不到一半（同合成線的規則）→ 不算合計")
    # (3b) 已經在算的標的某一週沒被 CFTC 公布：份量小（上一次金額 ≤ 其他標的絕對值合計的 5%）當成 0 照樣相加，份量大或從沒算出過金額就留空；一年沒出現＝退出
    wk = [(dt.date(2020, 1, 7) + dt.timedelta(weeks=k)).isoformat() for k in range(60)]
    pxw = {k: ([(dt.date(2019, 12, 30) + dt.timedelta(days=j)).isoformat() for j in range(440)], [v[1][0]] * 440) for k, v in px.items()}
    base = dict(es={d: [("13874A", 1000, U_ES)] for d in wk}, nq={d: [("209742", 100, "(NASDAQ 100 STOCK INDEX X $20)")] for d in wk},
                nk={d: [("240743", 0, U_NK)] for d in wk})
    small = dict(base, vix={d: [("1170E1", 300, U_VIX)] for d in wk if d != wk[5]})                  # VIX 0.06 億 vs 其他 1.7 億＝3.5%
    Us = compute(_mkP(wk, small), pxw)
    ok(Us["market"]["equity"][5] == 1000 * 150000.0 + 100 * 200000.0 and Us["partial"]["equity"][5] == ["vix"] and Us["partial"]["equity"][4] == []
       and Us["market"]["equity"][4] == Us["market"]["equity"][5] - 300 * 20000.0,
       "成員那一週沒被公布、份量小（3.5% ≤ 5%）：當成 0，其他標的照樣相加，並記下「這一週少了它」")
    big = dict(base, vix={d: [("1170E1", 600, U_VIX)] for d in wk if d != wk[5]})                    # 0.12 億 vs 1.7 億＝7.1%
    Ub2 = compute(_mkP(wk, big), pxw)
    ok(Ub2["market"]["equity"][5] is None and Ub2["mwhy"]["equity"][5] == ("absent", ["vix"]) and Ub2["market"]["equity"][6] is not None,
       "成員那一週沒被公布、份量不小（7.1% > 5%）：那一週整個市場留空（不拿少了一塊的合計充數），下一週照算")
    nopx = dict(base, rty={d: [("239742", 5, "(RUSSEL 2000 INDEX X $50)")] for d in wk[:3]})         # 羅素沒有價格：前 3 週有部位、算不出金額
    Un = compute(_mkP(wk, nopx), pxw)
    ok(Un["market"]["equity"][2] is None and Un["mwhy"]["equity"][2][0] == "px" and Un["market"]["equity"][3] is None and Un["mwhy"]["equity"][3] == ("absent", ["rty"]),
       "成員從來沒算出過金額（沒有價格）又剛好那一週沒被公布：照樣留空（不會因為缺價格的標的剛好缺席就冒出孤立的一週）")
    ok(Un["market"]["equity"][54] is None and Un["market"]["equity"][55] is not None and Un["partial"]["equity"][55] == [],
       "超過一年（364 天）沒再出現的標的視為已經退出，之後不再擋")
    Uf2 = compute(_mkP(wk, small), {k: (v[0], [x * (3.0 if d > wk[10] else 1.0) for d, x in zip(v[0], v[1])]) for k, v in pxw.items()})
    ok(Uf2["market"]["equity"][:11] == Us["market"]["equity"][:11] and Uf2["partial"]["equity"][:11] == Us["partial"]["equity"][:11],
       "缺席成員的判斷只用當週以前的資料（改掉之後的價格，之前的結果不變）")
    # (4) 不用之後的價格；超過 7 天＝沒有；剛好 7 天可以
    s = (["2020-03-02", "2020-03-04", "2020-03-18"], [1.0, 2.0, 3.0])
    ok(px_asof(s, "2020-03-03") == ("2020-03-02", 1.0) and px_asof(s, "2020-03-04") == ("2020-03-04", 2.0),
       "價格對齊：部位日當天沒有收盤就用之前最近的（03-03 用 03-02 的 1.0，不是 03-04 的 2.0）")
    ok(px_asof((["2020-03-04"], [2.0]), "2020-03-03") is None, "價格對齊：只有之後的收盤＝沒有價格（不偷看）")
    ok(px_asof(s, "2020-03-11") == ("2020-03-04", 2.0) and px_asof(s, "2020-03-12") is None,
       "價格對齊：往前剛好 7 天可以、8 天就算沒有")
    ok(px_asof((["2020-03-02", "2020-03-04"], [1.0, 2.0]), "2020-03-05") is None and px_asof((["2020-03-02", "2020-03-04"], [1.0, 2.0]), "2020-03-04") == ("2020-03-04", 2.0),
       "價格對齊：價格只更新到部位日的前一天（快取還沒補到部位日）→ 當成沒有價格，不拿舊價格先頂著；補到部位日當天就可以")
    stale = dict(px, **{"EURUSD=X": ([d for d in px["EURUSD=X"][0] if d < tue[2]], [1.10] * len([d for d in px["EURUSD=X"][0] if d < tue[2]]))})
    Ust = compute(P, stale)
    ok(Ust["market"]["fx"][2] is None and Ust["market"]["fx"][1] == U["market"]["fx"][1] and Ust["why"]["eur"][2] == ("px", "EURUSD=X")
       and "還沒有更新到部位日" in _why_text(("px", "EURUSD=X"), dict({"EURUSD=X": dict(first="2020-02-24", last="2020-03-16", cut=None)}), tue[2]),
       "價格快取落後：歐元匯率只到最新部位日的前一天 → 最新一週外匯留空（之前的週不受影響），原因寫「還沒有更新到部位日」")
    fut = {k: (list(v[0]), [x * (9.0 if d > tue[1] else 1.0) for d, x in zip(v[0], v[1])]) for k, v in px.items()}
    Uf = compute(P, fut)
    ok(all(Uf["market"][m][:2] == U["market"][m][:2] for m, _ in C.MARKETS) and Uf["market"]["fx"][2] != U["market"]["fx"][2],
       "偷看檢查：把某個部位日之後的價格全部改掉，那天以前的金額一位元都不變（之後的會變）")
    # (5) 守門：沒看過的合約單位寫法、單位和代碼不合、價格不在合理範圍、代理段不用
    Pb = _mkP(tue, dict(parts, eur={tue[0]: [("099741", 8000, "(CONTRACTS OF EUR 250,000)")], tue[1]: parts["eur"][tue[1]], tue[2]: parts["eur"][tue[2]]}))
    Ub = compute(Pb, px)
    ok(Ub["market"]["fx"][0] is None and Ub["market"]["fx"][1] is not None and Ub["warn"] and "250,000" in Ub["warn"][0],
       "合約單位欄出現沒看過的寫法（CFTC 改了規模）→ 那一週留空並記警告，不沿用舊規模")
    ok(one_contract("099741", U_JPY, tue[0], px)[0] is None and one_contract("002602", "(CONTRACTS OF 100 TROY OUNCES)", tue[0], px)[0] is None,
       "合約單位欄的文字是別的合約的（歐元代碼配日圓的規模、玉米配黃金）→ 不認")
    bad_px = dict(px)
    bad_px["ZC=F"] = daily(4.5)
    ok(one_contract("002602", U_BU, tue[0], bad_px) == (None, ("px", "ZC=F")), "數量級守門：玉米價格 4.5（被當成美元／蒲式耳）不在 100～1,500 美分內 → 當成沒有價格")
    ok(all(lo <= hi for lo, hi in PX_RANGE.values()) and set(PX_RANGE) == set(YAHOO_SYMS) | set(CASCADE_SYMS) == set(PX_TEXT)
       and all(s in PX_RANGE for c in CONTRACTS.values() for s in c["mul"] + c["div"]), "每個用到的價格都有合理範圍與白話說明")
    one, err = one_contract("094741", "(CONTRACTS OF 125,000 DEUTSCHE MARKS)", "1998-06-02", px)
    ok(one is None and err == ("noprice", "094741"), "德國馬克（1998 年底以前的歐元欄）沒有匯率 → 算不出來")
    # (6) 大型投機客口徑：大合約與迷你合約各用各的規模；1997-10-28 的人工修正
    pxs = {"^GSPC": (["1997-10-21", "1997-10-28", "1997-11-04"], [970.0, 920.0, 940.0])}
    one_a, _ = one_contract("138741", "(S&P 500 INDEX X $500.00)", "1997-10-21", pxs)
    one_b, _ = one_contract("138741", "(S&P 500 INDEX X $250.00)", "1997-10-28", pxs)
    one_c, _ = one_contract("138741", "(S&P 500 INDEX X $250.00)", "1997-11-04", pxs)
    ok(one_a == 500 * 970.0 and one_b == 500 * 920.0 and one_c == 250 * 940.0,
       "S&P 500 大合約：照那一列的合約單位欄（500 → 250 美元）；1997-10-28 那一列提早寫成 250，人工修正回 500")
    Pl = _mkP(["1997-11-04"], dict(es={"1997-11-04": [("138741", -100, "(S&P 500 INDEX X $250.00)"), ("13874A", 300, U_ES)]},
                                   nq={"1997-11-04": [("209741", 0, "(NASDAQ 100 INDEX X $100)")]},
                                   nk={"1997-11-04": [("240741", 10, "(NIKKEI INDEX X $5.00)")]}))
    Ul = compute(Pl, dict(pxs, **{"^NDX": (["1997-11-04"], [1000.0]), "^N225": (["1997-11-04"], [16000.0])}))
    ok(Ul["inst"]["es"][0] == -100 * 250 * 940.0 + 300 * 50 * 940.0 and Ul["inst"]["nk"][0] == 10 * 5 * 16000.0,
       "大型投機客口徑：大合約 −100 口 × 250 ＋ E-mini 300 口 × 50，各用各的規模相加；美元計價的日經不必換匯")
    # (6b) 整條路：假的舊格式 zip（同一週大合約＋迷你合約）→ parse_legacy_zip → prepare_long → 金額 → 併進網站資料。
    # prepare_long 算淨部位占比時大合約乘權重 5（換成迷你合約的口數）；金額不能用那個權重，要各自的淨口數 × 各自的規模（大合約再乘 5 會多算 5 倍）。
    day6 = "2005-03-01"
    u6 = {"138741": "(S&P 500 INDEX X  $250.00)", "13874A": "($50 X S&P 500 INDEX)", "209741": "(NASDAQ 100 INDEX X $100)",
          "209742": "(NASDAQ 100 STOCK INDEX X $20)", "239741": "(RUSSEL 2000 INDEX X $500)", "239742": "(RUSSEL 2000 INDEX X $100)"}
    z6 = CL._fake_legacy_zip([("138741", day6, 600000, 40000, 50000), ("13874A", day6, 900000, 130000, 100000),       # S&P：大 −10,000 口、迷你 +30,000 口
                              ("209741", day6, 80000, 9000, 5000), ("209742", day6, 300000, 20000, 27000),             # 那斯達克：大 +4,000、迷你 −7,000
                              ("239741", day6, 30000, 3000, 2000), ("239742", day6, 400000, 12500, 10000)],            # 羅素：大 +1,000、迷你 +2,500
                             units=u6)
    R6 = CL.parse_legacy_zip(z6)
    P6 = CL.prepare_long(R6)
    px6 = {"^GSPC": (["2005-02-28", day6], [1190.0, 1200.0]), "^NDX": (["2005-02-28", day6], [1490.0, 1500.0]), "^RUT": (["2005-02-28", day6], [590.0, 600.0])}
    U6 = compute(P6, px6)
    want6 = dict(es=-10000 * 250 * 1200.0 + 30000 * 50 * 1200.0, nq=4000 * 100 * 1500.0 - 7000 * 20 * 1500.0, rty=1000 * 500 * 600.0 + 2500 * 100 * 600.0)
    ok(P6["dates"] == [day6] and R6[("138741", day6)]["units"] == "(S&P 500 INDEX X $250.00)" and P6["S"]["es"]["net"][0] == 5 * -10000 + 30000
       and P6["S"]["es"]["parts"][0] == [("138741", -10000, "(S&P 500 INDEX X $250.00)"), ("13874A", 30000, "($50 X S&P 500 INDEX)")],
       "整條路（假的舊格式 zip）：讀得到合約單位欄；淨部位占比那邊大合約照舊乘 5（−10,000 × 5 ＋ 30,000＝−20,000），留給金額用的是每個合約自己的淨口數（沒有乘 5）")
    ok(all(U6["inst"][k][0] == want6[k] for k in want6) and rnd(U6["inst"]["es"][0]) == -12.0 and rnd(U6["inst"]["nq"][0]) == 3.9 and rnd(U6["inst"]["rty"][0]) == 4.5,
       "整條路：金額＝各自淨口數 × 各自規模——S&P 500（−10,000 × 250 ＋ 30,000 × 50）× 1,200＝−12.0 億（大合約誤乘權重 5 會變成 −132.0 億）；"
       f"那斯達克 +3.9 億、羅素 +4.5 億（算出 {[rnd(U6['inst'][k][0]) for k in want6]}）")
    s6 = dict(weekly=dict(dates=tue, comp={}, pos={}), now=[], long=dict(weekly=dict(dates=P6["dates"])))
    attach(s6, build_usd(P, P6, px=dict(px, **px6), info={}), P)
    ok(U6["market"]["equity"][0] == sum(want6.values()) and s6["long"]["weekly"]["usd"]["equity"] == [-3.6] and s6["long"]["weekly"]["usd"]["bond"] == [None],
       "整條路：大型投機客口徑的股票合計＝−12.0 ＋ 3.9 ＋ 4.5＝−3.6 億美元，一路寫進網站資料")
    # (6c) 規模表每一筆：合約單位欄文字裡寫的數字＝表裡的數量（表打錯字抓得到）；不一樣的只准是明列的例外
    exc = {k: v[0] for k, v in UNITS_TEXT_EXC.items()}
    diff = {(code, txt): (units_number(txt), q) for code, c in CONTRACTS.items() for txt, q in c["units"].items() if units_number(txt) != q}
    n_units = sum(len(c["units"]) for c in CONTRACTS.values())
    ok({k: v[0] for k, v in diff.items()} == exc and all(CONTRACTS[c]["units"][t] != n for (c, t), n in exc.items()) and n_units >= 50,
       f"規模表 {n_units} 筆（代碼 × 寫法）：合約單位欄文字裡的數字＝表裡的數量；例外只有明列的 {len(exc)} 筆（VIX 舊寫法「$100 X VBI」＝VIX × 1,000 美元）"
       + (f"：對不上 {sorted(diff.items())}" if {k: v[0] for k, v in diff.items()} != exc else ""))
    ok(units_number("(S&P 500 INDEX X $250.00)") == 250 and units_number("($50 X S&P 500 INDEX)") == 50 and units_number("( NASDAQ 100 STOCK INDEX X $20)") == 20
       and units_number("(RUSSELL 2000 IND X $100.00)") == 100 and units_number("(CONTRACTS OF JPY 12,500,000)") == 12500000
       and units_number("(THOUSAND BUSHELS)") == 1000 and units_number("(NIKKEI INDEX X $5.00)") == 5 and units_number("(CONTRACTS)") is None
       and units_number("(CONTRACTS OF 100 X 5,000 BUSHELS)") is None,
       "從合約單位欄文字抽數量：指數名稱裡的數字（S&P 500、NASDAQ 100、RUSSELL 2000）不算、THOUSAND＝1000；沒有數字或不只一個數字＝看不懂（不猜）")
    def zh(q):
        if q >= 62500:
            w = q / 10000
            return (f"{int(w):,} 萬" if w == int(w) else f"{w:g} 萬")
        return f"{q:,}"
    miss = [(x["id"], q) for x in C.INSTRUMENTS for c, _, _ in x["legs"] for q in set(CONTRACTS[c]["units"].values())
            if zh(q) not in SIZE_TEXT[x["id"]] and (x["id"], q) != ("mxn", 1000000)]
    ok(not miss and set(SIZE_TEXT) == set(C.INST) == set(ONE_RANGE) and all(c in CONTRACTS for x in C.INSTRUMENTS for c, _, _ in x["legs"])
       and all(c in CONTRACTS for c in CL.LEG_CODES),
       f"白話規模（網頁上那句）寫到規模表裡每一個數量，27 個標的與兩個口徑用到的每個合約代碼都在規模表裡{'：缺 ' + str(miss) if miss else ''}")
    # (7) 價格快取：離線不抓、失敗與壞資料不動舊檔、只往後加、請求間隔、問過不再問
    with tempfile.TemporaryDirectory(prefix="cot_usd_selftest_") as td:
        cache = pathlib.Path(td)
        now = dt.datetime(2026, 11, 21, 9, 0, tzinfo=C.TPE)                 # 應公布的最新部位日＝2026-11-17
        hist = [((dt.date(2025, 1, 1) + dt.timedelta(days=k)).isoformat(), 1.10) for k in range(700)
                if (dt.date(2025, 1, 1) + dt.timedelta(days=k)).isoformat() <= "2026-11-10" and (dt.date(2025, 1, 1) + dt.timedelta(days=k)).weekday() < 5]
        calls, clock, slept = [], [0.0], []

        def sleep(sec):
            slept.append(sec)
            clock[0] += sec

        def g_ok(sym, start):
            calls.append((sym, start, clock[0]))
            clock[0] += 0.2
            return [(d, v) for d, v in hist if d >= start]
        n, errs = update_px(cache=cache, now=now, getter=g_ok, sleep=sleep, clock=lambda: clock[0], log=lambda *a: None, syms=("EURUSD=X", "GBPUSD=X"))
        ok(n == 2 and not errs and calls[0][1] == PX_START and calls[1][2] - calls[0][2] >= PX_GAP - 1e-9,
           f"價格快取：第一次從 {PX_START} 抓、每個代碼一次請求、兩次請求至少隔 {PX_GAP} 秒")
        first = (cache / PX_FILE).read_text(encoding="utf-8")
        n, errs = update_px(cache=cache, now=now + dt.timedelta(hours=1), getter=g_ok, sleep=sleep, clock=lambda: clock[0], log=lambda *a: None, syms=("EURUSD=X", "GBPUSD=X"))
        ok(n == 0, f"價格快取：{RETRY_HOURS} 小時內問過就不再問（還沒有新的收盤也不重打）")
        later = now + dt.timedelta(hours=RETRY_HOURS + 1)

        def g_fail(sym, start):
            raise RuntimeError("連不上")
        n, errs = update_px(cache=cache, now=later, getter=g_fail, sleep=sleep, clock=lambda: clock[0], log=lambda *a: None, syms=("EURUSD=X",))
        ok(n == 1 and errs and (cache / PX_FILE).read_text(encoding="utf-8") == first, "價格快取：抓失敗 → 舊檔一個位元都不動、回報錯誤")

        def g_bad(sym, start):
            return [(d, v * 1.5) for d, v in hist if d >= start] + [("2026-11-17", 1.65)]
        n, errs = update_px(cache=cache, now=later, getter=g_bad, sleep=sleep, clock=lambda: clock[0], log=lambda *a: None, syms=("EURUSD=X",), force=True)
        ok(errs and "重疊" in errs[0] and (cache / PX_FILE).read_text(encoding="utf-8") == first, "價格快取：新資料和舊檔重疊的日子對不上（壞資料）→ 整批不收、舊檔不動")

        def g_blocked(sym, start):
            calls.append((sym, "blocked"))
            raise urllib.error.HTTPError("u", 429, "Too Many", None, None)
        k0 = len(calls)
        n, errs = update_px(cache=cache, now=later, getter=g_blocked, sleep=sleep, clock=lambda: clock[0], log=lambda *a: None, syms=("EURUSD=X", "GBPUSD=X"), force=True)
        ok(n == 1 and len(calls) == k0 + 1, "價格快取：Yahoo 回 429 → 整批停下，不再打下一個代碼")

        def g_new(sym, start):
            return [(d, v) for d, v in hist if d >= start] + [("2026-11-10", 9.9), ("2026-11-16", 1.11), ("2026-11-17", 1.12)]
        try:
            merge_rows(dict(dates=[d for d, _ in hist], closes=[v for _, v in hist]), g_new("EURUSD=X", "2026-11-01"), "EURUSD=X")
            ok(False, "價格快取：重疊的那天被改掉要被擋")
        except ValueError:
            ok(True, "價格快取：重疊的那天（已存的日子）數字不一樣 → 擋下")

        def g_app(sym, start):
            return [(d, v) for d, v in hist if d >= start] + [("2026-11-16", 1.11), ("2026-11-17", 1.12)]
        n, errs = update_px(cache=cache, now=later, getter=g_app, sleep=sleep, clock=lambda: clock[0], log=lambda *a: None, syms=("EURUSD=X",), force=True)
        got = json.loads((cache / PX_FILE).read_text(encoding="utf-8"))["series"]["EURUSD=X"]
        ok(not errs and got["dates"][-2:] == ["2026-11-16", "2026-11-17"] and got["closes"][-1] == 1.12 and got["dates"][:len(hist)] == [d for d, _ in hist],
           "價格快取：只往後加新的日子，已存的日子不動")
        n, errs = update_px(cache=cache, now=later + dt.timedelta(days=2), getter=g_fail, sleep=sleep, clock=lambda: clock[0], log=lambda *a: None, syms=("EURUSD=X",))
        ok(n == 0, "價格快取：已經有最新部位日的收盤就不抓")
        try:
            merge_rows(None, hist[:100], "EURUSD=X")
            ok(False, "第一次抓太少要擋")
        except ValueError:
            ok(True, f"價格快取：第一次抓不到 {PX_MIN_ROWS} 個收盤 → 不收")
        # 載入：代理段不用、這支自己的快取讀得到
        (cache / "daily_cascade.json").write_text(json.dumps(dict(series={"GC=F": dict(dates=["2000-08-28", "2000-08-29", "2000-08-30", "2000-08-31"],
                                                                                         closes=[270.0, 271.0, 272.0, None], proxy=dict(until="2000-08-29"))})), encoding="utf-8")
        pxl, info = load_px(raw=cache, cache=cache)
        ok(pxl["GC=F"][0] == ["2000-08-30"] and info["GC=F"]["cut"] == "2000-08-29" and pxl["EURUSD=X"][0][-1] == "2026-11-17",
           "載入價格：系統日線的代理段（接上去的現貨價）不拿來算金額、沒有收盤的日子丟掉；自己的快取照讀")
        ok(info["GC=F"]["tail"] == 0 and "找不到" in info["GC=F"]["tail_err"], "載入價格：沒有每天更新的日線檔 → 只用長歷史，並記下原因")
        # 長歷史（一週重抓一次）最後一天之後，用每天更新的日線接上
        ep = dt.date(1970, 1, 1)
        long_d = [(dt.date(2026, 10, 1) + dt.timedelta(days=k)).isoformat() for k in range(61) if (dt.date(2026, 10, 1) + dt.timedelta(days=k)).weekday() < 5]   # 到 2026-11-30（週一）
        det_d = long_d[-20:] + ["2026-12-01", "2026-12-02", "2026-12-05"]                                  # 12-05 是週六

        def write_px(det_vals, src="Yahoo Finance CL=F", long_vals=None):
            (cache / "daily_cascade.json").write_text(json.dumps(dict(series={"CL=F": dict(dates=long_d, closes=long_vals or [80.0] * len(long_d), proxy=None)})), encoding="utf-8")
            (cache / "detail.json").write_text(json.dumps(dict(items={"c_wti": dict(src=src, d=[[(dt.date.fromisoformat(d) - ep).days for d in det_d], det_vals])})), encoding="utf-8")
            return load_px(raw=cache, cache=cache)
        pxt, it = write_px([80.004] * 20 + [86.41, 86.99, 99.0])
        ok(pxt["CL=F"][0][-3:] == ["2026-11-30", "2026-12-01", "2026-12-02"] and pxt["CL=F"][1][-3:] == [80.0, 86.41, 86.99] and it["CL=F"]["tail"] == 2
           and it["CL=F"]["base_last"] == "2026-11-30" and it["CL=F"]["last"] == "2026-12-02" and len(pxt["CL=F"][0]) == len(long_d) + 2
           and px_asof(pxt["CL=F"], "2026-12-01", "CL=F") == ("2026-12-01", 86.41),
           "載入價格：長歷史只到週一、每天更新的日線有週二 → 接在後面（長歷史已有的日子不動、週六的列不收），最新部位日用週二的收盤而不是週一的")
        pxt, it = write_px([80.004] * 19 + [81.0, 86.41, 86.99, 99.0])
        ok(pxt["CL=F"][0][-1] == "2026-11-30" and it["CL=F"]["tail"] == 0 and "對不上" in it["CL=F"]["tail_err"] and px_asof(pxt["CL=F"], "2026-12-01", "CL=F") is None,
           "載入價格：兩份日線重疊的日子差超過 0.1%（不是同一條序列）→ 不接，最新部位日當成沒有價格")
        pxt, it = write_px([80.004] * 20 + [86.41, 86.99, 99.0], src="Yahoo Finance BZ=F")
        ok(pxt["CL=F"][0][-1] == "2026-11-30" and "不是同一個代碼" in it["CL=F"]["tail_err"], "載入價格：每天更新的日線來源不是同一個 Yahoo 代碼 → 不接")
        det_keep, det_d = det_d, ["2026-11-27", "2026-11-30", "2026-12-01"]
        pxt, it = write_px([80.0, 80.0, 86.41])
        ok(pxt["CL=F"][0][-1] == "2026-11-30" and "重疊" in it["CL=F"]["tail_err"], f"載入價格：兩份日線重疊不到 {TAIL_MIN} 天，無法確認是同一條 → 不接")
        det_d = det_keep
        (cache / "detail.json").unlink()
        (cache / PX_FILE).write_text(json.dumps(dict(series={"EURUSD=X": dict(dates=["2008-01-07", "2008-01-08", "2008-01-09", "2008-08-08"],
                                                                               closes=[1.4683, 1.5571, 1.4664, 1.5049])})), encoding="utf-8")
        pxb, _ = load_px(raw=cache, cache=cache)
        ok(px_asof(pxb["EURUSD=X"], "2008-01-08", "EURUSD=X") == ("2008-01-07", 1.4683) and px_asof(pxb["EURUSD=X"], "2008-08-08", "EURUSD=X") == ("2008-08-08", 1.5049)
           and len(PX_BAD) == 22, "已知壞值：Yahoo 歐元 2008-01-08（1.5571，其實是 8 月 1 日的收盤）不用，改用前一個交易日的 1.4683；2008-08-08 本身照用")
        got2 = merge_rows(None, [((dt.date(2025, 1, 1) + dt.timedelta(days=k)).isoformat(), 1.1) for k in range(400)], "EURUSD=X", today="2025-12-31")
        ok(got2[0][-1] == "2025-12-30", "價格快取：日期等於今天（台北）或更晚的那一根還沒收完，不存")
        ok(all(C._day(d).weekday() < 5 for d in got2[0]) and len(got2[0]) == sum(1 for k in range(364) if (dt.date(2025, 1, 1) + dt.timedelta(days=k)).weekday() < 5),
           "價格快取：日期落在週六、週日的列不是收盤（Yahoo 週末回的最新報價），不存")
    # (8) 併進網站資料：只加鍵
    site = dict(weekly=dict(dates=tue, comp={}, pos={}), now=[dict(id="eur", date=tue[2], net=8000), dict(id="dxy", date=tue[2], net=3000),
                                                               dict(id="gbp", date=tue[2], net=None)],
                long=dict(weekly=dict(dates=tue)))
    before = json.dumps(site, ensure_ascii=False, sort_keys=True)
    B = build_usd(P, P, px=px, info={k: dict(src="x", first=v[0][0], last=v[0][-1], cut=None) for k, v in px.items()})
    attach(site, B, P)
    stripped = json.loads(json.dumps(site))
    stripped.pop("usd")
    stripped["weekly"].pop("usd")
    stripped["long"]["weekly"].pop("usd")
    for row in stripped["now"]:
        row.pop("usd")
    ok(json.dumps(stripped, ensure_ascii=False, sort_keys=True) == before, "併進網站資料只加鍵（金額鍵拿掉後和原本逐字相同）")
    ok(site["weekly"]["usd"]["fx"] == [4.9, 4.9, 4.9] and site["now"][0]["usd"] == 11.0 and site["now"][1]["usd"] == 3.0 and site["now"][2]["usd"] is None
       and site["usd"]["unit"] == "億美元" and site["usd"]["first"]["tff"]["fx"] == tue[0] and site["usd"]["first"]["tff"]["commodity"] is None
       and len(site["weekly"]["usd"]["bond"]) == len(tue),
       "網站資料：每週金額和日期等長、單位億美元、各市場第一週、標的熱度表每列的金額（原始方向）")
    sz = {s["id"]: s for s in site["usd"]["sizes"]}
    ok(len(sz) == len(C.INSTRUMENTS) and sz["ust2"]["kind"] == "face" and sz["eur"]["kind"] == "price" and "EURUSD=X" in sz["eur"]["price_text"]
       and sz["eur"]["first_tff"] == tue[0] and any(U_EUR in t for t in sz["eur"]["source"]) and "面額" in sz["ust2"]["price_text"],
       "規模表：27 個標的各一列，債券標「面額」、其他寫用哪個價格從哪天起，並附原始檔合約單位欄的出處")
    Bs = build_usd(P, None, px=stale, info={k: dict(src="x", first=v[0][0], last=v[0][-1], cut=None, tail_err="對不上") for k, v in stale.items()})
    ok(any("EURUSD=X 只到 2020-03-16" in w and "最新一週留空" in w for w in Bs["meta"]["warnings"]) and not site["usd"]["warnings"],
       "價格落後時記一條警告（哪個價格只到哪天、最新一週留空）；價格都到齊時沒有警告")
    bs = site["usd"]["bond_split"]["tff"]
    ok(bs["ff"] == [None] * 3 and bs["ust"] == site["weekly"]["usd"]["bond"] and site["usd"]["partial"]["tff"]["equity"] == [],
       "債券另附「聯邦基金／其他美債期貨」兩條：沒有聯邦基金部位時美債期貨＝債券合計")
    cav = "".join(site["usd"]["caveats"])
    ok(all(w in cav for w in ("面額", "不適合拿四個市場互比大小", "名目曝險", "保證金", "VIX", "第一週")) and "500 萬美元" in cav,
       "會改變讀法的限制都在：債券是面額且一口面額大、不能四個市場互比、名目曝險不是保證金也不是流量、代理價格、各市場第一週")
    ok("外匯現貨匯率各幣別起點不同（歐元／日圓／瑞郎 2020-02 起）" in cav and "美元指數 2020-02" not in cav and "2003 年底" not in cav,
       "限制：外匯現貨匯率從哪個月起有，照價格實際的第一個收盤逐幣別寫（同一個月的併在一起；美元指數不是現貨匯率，不列）")
    # 羅素 2000 換交易所那句：資料涵蓋接點才寫；例子只在算出來的股票合計和核對時的數字一樣時才舉（不會寫出和網站對不上的數字）
    wk17 = ["2017-09-05", "2017-09-12", "2017-09-19"]
    px17 = {"^GSPC": daily(3000.0, "2017-08-28"), "^NDX": daily(10000.0, "2017-08-28"), "^VIX": daily(20.0, "2017-08-28")}

    def rty_cav(es_net):
        Pr = _mkP(wk17, dict(es={d: [("13874A", es_net, U_ES)] for d in wk17}, nq={d: [("209742", 0, "(NASDAQ 100 STOCK INDEX X $20)")] for d in wk17},
                             vix={d: [("1170E1", 0, U_VIX)] for d in wk17}))
        return [t for t in build_usd(Pr, None, px=px17, info={})["meta"]["caveats"] if "羅素 2000 期貨換過" in t]
    c_hit, c_miss = rty_cav(-80600), rty_cav(-80000)                              # −80,600 口 × 50 × 3,000＝−120.9 億（和核對時的數字相同）；−80,000 口＝−120.0 億
    t_hit, t_miss = "".join(c_hit), "".join(c_miss)
    ok("羅素 2000 期貨換過" not in cav and len(c_hit) == 1 and len(c_miss) == 1 and all("2008-09-16" in t and "2017-09-12" in t and "只算其中一邊" in t for t in c_hit + c_miss),
       "限制：羅素 2000 換交易所（2008-09-16、2017-09-12）那一句，資料涵蓋到接點才寫（只有 2020 年的資料不寫）")
    ok("對沖基金口徑 2017-09-12 股票合計寫 -120.9、都算進來約 -166.5" in t_hit and t_miss and "例（億美元）" not in t_miss and "-166.5" not in t_miss
       and "其餘同時掛牌的週" not in t_hit and "-71.6" not in t_hit,
       "限制：羅素那一句的例子只在算出來的股票合計等於核對時的數字（−120.9）才舉；對不上（−120.0）就不舉，也不寫「其餘都不到 12 億」")
    txt = "".join(site["usd"]["rules"] + site["usd"]["caveats"] + [s["size_text"] + s["price_text"] + "".join(s["source"]) for s in site["usd"]["sizes"]])
    ok(not any(w in txt for w in ("weekly", "first_tff", "parts", "orient", "npct", "prepare", "site.", "usd")), "說明文字裡沒有程式欄位名")


def _main_selftest():
    fails = []

    def ok(cond, msg):
        print(("  OK   " if cond else "  FAIL ") + msg)
        if not cond:
            fails.append(msg)
    selftest(ok)
    print("SELFTEST " + ("PASSED" if not fails else f"FAILED（{len(fails)}）"))
    return not fails


def main(argv=None):
    import os
    ap = argparse.ArgumentParser(description="熱錢部位換算成金額（億美元）")
    ap.add_argument("--fetch", action="store_true", help="只抓／補 Yahoo 價格快取（7 個代碼；不連 CFTC）")
    ap.add_argument("--force", action="store_true", help="和 --fetch 一起用：不管問過沒有都重抓")
    ap.add_argument("--check", action="store_true", help="規模表 vs 原始檔合約單位欄、數量級（只讀快取）")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        os.environ[C.SEAL_ENV] = "1"
        return 0 if _main_selftest() else 1
    if a.check:
        return 0 if check() else 1
    if a.fetch:
        if os.environ.get(C.OFFLINE_ENV) or os.environ.get(C.SEAL_ENV):
            print(f"[cot] 離線（{C.OFFLINE_ENV}）：不抓價格")
            return 2
        n, errs = update_px(force=a.force)
        print(f"[cot] 價格快取：送出 {n} 次 Yahoo 請求" + (f"，{len(errs)} 個失敗" if errs else ""))
        return 1 if errs else 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
