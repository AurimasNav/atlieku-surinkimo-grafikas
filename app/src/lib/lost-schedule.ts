import type { SavedPlace } from '@/store/settings';

import { type KindStatus, placeKey, resolvePlace } from './resolve';
import { type Area, type ScheduleData, WASTE_KINDS, type WasteKind } from './schedule';

/**
 * A waste type of a saved place that lost its schedule in a newer one: the file words its row
 * differently, splits it in several, or has none for the place any more. `dates` are its pickups
 * still to come as last known: their reminders stay until the user answers.
 */
export type LostSchedule = {
  /** The saved place's id, and what the place was then (`placeKey`): a new choice is no loss. */
  place: string;
  where: string;
  kind: WasteKind;
  dates: string[];
  /** The user has been told (lib/notifications.ts). */
  told?: boolean;
};

/** An answer that goes on by itself: the row of the new schedule with the same coming dates. */
export type CarriedChoice = { place: string; kind: WasteKind; area: string };

export const sameLoss = (a: LostSchedule, b: LostSchedule) => a.place === b.place && a.where === b.where && a.kind === b.kind;

/** Nothing gives the type dates: not one row of the data, an own schedule or "I don't have it". */
const isOpen = (status: KindStatus) => status.status !== 'ok' && !(status.status === 'none' && status.skipped);

const coming = (dates: string[], today: string) => dates.filter((date) => date >= today);

/** The losses that still stand: the place is saved and unchanged, and the type has no dates again. */
export function stillLost(lost: LostSchedule[], places: SavedPlace[], data: ScheduleData | null, today: string): LostSchedule[] {
  if (!lost.length) return lost;
  return places.flatMap(({ id, place }) => {
    const mine = lost.filter((loss) => place && loss.place === id && loss.where === placeKey(place));
    if (!mine.length) return [];
    const { kinds } = resolvePlace(data, place, today);
    return mine.filter(({ kind }) => isOpen(kinds[kind]));
  });
}

/**
 * Compares every saved place in the schedule on the phone and in the one about to replace it.
 * A lost schedule goes on by itself only if exactly one of the rows to choose from has the same
 * coming dates: two that have them can differ next time, and a row that merely looks alike would
 * give wrong reminders without a word. Rows picked by hand from the whole list, without a place,
 * are always asked for: there, a row with the same dates can be of any other village.
 *
 * `lost` still has the losses that are settled now: the next re-plan drops them (`stillLost`) and
 * takes their notification away.
 */
export function compareSchedules(
  places: SavedPlace[],
  previous: ScheduleData | null,
  data: ScheduleData | null,
  known: LostSchedule[],
  today: string,
): { lost: LostSchedule[]; carried: CarriedChoice[] } {
  const lost: LostSchedule[] = [];
  const carried: CarriedChoice[] = [];
  for (const { id, place } of places) {
    if (!place) continue;
    const before = resolvePlace(previous, place, today).kinds;
    const after = resolvePlace(data, place, today).kinds;
    for (const kind of WASTE_KINDS) {
      const status = after[kind];
      if (!isOpen(status)) continue;
      const loss: LostSchedule = { place: id, where: placeKey(place), kind, dates: [] };
      const was = before[kind];
      const old = was.status === 'ok' ? was.area.dates : undefined;
      // One known from before, unless the type had a schedule again since: that is a new loss.
      const earlier = old ? undefined : known.find((item) => sameLoss(item, loss));
      loss.dates = coming(old ?? earlier?.dates ?? [], today);

      const candidates = status.status === 'choose' ? status.candidates : [];
      const same = loss.dates.length ? candidates.filter((area) => sameDates(area, loss.dates, today)) : [];
      if (same.length === 1) {
        carried.push({ place: id, kind, area: same[0].id });
      } else if (earlier) {
        lost.push({ ...earlier, dates: loss.dates });
      } else if (
        // It had dates, or an answer whose row was gone before this version of the app knew losses.
        (old?.length || typeof place.choices[kind] === 'string') &&
        // Its dates had run out, and there are none to choose from either: lib/schedule-end.ts.
        (loss.dates.length || status.status === 'missing' || candidates.some((area) => coming(area.dates, today).length))
      ) {
        lost.push(loss);
      }
    }
  }
  return { lost: [...lost, ...known.filter((item) => !lost.some((loss) => sameLoss(loss, item)))], carried };
}

const sameDates = (area: Area, dates: string[], today: string) => coming(area.dates, today).join() === dates.join();
