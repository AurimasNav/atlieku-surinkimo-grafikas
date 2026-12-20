import { useEffect, useState } from 'react';
import { AppState } from 'react-native';

import { useReminderStatus } from '@/store/reminder-actions';
import type { Pickup } from './reminders';

/** Scheduled requests include snoozes and exclude skipped kinds and past reminders. */
export function useNextAlarm(placeId: string, pickup?: Pickup): Date | undefined {
  const alarms = useReminderStatus((s) => s.alarms);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const subscription = AppState.addEventListener('change', (state) => {
      if (state === 'active') setNow(Date.now());
    });
    return () => subscription.remove();
  }, []);
  const next = pickup && alarms?.find((item) =>
    item.type === 'pickup' && item.fireAt.getTime() > now &&
    item.pickup.place === placeId && item.pickup.date === pickup.date &&
    item.pickup.kinds.some((kind) => pickup.kinds.includes(kind)),
  )?.fireAt;
  useEffect(() => {
    if (!next) return;
    // Cap long waits to avoid overflowing the native timer.
    const delay = Math.min(next.getTime() - Date.now(), 86_400_000);
    const timer = setTimeout(() => setNow(Date.now()), Math.max(0, delay));
    return () => clearTimeout(timer);
  }, [next, now]);
  return next;
}
