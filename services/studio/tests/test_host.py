"""WEB-062: checks of the files for the online demo's server (services/studio/host). No server, no Docker and no root here: the scripts run on stand-ins for the
programs they call. The real try, on Debian, is try_on_linux.sh."""
import json
import os
import re
import socket
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

from services.studio import _paths as P
from services.studio import online  # first: it puts the other services on the path
from services.studio import check_proxy, demo_ai, pace

STUDIO = P.REPO / "services" / "studio"
HOST = STUDIO / "host"
sys.path.insert(0, str(HOST))
import check_front  # noqa: E402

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
    assert f"--publish 127.0.0.1:{port}:{port} " in RUN and set(re.findall(r"proxy_pass (\S+);", FRONT)) == {f"http://127.0.0.1:{port}"}
    folder = re.search(r"DEMO_DB=(/\w+)/", DOCKERFILE)[1]
    assert f"--mount type=bind,src=/data,dst={folder} " in RUN and "RequiresMountsFor=/data" in UNIT
    stop, limit = re.search(r"docker stop -t (\d+) demo", UNIT)[1], re.search(r"TimeoutStopSec=(\d+)", UNIT)[1]
    assert 30 < int(stop) < int(limit)  # gunicorn gives running requests 30 seconds


def test_the_container_has_no_rights_and_writes_to_the_disk_and_memory_only():
    for flag in ("--read-only", "--cap-drop ALL", "--security-opt no-new-privileges", "--memory 2g", "--pids-limit 512", "--network demo-net", "--tmpfs /tmp", "--log-driver none"):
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
    assert not re.search(r"proxy_add_x_forwarded_for|real_ip|set_real_ip_from|underscores_in_headers|ignore_invalid_headers|proxy_protocol|http_x_", FRONT, re.I)
    assert "DEMO_IP_HEADER=X-Forwarded-For\\n" in read("install.sh")
    for block in re.findall(r"location [^{]*\{([^}]*)\}", FRONT):  # a header set in a block would replace all of those above it
        assert "proxy_set_header" not in block


def test_the_front_door_writes_down_no_visitor_and_no_word():
    assert re.findall(r"access_log\s+(\S+);", FRONT) == ["off"] and re.findall(r"error_log\s+(.*?);", FRONT) == ["/var/log/nginx/error.log emerg"]
    most, kept = (re.search(rf"{name}\s+(\w+);", FRONT)[1] for name in ("client_max_body_size", "client_body_buffer_size"))
    assert most == kept == "300k" and check_front.MOST_BYTES == 300 * 1024
    assert re.search(r"location /v1/ \{[^}]*proxy_max_temp_file_size 0;", FRONT)
    assert not re.search(r"-j (N?F?LOG)\b", read("demo-firewall"))


def test_the_front_door_takes_whole_requests_and_answers_to_one_name():
    assert all(f"{x} on;" in FRONT for x in ("proxy_request_buffering", "proxy_buffering", "ssl_reject_handshake"))
    servers = re.split(r"\n  server \{", FRONT)[1:]
    assert [("default_server" in s, "return 444;" in s, "server_name __HOST__;" in s) for s in servers] == [(True, True, False)] * 2 + [(False, False, True)] * 2
    assert online.MAX_BODY_BYTES < check_front.MOST_BYTES
    slow = {name: int(re.search(rf"{name} (\d+)s;", FRONT)[1]) for name in ("client_header_timeout", "client_body_timeout", "send_timeout", "proxy_read_timeout")}
    assert slow["client_header_timeout"] > check_proxy.HEADERS_OVER and slow["send_timeout"] > check_proxy.REPLY_AFTER
    assert slow["proxy_read_timeout"] > demo_ai.TIMEOUT_S + pace.LINE_SECONDS


# ----- the scripts, on stand-ins for the programs they call -----------------------------------------------------------
class Server:
    """A folder in the place of the server's own, and small programs that write down how they were called."""

    def __init__(self, root):
        self.root, self.bin, self.calls = root, root / "bin", root / "calls"
        for d in ("bin", "etc", "run", "data", "lib"):
            (root / d).mkdir()
        self.calls.write_text("")
        (root / "etc/settings").write_text("DEMO_ORIGIN=https://demo.example.com\nDEMO_END_DAY=9999-12-31\nDEMO_IP_HEADER=X-Forwarded-For\n")
        for name in ("docker", "iptables", "demo-firewall", "mountpoint"):
            self.program(name)
        # nft: loads what it is given, keeps the count in a file
        self.program("nft", f'''case "$*" in "-f -") cat > "{root}/rules"; sed -n 's/.* used \\([0-9]*\\) bytes.*/\\1/p' "{root}/rules" > "{root}/count" ;;
"list quota inet demo sent") [ -e "{root}/rules" ] ;; "reset quota inet demo sent") echo 0 > "{root}/count" ;;
"-j list quota inet demo sent") echo "{{\\"nftables\\": [{{\\"quota\\": {{\\"name\\": \\"sent\\", \\"bytes\\": 209715200000, \\"used\\": $(cat "{root}/count"), \\"inv\\": true}}}}]}}" ;; esac''')
        self.program("tc")
        self.program("ip", 'echo "default via 10.10.0.1 dev ens4 proto dhcp src 10.10.0.2 metric 100"')
        self.program("df", 'printf "Filesystem 1024-blocks Used Available Capacity Mounted\\n/dev/a 9 9 9 20%% /\\n"')
        self.program("gcloud", 'for x in "$@"; do case "$x" in --secret=*) echo "value of ${x#--secret=}" ;; esac; done')

    def program(self, name: str, does: str = "") -> None:
        file = self.bin / name
        file.write_text(f'#!/bin/sh\necho "{name} $*" >> "{self.calls}"\n{does}\n')
        file.chmod(0o755)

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
    for name in ("install.sh", "demo-firewall", "demo-prepare", "demo-watch"):
        assert subprocess.run(["sh", "-n", str(HOST / name)], capture_output=True).returncode == 0, name
        assert os.access(HOST / name, os.X_OK) and re.search(r"^set -eu$", read(name), re.M), name
    assert subprocess.run(["bash", "-n", str(HOST / "try_on_linux.sh")], capture_output=True).returncode == 0


def test_a_start_writes_all_settings_for_the_administrator_alone(server):
    assert server.run("demo-prepare").returncode == 0
    lines = dict(x.split("=", 1) for x in server.env.read_text().splitlines())
    assert lines == {"DEMO_ORIGIN": "https://demo.example.com", "DEMO_END_DAY": "9999-12-31", "DEMO_IP_HEADER": "X-Forwarded-For",
                     **{x: f"value of {x}" for x in ("DEMO_PASSCODE", "DEMO_SECRET", "DEMO_ALERT_URL", "ANTHROPIC_API_KEY")}}
    assert server.env.stat().st_mode & 0o777 == 0o600 and server.env.parent.stat().st_mode & 0o777 == 0o700
    order = [x.split()[0] for x in server.calls.read_text().splitlines()]
    assert order[:2] == ["mountpoint", "demo-firewall"] and server.called("docker") == ["docker rm -f demo"]
    assert not any("value of" in x for x in server.calls.read_text().splitlines())


@pytest.mark.parametrize("name, does", [("mountpoint", "exit 1"), ("demo-firewall", "exit 1"), ("gcloud", "exit 1"), ("gcloud", "")])
def test_no_start_without_the_disk_the_firewall_or_a_secret(server, name, does):
    server.program(name, does)
    assert server.run("demo-prepare").returncode != 0
    assert not server.env.exists() and not server.called("docker")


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
    assert len(added) == len(set(added)) == 4
    shut = [x for x in added if "-I DOCKER-USER " in x or "--uid-owner www-data" in x]
    assert len(shut) == 2 and all("-d 169.254." in x and x.endswith("-j REJECT --reject-with tcp-reset") for x in shut)
    assert sorted(re.findall(r"--connlimit-above (\d+) --connlimit-mask (\d+)", "\n".join(added))) == [("240", "32"), ("4000", "0")]


def watched(server) -> None:
    (server.root / "run/demo").mkdir()
    server.env.write_text("DEMO_PASSCODE=x\nDEMO_ALERT_URL=https://alert.example.com/secret-part\n")
    server.program("curl", f'cat >> "{server.root}/typed"')


def test_a_full_disk_sends_one_message_and_its_address_stands_in_no_command(server):
    watched(server)

    def full(percent):
        server.program("df", f'echo "Filesystem 1024-blocks Used Available Capacity Mounted"; echo "/dev/a 9 9 9 20% /"; echo "/dev/b 9 9 9 {percent}% /data"')
        assert server.run("demo-watch").returncode == 0
        return len(server.called("curl"))
    assert [full(80), full(81), full(95), full(40), full(90)] == [0, 1, 1, 1, 2]
    said = server.called("curl")[0]
    assert "secret-part" not in said and json.loads(re.search(r"-d (\{.*\})", said)[1]) == {"text": "Judge demo: a disk of the server is 81 % full. See the runbook, part D."}
    assert (server.root / "typed").read_text().splitlines()[0] == 'url = "https://alert.example.com/secret-part"'
    server.program("curl", "exit 22")  # the message did not arrive: it is tried again
    (server.root / "run/demo/told-disk").unlink()
    assert server.run("demo-watch").returncode != 0 and not (server.root / "run/demo/told-disk").exists()


def test_the_months_traffic_has_a_cap_that_a_restart_does_not_forget(server):
    now = (datetime.now(timezone.utc) - timedelta(hours=9)).strftime("%Y-%m")  # Google's month begins at midnight Pacific time, 7:00 or 8:00 UTC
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
        return int(state.read_text().split()[1]), closed.exists(), len(server.called("curl"))
    assert start(f"{now} 7000\n") == 7000 and server.called("nft").count("nft -f -") == 1
    assert start("2000-01 7000\n") == start("") == 0
    rules = (server.root / "rules").read_text()
    assert re.search(r'over 200000 mbytes used 0 bytes }.*hook output .*oifname != "lo" tcp sport { 80, 443 } quota name "sent" drop', rules, re.S)
    assert server.called("tc")[0] == "tc qdisc replace dev ens4 root tbf rate 100mbit burst 256kb latency 400ms"
    most = 200_000 * 1024 ** 2
    assert most < 200 * 1024 ** 3  # what the Standard tier gives free
    state.write_text(f"{now} 0\n")
    half, late = most // 2, most // 40 * 39
    assert [look(x) for x in (half - 1, half, half + 1, late - 1)] == [(half - 1, False, 0), (half, False, 1), (half + 1, False, 1), (late - 1, False, 1)]
    assert [look(x) for x in (late, most)] == [(late, True, 2), (most, True, 2)]
    said = [json.loads(re.search(r"-d (\{.*\})", x)[1])["text"] for x in server.called("curl")]
    assert "half of this month's traffic is used" in said[0] and "traffic is used up" in said[1]
    assert look(most, "open") == (0, False, 2)  # the administrator opens it
    assert look(late)[1:] == (True, 3)
    state.write_text(f"2000-01 {most}\n")
    assert look(most) == (0, False, 3)  # a new month
    server.program("nft", "exit 1")
    assert server.run("demo-watch").returncode != 0
    assert "ExecStartPre=/usr/sbin/nft list quota inet demo sent" in read("nginx-restart.conf")  # no front door that nobody counts


def test_a_used_up_month_closes_the_site_with_the_sentence_and_no_more():
    said = re.search(r"if \(-f /var/lib/demo/closed\) {\s+return 503 \"(.*?)\";\s+}", FRONT, re.S)[1].split("\\n")
    ended = json.loads((HOST.parent / "online_labels.json").read_text(encoding="utf-8"))["refused"]["ended"]
    assert said == ["This demo is closed for now. Write to hello@seshna.com.", "هذا العرض التجريبي مغلق الآن. راسلنا على hello@seshna.com.", ""]
    assert all(x.split(". ")[1] in ended[lang] for x, lang in zip(said, ("en", "ar")))  # the same address and words as on the day the demo ends
    assert "OnUnitActiveSec=1min" in read("demo-watch.timer")


@pytest.mark.parametrize("words", [(), ("https://demo.example.com", "2027-02-01", "x@sha256:" + "a" * 64), ("demo.example.com", "soon", "x@sha256:" + "a" * 64),
                                   ("demo.example.com", "2027-02-01", "x:latest"), ("demo.example.com", "2027-02-01", "x@sha256:abc")])
def test_install_refuses_wrong_words_before_it_changes_anything(server, words):
    server.program("id", "echo 0")
    ran = server.run("install.sh", *words)
    assert ran.returncode == 1 and ran.stderr.startswith("STOP: ") and "data disk" not in ran.stderr and len(server.calls.read_text().splitlines()) <= 1


def test_install_formats_only_an_empty_disk():
    text = code("install.sh")
    assert len(re.findall(r"mkfs", text)) == 1 and re.search(r"^  2\) mkfs\.ext4 -q -m 0 ", text, re.M)  # 2: blkid found nothing at all
    assert not re.search(r"mkfs[^\n]* -F|wipefs|--force", text)


def test_the_runbook_names_files_that_are_here_and_its_commands_can_be_read():
    text = read("RUNBOOK.md")
    table = [x for row in re.findall(r"^\| (`.*?) \|", text, re.M) for x in re.findall(r"`([^`]+)`", row)]
    here = {f.name for f in HOST.iterdir() if f.is_file()} - {"RUNBOOK.md", "try_on_linux.sh", "try_parts.py", "demo-firewall.service", "demo-watch.service", "demo-watch.timer"}
    assert set(table) == here
    blocks = re.findall(r"```bash\n(.*?)```", text, re.S)
    assert len(blocks) > 20
    for block in blocks:
        ran = subprocess.run(["bash", "-n"], input=block, capture_output=True, text=True)
        assert ran.returncode == 0 and not ran.stderr, block
    assert not re.search(r"AIza|sk-ant|hooks\.slack\.com/services/|@(gmail|seshna)", text)


# ----- the check of the front door ------------------------------------------------------------------------------------
def test_the_check_of_the_front_door_takes_https_addresses_only():
    for wrong in ("http://demo.example.com", "https://demo.example.com/chat", "demo.example.com", "https://demo.example.com:8443"):
        with pytest.raises(ValueError):
            check_front.Front(wrong)


class Pretending(check_front.Front):
    """A front door that behaves as told."""

    def __init__(self, **answers):
        super().__init__("https://demo.example.com")
        self.tries, self.told = 0, {"trusts": "", "holds": 240, **answers}

    def try_passcode(self, more=""):
        if self.told["trusts"] and self.told["trusts"] in more:
            return 403
        self.tries += 1
        return 403 if self.tries <= 10 else 429

    def hold(self, count):
        return [socket.socket() for _ in range(min(count, self.told["holds"]))]


@pytest.mark.parametrize("answers, good", [({}, True), ({"trusts": "X-Forwarded-For:"}, False), ({"holds": 300}, False), ({"holds": 3}, False)])
def test_the_check_fails_when_an_invented_address_counts_or_nothing_caps_connections(answers, good):
    front = Pretending(**answers)
    assert all([check_front.tell(part(front), lambda _: None) for part in (check_front.pretend, check_front.share)]) is good
