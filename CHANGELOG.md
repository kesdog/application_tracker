# Changelog

## Unreleased

## 0.19.0 — Android uploads and existing workspace recovery

- Open Android's native document picker for full-workspace CV, document-library and backup uploads, with supported file-type filters and read access to explicitly selected documents.
- Add Connect and sync this workspace on desktop to restore an existing Google workspace, including files first uploaded from a phone.
- Reuse account recovery when pairing a phone from an unenrolled desktop, preserving the existing cloud workspace and refusing unsafe local-data replacement.
- Refresh both Android preview downloads to version 0.19.0, build 9, with native file-picker unit tests and account-setup regressions.

## 0.18.0 — Shared document library and background sync

- Synchronize library CVs and motivation letters through their own encrypted channel, including filenames, creation dates, file contents and reviewed deletions.
- Automatically share CVs, contacts, follow-up templates and motivation-letter templates between full workspaces connected to the same Google account.
- Persist Drive change-feed cursors for personal data, library files and letters to fetch subsequent changes without repeatedly rediscovering cloud files.
- Open the saved Android workspace immediately and catch up in the background, including offline startup.
- Refresh the document library and General CV after imports, with a manual Refresh documents action for immediate sync.
- Refresh both Android preview downloads to version 0.18.0, build 8.

## 0.17.0 — Motivation letters and encrypted phone sync

- Add optional motivation-letter templates, a variable editor, reviewed AI generation, versioned PDF/TXT attachments and REST/MCP agent support.
- Add independent phone letter editing, PDF/TXT import/export, local provider settings and an encrypted letter/evidence channel in Google Drive app data.
- Preserve existing local phone vaults while explicitly migrating records and letters to a paired Google workspace; keep provider credentials on the device.
- Extend Android native Google, file-picker and provider request services, with refreshed preview APKs at Android version code 6.
- Add opt-in encrypted sync for the General CV, application CV files, saved contacts/recipients and discovered recipient candidates, with review for concurrent changes and device-local approval.
- Make imported contacts available as selectable form autofill suggestions and imported CVs available to the existing follow-up evidence/tailoring workflow.
- Start desktop Google/ChatGPT authorization in the system default browser with browser-bound callbacks, and route Android web sign-in links to the default browser. Android Drive consent continues to use Google's native authorization screen.
- Allow explicitly seeding an authenticated empty account workspace from an existing desktop, preserving its local records and the phone pairing; reject seeding when cloud records already exist.
- Add redacted Android sync diagnostics and original Google error codes, plus rotation-safe WebViews and system-bar/keyboard insets, with refreshed preview APKs at Android version code 4.
- Add native Android Google startup, offline access and account-based sync recovery, with updated preview APKs at Android version code 3.
- Add a separate signing-free preview release workflow using annotated `preview-v*` tags and the full Windows/Linux/Android/browser test gate.
- Publish tested preview installers and APKs as GitHub prereleases with source-bound manifests and checksums, while keeping production signing and stable update feeds restricted to the protected release workflow.

## 0.16.0 — Android workspace previews and linked-mail updates

- Add the experimental ARM64 Android workspace host with an in-process Python API, device-local credentials, native Google Drive consent and browser-based ChatGPT sign-in.
- Extend encrypted sync projections and merge coverage, and improve automatic sync recovery and progress reporting.
- Add linked-email scan queues, interview extraction and mail-classification improvements while retaining review for ambiguous evidence.
- Separate AI provider adapters and improve Android routing, connection settings and workspace navigation.
- Include downloadable lightweight phone-client and full-workspace preview APKs with checksums in `apks/`.

Android downloads are debug-signed test builds. Live sign-in, installation and multi-device behavior still require physical-device acceptance.

## 0.15.0 — Android phone CI and targeted updates

- Build, lint, test and verify the phone-client APK in CI, with a separate preview
  application ID and a persistent signing identity for production upgrades.
- Preserve annotated release tags during checkout and validate the exact commit,
  main ancestry and increasing Android version code before release builds.
- Publish separately signed update feeds for Windows, Linux packages and Android;
  phone and desktop consumers reject other clients, OS targets and architectures.
- Check for optional updates at startup. Windows verifies, backs up, installs and
  restarts after one app Update action; Android verifies the APK and hands it to
  the required system installer. Later and Skip this version remain available.
- Keep macOS release signing deferred. Native Google OAuth and desktop migration
  for the phone shell, live signing services and physical-device acceptance remain
  separate operator gates.

## 0.14.1 — Mail matching, recipient research and document tailoring

- Improve incoming and sent-mail matching, multilingual lifecycle detection, sender filters and replay of unresolved messages after classifier upgrades.
- Add durable recipient investigations with bounded source and mailbox evidence, renewable leases, agent handoff and an optional local Codex consumer.
- Add reviewed AI follow-up and template generation using explicit provider/model choices, with revision checks before applying generated content.
- Add a reusable document library and selected CV/letter text for tailoring, with bounded PDF/DOCX/text extraction.
- Improve application cards, table/export filters, breadcrumbs, scrolling, settings and the independent phone interface.
- Separate backend routes/runtime and frontend API/session/navigation responsibilities, with expanded regression coverage.

- Expand the reusable release gate to Windows, Linux and both macOS architectures,
  with native frozen-process, installer, migration/recovery and production phone
  package/offline-shell checks.
- Separate desktop server/UI adapters, use installed platform data directories,
  reject competing desktop workspace owners and occupied ports before startup.
- Add Windows user installers, Linux deb packaging, Mac DMGs, protected signing
  and notarization, coherent release hashes/provenance and draft-only publication.
- Add an approved, atomic public phone PWA deployment workflow and operator
  upgrade/restore guidance. Signing, hosting and real-device acceptance require
  owner configuration; native store apps and automatic updating remain later work.

## 0.13.0 — Phone sync, optional connections and localization

- Add an independent offline phone app with encrypted IndexedDB storage, direct Google Drive sync, compatibility probes and QR pairing from the desktop.
- Add public-only phone packaging and cross-language protocol, recovery and sync coverage.
- Keep Google, ChatGPT and Claude connections optional, with guided setup, secure credential storage and explicit account and usage controls.
- Add optional Google workspace sign-in while preserving local tracking without sign-in.
- Add persisted English/French interface settings, including hints, errors and accessible labels.
- Keep follow-up email language independent of interface language, with saved message versions and explicit review before using rewritten content.
- Improve mailbox scanning, evidence matching, deduplication and date boundaries, with review for ambiguous messages.
- Add pause and priority controls for recipient research, including rejection of results from revoked leases.
- Modernize shared PrimeVue controls, settings navigation, appearance and direct Gmail message links.

Offline checks cover synthetic providers and phone replicas. Live provider consent, production hosting, physical Android/iPhone behavior and signed upgrades require separate acceptance.

## 0.12.0 — Release foundations

- Add reviewed, bounded CSV/XLSX import with column mapping, row validation, duplicate choices and transactional replay receipts.
- Add persistent account-scoped email review with link/create/dismiss actions, explicit employer-reply recording and reminder decisions.
- Add duplicate consolidation that retains original history and avoids reparenting synchronized entity IDs.
- Add Trash restoration, full backup downloads, isolated ZIP recovery verification and packaged Windows recovery commands.
- Verify document checksums and close SQLite backup handles promptly on Windows.
- Prevent spreadsheet formula interpretation, limit document uploads, catch up posting checks after restart and discard checks for changed source URLs.
- Surface application deadlines and other upcoming work on the dashboard.
- Add an optional encrypted hosted credential vault, `.env` setup and a Google Compose overlay. Local OS-vault behavior remains the default.
- Include the pending desktop sync, onboarding and UI improvements in the reviewed release baseline.
- Add hashed runtime/development locks, pinned container bases and a paired Linux/Windows CI candidate gate.
- Give non-editable container installs an explicit migration/UI resource root, verified by the installed-image smoke check.
- Exercise installed artifacts and the Windows executable, including startup, migrations, persistence, uploads and backup/recovery.

Live Google/HTTPS/physical-phone acceptance, the independent offline phone replica, stable publication/signing, and opt-in upgrade installation remain gated work. This release does not claim those capabilities complete.
