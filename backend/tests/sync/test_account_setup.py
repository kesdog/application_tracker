import pytest
from sync_support import create_application, state


def account_recovery(remote):
    saved = []
    remote.account_recovery = lambda: saved[0] if saved else None
    remote.save_account_recovery = lambda value: saved.append(value) if not saved else None
    return saved


def test_new_account_setup_and_returning_device_import_without_password(replicas):
    create, remote = replicas
    saved = account_recovery(remote)
    desktop = create('desktop')
    assert desktop.setup_from_account('Desktop') == {'returning': False, 'ready': True}
    assert len(saved) == 1
    entity_id = create_application(desktop)
    desktop.run(manual=True)
    phone = create('phone')
    assert phone.setup_from_account() == {'returning': True, 'ready': True}
    assert state(phone, entity_id)['company'] == state(desktop, entity_id)['company']
    assert phone.status()['workspace_id'] == desktop.status()['workspace_id']


def test_legacy_cloud_without_account_recovery_is_preserved(replicas):
    create, remote = replicas
    account_recovery(remote)
    desktop = create('desktop')
    desktop.initialize('Desktop')
    create_application(desktop)
    desktop.run(manual=True)
    before = remote.list_files()
    phone = create('phone')
    with pytest.raises(ValueError, match='older encrypted tracker'):
        phone.setup_from_account()
    assert not phone.status()['initialized']
    assert remote.list_files() == before


def test_empty_account_reopens_on_second_device(replicas):
    create, remote = replicas
    account_recovery(remote)
    create('first').setup_from_account()
    assert create('second').setup_from_account()['ready']
