# Recipient research

Research prepares suggestions for review. It never chooses a recipient or creates mail.
Existing manual selections are retained. Changing the linked application messages invalidates
old research, just as changing the company, role, location or saved vacancy does.

The evidence order is application-linked messages, the saved exact vacancy and its relevant
links, saved page reports, then bounded public discovery. Linked-message reads use the native
mail provider independently of browser sessions. Metadata and delivery dates are checked
before reading bodies; at most three distinct linked messages are read, within three calendar
months. An unavailable connection leaves public research usable and produces a limitation.
The scanner rejects intermediaries, no-reply instructions and unsuitable addresses. A matching
application status update suppresses earlier acknowledgement-based recommendations until
the application is reviewed. No message bodies are stored in recipient research reports.

`recipient_sources.py` reuses the existing `job_sources` host recognizer and the vendored
toolbox's platform-aware posting routes, canonical identities and listing parser. Indeed,
LinkedIn and Free-Work remain listing platforms; an ATS or school remains a publisher or
intermediary. Neither establishes the actual hiring employer. Structured employer names
remain page-declared evidence. Redirects, hidden employers, unknown sites and conflicting
source fields retain their uncertainty. The listing parser consumes the immediately fetched
in-memory HTML without making a second request. Derived fields survive page-report reuse;
raw HTML does not enter persistent search storage. `SearchOnlyCache.delete` implements the
vendored cache contract, including clearing an earlier failure after a successful refresh.

Candidates with unconfirmed employer identity, unsuitable or unverified recruiting purpose,
stale evidence or conflicting region/team evidence require manual confirmation. The API and
picker both enforce this, including for older stored candidates. A published email address
does not imply deliverability or responsibility for the particular vacancy.

Reports retain separate diagnostics for employer identity, page discovery, access/extraction
and recruiting purpose. `COMPLETED` means candidates were produced, including review-only
leads; it does not mean a verified hiring contact was found. Access failures are not successful
empty searches and do not establish that an employer has stopped hiring.

## Crawler to agent handoff

The crawler follows employer websites identified in application-linked mail and
structured employer URLs from an exact saved vacancy before broad public search.
It also follows explicit application destinations. Those destinations are routes
to inspect, not proof that an intermediary is the employer. Published CV/application
instructions can establish the recruiting purpose of a mailbox, including short
adjacent paragraphs containing a postal address followed by an email alternative.

If a crawler finishes without a usable source-backed recipient, its completion
transaction creates one durable `RecipientInvestigation` per eligible application.
This includes `COMPLETED` jobs that produced only unverified leads and failed jobs.
On startup, current historical results with no investigation are handed off too;
paused, stale and already assigned work is excluded. This backfill makes no web requests.
The packet contains the application context, crawler diagnostics, saved derived
page reports, previous attempts and subsequent agent observations. No manual
requeue or copying of reports is needed. Applications with a selected recipient,
sent follow-up, closed outcome or no missing email follow-up are excluded.

The existing authenticated agent REST and MCP interfaces expose these shared tools:

- `list_recipient_investigations` and `get_recipient_investigation` inspect work.
- `claim_recipient_investigation` and `renew_recipient_investigation` own a lease.
- `inspect_recipient_source`, `search_recipient_sources` and
  `read_recipient_application_mail` collect evidence within that lease.
- `resolve_recipient_investigation` returns a finding or an honest terminal/retry outcome.

List/read/mail operations require the agent read permission; claims, public
research and resolutions require edit permission. See Settings → Agent connection
for the existing connection setup. Two investigations may run concurrently, with
a three-minute renewable lease and a fifteen-minute maximum attempt. Each attempt
allows six inspected pages, two searches and one scoped mailbox batch. The public
query is derived from the application and a fixed search purpose; private message
text and identifiers cannot be supplied as public query terms. Current linked
message bodies can be returned transiently to the authorized agent; only derived
evidence is persisted.

The runtime reconciles leases automatically. A host may inject an async
`recipient_investigator` implementing `investigate(packet, tools, claim)` into
`create_app`; its two consumers claim and resolve through the same queue and tools.
With the default `RECIPIENT_INVESTIGATOR=off`, a connected REST/MCP agent must
consume the queue. Agent permission configuration does not prove a consumer is
running: the UI says **waiting for an agent** until a real lease is claimed.

### Installed Codex consumer

For local operation, `RECIPIENT_INVESTIGATOR=codex` connects the runtime's actual
consumer to the installed Codex app-server. It uses the existing **ChatGPT sign-in**
and configured model. It refuses an API-key account and never switches to a paid
API. `RECIPIENT_CODEX_COMMAND` can name an installed Codex executable if it is not
on PATH. No tracker token is regenerated or passed to the model.

Each investigation uses an ephemeral thread over private stdio, exposing only
`inspect_source`, `search_sources` and `read_application_mail` for its claimed
application. General shell execution, connectors, plugins, inherited MCP servers,
memory, computer use and native unbounded web search are disabled. The normal
queue resolver validates the result again before publishing a suggestion. The
existing ChatGPT account's usage limits still apply.

The consumer performs a real process/authentication handshake before claiming work.
The Recipients view shows the connected agent and reports actual connection errors;
stored permissions alone never count as a connection. A disconnect pauses claims
while reconnection is attempted, without consuming attempts just for missing setup.
The app's startup/shutdown owns the process and its two bounded consumers.

An approved local installation can also keep only the fallback agent running,
without starting the web app, sync, reminders or posting checks:

```powershell
.\.venv\Scripts\python.exe -m app.recipient_agent_service --status-file .run/recipient-agent-status.json
```

This service requires `RECIPIENT_INVESTIGATOR=codex`. It consumes only investigations
whose existing crawler result passes the same eligibility checks. It does not
refresh stale worker contexts or queue a general application sweep. The status
file records its current connection and queue state. Global pause/lease/concurrency
controls still apply across the service and normal app instances.

Claim, tool use and result publication all recheck that the crawler has ended in
`FAILED`, `NO_RESULTS` or lead-only `COMPLETED`, its context is current, and it has
no usable verified recipient. Pending/running/paused crawler jobs, stale contexts,
manual selections, any sent follow-up, closed/deleted applications, archived
follow-ups and paused follow-ups stay excluded. A worker resolving a recipient
during an agent run cancels that investigation and rejects late output.

For an explicitly bounded operational check, the standalone runner accepts only
one or two named existing unresolved-worker applications:

```powershell
.\.venv\Scripts\python.exe -m app.recipient_consumer --application <uuid> --status-file .run/recipient-status.json
```

It validates all targets before requeueing any, refreshes only those selected
crawler contexts, and uses SQL allowlists in both worker and agent claims and
reconciliation. It never starts the general web app, sync, reminders, posting
checks or a broad application sweep. `--stay-connected` retains that same explicit
allowlist after completion. Live use sends scoped application evidence to the
signed-in Codex account and saves source-backed suggestions in the tracker;
selection, drafting and sending remain separate actions.

Temporary provider failures and expired leases retry after bounded backoff, up to
three attempts. Outcomes distinguish `VERIFIED`, `PORTAL_ONLY`, `NO_EMAIL`,
`UNRESOLVED`, `BLOCKED_PROVIDER` and `AUTH_REQUIRED`. A portal result retains its
observed application link. Missing employer evidence is unresolved; access failures
cannot be reported as a successful empty search. Google reconnection is shown once
at queue level, and public investigation remains available without it. An
authorization-blocked task resumes after the native mailbox becomes available.
An explicit **Fetch recipients again** rebuilds the crawler evidence and permits
another investigation after a terminal unresolved/provider result. **Pause search**
revokes that application's agent lease; **Run next** resumes its retained evidence
and applies the existing priority ordering without repeating the crawler.

A verified finding must cite current inspected evidence publishing that exact
address for applications and separately establishing the hiring employer. Agents
can supply a quotation from an inspected employer page when structured extraction
was insufficient. A guess, employer/domain resemblance, job-board/school identity,
unrelated quotation or stale page does not satisfy that check. A general employer
recruiting channel still does not establish responsibility for the exact vacancy.
Findings appear in the existing recipient picker for human review; they never
select a recipient, draft mail or send anything. Pause, changed context, a manual
choice or completed contact revokes the relevant lease and rejects late results.

## Bounded live audit

`scripts/recipient_audit.py` accepts an explicitly selected JSON list of 1–100 distinct
application contexts and writes isolated reports. It does not start the tracker or change
application records, recipient choices or queue state. Inputs should contain `id`, `company`,
`job_title`, `source`, `job_url`, `location`, `contract_type`, `email_reference`, and optionally
`audit_split`. Keep private inputs and reports under ignored `.run/`.

```powershell
.\.venv\Scripts\python.exe scripts/recipient_audit.py --applications .run/sample.json --output .run/audit --mailbox
```

Each application has a six-page new-fetch budget for contact research and a 120-second outer
deadline. Missing-vacancy discovery has its existing separate limit of up to three posting
probes and 20 seconds. Three cases run concurrently. The summary separates source groups, candidate coverage, verified-evidence
criteria, technical limitations and adapter extraction. Independent correctness labels remain
unassigned until source adjudication; unreviewed cases are never counted as correct.
Freeze the sample before evaluation and distinguish tuning overlap, untouched cases, live
provider results and offline replay. Native Google authorization must be working to claim a
live mailbox integration result. The audit makes no paid inference calls; network/provider
costs are not metered.

The 2026-11-18 local audit keeps its frozen sample, per-application source provenance,
independent adjudications and provider-limit notes in `.run/recipient-audit-20261118/`.
That private data is deliberately excluded from source control and application bundles.
