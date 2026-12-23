import { useSchedule } from '@/store/schedule';
import { allPlaces, useSettings } from '@/store/settings';

import { officialDates, type PickupChange, pickupChanges } from './changes';
import { toIsoDate } from './dates';
import { notifyScheduleChanges } from './notifications';
import { placeName } from './places';
import { placeKey, resolvePlace } from './resolve';
import type { Area } from './schedule';

/**
 * Downloads the schedule (useSchedule.refresh) and, if the coming pickups of a saved place
 * moved, were cancelled or added, keeps the changes for the home screen and sends a
 * notification. Changes of places other than the one shown say which place they're for.
 */
export async function refreshSchedule(now = new Date()): Promise<boolean> {
  const today = toIsoDate(now);
  const previous = useSchedule.getState().data;
  const before = new Map(allPlaces(useSettings.getState()).map(({ id, place }) => [id, place]));
  const changed = await useSchedule.getState().refresh();
  if (!changed || !previous) return changed;
  const places = allPlaces(useSettings.getState());
  const data = useSchedule.getState().data;
  const changes: PickupChange[] = places.flatMap((saved) => {
    // Comparing two different selections would announce the user's own changes as cancellations:
    // another place or address, or another answer for a waste type. An answer the refresh moved to
    // the row that goes on with the same dates is left out too, with nothing to announce.
    const { place } = saved;
    const then = before.get(saved.id);
    if (!place || !then || placeKey(then) !== placeKey(place)) return [];
    const sameAnswer = ({ kind }: Area) => then.choices[kind] === place.choices[kind];
    const old = officialDates(resolvePlace(previous, place, today).areas.filter(sameAnswer));
    const fresh = officialDates(resolvePlace(data, place, today).areas.filter(sameAnswer));
    const found = pickupChanges(old, fresh, now);
    const name = places.length > 1 ? placeName(saved, data, now) : undefined;
    return found.map((change) => ({ ...change, placeId: saved.id, place: name }));
  });
  if (changes.length) {
    useSchedule.getState().addChanges(changes);
    await notifyScheduleChanges(changes).catch(() => {});
  }
  return changed;
}
