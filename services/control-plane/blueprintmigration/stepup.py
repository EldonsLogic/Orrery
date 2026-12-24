"""What the step-up ticket of a migration grant is bound to (SEC-026, ADR-0047 F2).

The operator's client passes the three values to `MfaService.step_up_for(claims, code, action, target, digest)`;
`MigrationGrantService.issue` computes them again from its own stored revision and redeems the ticket for exactly
those. Target: the Blueprint id. The digest is the lowercase hex SHA-256 over the UTF-8 bytes of one compact JSON
array (separators `,` and `:`, raw UTF-8, `revision` is an integer):

`["blueprint.migrate/v1", tenant_id, support_grant_id, blueprint_id, revision, from_version, target_version,
previous_build_state, source_sha256]`

`source_sha256` is the hash of the stored revision the operator was shown (JSON, sorted keys, compact separators, raw
UTF-8), so a revision that changed since then needs a new look and a new ticket."""
import hashlib
import json

ISSUE_ACTION = "blueprint.migrate"


def issue_binding(tenant_id, support_grant_id, blueprint_id, revision, from_version, target_version,
                  previous_build_state, source_sha256) -> tuple:
    raw = json.dumps([f"{ISSUE_ACTION}/v1", tenant_id, support_grant_id, blueprint_id, revision, from_version,
                      target_version, previous_build_state, source_sha256], ensure_ascii=False, separators=(",", ":"))
    return ISSUE_ACTION, blueprint_id, hashlib.sha256(raw.encode("utf-8")).hexdigest()
