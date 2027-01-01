#!/usr/bin/env bash
# Tries the server of the judges' demo on a Debian 13 machine that is thrown away afterwards (WEB-062): install.sh, the image, the units, the firewall and the front
# door as they are in RUNBOOK.md. In the place of what lies outside the server stand: a certificate made for this run, the stand-in for the AI, a program that
# answers the two calls to Google, a metadata address of our own, one machine that answers for the rest of the internet, the AI provider's name among it, and visitors
# with addresses from the ranges kept for examples. Nothing is sent to Google, to an AI provider or to a judge. The machine needs an empty second disk.
#   sudo bash services/studio/host/try_on_linux.sh /dev/DISK        everything, about 20 minutes
#   sudo bash services/studio/host/try_on_linux.sh after-restart    once more, after a restart of the machine
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../../.." && pwd)
WORK=/root/try
export TRY_HOST=demo.example.test TRY_CERT=$WORK/server.crt TRY_KEY=$WORK/server.key
WORDS="a word of a judge that belongs in no log"  # as in try_parts.py
failed=0
umask 077

trap 'rm -f "$WORK/sampling" "$WORK/early"' EXIT  # what runs beside this ends with it
die() { echo "STOP: $1" >&2; exit 1; }
say() { printf '\n== %s\n' "$1"; }
proof() {  # proof "what it shows" command...
  local name=$1; shift
  if "$@" > "$WORK/last" 2>&1; then echo "PASS  $name"; else echo "FAIL  $name"; failed=1; fi
  tail -40 "$WORK/last" | sed 's/^/        /'
}
refused() { ! "$@"; }
must() { [ $failed = 0 ] || { systemctl status demo-firewall nginx demo --no-pager -l | tail -60; die "without this the rest shows nothing"; }; }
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
  ip -n google addr add 198.51.100.2/24 dev eth0; ip -n google addr add 169.254.169.254/32 dev eth0; ip -n google addr add 1.1.1.1/32 dev eth0
  for n in 7 8 $(seq 20 39) $(seq 60 135); do ip -n visitors addr add "203.0.113.$n/24" dev eth0; done
  for ns in google visitors; do ip -n "$ns" link set lo up; ip -n "$ns" link set eth0 up; done
  ip route replace 169.254.169.254/32 dev to-google src 198.51.100.1  # as at Google: not on the server, one step away
  ip route replace 1.1.1.1/32 dev to-google src 198.51.100.1  # the address that check_way_out.py tries: here it is our own stand-in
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
from() {  # from COMMAND...: "refused", "open" or what else happened when that container asks the metadata address
  "$@" python -c "
import urllib.error, urllib.request as u
try: print('open', u.urlopen(u.Request('http://169.254.169.254/computeMetadata/v1/', headers={'Metadata-Flavor': 'Google'}), timeout=5).status)
except urllib.error.URLError as e: print('refused' if isinstance(e.reason, ConnectionRefusedError) else repr(e.reason))"
}
is() { local want=$1 got; shift; got=$("$@"); echo "$got"; [ "$got" = "$want" ]; }
metadata_shut() {
  is refused from docker exec demo || return 1
  runuser -u www-data -- curl -sS -m 5 -H 'Metadata-Flavor: Google' http://169.254.169.254/computeMetadata/v1/ && { echo "open to the front door"; return 1; }
  runuser -u www-data -- curl -sS -m 5 -o /dev/null http://169.254.169.254:53/ || { echo "the front door cannot ask it for names (port 53)"; return 1; }
  curl -fsS -m 5 -o /dev/null -H 'Metadata-Flavor: Google' http://169.254.169.254/computeMetadata/v1/ && echo "the administrator still reaches it, as the start of the demo needs"
}
way_out() {  # check_way_out.py, with the certificate that was made for this run
  docker exec -i demo sh -c 'cat > /tmp/ca.crt' < "$WORK/ca.crt"
  docker exec -i -e SSL_CERT_FILE=/tmp/ca.crt demo python - < "$HERE/check_way_out.py"; local said=$?
  docker exec demo rm /tmp/ca.crt; return $said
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
  proof "the container reaches the two names and nothing else" way_out
  proof "the cap on connections of one address stands, and unfinished ones are forgotten early" sh -c '[ "$(iptables -S INPUT | grep -c connlimit)" = 1 ] && sysctl -n net.netfilter.nf_conntrack_tcp_timeout_syn_recv | grep -x 10'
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
{ cat "$WORK/secret-values"; echo "$WORDS"; echo "Strictly Business"; echo "a wrong one, on purpose"; echo "proxy check, not a passcode"
  for n in 7 8 $(seq 20 39) 50 51 $(seq 60 135); do echo "203.0.113.$n"; done; } > "$WORK/needles"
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
  && printf 'subjectAltName=DNS:%s,DNS:alert.example.test,DNS:api.anthropic.com\nauthorityKeyIdentifier=keyid\nsubjectKeyIdentifier=hash\n' "$TRY_HOST" > server.ext \
  && openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 3 -extfile server.ext -out server.crt ) > "$WORK/last" 2>&1 \
  || { cat "$WORK/last"; die "no certificate"; }
install -m 644 "$WORK/ca.crt" /usr/local/share/ca-certificates/try.crt && update-ca-certificates > /dev/null 2>&1
printf '203.0.113.1 %s\n198.51.100.2 alert.example.test api.anthropic.com\n' "$TRY_HOST" >> /etc/hosts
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
touch "$WORK/early"
while [ -e "$WORK/early" ]; do visitor curl -s -m 1 http://203.0.113.1/ >> "$WORK/early-page"; echo >> "$WORK/early-asked"; sleep 0.2; done 2> /dev/null &
proof "a fresh server is set up; the front door waits for the certificate" setup_says NEXT
must
echo "the server's name server, which nginx asks: $(grep '^nameserver' /etc/resolv.conf | paste -sd ' '); in nginx.conf: $(grep -o 'resolver [^;]*' /etc/nginx/nginx.conf)"
rm "$WORK/early"; sleep 2
no_other_page() { echo "asked $(wc -l < "$WORK/early-asked") times during the setup, $(wc -c < "$WORK/early-page") bytes came"; [ "$(wc -l < "$WORK/early-asked")" -gt 20 ] && [ ! -s "$WORK/early-page" ]; }
proof "  meanwhile no page of Debian's stood open" no_other_page
challenge() {
  mkdir -p /var/www/html/.well-known/acme-challenge && echo found > /var/www/html/.well-known/acme-challenge/try && chmod -R a+rX /var/www/html/.well-known
  is found visitor curl -fsS "http://$TRY_HOST/.well-known/acme-challenge/try"
}
proof "  the certificate can be made" challenge
nothing_yet() { visitor curl -sS -m 5 "https://$TRY_HOST/"; local said=$?; echo "ended with $said"; [ $said = 35 ]; }  # 35: no handshake
proof "  and https answers nobody" nothing_yet
mkdir -p "/etc/letsencrypt/live/$TRY_HOST" && cat "$WORK/server.crt" "$WORK/ca.crt" > "/etc/letsencrypt/live/$TRY_HOST/fullchain.pem" \
  && cp "$WORK/server.key" "/etc/letsencrypt/live/$TRY_HOST/privkey.pem"
proof "with a certificate the same line opens the front door" setup_says DONE
echo "kept" > /data/kept; state > "$WORK/state-1"
proof "a third run is safe" setup_says DONE
state > "$WORK/state-2"
proof "  it changed nothing: the disk, the rules, the settings" diff "$WORK/state-1" "$WORK/state-2"
rm /data/kept
proof "every unit is read without a complaint" systemd-analyze verify demo.service demo-firewall.service demo-watch.service demo-watch-failed.service demo-watch.timer
updates() {
  systemctl show -P TimersCalendar apt-daily-upgrade.timer | tee "$WORK/timer"; apt-config dump | grep -E 'Automatic-Reboot|force-conf' | tee "$WORK/reboot"
  grep -q '23:00:00 UTC' "$WORK/timer" && grep -q 'Automatic-Reboot-Time "23:45"' "$WORK/reboot" && grep -q 'Automatic-Reboot "true"' "$WORK/reboot"
}
proof "updates at 23:00 UTC, a restart only when one needs it, at 23:45" updates
proof "logs stay 14 days" sh -c 'systemd-analyze cat-config systemd/journald.conf | grep -E "^(Storage|Max|System)"; systemd-analyze cat-config systemd/journald.conf | grep -qx MaxRetentionSec=14day'

say "The demo starts, with the stand-in for the AI"
asked() { sort -u "$WORK/asked-for" | paste -sd ' '; }  # which secrets a start fetched
/usr/local/sbin/demo-prepare
proof "a start as with judges fetches all four secrets" is "ANTHROPIC_API_KEY DEMO_ALERT_URL DEMO_PASSCODE DEMO_SECRET" asked
rm "$WORK/asked-for"
mkdir -p /run/demo && touch /run/demo/load-run && stand_in_ai || die "the stand-in for the AI does not start"
systemctl start demo
proof "it answers through the front door" wait_up
must
start_lines() {
  journalctl -u demo -o cat --no-pager | grep -E '"(rehearsed|started)"' | tail -2 | tee "$WORK/started"
  grep -q '"rehearsed", "ok": true' "$WORK/started" && grep -q '"ai": true, "ai_stand_in": true, "alert": true, "ip_header": "X-Forwarded-For"' "$WORK/started"
}
proof "the start says: the whole way rehearsed, the stand-in in place, the alert set" start_lines
proof "the load run fetched the three others and never the real key" is "DEMO_ALERT_URL DEMO_PASSCODE DEMO_SECRET" asked
left_on() { visitor curl -fsS "https://$TRY_HOST/healthz" | tee "$WORK/healthz"; echo; grep -qF aiStandIn "$WORK/healthz" && ! grep -qF '{"ok": true}' "$WORK/healthz"; }
proof "the text of the uptime mail (runbook, A7) is missing while the stand-in is on" left_on
limits() {
  docker inspect -f '{{.Config.Image}} | read-only {{.HostConfig.ReadonlyRootfs}} | drops {{.HostConfig.CapDrop}} | {{.HostConfig.SecurityOpt}}' demo
  docker inspect -f 'memory {{.HostConfig.Memory}} | {{.HostConfig.PidsLimit}} processes | network {{.HostConfig.NetworkMode}} | {{.HostConfig.PortBindings}}' demo
  docker exec demo grep -E '^(Uid|CapEff|CapBnd|NoNewPrivs)' /proc/1/status | tee "$WORK/rights"
  grep -qP '^Uid:(\t10001){4}$' "$WORK/rights" && grep -qP '^CapEff:\t0+$' "$WORK/rights" && grep -qP '^CapBnd:\t0+$' "$WORK/rights" && grep -qP '^NoNewPrivs:\t1$' "$WORK/rights" \
    && [ "$(docker inspect -f '{{.HostConfig.ReadonlyRootfs}} {{.HostConfig.Memory}} {{.HostConfig.NetworkMode}} {{.Config.Image}}' demo)" = "true 2147483648 demo-net $IMAGE" ]
}
proof "it runs as user 10001 without any right, read-only, with 2 GB, in its own network, from the pinned image" limits

five_points() {  # the lines of the runbook's C11 that the server itself can answer
  grep -h Forwarded /etc/demo/settings /etc/nginx/nginx.conf; findmnt -no SOURCE,TARGET -T /data/demo.sqlite; grep underscores /etc/nginx/nginx.conf
  docker exec demo python -c "from importlib.metadata import version as v; print('gunicorn', v('gunicorn'))"
}
as_written() {
  five_points | tee "$WORK/five"; local x
  for x in 'DEMO_IP_HEADER=X-Forwarded-For' 'proxy_set_header X-Forwarded-For $remote_addr;' "$(readlink -f "$DISK") */data" 'underscores_in_headers off;' "gunicorn $(sed -n 's/^gunicorn==\([^ ]*\).*/\1/p' "$REPO/services/studio/requirements-online.txt")\$"; do
    grep -q -- "$x" "$WORK/five" || { echo "missing: $x"; return 1; }
  done
}
proof "the partner's points (runbook, C11): the header, the disk, the underscores, the pinned gunicorn" as_written

say "The front door"
nginx_files() { find /var/lib/nginx/body /var/lib/nginx/proxy -printf '%p %T@\n' | sort; }
nginx_files > "$WORK/nginx-files"
proof "the renewal of the certificate finds its file" challenge
proof "browsers get HTTP/2" is 2 visitor curl -fsS -o /dev/null -w '%{http_version}' "https://$TRY_HOST/demo/"
DEMO_PASSCODE=$(cat "$WORK/secrets/DEMO_PASSCODE"); export DEMO_PASSCODE
proof "one judge goes the whole way (load_check.py)" visitor python3 "$REPO/services/studio/load_check.py" "https://$TRY_HOST" --judges 1 --slow-is-fine --passcode-file "$WORK/secrets/DEMO_PASSCODE"
proof "a second judge goes the whole way and stays" visitor python3 "$HERE/try_parts.py" visit "$WORK/visit"
unset DEMO_PASSCODE
nginx_files > "$WORK/nginx-files-after"
proof "nginx wrote no file for either of them, also not for a message of 100 KB" diff "$WORK/nginx-files" "$WORK/nginx-files-after"
proof "slow visitors, invented addresses, 160 slow connections, two networks (check_proxy.py)" visitor python3 "$HERE/try_parts.py" networks
same_network() { visitor env PYTHONPATH="$REPO/services/studio" python3 -c 'import sys, check_proxy as c; print(c.two_networks(c.Site(sys.argv[1]), print) or "each is counted by itself")' "https://$TRY_HOST" | tee "$WORK/same"; grep -q "one address for both" "$WORK/same"; }
proof "  this test can fail: without a change of network it says so" same_network
from_address() { ip -n visitors route replace 203.0.113.0/24 dev eth0 src "$1"; }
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
own_page() {  # the service does not answer: the front door says so in both languages, without its own name
  systemctl stop demo; visitor curl -sS -m 10 -D "$WORK/own-headers" -w '%{http_code}\n' "https://$TRY_HOST/demo/" | tee "$WORK/own"; systemctl start demo; cat "$WORK/own-headers"; wait_up || return 1
  grep -q "The demo is busy" "$WORK/own" && grep -q "مشغول" "$WORK/own" && grep -qx 502 "$WORK/own" && ! grep -qi nginx "$WORK/own" && grep -qi "content-security-policy: default-src 'none'" "$WORK/own-headers" \
    && [ "$(grep -ci '^strict-transport-security: max-age=31536000' "$WORK/own-headers")" = 1 ]
}
proof "while the service starts again a judge reads that the demo is busy, in both languages" own_page
proof "a crowd (try_parts.py)" visitor python3 "$HERE/try_parts.py" crowd
proof "a crowd over HTTP/2 (try_parts.py)" visitor python3 "$HERE/try_parts.py" streams

proof "4,800 silent connections (try_parts.py)" visitor python3 "$HERE/try_parts.py" places 8000
fewer_places() {  # the same crowd at a front door with fewer places
  cp /etc/nginx/nginx.conf "$WORK/nginx.conf"
  sed -i 's/worker_connections 8000/worker_connections 3000/' /etc/nginx/nginx.conf; ! cmp -s /etc/nginx/nginx.conf "$WORK/nginx.conf" && systemctl reload nginx; sleep 2
  visitor python3 "$HERE/try_parts.py" places 3000; local said=$?
  cp "$WORK/nginx.conf" /etc/nginx/nginx.conf; systemctl reload nginx; sleep 2; return $said
}
proof "  when the places run out nginx ends silent connections, and a new visitor is served" fewer_places

systemctl stop demo
systemd-run -q --unit=try-large python3 "$HERE/try_parts.py" large; sleep 2
head -c 299000 /dev/zero | tr '\0' x > "$WORK/large"
large() {  # a visitor sends 299 KB, then reads 13 MB slowly; which files of nginx changed
  nginx_files > "$WORK/large-before"
  visitor curl -sS -o /dev/null -w 'sent: %{http_code}\n' --data-binary "@$WORK/large" "https://$TRY_HOST/v1/large"
  visitor curl -s -m 5 --limit-rate 200k -o /dev/null -w 'read slowly: %{http_code}, %{size_download} bytes in 5 seconds\n' "https://$TRY_HOST/v1/large"
  nginx_files > "$WORK/large-after"; diff "$WORK/large-before" "$WORK/large-after"
}
proof "a large message and a large answer to a slow reader leave no file of nginx either" large
as_debian() {  # the front door without its lines for this
  cp /etc/nginx/nginx.conf "$WORK/nginx.conf"
  sed -i '/client_body_buffer_size/d; /proxy_max_temp_file_size/d; s/proxy_buffers 64/proxy_buffers 8/' /etc/nginx/nginx.conf; nginx -t -q && systemctl reload nginx; sleep 2
  large > "$WORK/as-debian"; cp "$WORK/nginx.conf" /etc/nginx/nginx.conf; systemctl reload nginx; sleep 2
  cat "$WORK/as-debian"; grep -q '^>.*/nginx/body' "$WORK/as-debian" && grep -q '^>.*/nginx/proxy' "$WORK/as-debian"
}
proof "  this test can fail: without our lines nginx writes both into files" as_debian
systemctl stop try-large; systemctl start demo
proof "  the demo is back" wait_up

say "What the container can reach and write"
new_table() { /usr/local/sbin/demo-firewall replace; }  # as in the runbook (C7, D); the count comes back from the disk
other_container() { from docker run --rm "$IMAGE"; }
proof "the metadata address is closed to the container and the front door" metadata_shut
proof "  and to any other container on this server" is refused other_container
proof "the container reaches the AI's host and that of the messages, and nothing else (check_way_out.py)" way_out
rules_away() {
  iptables -D DOCKER-USER -d 169.254.0.0/16 -p tcp ! --dport 53 -j REJECT --reject-with tcp-reset; for c in from_container onward redirected; do nft flush chain inet demo $c; done
  is "open 200" other_container && ! way_out | tee "$WORK/open" && [ "$(grep -c '^FAIL.*: open$' "$WORK/open")" = 5 ]
}
proof "  these tests can fail: without the rules five doors stand open" rules_away
new_table
proof "  closed again after demo-firewall replace" metadata_shut
proof "  and the way out as before" way_out
bad_rules() {  # new rules with a mistake: the very same table stands afterwards, by the number that the kernel gave it
  local before now; before=$(nft -a list table inet demo | head -1)
  sed 's/quota name "sent" drop/quota name "absent" drop/' /usr/local/sbin/demo-firewall | sh -s replace && return 1
  now=$(nft -a list table inet demo | head -1); echo "$before / $now"; [[ $before == *handle* ]] && [ "$before" = "$now" ] && way_out
}
proof "  new rules that cannot be loaded: the old ones stay, and the way out as before" bad_rules
old_rules_back() {  # the runbook's part D: such rules are on the server, its units start as after a restart, and the copy from before the update goes back
  local said=0
  sudo cp -p /usr/local/sbin/demo-firewall /etc/demo/demo-firewall.before
  sed 's/quota name "sent" drop/quota name "absent" drop/' /etc/demo/demo-firewall.before > /usr/local/sbin/demo-firewall
  systemctl stop demo nginx demo-firewall; nft delete table inet demo; systemctl start --no-block demo-firewall nginx demo; sleep 8
  nft list table inet demo 2>&1 && { echo "the wrong rules were loaded"; said=1; }
  visitor curl -sS -m 5 -o /dev/null "https://$TRY_HOST/demo/" && { echo "the front door is open without rules"; said=1; }
  visitor curl -sS -m 5 -o /dev/null "http://$TRY_HOST/" && { echo "port 80 is open without rules"; said=1; }
  sudo install -m 700 /etc/demo/demo-firewall.before /usr/local/sbin/demo-firewall
  sudo systemctl restart demo-firewall nginx demo
  wait_up && metadata_shut && way_out && cmp /etc/demo/demo-firewall.before "$HERE/demo-firewall" || said=1
  rm /etc/demo/demo-firewall.before; return $said
}
proof "  the units start with such rules: no page can be reached; the copy of the old file goes back, and the demo runs again" old_rules_back
from_inside() {  # one of the demo's own messages, sent by its own code
  docker exec -i demo sh -c 'cat > /tmp/ca.crt' < "$WORK/ca.crt"
  docker exec -e SSL_CERT_FILE=/tmp/ca.crt demo python -c "import os; from services.studio.notify import webhook; webhook(os.environ['DEMO_ALERT_URL'])('from inside the container')"
  docker exec demo rm /tmp/ca.crt; grep -c "from inside the container" "$WORK/phone"
}
proof "a message of the demo itself takes this way" is 1 from_inside
rm "$WORK/phone"
counted() { nft -j list quota inet demo sent | sed -n 's/.*"used": \([0-9]*\).*/\1/p'; }
container_sends() {  # bytes that leave the server while the container sends 20 MB to the one host it may
  local before; before=$(cat /sys/class/net/to-google/statistics/tx_bytes)
  timeout 20 docker exec demo python -c "
import os, socket, ssl, urllib.parse as p
name = p.urlsplit(os.environ['DEMO_ALERT_URL']).hostname; trust = ssl._create_unverified_context()
try:
    with trust.wrap_socket(socket.create_connection((name, 443), 5), server_hostname=name) as s: s.sendall(b'POST / HTTP/1.1\r\nContent-Length: 20000000\r\n\r\n' + b'x' * 20_000_000); s.recv(1)  # the other side hangs up when it has all of it
except OSError as e: print(type(e).__name__)" >&2
  echo $(($(cat /sys/class/net/to-google/statistics/tx_bytes) - before))
}
counts_too() { local before sent; before=$(counted); sent=$(container_sends); echo "$sent bytes left the server, $(($(counted) - before)) were counted"; [ "$sent" -gt 20000000 ] && [ $(((($(counted) - before)) * 100)) -ge $((sent * 99)) ]; }  # the line also counts the frames around the packets
proof "what the container sends counts into the month's traffic" counts_too
old=$(pid); systemctl restart docker
proof "Docker restarted: the demo comes back" wait_new "$old"
proof "  and the metadata address is still closed" metadata_shut
stand_in_ai  # the restart of Docker ended it
old=$(pid); iptables -F DOCKER-USER; nft delete table inet demo; systemctl restart demo
proof "all rules for containers wiped: the next start of the demo sets them" wait_new "$old"
proof "  the way out is as before" way_out
proof "  and closed to any other container" is refused other_container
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
lies_still() { systemctl disable -q --now nginx; systemctl mask -q nginx; setup_says DONE && systemctl is-enabled nginx && wait_up; }
proof "the front door lies still and its settings are the right ones: install.sh starts it" lies_still
taken() {  # another program has its place
  systemctl stop nginx; systemd-run -q --unit=try-taken python3 -m http.server 443; sleep 2
  setup "$IMAGE" && return 1; grep "^DONE" "$WORK/setup" && return 1
  systemctl stop try-taken; systemctl restart nginx; wait_up
}
proof "  the front door cannot start: install.sh fails and does not say DONE" taken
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
ten_first_visits() {  # milliseconds until ten browsers, each with an empty memory, have every file of the sign-in page; more words are for curl
  local start pids=() n; start=$(date +%s%N)
  for n in $(seq 20 29); do visitor curl -fsS "$@" --interface "203.0.113.$n" "https://$TRY_HOST/demo/" "${files[@]}" > "$WORK/got-$n" & pids+=($!); done
  wait "${pids[@]}"; echo $((($(date +%s%N) - start) / 1000000))
}
same_moment() {
  local limit took good=0; [ ${#files[@]} -gt 10 ] || good=1
  for limit in 50 100 200 none; do
    if [ $limit = none ]; then tc qdisc del dev to-visitors root; else tc qdisc replace dev to-visitors root tbf rate ${limit}mbit burst 256kb latency 400ms; fi
    took=$(ten_first_visits); echo "$(processor): limit $limit Mbit/s: $took ms for ten times ${#files[@]} files, $(cat "$WORK"/got-* | wc -c) bytes in all"
    [ $limit != 100 ] || [ "$took" -lt 4000 ] || good=1
  done
  return $good
}
proof "ten browsers at the same moment have the sign-in page within 4 seconds" same_moment
ways() {  # for comparing, no proof: what 16 requests at once on one connection cost a judge who sits 40 milliseconds away
  ip netns exec visitors tc qdisc replace dev eth0 root netem delay 40ms || { echo "this machine cannot delay"; return; }
  /usr/local/sbin/demo-firewall to-visitors
  echo "HTTP/2, 16 at once, as set:  $(ten_first_visits -Z --parallel-max 100) ms, once more $(ten_first_visits -Z --parallel-max 100) ms"
  echo "HTTP/1.1, 6 connections:     $(ten_first_visits -Z --parallel-max 6 --http1.1) ms"
  cp /etc/nginx/nginx.conf "$WORK/nginx.conf"; sed -i '/http2_max_concurrent_streams/d' /etc/nginx/nginx.conf; systemctl reload nginx; sleep 2
  echo "HTTP/2, 128 at once:         $(ten_first_visits -Z --parallel-max 100) ms, once more $(ten_first_visits -Z --parallel-max 100) ms"
  cp "$WORK/nginx.conf" /etc/nginx/nginx.conf; systemctl reload nginx; ip netns exec visitors tc qdisc del dev eth0 root
}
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
had() { nft list set inet demo visitors | tr ',' '\n' | sed -n "s/.*203\.0\.113\.$1 quota over [0-9]* mbytes used \([0-9]*\) bytes.*/\1/p"; }  # what this address has got
a_day() {  # does the share of one address fit a very busy day of ten judges in one office? Bytes as the kernel counted them, or as the files and answers are long
  local visit page html data once look day share
  share=$(sed -n 's/.*ip daddr quota over \([0-9]*\) mbytes.*/\1/p' /usr/local/sbin/demo-firewall)
  visit=$(($(had 31) / 10)); page=$(($(cat "$WORK"/got-* | wc -c) / 10))
  html=$(docker exec demo python -c "
import json, os, pathlib
out = pathlib.Path(os.environ['DEMO_STATIC']); pages = [out / p['path'] for p in json.load(open('/app/web/app/demo-pages.json')) if (out / p['path'] / 'index.html').is_file()]
size = lambda files: sum(f.stat().st_size for f in files)
print(max(size([p / 'index.html']) for p in pages) + size(f for p in pages for f in p.glob('__next*.txt') if '_tree' in f.name or '__PAGE__' in f.name))")
  DEMO_PASSCODE=$(cat "$WORK/secrets/DEMO_PASSCODE"); export DEMO_PASSCODE
  from_address 203.0.113.32; visitor python3 "$HERE/try_parts.py" phone 1; once=$(had 32)
  from_address 203.0.113.33; visitor python3 "$HERE/try_parts.py" phone 101; look=$((($(had 33) - once) / 100))
  from_address 203.0.113.34; data=$(visitor python3 "$HERE/try_parts.py" data); from_address 203.0.113.7; unset DEMO_PASSCODE
  echo "bytes: a whole visit $visit; the files of the sign-in page $page; a page loaded anew, with what it fetches ahead for the others, $html; the data of the practice company $data; one look at the code on the test phone $look"
  day=$((10 * (4 * (visit + page) + 100 * data + 20 * html + 2880 * look) * 105 / 100 / 1048576))
  echo "each of the ten comes four times with an empty browser, opens 100 pages with all of the company's data, loads 20 of them anew and leaves the test phone open day and night: $day MB. The share: $share MB"
  [ "$visit" -gt 100000 ] && [ "$page" -gt 500000 ] && [ "$html" -gt 30000 ] && [ "$data" -gt 100000 ] && [ "$look" -gt 100 ] && [ "$day" -lt "$share" ]
}
proof "ten judges in one office need less in a whole day than one address may have" a_day
ways
new_table

say "The cap on what the front door sends in one month"
this_month() { TZ=UTC+9 date +%Y-%m; }
set_count() { echo "$(this_month) $1" > /var/lib/demo/sent; new_table; }  # as after a restart of the server
told() { grep -c "$1" "$WORK/phone"; }
on_disk() {
  local before; before=$(counted); healthy; systemctl start demo-watch
  echo "$before, then $(counted); on the disk: $(cat /var/lib/demo/sent)"; [ "$(counted)" -gt "$before" ] && [ "$(cut -d' ' -f2 /var/lib/demo/sent)" -gt "$before" ]
}
proof "each answer is counted, and the count stands on the disk" on_disk
half() { set_count 104857600000; systemctl start demo-watch; systemctl start demo-watch; told "half of this month" | grep -qx 1 && healthy && echo "the count goes on from the disk: $(counted); one message; the site is open"; }
proof "half of the month's traffic is used: one message" half
is_closed() { [[ $(visitor curl -sS -m 5 -w ' %{http_code}' "https://$TRY_HOST/demo/") == *"closed for now"*503 ]]; }
closed() {
  local start=$SECONDS said=""
  until [[ $said == *"closed for now"*503 ]]; do
    [ $((SECONDS - start)) -lt 120 ] || { echo "$said"; return 1; }
    sleep 2; said=$(visitor curl -sS -m 15 -w '%{content_type} %{http_code}' "https://$TRY_HOST/demo/")
  done
  echo "$said"; echo "after $((SECONDS - start)) seconds"
}
set_count 204472320000
proof "nearly all of it is used: the watch closes the site by itself, and it says so" closed
used_up() { sleep 3; systemctl start demo-watch; told "traffic is used up"; }
proof "  one message tells the owner" is 1 used_up
spaces() { setpriv --reuid 10001 --regid 10001 --clear-groups python3 -c 'import sqlite3, sys; d = sqlite3.connect("/data/demo.sqlite", isolation_level=None); print(d.execute(sys.argv[1]).fetchone())' "$1"; }
deleted() {  # one judge was last here 31 days ago; nobody asks for a page, only the watch runs
  local id n; systemctl stop demo
  id=$(spaces "SELECT id FROM spaces ORDER BY created DESC LIMIT 1" | cut -d"'" -f2); spaces "UPDATE spaces SET seen = seen - 31 * 86400 WHERE id = '$id' RETURNING 'last seen 31 days ago'"
  rm /run/demo/told-traffic; iptables -I OUTPUT -d 198.51.100.2 -p tcp --dport 443 -j REJECT; systemctl start demo-watch 2> /dev/null && return 1  # the phone cannot be reached
  systemctl start demo; for n in $(seq 12); do systemctl start demo-watch 2> /dev/null; sleep 5; done
  iptables -D OUTPUT -d 198.51.100.2 -p tcp --dport 443 -j REJECT
  systemctl stop demo; spaces "SELECT COUNT(*), 'left of this judge' FROM spaces WHERE id = '$id'" | tee "$WORK/deleted"; spaces "SELECT COUNT(*), 'other judges' FROM spaces"; systemctl start demo
  grep -q '^(0, ' "$WORK/deleted" && [ -n "$id" ]
}
proof "  while it is closed and no message gets out, words that are 30 days old are still deleted" deleted
opens() { echo "2000-01 204472320000" > /var/lib/demo/sent; rm -f /run/demo/month; systemctl start demo-watch; ls /var/lib/demo; cat /var/lib/demo/sent; wait_up; }
proof "a new month opens it again by itself" opens
systemctl stop demo-watch.timer
together() {  # a run by hand while the other one is under way, at the turn of a month
  local start other said=0
  flock /run/demo/lock sleep 5 & sleep 1; start=$SECONDS; systemctl start demo-watch || said=1; echo "waited $((SECONDS - start)) seconds"; [ $((SECONDS - start)) -ge 3 ] || said=1; wait $!
  echo "2000-01 5" > /var/lib/demo/sent; rm -f /run/demo/month
  /usr/local/sbin/demo-watch & other=$!; systemctl start demo-watch || said=1; wait $other || said=1; cat /var/lib/demo/sent; return $said
}
proof "two runs of the watch at the turn of a month: one waits for the other, and neither reports a failure" together
disk_full() {  # the watch on a system disk without room, while the month is nearly used up
  local said=0; truncate -s 4M "$WORK/small"; mkfs.ext4 -q -F "$WORK/small" && mount "$WORK/small" /var/lib/demo && chmod 755 /var/lib/demo || return 1
  dd if=/dev/zero of=/var/lib/demo/filled bs=1k 2> /dev/null; echo x 2> /dev/null > /var/lib/demo/more && { echo "there is still room"; said=1; }
  nft delete table inet demo; sed 's/used [$].*bytes/used 204472320000 bytes/' /usr/local/sbin/demo-firewall | sh -s to-visitors
  systemctl start demo-watch 2> /dev/null && { echo "the watch does not say that it cannot write"; said=1; }
  sleep 3; is_closed || said=1; journalctl -u demo-watch -o cat --no-pager | tail -3; umount /var/lib/demo; rm "$WORK/small"; return $said
}
proof "the system disk is full: the watch closes the site all the same" disk_full
rm -f /run/demo/told-*; new_table; proof "  with the disk as it was the site is open" wait_up
silence() {  # nobody counts the traffic, and at first the phone cannot be reached either
  local before; before=$(told "watch of the server does not work"); nft delete table inet demo
  iptables -I OUTPUT -d 198.51.100.2 -p tcp --dport 443 -j REJECT; systemctl start demo-watch 2> /dev/null && return 1; sleep 3; iptables -D OUTPUT -d 198.51.100.2 -p tcp --dport 443 -j REJECT
  for _ in 1 2 3; do systemctl start demo-watch 2> /dev/null; sleep 3; done; /usr/local/sbin/demo-firewall to-visitors
  systemctl start demo-watch && echo "messages: $before before, $(told "watch of the server does not work") now" && [ "$(told "watch of the server does not work")" = $((before + 1)) ]
}
proof "the watch itself goes wrong: one message says so, as soon as one gets out" silence
big=$(for f in "${files[@]}"; do echo "$(visitor curl -fsS "$f" | wc -c) $f"; done | sort -rn | head -1 | cut -d' ' -f2)
fetch() {  # bytes that leave the server for the visitors while each of these addresses asks for 100 files, 20 seconds at most
  local before n pids=(); before=$(cat /sys/class/net/to-visitors/statistics/tx_bytes)
  for n in "$@"; do visitor timeout 20 curl -s --interface "203.0.113.$n" -o /dev/null "$big?[1-100]" & pids+=($!); done; wait "${pids[@]}"
  echo $(($(cat /sys/class/net/to-visitors/statistics/tx_bytes) - before))
}
sent_is() { local sent; sent=$(fetch "${@:3}"); echo "$sent bytes"; [ "$sent" -gt "$1" ] && [ "$sent" -lt "$2" ]; }
proof "400 files far below the cap" sent_is 3000000 1000000000 20 21 22 23
page_for() { visitor curl -fsS -m 5 -o /dev/null --interface "203.0.113.$1" "https://$TRY_HOST/healthz"; }
nft delete table inet demo; sed 's/over 400 mbytes/over 20 mbytes/' /usr/local/sbin/demo-firewall | sh -s to-visitors  # the same rule with a small number
nft list table inet demo | grep 'over 20 mbytes'
proof "one address asks for 34 MB and has a share of 20: it gets that and no more" sent_is 20000000 23000000 20
proof "  then it gets no page" refused page_for 20
proof "  another address does" page_for 21
share_told() { systemctl start demo-watch; ! page_for 20; systemctl start demo-watch; told "had its 400 MB of today"; }
proof "  one message tells the owner" is 1 share_told
who() {  # the two lists of the runbook (D, "One visitor")
  nft list set inet demo visitors | tr ',' '\n' | grep used | tee "$WORK/who"
  visitor curl -s -m 5 --limit-rate 10k --interface 203.0.113.21 -o /dev/null "$big" & sleep 2
  ss -Htn state established '( sport = :443 )' | awk '{print $4}' | cut -d: -f1 | sort | uniq -c | sort -rn | head | tee "$WORK/connected"; wait $!
  grep -q '203\.0\.113\.20 ' "$WORK/who" && grep -q '203\.0\.113\.21$' "$WORK/connected"
}
proof "  the runbook's lines show which address had how much, and who is connected" who
given_back() { nft flush set inet demo visitors && page_for 20; }
proof "  given back as in the runbook: it gets pages again" given_back
typed() {  # the runbook's line with "$1", in the shell of a person who types the address $2 when it asks; that shell keeps the line and not the address
  { grep -m1 -F "$1" "$HERE/RUNBOOK.md"; echo "$2"; } > "$WORK/line"; rm -f "$WORK/history"
  HISTFILE="$WORK/history" bash --norc -i < "$WORK/line" > /dev/null 2>&1
  cat "$WORK/history"; grep -qF "$1" "$WORK/history" && ! grep -qF "$2" "$WORK/history"
}
shut_out() { typed "iptables -I INPUT -s" 203.0.113.20 && ! page_for 20 && page_for 21 && typed "iptables -D INPUT -s" 203.0.113.20 && page_for 20; }
proof "  shut out as in the runbook, and let in again; the address stays out of the list of past commands" shut_out
new_table

say "Forged addresses"
listed() { nft list set inet demo visitors | grep -c "$1"; }
flood() {
  ip -n visitors route replace blackhole 198.18.0.0/15; ip route replace 198.18.0.0/15 via 203.0.113.7 dev to-visitors
  sysctl -qw net.netfilter.nf_conntrack_max=65536  # as on a server with 4 GB
  visitor python3 "$HERE/try_parts.py" forged 70000
}
forged_addresses() { flood; page_for 24 && echo "a new visitor is served; on the list: $(listed used), forged: $(listed '198\.1[89]\.')" && [ "$(listed '198\.1[89]\.')" = 0 ] && [ "$(listed '203\.0\.113\.24 ')" = 1 ]; }
proof "70,000 connection requests from forged addresses: a new visitor is served and gets a share" forged_addresses
as_it_was() {  # the two rules of the first version, and the time that Linux takes by itself
  local said=0 total=(INPUT -p tcp --syn -m multiport --dports "80,443" -m connlimit --connlimit-above 4000 --connlimit-mask 0 -j REJECT --reject-with tcp-reset)
  nft delete table inet demo; sed 's/ct status assured //' /usr/local/sbin/demo-firewall | sh -s to-visitors; iptables -I "${total[@]}"
  sysctl -qw net.netfilter.nf_conntrack_tcp_timeout_syn_recv=60
  flood; page_for 25 && said=1; iptables -D "${total[@]}"
  page_for 25 || said=1; echo "without the total they are served; on the list: $(listed used), the new visitor: $(listed '203\.0\.113\.25 ')"; [ "$(listed '203\.0\.113\.25 ')" = 0 ] || said=1
  return $said
}
proof "  this test can fail: with the rules as they were a new visitor is refused, and the list is full" as_it_was
sysctl -qw net.netfilter.nf_conntrack_max=262144 net.netfilter.nf_conntrack_tcp_timeout_syn_recv=10
forgotten() {  # 300 requests in the name of 203.0.113.$1, which nobody has at that moment; then its owner comes
  visitor python3 "$HERE/try_parts.py" forged 300 "203.0.113.$1"; sleep 12; ip -n visitors addr add "203.0.113.$1/24" dev eth0; page_for "$1"
}
proof "requests that nobody finishes, in the name of a judge's address: they are forgotten, and the judge gets in" forgotten 50
as_linux() { sysctl -qw net.netfilter.nf_conntrack_tcp_timeout_syn_recv=60; ! forgotten 51; local said=$?; sysctl -qw net.netfilter.nf_conntrack_tcp_timeout_syn_recv=10; return $said; }
proof "  this test can fail: with the time that Linux takes by itself the judge still waits" as_linux
new_table
set_count 209714200000
proof "400 files with 1 MB of the month left: the kernel lets through that and no more" sent_is 900000 1300000 20 21 22 23
stopped() { ! visitor curl -s -m 5 -o /dev/null "https://$TRY_HOST/healthz" && ! visitor curl -s -m 5 -o /dev/null "http://$TRY_HOST/" && echo "no page loads"; }
proof "  the page stops" stopped
restarted() { systemctl start demo-watch; nft delete table inet demo; systemctl restart demo-firewall nginx; sleep 2; stopped; }
proof "  a restart keeps it stopped" restarted
inside_too() { local sent; sent=$(container_sends); echo "$sent bytes left the server"; [ "$sent" -lt 10000 ]; }
proof "  the container can send nothing either" inside_too
administration() { ip netns exec google ssh-keyscan -T 5 198.51.100.1 2>/dev/null | wc -l | grep -v '^0$' && systemctl restart demo && echo "ssh answers, and the demo restarts with its settings from the secret store"; }
proof "  administration works all the time" administration
by_hand() { /usr/local/sbin/demo-watch open && wait_up; }
proof "  demo-watch open: the page loads again" by_hand
systemctl start demo-watch.timer
uncounted() { nft delete table inet demo; systemctl restart nginx; refused healthy && /usr/local/sbin/demo-firewall to-visitors && wait_up; }
proof "the front door does not open while nobody counts, and opens by itself when it is counted again" uncounted

say "Stop now (the first page of the runbook)"
systemctl stop demo-watch.timer
stop_now() { sudo demo-watch close && is_closed && ! docker inspect demo > /dev/null 2>&1 && echo "the page says closed, the container is gone"; }
proof "sudo demo-watch close: the page says so and the container is stopped" stop_now
proof "  and to a request that is broken, too large or http on the port for https (check_front.py)" visitor python3 "$HERE/check_front.py" "https://$TRY_HOST" closed
stays_closed() {  # the server restarts in the night, and a new month begins
  echo "2000-01 5" > /var/lib/demo/sent; rm -f /run/demo/month; systemctl start demo; sleep 5; docker inspect -f '{{.State.Status}}' demo; systemctl start demo-watch; is_closed
}
proof "  it stays closed when the demo starts again and a new month begins" stays_closed
code_for() { printf '{"passcode": "%s"}' "$(cat "$1")" | visitor curl -sS -m 10 -o /dev/null -w '%{http_code}' --interface 203.0.113.25 -H "Origin: https://$TRY_HOST" -H 'Content-Type: application/json' -d @- "https://$TRY_HOST/v1/demo/sign-in"; }
mv "$WORK/secrets/DEMO_SECRET" "$WORK/kept"
no_start() { ! demo-watch open && is_closed; }
proof "  a secret is missing: demo-watch open says so, and it stays closed" no_start
mv "$WORK/kept" "$WORK/secrets/DEMO_SECRET"
cp "$WORK/secrets/DEMO_PASSCODE" "$WORK/first-passcode"; openssl rand -hex 16 | tr -d '\n' > "$WORK/secrets/DEMO_PASSCODE"
for f in secret-values needles; do cat "$WORK/secrets/DEMO_PASSCODE" >> "$WORK/$f"; echo >> "$WORK/$f"; done
opens_by_hand() { sudo demo-watch open && healthy; }
proof "  with a new passcode: demo-watch open, and the page is back" opens_by_hand
proof "  the first passcode is refused" is 403 code_for "$WORK/first-passcode"
proof "  the judge from before is signed out" refused visitor python3 "$HERE/try_parts.py" again "$WORK/visit"
DEMO_PASSCODE=$(cat "$WORK/secrets/DEMO_PASSCODE"); export DEMO_PASSCODE
proof "  a judge with the new one goes the whole way" visitor python3 "$HERE/try_parts.py" visit "$WORK/visit"
unset DEMO_PASSCODE
not_twice() { local before; before=$(counted); demo-watch open; [ "$(counted)" -ge "$before" ]; }
proof "  demo-watch open once more does not touch the count of the month" not_twice
systemctl start demo-watch.timer

say "What was written down"
rm "$WORK/sampling"; sleep 1
proof "no secret, no visitor's address and no word of a judge in any log or file of the front door" clean_logs "$WORK/needles"
proof "  this search can fail: it finds a word that was put into the log" search_works
commands() {
  echo "$(wc -l < "$WORK/ps") different command lines"
  grep -q 'docker run --rm --name demo ' "$WORK/ps" || { echo "the start of the demo was missed"; return 1; }
  ! grep -naF -f "$WORK/secret-values" -e 'Strictly Business' -e "$WORDS" "$WORK/ps"
}
proof "no secret and no word of a judge in any command line that ran" commands
google_folder() {  # the runbook's look into the folder of Google's program (C9); gcloud is a stand-in here, so the file is ours
  local folder=/root/.config/gcloud/logs look; look=$(grep -m1 -F 'grep -rlaF -f <(' "$HERE/RUNBOOK.md"); mkdir -p $folder; echo "Running [gcloud.secrets.versions.access]" > $folder/try.log
  bash -c "$look" | tee "$WORK/look-1"; cat "$WORK/secrets/DEMO_ALERT_URL" >> $folder/try.log; bash -c "$look" | tee "$WORK/look-2"; rm -r /root/.config/gcloud
  [ "$(cat "$WORK/look-1")" = "ended with 1" ] && [ "$(cat "$WORK/look-2")" = "$folder/try.log"$'\n'"ended with 0" ]
}
proof "the runbook's look into the folder of Google's program finds a secret there, and names the file only" google_folder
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
