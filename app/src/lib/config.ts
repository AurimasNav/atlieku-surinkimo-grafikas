// Forks should point these at their own GitHub Pages site (see TRADEMARKS.md).
export const SITE_URL =
  process.env.EXPO_PUBLIC_SITE_URL ?? 'https://aurimasnav.github.io/atlieku-surinkimo-grafikas';

export const SCHEDULE_URL = `${SITE_URL}/schedule.json`;
/**
 * The region folders the site publishes (pipeline/src/schedule_pipeline/regions.py). The app
 * downloads those in the format of schedule.json next to REGION_URLS, so a new folder needs no
 * app update (lib/regions.ts).
 */
export const REGIONS_URL = `${SITE_URL}/regions.json`;
/** Only downloaded when the user asks to find their address by GPS. */
export const ADDRESSES_URL = `${SITE_URL}/addresses.json`;
/**
 * Kauno r.: schedule.json and addresses/<eldership>.json, with the schedules of UAB „Kauno švara“
 * and, for glass and packaging, of UAB „Ekonovus“. Until November 2026 it had Kaišiadorių r. too,
 * which has its own region now (lib/kaisiadorys.ts).
 */
export const KAUNO_URL = `${SITE_URL}/kauno-r`;
/** Only downloaded when the user asks to find their address by GPS. */
export const KAUNO_POINTS_URL = `${KAUNO_URL}/points.json`;
export const KAUNO_SOURCE_PAGE_URL = 'https://grafikai.svara.lt/';
/**
 * Kaišiadorių r. (SĮ „Kaišiadorių paslaugos“): its schedules page, for addresses saved from the
 * Kauno švara data before they move to its places. Its places link the page the data lists.
 */
export const KAISIADORYS_SOURCE_PAGE_URL = 'https://www.kaisiadoriupaslaugos.lt/kaisiadoriu-atlieku-isvezimo-grafikai/';
/**
 * Glass and packaging in Kauno r. are emptied by UAB „Ekonovus“. The Kauno r. file has its
 * schedules, read from the Power BI report on this page, for most addresses; the app links the
 * page for an address it has none of (resolve.ekonovusLinkKinds) and names it as the official
 * schedule of the glass and packaging it has. Ekonovus empties them in Kaišiadorių r. too, but
 * there SĮ „Kaišiadorių paslaugos“ publishes those schedules with its own, so they are in the data.
 */
export const EKONOVUS_SCHEDULES_URL = 'https://www.ekonovus.lt/aptarnavimo-grafikai/';
/**
 * Regions published as their own files in the format of schedule.json: <url>/schedule.json and,
 * for "use my location", <url>/addresses.json. Each file lists its companies (`providers`), with
 * their names and official schedule pages:
 * - mazeikiu-r: Mažeikių r., Telšių r., Plungės r. and Rietavo sav., from the files of the regional
 *   waste centre of Telšiai county (UAB „Telšių regiono atliekų tvarkymo centras“), a provider per
 *   municipality;
 * - klaipedos-r: Klaipėdos r., from the spreadsheet of VšĮ „Gargždų švara“;
 * - jurbarko-r: Jurbarko r., Tauragės r., Šilalės r. and Pagėgių sav., from the PDFs of the
 *   regional waste centre of Tauragė county (UAB „Tauragės regiono atliekų tvarkymo centras“), a
 *   provider per municipality;
 * - sratc: Šiaulių r., Akmenės r., Joniškio r., Kelmės r. and Pakruojo r., and Radviliškio r. as a
 *   provider of its own, from the PDFs of the regional waste centre of Šiauliai county (UAB
 *   „Šiaulių regiono atliekų tvarkymo centras“);
 * - alytaus-ratc: Alytaus r., Prienų r., Lazdijų r., Varėnos r., Druskininkų sav. and Birštono
 *   sav., from the PDFs of the regional waste centre of Alytus county (UAB „Alytaus regiono atliekų
 *   tvarkymo centras“).
 *
 * Built in, so the app finds them without regions.json (offline, or before it was published);
 * folders added later come from regions.json only: panevezio-ratc (Pasvalio r., Rokiškio r.,
 * Biržų r. and Panevėžio r.), maatc (Marijampolės sav., Vilkaviškio r., Kalvarijos sav., Kazlų
 * Rūdos sav. and Šakių r.), ecoservice (Trakų r. and Šalčininkų r.), and a folder named after each
 * of Raseinių r., Jonavos r., Kretingos r., Šilutės r., Kėdainių r., Molėtų r., Skuodo r.,
 * Ukmergės r., Anykščių r., Utenos r., Elektrėnų sav., Ignalinos r., Širvintų r., Kupiškio r.,
 * Švenčionių r., Zarasų r. and Kaišiadorių r. (raseiniu-r, elektrenu-sav, kaisiadoriu-r, …).
 */
export const REGION_URLS = ['mazeikiu-r', 'klaipedos-r', 'jurbarko-r', 'sratc', 'alytaus-ratc'].map(
  (folder) => `${SITE_URL}/${folder}`,
);
export const PRIVACY_URL = `${SITE_URL}/privacy/`;
export const REPOSITORY_URL = 'https://github.com/AurimasNav/atlieku-surinkimo-grafikas';
/**
 * UAB „Nemenčinės komunalininkas“: places in schedule.json without a `provider`. The pages of the
 * other companies come with the data (`providers`).
 */
export const SOURCE_PAGE_URL =
  'https://www.nemenkom.lt/buitiniu-ir-pakuociu-atlieku-surinkimo-grafikas/';
/**
 * The companies whose schedules the app shows or links to: the publishers, and the companies
 * that collect the waste where the schedules name them. Named in the disclaimer in settings; add a
 * new one here, not to each translation.
 */
export const COMPANIES = [
  'UAB „Nemenčinės komunalininkas“',
  'UAB „Nemėžio komunalininkas“',
  'UAB „Kauno švara“',
  'UAB „Ekonovus“',
  'UAB „Telšių regiono atliekų tvarkymo centras“',
  'UAB „Ecoservice“',
  'UAB „Virginijus ir Ko“',
  'VšĮ „Gargždų švara“',
  'UAB „Tauragės regiono atliekų tvarkymo centras“',
  'UAB „Jurbarko komunalininkas“',
  'UAB „Dunokai“',
  'UAB „Šiaulių regiono atliekų tvarkymo centras“',
  'UAB „Kuršėnų komunalinis ūkis“',
  'UAB „Pakruojo komunalinis ūkis“',
  'UAB „Svarinta“',
  'UAB „Alytaus regiono atliekų tvarkymo centras“',
  'UAB „Panevėžio regiono atliekų tvarkymo centras“',
  'UAB „Švaros komanda“',
  'UAB „Marijampolės apskrities atliekų tvarkymo centras“',
  'UAB „Raseinių komunalinės paslaugos“',
  'UAB „Jonavos paslaugos“',
  'SĮ „Kretingos komunalininkas“',
  'Šilutės rajono savivaldybė',
  'Kėdainių rajono savivaldybės administracija',
  'UAB „Molėtų švara“',
  'Skuodo rajono savivaldybė',
  'Ukmergės rajono savivaldybė',
  'UAB „Ukmergės autobusų parkas“',
  'UAB „Anykščių komunalinis ūkis“',
  'UAB „Utenos komunalininkas“',
  'UAB „Elektrėnų komunalinis ūkis“',
  'SĮ „Kompata“',
  'Širvintų rajono savivaldybė',
  'UAB „Kupiškio komunalininkas“',
  'Švenčionių rajono savivaldybė',
  'Zarasų rajono savivaldybė',
  'UAB „Zarasų būstas“',
  'UAB „Zarasų komunalininkas“',
  'SĮ „Kaišiadorių paslaugos“',
];

/** Highest schedule.json schemaVersion this app version understands. */
export const SUPPORTED_SCHEMA_VERSION = 1;
/** Highest regions.json schemaVersion this app version understands; a newer index is ignored. */
export const SUPPORTED_REGIONS_SCHEMA_VERSION = 1;
