"""數字稽核的共用部分（2026-11-26，規格 K）：一筆檢查的紀錄格式、事前寫死的容許誤差、比對函式。

容許誤差（事前寫死，不因為結果而調整）：
  exact   整數、檔數、名稱、日期、標籤：完全相等
  money   金額加總（未四捨五入）：相對差 ≤ 1e-9
  usd0    網站存成整數美元的金額：|差| ≤ 0.5 美元（四捨五入到整數後相同）＋相對 1e-9 的浮點餘裕
  frac    比重（1＝100%）：|差| ≤ 0.005 個百分點；網站存的位數比這粗時（例如四捨五入到 0.1 個百分點），
          |差| ≤ 半個顯示單位（＝重算值四捨五入到網站的位數後相同），這是「配合顯示位數」
  pct     百分比（100＝100%）：同 frac，單位是個百分點
  num     其他四捨五入過的數字（相關係數、z 分數、天數比）：|差| ≤ 半個顯示單位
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
    return tol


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
    if tol == "money":
        return d <= 1e-9 * max(abs(p), abs(c)) or d <= 1e-6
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
