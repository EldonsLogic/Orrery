#!/usr/bin/env python3
"""Phase and gate exit check (docs/RULES.md rule 48, docs/GATES.md).

A phase or gate closes only after an exit run is recorded. This script:
  1. runs the automated repo checks and the test suites that exist (all required, none skipped);
  2. reads docs/specs/phase-exit-criteria.json for the phase or gate: plan rows that must be `done`
     (for a gate, every plan row in that gate) and the evidence items;
     A plan row whose Item says `Market release: <SA|AE|EG|QA>[, ...]` is a market-release row (ADR-0076,
     GOV-088): it does not block a gate when every market it names is excluded from the sold scope in writing
     (`excluded_markets` in the criteria file: key SA, AE, EG or QA, citing an ADR in docs/decisions whose Status is
     Accepted and whose header line `Excluded markets: <codes>` lists that market; any other entry is ignored and
     reported). Skipped rows are printed. A gate row may not depend on such a row. A phase with `"market": "SA"` is
     that market's release: every row tagged with it must be done.
     The tag counts only at the very end of the Item with whole codes; any other `Market release:` text is reported
     as malformed (GOV-092).
  3. finds a session log whose header (first lines) says `Phase exit: <name>`, records every evidence
     item as `- <evidence-id>: PASS <note or link>`, and has `Reviewed by: <name> (<model>)` where the
     reviewer is the other founder or used a different model than the log's author.
     The exclusions count only when docs/specs/excluded-markets-record.json matches `excluded_markets` exactly (GOV-088
     (a), exclusion_record_problems); any mismatch drops every exclusion and fails the run.
`--tag-guard` (GOV-092, also run as one of the checks in step 1) compares every row's tag in docs/PLAN.md with
`--base` (only the merge base with origin/main is accepted; the PASS line prints its full SHA).
Each added, removed or changed tag, each tagged row whose Item text changed and each untagged row deleted needs a
line `Market tag change: <ID>[, <ID> ...] (ADR-nnnn ...)` in a session log added since the base (not inside a code
fence or comment), citing an ADR file in docs/decisions that is Status: Accepted and states the row's resulting tag
on a line `Market tag: <ID>[, <ID> ...] -> <SA[, AE] | none>` (naming the row or the market elsewhere is not enough).
The result reads only committed snapshots at HEAD (plan, logs added since the base, ADRs); `--draft` reads the working
tree, prints DRAFT and never passes (exit 2). A base that cannot be read fails.
Exit 0 only if every part passes. The log is a record, not proof: the other founder's review of it is the
real control. Never edit the criteria or the log to make a failing run pass.

Usage:
  python3 scripts/phase_exit_check.py --list
  python3 scripts/phase_exit_check.py --phase 1A
  python3 scripts/phase_exit_check.py --phase G0
  python3 scripts/phase_exit_check.py --phase 1A --skip-run   # dry run; never closes a phase (exit 2)
  python3 scripts/phase_exit_check.py --tag-guard [--base REF] [--draft]
  python3 scripts/phase_exit_check.py --exclusion-hash   # the hash the founders record in the excluding ADR
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plan_lib import ROOT, parse_plan, log_files

CRITERIA = ROOT / "docs" / "specs" / "phase-exit-criteria.json"
DECISIONS = ROOT / "docs" / "decisions"
MARKETS = ("SA", "AE", "EG", "QA")
FOUNDERS = ("eldon", "partner")
CHECKS = [
    ("docs gate", ["scripts/check_docs.py"]),
    ("repo hygiene", ["scripts/check_repo_hygiene.py"]),
    ("secret scan", ["scripts/scan_secrets.py"]),
    ("plan independence", ["scripts/check_plan_independence.py"]),
    ("market tag guard", ["scripts/phase_exit_check.py", "--tag-guard"]),
]
SUITES = [("services/blueprint/tests", "blueprint tests"), ("evals/tests", "eval tests"),
          ("services/discovery/tests", "discovery tests"), ("scripts/tests", "script tests")]
HEADER_LINES = 14
MARKET_TAG = re.compile(r"(?<!\w)Market release:\s*((?:SA|AE|EG|QA)\b(?:\s*,\s*(?:SA|AE|EG|QA)\b)*)\.?\s*$")
ADR_REF = re.compile(r"\bADR-\d{4}\b")
TAG_MENTION = re.compile(r"market[\s_-]*release\s*:", re.IGNORECASE)
ROW_ID = r"[A-Z][A-Z0-9]*(?:-[A-Z][A-Z0-9]*)*-\d{3,4}"  # GOV-092, CE-SEC-001
ROW_IDS = ROW_ID + r"(?:[ \t]*,[ \t]*" + ROW_ID + r")*"  # row IDs, commas and spaces only (#530 second re-check, gap D)
TAG_CHANGE_LINE = re.compile(r"^(?:- )?Market tag change:[ \t]*(" + ROW_IDS + r")[ \t]*\((ADR-\d{4})\b[^)\n]*\)[ \t]*$",
                             re.MULTILINE)
ADR_TAG_LINE = re.compile(r"^(?:[-*] )?Market tag:[ \t]*(" + ROW_IDS + r")[ \t]*->[ \t]*"
                          r"(none|(?:SA|AE|EG|QA)(?:[ \t]*,[ \t]*(?:SA|AE|EG|QA))*)[ \t]*\.?[ \t]*$", re.MULTILINE)
# Any raw HTML refuses the document on purpose (fail closed): that includes an escaped \<tag>, a tag in an indented code
# block, and a tag on a line where a backslash precedes a backtick (CommonMark may read that backtick as text).
HTML_TAG = re.compile(r"<(?:/?[A-Za-z][A-Za-z0-9:-]*(?=[\s/>]|$)|[?!])")  # any element, closing tag, PI or CDATA opener
STATUS_LINE = re.compile(r"^[ \t>*_-]*\**Status\**[ \t]*:\**[ \t]*(.*)$", re.MULTILINE | re.IGNORECASE)
STATUS_COL0 = re.compile(r"\**Status", re.IGNORECASE)  # _status_shown: column 0, no container prefix

PUNCT = set("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
SIMPLE_LINK_DEST = re.compile(r"[^\s()<>\"'`\\]*\)")  # no backslash: `\)` does not close it (#530 F1)
OPEN_URL_OR_LABEL = re.compile(r"(?:://|www\.)\S*$|\]\[[^\]]*$")  # autolink or reference label still open


def _opener_may_be_taken(before):
    """True when a backtick after `before` (its paragraph so far, earlier spans already removed; a link's destination
    or title may continue on the next line) may belong to a link
    destination or title, a link reference definition, an autolink or raw HTML, which CommonMark reads before code
    spans, or to a GFM bare URL or www. autolink or a full reference link's label that is still open (#530 F1).
    Then the backtick is not taken as a span opener (fail closed)."""
    if "<" in before or re.match(r" {0,3}\[[^\]]*\]:", before) or OPEN_URL_OR_LABEL.search(before):
        return True
    return any(not SIMPLE_LINK_DEST.match(before[m.end():]) for m in re.finditer(r"\]\(", before))


def _strip_code_spans(text):
    """Text with CommonMark inline code spans removed (newlines kept). A backslash before ASCII punctuation outside a
    span escapes it, so `\\`` opens nothing; a backtick run with no closing run of the same length is literal; a
    span is never stripped across a line break (GFM table rows and list items can split it; #530 independent read, item 1b).
    No opener is taken on a line with a pipe, nor after a declined span until its paragraph ends (#530 F1)."""
    out, i, n = [], 0, len(text)
    blocked = -1  # #530 F1 (d): after a declined span, no opener until this paragraph ends
    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n and text[i + 1] in PUNCT:
            out.append(text[i:i + 2])
            i += 2
            continue
        if c != "`":
            out.append(c)
            i += 1
            continue
        j = i
        while j < n and text[j] == "`":
            j += 1
        k, close = j, None
        while k < n:
            if text[k] != "`":
                k += 1
                continue
            m = k
            while m < n and text[m] == "`":
                m += 1
            if m - k == j - i:
                close = (k, m)
                break
            k = m
        para_so_far = re.split(r"\n[ \t]*\n", "".join(out))[-1]
        a, b = text.rfind("\n", 0, i) + 1, text.find("\n", i)
        if (close and i > blocked and "|" not in text[a:n if b < 0 else b]  # (c) GFM splits table cells first
                and not _opener_may_be_taken(para_so_far)
                and "\n" not in text[i:close[1]]):
            out.append(" " + "\n" * text.count("\n", i, close[1]))
            i = close[1]
        else:
            if close and blocked < i:
                end = re.compile(r"\n[ \t]*\n").search(text, i)
                blocked = n if end is None else end.start()
            out.append(text[i:j])
            i = j
    return "".join(out)


INDENTED_FENCE = re.compile(r"^ {1,3}(`{3,}|~{3,})", re.MULTILINE)
AMBIGUOUS_HIDING_PROBLEM = ("HTML comment opener, a footnote ('[^'), display math ('$$') or a code fence indented 1 to 3 "
                            "spaces (remove it, or move the fence to column 0): a line reader cannot tell what the "
                            "renderer shows there")


def _ambiguous_hiding(raw):
    """True when the raw text has a `<!--` (the renderer may show it as code), a fence opener or closer indented 1 to 3
    spaces (it may sit in a list item and end with it), a `[^` (a footnote is a container: an unreferenced one is not
    shown, and its later paragraphs take lazy lines) or a `$$` (math may typeset its text as blank space). A line
    scanner cannot read these safely, so a counted log or a cited ADR that has one is refused (#530 independent read,
    item 1a, 1c; second re-check, gaps C and E)."""
    return ("<!--" in raw or "[^" in raw or "$$" in raw
            or bool(INDENTED_FENCE.search(raw.replace("\r\n", "\n").replace("\r", "\n"))))


def _is_adr_name(name, prefix="ADR-"):
    """An ADR file name, read without case so an `.MD` or `adr-` twin counts the same on every file system."""
    n = Path(name).name.lower()
    return n.startswith(prefix.lower()) and n.endswith(".md")


def _has_html(live):
    """True when live text (fences and comments already removed) holds any HTML tag outside inline code spans.
    Fail closed: any element could be a hidden or preformatted wrapper around evidence."""
    return bool(HTML_TAG.search(_strip_code_spans(live)))


RAW_HTML_PROBLEM = "raw HTML block not allowed in a tag record"


def load_criteria(path=CRITERIA):
    if not path.exists():
        return None, f"missing {path.as_posix()}"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        return None, f"invalid JSON in criteria file: {e}"
    return data.get("phases", {}), None


def _raw_excluded_markets(path):
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("excluded_markets", {})
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError):
        return {}


def _exclusion_problem(key, value, decisions):
    """Why an excluded_markets entry is not valid, or None if it is."""
    if key not in MARKETS:
        return f"excluded market {key} is not one of {', '.join(MARKETS)}; its rows are not skipped"
    m = ADR_REF.search(value) if isinstance(value, str) else None
    if not m:
        return f"excluded market {key} has no ADR reference; its rows are not skipped"
    files = sorted(Path(decisions).glob(f"{m.group(0)}-*.md"))
    if not files:
        return f"excluded market {key} cites {m.group(0)}, which has no file in docs/decisions; its rows are not skipped"
    if not all(_adr_accepted(f, key) for f in files):
        return f"excluded market {key} cites {m.group(0)}, which is not one Status: Accepted header line with an Approved by line and an Excluded markets header line that lists this market, or its header contains an HTML comment; its rows are not skipped"
    return None


EXCLUSION_LINE = re.compile(r"(?i:Excluded markets?):[ \t]*((?:SA|AE|EG|QA)(?:[ \t]*,[ \t]*(?:SA|AE|EG|QA))*)[ \t]*$")


def _adr_accepted(path, market=None):
    """True only if the ADR file has exactly one `Status:` line, that line is in the header (before the first
    `## ` heading), and it says exactly `Accepted` (any case, no other punctuation or words). The header also needs
    an `Approved by:` line. When `market` is given, the header must also hold exactly one structured exclusion line,
    `Excluded markets: <codes>` (comma-separated SA, AE, EG or QA, nothing else), outside code fences and comments,
    that lists that market: the decision itself must record the exclusion, so an Accepted ADR that only mentions the
    market does not count (Sam's #512 finding 1). A second status or exclusion line, either one only in the body,
    qualified text, text only in a code fence or comment, an unreadable or undecodable file all count as not
    accepted. A header that contains `<!--` counts as not accepted."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    if not _status_accepted(text):  # GOV-092: a status line only in a fence or comment does not count
        return False
    lines = [l.rstrip("\r") for l in text.split("\n")]
    end = next((i for i, l in enumerate(lines) if l.startswith("## ")), len(lines))
    if any("<!--" in l for l in lines[:end]):
        return False
    status = [i for i, l in enumerate(lines) if STATUS_LINE.match(l)]  # QA-038: `Status:` and `**Status:**` forms
    if len(status) != 1 or status[0] >= end:
        return False
    if STATUS_LINE.match(lines[status[0]]).group(1).strip().lower() != "accepted":
        return False
    if any(re.match(r"[ \t>*_-]*\**Superseded\b", l, re.IGNORECASE) for l in lines[:end]):
        return False  # QA-038: a header that names a superseding ADR is not accepted
    live_all = _live_text(text).split("\n")  # #757 review Low 4: an Approved by line in a fence or comment does not count
    live_all_end = next((i for i, l in enumerate(live_all) if l.startswith("## ")), len(live_all))
    if not any(re.match(r"Approved by:[ \t]*(?!pending\b)\S", l, re.IGNORECASE) for l in live_all[:live_all_end]):
        return False
    if market:
        excl = [i for i, l in enumerate(lines) if re.match(r"Excluded markets?:", l, re.IGNORECASE)]
        if len(excl) != 1 or excl[0] >= end:
            return False
        live = _live_text(text).split("\n")  # GOV-092: fence/comment lines do not count; #530 F2: "\n" only
        live_end = next((i for i, l in enumerate(live) if l.startswith("## ")), len(live))
        if _has_html("\n".join(live[:live_end])) or _ambiguous_hiding(text):
            return False  # an exclusion line inside an HTML wrapper does not count either
        hits = [i for i, l in enumerate(live[:live_end]) if re.match(r"Excluded markets?:", l, re.IGNORECASE)]
        if len(hits) == 1 and _bracket_above(live, hits[0]):
            return False  # gap B: inside a link title, reference or footnote it is not shown
        m = EXCLUSION_LINE.match(live[hits[0]]) if len(hits) == 1 else None
        if not m or market not in {c.strip() for c in m.group(1).split(",")}:
            return False
    return True


def load_excluded_markets(path=CRITERIA, decisions=DECISIONS):
    """Markets excluded from the sold scope in writing: {code: ADR reference}.
    An entry is kept only if its key is SA, AE, EG or QA and it cites an ADR in docs/decisions whose Status is exactly Accepted and whose header has one `Excluded markets:` line listing that key;
    any other entry is ignored (its rows keep blocking) and reported by excluded_market_problems."""
    raw = _raw_excluded_markets(path)
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if _exclusion_problem(k, v, decisions) is None}


def excluded_market_problems(path=CRITERIA, decisions=DECISIONS):
    raw = _raw_excluded_markets(path)
    if not isinstance(raw, dict):
        return ["excluded_markets must be an object of market code to ADR reference"] if raw else []
    return [x for x in (_exclusion_problem(k, v, decisions) for k, v in raw.items()) if x]


EXCLUSION_RECORD = ROOT / "docs" / "specs" / "excluded-markets-record.json"
RECORD_KEYS = {"market", "adr", "approver", "excluded_markets_sha256"}
HASH_LINE = re.compile(r"Excluded markets hash:[ \t]*sha256:([0-9a-f]{64})[ \t]*$")
HEADING = re.compile(r" {0,3}(?:#{1,6}(?:[ \t]|$)|=+[ \t]*$|-+[ \t]*$)")  # ATX heading or setext underline
APPROVER_LINE = re.compile(r"Excluded markets approved by:[ \t]*([a-z]+(?:[ \t]*,[ \t]*[a-z]+)*)[ \t]*$")


def excluded_markets_hash(raw):
    """sha256 (hex) of `excluded_markets` as canonical JSON: sorted keys, no spaces, UTF-8 (GOV-088 (a))."""
    canon = json.dumps(raw, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _adr_header_line(text, prefix, full):
    """The value of the one header line (before the first `## ` or any later heading, ATX or setext) that starts with
    `prefix` (any case), read from live text (outside fences and comments), at column 0, in a paragraph of plain text
    (_plain_paragraph: not in a link title, code span, math or blockquote) that holds only record lines (approver and
    hash), and matching `full` as a whole line; else None. A second such line anywhere
    (raw text, so a fenced or commented copy counts too), or one only in the body, fence or comment, gives None."""
    raw = [l for l in text.replace("\r\n", "\n").replace("\r", "\n").split("\n") if re.match(prefix, l, re.IGNORECASE)]
    live = _live_text(text).split("\n")
    title = next((i for i, l in enumerate(live) if l.strip(" \t")), 0)
    end = next((i for i, l in enumerate(live) if l.startswith("## ") or (i > title and HEADING.match(l))), len(live))
    hits = [i for i, l in enumerate(live[:end]) if re.match(prefix, l, re.IGNORECASE)]
    if len(raw) != 1 or len(hits) != 1 or not _plain_paragraph(live, hits[0]):
        return None
    j, k = hits[0], hits[0]  # the paragraph holds record lines only, so no other words render beside them
    while j > 0 and live[j - 1].strip(" \t"):
        j -= 1
    while k + 1 < len(live) and live[k + 1].strip(" \t"):
        k += 1
    if not all(APPROVER_LINE.match(l) or HASH_LINE.match(l) for l in live[j:k + 1]):
        return None
    m = full.match(live[hits[0]])
    return m.group(1) if m else None


def _adr_header_hash(text):
    """The `Excluded markets hash: sha256:<hex>` header line (_adr_header_line), or None."""
    return _adr_header_line(text, r"Excluded markets hash", HASH_LINE)


def _founder_list(value):
    """True when `value` names each founder exactly once, comma-separated, lowercase, in any order."""
    return isinstance(value, str) and sorted(x.strip() for x in value.split(",")) == sorted(FOUNDERS)


def _adr_header_approvers(text):
    """The `Excluded markets approved by: eldon, partner` header line (_adr_header_line) when it names both founders
    and nothing else, or None (#757 review Medium 1: a structured line, not a word match on Approved by)."""
    value = _adr_header_line(text, r"Excluded markets approved by", APPROVER_LINE)
    return value if _founder_list(value) else None


def exclusion_record_problems(criteria=CRITERIA, record=EXCLUSION_RECORD, decisions=DECISIONS):
    """GOV-088 (a): the record of excluded markets must match `excluded_markets` in the criteria file exactly, or the
    exit check drops every exclusion (fail closed). One entry per excluded market and none for any other: the market,
    the ADR the criteria cite for it (one file, Status: Accepted, its `Excluded markets:` line lists the market), the
    approver (`eldon, partner`, both founders, matching the ADR header line `Excluded markets approved by: eldon,
    partner`) and `excluded_markets_sha256`, which must equal the hash of the criteria's `excluded_markets` and the ADR
    header line `Excluded markets hash: sha256:<hex>`, the hash the founders recorded when they accepted it. Both
    header lines count only once, outside fences and comments, in a paragraph of plain text (_adr_header_line).
    The record binds consistency, not acceptance: whoever can merge an ADR, a criteria edit and this record in one PR
    can make them agree; the founders' review of that PR is the control (GATES.md)."""
    try:
        crit = json.loads(Path(criteria).read_text(encoding="utf-8"))
        excluded = crit.get("excluded_markets", {}) if isinstance(crit, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return ["exclusion record: cannot read the criteria file"]
    if not isinstance(excluded, dict):
        return ["exclusion record: excluded_markets in the criteria file is not an object"]
    try:
        rec = json.loads(Path(record).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return [f"exclusion record: cannot read {Path(record).name} as JSON; every exclusion is dropped"]
    entries = rec.get("entries") if isinstance(rec, dict) else None
    if not isinstance(entries, list) or not all(isinstance(e, dict) and set(e) == RECORD_KEYS for e in entries):
        return [f"exclusion record: {Path(record).name} needs `entries`, a list of objects with exactly the keys "
                f"{', '.join(sorted(RECORD_KEYS))}; every exclusion is dropped"]
    markets = [e["market"] for e in entries]
    out = []
    if len(markets) != len(set(map(str, markets))):
        out.append("exclusion record: a market has more than one entry")
    for m in sorted(set(map(str, excluded)) ^ set(map(str, markets))):
        out.append(f"exclusion record: market {m} is in {'the criteria' if m in excluded else 'the record'} "
                   f"but not in {'the record' if m in excluded else 'the criteria'}")
    try:
        want = excluded_markets_hash(excluded)
    except UnicodeEncodeError:
        return ["exclusion record: excluded_markets cannot be encoded as UTF-8; every exclusion is dropped"]
    adrs = _adr_texts(decisions)
    for e in entries:
        m = e["market"]
        if not isinstance(m, str) or m not in excluded:
            continue
        ref = ADR_REF.search(excluded[m]) if isinstance(excluded[m], str) else None
        if not ref or e["adr"] != ref.group(0):
            out.append(f"exclusion record: market {m} cites {e['adr']!r}, not the ADR the criteria cite")
            continue
        files = [(n, t) for n, t in adrs.items() if _is_adr_name(n, f"{ref.group(0)}-")]
        if len(files) != 1 or "/" in files[0][0] or files[0][1] is None or not _adr_accepted(Path(decisions) / files[0][0], m):
            out.append(f"exclusion record: market {m}: {ref.group(0)} is not one readable Accepted ADR whose "
                       "Excluded markets line lists it")
            continue
        text = files[0][1]
        if not _founder_list(e["approver"]) or _adr_header_approvers(text) is None:
            out.append(f"exclusion record: market {m}: approver must be both founders ({', '.join(FOUNDERS)}), and "
                       f"{ref.group(0)} needs one header line 'Excluded markets approved by: {', '.join(FOUNDERS)}' "
                       "in a paragraph of plain text")
        got = e["excluded_markets_sha256"]
        if not got:
            out.append(f"exclusion record: market {m}: no excluded_markets hash recorded by the founders")
        elif got != want:
            out.append(f"exclusion record: market {m}: recorded hash does not match excluded_markets (sha256:{want})")
        elif _adr_header_hash(text) != got:
            out.append(f"exclusion record: market {m}: {ref.group(0)} has no header line "
                       f"'Excluded markets hash: sha256:{want}' in a paragraph of plain text")
    return out


def parse_tag(item):
    """The one tag parser: (markets, malformed). A row is tagged only by exactly one `Market release:` mention that
    is a valid tag at the end of the Item; any other mention is malformed and the row reads as untagged."""
    n = len(TAG_MENTION.findall(item))
    m = MARKET_TAG.search(item)
    if n == 1 and m:
        return {c.strip() for c in m.group(1).split(",")}, False
    return set(), n > 0


def release_markets(row):
    """Markets a row is a release criterion for, from its `Market release:` tag; empty if untagged or malformed."""
    return parse_tag(row.get("Item", ""))[0]


def malformed_tag_problems(rows):
    """Rows whose Item mentions `Market release:` anywhere except as one valid tag at its end (fails closed:
    such a row is not read as tagged, so this report is what tells the author)."""
    out = []
    for r in rows:
        if parse_tag(r.get("Item", ""))[1]:
            out.append(f"plan row {r['ID']} has a malformed market-release tag; it must end the Item as "
                       "`Market release: SA`, `AE` or `SA, AE`, once")
    return out


def _item_body(item):
    """The Item without its trailing tag, for spotting a rewritten row."""
    return re.sub(r"[\s;.]+$", "", MARKET_TAG.sub("", item)).strip()


def market_tag_changes(base_rows, head_rows):
    """{ID: (base markets, head markets)} for every row that needs a `Market tag change` line: a tag added, removed
    or changed (a deleted tagged row counts as removed), a tagged row whose Item text changed under a kept tag
    (it could absorb work another market's gate needs), and an untagged row deleted (its work could move under a
    tagged row). Status and other columns are not compared."""
    base = {r["ID"]: r for r in base_rows}
    head = {r["ID"]: r for r in head_rows}
    out = {}
    for i in sorted(set(base) | set(head)):
        a = release_markets(base[i]) if i in base else set()
        b = release_markets(head[i]) if i in head else set()
        rewritten = bool(a and b) and _item_body(base[i].get("Item", "")) != _item_body(head[i].get("Item", ""))
        deleted_untagged = i in base and i not in head and not a
        if a != b or rewritten or deleted_untagged:
            out[i] = (a, b)
    return out


FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def _live_text(text):
    """Text without fenced code blocks and HTML comments, read line by line in source order (an unclosed one hides
    the rest), so only a line the reader sees counts. A fence closes only on a line of its own marker character, at
    least as long, with nothing else after it; a fence marker inside a comment and a comment opener inside a fence are
    plain text. Only spaces and tabs may follow a closer, as CommonMark says (#530 re-check, gap A)."""
    out, fence, comment = [], None, False
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if fence:
            m = FENCE_OPEN.match(line)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and not line[m.end():].strip(" \t"):
                fence = None
            continue
        m = None if comment else FENCE_OPEN.match(line)
        if m and not (m.group(1)[0] == "`" and "`" in line[m.end():]):
            fence = m.group(1)  # an opener is read from the raw line, so a comment in its info string is plain text
            continue
        live, rest = "", line
        while rest:
            if comment:
                end = rest.find("-->")
                if end < 0:
                    rest = ""
                else:
                    comment, rest = False, rest[end + 3:]
            else:
                start = rest.find("<!--")
                if start < 0:
                    live, rest = live + rest, ""
                else:
                    live, comment, rest = live + rest[:start], True, rest[start + 4:]
        out.append(live)
    return "\n".join(out) + "\n"


PLAIN_PROBLEM = ("'Market tag change' line in a paragraph that is not plain text (keep the record in a paragraph of its "
                 "own words, with blank lines around it: no [ ] $ | backtick < ! there, and no line starting with > or "
                 "indented by a tab or 4 spaces): a record there may sit in a link title, a footnote, a table cell or "
                 "math the reader never sees")
NOT_PLAIN = re.compile(r"[\[\]$|`<!]|^[ \t]*>|^(?:\t| {4})")


def _bracket_above(lines, i):
    """True when live line i, or a line above it back to the nearest blank line (spaces and tabs only), holds a `[`
    or a `$`: the line may then sit inside a multi-line link title, a link reference definition, a footnote or math,
    which the renderer does not show as text (#530 re-check, gap B; second re-check, gap E). Used for the ADR
    `Excluded markets:` line, whose real header (ADR-0104) holds backticks; the record lines use _plain_paragraph."""
    for j in range(i, -1, -1):
        if j < i and not lines[j].strip(" \t"):
            return False
        if "[" in lines[j] or "$" in lines[j]:
            return True
    return False


def _plain_paragraph(lines, i):
    """True when live line i and every line of its paragraph (up and down to the nearest blank line, spaces and tabs
    only) is plain text: no `[ ] $ | ` < !` and no line that starts with `>` or a tab or 4-space indent. Not a denylist
    of hiding shapes but an allowlist of what a record's paragraph may hold: link titles, references, footnotes,
    table cells, math, code spans and HTML all need one of those characters (#530 second re-check). Fail closed."""
    j = i
    while j > 0 and lines[j - 1].strip(" \t"):
        j -= 1
    k = i
    while k + 1 < len(lines) and lines[k + 1].strip(" \t"):
        k += 1
    return not any(NOT_PLAIN.search(l) for l in lines[j:k + 1])


def _adr_texts(decisions):
    """{file name: text} for the ADR files in a docs/decisions directory (or an already built mapping). A file that
    cannot be read maps to None: it stays in the answer so a citation that resolves to it is refused, never skipped."""
    if isinstance(decisions, dict):
        return decisions
    out = {}
    base = Path(decisions)
    for f in sorted(x for x in base.rglob("*") if x.is_file() and _is_adr_name(x.name)):  # recursive and keyed by relative path, as the committed reader is
        key = f.relative_to(base).as_posix()
        try:
            out[key] = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            out[key] = None
    return out


def _status_accepted(text):
    """True only if the text has at least one `Status:` line and every such line says exactly `Accepted`
    (any case, one trailing full stop allowed)."""
    values = STATUS_LINE.findall(text)
    return (bool(values) and bool(STATUS_LINE.search(_live_text(text)))
            and all(v.strip().rstrip(".").strip().lower() == "accepted" for v in values))


def _status_shown(text):
    """True when a `Status:` line of the cited ADR is in live text with no `[` or `$` on it or above it in its
    paragraph, so the reader sees it: one only in a link title, footnote or math does not count (#530 second
    re-check). Not the full plain-paragraph rule: real ADR headers (ADR-0104) hold backticks next to the status.
    The line must start at column 0 (`Status` or `**Status`, no space, tab, `>`, `-` or `* ` prefix): a fence inside a
    blockquote or list item is live text to the scanner but math to GitHub (#530 third re-check, gap F)."""
    lines = _live_text(text).split("\n")
    return any(STATUS_LINE.match(l) and STATUS_COL0.match(l) and not _bracket_above(lines, i)
               for i, l in enumerate(lines))


def _adr_covers(text, row_id, markets):
    """True when the ADR states the row's resulting tag on a `Market tag: <ID>[, <ID> ...] -> <SA[, AE] | none>`
    line outside fences, comments and indented code (at most 3 leading spaces, no tab). Naming the row or a market elsewhere does not cover the change."""
    seen = set()
    live = _live_text(text)
    lines = live.split("\n")
    for m in ADR_TAG_LINE.finditer(live):
        ids, tag = m.groups()
        if row_id not in {x.strip() for x in ids.split(",")}:
            continue
        if not _plain_paragraph(lines, live.count("\n", 0, m.start())):
            return False  # gaps B to E: the line may be inside a link title, footnote, table cell or math
        codes = [] if tag == "none" else [c.strip() for c in tag.split(",")]
        if len(codes) != len(set(codes)):
            return False  # `SA, SA` is not a clear statement
        seen.add(frozenset(codes))
    return seen == {frozenset(markets)}  # one distinct stated tag, equal to the row's


def tag_change_problems(changes, log_texts, decisions=DECISIONS):
    """Each changed row needs a `Market tag change: <IDs> (ADR-nnnn ...)` line, outside code fences and comments,
    citing an ADR in docs/decisions (a directory or a {file name: text} mapping) that is Status: Accepted and states
    the row's resulting tag on a `Market tag: <ID> -> <markets | none>` line."""
    adrs = _adr_texts(decisions)
    cited, extra = [], []
    for text in log_texts:
        live = _live_text(text)
        found = TAG_CHANGE_LINE.findall(live)
        if found and _ambiguous_hiding(text):
            extra.append(f"a session log with a 'Market tag change' line has an {AMBIGUOUS_HIDING_PROBLEM}")
            continue
        if found and _has_html(live):
            extra.append(f"a session log with a 'Market tag change' line has a {RAW_HTML_PROBLEM}")
            continue
        lines = live.split("\n")
        if any(not _plain_paragraph(lines, live.count("\n", 0, m.start())) for m in TAG_CHANGE_LINE.finditer(live)):
            extra.append(f"a session log has a {PLAIN_PROBLEM}")
            continue
        for ids, adr in found:
            cited.append(({x.strip() for x in ids.split(",")},
                          [(n, t) for n, t in sorted(adrs.items()) if _is_adr_name(n, f"{adr}-")]))

    def covered(i, b):
        # the citation must resolve to exactly one readable ADR file: two files under one number, or one that cannot
        # be read, is not a clear record (review of #530 at d0c74440, Medium 1)
        return any(i in ids and len(texts) == 1 and "/" not in texts[0][0]  # subfolder ADRs count for uniqueness only
                   and texts[0][1] is not None and _status_accepted(texts[0][1])
                   and _status_shown(texts[0][1]) and not _ambiguous_hiding(texts[0][1])
                   and not _has_html(_live_text(texts[0][1])) and _adr_covers(texts[0][1], i, b)
                   for ids, texts in cited)
    return extra + [f"plan row {i} market-release tag changed ({','.join(sorted(a)) or 'none'} -> "
            f"{','.join(sorted(b)) or 'none'}) or its row changed under a kept tag, without a 'Market tag change: {i} "
            f"(ADR-nnnn)' line in a new session log citing an Accepted ADR that states 'Market tag: {i} -> "
            f"{', '.join(sorted(b)) or 'none'}' in a paragraph of plain text"
            for i, (a, b) in changes.items() if not covered(i, b)]


def _parse_plan_text(text):
    with tempfile.TemporaryDirectory() as tmp:
        bp = Path(tmp) / "PLAN.md"
        bp.write_text(text, encoding="utf-8")
        return parse_plan(bp)


def tag_guard(base, root=ROOT, draft=False):
    """Problems with market-release tags in docs/PLAN.md against git ref `base`; fails closed.
    The recorded result reads only committed snapshots at HEAD: the plan, the session logs added between `base` and
    HEAD, and the ADRs. draft=True reads the working tree instead (uncommitted edits and untracked logs count); its
    result is a draft and never a recorded pass."""
    def git(*args):
        r = subprocess.run(["git", *args], cwd=root, capture_output=True)
        try:
            return r.returncode, r.stdout.decode("utf-8")
        except UnicodeDecodeError:
            return 1, ""  # not UTF-8: the caller treats it as unreadable
    rc, base_plan = git("show", f"{base}:docs/PLAN.md")
    if rc != 0:
        return [f"market tag guard: cannot read docs/PLAN.md at {base}"]
    base_rows, _ = _parse_plan_text(base_plan)
    if draft:
        rc, added = git("diff", "--name-only", "-z", "--diff-filter=A", base, "--", "docs/log")
        rc2, untracked = git("ls-files", "-z", "--others", "--exclude-standard", "--", "docs/log")
        if rc != 0 or rc2 != 0:
            return [f"market tag guard: cannot list session logs added since {base}"]
        try:
            head_rows, perrs = parse_plan(Path(root) / "docs" / "PLAN.md")
        except UnicodeDecodeError:
            return ["market tag guard: docs/PLAN.md in the working tree is not valid UTF-8"]
        texts = []
        for n in sorted({x for x in (added + untracked).split("\0") if x}):
            if n.endswith(".md") and (Path(root) / n).is_file():
                try:
                    texts.append((Path(root) / n).read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError):
                    return [f"market tag guard: cannot read {n} as UTF-8"]
        adrs = Path(root) / "docs" / "decisions"
    else:
        rc, head_plan = git("show", "HEAD:docs/PLAN.md")
        rc2, added = git("diff", "--name-only", "-z", "--diff-filter=A", base, "HEAD", "--", "docs/log")
        rc3, adr_names = git("ls-tree", "-r", "-z", "--name-only", "HEAD", "--", "docs/decisions")
        if rc != 0 or rc2 != 0 or rc3 != 0:
            return [f"market tag guard: cannot read the committed plan, logs or ADRs between {base} and HEAD"]
        head_rows, perrs = _parse_plan_text(head_plan)
        texts, adrs = [], {}
        for n in sorted({x for x in added.split("\0") if x}):
            if n.endswith(".md"):
                rc, t = git("show", f"HEAD:{n}")
                if rc != 0:
                    return [f"market tag guard: cannot read {n} at HEAD"]
                texts.append(t)
        for n in (x for x in adr_names.split("\0") if x):
            if _is_adr_name(n):
                rc, t = git("show", f"HEAD:{n}")
                adrs[n.removeprefix("docs/decisions/")] = t if rc == 0 else None  # unreadable: kept, so a citation resolving to it is refused
    return perrs + malformed_tag_problems(head_rows) + tag_change_problems(
        market_tag_changes(base_rows, head_rows), texts, adrs)


def tag_guard_main(base, draft=False):
    rc, mb = run(["git", "merge-base", "origin/main", "HEAD"])
    if rc != 0 or not mb:
        print("FAIL  market tag guard: cannot find the merge base with origin/main (run git fetch)")
        return 1
    if base:
        # only the merge base itself: any newer ref (HEAD) compares the plan with itself and always passes, and an
        # older one lets logs from other merged PRs cover this branch's tag edits
        rc, resolved = run(["git", "rev-parse", "--verify", f"{base}^{{commit}}"])
        if rc != 0 or resolved != mb:
            print(f"FAIL  market tag guard: --base {base} is not the merge base with origin/main ({mb})")
            return 1
    base = mb
    problems = tag_guard(base, draft=True) if draft else tag_guard(base)
    label = "DRAFT (working tree, not a recorded result) " if draft else ""
    for x in problems:
        print(f"{label}FAIL  " + x)
    if problems:
        print(f"{label}FAIL  market tag guard (base {base})")
        return 1
    if draft:
        print(f"{label}PASS  market tag guard (base {base}); commit and run without --draft for the result")
        return 2
    print(f"PASS  market tag guard (base {base}, committed snapshot at HEAD)")
    return 0


def _skipped(row, excluded):
    mk = release_markets(row)
    return bool(mk) and mk <= set(excluded)


def skipped_release_rows(rows, gate, excluded):
    """IDs of the gate's market-release rows that the exit check skips because every market they name is excluded."""
    return [r["ID"] for r in rows if gate and r["Gate"] == gate and _skipped(r, excluded)]


def _skipped_ancestors(row, by, skipped):
    """Market-release rows `row` depends on, directly or through other rows (each reported once, in order found)."""
    found, seen, stack = [], {row["ID"]}, [row]
    while stack:
        for d in (x.strip() for x in stack.pop().get("Depends", "").split(",")):
            if d in by and d not in seen:
                seen.add(d)
                if skipped(by[d]):
                    found.append(d)
                else:
                    stack.append(by[d])
    return found


def plan_rows_problems(rows, wanted, gate=None, excluded=(), market=None):
    by = {r["ID"]: r for r in rows}
    out = []
    if market:
        wanted = list(wanted) + [r["ID"] for r in rows if market in release_markets(r) and r["ID"] not in wanted]
    for pid in wanted:
        r = by.get(pid)
        if not r:
            out.append(f"plan row {pid} does not exist")
        elif r["Status"] != "done":
            out.append(f"plan row {pid} is {r['Status']}, must be done")
    if gate:
        def skipped(r):
            return _skipped(r, excluded)
        for r in rows:
            if r["Gate"] != gate or skipped(r):
                continue
            if r["Status"] != "done":
                out.append(f"plan row {r['ID']} (gate {gate}) is {r['Status']}, must be done")
            for d in _skipped_ancestors(r, by, skipped):
                out.append(f"plan row {r['ID']} (gate {gate}) depends on market-release row {d}; re-point it")
    return out


def find_exit_log(phase, logs, problems=None):
    """Return the newest log whose header lines say `Phase exit: <phase>`. A log that cannot be read as UTF-8 is
    reported in `problems` (when given) and skipped, never a crash (QA-038)."""
    pat = re.compile(rf"^Phase exit:\s*{re.escape(phase)}\s*$", re.I)
    for f in logs:  # newest first
        try:
            head = f.read_text(encoding="utf-8").splitlines()[:HEADER_LINES]
        except (OSError, UnicodeDecodeError):
            if problems is not None:
                problems.append(f"cannot read docs/log/{f.name} as UTF-8; fix or remove it")
            continue
        if any(pat.match(line) for line in head):
            return f
    return None


def evidence_problems(text, evidence_ids):
    out = []
    if not evidence_ids:
        out.append("the criteria define no evidence items for this phase")
    for eid in evidence_ids:
        lines = re.findall(rf"^- {re.escape(eid)}:\s*(.*)$", text, re.M)
        if not lines:
            out.append(f"evidence {eid} is not recorded in the exit log")
            continue
        if any(not re.match(r"PASS\b", l) for l in lines):
            out.append(f"evidence {eid} has a line that is not PASS (a FAIL or a malformed entry)")
            continue
        if any(len(l[4:].strip(" -:.")) < 3 for l in lines):
            out.append(f"evidence {eid} needs a note or link after PASS")
    m = re.search(r"^Reviewed by:\s*(.+?)\s*\((.+)\)\s*$", text, re.M)
    if not m:
        out.append("missing line 'Reviewed by: <name> (<model>)'")
        return out
    reviewer, rmodel = m.group(1).strip().lower(), m.group(2).strip().lower()
    author = (re.search(r"^Author:\s*(\S+)", text, re.M) or [None, ""])[1].lower()
    amodel = (re.search(r"^Tool and model:\s*(.+)$", text, re.M) or [None, ""])[1].lower()
    other_founder = reviewer in FOUNDERS and reviewer != author
    other_model = bool(rmodel) and rmodel not in amodel and amodel not in rmodel
    if not (other_founder or other_model):
        out.append("the reviewer must be the other founder or use a different model than the log's author")
    return out


def run(cmd):
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def run_checks():
    problems = []
    for label, cmd in CHECKS:
        if not (ROOT / cmd[0]).exists():
            print(f"FAIL  {label} (script {cmd[0]} is missing)")
            problems.append(f"{label}: script {cmd[0]} is missing")
            continue
        rc, o = run([sys.executable, *cmd])
        print(("PASS  " if rc == 0 else "FAIL  ") + label)
        if rc != 0:
            problems.append(f"{label} failed: {o.splitlines()[-1] if o else ''}")
    rc, base = run(["git", "merge-base", "origin/main", "HEAD"])
    if rc == 0 and base:
        rc, o = run([sys.executable, "scripts/check_lanes.py", "--base", base, "--head", "HEAD"])
        print(("PASS  " if rc == 0 else "FAIL  ") + "lane guard")
        if rc != 0:
            problems.append(f"lane guard failed: {o.splitlines()[-1] if o else ''}")
    else:
        print("FAIL  lane guard (cannot find origin/main; run git fetch)")
        problems.append("lane guard: cannot compute the merge base with origin/main")
    for path, label in SUITES:
        if not (ROOT / path).is_dir():
            continue  # a suite that does not exist yet is not part of the repo yet
        rc, o = run([sys.executable, "-m", "pytest", path, "-q"])
        if "No module named pytest" in o:
            print(f"FAIL  {label} (pytest not installed)")
            problems.append(f"{label}: install pytest and the suite's requirements")
            continue
        print(("PASS  " if rc == 0 else "FAIL  ") + label)
        if rc != 0:
            problems.append(f"{label} failed")
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--phase")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--skip-run", action="store_true", help="dry run: skip checks and tests; never closes a phase")
    ap.add_argument("--tag-guard", action="store_true", help="check market-release tag edits against --base")
    ap.add_argument("--base", help="git ref for --tag-guard (default: merge base with origin/main)")
    ap.add_argument("--draft", action="store_true",
                    help="--tag-guard on the working tree (uncommitted edits, untracked logs); never a pass (exit 2)")
    ap.add_argument("--exclusion-hash", action="store_true",
                    help="print the sha256 of excluded_markets for the founders' ADR and the exclusion record")
    a = ap.parse_args()
    if a.draft and not a.tag_guard:
        ap.error("--draft only works with --tag-guard")
    if a.tag_guard:
        return tag_guard_main(a.base, a.draft)
    if a.exclusion_hash:
        try:  # #757 review Low 9: read strictly; never print the hash of {} for a file that could not be read
            crit = json.loads(Path(CRITERIA).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            print("FAIL  cannot read the criteria file as JSON")
            return 1
        raw = crit.get("excluded_markets") if isinstance(crit, dict) else None
        if not isinstance(raw, dict):
            print("FAIL  excluded_markets in the criteria file is missing or not an object")
            return 1
        try:
            print("sha256:" + excluded_markets_hash(raw))
        except UnicodeEncodeError:
            print("FAIL  excluded_markets cannot be encoded as UTF-8")
            return 1
        return 0
    phases, err = load_criteria(CRITERIA)
    if err:
        print("FAIL  " + err)
        return 1
    if a.list or not a.phase:
        for k, v in phases.items():
            print(f"{k}: {v.get('title', '')}")
        return 0
    spec = phases.get(a.phase)
    if not spec:
        print(f"FAIL  unknown phase or gate '{a.phase}' (see --list)")
        return 1
    problems = [] if a.skip_run else run_checks()
    rows, perrs = parse_plan()
    problems += perrs
    problems += malformed_tag_problems(rows)
    problems += excluded_market_problems(CRITERIA, DECISIONS)
    record = exclusion_record_problems(CRITERIA, EXCLUSION_RECORD, DECISIONS)
    problems += record
    excluded = {} if record else load_excluded_markets(CRITERIA, DECISIONS)  # GOV-088 (a): fail closed
    problems += plan_rows_problems(rows, spec.get("plan_rows", []), spec.get("gate"), excluded, spec.get("market"))
    skipped = skipped_release_rows(rows, spec.get("gate"), excluded)
    if skipped:
        print("skipped market-release rows (market excluded): " + ", ".join(skipped))
    ids = [e["id"] for e in spec.get("evidence", [])]
    log = find_exit_log(a.phase, log_files(), problems)
    if not log:
        problems.append(f"no session log with 'Phase exit: {a.phase}' in its header")
    else:
        try:
            problems += evidence_problems(log.read_text(encoding="utf-8"), ids)
        except (OSError, UnicodeDecodeError):
            problems.append(f"cannot read docs/log/{log.name} as UTF-8; fix or remove it")
        print(f"exit log: docs/log/{log.name}")
    if problems:
        print(f"\n{a.phase} NOT CLOSED. Fix:")
        for p in problems:
            print("  - " + str(p))
        print("\nEvidence required:")
        for e in spec.get("evidence", []):
            print(f"  - {e['id']}: {e['text']}")
        return 1
    if a.skip_run:
        print(f"\n{a.phase}: criteria and log look complete, but this was a dry run (--skip-run). Run without it to close.")
        return 2
    print(f"\n{a.phase} CLOSED. Tell the founders; the other founder reviews the exit log.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
