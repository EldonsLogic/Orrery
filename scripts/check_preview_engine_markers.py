#!/usr/bin/env python3
"""QA-017: smoke check that a preview URL loads and shows no engine markers.

ADR-0016: nothing a customer can see says Frappe or ERPNext. ADR-0018: previews sit behind
Deployment Protection, so a bypass secret may be needed (env VERCEL_AUTOMATION_BYPASS_SECRET).

Checks the page: status 200, HTML, a non-empty title; then scans response headers, cookies,
the HTML (title, meta, inline code) and same-origin scripts, styles and manifests it links.
Same engine-name pattern as web/scripts/check-bundle-engine-gpl.mjs (QA-026).

INF-012 (was QA-037): the bypass secret is sent only over https to a host ending in
PREVIEW_SUFFIX. Redirects are never followed by urllib: same-origin ones (scheme, host and port
all equal) are followed by hand up to MAX_REDIRECTS, and a redirect to any other origin stops the
check with a failure, so the secret header never reaches another origin.

Usage: python3 scripts/check_preview_engine_markers.py URL [--bypass-env NAME] [--max-assets N]
Exit: 0 clean; 1 load failure, engine marker, refused redirect or a secret that may not be sent
to this URL; 2 preview is protected and no secret was given.
"""
import argparse
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

ENGINE = re.compile(r"(?<![a-z0-9])(?:frappe|erpnext|hrms|webshop)(?![a-z0-9])", re.I)
BYPASS_HEADER = "x-vercel-protection-bypass"
TIMEOUT = 20
PREVIEW_SUFFIX = ".vercel.app"
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
REDIRECTS = (301, 302, 303, 307, 308)
MAX_REDIRECTS = 5
MAX_BYTES = 5_000_000
_PLAIN_NETLOC = re.compile(r"^(?:[a-z0-9.-]+|\[::1\])(?::[0-9]{1,5})?$", re.I)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect, so a 3xx comes back as an HTTPError and nothing is re-sent."""

    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.assets, self.title, self._in_title = [], "", False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and a.get("src"):
            self.assets.append(a["src"])
        elif tag == "link" and a.get("href") and (a.get("rel") or "").lower() in ("stylesheet", "manifest", "modulepreload", "preload"):
            self.assets.append(a["href"])
        elif tag == "title":
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def scan_headers(headers):
    """headers: list of (name, value). Cookies are headers named set-cookie."""
    out = []
    for name, value in headers:
        where = "cookie" if name.lower() == "set-cookie" else "header"
        if ENGINE.search(name) or ENGINE.search(value):
            out.append(f"engine marker in {where} '{name}'")
    return out


def scan_text(text, where):
    return [f"engine marker in {where} (line {i})" for i, line in enumerate(text.split("\n"), 1) if ENGINE.search(line)]


def check_page(status, headers, body):
    """Pure check of one page response; returns a list of problems (empty means pass)."""
    problems = scan_headers(headers)
    ctype = next((v for k, v in headers if k.lower() == "content-type"), "")
    if status in REDIRECTS:
        problems.append(f"page redirected and was not followed: {_location(headers)!r} (HTTP {status})")
        return problems
    if status != 200:
        problems.append(f"page did not load: HTTP {status}")
        return problems
    if "html" not in ctype.lower():
        problems.append(f"page is not HTML: content-type '{ctype}'")
    parser = _Links()
    parser.feed(body)
    if not parser.title.strip():
        problems.append("page has no title")
    problems += scan_text(body, "HTML")
    return problems


def _location(headers):
    return next((v for k, v in headers if k.lower() == "location"), "")


def _origin(url):
    p = urllib.parse.urlsplit(url)
    try:
        port = p.port
    except ValueError:
        return None
    scheme = p.scheme.lower()
    return scheme, (p.hostname or ""), port or {"https": 443, "http": 80}.get(scheme)


def is_allowed_url(url):
    """https anywhere, or plain http only to an exact local host. The host part must be plain
    (letters, digits, dots, hyphens, optional port): no userinfo, escapes or backslashes that
    urllib and the resolver could read differently from urlsplit."""
    p = urllib.parse.urlsplit(url)
    if not _PLAIN_NETLOC.match(p.netloc) or not p.hostname or _origin(url) is None:
        return False
    return p.scheme == "https" or (p.scheme == "http" and p.hostname in LOCAL_HOSTS)


def may_send_secret(url):
    """The bypass secret goes only over https to a host ending in PREVIEW_SUFFIX (or over http to
    an exact local host, for local runs and tests)."""
    if not is_allowed_url(url):
        return False
    p = urllib.parse.urlsplit(url)
    host = p.hostname.rstrip(".")
    if p.scheme == "http":
        return True  # is_allowed_url admits http only for LOCAL_HOSTS
    return host.endswith(PREVIEW_SUFFIX) and len(host) > len(PREVIEW_SUFFIX)


def _fetch_once(url, bypass):
    """One request, no redirects. A URL that is not allowed is never requested (HTTP 0)."""
    if not is_allowed_url(url):
        return 0, [], ""
    req = urllib.request.Request(url, headers={"User-Agent": "seshna-preview-smoke/1"})
    if bypass and may_send_secret(url):
        req.add_header(BYPASS_HEADER, bypass)
    try:
        with _OPENER.open(req, timeout=TIMEOUT) as r:
            return r.status, r.getheaders(), r.read(MAX_BYTES).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, list(e.headers.items()), e.read(MAX_BYTES).decode("utf-8", "replace")


def fetch(url, bypass=None):
    """Fetch url; follow only same-origin redirects. Any other redirect is returned unfollowed,
    so the caller fails closed and the secret is never sent to another origin."""
    start = _origin(url)
    for _ in range(MAX_REDIRECTS + 1):
        status, headers, body = _fetch_once(url, bypass)
        if status not in REDIRECTS:
            return status, headers, body
        nxt = urllib.parse.urljoin(url, _location(headers))
        if not _location(headers) or _origin(nxt) != start:
            return status, headers, body
        url = nxt
    return status, headers, body


def run(url, bypass=None, max_assets=40, fetcher=fetch):
    status, headers, body = fetcher(url, bypass)
    if status in (401, 403) and not bypass:
        # Still report engine markers in the protection page's own headers.
        return 2, scan_headers(headers) + [f"preview is protected (HTTP {status}); set a bypass secret"]
    problems = check_page(status, headers, body)
    if status == 200:
        parser = _Links()
        parser.feed(body)
        seen = 0
        for href in dict.fromkeys(parser.assets):
            full = urllib.parse.urljoin(url, href)
            if _origin(full) != _origin(url) or seen >= max_assets:
                continue
            seen += 1
            s, h, b = fetcher(full, bypass)
            if s in REDIRECTS:
                problems.append(f"asset redirected and was not followed: {href} -> {_location(h)!r} (HTTP {s})")
                continue
            if s != 200:
                problems.append(f"asset did not load: {href} (HTTP {s})")
                continue
            problems += [f"{p} [{href}]" for p in scan_headers(h) + scan_text(b, "asset")]
    return (1 if problems else 0), problems


def main(argv=None, fetcher=fetch):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url")
    ap.add_argument("--bypass-env", default="VERCEL_AUTOMATION_BYPASS_SECRET")
    ap.add_argument("--max-assets", type=int, default=40)
    a = ap.parse_args(argv)
    if not is_allowed_url(a.url):
        print("check_preview_engine_markers: URL must be https (or http to localhost)", file=sys.stderr)
        return 1
    secret = os.environ.get(a.bypass_env) or None
    if secret and not may_send_secret(a.url):
        print(f"FAIL: bypass secret is set but not sent: URL is not https on a *{PREVIEW_SUFFIX} host")
        print("FAILED")
        return 1
    code, problems = run(a.url, secret, a.max_assets, fetcher)
    for p in problems:
        print(f"FAIL: {p}" if code else f"NOTE: {p}")
    print({0: "OK: preview loads and shows no engine markers", 1: "FAILED", 2: "NOT CHECKED: protected"}[code])
    return code


if __name__ == "__main__":
    sys.exit(main())
