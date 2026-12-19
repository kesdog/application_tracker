# Android local workspace preview

## Phone-client CI and releases

`android/` is the lightweight phone client selected for CI/CD. The experimental
`full-workspace/` and `backend-probe/` projects are not built or distributed by
this pipeline. CI builds a separate `com.applicationtracker.phone.preview` APK,
runs lint/unit tests and an emulator test which creates, edits and reopens its
encrypted local workspace. Production uses `com.applicationtracker.phone` and
a persistent release signing key; never replace that key between updates.

The checked-in Gradle 8.9 wrapper verifies its distribution checksum. JDK 17,
SDK platform/build-tools 35 and the shared `packaging/application.json` determine
the build. Increment `android_version_code` for each published Android version.
Run `python scripts/build_android.py` after the frontend production build, or
`--release` with the protected keystore environment described in RELEASING.md.
The build verifies APK identity, signature and the exact public phone asset set.

Both Android hosts retain their existing WebView when rotating or resizing, so
the current page, unlocked session and unfinished form survive. The native content
container keeps web controls inside the system bars, display cutout and keyboard
insets in either orientation. The phone instrumentation test checks rotation with
an unsaved application and verifies that the WebView stays inside those bounds.

Production APKs check only `updates-android-universal.json` at startup. They verify
the signed feed, package ID, increasing version code, download hash and existing
APK signing certificate. Installation is optional: Update / Later / Skip this
version. One app Update action downloads and opens the Android installer; Android
still requires its own permission/install confirmation. Updating preserves app
data. Preview APKs do not consume production feeds.

The phone shell supports an encrypted local workspace and native Google consent
for a paired desktop workspace. Motivation letters support offline PDF/TXT upload,
editing and export, plus direct OpenAI/Claude generation using a phone-local API
key. Letters, shared templates and bounded CV/job evidence sync encrypted through
the user's Google Drive appDataFolder; provider credentials never sync. See
[motivation letters](../docs/MOTIVATION_LETTERS.md) for pairing, storage scope and
Android OAuth package/SHA-1 registration in the desktop Google Cloud project.
Existing local-only workspaces can be explicitly copied into a separate paired
vault; the original encrypted copy is retained and activation waits for successful
sync. CI/emulator checks are supporting evidence; live Google consent, Drive
sync, physical-device installation, upgrades and suspension remain acceptance checks.

## Full workspace investigation

Web-based sign-in links open the user's default browser rather than a provider
app or embedded WebView. Android Google Drive authorization uses Google's native
system consent screen: Android OAuth clients do not support the desktop loopback
redirect used by browser-based desktop sign-in.

The full workspace can optionally synchronize the General CV, application CV
files, application contacts, saved follow-up recipients and discovered recipient
candidates. It also synchronizes follow-up and motivation-letter templates with
their application variables, signature, language, tone and instructions. Sign
into the same Google account on each device: transfer is automatic, including
on previously installed devices after this update. No extra CV/template switch
is needed. The full mobile editors use the synchronized templates.
Files and contact values use a separate authenticated encrypted channel; older
compact clients ignore it. Imported candidates remain reviewable suggestions,
and message approval stays local. See [personal sync](../docs/PERSONAL_SYNC.md)
for the scope, account recovery and conflict behavior.

The full workspace also syncs document library CVs and motivation letters. After
initial setup, Android opens its locally saved workspace immediately and catches
up in the background. Durable Drive cursors avoid repeating full discovery on
each launch. **Refresh documents** runs sync and reloads the document library and
General CV on demand. Both desktop and the full APK need this update for library
file transfer; existing local records and files are preserved.

The full workspace uses Android's system document picker for CVs, library files,
letters and recovery uploads. It accepts the formats requested by the current
upload form, returns only a user-selected content URI, and cancels pending picks
on activity shutdown. Local file URLs remain disabled. Picker format tests run
with the full-workspace JVM gate; actual provider selection and upload still need
a physical-device check.

The separate `full-workspace` project is an experimental host for the existing
desktop interface and backend. It now includes native Google Drive consent,
Android Keystore-backed sync keys, and the existing compact encrypted sync
engine. It is not yet a verified tracker APK: Android lifecycle, file handling,
backup, Google consent, and live multi-device sync require device testing. It
is designed to keep the workspace in app-private storage without Google or a PC
to initialize. Do not use valuable data in this prototype.

The `backend-probe` project checks Android-native Python dependencies separately.
It is a dependency experiment, not the tracker. With the
Android tools described below and Python 3.12, set `TRACKER_ANDROID_BUILD_PYTHON`
to the host Python executable and run, for example:

```powershell
gradle -p android/backend-probe :app:installDebugPythonRequirements '-PprobeRequirement=pydantic-core==2.50.1'
```

The current arm64 probe cannot resolve the locked `pydantic-core==2.50.1`,
`cryptography==50.0.2`, `greenlet==3.5.6`, or `lxml==6.1.3` versions from
PyPI and Chaquopy's Android index. `cffi==2.1.1` is also unavailable there.
A minimal pure-Python requirement builds,
so these failures are package compatibility issues, not proof the Android
toolchain itself is broken. The exact Pydantic source was cross-compiled for
ARM64, as were the exact cryptography, CFFI, greenlet, lxml and rpds-py sources. Their ELF
segments have 16 KiB alignment. A separate diagnostic APK packages all five and
runs synthetic validation, encryption, greenlet and XML checks, but has not been run on a device and is
not the tracker. Scripts in `backend-probe/` record the experimental Linux
cross-build steps; `normalize-wheel.py` fixes Android extension filenames.
The full backend and frontend now package into an ARM64 debug APK, but neither
that APK nor its native dependencies have been run on an Android device. The
experimental XML build disables iconv and lzma; compatibility must be resolved
and verified before full functionality is claimed. Do not silently downgrade
desktop dependencies.

`backend/app/android_bridge.py` provides an in-process API adapter for future
native integration; it is wired to the experimental full-workspace shell, which
restricts the caller's origin and frame. The adapter is not itself an
authorization boundary. Streaming, lifecycle, backups, and provider access
still need Android-specific work.

The experimental full-workspace debug APK is built separately from the compact
phone shell below. Build the frontend first, then run Gradle in `full-workspace`
with `-PandroidWheels=<directory>` pointing to the locally cross-compiled Android
wheels. Its output is `full-workspace/app/build/outputs/apk/debug/app-debug.apk`.
It targets ARM64 devices running Android 8 or later. This is a debug build for
testing only, not a release or a safe place for valuable data. It has not been
tested with native Google consent and live Drive on a phone. It requires Google
Play services and an Android OAuth client registered for its actual application
ID and signing certificate. Sign-in here grants Drive app-data access, not Gmail.
Private local builds can use `VITE_PRIMEUI_LICENSE_KEY` from the root `.env.local`;
rebuild the frontend before packaging. Repository APKs exclude installation-local
license values and other private configuration.
Once Google is connected, the experimental host checks for existing compact
sync data and offers one-time setup. Existing encrypted workspaces still require
their private recovery export. After enrollment the foreground worker syncs
automatically, including retrying pending edits and checking for remote changes;
Android may suspend or stop it when the application is not running. Live Google
authorization, cross-client Drive visibility, and physical-device behavior
remain acceptance checks.
The compact sync protocol covers application summaries, tasks, interview
schedules and follow-up state, not uploaded documents, notes, contacts or
message content. A paired existing workspace requires its recovery export and
the same Google account; enrollment refuses to overwrite an existing nonempty
local workspace. Keep a separate backup before experimenting.

This is the first local-only Android shell. It packages the same public phone
assets as the Docker frontend build and needs no hosted site. It does not yet
implement Android Google authorization, QR pairing, local-workspace migration,
or an automated Docker APK build. Release signing is now handled by the CI path above.

With JDK 17, Android SDK 35, Gradle 8.9 and project dependencies installed:

```powershell
pnpm --dir frontend build
.\.venv\Scripts\python.exe scripts/package_phone.py
gradle -p android :app:assembleDebug
```

The resulting debug APK is `android/app/build/outputs/apk/debug/app-debug.apk`.
This is not a release installer. Android WebView must support IndexedDB, Web
Crypto and gzip streams. Test the actual device and upgrades before relying on
the vault. Removing app data or uninstalling deletes local records; there is no
local-workspace backup or migration in this phase. A forgotten passphrase cannot
be recovered. Do not use valuable data until a backup path is implemented.
