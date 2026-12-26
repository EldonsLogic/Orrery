"""Tells one founder, at most once a day per limit, that the online judge demo reached a daily or total limit (WEB-062).

One HTTPS POST with a JSON body {"text": "..."} to the address in DEMO_ALERT_URL, for example a chat app's incoming
webhook. The address is a secret: it comes from the host's secret store and is never logged. The message names the limit
and nothing about a judge. It is sent on its own thread, so neither a slow nor a broken webhook is felt on the screen."""
from __future__ import annotations

import json
import sqlite3
import threading
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from .server import StudioConfigError

TIMEOUT_S = 5
TRIES = 3  # a webhook that fails is tried again the next times a limit is met, at most this often in a day
TEXT = json.loads((Path(__file__).parent / "online_labels.json").read_text(encoding="utf-8"))["alert"]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # the message goes to the address the founder set, or nowhere


def webhook(url: str):
    """`send(text)` for this address. It raises unless the other side answered 2xx."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username is not None:
        raise StudioConfigError("DEMO_ALERT_URL must be an https address")
    opener = urllib.request.build_opener(_NoRedirect)

    def send(text: str) -> None:
        request = urllib.request.Request(url, data=json.dumps({"text": text}).encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json", "User-Agent": "demo-alert"})
        with opener.open(request, timeout=TIMEOUT_S) as r:
            if not 200 <= r.status < 300:
                raise OSError("webhook refused")
    return send


class Notifier:
    def __init__(self, store, send, log):
        self._store, self._send, self._log = store, send, log
        self._lock, self._on_its_way = threading.Lock(), set()
        self._store_told, self._store_tries = False, 0

    def limit(self, kind: str) -> None:
        """`kind` is a key of TEXT. Returns at once and never raises: the judge's request goes on either way."""
        try:
            if self._send is None:
                return
            with self._lock:  # two judges at the limit at once: one message
                if kind in self._on_its_way or not self._claim(kind):
                    return
                self._on_its_way.add(kind)
            threading.Thread(target=self._deliver, args=(kind,), daemon=True).start()
        except Exception as exc:
            self._log("alert_failed", limit=kind, type=type(exc).__name__)

    def _claim(self, kind: str) -> bool:
        """The store counts the tries of a day. When the store is what failed, it may not count either: then they are counted here, and one
        message goes out as long as this process runs."""
        try:
            return self._store.claim_alert(kind, TRIES)
        except sqlite3.Error:
            if kind != "store":
                raise
            self._store_tries += 1
            return not self._store_told and self._store_tries <= TRIES

    def _deliver(self, kind: str) -> None:
        try:
            self._send(TEXT[kind])
            self._log("alert_sent", limit=kind)
            if kind == "store":
                self._store_told = True
            self._store.alert_sent(kind)
        except Exception as exc:  # the type only: a message could hold the address
            self._log("alert_failed", limit=kind, type=type(exc).__name__)
        finally:
            with self._lock:
                self._on_its_way.discard(kind)
