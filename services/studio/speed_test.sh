#!/usr/bin/env bash
# Measures the judges' demo on one closed machine that is deleted afterwards (WEB-062): the whole setup of try_on_linux.sh with the stand-in for the AI,
# then 1, 3 and 10 judges at once, three times each, on the machine itself. Made-up data only; the machine needs no open port, no secret and no right at Google.
#   bash speed_test.sh /dev/DISK      as administrator, on a fresh Debian 13 machine; /dev/DISK is an empty second disk
# It goes on by itself. What came out stands on the machine's first serial port, between "SPEED TEST, FROM HERE" and "SPEED TEST, TO HERE".
set -uo pipefail
HERE=$(cd "$(dirname "$0")/host" && pwd)
ALL=/root/speed  # everything that was said on the way
[ "$(id -u)" = 0 ] || { echo "STOP: start it as administrator" >&2; exit 1; }

if [ "${2:-}" != goes-on ]; then  # by itself, so that it does not end with the program that started it
  exec systemd-run -q --unit=speed-test --setenv=HOME=/root bash "$HERE/../speed_test.sh" "${1:-}" goes-on
fi
to_port() { tee -a "$ALL/said" > /dev/ttyS0; }
tell() { echo "speed test, $(date -u '+%H:%M') UTC: $1" | to_port; }
report() {
  local said=$?
  { echo "===== SPEED TEST, FROM HERE ====="
    echo "code $(basename "$(cd "$HERE/../../.." && pwd)")"
    echo "$(sed -n 's/^model name[^:]*: *//p' /proc/cpuinfo | head -1) | $(nproc) core(s) | $(awk '/MemTotal/ { print int($2 / 1024) }' /proc/meminfo) MB of memory"
    grep '^RESULT' "$ALL/try"
    if [ "$(grep -c '^RESULT' "$ALL/try")" = 9 ]; then echo "COMPLETE: nine runs. Proofs of the setup: $(grep -c '^PASS' "$ALL/try") passed, $(grep -c '^FAIL' "$ALL/try") failed"
    else echo "NOT COMPLETE (ended with $said). The last lines:"; tail -40 "$ALL/try"; fi
    echo "===== SPEED TEST, TO HERE ====="; } 2>&1 | to_port
}
mkdir "$ALL" 2> /dev/null || { echo "speed test: it has run here before, so this machine is not fresh" > /dev/ttyS0; exit 1; }
touch "$ALL/try"; trap report EXIT
DISK=$(readlink -f "${1:-}")
[ -b "$DISK" ] || { echo "STOP: no second disk under the name ${1:-(none)}" >> "$ALL/try"; exit 1; }
tell "it starts"

# Google's address for a server's rights is its name server too, and the try puts a stand-in there. So names are asked elsewhere, and Google's helpers rest.
echo 'DPkg::Lock::Timeout "600";' > /etc/apt/apt.conf.d/90speed
{ apt-get update -q && apt-get install -qy --no-install-recommends systemd-resolved python3 curl; } >> "$ALL/try" 2>&1
mkdir -p /etc/systemd/resolved.conf.d /etc/docker
printf '[Resolve]\nDNS=8.8.8.8\nDomains=~.\n' > /etc/systemd/resolved.conf.d/speed.conf
systemctl restart systemd-resolved && ln -sf /run/systemd/resolve/stub-resolv.conf /etc/resolv.conf
systemctl stop google-guest-agent google-guest-agent-manager google-osconfig-agent 2> /dev/null
echo '{"mtu": 1460}' > /etc/docker/daemon.json  # Google's packet size, for the build of the image

cat > "$ALL/judges.py" <<'PY'
"""judges.py REPO URL PASSCODE_FILE ADDRESS JUDGES: load_check.py with its judges at this address, and how much of the processor they needed themselves."""
import http.client
import resource
import sys
import time
from urllib.parse import urlsplit
sys.path.insert(0, sys.argv[1] + "/services/studio")
import load_check


class Judge(load_check.Judge):
    def __init__(self, url, *more, **named):
        super().__init__(url, *more, **named)
        self.line = http.client.HTTPSConnection(urlsplit(url).hostname, timeout=120, source_address=(sys.argv[4], 0))


load_check.Judge = Judge
start = time.monotonic()
good = load_check.run(sys.argv[2], load_check.the_passcode(sys.argv[3]), int(sys.argv[5]))
used = resource.getrusage(resource.RUSAGE_SELF)
print(f"JUDGES {(used.ru_utime + used.ru_stime) / (time.monotonic() - start) * 100:.0f}")
sys.exit(0 if good else 1)
PY
cat > "$ALL/runs.sh" <<'SH'
# Stands in try_on_linux.sh right after the demo answers for the first time: the front door, the firewall and all limits are in place.
rm -f "$WORK/sampling"; sleep 5
/usr/local/sbin/demo-firewall to-visitors  # the speed limit of the line lies on the visitors' side here
stolen() { awk '/^cpu / { print $9, $2 + $3 + $4 + $5 + $6 + $7 + $8 + $9 }' /proc/stat; }
worst() { sed -n "s/^  $1 .*worst *\([0-9.]*\).*/\1/p" "$WORK/run"; }
run() {  # run JUDGES ADDRESS NUMBER
  local before after; before=$(stolen)
  visitor python3 /root/speed/judges.py "$REPO" "https://$TRY_HOST" "$WORK/secrets/DEMO_PASSCODE" "$2" "$1" > "$WORK/run" 2>&1
  local said=$?; after=$(stolen); sed 's/^/        /' "$WORK/run"
  echo "RESULT $1 judge(s), run $3 | first look at the company, worst $(worst 'company, first look') s | approval, worst $(worst 'approve the plan') s | $(grep 'came to the end' "$WORK/run") Turned away: $(grep -c STOPPED "$WORK/run"), asked to wait: $(sed -n 's/.*asked again \([0-9]*\).*/\1/p' "$WORK/run" | awk '{ s += $1 } END { print s + 0 }') | of the processor: the judges themselves $(sed -n 's/^JUDGES //p' "$WORK/run") %, taken by others $(echo "$before $after" | awk '{ printf "%.1f", ($3 - $1) * 100 / ($4 - $2) }') % | load_check.py ended with $said"
  sleep 10
}
for n in 1 2 3; do run 1 203.0.113.21 $n; done
for n in 1 2 3; do run 3 203.0.113.21 $n; done
for n in 1 2 3; do run 10 203.0.113.20 $n; done
exit 0
SH
sed '/^proof "it answers through the front door" wait_up$/,/^must$/ s|^must$|must; . /root/speed/runs.sh|' "$HERE/try_on_linux.sh" > "$HERE/speed_try.sh"
[ "$(grep -c '^must; \. /root/speed/runs.sh$' "$HERE/speed_try.sh")" = 1 ] || { echo "STOP: the runs do not find their place in try_on_linux.sh" >> "$ALL/try"; exit 1; }
tell "the setup, about a quarter of an hour, then nine runs"
bash "$HERE/speed_try.sh" "$DISK" >> "$ALL/try" 2>&1
