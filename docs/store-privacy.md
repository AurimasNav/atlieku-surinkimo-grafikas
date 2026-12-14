# App store privacy answers

What to enter in Google Play Console (and App Store Connect, once iOS is published). This is based on the app as it is
today: **if you add analytics, crash reporting, push notifications, EAS Update or any other
service that sends data off the device, update these answers and [PRIVACY.md](../PRIVACY.md) in
the same pull request.** The web version of the policy is generated from PRIVACY.md.

Privacy policy URL for both stores:
`https://aurimasnav.github.io/atlieku-surinkimo-grafikas/privacy/`
(published by the `Schedule data` workflow from `site/`).

## Apple App Store Connect (not published yet)

Only needed once the app is released on iOS; see [releasing.md](releasing.md#adding-ios-later).

| Question | Answer |
|---|---|
| App Privacy → Do you or your third-party partners collect data from this app? | **No, we do not collect data from this app.** The label shows "Data Not Collected". |
| Privacy Policy URL | the URL above |
| Tracking (App Tracking Transparency) | Not used. `NSPrivacyTracking` is `false`. |
| Privacy manifest | Set in `app/app.json` → `ios.privacyManifests`: no collected data types; `UserDefaults` declared with reason `CA92.1` (app's own settings). Expo packages ship their own manifests. If Apple emails about a missing "required reason" API after an upload, add it there. |
| Export compliance | Uses only standard HTTPS, which is exempt. `ITSAppUsesNonExemptEncryption` is `false` (set via `ios.config.usesNonExemptEncryption`), so Apple won't ask on each build. |
| Third-party content | The app shows public schedule data published by UAB „Nemenčinės komunalininkas“, UAB „Nemėžio komunalininkas“, UAB „Kauno švara“, UAB „Telšių regiono atliekų tvarkymo centras“, VšĮ „Gargždų švara“, UAB „Tauragės regiono atliekų tvarkymo centras“, UAB „Šiaulių regiono atliekų tvarkymo centras“, UAB „Alytaus regiono atliekų tvarkymo centras“, UAB „Panevėžio regiono atliekų tvarkymo centras“, UAB „Marijampolės apskrities atliekų tvarkymo centras“, UAB „Raseinių komunalinės paslaugos“, UAB „Jonavos paslaugos“, SĮ „Kretingos komunalininkas“, UAB „Ecoservice“, Šilutės rajono savivaldybė, Kėdainių rajono savivaldybės administracija, UAB „Molėtų švara“, Skuodo rajono savivaldybė, Ukmergės rajono savivaldybė (the schedules of UAB „Ukmergės autobusų parkas“), UAB „Anykščių komunalinis ūkis“, UAB „Utenos komunalininkas“, UAB „Elektrėnų komunalinis ūkis“, SĮ „Kompata“, Širvintų rajono savivaldybė, UAB „Kupiškio komunalininkas“, Švenčionių rajono savivaldybė, Zarasų rajono savivaldybė, SĮ „Kaišiadorių paslaugos“ and UAB „Ekonovus“ (glass and packaging in Kaunas district, read from its Power BI report by the daily data job), with attribution and a link to the source. |
| Age rating | Answer "None" to every content question; the result is 4+. |

**Location:** the optional "Use my current location" reads the position once, while the app is
open, and matches it against a downloaded address list on the device. The position is never
transmitted or stored, so it is not "collected" in Apple's or Google's sense. The permission
text (`locationWhenInUsePermission` in `app/app.json`) says this. No background location.

**Feedback and crash reports:** the app only opens a prefilled GitHub issue form in the browser;
the user decides whether to submit it. Nothing is transmitted by the app, so this isn't data
collection by the app either. Crash details are stored on the device until reported or dismissed.

**Why "Data Not Collected" is correct:** Apple counts data as collected when it is sent off the
device and stored longer than needed to serve the request. The app downloads public files from
GitHub Pages (the schedules, `regions.json`, the list of region folders, and the address lists);
the requests carry no user data, and the IP address that reaches GitHub Pages is not stored
by us or linked to the user. For an address in Kaunas district the app downloads
the address list of the user's eldership (seniūnija), so the file name shows GitHub Pages which
eldership is asked for; we don't receive or store that either, and PRIVACY.md says so. UAB
„Ekonovus“' glass and packaging schedules for Kaunas district are in those files too: the daily
data job reads them from its Power BI report on GitHub's servers, and the app never contacts it.

## Google Play Console

**App content → Data safety**

| Question | Answer |
|---|---|
| Does your app collect or share any of the required user data types? | **No** |
| Result shown on the store | "No data collected", "No data shared with third parties" |

**App content → other declarations**

| Section | Answer |
|---|---|
| Privacy policy | the URL above |
| Ads | No, the app does not contain ads |
| App access | All functionality is available without special access (no login) |
| Target audience | **18 and over** recommended. Including under-13s brings the Families policy requirements, which add work and no benefit for this app. |
| Content rating | Utility / productivity questionnaire; answer "No" to everything → rated for everyone |
| Government apps | **Not** a government app. The store listing must not suggest it is official. Keep the disclaimer below at the top of the description, and a link to every source after its name. |
| Account deletion | Not applicable, the app has no accounts |
| Exact alarm permission | `SCHEDULE_EXACT_ALARM` only: the user allows it in the phone's settings ("Alarms & reminders"; Android 14+ denies it to new installs), and without it the reminders stay inexact alarms. Google Play's [exact alarm policy](https://support.google.com/googleplay/android-developer/answer/13986130) restricts `USE_EXACT_ALARM` to alarm, timer and calendar apps and names a Play Console declaration only for it; it points other apps to `SCHEDULE_EXACT_ALARM`, which the user grants. Don't add `USE_EXACT_ALARM`. If Play Console ever asks for a declaration for this permission, no store change (listing included) can be published until a release declares it or drops the permission ([Declare permissions](https://support.google.com/googleplay/android-developer/answer/9214102)). |
| Location permissions | Foreground only (`ACCESS_FINE_LOCATION`/`ACCESS_COARSE_LOCATION`), used once to find the user's address on the device. Background location is blocked, so no location declaration form is needed. Data safety stays "No data collected": the location is processed only on the device. |

## Store listing disclaimer

Put this at the **top** of the description in both stores (and in the other languages you list).
Google Play rejected the first production release (December 2026) under its Misleading Claims
policy: an app that shows information of government bodies (here, the municipalities and their
waste centres) must say in an easy-to-see place that it doesn't represent a government entity,
and link to the original source of the information. So the description lists every publisher
with a link to its website (`Telšių RATC: https://tratc.lt`), and the Address Register with
`https://www.registrucentras.lt/aduomenys/`. The disclaimer refers to them instead of listing
every company again:

> Unofficial app made by volunteers: it doesn't represent any government body or municipality
> and isn't affiliated with the companies and organisations named here or with the companies
> that collect the waste. Dates come from the schedules they publish (links below) and may
> contain mistakes; always check the official schedule if in doubt. Provided free of charge,
> without any warranty.

> Neoficiali savanorių sukurta programėlė: ji neatstovauja jokiai valstybės ar savivaldybės
> institucijai ir nėra susijusi su čia minimomis įmonėmis ir įstaigomis ar su atliekas
> išvežančiomis įmonėmis. Datos paimtos iš jų skelbiamų grafikų (nuorodos žemiau) ir gali turėti
> klaidų; kilus abejonių, pasitikrinkite oficialų grafiką. Teikiama nemokamai, be jokių
> garantijų.

ų grafiką. Teikiama nemokamai, be jokių
> garantijų.

In the app, the disclaimer in settings names every company (`COMPANIES` in
`app/src/lib/config.ts`).

## Before the first submission

- [x] Pick the final app name and replace the Expo placeholder icon and splash
      (`app/assets/`), see [TRADEMARKS.md](../TRADEMARKS.md).
- [x] Confirm the bundle ID / package (`io.github.aurimasnav.siuksliaveze` in `app/app.json`).
      **It can't be changed after the first upload.**
- [x] GitHub Pages is enabled (Settings → Pages → Source: GitHub Actions) and the privacy URL
      loads.
- [x] Google Play developer account ($25 once). Apple Developer Program ($99/year) only when
      adding iOS.
