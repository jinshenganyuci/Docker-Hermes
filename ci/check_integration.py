"""Reject silent skips in the real plugin+Gateway suite, on the selected release."""
from pathlib import Path
import re
import sys


def verify(image, log):
    runs = re.findall(r'^Ran (\d+) tests in ', log, re.M)
    gateway = re.findall(r'^PASS: real gateway,.*$', log, re.M)
    if len(runs) != 1 or int(runs[0]) < 671 or len(gateway) != 1:
        raise ValueError('Incomplete integration or Gateway suite')
    lines = log.splitlines()
    for marker in (
        'PASS owner DM native create, paused resume by name and edit without schedule cards',
        'PASS friend request direct owner notification, no model, no duplicate',
        'PASS private friend approval, native quote isolation, partial receipt and remark retry',
        'PASS live tool-tail steering with two corrections and PNG in current turn',
        'PASS unconsumed WeChat steer restored once on its own reply ticket',
        'PASS visible failed delivery TG_REJECT_AUTO',
        'PASS visible failed delivery TG_REJECT_TOOL',
        'PASS visible failed delivery TG_REJECT_MCP',
        'PASS unavailable WeChat approval leaves no scheduled job',
        'PASS three single-use owner approvals and member rejection',
        'PASS GUI schedule approvals webapp',
        'PASS GUI schedule approvals desktop',
        'PASS real MCP draft with managed owner and no dispatch',
        'PASS real MCP signed dynamic Cron and duplicate retry',
        'PASS real MCP owner stdio and live revocation',
        'PASS delegated child identity isolated from GUI and Cron via native and MCP tools',
        'PASS scheduled Telegram check TG_DYNAMIC_REPEAT updated',
        'PASS scheduled Telegram check TG_DYNAMIC_REPEAT silent',
        'PASS scheduled Telegram check TG_DYNAMIC_ROOM updated',
        'PASS verified room reply, retained model output, cross-chat delivery and native mentions',
        'PASS ordinary room messages immediately after native mentions stay outside Hermes',
        'PASS public group owner, friend, stranger, sender isolation, project, quote, '
        'approved guest MCP file, model switch and revoke',
        'PASS owner room schedule wechat_send None one delayed file to native origin',
        'PASS owner room schedule wechat_send current_room one delayed file to native origin',
        'PASS owner room schedule mcp__wechat_native__schedule current_room one delayed file to native origin',
        'PASS owner room schedule cronjob_manage origin one delayed file to native origin',
        'PASS owner room schedule cronjob_manage wechat_native:123@chatroom one delayed file to native origin',
    ):
        if lines.count(marker) != 1:
            raise ValueError(f'Missing or repeated integration check: {marker}')
    # Require evidence from scheduling, steering, updates, quotes and group isolation.
    cases = re.findall(r'^(test_\w+) \(', log, re.M)
    for case in (
        'test_only_current_authenticated_owner_dm_can_skip_native_schedule_card',
        'test_model_scheduler_rejects_children_isolated_profiles_and_background_workers',
        'test_schedule_edit_retains_input_and_concurrency_checks_and_web_card',
        'test_dm_approval_visible_once_even_after_thinking_or_smart_cap',
        'test_stale_grant_profile_and_room_are_denied',
        'test_vision_never_opens_paths_or_speaker_history',
        'test_real_manage_interface_releases_consent_lock_before_phone_lookup',
        'test_stale_proposal_does_not_overwrite_a_concurrent_update_or_deletion',
        'test_verified_108_111_and_future_optional_fields',
        'test_denied_send_is_recorded_even_if_a_model_then_returns_silent',
        'test_partial_unknown_and_success_result_tracking',
        'test_buffered_and_returned_steers_are_available_for_followup_exactly_once',
        'test_dispatched_steer_never_replays_even_if_response_was_lost',
        'test_no_command_other_user_room_or_new_grant_can_steer',
        'test_withdraws_revoked_lease_before_model_request_without_dropping_unrelated_steer',
        'test_fifo_when_tool_finishes_during_image_transfer_before_reset',
        'test_text_model_uses_session_vision_with_no_cache_path_in_supplement',
        'test_default_resource_layout_with_local_bridge_and_legacy_headers',
        'test_local_status_check_install_and_rollback_without_pairing',
        'test_agent_turns_and_children_cannot_install_code',
        'test_process_compatibility_failure_does_not_rewrite_selection',
        'test_owner_bot_quote_attestation_is_only_for_owner_without_mention',
        'test_room_quoted_media_requires_the_current_turn_and_a_native_mention',
        'test_group_quote_cannot_read_another_sender_room_kind_or_unadmitted_message',
        'test_quote_inbound_defaults_to_native_quote_reply',
        'test_room_reply_quotes_by_default_and_respects_explicit_opt_out',
        'test_public_room_shadows_every_personal_grant_and_isolates_each_speaker',
        'test_scope_origins_and_session_checked_before_any_service_access',
        'test_room_keeps_own_soul_without_launch_prefill_or_context_files',
        'test_tg_download_job_cannot_be_borrowed_by_another_member_room_or_grant',
        'test_oversize_only_public_links_and_short_download_cleanup',
        'test_no_dispatch_without_live_ticket_and_fresh_approval',
        'test_default_catalog_bind_scoped_only_guest_no_credentials_and_rotation',
        'test_link_accepts_only_server_reference_and_never_serializes_secrets',
        'test_retire_live_group_purges_approval_and_caches_but_not_external_links',
        'test_retire_busy_profile_does_not_release_claim_before_retry',
        'test_retire_replaced_directory_stops_room_and_preserves_replacement',
        'test_only_exact_native_text_resets',
        'test_wire_frames_do_not_filter_normal_conversation',
        'test_rediscovery_preserves_turn_keys_but_no_authority_in_a_separate_context',
        'test_private_profiles_have_no_generated_folders',
        'test_unready_speaker_never_blocks_another_and_revocation_wins',
    ):
        if cases.count(case) != 1:
            raise ValueError(f'Missing or repeated integration regression test: {case}')
    if not all(term in gateway[0] for term in ('native project filing', 'slow-turn progress', 'profile boundaries')):
        raise ValueError('Missing native project, progress or profile integration evidence')
    results = re.findall(r'^(?:OK|FAILED)(?: \(.*\))?$', log, re.M)
    if results != ['OK'] or re.search(r'^test_\w+ .*? \.\.\. (?:skipped|expected failure|unexpected success)', log, re.M):
        raise ValueError('The full Gateway suite must pass without skips')
    print('PASS checked Gateway integration:', runs[0], 'tests, no skips on', image)


if __name__ == '__main__':
    image, path = sys.argv[1:]
    verify(image, Path(path).read_text())
