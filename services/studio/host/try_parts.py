"""What try_on_linux.sh needs beside the server itself (WEB-062): two stand-ins for what lies outside it, a judge who comes back, and a crowd.

    try_parts.py google              answers at the metadata address as Google's own does, to whoever can reach it
    try_parts.py alerts FILE         takes the owner's messages over https and writes each one into FILE
    try_parts.py visit FILE          a judge goes the whole way and stays signed in; what they saw goes into FILE
    try_parts.py again FILE          the same judge comes back: still signed in, the plan approved, the company as it was?
    try_parts.py crowd               one address asks and connects without end while another one is served; then the cap of all addresses

Made-up data only. Standard library only."""
from __future__ import annotations

import http.client
import json
import os
import ssl
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from load_check import Judge, Stopped  # noqa: E402

from check_front import Front, tell  # noqa: E402

URL = f"https://{os.environ.get('TRY_HOST', 'demo.example.test')}"
NOISY, QUIET, OTHERS = "203.0.113.7", "203.0.113.8", [f"203.0.113.{n}" for n in range(20, 40)]
MOST_LINES = 4000  # of all addresses together (demo-firewall)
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


def again(file: str) -> bool:
    kept = json.loads(Path(file).read_text(encoding="utf-8"))
    judge = Judge(URL, "not needed: the judge is signed in", [])
    judge.cookie = kept["cookie"]
    now = seen_by(judge)
    print("the same as before" if now == kept["seen"] else f"before {kept['seen']}\nnow    {now}")
    return now == kept["seen"]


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
        for address in OTHERS:
            held += Front(URL, address).hold(240)
        yield f"20 more addresses, 240 connections each: {MOST_LINES} in all and no more", MOST_LINES - 100 <= len(held) <= MOST_LINES, len(held)
        for s in held:
            s.close()
        time.sleep(3)
        yield "when they are gone everybody is served", served(), "200 expected"
    return tell(checks())


if __name__ == "__main__":
    what, file = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""
    if what == "google":
        ThreadingHTTPServer(("169.254.169.254", 80), Google).serve_forever()
    elif what == "alerts":
        alerts(file)
    else:
        try:
            sys.exit(0 if {"visit": lambda: visit(file), "again": lambda: again(file), "crowd": crowd}[what]() else 1)
        except Stopped as exc:
            sys.exit(f"STOPPED  {exc}")
