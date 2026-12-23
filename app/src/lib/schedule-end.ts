import { daysBetween, parseIsoDate, toIsoDate } from './dates';
import { type PlaceAreas, type ReminderSettings, sortTimes, timesFor } from './reminders';
import { isCustomArea } from './resolve';
import type { Area, WasteKind } from './schedule';

/**
 * The last date the published schedule has for one waste type of one saved place. `where` is what
 * the place was then (its settlement and street, or its address): a new choice is another schedule.
 */
export type ScheduleEnd = { place?: string; where?: string; kind: WasteKind; last: string };

/** One notification about schedules that end: every waste type and place it speaks for. */
export type EndNotice = { type: 'end'; fireAt: Date; ends: ScheduleEnd[] };

/** An end whose notice is planned for `at`, or was shown then; kept on the phone. */
export type KnownEnd = ScheduleEnd & { at: string };

/**
 * A saved place's schedules. `unknown` are the waste types the data has no single schedule of
 * right now: the user has to choose again, or the row is gone. That is no new date, so an end
 * known from before stands.
 */
export type EndSource = PlaceAreas & { where?: string; unknown?: WasteKind[] };

/** A schedule's end, and the day to tell the user about it. */
type OpenEnd = { end: ScheduleEnd; day: Date };

/**
 * The notice comes this many days before the first pickup that has no date yet, so a schedule
 * published in the meantime spares the user a false alarm. It also speaks for the waste types
 * that end this soon after it, rather than sending one notification each.
 */
const LEAD_DAYS = 7;

/** With the "open the app" reminder and a test reminder, they still fit iOS's 64. */
const MAX_END_NOTICES = 2;

/** Glass is emptied about once a quarter; its schedules often have a single date and no interval. */
const GLASS_INTERVAL = 84;

const sameSchedule = (a: ScheduleEnd, b: ScheduleEnd) => a.place === b.place && a.where === b.where && a.kind === b.kind;

/** A last date that only moved by some days (a holiday, a correction) is still the same end. */
export const sameEnd = (a: ScheduleEnd, b: ScheduleEnd) =>
  sameSchedule(a, b) && Math.abs(daysBetween(parseIsoDate(a.last), parseIsoDate(b.last))) < LEAD_DAYS;

/**
 * Every official schedule of the saved places that ends, also one the data has no row of any more
 * (`known` from before). An own schedule never ends.
 */
export function scheduleEnds(sources: EndSource[], known: KnownEnd[]): OpenEnd[] {
  return sources.flatMap(({ place, where, areas, unknown = [] }) => [
    ...areas.flatMap((area): OpenEnd[] => {
      const last = area.dates.at(-1);
      if (!last || isCustomArea(area)) return [];
      const end: ScheduleEnd = { place, where, kind: area.kind, last };
      return [{ end, day: noticeDay(end, area) }];
    }),
    ...known
      .filter((end) => end.place === place && end.where === where && unknown.includes(end.kind))
      .map(({ at, ...end }) => ({ end, day: new Date(at) })),
  ]);
}

/** Green waste is mostly collected from April to November: later dates end the season, not the file. */
const seasonOver = ({ kind, last }: ScheduleEnd) => kind === 'green' && Number(last.slice(5, 7)) >= 11;

/** The day to tell the user that a schedule has no more dates: never before its last pickup. */
function noticeDay(end: ScheduleEnd, { dates, intervalDays }: Area): Date {
  const day = parseIsoDate(end.last);
  // The new season starts in April.
  if (seasonOver(end)) return new Date(day.getFullYear() + 1, 3, 1 - LEAD_DAYS);
  const previous = dates.at(-2);
  const interval =
    intervalDays ??
    (previous ? daysBetween(parseIsoDate(previous), day) : end.kind === 'glass' ? GLASS_INTERVAL : 0);
  day.setDate(day.getDate() + Math.max(0, interval - LEAD_DAYS));
  return day;
}

/**
 * When to tell the user that the known dates run out. Planned from each schedule's last date, not
 * from the reminders still ahead: after the last reminder there are none, and the phone would
 * just go silent. `told` are the ends whose notice has already come. One that should have come by
 * now (the app was updated later, say) comes at the next evening reminder time.
 */
export function planEndNotices(ends: OpenEnd[], settings: ReminderSettings, now: Date, told: ScheduleEnd[]): EndNotice[] {
  const { hour, minute } = sortTimes(settings.times).find((time) => time.daysBefore === 1) ?? { hour: 19, minute: 0 };
  const evening = (day: Date) => new Date(day.getFullYear(), day.getMonth(), day.getDate(), hour, minute);
  const next = evening(now);
  if (next <= now) next.setDate(next.getDate() + 1);

  let open = ends
    .filter(({ end }) => timesFor(settings, end.kind).length && !told.some((known) => sameEnd(known, end)))
    .map(({ end, day }) => {
      const due = evening(day);
      return { end, fireAt: due > now ? due : next };
    });
  const notices: EndNotice[] = [];
  while (open.length && notices.length < MAX_END_NOTICES) {
    const fireAt = new Date(Math.min(...open.map((item) => item.fireAt.getTime())));
    const soon = new Date(fireAt);
    soon.setDate(soon.getDate() + LEAD_DAYS);
    const included = ({ end, fireAt: own }: (typeof open)[number]) =>
      own <= fireAt || (end.last <= toIsoDate(soon) && !seasonOver(end));
    notices.push({ type: 'end', fireAt, ends: open.filter(included).map(({ end }) => end) });
    open = open.filter((item) => !included(item));
  }
  return notices;
}
