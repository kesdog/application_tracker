# Android downloads — 0.19.0

Open these links on your Android phone to download the APK directly from GitHub.

| Download | Contents | Device |
| --- | --- | --- |
| [Full workspace APK](https://github.com/kesdog/application_tracker/raw/refs/heads/main/apks/ApplicationTracker-0.19.0-workspace-arm64-debug.apk) | Experimental full tracker interface and Python backend, with local storage and native connection adapters | ARM64, Android 8 or later |
| [Lightweight phone APK](https://github.com/kesdog/application_tracker/raw/refs/heads/main/apks/ApplicationTracker-0.19.0-android-universal-preview.apk) | Independent encrypted phone workspace with native Google pairing and motivation letters | Android 8 or later |

The variants use different Android package IDs and can be installed together.
Both use debug signing and version code **9**. The lightweight package is
`com.applicationtracker.phone.preview`; the full workspace is
`com.applicationtracker.workspace`.

The full workspace includes native Android Google startup and account-based sync
recovery. The lightweight phone shell is a separate application.
Build 6 adds motivation-letter editing and PDF/TXT attachments, native phone file
export and provider services, encrypted letter/evidence sync and explicit local
phone workspace migration. Web sign-in links use the default browser.

Full-workspace build **9** automatically synchronizes CVs, document-library files, contacts, follow-up
templates and motivation-letter templates through encrypted Google app-data
storage. Sign into the same Google account on each device; no per-device enable
switch is needed. Template variables remain in the shared text and resolve for
the selected application in the mobile editors. Update the desktop app too so
both devices can read the shared template format. This build also fixes the
native Android account connection for the letter and CV sync channels. Saved
Android workspaces open immediately while cloud catch-up runs in the background.
Incremental Drive cursors avoid repeated discovery, and **Refresh documents**
syncs and reloads the document library and General CV on demand.

Build **9** restores the native Android document picker for uploads. On desktop,
**Connect and sync this workspace** restores the existing account workspace,
including workspaces and files first created on a phone.

Install the full-workspace APK over the existing installation to keep local data.
Its package and signing certificate match the previous download. The lightweight
phone client does not import CVs or contacts. Sync diagnostic reports and rotation
handling are included.

Android may ask you to allow installation from the browser or file manager used
to open the download. Review its installation prompt. Keep a separate backup of
important data before testing; live provider sign-in and physical-device behavior
still require acceptance. See [the Android guide](../android/README.md).

[SHA256SUMS](SHA256SUMS) records the exact files checked into this version.
The dependency-probe project is a separate diagnostic experiment; the downloads
above are the two tracker applications.
