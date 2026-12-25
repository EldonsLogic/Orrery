#!/usr/bin/env bash
# Tries the server of the judges' demo on a Debian 13 machine that is thrown away afterwards (WEB-062): install.sh, the image, the units, the firewall and the front
# door as they are in RUNBOOK.md. In the place of what lies outside the server stand: a certificate made for this run, the stand-in for the AI, a program that
# answers the two calls to Google, a metadata address of our own, and visitors with addresses from the ranges kept for examples. Nothing is sent to Google, to an
# AI provider or to a judge. The machine needs an empty second disk.
#   sudo bash services/studio/host/try_on_linux.sh /dev/DISK        everything, about 15 minutes
#   sudo bash services/studio/host/try_on_linux.sh after-restart    once more, after a restart of the machine
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../../.." && pwd)
WORK=/root/try
export TRY_HOST=demo.example.test TRY_CERT=$WORK/server.crt TRY_KEY=$WORK/server.key
WORDS="a word of a judge that belongs in no log"  # as in try_parts.py
failed=0
umask 077

die() { echo "STOP: $1" >&2; exit 1; }
say() { printf '\n== %s\n' "$1"; }
proof() {  # proof "what it shows" command...
  local name=$1; shift
  if "$@" > "$WORK/last" 2>&1; then echo "PASS  $name"; else echo "FAIL  $name"; failed=1; fi
  tail -40 "$WORK/last" | sed 's/^/        /'
}
refused() { ! "$@"; }
processor() { sed -n 's/^model name[^:]*: *//p' /proc/cpuinfo | head -1; }
visitor() { ip netns exec visitors "$@"; }
healthy() { visitor curl -fsS -m 3 -o /dev/null "https://$TRY_HOST/healthz" 2>/dev/null; }
wait_up() {  # until the demo answers through the front door; says how long that took
  local start=$SECONDS
  until healthy; do [ $((SECONDS - start)) -lt 240 ] || { echo "no answer within 240 seconds"; return 1; }; sleep 1; done
  echo "answers after $((SECONDS - start)) seconds"
}
wait_new() {  # until another container than the one with this number runs, and answers
  local start=$SECONDS now=""
  until now=$(docker inspect -f '{{.State.Pid}}' demo 2>/dev/null) && [ -n "$now" ] && [ "$now" != 0 ] && [ "$now" != "$1" ]; do
    [ $((SECONDS - start)) -lt 180 ] || { echo "no new container within 180 seconds"; return 1; }; sleep 0.5
  done
  wait_up && echo "$((SECONDS - start)) seconds in all"
}
pid() { docker inspect -f '{{.State.Pid}}' demo; }

# ----- what stands outside the server ---------------------------------------------------------------------------------
outside() {
  ip netns add google && ip netns add visitors || return 1
  ip link add to-google type veth peer name eth0 netns google
  ip link add to-visitors type veth peer name eth0 netns visitors
  ip addr add 198.51.100.1/24 dev to-google; ip addr add 203.0.113.1/24 dev to-visitors
  ip link set to-google up; ip link set to-visitors up
  ip -n google addr add 198.51.100.2/24 dev eth0; ip -n google addr add 169.254.169.254/32 dev eth0
  for n in 7 8 $(seq 20 39); do ip -n visitors addr add "203.0.113.$n/24" dev eth0; done
  for ns in google visitors; do ip -n "$ns" link set lo up; ip -n "$ns" link set eth0 up; done
  ip route replace 169.254.169.254/32 dev to-google src 198.51.100.1  # as at Google: not on the server, one step away
  for part in "google" "alerts $WORK/phone"; do
    # shellcheck disable=SC2086  # two words on purpose
    systemd-run -q --unit="try-${part%% *}" -p NetworkNamespacePath=/run/netns/google -E TRY_CERT -E TRY_KEY python3 "$HERE/try_parts.py" $part || return 1
  done
}
stand_in_ai() {
  docker run -d --rm --name stand-in --network demo-net --read-only --cap-drop ALL "$(sed 's/^IMAGE=//' /etc/demo/image)" \
    python -m services.studio.stand_in_ai --host 0.0.0.0 --port 9000 > /dev/null
}

# ----- proofs that are asked for more than once -----------------------------------------------------------------------
from_container() {  # "refused", "open" or what else happened when a container asks the metadata address
  docker exec demo python -c "
import urllib.error, urllib.request as u
try: print('open', u.urlopen(u.Request('http://169.254.169.254/computeMetadata/v1/', headers={'Metadata-Flavor': 'Google'}), timeout=5).status)
except urllib.error.URLError as e: print('refused' if isinstance(e.reason, ConnectionRefusedError) else repr(e.reason))"
}
is() { local want=$1 got; shift; got=$("$@"); echo "$got"; [ "$got" = "$want" ]; }
metadata_shut() {
  is refused from_container || return 1
  runuser -u www-data -- curl -sS -m 5 -H 'Metadata-Flavor: Google' http://169.254.169.254/computeMetadata/v1/ && { echo "open to the front door"; return 1; }
  curl -fsS -m 5 -o /dev/null -H 'Metadata-Flavor: Google' http://169.254.169.254/computeMetadata/v1/ && echo "the administrator still reaches it, as the start of the demo needs"
}
clean_logs() {  # the words of file $1 stand in no log, in no file of the front door and in no file made on the way
  journalctl --no-pager -o export > "$WORK/journal"
  local places=(/var/log /var/lib/nginx /var/lib/logrotate /var/cache/nginx /var/tmp /tmp "$WORK/journal") found
  found=$(grep -rlaF -f "$1" "${places[@]}" 2>/dev/null)
  [ -z "$found" ] || { echo "found in: $found"; echo "written by: $(journalctl --no-pager -o json | grep -aF -f "$1" | grep -oE '"SYSLOG_IDENTIFIER":"[^"]*"' | sort | uniq -c | tr '\n' ' ')"; return 1; }
  echo "looked through $(wc -l < "$WORK/journal") lines of the journal and $(find "${places[@]}" -type f 2>/dev/null | wc -l) files"
}
search_works() {  # the same search does find a word that was put there
  echo "a word to be found $$" > "$WORK/planted"
  logger "$(cat "$WORK/planted")"; sleep 1
  refused clean_logs "$WORK/planted"
}

finish() {
  say "The end"
  if [ $failed = 0 ]; then echo "ALL PASSED"; else echo "SOMETHING FAILED (see above)"; systemctl status demo nginx --no-pager -l | tail -40; journalctl -u demo -o cat --no-pager | tail -40; fi
  exit $failed
}

[ "$(id -u)" = 0 ] || die "start it with sudo"
grep -q '^VERSION_ID="13"' /etc/os-release || die "it is for Debian 13"

# ===== after a restart of the machine =================================================================================
if [ "${1:-}" = after-restart ]; then
  say "The machine was restarted. The demo waits for Google, as it does when Google does not answer at first"
  for _ in $(seq 60); do systemctl is-active -q demo-firewall && systemctl is-active -q nginx && break; sleep 2; done  # ssh answers earlier than Docker
  systemctl is-active -q demo-firewall && systemctl is-active -q nginx \
    || { journalctl -b -u demo-firewall -u nginx -o cat | tail -20; die "the firewall or the front door did not start by itself"; }
  mkdir -p /run/demo && touch /run/demo/load-run && stand_in_ai && outside || die "the stand-ins do not start"
  proof "the demo comes back by itself after a restart of the machine" wait_up
  proof "the judge is still signed in, the plan approved, the company as it was" visitor python3 "$HERE/try_parts.py" again "$WORK/visit"
  proof "the metadata address is closed to the container and the front door" metadata_shut
  proof "both caps on connections stand" sh -c 'iptables -S INPUT | grep -c connlimit | grep -qx 2'
  month() { local was now; was=$(cut -d' ' -f2 "$WORK/sent"); now=$(nft -j list quota inet demo sent | sed -n 's/.*"used": \([0-9]*\).*/\1/p'); echo "$was before, $now now"; [ "$was" -gt 0 ] && [ "$now" -ge "$was" ]; }
  proof "the count of this month's traffic goes on" month
  proof "/data is the second disk again" findmnt -no SOURCE,FSTYPE,OPTIONS /data
  proof "no secret, no visitor's address and no word of a judge in any log" clean_logs "$WORK/needles"
  finish
fi

# ===== the whole try ==================================================================================================
DISK=${1:-}
[ -b "$DISK" ] || die "name the empty second disk: sudo bash try_on_linux.sh /dev/DISK"
[ ! -e /etc/demo ] && [ ! -e "$WORK" ] || die "this is no fresh machine"
mkdir -p "$WORK/secrets"
cd /

say "The image, built from this code"
export DEBIAN_FRONTEND=noninteractive
{ apt-get update && apt-get install -y --no-install-recommends docker.io docker-cli docker-buildx docker-registry curl openssl ca-certificates iproute2; } > "$WORK/apt" 2>&1 \
  || { tail -20 "$WORK/apt"; die "the packages for the try do not install"; }
printf 'version: 0.1\nstorage: {filesystem: {rootdirectory: /var/lib/docker-registry}}\nhttp: {addr: "127.0.0.1:5000"}\n' > /etc/docker/registry/config.yml
chmod 644 /etc/docker/registry/config.yml; systemctl restart docker-registry
docker build -q -f "$REPO/services/studio/Dockerfile" -t localhost:5000/demo/judges:try "$REPO" > "$WORK/build" 2>&1 || { tail -60 "$WORK/build"; die "the image does not build"; }
for _ in 1 2 3 4 5; do docker push -q localhost:5000/demo/judges:try > "$WORK/push" 2>&1 && break; sleep 2; done
IMAGE=$(docker image inspect -f '{{index .RepoDigests 0}}' localhost:5000/demo/judges:try) || { cat "$WORK/push"; die "the image has no fingerprint"; }
echo "$IMAGE"; processor; docker version -f 'Docker {{.Server.Version}}'; dpkg-query -W -f '${Package} ${Version}\n' containerd

say "What stands outside the server"
openssl rand -hex 16 | tr -d '\n' > "$WORK/secrets/DEMO_PASSCODE"
openssl rand -hex 32 | tr -d '\n' > "$WORK/secrets/DEMO_SECRET"
printf 'https://alert.example.test/hook/%s' "$(openssl rand -hex 16)" > "$WORK/secrets/DEMO_ALERT_URL"
printf 'a real key would stand here %s' "$(openssl rand -hex 16)" > "$WORK/secrets/ANTHROPIC_API_KEY"  # the load run must never ask for it
for s in "$WORK"/secrets/*; do cat "$s"; echo; done > "$WORK/secret-values"
{ cat "$WORK/secret-values"; echo "$WORDS"; echo "Al Noor"; echo "a wrong one, on purpose"; echo "proxy check, not a passcode"
  for n in 7 8 $(seq 20 39); do echo "203.0.113.$n"; done; } > "$WORK/needles"
cat > /usr/local/bin/gcloud <<'STAND_IN'
#!/bin/sh
# Stands in for Google's program: the two calls of the demo, answered only when the metadata address can be reached, as at Google.
set -eu
case "$*" in
  "auth configure-docker localhost:5000 --quiet") exit 0 ;;
  "secrets versions access latest --secret="*" --quiet")
    curl -fsS -m 5 -o /dev/null -H 'Metadata-Flavor: Google' http://169.254.169.254/computeMetadata/v1/instance/service-accounts/default/token
    echo "${5#--secret=}" >> /root/try/asked-for
    exec cat "/root/try/secrets/${5#--secret=}" ;;
esac
echo "not a call of the demo" >&2; exit 2
STAND_IN
chmod 755 /usr/local/bin/gcloud
( cd "$WORK" && openssl req -x509 -newkey rsa:2048 -nodes -days 3 -subj "/CN=made for one run" -addext keyUsage=critical,keyCertSign -keyout ca.key -out ca.crt \
  && openssl req -newkey rsa:2048 -nodes -subj "/CN=$TRY_HOST" -keyout server.key -out server.csr \
  && printf 'subjectAltName=DNS:%s,DNS:alert.example.test\nauthorityKeyIdentifier=keyid\nsubjectKeyIdentifier=hash\n' "$TRY_HOST" > server.ext \
  && openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 3 -extfile server.ext -out server.crt ) > "$WORK/last" 2>&1 \
  || { cat "$WORK/last"; die "no certificate"; }
install -m 644 "$WORK/ca.crt" /usr/local/share/ca-certificates/try.crt && update-ca-certificates > /dev/null 2>&1
printf '203.0.113.1 %s\n198.51.100.2 alert.example.test\n' "$TRY_HOST" >> /etc/hosts
echo "KERNEL==\"$(basename "$DISK")\", SYMLINK+=\"disk/by-id/google-demo-data\"" > /etc/udev/rules.d/99-try.rules  # the name the disk has at Google
udevadm control --reload && udevadm trigger --settle "$DISK"
outside || die "the stand-ins do not start"
touch "$WORK/sampling"  # every command line that runs, five times a second, until this file is gone
while [ -e "$WORK/sampling" ]; do ps --ppid 2 -p 2 --deselect -ww -o args=; sleep 0.2; done | awk '!seen[$0]++ { print; fflush() }' > "$WORK/ps" &

say "install.sh"
setup() { sh "$HERE/install.sh" "$TRY_HOST" 9999-12-31 "$1" > "$WORK/setup" 2>&1; local code=$?; tail -5 "$WORK/setup"; return $code; }
setup_says() { setup "$IMAGE" && grep -q "^$1" "$WORK/setup"; }
state() { iptables -S; nft list table inet demo | sed "s/used .*//"; grep -c /data /etc/fstab; blkid -s UUID -o value "$DISK"; ls -ln /data; cat /etc/demo/* /etc/nginx/nginx.conf; }
proof "an image without a fingerprint is refused" refused setup localhost:5000/demo/judges:try
proof "a fresh server is set up; the front door waits for the certificate" setup_says NEXT
mkdir -p "/etc/letsencrypt/live/$TRY_HOST" && cat "$WORK/server.crt" "$WORK/ca.crt" > "/etc/letsencrypt/live/$TRY_HOST/fullchain.pem" \
  && cp "$WORK/server.key" "/etc/letsencrypt/live/$TRY_HOST/privkey.pem"
proof "with a certificate the same line opens the front door" setup_says DONE
echo "kept" > /data/kept; state > "$WORK/state-1"
proof "a third run is safe" setup_says DONE
state > "$WORK/state-2"
proof "  it changed nothing: the disk, the rules, the settings" diff "$WORK/state-1" "$WORK/state-2"
rm /data/kept
proof "every unit is read without a complaint" systemd-analyze verify demo.service demo-firewall.service demo-watch.service demo-watch.timer
updates() {
  systemctl show -P TimersCalendar apt-daily-upgrade.timer | tee "$WORK/timer"; apt-config dump | grep -E 'Automatic-Reboot|force-conf' | tee "$WORK/reboot"
  grep -q '23:00:00 UTC' "$WORK/timer" && grep -q 'Automatic-Reboot-Time "23:45"' "$WORK/reboot" && grep -q 'Automatic-Reboot "true"' "$WORK/reboot"
}
proof "updates at 23:00 UTC, a restart only when one needs it, at 23:45" updates
proof "logs stay 14 days" sh -c 'systemd-analyze cat-config systemd/journald.conf | grep -E "^(Storage|Max|System)"; systemd-analyze cat-config systemd/journald.conf | grep -qx MaxRetentionSec=14day'

say "The demo starts, with the stand-in for the AI"
mkdir -p /run/demo && touch /run/demo/load-run && stand_in_ai || die "the stand-in for the AI does not start"
systemctl start demo
proof "it answers through the front door" wait_up
start_lines() {
  journalctl -u demo -o cat --no-pager | grep -E '"(rehearsed|started)"' | tail -2 | tee "$WORK/started"
  grep -q '"rehearsed", "ok": true' "$WORK/started" && grep -q '"ai": true, "ai_stand_in": true, "alert": true, "ip_header": "X-Forwarded-For"' "$WORK/started"
}
proof "the start says: the whole way rehearsed, the stand-in in place, the alert set" start_lines
proof "the load run never asked for the real key" refused grep -q ANTHROPIC "$WORK/asked-for"
limits() {
  docker inspect -f '{{.Config.Image}} | read-only {{.HostConfig.ReadonlyRootfs}} | drops {{.HostConfig.CapDrop}} | {{.HostConfig.SecurityOpt}}' demo
  docker inspect -f 'memory {{.HostConfig.Memory}} | {{.HostConfig.PidsLimit}} processes | network {{.HostConfig.NetworkMode}} | {{.HostConfig.PortBindings}}' demo
  docker exec demo grep -E '^(Uid|CapEff|CapBnd|NoNewPrivs)' /proc/1/status | tee "$WORK/rights"
  grep -qP '^Uid:(\t10001){4}$' "$WORK/rights" && grep -qP '^CapEff:\t0+$' "$WORK/rights" && grep -qP '^CapBnd:\t0+$' "$WORK/rights" && grep -qP '^NoNewPrivs:\t1$' "$WORK/rights" \
    && [ "$(docker inspect -f '{{.HostConfig.ReadonlyRootfs}} {{.HostConfig.Memory}} {{.HostConfig.NetworkMode}} {{.Config.Image}}' demo)" = "true 2147483648 demo-net $IMAGE" ]
}
proof "it runs as user 10001 without any right, read-only, with 2 GB, in its own network, from the pinned image" limits

say "The front door"
nginx_files() { find /var/lib/nginx/body /var/lib/nginx/proxy -printf '%p %T@\n' | sort; }
nginx_files > "$WORK/nginx-files"
renewal() {
  mkdir -p /var/www/html/.well-known/acme-challenge && echo found > /var/www/html/.well-known/acme-challenge/try && chmod -R a+rX /var/www/html/.well-known
  is found visitor curl -fsS "http://$TRY_HOST/.well-known/acme-challenge/try"
}
proof "the renewal of the certificate finds its file" renewal
proof "browsers get HTTP/2" is 2 visitor curl -fsS -o /dev/null -w '%{http_version}' "https://$TRY_HOST/demo/"
DEMO_PASSCODE=$(cat "$WORK/secrets/DEMO_PASSCODE"); export DEMO_PASSCODE
proof "one judge goes the whole way (load_check.py)" visitor python3 "$REPO/services/studio/load_check.py" "https://$TRY_HOST" --judges 1 --slow-is-fine --passcode-file "$WORK/secrets/DEMO_PASSCODE"
proof "a second judge goes the whole way and stays" visitor python3 "$HERE/try_parts.py" visit "$WORK/visit"
unset DEMO_PASSCODE
nginx_files > "$WORK/nginx-files-after"
proof "nginx wrote no file for either of them, also not for a message of 100 KB" diff "$WORK/nginx-files" "$WORK/nginx-files-after"
proof "slow visitors, invented addresses and 160 slow connections (check_proxy.py)" visitor python3 "$REPO/services/studio/check_proxy.py" "https://$TRY_HOST"
from_address() { ip -n visitors route replace 203.0.113.0/24 dev eth0 src "$1"; }
other_network() { from_address 203.0.113.8; visitor python3 "$REPO/services/studio/check_proxy.py" "https://$TRY_HOST" --other-network; local said=$?; from_address 203.0.113.7; return $said; }
proof "  a second network is counted by itself (check_proxy.py --other-network)" other_network
proof "  this test can fail: from the first network the same line says so" refused visitor python3 "$REPO/services/studio/check_proxy.py" "https://$TRY_HOST" --other-network
passes_on() {  # the front door as it must not be: it hands on the address that a visitor wrote
  cp /etc/nginx/nginx.conf "$WORK/nginx.conf"
  sed -i 's/X-Forwarded-For $remote_addr/X-Forwarded-For $http_x_forwarded_for/' /etc/nginx/nginx.conf; ! cmp -s /etc/nginx/nginx.conf "$WORK/nginx.conf" && nginx -t -q && systemctl reload nginx; sleep 2
  visitor env PYTHONPATH="$REPO/services/studio" python3 -c 'import sys, check_proxy as c; print(c.invented(c.Site(sys.argv[1]), "X-Forwarded-For") or "changes nothing")' "https://$TRY_HOST" | tee "$WORK/passes-on"
  cp "$WORK/nginx.conf" /etc/nginx/nginx.conf; systemctl reload nginx; sleep 2
  grep -q "a visitor can invent an address" "$WORK/passes-on"
}
proof "  this test can fail: a front door that hands on what a visitor wrote is found out" passes_on
proof "names, https, size, an invented address, the share of one address (check_front.py)" visitor python3 "$HERE/check_front.py" "https://$TRY_HOST"
ulimit -n 20000
proof "a crowd (try_parts.py)" visitor python3 "$HERE/try_parts.py" crowd

say "What the container can reach and write"
open_again() { iptables -D DOCKER-USER -d 169.254.0.0/16 -p tcp ! --dport 53 -j REJECT --reject-with tcp-reset; is "open 200" from_container; }
proof "the metadata address is closed to the container and the front door" metadata_shut
proof "  this test can fail: without the rule the container does reach it" open_again
systemctl restart demo-firewall
proof "  closed again after a restart of the firewall unit" metadata_shut
old=$(pid); systemctl restart docker
proof "Docker restarted: the demo comes back" wait_new "$old"
proof "  and the metadata address is still closed" metadata_shut
stand_in_ai  # the restart of Docker ended it
old=$(pid); iptables -F DOCKER-USER; systemctl restart demo
proof "all rules for containers wiped: the next start of the demo sets them" wait_new "$old"
proof "  and the metadata address is closed" metadata_shut
writes() {
  docker exec demo python -c "
import os
found = []
for d, below, _ in os.walk('/'):
    if d in ('/proc', '/sys'): below[:] = []; continue
    p = os.path.join(d, '.try')
    try: open(p, 'x').close(); os.unlink(p); found.append(d)
    except OSError: pass
print(*sorted(found))" | tee "$WORK/writable"
  echo "changed in the image's own files: $(docker diff demo | wc -l)"
  echo "files in /tmp and /dev/shm after the visits: $(docker exec demo find /tmp /dev/shm -type f | wc -l)"
  [ -z "$(docker diff demo)" ] && [ "$(sed 's# /dev/mqueue##' "$WORK/writable")" = "/data /dev/shm /tmp" ]
}
proof "the container can write to /data, /tmp and /dev/shm only (/dev/mqueue, when named, is Linux's list of messages in memory)" writes
database() { findmnt -no SOURCE,OPTIONS /data; ls -ln /data; [ "$(stat -c '%u %a' /data /data/demo.sqlite | paste -sd ' ')" = "10001 700 10001 600" ]; }
proof "the database is on the second disk and belongs to user 10001 alone" database

say "Killed, and started twice"
old=$(pid); kill -9 "$old"
proof "the service is killed and comes back by itself" wait_new "$old"
proof "  the judge is still signed in, the plan approved, the company as it was" visitor python3 "$HERE/try_parts.py" again "$WORK/visit"
door_back() { local old; old=$(cat /run/nginx.pid); kill -9 "$old"; sleep 8; wait_up && [ "$(cat /run/nginx.pid)" != "$old" ]; }
proof "the front door is killed and comes back by itself" door_back
second() {
  timeout -k 5 120 docker run --rm --name demo-second --network demo-net --env-file /run/demo/env --mount type=bind,src=/data,dst=/data --read-only --tmpfs /tmp \
    --cap-drop ALL --security-opt no-new-privileges --memory 2g "$IMAGE" > "$WORK/second" 2>&1
  local code=$?
  echo "ended with $code"; grep -m1 -o 'database is locked' "$WORK/second"
  [ $code != 0 ] && [ $code != 124 ] && grep -q 'database is locked' "$WORK/second" && healthy
}
proof "a second copy on the same disk stops by itself, and the first goes on" second
proof "  the judge's visit is untouched" visitor python3 "$HERE/try_parts.py" again "$WORK/visit"

say "The warning when a disk fills up"
touch "$WORK/phone"
look() { systemctl start demo-watch.service; wc -l < "$WORK/phone"; }
proof "nothing is sent while there is room" is 0 look
fallocate -l $(($(df -B1 --output=size /data | tail -1) * 85 / 100)) /data/filled; df -h /data | tail -1
proof "a disk more than 80 % full sends one message" is 1 look
proof "  and not a second one a little later" is 1 look
rm /data/filled
proof "  with room again nothing is sent" is 1 look
message() { sed 's/"path": "[^"]*"/"path": (hidden)/' "$WORK/phone" | tee "$WORK/message"; grep -qE 'a disk of the server is 8[0-9] % full' "$WORK/message"; }
proof "  the message says what is full" message
proof "the watch runs by itself every minute" sh -c 'systemctl show -P TimersMonotonic demo-watch.timer; systemctl is-active demo-watch.timer'
quiet() { journalctl -u demo-watch.service -o cat --no-pager | sort | uniq -c | tee "$WORK/watch-log"; ! grep -q 'Starting\|Finished' "$WORK/watch-log"; }
proof "  and writes no line into the log each time" quiet

say "The speed limit, and judges who come at the same time"
paced() { /usr/local/sbin/demo-firewall to-visitors && tc qdisc show dev to-visitors | grep 'rate 100Mbit'; }
proof "the speed limit stands on the line to the visitors" paced
mapfile -t files < <(visitor curl -fsS "https://$TRY_HOST/demo/" | grep -oE '/_next/[^"\\]+\.(js|css|woff2)' | sort -u | sed "s|^|https://$TRY_HOST|")
ten_first_visits() {  # milliseconds until ten browsers, each with an empty memory, have every file of the sign-in page
  local start pids=() n; start=$(date +%s%N)
  for n in $(seq 20 29); do visitor curl -fsS --interface "203.0.113.$n" "https://$TRY_HOST/demo/" "${files[@]}" > "$WORK/got-$n" & pids+=($!); done
  wait "${pids[@]}"; echo $((($(date +%s%N) - start) / 1000000))
}
same_moment() {
  local limit took good=0
  for limit in 50 100 200 none; do
    if [ $limit = none ]; then tc qdisc del dev to-visitors root; else tc qdisc replace dev to-visitors root tbf rate ${limit}mbit burst 256kb latency 400ms; fi
    took=$(ten_first_visits); echo "$(processor): limit $limit Mbit/s: $took ms for ten times ${#files[@]} files, $(cat "$WORK"/got-* | wc -c) bytes in all"
    [ $limit != 100 ] || [ "$took" -lt 4000 ] || good=1
  done
  return $good
}
proof "ten browsers at the same moment have the sign-in page within 4 seconds" same_moment
ten_judges() {  # the load run from another address each time: one address may open 40 spaces a day
  from_address "$1"; visitor python3 "$REPO/services/studio/load_check.py" "https://$TRY_HOST" --slow-is-fine --passcode-file "$WORK/secrets/DEMO_PASSCODE"
  local said=$?; from_address 203.0.113.7; return $said
}
times() {  # for comparing, no proof: the host is another machine
  "${@:2}" > "$WORK/last" 2>&1; local code=$?
  echo "TIMES $1 on $(nproc) cores of $(processor); load_check.py ended with $code"; sed 's/^/        /' "$WORK/last"
}
times "ten judges at once without the speed limit" ten_judges 203.0.113.30
/usr/local/sbin/demo-firewall to-visitors
times "ten judges at once with it" ten_judges 203.0.113.31

say "The cap on what the front door sends in one month"
counted() { nft -j list quota inet demo sent | sed -n 's/.*"used": \([0-9]*\).*/\1/p'; }
this_month() { TZ=UTC+9 date +%Y-%m; }
set_count() { echo "$(this_month) $1" > /var/lib/demo/sent; nft delete table inet demo; systemctl restart demo-firewall; }  # as after a restart of the server
told() { grep -c "$1" "$WORK/phone"; }
on_disk() {
  local before; before=$(counted); healthy; systemctl start demo-watch
  echo "$before, then $(counted); on the disk: $(cat /var/lib/demo/sent)"; [ "$(counted)" -gt "$before" ] && [ "$(cut -d' ' -f2 /var/lib/demo/sent)" -gt "$before" ]
}
proof "each answer is counted, and the count stands on the disk" on_disk
half() { set_count 104857600000; systemctl start demo-watch; systemctl start demo-watch; told "half of this month" | grep -qx 1 && healthy && echo "the count goes on from the disk: $(counted); one message; the site is open"; }
proof "half of the month's traffic is used: one message" half
closed() {
  local start=$SECONDS said=""
  until [[ $said == *"closed for now"*503 ]]; do
    [ $((SECONDS - start)) -lt 120 ] || { echo "$said"; return 1; }
    sleep 2; said=$(visitor curl -sS -m 15 -w '%{content_type} %{http_code}' "https://$TRY_HOST/demo/")
  done
  echo "$said"; echo "after $((SECONDS - start)) seconds"
}
set_count 204472320000
proof "nearly all of it is used: the watch closes the site by itself, and it says so in one sentence" closed
used_up() { sleep 3; systemctl start demo-watch; told "traffic is used up"; }
proof "  one message tells the owner" is 1 used_up
opens() { echo "2000-01 204472320000" > /var/lib/demo/sent; systemctl start demo-watch; ls /var/lib/demo; cat /var/lib/demo/sent; wait_up; }
proof "a new month opens it again by itself" opens
systemctl stop demo-watch.timer
big=$(for f in "${files[@]}"; do echo "$(visitor curl -fsS "$f" | wc -c) $f"; done | sort -rn | head -1 | cut -d' ' -f2)
fetch() {  # bytes that leave the server for the visitors while four of them ask for 400 files, 20 seconds at most
  local before n pids=(); before=$(cat /sys/class/net/to-visitors/statistics/tx_bytes)
  for n in 20 21 22 23; do visitor timeout 20 curl -s --interface "203.0.113.$n" -o /dev/null "$big?[1-100]" & pids+=($!); done; wait "${pids[@]}"
  echo $(($(cat /sys/class/net/to-visitors/statistics/tx_bytes) - before))
}
sent_is() { local sent; sent=$(fetch); echo "$sent bytes"; [ "$sent" -gt "$1" ] && [ "$sent" -lt "$2" ]; }
proof "400 files far below the cap" sent_is 3000000 1000000000
set_count 209714200000
proof "the same with 1 MB left: the kernel lets through that and no more" sent_is 900000 1300000
stopped() { ! visitor curl -s -m 5 -o /dev/null "https://$TRY_HOST/healthz" && ! visitor curl -s -m 5 -o /dev/null "http://$TRY_HOST/" && echo "no page loads"; }
proof "  the page stops" stopped
restarted() { systemctl start demo-watch; nft delete table inet demo; systemctl restart demo-firewall nginx; sleep 2; stopped; }
proof "  a restart keeps it stopped" restarted
administration() { ip netns exec google ssh-keyscan -T 5 198.51.100.1 2>/dev/null | wc -l | grep -v '^0$' && systemctl restart demo && echo "ssh answers, and the demo restarts with its settings from the secret store"; }
proof "  administration works all the time" administration
by_hand() { /usr/local/sbin/demo-watch open && wait_up; }
proof "  demo-watch open: the page loads again" by_hand
systemctl start demo-watch.timer
uncounted() { nft delete table inet demo; systemctl restart nginx; refused healthy && /usr/local/sbin/demo-firewall to-visitors && wait_up; }
proof "the front door does not open while nobody counts, and opens by itself when it is counted again" uncounted

say "What was written down"
rm "$WORK/sampling"; sleep 1
proof "no secret, no visitor's address and no word of a judge in any log or file of the front door" clean_logs "$WORK/needles"
proof "  this search can fail: it finds a word that was put into the log" search_works
commands() {
  echo "$(wc -l < "$WORK/ps") different command lines"
  grep -q 'docker run --rm --name demo ' "$WORK/ps" || { echo "the start of the demo was missed"; return 1; }
  ! grep -naF -f "$WORK/secret-values" -e 'Al Noor' -e "$WORDS" "$WORK/ps"
}
proof "no secret and no word of a judge in any command line that ran" commands
where_secrets_lie() {
  local shown=0 s place; local -A lying=()
  docker inspect demo > "$WORK/inspect"
  for s in DEMO_PASSCODE DEMO_SECRET DEMO_ALERT_URL; do grep -qF -f "$WORK/secrets/$s" "$WORK/inspect" && shown=$((shown + 1)); done
  echo "docker inspect shows the administrator $shown of the 3 secrets this container was given"
  while read -r place; do lying[$(sed -E 's/[0-9a-f]{64}/<container>/' <<< "$place")]=$place; done \
    < <(grep -rlaF -f "$WORK/secret-values" / --exclude-dir=proc --exclude-dir=sys --exclude-dir=dev --exclude-dir=try 2>/dev/null)
  for place in "${!lying[@]}"; do
    for s in www-data nobody 10001; do
      setpriv --reuid "$s" --regid 65534 --clear-groups head -c 1 "${lying[$place]}" > /dev/null 2>&1 && echo "OPEN to $s: $place"
    done
    echo "$(stat -c '%U, %a' "${lying[$place]}"): $place"
  done | sort | tee "$WORK/places"
  [ -s "$WORK/places" ] && ! grep -qv '^root, ' "$WORK/places"
}
proof "where the secrets lie on the server: nobody but the administrator can read them there" where_secrets_lie
closed=$(stat -c %a /var/lib/containerd); chmod 755 /var/lib/containerd
proof "  this test can fail: with the folder of Docker's own copy open, others can" refused where_secrets_lie
chmod "$closed" /var/lib/containerd
systemctl start demo-watch; cp /var/lib/demo/sent "$WORK/sent"
others() { ! runuser -u nobody -- cat /run/demo/env && ! runuser -u nobody -- docker inspect demo; }
proof "  another user gets neither the settings nor Docker's answer" others
finish
