"""Regressions for selective testing: never silently skip shared/unknown changes."""
import importlib.util
from pathlib import Path
from unittest.mock import patch

import pytest

spec = importlib.util.spec_from_file_location('test_runner', Path(__file__).resolve().parents[1] / 'scripts/test.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def test_feature_selection_includes_backend_consumers():
    for module in ('desktop_updates', 'update_protocol'):
        assert runner.select([f'backend/app/{module}.py'], graph={})[0] == {'system'}
    for name in ('desktop', 'desktop_platform'):
        assert runner.select([f'backend/app/{name}.py'], graph={})[0] == {'system'}
    assert runner.select(['backend/app/backup.py'], graph={})[0] == {'auth', 'notifications', 'sync', 'applications', 'documents'}
    assert runner.select(['backend/app/application_merge.py'], graph={})[0] == {'applications', 'sync', 'followups', 'activity', 'documents'}
    assert runner.select(['backend/app/secret_store.py'], graph={})[0] == {'auth', 'agent', 'sync'}
    assert runner.select(['backend/app/application_import.py'], graph={})[0] == {'applications', 'documents', 'migrations', 'auth'}
    assert runner.select(['backend/app/documents.py'], graph={})[0] == {'documents', 'agent', 'interviews', 'auth', 'followups', 'sync', 'system', 'migrations'}
    assert runner.select(['backend/app/letter_files.py'], graph={})[0] == {'documents', 'agent', 'interviews', 'auth', 'followups', 'sync', 'system', 'migrations'}
    assert runner.select(['backend/app/motivation_letters.py'], graph={})[0] == {'documents', 'agent', 'auth', 'followups', 'sync', 'system', 'migrations'}
    for module in ('letter_sync', 'letter_models', 'channel_feed'):
        assert runner.select([f'backend/app/sync/{module}.py'], graph={})[0] == {'sync', 'documents', 'auth', 'system', 'migrations', 'followups', 'agent', 'applications'}
    assert runner.select(['backend/app/mail_reviews.py'], graph={})[0] == runner.MAILBOX_CONSUMERS | {'agent'}
    assert runner.select(['backend/app/workspace_routes.py'], graph={})[0] == {'applications', 'documents', 'auth', 'sync', 'migrations'}
    vendor = runner.VENDOR['toolbox']
    assert runner.select([vendor + '/test_contacts.py'], graph={}) == ({'toolbox'}, set(), False)
    assert runner.select([vendor.replace('/tests', '/src/webtoolbox/contacts.py')], graph={})[0] == {'toolbox', 'applications', 'followups', 'agent', 'system'}
    assert runner.select(['backend/app/application_sync.py'], graph={})[0] == runner.MAILBOX_CONSUMERS
    assert runner.select(['backend/app/mailbox_import.py'], graph={})[0] == runner.MAILBOX_CONSUMERS
    for module in ('linked_mail', 'mail_interviews'):
        assert runner.select([f'backend/app/{module}.py'], graph={})[0] == runner.MAILBOX_CONSUMERS | {'agent'}
    for module in ('agent_ops', 'mcp_server'):
        assert runner.select([f'backend/app/{module}.py'], graph={})[0] == {'agent', 'posting', 'followups', 'auth', 'applications', 'interviews'}
    back, front, tooling = runner.select(['backend/app/push.py', 'backend/app/exports.py'], graph={})
    assert back == {'notifications', 'documents', 'applications', 'dashboard'}
    assert front == set() and not tooling
    assert runner.select(['backend/app/recipient_discovery.py'], graph={})[0] == {'followups', 'applications', 'agent', 'activity', 'auth', 'migrations', 'system', 'sync'}
    assert runner.select(['backend/app/recipient_research.py'], graph={})[0] == {'followups', 'system'}
    assert runner.select(['backend/app/recipient_mail.py'], graph={})[0] == {'followups', 'applications', 'auth', 'system'}
    assert runner.select(['backend/app/recipient_sources.py'], graph={})[0] == {'followups', 'posting', 'system'}
    assert runner.select(['backend/app/recipient_investigations.py'], graph={})[0] == {'followups', 'agent', 'auth', 'migrations', 'system'}
    assert runner.select(['backend/app/recipient_agent.py'], graph={})[0] == {'followups', 'agent', 'auth', 'system'}
    assert runner.select(['backend/app/recipient_codex.py'], graph={})[0] == {'followups', 'agent', 'auth', 'system'}
    assert runner.select(['backend/app/recipient_consumer.py'], graph={})[0] == {'followups', 'agent', 'auth', 'system'}
    assert runner.select(['backend/app/recipient_agent_service.py'], graph={})[0] == {'followups', 'agent', 'auth', 'system'}
    assert runner.select(['backend/app/recipient_reports.py'], graph={})[0] == {'followups', 'agent', 'auth', 'migrations', 'system'}
    assert runner.select(['backend/app/followup_ai.py'], graph={})[0] == {'followups', 'agent', 'activity', 'auth'}
    assert runner.select(['backend/app/google_connection.py'], graph={})[0] == {'agent', 'followups', 'auth', 'migrations', 'system', 'sync', 'applications'}
    assert runner.select(['backend/app/google_workspace_auth.py'], graph={})[0] == {'auth'}
    assert runner.select(['backend/app/google_client_setup.py'], graph={})[0] == {'agent', 'followups', 'auth', 'migrations', 'system', 'sync', 'applications'}
    assert runner.select(['backend/app/confirmation_details.py'], graph={})[0] == {'posting', 'agent', 'applications'}
    assert runner.select(['backend/app/confirmation_links.py'], graph={})[0] == runner.MAILBOX_CONSUMERS | {'posting', 'agent'}
    assert runner.select(['backend/app/job_sources.py'], graph={})[0] == runner.MAILBOX_CONSUMERS | {'posting', 'agent'}
    assert runner.select(['backend/app/authorized_api.py'], graph={})[0] == {'auth', 'agent', 'sync'}
    assert runner.select(['backend/app/sync/merge.py'], graph={})[0] == {'sync'}
    assert runner.select(['backend/app/sync/journal.py'], graph={})[0] == runner.BACKEND
    assert runner.select(['backend/app/sync/queue.py'], graph={})[0] == runner.BACKEND
    assert runner.select(['backend/app/sync/checkpoints.py'], graph={})[0] == {'sync'}
    for module in ('google_login', 'oauth_sessions'):
        assert runner.select([f'backend/app/{module}.py'], graph={})[0] == {'agent', 'followups', 'auth', 'migrations', 'system'}
    assert runner.select(['backend/app/agent_call_context.py'], graph={})[0] == runner.BACKEND


def test_mail_scanner_package_selects_all_runtime_consumers():
    expected = {'applications', 'posting', 'agent', 'sync', 'activity', 'migrations', 'auth', 'system', 'followups', 'interviews'}
    for module in ('__init__', 'models', 'languages', 'providers', 'another_provider'):
        assert runner.select([f'backend/app/mail_scanners/{module}.py'], graph={})[0] == expected


def test_http_adapters_select_route_consumers_and_shared_composition():
    expected = {
        'dependencies': runner.BACKEND,
        'applications': {'applications', 'posting', 'auth', 'sync', 'agent', 'system', 'interviews'},
        'followups': {'followups', 'auth', 'agent', 'notifications', 'sync'},
        'connections': {'auth', 'agent', 'sync', 'followups', 'system'},
        'documents': {'documents', 'followups', 'auth', 'agent'},
    }
    for module, consumers in expected.items():
        assert runner.select([f'backend/app/routes/{module}.py'], graph={})[0] == consumers
    assert runner.select(['backend/app/routes/new_feature.py'], graph={})[0] == runner.BACKEND
    for module in ('runtime', 'http_policy', 'http_errors'):
        assert runner.select([f'backend/app/{module}.py'], graph={})[0] == runner.BACKEND
    assert runner.select(['backend/app/frontend_serving.py'], graph={})[0] == {'system', 'auth', 'sync'}


def test_mailbox_pipeline_modules_select_their_runtime_consumers():
    expected = runner.MAILBOX_CONSUMERS
    for module in ('application_sync', 'mailbox_scan', 'mailbox_import', 'mailbox_evidence', 'mailbox_matching', 'mailbox_sent'):
        assert runner.select([f'backend/app/{module}.py'], graph={})[0] == expected
    assert runner.select(['backend/app/mail_filters.py'], graph={})[0] == expected | {'posting', 'agent'}
    assert runner.select(['backend/app/mailbox_search.py'], graph={})[0] == expected | {'agent'}


def test_frontend_import_graph_tracks_transitive_components_and_raw_assets():
    graph = runner.frontend_dependencies()
    _, front, _ = runner.select(['frontend/src/components/shared/TemplateField.vue'], graph)
    assert front == {'auth', 'followups', 'shell', 'applications', 'sync'}
    _, front, _ = runner.select(['frontend/public/sw.js'], graph)
    assert front == {'notifications'}


def test_ai_connections_select_auth_checks():
    assert runner.select(['backend/app/browser_signin.py'], graph={})[0] == {'auth', 'system', 'agent'}
    assert runner.select(['backend/app/android_sync_diagnostics.py'], graph={})[0] == {'system', 'sync'}
    assert runner.select(['backend/app/ai_connections.py'], graph={})[0] == {'auth', 'followups', 'applications', 'interviews', 'agent'}
    assert runner.select(['backend/app/ai_providers.py'], graph={})[0] == {'auth', 'followups', 'applications', 'interviews', 'agent'}
    assert runner.select(['backend/app/android_chatgpt.py'], graph={})[0] == {'auth', 'system', 'followups', 'applications', 'interviews', 'agent'}


def test_personal_sync_dependencies_select_cv_contact_and_migration_checks():
    expected = {'sync', 'documents', 'applications', 'auth', 'system', 'followups', 'migrations', 'agent'}
    for module in ('personal', 'personal_models', 'personal_domain', 'personal_projection', 'personal_journal', 'personal_batches'):
        assert runner.select([f'backend/app/sync/{module}.py'], graph={})[0] == expected
    assert runner.select(['backend/app/contact_autofill.py'], graph={})[0] == {'applications', 'sync', 'auth'}
    assert runner.select(['backend/app/resume_storage.py'], graph={})[0] == {'documents', 'sync', 'auth', 'system'}
    assert runner.select(['backend/app/sync/template_sync.py'], graph={})[0] == expected | {'agent'}
    assert runner.select(['backend/app/sync/drive.py'], graph={})[0] == {'sync', 'agent', 'auth', 'system'}


def test_google_identity_selects_both_logins_and_authorized_provider_consumers():
    assert runner.select(['backend/app/google_identity.py'], graph={})[0] == {'agent', 'auth', 'followups', 'sync', 'system', 'applications', 'migrations'}


def test_shared_and_unknown_files_fall_back_to_full_affected_layer():
    assert runner.select(['backend/app/android_bridge.py'], graph={})[0] == runner.BACKEND
    assert runner.select(['backend/app/android_google_sync.py'], graph={})[0] == {'sync', 'auth', 'system'}
    assert runner.select(['backend/app/android_runtime.py'], graph={})[0] == runner.BACKEND
    assert runner.select(['backend/app/models.py'], graph={})[0] == runner.BACKEND
    assert runner.select(['backend/app/new_service.py'], graph={})[0] == runner.BACKEND
    assert runner.select(['frontend/src/new-component.vue'], graph={})[1] == runner.FRONTEND
    back, front, tooling = runner.select(['scripts/test.py'], graph={})
    assert (back, front, tooling) == (runner.BACKEND | runner.VENDOR.keys(), runner.FRONTEND, True)


def test_test_changes_select_own_segment_and_docs_select_none():
    assert {p.parent.name for p in (runner.ROOT / 'backend/tests').glob('*/test_*.py')} == runner.BACKEND
    assert {p.parent.name for p in (runner.ROOT / 'frontend/tests').glob('*/*.test.ts')} == runner.FRONTEND
    assert runner.select(['backend/tests/posting/test_posting_checker.py'], graph={})[0] == {'posting'}
    assert runner.select(['frontend/tests/auth/auth.test.ts'], graph={})[1] == {'auth'}
    assert runner.select(['frontend/tests/sync/replica.test.ts'], graph={})[1] == {'sync'}
    assert runner.select(['backend/app/sync/probe.py'], graph={})[0] >= {'sync', 'auth'}
    assert runner.select(['README.md', 'design.md'], graph={}) == (set(), set(), False)
    with pytest.raises(ValueError):
        runner.select(['../outside-workspace.py'], graph={})


def test_changed_paths_union_worktree_untracked_and_committed_changes():
    with patch.object(runner, 'git_paths', side_effect=[['deleted.py', 'staged.py'], ['new.py'], ['committed.py', 'staged.py']]), patch.object(runner.subprocess, 'run') as run:
        run.return_value.stdout = 'abc123\n'
        assert runner.changed_paths('origin/main') == ['committed.py', 'deleted.py', 'new.py', 'staged.py']
        assert '--end-of-options' in run.call_args.args[0]


def test_full_gate_order_and_failure_propagation():
    commands = runner.commands(runner.BACKEND | runner.VENDOR.keys(), runner.FRONTEND, tooling=True, full=True)
    assert commands[0][1] == ['pnpm', 'build']
    assert commands[1][1][-2:] == ['pip', 'check']
    assert set(commands[2][1][8:]) == {f'backend/tests/{name}' for name in runner.BACKEND} | set(runner.VENDOR.values()) | {'tests'}
    assert runner.VENDOR['toolbox'] not in runner.commands({'followups'}, set())[0][1]
    assert runner.commands({'toolbox'}, set())[0][1][8:] == [runner.VENDOR['toolbox']]
    temp = Path(commands[2][1][commands[2][1].index('--basetemp') + 1])
    assert temp.is_relative_to(runner.ROOT / '.run')
    assert temp != Path(runner.commands({'system'}, set())[0][1][7])
    assert commands[3][1][:2] == ['pnpm', 'test']
    with patch.object(runner.subprocess, 'run') as run, patch.object(runner.shutil, 'which', return_value='python'):
        run.return_value.returncode = 7
        assert runner.main(['--segment', 'notifications']) == 7
        assert run.call_count == 1


def test_fresh_checkout_creates_test_parent_only_when_running(tmp_path):
    with patch.object(runner,'ROOT',tmp_path),patch.object(runner.subprocess,'run') as run,patch.object(runner.shutil,'which',return_value='python'):
        run.return_value.returncode=0
        assert runner.main(['--segment','tooling','--dry-run'])==0
        assert not (tmp_path/'.run').exists()
        assert runner.main(['--segment','tooling'])==0
        assert (tmp_path/'.run').is_dir()
