#!/usr/bin/env python3
"""QA-017: smoke check that a preview URL loads and shows no engine markers.

ADR-0016: nothing a customer can see says Frappe or ERPNext. ADR-0018: previews sit behind
Deployment Protection, so a bypass secret may be needed (env VERCEL_AUTOMATION_BYPASS_SECRET).

Checks the page: status 200, HTML, a non-empty title; then scans response headers, cookies,
the HTML (title, meta, inline code) and same-origin scripts, styles and manifests it links.
Same engine-name pattern as web/scripts/check-bundle-engine-gpl.mjs (QA-026).

Usage: python3 scripts/check_preview_engine_markers.py URL [--bypass-env NAME] [--max-assets N]
Exit: 0 clean; 1 load failure or engine marker; 2 preview is protected and no secret was given.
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


def fetch(url, bypass=None):
    req = urllib.request.Request(url, headers={"User-Agent": "seshna-preview-smoke/1"})
    if bypass:
        req.add_header(BYPASS_HEADER, bypass)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.getheaders(), r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, list(e.headers.items()), e.read().decode("utf-8", "replace")


def run(url, bypass=None, max_assets=40, fetcher=fetch):
    status, headers, body = fetcher(url, bypass)
    if status in (401, 403) and not bypass:
        # Still report engine markers in the protection page's own headers.
        return 2, scan_headers(headers) + [f"preview is protected (HTTP {status}); set a bypass secret"]
    problems = check_page(status, headers, body)
    if status == 200:
        parser = _Links()
        parser.feed(body)
        base = urllib.parse.urlsplit(url)
        seen = 0
        for href in dict.fromkeys(parser.assets):
            full = urllib.parse.urljoin(url, href)
            if urllib.parse.urlsplit(full).netloc != base.netloc or seen >= max_assets:
                continue
            seen += 1
            s, h, b = fetcher(full, bypass)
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
    if not a.url.startswith("https://") and not a.url.startswith("http://localhost"):
        print("check_preview_engine_markers: URL must be https (or http://localhost)", file=sys.stderr)
        return 1
    code, problems = run(a.url, os.environ.get(a.bypass_env) or None, a.max_assets, fetcher)
    for p in problems:
        print(f"FAIL: {p}" if code else f"NOTE: {p}")
    print({0: "OK: preview loads and shows no engine markers", 1: "FAILED", 2: "NOT CHECKED: protected"}[code])
    return code


if __name__ == "__main__":
    sys.exit(main())
