# Releasing

The app is released on **Android (Google Play) only** for now. The code is cross-platform;
see [Adding iOS later](#adding-ios-later).

## How a change reaches users

```
feature branch ──PR──▶ main ──▶ Release workflow (GitHub Actions)
  CI: App / check        │        └─ android: build + sign → Google Play "Internal testing"
  CI: Schedule data      │                                        │ testers only
                         │                                        ▼
                         │        you promote by hand, after testing ──▶ public
                         ▼
                 Schedule data workflow: schedule.json + privacy page → GitHub Pages
```

1. Work on a branch and open a PR against `main`. CI (`App / check`, `Schedule data / build`)
   must pass before merging; `main` can't be pushed to directly. Depending on what a PR
   changes, more checks run; wait for them too (they aren't required checks, because a
   required check that doesn't run would block every other PR):

   | PR changes | Check | What it does |
   |---|---|---|
   | `app/`, `fastlane/tools/` | **App Android build** (about 30 minutes) | Builds the release APK without the upload key, installs it on an Android emulator and goes through the main screens in all four languages (`fastlane/tools/smoke.mjs`); fails on a crash of the app or a JavaScript error (another process's crash is only reported). The APK and the screens are under the run's *Artifacts*. The APK installs on a phone too; uninstall the Google Play copy first, the signatures differ. |
   | `.github/workflows/release.yml` | **Release** (dry run) | The whole release, built and signed, without uploading. |
   | `pipeline/` | **Schedule data live build** | Runs the [affected builds](../CONTRIBUTING.md#live-checks-on-pull-requests) in parallel. Checks their sources and warnings against the expected list and published data. When Vilnius district is built, it also checks for a drop of more than 10% in rows or places. Failed builds and new warnings absent from the published list fail the check. The combined artifact contains the successful builds. A manual run checks every provider. Nothing is deployed. |
   | `fastlane/tools/` | **Store tools** | Runs the tools' tests (`node --test`) and renders the store graphics again. |

   These also cover Renovate's dependency updates. Packages pinned by the Expo SDK only change
   with an SDK upgrade (`npx expo install expo@<next> --fix`); Renovate lists their new
   versions on its *Dependency Dashboard* issue. Review minor and major Expo updates there
   so native package updates can land together. Patch updates still come as PRs.
2. Merging a PR that changes `app/` starts the **Release** workflow. It runs the checks again,
   builds and signs the Android App Bundle on GitHub Actions (about 20 minutes) and uploads it
   to the **Google Play *Internal testing* track**. Only the testers on your list get it,
   usually within minutes, with no Google review. The bundle is also kept for 30 days as an
   artifact of the workflow run.
3. Test on the testers' phones.
4. **Promote to the public** by hand (below). Changes outside `app/` (pipeline, docs) never
   start a release.

See [Versions](#versions) for how releases are numbered.

## Versions

- **The version people see** (e.g. `0.0.3`, shown in Settings and in bug reports) is
  calculated by [GitVersion](https://gitversion.net) from the git history (`GitVersion.yml`).
  The Release workflow writes it into the build; `expo.version` in `app/app.json` is only what
  local development builds show.
- **GitVersion counts the commits** on `main` from the first one (trunk-based): every commit
  gets the next patch version, so every build has its own version. Numbers skip, because each
  commit of a merged PR counts and merges that don't change the app count too. Re-running a
  release of the same commit gives the same version.
- **No tags.** Releases used to be tagged and the next version counted on from the tag; a tag
  GitHub's workflow token couldn't push (a release that had waited behind another one while a
  later merge changed a workflow file) made two builds share 0.0.6. The old tags were deleted,
  and a new `v…` tag would change the counting, so don't create any.
- **For a bigger step**, put `+semver: minor` (`0.0.38` → `0.1.0`) or `+semver: major`
  (→ `1.0.0`) on its own line in the **merge commit message** when merging the PR (GitHub's
  *Merge pull request* → edit the message). Only merge commit messages are read.
- **Releases upload one at a time.** If several merges are waiting, the newest one replaces the
  older waiting ones; testers only need the newest build.
- To see the version of the current commit: `gitversion --show-variable MajorMinorPatch`
  with GitVersion 7 (Windows: `winget install GitTools.GitVersion`). It may send usage data
  unless you add `--telemetry-opt-out` or set `DO_NOT_TRACK=1`; the Release workflow turns it off.
- **Version codes** (Android `versionCode`, which Google Play requires to increase with every
  upload) are the number of commits on `main`, which only grows. Don't rewrite `main`'s
  history once releases exist.
- **Crash reports stay readable:** the Release workflow uploads R8's mapping file with each
  bundle, and the bundle carries the symbol tables of the native libraries built with the app
  (`app/plugins/with-native-debug-symbols.js`), so Play Console shows readable Java and native
  stack traces where symbols exist. Release builds compile Expo Core, JSI and SQLite from source
  because the prebuilt versions in bundle 840 lacked symbol tables. Hermes' symbols come from the
  unstripped copy in its own package, which the same plugin adds to the bundle.

### Native symbol warnings

Before any Play upload, Release runs `python3 scripts/native_symbols.py app-release.aab native-debug-symbols.zip`
from `app/`. It requires the app library for all four ABIs, checks ELF symbol tables and build IDs,
and blocks new missing symbols. It uses GNU readelf on Ubuntu. Set `READELF` to the NDK's
`llvm-readelf` executable elsewhere. The job summary records coverage.

Google Play [reads symbols directly from the AAB](https://developer.android.com/build/include-native-symbols).
If Play reports a warning, check the exact version's Downloads tab in App bundle explorer.
The Release artifact includes a backup `native-debug-symbols-<versionCode>.zip` with the same
symbols. Use it only if the matching version's symbol asset is missing. Re-uploading identical
symbols cannot restore information stripped by a dependency.

Fresco, AndroidX and zstd ship binaries without matching symbol tables in the current build.
These specific filenames are listed in `PRESTRIPPED`. Play may still warn about partial coverage.
Before adding any exception, review the dependency and its published symbols, including
the `prefab/` folder of its AAR, which can hold an unstripped copy with the same build ID.
Never use another build's ZIP, even for the same version name.

## Android recommendations to recheck

- **R8** was already optimizing code in 755. Subsequent builds also shrink resources.
  Check both settings after prebuild in `android/gradle.properties` and test the release
  APK for missing icons, fonts, widget content and notifications. Keep the Room and
  WorkManager constructor rules in `app/app.json` to prevent startup crashes.
  Import icons and Manrope weights from their individual modules. Metro generates
  resource keep rules for bundled assets, so R8 cannot remove unused font families
  brought in by package-level imports.
- **Edge-to-edge** on 755 (Expo SDK 58, React Native 0.88.2). The release DEX and R8
  mapping trace system bar color calls to AndroidX SplashScreen, React Native WindowUtil,
  MaterialDatePicker and React Native Screens FormSheetDialog. Android 15+ can ignore color
  changes. Keep using safe-area insets and check both themes, gestures and three-button
  navigation. After native dependency upgrades, compare Play's detailed callers with
  the matching release mapping before closing the recommendation.
- **Gradle 10** removes implicit property assignment used by the SDK 58 prebuild template
  and third-party build scripts. SDK 58's generated MainActivity also passes a deprecated
  flag to React Native's DefaultReactActivityDelegate. On Expo upgrades, run
  `./gradlew :app:assembleRelease --warning-mode all` from the generated Android directory
  and recheck both before changing Gradle or React Native versions.

## Promoting a tested build to the public

The app went public through **open testing** (early access) on 2026-12-02. Its first
production release, available in Lithuania (*Production → Countries / regions*), was sent for
review on 2026-12-09. Promote tested builds to *Production*, not to *Open testing*, and pause
the open testing track once production is live (*Testing → Open testing → Pause track*). Its
testers still get the production updates: Google Play gives each tester the highest version of
the tracks they can use.

In Google Play Console:

1. *Test and release → Testing → Internal testing* → the release → **Promote release →
   Production**.
2. Choose a **staged rollout** (for example 20%), then *Send for review*. Google reviews it,
   usually within hours to a few days.
3. Watch for crashes or bad reviews, then raise the rollout to 100%. If something is wrong,
   *Halt rollout*: users who haven't updated won't get it.

Don't create releases in *Internal testing* by hand: every merge already uploads one there. A
release made from an older bundle in the library fails with "You can't rollout this release
because it doesn't allow any existing users to upgrade", because its version code is lower than
the build testers already have. Promote the newest internal release instead.

## Test devices

- **Internal testing track:** up to 100 Google accounts on an email list. Each tester opens
  the opt-in link from Play Console once; after that, test builds arrive as normal Play Store
  updates. Nobody else gets them.
- **Larger groups:** use a *closed testing* track (email lists or Google Groups).
- **Open testing track:** public, no list. Anyone joins from the app's Google Play page or the
  opt-in link (*Open testing → Testers → Copy link*). Its countries are set on the track's
  *Countries / regions* tab.
- **New personal developer accounts** must run a *closed test* with at least 12 testers for
  14 days before they can publish to production. Check *Dashboard* in Play Console. If it
  applies, add a closed testing track and send builds there in addition to internal testing.

## Testing a build without releasing

*Actions → Release → Run workflow*, pick a branch, keep **Dry run** ticked. It runs the
checks, builds and signs the bundle and attaches it to the run, but doesn't upload.

## One-time setup

1. **Create the store app** (done). Play Console → *Create app*, package
   `io.github.aurimasnav.siuksliaveze` (from the GitHub Pages address `aurimasnav.github.io`;
   it can never change after the first upload). App name **Šiukšliavežė**. Store titles, at most
   30 characters each (*Store presence → Main store listing*, per language):

   | Language | Title |
   |---|---|
   | lt | Šiukšliavežė: atliekų grafikas |
   | en | Šiukšliavežė: waste pickup |
   | ru | Šiukšliavežė: вывоз отходов |
   | pl | Šiukšliavežė: wywóz odpadów |

2. **Upload key** (done). A PKCS12 keystore, alias `upload`, made with `keytool` and kept
   outside the repository, with a backup. GitHub has it as the secrets
   `ANDROID_UPLOAD_KEYSTORE_BASE64` (the file, base64) and `ANDROID_UPLOAD_KEYSTORE_PASSWORD`
   (password of the keystore and the key). `app/plugins/with-release-signing.js` signs release
   builds with it. Google Play signs the published app with its own key (Play App Signing), so
   a lost or leaked upload key can be reset: *Test and release → App integrity → App signing →
   Request upload key reset*.
3. **Google Play access for GitHub** (done), a service account:
   1. [Google Cloud](https://console.cloud.google.com/projectcreate): create a project (any
      name), then *IAM & Admin →
      [Service Accounts](https://console.cloud.google.com/iam-admin/serviceaccounts) → Create
      service account*. It needs no Google Cloud role. Copy its email address.
   2. On the service account: *Keys → Add key → Create new key → JSON*. Keep the file private.
   3. Enable the
      [Google Play Android Developer API](https://console.cloud.google.com/apis/library/androidpublisher.googleapis.com).
   4. Play Console → [Users and permissions](https://play.google.com/console/users-and-permissions)
      → *Invite new users*, paste the email. On *App permissions*, add the app with: View app
      information; Edit and delete draft apps; Release to production, exclude devices, and use
      Play App Signing; Release apps to testing tracks; Manage testing tracks and edit tester
      lists; Manage store presence.
   5. GitHub → *Settings → Secrets and variables → Actions*: new repository secret
      `PLAY_SERVICE_ACCOUNT_JSON` with the contents of the JSON file. Then delete the file.
4. **Testers and the first build** (done, 0.0.1 (28)). Google Play's API can't upload a new
   app's first build, so that one is uploaded by hand:
   1. Run the Release workflow as a dry run (above) and download the bundle from the run's
      *Artifacts*.
   2. Play Console → *Test and release → Testing → Internal testing*. On *Testers*, create an
      email list. Then *Create new release*, keep the Google-generated app signing key, upload
      the `.aab`, *Save and publish*.
   3. Testers open the opt-in link (*Testers → How testers join your test → Copy link*) on
      their phone, signed in with the listed Gmail, accept, and install from Google Play.
5. **Turn releases on** (done): GitHub → *Settings → Secrets and variables → Actions →
   Variables*, add `RELEASE_ENABLED` = `true`. Until it exists, merges don't start the Release
   workflow.

### Troubleshooting

- **"Package not found"**: the app has no build on Google Play yet; upload the first one by
  hand (step 4).
- **"Only releases with status draft may be created on draft app"**: Google Play refuses
  finished releases for an app that has never been published. Add the variable
  `PLAY_RELEASE_STATUS` = `draft`; each upload then waits in *Internal testing* until you click
  *Review release → Start rollout*. Delete the variable once the app is published.
- **"APK specifies a version code that has already been used"**: that commit was already
  uploaded; release a newer commit instead.
- **"The caller does not have permission"**: check the service account's app permissions
  (step 3.4). New permissions can take a few minutes to apply.

## Costs

- Google Play: $25 once.
- GitHub Actions and GitHub Pages: free for public repositories.

## Adding iOS later

Everything in the app already supports iOS, and developers can test on an iPhone with Expo Go
for free. Publishing needs the Apple Developer Program ($99/year). When that's in place:

1. App Store Connect → *Apps → +*, bundle ID `io.github.aurimasnav.siuksliaveze`.
2. Add an `ios` job to `.github/workflows/release.yml`, next to `android`, on a `macos-latest`
   runner (free for public repositories): `npx expo prebuild --platform ios`, then build and
   sign with Xcode. The signing certificate, provisioning profile and an App Store Connect API
   key become GitHub secrets; fastlane (`match`, `pilot`) is the usual tool to sign and upload
   to **TestFlight**. Expo's paid EAS service can do this instead, if that's simpler by then.
3. App Store Connect → *TestFlight → Internal Testing*: create a group, add up to 100 testers
   and turn on automatic distribution.
4. To go public: in App Store Connect, attach the tested build to a new App Store version,
   choose **phased release**, and submit for review.
5. Fill in the Apple privacy answers in [store-privacy.md](store-privacy.md).
