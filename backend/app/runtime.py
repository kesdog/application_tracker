"""Workspace services and their startup/shutdown ownership."""
from contextlib import asynccontextmanager
import asyncio
from fastapi import FastAPI
from sqlalchemy.orm import Session
from app.config import Settings
from app.database import create_database, migrate_database
from app import applications
from app import work
from app import integrations, scheduler
from app import human_auth, push
from app import recipient_discovery
from app import google_connection
from app.google_workspace_auth import GoogleWorkspaceLogin
from app.ai_connections import AIConnections, NativeAISecretStore
from app.sync.engine import SyncEngine
from app.sync.drive import DriveTransport
from app.sync.worker import SyncWorker
from app.sync.probe import LiveSyncProbe
from app.application_sync import ApplicationSync


def create_lifespan(
    settings: Settings,
    *,
    mail_provider: integrations.MailProvider | None = None,
    push_sender=None,
    recipient_researcher=None,
    recipient_investigator=None,
    google_store=None,
    google_transport=None,
    google_verifier=None,
    sync_transport=None,
    letter_transport=None,
    sync_store=None,
    sync_background: bool = True,
    sync_ready=None,
    sync_idle_poll: int = 300,
    ai_store=None,
    ai_transport=None,
    ai_verifier=None,
    ai_chatgpt_enabled: bool = True,
):
    supplied_mail_provider = mail_provider

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        engine = create_database(settings.app_data_dir)
        application.state.engine = engine
        reminders = None
        reminder_task = None
        posting_checks = None
        posting_task = None
        phone_push = None
        push_task = None
        recipient_jobs = None
        investigation_worker = None
        sync_worker = None
        sync_task = None
        application_sync = None
        linked_mail_worker = None
        linked_mail_task = None
        try:
            migrate_database(engine)
            application.state.human_sessions = human_auth.HumanSessionManager(engine, settings)
            application.state.human_login = human_auth.HumanLoginManager(settings, application.state.human_sessions)
            application.state.human_access = human_auth.HumanAccessPolicy(settings, application.state.human_sessions)
            google = google_connection.GoogleConnection(engine, settings, store=google_store,
                transport=google_transport, verifier=google_verifier)
            application.state.google = google
            protected_ai_store = ai_store or (NativeAISecretStore(settings.app_data_dir, google.store)
                if isinstance(google.store, google_connection.NativeSecretStore) else google.store)
            application.state.ai_connections = AIConnections(settings, protected_ai_store,
                transport=ai_transport, verifier=ai_verifier, chatgpt_enabled=ai_chatgpt_enabled)
            application.state.google_client_setup = google.setup
            application.state.google_workspace_login = GoogleWorkspaceLogin(settings, application.state.human_sessions,
                application.state.human_login.limiter, google.verifier)
            application.state.sync = SyncEngine(engine, sync_transport or DriveTransport(google), sync_store or google.store)
            from app.sync.personal import PersonalSync
            automatic_channels = sync_transport is None or hasattr(sync_transport, 'scoped')
            application.state.sync.personal = PersonalSync(application.state.sync, settings.app_data_dir, automatic=automatic_channels)
            from app.sync.letter_sync import LetterSync
            # A custom compact transport does not implicitly opt into another network channel.
            if automatic_channels or letter_transport is not None:
                application.state.sync.letters = LetterSync(application.state.sync, settings.app_data_dir, transport=letter_transport)
            application.state.sync_probe = LiveSyncProbe(DriveTransport(google), lambda: settings.google_client_id)
            if sync_background:
                sync_worker = SyncWorker(application.state.sync, ready=sync_ready, idle_poll=sync_idle_poll)
                sync_task = asyncio.create_task(sync_worker.run())
            mail_provider = supplied_mail_provider or google_connection.GoogleMailProvider(google)
            application.state.mail_provider = mail_provider
            from app.linked_mail import LinkedMailWorker
            linked_mail_worker = LinkedMailWorker(engine, settings, google, mail_provider, application.state.ai_connections)
            application.state.linked_mail = linked_mail_worker
            linked_mail_task = asyncio.create_task(linked_mail_worker.run())
            application_sync = ApplicationSync(engine, settings, google, mail_provider, application.state.sync)
            application.state.application_sync = application_sync
            with Session(engine) as session:
                applications.ensure_submission_events(session)
                work.ensure_initial_followups(session, settings)
            reminders = scheduler.ReminderScheduler(engine)
            await reminders.refresh()
            application.state.reminders = reminders
            reminder_task = asyncio.create_task(reminders.run())
            posting_checks = scheduler.PostingCheckScheduler(engine, settings)
            application.state.posting_checks = posting_checks
            posting_task = asyncio.create_task(posting_checks.run())
            phone_push = push.PushScheduler(engine, settings, sender=push_sender)
            push_task = asyncio.create_task(phone_push.run())
            recipient_jobs = recipient_discovery.RecipientScheduler(engine,settings,recipient_researcher,mail_provider)
            application.state.recipient_jobs = recipient_jobs
            recipient_jobs.start()
            from app.recipient_agent import InvestigationWorker
            investigator = recipient_investigator
            if investigator is None and settings.recipient_investigator == 'codex':
                from app.recipient_codex import CodexInvestigator
                investigator = CodexInvestigator(settings)
            investigation_worker = InvestigationWorker(engine, settings, mail_provider, investigator)
            application.state.recipient_investigations = investigation_worker
            investigation_worker.start()
            yield
        finally:
            if linked_mail_worker and linked_mail_task:
                linked_mail_worker.stop.set()
                await linked_mail_task
            if application_sync:
                await asyncio.to_thread(application_sync.close)
            if sync_worker and sync_task:
                sync_worker.stop.set()
                await sync_task
            if recipient_jobs:
                await recipient_jobs.close()
            if investigation_worker:
                await investigation_worker.close()
            if phone_push is not None and push_task is not None:
                phone_push.stop.set()
                await push_task
            if reminders is not None and reminder_task is not None:
                reminders.stop.set()
                await reminder_task
            if posting_checks is not None and posting_task is not None:
                posting_checks.stop.set()
                await posting_task
            engine.dispose()


    return lifespan
