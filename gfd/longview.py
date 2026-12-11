"""時間軸分頁（2026-12-04 規格 U；2026-12-05 規格 V 把②改成以「一段下跌」為單位）：四大市場 1990 年起的月資料、
1980 年起全球股市每一段下跌的「蒸發市值」排序、台股 1990 年至今四列。

不動既有分析的任何數字：這個模組自己取資料、自己存。
  原始快取  data/raw/longview/           來源回應逐字保存（meta.json 記網址、抓取時間、雜湊）；證交所 2016 年以前的回補放在 twse/ 底下
  產出      data/longview/site.json      build 放成延後載入鍵 longview（公開版 docs/data/longview.json）
analysis.run 呼叫 build()：失敗只記警告、記進 SOFT_FAILS（步驟名 longview），網頁沿用上一次的 site.json。
GFD_LONGVIEW_OFFLINE=1 時完全不連網，只用快取。

三段內容
  ① 四大市場（1990-01 起到最新完整月，月資料）：股市＝S&P 500、台灣加權、那斯達克 100（加線）（data/raw/daily_cascade.json 取月底；
     2026-12-10 會議：只留美股與台股，日經、恆生、全球股市不畫）；債市＝美國 10 年、3 個月（daily_cascade 月底）、美國 2 年（美國財政部
     每日殖利率曲線，每月最後一個有值的日子；10 年期另外和財政部的值逐月交叉核對）；日本 10 年不放；
     匯市＝美元指數（daily_cascade 月底）、美元兌日圓／新台幣／歐元（央行 BP01M01 月平均）；商品＝布蘭特原油、黃金、銅（世界銀行 Pink Sheet 月均價）。
     月底值＝該月最後一個有收盤的交易日；還沒走完的月份不輸出。
  ② 重大事件（1980 起）：排名的單位是「段」——全球股市（MSCI World 與 MSCI ACWI 接起來的一條線）收盤從高點跌 10% 以上的一段，
     由規則算出（常數在下面，規則文字由常數產生）：高點、谷底、收回日、回升途中再跌的巢狀段；
     蒸發市值＝高點全球市值（世界銀行全球上市公司總市值前一年年底 × 指數比例）× 跌幅；占全球 GDP＝蒸發市值 ÷ 前一年全球 GDP。
     依占全球 GDP 排名、每週討論一段（2026-12-10 會議：蒸發市值含借來的錢、偏向近年，不用它排名；orders 仍有蒸發市值、跌幅、日期三種排法）。
     事件庫 settings/knowledge/events.toml（唯讀）＋補充檔 settings/knowledge/long_events.toml 的事件歸入所在的那一段（高點前 30 天～谷底）；
     不在任何一段裡的事件另外列表、不排名。段名是人工命名（補充檔的 [[episode]]），數字都由規則算。
     每個事件自己「從事件日起算」的兩個窗（60 日內、到谷底）照舊保留在事件明細裡。
  ③ 台股（1990-01 起，月資料）：加權指數月底、外資買賣超月合計（證交所 BFI82U：2004-04～2015-12 用月報表，2016 起用逐日加總）、
     美元兌新台幣月平均（央行）、融資餘額兩條線（央行統計 1990 起、證交所上市 2001 起，不拼接）。
     外資 1991～2003 年另有年度估計（settings/knowledge/tw_foreign_annual.toml：證交所年報的交易比重 × 成交金額換算，不是官方金額；和月資料分開）。

對外連線（都用一般瀏覽器 User-Agent，不帶任何個人或專案資訊）：Yahoo（2 個代碼，各一次請求、失敗不重試）、世界銀行 API、
台灣央行 cpx、世界銀行 Pink Sheet、美國財政部（每年一個檔：每天只重抓今年，1 月上旬也重抓去年；過去的年份只有檔案不在或壞掉才抓）。證交所只在手動 --backfill 時連，而且只經由 gfd/twmarket.py 的 Fetcher
（兩次請求至少隔 3.2 秒、遇 403／429／非 JSON 立刻停並寫 data/raw/twmarket/blocked.json、07:20–07:40 與 18:20–18:40 暫停）。

python3 -m gfd.longview --build            只重算這個模組（會連網更新過期的快取；GFD_LONGVIEW_OFFLINE=1 就不連）
python3 -m gfd.longview --selftest         封閉自我測試（合成資料、暫存目錄、不連網）
python3 -m gfd.longview --check ep2009-03  印出這一段（或事件代碼，例 crash87）每一步的原始數字（給人手算核對）
python3 -m gfd.longview --md [--top N]     給研究團隊貼的 Markdown 排名表（各段依占全球 GDP；預設前 15 名；--top 0＝全部）
python3 -m gfd.longview --import-ust-seed  一次性：把 data/raw/longview/ust_seed/yYYYY.csv 匯入成財政部年檔快取 ust_YYYY.csv（不連網）
python3 -m gfd.longview --plan             證交所回補還要幾次請求（不連網）
python3 -m gfd.longview --backfill         證交所回補（手動；可中斷續抓；被封鎖就停，不重試）
"""
import argparse
import bisect
import datetime as dt
import hashlib
import json
import math
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
CACHE = RAW / "longview"
OUT_DIR = ROOT / "data" / "longview"
KNOW = ROOT / "settings" / "knowledge"
EVENTS_TOML = KNOW / "long_events.toml"
SCHEDULE_TOML = KNOW / "long_schedule.toml"
ANNUAL_TOML = KNOW / "tw_foreign_annual.toml"
UA = "Mozilla/5.0 (X11; Linux x86_64)"      # 一般瀏覽器短字串：不帶專案名稱或任何人的聯絡資訊
OFFLINE_ENV = "GFD_LONGVIEW_OFFLINE"       # 設成 1 就完全不連網（空字串或 0＝沒有設）
SEAL_ENV = "GFD_SELFTEST_SEALED"           # 自我測試封閉中（別的模組的自我測試會設；子行程也繼承）：一律不連網
TPE = dt.timezone(dt.timedelta(hours=8))

# ───────────────────────── 規則常數（規則文字由這些常數產生，不另外手打） ─────────────────────────
START_MONTH = "1990-01"       # ①③ 月資料起點
EVENT_SINCE = "1980-01-01"    # ② 事件起點
WIN = 60                      # 「60 日內」：事件日起幾個交易日
CAP = 756                     # 「到谷底」最多看幾個交易日（約 3 年）
SPLICE_YEAR = 1988            # 接起來的一條線：這一年最後一個收盤（含）以前用 MSCI World，之後用 MSCI ACWI（ACWI 1988 年才有）
ACWI_FROM = f"{SPLICE_YEAR + 1}-01-01"   # 事件自己的兩個窗：事件日在這一天以後用 MSCI ACWI，之前用 MSCI World
EP_MIN = 0.10                 # 一段：收盤從高點跌這麼多（含剛好）才算；用未進位的跌幅比
EP_EPS = 1e-12                # 比門檻時容許的浮點誤差（不是放寬門檻：電腦算 1 − 90 ÷ 100 會得到 0.09999999999999998）
EP_LEAD_DAYS = 30             # 高點前幾個日曆天內的事件也歸入這一段
EP_STALE_DAYS = 15            # 台股與四大市場取「那天或之前最後一個收盤」：那個收盤最多可以早幾個日曆天，再早就當成沒有資料
EP_JUMP_WARN = 0.15           # 接起來那條線單日漲跌超過這麼多（1980 年以來真實資料最大約 10%）→ 寫進 quality.warnings，提醒核對來源（不擋整理）
RANK_BY = "gdp"                # 名次與每週討論的順序：占全球 GDP 由大到小（2026-12-10 會議：蒸發市值含借來的錢、偏向近年，改用占 GDP）
EP_ID = r"ep\d{4}-\d{2}[b-z]?"    # 段的代碼：ep＋谷底月份（同一個月有兩個谷底時，較晚的加 b、c…）
BASE_BACK = 2                 # 前一年沒有世界銀行的值時，最多往前找幾年（同一條公式，會標出實際用的年份）
TW_BASE_BACK = 3              # 事件前一個月沒有央行上市總市值時（公布落後），最多往前找幾個月
RECON_THR = 0.5               # 和 series.json 同月對帳：差超過 0.5% 的月份列出來
RECON_FROM = "1995-01"
RECON_LIST = 12               # 每條序列最多列幾個差最多的月份
MD_TOP = 15
# 四捨五入（全模組只在這裡定；site.json 的數字都照這張表）
ROUND = dict(pct=2,           # 跌幅、漲跌、占 GDP：百分比，小數 2 位
             usd_bn=1,        # 美元金額：十億美元，小數 1 位（兆美元＝÷1000）
             twd_yi=1,        # 新台幣金額：億元，小數 1 位
             close=2,         # 指數收盤
             bp=1,            # 殖利率變動：基點
             index=2,         # 指數化（第一個有值的月＝100）
             ratio=3,         # 融資兩條線的比值
             scale=6)         # 接軌常數（MSCI World 乘上它，和 MSCI ACWI 在接軌日相等）
BFI_MONTH_FROM = "2004-04"    # 證交所 BFI82U 月報表最早的月份（2004-03 以前證交所回「查詢日期小於 093 年 03 月 31 日」）
MARGIN_FROM, MARGIN_TO = "2001-01", "2015-12"           # 證交所 MI_MARGN 月初那份表回補的範圍（2016 起沿用 twmarket 的快取）
TW_SPLIT = "20160101"                                   # 這一天以前的融資表放 data/raw/longview/twse/（不放 twmarket 的快取目錄）
MARGIN_ROUND = 2              # 融資對帳差 ≤ 2 仟元＝證交所四捨五入（和 twmarket 相同）
MARGIN_SHIFT = 2              # 月初第一個交易日那份表查無資料時，最多再往後試幾個交易日（只有前面都是「查無資料」才用）
INDEX_NAME = dict(acwi="MSCI ACWI", world="MSCI World")
QUALITY = ("high", "medium", "low")
QUALITY_LABEL = dict(high="高", medium="中", low="低", primary="原始出處", secondary="轉述")
SCOPE_LABEL = {"global": "全球", "us": "美國", "jp": "日本", "tw": "台灣", "cn": "中國", "eu": "歐洲", "asia_ex_jp": "亞洲（不含日本）",
               "global_bond": "全球債市（不是股市）", "us_bond": "美國債市（不是股市）", "company": "單一公司"}
# ③ 外資年度估計（settings/knowledge/tw_foreign_annual.toml）：月資料開始以前的年份，用證交所年報的交易比重換算
ANNUAL_FROM, ANNUAL_TO = 1991, int(BFI_MONTH_FROM[:4]) - 1     # 1991（開放外資那一年）～月報表開始的前一年
ANNUAL_PCT_HALF = 0.005       # 年報的比重只到小數 2 位：每個比重最多差 0.005 個百分點（誤差上限由這個數字算）
ANNUAL_BASIS = dict(stock="股票成交金額（證交所「歷年股票市場概況表」；1995 年以前沒有全體市場的數字）",
                    market_ex_bond="全體市場成交金額減債券（證交所「歷年證券交易量值總表」）")

# 四大市場同期變動（段：全球高點日 → 全球谷底日；事件：事件後第 WIN 個交易日的收盤相對事件前收盤）：(鍵, 日線代碼, 單位, 名稱)
# 日線代碼：daily_cascade 的代碼；「ust:欄名」＝美國財政部每日殖利率曲線的那一欄（2026-12-10 會議：債券改看美國 2 年與 10 年）
MOVES = (("spx", "^GSPC", "pct", "S&P 500"), ("us2y", "ust:2 Yr", "bp", "美國 2 年殖利率"), ("tnx", "^TNX", "bp", "美國 10 年殖利率"),
         ("dxy", "DX-Y.NYB", "pct", "美元指數"),
         ("oil", "CL=F", "pct", "原油（WTI）"), ("gold", "GC=F", "pct", "黃金"))

# ① 四大市場的序列。src：("yahoo", 快取鍵)｜("cascade", 代碼)｜("ust", 欄名)｜("cbc", 欄名開頭, 是否取倒數)｜("pink", 欄名)
# 2026-12-10 會議：股市只留美股與台股（日經、恆生、全球股市 MSCI ACWI 不畫；② 的排名照舊用全球股市）；債市改美國 2 年＋10 年、日本 10 年不放
MARKETS = (
    dict(id="equity", name="股市", mode="index", scale="log", series=(
        dict(id="spx", name="S&P 500", src=("cascade", "^GSPC"), on=True, dp=2, recon="eq_spx"),
        dict(id="twii", name="台灣加權", src=("cascade", "^TWII"), on=True, dp=2, recon="eq_twii"),
        dict(id="ndx", name="那斯達克 100", src=("cascade", "^NDX"), on=False, dp=2, recon="eq_ndx"))),
    dict(id="bond", name="債市", mode="level", scale="linear", series=(
        dict(id="us10y", name="美國 10 年", src=("cascade", "^TNX"), on=True, dp=3, recon="b_us10y"),
        dict(id="us2y", name="美國 2 年", src=("ust", "2 Yr"), on=True, dp=2),
        dict(id="us3m", name="美國 3 個月", src=("cascade", "^IRX"), on=False, dp=3, recon="b_us3m"))),
    dict(id="fx", name="匯市", mode="index", scale="linear", series=(
        dict(id="dxy", name="美元指數", src=("cascade", "DX-Y.NYB"), on=True, dp=2, recon="fx_dxy"),
        dict(id="usdjpy", name="美元兌日圓", src=("cbc", "日圓JPY/USD", False), on=True, dp=2, recon="fx_usdjpy"),
        dict(id="usdtwd", name="美元兌新台幣", src=("cbc", "新台幣NTD/USD", False), on=True, dp=3, recon="fx_usdtwd"),
        dict(id="usdeur", name="美元兌歐元", src=("cbc", "歐元USD/EUR", True), on=False, dp=4, recon="fx_eurusd", recon_inv=True))),
    dict(id="commodity", name="商品", mode="index", scale="log", series=(
        dict(id="brent", name="原油（布蘭特）", src=("pink", "Crude oil, Brent"), on=True, dp=2, recon="c_brent"),
        dict(id="gold", name="黃金", src=("pink", "Gold"), on=True, dp=2, recon="c_gold"),
        dict(id="copper", name="銅", src=("pink", "Copper"), on=True, dp=2, recon="c_copper"))),
)
SERIES_UNIT = dict(spx="點", twii="點", ndx="點", us10y="%", us2y="%", us3m="%", dxy="點",
                   usdjpy="日圓／美元", usdtwd="新台幣／美元", usdeur="歐元／美元", brent="美元／桶", gold="美元／盎司", copper="美元／公噸")
TW_SAT_UNTIL = "2000-12"      # 台股到這個月為止週六有交易（2001 年起週休二日）；日線缺週六的期間最晚算到這裡
TWII_OTHER_BASIS = "月平均 × 1.0537"     # 對帳的另一邊（系統原有的月資料）在加權指數日線來源換手以前的算法（查證過的事實，寫在說明裡）
RECON_NOTES = dict(                     # 對帳差異的原因（給人看；{max} 會換成最大差）。台灣加權的說明由 twii_recon_note() 依資料分類產生
    fx_dxy="兩邊用的是同一個來源的美元指數；這邊的每日收盤少了幾個美國假日那幾天，月底剛好落在那幾天時取到的是前一個交易日的收盤，所以有幾個月略有出入（最多差 {max}%）。")
TW_COVER_MIN = 0.9            # 證交所回補檔（外資月報表、融資月底值）的份數少於應有的這個比例 → 寫進 quality.warnings

# 原始快取的來源表。max_age_h＝快取超過幾小時就重抓（None＝只有沒有檔案時才抓）；stale_h＝超過幾小時還更新不了就回報（記進 SOFT_FAILS）
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?period1=0&period2={p2}&interval=1d"
CBC_URL = "https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName={name}"
WB_URL = "https://api.worldbank.org/v2/country/WLD/indicator/{ind}?format=json&date=1960:{year}&per_page=500"
# 美國財政部 Daily Treasury Par Yield Curve Rates：每年一個 CSV（1990 起每日）。欄位會變（2026 年起多了 1.5 Month 等），一律用欄名取
UST_URL = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{year}/all"
           "?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv")
UST_FILE = "ust_{year}.csv"   # 原始快取：data/raw/longview/ust_YYYY.csv（一年一個檔；meta.json 的鍵是 ust_YYYY）
UST_SEED = "ust_seed"         # 一次性匯入用的資料夾（檔名 yYYYY.csv）：--import-ust-seed 把它複製成正式快取
UST_COLS = ("2 Yr", "10 Yr")  # 用到的欄：2 年（① 債市、同期變動）、10 年（和 Yahoo ^TNX 交叉核對）
UST_FROM = 1990               # 第一個年份
UST_MAX_AGE_H = 20            # 今年的檔超過幾小時就重抓（過去的年份不重抓；只有檔案不在或壞掉才抓）
UST_JAN_DAYS = 10             # 1 月 1～10 日也重抓去年的檔（年底最後幾天的值）
UST_MIN_ROWS = 200            # 已經走完的年份至少要有幾個交易日（真實資料每年 247～251 天）
UST_OVERLAP_MAX = 0.25        # 新舊回應同一天的殖利率差超過幾個百分點 → 不取代舊快取
UST_STALE_DAYS = 10           # 財政部最新一天距今超過幾天 → 回報「太久沒更新」
UST_BUDGET = 60               # 一次更新財政部檔最多花幾秒
XCHECK_THR = 0.15             # 10 年期交叉核對：Yahoo ^TNX 與財政部 10 Yr 同月月底值差超過幾個百分點就列出來
XCHECK_LIST = 12              # 最多列幾個月
PINK_FALLBACK = ("https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/"
                 "related/CMO-Historical-Data-Monthly.xlsx")
SRC = dict(
    acwi=dict(file="yahoo_acwi.json", kind="yahoo", sym="^892400-USD-STRD", max_age_h=20, stale_h=24 * 6,
              name="MSCI ACWI 日線（Yahoo Finance，代碼 ^892400-USD-STRD；價格指數、美元計價）"),
    world=dict(file="yahoo_msciworld.json", kind="yahoo", sym="^990100-USD-STRD", max_age_h=None, stale_h=None,
               name=f"MSCI World 日線（Yahoo Finance，代碼 ^990100-USD-STRD；價格指數、美元計價；只用在 {SPLICE_YEAR} 年底以前）"),
    wb_cap=dict(file="wb_CM.MKT.LCAP.CD.json", kind="wb", ind="CM.MKT.LCAP.CD", max_age_h=24 * 30, stale_h=24 * 120,
                name="世界銀行：全球上市公司總市值（CM.MKT.LCAP.CD，WLD，年底值、現價美元）"),
    wb_gdp=dict(file="wb_NY.GDP.MKTP.CD.json", kind="wb", ind="NY.GDP.MKTP.CD", max_age_h=24 * 30, stale_h=24 * 120,
                name="世界銀行：全球 GDP（NY.GDP.MKTP.CD，WLD，現價美元）"),
    cbc_fx=dict(file="cbc_BP01M01.json", kind="cbc", table="BP01M01", col="新台幣NTD/USD", max_age_h=24 * 5, stale_h=24 * 45,
                name="台灣央行 BP01M01：各通貨對美元匯率（月平均）"),
    cbc_margin=dict(file="cbc_EG25M01.json", kind="cbc", table="EG25M01", col="融資 / 餘額-金額 / 原始值", max_age_h=24 * 5, stale_h=24 * 45,
                    name="台灣央行 EG25M01：上市股票信用交易（融資餘額金額，月底，新台幣百萬元）"),
    cbc_cap=dict(file="cbc_EG27M01.json", kind="cbc", table="EG27M01", col="上市股票-總市值 / 原始值", max_age_h=24 * 5, stale_h=24 * 45,
                 name="台灣央行 EG27M01：上市股票總市值（月底，新台幣百萬元）"),
    pink=dict(file="pink_monthly.xlsx", kind="pink", max_age_h=24 * 5, stale_h=24 * 45,
              name="世界銀行 Pink Sheet 商品月均價（CMO-Historical-Data-Monthly.xlsx）"),
)
RETRY_H = 20                  # 某個來源抓失敗後，幾小時內不再試（同一天重跑 analyze 不重複打）
FETCH_GAP = 1.0               # 兩次請求之間至少隔幾秒
STALE_DAYS_ACWI = 10          # MSCI ACWI 日線最後一筆距今超過幾天 → 寫進 quality.warnings（檔抓得到但內容停更）
STALE_DAYS_CASCADE = 16       # 系統既有日線（每週更新一次）最後一筆距今超過幾天 → 寫進 quality.warnings
FETCH_TIMEOUT = 30            # 單次請求逾時（秒）
FETCH_BUDGET = 150            # 一次更新最多花幾秒；超過就停，剩下的來源下次再更新（排程不會被拖住）
SHRINK_MAX = 0.02             # 央行／世界銀行／Pink Sheet／美國財政部：新回應的筆數最多可以比舊快取少這個比例，再少就不取代舊快取
YH_OVERLAP_MAX = 0.05         # Yahoo：新舊回應都有的日期，收盤差超過這個比例 → 不取代舊快取（來源一個錯的收盤就會造出假的一段）
YH_DONE_HOUR = 20             # Yahoo：最新報價時間已經是交易所當地（紐約）這個鐘點以後，那一天的日線列才當成已經收盤（美股 16:00 收盤後 4 小時）
PINK_HOST = "worldbank.org"   # Pink Sheet 的檔案網址只認這個網域（含子網域）


class FormatError(RuntimeError):
    """來源回應或設定檔的格式認不得。"""


class MissingCache(RuntimeError):
    """需要的原始快取不在（還沒連網抓過）。"""


class Rejected(FormatError):
    """新回應解析得出來，但比舊快取短、或數值可疑：不取代舊快取，而且要回報（build 會把它記進 SOFT_FAILS）。"""


def r(v, nd=2):
    if v is None:
        return None
    v = float(v)
    return round(v, nd) if math.isfinite(v) else None


def rd(v, kind):
    return r(v, ROUND[kind])


# ───────────────────────── 月份與日期工具（純函式） ─────────────────────────

def month_range(a, b):
    out, y, m = [], int(a[:4]), int(a[5:7])
    while f"{y:04d}-{m:02d}" <= b:
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def month_add(m, k):
    y, mo = int(m[:4]), int(m[5:7]) + k
    while mo <= 0:
        y, mo = y - 1, mo + 12
    while mo > 12:
        y, mo = y + 1, mo - 12
    return f"{y:04d}-{mo:02d}"


def last_weekday(month):
    """該月最後一個平日（週一到週五）的日期。"""
    y, mo = int(month[:4]), int(month[5:7])
    d = (dt.date(y + (mo == 12), mo % 12 + 1, 1) - dt.timedelta(days=1))
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d.isoformat()


def last_complete_month(today):
    return month_add(today.isoformat()[:7], -1)


def month_end(dates, closes, last_month):
    """日線 → {月: (月底收盤, 那一天)}：每個月最後一個有收盤的交易日，只輸出 ≤ last_month 的月份。
    序列最後一個月要「確定走完」才輸出：後面還有更晚月份的資料，或最後一筆就在那個月最後一個平日（含）之後。"""
    out = {}
    for d, c in zip(dates, closes):
        if d[:7] <= last_month:
            out[d[:7]] = (c, d)
    if dates:
        lm = dates[-1][:7]
        if lm in out and dates[-1] < last_weekday(lm):
            del out[lm]
    return out


def idx_before(dates, day):
    """day 之前（不含當天）最後一個收盤的位置；沒有 → -1。"""
    return bisect.bisect_left(dates, day) - 1


def year_end_idx(dates, year):
    """那一年最後一個收盤的位置；那一年沒有資料 → None。"""
    i = bisect.bisect_right(dates, f"{year:04d}-12-31") - 1
    return i if i >= 0 and dates[i][:4] == f"{year:04d}" else None


def month_end_idx(dates, month):
    i = bisect.bisect_right(dates, month + "-31") - 1
    return i if i >= 0 and dates[i][:7] == month else None


# ───────────────────────── 事件的系統口徑（純函式） ─────────────────────────

def drawdown(dates, closes, day, win=WIN, cap=CAP):
    """一個事件在一條日線上的兩個窗。回傳 None（事件日之前沒有收盤，或事件後還沒有任何收盤）或 dict（都是位置與原始數字，不四捨五入）：
      i0／pre           事件前收盤＝事件日之前最後一個收盤
      n_after           事件日起已經有幾個交易日的收盤（< win＝60 日窗還沒走完）
      dd60              win 日內最低收盤相對 pre 的跌幅（比例，0～1）；沒有低於 pre → 0
      low_i             win 日內最低收盤的位置（同值取最早；dd60＝0 時是 None）
      trough_i／dd      到谷底：從 low_i 繼續往後，直到第一次收盤 ≥ pre（rec_i）或滿 cap 個交易日為止的最低收盤（同值取最早）
      rec_i             第一次收盤回到 pre 以上的位置（沒有 → None）
      capped            True＝看滿 cap 個交易日都沒有收回；open_＝True：資料還沒走到 cap 個交易日、也還沒收回（之後還會變）"""
    i0 = idx_before(dates, day)
    n = len(closes)
    if i0 < 0 or i0 >= n - 1:
        return None
    pre = closes[i0]
    end = min(i0 + win, n - 1)
    low_i = min(range(i0 + 1, end + 1), key=lambda k: (closes[k], k))
    out = dict(i0=i0, pre=pre, n_after=n - 1 - i0, dd60=0.0, low_i=None, trough_i=None, dd=0.0, rec_i=None, capped=False, open_=False)
    if closes[low_i] >= pre:
        return out
    t, rec = low_i, None
    last = min(i0 + cap, n - 1)
    for k in range(low_i + 1, last + 1):
        if closes[k] >= pre:
            rec = k
            break
        if closes[k] < closes[t]:
            t = k
    capped = rec is None and i0 + cap <= n - 1
    out.update(dd60=1 - closes[low_i] / pre, low_i=low_i, trough_i=t, dd=1 - closes[t] / pre, rec_i=rec, capped=capped,
               open_=rec is None and not capped)
    return out


def base_value(annual, dates, day, back=BASE_BACK):
    """年資料（{年: 值}）裡事件「前一年」的值與那一年最後一個收盤的位置；前一年沒有值（或指數那年沒有收盤）就往前找，最多 back 年。
    回傳 (年, 值, 那年最後一個收盤的位置) 或 None。"""
    y = int(day[:4]) - 1
    for k in range(back + 1):
        if (y - k) in annual:
            i = year_end_idx(dates, y - k)
            if i is not None:
                return y - k, annual[y - k], i
    return None


def annual_value(annual, day, back=BASE_BACK):
    """年資料裡事件前一年的值（沒有就往前找，最多 back 年）。回傳 (年, 值) 或 None。"""
    y = int(day[:4]) - 1
    for k in range(back + 1):
        if (y - k) in annual:
            return y - k, annual[y - k]
    return None


def tw_base(capm, dates, day, back=TW_BASE_BACK):
    """央行上市總市值（{月: 百萬元}）裡事件前一個月的值與那個月最後一個收盤的位置；沒有就往前找，最多 back 個月。
    回傳 (月, 值, 位置) 或 None。"""
    m = month_add(day[:7], -1)
    for k in range(back + 1):
        mm = month_add(m, -k)
        if mm in capm:
            i = month_end_idx(dates, mm)
            if i is not None:
                return mm, capm[mm], i
    return None


def move_after(dates, closes, day, unit, win=WIN):
    """事件後第 win 個交易日的收盤相對事件前收盤。回傳 (值, None, 原始數字) 或 (None, 原因, None)。unit：pct（漲跌 %）｜bp（基點）。"""
    i0 = idx_before(dates, day)
    if i0 < 0:
        return None, (f"這條日線從 {dates[0]} 起，事件之前沒有收盤" if dates else "沒有這條日線"), None
    k = i0 + win
    if k > len(closes) - 1:
        return None, f"事件後還不滿 {win} 個交易日", None
    a, b = closes[i0], closes[k]
    raw = dict(pre_date=dates[i0], pre=a, date=dates[k], close=b)
    if unit == "bp":
        return (b - a) * 100, None, raw
    if a <= 0 or b <= 0:
        return None, "價格不是正數（例：2020-04 原油期貨跌成負值）", None
    return 100 * (b / a - 1), None, raw


def splice_line(world, acwi, year=SPLICE_YEAR):
    """兩條全球指數日線（各是 (日期[], 收盤[])）→ 接起來的一條線：接軌日（year 年裡兩條線都有收盤的最後一天；正常就是那一年最後一個收盤）
    含以前用 MSCI World × k，之後用 MSCI ACWI；k＝接軌日的 ACWI 收盤 ÷ World 收盤，所以兩者在接軌日相等。
    回傳 dict(dates, closes, which〔每一天用的是 "world" 或 "acwi"〕, raw〔那個指數原本的收盤〕, join〔接軌日〕, k, world_close, acwi_close)。
    接不起來（哪一條在那一年沒有收盤）→ FormatError：寧可整個分頁沿用上一次的結果，也不要用半條線算出錯的段。"""
    (wd, wc), (ad, ac) = world, acwi
    wmap = dict(zip(wd, wc))
    i = bisect.bisect_right(ad, f"{year:04d}-12-31") - 1
    while i >= 0 and ad[i][:4] == f"{year:04d}" and ad[i] not in wmap:
        i -= 1
    if i < 0 or ad[i][:4] != f"{year:04d}":
        raise FormatError(f"全球指數接不起來：MSCI World 與 MSCI ACWI 在 {year} 年沒有同一天的收盤"
                          f"（World {wd[0] if wd else '沒有資料'}～{wd[-1] if wd else ''}、ACWI {ad[0] if ad else '沒有資料'}～{ad[-1] if ad else ''}）")
    join, k = ad[i], ac[i] / wmap[ad[i]]
    if not (math.isfinite(k) and k > 0):
        raise FormatError(f"全球指數接不起來：接軌日 {join} 的收盤不是正數")
    nw = bisect.bisect_right(wd, join)
    return dict(dates=wd[:nw] + ad[i + 1:], closes=[c * k for c in wc[:nw]] + ac[i + 1:], which=["world"] * nw + ["acwi"] * (len(ad) - i - 1),
                raw=wc[:nw] + ac[i + 1:], join=join, k=k, world_close=wmap[join], acwi_close=ac[i])


def find_episodes(closes, start=0, min_dd=EP_MIN):
    """一條收盤序列 → 全部的「段」（依高點排序）。每段是 dict（都是位置與未進位的數字）：
      p      高點＝從起點累計到那天為止的最高收盤（同值取較晚那天）
      t      谷底＝高點之後、第一次收盤回到高點（≥ 高點收盤）之前的最低收盤（同值取最早）
      rec    收回日＝第一次收盤 ≥ 高點收盤的位置；None＝到資料結尾還沒回到（進行中，t 是到目前為止的最低點）
      dd     跌幅＝1 − 谷底收盤 ÷ 高點收盤（≥ min_dd 才算一段）
      depth  層數：0＝最外層；1 以上＝外層那一段從谷底回升、還沒回到高點的途中又跌的一段（parent＝外層那一段的 dict）
    最外層從 start 起累計最高。巢狀：每找到一段，就在它的〔谷底, 收回日〕（進行中＝到資料結尾）把谷底當成新的起點重新累計最高，
    用同一套規則再找，遞迴到沒有為止；高點 → 谷底的下跌期間內不再細分。巢狀段到外層收回日都沒回到自己的高點時，
    收回日就是外層收回日（那天的收盤 ≥ 外層高點 > 它的高點）。各段的〔高點, 谷底〕互不重疊。"""
    n, out = len(closes), []

    def scan(a, b, depth, parent):
        p, t = a, None

        def close_level(rec):
            if t is None:
                return
            dd = 1 - closes[t] / closes[p]
            if dd >= min_dd - EP_EPS:
                ep = dict(p=p, t=t, rec=rec, dd=dd, depth=depth, parent=parent)
                out.append(ep)
                scan(t, rec if rec is not None else n - 1, depth + 1, ep)

        for k in range(a + 1, b + 1):
            if closes[k] >= closes[p]:
                close_level(k)
                p, t = k, None
            elif t is None or closes[k] < closes[t]:
                t = k
        close_level(None)          # 範圍走完還沒回到高點：只會發生在資料結尾（巢狀範圍的最後一天＝外層收回日，一定是新的最高，不會走到這裡）

    if n and 0 <= start < n:
        scan(start, n - 1, 0, None)
    return sorted(out, key=lambda e: e["p"])


def episode_ids(dates, eps):
    """段的代碼：ep＋谷底月份（例 ep2009-03）。同一個月有兩個谷底（很少見）時，依谷底日較晚的加 b、c…。直接寫進每段的 id。"""
    seen = {}
    for e in sorted(eps, key=lambda e: e["t"]):
        m = dates[e["t"]][:7]
        k = seen.get(m, 0)
        seen[m] = k + 1
        if k > 24:
            raise FormatError(f"{m} 這個月有超過 25 個谷底，資料不合理")
        e["id"] = "ep" + m + ("" if k == 0 else chr(ord("b") + k - 1))
    return eps


def assign_events(events, eps, lead=EP_LEAD_DAYS):
    """事件歸段。events：[(事件代碼, 事件日)]；eps：[dict(id, peak_date, trough_date)]。回傳 {事件代碼: 段代碼}（不屬於任何一段的事件不在裡面）。
    一個事件最多屬於一段：先看事件日落在哪一段的〔高點日, 谷底日〕（各段不重疊，最多一段）；都不在，
    再看是不是某一段高點前 lead 個日曆天內（高點日 − lead ≤ 事件日 < 高點日）——同時符合兩段時歸高點比較早的那一段（事件之後最先到的高點）。
    所以高點前 lead 天如果伸進前一段：日期落在前一段〔高點, 谷底〕裡的事件歸前一段，前一段谷底之後的才歸後面這一段。"""
    out = {}
    for eid, day in events:
        inside = [e for e in eps if e["peak_date"] <= day <= e["trough_date"]]
        if len(inside) > 1:
            raise FormatError(f"事件 {eid}（{day}）同時落在兩段的高點～谷底：{[e['id'] for e in inside]}（各段應該互不重疊）")
        if inside:
            out[eid] = inside[0]["id"]
            continue
        d = dt.date.fromisoformat(day)
        ahead = [e for e in eps if e["peak_date"] > day and (dt.date.fromisoformat(e["peak_date"]) - d).days <= lead]
        if ahead:
            out[eid] = min(ahead, key=lambda e: e["peak_date"])["id"]
    return out


def close_on(dates, day, stale=EP_STALE_DAYS):
    """那天或之前最後一個收盤的位置。回傳 (位置, None) 或 (None, 原因)：沒有資料、那天（含）之前沒有收盤、或最後一個收盤比那天早超過 stale 個日曆天。"""
    if not dates:
        return None, "沒有這條日線"
    i = bisect.bisect_right(dates, day) - 1
    if i < 0:
        return None, f"日線從 {dates[0]} 起，{day}（含）以前沒有收盤"
    if (dt.date.fromisoformat(day) - dt.date.fromisoformat(dates[i])).days > stale:
        return None, f"{day} 以前最後一個收盤是 {dates[i]}，早了超過 {stale} 天，當成沒有資料"
    return i, None


def move_between(dates, closes, d1, d2, unit):
    """d1 那天（或之前最後一個收盤）→ d2 那天（或之前最後一個收盤）的變動。回傳 (值, None, 原始數字) 或 (None, 原因, None)。unit：pct（漲跌 %）｜bp（基點）。"""
    i, why = close_on(dates, d1)
    if i is None:
        return None, why, None
    j, why = close_on(dates, d2)
    if j is None:
        return None, why, None
    a, b = closes[i], closes[j]
    raw = dict(from_date=dates[i], from_close=a, to_date=dates[j], to_close=b)
    if unit == "bp":
        return (b - a) * 100, None, raw
    if a <= 0 or b <= 0:
        return None, "價格不是正數（例：2020-04 原油期貨跌成負值）", None
    return 100 * (b / a - 1), None, raw


def move_series(ctx, sym):
    """同期變動用的日線：「ust:欄名」＝財政部每日殖利率的那一欄（ctx["ust"]），其他＝系統既有日線（ctx["cascade"]）。沒有資料 → ([], [])。"""
    if sym.startswith("ust:"):
        return (ctx.get("ust") or {}).get(sym[4:]) or ([], [])
    return ctx["cascade"].get(sym) or ([], [])


def order_by(rows, key, desc=True):
    """依 key 排序的段代碼清單；None 排最後；同值依高點日、代碼。"""
    def k(x):
        v = key(x)
        return (v is None, (-v if desc else v) if v is not None else 0, x["peak_date"], x["id"])
    return [x["id"] for x in sorted(rows, key=k)]


def assign_weeks(ranked_ids, start, done):
    """每週討論：各段依名次排，已討論（done）的不佔週次。回傳 {段代碼: (週次 或 None, 那一週的星期一 或 None)}。"""
    out, wk = {}, 0
    d0 = dt.date.fromisoformat(start) if start else None
    for i in ranked_ids:
        if i in done:
            out[i] = (None, None)
            continue
        wk += 1
        out[i] = (wk, (d0 + dt.timedelta(days=7 * (wk - 1))).isoformat() if d0 else None)
    return out


# ───────────────────────── 來源回應的解析（純函式：位元組 → 資料） ─────────────────────────

def parse_yahoo(body):
    """Yahoo chart（interval=1d）的原始回應 → (日期[], 收盤[], info)。日期＝交易所當地（紐約）日期；沒有收盤的列丟掉；
    日期在「回應裡最新報價時間 meta.regularMarketTime 那一天」（含）以後的列丟掉——那一天可能還沒收盤
    （MSCI 指數在亞洲開盤後就有隔天的即時值，最後一列是即時報價不是收盤）；同一天多列留第一列。
    例外（只丟還沒收盤的那一列，不多丟）：最新報價那一天的日線列（時間戳比最新報價早，不是即時報價那一列），如果那天是平日、
    而且最新報價時間已經是當地 YH_DONE_HOUR 點以後，它就是那一天已經收完的收盤，留下。實例：台灣時間 12-04 中午抓（紐約 12-03 23:48），
    回應最後兩列是 12-03 00:00 的 1091.75（12-03 的收盤，隔天再抓還是這個值）與 12-03 23:48 的 1089.35（亞洲開盤後的即時值）。
    當地時間還早的時候分不出那一列是不是已經收盤（Yahoo 盤中也可能同時給日線列與即時列），照舊整天不用。"""
    try:
        d = json.loads(body.decode("utf-8"))
        res = (d.get("chart") or {}).get("result")
        rr = res[0]
        meta = rr.get("meta") or {}
        ts = rr.get("timestamp") or []
        close = ((rr.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    except (ValueError, UnicodeDecodeError, TypeError, IndexError, AttributeError) as e:
        raise FormatError(f"Yahoo 回應認不得：{e!r}") from None
    import zoneinfo
    try:
        tz = zoneinfo.ZoneInfo(meta.get("exchangeTimezoneName") or "America/New_York")
    except Exception as e:  # noqa: BLE001
        raise FormatError(f"Yahoo 回應的時區認不得：{e!r}") from None
    day = lambda t: dt.datetime.fromtimestamp(int(t), tz).date().isoformat()  # noqa: E731
    rmt = meta.get("regularMarketTime")
    cut = day(rmt) if rmt else None
    done = bool(rmt) and dt.datetime.fromtimestamp(int(rmt), tz).hour >= YH_DONE_HOUR and dt.date.fromisoformat(cut).weekday() < 5
    dates, closes = [], []
    for t, c in zip(ts, close):
        if c is None or not math.isfinite(float(c)) or float(c) <= 0:
            continue
        dd = day(t)
        if cut and dd == cut and done and int(t) < int(rmt):
            pass                       # 最新報價那一天已經收完的日線列：留下（見上面的例外）
        elif (cut and dd >= cut) or (dates and dd <= dates[-1]):
            continue
        if dates and dd <= dates[-1]:
            continue
        dates.append(dd)
        closes.append(float(c))
    if cut is None and dates:          # 沒有最新報價時間：保守起見丟掉最後一列
        dates.pop()
        closes.pop()
    return dates, closes, dict(symbol=meta.get("symbol"), name=meta.get("longName") or meta.get("shortName"), cut=cut, rows=len(ts))


def parse_cbc(body):
    """台灣央行 cpx 的原始回應 → ({欄名: {YYYY-MM: 值}}, meta)。欄名＝各維度用「 / 」接起來（和 gfd/sources.py cbc_table 相同）。"""
    import itertools
    try:
        d = json.loads(body.decode("utf-8"))
        struct = d["data"]["structure"]
        dims = [[x["data"].strip() for x in struct[k]] for k in sorted(struct, key=lambda s: int(s[5:]))]
        cols = [" / ".join(p) for p in itertools.product(*dims)]
        out = {c: {} for c in cols}
        for row in d["data"]["dataSets"]:
            m = re.fullmatch(r"(\d{4})M(\d{2})", str(row[0]).strip())
            if not m:
                continue
            for c, v in zip(cols, row[1:]):
                x = _num(v)
                if x is not None:
                    out[c][f"{m.group(1)}-{m.group(2)}"] = x
        return out, d.get("meta") or {}
    except (ValueError, UnicodeDecodeError, TypeError, KeyError, IndexError, AttributeError) as e:
        raise FormatError(f"央行回應認不得：{e!r}") from None


def cbc_col(table, prefix):
    for c, vals in table.items():
        if c.startswith(prefix):
            return vals
    raise FormatError(f"央行表找不到欄位「{prefix}」（現有：{list(table)[:6]}）")


def parse_wb(body, country="WLD"):
    """世界銀行 API 的原始回應 → {年(int): 值}（只取指定的國家代碼）。"""
    try:
        d = json.loads(body.decode("utf-8"))
        out = {}
        for x in (d[1] if len(d) > 1 and d[1] else []):
            if x.get("value") is None or (x.get("countryiso3code") or (x.get("country") or {}).get("id")) != country:
                continue
            out[int(x["date"])] = float(x["value"])
        return out
    except (ValueError, UnicodeDecodeError, TypeError, KeyError, IndexError, AttributeError) as e:
        raise FormatError(f"世界銀行回應認不得：{e!r}") from None


def parse_ust(body, year=None, cols=UST_COLS):
    """美國財政部 Daily Treasury Par Yield Curve Rates 的年檔 CSV → {欄名: [(日期, 殖利率 %)]}（依日期排序）。
    欄位用標題的名字取，不用位置（2026 年起多了 1 Mo、1.5 Month、4 Mo 等，位置會變）；空白或 N/A＝那天沒有值（略過）。
    year：給了就要求每一列都是那一年（檔案放錯年份或來源給錯檔 → FormatError）。標題缺 Date 或要用的欄 → FormatError。"""
    import csv
    import io
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise FormatError(f"財政部 CSV 不是 UTF-8：{e!r}") from None
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise FormatError("財政部 CSV 是空的")
    head = [c.strip() for c in rows[0]]
    miss = [c for c in ("Date",) + tuple(cols) if c not in head]
    if miss:
        raise FormatError(f"財政部 CSV 的標題缺欄位 {miss}（現有：{head[:8]}）")
    di = head.index("Date")
    out = {c: {} for c in cols}
    for row in rows[1:]:
        if not row or not "".join(row).strip():
            continue
        m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", row[di].strip()) if di < len(row) else None
        if not m:
            raise FormatError(f"財政部 CSV 的日期認不得：{row[:2]}")
        try:
            day = dt.date(int(m.group(3)), int(m.group(1)), int(m.group(2))).isoformat()
        except ValueError:
            raise FormatError(f"財政部 CSV 的日期不存在：{row[di]}") from None
        if year is not None and int(day[:4]) != int(year):
            raise FormatError(f"財政部 {year} 年的檔裡有別的年份的日期：{day}")
        for c in cols:
            i = head.index(c)
            x = _num(row[i]) if i < len(row) and row[i].strip().upper() not in ("", "N/A") else None
            if x is not None:
                if not (-5 < x < 30):
                    raise FormatError(f"財政部 CSV 的殖利率不合理：{day} {c}＝{x}")
                out[c][day] = x
    return {c: sorted(v.items()) for c, v in out.items()}


def parse_pink(body):
    """世界銀行 Pink Sheet xlsx → {欄位標題: {YYYY-MM: 值}}（「Monthly Prices」工作表；解析沿用 gfd/sources.py 的純函式）。"""
    from . import sources as S
    try:
        return S.pink_sheet_columns(body, "Monthly Prices")
    except Exception as e:  # noqa: BLE001 - zip／xml 壞掉、工作表改名都算格式錯
        raise FormatError(f"Pink Sheet 認不得：{e!r}") from None


def _num(s):
    try:
        x = float(str(s).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


# ───────────────────────── 原始快取（連網只在這一段） ─────────────────────────

def _real_get(url, timeout=FETCH_TIMEOUT):
    """一次請求、不重試。HTTP 錯誤往上拋。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _load_meta(cache):
    try:
        d = json.loads((pathlib.Path(cache) / "meta.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_atomic(path, data):
    """先寫暫存檔、落到磁碟（fsync）再改名。暫存檔名帶行程代號：排程和手動 --build 同時跑也不會寫到同一個暫存檔。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)      # 改名成功後暫存檔已經不在；中途失敗就把它收掉


def _save_meta(cache, meta):
    _write_atomic(pathlib.Path(cache) / "meta.json", json.dumps(meta, ensure_ascii=False, indent=1, sort_keys=True))


PINK_COLS = ("Crude oil, Brent", "Gold", "Copper")


def _coverage(key, body):
    """一份回應（或快取檔）→ {欄: (第一期, 最後一期, 筆數)}，給新舊比對用（期＝日期、月份或年份）。解析不了拋 FormatError。"""
    spec = SRC[key]
    span = lambda v: (min(v), max(v), len(v)) if v else None  # noqa: E731
    if spec["kind"] == "yahoo":
        return {"收盤": span(parse_yahoo(body)[0])}
    if spec["kind"] == "wb":
        return {spec["ind"]: span(parse_wb(body))}
    if spec["kind"] == "cbc":
        return {spec["col"]: span(cbc_col(parse_cbc(body)[0], spec["col"]))}
    if spec["kind"] == "pink":
        cols = parse_pink(body)
        return {name: span(cols.get(name) or {}) for name in PINK_COLS}
    raise ValueError(key)


def _validate(key, body, old=None, floors=True):
    """抓回來的內容要先解析得出來、筆數夠（floors；自我測試的合成資料比較短，會關掉這一項）、而且不比舊快取短，才取代舊快取。
    不合格拋 FormatError；其中「解析得出來，但比舊快取短或數值可疑」拋 Rejected（要回報）。
    舊快取自己解析不了（寫到一半、被截斷）就當成沒有舊快取——不可以因為舊檔壞了，把完好的新回應擋在外面。
    和舊快取比（每一種來源都比）：起始期不能變晚、最後一期不能倒退、筆數不能變少（Yahoo 容許少 5 筆；其他容許少 SHRINK_MAX）。
    當月檔（rolling）每個月換一份，只比最後一期。Yahoo 另外比數值：新舊都有的日期收盤差超過 YH_OVERLAP_MAX，
    或舊快取最後一天之後新增的收盤裡有單日漲跌超過 EP_JUMP_WARN 的，都不取代（來源一個錯的收盤就會造出假的一段）。"""
    spec = SRC[key]
    if spec["kind"] == "yahoo":
        dates, closes, _i = parse_yahoo(body)
        if floors and len(dates) < 1000:
            raise FormatError(f"Yahoo {spec['sym']} 只有 {len(dates)} 筆")
        if not dates:
            raise FormatError(f"Yahoo {spec['sym']} 沒有任何收盤")
        try:
            od, oc, _oi = parse_yahoo(old) if old is not None else ([], [], None)
        except FormatError:
            od, oc = [], []
        if od and (dates[-1] < od[-1] or len(dates) < len(od) - 5 or dates[0] > od[0]):
            raise Rejected(f"Yahoo {spec['sym']} 新回應比舊快取短（{dates[0]}～{dates[-1]} {len(dates)} 筆；舊 {od[0]}～{od[-1]} {len(od)} 筆）")
        if od:
            omap = dict(zip(od, oc))
            far = [(d, omap[d], c) for d, c in zip(dates, closes) if d in omap and abs(c / omap[d] - 1) > YH_OVERLAP_MAX]
            if far:
                raise Rejected(f"Yahoo {spec['sym']} 有 {len(far)} 天的收盤和舊快取差超過 {YH_OVERLAP_MAX * 100:g}%"
                               f"（例 {far[0][0]}：舊 {far[0][1]:.2f}、新 {far[0][2]:.2f}），可能是來源資料有錯")
            k0 = bisect.bisect_right(dates, od[-1])
            jump = [k for k in range(max(k0, 1), len(dates)) if abs(closes[k] / closes[k - 1] - 1) > EP_JUMP_WARN]
            if jump:
                k = jump[0]
                raise Rejected(f"Yahoo {spec['sym']} 新增的收盤裡有單日漲跌超過 {EP_JUMP_WARN * 100:g}% 的"
                               f"（{dates[k]} {100 * (closes[k] / closes[k - 1] - 1):+.1f}%），可能是來源資料有錯")
        return
    new = _coverage(key, body)
    if spec["kind"] == "wb":
        v = new[spec["ind"]]
        if floors and (v is None or v[2] < 40 or v[1] < 2020):
            raise FormatError(f"世界銀行 {spec['ind']} 只有 {v[2] if v else 0} 年")
    elif spec["kind"] == "cbc":
        v = new[spec["col"]]
        if floors and (v is None or v[2] < 300):
            raise FormatError(f"央行 {spec['table']}「{spec['col']}」只有 {v[2] if v else 0} 個月")
    elif spec["kind"] == "pink":
        for name in PINK_COLS:
            if new[name] is None or (floors and new[name][2] < 600):
                raise FormatError(f"Pink Sheet 缺「{name}」或筆數太少")
    if any(v is None for v in new.values()):
        raise FormatError(f"{spec['name']} 的回應沒有資料")
    try:
        prev = _coverage(key, old) if old is not None else {}
    except FormatError:
        prev = {}
    for col, o in prev.items():
        n = new.get(col)
        if o is None or n is None:
            continue
        if n[1] < o[1] or (not spec.get("rolling") and (n[0] > o[0] or n[2] < (1 - SHRINK_MAX) * o[2])):
            raise Rejected(f"{spec['name']} 新回應比舊快取短（{col}：{n[0]}～{n[1]} {n[2]} 筆；舊 {o[0]}～{o[1]} {o[2]} 筆）")


def _cache_ok(key, path, row, floors=True):
    """快取檔是不是完好：和 meta.json 當初記下的雜湊相同就是；不同或沒有記錄可比時，看它現在還過不過得了 _validate（解析得出來、筆數夠）。"""
    try:
        body = path.read_bytes()
    except OSError:
        return False
    if row.get("sha256") and hashlib.sha256(body).hexdigest() == row["sha256"]:
        return True
    try:
        _validate(key, body, None, floors)
        return True
    except FormatError:
        return False


def _pink_url(raw):
    """Pink Sheet 的檔案網址：先用每日更新記在 data/raw/series.json 的 pink_url（它每天會重新找最新連結），沒有才用已知連結。
    只認 https、.xlsx 結尾、世界銀行網域（PINK_HOST）的網址；其他一律不用。"""
    try:
        u = json.loads((pathlib.Path(raw) / "series.json").read_text(encoding="utf-8")).get("pink_url")
        host = (urllib.parse.urlparse(u).hostname or "") if isinstance(u, str) else ""
        if isinstance(u, str) and u.startswith("https://") and u.endswith(".xlsx") and (host == PINK_HOST or host.endswith("." + PINK_HOST)):
            return u
    except (OSError, ValueError, AttributeError):
        pass
    return PINK_FALLBACK


def source_url(key, now, raw=RAW):
    spec = SRC[key]
    if spec["kind"] == "yahoo":
        return YAHOO_URL.format(sym=urllib.parse.quote(spec["sym"]), p2=int(now.timestamp()) + 86400)
    if spec["kind"] == "wb":
        return WB_URL.format(ind=spec["ind"], year=now.year + 1)
    if spec["kind"] == "cbc":
        return CBC_URL.format(name=spec["table"])
    if spec["kind"] == "pink":
        return _pink_url(raw)
    return spec["url"]


def _age_h(meta_row, path, now):
    try:
        at = dt.datetime.fromisoformat(meta_row["fetched_at"])
    except (KeyError, TypeError, ValueError):
        at = dt.datetime.fromtimestamp(path.stat().st_mtime, TPE)
    return (now - at).total_seconds() / 3600


def refresh(cache=CACHE, raw=RAW, getter=None, now=None, log=print, only=None, force=False, sleep=time.sleep, clock=time.monotonic, budget=FETCH_BUDGET,
            floors=True, rejected=None):
    """更新過期的原始快取。每個來源最多一次請求（不重試）；抓回來的內容通過 _validate 才取代舊檔（原子寫入）。
    快取還沒過期、但檔案已經壞了（_cache_ok：和當初存下來的不一樣，而且解析不了或筆數不夠）也重抓——不然壞檔要等到過期才有機會換掉。
    失敗只記在 meta.json（tried_at、error），RETRY_H 小時內不再試；整體超過 budget 秒就停，剩下的下次再更新。回傳 [(鍵, 錯誤訊息)]。
    rejected（清單）：新回應被 _validate 判定「比舊快取短或數值可疑」而沒有採用的來源，會另外加進這個清單 [(鍵, 訊息)]。"""
    cache = pathlib.Path(cache)
    getter = getter or _real_get
    now = now or dt.datetime.now(TPE)
    meta = _load_meta(cache)
    errs, n, t0 = [], 0, clock()
    for key, spec in SRC.items():
        if only and key not in only:
            continue
        if clock() - t0 > budget:
            log(f"[longview] 更新原始快取已超過 {budget} 秒，剩下的來源下次再更新")
            break
        p = cache / spec["file"]
        row = meta.get(key) or {}
        if p.exists() and not force:
            if (spec["max_age_h"] is None or _age_h(row, p, now) <= spec["max_age_h"]) and _cache_ok(key, p, row, floors):
                continue
        if not force and p.exists() and row.get("tried_at") and row.get("error"):  # 快取檔不在就一定要抓（照說明刪檔後要能馬上重抓）
            try:
                if (now - dt.datetime.fromisoformat(row["tried_at"])).total_seconds() < RETRY_H * 3600:
                    continue
            except (TypeError, ValueError):
                pass
        url = source_url(key, now, raw)
        if n:
            sleep(FETCH_GAP)
        n += 1
        try:
            body = getter(url)
            _validate(key, body, p.read_bytes() if p.exists() else None, floors)
        except Exception as e:  # noqa: BLE001 - 單一來源失敗不擋其他來源
            msg = f"{type(e).__name__}: {e}"[:300]
            meta[key] = dict(row, tried_at=now.isoformat(timespec="seconds"), error=msg)
            if not spec.get("optional"):
                errs.append((key, msg))
                if isinstance(e, Rejected) and rejected is not None:
                    rejected.append((key, str(e)[:300]))
            log(f"[longview] 警告：{spec['name']} 更新失敗，沿用快取：{msg}")
            _save_meta(cache, meta)
            continue
        _write_atomic(p, body)
        meta[key] = dict(url=url, fetched_at=now.isoformat(timespec="seconds"), bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
        _save_meta(cache, meta)
        log(f"[longview] 更新 {spec['file']}（{len(body):,} bytes）")
    return errs


def stale_problems(cache=CACHE, now=None):
    """快取太久沒更新成功的來源（超過各自的 stale_h）→ [訊息]。呼叫端把它記進 SOFT_FAILS。"""
    cache = pathlib.Path(cache)
    now = now or dt.datetime.now(TPE)
    meta = _load_meta(cache)
    out = []
    for key, spec in SRC.items():
        p = cache / spec["file"]
        if spec["stale_h"] is None or not p.exists():
            continue
        row = meta.get(key) or {}
        age = _age_h(row, p, now)
        if age > spec["stale_h"]:
            out.append(f"{spec['name']} 已 {age / 24:.0f} 天沒有更新成功" + (f"（最後錯誤：{row['error']}）" if row.get("error") else ""))
    return out


# ───────────────────────── 美國財政部每日殖利率（一年一個檔） ─────────────────────────

def ust_path(cache, year):
    return pathlib.Path(cache) / UST_FILE.format(year=year)


def _ust_rows_min(year, now_year, floors):
    """筆數下限：已經走完的年份 UST_MIN_ROWS；今年（可能才開始）至少 1 筆；自我測試的合成資料（floors=False）至少 1 筆。"""
    return UST_MIN_ROWS if floors and year < now_year else 1


def _validate_ust(year, body, old=None, floors=True, now_year=None):
    """財政部年檔：解析得出來、每一列都是那一年、2 年與 10 年都有夠多筆，才取代舊快取。
    和舊快取比（舊快取自己解析不了就當成沒有）：起始日不能變晚、最後一天不能倒退、筆數不能少超過 SHRINK_MAX、
    同一天的殖利率差超過 UST_OVERLAP_MAX 個百分點 → Rejected（來源一個錯的值就會造出假的變動）。"""
    now_year = now_year or dt.datetime.now(TPE).year
    new = parse_ust(body, year)
    need = _ust_rows_min(year, now_year, floors)
    for c in UST_COLS:
        if len(new[c]) < need:
            raise FormatError(f"財政部 {year} 年「{c}」只有 {len(new[c])} 筆（至少要 {need} 筆）")
    try:
        prev = parse_ust(old, year) if old is not None else None
    except FormatError:
        prev = None
    if not prev:
        return new
    for c in UST_COLS:
        o, n = prev[c], new[c]
        if not o:
            continue
        if n[-1][0] < o[-1][0] or n[0][0] > o[0][0] or len(n) < (1 - SHRINK_MAX) * len(o):
            raise Rejected(f"財政部 {year} 年「{c}」新回應比舊快取短（{n[0][0]}～{n[-1][0]} {len(n)} 筆；舊 {o[0][0]}～{o[-1][0]} {len(o)} 筆）")
        od = dict(o)
        far = [(d, od[d], v) for d, v in n if d in od and abs(v - od[d]) > UST_OVERLAP_MAX + 1e-9]
        if far:
            raise Rejected(f"財政部 {year} 年「{c}」有 {len(far)} 天和舊快取差超過 {UST_OVERLAP_MAX:g} 個百分點"
                           f"（例 {far[0][0]}：舊 {far[0][1]:.2f}、新 {far[0][2]:.2f}），可能是來源資料有錯")
    return new


def _ust_ok(year, path, row, floors, now_year):
    try:
        body = path.read_bytes()
    except OSError:
        return False
    if row.get("sha256") and hashlib.sha256(body).hexdigest() == row["sha256"]:
        return True
    try:
        _validate_ust(year, body, None, floors, now_year)
        return True
    except FormatError:
        return False


def ust_plan(cache=CACHE, now=None, meta=None, floors=True):
    """這次要抓哪些年份 → [(年, 原因)]，新的年份在前（時間預算不夠時先顧今年）。
    今年：檔案超過 UST_MAX_AGE_H 小時就重抓；1 月 1～UST_JAN_DAYS 日也重抓去年（年底最後幾天的值）；
    其他過去的年份只有檔案不在或壞掉才抓（已經走完的年份不會再變，不重抓）。"""
    cache = pathlib.Path(cache)
    now = now or dt.datetime.now(TPE)
    meta = _load_meta(cache) if meta is None else meta
    out = []
    for y in range(now.year, UST_FROM - 1, -1):
        p, row = ust_path(cache, y), meta.get(f"ust_{y}") or {}
        if not p.exists():
            out.append((y, "missing"))
        elif not _ust_ok(y, p, row, floors, now.year):
            out.append((y, "broken"))
        elif (y == now.year or (y == now.year - 1 and now.month == 1 and now.day <= UST_JAN_DAYS)) and _age_h(row, p, now) > UST_MAX_AGE_H:
            out.append((y, "stale"))
    return out


def refresh_ust(cache=CACHE, getter=None, now=None, log=print, sleep=time.sleep, clock=time.monotonic, budget=UST_BUDGET, floors=True, rejected=None):
    """更新財政部年檔（ust_plan 列出的年份）。每個年份最多一次請求、不重試；兩次請求之間 sleep(FETCH_GAP)；
    失敗只記在 meta.json（ust_YYYY 的 tried_at、error），RETRY_H 小時內不再試；超過 budget 秒就停。回傳 [(鍵, 錯誤訊息)]。
    抓不到就沿用快取，不讓整個時間軸失敗。"""
    cache = pathlib.Path(cache)
    getter = getter or _real_get
    now = now or dt.datetime.now(TPE)
    meta = _load_meta(cache)
    errs, n, t0 = [], 0, clock()
    for y, _why in ust_plan(cache, now, meta, floors):
        if clock() - t0 > budget:
            log(f"[longview] 更新財政部殖利率已超過 {budget} 秒，剩下的年份下次再更新")
            break
        key, p = f"ust_{y}", ust_path(cache, y)
        row = meta.get(key) or {}
        if row.get("tried_at") and row.get("error"):
            try:
                if (now - dt.datetime.fromisoformat(row["tried_at"])).total_seconds() < RETRY_H * 3600:
                    continue
            except (TypeError, ValueError):
                pass
        url = UST_URL.format(year=y)
        if n:
            sleep(FETCH_GAP)
        n += 1
        try:
            body = getter(url)
            _validate_ust(y, body, p.read_bytes() if p.exists() else None, floors, now.year)
        except Exception as e:  # noqa: BLE001 - 單一年份失敗不擋其他年份
            msg = f"{type(e).__name__}: {e}"[:300]
            meta[key] = dict(row, tried_at=now.isoformat(timespec="seconds"), error=msg)
            errs.append((key, msg))
            if isinstance(e, Rejected) and rejected is not None:
                rejected.append((key, str(e)[:300]))
            log(f"[longview] 警告：財政部 {y} 年的殖利率更新失敗，沿用快取：{msg}")
            _save_meta(cache, meta)
            continue
        _write_atomic(p, body)
        meta[key] = dict(url=url, fetched_at=now.isoformat(timespec="seconds"), bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
        _save_meta(cache, meta)
        log(f"[longview] 更新 {p.name}（{len(body):,} bytes）")
    return errs


def import_ust_seed(cache=CACHE, log=print, now=None):
    """一次性：把 cache/ust_seed/yYYYY.csv（主 session 先抓好的財政部年檔）匯入成正式快取 ust_YYYY.csv。
    每個檔先過 _validate_ust（和既有快取比）；已經一樣的跳過；比既有快取短或數值可疑的不匯入。meta 記下來源檔的修改時間當抓取時間。
    回傳 (匯入幾個, [(檔名, 原因)] 沒有匯入的)。"""
    cache = pathlib.Path(cache)
    now = now or dt.datetime.now(TPE)
    meta = _load_meta(cache)
    done, skipped = 0, []
    for f in sorted((cache / UST_SEED).glob("y*.csv")):
        m = re.fullmatch(r"y(\d{4})\.csv", f.name)
        if not m:
            skipped.append((f.name, "檔名不是 yYYYY.csv"))
            continue
        y = int(m.group(1))
        if not UST_FROM <= y <= now.year:
            skipped.append((f.name, f"年份不在 {UST_FROM}～{now.year}"))
            continue
        body, dest = f.read_bytes(), ust_path(cache, y)
        if dest.exists() and dest.read_bytes() == body:
            skipped.append((f.name, "已經匯入過"))
            continue
        try:
            _validate_ust(y, body, dest.read_bytes() if dest.exists() else None, True, now.year)
        except FormatError as e:
            skipped.append((f.name, str(e)[:200]))
            continue
        _write_atomic(dest, body)
        at = dt.datetime.fromtimestamp(f.stat().st_mtime, TPE).isoformat(timespec="seconds")
        meta[f"ust_{y}"] = dict(url=UST_URL.format(year=y), fetched_at=at, bytes=len(body), sha256=hashlib.sha256(body).hexdigest(), note="從 ust_seed 匯入")
        done += 1
    _save_meta(cache, meta)
    log(f"[longview] 財政部殖利率：匯入 {done} 個年檔" + (f"；沒有匯入 {len(skipped)} 個（" + "；".join(f"{a} {b}" for a, b in skipped[:5]) + "）" if skipped else ""))
    return done, skipped


def load_ust(cache=CACHE, today=None):
    """讀財政部年檔（只讀檔）→ ({欄名: (日期[], 殖利率[])}, 提醒[])。檔案不在或讀不了只寫提醒（那條線少一段），不拋例外。"""
    cache = pathlib.Path(cache)
    today = today or dt.datetime.now(TPE).date()
    acc = {c: [] for c in UST_COLS}
    missing, broken = [], []
    for y in range(UST_FROM, today.year + 1):
        p = ust_path(cache, y)
        if not p.exists():
            if not (y == today.year and today.month == 1):            # 1 月還沒有今年的檔是正常的
                missing.append(y)
            continue
        try:
            got = parse_ust(p.read_bytes(), y)
        except (OSError, FormatError):
            broken.append(y)
            continue
        for c in UST_COLS:
            acc[c].extend(got[c])
    warns = []
    if missing:
        span = f"{missing[0]}～{missing[-1]} 年（共 {len(missing)} 年）" if len(missing) > 1 else f"{missing[0]} 年"
        warns.append(f"美國財政部的每日殖利率缺 {span} 的資料，美國 2 年殖利率與 10 年期交叉核對少了這幾年")
    if broken:
        warns.append(f"美國財政部 {'、'.join(map(str, broken))} 年的每日殖利率檔這次讀不了，美國 2 年殖利率少了這幾年")
    out = {}
    for c, rows in acc.items():
        rows.sort()
        out[c] = ([d for d, _v in rows], [v for _d, v in rows])
    return out, warns


def ust_stale(cache=CACHE, now=None):
    """財政部最新一天距今超過 UST_STALE_DAYS 天 → [訊息]（看內容，不看抓取時間：抓得到但來源停更也算）。完全沒有年檔時不在這裡回報（load_ust 會寫提醒）。"""
    now = now or dt.datetime.now(TPE)
    have = sorted(int(m.group(1)) for f in pathlib.Path(cache).glob("ust_*.csv") if (m := re.fullmatch(r"ust_(\d{4})\.csv", f.name)))
    if not have:
        return []
    try:
        got = parse_ust(ust_path(cache, have[-1]).read_bytes(), have[-1])
        last = max(d for c in UST_COLS for d, _v in got[c])
    except (OSError, FormatError, ValueError):
        return [f"美國財政部 {have[-1]} 年的每日殖利率檔讀不了"]
    age = (now.date() - dt.date.fromisoformat(last)).days
    return [f"美國財政部每日殖利率只到 {last}，已 {age} 天沒有更新"] if age > UST_STALE_DAYS else []


def xcheck_10y(tnx, ust10, last_month, thr=XCHECK_THR):
    """10 年期交叉核對：Yahoo ^TNX（① 債市畫的那條）和財政部 10 Yr，同月月底值（各取那個月最後一個有值的日子）差超過 thr 個百分點的月份列出來。
    tnx、ust10＝(日期[], 殖利率[])。差＝Yahoo − 財政部（百分點）。"""
    a = month_end(*tnx, last_month) if tnx and tnx[0] else {}
    b = month_end(*ust10, last_month) if ust10 and ust10[0] else {}
    rows = [(m, a[m][0], b[m][0], a[m][0] - b[m][0]) for m in sorted(set(a) & set(b))]
    over = sorted((x for x in rows if abs(x[3]) > thr + 1e-9), key=lambda x: (-abs(x[3]), x[0]))
    return dict(id="us10y", name="美國 10 年殖利率", a="Yahoo Finance ^TNX", b="美國財政部 10 Yr", thr=thr, n=len(rows),
                first=rows[0][0] if rows else None, last=rows[-1][0] if rows else None,
                max_abs=r(max((abs(x[3]) for x in rows), default=None), 3), n_over=len(over),
                over=[dict(m=m, yahoo=r(x, 3), treasury=r(y, 3), diff=r(d, 3)) for m, x, y, d in over[:XCHECK_LIST]],
                note=f"兩個來源的美國 10 年殖利率每月月底值互相核對：差超過 {thr:g} 個百分點的月份列出來。")


# ───────────────────────── 補充事件檔與每週討論設定 ─────────────────────────

EVENT_FIELDS = ("id", "date", "cat", "name", "note", "url", "source_quality", "quote")
IMPACT_FIELDS = ("event", "what", "usd_bn", "scope", "period", "source", "url", "source_quality", "quote")
EPISODE_FIELDS = ("trough", "name")


def _toml(path):
    import tomllib
    try:
        return tomllib.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise FormatError(f"{pathlib.Path(path).name} 的 TOML 語法錯誤：{e}") from None


def _iso_date(s):
    try:
        return dt.date.fromisoformat(s) if isinstance(s, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else None
    except ValueError:
        return None


def check_long_events(d, lib_ids, cats, today, name="long_events.toml"):
    """補充檔的內容（tomllib 解析後的 dict）→ (events, impacts, names)。names＝{谷底月份: 段名}（[[episode]]）。
    任何一筆格式錯就拋 FormatError（列出全部錯誤），不靜默略過。段名對不對得上規則算出的段不在這裡檢查（那會隨資料變，只寫提醒）。"""
    errs, events, impacts, names = [], [], [], {}
    if not isinstance(d, dict):
        raise FormatError(f"{name}：最外層不是表格")
    for k in d:
        if k not in ("event", "impact", "episode"):
            errs.append(f"不認得的區塊 [{k}]（只能有 [[event]]、[[impact]] 與 [[episode]]）")
    seen = set()
    for n, e in enumerate(d.get("event") or [], 1):
        wh = f"第 {n} 個 [[event]]"
        if not isinstance(e, dict):
            errs.append(f"{wh}：不是表格")
            continue
        wh += f"（{e.get('id', '?')}）"
        bad = [k for k in e if k not in EVENT_FIELDS]
        miss = [k for k in EVENT_FIELDS if k not in e]
        if bad or miss:
            errs.append(f"{wh}：" + "；".join(([f"不認得的欄位 {bad}"] if bad else []) + ([f"缺欄位 {miss}"] if miss else [])))
            continue
        if not all(isinstance(e[k], str) for k in EVENT_FIELDS):
            errs.append(f"{wh}：每一欄都要是文字")
            continue
        if not re.fullmatch(r"[a-z0-9][a-z0-9_]{0,39}", e["id"]):
            errs.append(f"{wh}：id 只能用小寫英文、數字、底線（40 字以內）")
        elif e["id"] in lib_ids:
            errs.append(f"{wh}：id 和事件庫（events.toml）的事件重複")
        elif e["id"] in seen:
            errs.append(f"{wh}：id 重複")
        seen.add(e["id"])
        day = _iso_date(e["date"])
        if day is None:
            errs.append(f"{wh}：date 要是存在的 \"YYYY-MM-DD\"，現在是 {e['date']!r}")
        elif day > today:
            errs.append(f"{wh}：date {e['date']} 晚於今天")
        elif e["date"] < EVENT_SINCE:
            errs.append(f"{wh}：date {e['date']} 早於 {EVENT_SINCE}（這份清單從 {EVENT_SINCE[:4]} 年起）")
        if e["cat"] not in cats:
            errs.append(f"{wh}：cat「{e['cat']}」不是事件庫的分類（{'、'.join(sorted(cats))}）")
        for k in ("name", "quote"):
            if not e[k].strip():
                errs.append(f"{wh}：{k} 不能是空白")
        if not e["url"].startswith("https://"):
            errs.append(f"{wh}：url 要是 https:// 開頭")
        if e["source_quality"] not in QUALITY:
            errs.append(f"{wh}：source_quality 只能是 {'／'.join(QUALITY)}")
        events.append({k: e[k] for k in EVENT_FIELDS})
    ids = set(lib_ids) | seen
    for n, x in enumerate(d.get("impact") or [], 1):
        wh = f"第 {n} 個 [[impact]]"
        if not isinstance(x, dict):
            errs.append(f"{wh}：不是表格")
            continue
        wh += f"（{x.get('event', '?')}）"
        bad = [k for k in x if k not in IMPACT_FIELDS]
        miss = [k for k in IMPACT_FIELDS if k not in x]
        if bad or miss:
            errs.append(f"{wh}：" + "；".join(([f"不認得的欄位 {bad}"] if bad else []) + ([f"缺欄位 {miss}"] if miss else [])))
            continue
        if not all(isinstance(x[k], str) for k in IMPACT_FIELDS if k != "usd_bn"):
            errs.append(f"{wh}：usd_bn 以外的欄位都要是文字")
            continue
        if x["event"] not in ids:
            errs.append(f"{wh}：event「{x['event']}」不是事件庫或本檔 [[event]] 的事件代碼")
        v = x["usd_bn"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
            errs.append(f"{wh}：usd_bn 要是大於 0 的數字（十億美元），現在是 {v!r}")
        for k in ("what", "scope", "period", "source", "quote"):
            if not x[k].strip():
                errs.append(f"{wh}：{k} 不能是空白")
        if not x["url"].startswith("https://"):
            errs.append(f"{wh}：url 要是 https:// 開頭")
        if x["source_quality"] not in QUALITY:
            errs.append(f"{wh}：source_quality 只能是 {'／'.join(QUALITY)}")
        impacts.append({k: x[k] for k in IMPACT_FIELDS})
    for n, x in enumerate(d.get("episode") or [], 1):
        wh = f"第 {n} 個 [[episode]]"
        if not isinstance(x, dict):
            errs.append(f"{wh}：不是表格")
            continue
        wh += f"（{x.get('trough', '?')}）"
        bad = [k for k in x if k not in EPISODE_FIELDS]
        miss = [k for k in EPISODE_FIELDS if k not in x]
        if bad or miss:
            errs.append(f"{wh}：" + "；".join(([f"不認得的欄位 {bad}"] if bad else []) + ([f"缺欄位 {miss}"] if miss else [])))
            continue
        if not all(isinstance(x[k], str) for k in EPISODE_FIELDS):
            errs.append(f"{wh}：每一欄都要是文字")
            continue
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", x["trough"]):
            errs.append(f"{wh}：trough 要是谷底月份 \"YYYY-MM\"，現在是 {x['trough']!r}")
        elif x["trough"] in names:
            errs.append(f"{wh}：trough {x['trough']} 重複")
        if not x["name"].strip():
            errs.append(f"{wh}：name 不能是空白")
        names[x["trough"]] = x["name"].strip()
    if errs:
        raise FormatError(f"{name} 格式錯誤（{len(errs)} 處）：" + "；".join(errs))
    return events, impacts, names


def load_long_events(path, lib_ids, cats, today):
    """讀補充檔。檔案不存在 → ([], [], {}, 警告)；格式錯 → 拋 FormatError。"""
    path = pathlib.Path(path)
    if not path.exists():
        return [], [], {}, "補充事件的資料檔這次讀不到：沒有補充事件、2005 年以前的外部估計與人工段名"
    ev, im, names = check_long_events(_toml(path), lib_ids, cats, today, path.name)
    return ev, im, names, None


def check_schedule(d, name="long_schedule.toml"):
    """每週討論設定 → dict(start, done)。start：第 1 週的星期一（空字串＝未設定）；done：已討論的段代碼（例 "ep2009-03"）。格式錯拋 FormatError。
    這裡只檢查代碼的樣子：對不上任何一段的代碼在整理時寫進 quality.warnings、略過，不報錯
    （進行中那一段的代碼會隨谷底月份改變；報錯的話整個分頁會卡在上一次的結果）。"""
    errs = []
    if not isinstance(d, dict):
        raise FormatError(f"{name}：最外層不是表格")
    for k in d:
        if k not in ("start", "done"):
            errs.append(f"不認得的設定 {k}（只能有 start 與 done）")
    start = d.get("start", "")
    if not isinstance(start, str):
        errs.append("start 要是文字（\"YYYY-MM-DD\" 或空字串）")
        start = ""
    elif start:
        day = _iso_date(start)
        if day is None:
            errs.append(f"start 要是存在的 \"YYYY-MM-DD\" 或空字串，現在是 {start!r}")
        elif day.weekday() != 0:
            errs.append(f"start {start} 不是星期一（第 1 週的星期一）")
    done = d.get("done", [])
    if not isinstance(done, list) or not all(isinstance(x, str) for x in done):
        errs.append("done 要是段代碼的清單")
        done = []
    else:
        odd = [x for x in done if not re.fullmatch(EP_ID, x)]
        if odd:
            errs.append(f"done 裡有不是段代碼的東西：{odd}（段代碼長得像 \"ep2009-03\"：ep＋谷底月份）")
        if len(set(done)) != len(done):
            errs.append("done 裡有重複的段代碼")
    if errs:
        raise FormatError(f"{name} 格式錯誤：" + "；".join(errs))
    return dict(start=start, done=list(done))


def load_schedule(path):
    path = pathlib.Path(path)
    if not path.exists():
        return dict(start="", done=[]), "每週討論的設定檔這次讀不到：開始日與已討論的段都當成沒有設定"
    return check_schedule(_toml(path), path.name), None


ANNUAL_FIELDS = ("year", "edition", "fj_buy_pct", "fj_sell_pct", "fi_buy_pct", "fi_sell_pct", "pct_exact", "turnover_k", "turnover_basis",
                 "buy_yi", "sell_yi", "net_yi", "err_yi", "sign_uncertain", "sign_note", "url", "url_turnover")


def annual_calc(x):
    """一年的外資交易比重與成交金額 → (買進, 賣出, 買賣超, 誤差上限)，新台幣億元、不四捨五入。純函式。
    年報的比重＝這類投資人的買進（或賣出）÷ 全體投資人的買進加賣出，所以金額＝比重 × 2 × 成交金額。
    誤差上限＝四個比重（僑外法人、僑外自然人 × 買、賣）各差 ANNUAL_PCT_HALF 個百分點時買賣超最多差多少；原檔有完整小數的年份是 0。"""
    t = x["turnover_k"] / 1e5                                     # 千元 → 億元
    buy = (x["fj_buy_pct"] + x["fi_buy_pct"]) / 100 * 2 * t
    sell = (x["fj_sell_pct"] + x["fi_sell_pct"]) / 100 * 2 * t
    err = 0.0 if x["pct_exact"] else 4 * ANNUAL_PCT_HALF / 100 * 2 * t
    return buy, sell, buy - sell, err


def check_tw_annual(d, name="tw_foreign_annual.toml"):
    """外資年度估計檔（tomllib 解析後的 dict）→ (rows, check)。格式錯、或檔裡寫的金額和比重換算出來的不一樣 → FormatError（列出全部錯誤）。"""
    errs, rows = [], []
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)  # noqa: E731
    if not isinstance(d, dict):
        raise FormatError(f"{name}：最外層不是表格")
    for k in d:
        if k not in ("check", "year"):
            errs.append(f"不認得的設定 {k}（只能有 check 與 [[year]]）")
    check = d.get("check", "")
    if not isinstance(check, str) or not check.strip():
        errs.append("check 要寫一句：這套換算拿有官方金額的年份對過的結果")
        check = ""
    seen = []
    for n, x in enumerate(d.get("year") or [], 1):
        wh = f"第 {n} 個 [[year]]"
        if not isinstance(x, dict):
            errs.append(f"{wh}：不是表格")
            continue
        wh += f"（{x.get('year', '?')}）"
        bad = [k for k in x if k not in ANNUAL_FIELDS]
        miss = [k for k in ANNUAL_FIELDS if k not in x]
        if bad or miss:
            errs.append(f"{wh}：" + "；".join(([f"不認得的欄位 {bad}"] if bad else []) + ([f"缺欄位 {miss}"] if miss else [])))
            continue
        e0 = len(errs)
        for k in ("year", "edition", "turnover_k"):
            if isinstance(x[k], bool) or not isinstance(x[k], int) or x[k] <= 0:
                errs.append(f"{wh}：{k} 要是正整數")
        for k in ("fj_buy_pct", "fj_sell_pct", "fi_buy_pct", "fi_sell_pct"):
            if not num(x[k]) or not 0 <= x[k] <= 50:
                errs.append(f"{wh}：{k} 要是 0～50 的數字（百分比）")
        for k in ("buy_yi", "sell_yi", "net_yi", "err_yi"):
            if not num(x[k]):
                errs.append(f"{wh}：{k} 要是數字（新台幣億元）")
        for k in ("pct_exact", "sign_uncertain"):
            if not isinstance(x[k], bool):
                errs.append(f"{wh}：{k} 要是 true 或 false")
        for k in ("turnover_basis", "sign_note", "url", "url_turnover"):
            if not isinstance(x[k], str):
                errs.append(f"{wh}：{k} 要是文字")
        if len(errs) > e0:
            continue
        if not ANNUAL_FROM <= x["year"] <= ANNUAL_TO:
            errs.append(f"{wh}：year 要在 {ANNUAL_FROM}～{ANNUAL_TO}（{BFI_MONTH_FROM[:4]} 年起有證交所的月資料，不用年度估計）")
        if x["year"] in seen:
            errs.append(f"{wh}：year 重複")
        seen.append(x["year"])
        if x["turnover_basis"] not in ANNUAL_BASIS:
            errs.append(f"{wh}：turnover_basis 只能是 {'／'.join(ANNUAL_BASIS)}")
        for k in ("url", "url_turnover"):
            if not x[k].startswith("https://"):
                errs.append(f"{wh}：{k} 要是 https:// 開頭")
        buy, sell, net, err = annual_calc(x)
        for k, v in (("buy_yi", buy), ("sell_yi", sell), ("net_yi", net), ("err_yi", err)):
            if abs(x[k] - v) > 0.5 + 1e-6:        # 檔裡寫的是四捨五入到億元的值
                errs.append(f"{wh}：{k} 寫 {x[k]}，但由比重與成交金額換算是 {v:.1f}（兩邊要一致）")
        if abs(net) <= err and not x["sign_uncertain"]:
            errs.append(f"{wh}：買賣超 {net:.1f} 不大於誤差上限 {err:.1f}，sign_uncertain 要是 true")
        if x["sign_uncertain"] and not x["sign_note"].strip():
            errs.append(f"{wh}：sign_uncertain 是 true 時 sign_note 要寫原因")
        rows.append(dict(x))
    if not errs and seen != sorted(seen):
        errs.append("[[year]] 要依年份由小到大排")
    if errs:
        raise FormatError(f"{name} 格式錯誤（{len(errs)} 處）：" + "；".join(errs))
    return rows, check.strip()


def load_tw_annual(path):
    """讀外資年度估計檔。檔案不存在 → ([], "", 警告)；格式錯 → 拋 FormatError。"""
    path = pathlib.Path(path)
    if not path.exists():
        return [], "", f"外資年度估計的資料檔這次讀不到：沒有 {ANNUAL_FROM}～{ANNUAL_TO} 年的外資年度估計"
    rows, check = check_tw_annual(_toml(path), path.name)
    return rows, check, None


def load_cs_impacts(path):
    """data/casestudy/impacts.json（唯讀）→ {事件代碼: [市值蒸發類的項目]}。檔案不在或壞掉 → {}。"""
    try:
        d = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        items = d.get("events", []) if isinstance(d, dict) else d
        out = {}
        for x in items:
            if not (isinstance(x, dict) and x.get("id")):
                continue
            rows = [i for i in (x.get("impacts") or []) if isinstance(i, dict) and i.get("kind") == "market_loss"]
            if rows:
                out[x["id"]] = rows
        return out
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def external_items(eid, impacts, cs_impacts):
    """一個事件的外部估計清單（補充檔在前、事件研究的在後；各自依金額由大到小）。"""
    out = []
    for x in impacts:
        if x["event"] == eid:
            out.append(dict(what=x["what"], usd_bn=r(x["usd_bn"], 1), scope=x["scope"], scope_label=SCOPE_LABEL.get(x["scope"], x["scope"]),
                            period=x["period"], as_of=None, range_bn=None, source=x["source"], url=x["url"], source_quality=x["source_quality"],
                            quality_label=QUALITY_LABEL.get(x["source_quality"], x["source_quality"]), quote=x["quote"], origin="long_events"))
    cs = []
    for i in cs_impacts.get(eid, []):
        v = i.get("usd_bn")
        v = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None
        rng = i.get("range_bn")
        rng = [r(a, 1) for a in rng] if isinstance(rng, list) and len(rng) == 2 and all(isinstance(a, (int, float)) for a in rng) else None
        q = i.get("source_quality")
        cs.append(dict(what=i.get("what") or "", usd_bn=r(v, 1), scope=None, scope_label=None, period=None,
                       as_of=str(i["as_of"]) if i.get("as_of") is not None else None, range_bn=rng, source=i.get("source") or "",
                       url=i.get("url") or None, source_quality=q, quality_label=QUALITY_LABEL.get(q, q), quote=None, origin="casestudy"))
    key = lambda x: -(x["usd_bn"] or 0)  # noqa: E731
    return sorted(out, key=key) + sorted(cs, key=key)


# ───────────────────────── 格式化（只用在說明句與 Markdown；site.json 的數字欄位都是未格式化的數字） ─────────────────────────

def f_tn(usd_bn):
    """十億美元 → 「1.61 兆美元」。"""
    return "—" if usd_bn is None else f"{usd_bn / 1000:,.2f} 兆美元"


def f_twd(yi):
    """億元 → 「2.35 兆元」（≥ 1 兆）或「3,456 億元」。"""
    if yi is None:
        return "—"
    return f"{yi / 10000:,.2f} 兆元" if abs(yi) >= 10000 else f"{yi:,.0f} 億元"


def f_pct(v, nd=2):
    return "—" if v is None else f"{v:.{nd}f}%"


def f_num(v, nd=2):
    return "—" if v is None else f"{v:,.{nd}f}"


# ───────────────────────── 一個事件的全部數字 ─────────────────────────

def _window_fields(dates, w, cap_pre, gdp, money):
    """drawdown() 的結果 → 兩個窗的網站欄位（四捨五入後）。money：'usd_bn'（cap_pre、gdp 單位十億美元）或 'twd_yi'（億元，沒有 GDP）。"""
    key = "loss_bn" if money == "usd_bn" else "loss_yi"
    loss60 = cap_pre * w["dd60"] if cap_pre is not None else None
    loss = cap_pre * w["dd"] if cap_pre is not None else None
    w60 = dict(dd_pct=rd(100 * w["dd60"], "pct"), low_date=dates[w["low_i"]] if w["low_i"] is not None else None,
               day=(w["low_i"] - w["i0"]) if w["low_i"] is not None else None, partial=w["n_after"] < WIN)
    w60[key] = rd(loss60, money)
    tr = dict(dd_pct=rd(100 * w["dd"], "pct"), date=dates[w["trough_i"]] if w["trough_i"] is not None else None,
              day=(w["trough_i"] - w["i0"]) if w["trough_i"] is not None else None,
              recovered=(w["rec_i"] is not None) if w["low_i"] is not None else None,
              recover_date=dates[w["rec_i"]] if w["rec_i"] is not None else None,
              recover_day=(w["rec_i"] - w["i0"]) if w["rec_i"] is not None else None,
              capped=w["capped"], open=w["open_"])
    tr[key] = rd(loss, money)
    if money == "usd_bn":
        w60["gdp_pct"] = rd(100 * loss60 / gdp, "pct") if loss60 is not None and gdp else None
        tr["gdp_pct"] = rd(100 * loss / gdp, "pct") if loss is not None and gdp else None
    return w60, tr


def event_row(ev, ctx):
    """一個事件 → (網站用的列, 原始數字 dbg)。ctx：idx（acwi／world 的 (日期, 收盤)）、wb_cap／wb_gdp（{年: 美元}）、
    twii（(日期, 收盤)）、tw_cap（{月: 百萬元}）、cascade（{代碼: (日期, 收盤)}）。"""
    day = ev["date"]
    which = "acwi" if day >= ACWI_FROM else "world"
    dates, closes = ctx["idx"][which]
    row = dict(id=ev["id"], date=day, name=ev["name"], cat=ev["cat"], cat_name=ctx["cats"].get(ev["cat"], ev["cat"]), note=ev.get("note") or "",
               approx=bool(ev.get("approx")), src=ev.get("src", "lib"), url=ev.get("url"), source_quality=ev.get("source_quality"),
               quote=ev.get("quote"), index=which, index_name=INDEX_NAME[which])
    dbg = dict(index=which)
    calc = {}
    w = drawdown(dates, closes, day) if dates else None
    if w is None:
        why = (f"{INDEX_NAME[which]} 的日線從 {dates[0]} 起，事件日之前沒有收盤" if dates and idx_before(dates, day) < 0
               else "事件日之後還沒有收盤" if dates else f"沒有 {INDEX_NAME[which]} 的日線")
        row.update(ok=False, why=why, pre_date=None, pre_close=None, base_year=None, base_cap_bn=None, base_close_date=None, base_close=None,
                   cap_pre_bn=None, cap_fallback=False, gdp_year=None, gdp_bn=None, w60=None, trough=None)
    else:
        i0, pre = w["i0"], w["pre"]
        base = base_value(ctx["wb_cap"], dates, day)
        gdp = annual_value(ctx["wb_gdp"], day)
        cap_pre = base[1] / 1e9 * pre / closes[base[2]] if base else None            # 十億美元
        gdp_bn = gdp[1] / 1e9 if gdp else None
        w60, tr = _window_fields(dates, w, cap_pre, gdp_bn, "usd_bn")
        w60["low_close"] = rd(closes[w["low_i"]], "close") if w["low_i"] is not None else None
        tr["close"] = rd(closes[w["trough_i"]], "close") if w["trough_i"] is not None else None
        row.update(ok=True, why=None if base else f"世界銀行沒有 {int(day[:4]) - 1} 年（或往前 {BASE_BACK} 年內）的全球市值，金額算不出來",
                   pre_date=dates[i0], pre_close=rd(pre, "close"),
                   base_year=base[0] if base else None, base_cap_bn=rd(base[1] / 1e9, "usd_bn") if base else None,
                   base_close_date=dates[base[2]] if base else None, base_close=rd(closes[base[2]], "close") if base else None,
                   cap_pre_bn=rd(cap_pre, "usd_bn"), cap_fallback=bool(base and base[0] != int(day[:4]) - 1),
                   gdp_year=gdp[0] if gdp else None, gdp_bn=rd(gdp_bn, "usd_bn"), w60=w60, trough=tr)
        dbg.update(w=w, dates=dates, closes=closes, base=base, gdp=gdp, cap_pre=cap_pre, gdp_bn=gdp_bn)
        nm = INDEX_NAME[which]
        if base:
            calc["cap"] = (f"世界銀行 {base[0]} 年底全球上市公司總市值 {f_tn(row['base_cap_bn'])} × {nm}（{dates[i0]} 收盤 {f_num(row['pre_close'])}"
                           f" ÷ {base[0]} 年最後一個收盤 {f_num(row['base_close'])}〔{dates[base[2]]}〕）＝{f_tn(row['cap_pre_bn'])}")
        if w["low_i"] is None:
            calc["w60"] = f"{nm}：事件日起 {WIN} 個交易日內的收盤都沒有低於事件前收盤 {f_num(row['pre_close'])}（{dates[i0]}），跌幅記為 0"
            calc["trough"] = calc["w60"]
        else:
            calc["w60"] = (f"{nm}：{dates[i0]} 收盤 {f_num(row['pre_close'])} → {w60['low_date']} 收盤 {f_num(w60['low_close'])}"
                           f"（事件日起第 {w60['day']} 個交易日），跌 {f_pct(w60['dd_pct'])}"
                           + (f"；{f_tn(row['cap_pre_bn'])} × {f_pct(w60['dd_pct'])}＝{f_tn(w60['loss_bn'])}" if cap_pre is not None else "")
                           + (f"（事件後只有 {w['n_after']} 個交易日，還沒滿 {WIN} 個）" if w60["partial"] else ""))
            end = (f"{tr['recover_date']} 收盤回到事件前收盤以上（第 {tr['recover_day']} 個交易日）" if tr["recovered"]
                   else f"看滿 {CAP} 個交易日都沒有收回" if tr["capped"] else f"到 {dates[-1]} 還沒有收回（資料還在走）")
            calc["trough"] = (f"{nm}：{dates[i0]} 收盤 {f_num(row['pre_close'])} → {tr['date']} 收盤 {f_num(tr['close'])}"
                              f"（第 {tr['day']} 個交易日），跌 {f_pct(tr['dd_pct'])}；{end}"
                              + (f"；{f_tn(row['cap_pre_bn'])} × {f_pct(tr['dd_pct'])}＝{f_tn(tr['loss_bn'])}" if cap_pre is not None else ""))
        if gdp:
            calc["gdp"] = f"占全球 GDP＝影響市值 ÷ 世界銀行 {gdp[0]} 年全球 GDP {f_tn(row['gdp_bn'])}"
    # 台股
    td, tc = ctx["twii"]
    tw = None
    twd = drawdown(td, tc, day) if td else None
    if twd is None:
        why = (f"台灣加權指數日線從 {td[0]} 起，這個事件之前沒有收盤" if td and idx_before(td, day) < 0
               else "事件日之後還沒有收盤" if td else "沒有台灣加權指數日線")
        tw = dict(ok=False, why=why)
    else:
        tb = tw_base(ctx["tw_cap"], td, day)
        if tb is None:
            tw = dict(ok=False, why=f"事件前一個月（{month_add(day[:7], -1)}，或往前 {TW_BASE_BACK} 個月內）沒有央行的上市總市值或加權指數收盤")
        else:
            cap_yi = tb[1] / 100 * twd["pre"] / tc[tb[2]]                           # 百萬元 → 億元
            t60, ttr = _window_fields(td, twd, cap_yi, None, "twd_yi")
            t60["low_close"] = rd(tc[twd["low_i"]], "close") if twd["low_i"] is not None else None
            ttr["close"] = rd(tc[twd["trough_i"]], "close") if twd["trough_i"] is not None else None
            tw = dict(ok=True, why=None, pre_date=td[twd["i0"]], pre_close=rd(twd["pre"], "close"), base_month=tb[0],
                      base_cap_yi=rd(tb[1] / 100, "twd_yi"), base_close_date=td[tb[2]], base_close=rd(tc[tb[2]], "close"),
                      cap_pre_yi=rd(cap_yi, "twd_yi"), cap_fallback=tb[0] != month_add(day[:7], -1), w60=t60, trough=ttr)
            calc["tw"] = (f"央行 {tb[0]} 月底上市股票總市值 {f_twd(tw['base_cap_yi'])} × 加權指數（{tw['pre_date']} 收盤 {f_num(tw['pre_close'])}"
                          f" ÷ {tb[0]} 最後一個收盤 {f_num(tw['base_close'])}〔{tw['base_close_date']}〕）＝{f_twd(tw['cap_pre_yi'])}；"
                          + (f"{WIN} 日內跌 {f_pct(t60['dd_pct'])}（{t60['low_date']}）＝{f_twd(t60['loss_yi'])}，"
                             f"到谷底跌 {f_pct(ttr['dd_pct'])}（{ttr['date']}）＝{f_twd(ttr['loss_yi'])}" if twd["low_i"] is not None
                             else f"事件日起 {WIN} 個交易日內沒有低於事件前收盤，跌幅記為 0"))
            dbg.update(tw=twd, tw_dates=td, tw_closes=tc, tw_base=tb, tw_cap_yi=cap_yi)
    row["tw"] = tw
    # 四大市場同期變動
    mv, mv_why, mv_raw = {}, {}, {}
    for key, sym, unit, _nm in MOVES:
        sd, sc = move_series(ctx, sym)
        v, why, raw = move_after(sd, sc, day, unit)
        mv[key] = rd(v, "bp" if unit == "bp" else "pct")
        if why:
            mv_why[key] = why
        mv_raw[key] = raw
    row["moves"] = dict(mv, why=mv_why)
    dbg["moves"] = mv_raw
    row["calc"] = calc
    return row, dbg


# ───────────────────────── 一段的全部數字 ─────────────────────────

def episode_row(ep, line, ctx):
    """一段 → (網站用的列, 原始數字 dbg)。ep：find_episodes() 的一段（已經有 id）；line：splice_line() 的結果；ctx 同 event_row。
    名字、段內事件、外部估計、名次由 build_events 之後補上。"""
    dates, closes, which, raw = line["dates"], line["closes"], line["which"], line["raw"]
    p, t, rec = ep["p"], ep["t"], ep["rec"]
    pday, tday = dates[p], dates[t]
    nm = INDEX_NAME[which[p]]
    base = base_value(ctx["wb_cap"], dates, pday)
    gdp = annual_value(ctx["wb_gdp"], pday)
    cap = base[1] / 1e9 * closes[p] / closes[base[2]] if base else None                # 十億美元
    loss = cap * ep["dd"] if cap is not None else None
    gdp_bn = gdp[1] / 1e9 if gdp else None
    row = dict(id=ep["id"], name=None, named=False, peak_date=pday, peak_close=rd(closes[p], "close"), peak_raw=rd(raw[p], "close"),
               trough_date=tday, trough_close=rd(closes[t], "close"), trough_raw=rd(raw[t], "close"), dd_pct=rd(100 * ep["dd"], "pct"),
               days=t - p, cal_days=(dt.date.fromisoformat(tday) - dt.date.fromisoformat(pday)).days,
               recovered=rec is not None, recover_date=dates[rec] if rec is not None else None, recover_days=(rec - p) if rec is not None else None,
               open=rec is None, depth=ep["depth"], parent=ep["parent"]["id"] if ep["parent"] else None,
               index=which[p], index_name=nm, trough_index=which[t],
               base_year=base[0] if base else None, base_cap_bn=rd(base[1] / 1e9, "usd_bn") if base else None,
               base_close_date=dates[base[2]] if base else None, base_close=rd(closes[base[2]], "close") if base else None,
               cap_peak_bn=rd(cap, "usd_bn"), cap_fallback=bool(base and base[0] != int(pday[:4]) - 1), loss_bn=rd(loss, "usd_bn"),
               gdp_year=gdp[0] if gdp else None, gdp_bn=rd(gdp_bn, "usd_bn"),
               gdp_pct=rd(100 * loss / gdp_bn, "pct") if loss is not None and gdp_bn else None,
               why=None if base else f"世界銀行沒有 {int(pday[:4]) - 1} 年（或往前 {BASE_BACK} 年內）的全球市值，或指數那一年沒有收盤，金額算不出來")
    dbg = dict(kind="episode", ep=ep, line=line, base=base, gdp=gdp, cap=cap, loss=loss, gdp_bn=gdp_bn)

    def shown(i):                  # 說明句裡的收盤：MSCI World 那一段另外寫出原始收盤
        v = f_num(rd(closes[i], "close"))
        return v + (f"（MSCI World 原始收盤 {f_num(rd(raw[i], 'close'))} × {line['k']:.{ROUND['scale']}f}）" if which[i] == "world" else "")
    calc = dict(
        index=(f"全球指數是接起來的一條線：{line['join']}（含）以前用 MSCI World 乘上 {line['k']:.{ROUND['scale']}f}"
               f"（讓它在 {line['join']} 和 MSCI ACWI 相等），之後用 MSCI ACWI。這一段的高點在 {pday}，用的是 {nm}"
               + (f"；谷底在 {tday}，已經換成 {INDEX_NAME[which[t]]}" if which[t] != which[p] else "") + "。"),
        dd=(f"{nm}：{pday} 收盤 {shown(p)}（到那天為止的最高收盤）→ {tday} 收盤 {shown(t)}"
            f"（回到高點以前的最低收盤；高點後第 {t - p} 個交易日），跌 {f_pct(row['dd_pct'])}"),
        recover=(f"{dates[rec]} 收盤 {shown(rec)}，回到高點收盤以上（高點後第 {rec - p} 個交易日）" if rec is not None
                 else f"到 {dates[-1]} 還沒有回到高點（進行中）：谷底是到目前為止的最低收盤，之後還會變"))
    if base:
        calc["cap"] = (f"高點全球市值＝世界銀行 {base[0]} 年底全球上市公司總市值 {f_tn(row['base_cap_bn'])} × 指數（{pday} 高點收盤 {f_num(row['peak_close'])}"
                       f" ÷ {base[0]} 年最後一個收盤 {f_num(row['base_close'])}〔{dates[base[2]]}〕）＝{f_tn(row['cap_peak_bn'])}")
        calc["loss"] = f"蒸發市值＝高點全球市值 {f_tn(row['cap_peak_bn'])} × 跌幅 {f_pct(row['dd_pct'])}＝{f_tn(row['loss_bn'])}"
        if gdp:
            calc["gdp"] = f"占全球 GDP＝蒸發市值 {f_tn(row['loss_bn'])} ÷ 世界銀行 {gdp[0]} 年全球 GDP {f_tn(row['gdp_bn'])}＝{f_pct(row['gdp_pct'])}"
    # 台股同期：全球高點日 → 全球谷底日
    td, tc = ctx["twii"]
    i, why_i = close_on(td, pday)
    j, why_j = close_on(td, tday)
    if i is None or j is None:
        tw = dict(ok=False, why="台灣加權指數" + (why_i or why_j))
    else:
        chg = tc[j] / tc[i] - 1
        tb = tw_base(ctx["tw_cap"], td, pday)
        cap_yi = tb[1] / 100 * tc[i] / tc[tb[2]] if tb else None                       # 百萬元 → 億元
        tw = dict(ok=True, why=None if tb else (f"高點前一個月（{month_add(pday[:7], -1)}，或往前 {TW_BASE_BACK} 個月內）沒有央行的上市總市值"
                                               f"或加權指數收盤（加權指數日線從 {td[0]} 起），只有漲跌 %、算不出金額"),
                  peak_date=td[i], peak_close=rd(tc[i], "close"), trough_date=td[j], trough_close=rd(tc[j], "close"), chg_pct=rd(100 * chg, "pct"),
                  base_month=tb[0] if tb else None, base_cap_yi=rd(tb[1] / 100, "twd_yi") if tb else None,
                  base_close_date=td[tb[2]] if tb else None, base_close=rd(tc[tb[2]], "close") if tb else None,
                  cap_peak_yi=rd(cap_yi, "twd_yi"), cap_fallback=bool(tb and tb[0] != month_add(pday[:7], -1)),
                  chg_yi=rd(cap_yi * chg, "twd_yi") if cap_yi is not None else None)
        calc["tw"] = (f"加權指數：{td[i]} 收盤 {f_num(tw['peak_close'])} → {td[j]} 收盤 {f_num(tw['trough_close'])}（全球高點日與谷底日，各取那天或之前最後一個收盤），"
                      f"{'漲' if chg >= 0 else '跌'} {f_pct(abs(tw['chg_pct']))}"
                      + (f"；高點那天的台股市值＝央行 {tb[0]} 月底上市股票總市值 {f_twd(tw['base_cap_yi'])} × 加權指數（{f_num(tw['peak_close'])}"
                         f" ÷ {tb[0]} 最後一個收盤 {f_num(tw['base_close'])}〔{tw['base_close_date']}〕）＝{f_twd(tw['cap_peak_yi'])}；"
                         f"市值變動＝{f_twd(tw['cap_peak_yi'])} × {tw['chg_pct']:+.2f}%＝{'增加' if chg >= 0 else '減少'} {f_twd(abs(tw['chg_yi']))}" if tb else ""))
        dbg.update(tw=dict(i=i, j=j, chg=chg, tb=tb, cap_yi=cap_yi), tw_dates=td, tw_closes=tc)
    row["tw"] = tw
    # 四大市場同期：全球高點日 → 全球谷底日
    mv, mv_why, mv_raw = {}, {}, {}
    for key, sym, unit, _nm in MOVES:
        sd, sc = move_series(ctx, sym)
        v, why, mraw = move_between(sd, sc, pday, tday, unit)
        mv[key] = rd(v, "bp" if unit == "bp" else "pct")
        if why:
            mv_why[key] = why
        mv_raw[key] = mraw
    row["moves"] = dict(mv, why=mv_why)
    calc["moves"] = f"全球高點日 {pday} 的收盤 → 全球谷底日 {tday} 的收盤（各市場取那天或之前最後一個收盤）"
    dbg["moves"] = mv_raw
    row["calc"] = calc
    return row, dbg


def auto_name(row):
    """沒有人工命名的段：自動產生的名字。"""
    return (f"{row['peak_date'][:7]}～{row['trough_date'][:7]} 全球股市下跌 {f_pct(row['dd_pct'], 1)}" + ("（進行中）" if row["open"] else ""))


def _ext_max(items):
    top = max((i for i in items if i["usd_bn"] is not None), key=lambda i: i["usd_bn"], default=None)
    if not top:
        return None
    out = dict(usd_bn=top["usd_bn"], source_quality=top["source_quality"], quality_label=top["quality_label"], scope_label=top["scope_label"], origin=top["origin"])
    if "event" in top:
        out["event"] = top["event"]
    return out


def build_events(events, ctx, impacts, cs_impacts, has_table, schedule, names):
    """全部事件與全部段 → (events 區塊, {事件代碼或段代碼: dbg}, 提醒[])。ctx 多一個 line（splice_line() 的結果）；names＝{谷底月份: 人工段名}。"""
    rows, dbg, warns = [], {}, []
    for ev in sorted(events, key=lambda e: (e["date"], e["id"])):
        row, d = event_row(ev, ctx)
        rows.append(row)
        dbg[ev["id"]] = d
    for x in rows:
        x["ext"] = external_items(x["id"], impacts, cs_impacts)
        x["ext_max"] = _ext_max(x["ext"])
        x["ext_n"] = len(x["ext"])
        x["has_table"] = x["id"] in has_table
    # 段：由接起來的那條線算
    line = ctx["line"]
    dates, closes = line["dates"], line["closes"]
    start = bisect.bisect_left(dates, EVENT_SINCE)
    jumps = [k for k in range(max(start, 1), len(closes)) if abs(closes[k] / closes[k - 1] - 1) > EP_JUMP_WARN]
    if jumps:
        warns.append(f"全球指數有 {len(jumps)} 天單日漲跌超過 {EP_JUMP_WARN * 100:g}%（"
                     + "、".join(f"{dates[k]} {100 * (closes[k] / closes[k - 1] - 1):+.1f}%" for k in jumps[:5]) + ("…" if len(jumps) > 5 else "")
                     + "），可能是來源資料有錯，段的日期與跌幅請核對")
    eps = episode_ids(dates, find_episodes(closes, start))
    for a, b in zip(eps, eps[1:]):                       # 依高點排序後，前一段的谷底一定在後一段的高點之前
        if a["t"] >= b["p"]:
            raise FormatError(f"段的高點～谷底區間重疊：{a['id']} 與 {b['id']}（規則算錯了，不輸出）")
    erows = []
    for ep in eps:
        row, d = episode_row(ep, line, ctx)
        erows.append(row)
        dbg[row["id"]] = d
    by_ep = {e["id"]: e for e in erows}
    # 段名：人工命名用谷底月份對上；同一個月有兩段時只給谷底較早的那一段
    used = set()
    for e in sorted(erows, key=lambda e: e["trough_date"]):
        m = e["trough_date"][:7]
        if m in names and m not in used:
            e["name"], e["named"] = names[m], True
            used.add(m)
        else:
            e["name"] = auto_name(e)
            warns.append(f"全球股市的一段下跌（{e['peak_date']} → {e['trough_date']}，跌 {f_pct(e['dd_pct'])}{'，進行中' if e['open'] else ''}）沒有人工命名，"
                         f"用自動產生的名字「{e['name']}」")
    for m in sorted(set(names) - used):
        warns.append(f"人工段名「{names[m]}」（寫的谷底月份是 {m}）對不上現在的任何一段，這個名字這次沒有用到（進行中那一段的谷底月份會隨資料改變）")
    for e in erows:
        if e["parent"]:
            par = by_ep[e["parent"]]
            e["calc"]["nest"] = (f"這一段發生在「{par['name']}」從谷底（{par['trough_date']}）回升、還沒回到高點（{par['peak_date']}）的途中，"
                                 f"所以另算一段（第 {e['depth']} 層）。")
    # 事件歸段
    where = assign_events([(x["id"], x["date"]) for x in rows], erows)
    pos = {e["id"]: e for e in eps}
    for e in erows:
        e["events"] = []
        dbg[e["id"]]["events"] = {}
    top, m = [None] * len(closes), None                  # top[k]＝這條線從 EVENT_SINCE 第一個收盤累計到第 k 天為止的最高收盤
    for k in range(start, len(closes)):
        m = closes[k] if m is None or closes[k] > m else m
        top[k] = m
    for x in rows:
        pre = idx_before(dates, x["date"])
        # 當時離高點：事件前收盤比「到那天為止的最高收盤」低多少 %（剛好就是最高收盤＝0）。每個事件都有，不管在不在某一段裡
        x["gap_pct"] = rd(100 * (1 - closes[pre] / top[pre]), "pct") if pre >= start else None
        dbg[x["id"]]["gap"] = dict(pre=pre, top=top[pre]) if pre >= start else None
        x["episode"] = where.get(x["id"])
        if x["episode"] is None:
            continue
        ep = pos[x["episode"]]
        lead_in = x["date"] <= dates[ep["p"]]
        before = None if lead_in or pre < 0 else 100 * (1 - closes[pre] / closes[ep["p"]])
        after = 100 * (1 - closes[ep["t"]] / closes[pre]) if pre >= 0 else None
        by_ep[x["episode"]]["events"].append(dict(id=x["id"], lead_in=lead_in, before_pct=rd(before, "pct"), after_pct=rd(after, "pct")))
        dbg[x["episode"]]["events"][x["id"]] = dict(pre=pre, before=before, after=after)
    by_ev = {x["id"]: x for x in rows}
    for e in erows:
        e["ext"] = [dict(i, event=m["id"]) for m in e["events"] for i in by_ev[m["id"]]["ext"]]
        e["ext_max"] = _ext_max(e["ext"])
        e["ext_n"] = len(e["ext"])
    # 排名與每週
    orders = dict(loss=order_by(erows, lambda x: x["loss_bn"]), gdp=order_by(erows, lambda x: x["gdp_pct"]), dd=order_by(erows, lambda x: x["dd_pct"]),
                  date=[x["id"] for x in sorted(erows, key=lambda x: (x["peak_date"], x["id"]))])
    unknown = [i for i in schedule["done"] if i not in by_ep]
    if unknown:
        warns.append(f"每週討論的設定裡，標成「已討論」的段有 {len(unknown)} 個對不上現在的任何一段（寫的谷底月份是 "
                     + "、".join(i[2:] for i in unknown) + "），這次略過。進行中那一段的谷底換了月份以後，原本的寫法就會對不上。")
    # 「已討論」只給開始日以前就討論過的段；進行中的段名次與谷底還會變，填了也不算（只提醒）
    for i in schedule["done"]:
        if i in by_ep and by_ep[i]["open"]:
            warns.append(f"每週討論的設定把還在進行中的一段（高點 {by_ep[i]['peak_date']}、目前谷底 {by_ep[i]['trough_date']}）標成「已討論」："
                         "進行中的段，名次與谷底之後都還會變，這次不當成已討論、照名次排進每週。")
    done = [i for i in schedule["done"] if i in by_ep and not by_ep[i]["open"]]
    weeks = assign_weeks(orders[RANK_BY], schedule["start"], set(done))
    for n, i in enumerate(orders[RANK_BY], 1):
        by_ep[i]["rank"] = n
        by_ep[i]["week"], by_ep[i]["week_start"] = weeks[i]
        by_ep[i]["done"] = i in done
    n_lib = sum(1 for x in rows if x["src"] == "lib")
    block = dict(
        params=dict(win=WIN, cap=CAP, acwi_from=ACWI_FROM, since=EVENT_SINCE, ep_min=EP_MIN, ep_lead_days=EP_LEAD_DAYS, ep_stale_days=EP_STALE_DAYS,
                    splice=dict(year=SPLICE_YEAR, date=line["join"], k=rd(line["k"], "scale"), world_close=rd(line["world_close"], "close"),
                                acwi_close=rd(line["acwi_close"], "close")), round=dict(ROUND)),
        rules=rules_text(), rules_event=rules_event_text(), limits=limits_text(), names_note="段名是人工命名，數字由規則算出。",
        cats=dict(ctx["cats"]), quality_label=dict(QUALITY_LABEL),
        n=len(rows), n_lib=n_lib, n_extra=len(rows) - n_lib, n_ep=len(erows),
        episodes=erows, orders=orders, others=[x["id"] for x in rows if x["episode"] is None], list=rows,
        rank_by=RANK_BY, schedule=dict(start=schedule["start"] or None, done=done, weeks=sum(1 for i in orders[RANK_BY] if i not in done)),
        moves=[dict(id=k, name=nm, unit="bp" if u == "bp" else "%") for k, _s, u, nm in MOVES])
    return block, dbg, warns


def rules_text():
    """段的規則文字：由常數產生（改常數，文字跟著變）。"""
    pct = f"{EP_MIN * 100:g}%"
    return [
        f"全球指數（接起來的一條線）：{SPLICE_YEAR} 年最後一個收盤（含）以前用 MSCI World（只含已開發市場），之後用 MSCI ACWI（含新興市場；{SPLICE_YEAR} 年才有）。"
        f"MSCI World 整條乘上一個固定的倍數（叫「接軌常數」），讓兩條線在 {SPLICE_YEAR} 年最後一個收盤相等。只用 {EVENT_SINCE[:4]} 年第一個收盤以後的部分。"
        "這條線只用來定日期與跌幅；每一段都標出高點那天用的是哪個指數。"
        "日線來源缺少部分美國假日的收盤，高點或谷底剛好落在那幾天時日期會差一天、跌幅略有出入。",
        f"一段＝收盤從高點跌 {pct} 以上（剛好 {pct} 也算；用沒有四捨五入的跌幅來比）。"
        f"高點＝從 {EVENT_SINCE[:4]} 年第一個收盤累計到那天為止的最高收盤（同樣高的取比較晚的那天）。",
        "谷底＝高點之後、第一次收盤回到高點（收盤 ≥ 高點收盤）之前的最低收盤（同樣低的取最早那天）。收回日＝第一次收盤 ≥ 高點收盤的那天；"
        "到資料結尾還沒回到就是「進行中」，谷底是到目前為止的最低點，之後還會變。",
        f"回升途中再跌：在「谷底 → 收回日」這段回升期間，把谷底當成新的起點重新累計最高；如果又從反彈的高點跌 {pct} 以上，另算一段，"
        "並標出它在哪一段的回升途中、是第幾層。一層一層做到沒有為止；高點 → 谷底的下跌期間內不再細分。"
        "這種段的收回日是回到它自己的反彈高點那天，最晚就是外層那一段的收回日。各段的「高點 → 谷底」互不重疊。",
        "高點全球市值＝世界銀行「全球上市公司總市值」高點那一年的前一年年底值 × 指數（高點收盤 ÷ 前一年最後一個收盤，用同一條接起來的線）；"
        f"前一年沒有值時最多往前找 {BASE_BACK} 年，並標出實際用的年份。蒸發市值＝高點全球市值 × 跌幅；占全球 GDP＝蒸發市值 ÷ 前一年全球 GDP（世界銀行）。"
        "占 GDP 用的是高點前一年的 GDP：高點落在年底或年初、前後只差幾週，分母就會差一年。",
        "台股同期＝全球高點日 → 全球谷底日，台灣加權指數的漲跌 %（各取那天或之前最後一個收盤；可以是正的）。"
        "台股市值變動＝高點那天的台股市值（央行統計的上市股票總市值，高點前一個月月底值 × 指數比例）× 這個漲跌 %，單位是新台幣。"
        f"前一個月沒有值時最多往前找 {TW_BASE_BACK} 個月，並標出實際用的月份。"
        "1990 年以前沒有加權指數日線，會標出原因。",
        "四大市場同期＝全球高點日的收盤 → 全球谷底日的收盤（各取那天或之前最後一個收盤）：S&P 500、美元指數、原油（WTI）、黃金是漲跌 %，"
        f"美國 2 年與 10 年殖利率是變動幾個基點（1 個基點＝0.01 個百分點；殖利率降＝債券價格漲）。台股與四大市場取到的收盤如果比那天早超過 {EP_STALE_DAYS} 天，當成沒有資料。",
        f"段內事件：事件日落在「高點前 {EP_LEAD_DAYS} 個日曆天 ～ 谷底日」的事件歸入這一段，每個事件列兩個數——"
        "「事件前已跌」＝高點收盤 → 事件前收盤跌了多少（事件在高點之前或當天就不算，標成「高點之前」）；"
        "「事件後到谷底再跌」＝事件前收盤 → 這一段谷底收盤再跌多少（負數＝事件前收盤比谷底還低）。"
        "一個事件最多屬於一段：事件日落在哪一段的高點～谷底就歸哪一段；都不在，才看是不是某一段高點前 "
        f"{EP_LEAD_DAYS} 天內（同時符合兩段時歸高點比較早的那一段）。",
        "段名是人工命名（用谷底月份對上規則算出的段），不影響任何數字。"
        "沒有人工命名的段自動叫「高點月份～谷底月份 全球股市下跌 x%」，進行中的加「（進行中）」。",
        "排名＝各段依占全球 GDP（蒸發市值 ÷ 前一年全球 GDP）由大到小；也可以改依蒸發市值（美元）、跌幅、日期排。每週討論一段，週次＝名次；"
        "設了開始日（第 1 週的星期一）就列出每一週的日期，並依今天的日期標出「本週」。"
        "「已討論」只標開始日以前就已經討論過的段，它們不佔週次。進行中的段，名次與週次之後還會變。"
        "不在任何一段裡的事件不排名、不給週次，另外列表。",
        "每一步都用沒有四捨五入的數字算，用畫面上的數字重算，末位可能差 0.01～0.02。",
    ]


def rules_event_text():
    """事件明細的算法（每個事件自己「從事件日起算」的兩個窗）：由常數產生。"""
    return [
        f"用哪個全球指數：事件日在 {ACWI_FROM} 以後用 MSCI ACWI（含新興市場），之前用 MSCI World（只含已開發市場；ACWI {SPLICE_YEAR} 年才有）。每個事件都標出用的是哪一個。",
        "事件前收盤＝事件日之前最後一個收盤。",
        "事件前全球市值＝世界銀行「全球上市公司總市值」前一年年底的值 × 指數（事件前收盤 ÷ 前一年最後一個收盤）。",
        f"{WIN} 日內＝事件日起 {WIN} 個交易日內的最低收盤，相對事件前收盤跌多少；沒有低於事件前收盤就是 0。",
        f"到谷底＝從 {WIN} 日內的低點繼續往後找，直到第一次收盤回到事件前收盤以上、或滿 {CAP} 個交易日（約 3 年）為止的最低收盤。"
        "同時列出谷底日、是第幾個交易日、有沒有收回、是不是被 3 年上限截斷。"
        f"{WIN} 日內沒有低於事件前收盤就不往後找，到谷底也是 0。",
        "影響市值＝事件前全球市值 × 跌幅（兩個窗各算一個）；占全球 GDP＝影響市值 ÷ 前一年全球 GDP（世界銀行）。",
        "台股：同樣兩個窗，用台灣加權指數日線與央行統計的上市股票總市值（事件前一個月月底值 × 指數比例），單位是新台幣。",
        f"四大市場同期變動＝事件日起第 {WIN} 個交易日（事件日算第 1 個；各市場用自己的交易日）的收盤相對事件前收盤："
        "S&P 500、美元指數、原油（WTI）、黃金是漲跌 %，美國 2 年與 10 年殖利率是變動幾個基點（殖利率降＝債券價格漲）。",
        "這些數字都從事件日起算，事件發生前已經跌掉的部分不算在內；排名不用它們，只放在事件明細裡參考。",
        f"當時離高點＝事件前收盤比「{EVENT_SINCE[:4]} 年第一個收盤起、到事件前收盤那天為止的最高收盤」低多少（用接起來的那條全球指數；事件前收盤剛好就是最高收盤時是 0）。"
        "每個事件都有這個數字；它只說明事件發生時全球股市離先前的高點多遠，不用來排名。",
    ]


def limits_text():
    """常駐限制（前端要一直顯示，不可以收起來）。"""
    return [
        "這些是估計值，不是精確數字：世界銀行只有每年年底的全球市值，系統用指數的漲跌比例推到高點那一天。",
        "只算股市，不含債市、房市、匯市的損失。",
        "名目金額偏重近年（市場變大了），所以排名用占全球 GDP 的比重，同時列出蒸發市值。",
        f"{ACWI_FROM[:4]} 年以前用的指數（MSCI World）只含已開發市場，震央在新興市場的下跌會被低估；世界銀行早年的全球市值涵蓋的國家也比較少。",
        "一段行情通常不只一個原因。系統只量這一段跌了多少；段名與段內列出的事件是幫助辨認，不代表整段跌幅由它們造成。",
        f"只有全球股市從高點跌 {EP_MIN * 100:g}% 以上才算一段。沒有落在任何一段裡的事件不排名，另外列表。",
        "外部估計的統計期間與範圍各不相同，只能並列參考，不能和系統估計直接比。",
    ]


# ───────────────────────── ① 四大市場 ─────────────────────────

def _series_map(spec, inp, last_month):
    """一條序列 → ({月: 值}, 口徑, 來源文字)。"""
    s = spec["src"]
    if s[0] == "yahoo":
        d, c = inp["idx"][s[1]]
        return {m: v for m, (v, _d) in month_end(d, c, last_month).items()}, "月底", SRC[s[1]]["name"].split("（")[0] + "（Yahoo Finance），取每月最後一個收盤"
    if s[0] == "cascade":
        d, c = inp["cascade"].get(s[1]) or ([], [])
        return ({m: v for m, (v, _d) in month_end(d, c, last_month).items()}, "月底",
                f"系統原有的每日收盤（Yahoo Finance，代碼 {s[1]}），取每月最後一個收盤")
    if s[0] == "ust":
        d, c = (inp.get("ust") or {}).get(s[1]) or ([], [])
        return ({m: v for m, (v, _d) in month_end(d, c, last_month).items()}, "月底",
                f"美國財政部每日殖利率曲線（Daily Treasury Par Yield Curve Rates，「{s[1]}」欄），取每月最後一個有值的日子")
    if s[0] == "cbc":
        vals = cbc_col(inp["cbc_fx"], s[1])
        out = {m: (1 / v if s[2] else v) for m, v in vals.items() if m <= last_month and v > 0}
        return out, "月均", f"台灣央行 BP01M01「{s[1]}」月平均" + ("（取倒數：一美元換多少歐元）" if s[2] else "")
    if s[0] == "pink":
        vals = inp["pink"].get(s[1]) or {}
        return {m: v for m, v in vals.items() if m <= last_month}, "月均", f"世界銀行 Pink Sheet「{s[1]}」月均價"
    raise ValueError(s)


def _series_out(sid, name, vals, months, dp, basis, source, unit, on=None, with_index=True):
    arr = [r(vals[m], dp) if m in vals else None for m in months]
    have = [i for i, v in enumerate(arr) if v is not None]
    out = dict(id=sid, name=name, basis=basis, unit=unit, source=source, first=months[have[0]] if have else None,
               last=months[have[-1]] if have else None, n=len(have), dp=dp, values=arr)
    if on is not None:
        out["on"] = on
    if with_index:
        b = vals[months[have[0]]] if have else None
        out["base_month"] = months[have[0]] if have else None
        out["index"] = [rd(100 * vals[m] / b, "index") if m in vals and b else None for m in months]
    return out


def sat_gap(dates):
    """加權指數日線缺週六交易日的期間 → (起月, 迄月)；沒有這種期間回 None。台股到 TW_SAT_UNTIL 為止週六有交易，
    日線卻從某個月起就沒有週六的列（來源換手）：那段期間月底如果是週六，取到的其實是前一天週五的收盤。"""
    early = [d for d in dates if d[:7] <= TW_SAT_UNTIL]
    if not early:
        return None
    sats = [d for d in early if dt.date.fromisoformat(d).weekday() == 5]
    a = month_add(sats[-1][:7], 1) if sats else early[0][:7]
    return (a, TW_SAT_UNTIL) if a <= TW_SAT_UNTIL else None


def twii_recon_note(over, ends, dates, max_abs):
    """台灣加權對帳差超過門檻的月份 → 一句白話原因。月份由資料分類（不寫死）：
    甲＝日線還有週六交易日的那一段（另一邊在那段期間是 TWII_OTHER_BASIS，算法不同）；
    乙＝日線缺週六的期間（sat_gap）裡、這邊的月底日是週五而且隔天週六還在同一個月；其餘＝沒有歸類。
    over＝[月]；ends＝{月: 這邊取到的月底日}；dates＝加權指數日線的日期。"""
    if not over:
        return None
    gap = sat_gap(dates)
    a = sorted(m for m in over if gap and m < gap[0])

    def fri_not_last(m):
        d = dt.date.fromisoformat(ends[m]) if ends.get(m) else None
        return d is not None and d.weekday() == 4 and (d + dt.timedelta(days=1)).isoformat()[:7] == m
    b = sorted(m for m in over if gap and gap[0] <= m <= gap[1] and fri_not_last(m))
    c = sorted(set(over) - set(a) - set(b))
    parts = []
    if a:
        parts.append(f"{len(a)} 個月（{a[0]}～{a[-1]}）是兩邊的算法不同：另一邊（系統原有的月資料）在 {month_add(gap[0], -1)} 以前是{TWII_OTHER_BASIS}，"
                     "這邊是每日收盤的月底值")
    if b:
        parts.append(f"{len(b)} 個月（{'、'.join(b)}）是這邊的日線在 {gap[0]}～{gap[1][:4]} 年沒有週六的交易日，那個月最後一個交易日其實是週六，"
                     "這邊的月底值是前一天週五的收盤")
    if c:
        parts.append(f"{len(c)} 個月（{'、'.join(c[:6])}{'…' if len(c) > 6 else ''}）還沒有查出原因")
    return (f"差超過 {RECON_THR:g}% 的 {len(over)} 個月裡，" + "；".join(parts) + f"。最多差 {max_abs:g}%。")


def recon_one(spec, vals, sj, last_month, ends=None, dates=()):
    """和 series.json 同月的值對帳（RECON_FROM 起、到 last_month 為止的重疊月份）。差＝100 ×（這裡 ÷ series.json − 1）。
    ends＝{月: 這邊取到的月底日}、dates＝這條線的日線日期（只有台灣加權用，拿來分類差異的原因）。"""
    theirs = (sj or {}).get(spec["recon"])
    if not theirs:
        return dict(id=spec["id"], name=spec["name"], vs=spec["recon"], n=0, max_abs=None, n_over=0, over=[], note="系統原有的月資料裡沒有這條序列，沒有對帳")
    rows = []
    for m in sorted(vals):
        if m < RECON_FROM or m > last_month or theirs.get(m) is None or not theirs[m]:
            continue
        ours = 1 / vals[m] if spec.get("recon_inv") else vals[m]
        rows.append((m, ours, theirs[m], 100 * (ours / theirs[m] - 1)))
    over = sorted((x for x in rows if abs(x[3]) > RECON_THR), key=lambda x: -abs(x[3]))
    max_abs = r(max((abs(x[3]) for x in rows), default=None), 3)
    if spec["recon"] == "eq_twii":
        note = twii_recon_note([x[0] for x in over], ends or {}, dates, r(max_abs, 2))
    else:
        note = RECON_NOTES[spec["recon"]].format(max=f"{max_abs:.2f}") if spec["recon"] in RECON_NOTES and max_abs else None
    return dict(id=spec["id"], name=spec["name"], vs=spec["recon"], n=len(rows), max_abs=max_abs, n_over=len(over),
                over=[dict(m=m, ours=r(a, 4), theirs=r(b, 4), diff_pct=r(d, 2)) for m, a, b, d in over[:RECON_LIST]],
                note=note)


def build_markets(inp, months, last_month):
    out, recon = [], []
    for mk in MARKETS:
        ser = []
        for spec in mk["series"]:
            vals, basis, source = _series_map(spec, inp, last_month)
            vals = {m: v for m, v in vals.items() if m >= START_MONTH}
            ser.append(_series_out(spec["id"], spec["name"], vals, months, spec["dp"], basis, source, SERIES_UNIT[spec["id"]], on=spec["on"],
                                   with_index=mk["mode"] == "index"))
            if spec.get("recon"):
                dd, dc = (inp["cascade"].get(spec["src"][1]) or ([], [])) if spec["recon"] == "eq_twii" else ([], [])
                recon.append(recon_one(spec, vals, inp.get("series_json"), last_month,
                                       ends={m: d for m, (_v, d) in month_end(dd, dc, last_month).items()}, dates=dd))
        bases = sorted({s["base_month"] for s in ser if s.get("on") and s.get("base_month")})
        if mk["mode"] == "index":
            head = f"{bases[0]}＝100" if len(bases) == 1 else "各自第一個有值的月＝100"
            title = f"{mk['name']}：{head}，{'對數軸' if mk['scale'] == 'log' else '線性軸'}" + ("，往上＝美元升值" if mk["id"] == "fx" else "")
            cap = ("指數化：每條線第一個有值的月＝100。" + ("對數軸：同樣的垂直距離代表同樣的漲跌倍數。" if mk["scale"] == "log" else "線性軸。")
                   + ("往上＝美元升值（美元指數上升，或一美元換到更多日圓、新台幣、歐元）。" if mk["id"] == "fx" else ""))
        else:
            title = f"{mk['name']}：殖利率 %，往上＝殖利率升＝債券價格跌"
            cap = ("殖利率（%），線性軸，不指數化。這裡畫的是殖利率，不是價格：殖利率和債券價格反向，線往上＝債券價格跌；"
                   "股市跌時殖利率常常下降＝大家搶買債券，債券價格漲。")
        out.append(dict(id=mk["id"], name=mk["name"], mode=mk["mode"], scale=mk["scale"], title=title, caption=cap, series=ser))
    return out, recon


# ───────────────────────── ③ 台股（含證交所回補） ─────────────────────────

def _twse_get(url, timeout=40):
    """給 twmarket.Fetcher 用的抓取函式：回傳 (HTTP 狀態, 內容)。和 twmarket._real_get 相同，只是 User-Agent 不帶專案名稱。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, (e.read() or b"")


def hist_fetcher(lv_cache=CACHE, tw_cache=None, **kw):
    """twmarket.Fetcher 的子類別：限速、封鎖即停（blocked.json）、請求紀錄（requests.jsonl）、暫停時段都沿用 twmarket 的那一套
    （這些檔案也都在 twmarket 的快取目錄），只把這個模組抓的回應存到 data/raw/longview/twse/：三大法人月報表（全部月份；
    twmarket 抽查時已經留在它那邊的幾份直接沿用）與 TW_SPLIT 以前的融資表。
    不放進 twmarket 的 margin/ 目錄的原因：twmarket.load_cached 會掃那個目錄底下所有檔案，放進去會改變 data/twmarket/site.json 的品質欄位。"""
    from . import twmarket as TW
    lv = pathlib.Path(lv_cache) / "twse"

    class HistFetcher(TW.Fetcher):
        def path(self, kind, ymd):
            if kind == "bfi_month" and not super().path(kind, ymd).exists():
                return lv / kind / ymd[:4] / f"{ymd}.json"
            if kind == "margin" and ymd < TW_SPLIT:
                return lv / kind / ymd[:4] / f"{ymd}.json"
            return super().path(kind, ymd)

    return HistFetcher(cache=tw_cache or TW.CACHE, **kw)


def parse_bfi_month(obj, month):
    """BFI82U type=month 的回應 → twmarket.parse_bfi 的結果，另加 row（外資那一列當時的名稱）。
    標題的民國年月要和要的月份相同；2004～2009 年外資那一列叫「外資」，先改成現在的名稱再交給 parse_bfi（口徑相同，只是列名）。
    end＝標題寫的結束日（"YYYY-MM-DD"）：證交所寫的是這份表實際算到哪一天。月中抓的月報表只算到那天為止，
    tw_foreign() 會拿它和交易日曆比，沒有涵蓋整個月的不用。"""
    from . import twmarket as TW
    title = str(obj.get("title") or "")
    m = re.match(r"\s*(\d{2,3})年(\d{2})月\d{2}日至(\d{2,3})年(\d{2})月(\d{2})日", title)
    want = (int(month[:4]), int(month[5:7]))
    if not m or (int(m.group(1)) + 1911, int(m.group(2))) != want or (int(m.group(3)) + 1911, int(m.group(4))) != want:
        raise TW.FormatError(f"BFI82U 月報表的標題不是 {month}：{title[:40]!r}")
    f = obj.get("fields") or []
    if "單位名稱" not in f:
        raise TW.FormatError(f"BFI82U 欄位認不得：{f}")
    i = f.index("單位名稱")
    names = [str(row[i]).strip().replace(" ", "") for row in obj.get("data") or []]
    fname = next((n for n in names if n.startswith("外資") and not n.startswith("外資自營商")), None)
    data = [[("外資及陸資" if str(c).strip() == "外資" else c) if j == i else c for j, c in enumerate(row)] for row in obj.get("data") or []]
    out = TW.parse_bfi(dict(obj, data=data))
    out["row"] = fname
    out["end"] = f"{month}-{m.group(5)}"
    return out


def tw_plan(fx, days_all):
    """證交所回補還要抓的 (kind, ymd)：2001-01～2015-12 每個月第一個交易日的融資表＋2004-04 到最新完整月的三大法人月報表。只看快取，不連網。"""
    from . import twmarket as TW
    need = []
    for d in TW.month_first_days([d for d in days_all if MARGIN_FROM + "-01" <= d <= MARGIN_TO + "-31"]):
        if fx.cached("margin", d.replace("-", "")) is None:
            need.append(("margin", d.replace("-", "")))
    for m in month_range(BFI_MONTH_FROM, last_complete_month(fx.today)):
        ymd = m.replace("-", "") + "01"
        if fx.cached("bfi_month", ymd) is None:
            need.append(("bfi_month", ymd))
    return need


def tw_backfill(log=print, fetcher=None, days_all=None, raw=RAW):
    """證交所回補（手動）。被封鎖（twmarket.Blocked）就往上拋，不重試。月初第一個交易日的融資表查無資料時，
    再往後試 MARGIN_SHIFT 個交易日（日線的交易日和證交所不一致時才會發生）。回傳送出的請求數。"""
    from . import twmarket as TW
    if days_all is None:
        days_all = TW.trading_days(TW.load_daily(raw), start="1990-01-01")
    if not days_all:
        raise RuntimeError("找不到加權指數日線（data/raw/daily_cascade.json 的 ^TWII），無法排交易日")
    fx = fetcher or hist_fetcher(getter=_twse_get, quiet_hours=True, log=log)
    need = tw_plan(fx, days_all)
    t0 = time.time()
    log(f"[longview] 證交所回補：還要 {len(need)} 次請求，預估 {len(need) * (TW.MIN_GAP + 0.4) / 60:.0f} 分鐘（被封鎖就停）")
    for n, (kind, ymd) in enumerate(need, 1):
        st, _obj = fx.get(kind, ymd)
        if kind == "margin" and st == "nodata":
            i = bisect.bisect_right(days_all, TW._iso(ymd))
            for d in days_all[i:i + MARGIN_SHIFT]:
                if d[:7] != TW._iso(ymd)[:7]:
                    break
                st2, _o = fx.get("margin", d.replace("-", ""))
                if st2 == "ok":
                    break
        if n % 40 == 0:
            log(f"[longview] {n}/{len(need)}（{kind} {ymd}），已 {(time.time() - t0) / 60:.1f} 分鐘、送出 {fx.n} 次請求")
    log(f"[longview] 證交所回補完成：這次送出 {fx.n} 次請求，{(time.time() - t0) / 60:.1f} 分鐘")
    return fx.n


def load_tw(lv_cache=CACHE, raw=RAW, root=ROOT, days_all=(), today=None, tw_cache=None):
    """台股那一段要的快取資料（只讀，不連網）：
      bfm     {月: parse_bfi_month 的結果}（快取裡有的月報表，含 2016 年以後 twmarket 抽查留下的幾份）
      bfi     {日: twmarket.parse_bfi 的結果}（2016 起逐日）
      mg      {請求日: twmarket.parse_margin 的結果}（2001 起每月第一個交易日＋twmarket 的全部融資表）
      nodata  查無資料的融資請求日
      bad     解析不了的檔
      site_months  data/twmarket/site.json 的月彙總（對帳用；讀不到 → None）"""
    from . import twmarket as TW
    fx = hist_fetcher(lv_cache=lv_cache, tw_cache=tw_cache, today=today)
    days16 = [d for d in days_all if d >= TW.START]
    bfi, mg, bad = TW.load_cached(fx, days16)
    nodata = set()
    old = pathlib.Path(lv_cache) / "twse" / "margin"
    for p in sorted(old.glob("*/*.json")) if old.exists() else []:
        if not re.fullmatch(r"\d{8}", p.stem):
            continue
        c = fx.cached("margin", p.stem)
        if c and c[0] == "ok":
            try:
                mg[TW._iso(p.stem)] = TW.parse_margin(c[1])
            except TW.FormatError as e:
                bad.append(f"融資 {TW._iso(p.stem)}：{e}")
        elif c and c[0] == "nodata":
            nodata.add(TW._iso(p.stem))
    bfm = {}
    for base in (pathlib.Path(lv_cache) / "twse" / "bfi_month", fx.cache / "bfi_month"):
        for p in sorted(base.glob("*/*.json")) if base.exists() else []:
            if not re.fullmatch(r"\d{6}01", p.stem):
                continue
            c = fx.cached("bfi_month", p.stem)
            if c and c[0] == "ok":
                m = f"{p.stem[:4]}-{p.stem[4:6]}"
                try:
                    bfm[m] = parse_bfi_month(c[1], m)
                except TW.FormatError as e:
                    bad.append(f"三大法人月報表 {m}：{e}")
    site_months = None
    try:
        sm = json.loads((pathlib.Path(root) / "data" / "twmarket" / "site.json").read_text(encoding="utf-8")).get("months")
        site_months = {x["m"]: x for x in sm if isinstance(x, dict) and x.get("m")} if isinstance(sm, list) else None
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return dict(bfm=bfm, bfi=bfi, mg=mg, nodata=nodata, bad=bad, site_months=site_months)


def tw_foreign(tw, days_all, last_month):
    """外資買賣超月合計（億元）。有證交所月報表（BFI82U type=month，對帳相符）的月份用月報表；沒有月報表的月份（還沒回補的近月）
    用逐日加總——那個月每個交易日都有資料才算（和 twmarket 的月彙總同一個算法）。
    逐日加總另外要「交易日曆已經走完那個月」才輸出（_cal_done；日曆來自每週才更新的日線，月初時上個月的後幾天可能還不在裡面，
    加出來的只是月初到日曆最後一天的合計，不是月合計）；還沒走完的月份留空，列在對帳結果的 waiting。
    月報表要涵蓋整個月才用：標題的結束日早於日曆裡那個月最後一個交易日（月中抓到的月報表）就不用，列在 table_short，那個月退回逐日加總。
    兩種都有的月份逐元對帳：不同的列出來（多數是逐日那邊少了交易日，例如週六的補行交易日不在系統的交易日曆裡），以月報表為準。
    回傳 ({月: 億元}, 對帳結果, 外資那一列的名稱變化, 用逐日加總的月份)。"""
    from . import twmarket as TW
    by_m, lasts = {}, {}
    for d in days_all:
        lasts[d[:7]] = d
        if d >= TW.START and d[:7] <= last_month:
            by_m.setdefault(d[:7], []).append(d)
    waiting = sorted(m for m in by_m if not _cal_done(lasts, m))
    sums = {m: sum(tw["bfi"][d]["foreign"] for d in ds) for m, ds in by_m.items()
            if m not in waiting and all(d in tw["bfi"] for d in ds)}                                                   # 逐元加總
    cal_last = max(lasts) if lasts else None

    def covers(m, b):
        """這份月報表是不是涵蓋整個月。沒有交易日曆時無從比對，照用。"""
        if not b.get("end") or cal_last is None:
            return True
        if m in lasts and b["end"] < lasts[m]:
            return False
        # 日曆還沒走完那個月（不知道真正的最後一個交易日）：只認寫到那個月最後一個平日的月報表，其餘等日曆補齊再說
        return not (m >= cal_last and not _cal_done(lasts, m) and b["end"] < last_weekday(m))
    short = sorted(m for m, b in tw["bfm"].items() if not covers(m, b))
    bfm = {m: b for m, b in tw["bfm"].items() if m not in short}
    vals, names, daily_used = {}, {}, []
    for m in month_range(BFI_MONTH_FROM, last_month):
        b = bfm.get(m)
        if b is not None and b["check"] == 0:
            vals[m] = b["foreign"] / TW.YI
            names[m] = b.get("row")
        elif m in sums:
            vals[m] = sums[m] / TW.YI
            daily_used.append(m)
    both = [m for m in sorted(sums) if m in bfm and bfm[m]["check"] == 0]
    diff = [dict(m=m, month_table=bfm[m]["foreign"], daily_sum=sums[m], diff=bfm[m]["foreign"] - sums[m])
            for m in both if bfm[m]["foreign"] != sums[m]]
    no_daily = [m for m in sorted(by_m) if m not in sums and m in vals]
    recon = dict(n=len(both), n_same=len(both) - len(diff), diff=diff, daily_incomplete=no_daily,
                 waiting=[m for m in waiting if m not in vals], table_short=[m for m in short if BFI_MONTH_FROM <= m <= last_month])
    change = []
    for m in sorted(names):
        if names[m] and (not change or change[-1]["row"] != names[m]):
            change.append(dict(m=m, row=names[m]))
    return vals, recon, change, daily_used


def _cal_done(lasts, month):
    """交易日曆是不是已經走完那個月。lasts＝{月: 日曆裡那個月最後一個交易日}。走完＝日曆裡已經有更晚月份的交易日，
    或那個月最後一個交易日已經在那個月最後一個平日（含）之後（和 month_end()、tw_margin() 同一個判斷）。"""
    return month in lasts and (max(lasts) > month or lasts[month] >= last_weekday(month))


def _next_weekdays(day, n):
    out, d = [], dt.date.fromisoformat(day)
    while len(out) < n:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            out.append(d.isoformat())
    return out


def tw_margin(tw, days_all, last_month):
    """證交所上市融資餘額月底值（億元）＝下一個月第一個交易日那份表的「前日餘額」（證交所註明這才是最終數字）。
    下一個月的交易日：日線有那個月的資料就用日線；還沒有（日線每週才更新）而這個月已經走到最後一個平日，就用月底之後接著的平日。
    第一個交易日的表查無資料時，才用後面（最多 MARGIN_SHIFT 個）交易日的表；都沒有而月底那天自己那份表在，就用它的「今日餘額」（暫時值）。
    回傳 ({月: 億元}, 暫時值的月, 往後挪的月, 對帳不符的請求日)。"""
    from . import twmarket as TW
    firsts, lasts = {}, {}
    for d in days_all:
        f = firsts.setdefault(d[:7], [])
        if len(f) <= MARGIN_SHIFT:
            f.append(d)
        lasts[d[:7]] = d
    vals, prov, shifted = {}, [], []
    for m in month_range(month_add(MARGIN_FROM, -1), last_month):
        if m not in lasts:
            continue
        nxt = month_add(m, 1)
        cands = firsts.get(nxt)
        if cands is None:
            cands = [d for d in _next_weekdays(lasts[m], MARGIN_SHIFT + 1) if d[:7] == nxt] if lasts[m] >= last_weekday(m) else []
        for k, d in enumerate(cands):
            if d in tw["mg"]:
                vals[m] = tw["mg"][d]["prev"] / TW.YI_K
                if k:
                    shifted.append(m)
                break
            if d not in tw["nodata"]:
                break
        if m not in vals and lasts[m] in tw["mg"] and lasts[m] >= last_weekday(m):
            vals[m] = tw["mg"][lasts[m]]["today"] / TW.YI_K
            prov.append(m)
    bad = sorted(d for d, x in tw["mg"].items() if abs(x["check"]) > MARGIN_ROUND)
    return vals, prov, shifted, bad


def _gaps(arr, months, why):
    """空白的月份 → [{from, to, why}]。why(月) 回傳那個月空白的原因；相鄰且原因相同的併成一段。"""
    out = []
    for m, v in zip(months, arr):
        if v is not None:
            continue
        w = why(m)
        if out and out[-1]["why"] == w and month_add(out[-1]["to"], 1) == m:
            out[-1]["to"] = m
        else:
            out.append({"from": m, "to": m, "why": w})
    return out


FGN_WHY_1990 = "制度上還沒有開放：1991-01-02 才開放外國專業投資機構直接投資台股（出處：證期局「我國開放外資投資國內證券簡史」）。"
FGN_WHY_PRE04 = "沒有可用程式取得的官方月買賣超：證交所的三大法人買賣金額統計表從 2004-04 才開始。"
FGN_WHY_MISS = "這幾個月的證交所資料還沒有取得（回補未完成，或當月有交易日缺資料）。"
FGN_WHY_WAIT = "這個月的交易日資料還沒有更新到月底，月合計等補齊之後才列出（通常在一週內）。"


def fgn_why_pre04(years):
    """月報表開始以前那一段空白的原因；有年度估計（years＝有估計的年份）時說明哪幾年有、哪幾個月什麼都沒有。"""
    if not years:
        return FGN_WHY_PRE04
    first = f"{BFI_MONTH_FROM[:4]}-01"
    tail = f"；{first[:4]} 年 1～{int(BFI_MONTH_FROM[5:7]) - 1} 月沒有資料" if BFI_MONTH_FROM > first else ""
    return (f"沒有月資料：證交所的三大法人買賣金額統計表從 {BFI_MONTH_FROM} 才開始。{min(years)}～{max(years)} 年只有年度估計"
            f"（用證交所年報的交易比重換算，不是官方直接公布的金額），另外列在年資料{tail}。")


def tw_annual_rows(rows):
    """外資年度估計檔的每一年 → site.json 的 annual（金額四捨五入到億元：誤差上限就有幾十億，不寫小數）。"""
    out = []
    for x in rows:
        buy, sell, net, err = annual_calc(x)
        below = abs(net) <= err
        why = "；".join(([f"買賣超不大於誤差上限（±{err:,.0f} 億）"] if below else []) + ([x["sign_note"].strip()] if x["sign_note"].strip() else []))
        tbl = "歷年股票市場概況表" if x["turnover_basis"] == "stock" else "歷年證券交易量值總表"
        out.append(dict(
            y=x["year"], net=int(round(net)), buy=int(round(buy)), sell=int(round(sell)), err=int(round(err)), estimate=True,
            sign_uncertain=bool(x["sign_uncertain"]), sign_why=why if x["sign_uncertain"] else None, below_err=below,
            pct=dict(fj_buy=x["fj_buy_pct"], fj_sell=x["fj_sell_pct"], fi_buy=x["fi_buy_pct"], fi_sell=x["fi_sell_pct"]), pct_exact=bool(x["pct_exact"]),
            turnover_yi=int(round(x["turnover_k"] / 1e5)), turnover_basis=x["turnover_basis"], turnover_basis_label=ANNUAL_BASIS[x["turnover_basis"]],
            edition=x["edition"], source=f"證交所 證券統計資料年報「投資人類別交易比重統計表」（{x['edition']} 年版）×「{tbl}」",
            url=x["url"], url_turnover=x["url_turnover"]))
    return out


def tw_annual_text(annual, check):
    """年度估計的常駐說明（白話）、推估方法（一句，前端收進點開處）與算法細節（幾句）。沒有年度估計 → (說明, "", [])。"""
    if not annual:
        return f"{ANNUAL_FROM}～{ANNUAL_TO} 年的外資年度估計這次沒有（資料檔讀不到）。", "", []
    a, b = annual[0]["y"], annual[-1]["y"]
    unsure = [str(x["y"]) for x in annual if x["sign_uncertain"]]
    m0 = int(BFI_MONTH_FROM[5:7])
    note = (f"{a}～{b} 年的外資買賣超只有每年一個數字，是推估值，不是月資料"
            + (f"；標了正負號不確定的 {len(unsure)} 年（{'、'.join(unsure)}）方向可能相反" if unsure else "") + "。"
            + (f"{BFI_MONTH_FROM[:4]} 年的月資料從 {m0} 月才開始，不是全年。" if m0 > 1 else ""))
    detail = ("推估方法：用證交所年報的「投資人類別交易比重」× 全市場成交金額換算，不是官方直接公布的金額；每一年附誤差上限（±）。"
              "買賣超不大於誤差上限、或不同年版的年報方向不一致的年份，標成正負號不確定。")
    method = [
        "算法：年報「投資人類別交易比重統計表」列出僑外法人、僑外自然人各自的買進比重與賣出比重（%），分母是全體投資人的買進加賣出；"
        "所以買進金額＝（僑外法人買進比重＋僑外自然人買進比重）÷ 100 × 2 × 當年成交金額，賣出同理，買賣超＝買進 − 賣出。",
        f"誤差上限：年報的比重大多只到小數 2 位，四個比重各差最多 {ANNUAL_PCT_HALF} 個百分點時買賣超最多差多少（是上限，不是標準差）；"
        "原檔有完整小數的年份是 0。只算比重四捨五入造成的部分。",
        "成交金額：1995 年起用全體市場成交金額減債券；1994 年以前證交所只有股票成交金額，那幾年的金額可能略為低估"
        "（1995～1997 年股票以外的部分占 1.3～1.7%，由此推測）。分母該不該扣債券無法驗證，兩種算法差不到 0.2%。",
        "範圍和 2004 年以後的月資料相同：只算上市（集中市場），僑外法人加僑外自然人。年報會回頭修改舊年份的數字，這裡每一年用的是哪一年版寫在該年的出處。",
        check,
    ]
    return note, detail, method


def build_tw(inp, months, last_month):
    from . import twmarket as TW
    tw = inp["tw"]
    td, tc = inp["cascade"].get("^TWII") or ([], [])
    twii = {m: v for m, (v, _d) in month_end(td, tc, last_month).items() if m >= START_MONTH}
    fgn, frec, change, fdaily = tw_foreign(tw, td, last_month)
    fx = {m: v for m, v in cbc_col(inp["cbc_fx"], "新台幣NTD/USD").items() if START_MONTH <= m <= last_month}
    m_cbc = {m: v / 100 for m, v in inp["cbc_margin"].items() if START_MONTH <= m <= last_month}       # 百萬元 → 億元
    m_twse, prov, shifted, mbad = tw_margin(tw, td, last_month)
    m_twse = {m: v for m, v in m_twse.items() if m >= START_MONTH}
    ratio = []
    for y in range(int(START_MONTH[:4]), int(last_month[:4]) + 1):
        m = f"{y}-12"
        if m in m_cbc and m in m_twse and m_twse[m]:
            ratio.append(dict(y=y, m=m, cbc=r(m_cbc[m], 2), twse=r(m_twse[m], 2), ratio=rd(m_cbc[m] / m_twse[m], "ratio")))
    s_fgn = _series_out("foreign", "外資買賣超（月合計）", fgn, months, 1, "月合計",
                        f"證交所三大法人買賣金額統計表 BFI82U 的月報表（{BFI_MONTH_FROM} 起）"
                        + (f"；{fdaily[0]}～{fdaily[-1]} 有 {len(fdaily)} 個月還沒有月報表，用逐日加總" if fdaily else ""), "新台幣億元", with_index=False)
    annual = tw_annual_rows(inp.get("tw_annual") or [])
    annual_note, annual_detail, annual_method = tw_annual_text(annual, inp.get("tw_annual_check") or "")
    why_pre04 = fgn_why_pre04([x["y"] for x in annual])
    why = lambda m: (FGN_WHY_1990 if m < "1991-01" else why_pre04 if m < BFI_MONTH_FROM  # noqa: E731
                     else FGN_WHY_WAIT if m in frec["waiting"] else FGN_WHY_MISS)
    rows = [
        dict(id="twii", name="加權指數", kind="line", unit="點", scale="log",
             series=[_series_out("twii", "台灣加權指數（月底）", twii, months, 2, "月底",
                                 "系統原有的每日收盤（Yahoo Finance，代碼 ^TWII；1997-06 以前是證交所每日加權指數），取每月最後一個收盤", "點", with_index=False)],
             gaps=[]),
        dict(id="foreign", name="外資買賣超", kind="bar", unit="新台幣億元", scale="linear", series=[s_fgn],
             gaps=_gaps(s_fgn["values"], months, why), annual=annual, annual_unit="新台幣億元", annual_note=annual_note, annual_detail=annual_detail,
             annual_method=annual_method),
        dict(id="fx", name="美元兌新台幣", kind="line", unit="新台幣／美元", scale="linear",
             series=[_series_out("usdtwd", "美元兌新台幣（月平均）", fx, months, 3, "月均", "台灣央行 BP01M01「新台幣NTD/USD」月平均", "新台幣／美元", with_index=False)],
             gaps=[]),
        dict(id="margin", name="融資餘額", kind="line", unit="新台幣億元", scale="linear",
             series=[_series_out("margin_cbc", "央行統計（月底）", m_cbc, months, 2, "月底", "台灣央行 EG25M01「融資 餘額-金額」（新台幣百萬元換成億元）", "新台幣億元", with_index=False),
                     _series_out("margin_twse", "證交所上市（月底）", m_twse, months, 2, "月底",
                                 "證交所信用交易統計 MI_MARGN「融資金額」：下一個月第一個交易日那份表的前日餘額", "新台幣億元", with_index=False)],
             gaps=[], ratio=ratio),
    ]
    rr = [x["ratio"] for x in ratio]
    r16 = [x["ratio"] for x in ratio if x["y"] >= 2016]
    gap = sat_gap([d for d in td if d[:7] >= START_MONTH])
    notes = [
        "外資買賣超＝證交所「三大法人買賣金額統計表」月報表裡外資那一列的買賣差額（買進 − 賣出），只算上市股票，正＝買超。"
        + ("那一列的名稱：" + "、".join(f"{c['m']} 起「{c['row']}」" for c in change) + "；" if change else "")
        + "2017-12-18 起證交所另外列出的「外資自營商」已經加回去。2004-04 的資料從 04-07 開始，不是整個月。"
        + (f"有 {len(frec['diff'])} 個月和「台股」分頁的月合計不同：那邊是逐日加總，多數是少了不在系統交易日曆裡的交易日（例如週六的補行交易日），"
           "個別月份可能是證交所事後修正了數字。這裡以證交所月報表為準。"
           if frec["diff"] else ""),
        *([annual_note] if annual else []),
        "融資餘額有兩條線，不拼接：央行統計（1990 年起）與證交所上市（" + (min(m_twse)[:4] if m_twse else "2001") + " 年起）。"
        + (f"重疊期每年年底央行那條是證交所那條的 {min(rr):.2f}～{max(rr):.2f} 倍" + (f"（2016 年以後 {min(r16):.2f}～{max(r16):.2f} 倍）" if r16 else "")
           + "，推測央行那條含上櫃股票（央行的表名寫「上市股票」，這是由數字對照推測的）。" if rr else "央行那條比證交所那條大，推測含上櫃股票。"),
        "加權指數是每月最後一個交易日的收盤"
        + (f"（{gap[0]}～{gap[1][:4]} 年的月底值可能是那個月最後一個週五的收盤：這段期間的每日收盤沒有週六的交易日）" if gap else "")
        + "；美元兌新台幣是央行的月平均，數字變大＝新台幣貶值。",
    ]
    vs = None
    if tw.get("site_months") is not None:
        cmpn, badm = 0, []
        for m, x in tw["site_months"].items():
            if not x.get("complete") or m > last_month:
                continue
            for key, mine in (("fgn", fgn.get(m)), ("margin", m_twse.get(m))):
                if x.get(key) is None and mine is None:
                    continue
                cmpn += 1
                if x.get(key) is None or mine is None or abs(x[key] - r(mine, 1 if key == "fgn" else 2)) > 1e-9:
                    badm.append(dict(m=m, what=key, twmarket=x.get(key), here=r(mine, 1 if key == "fgn" else 2)))
        known = {x["m"] for x in frec["diff"]} | set(frec["daily_incomplete"])
        other = [x for x in badm if not (x["what"] == "fgn" and x["m"] in known)]
        vs = dict(n=cmpn, n_bad=len(badm), n_bad_explained=len(badm) - len(other), bad=other[:20])
    q = dict(bfi_month_cached=sum(1 for m in tw["bfm"] if BFI_MONTH_FROM <= m <= last_month),
             bfi_month_expected=len(month_range(BFI_MONTH_FROM, last_month)),
             bfi_month_check_bad=sorted(m for m, b in tw["bfm"].items() if b["check"] != 0),
             bfi_month_vs_daily=frec, foreign_from_daily=fdaily, foreign_row_names=change,
             margin_months=len(m_twse), margin_first=min(m_twse) if m_twse else None, margin_last=max(m_twse) if m_twse else None,
             margin_provisional=prov, margin_shifted=shifted, margin_check_bad=mbad[:20], parse_errors=list(tw["bad"])[:20], vs_twmarket=vs,
             annual=dict(n=len(annual), first=annual[0]["y"] if annual else None, last=annual[-1]["y"] if annual else None,
                         sign_uncertain=[x["y"] for x in annual if x["sign_uncertain"]]))
    return dict(rows=rows, notes=notes), q


def tw_coverage_warnings(q, last_month):
    """證交所回補檔明顯不齊（常見原因：上線或搬機器時沒有把歷史資料的回補檔一起帶過去）→ 白話提醒 []。q＝build_tw 回傳的品質資訊。"""
    out = []
    tail = "通常是歷史資料的回補檔沒有跟著帶過來；補齊之後重新整理就會恢復。"
    exp = q["bfi_month_expected"]
    if exp and q["bfi_month_cached"] < TW_COVER_MIN * exp:
        out.append(f"外資買賣超的證交所月報表只有 {q['bfi_month_cached']} 份（{BFI_MONTH_FROM}～{last_month} 應該有 {exp} 份）："
                   f"缺的月份只能用逐日加總或留空，圖上會少一大段。{tail}")
    mexp = len(month_range(month_add(MARGIN_FROM, -1), last_month))
    if mexp and q["margin_months"] < TW_COVER_MIN * mexp:
        out.append(f"證交所上市的融資餘額只有 {q['margin_months']} 個月（{month_add(MARGIN_FROM, -1)}～{last_month} 應該有 {mexp} 個月左右）：缺的月份留空。{tail}")
    return out


# ───────────────────────── 讀輸入、組 site.json ─────────────────────────

def _daily(rec):
    ds, cs = [], []
    for d, c in zip(rec.get("dates") or [], rec.get("closes") or []):
        if c is not None and math.isfinite(c):
            ds.append(d)
            cs.append(float(c))
    return ds, cs


def load_inputs(cache=CACHE, raw=RAW, root=ROOT, today=None, events_toml=EVENTS_TOML, schedule_toml=SCHEDULE_TOML, lib=None, tw_cache=None,
                annual_toml=ANNUAL_TOML):
    """讀全部輸入（只讀檔，不連網）。必要的原始快取不在 → MissingCache；補充檔格式錯 → FormatError。"""
    cache, raw, root = pathlib.Path(cache), pathlib.Path(raw), pathlib.Path(root)
    today = today or dt.datetime.now(TPE).date()
    warnings = []

    def rawb(key):
        p = cache / SRC[key]["file"]
        if not p.exists():
            if SRC[key].get("optional"):
                return None
            raise MissingCache(f"原始快取 {p} 不在（{SRC[key]['name']}）：先連網跑一次 python3 -m gfd.longview --build")
        return p.read_bytes()

    idx = {}
    for k in ("acwi", "world"):
        d, c, _info = parse_yahoo(rawb(k))
        idx[k] = (d, c)
    ust, w = load_ust(cache, today)
    warnings.extend(w)
    p = raw / "daily_cascade.json"
    if not p.exists():
        raise MissingCache(f"{p} 不在（系統既有的日線快取）")
    cj = json.loads(p.read_text(encoding="utf-8"))
    cascade = {k: _daily(v) for k, v in (cj.get("series") or {}).items()
               if k in {s["src"][1] for mk in MARKETS for s in mk["series"] if s["src"][0] == "cascade"} | {m[1] for m in MOVES if not m[1].startswith("ust:")}}
    sj, sj_at = None, None
    try:
        sd = json.loads((raw / "series.json").read_text(encoding="utf-8"))
        sj, sj_at = sd.get("values"), sd.get("fetched_at")
    except (OSError, ValueError, AttributeError):
        warnings.append("系統原有的月資料這次讀不到：沒有做對帳")
    if lib is None:
        from . import settings as ST
        st = ST.cur()
        lib = ([dict(e) for e in st.events], dict(st.cats))
    lib_events, cats = lib
    extra, impacts, ep_names, w = load_long_events(events_toml, {e["id"] for e in lib_events}, set(cats), today)
    if w:
        warnings.append(w)
    events = [dict(e, src="lib") for e in lib_events if e["date"] >= EVENT_SINCE] + [dict(e, src="extra") for e in extra]
    known = {e["id"] for e in events}
    drop = sorted({x["event"] for x in impacts} - known)
    if drop:
        raise FormatError(f"{pathlib.Path(events_toml).name}：[[impact]] 指到 {EVENT_SINCE[:4]} 年以前的事件 {drop}（這份清單從 {EVENT_SINCE[:4]} 年起）")
    schedule, w = load_schedule(schedule_toml)
    if w:
        warnings.append(w)
    tw_annual, tw_annual_check, w = load_tw_annual(annual_toml)
    if w:
        warnings.append(w)
    has_table = set()
    try:
        cs = json.loads((root / "data" / "casestudy" / "site.json").read_text(encoding="utf-8"))
        has_table = set((cs.get("tables") or {}).keys()) | {e["id"] for e in cs.get("events") or [] if isinstance(e, dict) and e.get("id")}
    except (OSError, ValueError, AttributeError, TypeError):
        warnings.append("事件研究表的資料這次讀不到：「有沒有事件研究表」都當成沒有")
    td = (cascade.get("^TWII") or ([], []))[0]
    return dict(
        today=today, idx=idx, wb_cap=parse_wb(rawb("wb_cap")), wb_gdp=parse_wb(rawb("wb_gdp")),
        cbc_fx=parse_cbc(rawb("cbc_fx"))[0], cbc_margin=cbc_col(parse_cbc(rawb("cbc_margin"))[0], SRC["cbc_margin"]["col"]),
        cbc_cap=cbc_col(parse_cbc(rawb("cbc_cap"))[0], SRC["cbc_cap"]["col"]), pink=parse_pink(rawb("pink")), ust=ust,
        cascade=cascade, cascade_fetched=cj.get("fetched_at"), series_json=sj, series_fetched=sj_at,
        events=events, cats=cats, impacts=impacts, cs_impacts=load_cs_impacts(root / "data" / "casestudy" / "impacts.json"),
        has_table=has_table, schedule=schedule, ep_names=ep_names, tw=load_tw(cache, raw, root, td, today, tw_cache=tw_cache), tw_annual=tw_annual,
        tw_annual_check=tw_annual_check, meta=_load_meta(cache), warnings=warnings)


def sources_table(inp):
    meta = inp.get("meta") or {}
    out = []
    used = dict(acwi=f"② {SPLICE_YEAR + 1} 年起各段與事件的日期、跌幅、市值（① 的股市圖只畫美股與台股，不畫全球股市）",
                world=f"② {SPLICE_YEAR} 年底以前各段與事件的日期、跌幅、市值（為了和 MSCI ACWI 接成一條線，整條乘上一個固定的倍數，"
                      f"讓兩條線在 {SPLICE_YEAR} 年最後一個收盤相等；這個倍數叫「接軌常數」）",
                wb_cap="② 高點全球市值、事件前全球市值的年底基準", wb_gdp="② 占全球 GDP 的分母", cbc_fx="①③ 美元兌日圓、新台幣、歐元（月平均）",
                cbc_margin="③ 融資餘額（央行統計）", cbc_cap="② 台股市值的月底基準", pink="① 布蘭特原油、黃金、銅（月均價）")
    for key, spec in SRC.items():
        row = meta.get(key) or {}
        if spec.get("optional") and not row.get("fetched_at"):
            continue
        at = str(row.get("fetched_at") or "")[:10] or None
        out.append(dict(id=key, name=spec["name"], used=used[key], url=row.get("url") and re.sub(r"[?&]period2=\d+", "", row["url"]), fetched=at,
                        note=row.get("note")))
    urows = sorted((k, v) for k, v in meta.items() if re.fullmatch(r"ust_\d{4}", k) and isinstance(v, dict) and v.get("fetched_at"))
    if urows:
        out.append(dict(id="ust", name=f"美國財政部 Daily Treasury Par Yield Curve Rates（每日殖利率曲線，每年一個檔，{UST_FROM} 年起）",
                        used="① 美國 2 年公債殖利率（月底）；② 各段與事件的美國 2 年殖利率同期變動；另外和 Yahoo 的美國 10 年殖利率逐月交叉核對",
                        url=UST_URL.format(year=urows[-1][0][4:]), fetched=max(str(v["fetched_at"])[:10] for _k, v in urows), note=None))
    out.append(dict(id="cascade", name="系統原有的每日收盤（Yahoo Finance；台灣加權 1997-06 以前是證交所每日加權指數）",
                    used="① S&P 500、台灣加權、那斯達克 100、美國 10 年與 3 個月殖利率、美元指數的月底值；② 台股同期與四大市場同期；③ 加權指數",
                    url=None, fetched=str(inp.get("cascade_fetched") or "")[:10] or None, note=None))
    out.append(dict(id="twse", name="證交所 三大法人買賣金額統計表 BFI82U、信用交易統計 MI_MARGN", used="③ 外資買賣超、融資餘額（證交所上市）",
                    url="https://www.twse.com.tw/zh/trading/foreign/bfi82u.html", fetched=None, note=None))
    if inp.get("tw_annual"):
        out.append(dict(id="twse_annual", name="證交所 證券統計資料年報：投資人類別交易比重統計表（C07031）、歷年證券交易量值總表（C07002）、歷年股票市場概況表（C07001）",
                        used=f"③ 外資買賣超 {ANNUAL_FROM}～{ANNUAL_TO} 年的年度估計（比重 × 成交金額換算，不是官方直接公布的金額）",
                        url=None, fetched=None, note="每一年用的是哪一年版的年報、檔案的網址，跟著那一年的數字一起列出"))
    out.append(dict(id="events", name="系統的事件庫＋這個分頁另外補充的事件；外部估計另外取自事件研究整理的「市值蒸發」估計",
                    used="② 事件清單、外部估計與人工段名（段的日期與數字不靠這些，由全球指數算出）", url=None, fetched=None, note=None))
    return out


def make_site(inp):
    """純整理：輸入 → (site.json 的內容, {事件代碼或段代碼: 原始數字})。不讀檔、不連網。"""
    last_month = last_complete_month(inp["today"])
    months = month_range(START_MONTH, last_month)
    markets, recon = build_markets(inp, months, last_month)
    ctx = dict(idx=inp["idx"], line=splice_line(inp["idx"]["world"], inp["idx"]["acwi"]), wb_cap=inp["wb_cap"], wb_gdp=inp["wb_gdp"],
               twii=inp["cascade"].get("^TWII") or ([], []), tw_cap=inp["cbc_cap"], cascade=inp["cascade"], ust=inp.get("ust") or {}, cats=inp["cats"])
    events, dbg, ep_warns = build_events(inp["events"], ctx, inp["impacts"], inp["cs_impacts"], inp["has_table"], inp["schedule"],
                                         inp.get("ep_names") or {})
    tw, twq = build_tw(inp, months, last_month)
    # 月份軸尾端：全部序列都還沒有值的月份不輸出
    allser = [s for mk in markets for s in mk["series"]] + [s for row in tw["rows"] for s in row["series"]]
    keep = max((i for s in allser for i, v in enumerate(s["values"]) if v is not None), default=-1) + 1
    if keep < len(months):
        months = months[:keep]
        for s in allser:
            s["values"] = s["values"][:keep]
            if "index" in s:
                s["index"] = s["index"][:keep]
        for row in tw["rows"]:
            row["gaps"] = [g for g in ({**g, "to": min(g["to"], months[-1])} for g in row["gaps"] if months and g["from"] <= months[-1])]
    idxq = {k: dict(first=d[0] if d else None, last=d[-1] if d else None, n=len(d)) for k, (d, _c) in inp["idx"].items()}
    warnings = list(inp.get("warnings") or []) + ep_warns + tw_coverage_warnings(twq, last_month)
    for label, d, limit in (("MSCI ACWI", inp["idx"]["acwi"][0], STALE_DAYS_ACWI), ("系統既有日線（S&P 500）", (inp["cascade"].get("^GSPC") or ([], []))[0], STALE_DAYS_CASCADE)):
        if d and (inp["today"] - dt.date.fromisoformat(d[-1])).days > limit:      # 抓得到檔但內容沒有往前走（來源停更）也要看得到
            warnings.append(f"{label} 的日線只到 {d[-1]}，已超過 {limit} 天沒有新的收盤")
    site = dict(
        v=1, start=START_MONTH, end=months[-1] if months else None, months=months,
        basis_note="月底與月均混用：股市、殖利率、美元指數是每月最後一個交易日的收盤；美元兌日圓／新台幣／歐元（央行）與商品（世界銀行）是月平均。還沒走完的月份不列。",
        markets=markets, events=events, tw=tw, sources=sources_table(inp),
        quality=dict(recon=recon, recon_thr=RECON_THR, recon_from=RECON_FROM, index=idxq, tw=twq, warnings=warnings,
                     xcheck=[xcheck_10y(inp["cascade"].get("^TNX") or ([], []), (inp.get("ust") or {}).get("10 Yr") or ([], []), last_month)]))
    return site, dbg


def _dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def env_offline():
    """環境變數要不要連網：GFD_LONGVIEW_OFFLINE 設了（空字串與 "0" 不算）或自我測試封閉中（GFD_SELFTEST_SEALED）→ 不連。"""
    return os.environ.get(OFFLINE_ENV, "").strip() not in ("", "0") or bool(os.environ.get(SEAL_ENV))


def build(log=print, out_dir=None, offline=None, today=None, cache=CACHE, raw=RAW, root=ROOT, getter=None, **kw):
    """analysis.run 呼叫：更新過期的原始快取（不連網模式跳過）→ 寫 data/longview/site.json（內容沒變不重寫）。
    回傳要記進 SOFT_FAILS 的錯誤（None＝沒事）：快取太久沒更新成功、或新回應比舊快取短／數值可疑而沒有採用才回報，
    單次抓不到只記警告。整理本身失敗會拋例外，由呼叫端記警告。"""
    out_dir = pathlib.Path(out_dir or OUT_DIR)
    offline = env_offline() if offline is None else offline
    err = None
    if not offline:
        rejected = []
        try:
            refresh(cache=cache, raw=raw, getter=getter, log=log, rejected=rejected)
        except Exception as exc:  # noqa: BLE001 - 更新失敗不擋整理（用快取）
            log(f"[longview] 警告：更新原始快取時出錯，這次用快取：{exc!r}")
        try:
            refresh_ust(cache=cache, getter=getter, log=log, rejected=rejected)
        except Exception as exc:  # noqa: BLE001 - 財政部更新失敗不擋整理（用快取）
            log(f"[longview] 警告：更新財政部殖利率時出錯，這次用快取：{exc!r}")
        stale = stale_problems(cache) + ust_stale(cache)
        parts = ((["時間軸有來源的新回應沒有採用、沿用舊快取（確認是來源自己修正了資料，就刪掉那個快取檔再跑一次）："
                   + "；".join(m for _k, m in rejected)] if rejected else [])
                 + (["時間軸的來源太久沒更新：" + "；".join(stale)] if stale else []))
        if parts:
            err = RuntimeError("；".join(parts))
            log(f"[longview] 警告：{err}")
    site, _dbg = make_site(load_inputs(cache=cache, raw=raw, root=root, today=today, **kw))
    text = _dump(site)
    dest = out_dir / "site.json"
    if not dest.exists() or dest.read_text(encoding="utf-8") != text:
        _write_atomic(dest, text)
    ev, q = site["events"], site["quality"]
    over = [f"{x['id']} {x['n_over']} 個月" for x in q["recon"] if x["n_over"]]
    log(f"[longview] 時間軸：{site['start']}～{site['end']} 共 {len(site['months'])} 個月、"
        f"全球股市下跌 {ev['n_ep']} 段、事件 {ev['n']} 個（事件庫 {ev['n_lib']}＋補充 {ev['n_extra']}；不在任何一段裡的 {len(ev['others'])} 個）、"
        f"外資月資料 {q['tw']['bfi_month_cached']}/{q['tw']['bfi_month_expected']} 份、證交所融資 {q['tw']['margin_months']} 個月 → {dest}"
        f"（{dest.stat().st_size / 1024:.0f} KB）")
    log(f"[longview] 對帳（和 series.json 同月，差 > {RECON_THR}%）：" + ("、".join(over) if over else "沒有"))
    for w in q["warnings"]:
        log(f"[longview] 注意：{w}")
    return err


# ───────────────────────── Markdown 與抽查 ─────────────────────────

def _ext_text(x):
    if not x.get("ext_max"):
        return "—"
    e = x["ext_max"]
    return f"{f_tn(e['usd_bn'])}（{e['quality_label'] or '—'}" + (f"，{e['scope_label']}" if e.get("scope_label") else "") + "）"


def markdown(site, top=MD_TOP):
    ev = site["events"]
    eps = {x["id"]: x for x in ev["episodes"]}
    by = {x["id"]: x for x in ev["list"]}
    ids = ev["orders"][RANK_BY][:top] if top else ev["orders"][RANK_BY]
    out = [f"## 全球股市各段下跌依占全球 GDP 排序（{EVENT_SINCE[:4]} 年起，共 {ev['n_ep']} 段"
           + (f"，列前 {len(ids)} 名" if top and ev["n_ep"] > len(ids) else "") + "）", "", ev["names_note"], ""]
    out += ["- " + s for s in ev["limits"]]
    out += ["", "| 名次 | 高點 → 谷底 | 段名 | 跌幅 | 蒸發市值 | 占全球 GDP | 收回 | 台股同期 | 段內事件 | 外部估計（最大的一筆） |",
            "|---:|---|---|---:|---:|---:|---|---:|---|---|"]
    for i in ids:
        x = eps[i]
        members = "、".join(f"{by[m['id']]['name']}（{by[m['id']]['date']}）" for m in x["events"]) or "—"
        nest = f"〔「{eps[x['parent']]['name']}」回升途中〕" if x["parent"] else ""
        rec = f"{x['recover_date']}（第 {x['recover_days']} 個交易日）" if x["recovered"] else "進行中，還沒收回"
        tw = f"{x['tw']['chg_pct']:+.1f}%" if x["tw"]["ok"] else "—"
        out.append(f"| {x['rank']} | {x['peak_date']} → {x['trough_date']} | {x['name']}{nest} | {f_pct(x['dd_pct'], 1)}〔{x['index_name']}〕 | "
                   f"{f_tn(x['loss_bn'])} | {f_pct(x['gdp_pct'], 1)} | {rec} | {tw} | {members} | {_ext_text(x)} |")
    out += ["", "怎麼算的：", ""] + [f"{n}. {s}" for n, s in enumerate(ev["rules"], 1)]
    out += ["", f"資料：全球指數到 {site['quality']['index']['acwi']['last']}；事件 {ev['n']} 個（事件庫 {ev['n_lib']}＋補充 {ev['n_extra']}），"
                f"其中 {len(ev['others'])} 個不在任何一段裡、不排名。金額單位兆美元（1 兆＝1,000 個十億）。"]
    return "\n".join(out) + "\n"


def check_episode_text(x, site, d):
    """--check 段代碼：這一段每一步的原始數字（未四捨五入）與 site.json 的值，給人手算核對。"""
    ep, line = d["ep"], d["line"]
    dates, closes, which, raw = line["dates"], line["closes"], line["which"], line["raw"]
    p, t, rec = ep["p"], ep["t"], ep["rec"]
    by = {e["id"]: e for e in site["events"]["list"]}
    L = [f"段 {x['id']}｜{x['name']}｜{'人工命名' if x['named'] else '自動命名'}｜第 {x['depth']} 層" + (f"（在 {x['parent']} 的回升途中）" if x["parent"] else ""),
         f"接起來的一條線：{line['join']}（含）以前 MSCI World × {line['k']!r}，之後 MSCI ACWI（接軌日 World {line['world_close']!r}、ACWI {line['acwi_close']!r}）",
         "", "【高點、谷底、收回日】",
         f"  高點：{dates[p]}  {closes[p]!r}（{INDEX_NAME[which[p]]} 原始收盤 {raw[p]!r}）；前一個收盤 {dates[p - 1]} {closes[p - 1]!r}、後一個 {dates[p + 1]} {closes[p + 1]!r}",
         f"  谷底：{dates[t]}  {closes[t]!r}（{INDEX_NAME[which[t]]} 原始收盤 {raw[t]!r}；高點後第 {t - p} 個交易日）",
         f"  跌幅＝1 − {closes[t]!r} ÷ {closes[p]!r} ＝ {ep['dd']!r}  → site.json dd_pct＝{x['dd_pct']}（門檻 {EP_MIN}）"]
    if rec is not None:
        L.append(f"  收回日：{dates[rec]}  {closes[rec]!r} ≥ 高點收盤（高點後第 {rec - p} 個交易日）；前一個收盤 {dates[rec - 1]} {closes[rec - 1]!r}")
    else:
        L.append(f"  到 {dates[-1]}（{closes[-1]!r}）還沒有回到高點：進行中")
    L += ["", "【高點全球市值、蒸發市值、占全球 GDP】"]
    if d["base"]:
        y, v, bi = d["base"]
        L += [f"  世界銀行 CM.MKT.LCAP.CD（WLD）{y} 年：{v!r} 美元；{y} 年最後一個收盤：{dates[bi]}  {closes[bi]!r}",
              f"  高點全球市值＝{v!r} ÷ 1e9 × {closes[p]!r} ÷ {closes[bi]!r} ＝ {d['cap']!r} 十億美元  → cap_peak_bn＝{x['cap_peak_bn']}",
              f"  蒸發市值＝{d['cap']!r} × {ep['dd']!r} ＝ {d['loss']!r} 十億美元  → loss_bn＝{x['loss_bn']}"]
        if d["gdp"]:
            L.append(f"  世界銀行 NY.GDP.MKTP.CD（WLD）{d['gdp'][0]} 年：{d['gdp'][1]!r} 美元 → 占 GDP＝{100 * d['loss'] / d['gdp_bn']!r}%  → gdp_pct＝{x['gdp_pct']}")
    else:
        L.append(f"  {x['why']}")
    L += ["", "【台股同期】"]
    tw = x["tw"]
    if not tw["ok"]:
        L.append(f"  算不出來：{tw['why']}")
    else:
        w, td, tc = d["tw"], d["tw_dates"], d["tw_closes"]
        L.append(f"  加權指數：{td[w['i']]} {tc[w['i']]!r} → {td[w['j']]} {tc[w['j']]!r}，漲跌 {100 * w['chg']!r}%  → tw.chg_pct＝{tw['chg_pct']}")
        if w["tb"]:
            tb = w["tb"]
            L += [f"  央行 EG27M01 上市總市值 {tb[0]}：{tb[1]!r} 百萬元；{tb[0]} 最後一個收盤：{td[tb[2]]}  {tc[tb[2]]!r}",
                  f"  高點那天台股市值＝{tb[1]!r} ÷ 100 × {tc[w['i']]!r} ÷ {tc[tb[2]]!r} ＝ {w['cap_yi']!r} 億元  → tw.cap_peak_yi＝{tw['cap_peak_yi']}",
                  f"  市值變動＝{w['cap_yi']!r} × {w['chg']!r} ＝ {w['cap_yi'] * w['chg']!r} 億元  → tw.chg_yi＝{tw['chg_yi']}"]
        else:
            L.append(f"  金額算不出來：{tw['why']}")
    L += ["", "【四大市場同期】（全球高點日的收盤 → 全球谷底日的收盤）"]
    for key, sym, unit, nm in MOVES:
        m = d["moves"].get(key)
        if m:
            L.append(f"  {nm}（{sym}）：{m['from_date']} {m['from_close']!r} → {m['to_date']} {m['to_close']!r}  → moves.{key}＝{x['moves'][key]} {'bp' if unit == 'bp' else '%'}")
        else:
            L.append(f"  {nm}（{sym}）：null（{x['moves']['why'].get(key)}）")
    L += ["", f"【段內事件】{len(x['events'])} 個（事件日在 {(dt.date.fromisoformat(dates[p]) - dt.timedelta(days=EP_LEAD_DAYS)).isoformat()}～{dates[t]} 之間）"]
    for m in x["events"]:
        e, q = by[m["id"]], d["events"][m["id"]]
        L.append(f"  {e['date']} {e['id']}（{e['name']}）：事件前收盤 {dates[q['pre']]} {closes[q['pre']]!r}；"
                 + ("高點之前或當天" if m["lead_in"] else f"事件前已跌 {q['before']!r}% → {m['before_pct']}") + f"；事件後到谷底再跌 {q['after']!r}% → {m['after_pct']}")
    L += ["", "【排名、每週】", f"  名次 {x['rank']}、週次 {x['week']}、那一週的星期一 {x['week_start']}、已討論 {x['done']}"]
    L += ["", f"【外部估計】{len(x['ext'])} 筆（段內事件的外部估計合在一起）"]
    for e in x["ext"]:
        L.append(f"  {e['event']}｜{e['usd_bn']} 十億美元｜{e['scope_label'] or '範圍見說明'}｜{e['period'] or e['as_of'] or '—'}｜{e['quality_label']}｜{e['source'][:50]}｜{e['origin']}")
    return "\n".join(L) + "\n"


def site_line(dbg):
    """接起來的那條線（從任何一段的原始數字裡拿；沒有任何段 → None）。"""
    return next((v["line"] for v in dbg.values() if isinstance(v, dict) and v.get("kind") == "episode"), None)


def check_text(eid, site, dbg):
    """--check：這一段或這個事件每一步的原始數字（未四捨五入）與 site.json 的值，給人手算核對。"""
    ep = next((e for e in site["events"]["episodes"] if e["id"] == eid), None)
    if ep is not None:
        return check_episode_text(ep, site, dbg[eid])
    x = next((e for e in site["events"]["list"] if e["id"] == eid), None)
    if x is None:
        return (f"找不到 {eid}。\n段：{'、'.join(e['id'] for e in site['events']['episodes'])}\n事件：{'、'.join(e['id'] for e in site['events']['list'])}\n")
    d = dbg[eid]
    L = [f"事件 {x['id']}｜{x['date']}｜{x['name']}｜{x['cat_name']}｜來源 {x['src']}", f"用的全球指數：{x['index_name']}（事件日 {'≥' if x['index'] == 'acwi' else '<'} {ACWI_FROM}）",
         f"所在的段：{x['episode'] or '不在任何一段裡（不排名）'}" + ("（這一段的數字用 --check " + x["episode"] + " 看）" if x["episode"] else "")]
    if d.get("gap") and site_line(dbg):
        ln, g = site_line(dbg), d["gap"]
        L.append(f"當時離高點（接起來的那條線）：事件前收盤 {ln['dates'][g['pre']]} {ln['closes'][g['pre']]!r}；{EVENT_SINCE[:4]} 年第一個收盤到那天為止的最高收盤 {g['top']!r}"
                 f" → 低 {100 * (1 - ln['closes'][g['pre']] / g['top'])!r}%  → site.json gap_pct＝{x['gap_pct']}")
    if not x["ok"]:
        L.append(f"算不出來：{x['why']}")
    else:
        w, dates, closes = d["w"], d["dates"], d["closes"]
        i0 = w["i0"]
        L += ["", "【事件前收盤】", f"  事件日之前最後一個收盤：{dates[i0]}  {closes[i0]!r}",
              f"  事件日起已有 {w['n_after']} 個交易日的收盤（資料到 {dates[-1]}）",
              "  事件日起前 3 個交易日：" + "、".join(f"{dates[k]} {closes[k]!r}" for k in range(i0 + 1, min(i0 + 4, len(dates))))]
        L += ["", "【事件前全球市值】"]
        if d["base"]:
            y, v, bi = d["base"]
            L += [f"  世界銀行 CM.MKT.LCAP.CD（WLD）{y} 年：{v!r} 美元", f"  {y} 年最後一個收盤：{dates[bi]}  {closes[bi]!r}",
                  f"  事件前全球市值＝{v!r} ÷ 1e9 × {closes[i0]!r} ÷ {closes[bi]!r} ＝ {d['cap_pre']!r} 十億美元  → site.json cap_pre_bn＝{x['cap_pre_bn']}"]
        else:
            L.append(f"  {x['why']}")
        L += ["", f"【{WIN} 日內】（位置 {i0 + 1}～{min(i0 + WIN, len(dates) - 1)}：{dates[i0 + 1]}～{dates[min(i0 + WIN, len(dates) - 1)]}）"]
        if w["low_i"] is None:
            lo = min(range(i0 + 1, min(i0 + WIN, len(dates) - 1) + 1), key=lambda k: (closes[k], k))
            L.append(f"  窗內最低收盤 {dates[lo]} {closes[lo]!r} ≥ 事件前收盤 {closes[i0]!r} → 跌幅 0")
        else:
            li = w["low_i"]
            L += [f"  最低收盤：{dates[li]}  {closes[li]!r}（事件日起第 {li - i0} 個交易日）",
                  f"  跌幅＝1 − {closes[li]!r} ÷ {closes[i0]!r} ＝ {w['dd60']!r}  → site.json w60.dd_pct＝{x['w60']['dd_pct']}",
                  f"  影響市值＝{d['cap_pre']!r} × {w['dd60']!r} ＝ {d['cap_pre'] * w['dd60'] if d['cap_pre'] is not None else None!r} 十億美元  → w60.loss_bn＝{x['w60']['loss_bn']}"]
            ti = w["trough_i"]
            L += ["", f"【到谷底】（從 {dates[li]} 往後，最多到第 {CAP} 個交易日" + (f" {dates[i0 + CAP]}" if i0 + CAP < len(dates) else f"；資料只到 {dates[-1]}") + "）"]
            if w["rec_i"] is not None:
                L.append(f"  第一次收盤 ≥ 事件前收盤：{dates[w['rec_i']]}  {closes[w['rec_i']]!r}（第 {w['rec_i'] - i0} 個交易日）；前一個收盤 {dates[w['rec_i'] - 1]} {closes[w['rec_i'] - 1]!r}")
            else:
                L.append("  " + (f"看滿 {CAP} 個交易日都沒有收回（capped）" if w["capped"] else "資料還沒走到上限、也還沒收回（open）"))
            L += [f"  最低收盤：{dates[ti]}  {closes[ti]!r}（第 {ti - i0} 個交易日）",
                  f"  跌幅＝1 − {closes[ti]!r} ÷ {closes[i0]!r} ＝ {w['dd']!r}  → trough.dd_pct＝{x['trough']['dd_pct']}",
                  f"  影響市值＝{d['cap_pre']!r} × {w['dd']!r} ＝ {d['cap_pre'] * w['dd'] if d['cap_pre'] is not None else None!r} 十億美元  → trough.loss_bn＝{x['trough']['loss_bn']}"]
        L += ["", "【占全球 GDP】"]
        if d["gdp"]:
            L += [f"  世界銀行 NY.GDP.MKTP.CD（WLD）{d['gdp'][0]} 年：{d['gdp'][1]!r} 美元（＝{d['gdp_bn']!r} 十億美元）",
                  f"  → w60.gdp_pct＝{x['w60']['gdp_pct']}、trough.gdp_pct＝{x['trough']['gdp_pct']}"]
        else:
            L.append("  世界銀行沒有前一年的全球 GDP")
    L += ["", "【台股】"]
    t = x["tw"]
    if not t["ok"]:
        L.append(f"  算不出來：{t['why']}")
    else:
        tw, td, tc, tb = d["tw"], d["tw_dates"], d["tw_closes"], d["tw_base"]
        L += [f"  事件前收盤：{td[tw['i0']]}  {tc[tw['i0']]!r}", f"  央行 EG27M01 上市總市值 {tb[0]}：{tb[1]!r} 百萬元；{tb[0]} 最後一個收盤：{td[tb[2]]}  {tc[tb[2]]!r}",
              f"  事件前市值＝{tb[1]!r} ÷ 100 × {tc[tw['i0']]!r} ÷ {tc[tb[2]]!r} ＝ {d['tw_cap_yi']!r} 億元  → tw.cap_pre_yi＝{t['cap_pre_yi']}"]
        if tw["low_i"] is None:
            L.append(f"  事件日起 {WIN} 個交易日內沒有低於事件前收盤 → 跌幅 0")
        else:
            L += [f"  {WIN} 日內最低：{td[tw['low_i']]}  {tc[tw['low_i']]!r} → 跌幅 {tw['dd60']!r}（tw.w60.dd_pct＝{t['w60']['dd_pct']}、loss_yi＝{t['w60']['loss_yi']}）",
                  f"  到谷底最低：{td[tw['trough_i']]}  {tc[tw['trough_i']]!r} → 跌幅 {tw['dd']!r}（tw.trough.dd_pct＝{t['trough']['dd_pct']}、loss_yi＝{t['trough']['loss_yi']}）；"
                  + (f"收回 {td[tw['rec_i']]}" if tw["rec_i"] is not None else "沒有收回（capped）" if tw["capped"] else "還沒收回（open）")]
    L += ["", f"【四大市場同期變動】（事件後第 {WIN} 個交易日的收盤相對事件前收盤）"]
    for key, sym, unit, nm in MOVES:
        raw = d["moves"].get(key)
        if raw:
            L.append(f"  {nm}（{sym}）：{raw['pre_date']} {raw['pre']!r} → {raw['date']} {raw['close']!r}  → moves.{key}＝{x['moves'][key]} {'bp' if unit == 'bp' else '%'}")
        else:
            L.append(f"  {nm}（{sym}）：null（{x['moves']['why'].get(key)}）")
    L += ["", f"【其他】有事件研究表 {x['has_table']}"]
    L += ["", f"【外部估計】{len(x['ext'])} 筆"]
    for e in x["ext"]:
        L.append(f"  {e['usd_bn']} 十億美元｜{e['scope_label'] or '範圍見說明'}｜{e['period'] or e['as_of'] or '—'}｜{e['quality_label']}｜{e['source'][:50]}｜{e['origin']}")
    return "\n".join(L) + "\n"


# ───────────────────────── 自我測試（封閉：合成資料、暫存目錄、不連網） ─────────────────────────

ANNUAL_OK = dict(year=1992, edition=2001, fj_buy_pct=0.13, fj_sell_pct=0.12, fi_buy_pct=0.0, fi_sell_pct=0.01, pct_exact=False, turnover_k=5917078910,
                 turnover_basis="stock", buy_yi=154, sell_yi=154, net_yi=0, err_yi=24, sign_uncertain=True, sign_note="加起來是 0",
                 url="https://example.invalid/a.zip", url_turnover="https://example.invalid/b.zip")       # selftest 用的兩年（數字取自真實的 1992、1999）
ANNUAL_OK2 = dict(year=1999, edition=1999, fj_buy_pct=1.4132071687041463, fj_sell_pct=0.9940836470867696, fi_buy_pct=0.000847573744721671,
                  fi_sell_pct=0.012918719017047709, pct_exact=True, turnover_k=29466876165, turnover_basis="market_ex_bond", buy_yi=8334, sell_yi=5935,
                  net_yi=2399, err_yi=0, sign_uncertain=False, sign_note="", url="https://example.invalid/a.zip", url_turnover="https://example.invalid/b.zip")


def _bdays(start, n):
    """從 start 起 n 個平日（週一到週五）的日期。"""
    out, d = [], dt.date.fromisoformat(start)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def selftest():
    import shutil
    import tempfile
    fails = []

    def chk(cond, what):
        """一項檢查。cond 是值，或不帶參數的函式（條件本身出例外——例如索引不存在——只記這一項失敗，後面的檢查照跑）。"""
        try:
            ok = cond() if callable(cond) else cond
        except Exception as e:  # noqa: BLE001 - 檢查本身出錯也是失敗
            fails.append(f"{what}〔檢查時出錯：{type(e).__name__}: {e}〕")
            return
        if not ok:
            fails.append(what)

    def part(name, fn, *args):
        """跑一個部分；中途出例外（不是某一項條件，而是準備資料的那幾行）只記一筆失敗，其他部分照跑。"""
        try:
            fn(*args)
        except Exception as e:  # noqa: BLE001
            fails.append(f"{name}：中途出錯，這個部分後面的檢查沒有跑〔{type(e).__name__}: {e}〕")

    part("事件的兩個窗與事件前市值", _selftest_windows, chk)
    part("段的規則、事件歸段、排序、每週", _selftest_episodes, chk)
    part("月底值與月份", _selftest_months, chk)
    part("來源解析", _selftest_parse, chk)
    part("補充檔與每週設定的驗證", _selftest_extra, chk)
    part("外資月合計與融資月底值", _selftest_tw, chk)
    part("對帳說明與缺檔提醒", _selftest_notes, chk)
    part("小型情境（排序、段名、高點日前後的事件）", _selftest_mini, chk)

    # ── 7～10 要用到暫存目錄 ──
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_longview_"))
    try:
        part("美國財政部每日殖利率", _selftest_ust, tmp, chk)
        part("快取更新、證交所回補、整包整理、寫檔", _selftest_files, tmp, chk)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if fails:
        print(f"LONGVIEW SELFTEST FAILED（{len(fails)} 項）：")
        for f in fails:
            print("  ✗ " + f)
        return 1
    print("LONGVIEW SELFTEST PASSED")
    return 0


def _selftest_windows(chk):
    # ── 1. 兩個窗的規則 ──
    ds = _bdays("2000-01-03", 1200)
    flat = [100.0] * 1200
    ev = ds[100]                                    # 事件日＝第 100 個位置；事件前收盤＝位置 99

    def path(**pts):                                # 位置（相對事件前收盤 i0=99 的第幾個交易日）→ 收盤，其餘 100
        c = list(flat)
        for k, v in pts.items():
            c[99 + int(k[1:])] = v
        return c
    w = drawdown(ds, flat, ev)
    chk(lambda: w and w["i0"] == 99 and w["dd60"] == 0 and w["dd"] == 0 and w["low_i"] is None and w["trough_i"] is None and not w["capped"] and not w["open_"],
        "沒跌：兩個窗都是 0、沒有谷底")
    c = path(d1=101.0, d2=102.0)
    w = drawdown(ds, c, ev)
    chk(lambda: w["dd60"] == 0 and w["low_i"] is None, "窗內都高於事件前收盤：跌幅 0")
    c = [100.0] * 1200
    for k in range(100, 300):                       # 第 1～200 個交易日都在 pre 以下；第 30 日 90、第 100 日 70；第 201 日收回
        c[k] = 95.0
    c[99 + 30], c[99 + 100] = 90.0, 70.0
    w = drawdown(ds, c, ev)
    chk(lambda: abs(w["dd60"] - 0.10) < 1e-12 and w["low_i"] == 99 + 30, "60 日內：最低在第 30 日、跌 10%")
    chk(lambda: abs(w["dd"] - 0.30) < 1e-12 and w["trough_i"] == 99 + 100 and w["rec_i"] == 99 + 201 and not w["capped"] and not w["open_"],
        "60 日後才更低：谷底在第 100 日、跌 30%、第 201 日收回")
    c = [100.0] * 100 + [80.0] * 1100               # 一路沒收回，第 500 日 60、第 800 日 50（超過 756，不能算）
    c[99 + 500], c[99 + 800] = 60.0, 50.0
    w = drawdown(ds, c, ev)
    chk(lambda: w["capped"] and not w["open_"] and w["rec_i"] is None and w["trough_i"] == 99 + 500 and abs(w["dd"] - 0.40) < 1e-12,
        "3 年內沒收回：capped、谷底只找到第 756 日為止")
    c2 = c[:99 + 400]                               # 資料只到第 399 日：還沒到上限也沒收回
    w = drawdown(ds[:len(c2)], c2, ev)
    chk(lambda: w["open_"] and not w["capped"] and w["trough_i"] == 99 + 1 and abs(w["dd"] - 0.20) < 1e-12, "資料還沒走完：open、不是 capped")
    c = path(d5=95.0, d20=100.0, d50=90.0, d70=100.0)   # 跌、收回、60 日內再跌更深、第 70 日收回
    w = drawdown(ds, c, ev)
    chk(lambda: w["low_i"] == 99 + 50 and w["trough_i"] == 99 + 50 and w["rec_i"] == 99 + 51 and abs(w["dd"] - 0.10) < 1e-12,
        "60 日內先跌後收回再跌更深：從 60 日內的低點起算（第 50 日），隔天收盤 100 ≥ 事件前收盤＝收回")
    c = path(d10=90.0, d20=90.0)
    w = drawdown(ds, c, ev)
    chk(lambda: w["low_i"] == 99 + 10, "同值的最低收盤取最早一天")
    c = path(d61=50.0)
    w = drawdown(ds, c, ev)
    chk(lambda: w["dd60"] == 0 and w["dd"] == 0, "第 61 個交易日才跌：不在 60 日窗內，而且窗內沒跌 → 0")
    c = path(d60=90.0, d61=50.0, d62=100.0)
    w = drawdown(ds, c, ev)
    chk(lambda: w["low_i"] == 99 + 60 and abs(w["dd60"] - 0.1) < 1e-12 and w["trough_i"] == 99 + 61 and abs(w["dd"] - 0.5) < 1e-12 and w["rec_i"] == 99 + 62,
        "第 60 個交易日算在窗內；第 61 日更低算到谷底")
    w = drawdown(ds[:120], [100.0] * 100 + [95.0] * 9 + [90.0] * 11, ev)
    chk(lambda: w["n_after"] == 20 and abs(w["dd60"] - 0.1) < 1e-12 and w["low_i"] == 99 + 10 and w["open_"] and not w["capped"], "事件後只有 20 個交易日：照現有資料算、標 open")
    chk(lambda: drawdown(ds, flat, ds[0]) is None and drawdown(ds, flat, "2099-01-01") is None and drawdown([], [], ev) is None,
        "事件日之前沒有收盤／事件後沒有收盤／沒有資料 → None")
    c = path(d3=90.0)
    c[99 + 756] = 85.0                               # 第 756 日算在內；中間都是 100 ≥ pre → 早就收回，不會走到
    w = drawdown(ds, c, ev)
    chk(lambda: w["rec_i"] == 99 + 4 and w["trough_i"] == 99 + 3, "收回後就停，不再往後找")
    c = [100.0] * 100 + [90.0] * 1100
    c[99 + 756], c[99 + 757] = 60.0, 10.0
    w = drawdown(ds, c, ev)
    chk(lambda: w["trough_i"] == 99 + 756 and w["capped"], "第 756 個交易日算在內、第 757 日不算")

    # ── 2. 事件前市值：前一年年底值 × 指數比例（含年初事件） ──
    ds2 = _bdays("1999-12-01", 600)
    cl2 = [200.0 + 0.1 * i for i in range(600)]
    ye = year_end_idx(ds2, 1999)
    chk(lambda: ds2[ye] == "1999-12-31" and year_end_idx(ds2, 1998) is None, "那一年最後一個收盤／沒有那一年 → None")
    annual = {1999: 5e12, 2000: 6e12}
    b = base_value(annual, ds2, "2000-01-03")          # 年初第一個交易日的事件：事件前收盤＝1999-12-31＝前一年最後一個收盤 → 比例 1
    chk(lambda: b == (1999, 5e12, ye) and idx_before(ds2, "2000-01-03") == ye, "年初事件：前一年年底值、比例＝1")
    b = base_value(annual, ds2, "2000-06-15")
    i0 = idx_before(ds2, "2000-06-15")
    chk(lambda: b[0] == 1999 and abs(b[1] * cl2[i0] / cl2[b[2]] - 5e12 * cl2[i0] / cl2[ye]) < 1e-3, "年中事件：前一年年底值 × 事件前收盤 ÷ 前一年最後收盤")
    b = base_value(annual, ds2, "2001-02-01")
    chk(lambda: b[0] == 2000 and ds2[b[2]] == "2000-12-29", "隔年事件用隔年前一年（2000）的值與 2000 年最後一個收盤")
    chk(lambda: base_value({1998: 1e12}, ds2, "2000-06-15") is None, "前一年沒有世銀值、更早那年指數沒有收盤 → None")
    chk(lambda: base_value({1999: 5e12}, ds2, "2001-03-01") == (1999, 5e12, ye), "前一年（2000）沒有世銀值 → 往前用 1999（會標 cap_fallback）")
    chk(lambda: annual_value({1998: 9.0}, "2000-05-01") == (1998, 9.0) and annual_value({1990: 1.0}, "2000-05-01") is None, "年資料往前找最多 2 年")
    tb = tw_base({"1999-12": 123.0}, ds2, "2000-01-20")
    chk(lambda: tb == ("1999-12", 123.0, ye), "台股：事件前一個月月底值與那個月最後一個收盤")
    chk(lambda: tw_base({"1999-12": 123.0}, ds2, "2000-03-10") == ("1999-12", 123.0, ye) and tw_base({"1999-08": 1.0}, ds2, "2000-03-10") is None,
        "台股：前一個月沒有值就往前找，最多 3 個月")
    v, why, raw = move_after(ds, [100.0 + i for i in range(1200)], ev, "pct")
    chk(lambda: abs(v - 100 * ((100.0 + 159) / (100.0 + 99) - 1)) < 1e-12 and raw["date"] == ds[159], "同期變動：第 60 個交易日的收盤相對事件前收盤（%）")
    v, why, raw = move_after(ds, [5.0 + 0.01 * i for i in range(1200)], ev, "bp")
    chk(lambda: abs(v - 60.0) < 1e-9, "同期變動：殖利率用基點")
    chk(lambda: move_after(ds, flat, ds[1170], "pct")[0] is None and move_after(ds, flat, ds[0], "pct")[0] is None and move_after([], [], ev, "pct")[0] is None,
        "同期變動：不滿 60 個交易日／事件前沒有資料 → None")
    chk(lambda: move_after(ds, [-1.0] * 1200, ev, "pct")[0] is None, "同期變動：價格不是正數 → None")


def _selftest_episodes(chk):
    # ── 3. 段的規則、事件歸段、排序、每週 ──
    def eps_of(c, start=0):
        return [(e["p"], e["t"], e["rec"], e["depth"]) for e in find_episodes([float(v) for v in c], start)]
    chk(lambda: eps_of([100, 90, 100]) == [(0, 1, 2, 0)], "門檻：剛好跌 10% 算一段（電腦算出來是 0.09999999999999998，不能因為浮點誤差漏掉）")
    chk(lambda: eps_of([100, 90.01, 100]) == [] and eps_of([100, 90.004, 100]) == [], "門檻：跌 9.99% 不算；跌 9.996%（四捨五入後是 10.00%）也不算——用未進位的值比")
    chk(lambda: eps_of([110, 99, 110]) == [(0, 1, 2, 0)] and eps_of([70, 63, 70]) == [(0, 1, 2, 0)] and eps_of([130, 117, 131]) == [(0, 1, 2, 0)], "門檻：別的價位剛好 10% 也算")
    chk(lambda: eps_of([100, 50, 80, 60, 70, 62, 80, 100]) == [(0, 1, 7, 0), (2, 3, 6, 1), (4, 5, 6, 2)],
        "巢狀兩層：外層 100→50；回升途中 80→60 另算一段（第 1 層）；它的回升途中 70→62 再算一段（第 2 層），收回日＝回到 70 以上那天")
    e3 = find_episodes([100.0, 50.0, 80.0, 60.0, 70.0, 62.0, 80.0, 100.0])
    chk(lambda: e3[0]["parent"] is None and e3[1]["parent"] is e3[0] and e3[2]["parent"] is e3[1] and abs(e3[2]["dd"] - (1 - 62 / 70)) < 1e-12, "巢狀：parent 指到外層那一段、跌幅從自己的反彈高點算")
    chk(lambda: eps_of([100, 50, 80, 60, 100]) == [(0, 1, 4, 0), (2, 3, 4, 1)], "巢狀段到外層收回日都沒回到自己的高點：收回日＝外層收回日")
    chk(lambda: eps_of([100, 50, 54, 50.5, 100]) == [(0, 1, 4, 0)], "回升途中只回跌 6.5%：不另算一段")
    chk(lambda: eps_of([100, 80, 85]) == [(0, 1, None, 0)], "進行中：到資料結尾還沒回到高點，rec 是 None、谷底是到目前為止的最低")
    chk(lambda: eps_of([100, 50, 80, 70]) == [(0, 1, None, 0), (2, 3, None, 1)], "進行中的段裡還有進行中的巢狀段")
    chk(lambda: eps_of([100, 95]) == [] and eps_of([100]) == [] and eps_of([]) == [], "跌不到門檻／只有一筆／沒有資料 → 沒有段")
    chk(lambda: eps_of([100, 85, 100, 99, 101]) == [(0, 1, 2, 0)], "收回日：收盤剛好等於高點收盤那天就算收回")
    chk(lambda: eps_of([100, 100, 89, 100]) == [(1, 2, 3, 0)], "高點同值取較晚那天")
    chk(lambda: eps_of([100, 80, 80, 100]) == [(0, 1, 3, 0)], "谷底同值取最早那天")
    chk(lambda: eps_of([100, 80, 120, 100, 120]) == [(0, 1, 2, 0), (2, 3, 4, 0)], "收回日同時是新的累計最高：下一段從那天起算")
    chk(lambda: eps_of([200, 100, 200, 180, 150, 180]) == [(0, 1, 2, 0), (2, 4, None, 0)] and eps_of([200, 100, 200, 180, 150, 180], 2) == [(2, 4, None, 0)]
        and eps_of([150, 100, 95, 89, 100], 1) == [(1, 3, 4, 0)], "起點之前的收盤不算：累計最高從起點那天開始")
    import random
    rng = random.Random(20261205)
    n_eps, max_depth = 0, 0
    for trial in range(40):                             # 隨機走勢：逐段用定義檢查（不重疊、巢狀在外層回升期裡、高點／谷底／收回日都合定義、沒有漏掉的段）
        c, v = [], 100.0
        for _ in range(900):
            v *= 1 + rng.gauss(0, 0.02)
            c.append(v)
        st = trial % 3 * 7
        eps = find_episodes(c, st)
        bad = []
        for a_, b_ in zip(eps, eps[1:]):
            if a_["t"] >= b_["p"]:
                bad.append("高點～谷底重疊")
        for e in eps:
            lo = e["parent"]["t"] if e["parent"] else st
            hi = (e["parent"]["rec"] if e["parent"]["rec"] is not None else len(c) - 1) if e["parent"] else len(c) - 1
            end = e["rec"] if e["rec"] is not None else len(c)
            if not (lo <= e["p"] < e["t"] < end <= hi + (e["rec"] is None)):
                bad.append("位置順序或不在外層的回升期裡")
            if c[e["p"]] != max(c[lo:e["p"] + 1]) or any(c[k] >= c[e["p"]] for k in range(e["p"] + 1, end)):
                bad.append("高點不是累計最高，或收回日之前就有收盤回到高點")
            if e["rec"] is not None and c[e["rec"]] < c[e["p"]]:
                bad.append("收回日的收盤低於高點")
            if e["t"] != min(range(e["p"] + 1, end), key=lambda k: (c[k], k)) or 1 - c[e["t"]] / c[e["p"]] < EP_MIN - EP_EPS:
                bad.append("谷底不是最低收盤或跌幅不到門檻")
            if e["depth"] != (e["parent"]["depth"] + 1 if e["parent"] else 0):
                bad.append("層數")
        top, m, cover = [e for e in eps if e["depth"] == 0], c[st], set()
        for e in top:
            cover.update(range(e["p"] + 1, e["rec"] if e["rec"] is not None else len(c)))
        for k in range(st, len(c)):                     # 最外層不漏：相對累計最高跌到門檻的每一天，都在某一段的高點與收回日之間
            m = max(m, c[k])
            if 1 - c[k] / m >= EP_MIN - EP_EPS and k not in cover:
                bad.append("漏掉一段")
                break
        chk(lambda: not bad, f"隨機走勢第 {trial} 條：{sorted(set(bad))}（{len(eps)} 段）")
        n_eps, max_depth = n_eps + len(eps), max([max_depth] + [e["depth"] for e in eps])
    chk(lambda: n_eps >= 200 and max_depth >= 2, f"隨機走勢要真的測到很多段與多層巢狀（{n_eps} 段、最深第 {max_depth} 層）")
    de = ["2000-01-03", "2000-02-01", "2000-03-01", "2000-04-03"]
    ids = [e["id"] for e in episode_ids(de * 2, [dict(p=0, t=1), dict(p=2, t=3), dict(p=4, t=5), dict(p=6, t=7)])]
    chk(lambda: ids == ["ep2000-02", "ep2000-04", "ep2000-02b", "ep2000-04b"] and all(re.fullmatch(EP_ID, i) for i in ids), f"段代碼＝ep＋谷底月份；同月第二個谷底加 b（{ids}）")
    A = dict(id="A", peak_date="2000-03-31", trough_date="2000-06-30")
    B = dict(id="B", peak_date="2000-07-15", trough_date="2000-07-20")
    C = dict(id="C", peak_date="2000-07-25", trough_date="2000-09-01")
    asg = assign_events([("d30", "2000-03-01"), ("d31", "2000-02-29"), ("peak", "2000-03-31"), ("tr", "2000-06-30"), ("tr1", "2000-07-01"),
                         ("inA", "2000-06-20"), ("gap", "2000-07-05"), ("far", "2001-01-01")], [A, B, C])
    chk(lambda: asg.get("d30") == "A" and "d31" not in asg, "事件歸段：高點前第 30 天算、第 31 天不算")
    chk(lambda: asg.get("peak") == "A" and asg.get("tr") == "A", "事件歸段：高點當天、谷底當天都算在這一段")
    chk(lambda: asg.get("inA") == "A", "事件歸段：日期在前一段的高點～谷底裡、同時也在後一段高點前 30 天內 → 歸日期所在的前一段")
    chk(lambda: asg.get("tr1") == "B" and asg.get("gap") == "B", "事件歸段：前一段谷底隔天起不屬於前一段；同時在兩段高點前 30 天內 → 歸高點比較早的那一段")
    chk(lambda: "far" not in asg and assign_events([("x", "2000-07-01")], [A]) == {}, "事件歸段：谷底隔天、又不在任何一段高點前 30 天內 → 不屬於任何一段")
    try:
        assign_events([("x", "2000-05-01")], [A, dict(id="Z", peak_date="2000-04-15", trough_date="2000-05-15")])
        chk(False, "兩段的高點～谷底重疊要報錯")
    except FormatError:
        pass
    wdd, add_ = ["1988-12-28", "1988-12-29", "1988-12-30", "1989-01-02"], ["1988-12-29", "1988-12-30", "1989-01-02", "1989-01-03"]
    ln = splice_line((wdd, [400.0, 410.0, 420.0, 999.0]), (add_, [99.0, 105.0, 106.0, 107.0]))
    chk(lambda: ln["join"] == "1988-12-30" and ln["k"] == 0.25 and ln["dates"] == wdd[:3] + add_[2:] and ln["closes"] == [100.0, 102.5, 105.0, 106.0, 107.0]
        and ln["which"] == ["world"] * 3 + ["acwi"] * 2 and ln["raw"] == [400.0, 410.0, 420.0, 106.0, 107.0],
        "接起來的一條線：1988 年最後一個收盤（含）以前是 MSCI World × 常數、之後是 MSCI ACWI，接軌日兩者相等")
    ln = splice_line((wdd[:2], [400.0, 410.0]), (add_, [102.5, 105.0, 106.0, 107.0]))
    chk(lambda: ln["join"] == "1988-12-29" and ln["k"] == 0.25 and ln["dates"] == wdd[:2] + add_[1:], "接軌日＝那一年兩條線都有收盤的最後一天")
    for bad_w, what in ((([], []), "MSCI World 沒有資料"), ((["1989-01-02"], [1.0]), "MSCI World 在 1988 年沒有收盤")):
        try:
            splice_line(bad_w, (add_, [99.0, 105.0, 106.0, 107.0]))
            chk(False, f"接不起來要報錯：{what}")
        except FormatError:
            pass
    cd = ["2000-01-03", "2000-01-04", "2000-01-10", "2000-03-01"]
    chk(lambda: close_on(cd, "2000-01-04")[0] == 1 and close_on(cd, "2000-01-08")[0] == 1 and close_on(cd, "2000-01-25")[0] == 2 and close_on(cd, "2000-01-26")[0] is None
        and "超過 15 天" in close_on(cd, "2000-01-26")[1] and close_on(cd, "1999-12-31")[0] is None and close_on([], "2000-01-04")[0] is None,
        "那天或之前最後一個收盤：早超過 15 天、之前沒有收盤、沒有資料 → None 並寫原因")
    v, why, raw = move_between(cd, [100.0, 110.0, 99.0, 50.0], "2000-01-04", "2000-01-11", "pct")
    chk(lambda: abs(v + 10.0) < 1e-9 and raw["to_date"] == "2000-01-10" and move_between(cd, [1.0, 2.0, 2.5, 3.0], "2000-01-04", "2000-01-10", "bp")[0] == 50.0
        and move_between(cd, [1.0, -2.0, 2.5, 3.0], "2000-01-04", "2000-01-10", "pct")[0] is None and move_between(cd, [1.0] * 4, "1999-01-01", "2000-01-10", "pct")[0] is None,
        "段的同期變動：高點日收盤 → 谷底日收盤（% 或基點）；價格不是正數、沒有資料 → None")
    rows = [dict(id="ep1", peak_date="2001-01-01", loss=100.0), dict(id="ep2", peak_date="2001-09-11", loss=300.0), dict(id="ep3", peak_date="2002-07-01", loss=300.0),
            dict(id="ep4", peak_date="2008-09-15", loss=900.0), dict(id="ep5", peak_date="2010-01-01", loss=None)]
    rows.append(dict(id="ep3b", peak_date="2002-07-01", loss=300.0))
    order = order_by(rows[::-1], lambda x: x["loss"])            # 輸入順序倒過來：同額時的先後要靠高點日與代碼決定，不能靠輸入順序
    chk(lambda: order == ["ep4", "ep2", "ep3", "ep3b", "ep1", "ep5"], f"排名：金額由大到小、同額依高點日再依代碼（和輸入順序無關）、算不出的排最後（{order}）")
    order = [i for i in order if i != "ep3b"]
    wk = assign_weeks(order, "2026-12-07", {"ep2"})
    chk(lambda: wk["ep4"] == (1, "2026-12-07") and wk["ep2"] == (None, None) and wk["ep3"] == (2, "2026-12-14") and wk["ep5"] == (4, "2026-12-28"), "已討論的不佔週次；有開始日才有每週日期")
    chk(lambda: assign_weeks(order, "", set())["ep1"] == (4, None), "沒設開始日：只有週次、沒有日期")


def _selftest_months(chk):
    # ── 4. 月底值與月份 ──
    md = ["2026-10-29", "2026-10-30", "2026-11-02", "2026-11-27"]
    me = month_end(md, [1.0, 2.0, 3.0, 4.0], "2026-11")
    chk(lambda: me == {"2026-10": (2.0, "2026-10-30")}, "最後一個月還沒走到最後一個平日（11-30）→ 不輸出")
    me = month_end(md + ["2026-11-30"], [1.0, 2.0, 3.0, 4.0, 5.0], "2026-11")
    chk(lambda: me.get("2026-11") == (5.0, "2026-11-30"), "最後一筆就在那個月最後一個平日 → 輸出")
    me = month_end(md + ["2026-12-01"], [1.0, 2.0, 3.0, 4.0, 5.0], "2026-11")
    chk(lambda: me.get("2026-11") == (4.0, "2026-11-27") and "2026-12" not in me, "後面還有更晚月份的資料 → 那個月確定走完；超過 last_month 的不輸出")
    chk(lambda: last_weekday("2026-05") == "2026-05-29" and last_weekday("2026-12") == "2026-12-31" and last_weekday("2024-02") == "2024-02-29", "每月最後一個平日")
    chk(lambda: month_range("1999-11", "2000-02") == ["1999-11", "1999-12", "2000-01", "2000-02"] and month_add("2000-01", -1) == "1999-12" and month_add("1999-12", 14) == "2001-02",
        "月份加減")
    chk(lambda: last_complete_month(dt.date(2026, 12, 4)) == "2026-11" and last_complete_month(dt.date(2027, 1, 1)) == "2026-12", "最新完整月＝上個月")
    # 2026-12-07 查核：last_complete_month 只是日曆上的上限，每條日線還要自己證明走完那個月（month_end 的最後一個月規則）。以下鎖住這個行為
    def cal(a, b, hol=()):
        out, d = [], dt.date.fromisoformat(a)
        while d <= dt.date.fromisoformat(b):
            if d.weekday() < 5 and d.isoformat() not in hol:
                out.append(d.isoformat())
            d += dt.timedelta(days=1)
        return out

    def ends(days, today):
        """日線 days（收盤＝第幾天）、今天 today → {月: 月底那一天}。"""
        return {m: d for m, (_v, d) in month_end(days, [float(i) for i in range(len(days))], last_complete_month(dt.date.fromisoformat(today))).items()}
    full = cal("2026-08-03", "2026-12-04")
    want = {"2026-08": "2026-08-31", "2026-09": "2026-09-30", "2026-10": "2026-10-30", "2026-11": "2026-11-30"}
    chk(lambda: ends(full, "2026-12-07") == want, "日線走到 12 月：8～11 月都輸出，月底＝各月最後一個交易日（10-31 是週六 → 10-30）")
    for k in (1, 5, 8):
        chk(lambda k=k: ends([d for d in full if d <= "2026-11-30"][:-k], "2026-12-01") == {m: want[m] for m in ("2026-08", "2026-09", "2026-10")},
            f"日線落後 {k} 個交易日（今天 12-01）→ 11 月不輸出、停在 10 月，8～10 月和日線完整時相同")
    chk(lambda: ends(cal("2026-05-01", "2026-05-29"), "2026-06-01") == {"2026-05": "2026-05-29"} and ends(cal("2026-05-01", "2026-05-28"), "2026-06-01") == {},
        "月底是週末（05-31 週日）：日線到 05-29（最後一個平日）就算走完；只到 05-28 不算")
    tw_hol = ("2026-09-28", "2026-09-29", "2026-09-30")
    sep = cal("2026-09-01", "2026-10-02", tw_hol)
    chk(lambda: ends([d for d in sep if d <= "2026-09-25"], "2026-10-02") == {} and ends(sep, "2026-10-05")["2026-09"] == "2026-09-25",
        "連假跨月（09-28～09-30 休市）：日線到 09-25 時先不輸出 9 月（不用休市表推算）；10 月的交易日一進來，9 月月底＝09-25")
    chk(lambda: ends(cal("2024-03-01", "2024-03-28"), "2024-04-01") == {} and ends(cal("2024-03-01", "2024-04-01", ("2024-03-29",)), "2024-04-02")["2024-03"] == "2024-03-28",
        "月底最後一個平日休市（2024-03-29 耶穌受難日）：日線到 03-28 先不輸出；4 月的資料進來才輸出 03-28")
    yr = cal("2026-12-01", "2027-01-05", ("2027-01-01",))
    chk(lambda: ends([d for d in yr if d <= "2026-12-31"], "2027-01-02") == {"2026-12": "2026-12-31"}
        and ends([d for d in yr if d <= "2026-12-30"], "2027-01-02") == {} and "2027-01" not in ends(yr, "2027-01-31"),
        "跨年：日線到 12-31 → 12 月輸出；只到 12-30（落後 1 天）→ 不輸出；1 月（當月）不輸出")
    chk(lambda: all("2026-12" not in ends(cal("2026-11-02", t), t) for t in ("2026-12-04", "2026-12-31")),
        "當月永遠不輸出（日線已經走到月底那天也一樣）")
    lng = cal("2016-01-04", "2026-12-04")
    chk(lambda: ends(lng, "2026-12-07") == {m: max(d for d in lng if d[:7] == m) for m in month_range("2016-01", "2026-11")},
        "歷史月份全部輸出，月底＝那個月最後一個交易日（2016-01～2026-11，逐月對照）")
    lasts = {}
    for d in [x for x in full if x <= "2026-11-30"][:-3]:
        lasts[d[:7]] = d
    chk(lambda: not _cal_done(lasts, "2026-11") and _cal_done(lasts, "2026-10") and _cal_done({**lasts, "2026-11": "2026-11-30"}, "2026-11"),
        "外資逐日加總與融資用的交易日曆：落後 3 天時 11 月沒走完、10 月走完；到 11-30 才算走完")


def _selftest_parse(chk):
    # ── 5. 來源解析 ──
    ny = dt.timezone(dt.timedelta(hours=-5))
    ts = lambda s, h=0: int(dt.datetime.fromisoformat(s).replace(tzinfo=ny, hour=h).timestamp())  # noqa: E731
    ybody = json.dumps(dict(chart=dict(result=[dict(
        meta=dict(symbol="^T", exchangeTimezoneName="America/New_York", regularMarketTime=ts("2026-12-03", 23)),
        timestamp=[ts("2026-11-30"), ts("2026-12-01"), ts("2026-12-01", 9), ts("2026-12-02"), ts("2026-12-03"), ts("2026-12-03", 23)],
        indicators=dict(quote=[dict(close=[10.0, None, 11.0, 12.0, 13.0, 12.5])]))]))).encode()
    yd, yc, yi = parse_yahoo(ybody)
    chk(lambda: yd == ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"] and yc == [10.0, 11.0, 12.0, 13.0] and yi["cut"] == "2026-12-03",
        f"Yahoo：丟掉沒有收盤的列與最新報價那一列；最新報價已經是當地 {YH_DONE_HOUR} 點以後 → 那一天已經收完的日線列留下（{yd}）")

    def ycase(rmt, stamps, closes):
        return parse_yahoo(json.dumps(dict(chart=dict(result=[dict(meta=dict(symbol="^T", exchangeTimezoneName="America/New_York", regularMarketTime=rmt),
                                                                   timestamp=stamps, indicators=dict(quote=[dict(close=closes)]))]))).encode())[:2]
    base = [ts("2026-11-30"), ts("2026-12-01", 9), ts("2026-12-02")]
    chk(lambda: ycase(ts("2026-12-03", YH_DONE_HOUR - 1), base + [ts("2026-12-03"), ts("2026-12-03", YH_DONE_HOUR - 1)], [10.0, 11.0, 12.0, 13.0, 12.5])
        == (["2026-11-30", "2026-12-01", "2026-12-02"], [10.0, 11.0, 12.0]), f"Yahoo：最新報價還沒到當地 {YH_DONE_HOUR} 點 → 那一天整天不用（可能還沒收盤）")
    chk(lambda: ycase(ts("2026-12-03", YH_DONE_HOUR), base + [ts("2026-12-03"), ts("2026-12-03", YH_DONE_HOUR)], [10.0, 11.0, 12.0, 13.0, 12.5])
        == (["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"], [10.0, 11.0, 12.0, 13.0]), f"Yahoo：剛好當地 {YH_DONE_HOUR} 點 → 留日線列、丟即時列")
    chk(lambda: ycase(ts("2026-12-03", 23), base + [ts("2026-12-03", 23)], [10.0, 11.0, 12.0, 12.5])
        == (["2026-11-30", "2026-12-01", "2026-12-02"], [10.0, 11.0, 12.0]), "Yahoo：最新報價那一天只有即時報價那一列 → 不當成收盤")
    chk(lambda: ycase(ts("2026-12-06", 23), base + [ts("2026-12-06"), ts("2026-12-06", 23)], [10.0, 11.0, 12.0, 13.0, 12.5])
        == (["2026-11-30", "2026-12-01", "2026-12-02"], [10.0, 11.0, 12.0]), "Yahoo：最新報價那一天是週末 → 那一天不用")
    chk(lambda: ycase(ts("2026-12-03", 23), base + [ts("2026-12-03"), ts("2026-12-03", 9), ts("2026-12-03", 23), ts("2026-12-04")], [10.0, 11.0, 12.0, 13.0, 13.5, 12.5, 14.0])
        == (["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"], [10.0, 11.0, 12.0, 13.0]), "Yahoo：留下的那一天同樣只留第一列；更晚的列照樣丟")
    try:
        parse_yahoo(b"Too Many Requests")
        chk(False, "Yahoo 非 JSON 要拋 FormatError")
    except FormatError:
        pass
    cbody = json.dumps(dict(meta=dict(title="t"), data=dict(structure=dict(Table1=[dict(data="融資 "), dict(data="融券")], Table2=[dict(data="餘額-金額")],
                                                                              Table3=[dict(data="原始值"), dict(data="年增率")]),
                                                              dataSets=[["1990M01", "1,234", "5", "-", "7"], ["1990M02", "2000", "-", "9", "1"], ["1990", "9", "9", "9", "9"]]))).encode()
    tb, _m = parse_cbc(cbody)
    chk(lambda: cbc_col(tb, "融資 / 餘額-金額 / 原始值") == {"1990-01": 1234.0, "1990-02": 2000.0} and tb["融券 / 餘額-金額 / 原始值"] == {"1990-02": 9.0},
        "央行：欄名用「 / 」接、「-」是沒有值、年列略過")
    try:
        cbc_col(tb, "沒有這欄")
        chk(False, "央行找不到欄位要拋 FormatError")
    except FormatError:
        pass
    wbody = json.dumps([dict(page=1), [dict(countryiso3code="WLD", date="1999", value=5e12), dict(countryiso3code="USA", date="1999", value=1.0),
                                       dict(countryiso3code="WLD", date="1974", value=None)]]).encode()
    chk(lambda: parse_wb(wbody) == {1999: 5e12}, "世界銀行：只取 WLD、沒有值的年份略過")


def _selftest_extra(chk):
    # ── 6. 補充檔與每週設定的驗證 ──
    cats = {"crash", "cb"}
    good = dict(event=[dict(id="dotcom00", date="2000-03-10", cat="crash", name="網路泡沫高點", note="", url="https://example.org/a", source_quality="high", quote="q")],
                impact=[dict(event="dotcom00", what="w", usd_bn=5000, scope="us", period="2000-03～2002-10", source="s", url="https://example.org/b",
                             source_quality="medium", quote="q"),
                        dict(event="crash87", what="w", usd_bn=1000.5, scope="us", period="p", source="s", url="https://example.org/c", source_quality="high", quote="q")])
    today = dt.date(2026, 12, 4)
    good["episode"] = [dict(trough="2002-10", name=" 網路泡沫 "), dict(trough="2009-03", name="金融海嘯")]
    evs, imps, nms = check_long_events(good, {"crash87"}, cats, today)
    chk(lambda: len(evs) == 1 and len(imps) == 2 and imps[1]["usd_bn"] == 1000.5 and nms == {"2002-10": "網路泡沫", "2009-03": "金融海嘯"}, "補充檔：合格的內容讀得進來（含人工段名）")
    chk(lambda: check_long_events({}, {"crash87"}, cats, today) == ([], [], {}), "補充檔：空的也合格")

    def bad(mut, what, kind="event"):
        d = json.loads(json.dumps(good))
        mut(d)
        try:
            check_long_events(d, {"crash87"}, cats, today)
            chk(False, f"補充檔應該報錯：{what}")
        except FormatError as e:
            chk(lambda: "格式錯誤" in str(e), f"補充檔錯誤訊息：{what}")
    bad(lambda d: d["event"][0].update(id="crash87"), "id 和事件庫重複")
    bad(lambda d: d["event"][0].update(id="Bad-Id"), "id 格式")
    bad(lambda d: d["event"].append(dict(d["event"][0])), "id 重複")
    bad(lambda d: d["event"][0].update(date="2000-02-30"), "日期不存在")
    bad(lambda d: d["event"][0].update(date="2027-01-01"), "日期晚於今天")
    bad(lambda d: d["event"][0].update(date="1979-01-01"), "日期早於 1980")
    bad(lambda d: d["event"][0].update(cat="nope"), "分類不存在")
    bad(lambda d: d["event"][0].update(url="http://example.org"), "url 不是 https")
    bad(lambda d: d["event"][0].update(source_quality="primary"), "等級不認得")
    bad(lambda d: d["event"][0].update(quote=" "), "摘錄空白")
    bad(lambda d: d["event"][0].pop("quote"), "缺欄位")
    bad(lambda d: d["event"][0].update(extra="x"), "多了不認得的欄位")
    bad(lambda d: d["impact"][0].update(event="ghost"), "impact 指到不存在的事件")
    bad(lambda d: d["impact"][0].update(usd_bn="5000"), "金額不是數字")
    bad(lambda d: d["impact"][0].update(usd_bn=0), "金額不是正數")
    bad(lambda d: d["impact"][0].update(period=""), "期間空白")
    bad(lambda d: d.update(events=[]), "不認得的區塊")
    bad(lambda d: d["episode"][0].update(trough="2002-13"), "段名的谷底月份不存在")
    bad(lambda d: d["episode"][0].update(trough="2002-10-09"), "段名的谷底要是月份不是日期")
    bad(lambda d: d["episode"][1].update(trough="2002-10"), "段名的谷底月份重複")
    bad(lambda d: d["episode"][0].update(name="  "), "段名空白")
    bad(lambda d: d["episode"][0].pop("name"), "段名缺欄位")
    bad(lambda d: d["episode"][0].update(peak="2000-03"), "段名多了不認得的欄位")
    bad(lambda d: d["episode"][0].update(name=5), "段名不是文字")
    b, sl, n, e = annual_calc(ANNUAL_OK)
    chk(lambda: abs(b - 0.13 / 100 * 2 * 59170.7891) < 1e-9 and abs(sl - 0.13 / 100 * 2 * 59170.7891) < 1e-9 and abs(n) < 1e-9 and abs(e - 0.02 / 100 * 2 * 59170.7891) < 1e-9
        and annual_calc(ANNUAL_OK2)[3] == 0.0 and round(annual_calc(ANNUAL_OK2)[2]) == 2399, "外資年度估計：買進＝比重 × 2 × 成交金額、誤差上限＝四個比重各差 0.005、原檔有完整小數的年份誤差 0")
    chk(lambda: check_tw_annual(dict(check="對過", year=[dict(ANNUAL_OK), dict(ANNUAL_OK2)])) == ([ANNUAL_OK, ANNUAL_OK2], "對過"), "外資年度估計檔：正確的讀得進來")
    for label, d in (("買賣超和換算不一致", dict(check="x", year=[dict(ANNUAL_OK, net_yi=30)])), ("誤差上限和換算不一致", dict(check="x", year=[dict(ANNUAL_OK, err_yi=0)])),
                     ("買賣超不大於誤差卻沒標", dict(check="x", year=[dict(ANNUAL_OK, sign_uncertain=False)])), ("標了正負號不確定卻沒寫原因", dict(check="x", year=[dict(ANNUAL_OK, sign_note=" ")])),
                     ("年份超出範圍", dict(check="x", year=[dict(ANNUAL_OK, year=2004)])), ("年份重複", dict(check="x", year=[dict(ANNUAL_OK), dict(ANNUAL_OK)])),
                     ("年份沒有由小到大", dict(check="x", year=[dict(ANNUAL_OK2), dict(ANNUAL_OK)])), ("缺欄位", dict(check="x", year=[{k: v for k, v in ANNUAL_OK.items() if k != "edition"}])),
                     ("多了不認得的欄位", dict(check="x", year=[dict(ANNUAL_OK, extra=1)])), ("分母口徑不認得", dict(check="x", year=[dict(ANNUAL_OK, turnover_basis="all")])),
                     ("網址不是 https", dict(check="x", year=[dict(ANNUAL_OK, url="http://x")])), ("比重不是數字", dict(check="x", year=[dict(ANNUAL_OK, fj_buy_pct="0.13")])),
                     ("沒有 check", dict(year=[dict(ANNUAL_OK)])), ("不認得的區塊", dict(check="x", years=[]))):
        try:
            check_tw_annual(d)
            chk(False, f"外資年度估計檔：{label} 要報錯")
        except FormatError:
            chk(True, f"外資年度估計檔：{label} → 報錯")
    chk(lambda: check_schedule({}) == dict(start="", done=[])
        and check_schedule(dict(start="2026-12-07", done=["ep2009-03", "ep2011-10b"])) == dict(start="2026-12-07", done=["ep2009-03", "ep2011-10b"]),
        "每週設定：空的＝未設定；星期一＋已討論的段代碼")
    for d, what in ((dict(start="2026-12-08"), "不是星期一"), (dict(start="12/7"), "日期格式"), (dict(done=["lehman"]), "事件代碼不是段代碼"),
                    (dict(done=["ep2009-3"]), "段代碼的月份要兩位"), (dict(done=["ep2009-03", "ep2009-03"]), "重複"), (dict(done="ep2009-03"), "done 不是清單"),
                    (dict(begin=""), "不認得的設定")):
        try:
            check_schedule(d)
            chk(False, f"每週設定應該報錯：{what}")
        except FormatError:
            pass


def _selftest_tw(chk):
    """自我測試：外資月合計與證交所融資月底值的取法（直接餵假資料，不讀檔）。每一組假資料都讓「取對」與「取錯」的數字不一樣。"""
    mar = _bdays("2016-03-01", 23)                      # 2016-03 的 23 個平日：03-01～03-31（03-31 是最後一個平日）
    apr1 = "2016-04-01"
    bfi = {d: dict(foreign=100_000_000) for d in mar + [apr1]}                        # 逐日：每天買超 1 億元
    tbl = dict(foreign=5_000_000_000, check=0, row="外資及陸資", end="2016-03-31")     # 月報表：50 億元（故意和逐日加總的 23 億不同）

    def fgn(days, **bfm):
        return tw_foreign(dict(bfi=bfi, bfm=bfm), days, "2016-03")
    v, rec, _c, used = fgn(mar[:11])
    chk(lambda: mar[10] == "2016-03-15" and "2016-03" not in v and used == [] and rec["waiting"] == ["2016-03"],
        f"外資逐日加總：交易日曆只到月中（03-15）→ 那個月留空、列在 waiting（不可以把加到一半的數字當月合計；{v}）")
    v, rec, _c, used = fgn(mar[:-1])
    chk(lambda: mar[-2] == "2016-03-30" and "2016-03" not in v and rec["waiting"] == ["2016-03"], f"外資逐日加總：交易日曆到月底前一個平日（03-30）→ 還是留空（{v}）")
    v, rec, _c, used = fgn(mar)
    chk(lambda: v == {"2016-03": 23.0} and used == ["2016-03"] and rec["waiting"] == [] and rec["table_short"] == [], f"外資逐日加總：交易日曆走到那個月最後一個平日 → 輸出 23 天的合計（{v}）")
    v, rec, _c, used = fgn(mar[:-1] + [apr1])
    chk(lambda: v == {"2016-03": 22.0} and rec["waiting"] == [], f"外資逐日加總：月底那天沒開市，但日曆已經有下個月的交易日 → 那個月確定走完，輸出（{v}）")
    v, rec, _c, used = fgn(mar, **{"2016-03": tbl})
    chk(lambda: v == {"2016-03": 50.0} and used == [] and rec["n"] == 1 and rec["diff"] == [dict(m="2016-03", month_table=5_000_000_000, daily_sum=2_300_000_000, diff=2_700_000_000)],
        f"外資：月報表和逐日加總都有時用月報表（50 億，不是逐日加總的 23 億），差額列進對帳（{v}）")
    v, rec, _c, used = fgn(mar[:11], **{"2016-03": tbl})
    chk(lambda: v == {"2016-03": 50.0} and rec["waiting"] == [] and rec["table_short"] == [], f"外資：日曆還沒走完，但月報表寫到那個月最後一個平日 → 用月報表（{v}）")
    v, rec, _c, used = fgn(mar, **{"2016-03": dict(tbl, end="2016-03-15")})
    chk(lambda: v == {"2016-03": 23.0} and used == ["2016-03"] and rec["table_short"] == ["2016-03"] and rec["n"] == 0,
        f"外資：月報表只算到月中（標題的結束日 03-15 早於日曆裡那個月最後一個交易日）→ 不用它，退回逐日加總（{v}）")
    v, rec, _c, used = fgn(mar[:11], **{"2016-03": dict(tbl, end="2016-03-15")})
    chk(lambda: "2016-03" not in v and rec["table_short"] == ["2016-03"] and rec["waiting"] == ["2016-03"],
        f"外資：月報表只算到月中、日曆也只到月中 → 兩種都不能用，那個月留空（{v}）")
    v, rec, _c, used = fgn(mar[:-1], **{"2016-03": dict(tbl, end="2016-03-30")})
    chk(lambda: "2016-03" not in v and rec["table_short"] == ["2016-03"], f"外資：日曆還沒走完、月報表也沒寫到最後一個平日 → 無法確認涵蓋整個月，先留空（{v}）")
    v, rec, _c, used = fgn(mar[:-1] + [apr1], **{"2016-03": dict(tbl, end="2016-03-30")})
    chk(lambda: v == {"2016-03": 50.0} and rec["table_short"] == [], f"外資：日曆走完後確認 03-30 就是最後一個交易日 → 用月報表（{v}）")
    # 證交所融資月底值：下個月第一個交易日那份表的「前日餘額」（3,000 億）；同一份表的「今日餘額」（3,050 億）與月底當天那份表的「今日餘額」（2,990 億）都不是
    mg = {apr1: dict(prev=300_000_000, today=305_000_000, check=0), "2016-03-31": dict(prev=298_000_000, today=299_000_000, check=0)}

    def mgn(days, tables):
        return tw_margin(dict(mg=tables, nodata=set()), days, "2016-03")
    v, prov, shifted, _bad = mgn(mar + [apr1], mg)
    chk(lambda: v.get("2016-03") == 3000.0 and prov == [] and shifted == [], f"融資月底值＝下個月第一個交易日那份表的前日餘額（3,000 億；今日餘額是 3,050 億；{v}）")
    v, prov, shifted, _bad = mgn(mar, mg)
    chk(lambda: v.get("2016-03") == 3000.0 and prov == [], f"融資：日曆還沒有下個月、但已走到月底最後一個平日 → 用月底之後第一個平日那份表的前日餘額（{v}）")
    v, prov, shifted, _bad = mgn(mar, {"2016-03-31": mg["2016-03-31"]})
    chk(lambda: v.get("2016-03") == 2990.0 and prov == ["2016-03"], f"融資：下個月的表還沒有、月底那天的表在 → 暫時用它的今日餘額並記成暫時值（{v}、{prov}）")
    v, prov, shifted, _bad = mgn(mar[:11], {"2016-03-15": dict(prev=280_000_000, today=281_000_000, check=0)})
    chk(lambda: "2016-03" not in v and prov == [], f"融資：日曆只到月中 → 不可以把月中那天的今日餘額當成月底值（{v}）")
    v, prov, shifted, _bad = mgn(mar[:-1], {"2016-03-30": dict(prev=280_000_000, today=281_000_000, check=0)})
    chk(lambda: "2016-03" not in v and prov == [], f"融資：日曆到月底前一個平日 → 還不能當月底值（{v}）")
    b = parse_bfi_month(dict(title="105年03月01日至105年03月15日 三大法人買賣金額統計表", fields=["單位名稱", "買進金額", "賣出金額", "買賣差額"],
                             data=[["自營商", "0", "0", "0"], ["投信", "0", "0", "0"], ["外資及陸資", "9", "4", "5"], ["合計", "0", "0", "5"]]), "2016-03")
    chk(lambda: b["end"] == "2016-03-15" and b["foreign"] == 5, f"月報表：讀出標題寫的結束日（{b.get('end')}）")


def _selftest_mini(chk):
    """一條小的合成指數直接餵 build_events：四種排序互不相同（各用獨立的 sorted() 重算）、同一個月兩個谷底只有較早那段拿到人工段名、
    事件日＝高點日／前一天／後一天的 lead_in 與 before_pct。"""
    days = [d for d in _bdays("1998-01-01", 1400) if d <= "2002-12-31"]
    at = lambda day, k=0: bisect.bisect_left(days, day) + k  # noqa: E731
    sh = {}
    for k, v in enumerate((-5.27, -5.27, -5.27)):                 # 1999：跌 15%
        sh[days[at("1999-03-01", k)]] = v
    sh["1999-06-01"] = 19.0
    for k, v in enumerate((-15.0, -17.65, 12.0, 8.0, -6.0, -6.0)):  # 2000-03：跌 30%（谷底第 2 天）→ 反彈 → 再跌 11.6%（谷底第 6 天，同一個月）
        sh[days[at("2000-03-01", k)]] = v
    sh["2000-06-01"] = 45.0
    for k, v in enumerate((-6.2, -6.2)):                          # 2001：跌 12%
        sh[days[at("2001-04-02", k)]] = v
    sh["2001-07-02"] = 15.0
    for k, v in enumerate((-10.56, -10.56)):                      # 2002：跌 20%
        sh[days[at("2002-03-01", k)]] = v
    sh["2002-06-03"] = 26.0
    c, v = [], 100.0
    for d in days:
        v *= 1 + sh.get(d, 0.01) / 100
        c.append(v)
    line = dict(dates=days, closes=c, which=["acwi"] * len(days), raw=list(c), join="1988-12-30", k=1.0, world_close=1.0, acwi_close=1.0)
    ctx = dict(idx=dict(acwi=(days, c), world=([], [])), line=line, wb_cap={1998: 2000e9, 1999: 400e9, 2000: 5000e9, 2001: 1000e9},
               wb_gdp={1998: 30000e9, 1999: 600e9, 2000: 6000e9, 2001: 4000e9}, twii=([], []), tw_cap={}, cascade={}, cats=dict(crash="股災"))
    p3 = at("2001-04-02", -1)                                      # 2001 那一段的高點＝第一個下跌日的前一個交易日
    evs = [dict(id=i, date=days[p3 + k], name=i, cat="crash", note="") for i, k in (("pre", -1), ("on", 0), ("post", 1), ("mid", 2))]
    blk, _dbg, warns = build_events(evs, ctx, [], {}, set(), dict(start="", done=[]), {"2000-03": "人工段名"})
    E = {x["id"]: x for x in blk["episodes"]}
    chk(lambda: sorted(E) == ["ep1999-03", "ep2000-03", "ep2000-03b", "ep2001-04", "ep2002-03"] and E["ep2000-03b"]["parent"] == "ep2000-03"
        and E["ep2000-03"]["trough_date"] < E["ep2000-03b"]["trough_date"] and E["ep2000-03b"]["trough_date"][:7] == "2000-03", f"小型情境：五段，其中兩段的谷底在同一個月（{sorted(E)}）")
    chk(lambda: E["ep2000-03"]["named"] and E["ep2000-03"]["name"] == "人工段名" and not E["ep2000-03b"]["named"] and E["ep2000-03b"]["name"] != "人工段名"
        and sum("沒有人工命名" in w for w in warns) == 4 and not any("對不上" in w for w in warns),
        "同一個月有兩段：人工段名只給谷底比較早的那一段，另一段自動命名並寫進提醒")
    o = blk["orders"]
    rows = blk["episodes"]
    chk(lambda: o["loss"] == [x["id"] for x in sorted(rows, key=lambda x: (-x["loss_bn"], x["peak_date"]))]
        and o["gdp"] == [x["id"] for x in sorted(rows, key=lambda x: (-x["gdp_pct"], x["peak_date"]))]
        and o["dd"] == [x["id"] for x in sorted(rows, key=lambda x: (-x["dd_pct"], x["peak_date"]))]
        and o["date"] == [x["id"] for x in sorted(rows, key=lambda x: x["peak_date"])], f"四種排序各用獨立的 sorted() 重算都相同（{o}）")
    chk(lambda: len({tuple(v) for v in o.values()}) == 4 and len({x["loss_bn"] for x in rows}) == 5 and len({x["gdp_pct"] for x in rows}) == 5 and len({x["dd_pct"] for x in rows}) == 5
        and [E[i]["rank"] for i in o["gdp"]] == [1, 2, 3, 4, 5] and [E[i]["rank"] for i in o["loss"]] != [1, 2, 3, 4, 5] and blk["rank_by"] == "gdp",
        "四種排序互不相同（排錯欄位一定看得出來）；名次＝依占全球 GDP 的順序（不是蒸發市值）")
    wk = {x["id"]: x["week"] for x in rows}
    chk(lambda: [wk[i] for i in o["gdp"]] == [1, 2, 3, 4, 5] and [wk[i] for i in o["loss"]] != [1, 2, 3, 4, 5], f"每週討論的順序＝占全球 GDP 的名次（{wk}）")
    e3 = E["ep2001-04"]
    got = {x["id"]: x for x in e3["events"]}
    t3 = days.index(e3["trough_date"])
    chk(lambda: e3["peak_date"] == days[p3] and sorted(got) == ["mid", "on", "post", "pre"]
        and got["on"] == dict(id="on", lead_in=True, before_pct=None, after_pct=round(100 * (1 - c[t3] / c[p3 - 1]), 2))
        and got["pre"] == dict(id="pre", lead_in=True, before_pct=None, after_pct=round(100 * (1 - c[t3] / c[p3 - 2]), 2))
        and got["post"] == dict(id="post", lead_in=False, before_pct=0.0, after_pct=e3["dd_pct"])
        and got["mid"] == dict(id="mid", lead_in=False, before_pct=6.2, after_pct=round(100 * (1 - c[t3] / c[p3 + 1]), 2)),
        f"事件日＝高點當天與前一天：算「高點之前」、沒有「事件前已跌」；高點隔天：事件前收盤就是高點，已跌 0、再跌＝整段跌幅（{e3['events']}）")
    L = {x["id"]: x for x in blk["list"]}
    chk(lambda: L["post"]["gap_pct"] == 0.0 and L["on"]["gap_pct"] == 0.0 and L["pre"]["gap_pct"] == 0.0 and L["mid"]["gap_pct"] == 6.2 == got["mid"]["before_pct"]
        and all(L[i]["episode"] == "ep2001-04" for i in L), "同一組事件的「當時離高點」：一路創新高時是 0；下跌途中的事件＝事件前已跌（最外層的段兩者相同）")


def _selftest_notes(chk):
    """對帳說明的分類、日線缺週六的期間、回補檔不齊的提醒（都是純函式，直接餵資料）。"""
    day = dt.date(1990, 1, 1)
    dates = []
    while day.isoformat() <= "2003-12-31":                # 1997-06 以前週一到週六、之後週一到週五
        if day.weekday() < (6 if day.isoformat() <= "1997-06-30" else 5):
            dates.append(day.isoformat())
        day += dt.timedelta(days=1)
    chk(lambda: sat_gap(dates) == ("1997-07", "2000-12") and sat_gap([d for d in dates if d >= "1998-01-01"]) == ("1998-01", "2000-12")
        and sat_gap([d for d in dates if d >= "2001-01-01"]) is None and sat_gap([]) is None
        and sat_gap([d for d in dates if d <= "1997-06-30"] + ["2000-12-30", "2003-05-31"]) is None,
        "日線缺週六交易日的期間：最後一個有週六的月份的下一個月～2000-12；整段都有週六、或資料從 2001 年以後才開始 → 沒有")
    ends = {m: d for m, (_v, d) in month_end(dates, [1.0] * len(dates), "2003-12").items()}
    over = ["1995-01", "1997-05", "1998-10", "1999-07", "1999-04", "1998-09", "1999-09", "1999-11", "2003-05"]
    note = twii_recon_note(over, dict(ends, **{"1999-11": "1999-11-25"}), dates, 11.01)      # 1999-11：假設最後一筆是週四（隔天週五還在同一個月）
    chk(lambda: ends["1998-10"] == "1998-10-30" and ends["1999-04"] == "1999-04-30" and ends["1998-09"] == "1998-09-30" and ends["1999-09"] == "1999-09-30"
        and "差超過 0.5% 的 9 個月裡" in note and "2 個月（1995-01～1997-05）是兩邊的算法不同" in note and "在 1997-06 以前是月平均 × 1.0537" in note
        and "2 個月（1998-10、1999-07）是這邊的日線在 1997-07～2000 年沒有週六的交易日" in note and "5 個月（1998-09、1999-04、1999-09、1999-11、2003-05）還沒有查出原因" in note
        and "最多差 11.01%" in note,
        f"台灣加權對帳說明：算法不同／月底其實是週五（月底是週四、週三，或週五已經是那個月最後一天的不算）／其他，三類由資料分（{note}）")
    chk(lambda: twii_recon_note([], ends, dates, 0.1) is None and "1 個月（1998-10）還沒有查出原因" in twii_recon_note(["1998-10"], {}, dates, 1.0)
        and "還沒有查出原因" in twii_recon_note(["1995-01"], ends, [], 1.0), "台灣加權對帳說明：沒有超標 → 沒有說明；缺月底日或日線 → 歸到「還沒有查出原因」，不亂猜")
    rd_ = recon_one(dict(id="dxy", name="美元指數", recon="fx_dxy"), {"1995-01": 100.2, "1995-02": 100.0}, dict(fx_dxy={"1995-01": 100.0, "1995-02": 100.0}), "1995-02")
    r0 = recon_one(dict(id="dxy", name="美元指數", recon="fx_dxy"), {"1995-01": 100.0}, dict(fx_dxy={"1995-01": 100.0}), "1995-02")
    chk(lambda: rd_["name"] == "美元指數" and rd_["n_over"] == 0 and rd_["max_abs"] == 0.2 and "美國假日" in rd_["note"] and "最多差 0.20%" in rd_["note"] and r0["note"] is None,
        "美元指數對帳說明：寫實際原因（少了美國假日）與最大差；完全相同就不寫")
    q = lambda b, m: dict(bfi_month_expected=272, bfi_month_cached=b, margin_months=m)  # noqa: E731
    w = tw_coverage_warnings(q(4, 132), "2026-11")
    chk(lambda: len(w) == 2 and "只有 4 份" in w[0] and "272 份" in w[0] and "只有 132 個月" in w[1] and "312 個月" in w[1] and not any(re.search(r"[/\\]|twse|\.json", x) for x in w),
        f"回補檔明顯不齊：外資月報表與融資各寫一則白話提醒，不帶路徑（{w}）")
    chk(lambda: tw_coverage_warnings(q(245, 281), "2026-11") == [] and len(tw_coverage_warnings(q(244, 281), "2026-11")) == 1
        and len(tw_coverage_warnings(q(245, 280), "2026-11")) == 1 and tw_coverage_warnings(dict(bfi_month_expected=0, bfi_month_cached=0, margin_months=0), "2000-11") == [],
        "回補檔：份數不少於應有的 90% 不提醒；月報表還沒開始的年代不提醒")


UST_HEAD_OLD = 'Date,"1 Mo","3 Mo","6 Mo","1 Yr","2 Yr","3 Yr","5 Yr","7 Yr","10 Yr","20 Yr","30 Yr"'
UST_HEAD_2026 = 'Date,"1 Mo","1.5 Month","2 Mo","3 Mo","4 Mo","6 Mo","1 Yr","2 Yr","3 Yr","5 Yr","7 Yr","10 Yr","20 Yr","30 Yr"'


def _ust_body(rows, head=UST_HEAD_OLD):
    """自我測試用的財政部年檔：rows＝[(日期, 2 年, 10 年)]，和真的一樣新的日期在上面；其他欄填別的數字（取錯欄一定看得出來）。"""
    cols = [c.strip('"') for c in head.split(",")]
    out = [head]
    for d, y2, y10 in sorted(rows, reverse=True):
        cells = []
        for c in cols:
            if c == "Date":
                cells.append(f"{d[5:7]}/{d[8:]}/{d[:4]}")
            elif c == "2 Yr":
                cells.append("" if y2 is None else f"{y2:g}")
            elif c == "10 Yr":
                cells.append("N/A" if y10 is None else f"{y10:g}")
            else:
                cells.append("9.99")
        out.append(",".join(cells))
    return ("\r\n".join(out) + "\r\n").encode()


def _selftest_ust(tmp, chk):
    """美國財政部每日殖利率：解析（舊欄位與 2026 年新欄位）、驗證下限、和舊快取比、每年只抓今年、請求間隔、User-Agent、不連網、匯入、提醒、10 年期交叉核對。"""
    # ── 解析 ──
    old = _ust_body([("2001-01-02", 5.11, 4.92), ("2001-01-03", 5.20, None), ("2001-01-04", None, 5.01)])
    got = parse_ust(old, 2001)
    chk(lambda: got == {"2 Yr": [("2001-01-02", 5.11), ("2001-01-03", 5.2)], "10 Yr": [("2001-01-02", 4.92), ("2001-01-04", 5.01)]},
        f"財政部（舊欄位）：用欄名取 2 年與 10 年、依日期排序、空白與 N/A 略過（{got}）")
    new = _ust_body([("2026-12-08", 4.83, 5.01), ("2026-12-09", 4.78, 4.92)], UST_HEAD_2026)
    got26 = parse_ust(new, 2026)
    chk(lambda: got26 == {"2 Yr": [("2026-12-08", 4.83), ("2026-12-09", 4.78)], "10 Yr": [("2026-12-08", 5.01), ("2026-12-09", 4.92)]},
        f"財政部（2026 年起多了 1.5 Month 等欄位）：欄位位置變了照樣取對（{got26}）")
    chk(lambda: parse_ust(b"\xef\xbb\xbf" + new, 2026) == got26, "財政部：檔頭有 BOM 也認得")
    for body, yr, what in ((old, 2002, "檔裡的日期不是那一年"), (b'Date,"2 Yr"\r\n01/02/2001,5.11\r\n', 2001, "缺 10 Yr 欄"), (b"<html>busy</html>", 2001, "不是 CSV"),
                           (b"", 2001, "空的"), (_ust_body([("2001-01-02", 5.11, 4.92)]).replace(b"01/02/2001", b"2001-01-02"), 2001, "日期格式不對"),
                           (_ust_body([("2001-01-02", 5.11, 4.92)]).replace(b"5.11", b"511"), 2001, "殖利率不合理（511%）")):
        try:
            parse_ust(body, yr)
            chk(False, f"財政部：{what} 要拋 FormatError")
        except FormatError:
            chk(True, f"財政部：{what} → FormatError")

    # ── 驗證：下限、和舊快取比 ──
    def vd(year, body, old_=None, floors=True, now_year=2026):
        try:
            _validate_ust(year, body, old_, floors, now_year)
            return "ok"
        except Rejected as e:
            return "rejected:" + str(e)
        except FormatError:
            return "format"
    d25 = _bdays("2025-01-02", 250)
    full = [(d, 4.0 + i * 0.001, 4.5) for i, d in enumerate(d25) if d[:4] == "2025"]
    chk(lambda: vd(2025, _ust_body(full)) == "ok" and vd(2025, _ust_body(full[:UST_MIN_ROWS - 1])) == "format" and vd(2025, _ust_body(full[:UST_MIN_ROWS])) == "ok",
        f"驗證下限：已經走完的年份至少 {UST_MIN_ROWS} 筆（少一筆就擋）")
    chk(lambda: vd(2026, _ust_body([("2026-01-02", 4.0, 4.5)], UST_HEAD_2026)) == "ok" and vd(2026, _ust_body([], UST_HEAD_2026)) == "format",
        "驗證下限：今年（年初才幾天）1 筆就可以；0 筆不行")
    chk(lambda: vd(2025, _ust_body(full[:-1]), _ust_body(full)).startswith("rejected") and vd(2025, _ust_body(full[3:]), _ust_body(full)).startswith("rejected")
        and vd(2025, _ust_body(full[:100] + full[110:]), _ust_body(full)).startswith("rejected"), "和舊快取比：最後一天倒退、起始日變晚、中間少 4% → 不取代")
    moved = [(d, a + (UST_OVERLAP_MAX + 0.01 if i == 50 else 0), b) for i, (d, a, b) in enumerate(full)]
    small = [(d, a + (UST_OVERLAP_MAX - 0.05 if i == 50 else 0), b) for i, (d, a, b) in enumerate(full)]
    v_far = vd(2025, _ust_body(moved), _ust_body(full))
    chk(lambda: v_far.startswith("rejected") and full[50][0] in v_far and vd(2025, _ust_body(small), _ust_body(full)) == "ok"
        and vd(2025, _ust_body(full), b"garbage") == "ok", f"和舊快取比：同一天差超過 {UST_OVERLAP_MAX:g} 個百分點 → 不取代；在門檻內、或舊快取壞掉 → 通過")

    # ── 每天排程只抓今年；1 月上旬也抓去年；過去的年份只有不在或壞掉才抓 ──
    cache = tmp / "ust"
    cache.mkdir()
    for y in range(UST_FROM, 2027):
        ust_path(cache, y).write_bytes(_ust_body([(f"{y}-01-0{k}", 4.0, 4.5) for k in (2, 3, 4)]))
    now = dt.datetime(2026, 12, 10, 8, 0, tzinfo=TPE)
    _save_meta(cache, {f"ust_{y}": dict(fetched_at=(now - dt.timedelta(days=30 if y < 2026 else 2)).isoformat()) for y in range(UST_FROM, 2027)})
    chk(lambda: ust_plan(cache, now, floors=False) == [(2026, "stale")], f"排程：過去的年份都在 → 只重抓今年（{ust_plan(cache, now, floors=False)[:3]}）")
    chk(lambda: ust_plan(cache, now - dt.timedelta(days=1, hours=23), floors=False) == [], f"排程：今年的檔還不到 {UST_MAX_AGE_H} 小時 → 不抓")
    jan = dt.datetime(2027, 1, UST_JAN_DAYS, 8, 0, tzinfo=TPE)
    jan_late = dt.datetime(2027, 1, UST_JAN_DAYS + 1, 8, 0, tzinfo=TPE)
    chk(lambda: ust_plan(cache, jan, floors=False) == [(2027, "missing"), (2026, "stale")] and ust_plan(cache, jan_late, floors=False) == [(2027, "missing")],
        f"排程：1 月 1～{UST_JAN_DAYS} 日也重抓去年（年底最後幾天的值）；之後只抓今年")
    ust_path(cache, 1999).unlink()
    ust_path(cache, 2004).write_bytes(b"<html>")
    chk(lambda: ust_plan(cache, now, floors=False) == [(2026, "stale"), (2004, "broken"), (1999, "missing")], "排程：過去的年份不在或壞掉才抓（新的年份在前）")
    calls, slept = [], []

    def g(url):
        calls.append(url)
        y = int(re.search(r"field_tdr_date_value=(\d{4})", url).group(1))
        return _ust_body([(f"{y}-01-0{k}", 4.0, 4.5) for k in (2, 3, 4, 5)])
    errs = refresh_ust(cache, getter=g, now=now, log=lambda *a: None, sleep=slept.append, floors=False)
    chk(lambda: errs == [] and [re.search(r"value=(\d{4})", u).group(1) for u in calls] == ["2026", "2004", "1999"] and slept == [FETCH_GAP, FETCH_GAP]
        and all(u == UST_URL.format(year=u.split("value=")[1][:4]) for u in calls) and parse_ust(ust_path(cache, 1999).read_bytes(), 1999)["2 Yr"][-1][0] == "1999-01-05",
        f"更新：每個年份一次請求、請求之間 sleep {FETCH_GAP:g} 秒、網址照財政部格式、壞檔換掉（{calls}，{slept}）")
    calls.clear()
    chk(lambda: refresh_ust(cache, getter=g, now=now + dt.timedelta(hours=1), log=lambda *a: None, sleep=lambda s: None, floors=False) == [] and calls == [],
        "更新：剛抓過 → 不連網")
    before = ust_path(cache, 2026).read_bytes()

    def bad(url):
        calls.append(url)
        raise urllib.error.HTTPError(url, 503, "Service Unavailable", {}, None)
    t2 = now + dt.timedelta(hours=30)
    errs = refresh_ust(cache, getter=bad, now=t2, log=lambda *a: None, sleep=lambda s: None, floors=False)
    chk(lambda: [k for k, _m in errs] == ["ust_2026"] and len(calls) == 1 and ust_path(cache, 2026).read_bytes() == before, "抓不到（503）：只試一次、沿用快取")
    calls.clear()
    chk(lambda: refresh_ust(cache, getter=bad, now=t2 + dt.timedelta(hours=2), log=lambda *a: None, sleep=lambda s: None, floors=False) == [] and calls == [],
        f"失敗後 {RETRY_H} 小時內不再試")
    rej = []
    errs = refresh_ust(cache, getter=lambda u: _ust_body([("2026-01-02", 4.0, 4.5)]), now=t2 + dt.timedelta(hours=25), log=lambda *a: None,
                       sleep=lambda s: None, floors=False, rejected=rej)
    chk(lambda: [k for k, _m in rej] == ["ust_2026"] and "比舊快取短" in rej[0][1] and ust_path(cache, 2026).read_bytes() == before,
        "新回應比舊快取短：不取代，列進「沒有採用」")
    tick = iter(range(0, 10000, 100))
    for y in (2001, 2002, 2003):
        ust_path(cache, y).unlink()
    calls.clear()
    refresh_ust(cache, getter=g, now=t2 + dt.timedelta(days=3), log=lambda *a: None, sleep=lambda s: None, clock=lambda: next(tick), budget=150, floors=False)
    chk(lambda: len(calls) == 1, f"超過時間預算就停，剩下的年份下次再抓（{len(calls)} 次）")
    # User-Agent：一般瀏覽器字串（不帶專案或個人資訊）；用假的 urlopen 檢查，不連網
    seen = []

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"x"
    real_open = urllib.request.urlopen
    try:
        urllib.request.urlopen = lambda req, timeout=None: (seen.append((req.full_url, req.get_header("User-agent"), timeout)), _Resp())[1]
        _real_get(UST_URL.format(year=2026))
    finally:
        urllib.request.urlopen = real_open
    chk(lambda: seen == [(UST_URL.format(year=2026), "Mozilla/5.0 (X11; Linux x86_64)", FETCH_TIMEOUT)], f"請求帶 User-Agent「Mozilla/5.0 (X11; Linux x86_64)」（{seen}）")

    # ── 匯入 ust_seed ──
    c2 = tmp / "ust_seed_case"
    (c2 / UST_SEED).mkdir(parents=True)
    for y in (1990, 1991):
        (c2 / UST_SEED / f"y{y}.csv").write_bytes(_ust_body([(d, 7.0, 8.0) for d in _bdays(f"{y}-01-02", 262) if d[:4] == str(y)]))
    (c2 / UST_SEED / "y1992.csv").write_bytes(_ust_body([("1992-01-02", 7.0, 8.0)]))
    (c2 / UST_SEED / "notes.csv").write_bytes(b"x")
    n, sk = import_ust_seed(c2, log=lambda *a: None, now=now)
    m2 = _load_meta(c2)
    chk(lambda: n == 2 and ust_path(c2, 1990).read_bytes() == (c2 / UST_SEED / "y1990.csv").read_bytes() and not ust_path(c2, 1992).exists()
        and m2["ust_1990"]["note"] == "從 ust_seed 匯入" and m2["ust_1990"]["sha256"] == hashlib.sha256(ust_path(c2, 1990).read_bytes()).hexdigest()
        and m2["ust_1990"]["url"] == UST_URL.format(year=1990) and [f for f, _w in sk] == ["y1992.csv"],
        f"匯入：合格的年檔複製成正式快取、記下雜湊；筆數不夠的不匯入；檔名不是 yYYYY.csv 的不理（{n}，{sk}）")
    n, sk = import_ust_seed(c2, log=lambda *a: None, now=now)
    chk(lambda: n == 0 and sorted(f for f, w in sk if w == "已經匯入過") == ["y1990.csv", "y1991.csv"], "匯入：再跑一次不重寫")
    # 種子檔比既有的正式快取舊、短（最後一天較早）：不能蓋掉（2026-12-12 驗收：拿掉「和舊快取比」這一步的突變原本測不到）
    full = ust_path(c2, 1990).read_bytes()
    days90 = [d for d in _bdays("1990-01-02", 262) if d[:4] == "1990"]
    (c2 / UST_SEED / "y1990.csv").write_bytes(_ust_body([(d, 7.0, 8.0) for d in days90[:-20]]))
    n, sk = import_ust_seed(c2, log=lambda *a: None, now=now)
    chk(lambda: n == 0 and ust_path(c2, 1990).read_bytes() == full and any(f == "y1990.csv" and "比舊快取短" in w for f, w in sk),
        f"匯入：種子檔比既有的快取短（最後一天較早）就不匯入、原本的快取一個位元組都不變（{n}，{sk}）")

    # ── 讀檔的提醒、太久沒更新 ──
    _u, w = load_ust(c2, dt.date(1993, 5, 1))
    chk(lambda: len(w) == 1 and "1992～1993 年" in w[0] and _u["2 Yr"][0][0] == "1990-01-02", f"讀檔：缺的年份寫一則提醒（{w}）")
    _u, w = load_ust(c2, dt.date(1992, 1, 5))
    chk(lambda: w == [], "讀檔：1 月還沒有今年的檔是正常的，不提醒")
    ust_path(c2, 1991).write_bytes(b"\xff")
    _u, w = load_ust(c2, dt.date(1991, 6, 1))
    chk(lambda: len(w) == 1 and "讀不了" in w[0] and "1991" in w[0], f"讀檔：壞掉的檔寫一則提醒、不拋例外（{w}）")
    chk(lambda: "讀不了" in ust_stale(c2, dt.datetime(1991, 6, 1, tzinfo=TPE))[0] and ust_stale(tmp / "nothing") == [], "太久沒更新：最新一年的檔壞了要說；完全沒有年檔不在這裡報")
    chk(lambda: ust_stale(cache, dt.datetime(2026, 1, 5 + UST_STALE_DAYS, tzinfo=TPE)) == []
        and "已 11 天" in ust_stale(cache, dt.datetime(2026, 1, 16, tzinfo=TPE))[0], f"太久沒更新：最新一天距今超過 {UST_STALE_DAYS} 天才回報")

    # ── 10 年期交叉核對（Yahoo ^TNX 對財政部 10 Yr，每月月底） ──
    dd = [d for d in _bdays("2020-01-01", 70)]
    tnx = (dd, [1.5 + i * 0.01 for i in range(len(dd))])
    u10 = (dd, [1.5 + i * 0.01 + (0.2 if d == "2020-02-28" else 0.1 if d == "2020-01-31" else 0.3 if d == "2020-02-27" else 0) for i, d in enumerate(dd)])
    xc = xcheck_10y(tnx, u10, "2020-03")
    chk(lambda: xc["n"] == 3 and xc["n_over"] == 1 and xc["over"][0]["m"] == "2020-02" and abs(xc["over"][0]["diff"] + 0.2) < 1e-9 and xc["max_abs"] == 0.2
        and xc["thr"] == XCHECK_THR, f"10 年期交叉核對：只比月底那一天（月中差 0.3 不算）、差 0.1 不列、差 0.2 列出（{xc}）")
    chk(lambda: xcheck_10y(([], []), u10, "2020-03")["n"] == 0, "10 年期交叉核對：一邊沒有資料 → 0 個月")


def _selftest_files(tmp, chk):
    """自我測試後半：原始快取的更新、證交所回補（假證交所）、整包整理（合成資料）。都在暫存目錄，不連網。"""
    from . import twmarket as TW
    import io
    import zipfile
    cache, raw, root = tmp / "raw" / "longview", tmp / "raw", tmp
    twc = raw / "twmarket"
    today = dt.date(2003, 3, 14)
    now = dt.datetime(2003, 3, 14, 8, 0, tzinfo=TPE)
    ny = dt.timezone(dt.timedelta(hours=-5))

    # 合成資料：1987-01-01 起的平日；指數平常每天 +0.02%，事件後照指定的路徑跌
    days = _bdays("1987-01-01", 4225)                     # 到 2003-03-12 左右
    days = [d for d in days if d <= "2003-03-12"]

    def series(base, shocks):
        """shocks：{日期: 那一天相對前一天的漲跌 %}。"""
        c, v = [], base
        for d in days:
            v *= 1 + (shocks.get(d, 0.02)) / 100
            c.append(v)
        return c

    def after(day, k):
        return days[bisect.bisect_left(days, day) + k]
    sh = {}
    for k in range(0, 5):
        sh[after("1987-10-19", k)] = -5.0                 # crash87：5 天各 −5%，之後每天 +0.02% 慢慢回
    for k in range(0, 3):
        sh[after("1990-08-02", k)] = -4.0                 # kuwait90
    for k in range(40, 43):
        sh[after("1990-08-02", k)] = -4.0                 # 同一段再跌（第 41～43 個交易日）
    sh[after("1990-08-20", 0)] = -1.0                     # second90：在 kuwait90 那一段的跌勢裡
    sh["1988-06-01"] = 35.0                               # 一天漲 35%：crash87 那一段在這天收回，之後每天創新高到 1990-08-01
    for k in range(0, 4):
        sh[after("1994-01-10", k)] = -3.5                 # 1990 那一段回升途中再跌 13%：巢狀段（沒有事件、沒有人工名字）
    for k in range(0, 4):
        sh[after("2001-09-11", k)] = -3.0
    sh["2002-01-02"] = 14.0                               # sep11 那一段在這天收回
    for d in days[-4:]:
        sh[d] = -3.0                                      # 資料最後 4 天各 −3%：進行中的一段
    world = series(300.0, {d: v for d, v in sh.items() if d < "1995-01-01"})
    acwi = series(100.0, sh)

    def ybody(vals, sym, cut="2003-03-13"):
        t = lambda s, h=0: int(dt.datetime.fromisoformat(s).replace(tzinfo=ny, hour=h).timestamp())  # noqa: E731
        return json.dumps(dict(chart=dict(result=[dict(meta=dict(symbol=sym, exchangeTimezoneName="America/New_York", regularMarketTime=t(cut, 20)),
                                                       timestamp=[t(d) for d in days] + [t(cut, 20)],
                                                       indicators=dict(quote=[dict(close=vals + [vals[-1] * 0.5])]))]))).encode()

    def cbc(cols, rows):
        return json.dumps(dict(meta={}, data=dict(structure=dict(Table1=[dict(data=c) for c in cols]),
                                                  dataSets=[[m.replace("-", "M")] + [str(x) for x in vs] for m, vs in rows]))).encode()
    months = month_range("1987-01", "2003-02")
    wb = lambda f: json.dumps([{}, [dict(countryiso3code="WLD", date=str(y), value=f(y)) for y in range(1960, 2003)]]).encode()  # noqa: E731

    def xlsx(cols, rows):
        """最小的 xlsx：一個工作表「Monthly Prices」，第 1 列標題、第 2 列單位、之後每月一列（inline string）。"""
        def cell(col, n, v):
            return f'<c r="{col}{n}" t="inlineStr"><is><t>{v}</t></is></c>' if isinstance(v, str) else f'<c r="{col}{n}"><v>{v}</v></c>'
        L = ["A"] + [chr(ord("B") + i) for i in range(len(cols))]
        xr = ['<row r="1">' + "".join(cell(L[i + 1], 1, c) for i, c in enumerate(cols)) + "</row>",
              '<row r="2">' + "".join(cell(L[i + 1], 2, "($/x)") for i in range(len(cols))) + "</row>"]
        for n, (m, vs) in enumerate(rows, 3):
            xr.append(f'<row r="{n}">' + cell("A", n, m.replace("-", "M")) + "".join(cell(L[i + 1], n, v) for i, v in enumerate(vs)) + "</row>")
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("xl/workbook.xml", f'<workbook {ns}><sheets><sheet name="Monthly Prices" sheetId="1" r:id="rId1"/></sheets></workbook>')
            z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                       '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
            z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData>' + "".join(xr) + "</sheetData></worksheet>")
        return buf.getvalue()
    bodies = dict(
        acwi=ybody(acwi, "^A"), world=ybody(world, "^W"),
        wb_cap=wb(lambda y: 1e12 * (y - 1950)), wb_gdp=wb(lambda y: 2e12 * (y - 1950)),
        cbc_fx=cbc(["新台幣NTD/USD", "日圓JPY/USD", "歐元USD/EUR"], [(m, [25 + i * 0.01, 120 + i * 0.1, 1.1 if m >= "1994-01" else "-"]) for i, m in enumerate(months)]),
        cbc_margin=cbc(["融資 / 餘額-金額 / 原始值"], [(m, [100000 + 100 * i]) for i, m in enumerate(months)]),
        cbc_cap=cbc(["上市股票-總市值 / 原始值"], [(m, [5000000 + 1000 * i]) for i, m in enumerate(months)]),
        pink=xlsx(["Crude oil, Brent", "Gold", "Copper"], [(m, [20 + i * 0.1, 400 + i, 2000 + i]) for i, m in enumerate(months)]))

    # ── 7. 原始快取的更新 ──
    calls = []

    def fake_get(url):
        calls.append(url)
        for key, spec in SRC.items():
            if (spec["kind"] == "yahoo" and urllib.parse.quote(spec["sym"]) in url) or (spec["kind"] == "wb" and spec["ind"] in url) \
                    or (spec["kind"] == "cbc" and spec["table"] in url) or (spec["kind"] == "pink" and url.endswith(".xlsx")):
                return bodies[key]
        raise RuntimeError("不認得的網址 " + url)
    logs = []
    # 合成資料比真實的短：關掉 _validate 的筆數下限（floors=False）；其餘檢查（解析、和舊快取比）都是真的
    rf = lambda **k: refresh(**dict(dict(cache=cache, raw=raw, getter=fake_get, log=logs.append, sleep=lambda s: None, floors=False), **k))  # noqa: E731
    errs = rf(now=now)
    chk(lambda: errs == [] and len(calls) == len(SRC) and all((cache / s["file"]).exists() for s in SRC.values()), f"第一次更新：每個來源各一次請求、都存下來（{errs}）")
    chk(lambda: all("GlobalFlow" not in u and not (os.environ.get("USER") and os.environ["USER"] in u) for u in calls), "請求網址不帶專案或個人資訊")
    calls.clear()
    errs = rf(now=now + dt.timedelta(hours=1))
    chk(lambda: errs == [] and calls == [], "快取還新：不連網")
    tick = iter(range(0, 100000, 100))
    errs = rf(cache=tmp / "budget", now=now, clock=lambda: next(tick), budget=150)
    chk(lambda: len(calls) == 1 and any("超過 150 秒" in x for x in logs), f"更新超過時間預算就停，剩下的下次再抓（{len(calls)} 次）")
    calls.clear()
    errs = rf(now=now + dt.timedelta(hours=21))
    chk(lambda: len(calls) == 1 and "892400" in calls[0], f"超過 20 小時：只重抓 MSCI ACWI（MSCI World 不重抓；{len(calls)} 次）")
    calls.clear()
    before = (cache / "yahoo_acwi.json").read_bytes()

    def bad_get(url):
        calls.append(url)
        raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
    t2 = now + dt.timedelta(hours=50)
    errs = rf(getter=bad_get, now=t2)
    chk(lambda: len(errs) == 1 and errs[0][0] == "acwi" and len(calls) == 1 and (cache / "yahoo_acwi.json").read_bytes() == before,
        "抓失敗（429）：只試一次、舊快取原封不動、回傳錯誤")
    calls.clear()
    errs = rf(getter=bad_get, now=t2 + dt.timedelta(hours=2))
    chk(lambda: calls == [] and errs == [], "失敗後 20 小時內不再試")
    short = ybody(acwi[:-50], "^A")
    rej = []
    errs = rf(getter=lambda u: short, now=t2 + dt.timedelta(hours=30), only=("acwi",), rejected=rej)
    chk(lambda: len(errs) == 1 and (cache / "yahoo_acwi.json").read_bytes() == before and [k for k, _m in rej] == ["acwi"] and "比舊快取短" in rej[0][1],
        "Yahoo 抓回來的內容比舊快取短：不取代舊快取，而且列進「沒有採用」的清單")
    chk(lambda: stale_problems(cache, now=t2 + dt.timedelta(hours=30)) == [] and len(stale_problems(cache, now=now + dt.timedelta(days=8))) == 1,
        "太久沒更新成功才回報（MSCI ACWI 超過 6 天）")
    chk(lambda: len(stale_problems(cache, now=now + dt.timedelta(days=50))) >= 5, "50 天沒更新：月資料來源也回報")

    def verdict(key, body, old=None, floors=False):
        try:
            _validate(key, body, old, floors)
            return "ok"
        except Rejected as e:
            return "rejected:" + str(e)
        except FormatError:
            return "format"
    for key, body, what in (("wb_cap", b"[{}]", "世界銀行回應太短"), ("acwi", ybody(acwi[:500], "^A"), "Yahoo 筆數太少"), ("cbc_fx", b"<html>", "央行回非 JSON"),
                            ("pink", b"PK", "Pink Sheet 不是 xlsx")):
        chk(lambda: verdict(key, body, None, True) == "format", f"_validate 應該擋下：{what}")
    chk(lambda: all(verdict(k, bodies[k], bodies[k]) == "ok" for k in SRC), "新回應和舊快取一樣：每一種來源都通過")
    # 壞掉的快取能自己好（舊檔被截斷）
    chk(lambda: all(verdict(k, bodies[k], bodies[k][:len(bodies[k]) // 2]) == "ok" for k in SRC),
        "舊快取被截斷（解析不了或變短）：當成沒有舊快取，完好的新回應照樣通過")
    wpath = cache / "yahoo_msciworld.json"
    wpath.write_bytes(bodies["world"][:len(bodies["world"]) // 2])
    calls.clear()
    errs = rf(now=now + dt.timedelta(hours=2), only=("world",))
    chk(lambda: errs == [] and len(calls) == 1 and "990100" in calls[0] and wpath.read_bytes() == bodies["world"],
        f"快取還沒過期、但檔案被截斷：同一次更新就重抓，完好的新回應取代壞檔（{len(calls)} 次；{errs}）")
    calls.clear()
    wpath.write_bytes(b"{")
    errs = rf(getter=bad_get, now=now + dt.timedelta(hours=3), only=("world",))
    chk(lambda: len(errs) == 1 and len(calls) == 1 and wpath.read_bytes() == b"{", "壞檔重抓失敗：回報錯誤、不動檔案（之後整理會因為讀不了而報錯，不會默默用壞檔）")
    wpath.write_bytes(bodies["world"])
    _save_meta(cache, dict(_load_meta(cache), world=dict(fetched_at=now.isoformat(timespec="seconds"), sha256=hashlib.sha256(bodies["world"]).hexdigest())))
    # 非 Yahoo 來源也和舊快取比
    ms = lambda rows: cbc(["融資 / 餘額-金額 / 原始值"], [(m, [100000 + 100 * i]) for i, m in rows])  # noqa: E731
    allm = list(enumerate(months))
    old_m = bodies["cbc_margin"]
    chk(lambda: verdict("cbc_margin", ms(allm[:-3]), old_m).startswith("rejected") and verdict("cbc_margin", ms(allm[2:]), old_m).startswith("rejected")
        and verdict("cbc_margin", ms(allm[:40] + allm[50:]), old_m).startswith("rejected"),
        "央行：最後一期倒退、起始期變晚、中間少掉 5% 的月份 → 都不取代舊快取")
    chk(lambda: verdict("cbc_margin", ms(allm[:40] + allm[42:]), old_m) == "ok" and verdict("cbc_margin", ms(allm + [(999, "2003-03")]), old_m) == "ok",
        f"央行：少的筆數在 {SHRINK_MAX * 100:g}% 以內、或多了新的一期 → 通過")
    wbb = lambda y0, y1: json.dumps([{}, [dict(countryiso3code="WLD", date=str(y), value=1.0 * y) for y in range(y0, y1)]]).encode()  # noqa: E731
    chk(lambda: verdict("wb_gdp", wbb(1960, 2002), bodies["wb_gdp"]).startswith("rejected") and verdict("wb_gdp", wbb(1961, 2003), bodies["wb_gdp"]).startswith("rejected")
        and verdict("wb_gdp", wbb(1960, 2004), bodies["wb_gdp"]) == "ok", "世界銀行：少了最新一年、少了最早一年 → 不取代；多一年 → 通過")
    pk = lambda rows: xlsx(["Crude oil, Brent", "Gold", "Copper"], [(m, [20 + i * 0.1, 400 + i, 2000 + i]) for i, m in rows])  # noqa: E731
    chk(lambda: verdict("pink", pk(allm[:-1]), bodies["pink"]).startswith("rejected") and verdict("pink", pk(allm), bodies["pink"]) == "ok", "Pink Sheet：少了最新一個月 → 不取代")
    chk(lambda: not any(s_["kind"] == "mof" for s_ in SRC.values()) and "parse_mof" not in globals(), "日本 10 年不放（2026-12-10 會議）：不再抓日本財務省的殖利率")
    before_m = (cache / "cbc_EG25M01.json").read_bytes()
    rej = []
    errs = rf(getter=lambda u: ms(allm[:-3]), now=now + dt.timedelta(days=6), only=("cbc_margin",), rejected=rej)
    chk(lambda: len(errs) == 1 and [k for k, _m in rej] == ["cbc_margin"] and (cache / "cbc_EG25M01.json").read_bytes() == before_m and "比舊快取短" in rej[0][1],
        "非 Yahoo 來源抓回來比舊快取短：不取代舊快取，而且列進「沒有採用」的清單")
    rej = []
    errs = rf(getter=bad_get, now=now + dt.timedelta(days=8), only=("cbc_margin",), rejected=rej)
    chk(lambda: len(errs) == 1 and rej == [], "單純抓不到（429）不算「沒有採用」")
    # Yahoo：新回應的數值可疑就不取代
    more = _bdays("2003-03-13", 3)

    def ybody2(vals, extra):
        t = lambda s, h=0: int(dt.datetime.fromisoformat(s).replace(tzinfo=ny, hour=h).timestamp())  # noqa: E731
        return json.dumps(dict(chart=dict(result=[dict(meta=dict(symbol="^A", exchangeTimezoneName="America/New_York", regularMarketTime=t("2003-03-20", 12)),
                                                       timestamp=[t(d) for d in days + more[:len(extra)]], indicators=dict(quote=[dict(close=vals + extra)]))]))).encode()
    last = acwi[-1]
    chk(lambda: verdict("acwi", ybody2(acwi, [last * 1.01, last * 1.02, last * 0.9]), before) == "ok", "Yahoo：多了三天、單日最多 −12% → 通過（舊資料裡本來就有的 +35% 那一天不算）")
    v_a = verdict("acwi", ybody2(acwi, [last * 1.01, last * 1.01 * (1 - EP_JUMP_WARN - 0.01), last]), before)
    chk(lambda: v_a.startswith("rejected") and more[1] in v_a, f"Yahoo：新增的收盤裡有單日漲跌超過 {EP_JUMP_WARN * 100:g}% → 不取代（{v_a[:60]}）")
    k_mid = len(acwi) // 2
    v_b = verdict("acwi", ybody2(acwi[:k_mid] + [acwi[k_mid] * (1 + YH_OVERLAP_MAX + 0.01)] + acwi[k_mid + 1:], [last]), before)
    chk(lambda: v_b.startswith("rejected") and days[k_mid] in v_b, f"Yahoo：新舊都有的日期收盤差超過 {YH_OVERLAP_MAX * 100:g}% → 不取代（{v_b[:60]}）")
    chk(lambda: verdict("acwi", ybody2(acwi[:k_mid] + [acwi[k_mid] * (1 + YH_OVERLAP_MAX - 0.01)] + acwi[k_mid + 1:], [last]), before) == "ok",
        "Yahoo：新舊差在門檻以內（來源小幅修正）→ 通過")
    chk(lambda: issubclass(Rejected, FormatError), "「沒有採用」也是 FormatError 的一種（呼叫端照舊當成更新失敗）")

    # ── 8. 證交所回補（假證交所；限速與封鎖沿用 twmarket.Fetcher） ──
    tw_days = [d for d in days if d >= "1990-01-04"] + _bdays("2003-03-13", 3400)       # 假的加權指數交易日：到 2016 年以後
    tw_days = [d for d in tw_days if d <= "2016-02-29"]

    def roc(ymd):
        return f"{int(ymd[:4]) - 1911:03d}年{ymd[4:6]}月{ymd[6:]}日"

    def fake_twse(url):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        if "BFI82U" in url:
            ymd = q["monthDate"][0]
            if ymd < "20040401":
                return 200, json.dumps(dict(stat="查詢日期小於093年03月31日，請重新查詢!")).encode()
            n = int(ymd[:6])
            name = "外資" if ymd < "20100101" else "外資及陸資"
            data = [["自營商", "10", "4", "6"], ["投信", "5", "8", "-3"], [name, f"{n * 1000:,}", "1,000", f"{n * 1000 - 1000:,}"], ["合計", "0", "0", f"{n * 1000 - 1000 + 3:,}"]]
            eom = (dt.date(int(ymd[:4]) + (ymd[4:6] == "12"), int(ymd[4:6]) % 12 + 1, 1) - dt.timedelta(days=1)).strftime("%Y%m%d")      # 標題寫到月底那天
            return 200, json.dumps(dict(stat="OK", title=f"{roc(ymd)}至{roc(eom)} 三大法人買賣金額統計表", fields=["單位名稱", "買進金額", "賣出金額", "買賣差額"], data=data)).encode()
        ymd = q["date"][0]
        if ymd == "20050103":
            return 200, json.dumps(dict(stat="很抱歉，沒有符合條件的資料!")).encode()
        if ymd < "20010101":
            return 200, json.dumps(dict(stat="查詢日期小於90年1月1日，請重新查詢!")).encode()
        n = int(ymd)
        return 200, json.dumps(dict(stat="OK", tables=[dict(fields=["項目", "買進", "賣出", "現金(券)償還", "前日餘額", "今日餘額"],
                                                             data=[["融資金額(仟元)", "5,000,100", "40", "10", f"{n:,}", f"{n + 5000050:,}"]])])).encode()
    clock = [0.0]
    slept = []
    sl = lambda s: (slept.append(s), clock.__setitem__(0, clock[0] + s))  # noqa: E731
    fx = hist_fetcher(lv_cache=cache, tw_cache=twc, getter=fake_twse, sleep=sl, clock=lambda: clock[0], today=dt.date(2026, 12, 4), log=lambda *a: None)
    need = tw_plan(fx, tw_days)
    n_m = len(TW.month_first_days([d for d in tw_days if "2001-01-01" <= d <= "2015-12-31"]))
    n_b = len(month_range("2004-04", "2026-11"))
    chk(lambda: n_m == 180 and n_b == 272 and len(need) == 180 + n_b and need[0] == ("margin", "20010101"),
        f"回補計畫：融資 180 次＋外資月報表 272 次（2004-04 到最新完整月；{len(need)}；第一筆 {need[0]}）")
    sent = tw_backfill(log=lambda *a: None, fetcher=fx, days_all=tw_days)
    chk(lambda: sent == 180 + n_b + 1, f"回補：{180 + n_b} 次＋月初查無資料那個月多試 1 次（{sent}）")
    chk(lambda: len(slept) == sent - 1 and all(abs(s - TW.MIN_GAP) < 1e-9 for s in slept), "回補：每次請求之間都等滿 MIN_GAP（沿用 twmarket 的限速）")
    chk(lambda: (cache / "twse" / "margin" / "2001" / "20010101.json").exists() and (cache / "twse" / "bfi_month" / "2004" / "20040401.json").exists()
        and (cache / "twse" / "bfi_month" / "2020" / "20200501.json").exists()
        and not (twc / "margin").exists() and not (twc / "bfi_month").exists(), "回補的回應存在 longview/twse/，不放進 twmarket 的快取目錄")
    chk(lambda: (twc / "requests.jsonl").exists() and len((twc / "requests.jsonl").read_text().splitlines()) == sent, "請求紀錄寫在 twmarket 的 requests.jsonl")
    chk(lambda: tw_plan(fx, tw_days) == [], "回補完再看計畫：0 次（可中斷續抓）")
    blocked = hist_fetcher(lv_cache=tmp / "lv2", tw_cache=tmp / "tw2", getter=lambda u: (403, b"<html>blocked</html>"), sleep=lambda s: None,
                           clock=lambda: 0.0, today=dt.date(2026, 12, 4), log=lambda *a: None)
    try:
        tw_backfill(log=lambda *a: None, fetcher=blocked, days_all=tw_days)
        chk(False, "被封鎖要拋 Blocked")
    except TW.Blocked:
        chk(lambda: blocked.n == 1 and (tmp / "tw2" / "blocked.json").exists(), "被封鎖：第一次就停、寫 twmarket 的 blocked.json")
    try:
        blocked.get("margin", "20010201")
        chk(False, "封鎖後 24 小時內不再送")
    except TW.Blocked:
        chk(lambda: blocked.n == 1, "封鎖後再呼叫：不送請求")
    b = parse_bfi_month(json.loads(fake_twse("x/BFI82U?monthDate=20040401")[1]), "2004-04")
    chk(lambda: b["foreign"] == 200404 * 1000 - 1000 and b["check"] == 0 and b["row"] == "外資" and b["fmt"] == "2016", "月報表：2004 年「外資」那一列讀得到、對帳相符")
    try:
        parse_bfi_month(json.loads(fake_twse("x/BFI82U?monthDate=20040401")[1]), "2004-05")
        chk(False, "月報表標題的月份不對要報錯")
    except TW.FormatError:
        pass

    # ── 9. 整包整理（合成資料） ──
    twii_days = [d for d in days if d >= "1990-01-04"]
    tsh = {after("1990-08-02", k): -6.0 for k in range(0, 5)}
    twii, v = [], 9000.0
    for d in twii_days:
        v *= 1 + tsh.get(d, 0.01) / 100
        twii.append(v)
    casc = {"^TWII": dict(dates=twii_days, closes=twii), "^GSPC": dict(dates=days, closes=[100 + i * 0.01 for i in range(len(days))]),
            "^TNX": dict(dates=days, closes=[8 - i * 0.001 for i in range(len(days))]), "DX-Y.NYB": dict(dates=days, closes=[90.0] * len(days)),
            "GC=F": dict(dates=days, closes=[400.0 + (i % 7) for i in range(len(days))]),
            "CL=F": dict(dates=[d for d in days if d >= "1990-01-01"], closes=[20.0] * len([d for d in days if d >= "1990-01-01"])),
            "^NDX": dict(dates=days, closes=[None if i == 5 else 2000.0 + i for i in range(len(days))]), "^IRX": dict(dates=days, closes=[5.0] * len(days))}
    # 財政部年檔（1990～2016）：2 年＝6 − 0.0005 × 第幾個交易日；10 年＝和 ^TNX 一樣，只有 1995-06 最後一個交易日故意多 0.3（交叉核對要列出來）
    pos = {d: i for i, d in enumerate(days)}
    jun95 = max(d for d in days if d[:7] == "1995-06")
    y2 = lambda d: 6 - pos[d] * 0.0005 if d in pos else 3.0  # noqa: E731
    y10 = lambda d: (8 - pos[d] * 0.001 + (0.3 if d == jun95 else 0)) if d in pos else 4.0  # noqa: E731
    ust_days = [d for d in days if d >= "1990-01-01"] + [d for d in _bdays("2003-03-13", 3400) if d <= "2016-12-31"]
    umeta = {}
    for y in range(UST_FROM, 2017):
        b_ = _ust_body([(d, round(y2(d), 4), round(y10(d), 4)) for d in ust_days if d[:4] == str(y)], UST_HEAD_2026 if y == 2016 else UST_HEAD_OLD)
        ust_path(cache, y).write_bytes(b_)
        umeta[f"ust_{y}"] = dict(url=UST_URL.format(year=y), fetched_at="2003-03-13T08:00:00+08:00", sha256=hashlib.sha256(b_).hexdigest())
    _save_meta(cache, dict(_load_meta(cache), **umeta))
    (raw / "daily_cascade.json").write_text(json.dumps(dict(fetched_at="2003-03-13T07:00:00", series=casc)), encoding="utf-8")
    sjv = {"eq_spx": {m: v for m, (v, _d) in month_end(days, casc["^GSPC"]["closes"], "2003-02").items() if m >= "1995-01"}}
    sjv["eq_spx"]["1996-05"] *= 1.02                       # 故意差 2%：對帳要列出來
    (raw / "series.json").write_text(json.dumps(dict(fetched_at="x", values=sjv)), encoding="utf-8")
    (root / "data" / "casestudy").mkdir(parents=True)
    (root / "data" / "casestudy" / "impacts.json").write_text(json.dumps([dict(id="sep11", impacts=[
        dict(what="美股一週", usd_bn=1380, kind="market_loss", source="B", url="https://example.org/x", source_quality="secondary", as_of="2001-09-23"),
        dict(what="保險理賠", usd_bn=40, kind="realized_loss", source="I", url="https://example.org/y", source_quality="primary")])]), encoding="utf-8")
    (root / "data" / "casestudy" / "site.json").write_text(json.dumps(dict(tables=dict(sep11={}), events=[dict(id="sep11")])), encoding="utf-8")
    know = root / "know"
    know.mkdir()
    (know / "long_events.toml").write_text(
        '[[event]]\nid = "second90"\ndate = "1990-08-20"\ncat = "crash"\nname = "補充事件"\nnote = "n"\nurl = "https://example.org/e"\nsource_quality = "medium"\nquote = "q"\n'
        '[[impact]]\nevent = "crash87"\nwhat = "美股"\nusd_bn = 1000\nscope = "us"\nperiod = "1987-10-13～10-19"\nsource = "Brady"\nurl = "https://example.org/b"\n'
        'source_quality = "high"\nquote = "q"\n'
        f'[[episode]]\ntrough = "{after("1990-08-02", 42)[:7]}"\nname = "波灣危機"\n[[episode]]\ntrough = "1999-01"\nname = "對不上的名字"\n', encoding="utf-8")
    (know / "long_schedule.toml").write_text('start = "2026-12-07"\ndone = ["ep2001-09", "ep1999-01"]\n', encoding="utf-8")
    lib = ([dict(id="old79", date="1979-10-06", cat="cb", name="1980 年以前", note=""), dict(id="crash87", date="1987-10-19", cat="crash", name="黑色星期一", note="n"),
            dict(id="kuwait90", date="1990-08-02", cat="crash", name="入侵科威特", note=""), dict(id="sep11", date="2001-09-11", cat="crash", name="九一一", note=""),
            dict(id="calm95", date="1995-06-01", cat="cb", name="沒跌的事件", note="", approx=True), dict(id="fresh03", date="2003-03-10", cat="cb", name="剛發生", note=""),
            dict(id="after87", date="1987-10-26", cat="cb", name="谷底後一個交易日", note=""), dict(id="lead01", date="2001-08-20", cat="cb", name="高點前 21 天", note="")],
           dict(crash="崩盤", cb="央行"))
    kw = dict(cache=cache, raw=raw, root=root, today=today, events_toml=know / "long_events.toml", schedule_toml=know / "long_schedule.toml", lib=lib, tw_cache=twc,
              annual_toml=know / "tw_foreign_annual.toml")
    inp = load_inputs(**kw)
    site, dbg = make_site(inp)
    text = _dump(site)
    chk(lambda: "NaN" not in text and "Infinity" not in text, "site.json 沒有 NaN／Infinity")
    by = {x["id"]: x for x in site["events"]["list"]}
    ev = site["events"]
    chk(lambda: set(by) == {"crash87", "kuwait90", "second90", "sep11", "calm95", "fresh03", "after87", "lead01"} and ev["n_lib"] == 7 and ev["n_extra"] == 1,
        f"事件：1980 年以前的不列、補充事件列入（{sorted(by)}）")
    c87 = by["crash87"]
    wd, wc = inp["idx"]["world"]
    i0 = bisect.bisect_left(wd, "1987-10-19") - 1
    low = min(range(i0 + 1, i0 + 61), key=lambda k: wc[k])
    by86 = max(i for i, d in enumerate(wd) if d[:4] == "1986") if any(d[:4] == "1986" for d in wd) else None
    chk(lambda: c87["index"] == "world" and by["kuwait90"]["index"] == "acwi", "1989 年以前用 MSCI World，之後用 MSCI ACWI")
    chk(lambda: by86 is None and c87["base_year"] is None and c87["cap_pre_bn"] is None and c87["w60"]["loss_bn"] is None and c87["ok"] and c87["why"],
        "指數沒有前一年的收盤（合成資料 1987 才開始）：跌幅照算、金額是 null 並寫原因")
    chk(lambda: abs(c87["w60"]["dd_pct"] - round(100 * (1 - wc[low] / wc[i0]), 2)) < 1e-9 and c87["w60"]["low_date"] == wd[low] and c87["w60"]["day"] == low - i0 == 5,
        "crash87：60 日內跌幅與低點日對得上手算")
    k90 = by["kuwait90"]
    ad, ac = inp["idx"]["acwi"]
    i0 = bisect.bisect_left(ad, "1990-08-02") - 1
    ye = max(i for i, d in enumerate(ad) if d[:4] == "1989")
    cap = 1e12 * (1989 - 1950) / 1e9 * ac[i0] / ac[ye]
    low = min(range(i0 + 1, i0 + 61), key=lambda k: ac[k])
    loss = cap * (1 - ac[low] / ac[i0])
    chk(lambda: k90["base_year"] == 1989 and k90["cap_pre_bn"] == round(cap, 1) and k90["w60"]["loss_bn"] == round(loss, 1)
        and k90["w60"]["gdp_pct"] == round(100 * loss / (2e12 * 39 / 1e9), 2), "kuwait90：事件前市值、60 日內金額、占 GDP 對得上手算")
    chk(lambda: by["calm95"]["w60"]["dd_pct"] == 0 and by["calm95"]["trough"]["date"] is None and by["calm95"]["trough"]["loss_bn"] == 0 and by["calm95"]["approx"] is True,
        "沒跌的事件：兩個窗都是 0")
    chk(lambda: by["fresh03"]["w60"]["partial"] and by["fresh03"]["moves"]["spx"] is None and "不滿" in by["fresh03"]["moves"]["why"]["spx"], "剛發生的事件：60 日窗標 partial、同期變動 null 並寫原因")
    ln0 = splice_line(inp["idx"]["world"], inp["idx"]["acwi"])
    s0 = bisect.bisect_left(ln0["dates"], EVENT_SINCE)

    def gap(day):                                        # 當時離高點：另一種寫法（每次重新取 max），不用被測的累計陣列
        pre = bisect.bisect_left(ln0["dates"], day) - 1
        return round(100 * (1 - ln0["closes"][pre] / max(ln0["closes"][s0:pre + 1])), 2)
    chk(lambda: all(x["gap_pct"] == gap(x["date"]) for x in ev["list"]) and len([x for x in ev["list"] if x["gap_pct"] is not None]) == len(ev["list"]) == 8,
        f"當時離高點：每個事件都有，等於事件前收盤比到那天為止的最高收盤低多少（{[(x['id'], x['gap_pct']) for x in ev['list']]}）")
    chk(lambda: by["crash87"]["gap_pct"] == 0.0 and by["after87"]["gap_pct"] == round(100 * (1 - 0.95 ** 5), 2) and by["calm95"]["gap_pct"] > 0 and by["calm95"]["episode"] is None
        and by["fresh03"]["gap_pct"] == 3.0, "當時離高點：事件前收盤就是最高收盤 → 0；谷底隔天的事件（不在任何一段裡）→ 等於那一段的跌幅；不在任何一段裡的事件也可以離高點很遠")
    # 段：由接起來的那條線算（合成資料：1987 跌 5 天、1990 兩波、1994 回升途中再跌、2001 跌 4 天、資料最後 4 天還在跌）
    E = {x["id"]: x for x in ev["episodes"]}
    tr90 = after("1990-08-02", 42)
    id90 = "ep" + tr90[:7]
    chk(lambda: list(E) == ["ep1987-10", id90, "ep1994-01", "ep2001-09", "ep2003-03"] and ev["n_ep"] == 5 and [x["depth"] for x in ev["episodes"]] == [0, 0, 1, 0, 0],
        f"段：五段、代碼＝ep＋谷底月份、依高點排序（{list(E)}）")
    sp = ev["params"]["splice"]
    chk(lambda: sp["date"] == "1988-12-30" and sp["k"] == round(ac[ad.index("1988-12-30")] / wc[wd.index("1988-12-30")], 6) and ev["params"]["ep_min"] == EP_MIN
        and ev["params"]["ep_lead_days"] == EP_LEAD_DAYS, "params：接軌日、接軌常數、門檻、高點前幾天")
    if len(E) != 5:
        return                                           # 段數不對：上面已經記了一項失敗，後面逐段的檢查沒有對象
    e87, e90, e94, e01, e03 = (E[i] for i in E)
    pi87 = wd.index("1987-10-16")
    chk(lambda: e87["index"] == "world" and e87["trough_index"] == "world" and (e87["peak_date"], e87["trough_date"], e87["recover_date"]) == ("1987-10-16", "1987-10-23", "1988-06-01")
        and e87["dd_pct"] == round(100 * (1 - 0.95 ** 5), 2) and e87["days"] == 5 and e87["cal_days"] == 7 and e87["recovered"] and not e87["open"]
        and e87["peak_raw"] == round(wc[pi87], 2) and abs(e87["peak_close"] - wc[pi87] * sp["k"]) < 0.011 and e87["recover_days"] == wd.index("1988-06-01") - pi87,
        "1987 那一段：用 MSCI World（乘上接軌常數）、高點／谷底／收回日、跌幅、第幾個交易日")
    chk(lambda: e87["base_year"] is None and e87["cap_peak_bn"] is None and e87["loss_bn"] is None and e87["gdp_pct"] is None and e87["why"] and "cap" not in e87["calc"]
        and ev["orders"]["loss"][-1] == ev["orders"]["gdp"][-1] == "ep1987-10" and e87["rank"] == 5, "指數沒有前一年的收盤：跌幅照算、金額是 null 並寫原因、排名排最後")
    pi, ti = ad.index("1990-08-01"), ad.index(tr90)
    dd90 = 1 - ac[ti] / ac[pi]
    cap90 = 1e12 * (1989 - 1950) / 1e9 * ac[pi] / ac[ye]
    chk(lambda: e90["index"] == "acwi" and (e90["peak_date"], e90["trough_date"]) == ("1990-08-01", tr90) and e90["dd_pct"] == round(100 * dd90, 2) and e90["days"] == ti - pi == 43
        and e90["base_year"] == 1989 and not e90["cap_fallback"] and e90["cap_peak_bn"] == round(cap90, 1) and e90["loss_bn"] == round(cap90 * dd90, 1)
        and e90["gdp_year"] == 1989 and e90["gdp_pct"] == round(100 * cap90 * dd90 / (2e12 * 39 / 1e9), 2) and e90["peak_close"] == e90["peak_raw"] == round(ac[pi], 2),
        "1990 那一段：高點全球市值＝前一年年底值 × 指數比例、蒸發市值、占 GDP 對得上手算")
    pre2 = bisect.bisect_left(ad, "1990-08-20") - 1
    chk(lambda: e90["events"] == [dict(id="kuwait90", lead_in=False, before_pct=0.0, after_pct=e90["dd_pct"]),
                          dict(id="second90", lead_in=False, before_pct=round(100 * (1 - ac[pre2] / ac[pi]), 2), after_pct=round(100 * (1 - ac[ti] / ac[pre2]), 2))]
        and by["kuwait90"]["episode"] == by["second90"]["episode"] == id90, "段內事件：事件前已跌（高點隔天的事件＝0）、事件後到谷底再跌；事件記下所在的段")
    chk(lambda: e90["named"] and e90["name"] == "波灣危機" and not e94["named"] and e94["name"] == f"1994-01～1994-01 全球股市下跌 {e94['dd_pct']:.1f}%"
        and any("→ 1994-01-" in w and "沒有人工命名" in w for w in site["quality"]["warnings"])
        and any("「對不上的名字」" in w and "1999-01" in w and "對不上" in w for w in site["quality"]["warnings"]) and ev["names_note"],
        "段名：谷底月份對得上就用人工名字；沒有名字的段自動命名並寫進提醒；對不上任何一段的人工段名寫進提醒（不報錯）")
    chk(lambda: e94["depth"] == 1 and e94["parent"] == id90 and (e94["peak_date"], e94["trough_date"]) == ("1994-01-07", "1994-01-13") and e94["events"] == []
        and "波灣危機" in e94["calc"]["nest"] and e90["parent"] is None and "nest" not in e90["calc"] and e90["trough_date"] < e94["peak_date"] < e90["recover_date"],
        "巢狀段：在外層那一段的回升途中、記 parent 與層數")
    chk(lambda: [m["id"] for m in e01["events"]] == ["lead01", "sep11"] and e01["events"][0]["lead_in"] and e01["events"][0]["before_pct"] is None
        and e01["events"][0]["after_pct"] > 11 and not e01["events"][1]["lead_in"] and e01["recover_date"] == "2002-01-02",
        "高點前 30 天內的事件歸入這一段：標 lead_in、「事件前已跌」是 null")
    chk(lambda: ev["others"] == ["after87", "calm95"] and by["after87"]["episode"] is None and by["calm95"]["episode"] is None, f"不在任何一段裡的事件另外列（谷底後一個交易日的事件不算；{ev['others']}）")
    chk(lambda: e03["open"] and not e03["recovered"] and e03["recover_date"] is None and e03["recover_days"] is None and e03["trough_date"] == ad[-1] and e03["name"].endswith("（進行中）")
        and [m["id"] for m in e03["events"]] == ["fresh03"] and e03["events"][0]["before_pct"] == 3.0 and "進行中" in e03["calc"]["recover"],
        "進行中的段：open、沒有收回日、谷底是到目前為止的最低、自動名字加「（進行中）」")
    ti_tw, pj_tw = twii_days.index(tr90), twii_days.index("1990-08-01")
    capyi = (5000000 + 1000 * months.index("1990-07")) / 100 * twii[pj_tw] / twii[pj_tw - 1]
    chg_tw = twii[ti_tw] / twii[pj_tw] - 1
    chk(lambda: e87["tw"]["ok"] is False and "1990-01-04" in e87["tw"]["why"] and e90["tw"]["ok"] and e90["tw"]["base_month"] == "1990-07" and e90["tw"]["chg_pct"] == round(100 * chg_tw, 2)
        and e90["tw"]["chg_pct"] < -20 and e90["tw"]["cap_peak_yi"] == round(capyi, 1) and e90["tw"]["chg_yi"] == round(capyi * chg_tw, 1)
        and e01["tw"]["chg_pct"] > 0 and e01["tw"]["chg_yi"] > 0, "台股同期：全球高點日 → 全球谷底日的漲跌 % × 高點那天的台股市值；可以是正的；1990 年以前標原因")
    chk(lambda: abs(e90["moves"]["us2y"] + 0.05 * (ti - pi)) < 0.051 and e87["moves"]["us2y"] is None and e87["moves"]["why"]["us2y"]
        and [m["id"] for m in ev["moves"]] == ["spx", "us2y", "tnx", "dxy", "oil", "gold"] and ev["moves"][1] == dict(id="us2y", name="美國 2 年殖利率", unit="bp"),
        f"同期變動多了美國 2 年殖利率（基點，用財政部日線；1990 年以前沒有資料 → null 並寫原因）（{e90['moves']}）")
    chk(lambda: not any(re.search(r"[{}]", s_) for s_ in ev["rules"] + ev["rules_event"] + ev["limits"])
        and any(f"早超過 {EP_STALE_DAYS} 天" in s_ and "美國 2 年與 10 年殖利率" in s_ and "債券價格漲" in s_ for s_ in ev["rules"]),
        "規則文字：常數都有代進去（沒有殘留的大括號）；同期變動那句寫出美國 2 年與 10 年、殖利率降＝債券價格漲")
    chk(lambda: e90["moves"]["oil"] == 0.0 and e87["moves"]["oil"] is None and "1990-01-01" in e87["moves"]["why"]["oil"] and abs(e90["moves"]["tnx"] + 0.1 * (ti - pi)) < 1e-6
        and e90["moves"]["spx"] == round(100 * ((100 + ti * 0.01) / (100 + pi * 0.01) - 1), 2), "四大市場同期：全球高點日收盤 → 全球谷底日收盤；沒有資料的給 null 並寫原因")
    chk(lambda: set(ev["orders"]) == {"loss", "gdp", "dd", "date"} and all(sorted(v) == sorted(E) for v in ev["orders"].values()) and ev["orders"]["date"] == list(E)
        and [E[i]["rank"] for i in ev["orders"]["gdp"]] == [1, 2, 3, 4, 5] and ev["rank_by"] == "gdp"
        and [E[i]["gdp_pct"] for i in ev["orders"]["gdp"][:-1]] == sorted((x["gdp_pct"] for x in ev["episodes"] if x["gdp_pct"] is not None), reverse=True)
        and [E[i]["loss_bn"] for i in ev["orders"]["loss"][:-1]] == sorted((x["loss_bn"] for x in ev["episodes"] if x["loss_bn"] is not None), reverse=True)
        and [E[i]["dd_pct"] for i in ev["orders"]["dd"]] == sorted((x["dd_pct"] for x in ev["episodes"]), reverse=True), "四種排序都只含段；名次＝依占全球 GDP 的順序")
    chk(lambda: e01["done"] and e01["week"] is None and ev["schedule"] == dict(start="2026-12-07", done=["ep2001-09"], weeks=4)
        and sorted(x["week"] for x in ev["episodes"] if x["week"]) == [1, 2, 3, 4] and E[ev["orders"]["gdp"][0]]["week_start"] == "2026-12-07"
        and [E[i]["week"] for i in ev["orders"]["gdp"] if not E[i]["done"]] == [1, 2, 3, 4]
        and any("已討論" in w and "1999-01" in w and "對不上" in w for w in site["quality"]["warnings"]), "週次：已討論的段不佔週次；對不上任何一段的寫進提醒並略過")
    inp_open = dict(inp, schedule=dict(start="2026-12-07", done=["ep2001-09", "ep2003-03"]))
    site_o, _d = make_site(inp_open)
    eo = {x["id"]: x for x in site_o["events"]["episodes"]}
    chk(lambda: eo["ep2003-03"]["open"] and not eo["ep2003-03"]["done"] and eo["ep2003-03"]["week"] is not None and eo["ep2001-09"]["done"]
        and site_o["events"]["schedule"]["done"] == ["ep2001-09"] and site_o["events"]["schedule"]["weeks"] == 4
        and sum("進行中" in w and "已討論" in w and eo["ep2003-03"]["peak_date"] in w for w in site_o["quality"]["warnings"]) == 1
        and {k: (v["rank"], v["week"]) for k, v in eo.items()} == {x["id"]: (x["rank"], x["week"]) for x in ev["episodes"]},
        "週次：進行中的段填進「已討論」→ 不算、照名次排進每週，並寫一則白話提醒（帶那一段的日期）")
    chk(lambda: e01["ext_n"] == 1 and e01["ext"][0]["event"] == "sep11" and e01["ext_max"]["event"] == "sep11" and e87["ext"][0]["event"] == "crash87" and e87["ext_max"]["usd_bn"] == 1000.0
        and e94["ext"] == [] and e94["ext_max"] is None, "段的外部估計＝段內事件外部估計的聯集，每筆帶事件代碼")
    chk(lambda: any("單日漲跌超過 15%" in w and "1988-06-01 +35.0%" in w and "2002-01-02" not in w for w in site["quality"]["warnings"]),
        "全球指數單日漲跌超過 15%（合成資料故意放的一天 +35%）寫進提醒；+14% 不算")
    chk(lambda: not any(k in x for x in ev["list"] for k in ("seg", "main", "siblings", "rank", "week", "week_start", "done")) and "n_main" not in ev,
        "事件不再有「同一段的主要事件」那一套欄位")
    chk(lambda: c87["ext_n"] == 1 and c87["ext"][0]["origin"] == "long_events" and c87["ext"][0]["scope_label"] == "美國" and c87["ext_max"]["usd_bn"] == 1000.0
        and by["sep11"]["ext_n"] == 1 and by["sep11"]["ext"][0]["origin"] == "casestudy" and by["sep11"]["ext"][0]["quality_label"] == "轉述"
        and by["sep11"]["has_table"] and not c87["has_table"], "外部估計：補充檔＋事件研究的市值蒸發類（其他種類不取）；有沒有事件研究表")
    chk(lambda: c87["tw"]["ok"] is False and "1990-01-04" in c87["tw"]["why"] and k90["tw"]["ok"] and k90["tw"]["base_month"] == "1990-07" and k90["tw"]["w60"]["dd_pct"] > 20,
        "台股：1990 年以前算不出並寫原因；kuwait90 用 1990-07 月底市值")
    chk(lambda: k90["moves"]["oil"] == 0.0 and c87["moves"]["oil"] is None and "1990-01-01" in c87["moves"]["why"]["oil"] and abs(k90["moves"]["tnx"] + 6.0) < 1e-9,
        "同期變動：沒有資料的給 null 並寫原因；殖利率用基點")
    mk = {m["id"]: m for m in site["markets"]}
    sp = next(s for s in mk["equity"]["series"] if s["id"] == "spx")
    chk(lambda: site["months"][0] == "1990-01" and site["end"] == "2003-02" and len(sp["values"]) == len(site["months"]) and sp["index"][0] == 100.0 and sp["first"] == "1990-01",
        "①：月份軸 1990-01 起到最新完整月、指數化第一個月＝100")
    eur = next(s for s in mk["fx"]["series"] if s["id"] == "usdeur")
    chk(lambda: eur["first"] == "1994-01" and abs(eur["values"][site["months"].index("1994-01")] - round(1 / 1.1, 4)) < 1e-9 and eur["on"] is False and eur["base_month"] == "1994-01",
        "①：歐元取倒數（一美元換多少歐元）、1994-01 起、預設關閉")
    chk(lambda: mk["bond"]["mode"] == "level" and "index" not in mk["bond"]["series"][0] and mk["equity"]["scale"] == "log" and mk["fx"]["scale"] == "linear"
        and "美元升值" in mk["fx"]["title"], "①：債市不指數化、股市對數軸、匯市線性軸")
    ndx = next(s for s in mk["equity"]["series"] if s["id"] == "ndx")
    chk(lambda: ndx["n"] == len(site["months"]), "①：日線裡的空值不影響月底值")
    chk(lambda: [(s_["id"], s_["on"]) for s_ in mk["equity"]["series"]] == [("spx", True), ("twii", True), ("ndx", False)]
        and not any(s_["id"] in ("acwi", "n225", "hsi") for m_ in site["markets"] for s_ in m_["series"]),
        "①：股市只留美股與台股（S&P 500、台灣加權預設畫；那斯達克 100 是加線）；日經、恆生、全球股市不畫（2026-12-10 會議）")
    bd = {s_["id"]: s_ for s_ in mk["bond"]["series"]}
    M0 = site["months"]
    chk(lambda: [(s_["id"], s_["on"]) for s_ in mk["bond"]["series"]] == [("us10y", True), ("us2y", True), ("us3m", False)] and "jp10y" not in bd
        and bd["us2y"]["first"] == "1990-01" and bd["us2y"]["unit"] == "%" and "財政部" in bd["us2y"]["source"] and bd["us2y"]["basis"] == "月底"
        and bd["us2y"]["values"][M0.index("1995-06")] == round(y2(jun95), 2) and bd["us2y"]["values"][M0.index("2003-02")] == round(y2(max(d for d in days if d[:7] == "2003-02")), 2),
        "①：債市＝美國 10 年、美國 2 年（財政部，取每月最後一個有值的日子）預設畫，3 個月是加線；日本 10 年不放")
    chk(lambda: "債券價格跌" in mk["bond"]["title"] and "往上＝" in mk["bond"]["title"] and "不是價格" in mk["bond"]["caption"] and "債券價格漲" in mk["bond"]["caption"],
        "①：債市的標題與說明寫清楚畫的是殖利率、和價格反向")
    xc = site["quality"]["xcheck"][0]
    chk(lambda: xc["n"] == len(M0) and xc["n_over"] == 1 and xc["over"][0]["m"] == "1995-06" and abs(xc["over"][0]["diff"] + 0.3) < 1e-6,
        f"10 年期交叉核對：Yahoo ^TNX 和財政部 10 Yr 每月比一次，差超過 {XCHECK_THR:g} 個百分點的月份列出來（{xc}）")
    chk(lambda: any(x["id"] == "ust" and "2 年" in x["used"] for x in site["sources"]) and not any("日本" in x["name"] or "日經" in x["used"] or "恆生" in x["used"] for x in site["sources"]),
        "來源表：多了財政部；不再列日本財務省，也不再寫日經、恆生")
    rc = {x["id"]: x for x in site["quality"]["recon"]}
    chk(lambda: rc["spx"]["n_over"] == 1 and rc["spx"]["over"][0]["m"] == "1996-05" and abs(rc["spx"]["over"][0]["diff_pct"] + 1.96) < 0.01 and rc["ndx"]["n"] == 0
        and "沒有這條序列" in rc["ndx"]["note"] and "n225" not in rc and "jp10y" not in rc and rc["spx"]["name"] == "S&P 500" and rc["twii"]["name"] == "台灣加權"
        and all(x["name"] for x in site["quality"]["recon"]), "對帳：差超過 0.5% 的月份列出來；另一邊沒有的序列標出來；每一筆帶序列的中文名")
    chk(lambda: "1990-01～2000 年的月底值可能是那個月最後一個週五的收盤" in site["tw"]["notes"][-1] and not any("回補檔" in w for w in site["quality"]["warnings"]),
        "③：常駐說明寫出日線缺週六交易日的期間（由資料算）；回補檔齊全時沒有缺檔提醒")
    tw = {x["id"]: x for x in site["tw"]["rows"]}
    fg = tw["foreign"]["series"][0]
    chk(lambda: fg["first"] is None and [g["from"] for g in tw["foreign"]["gaps"]] == ["1990-01", "1991-01"] and tw["foreign"]["gaps"][0]["to"] == "1990-12"
        and "1991-01-02" in tw["foreign"]["gaps"][0]["why"], "③：外資空白分成 1990（制度未開放）與 1991 起（沒有資料）兩段")
    mt = tw["margin"]["series"][1]
    i = site["months"].index("2001-01")
    chk(lambda: mt["first"] == "2000-12" and mt["values"][i] == round(20010201 / 1e5, 2) and tw["margin"]["series"][0]["first"] == "1990-01"
        and tw["margin"]["ratio"][0]["y"] == 2000, f"③：證交所融資月底＝下個月第一個交易日那份表的前日餘額（{mt['values'][i]}）；兩條線並列、有年底比值")
    chk(lambda: not any("沒有新的收盤" in w for w in site["quality"]["warnings"]), "日線還新：沒有停更警告")
    chk(lambda: len(ev["rules"]) == 11 and "10%" in ev["rules"][1] and f"{EP_LEAD_DAYS} 個日曆天" in ev["rules"][7] and str(SPLICE_YEAR) in ev["rules"][0]
        and len(ev["rules_event"]) == 10 and str(WIN) in ev["rules_event"][3] and str(CAP) in ev["rules_event"][4] and "當時離高點" in ev["rules_event"][9],
        "規則文字由常數產生：段的規則 11 句、事件明細的算法 10 句（最後一句說明「當時離高點」）")
    chk(lambda: "美國假日" in ev["rules"][0] and "接軌常數" in ev["rules"][0] and "前一年的 GDP" in ev["rules"][4] and f"往前找 {TW_BASE_BACK} 個月" in ev["rules"][5]
        and "歸入這一段" in ev["rules"][7] and "名次與週次之後還會變" in ev["rules"][9] and "開始日以前就已經討論過" in ev["rules"][9] and "0.01～0.02" in ev["rules"][10]
        and "到谷底也是 0" in ev["rules_event"][4] and "事件日算第 1 個" in ev["rules_event"][7] and "各市場用自己的交易日" in ev["rules_event"][7]
        and f"第 {WIN} 個交易日" in ev["rules_event"][7], "規則文字：假日缺值、占 GDP 的年份、台股市值往前找、進行中的段會變、末位誤差、第 60 個交易日怎麼數")

    def texts(st):
        """site.json 裡給人看的說明文字（規則、限制、說明、空白原因、來源、對帳說明、提醒）。"""
        e, t = st["events"], st["tw"]
        out = list(e["rules"]) + list(e["rules_event"]) + list(e["limits"]) + [e["names_note"], st["basis_note"]] + list(t["notes"]) + list(st["quality"]["warnings"])
        out += [x.get(k) for mk_ in st["markets"] for x in mk_["series"] for k in ("name", "source")] + [mk_[k] for mk_ in st["markets"] for k in ("title", "caption")]
        out += [x.get(k) for row in t["rows"] for x in row["series"] for k in ("name", "source")] + [g["why"] for row in t["rows"] for g in row["gaps"]]
        out += [row.get(k) for row in t["rows"] for k in ("annual_note", "annual_detail")] + [m for row in t["rows"] for m in row.get("annual_method") or []]
        out += [x.get(k) for x in st["sources"] for k in ("name", "used", "note")] + [x.get(k) for x in st["quality"]["recon"] for k in ("name", "note")]
        return [x for x in out if x]
    odd_re = re.compile(r"掛進|\.toml|\.json|\.py\b|\[\[|\bdone\b|\bstart\b|ep\d{4}|data/|settings/|\w+\[\]|\w+\.\w+\[|python3|--\w")
    odd = lambda st: [x[:50] for x in texts(st) if odd_re.search(x)]  # noqa: E731
    chk(lambda: odd(site) == [] and odd(site_o) == [] and len(texts(site)) > 80, f"給人看的文字不帶檔名、欄位路徑、段代碼、指令，也不用「掛進」（{odd(site) + odd(site_o)}）")
    chk(lambda: len(ev["limits"]) == 7 and "一段行情通常不只一個原因" in ev["limits"][4] and "跌 10% 以上才算一段" in ev["limits"][5] and "另外列表" in ev["limits"][5]
        and not any("從事件日起算" in x or "事件後的窗內" in x for x in ev["limits"]), "限制 7 句：換成「一段行情通常不只一個原因」「跌 10% 以上才算一段」兩句")
    chk(lambda: tw["foreign"]["annual"] == [] and tw["foreign"]["annual_method"] == [] and "沒有可用程式取得" in tw["foreign"]["gaps"][1]["why"]
        and tw["foreign"]["annual_detail"] == "" and any("外資年度估計的資料檔" in w for w in site["quality"]["warnings"]) and site["quality"]["tw"]["annual"]["n"] == 0
        and not any(s["id"] == "twse_annual" for s in site["sources"]), "③：沒有外資年度估計檔 → annual 是空的、寫進 warnings、空白原因用原本的說法")
    chk(lambda: any(s["id"] == "world" and s["fetched"] == "2003-03-14" for s in site["sources"]) and all(s["fetched"] for s in site["sources"] if s["id"] in SRC),
        "來源表有抓取日")

    # 2004 起的外資月資料與融資挪日（用上面回補的假資料；交易日用到 2016-02）
    casc["^TWII"] = dict(dates=tw_days, closes=[9000.0 + i for i in range(len(tw_days))])
    (raw / "daily_cascade.json").write_text(json.dumps(dict(fetched_at="2016-03-01T07:00:00", series=casc)), encoding="utf-8")
    d16 = [d for d in tw_days if d >= "2016-01-01"]
    for d in d16:                                          # 2016-01、02 的逐日三大法人（twmarket 的快取目錄）
        p = twc / "bfi" / d[:4] / (d.replace("-", "") + ".json")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(dict(stat="OK", fields=["單位名稱", "買進金額", "賣出金額", "買賣差額"],
                                     data=[["自營商", "0", "0", "0"], ["投信", "0", "0", "0"], ["外資及陸資", "300,000,000", "100,000,000", "200,000,000"],
                                           ["合計", "0", "0", "200,000,000"]])), encoding="utf-8")
    n1 = sum(1 for d in d16 if d[:7] == "2016-01")
    mtab = lambda net: json.dumps(dict(stat="OK", title="105年01月01日至105年01月31日 三大法人買賣金額統計表", fields=["單位名稱", "買進金額", "賣出金額", "買賣差額"],  # noqa: E731
                                       data=[["自營商", "0", "0", "0"], ["投信", "0", "0", "0"], ["外資及陸資", "0", "0", f"{net}"], ["合計", "0", "0", f"{net}"]]))
    (cache / "twse" / "bfi_month" / "2016" / "20160101.json").write_text(mtab(200000000 * n1 + 5), encoding="utf-8")     # 月報表比逐日加總多 5 元
    (cache / "twse" / "bfi_month" / "2016" / "20160201.json").unlink()                                                   # 2016-02 沒有月報表
    (twc / "bfi" / "2016" / (d16[-1].replace("-", "") + ".json")).unlink()          # 2016-02 的逐日又少一天 → 那個月沒有值
    (root / "data" / "twmarket").mkdir(parents=True)
    (root / "data" / "twmarket" / "site.json").write_text(json.dumps(dict(months=[dict(m="2016-01", fgn=round(2.0 * n1, 1), margin=None, complete=True),
                                                                                       dict(m="2016-02", fgn=123.0, margin=None, complete=True)])), encoding="utf-8")
    (know / "long_schedule.toml").write_text('start = ""\ndone = []\n', encoding="utf-8")
    (know / "tw_foreign_annual.toml").write_text('check = "對過"\n' + "".join(
        "[[year]]\n" + "".join(f"{k} = {json.dumps(v, ensure_ascii=False)}\n" for k, v in y.items()) + "\n" for y in (ANNUAL_OK, ANNUAL_OK2)), encoding="utf-8")
    kw16 = dict(kw, today=dt.date(2016, 3, 2))
    site2, _d = make_site(load_inputs(**kw16))
    an = {x["id"]: x for x in site2["tw"]["rows"]}["foreign"]
    chk(lambda: [(x["y"], x["net"], x["buy"], x["sell"], x["err"], x["sign_uncertain"], x["below_err"], x["estimate"]) for x in an["annual"]]
        == [(1992, 0, 154, 154, 24, True, True, True), (1999, 2399, 8334, 5935, 0, False, False, True)]
        and "不大於誤差上限" in an["annual"][0]["sign_why"] and "加起來是 0" in an["annual"][0]["sign_why"] and an["annual"][1]["sign_why"] is None
        and an["annual"][0]["turnover_yi"] == 59171 and "2001 年版" in an["annual"][0]["source"], f"③：外資年度估計由比重 × 成交金額換算、正負號不能確定的年份有旗標（{an['annual'][0]['net']}±{an['annual'][0]['err']}）")
    chk(lambda: "只有每年一個數字，是推估值" in an["annual_note"] and "正負號不確定的 1 年（1992）方向可能相反" in an["annual_note"] and "從 4 月才開始" in an["annual_note"]
        and "比重" not in an["annual_note"] and "不是官方直接公布的金額" in an["annual_detail"] and "誤差上限" in an["annual_detail"]
        and an["annual_note"] in site2["tw"]["notes"] and an["annual_method"][-1] == "對過" and an["annual_unit"] == "新台幣億元"
        and "年度估計" in an["gaps"][1]["why"] and "2004 年 1～3 月沒有資料" in an["gaps"][1]["why"] and (an["gaps"][1]["from"], an["gaps"][1]["to"]) == ("1991-01", "2004-03")
        and site2["quality"]["tw"]["annual"] == dict(n=2, first=1992, last=1999, sign_uncertain=[1992])
        and any(s["id"] == "twse_annual" for s in site2["sources"]) and not any("外資年度估計的資料檔" in w for w in site2["quality"]["warnings"]) and odd(site2) == [],
        f"③：年度估計的常駐說明用白話（推估值、方向可能相反、2004 年只有 4 月起），推估方法另外放、空白原因跟著改、來源表多一列（{odd(site2)}）")
    tw2 = {x["id"]: x for x in site2["tw"]["rows"]}
    fg2 = tw2["foreign"]["series"][0]
    M = site2["months"]
    chk(lambda: fg2["first"] == "2004-04" and fg2["values"][M.index("2004-04")] == round((200404 * 1000 - 1000) / 1e8, 1)
        and fg2["values"][M.index("2016-01")] == round((200000000 * n1 + 5) / 1e8, 1) and fg2["values"][M.index("2016-02")] is None,
        f"③：外資用月報表（2004-04 起）；沒有月報表、逐日又缺一天的月份沒有值（{fg2['first']}）")
    q2 = site2["quality"]["tw"]
    chk(lambda: q2["bfi_month_cached"] == 142 and q2["bfi_month_expected"] == 143
        and q2["bfi_month_vs_daily"] == dict(n=1, n_same=0, diff=[dict(m="2016-01", month_table=200000000 * n1 + 5, daily_sum=200000000 * n1, diff=5)], daily_incomplete=[],
                                              waiting=[], table_short=[]),
        f"③：同一個月的月報表與逐日加總逐元對帳（差 5 元要列出來）（{q2['bfi_month_vs_daily']}）")
    chk(lambda: q2["vs_twmarket"]["n"] == 2 and q2["vs_twmarket"]["n_bad"] == 1 and q2["vs_twmarket"]["bad"][0]["m"] == "2016-02", f"③：和 data/twmarket/site.json 的月彙總對帳（{q2['vs_twmarket']}）")
    chk(lambda: sum("沒有新的收盤" in w for w in site2["quality"]["warnings"]) == 2, "日線停在很久以前：寫進 quality.warnings（MSCI ACWI 與系統既有日線）")
    chk(lambda: [c["row"] for c in q2["foreign_row_names"]] == ["外資", "外資及陸資"] and q2["foreign_row_names"][1]["m"] == "2010-01", "③：外資那一列改名的月份")
    g2 = tw2["foreign"]["gaps"]
    chk(lambda: [(g["from"], g["to"]) for g in g2] == [("1990-01", "1990-12"), ("1991-01", "2004-03"), ("2016-02", "2016-02")] and "還沒有取得" in g2[2]["why"], f"③：空白三段（{g2}）")
    (cache / "twse" / "bfi_month" / "2016" / "20160101.json").unlink()               # 連月報表也沒有 → 退回逐日加總
    site3, _d = make_site(load_inputs(**kw16))
    f3 = {x["id"]: x for x in site3["tw"]["rows"]}["foreign"]["series"][0]
    chk(lambda: f3["values"][M.index("2016-01")] == round(2.0 * n1, 1) and site3["quality"]["tw"]["foreign_from_daily"] == ["2016-01"] and "逐日加總" in f3["source"],
        "③：沒有月報表的月份用逐日加總（那個月每個交易日都有資料才算）")
    mt2 = tw2["margin"]["series"][1]
    chk(lambda: mt2["values"][M.index("2004-12")] == round(20050104 / 1e5, 2) and q2["margin_shifted"] == ["2004-12"], "③：月初第一個交易日查無資料 → 用下一個交易日的表並記下來")
    chk(lambda: mt2["values"][M.index("2015-12")] is None and mt2["last"] == "2015-11", "③：下個月的表沒有（2016-01 屬 twmarket 的快取、這裡沒放）→ 那個月空白，不亂補")
    chk(lambda: markdown(site, 3).count("\n| ") == 4 and "兆美元" in markdown(site) and "波灣危機" in markdown(site, 0) and "回升途中" in markdown(site, 0)
        and check_text("kuwait90", site, dbg).count("site.json") >= 2 and id90 in check_text("kuwait90", site, dbg)
        and "cap_peak_bn" in check_text(id90, site, dbg) and "second90" in check_text(id90, site, dbg) and "進行中" in check_text("ep2003-03", site, dbg)
        and "MSCI World" in check_text("ep1987-10", site, dbg) and "找不到 nope" in check_text("nope", site, dbg), "Markdown 與抽查文字產得出來（段代碼與事件代碼都可以查）")

    # 讀不到的檔：每一種都只寫一則白話提醒（不帶檔名），不報錯
    moved = [(raw / "series.json", raw / "series.json.away"), (root / "data" / "casestudy" / "site.json", root / "data" / "casestudy" / "site.json.away")]
    for a_, b_ in moved:
        a_.rename(b_)
    good95 = ust_path(cache, 1995).read_bytes()
    ust_path(cache, 1995).write_bytes(b"\xff\xfe")
    try:
        w_miss = load_inputs(**dict(kw16, events_toml=know / "none1.toml", schedule_toml=know / "none2.toml", annual_toml=know / "none3.toml"))["warnings"]
    finally:
        for a_, b_ in moved:
            b_.rename(a_)
        ust_path(cache, 1995).write_bytes(good95)
    chk(lambda: len(w_miss) >= 5 and [x for x in w_miss if odd_re.search(x)] == [] and all("讀不到" in x or "讀不了" in x for x in w_miss),
        f"讀不到的檔（補充事件、每週設定、年度估計、系統原有的月資料、事件研究表）各寫一則白話提醒，不帶檔名（{w_miss}）")

    # ── 10. build()：寫檔、內容沒變不重寫、不連網模式、缺快取 ──
    out = tmp / "out"
    logs.clear()
    err = build(log=logs.append, out_dir=out, offline=True, **kw)
    chk(lambda: err is None and (out / "site.json").exists() and json.loads((out / "site.json").read_text(encoding="utf-8"))["v"] == 1, "build：寫出 site.json")
    mt1 = (out / "site.json").stat().st_mtime_ns
    build(log=logs.append, out_dir=out, offline=True, **kw)
    chk(lambda: (out / "site.json").stat().st_mtime_ns == mt1, "build：內容沒變不重寫")
    calls.clear()
    build(log=logs.append, out_dir=out, offline=True, getter=fake_get, **kw)
    chk(lambda: calls == [], "不連網模式：完全不送請求")
    saved = {k: os.environ.get(k) for k in (OFFLINE_ENV, SEAL_ENV)}
    got = []
    try:
        for v_off, v_seal in ((None, None), ("", None), ("0", None), (" 0 ", None), ("1", None), ("true", None), (None, "1"), ("0", "1")):
            for k, v in ((OFFLINE_ENV, v_off), (SEAL_ENV, v_seal)):
                os.environ.pop(k, None)
                if v is not None:
                    os.environ[k] = v
            got.append(env_offline())
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
    chk(lambda: got == [False, False, False, False, True, True, True, True], f"環境變數：沒設、空字串、0 都不算不連網；設了其他值或自我測試封閉中才算（{got}）")
    # 連網模式（假的來源）：新回應沒有被採用要回報；單純抓不到不算
    gap0 = globals()["FETCH_GAP"]
    globals()["FETCH_GAP"] = 0
    try:
        acwi_file = (cache / "yahoo_acwi.json").read_bytes()
        out2 = tmp / "out_online"                       # 另外寫一份：來源表會帶新的抓取時間，不要動到上面那份
        calls.clear()
        u95 = ust_path(cache, 1995).read_bytes()
        err = build(log=logs.append, out_dir=out2, offline=False, getter=lambda u: short if "892400" in u else fake_get(u), **kw)
        ucalls = [u for u in calls if "daily-treasury-rates.csv" in u]
        chk(lambda: err is not None and "沒有採用" in str(err) and "比舊快取短" in str(err) and SRC["acwi"]["sym"] in str(err)
            and (cache / "yahoo_acwi.json").read_bytes() == acwi_file and (out2 / "site.json").exists(),
            "build：新回應比舊快取短 → 沿用舊快取照常整理，並回報「沒有採用」（呼叫端記進 SOFT_FAILS）")
        y_now = dt.datetime.now(TPE).year
        chk(lambda: ucalls and ucalls[0] == UST_URL.format(year=y_now) and UST_URL.format(year=1995) not in ucalls and ust_path(cache, 1995).read_bytes() == u95
            and "us2y" in {s_["id"] for m_ in json.loads((out2 / "site.json").read_text(encoding="utf-8"))["markets"] for s_ in m_["series"]},
            f"build 連網：財政部先抓今年、已經有的過去年份不重抓；財政部抓不到（假來源不認得）照樣整理出 site.json（{ucalls[:3]}）")
        _save_meta(cache, {k: {x: y for x, y in v.items() if x not in ("tried_at", "error")} for k, v in _load_meta(cache).items()})
        err = build(log=logs.append, out_dir=out2, offline=False, getter=bad_get, **kw)
        chk(lambda: "沒有採用" not in str(err), "build：單純抓不到不回報「沒有採用」")
    finally:
        globals()["FETCH_GAP"] = gap0
    # 寫檔：暫存檔名帶行程代號、寫完不留暫存檔；Pink Sheet 網址只認世界銀行網域
    wdir = tmp / "atomic"
    _write_atomic(wdir / "a.json", "中文\n")
    _write_atomic(wdir / "b.bin", b"\x00\x01")
    chk(lambda: (wdir / "a.json").read_bytes() == "中文\n".encode("utf-8") and (wdir / "b.bin").read_bytes() == b"\x00\x01"
        and sorted(x.name for x in wdir.iterdir()) == ["a.json", "b.bin"], "原子寫入：文字與位元組都寫得對、不留暫存檔")
    (wdir / "d").mkdir()
    (wdir / "d" / "keep").write_text("x", encoding="utf-8")
    try:
        _write_atomic(wdir / "d", "y")
        chk(False, "寫不進去（目的地是有東西的資料夾）要拋例外")
    except OSError:
        chk(lambda: sorted(x.name for x in wdir.iterdir()) == ["a.json", "b.bin", "d"], "原子寫入失敗：暫存檔收掉")
    seen = []
    real_fsync, real_pid = os.fsync, os.getpid
    try:
        os.fsync = lambda fd: seen.append("fsync")
        os.getpid = lambda: 4242
        real_replace = pathlib.Path.replace
        pathlib.Path.replace = lambda self, target: (seen.append(self.name), real_replace(self, target))[1]
        try:
            _write_atomic(wdir / "c.json", "z")
        finally:
            pathlib.Path.replace = real_replace
    finally:
        os.fsync, os.getpid = real_fsync, real_pid
    chk(lambda: seen == ["fsync", "c.json.4242.tmp"], f"原子寫入：先 fsync 再改名、暫存檔名帶行程代號（{seen}）")
    pdir = tmp / "pk"
    pdir.mkdir()

    def pink_of(u):
        (pdir / "series.json").write_text(json.dumps(dict(pink_url=u)), encoding="utf-8")
        return _pink_url(pdir)
    good = ["https://thedocs.worldbank.org/en/doc/x/CMO-Historical-Data-Monthly.xlsx", "https://worldbank.org/x.xlsx"]
    bad = ["https://example.org/x.xlsx", "https://worldbank.org.example.org/x.xlsx", "https://notworldbank.org/x.xlsx", "http://thedocs.worldbank.org/x.xlsx",
           "https://thedocs.worldbank.org" + "@" + "example.org/x.xlsx", "https://thedocs.worldbank.org/x.xls", 5, None]     # 網址裡的使用者欄位：主機其實是後面那個
    chk(lambda: all(pink_of(u) == u for u in good) and all(pink_of(u) == PINK_FALLBACK for u in bad) and pink_of(PINK_FALLBACK) == PINK_FALLBACK
        and (urllib.parse.urlparse(PINK_FALLBACK).hostname or "").endswith("." + PINK_HOST), "Pink Sheet 網址：只認 https、.xlsx、世界銀行網域（含子網域）；其他用已知連結")
    (cache / "wb_NY.GDP.MKTP.CD.json").unlink()
    try:
        build(log=logs.append, out_dir=out, offline=True, **kw)
        chk(False, "缺原始快取要拋 MissingCache")
    except MissingCache:
        chk(lambda: (out / "site.json").stat().st_mtime_ns == mt1, "整理失敗：上一次的 site.json 原封不動")
    (know / "long_events.toml").write_text("[[event]]\nid = 1\n", encoding="utf-8")
    try:
        load_inputs(**dict(kw, cache=cache))
        chk(False, "補充檔格式錯要報錯")
    except (FormatError, MissingCache) as e:
        chk(lambda: isinstance(e, MissingCache) or "格式錯誤" in str(e), "補充檔格式錯：報錯不靜默")


# ───────────────────────── CLI ─────────────────────────

def main(argv=None):
    ap = argparse.ArgumentParser(description="時間軸分頁（四大市場 1990 起、全球股市各段下跌依占全球 GDP 排名、台股 1990 至今）")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--build", action="store_true", help="只重算這個模組，寫 data/longview/site.json")
    g.add_argument("--selftest", action="store_true", help="封閉自我測試（不連網）")
    g.add_argument("--check", metavar="代碼", help="印出這一段（例 ep2009-03）或這個事件（例 crash87）每一步的原始數字")
    g.add_argument("--md", action="store_true", help="Markdown 排名表（各段依占全球 GDP）")
    g.add_argument("--import-ust-seed", action="store_true", help="一次性：把原始快取 ust_seed/yYYYY.csv（財政部年檔）匯入成正式快取 ust_YYYY.csv（不連網）")
    g.add_argument("--plan", action="store_true", help="證交所回補還要幾次請求（不連網）")
    g.add_argument("--backfill", action="store_true", help="證交所回補（手動；被封鎖就停）")
    ap.add_argument("--top", type=int, default=MD_TOP, help=f"--md 列前幾名（預設 {MD_TOP}；0＝全部）")
    ap.add_argument("--offline", action="store_true", help="--build 不連網（等同 GFD_LONGVIEW_OFFLINE=1）")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.import_ust_seed:
        _n, skipped = import_ust_seed()
        return 1 if any(not why.startswith("已經匯入過") for _f, why in skipped) else 0
    if a.build:
        err = build(offline=True if a.offline else None)
        return 3 if err is not None else 0
    if a.plan or a.backfill:
        from . import twmarket as TW
        days = TW.trading_days(TW.load_daily(), start="1990-01-01")
        if a.plan:
            fx = hist_fetcher()
            need = tw_plan(fx, days)
            at = fx.blocked_recently()
            nm, nb = sum(1 for k, _ in need if k == "margin"), sum(1 for k, _ in need if k == "bfi_month")
            print(f"證交所回補還要 {len(need)} 次請求（融資月初表 {nm} 次＋外資月報表 {nb} 次），預估 {len(need) * (TW.MIN_GAP + 0.4) / 60:.0f} 分鐘")
            if at is not None:
                print(f"注意：{at:%m-%d %H:%M} 被證交所封鎖過（{fx.cache / TW.BLOCK_FILE}），24 小時內不會送請求")
            return 0
        try:
            tw_backfill(days_all=days)
        except TW.Blocked as e:
            print(f"[longview] 被證交所封鎖，停止（不重試）：{e}")
            return 2
        return 0
    site, dbg = make_site(load_inputs())
    if a.md:
        sys.stdout.write(markdown(site, a.top))
    else:
        sys.stdout.write(check_text(a.check, site, dbg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
