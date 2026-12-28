"""DSC-024 acceptance, machine-checked: every x-validator-rules entry of connector-messaging 0.3.0 and every MSG code
of its section 9 catalog maps to at least one test of this suite that exists. A contract change that adds a rule or a
code fails here until a test covers it."""
import re
from pathlib import Path

import msg_world  # noqa: F401  (puts the connector on sys.path)
from messaging_connector.contract import SCHEMA

HERE = Path(__file__).resolve().parent
DOC = (HERE.parents[2] / "contracts" / "connector-messaging.md").read_text(encoding="utf-8")
TESTS = set()
for p in HERE.glob("test_msg_*.py"):
    TESTS |= set(re.findall(r"^def (test_[a-z0-9_]+)\(", p.read_text(encoding="utf-8"), re.M))

RULE_TESTS = {
    0: ["test_payload_text_never_sets_the_tenant"],
    1: ["test_msg_011_second_tenant_binding"],
    2: ["test_msg_002_unbound_account_dropped_per_entry", "test_msg_016_path_secret_body_account_must_be_the_stored_one",
        "test_review2_h1_a_bad_entry_never_blocks_another_tenants_stop",
        "test_review2_h1_a_malformed_entry_or_odd_id_beside_a_stop",
        "test_review2_h1_an_unexpected_error_in_one_entry_lets_the_others_finish",
        "test_review2_m1_every_drop_is_alerted_and_audited"],
    3: ["test_msg_010_staff_number_inbound_and_send"],
    4: ["test_ledger_refuses_a_tenant_path_writing_contact_capture"],
    5: ["test_keyword_opt_in_by_webhook_grants_in_the_number_country_only",
        "test_messenger_and_undated_sms_opt_ins_are_refused",
        "test_review2_m4_country_is_per_number"],
    6: ["test_msg_014_capability_secret_of_another_tenant", "test_same_secret_for_token_and_webhook_is_refused",
        "test_only_the_send_worker_reads_the_token"],
    7: ["test_msg_014_cross_tenant_refs"],
    8: ["test_msg_015_send_binding"],
    9: ["test_msg_006_blocked_conversation", "test_msg_006_stop_by_webhook_blocks_marketing_and_reply",
        "test_marketing_only_revoke_leaves_a_service_reply"],
    10: ["test_production_capability_is_held", "test_v030_no_real_instagram_account_before_its_open_points_are_closed"],
    11: ["test_msg_003_reply_after_the_window", "test_msg_003_reply_with_no_window"],
    12: ["test_msg_004_template_language_not_approved", "test_msg_005_no_consent",
         "test_msg_006_whatsapp_stop_blocks_sms_marketing_only"],
    13: ["test_chain_refuses", "test_ledger_sets_recorded_at_and_appends_tenant_grant"],
    14: ["test_chain_refuses", "test_ledger_refuses_a_tenant_path_writing_contact_capture"],
    15: ["test_a_stop_stands_under_a_later_tenant_revoke_and_only_the_contact_lifts_it"],
    16: ["test_chain_refuses", "test_old_stop_cannot_end_a_later_contact_grant_but_tenant_grants_never_make_a_stop_stale"],
    17: ["test_stop_scope", "test_whatsapp_stop_appends_one_revoke_per_key",
        "test_review2_h2_a_stop_reaches_every_contact_holding_the_number"],
    18: ["test_keyword_grant_binding", "test_messenger_and_undated_sms_opt_ins_are_refused",
         "test_path_secret_callback_may_revoke_but_never_grant",
        "test_review2_m3_ledger_append_guards_itself"],
    19: ["test_keyword_grant_binding", "test_keyword_opt_in_by_webhook_grants_in_the_number_country_only"],
    20: ["test_fixture_hashes_are_reproduced", "test_payload_mismatch_voids_confirmation",
        "test_review2_l2_a_colleague_cannot_void_a_confirmation_or_approval"],
    21: ["test_agent_draft_needs_the_envelope_and_a_human_sender"],
    22: ["test_untainted_send_to_a_thread_with_inbound_is_refused",
        "test_review2_m7_agent_draft_is_tainted_unless_the_envelope_says_false"],
    23: ["test_auto_reply_is_refused_while_risk_class_is_null"],
    24: ["test_window_comes_from_provider_time_capped_at_receipt", "test_sms_never_opens_a_window",
        "test_review2_window_a_stop_opens_nothing_and_an_older_message_moves_nothing"],
    25: ["test_old_and_future_messages_are_dropped_but_an_old_stop_still_revokes", "test_old_status_is_dropped"],
    26: ["test_retention_must_cover_the_age_limit"],
    27: ["test_timestamp_format_fails_closed", "test_bad_whatsapp_timestamp_is_dropped"],
    28: ["test_path_secret_callback_may_revoke_but_never_grant"],
    29: ["test_msg_001_entry_for_an_account_verified_by_another_method"],
    30: ["test_null_provider_time_only_from_an_undated_sms_source", "test_undated_sms_stop_is_recorded_with_null_time"],
    31: ["test_whatsapp_stop_appends_one_revoke_per_key", "test_ledger_refuses_a_tenant_path_writing_contact_capture"],
    32: ["test_times_are_utc_z_and_compared_as_instants"],
    33: ["test_msg_013_status_of_another_tenants_send", "test_msg_013_status_for_no_send_is_dropped_after_expiry",
        "test_review2_l5_late_failure_never_replaces_delivered_or_read"],
    34: ["test_status_replay_is_dropped_and_meter_once", "test_meter_is_emitted_once_per_message"],
    35: ["test_status_before_registration_is_parked_then_applied_once", "test_registration_before_status_applies_directly",
         "test_two_parked_statuses_are_both_applied_and_order_keeps_the_highest",
         "test_parked_row_survives_a_sweep_before_its_expiry",
        "test_review2_parked_rows_per_account_are_capped",
        "test_review2_l9_a_parked_status_dropped_at_registration_is_alerted"],
    36: ["test_in_memory_dedup_store_is_refused", "test_lost_store_stops_inbound_processing", "test_dedup_key_is_unique",
        "test_review2_m5_a_lost_store_is_refused_after_a_restart",
        "test_review2_m6_a_stop_seen_before_its_revokes_is_applied_on_the_retry"],
    37: ["test_undated_stop_replay_after_dedup_expiry_compares_as_its_first_receipt"],
    38: ["test_auto_reply_checks"],
    39: ["test_batch_membership"],
    40: ["test_batch_membership", "test_marketing_needs_step_up",
        "test_review2_l8_approval_is_live_human_and_from_another_user"],
    41: ["test_inbound_object_is_untrusted_sanitised_and_schema_valid"],
    42: ["test_inbound_object_is_untrusted_sanitised_and_schema_valid", "test_fixture_hashes_are_reproduced"],
    43: ["test_msg_016_connect_checks_the_provider_account",
        "test_review2_l3_connect_checks_the_token_ref_before_reading_it"],
    44: ["test_rotated_token_to_the_same_account_is_rechecked_and_sends", "test_old_credential_check_is_rechecked",
         "test_msg_016_send_after_rotation_to_another_account"],
    45: ["test_msg_016_path_secret_body_account_must_be_the_stored_one",
         "test_msg_016_webhook_account_differs_from_credential_check"],
    46: ["test_msg_012_not_on_allowlist"],
    47: ["test_msg_013_unknown_event_types", "test_msg_013_unknown_value_key_and_status",
        "test_review2_m1_every_drop_is_alerted_and_audited"],
    48: ["test_send_to_an_unknown_or_unverified_contact_is_refused"],
    49: ["test_v030_a_withdrawal_removes_the_words_and_keeps_the_proof",
         "test_v030_a_withdrawal_is_honoured_whatever_its_time",
         "test_v030_a_withdrawal_is_no_repeat_of_its_message_and_its_own_repeat_records_nothing",
         "test_v030_a_withdrawal_reaches_only_its_own_account_and_message",
         "test_v030_a_withdrawal_reaches_only_its_own_tenant",
         "test_v030_a_failure_at_any_step_of_a_withdrawal_is_finished_by_the_repeat",
         "test_v030_a_withdrawal_is_marked_seen_after_its_audit_line",
         "test_v030_after_a_failure_and_a_repeat_the_deletion_names_the_message_that_was_handed_on",
         "test_v030_a_whatsapp_message_has_one_record_after_a_failure_and_a_repeat_too",
         "test_v030_a_repeated_stop_adds_no_second_record_and_a_replay_brings_no_words_back",
         "test_v030_only_the_same_message_of_the_same_person_takes_up_a_record",
         "test_v030_a_record_of_another_tenant_is_never_taken_up",
         "test_v030_a_repeated_withdrawal_is_handed_on_again_and_audited_once",
         "test_v030_whoever_holds_a_copy_can_ask_whether_the_message_was_withdrawn",
         "test_v030_a_deletion_whose_object_is_refused_still_erases_and_is_repeated",
         "test_v030_somebody_else_cannot_withdraw_a_message", "test_v030_a_withdrawal_that_names_nobody_erases_nothing",
         "test_v030_a_mark_that_is_no_boolean_is_unknown_and_erases_nothing",
         "test_v030_a_deletion_of_our_own_message_leaves_no_mark_and_no_object",
         "test_v030_the_audit_line_names_the_message_when_its_withdrawal_came_first",
         "test_v030_the_same_ordinary_ids_at_three_accounts_are_three_messages",
         "test_v030_a_withdrawal_with_a_blank_message_id_erases_nothing_and_leaves_no_mark"],
    50: ["test_v030_both_arrival_orders_end_the_same",
         "test_v030_the_mark_holds_no_name_and_goes_with_the_repeat_list",
         "test_v030_the_mark_outlives_every_message_that_could_still_be_taken",
         "test_v030_a_message_that_lands_while_its_withdrawal_is_written_loses_its_words",
         "test_v030_the_purge_waits_for_the_longest_period_of_any_account",
         "test_v030_a_withdrawal_or_a_stop_at_one_account_holds_back_nothing_at_another",
         "test_v030_somebody_elses_withdrawal_that_came_first_reaches_nothing_either",
         "test_v030_an_old_store_file_gets_the_new_table_and_a_lost_one_is_refused"],
    51: ["test_v030_a_withdrawn_stop_stays_a_stop", "test_v030_the_window_falls_back_to_the_last_message_that_still_stands",
         "test_v030_a_withdrawal_never_moves_the_window_later", "test_v030_the_window_never_falls_back_to_a_stop",
         "test_v030_no_automatic_reply_to_a_withdrawn_message"],
    52: ["test_msg_017_text_limit_is_counted_in_bytes", "test_msg_017_the_limit_holds_for_an_approved_text_too"],
    53: ["test_v030_our_own_message_is_never_an_inbound_message",
         "test_v030_a_mark_that_is_no_boolean_is_unknown_and_erases_nothing",
         "test_v030_only_instagram_bodies_are_read_out_of_a_list",
         "test_v030_the_object_type_must_be_the_channel_of_the_account",
         "test_v030_what_the_account_itself_sent_is_never_a_customers_whatever_the_marks_say",
         "test_v030_the_accounts_own_message_is_dropped_also_when_an_id_is_a_number",
         "test_v030_a_persons_stop_counts_when_ids_are_numbers_and_stays_one_person_and_one_message",
         "test_v030_anything_else_in_place_of_an_id_is_dropped",
         "test_v030_a_blank_message_id_is_refused_so_it_never_hides_somebody_elses_message",
         "test_v030_a_blank_id_is_neither_a_person_nor_an_account",
         "test_v030_each_bad_id_in_a_delivery_notice_is_refused_on_its_own",
         "test_v030_a_delivery_notice_without_a_usable_id_is_refused_and_the_good_one_beside_it_counts",
         "test_v030_a_message_without_a_usable_id_is_refused_on_every_channel",
         "test_v030_a_stop_without_a_usable_message_id_still_revokes_for_its_sender",
         "test_v030_two_stops_without_an_id_are_never_one",
         "test_v030_a_stop_without_an_id_counts_again_after_the_persons_own_opt_in",
         "test_v030_an_old_stop_without_an_id_does_not_end_a_later_opt_in",
         "test_v030_a_word_that_gives_consent_opens_nothing_without_a_message_id",
         "test_v030_a_bad_piece_in_a_batch_never_loses_the_good_ones_beside_it"],
}


def test_every_validator_rule_maps_to_existing_tests():
    rules = SCHEMA["x-validator-rules"]
    assert sorted(RULE_TESTS) == list(range(len(rules)))
    missing = {i: [t for t in names if t not in TESTS] for i, names in RULE_TESTS.items()}
    assert {i: m for i, m in missing.items() if m} == {}


def test_every_catalog_code_has_a_refusal_test():
    catalog = sorted(set(re.findall(r"^\| `(MSG-[0-9]{3})` \|", DOC, re.M)))
    assert catalog == ["MSG-%03d" % n for n in range(1, 18)]
    for code in catalog:
        prefix = "test_" + code.lower().replace("-", "_") + "_"
        assert any(t.startswith(prefix) for t in TESTS), code
