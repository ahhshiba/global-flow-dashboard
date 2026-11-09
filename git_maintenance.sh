#!/usr/bin/env bash
# 本機 .git 瘦身（2026-11-09）。deploy_pages.sh 每次部署後呼叫；也可以手動跑一次看前後大小：./git_maintenance.sh --force
#
# 原因：每次部署都寫一份新的頁面與資料 blob 和一個不在任何分支上的部署 commit，只有 refs/remotes/origin/gh-pages 指著最新那個；
# 但這個 ref 的 reflog 會記住每一次推送的舊 commit，git prune 因此清不掉舊部署（2026-11-09：.git 230MB、2005 個 loose 物件、0 pack、reflog 約 298 筆）。
# 做法：
#   1. 只對 refs/remotes/origin/gh-pages 的 reflog 清掉三天以前的紀錄（main 與其他分支的 reflog 不碰）
#   2. git prune --expire=3.days.ago：清掉三天以上、已經沒有任何引用的物件
#   3. 每 7 天一次、或 loose 物件超過 GFD_LOOSE_MAX（預設 1000）時 git repack -a -d：把還有引用的物件打包（不用 git gc，
#      因為 gc 會依預設期限清所有分支的 reflog）；--force 不管間隔直接打包
# 任何一步失敗只印警告、結束碼 0（瘦身是附加功能，不能讓部署或每日更新失敗）。
set -uo pipefail
cd "$(dirname "$0")"
git rev-parse --git-dir >/dev/null 2>&1 || { echo "[git-maint] 這裡不是 git repo，略過"; exit 0; }
FORCE=0; [ "${1:-}" = "--force" ] && FORCE=1
COMMON="$(git rev-parse --git-common-dir)"
STAMP="$COMMON/gfd-last-repack"
LOOSE_MAX="${GFD_LOOSE_MAX:-1000}"
size() { du -sh "$COMMON" 2>/dev/null | cut -f1; }
loose() { git count-objects | awk '{print $1}'; }
BEFORE="$(size)"; LOOSE_BEFORE="$(loose)"
if git show-ref --verify --quiet refs/remotes/origin/gh-pages; then
  git reflog expire --expire=3.days.ago --expire-unreachable=3.days.ago refs/remotes/origin/gh-pages \
    || echo "[git-maint] 警告：清 gh-pages reflog 失敗"
fi
git prune --expire=3.days.ago || echo "[git-maint] 警告：git prune 失敗"
AGE_OK=0
if [ -f "$STAMP" ] && [ -n "$(find "$STAMP" -mtime -7 2>/dev/null)" ]; then AGE_OK=1; fi
if [ "$FORCE" -eq 1 ] || [ "$AGE_OK" -eq 0 ] || [ "$(loose)" -gt "$LOOSE_MAX" ]; then
  if git repack -a -d -q; then
    touch "$STAMP"
    git prune --expire=3.days.ago || true
  else
    echo "[git-maint] 警告：git repack 失敗"
  fi
fi
echo "[git-maint] .git ${BEFORE} → $(size)，loose 物件 ${LOOSE_BEFORE} → $(loose)，gh-pages reflog $(git reflog show refs/remotes/origin/gh-pages 2>/dev/null | wc -l) 筆"
exit 0
