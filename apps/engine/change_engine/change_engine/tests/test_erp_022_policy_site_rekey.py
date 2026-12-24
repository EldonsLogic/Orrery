"""ERP-022 run finding 1: a site restored, cloned or renamed under another name must not lose its stored rules silently.

Each site has its own database, so stored rule rows under another site id mean the database came from another site.
Reads that need a stored rule are refused until an operator re-keys the rows with `rekey_site_policies`.
"""
import re
import sqlite3
import types
import unittest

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

    def sql(self, query, values=(), as_dict=False):
        if self.fail_on and self.fail_on in query:
            raise RuntimeError("disk full")
        if not self.conn.in_transaction:
            self.conn.execute("BEGIN")
        text = query.replace(" FOR UPDATE", "").replace("%s", "?")
        text = re.sub(r"VALUES\((\w+)\)", r"excluded.\1", text.replace(
            "ON DUPLICATE KEY UPDATE", "ON CONFLICT(site_id, policy_id) DO UPDATE SET"))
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
        self.frappe = types.SimpleNamespace(db=self.db, local=types.SimpleNamespace(site=OLD))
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


class TestRekey(_Base):
    def rekey(self, **kwargs):
        self.frappe.local.site = NEW
        return store_module.rekey_site_policies(**kwargs)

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
        self.assertIn("DISCOUNT_BEFORE_VAT_SALES_INVOICE (condition_expr)", str(caught.exception))
        self.assertEqual(len(self.db.rows()), 2)
        report = self.rekey(from_site=OLD, actor="ops", on_conflict="keep_restored")
        self.assertEqual(report["replaced_current"], ["DISCOUNT_BEFORE_VAT_SALES_INVOICE"])
        audit = self.store.get_audit_trail(policy_id="DISCOUNT_BEFORE_VAT_SALES_INVOICE")[-1]
        self.assertEqual(audit["action"], "REKEY_REPLACED_CURRENT")
        self.assertEqual(audit["payload_before"]["replaced_current"]["condition_expr"], "discount_amount > 5")
        self.assertEqual(audit["payload_after"]["condition_expr"], "discount_amount > 0")
        self.assertEqual(self.db.rows(), [(NEW, "DISCOUNT_BEFORE_VAT_SALES_INVOICE",
                                           f"{NEW}::DISCOUNT_BEFORE_VAT_SALES_INVOICE", "discount_amount > 0")])

    def test_keep_current_drops_the_restored_copy(self):
        self.save_as(OLD, _policy(condition="discount_amount > 0"))
        self.copy_to_new("discount_amount > 5")
        report = self.rekey(from_site=OLD, actor="ops", on_conflict="keep_current")
        self.assertEqual(report["dropped_restored"], ["DISCOUNT_BEFORE_VAT_SALES_INVOICE"])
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
        with self.assertRaises(PolicyStoreError):
            store_module.rekey_site_policies(from_site=OLD, actor="ops")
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
        report = store_module.rekey_site_policies(from_site=OLD, actor="ops", on_conflict="keep_restored")
        self.assertEqual(report["inactive_after"], ["DISCOUNT_BEFORE_VAT_SALES_INVOICE"])
        self.assertEqual(self.db.conn.execute("SELECT revision FROM `tabChange Engine Policy`").fetchall()[0][0], 5)
        audit = self.store.get_audit_trail(policy_id="DISCOUNT_BEFORE_VAT_SALES_INVOICE")[-1]
        self.assertEqual((audit["revision"], audit["payload_before"]["revision"]), (5, 1))


if __name__ == "__main__":
    unittest.main()
