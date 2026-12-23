import { daysBetween, parseIsoDate, toIsoDate } from './dates';
import { type PlaceAreas, type ReminderSettings, sortTimes, timesFor } from './reminders';
import { isCustomArea } from './resolve';
import type { Area, WasteKind } from './schedule';

/** The last date the published schedule has for one waste type of one saved place. */
export type ScheduleEnd = { place?: string; kind: WasteKind; last: string };

/** One notification about schedules that end: every waste type and place it speaks for. */
export type EndNotice = { type: 'end'; fireAt: Date; ends: ScheduleEnd[] };

/** An end the user has been, or will be, told about at `at`; kept on the phone (`endKey`). */
export type ToldEnd = { key: string; at: string };

/**
 * The notice comes this many days before the first pickup that has no date yet, so a schedule
 * published in the meantime spares the user a false alarm. It also speaks for the waste types
 * that end this soon after it, rather than sending one notification each.
 */
const LEAD_DAYS = 7;

/** With the "open the app" reminder and a test reminder, 60 pickup reminders still fit iOS's 64. */
const MAX_END_NOTICES = 2;

/** Glass is emptied about once a quarter; its schedules often have a single date and no interval. */
const GLASS_INTERVAL = 84;

/** Changes with the last date, so new dates make it a new end: the user is told once for each. */
export const endKey = ({ place = '', kind, last }: ScheduleEnd) => `${place}|${kind}|${last}`;

/** Every official schedule of the saved places and its last date. An own schedule never ends. */
export function scheduleEnds(sources: PlaceAreas[]): (ScheduleEnd & { area: Area })[] {
  return sources.flatMap(({ place, areas }) =>
    areas.flatMap((area) => {
      const last = area.dates.at(-1);
      return last && !isCustomArea(area) ? [{ ...(place ? { place } : {}), kind: area.kind, last, area }] : [];
    }),
  );
}

/** Green waste is mostly collected from April to November: later dates end the season, not the file. */
const seasonOver = ({ kind, last }: ScheduleEnd) => kind === 'green' && Number(last.slice(5, 7)) >= 11;

/** The day to tell the user that a schedule has no more dates: never before its last pickup. */
function noticeDay(end: ScheduleEnd & { area: Area }): Date {
  const day = parseIsoDate(end.last);
  // The new season starts in April.
  if (seasonOver(end)) return new Date(day.getFullYear() + 1, 3, 1 - LEAD_DAYS);
  const previous = end.area.dates.at(-2);
  const interval =
    end.area.intervalDays ??
    (previous ? daysBetween(parseIsoDate(previous), day) : end.kind === 'glass' ? GLASS_INTERVAL : 0);
  day.setDate(day.getDate() + Math.max(0, interval - LEAD_DAYS));
  return day;
}

/**
 * When to tell the user that the known dates run out. Planned from each schedule's last date, not
 * from the reminders still ahead: after the last reminder there are none, and the phone would
 * just go silent. `told` are the ends (`endKey`) whose notice has already come. One that should
 * have come by now (the app was updated later, say) comes at the next evening reminder time.
 */
export function planEndNotices(
  sources: PlaceAreas[],
  settings: ReminderSettings,
  now: Date,
  told: ReadonlySet<string>,
): EndNotice[] {
  const { hour, minute } = sortTimes(settings.times).find((time) => time.daysBefore === 1) ?? { hour: 19, minute: 0 };
  const evening = (day: Date) => new Date(day.getFullYear(), day.getMonth(), day.getDate(), hour, minute);
  const next = evening(now);
  if (next <= now) next.setDate(next.getDate() + 1);

  let open = scheduleEnds(sources)
    .filter((end) => timesFor(settings, end.kind).length && !told.has(endKey(end)))
    .map((end) => {
      const due = evening(noticeDay(end));
      return { end, fireAt: due > now ? due : next };
    });
  const notices: EndNotice[] = [];
  while (open.length && notices.length < MAX_END_NOTICES) {
    const fireAt = new Date(Math.min(...open.map((item) => item.fireAt.getTime())));
    const soon = new Date(fireAt);
    soon.setDate(soon.getDate() + LEAD_DAYS);
    const included = ({ end, fireAt: own }: (typeof open)[number]) =>
      own <= fireAt || (end.last <= toIsoDate(soon) && !seasonOver(end));
    notices.push({
      type: 'end',
      fireAt,
      ends: open.filter(included).map(({ end: { area: _area, ...end } }) => end),
    });
    open = open.filter((item) => !included(item));
  }
  return notices;
}
