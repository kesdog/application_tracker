# Cross-platform releases

## Preview releases without production signing credentials

Use an annotated `preview-v<application-version>-<number>` tag, for example
`preview-v0.16.0-1`, on a commit already pushed to `main`. The application version
stays in the normal six version fields; the final number distinguishes preview
publications. Existing tags are immutable. If Android application changes require
a new installable version, increment `android_version_code` as usual.

```powershell
git tag -a preview-v0.16.0-1 -m "Application Tracker 0.16.0 preview 1"
git push origin preview-v0.16.0-1
```

`.github/workflows/preview.yml` validates the annotated tag, exact checkout and
main ancestry, then runs the full reusable CI suite. It has no production signing
secrets or signing environments. Windows/Linux unit, migration, frozen app,
installer and container checks, phone browser/offline tests, and Android lint,
JVM, APK verification and emulator tests must all pass before publication.

The final job collects only the tested unsigned Windows installers/ZIP, Linux
packages, preview Android APK, phone web ZIP and their matching build receipts.
It verifies source/version/target and the APK hash, then publishes a GitHub
**prerelease**, explicitly excluded from latest. `preview-manifest.json` and
`SHA256SUMS` record the exact assets and source commit. Logs, CI images, private
configuration and production update feeds are excluded from those downloads.

Windows previews are unsigned. Android still needs an installable debug signature
and uses `com.applicationtracker.phone.preview`, separate from production.
Debug certificates may differ across CI runs; back up preview data before
replacing a test installation. No production signing certificate, update-feed key,
registry promotion or iOS signing is required. Native macOS/iOS packaging remains
deferred. Publishing previews does not change `v*` production signing policy.

For a manual rerun, select the existing preview tag in **Preview release → Run
workflow**. A production tag or branch is rejected. Publication refuses to reuse
an existing GitHub Release; use a new preview number for a new publication.

## Shared test gate

The required `release-gate` check calls `ci.yml` on every PR and main push. It
runs the hashed Python/frozen pnpm environment, full offline suite, installed
distribution smoke and native PyInstaller smoke on Windows 2022 and Ubuntu 24.04.
The Android phone APK has its own lint, signature, unit and emulator checks.
macOS builds/signing are deferred. Phone web packaging and Chromium/WebKit
offline shell checks run separately. A failed, cancelled or skipped dependency
fails the aggregate. PR jobs have read-only tokens and receive no signing secrets.

The Python 3.13.17, Node 24.19.0 and pnpm 11.19.0 pins live in
`.github/actions/setup/action.yml`. Python locks include platform markers and
hashes; do not drop `--require-hashes` to work around a missing Mac dependency.
Pip caches follow the lock hash. Review action SHA changes like dependency updates.

## Repository setup (owner action)

Configure branch protection for the existing **Release gate / release-gate**
check. Do not require a matrix job which can change when platforms are added.
Protect `v*` tags with a repository ruleset restricting creation, updates and
deletion to release owners. Require annotated tags; signed tags are preferred.
The workflow rejects tags outside main's history and mismatched versions.

Create the following GitHub environments **before enabling releases**. Restrict
them to protected version tags (or main for phone deployment) and add required
human reviewers. Enable prevent self-review only when another trusted reviewer
is available; a sole maintainer otherwise cannot approve their own release.
A YAML `environment:` name alone does not
configure approval protection. Credentials belong only in these environments,
never repository-level secrets available to other workflows or in Git.

| Environment | Secrets | Variables |
| --- | --- | --- |
| `release-signing` | `WINDOWS_CERTIFICATE_PFX` (compatible exportable base64 PFX), `WINDOWS_CERTIFICATE_PASSWORD`; `ANDROID_KEYSTORE_BASE64` (base64 keystore), `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD` | `WINDOWS_TIMESTAMP_URL` (certificate provider's RFC 3161 service) |
| `release-publish` | `UPDATE_SIGNING_PRIVATE_KEY` (Ed25519 PKCS8 PEM); scoped GitHub token publishes | none |
| `phone-production` | `PHONE_SSH_KEY` (dedicated deployment key), `PHONE_SSH_KNOWN_HOSTS` (independently verified host keys) | `PHONE_SSH_HOST` (`user@host`), `PHONE_DEPLOY_ROOT` (dedicated absolute directory), `PHONE_PUBLIC_URL` (HTTPS origin, no trailing slash) |

Windows runners need Inno Setup 6 and Windows SDK `signtool`. Native Linux
packages target Ubuntu 24.04 x64 or compatible newer glibc, not arbitrary Linux
distributions. Routine CI Windows installers are labelled `unsigned`; Android
preview APKs use a separate package ID and are test candidates.
The Linux desktop launcher opens the browser and runs in a terminal until Ctrl+C.
Windows/macOS use a tray; `--headless` offers a browser/CLI fallback. Smoke tests
exercise the process without requiring a graphical session.

## Prepare and promote a release

1. Update `pyproject.toml`, `backend/app/__init__.py`, `frontend/package.json`,
   both public web manifests and `packaging/application.json` to the same version.
   Update `CHANGELOG.md`. Use `X.Y.Z` or `X.Y.Z-alpha.N`, `-beta.N`, `-rc.N`.
   Increment `android_version_code` in `packaging/application.json` for each
   published version. Both Android package ID and version are read from this file.
   Compact sync has its own version; application version bumps do not bump it.
2. Run `python scripts/release_check.py`, `scripts/test.py --full` using the
   project venv, then merge to main. Review the Windows/Linux and Android candidates.
3. Create a signed (`git tag -s vX.Y.Z`) or protected annotated
   (`git tag -a vX.Y.Z`) tag at that main commit and push the tag. Do not move or
   reuse a version tag. Manual release dispatch also requires selecting the tag.
4. `release.yml` reruns the entire reusable gate at the tag commit. Only after it
   succeeds do protected jobs build and sign the Windows app/installer and Android
   APK, and build the Linux `.deb`, OCI image and phone public ZIP. Missing secrets
   fail visibly; there is no unsigned stable fallback. macOS is not a dependency.
   Checkout uses the exact commit SHA so it cannot overwrite an annotated tag
   with its peeled commit; validation still requires the annotated tag and main ancestry.
5. Approve registry promotion. GHCR receives
   `ghcr.io/kesdog/application_tracker:X.Y.Z`; the workflow refuses an existing
   version. `ApplicationTracker-oci.json` records its immutable digest. No `latest`
   tag is updated. Publishing an image does not deploy a workspace.
6. The production workflow verifies platform completeness and matching build receipts,
   generates `release-manifest.json`, `SHA256SUMS` and signed per-client update feeds, attests the assets, and
   creates a **draft** GitHub Release. Prerelease tags get the prerelease flag.
   Review notes, signatures and acceptance evidence, then publish manually.
   Upload failures can leave an image published and no Release; report that state,
   do not overwrite the image to conceal it. Resolve failed promotion explicitly.

Checksums detect corruption. Verify GitHub provenance as well, for example:

```sh
gh attestation verify ApplicationTracker-phone.zip \
  --repo kesdog/application_tracker \
  --signer-workflow kesdog/application_tracker/.github/workflows/release.yml \
  --source-ref refs/tags/vX.Y.Z --deny-self-hosted-runners
```

## Public phone PWA deployment

PWA distribution works without native app-store projects. Choose a dedicated
public HTTPS **origin**: assets and the worker use `/phone/`, `/assets/`, `/icons/`
at the origin root. A repository-subpath host requires additional routing and is
not the supplied deployment target. Configure a separate Google Web OAuth client
with this origin in the desktop client's Google project; no client secret goes
in the ZIP. Users may supply the public client ID in advanced settings.

On a controlled Linux static host, provision a dedicated deployment user and
`PHONE_DEPLOY_ROOT/releases`, and configure HTTPS nginx using
`packaging/phone/nginx.conf`. Its root points to `PHONE_DEPLOY_ROOT/current`.
Only that deployment root should be writable by the SSH key. The host requires
Python 3, GNU `mv`, SSH and no tracker backend. Other CDNs can deploy the ZIP and
honor its `_headers`; configure equivalent CSP/cache rules when unsupported.

After publishing a Release, dispatch **Approve phone PWA deployment** from main
with its tag. The protected job verifies the published artifact's GitHub
attestation and tag, uploads only the public ZIP, validates members, extracts to
a new version directory, and atomically switches `current`. Old releases remain
available. It checks the deployed manifest version; a failed check leaves the
deployment failed for operator recovery. Roll back by atomically pointing
`current` to a retained version's `dist`; never clear browser IndexedDB.

Install on Android using the browser's Install/Add to Home Screen action. On
iPhone, use Safari → Share → Add to Home Screen. Pair from desktop, keep recovery
material separate, and test offline unlock and edits before relying on it.
The worker refreshes shell caches only; encrypted local data remains in IndexedDB.

## Acceptance and deliberately later work

CI evidence proves synthetic behavior, including old-database backup/restore,
cross-language sync vectors, process persistence, port/workspace collision
rejection, and production PWA shell/offline reload. It does not prove live
OAuth, graphical launch, Gatekeeper on a downloaded installer, physical-phone
storage retention or provider review. Record those checks per release on clean
Windows/Linux plus real Android and iPhone devices. macOS acceptance is deferred
with its build and signing work. Require the current Windows/Linux, Android and
phone-web Actions checks before promoting a release.

AppImage, MSI, Linux arm64, macOS release signing and optional store tracks remain
later enhancements. The phone-client Android APK is built directly from `android/`;
the experimental full-Python workspace is excluded. See UPGRADING.md for the
optional Windows/Android update flow. No iOS native binary is advertised.
If adding Capacitor, wrap only the independent phone UI. Use a system-browser
OAuth/PKCE native Authorization adapter, separate client registrations, protected
store credentials and monotonically increasing Gradle/Xcode build numbers.
Do not reuse the browser popup flow in WKWebView or embed the Python server.
Play/TestFlight upload is not production store approval.

References: [GitHub runner labels](https://docs.github.com/en/actions/reference/runners/github-hosted-runners),
[reusable workflows](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows),
[PyInstaller native bundles](https://pyinstaller.org/en/stable/usage.html),
[Inno running-process handling](https://jrsoftware.org/ishelp/topic_setup_closeapplications.htm),
[Apple notarization](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution).

## Client-targeted updates and key continuity

Production release builds use the checked-in public Ed25519 key in
`packaging/update-public-key.json`. The matching private key belongs only in
`release-publish` as `UPDATE_SIGNING_PRIVATE_KEY`. The signed payload is base64
encoded so Python and Android verify exactly the same bytes. Each payload has
one installer, exact client/OS/architecture, version/commit, URL, size and SHA-256.

Windows reads only `updates-desktop-windows-x64.json`; Android reads only
`updates-android-universal.json`. Linux package consumers have their separate
`updates-desktop-linux-x64.json`; Linux installation remains operator-managed.
PWA assets and OCI images are never offered as desktop or APK installers.
Prereleases and CI previews never enter stable feeds. A preview APK uses
`com.applicationtracker.phone.preview`; production uses `com.applicationtracker.phone`.
Android also compares the downloaded APK certificate with the installed app.

Never regenerate either the Android keystore or update-feed key for each build.
Changing them breaks continuity with installed clients. Back up the ignored local
signing material securely outside this checkout. Only public key/configuration,
public certificate hashes and build receipts belong in artifacts. A first install
of the new updater-capable version is required for older desktop versions which
had no update client.

The current Windows signer supports an existing exportable PFX. Modern public
code-signing keys generally use hardware/cloud services; choose that provider and
adapt the signing job before purchasing credentials. CI unsigned candidates do
not require those credentials and are not promoted into stable update feeds.
