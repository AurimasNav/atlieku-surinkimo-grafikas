import { EKONOVUS_SCHEDULES_URL, KAISIADORYS_SOURCE_PAGE_URL, KAUNO_SOURCE_PAGE_URL, SOURCE_PAGE_URL } from './config';
import { customDates, type CustomSchedule } from './custom-schedule';
import { parseIsoDate } from './dates';
import { isKaisiadorysAddress, kaisiadorysProvider } from './kaisiadorys';
import { EKONOVUS_KINDS, EKONOVUS_PROVIDER, KAUNO_PROVIDER, type KaunoAddress, kaunoCompanies, kaunoKey } from './kauno';
import {
  type Area,
  isCurrent,
  type Location,
  type Personal,
  personalsOf,
  type ScheduleData,
  WASTE_KINDS,
  type WasteKind,
} from './schedule';

/** What the user picked, stored on the phone. */
export type Place = {
  /** Location id from schedule.json, absent if the user picked rows by hand. */
  locationId?: string;
  /** Street key; absent if the location has no streets or the street isn't listed. */
  street?: string;
  /** An address in Kauno r. (UAB „Kauno švara“) instead of a location from schedule.json. */
  kauno?: KaunoAddress;
  /** Per-kind answers: an area id, or null for "I don't have this container". */
  choices: Partial<Record<WasteKind, string | null>>;
  /** Schedules the user set up themselves; they take priority over the official data. */
  custom?: Partial<Record<WasteKind, CustomSchedule>>;
};

/** Which place it is, whatever its answers: a settlement and street, or an address in Kauno r. */
export const placeKey = (place: Place): string =>
  place.kauno ? kaunoKey(place.kauno) : [place.locationId, place.street].filter(Boolean).join('|');

/** The same address with the same answers, e.g. a house or an apartment building there. */
export const isSamePlace = (a: Place, b: Place): boolean =>
  placeKey(a) === placeKey(b) && WASTE_KINDS.every((kind) => a.choices[kind] === b.choices[kind]);

/** The waste types every place is asked about. */
const BASE_KINDS: WasteKind[] = ['household', 'packaging', 'glass'];

/** Id of the synthetic area a custom schedule turns into (stable, for reminders). */
export const customAreaId = (kind: WasteKind) => `custom-${kind}`;

export function isCustomArea(area: Area): boolean {
  return area.id.startsWith('custom-');
}

export type KindStatus =
  | { status: 'ok'; area: Area; custom?: boolean }
  /** Not collected here according to the schedules, or the user said they don't have it. */
  | { status: 'none'; skipped?: boolean }
  /** Several rows could apply; ask the user to pick one of these. */
  | { status: 'choose'; candidates: Area[] }
  /** Nothing to go on: the location vanished from the data and no choice was made. */
  | { status: 'missing' };

export type Resolved = {
  location?: Location;
  kinds: Record<WasteKind, KindStatus>;
  /** The areas reminders and the home screen use. */
  areas: Area[];
};

function rowsFor(location: Location | undefined, street: string | undefined, kind: WasteKind): string[] | null {
  const schedule = location?.schedule?.[kind];
  if (!schedule) return null;
  if (street && schedule.streets?.[street]) return schedule.streets[street];
  if (schedule.area) return [schedule.area];
  if (schedule.candidates) return schedule.candidates;
  // Split by street, but this street isn't listed (or wasn't given): any of those rows.
  return [...new Set(Object.values(schedule.streets ?? {}).flat())];
}

export function resolvePlace(data: ScheduleData | null, place: Place | null, today: string): Resolved {
  const kinds = {} as Record<WasteKind, KindStatus>;
  const location = data?.locations?.find((loc) => loc.id === place?.locationId);
  const byId = new Map(data?.areas.map((area) => [area.id, area]));
  const current = (id: string) => {
    const area = byId.get(id);
    return area && isCurrent(area, today) ? area : undefined;
  };
  // The schedules of a Kauno r. address, if the saved ones belong to this address.
  const key = place?.kauno && kaunoKey(place.kauno);
  const personal = key ? personalsOf(data).find((p) => p.key === key)?.areas : undefined;

  for (const kind of WASTE_KINDS) {
    const custom = place?.custom?.[kind];
    if (custom) {
      const dates = customDates(custom, parseIsoDate(today));
      kinds[kind] = { status: 'ok', custom: true, area: { id: customAreaId(kind), kind, name: '', dates } };
      continue;
    }
    const choice = place?.choices[kind];
    if (choice === null) {
      kinds[kind] = { status: 'none', skipped: true };
      continue;
    }
    if (place?.kauno) {
      const area = personal?.find((a) => a.kind === kind);
      kinds[kind] = area ? { status: 'ok', area } : { status: 'none' };
      continue;
    }
    // Food and green waste have schedules only in some places (towns, a few districts): nothing
    // to ask about elsewhere.
    if (!BASE_KINDS.includes(kind) && !location?.schedule?.[kind] && !choice) {
      kinds[kind] = { status: 'none' };
      continue;
    }
    const chosen = choice ? current(choice) : undefined;
    if (chosen) {
      kinds[kind] = { status: 'ok', area: chosen };
      continue;
    }
    if (!data || (place?.locationId && !location) || (!place?.locationId && choice)) {
      // The location or the hand-picked row disappeared in a newer schedule.
      kinds[kind] = { status: data ? 'missing' : 'none' };
      continue;
    }
    const ids = rowsFor(location, place?.street, kind);
    const candidates = (ids ?? []).map(current).filter((a): a is Area => Boolean(a));
    if (candidates.length === 1) kinds[kind] = { status: 'ok', area: candidates[0] };
    else if (candidates.length > 1) kinds[kind] = { status: 'choose', candidates };
    else kinds[kind] = { status: 'none' };
  }

  const areas = WASTE_KINDS.flatMap((kind) => {
    const status = kinds[kind];
    return status.status === 'ok' ? [status.area] : [];
  });
  return { location, kinds, areas };
}

const kaunoPersonalOf = (data: ScheduleData | null, address: KaunoAddress): Personal | undefined =>
  personalsOf(data).find((personal) => personal.key === kaunoKey(address));

/** Kinds that still need an answer from the user, in onboarding order. */
export function pendingKinds(resolved: Resolved): WasteKind[] {
  return WASTE_KINDS.filter((kind) => ['choose', 'missing'].includes(resolved.kinds[kind].status));
}

/** True when the rows differ only by housing type, so we can ask "house or apartment?". */
export function isHousingChoice(candidates: Area[]): boolean {
  const groups = new Set(candidates.map((a) => a.group));
  return groups.size === 2 && groups.has('Individualūs namai') && groups.has('Daugiabučiai namai');
}


/**
 * The waste types to show for a place: its provider's, plus any other the place has a schedule
 * for (some towns and districts have food or green waste; own schedules can be set for any type).
 * A Kauno r. address shows every type: Kauno švara empties mixed, food and green waste, UAB
 * „Ekonovus“ glass and packaging. Where the data has no schedule of a type (Ekonovus' report has
 * no match for about 6% of the addresses), it shows greyed out, and tapping it lets the user set
 * their own schedule.
 */
export function visibleKinds(place: Place | null, resolved: Resolved): WasteKind[] {
  const usual: readonly WasteKind[] = place?.kauno ? WASTE_KINDS : BASE_KINDS;
  const here = (kind: WasteKind) => Boolean(resolved.location?.schedule?.[kind]);
  return WASTE_KINDS.filter(
    (kind) => usual.includes(kind) || here(kind) || resolved.kinds[kind].status === 'ok',
  );
}

/**
 * Kauno r.: the glass and packaging of an address that the data has no schedule for, unless the
 * user said they don't have that container: UAB „Ekonovus“' report has no match for the address,
 * or its schedules were saved before the data had Ekonovus'. The app links Ekonovus' schedules
 * page for these (components/ekonovus-link.tsx), where the user can look the days up for their
 * own schedule. Empty for every other place, and for an address with both.
 */
export function ekonovusLinkKinds(data: ScheduleData | null, place: Place | null): WasteKind[] {
  if (!place?.kauno) return [];
  const areas = kaunoPersonalOf(data, place.kauno)?.areas ?? [];
  return EKONOVUS_KINDS.filter((kind) => place.choices[kind] !== null && !areas.some((area) => area.kind === kind));
}

/** Name and detail line of the place, for headings: "Ganyklų g. 2" / "Karkiškių k. · Ringaudų sen.". */
export function placeLabel(place: Place | null, resolved: Resolved): { name?: string; detail?: string } {
  if (place?.kauno) {
    const { town, street, house, eldershipName } = place.kauno;
    const address = [street, house].filter(Boolean).join(' ');
    return {
      name: address || town,
      detail: [address ? town : '', eldershipName].filter(Boolean).join(' · '),
    };
  }
  const location = resolved.location;
  if (!location) return {};
  const street = location.streets?.find(([key]) => key === place?.street)?.[1];
  return { name: location.name, detail: [street, `${location.district} sen.`].filter(Boolean).join(' · ') };
}

/** "Ganyklų g. 2, Ringaudų k.", "Pikeliškės, Lauko g.": empty for a place without an address. */
export function placeAddress(place: Place | null, resolved: Resolved): string {
  const { name } = placeLabel(place, resolved);
  const street = resolved.location?.streets?.find(([key]) => key === place?.street)?.[1];
  return (place?.kauno ? [name, place.kauno.town] : [name, street]).filter(Boolean).join(', ');
}

/**
 * Whether a company's page from the data is one the browser can open. Not only https: the site of
 * UAB „Kupiškio komunalininkas“ (kupkom.lt) has a certificate for another name, so the data links
 * its page over http.
 */
export const isWebPage = (url: string | undefined): url is string => /^https?:\/\/[^/]/.test(url ?? '');

/**
 * The official schedule page of the company that serves the place: Kauno švara for an address
 * of its data (Kauno r.; SĮ „Kaišiadorių paslaugos“ for one of Kaišiadorių r. saved from it before
 * it left that data), otherwise the `provider` of the location (or of a row picked by hand) as
 * listed in the data. Places without one are Nemenčinės komunalininkas', as in data published
 * before. A Kauno r. address can have two: see sourcePages.
 */
export function sourcePageUrl(data: ScheduleData | null, place: Place | null, resolved: Resolved): string {
  return sourcePages(data, place, resolved)[0].url;
}

/** A company's official schedule page, and the waste types of the place it has the schedules of. */
export type SourcePage = { name: string; url: string; kinds: WasteKind[] };

/**
 * The official schedule pages behind the place's schedules (always at least one). A Kauno r.
 * address has Kauno švara's (the address is from its file), then UAB „Ekonovus“' if the address
 * has its glass or packaging schedules. Every other place has one company. `kinds` are the waste
 * types whose schedules on the phone are that company's; the user's own schedules are nobody's.
 */
export function sourcePages(data: ScheduleData | null, place: Place | null, resolved: Resolved): SourcePage[] {
  const official = resolved.areas.filter((area) => !isCustomArea(area));
  if (place?.kauno && isKaisiadorysAddress(place.kauno)) {
    const { name, url } = kaisiadorysProvider(data);
    return [{ name, url: isWebPage(url) ? url : KAISIADORYS_SOURCE_PAGE_URL, kinds: official.map((area) => area.kind) }];
  }
  if (place?.kauno) {
    const personal = kaunoPersonalOf(data, place.kauno);
    return kaunoCompanyIds(resolved).flatMap((id) => {
      const company = kaunoCompany(personal, id);
      const kinds = official.filter((area) => kaunoCompanies(area).includes(id)).map((area) => area.kind);
      return company ? [{ name: company.name, url: company.url, kinds }] : [];
    });
  }
  const id = resolved.location?.provider ?? official[0]?.provider;
  const provider = data?.providers?.find((p) => p.id === id);
  const url = provider?.url;
  return [
    {
      name: provider?.name ?? 'UAB „Nemenčinės komunalininkas“',
      url: isWebPage(url) ? url : SOURCE_PAGE_URL,
      kinds: official.map((area) => area.kind),
    },
  ];
}

/**
 * The companies behind a Kauno r. address's schedules: Kauno švara, whose file the address is
 * from, then the others whose containers the address's schedules join (UAB „Ekonovus“' glass and
 * packaging), the user's own schedules left out.
 */
export function kaunoCompanyIds(resolved: Resolved): string[] {
  const others = resolved.areas.filter((area) => !isCustomArea(area)).flatMap(kaunoCompanies);
  return [...new Set([KAUNO_PROVIDER, ...others])];
}

/** The companies of the Kauno r. file as the app knew them before the file listed them. */
const KAUNO_COMPANIES: Record<string, { name: string; url: string }> = {
  [KAUNO_PROVIDER]: { name: 'UAB „Kauno švara“', url: KAUNO_SOURCE_PAGE_URL },
  [EKONOVUS_PROVIDER]: { name: 'UAB „Ekonovus“', url: EKONOVUS_SCHEDULES_URL },
};

/**
 * A company of a Kauno r. address: its name and official schedule page as the file listed them
 * when the address's schedules were saved (or as the app knows them), and when its part of the
 * file was built. Kauno švara's is the file's own build time; another company's part can be older
 * (see KaunoIndex.providers). Undefined for a company neither names.
 */
export function kaunoCompany(
  personal: Personal | undefined,
  id: string,
): { name: string; url: string; generatedAt?: string } | undefined {
  const listed = personal?.providers?.find((provider) => provider.id === id);
  const known = KAUNO_COMPANIES[id];
  if (!listed && !known) return undefined;
  const url = listed?.url;
  return {
    name: listed?.name ?? known.name,
    url: isWebPage(url) ? url : (known?.url ?? KAUNO_SOURCE_PAGE_URL),
    generatedAt: id === KAUNO_PROVIDER ? personal?.generatedAt : (listed?.generatedAt ?? personal?.generatedAt),
  };
}
