"""Incremental Drive discovery with positions saved only after durable receipt."""
from sqlalchemy.orm import Session

from app.sync.personal_models import SyncChannelCursor


def receive_pages(engine, transport, channel, workspace_id):
    with Session(engine) as session:
        saved = session.get(SyncChannelCursor, channel)
        cursor = saved.cursor if saved and saved.workspace_id == workspace_id else None
    rediscovered = False
    while True:
        if cursor is None:
            # Take the token before listing so uploads racing discovery are seen.
            cursor = transport.start_cursor()
            yield transport.list_files()
            _save(engine, channel, workspace_id, cursor)
            rediscovered = True
        try:
            files, _removed, next_cursor, more = transport.changes(cursor)
        except Exception as exc:
            if getattr(exc, 'kind', None) == 'invalid_cursor' and not rediscovered:
                cursor = None
                continue
            raise
        if not next_cursor:
            raise ValueError('Drive did not return a durable change cursor')
        # Remote removal is never interpreted as a local document deletion.
        # Only authenticated tombstone events may delete a local record.
        yield files
        _save(engine, channel, workspace_id, next_cursor)
        cursor = next_cursor
        if not more:
            return


def _save(engine, channel, workspace_id, cursor):
    with Session(engine) as session:
        session.merge(SyncChannelCursor(channel=channel, workspace_id=workspace_id, cursor=cursor))
        session.commit()
