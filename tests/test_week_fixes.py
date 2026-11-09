#!/usr/bin/env python3
"""2026-11-09 審查清單本週修正的封閉測試（不連網、不呼叫 claude、不寫正式 data/；只用標準庫＋系統 git）。

  1. Yahoo 日期換算：固定的假回應，夏令／標準時間交替前後兩天（倫敦 00:00 匯率 K 棒、紐約月線、配息日），以及沒有時區名稱時退回 gmtoffset
  2. 鉅亨每日不被空資料覆寫：舊檔完整、新抓 0 則新聞／0 檔報價 → 保留舊檔並記一句；新的較完整才寫
  3. 鎖：另一個行程握著 logs/.run_daily.lock 時 gfd.py all 印「另一個更新正在跑」並以 75 結束；GFD_LOCK_FD 繼承的鎖不鎖死自己
  4. 狀態檔：partial／timeout／failed 的判定、失敗步驟、錯誤最後一行、通知（假通知程式）；沒有 notify-send 時安靜略過
  5. git_maintenance.sh：在暫存 repo 模擬多次強制推送部署，只清 origin/gh-pages 的 reflog、main 的 reflog 不動，舊部署物件被清掉

用法：python3 tests/test_week_fixes.py      結束碼 0＝全部通過
"""
import datetime as dt
import fcntl
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from gfd import daily as D          # noqa: E402
from gfd import runstatus as RS     # noqa: E402
from gfd import sources as S        # noqa: E402

UTC = dt.timezone.utc


def ts(y, m, d, hh=0, mm=0):
    return int(dt.datetime(y, m, d, hh, mm, tzinfo=UTC).timestamp())


def fake_chart(meta, stamps, closes, events=None):
    return {"chart": {"result": [{"meta": meta, "timestamp": stamps, "events": events or {},
                                  "indicators": {"quote": [{"close": closes}], "adjclose": [{"adjclose": closes}]}}]}}


class YahooDst(unittest.TestCase):
    def run_chart(self, payload, **kw):
        with mock.patch.object(S, "get_json", return_value=payload):
            return S.yahoo_chart("X", interval="1d", start="2026-01-01", **kw)

    def test_london_fx_bars_around_bst(self):
        # 倫敦 00:00 的匯率日 K（Yahoo 的 TWD=X 等）：BST 期間 00:00＝前一天 23:00 UTC。抓取當下是冬天（gmtoffset 0）。
        meta = {"gmtoffset": 0, "exchangeTimezoneName": "Europe/London"}
        stamps = [ts(2026, 3, 27), ts(2026, 3, 29, 23),      # 3/27（五）GMT、3/30（一）BST：3/29 夏令開始
                  ts(2026, 10, 22, 23), ts(2026, 10, 26)]    # 10/23（五）BST、10/26（一）GMT：10/25 夏令結束
        rows, _ = self.run_chart(fake_chart(meta, stamps, [1.0, 2.0, 3.0, 4.0]))
        self.assertEqual([d.isoformat() for d, _ in rows], ["2026-03-27", "2026-03-30", "2026-10-23", "2026-10-26"])

    def test_london_fx_summer_fetch(self):
        # 同一批 K 棒在夏天抓（gmtoffset 3600）也要得到同樣的日期
        meta = {"gmtoffset": 3600, "exchangeTimezoneName": "Europe/London"}
        stamps = [ts(2026, 3, 27), ts(2026, 3, 29, 23), ts(2026, 10, 22, 23), ts(2026, 10, 26)]
        rows, _ = self.run_chart(fake_chart(meta, stamps, [1.0, 2.0, 3.0, 4.0]))
        self.assertEqual([d.isoformat() for d, _ in rows], ["2026-03-27", "2026-03-30", "2026-10-23", "2026-10-26"])

    def test_old_behaviour_was_wrong(self):
        # 對照：舊算法（一律用抓取當下的 gmtoffset）會把 BST 那兩天算成前一天（週日、週四）
        off = 0
        old = [dt.datetime.fromtimestamp(t + off, UTC).date().isoformat() for t in (ts(2026, 3, 29, 23), ts(2026, 10, 22, 23))]
        self.assertEqual(old, ["2026-03-29", "2026-10-22"])

    def test_newyork_monthly_bars(self):
        # 紐約月線：每月 1 日 00:00 當地時間。冬天抓（gmtoffset −18000）時，舊算法把夏令月份算進上個月、11 月整個不見
        meta = {"gmtoffset": -18000, "exchangeTimezoneName": "America/New_York"}
        stamps = [ts(2025, 10, 1, 4), ts(2025, 11, 1, 4), ts(2025, 12, 1, 5), ts(2026, 3, 1, 5), ts(2026, 4, 1, 4)]
        with mock.patch.object(S, "get_json", return_value=fake_chart(meta, stamps, [10.0, 11.0, 12.0, 13.0, 14.0])):
            out = S.yahoo_monthly("^GSPC", "2025-01-01")
        self.assertEqual(out, {"2025-10": 10.0, "2025-11": 11.0, "2025-12": 12.0, "2026-03": 13.0, "2026-04": 14.0})

    def test_events_same_basis(self):
        meta = {"gmtoffset": -18000, "exchangeTimezoneName": "America/New_York"}
        ev = {"dividends": {"a": {"date": ts(2026, 6, 20, 13, 30), "amount": 0.5}},
              "splits": {"b": {"date": ts(2026, 3, 9, 13, 30), "numerator": 2, "denominator": 1}}}
        _rows, _m, events = self.run_chart(fake_chart(meta, [ts(2026, 6, 22, 13, 30)], [5.0], ev), with_raw=True)
        self.assertEqual(events["dividends"], [["2026-06-20", 0.5]])
        self.assertEqual(events["splits"], [["2026-03-09", "2:1"]])

    def test_fallback_without_timezone(self):
        # 沒有 exchangeTimezoneName（或時區名稱壞掉）：退回 gmtoffset，行為與舊版相同
        for meta in ({"gmtoffset": 28800}, {"gmtoffset": 28800, "exchangeTimezoneName": "Not/AZone"}):
            rows, _ = self.run_chart(fake_chart(meta, [ts(2026, 7, 1, 1)], [1.0]))
            self.assertEqual(rows[0][0].isoformat(), "2026-07-01")

    def test_taipei_unchanged(self):
        meta = {"gmtoffset": 28800, "exchangeTimezoneName": "Asia/Taipei"}
        rows, _ = self.run_chart(fake_chart(meta, [ts(2026, 7, 1, 1), ts(2026, 12, 31, 1)], [1.0, 2.0]))
        self.assertEqual([d.isoformat() for d, _ in rows], ["2026-07-01", "2026-12-31"])


class DailyNoOverwrite(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_daily_"))
        self.p = mock.patch.object(D, "DAILY", self.tmp)
        self.p.start()
        self.day = dt.date(2026, 11, 6)
        self.old = dict(date=self.day.isoformat(), generated_at="x", quotes=[dict(name=f"q{i}") for i in range(20)],
                        news=[dict(id=i) for i in range(10)], sections={}, errors=["舊錯誤"], rules={})
        (self.tmp / "2026-11-06.json").write_text(json.dumps(self.old, ensure_ascii=False), encoding="utf-8")

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def broken_run(self):
        boom = RuntimeError("network down")
        with mock.patch.object(D.S, "twse_ex_rights", side_effect=boom), mock.patch.object(D, "_rows", side_effect=boom), \
                mock.patch.object(D.S, "cnyes_news", side_effect=boom), mock.patch.object(D.time, "sleep"):
            logs = []
            out = D.run(self.day, log=logs.append)
        return out, logs

    def test_empty_fetch_keeps_old(self):
        out, logs = self.broken_run()
        saved = json.loads((self.tmp / "2026-11-06.json").read_text(encoding="utf-8"))
        self.assertEqual(len(saved["news"]), 10)
        self.assertEqual(len(saved["quotes"]), 20)
        self.assertTrue(saved["errors"][-1].endswith(D.KEEP_NOTE_TAIL), saved["errors"])
        self.assertIn("只拿到新聞 0 則", saved["errors"][-1])
        self.assertTrue(any("保留先前較完整的資料" in m for m in logs), logs)
        self.assertEqual(len(out["news"]), 10)
        # 再失敗幾次，註記不會無限累積
        for _ in range(8):
            self.broken_run()
        saved = json.loads((self.tmp / "2026-11-06.json").read_text(encoding="utf-8"))
        self.assertLessEqual(sum(e.endswith(D.KEEP_NOTE_TAIL) for e in saved["errors"]), 5)
        self.assertIn("舊錯誤", saved["errors"])
        self.assertFalse(list(self.tmp.glob("*.tmp")))

    def test_rules(self):
        o = dict(news=[1] * 10, quotes=[1] * 20)
        self.assertIsNone(D.keep_old_reason(None, dict(news=[], quotes=[])))
        self.assertIsNone(D.keep_old_reason(o, dict(news=[1] * 12, quotes=[1] * 20)))
        self.assertIsNone(D.keep_old_reason(o, dict(news=[1] * 5, quotes=[1] * 10)))       # 剛好一半：寫
        self.assertIsNotNone(D.keep_old_reason(o, dict(news=[1] * 4, quotes=[1] * 20)))    # 新聞不到一半
        self.assertIsNotNone(D.keep_old_reason(o, dict(news=[1] * 10, quotes=[1] * 9)))    # 報價不到一半
        self.assertIsNotNone(D.keep_old_reason(o, dict(news=[], quotes=[1] * 20)))
        self.assertIsNone(D.keep_old_reason(dict(news=[], quotes=[1] * 20), dict(news=[], quotes=[1] * 20)))

    def test_corrupt_old_is_replaced(self):
        (self.tmp / "2026-11-06.json").write_text("{壞掉", encoding="utf-8")
        out, _ = self.broken_run()
        saved = json.loads((self.tmp / "2026-11-06.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["news"], [])
        self.assertEqual(out["news"], [])


class Lock(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_lock_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_busy_and_inherited(self):
        lock = self.tmp / "logs" / ".run_daily.lock"
        lock.parent.mkdir()
        holder = open(lock, "w")
        fcntl.flock(holder.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            with mock.patch.dict(os.environ, {RS.LOCK_FD_ENV: ""}):
                with self.assertRaises(RS.LockBusy):
                    RS.acquire_lock(lock)
            # run_daily.sh 的情形：鎖由繼承的 fd 握著 → 不鎖死自己
            with mock.patch.dict(os.environ, {RS.LOCK_FD_ENV: str(holder.fileno())}):
                self.assertIsNone(RS.acquire_lock(lock))
        finally:
            holder.close()
        with mock.patch.dict(os.environ, {RS.LOCK_FD_ENV: ""}):
            f = RS.acquire_lock(lock)
            self.assertIsNotNone(f)
            f.close()

    def test_gfd_all_refuses_when_locked(self):
        # 專案程式碼複製到暫存（只複製程式，data/ 是空的），另一個行程握著鎖時跑 gfd.py all
        proj = self.tmp / "proj"
        shutil.copytree(ROOT / "gfd", proj / "gfd", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(ROOT / "gfd.py", proj / "gfd.py")
        (proj / "logs").mkdir()
        holder = subprocess.Popen(["flock", "-n", str(proj / "logs" / ".run_daily.lock"), "sleep", "30"])
        try:
            for _ in range(50):
                r = subprocess.run(["flock", "-n", str(proj / "logs" / ".run_daily.lock"), "true"])
                if r.returncode != 0:
                    break
                subprocess.run(["sleep", "0.1"])
            env = {k: v for k, v in os.environ.items() if k not in (RS.LOCK_FD_ENV,)}
            r = subprocess.run([sys.executable, "gfd.py", "all"], cwd=proj, capture_output=True, text=True, env=env, timeout=60)
        finally:
            holder.kill()
            holder.wait()
        self.assertEqual(r.returncode, 75, r.stdout + r.stderr)
        self.assertIn("另一個更新正在跑", r.stdout)
        self.assertFalse((proj / "data" / "status" / "progress.json").exists())


class Status(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_status_"))
        self.prog = self.tmp / "progress.json"
        self.out = self.tmp / "last_run.json"
        self.sent = []

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fin(self, rc, **kw):
        return RS.finish(rc, "2026-11-09T07:30:01+08:00", progress_path=self.prog, out_path=self.out,
                         notify_fn=lambda t, b: self.sent.append((t, b)), **kw)

    def test_progress_and_partial(self):
        p = RS.Progress(run_id="r1", path=self.prog)
        p.start("history"); p.ok("history")
        p.start("analyze"); p.fail("analyze", TypeError("unsupported format string passed to NoneType.__format__"))
        p.start("build"); p.ok("build"); p.finish("partial")
        out = self.fin(3, run_id="r1", deploy="0")
        self.assertEqual((out["result"], out["failed_step"], out["deploy"]), ("partial", "analyze", "ok"))
        self.assertIn("NoneType", out["error"])
        self.assertEqual(json.loads(self.out.read_text(encoding="utf-8"))["result"], "partial")
        self.assertEqual(len(self.sent), 1)
        self.assertIn("重算分析", self.sent[0][1])

    def test_timeout_names_running_step(self):
        p = RS.Progress(run_id="r2", path=self.prog)
        p.start("history"); p.ok("history"); p.start("analyze")   # 被 timeout 殺掉時停在 analyze
        out = self.fin(124, run_id="r2", timeout_sec=3)
        self.assertEqual((out["result"], out["failed_step"]), ("timeout", "analyze"))
        self.assertIn("3 秒", out["error"])
        self.assertEqual(len(self.sent), 1)

    def test_failed_names_build(self):
        p = RS.Progress(run_id="r4", path=self.prog)
        p.start("history"); p.fail("history", RuntimeError("x"))
        p.start("build"); p.fail("build", SystemExit("找不到 data/analysis.json")); p.finish("failed")
        out = self.fin(1, run_id="r4")
        self.assertEqual((out["result"], out["failed_step"], out["failed_steps"]), ("failed", "build", ["history", "build"]))
        self.assertIn("analysis.json", out["error"])

    def test_failed_without_progress_uses_log(self):
        RS.Progress(run_id="old-run", path=self.prog).finish("ok")    # 上一次的進度，不能拿來報這次
        log = self.tmp / "daily.log"
        log.write_text("舊的內容\n=== 2026-11-09 07:30:01 ===\nTraceback (most recent call last):\nModuleNotFoundError: No module named 'x'\n",
                       encoding="utf-8")
        out = self.fin(1, run_id="new-run", log_path=log, log_offset=len("舊的內容\n".encode()))
        self.assertEqual(out["result"], "failed")
        self.assertIsNone(out["failed_step"])
        self.assertIn("ModuleNotFoundError", out["error"])

    def test_ok_no_notify(self):
        RS.Progress(run_id="r3", path=self.prog).finish("ok")
        out = self.fin(0, run_id="r3", deploy="0")
        self.assertEqual(out["result"], "ok")
        self.assertEqual(self.sent, [])
        out = self.fin(0, run_id="r3", deploy="1")       # 部署失敗也要通知
        self.assertEqual(out["deploy"], "failed")
        self.assertEqual(len(self.sent), 1)

    def test_notify_silent_failures(self):
        with mock.patch.dict(os.environ, {RS.NOTIFY_ENV: str(self.tmp / "no_such_notify")}):
            self.assertFalse(RS.notify("t", "b"))
        with mock.patch.dict(os.environ, {RS.NOTIFY_ENV: ""}):
            self.assertFalse(RS.notify("t", "b"))
        fake = self.tmp / "fake_notify"
        rec = self.tmp / "notify.log"
        fake.write_text(f'#!/bin/sh\necho "$DBUS_SESSION_BUS_ADDRESS|$DISPLAY|$*" >> "{rec}"\n')
        fake.chmod(0o755)
        env = {RS.NOTIFY_ENV: str(fake)}
        with mock.patch.dict(os.environ, env):
            os.environ.pop("DISPLAY", None)
            os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
            self.assertTrue(RS.notify("標題", "內容"))
        line = rec.read_text(encoding="utf-8")
        self.assertIn("|:0|", line)
        self.assertIn("標題", line)


class GitMaintenance(unittest.TestCase):
    def test_only_gh_pages_reflog(self):
        if not shutil.which("git"):
            self.skipTest("沒有 git")
        tmp = pathlib.Path(tempfile.mkdtemp(prefix="gfd_git_"))
        try:
            env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
                       GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
            git = lambda *a, cwd=tmp / "repo", e=None: subprocess.run(["git", *a], cwd=cwd, env=dict(env, **(e or {})),  # noqa: E731
                                                                      capture_output=True, text=True, check=True).stdout
            subprocess.run(["git", "init", "-q", "--bare", str(tmp / "remote.git")], check=True, env=env)
            (tmp / "repo").mkdir()
            git("init", "-q", "-b", "main")
            git("remote", "add", "origin", str(tmp / "remote.git"))
            shutil.copy(ROOT / "git_maintenance.sh", tmp / "repo" / "git_maintenance.sh")
            (tmp / "repo" / "a.txt").write_text("a")
            old = "2026-10-01T00:00:00+00:00"
            git("add", "."); git("commit", "-q", "-m", "c1", e={"GIT_COMMITTER_DATE": old, "GIT_AUTHOR_DATE": old})
            main_reflog_before = git("reflog", "show", "main")
            # 10 次舊部署（假裝 10 天前，物件 mtime 也改舊）＋1 次新部署
            for i in range(11):
                stamp = old if i < 10 else None
                e = {"GIT_COMMITTER_DATE": stamp} if stamp else {}
                blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=tmp / "repo", input=f"page {i}" * 500,
                                      capture_output=True, text=True, env=env, check=True).stdout.strip()
                tree = subprocess.run(["git", "mktree"], cwd=tmp / "repo", input=f"100644 blob {blob}\tindex.html\n",
                                      capture_output=True, text=True, env=env, check=True).stdout.strip()
                commit = git("commit-tree", tree, "-m", f"deploy {i}", e=e).strip()
                git("push", "-q", "--force", "origin", f"{commit}:refs/heads/gh-pages", e=e)
                git("update-ref", "-m", "push", "refs/remotes/origin/gh-pages", commit, e=e)   # push 對沒有 fetch refspec 的 remote 不一定寫追蹤 ref
            objdir = tmp / "repo" / ".git" / "objects"
            for f in objdir.glob("??/*"):
                os.utime(f, (dt.datetime(2026, 10, 1).timestamp(),) * 2)
            n_before = len(git("reflog", "show", "refs/remotes/origin/gh-pages").splitlines())
            out = subprocess.run(["./git_maintenance.sh"], cwd=tmp / "repo", env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            n_after = len(git("reflog", "show", "refs/remotes/origin/gh-pages").splitlines())
            self.assertEqual(n_before, 11)
            self.assertLessEqual(n_after, 1, out.stdout)
            self.assertEqual(git("reflog", "show", "main"), main_reflog_before)        # main 的 reflog 不動
            git("cat-file", "-e", "refs/remotes/origin/gh-pages^{tree}")                # 最新部署還在
            git("cat-file", "-e", "main^{tree}")
            loose = int(git("count-objects").split()[0])
            self.assertEqual(loose, 0, out.stdout)                                      # 舊部署被清掉、剩下的被打包
            self.assertTrue(list((objdir / "pack").glob("*.pack")))
            self.assertIn("[git-maint]", out.stdout)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=1)
