import { KAUNO_URL, SUPPORTED_SCHEMA_VERSION } from './config';
import { getJson } from './download';
import {
  type Area,
  normalizeForSearch,
  type Personal,
  type Provider,
  queryWords,
  searchable,
  UnsupportedScheduleError,
  validDate,
  WASTE_KINDS,
  type WasteKind,
} from './schedule';

/**
 * Kauno r.: schedules of UAB „Kauno švara“, published per address rather than per settlement
 * (pipeline/src/schedule_pipeline/svara.py). The app downloads the list of towns, then only the
 * address file of the user's eldership, and keeps the schedules of the user's own address. An
 * eldership of another municipality of that file says which (`municipality`): Kaišiadorių r. until
 * November 2026, none since (its saved addresses move to its own region, lib/kaisiadorys.ts).
 * Since November 2026 the file also has UAB „Ekonovus“' glass and packaging schedules of these
 * addresses, read from its Power BI report (`provider: 'ekonovus'`): Ekonovus empties those
 * containers in Kauno r., not Kauno švara.
 */

/** The ids of the file's companies in its `providers`; Kauno švara's rows have no `provider`. */
export const KAUNO_PROVIDER = 'kauno-svara';
export const EKONOVUS_PROVIDER = 'ekonovus';
/** The waste types UAB „Ekonovus“ empties in Kauno r. */
export const EKONOVUS_KINDS: WasteKind[] = ['packaging', 'glass'];

/** The municipality of an eldership that doesn't name one. */
export const KAUNO_MUNICIPALITY = 'Kauno r.';

/** Containers emptied on the same days. */
export type KaunoSchedule = {
  id: string;
  kind: WasteKind;
  rule: string;
  dates: string[];
  /** The company, if not Kauno švara: 'ekonovus' for UAB „Ekonovus“' (ids `ep-…`, `eg-…`). */
  provider?: string;
};

export type KaunoIndex = {
  schemaVersion: number;
  /** When Kauno švara's part was built. */
  generatedAt: string;
  /**
   * The file's companies, with their official schedule pages: Kauno švara, and UAB „Ekonovus“
   * with when its part was built (older than `generatedAt` while its report can't be read: the
   * build then keeps the Ekonovus schedules it published last). Added later, so older data
   * doesn't have it.
   */
  providers?: Provider[];
  areas: KaunoSchedule[];
  elderships: {
    id: string;
    name: string;
    towns: string[];
    /**
     * Town -> its name in the Address Register, where that differs: "Akademijos mstl." ->
     * "Akademija". People search for it. Added later, so older data doesn't have it.
     */
    registerNames?: Record<string, string>;
    /** Another municipality's name; absent for the elderships of Kauno r. Added later, like registerNames. */
    municipality?: string;
  }[];
};

/** town -> street -> house number -> positions in `KaunoIndex.areas`. */
export type KaunoAddresses = {
  eldership: string;
  towns: Record<string, Record<string, Record<string, number[]>>>;
  /**
   * Spellings that were merged into another one ("Akademija" into "Akademijos mstl."):
   * town -> street -> house number -> [eldership file, town, street, house number] of the
   * address now. Not shown in the lists; they keep addresses saved with these spellings working.
   */
  aliases?: Record<string, Record<string, Record<string, [string, string, string, string]>>>;
};

/** The address the user picked; '' for a missing street or house number. */
export type KaunoAddress = {
  /** File name of the eldership's address file. */
  eldership: string;
  eldershipName: string;
  town: string;
  street: string;
  house: string;
};

export type KaunoTown = {
  eldership: string;
  eldershipName: string;
  /** As the address files write it ("Akademijos mstl."): addresses are saved with it. */
  town: string;
  /** Its name in the Address Register ("Akademija"), if that is different. */
  registerName?: string;
  /** Another municipality's name, or absent for Kauno r. (see municipalityOf). */
  municipality?: string;
};

/** The municipality of a town, as shown next to it: "Kauno r.", or the one the data names. */
export const municipalityOf = (town: Pick<KaunoTown, 'municipality'>) => town.municipality ?? KAUNO_MUNICIPALITY;

export const kaunoKey = (a: KaunoAddress) => [a.eldership, a.town, a.street, a.house].join('|');

export async function fetchKaunoIndex(): Promise<KaunoIndex> {
  const index = await getJson<KaunoIndex>(`${KAUNO_URL}/schedule.json`);
  if (index.schemaVersion > SUPPORTED_SCHEMA_VERSION) throw new UnsupportedScheduleError();
  if (index.schemaVersion !== SUPPORTED_SCHEMA_VERSION || typeof index.generatedAt !== 'string' ||
      !Array.isArray(index.areas) || !Array.isArray(index.elderships) ||
      !index.elderships.every((e) => typeof e?.id === 'string' && typeof e.name === 'string' &&
        Array.isArray(e.towns) && e.towns.every((town) => typeof town === 'string'))) {
    throw new Error('Invalid Kaunas schedule index');
  }
  return index;
}

export const fetchKaunoAddresses = (eldership: string) =>
  getJson<KaunoAddresses>(`${KAUNO_URL}/addresses/${encodeURIComponent(eldership)}.json`);

export function kaunoTowns(index: KaunoIndex): KaunoTown[] {
  return index.elderships.flatMap((e) =>
    e.towns.map((town) => {
      const registerName = e.registerNames?.[town];
      return {
        eldership: e.id,
        eldershipName: e.name,
        town,
        ...(registerName ? { registerName } : {}),
        ...(e.municipality ? { municipality: e.municipality } : {}),
      };
    }),
  );
}

const townSearch = searchable<KaunoTown>(
  (t) => t.town,
  (t) => [t.town, t.registerName ?? ''],
  (t) => `${t.town} ${t.registerName ?? ''} ${t.eldershipName}`,
);

/**
 * Towns matching every word of the query, names that start with it first. The file writes the
 * genitive ("Akademijos mstl."), so the town's name in the Address Register ("Akademija") is
 * searched too and counts as a name.
 */
export function searchKaunoTowns(towns: KaunoTown[], query: string): KaunoTown[] {
  return queryWords(query).length ? townSearch(towns, query) : [];
}

/**
 * Cities next to a covered district that aren't covered themselves: their names (and "in ...")
 * in the app's languages, and the genitive of "Kauno m.", as normalizeForSearch writes them
 * (it drops the breve of "й" and the dot of the Polish "ż"; the Polish "ł" stays).
 */
type City = { names: string[]; genitive: string };
const CITIES = {
  vilnius: { names: ['vilnius', 'vilniuje', 'wilno', 'вильнюс'], genitive: 'vilniaus' },
  kaunas: { names: ['kaunas', 'kaune', 'kowno', 'каунас'], genitive: 'kauno' },
  klaipeda: { names: ['klaipeda', 'klaipedoje', 'kłajpeda', 'клаипеда'], genitive: 'klaipedos' },
  siauliai: { names: ['siauliai', 'siauliuose', 'szawle', 'шяуляи', 'шауляи', 'шавли'], genitive: 'siauliu' },
  alytus: { names: ['alytus', 'alytuje', 'olita', 'алитус'], genitive: 'alytaus' },
  panevezys: { names: ['panevezys', 'panevezyje', 'poniewiez', 'паневежис'], genitive: 'panevezio' },
} satisfies Record<string, City>;
export type UncoveredCity = keyof typeof CITIES;
/** The word after it that makes it the district. */
const DISTRICT = /^(r|raj|rajon\p{L}*|rejon\p{L}*|district|раион\p{L}*)$/u;

/**
 * Whether a search was for a city the app doesn't cover, only the district around it: Vilnius,
 * Kaunas, Klaipėda, Šiauliai, Alytus or Panevėžys ("Kaunas", "Kauno m.", "klaipedos miestas",
 * "Szawle").
 * The app then says so: instead of the general "nothing found", or above the places it found,
 * since a village can have the city's name (Alytus in Alovės sen., Šiauliai in Veliuonos sen.).
 * The genitive alone isn't one: it also starts the district's name ("Panevėžio r."), which is
 * covered, and often an eldership's (Panevėžio sen., Alytaus sen.).
 */
export function uncoveredCitySearch(query: string): UncoveredCity | undefined {
  const [first, second, ...rest] = normalizeForSearch(query)
    .split(/[^\p{L}\p{N}]+/u)
    .filter(Boolean);
  const isDistrict = Boolean(second) && DISTRICT.test(second);
  // "miestas", "miesto", also while it is typed ("kauno mies").
  const isCity = Boolean(second) && ['miestas', 'miesto'].some((word) => word.startsWith(second));
  for (const [city, { names, genitive }] of Object.entries(CITIES) as [UncoveredCity, City][]) {
    // "Kaunas", "Kaunas m.", "Kowno", "Каунас", but not "Kaunas r." or "Kaunas district".
    if (names.includes(first)) return isDistrict ? undefined : city;
    // "Kauno m.", "Kauno miestas", "Kauno miesto sav.".
    if (first === genitive && isCity && rest.length <= 1) return city;
  }
  return undefined;
}

/** {@link uncoveredCitySearch} for Kaunas. */
export const isKaunasCitySearch = (query: string) => uncoveredCitySearch(query) === 'kaunas';

/**
 * The schedules of one address as one area per waste type: an address can have several
 * containers of a type that are emptied on different days, and every one of them is a pickup.
 * An area of containers that aren't only Kauno švara's names their companies (`companies`).
 * Undefined if the address is no longer in the file.
 */
export function kaunoAreas(index: KaunoIndex, addresses: KaunoAddresses, address: KaunoAddress): Area[] | undefined {
  const positions = addresses.towns[address.town]?.[address.street]?.[address.house];
  if (!Array.isArray(positions) || !positions.length) return undefined;
  const byKind = new Map<WasteKind, KaunoSchedule[]>();
  for (const position of positions) {
    const schedule = index.areas[position];
    // Files can come from different deployments. Keep the saved copy if even one
    // container cannot be resolved, otherwise a pickup could silently disappear.
    if (!Number.isInteger(position) || !schedule || !WASTE_KINDS.includes(schedule.kind) ||
        typeof schedule.rule !== 'string' || !Array.isArray(schedule.dates) || !schedule.dates.every(validDate)) return undefined;
    byKind.set(schedule.kind, [...(byKind.get(schedule.kind) ?? []), schedule]);
  }
  return [...byKind].map(([kind, schedules]) => {
    // Kauno švara first: the address is from its file.
    const companies = [...new Set(schedules.map((s) => s.provider ?? KAUNO_PROVIDER))].sort(
      (a, b) => Number(a !== KAUNO_PROVIDER) - Number(b !== KAUNO_PROVIDER),
    );
    return {
      id: `kauno-${kind}`,
      kind,
      name: [...new Set(schedules.map((s) => s.rule))].join('; '),
      dates: [...new Set(schedules.flatMap((s) => s.dates))].sort(),
      current: true,
      ...(companies.some((id) => id !== KAUNO_PROVIDER) ? { companies } : {}),
    };
  });
}

/** The companies of an area of a Kauno r. address (see kaunoAreas). */
export const kaunoCompanies = (area: Area): string[] => area.companies ?? [KAUNO_PROVIDER];

/**
 * The schedules of one address as the app keeps them next to the data, with the file's build
 * time and companies. Undefined if the address is no longer in the file.
 */
export function kaunoPersonal(index: KaunoIndex, addresses: KaunoAddresses, address: KaunoAddress): Personal | undefined {
  const areas = kaunoAreas(index, addresses, address);
  if (!areas) return undefined;
  // Only what the app reads: Ekonovus' entry also has its counts and warnings.
  const providers = index.providers?.map(({ id, name, url, generatedAt }) => ({ id, name, url, ...(generatedAt ? { generatedAt } : {}) }));
  return { key: kaunoKey(address), areas, generatedAt: index.generatedAt, ...(providers ? { providers } : {}) };
}

/** Where an address saved with a spelling that was merged into another one is now. */
export function kaunoAlias(index: KaunoIndex, addresses: KaunoAddresses, address: KaunoAddress): KaunoAddress | undefined {
  const target = addresses.aliases?.[address.town]?.[address.street]?.[address.house];
  if (!target) return undefined;
  const [eldership, town, street, house] = target;
  const eldershipName = index.elderships.find((e) => e.id === eldership)?.name ?? address.eldershipName;
  return { eldership, eldershipName, town, street, house };
}

/**
 * Downloads what is needed for one address and returns its schedules, with the address as the
 * data now writes it (`address`), which differs from the given one if its spelling was merged.
 */
export async function loadKaunoAddress(address: KaunoAddress): Promise<(Personal & { address: KaunoAddress }) | undefined> {
  const [index, addresses] = await Promise.all([fetchKaunoIndex(), fetchKaunoAddresses(address.eldership)]);
  const alias = addresses.towns[address.town]?.[address.street]?.[address.house] ? undefined : kaunoAlias(index, addresses, address);
  if (!alias) {
    const personal = kaunoPersonal(index, addresses, address);
    return personal && { ...personal, address };
  }
  const file = alias.eldership === address.eldership ? addresses : await fetchKaunoAddresses(alias.eldership);
  const personal = kaunoPersonal(index, file, alias);
  return personal && { ...personal, address: alias };
}
