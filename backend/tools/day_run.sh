#!/usr/bin/env bash
# Start the day run of WP-0.9 (tools/live_day.py) at the right time, and keep the machine awake.
#
#     tools/day_run.sh [--at HH:MM | --now] [--port N] [--config PATH] [-- options of live_day.py]
#
# It waits until HH:MM New York (08:45 by default) on the next weekday on which that time is still
# ahead, then runs tools/live_day.py, which runs 25 hours by default. --now starts at once; a drop
# or the removal whose time has passed is then skipped. Holidays are not looked at: on a closed
# day, start it on the next trading day. Options after "--" go to live_day.py as they are, for
# example "-- --until +60" or "-- --fake".
#
# The run listens on port 8790 (--port), not on the configured one: 8740 is the backend's, and 4178
# to 4183 are the browser suite's, which other captures use (decided 2026-11-30, owner). The app is
# at the configured listen address on that port.
#
# The machine must not sleep during the wait or the run: on macOS everything runs under
# caffeinate, on Linux under systemd-inhibit where it exists. The machine should be idle from 09:30
# to 16:00 New York, when the timings are taken (QA-08); the script warns when the load is high at
# the start. To keep it running when the terminal closes:
#
#     nohup tools/day_run.sh > ../data/measurements/day_run.out 2>&1 &
#
# It reads the configuration and the environment file as the backend does, and changes nothing
# itself.

set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$here"

at="08:45"
port="8790"
config="../config/s3t.toml"
while [ $# -gt 0 ]; do
    case "$1" in
        --at) at="$2"; shift 2 ;;
        --now) at="now"; shift ;;
        --port) port="$2"; shift 2 ;;
        --config) config="$2"; shift 2 ;;
        --) shift; break ;;
        -h|--help) sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "unknown option: $1 (options of live_day.py go after --)" >&2; exit 2 ;;
    esac
done

# Keep the machine awake: run this same script again under the platform's tool, once.
if [ -z "${S3T_DAY_RUN_AWAKE:-}" ]; then
    export S3T_DAY_RUN_AWAKE=1
    if command -v caffeinate >/dev/null; then
        exec caffeinate -is "$0" --at "$at" --port "$port" --config "$config" -- "$@"
    elif command -v systemd-inhibit >/dev/null; then
        exec systemd-inhibit --what=sleep:idle --why="s3t day run" \
            "$0" --at "$at" --port "$port" --config "$config" -- "$@"
    else
        echo "warning: nothing keeps the machine awake; make sure it does not sleep" >&2
    fi
fi

# The instant to start, as seconds since 1970, and its text in New York and local time.
read -r target text <<<"$(uv run python - "$at" <<'EOF'
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ny = ZoneInfo("America/New_York")
now = datetime.now(ny)
if sys.argv[1] == "now":
    start = now
else:
    hour, minute = (int(x) for x in sys.argv[1].split(":"))
    start = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    while start <= now or start.weekday() >= 5:
        start += timedelta(days=1)
local = start.astimezone()
print(int(start.timestamp()), f"{start:%a_%Y-%m-%d_%H:%M}_New_York_({local:%H:%M}_local)")
EOF
)"

echo "day run: starts ${text//_/ }; Ctrl-C ends the wait"
while [ "$(date +%s)" -lt "$target" ]; do
    left=$(( target - $(date +%s) ))
    sleep $(( left < 30 ? left : 30 ))
done

load="$(uptime | sed 's/.*load averages*: //')"
echo "day run: starting now; load averages ${load}"
first="${load%%[ ,]*}"
if awk -v l="$first" 'BEGIN { exit !(l > 4) }'; then
    echo "warning: the machine is not idle (1-minute load ${first}); timings from 09:30 to 16:00" \
        "New York need an idle machine" >&2
fi

echo "day run: the app is on port ${port}"
exec uv run python tools/live_day.py --config "$config" --port "$port" "$@"
