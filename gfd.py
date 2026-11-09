#!/usr/bin/env python3
"""資金流向觀測台 CLI。

  python3 gfd.py all              # 需要時更新歷史 → 分析 → 今日鉅亨 → 產出 dashboard.html
  python3 gfd.py history          # 重抓 30 年歷史資料並重算分析
  python3 gfd.py analyze          # 只重算分析（不連網）
  python3 gfd.py daily [--date YYYY-MM-DD | --backfill N]
  python3 gfd.py build            # 只重新產出 dashboard.html
  python3 gfd.py news [--date YYYY-MM-DD] [--no-call]   # 時事分析（設定開啟時呼叫 claude；--no-call 只對答案）
"""
import argparse
import datetime as dt
import pathlib
import time

from gfd import analysis, build, daily, history

ROOT = pathlib.Path(__file__).resolve().parent
HISTORY_MAX_AGE_DAYS = 7


def history_is_stale():
    # 看年度資料（外匯存底、TIC、公司現金流）的新舊；月資料每天都會更新，不能拿來判斷
    p = ROOT / "data" / "raw" / "annual.json"
    return not p.exists() or time.time() - p.stat().st_mtime > HISTORY_MAX_AGE_DAYS * 86400


def _news(day, allow_call):
    """時事分析：任何錯誤（連模組載入失敗）都只記警告，不讓 all 失敗。"""
    try:
        from gfd import news_events
        news_events.run(today=day, allow_call=allow_call)
    except Exception as exc:  # noqa: BLE001
        print(f"[news_events] 警告：時事分析失敗，這次略過（其他產出不受影響）：{exc!r}")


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
        if args.force_history or history_is_stale():
            history.run()
        else:
            history.refresh_daily()  # 月資料的當月數字與日線每天更新；年度資料一週一次
        analysis.run()
        now = dt.datetime.now(daily.TPE)
        if now.hour < 12:
            # 早上那次：美股已收盤、前一天新聞已出齊，重匯前一天讓它完整
            daily.run(now.date() - dt.timedelta(days=1))
        daily.run(now.date())
        # 時事分析（2026-11-09）：讀前一天的新聞，所以放在每日新聞匯入之後；早上那次才呼叫 claude（下午那次只對答案）。整段失敗只記警告
        _news(now.date(), now.hour < 12)
        build.run()
        if (ROOT / "docs").exists():
            build.run(public=True)  # 有 docs/ 就順手更新公開示範版


if __name__ == "__main__":
    main()
