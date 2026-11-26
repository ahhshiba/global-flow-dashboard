"""13F 持股的產業分類改用 SEC 的 SIC 代碼（美國標準產業代碼），另抓波克夏的整體資產配置（2026-11-26 擁有者會議）。

為什麼：原本 inst13f.sector_of 用公司名稱關鍵字粗分，一般公司（Stryker、Hershey、DexCom、PACCAR…）都認不出來，
「未分類」常占 40～50%，被誤以為是藏起來的別種資產。13F 裡全部是美國上市股票／ETF／選擇權，未分類只是我們認不出。

做法（只有 --refresh 連網；只連 www.sec.gov 與 data.sec.gov；User-Agent＝inst13f.user_agent()，聯絡方式只從環境變數
GFD_SEC_CONTACT 或 data/inst13f/contact.txt 讀，沒有就停下；每次請求間隔 GAP 秒 ≤ 8 次／秒；403／429 整個停下）：
  1. https://www.sec.gov/files/company_tickers.json（公司名、代號、CIK；只有現在還在申報的公司，下市公司不在裡面）。
  2. 13F 快取裡每個發行人（CUSIP 前 6 碼＝同一發行人；同一組的不同名稱寫法互通）用正規化後的名稱「精確」比對
     company_tickers 的公司名（不做模糊比對）；比得到的依 13F 合計市值由大到小抓
     data.sec.gov/submissions/CIK##########.json 取 sic、sicDescription、formerNames（上限 MAX_FETCH 家；已有的不重抓）。
     submissions 只留這幾個欄位（data/raw/sic/submissions/），整份檔太大。
  3. 抓到 formerNames 之後再比一次：13F 舊名稱等於某家公司的舊名稱也算對到（只限已抓到的公司，不另外多抓）。
  4. 分類順序：ETF／基金（名稱關鍵字，沿用 inst13f.SECTOR_RULES 第一列）→ 覆寫表 OVERRIDES（寫死、每筆附理由）→
     SIC 對照表 SIC_RULES（寫死、附依據）→ 舊的名稱關鍵字 → 未分類。
  5. 波克夏整體資產配置：data.sec.gov/api/xbrl/companyfacts/CIK0001067983.json（1 次請求），只留候選概念（BRK_CONCEPTS）的年底值。

指令：
  python3 -m gfd.sic --plan       事前估請求數（不連網）
  python3 -m gfd.sic --refresh    連 SEC 抓（手動；不在排程裡）；抓完要再跑 python3 -m gfd.inst13f 重算 13F 與機構檔案
  python3 -m gfd.sic --report     各機構各年「未分類」占市值比例與分類來源（不連網）
  python3 -m gfd.sic --selftest   封閉自我測試（假回應，不連網）
只用標準庫。
"""
import argparse
import collections
import json
import pathlib
import re
import sys
import time

from . import inst13f as I

RAW = I.ROOT / "data" / "raw" / "sic"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUB_URL = "https://data.sec.gov/submissions/CIK{}.json"
BRK_CIK = "0001067983"
FACTS_URL = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{BRK_CIK}.json"
MAX_FETCH = 3500
GAP = 0.15                     # 秒；≈ 6.7 次／秒（SEC 上限 10 次／秒；規格要 ≤ 8）
VERSION = "sic-1"

BASIS = "產業依 SEC 的 SIC 代碼；未分類＝對不到代碼的公司（多為已下市或外國公司），不是別種資產。13F 全部是美國上市的股票、ETF 與選擇權。"

# ── 名稱正規化（不做模糊比對：只做固定的縮寫展開與去掉公司型態字，結果要完全相同才算對到） ──
# 13F 的發行人名稱常用 CUSIP 標準縮寫（INTL BUSINESS MACHS、TEXAS INSTRS、BANK AMER），company_tickers 用正式全名。
ABBR = {
    "INTL": "INTERNATIONAL", "INTERNATL": "INTERNATIONAL", "NATL": "NATIONAL", "AMER": "AMERICA", "AMERN": "AMERICAN", "FINL": "FINANCIAL",
    "SVCS": "SERVICES", "SVC": "SERVICE", "SERV": "SERVICES", "TECHNOLOGIES": "TECHNOLOGY", "TECH": "TECHNOLOGY", "TECHNOLOGIE": "TECHNOLOGY",
    "INDS": "INDUSTRIES", "IND": "INDUSTRIES", "MFG": "MANUFACTURING", "PHARMACEUTICAL": "PHARMACEUTICALS", "PHARMA": "PHARMACEUTICALS",
    "PHARMACEUTCLS": "PHARMACEUTICALS", "LABS": "LABORATORIES", "LAB": "LABORATORIES", "SYS": "SYSTEMS", "COMMUNICATION": "COMMUNICATIONS",
    "COMMUNICATNS": "COMMUNICATIONS", "COMMNS": "COMMUNICATIONS", "ENTMT": "ENTERTAINMENT", "BANCORPORATION": "BANCORP", "PPTYS": "PROPERTIES",
    "PPTY": "PROPERTY", "RLTY": "REALTY", "RES": "RESOURCES", "PRODS": "PRODUCTS", "PROD": "PRODUCTS", "CHEM": "CHEMICAL", "CHEMICALS": "CHEMICAL",
    "ELEC": "ELECTRIC", "MTRS": "MOTORS", "MTR": "MOTOR", "HLTH": "HEALTH", "GEN": "GENERAL", "MGMT": "MANAGEMENT", "INVT": "INVESTMENT",
    "SEMICONDUCTORS": "SEMICONDUCTOR", "SEMICONDUCTR": "SEMICONDUCTOR", "MACHS": "MACHINES", "INSTRS": "INSTRUMENTS", "MATLS": "MATERIALS",
    "PETE": "PETROLEUM", "CMNTY": "COMMUNITY", "ASSN": "ASSOCIATION", "BK": "BANK", "SOLUTIONS": "SOLUTION", "SOLTNS": "SOLUTION",
    "STL": "STEEL", "PWR": "POWER", "ELECTRS": "ELECTRONICS", "MTG": "MORTGAGE", "INS": "INSURANCE", "TR": "TRUST", "SVGS": "SAVINGS",
    "ENTPRS": "ENTERPRISES", "DEV": "DEVELOPMENT", "EQUIP": "EQUIPMENT", "INSTR": "INSTRUMENTS", "NORTHN": "NORTHERN", "SOUTHN": "SOUTHERN", "WESTN": "WESTERN", "EASTN": "EASTERN", "PAC": "PACIFIC", "MED": "MEDICAL", "ENERGIES": "ENERGY", "RESTAURANTS": "RESTAURANT", "STS": "STATES", "UTD": "UNITED", "HLDS": "HOLDINGS",
}
DROP = {"INC", "CORP", "CORPORATION", "CO", "COMPANY", "COS", "LTD", "LIMITED", "PLC", "HLDGS", "HOLDINGS", "HLDG", "HOLDING", "NEW", "DEL",
        "THE", "OF", "AND", "COM", "CL", "CLASS", "A", "B", "C", "ADR", "ADS", "SPONSORED", "SPON", "SPONS", "SHS", "ORD", "LP", "LLC", "NV", "N", "V",
        "SA", "AG", "SE", "INCORPORATED", "GROUP", "GRP", "PAR", "VALUE", "USD", "COMMON", "STOCK", "STK", "SH", "SHARES", "CAP", "UNIT", "UNITS",
        "REDH", "NPV", "DE", "MD", "PA", "NY", "NJ", "TX", "OH", "CT", "MASS", "VA", "NC", "WIS", "MINN", "IND_", "CALIF", "NEV", "PFD"}


DEBT_WORDS = {"NOTE", "NOTES", "NT", "NTS", "DEB", "DEBS", "DBCV", "SDCV", "SR", "SUB", "SUBORD", "CONV", "CV", "BD", "BOND", "BONDS", "FRNT"}


def _join_singles(toks):
    out, run = [], []
    for t in toks + [""]:
        if len(t) == 1 and t.isalpha():
            run.append(t)
            continue
        if len(run) >= 2:
            out.append("".join(run))
        else:
            out += run
        run = []
        if t:
            out.append(t)
    return out


def norm(name):
    """發行人名稱 → 比對用的鍵（大寫、& 換 AND、去標點、固定縮寫展開、去掉公司型態字與股別、併成一串）。"""
    s = (name or "").upper().replace("&", " AND ").replace("'", "")
    s = re.sub(r"\s*/\s*[A-Z]{0,4}\s*/?\s*$", "", s)       # SEC 公司名尾巴的州別／註記（WELLS FARGO & COMPANY/MN、PROGRESSIVE CORP/OH/、VERTEX … / MA）
    toks = re.sub(r"[^A-Z0-9 ]", " ", s).split()
    cut = next((i for i, t in enumerate(toks) if i > 0 and t in DEBT_WORDS), None)   # 債券列：「E M C CORP MASS NOTE 1.750% 12」→ 只看發行人名稱
    toks = toks[:cut] if cut else toks
    toks = _join_singles(toks)               # 連續單一字母併成一個字（E M C → EMC、A H BELO → AH BELO），免得被當成股別去掉
    out = [ABBR.get(t, t) for t in toks if t not in DROP]
    return "".join(t for t in out if t not in DROP)


# ── SIC → 產業（寫死）。依據：SEC／OSHA SIC 手冊的大類（Division）與細類；細類往 GICS 的歸屬靠（例 6324 健康保險→醫療、
# 5331 綜合零售（Walmart、Costco）→必需消費、4922 天然氣輸送管線→能源）。依序比對，第一個中的算；(lo, hi, 產業, 依據) ──
SECTORS = I.SECTORS
SIC_RULES = [
    (6726, 6726, "ETF／基金", "6726 單位投資信託、封閉式基金"),
    (6221, 6221, "ETF／基金", "6221 商品期貨經紀（實務上多是黃金／比特幣信託，例 GBTC）"),
    (6324, 6324, "醫療", "6324 醫療保險（UnitedHealth、Elevance、Cigna；GICS 歸醫療）"),
    (6792, 6792, "能源", "6792 石油權利金信託"),
    (6500, 6599, "房地產", "65xx 不動產"),
    (6798, 6798, "房地產", "6798 不動產投資信託（REIT）"),
    (6000, 6799, "金融", "60xx～67xx 金融、保險、投資（含 6770 空白支票公司 SPAC）"),
    (100, 999, "必需消費", "01xx～09xx 農林漁牧"),
    (1220, 1241, "能源", "122x 煤礦"),
    (1300, 1399, "能源", "13xx 石油與天然氣開採、鑽探、油田服務"),
    (1000, 1499, "原物料", "10xx～14xx 金屬與非金屬礦業"),
    (1520, 1531, "非必需消費", "1520～1531 住宅營建商（GICS 歸非必需消費）"),
    (1500, 1799, "工業", "15xx～17xx 營建"),
    (2080, 2086, "必需消費", "208x 飲料"),
    (2000, 2199, "必需消費", "20xx～21xx 食品、菸草"),
    (2200, 2399, "非必需消費", "22xx～23xx 紡織、成衣"),
    (2400, 2499, "原物料", "24xx 木材"),
    (2500, 2599, "非必需消費", "25xx 家具"),
    (2600, 2699, "原物料", "26xx 紙業"),
    (2700, 2799, "通訊與網路媒體", "27xx 出版、印刷（報紙、書籍）"),
    (2830, 2836, "醫療", "283x 藥品、生技"),
    (2840, 2844, "必需消費", "284x 清潔用品、化妝品"),
    (2800, 2899, "原物料", "28xx 化學（藥品、清潔用品除外）"),
    (2900, 2999, "能源", "29xx 煉油"),
    (3011, 3011, "非必需消費", "3011 輪胎"),
    (3021, 3021, "非必需消費", "3021 鞋類（Nike）"),
    (3000, 3099, "原物料", "30xx 橡膠與塑膠製品"),
    (3100, 3199, "非必需消費", "31xx 皮革、鞋類"),
    (3200, 3399, "原物料", "32xx～33xx 石材玻璃水泥、金屬冶煉"),
    (3400, 3499, "工業", "34xx 金屬製品"),
    (3570, 3579, "科技", "357x 電腦與辦公設備（Apple 3571、Cisco 3576）"),
    (3500, 3599, "工業", "35xx 工業機械"),
    (3630, 3639, "非必需消費", "363x 家電"),
    (3651, 3652, "非必需消費", "365x 家用影音"),
    (3660, 3699, "科技", "366x～369x 通訊設備、電子零組件、半導體（Qualcomm 3663、NVIDIA 3674）"),
    (3600, 3659, "工業", "360x～364x 電機設備（GE 3600）"),
    (3710, 3716, "非必需消費", "371x 汽車與零件（Tesla、GM 3711）"),
    (3750, 3751, "非必需消費", "375x 機車、自行車"),
    (3790, 3799, "非必需消費", "379x 其他運輸設備（休旅車等）"),
    (3700, 3799, "工業", "37xx 航太、國防、船舶、鐵路設備"),
    (3826, 3826, "醫療", "3826 實驗室分析儀器（Thermo Fisher；GICS 歸醫療）"),
    (3812, 3812, "工業", "3812 導航、搜尋、國防電子"),
    (3840, 3851, "醫療", "384x～385x 醫療器材、眼科"),
    (3870, 3873, "非必需消費", "387x 鐘錶"),
    (3800, 3899, "科技", "38xx 量測與電子儀器、光學"),
    (3900, 3989, "非必需消費", "39xx 珠寶、玩具、運動用品"),
    (3990, 3999, "工業", "399x 雜項製造"),
    (4610, 4619, "能源", "461x 輸油管"),
    (4700, 4700, "非必需消費", "4700 旅遊服務（Booking）"),
    (4000, 4799, "工業", "40xx～47xx 交通運輸"),
    (4800, 4899, "通訊與網路媒體", "48xx 電信、廣播、有線電視"),
    (4922, 4923, "能源", "4922～4923 天然氣輸送管線（Kinder Morgan、Williams；GICS 歸能源）"),
    (4950, 4959, "工業", "495x 垃圾與廢棄物處理"),
    (4900, 4999, "公用事業", "49xx 電力、天然氣配送、水務"),
    (5045, 5045, "科技", "5045 電腦設備批發"),
    (5065, 5065, "科技", "5065 電子零件批發"),
    (5047, 5047, "醫療", "5047 醫療用品批發"),
    (5122, 5122, "醫療", "5122 藥品批發（McKesson、Cardinal）"),
    (5140, 5149, "必需消費", "514x 食品批發（Sysco）"),
    (5180, 5182, "必需消費", "518x 酒類批發"),
    (5170, 5172, "能源", "517x 石油產品批發"),
    (5000, 5199, "工業", "50xx～51xx 其他批發"),
    (5331, 5331, "必需消費", "5331 綜合零售（Walmart、Costco、Dollar General；GICS 2023 起歸必需消費）"),
    (5400, 5499, "必需消費", "54xx 食品零售"),
    (5912, 5912, "必需消費", "5912 藥局"),
    (5200, 5999, "非必需消費", "52xx～59xx 其他零售、餐廳、郵購（Amazon 5961、Home Depot 5211）"),
    (7370, 7379, "科技", "737x 軟體、電腦服務"),
    (7310, 7319, "通訊與網路媒體", "731x 廣告"),
    (7800, 7899, "通訊與網路媒體", "78xx 電影、影音（Netflix 7841）"),
    (7000, 7299, "非必需消費", "70xx～72xx 旅館、個人服務"),
    (7900, 7999, "非必需消費", "79xx 娛樂、賭場"),
    (7300, 7699, "工業", "73xx～76xx 商業服務、租賃、維修"),
    (8000, 8099, "醫療", "80xx 醫療服務"),
    (8731, 8731, "醫療", "8731 商業性生物與物理研究（委外研究 CRO）"),
    (8200, 8299, "非必需消費", "82xx 教育"),
    (8100, 8999, "工業", "81xx～89xx 法律、工程、顧問、其他服務"),
]
# 覆寫（寫死；只用代號比對到的公司；每筆附理由）。SIC 是公司登記時的主要行業，少數大型股會誤導。
OVERRIDES = {
    "GOOGL": ("通訊與網路媒體", "Alphabet 的 SIC 7370（電腦服務），但營收主要是網路廣告；GICS 歸通訊服務"),
    "GOOG": ("通訊與網路媒體", "同 GOOGL（Alphabet C 股）"),
    "META": ("通訊與網路媒體", "Meta 的 SIC 7370，但營收主要是網路廣告；GICS 歸通訊服務"),
    "AMZN": ("非必需消費", "Amazon 的 SIC 5961（郵購零售）；GICS 歸非必需消費（寫明，免得 SIC 改號時漂走）"),
    "TSLA": ("非必需消費", "Tesla 的 SIC 3711（汽車）；GICS 歸非必需消費（寫明，免得被當成科技）"),
    "V": ("金融", "Visa 的 SIC 7389（商業服務）；GICS 2023 起歸金融（支付）"),
    "MA": ("金融", "Mastercard 的 SIC 7389；GICS 2023 起歸金融（支付）"),
    "PYPL": ("金融", "PayPal 的 SIC 屬商業／電腦服務；GICS 2023 起歸金融（支付）"),
    "DIS": ("通訊與網路媒體", "Disney 的 SIC 屬娛樂服務；營收主力是媒體與串流，GICS 歸通訊服務"),
    "MMM": ("工業", "3M 的 SIC 3841（醫療器材）；營收多數是工業與消費品，GICS 歸工業"),
    "ECL": ("原物料", "Ecolab 的 SIC 2840（清潔用品）；GICS 歸原物料（化學）"),
    "PCAR": ("工業", "PACCAR 的 SIC 3711（汽車）；做的是重型卡車，GICS 歸工業"),
    "EA": ("通訊與網路媒體", "Electronic Arts 的 SIC 7372（軟體）；GICS 歸通訊服務（互動娛樂）"),
    "TTWO": ("通訊與網路媒體", "Take-Two 的 SIC 7372；GICS 歸通訊服務（互動娛樂）"),
    "MCO": ("金融", "Moody's 的 SIC 7320（信用調查）；GICS 歸金融（資本市場）"),
    "SPGI": ("金融", "S&P Global 的 SIC 屬信用調查／出版；GICS 歸金融（資本市場）"),
    "UBER": ("工業", "Uber 的 SIC 屬電腦服務或客運；GICS 2023 起歸工業（陸運）"),
    "EBAY": ("非必需消費", "eBay 的 SIC 屬商業服務；GICS 歸非必需消費（電商）"),
}


def sic_sector(code):
    """SIC 代碼 → (產業, 依據)；沒有代碼或不在表內 → (None, None)。"""
    try:
        c = int(code)
    except (TypeError, ValueError):
        return None, None
    for lo, hi, s, why in SIC_RULES:
        if lo <= c <= hi:
            return s, why
    return None, None


# ── 快取 ──
def _sub_path(raw, cik):
    return pathlib.Path(raw) / "submissions" / f"CIK{I._cik10(cik)}.json"


def load_tickers(raw=RAW):
    """company_tickers.json → (名稱鍵 → {CIK}, CIK → dict(title, tickers))。沒有就空的。"""
    p = pathlib.Path(raw) / "company_tickers.json"
    if not p.exists():
        return {}, {}
    d = json.loads(p.read_text(encoding="utf-8"))
    idx, info = {}, {}
    for r in (d.values() if isinstance(d, dict) else d):
        cik = str(int(r["cik_str"]))
        info.setdefault(cik, dict(title=r.get("title") or "", tickers=[]))["tickers"].append(str(r.get("ticker") or "").upper())
        k = norm(r.get("title"))
        if k:
            idx.setdefault(k, set()).add(cik)
    return idx, info


def load_subs(raw=RAW):
    """已抓的 submissions（精簡版）→ {CIK: dict(sic, sicDescription, name, formerNames, tickers)}。"""
    d = pathlib.Path(raw) / "submissions"
    out = {}
    for f in sorted(d.glob("CIK*.json")) if d.exists() else []:
        try:
            x = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        out[str(int(x["cik"]))] = x
    return out


def reduce_sub(body):
    """整份 submissions JSON → 只留 SIC 相關欄位（整份檔含所有申報清單，太大）。"""
    d = json.loads(body)
    return dict(cik=str(int(d.get("cik") or 0)), name=d.get("name") or "", sic=str(d.get("sic") or ""), sicDescription=d.get("sicDescription") or "",
                tickers=[str(t).upper() for t in d.get("tickers") or []], exchanges=d.get("exchanges") or [],
                formerNames=[dict(name=f.get("name") or "", start=(f.get("from") or "")[:10], end=(f.get("to") or "")[:10]) for f in d.get("formerNames") or []],
                entityType=d.get("entityType") or "")


# ── 13F 發行人分組 ──
def groups_from_stock(stocks):
    """stocks＝可迭代的 13F 股票部位 dict（inst13f.analyze 的 keep['stock'].values()）→ {CUSIP 前 6 碼: dict(names={名稱: 市值}, value)}。"""
    g = {}
    for st in stocks:
        for k, v in st.items():
            c6 = k[:6]
            x = g.setdefault(c6, dict(names={}, value=0.0))
            nm = " ".join((v.get("name") or "").split())
            if nm:
                x["names"][nm] = x["names"].get(nm, 0.0) + v["value"]
            x["value"] += v["value"]
    return g


def match_groups(groups, idx, former=None, search=None):
    """每組 CUSIP6：組內每個名稱的鍵各自精確比對（名稱鍵對到兩家以上的不用）；全組只對到一家 → 那家。
    回傳 ({c6: dict(cik, how, name)}, {c6: [cik...]}（對到兩家以上，不用）)。former＝舊名稱鍵 → {CIK}（第二輪才給）。"""
    hit, amb = {}, {}
    for c6, x in groups.items():
        ciks, how = {}, None
        for nm in sorted(x["names"], key=lambda n: -x["names"][n]):
            k = norm(nm)
            if not k:
                continue
            for src, ix in (("名稱", idx), ("舊名稱", former or {}), ("公司搜尋", search or {})):
                s = ix.get(k)
                if s and len(s) == 1:
                    c = next(iter(s))
                    ciks.setdefault(c, (src, nm))
                    break
        if len(ciks) == 1:
            c, (src, nm) = next(iter(ciks.items()))
            hit[c6] = dict(cik=c, how=src, name=nm)
        elif len(ciks) > 1:
            amb[c6] = sorted(ciks)
    return hit, amb


def former_index(subs):
    ix = {}
    for cik, s in subs.items():
        for f in s.get("formerNames") or []:
            k = norm(f.get("name"))
            if k:
                ix.setdefault(k, set()).add(cik)
    return ix


# ── 第二輪（2026-11-26 主對話要求）：下市／被併購的公司不在 company_tickers 裡 → EDGAR 公司搜尋（atom），只接受正規化後精確相同的名稱 ──
SEARCH_URL = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&company={}&type=10-K&dateb=&owner=include&count=40&output=atom"
SEARCH_MAX = 3000
SEARCH_FROM = 2005                 # 依 2005 年以後各年的 13F 市值排優先順序


def search_query(name):
    """13F 名稱 → 公司搜尋的查詢字（縮寫展開後、去掉公司型態字的前 2 個字；EDGAR 公司搜尋是「名稱開頭」比對）。"""
    toks = re.sub(r"[^A-Z0-9 ]", " ", (name or "").upper().replace("&", " AND ").replace("'", "")).split()
    toks = [ABBR.get(t, t) for t in toks if t not in DROP]
    return " ".join([t for t in toks if t not in DROP][:2])


def _search_path(raw, q):
    import hashlib
    return pathlib.Path(raw) / "search" / (hashlib.sha1(q.encode()).hexdigest()[:16] + ".json")


def parse_atom(body):
    """公司搜尋的 atom 回應 → [dict(cik, name, sic, formerly=[名稱])]（單一公司頁或多家清單都收）。"""
    import html as H
    t = body.decode("utf-8", "replace") if isinstance(body, bytes) else body
    out = []
    for blk in re.findall(r"(?is)<company-info>(.*?)</company-info>", t):
        g = lambda tag: (re.search(rf"(?is)<{tag}>\s*(.*?)\s*</{tag}>", blk) or [None, ""])[1]   # noqa: E731
        cik = re.sub(r"\D", "", g("cik"))
        nm = H.unescape(g("conformed-name") or g("name"))
        fm = re.search(r"(?is)<formerly-names>(.*?)</formerly-names>", blk)
        former = [H.unescape(x.strip()) for x in re.findall(r"(?is)<name>(.*?)</name>", fm.group(1))] if fm else []
        sic = re.sub(r"\D", "", g("assigned-sic") or g("sic"))
        if cik and nm:
            out.append(dict(cik=str(int(cik)), name=nm, sic=sic, formerly=former))
    return out


def load_search(raw=RAW):
    """已快取的公司搜尋結果 → {CIK: dict(name, sic, formerly)}。"""
    d = pathlib.Path(raw) / "search"
    out = {}
    for f in sorted(d.glob("*.json")) if d.exists() else []:
        try:
            x = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        for r in x.get("results") or []:
            out.setdefault(r["cik"], r)
    return out


def search_index(found):
    """名稱鍵（現名＋formerly）→ {CIK}；同一名稱鍵對到不同 SIC 的整個不用（主對話規則：多筆同名不同 SIC 就不採用），
    同名同 SIC 的取 CIK 最小的那家（產業一樣，結果不變）。沒有 SIC 的不收。"""
    by = {}
    for cik, r in found.items():
        if not r.get("sic"):
            continue
        for nm in [r["name"]] + list(r.get("formerly") or []):
            k = norm(nm)
            if k:
                by.setdefault(k, {})[cik] = r["sic"]
    return {k: {min(v, key=int)} for k, v in by.items() if len(set(v.values())) == 1}


def search_queue(groups_recent, cl, raw=RAW, limit=SEARCH_MAX):
    """還是未分類（名稱比不到、關鍵字也分不出）的發行人，依 2005 年以後的 13F 市值由大到小 → 要查的查詢字（去重；已快取的跳過）。"""
    qs, seen = [], set()
    for c6, x in sorted(groups_recent.items(), key=lambda kv: (-kv[1]["value"], kv[0])):
        if c6 in cl.hit or not x["names"]:
            continue
        nm = max(x["names"], key=lambda n: (x["names"][n], n))
        if cl.source(nm, "", c6 + "000")[1] != "none":
            continue
        q = search_query(nm)
        if q and q not in seen:
            seen.add(q)
            qs.append(q)
    ranked = qs[:limit]
    return [q for q in ranked if not _search_path(raw, q).exists()], ranked


def refresh_search(groups_recent, raw=RAW, fetcher=None, log=print, limit=SEARCH_MAX, groups=None):
    import urllib.parse
    raw = pathlib.Path(raw)
    if fetcher is None:
        if not I.contact():
            raise RuntimeError(f"沒有聯絡方式（環境變數 {I.CONTACT_ENV} 或 data/inst13f/contact.txt）：依規定停下，不抓")
        fetcher = I.Fetcher(gap=GAP, log=log)
    cl = Classifier(groups if groups is not None else groups_recent, raw)
    todo, ranked = search_queue(groups_recent, cl, raw, limit)
    log(f"[sic] 第二輪公司搜尋：{len(ranked):,} 個查詢字（上限 {limit:,}），還要查 {len(todo):,} 個")
    t0, n0 = time.monotonic(), fetcher.n
    for k, q in enumerate(todo, 1):
        b = fetcher.get(SEARCH_URL.format(urllib.parse.quote(q)))
        res = parse_atom(b) if b else []
        I._atomic(_search_path(raw, q), json.dumps(dict(q=q, results=res), ensure_ascii=False, sort_keys=True))
        if k % 200 == 0:
            log(f"[sic] 公司搜尋 {k}/{len(todo)}")
    st = dict(search_requests=fetcher.n - n0, queries=len(todo), seconds=round(time.monotonic() - t0, 1))
    log(f"[sic] 第二輪完成：{st}")
    return st


class Classifier:
    """產業分類器：sector(name, cls, cusip) → 產業；source(...) → (產業, 來源 etf/override/sic/keyword/none, 細節)。
    groups＝13F 發行人分組（CUSIP6 → 名稱）；沒有 SIC 快取時只剩 ETF 關鍵字＋舊關鍵字（和原本相同的分法、改用新的產業名）。"""

    def __init__(self, groups=None, raw=RAW):
        self.idx, self.info = load_tickers(raw)
        self.subs = load_subs(raw)
        self.former = former_index(self.subs)
        self.found = load_search(raw)                   # 第二輪：公司搜尋找到的（多半已下市）公司
        self.search = search_index(self.found)
        self.hit, self.amb = match_groups(groups or {}, self.idx, self.former, self.search) if (self.idx or self.search) else ({}, {})
        self._cache = {}
        self.has_sic = bool(self.subs)

    def cik_of(self, name, cusip):
        c6 = (cusip or "")[:6]
        if c6 in self.hit:
            return self.hit[c6]["cik"]
        if c6 in self.amb:
            return None
        k = norm(name)
        for ix in (self.idx, self.former, self.search):
            s = ix.get(k)
            if s and len(s) == 1:
                return next(iter(s))
        return None

    def source(self, name, cls="", cusip=None):
        key = (name, cls, (cusip or "")[:6])
        if key in self._cache:
            return self._cache[key]
        u = f"{name or ''} {cls or ''}".upper()
        if I._SECTOR_RE[0][1].search(u):
            r = ("ETF／基金", "etf", None)
        else:
            r = None
            cik = self.cik_of(name, cusip) if (self.idx or self.search) else None
            if cik is not None:
                tick = (self.subs.get(cik) or {}).get("tickers") or (self.info.get(cik) or {}).get("tickers") or []
                ov = next((OVERRIDES[t] for t in tick if t in OVERRIDES), None)
                if ov:
                    r = (ov[0], "override", cik)
                else:
                    sub = self.subs.get(cik) or self.found.get(cik)
                    s, _ = sic_sector(sub.get("sic")) if sub else (None, None)
                    if s:
                        r = (s, "sic", cik)
            if r is None:
                s = I.keyword_sector(name, cls)
                r = (s, "keyword", None) if s != "未分類" else ("未分類", "none", None)
        self._cache[key] = r
        return r

    def sector(self, name, cls="", cusip=None):
        return self.source(name, cls, cusip)[0]


def stats(cl, groups):
    vals = sum(x["value"] for x in groups.values()) or 1.0
    matched = sum(groups[c]["value"] for c in cl.hit)
    with_sic = sum(groups[c]["value"] for c, h in cl.hit.items() if h["cik"] in cl.subs or (cl.found.get(h["cik"]) or {}).get("sic"))
    return dict(groups=len(groups), matched=len(cl.hit), ambiguous=len(cl.amb), matched_value=matched / vals, sic_value=with_sic / vals,
                n_subs=len(cl.subs), has_tickers=bool(cl.idx), n_search=len(cl.found), search_hits=sum(1 for h in cl.hit.values() if h["how"] == "公司搜尋"))


# ── 抓取 ──
def fetch_queue(cl, groups, raw=RAW, limit=MAX_FETCH):
    """要抓 submissions 的 CIK：比得到名稱的公司依 13F 合計市值由大到小，最多 limit 家；已有的跳過。"""
    by = collections.Counter()
    for c6, h in cl.hit.items():
        if h["how"] != "公司搜尋":          # 公司搜尋的結果已經帶 SIC，不另抓 submissions
            by[h["cik"]] += groups[c6]["value"]
    ranked = [c for c, _ in sorted(by.items(), key=lambda kv: (-kv[1], kv[0]))][:limit]
    return [c for c in ranked if not _sub_path(raw, c).exists()], ranked


def plan(groups, raw=RAW, log=print):
    cl = Classifier(groups, raw)
    n_t = n_f = 1           # --refresh 每次都重抓 company_tickers 與 companyfacts
    tot = sum(x["value"] for x in groups.values()) or 1.0
    if cl.idx:
        todo, ranked = fetch_queue(cl, groups, raw)
        n_s = len(todo)
        what = f"名稱比得到 {len(cl.hit):,} 組發行人（占 13F 合計市值 {100 * stats(cl, groups)['matched_value']:.1f}%）→ {len(ranked):,} 家公司，已抓 {len(ranked) - len(todo):,} 家、還要抓 {n_s:,} 家"
    else:
        top = sorted(groups.values(), key=lambda x: -x["value"])[:MAX_FETCH]
        n_s = MAX_FETCH
        what = (f"company_tickers 還沒抓，比不出來；上限 {MAX_FETCH:,} 家（13F 發行人共 {len(groups):,} 組，市值最大的 {MAX_FETCH:,} 組占 "
                f"{100 * sum(x['value'] for x in top) / tot:.1f}%；實際只抓名稱比得到的，會少於上限）")
    n = n_t + n_s + n_f
    log(f"[sic] 預估請求：company_tickers {n_t} 次＋submissions 最多 {n_s:,} 次＋波克夏 companyfacts {n_f} 次＝最多 {n:,} 次；"
        f"每 {GAP} 秒 1 次（≈ {1 / GAP:.1f} 次／秒）約 {n * GAP / 60:.1f} 分鐘以上")
    log(f"[sic] {what}")
    return dict(tickers=n_t, submissions=n_s, facts=n_f, total=n)


def refresh(groups, raw=RAW, fetcher=None, log=print, limit=MAX_FETCH):
    """連 SEC：company_tickers（每次重抓）→ 名稱比對 → submissions（已有的不重抓）→ 波克夏 companyfacts（每次重抓）。"""
    raw = pathlib.Path(raw)
    if fetcher is None:
        if not I.contact():
            raise RuntimeError(f"沒有聯絡方式（環境變數 {I.CONTACT_ENV} 或 data/inst13f/contact.txt）：依規定停下，不抓")
        fetcher = I.Fetcher(gap=GAP, log=log)
    f, t0 = fetcher, time.monotonic()
    body = f.get(TICKERS_URL)
    if body is None:
        raise RuntimeError("company_tickers.json 回 404")
    json.loads(body)
    I._atomic(raw / "company_tickers.json", body)
    cl = Classifier(groups, raw)
    todo, ranked = fetch_queue(cl, groups, raw, limit)
    log(f"[sic] 名稱比對：{len(cl.hit):,} 組發行人 → {len(ranked):,} 家公司；要抓 {len(todo):,} 家 submissions")
    miss = []
    for k, cik in enumerate(todo, 1):
        b = f.get(SUB_URL.format(I._cik10(cik)))
        if b is None:
            miss.append(cik)
            continue
        I._atomic(_sub_path(raw, cik), json.dumps(reduce_sub(b), ensure_ascii=False, sort_keys=True))
        if k % 200 == 0:
            log(f"[sic] {k}/{len(todo)}（{f.n} 次請求）")
    b = f.get(FACTS_URL)
    if b is not None:
        I._atomic(raw / f"companyfacts_CIK{BRK_CIK}.json", json.dumps(reduce_facts(b), ensure_ascii=False, sort_keys=True))
    st = dict(requests=f.n, seconds=round(time.monotonic() - t0, 1), submissions=len(todo) - len(miss), missing=len(miss), facts=b is not None)
    I._atomic(raw / "fetch_status.json", I.scrub(json.dumps(dict(at=time.strftime("%Y-%m-%dT%H:%M:%S"), ok=True, **st), ensure_ascii=False)))
    log(f"[sic] 抓取完成：{st}")
    return st


# ── 波克夏整體資產配置（XBRL companyfacts） ──
# 每一類依序試候選概念（us-gaap），年底（12-31）、10-K、單位 USD；同一個年底取最早申報的那份（當時公布的數字，不用之後重編的比較數）。
# 用了哪一個概念逐年記下來（網頁與 Markdown 列出）；都沒有的那一類那年就是空的，不硬湊。
BRK_CONCEPTS = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "Cash"],
    "tbills": ["ShortTermInvestments", "OtherShortTermInvestments"],
    "bonds": ["AvailableForSaleSecuritiesDebtSecurities", "MarketableSecuritiesFixedMaturities", "DebtSecuritiesAvailableForSaleExcludingAccruedInterest", "HeldToMaturitySecurities"],
    "stocks": ["EquitySecuritiesFvNi", "MarketableSecuritiesEquitySecurities", "AvailableForSaleSecuritiesEquitySecurities"],
    "assets": ["Assets"],
}
BRK_LABELS = dict(cash="現金及約當現金", tbills="短期美國國庫券（短期投資）", bonds="固定到期證券（債券）", stocks="權益證券（股票）", assets="總資產")


def reduce_facts(body):
    d = json.loads(body)
    g = (d.get("facts") or {}).get("us-gaap") or {}
    # 2026-11-26 實檔：只留候選概念會讓之後改候選要重抓 → 改成所有概念都留「年底、10-K、USD」的值（檔案仍小）
    keep = {}
    for c in sorted(g):
        rows = [dict(end=x.get("end"), val=x.get("val"), form=x.get("form"), fy=x.get("fy"), fp=x.get("fp"), filed=x.get("filed"))
                for x in ((g[c].get("units") or {}).get("USD") or []) if str(x.get("end") or "").endswith("-12-31") and str(x.get("form") or "").startswith("10-K")]
        if rows:
            keep[c] = rows
    return dict(cik=str(int(d.get("cik") or 0)), entityName=d.get("entityName") or "", concepts_all=sorted(g), facts=keep)


def brk_alloc(raw=RAW):
    """→ dict(years=[dict(year, cash, tbills, bonds, stocks, assets, used={類: 概念}, cash_pct, bond_pct, stock_pct, cover)], used, missing, note) 或 None。"""
    p = pathlib.Path(raw) / f"companyfacts_CIK{BRK_CIK}.json"
    if not p.exists():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    F = d.get("facts") or {}
    val = {}
    for b, cs in BRK_CONCEPTS.items():
        for c in cs:
            for x in F.get(c) or []:
                e = str(x.get("end") or "")
                if not (e.endswith("-12-31") and str(x.get("form") or "").startswith("10-K")) or x.get("val") is None:
                    continue
                y = int(e[:4])
                cur = val.setdefault(b, {}).get(y)
                rank = (cs.index(c), str(x.get("filed") or ""))      # 候選概念的順序優先，同一概念取最早申報
                if cur is None or rank < cur[0]:
                    val[b][y] = (rank, float(x["val"]), c)
    years = sorted({y for b in val for y in val[b]})
    out = []
    for y in years:
        r = dict(year=y, used={})
        for b in BRK_CONCEPTS:
            v = (val.get(b) or {}).get(y)
            r[b] = v[1] if v else None
            if v:
                r["used"][b] = v[2]
        parts = [r["cash"], r["tbills"], r["bonds"], r["stocks"]]
        if r["cash"] is not None and r["stocks"] is not None:
            ct = (r["cash"] or 0) + (r["tbills"] or 0)
            tot = ct + (r["bonds"] or 0) + r["stocks"]
            r.update(cash_pct=ct / tot, bond_pct=(r["bonds"] or 0) / tot, stock_pct=r["stocks"] / tot, total3=tot,
                     cover=(tot / r["assets"]) if r["assets"] else None, partial=[b for b in ("tbills", "bonds") if r[b] is None])
        else:
            r.update(cash_pct=None, bond_pct=None, stock_pct=None, total3=sum(x for x in parts if x is not None) or None, cover=None,
                     partial=[b for b in ("cash", "tbills", "bonds", "stocks") if r[b] is None])
        out.append(r)
    used = {b: sorted({r["used"][b] for r in out if b in r["used"]}) for b in BRK_CONCEPTS}
    have = {b: [r["year"] for r in out if r[b] is not None] for b in BRK_CONCEPTS}
    no_tb = not used["tbills"]
    return dict(entity=d.get("entityName"), years=out, used=used, have=have, labels=BRK_LABELS, candidates=BRK_CONCEPTS,
                missing=[b for b in BRK_CONCEPTS if not used[b]], no_tbills=no_tb,
                cash_label="現金（不含國庫券）" if no_tb else "現金＋國庫券",
                warn=("國庫券沒有標準 us-gaap 概念：波克夏在 10-K 用自訂概念列「Short-term investments in U.S. Treasury Bills」，SEC 的 companyfacts 不收自訂概念，"
                      "所以這裡的現金比重**不含國庫券、會嚴重低估**（近年波克夏的國庫券遠大於現金）；要補只能讀 10-K 原文，這版沒做。") if no_tb else "",
                note="資料：SEC XBRL companyfacts（只有標準 us-gaap 概念；公司自訂的概念與分部門的數字不在裡面）。每年取年底、10-K、最早申報的那一份。"
                     "現金＋國庫券／債券／股票三者合計當分母；三者不含子公司（鐵路、能源）的營運資產，也不含權益法投資（例 Kraft Heinz、Occidental）。")


# ── 報告 ──
def report(log=print):
    keep = {}
    site = I.analyze(write=False, log=lambda *a: None, keep=keep)
    cl = I.CLASSIFIER
    groups = groups_from_stock(keep["stock"].values())
    s = stats(cl, groups)
    log(f"[sic] 13F 發行人 {s['groups']:,} 組；名稱比得到 {s['matched']:,} 組（占合計市值 {100 * s['matched_value']:.1f}%）、有 SIC {100 * s['sic_value']:.1f}%；"
        f"對到兩家以上不用 {s['ambiguous']} 組；submissions 快取 {s['n_subs']:,} 家")
    rows = []
    for i in site["institutions"]:
        for y in i["years"]:
            src = collections.Counter()
            st = keep["stock"][(i["key"], y["year"])]
            eq = sum(v["value"] for v in st.values()) or 1.0
            for k, v in st.items():
                src[cl.source(v["name"], v.get("cls", ""), v.get("cusip") or k)[1]] += v["value"] / eq
            unc = next((x["weight"] for x in y["sectors"] if x["sector"] == "未分類"), 0.0)
            rows.append((i["label"], y["year"], unc, src))
    for lab, y, unc, src in rows:
        log(f"{lab:<20} {y}  未分類 {100 * unc:5.1f}%  " + "  ".join(f"{k} {100 * v:.0f}%" for k, v in sorted(src.items())))
    bad = [(lab, y, unc) for lab, y, unc, _ in rows if y >= 2010 and unc > 0.10]
    log(f"[sic] 2010 年以後未分類 > 10% 的機構年：{len(bad)} 個" + ("：" + "、".join(f"{a} {y} {100 * u:.0f}%" for a, y, u in bad) if bad else ""))
    return rows


# ── 封閉自我測試 ──
def selftest(check=None):
    import tempfile
    ok = [True]

    def chk(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg)
        ok[0] &= bool(cond)
    check = check or chk
    check(norm("INTL BUSINESS MACHS") == norm("International Business Machines Corp") and norm("TEXAS INSTRS INC") == norm("Texas Instruments Inc")
          and norm("BANK AMER CORP") == norm("Bank of America Corp") and norm("PROCTER & GAMBLE CO") == norm("Procter and Gamble Co")
          and norm("ALPHABET INC CL A") == norm("Alphabet Inc.") and norm("BERKSHIRE HATHAWAY INC DEL") == norm("Berkshire Hathaway Inc")
          and norm("TAIWAN SEMICONDUCTOR MFG LTD SPONSORED ADR") == norm("Taiwan Semiconductor Manufacturing Co Ltd")
          and norm("WELLS FARGO & CO NEW") == norm("WELLS FARGO & COMPANY/MN") and norm("E M C CORP MASS NOTE 1.750% 12") == norm("EMC CORP")
          and norm("UNITED STATES STL CORP NEW") == norm("United States Steel Corp") and norm("PROGRESSIVE CORP OHIO") != "" and norm("VERTEX PHARMACEUTICALS INC") == norm("VERTEX PHARMACEUTICALS INC / MA"),
          "名稱正規化：CUSIP 標準縮寫（INTL／MACHS／INSTRS／AMER／MFG）、& 與 AND、股別、DEL、ADR")
    check(norm("APPLE INC") != norm("APPLIED MATLS INC") and norm("META PLATFORMS INC") != norm("META MATERIALS INC"), "正規化不會把不同公司併成一個（不做模糊比對）")
    check(sic_sector("3674")[0] == "科技" and sic_sector(3571)[0] == "科技" and sic_sector("7372")[0] == "科技" and sic_sector("6324")[0] == "醫療"
          and sic_sector("6798")[0] == "房地產" and sic_sector("6331")[0] == "金融" and sic_sector("2834")[0] == "醫療" and sic_sector("5331")[0] == "必需消費"
          and sic_sector("3711")[0] == "非必需消費" and sic_sector("4922")[0] == "能源" and sic_sector("4911")[0] == "公用事業" and sic_sector("1311")[0] == "能源"
          and sic_sector("3021")[0] == "非必需消費" and sic_sector("3841")[0] == "醫療" and sic_sector("3600")[0] == "工業" and sic_sector("")[0] is None
          and sic_sector("9995")[0] is None, "SIC 對照：半導體、電腦、軟體、健保、REIT、保險、藥品、綜合零售、汽車、管線、電力、鞋、醫材、電機；空白與 9995 不分")
    check(all(s in SECTORS for _, _, s, _ in SIC_RULES) and all(v[0] in SECTORS and v[1] for v in OVERRIDES.values()), "對照表與覆寫表的產業都在清單裡、覆寫每筆有理由")
    with tempfile.TemporaryDirectory() as td:
        raw = pathlib.Path(td)
        tick = {"0": dict(cik_str=320193, ticker="AAPL", title="Apple Inc."), "1": dict(cik_str=1652044, ticker="GOOGL", title="Alphabet Inc."),
                "2": dict(cik_str=1652044, ticker="GOOG", title="Alphabet Inc."), "3": dict(cik_str=310158, ticker="MRK", title="Merck & Co., Inc."),
                "4": dict(cik_str=1, ticker="XA", title="Twin Name Corp"), "5": dict(cik_str=2, ticker="XB", title="TWIN NAME INC"),
                "6": dict(cik_str=310764, ticker="SYK", title="Stryker Corp"), "7": dict(cik_str=1000, ticker="NEWN", title="New Name Holdings Inc")}
        subs = {"320193": ("APPLE INC", "3571", []), "1652044": ("Alphabet Inc.", "7370", []), "310764": ("STRYKER CORP", "3841", []),
                "1000": ("New Name Holdings Inc", "2060", [dict(name="OLD SNACKS CORP", **{"from": "2001-01-01", "to": "2015-06-30"})])}
        # 假的 Fetcher：只回假資料、記下網址
        calls = []

        class FakeF:
            n = 0

            def get(self, url):
                calls.append(url)
                FakeF.n += 1
                self.n = FakeF.n
                if url == TICKERS_URL:
                    return json.dumps(tick).encode()
                m = re.search(r"CIK(\d{10})\.json$", url)
                if "companyfacts" in url:
                    return json.dumps(_fake_facts()).encode()
                if m and str(int(m.group(1))) in subs:
                    nm, sic, fn = subs[str(int(m.group(1)))]
                    return json.dumps(dict(cik=m.group(1), name=nm, sic=sic, sicDescription="x", tickers=[], formerNames=fn,
                                           filings=dict(recent=dict(form=["10-K"] * 500)))).encode()
                return None
        S = lambda name, v: dict(name=name, cls="", value=v, shares=1.0, cusip="")   # noqa: E731
        stocks = [{"03783310": S("APPLE INC", 100.0), "02079K30": S("ALPHABET INC CL A", 80.0), "86321810": S("STRYKER CORP", 30.0),
                   "58933Y10": S("MERCK & CO INC", 20.0), "90000010": S("TWIN NAME CO", 10.0), "88888810": S("OLD SNACKS CORP", 5.0), "55555510": S("NEW NAME HLDGS INC", 3.0),
                   "77777710": S("ZZZ DEFUNCT CO", 4.0), "46428710": S("ISHARES TR", 50.0)},
                  {"86321810": S("STRYKER CORPORATION", 35.0), "02079K30": S("GOOGLE INC CL A", 60.0)}]
        groups = groups_from_stock(stocks)
        check(set(groups["86321810"[:6]]["names"]) == {"STRYKER CORP", "STRYKER CORPORATION"} and abs(groups["863218"]["value"] - 65) < 1e-9,
              "CUSIP6 分組：同發行人不同年份的名稱寫法併在一起、市值合計")
        P = plan(groups, raw, log=lambda *a: None)
        check(P["tickers"] == 1 and P["facts"] == 1 and P["submissions"] == MAX_FETCH, f"--plan：還沒抓 company_tickers 時列上限 {P}")
        st = refresh(groups, raw, fetcher=FakeF(), log=lambda *a: None)
        check(calls[0] == TICKERS_URL and calls[-1] == FACTS_URL and all(u.startswith(("https://www.sec.gov/", "https://data.sec.gov/")) for u in calls),
              "抓取順序：company_tickers → submissions → companyfacts，只連 SEC")
        got = [c for c in calls if "submissions" in c]
        check([re.search(r"CIK(\d+)", u).group(1).lstrip("0") for u in got] == ["1652044", "320193", "310764", "310158", "1000"],
              f"submissions 依 13F 合計市值由大到小抓、只抓名稱比得到的（同名兩家的不抓、下市公司不在 company_tickers）{got}")
        s0 = json.loads(_sub_path(raw, "320193").read_text())
        check(set(s0) == {"cik", "name", "sic", "sicDescription", "tickers", "exchanges", "formerNames", "entityType"} and "filings" not in s0,
              "submissions 只留 SIC 相關欄位")
        n0 = len(calls)
        refresh(groups, raw, fetcher=FakeF(), log=lambda *a: None)
        check(len(calls) - n0 == 3, f"已抓的 submissions 不重抓（第二次只抓 company_tickers、上次 404 的 Merck、companyfacts：{len(calls) - n0} 次）")
        cl = Classifier(groups, raw)
        check(cl.hit["863218"]["cik"] == "310764" and cl.sector("STRYKER CORPORATION", "", "863218109") == "醫療", "Stryker：名稱對到 → SIC 3841 → 醫療")
        check(cl.sector("GOOGLE INC CL A", "", "02079K305") == "通訊與網路媒體" and cl.source("ALPHABET INC CL A", "", "02079K305")[1] == "override",
              "Alphabet：同 CUSIP6 的舊名稱 GOOGLE INC 也互通；覆寫表 7370 → 通訊與網路媒體")
        check("900000" not in cl.hit and cl.source("TWIN NAME CO", "", "900000101")[1] in ("keyword", "none"), "名稱鍵對到兩家公司：不用（走舊關鍵字或未分類）")
        check(cl.hit.get("888888", {}).get("how") == "舊名稱" and cl.sector("OLD SNACKS CORP", "", "888888101") == "必需消費", "formerNames：舊名稱對到已抓的公司（SIC 2060 → 必需消費）")
        check(cl.sector("ZZZ DEFUNCT CO", "", "777777101") == "未分類" and cl.sector("ISHARES TR", "", "464287101") == "ETF／基金", "下市公司對不到 → 未分類；ETF 走關鍵字")
        check(cl.source("MERCK & CO INC", "", "58933Y105")[1] == "keyword", "比得到名稱但沒有 SIC 快取（例：抓取上限）：走舊關鍵字")
        check(st["submissions"] == 4 and st["missing"] == 1 and json.loads((raw / "fetch_status.json").read_text())["ok"], "抓取統計：Merck 回 404 記成缺")
        A = brk_alloc(raw)
        y = {r["year"]: r for r in A["years"]}
        check(A["used"]["cash"] == ["CashAndCashEquivalentsAtCarryingValue"] and A["used"]["stocks"] == ["AvailableForSaleSecuritiesEquitySecurities", "EquitySecuritiesFvNi"]
              and abs(y[2020]["cash_pct"] - (40 + 100) / (40 + 100 + 20 + 280)) < 1e-12 and y[2020]["bonds"] == 20 and y[2009]["tbills"] is None and "tbills" in y[2009]["partial"],
              "companyfacts：年底 10-K、候選概念依序、同年取最早申報（不用重編的比較數）、缺的類別標明")
        check(y[2020]["used"]["stocks"] == "EquitySecuritiesFvNi" and y[2016]["used"]["stocks"] == "AvailableForSaleSecuritiesEquitySecurities" and 2008 not in y,
              "2018 年會計準則換概念（AFS 權益證券 → FV-NI）：兩個都接得上；只有季報的年份不收")
        # 第二輪：EDGAR 公司搜尋（假 atom）
        atom = lambda *cs: ("<?xml version='1.0'?><feed xmlns='http://www.w3.org/2005/Atom'>" + "".join(   # noqa: E731
            f"<entry><content type='text/xml'><company-info><cik>{c}</cik><conformed-name>{n}</conformed-name><assigned-sic>{sc}</assigned-sic>"
            + (f"<formerly-names>{''.join(f'<names><name>{x}</name></names>' for x in fm)}</formerly-names>" if fm else "") + "</company-info></content></entry>"
            for c, n, sc, fm in cs) + "</feed>").encode()
        A = {"BURLINGTON NORTHERN": atom(("0000934612", "BURLINGTON NORTHERN SANTA FE CORP", "4011", []), ("0000934613", "BURLINGTON NORTHERN SANTA FE, LLC", "4011", [])),
             "ACME WIDGETS": atom(("0000000011", "ACME WIDGETS INC", "3490", []), ("0000000012", "ACME WIDGETS CORP", "5961", [])),
             "FIRST UNION": atom(("0000036995", "WACHOVIA CORP", "6021", ["FIRST UNION CORP"]))}
        sq = []

        class FakeS:
            n = 0

            def get(self, url):
                import urllib.parse
                FakeS.n += 1
                self.n = FakeS.n
                q = urllib.parse.unquote(re.search(r"company=([^&]*)", url).group(1))
                sq.append(url)
                return A.get(q, b"<feed></feed>")
        g2 = groups_from_stock([{"12189T10": S("BURLINGTON NORTHN SANTA FE CORP", 500.0), "00000110": S("ACME WIDGETS CO", 400.0),
                                 "33735810": S("FIRST UNION CORP", 300.0), "77777710": S("ZZZ DEFUNCT CO", 4.0), "46428799": S("ISHARES TR", 900.0)}])
        cl0 = Classifier(g2, raw)
        todo, ranked = search_queue(g2, cl0, raw)
        check(ranked == ["BURLINGTON NORTHERN", "ACME WIDGETS", "FIRST UNION", "ZZZ DEFUNCT"], f"第二輪查詢：只查還是未分類的、依市值排序、縮寫展開（NORTHN→NORTHERN）、ETF 不查 {ranked}")
        st2 = refresh_search(g2, raw, fetcher=FakeS(), log=lambda *a: None)
        check(st2["search_requests"] == 4 and all(u.startswith("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&company=") for u in sq), "第二輪只連 SEC 公司搜尋")
        cl2 = Classifier(g2, raw)
        check(cl2.sector("BURLINGTON NORTHN SANTA FE CORP", "", "12189T104") == "工業" and cl2.hit["12189T"]["how"] == "公司搜尋",
              "下市公司（Burlington Northern）：公司搜尋名稱精確相同（同名同 SIC 兩筆照收）→ SIC 4011 → 工業")
        check(cl2.sector("ACME WIDGETS CO", "", "000001101") == "未分類", "同名不同 SIC：不採用")
        check(cl2.sector("FIRST UNION CORP", "", "337358105") == "金融", "formerly 名稱也算（Wachovia 舊名 First Union → 6021 → 金融）")
        n1 = FakeS.n
        refresh_search(g2, raw, fetcher=FakeS(), log=lambda *a: None)
        check(FakeS.n == n1, f"已查過的查詢字不重查（第二次 {FakeS.n - n1} 次）")

        class Ref:
            n = 0

            def get(self, url):
                raise I.Refused("SEC 回 403")
        try:
            refresh_search(groups_from_stock([{"99999910": S("NEW DEFUNCT CO", 1.0)}]), raw, fetcher=Ref(), log=lambda *a: None)
            check(False, "公司搜尋被拒要停下")
        except I.Refused:
            check(True, "公司搜尋 403／429 → Refused（整個停下）")
        check(parse_atom(A["FIRST UNION"]) == [dict(cik="36995", name="WACHOVIA CORP", sic="6021", formerly=["FIRST UNION CORP"])], "atom 解析：CIK、conformed-name、assigned-sic、formerly")
    if check is chk:
        print("selftest:", "OK" if ok[0] else "FAILED")
    return 0 if ok[0] else 1


def _fake_facts():
    R = lambda end, val, form="10-K", filed="2021-02-27", fy=2020: dict(end=end, val=val, form=form, fy=fy, fp="FY", filed=filed, accn="x")   # noqa: E731
    return dict(cik=1067983, entityName="BERKSHIRE HATHAWAY INC", facts={"us-gaap": {
        "CashAndCashEquivalentsAtCarryingValue": dict(units=dict(USD=[R("2020-12-31", 40), R("2020-12-31", 41, filed="2022-02-26", fy=2021), R("2016-12-31", 30),
                                                                      R("2009-12-31", 25), R("2008-09-30", 9, form="10-Q")])),
        "ShortTermInvestments": dict(units=dict(USD=[R("2020-12-31", 100), R("2016-12-31", 50)])),
        "AvailableForSaleSecuritiesDebtSecurities": dict(units=dict(USD=[R("2020-12-31", 20), R("2016-12-31", 25), R("2009-12-31", 30)])),
        "EquitySecuritiesFvNi": dict(units=dict(USD=[R("2020-12-31", 280)])),
        "AvailableForSaleSecuritiesEquitySecurities": dict(units=dict(USD=[R("2016-12-31", 120), R("2009-12-31", 60)])),
        "Assets": dict(units=dict(USD=[R("2020-12-31", 900), R("2016-12-31", 600), R("2009-12-31", 300)])),
        "Revenues": dict(units=dict(USD=[R("2020-12-31", 1)]))}})


def main(argv=None):
    ap = argparse.ArgumentParser(description="13F 產業分類用的 SEC SIC 代碼與波克夏資產配置")
    ap.add_argument("--plan", action="store_true", help="事前估請求數（不連網）")
    ap.add_argument("--refresh", action="store_true", help="連 SEC 抓 company_tickers、submissions（SIC）、波克夏 companyfacts")
    ap.add_argument("--report", action="store_true", help="各機構各年未分類比例（不連網）")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--facts", action="store_true", help="配 --refresh：只重抓波克夏 companyfacts（1 次請求）")
    ap.add_argument("--delisted", action="store_true", help="第二輪：名稱比不到的（多半已下市）發行人用 EDGAR 公司搜尋找 SIC（配 --plan 或 --refresh）")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.report:
        report()
        return 0
    keep = {}
    I.analyze(write=False, log=lambda *x: None, keep=keep)
    groups = groups_from_stock(keep["stock"].values())
    recent = groups_from_stock(v for (k, y), v in sorted(keep["stock"].items()) if y >= SEARCH_FROM)
    if a.delisted and (a.plan or not a.refresh):
        cl = Classifier(groups)
        todo, ranked = search_queue(recent, cl, limit=a.limit or SEARCH_MAX)
        print(f"[sic] 第二輪預估：還是未分類、名稱比不到的發行人 → {len(ranked):,} 個查詢字（上限 {a.limit or SEARCH_MAX:,}，依 {SEARCH_FROM} 年以後 13F 市值排序），"
              f"已快取 {len(ranked) - len(todo):,}、要查 {len(todo):,} 次；每 {GAP} 秒 1 次約 {len(todo) * GAP / 60:.1f} 分鐘以上")
        return 0
    if a.plan or not a.refresh:
        plan(groups)
        return 0
    try:
        if a.facts:
            if not I.contact():
                raise RuntimeError(f"沒有聯絡方式（環境變數 {I.CONTACT_ENV} 或 data/inst13f/contact.txt）：依規定停下，不抓")
            b = I.Fetcher(gap=GAP).get(FACTS_URL)
            if b is None:
                raise RuntimeError("companyfacts 回 404")
            I._atomic(RAW / f"companyfacts_CIK{BRK_CIK}.json", json.dumps(reduce_facts(b), ensure_ascii=False, sort_keys=True))
            print("[sic] companyfacts 已更新（1 次請求）")
        elif a.delisted:
            refresh_search(recent, limit=a.limit or SEARCH_MAX, groups=groups)
        else:
            refresh(groups, limit=a.limit or MAX_FETCH)
    except I.Refused as e:
        print(f"[sic] 停下：{e}")
        I._atomic(RAW / "fetch_status.json", I.scrub(json.dumps(dict(at=time.strftime("%Y-%m-%dT%H:%M:%S"), ok=False, refused=str(e)), ensure_ascii=False)))
        return 4
    except RuntimeError as e:
        print(f"[sic] 停下：{I.scrub(str(e))}")
        return 4
    leaks = I.leak_check(roots=[RAW])
    if leaks:
        print(f"[sic] 錯誤：聯絡信箱出現在這些檔案：{leaks}")
        return 5
    print("[sic] 下一步：python3 -m gfd.inst13f（重算 13F 與機構檔案，產業改用 SIC）")
    return 0


if __name__ == "__main__":
    from gfd import sic as _self      # 交給模組本尊執行，避免 __main__ 與 gfd.sic 兩份全域狀態（見 inst13f.py 檔尾說明）
    sys.exit(_self.main())
