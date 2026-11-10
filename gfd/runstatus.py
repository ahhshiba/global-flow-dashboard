"""每日更新的執行狀態、鎖與失敗通知（2026-11-09：11-02～11-09 排程因一個例外停更一週卻沒人發現）。

  data/status/progress.json   gfd.py all 執行中逐步寫入：run_id、開始時間、目前步驟、已完成／失敗的步驟、各步驟錯誤最後一行
  data/status/last_run.json   run_daily.sh 結束時寫入（python3 -m gfd.runstatus finish ...）：開始、結束、結果 ok／partial／failed／timeout、
                              結束碼、失敗步驟、錯誤最後一行、部署結果。兩份都原子寫入（先寫 .tmp 再改名）。
鎖：logs/.run_daily.lock（和 run_daily.sh 的 flock 同一把）。run_daily.sh 已持有時以 GFD_LOCK_FD 告知繼承的 fd，
gfd.py 對那個 fd 再 flock 一次（同一個開啟的檔案描述，不會鎖死自己），確認真的握著鎖。
通知：只用本機桌面通知 notify-send；cron 環境自己補 DISPLAY／DBUS_SESSION_BUS_ADDRESS，拿不到或失敗就略過，不報錯。
"""
import argparse
import datetime as dt
import fcntl
import json
import os
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
STATUS_DIR = ROOT / "data" / "status"
LOCK_PATH = ROOT / "logs" / ".run_daily.lock"
LOCK_FD_ENV = "GFD_LOCK_FD"          # run_daily.sh 已持有鎖時設成那個 fd 號碼（例：9）
NOTIFY_ENV = "GFD_NOTIFY_CMD"        # 只給測試用：換掉 notify-send（例：寫檔的假程式）；設成空字串＝不通知
TPE = dt.timezone(dt.timedelta(hours=8))
STEP_LABEL = {"history": "抓歷史資料", "analyze": "重算分析", "daily": "匯入鉅亨每日", "news": "時事分析",
              "build": "產出網頁", "deploy": "部署公開版", "hedge_ledger": "避險帳本"}


def now_iso():
    return dt.datetime.now(TPE).isoformat(timespec="seconds")


def write_json(path, obj):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def read_json(path):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None


# ── 鎖 ──
class LockBusy(Exception):
    pass


def acquire_lock(path=None):
    """拿每日更新的鎖（非阻塞）。回傳要保持開著的檔案物件（或 None＝沿用呼叫端繼承的鎖）；拿不到丟 LockBusy。"""
    fd = os.environ.get(LOCK_FD_ENV)
    if fd and fd.isdigit():
        try:
            a, b = os.fstat(int(fd)), os.stat(path or LOCK_PATH)
            if (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino):
                raise OSError("繼承的 fd 不是鎖檔")
            fcntl.flock(int(fd), fcntl.LOCK_EX | fcntl.LOCK_NB)   # 同一個開啟的檔案描述：已持有就直接成功
            return None
        except OSError:
            pass                                                 # fd 不對（例：手動亂設）：照一般方式自己拿
    p = pathlib.Path(path or LOCK_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    f = open(p, "a")  # noqa: SIM115 - 要一直開著到行程結束
    try:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise LockBusy(str(p)) from None
    return f


# ── gfd.py all 的逐步進度 ──
class Progress:
    def __init__(self, run_id=None, path=None):
        self.path = pathlib.Path(path or STATUS_DIR / "progress.json")
        self.d = dict(run_id=run_id or os.environ.get("GFD_RUN_ID") or now_iso(), started=now_iso(), step=None,
                      done=[], failed=[], errors={}, ended=None, result=None)
        self._save()

    def _save(self):
        try:
            write_json(self.path, self.d)
        except OSError as e:          # 狀態檔寫不進去不能讓更新本身失敗
            print(f"[status] 警告：寫不進 {self.path}：{e}")

    def start(self, step):
        self.d["step"] = step
        self._save()

    def ok(self, step):
        if step not in self.d["done"]:
            self.d["done"].append(step)
        self.d["step"] = None
        self._save()

    def fail(self, step, exc):
        if step not in self.d["failed"]:
            self.d["failed"].append(step)
        self.d["errors"][step] = last_line(exc)
        self.d["step"] = None
        self._save()

    def finish(self, result):
        self.d.update(ended=now_iso(), result=result, step=None)
        self._save()


def last_line(exc):
    if isinstance(exc, BaseException):
        s = f"{type(exc).__name__}: {exc}"
    else:
        s = str(exc)
    lines = [x.strip() for x in s.strip().splitlines() if x.strip()]
    return (lines[-1] if lines else s)[:300]


# ── run_daily.sh 結束時：合併成 last_run.json，失敗就通知 ──
def _log_tail_error(log_path, offset):
    """這次執行寫進 log 的部分（從 offset 起）裡，最後一行像錯誤的字句；找不到回最後一行非空白。"""
    try:
        with open(log_path, "rb") as f:
            f.seek(max(0, int(offset or 0)))
            text = f.read().decode("utf-8", "replace")
    except (OSError, ValueError):
        return None
    lines = [x.strip() for x in text.splitlines() if x.strip() and not x.startswith("=== ")]
    for x in reversed(lines):
        if any(k in x for k in ("Error", "Exception", "Traceback", "失敗", "逾時", "Killed")):
            return x[:300]
    return lines[-1][:300] if lines else None


def finish(rc, started, run_id=None, timeout_sec=None, log_path=None, log_offset=0, deploy=None,
           progress_path=None, out_path=None, notify_fn=None):
    """rc：gfd.py all 的結束碼（0 成功、3 部分步驟失敗但網頁有產出、124／137 逾時、其他＝失敗）。
    deploy：None＝沒跑、0＝成功、其他＝失敗。回傳寫入的 dict。"""
    rc = int(rc)
    prog = read_json(progress_path or STATUS_DIR / "progress.json") or {}
    if run_id and prog.get("run_id") != run_id:
        prog = {}                     # 不是這次的進度（gfd.py 還沒開始寫就掛了）：不要拿上一次的步驟來報
    if rc in (124, 137):
        result = "timeout"
    elif rc == 0:
        result = "ok"
    elif rc == 3:
        result = "partial"
    else:
        result = "failed"
    failed_steps = list(prog.get("failed") or [])
    # 逾時／中途掛掉：當時正在跑的步驟；整體失敗：最後一個失敗的步驟（就是讓網頁沒產出的那一步）；部分失敗：第一個失敗的步驟
    failed_step = (prog.get("step") if result in ("timeout", "failed") and prog.get("step") else None) \
        or ((failed_steps[-1] if result == "failed" else failed_steps[0]) if failed_steps else None)
    errors = prog.get("errors") or {}
    error = errors.get(failed_step) if failed_step else None
    if result == "timeout":
        error = f"超過整體時限 {timeout_sec} 秒被終止" + (f"（當時在「{STEP_LABEL.get(failed_step, failed_step)}」）" if failed_step else "")
    elif result == "failed" and not error:
        error = _log_tail_error(log_path, log_offset) if log_path else None
    dep = None if deploy in (None, "") else ("ok" if int(deploy) == 0 else "failed")
    out = dict(run_id=run_id or prog.get("run_id"), started=started, ended=now_iso(), result=result, exit_code=rc,
               failed_step=failed_step, failed_steps=failed_steps, error=error, deploy=dep,
               timeout_sec=int(timeout_sec) if timeout_sec else None, log=str(log_path) if log_path else None)
    write_json(out_path or STATUS_DIR / "last_run.json", out)
    if result != "ok" or dep == "failed":
        what = {"timeout": "逾時被終止", "failed": "失敗", "partial": "部分步驟失敗"}.get(result, "完成")
        body = (f"結果：{what}（結束碼 {rc}）" + (f"；步驟：{STEP_LABEL.get(failed_step, failed_step)}" if failed_step else "")
                + (f"\n{error}" if error else "") + ("\n部署公開版失敗" if dep == "failed" else "")
                + (f"\nlog：{log_path}" if log_path else ""))
        (notify_fn or notify)("資金流向觀測台：每日更新" + ("有問題" if result == "ok" else what), body)
    return out


def _session_env():
    """cron 沒有桌面環境變數：DISPLAY 預設 :0，DBUS 用 /run/user/<uid>/bus（存在才設）。"""
    env = dict(os.environ)
    env.setdefault("DISPLAY", ":0")
    if not env.get("DBUS_SESSION_BUS_ADDRESS"):
        bus = f"/run/user/{os.getuid()}/bus"
        if os.path.exists(bus):
            env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return env


def notify(title, body):
    """本機桌面通知；沒有 notify-send、沒有桌面 session、或任何錯誤都安靜略過（回傳 False）。"""
    cmd = os.environ.get(NOTIFY_ENV)
    if cmd == "":
        return False
    exe = cmd or shutil.which("notify-send")
    if not exe:
        return False
    try:
        r = subprocess.run([exe, "-u", "critical", "-a", "資金流向觀測台", title, body], env=_session_env(),
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        return r.returncode == 0
    except Exception:  # noqa: BLE001 - 通知只是附加功能，絕不讓排程因它失敗
        return False


def main(argv=None):
    ap = argparse.ArgumentParser(description="寫 data/status/last_run.json（run_daily.sh 結束時呼叫）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("finish")
    f.add_argument("--rc", required=True)
    f.add_argument("--started", required=True)
    f.add_argument("--run-id")
    f.add_argument("--timeout-sec")
    f.add_argument("--log")
    f.add_argument("--log-offset", default="0")
    f.add_argument("--deploy", default="")
    a = ap.parse_args(argv)
    out = finish(a.rc, a.started, run_id=a.run_id, timeout_sec=a.timeout_sec, log_path=a.log, log_offset=a.log_offset,
                 deploy=a.deploy)
    print(f"[status] 結果 {out['result']}（結束碼 {out['exit_code']}）" + (f"，步驟 {out['failed_step']}" if out["failed_step"] else "")
          + (f"：{out['error']}" if out["error"] else "") + (f"；部署 {out['deploy']}" if out["deploy"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
