#!/usr/bin/env python3
"""資金流向觀測台 CLI。

  python3 gfd.py all              # 需要時更新歷史 → 分析 → 今日鉅亨 → 產出 dashboard.html
                                  # （拿 logs/.run_daily.lock；結束碼 0 成功、3 部分步驟失敗但網頁有產出、1 失敗、75 另一個更新正在跑）
  python3 gfd.py history          # 重抓 30 年歷史資料並重算分析
  python3 gfd.py analyze          # 只重算分析（不連網）
  python3 gfd.py daily [--date YYYY-MM-DD | --backfill N]
  python3 gfd.py build            # 只重新產出 dashboard.html
  python3 gfd.py news [--date YYYY-MM-DD] [--no-call]   # 時事分析（設定開啟時呼叫 claude；--no-call 只對答案）
"""
import argparse
import datetime as dt
import os
import pathlib
import sys
import time
import traceback

from gfd import analysis, build, daily, history

ROOT = pathlib.Path(__file__).resolve().parent
HISTORY_MAX_AGE_DAYS = 7


def history_is_stale():
    # 看年度資料（外匯存底、TIC、公司現金流）的新舊；月資料每天都會更新，不能拿來判斷
    p = ROOT / "data" / "raw" / "annual.json"
    return not p.exists() or time.time() - p.stat().st_mtime > HISTORY_MAX_AGE_DAYS * 86400


def _news(day, allow_call):
    """時事分析：任何錯誤（連模組載入失敗）都只記警告，不讓 all 失敗。回傳 None＝成功，否則錯誤訊息。"""
    try:
        from gfd import news_events
        news_events.run(today=day, allow_call=allow_call)
        return None
    except Exception as exc:  # noqa: BLE001
        print(f"[news_events] 警告：時事分析失敗，這次略過（其他產出不受影響）：{exc!r}")
        return exc


INJECT_ENV = "GFD_INJECT"   # 只給測試用的故障注入：例 "analyze=raise"、"history=sleep:30"（逗號分隔）


def _inject(step):
    for part in filter(None, (os.environ.get(INJECT_ENV) or "").split(",")):
        name, _, how = part.partition("=")
        if name.strip() != step:
            continue
        if how.startswith("sleep:"):
            time.sleep(float(how[6:]))
        elif how == "raise":
            raise RuntimeError(f"故障注入：{step}")


def run_all(force_history=False):
    """完整流程（2026-11-09 改）：各步驟各自 try，失敗的步驟記進 data/status/progress.json，後面照跑；
    網頁仍會產出，沿用失敗步驟上一次的產物（analysis.json／raw 快取／每日檔都是原子寫入，失敗時保持上一次完整的版本），
    頁首顯示「部分步驟失敗」。產出網頁本身失敗才算整體失敗。
    結束碼：0 全部成功、3 部分步驟失敗但網頁有產出、1 網頁產出失敗、75 另一個更新正在跑。"""
    from gfd import runstatus as RS
    try:
        lock = RS.acquire_lock()  # noqa: F841 - 保持開著直到行程結束
    except RS.LockBusy:
        print(f"另一個更新正在跑（{RS.LOCK_PATH} 被占用），這次不執行")
        return 75
    prog = RS.Progress()

    def step(name, fn):
        prog.start(name)
        try:
            _inject(name)
            fn()
        except (Exception, SystemExit) as exc:  # noqa: BLE001 - 單一步驟失敗不擋後面（SystemExit 是 build／analysis 的「找不到檔」）
            print(f"[all] 步驟「{name}」失敗，後面照跑、網頁沿用上一次的結果：{exc!r}")
            traceback.print_exc()
            prog.fail(name, exc)
            return False
        prog.ok(name)
        return True

    def hist():
        if force_history or history_is_stale():
            history.run()
        else:
            history.refresh_daily()  # 月資料的當月數字與日線每天更新；年度資料一週一次
    step("history", hist)
    if step("analyze", analysis.run):
        # 分析成功但要持續累積的帳本失敗（例：避險前向帳本）：記成失敗的步驟 → 這次是 partial，頁首與通知都會看到
        for name, exc in list(getattr(analysis, "SOFT_FAILS", [])):
            prog.fail(name, exc)
    now = dt.datetime.now(daily.TPE)

    def dly():
        errs = []
        days = ([now.date() - dt.timedelta(days=1)] if now.hour < 12 else []) + [now.date()]
        for d in days:  # 早上那次：美股已收盤、前一天新聞已出齊，重匯前一天讓它完整
            try:
                daily.run(d)
            except Exception as exc:  # noqa: BLE001 - 前一天失敗不擋今天
                traceback.print_exc()
                errs.append(f"{d}：{exc!r}")
        if errs:
            raise RuntimeError("；".join(errs))
    step("daily", dly)

    # 時事分析（2026-11-09）：讀前一天的新聞，所以放在每日新聞匯入之後；早上那次才呼叫 claude（下午那次只對答案）。失敗只記警告
    def nws():
        exc = _news(now.date(), now.hour < 12)
        if exc is not None:
            raise RuntimeError(f"時事分析失敗：{exc!r}")
    step("news", nws)

    def bld():
        rs = dict(failed=list(prog.d["failed"]), at=prog.d["started"])
        build.run(run_status=rs)
        if (ROOT / "docs").exists():
            build.run(public=True, run_status=rs)  # 有 docs/ 就順手更新公開示範版
    if not step("build", bld):
        prog.finish("failed")
        return 1
    failed = prog.d["failed"]
    prog.finish("partial" if failed else "ok")
    if failed:
        print(f"[all] 完成，但有步驟失敗：{'、'.join(failed)}（網頁已產出並標示）")
        return 3
    return 0


def main():
    p = argparse.ArgumentParser(description="資金流向觀測台")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("history", help="重抓 30 年歷史資料並重算分析")
    sub.add_parser("analyze", help="只重算分析")
    d = sub.add_parser("daily", help="匯入鉅亨網每日新聞與報價")
    d.add_argument("--date", help="指定日期 YYYY-MM-DD（台北時間）")
    d.add_argument("--backfill", type=int, help="補抓最近 N 天")
    b = sub.add_parser("build", help="產出 dashboard.html")
    b.add_argument("--public", action="store_true", help="另外產出 docs/index.html（公開示範版，新聞不含摘要）")
    n = sub.add_parser("news", help="時事分析（settings/scenario.toml 的 [news_events]）")
    n.add_argument("--date", help="分析日 YYYY-MM-DD（台北時間；新聞用前一天的）")
    n.add_argument("--no-call", action="store_true", help="不呼叫 claude，只對答案、重產 CSV 與網站資料")
    a = sub.add_parser("all", help="完整流程")
    a.add_argument("--force-history", action="store_true", help="不論快取新舊都重抓歷史")
    args = p.parse_args()

    if args.cmd == "history":
        history.run()
        analysis.run()
    elif args.cmd == "analyze":
        analysis.run()
    elif args.cmd == "daily":
        if args.backfill:
            daily.backfill(args.backfill)
        else:
            daily.run(dt.date.fromisoformat(args.date) if args.date else None)
    elif args.cmd == "build":
        build.run(public=args.public)
    elif args.cmd == "news":
        _news(dt.date.fromisoformat(args.date) if args.date else None, not args.no_call)
    elif args.cmd == "all":
        return run_all(force_history=args.force_history)
    return 0


if __name__ == "__main__":
    sys.exit(main())
