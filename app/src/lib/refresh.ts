import { useSchedule } from '@/store/schedule';
import { allPlaces, useSettings } from '@/store/settings';

import { officialDates, type PickupChange, pickupChanges } from './changes';
import { toIsoDate } from './dates';
import { notifyScheduleChanges } from './notifications';
import { placeName } from './places';
import { resolvePlace } from './resolve';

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
  const { placeId } = useSettings.getState();
  const data = useSchedule.getState().data;
  const changes: PickupChange[] = allPlaces(useSettings.getState()).flatMap((saved) => {
    // Settings replace the place object on edits and address migrations. Comparing
    // two different selections would announce the user's own changes as cancellations.
    if (!saved.place || before.get(saved.id) !== saved.place) return [];
    const old = officialDates(resolvePlace(previous, saved.place, today).areas);
    const fresh = officialDates(resolvePlace(data, saved.place, today).areas);
    const found = pickupChanges(old, fresh, now);
    const name = saved.id === placeId ? undefined : placeName(saved, data, now);
    return name ? found.map((change) => ({ ...change, place: name })) : found;
  });
  if (changes.length) {
    useSchedule.getState().addChanges(changes);
    await notifyScheduleChanges(changes).catch(() => {});
  }
  return changed;
}
