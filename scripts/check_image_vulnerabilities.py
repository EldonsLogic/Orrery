#!/usr/bin/env python3
"""INF-006: apply the Q-27 vulnerability thresholds to a Grype JSON report of a container image.

  * CRITICAL, or listed as known exploited (CISA KEV): blocks tenant provisioning and deploys.
  * HIGH: blocks staging-to-production promotion.
  * Anything else, including severity "Unknown", is counted and does not block.
--gate deploy fails on the first group only; --gate promotion (the default) fails on both.
Severity is the highest rating any source in the report gives the finding (the OS vendor's, or a related
entry such as NVD's). Every finding is treated as reachable.

Waivers (Q-27: written, time-limited, by one founder with the other founder's review):
  {"waivers": [{"vulnerability": "CVE-...", "package": "<name as printed>", "reason": "why",
                "waived_by": "partner", "reviewed_by": "eldon",
                "granted": "YYYY-MM-DD", "expires": "YYYY-MM-DD"}]}
A waiver excuses that vulnerability in that package, at every version, up to and including its expiry day (UTC).
"granted" is the day the waiver was given. It lasts at most 90 days: "expires" is no more than 90 days after
"granted", and keeping it longer means new dates and a new review. This script cannot see whether the second
founder really reviewed it; the pull request that adds or renews it is that record.

Fail closed (exit 2): a report that is unreadable, not a Grype image scan, without a detected OS or without
known-exploited data; a missing or malformed waiver file; any waiver that is expired, granted after today (UTC)
or longer than 90 days, even one that matches nothing.
Findings that Grype itself ignored are judged like the rest, so only the waiver file can excuse one.

Exit: 0 the gate is clear, 1 blocked by findings, 2 bad input.
Usage: check_image_vulnerabilities.py --report FILE --waivers FILE [--gate deploy|promotion]
"""
import argparse
import json
import re
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

FOUNDERS = {"eldon", "partner"}
WAIVER_FIELDS = ("vulnerability", "package", "reason", "waived_by", "reviewed_by", "granted", "expires")
MAX_WAIVER_DAYS = 90
SEVERITIES = ("Critical", "High", "Medium", "Low", "Negligible", "Unknown")


class BadInput(Exception):
    pass


def unique_keys(pairs):
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError("the same key appears twice in one object")
    return dict(pairs)


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    except (OSError, ValueError) as error:
        raise BadInput(f"cannot read {path}: {error}")


def parse_day(text):
    """The date written as YYYY-MM-DD, or None."""
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        try:
            return date.fromisoformat(text)
        except ValueError:
            pass
    return None


def parse_waivers(data, today):
    """{(vulnerability, package): waiver}. Raises BadInput listing every bad or expired waiver."""
    if not isinstance(data, dict) or set(data) != {"waivers"} or not isinstance(data["waivers"], list):
        raise BadInput('the waiver file must be {"waivers": [...]}')
    waivers, problems = {}, []
    for number, waiver in enumerate(data["waivers"], 1):
        where = f"waiver {number}"
        if not isinstance(waiver, dict) or set(waiver) != set(WAIVER_FIELDS):
            problems.append(f"{where}: needs exactly the fields {', '.join(WAIVER_FIELDS)}")
            continue
        if not all(isinstance(value, str) and value.strip() for value in waiver.values()):
            problems.append(f"{where}: every field must be non-empty text")
            continue
        where = f"waiver {number} ({waiver['vulnerability']} in {waiver['package']})"
        signers = {waiver["waived_by"], waiver["reviewed_by"]}
        if signers != FOUNDERS:
            problems.append(f"{where}: waived_by and reviewed_by must be the two different founders, eldon and partner")
        granted, expires = parse_day(waiver["granted"]), parse_day(waiver["expires"])
        for field, day in (("granted", granted), ("expires", expires)):
            if day is None:
                problems.append(f"{where}: {field} must be a real date written YYYY-MM-DD")
        if granted and granted > today:
            problems.append(f"{where}: granted on {waiver['granted']}, which is after today ({today})")
        if expires and expires < today:
            problems.append(f"{where}: expired on {waiver['expires']}; remove it or have it renewed and reviewed")
        if granted and expires and (expires - granted).days > MAX_WAIVER_DAYS:
            problems.append(f"{where}: expires more than {MAX_WAIVER_DAYS} days after it was granted")
        key = (waiver["vulnerability"], waiver["package"])
        if key in waivers:
            problems.append(f"{where}: listed twice")
        waivers[key] = waiver
    if problems:
        raise BadInput("\n".join(problems))
    return waivers


def parse_report(data):
    """One (vulnerability, package, version, severity, known_exploited, fixed_in) per match."""
    try:
        if data["descriptor"]["name"] != "grype" or data["source"]["type"] != "image":
            raise BadInput("the report is not a Grype scan of a container image")
        if not data["distro"]["name"]:
            raise BadInput("no OS was detected in the image, so its OS packages were not checked")
        if "kev" not in data["descriptor"]["db"]["providers"]:
            raise BadInput("the vulnerability database has no known-exploited (KEV) data")
        findings = []
        for match in data["matches"] + (data.get("ignoredMatches") or []):
            vulnerability, artifact = match["vulnerability"], match["artifact"]
            sources = [vulnerability] + (match.get("relatedVulnerabilities") or [])
            ratings = [vulnerability["severity"]] + [item.get("severity", "Unknown") for item in sources[1:]]
            for rating in ratings:
                if rating not in SEVERITIES:
                    raise BadInput(printable(f"unknown severity {rating!r} on {vulnerability['id']}"))
            severity = min(ratings, key=SEVERITIES.index)  # SEVERITIES runs from highest to lowest
            exploited = any(item.get("knownExploited") for item in sources)
            fixed_in = ", ".join((vulnerability.get("fix") or {}).get("versions") or [])
            findings.append((vulnerability["id"], artifact["name"], artifact["version"], severity, exploited, fixed_in))
        return findings
    except (KeyError, TypeError, AttributeError) as error:
        raise BadInput(f"the report does not have the expected shape: {error!r}")


def judge(findings, waivers):
    """Split findings into deploy blockers, promotion-only blockers, waived, other severities, unused waivers."""
    deploy, promotion, waived, other, used = set(), set(), set(), set(), set()
    for finding in findings:
        vulnerability, package, _, severity, exploited, _ = finding
        if not (exploited or severity in ("Critical", "High")):
            other.add(finding)
        elif (vulnerability, package) in waivers:
            waived.add(finding)
            used.add((vulnerability, package))
        elif exploited or severity == "Critical":
            deploy.add(finding)
        else:
            promotion.add(finding)
    return deploy, promotion, waived, other, sorted(set(waivers) - used)


def printable(text):
    """Report text made safe for a GitHub job log: no control characters (so no new line) and no "##[",
    which the runner reads as a command anywhere in a line."""
    return "".join(char if char.isprintable() else "?" for char in text).replace("##[", "##?")


def line(finding):
    vulnerability, package, version, severity, exploited, fixed_in = finding
    flag = " known-exploited" if exploited else ""
    # Keep the "- ": the runner also reads a line as a command if it starts with "::" after any spaces.
    return printable(f"  - {vulnerability} {package} {version} {severity}{flag}; fixed in: {fixed_in or 'no fix listed'}")


def order(finding):
    return (not finding[4], SEVERITIES.index(finding[3]), finding)


def main(argv=None, today=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", required=True, help="Grype JSON report (grype IMAGE -o json)")
    parser.add_argument("--waivers", required=True, help="waiver file")
    parser.add_argument("--gate", choices=("deploy", "promotion"), default="promotion")
    args = parser.parse_args(argv)
    today = today or datetime.now(timezone.utc).date()
    try:
        waivers = parse_waivers(load_json(args.waivers), today)
        findings = parse_report(load_json(args.report))
    except BadInput as error:
        print(f"ERROR: {error}")
        return 2

    deploy, promotion, waived, other, unused = judge(findings, waivers)
    for title, group in (
        ("Blocks provisioning and deploys (CRITICAL or known-exploited)", deploy),
        ("Blocks promotion (HIGH)", promotion),
        ("Waived", waived),
    ):
        print(f"{title}: {len(group)}")
        for finding in sorted(group, key=order):
            print(line(finding))
    counts = Counter(finding[3] for finding in other)
    print("Not blocking: " + (", ".join(f"{counts[s]} {s}" for s in SEVERITIES if counts[s]) or "0"))
    for vulnerability, package in unused:
        print(f"Note: the waiver for {vulnerability} in {package} matches nothing in this image")
    blocked = bool(deploy) or (args.gate == "promotion" and bool(promotion))
    print(f"Gate '{args.gate}': {'BLOCKED' if blocked else 'clear'}")
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
