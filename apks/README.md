# Android downloads — 0.16.0

Open these links on your Android phone to download the APK directly from GitHub.

| Download | Contents | Device |
| --- | --- | --- |
| [Full workspace APK](https://github.com/kesdog/application_tracker/raw/refs/heads/main/apks/ApplicationTracker-0.16.0-workspace-arm64-debug.apk) | Experimental full tracker interface and Python backend, with local storage and native connection adapters | ARM64, Android 8 or later |
| [Lightweight phone APK](https://github.com/kesdog/application_tracker/raw/refs/heads/main/apks/ApplicationTracker-0.16.0-android-universal-preview.apk) | Independent encrypted phone workspace | Android 8 or later |

The variants use different Android package IDs and can be installed together.
Both use debug signing and version code **4**. The lightweight package is
`com.applicationtracker.phone.preview`; the full workspace is
`com.applicationtracker.workspace`.

The full workspace includes native Android Google startup and account-based sync
recovery. The lightweight phone shell is a separate application.
Build 4 adds sync diagnostic reports and preserves the current form when rotating.

Android may ask you to allow installation from the browser or file manager used
to open the download. Review its installation prompt. Keep a separate backup of
important data before testing; live provider sign-in and physical-device behavior
still require acceptance. See [the Android guide](../android/README.md).

[SHA256SUMS](SHA256SUMS) records the exact files checked into this version.
The dependency-probe project is a separate diagnostic experiment; the downloads
above are the two tracker applications.
