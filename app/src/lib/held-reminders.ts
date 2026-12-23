import { toIsoDate } from './dates';
import { PUT_OUT_BY } from './format';
import { daysAhead, doneKey, fireTime, type Pickup, type PlaceAreas, type ReminderActions, type ReminderSettings, timesFor } from './reminders';

/** A pickup's reminder with its alarm's id. */
export type HeldReminder = { id: string; fireAt: Date; pickup: Pickup };

const samePickup = (a: Pickup, b: Pickup) => a.date === b.date && a.place === b.place;

/**
 * Reminders whose time has passed and that the phone hasn't shown yet: without the exact alarm
 * permission Android delivers them up to an hour late, a phone maker's battery saver as late as
 * the next morning. A re-plan in between used to delete them.
 *
 * `keep` are left for the phone to show, as long as every word of them holds. `renew` still have
 * something to say, but in other words: "by 6:00" when that hour has passed, or a waste type
 * whose pickup moved. They are shown right away instead, unless another reminder of the pickup
 * says it. The rest has nothing to say any more: the pickup is over, moved or done, its reminders
 * are off, the place is gone, or a newer reminder comes instead.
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
  const keep: HeldReminder[] = [];
  const changed: HeldReminder[] = [];
  for (const { id, fireAt, pickup } of held) {
    const { date, kinds, place } = pickup;
    if (date < today) continue;
    const day = daysAhead(fireAt, date);
    const at = (time: Date | string) => new Date(time).getTime() === fireAt.getTime();
    const later = snoozed.filter((snooze) => samePickup(snooze.pickup, pickup));
    const isLater = later.some((snooze) => at(snooze.fireAt));
    const areas = sources.find((source) => source.place === place)?.areas ?? [];
    const open = kinds.filter((kind) => {
      if (done.includes(doneKey(date, kind, place))) return false;
      if (!areas.some((area) => area.kind === kind && area.dates.includes(date))) return false;
      const times = timesFor(settings, kind);
      // Turned off, or only the reminders of that day (the evening before, or that morning).
      if (!times.some((time) => isLater || time.daysBefore === day)) return false;
      // The user moved the reminder to a time still to come, or pressed "Later" on another one.
      const isSet = isLater || times.some((time) => at(fireTime(date, time)));
      return !upcoming.some(
        (next) =>
          samePickup(next.pickup, pickup) &&
          next.pickup.kinds.includes(kind) &&
          daysAhead(next.fireAt, date) === day &&
          (!isSet || later.some((snooze) => new Date(snooze.fireAt).getTime() === next.fireAt.getTime())),
      );
    });
    const hour = fireTime(date, { daysBefore: 0, ...PUT_OUT_BY });
    const holds = open.length === kinds.length && (now < hour || fireAt >= hour);
    (holds ? keep : changed).push({ id, fireAt, pickup: { ...pickup, kinds: open } });
  }
  const renew: HeldReminder[] = [];
  for (const { id, fireAt, pickup } of changed) {
    const says = [...keep, ...upcoming, ...renew].filter((other) => samePickup(other.pickup, pickup));
    const kinds = pickup.kinds.filter((kind) => !says.some((other) => other.pickup.kinds.includes(kind)));
    if (kinds.length) renew.push({ id, fireAt, pickup: { ...pickup, kinds } });
  }
  return { keep, renew };
}
