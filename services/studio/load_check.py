"""A load run of the online judge demo on its own host, before it opens (WEB-062, ADR-0141): ten judges behind one address do the whole
way at the same time, as their pages do it. Run it from a founder's computer against the public address:

    python3 services/studio/load_check.py https://demo.example.com

Each judge signs in, sends the example story, answers twice, reads and approves the plan, opens the practice company and its pages, asks,
and approves an invoice. Then all ten open their approval page at one moment and sign out, which deletes what they did. The run passes only
when every judge came to the end.

**It sends the story once per judge**, so with the real AI it costs money. It asks the service first which AI it has, and goes on
only with the stand-in (stand_in_ai.py; README, "The load run"), or when you say --real-ai.

It asks for the passcode and does not show it. A program gives it in a file that only its owner can open (--passcode-file) or in
DEMO_PASSCODE. In front of the command it would stay in the shell's history. It is never printed.
Standard library only; one connection per judge."""
from __future__ import annotations

import argparse
import getpass
import http.client
import json
import os
import random
import re
import statistics
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

STORY = json.loads((Path(__file__).resolve().parents[2] / "web/app/messages/en.json").read_text(encoding="utf-8"))["demo"]["chat"]["exampleText"]
# Seconds, the slowest that is good: a page; an approval, longer because ten who press together are heard one after the other (pace.Turns)
# and still half of the 20 seconds after which a page gives up; a look at a company; a reply in the chat.
PAGE, APPROVAL, COMPANY, MESSAGE = 2.0, 10.0, 20.0, 45.0
# A page asks a busy service again after these waits, or later when the answer says so (Retry-After), as web/app/src/demo/patient.ts does; then the
# judge reads "busy", and the run fails.
GAPS = (2, 3, 5, 8, 12)
MAKING = 180.0  # seconds: how long a page asks again while the answer says that this judge's own company is being made


class Stopped(Exception):
    """One judge could not go on; the message says where."""


class Judge:
    def __init__(self, url: str, passcode: str, seen: list, gaps=GAPS, address=()):
        u = urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname or u.path.strip("/") or u.query:
            raise ValueError("give the address judges open, for example https://demo.example.com")
        if u.scheme == "http" and u.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("use https: over http the passcode could be read on its way")
        kind = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
        self.line = kind(u.hostname, u.port or (443 if u.scheme == "https" else 80), timeout=120)
        if address and u.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("judges with addresses of their own are for a service on this machine: a proxy in front writes the real one")
        self.origin, self.cookie, self.thread, self.address = f"{u.scheme}://{u.netloc}", "", "t-1", dict(address)
        self.passcode, self.seen, self.gaps, self.at, self.later = passcode, seen, gaps, "before the first step", 0

    def _once(self, method: str, path: str, body) -> tuple:
        head = {"Cookie": self.cookie, "User-Agent": "demo-load-check", **self.address}
        if method == "POST":
            head.update({"Origin": self.origin, "Content-Type": "application/json"})
        try:
            self.line.request(method, path, None if body is None else json.dumps(body), head)
            r = self.line.getresponse()
            raw = r.read()
        except (OSError, http.client.HTTPException) as exc:
            self.line.close()  # the next request opens a new one
            return 0, type(exc).__name__.encode()
        if r.getheader("Set-Cookie"):
            self.cookie = r.getheader("Set-Cookie").split(";")[0]
        self.later = int(r.getheader("Retry-After") or 0)
        return r.status, raw

    def ask(self, step: str, method: str, path: str, body=None, good=PAGE) -> bytes:
        """One step as the page does it: a page that is only read asks a busy service again. What a judge pressed is pressed again after the same
        waits, which the page leaves to the judge. Kept: how long the judge waited in all."""
        self.at, start, tries, busy = step, time.monotonic(), 0, 0
        while True:
            status, raw = self._once(method, path, body)
            if status != 429 or b'"busy"' not in raw:
                break
            if json.loads(raw)["error"].get("making") and time.monotonic() - start < MAKING:
                gap = 1
            elif busy == len(self.gaps):
                break
            else:
                gap, busy = self.gaps[busy], busy + 1
            time.sleep(max(gap, self.later))
            tries += 1
        self.seen.append((step, status, tries, time.monotonic() - start, good))
        if status != 200:
            raise Stopped(f"{step}: {status or 'no answer'} {raw[:120].decode('utf-8', 'replace')}")
        return raw

    def read(self, step: str, path: str, good=PAGE) -> dict:
        return json.loads(self.ask(step, "GET", path, good=good))

    def say(self, step: str, text: str) -> str:
        raw = self.ask(step, "POST", "/v1/agent/stream", {"threadId": self.thread, "runId": "r", "messages": [{"id": "m", "role": "user", "content": text}]}, MESSAGE)
        shown = re.search(rb'"messageId": ?"([^"]+)"', raw)
        self.thread = shown[1].decode() if shown else self.thread  # as the chat page: the next message names this reply
        return "".join(json.loads(line[6:]).get("delta", "") for line in raw.decode("utf-8").splitlines() if line.startswith("data: "))

    def to_plan(self) -> None:
        self.ask("sign in", "POST", "/v1/demo/sign-in", {"passcode": self.passcode})
        self.ask("a page's file", "GET", "/demo/")
        self.say("story", STORY)
        self.say("answer", "yes")
        if "Your plan is ready" not in self.say("plan made", "usual settings"):
            raise Stopped("plan made: the chat did not reach a plan. Does the service talk to the stand-in for the AI?")
        self.read("plan page", "/v1/discovery/draft")

    def approve(self) -> None:
        view = self.read("approval page", "/v1/discovery/review")["view"]
        reason = next(d for d in view["decisions"] if d["key"] == "approve")["reasons"][0]["value"]
        self.ask("approve the plan", "POST", "/v1/discovery/decision", {
            "decision": "approve", "reason": reason, "note": "", "seenBlueprintDigest": view["blueprintDigest"], "seenQuoteDigest": view["quoteDigest"],
            "confirmations": [c["key"] for c in view["confirmations"]], "code": self.read("code", "/v1/demo/phone")["code"]}, APPROVAL)

    def company(self) -> None:
        first = self.read("company, first look", "/v1/demo/practice", COMPANY)
        for name, path in (("home and reports", "figures"), ("records", "records"), ("reminders", "reminders"), ("what the assistant may do", "tools")):
            self.read(name, f"/v1/demo/{path}")
        self.ask("a question", "POST", "/v1/demo/ask", {"question": "sales_month", "lang": "en"})
        self.ask("search", "POST", "/v1/demo/search", {"role": "owner", "text": "Distribution"})
        invoice = next(h["id"] for h in first["held"] if h["id"].startswith("INV"))
        self.ask("approve an invoice", "POST", "/v1/demo/practice/release", {"ids": [invoice], "planDigest": first["planDigest"]}, APPROVAL)
        self.read("company, again", "/v1/demo/practice", COMPANY)


def has_stand_in(url: str) -> bool:
    """The service's own word: its AI is the stand-in. Nothing is sent to an AI for it."""
    asks = Judge(url, "", [])
    try:
        status, raw = asks._once("GET", "/healthz", None)
    finally:
        asks.line.close()
    if status != 200 or not raw.startswith(b"{"):
        raise ValueError(f"the demo does not answer at this address ({status or 'no connection'})")
    return json.loads(raw).get("aiStandIn") is True


def run(url: str, passcode: str, judges: int = 10, pause: float = 2.0, gaps=GAPS, say=print, slow_is_fine: bool = False, real_ai: bool = False,
        ip_header: str = "", rooms: int = 1) -> bool:
    """`ip_header`: the judges sit in `rooms` rooms, each room behind an address of its own, made up here and written into this header."""
    everybody_at = [{ip_header: f"203.0.113.{n % rooms + 1}"} if ip_header else {} for n in range(judges)]
    seen, stopped, done = [], [], []
    everybody = [Judge(url, passcode, seen, gaps, at) for at in everybody_at]
    stand_in = has_stand_in(url)
    if not stand_in and not real_ai:
        say("FAIL: this service does not say that its AI is the stand-in, so the run would cost money. Nothing was sent. Set the stand-in "
            "(README, \"The load run\"), or say --real-ai.")
        return False
    together = threading.Barrier(judges)

    def way(n: int, judge: Judge) -> None:
        rest = random.Random(n)

        def ended(why: str) -> None:
            stopped.append(f"{why} (judge {n + 1})")
        try:
            for step in (judge.to_plan, judge.approve, judge.company):
                time.sleep(rest.uniform(0, pause))
                step()
            together.wait(300)
            judge.read("approval page, all at once", "/v1/discovery/review")
            judge.ask("sign out", "POST", "/v1/demo/sign-out", {})  # deletes the judge's company and answers
            done.append(n)
        except Stopped as exc:
            ended(str(exc))
        except threading.BrokenBarrierError:
            ended("approval page, all at once: waited for a judge who did not come")
        except Exception as exc:  # whatever it is, this judge did not come to the end
            ended(f"{judge.at}: the answer has another shape ({type(exc).__name__})")
        finally:
            if n not in done:
                together.abort()  # nobody waits for a judge who does not come
                if judge.cookie:
                    judge._once("POST", "/v1/demo/sign-out", {})
            judge.line.close()
    threads = [threading.Thread(target=way, args=x) for x in enumerate(everybody)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    slow = 0
    say(f"{judges} judges, {len(seen)} requests. Seconds a judge waited, repeats included:")
    for step in dict.fromkeys(s for s, *_ in seen):
        took = [x for x in seen if x[0] == step]
        late = sum(1 for x in took if x[3] > x[4])
        slow += late
        say(f"  {step:28} median {statistics.median(x[3] for x in took):5.1f}  worst {max(x[3] for x in took):5.1f}  asked again {sum(x[2] for x in took)}"
            + (f"  SLOW: {late} over {took[0][4]:g}" if late else ""))
    for why in stopped:
        say(f"  STOPPED  {why}")
    say(f"{len(done)} of {judges} judges came to the end.")
    say("The stand-in for the AI answered. Not shown by this run: the money limits. It counts one token per call, so ten judges never come near them." if stand_in
        else "The stand-in did not answer here: if the service has a key for the real AI, that one did, and the run cost money.")
    good = len(done) == judges and (slow_is_fine or not slow)
    say("FAIL: do not open the demo on this host as it is (README, \"The load run\")" if not good
        else f"PASS, but {slow} slow steps: fine only on a machine that is not the host" if slow else "PASS")
    return good


def the_passcode(kept: str) -> str:
    """From the file `kept`, from the environment, or typed by the person who runs this, without showing it."""
    if kept:
        with open(kept, encoding="utf-8") as f:
            if os.fstat(f.fileno()).st_mode & 0o077:
                raise ValueError("others can open the file with the passcode: chmod 600, then again")
            found = f.read().strip()
    else:
        found = os.environ.get("DEMO_PASSCODE", "") or (getpass.getpass("Passcode (it is not shown): ").strip() if sys.stdin.isatty() else "")
    if not found:
        raise ValueError("no passcode: type it when asked, or give a file of your own with --passcode-file")
    return found


def main(words=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url", help="the demo's public address, the same as DEMO_ORIGIN")
    ap.add_argument("--judges", type=int, default=10, help="at most 40: one address opens no more spaces a day")
    ap.add_argument("--passcode-file", default="", help="a file with the passcode that only you can open; without it you are asked")
    ap.add_argument("--real-ai", action="store_true", help="also run without the stand-in: ten stories then go to the real AI and cost money")
    ap.add_argument("--slow-is-fine", action="store_true", help="name slow steps without failing: for a shared test machine, never for the host")
    ap.add_argument("--ip-header", default="", help="the header named in DEMO_IP_HEADER, for a service on this machine without a proxy: the judges then have made-up addresses")
    ap.add_argument("--rooms", type=int, default=1, help="with --ip-header: from how many addresses the judges come, 1 for all in one room")
    args = ap.parse_args(words)
    if not 1 <= args.judges <= 40 or not 1 <= args.rooms <= args.judges:
        ap.error("between 1 and 40 judges, and no more rooms than judges")
    try:
        Judge(args.url, "", [], address={args.ip_header: ""} if args.ip_header else ())  # the address first: nobody types a passcode for one that is not taken
        return 0 if run(args.url, the_passcode(args.passcode_file), args.judges, slow_is_fine=args.slow_is_fine, real_ai=args.real_ai,
                        ip_header=args.ip_header, rooms=args.rooms) else 1
    except (ValueError, OSError) as exc:  # before anything is sent
        ap.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
