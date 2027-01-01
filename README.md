# Šiukšliavežė

Android app that reminds you when waste is collected at your address, based on the
schedules the waste companies publish. It covers 51 municipalities: all 43 districts and
Birštonas, Druskininkai, Elektrėnai, Kalvarija, Kazlų Rūda, Marijampolė, Pagėgiai and Rietavas
municipalities. By publisher:

- **Vilnius district**: mixed waste, packaging and glass, from the schedule files of
  [UAB "Nemenčinės komunalininkas"](https://www.nemenkom.lt/buitiniu-ir-pakuociu-atlieku-surinkimo-grafikas/)
  and [UAB "Nemėžio komunalininkas"](https://www.nkom.lt/kita.html), each serving its own
  elderships.
- **Kaunas district**: mixed waste, and food and green waste, from the open-data file of
  [UAB "Kauno švara"](https://grafikai.svara.lt/). Glass and packaging there are collected by
  UAB "Ekonovus": they are read from the Power BI report on
  [its schedules page](https://www.ekonovus.lt/aptarnavimo-grafikai/) and added to the addresses
  of Kauno švara's file (about 94% of them). For an address the report doesn't cover, the app
  links that page, and you can set your own glass and packaging schedule.
- **Kaišiadorys district**: mixed waste, packaging and glass, green waste in some places, and food
  waste where it is collected separately (Kaišiadorys, Žiežmariai, Rumšiškės, Gudiena,
  Pravieniškės, Aviliai and Stasiūnai, since November 2026), from the schedules page of the
  municipal company that collects the waste,
  [SĮ "Kaišiadorių paslaugos"](https://www.kaisiadoriupaslaugos.lt/kaisiadoriu-atlieku-isvezimo-grafikai/),
  which took over from UAB "Švara ID" on 16 November 2026. Glass and packaging are collected by
  UAB "Ekonovus", and the page has their schedules too. Food waste is read from a PDF on that
  page, the rest from the data the page shows. Before that the district came from Kauno švara's
  file; the app moves addresses saved from it to their village, or street of Kaišiadorys.
- **Mažeikiai, Telšiai and Plungė districts and Rietavas municipality**: mixed waste, packaging
  and glass, and food waste in Mažeikiai, Telšiai, Plungė and a few villages, from the
  spreadsheets of the regional waste centre,
  [UAB "Telšių regiono atliekų tvarkymo centras"](https://tratc.lt/atlieku-surinkimo-grafikai/).
  In Mažeikiai district the waste is collected by UAB "Ecoservice" and UAB "Virginijus ir Ko".
- **Klaipėda district**: mixed waste, packaging, glass and green waste, from the spreadsheet of
  the municipality's waste administrator,
  [VšĮ "Gargždų švara"](https://www.gargzdusvara.eu/komunaliniu-atlieku-tvarkymo-grafikai/).
  The waste is collected by UAB "Ekonovus".
- **Jurbarkas, Tauragė and Šilalė districts and Pagėgiai municipality**: mixed waste, packaging
  and glass, green waste in some towns and villages, and food waste in and around Tauragė, from
  the PDFs of the regional waste centre,
  [UAB "Tauragės regiono atliekų tvarkymo centras"](https://www.uabtratc.lt/atlieku-surinkimo-grafikai/).
  Mixed and green waste are collected by UAB "Ecoservice", packaging and glass by UAB "Jurbarko
  komunalininkas" in Jurbarkas district and UAB "Dunokai" in Tauragė and Šilalė districts.
- **Šiauliai, Akmenė, Joniškis, Kelmė, Pakruojis and Radviliškis districts**: mixed waste,
  packaging and glass, green waste in some places and food waste in Joniškis and Žagarė, from the
  PDFs of the regional waste centre,
  [UAB "Šiaulių regiono atliekų tvarkymo centras"](https://www.sratc.lt/kalendoriaus-grafikai/).
  The files of Šiauliai and Pakruojis districts name the collectors, UAB "Kuršėnų komunalinis
  ūkis" and UAB "Pakruojo komunalinis ūkis". In Radviliškis district mixed waste is collected by
  UAB "Svarinta" and packaging and glass by UAB "Ecoservice".
- **Alytus, Prienai, Lazdijai and Varėna districts and Druskininkai and Birštonas
  municipalities**: mixed waste, packaging and glass, and food waste in towns and some villages,
  for private houses, from the PDFs of the regional waste centre,
  [UAB "Alytaus regiono atliekų tvarkymo centras"](https://www.aratc.lt/atlieku-surinkimo-grafikai/),
  which publishes the schedules of every company that empties the containers.
- **Biržai, Pasvalys, Rokiškis and Panevėžys districts**: mixed waste, packaging and glass, and
  food waste in parts of Biržai, Pasvalys and Rokiškis and a few villages (Dembava and Pažagieniai
  in Panevėžys district), for private houses,
  from the spreadsheets and documents of the regional waste centre,
  [UAB "Panevėžio regiono atliekų tvarkymo centras"](https://www.pratc.lt/atlieku-isvezimas-atlieku-isvezimas/).
  Panevėžys district's mixed waste comes from a Word document whose routes name 248 of its 737
  settlements. The document gives the phone number of UAB "Švaros komanda" for questions.
- **Marijampolė, Kalvarija and Kazlų Rūda municipalities and Vilkaviškis and Šakiai
  districts**: mixed waste, packaging and glass, and food waste in the towns and a few villages,
  for private houses, from the PDFs of the regional waste centre,
  [UAB "Marijampolės apskrities atliekų tvarkymo centras"](https://maatc.lt/atlieku-isvezimo-grafikai/).
  Mixed waste is collected by UAB "Ecoservice", packaging and glass by UAB "Ecoservice" and, in
  Šakiai district, UAB "Ekonovus", which also collects the food waste.
- **Raseiniai district**: mixed waste, packaging and glass, and green waste in the towns and some
  villages, for private houses, from the PDFs of the company that collects it,
  [UAB "Raseinių komunalinės paslaugos"](https://www.rkp.lt/atlieku-tvarkymas/).
- **Jonava district**: mixed waste, packaging and glass, for private houses, from the PDFs of the
  company that collects it,
  [UAB "Jonavos paslaugos"](https://www.jonavospaslaugos.lt/straipsniai/atlieku-tvarkymo-grafikas-jonavos-rajono-seniuniju-gyventojams).
  The file for Jonava names no streets, so every street of the town gets the private houses'
  schedules, apartment buildings' too, whose shared containers have a schedule the app doesn't
  read.
- **Kretinga district**: mixed waste, packaging and glass, and food and green waste in Kretinga,
  from the PDFs of the municipal company that collects it,
  [SĮ "Kretingos komunalininkas"](https://www.kretkom.lt/atlieku-isvezimo-grafikai/).
- **Šilutė, Trakai and Šalčininkai districts**: mixed waste, packaging and glass, for private
  houses, collected by UAB "Ecoservice", from its pages for
  [Trakai](https://ecoservice.lt/trakugrafikai/) and
  [Šalčininkai](https://ecoservice.lt/salcininkugrafikai/) districts and, for Šilutė district,
  from the PDF on
  [the municipality's page](https://www.silute.lt/veiklos-sritys/aplinkosauga-ir-atlieku-tvarkymas/atlieku-tvarkymas/10160).
- **Kėdainiai district**: mixed waste, packaging and glass, for private houses, from the schedules
  [Kėdainių rajono savivaldybės administracija](https://www.kedainiai.lt/gyventojui/atlieku-tvarkymas/atlieku-isvezimo-grafikai/1538)
  publishes for each eldership. The waste is collected by UAB "Ekonovus".
- **Molėtai district**: mixed waste, packaging and glass, and green waste in Molėtai, from the
  PDFs of the company that collects it,
  [UAB "Molėtų švara"](https://www.moletusvara.lt/atlieku-surinkimo-grafikai/).
- **Skuodas district**: mixed waste, packaging and glass, for private houses, from the spreadsheets
  of [Skuodo rajono savivaldybė](https://skuodas.lt/aktuali-informacija/atlieku-tvarkymas/).
  They give the phone number of UAB "Ekonovus", which collects the waste.
- **Ukmergė district**: mixed waste, packaging and glass, from the PDFs of the company that
  collects it, UAB "Ukmergės autobusų parkas", on
  [the municipality's page](https://www.ukmerge.lt/misrios-komunalines-atliekos/). The shared
  containers of apartment buildings in Ukmergė have no schedule there.
- **Anykščiai district**: mixed waste, packaging and glass, and green waste in Anykščiai, from the
  PDFs of the municipal company that collects it,
  [UAB "Anykščių komunalinis ūkis"](https://anykom.lt/paslaugos/komunaliniu-atlieku-tvarkymas/).
- **Utena district**: mixed waste, packaging and glass, and green waste in Utena, for private
  houses, from the PDFs of the company that collects it,
  [UAB "Utenos komunalininkas"](https://www.utenoskom.lt/paslaugos/atlieku-tvarkymas).
- **Elektrėnai municipality**: mixed waste, packaging and glass, for the households that sort
  their waste, from the web pages of the company that collects it,
  [UAB "Elektrėnų komunalinis ūkis"](https://www.eku.lt/atlieku-ir-teritoriju-tvarkymas/atlieku-isvezimo-grafikai/569).
  The pages name no streets of Elektrėnai and Vievis, so every street of both towns gets the
  private houses' schedules, apartment buildings' too, whose shared containers have none here.
- **Ignalina district**: mixed waste, packaging and glass, and food waste in Ignalina, Dūkštas and
  a few villages, from the PDFs of the municipal company that collects it,
  [SĮ "Kompata"](https://www.kompata.lt/grafikai/puslapis/).
- **Širvintos district**: mixed waste, packaging and glass, for private houses, from the PDFs
  [Širvintų rajono savivaldybė](https://www.sirvintos.lt/lt/atlieku-tvarkymas/misriu-komunaliniu-atlieku-surinkimo-grafikas-is-sirvintu-rajono-gyventoju/2998)
  publishes. The waste is collected by UAB "Ecoservice".
- **Kupiškis district**: mixed waste, packaging and glass, and food waste in Kupiškis and four
  villages, from the page and PDFs of the company that collects it,
  [UAB "Kupiškio komunalininkas"](http://www.kupkom.lt/atlieku-isvezimas/). Mixed waste is
  published as rules ("the first Wednesday of the month"), which become dates about a year ahead.
  The page names no streets of Kupiškis, so every street of the town gets the private houses'
  schedules, apartment buildings' too.
- **Švenčionys district**: mixed waste, packaging and glass, from the PDFs of
  [Švenčionių rajono savivaldybė](https://svencionys.lt/aplinkosauga/komunaliniu-atlieku-isvezimo-grafikai/).
  Mixed waste is published as rules (weekdays of given weeks of the month), which become dates
  about a year ahead.
- **Zarasai district**: mixed waste, packaging and glass, for private houses, and food waste in
  Zarasai and Dusetos, from the schedules
  [Zarasų rajono savivaldybė](https://www.zarasai.lt/veiklos-sritys/aplinkos-apsauga/atlieku-tvarkymas/269)
  publishes. Its mixed and food waste schedules are scans, typed in by hand and used only while
  the published scan stays the same. Mixed and food waste are collected by UAB "Zarasų būstas",
  packaging and glass by UAB "Zarasų komunalininkas".

The cities of Vilnius, Kaunas, Klaipėda, Šiauliai, Panevėžys and Alytus aren't covered.

Available in Lithuanian, English, Russian and Polish.

> Work in progress. The code also supports iOS, but the app isn't published on the App Store
> yet (Apple charges $99/year).

## How it works

- A daily GitHub Action downloads the official schedule files (Excel and PDF), converts them
  to `schedule.json`, validates the result and publishes it to GitHub Pages.
- The same job matches every schedule row to official settlements and streets from the
  Lithuanian Address Register, so users pick their place once and get all three schedules.
- The app downloads that file, you pick your area once, and your phone schedules the reminders
  itself as local notifications. There is no backend server and no account.
- Nothing about you leaves your phone. See the [privacy policy](PRIVACY.md).

| Folder | Contents |
|---|---|
| [`app/`](app) | Expo / React Native app (TypeScript, Expo Router, i18next) |
| [`pipeline/`](pipeline) | Python scraper and parsers that produce `schedule.json` |
| [`site/`](site) | Static GitHub Pages site (data, privacy policy) |
| [`docs/`](docs) | [Release process](docs/releasing.md), app store privacy answers, [monitoring the data](docs/monitoring.md) |
| [`fastlane/`](fastlane) | Google Play store listing: texts and graphics in every language |

## AI-assisted development

This project is developed with the help of AI coding assistants. Code, data processing and
documentation are written with AI assistance and reviewed and tested by the maintainer before
release. This note covers the whole project, so individual commits and pull requests don't
repeat it.

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for setup,
translations and how to fix the parser when the schedule format changes.

## License

The source code is licensed under the [Apache License 2.0](LICENSE). You may use, modify
and redistribute it, including commercially.

The project name, logo and app icon are **not** covered by that license. If you publish
your own build, rename and rebrand it. See [TRADEMARKS.md](TRADEMARKS.md).

## Disclaimer

This is an unofficial project, not affiliated with or endorsed by any of the companies and
organisations named above, or by the other companies that collect the waste. The
schedule data belongs to its publishers. Settlement and street names
come from the Address Register (Adresų registras) of VĮ Registrų centras, published as open
data at [get.data.gov.lt](https://get.data.gov.lt/datasets/gov/rc/ar/:ns). Dates are converted
automatically and may contain mistakes; always check the official schedule if in doubt.

The app and its source code are provided free of charge, **"as is", without warranty of any
kind**, and the authors are not liable for missed or wrong reminders or any consequences of
relying on them (see Sections 7 and 8 of the [license](LICENSE)).
