#!/usr/bin/env python3
"""Export allowlist check (ADR-0074 rule 5, decision 3c).

Customer exports leave only in our formats: CSV, JSON, XLSX, PDF of our templates. Site backups, engine
database dumps, bench folders and app code are never served to a customer. No export service exists yet, so
this check asserts the forbidden surface is absent: no customer route (gateway route string under /v1/, web
route handler or web rewrite) names a forbidden artefact, and no gateway Route declares a content type or
download filename outside the allowlist. The plan row stays open until an export service exists and its own
enforcement replaces this check.
Exit 1 with one line per violation.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ALLOWED_CONTENT_TYPES = {
    "text/csv",
    "application/json",
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
ALLOWED_EXTENSIONS = {".csv", ".json", ".xlsx", ".pdf"}
FORBIDDEN_TOKENS = re.compile(
    r"(back-?up|site[-_]?files?|sql-?dump|db[-_]?dump|dump|bench|apps?[-_]?code|source[-_]?code|private[-_]?files)",
    re.IGNORECASE,
)
SCAN_DIRS = ("services", "web")
SKIP_PARTS = {"tests", "test", "node_modules", ".next", "__pycache__", "dist", "build", "docs"}
WEB_SUFFIXES = {".ts", ".tsx", ".js", ".mjs", ".cjs"}


def _files(root: Path):
    for d in SCAN_DIRS:
        base = root / d
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            rel = p.relative_to(root).parts
            if p.is_file() and not (set(rel) & SKIP_PARTS):
                yield p


def _check_python(path: Path, rel: str, errors: list[str]) -> None:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith("/v1/"):
            m = FORBIDDEN_TOKENS.search(node.value)
            if m:
                errors.append(f"{rel}:{node.lineno}: route {node.value!r} names a forbidden export ({m.group(0)})")
        if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) == "Route":
            for kw in node.keywords:
                if not (isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str)):
                    continue
                v = kw.value.value
                if kw.arg == "own_content_type" and v.split(";")[0].strip().lower() not in ALLOWED_CONTENT_TYPES:
                    errors.append(f"{rel}:{node.lineno}: Route content type {v!r} is not an allowed export format")
                if kw.arg == "filename" and Path(v).suffix.lower() not in ALLOWED_EXTENSIONS:
                    errors.append(f"{rel}:{node.lineno}: Route download filename {v!r} is not an allowed export format")


def _check_web(path: Path, rel: str, root: Path, errors: list[str]) -> None:
    if path.name.startswith("route.") and path.suffix in WEB_SUFFIXES:
        route_dir = "/".join(path.relative_to(root).parts[:-1])
        m = FORBIDDEN_TOKENS.search(route_dir)
        if m:
            errors.append(f"{rel}: web route handler path names a forbidden export ({m.group(0)})")
    if path.name.startswith("next.config"):
        text = path.read_text(encoding="utf-8", errors="replace")
        for i, line in enumerate(text.splitlines(), 1):
            if re.search(r"\b(source|destination)\b", line) and FORBIDDEN_TOKENS.search(line):
                errors.append(f"{rel}:{i}: web rewrite or redirect names a forbidden export")


def check(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    for p in _files(root):
        rel = p.relative_to(root).as_posix()
        if p.suffix == ".py":
            _check_python(p, rel, errors)
        elif p.suffix in WEB_SUFFIXES:
            _check_web(p, rel, root, errors)
    return errors


def main() -> int:
    errors = check()
    for e in errors:
        print(e)
    print("export allowlist: " + ("FAILED" if errors else "ok"))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
