#!/usr/bin/env python3
"""
Tenant Site Provisioning for the platform Engine Runtime (ERP-003).

Implements scripted site-per-tenant creation (ADR-0006) on the Frappe/ERPNext v15
Compose dev bench (ERP-001) with:
- Strict input validation for tenant IDs, RFC 1123 hostnames, DB identifiers, and apps
- Automated installation of core in-scope apps (erpnext, hrms, change_engine)
- Country-specific locale and currency defaults (SA, AE, EG, QA per ADR-0024)
- Safe site_config.json writes via `bench --site <site> set-config` (no code-string eval)
- Fail-closed app verification via `bench --site <site> list-apps --format json`
- Ledger settings (Moving Average, Commercial Rounding, immutable ledger) set and read back, fail closed (ERP-022)
- `--ledger-settings-only <site>`: only that last step, on a site that exists. Run it as the last action of company setup,
  which puts valuation back to FIFO, and before anything is posted. On a non-zero exit the site must not open for posting.
- Redacted dry-run plans and env-forwarded credentials (no secrets on host CLI argv)

Notes and unverified surfaces:
- ADR-0016 engine invisibility is enforced by network isolation and the API gateway,
  NOT by site_config.json keys in this script. This script defaults developer_mode to 0
  unless explicitly enabled, and does not claim to disable Desk or default web routes.
- Upstream Frappe v15 `bench new-site` exposes no envvar or stdin options for
  `--db-root-password`, `--admin-password`, or `--db-password`. Host CLI argv never
  contains secrets (forwarded via `docker compose exec -T -e`), though the ephemeral
  `bench new-site` process inside the isolated engine container receives them as flags.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import hashlib
import importlib.util
import inspect
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

# Regional Country Defaults (ADR-0024)
SUPPORTED_COUNTRIES: Dict[str, Dict[str, str]] = {
    "SA": {
        "name": "Saudi Arabia",
        "currency": "SAR",
        "time_zone": "Asia/Riyadh",
        "default_language": "ar",
    },
    "AE": {
        "name": "United Arab Emirates",
        "currency": "AED",
        "time_zone": "Asia/Dubai",
        "default_language": "ar",
    },
    "EG": {
        "name": "Egypt",
        "currency": "EGP",
        "time_zone": "Africa/Cairo",
        "default_language": "ar",
    },
    "QA": {
        "name": "Qatar",
        "currency": "QAR",
        "time_zone": "Asia/Qatar",
        "default_language": "ar",
    },
}

DEFAULT_IN_SCOPE_APPS = ["erpnext", "hrms", "change_engine"]
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_COMPOSE_FILE = REPO_ROOT / "infra" / "dev" / "docker" / "docker-compose.dev.yml"

# ERP-039 (Q-311, ADR-0099 item 1): the tenant id rule is defined once, in the engine app, and loaded here by path so
# provisioning and the record event emitter accept and refuse the same ids. A missing file fails at import.
_TENANT_ID_RULE_FILE = REPO_ROOT / "apps" / "engine" / "change_engine" / "change_engine" / "tenant_id.py"


def _load_tenant_id_rule():
    spec = importlib.util.spec_from_file_location("_seshna_tenant_id_rule", _TENANT_ID_RULE_FILE)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load the tenant id rule from {_TENANT_ID_RULE_FILE}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_TENANT_ID_RULE = _load_tenant_id_rule()
# The grammar alone (no engine-name check): a site label that reads back as any tenant-shaped id is refused for others.
_TENANT_SHAPED_RE = re.compile(_TENANT_ID_RULE.TENANT_ID_PATTERN)
_HOST_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_TLD_RE = re.compile(r"^[a-z]{2,63}$")
_DB_IDENT_RE = re.compile(r"^[a-zA-Z0-9_]{3,32}$")
_APP_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_LANGUAGE_RE = re.compile(r"^[a-z]{2}(?:-[a-z]{2})?$")
_TIMEZONE_RE = re.compile(r"^(?:UTC|[A-Za-z_]+(?:/[A-Za-z0-9_+-]+)+)$")
_COMPOSE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_DB_HOST_RE = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9.-]{0,251}[a-zA-Z0-9])?$")

_NEW_SITE_POSIX_SH = (
    'site="$1"; db_host="$2"; db_name="$3"; shift 3; '
    'for app in "$@"; do set -- "$@" --install-app "$app"; shift; done; '
    'exec bench new-site "$site" '
    '--db-host "$db_host" '
    '--mariadb-user-host-login-scope=% '
    '--db-root-password "$DB_ROOT_PASSWORD" '
    '--admin-password "$ADMIN_PASSWORD" '
    '--db-name "$db_name" '
    '--db-password "$DB_PASSWORD" "$@"'
)

# BPL-046: Frappe's MariaDBTable.create() never adds the `creation` index that alter() adds to every table whose
# sort_field is creation (frappe/database/mariadb/schema.py:84 on the pinned bench), nor a missing search_index index
# (schema.py:78). A fresh site therefore lacks indexes that the engine's first schema sync of such a table adds next
# to an approved ADD COLUMN, and the DDL gate refuses it. This program runs Frappe's own sync (frappe.db.updatedb)
# on every table once. Frappe's alter() joins its clauses into one statement, so each statement is split into its
# top-level clauses (outside parentheses, backticks and quotes): only ADD INDEX clauses that match Frappe's exact index
# shape run, rebuilt into one statement; MODIFY clauses (Frappe's re-emits) are counted and never sent; a `;`, an
# unbalanced statement, any other clause kind, any UNIQUE in a MODIFY or any ADD INDEX clause with extra text (a comment
# included) fails closed. Idempotent: a second run adds nothing (checked by hand on the pinned bench, BPL-046; the
# stand-in frappe of the unit tests cannot show it). Run from the bench directory with the site as its one argument.
INDEX_SYNC_PY = r'''
import json, re, sys, frappe
frappe.init(site=sys.argv[1], sites_path=".")
frappe.connect()
try:
    run_ddl, added, skipped = frappe.db.sql_ddl, [], [0]
    def clauses(body):
        parts, cur, depth, tick, quote = [], "", 0, False, False
        for ch in body:
            if ch == "`" and not quote:
                tick = not tick
            elif ch == "'" and not tick:
                quote = not quote
            elif not tick and not quote:
                if ch == ";":
                    return None
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                    if depth < 0:
                        return None
                elif ch == "," and depth == 0:
                    parts.append(cur.strip())
                    cur = ""
                    continue
            cur += ch
        if tick or quote or depth:
            return None
        parts.append(cur.strip())
        return parts
    # The only clause ever sent: exactly what Frappe's alter() emits for an index, one plain name and one plain column
    # (all 62 additions on a fresh pinned site have this shape). A comment, quote or anything else inside an ADD INDEX
    # clause fails the full match, so no text can ride along with a sent clause (#381 re-review).
    INDEX_CLAUSE = re.compile(r"ADD INDEX `[A-Za-z0-9_]+`\(`[A-Za-z0-9_]+`\)")
    def bad(part):
        if part.startswith("ADD INDEX "):
            return not INDEX_CLAUSE.fullmatch(part)
        bare = re.sub(r"`[^`]*`", "", part)
        return not re.match(r"MODIFY \S", part) or re.search(r"\bUNIQUE\b", bare, re.I)
    def admit(query, debug=False):
        stmt = " ".join(str(query).split())
        m = re.fullmatch(r"ALTER TABLE (`[^`]+`) (.+)", stmt)
        parts = clauses(m.group(2)) if m else None
        if not parts or any(bad(p) for p in parts):
            raise SystemExit("index sync refused DDL: " + stmt[:200])
        adds = [p for p in parts if p.startswith("ADD INDEX ")]
        skipped[0] += len(parts) - len(adds)
        if not adds:
            return None
        rebuilt = "ALTER TABLE " + m.group(1) + " " + ", ".join(adds)
        added.append(rebuilt)
        return run_ddl(rebuilt, debug=debug)
    frappe.db.sql_ddl = admit
    doctypes = frappe.get_all("DocType", filters={"issingle": 0, "is_virtual": 0}, pluck="name", order_by="name")
    for doctype in doctypes:
        frappe.db.updatedb(doctype)
    print(json.dumps({"tables": len(doctypes), "indexes_added": added, "modify_not_sent": skipped[0]}))
finally:
    frappe.destroy()
'''


# ERP-022 (#1052 Low 1): the engine's setup writes the new site's folder and its site_config.json (which names the
# database) before it creates the database, and refuses a database that already exists. A run for a live company on a
# lost or wrong sites folder would leave a folder whose file names the live database, and dropping that site drops the
# live database. So the script looks first, on the host and root login the engine's setup uses, and refuses before
# anything is made when the site folder (a dangling link too) or the database is already there. Run from `sites`.
LOOK_BEFORE_CREATE_PY = r'''
import json, os, sys
import pymysql
site, db_host, db_name = sys.argv[1:4]
port = 3306
if os.path.exists("common_site_config.json"):
    with open("common_site_config.json", encoding="utf-8") as fh:
        port = int(json.load(fh).get("db_port") or 3306)
conn = pymysql.connect(host=db_host, port=port, user="root", password=os.environ["DB_ROOT_PASSWORD"], connect_timeout=20)
try:
    with conn.cursor() as cur:
        cur.execute("SHOW DATABASES")
        names = [str(row[0]).lower() for row in cur.fetchall()]
finally:
    conn.close()
print(json.dumps({"site_folder": os.path.lexists(site), "database": db_name.lower() in names}))
'''


def look_before_create_command(site_name: str, db_host: str, db_name: str) -> List[str]:
    """The in-container command that runs LOOK_BEFORE_CREATE_PY (ERP-022); the root password goes in the environment."""
    return ["sh", "-ec", 'cd sites && exec ../env/bin/python -c "$1" "$2" "$3" "$4"', "provision_tenant_site",
            LOOK_BEFORE_CREATE_PY, validate_site_name(site_name), db_host, db_name]


def _made_by_this_run(site: str, db_name: str) -> str:
    """When removal is safe and how (ERP-022, #1130 read F7): the engine's setup returned 0 without --force, so this
    run made both. `bench drop-site` drops the database that the site's site_config.json names at that moment and moves
    the folder to archived/sites, so the check of that name comes first; removing only the folder would leave the
    database, and the next run's look refuses."""
    check = (f"env/bin/python -c \"import json,sys; print(json.load(open('sites/'+sys.argv[1]+'/site_config.json'))"
             f".get('db_name'))\" {site}")
    return (f"this run made {site} and its database {db_name}, so it may be removed now, before anyone signs in to it "
            f"or anything is posted, and only while {site}'s site_config.json still names {db_name}. To remove it, in "
            f"the engine container's bench folder, interactively: first {check} must print exactly {db_name}; then "
            f"bench drop-site {site} removes the folder (moved to archived/sites) and that database together, after "
            f"a backup; if that backup fails, stop and remove nothing (run book adapter-recovery-required, case: the setup "
            f"script stopped, step 5). It asks for the database root password, never put it on the command line. Never "
            f"remove only the folder. Otherwise, or in doubt, remove nothing")


# ERP-022 (review 6530812409 Low 3): counts the lines that name the site, so no command line is shown (the engine's
# setup gets passwords on its command line); with no header from the process list it prints nothing and ends with 2.
# The site comes in through the environment, and a line holding this counter's own text (a `sh -c` running it) is not
# counted, so the check never counts itself.
_COUNT_LINES_NAMING_SITE = ("awk 'NR==1{ok=1} index(tolower($0), tolower(ENVIRON[\"S\"])) && !index($0, \"ENVIRON[\"){n++} "
                            "END{if(!ok) exit 2; print n+0}'")


def still_running_check(site: str, compose_project: Optional[str], service: str = "engine") -> str:
    """The read-only command that counts the processes whose command line names `site`: in the engine container of
    the compose project (`docker top`, needs no compose file and no password), or on this computer without one.
    Every step of the setup names the site on its command line."""
    site = validate_site_name(site)
    if compose_project:
        listing = (f'docker top "$(docker ps -q --filter label=com.docker.compose.project={compose_project} '
                   f'--filter label=com.docker.compose.service={service})" -ww -eo pid,args')
    else:
        listing = "ps -ww -eo pid,args"
    return f"{listing} | S={site} {_COUNT_LINES_NAMING_SITE}"


def _timed_out(exc: BaseException) -> bool:
    """True when `exc`, or an error it was raised from, is a timeout."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        if isinstance(exc, (ProvisioningTimeout, subprocess.TimeoutExpired)):
            return True
        seen.add(id(exc))
        exc = exc.__cause__ or exc.__context__
    return False


def _check_it_ended(site: str, compose_project: Optional[str], service: str) -> str:
    """What a timeout adds before any advice to finish or remove the site (ERP-022, review 6530812409 Low 3)."""
    where = "in the engine container" if compose_project else "on this computer"
    return (f"a step timed out, and its program {where} may still be running. Before anything is "
            f"finished or removed, check that it has ended: this read-only command, run where this script ran (not "
            f"inside the engine container), must print exactly 0: "
            f"{still_running_check(site, compose_project, service)} (end of the command). An error, no output or a larger number proves "
            f"nothing: wait, run it again, and do nothing else until it prints 0 (run book adapter-recovery-required, "
            f"case: the setup script stopped, step 4); then ")


def index_sync_command(site_name: str) -> List[str]:
    """The in-container command that runs INDEX_SYNC_PY on one site (BPL-046)."""
    return ["sh", "-ec", 'cd sites && exec ../env/bin/python -c "$1" "$2"', "provision_tenant_site",
            INDEX_SYNC_PY, validate_site_name(site_name)]


# ERP-022: the three settings the founders decided (valuation and rounding in ADR-0033, the immutable ledger in Q-23);
# the engine's own defaults are FIFO, a rounding that does not mirror credit notes, and a ledger that can be rewritten.
# `FrappeRuntimeBackend.provision_tenant_site` sets the same values; test_erp_003 checks that the two agree.
LEDGER_SETTINGS = (
    ("Stock Settings", "valuation_method", "Moving Average"),
    ("System Settings", "rounding_method", "Commercial Rounding"),
    ("Accounts Settings", "enable_immutable_ledger", "1"),
)
# Sets them on a site without postings, then reads them back from the database on a new connection. A site that already
# has ledger or stock postings is never changed: if a value differs there, the program stops and a person decides.
LEDGER_SETTINGS_PY = r'''
import json, sys, frappe
wanted = json.loads(sys.argv[2])
def stored(doctype, field):
    row = frappe.db.sql("SELECT value FROM tabSingles WHERE doctype = %s AND field = %s", (doctype, field))
    return str(row[0][0]) if row else None
def differing():
    return [f"{d}.{f}={stored(d, f)}" for d, f, value in wanted if stored(d, f) != value]
def connect():
    frappe.init(site=sys.argv[1], sites_path=".")
    frappe.connect()
try:
    connect()
    wrong = differing()
    if wrong:
        for doctype, field, _value in wanted:
            if not frappe.get_meta(doctype).get_field(field):
                raise SystemExit(f"unknown setting {doctype}.{field}")
        for doctype in ("GL Entry", "Stock Ledger Entry"):
            if frappe.db.table_exists(doctype) and frappe.db.sql(f"SELECT 1 FROM `tab{doctype}` LIMIT 1"):
                raise SystemExit("the site has postings; its settings were not changed: " + ", ".join(wrong))
        for doctype, field, value in wanted:
            frappe.db.set_single_value(doctype, field, value)
        frappe.db.commit()
        frappe.clear_cache()
        frappe.destroy()
        connect()
        wrong = differing()
        if wrong:
            raise SystemExit("settings did not stick: " + ", ".join(wrong))
    print(json.dumps({"ledger_settings": [[d, f, stored(d, f)] for d, f, _value in wanted]}))
finally:
    frappe.destroy()
'''


def ledger_settings_command(site_name: str, apps: List[str]) -> List[str]:
    """The in-container command that runs LEDGER_SETTINGS_PY on one site; only the rounding rule without the ERP app."""
    wanted = [row for row in LEDGER_SETTINGS if "erpnext" in apps or row[0] == "System Settings"]
    return ["sh", "-ec", 'cd sites && exec ../env/bin/python -c "$1" "$2" "$3"', "provision_tenant_site",
            LEDGER_SETTINGS_PY, validate_site_name(site_name), json.dumps(wanted)]


# ERP-022 run finding 2: the engine reads its time zone from System Settings (empty after `bench new-site`, so it falls
# back to Asia/Kolkata), never from site_config.json. This program sets the zone and country of the site's own
# `country_code` there, also in the global defaults the desk reads, and the language (outright on a new site, argv[3] =
# the provisioned country; on an existing site only where empty, so an owner's choice is kept). It reads them
# back on a new connection through the engine's own time zone function. A System Settings country other than the site
# config's stops it. The engine stores times without a zone, in the system zone, so a new zone relabels every stored
# time: on a site that holds records (HELD_RECORDS below, read from the database, never a cached table list) System
# Settings and the defaults are never changed (an empty language alone never stops it); it stops, prints the change it
# needs, writes nothing (users included), and a person decides. Every change is reported.
# Review item 10, users: new-site saves Administrator and Guest while System Settings are empty, so each gets
# Asia/Kolkata as its own zone (User.validate -> set_time_zone, user.py:840-842) and as its own default row (User.on_update,
# user.py:247-248; defaults.get_defaults lays it over the global default, boot.py:51). A user's zone only converts what
# that user sees and types (boot.py:446-450, datetime.js:19-42); it relabels no stored time. So every user whose zone is
# empty or Asia/Kolkata (the install default; a deliberate Asia/Kolkata cannot be told from it) gets the country's zone,
# in both places, in the same commit; a user with any other zone keeps it. On a site with records whose System Settings
# and defaults are right, only the users are repaired (a write such a site did not get before round 2); Administrator
# is read back on the new connection against the zone it should have.
# HELD_RECORDS: per app, tables whose rows carry a time a person or the engine made for the company; every one that
# exists is counted, whatever the (cached) app list says, and rows of any state in every submittable doctype count too.
# A table missing for an installed app, or an app list without frappe, is a refusal. Left out: Error Log, Activity Log,
# Access Log, Route History (engine and session logs, pruned, no company record), and Event, ToDo, Comment, Task, Issue
# and other records that are not submittable: they carry times too, and a site holding only those is not refused (a
# known gap, kept so the list stays one a new site passes without a bench measurement). Read at frappe v15.131.0: app
# installs run with frappe.flags.in_install set, which writes no Version (Document.save_version); new-site leaves the
# scheduler off; no install hook of frappe, erpnext, hrms or change_engine inserts a counted row or a submittable
# document; so a new site holds none. Measured once (2026-12-24, fix round 2): two new sites, AE and EG, on an image
# built from the pinned set held no counted row and were not refused; Administrator started on Asia/Kolkata.
REGIONAL_SETTINGS_PY = r"""
import json, sys, frappe
countries = json.loads(sys.argv[2])
FIELDS = ("time_zone", "country", "language")
INSTALL_ZONE = "Asia/Kolkata"
HELD_RECORDS = {"frappe": ("Communication", "Email Queue", "Version", "Scheduled Job Log"),
                "erpnext": ("GL Entry", "Stock Ledger Entry"), "hrms": ("Employee Checkin",)}
def stored():
    rows = dict(frappe.db.sql("SELECT field, value FROM tabSingles WHERE doctype = 'System Settings' "
                              "AND field IN ('time_zone', 'country', 'language')"))
    return {f: str(rows.get(f) or "") for f in FIELDS}
def users():
    own = dict(frappe.db.sql("SELECT parent, defvalue FROM `tabDefaultValue` WHERE defkey = 'time_zone' ORDER BY creation"))
    return {str(u): (str(z or ""), str(own.get(u) or "")) for u, z in frappe.db.sql("SELECT name, time_zone FROM `tabUser`")}
def held():
    tables, apps = set(frappe.db.get_tables(cached=False)), frappe.get_installed_apps()
    if "frappe" not in apps:
        raise SystemExit(f"the site reports apps {apps}; nothing was changed")
    for app, doctypes in HELD_RECORDS.items():
        for doctype in doctypes:
            if app in apps and f"tab{doctype}" not in tables:
                raise SystemExit(f"the site has {app} but no {doctype} table; nothing was changed")
    submittable = frappe.get_all("DocType", filters={"is_submittable": 1, "istable": 0, "issingle": 0, "is_virtual": 0},
                                 pluck="name")
    return [d for d in dict.fromkeys([d for ds in HELD_RECORDS.values() for d in ds] + list(submittable))
            if f"tab{d}" in tables and frappe.db.sql(f"SELECT 1 FROM `tab{d}` LIMIT 1")]
def connect():
    frappe.init(site=sys.argv[1], sites_path=".")
    frappe.connect()
try:
    connect()
    code = str(frappe.conf.get("country_code") or "")
    if code not in countries or sys.argv[3] not in ("", code):
        raise SystemExit(f"the site config country_code is {code!r}, wanted {sys.argv[3] or 'a supported one'}; "
                         "nothing was changed")
    before = stored()
    language = str(frappe.conf.get("language") or countries[code]["default_language"])
    want = {"time_zone": countries[code]["time_zone"], "country": countries[code]["name"],
            "language": language if sys.argv[3] else (before["language"] or language)}
    defaults_before = {f: str(frappe.db.get_default(f) or "") for f in FIELDS}
    if before["country"] and before["country"] != want["country"]:
        raise SystemExit(f"System Settings country is {before['country']!r}, the site config says {code}; nothing was changed")
    changes = {f: v for f, v in want.items() if before[f] != v}
    lagging = {f: v for f, v in want.items() if defaults_before[f] != v}
    users_before = users()
    # Review item 10: a user's own zone and own default row, where empty or the install default, become the country's.
    user_zones = {u: want["time_zone"] if z in ("", INSTALL_ZONE) else z for u, (z, d) in users_before.items()
                  if z in ("", INSTALL_ZONE) or d == INSTALL_ZONE}
    admin_before = users_before.get("Administrator", ("", ""))[0]
    admin_want = want["time_zone"] if admin_before in ("", INSTALL_ZONE) else admin_before
    records = held() if changes or lagging else []
    if records and not sys.argv[3]:
        # Review L2: on an existing site that holds records the language alone never stops it; it is left as it is.
        del want["language"]
        changes = {f: v for f, v in changes.items() if f in want}
        lagging = {f: v for f, v in lagging.items() if f in want}
    if (changes or lagging) and records:
        raise SystemExit(f"the site holds records ({', '.join(records)}); its regional settings were not changed, "
                         "a person decides: " + ", ".join([f"{f}: {before[f]!r} -> {v!r}" for f, v in changes.items()]
                         + [f"default {f}: {defaults_before[f]!r} -> {v!r}" for f, v in lagging.items()]
                         + ([f"{len(user_zones)} user(s) with zone '' or {INSTALL_ZONE!r} -> {want['time_zone']!r}"]
                            if user_zones else [])))
    if changes or lagging or user_zones:
        for field, value in changes.items():
            frappe.db.set_single_value("System Settings", field, value)
        for field, value in {**lagging, **changes}.items():
            frappe.db.set_default(field, value)
        if "language" in changes or "language" in lagging:
            frappe.db.set_default("lang", want["language"])
        for user, zone in user_zones.items():
            if users_before[user][0] != zone:
                frappe.db.set_value("User", user, "time_zone", zone, update_modified=False)
            frappe.db.set_default("time_zone", zone, user)
        frappe.db.commit()
    # Review item 4: every run that is not refused clears the cache, also when nothing changed (a run that stopped
    # between its commit and this line left old values cached), and reads back on a new connection.
    frappe.clear_cache()
    frappe.destroy()
    connect()
    after, engine, users_after = stored(), frappe.utils.get_system_timezone(), users()
    lost = [f for f in want if after[f] != want[f] or str(frappe.db.get_default(f) or "") != want[f]]
    admin_after = users_after.get("Administrator", ("", ""))
    left = [u for u, (z, d) in users_after.items() if z in ("", INSTALL_ZONE) or d == INSTALL_ZONE]
    if admin_after[0] != admin_want:  # a default row still on the install zone is caught by `left` below
        lost.append(f"Administrator time_zone {admin_after[0]!r}, wanted {admin_want!r}")
    if left:
        lost.append(f"{len(left)} user(s) still with zone '' or {INSTALL_ZONE!r}")
    if lost or engine != want["time_zone"]:
        raise SystemExit(f"regional settings did not stick: {lost}, the engine reads {engine!r}")
    print(json.dumps({"regional_settings": {"country_code": code, "before": before, "after": after,
                                            "defaults_before": defaults_before, "engine_time_zone": engine,
                                            "administrator_time_zone": {"before": admin_before, "after": admin_after[0]},
                                            "users_changed": len(user_zones)}}))
finally:
    frappe.destroy()
"""


def regional_settings_command(site_name: str, country: str = "") -> List[str]:
    """The in-container command that runs REGIONAL_SETTINGS_PY on one site; `country` is the code the site must have."""
    return ["sh", "-ec", 'cd sites && exec ../env/bin/python -c "$1" "$2" "$3" "$4"', "provision_tenant_site",
            REGIONAL_SETTINGS_PY, validate_site_name(site_name), json.dumps(SUPPORTED_COUNTRIES, sort_keys=True), country]


class ProvisioningError(Exception):
    """Raised when tenant site provisioning fails."""


class ProvisioningTimeout(ProvisioningError):
    """ERP-022 (review 6530812409 Low 3): a command did not end in time. Only this script's client was stopped; the
    program it started in the engine container may still be running."""


def validate_site_name(site_name: str) -> str:
    """Validate and normalize a strict multi-label RFC 1123 hostname for Frappe site_name."""
    if not isinstance(site_name, str):
        raise ProvisioningError("site_name must be a string.")
    if any(ch.isspace() for ch in site_name):
        raise ProvisioningError(f"Invalid site_name '{site_name!r}': whitespace is not allowed.")
    normalized = site_name.lower()
    if not normalized or len(normalized) > 253:
        raise ProvisioningError(
            f"Invalid site_name '{normalized}': must be 1-253 characters."
        )
    labels = normalized.split(".")
    if len(labels) < 2:
        raise ProvisioningError(
            f"Invalid site_name '{normalized}': must be a multi-label domain or <tenant>.localhost."
        )
    for label in labels:
        if not _HOST_LABEL_RE.fullmatch(label):
            raise ProvisioningError(
                f"Invalid site_name '{normalized}': label '{label}' violates hostname rules."
            )
    if not _TLD_RE.fullmatch(labels[-1]):
        raise ProvisioningError(
            f"Invalid site_name '{normalized}': top-level label '{labels[-1]}' must be alphabetic."
        )
    return normalized


def _redact_secrets(text: str, secrets_to_mask: List[str]) -> str:
    """Mask any known secret values before surfacing command output or errors."""
    masked = text
    for secret in secrets_to_mask:
        if secret:
            masked = masked.replace(secret, "<REDACTED>")
    return masked


@dataclasses.dataclass
class TenantConfig:
    tenant_id: str
    country: Optional[str] = None
    site_name: Optional[str] = None
    currency: Optional[str] = None
    language: Optional[str] = None
    time_zone: Optional[str] = None
    apps: List[str] = dataclasses.field(default_factory=lambda: list(DEFAULT_IN_SCOPE_APPS))
    db_name: Optional[str] = None
    db_host: str = "mariadb"
    db_password: Optional[str] = None
    admin_password: Optional[str] = None
    developer_mode: bool = False

    def __post_init__(self) -> None:
        # ERP-039: the shared rule, refused as given (never lower-cased or trimmed, so no id is silently remapped).
        if not isinstance(self.tenant_id, str):
            raise ProvisioningError("tenant_id must be a string.")
        if not _TENANT_ID_RULE.is_valid_tenant_id(self.tenant_id):
            raise ProvisioningError(
                f"Invalid tenant_id {self.tenant_id!r}: must be 5-63 characters, 't_' then lowercase letters, "
                f"digits and underscores, not ending in '_', and must not name the engine."
            )

        # Validate country (ADR-0024)
        if not isinstance(self.country, str):
            # Review M3: no default, so a forgotten country never stamps another country's zone on the site.
            raise ProvisioningError("country is required (SA, AE, EG or QA).")
        self.country = self.country.strip().upper()
        if self.country not in SUPPORTED_COUNTRIES:
            supported = ", ".join(SUPPORTED_COUNTRIES.keys())
            raise ProvisioningError(
                f"Unsupported country '{self.country}'. Supported markets: {supported} (ADR-0024)."
            )

        # Country defaults and validation
        country_meta = SUPPORTED_COUNTRIES[self.country]
        self.currency = (self.currency or country_meta["currency"]).strip().upper()
        if not _CURRENCY_RE.fullmatch(self.currency):
            raise ProvisioningError(f"Invalid currency '{self.currency}': must be a 3-letter ISO code.")

        self.language = (self.language or country_meta["default_language"]).strip().lower()
        if not _LANGUAGE_RE.fullmatch(self.language):
            raise ProvisioningError(f"Invalid language '{self.language}'.")

        self.time_zone = (self.time_zone or country_meta["time_zone"]).strip()
        if not _TIMEZONE_RE.fullmatch(self.time_zone):
            raise ProvisioningError(f"Invalid time_zone '{self.time_zone}'.")
        if self.time_zone != country_meta["time_zone"]:
            # ERP-022 review L5: the engine is given its country's zone (step 5), so site_config must not say another.
            raise ProvisioningError(f"time_zone '{self.time_zone}' is not the zone of {self.country} "
                                    f"({country_meta['time_zone']}).")

        # Site hostname
        if self.site_name is None or self.site_name == "":
            self.site_name = validate_site_name(f"{_TENANT_ID_RULE.site_label(self.tenant_id)}.localhost")
        else:
            self.site_name = validate_site_name(self.site_name)
            # ERP-039 round 4 (RULES 42 M1): a site maps to a tenant only at its exact default `<label>.localhost`, so
            # an explicit name that reads back as another tenant's default site would put this tenant's data on a site
            # the endpoints and backend read as that other tenant. Same check as the backend's site_map guard
            # (CE-SEC-011), on the grammar alone so it refuses more, never less.
            label, _dot, domain = self.site_name.partition(".")
            other = label.replace("-", "_")
            if domain == "localhost" and other != self.tenant_id and _TENANT_SHAPED_RE.fullmatch(other):
                raise ProvisioningError(
                    f"Invalid site_name '{self.site_name}': it is the default site of another tenant id; "
                    f"use this tenant's own default site or a name that maps to no tenant."
                )

        # Deterministic, safe DB name (Frappe v15 also uses db_name as the MariaDB user)
        if not self.db_name:
            h = hashlib.sha256(self.tenant_id.encode("utf-8")).hexdigest()[:12]
            self.db_name = f"_t_{h}"
        else:
            if not _DB_IDENT_RE.fullmatch(self.db_name):
                raise ProvisioningError(
                    f"Invalid db_name '{self.db_name}': must be 3-32 alphanumeric or underscore characters."
                )

        # DB host
        self.db_host = self.db_host.strip()
        if not _DB_HOST_RE.fullmatch(self.db_host):
            raise ProvisioningError(f"Invalid db_host '{self.db_host}'.")

        # Apps
        if not self.apps:
            raise ProvisioningError("At least one app must be specified in apps.")
        validated_apps: List[str] = []
        seen = set()
        for raw_app in self.apps:
            app = raw_app.strip()
            if not _APP_NAME_RE.fullmatch(app):
                raise ProvisioningError(f"Invalid app name '{raw_app}'.")
            if app not in seen:
                seen.add(app)
                validated_apps.append(app)
        self.apps = validated_apps


class TenantProvisioner:
    """Orchestrates scripted tenant site creation on Frappe v15 Compose bench."""

    def __init__(
        self,
        config: Optional[TenantConfig],
        compose_project: Optional[str] = None,
        compose_file: Optional[Path] = None,
        service_name: str = "engine",
        mariadb_root_password: Optional[str] = None,
        executor: Optional[Callable[..., Tuple[int, str, str]]] = None,
    ) -> None:
        self.config = config
        if compose_project is not None:
            if not _COMPOSE_NAME_RE.fullmatch(compose_project):
                raise ProvisioningError(
                    f"Invalid compose_project '{compose_project}': must match [a-z0-9][a-z0-9_-]*."
                )
        self.compose_project = compose_project
        self.compose_file = Path(compose_file) if compose_file else DEFAULT_COMPOSE_FILE
        if not _COMPOSE_NAME_RE.fullmatch(service_name):
            raise ProvisioningError(f"Invalid service_name '{service_name}'.")
        self.service_name = service_name
        self.mariadb_root_password = (
            mariadb_root_password if mariadb_root_password is not None else os.environ.get("DB_ROOT_PASSWORD", "")
        )
        self.executor = executor or self._default_executor
        # Review L4: set once `bench new-site` succeeded, so a caller keeps the credentials of a site that exists
        # when a later step fails.
        self.created_credentials: Optional[Dict[str, Any]] = None
        # Review item 13: set once steps 1 to 3 passed, so only a failure of step 4 or 5 is advised the two repair modes.
        self.reached_settings_steps = False

    def _run(
        self,
        cmd: List[str],
        env_overrides: Optional[Dict[str, str]] = None,
    ) -> Tuple[int, str, str]:
        """Dispatch command to executor, forwarding env_overrides when supported."""
        if self.executor == self._default_executor:
            return self._default_executor(cmd, env_overrides=env_overrides)

        sig = inspect.signature(self.executor)
        params = list(sig.parameters.values())
        accepts_env = (
            len(params) >= 2
            or any(p.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD) for p in params)
        )
        if accepts_env:
            return self.executor(cmd, env_overrides)
        return self.executor(cmd)

    def _default_executor(
        self,
        cmd: List[str],
        env_overrides: Optional[Dict[str, str]] = None,
    ) -> Tuple[int, str, str]:
        """Run a command locally or via `docker compose exec -T` without CLI secret args."""
        proc_env = os.environ.copy()
        if env_overrides:
            proc_env.update(env_overrides)

        if self.compose_project:
            # docker-compose.dev.yml requires DB_ROOT_PASSWORD and ADMIN_PASSWORD for config parsing;
            if not proc_env.get("DB_ROOT_PASSWORD"):
                proc_env["DB_ROOT_PASSWORD"] = self.mariadb_root_password or "compose-exec-placeholder"
            if not proc_env.get("ADMIN_PASSWORD"):
                proc_env["ADMIN_PASSWORD"] = (self.config and self.config.admin_password) or "compose-exec-placeholder"
            compose_cmd = [
                "docker", "compose",
                "--project-name", self.compose_project,
                "--env-file", os.devnull,
                "-f", str(self.compose_file),
                "exec", "-T",
            ]
            for key in sorted((env_overrides or {}).keys()):
                compose_cmd.extend(["-e", key])
            compose_cmd.append(self.service_name)
            compose_cmd.extend(cmd)
            try:
                proc = subprocess.run(
                    compose_cmd,
                    cwd=str(self.compose_file.parent),
                    env=proc_env,
                    capture_output=True,
                    text=True,
                    timeout=600,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise ProvisioningTimeout(f"Docker Compose execution failed: {exc}") from exc
            except OSError as exc:
                raise ProvisioningError(f"Docker Compose execution failed: {exc}") from exc
        else:
            try:
                proc = subprocess.run(
                    cmd,
                    env=proc_env,
                    capture_output=True,
                    text=True,
                    timeout=600,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise ProvisioningTimeout(f"Command execution failed: {exc}") from exc
            except OSError as exc:
                raise ProvisioningError(f"Command execution failed: {exc}") from exc
        return proc.returncode, proc.stdout, proc.stderr

    def _site_config_overrides(self) -> Dict[str, Any]:
        return {
            "tenant_id": self.config.tenant_id,
            "country": SUPPORTED_COUNTRIES[self.config.country]["name"],
            "country_code": self.config.country,
            "currency": self.config.currency,
            "language": self.config.language,
            "time_zone": self.config.time_zone,
            "developer_mode": 1 if self.config.developer_mode else 0,
        }

    def _set_config_commands(self) -> List[List[str]]:
        cmds: List[List[str]] = []
        for key, value in self._site_config_overrides().items():
            if isinstance(value, (bool, int, float, dict, list)):
                cmds.append([
                    "bench", "--site", self.config.site_name,
                    "set-config", "--parse", key, json.dumps(value),
                ])
            else:
                cmds.append([
                    "bench", "--site", self.config.site_name,
                    "set-config", key, str(value),
                ])
        return cmds

    def build_provisioning_plan(self) -> Dict[str, Any]:
        """Build a declarative, secret-redacted execution plan without making changes."""
        redacted_new_site = [
            "bench", "new-site", self.config.site_name,
            "--db-host", self.config.db_host,
            "--mariadb-user-host-login-scope=%",
            "--db-root-password", "<REDACTED:DB_ROOT_PASSWORD>",
            "--admin-password", "<REDACTED:ADMIN_PASSWORD>",
            "--db-name", self.config.db_name,
            "--db-password", "<REDACTED:DB_PASSWORD>",
        ]
        for app in self.config.apps:
            redacted_new_site.extend(["--install-app", app])

        set_config_cmds = self._set_config_commands()
        list_apps_cmd = ["bench", "--site", self.config.site_name, "list-apps", "--format", "json"]

        return {
            "action": "provision_tenant_site",
            "tenant_id": self.config.tenant_id,
            "site_name": self.config.site_name,
            "country": self.config.country,
            "currency": self.config.currency,
            "language": self.config.language,
            "time_zone": self.config.time_zone,
            "db_name": self.config.db_name,
            "db_user": self.config.db_name,
            "db_host": self.config.db_host,
            "apps": list(self.config.apps),
            "developer_mode": self.config.developer_mode,
            "compose_project": self.compose_project,
            "service": self.service_name if self.compose_project else None,
            "commands": {
                "look_before_create": look_before_create_command(self.config.site_name, self.config.db_host,
                                                                 self.config.db_name),
                "new_site": redacted_new_site,
                "index_sync": index_sync_command(self.config.site_name),
                "set_config": set_config_cmds,
                "list_apps": list_apps_cmd,
                "ledger_settings": ledger_settings_command(self.config.site_name, self.config.apps),
                "regional_settings": regional_settings_command(self.config.site_name, self.config.country),
            },
            "site_config_overrides": self._site_config_overrides(),
        }

    def _installed_apps(self, site_name: str, secrets_to_mask: List[str]) -> List[str]:
        """The apps the site itself reports, or an error; never an empty list."""
        rc_list, out_list, err_list = self._run(["bench", "--site", site_name, "list-apps", "--format", "json"])
        if rc_list != 0:
            detail = _redact_secrets(err_list or out_list, secrets_to_mask)
            raise ProvisioningError(f"bench list-apps failed (code {rc_list}): {detail}")

        try:
            parsed = json.loads(out_list)
        except (TypeError, ValueError) as exc:
            raise ProvisioningError(f"bench list-apps returned invalid JSON: {exc}") from exc

        if not isinstance(parsed, dict) or not isinstance(parsed.get(site_name), list):
            raise ProvisioningError(f"bench list-apps output missing site entry '{site_name}'.")

        installed = [str(app).strip() for app in parsed[site_name] if str(app).strip()]
        if not installed:
            raise ProvisioningError(f"bench list-apps reported zero installed apps for '{site_name}'.")
        return installed

    def _apply_ledger_settings(self, site_name: str, apps: List[str], secrets_to_mask: List[str]) -> List[List[str]]:
        """Run LEDGER_SETTINGS_PY on the site and return what it read back, or raise unless every value is right."""
        ledger_cmd = ledger_settings_command(site_name, apps)
        rc_led, out_led, err_led = self._run(ledger_cmd)
        try:
            ledger_settings = json.loads((out_led or "").strip().splitlines()[-1])["ledger_settings"]
        except (IndexError, KeyError, TypeError, ValueError):
            ledger_settings = None
        if rc_led != 0 or ledger_settings != json.loads(ledger_cmd[-1]):
            detail = _redact_secrets(err_led or out_led or "", secrets_to_mask)[-500:]
            raise ProvisioningError(f"Ledger settings failed (code {rc_led}): {detail}")
        return ledger_settings

    def _apply_regional_settings(self, site_name: str, secrets_to_mask: List[str],
                                 country: Optional[str] = None) -> Dict[str, Any]:
        """Run REGIONAL_SETTINGS_PY; raise unless the engine reads the zone of the site's country (ERP-022)."""
        rc, out, err = self._run(regional_settings_command(site_name, country or ""))
        try:
            report = json.loads((out or "").strip().splitlines()[-1])["regional_settings"]
            meta = SUPPORTED_COUNTRIES[report["country_code"]]
            right = (report["after"]["time_zone"] == report["engine_time_zone"] == meta["time_zone"]
                     and report["after"]["country"] == meta["name"] and country in (None, report["country_code"])
                     # Review item 10: a new site's Administrator sees the country's clock too.
                     and (country is None or report["administrator_time_zone"]["after"] == meta["time_zone"]))
        except (IndexError, KeyError, TypeError, ValueError):
            report, right = None, False
        if rc != 0 or not right:
            detail = _redact_secrets(err or out or "", secrets_to_mask)[-500:]
            raise ProvisioningError(f"Regional settings failed (code {rc}): {detail}")
        return report

    def apply_regional_settings_only(self, site_name: str) -> Dict[str, Any]:
        """ERP-022: check and repair an existing site's System Settings zone and country; creates nothing."""
        site_name = validate_site_name(site_name)
        secrets_to_mask = [self.mariadb_root_password, os.environ.get("ADMIN_PASSWORD", "")]
        return {
            "status": "success",
            "site_name": site_name,
            "regional_settings": self._apply_regional_settings(site_name, secrets_to_mask),
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }

    def apply_ledger_settings_only(self, site_name: str) -> Dict[str, Any]:
        """ERP-022: the ledger settings again, after company setup. Creates nothing; asks the site which apps it has."""
        site_name = validate_site_name(site_name)
        secrets_to_mask = [self.mariadb_root_password, os.environ.get("ADMIN_PASSWORD", "")]
        installed = self._installed_apps(site_name, secrets_to_mask)
        if "erpnext" not in installed:
            # Company setup needs the accounting app: without it, two of the three settings would be skipped unseen.
            raise ProvisioningError(f"Site '{site_name}' does not report the accounting app; nothing was changed.")
        return {
            "status": "success",
            "site_name": site_name,
            "installed_apps": installed,
            "ledger_settings": self._apply_ledger_settings(site_name, installed, secrets_to_mask),
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }

    def provision(self, dry_run: bool = False) -> Dict[str, Any]:
        """Execute tenant site creation or return the redacted dry-run plan."""
        plan = self.build_provisioning_plan()
        if dry_run:
            return {
                "status": "dry_run",
                "plan": plan,
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }

        if not self.mariadb_root_password:
            raise ProvisioningError(
                "MariaDB root password is required for live site provisioning. "
                "Set the DB_ROOT_PASSWORD environment variable."
            )

        admin_password = (
            self.config.admin_password
            or os.environ.get("ADMIN_PASSWORD")
            or secrets.token_urlsafe(24)
        )
        db_password = self.config.db_password or secrets.token_urlsafe(24)
        secrets_to_mask = [self.mariadb_root_password, admin_password, db_password]
        site, db = self.config.site_name, self.config.db_name

        # 0. ERP-022: look before creating; an existing folder or database may be a live company (fail closed)
        try:
            rc_look, out_look, err_look = self._run(look_before_create_command(site, self.config.db_host, db),
                                                    env_overrides={"DB_ROOT_PASSWORD": self.mariadb_root_password})
        except ProvisioningError:  # a timeout or a lost container; its text would carry the whole program
            rc_look, out_look, err_look = -1, "", "the look did not finish"
        try:
            look = json.loads((out_look or "").strip().splitlines()[-1])
            found = [what for what in ("site_folder", "database") if look[what] is not False]
        except (IndexError, KeyError, TypeError, ValueError):
            found = None
        if rc_look != 0 or found is None:
            detail = _redact_secrets(err_look or out_look or "", secrets_to_mask)[-500:]
            raise ProvisioningError(f"Could not check whether {site} or its database {db} already exists (code "
                                    f"{rc_look}): {detail}; nothing was created, do not remove anything")
        if found:
            raise ProvisioningError(
                f"Refused: {' and '.join(found).replace('_', ' ')} already there for {site} (database {db}); nothing "
                f"was created. It may be a live company whose sites folder is lost or not the one mounted: do not "
                f"remove anything and do not run this again until the run book's checks prove it holds no company (run "
                f"book adapter-recovery-required, case: the setup script stopped)")

        # 1. Execute bench new-site with credentials passed via environment variables (never on host CLI argv)
        new_site_cmd = [
            "sh", "-ec", _NEW_SITE_POSIX_SH,
            "provision_tenant_site",
            self.config.site_name,
            self.config.db_host,
            self.config.db_name,
            *self.config.apps,
        ]
        new_site_env = {
            "DB_ROOT_PASSWORD": self.mariadb_root_password,
            "ADMIN_PASSWORD": admin_password,
            "DB_PASSWORD": db_password,
        }
        stopped = (f"the look just before found neither {site} nor its database {db}, but what is left now may be "
                   f"part-made by this run or by another run at the same time: do not remove anything until the run "
                   f"book's checks prove it holds no company (run book adapter-recovery-required, case: the setup "
                   f"script stopped)")
        try:
            rc, stdout, stderr = self._run(new_site_cmd, env_overrides=new_site_env)
        except ProvisioningError as lost:  # a timeout or a lost container: the same doubt
            raise ProvisioningError(f"bench new-site failed: {lost} ({stopped})") from lost
        if rc != 0:
            detail = _redact_secrets(stderr or stdout, secrets_to_mask)
            # ERP-022 (#1052 Low 1): never advise removal here; only the run book's checks and the founders decide
            raise ProvisioningError(f"bench new-site failed (code {rc}): {detail} ({stopped})")
        self.created_credentials = {
            "tenant_id": self.config.tenant_id, "site_name": self.config.site_name, "admin_user": "Administrator",
            "admin_password": admin_password, "db_name": self.config.db_name, "db_user": self.config.db_name,
            "db_password": db_password,
        }

        # 1b. BPL-046: add the indexes the engine's own schema sync expects, before any apply (fail closed)
        rc_idx, out_idx, err_idx = self._run(index_sync_command(self.config.site_name))
        try:
            index_sync = json.loads((out_idx or "").strip().splitlines()[-1])
        except (IndexError, ValueError):
            index_sync = None
        if (rc_idx != 0 or not isinstance(index_sync, dict) or not isinstance(index_sync.get("tables"), int)
                or index_sync["tables"] < 1 or not isinstance(index_sync.get("indexes_added"), list)):
            detail = _redact_secrets(err_idx or out_idx or "", secrets_to_mask)[-500:]
            raise ProvisioningError(f"Index sync failed (code {rc_idx}): {detail}")

        # 2. Apply site_config.json overrides via supported `bench set-config` (no python -c)
        for cfg_cmd in self._set_config_commands():
            rc_cfg, out_cfg, err_cfg = self._run(cfg_cmd)
            if rc_cfg != 0:
                detail = _redact_secrets(err_cfg or out_cfg, secrets_to_mask)
                raise ProvisioningError(
                    f"Failed applying site_config key '{cfg_cmd[-2]}': {detail}"
                )

        # 3. Verify installed apps fail-closed via `bench --site <site> list-apps --format json`
        installed = self._installed_apps(self.config.site_name, secrets_to_mask)
        missing_apps = [app for app in self.config.apps if app not in installed]
        if missing_apps:
            raise ProvisioningError(
                f"Site '{self.config.site_name}' is missing requested apps after provisioning: "
                f"{', '.join(missing_apps)}"
            )

        # 4. ERP-022: the ledger settings, before anything can post; a site that does not read them back fails closed
        self.reached_settings_steps = True
        ledger_settings = self._apply_ledger_settings(self.config.site_name, self.config.apps, secrets_to_mask)

        # 5. ERP-022: the time zone and country the engine reads (System Settings), after the site config holds country_code
        regional_settings = self._apply_regional_settings(self.config.site_name, secrets_to_mask, self.config.country)

        return {
            "status": "success",
            "tenant_id": self.config.tenant_id,
            "site_name": self.config.site_name,
            "country": self.config.country,
            "currency": self.config.currency,
            "language": self.config.language,
            "time_zone": self.config.time_zone,
            "db_name": self.config.db_name,
            "db_user": self.config.db_name,
            "db_host": self.config.db_host,
            "installed_apps": installed,
            "index_sync": index_sync,
            "ledger_settings": ledger_settings,
            "regional_settings": regional_settings,
            "developer_mode": self.config.developer_mode,
            "admin_user": "Administrator",
            "admin_password": admin_password,
            "db_password": db_password,
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }


def _reserve_credentials_file(path: Path) -> int:
    """Exclusively reserve a 0600 credentials file before provisioning starts."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        return os.open(str(path), flags, 0o600)
    except OSError as exc:
        raise ProvisioningError(f"Cannot reserve credentials file '{path}': {exc}") from exc


def _write_reserved_credentials_file(fd: int, payload: Dict[str, Any]) -> None:
    """Write sensitive provisioning credentials to an already reserved file descriptor."""
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
            handle.write("\n")
            handle.flush()
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def _write_credentials_file(path: Path, payload: Dict[str, Any]) -> None:
    """Write sensitive provisioning credentials to disk with mode 0600."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(path), flags, 0o600)
    _write_reserved_credentials_file(fd, payload)


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scripted site-per-tenant provisioning for the platform engine runtime (ERP-003)."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--tenant-id", help="Unique tenant identifier (e.g. t_acme_trading).")
    mode.add_argument(
        "--ledger-settings-only", metavar="SITE",
        help="Create nothing: set the ledger settings on this existing site and read them back. Run after company setup.",
    )
    mode.add_argument(
        "--regional-settings-only", metavar="SITE",
        help="Create nothing: check this existing site's System Settings time zone and country against its country_code "
             "and repair them, printing old and new values; users whose own zone is empty or Asia/Kolkata get the "
             "country's (a user who chose Asia/Kolkata looks the same and is changed too; --dry-run is refused "
             "here). A site that holds records is refused, not changed, unless only users are wrong: their zone "
             "converts only what they see and type, so they are repaired. Run it "
             "with the site's scheduler paused and no one signed in: a record made during the check is not seen. After "
             "company setup it usually only checks: setup leaves records, so a needed change is refused and listed.",
    )
    parser.add_argument("--site-name", help="Tenant domain/site name (defaults to <tenant_id with _ as ->.localhost).")
    parser.add_argument(
        "--country", choices=list(SUPPORTED_COUNTRIES.keys()),
        help="Tenant country code (SA, AE, EG, QA per ADR-0024); required with --tenant-id, no default (ERP-022)."
    )
    parser.add_argument("--currency", help="ISO-4217 currency code (defaults by country).")
    parser.add_argument("--language", choices=["ar", "en"], help="Default language (defaults to ar).")
    parser.add_argument("--apps", help="Comma-separated Frappe apps (default: erpnext,hrms,change_engine).")
    parser.add_argument("--db-name", help="Dedicated database name (default: generated _t_<hash>).")
    parser.add_argument("--db-host", default="mariadb", help="MariaDB host for new-site (default: mariadb).")
    parser.add_argument(
        "--compose-project",
        default=None,
        help="Docker Compose project name (defaults to COMPOSE_PROJECT_NAME env var if set).",
    )
    parser.add_argument(
        "--compose-file",
        default=str(DEFAULT_COMPOSE_FILE),
        help="Path to docker-compose.dev.yml.",
    )
    parser.add_argument("--service", default="engine", help="Compose service name (default: engine).")
    parser.add_argument(
        "--developer-mode",
        action="store_true",
        help="Enable Frappe developer_mode=1 on the tenant site (defaults to 0).",
    )
    parser.add_argument(
        "--credentials-file",
        help="Write generated admin/DB credentials to a 0600 JSON file and omit them from stdout.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print redacted execution plan without making changes.")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format.")
    args = parser.parse_args(argv)
    if args.tenant_id is not None and args.country is None:
        # Review M3: a forgotten country would stamp another country's zone on the site; refused before anything is created.
        parser.error("--country is required with --tenant-id (SA, AE, EG or QA); nothing was created")
    only = "ledger_settings_only" if args.ledger_settings_only is not None else (
        "regional_settings_only" if args.regional_settings_only is not None else None)
    if only:
        # Refused rather than ignored: the apps come from the site, and no other provisioning option has a meaning here.
        allowed = {only, "compose_project", "compose_file", "service", "json"}
        # argparse fills in a default only where nothing is set yet, so what is still None here was not given by the caller.
        given = parser.parse_args(argv, argparse.Namespace(**dict.fromkeys(vars(args))))
        extra = [k for k, v in vars(given).items() if k not in allowed and v is not None]
        if extra:
            parser.error(f"not allowed with --{only.replace('_', '-')}: " + ", ".join("--" + k.replace("_", "-") for k in extra))
    return args


def _print_ledger_rules(result: Dict[str, Any]) -> None:
    for doctype, field, value in result["ledger_settings"]:
        print(f"Ledger rule   : {doctype}.{field} = {value}")


def _print_regional(result: Dict[str, Any]) -> None:
    report = result["regional_settings"]
    for field, value in report["after"].items():
        old = report["before"][field]
        print(f"Regional      : {field} {old!r} -> {value!r}" if old != value else f"Regional      : {field} = {value!r}")
        lagged = report.get("defaults_before", {}).get(field, value)
        if lagged != value:
            print(f"Default       : {field} {lagged!r} -> {value!r}")
    admin = report.get("administrator_time_zone")
    if admin:
        zone = (f"{admin['before']!r} -> {admin['after']!r}" if admin["before"] != admin["after"]
                else f"= {admin['after']!r}")
        print(f"Users         : Administrator time_zone {zone}, {report.get('users_changed', 0)} user(s) given the "
              "country's zone")


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    apps_list = (
        [a.strip() for a in args.apps.split(",") if a.strip()]
        if args.apps is not None
        else list(DEFAULT_IN_SCOPE_APPS)
    )
    compose_project = args.compose_project or os.environ.get("COMPOSE_PROJECT_NAME") or None

    creds_fd: Optional[int] = None
    creds_path: Optional[Path] = None
    try:
        if args.regional_settings_only is not None:
            result = TenantProvisioner(
                config=None, compose_project=compose_project, compose_file=Path(args.compose_file), service_name=args.service,
            ).apply_regional_settings_only(args.regional_settings_only)
            if args.json:
                print(json.dumps(result, indent=2))
            else:
                print(f"=== Regional settings [SUCCESS] on {result['site_name']} ===")
                _print_regional(result)
            return 0

        if args.ledger_settings_only is not None:
            result = TenantProvisioner(
                config=None, compose_project=compose_project, compose_file=Path(args.compose_file), service_name=args.service,
            ).apply_ledger_settings_only(args.ledger_settings_only)
            if args.json:
                print(json.dumps(result, indent=2))
            else:
                print(f"=== Ledger settings [SUCCESS] on {result['site_name']} ===")
                _print_ledger_rules(result)
            return 0

        config = TenantConfig(
            tenant_id=args.tenant_id,
            site_name=args.site_name,
            country=args.country,
            currency=args.currency,
            language=args.language,
            apps=apps_list,
            db_name=args.db_name,
            db_host=args.db_host,
            admin_password=os.environ.get("ADMIN_PASSWORD"),
            developer_mode=args.developer_mode,
        )
        provisioner = TenantProvisioner(
            config=config,
            compose_project=compose_project,
            compose_file=Path(args.compose_file),
            service_name=args.service,
        )

        if not args.dry_run and args.credentials_file:
            creds_path = Path(args.credentials_file)
            creds_fd = _reserve_credentials_file(creds_path)

        try:
            result = provisioner.provision(dry_run=args.dry_run)
        except Exception as failed:
            if creds_fd is not None and creds_path is not None and provisioner.created_credentials is not None:
                # Review L4: the site exists, so its random admin password is kept (0600) and the message says where.
                # Review item 13: the two repair modes run no index sync, site config or app install, so they are advised
                # only after a failure of step 4 or 5; after an earlier one the site is removed and made again.
                # ERP-022: removal is advised only with why it is safe and when it stops being so
                made = _made_by_this_run(config.site_name, config.db_name)
                wait = _check_it_ended(config.site_name, compose_project, args.service) if _timed_out(failed) else ""
                advice = (f"finish it with --compose-project {compose_project or '<project>'} and --ledger-settings-only "
                          f"SITE, then --regional-settings-only SITE, or remove it: {made}"
                          if provisioner.reached_settings_steps else f"remove the site and start again: {made}")
                fd, creds_fd = creds_fd, None
                try:
                    _write_reserved_credentials_file(fd, provisioner.created_credentials)
                except OSError as lost:
                    # The first failure stays the error; the lost file is named next to it.
                    raise ProvisioningError(f"{failed} (the site exists, but its credentials could not be written to "
                                            f"{creds_path}: {lost}; {wait}remove the site and start again: {made})"
                                            ) from failed
                raise ProvisioningError(f"{failed} (the site exists; its credentials are kept in {creds_path}, mode 0600; "
                                        f"{wait}{advice})") from failed
            if provisioner.created_credentials is not None and creds_path is None:
                # Review item 13: without --credentials-file the site still exists; say so and what to do. A password
                # this run generated is lost (never printed), so that site is removed; one the operator gave is kept.
                site = config.site_name
                made = _made_by_this_run(site, config.db_name)
                wait = _check_it_ended(site, compose_project, args.service) if _timed_out(failed) else ""
                if config.admin_password and provisioner.reached_settings_steps:
                    advice = (f"finish it with --compose-project {compose_project or '<project>'} --ledger-settings-only "
                              f"{site}, then --regional-settings-only {site}, or remove it: {made}")
                elif config.admin_password:
                    advice = f"remove the site and start again: {made}"
                else:
                    advice = ("its generated admin password was not kept; remove the site and start again with "
                              f"--credentials-file: {made}")
                raise ProvisioningError(f"{failed} (the site {site} exists; {wait}{advice})") from failed
            if creds_fd is not None:
                try:
                    os.close(creds_fd)
                except OSError:
                    pass
                creds_fd = None
                if creds_path is not None:
                    try:
                        creds_path.unlink()
                    except OSError:
                        pass
            raise

        if creds_fd is not None and creds_path is not None:
            fd, creds_fd = creds_fd, None
            try:
                _write_reserved_credentials_file(
                    fd,
                    {
                        "tenant_id": result["tenant_id"],
                        "site_name": result["site_name"],
                        "admin_user": result["admin_user"],
                        "admin_password": result["admin_password"],
                        "db_name": result["db_name"],
                        "db_user": result["db_user"],
                        "db_password": result["db_password"],
                    },
                )
            except OSError as lost:  # #1047 review L4: the site was made; say so (no password in the message)
                raise ProvisioningError(f"the site {config.site_name} exists, but its credentials could not be written "
                                        f"to {creds_path}: {lost}; remove the site and start again: "
                                        f"{_made_by_this_run(config.site_name, config.db_name)}") from lost
            result.pop("admin_password", None)
            result.pop("db_password", None)
            result["credentials_file"] = str(creds_path)

        if args.json:
            print(json.dumps(result, indent=2))
        else:
            status = str(result.get("status", "")).upper()
            print(f"=== Tenant Site Provisioning [{status}] ===")
            print(f"Tenant ID     : {config.tenant_id}")
            print(f"Site Name     : {config.site_name}")
            print(f"Country       : {config.country} ({SUPPORTED_COUNTRIES[config.country]['name']})")
            print(f"Currency      : {config.currency}")
            print(f"Database Name : {config.db_name}")
            print(f"Database Host : {config.db_host}")
            print(f"Developer Mode: {1 if config.developer_mode else 0}")
            print(f"Apps          : {', '.join(config.apps)}")
            if compose_project:
                print(f"Compose Target: {compose_project}/{args.service}")
            if args.dry_run:
                print("\n[Dry Run Plan - Secrets Redacted]")
                print("Look first    : refuse if the site folder or its database is already there (ERP-022)")
                print("New-site cmd  :", " ".join(result["plan"]["commands"]["new_site"]))
                print("Index sync    : Frappe updatedb on every table, ADD INDEX only (BPL-046)")
                for cfg_cmd in result["plan"]["commands"]["set_config"]:
                    print("Set-config cmd:", " ".join(cfg_cmd))
                print("Verify cmd    :", " ".join(result["plan"]["commands"]["list_apps"]))
                print("Ledger rules  :", result["plan"]["commands"]["ledger_settings"][-1])
                print("Regional      : System Settings time_zone and country from the site's country_code (ERP-022)")
            else:
                sync = result["index_sync"]
                print(f"Index sync    : {sync['tables']} tables, {len(sync['indexes_added'])} indexes added")
                for stmt in sync["indexes_added"]:
                    print(f"  {stmt}")
                _print_ledger_rules(result)
                _print_regional(result)
                if "credentials_file" in result:
                    print(f"Credentials   : written to {result['credentials_file']} (mode 0600)")
                else:
                    print(f"Admin User    : {result['admin_user']}")
                    print(f"Admin Password: {result['admin_password']}")
        return 0
    except ProvisioningError as pe:
        if args.json:
            print(json.dumps({"status": "error", "error": str(pe)}))
        else:
            print(f"Error: {pe}", file=sys.stderr)
        return 1
    except Exception as ex:
        if args.json:
            print(json.dumps({"status": "error", "error": f"Unexpected failure: {ex}"}))
        else:
            print(f"Unexpected error: {ex}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
