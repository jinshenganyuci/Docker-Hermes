"""Reject silent skips in the real plugin+Gateway suite, on the selected release."""
from pathlib import Path
import re
import sys


def verify(image, log):
    runs = re.findall(r'^Ran (\d+) tests in ', log, re.M)
    gateway = re.findall(r'^PASS: real gateway,.*$', log, re.M)
    if len(runs) != 1 or int(runs[0]) < 536 or len(gateway) != 1:
        raise ValueError('Incomplete integration or Gateway suite')
    lines = log.splitlines()
    for marker in (
        'PASS real MCP draft with managed owner and no dispatch',
        'PASS real MCP signed dynamic Cron and duplicate retry',
        'PASS real MCP owner stdio and live revocation',
        'PASS delegated child identity isolated from GUI and Cron via native and MCP tools',
        'PASS scheduled Telegram check TG_DYNAMIC_REPEAT updated',
        'PASS scheduled Telegram check TG_DYNAMIC_REPEAT silent',
        'PASS scheduled Telegram check TG_DYNAMIC_ROOM updated',
        'PASS verified room reply, retained model output, cross-chat delivery and native mentions',
        'PASS owner room schedule wechat_send None one delayed file to native origin',
        'PASS owner room schedule wechat_send current_room one delayed file to native origin',
        'PASS owner room schedule mcp__wechat_native__schedule current_room one delayed file to native origin',
        'PASS owner room schedule cronjob_manage origin one delayed file to native origin',
        'PASS owner room schedule cronjob_manage wechat_native:123@chatroom one delayed file to native origin',
    ):
        if lines.count(marker) != 1:
            raise ValueError(f'Missing or repeated integration check: {marker}')
    # The Gateway summary alone does not identify the updater and quote permission cases.
    cases = re.findall(r'^(test_\w+) \(', log, re.M)
    for case in (
        'test_local_status_check_install_and_rollback_without_pairing',
        'test_agent_turns_and_children_cannot_install_code',
        'test_process_compatibility_failure_does_not_rewrite_selection',
        'test_owner_bot_quote_attestation_is_only_for_owner_without_mention',
        'test_room_quoted_media_requires_the_current_turn_and_a_native_mention',
        'test_group_quote_cannot_read_another_sender_room_kind_or_unadmitted_message',
        'test_room_replies_default_to_native_quote_including_followups',
    ):
        if cases.count(case) != 1:
            raise ValueError(f'Missing or repeated permission, quote or updater test: {case}')
    if not all(term in gateway[0] for term in ('native project filing', 'slow-turn progress', 'profile boundaries')):
        raise ValueError('Missing native project, progress or profile integration evidence')
    results = re.findall(r'^(?:OK|FAILED)(?: \(.*\))?$', log, re.M)
    if results != ['OK'] or re.search(r'^test_\w+ .*? \.\.\. (?:skipped|expected failure|unexpected success)', log, re.M):
        raise ValueError('The full Gateway suite must pass without skips')
    print('PASS checked Gateway integration:', runs[0], 'tests, no skips on', image)


if __name__ == '__main__':
    image, path = sys.argv[1:]
    verify(image, Path(path).read_text())
