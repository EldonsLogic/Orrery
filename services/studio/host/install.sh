#!/bin/sh
# Sets up the judges' demo on a fresh Debian 13 server (WEB-062, RUNBOOK.md, B7 and B8). Safe to run again: it never formats a disk that holds anything,
# and it restarts the front door but not the demo. Run it when no judge is at work: Debian may bring a newer Docker with it, and that restarts the demo.
#   sudo sh install.sh ADDRESS END_DAY IMAGE
set -eu
cd "$(dirname "$0")"
stop() { echo "STOP: $1" >&2; exit 1; }
put() { install -D -m "$1" "$2" "$3"; }

[ $# = 3 ] || stop "say it like this: sudo sh install.sh demo.example.com 2027-02-01 NAME_OF_THE_IMAGE@sha256:..."
[ "$(id -u)" = 0 ] || stop "start it with sudo"
HOST=$1 END_DAY=$2 IMAGE=$3 DISK=/dev/disk/by-id/google-demo-data
echo "$HOST" | grep -Eqx '[a-z0-9-]+(\.[a-z0-9-]+)+' || stop "the address is a name like demo.example.com, in small letters, without https://"
echo "$END_DAY" | grep -Eqx '[0-9]{4}-[0-9]{2}-[0-9]{2}' || stop "the end day is written YYYY-MM-DD"
echo "$IMAGE" | grep -Eqx '[^[:space:]]+@sha256:[0-9a-f]{64}' || stop "the image must end with @sha256: and its fingerprint (B6 prints it)"
[ -b "$DISK" ] || stop "the data disk is not attached under the name demo-data (B4)"

timedatectl set-timezone Etc/UTC
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
[ -e /usr/sbin/nginx ] || systemctl mask nginx  # Debian would start it at once, with a page of its own for the whole internet
apt-get install -qy --no-install-recommends docker.io docker-cli iptables nftables nginx libnginx-mod-stream certbot curl ca-certificates unattended-upgrades

# The data disk. It is formatted only when nothing at all is found on it.
found=0; blkid -p "$DISK" || found=$?
case $found in
  0 | 8) echo "The data disk already holds something: left as it is" ;;
  2) mkfs.ext4 -q -m 0 "$DISK" ;;
  *) stop "the data disk cannot be read" ;;
esac
line="$DISK /data ext4 discard,nofail,nodev,nosuid,noexec 0 2"
mkdir -p /data /etc/demo
install -d -m 755 /var/lib/demo  # nginx looks in there whether the month's traffic is used up
grep -qxF "$line" /etc/fstab || echo "$line" >> /etc/fstab
systemctl daemon-reload
mountpoint -q /data || mount /data
chown 10001:10001 /data  # the user of the container
chmod 700 /data

put 700 demo-firewall /usr/local/sbin/demo-firewall
put 700 demo-prepare /usr/local/sbin/demo-prepare
put 700 demo-watch /usr/local/sbin/demo-watch
for unit in demo.service demo-firewall.service demo-watch.service demo-watch-failed.service demo-watch.timer; do put 644 "$unit" "/etc/systemd/system/$unit"; done
put 644 nginx-restart.conf /etc/systemd/system/nginx.service.d/demo.conf
put 644 apt-timer.conf /etc/systemd/system/apt-daily-upgrade.timer.d/demo.conf
put 644 journald.conf /etc/systemd/journald.conf.d/demo.conf
put 644 apt.conf /etc/apt/apt.conf.d/52demo
printf 'DEMO_ORIGIN=https://%s\nDEMO_END_DAY=%s\nDEMO_IP_HEADER=X-Forwarded-For\n' "$HOST" "$END_DAY" > /etc/demo/settings

# demo0 and 172.30.0.1: the names under which demo-firewall and nginx.conf know the container's network. 1460 is Google's packet size.
docker network inspect demo-net >/dev/null 2>&1 || docker network create --subnet 172.30.0.0/24 --gateway 172.30.0.1 \
  --opt com.docker.network.bridge.name=demo0 --opt com.docker.network.driver.mtu=1460 demo-net
gcloud auth configure-docker "${IMAGE%%/*}" --quiet
docker pull -q "$IMAGE"
echo "IMAGE=$IMAGE" > /etc/demo/image

systemctl daemon-reload
systemctl restart systemd-journald apt-daily-upgrade.timer
systemctl enable demo.service
systemctl enable --now demo-firewall.service demo-watch.timer
/usr/local/sbin/demo-firewall  # also when the unit stood already

# The front door. Without a certificate only its first part, which lets the certificate be made.
DNS=$(sed -n 's/^nameserver \([0-9.]*\)$/\1/p' /etc/resolv.conf | head -1)
[ -n "$DNS" ] || stop "/etc/resolv.conf names no name server"
sure=yes; [ -s "/etc/letsencrypt/live/$HOST/fullchain.pem" ] || sure=no
{ if [ $sure = yes ]; then cat nginx.conf; else sed '/^  # From here on/,$d' nginx.conf; echo "}"; fi; } | sed "s/__HOST__/$HOST/g; s/__DNS__/$DNS/" > /etc/nginx/demo.conf.new
nginx -t -c /etc/nginx/demo.conf.new
mv /etc/nginx/demo.conf.new /etc/nginx/nginx.conf
# Each time, also with the same settings: an earlier run may have ended between these lines.
systemctl unmask nginx
systemctl enable nginx
systemctl restart nginx
systemctl is-active -q nginx || stop "the front door does not run. The reason: journalctl -u nginx"
if [ $sure = no ]; then echo "NEXT: the certificate (runbook, B8). Then run this same line once more: it opens the front door."
else echo "DONE. Start the demo with: systemctl restart demo"; fi
