#!/bin/bash
# 상위 쇼츠 대본·댓글 모으기 — crontab 2시간마다
set -eu
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")/.."
[ ! -f deploy/local.env ] || { set -a; . deploy/local.env; set +a; }
if [ "${RADAR_MODE:-official}" != private ]; then
    printf '%s\n' 'Private collection path inactive (RADAR_MODE is not private).'
    exit 0
fi
LOG="${RADAR_LOG_DIR:-$PWD/logs}/radar-extras.log"
mkdir -p "$(dirname "$LOG")"
exec 9>/tmp/radar-extras.lock
flock -n 9 || exit 0
echo "== $(date -Is) extras" >> "$LOG"
timeout 40m python3 collector/radar.py extras --limit "${RADAR_EXTRAS:-30}" >> "$LOG" 2>&1
echo "exit=$?" >> "$LOG"
