"""ERP-022 run finding 1: a site restored, cloned or renamed under another name must not lose its stored rules silently.

Each site has its own database, so stored rule rows under another site id mean the database came from another site.
Reads that need a stored rule are refused until an operator re-keys the rows with `rekey_site_policies`.
"""
import json
import os
import re
import shutil
import sqlite3
import tempfile
import types
import unittest
import unittest.mock

from change_engine.guarded_apply import policy_store as store_module
from change_engine.guarded_apply.policy_enforcer import PolicyType, RuntimePolicy
from change_engine.guarded_apply.policy_store import PolicySiteMismatchError, PolicyStore, PolicyStoreError

OLD, NEW = "t-old.localhost", "t-new.localhost"
POLICY_COLUMNS = ("name TEXT PRIMARY KEY, policy_id TEXT NOT NULL, site_id TEXT NOT NULL, doctype TEXT NOT NULL, "
                  "policy_type TEXT NOT NULL, target_field TEXT, governance_tier INTEGER DEFAULT 1, condition_expr TEXT, "
                  "required_role TEXT, error_message TEXT, stage TEXT, active INTEGER DEFAULT 1, revision INTEGER DEFAULT 1, "
                  "created_by TEXT, created_at TEXT, updated_by TEXT, updated_at TEXT, UNIQUE (site_id, policy_id)")
AUDIT_COLUMNS = ("name TEXT PRIMARY KEY, audit_id TEXT, site_id TEXT, policy_id TEXT, doctype TEXT, revision INTEGER, "
                 "action TEXT, changed_by TEXT, payload_before TEXT, payload_after TEXT, timestamp TEXT")


class _Db:
    """One site's database (sqlite) with Frappe's db.sql(%s, params, as_dict) shape and an explicit transaction."""

    def __init__(self):
        self.conn = sqlite3.connect(":memory:", isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(f"CREATE TABLE `tabChange Engine Policy` ({POLICY_COLUMNS})")
        self.conn.execute(f"CREATE TABLE `tabChange Engine Policy Audit` ({AUDIT_COLUMNS})")
        self.fail_on = None
        self.commits = self.rollbacks = 0
        self.statements = []

    def writes(self):
        """Statements that change a row, issued since the last reset (a rollback hides them from rows())."""
        return [q for q in self.statements if q.lstrip().split()[0].upper() in ("DELETE", "UPDATE", "INSERT")]

    def sql(self, query, values=(), as_dict=False):
        self.statements.append(query)
        if self.fail_on and self.fail_on in query:
            raise RuntimeError("disk full")
        if not self.conn.in_transaction:
            self.conn.execute("BEGIN")
        text = query.replace(" FOR UPDATE", "").replace("%s", "?")
        if "ON DUPLICATE KEY UPDATE" in text:  # as MariaDB: the primary key `name` first, then (site_id, policy_id)
            head, sets = text.split("ON DUPLICATE KEY UPDATE")
            sets = re.sub(r"VALUES\((\w+)\)", r"excluded.\1", sets)
            text = f"{head} ON CONFLICT(name) DO UPDATE SET {sets} ON CONFLICT(site_id, policy_id) DO UPDATE SET {sets}"
        rows = self.conn.execute(text, values).fetchall()
        return [dict(r) for r in rows] if as_dict else [tuple(r) for r in rows]

    def commit(self):
        self.commits += 1
        if self.conn.in_transaction:
            self.conn.execute("COMMIT")

    def rollback(self):
        self.rollbacks += 1
        if self.conn.in_transaction:
            self.conn.execute("ROLLBACK")

    def rows(self):
        return sorted(tuple(r) for r in self.conn.execute(
            "SELECT site_id, policy_id, name, condition_expr FROM `tabChange Engine Policy`"))

    def audit_actions(self):
        return [tuple(r) for r in self.conn.execute(
            "SELECT site_id, policy_id, action, changed_by FROM `tabChange Engine Policy Audit` ORDER BY rowid")]


def _policy(policy_id="DISCOUNT_BEFORE_VAT_SALES_INVOICE", doctype="Sales Invoice", condition="discount_amount > 0"):
    return RuntimePolicy(policy_id=policy_id, doctype=doctype, policy_type=PolicyType.FIELD_CONSTRAINT,
                         target_field="apply_discount_on", condition_expr=condition, required_role=None,
                         error_message="Discount before VAT only.", stage="validate")


class _Base(unittest.TestCase):
    def setUp(self):
        self.db = _Db()
        # ERP-022 (#1033 finding 3): the bench's sites folder (no folder for OLD: it was renamed) and this database
        self.sites_path = tempfile.mkdtemp(prefix="erp022-rekey-")
        self.addCleanup(shutil.rmtree, self.sites_path, True)
        self.frappe = types.SimpleNamespace(db=self.db, local=types.SimpleNamespace(
            site=OLD, sites_path=self.sites_path, conf=types.SimpleNamespace(db_name="db_new")))
        _site_file(self.sites_path, NEW, json.dumps({"db_name": "db_new"}))  # this site's own file names this database
        self.store = PolicyStore(frappe_module=self.frappe)
        self._orig_singleton = store_module.policy_store
        store_module.policy_store = self.store
        self._orig_frappe = store_module.frappe
        store_module.frappe = self.frappe

    def tearDown(self):
        store_module.policy_store = self._orig_singleton
        store_module.frappe = self._orig_frappe

    def copy_to_new(self, condition=None):
        """A row for NEW written before the check existed (by the adapter re-creating the rule after a restore)."""
        self.db.conn.execute("INSERT INTO `tabChange Engine Policy` SELECT ? || '::' || policy_id, policy_id, ?, doctype, "
                             "policy_type, target_field, governance_tier, COALESCE(?, condition_expr), required_role, "
                             "error_message, stage, active, revision, created_by, created_at, updated_by, updated_at "
                             "FROM `tabChange Engine Policy`", (NEW, NEW, condition))

    def save_as(self, site, policy):
        self.frappe.local.site = site
        self.store.save_policy(policy, actor="owner")
        self.db.commit()


class TestForeignRowsFailClosed(_Base):
    def test_fresh_site_with_no_rows_reads_empty(self):
        """Today's behaviour stays: no stored rows, no stored rules (only the built-in Tier 0 rules apply)."""
        self.frappe.local.site = NEW
        self.assertEqual(self.store.get_policies(doctype="Sales Invoice"), [])
        self.assertIsNone(self.store.get_policy("DISCOUNT_BEFORE_VAT_SALES_INVOICE"))

    def test_restored_site_with_only_another_sites_rows_is_refused(self):
        self.save_as(OLD, _policy())
        self.frappe.local.site = NEW
        with self.assertRaises(PolicySiteMismatchError) as caught, \
                self.assertLogs("change_engine.guarded_apply.policy_store", "ERROR") as logged:
            self.store.get_policies(doctype="Sales Invoice", stage="validate")
        self.assertIsInstance(caught.exception, PolicyStoreError)  # the enforcer's fail-closed catch still applies
        # The operator reads the old site and the repair command in the log; a user never sees either (ADR-0016).
        self.assertIn("rekey_site_policies", logged.output[0])
        self.assertIn(OLD, logged.output[0])
        for hidden in (OLD, "bench", "change_engine", "rekey"):
            self.assertNotIn(hidden, str(caught.exception))
        self.assertEqual(caught.exception.foreign_sites, {OLD: 1})
        with self.assertRaises(PolicySiteMismatchError):
            self.store.get_policies()

    def test_get_policy_and_save_are_refused_so_the_rule_is_not_silently_recreated(self):
        self.save_as(OLD, _policy())
        self.frappe.local.site = NEW
        with self.assertRaises(PolicySiteMismatchError):
            self.store.get_policy("DISCOUNT_BEFORE_VAT_SALES_INVOICE")
        with self.assertRaises(PolicySiteMismatchError):
            self.store.save_policy(_policy(), actor="adapter")
        self.assertEqual([r[0] for r in self.db.rows()], [OLD])

    def test_mixed_rows_are_refused(self):
        self.save_as(OLD, _policy())
        self.copy_to_new()
        self.frappe.local.site = NEW
        with self.assertRaises(PolicySiteMismatchError):
            self.store.get_policies(doctype="Sales Invoice")

    def test_inactive_foreign_rows_still_refuse(self):
        self.save_as(OLD, _policy())
        self.db.conn.execute("UPDATE `tabChange Engine Policy` SET active = 0")
        self.frappe.local.site = NEW
        with self.assertRaises(PolicySiteMismatchError):
            self.store.get_policies(doctype="Sales Invoice")

    def test_foreign_rows_of_another_doctype_do_not_block_this_doctype(self):
        self.save_as(OLD, _policy())
        self.frappe.local.site = NEW
        self.assertEqual(self.store.get_policies(doctype="ToDo", stage="validate"), [])

    def test_foreign_row_check_read_error_fails_closed(self):
        self.save_as(OLD, _policy())
        self.frappe.local.site = NEW
        self.db.fail_on = "site_id <> %s"
        with self.assertRaises(PolicyStoreError):
            self.store.get_policies(doctype="Sales Invoice")


def _code(error):
    """The confirm code the refusal gives the operator."""
    return re.search(r"confirm='([0-9a-f]{12})'", str(error)).group(1)


class TestRekey(_Base):
    def rekey(self, **kwargs):
        self.frappe.local.site = NEW
        return store_module.rekey_site_policies(**kwargs)

    def conflict_code(self):
        with self.assertRaises(PolicyStoreError) as caught:
            self.rekey(from_site=OLD, actor="ops")
        return _code(caught.exception)

    def test_without_from_site_it_only_reports(self):
        self.save_as(OLD, _policy())
        report = self.rekey()
        self.assertEqual(report, {"site": NEW, "foreign_sites": {OLD: 1}, "changed": False})
        self.assertEqual([r[0] for r in self.db.rows()], [OLD])

    def test_rekey_moves_rows_records_audit_and_the_rule_is_enforced_again(self):
        self.save_as(OLD, _policy())
        report = self.rekey(from_site=OLD, actor="ops@example.invalid")
        self.assertEqual(report["rekeyed"], ["DISCOUNT_BEFORE_VAT_SALES_INVOICE"])
        self.assertEqual(self.db.rows(), [(NEW, "DISCOUNT_BEFORE_VAT_SALES_INVOICE",
                                           f"{NEW}::DISCOUNT_BEFORE_VAT_SALES_INVOICE", "discount_amount > 0")])
        self.assertIn((NEW, "DISCOUNT_BEFORE_VAT_SALES_INVOICE", "REKEYED", "ops@example.invalid"),
                      self.db.audit_actions())
        self.assertEqual(self.db.commits, 2)
        rules = self.store.get_policies(doctype="Sales Invoice", stage="validate")
        self.assertEqual([p.condition_expr for p in rules], ["discount_amount > 0"])
        latest = self.store.get_policy_revisions("DISCOUNT_BEFORE_VAT_SALES_INVOICE")[-1]
        self.assertEqual((latest["site_id"], latest["condition_expr"]), (NEW, "discount_amount > 0"))

    def test_rekey_needs_a_named_operator_and_a_known_from_site(self):
        self.save_as(OLD, _policy())
        with self.assertRaises(PolicyStoreError):
            self.rekey(from_site=OLD, actor="  ")
        with self.assertRaises(PolicyStoreError):
            self.rekey(from_site="t-other.localhost", actor="ops")
        with self.assertRaises(PolicyStoreError):
            self.rekey(from_site=NEW, actor="ops")
        self.assertEqual([r[0] for r in self.db.rows()], [OLD])

    def test_identical_collision_drops_the_old_copy_and_records_it(self):
        self.save_as(OLD, _policy())
        self.copy_to_new()
        report = self.rekey(from_site=OLD, actor="ops")
        self.assertEqual(report["dropped_identical"], ["DISCOUNT_BEFORE_VAT_SALES_INVOICE"])
        self.assertEqual([r[0] for r in self.db.rows()], [NEW])
        self.assertIn((NEW, "DISCOUNT_BEFORE_VAT_SALES_INVOICE", "REKEY_DROPPED_DUPLICATE", "ops"),
                      self.db.audit_actions())

    def test_differing_collision_is_refused_unless_the_operator_chooses(self):
        self.save_as(OLD, _policy(condition="discount_amount > 0"))
        self.copy_to_new("discount_amount > 5")
        with self.assertRaises(PolicyStoreError) as caught:
            self.rekey(from_site=OLD, actor="ops")
        self.assertIn("'DISCOUNT_BEFORE_VAT_SALES_INVOICE': condition_expr restored='discount_amount > 0' "
                      "current='discount_amount > 5'", str(caught.exception))
        self.assertEqual(len(self.db.rows()), 2)
        report = self.rekey(from_site=OLD, actor="ops", on_conflict="keep_restored", confirm=_code(caught.exception))
        self.assertEqual(report["replaced_current"], ["DISCOUNT_BEFORE_VAT_SALES_INVOICE"])
        self.assertEqual(report["differing"], {"DISCOUNT_BEFORE_VAT_SALES_INVOICE": ["condition_expr"]})
        audit = self.store.get_audit_trail(policy_id="DISCOUNT_BEFORE_VAT_SALES_INVOICE")[-1]
        self.assertEqual(audit["action"], "REKEY_REPLACED_CURRENT")
        self.assertEqual(audit["payload_before"]["replaced_current"]["condition_expr"], "discount_amount > 5")
        self.assertEqual(audit["payload_after"]["condition_expr"], "discount_amount > 0")
        self.assertEqual(self.db.rows(), [(NEW, "DISCOUNT_BEFORE_VAT_SALES_INVOICE",
                                           f"{NEW}::DISCOUNT_BEFORE_VAT_SALES_INVOICE", "discount_amount > 0")])

    def test_keep_current_drops_the_restored_copy(self):
        self.save_as(OLD, _policy(condition="discount_amount > 0"))
        self.copy_to_new("discount_amount > 5")
        report = self.rekey(from_site=OLD, actor="ops", on_conflict="keep_current", confirm=self.conflict_code())
        self.assertEqual(report["dropped_restored"], ["DISCOUNT_BEFORE_VAT_SALES_INVOICE"])
        self.assertEqual(report["differing"], {"DISCOUNT_BEFORE_VAT_SALES_INVOICE": ["condition_expr"]})
        latest = self.store.get_policy_revisions("DISCOUNT_BEFORE_VAT_SALES_INVOICE")[-1]
        self.assertEqual(latest["condition_expr"], "discount_amount > 5")
        self.assertEqual([(r[0], r[3]) for r in self.db.rows()], [(NEW, "discount_amount > 5")])

    def test_a_failure_rolls_everything_back(self):
        self.save_as(OLD, _policy())
        self.save_as(OLD, _policy(policy_id="OTHER_RULE"))
        before = self.db.rows()
        self.db.fail_on = "INSERT INTO `tabChange Engine Policy Audit`"
        with self.assertRaises(PolicyStoreError):
            self.rekey(from_site=OLD, actor="ops")
        self.assertEqual(self.db.rollbacks, 1)
        self.assertEqual(self.db.rows(), before)

    def test_end_to_end_the_enforcer_refuses_until_rekeyed_then_the_rule_itself_refuses(self):
        from change_engine.guarded_apply.policy_enforcer import POLICY_STORE_UNAVAILABLE, policy_catalog
        invoice = {"doctype": "Sales Invoice", "discount_amount": 10}
        todo = {"doctype": "ToDo", "description": "x"}
        self.save_as(OLD, _policy())
        self.frappe.local.site = NEW
        with self.assertLogs("change_engine.guarded_apply.policy_store", "ERROR"):
            refused = policy_catalog.evaluate_validate(invoice, user_roles=[], raise_exception=False)
        self.assertEqual((refused.allowed, refused.violated_policies), (False, [POLICY_STORE_UNAVAILABLE]))
        self.assertTrue(policy_catalog.evaluate_validate(todo, user_roles=[], raise_exception=False).allowed)
        self.rekey(from_site=OLD, actor="ops")
        refused = policy_catalog.evaluate_validate(invoice, user_roles=[], raise_exception=False)
        self.assertFalse(refused.allowed)
        self.assertIn("DISCOUNT_BEFORE_VAT_SALES_INVOICE", refused.violated_policies)
        self.assertNotIn(POLICY_STORE_UNAVAILABLE, refused.violated_policies)
        clean = policy_catalog.evaluate_validate({**invoice, "discount_amount": 0}, user_roles=[], raise_exception=False)
        self.assertNotIn("DISCOUNT_BEFORE_VAT_SALES_INVOICE", clean.violated_policies)  # a bare dict trips Tier 0 rules
        self.assertTrue(policy_catalog.evaluate_validate(todo, user_roles=[], raise_exception=False).allowed)

    def test_rekey_is_never_wired_to_migrate_or_a_request(self):
        import pathlib
        app = pathlib.Path(store_module.__file__).resolve().parents[1]
        callers = [p for p in app.rglob("*.py") if "tests" not in p.parts
                   and p.name != "policy_store.py" and "rekey_site_policies" in p.read_text(encoding="utf-8")]
        self.assertEqual(callers, [])
        self.assertNotIn("rekey_site_policies", (app / "hooks.py").read_text(encoding="utf-8"))


class TestPlainReasonAndOperatorMistakes(_Base):
    """Brief steps 2 and 3: the reason a person reads, and the re-key under a tired operator or a second one."""

    def refuse(self):
        from change_engine.guarded_apply.policy_enforcer import POLICY_STORE_UNAVAILABLE, policy_catalog
        result = policy_catalog.evaluate_validate({"doctype": "Sales Invoice"}, user_roles=[], raise_exception=False)
        self.assertEqual((result.allowed, result.violated_policies), (False, [POLICY_STORE_UNAVAILABLE]))
        return result.reasons[0]

    def test_mismatch_gives_the_plain_reason_in_both_languages_and_nothing_else(self):
        import json
        from change_engine.guarded_apply import policy_enforcer
        copy = json.loads(policy_enforcer._SITE_MISMATCH_COPY.read_text(encoding="utf-8"))["strings"]["refusal"]
        self.assertIs(copy["reviewed"], False)
        self.save_as(OLD, _policy())
        self.frappe.local.site = NEW
        with self.assertLogs("change_engine.guarded_apply.policy_store", "ERROR"):
            reason = self.refuse()
        self.assertEqual(reason, f"{copy['en']}\n{copy['ar']}")
        for hidden in (OLD, NEW, "bench", "rekey", "frappe", "erpnext", "site"):
            self.assertNotIn(hidden, reason.lower())

    def test_any_other_store_failure_and_a_broken_text_file_keep_the_generic_reason(self):
        from change_engine.guarded_apply import policy_enforcer
        self.frappe.local.site = NEW
        self.db.fail_on = "site_id <> %s"
        self.assertEqual(self.refuse(), policy_enforcer._GENERIC_STORE_REASON)
        self.db.fail_on = None
        self.save_as(OLD, _policy())
        self.frappe.local.site = NEW
        original = policy_enforcer._SITE_MISMATCH_COPY
        policy_enforcer._SITE_MISMATCH_COPY = original.with_name("missing.json")
        try:
            with self.assertLogs("change_engine.guarded_apply.policy_store", "ERROR"):
                self.assertEqual(self.refuse(), policy_enforcer._GENERIC_STORE_REASON)
        finally:
            policy_enforcer._SITE_MISMATCH_COPY = original

    def test_rekey_refuses_inside_a_web_request(self):
        self.save_as(OLD, _policy())
        self.frappe.local.site, self.frappe.local.request = NEW, object()
        with self.assertRaises(PolicyStoreError) as caught:
            store_module.rekey_site_policies(from_site=OLD, actor="ops")
        self.assertIn("refused inside a web request", str(caught.exception))
        self.assertEqual([r[0] for r in self.db.rows()], [OLD])

    def test_a_second_operator_who_finds_nothing_after_the_lock_is_refused(self):
        self.frappe.local.site = NEW
        self.store._foreign_sites = lambda site, **kw: {OLD: 1}  # counted before the first operator's commit
        with self.assertRaises(PolicyStoreError):
            store_module.rekey_site_policies(from_site=OLD, actor="ops")
        self.assertEqual((self.db.commits, self.db.rollbacks), (0, 1))

    def test_keep_restored_moves_the_revision_forward_and_reports_an_inactive_survivor(self):
        self.save_as(OLD, _policy(condition="discount_amount > 0"))
        self.db.conn.execute("UPDATE `tabChange Engine Policy` SET active = 0")
        self.copy_to_new("discount_amount > 5")
        self.db.conn.execute("UPDATE `tabChange Engine Policy` SET revision = 4 WHERE site_id = ?", (NEW,))
        self.frappe.local.site = NEW
        with self.assertRaises(PolicyStoreError) as caught:
            store_module.rekey_site_policies(from_site=OLD, actor="ops")
        report = store_module.rekey_site_policies(from_site=OLD, actor="ops", on_conflict="keep_restored",
                                                  confirm=_code(caught.exception))
        self.assertEqual(report["inactive_after"], ["DISCOUNT_BEFORE_VAT_SALES_INVOICE"])
        self.assertEqual(self.db.conn.execute("SELECT revision FROM `tabChange Engine Policy`").fetchall()[0][0], 5)
        audit = self.store.get_audit_trail(policy_id="DISCOUNT_BEFORE_VAT_SALES_INVOICE")[-1]
        self.assertEqual((audit["revision"], audit["payload_before"]["revision"]), (5, 1))


class TestFixRound1(_Base):
    """#1033 review round 1: guards that must hold (L2), conflicts shown before any choice (M3), whole rows in the
    audit (L1), plain text from the rule calls (L3), a text-file problem logged once (L4), the simulator (L7)."""

    PID = "DISCOUNT_BEFORE_VAT_SALES_INVOICE"

    def rekey(self, **kwargs):
        self.frappe.local.site = NEW
        self.db.statements.clear()
        return store_module.rekey_site_policies(**kwargs)

    def refused(self, needle, **kwargs):
        before = self.db.rows()
        with self.assertRaises(PolicyStoreError) as caught:
            self.rekey(**kwargs)
        self.assertIn(needle, str(caught.exception))
        self.assertEqual(self.db.writes(), [], "refused before the first write")
        self.assertEqual(self.db.rows(), before)
        return caught.exception

    # L2
    def test_rekey_from_this_sites_own_name_is_refused_and_deletes_nothing(self):
        self.save_as(OLD, _policy())
        self.copy_to_new()
        self.refused("No stored rules under 't-new.localhost'", from_site=NEW, actor="ops")
        self.assertEqual([r[0] for r in self.db.rows()], [NEW, OLD])

    def test_a_misspelt_on_conflict_is_refused(self):
        self.save_as(OLD, _policy(condition="discount_amount > 0"))
        self.copy_to_new("discount_amount > 5")
        code = _code(self.refused("confirm=", from_site=OLD, actor="ops"))
        self.refused("on_conflict must be", from_site=OLD, actor="ops", on_conflict="keep-current", confirm=code)

    def test_a_re_keyed_name_over_140_characters_is_refused(self):
        self.save_as(OLD, _policy(policy_id="P" * 130))
        self.refused("longer than 140 characters", from_site=OLD, actor="ops")

    # M3
    def test_keep_needs_the_code_from_the_refusal_and_a_changed_row_makes_it_stale(self):
        self.save_as(OLD, _policy(condition="discount_amount > 0"))
        self.copy_to_new("discount_amount > 5")
        shown = self.refused("condition_expr restored='discount_amount > 0' current='discount_amount > 5'",
                             from_site=OLD, actor="ops")
        code = _code(shown)
        for choice in ("keep_restored", "keep_current"):
            self.refused("confirm=", from_site=OLD, actor="ops", on_conflict=choice)
            self.refused("confirm=", from_site=OLD, actor="ops", on_conflict=choice, confirm="0" * 12)
        self.db.conn.execute("UPDATE `tabChange Engine Policy` SET required_role = 'Sales User' WHERE site_id = ?",
                             (OLD,))
        stale = self.refused("required_role restored='Sales User' current=None", from_site=OLD, actor="ops",
                             on_conflict="keep_restored", confirm=code)
        report = self.rekey(from_site=OLD, actor="ops", on_conflict="keep_restored", confirm=_code(stale))
        self.assertEqual(report["differing"], {self.PID: ["condition_expr", "required_role"]})

    def test_a_restored_rule_that_would_not_pass_as_a_new_rule_is_refused_before_any_write(self):
        self.save_as(OLD, _policy())
        self.save_as(OLD, _policy(policy_id="OTHER_RULE"))
        self.db.conn.execute("UPDATE `tabChange Engine Policy` SET condition_expr = '__import__(\"os\")' "
                             "WHERE policy_id = 'OTHER_RULE'")
        self.db.conn.execute("INSERT INTO `tabChange Engine Policy` (name, policy_id, site_id, doctype, policy_type, "
                             "governance_tier, condition_expr) VALUES ('x', 'TIER0_FAKE', ?, 'Sales Invoice', "
                             "'FIELD_CONSTRAINT', 1, 'discount_amount > 0')", (OLD,))
        self.db.conn.execute("INSERT INTO `tabChange Engine Policy` (name, policy_id, site_id, doctype, policy_type, "
                             "governance_tier, condition_expr) VALUES ('y', 'TIER_ZERO_ROW', ?, 'Sales Invoice', "
                             "'FIELD_CONSTRAINT', 0, 'discount_amount > 0')", (OLD,))
        error = self.refused("would not pass as a new rule", from_site=OLD, actor="ops")
        self.assertIn("'OTHER_RULE':", str(error))
        self.assertIn("'TIER0_FAKE':", str(error))
        self.assertIn("'TIER_ZERO_ROW': Only Tier 1", str(error))

    # L1
    def test_every_deleted_row_can_be_put_back_whole_from_the_audit(self):
        columns = [r[1] for r in self.db.conn.execute("PRAGMA table_info(`tabChange Engine Policy`)")]

        def whole():
            return {r["site_id"]: dict(r) for r in self.db.conn.execute("SELECT * FROM `tabChange Engine Policy`")}

        for choice in ("keep_current", "keep_restored"):
            with self.subTest(choice):
                for table in ("`tabChange Engine Policy`", "`tabChange Engine Policy Audit`"):
                    self.db.conn.execute(f"DELETE FROM {table}")
                self.save_as(OLD, _policy(condition="discount_amount > 0"))
                self.copy_to_new("discount_amount > 5")
                self.db.conn.execute("UPDATE `tabChange Engine Policy` SET created_by = 'owner-' || site_id, "
                                     "created_at = '2026-01-02 03:04:05', updated_by = 'editor', "
                                     "updated_at = '2026-02-03 04:05:06'")
                before = whole()
                code = _code(self.refused("confirm=", from_site=OLD, actor="ops"))
                self.rekey(from_site=OLD, actor="ops", on_conflict=choice, confirm=code)
                audit = self.store.get_audit_trail(policy_id=self.PID)[-1]
                lost = ({OLD: audit["payload_before"]} if choice == "keep_current"
                        else {NEW: audit["payload_before"]["replaced_current"]})
                for site, payload in lost.items():
                    self.assertEqual({c: payload[c] for c in columns}, before[site])

    # L3
    def test_the_three_rule_calls_give_the_plain_text_in_the_persons_language(self):
        import json
        from change_engine.api import endpoints
        from change_engine.guarded_apply import policy_enforcer
        from change_engine.guarded_apply.policy_enforcer import policy_catalog
        texts = json.loads(policy_enforcer._SITE_MISMATCH_COPY.read_text(encoding="utf-8"))["strings"]
        self.assertTrue(all(texts[k]["reviewed"] is False for k in ("refusal", "refusal_read", "unavailable")))
        original = endpoints.frappe
        self.addCleanup(setattr, endpoints, "frappe", original)
        self.addCleanup(policy_catalog.reset)
        admin = {"caller_roles": ["System Manager"]}
        calls = {
            "refusal_read": lambda: endpoints.get_runtime_policies(doctype="Sales Invoice", **admin),
            "refusal": lambda: endpoints.register_runtime_policy(_policy(), **admin),
            "refusal ": lambda: endpoints.unregister_runtime_policy(self.PID, doctype="Sales Invoice", **admin),
        }
        self.save_as(OLD, _policy())
        self.frappe.local.site = NEW
        shown = []

        def throw(text, exc):  # the double of frappe.throw: shows the text to the person, then raises
            shown.append(text)
            raise exc(text)

        for lang, want in (("ar", "ar"), ("ar-SA", "ar"), ("en", "en"), (None, "en")):
            endpoints.frappe = types.SimpleNamespace(local=types.SimpleNamespace(lang=lang), throw=throw)
            for key, call in calls.items():
                with self.subTest(lang=lang, call=key), self.assertLogs(level="ERROR"):
                    shown.clear()
                    with self.assertRaises(PolicyStoreError) as caught:
                        call()
                    self.assertEqual(shown, [texts[key.strip()][want]])
                    self.assertEqual(str(caught.exception), texts[key.strip()][want])
                    self.assertTrue(caught.exception.__suppress_context__)  # the raw error is not chained to it
        self.db.fail_on = "site_id <> %s"
        endpoints.frappe = types.SimpleNamespace(local=types.SimpleNamespace(lang="ar"))
        with self.assertLogs(level="ERROR"), self.assertRaises(PolicyStoreError) as caught:
            endpoints.get_runtime_policies(doctype="Sales Invoice", **admin)
        self.assertEqual(str(caught.exception), texts["unavailable"]["ar"])

    # L4
    def test_an_unusable_text_file_is_logged_once(self):
        from change_engine.guarded_apply import policy_enforcer
        original = policy_enforcer._SITE_MISMATCH_COPY
        self.addCleanup(setattr, policy_enforcer, "_SITE_MISMATCH_COPY", original)
        self.addCleanup(setattr, policy_enforcer, "_copy_problem_logged", False)
        policy_enforcer._copy_problem_logged = False
        policy_enforcer._SITE_MISMATCH_COPY = original.with_name("missing.json")
        mismatch = PolicySiteMismatchError(NEW, {OLD: 1})
        with self.assertLogs("change_engine.guarded_apply.policy_enforcer", "ERROR") as logged:
            self.assertEqual(policy_enforcer._store_refusal_reason(mismatch), policy_enforcer._GENERIC_STORE_REASON)
        self.assertIn("missing.json", logged.output[0])
        with self.assertNoLogs("change_engine.guarded_apply.policy_enforcer", "ERROR"):
            self.assertEqual(policy_enforcer._store_refusal_reason(mismatch), policy_enforcer._GENERIC_STORE_REASON)

    # L7
    def test_the_simulated_runtime_shows_a_moved_site(self):
        import os
        from unittest import mock
        from change_engine.adapter.simulated_frappe import SimulatedFrappeRuntime
        with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"}):
            sim = SimulatedFrappeRuntime()
        sim.ensure_site(NEW).rows.setdefault("tabChange Engine Policy", {})[f"{OLD}::{self.PID}"] = {
            "name": f"{OLD}::{self.PID}", "site_id": OLD, "policy_id": self.PID, "doctype": "Sales Invoice"}
        sim.init(NEW)
        store_module.frappe = sim  # the site comes from the runtime (tearDown puts the double back)
        store = PolicyStore(frappe_module=sim)
        with self.assertLogs("change_engine.guarded_apply.policy_store", "ERROR"):
            with self.assertRaises(PolicySiteMismatchError) as caught:
                store.get_policies(doctype="Sales Invoice")
            self.assertEqual(caught.exception.foreign_sites, {OLD: 1})
            with self.assertRaises(PolicySiteMismatchError):
                store.get_policy(self.PID)
        self.assertEqual(store._foreign_sites(NEW, doctype="ToDo"), {})
        self.assertEqual(store._foreign_sites(NEW, policy_id="OTHER_RULE"), {})
        self.assertEqual(sim.db.sql("SELECT site_id, COUNT(*) AS n FROM `tabChange Engine Policy` WHERE site_id <> %s "
                                    "GROUP BY site_id", (NEW,)), [(OLD, 1)])


class TestFixRound2(_Base):
    """#1033 review round 2: after a re-key every rule has its own name `site::policy_id`, in the table and in the
    audit, so a later save reaches only its own row; the confirm code covers every side; replaced rules are checked."""

    RULES = ("RULE_A", "RULE_B", "RULE_C")

    def rekey(self, **kwargs):
        self.frappe.local.site = NEW
        self.db.statements.clear()
        return store_module.rekey_site_policies(**kwargs)

    def refused(self, needle, **kwargs):
        before = self.db.rows()
        with self.assertRaises(PolicyStoreError) as caught:
            self.rekey(**kwargs)
        self.assertIn(needle, str(caught.exception))
        self.assertEqual(self.db.writes(), [], "refused before the first write")
        self.assertEqual(self.db.rows(), before)
        return caught.exception

    def own_names(self, conditions):
        return [(NEW, pid, f"{NEW}::{pid}", conditions[pid]) for pid in sorted(conditions)]

    def two_conflicts(self):
        for pid, n in (("RULE_A", 1), ("RULE_B", 2)):
            self.save_as(OLD, _policy(pid, condition=f"discount_amount > {n}"))
        self.copy_to_new("discount_amount > 50")
        return _code(self.refused("confirm=", from_site=OLD, actor="ops"))

    def test_three_rules_each_get_their_own_name_in_the_table_and_the_audit_and_a_save_reaches_only_its_row(self):
        conditions = {pid: f"discount_amount > {n}" for n, pid in enumerate(self.RULES, 1)}
        for pid in self.RULES:
            self.save_as(OLD, _policy(pid, condition=conditions[pid]))
        self.assertEqual(self.rekey(from_site=OLD, actor="ops")["rekeyed"], list(self.RULES))
        self.assertEqual(self.db.rows(), self.own_names(conditions))
        for pid in self.RULES:
            self.assertEqual(self.store.get_audit_trail(policy_id=pid)[-1]["payload_after"]["name"], f"{NEW}::{pid}")
        self.save_as(NEW, _policy("RULE_A", condition="discount_amount > 99"))
        self.assertEqual(self.db.rows(), self.own_names({**conditions, "RULE_A": "discount_amount > 99"}))

    def test_an_identical_row_then_a_new_one(self):
        self.save_as(OLD, _policy("RULE_A", condition="discount_amount > 1"))
        self.save_as(OLD, _policy("RULE_B", condition="discount_amount > 2"))
        self.copy_to_new()
        self.db.conn.execute("DELETE FROM `tabChange Engine Policy` WHERE site_id = ? AND policy_id = 'RULE_B'", (NEW,))
        report = self.rekey(from_site=OLD, actor="ops")
        self.assertEqual((report["dropped_identical"], report["rekeyed"]), (["RULE_A"], ["RULE_B"]))
        self.assertEqual(self.db.rows(), self.own_names({"RULE_A": "discount_amount > 1", "RULE_B": "discount_amount > 2"}))

    def test_two_replaced_conflicts(self):
        report = self.rekey(from_site=OLD, actor="ops", on_conflict="keep_restored", confirm=self.two_conflicts())
        self.assertEqual(report["replaced_current"], ["RULE_A", "RULE_B"])
        self.assertEqual(self.db.rows(), self.own_names({"RULE_A": "discount_amount > 1", "RULE_B": "discount_amount > 2"}))

    def assert_stale_after(self, statement, params):
        code = self.two_conflicts()
        self.db.conn.execute(statement, params)
        for choice in ("keep_restored", "keep_current"):
            self.refused("confirm=", from_site=OLD, actor="ops", on_conflict=choice, confirm=code)

    def test_the_code_is_stale_after_a_revision_only_change(self):
        self.assert_stale_after("UPDATE `tabChange Engine Policy` SET revision = 7 WHERE site_id = ? "
                                "AND policy_id = 'RULE_A'", (NEW,))

    def test_the_code_is_stale_after_a_change_on_the_current_side(self):
        self.assert_stale_after("UPDATE `tabChange Engine Policy` SET required_role = 'Sales User' WHERE site_id = ? "
                                "AND policy_id = 'RULE_A'", (NEW,))

    def test_the_code_is_stale_after_a_change_of_the_second_conflict(self):
        self.assert_stale_after("UPDATE `tabChange Engine Policy` SET condition_expr = 'discount_amount > 3' "
                                "WHERE site_id = ? AND policy_id = 'RULE_B'", (OLD,))

    def test_an_invalid_restored_rule_replacing_a_current_one_is_refused(self):
        self.save_as(OLD, _policy("RULE_A", condition="discount_amount > 1"))
        self.copy_to_new("discount_amount > 50")
        self.db.conn.execute("UPDATE `tabChange Engine Policy` SET condition_expr = '__import__(\"os\")' "
                             "WHERE site_id = ?", (OLD,))
        code = _code(self.refused("confirm=", from_site=OLD, actor="ops"))
        error = self.refused("would not pass as a new rule", from_site=OLD, actor="ops", on_conflict="keep_restored",
                             confirm=code)
        self.assertIn("'RULE_A':", str(error))

    def test_both_reads_of_the_rekey_lock_their_rows(self):
        self.save_as(OLD, _policy("RULE_A"))
        self.rekey(from_site=OLD, actor="ops")
        reads = [q for q in self.db.statements if q.startswith("SELECT name, policy_id, revision")]
        self.assertEqual(len(reads), 2)
        for query in reads:
            self.assertTrue(query.rstrip().endswith("FOR UPDATE"), query)

    def test_the_refusal_lists_rules_that_move_in_as_they_are_and_the_code_covers_them(self):
        self.two_conflicts()
        self.save_as(OLD, _policy("RULE_C", condition="discount_amount > 3"))
        with self.assertRaises(PolicyStoreError) as caught:
            self.rekey(from_site=OLD, actor="ops")
        code = _code(caught.exception)
        self.assertIn("Restored rules this site does not have, which move in as they are: 'RULE_C'.",
                      str(caught.exception))
        self.db.conn.execute("UPDATE `tabChange Engine Policy` SET condition_expr = 'discount_amount > 4' "
                             "WHERE site_id = ? AND policy_id = 'RULE_C'", (OLD,))
        self.refused("confirm=", from_site=OLD, actor="ops", on_conflict="keep_current", confirm=code)

    def test_the_report_names_other_old_site_ids_that_are_left(self):
        third = "t-third.localhost"
        self.save_as(OLD, _policy("RULE_A"))
        self.save_as(third, _policy("RULE_T"))
        report = self.rekey(from_site=OLD, actor="ops")
        self.assertEqual(report["other_sites_left"], {third: 1})
        with self.assertRaises(PolicySiteMismatchError):
            self.store.get_policies(doctype="Sales Invoice")

    def test_the_simulated_runtime_resolves_a_save_as_the_database_does(self):
        import os
        from unittest import mock
        from change_engine.adapter.simulated_frappe import SimulatedFrappeRuntime
        with mock.patch.dict(os.environ, {"CHANGE_ENGINE_ENV": "test"}):
            sim = SimulatedFrappeRuntime()
        sim.ensure_site(NEW)
        sim.init(NEW)
        table = "`tabChange Engine Policy`"
        insert = f"INSERT INTO {table} (name, site_id, policy_id, condition_expr) VALUES (%s, %s, %s, %s)"
        upsert = insert + " ON DUPLICATE KEY UPDATE condition_expr = VALUES(condition_expr)"
        sim.db.sql(insert, (f"{NEW}::RULE_C", NEW, "RULE_A", "a"))  # names as the faulty re-key left them
        sim.db.sql(insert, (f"{NEW}::RULE_A", NEW, "RULE_B", "b"))
        with self.assertRaises(RuntimeError):
            sim.db.sql(insert, (f"{NEW}::RULE_A", NEW, "RULE_X", "x"))
        sim.db.sql(upsert, (f"{NEW}::RULE_A", NEW, "RULE_A", "99"))  # the primary key decides, as in MariaDB
        sim.db.sql(upsert, (f"{NEW}::RULE_Q", NEW, "RULE_A", "a2"))  # else (site_id, policy_id)
        rows = sim.ensure_site(NEW).rows["tabChange Engine Policy"]
        self.assertEqual(sorted((r["name"], r["policy_id"], r["condition_expr"]) for r in rows.values()),
                         [(f"{NEW}::RULE_A", "RULE_B", "99"), (f"{NEW}::RULE_C", "RULE_A", "a2")])

def _site_file(sites_path, site, text):
    os.makedirs(os.path.join(sites_path, site), exist_ok=True)
    with open(os.path.join(sites_path, site, "site_config.json"), "w", encoding="utf-8") as fh:
        fh.write(text)


class TestWhoseDatabase(_Base):
    """ERP-022 #1033 finding 3 and #1052 seam 8: the move never takes a live company's rules, and the log line and the
    operator's screen say what to check first and why it stopped."""

    def _fresh(self):
        """A new database and sites folder in the same test (setUp again would lose the saved singleton)."""
        self.db, self.sites_path = _Db(), tempfile.mkdtemp(prefix="erp022-rekey-")
        self.addCleanup(shutil.rmtree, self.sites_path, True)
        self.frappe.db = self.db
        self.frappe.local = types.SimpleNamespace(site=OLD, sites_path=self.sites_path,
                                                  conf=types.SimpleNamespace(db_name="db_new"))
        _site_file(self.sites_path, NEW, json.dumps({"db_name": "db_new"}))
        self.store = store_module.policy_store = PolicyStore(frappe_module=self.frappe)

    def _old_site_file(self, text):
        _site_file(self.sites_path, OLD, text)

    def _rekey(self):
        self.save_as(OLD, _policy())
        self.frappe.local.site = NEW
        self.db.statements.clear()
        return store_module.rekey_site_policies(from_site=OLD, actor="ops")

    def test_an_old_site_still_here_on_this_same_database_is_refused_before_any_write(self):
        self._old_site_file(json.dumps({"db_name": "db_new", "db_password": "dummy-s3cret"}))
        with self.assertRaises(PolicyStoreError) as caught:
            self._rekey()
        self.assertIn("names this same database", str(caught.exception))
        self.assertIn("case: another tenant's copy", str(caught.exception))
        self.assertNotIn("s3cret", str(caught.exception))
        self.assertEqual((self.db.writes(), [r[0] for r in self.db.rows()]), ([], [OLD]))

    def test_an_old_site_whose_file_names_this_database_in_other_capitals_is_refused(self):
        """#1130 fix round 1: compared without case, as the setup script's look does (a server may fold case)."""
        self._old_site_file(json.dumps({"db_name": "DB_NEW"}))
        self.assertIn("names this same database", self._refused())

    def test_an_old_site_on_another_database_or_gone_goes_on(self):
        self.assertEqual(self._rekey()["rekeyed"], ["DISCOUNT_BEFORE_VAT_SALES_INVOICE"])  # renamed: no folder left
        self._fresh()
        self._old_site_file(json.dumps({"db_name": "db_old"}))  # restored into a new database
        self.assertEqual(self._rekey()["rekeyed"], ["DISCOUNT_BEFORE_VAT_SALES_INVOICE"])

    def test_when_it_cannot_be_told_nothing_moves(self):
        cases = ("unreadable", "not an object", "no sites folder", "no database name", "old folder without its file",
                 "old site a dangling link", "old file without a database name", "own file missing",
                 "own file names another database", "old file a pipe")
        for case in cases:
            with self.subTest(case):
                self._fresh()
                if case == "unreadable":
                    self._old_site_file("{not json")
                elif case == "not an object":
                    self._old_site_file("[]")
                elif case == "no sites folder":
                    self.frappe.local.sites_path = None
                elif case == "no database name":
                    self.frappe.local.conf = types.SimpleNamespace(db_name=None)
                elif case == "old folder without its file":
                    os.makedirs(os.path.join(self.sites_path, OLD))  # half a restore
                elif case == "old site a dangling link":
                    os.symlink(os.path.join(self.sites_path, "gone"), os.path.join(self.sites_path, OLD))
                elif case == "old file without a database name":
                    self._old_site_file(json.dumps({"db_password": "dummy"}))
                elif case == "own file missing":
                    os.remove(os.path.join(self.sites_path, NEW, "site_config.json"))
                elif case == "old file a pipe":
                    os.makedirs(os.path.join(self.sites_path, OLD))
                    os.mkfifo(os.path.join(self.sites_path, OLD, "site_config.json"))  # open() would wait
                else:
                    _site_file(self.sites_path, NEW, json.dumps({"db_name": "db_other"}))
                with self.assertRaises(PolicyStoreError):
                    self._rekey()
                self.assertEqual(self.db.writes(), [])

    def _refused(self, from_site=OLD):
        """The move refuses before any write and the rows stay under the old id; returns the message."""
        with self.assertRaises(PolicyStoreError) as caught:
            if from_site == OLD:
                self._rekey()
            else:
                self.save_as(from_site, _policy())
                self.frappe.local.site = NEW
                self.db.statements.clear()
                store_module.rekey_site_policies(from_site=from_site, actor="ops")
        self.assertEqual(self.db.writes(), [])
        self.assertEqual([r[0] for r in self.db.rows()], [from_site])
        self._refused_message = str(caught.exception)
        return self._refused_message

    def test_another_live_site_here_on_this_same_database_is_refused(self):
        """#1130 read F8, the reader's case: company A was renamed (no OLD folder) and its file names this database;
        this site's file is a copy of A's. The move would take A's live rules: refused, naming A's folder."""
        for named in ("db_new", "DB_New"):  # compared without case, as the setup script's look does
            with self.subTest(named):
                self._fresh()
                _site_file(self.sites_path, "a-live-renamed.localhost",
                           json.dumps({"db_name": named, "db_password": "dummy-s3cret"}))
                message = self._refused()
                self.assertIn("'a-live-renamed.localhost' is another site here", message)
                self.assertIn("names this same database", message)
                self.assertIn("case: another tenant's copy", message)
                self.assertNotIn("s3cret", message)

    def test_a_normal_bench_still_goes_on(self):
        """Plain files, the assets link and folder without a settings file, and another site on its own database."""
        real_assets = tempfile.mkdtemp(prefix="erp022-assets-")
        self.addCleanup(shutil.rmtree, real_assets, True)
        os.symlink(real_assets, os.path.join(self.sites_path, "assets"))
        os.makedirs(os.path.join(self.sites_path, "archived-notes"))
        for name in ("apps.txt", "common_site_config.json", "currentsite.txt"):
            with open(os.path.join(self.sites_path, name), "w", encoding="utf-8") as fh:
                fh.write('{"db_name": "db_new"}' if name == "common_site_config.json" else "x")
        _site_file(self.sites_path, "b-other.localhost", json.dumps({"db_name": "db_other"}))
        self.assertEqual(self._rekey()["rekeyed"], ["DISCOUNT_BEFORE_VAT_SALES_INVOICE"])

    def test_another_site_whose_file_cannot_be_read_is_a_refusal_naming_it(self):
        cases = ("not json", "not an object", "no database name", "a database name that is no text",
                 "settings file is a folder", "settings file is a pipe", "settings file too large",
                 "a link to nothing")
        for case in cases:
            with self.subTest(case):
                self._fresh()
                other = os.path.join(self.sites_path, "c-odd.localhost")
                text = {"not json": "{nope", "not an object": "[]", "no database name": '{"db_password": "dummy-s3cret"}',
                        "a database name that is no text": '{"db_name": 7, "db_password": "dummy-s3cret"}',
                        "settings file too large": json.dumps({"db_name": "db_x", "db_password": "dummy-s3cret"})}
                if case in text:
                    _site_file(self.sites_path, "c-odd.localhost", text[case])
                elif case == "settings file is a folder":
                    os.makedirs(os.path.join(other, "site_config.json"))
                elif case == "settings file is a pipe":
                    os.makedirs(other)
                    os.mkfifo(os.path.join(other, "site_config.json"))  # open() would wait for a writer
                else:
                    os.symlink(os.path.join(self.sites_path, "gone"), other)
                with unittest.mock.patch.object(store_module, "_MAX_SETTINGS_BYTES",
                                                30 if case == "settings file too large" else 1024 * 1024):
                    message = self._refused()
                self.assertIn("'c-odd.localhost'", message)
                self.assertIn("nothing was changed", message)
                self.assertNotIn("s3cret", message)

    def test_another_site_whose_file_cannot_be_looked_at_is_a_refusal_naming_it(self):
        """#1130 fix round 1: only a certain "no such file" makes a folder no site; any other error looking at its
        settings file (here a permission error on a live company's file that names this database) refuses."""
        _site_file(self.sites_path, "d-live.localhost", json.dumps({"db_name": "db_new"}))
        real_lstat = os.lstat
        conf = os.path.join(self.sites_path, "d-live.localhost", "site_config.json")

        def lstat(path, *args, **kwargs):
            if os.fspath(path) == conf:
                raise PermissionError("denied")
            return real_lstat(path, *args, **kwargs)
        with unittest.mock.patch.object(store_module.os, "lstat", side_effect=lstat):
            message = self._refused()
        self.assertIn("'d-live.localhost' in the sites folder", message)

    def test_a_sites_folder_too_large_or_that_cannot_be_listed_is_a_refusal(self):
        for case in ("too many entries", "cannot be listed"):
            with self.subTest(case):
                self._fresh()
                for i in range(3):
                    _site_file(self.sites_path, f"s{i}.localhost", json.dumps({"db_name": f"db_{i}"}))
                if case == "too many entries":
                    with unittest.mock.patch.object(store_module, "_MAX_SITE_ENTRIES", 2):
                        message = self._refused()
                    self.assertIn("More than 2 entries", message)
                else:
                    with unittest.mock.patch.object(store_module.os, "scandir", side_effect=PermissionError("no")):
                        message = self._refused()
                    self.assertEqual(message, "Cannot tell whose database this is; nothing was changed")

    def test_a_look_at_the_old_folder_that_fails_otherwise_is_a_refusal(self):
        """#1130 read F6: an error other than "no such file" when looking at the old folder is no rename."""
        real_lstat, old_path = os.lstat, os.path.join(self.sites_path, OLD)

        def lstat(path, *args, **kwargs):
            if os.fspath(path) == old_path:
                raise PermissionError("denied")
            return real_lstat(path, *args, **kwargs)
        with unittest.mock.patch.object(store_module.os, "lstat", side_effect=lstat):
            message = self._refused()
        self.assertEqual(message, "Cannot tell whose database this is; nothing was changed")

    def test_an_old_site_id_that_is_a_path_is_refused(self):
        """#1130 read F6: an old site id with a path separator, or `..`, never reaches the sites folder."""
        for from_site in ("a/b.localhost", "..", "a\\b.localhost"):
            with self.subTest(from_site):
                self._fresh()
                self.assertEqual(self._refused(from_site), "Cannot tell whose database this is; nothing was changed")

    def test_the_operators_command_ends_with_the_refusal_not_a_name_error(self):
        self.save_as(OLD, _policy())
        self.frappe.local.site = NEW
        from contextlib import redirect_stderr
        from io import StringIO
        err = StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            store_module.rekey_site_policies_command(from_site=OLD, actor="  ")
        self.assertEqual(caught.exception.code, 1)
        self.assertIsNone(caught.exception.__cause__)
        self.assertTrue(err.getvalue().startswith("Refused: Name the operator"), err.getvalue())
        self.assertEqual(store_module.rekey_site_policies_command(from_site=OLD, actor="ops")["rekeyed"],
                         ["DISCOUNT_BEFORE_VAT_SALES_INVOICE"])

    def test_the_log_line_says_to_check_whose_database_it_is_first(self):
        self.save_as(OLD, _policy())
        self.frappe.local.site = NEW
        with self.assertRaises(PolicySiteMismatchError), \
                self.assertLogs("change_engine.guarded_apply.policy_store", "ERROR") as logged:
            self.store.get_policies(doctype="Sales Invoice")
        line = logged.output[0]
        self.assertIn("first make sure this database belongs to this company", line)
        self.assertIn("case: another tenant's copy", line)
        self.assertLess(line.index("first make sure"), line.index("rekey_site_policies_command"))

    # Review 6530812409 Low 1: two harmless layouts no longer refuse; everything that could be a site still does.
    def _looked_at_as(self, folder, uid=None, unreadable=True):
        """os.lstat as the bench user sees it: the settings file inside `folder` cannot be looked at (when `unreadable`),
        and `folder` itself has owner `uid` (when given)."""
        real_lstat = os.lstat
        folder_path = os.path.join(self.sites_path, folder)

        def lstat(path, *args, **kwargs):
            path = os.fspath(path)
            if unreadable and path == os.path.join(folder_path, "site_config.json"):
                raise PermissionError("denied")
            st = real_lstat(path, *args, **kwargs)
            if uid is not None and path == folder_path:
                fields = list(st[:10])
                fields[4] = uid
                st = os.stat_result(fields)
            return st
        return unittest.mock.patch.object(store_module.os, "lstat", side_effect=lstat)

    def test_a_root_owned_lost_and_found_that_cannot_be_read_goes_on(self):
        os.makedirs(os.path.join(self.sites_path, "lost+found"))
        with self._looked_at_as("lost+found", uid=0):
            self.assertEqual(self._rekey()["rekeyed"], ["DISCOUNT_BEFORE_VAT_SALES_INVOICE"])

    def test_any_other_folder_that_cannot_be_looked_at_still_refuses(self):
        cases = ("lost+found owned by another user", "lost+found a link to a folder", "another name owned by root",
                 "lost+found readable and naming this database")
        for case in cases:
            with self.subTest(case):
                self._fresh()
                name = "x-hidden.localhost" if case.startswith("another name") else "lost+found"
                path = os.path.join(self.sites_path, name)
                if case == "lost+found a link to a folder":
                    target = tempfile.mkdtemp(prefix="erp022-lf-")
                    self.addCleanup(shutil.rmtree, target, True)
                    os.symlink(target, path)
                else:
                    os.makedirs(path)
                if case.endswith("naming this database"):
                    _site_file(self.sites_path, name, json.dumps({"db_name": "db_new"}))
                    with self._looked_at_as(name, uid=0, unreadable=False):
                        message = self._refused()
                    self.assertIn("'lost+found' is another site here", message)
                    continue
                with self._looked_at_as(name, uid=(os.getuid() or 1000) if "another user" in case else 0):
                    message = self._refused()
                self.assertIn(f"{name!r} in the sites folder is a site whose settings file cannot be read", message)

    def test_a_link_to_this_sites_own_folder_is_no_other_site(self):
        """A domain alias: compared by the resolved folder (device and inode), never by name."""
        os.symlink(os.path.join(self.sites_path, NEW), os.path.join(self.sites_path, "www.new-alias.localhost"))
        os.symlink(NEW, os.path.join(self.sites_path, "rel-alias.localhost"))  # a relative link resolves the same
        self.assertEqual(self._rekey()["rekeyed"], ["DISCOUNT_BEFORE_VAT_SALES_INVOICE"])

    def test_a_link_to_another_sites_folder_or_to_nothing_still_refuses(self):
        for case in ("another site's folder", "nothing", "a copy of this site's folder"):
            with self.subTest(case):
                self._fresh()
                link = os.path.join(self.sites_path, "e-alias.localhost")
                if case == "another site's folder":  # kept outside, so only the link can name it
                    other = tempfile.mkdtemp(prefix="erp022-other-")
                    self.addCleanup(shutil.rmtree, other, True)
                    _site_file(other, "a-live.localhost", json.dumps({"db_name": "db_new"}))
                    os.symlink(os.path.join(other, "a-live.localhost"), link)
                    expected = "is another site here"
                elif case == "nothing":
                    os.symlink(os.path.join(self.sites_path, "gone"), link)
                    expected = "is a link to nothing"
                else:  # same name of database, same text, another folder: told by the folder, not the content
                    copy = tempfile.mkdtemp(prefix="erp022-copy-")
                    self.addCleanup(shutil.rmtree, copy, True)
                    shutil.copy(os.path.join(self.sites_path, NEW, "site_config.json"), copy)
                    os.symlink(copy, link)
                    expected = "is another site here"
                self.assertIn(expected, self._refused())
                self.assertIn("'e-alias.localhost'", self._refused_message)

    def test_a_link_counts_as_an_alias_only_when_this_sites_own_folder_is_a_real_folder(self):
        """With this site's folder itself a link, no other link is taken for an alias: both may point at a live
        company's folder elsewhere."""
        elsewhere = tempfile.mkdtemp(prefix="erp022-elsewhere-")
        self.addCleanup(shutil.rmtree, elsewhere, True)
        shutil.move(os.path.join(self.sites_path, NEW), os.path.join(elsewhere, "company"))
        os.symlink(os.path.join(elsewhere, "company"), os.path.join(self.sites_path, NEW))
        os.symlink(os.path.join(elsewhere, "company"), os.path.join(self.sites_path, "a-live.localhost"))
        self.assertIn("'a-live.localhost' is another site here", self._refused())

    def test_an_old_site_id_that_links_to_this_sites_folder_still_refuses(self):
        """Left as it was: requests under the old name may still read the old id's rows."""
        os.symlink(os.path.join(self.sites_path, NEW), os.path.join(self.sites_path, OLD))
        self.assertIn(f"{OLD!r} is still a site here", self._refused())


if __name__ == "__main__":
    unittest.main()
