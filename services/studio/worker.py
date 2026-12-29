"""The server process of the online judge demo (WEB-062, ADR-0141): gunicorn's threaded worker with a time limit on each
step in which it waits for a visitor. Gunicorn has none for slow request headers, for a visitor who does not read the
reply, or for one who does not hang up. The body has its own limit in online.py.

These limits hold per connection. Connections beyond the 48 threads wait their turn and each may use its full limit, so one
burst, opened once, stops the service for about (connections / 48) x limit. Only a host proxy that takes in whole requests
and whole replies, and caps connections, prevents that (README, "A proxy in front is required")."""
from __future__ import annotations

import errno
import json
import socket
import sys
import threading
import time

from gunicorn.http import wsgi
from gunicorn.http.errors import ParseException
from gunicorn.workers.gthread import ThreadWorker

HEADER_SECONDS = 5  # the request line and headers
SEND_SECONDS = 30  # one read, or one write of the whole reply
TURN_SECONDS = 0.0001  # one thread calculates before another gets its turn; Python's own 5 ms make every short answer wait behind a few long ones
CLOSE_SECONDS = 2  # after the reply: the visitor's time to hang up


def cut(sock) -> None:
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass  # already closed


def _hang_up(sock) -> None:
    """Ends our side and waits briefly for theirs, so the reply is not lost. Gunicorn does this on its main thread, one
    connection after the other, where 16 visitors who stay connected stop the service for half a minute."""
    until = time.monotonic() + CLOSE_SECONDS
    try:
        sock.shutdown(socket.SHUT_WR)
        while (left := until - time.monotonic()) > 0:
            sock.settimeout(left)
            if not sock.recv(4096):
                break
    except OSError:
        pass  # gone, or still silent
    cut(sock)


class _Reply(wsgi.Response):
    """A reply that does not name the server program."""
    def default_headers(self):
        return [line for line in super().default_headers() if not line.startswith("Server:")]


class Worker(ThreadWorker):
    def init_process(self):
        sys.setswitchinterval(TURN_SECONDS)
        wsgi.Response = _Reply  # `wsgi.create` makes one for each request
        super().init_process()

    def handle(self, conn):
        conn.late = threading.Timer(HEADER_SECONDS, cut, (conn.sock,))
        conn.late.daemon = True
        conn.late.start()
        try:
            result = super().handle(conn)
        finally:
            conn.late.cancel()
        if result is False:  # answered, or cut off: this connection ends
            _hang_up(conn.sock)
        return result

    def handle_error(self, req, client, addr, exc):
        """What is no HTTP request, or a fault outside the app. Gunicorn would answer with a page that repeats what was sent, and
        write it and the address into the log."""
        self.log.warning("request_refused %s", type(exc).__name__)
        status, code = ("400 Bad Request", "invalid_request") if isinstance(exc, ParseException) else ("500 Internal Server Error", "internal_error")
        body = json.dumps({"error": {"code": code}})
        try:
            client.sendall((f"HTTP/1.1 {status}\r\nConnection: close\r\nContent-Type: application/json\r\nCache-Control: no-store\r\n"
                            f"Content-Length: {len(body)}\r\n\r\n{body}").encode("ascii"))
        except OSError:
            pass  # gone

    def handle_request(self, req, conn):
        conn.late.cancel()
        conn.sock.settimeout(SEND_SECONDS)
        try:
            return super().handle_request(req, conn)
        except TimeoutError:  # one line; gunicorn would log a full traceback for each such visitor
            self.log.warning("reply_not_read")
            return False
        except OSError as exc:
            if exc.errno in (errno.EPIPE, errno.ECONNRESET, errno.ENOTCONN):  # the visitor left: gunicorn says nothing
                raise
            self.log.warning("reply_not_sent %s", errno.errorcode.get(exc.errno, "?"))  # such as no network memory left (ENOBUFS)
            return False
