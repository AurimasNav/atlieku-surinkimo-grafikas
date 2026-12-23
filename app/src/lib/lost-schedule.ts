import type { SavedPlace } from '@/store/settings';

import { type ReminderSettings, timesFor } from './reminders';
import { type KindStatus, placeKey, resolvePlace } from './resolve';
import { type Area, type ScheduleData, WASTE_KINDS, type WasteKind } from './schedule';

/**
 * A waste type of a saved place that lost its schedule in a newer one: the file words its row
 * differently, splits it in several, or has none for the place any more. The reminders of the
 * dates known until then stay until the user answers.
 */
export type LostSchedule = {
  /** The saved place's id, and what the place was then (`placeKey`): a new choice is no loss. */
  place: string;
  where: string;
  kind: WasteKind;
  /** The day it was lost, and its pickups from that day on. */
  since: string;
  dates: string[];
  /** What the user has been told (lib/notifications.ts). */
  told?: 'gone' | 'choose';
};

/** A loss there is something to do about, with the dates still to come. */
export type Question = LostSchedule & {
  /** The data has no row for the place; otherwise it has several, or not the place itself. */
  gone: boolean;
};

/** An answer that goes on by itself: the row of the new schedule with the same coming dates. */
export type CarriedChoice = { place: string; kind: WasteKind; area: string };

export const sameLoss = (a: LostSchedule, b: LostSchedule) => a.place === b.place && a.where === b.where && a.kind === b.kind;

/** Nothing gives the type dates: not one row of the data, an own schedule or "I don't have it". */
const isOpen = (status: KindStatus) => status.status !== 'ok' && !(status.status === 'none' && status.skipped);

const coming = (dates: string[], from: string) => dates.filter((date) => date >= from);
const rowsOf = (status: KindStatus): Area[] => (status.status === 'choose' ? status.candidates : []);

/** The losses that still stand: the place is saved and unchanged, and the type has no schedule again. */
export function stillLost(lost: LostSchedule[], places: SavedPlace[], data: ScheduleData | null, today: string): LostSchedule[] {
  if (!lost.length) return lost;
  return places.flatMap(({ id, place }) => {
    const mine = lost.filter((loss) => place && loss.place === id && loss.where === placeKey(place));
    if (!mine.length) return [];
    const { kinds } = resolvePlace(data, place, today);
    return mine.filter(({ kind }) => isOpen(kinds[kind]));
  });
}

export const toldAs = ({ gone }: Pick<Question, 'gone'>) => (gone ? 'gone' : 'choose');

/** A type the user was told is gone, and that has rows to choose from now, is news. */
export const isNews = (question: Question) => !question.told || (question.told === 'gone' && !question.gone);

/**
 * The losses to ask the user about, of the types they get reminders of. A type whose dates had
 * run out, and that has no other dates to choose from yet, is left to lib/schedule-end.ts.
 */
export function openQuestions(
  lost: LostSchedule[],
  places: SavedPlace[],
  data: ScheduleData | null,
  today: string,
  reminder: ReminderSettings,
): Question[] {
  return stillLost(lost, places, data, today).flatMap((loss) => {
    if (!timesFor(reminder, loss.kind).length) return [];
    const { place } = places.find(({ id }) => id === loss.place)!;
    const status = resolvePlace(data, place, today).kinds[loss.kind];
    const question = { ...loss, dates: coming(loss.dates, today), gone: status.status === 'none' };
    const asks =
      question.dates.length > 0 ||
      status.status === 'missing' ||
      rowsOf(status).some((area) => coming(area.dates, today).length) ||
      loss.told === toldAs(question);
    return asks ? [question] : [];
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
    const noticed = known.some((loss) => loss.place === id && loss.where === placeKey(place));
    for (const kind of WASTE_KINDS) {
      const status = after[kind];
      if (!isOpen(status)) continue;
      const was = before[kind];
      const old = was.status === 'ok' ? was.area.dates : undefined;
      const fresh: LostSchedule = { place: id, where: placeKey(place), kind, since: today, dates: coming(old ?? [], today) };
      // One known from before, unless the type had a schedule again since: that is a new loss.
      const earlier = old ? undefined : known.find((item) => sameLoss(item, fresh));
      // Lost before this version of the app knew losses: the answer's row or the whole place.
      const wasGone = was.status === 'missing' && status.status === 'missing' && !noticed;
      const unnoticed = wasGone || (previous && typeof place.choices[kind] === 'string');
      if (!old && !earlier && !unnoticed) continue;
      const loss = earlier ?? fresh;
      // Compared from the day it was lost: later on, two rows can have the same few dates left.
      const same = rowsOf(status).filter((area) => coming(area.dates, loss.since).join() === loss.dates.join());
      if (same.length === 1 && coming(loss.dates, today).length) carried.push({ place: id, kind, area: same[0].id });
      else lost.push(loss);
    }
  }
  return { lost: [...lost, ...known.filter((item) => !lost.some((loss) => sameLoss(loss, item)))], carried };
}
