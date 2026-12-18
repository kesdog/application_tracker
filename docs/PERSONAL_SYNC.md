# Encrypted CV and contact sync

The full desktop and Android workspace supports an additional, optional data
channel. In Settings → Connections → device sync, enable **Encrypted CVs and
contacts** on each device and choose **Save and sync**. The lightweight phone
client synchronizes compact application state and motivation letters through a
separate encrypted channel; see [motivation letters](MOTIVATION_LETTERS.md).

The additional channel includes:

- The General CV, including its original file and filename.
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
letter attachments and templates. Original CV files remain opt-in. Application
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
CV, the previous file is preserved in the device's document history. Disabling the option stops personal-data transfer
on that device; it does not delete existing encrypted cloud history.

After import, application contacts and saved/discovered recipients are available
in the application form's address book and field suggestions. Selection is manual
and preserves source information. The General CV and application CVs are restored
to the existing document locations, so follow-up evidence and tailoring can use
them through the existing review workflow. Sync itself sends no email and starts
no AI request.
