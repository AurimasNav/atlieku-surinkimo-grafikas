import { KAISIADORYS_SOURCE_PAGE_URL } from './config';
import table from './kaisiadorys-moves.json';
import type { KaunoAddress } from './kauno';
import type { Provider, ScheduleData } from './schedule';

/**
 * Kaišiadorių r. was part of UAB „Kauno švara“'s data (kauno-r/, one address file per eldership)
 * until its rows left that file on 24 November 2026: SĮ „Kaišiadorių paslaugos“ took over the
 * collection on 16 November 2026, and its schedules are a region of their own (kaisiadoriu-r/,
 * places like the other settlement regions, provider `kaisiadorys`). An address saved from the
 * old data moves to its place there on the next refresh (store/schedule.ts), keeping its
 * answers and own schedules; one that has no single place there stays as it is, and home asks
 * the user to choose the place again.
 */

/** The provider id of SĮ „Kaišiadorių paslaugos“ in the data. */
export const KAISIADORYS_PROVIDER = 'kaisiadorys';

/** The address files of the Kaišiadorių r. elderships in the Kauno švara data (`KaunoAddress.eldership`). */
export const KAISIADORYS_ELDERSHIPS = [
  'kaisiadoriu-apylinkes',
  'kaisiadoriu-miesto',
  'kruonio',
  'nemaitoniu',
  'palomenes',
  'paparciu',
  'pravieniskiu',
  'rumsiskiu',
  'zasliu',
  'ziezmariu-apylinkes',
  'ziezmariu',
];

/**
 * Old key -> place: `eldership|town` -> location id, or `eldership|town|street` -> location id
 * and, for a place split by street (Kaišiadorys, Užtakai), `|` and the street key. Made once from
 * the last published Kauno švara data with Kaišiadorių r. in it, the Address Register snapshot
 * (pipeline/data/registry-kaisiadoriu-r.json) and the places of kaisiadoriu-r/schedule.json: a
 * town is the register settlement its name gives (in its eldership, else in the district), a
 * street the register street. Old keys can't change any more, so the table doesn't either. Not
 * in it: towns and streets that aren't one place there, or whose place has no schedule.
 */
const MOVES: Record<string, string> = table;

export const isKaisiadorysAddress = (address: KaunoAddress) => KAISIADORYS_ELDERSHIPS.includes(address.eldership);

/** The place of an old Kaišiadorių r. address in kaisiadoriu-r/, if it has exactly one. */
export function kaisiadorysPlace(address: KaunoAddress): { locationId: string; street?: string } | undefined {
  const target =
    MOVES[`${address.eldership}|${address.town}|${address.street}`] ?? MOVES[`${address.eldership}|${address.town}`];
  if (!target) return undefined;
  const [locationId, street] = target.split('|');
  return street ? { locationId, street } : { locationId };
}

export type KaisiadorysMove =
  /** Move it there now. */
  | { status: 'move'; locationId: string; street?: string }
  /** It has no single place in the new data: the user has to choose it again. */
  | { status: 'choose' }
  /** The new data isn't on the phone yet (offline): nothing to say until it is. */
  | { status: 'wait' };

/**
 * What happens to a saved address of the old data, or undefined if it isn't one (a Kauno r.
 * address). A place the table gives that the data no longer has, or lists without any schedule
 * (114 of its 391 places have none), must be chosen again too: moving there would swap the saved
 * dates for none.
 */
export function kaisiadorysMove(data: ScheduleData | null, address: KaunoAddress): KaisiadorysMove | undefined {
  if (!isKaisiadorysAddress(address)) return undefined;
  const place = kaisiadorysPlace(address);
  if (!place) return { status: 'choose' };
  const target = data?.locations?.find((loc) => loc.id === place.locationId && loc.provider === KAISIADORYS_PROVIDER);
  if (target && Object.keys(target.schedule ?? {}).length > 0) {
    return { status: 'move', ...place };
  }
  return data?.providers?.some((provider) => provider.id === KAISIADORYS_PROVIDER)
    ? { status: 'choose' }
    : { status: 'wait' };
}

/** SĮ „Kaišiadorių paslaugos“ as the data lists it, or as it was named when this was written. */
export function kaisiadorysProvider(data: ScheduleData | null): Provider {
  return (
    data?.providers?.find((provider) => provider.id === KAISIADORYS_PROVIDER) ?? {
      id: KAISIADORYS_PROVIDER,
      name: 'SĮ „Kaišiadorių paslaugos“',
      url: KAISIADORYS_SOURCE_PAGE_URL,
    }
  );
}
