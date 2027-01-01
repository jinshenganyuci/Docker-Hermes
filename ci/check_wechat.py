"""Exercise the external plugin before the integration image exists."""
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest


def check_cron_api(jobs):
    """The 1.1 adapter must preserve approval, ownership and schedule previews."""
    with tempfile.TemporaryDirectory() as root, jobs.use_cron_store(Path(root)):
        def reject(job):
            assert job['owner_plugin'] == 'fixture'
            raise PermissionError('refuse test job')

        try:
            jobs.create_job(schedule='every 5m', prompt='fixture', owner_plugin='fixture', approve=reject)
        except PermissionError:
            pass
        else:
            raise AssertionError('Skipped native approval')
        assert not jobs.load_jobs()
        job = jobs.create_job(schedule='every 5m', prompt='fixture', owner_plugin='fixture')
        preview = '2099-12-31T12:00:00+00:00'
        updated = jobs.update_job(job['id'], {'name': 'renamed'}, shown_next_run=preview)
        assert updated['next_run_at'] == preview and updated['owner_plugin'] == 'fixture'
        for field in ('owner_plugin', '_wn_delivery', '_wn_tools', '_wn_manual', '_wn_claim'):
            try:
                jobs.update_job(job['id'], {field: 'changed'})
            except ValueError:
                continue
            raise AssertionError(f'Accepted immutable field: {field}')
        assert jobs.get_job(job['id']) == updated
    print('PASS Cron approval, immutable fields and schedule preview')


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
        check_cron_api(jobs)
        selected = cron
    else:
        selected = modules - cron
        assert {'test_native_profiles', 'test_pairing_client', 'test_hermes', 'test_room_name',
                'test_layers', 'test_projects', 'test_progress', 'test_progress_store',
                'test_progress_signals', 'test_delivery_policy', 'test_dispatch', 'test_mcp_stdio',
                'test_proactive', 'test_webctx', 'test_mcp_auth', 'test_cron_tools',
                'test_access', 'test_applications', 'test_favorites', 'test_inbound', 'test_outbound',
                'test_phone_media', 'test_pump', 'test_update_api', 'test_update_control',
                'test_dashboard_groups', 'test_group_access', 'test_group_alist',
                'test_group_catalog', 'test_group_document', 'test_group_mcp_policy',
                'test_group_profiles', 'test_group_resources', 'test_group_settings',
                'test_group_tool_overlay', 'test_group_transport', 'test_restricted', 'test_steering'} <= selected
        from gateway.session_recovery import SessionRecoveryMixin
        from tui_gateway.methods_projects import _project_tree_row
        from wechat_native.hermes.adapter import NativeAdapter
        from wechat_native.hermes.projects import file_new_session
        assert NativeAdapter.file_new_session is file_new_session
        assert callable(SessionRecoveryMixin._create_session_row) and callable(_project_tree_row)
    suite = unittest.defaultTestLoader.loadTestsFromNames(sorted(selected))
    minimum = 66 if mode == 'wechat-cron' else 605
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful() or result.skipped or result.expectedFailures or result.testsRun < minimum:
        raise SystemExit('Compatibility tests failed, empty or skipped')
    print('PASS', mode, len(selected), 'modules,', result.testsRun, 'tests, no skips', file=sys.stderr)


if __name__ == '__main__':
    main()
