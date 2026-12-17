import pytest
from sqlalchemy.orm import Session
from app.models import Application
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


def test_desktop_seeds_existing_empty_phone_workspace_without_losing_local_data(replicas):
    create, remote = replicas
    account_recovery(remote)
    phone = create('phone')
    phone.setup_from_account()
    desktop = create('desktop')
    entity_id = create_application(desktop, description='Private local description')
    with pytest.raises(ValueError, match='empty workspace'):
        desktop.initialize('Desktop', remote.account_recovery())
    assert desktop.setup_from_account('Desktop', seed_local=True)['ready']
    assert desktop.status()['workspace_id'] == phone.status()['workspace_id']
    assert desktop.status()['pending_uploads'] == 0
    assert phone.run(manual=True)['error'] is None
    assert state(phone, entity_id)['company'] == 'Company'
    with Session(desktop.engine) as session:
        assert session.get(Application, entity_id).description == 'Private local description'
    with Session(phone.engine) as session:
        assert session.get(Application, entity_id).description != 'Private local description'


def test_local_seed_rejects_nonempty_cloud_even_after_empty_bootstrap(replicas):
    create, remote = replicas
    account_recovery(remote)
    phone = create('phone')
    phone.setup_from_account()
    create_application(phone, company='Phone record')
    phone.run(manual=True)
    desktop = create('desktop')
    entity_id = create_application(desktop, company='Desktop record')
    before = remote.list_files()
    with pytest.raises(ValueError, match='already contains records'):
        desktop.setup_from_account('Desktop', seed_local=True)
    assert not desktop.status()['initialized']
    assert remote.list_files() == before
    with Session(desktop.engine) as session:
        assert session.get(Application, entity_id).company == 'Desktop record'
