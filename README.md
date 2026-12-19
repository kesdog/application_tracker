# Application Tracker

Version **0.18.0** adds encrypted document-library sync, automatic sharing of CVs, contacts and templates, and faster Android startup with background catch-up. Download the Android APKs and read the variant descriptions in [apks/README.md](apks/README.md).

Version **0.14.1** improves mailbox matching and sent-mail reconciliation, adds durable recipient investigations, and introduces a reusable document library for reviewed AI tailoring. Application lists, filters, navigation and phone layouts have also been refined. See [CHANGELOG.md](CHANGELOG.md), [docs/MAIL_SYNC.md](docs/MAIL_SYNC.md) and [docs/RECIPIENT_RESEARCH.md](docs/RECIPIENT_RESEARCH.md) for details.

Cross-platform candidate builds and protected release setup are documented in
[docs/RELEASING.md](docs/RELEASING.md). See [docs/UPGRADING.md](docs/UPGRADING.md)
for opt-in installation upgrades, platform data paths and backup/rollback.

Unsigned preview downloads are published through **Preview release** using
`preview-v<version>-<number>` tags after the full test gate passes. Production
`v*` releases keep their signing requirements. See the [preview release guide](docs/RELEASING.md#preview-releases-without-production-signing-credentials).

Version **0.13.0** adds an independent offline phone app with encrypted Google Drive sync and desktop QR pairing, optional Google/ChatGPT/Claude connections, and English/French interface settings. Follow-up messages have their own language and saved versions for review. Mailbox scanning and recipient research include matching, date-boundary, pause and priority controls. See [PHONE_SYNC.md](PHONE_SYNC.md), [AI_CONNECTIONS.md](AI_CONNECTIONS.md), [docs/MAIL_SYNC.md](docs/MAIL_SYNC.md) and [CHANGELOG.md](CHANGELOG.md) for setup and details. Local tracking remains available without sign-in; live providers and physical devices have separate acceptance checks.

Version **0.12.0** adds **Settings → Data & recovery**: reviewed CSV/XLSX import, a persistent email-review inbox, duplicate consolidation, Trash restoration, complete backup downloads and isolated recovery verification. Imports preview column mappings and errors before saving; exact retries are replay-safe. Consolidation retains original history in Trash, archives copied unsent follow-ups and pauses reminders for review. Restoring a deleted application also pauses reminders.

Posting checks now catch up from persisted check times after restart. Spreadsheet exports treat text as literal data, document uploads are limited to 20 MiB, and the dashboard includes application/selection deadlines. See [RELEASE_READINESS_PLAN.md](RELEASE_READINESS_PLAN.md) for delivered phases and remaining live-service/mobile gates.

**Sync applications** replaces the application list refresh action. It checks existing Drive records, reads application-related Gmail messages across all result pages, matches updates to existing records, adds clear confirmations, then synchronizes compact Drive data again. Enable Gmail read permission and initialize Drive sync in Settings first. Each phase reports completion or setup/failure separately. Equivalent messages are deduplicated per account, original email dates and source references are preserved, and ambiguous messages appear under **emails need review**. The importer uses conservative confirmation and explicit interview/rejection patterns; unsupported formats need manual review. It does not send mail, read attachments, or change Gmail labels. Message receipts and record changes commit together so retries do not create duplicate applications or timeline events.

Version **0.11.0** simplifies posting discovery to **Search manually** and **Agent search**, with a portable search prompt and clickable email references throughout application details, interviews and email timeline entries.

The frontend uses PrimeVue 5 with Aura and a shared appearance layer. **Settings → Appearance** previews and saves colors locally, warns about low text contrast, and offers Default, Dark, High Contrast, Soft and Minimal presets. Presets remain editable. **Table preferences** controls optional columns, density and page size; Date, Company, Position and Status remain visible. Table sorting and pagination apply to the loaded results; filtering and full filtered exports remain backend-owned. Next actions use the existing dashboard window. Server-side pagination is deferred until data volume requires it.

The header includes a **Collapse/Expand sidebar** control and a **Dark theme** switch. Light **Paper** uses warm surfaces with forest-green navigation; dark **Midnight** uses navy surfaces with lavender and cyan accents. Each theme retains its own customized palette across switches and reloads. Sidebar collapse is saved in the browser, with accessible icon links on desktop and folding navigation on narrow screens. See [design.md](design.md) for the current design, palette roles, accessibility targets, and wizard behavior.

Set `VITE_PRIMEUI_LICENSE_KEY` in the root `.env.local` to a valid PrimeUI Community/Commercial key, then restart Vite (or rebuild production assets). Vite exposes this browser license value in the client bundle; do not use a server secret. No license key is included in the repository.

The official `@primevue/mcp` server is installed as a development dependency. From `frontend`, use `pnpm primevue:docs list` to discover its tools, `pnpm primevue:docs get_setup` for setup guidance, and `pnpm primevue:validate` to check component usage over MCP stdio. Validation normalizes Vue's kebab-case props to API names. The server has no standalone Column metadata, and its Button metadata omits anchor attributes shown in its own Link example; those cases are covered by source examples and TypeScript. MCP validation supplements `pnpm build` and `pnpm test`.

The sidebar uses icons for **Dashboard**, **Applications**, **Interviews**, **Tasks**, **Export**, and **Settings**. **Add application** guides you through four screens: Role, Posting, Contact & extras, and Review. Back preserves your entries; only **Save application** on Review creates a record. Job title, company, application date, and either a posting URL or email reference are required. Recruiter details, notes, and follow-up overrides appear behind checkboxes or expandable sections. Remote policy uses a three-way Full remote / Hybrid / In person control and can be cleared.

An application address book derives autocomplete suggestions from saved applications, including locations, companies, roles, contact details, and posting references. Dates, numbers, and longer notes offer previous-value selectors; new values remain allowed. Saved contacts can be reused explicitly. These suggestions stay in your existing tracker database and do not use an external address service. The source defaults to a recognized board from the posting URL—Indeed, LinkedIn, Free-Work, or HelloWork—or Other, and can be changed manually.

Contact details are optional. When adding a contact, choose Email or Phone as the preferred method and optionally include the other method. **Contact email** is validated separately from the **Application email reference**, which may be a message URL, ID, or subject. French national phone numbers and international numbers with a `+` prefix are validated and stored in E.164 format. The backend also validates contacts in human API, agent REST, and MCP requests. An optional deadline records either the application closing date or first-round selection date; it appears in application details and CSV/XLSX exports alongside contact details. Saved records appear newest first, start as `SUBMITTED` with no outcome, and remain accessible in the horizontally scrollable table on narrow windows. **System status** is visible only in Settings.

Click a position in the table to open its focus view. **Edit application** lets you update its title, company, date, contact type, phone number, posting URL or email reference, location, remote policy, contract type, source, description, requirements, status, outcome, and posting state. **Cancel** discards the current draft. Focus URLs use a hash and can be bookmarked or refreshed without a router dependency. Return with **All applications** to see updated status/outcome badges.

Selecting an outcome closes the application. To reopen an application that already has an outcome, select an active status and explicitly check **Clear the existing outcome**. Posting state is independent of the application lifecycle; marking a posting closed does not close the application. Posting checks are recorded manually.

The focus view contains **Documents**, **Interviews**, **Notes**, **Tasks**, and **Follow-ups**. Attach a CV or cover letter by uploading a file into the tracker data directory, or record an external/local reference with its filename. Uploaded files can be downloaded from the focus view. Schedule, edit, and delete interviews with preparation notes, meeting details, and results. Add/edit a typed note, add a task with an optional due date, complete/cancel/reopen tasks, and record email, phone, or combined follow-ups as drafted, completed, or cancelled. Phone and combined options require an application phone number. Email drafting saves a local `EMAIL_DRAFT` note when no mail account is connected; it never sends a message. Interviews have an explicit calendar file download for manual import.

The **Timeline** records application, note, task, follow-up, interview, outcome, and posting-state activity with the actor and time. Add an editable email entry when the exact sent or received time matters; system history remains immutable. Reversible edits expose **Undo last change**. Undo restores the complete prior field snapshot, including coupled values such as a task status and completion timestamp. Application deletion requires a second human confirmation and sets `deleted_at`; deleted applications and their work disappear from normal lists without removing database records.

Use the sidebar to open **Interviews** or **Tasks**. Interviews are ordered by scheduled date and show their application, meeting context, and near-term wording such as “Technical interview — tomorrow at 14:00.” Tasks are ordered by due date, show their parent application, and can be completed, cancelled, or reopened from the global view.

Use **Dashboard** to see active application count, separate due-soon and overdue follow-up lists, due and overdue tasks, upcoming interviews, linked work for the next seven days, and recent activity. The Applications page supports free-text search plus status, outcome, company, position, location, contract, source, remote policy, document filename, and application-date filters. Filters are collapsed by default, combine when shown, can be cleared together, and retain the existing newest-first order. The **Export** screen above Settings downloads all applications or a filtered view as CSV or formatted XLSX. Applied list filters carry over to Export and can be adjusted there. Contract filters group existing French and English descriptions into Full time (CDI), Fixed term (CDD), Part time (Temps partiel), and Apprenticeship / Internship (Alternance / Stage). Rows with overdue pending or drafted follow-ups use a subtle urgency border and tint from the dashboard queue, with an explicit next-action label; closed applications use the closed-posting tone. Source cells use posting and email ref links instead of raw URLs.

Use **Settings** to generate an agent token and choose its read, create, edit, draft, task, and interview permissions. The plaintext token is shown only when generated or regenerated. Agent changes appear in the open Applications, Dashboard, Tasks, Interviews, and application focus views through a small server-sent event that tells the UI what to refetch.

Creation checks normalized company/title and job URLs against existing applications. A likely duplicate is still saved, then shown as an advisory warning with links and reasons so the user can compare records without blocking legitimate repeat applications.

Follow-ups are tracking records. Creating or marking one complete never places a call or sends email. The background scheduler refreshes due/overdue work every minute without changing applications or contacting anyone.

## Requirements and installation

Use Python 3.11+ (tested with 3.12), Node.js 22.12+ (tested with 24), and pnpm 11.19.0. Run these PowerShell commands from the project root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.lock
.\.venv\Scripts\python.exe -m pip install --no-deps --no-build-isolation -e '.[dev]' -e './libs/portable-webtoolbox-embedded-v0.7.0/webtoolbox-embedded[search]'
.\.venv\Scripts\python.exe -m playwright install chromium
pnpm --dir frontend install --frozen-lockfile
Copy-Item .env.example .env
```

Skip the last command if you already have a `.env`; defaults work without it. Python dependencies are isolated in `.venv`, frontend dependencies in `frontend/node_modules`. The lockfiles record the tested dependency versions. TypeScript is pinned to 5.9 because the installed Vue type checker is incompatible with TypeScript 7.

Dependencies are already installed in this workspace. On this machine, Python and pnpm came from the bundled Codex runtime. If they are absent from a new terminal's PATH, the executable paths used for setup were:

```powershell
& 'C:\Users\----\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m venv .venv
& 'C:\Users\----\.cache\codex-runtimes\codex-primary-runtime\dependencies\bin\fallback\pnpm.cmd' --dir frontend install --frozen-lockfile
```

## Run locally

In a terminal at the project root, start the backend:

```powershell
.\.venv\Scripts\python.exe -m app.main
```

In a second terminal at the project root, start the frontend:

```powershell
pnpm --dir frontend dev
```

Open <http://127.0.0.1:5173>. The API is at <http://127.0.0.1:8000/api/health> and interactive API documentation at <http://127.0.0.1:8000/docs>. Stop either server with Ctrl+C in its terminal.

Vite proxies `/api` to the configured backend. Restart both servers after changing host/port settings. The frontend remains bound to localhost. No CORS configuration is needed for this development setup.

For a single production process, build the frontend with `pnpm --dir frontend build`, then run `application-tracker` (or `python -m app.main`). The backend serves the compiled UI at <http://127.0.0.1:8000/> and the API under `/api`.

## Settings and storage

The backend reads the root `.env` file; process environment variables take precedence.

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_HOST` | `127.0.0.1` | Backend bind address |
| `APP_PORT` | `8000` | Backend port, 1–65535 |
| `APP_ENV` | `development` | Environment label available to the app |
| `APP_MODE` | `local` | Local loopback access, or `hosted` with a required public origin and workspace password |
| `APP_ALLOW_REMOTE_HUMAN` | `false` | Legacy unauthenticated bypass is rejected; use hosted mode for remote human access |
| `APP_PUBLIC_URL` | unset | Hosted origin, e.g. `https://tracker.example.com`; HTTPS required except loopback development |
| `APP_PASSWORD_HASH_FILE` | unset | Hosted secret file generated by `python -m app.human_auth --output PATH` |
| `APP_PASSWORD_HASH` | unset | Alternative secret hash; configure exactly one hash source |
| `APP_SESSION_HOURS` | `8` | Hosted browser session lifetime, 1–168 hours |
| `APP_TRUSTED_PROXY_IPS` | `127.0.0.1` | Proxy addresses/ranges allowed to supply forwarded scheme/client information |
| `APP_PUSH_VAPID_KEY_FILE` | unset | Optional persistent P-256 private key for hosted Web Push |
| `APP_PUSH_CONTACT` | unset | Optional `mailto:` administrator contact; configure with the VAPID key |
| `APP_DATA_DIR` | `./data` | Directory created during backend startup |
| `APP_STATIC_DIR` | `./frontend/dist` | Compiled Vue frontend served by the backend when present |
| `LOG_LEVEL` | `info` | Uvicorn logging level; case insensitive |
| `FOLLOWUP_DELAY_DAYS` | `7` | Default delay from creation for a follow-up without a supplied due date (0–3650) |
| `MAX_FOLLOWUP_SUGGESTIONS` | `2` | Stored limit for future automatic suggestions (0–100); never restricts manual creation |

Under **Edit application → Follow-up preferences**, set a delay or suggestion limit for one application. Blank values inherit the global settings; zero is a valid override. Changing preferences affects new follow-ups, not existing due dates. Restart the backend after changing global settings in `.env`.

Relative data paths resolve against the project root, regardless of the terminal's current directory. The database is `data/tracker.sqlite3` by default. SQLite WAL is enabled and verified at startup; connections also enable foreign keys. The engine is disposed on normal server shutdown. Startup fails clearly if storage cannot initialize.

`GET /api/health` checks the live database connection and returns:

```json
{"status":"ok","version":"0.18.0","database":"connected"}
```

It returns HTTP 503 if the database query fails. The Settings page checks on load and when **Check again** is clicked, with a five-second timeout. It clears stale version/database values on a failed check. Continuous polling is not part of this release.

## Applications API and migrations

- `POST /api/applications` creates an application and returns HTTP 201 with the saved record.
- `GET /api/applications` returns saved records ordered by applied date descending, then ID. Optional query filters are `q`, `status`, `outcome`, `company`, `title`, `location`, `contract_type`, `source`, `remote_policy`, `date_from`, `date_to`, and `document_filename`.
- `GET /api/applications/{id}` returns a full application or HTTP 404.
- `PATCH /api/applications/{id}` updates only supplied fields and returns the saved application. Omitted fields stay unchanged; explicit null clears an optional field. Required fields cannot be null. Missing records return HTTP 404.
- `DELETE /api/applications/{id}` performs a human-only soft deletion and returns HTTP 204. Deleted records return HTTP 404 and are excluded from normal application and global work lists.
- Invalid data returns HTTP 422. Titles and companies must contain non-whitespace text; job URLs must use HTTP or HTTPS. At least one non-empty job URL or email reference is required. The optional `phone_number` accepts a French national number or a `+` country code and is normalized to E.164. Status and outcome cannot be supplied on creation.

Lifecycle rules are enforced in the backend service and supported by a database constraint:

- Active applications have no outcome. Setting a non-null outcome without a status automatically sets `CLOSED`.
- Explicitly combining an active status with an outcome returns HTTP 422 without changing the record.
- Closing without an outcome is allowed.
- Reopening a closed application with an existing outcome requires an explicit `"outcome": null` in the same request. No outcome is silently discarded.

For example, PATCH `{"status":"INTERVIEW"}` starts interviewing; `{"outcome":"UNSUCCESSFUL"}` closes the application; `{"status":"INTERVIEW","outcome":null}` reopens it.

`posting_status` is `UNKNOWN` (default), `LIVE`, or `CLOSED`. `posting_last_checked_at` is nullable and accepts an ISO 8601 timestamp with a timezone, for example `2026-09-18T14:30:00+02:00`. It is stored and returned in UTC; the UI edits/displays local time. Neither field performs an external posting check.

Example POST body:

```json
{
  "job_title": "Software Engineer",
  "company": "Example Company",
  "date_applied": "2026-09-18",
  "job_url": "https://example.com/jobs/engineer"
}
```

Alembic applies pending migrations automatically at backend startup, including upgrades from existing 0.1.0–0.10.1 databases. Migration `0008_phone_and_followup_channels` adds optional application phone numbers and defaults existing follow-ups to `EMAIL`; migration `0009_application_contact_type` defaults existing applications to `EMAIL` contact. Child tables enforce application foreign keys and valid statuses; follow-up numbers are unique within each application. Startup stops if migration fails. Tests use temporary databases. To inspect or explicitly apply migrations from the project root:

```powershell
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
```

Migration commands use the same `.env` settings and database as the application. Run one backend process against the local database during schema upgrades.

## Prepared follow-ups

Settings now includes **General · Follow-ups**: one default subject/message template, highlighted variable insertion, live preview, signature, language/tone guidance, instructions, calendar-day delay, automatic limit, timezone and quiet hours. Use `{company_name}` and `{position_name}`; the field picker exposes all application fields and related notes, documents, tasks and interviews. Friendly aliases such as `{company name}` are normalized. Unknown tags are rejected when saving a default template. Missing optional data stays highlighted in an individual message until filled or removed.

Every eligible application created by the UI or an agent immediately gets a prepared message in the same transaction. Its first due date uses the original application date plus the saved delay at the saved local reminder time, including daylight-saving changes. The **Follow-ups** view is the canonical queue; dashboard and application rows link directly to its editor. Copy subject/message into your own mail client, **Mark ready** after review, send there, then **Record already sent** with the actual time. Copying and Ready never record a send. Phone-only follow-ups record completed calls instead.

Message edits invalidate Ready approval. Revision checks reject conflicting saves without overwriting newer text. Saved messages retain their original text when settings or application data changes: preview refreshed variables or the latest template and explicitly apply the replacement. Language and tone are editing/AI preferences, not automatic translation. Per-job preferences and per-message instructions travel with **Copy tailoring request** and the authenticated agent tools. Notes can record replies without a mailbox connection.

Snooze delays a reminder, reschedule changes the due date, pause affects the application's reminders, and archive retains message history. A confirmed automatic send prepares the next message up to the configured limit. Correcting its timestamp updates an untouched successor; undo removes an untouched successor. An edited successor must be archived before reopening the earlier send so its content is preserved.

The scheduler persists in-app notices with a unique follow-up/due-time key. Quiet hours defer their availability; restarting or scanning again does not duplicate them. Due notices appear together in Follow-ups and can be dismissed without changing message state. Hosted workspaces can optionally deliver Web Push through explicitly enabled devices in **Settings → Phone notifications**. The saved daily digest batches new notices once per device per local day at or after the reminder time; turning it off groups new notices on each scan. Delivery uses a persistent outbox with bounded retries and expired-device cleanup. ACCEPTED means the push service accepted delivery, not that a phone displayed it. Generic notifications open the queue or exact message without recording a send. **Download calendar reminder** is an optional manual fallback. The local installation sends no push without configuration and device opt-in. [The deployment guide](deploy/README.md) covers keys, HTTPS and actual-phone acceptance; the optional AI runner remains in [FOLLOWUP_PLAN.md](FOLLOWUP_PLAN.md).

Migration `0016_prepared_followups` maps legacy PENDING/DRAFTED to PREPARED, preserves SENT and its timestamp, and archives CANCELLED records. Startup prepares missing unsent content once and recovers old draft notes only when activity explicitly links them to that follow-up. Historical sent-message text is not fabricated. Back up the SQLite database before upgrading; schema downgrade discards the new message/settings fields.

General follow-up settings also include **Review as possibly unsuccessful after this many unanswered follow-ups**, default **3**; **0** disables it. Only follow-ups recorded as SENT (including completed calls) count. Applications remain open with no outcome change; the Follow-ups queue and application work show a review warning. A new note explicitly marked as an employer reply resets the count from the time it is recorded. Generic notes do not imply a reply. Interview, closed and deleted applications are excluded. Raising the threshold or reopening a sent follow-up recalculates the warning immediately. This threshold is independent of the automatic suggestion limit (existing default 2); increase that limit or create additional follow-ups manually when needed.

**Copy tailoring request** exports a vendor-independent version 2 request with rendered content, all variable context and registry, notes, mailbox reference, saved template revision, global/job/message preferences, allowed action and a context-specific operation ID. Codex and Claude can consume the same JSON with their own mailbox tools. The optional tracker-owned Google connection offers shared mailbox search/read and explicit drafts; it never sends mail. **Write to draft** explicitly queues mailbox drafting for a recently active agent with read/draft/tasks permissions. Refresh `get_followup_request` before any external write and report with `report_followup_result`; a mailbox reference completes only the draft task. Human Ready approval and actual Sent recording are separate.

Results distinguish `revised_message`, `mailbox_draft_created`, `skipped`, `needs_clarification` and `failure`. Agents report through authenticated REST `/api/agent/tools/report_followup_result` or the MCP tool with `{application_id, followup_id, result}`. The result requires the request's `operation_id` and `expected_revision`; revisions accept subject/body, drafts require `draft_reference`, other outcomes require explanatory `details`. A failed, skipped or blocked draft task stops for review rather than silently retrying. Without tracker tool access, paste result JSON into **AI results and mailbox drafts → Import AI result**. Never paste credentials into requests or messages.

In the follow-up editor, **Craft with agent → Generate with AI** uses a connected ChatGPT account or Claude API key and a selected available model. The provider receives the saved application details, recent notes, prepared message, preferences, readable CV/cover-letter text and up to five explicitly linked Gmail messages when readable; provider usage limits or charges can apply. The dialog lists application documents and their availability, and accepts optional instructions for this request. Those instructions are also included when you copy a tailoring request for an external agent. The response is an editable preview and only replaces the saved message after **Apply generated message**. The operation checks message and evidence revisions before and after generation and when applying. No email is sent. Linked postings and documents are not fetched automatically.

Use **Documents** in the workspace sidebar to upload, download, and remove reusable CVs and motivation letters. The library accepts PDF, DOCX, UTF-8 text and Markdown up to 20 MiB per file. Image-only or password-protected files can be stored and downloaded; upload a copy with readable text to use them for tailoring.

In **Craft with agent → Documents for this follow-up**, choose up to two library files for **Generate with AI** or **Copy tailoring request**. The tracker shares extracted text from the selected files when you take either action. Application attachments are still included and take priority if evidence differs. **Documents → General CV** and **Settings → Follow-ups → General CV** manage the same file. It is used unless you select a library CV. Library files and extracted text are included in workspace backups and stay out of compact device sync. Removing a selected document invalidates outstanding AI previews that used it.

The tailoring request includes the saved job description and requirements, plus extracted text from up to six attached CVs and cover letters, including the latest of each type when available (PDF, DOCX, UTF-8 text or Markdown). Each document is limited to 20,000 characters and PDFs to 30 pages; the request identifies truncation, missing files, unsupported formats, encrypted or image-only files and linked references. **Check tailoring sources** shows availability before copying. The tracker does not fetch links; an assistant with access can inspect them, or the user can provide their contents. Copying shares the extracted private document text with the receiving assistant. The assistant is asked to start with the prepared message, ground tailored claims in available evidence, and return the result for review. Without accessible evidence the generic message remains usable. A queued mailbox draft uses only the saved message and does not store extracted document text.

Human routes under `/api/applications/{application_id}/followups/{followup_id}` expose `GET /ai-request`, `GET /ai-results` and `POST /ai-results`. Replaying an identical result returns the recorded result without repeating edits; a different result for that operation returns 409. Changes to message revision, approval, job data, notes or general settings invalidate an old request. Closure, archiving and Sent prevent fresh result acceptance. Result reporting and revised-content audit records commit together under the database write lock. If a stale report refers to an external draft, review/reconcile that existing draft before requesting another write. Result history remains separate from Prepared/Ready/Sent. The optional unattended runner is Phase 8 and is not included here.

`GET /api/followups/reviews?page=1&page_size=20` lists flagged jobs; `/work` includes `outcome_review`. General settings accept `unsuccessful_review_after` from 0 to 100. `POST /notes` accepts `employer_reply: true` with the note content; existing notes and application statuses are preserved during upgrade.

**Recipient discovery:** each email follow-up records a recipient email, optional name and source. Existing application contacts are preserved during migration `0020_recipient_discovery`, and new follow-ups inherit the application contact or the preceding selected recipient. Changing a recipient clears Ready approval; historical Sent recording remains possible when its recipient was not recorded. A connected mailbox draft requires a chosen recipient, and the shared AI request includes the same recipient.

In **Follow-ups**, filter by **Recipient needed/assigned** or select **Fetch missing recipients** to queue one search per open application with missing email recipients. On an application or message, **Fetch recipients** queues that job and shows queued/running progress. At most **five discovery jobs run concurrently**, enforced by database leases across processes. Pending work survives restart; expired running leases recover. Closed/deleted applications and changed employer/role context cancel stale work. Repeated requests while a job is queued/running reuse that job. Searches never send mail or select a recipient automatically.

Review Recruiter/HR, Technical lead and General company contact candidates, their source and evidence, then choose a published address for a particular follow-up or enter one manually. People without a public address remain informational choices. Vacancy responsibility is unconfirmed unless separately evidenced. The adapter rejects search ads, known contact-data brokers, credential-bearing URLs, irrelevant employer pages and media/privacy/support/sales inboxes. It extracts both mailto links and visible-text addresses, and skips blocked pages without bypassing access controls. Failed/no-result searches leave manual entry available.

The embedded toolbox is vendored under `libs/portable-webtoolbox-embedded-v0.7.0/webtoolbox-embedded`. Version 0.7.0 supplies ranked, source-backed contact records and explicit search/access diagnostics. The tracker keeps its durable five-job queue and manual recipient approval. General inboxes remain fallbacks, unknown employer/vacancy ownership stays visible, and failed or blocked research can be retried. Install its search extra for local execution:

```powershell
.\.venv\Scripts\python.exe -m pip install -e './libs/portable-webtoolbox-embedded-v0.7.0/webtoolbox-embedded[search,dev]'
```

Docker installs the search extra, and the Windows bundle collects its runtime modules. Browser rendering is optional and not part of this integration. The project follow-up/full gates include the toolbox's offline tests. No search starts at application creation: clicking a fetch button authorizes public company/role research, while mailbox data, application dates and tokens are not sent to search providers. The local cache is stored in the tracker data directory.

Human routes: `GET /api/recipients/queue`, `POST /api/recipients/queue-missing`, `GET /api/applications/{id}/recipients`, `POST /api/applications/{id}/recipients/fetch`, and `POST /api/applications/{id}/followups/{followup_id}/recipient` with `candidate_id` and `expected_revision`. These routes use the existing hosted session/CSRF protection. Recipient selection follows the message revision and audit rules.

**Recipient page budgets and saved reports:** General Settings defaults to **6 new pages per application research run**, adjustable from 1 to 100. Override this in an application's recipient panel (`recipient_page_limit`); clearing the override restores the general default. Queued jobs resolve their limit when starting; running jobs retain their starting limit. The 110-second research deadline still applies, including search and report reuse, so raising the budget does not guarantee every page will be reached.

Each page attempt immediately saves a derived report in `tracker.sqlite3`: a bounded summary, contact records and supporting excerpts, follow-on links, fetch time and failure/rendering/truncation outcomes. Complete page bodies and HTML are not saved in this store. Known normalized URLs and redirect targets share reports across applications. Database page leases prevent simultaneous requests for the same known URL; an unseen redirect alias can only be recognized after its first fetch. Normal retries reuse reports, including blocked/empty pages, and continue the saved link frontier without spending the new-fetch budget on prior pages. Reports older than seven days require review, without automatically refetching. **Refresh saved pages** explicitly permits refetching within the budget; unrefreshed reports remain older evidence for manual review.

Open **Saved recipient page reports** in General Settings for all reports, or an application's recipient panel for its history. Evidence does not establish employer identity, vacancy ownership or deliverability. Reused contacts are assessed against the current application; vacancy-specific claims do not transfer to a different saved posting.

On startup, the former `recipient-web-cache.sqlite3` cache is converted offline to derived reports where possible, with known candidate sources associated with their applications. The old file remains untouched and inactive. New search responses use `recipient-search-cache.sqlite3`; raw HTML stays only in bounded memory during extraction. The main database backup contains the derived reports and application associations.

Human report routes: `GET /api/recipients/pages?application_id={id}&page=1&page_size=20` (omit the application for all reports), and `GET /api/recipients/pages/{report_id}?application_id={id}`. Fetch accepts optional JSON `{"refresh_pages": true}`; omitting it reuses reports. Application create/update accepts `recipient_page_limit: 1..100` or `null`.

Matching REST agent operations (`/api/agent/tools/`) and MCP tools: `get_recipient_settings`, `update_recipient_settings`, `get_recipient_research`, `queue_recipient_research`, `list_recipient_page_reports`, `get_recipient_page_report`. Reads require read permission; updates/queueing require edit permission. Global updates take `recipient_page_limit` plus `expected_revision` and preserve other settings. Per-application overrides use `update_application`. Queueing takes `application_id` and optional `refresh_pages`; the tracker backend must be running to execute jobs. These tools do not send messages.

**Agent investigation handoff:** crawler runs with no usable verified contact automatically save their evidence into a durable investigation queue, including runs that found only unverified leads. Connected agents can list/get/claim investigations, inspect sources or scoped application mail, and return evidence-backed findings through the shared REST/MCP tools. Two investigations can run concurrently with bounded leases, page/search budgets and retries. Existing pause/priority controls apply to this stage too. The recipient panel distinguishes waiting, investigating, verified findings, portal-only results and unresolved/provider/auth blockers. The default runtime waits for a real connected agent; hosts can optionally inject a background investigator. Findings remain suggestions for human review. See [docs/RECIPIENT_RESEARCH.md](docs/RECIPIENT_RESEARCH.md) for the tool contract, lifecycle and connection requirements.

The optional `RECIPIENT_INVESTIGATOR=codex` consumer uses an installed Codex client's existing ChatGPT sign-in and configured model. It exposes only bounded research tools and reports its actual connection in the Recipients view. It processes only ended, current crawler runs with no usable recipient; active, paused, stale, selected or already contacted work is excluded. The default is off; no API key or automatic paid-provider fallback is used. A standalone two-application runner supports explicitly scoped operational validation; see the research guide above.

| Endpoint | Behavior |
| --- | --- |
| `GET/PUT /api/settings/general` | Read/save defaults; PUT accepts `expected_revision` |
| `GET /api/followups/variables` | Canonical template variable registry and aliases |
| `POST /api/followups/preview` | Render subject/body, report missing and unknown fields |
| `GET /api/followups` | Server pagination, status/due/search/paused/archive filters |
| `GET /api/followups/notices` | Available unread in-app notices |
| `POST /api/followups/notices/{id}/read` | Dismiss one notice |
| `GET /api/applications/{app}/followups/{id}/proposal?latest=true` | Preview replacing saved text; false uses its saved template |
| `POST /api/applications/{app}/followups/{id}/apply-template` | Explicit replacement with `expected_revision` and `latest` |
| `GET /api/applications/{app}/followups/{id}/ai-request` | Provider-neutral versioned request for manual copying |

Agent REST/MCP adds `get_followup_request` (read permission) and `revise_followup` (draft permission). The latter requires `expected_revision`, accepts only subject/body/instructions/customization, rejects closed/archived jobs, and cannot approve Ready or send. The optional Google connection also exposes tracker-mediated mailbox tools; external mailbox tools remain optional. The mark-followup-sent operation requires the current expected_revision and records an externally completed send when its existing permission allows it; it never sends mail.

## Notes, tasks, and follow-ups API

All work endpoints are scoped to `/api/applications/{application_id}`:

| Method and suffix | Behavior |
| --- | --- |
| `GET /work` | Notes, tasks, follow-ups, and effective follow-up settings |
| `POST /notes` | Create with `content` and optional `type` |
| `PATCH /notes/{id}` | Edit content/type while preserving author and creation time |
| `POST /tasks` | Create with `title`, optional `description` and `due_at` |
| `PATCH /tasks/{id}` | Edit title/description/due date/status |
| `POST /followups` | Create with optional `due_at` and `template_reference` |
| `PATCH /followups/{id}` | Edit message/instructions/customization, reminder controls or PREPARED/READY/SENT; send `expected_revision` |

Creation returns HTTP 201; updates return HTTP 200. Missing parents or child IDs belonging to another application return HTTP 404. Invalid input returns HTTP 422. Child ownership, IDs, sequence numbers, authorship and task completion timestamps cannot be overwritten through request bodies. Follow-ups accept an explicit actual `sent_at` when their status is SENT.

Note types are `GENERAL`, `ASSESSMENT`, `EMAIL_DRAFT`, `INTERVIEW`, and `AGENT`. The human REST routes record `created_by=HUMAN`; note type is a category, not an identity. Notes have UTC `created_at` and `updated_at` timestamps.

Task statuses are `PENDING`, `COMPLETED`, and `CANCELLED`. Completing a task sets `completed_at` once; repeating the same status preserves that timestamp. Returning to pending or cancelled clears it. Tasks with due dates appear first, ordered earliest first.

Follow-up statuses are `PREPARED`, `READY` and `SENT`. Legacy inputs PENDING/DRAFTED map to PREPARED; CANCELLED archives the message. Marking sent sets `sent_at` once unless an actual send time is supplied. Reopening clears it and preserves the change in audit history. Follow-up creation takes a SQLite write lock before allocating the next sequence number, so simultaneous requests receive distinct numbers. For additional manual follow-ups the default due date is creation time plus the effective delay; an explicit date overrides it. Manual creation remains available even when the automatic limit is zero or exceeded.

All input datetimes require an explicit timezone. SQLite stores UTC, API responses include `Z`, and forms/display use local time. To mark a task complete or a follow-up sent, PATCH `{"status":"COMPLETED"}` or `{"status":"SENT"}` to its corresponding endpoint. These operations do not change the parent application's lifecycle.

## Interviews and global work API

Interviews belong to an application and require a type plus a timezone-aware scheduled date. Types are `PHONE`, `HR`, `TECHNICAL`, `ONSITE`, `FINAL`, and `OTHER`. Duration is optional and stored in minutes. Location, meeting URL, interviewer, email reference, preparation notes, and result are optional.

| Method and path | Behavior |
| --- | --- |
| `GET /api/applications/{application_id}/interviews` | List one application's interviews in date order |
| `POST /api/applications/{application_id}/interviews` | Schedule an interview |
| `PATCH /api/applications/{application_id}/interviews/{id}` | Edit supplied interview fields |
| `DELETE /api/applications/{application_id}/interviews/{id}` | Delete an interview through the human UI/API |
| `GET /api/interviews` | List all interviews in date order with application summaries |
| `GET /api/interviews/{id}` | Read one interview |
| `GET /api/interviews/{id}/context` | Read the interview, full parent application, related notes/tasks, and available document metadata |
| `GET /api/tasks` | List all application-linked tasks in due-date order with application summaries |

Interview context includes the application's document metadata. Global tasks with no due date sort after dated tasks. Interview and task writes remain in the existing application-scoped routes so parent ownership is always checked.

## Timeline, audit, undo, and deletion API

`GET /api/applications/{id}/timeline` returns newest-first events and `undo_available`. `POST /api/applications/{id}/timeline` adds a manual email entry with a timezone-aware `occurred_at`; `PATCH /api/applications/{id}/timeline/{event_id}` edits a manual entry. Events contain `event_type`, `summary`, `actor_type`, optional `actor_reference`, metadata, and a UTC timestamp. Actor types are `HUMAN`, `AGENT`, and `SYSTEM`; human REST mutations currently record `HUMAN`, while the shared services preserve agent/system identities supplied by future integrations.

`POST /api/applications/{id}/undo` restores the latest reversible mutation and returns the affected entity and fields. One audit entry stores each mutation's complete before/after snapshot, so all fields changed by that operation restore together. Creation and deletion records are audited but are not reversible through this endpoint. A request with no available reversible change returns HTTP 409.

Timeline and audit records are written in the same transaction as their domain mutation. Recorded events include application creation and edits, status/outcome/posting changes, notes, task creation/completion, follow-up creation/drafting/sending, interview creation/changes, deletion, and undo. Application deletion is rejected when the service actor is not `HUMAN`.

## Search, duplicate warnings, and dashboard API

Application filters are combined with AND logic. Text filters are case-insensitive partial matches; `q` searches title, company, location, remote policy, contract type, source, description, requirements, job URL, email reference, and phone number. Status/outcome are exact enum matches, date bounds are inclusive, and `document_filename` matches attached filenames.

`POST /api/applications` includes `duplicate_warnings` in its normal application response. A match is reported for the same normalized company/title or normalized job URL, with a recent-date reason when application dates are within 30 days. Warnings never change the HTTP 201 response or prevent persistence. Normal list/detail responses contain an empty warning list.

`GET /api/dashboard` returns operational counts, due/overdue tasks and follow-ups, interviews scheduled within seven days, a due-date-ordered upcoming work list, and the ten most recent timeline events. Soft-deleted applications and their child work are excluded. Completed/cancelled tasks and sent/cancelled follow-ups do not count as due.

`GET /api/reminders` returns the background scheduler's last check and grouped due/overdue follow-ups and tasks, plus upcoming interviews. It refreshes every 60 seconds; the scheduler also persists scheduled follow-up notices without changing message state. Follow-ups accept `channel: "EMAIL"`, `"PHONE"`, or `"BOTH"`; legacy records remain `EMAIL`. Phone and combined follow-ups require a saved phone number. The legacy `POST /api/applications/{application_id}/followups/{followup_id}/draft` accepts `{"content":"..."}` for email or combined follow-ups. With no connected provider, it stores an `EMAIL_DRAFT` note, updates the prepared message and returns `location: "LOCAL_NOTE"` with an explicit unsent message. It never marks Ready. `GET /api/integrations` reports mail and calendar connection status.

## Automatic posting checks

`POST /api/applications/{id}/check-posting` runs a deterministic, local check of the saved job URL. It uses HTTPX first, then Schema.org JobPosting metadata through `extruct`, LinkedIn and Indeed job-page identity plus their native Apply controls, and carefully selected visible-page phrases. HTTP 404/410, expired `validThrough`, and strong unavailability phrases can confirm a posting is closed. For an HTTP 401 or 403, or for an otherwise inconclusive successful page, it uses a normal local Chromium session when `POSTING_PLAYWRIGHT_FALLBACK=true`. It does not log in, bypass access restrictions, or solve CAPTCHAs. 429, 5xx, timeouts, malformed metadata, and pages that remain inconclusive return **UNKNOWN**; UNKNOWN does not mean closed and never overwrites a previously confirmed LIVE or CLOSED posting.

Checks store the final URL, HTTP response, method, reason, timestamp, and consecutive inconclusive count. A confirmed state change is added to the timeline, but repeated checks are not. Posting status never changes an application's lifecycle, outcome, or ghosted state. The background scheduler checks eligible non-closed URLs no more often than `POSTING_CHECK_INTERVAL_HOURS=24`, with `POSTING_CHECK_CONCURRENCY=5` by default. It uses a polite local user agent and does not retry aggressively, bypass access restrictions, automate logins, or solve CAPTCHAs.

The normal-browser fallback is enabled by default. Run `python -m playwright install chromium` after installing the project, as shown above. If Chromium is unavailable, the check stays UNKNOWN and records that the browser fallback was unavailable rather than failing the scheduler.

`GET /api/interviews/{interview_id}/calendar.ics` downloads an importable event for an explicit user action. It does not create or update an external calendar event. The `MailProvider` interface now has an optional Google implementation; local draft fallback remains available. `CalendarProvider` remains disconnected by default.

## Documents and exports API

`GET /api/applications/{id}/documents` lists CV and cover-letter metadata. `POST` to the same path accepts multipart form data with `document_type` (`CV` or `COVER_LETTER`) and exactly one source: `file`, or `external_reference` plus `filename`. Uploaded files are copied beneath `APP_DATA_DIR/documents/{application_id}`. `GET /api/applications/{id}/documents/{document_id}/content` downloads an uploaded file; referenced documents have no content endpoint payload.

`GET /api/exports/applications.csv` and `GET /api/exports/applications.xlsx` export all active records when called without parameters. Both accept the same query filters as `GET /api/applications`, so the Export screen can export the applied filters exactly. CSV is UTF-8 with a header row. XLSX contains real date cells, a formatted and frozen header, worksheet filters, readable widths, document filenames, phone numbers, and status/outcome colors.

## Agent access and live updates

ChatGPT/Codex and Claude use **one** tracker token and permission profile concurrently. Application reads include `revision`; agent updates require `changes.expected_revision` and return a 409 conflict with current/proposed values for stale writes. The current human UI supplies this precondition too. Older human PATCH clients remain compatible. Request UUIDs correlate timeline/audit records; client labels are informational and unverified.

Optional **Settings → Google account** connects one Google identity using protected native OS credential storage. Gmail read and draft capabilities are independently selected; Drive is limited to an encrypted app-data test, with no phone sync. See [Google setup and live checks](GOOGLE_INTEGRATION.md), [client configuration templates and acceptance checks](AGENT_CONNECTIONS.md), and [the implementation plan](SHARED_AGENT_GOOGLE_PLAN.md). Live Google/consumer-client validation remains operator-run.

Open **Settings** in the browser and generate an agent token. Store the shown value in your agent's secure configuration. Only its SHA-256 hash is saved in SQLite. New tokens have read access only; enable other permissions deliberately. Regenerating the token atomically replaces that hash, so the old token is rejected on its next request. Permission toggles take effect immediately. In local mode, human endpoints require loopback access. In hosted mode, all human API routes require a separate browser session, and writes also require the origin and CSRF token. An agent token cannot unlock the human API. Keep loopback defaults for local use; follow [the hosted deployment guide](deploy/README.md) before publishing remote access.

Agent REST operations use `POST /api/agent/tools/{operation}` with `Authorization: Bearer <token>` and a JSON body. `list_applications` and `search_applications` return compact 25-item pages by default; pass `limit` and `cursor` to continue. `get_application` remains the complete record, while `get_application_context` returns the application, work, interviews, documents, recent timeline, and next action in one request. Create operations accept an optional `idempotency_key`; an identical retry with the same token, operation, and key returns the original result for 30 days; different arguments return 409. Mailbox drafts have separate durable receipts, including uncertain-write protection. Agent errors use `{ "error": { "code", "message" } }`, and the service records agent identity in the timeline and audits. No agent delete operation exists.

Agent REST and MCP creation, updates, duplicate checks and search filters use `CDI`, `CDD`, `PART_TIME` or `APPRENTICESHIP_INTERNSHIP` for contract types. Recognized French/English wording (for example `Permanent`, `Temps partiel` and `Alternance / Stage`) normalizes to these values; unknown or ambiguous contract facts should be `null`. Existing stored wording remains readable and unchanged by unrelated edits. Agent dates must be ISO `YYYY-MM-DD`; inclusive search bounds require `date_from <= date_to`, and unknown filter fields are rejected. Use the verified application date or the original confirmation email date. Missing job URLs remain allowed when an email reference is available, and agents should leave unknown fields empty rather than add placeholders. `get_tracker_info.application_constraints` and the MCP input schemas advertise these rules.

Compact agent results include `contract_type`, `has_overdue_followup` and `attention_state` (`NORMAL`, `OVERDUE`, `CLOSED`). Overdue means a pending/drafted follow-up in the dashboard queue; closed applications take precedence and have no actionable overdue follow-up. Direct mailbox URLs open as saved; Gmail IDs, RFC Message-IDs and subject references open the message or a Gmail search in the signed-in mailbox. Raw posting/email reference values and nulls stay available as structured data even when the UI displays compact links or omits empty fields.

When importing from an application confirmation email, supply its text or HTML as `confirmation_email` to `create_application`, or call `extract_confirmation_details` first. The shared extractor reads role/employer confirmation patterns from the body, returns the matched text for review, distinguishes ISCOD CV forwarding from an employment offer, and keeps the intermediary separate from the employer. Use the explicit application date when present, otherwise the original email date; never use the import date. An undisclosed ISCOD partner is saved as `Employer not disclosed`, with `intermediary=ISCOD`.

LinkedIn links are reduced to a stable job-ID URL; Indeed tracking links with a `jk` key are reduced to a direct `viewjob` URL. ISCOD partner posting links and explicitly labeled employer vacancy links are also recovered. An Indeed company-confirmation URL remains confirmation evidence only. LinkedIn/Indeed confirmations without a posting URL can retain their source and email reference while the URL is researched.

Posting verification has three steps in the application detail: direct URL inspection, ordinary rendered-browser fallback for inconclusive responses, then **Search manually** (one Google query using the job/position title plus employer) or **Agent search** (copy a prepared prompt for any connected agent), and a recorded browser review. The tracker stores job title and position title as one field, so it is included once in the query. When the employer is undisclosed, the intermediary is only a search clue. The agent prompt directs the agent to use the app data and relevant emails, preserve original email dates, inspect candidate pages in a browser, and save evidence using the agent REST/MCP tools. Copying a prompt does not launch or execute an agent. Clipboard failures expose the prompt for manual copying. The same manual query and prepared prompt are returned by `get_posting_review` over human REST, agent REST and MCP. The same review workflow is available over agent REST/MCP: `check_posting_status`, `get_posting_review`, and `record_posting_review`. The review requires the page URL, notes and (optionally) original check date, plus `same_position=true` for LIVE/CLOSED. Only a verified live match can replace the saved posting URL. Search snippets or missing results alone mean UNKNOWN. Reviews are audited, preserve previous links in the timeline, and never change application lifecycle/outcome.

## AI Agent Integration

Application Tracker exposes one provider-neutral MCP interface backed by `agent_ops.py`:

```text
Application Tracker MCP
        |
        +-- ChatGPT
        +-- Claude
        +-- Claude Desktop
        +-- Codex
        +-- other MCP-compatible agents
```

Every MCP and agent REST operation uses the same validation, permissions, idempotency protection, audit records, and application services. There are no vendor-specific tool sets.

For local MCP clients, leave `MCP_TRANSPORT=stdio` (the default) and configure a command such as:

```json
{
  "mcpServers": {
    "application-tracker": {
      "command": "application-tracker-mcp",
      "env": { "APPLICATION_TRACKER_AGENT_TOKEN": "<generated-token>" }
    }
  }
}
```

For Streamable HTTP, set `MCP_TRANSPORT=streamable-http`. The default endpoint is `http://127.0.0.1:8001/mcp` and requires `Authorization: Bearer <generated-token>`. It exposes the exact same tools as stdio. Keep the loopback default unless TLS and network access controls protect any remote deployment. OAuth 2.1 is intentionally deferred; bearer authentication is isolated at the transport boundary so a future OAuth layer can replace or wrap it without changing the tool layer.

The agent REST endpoint is `http://127.0.0.1:8000/api/agent/`. Generate or regenerate the token in **Settings → Agent access**, then enable the least permissions needed. Plaintext tokens are shown only at generation; SQLite stores only their hashes, and regeneration immediately revokes the old token. **Settings → Agent connection help** displays the actual configured local endpoints without exposing a saved token.

`GET /api/events` streams `application.created`, `application.updated`, `interview.updated`, `task.updated`, and `followup.updated` events after agent mutations. Each event contains only an application ID; the browser refetches current data. Browser EventSource reconnects automatically and resumes from the last event ID.

## Windows executable and Docker

After `pnpm --dir frontend build`, run `./build-windows.ps1` from PowerShell to create `build/windows/ApplicationTracker/ApplicationTracker.exe`. This is a folder-based executable: distribute the entire `ApplicationTracker` folder together. The launcher starts the API on loopback, opens the UI, and keeps running in the system tray when the browser closes. The tray menu has **Open**, **Status**, **Copy API address**, **Settings**, and **Exit**. Exit requests a clean Uvicorn shutdown. By default, the executable stores SQLite and documents under `%LOCALAPPDATA%/ApplicationTracker`; `APP_DATA_DIR` can override this. Startup errors are written to `startup-error.log` in that data directory.

The Docker Compose stack now targets hosted access: Caddy publishes HTTPS, the tracker stays on a private bridge, and SQLite/documents persist in a named volume. It requires a domain and a workspace password hash before startup. Follow [deploy/README.md](deploy/README.md) for secret generation, server checks, backups, updates, restore and phone installation. The password and secret file are never bundled into the image. Local Windows use continues without sign-in; migration `0017_human_sessions` adds hosted sessions and login limits without changing application records.

## Verify

For module ownership and reusable session boundaries, see [the code map](docs/ARCHITECTURE.md).

For feature segments and automatic selection from edited files, see [TESTING.md](TESTING.md).

```powershell
.\.venv\Scripts\python.exe scripts/test.py --changed
.\.venv\Scripts\python.exe scripts/test.py --full  # required before pushing
```

The frontend build runs the Vue/TypeScript checker and creates `frontend/dist`. The backend then serves that build at its root URL. The automated suite covers phone normalization and rejection through human and agent paths, follow-up channels, reminder classification, local draft fallback, and explicit calendar download.

Manual checks:

1. Start both servers and open the Applications page.
2. In Settings, generate a token and enable the desired permissions.
3. Create and update an application through the agent REST path or MCP while the Applications page remains open. Confirm its table updates without a browser reload.
4. Regenerate the token; confirm the previous token receives HTTP 401 or an MCP tool error immediately.
5. Confirm an agent delete operation is unavailable, and the Settings page never shows the old token again.
6. Expand **System status** and confirm backend version **0.18.0** and **SQLite · Connected**.

The 0.9 agent-token flow remains available but has not been activated in the user's database. The Python test client emits one upstream deprecation warning from Starlette; tests pass.


The v0.7 job-posting evaluation and bound company-site profiles are documented in [the benchmark report](docs/toolbox-v0.7/report.md). These profiles are opt-in library inputs; recipient research retains its existing workflow. The vendored cooldown regression disables search explicitly so its mocked seed-page test stays offline. Remaining upstream matching limitations are recorded in the report.

In **Settings → Follow-ups**, **Improve template with AI** previews a reusable default using the current template, preferences and readable General CV. Apply the preview and save general settings to keep it; existing follow-ups are unchanged.
