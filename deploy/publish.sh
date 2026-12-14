#!/bin/bash
# 서빙용 DB를 만들어 화면 서버 자리에 바로 놓기(수집기와 화면 서버가 같은 기기일 때, crontab 매시).
# 파이에서 수집하던 시절의 push.sh(만들어서 rsync) 대신. export가 임시 파일에 쓰고 os.replace로 바꿔 끼우므로
# 화면 서버는 쓰다 만 파일을 읽지 않는다.
# 설정(deploy/local.env, 저장소 밖): RADAR_SERVE_OUT(서빙 DB 경로), RADAR_LOG_DIR
set -eu
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")/.."
[ ! -f deploy/local.env ] || { set -a; . deploy/local.env; set +a; }
if [ "${RADAR_MODE:-official}" != private ]; then
    LOG_DIR="${RADAR_LOG_DIR:-$PWD/logs}"
    OUT="${RADAR_OFFICIAL_SERVE_OUT:-${RADAR_SERVE_OUT:-$PWD/data/official-serve.db}}"
    mkdir -p "$LOG_DIR"
    exec 9>/tmp/radar-publish.lock
    flock -n 9 || exit 0
    timeout 10m python3 collector/official.py export --out "$OUT" >> "$LOG_DIR/radar-publish.log" 2>&1
    exit $?
fi
LOG="${RADAR_LOG_DIR:-$PWD/logs}/radar-publish.log"
mkdir -p "$(dirname "$LOG")"
exec 9>/tmp/radar-publish.lock
flock -n 9 || exit 0
echo "== $(date -Is) publish" >> "$LOG"
timeout 20m python3 collector/radar.py export --out "${RADAR_SERVE_OUT:-$PWD/data/serve.db}" >> "$LOG" 2>&1
echo "exit=$?" >> "$LOG"
