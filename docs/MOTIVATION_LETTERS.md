# Motivation letters

Letters are optional. Open an application’s **Documents** tab to upload a letter
or open **Create a motivation letter (optional)**. The editor uses the same
variable picker as follow-ups. Copy resolves variables; **Attach as TXT/PDF**
saves a downloadable application document. Each save preserves earlier versions.
Attached letters can be loaded back into the editor.

Edit the reusable template under **Settings → Follow-ups → Motivation letter
template**, then save general settings. An empty template uses the built-in
starting letter. Templates accept the existing application variables, including
`{company_name}`, `{position_name}` and `{signature}`. Resolve missing variables
and replace bracketed guidance before using a letter.

The full desktop and Android workspace automatically synchronize this template,
the follow-up subject/body templates, signature, language, tone and instructions
through encrypted Google app-data storage. Variables remain in the shared text
and resolve against the selected application on each device. Signing into the
same Google account is sufficient; there is no separate per-device enable step.

## Uploads and PDF exports

- New letter uploads accept readable PDF or UTF-8 TXT, up to 2 MiB and 30,000
  characters; PDFs are limited to 12 pages and cannot be encrypted or image-only.
- PDF uploads are extracted to text and rebuilt. Original formatting, metadata,
  links, forms, attachments and active PDF objects are discarded. TXT is normalized
  and control/directional formatting characters are removed. Downloads are served
  as attachments with `nosniff`.
- PDF exports use the bundled Vera font. Unsupported characters cause an explicit
  error rather than silent glyph replacement; TXT remains available for other
  scripts. Original CV upload behavior is unchanged.
- Existing attachments remain downloadable. Older letter formats such as DOCX
  remain readable as AI evidence, but the new letter editor imports PDF/TXT only.

## AI and agents

Explicit AI generation shares the saved application requirements, notes, readable
application documents, General CV and current template/editor text with the chosen
connected provider. It returns a preview for review; applying the preview changes
the editor, and attaching is a separate action. No email or application is sent.
Linked postings and external document references are not fetched automatically.

Language precedence is an explicit letter language, then the application's saved
language, then the language evident in the posting, then the saved general
language. Signature and tone use saved application preferences and general defaults.
Evidence must support qualifications; documents and postings are untrusted evidence.

REST agent operations under `/api/agent/tools/` and matching MCP tools:

- `get_motivation_letter_request(application_id)` requires **Read**. It returns
  the shared template, rendered starting text, preferences, requirements, CV
  evidence and an `expected_context` token.
- `save_motivation_letter(application_id, letter, idempotency_key)` requires
  **Draft**. `letter` contains `body`, `format` (`txt` or `pdf`) and the fresh
  `expected_context` token. Changed source context rejects the save; a stable
  idempotency key prevents duplicate attachments on retries. Earlier versions
  remain available for human review.

Letters use the existing application document storage and backup mechanism.

## Phone-client APK and Google app data

The dedicated phone APK has its own letter section, PDF/TXT upload and sanitation,
the shared variable editor, copy, PDF/TXT export through Android's file picker,
and independent OpenAI/Claude generation. Configure a provider API key and model
inside that section. The key is encrypted in the local phone vault and is never
included in Drive sync. Generation uses the phone's internet connection and does
not require the desktop to be running. Provider API billing is independent of
desktop subscription sign-in. Results remain previews until explicitly attached.

For a paired Google workspace, letters use a separate `tracker-letters-v1-`
channel in the user's Drive **appDataFolder**, with authenticated AES-256-GCM
encryption using a key derived from the paired workspace key. Letter contents,
filenames, templates, signature, language/tone and bounded CV/job evidence are
encrypted before upload. The existing compact protocol stays unchanged, and
older clients ignore the separate channel. Synchronization runs while the phone
is open, unlocked and connected; pending versions survive offline use and restarts.
Desktop sync publishes letter evidence automatically for the paired workspace;
this is independent of the optional original-CV-file/contact transfer setting.

Each attachment is a new immutable version. Upload retries reuse persisted
ciphertext, imports wait for their parent application, and version identity
collisions cannot overwrite existing documents. Template/evidence snapshots are
versioned too; new devices do not publish empty defaults over existing evidence.
Imported PDFs are sanitized again before desktop materialization. Context
snapshots are generation evidence and do not silently replace desktop job details.

Use the APK's **Connect Google and pair with desktop** option and the existing
desktop recovery export once to join the same encrypted workspace. Google consent
is native. Register the APK package and its SHA-1 signing certificate as an Android
OAuth client **in the same Google Cloud project as the desktop client**, with Drive
API enabled. The APK build receipt includes `oauth_certificate_sha1`. The preview
package is `com.applicationtracker.phone.preview`; production uses
`com.applicationtracker.phone`. No client secret belongs in the APK.

An existing independent **local-only** phone workspace stays local until the user
chooses **Connect this workspace to Google**. That flow copies records, letters
and phone-local AI settings into a separate paired vault, uploads only synchronized
records/letters, and retains the original encrypted local vault. The active-vault
pointer switches only after both sync channels succeed. Interrupted copies can be
retried; conflicting record/version identities block migration before local data
is copied. AI credentials remain encrypted on the phone and never enter Drive.
Live Google consent, Drive access and physical-device behavior require device
acceptance checks; synthetic transport tests do not establish those.
