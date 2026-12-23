import { requireOptionalNativeModule } from 'expo';
import { Platform } from 'react-native';

/**
 * Android 12 and newer pause an app nobody has opened for about three months: they take its
 * notification permission and stop its alarms and background work. The app is made to be set up
 * once and then only read on the lock screen, which Android doesn't count as use; a tap on a
 * notification or its buttons does. The user can turn it off for the app ("Pause app activity if
 * unused" on its page in the phone's settings).
 */
const PAUSES_APPS_API = 31;

/** `modules/unused-app`. */
type UnusedAppModule = { isPausedIfUnused: () => boolean };

/** Whether Android will pause the app when it isn't used. False where it never does. */
export function isPausedIfUnused(): boolean {
  if (Platform.OS !== 'android' || Number(Platform.Version) < PAUSES_APPS_API) return false;
  return requireOptionalNativeModule<UnusedAppModule>('UnusedApp')?.isPausedIfUnused() ?? false;
}

/** The switch's name on the phone (locales): Android 13 renamed it, and Android 15 has two names. */
export const switchName = () => (Number(Platform.Version) < 33 ? 'settings.unusedSwitch12' : 'settings.unusedSwitch');

/** The notification that asks for a tap, so Android doesn't pause the app. */
export type UnusedReminder = { type: 'unused'; fireAt: Date };

/** Days without use after which it comes; once more if the first one was only swiped away. */
const REMIND_AFTER_DAYS = [60, 80];

/**
 * After an update of an app the user hasn't opened since, how long ago they did isn't known: a
 * month leaves time to ask before Android's three are over, without asking everyone at once.
 */
const UNKNOWN_USE_DAYS = 30;

const daysAfter = (from: Date, days: number) => new Date(from.getFullYear(), from.getMonth(), from.getDate() + days);

export const assumedUse = (now: Date) => daysAfter(now, -UNKNOWN_USE_DAYS);

/** When it comes, at the evening reminder's time. */
export const unusedReminders = (usedAt: Date, { hour, minute }: { hour: number; minute: number }): Date[] =>
  REMIND_AFTER_DAYS.map((days) => {
    const at = daysAfter(usedAt, days);
    at.setHours(hour, minute);
    return at;
  });
