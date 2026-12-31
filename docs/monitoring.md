# Monitoring the data

The daily **Schedule data** job reads the providers' files. When a provider changes a file's
format, moves it or introduces something the parser doesn't understand, the build of that
source fails **and yesterday's data stays published**, so nothing breaks for users right away.
GitHub emails the repository owner about the failed run, but the reliable signal is the data
itself: it stops getting newer.

Users see it too: when the data of the company behind their schedule hasn't been rebuilt for 7
days (`providers[].generatedAt`, or Kauno švara's `generatedAt`), the app shows a warning with a
link to the company's official schedule (`app/src/lib/freshness.ts`).

There are forty-four sources:

| `source` | Company | Published in |
|---|---|---|
| `nemencine` | UAB „Nemenčinės komunalininkas“, 12 elderships of Vilniaus r. | `schedule.json` (rows and places without a `provider` field) |
| `nemezio` | UAB „Nemėžio komunalininkas“, the other 11 elderships of Vilniaus r. | `schedule.json` (`provider: "nemezio"`) |
| `kauno` | UAB „Kauno švara“, Kauno r. | `kauno-r/` |
| `kauno-ekonovus` | UAB „Ekonovus“, glass and packaging of Kauno r. (at the addresses of Kauno švara's file) | `kauno-r/` (`provider: "ekonovus"`; its `providers[]` entry has `monitoringSource: "kauno-ekonovus"`) |
| `kaisiadorys` | SĮ „Kaišiadorių paslaugos“, Kaišiadorių r. (until November 2026 UAB „Kauno švara“'s file, in `kauno-r/`) | `kaisiadoriu-r/` (`provider: "kaisiadorys"`) |
| `mazeikiai` | UAB „Telšių regiono atliekų tvarkymo centras“, Mažeikių r. | `mazeikiu-r/` |
| `telsiai` | UAB „Telšių regiono atliekų tvarkymo centras“, Telšių r. | `mazeikiu-r/` (`provider: "telsiai"`) |
| `plunge` | UAB „Telšių regiono atliekų tvarkymo centras“, Plungės r. | `mazeikiu-r/` (`provider: "plunge"`) |
| `rietavas` | UAB „Telšių regiono atliekų tvarkymo centras“, Rietavo sav. | `mazeikiu-r/` (`provider: "rietavas"`) |
| `klaipedos` | VšĮ „Gargždų švara“, Klaipėdos r. | `klaipedos-r/` |
| `jurbarkas` | UAB „Tauragės regiono atliekų tvarkymo centras“, Jurbarko r. | `jurbarko-r/` |
| `taurage` | UAB „Tauragės regiono atliekų tvarkymo centras“, Tauragės r. | `jurbarko-r/` (`provider: "taurage"`) |
| `silale` | UAB „Tauragės regiono atliekų tvarkymo centras“, Šilalės r. | `jurbarko-r/` (`provider: "silale"`) |
| `pagegiai` | UAB „Tauragės regiono atliekų tvarkymo centras“, Pagėgių sav. | `jurbarko-r/` (`provider: "pagegiai"`) |
| `siauliai` | UAB „Šiaulių regiono atliekų tvarkymo centras“, Šiaulių r., Akmenės r., Joniškio r., Kelmės r. and Pakruojo r. | `sratc/` |
| `radviliskis` | UAB „Šiaulių regiono atliekų tvarkymo centras“, Radviliškio r. | `sratc/` (`provider: "radviliskis"`) |
| `alytus` | UAB „Alytaus regiono atliekų tvarkymo centras“, Alytaus r., Prienų r., Lazdijų r., Varėnos r., Druskininkų and Birštono sav. | `alytaus-ratc/` (rows with the municipality in `district`) |
| `pasvalys` | UAB „Panevėžio regiono atliekų tvarkymo centras“, Pasvalio r. | `panevezio-ratc/` (`provider: "pasvalys"`) |
| `rokiskis` | UAB „Panevėžio regiono atliekų tvarkymo centras“, Rokiškio r. | `panevezio-ratc/` (`provider: "rokiskis"`) |
| `birzai` | UAB „Panevėžio regiono atliekų tvarkymo centras“, Biržų r. | `panevezio-ratc/` (`provider: "birzai"`) |
| `panevezio-r` | UAB „Panevėžio regiono atliekų tvarkymo centras“, Panevėžio r. | `panevezio-ratc/` (`provider: "panevezio-r"`) |
| `marijampole` | UAB „Marijampolės apskrities atliekų tvarkymo centras“, Marijampolės sav. | `maatc/` (`provider: "marijampole"`) |
| `vilkaviskis` | UAB „Marijampolės apskrities atliekų tvarkymo centras“, Vilkaviškio r. | `maatc/` (`provider: "vilkaviskis"`) |
| `kalvarija` | UAB „Marijampolės apskrities atliekų tvarkymo centras“, Kalvarijos sav. | `maatc/` (`provider: "kalvarija"`) |
| `kazluruda` | UAB „Marijampolės apskrities atliekų tvarkymo centras“, Kazlų Rūdos sav. | `maatc/` (`provider: "kazluruda"`) |
| `sakiai` | UAB „Marijampolės apskrities atliekų tvarkymo centras“, Šakių r. | `maatc/` (`provider: "sakiai"`) |
| `raseiniai` | UAB „Raseinių komunalinės paslaugos“, Raseinių r. | `raseiniu-r/` (`provider: "raseiniai"`) |
| `jonava` | UAB „Jonavos paslaugos“, Jonavos r. | `jonavos-r/` (`provider: "jonava"`) |
| `kretinga` | SĮ „Kretingos komunalininkas“, Kretingos r. | `kretingos-r/` |
| `silute` | UAB „Ecoservice“, Šilutės r. | `silutes-r/` (`provider: "silute"`) |
| `trakai` | UAB „Ecoservice“, Trakų r. | `ecoservice/` (`provider: "trakai"`) |
| `salcininkai` | UAB „Ecoservice“, Šalčininkų r. | `ecoservice/` (`provider: "salcininkai"`) |
| `kedainiai` | Kėdainių rajono savivaldybės administracija (collected by UAB „Ekonovus“), Kėdainių r. | `kedainiu-r/` (`provider: "kedainiai"`) |
| `moletai` | UAB „Molėtų švara“, Molėtų r. | `moletu-r/` (`provider: "moletai"`) |
| `skuodas` | Skuodo rajono savivaldybė (collected by UAB „Ekonovus“), Skuodo r. | `skuodo-r/` |
| `ukmerge` | UAB „Ukmergės autobusų parkas“, Ukmergės r. | `ukmerges-r/` |
| `anyksciai` | UAB „Anykščių komunalinis ūkis“, Anykščių r. | `anyksciu-r/` (`provider: "anyksciai"`) |
| `utena` | UAB „Utenos komunalininkas“, Utenos r. | `utenos-r/` |
| `ignalina` | SĮ „Kompata“, Ignalinos r. | `ignalinos-r/` |
| `elektrenai` | UAB „Elektrėnų komunalinis ūkis“, Elektrėnų sav. | `elektrenu-sav/` |
| `sirvintos` | Širvintų rajono savivaldybė (collected by UAB „Ecoservice“), Širvintų r. | `sirvintu-r/` (`provider: "sirvintos"`) |
| `kupiskis` | UAB „Kupiškio komunalininkas“, Kupiškio r. | `kupiskio-r/` |
| `svencionys` | Švenčionių rajono savivaldybė, Švenčionių r. | `svencioniu-r/` |
| `zarasai` | Zarasų rajono savivaldybė (mixed waste collected by UAB „Zarasų būstas“, packaging and glass by UAB „Zarasų komunalininkas“), Zarasų r. | `zarasu-r/` (`provider: "zarasai"`) |

The two Vilniaus r. companies share one `schedule.json`, so the app needs one download. When
one of them fails, its part of yesterday's file is kept (its `providers[].generatedAt` stays
old) and the run gets a warning annotation; the other part is still updated. If a company has
no published part to keep, the file is published without it.

`kauno` comes from the open-data file of Kauno švara, built into `kauno-r/`. The file can
carry other municipalities, published with Kauno r. and counted apart
(`otherMunicipalities[]` of `kauno-r/schedule.json`); until November 2026 Kaišiadorių r. was
one, as `kaisiadorys`. If the rows of any municipality it reads can't be read (too few, or too
many not understood), the step fails and yesterday's `kauno-r/` is kept for all of them
(`ScheduleDataStale`): none is published without the others.

`kauno-ekonovus` is the glass and packaging of the same addresses, which UAB „Ekonovus“ empties:
the same step reads them from Ekonovus' Power BI report (`schedule_pipeline.ekonovus`) and adds
them to the addresses of Kauno švara's file (its own rows, `provider: "ekonovus"`, after Kauno
švara's). Its addresses that file hasn't are added with its schedules only, if the Address
Register snapshot has the house number (or its building) on that street. Its `places` are the
addresses that got one of its schedules (those added too), its `areas` its
schedules, and its last date is Ekonovus' own dates cut at 180 days ahead, as Kauno švara's are
calculated (so always about six months away). If the report can't be read, the step keeps
Ekonovus' part of yesterday's `kauno-r/` (with the addresses only it had; its
`providers[].generatedAt` stays old, so
`ScheduleDataStale` fires for `kauno-ekonovus` only) and still publishes Kauno švara's new data;
with no published part to keep, the folder is published without it
(`ScheduleDataSourceMissing`); if yesterday's files can't be downloaded either, the step fails
and yesterday's `kauno-r/` is kept for both.

`siauliai` is one file a year for each of five municipalities, from one site in one template,
built by one step into `sratc/`. If any of the five files can't be read, their part of
yesterday's file is kept for all five (its `generatedAt` stays old, so `ScheduleDataStale`
fires) and the run gets a warning annotation. If one municipality's places stop matching the
Address Register (`sratc.check_municipalities`), the step fails and yesterday's `sratc/` is
kept. Its metrics are the five together: the last date is the latest of the five, and the next
pickup counts only schedules that run past it, so `ScheduleDataRunsOut` stays quiet if one
municipality posts next year's file and another doesn't; the build's warnings name the late one ("Akmenės r.: no schedule for 2027 on the
page").

`radviliskis` is Radviliškio r., from the same site in other layouts, by other collectors:
mixed waste (with the town's green waste) a quarter at a time, packaging and glass a year at a
time. It is a second part of `sratc/schedule.json`, built by the same step but on its own: when
one of the two parts fails, its part of yesterday's file is kept and the other is still
updated. The next quarter's mixed waste file is read as soon as the page links it, next to the
last one or in its place; until its months start, its places continue those of the quarter in
force. If no newer file is linked when a quarter ends, its places keep their last dates and the
build warns ("Radviliškio r.: the mixed waste schedule ended on 2026-12-31; no newer one is
read"). If the page replaces the last quarter's file before the next one starts, that quarter's
last pickups are kept (see "Last pickups of a replaced file").

`alytus` is one source for the six municipalities of Alytaus RATC: one page, one company behind
the schedules, one build step. A file of any of them that can't be read, or a municipality left
without mixed waste schedules (`aratc.check_places`), fails the build, and yesterday's
`alytaus-ratc/` is kept for all six. Its last pickup date per waste type is the latest of the
six; a municipality whose file has ended without a newer one shows as a build warning
("Lazdijų r. household: the schedule ended on …").

The four municipalities of Telšių RATC share `mazeikiu-r/schedule.json`, a part (`providers[]`)
each, built by one step, so installed apps find Telšių r., Plungės r. and Rietavo sav. without
an update. The folder keeps its name, and `mazeikiai` still means Mažeikių r. alone, so
existing dashboards and alerts keep working. When one municipality fails, its part of
yesterday's file is kept (its `generatedAt` stays old, so `ScheduleDataStale` fires for it) and
the run gets a warning annotation; the others are still updated. A municipality with no
published part to keep is left out. If none can be built, yesterday's `mazeikiu-r/` is kept.

The four municipalities of Tauragės RATC share `jurbarko-r/schedule.json` in the same way, a
part each: `jurbarkas` still means Jurbarko r. alone, and Tauragės r., Šilalės r. and Pagėgių
sav. are `taurage`, `silale` and `pagegiai`. Built by one step; a municipality that fails keeps
its part of yesterday's file, and if none can be built, yesterday's `jurbarko-r/` is kept.

The four municipalities of Panevėžio RATC share `panevezio-ratc/schedule.json` and
`addresses.json` the same way, a part each, built by one step. A municipality whose build
fails, or whose settlements stop getting schedules (`pratc.check_places`), keeps its part of
yesterday's file (its `generatedAt` stays old, so `ScheduleDataStale` fires for it) and the run
gets a warning annotation; the others are still updated. If none can be built, yesterday's
`panevezio-ratc/` is kept. Installed apps find `panevezio-ratc/` through `regions.json` (below).

Panevėžio r.'s 2026 mixed waste schedule is a Word document (.doc), a table of routes, some with
notes in free words under them (a pickup moved for a holiday, for some villages only; one house
with a route of its own). The routes without notes are read from the file. Those with notes are
read from their transcription in `pipeline/data/schedule-panevezio-r-mixed.json`, which is used
only while a route's text in the file is exactly the text transcribed (`pratc_word.py`). If the
file can't be read, because a route has notes (or a text after the table) the transcription
doesn't have or its layout changed, `panevezio-r` keeps its mixed waste rows of yesterday's data,
its packaging and glass are still updated, and the build warns ("Mišrių komunalinių
grafikas1.doc: can't be read (ValueError: …: notes that schedule-panevezio-r-mixed.json doesn't
have: route 13 (…); re-transcribe it …); yesterday's 29 household rows of Panevėžio r. are
kept"), so `ScheduleDataNewWarnings` fires but `generatedAt` moves. Re-transcribe the routes
it names (CONTRIBUTING.md). Its 2027 schedule (January to July) is a spreadsheet, read as the
other spreadsheets are, with its notes on lines of their own in the route cells read by general
rules (a pickup moved, a house with days of its own); its routes that cover the 2026 routes'
places give them their dates now, so the mixed waste runs to 30 July 2027. The schedule for
August to December 2027 isn't published yet: until it is read, `ScheduleDataRunsOut` fires for
`panevezio-r` mixed waste from the end of July 2027.

The five municipalities of Marijampolė county share `maatc/schedule.json` in the same way, a
part each, built by one step from the regional waste centre's page of each municipality (the
schedules of UAB „Ecoservice“ and UAB „Ekonovus“): a municipality whose files can't be read
keeps its part of yesterday's file, the others are still updated. Installed apps find `maatc/`
through `regions.json` (below).

`kedainiai` is Kėdainių r.: a file per eldership, eleven of them, linked from the municipality's
page under the heading of their year (Word documents, and a PDF for Josvainių sen. in 2026),
built by one step into `kedainiu-r/` with a part of its own. A file that can't be read keeps
its eldership's rows of yesterday's data, as for `raseiniai` (below), and the build warns
("Dotnuvos seniūnija (2026): can't be read (...); yesterday's 6 rows of Dotnuvos sen. are
kept"); if the build fails as a whole, the part of yesterday's file is kept (`ScheduleDataStale`).
An eldership missing from the page is a build warning ("no file for Vilainių sen. on the page").
The glass days are the packaging days printed in red, so a file that stops marking them in red,
or marks other days red, can't be read.

2027's Word files have the table as a picture. It is a list of drawn texts and lines (EMF), not
an image, so `emf.py` reads the table back exactly, also the line of a list that doesn't fit its
cell and doesn't show in Word; a picture of another kind (a scan) has no schedule table for it,
and that file can't be read. If a list still ends with a comma at the bottom of its cell, the build
warns ("... row 6: the file cuts off the packaging places after '...'"): the places that follow
have no such collection in the app until the municipality posts a complete file.

kedainiai.lt answers GitHub's runners 403 (their network, whatever the user agent), as silute.lt
does (below), and no other official source has the files: when the page or a file can't be
downloaded, the job reads the copy of the page and its files in `pipeline/data/schedules-kedainiu-r/`
in the same way as Šilutės r.'s, with a build warning that gives its age ("https://www.kedainiai.lt/...:
unavailable (HTTP Error 403: Forbidden); used the copy from 2026-11-22 (0 days old)"). The
live-build check reads it too, so it still tests the parser. A CronJob in the maintainer's
cluster in Lithuania refreshes the copy daily (`uv run python -m schedule_pipeline.snapshot
--copies`, CONTRIBUTING.md) and opens and merges a PR when a file changed, so next year's files
(December or January) or a corrected one (about once a year, in the first half) reach the site
within a day. A copy whose files didn't change keeps its date, so the warning's age is how long
the files have stayed the same, and it asks for no refresh: a refresh that fails shows as
`KubeJobFailed` in that cluster. Next year's files are read as soon as the page (or the copy)
has them, also instead of this year's before 31 December
(see "Last pickups of a replaced file").
Installed apps find `kedainiu-r/` through `regions.json` (below).

`raseiniai` and `jonava` are a folder each, `raseiniu-r/` and `jonavos-r/`, built by a step each
from a PDF per eldership and kind (25 files of Raseinių r., 9 of Jonavos r.). A file that can't be
downloaded or read keeps its rows of yesterday's data and the run's other files are still read:
the build warns ("Betygalos sen. mišrios komunalinės atliekos.pdf: can't be read (...);
yesterday's 4 household rows of Betygalos sen. are kept"), so `ScheduleDataNewWarnings` fires,
but `generatedAt` moves. A page that no longer links a file of every eldership fails the build,
and yesterday's folder is kept (`ScheduleDataStale`). Installed apps find both folders through
`regions.json` (below).

`kretinga` is Kretingos r., from the PDFs of the municipal company that collects its waste:
mixed waste half a year at a time (January to June, July to December), packaging and glass and
Kretinga's food waste a year at a time, Kretinga's green waste from April to November. Its own
step builds `kretingos-r/`; if it fails, yesterday's folder is kept. The next half year's mixed
waste file is read as soon as the page links it, next to the last one or in its place; until
its months start, its routes continue those of the half year in force that cover the same
places. If no newer file is linked when a half year ends, its routes keep their last dates and
the build warns ("the mixed waste schedule ended on 2026-12-31; no newer one is read"). If the
page replaces the last half year's file before the next one starts, its last pickups are kept
(see "Last pickups of a replaced file"). Installed apps find `kretingos-r/` through `regions.json` (below).

The schedules UAB „Ecoservice“ publishes for Šilutės r. (on the municipality's page), and for
Trakų r. and Šalčininkų r. (on ecoservice.lt), are built by one module, a step per folder:
`silutes-r/` and `ecoservice/`, a part per municipality. A municipality whose files can't be
read keeps its part of yesterday's file; if none of a folder's can be built, yesterday's folder
is kept. Installed apps find both through `regions.json`. silute.lt refuses GitHub's runners
(HTTP 403), so `silute` is built from the copy of its page and file in `pipeline/data` that the
daily refresh takes (`uv run python -m schedule_pipeline.snapshot --copies`, as for Kėdainių
r.), with a build warning that says how old it is: next year's file reaches the site within a
day of being posted, and `ScheduleDataRunsOut` fires for `silute` in late December if it isn't.

`moletai` is Molėtų r., from a PDF per eldership and the town's (12 files) of the company that
collects its waste: mixed waste, packaging and glass a year at a time, and the town's green
waste. Its own step builds `moletu-r/`. As for `raseiniai` and `jonava`, a file that can't be
downloaded or read keeps its rows of yesterday's data, with a warning, and the other files are
still read; a page that no longer links a file of every eldership fails the build, and
yesterday's folder is kept. A notice next to a file on the page other than the one it had in
2026 is a build warning (`ScheduleDataNewWarnings`). Alantos sen.'s 2027 file has mixed waste
pickups over two days ("11-12") and doesn't say which places have which day: from 1 January its two
rows have those days as text instead of dates, with a build warning, and until then they keep
2026's dates only (`ScheduleDataRunsOut` doesn't count them). Installed apps find `moletu-r/` through
`regions.json` (below).

`skuodas` is Skuodo r., from the municipality's three spreadsheets (mixed waste, packaging, glass),
a year at a time. Its page about waste links 2027's, and the post that has 2026's, which is read
while that page has no file of this year for some kind, and in December none of next year's. Its
own step builds `skuodo-r/`; if it fails, yesterday's folder is kept. Next year's file of a kind is
read as soon as a page links it; until its year
starts, its routes continue this year's whose places they cover. If no newer file is linked
when a year ends, its routes keep their last dates and the build warns ("no mixed waste schedule
for 2027 on the page"). Installed apps find `skuodo-r/` through `regions.json` (below).
skuodas.lt sometimes answers GitHub's runners with a page that links no spreadsheet (HTTP 200;
in main runs each time with eku.lt, below): the build then reads the copy of the pages and their
files in `pipeline/data/schedules-skuodo-r/` that the daily refresh takes (as for Kėdainių r.),
with a build warning that says what the site answered and how old the copy is. A page that
changed for good (links, but not a spreadsheet of each kind) still fails the build. If the
cluster gets the bot page too, the refresh fails (`KubeJobFailed`) while the builds keep reading
the copy, so it doesn't show as `ScheduleDataStale`.

`ukmerge` is Ukmergės r., from the PDFs of UAB „Ukmergės autobusų parkas“ on the
municipality's page: mixed waste, packaging and glass of the town and of the district, a file
each per period, January to May and June to December. Its own step builds `ukmerges-r/`; if it
fails, yesterday's folder is kept. The next period's files are read as soon as the page links
them, next to the last ones or in their place; until their months start, their routes continue
those of the period in force that cover the same places. If no newer file of the town or of the
district is linked when a period ends, its routes keep their last dates and the build warns
("the schedule of the district ended on 2026-12-31; no newer one is read"). Installed apps find
`ukmerges-r/` through `regions.json` (below). ukmerge.lt refuses GitHub's runners (HTTP 403), so
`ukmerge` is built from the copy of its page and files in `pipeline/data/schedules-ukmerges-r/`
that the daily refresh takes (as for Kėdainių r.), with a build warning that says how old it
is: the next period's files reach the site within a day of being posted (mid-December and
mid-May), and `ScheduleDataRunsOut` fires for `ukmerge` in late May and December if they
aren't.

`anyksciai` is Anykščių r., from the two PDFs a year of the municipal company that collects its
waste: one of the villages and small towns (mixed waste, packaging and glass) and one of
Anykščiai (also green waste). Its own step builds `anyksciu-r/`. A file that can't be downloaded
or read keeps its rows of yesterday's data and the other file is still read, with a build warning
("421f0ee1.pdf: can't be read (...); yesterday's 69 rows of the villages are kept"), so
`ScheduleDataNewWarnings` fires but `generatedAt` moves; a page that no longer links both fails
the build, and yesterday's folder is kept (`ScheduleDataStale`). The company revises a year's
file in its year (the villages' 2026 file on 30 March): the page links the new one by the same
text, and of two files of one year the one uploaded last is read. Installed apps find
`anyksciu-r/` through `regions.json` (below).

`utena` is Utenos r., from the two PDFs of UAB „Utenos komunalininkas“ (the town's and the
elderships'), a year at a time: mixed waste, packaging and glass, and the town's green waste. The
elderships' mixed waste is written in words ("kiekvieno mėnesio pirmą dieną", the first day of
every month), which the build turns into the year's dates, a Sunday or a public holiday moved to
the next day as the file's note says; a rule in other words fails the build. Its own step builds
`utenos-r/`. As for `moletai`, a file that can't be downloaded or read keeps its rows of
yesterday's data, with a warning, and the other file is still read; a page without the town's or
the elderships' file fails the build, and yesterday's folder is kept. The page writes the rules
too; if the elderships it gives a day differ from the file's, the build warns
(`ScheduleDataNewWarnings`). Installed apps find `utenos-r/` through `regions.json` (below).

`ignalina` is Ignalinos r., from the PDFs of SĮ „Kompata“ on kompata.lt: mixed waste and food
waste half a year at a time (November to April, May to October: a period crosses the new year),
packaging and glass a year at a time. Its own step builds `ignalinos-r/`; if it fails,
yesterday's folder is kept. The next period's file of a kind is read as soon as a page links
it, next to the last one or in its place; until its months start, its rows continue those of
the period in force that cover the same places. If no newer file is linked when a period ends,
its rows keep their last dates and the build warns ("the mixed waste schedule ended on
2027-04-30; no newer one is read"). If a page replaces the last period's file before the next
one starts, its last pickups are kept (see "Last pickups of a replaced file"). Text next to a file's table other than its usual notes (a changed pickup,
say) is a build warning (`ScheduleDataNewWarnings`). Installed apps find `ignalinos-r/`
through `regions.json` (below).

`elektrenai` is Elektrėnų sav., from the schedule pages (no files) of UAB „Elektrėnų komunalinis
ūkis“ on eku.lt: mixed waste, and packaging and glass, of the households that sort their waste, a
page each per year. Until 2026 they have HTML tables; those of 2027 show another page of the site
in a frame, with the rows in its script. The pages are found from the company's list of the
years' pages ("2026 m."). Its own step builds `elektrenu-sav/`; if it fails (a table, a note next
to it, a frame or a page of a layout it doesn't know), yesterday's folder is kept. A note, a text
or a script of a framed page it doesn't know is a build warning: the rows are read, but it may
move a pickup. Next year's pages are read as soon as its year's page lists them; until its year
starts, its routes continue this year's whose places they cover. A year's page that doesn't list them yet is a build warning, also after its
year has started: last year's routes then keep their last dates (`ScheduleDataRunsOut` stays on)
until it does. Once its year has started, content of its own on that page (text, a picture, a
file), one schedule of the two, or no earlier year in the list fails the build. A link of no
kind we read there, and content of its own on the list of years, are build warnings. If no
newer year is listed when a year ends, its routes keep their last dates too and the build warns
("no page of 2027"). Installed apps find `elektrenu-sav/` through `regions.json` (below).
eku.lt, on the same servers as skuodas.lt, sometimes answers GitHub's runners with a page that
isn't one of its pages (in 5 of 56 main runs from 25 November to 16 December 2026, each time with
skuodas.lt): the build then reads the copy of the pages in
`pipeline/data/schedules-elektrenu-sav/` that the daily refresh takes, with a build warning that
says what the site answered and how old the copy is. The copy leaves out the pages' one-time form
token, so it changes only when a schedule page does, or the page in its frame. A list that
changed for good (no year's page) still fails the build. If the cluster gets the bot page too, the
refresh fails (`KubeJobFailed`) while the builds keep reading the copy, so it doesn't show as
`ScheduleDataStale`.

`sirvintos` is Širvintų r., from the PDFs on the municipality's two pages: mixed waste for
periods of their own (May to April until 2026, then April to June and June to December 2026),
packaging and glass a year at a time. Its own step builds `sirvintu-r/`; if it fails, yesterday's
folder is kept. A mixed waste file's period is the months of its table. The next period's file
is read as soon as the page links it, next to the last one or in its place; until its months
start, its routes continue those of the period in force that cover the same places, and from its
first month it replaces the last file (the June-December 2026 file replaced April-June's June).
If no newer file is linked when a period ends, its routes keep their last dates and the build
warns ("the mixed waste schedule ended on 2026-12-31; no newer one is read"). Installed apps find
`sirvintu-r/` through `regions.json` (below). sirvintos.lt refuses GitHub's runners (HTTP 403),
so `sirvintos` is built from the copy of its pages and files in `pipeline/data/schedules-sirvintu-r/`
that the daily refresh takes (as for Kėdainių r.; the packaging page, kept as a file, counts as a
page, so its markup alone is no change), with a build warning that says how old it is: a new
period's or year's file reaches the site within a day of being posted (in 2026 two weeks into the
mixed waste periods, packaging in December).

`kupiskis` is Kupiškio r., from the page of UAB „Kupiškio komunalininkas“ on kupkom.lt. Its mixed
waste exists only as rules on the page ("2-as mėnesio antradienis", the second Tuesday of every
month), for the town's individual houses and for the villages of each eldership. Rules don't
expire, so the build turns them into dates for a rolling window, from a month ago to the end of
the 13th month ahead (in November 2026, to 31 December 2027), as Kauno švara's dates are
calculated ahead: its last mixed waste date is always about a year away, so `ScheduleDataRunsOut`
doesn't apply to it. What notices a broken page is the build itself: a rule in other words, a
section of no place it knows, an eldership without rules or a page without the packaging file fail
it, yesterday's folder is kept (its dates still reach a year ahead) and `ScheduleDataStale` fires
the next day. The build can't notice a page left unchanged while the company changes its days;
the town's dated schedule (a PDF a year) is checked against the town's rule, and other dates are a
build warning (`ScheduleDataNewWarnings`), as is a village that two rules name in two spellings.
Packaging and glass come in a PDF a half year (January to June, July to December), the food waste
of the town and four villages in one a year. The next period's file is read as soon as the page
links it, next to the last one or in its place; until its months start, its blocks continue those
in force that cover the same places. If no newer file is linked when a period ends, its blocks
keep their last dates and the build warns ("the packaging schedule ended on 2026-12-31; no newer
one is read"). Its own step builds `kupiskio-r/`; if it fails, yesterday's folder is kept.
Installed apps find `kupiskio-r/` through `regions.json` (below).

`svencionys` is Švenčionių r., from the PDFs on the municipality's page. Mixed waste is one
sheet of **rules** with no dates and no year (made in January 2025): a weekday and weeks of the
month, "I III" (the first and the third such weekday) or "II IV", per group of places. The build
turns them into dates for a **rolling window**, from the 31 days back the data keeps to the end
of the 13th month after today's (in November 2026: 22 October 2026 to 31 December 2027), so the
window moves on with every daily run and the mixed waste rows never run out; a public holiday
isn't moved (nothing in the files says it would be). Packaging and glass come a year at a time
(the 2026 file was uploaded in December 2025 and corrected on 5 January 2026): dates for nine
elderships, and for Pabradės and Magūnų sen. rules of the year's months ("IV pirmadienis", every
month), which become that year's dates only, so the file runs out like any yearly file. Its
own step builds `svencioniu-r/`. A file that can't be downloaded or read keeps its rows of
yesterday's data, with a warning (`ScheduleDataNewWarnings`), and the other file is still read;
a page without both, a rule or a note in words the build doesn't know, or text next to the tables
it doesn't know (a changed rule could be written there) fails that file. If the build fails as a
whole, yesterday's folder is kept (`ScheduleDataStale`). Next year's packaging file is read as soon
as the page links it; until its year starts, its rows continue this year's whose places they
cover. A dated packaging column whose dates aren't the rule in its header ("II mėnesio
trečiadienis") is a build warning. Installed apps find `svencioniu-r/` through `regions.json`
(below). svencionys.lt refuses GitHub's runners (HTTP 403), so `svencionys` is built from the
copy of its page and files in `pipeline/data/schedules-svencioniu-r/` that the daily refresh
takes (as for Kėdainių r.), with a build warning that says how old it is: next year's packaging
file, or a new sheet of rules, reaches the site within a day of being posted.

`zarasai` is Zarasų r., from the municipality's page: mixed waste is a scanned image of rules
("2-ą ir paskutinį mėnesio pirmadienį", the second and the last Monday of the month, and the
places of each route), which can't be read as text. Each scan is transcribed once into its
own `pipeline/data/rules-zarasu-r-<day>.json`, with its address and two hashes: the file's
SHA-256 and that of the images its pages draw. The page links a
file per year ("Nuo 2026-01-01; Nuo 2027-01-01"); each applies until the day before the next one
of its kind, and is read until a month after that. Every day the build downloads the scans the
page links and looks up each one's transcription by the file's hash, else by its images' (the
same scan saved again, in another PDF version or with its page turned, is still read): the
rules become dates from a
month ago (or the day the scan applies from) to the day before the next scan, the last one to
about 13 months ahead, so the mixed waste schedule never runs out and `ScheduleDataRunsOut`
doesn't watch it. Next year's routes that cover all the places of one of this year's continue
it; the others wait for their year with a build warning. If a scan has no transcription (a new
or a changed one), or the page links none, the build fails ("the published scan … changed or is
new (hash …, images …); transcribe it in pipeline/data/rules-zarasu-r-<day>.json") and yesterday's
`zarasu-r/` is kept, so `ScheduleDataStale` fires for `zarasai` the next day: transcribe the new
scan (CONTRIBUTING.md) and merge the PR.
Packaging and glass come from a text PDF, a year at a time, read as usual. Food waste, in
Zarasai and Dusetos, is a scan a year too, transcribed in `pipeline/data/food-zarasu-r-<day>.json`
and found by its hashes the same way, a row per place it names: next year's scan continues this
year's rows of the places it names again, so they get next year's dates in December. A food
waste scan in force without a transcription (or a page without one) stops the build as the
mixed waste scan does ("… the food waste scan changed or is new (hash …, images …); transcribe it in
pipeline/data/food-zarasu-r-<day>.json"), so yesterday's food waste dates stay published and
`ScheduleDataStale` fires. Next year's, posted in December, only leaves its own dates out, with
that warning plus "; its food waste is left out", which fires `ScheduleDataNewWarnings` until
it is transcribed; from 1 January it stops the build too. The rows of the page are read with
the same strict link reader for every kind, so a food waste link of other words stops the
build (and the copy job) as well. All are one part,
the publisher's, as for Širvintų r. (the app takes a settlement's schedules from one place in
the file), so while the scan waits for its new transcription, a new packaging file waits too.
Installed apps find `zarasu-r/` through `regions.json` (below). zarasai.lt refuses GitHub's
runners (HTTP 403), so `zarasai` is built from the copy of its page, the scans and the packaging
file in `pipeline/data/schedules-zarasu-r/` that the daily refresh takes (as for Kėdainių r.),
with a build warning that says how old it is, and the hash check compares the copy's scan: a new
scan reaches the copy within a day of being posted, and the build stops the day the copy has it.

`kaisiadorys` is Kaišiadorių r., from SĮ „Kaišiadorių paslaugos“, which took over its collection
from UAB „Švara ID“ on 16 November 2026 (for three months, or until a tender picks an operator).
Until then its mixed waste came from Kauno švara's file, with Kauno r. in `kauno-r/`; the same
source id now has its own folder, `kaisiadoriu-r/`. The build reads the company's schedules
page: the page's script asks the site for a year's data (`admin-ajax.php`, with a token from the
page), every location (a village, a street of Kaišiadorys, a garden community) with its dates
of mixed waste, packaging, glass and green waste. This year and the next are read, one request
every 10 seconds (the site's crawl delay): next year's schedules are read the day the site has
them. Next year's mixed waste may be on the page as PDFs first (31 December 2026: one of pickups
every two weeks, one of every four), found by their links' texts and read next to the data. The
PDFs name fewer places than the data: the others keep their last dates, with a build warning each
until the data has the year. Food waste isn't in that data: the company collects it (from November
2026, in one bin with green waste) in Kaišiadorys, Žiežmariai, Rumšiškės, Gudiena, Pravieniškės,
Aviliai and Stasiūnai. The page links food waste PDFs by their schedule titles. The winter table
prints years above the months. The annual table puts the year in the title and lists January
through December in one header. The build combines matching places across the PDFs, counting shared
pickup dates once. A PDF the page doesn't link (of mixed waste: one of the two of a year, or this
year's while the data has none), or that can't be downloaded or read, keeps yesterday's rows of its
kind with a build warning (`ScheduleDataNewWarnings`); the live check of a pull request fails
instead. A location the Address Register doesn't have in its eldership is a build warning
(`ScheduleDataNewWarnings`), as are typos it matched; too few schedules of a kind (under 200 of
packaging or glass, 150 of mixed waste), an answer that isn't the year's data, or no schedules for
either year fail the build, and yesterday's `kaisiadoriu-r/` is kept (`ScheduleDataStale`).
The schedules are a year at a time: in November 2026 they ended on 31 December (mixed waste;
packaging 23 December, glass 17 December, green waste 24 December; the food waste PDF runs to 18
February 2027), and their last dates are in `metrics.txt`
(`siuksliaveze_data_last_date_timestamp_seconds`), and `ScheduleDataRunsOut` fires for
`kaisiadorys` mixed waste from 25 December (a week before 1 January, the first pickup after the
data) if 2027's isn't read by then, and for its food waste
(collected all year) from 3 March 2027 if the operator's next food waste PDF isn't read by
then. Installed apps find
`kaisiadoriu-r/` through `regions.json` (below); app versions that knew only `kauno-r/` lost
Kaišiadorių r. on 24 November 2026 with Kauno švara's file.

The job therefore publishes the state of the data with every run:

- `https://aurimasnav.github.io/atlieku-surinkimo-grafikas/metrics.txt` (Prometheus format)
- `https://aurimasnav.github.io/atlieku-surinkimo-grafikas/status.json` (the same as JSON)
- `https://aurimasnav.github.io/atlieku-surinkimo-grafikas/warnings.html` (every source's build
  warnings, the new ones first; `warnings.html#<source>` jumps to a source) and `warnings.json`
  (the same as JSON)

| Metric | Meaning |
|---|---|
| `siuksliaveze_data_expected{source}` | 1 for every source of [`pipeline/expected-sources.json`](../pipeline/expected-sources.json), the sources the site should have, built or not (see [The sources the site should have](#the-sources-the-site-should-have)); the first lines of the file |
| `siuksliaveze_data_generated_timestamp_seconds{source}` | when the published data of `nemencine` / `nemezio` / `kauno` / `kauno-ekonovus` / `mazeikiai` / `telsiai` / `plunge` / `rietavas` / `klaipedos` / `jurbarkas` / `taurage` / `silale` / `pagegiai` / `siauliai` / `radviliskis` / `alytus` / `pasvalys` / `rokiskis` / `birzai` / `panevezio-r` / `marijampole` / `vilkaviskis` / `kalvarija` / `kazluruda` / `sakiai` / `raseiniai` / `jonava` / `kretinga` / `silute` / `trakai` / `salcininkai` / `kedainiai` / `moletai` / `skuodas` / `ukmerge` / `anyksciai` / `utena` / `ignalina` / `elektrenai` / `sirvintos` / `kupiskis` / `svencionys` / `zarasai` / `kaisiadorys` was built |
| `siuksliaveze_data_areas{source,kind}` | schedules per waste type |
| `siuksliaveze_data_places{source}` | settlements (`nemencine`, `nemezio`; for `mazeikiai`, `telsiai`, `plunge`, `rietavas`, `klaipedos`, `jurbarkas`, `taurage`, `silale`, `pagegiai`, `siauliai`, `radviliskis`, `alytus`, `pasvalys`, `rokiskis`, `birzai`, `panevezio-r`, `marijampole`, `vilkaviskis`, `kalvarija`, `kazluruda`, `sakiai`, `raseiniai`, `jonava`, `kretinga`, `silute`, `trakai`, `salcininkai`, `kedainiai`, `moletai`, `skuodas`, `ukmerge`, `anyksciai`, `utena`, `ignalina`, `elektrenai`, `sirvintos`, `kupiskis`, `svencionys`, `zarasai` and `kaisiadorys` those with a schedule) or addresses (`kauno`; for `kauno-ekonovus` those that got its glass or packaging) covered |
| `siuksliaveze_data_last_date_timestamp_seconds{source,kind}` | the last pickup date in the published schedules (not for `kauno`, whose dates are calculated ahead; `kauno-ekonovus` has Ekonovus' dates cut at 180 days ahead, so its last date is always about six months away; `kupiskis` mixed waste is calculated ahead too, to the end of the 13th month, and `svencionys` mixed waste, the end of its rules' rolling window, about 13 months ahead; `zarasai`'s mixed waste dates are calculated ahead too, so its last date is always about 13 months away) |
| `siuksliaveze_data_next_due_timestamp_seconds{source,kind}` | when the first pickup the published schedules don't have is due: each schedule's last date plus the days between its last pickups (`intervalDays` of its row, which the build takes from all the dates of its file before it drops those older than a month; without it, from its published dates), the earliest of them. A schedule whose next pickup falls on or before the waste type's last date counts as due the day after that date (its interval was short: a row on the first Tuesday of each month is 28 or 35 days apart); one two intervals behind that date has stopped (a route that ends in autumn, a row a newer file replaced, last year's routes next to next year's file) and doesn't count; with no schedule left to count (one date each and no interval), the last date. Never before the last date. `ScheduleDataRunsOut` reads this |
| `siuksliaveze_data_not_posted{source,kind}` | 1 for a waste type whose next period the source hadn't posted when its data was built, from evidence of that run (see [Schedules that aren't posted yet](#schedules-that-arent-posted-yet)); without the series nothing is known. `ScheduleDataRunsOut` waits while it is there |
| `siuksliaveze_data_warnings{source}` | warnings of the last build, e.g. rows not linked to a settlement |
| `siuksliaveze_data_new_warnings{source}` | warnings of the last build that [`pipeline/known-warnings.json`](../pipeline/known-warnings.json) doesn't list: new typos and renamed places show up here (see [Build warnings](#build-warnings)) |
| `siuksliaveze_status_checked_timestamp_seconds` | when the daily job last wrote this file |
| `siuksliaveze_register_snapshot_timestamp_seconds` | when the oldest Address Register snapshot the builds read (`pipeline/data/registry-*.json`, `address-points-*.json`) was taken, the start of its day in UTC; `status.json` has the date as `registerTakenAt`. The register's sites refuse GitHub's runners, so the builds read only these, and a CronJob in the maintainer's cluster in Lithuania refreshes them weekly (CONTRIBUTING.md). `ScheduleDataRegisterOld` reads this |

If a source fails, its `generated` time stays old while `checked` keeps moving:
`ScheduleDataStale` (below) fires for that source. If the job doesn't publish at all (the
schedule didn't start, the run hit its time limit, the deploy failed), both stay old together:
that is one problem, so only `ScheduleDataNotPublished` fires, not an alert per source.

### Schedules that aren't posted yet

When a schedule's dates run out, the next period is either posted and not read, which someone must
fix, or not posted, and then there is nothing to do but wait. A build that reads the provider's own
page goes through the rest of the page's content too (`pipeline/src/schedule_pipeline/not_posted.py`):
every link, document, image and frame, whatever it is called, and every text that names a year
after the last one read. Menus, footers and scripts aren't content.

- **Nothing of the kind:** the waste types of its files get `siuksliaveze_data_not_posted`
  (`notPosted` in `status.json`), and `ScheduleDataRunsOut` waits.
- **A later year is named:** no evidence, so `ScheduleDataRunsOut` fires as it would without it, and
  the text is a build warning.
- **Something else that isn't read** (a new link, a picture): a build warning. A source with a
  warning `known-warnings.json` doesn't list has no evidence, and `ScheduleDataNewWarnings` fires
  the same day. Acknowledge what is no schedule, as any warning.

From 1 January the builds also warn that the year's schedule isn't on the page ("no household
schedule for 2027 on the page"). Next to the evidence that is nothing new, so it neither withholds
it nor makes `ScheduleDataNewWarnings` fire.

The evidence is of one run: a part kept from an earlier build, a folder published again after a
failed build and a site copy have none. The rule reads it over 36 hours, so one day on which the
site answers the runner with another page changes nothing. It ends 36 hours after the first publish
without it, up to 60 hours after the last build that had it.

It counts until the first missing pickup is 28 days overdue. Then the alert fires whatever the page
has, because the schedule may be somewhere the build doesn't look (Skuodo r.'s mixed waste file for
2026 came on 23 January 2026, the latest seen). It does so for every waste type with evidence, also
for those the rule doesn't watch otherwise (Skuodo r.'s and Elektrėnų sav.'s glass).

| Source | What is looked at |
|---|---|
| `trakai`, `salcininkai` | the content of their pages on ecoservice.lt |
| `skuodas` | the page about waste, which links the schedules or a post with them (next year's may be a new one), and the post while it is read |
| `elektrenai` | the list of years, and a later year's pages: one that lists nothing yet is no schedule |

The other sources of `ScheduleDataRunsOut` give no evidence yet, so it fires for them as before:

- `silute`, `kedainiai`, `ukmerge`, `sirvintos`, `svencionys` and `zarasai` are read from a site
  copy, whose page is of the day its files last changed. `anyksciai` and `ignalina` are on some days.
- `kaisiadorys`: its page also has the schedules of waste the app doesn't read, for next year too.
- `nemencine` and `nemezio`: their files' periods are known only from what is in them.
- The rest could: their pages' other documents have to be told apart first.

### The sources the site should have

If a source's build fails and there is no published data to keep, or `metrics.txt` is cut
short, the source's series leave the file, and a rule over them can't fire for it.
[`pipeline/expected-sources.json`](../pipeline/expected-sources.json) lists the sources the
site should have (the 44 above), and `metrics.txt` publishes them first, as
`siuksliaveze_data_expected{source} 1`, so `ScheduleDataSourceMissing` (below) fires for a
listed source that is missing until it is back or a PR removes it from the list. `status.json`
has the list too (`expected`), with the listed sources the run didn't publish (`notBuilt`) and
the published sources it doesn't list (`notListed`).

A PR that adds a provider adds its source to the list (and to its build's `sources` in
`pipeline/src/schedule_pipeline/live_builds.py`), and a PR that removes a provider removes it,
so the source and its list line appear or go in the same publish and nothing fires. The live
check compares the [selected builds](../CONTRIBUTING.md#live-checks-on-pull-requests)
with their entries in the list. Add any unlisted source. If an expected source is missing,
fix the build or remove the entry in the PR that removes the provider. The combined job
reports missing folders and checks the remaining builds. A unit test in `build` also
checks that the list is the sources the builds in `live_builds.py` publish, the providers their
modules define and the table of sources above. The daily job doesn't compare: it publishes what
it has, and the alert names what is missing.

### Last pickups of a replaced file

Most providers link the next file next to the one in force, and some instead of it, days before it
starts: next year's in December, April-June's in March. Without the file in force its last pickups
would be gone from the app days before they are, so the build keeps them from the data published
before (`build.LastDates`): when no file of a schedule (a kind of waste, of a municipality or an
eldership where they have files of their own) is for today and one starts later, the rows
published before stand in for the missing file until the day before the next one starts, and its
rows continue them as with both files on the page. Rows name the files they come from (`files`,
left out when it is the kind alone), so only the rows of the file that is gone are kept. A kind of
waste that has moved to another file (Panevėžio r.'s glass, from 2027 in the packaging file) counts
too: its rows are kept when the file they are in now has it for later only.

Which days a file is for is what it says of itself, the months of its table or of its link, and
never when its first pickup is. A corrected file of January-March is for January-March, whatever
days it has left, so its own pickups count and yesterday's don't come back. A file that says a year
at most is for the whole year.

Nemenčinė's lists of addresses are joined address by address, so the published rows of a list that
is gone are read back as the addresses they stand for (`address_list._read_back`).

Each such file is a build warning ("packaging: the schedule from 2027-04-01 has replaced the one
before it; the pickups of its 13 rows until 2027-03-30 are kept from the data published before").
Nobody has to act on it, so it is never new. If the data published before can't be downloaded, that
provider's build fails rather than drop the pickups, and yesterday's data is kept. A schedule that
starts later and has no rows published before gives a new warning ("packaging: no schedule until
2027-01-01, and none was published before"), on that day only: the next day the next file's rows are
the ones published before. If the next file is for a part of a year, another new warning comes every
day while no pickup is left to keep and there is time for more than two before that file starts
("packaging: no schedule for today; the next starts on 2027-07-01"): the file between them is
missing or wasn't found. A file of green waste for April to November gives neither.

Not covered within a year, only at its turn: Jurbarko r.'s packaging (a file per quarter in 2027)
and Panevėžio r.'s mixed waste (January-July in 2027). Their readers take one file per year of each
kind, the newest (`tratc.select_files`, `pratc.select_files`), so the next one replaces the one in
force even with both on the page.

### Build warnings

Every build lists what it couldn't read cleanly: a row whose place isn't a settlement, a text
kept without exact dates, a site copy used because the site didn't answer. Most of them stay the
same from day to day and have been checked, so the count alone says little. Each part of
`schedule.json` (and Kauno švara's `kauno-r/schedule.json`, with its other municipalities and
Ekonovus' part in `providers[]`) therefore publishes the texts next to the count (`warningTexts`), and the status step compares
them with [`pipeline/known-warnings.json`](../pipeline/known-warnings.json), the warnings
someone has checked, per source. `siuksliaveze_data_new_warnings` counts the rest, and
`warnings.html` lists them first.

The comparison leaves out what changes from run to run while the warning stays the same: numbers
become `#` (row, page and line numbers, dates and years), and so do the months of the period in
the name of the file a warning starts with. A warning about what a file says, whose file name is
followed by a place in the file (a sheet `[…]`, `page N`, `row N`, `route N`, or a second file
name: `X.xlsx - Y.pdf page N`), has the name left out altogether (`<file>`): the next period's
file says the same whatever the publisher calls it, so
`2027-pakuotes-stiklas-grafikas-MAZEIKAI.xlsx [Mažeikiai 2027]: the rules for shared containers
have no dates; not read` and `Mazeikiai_pakuociu-grafikas-_2026.xlsx [Mažeikiai 2026]: …` are
both `<file> [Mažeikiai #]: …`, and Nemenčinė's `2026 m- birželis-gruodis mėn …xlsx row 715`
and next half year's `2027 m- sausis-birželis mėn …xlsx row 20` are both `<file> row #` (a
rule's months, after the file name, stay). A warning about the file itself, its name followed by
`: ` ("no year in the file name; not read", "a spreadsheet of no kind we know; not read", "not
read, Y is a newer … schedule"), keeps the name, with its numbers and the months of its period
as `#`: a warning about a newly linked file itself is new, unless its name differs from a
listed one only in those. The numbers of a name stay: those of a place a row
names (`SB "Girios -7"`, `Kelmės miestas 3`, a house number, in "not a settlement …" and "not
linked to any settlement …" warnings, which have no row numbers) and a route's (`route 13` is
other places than `route 3`). A site copy's
"unavailable (…); used the copy from … (… days old)" becomes "unavailable; used the copy". A
source that published its data before the texts were published counts no new warnings. The
entries of `known-warnings.json` are normalised the same way when they are read, so an entry
written before a change to these rules still matches; `--write-known` writes them anew.

The last pickups kept of a replaced file (above) are never new, and `--write-known` doesn't list them. Nor is
a site copy used: eight sites (`elektrenai`, `kedainiai`, `silute`, `sirvintos`, `skuodas`,
`svencionys`, `ukmerge`, `zarasai`) refuse or mis-answer GitHub's runners on some days and answer on others, which nobody has to act on, and a
baseline written on a day such a site answered would otherwise turn its next refusal into an
alert. A source whose build keeps failing is `ScheduleDataStale`'s.

A new warning stays new until it is fixed or acknowledged, however many days pass. The live
check compares each selected source's warnings with the published ones. It lists the
new ones in the job summary and fails while there are
any that the published `warnings.json` doesn't list as new too. Those it does are already live
(the alert is firing, whatever the PR does): the summary lists them apart, as "already live",
and they don't fail the check, so one new warning on the site doesn't turn every pipeline PR
(Renovate's too) red. To acknowledge them, after checking that they are harmless:

1. Get the site the warnings come from: the `schedule-data-<PR>` artifact of the PR's live
   check for a selected source that built successfully, or the `github-pages` artifact of
   the daily run. The latter is a zip with
   `artifact.tar` inside, kept for one day:
   `gh run download <run> -n github-pages -D dl && mkdir site && tar -xf dl/artifact.tar -C site`.
2. In `pipeline/`, run `uv run python -m schedule_pipeline.status --site <site> --write-known`.
   It rewrites `known-warnings.json` from the site's warnings: a source's list becomes what its
   build gave, so warnings it no longer gives are dropped; sources the site doesn't have keep
   their lists.
3. Commit `pipeline/known-warnings.json` (a branch and a PR, as always). Once it is merged and
   the next run has deployed, the metric goes back to 0 and the alert resolves.

To fix a warning instead, fix the parser or the data (an alias, a correction); once the build no
longer gives it, `--write-known` drops it from the file the next time.

Entries no build gives any more are also dropped by themselves, once their source's builds
haven't given them for 30 days (`schedule_pipeline.known`). Years and dates are written as `#`,
so without that a note acknowledged in December about next year's routes ("the 2026 route '…'
doesn't match one 2027 route") would match the same note a year later and hide it. Nothing is
ever added this way:

- After the status step, the daily job writes
  `https://aurimasnav.github.io/atlieku-surinkimo-grafikas/known-warnings-seen.json`: for each
  source the `generatedAt` of its latest build (`builtAt`) and for each entry since when its
  builds don't give it (`missing`: the `generatedAt` of the first build that didn't; null while
  they do), carried forward from the published file. A part kept from an earlier build
  republishes that build's warnings and time, so it counts as no build: a source whose build
  fails changes nothing until it builds again (ScheduleDataStale is the alert for that). An
  entry the file doesn't have yet (just acknowledged) is missing from that run if the build
  doesn't give it. If the published file can't be read or carried forward, every entry starts
  again from that run, with an annotation on the run; that only delays the drops.
- On the 1st of each month the `known-warnings` CronJob in k8s-at-home
  (`gitops/siuksliaveze-snapshot`, next to the jobs that refresh `pipeline/data`) runs
  `uv run python -m schedule_pipeline.known --prune` on main: it drops the entries missing for
  30 days by their source's latest build (`builtAt − missing`; for a source no longer in
  `pipeline/expected-sources.json`, 30 days of the calendar since its last build), then opens the
  PR and merges it once `check` and `build` pass. It reads the latest published file, normally
  that morning's (the daily run starts at 04:17 UTC and is done in about half an hour). It drops
  nothing if the file is missing or more than 3 days old, and fails, so KubeJobFailed says the
  daily job has stopped writing it.

A warning that comes back after its entry was dropped is new again, as any warning nobody has
checked: green waste out of season, a file of a quarter or half a year, or a file that can't be
read for over 30 days while the rest of its source builds.

### The index of regions

The last step before the deploy writes
`https://aurimasnav.github.io/atlieku-surinkimo-grafikas/regions.json`
(`schedule_pipeline.regions`): every region folder in `site/`, the root `schedule.json` of
Vilniaus r. included, with its `kind`, its `files` and its `providers`. It is generated from
what is about to be deployed, after the steps that keep yesterday's data, so nothing lists
regions by hand.

The app reads it on every refresh and downloads the folders it lists next to the ones it was
built with (`REGION_URLS` in `app/src/lib/config.ts`), so a new folder in the format of
`schedule.json` (`kind: "settlements"`, with an `addresses.json` for "Use my location")
reaches installed apps without an app update. If `regions.json` can't be downloaded, the app
uses the copy it saved last time, or its built-in list. A folder that a newer `regions.json`
no longer lists is taken off the phones, except the built-in ones, so remove a published folder
only on purpose. A folder in Kauno švara's per-address format (`kind: "addresses"`) is listed
too, but the app reads that format from `kauno-r/` only: another such folder still needs an
app update. Fields can be added to the file without a new `schemaVersion`; the app ignores the
ones it doesn't know, and regions of a kind it doesn't know.

## Prometheus

GitHub Pages serves the file as plain text, which Prometheus scrapes directly; no exporter and
no access from GitHub to your network is needed. The data changes once a day, so scrape rarely.

```yaml
scrape_configs:
  - job_name: siuksliaveze-data
    scheme: https
    metrics_path: /atlieku-surinkimo-grafikas/metrics.txt
    scrape_interval: 15m
    static_configs:
      - targets: [aurimasnav.github.io]
```

Alert rules:

Every rule reads the newest sample of a window with `last_over_time(...)`. A plain selector like
`siuksliaveze_data_places` only looks back 5 minutes (Prometheus' `--query.lookback-delta`), so
with a 15-minute scrape it has no value for 10 of every 15 minutes: alerts with `for:` never
fire, and the others fire and resolve every 15 minutes. Keep every window at least twice the
scrape interval (`[30m]`).

A failed fetch leaves a gap in every series but `up`, which gets a 0, and a window bridges
(window / 15 minutes - 1) failed fetches in a row. Once it is empty, an alert that should stay
until someone fixes something resolves with nothing fixed and fires again after its `for:`. So
those rules read longer windows: `[45m]` bridges two failed fetches in a row, `[2h30m]` nine,
until `ScheduleDataNotScraped` has fired (at the 9th). Each rule says which window and why.

```yaml
groups:
  - name: siuksliaveze-data
    rules:
      - alert: ScheduleDataNotPublished
        # The job runs daily at 04:17 UTC and writes checked_timestamp at the end of every run
        # that publishes, whatever its sources' builds did: 30 hours means the job itself missed
        # a run (nothing started it, the run hit its time limit, the deploy failed). One
        # alert for all sources. [2h30m] bridges nine failed fetches in a row, so in a fetch
        # outage it keeps firing until ScheduleDataNotScraped has fired (at the 9th); a shorter
        # window would resolve it before that one fires. The newest sample still wins, so a
        # publish clears it at the next evaluation.
        expr: time() - last_over_time(siuksliaveze_status_checked_timestamp_seconds{job="siuksliaveze-data"}[2h30m]) > 30 * 3600
        for: 30m
        labels: { severity: warning }
        annotations:
          summary: "The daily job hasn't published for {{ $value | humanizeDuration }}"
          description: "Check the last run of the Schedule data workflow on GitHub."
      - alert: ScheduleDataStale
        # A source the last published run didn't rebuild: its build failed and yesterday's part
        # was kept, so its data lags the job's checked time by more than a run takes (2 hours).
        # It fires 30 hours after the source's last good build. While the whole job is late,
        # every source is about as old as the checked time, so only ScheduleDataNotPublished
        # fires. max(): `on ()` needs one checked series.
        # [30m], not [45m]: a source the run drops from metrics.txt keeps its last, old sample
        # in the window next to the new checked time for the window less one scrape. [30m]
        # holds it 15 minutes, well under the `for: 30m`; [45m] would hold it the whole 30
        # minutes, the edge of firing next to ScheduleDataSourceMissing (two alerts for one
        # cause). So two failed fetches in a row still resolve it once.
        expr: |-
          (time() - last_over_time(siuksliaveze_data_generated_timestamp_seconds{job="siuksliaveze-data"}[30m]) > 30 * 3600)
            and
          (max(last_over_time(siuksliaveze_status_checked_timestamp_seconds{job="siuksliaveze-data"}[30m]))
            - on () group_right last_over_time(siuksliaveze_data_generated_timestamp_seconds{job="siuksliaveze-data"}[30m])
            > 2 * 3600)
        for: 30m
        labels: { severity: warning }
        annotations:
          summary: "Schedule data of {{ $labels.source }} is {{ $value | humanizeDuration }} old"
          description: "The daily build of this source fails, so the job keeps publishing its old data. See the Schedule data workflow on GitHub."
      # [45m] on both sides keeps it firing through two failed fetches in a row.
      - alert: ScheduleDataShrank
        expr: |-
          last_over_time(siuksliaveze_data_places{job="siuksliaveze-data"}[45m])
            < 0.9 * last_over_time(siuksliaveze_data_places{job="siuksliaveze-data"}[45m] offset 1d)
        labels: { severity: warning }
        annotations:
          summary: "{{ $labels.source }} covers 10% fewer places than yesterday"
      # A warning pipeline/known-warnings.json doesn't list (new typo or renamed place?). It
      # stays until the parser is fixed or the warning acknowledged (see Build warnings), so
      # [2h30m], as for ScheduleDataNotPublished: it keeps firing through a fetch outage until
      # ScheduleDataNotScraped has fired. The 0 published after a fix or an acknowledgement
      # still clears it at the next evaluation. The `unless` part drops a source that left
      # metrics.txt while the file is fetched (ScheduleDataSourceMissing's alert; same [45m]
      # windows as that rule's), so its last warnings don't stay for 2h30m beside that alert.
      - alert: ScheduleDataNewWarnings
        expr: |-
          last_over_time(siuksliaveze_data_new_warnings{job="siuksliaveze-data"}[2h30m]) > 0
            unless on (source)
          (
            group by (source) (last_over_time(siuksliaveze_data_new_warnings{job="siuksliaveze-data"}[2h30m]))
              unless on (source)
            group by (source) (last_over_time(siuksliaveze_data_new_warnings{job="siuksliaveze-data"}[45m]))
              and on ()
            (max_over_time(up{job="siuksliaveze-data"}[45m]) == 1)
          )
        for: 30m
        labels: { severity: warning }
        annotations:
          summary: "{{ $labels.source }}: {{ $value }} new build warnings (not in pipeline/known-warnings.json)"
          dashboard: "https://aurimasnav.github.io/atlieku-surinkimo-grafikas/warnings.html#{{ $labels.source }}"
      # Mažeikių r., Klaipėdos r., Jurbarko r. and Šiaulių RATC get one file per year. If next
      # year's isn't posted, or the job no longer recognises it, the build stays green while
      # the reminders stop after the last date. The rule watches the first pickup after it:
      # siuksliaveze_data_next_due_timestamp_seconds, each schedule's last date plus the shorter
      # of its last two intervals, the earliest after the waste type's last date (a schedule whose
      # estimate falls inside the data counts as due the day after it; one two intervals behind
      # has stopped). So it fires a
      # week before someone would miss a pickup, not a week before the last date: a provider
      # that collects once a month in winter and posts next year's files in mid-December raises
      # nothing weeks ahead with nothing to do (Molėtų r.'s mixed waste and Šilalės r.'s packaging
      # fired so from 7 and 8 December 2026, their first pickups after the data due on 29
      # December). The next pickup is never before the last date, so this fires no earlier than
      # a rule on the last date would. Only these sources: the quarterly files of the
      # Vilniaus r. companies come close to their last date every quarter. Klaipėdos r. collects
      # glass four or five times a year and green waste from April to November, Jurbarko r.
      # glass four times a year (last on 3 December 2026) and green waste last in mid-December,
      # and Šiaulių RATC glass four times a year (last between 30 October and 31 December 2026
      # in its five municipalities) and green and food waste last in November, before next
      # year's files are usually posted: so only their mixed waste and packaging.
      # Telšių r., Plungės r. and Rietavo sav. (same publisher as Mažeikių r.): every kind
      # of Telšių r. and Plungės r. ends on 28-31 December, and Plungės r. food waste on 18
      # December 2026, watched too (their 2027 files are read since December 2026). Rietavo sav.
      # collects glass four times a year (last on 25
      # November 2027), so only its mixed waste and packaging.
      # Alytaus RATC's contract year runs from March to February. The last mixed waste pickups
      # of its six municipalities fall between 9 and 27 February 2027, and `alytus` has the
      # latest of them: the alert means none of next year's mixed waste files has been read.
      # Not its packaging and glass: those of Alytaus r. and Prienų r. run to March 2028 (a new
      # contract from December 2026), which hides the others' February ends.
      # Radviliškio r.: its mixed waste file covers a quarter (October-December 2026), its
      # packaging file a year, both to 31 December 2026. They were made in the last days before
      # their periods (the mixed waste file on 24 September, the 2026 packaging file on 29
      # December 2025), so a week's notice would fire every quarter: 2 days, so the alert means
      # a pickup the data doesn't have is 1-2 days away and nothing newer has been read. Not its
      # glass (four or five times a year, the latest on 25 December 2026, before next year's
      # file is usually posted) nor its green waste (last in November).
      # Tauragės r., Šilalės r. and Pagėgių sav. (same publisher as Jurbarko r.): the kinds
      # whose 2026 schedules end on 15-31 December; their first pickups after the data are due
      # from 29 December (Šilalės r. and Tauragės r. packaging), so this fires from 22 December
      # at the earliest. Tauragės r. glass is collected four times a year (last on 30 November 2026)
      # and Pagėgių sav. green waste last on 11 December, so not those.
      # Panevėžio RATC: the mixed waste, packaging and glass of its four municipalities end on
      # 25-31 December 2026 (glass is collected once a quarter, but some route has a pickup in
      # the last week). Not food waste, whose last pickups are on 10-23 December. Its 2026
      # files were uploaded on 30 and 31 December 2025, so expect this to fire in the last week
      # of December until next year's are read. Panevėžio r.'s mixed waste (a Word document
      # in 2026, a spreadsheet for January to July 2027, whose routes give the 2026 routes their
      # dates) runs to 30 July 2027, so it fires from the end of July 2027 until the schedule
      # for August to December is read.
      # The five municipalities of Marijampolė county get calendar-year files, posted in
      # December (the 2026 PDFs were made between 2 and 16 December 2025). Mixed waste,
      # packaging and food waste end on 28-31 December everywhere. Not glass: every four weeks,
      # last on 18 December 2026 in Kazlų Rūdos sav. and on 24 December in Vilkaviškio r.
      # Raseinių r. and Jonavos r. get calendar-year files too (Raseinių r.'s 2026 PDFs were
      # made on 22 December 2025). Raseinių r.: mixed waste, packaging and glass end on 29-31
      # December (glass four times a year, but some route in December); not green waste, last
      # on 12 November. Jonavos r.: mixed waste and packaging end on 30-31 December; not glass,
      # four times a year, last on 30 October.
      # Kretingos r.: mixed waste comes half a year at a time, so it nears its end every June and
      # December (its last pickups on 30 June and 31 December 2026); packaging and Kretinga's food
      # waste a year at a time (last on 21 and 23 December 2026). Its files are posted a week or
      # two before their periods (the 2026 files were made on 15 December 2025, the July-December
      # mixed waste file on 23 June 2026), so a week's notice would fire every half year: 2 days,
      # as for Radviliškio r. Not glass (once a quarter, from the packaging file; the latest on 28
      # December 2026) nor green waste (April to November).
      # Šilutės r., Trakų r. and Šalčininkų r. (UAB „Ecoservice“): calendar-year files whose
      # every kind ends on 28-31 December 2026 (glass and packaging have a route with a pickup in
      # the last week). The 2026 files of Šilutės r. and Šalčininkų r. were made on 17-18
      # December 2025, Trakų r.'s on 15 January 2026. Until then the evidence below keeps this
      # quiet for `trakai` and `salcininkai`.
      # Kėdainių r. gets calendar-year files: the latest mixed waste pickup is on 31 December
      # 2026 (Kėdainiai, every two weeks), packaging on 28 December, so this fires from 25
      # December (the next pickup is due on 1 January) if next year's files aren't read by then.
      # In January the next pickup stays 1 January, in the past, so it keeps firing, rightly:
      # the app has no dates until they are. The 2026 files were made on 8 December 2025; the page with 2025's was dated 3
      # January 2025 (web archive). It was last edited on 23 February 2026, for a corrected
      # Surviliškio sen. file.
      # Not glass: four times a year, last in October.
      # Molėtų r.: calendar-year files (the 2026 PDFs were made on 18 December 2025). Mixed
      # waste ends on 1-14 December 2026, collected every four weeks in winter (the main
      # settlements twice a month from April to September), so its first pickup after the data
      # is due on 29 December and this fires from 22 December until next year's files are read;
      # packaging ends on 15-31 December, its next pickup due on 11 January. Not glass (four times a year, last on 30
      # October) nor the town's green waste (last on 17 December).
      # Skuodo r.: calendar-year files; mixed waste ends on 31 December 2026 (Skuodas town's
      # weekly pickups on 25 and 28 December) and packaging on 29 December. Its 2026 packaging
      # file was uploaded on 30 December 2025, the mixed waste file on 23 January 2026: until then
      # the evidence below keeps this quiet. Not glass, five times a year, last on 2 December 2026.
      # Ukmergės r.: every kind comes in two periods a year, January to May and June to
      # December, so mixed waste and packaging near their ends every May and December (the last
      # pickups on 28-29 May and 29 December 2026). The files are posted two or three weeks
      # before their periods (made on 17-18 December 2025 and 13 May 2026), but are read from
      # the copy in pipeline/data (ukmerge.lt refuses the runners), which the daily refresh
      # takes after they are posted: a week's notice, as for Šilutės r., so there is time to
      # refresh it by hand if that fails. Not
      # glass, once or twice a period and last weeks before its end (1 May and 4 December
      # 2026). The town's and the district's files are one source: a late file of one of them
      # doesn't fire while the other's newer file is read.
      # Anykščių r.: calendar-year files; mixed waste, packaging and glass end on 31 December 2026
      # (glass four times a year, but one route on 31 December). Not Anykščiai's green waste,
      # last on 21-22 December. The 2026 files were made on 18 December (the town's) and 31
      # December 2025 (the villages'), so expect this to fire from 24 December until next
      # year's villages' file is read.
      # Utenos r.: calendar-year files, the town's and the elderships' (the 2026 PDFs were made
      # on 1 and 9 December 2025 and uploaded on 23 December). Mixed waste ends on 30 December
      # 2026 (the town's; the elderships' rules give 1-14 December) and packaging on 30 December;
      # the first mixed waste pickup after the data is due on 31 December, so this fires from 24
      # December until next year's files are read. Not glass (four times
      # a year, last on 30 October) nor the town's green waste (last on 15-17 December). As for
      # Ukmergės r., a late file of the town or of the elderships doesn't fire while the other's
      # newer file is read.
      # Ignalinos r.: mixed waste and food waste come half a year at a time, November to April
      # and May to October, packaging a year at a time. The files are made in the last days
      # before their periods (the November-April ones on 29 October 2026, the 2026 packaging
      # file on 22 December 2025), so a week's notice would fire every half year: 2 days, as for
      # Kretingos r., so the alert means a pickup the data doesn't have is 1-2 days away and
      # nothing newer has been read (mixed waste ends on 30 April 2027, packaging on 29 December 2026). Not
      # food waste (once a month, last on 14-16 April 2027, two weeks before the next half
      # year's file is usually posted) nor glass (twice a year, last on 29 October 2026).
      # Elektrėnų sav.: a page per kind and calendar year. Mixed waste ends on 1-17 December 2026
      # (Elektrėnai's individual houses last, every two weeks), packaging on 1-29 December; the
      # first mixed waste pickup after the data is due on 27 December, so this fires from 20
      # December until the 2027 pages are read; when the 2026 pages were
      # posted isn't known (they carry no date). Not glass: four times a year (last on 3
      # November to 28 December 2026, by route).
      # Širvintų r.: mixed waste comes for periods of their own (April-June and June-December
      # 2026, May-April before), each file posted around its period's start (made on 16 April
      # and 16 June 2026; the May-April files a week before May), so a week's notice would fire
      # every period: 2 days, as for Kretingos r. (its last pickup on 28 December 2026); expect
      # it to fire at the end of a period until the next file is posted, two weeks into its
      # months in 2026, and read (sirvintos.lt refuses the runners: the daily refresh of the
      # copy in pipeline/data takes it). Packaging and glass a year at a time (the 2026 file was
      # made on 18 December 2025), ending on 28 and 29 December 2026 (some route's glass in the
      # last week): a week's notice, so there is time to refresh the copy by hand if that fails.
      # Kupiškio r.: its mixed waste is calculated ahead from the page's rules, to the end of the
      # 13th month, so it never nears its last date and isn't watched: a page that can't be read
      # fails the build, and ScheduleDataStale fires instead. Packaging comes half a year at a
      # time (its last pickups on 30 June and 30 December). The files are posted around the
      # start of their half years (the January-June 2025 one made on 18 December 2024 and
      # uploaded in January, the July-December 2026 one made on 3 June and uploaded in July), so
      # a week's notice would fire every half year: 2 days, as for Kretingos r. Not glass (twice
      # a half year, last on 11-16 November 2026) nor the food waste of the town and four
      # villages (every second and fourth Wednesday, last on 23 December 2026, the next year's
      # file posted around New Year).
      # Švenčionių r.: only packaging, a year at a time (the 2026 file was uploaded in December
      # 2025), dates for nine elderships and the year's rules for Pabradės and Magūnų sen., the
      # last pickup on 28 December 2026 (Pabradė's fourth Monday), the next due on 6 January, so
      # this fires from 30 December
      # until next year's file is read (svencionys.lt refuses the runners: the daily refresh of
      # the copy in pipeline/data takes it; a week's notice leaves time to refresh it by hand if
      # that fails). Not mixed waste: its rules never end, and its dates run
      # to the end of a window about 13 months ahead that moves with every build (its last date
      # is never near; a build that fails shows as ScheduleDataStale). Not glass: four times a
      # year in the nine elderships (last on 7 December 2026), every other month for Pabradė
      # (last on 13 November).
      # Zarasų r.: packaging and glass a year at a time (the 2026 file was made on 29 December
      # 2025), ending on 18-30 December 2026 (every schedule has glass in December; the 2027
      # file is read since December 2026), so this fires a week before the first pickup after
      # the data if next year's file isn't read (from the copy in pipeline/data:
      # zarasai.lt refuses the runners; a week's notice leaves time to refresh it by hand if the
      # daily refresh fails). Not its food waste (Zarasai and Dusetos), a scan a year too, its
      # last pickup on 10-11 December: the 2026 scan went online on 2 March 2026 (approved on 23
      # February), so a week's notice could fire for months with nothing to do, and a posted scan
      # without its transcription is caught already (ScheduleDataNewWarnings in December, then
      # the build stops and ScheduleDataStale fires). Not its mixed waste: rules,
      # turned into dates 13 months ahead every day; a changed scan stops the build instead, and
      # ScheduleDataStale fires.
      # Kaišiadorių r.: SĮ Kaišiadorių paslaugos publishes a year at a time. Mixed waste runs
      # all year (the 2026 data has dates in every month) and ends on 31 December 2026, so this
      # fires from 25 December until next year's mixed waste is read. Food waste is collected all
      # year too, from the operator's PDF a few months at a time (to 18 February 2027), so it is
      # watched the same way: this fires from 3 March 2027 (a week before the next pickup after
      # the PDF's) until the next PDF is read. Not
      # packaging and glass (2026: April to December) nor green waste (December only): their gap
      # over winter is normal.
      # Vilniaus r.: both companies publish a quarter at a time (Nemenčinė's mixed waste a half
      # year), in the last days before it: the files for January 2027 came on 28 and 29 December
      # 2026. So 2 days' notice. Not glass, collected every month or two.
      # [45m] keeps it firing through two failed fetches in a row.
      # Not while the source hasn't posted the next period (siuksliaveze_data_not_posted, there
      # in the last 36 hours: the build read its page and found nothing that could be it), until
      # the first missing pickup is 28 days overdue: then it is time to look for the schedule by
      # hand, also for a waste type of such a source that isn't watched otherwise (glass).
      # Without that series it fires as it always did.
      - alert: ScheduleDataRunsOut
        expr: |-
          (
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source=~"mazeikiai|telsiai|plunge"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source=~"klaipedos|jurbarkas|siauliai|rietavas",kind=~"household|packaging"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="alytus",kind="household"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="radviliskis",kind=~"household|packaging"}[45m]) - time() < 2 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="silale"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="taurage",kind=~"household|packaging|food"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="pagegiai",kind=~"household|packaging|glass"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source=~"pasvalys|rokiskis|birzai|panevezio-r",kind=~"household|packaging|glass"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source=~"marijampole|vilkaviskis|kalvarija|kazluruda|sakiai",kind=~"household|packaging|food"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="raseiniai",kind=~"household|packaging|glass"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="jonava",kind=~"household|packaging"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="kretinga",kind=~"household|packaging|food"}[45m]) - time() < 2 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source=~"silute|trakai|salcininkai"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="kedainiai",kind=~"household|packaging"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="moletai",kind=~"household|packaging"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="skuodas",kind=~"household|packaging"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="ukmerge",kind=~"household|packaging"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="anyksciai",kind=~"household|packaging|glass"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="utena",kind=~"household|packaging"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="ignalina",kind=~"household|packaging"}[45m]) - time() < 2 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="elektrenai",kind=~"household|packaging"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="sirvintos",kind="household"}[45m]) - time() < 2 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="sirvintos",kind=~"packaging|glass"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="kupiskis",kind="packaging"}[45m]) - time() < 2 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="svencionys",kind="packaging"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="zarasai",kind=~"packaging|glass"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source="kaisiadorys",kind=~"household|food"}[45m]) - time() < 7 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data",source=~"nemencine|nemezio",kind=~"household|packaging"}[45m]) - time() < 2 * 86400
              or
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data"}[45m]) - time() < -28 * 86400
              and on (source, kind)
            last_over_time(siuksliaveze_data_not_posted{job="siuksliaveze-data"}[36h])
          )
            unless on (source, kind)
          (
            last_over_time(siuksliaveze_data_not_posted{job="siuksliaveze-data"}[36h])
              and on (source, kind)
            last_over_time(siuksliaveze_data_next_due_timestamp_seconds{job="siuksliaveze-data"}[45m]) - time() > -28 * 86400
          )
        for: 1h
        labels: { severity: warning }
        annotations:
          summary: >-
            {{ $labels.source }}: the next {{ $labels.kind }} pickup, {{ if lt $value -2419200.0 -}}
            over 4 weeks overdue, isn't published; look for the schedule by hand
            {{- else -}} due within a week, isn't published{{ end }}
      # A source the site should have is missing from metrics.txt while the file itself is
      # fetched: ScheduleDataStale can't fire for a series that no longer exists. Its build
      # failed and there was nothing to keep, or the file was cut short.
      # siuksliaveze_data_expected is 1 for every source of pipeline/expected-sources.json. A PR
      # that adds or removes a provider changes the list in the same change (its live check
      # fails until it does), so a source removed on purpose loses both series in the same
      # publish and a new one gains both: neither fires. A source that goes missing fires until
      # it is back or a PR removes it from the list.
      # First part: listed, unless in the file now, while the file is fetched. [45m] is three
      # scrapes: the guard needs one good fetch in it (max_over_time; last_over_time(up) reads a
      # failed fetch's 0 and would resolve the alert), and the listed and present sides read the
      # same scrapes, so two failed fetches in a row empty them together and it keeps firing.
      # Second part: a source listed in as many fetches of the last 2h30m as any source and in
      # the file in none of them. It needs no guard, so a source missing that long keeps firing
      # through a fetch outage until ScheduleDataNotScraped has fired (at the 9th failed fetch in
      # a row); with no fetch in the window it is empty, and NotScraped's alert is the one left.
      # Until metrics.txt has the list (no expected series in the last 2h30m), the first part
      # falls back to the sources seen in the last 3 days, which clears 3 days after a source's
      # last sample, fixed or not. Every part gives just `source`, so an alert that is firing
      # when the list first appears keeps firing.
      - alert: ScheduleDataSourceMissing
        expr: |-
          (
            group by (source) (last_over_time(siuksliaveze_data_expected{job="siuksliaveze-data"}[45m]))
              or
            (
              group by (source) (last_over_time(siuksliaveze_data_generated_timestamp_seconds{job="siuksliaveze-data"}[3d]))
                unless on ()
              count(last_over_time(siuksliaveze_data_expected{job="siuksliaveze-data"}[2h30m]))
            )
          )
            unless on (source)
          group by (source) (last_over_time(siuksliaveze_data_generated_timestamp_seconds{job="siuksliaveze-data"}[45m]))
            and on ()
          (max_over_time(up{job="siuksliaveze-data"}[45m]) == 1)
            or
          (
            group by (source) (
              sum by (source) (count_over_time(siuksliaveze_data_expected{job="siuksliaveze-data"}[2h30m]))
                >= scalar(max(sum by (source) (count_over_time(siuksliaveze_data_expected{job="siuksliaveze-data"}[2h30m]))))
            )
              unless on (source)
            group by (source) (last_over_time(siuksliaveze_data_generated_timestamp_seconds{job="siuksliaveze-data"}[2h30m]))
          )
        for: 30m
        labels: { severity: warning }
        annotations:
          summary: "{{ $labels.source }} is missing from metrics.txt"
          description: "Its build or the publish step broke. It stays until the source is back or a PR removes it from pipeline/expected-sources.json."
      # The builds read the Address Register's snapshots in pipeline/data (its sites refuse
      # GitHub's runners), and a CronJob in the maintainer's cluster refreshes them weekly. 10
      # days old (a missed weekly run and three days), newly registered addresses aren't found
      # until a refresh lands; it stays until a newer snapshot is published. The metric is the
      # start of the snapshot's day (UTC): 6 hours more make it fire at 06:30 UTC, not at night. [2h30m], as
      # for ScheduleDataNotPublished: it keeps firing through a fetch outage until
      # ScheduleDataNotScraped has fired.
      - alert: ScheduleDataRegisterOld
        expr: time() - last_over_time(siuksliaveze_register_snapshot_timestamp_seconds{job="siuksliaveze-data"}[2h30m]) > (10 * 24 + 6) * 3600
        for: 30m
        labels: { severity: warning }
        annotations:
          summary: "The Address Register snapshots are {{ $value | humanizeDuration }} old"
          description: "The weekly refresh hasn't landed: check the address-register job, or refresh them by hand (CONTRIBUTING.md)."
      # absent_over_time: also fires when the scrape job itself is gone.
      - alert: ScheduleDataNotScraped
        expr: |-
          last_over_time(up{job="siuksliaveze-data"}[30m]) == 0
            or absent_over_time(up{job="siuksliaveze-data"}[30m])
        for: 2h
        labels: { severity: warning }
        annotations:
          summary: "metrics.txt can't be fetched from GitHub Pages"
```

CI checks these examples with promtool whenever this file, the code that writes `metrics.txt`
or the tests change. They must parse, use only metrics the data job writes, and pass the
scenarios in [`monitoring.test.yml`](monitoring.test.yml) with the 15-minute scrape above:
stale data, a failing fetch, a schedule running out, fewer places, new warnings, a vanished
source (with and without the list of expected sources), a source removed or added on purpose
and healthy data. Run the same locally with
`uv run --project pipeline sh docs/monitoring-check.sh` from the repository's root (needs
promtool and uv).

## Grafana without Prometheus

Add the [Infinity](https://grafana.com/grafana/plugins/yesoreyeram-infinity-datasource/) data
source, query `status.json` (type JSON, URL above) and alert when `checkedAt` is older than
30 hours (the job didn't publish), and when `sources.nemencine.generatedAt`,
`sources.nemezio.generatedAt`, `sources.kauno.generatedAt`,
`sources.kauno-ekonovus.generatedAt`,
`sources.mazeikiai.generatedAt`,
`sources.telsiai.generatedAt`, `sources.plunge.generatedAt`, `sources.rietavas.generatedAt`,
`sources.klaipedos.generatedAt`, `sources.jurbarkas.generatedAt`,
`sources.taurage.generatedAt`, `sources.silale.generatedAt`, `sources.pagegiai.generatedAt`,
`sources.siauliai.generatedAt`, `sources.radviliskis.generatedAt`,
`sources.alytus.generatedAt`, `sources.pasvalys.generatedAt`, `sources.rokiskis.generatedAt`,
`sources.birzai.generatedAt`, `sources.panevezio-r.generatedAt`,
`sources.marijampole.generatedAt`, `sources.vilkaviskis.generatedAt`,
`sources.kalvarija.generatedAt`, `sources.kazluruda.generatedAt`,
`sources.sakiai.generatedAt`, `sources.raseiniai.generatedAt`, `sources.jonava.generatedAt`,
`sources.kretinga.generatedAt`, `sources.silute.generatedAt`, `sources.trakai.generatedAt`,
`sources.salcininkai.generatedAt`, `sources.kedainiai.generatedAt`,
`sources.moletai.generatedAt`, `sources.skuodas.generatedAt`,
`sources.ukmerge.generatedAt`, `sources.anyksciai.generatedAt`,
`sources.utena.generatedAt`, `sources.ignalina.generatedAt`,
`sources.elektrenai.generatedAt`, `sources.sirvintos.generatedAt`,
`sources.kupiskis.generatedAt`, `sources.svencionys.generatedAt`,
`sources.zarasai.generatedAt` or `sources.kaisiadorys.generatedAt` is older than 30 hours and more than 2 hours older than
`checkedAt` (that source's build fails), or missing (`notBuilt` lists the sources of
`pipeline/expected-sources.json` the run didn't publish). Without the second condition, a job
that doesn't publish raises an alert for every source.
