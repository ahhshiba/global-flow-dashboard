"""綜合機率往氣候基準收縮（2026-11-10，方法升級第四期；[shrink].mode = "off" | "adaptive"）。

為什麼：歷史重播裡現行的綜合機率連「照歷史頻率猜」（氣候基準）都略輸（RPSS 2005–15 −0.027、2016+ −0.010）；
第二期驗收者的對照組「把氣候基準當第四面」比現行好。這個方向是看過結果才想到的，所以方法與開啟準則事前寫死（README、gfd/replay.py 的 decide_shrink），
之後才跑重播；看到結果後不得再改。

方法（唯一的主要 variant）：cp' = (1−w)·cp + w·clim。cp＝現行綜合機率（有機率的面等權平均）；clim＝climate_probs（起算月以前已知結果的
h 個月報酬，用這一列的持平帶分三類的頻率，時點資料）。
w 不手調：每個起算月 t、每個期間 h 各自估——用「t 以前已經到期結算」的歷史列（到期月 due ≤ t；due＝起算月＋h＋lag，月均價序列 lag＝1），
在格點 0、0.05、…、1 上取平均 RPS 最小的 w（併列取較大的 w）；這些列的起算月少於 36 個 → w＝0.5。
判斷照舊用 40% 規則（套在 cp' 上）；80% 區間不動。

歷史來源：歷史重播 base 的列（data/replay/base/rows.json.gz：收縮前綜合機率、氣候機率、實際分類）＋正式帳本已結算的列（同一個 id 用帳本的）。
列裡沒有記氣候機率（2026-11-10 以前的重播或帳本列）時，用 climate_probs 重算（只用那一列起算月以前的資料，仍是時點資料）。
缺檔 → 只有帳本的列（通常不到 36 個月 → w＝0.5），呼叫端記警告，不讓建批失敗。

用法：python3 -m gfd.shrink --selftest
"""
import bisect
import gzip
import json
import pathlib

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
HIST_FILE = ROOT / "data" / "replay" / "base" / "rows.json.gz"
GRID = tuple(round(i * 0.05, 2) for i in range(21))
MIN_MONTHS = 36
W_DEFAULT = 0.5
TIE = 1e-12
CLASSES = ("漲", "持平", "跌")
_O = {"跌": (1.0, 1.0), "持平": (0.0, 1.0), "漲": (0.0, 0.0)}      # 實際分類 → 累積 (O跌, O跌＋O持平)


def _trip(r, a, b, c):
    v = (r.get(a), r.get(b), r.get(c))
    return None if any(x is None for x in v) else tuple(float(x) for x in v)


def raw_cp(r):
    """收縮前的綜合機率：有影子欄（sh_cp*0，2026-11-10 起）用它，否則用 cp_*（那時還沒有收縮，cp_* 就是收縮前）。"""
    p = _trip(r, "sh_cpu0", "sh_cpf0", "sh_cpd0")
    if p is not None or r.get("shr_mode") == "adaptive":
        return p
    return _trip(r, "cp_up", "cp_flat", "cp_down")


def clim_of(r):
    return _trip(r, "sh_clu", "sh_clf", "sh_cld")


def item(r, clim=None):
    """一列 → (起算月, 到期月, h, 收縮前綜合機率, 氣候機率, 實際分類)；缺任何一樣 → None。"""
    cp, cl = raw_cp(r), clim_of(r) or clim
    act = r.get("actual_cls")
    if cp is None or cl is None or act not in _O or not r.get("start") or not r.get("due"):
        return None
    return (r["start"], r["due"], int(r["h"]), cp, cl, act)


def mix(cp, clim, w):
    """cp' = (1−w)·cp + w·clim（%、2 位小數；P持平＝100 − P漲 − P跌，和 probs3 相同的寫法）。缺 cp → None；缺 clim → 原樣。"""
    if cp is None:
        return None
    if clim is None:
        return tuple(cp)
    pu = round((1 - w) * cp[0] + w * clim[0] + 0.0, 2)
    pd = round((1 - w) * cp[2] + w * clim[2] + 0.0, 2)
    return pu, round(100 - pu - pd + 0.0, 2), pd


def best_w(cp, cl, O):
    """格點上平均 RPS 最小的 w（併列取較大的）。cp、cl：(n,3) 機率（0～1，順序 漲、持平、跌）；O：(n,2) 累積實際。回 (w, 各格點平均 RPS)。"""
    a1, a2 = cp[:, 2], cp[:, 2] + cp[:, 1]
    b1, b2 = cl[:, 2], cl[:, 2] + cl[:, 1]
    rps = []
    for w in GRID:
        f1 = (1 - w) * a1 + w * b1
        f2 = (1 - w) * a2 + w * b2
        rps.append(float(np.mean(((f1 - O[:, 0]) ** 2 + (f2 - O[:, 1]) ** 2) / 2)))
    m = min(rps)
    return max(w for w, v in zip(GRID, rps) if v <= m + TIE), rps


class History:
    """已結算列的歷史；estimate(t, h) 只用到期月 ≤ t 的列。"""

    def __init__(self, items=(), source=""):
        self.source = source
        self.by_h = {}
        for it in sorted((x for x in items if x), key=lambda x: (x[1], x[0])):
            self.by_h.setdefault(it[2], []).append(it)
        self.due = {h: [x[1] for x in v] for h, v in self.by_h.items()}
        self.arr = {h: (np.array([x[3] for x in v], float) / 100, np.array([x[4] for x in v], float) / 100,
                        np.array([_O[x[5]] for x in v], float)) for h, v in self.by_h.items()}
        self._cache = {}

    def __len__(self):
        return sum(len(v) for v in self.by_h.values())

    def estimate(self, t, h):
        """回 dict(w, months, n, note)。"""
        key = (t, h)
        if key in self._cache:
            return self._cache[key]
        v = self.by_h.get(h) or []
        n = bisect.bisect_right(self.due.get(h) or [], t)          # 到期月 ≤ t（依到期月排序）
        months = len({x[0] for x in v[:n]})
        if months < MIN_MONTHS:
            out = dict(w=W_DEFAULT, months=months, n=n, note=f"已到期的起算月 {months} 個（至少 {MIN_MONTHS}），w 用 {W_DEFAULT}")
        else:
            cp, cl, O = (x[:n] for x in self.arr[h])
            w, _r = best_w(cp, cl, O)
            out = dict(w=w, months=months, n=n, note=f"依 {months} 個已到期起算月、{n} 列估計（格點 0～1、每 0.05）")
        self._cache[key] = out
        return out


def load(path=None, ledger_rows=(), clim_fn=None, log=print):
    """重播 base 的列＋帳本已結算的列（同一個 id 用帳本的）。clim_fn(row) → 氣候機率（列裡沒有記時重算；None＝不重算、那一列不用）。
    回 (History, 警告或 None)。檔案不在或壞掉 → 只有帳本的列，並回警告文字。"""
    path = pathlib.Path(path) if path else HIST_FILE
    rows, warn = [], None
    try:
        rows = json.loads(gzip.decompress(path.read_bytes()))
    except FileNotFoundError:
        warn = f"沒有 {path.name}（{path.parent.name}/），收縮的 w 只能用帳本已結算的列（不足 {MIN_MONTHS} 個月時 w＝{W_DEFAULT}）"
    except (OSError, ValueError) as e:
        warn = f"{path.name} 讀不到（{type(e).__name__}），收縮的 w 只能用帳本已結算的列（不足 {MIN_MONTHS} 個月時 w＝{W_DEFAULT}）"
    led = [r for r in ledger_rows or () if r.get("status") == "已結算"]
    have = {r["id"] for r in led}
    items, nfix = [], 0
    for r in [r for r in rows if r.get("id") not in have] + led:
        if r.get("status") != "已結算":
            continue
        cl = None
        if clim_of(r) is None and clim_fn is not None:
            try:
                cl = clim_fn(r)
                nfix += cl is not None
            except Exception:                                   # noqa: BLE001  單列重算失敗：那一列不用
                cl = None
        items.append(item(r, cl))
    if warn:
        log(f"[shrink] 警告：{warn}")
    return History(items, source=f"{path.name} {len(rows)} 列＋帳本 {len(led)} 列（重算氣候機率 {nfix} 列）"), warn


def _selftest():
    res = []

    def check(name, cond, info=""):
        res.append(bool(cond))
        print(("  PASS " if cond else "  FAIL ") + name + (f"  {info}" if info and not cond else ""))

    def mk(i, start, due, h, cp, cl, act):
        return dict(id=f"r{i}", status="已結算", start=start, due=due, h=h, cp_up=cp[0], cp_flat=cp[1], cp_down=cp[2],
                    sh_clu=cl[0], sh_clf=cl[1], sh_cld=cl[2], actual_cls=act)

    def madd(m, k):
        y, mo = divmod(int(m[:4]) * 12 + int(m[5:7]) - 1 + k, 12)
        return f"{y:04d}-{mo + 1:02d}"

    rng = np.random.default_rng(5)
    # 世界一：綜合機率是純雜訊（亂猜漲／跌），氣候機率＝真實頻率 → w 應該接近 1
    rows = []
    for i in range(60 * 10):
        s = madd("2000-01", i // 10)
        act = rng.choice(CLASSES, p=[0.4, 0.33, 0.27])
        u = rng.uniform(5, 80)
        d = rng.uniform(5, 95 - u)
        rows.append(mk(i, s, madd(s, 3), 3, (round(u, 2), round(100 - u - d, 2), round(d, 2)), (40.0, 33.0, 27.0), act))
    H, _w = load(path=pathlib.Path("/nonexistent/x.json.gz"), ledger_rows=rows, log=lambda *_a: None)
    e = H.estimate("2004-12", 3)
    check("(a) 綜合機率是雜訊、氣候機率＝真實頻率 → w 估在 0.8 以上", e["w"] >= 0.8 and e["months"] >= MIN_MONTHS, str(e))
    # 世界二：綜合機率＝完美預知 → w＝0
    rows2 = [dict(r, cp_up=100.0 if r["actual_cls"] == "漲" else 0.0, cp_flat=100.0 if r["actual_cls"] == "持平" else 0.0,
                  cp_down=100.0 if r["actual_cls"] == "跌" else 0.0) for r in rows]
    e2 = History([item(r) for r in rows2]).estimate("2004-12", 3)
    check("(b) 綜合機率完美 → w＝0", e2["w"] == 0.0, str(e2))
    # 併列取較大的 w：綜合機率＝氣候機率（每個 w 的 RPS 都一樣）→ w＝1
    rows3 = [dict(r, cp_up=40.0, cp_flat=33.0, cp_down=27.0) for r in rows]
    e3 = History([item(r) for r in rows3]).estimate("2004-12", 3)
    check("(c) 併列（cp＝clim）→ 取較大的 w＝1", e3["w"] == 1.0, str(e3))
    # 已到期起算月 < 36 → 0.5
    e4 = H.estimate("2002-12", 3)
    check("(d) 到期月 ≤ t 的起算月只有 33 個（< 36）→ w＝0.5", e4["w"] == W_DEFAULT and e4["months"] == 33, str(e4))
    check("(d) 沒有這個期間的歷史 → w＝0.5", H.estimate("2004-12", 12)["w"] == W_DEFAULT)
    # 手算對照：格點掃描＝暴力 RPS
    sub = [item(r) for r in rows if r["due"] <= "2004-12"]
    brute = []
    for w in GRID:
        tot = 0.0
        for _s, _d, _h, cp, cl, act in sub:
            f = [(1 - w) * a + w * b for a, b in zip(cp, cl)]
            o1, o2 = _O[act]
            tot += ((f[2] / 100 - o1) ** 2 + ((f[2] + f[1]) / 100 - o2) ** 2) / 2
        brute.append(tot / len(sub))
    wb = max(w for w, v in zip(GRID, brute) if v <= min(brute) + TIE)
    check("(e) 向量化格點掃描＝逐列手算的 RPS（同一個 w）", wb == e["w"], f"{wb} vs {e['w']}")
    # 偷看檢查：到期月 > t 的列換成垃圾 → w 不變
    junk = [r if r["due"] <= "2004-12" else dict(r, cp_up=100.0, cp_flat=0.0, cp_down=0.0, sh_clu=0.0, sh_clf=0.0, sh_cld=100.0, actual_cls="跌") for r in rows]
    junk += [mk(99999 + i, "2004-11", "2005-02", 3, (0.0, 0.0, 100.0), (100.0, 0.0, 0.0), "漲") for i in range(500)]
    eJ = History([item(r) for r in junk]).estimate("2004-12", 3)
    check("(f) 偷看檢查：到期月 > t 的列（含起算月 < t 但還沒到期的）換成垃圾 → w、月數、列數都不變", eJ == e, f"{eJ} vs {e}")
    # 收縮後機率
    check("(g) mix：w＝0 → 原樣；w＝1 → 氣候；w＝0.5 → 平均（P持平＝100−兩者）；缺氣候 → 原樣；缺 cp → None",
          mix((50.0, 30.0, 20.0), (30.0, 40.0, 30.0), 0.0) == (50.0, 30.0, 20.0) and mix((50.0, 30.0, 20.0), (30.0, 40.0, 30.0), 1.0) == (30.0, 40.0, 30.0)
          and mix((50.0, 30.0, 20.0), (30.0, 40.0, 30.0), 0.5) == (40.0, 35.0, 25.0) and mix((50.0, 30.0, 20.0), None, 0.5) == (50.0, 30.0, 20.0)
          and mix(None, (1.0, 1.0, 98.0), 0.5) is None)
    # 收縮前機率：開啟時 cp_* 已經是收縮後，要用 sh_cp*0
    r_on = dict(rows[0], shr_mode="adaptive", sh_cpu0=10.0, sh_cpf0=20.0, sh_cpd0=70.0)
    check("(h) 收縮前機率：有 sh_cp*0 用它；開啟（adaptive）卻沒有 → 不用這一列；舊列用 cp_*",
          raw_cp(r_on) == (10.0, 20.0, 70.0) and raw_cp(dict(rows[0], shr_mode="adaptive")) is None and raw_cp(rows[0]) == (rows[0]["cp_up"], rows[0]["cp_flat"], rows[0]["cp_down"]))
    # 缺氣候機率 → clim_fn 重算；帳本同一個 id 蓋過檔案
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td) / "rows.json.gz"
        nocl = [{k: v for k, v in r.items() if not k.startswith("sh_cl")} for r in rows[:50]]
        p.write_bytes(gzip.compress(json.dumps(nocl).encode("utf-8")))
        Hx, wx = load(p, ledger_rows=[dict(rows[0], cp_up=1.0, cp_flat=1.0, cp_down=98.0)], clim_fn=lambda r: (40.0, 33.0, 27.0), log=lambda *_a: None)
        it0 = [x for x in Hx.by_h[3] if x[0] == rows[0]["start"]]
        check("(i) 檔案列沒有氣候機率 → clim_fn 重算；同一個 id 帳本的列蓋過檔案；沒有警告",
              wx is None and len(Hx) == 50 and any(x[3] == (1.0, 1.0, 98.0) for x in it0) and "重算氣候機率 49 列" in Hx.source, Hx.source)
        Hn, wn = load(pathlib.Path(td) / "none.json.gz", ledger_rows=[], log=lambda *_a: None)
        check("(i) 缺檔 → 警告、空歷史 → w＝0.5", wn and len(Hn) == 0 and Hn.estimate("2020-01", 6)["w"] == W_DEFAULT)
    n_bad = res.count(False)
    print(f"SHRINK SELF-TEST {'PASSED' if not n_bad else 'FAILED'}（{len(res)} 項" + (f"，{n_bad} 項失敗" if n_bad else "") + "）")
    return not n_bad


if __name__ == "__main__":
    import sys
    sys.exit(0 if _selftest() else 1)
