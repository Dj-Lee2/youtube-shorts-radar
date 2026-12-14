#!/bin/bash
# 떡상레이더 수집 한 바퀴 — crontab */20, 한 번에 하나만
set -eu
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")/.."
# 저장소 밖 설정(있으면): RADAR_YT_API_KEY(영상 상세를 공식 API로), RADAR_LOG_DIR 등
[ ! -f deploy/local.env ] || { set -a; . deploy/local.env; set +a; }
if [ "${RADAR_MODE:-official}" != private ]; then
    LOG_DIR="${RADAR_LOG_DIR:-$PWD/logs}"
    mkdir -p "$LOG_DIR"
    exec 9>/tmp/radar-cycle.lock
    flock -n 9 || exit 0
    timeout 10m python3 collector/official.py cycle --searches 1 --refresh-limit 100 >> "$LOG_DIR/radar-collect.log" 2>&1
    exit $?
fi
LOG="${RADAR_LOG_DIR:-$PWD/logs}/radar-collect.log"
mkdir -p "$(dirname "$LOG")"
exec 9>/tmp/radar-cycle.lock
flock -n 9 || exit 0
echo "== $(date -Is) cycle" >> "$LOG"
timeout 25m python3 collector/radar.py cycle --minutes "${RADAR_MINUTES:-18}" >> "$LOG" 2>&1
echo "exit=$?" >> "$LOG"
