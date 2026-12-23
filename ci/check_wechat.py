"""Exercise the external plugin before the integration image exists."""
import os
from pathlib import Path
import socket
import sys
import unittest


def main():
    mode, = sys.argv[1:]
    assert __debug__ and mode in ('wechat-runtime', 'wechat-cron')
    assert os.geteuid() == 10000 and {name for _, name in socket.if_nameindex()} == {'lo'}
    root = Path('/extension/tests')
    sys.path.insert(0, str(root))
    modules = {p.stem for p in root.glob('test_*.py')}
    cron = {'test_cron_overlay', 'test_routines'}
    assert cron < modules, 'missing scheduler tests'
    if mode == 'wechat-cron':
        from cron import jobs
        assert hasattr(jobs, '_wn_dashboard') and hasattr(jobs, '_bind_wn_routine')
        selected = cron
    else:
        selected = modules - cron
        assert {'test_native_profiles', 'test_pairing_client', 'test_hermes', 'test_room_name',
                'test_layers', 'test_projects', 'test_progress', 'test_progress_store',
                'test_progress_signals', 'test_delivery_policy', 'test_dispatch', 'test_mcp_stdio',
                'test_proactive', 'test_webctx', 'test_mcp_auth', 'test_cron_tools',
                'test_access', 'test_favorites', 'test_inbound', 'test_outbound', 'test_phone_media',
                'test_pump', 'test_update_api', 'test_update_control',
                'test_dashboard_groups', 'test_group_access', 'test_group_alist',
                'test_group_catalog', 'test_group_document', 'test_group_mcp_policy',
                'test_group_profiles', 'test_group_resources', 'test_group_settings',
                'test_group_tool_overlay', 'test_group_transport'} <= selected
        from gateway.session_recovery import SessionRecoveryMixin
        from tui_gateway.methods_projects import _project_tree_row
        from wechat_native.hermes.adapter import NativeAdapter
        from wechat_native.hermes.projects import file_new_session
        assert NativeAdapter.file_new_session is file_new_session
        assert callable(SessionRecoveryMixin._create_session_row) and callable(_project_tree_row)
    suite = unittest.defaultTestLoader.loadTestsFromNames(sorted(selected))
    minimum = 61 if mode == 'wechat-cron' else 559
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful() or result.skipped or result.expectedFailures or result.testsRun < minimum:
        raise SystemExit('Compatibility tests failed, empty or skipped')
    print('PASS', mode, len(selected), 'modules,', result.testsRun, 'tests, no skips', file=sys.stderr)


if __name__ == '__main__':
    main()
