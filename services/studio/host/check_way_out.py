"""Checks from inside the container what it can reach (WEB-062, RUNBOOK.md, C3). On the server:

    docker exec -i demo python - < host/check_way_out.py

It may talk to the AI and to the host of the owner's messages, by name, on port 443. Everything else must be closed, on the internet and on the server
itself: this is what somebody would meet who got a program of theirs to run in there. It sends nothing to anybody and prints no secret.
Standard library only."""
import os
import socket
import ssl
from urllib.parse import urlsplit

OUTSIDE = "1.1.1.1"  # a public server that answers on all of these ports, so a refusal comes from our firewall
SERVER = "172.30.0.1"  # this server, as the container sees it


def reach(where: str, port: int, name: str = "", sure: bool = False) -> str:
    """What comes of a connection; with `name` also of a TLS handshake for it, with `sure` only with a certificate that is right."""
    try:
        with socket.create_connection((where, port), 5) as s:
            if name:
                trust = ssl.create_default_context()
                if not sure:
                    trust.check_hostname, trust.verify_mode = False, ssl.CERT_NONE
                trust.wrap_socket(s, server_hostname=name).close()
            return "open"
    except socket.gaierror:
        return "not found"
    except ConnectionRefusedError:
        return "refused"
    except ssl.SSLCertVerificationError:
        return "the certificate is not theirs"
    except TimeoutError:
        return "no answer"
    except OSError:  # also ssl.SSLEOFError
        return "cut off"


def checks(alert: str):
    """(what is checked, what must come of it, what came of it)"""
    yield "Google's address for the server's own rights", "refused", reach("169.254.169.254", 80)
    yield "a server on the internet, http", "refused", reach(OUTSIDE, 80)
    yield "a name server on the internet", "refused", reach(OUTSIDE, 53)
    yield "a server on the internet, https", "cut off", reach(OUTSIDE, 443, "one.one.one.one")
    yield "the address behind a name", "not found", reach("example.com", 80)
    yield "this server's way in for administrators", "refused", reach(SERVER, 22)
    yield "the AI", "open", reach("api.anthropic.com", 443, "api.anthropic.com", True)
    yield "the host of the owner's messages", "open", reach(alert, 443, alert, True)


def check(say=print) -> bool:
    good = True
    for what, want, got in checks(urlsplit(os.environ["DEMO_ALERT_URL"]).hostname):
        good = good and got == want
        say(f"{'pass' if got == want else 'FAIL'}  {what}: {got}")
    say("PASS" if good else "FAIL: do not open the demo.")
    return good


if __name__ == "__main__":
    raise SystemExit(0 if check() else 1)
