"""Durable channel positions, pagination failures and expired Drive tokens."""
from unittest.mock import Mock

import pytest
from sqlalchemy.orm import Session

from app.sync.channel_feed import receive_pages
from app.sync.personal_models import SyncChannelCursor


def test_failed_page_retries_from_last_committed_position(replicas):
    create, transport = replicas
    replica = create('phone')
    transport.changes = Mock(side_effect=[([{'id': 'first'}], [], 'page2', True),
                                         ([{'id': 'second'}], [], 'end', False)])
    with pytest.raises(ValueError, match='bad download'):
        for files in receive_pages(replica.engine, transport, 'letters', 'workspace'):
            if files == [{'id': 'second'}]:
                raise ValueError('bad download')
    with Session(replica.engine) as session:
        assert session.get(SyncChannelCursor, 'letters').cursor == 'page2'
    transport.list_files = Mock(side_effect=AssertionError('Full history rediscovery'))
    transport.changes = Mock(return_value=([{'id': 'second'}], [], 'end', False))
    assert list(receive_pages(replica.engine, transport, 'letters', 'workspace')) == [[{'id': 'second'}]]
    transport.changes.assert_called_once_with('page2')


def test_expired_cursor_rediscovers_once_and_keeps_the_new_position(replicas):
    create, transport = replicas
    replica = create('phone')
    list(receive_pages(replica.engine, transport, 'personal', 'workspace'))
    class Expired(ValueError):
        kind = 'invalid_cursor'
    transport.changes = Mock(side_effect=[Expired(), ([], [], 'renewed', False)])
    transport.list_files = Mock(return_value=[{'id': 'existing'}])
    assert list(receive_pages(replica.engine, transport, 'personal', 'workspace')) == [[{'id': 'existing'}], []]
    assert transport.list_files.call_count == 1
    with Session(replica.engine) as session:
        assert session.get(SyncChannelCursor, 'personal').cursor == 'renewed'
