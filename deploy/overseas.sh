#!/bin/bash
# Independent bounded international discovery. Install a two-hour timer separately.
set -eu
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
cd "$(dirname "$0")/.."
[ ! -f deploy/local.env ] || { set -a; . deploy/local.env; set +a; }
if [ "${RADAR_MODE:-official}" != private ]; then
    printf '%s\n' 'Private collection path inactive (RADAR_MODE is not private).'
    exit 0
fi
RADAR_OVERSEAS_DB="${RADAR_OVERSEAS_DB:-${RADAR_SERVE_DIR:-$PWD}/data/overseas.db}"
export RADAR_OVERSEAS_DB
LOG_DIR="${RADAR_LOG_DIR:-$PWD/logs}"
mkdir -p "$LOG_DIR" "$(dirname "$RADAR_OVERSEAS_DB")"
exec 9>"${RADAR_OVERSEAS_DB}.lock"
flock -n 9 || exit 0
# No search.list; at most 64 new candidates + 16 refreshes, <= 4 official API units/run.
printf '== %s overseas\n' "$(date -Is)" >> "$LOG_DIR/radar-overseas.log"
timeout 11m python3 collector/overseas.py --seconds 540 --max-videos 64 >> "$LOG_DIR/radar-overseas.log" 2>&1
