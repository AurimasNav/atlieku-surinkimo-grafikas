import { daysBetween, parseIsoDate, toIsoDate } from './dates';
import { isCustomArea } from './resolve';
import type { Area, WasteKind } from './schedule';
import { WASTE_KINDS } from './schedule';

/**
 * iOS keeps at most 64 pending notifications per app and silently drops the rest.
 * Leave headroom for the final "open the app to refresh" reminder, two notices that the dates run
 * out (lib/schedule-end.ts), a test reminder, and one being replaced.
 */
export const MAX_PICKUP_REMINDERS = 59;

/** How many reminders one pickup can have, e.g. the evening before and again that morning. */
export const MAX_REMINDER_TIMES = 3;

export type ReminderTime = {
  /** 1 = the evening before, 0 = the morning of the pickup. */
  daysBefore: 0 | 1;
  hour: number;
  minute: number;
};

export type ReminderSettings = {
  /** The reminders for every pickup, unless its waste type has its own (`kinds`). */
  times: ReminderTime[];
  /** Waste types with their own reminders; an empty list turns that type's reminders off. */
  kinds?: Partial<Record<WasteKind, ReminderTime[]>>;
};

/** What the user did with reminders that already went off ("Bins are out", "Later"). */
export type ReminderActions = {
  /** Pickups the user has dealt with (`doneKey`): their remaining reminders are skipped. */
  done: string[];
  /** Reminders put off by the user, keyed by the notification they came from. */
  snoozed: Snooze[];
};

export type Snooze = { id: string; fireAt: string; pickup: Pickup };

/** `place`: the id of the saved place it's for, when reminders cover several. */
export type Pickup = { date: string; kinds: WasteKind[]; place?: string };

/** The schedules of one saved place. */
export type PlaceAreas = { place?: string; areas: Area[] };

export type PlannedReminder =
  | { type: 'pickup'; fireAt: Date; pickup: Pickup }
  | { type: 'refresh'; fireAt: Date };

export const NO_ACTIONS: ReminderActions = { done: [], snoozed: [] };

/** Starts with the date, so old ones are easy to drop (`pruneActions`). */
export const doneKey = (date: string, kind: WasteKind, place = '') => `${date}|${kind}|${place}`;

/** The reminders that apply to one waste type. */
export const timesFor = (settings: ReminderSettings, kind: WasteKind): ReminderTime[] =>
  settings.kinds?.[kind] ?? settings.times;

/** Earliest first: the evening before comes before that morning. */
export function sortTimes(times: ReminderTime[]): ReminderTime[] {
  return [...times].sort((a, b) => b.daysBefore - a.daysBefore || a.hour - b.hour || a.minute - b.minute);
}

/** When notices that are about no pickup in particular come: with the evening reminders. */
export const eveningTime = (settings: ReminderSettings): { hour: number; minute: number } =>
  sortTimes(settings.times).find((time) => time.daysBefore === 1) ?? { hour: 19, minute: 0 };

/** Merges the selected areas' dates into one list of pickup days, earliest first. */
export function upcomingPickups(selected: Area[], from: Date): Pickup[] {
  const today = toIsoDate(from);
  const byDate = new Map<string, Set<WasteKind>>();
  for (const area of selected) {
    for (const date of area.dates) {
      if (date < today) continue;
      if (!byDate.has(date)) byDate.set(date, new Set());
      byDate.get(date)!.add(area.kind);
    }
  }
  return [...byDate.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([date, kinds]) => ({
      date,
      kinds: WASTE_KINDS.filter((kind) => kinds.has(kind)),
    }));
}

/** When a reminder for a pickup on `date` goes off. */
export function fireTime(date: string, time: ReminderTime): Date {
  const fireAt = parseIsoDate(date);
  fireAt.setDate(fireAt.getDate() - time.daysBefore);
  fireAt.setHours(time.hour, time.minute, 0, 0);
  return fireAt;
}

/** 0 when the reminder goes off on the pickup day ("Today"), 1 the day before ("Tomorrow"). */
export const daysAhead = (fireAt: Date, date: string) => daysBetween(fireAt, parseIsoDate(date));

/**
 * Decides which notifications to schedule. Pure, so it can be unit tested; the caller
 * hands the result to the OS. Waste types reminded at the same moment for the same place
 * share one notification. Takes the areas of one place, or of several (`PlaceAreas`).
 */
export function planReminders(
  selected: Area[] | PlaceAreas[],
  settings: ReminderSettings,
  now: Date,
  actions: ReminderActions = NO_ACTIONS,
): PlannedReminder[] {
  const sources: PlaceAreas[] =
    selected.length && 'areas' in selected[0] ? (selected as PlaceAreas[]) : [{ areas: selected as Area[] }];
  const done = new Set(actions.done);
  const byMoment = new Map<string, { fireAt: Date; pickup: Pickup }>();
  const add = (fireAt: Date, date: string, kinds: WasteKind[], place?: string) => {
    const open = kinds.filter((kind) => !done.has(doneKey(date, kind, place)));
    if (fireAt <= now || !open.length) return;
    const key = `${fireAt.getTime()}|${date}|${place ?? ''}`;
    const known = byMoment.get(key);
    const merged = new Set([...(known?.pickup.kinds ?? []), ...open]);
    const kindsNow = WASTE_KINDS.filter((kind) => merged.has(kind));
    byMoment.set(key, { fireAt, pickup: place ? { date, kinds: kindsNow, place } : { date, kinds: kindsNow } });
  };

  for (const { place, areas } of sources) {
    for (const pickup of upcomingPickups(areas, now)) {
      for (const kind of pickup.kinds) {
        for (const time of timesFor(settings, kind)) add(fireTime(pickup.date, time), pickup.date, [kind], place);
      }
    }
  }
  for (const snooze of actions.snoozed) {
    add(new Date(snooze.fireAt), snooze.pickup.date, snooze.pickup.kinds, snooze.pickup.place);
  }

  const planned: PlannedReminder[] = [...byMoment.values()]
    .sort((a, b) => a.fireAt.getTime() - b.fireAt.getTime())
    .slice(0, MAX_PICKUP_REMINDERS)
    .map(({ fireAt, pickup }) => ({ type: 'pickup', fireAt, pickup }));

  // Every re-plan moves the window of planned reminders and the user's own schedules forward. In
  // case the app never gets to one, nudge the user to open it after the last planned reminder.
  // Published dates that run out are another matter: lib/schedule-end.ts.
  const more =
    byMoment.size > MAX_PICKUP_REMINDERS ||
    sources.some(({ areas }) => areas.some((area) => isCustomArea(area) && timesFor(settings, area.kind).length));
  const last = planned.at(-1);
  if (last && more) {
    const fireAt = new Date(last.fireAt);
    fireAt.setDate(fireAt.getDate() + 1);
    planned.push({ type: 'refresh', fireAt });
  }
  return planned;
}

/**
 * Drops what can no longer matter: pickups before today. A "Later" whose time has passed stays
 * until then, as the phone may not have shown it yet (lib/held-reminders.ts).
 */
export function pruneActions(actions: ReminderActions, now: Date): ReminderActions {
  const today = toIsoDate(now);
  return {
    done: actions.done.filter((key) => key.slice(0, 10) >= today),
    snoozed: actions.snoozed.filter((snooze) => snooze.pickup.date >= today),
  };
}

/** Snoozing an evening reminder waits an hour; that morning there's only time for 15 minutes. */
export const snoozeMinutes = (daysAheadOfPickup: number) => (daysAheadOfPickup >= 1 ? 60 : 15);
