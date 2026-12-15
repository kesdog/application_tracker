# Development checks

Preview publication (`preview.yml`, `preview-v*` tags) runs the complete reusable
offline/native/browser/emulator gate without production signing credentials.
Production publication (`release.yml`, `v*` tags) adds the protected signing,
signature verification, registry and signed-update-feed checks. Preview tags
cannot enter that production path. `tests/test_preview_release.py` owns preview
source/target isolation, artifact completeness, hash validation and publication
allowlists. Native iOS packaging is deferred; no iOS signing job is run today.

Use the project virtual environment from the repository root:

```powershell
.\.venv\Scripts\python.exe scripts/test.py --list
.\.venv\Scripts\python.exe scripts/test.py --changed
.\.venv\Scripts\python.exe scripts/test.py --changed --base origin/main
.\.venv\Scripts\python.exe scripts/test.py --segment applications
.\.venv\Scripts\python.exe scripts/test.py --segment followups toolbox
.\.venv\Scripts\python.exe scripts/test.py --full
```

`--changed` includes staged, unstaged, deleted and untracked files. `--base` also
includes committed changes. Use `--files <paths> --dry-run` to inspect selection.
Use `--segment` for focused iterations and `--full` before pushing.

The full gate builds and type-checks the frontend, checks installed Python
dependencies, then runs all application, toolbox and runner tests. The toolbox
is independent: routine follow-up checks run the app's adapter tests, while
`--segment toolbox` runs the vendored library tests. `--full` runs both once.

For a clean release environment, install `requirements-dev.lock` with
`pip install --require-hashes -r requirements-dev.lock`, then install the app and
vendored toolbox with `--no-deps --no-build-isolation`. The universal lock contains
platform markers and includes the build/test/search dependencies. Regenerate both
locks with uv 0.13.5 and `python scripts/lock.py` after a reviewed dependency change.

`python scripts/artifact_smoke.py` exercises the installed distribution, compiled
UI, migrations, persistence, document upload and backup/recovery with synthetic
data. Windows builds also support `APP_DESKTOP_SMOKE=1` for a noninteractive
start/health/shutdown check. `.github/workflows/release-gate.yml` requires Windows/Linux desktop gates and the Android phone gate and retains candidate installers/images and logs. It does not
establish live OAuth, physical-phone acceptance or signing/upgrade readiness.
CI pins Python 3.13.17 across Windows and Ubuntu; macOS release work is deferred;
local validation also covers the installed Python 3.12.14 runtime. The required
wrapper calls `.github/workflows/ci.yml`. Every native runner builds and smokes
its frozen candidate; Ubuntu also exercises the installed container and phone
public ZIP with Chromium/WebKit offline-shell checks. See `docs/RELEASING.md`
for protected release setup and the separate physical-device acceptance gates.

Tests belong in `backend/tests/<segment>/` and `frontend/tests/<segment>/`.
`--list` is the current segment registry; runner checks live in `tests/`.
Put reusable setup in support modules or fixtures rather than importing helpers
from collected test modules. Each database-backed test keeps an isolated
workspace and app lifespan. Temporary workspaces are under ignored `.run/`.

Backend source selection follows the consumer map in `scripts/test.py`;
frontend selection follows local imports transitively. Shared and unknown
source files deliberately select broader checks. Dependency, build, deployment,
runner and generic test-support changes select the full applicable suites.
Update the consumer map when adding backend modules or cross-feature consumers.
The selector cannot infer every runtime/data dependency; include extra segments
or run `--full` when a change crosses those boundaries.

Default validation is offline. Live Google probes require explicit operator
opt-in and independently authorized test accounts; they are not part of routine
local or CI runs. Do not give CI a personal mailbox or workspace database.

Use `--segment sync auth system tooling` when changing the independent phone
entry, shared protocol or protected compatibility endpoints. `frontend/tests/sync/`
owns browser replica tests and Python interoperability fixtures. The optional
visible-browser fixture uses `vite build --mode phone-e2e` and
`backend/tests/sync/browser_server.py`; this mode writes only under `.run/` and
must never be deployed. A normal production build followed by
`python scripts/package_phone.py` creates the public-only static phone package.

The detailed coverage inventory and review notes are maintained locally in
ignored `test.md`. It is intentionally separate from this public contributor
guide and must not be force-added to Git or included in application bundles.


The Android phone-only project uses `android/gradlew` with JDK 17, Gradle 8.9
(checksum pinned) and SDK/build tools 35. After the frontend production build,
`python scripts/build_android.py` runs Android lint/JVM tests, verifies phone-only
APK assets, package/version and certificate, and writes a candidate receipt.
CI also runs `connectedDebugAndroidTest` in an API 35 x86_64 emulator to create,
edit and reopen an encrypted local workspace. The full-workspace/backend-probe
experiments are excluded. Physical-device/system-installer behavior and live
Google/native OAuth remain operator acceptance checks.

`backend/tests/system/test_client_updates.py`, `tests/test_release_tags.py`,
`tests/test_release.py`, the Android `UpdateFeedTest` and
`frontend/tests/shell/updates.test.ts` own update signature/target isolation,
explicit approval, skip persistence, tag ancestry, version-code and hash checks.
