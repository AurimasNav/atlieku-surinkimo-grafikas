import { KAISIADORYS_SOURCE_PAGE_URL, SOURCE_PAGE_URL } from './config';
import { isKaisiadorysAddress, kaisiadorysProvider } from './kaisiadorys';
import { isCustomArea, isWebPage, kaunoCompany, kaunoCompanyIds, type Place, type Resolved } from './resolve';
import { kaunoKey } from './kauno';
import { personalsOf, type ScheduleData } from './schedule';

/** The daily job rebuilds every source; a week without a new build means its source broke. */
export const STALE_DATA_DAYS = 7;
/** The app checks on every start and in the background; days without a check mean it can't. */
export const CHECK_OVERDUE_DAYS = 3;

const DAY = 86_400_000;

/** A company whose schedules the user relies on, and since when they couldn't be updated. */
export type StaleSource = { name: string; url: string; since: string };

const older = (iso: string | undefined, days: number, now: Date) =>
  Boolean(iso) && now.getTime() - Date.parse(iso!) > days * DAY;

/**
 * The companies behind the user's schedules whose data hasn't been rebuilt for a week. Each
 * region file lists its companies with their names and official pages (`providers`), so a new
 * one needs nothing here. A Kauno r. address can have two: Kauno švara and UAB „Ekonovus“.
 */
export function staleSources(data: ScheduleData | null, place: Place | null, resolved: Resolved, now: Date): StaleSource[] {
  if (!data) return [];
  if (place?.kauno) {
    const key = kaunoKey(place.kauno);
    const personal = personalsOf(data).find((p) => p.key === key);
    if (isKaisiadorysAddress(place.kauno)) {
      // An address of Kaišiadorių r. saved from the Kauno r. file names the company that
      // publishes its schedules now (lib/kaisiadorys.ts).
      const since = personal?.generatedAt;
      if (!older(since, STALE_DATA_DAYS, now)) return [];
      const { name, url } = kaisiadorysProvider(data);
      return [{ name, url: isWebPage(url) ? url : KAISIADORYS_SOURCE_PAGE_URL, since: since! }];
    }
    // Kauno r.: one file with two companies' schedules, each read from its own source. When UAB
    // „Ekonovus“' report can't be read, the build keeps the glass and packaging schedules it
    // published last, with their old build time, so each company is checked on its own.
    return kaunoCompanyIds(resolved).flatMap((id): StaleSource[] => {
      const company = kaunoCompany(personal, id);
      if (!company || !older(company.generatedAt, STALE_DATA_DAYS, now)) return [];
      return [{ name: company.name, url: company.url, since: company.generatedAt! }];
    });
  }
  // Rows without a provider are Nemenčinės komunalininkas', as in data published before.
  const ids = new Set(resolved.areas.filter((area) => !isCustomArea(area)).map((area) => area.provider ?? 'nemencine'));
  return [...ids].flatMap((id): StaleSource[] => {
    const provider = data.providers?.find((p) => p.id === id);
    // A company the data doesn't list: nothing to say when, or whose, it was built.
    if (!provider && id !== 'nemencine') return [];
    const since = provider ? provider.generatedAt : data.generatedAt;
    if (!older(since, STALE_DATA_DAYS, now)) return [];
    const url = provider && isWebPage(provider.url) ? provider.url : SOURCE_PAGE_URL;
    return [{ name: provider?.name ?? 'UAB „Nemenčinės komunalininkas“', url, since: since! }];
  });
}

/** Whether the app hasn't managed to check for a new schedule for days. */
export const checkOverdue = (lastChecked: string | undefined, now: Date) => older(lastChecked, CHECK_OVERDUE_DAYS, now);

/** The oldest successful check among the official schedules this place uses. */
export function placeLastChecked(
  place: Place | null,
  resolved: Resolved,
  state: {
    data: ScheduleData | null;
    lastChecked?: string;
    regions?: Record<string, { providers: string[]; checkedAt?: string | null }>;
  },
): string | null | undefined {
  const official = resolved.areas.filter((area) => !isCustomArea(area));
  if (!official.length) return undefined;
  if (place?.kauno) {
    const key = kaunoKey(place.kauno);
    return personalsOf(state.data).find((p) => p.key === key)?.checkedAt;
  }
  const regions = Object.values(state.regions ?? {});
  const times = official.map(({ provider }) => {
    const region = provider && regions.find((entry) => entry.providers.includes(provider));
    return region ? region.checkedAt : state.lastChecked;
  });
  if (times.includes(null)) return null;
  return times.includes(undefined) ? undefined : times.sort()[0];
}
