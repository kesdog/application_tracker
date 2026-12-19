# Encrypted CV and contact sync

The full desktop and Android workspace automatically synchronize one user's data
across devices connected to the same Google account. Android sign-in restores the
workspace; desktop loads it with **Connect and sync this workspace**. CVs,
contacts and shared templates require no separate category switches.
Sync checks run at startup and about every 30 seconds while the workspace is
running, with retries after connection failures. Offline changes are retained.
**Sync now** remains available for an immediate check. The lightweight phone
client synchronizes compact application state and motivation letters through a
separate encrypted channel; see [motivation letters](MOTIVATION_LETTERS.md).

After the first setup, the full Android workspace opens its saved local database
immediately, including when offline. Startup catch-up runs in the background.
Personal data, library files and letters each save a Drive change-feed position
in that database, so reopening requests subsequent changes. A first connection
or an expired Google cursor requires discovery; already received files are kept
locally and are not downloaded again. The Documents page offers **Refresh
documents** to sync on demand and reload both the library and General CV. It also
updates when background sync imports a document.

Either device can create the workspace first. On a new desktop, connect the same
Google account, then use **Connect and sync this workspace** under device sync in
Settings → Connections. It restores the workspace already created on the phone,
including its document library and General CV. **Pair phone** also reuses that
account workspace. Once connected, uploads from either device travel both ways.
An existing desktop with separate local application records requires a reviewed
merge before joining a populated cloud workspace; setup preserves those records.

The additional channel includes:

- Follow-up subject/body and motivation-letter templates, including their literal
  `{company_name}`, `{position_name}` and other supported application variables.
  Signature, language, tone and drafting instructions travel with the templates.
  The full mobile editors resolve variables from the selected application.
- The General CV, including its original file and filename.
- Document library CVs and motivation letters, including their original filenames,
  creation dates and file contents. Additions and reviewed deletions sync without
  requiring an application. Library events have their own encrypted channel,
  which older clients ignore. Update both desktop and the full APK to transfer
  these files.
- CV files attached to active applications, including web references. Local disk
  references outside the workspace are not uploaded. The existing 20 MiB file
  limit applies.
- Saved application contact names, email addresses and telephone numbers.
- Saved follow-up recipients and their source links, without message content.
- Discovered recipient candidates and bounded source evidence. Imported findings
  remain suggestions requiring review; verification, message approval and account
  credentials are not transferred.

Notes, application descriptions, message bodies, provider tokens and local file
paths are excluded from this optional CV/contact channel. The independent letter
channel carries bounded CV text and job requirements for phone generation, plus
letter attachments and templates. Original CV files synchronize automatically in
the full workspace. Application
summaries still use the existing compact format.

Each personal-data event is compressed and encrypted with AES-256-GCM before
upload. Its filename, file bytes, contact values, changes and causal parents are
inside the ciphertext. Drive object names contain random event IDs. A key derived
from the paired workspace key separates this channel from compact sync. Metadata
and workspace identity are authenticated; malformed, tampered or oversized records
are rejected.

**Recovery trusts the connected Google account.** The app's existing account
recovery mechanism stores the workspace recovery key in Drive app data so another
authorized device can restore it after sign-in. This is account-recoverable
encryption, not a promise that the storage provider cannot recover the key. Keep
portable backups and protect the connected account.

Local changes are saved first. Small events are grouped into encrypted bundles
to avoid one network request per contact. Persisted upload intents support retries
without duplicate logical edits. The pre-release per-record journal is republished
in bundles without changing event identities; its old cloud files are retained.
Independent contact-field
changes merge. Competing CV/contact values keep the local version and appear for
explicit version review. Before an incoming change replaces or removes a General
CV, the previous file is preserved in the device's document history. Concurrent
template edits also preserve the local version for explicit conflict review.
Updating an older installation enables automatic transfer; disconnecting Google
leaves local data and existing encrypted cloud history intact.

Templates are stored as authored text and applied to local settings with revision
guards. New devices' untouched defaults do not replace saved templates. Imports
do not rewrite previously prepared messages or approve anything. Open clean
settings forms refresh after sync; unfinished edits remain available for review.
Update both desktop and the full APK to read the new template event type.

After import, application contacts and saved/discovered recipients are available
in the application form's address book and field suggestions. Selection is manual
and preserves source information. The General CV and application CVs are restored
to the existing document locations, so follow-up evidence and tailoring can use
them through the existing review workflow. Sync itself sends no email and starts
no AI request.
