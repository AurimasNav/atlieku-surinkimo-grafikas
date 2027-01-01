import { useMemo } from 'react';

import { useLookedUp } from '@/store/looked-up';
import { useSchedule } from '@/store/schedule';

import { parseIsoDate, toIsoDate } from './dates';
import { calendarPickups } from './export-calendar';
import { placeAddress, resolvePlace } from './resolve';
import { withPersonal } from './schedule';
import { useToday } from './use-today';

/** The address looked up to share its calendar, with everything its screens show of it. */
export function useLookedUpAddress() {
  const { place, personal } = useLookedUp();
  const saved = useSchedule((s) => s.data);
  // A Kauno r. address has its schedules next to the data only once it's one of the user's places.
  const data = useMemo(() => (saved && personal ? withPersonal(saved, personal) : saved), [saved, personal]);
  const now = parseIsoDate(useToday());
  return {
    place,
    personal,
    data,
    now,
    address: placeAddress(place, resolvePlace(data, place, toIsoDate(now))),
    pickups: calendarPickups(data, { place }, now),
  };
}
