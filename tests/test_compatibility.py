"""Check separation of the repair path and the WeChat integration suites."""
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import re
import unittest
from unittest.mock import call, patch

from ci import resolve
from ci.check_integration import verify

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / '.github/workflows'


class CompatibilityTests(unittest.TestCase):
    def test_review_still_has_exactly_one_test_job(self):
        text = (WORKFLOWS / 'review.yml').read_text().split('\njobs:\n', 1)[1]
        self.assertEqual(re.findall(r'^  ([\w-]+):', text, re.M), ['test'])
        self.assertIn('run: bash ci/preflight.sh', text)

    def test_repair_reads_only_speed_probe_diagnostics(self):
        main = (WORKFLOWS / 'desktop.yml').read_text()
        repair = main.split('\n  suggest:\n', 1)[1].split('\n  compatibility:\n', 1)[0]
        self.assertIn('needs: [resolve, probe]', repair)
        self.assertIn("needs.probe.outputs.repair == 'true'", repair)
        self.assertIn('name: failure-probe', repair)
        self.assertNotIn('wechat', repair.lower())
        self.assertNotIn('tiers-check.log', (ROOT / 'ci/build.sh').read_text())
        for name in ('compat.sh', 'check-ui.sh', 'check_wechat.py', 'check_integration.py', 'wechat-source.sh'):
            data = (ROOT / 'ci' / name).read_text()
            self.assertNotIn('repairable=true', data)
            self.assertNotIn('tiers-check.log', data)
        self.assertIn('repairable=true', (ROOT / 'ci/preflight.sh').read_text())

    def test_independent_components_and_promotion_gate(self):
        main = (WORKFLOWS / 'desktop.yml').read_text()
        components = (WORKFLOWS / 'compatibility.yml').read_text()
        section = main.split('\n  compatibility:\n')[1].split('\n  build:\n')[0]
        self.assertIn('needs: resolve', section)
        self.assertNotIn('needs.probe', section)
        self.assertIn('desktop: ${{ needs.resolve.outputs.desktop }}', section)
        self.assertIn('fail-fast: false', components)
        self.assertIn('gate: [wechat-runtime, wechat-ui, wechat-cron, image-dependencies]', components)
        self.assertNotIn('secrets.', components)
        for job in ('verify', 'merge', 'stage'):
            block = main.split('\n  ' + job + ':\n')[1].split('\n    steps:')[0]
            self.assertIn("needs.compatibility.result == 'success'", block)
            self.assertIn("needs.build.result == 'success'", block)

    def test_rejects_partial_runs_and_unexpected_skips(self):
        markers = (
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
        )
        cases = (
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
        )
        evidence = markers + tuple(f'{name} (fixture) ... ok' for name in cases)
        log = '\n'.join(evidence) + '\nRan 671 tests in 1.3s\n\nOK\nPASS: real gateway, native project filing, slow-turn progress and profile boundaries\n'
        verify('ci:amd64', log)
        for marker in evidence:
            for broken in (log.replace(marker, ''), marker + '\n' + log):
                with self.subTest(marker=marker), self.assertRaises(ValueError):
                    verify('ci:amd64', broken)
        for broken in (log.replace('671', '0'), log.replace('671', '670'), log.replace('OK', 'OK (skipped=1)'),
                       log.replace('PASS:', 'FAIL:'), log.replace('native project filing', 'unknown'),
                       log.replace('slow-turn progress', 'unknown'), log + log):
            with self.assertRaises(ValueError):
                verify('ci:amd64', broken)
        for broken in ("test_save_paused (fixture) ... skipped 'no endpoint'\n" + log,
                       log.replace('OK', 'OK (skipped=2)'), 'FAILED\n' + log,
                       log + 'PASS: real gateway, duplicated\n'):
            with self.assertRaises(ValueError):
                verify('ci:amd64', broken)

    def test_fourteen_pristine_runtime_backups_and_two_disjoint_gates(self):
        docker = (ROOT / 'Dockerfile').read_text()
        script = (ROOT / 'ci/compat.sh').read_text()
        cron = {'cron/jobs.py', 'cron/job_definition.py', 'cron/scheduler_delivery.py',
                'hermes_cli/web_server_cron.py', 'cron/delivery_outcome.py',
                'tools/cronjob_consent.py', 'tools/cronjob_tools.py'}
        projects = {'gateway/session_recovery.py', 'tui_gateway/methods_projects.py'}
        release = docker.split('FROM full AS release', 1)[1]
        files = release.split('set -- ', 1)[1].split(';', 1)[0].replace(chr(92), '').split()
        full_only = {'gateway/run_turn.py', 'gateway/session_execution.py', 'agent/interrupt_control.py',
                     'cron/scheduler.py', 'cron/scheduler_prompt.py'}
        self.assertCountEqual(files, cron | projects | full_only)
        self.assertEqual(len(files), 14)
        self.assertIn('cp --parents "$@" /opt/wn-upstream/', release)
        self.assertIn('test -s "/runtime/$file"', release)
        for gate, group, paths in [('wechat-cron', 'cron', cron), ('wechat-runtime', 'projects', projects)]:
            block = script.split('    ' + gate + ')', 1)[1].split(';;', 1)[0]
            self.assertIn('group=' + group, block)
            self.assertCountEqual(block.split('paths=(')[1].split(')')[0].split(), paths)
        self.assertIn('cron_patch.py /opt/hermes /output --only', script)
        self.assertNotIn('--only', docker)
        self.assertIn('COPY --from=wechat /output/runtime/ /opt/hermes/', docker)

    def test_all_jobs_follow_the_single_resolved_desktop(self):
        shared = (WORKFLOWS / 'compatibility.yml').read_text()
        self.assertIn('DESKTOP: ${{ inputs.desktop }}', shared)
        self.assertIn('IMAGE: ${{ inputs.desktop }}', shared)
        self.assertNotIn('matrix.image', shared)
        self.assertNotRegex(shared, r'@sha256:|:v\d+\.\d+\.\d+|:latest-desktop|:desktop|docker-hermes-\d+')
        self.assertNotIn('strategy:', shared.split('\n  check:\n', 1)[1])
        for name in ('desktop.yml', 'wechat-native.yml'):
            workflow = (WORKFLOWS / name).read_text()
            self.assertEqual(workflow.count('python3 ci/resolve.py'), 1)
            self.assertIn('desktop: ${{ needs.resolve.outputs.desktop }}', workflow)
            self.assertGreaterEqual(workflow.count('DESKTOP: ${{ needs.resolve.outputs.desktop }}'), 2)
        self.assertIn('releases/latest', (ROOT / 'ci/resolve.py').read_text())

    def test_manual_build_follows_desktop_but_ci_supplies_the_digest(self):
        dockerfile = (ROOT / 'Dockerfile').read_text()
        self.assertEqual(re.findall(r'^ARG DESKTOP=(.*)$', dockerfile, re.M),
                         ['docker.io/nousresearch/hermes-agent:latest-desktop'])
        self.assertIn('docker build --pull ', (ROOT / 'README.md').read_text())
        for script in ('build.sh', 'compat.sh'):
            self.assertIn('--build-arg "DESKTOP=$DESKTOP"', (ROOT / 'ci' / script).read_text())
        for workflow in ('desktop.yml', 'wechat-native.yml', 'compatibility.yml'):
            self.assertNotRegex((WORKFLOWS / workflow).read_text(),
                                r'hermes-agent:|docker-hermes-\d+|@sha256:[0-9a-f]{64}')

    def test_new_release_and_retagging_invalidate_a_previous_review(self):
        def resolve_once(tag, generation, expected=''):
            env = {'GITHUB_EVENT_NAME': 'workflow_dispatch', 'GITHUB_SHA': 'a' * 40,
                   'GITHUB_REPOSITORY': 'owner/example'}
            if expected:
                env.update(EXPECTED_SHA=env['GITHUB_SHA'], EXPECTED_DESKTOP=expected)
            index = {'manifests': [
                {'platform': {'os': 'linux', 'architecture': arch}, 'digest': 'sha256:' + ch * 64}
                for arch, ch in [('amd64', generation), ('arm64', 'b')]]}
            raw = json.dumps(index).encode()
            image = 'docker.io/nousresearch/hermes-agent:' + tag + '-desktop'
            replies = [json.dumps({'tag_name': tag}).encode(), raw]
            output = StringIO()
            with patch.dict(os.environ, env, clear=True), redirect_stdout(output), \
                    patch.object(resolve, 'call', side_effect=replies) as api:
                resolve.main()
            self.assertEqual(api.call_args_list, [
                call('gh', 'api', 'repos/NousResearch/hermes-agent/releases/latest'),
                call('docker', 'buildx', 'imagetools', 'inspect', '--raw', image)])
            data = dict(line.split('=', 1) for line in output.getvalue().splitlines())
            self.assertEqual(data['version'], tag)
            self.assertEqual(data['desktop'], image + '@sha256:' + hashlib.sha256(raw).hexdigest())
            return data['desktop']

        first = resolve_once('v99.42.7', 'a')
        self.assertEqual(resolve_once('v99.42.7', 'a', first), first)
        for tag, generation in [('v99.42.8', 'a'), ('v99.42.7', 'c')]:
            with self.subTest(tag=tag, generation=generation):
                self.assertNotEqual(resolve_once(tag, generation), first)
                with self.assertRaisesRegex(SystemExit, 'target or upstream changed'):
                    resolve_once(tag, generation, first)

    def test_media_probe_leaves_the_streamed_smoke_script_intact(self):
        smoke = (ROOT / 'smoke.sh').read_text()
        commands = [row.split() for row in smoke.splitlines() if row.startswith('ffmpeg ')]
        self.assertTrue(commands)
        self.assertTrue(all('-nostdin' in cmd for cmd in commands))
        self.assertRegex(smoke, r"(?m)^ffprobe .*grep -Fx 'codec_name=opus'$")
