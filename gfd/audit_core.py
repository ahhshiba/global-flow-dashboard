"""數字稽核的共用部分（2026-11-26，規格 K）：一筆檢查的紀錄格式、事前寫死的容許誤差、比對函式。

容許誤差（事前寫死，不因為結果而調整）：
  exact   整數、檔數、名稱、日期、標籤：完全相等
  money   金額加總（未四捨五入）：相對差 ≤ 1e-9
  usd0    網站存成整數美元的金額：|差| ≤ 0.5 美元（四捨五入到整數後相同）＋相對 1e-9 的浮點餘裕
  frac    比重（1＝100%）：|差| ≤ 0.005 個百分點；網站存的位數比這粗時（例如四捨五入到 0.1 個百分點），
          |差| ≤ 半個顯示單位（＝重算值四捨五入到網站的位數後相同），這是「配合顯示位數」
  pct     百分比（100＝100%）：同 frac，單位是個百分點
  num     其他四捨五入過的數字（相關係數、z 分數、天數比）：|差| ≤ 半個顯示單位
  copy    原始檔照抄的數值（OFR 的比率、聯準會 CSV 的十億美元值）：相對差 ≤ 1e-9（和 money 同一條，只是名稱不同）
  rel1    兩個獨立來源互相對帳（波克夏債券附註合計 vs 資產負債表固定到期證券）：|頁面÷重算 − 1| ≤ 1%；
          超過 1% 而網站已寫明原因的記「已揭露的差異」，沒寫原因的記不符
  句子裡的數字（規則產生的「看到什麼」）：照句子裡印出來的位數，|差| ≤ 半個顯示單位（num）；最高／最低／變化最大的那一期，
          只要句子點名的那一期的值和真正的最大（最小）值在半個顯示單位內就算對（並列不算錯）
（2026-11-27 加 copy、rel1 與句子規則：五大市場、波克夏債券附註、對沖基金業整體三類稽核用；先寫死再跑）
（2026-11-28 加 corr、ends、mcp、mcpct、mcint：推論分頁兩類稽核（infer、infertest）用；先寫死、先 commit，再跑）
  corr    相關係數、rank IC、平均 IC、AR(1) 係數這類未四捨五入的統計量：|差| ≤ 1e-9
  ends    兩端各自已四捨五入到 nd 位的值相減（例：CFTC 網站檔的週資料存到 0.01）vs 從原始檔重算的未四捨五入差：|差| ≤ 10^−nd（兩端各半個顯示單位）
  mcp     隨機模擬的 p 值（0～1），稽核用「不同種子、同樣次數 n」獨立重做（n 由 nd 參數帶入）：
          |差| ≤ 4 × √(2 p̄(1−p̄)/n) ＋ 2/(n+1)，p̄＝兩個值的平均（兩個獨立估計之差的二項標準誤 × 4，再加兩個 +1 校正的餘裕）
  mcpct   隨機模擬的百分位（0～100）：|差| ≤ 100 × (4 × √(2 q̄(1−q̄)/n) ＋ 2/n)，q̄＝兩個值的平均 ÷ 100
  mcint   隨機模擬分布的整數分位數（例：隨機對照「原始 p ≤ 0.10 的組數」的第 95 百分位）：|差| ≤ 1
  這三種 mc 誤差只用在「用不同種子獨立重做」的比較；用登記種子重現的一律 exact／corr，通過時說明欄寫「逐位元重現」或「統計一致」。
只用標準庫。
"""
import math

PASS, FAIL, UNVER, DISC, REVIEW = "pass", "fail", "unverifiable", "disclosed", "review"
RESULT_ZH = {PASS: "通過", FAIL: "不符", UNVER: "無法驗證", DISC: "已揭露的差異", REVIEW: "待人工核對"}
PP = 0.005                       # 個百分點
EPS = 1e-12


def tol_text(tol, nd=None):
    if tol == "exact":
        return "完全相等"
    if tol == "money":
        return "相對差≤1e-9"
    if tol == "usd0":
        return "整數美元相同（|差|≤0.5）"
    if tol in ("frac", "pct"):
        half = 0.5 * 10 ** -nd * (100 if tol == "frac" else 1) if nd is not None else 0
        lim = max(PP, half)
        return f"|差|≤{lim:g}pp" + ("（半個顯示單位）" if half > PP else "")
    if tol == "num":
        return f"|差|≤{0.5 * 10 ** -nd:g}（半個顯示單位）"
    if tol == "cover":
        return "|加總÷封面−1|≤0.5%"
    if tol == "copy":
        return "原值照抄（相對差≤1e-9）"
    if tol == "rel1":
        return "|頁面÷重算−1|≤1%"
    if tol == "corr":
        return "|差|≤1e-9"
    if tol == "ends":
        return f"|差|≤{10 ** -nd:g}（兩端各半個顯示單位）"
    if tol == "mcp":
        return f"蒙地卡羅誤差帶（p，獨立重做 {nd} 次：4×√(2p̄(1−p̄)/n)＋2/(n+1)）"
    if tol == "mcpct":
        return f"蒙地卡羅誤差帶（百分位，獨立重做 {nd} 次：100×(4×√(2q̄(1−q̄)/n)＋2/n)）"
    if tol == "mcint":
        return "蒙地卡羅誤差帶（整數分位數，|差|≤1）"
    return tol


def mc_limit(page, calc, tol, n):
    """mcp／mcpct 的允許差（事前寫死的公式；見檔頭）。"""
    if tol == "mcp":
        pb = min(1.0, max(0.0, (float(page) + float(calc)) / 2))
        return 4 * math.sqrt(2 * pb * (1 - pb) / n) + 2 / (n + 1)
    if tol == "mcpct":
        qb = min(1.0, max(0.0, (float(page) + float(calc)) / 200))
        return 100 * (4 * math.sqrt(2 * qb * (1 - qb) / n) + 2 / n)
    if tol == "mcint":
        return 1.0
    raise ValueError(tol)


def _close(page, calc, tol, nd):
    if tol == "exact":
        return page == calc
    if page is None or calc is None:
        return page is None and calc is None
    try:
        p, c = float(page), float(calc)
    except (TypeError, ValueError):
        return False
    if not (math.isfinite(p) and math.isfinite(c)):
        return False
    d = abs(p - c)
    if tol in ("money", "copy"):
        return d <= 1e-9 * max(abs(p), abs(c)) or d <= 1e-6
    if tol == "rel1":
        return (abs(p / c - 1) <= 0.01 + 1e-12) if c else p == 0
    if tol == "usd0":
        return d <= 0.5 + 1e-9 * max(abs(p), abs(c))
    if tol == "frac":
        lim = max(PP / 100, 0.5 * 10 ** -nd if nd is not None else 0)
        return d <= lim + EPS
    if tol == "pct":
        lim = max(PP, 0.5 * 10 ** -nd if nd is not None else 0)
        return d <= lim + 1e-9
    if tol == "num":
        return d <= 0.5 * 10 ** -nd + 1e-9
    if tol == "cover":
        return d <= 0.005 + 1e-12
    if tol == "corr":
        return d <= 1e-9
    if tol == "ends":
        return d <= 10 ** -nd + 1e-9
    if tol in ("mcp", "mcpct", "mcint"):
        return d <= mc_limit(p, c, tol, nd) + 1e-12
    raise ValueError(tol)


def _diff(page, calc):
    try:
        return float(page) - float(calc)
    except (TypeError, ValueError):
        return None


class Book:
    """所有檢查的帳本。每筆：id、類別、分頁、機構／標的、期間、項目、頁面值、重算值、差、容許誤差、結果、來源、說明。"""

    def __init__(self):
        self.rows = []
        self._ids = {}

    def _id(self, cat):
        self._ids[cat] = self._ids.get(cat, 0) + 1
        return f"{cat}-{self._ids[cat]:05d}"

    def check(self, cat, item, page, calc, tol="exact", nd=None, subject="", period="", source="", note="", tab="profiles",
              inst=None, disclosed=False):
        ok = _close(page, calc, tol, nd)
        res = PASS if ok else (DISC if disclosed else FAIL)
        r = dict(id=self._id(cat), cat=cat, tab=tab, inst=inst, subject=subject, period=str(period), item=item, page=_j(page), calc=_j(calc),
                 diff=_diff(page, calc) if tol != "exact" else None, tol=tol_text(tol, nd), result=res, source=source, note=note)
        self.rows.append(r)
        return ok

    def unverifiable(self, cat, item, page, why, subject="", period="", source="", tab="profiles", inst=None, calc=None):
        self.rows.append(dict(id=self._id(cat), cat=cat, tab=tab, inst=inst, subject=subject, period=str(period), item=item, page=_j(page),
                              calc=_j(calc), diff=None, tol="", result=UNVER, source=source, note=why))

    def passed(self, cat, item, page, calc, subject="", period="", source="", note="", tab="profiles", inst=None, tol="規則判定"):
        """沒有數值比較的判定（例：設定表格式正確）。"""
        self.rows.append(dict(id=self._id(cat), cat=cat, tab=tab, inst=inst, subject=subject, period=str(period), item=item, page=_j(page),
                              calc=_j(calc), diff=None, tol=tol, result=PASS, source=source, note=note))

    def review(self, cat, item, page, calc, subject="", period="", source="", note="", tab="profiles", inst=None, tol="規則判定"):
        """待人工核對：規則找不到證據、但也不能判定是錯（例：敘述裡有原文摘錄沒有的數字）。"""
        self.rows.append(dict(id=self._id(cat), cat=cat, tab=tab, inst=inst, subject=subject, period=str(period), item=item, page=_j(page),
                              calc=_j(calc), diff=None, tol=tol, result=REVIEW, source=source, note=note))

    def failed(self, cat, item, page, calc, subject="", period="", source="", note="", tab="profiles", inst=None, tol="規則判定"):
        self.rows.append(dict(id=self._id(cat), cat=cat, tab=tab, inst=inst, subject=subject, period=str(period), item=item, page=_j(page),
                              calc=_j(calc), diff=None, tol=tol, result=FAIL, source=source, note=note))


def _j(v):
    """紀錄裡的值：數字照存，其他轉成短字串（清單、dict 轉成文字）。"""
    if v is None or isinstance(v, (bool, int, float, str)):
        if isinstance(v, float) and not math.isfinite(v):
            return str(v)
        return v
    s = str(v)
    return s if len(s) <= 300 else s[:297] + "…"
