#!/usr/bin/env python3
"""網頁測試（2026-11-10）：時事分析記「不可用：<很長的原因>」時，時事分頁在 390 寬不可以橫向捲動（以前原因整段放在不換行的膠囊裡）。
做法：把建好的頁面（dashboard.html、docs/）複製到暫存，把時事資料的最新一天與近 30 天第一天改成很長的「不可用」原因，再跑 tests/test_news_tab.py 同一個探針。

用法：python3 tests/test_news_unavailable.py [--root 專案根目錄]（先 python3 gfd.py build && python3 gfd.py build --public）
結束碼：0 通過、1 失敗、2 沒有瀏覽器／沒有建好的頁面／頁面沒有時事資料（沒有測）。
"""
import argparse
import json
import pathlib
import re
import shutil
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_news_tab as T     # noqa: E402

LONG = "不可用：claude 呼叫逾時（TimeoutExpired: ['claude','-p','--output-format','json'] timed out after 600 seconds），這一天的時事分析全部略過，下一次排程再試"


def patch(N):
    N = json.loads(json.dumps(N))
    if N.get("latest"):
        N["latest"]["status"] = LONG
    if N.get("recent_days"):
        N["recent_days"][0]["status"] = LONG
    return N


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(T.ROOT))
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    local, pub = root / "dashboard.html", root / "docs" / "index.html"
    nj = root / "docs" / "data" / "news_events.json"
    if not local.exists() or not pub.exists() or not nj.exists():
        print("SKIP：沒有建好的 dashboard.html／docs/（先 python3 gfd.py build && python3 gfd.py build --public）")
        return 2
    N = json.loads(nj.read_text(encoding="utf-8"))
    if not N or not N.get("latest"):
        print("SKIP：頁面沒有時事資料")
        return 2
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_newsoff_"))
    try:
        shutil.copytree(root / "docs", tmp / "docs")
        (tmp / "docs" / "data" / "news_events.json").write_text(json.dumps(patch(N), ensure_ascii=False), encoding="utf-8")
        html = local.read_text(encoding="utf-8")
        pat = re.compile(r'(<script id="gfd-lazy-news_events" type="application/json">)(.*?)(</script>)', re.S)
        m = pat.search(html)
        if not m:
            print("FAIL：本機版找不到時事資料區塊")
            return 1
        body = json.dumps(patch(json.loads(m.group(2).replace("<\\/", "</"))), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        (tmp / "dashboard.html").write_text(html[:m.start(2)] + body + html[m.end(2):], encoding="utf-8")
        sys.argv = [sys.argv[0], "--root", str(tmp)]
        rc = T.main()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("（時事分析「不可用」且原因很長時的版面）")
    return rc


if __name__ == "__main__":
    sys.exit(main())
