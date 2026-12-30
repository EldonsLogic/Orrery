"""WEB-062: checks of the files for the online demo's server (services/studio/host). No server, no Docker and no root here: the scripts run on stand-ins for the
programs they call. The real try, on Debian, is try_on_linux.sh."""
import contextlib
import json
import os
import re
import socket
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from services.studio import _paths as P
from services.studio import online  # first: it puts the other services on the path
from services.studio import check_proxy, demo_ai, pace

STUDIO = P.REPO / "services" / "studio"
HOST = STUDIO / "host"
sys.path.insert(0, str(HOST))
import check_front  # noqa: E402
import check_way_out  # noqa: E402

ONLINE = (STUDIO / "online.py").read_text(encoding="utf-8")
DOCKERFILE = (STUDIO / "Dockerfile").read_text(encoding="utf-8")


def read(name: str) -> str:
    return (HOST / name).read_text(encoding="utf-8")


def code(name: str) -> str:
    """The file without its comments."""
    return re.sub(r"(^|\s)(#|//).*", "", read(name), flags=re.M)


UNIT = re.sub(r"\\\n\s*", " ", read("demo.service"))
RUN = re.search(r"^ExecStart=(.*)$", UNIT, re.M)[1]
FRONT = code("nginx.conf")
SERVERS = re.findall(r"^  server \{\n(.*?)^  \}", FRONT[FRONT.index("http {"):], re.M | re.S)  # another name on port 80 and on 443, the demo on port 80 and on 443
PAGE = re.search(r"map \$server_port \$refused_page \{\s+default '(.*?)';", FRONT, re.S)[1]


@pytest.fixture(autouse=True)
def every_thread_ends():
    """A thread that a test leaves behind costs others time: test_notify.py waits up to five seconds for each one, again and again."""
    before = set(threading.enumerate())
    yield
    left = set(threading.enumerate()) - before
    for thread in left:
        thread.join(5)
    assert not [thread.name for thread in left if thread.is_alive()]


def test_the_settings_of_the_host_are_those_the_service_reads():
    names = r"\b(?:DEMO|ANTHROPIC)_[A-Z_]+\b"
    start = ONLINE.split("\ndef create_app()")[1]
    asked = set(re.findall(r'env(?:\.get\(|\[)"(' + names + ')"', start)) | set(re.findall(names, re.search(r"for k in \((.*?)\)", start)[1]))
    given = set(re.findall(r"(?<![A-Z_])((?:DEMO|ANTHROPIC)_[A-Z_]+)=", code("install.sh") + code("demo-prepare"))) | set(re.findall(r"^\s*secret (\w+)", read("demo-prepare"), re.M))
    in_the_image = set(re.findall(r"\b(DEMO_[A-Z_]+)=", DOCKERFILE))
    assert len(asked) == 10 and in_the_image == {"DEMO_DB", "DEMO_STATIC"}
    assert given == asked - in_the_image


def test_no_file_for_the_host_holds_a_secret_and_only_the_start_fetches_them():
    for name in ("install.sh", "demo.service", "nginx.conf", "demo-firewall"):
        assert not re.search(r"DEMO_(PASSCODE|SECRET|ALERT_URL)|API_KEY", read(name)), name
    assert re.findall(r"API_KEY=(\S*?)\\n", read("demo-prepare")) == ["made-up"]


def test_user_port_disk_and_time_to_stop_match_the_image():
    user, port = re.search(r"--uid (\d+) .*? demo ", DOCKERFILE)[1], re.search(r"\bPORT=(\d+)", DOCKERFILE)[1]
    assert "\nUSER demo\n" in DOCKERFILE and f"chown {user}:{user} /data" in read("install.sh")
    assert f"--publish 127.0.0.1:{port}:{port} " in RUN and set(re.findall(r"proxy_pass (http\S+);", FRONT)) == {f"http://127.0.0.1:{port}"}
    folder = re.search(r"DEMO_DB=(/\w+)/", DOCKERFILE)[1]
    assert f"--mount type=bind,src=/data,dst={folder} " in RUN and "RequiresMountsFor=/data" in UNIT
    stop, limit = re.search(r"docker stop -t (\d+) demo", UNIT)[1], re.search(r"TimeoutStopSec=(\d+)", UNIT)[1]
    assert 30 < int(stop) < int(limit)  # gunicorn gives running requests 30 seconds


def test_the_container_has_no_rights_and_writes_to_the_disk_and_memory_only():
    for flag in ("--read-only", "--cap-drop ALL", "--security-opt no-new-privileges", "--memory 2g", "--pids-limit 512", "--network demo-net", "--tmpfs /tmp", "--log-driver none", "--dns 127.0.0.1"):
        assert f" {flag} " in RUN, flag
    assert not re.search(r"--(privileged|cap-add|user|volume|pid|ipc|userns|device|entrypoint)\b| -[a-z]*v ", RUN) and RUN.count("--mount") == RUN.count("--publish") == 1
    assert RUN.endswith("${IMAGE}") and not re.search(r"(PASSCODE|SECRET|KEY)", RUN)


def test_there_is_one_instance():
    """Its name is taken as long as it runs, what is left of the last one goes before the next one starts, and nothing starts a second."""
    assert len(re.findall(r"docker run", UNIT)) == 1 and "--rm --name demo " in RUN and not re.search(r"--scale|--replicas|@", UNIT)
    lines = [x for x in code("demo-prepare").splitlines() if x.strip()]
    assert lines[-1].startswith("docker rm -f demo ") and "ExecStartPre=/usr/local/sbin/demo-prepare" in UNIT
    assert "\nRestart=always\n" in UNIT and "docker run" not in read("install.sh")


def test_the_visitors_address_comes_from_the_connection_only():
    assert re.findall(r"X-Forwarded-For\s+(.*?);", FRONT) == ["$remote_addr"]
    assert not re.search(r"proxy_add_x_forwarded_for|real_ip|set_real_ip_from|underscores_in_headers on|ignore_invalid_headers|proxy_protocol|http_x_", FRONT, re.I)
    assert "DEMO_IP_HEADER=X-Forwarded-For\\n" in read("install.sh") and FRONT.count("underscores_in_headers off;") == 1
    for block in re.findall(r"location [^{]*\{([^}]*)\}", FRONT):  # a header set in a block would replace all of those above it
        assert "proxy_set_header" not in block


def test_the_front_door_writes_down_no_visitor_and_no_word():
    assert re.findall(r"access_log\s+(\S+);", FRONT) == ["off"] and re.findall(r"error_log\s+(.*?);", FRONT) == ["/var/log/nginx/error.log emerg"]
    most, kept = (re.findall(rf"{name}\s+(\w+);", FRONT) for name in ("client_max_body_size", "client_body_buffer_size"))
    assert most == ["300k", "0", "0", "1k"] and kept == ["300k", "1k"] and check_front.MOST_BYTES == 300 * 1024  # what fits is kept in memory whole
    assert re.search(r"location / \{[^}]*client_max_body_size 1k;", FRONT)
    assert re.search(r"location /v1/ \{[^}]*proxy_max_temp_file_size 0;", FRONT)
    assert not re.search(r"-j (N?F?LOG)\b", read("demo-firewall"))


def test_the_front_door_takes_whole_requests_and_answers_to_one_name():
    assert all(f"{x} on;" in FRONT for x in ("proxy_request_buffering", "proxy_buffering", "ssl_reject_handshake"))
    servers = re.split(r"\n  server \{", FRONT.split("\nhttp {")[1])[1:]
    assert [("default_server" in s, "return 444;" in s, "server_name __HOST__;" in s) for s in servers] == [(True, True, False)] * 2 + [(False, False, True)] * 2
    assert online.MAX_BODY_BYTES < check_front.MOST_BYTES
    assert re.findall(r"ssl_protocols (.*?);", FRONT) == ["TLSv1.2 TLSv1.3"] and re.findall(r"server_tokens (\w+);", FRONT) == ["off"]
    slow = {name: int(re.search(rf"{name} (\d+)s;", FRONT)[1]) for name in ("client_header_timeout", "client_body_timeout", "send_timeout", "proxy_read_timeout")}
    assert slow["client_header_timeout"] > check_proxy.HEADERS_OVER and slow["send_timeout"] > check_proxy.REPLY_AFTER
    assert slow["proxy_read_timeout"] > demo_ai.TIMEOUT_S + pace.LINE_SECONDS


def test_how_long_and_how_often_a_visitor_may_ask():
    numbers = dict(re.findall(r"^\s*(limit_req|limit_req_zone|client_header_timeout|client_body_timeout|send_timeout|keepalive_timeout|proxy_connect_timeout|reset_timedout_connection) (.*?);", FRONT.split("\nhttp {")[1], re.M))
    assert numbers == {"limit_req_zone": "$binary_remote_addr zone=visitor:10m rate=60r/s", "limit_req": "zone=visitor burst=1200 nodelay", "client_header_timeout": "20s", "client_body_timeout": "30s",
                       "send_timeout": "60s", "keepalive_timeout": "60s", "proxy_connect_timeout": "5s", "reset_timedout_connection": "on"}
    assert re.findall(r"proxy_connect_timeout (\w+);", FRONT.split("\nhttp {")[0]) == ["10s"]  # the container's way out
    assert re.findall(r"return 301 (\S+);", FRONT) == ["https://__HOST__$request_uri"]


def test_the_server_keeps_its_files_logs_and_updates_as_written():
    text = code("install.sh")
    assert re.findall(r"^put (\d+) (demo-\w+) (\S+)$", text, re.M) == [("700", x, f"/usr/local/sbin/{x}") for x in ("demo-firewall", "demo-prepare", "demo-watch")]
    assert "\nchmod 700 /data\n" in text and "/data ext4 discard,nofail,nodev,nosuid,noexec 0 2" in text
    assert {"Storage=persistent", "MaxRetentionSec=14day", "MaxFileSec=1day", "SystemMaxUse=500M"} <= set(read("journald.conf").splitlines())
    assert {'APT::Periodic::Update-Package-Lists "1";', 'APT::Periodic::Unattended-Upgrade "1";', 'Unattended-Upgrade::Automatic-Reboot "true";', 'Unattended-Upgrade::Automatic-Reboot-WithUsers "true";',
            'Unattended-Upgrade::Automatic-Reboot-Time "23:45";'} <= set(read("apt.conf").splitlines()) and read("apt-timer.conf").splitlines()[-3:] == ["OnCalendar=", "OnCalendar=*-*-* 23:00 UTC", "RandomizedDelaySec=0"]
    unit = read("demo-firewall.service").splitlines()
    assert {"After=docker.service network-online.target", "Wants=docker.service network-online.target", "Before=nginx.service demo.service", "Restart=on-failure"} <= set(unit)
    units = set(re.search(r"for unit in (.*?); do", text)[1].split())
    assert units == {x.name for x in HOST.iterdir() if x.suffix in (".service", ".timer")}


def test_one_visitor_cannot_fill_the_memory():
    """Each request under way may need 300 KB of nginx. HTTP/2 puts many on one connection, so connections alone would bound nothing."""
    at_once = {zone: int(most) for zone, most in re.findall(r"limit_conn (\w+) (\d+);", FRONT)}
    assert at_once == {"at_once": check_front.MOST_AT_ONCE, "at_once_in_all": 3000, "sending": check_front.MOST_SENDING} and re.findall(r"limit_conn_status (\d+);", FRONT) == ["429", "444"]
    assert re.findall(r"limit_conn_zone (\S+) zone=(\w+):", FRONT) == [("$binary_remote_addr", "at_once"), ("$server_name", "at_once_in_all"), ("$sender", "sending")]
    streams = int(re.search(r"http2_max_concurrent_streams (\d+);", FRONT)[1])
    assert 10 * streams < at_once["at_once"] > check_proxy.VISITORS  # ten judges behind one address, and check_proxy.py's slow visitors
    assert at_once["at_once_in_all"] * 300 / 1024 + 2048 < 3000  # MB, beside the container's 2 GB, on a server with 4 GB
    places = {name: int(most) for name, most in re.findall(r"(worker_\w+) (\d+);", FRONT)}
    assert places["worker_processes"] == 1 and 2 * at_once["at_once_in_all"] < places["worker_connections"] <= 8000 < places["worker_rlimit_nofile"]  # one to the visitor, one to the service


def test_the_container_gets_out_to_two_names_only():
    ai = demo_ai.PROVIDER.removeprefix("https://")
    way = re.search(r"\nstream \{(.*?)\n\}", FRONT, re.S)[1]
    assert re.findall(r"map \$ssl_preread_server_name \$way_out \{\s*(.*?)\s*\}", way, re.S)[0].split() == [ai, f"{ai}:443;", "include", "/run/demo/alert[.]name;"]
    assert re.findall(r"proxy_pass (\S+);", way) == ["$way_out"] and "ssl_preread on;" in way
    server, port = re.search(r"listen (\S+):(\d+);", way).groups()
    assert re.findall(r"--add-host (\S+)", RUN) == [f"{ai}:{server}", "${ALERT_HOST}:" + server]
    network = re.search(r"docker network create (.*) demo-net", re.sub(r"\\\n\s*", " ", read("install.sh")))[1]
    assert f"--gateway {server} " in network and "bridge.name=demo0 " in network and check_way_out.SERVER == server
    rules = re.search(r"<<RULES\n(.*?)\nRULES", read("demo-firewall"), re.S)[1]
    chains = {name: [x.strip() for x in body.strip().splitlines()][1:] for name, body in re.findall(r"  chain (\w+) \{\n(.*?)\n  \}", rules, re.S)}
    assert chains["from_container"] == ['iifname "demo0" ct state established,related accept', f'iifname "demo0" tcp dport {port} accept', 'iifname "demo0" reject']
    assert chains["onward"] == ['iifname "demo0" oifname != "demo0" reject'] and chains["redirected"] == [f'iifname "demo0" tcp dport 443 redirect to :{port}']


# ----- the scripts, on stand-ins for the programs they call -----------------------------------------------------------
class Server:
    """A folder in the place of the server's own, and small programs that write down how they were called."""

    def __init__(self, root):
        self.root, self.bin, self.calls = root, root / "bin", root / "calls"
        for d in ("bin", "etc", "run", "data", "lib"):
            (root / d).mkdir()
        self.calls.write_text("")
        (root / "etc/settings").write_text("DEMO_ORIGIN=https://demo.example.com\nDEMO_END_DAY=9999-12-31\nDEMO_IP_HEADER=X-Forwarded-For\n")
        for name in ("docker", "iptables", "sysctl", "demo-firewall", "mountpoint", "systemctl", "sleep"):
            self.program(name)
        # nft: loads what it is given, keeps the count in a file
        self.program("nft", f'''case "$*" in "-f -") cat > "{root}/rules"; sed -n 's/.* used \\([0-9]*\\) bytes.*/\\1/p' "{root}/rules" > "{root}/count" ;;
"list quota inet demo sent") [ -e "{root}/rules" ] ;; "reset quota inet demo sent") [ ! -e "{root}/no-reset" ] && echo 0 > "{root}/count" ;;
"-j reset counter inet demo refused") echo "{{\\"nftables\\": [{{\\"counter\\": {{\\"name\\": \\"refused\\", \\"packets\\": $(cat "{root}/refused" 2>/dev/null || echo 0), \\"bytes\\": 0}}}}]}}"; rm -f "{root}/refused" ;;
"-j list quota inet demo sent") echo "{{\\"nftables\\": [{{\\"quota\\": {{\\"name\\": \\"sent\\", \\"bytes\\": 209715200000, \\"used\\": $(cat "{root}/count"), \\"inv\\": true}}}}]}}" ;; esac''')
        self.program("tc")
        self.program("flock", f"exec {sys.executable} -c 'import fcntl; fcntl.flock(9, fcntl.LOCK_EX)'")  # a real lock; a Mac has no program for it
        self.program("ip", 'echo "default via 10.10.0.1 dev ens4 proto dhcp src 10.10.0.2 metric 100"')
        self.program("df", 'printf "Filesystem 1024-blocks Used Available Capacity Mounted\\n/dev/a 9 9 9 20%% /\\n"')
        self.program("gcloud", 'for x in "$@"; do case "$x" in --secret=DEMO_ALERT_URL) echo "https://alert.example.com/secret-part" ;; --secret=*) echo "value of ${x#--secret=}" ;; esac; done')

    def program(self, name: str, does: str = "") -> None:
        file = self.bin / name
        file.write_text(f'#!/bin/sh\necho "{name} $*" >> "{self.calls}"\n{does}\n')
        file.chmod(0o755)

    def month(self, kept: str) -> None:
        """What stands on the disk after a restart of the server: what was in memory is gone."""
        (self.root / "lib/sent").write_text(kept)
        (self.root / "run/demo/month").unlink(missing_ok=True)

    def run(self, name: str, *words):
        text = read(name)
        for here, there in (("/usr/local/sbin/", f"{self.bin}/"), ("/etc/demo", f"{self.root}/etc"), ("/run/demo", f"{self.root}/run/demo"), ("/var/lib/demo", f"{self.root}/lib"), ("mountpoint -q /data", f"mountpoint -q {self.root}/data")):
            text = text.replace(here, there)
        return subprocess.run(["sh", "-c", text, name, *words], env={"PATH": f"{self.bin}:/usr/bin:/bin"}, capture_output=True, text=True, timeout=30)

    def called(self, name: str) -> list:
        return [x for x in self.calls.read_text().splitlines() if x.startswith(name + " ")]

    @property
    def env(self):
        return self.root / "run/demo/env"


@pytest.fixture
def server(tmp_path):
    return Server(tmp_path)


def test_every_script_is_read_without_an_error():
    for name in ("install.sh", "demo-firewall", "demo-prepare", "demo-watch", "end.sh"):
        assert subprocess.run(["sh", "-n", str(HOST / name)], capture_output=True).returncode == 0, name
        assert os.access(HOST / name, os.X_OK) and re.search(r"^set -eu$", read(name), re.M), name
    assert subprocess.run(["bash", "-n", str(HOST / "try_on_linux.sh")], capture_output=True).returncode == 0


def test_a_start_writes_all_settings_for_the_administrator_alone(server):
    assert server.run("demo-prepare").returncode == 0
    lines = dict(x.split("=", 1) for x in server.env.read_text().splitlines())
    assert lines == {"DEMO_ORIGIN": "https://demo.example.com", "DEMO_END_DAY": "9999-12-31", "DEMO_IP_HEADER": "X-Forwarded-For",
                     "DEMO_ALERT_URL": "https://alert.example.com/secret-part",
                     **{x: f"value of {x}" for x in ("DEMO_PASSCODE", "DEMO_SECRET", "ANTHROPIC_API_KEY")}}
    assert server.env.stat().st_mode & 0o777 == 0o600 and server.env.parent.stat().st_mode & 0o777 == 0o700
    order = [x.split()[0] for x in server.calls.read_text().splitlines()]
    assert order[:2] == ["mountpoint", "demo-firewall"] and server.called("docker") == ["docker rm -f demo"]
    assert not any("value of" in x or "secret-part" in x for x in server.calls.read_text().splitlines())
    way = {name: (server.env.parent / name).read_text() for name in ("alert.name", "names")}
    assert way == {"alert.name": "alert.example.com alert.example.com:443;\n", "names": "ALERT_HOST=alert.example.com\n"} and "systemctl reload nginx" in order_of(server)


def order_of(server) -> list:
    return server.calls.read_text().splitlines()


@pytest.mark.parametrize("name, does", [("mountpoint", "exit 1"), ("demo-firewall", "exit 1"), ("gcloud", "exit 1"), ("gcloud", ""), ("gcloud", "echo http://alert.example.com/x"),
                                        ("gcloud", "echo 'https://a;b/x'"), ("systemctl", "exit 1")])
def test_no_start_without_the_disk_the_firewall_or_a_secret(server, name, does):
    server.program(name, does)
    assert server.run("demo-prepare").returncode != 0
    assert not server.env.exists() and not server.called("docker")


@pytest.mark.parametrize("empty", ["DEMO_PASSCODE", "DEMO_SECRET", "DEMO_ALERT_URL", "ANTHROPIC_API_KEY"])
def test_no_start_with_one_empty_secret(server, empty):
    server.program("gcloud", f'case "$*" in *--secret={empty}\\ *) ;; *DEMO_ALERT_URL*) echo https://alert.example.com/x ;; *) echo value ;; esac')
    ran = server.run("demo-prepare")
    assert ran.returncode != 0 and f"the secret {empty} is empty" in ran.stderr and not server.env.exists() and not server.called("docker")


def test_the_load_run_never_fetches_the_real_key(server):
    (server.root / "run/demo").mkdir()
    (server.root / "run/demo/load-run").touch()
    assert server.run("demo-prepare").returncode == 0
    assert {"ANTHROPIC_API_KEY=made-up", "ANTHROPIC_BASE_URL=http://stand-in:9000"} <= set(server.env.read_text().splitlines())
    assert len(server.called("gcloud")) == 3 and not any("ANTHROPIC" in x for x in server.called("gcloud"))


def test_the_firewall_adds_each_rule_once_and_closes_the_metadata_address(server):
    server.program("iptables", f'case "$*" in *" -C "*) grep -qxF -- "iptables $(echo "$*" | sed "s/ -C / -I /")" "{server.calls}" ;; esac')
    for _ in range(2):
        assert server.run("demo-firewall").returncode == 0
    added = [x for x in server.called("iptables") if " -I " in x]
    assert len(added) == len(set(added)) == 3
    shut = [x for x in added if "-I DOCKER-USER " in x or "--uid-owner www-data" in x]
    assert len(shut) == 2 and all("-d 169.254." in x and " -p tcp ! --dport 53 " in x and x.endswith("-j REJECT --reject-with tcp-reset") for x in shut)
    assert sorted(re.findall(r"--connlimit-above (\d+) --connlimit-mask (\d+)", "\n".join(added))) == [("240", "32")]  # no total here: forged addresses would fill it (nginx.conf)
    assert server.called("sysctl") == ["sysctl -qw net.netfilter.nf_conntrack_tcp_timeout_syn_recv=10"] * 2  # each start, also after a restart of the server


def test_new_rules_take_the_place_of_the_old_ones_in_one_step(server):
    (server.root / "lib/sent").write_text("")
    assert server.run("demo-firewall", "replace").returncode == 0  # also when there is no table yet
    assert server.run("demo-firewall").returncode == 0 and server.called("nft").count("nft -f -") == 1  # a table that stands is left alone
    server.calls.write_text("")
    assert server.run("demo-firewall", "replace", "to-visitors").returncode == 0
    assert server.called("nft") == ["nft -f -"]  # one call: nft takes all of it or nothing
    assert server.called("tc")[0].startswith("tc qdisc replace dev to-visitors ")
    rules = (server.root / "rules").read_text()
    assert rules.startswith("add table inet demo\ndelete table inet demo\ntable inet demo {\n") and rules.count("delete ") == 1
    assert all(f"chain {x} {{" in rules for x in ("monthly", "leaving", "from_container", "onward", "redirected"))
    server.calls.write_text("")
    server.program("nft", "exit 1")  # the new rules cannot be loaded
    assert server.run("demo-firewall", "replace").returncode != 0 and not [x for x in server.called("nft") if "delete" in x or "flush" in x]
    for name in ("RUNBOOK.md", "demo-firewall", "demo-prepare", "demo-watch", "install.sh"):
        assert not re.search(r"nft (delete|flush) (table|chain|ruleset)", read(name)), name
    assert re.search(r"^sudo demo-firewall replace && sudo systemctl restart demo$", read("RUNBOOK.md"), re.M)


def watched(server) -> None:
    (server.root / "run/demo").mkdir()
    server.env.write_text("DEMO_PASSCODE=x\nDEMO_ALERT_URL=https://alert.example.com/secret-part\n")
    server.program("curl", f'case "$*" in *healthz*) ;; *) cat >> "{server.root}/typed" ;; esac')


def sent(server) -> list:
    """What went to the phone."""
    return [x for x in server.called("curl") if " -K - " in x]


def test_a_full_disk_sends_one_message_and_its_address_stands_in_no_command(server):
    watched(server)

    def full(percent):
        server.program("df", f'echo "Filesystem 1024-blocks Used Available Capacity Mounted"; echo "/dev/a 9 9 9 20% /"; echo "/dev/b 9 9 9 {percent}% /data"')
        assert server.run("demo-watch").returncode == 0
        return len(sent(server))
    assert [full(80), full(81), full(95), full(40), full(90)] == [0, 1, 1, 1, 2]
    said = sent(server)[0]
    assert "secret-part" not in said and json.loads(re.search(r"-d (\{.*\})", said)[1]) == {"text": "Judge demo: a disk of the server is 81 % full. See the runbook, part D."}
    assert (server.root / "typed").read_text().splitlines()[0] == 'url = "https://alert.example.com/secret-part"'
    server.program("curl", "exit 22")  # the message did not arrive: it is tried again
    (server.root / "run/demo/told-disk").unlink()
    assert server.run("demo-watch").returncode != 0 and not (server.root / "run/demo/told-disk").exists()


def test_the_months_traffic_has_a_cap_that_a_restart_does_not_forget(server):
    now = "2027-01"
    server.program("date", f'[ "$TZ $*" = "UTC+9 +%Y-%m" ] && echo {now} || echo another')  # Google's month begins at midnight Pacific time, 7:00 or 8:00 UTC
    state, closed = server.root / "lib/sent", server.root / "lib/closed"
    watched(server)

    def start(kept: str) -> int:
        state.write_text(kept)
        (server.root / "rules").unlink(missing_ok=True)
        assert server.run("demo-firewall").returncode == server.run("demo-firewall").returncode == 0
        return int((server.root / "count").read_text())

    def look(count: int, *words) -> tuple:
        (server.root / "count").write_text(str(count))
        assert server.run("demo-watch", *words).returncode == 0
        return int(state.read_text().split()[1]), closed.exists(), len(sent(server))
    assert start(f"{now} 7000\n") == 7000 and server.called("nft").count("nft -f -") == 1
    assert start("2000-01 7000\n") == start("") == 0
    rules = (server.root / "rules").read_text()
    assert re.search(r'quota sent { over 200000 mbytes used 0 bytes }.*chain monthly { quota name "sent" drop; }', rules, re.S)
    out = [x.strip() for x in re.search(r"chain leaving \{\n(.*?)\n  \}", rules, re.S)[1].splitlines()]
    assert out == ["type filter hook output priority 0; policy accept;", 'oifname { "lo", "demo0" } accept',  # what stays on the server
                   'tcp sport { 80, 443 } ct status assured add @visitors { ip daddr quota over 400 mbytes } counter name "refused" drop',  # one visitor in 24 hours
                   "tcp sport { 80, 443 } goto monthly", 'meta skuid "www-data" goto monthly']  # all visitors, and what nginx sends for the container
    assert "set visitors { type ipv4_addr; size 65535; flags dynamic, timeout; timeout 1d; }" in rules
    assert server.called("tc")[0] == "tc qdisc replace dev ens4 root tbf rate 100mbit burst 256kb latency 400ms"
    most = 200_000 * 1024 ** 2
    assert most < 200 * 1024 ** 3  # what the Standard tier gives free
    server.month(f"{now} 0\n")
    half, late = most // 2, most // 40 * 39
    assert [look(x) for x in (half - 1, half, half + 1, late - 1)] == [(half - 1, False, 0), (half, False, 1), (half + 1, False, 1), (late - 1, False, 1)]
    assert [look(x) for x in (late, most)] == [(late, True, 2), (most, True, 2)]
    said = [json.loads(re.search(r"-d (\{.*\})", x)[1])["text"] for x in sent(server)]
    assert "half of this month's traffic is used" in said[0] and "traffic is used up" in said[1]
    assert look(most, "open") == (0, False, 2)  # the administrator opens it
    assert look(late)[1:] == (True, 3)
    server.month(f"2000-01 {most}\n")
    assert look(most) == (0, False, 3)  # a new month
    assert "ExecStartPre=/usr/sbin/nft list quota inet demo sent" in read("nginx-restart.conf")  # no front door that nobody counts


def test_the_runbook_tries_the_message_of_the_watch_without_touching_the_firewall(server):
    watched(server)
    (server.root / "lib/sent").write_text("")
    assert server.run("demo-firewall").returncode == 0
    line = re.search(r"^mkdir /var/lib/demo/sent\.new; systemctl start demo-watch; rmdir /var/lib/demo/sent\.new$", read("RUNBOOK.md"), re.M)[0]
    before, there = (server.root / "rules").read_text(), server.root / "lib/sent.new"
    there.mkdir()
    ran = server.run("demo-watch")
    assert ran.returncode != 0 and "the count does not get onto the disk" in ran.stderr and "nft" not in line
    there.rmdir()
    assert server.run("demo-watch").returncode == 0 and (server.root / "rules").read_text() == before


def test_an_address_that_had_its_share_of_the_day_is_told_once(server):
    watched(server)
    (server.root / "lib/sent").write_text("")
    (server.root / "count").write_text("5")
    told = server.root / "run/demo/told-share"

    def look(refused: int) -> int:
        (server.root / "refused").write_text(str(refused))
        assert server.run("demo-watch").returncode == 0
        return len(sent(server))
    assert [look(0), look(3), look(4), look(0)] == [0, 1, 1, 1] and "one address has had its 400 MB of today" in sent(server)[0]
    os.utime(told, (0, 0))  # more than a day ago
    assert [look(0), look(1)] == [1, 2]


def test_the_watch_asks_the_service_every_minute_so_that_it_deletes_what_is_old(server):
    watched(server)
    (server.root / "count").write_text("5")
    server.program("curl", 'case "$*" in *healthz*) exit 7 ;; esac')  # the demo is stopped: that is no fault of the watch
    assert server.run("demo-watch").returncode == 0
    assert [x.split()[-1] for x in server.called("curl")] == ["http://127.0.0.1:8080/healthz"]


def test_a_message_that_cannot_be_sent_keeps_nothing_else_from_being_done(server):
    watched(server)
    server.program("date", "echo 2027-01")
    server.month("2027-01 0\n")
    (server.root / "count").write_text(str(200_000 * 1024 ** 2))  # used up, an address had its share, a disk is full, and the phone does not answer
    (server.root / "refused").write_text("3")
    server.program("df", 'printf "Filesystem 1024-blocks Used Available Capacity Mounted\\n/dev/a 9 9 9 95%% /\\n"')
    server.program("curl", 'case "$*" in *healthz*) ;; *) exit 7 ;; esac')
    ran = server.run("demo-watch")
    assert ran.returncode != 0 and (server.root / "lib/closed").exists() and "healthz" in server.called("curl")[0]
    assert len(sent(server)) == 3 and all(f'the message "{x}" did not get out' in ran.stderr for x in ("traffic", "share", "disk"))
    server.program("curl")  # it answers again: all three come, the one of the counter that starts anew each minute too
    assert server.run("demo-watch").returncode == 0 and len(sent(server)) == 6
    assert server.run("demo-watch").returncode == 0 and len(sent(server)) == 6


def test_a_full_system_disk_does_not_keep_the_site_open_and_makes_no_new_month(server):
    watched(server)
    server.program("date", "echo 2027-02")
    server.month("2027-01 7000\n")
    most, count = 200_000 * 1024 ** 2, server.root / "count"
    count.write_text("7000")
    (server.root / "lib/sent.new").mkdir()  # nothing can be written there
    assert server.run("demo-watch").returncode != 0 and count.read_text() == "0\n"  # the new month
    count.write_text(str(most))
    ran = server.run("demo-watch")
    assert ran.returncode != 0 and "does not get onto the disk" in ran.stderr and (server.root / "lib/closed").exists() and count.read_text() == str(most)
    assert "traffic is used up" in sent(server)[-1]


def test_two_runs_at_the_turn_of_a_month_wait_for_each_other(server):
    """The timer's and one by hand. Both write the same two files."""
    watched(server)
    server.program("date", "echo 2027-02")
    (server.root / "count").write_text("7000"), (server.root / "lib/sent").write_text("2027-01 7000\n")
    (server.bin / "nft").rename(server.bin / "nft-itself")
    server.program("nft", f'case "$*" in "reset quota"*) /bin/sleep 1 ;; esac; exec "{server.bin}/nft-itself" "$@"')
    with ThreadPoolExecutor(2) as pool:
        ran = list(pool.map(lambda _: server.run("demo-watch"), range(2)))
    assert [(x.returncode, x.stderr) for x in ran] == [(0, "")] * 2 and server.called("flock") == ["flock -w 60 9"] * 2
    assert server.called("nft").count("nft reset quota inet demo sent") == 2 and (server.root / "lib/sent").read_text() == "2027-02 0\n"  # once, written down by both programs


def test_a_run_that_cannot_get_its_turn_says_so_and_touches_nothing(server):
    watched(server)
    server.program("flock", "exit 1")
    (server.root / "lib/closed").touch()
    for words in ([], ["open"]):
        ran = server.run("demo-watch", *words)
        assert ran.returncode != 0 and "demo-watch: another run does not end, so this one did nothing" in ran.stderr
    assert not server.called("nft") and (server.root / "lib/closed").exists()
    assert "`another run does not end`" in read("RUNBOOK.md")


def test_opening_by_hand_in_the_same_month_is_tried_again_too(server):
    """The traffic is used up, a founder opens the site, and the kernel refuses to start the count again."""
    watched(server)
    server.program("date", "echo 2027-02")
    most, closed, refuses = 200_000 * 1024 ** 2, server.root / "lib/closed", server.root / "no-reset"
    (server.root / "count").write_text(str(most)), server.month(f"2027-02 {most}\n"), closed.touch(), refuses.touch()
    for words in (["open"], []):
        ran = server.run("demo-watch", *words)
        assert ran.returncode != 0 and "the count of the month does not start again" in ran.stderr and closed.exists()
    refuses.unlink()
    assert server.run("demo-watch").returncode == 0 and not closed.exists() and (server.root / "lib/sent").read_text() == "2027-02 0\n"
    assert "it is tried again every minute, also after `demo-watch open`" in read("RUNBOOK.md")


@pytest.mark.parametrize("between", ["nothing", "a restart of the server", "a full disk", "both"])
def test_a_month_that_does_not_start_is_tried_again_until_it_does(server, between):
    """Last month was used up, and at the turn of the month the kernel refuses to start the count again."""
    watched(server)
    server.program("date", "echo 2027-02")
    most, count, kept, closed, refuses = 200_000 * 1024 ** 2, server.root / "count", server.root / "lib/sent", server.root / "lib/closed", server.root / "no-reset"
    count.write_text(str(most)), kept.write_text(f"2027-01 {most}\n"), (server.root / "run/demo/month").write_text("2027-01\n"), closed.touch(), refuses.touch()

    def still_waits():
        ran = server.run("demo-watch")
        assert ran.returncode != 0 and "demo-watch: the count of the month does not start again" in ran.stderr and closed.exists()  # the error is what sends the message
        assert kept.read_text().startswith("2027-01 ")  # the disk names the new month only when its count has started
    still_waits(), still_waits()
    if between in ("a full disk", "both"):
        (server.root / "lib/sent.new").mkdir()
    if between in ("a restart of the server", "both"):
        for file in (server.root / "run/demo").glob("[!e]*"):  # all but the settings, which each start writes anew
            file.unlink()
        assert server.run("demo-firewall").returncode == 0
    still_waits()
    refuses.unlink()
    asked = server.called("nft").count("nft reset quota inet demo sent")
    full = between in ("a full disk", "both")
    assert (server.run("demo-watch").returncode == 0) is not full and not closed.exists() and int(count.read_text()) == 0
    count.write_text("7000")
    server.run("demo-watch")
    assert server.called("nft").count("nft reset quota inet demo sent") == asked + 1 == 4 and count.read_text() == "7000"  # once it has started it goes on
    assert kept.read_text().startswith("2027-01 ") if full else kept.read_text() == "2027-02 7000\n"


@pytest.mark.parametrize("name, does, says", [("nft", "exit 1", "nobody counts the traffic"), ("df", "exit 1", "the disks cannot be read"), ("curl", 'case "$*" in *healthz*) ;; *) exit 7 ;; esac', "did not get out")])
def test_the_watch_does_not_fail_in_silence(server, name, does, says):
    watched(server)
    server.program("date", "echo 2027-01")
    server.month("2027-01 0\n")
    (server.root / "count").write_text(str(200_000 * 1024 ** 2))
    server.program(name, does)
    ran = server.run("demo-watch")
    assert ran.returncode != 0 and says in ran.stderr
    assert "\nOnFailure=demo-watch-failed.service\n" in read("demo-watch.service") and "\nExecStart=/usr/local/sbin/demo-watch failed\n" in read("demo-watch-failed.service")
    assert all("\nTimeoutStartSec=90\n" in read(f"{x}.service") for x in ("demo-watch", "demo-watch-failed"))  # one that hangs fails too
    server.program("curl")
    before = len(sent(server))
    assert server.run("demo-watch", "failed").returncode == server.run("demo-watch", "failed").returncode == 0
    assert len(sent(server)) == before + 1 and "the watch of the server does not work" in sent(server)[-1]
    os.utime(server.root / "run/demo/told-watch", (0, 0))  # more than an hour ago
    assert server.run("demo-watch", "failed").returncode == 0 and len(sent(server)) == before + 2
    server.program("curl", "exit 7")
    os.utime(server.root / "run/demo/told-watch", (0, 0))
    assert server.run("demo-watch", "failed").returncode == server.run("demo-watch", "test").returncode == 1


def test_stop_now_closes_at_once_and_only_a_person_opens_again(server):
    now, closed = "2027-01", server.root / "lib/closed"
    server.program("date", f"echo {now}")
    watched(server)
    (server.root / "lib/sent").write_text(f"{now} 7000\n")
    (server.root / "count").write_text("7000")
    server.program("systemctl", f'[ -e "{closed}" ] || echo "the door was still open" >> "{server.calls}"')
    ran = server.run("demo-watch", "close")
    assert ran.returncode == 0 and ran.stdout.startswith("CLOSED") and order_of(server) == ["systemctl stop demo"]  # the door first, then the container
    for kept in (f"{now} 7000\n", "2000-01 7000\n"):  # every minute, and on the first of a month
        server.month(kept)
        assert server.run("demo-watch").returncode == 0 and closed.exists()
    server.program("curl", "exit 7")
    ran = server.run("demo-watch", "open")
    assert ran.returncode == 1 and "STILL CLOSED" in ran.stderr and closed.exists()
    server.program("curl")
    (server.root / "count").write_text("7000")
    ran = server.run("demo-watch", "open")
    assert ran.returncode == 0 and ran.stdout == "OPEN.\n" and not closed.exists() and order_of(server).count("systemctl restart demo") == 2
    assert server.run("demo-watch", "open").stdout == "It is open already.\n"
    assert (server.root / "count").read_text() == "7000"  # neither of the two gives the month a new count


def test_a_closed_site_says_so_in_both_languages():
    assert "if (-f /var/lib/demo/closed) { return 503; }" in FRONT and "error_page 503 @closed;" in FRONT and "error_page 429 500 502 504 @busy;" in FRONT
    own = {name: (re.findall(r'add_header (\S+) .* always;', body), said or PAGE)
           for name, body, said in re.findall(r"location (@\w+) \{(.*?)return \d+ (?:'(.*?)'|\$refused_page);\s+\}", FRONT, re.S)}
    assert set(own) == {"@closed", "@busy", "@refused"} and all(x[0] == ["Content-Security-Policy", "X-Content-Type-Options", "Strict-Transport-Security"] for x in own.values())
    said = own["@closed"][1]
    ended = json.loads((HOST.parent / "online_labels.json").read_text(encoding="utf-8"))["refused"]["ended"]
    busy = json.loads((HOST.parent / "online_labels.json").read_text(encoding="utf-8"))["refused"]["busy"]
    assert re.findall(r"<p (.*?)>(.*?)</p>", own["@busy"][1]) == [('lang="en"', busy["en"]), ('lang="ar" dir="rtl"', busy["ar"])]
    assert re.findall(r"<p (.*?)>(.*?)</p>", said) == [('lang="en"', "This demo is closed for now. Write to hello@seshna.com."),
                                                      ('lang="ar" dir="rtl"', "هذا العرض التجريبي مغلق الآن. راسلنا على hello@seshna.com.")]
    assert re.findall(r"<p (.*?)>(.*?)</p>", own["@refused"][1]) == [
        ('lang="en"', "The demo cannot take this request. If you sent a long text, make it shorter. If not, open https://__HOST__ and try again."),
        ('lang="ar" dir="rtl"', "لا يمكن للعرض التجريبي قبول هذا الطلب. إذا أرسلت نصًا طويلًا فاختصره. وإلا فافتح https://__HOST__ وحاول مرة أخرى.")]
    assert not any(re.search(r"nginx|frappe|erpnext|style|color|#[0-9a-f]{3}", text, re.I) for _, text in own.values())
    said = re.findall(r">([^<]+)</p>", said)
    assert 'default_type "text/html; charset=utf-8";' in FRONT
    assert all(x.split(". ")[1] in ended[lang] for x, lang in zip(said, ("en", "ar")))  # the same address and words as on the day the demo ends
    assert "OnUnitActiveSec=1min" in read("demo-watch.timer")


def test_every_refusal_of_the_front_door_leads_to_the_demos_own_page():
    """A request line that is too long or cannot be read has no address yet. nginx finds no @name for such a request and would answer with its own page."""
    broken = {"400", "405", "413", "414", "494", "501", "505"}  # what nginx refuses before it asks a line of the server
    leads = lambda server: {code: where for codes, where in re.findall(r"^    error_page ([\d ]+?)(?: =400)? (\S+);", server, re.M) for code in codes.split()}
    other_80, other_443, http, https = SERVERS
    assert {x for x, where in leads(https).items() if where == "/refused"} == broken | {"404", "497"} and {x for x, where in leads(http).items() if where == "/refused"} == broken | {"403", "404"}
    assert "error_page 494 497 =400 /refused;" in https and "error_page 494 =400 /refused;" in http  # nginx's own numbers go to nobody
    assert https.count("recursive_error_pages on;") == 1  # a closed site says so here too, and not with nginx's page
    for server in (other_80, other_443):  # on the way to /none the last line is asked: the connection ends, and nobody hears the demo's name
        assert leads(server) == dict.fromkeys(broken | {"497"}, "/none") and server.count("return 444;") == 1 and "location" not in server and "__HOST__" not in server


def test_waiting_bodies_of_a_few_addresses_do_not_take_every_place():
    """nginx waits for a body as long as a byte comes now and then, and each request that waits holds a place of those for everybody."""
    keys = re.search(r"map \$http_content_length\$http_transfer_encoding \$sender \{\s*(.*?)\s*\}", FRONT, re.S)[1]
    assert re.sub(r"\s+", " ", keys) == '"" ""; default $binary_remote_addr;'  # who announces a body is counted, by the address; everybody else is not
    https = SERVERS[3]
    assert re.search(r"^    limit_conn sending 40;", https, re.M) and "limit_conn" not in "".join(re.findall(r"^    location .*?^    \}", https, re.M | re.S))  # a location with one of its own would lose all three
    in_all = int(re.search(r"limit_conn at_once_in_all (\d+);", https)[1])
    assert in_all / check_front.MOST_SENDING == 75 and check_front.MOST_SENDING == 10 * 4
    text = read("RUNBOOK.md")
    assert "so that takes 75 addresses. Before this limit it took 15, and it still takes 15 for somebody who writes a program" in text and in_all / check_front.MOST_AT_ONCE == 15
    many = re.search(r"^MANY = .*range\((\d+), (\d+)\)", read("try_parts.py"), re.M)  # the try needs so many visitors, and looks for their addresses in the logs
    first, end = int(many[1]), int(many[2])
    assert (end - first + 1) * check_front.MOST_SENDING >= in_all and read("try_on_linux.sh").count(f"$(seq {first} {end - 1}); do") == 2
    assert f"lets {check_front.MOST_SENDING} of them wait for one address and refuses the other {check_proxy.VISITORS - check_front.MOST_SENDING} at once" in text  # C5
    assert f"holds all {in_all:,} places from {end - first + 1} addresses" in text


@pytest.mark.parametrize("comes_back, names", [(b"\0\7", True), (b"\0\1", False)])
def test_the_runbook_asks_googles_address_on_port_53(comes_back, names):
    """C3, as the two lines stand there: that port gives no rights away, and it looks up names."""
    text = read("RUNBOOK.md")
    rights, lookup = re.findall(r"^sudo runuser -u www-data -- (.*169\.254\.169\.254\W+53\b.*)$", text, re.M)
    assert rights == r"curl -sS -m 5 -o /dev/null -w '%{http_code}\n' -H 'Metadata-Flavor: Google' http://169.254.169.254:53/computeMetadata/v1/"
    assert "If the first one prints 200, do not open" in text
    places = int(re.search(r"worker_connections (\d+);", FRONT)[1])
    assert f"goes through the same nginx and its same {places:,} places. When all of them are taken" in text
    with socket.create_server(("127.0.0.1", 0)) as door, ThreadPoolExecutor(1) as pool:
        door.settimeout(20)

        def answer() -> bytes:
            with door.accept()[0] as line:
                asked = line.recv(512)
                line.sendall(b"\0\x0c" + comes_back + bytes(10))
                return asked
        asked = pool.submit(answer)
        ran = subprocess.run(["bash"], input=lookup.replace('"169.254.169.254", 53', f'"127.0.0.1", {door.getsockname()[1]}'), capture_output=True, text=True, timeout=30)
        assert ran.stdout == f"names: {names}\n", ran
    size, question = asked.result()[:2], asked.result()[2:]
    assert int.from_bytes(size, "big") == len(question) and question == b"\0\7\1\0\0\1\0\0\0\0\0\0\3api\x09anthropic\3com\0\0\1\0\1"


def test_the_try_keeps_the_proofs_that_only_it_can_give():
    """Without one of them it would still say ALL PASSED."""
    steps = read("try_on_linux.sh")
    for name, wants in {"own_page": [""" \\\n    && [ "$(grep -ci '^strict-transport-security: max-age=31536000' "$WORK/own-headers")" = 1 ]"""],
                        "together": ["[ $((SECONDS - start)) -ge 3 ] || said=1", "systemctl start demo-watch || said=1; wait $other || said=1", "return $said"],
                        "google_folder": ["""[ "$(cat "$WORK/look-1")" = "ended with 1" ] && [ "$(cat "$WORK/look-2")" = "$folder/try.log"$'\\n'"ended with 0" ]"""]}.items():
        assert len(re.findall(rf'^proof ".+" {name}$', steps, re.M)) == 1, name
        body = re.search(rf"^{name}\(\) \{{.*?^\}}$", steps, re.M | re.S)[0]
        assert all(x in body for x in wants), name


def test_the_front_doors_own_pages_keep_a_browser_on_https():
    service = re.search(r'\("Strict-Transport-Security", "([^"]+)"\)', ONLINE)[1]
    assert re.findall(r"map \$https \$https_only \{ on \"([^\"]+)\"; \}", FRONT) == [service]  # nothing on a line without https
    http, https = SERVERS[2:]
    line, inside = "add_header Strict-Transport-Security $https_only always;", re.findall(r"^    location (\S+) \{\n(.*?)^    \}", https, re.M | re.S)
    assert {name for name, body in inside if line in body} == {"@closed", "@busy", "@refused"} and FRONT.count("Strict-Transport-Security") == 3 and line not in http
    assert {name for name, body in inside if "proxy_pass" in body and "add_header" not in body} == {"/", "/v1/"}  # the service's answers have it already
    assert not re.search(r"^    add_header", https, re.M)  # it would come a second time there


def test_the_refused_page_has_the_limits_of_every_other_page():
    """nginx answers a `return` before it counts the request, and try_files after that."""
    http, https = SERVERS[2:]
    for server in (http, https):
        way = re.search(r"location = /refused \{(.*?)\}", server, re.S)[1]
        assert "internal;" in way and "client_max_body_size 0;" in way and "try_files /none @refused;" in way and "return" not in way  # 0: a large request must not be refused once more
        assert server.count("return 500 $refused_page;") == 1
    ours = ("limit_req zone=visitor burst=1200 nodelay;", "limit_conn at_once 200;")
    assert all(re.search(f"^    {re.escape(x)}", https, re.M) for x in ours) and "limit_" not in re.search(r"location = /refused \{(.*?)\}", https, re.S)[1]  # they come from above
    assert all(x in http for x in (*ours, "limit_req_status 444;", "limit_conn_status 444;"))  # above them no page of nginx


def test_the_old_firewall_goes_back_as_the_runbook_says(tmp_path):
    """Part D: the copies are made before install.sh, and the lines for going back bring back exactly these files."""
    text = read("RUNBOOK.md")
    part = text[text.index("**New version.**"):text.index("**Before a changed file of this folder")]
    keep, new, back, start = re.findall(r"```bash\n(.*?)```", part, re.S)
    assert "host/install.sh" in new and start == "sudo systemctl restart demo-firewall nginx demo\n"
    for name, does, ran in (("sh", "exit 1", ["sh"]), ("demo-firewall", "exit 1", ["sh", "demo-firewall"]), ("nothing", "true", ["sh", "demo-firewall", "systemctl"])):  # pasted: each line runs by itself
        stand_in = 'sudo() { echo "$1"; [ "$1" != "%s" ] || (%s); }\n' % (name, does)
        assert subprocess.run(["bash"], input=stand_in + new, capture_output=True, text=True).stdout.split() == ran
    before, after = part.split(back)
    assert "ends with `STOP` or an error" in before and "every address starts its 400 MB" in before
    stays = re.search(r"^Everything else .* stays new: (.*)$", after, re.M)[1]
    others = {x for x in re.findall(r"^put \d+ (\S+)", read("install.sh"), re.M) if x not in ("demo-firewall", '"$unit"')}
    assert len(others) == 6 and all(f"`{x}`" in stays for x in (*others, "/etc/nginx/nginx.conf", "/etc/demo/settings")) and "the units" in stays
    (tmp_path / "etc").mkdir()
    (tmp_path / "sbin").mkdir()
    rules, image = tmp_path / "sbin/demo-firewall", tmp_path / "etc/image"
    run = lambda block: subprocess.run(["bash", "-euc", "sudo() { \"$@\"; }\n" + block.replace("/etc/demo", str(tmp_path / "etc")).replace("/usr/local/sbin", str(tmp_path / "sbin"))], check=True)
    rules.write_text("old"), rules.chmod(0o700), image.write_text("old")
    run(keep)
    rules.write_text("new"), image.write_text("new")
    run(back)
    assert (rules.read_text(), image.read_text(), rules.stat().st_mode & 0o777) == ("old", "old", 0o700)


@pytest.mark.parametrize("opens, good", [("nothing", True), ("https://", False), ("http://", False)])
def test_the_try_fails_when_a_page_opens_without_rules(tmp_path, opens, good):
    """The runbook says that no page can be reached then. This is the step of try_on_linux.sh that proves it, on stand-ins."""
    step = re.search(r"^old_rules_back\(\) \{.*?^\}$", read("try_on_linux.sh"), re.M | re.S)[0].replace("/etc/demo", str(tmp_path)).replace("/usr/local/sbin", str(tmp_path))
    (tmp_path / "demo-firewall").write_text(read("demo-firewall"))
    stand_ins = f"""HERE={HOST} TRY_HOST=demo.example.com
sudo() {{ "$@"; }}; systemctl() {{ echo "$*" >> {tmp_path}/units; }}; nft() {{ [ "$1" != list ]; }}; visitor() {{ [[ "$*" == *" {opens}"* ]]; }}
sleep() {{ :; }}; wait_up() {{ :; }}; metadata_shut() {{ :; }}; way_out() {{ :; }}
"""
    ran = subprocess.run(["bash"], input=stand_ins + step + "\nold_rules_back", capture_output=True, text=True, timeout=30)
    assert (ran.returncode == 0) is good, ran
    assert (tmp_path / "units").read_text().splitlines() == ["stop demo nginx demo-firewall", "start --no-block demo-firewall nginx demo", "restart demo-firewall nginx demo"]


@pytest.mark.parametrize("words", [(), ("https://demo.example.com", "2027-02-01", "x@sha256:" + "a" * 64), ("demo.example.com", "soon", "x@sha256:" + "a" * 64),
                                   ("demo.example.com", "2027-02-01", "x:latest"), ("demo.example.com", "2027-02-01", "x@sha256:abc")])
def test_install_refuses_wrong_words_before_it_changes_anything(server, words):
    server.program("id", "echo 0")
    ran = server.run("install.sh", *words)
    assert ran.returncode == 1 and ran.stderr.startswith("STOP: ") and "data disk" not in ran.stderr and len(server.calls.read_text().splitlines()) <= 1


def test_no_other_page_stands_open_before_the_certificate_is_there():
    text, front = read("install.sh"), read("nginx.conf")
    steps = ["|| systemctl mask nginx", "apt-get install ", "/^  # From here on/,$d", "nginx -t -c ", "mv /etc/nginx/demo.conf.new /etc/nginx/nginx.conf", "systemctl unmask nginx", "systemctl restart nginx"]
    assert [text.count(x) for x in steps] == [1] * len(steps) and sorted(steps, key=text.index) == steps
    first = re.split(r"^  # From here on", front, flags=re.M)
    assert len(first) == 2
    lines = re.search(r"^sure=yes;.*\n\{ .* > /etc/nginx/demo\.conf\.new$", text, re.M)[0]
    made = lambda there: subprocess.run(["bash", "-eu"], cwd=HOST, capture_output=True, text=True, check=True, input="HOST=demo.example.com DNS=192.0.2.53\n" + lines.replace("-s ", f"{there} = ").replace("> /etc/nginx/demo.conf.new", "")).stdout
    filled = lambda x: x.replace("__HOST__", "demo.example.com").replace("__DNS__", "192.0.2.53")
    assert made("/etc/letsencrypt/live/demo.example.com/fullchain.pem") == filled(front) and made("none") == filled(first[0]) + "}\n"
    assert re.sub(r"#.*", "", first[0]).count("{") == re.sub(r"#.*", "", first[0]).count("}") + 1  # the one that install.sh adds
    assert "location /.well-known/acme-challenge/" in first[0] and "ssl_reject_handshake on;" in first[0] and not re.search(r"ssl_certificate|http://127", first[0])


@pytest.mark.parametrize("starts, stands, done", [(True, True, True), (False, False, False), (True, False, False)])
@pytest.mark.parametrize("before", ["new", "old"])
def test_install_says_done_only_with_a_front_door_that_stands(server, before, starts, stands, done):
    """It starts nginx anew each time, also with the same settings: an earlier run may have ended between the new settings and that start."""
    end = re.search(r"^mv /etc/nginx/demo.conf.new .*", read("install.sh"), re.M | re.S)[0].replace("/etc/nginx", str(server.root))
    (server.root / "demo.conf.new").write_text("new")
    (server.root / "nginx.conf").write_text(before)
    server.program("systemctl", f'case "$1" in is-active) {"true" if stands else "false"} ;; restart) {"true" if starts else "false"} ;; esac')
    ran = subprocess.run(["sh", "-eu", "-c", 'stop() { echo "STOP: $1" >&2; exit 1; }\nsure=yes\n' + end], env={"PATH": f"{server.bin}:/usr/bin:/bin"}, capture_output=True, text=True, timeout=30)
    assert (ran.returncode == 0, ran.stdout.startswith("DONE")) == (done, done)
    assert [x.split()[1] for x in server.called("systemctl")] == ["unmask", "enable", "restart", "is-active"][:4 if starts else 3] and (server.root / "nginx.conf").read_text() == "new"


def test_install_formats_only_an_empty_disk():
    text = code("install.sh")
    assert len(re.findall(r"mkfs", text)) == 1 and re.search(r"^  2\) mkfs\.ext4 -q -m 0 ", text, re.M)  # 2: blkid found nothing at all
    assert not re.search(r"mkfs[^\n]* -F|wipefs|--force", text)


def test_the_runbook_names_files_that_are_here_and_its_commands_can_be_read():
    text = read("RUNBOOK.md")
    table = [x for row in re.findall(r"^\| (`.*?) \|", text, re.M) for x in re.findall(r"`([^`]+)`", row)]
    here = {f.name for f in HOST.iterdir() if f.is_file()} - {"RUNBOOK.md", "try_on_linux.sh", "try_parts.py", "demo-firewall.service", "demo-watch.service", "demo-watch-failed.service", "demo-watch.timer"}
    assert set(table) == here
    blocks = re.findall(r"```bash\n(.*?)```", text, re.S)
    assert len(blocks) > 20
    for block in blocks:
        ran = subprocess.run(["bash", "-n"], input=block, capture_output=True, text=True)
        assert ran.returncode == 0 and not ran.stderr, block
    pinned = re.search(r"^gunicorn==(\S+)", (STUDIO / "requirements-online.txt").read_text(encoding="utf-8"), re.M)[1]
    assert f"`gunicorn {pinned}`" in text
    assert not re.search(r"AIza|sk-ant|hooks\.slack\.com/services/|@(gmail|seshna)", text.replace("hello@seshna.com", ""))  # the public address


def test_the_builder_that_makes_the_image_is_pinned():
    text = read("RUNBOOK.md")
    build = re.search(r"cat > ~/build.yaml <<END\n(.*?)\nEND", text, re.S)[1]
    names = re.findall(r"^- name: (\S+)\n(?:  env: .*\n)?  args: \['buildx', '(\w+)'", build, re.M)
    assert [what for _, what in names] == ["version", "build"] and len({name for name, _ in names}) == 1 and build.count("- name:") == 2
    assert re.fullmatch(r"gcr\.io/cloud-builders/docker@sha256:[0-9a-f]{64}", names[0][0]) and "it must say `v0.23.0`" in text and "stop, do not take this image to the server" in text
    assert "manifests/latest | grep -i '^docker-content-digest'" in text


@pytest.mark.parametrize("lies_there", [False, True])
def test_the_look_into_the_folder_of_googles_program_names_a_file_and_no_value(server, lies_there):
    """The runbook's two lines (C9), as they stand there."""
    assert server.run("demo-prepare").returncode == 0
    lines = "\n".join(re.findall(r"^grep -(?:cE|rlaF) .*/run/demo/env.*$", read("RUNBOOK.md"), re.M))
    logs = server.root / "gcloud/logs/2027.01.01"
    logs.mkdir(parents=True)
    (logs / "one.log").write_text("Running [gcloud.secrets.versions.access] with --secret: DEMO_PASSCODE\n" + ("value of ANTHROPIC_API_KEY\n" if lies_there else ""))
    ran = subprocess.run(["bash", "-c", lines.replace("/run/demo", f"{server.root}/run/demo").replace("/root/.config/gcloud", f"{server.root}/gcloud")], capture_output=True, text=True)
    assert ran.stdout.split() == ["4", "1", *([str(logs / "one.log"), "ended", "with", "0"] if lies_there else ["ended", "with", "1"])] and not ran.stderr
    assert "`ended with 1`" in read("RUNBOOK.md")


def test_the_runbook_asks_for_a_green_try_and_names_the_limit_of_the_count():
    text = read("RUNBOOK.md")
    before = text[text.index("**Do not start before**"):text.index("**Judges come only after**")]
    assert "The whole try is green at exactly that commit" in before and "`try_on_linux.sh`" in before and 'echo "ALL PASSED"' in read("try_on_linux.sh") and "`ALL PASSED` both times" in before
    assert "each of the two starts the new month's count at zero, and up to another 200,000 MB can leave each time" in text
    assert "DNS only" in text and "`dig +short demo.seshna.com A`" in text


def test_the_runbook_names_one_end_day_and_a_key_that_outlives_it():
    """Both founders: open until the end of May 2027 (#950, 2026-12-27)."""
    text = read("RUNBOOK.md")
    assert set(re.findall(r"host/install\.sh DEMO_HOSTNAME (\S+) ", text) + re.findall(r'"end_day": "([^"]+)"', text)) == {"2027-06-01"}
    assert "the first one on which the demo is closed (UTC): 1 June 2027" in text and "**Expiration:** 7 June 2027" in text


def test_the_runbook_says_what_the_try_on_github_runs_and_what_it_has_shown():
    text = read("RUNBOOK.md")
    start = text[text.index("**To start it at one named commit,**"):text.index("**What limits the cost.**")]
    assert all(x in start for x in ("the merge of that branch into the branch that #1084 goes to", "starts nothing while the two have a conflict", "--json mergeable", "--is-ancestor"))
    shown = re.search(r"^\*\*All of this was green .*actions/runs/51978336441.*$", text, re.M)[0]
    assert all(x in shown for x in ("`demo-firewall replace`", "limit of 40 requests", "two runs of the watch")) and "Not tried on Debian" not in text


def test_no_command_of_the_runbook_works_in_another_project_or_waits_for_an_answer():
    text = read("RUNBOOK.md")
    env = re.search(r"cat > ~/demo\.env <<'END'\n(.*?)\nEND\n", text, re.S)[1]
    assert env.splitlines()[-1] == 'export CLOUDSDK_CORE_PROJECT="${PROJECT:?}"'
    lines = [x for x in re.sub(r"\\\n\s*", " ", text).splitlines() if "gcloud " in x]
    deleting = [x for x in lines if re.search(r"gcloud [\w -]* delete ", x)]
    assert len(deleting) == 3 and all('delete ' in x and '--project="${PROJECT:?}"' in x for x in deleting)
    way = [x for x in lines if re.search(r"gcloud compute (ssh|scp) ", x)]
    assert len(way) == 5 and all(" --quiet" in x for x in way)
    now = [x for x in way if "demo-watch" in x]
    assert [x.split('"')[1] for x in now] == ["sudo demo-watch close", "sudo demo-watch open"] and all(" --project=PROJECT_ID " in x for x in now)
    assert not re.search(r"iptables [^\n]*(ADDRESS|\d\.\d)", text) and text.count('read -rp "address: " A; iptables ') == 2


# ----- the end, in Cloud Shell ----------------------------------------------------------------------------------------
class Cloud(Server):
    """A Google project as `end.sh` sees it: what is in it lies in files, and the program gcloud takes it away."""

    def __init__(self, root, project="demo-4711", ours="demo-4711"):
        super().__init__(root)
        self.has = {"instances": "demo-vm", "disks": "demo-data demo-data-2", "snapshots": "demo-data-europe-west3-a-1", "recoverable-snapshots": "old-1 old-2", "addresses": "demo-ip", "secrets": "A B"}
        for kind, names in self.has.items():
            (root / kind).write_text(names + "\n")
        self.program("gcloud", f'''cd "{root}"
case "$*" in
  "iam service-accounts describe demo-vm@{ours}.iam.gserviceaccount.com --project={ours} --quiet") exit 0 ;;
  *" describe demo-vm@"*) echo "NOT_FOUND" >&2; exit 1 ;;
  "projects describe "*) echo demo; exit 0 ;;
  "projects delete "*) echo gone > project; exit 0 ;;
esac
[ "$1" != beta ] || shift
[ "$1" = secrets ] || shift
kind=$1
[ ! -e "$kind.fails" ] || exit 1
case "$2" in
  list) tr " " "\\n" < "$kind" | grep . || true ;;
  delete) [ ! -e "$kind.stays" ] || exit 0; tr " " "\\n" < "$kind" | grep -vxF "$3" > new || true; mv new "$kind" ;;
esac''')
        (root / "demo.env").write_text(f'PROJECT={project}\n# SPEED="x"\nREGION=europe-west3\nZONE=europe-west3-a\nexport CLOUDSDK_CORE_PROJECT="${{PROJECT:?}}"\n')

    def end(self, *words, typed="demo-4711\n"):
        return subprocess.run(["sh", str(HOST / "end.sh"), *words], env={"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.root), "CLOUDSDK_CORE_PROJECT": "another"}, input=typed,
                              capture_output=True, text=True, timeout=60)

    def left(self) -> dict:
        return {kind: (self.root / kind).read_text().split() for kind in self.has}

    def deleted(self) -> list:
        return [x for x in self.called("gcloud") if " delete " in x or " update " in x]


def test_the_end_deletes_the_demos_project_in_three_steps(tmp_path):
    cloud = Cloud(tmp_path)
    ran = cloud.end("rest")
    assert ran.returncode == 1 and "first the server and the backups; still there: demo-vm demo-data demo-data-2" in ran.stderr and not cloud.deleted()
    ran = cloud.end("server")
    assert ran.returncode == 0 and "Project demo, ID demo-4711. Servers: demo-vm. Disks, backups, recycle bin: demo-data demo-data-2 " in ran.stdout and ran.stdout.endswith("DONE: server\n")
    assert cloud.left() == {**{k: v.split() for k, v in cloud.has.items()}, "instances": [], "disks": []}
    assert cloud.end("rest").returncode == 1 and not (tmp_path / "project").exists()  # backups hold judges' words, and a deleted project can be brought back
    assert cloud.end("server").returncode == cloud.end("backups").returncode == cloud.end("rest").returncode == 0  # once more does no harm
    assert not any(cloud.left().values()) and (tmp_path / "project").exists()
    assert all(x.endswith(" --project=demo-4711 --quiet") or x == "gcloud projects delete demo-4711 --quiet" for x in cloud.deleted())
    assert cloud.deleted()[0] == "gcloud compute instances update demo-vm --zone=europe-west3-a --no-deletion-protection --project=demo-4711 --quiet"


@pytest.mark.parametrize("project, typed, words", [("another", "another\n", ["server"]), ("another", "demo-4711\n", ["backups"]), ("", "\n", ["server"]), ("", "\n", ["rest"]), ("PROJECT_ID", "PROJECT_ID\n", ["server"]),
                                                   ("demo-4711", "\n", ["server"]), ("demo-4711", "", ["server"]), ("demo-4711", "yes\n", ["backups"]), ("demo-4711", "demo\n", ["server"]),
                                                   ("demo-4711", "demo-4711\n", []), ("demo-4711", "demo-4711\n", ["all"])])
def test_the_end_refuses_another_project_an_empty_name_and_a_wrong_answer(tmp_path, project, typed, words):
    cloud = Cloud(tmp_path, project)
    ran = cloud.end(*words, typed=typed)
    assert ran.returncode == 1 and "STOP: " in ran.stderr and ran.stderr.endswith("Nothing was deleted.\n") and not cloud.deleted()


def test_the_end_does_not_guess(tmp_path):
    cloud = Cloud(tmp_path)
    for kind in ("instances", "disks", "snapshots", "recoverable-snapshots"):  # Google gives no list: that is no empty list
        (tmp_path / f"{kind}.fails").touch()
        for step in ("server", "backups", "rest"):
            assert cloud.end(step).returncode != 0 and not cloud.deleted(), (kind, step)
        (tmp_path / f"{kind}.fails").unlink()
    (tmp_path / "disks.stays").touch()
    ran = cloud.end("server")
    assert ran.returncode == 1 and "NOT DONE. Still there: demo-data demo-data-2" in ran.stderr and "DONE: " not in ran.stdout
    before = len(cloud.called("gcloud"))
    for text in ("PROJECT=\nREGION=r\nZONE=z\n", "REGION=r\nZONE=z\n", "PROJECT=demo-4711\nREGION=r\n", 'PROJECT=\nREGION=r\nZONE=z\nexport CLOUDSDK_CORE_PROJECT="${PROJECT:?}"\n'):
        (tmp_path / "demo.env").write_text(text)  # also one of before the last line was in it
        assert "STOP: demo.env names no project" in cloud.end("server").stderr
    (tmp_path / "demo.env").unlink()
    assert "demo.env is not there" in cloud.end("server").stderr and len(cloud.called("gcloud")) == before  # Google was not even asked


# ----- the check of the front door ------------------------------------------------------------------------------------
def test_the_check_of_the_front_door_takes_https_addresses_only():
    for wrong in ("http://demo.example.com", "https://demo.example.com/chat", "demo.example.com", "https://demo.example.com:8443"):
        with pytest.raises(ValueError):
            check_front.Front(wrong)


class Pretending(check_front.Front):
    """A front door that behaves as told."""

    def __init__(self, **answers):
        super().__init__("https://demo.example.com")
        self.tries, self.told = 0, {"trusts": "", "holds": 240, "sending": 40, "refuses": True, **answers}

    def try_passcode(self, more=""):
        if self.told["trusts"] and self.told["trusts"] in more:
            return 403
        self.tries += 1
        return 403 if self.tries <= 10 else 429

    def hold(self, count):
        return [socket.socket() for _ in range(min(count, self.told["holds"]))]

    def begin(self, count):
        return min(count, self.told["sending"]), max(count - self.told["sending"], 0) if self.told["refuses"] else 0


@pytest.mark.parametrize("answers, good", [({}, True), ({"trusts": "X-Forwarded-For:"}, False), ({"holds": 300}, False), ({"holds": 3}, False), ({"sending": 60}, False), ({"sending": 3}, False),
                                           ({"sending": 45}, False), ({"refuses": False}, False)])
def test_the_check_fails_when_an_invented_address_counts_or_nothing_caps_connections(monkeypatch, answers, good):
    monkeypatch.setattr(check_front.time, "sleep", lambda _: None)
    front = Pretending(**answers)
    assert all([check_front.tell(part(front), lambda _: None) for part in (check_front.pretend, check_front.share)]) is good


def told(said: dict, times: int = 1) -> list:
    """The header that keeps a browser on https, on an answer that came over https."""
    return [] if said.get("plain") or said.get("port") == 80 else [("strict-transport-security", " max-age=31536000")] * times


REFUSED, HTTP = [413, 413, 400, 400, 414, 405, 501, 505, 404, 400, 400], [413, 404, 405, 501, 400]


@pytest.mark.parametrize("wrong, statuses, bytes_back, good", [
    (None, REFUSED + HTTP, b"", [True] * 4), ("nginx", REFUSED + HTTP, b"", [True, False, False, True]), (None, [413, 200, *REFUSED[2:], *HTTP], b"", [False, True, True, True]),
    (None, [*REFUSED[:4], 500, *REFUSED[5:], *HTTP], b"", [False, True, True, True]), (None, [*REFUSED, 301, *HTTP[1:]], b"", [True, True, False, True]),
    (None, REFUSED + HTTP, b"<center>nginx</center>", [True, True, True, False])])  # a page without a status
def test_the_check_wants_the_demos_own_page_for_a_refused_request(monkeypatch, wrong, statuses, bytes_back, good):
    front, left = Pretending(), iter(statuses)
    monkeypatch.setattr(front, "ask", lambda *_, **said: (next(left), told(said), b"<center>nginx</center>" if wrong else PAGE.encode()))
    monkeypatch.setattr(front, "send", lambda *_, **__: (bytes_back, check_front.ENDED))
    assert [holds for _, holds, _ in check_front.refuse(front)] == good and next(left, None) is None
    assert {check_front.refuse, check_front.limit} < set(check_front.check.__defaults__[1])


@pytest.mark.parametrize("headers, good", [(told, [True] * 4), (lambda said: [], [True, False, True, True]), (lambda said: told(said, 2), [True, False, True, True]),
                                           (lambda said: told({}), [True, False, False, True])])  # as it should be, never, twice, and over http too
def test_the_check_wants_the_word_about_https_once_and_only_over_https(monkeypatch, headers, good):
    front, left = Pretending(), iter(REFUSED + HTTP)
    monkeypatch.setattr(front, "ask", lambda *_, **said: (next(left), headers(said), PAGE.encode()))
    monkeypatch.setattr(front, "send", lambda *_, **__: (b"", check_front.ENDED))
    assert [holds for _, holds, _ in check_front.refuse(front)] == good
    shut = re.search(r"location @closed \{.*?return 503 '(.*?)';", FRONT, re.S)[1].encode()
    monkeypatch.setattr(front, "ask", lambda *_, **said: (503, headers(said), shut))
    assert [holds for _, holds, _ in check_front.closed(front)] == [good[1]]


def test_the_check_of_a_closed_demo(monkeypatch):
    shut = re.search(r"location @closed \{.*?return 503 '(.*?)';", FRONT, re.S)[1].encode()
    front = Pretending()
    for answers, good in ([(503, shut)], True), ([(503, shut)] * 5 + [(400, PAGE.encode())], False), ([(503, b"<center>nginx</center>")], False):
        left = iter(answers + answers[:1] * 20)
        monkeypatch.setattr(front, "ask", lambda *_, **said: (lambda x: (x[0], told(said), x[1]))(next(left)))
        assert [holds for _, holds, _ in check_front.closed(front)] == [good]


@pytest.mark.parametrize("passed, over, http, good", [(1200, "busy", 180, [True, True]), (2000, "busy", 600, [False, False]), (1200, "nginx", 180, [False, True]), (1200, "twice", 180, [False, True]),
                                                      (1200, "busy", 0, [True, False]), (1200, "busy", 60, [True, False])])  # over http: the first request without an answer, and a limit that is too low
def test_the_check_wants_a_limit_on_the_refused_page(monkeypatch, passed, over, http, good):
    busy = re.search(r"location @busy \{.*?return 500 '(.*?)';", FRONT, re.S)[1].encode()
    page, left, plain = b"HTTP/1.1 404 Not Found\r\n\r\n" + PAGE.encode(), iter(range(2000)), iter(range(600))
    above = b"HTTP/1.1 429 Too Many Requests\r\n\r\n" + (b"<center>nginx</center>" if over == "nginx" else busy)
    slept = []

    def send(said, port=443, **_):
        asked = said.count(b"GET ")
        assert said.count(b"Connection: close") == 1
        if port == 80:
            assert slept == [check_front.PAUSE]  # both ports have one counter, and it is full after the requests on 443
            served = sum(next(plain) < http for _ in range(asked))
            if served < asked:  # the server cuts the line, and half of what was on its way is lost
                return page * (served // 2) + b"HTTP/1.1 4", check_front.ENDED
            return page * served, check_front.ENDED
        assert asked == check_front.EACH
        return b"".join(page if next(left) < passed else above * (2 if over == "twice" else 1) for _ in range(asked)), check_front.ENDED
    monkeypatch.setattr(check_front.time, "sleep", slept.append)
    front = Pretending()
    monkeypatch.setattr(front, "send", send)
    assert [holds for _, holds, _ in check_front.limit(front)] == good and slept == [check_front.PAUSE, 21]
    assert check_front.WITHIN < check_front.PAUSE * 60 < check_front.EACH  # so many the pause gives back


@pytest.mark.parametrize("answer", [b"HTTP/1.1 400 Bad Request\r\nServer: nginx\r\n\r\nthe page", b"<html>a page without a status", b""])
def test_the_check_reads_a_real_plain_socket(monkeypatch, answer):
    with socket.create_server(("127.0.0.1", 0)) as door:
        def serve():
            for _ in range(2):
                line = door.accept()[0]
                line.recv(65536)
                line.sendall(answer)
                line.close()
        ending = threading.Thread(target=serve)
        ending.start()
        front = check_front.Front("https://demo.example.com")
        monkeypatch.setattr(front, "line", lambda port: socket.create_connection(door.getsockname(), 5))
        assert front.send(b"GET /\r\n\r\n", plain=True) == (answer, check_front.ENDED)
        assert front.ask(plain=True)[::2] == ((400, b"the page") if answer.startswith(b"HTTP") else (0, b""))
        ending.join()


@pytest.fixture
def anybody(monkeypatch):
    """A program on this machine stands at the address that is checked, on every port and without https. `says` takes a request and gives the answer; None keeps the line
    open without a word. It gives back all that was sent there."""
    doors = []

    def stand(says):
        door, came = socket.create_server(("127.0.0.1", 0), backlog=400), []
        doors.append(door)

        def serve():
            held = []
            while True:
                try:
                    line = door.accept()[0]
                except OSError:
                    return
                came.append(line.recv(65536))
                if (answer := says(came[-1])) is None:
                    held.append(line)
                    continue
                with contextlib.suppress(OSError):  # whoever only looks whether the port is open is gone by now
                    line.sendall(answer)
                line.close()
        threading.Thread(target=serve, daemon=True).start()
        send = check_front.Front.send
        monkeypatch.setattr(check_front.Front, "line", lambda self, port, timeout=0: socket.create_connection(door.getsockname(), 0.2))
        monkeypatch.setattr(check_front.Front, "send", lambda self, said, called="", port=443, plain=False: send(self, said, called, port, True))
        monkeypatch.setattr(check_front.time, "sleep", lambda _: None)
        return came
    yield stand
    for door in doors:
        with contextlib.suppress(OSError):  # a Mac says that nobody is connected; there close() alone ends the thread
            door.shutdown(socket.SHUT_RDWR)  # on Linux a thread that waits in accept() stays there after close()
        door.close()


def test_a_line_that_stays_open_is_not_a_closed_one(anybody):
    anybody(lambda said: None)
    front = check_front.Front("https://demo.example.com")
    for part, name in ((check_front.door, "another name gets no answer"), (check_front.refuse, "names another site")):
        (holds, seen), = [(holds, str(seen)) for what, holds, seen in part(front) if name in what]
        assert not holds and "still open" in seen
    anybody(lambda said: b"")
    assert [holds for what, holds, _ in check_front.refuse(front) if "names another site" in what] == [True]


def test_a_port_that_is_shut_is_no_limit(monkeypatch):
    with socket.create_server(("127.0.0.1", 0)) as door:
        nobody = door.getsockname()
    monkeypatch.setattr(check_front.time, "sleep", lambda _: None)
    front = check_front.Front("https://demo.example.com")
    monkeypatch.setattr(front, "line", lambda port, timeout=20: socket.create_connection(nobody, 1))
    *_, (_, holds, seen) = check_front.limit(front)
    assert not holds and "no connection" in str(seen)
    assert front.send(b"GET / HTTP/1.1\r\n\r\n", port=80) == (b"", "no connection")


OK = b"HTTP/1.1 200 OK\r\n\r\n"


@pytest.mark.parametrize("healthz, page, ours", [(b'{"ok": true}', b"<title>Seshna</title>", True), (b"hello", b"hello", False), (b'{"ok": true}', b"<title>Another</title>", False),
                                                 (b"hello", b"<title>Seshna</title>", False)])
def test_no_load_goes_to_an_address_that_is_not_the_demo(anybody, healthz, page, ours):
    came, said = anybody(lambda said: OK + (healthz if b"/healthz" in said else page)), []
    load = [check_front.pretend, check_front.share, check_front.limit]
    parts = check_front.check.__defaults__[1]
    if ours:  # the load itself is not sent here
        ran = []
        parts = [(lambda front, part=part: ran.append(part) or iter(())) if part in load else part for part in parts]
    assert not check_front.check("https://demo.example.com", said.append, parts)
    if ours:
        assert ran == load and not any("STOP" in x for x in said)
    else:
        assert len(came) < 45 and not any(b"on purpose" in x for x in came) and max(x.count(b"GET ") for x in came) == 1
        assert said[-2].startswith("STOP: ") and said[-1].startswith("FAIL")


@pytest.mark.parametrize("named, packed", [("tip", True), ("before", False), ("short", False), ("bare", False)])
def test_the_package_is_made_from_the_named_commit_only(tmp_path, named, packed):
    """The lines of B6 on a small repo: only the newest commit of the demo branch, named in full, and only with this folder in it."""
    away, here, home = (tmp_path / x for x in ("away", "here", "home"))
    (home / "Desktop").mkdir(parents=True)
    old = home / "Desktop/demo-src.tgz"
    old.write_text("the package of last time")
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "HOME": str(home), "GIT_CONFIG_NOSYSTEM": "1", **{f"GIT_{w}_{x}": "a@example.com" for w in ("AUTHOR", "COMMITTER") for x in ("NAME", "EMAIL")}}
    (tmp_path / "shasum").write_text("#!/bin/sh\necho sum\n")
    (tmp_path / "shasum").chmod(0o755)
    git = lambda *words: subprocess.run(["git", "-C", str(away), *words], env=env, check=True, capture_output=True, text=True).stdout.strip()
    away.mkdir()
    git("init", "-q", "-b", "web-062-online-service")
    for folder in ("contracts", "services/studio" if named == "bare" else "services/studio/host", "components/compliance", "docs/brand", "web"):
        (away / folder).mkdir(parents=True)
        (away / folder / "install.sh").write_text("x")
    git("add", "."), git("commit", "-qm", "one")
    before = git("rev-parse", "HEAD")
    git("commit", "-qm", "two", "--allow-empty")
    tip = git("rev-parse", "HEAD")
    subprocess.run(["git", "clone", "-q", str(away), str(here)], env=env, check=True)
    block = re.search(r"```bash\n(COMMIT=.*?)```", read("RUNBOOK.md"), re.S)[1]
    ran = subprocess.run(["bash"], input=block.replace("FULL_NAMED_COMMIT", {"before": before, "short": tip[:12]}.get(named, tip)), cwd=here, env=env, capture_output=True, text=True)
    assert old.exists() is packed and ("PACKED: the named commit" in ran.stdout, "STOP: " in ran.stdout) == (packed, not packed), ran.stderr


def test_the_build_at_google_uses_the_builder_that_reads_the_ignore_file():
    """The plain `build` of Google's Docker 20.10.24 reads the order of the lines in Dockerfile.dockerignore differently, and the Dockerfile stops it."""
    steps = re.search(r"^steps:\n.*?^END$", read("RUNBOOK.md"), re.M | re.S)[0]
    args = re.findall(r"^  args: \[(.*)\]$", steps, re.M)
    assert [re.findall(r"'([^']*)'", x) for x in args] == [["buildx", "version"], ["buildx", "build", "--load", "-f", "services/studio/Dockerfile", "-t", "$IMAGE", "."]]
    assert "images: ['$IMAGE']" in steps


# ----- the check of the way out, which runs inside the container ------------------------------------------------------
RIGHT = ["refused", "refused", "refused", "cut off", "not found", "refused", "open", "open"]


@pytest.mark.parametrize("wrong", [None, *range(len(RIGHT))])
def test_the_check_of_the_way_out_wants_every_door_as_it_must_be(monkeypatch, wrong):
    answers = iter(RIGHT if wrong is None else [*RIGHT[:wrong], "refused" if RIGHT[wrong] == "open" else "open", *RIGHT[wrong + 1:]])
    asked = []
    monkeypatch.setattr(check_way_out, "reach", lambda *where: (asked.append(where), next(answers))[1])
    monkeypatch.setenv("DEMO_ALERT_URL", "https://alert.example.com/secret-part")
    said = []
    assert check_way_out.check(said.append) is (wrong is None)
    ai = demo_ai.PROVIDER.removeprefix("https://")
    closed = [("169.254.169.254", 80), ("1.1.1.1", 80), ("1.1.1.1", 53), ("1.1.1.1", 443, "one.one.one.one"), ("example.com", 80), ("172.30.0.1", 22)]
    assert asked == [*closed, *[(x, 443, x, True) for x in (ai, "alert.example.com")]] and not any("secret-part" in x for x in said)


def test_what_comes_of_a_connection():
    with socket.create_server(("127.0.0.1", 0)) as door:
        port = door.getsockname()[1]
        assert check_way_out.reach("127.0.0.1", port) == "open"
        door.accept()[0].close()

        def hang_up():
            line = door.accept()[0]
            line.recv(1)
            line.close()
        ending = threading.Thread(target=hang_up)
        ending.start()
        assert check_way_out.reach("127.0.0.1", port, "one.example") == "cut off"
        ending.join()
    assert check_way_out.reach("127.0.0.1", port) == "refused" and check_way_out.reach("nowhere.invalid", 80) == "not found"
