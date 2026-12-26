"""What try_on_linux.sh needs beside the server itself (WEB-062): two stand-ins for what lies outside it, a judge who comes back, and a crowd.

    try_parts.py google              answers at the metadata address as Google's own does, to whoever can reach it, and for the rest of the internet
    try_parts.py alerts FILE         takes the owner's messages over https and writes each one into FILE
    try_parts.py visit FILE          a judge goes the whole way and stays signed in; what they saw goes into FILE
    try_parts.py again FILE          the same judge comes back: still signed in, the plan approved, the company as it was?
    try_parts.py networks            check_proxy.py whole; the change to a second network and back, which it asks a person for, is made here
    try_parts.py crowd               one address asks and connects without end while another one is served; then the cap of all addresses
    try_parts.py streams             the same with many requests on each connection, as HTTP/2 allows, and what nginx needs for them
    try_parts.py places NUMBER       20 addresses hold 4,800 silent connections, and nginx has places for NUMBER: is another address served?
    try_parts.py forged NUMBER       asks for a connection from each of NUMBER addresses that nobody has, as somebody would who forges them
    try_parts.py forged 300 ADDRESS  asks 300 times in the name of this one address
    try_parts.py phone NUMBER        a judge with a plan looks at the code on the test phone NUMBER times
    try_parts.py data                how many bytes the answers with a judge's whole practice company have
    try_parts.py large               stands in the place of the service and answers with 3 MB, for a visitor who reads slowly

Made-up data only. Standard library only."""
from __future__ import annotations

import http.client
import json
import os
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_proxy  # noqa: E402
from load_check import Judge, Stopped  # noqa: E402

from check_front import MOST_AT_ONCE, MOST_SENDING, Front, tell  # noqa: E402

URL = f"https://{os.environ.get('TRY_HOST', 'demo.example.test')}"
NOISY, QUIET, OTHERS = "203.0.113.7", "203.0.113.8", [f"203.0.113.{n}" for n in range(20, 40)]
MANY = [f"203.0.113.{n}" for n in range(60, 136)]  # with one more they are enough to hold ALL_AT_ONCE, MOST_SENDING each
STREAMS, ALL_AT_ONCE, BODY = 16, 3000, 299_000  # requests on one connection, those of all addresses together (nginx.conf), and how large each one is
WORDS = "a word of a judge that belongs in no log"  # also in try_on_linux.sh, which looks for it


class Quiet(BaseHTTPRequestHandler):
    def answer(self, status: int, body: bytes = b"") -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class Google(Quiet):
    def do_GET(self):
        known = self.headers.get("Metadata-Flavor") == "Google"
        self.answer(200 if known else 403, b'{"access_token": "made up, opens nothing"}' if known else b"")


def alerts(file: str) -> None:
    class Phone(Quiet):
        def do_POST(self):
            said = self.rfile.read(int(self.headers["Content-Length"])).decode()
            with open(file, "a", encoding="utf-8") as f:
                f.write(json.dumps({"path": self.path, "said": json.loads(said)}) + "\n")
            self.answer(200)
    server = ThreadingHTTPServer(("", 443), Phone)
    tls = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    tls.load_cert_chain(os.environ["TRY_CERT"], os.environ["TRY_KEY"])
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    server.serve_forever()


def large() -> None:
    class Service(Quiet):
        def do_GET(self):
            self.answer(200, WORDS.encode() * 75_000)

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.answer(200)
    ThreadingHTTPServer(("127.0.0.1", 8080), Service).serve_forever()


def seen_by(judge: Judge) -> dict:
    """What must be the same after a restart."""
    company = judge.read("company", "/v1/demo/practice", 60)
    return {"said": judge.read("conversation", "/v1/demo/conversation")["turns"], "plan": judge.read("approval page", "/v1/discovery/review")["view"]["state"]["value"],
            "approved": company["approved"], "waiting": len(company["held"]), "digest": company["planDigest"]}


def visit(file: str) -> bool:
    judge = Judge(URL, os.environ["DEMO_PASSCODE"], [])
    for step in (judge.to_plan, judge.approve, judge.company):
        step()
    # 100 KB of words: more than nginx keeps in memory unless it is told to. The service refuses them as too long, and no file may hold them.
    status, _ = judge._once("POST", "/v1/agent/stream", {"threadId": judge.thread, "runId": "r", "messages": [{"id": "m", "role": "user", "content": WORDS * 2500}]})
    seen = seen_by(judge)
    Path(file).write_text(json.dumps({"cookie": judge.cookie, "seen": seen}), encoding="utf-8")
    print(f"approved: {seen['plan']}, {seen['approved']}; messages: {len(seen['said'])}; the message that is too long: {status}")
    return seen["plan"] == "approved" and len(seen["approved"]) == 1 and len(seen["said"]) > 2 and 400 <= status < 500


def phone(count: int) -> bool:
    judge = Judge(URL, os.environ["DEMO_PASSCODE"], [])
    judge.to_plan()
    for _ in range(count):
        judge.read("code", "/v1/demo/phone")
    return True


def data() -> bool:
    judge = Judge(URL, os.environ["DEMO_PASSCODE"], [])
    for step in (judge.to_plan, judge.approve, judge.company):
        step()
    print(sum(len(judge.ask(part, "GET", f"/v1/demo/{part}")) for part in ("practice", "records", "figures")))
    return True


def again(file: str) -> bool:
    kept = json.loads(Path(file).read_text(encoding="utf-8"))
    judge = Judge(URL, "not needed: the judge is signed in", [])
    judge.cookie = kept["cookie"]
    now = seen_by(judge)
    print("the same as before" if now == kept["seen"] else f"before {kept['seen']}\nnow    {now}")
    return now == kept["seen"]


def networks() -> bool:
    def change(words: str) -> None:
        address = QUIET if "second network" in words else NOISY
        print(f"{words} -> {address}")
        subprocess.run(["ip", "route", "replace", "203.0.113.0/24", "dev", "eth0", "src", address], check=True)
    check_proxy.on_enter, sys.stdin = change, SimpleNamespace(isatty=lambda: True)  # in the place of the person at the keyboard
    return check_proxy.main([URL, "--ip-header", "X-Forwarded-For"]) == 0  # the line of the runbook (C5)


def many(front: Front, count: int) -> list:
    """The answers to `count` requests, one after the other on one connection."""
    line, seen = http.client.HTTPSConnection(front.host, timeout=60, source_address=front.source), []
    for _ in range(count):
        line.request("GET", "/healthz")
        answer = line.getresponse()
        answer.read()
        seen.append(answer.status)
    line.close()
    return seen


def crowd() -> bool:
    noisy, quiet = Front(URL, NOISY), Front(URL, QUIET)

    def served() -> bool:
        start = time.monotonic()
        return quiet.ask()[0] == 200 and time.monotonic() - start < 2

    def checks():
        yield "wrong passcodes of another address are not counted for this one", quiet.try_passcode() == 403, "403 expected"
        with ThreadPoolExecutor(40) as pool:
            asked = [pool.submit(many, noisy, 75) for _ in range(40)]
            fine = [served() for _ in range(5)]
            answers = [status for x in asked for status in x.result()]
        counts = {status: answers.count(status) for status in sorted(set(answers))}
        yield "3,000 requests of one address in one go: some are refused, another address is served", counts.get(429, 0) > 0 and all(fine), f"{counts}, {fine}"
        held = noisy.hold(300)
        yield "one address holds all the connections it may, another one is served", 180 <= len(held) <= 240 and served(), len(held)
        for s in held:
            s.close()
        time.sleep(3)
        yield "when they are gone everybody is served", served(), "200 expected"
    return tell(checks())


class Http2:
    """One connection with many requests that never end: so much of HTTP/2 as that needs (RFC 9113; the names and values of a header are sent as they are)."""

    def __init__(self, front: Front):
        trust = ssl.create_default_context()
        trust.set_alpn_protocols(["h2"])
        self.host, self.raw, self.settings, self.refused, self.asked = front.host, b"", {}, 0, 0
        self.line = trust.wrap_socket(front.line(443), server_hostname=front.host)
        self.line.sendall(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n" + self.frame(4, 0, 0))

    @staticmethod
    def frame(kind: int, flags: int, stream: int, body: bytes = b"") -> bytes:
        return len(body).to_bytes(3, "big") + bytes((kind, flags)) + stream.to_bytes(4, "big") + body

    def begin(self, count: int, announced: bool = True) -> None:
        said = {":method": "POST", ":scheme": "https", ":path": "/v1/demo/sign-in", ":authority": self.host, **({"content-length": str(BODY)} if announced else {})}
        head = b"".join(b"\0" + bytes((len(k),)) + k.encode() + bytes((len(v),)) + v.encode() for k, v in said.items())
        self.line.sendall(b"".join(self.frame(1, 4, 2 * n + 1, head) for n in range(self.asked, self.asked + count)))
        self.asked += count

    def fill(self, size: int = BODY - 1) -> None:
        """All of each body but its last byte, in pieces of the size that HTTP/2 allows, once nginx has made room for it."""
        for at in range(0, size, 16_000):
            for n in range(self.asked):
                self.line.sendall(self.frame(0, 0, 2 * n + 1, b"x" * min(16_000, size - at)))

    def look(self, seconds: float = 0.05) -> None:
        """Counts what was refused: by an answer 429, or by RST_STREAM with 7, REFUSED_STREAM."""
        self.line.settimeout(seconds)
        try:
            while part := self.line.recv(65536):
                self.raw += part
        except OSError:
            pass
        self.line.settimeout(30)
        while len(self.raw) >= 9 and len(self.raw) >= 9 + (size := int.from_bytes(self.raw[:3], "big")):
            kind, body, self.raw = self.raw[3], self.raw[9:9 + size], self.raw[9 + size:]
            if kind == 4:
                self.settings.update({int.from_bytes(body[i:i + 2], "big"): int.from_bytes(body[i + 2:i + 6], "big") for i in range(0, size, 6)})
            self.refused += (kind == 1 and b"429" in body) or (kind == 3 and int.from_bytes(body, "big") == 7)


def memory() -> int:
    """What all of nginx holds, in MB."""
    return sum(map(int, subprocess.run(["ps", "-C", "nginx", "-o", "rss="], capture_output=True, text=True).stdout.split())) // 1024


def places(most: int) -> bool:
    trust, quiet = ssl.create_default_context(), Front(URL, QUIET)

    def silent(address: str):
        """A connection that is set up in full and then says nothing."""
        try:
            return trust.wrap_socket(Front(URL, address).line(443, 10), server_hostname=quiet.host)
        except OSError:
            return None

    def still_open(line) -> bool:
        line.setblocking(False)
        try:
            return line.recv(1) != b""
        except ssl.SSLWantReadError:
            return True
        except OSError:
            return False

    def checks():
        time.sleep(5)  # until the connections of the part before are gone
        before, start = memory(), time.monotonic()
        with ThreadPoolExecutor(40) as pool:
            held = [s for s in pool.map(silent, OTHERS * 240) if s]
        fine = [quiet.ask()[0] for _ in range(5)]
        kept = sum(map(still_open, held))
        yield f"4,800 silent connections of 20 addresses, places for {most:,}: another address is served", fine == [200] * 5 and len(held) > 4700, f"{fine}, {len(held)} were set up in {time.monotonic() - start:.0f} seconds; nginx waits 20 for the first request"
        yield "  nginx keeps as many of them as it has places for", kept > 4700 if most > 5000 else 1000 < kept < most, f"{kept} still open; nginx held {before} MB before, {memory()} MB now"
        for s in held:
            s.close()
    return tell(checks())


def forged(count: int, one: str = "") -> bool:
    """The addresses are of 198.18.0.0/15, which is kept for tests (RFC 2544), or all of them are `one`. The server's answers go nowhere."""
    def checksum(data: bytes) -> bytes:
        total = sum(struct.unpack(f"!{len(data) // 2}H", data))
        total = (total >> 16) + (total & 0xFFFF)
        return (~(total + (total >> 16)) & 0xFFFF).to_bytes(2, "big")

    host = Front(URL).host
    server = socket.inet_aton(socket.gethostbyname(host))
    with socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_RAW) as line:
        for n in range(count):
            source = socket.inet_aton(one) if one else (0xC6120001 + n).to_bytes(4, "big")
            asks = struct.pack("!HHLLBBHHH", 1024 + n % 60000, 443, n, 0, 5 << 4, 2, 64240, 0, 0)  # 2: SYN, the first of the three steps
            asks = asks[:16] + checksum(source + server + struct.pack("!HH", 6, len(asks)) + asks) + asks[18:]
            line.sendto(struct.pack("!BBHHHBBH4s4s", 0x45, 0, 40, 0, 0, 64, 6, 0, source, server) + asks, (host, 0))
    print(f"{count} requests for a connection, " + (f"all in the name of {one}" if one else "each from another forged address"))
    return True


def streams() -> bool:
    def under_way(addresses: list, lines: int, announced: bool = True) -> tuple:
        """(the connections, how many requests are under way on them, how many were refused)"""
        held = [Http2(Front(URL, address)) for address in addresses for _ in range(lines)]
        for x in held:
            x.begin(STREAMS, announced)
        time.sleep(1)
        for x in held:
            x.look(0.01)
        refused = sum(x.refused for x in held)
        return held, len(held) * STREAMS - refused, refused

    def served(address: str = QUIET) -> bool:
        start = time.monotonic()
        return Front(URL, address).ask()[0] == 200 and time.monotonic() - start < 2

    noisy = OTHERS[0]  # crowd() has used up what NOISY may ask for in a minute

    def checks():
        one = Http2(Front(URL, noisy))
        one.begin(40)
        one.look(1)
        yield f"one connection carries {STREAMS} requests at once, more are refused", one.settings.get(3) == STREAMS and one.refused == 40 - STREAMS, f"{one.settings}, {one.refused} of 40 refused"
        one.line.close()
        time.sleep(2)
        before = memory()
        held, waiting, refused = under_way([noisy], 3)
        yield f"one address has {MOST_SENDING} requests under way at most that send something, another one is served", waiting == MOST_SENDING and served(), f"{waiting} under way, {refused} refused"
        yield "  and it still gets pages itself", served(noisy), "200 expected"
        more = under_way(MANY, 3)  # quickly: nginx gives a request up after 30 seconds without a byte
        held, waiting, refused = held + more[0], waiting + more[1], refused + more[2]
        yield f"with {len(MANY)} more addresses {ALL_AT_ONCE} in all", waiting == ALL_AT_ONCE, f"{waiting} under way, {refused} refused"
        yield "  then nobody else is served, as the runbook says (D)", not served(), "429 expected"
        with ThreadPoolExecutor(40) as pool:
            list(pool.map(lambda x: x.fill(), held))
        time.sleep(2)
        yield "filled to the last byte but one they need less than 1,100 MB of nginx", memory() - before < 1100, f"{before} MB before, {memory()} MB now"
        for x in held:
            x.line.close()
        time.sleep(3)
        yield "when they are gone everybody is served", served() and served(noisy), "200 expected"
        held, waiting, refused = under_way([noisy], 15, announced=False)
        yield (f"of requests that do not announce what they send one address has {MOST_AT_ONCE} under way, gets no page itself, and another one is served",
               waiting == MOST_AT_ONCE and served() and not served(noisy), f"{waiting} under way, {refused} refused")
        for x in held:
            x.line.close()
        time.sleep(3)
        yield "  and when they are gone it gets pages again", served(noisy), "200 expected"
    return tell(checks())


if __name__ == "__main__":
    what, file = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""
    if what == "google":
        threading.Thread(target=ThreadingHTTPServer(("", 53), Google).serve_forever, daemon=True).start()  # so that an open door shows (check_way_out.py)
        ThreadingHTTPServer(("", 80), Google).serve_forever()
    elif what == "alerts":
        alerts(file)
    elif what == "large":
        large()
    else:
        try:
            sys.exit(0 if {"visit": lambda: visit(file), "again": lambda: again(file), "networks": networks, "crowd": crowd, "streams": streams,
                         "places": lambda: places(int(file)), "forged": lambda: forged(int(file), *sys.argv[3:]), "phone": lambda: phone(int(file)), "data": data}[what]() else 1)
        except Stopped as exc:
            sys.exit(f"STOPPED  {exc}")
