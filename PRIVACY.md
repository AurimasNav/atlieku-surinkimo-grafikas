# Privacy Policy

**Effective date:** 1 January 2027

This policy covers the "Šiukšliavežė" mobile app (the "app"), an open
source project published at <https://github.com/AurimasNav/atlieku-surinkimo-grafikas>.
The published version of this policy is at
<https://aurimasnav.github.io/atlieku-surinkimo-grafikas/privacy/>.

Lietuviškai – žemiau. Translations of this policy are provided for convenience; if they differ,
the English version applies.

## Summary

**The app does not collect, store, sell or share any personal data.** There are no accounts,
no analytics, no advertising, no tracking and no crash reporting. We, the developers, receive
no information about you or how you use the app.

## Data that stays on your phone

To work, the app saves the following **only on your device**:

- the areas you selected for each waste type,
- your reminder settings and language,
- a copy of the downloaded collection schedule,
- when you last opened the app or pressed a reminder's button, to remind you before Android
  pauses an app that isn't used.

This data never leaves your phone, except in a calendar you share yourself (see below) and as
part of device backups you enable yourself
(for example iCloud or Google backup), which are governed by Apple's or Google's terms. It is
deleted when you uninstall the app or clear its data.

## Finding your address with GPS (optional)

If you tap "Use my current location", the app asks for permission to read your position
**once**. It then downloads the public lists of addresses (`addresses.json`, the
`addresses.json` of each region folder, `mazeikiu-r/`, `klaipedos-r/`, `jurbarko-r/`, `sratc/`,
`alytaus-ratc/` and any other listed in `regions.json`, and `kauno-r/points.json`, the same
files for every user) and finds the
nearest address **on your phone**. Your position is never sent
anywhere and is not stored; only the place you confirm is saved, as when you search by name.
You can refuse the permission and search for your place instead.

## Sharing the calendar (optional)

If you tap "Share" under "Share the calendar", the app makes a calendar file **on your phone** and
opens the phone's share menu. The file has the pickup dates, the waste types, the reminder times
and the name of the place: the one you gave it, or its town or address. It goes only to the
person or app you pick there, whose own privacy policy applies. We don't receive it. An address
you look up only to share its calendar isn't saved.

## Reporting problems and ideas

The app never sends reports by itself. If you tap "Report a problem", "Wrong dates or address",
"Suggest an idea" or "Report this problem" after an error, it opens a form on GitHub in your
browser, prefilled with the app version, phone model and system version, the app language and,
depending on the form, your selected place, the schedule date or the technical error details.
You can edit or delete anything before submitting. Submitted issues are **public** and need a
GitHub account; GitHub's privacy statement applies.

If the app closes because of an error, the technical error details are kept on your phone so
the app can offer to report them the next time it opens. They are deleted when you report or
dismiss them.

## Reminders

Reminders are scheduled **locally** by your phone's operating system. The app does not use
push notifications, so no device token or identifier is sent anywhere.

## Network connections

The app connects to the internet only to download the public collection schedules
(`schedule.json`, the list of region folders `regions.json`, the `schedule.json` of the same
region folders and, when you choose a place, the list of places of Kaunas district,
`kauno-r/schedule.json`) and, if you use
GPS to find your address, the public
address lists from GitHub Pages, a hosting service operated by GitHub, Inc. Like any
website, GitHub's servers receive the technical information included in every internet request,
such as your IP address and the app's user agent, and may keep it in server logs for security
and operations. We have no access to those logs. See the
[GitHub General Privacy Statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).

The requests contain nothing about your address or settings, and every user downloads the same
files, with one exception. In Kaunas district the schedules are published per
address, so the app downloads the address list of the **eldership** (seniūnija, for example
`kauno-r/addresses/ringaudu.json`): when you choose your address or look one up to share its
calendar, and, for your places, each time the schedule is refreshed. GitHub's servers can
therefore see which eldership a request is for, together with the technical information above.
The town, street and house number are looked up on your phone and are never sent.

The glass and packaging schedules of UAB „Ekonovus“ in Kaunas district are in the same
`kauno-r/` files. The project's daily data job reads them from Ekonovus' Power BI report on
GitHub's servers; your phone never contacts Ekonovus or Power BI for them.

If you tap a link in the app (privacy policy, official schedule, the glass and packaging schedules
of UAB „Ekonovus“ in Kaunas district, source code), it opens in your browser,
and that website's own privacy policy applies.

## Permissions

| Permission | Why |
|---|---|
| Notifications | To show your pickup reminders. You can turn this off at any time in the phone's settings. |
| Internet | To download the public schedule. |
| Location (optional, only while using the app) | To find your address when you tap "Use my current location". Read once, used only on the phone. |
| Run at startup (Android) | To restore scheduled reminders after the phone restarts. |
| Alarms & reminders (Android, optional) | So reminders are set for the exact time you chose. Without it, the phone may deliver them late. You can turn it off at any time in the phone's settings. |

Apart from the optional one-time location lookup above, the app does not access your
location, contacts, photos, camera, microphone or any other personal information.

## Children

The app is not directed at children and collects no data from anyone.

## Your rights

Because we do not process your personal data, there is nothing for us to access, correct or
delete. All app data is on your device and under your control: uninstall the app or clear its
data to remove it.

## Changes

If this policy changes, the new version will be published at the address above with a new
effective date. Its full history is available in the project's Git repository.

## Contact

Questions about this policy: open an issue at
<https://github.com/AurimasNav/atlieku-surinkimo-grafikas/issues>.

---

# Privatumo politika

**Įsigalioja:** 2027 m. sausio 1 d.

Ši politika taikoma „Šiukšliavežė“ mobiliajai programėlei (toliau – programėlė). Tai
atvirojo kodo projektas, skelbiamas
<https://github.com/AurimasNav/atlieku-surinkimo-grafikas>.

## Santrauka

**Programėlė nerenka, nesaugo, neparduoda ir niekam neperduoda jokių asmens duomenų.** Nėra
paskyrų, analitikos, reklamos, sekimo ar klaidų ataskaitų siuntimo. Mes, kūrėjai, negauname
jokios informacijos apie jus ar apie tai, kaip naudojatės programėle.

## Duomenys, kurie lieka jūsų telefone

Kad veiktų, programėlė **tik jūsų įrenginyje** išsaugo:

- kiekvienai atliekų rūšiai pasirinktas vietoves,
- priminimų nustatymus ir kalbą,
- atsisiųsto išvežimo grafiko kopiją,
- kada paskutinį kartą atidarėte programėlę ar paspaudėte priminimo mygtuką, kad primintų prieš
  „Android“ pristabdant nenaudojamą programėlę.

Šie duomenys iš telefono neišeina, nebent su kalendoriumi, kuriuo pasidalijate patys (žr. žemiau),
arba į jūsų pačių įjungtas atsargines kopijas (pvz.,
„iCloud“ ar „Google“), kurioms taikomos „Apple“ ar „Google“ sąlygos. Ištrinus programėlę ar jos
duomenis, jie pašalinami.

## Adreso paieška pagal GPS (neprivaloma)

Paspaudus „Naudoti mano buvimo vietą“, programėlė paprašo leidimo **vieną kartą** nustatyti
jūsų buvimo vietą. Tada ji atsisiunčia viešus adresų sąrašus (`addresses.json`, kiekvieno
regiono aplanko – `mazeikiu-r/`, `klaipedos-r/`, `jurbarko-r/`, `sratc/`, `alytaus-ratc/` ir kitų
faile `regions.json` išvardytų – `addresses.json` ir `kauno-r/points.json`, visiems naudotojams
tuos pačius failus) ir artimiausią
adresą randa **jūsų telefone**. Jūsų buvimo vieta
niekur nesiunčiama ir nesaugoma; išsaugoma tik jūsų patvirtinta vietovė, kaip ir ieškant
pagal pavadinimą. Leidimo galite neduoti ir vietovę surasti paieškoje.

## Dalijimasis kalendoriumi (neprivaloma)

Lange „Dalytis kalendoriumi“ paspaudus „Dalytis“, programėlė **jūsų telefone** sukuria kalendoriaus
failą ir atidaro telefono dalijimosi meniu. Faile yra išvežimo datos, atliekų rūšys, priminimų
laikai ir vietovės pavadinimas: jūsų suteiktas arba gyvenvietė ar adresas. Failas patenka tik
ten pasirinktam žmogui ar programėlei, kuriai taikoma jos pačios privatumo politika. Mes jo
negauname. Adresas, kurio ieškote tik norėdami pasidalyti jo kalendoriumi, neišsaugomas.

## Pranešimai apie klaidas ir pasiūlymai

Programėlė pati jokių pranešimų nesiunčia. Paspaudus „Pranešti apie klaidą“, „Neteisingos datos
ar adresas“, „Pasiūlyti idėją“ arba klaidos atveju „Pranešti apie klaidą“, naršyklėje
atidaroma „GitHub“ forma, iš anksto užpildyta programėlės versija, telefono modeliu ir sistemos
versija, programėlės kalba ir, priklausomai nuo formos, jūsų pasirinkta vietove, grafiko data
arba techninėmis klaidos detalėmis. Prieš pateikdami viską galite pakeisti ar ištrinti.
Pateikti pranešimai yra **vieši**, jiems reikia „GitHub“ paskyros; taikomas „GitHub“ privatumo
pareiškimas.

Jei programėlė užsidaro dėl klaidos, techninės klaidos detalės išsaugomos jūsų telefone, kad
kitą kartą atidarius programėlę būtų pasiūlyta apie jas pranešti. Jos ištrinamos, kai
pranešate arba atsisakote.

## Priminimai

Priminimus suplanuoja **pati jūsų telefono operacinė sistema**. Programėlė nenaudoja „push“
pranešimų, todėl joks įrenginio identifikatorius niekur nesiunčiamas.

## Interneto ryšys

Programėlė jungiasi prie interneto tik tam, kad atsisiųstų viešus išvežimo grafikus
(`schedule.json`, regionų aplankų sąrašą `regions.json`, tų pačių regionų aplankų
`schedule.json` ir, kai renkatės vietovę, Kauno
rajono vietovių sąrašą `kauno-r/schedule.json`) ir, jei adresą ieškote pagal buvimo
vietą, viešus adresų sąrašus
iš „GitHub Pages“ – „GitHub, Inc.“ valdomos talpinimo paslaugos. Kaip ir bet
kuri svetainė, „GitHub“ serveriai gauna kiekvienoje interneto užklausoje esančią techninę
informaciją, pvz., jūsų IP adresą, ir gali ją saugoti serverio žurnaluose saugumo tikslais. Mes
prie šių žurnalų prieigos neturime. Žr.
[„GitHub“ privatumo pareiškimą](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).

Užklausose nėra jokios informacijos apie jūsų adresą ar nustatymus, ir visi naudotojai
atsisiunčia tuos pačius failus, išskyrus vieną atvejį. Kauno rajone grafikai
skelbiami kiekvienam adresui atskirai, todėl programėlė atsisiunčia to adreso **seniūnijos**
adresų sąrašą (pvz., `kauno-r/addresses/ringaudu.json`): kai pasirenkate savo adresą ar ieškote
adreso, kurio kalendoriumi norite pasidalyti, o jūsų vietovėms – ir kaskart atnaujinant grafiką.
Taigi „GitHub“ serveriai gali matyti, kurios seniūnijos failo prašoma, kartu su aukščiau minėta
technine informacija. Gyvenvietė, gatvė ir namo numeris surandami jūsų telefone ir niekur
nesiunčiami.

UAB „Ekonovus“ stiklo ir pakuočių grafikai Kauno rajone yra tuose pačiuose `kauno-r/` failuose.
Juos iš „Ekonovus“ „Power BI“ ataskaitos kasdien nuskaito projekto duomenų užduotis „GitHub“
serveriuose; jūsų telefonas dėl jų nesikreipia nei į „Ekonovus“, nei į „Power BI“.

Paspaudus nuorodą programėlėje (privatumo politika, oficialus grafikas, UAB „Ekonovus“ stiklo ir
pakuočių grafikai Kauno rajone, programos kodas), ji atidaroma naršyklėje, ir
taikoma tos svetainės privatumo politika.

## Leidimai

| Leidimas | Kam reikalingas |
|---|---|
| Pranešimai | Kad būtų rodomi išvežimo priminimai. Bet kada galite juos išjungti telefono nustatymuose. |
| Internetas | Kad būtų atsisiųstas viešas grafikas. |
| Buvimo vieta (neprivaloma, tik naudojant programėlę) | Kad paspaudus „Naudoti mano buvimo vietą“ būtų rastas jūsų adresas. Nustatoma vieną kartą, naudojama tik telefone. |
| Paleidimas įjungus telefoną („Android“) | Kad perkrovus telefoną būtų atkurti suplanuoti priminimai. |
| Signalai ir priminimai („Android“, neprivaloma) | Kad priminimai būtų nustatyti tiksliai jūsų pasirinktu laiku. Be šio leidimo priminimai gali vėluoti. Bet kada galite jį išjungti telefono nustatymuose. |

Išskyrus aukščiau aprašytą neprivalomą vienkartinę buvimo vietos paiešką, programėlė
nenaudoja jūsų buvimo vietos, kontaktų, nuotraukų, kameros, mikrofono ar kitos asmeninės
informacijos.

## Vaikai

Programėlė nėra skirta vaikams ir iš nieko nerenka jokių duomenų.

## Jūsų teisės

Kadangi jūsų asmens duomenų netvarkome, neturime ko pateikti, ištaisyti ar ištrinti. Visi
programėlės duomenys yra jūsų įrenginyje ir jūsų kontroliuojami: norėdami juos pašalinti,
ištrinkite programėlę arba jos duomenis.

## Pakeitimai

Pasikeitus šiai politikai, nauja versija bus paskelbta tuo pačiu adresu su nauja įsigaliojimo
data. Visa pakeitimų istorija matoma projekto „Git“ saugykloje.

## Kontaktai

Klausimus apie šią politiką galite užduoti
<https://github.com/AurimasNav/atlieku-surinkimo-grafikas/issues>.
