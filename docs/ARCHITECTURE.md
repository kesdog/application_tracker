# Code map

The app has two independent browser entries: the desktop workspace (also usable
in a phone browser) and the encrypted offline phone client under `/phone/`.
They share presentation and protocol contracts, but own separate storage and
authentication lifecycles.

## Backend

Start in `backend/app/main.py`. It composes the application and accepts injected
providers for tests and alternative hosts.

| Location | Owns |
| --- | --- |
| `runtime.py` | Database startup, workspace services, background workers and shutdown |
| `routes/<feature>.py` | HTTP inputs, response contracts and calls into domain services |
| `routes/dependencies.py` | Request-scoped database sessions and human access guards |
| `http_policy.py` | Human authorization middleware, browser headers and cache policy |
| `http_errors.py` | Domain exception to HTTP response translation |
| `frontend_serving.py` | Static desktop/phone assets and the final SPA fallback |
| Existing feature services such as `applications.py`, `work.py`, `documents.py` | Business rules, transactions and persistence |
| `sync/` | Encrypted synchronization, protocol, merge and journal |
| `recipient_discovery.py`, `recipient_research.py`, `recipient_sources.py`, `recipient_mail.py` | Crawler queue, bounded public research and source/mail evidence adapters |
| `recipient_investigations.py`, `recipient_agent.py` | Durable agent handoff, leases, validated findings, shared research tools and optional host consumer |
| `recipient_codex.py`, `recipient_consumer.py` | Installed ChatGPT-authenticated Codex bridge and explicitly bounded operational runner |
| `recipient_agent_service.py` | Agent-only fallback runtime without general app workers |

Route factories receive the host application and settings. Long-lived services
are resolved through `application.state` after startup. Database sessions are
owned by the request dependency. Routes never import the application entry point.
The SPA fallback is registered last so missing API endpoints remain API errors.

When adding a backend adapter or changing dependencies, update the consumer map
in `scripts/test.py` and its regressions in `tests/test_test_runner.py`. Unknown
adapters deliberately select all backend checks.

## Frontend

| Location | Owns |
| --- | --- |
| `App.vue` | Workspace shell and page composition |
| `navigation/workspaceRoutes.ts` | Shared route identity, titles and sidebar destinations |
| `api/<feature>.ts` | Feature HTTP clients |
| `api/client.ts` | Authenticated transport, errors, timeouts and child writes |
| `api/types.ts` | Shared HTTP wire contracts |
| `api.ts` | Compatibility facade for callers; implementation belongs in feature clients |
| `components/applications/ApplicationTable.vue` | Desktop table and responsive presentation choice |
| `components/applications/ApplicationCards.vue` | Phone application list and pagination |
| `composables/` | Vue lifecycle helpers with owned subscriptions |
| `styles/theme.css` | Shared colors, messages and accessibility utilities |
| `styles/workspace.css` | Shell, sidebar, breadcrumbs and responsive navigation |
| `styles/content.css` | Shared typography, controls, panels and table reading rhythm |
| `phone/PhoneApp.vue` | Independent phone view |
| `phone/usePhoneWorkspace.ts` | Phone replica, runtime, edits, locks and timer lifecycle |
| `phone/phone.css` | Independent phone entry styling |

Feature clients import the transport and shared contracts directly, never the
API facade. Existing facade imports remain supported, including test mocks.
Feature-specific visual layout stays with its component. Keep data loading and
session state out of the shared styles and navigation metadata.

## Portable sessions

The reusable pieces are deliberately separate from tracker adapters:

- `backend/app/session_manager.py`: standard-library opaque session manager.
  Copy it into another project and implement `SessionStore` with atomic
  replacement/pruning. Persist digests rather than raw session tokens. Supply a
  credential binding, clock, lifetime and capacity for the host.
- `backend/app/oauth_sessions.py`: standard-library, single-use OAuth browser
  state, with an injected payload and initiating-session validation.
- `backend/app/authorized_api.py`: provider-independent bearer request boundary;
  its transport dependency is `httpx`.
- `backend/app/google_identity.py`: shared Google signature, audience, issuer,
  verified-email and nonce policy for workspace login and Gmail/Drive consent.
  Certificate downloads use the connection's bounded HTTP transport. Signed
  token times allow 60 seconds of clock skew; claims and signatures are mandatory.
- `frontend/src/session/manager.ts`: framework-independent browser session state,
  CSRF headers and revision handling. Supply a state object and message callbacks
  to adapt it to another host. It has no Vue, tracker, endpoint or i18n imports.
- `frontend/src/auth.ts`: tracker adapter. Adds Vue reactivity, localization,
  workspace login endpoints and the shared singleton used by API requests/SSE.
- `backend/app/human_auth.py`: tracker HTTP/ORM/password adapter. Cookies,
  origin/CSRF policy, login throttling and SQLAlchemy storage remain host concerns.
- `frontend/src/session/activity.ts`: portable foreground activity reporting with
  injected callback, clock and browser surfaces. The desktop shell reports visible
  startup, focus and interactions, throttled to once a minute; hidden tabs,
  polling and provider workers never renew Google access.

Google grants persist in the workspace database plus the existing OS credential
vault (or configured encrypted credential store), outside application bundles.
Updates must retain the same data directory, vault identity and OAuth client.
`ExternalConnection.last_used_at` persists human use across restarts; the reusable
`InactivityPolicy` expires access at 14 days. Only new consent can restore an
expired grant. Migration 0035 gives existing connected grants one initial grace
period and preserves credential references, scopes and generations. Subsequent
updates do not reset activity. Revoked scopes remain available as reconnect
choices, separate from usable capabilities. Both successful and failed OAuth
callbacks return to Settings through an app-origin page without retaining codes
or state; failures appear in the Settings panel.

Google controls refresh-token validity independently. External OAuth projects
in Testing can issue Gmail refresh tokens that expire after seven days. Use an
appropriate published/personal Google project configuration for lasting access;
provider revocation, account security changes and admin policy may still require
reconnection. The Google grant deadline is separate from hosted workspace
password/cookie session lifetime (`APP_SESSION_HOURS`).

Keep session revisions around asynchronous checks: logout, expiry or a newer
login invalidates earlier responses. A write must never be automatically
replayed after an uncertain provider response. See the auth segment's session,
OAuth and authorized-request tests for those contracts.

## Validation

Use `TESTING.md` for commands and test ownership. Review responsive changes in a
disposable workspace at desktop and phone widths, including long company/job
names, pagination, optional columns, dark mode and keyboard navigation. Include
the independent phone entry when shared presentation or phone code changes.
