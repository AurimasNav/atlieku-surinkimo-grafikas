import { toIsoDate } from './dates';
import { PUT_OUT_BY } from './format';
import { daysAhead, doneKey, fireTime, type Pickup, type PlaceAreas, type ReminderActions, type ReminderSettings, timesFor } from './reminders';

/** A pickup's reminder with its alarm's id. */
export type HeldReminder = { id: string; fireAt: Date; pickup: Pickup };

/**
 * When a late reminder is over on the pickup day: at 6:30, as people leave for work. One the user set
 * for after that is over at noon, and one for the afternoon with the day.
 */
const OVER_BY = [
  { hour: 6, minute: 30 },
  { hour: 12, minute: 0 },
];

const samePickup = (a: Pickup, b: Pickup) => a.date === b.date && a.place === b.place;

/**
 * Reminders whose time has passed and that the phone hasn't shown yet: without the exact alarm
 * permission Android delivers them up to an hour late, a phone maker's battery saver as late as
 * the next morning. A re-plan in between used to delete them.
 *
 * `keep` are left for the phone to show, as long as every word of them holds. `renew` still have
 * something to say, but in other words: "by 6:00" when that hour has passed, or a waste type
 * whose pickup moved. They are shown right away instead, unless another reminder of the pickup
 * says it, or has said it: after a force stop the phone never shows the ones it held. The rest has
 * nothing to say any more: the pickup is over, moved or done, its reminders are off, the place is
 * gone, or a newer reminder comes instead.
 */
export function heldReminders(
  held: HeldReminder[],
  sources: PlaceAreas[],
  settings: ReminderSettings,
  upcoming: { fireAt: Date; pickup: Pickup }[],
  now: Date,
  { done, snoozed }: ReminderActions,
): { keep: HeldReminder[]; renew: HeldReminder[] } {
  const today = toIsoDate(now);
  const isHeld = (pickup: Pickup, at: Date) =>
    held.some((other) => samePickup(other.pickup, pickup) && other.fireAt.getTime() === at.getTime());
  const keep: HeldReminder[] = [];
  const changed: HeldReminder[] = [];
  for (const { id, fireAt, pickup } of held) {
    const { date, kinds, place } = pickup;
    const over = OVER_BY.map((time) => fireTime(date, { daysBefore: 0, ...time })).find((at) => fireAt < at);
    if (date < today || (over && now >= over)) continue;
    const day = daysAhead(fireAt, date);
    // The "Later" copies of the pickup's reminders.
    const copies = snoozed
      .filter((snooze) => samePickup(snooze.pickup, pickup))
      .map((snooze) => ({ at: new Date(snooze.fireAt), kinds: snooze.pickup.kinds }));
    const isCopy = copies.some(({ at }) => at.getTime() === fireAt.getTime());
    const areas = sources.find((source) => source.place === place)?.areas ?? [];
    const open = kinds.filter((kind) => {
      if (done.includes(doneKey(date, kind, place))) return false;
      if (!areas.some((area) => area.kind === kind && area.dates.includes(date))) return false;
      const times = timesFor(settings, kind);
      if (isCopy) return times.length > 0;
      // Turned off, or only the reminders of that day (the evening before, or that morning).
      if (!times.some((time) => time.daysBefore === day)) return false;
      // The user pressed "Later" on another one: that copy came after this one's time, or will.
      if (copies.some((copy) => copy.kinds.includes(kind) && (copy.at > fireAt || isHeld(pickup, copy.at)))) return false;
      // The user moved the reminder to a time still to come.
      return (
        times.some((time) => fireTime(date, time).getTime() === fireAt.getTime()) ||
        !upcoming.some(
          (next) => samePickup(next.pickup, pickup) && next.pickup.kinds.includes(kind) && daysAhead(next.fireAt, date) === day,
        )
      );
    });
    const hour = fireTime(date, { daysBefore: 0, ...PUT_OUT_BY });
    const holds = open.length === kinds.length && (now < hour || fireAt >= hour);
    (holds ? keep : changed).push({ id, fireAt, pickup: { ...pickup, kinds: open } });
  }
  const renew: HeldReminder[] = [];
  for (const { id, fireAt, pickup } of changed) {
    const says = [...keep, ...upcoming, ...renew].filter((other) => samePickup(other.pickup, pickup));
    const kinds = pickup.kinds.filter((kind) => {
      const later = timesFor(settings, kind)
        .map((time) => fireTime(pickup.date, time))
        .filter((at) => at > fireAt);
      return !says.some((other) => other.pickup.kinds.includes(kind)) && later.every((at) => isHeld(pickup, at));
    });
    if (kinds.length) renew.push({ id, fireAt, pickup: { ...pickup, kinds } });
  }
  return { keep, renew };
}
