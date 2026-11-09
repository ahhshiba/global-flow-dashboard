#!/usr/bin/env bash
# 每日更新：歷史快取超過 7 天才重抓 → 重算分析 → 匯入今日鉅亨網 → 產出 dashboard.html → 部署公開版
# 2026-11-09：整體逾時（GFD_TIMEOUT 秒，預設 45 分鐘；近 30 次實際 3～14 分鐘、全部 96 次最長 15 分鐘）、
# 結束碼寫進 log、data/status/last_run.json（開始／結束／結果 ok・partial・failed・timeout／失敗步驟／錯誤最後一行），
# 有問題就跳本機桌面通知（gfd/runstatus.py）。gfd.py all 結束碼：0 成功、3 部分步驟失敗但網頁有產出（照樣部署）、其他＝失敗（不部署）。
set -uo pipefail
cd "$(dirname "$0")"
mkdir -p logs
LOG="logs/daily_$(date +%Y%m).log"
exec >> "$LOG" 2>&1
exec 9> logs/.run_daily.lock
if ! flock -n 9; then
  echo "=== $(date '+%F %T') 上一次更新還在跑，這次略過 ==="
  exit 0
fi
TIMEOUT="${GFD_TIMEOUT:-2700}"
DEPLOY_TIMEOUT="${GFD_DEPLOY_TIMEOUT:-600}"
STARTED="$(date --iso-8601=seconds)"
RUN_ID="run-$(date +%Y%m%dT%H%M%S)-$$"
LOG_OFFSET="$(stat -c %s "$LOG" 2>/dev/null || echo 0)"
echo "=== $(date '+%F %T') ==="
# GFD_LOCK_FD：告訴 gfd.py 鎖已經由這裡的 fd 9 握著（它對同一個 fd 再 flock 一次確認，不會鎖死自己）
GFD_LOCK_FD=9 GFD_RUN_ID="$RUN_ID" timeout --kill-after=60 "$TIMEOUT" python3 gfd.py all
RC=$?
case "$RC" in
  0) echo "=== gfd.py all 結束碼 0（成功）===" ;;
  3) echo "=== gfd.py all 結束碼 3（部分步驟失敗，網頁仍有產出）===" ;;
  124|137) echo "=== gfd.py all 結束碼 $RC（超過整體時限 ${TIMEOUT} 秒被終止）===" ;;
  *) echo "=== gfd.py all 結束碼 $RC（失敗）===" ;;
esac

# 有 git repo 且有 origin、網頁有產出（0 或 3）才更新 GitHub Pages 公開示範版（部署失敗不影響本機更新，但會記進狀態檔並通知）
DEPLOY_RC=""
if { [ "$RC" -eq 0 ] || [ "$RC" -eq 3 ]; } && [ -d .git ] && [ -f docs/index.html ]; then
  timeout --kill-after=30 "$DEPLOY_TIMEOUT" ./deploy_pages.sh
  DEPLOY_RC=$?
  [ "$DEPLOY_RC" -eq 0 ] || echo "部署 gh-pages 失敗（結束碼 $DEPLOY_RC；檢查 gh auth status）"
fi
python3 -m gfd.runstatus finish --rc "$RC" --started "$STARTED" --run-id "$RUN_ID" --timeout-sec "$TIMEOUT" \
  --log "$LOG" --log-offset "$LOG_OFFSET" --deploy "$DEPLOY_RC" || echo "寫狀態檔失敗（data/status/last_run.json）"
echo "=== done $(date '+%F %T') 結束碼 $RC ==="
exit "$RC"
