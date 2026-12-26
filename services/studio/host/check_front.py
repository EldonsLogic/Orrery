"""Checks the front door of the judges' demo from outside (WEB-062, ADR-0141 item 8), beside check_proxy.py, which checks slow visitors:

    python3 services/studio/host/check_front.py https://demo.example.com

Only the demo's own name gets an answer, and only over https. The service has no way in of its own. A request that is too large or broken is refused, on
the demo's own page, or without a word when it does not name the demo. A visitor cannot pretend to come from another address, also with a list of them or two headers. One address holds at most 240
connections, with 40 requests under way that send something, and sends 1,200 requests at once and 60 a second after that. It types 13 wrong passcodes, so nobody on this network may mistype one for 15 minutes afterwards; the right
passcode still works. A restart of the demo clears the count. All that puts a load on the server comes last, and only when the address has shown that our demo is there.

    python3 services/studio/host/check_front.py https://demo.example.com closed

checks instead that a closed demo (demo-watch close) says so, also to a request that is refused.
Standard library only; it changes nothing."""
from __future__ import annotations

import re
import socket
import ssl
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

ONCE = ("strict-transport-security", "content-security-policy", "x-frame-options", "x-content-type-options")  # the service sends them, the front door adds none
MOST_BYTES = 300 * 1024  # client_max_body_size in nginx.conf
MOST_LINES, TRIED = 240, 300  # connections of one address: allowed by demo-firewall, and opened here
MOST_AT_ONCE = 200  # requests of one address under way, allowed by nginx.conf; only try_parts.py can hold so many
MOST_SENDING, BEGUN = 40, 60  # those of them that announce a body: allowed by nginx.conf, and begun here
PAUSE, WITHIN = 3, 100  # after so many seconds nginx.conf lets 180 more through, so this many over http must all be answered
CONNECTIONS, EACH = 4, 500  # so many requests for the refused page in one go: more than the 1,200 that nginx.conf lets through at once
ENDED, OPEN, NO_LINE = 0, "still open, the server did not end the connection", "no connection"  # what became of a connection
REFUSED = b'<p lang="en">The demo cannot take this request.'
BUSY = b'<p lang="en">The demo is busy.'
CLOSED = b'<p lang="en">This demo is closed for now.'
WRONG = b'{"passcode": "a wrong one, on purpose"}'
INVENTED = ("x-forwarded-for: 198.51.100.77, 198.51.100.78", "X-Forwarded-For: 198.51.100.77\r\nX-Forwarded-For: 198.51.100.78")  # check_proxy.py tries one address at a time


class Front:
    def __init__(self, url: str, source: str = ""):
        u = urlsplit(url)
        if u.scheme != "https" or not u.hostname or u.port or u.path.strip("/") or u.query:
            raise ValueError("give the address judges open, for example https://demo.example.com")
        self.host, self.source = u.hostname, (source, 0) if source else None

    def line(self, port: int, timeout: float = 20):
        return socket.create_connection((self.host, port), timeout, self.source)

    def ask(self, first: str = "GET /healthz", more: str = "", body: bytes = b"", host: str = "", called: str = "", port: int = 443, plain: bool = False) -> tuple:
        """(status, headers in small letters, body) of one request. Without an answer the status is what became of the connection: 0 when the server ended it.
        `called`: the name in the TLS handshake. `plain`: http, also on the port for https."""
        raw, end = self.send(f"{first} HTTP/1.1\r\nHost: {host or self.host}\r\nConnection: close\r\n{more}\r\n".encode() + body, called, port, plain)
        head, _, rest = raw.partition(b"\r\n\r\n")
        status = re.match(rb"HTTP/1\.[01] (\d{3})", head)
        return int(status[1]) if status else end, [x.partition(":")[::2] for x in head.decode("latin-1").lower().split("\r\n")[1:]], rest

    def send(self, said: bytes, called: str = "", port: int = 443, plain: bool = False) -> tuple:
        """(all that comes back on one connection, exactly as it came; what became of the connection)."""
        raw, end = b"", NO_LINE
        try:
            with self.line(port) as s:
                end = OPEN
                if port == 443 and not plain:
                    trust = ssl.create_default_context()
                    if called:  # not our name: nobody has a certificate for it, and only the server may be the one that refuses
                        trust.check_hostname, trust.verify_mode = False, ssl.CERT_NONE
                    s = trust.wrap_socket(s, server_hostname=called or self.host)
                with s:
                    s.sendall(said)
                    while part := s.recv(65536):
                        raw += part
                end = ENDED
        except ssl.SSLCertVerificationError:  # told as it is, and the check ends
            raise
        except OSError as exc:  # refused, cut off or silent: judged by what arrived
            if end == OPEN and isinstance(exc, (ConnectionError, ssl.SSLError)):
                end = ENDED
        return raw, end

    def try_passcode(self, more: str = "") -> int:
        return self.ask("POST /v1/demo/sign-in", f"Origin: https://{self.host}\r\nContent-Type: application/json\r\nContent-Length: {len(WRONG)}\r\n"
                        + (more + "\r\n" if more else ""), WRONG)[0]

    def hold(self, count: int) -> list:
        """As many of `count` connections as the server takes, still open."""
        def one(_):
            try:
                return self.line(443, 5)
            except OSError:
                return None
        with ThreadPoolExecutor(50) as pool:
            return [s for s in pool.map(one, range(count)) if s]

    def begin(self, count: int) -> tuple:
        """(how many of `count` requests are under way, how many were refused at once). Each says that 900 bytes will come and sends one."""
        def one(_):
            try:
                s = ssl.create_default_context().wrap_socket(self.line(443), server_hostname=self.host)
                s.sendall(f"POST /v1/demo/sign-in HTTP/1.1\r\nHost: {self.host}\r\nContent-Length: 900\r\n\r\nx".encode())
                return s
            except OSError:
                return None
        with ThreadPoolExecutor(50) as pool:
            lines = [s for s in pool.map(one, range(count)) if s]
        time.sleep(2)
        waiting = refused = 0
        for s in lines:
            s.settimeout(0.02)
            try:
                refused += b" 429 " in s.recv(200)
            except socket.timeout:  # no answer yet: it waits for the rest
                waiting += 1
            except OSError:
                pass
            s.close()
        return waiting, refused


def door(front: Front):
    """(what is checked, whether it holds, what was seen) for each check."""
    status, _, body = front.ask()
    yield "the demo answers over https", status == 200 and b'"ok": true' in body, status
    status, headers, _ = front.ask("GET /demo/")
    counts = [sum(name == x for name, _ in headers) for x in ONCE]
    yield "the sign-in page opens, and each of its four protecting headers comes once", status == 200 and counts == [1] * 4, f"{status}, {counts}"
    status, headers, _ = front.ask("GET /demo/?a=1", port=80)
    where = [value.strip() for name, value in headers if name == "location"]
    yield "http is sent on to https", status == 301 and where == [f"https://{front.host}/demo/?a=1"], f"{status} {where}"
    called = [value.strip() for name, value in headers if name == "server"]
    yield "the front door does not say which version it is", called == ["nginx"], called
    seen = [front.ask(called="other.example")[0], front.ask(host="other.example")[0], front.ask(host="other.example", port=80)[0]]
    yield "another name gets no answer: in the handshake, behind our own handshake, over http", seen == [0, 0, 0], seen
    try:
        front.line(8080, 5).close()
        shut = False
    except OSError:
        shut = True
    yield "the service has no way in of its own (port 8080)", shut, "closed" if shut else "OPEN"


def broken(front: Front) -> list:
    """The answers to requests that the front door does not take, each to the demo's own name."""
    return [front.ask("POST /v1/demo/sign-in", f"Content-Length: {MOST_BYTES + 1}\r\n"), front.ask("POST /demo/", "Content-Length: 1025\r\n"),
            front.ask("GET /demo/", host="no/name"),  # over a handshake with the right name
            front.ask("GET"), front.ask("GET /" + "a" * 10_000), front.ask("TRACE /demo/"), front.ask("GET /demo/", "Transfer-Encoding: unknown\r\n"),
            front.ask("GET /demo/ HTTP/2.0"), front.ask("GET /refused"), front.ask("GET /demo/", plain=True), front.ask("GET /demo/", f"X-Long: {'a' * 10_000}\r\n")]


OVER_HTTPS = [1] * 9 + [0, 1]  # which of the answers to `broken` come over https: all but the one to http on the port for https


def own_page(answers: list, words: bytes) -> list:
    """For each answer: is it the demo's own page with these words, in both languages?"""
    return [words in body and b'<p lang="ar" dir="rtl">' in body and b"nginx" not in body.lower() for _, _, body in answers]


def https_only(answers: list) -> list:
    """How often each answer tells the browser to come over https only: once, and never over http."""
    return [sum(name == ONCE[0] for name, _ in headers) for _, headers, _ in answers]


def refuse(front: Front):
    said = broken(front)
    seen = [status for status, _, _ in said]
    yield ("a request that is too large is refused, one to the pages already above 1 KB, and so is one that is broken, too long, of an unknown kind, or http "
           "on the port for https"), seen == [413, 413, 400, 400, 414, 405, 501, 505, 404, 400, 400], seen
    own, told = own_page(said, REFUSED), https_only(said)
    yield "and each time the demo's own page says so, in both languages, and over https that the browser comes over https only", all(own) and told == OVER_HTTPS, f"{own}, {told}"
    said = [front.ask("POST /", f"Content-Length: {MOST_BYTES + 1}\r\n", port=80), front.ask("GET /.well-known/acme-challenge/none", port=80), front.ask("TRACE /", port=80),
            front.ask("GET /", "Transfer-Encoding: unknown\r\n", port=80), front.ask("GET /", f"X-Long: {'a' * 10_000}\r\n", port=80)]
    seen, own, told = [status for status, _, _ in said], own_page(said, REFUSED), https_only(said)
    yield "over http the same page", seen == [413, 404, 405, 501, 400] and all(own) and not any(told), f"{seen}, {own}, {told}"
    # Not one byte: an answer to the oldest kind of request (without HTTP/1.1) would be a page without a status.
    other, long = b"Host: other.example\r\n", b"GET /" + b"a" * 10_000 + b" HTTP/1.1\r\n"
    seen = [front.send(said + b"\r\n", port=port, plain=True) for port in (443, 80)
            for said in (b"GET /demo/ HTTP/1.1\r\n" + other, b"GET /demo/\r\n", long, b"GET HTTP/1.1\r\n", b"GET /demo/ HTTP/1.1\r\nTransfer-Encoding: unknown\r\n" + other)]
    seen.append(front.send(b"GET /demo/ HTTP/1.1\r\n" + other + b"Transfer-Encoding: unknown\r\n\r\n"))  # behind our own handshake
    seen = [end or len(raw) for raw, end in seen]
    yield "a refused request that names another site, or none that can be read, gets no answer, and the connection ends", not any(seen), f"{seen} bytes"


def closed(front: Front):
    said = [front.ask("GET /demo/"), *broken(front)]
    seen, own, told = [status for status, _, _ in said], own_page(said, CLOSED), https_only(said)
    yield ("a closed demo says that it is closed, also to a request that is refused, and over https that the browser comes over https only",
           seen == [503] * len(said) and all(own) and told == [1, *OVER_HTTPS], f"{seen}, {own}, {told}")


def ours(front: Front):
    """What comes after this puts a load on the server, and a mistyped address may be somebody else's."""
    (alive, _, said), (there, _, page) = front.ask(), front.ask("GET /demo/")
    yield "our demo is at this address", alive == there == 200 and b'"ok": true' in said and b"<title>Seshna</title>" in page, f"{alive}, {there}"


def pretend(front: Front):
    seen = [front.try_passcode() for _ in range(11)]
    yield "wrong passcodes of one address are counted, the eleventh has to wait", seen[-1] == 429 and set(seen) <= {403, 429}, seen
    seen = [front.try_passcode(more) for more in INVENTED]
    yield "an invented address changes nothing", seen == [429] * len(INVENTED), seen


def share(front: Front):
    held = front.hold(TRIED)
    for s in held:
        s.close()
    yield f"one address holds at most {MOST_LINES} connections", MOST_LINES - 60 <= len(held) <= MOST_LINES, f"{len(held)} of {TRIED}"
    time.sleep(2)  # until the server knows that these are gone
    waiting, refused = front.begin(BEGUN)
    yield f"and has at most {MOST_SENDING} requests under way that send something", MOST_SENDING - 5 <= waiting <= MOST_SENDING and refused, f"{waiting} of {BEGUN}, {refused} refused"


def limit(front: Front):
    def many(port: int, path: str, count: int) -> tuple:
        one = f"GET {path} HTTP/1.1\r\nHost: {front.host}\r\n".encode()
        return front.send((one + b"\r\n") * (count - 1) + one + b"Connection: close\r\n\r\n", port=port)
    with ThreadPoolExecutor(CONNECTIONS) as pool:
        raw = b"".join(raw for raw, _ in pool.map(lambda _: many(443, "/refused", EACH), range(CONNECTIONS)))
    said = [len(re.findall(rb"HTTP/1\.1 %s " % code, raw)) for code in (b"404", b"429", rb"\d{3}")]
    pages = [raw.count(REFUSED), raw.count(BUSY), raw.count(b"<center>")]
    yield ("whoever asks for the refused page itself has the same limit: above it the page says that the demo is busy, and each request gets one answer",
           said[0] >= 900 and said[1] > 0 and said[2] == sum(said[:2]) == CONNECTIONS * EACH and pages == [*said[:2], 0], f"404, 429, all: {said}; pages: {pages}")
    time.sleep(PAUSE)  # both ports have one counter, and it is full now
    seen = []
    for count in (WITHIN, EACH):
        raw, end = many(80, "/.well-known/acme-challenge/none", count)
        seen.append([len(re.findall(rb"HTTP/1\.1 404 ", raw)), len(re.findall(rb"HTTP/1\.1 \d{3} ", raw)), raw.count(b"<center>"), end])
    # Only the first ones are all counted: when the server cuts a connection, answers that are still on their way may be lost.
    yield (f"over http {WITHIN} requests are answered, and when {EACH} more come at once the connection ends before the last one",
           seen[0] == [WITHIN, WITHIN, 0, ENDED] and seen[1][0] == seen[1][1] < EACH and seen[1][2:] == [0, ENDED], f"404, all, other pages, the end: {seen}")
    time.sleep(21)  # 1,200 requests at 60 a second: then this address is served again


def tell(checks, say=print) -> bool:
    good = True
    for name, holds, seen in checks:
        good = good and bool(holds)
        say(f"{'pass' if holds else 'FAIL'}  {name}: {seen}")
    return good


def check(url: str, say=print, parts=(door, refuse, ours, pretend, share, limit)) -> bool:
    front, good = Front(url), True
    for part in parts:  # all of them run, also after a failure of another one than `ours`
        holds = tell(part(front), say)
        good = good and holds
        if part is ours and not holds:
            say(f"STOP: {front.host} does not show our demo. Is the address right, and is the demo open? No passcode was tried there, and no crowd of requests was sent.")
            break
    say("PASS" if good else "FAIL: do not open the demo at this address.")
    return good


if __name__ == "__main__":
    if sys.argv[2:] not in ([], ["closed"]) or len(sys.argv) < 2:
        sys.exit("say it like this: python3 services/studio/host/check_front.py https://demo.example.com")
    try:
        sys.exit(0 if (check(sys.argv[1], parts=(closed,)) if sys.argv[2:] else check(sys.argv[1])) else 1)
    except ValueError as exc:
        sys.exit(str(exc))
