# Contributing

Thanks for helping! Bug reports, translations, parser fixes and features are all welcome.

By contributing you agree that your contribution is licensed under the
[Apache License 2.0](LICENSE), the same as the rest of the project (Section 5 of the license).
No separate agreement is needed.

## How the project fits together

```
nemenkom.lt (xlsx + pdf), nkom.lt (pdf)   Vilniaus r.: one schedule.json
grafikai.svara.lt (open-data xlsx)        Kauno r.: site/kauno-r/
ekonovus.lt (Power BI report's query API) Kauno r.'s glass and packaging, at the same
                                          addresses: site/kauno-r/
tratc.lt (xlsx)                           Mažeikių r., Telšių r., Plungės r., Rietavo sav.:
                                          site/mazeikiu-r/
gargzdusvara.eu (xlsx)                    Klaipėdos r.: site/klaipedos-r/
uabtratc.lt (pdf)                         Jurbarko r., Tauragės r., Šilalės r., Pagėgių sav.:
                                          site/jurbarko-r/
sratc.lt (pdf)                            Šiaulių r., Akmenės r., Joniškio r., Kelmės r.,
                                          Pakruojo r., Radviliškio r.: site/sratc/
aratc.lt (pdf)                            Alytaus r., Prienų r., Lazdijų r., Varėnos r.,
                                          Druskininkai, Birštonas: site/alytaus-ratc/
pratc.lt (xlsx, doc)                      Pasvalio r., Rokiškio r., Biržų r., Panevėžio r.:
                                          site/panevezio-ratc/ (Panevėžio r.'s mixed waste
                                          with a transcription of its notes in pipeline/data)
maatc.lt (pdf)                            Marijampolės sav., Vilkaviškio r., Kalvarijos sav.,
                                          Kazlų Rūdos sav., Šakių r.: site/maatc/
rkp.lt (pdf)                              Raseinių r.: site/raseiniu-r/
jonavospaslaugos.lt (pdf)                 Jonavos r.: site/jonavos-r/
kretkom.lt (pdf)                          Kretingos r.: site/kretingos-r/
silute.lt (pdf)                           Šilutės r.: site/silutes-r/ (from a copy in
                                          pipeline/data when the site refuses the runners)
ecoservice.lt (pdf)                       Trakų r., Šalčininkų r.: site/ecoservice/
kedainiai.lt (docx, pdf)                  Kėdainių r.: site/kedainiu-r/ (from a copy in
                                          pipeline/data when the site refuses the runners)
moletusvara.lt (pdf)                      Molėtų r.: site/moletu-r/
skuodas.lt (xls + xlsx)                   Skuodo r.: site/skuodo-r/
ukmerge.lt (pdf)                          Ukmergės r.: site/ukmerges-r/ (from a copy in
                                          pipeline/data when the site refuses the runners)
anykom.lt (pdf)                           Anykščių r.: site/anyksciu-r/
utenoskom.lt (pdf)                        Utenos r.: site/utenos-r/
kompata.lt (pdf)                          Ignalinos r.: site/ignalinos-r/
eku.lt (html)                             Elektrėnų sav.: site/elektrenu-sav/
sirvintos.lt (pdf)                        Širvintų r.: site/sirvintu-r/ (from a copy in
                                          pipeline/data when the site refuses the runners)
kupkom.lt (html + pdf)                    Kupiškio r.: site/kupiskio-r/
svencionys.lt (pdf)                       Švenčionių r.: site/svencioniu-r/ (from a copy in
                                          pipeline/data when the site refuses the runners)
zarasai.lt (pdf; mixed and food waste     Zarasų r.: site/zarasu-r/ (from a copy in
  scans, transcribed in pipeline/data)    pipeline/data when the site refuses the runners)
kaisiadoriupaslaugos.lt (json + pdf)      Kaišiadorių r.: site/kaisiadoriu-r/ (until
                                          November 2026 from Kauno švara's file, with
                                          Kauno r.)
   │  daily GitHub Action (.github/workflows/schedule-data.yml)
   ▼
pipeline/   Python: scrape → parse → validate → schedule.json
   │  deployed to GitHub Pages together with site/ and PRIVACY.md
   ▼
app/        Expo (React Native) app: downloads schedule.json, schedules local notifications
```

There is no backend server. If the pipeline fails, nothing is deployed and the app keeps using
the last good data. If one company's source fails, its part of the data published the day
before is kept and the others are still updated (docs/monitoring.md).

## Reporting a problem

The app's "Help & feedback" buttons open the issue forms in `.github/ISSUE_TEMPLATE/`, in the
app's language, with fields prefilled by `app/src/lib/feedback.ts`. GitHub can't translate a
form, so there is one per language (`lt-bug_report.yml`, `en-bug_report.yml`, …). They are
**generated**: edit `app/scripts/issue-forms.mjs` (all languages side by side), then run
`npm run issue-forms` in `app/` and commit the result. CI fails if the two differ. **If you rename
a form or a field `id`, update `feedback.ts` too**, or the prefill silently stops working.

- **Wrong or missing dates:** open an issue with your area (as shown in the app), the date you
  expected, and a link to the official schedule file.
- **The schedule stopped updating:** check the latest run of the *Schedule data* workflow on the
  Actions tab. The job summary lists parse warnings, and
  <https://aurimasnav.github.io/atlieku-surinkimo-grafikas/warnings.html> those of every source.
- **Security issues:** please don't open a public issue. Use GitHub's
  *Report a vulnerability* (Security tab).

## Development setup (Windows, macOS or Linux)

### Pipeline (Python)

Requires [uv](https://docs.astral.sh/uv/).

```sh
cd pipeline
uv sync
uv run pytest                                            # tests run against saved real files
uv run pytest -n auto --dist loadfile                    # the same, a worker per core (as CI)
uv run python -m schedule_pipeline --out ../site/schedule.json   # build from the live website
uv run ruff check . && uv run ruff format .
```

**The tests' day.** The suite runs with the clock on a fixed day (`tests/conftest.py`), so a test
can't start failing with the calendar: the daily job publishes nothing while one fails. A test
over stored files puts itself on their day with the `on_day` fixture. "Schedule data tests ahead"
runs the suite every Monday with the clock 14 days ahead and shows what won't hold by then;
`TESTS_TODAY=2027-02-01 uv run pytest` does the same for any day. The tests of the committed site
copies aren't moved by it: they run on the day each copy was taken.

**Address Register snapshot and site copies.** get.data.gov.lt and registrucentras.lt block
requests from cloud servers, including GitHub Actions (every try from the daily job got HTTP 500
or 403 from October to December 2026), so the builds read the snapshot in `pipeline/data/` and
don't ask them. silute.lt, kedainiai.lt, ukmerge.lt, sirvintos.lt, svencionys.lt
and zarasai.lt refuse GitHub's runners too, and skuodas.lt and eku.lt sometimes answer them with
a page without its links, so the job reads copies of their pages and schedule files in
`pipeline/data/schedules-silutes-r/`, `schedules-kedainiu-r/`, `schedules-ukmerges-r/`,
`schedules-sirvintu-r/`, `schedules-svencioniu-r/`, `schedules-zarasu-r/`, `schedules-skuodo-r/`
and `schedules-elektrenu-sav/` (its build warning says how old they are).
The same refresh covers `schedules-anyksciu-r/` and `schedules-ignalinos-r/`.
Some runners receive no schedule links from anykom.lt or a 404 for a kompata.lt page.
Each refresh parses the PDFs before saving them. If a page is unavailable, the build
reads the complete saved set. A live page missing one required route group or a broken
PDF still goes through the usual validation and recovery.

Both are refreshed automatically from the maintainer's cluster in Lithuania
([k8s-at-home](https://github.com/AurimasNav/k8s-at-home), `gitops/siuksliaveze-snapshot`): a
CronJob takes the copies daily at 03:00 UTC, another the register snapshots every Thursday at
01:00 UTC, so a newly registered address reaches the app within a week. When something changed,
each opens a PR from a bot branch, one per site for the copies (`data/site-copies-kedainiu-r`) and
one for the register (`data/address-register`), and merges it once `check` and `build` pass, so a
site whose new files can't be read yet doesn't hold back the others, and a new schedule file is
published the same morning. A copy whose files didn't change is left as it is, its `takenAt`
too, even if the page's markup did, so most days there is no PR. Google API keys in the saved
pages (a site theme's Maps key) are replaced by `AIza_REDACTED`, and a test fails if a key or
token of a known format is anywhere in `pipeline/data/` or the test fixtures (`test_secrets.py`),
as these files are committed unattended. If a job fails, its PR stays
open and the job fails in the cluster (`KubeJobFailed`). Only then refresh by hand from a
computer in Lithuania and open a PR:

```sh
cd pipeline
uv run python -m schedule_pipeline.snapshot --copies    # the site copies
uv run python -m schedule_pipeline.snapshot --register  # the Address Register snapshots
uv run python -m schedule_pipeline.snapshot             # both
```

The job summary gives the register snapshot's date and asks for a refresh from 10 days
old (a missed weekly run and three days); `metrics.txt` publishes the date of the oldest one
(`siuksliaveze_register_snapshot_timestamp_seconds`), and `ScheduleDataRegisterOld` fires that day
(at 06:30 UTC) until a refresh is published ([docs/monitoring.md](docs/monitoring.md)). It asks for none for a
site copy: an unchanged copy keeps its date, so its age is how long the site's files have stayed
the same.

**When the daily run starts.** GitHub started the workflow's own daily schedule hours late (a
median of 8 hours after 04:17 UTC from October to December 2026; in December 9 to 20 hours on
most days, once 23.5), so another CronJob in the same cluster, `daily-data`, starts *Schedule
data* at 04:17 UTC with a `repository_dispatch` (event type `daily-data`), and fails
(`KubeJobFailed`) if GitHub refuses it or lists no run. GitHub's schedule stays as a fallback
(`schedule-data-fallback.yml`): whenever GitHub gets to it, it starts the run unless a run of
main since 04:00 UTC of the day it was due succeeded or is still queued or running. A run by
hand: `gh workflow run schedule-data.yml --ref main`.

**Location matching** (`locations.py`) links each Address Register settlement and street to
its row in every schedule. The job summary on the Actions tab shows how many places resolve
to a single row, need a street, need the user to choose, or aren't in a schedule, and lists
rows that matched nothing. Tests in `tests/test_locations.py` pin hand-checked cases; add one
when you fix a mismatch.

### Live checks on pull requests

The required tests use stored inputs. The separate **Schedule data live build** workflow
downloads current schedules for affected builds only. A change to a provider module also
runs builds that import it, directly or indirectly. A site copy or transcription selects its build,
and each updated warning list selects the build for that source. Test and fixture changes
alone need no live builds. Shared infrastructure, lockfiles, unknown paths and manual runs
get the full matrix. Daily publication always builds every provider.

The list job compares the merge commit with its first parent. On a local PR merge commit,
run `uv run python -m schedule_pipeline.live_builds --matrix --pull-request` in `pipeline/`
to inspect the selection. Omit `--pull-request` for the full list.

The combined artifact contains the successful selected builds, even if a different build
failed. Only use it to inspect those sources. The warning update command preserves lists
for sources absent from the artifact. See the [CI maintenance plan](docs/ci-maintenance.md)
for rollout checks and follow-up work.

**Build warnings and `pipeline/known-warnings.json`.** Every build lists what it couldn't read
cleanly (a place that isn't a settlement, a text kept without exact dates, a site copy used).
The ones someone has checked are listed per source in `pipeline/known-warnings.json`, with
row, page and date numbers left out (`#`), so a moved row is still known, and the name of the
file a warning about its content starts with left out (`<file>`), so the next period's file of
another name is too; a warning about a file itself (not read, no year) keeps its name, a
place's own numbers stay, and a site copy used, or a replaced file's last pickups kept, is never new. A
warning that file doesn't list is new: the live-build check of a pipeline PR lists it in its job summary and fails (unless the
published data already has it as new), and after a merge the `ScheduleDataNewWarnings` alert
fires until it is fixed or acknowledged
([docs/monitoring.md](docs/monitoring.md#build-warnings)). If it is harmless (and whenever you
add a provider, or change what a build warns about), take the check's `schedule-data-<PR>`
artifact and acknowledge the warnings in the same PR:

```sh
cd pipeline
uv run python -m schedule_pipeline.status --site <the artifact, unzipped> --write-known
```

It rewrites the file from the site's warnings, dropping the ones the builds no longer give;
review the diff, it is what you are acknowledging.

**Adding or removing a provider: `pipeline/expected-sources.json`.** The file lists the sources
the site should have, and `metrics.txt` publishes it, so the `ScheduleDataSourceMissing` alert
fires for a listed source that goes missing until it is back
([docs/monitoring.md](docs/monitoring.md#the-sources-the-site-should-have)). A PR that adds a
provider adds its source ids there and to its build's `sources` in
`pipeline/src/schedule_pipeline/live_builds.py`; a PR that removes a provider removes them from
both. Then the source and its list line appear or go in the same publish, and nothing fires.
A unit test checks the list against the builds, the providers each module defines and the
sources table of docs/monitoring.md, and the live-build check fails while the sources it built
and the list differ.

**When the publisher changes the file format** (this will happen):

1. Save the new file to `pipeline/tests/fixtures/`.
2. Add a failing test that shows the problem.
3. Fix the parser. Keep it strict: an unrecognised cell should raise an error rather than be
   skipped silently, so mistakes never reach users.

**When Zarasų r. publishes a new mixed waste scan.** Its mixed waste schedules are scanned
images of rules ("2-ą ir paskutinį mėnesio pirmadienį – Zarasų sen. Šaltupės g. …"), so each is
transcribed by hand into its own `pipeline/data/rules-zarasu-r-<day>.json` (`<day>` the one its
link says it applies from), with the scan's address and two hashes, the file's SHA-256 and that
of the images its pages draw (2026's and 2027's are there). The build finds a transcription by
either, so the same scan saved again (another PDF version, its pages turned) is still read. When
the page links a scan no transcription
has the hash of (next year's, or a corrected one; the daily refresh of the site copies takes it
into `pipeline/data/schedules-zarasu-r/`, as zarasai.lt refuses GitHub's runners), the daily
build fails with "the published scan … changed or is new (hash …, images …); transcribe it in
pipeline/data/rules-zarasu-r-<day>.json", the site keeps yesterday's Zarasų r. data and
`ScheduleDataStale` fires the next day (docs/monitoring.md). To transcribe it:

1. Take the scan from the copy, `pipeline/data/schedules-zarasu-r/` (or download the one the
   "Komunalinės atliekos" row of
   <https://www.zarasai.lt/veiklos-sritys/aplinkos-apsauga/atlieku-tvarkymas/269> links by the
   day it applies from) and check that its SHA-256 (`sha256sum misriu.pdf`, or `Get-FileHash`
   in PowerShell) is the hash in the error.
2. Its pages are images: open it in a PDF viewer, zoomed in. Copy the transcription of the
   scan it follows into the file the error names, and keep the older files while the page links
   their scans (each is read until a month after the next one starts). A corrected scan linked
   from the same day replaces the old one's file. In the JSON, set `url`, `sha256` and
   `imagesSha256` (the two hashes in the error, lower case; `null` for `imagesSha256` if the
   error names only one: a scan with text, lines or comments on it, or one whose images can't
   be read, is found by its file alone), the date it was approved (above
   the title) and `transcribed`, and write one
   entry in `rules` per paragraph, in the scan's order: `rule` is its words as printed ("1-ą ir
   3-ą mėnesio antradienį", "PIRMAS MĖN. PIRMADIENIS"), `weekday` and `weeks` what they mean
   (-1 for "paskutinį", the last), and `places` the places after each eldership printed in bold,
   split at commas, semicolons and "ir" between places, house numbers with the street or village
   before them ("Aušros g. 7, 8, 10, 10A"). Keep the spellings as printed; the build reads them.
   Check every line against the image again, and write down in the PR anything you can't read
   instead of guessing.
3. `uv run python -m schedule_pipeline.zarasai --out ../site/zarasu-r` builds the folder. Its
   warnings list the places the Address Register doesn't have: look each one up in the scan
   again (a misread letter, or the publisher's spelling: then an alias in `zarasai.PROVIDER`).
   The build is strict: words of a rule it doesn't understand, a weekday or weeks that don't
   match them, or a place of no known kind fail it.
4. `uv run pytest tests/test_zarasai.py` pins places and counts of the scans: update them
   to what the new one says, then open a PR. The day it is merged, the site gets the new rules.
   A scan applies from the day its link names until the day before the next one starts; next
   year's routes that cover the places of one of this year's continue it, the others wait for
   their year with a build warning (acknowledge those in `pipeline/known-warnings.json`).

**When Zarasų r. publishes a new food waste scan.** Its food waste schedule ("Maisto atliekos"
row) is a scan too: one page, printed sideways, with the days of each month ("8 ir 18") and the
addresses. Each is transcribed into `pipeline/data/food-zarasu-r-<day>.json` the same way. A
scan in force no transcription has the hash of stops the build, as the mixed waste scan does
(yesterday's files stay published): "<file>: the food waste scan changed or is new (hash …,
images …); transcribe it in pipeline/data/food-zarasu-r-<day>.json". Next year's, posted in
December, only
leaves its own dates out, with the same warning plus "; its food waste is left out", which fires
`ScheduleDataNewWarnings`; from 1 January it stops the build too. To transcribe it, take the
scan as above (check its SHA-256), copy the
transcription it follows and set `url`, `sha256`, `imagesSha256` (`null` if the error names
no images hash, as above), `title`, `approved` and
`transcribed`. In
`schedules`, one entry per numbered schedule ("1 grafikas"): `months` and `days` the two table
rows as printed (sausis to gruodis), and `addresses` the paragraphs of the address cell: the
streets after "Zarasų miestas:" as one paragraph, the settlements after them as another,
without the comma after the last one. The build reads each settlement, and the town's streets,
as a row of its own, so next year's scan continues this year's rows of the places it names
again before 1 January. Then build and test as above (`test_the_food_waste_transcriptions`).

**Panevėžio r.'s mixed waste: re-transcribing its notes.** Panevėžio RATC published it for 2026
as a Word document (.doc) of routes, some with notes in free words under them ("Vietoje 2026m.
sausio 1d. ... aptarnausime sausio 2d."); for 2027 it is a spreadsheet, whose notes on lines of
their own in a route's cell are read by general rules (a pickup moved, a house with days of its
own; any other line is read as places and reported), so it needs no transcription. Routes of
the document without notes are read from the file; those with notes, or marks in their days
("*26", "2-3"), from their transcription in `pipeline/data/schedule-panevezio-r-mixed.json`
(`pratc_word.py`), which is used only while the route's text is exactly the same. When the
centre changes such a route, or posts a document again, the daily build keeps yesterday's mixed
waste rows of Panevėžio r. and warns ("... can't be read (... notes that
schedule-panevezio-r-mixed.json doesn't have: route 13 (...); re-transcribe it ...)"), and the
live check fails on PRs that build Panevėžio r. To transcribe:

```sh
cd pipeline
uv run python -m schedule_pipeline.pratc_word   # reads the page's document, updates the file
```

It keeps the entries still used and adds a draft of each missing one: the route's `text`, its
places as the name of one row and its days as that row's `dates` (both days of a range). Then,
from the notes at the end of each new entry's `text`, correct its `rows`: a row for each group
of places the notes treat differently (named as a list of places, in the genitive like the
route's, or "Šeškų k. (Panevėžio aplinkl. 201)" for one house), each with all its dates; a
pickup a note moves into next year belongs to the row too. Check that a new text after the table
(`texts`) changes no date. Save the document as `pipeline/tests/fixtures/pratc/panevezio-r-mka.doc`,
update `test_pratc.py` (`test_the_transcription_agrees_with_the_days_of_its_routes` says how the
rows differ from the days) and open a PR.

### App (Expo)

Requires Node.js LTS. To run on Android, install Android Studio and create an emulator. The
app is only released for Android, but keep it working on iOS too: you can test on an iPhone
with [Expo Go](https://expo.dev/go) for free, no Apple account needed.

```sh
cd app
npm install
npm start          # press "a" for Android, or scan the QR code with Expo Go
npm run check      # translations, types, lint and tests: run before opening a PR
```

To build and run the real app (not Expo Go) on an emulator, you also need JDK 17:

```sh
npx expo run:android --variant release --device <emulator name>
```

**Windows notes:**

- If the build fails with `ninja: error: manifest 'build.ninja' still dirty after 100 tries`,
  the build is hitting Windows' 260-character path limit. The `ninja.exe` bundled with the
  Android SDK's CMake (`%LOCALAPPDATA%\Android\Sdk\cmake\3.22.1\bin`) is too old to use long
  paths. Make sure long paths are enabled in Windows, then replace that `ninja.exe` with the
  latest one from <https://github.com/ninja-build/ninja/releases> (keep a backup). Mapping the
  folder to a short drive letter with `subst` does **not** help, because Gradle resolves it
  back to the full path.
- To build faster for an emulator only, set `ORG_GRADLE_PROJECT_reactNativeArchitectures=x86_64`
  before building.
- To test "Use my current location", feed a position to the emulator while the app is asking
  for it: `app/scripts/emulator-location.ps1` sends the PC's own Windows location (Wi-Fi based,
  roughly ±50–200 m), or `-Latitude 54.7692 -Longitude 25.1840` for a fixed address. You can
  also set a position in the emulator's Extended controls (⋯ → Location).
- `.bat` tools such as `sdkmanager` split arguments on `;`, so
  `sdkmanager "platforms;android-36"` fails from PowerShell. Use the newer `android sdk install
  platforms/android-36` instead.

To try pipeline changes in the app before they're published, write the output to
`.local-site/schedule.json`, serve that folder (`python -m http.server 8765` inside it) and
create `app/.env.local` with `EXPO_PUBLIC_SITE_URL=http://10.0.2.2:8765` (the emulator's
address for your PC). Both are gitignored. Restart Metro after changing `.env.local`.

The app reads the data from GitHub Pages. To use your own copy (for example a fork, or a
locally built `schedule.json`), set `EXPO_PUBLIC_SITE_URL` to the folder that contains it.

`app/AGENTS.md` lists Expo-specific conventions: always add packages with
`npx expo install`, and never edit the generated `ios/` or `android/` folders.

## Translations

The app supports English, Lithuanian, Russian and Polish. Strings live in
`app/src/i18n/locales/*.json`.

- **`en.json` is the source.** Add or change a string there first, then update the same key in
  every other language in the same pull request.
- If you don't speak a language, copy the English text and mention it in the PR so a speaker
  can translate it.
- Plurals use i18next suffixes. Each language needs its own forms: English `_one`, `_other`;
  Lithuanian, Russian and Polish `_one`, `_few`, `_many`, `_other`.
- `npm run i18n:check` (also run in CI) fails on missing or extra keys, missing plural forms,
  `{{placeholders}}` that differ from English, and **stale translations**.

**Stale translations.** `app/src/i18n/translations.lock.json` records which version of each
English string every translation was made from. If you edit an English string, CI fails for
that key in every other language until the translations are updated and accepted:

```sh
# 1. edit en.json, 2. update lt/ru/pl, 3. record them as up to date:
npm run i18n:accept -- lt ru pl                          # every key in these languages
npm run i18n:accept -- ru --key notifications.body       # or only specific keys
```

Commit the lock file together with the translations. Only accept a language when its text
really matches the new English. If you can't translate a language, leave it stale and say so
in the PR so someone else can finish it before merging.

Place names, area names and notes come from the official schedule. They are shown in
Lithuanian, as published, and are not translated.

## Pull requests

You're welcome to use AI tools when contributing; you are responsible for understanding,
testing and standing behind what you submit. The project-wide disclosure in the README
covers AI assistance, so there's no need for AI attribution lines in commits or PRs.

- Keep each PR focused on one change. Describe what changed and how you tested it.
- CI must pass: `npm run check` for the app, `pytest` and `ruff` for the pipeline.
- For UI changes, add before/after screenshots.
- **Privacy:** the app sends no user data anywhere. A PR that adds analytics, crash
  reporting, push notifications or any other network service must also update
  [PRIVACY.md](PRIVACY.md) and [docs/store-privacy.md](docs/store-privacy.md), and will be
  discussed first. Please open an issue before starting that kind of work.

## Releases

Merging to `main` sends app changes to testers automatically; publishing to everyone is a
manual step. See [docs/releasing.md](docs/releasing.md).

## Forks

Forks are welcome under the Apache License. If you publish your own build, use a different
name, icon and app identifiers; see [TRADEMARKS.md](TRADEMARKS.md).
