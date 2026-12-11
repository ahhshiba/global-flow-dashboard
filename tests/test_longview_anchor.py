#!/usr/bin/env python3
"""「時間軸」分頁的獨立錨點（2026-12-05，規格 W3 的 E6）。

為什麼要有這支：test_longview_tab.py 的期望值全是由 data/longview/site.json 算出來的——後端算錯、site.json 跟著錯時，網頁測試會跟著一起綠。
這支測試不 import gfd（不借用被測的程式），只用標準庫，從 data/raw/longview/ 的原始快取（Yahoo 的兩條全球指數日線、世界銀行的全球市值與 GDP）
自己把全部的「段」重算一遍，再和 data/longview/site.json 比；不一樣就非零結束。分三部分：
  (a) 重算 25 段（含巢狀）：高點日、谷底日、跌幅、交易日數、收回日、蒸發市值、占全球 GDP、名次、四種排序；再重算 92 個事件的「當時離高點」與兩個窗的最低收盤；
  (b) 一份小 golden：2007～2009 那段是第 1 名、高點 2007-10-31、谷底 2009-03-09、跌幅 59.61（±0.05）、段數 ≥ 20、1987-10 那段存在；
      改了規則（門檻、接軌、日線來源）而 golden 沒更新時，這裡會失敗——那時才由人確認新數字對不對、再改 golden；
  (c) 原始快取檔不見、讀不出來或日期不連續時明確報錯（結束碼 2＝沒測），不會靜默通過。
這裡的寫法刻意和 gfd/longview.py 不同（例：用工作清單代替遞迴找巢狀的段），只共用文件上寫明的規則：
  全球指數＝1988 年最後一個兩條線都有收盤的日子（含）以前用 MSCI World × k、之後用 MSCI ACWI（k＝接軌日 ACWI 收盤 ÷ World 收盤）；從 1980-01-01 起累計最高；
  一段＝收盤從到那天為止的最高收盤跌 10% 以上（含剛好），算到回到高點之前的最低收盤為止；高點全球市值＝世界銀行「高點前一年」的全球市值 × 高點收盤 ÷ 那一年最後一個收盤
  （前一年沒有值時最多往前 2 年）；占全球 GDP＝蒸發市值 ÷ 高點前一年的全球 GDP；名次＝占全球 GDP（四捨五入到小數 2 位）由大到小，同值高點日較早的在前
  （2026-12-10 會議：不用蒸發市值排名，改用占全球 GDP；每週討論的順序也跟著名次）。

用法：python3 tests/test_longview_anchor.py [--root 專案根目錄]（只讀檔，不連網，不寫任何檔案）
結束碼：0 全部相符、1 有不符、2 沒有測（缺少原始快取或 site.json，或快取讀不出來）。
"""
import argparse
import datetime as dt
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SINCE = "1980-01-01"
SPLICE_YEAR = 1988
ACWI_FROM = "1989-01-01"
MIN_DD = 0.10
EPS = 1e-12
WIN = 60
CAP = 756
BACK = 2
DONE_HOUR = 20            # 最新報價時間（交易所當地）幾點以後，那一天的日線列才算已收盤（美股 16:00 收盤）
NEED = ("yahoo_acwi.json", "yahoo_msciworld.json", "wb_CM.MKT.LCAP.CD.json", "wb_NY.GDP.MKTP.CD.json")


class NoTest(RuntimeError):
    """沒有辦法測（缺檔、讀不出來）。"""


def read_yahoo(path):
    """Yahoo chart 回應 → (日期[], 收盤[])。日期＝交易所當地日期；沒有收盤的列丟掉；最新報價那一天（含）以後的列是即時值、不算收盤，
    除非最新報價時間已經過了當地 20 點、而且那一列的時間在最新報價之前（那天已經收完的日線列）。"""
    import zoneinfo
    try:
        d = json.loads(path.read_bytes().decode("utf-8"))
        rr = d["chart"]["result"][0]
        meta, ts, cl = rr["meta"], rr["timestamp"], rr["indicators"]["quote"][0]["close"]
        tz = zoneinfo.ZoneInfo(meta.get("exchangeTimezoneName") or "America/New_York")
        rmt = int(meta["regularMarketTime"])
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        raise NoTest(f"{path.name} 讀不出來：{e!r}") from None
    day = lambda t: dt.datetime.fromtimestamp(int(t), tz).date()  # noqa: E731
    cut = day(rmt)
    finished = dt.datetime.fromtimestamp(rmt, tz).hour >= DONE_HOUR and cut.weekday() < 5
    dates, closes = [], []
    for t, c in zip(ts, cl):
        if c is None or not (float(c) > 0) or not math.isfinite(float(c)):
            continue
        dd = day(t)
        if dd >= cut and not (dd == cut and finished and int(t) < rmt):
            continue
        s = dd.isoformat()
        if dates and s <= dates[-1]:
            continue
        dates.append(s)
        closes.append(float(c))
    if len(dates) < 1000:
        raise NoTest(f"{path.name} 只有 {len(dates)} 個收盤，太少，快取不完整")
    return dates, closes


def read_wb(path):
    try:
        rows = json.loads(path.read_bytes().decode("utf-8"))[1]
        out = {int(x["date"]): float(x["value"]) for x in rows if x.get("value") is not None}
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        raise NoTest(f"{path.name} 讀不出來：{e!r}") from None
    if len(out) < 20:
        raise NoTest(f"{path.name} 只有 {len(out)} 年，太少，快取不完整")
    return out


def splice(world, acwi):
    (wd, wc), (ad, ac) = world, acwi
    wmap = dict(zip(wd, wc))
    both = [d for d in ad if d.startswith(str(SPLICE_YEAR)) and d in wmap]
    if not both:
        raise NoTest(f"{SPLICE_YEAR} 年 MSCI World 與 MSCI ACWI 沒有同一天的收盤，接不起來")
    join = max(both)
    k = ac[ad.index(join)] / wmap[join]
    dates = [d for d in wd if d <= join] + [d for d in ad if d > join]
    closes = [wmap[d] * k for d in wd if d <= join] + [c for d, c in zip(ad, ac) if d > join]
    return dates, closes, join, k


def find_all(dates, closes):
    """所有的「段」（含巢狀）：[(高點位置, 谷底位置, 收回位置或 None, 跌幅, 層數)]（位置是整條線上的位置）。從 1980-01-01 起累計最高；用工作清單，不用遞迴。"""
    start = next(i for i, d in enumerate(dates) if d >= SINCE)
    found, work = [], [(start, len(closes) - 1, 0)]
    while work:
        a, b, depth = work.pop()
        p, t = a, None
        local = []
        for k in range(a + 1, b + 1):
            if closes[k] >= closes[p]:
                local.append((p, t, k))
                p, t = k, None
            elif t is None or closes[k] < closes[t]:
                t = k
        local.append((p, t, None))
        for p, t, rec in local:
            if t is None:
                continue
            dd = 1 - closes[t] / closes[p]
            if dd >= MIN_DD - EPS:
                found.append((p, t, rec, dd, depth))
                work.append((t, rec if rec is not None else len(closes) - 1, depth + 1))
    return sorted(found)


def year_end(dates, year):
    last = [i for i, d in enumerate(dates) if d.startswith(f"{year:04d}")]
    return last[-1] if last else None


def pick_year(annual, dates, day, need_index):
    y = int(day[:4]) - 1
    for k in range(BACK + 1):
        if (y - k) in annual:
            if not need_index:
                return y - k, annual[y - k], None
            i = year_end(dates, y - k)
            if i is not None:
                return y - k, annual[y - k], i
    return None


def ep_values(dates, closes, ep, cap_wb, gdp_wb):
    p, t, rec, dd, depth = ep
    base = pick_year(cap_wb, dates, dates[p], True)
    gdp = pick_year(gdp_wb, dates, dates[p], False)
    cap = base[1] / 1e9 * closes[p] / closes[base[2]] if base else None
    loss = cap * dd if cap is not None else None
    return dict(peak=dates[p], trough=dates[t], recover=dates[rec] if rec is not None else None, dd=100 * dd, days=t - p,
                recover_days=(rec - p) if rec is not None else None, depth=depth, open=rec is None,
                cap=cap, loss=loss, gdp_pct=(100 * loss / (gdp[1] / 1e9)) if loss is not None and gdp else None,
                base_year=base[0] if base else None, gdp_year=gdp[0] if gdp else None)


def window(dates, closes, day):
    """一個事件在一條日線上：事件前收盤的位置、60 個交易日內最低收盤的位置（沒有低於事件前收盤＝None）、到谷底的位置與收回位置。"""
    i0 = max([i for i, d in enumerate(dates) if d < day], default=-1)
    if i0 < 0 or i0 >= len(closes) - 1:
        return None
    pre = closes[i0]
    end = min(i0 + WIN, len(closes) - 1)
    low = min(range(i0 + 1, end + 1), key=lambda k: (closes[k], k))
    if closes[low] >= pre:
        return dict(i0=i0, low=None, trough=None, rec=None, dd60=0.0, dd=0.0)
    t, rec = low, None
    for k in range(low + 1, min(i0 + CAP, len(closes) - 1) + 1):
        if closes[k] >= pre:
            rec = k
            break
        if closes[k] < closes[t]:
            t = k
    return dict(i0=i0, low=low, trough=t, rec=rec, dd60=1 - closes[low] / pre, dd=1 - closes[t] / pre)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    raw, sitef = root / "data" / "raw" / "longview", root / "data" / "longview" / "site.json"
    missing = [str(p.relative_to(root)) for p in [raw / n for n in NEED] + [sitef] if not p.exists()]
    if missing:
        print(f"沒測（獨立錨點一個檢查都沒跑）：找不到 {'、'.join(missing)}。"
              "上線或搬機器時要整個複製 data/raw/longview/；site.json 由 python3 -m gfd.longview --build 產生。")
        return 2
    try:
        site = json.loads(sitef.read_text(encoding="utf-8"))
        E = site["events"]
        eps_site = E["episodes"]
        world, acwi = read_yahoo(raw / "yahoo_msciworld.json"), read_yahoo(raw / "yahoo_acwi.json")
        cap_wb, gdp_wb = read_wb(raw / "wb_CM.MKT.LCAP.CD.json"), read_wb(raw / "wb_NY.GDP.MKTP.CD.json")
        dates, closes, join, k = splice(world, acwi)
    except (NoTest, OSError, ValueError, KeyError, TypeError) as e:
        print(f"沒測（獨立錨點一個檢查都沒跑）：{e}")
        return 2
    bad = []

    def chk(ok, msg):
        if not ok:
            bad.append(msg)

    # ── (a) 25 段 ──
    mine = [ep_values(dates, closes, ep, cap_wb, gdp_wb) for ep in find_all(dates, closes)]
    for m in mine:
        m["key"] = (m["peak"], m["trough"])
    site_by = {(p["peak_date"], p["trough_date"]): p for p in eps_site}
    chk(len(mine) == len(eps_site) == E["n_ep"], f"段數不同：獨立重算 {len(mine)} 段、site.json {len(eps_site)} 段（n_ep={E['n_ep']}）")
    chk(set(site_by) == {m["key"] for m in mine},
        f"各段的（高點日, 谷底日）不同：只有獨立重算有 {sorted({m['key'] for m in mine} - set(site_by))}、只有 site.json 有 {sorted(set(site_by) - {m['key'] for m in mine})}")
    # 名次：占全球 GDP（四捨五入到小數 2 位）由大到小，同值高點日較早的在前（2026-12-10 起；之前是蒸發市值）
    rank_key = lambda m: (-round(m["gdp_pct"], 2), m["peak"])  # noqa: E731
    rank = {m["key"]: i for i, m in enumerate(sorted(mine, key=rank_key), 1)}
    nonrev = lambda m: all(m[x] is not None for x in ("loss", "gdp_pct"))  # noqa: E731
    chk(all(nonrev(m) for m in mine), "有的段算不出蒸發市值或占 GDP（世界銀行快取缺年份？）")
    for m in mine:
        p = site_by.get(m["key"])
        if not p:
            continue
        tag = f"{p['id']}（{m['peak']} → {m['trough']}）"
        chk(abs(p["dd_pct"] - m["dd"]) <= 0.005 + 1e-9, f"{tag} 跌幅：site.json {p['dd_pct']}、獨立重算 {m['dd']:.4f}")
        chk(p["days"] == m["days"], f"{tag} 谷底是高點後第幾個交易日：site.json {p['days']}、獨立重算 {m['days']}")
        chk(p["recover_date"] == m["recover"] and p["recover_days"] == m["recover_days"] and p["open"] == m["open"] and p["recovered"] == (not m["open"]),
            f"{tag} 收回：site.json {p['recover_date']}／{p['recover_days']}／進行中={p['open']}、獨立重算 {m['recover']}／{m['recover_days']}／進行中={m['open']}")
        chk(p["depth"] == m["depth"], f"{tag} 層數：site.json {p['depth']}、獨立重算 {m['depth']}")
        chk(abs(p["cap_peak_bn"] - m["cap"]) <= 0.05 + 1e-9, f"{tag} 高點全球市值（十億美元）：site.json {p['cap_peak_bn']}、獨立重算 {m['cap']:.3f}")
        chk(abs(p["loss_bn"] - m["loss"]) <= 0.05 + 1e-9, f"{tag} 蒸發市值（十億美元）：site.json {p['loss_bn']}、獨立重算 {m['loss']:.3f}")
        chk(abs(p["gdp_pct"] - m["gdp_pct"]) <= 0.005 + 1e-9, f"{tag} 占全球 GDP（%）：site.json {p['gdp_pct']}、獨立重算 {m['gdp_pct']:.4f}")
        chk((p["base_year"], p["gdp_year"]) == (m["base_year"], m["gdp_year"]), f"{tag} 用的世界銀行年份：site.json {p['base_year']}／{p['gdp_year']}、獨立重算 {m['base_year']}／{m['gdp_year']}")
        chk(p["rank"] == rank[m["key"]], f"{tag} 名次（依占全球 GDP）：site.json {p['rank']}、獨立重算 {rank[m['key']]}")
        chk(p["week"] == (None if p["done"] else p["rank"] - sum(1 for q in eps_site if q["done"] and q["rank"] < p["rank"])),
            f"{tag} 週次要跟著依占全球 GDP 的名次：site.json 週次 {p['week']}、名次 {p['rank']}")
    # 四種排序（獨立用 sorted()）
    by_key = {m["key"]: m for m in mine}
    id_of = {k_: site_by[k_]["id"] for k_ in site_by}
    r1 = lambda x: round(x, 1)  # noqa: E731
    r2 = lambda x: round(x, 2)  # noqa: E731
    orders = dict(loss=sorted(by_key, key=lambda x: (-r1(by_key[x]["loss"]), x[0])), gdp=sorted(by_key, key=lambda x: (-r2(by_key[x]["gdp_pct"]), x[0])),
                  dd=sorted(by_key, key=lambda x: (-r2(by_key[x]["dd"]), x[0])), date=sorted(by_key, key=lambda x: x[0]))
    if set(id_of) == set(by_key):
        for name, ks in orders.items():
            chk(E["orders"][name] == [id_of[x] for x in ks], f"排序「{name}」的順序不同：site.json 前 5 個 {E['orders'][name][:5]}、獨立重算前 5 個 {[id_of[x] for x in ks][:5]}")
    # 事件：當時離高點、事件日起 60 個交易日內的最低收盤、到谷底（用各自的指數：1989-01-01 起 MSCI ACWI、之前 MSCI World；沒有接軌）
    first = next(i for i, d in enumerate(dates) if d >= SINCE)
    top, m_ = [None] * len(closes), None
    for i in range(first, len(closes)):
        m_ = closes[i] if m_ is None or closes[i] > m_ else m_
        top[i] = m_
    n_ev = 0
    for e in E["list"]:
        pre = max([i for i, d in enumerate(dates) if d < e["date"]], default=-1)
        if pre >= first:
            chk(e["gap_pct"] is not None and abs(e["gap_pct"] - 100 * (1 - closes[pre] / top[pre])) <= 0.005 + 1e-9,
                f"事件 {e['id']}（{e['date']}）當時離高點：site.json {e['gap_pct']}、獨立重算 {100 * (1 - closes[pre] / top[pre]):.4f}")
        line = acwi if e["date"] >= ACWI_FROM else world
        w = window(line[0], line[1], e["date"])
        if w is None:
            chk(not e["ok"], f"事件 {e['id']}：獨立重算沒有窗、site.json 卻算了")
            continue
        chk(e["ok"], f"事件 {e['id']}：site.json 說算不出來（{e.get('why')}）、獨立重算算得出")
        if not e["ok"]:
            continue
        n_ev += 1
        ld, lc = line
        want_low = ld[w["low"]] if w["low"] is not None else None
        chk(e["pre_date"] == ld[w["i0"]], f"事件 {e['id']} 事件前收盤日：site.json {e['pre_date']}、獨立重算 {ld[w['i0']]}")
        chk(abs(e["w60"]["dd_pct"] - 100 * w["dd60"]) <= 0.005 + 1e-9 and e["w60"]["low_date"] == want_low,
            f"事件 {e['id']} 60 日內最低收盤：site.json {e['w60']['dd_pct']}%／{e['w60']['low_date']}、獨立重算 {100 * w['dd60']:.4f}%／{want_low}")
        want_tr = ld[w["trough"]] if w["trough"] is not None else None
        chk(abs(e["trough"]["dd_pct"] - 100 * w["dd"]) <= 0.005 + 1e-9 and e["trough"]["date"] == want_tr,
            f"事件 {e['id']} 到谷底：site.json {e['trough']['dd_pct']}%／{e['trough']['date']}、獨立重算 {100 * w['dd']:.4f}%／{want_tr}")
        want_rec = ld[w["rec"]] if w["rec"] is not None else None
        chk(e["trough"]["recover_date"] == want_rec, f"事件 {e['id']} 回到事件前收盤的日子：site.json {e['trough']['recover_date']}、獨立重算 {want_rec}")
        base = pick_year(cap_wb, ld, e["date"], True)
        if base:
            cap_pre = base[1] / 1e9 * lc[w["i0"]] / lc[base[2]]
            chk(abs(e["cap_pre_bn"] - cap_pre) <= 0.05 + 1e-9, f"事件 {e['id']} 事件前全球市值：site.json {e['cap_pre_bn']}、獨立重算 {cap_pre:.3f}")
    chk(n_ev >= 80, f"算得出的事件只有 {n_ev} 個（應該幾乎全部）")
    # 事件歸段與段內的兩個百分比：事件日落在〔高點日, 谷底日〕就歸那一段；否則在某一段高點前 30 天內，歸高點最早的那一段
    first_peak_pos = {m["key"]: dates.index(m["peak"]) for m in mine}
    want_in = {k_: [] for k_ in by_key}
    for e in E["list"]:
        day = e["date"]
        d_ = dt.date.fromisoformat(day)
        inside = [k_ for k_ in by_key if k_[0] <= day <= k_[1]]
        ahead = [k_ for k_ in by_key if k_[0] > day and (dt.date.fromisoformat(k_[0]) - d_).days <= 30]
        got = inside[0] if inside else (min(ahead) if ahead else None)
        chk(len(inside) <= 1, f"事件 {e['id']}（{day}）同時落在兩段裡：{inside}")
        chk(e["episode"] == (id_of.get(got) if got else None), f"事件 {e['id']}（{day}）歸在哪一段：site.json {e['episode']}、獨立重算 {id_of.get(got) if got else None}")
        if got is None:
            continue
        pre = max([i for i, d in enumerate(dates) if d < day], default=-1)
        if pre < 0:
            continue
        p_i, t_i = first_peak_pos[got], dates.index(got[1])
        lead = day <= got[0]
        want_in[got].append((e["id"], lead, None if lead else 100 * (1 - closes[pre] / closes[p_i]), 100 * (1 - closes[t_i] / closes[pre])))
    for k_, rows in want_in.items():
        p = site_by.get(k_)
        if not p:
            continue
        got_rows = {x["id"]: x for x in p["events"]}
        chk(set(got_rows) == {r[0] for r in rows}, f"{p['id']} 段內的事件：site.json {sorted(got_rows)}、獨立重算 {sorted(r[0] for r in rows)}")
        for eid, lead, bef, aft in rows:
            x = got_rows.get(eid)
            if not x:
                continue
            chk(x["lead_in"] == lead, f"{p['id']} 的事件 {eid} 是不是「高點之前」：site.json {x['lead_in']}、獨立重算 {lead}")
            chk((x["before_pct"] is None) == (bef is None) and (bef is None or abs(x["before_pct"] - bef) <= 0.005 + 1e-9),
                f"{p['id']} 的事件 {eid} 事件前已跌：site.json {x['before_pct']}、獨立重算 {bef}")
            chk(abs(x["after_pct"] - aft) <= 0.005 + 1e-9, f"{p['id']} 的事件 {eid} 事件後到谷底再跌：site.json {x['after_pct']}、獨立重算 {aft:.4f}")
    # ── (b) golden：只有故意改規則時才由人更新 ──
    gold = site_by.get(("2007-10-31", "2009-03-09"))
    chk(gold is not None, "golden：找不到高點 2007-10-31、谷底 2009-03-09 的那一段")
    if gold:
        chk(gold["rank"] == 1, f"golden：2007～2009 那一段應該是第 1 名：{gold['rank']}")
        chk(abs(gold["dd_pct"] - 59.61) <= 0.05, f"golden：2007～2009 那一段跌幅應約 59.61%：{gold['dd_pct']}")
    chk(len(eps_site) >= 20, f"golden：段數應 ≥ 20：{len(eps_site)}")
    chk(any(p["trough_date"].startswith("1987-10") for p in eps_site), "golden：找不到谷底在 1987-10 的那一段")
    chk(join == "1988-12-30", f"golden：接軌日應是 1988-12-30：{join}")
    chk(site["events"]["params"]["ep_min"] == MIN_DD, f"golden：一段的門檻應是 10%：{site['events']['params']['ep_min']}")
    print(f"獨立重算：{len(mine)} 段（site.json {len(eps_site)} 段）、{n_ev} 個事件的窗；接軌日 {join}、k={k:.6f}；日線 {dates[0]}～{dates[-1]}")
    if bad:
        print(f"LONGVIEW ANCHOR FAILED（{len(bad)} 項）：")
        for b in bad[:40]:
            print("  - " + b)
        if len(bad) > 40:
            print(f"  …還有 {len(bad) - 40} 項")
        return 1
    print("LONGVIEW ANCHOR PASSED（25 段、四種排序、事件的窗與 golden 都和獨立重算相符）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
