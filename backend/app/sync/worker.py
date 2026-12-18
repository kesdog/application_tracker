"""Desktop foreground worker: durable outbox debounce and bounded polling."""
import asyncio
import time
import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import utc_now
from app.sync.models import SyncOutbox, SyncWorkspace


class SyncWorker:
    def __init__(self, sync, *, clock=time.monotonic, ready=None, idle_poll=300):
        self.sync, self.clock, self.ready, self.idle_poll = sync, clock, ready, idle_poll
        self.stop = asyncio.Event()
        self.last_poll = -float('inf')
        self.last_pending, self.changed_at = 0, 0.0

    def due(self):
        with Session(self.sync.engine) as session:
            workspace = session.get(SyncWorkspace, 1)
            if not workspace or workspace.restored or (workspace.retry_at and workspace.retry_at > utc_now()):
                return False
            pending = session.scalar(select(func.count()).select_from(SyncOutbox).where(SyncOutbox.uploaded.is_(False))) or 0
        if self.ready and not self.ready():
            return False
        now = self.clock()
        if pending != self.last_pending:
            self.last_pending, self.changed_at = pending, now
        personal = getattr(self.sync, 'personal', None)
        interval = min(30, self.idle_poll) if getattr(self.sync, 'letters', None) or (personal and personal.status()['enabled']) else self.idle_poll
        return (pending > 0 and now - self.changed_at >= 3) or now - self.last_poll >= (min(120, interval) if pending else interval)

    async def run(self):
        while not self.stop.is_set():
            try:
                if await asyncio.to_thread(self.due):
                    await asyncio.to_thread(self.sync.run)
                    self.last_poll = self.clock()
            except Exception:
                # A transient DB lease or credential-store failure must not kill
                # the desktop worker. Do not log exception bodies/secrets.
                logging.getLogger(__name__).warning('Sync worker check failed; durable pending edits will be retried.')
            try:
                await asyncio.wait_for(self.stop.wait(), timeout=2)
            except TimeoutError:
                pass
