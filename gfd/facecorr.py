"""投票的面權重：依面與面之間的相關給「獨立資訊」權重（2026-11-10，沙盤推演方法升級第二期；[vote].weighting = "pca"）。

為什麼：總經、歷史類比、位階三面都看同一批亮燈訊號與同一段歷史，常常同時看漲或看跌——等權投票等於把同一個意見算好幾次。

訊號：每一列每一面一個數字。有三類機率的面（總經、歷史類比、位階、狀態面）＝P漲 − P跌（百分點）；產業鏈面沒有機率，
判漲 ＋1、判跌 −1、判持平 0（相關係數不看尺度）；無訊號＝缺。
相關：只用起算月 < t 的列（訊號在建批當時就知道，不需要等到期，所以是時點資料），各面兩兩用同時有訊號的列算 Pearson 相關（至少 200 列，不足當 0）；
往單位矩陣收縮 10%（(1−0.1)R＋0.1I）讓它可逆。
權重：w ∝ R⁻¹·1（逆矩陣的列和：和別的面越像的面權重越低；這是「要讓加權平均的變異最小」的權重），負值截為 0，正規化成平均 1。
有效獨立意見數（網頁「四面其實約等於 N 個獨立意見」）＝n² ÷ (1ᵀR1)（未收縮的 R）：n 個彼此相關的等權意見，平均起來的變異和 N 個獨立意見相同。
起算月以前不同的起算月少於 36 個 → 不給權重（退回等權，原因寫進帳本）。

歷史來源：歷史重播的各面訊號（data/replay/face_signals.json.gz，python3 -m gfd.replay --signals base 產生）＋帳本已建立的列。
"""
import gzip
import json
import pathlib

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
SIG_FILE = ROOT / "data" / "replay" / "face_signals.json.gz"
PROB_FACES = ("macro", "analog", "level", "hmm")
ALL_FACES = ("macro", "chain", "analog", "level", "hmm")
NAMES = dict(macro="總經", chain="產業鏈", analog="歷史類比", level="位階", hmm="狀態")
MIN_MONTHS = 36
MIN_PAIRS = 200
SHRINK = 0.1
_CH = {"漲": 1.0, "跌": -1.0, "持平": 0.0}


def row_signals(r):
    """帳本（或重播）的一列 → {面: 訊號}（沒有訊號的面不放）。"""
    out = {}
    for k in PROB_FACES:
        pu, pd = r.get(f"pu_{k}"), r.get(f"pd_{k}")
        if pu is not None and pd is not None:
            out[k] = float(pu) - float(pd)
    j = r.get("j_chain")
    if j in _CH:
        out["chain"] = _CH[j]
    return out


def compact(rows):
    """寫檔用的精簡形狀：[[起算月, {面: 訊號}], …]（依起算月排序）。"""
    return sorted(([r["start"], row_signals(r)] for r in rows if r.get("start")), key=lambda x: x[0])


class History:
    """各面訊號的歷史；weights(t, faces) 只用起算月 < t 的列。"""

    def __init__(self, items=()):
        items = sorted(items, key=lambda x: x[0])
        self.starts = [s for s, _ in items]
        self.mat = {f: np.array([d.get(f, np.nan) for _s, d in items], float) for f in ALL_FACES}
        self._cache = {}

    def __len__(self):
        return len(self.starts)

    def corr(self, t, faces):
        import bisect
        n = bisect.bisect_left(self.starts, t)
        months = len(set(self.starts[:n]))
        k = len(faces)
        R = np.eye(k)
        npair = np.zeros((k, k), int)
        for i in range(k):
            for j in range(i + 1, k):
                x, y = self.mat[faces[i]][:n], self.mat[faces[j]][:n]
                m = np.isfinite(x) & np.isfinite(y)
                npair[i, j] = npair[j, i] = int(m.sum())
                if m.sum() >= MIN_PAIRS and x[m].std() > 0 and y[m].std() > 0:
                    R[i, j] = R[j, i] = float(np.corrcoef(x[m], y[m])[0, 1])
        return R, months, npair

    def weights(self, t, faces):
        """回 dict(w={面: 權重（平均 1）}, neff, months, note)；歷史不足時 w=None。"""
        faces = tuple(faces)
        key = (t, faces)
        if key in self._cache:
            return self._cache[key]
        R, months, _np = self.corr(t, faces)
        k = len(faces)
        if months < MIN_MONTHS:
            out = dict(w=None, neff=None, months=months, note=f"起算月以前只有 {months} 個月的各面訊號（至少 {MIN_MONTHS}），維持等權")
        else:
            Rs = (1 - SHRINK) * R + SHRINK * np.eye(k)
            ev, V = np.linalg.eigh(Rs)
            Rs = (V * np.maximum(ev, 1e-3)) @ V.T
            w = np.linalg.solve(Rs, np.ones(k))
            w = np.maximum(w, 0.0)
            w = np.ones(k) if w.sum() <= 0 else w * k / w.sum()
            neff = k * k / float(np.ones(k) @ R @ np.ones(k))
            ww = {f: round(float(x), 3) for f, x in zip(faces, w)}
            out = dict(w=ww, neff=round(neff, 2), months=months,
                       note="獨立資訊權重（" + "、".join(f"{NAMES[f]} {ww[f]:.2f}" for f in faces) + f"；{k} 面≈{neff:.1f} 個獨立意見，{months} 個月的訊號）")
        self._cache[key] = out
        return out


def load(path=None, ledger_rows=(), log=print):
    """重播訊號檔＋帳本已建立的列（同一個起算月兩邊都有時用帳本的）。檔案不在 → 只有帳本的列。"""
    path = pathlib.Path(path) if path else SIG_FILE
    items = []
    try:
        items = json.loads(gzip.decompress(path.read_bytes()))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        log(f"[facecorr] 注意：{path.name} 讀不到（{type(e).__name__}），投票權重只用帳本的列")
    led = compact(ledger_rows)
    have = {s for s, _ in led}
    return History([x for x in items if x[0] not in have] + led)


def write(path, rows):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(compact(rows), ensure_ascii=False, separators=(",", ":")).encode("utf-8"), mtime=0))


def wavg(ps, ws):
    """三類機率的加權平均（2 位小數），權重先在有機率的面之間正規化。ps、ws 對齊；權重和為 0 → None。"""
    tot = sum(ws)
    if not ps or tot <= 0:
        return None
    return tuple(round(sum(p[i] * w for p, w in zip(ps, ws)) / tot + 0.0, 2) for i in range(3))


def _selftest():
    res = []

    def check(name, cond, info=""):
        res.append(bool(cond))
        print(("  PASS " if cond else "  FAIL ") + name + (f"  {info}" if info and not cond else ""))

    rng = np.random.default_rng(3)
    items = []
    for i in range(60):
        m = f"{2000 + i // 12:04d}-{i % 12 + 1:02d}"
        for _ in range(20):
            z = rng.normal()
            items.append([m, dict(macro=z + 0.1 * rng.normal(), analog=z + 0.1 * rng.normal(), level=rng.normal(),
                                  chain=float(np.sign(rng.normal())))])
    H = History(items)
    out = H.weights("2004-12", ("macro", "chain", "analog", "level"))
    w = out["w"]
    check("(a) 兩面幾乎相同（總經≈類比）→ 它們的權重都比獨立的位階低；權重平均 1；有效意見數＝16÷(4＋2×0.99)≈2.7",
          w and w["macro"] < w["level"] and w["analog"] < w["level"] and abs(sum(w.values()) / 4 - 1) < 1e-2 and 2.4 < out["neff"] < 3.0, str(out))
    early = H.weights("2002-06", ("macro", "analog"))
    check("(b) 起算月以前不到 36 個月 → 不給權重（等權）", early["w"] is None and early["months"] == 29, str(early))
    junk = [x if x[0] < "2004-12" else [x[0], dict(macro=99.0, analog=-99.0, level=5.0, chain=1.0)] for x in items]
    out2 = History(junk).weights("2004-12", ("macro", "chain", "analog", "level"))
    check("(c) 偷看檢查：起算月（含）之後的訊號換成垃圾 → 權重不變", out2 == out, f"{out2} vs {out}")
    check("(d) 列 → 訊號：機率面＝P漲−P跌；產業鏈 ±1／0；無訊號不放",
          row_signals(dict(pu_macro=50.0, pd_macro=20.0, pu_analog=None, j_chain="跌", pu_level=10.0, pd_level=40.0))
          == dict(macro=30.0, level=-30.0, chain=-1.0))
    check("(d) 加權平均：權重在有機率的面之間正規化", wavg([(50.0, 30.0, 20.0), (20.0, 30.0, 50.0)], [3.0, 1.0]) == (42.5, 30.0, 27.5))
    n_bad = res.count(False)
    print(f"FACECORR SELF-TEST {'PASSED' if not n_bad else 'FAILED'}（{len(res)} 項" + (f"，{n_bad} 項失敗" if n_bad else "") + "）")
    return not n_bad


if __name__ == "__main__":
    import sys
    sys.exit(0 if _selftest() else 1)
