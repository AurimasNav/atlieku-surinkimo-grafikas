import { SCHEDULE_URL, SUPPORTED_SCHEMA_VERSION } from './config';
import { readResponse } from './download';

/** Food and green waste are collected separately only in some towns and districts. */
export const WASTE_KINDS = ['household', 'packaging', 'glass', 'food', 'green'] as const;
export type WasteKind = (typeof WASTE_KINDS)[number];

/** One row of the published schedule: a group of addresses with the same pickup dates. */
export type Area = {
  id: string;
  kind: WasteKind;
  name: string;
  district?: string;
  group?: string;
  weekday?: string;
  /** Source text for rows that have no exact dates (e.g. "kas antras mėnesio antradienis"). */
  note?: string;
  /** ISO dates, YYYY-MM-DD, sorted. */
  dates: string[];
  /**
   * Part of the newest published schedule for its kind, even when its dates have passed: glass
   * is collected once a quarter, so between pickups the next date isn't known yet.
   */
  current?: boolean;
  /** Days between its last pickups; absent when its file has only one date. */
  intervalDays?: number;
  /** Id of the company whose schedule this row is from; absent for Nemenčinės komunalininkas. */
  provider?: string;
  /**
   * Not in the download: set by the app on the one area per waste type of a Kauno r. address
   * (lib/kauno.ts), which joins every container of that type at the address. The companies of
   * those containers when they aren't only Kauno švara's: `['ekonovus']` for UAB „Ekonovus“' glass
   * and packaging, both ids at an address with containers of both. Absent: Kauno švara's only.
   */
  companies?: string[];
};

/** How one schedule covers a location. See pipeline/src/schedule_pipeline/locations.py. */
export type LocationSchedule = {
  /** The row for the whole location (or for streets not listed in `streets`). */
  area?: string;
  /** Street key -> rows; present when the schedule splits this location by street. */
  streets?: Record<string, string[]>;
  /** Several rows could apply (e.g. private house vs apartment building); the user picks. */
  candidates?: string[];
};

/** A settlement from the Address Register, linked to its rows in each schedule. */
export type Location = {
  id: string;
  name: string;
  /** "k.", "vs.", "mstl.", "m." */
  type: string;
  /** Seniūnija, genitive as in the register, e.g. "Avižienių". */
  district: string;
  /** [key, label] pairs; only present when some schedule depends on the street. */
  streets?: [string, string][];
  /** Missing kind = that waste type isn't collected here according to the schedules. */
  schedule?: Partial<Record<WasteKind, LocationSchedule>>;
  /** Id of the company that serves the location; absent for Nemenčinės komunalininkas. */
  provider?: string;
};

/** A company whose schedules are in the data. */
export type Provider = {
  id: string;
  name: string;
  /** The company's official schedule page. */
  url: string;
  /** When its part of the data was last built; stays old while its source can't be read. */
  generatedAt?: string;
};

export type ScheduleData = {
  schemaVersion: number;
  generatedAt: string;
  source: string;
  coverage: Partial<Record<WasteKind, { from: string; to: string }>>;
  areas: Area[];
  /** Added later without a schema bump, so older data may not have it. */
  locations?: Location[];
  /** Added with a second company in Vilniaus r.; older data has only Nemenčinės komunalininkas. */
  providers?: Provider[];
  /**
   * Not part of the download: the schedules of the user's own addresses in Kauno r., kept by
   * the app next to the data (see lib/kauno.ts). `key` says which address they belong to.
   */
  personals?: Personal[];
  /** One address, as app versions before several places saved it (see `personalsOf`). */
  personal?: Personal;
};

/** The schedules of one Kauno r. address, and when Kauno švara's data they come from was built. */
export type Personal = {
  key: string;
  /** Device time of the successful lookup. Null means a failed check of an undated legacy copy. */
  checkedAt?: string | null;
  areas: Area[];
  generatedAt?: string;
  /**
   * The companies of that file, with when each one's part was built (UAB „Ekonovus“' can be
   * older than Kauno švara's while its report can't be read). Absent in schedules saved before
   * the file listed them.
   */
  providers?: Provider[];
};

/** The saved schedules of Kauno r. addresses, also those saved by older app versions. */
export const personalsOf = (data: ScheduleData | null | undefined): Personal[] =>
  data?.personals ?? (data?.personal ? [data.personal] : []);

/** `data` with these Kauno r. addresses' schedules saved next to it. */
export function withPersonals(data: ScheduleData, personals: Personal[]): ScheduleData {
  const { personal: _old, ...rest } = data;
  return { ...rest, personals };
}

export class UnsupportedScheduleError extends Error {}

type Download = { data: ScheduleData; etag?: string };

/** Vilniaus r. Returns null if the file hasn't changed since `etag`. */
export const fetchSchedule = (etag?: string): Promise<Download | null> => download(SCHEDULE_URL, etag);

/** Another region's file (config.REGION_URLS, or listed in regions.json), in the same format. */
export const fetchRegion = (url: string, etag?: string): Promise<Download | null> =>
  download(`${url}/schedule.json`, etag);

/**
 * Downloads a JSON file, or returns null if it hasn't changed since `etag` (the server answers
 * 304, and nothing is read or parsed). GitHub Pages gives every file an ETag; it changes with
 * every deploy of the site.
 */
export async function downloadIfChanged(url: string, etag?: string): Promise<{ json: unknown; etag?: string } | null> {
  return readResponse(url, async (response) => {
    if (response.status === 304) return null;
    if (!response.ok) throw new Error(`Download failed: HTTP ${response.status}`);
    return { json: await response.json(), etag: response.headers.get('etag') ?? undefined };
  }, etag ? { 'If-None-Match': etag } : undefined);
}

export function validDate(value: string): boolean {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(value);
  return Number.isFinite(date.getTime()) && date.toISOString().startsWith(value);
}

function validLocations(locations: Location[], areas: Area[]): boolean {
  const kinds = new Map(areas.map((area) => [area.id, area.kind]));
  const record = (value: unknown) => !!value && typeof value === 'object' && !Array.isArray(value);
  return locations.every((location) => {
    if (typeof location?.id !== 'string' || !location.id || typeof location.name !== 'string' ||
        typeof location.type !== 'string' || typeof location.district !== 'string') return false;
    if (location.streets !== undefined && (!Array.isArray(location.streets) ||
        !location.streets.every((pair) => Array.isArray(pair) && pair.length === 2 &&
          typeof pair[0] === 'string' && typeof pair[1] === 'string'))) return false;
    if (location.schedule === undefined) return true;
    return record(location.schedule) && Object.entries(location.schedule).every(([kind, entry]) => {
      const matches = (id: string) => kinds.get(id) === kind;
      const list = (ids: string[]) => Array.isArray(ids) && ids.every(matches);
      return record(entry) && (entry.area === undefined || matches(entry.area))
        && (entry.candidates === undefined || list(entry.candidates))
        && (entry.streets === undefined || (record(entry.streets) && Object.values(entry.streets).every(list)));
    });
  });
}

function validSchedule(data: ScheduleData): boolean {
  const named = (row: { id: string; name: string }) =>
    typeof row?.id === 'string' && row.id.length > 0 && typeof row.name === 'string';
  return data.schemaVersion === SUPPORTED_SCHEMA_VERSION && typeof data.generatedAt === 'string'
    && typeof data.source === 'string' && !!data.coverage && typeof data.coverage === 'object'
    && Array.isArray(data.areas) && data.areas.every((area) =>
      named(area) && WASTE_KINDS.includes(area.kind) && Array.isArray(area.dates) && area.dates.every(validDate))
    && (data.locations === undefined || (Array.isArray(data.locations) && validLocations(data.locations, data.areas)))
    && (data.providers === undefined || (Array.isArray(data.providers) && data.providers.every((provider) =>
      named(provider) && typeof provider.url === 'string')));
}

async function download(url: string, etag?: string): Promise<Download | null> {
  const fresh = await downloadIfChanged(url, etag);
  if (!fresh) return null;
  const data = fresh.json as ScheduleData;
  if (data.schemaVersion > SUPPORTED_SCHEMA_VERSION) {
    throw new UnsupportedScheduleError();
  }
  if (!validSchedule(data)) throw new Error('Invalid schedule');
  return { data, etag: fresh.etag };
}

/** The rows, places and companies of a region: everything of the companies `ids`. */
export type RegionPart = Pick<ScheduleData, 'areas' | 'locations' | 'providers'>;

export function regionPart(data: ScheduleData, ids: string[]): RegionPart {
  const mine = (item: { provider?: string }) => Boolean(item.provider) && ids.includes(item.provider!);
  return {
    areas: data.areas.filter(mine),
    locations: (data.locations ?? []).filter(mine),
    providers: (data.providers ?? []).filter((provider) => ids.includes(provider.id)),
  };
}

/** `data` with the region's part replaced by `part`, so the app has one list of places. */
export function withRegion(data: ScheduleData, ids: string[], part: RegionPart): ScheduleData {
  const others = (item: { provider?: string }) => !item.provider || !ids.includes(item.provider);
  return {
    ...data,
    areas: [...data.areas.filter(others), ...part.areas],
    locations: [...(data.locations ?? []).filter(others), ...(part.locations ?? [])],
    providers: [...(data.providers ?? []).filter((p) => !ids.includes(p.id)), ...(part.providers ?? [])],
  };
}

/** Lower-case and strip diacritics so "rieses" finds "Riešės". */
export function normalizeForSearch(text: string): string {
  return text
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase();
}

/**
 * Whether an area still matters: it has a pickup today or later, or a rule we show as text.
 * Rows from an earlier schedule period stay in the data for a while but shouldn't be offered.
 */
export function isCurrent(area: Area, today: string): boolean {
  return Boolean(area.note) || Boolean(area.current) || (area.dates.at(-1) ?? '') >= today;
}

export function queryWords(query: string): string[] {
  return normalizeForSearch(query).split(/\s+/).filter(Boolean);
}

/**
 * Lithuanian alphabetical order (Š after S, Ž last). One collator for every comparison: given a
 * locale, Hermes builds a new one for each localeCompare call, and on Android it and `normalize`
 * go through Java, so sorting thousands of places on every keystroke froze the search.
 */
const lithuanian = new Intl.Collator('lt');

type Entry<T> = { item: T; names: string[]; text: string };

/**
 * A search over lists of thousands of items: each list (by identity, so a new download gets a new
 * one) is normalized and sorted once, and a search only filters it. `sortName` orders the results,
 * `names` are what counts as the start of the name, `text` is searched.
 */
export function searchable<T>(sortName: (item: T) => string, names: (item: T) => string[], text: (item: T) => string) {
  const cache = new WeakMap<readonly T[], Entry<T>[]>();
  const entries = (items: readonly T[]) => {
    let sorted = cache.get(items);
    if (!sorted) {
      sorted = items
        .map((item) => ({ item, key: sortName(item) }))
        .sort((a, b) => lithuanian.compare(a.key, b.key))
        .map(({ item }) => ({ item, names: names(item).map(normalizeForSearch), text: normalizeForSearch(text(item)) }));
      cache.set(items, sorted);
    }
    return sorted;
  };
  /**
   * The items (those `keep` lets through) whose text has every word of the query, in Lithuanian
   * alphabetical order, the names that start with the first word first: "riese" -> "Riešė" before
   * "Didžioji Riešė". Without a query, all of them in alphabetical order.
   */
  return (items: readonly T[], query: string, keep: (item: T) => boolean = () => true): T[] => {
    const words = queryWords(query);
    const matches = entries(items).filter(
      (entry) => keep(entry.item) && words.every((word) => entry.text.includes(word)),
    );
    if (!words.length) return matches.map((entry) => entry.item);
    const starts = (entry: Entry<T>) => entry.names.some((name) => name.startsWith(words[0]));
    return [...matches.filter(starts), ...matches.filter((entry) => !starts(entry))].map((entry) => entry.item);
  };
}

// The type too, as the list shows it: "Marijampolės m." finds Marijampolė of Marijampolės miesto
// sen., and "Riešė k." the village.
const locationSearch = searchable<Location>(
  (loc) => loc.name,
  (loc) => [loc.name],
  (loc) => `${loc.name} ${loc.district} ${loc.type}`,
);

export function searchLocations(locations: Location[], query: string): Location[] {
  return queryWords(query).length ? locationSearch(locations, query) : [];
}

const areaSearch = searchable<Area>(
  (area) => area.name,
  (area) => [area.name],
  (area) => `${area.district ?? ''} ${area.name}`,
);

/** Rows for the manual row picker: current rows of one kind, alphabetical like the place search. */
export function searchAreas(areas: Area[], kind: WasteKind, query: string, today: string): Area[] {
  return areaSearch(areas, query, (area) => area.kind === kind && isCurrent(area, today));
}
