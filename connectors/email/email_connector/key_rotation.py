"""Moving the suppression list to a new address-hash key (contract section 7, secrets-management S27).

The platform's key job makes the new version, writes its check value (``record_key_check``), then holds the key and
makes it current; both versions are held during the overlap, and
every lookup checks both, so nobody who opted out is mailed. ``rehash_suppressions`` then moves the entries.
``rows_per_version`` tells that job which versions are still in use: only it retires and destroys a version, after it
has also checked the backups that name it. ``end_wait_without_key`` is a step of Seshna's own operator (README, repair).
"""

import re

from .gate import address_hash, current_key, held_keys, key_check, settled_waits, single_address, usable_key

HASHED = ("suppressions", "events_waiting_for_key", "recipient_claims", "provider_messages", "unsubscribe_tokens")
DECISION_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/#?=&-]{2,199}")  # a link or a record's name, never an address


def record_key_check(store, tenant, version, key):
    """Write the check value of a key version that was just made, before the key is held. True if it was written.

    Once only: a version that has one keeps it, so a wrong key put back later never becomes the right one. A version
    without one that rows already name has lost it, and nothing here shows that ``key`` is the right one.
    """
    if not usable_key(key):
        raise ValueError("not a usable key")
    if store.get("hash_key_checks", (tenant, version)) is None and any(rows_per_version(store, tenant).get(version, {}).values()):
        raise ValueError("rows name this version: restore its check value from the backup")
    return store.claim("hash_key_checks", (tenant, version), key_check(tenant, version, key), None)


def _chains(rows):
    """Entries grouped with the lifts that supersede them."""
    by_id = {r["suppressionId"]: r for r in rows}
    chains = {}
    for row in rows:
        root, seen = row, set()
        while root.get("supersedes") in by_id and root["suppressionId"] not in seen:
            seen.add(root["suppressionId"])
            root = by_id[root["supersedes"]]
        chains.setdefault(root["suppressionId"], []).append(row)
    return list(chains.values())


def rehash_suppressions(store, tenant):
    """Move each chain to the current key, whole or not at all. Returns the rows moved and the rows kept.

    A row moves only if the contact's address of today still gives the hash stored in it. An entry without a
    contact, or whose contact is erased or has another address now, keeps its version and still suppresses. A waiting
    row of such an address goes once the list decides for it (gate.settled_waits), so its version can be retired.
    """
    key_id, key = current_key(store, tenant)
    keys, done = held_keys(store, tenant), {"moved": 0, "kept": 0}
    for chain in _chains([r for r in store.rows("suppressions") if r.get("tenantId") == tenant]):
        if all(r["addressHashKeyId"] == key_id for r in chain):
            continue
        address = (store.get("contacts", (tenant, chain[0].get("contactRef"))) or {}).get("address")
        proved = single_address(address) and all(
            r["addressHashKeyId"] in keys
            and r["addressHash"] == address_hash(keys[r["addressHashKeyId"]], address) for r in chain)
        moved = proved and store.swap_rows("suppressions", chain, [
            dict(r, addressHash=address_hash(key, address), addressHashKeyId=key_id) for r in chain])
        done["moved" if moved else "kept"] += len(chain)
    waits = {place: row for place, row in store.items("events_waiting_for_key") if place[0] == tenant}
    listed = [r for r in store.rows("suppressions") if r.get("tenantId") == tenant]
    for contact_ref in {r.get("contactRef") for r in listed} if waits else ():
        address = (store.get("contacts", (tenant, contact_ref)) or {}).get("address")
        hashes = {(k, address_hash(v, address)) for k, v in keys.items()} if single_address(address) else set()
        settled = settled_waits(store, tenant, list(waits.values()), listed, hashes)
        for place, row in waits.items():
            if row in settled and (row["addressHashKeyId"], row["addressHash"]) in hashes:
                store.release("events_waiting_for_key", place, row)  # not one a delivery has written since
    for version in keys:  # held now: if it is lost later, that is a new alert (gate.suppressed)
        store.release("optout_key_alerts", (tenant, version))
    return done


def rows_per_version(store, tenant):
    """{key version: {table: rows naming it}} for this tenant, versions still held included with zero."""
    used = {version: dict.fromkeys(HASHED, 0) for version in held_keys(store, tenant)}
    for table in HASHED:
        found = ([(r.get("tenantId"), r) for r in store.rows(table)] if table == "suppressions"
                 else [(r.get("tenantId", k[0]), r) for k, r in store.items(table)])
        for owner, row in found:
            if owner == tenant:
                used.setdefault(row["addressHashKeyId"], dict.fromkeys(HASHED, 0))[table] += 1
    return used


def end_wait_without_key(store, tenant, waiting_key, operator, decision_ref):
    """End the wait of one event that came while no key of ``tenant`` was held and that is not delivered again.

    Such a row names no address and stops the company (webhook._keep_open). The person it is about may be mailed after
    this, so a founder decides it in writing first; ``decision_ref`` says where that stands. Only its form is checked
    here; that the decision exists, the operator answers for. ``operator`` is the verified caller from the session: a
    person of Seshna, never a user of a company. A row that names an address does not end here, and the opt-out list is
    not touched. The audit row comes first, so nothing ends without it.
    """
    if (store.get("platform_operators", operator) or {}).get("human") is not True:
        raise ValueError("not an operator of Seshna")
    if not isinstance(decision_ref, str) or not DECISION_REF.fullmatch(decision_ref):
        raise ValueError("no reference to the written decision")
    row = store.get("events_waiting_for_key", (tenant, waiting_key))
    if row is None or row["addressHashKeyId"] is not None:
        raise ValueError("no event without an address waits here")
    store.append("audit", {"event": "email.wait_ended", "tenantId": tenant, "code": "ended_by_operator",
                           "waitingKey": waiting_key, "operator": operator, "decisionRef": decision_ref})
    store.release("events_waiting_for_key", (tenant, waiting_key))
